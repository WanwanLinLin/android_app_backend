# -*- coding: utf-8 -*-
"""JEV 决策模型（Beta）后台接口（JWT 鉴权，知识库模块下的新类别页面）。

JEV 是「单步决策打分」服务，不是对话模型：入参全是文本，出参是候选项上的
概率分布 + argmax 选择，协议 id `jev27-bare-v1`（接口说明 my_tasks/Jev-Api.md）。
因此不复用 utils/providers/llm（openai 兼容 chat 形态），单独一个薄转发层。

服务地址等配置在 config.yaml THIRD_PARTY_SERVICES -> generic_llm，条目按
`type: decide` 标记识别（JEV-Decide），与同段的对话模型条目区分。

三条口径（都踩过或文档明确警告，勿改）：
  - httpx 客户端必须 trust_env=False：该服务只能直连局域网，一旦环境里存在
    http_proxy/ALL_PROXY，请求会被代理吃掉、表现为长时间挂死后超时。
  - 只放通 kind=choice（schema 已校验）。上游仍接受 noul/score 与图片，但官方
    声明结果不保证，接入层直接挡掉。
  - 上游错误只有一个形状 {"error":{"message","type","code"}}，code 恒等于 HTTP
    状态码（404/500/502 也一样，type 恒 BadRequestError），故按 code 分支透出。

`/health` 是静态应答、不探测后端，后端挂了照样 200，不能当模型就绪信号；就绪与否
以 decide 实际调用为准。

**地址不外泄（勿改）**：服务地址是内网部署信息，一律不下发前端。上游 `/health`
与 `/v1/decide/info` 都会回显 `backend`（llama-server 的 127.0.0.1 地址），本层
`_jev_info` 逐字段白名单取数、把它丢弃；所有面向前端的错误文本过 `mask_addr()`
脱敏（httpx 异常文本、上游 502 的 `backend /completion -> ...` 都可能带 host:port）。
完整地址只写日志。
"""
import re
import time

import httpx

from . import schema
from fastapi import APIRouter, status, Depends
from utils.admin_auth import current_admin
from utils.common.schema import GeneticResponse
from utils.getLogs import LOG
from setting import config_data

router = APIRouter(responses={status.HTTP_404_NOT_FOUND: {"description": "Not found"}})

CONFIG_KEY = "JEV-Decide"
DEFAULT_TIMEOUT = 60.0

# 上游 /v1/decide/info 的字段白名单：只下发前端要用的能力参数。
# 刻意不含 backend（llama-server 的内网地址）与 endpoints（内部路由清单）——
# 用白名单而不是剔除法，上游以后加字段也不会顺手漏出去。
INFO_FIELDS = ("protocol", "model", "kinds", "max_options", "native_choice_options",
               "temperatures", "threshold", "mix", "strategies", "thinking", "images")

# 地址脱敏：完整 URL / IPv4[:port] / localhost[:port] / 内网域名[:port]
_ADDR_RE = re.compile(
    r"(?:[a-z][a-z0-9+.-]*://[^\s\"'，,;；)）]+)"
    r"|(?:\b(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?\b)"
    r"|(?:\blocalhost(?::\d{1,5})?\b)"
    r"|(?:\b[\w-]+(?:\.[\w-]+)*\.(?:local|internal|lan|localdomain)(?::\d{1,5})?\b)",
    re.IGNORECASE,
)
MASKED = "[内部地址]"


def mask_addr(text) -> str:
    """把文本里的内网地址打成占位符（只用于下发前端；日志写原文）。

    httpx 的异常文本带 URL，上游 502 的 message 形如
    `backend /completion -> HTTP 503 ...` 也可能带 host:port，两者都会经这里。
    """
    if not isinstance(text, str):
        return text
    return _ADDR_RE.sub(MASKED, text)


def scrub(obj):
    """递归脱敏响应体里的字符串（防御上游响应中意外的地址字段）。"""
    if isinstance(obj, str):
        return mask_addr(obj)
    if isinstance(obj, list):
        return [scrub(v) for v in obj]
    if isinstance(obj, dict):
        return {k: scrub(v) for k, v in obj.items()}
    return obj


_clients: dict = {}


def get_jev_conf() -> dict:
    """取 config.yaml THIRD_PARTY_SERVICES -> generic_llm 下的 JEV 决策模型条目。

    该配置项是列表嵌 dict（同 get_service 的访问方式），逐项探测；条目按
    type == "decide" 识别，兼容按固定键名 JEV-Decide 命中。
    """
    for svc in config_data["THIRD_PARTY_SERVICES"]:
        generic = svc.get("generic_llm") if isinstance(svc, dict) else None
        if not generic:
            continue
        for key, conf in generic.items():
            if isinstance(conf, dict) and (conf.get("type") == "decide" or key == CONFIG_KEY):
                if not conf.get("base_url"):
                    raise KeyError(f"generic_llm.{key} 缺少 base_url")
                return conf
    raise KeyError(f"config.yaml THIRD_PARTY_SERVICES.generic_llm 缺少 JEV 决策模型条目（type: decide）")


def _client(conf: dict) -> httpx.AsyncClient:
    """按 base_url 复用 AsyncClient（避免每请求重建连接池）。

    trust_env=False：屏蔽环境里的 *_proxy，局域网必须直连（见模块 docstring）。
    """
    base = conf["base_url"].rstrip("/")
    if base not in _clients:
        timeout = float(conf.get("timeout") or DEFAULT_TIMEOUT)
        # 重试次数在 transport 上配（AsyncClient 无 max_retries 参数）：决策打分不做
        # 自动重试，避免超时/半路失败的请求在上游重复排队、概率读数被二次覆盖
        transport = httpx.AsyncHTTPTransport(retries=0)
        _clients[base] = httpx.AsyncClient(base_url=base, trust_env=False,
                                           timeout=httpx.Timeout(timeout), transport=transport)
    return _clients[base]


def _upstream_error(resp: httpx.Response) -> str:
    """上游错误体取 message，取不到时退回状态码 + 原文片段（均脱敏后再下发）。"""
    try:
        err = (resp.json() or {}).get("error") or {}
        msg = err.get("message")
        if msg:
            return mask_addr(msg)
    except Exception:
        pass
    return mask_addr(f"HTTP {resp.status_code}: {resp.text[:200]}")


def _validate(info: schema.JevDecideModel) -> str:
    """入参校验，返回错误信息（None=通过）。

    在上层挡而不调上游，是为了统一返回 {code:400,msg}（FastAPI 的 422 结构前端
    读不出人话）。候选项上限取上游 /v1/decide/info 的 max_options，由上游自己判，
    这里不硬编码（分词器变了上限会变）。
    """
    if info.kind not in (None, "choice"):
        return 'JEV 决策模型只支持 kind="choice"（noul/score 不在支持范围内）'
    if not info.question.strip():
        return "问题不能为空"
    options = [str(o).strip() for o in (info.options or [])]
    if len(options) < 2:
        return "候选项至少需要 2 条"
    if any(not o for o in options):
        return "候选项不能为空文本"
    if len(set(options)) != len(options):
        return "候选项有重复文本，概率分布会串位"
    if info.thinking not in (None, "default", "off", "auto", "on"):
        return "thinking 只能是 off / auto / on / default"
    if info.strategy not in (None, "single", "tournament", "permute"):
        return "strategy 只能是 single / tournament / permute"
    return None


@router.get("/v1/jev/info", summary="JEV决策模型服务信息与连通性", tags=["通用接口"])
async def _jev_info(admin: dict = Depends(current_admin)):
    """读上游 GET /v1/decide/info 与 GET /health，返回能力参数与服务状态。

    服务不可达时不报错，返回 reachable=false + error，页面据此显示离线态。
    下发字段走 INFO_FIELDS 白名单；base_url / backend / endpoints 一律不外泄。
    """
    try:
        conf = get_jev_conf()
    except KeyError as e:
        return GeneticResponse(code=400, msg=str(e.args[0] if e.args else e))
    client = _client(conf)
    data = {
        "display_name": conf.get("display_name") or "JEV决策模型(Beta)",
        "model_conf": conf.get("model"),
        "reachable": False,
        "error": None,
        "info": None,
        "health": None,
    }
    try:
        start = time.perf_counter()
        resp = await client.get("/v1/decide/info")
        data["latency_ms"] = round((time.perf_counter() - start) * 1000, 1)
        if resp.status_code != 200:
            data["error"] = _upstream_error(resp)
            return GeneticResponse(data=data)
        data["reachable"] = True
        raw = resp.json() or {}
        # 白名单取字段（丢弃 backend 内网地址），再整体 scrub 一遍兜底
        data["info"] = scrub({k: raw[k] for k in INFO_FIELDS if k in raw})
        try:
            h = await client.get("/health")
            # /health 回显 {status, protocol, backend}，只取 status
            data["health"] = {"status": (h.json() or {}).get("status")} if h.status_code == 200 else None
        except Exception:
            data["health"] = None
    except httpx.HTTPError as e:
        # 日志留完整地址方便排查，下发前端的文本脱敏
        LOG(f"JEV /v1/decide/info 不可达（{conf['base_url']}）: {e}", "WARN")
        data["error"] = mask_addr(f"{e.__class__.__name__}: {e}")
    return GeneticResponse(data=data)


@router.post("/v1/jev/decide", summary="JEV单步决策打分（kind=choice）", tags=["通用接口"])
async def _jev_decide(info: schema.JevDecideModel, admin: dict = Depends(current_admin)):
    """把问题 + 候选项转给 JEV，拿回概率分布与 argmax 选择（原样透传响应）。

    入参只带有值字段，其余交上游取默认值，避免版本升级时默认值两处漂移。
    """
    try:
        conf = get_jev_conf()
    except KeyError as e:
        return GeneticResponse(code=400, msg=str(e.args[0] if e.args else e))
    err = _validate(info)
    if err:
        return GeneticResponse(code=400, msg=err)
    payload = {"kind": "choice", "question": info.question.strip(),
               "options": [str(o).strip() for o in info.options]}
    if info.state:
        payload["state"] = info.state
    if info.thinking and info.thinking != "default":
        payload["thinking"] = info.thinking
    for k in ("threshold", "think_budget", "return_reasoning", "strategy",
              "system2_only", "chat_template_kwargs", "debug"):
        v = getattr(info, k)
        if v is not None:
            payload[k] = v
    client = _client(conf)
    start = time.perf_counter()
    try:
        resp = await client.post("/v1/decide", json=payload)
    except httpx.HTTPError as e:
        LOG(f"JEV /v1/decide 调用失败（{conf['base_url']}）: {e}", "ERROR")
        return GeneticResponse(code=502, msg=f"JEV 服务不可达：{mask_addr(f'{e.__class__.__name__}: {e}')}")
    elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
    if resp.status_code != 200:
        # 上游 code 恒等于 HTTP 状态码，直接按状态码分支透出 message（已脱敏）
        LOG(f"JEV /v1/decide 返回 {resp.status_code}: {_upstream_error(resp)}", "WARN")
        return GeneticResponse(code=resp.status_code, msg=_upstream_error(resp))
    body = scrub(resp.json())
    body["proxy_elapsed_ms"] = elapsed_ms
    return GeneticResponse(data=body)
