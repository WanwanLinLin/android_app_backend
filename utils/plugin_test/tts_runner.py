"""TTS 自动化测试执行器（当前仅支持 MiniMax 个性插件）。

与 LLM 测试共用 PluginTestTask / PluginTestRun、历史和 PDF 报告，但执行语义
明确不同：
  - 每个任务中的插件按 plugin_ids 顺序执行，每个插件的多条文本也按顺序执行；
  - 同一进程内的所有 TTS 测试任务再通过 _MINIMAX_TASK_LOCK 串行，避免手动、
    定时、一键测试之间同时打 MiniMax API；
  - 直接请求插件配置中的 MiniMax URL，不经过 TTScache，因此不会把缓存命中
    误判为“本次调用 MiniMax 合成成功”；
  - 不调用 LLM 判定模型，也不保存音频，只检查 base_resp、非空 hex audio；
    MiniMax 的 HTTP / JSON / 音频解码错误都会如实写入报告。

注意：_MINIMAX_TASK_LOCK 是进程内锁，适合本项目单进程 uvicorn 部署；多进程
部署时还需要在 MiniMax 网关或外部服务端做全局限流。
"""
import asyncio
import binascii
import time

import aiohttp
from sqlalchemy import select, update

from mybatisPlus.custom_plugin_orm import PluginUnavailableError, resolve_runtime_config
from mybatisPlus.tables.industrial_park import PluginTestRun, PluginTestTask, beijing_now
from mybatisPlus.tables.sqlcli import AsyncSessionLocal
from utils.getLogs import scheduled_task_logger

CALL_TIMEOUT = 40
DEFAULT_TEXTS = ["这是一段 TTS 自动化测试文本。"]
MINIMAX_BASE_PLUGIN = "minimax"

# 本项目按单进程 uvicorn 运行。整个任务加锁，不仅单次 HTTP 请求串行，任务间
# 也不会交错调用 MiniMax，从而避免并发过多。
_MINIMAX_TASK_LOCK = asyncio.Lock()


def task_texts(task) -> list:
    """取任务的待合成文本，兼容旧单轮 test_prompt；空则使用默认文本。"""
    texts = [str(p).strip() for p in (task.test_prompts or [])
             if str(p or "").strip()]
    if not texts and task.test_prompt:
        texts = [str(task.test_prompt).strip()]
    return texts or list(DEFAULT_TEXTS)


def build_minimax_payload(cfg: dict, text: str) -> dict:
    """与 utils.providers.tts.minimax 的请求参数保持一致，但不写缓存。"""
    params = cfg.get("params") or cfg.get("additional_param") or {}
    if not isinstance(params, dict):
        raise ValueError("MiniMax params 必须是 JSON 对象")
    payload = {
        "text": text,
        "stream": False,
        "voice_setting": {
            "voice_id": cfg.get("voice"),
            "speed": 1.0,
            "vol": 1,
            "pitch": 0,
        },
        "audio_setting": {
            "sample_rate": 16000,
            "bitrate": 128000,
            "format": "pcm",
            "channel": 1,
        },
        "subtitle_enable": False,
    }
    payload.update(params)
    return payload


async def request_minimax(cfg: dict, text: str) -> bytes:
    """单次真实 MiniMax API 调用，返回解码后的非空音频字节。

    故意不重试：测试应快速暴露并发限流等真实错误，重试可由用户重新运行任务。
    所有异常向上抛给调用方，避免 Provider 的静默重试吞错。
    """
    url = str(cfg.get("url") or "").strip()
    apikey = cfg.get("apikey")
    voice = cfg.get("voice")
    if not url:
        raise ValueError("MiniMax url 为空")
    if not apikey:
        raise ValueError("MiniMax apikey 为空")
    if not voice:
        raise ValueError("MiniMax voice 为空")

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {apikey}",
    }
    # 与现有 MiniMax Provider 的 TLS 行为一致；测试只发一次请求，不落盘。
    connector = aiohttp.TCPConnector(ssl=False)
    timeout = aiohttp.ClientTimeout(total=30)
    async with aiohttp.ClientSession(timeout=timeout, connector=connector) as session:
        async with session.post(url, json=build_minimax_payload(cfg, text),
                                headers=headers) as response:
            if response.status >= 400:
                body = (await response.text())[:300]
                raise RuntimeError(f"MiniMax HTTP {response.status}: {body}")
            try:
                resp = await response.json(content_type=None)
            except Exception as e:
                raise RuntimeError(f"MiniMax 返回无法解析的 JSON：{type(e).__name__}: {e}")

    if not isinstance(resp, dict):
        raise RuntimeError("MiniMax 返回的 JSON 不是对象")
    base_resp = resp.get("base_resp") or {}
    if not isinstance(base_resp, dict):
        raise RuntimeError("MiniMax base_resp 格式不正确")
    status_code = base_resp.get("status_code")
    if status_code not in (0, "0", None):
        raise RuntimeError(
            f"MiniMax 返回错误 {status_code}: {base_resp.get('status_msg') or '未知错误'}")
    data = resp.get("data") or {}
    if not isinstance(data, dict):
        raise RuntimeError("MiniMax data 格式不正确")
    audio = data.get("audio")
    if not isinstance(audio, str) or not audio.strip():
        raise RuntimeError("MiniMax 未返回非空 audio")
    try:
        audio_bytes = binascii.unhexlify(audio.strip())
    except (binascii.Error, ValueError) as e:
        raise RuntimeError(f"MiniMax audio 不是有效的十六进制数据：{e}")
    if not audio_bytes:
        raise RuntimeError("MiniMax audio 解码后为空")
    return audio_bytes


def _error_text(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"[:500]


async def _save_report(task_id: int, name: str, owner_id: int, trigger: str,
                       report: dict) -> dict:
    """与 LLM runner 相同的历史留档和任务最近结果回写。"""
    async with AsyncSessionLocal() as session:
        run = PluginTestRun(task_id=task_id, task_name=name, trigger=trigger,
                            run_time=beijing_now(), summary=report["summary"],
                            report=None, owner_id=owner_id)
        session.add(run)
        await session.flush()
        report["run_id"] = run.id
        run.report = report
        await session.execute(
            update(PluginTestTask).where(PluginTestTask.id == task_id).values(
                last_run_time=beijing_now(), last_trigger=trigger,
                last_summary=report["summary"], last_report=report))
        await session.commit()
    return report


async def _run_tts_task(task_id: int, trigger: str) -> dict:
    async with AsyncSessionLocal() as session:
        task = await session.scalar(select(PluginTestTask).filter_by(id=task_id))
        if not task or task.is_delete:
            raise ValueError(f"测试任务 #{task_id} 不存在")
        if (task.task_type or "LLM") != "TTS":
            raise ValueError(f"测试任务 #{task_id} 不是 TTS 任务")
        name = task.name
        desc = task.desc
        plugin_ids = list(task.plugin_ids or [])
        texts = task_texts(task)
        owner_id = task.owner_id
        notify_dingtalk = task.notify_dingtalk is not False

    if not plugin_ids:
        raise ValueError(f"测试任务 #{task_id} 没有选择 TTS 个性插件")

    items = []
    for pid in plugin_ids:
        started = time.perf_counter()
        item = {
            "plugin_id": pid, "plugin_name": f"#{pid}", "base_plugin": None,
            "url": None, "ok": False, "error": None, "seconds": 0.0, "calls": [],
        }
        try:
            async with AsyncSessionLocal() as session:
                cfg = await resolve_runtime_config(session, "TTS_CUSTOM", pid)
        except PluginUnavailableError as e:
            item["error"] = str(e)
            items.append(item)
            continue
        except Exception as e:
            item["error"] = f"插件配置解析异常 {_error_text(e)}"
            items.append(item)
            continue
        if not cfg:
            item["error"] = "插件不存在或类别不是 TTS"
            items.append(item)
            continue

        item["plugin_name"] = cfg.get("name") or f"#{pid}"
        item["base_plugin"] = cfg.get("type") or cfg.get("tag")
        item["url"] = cfg.get("url")
        runtime_tag = cfg.get("tag") or item["base_plugin"]
        if item["base_plugin"] != MINIMAX_BASE_PLUGIN or runtime_tag != MINIMAX_BASE_PLUGIN:
            item["error"] = "当前 TTS自动化测试仅支持 type/tag 均为 MiniMax 的个性插件"
            items.append(item)
            continue

        # 双层串行：插件之间、同一插件的文本之间都必须等待上一次请求完成。
        for index, text in enumerate(texts, start=1):
            call_started = time.perf_counter()
            call = {"index": index, "text": text, "ok": False,
                    "error": None, "audio_bytes": 0, "seconds": 0.0}
            try:
                audio = await asyncio.wait_for(
                    request_minimax(cfg, text), timeout=CALL_TIMEOUT)
                call["ok"] = True
                call["audio_bytes"] = len(audio)
            except asyncio.TimeoutError:
                call["error"] = f"第{index}条合成超时（>{CALL_TIMEOUT}s）"
            except Exception as e:
                call["error"] = f"第{index}条合成失败 {_error_text(e)}"
            call["seconds"] = round(time.perf_counter() - call_started, 2)
            item["calls"].append(call)
            if call["error"] and not item["error"]:
                item["error"] = call["error"]

        item["ok"] = bool(item["calls"]) and all(c["ok"] for c in item["calls"])
        item["seconds"] = round(time.perf_counter() - started, 2)
        items.append(item)
        scheduled_task_logger.info(
            f"TTS自动化测试 任务#{task_id} 插件#{pid}（{item['plugin_name']}）"
            f"{len(item['calls'])}条 → {'通过' if item['ok'] else '失败'} "
            f"{item['seconds']}s" + (f"：{item['error']}" if item["error"] else ""))

    ok_cnt = sum(1 for item in items if item["ok"])
    report = {
        "task_id": task_id, "task_type": "TTS", "task_name": name,
        "task_desc": desc, "trigger": trigger,
        "run_time": beijing_now().strftime("%Y-%m-%d %H:%M:%S"),
        "prompts": texts, "rules": [], "notify_dingtalk": notify_dingtalk,
        "items": items,
        "summary": {"total": len(items), "ok": ok_cnt, "fail": len(items) - ok_cnt},
    }
    return await _save_report(task_id, name, owner_id, trigger, report)


async def run_tts_task(task_id: int, trigger: str = "manual") -> dict:
    """串行执行一个 TTS 任务并留档；所有 TTS 任务共用同一进程内锁。"""
    async with _MINIMAX_TASK_LOCK:
        return await _run_tts_task(task_id, trigger)
