from fastapi.staticfiles import StaticFiles

import traceback
from contextlib import asynccontextmanager
from fastapi.responses import JSONResponse
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from setting import config_data, get_service
from threading import Thread
from modules.user.views import router as user_router
from modules.tts.views import router as tts_router
from modules.llm.views import router as llm_router
from modules.asr.views import router as asr_router
from modules.stream.views import router as stream_router
from modules.video.views import router as video_router
from modules.figure.views import router as figure_router
from modules.chat_template.views import router as chat_template_router
from modules.base_plugin.views import router as base_plugin_router
from modules.custom_plugin.views import router as custom_plugin_router
from modules.session.views import router as session_router
from modules.connect_check.views import router as connect_check_router
from modules.llm_test.views import router as llm_test_router
from modules.kb.views import router as kb_router
from modules.jev.views import router as jev_router
from modules.rhn_workflow.views import router as rhn_workflow_router
from modules.service_proxy.views import router as service_proxy_router
from utils.apierror import AdminRequiredError, JwtAuthError
from utils.getLogs import LOG


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 服务代理：全局 httpx 连接池挂到 app.state，proxy_pass 复用之。
    # 不挂则 fastapi_reverse_proxy 每请求 fallback 新建 AsyncClient，
    # 单次 HTTP 代理多 ~20ms 建池/拆池开销（2026-11-27 实测）。
    from fastapi_reverse_proxy import create_httpx_client, close_httpx_client
    await create_httpx_client(app)
    # LLM 自动化测试定时调度器：uvicorn 事件循环内的后台协程，无额外线程
    from utils.plugin_test.scheduler import start_scheduler
    start_scheduler()
    # 知识库：中断解析恢复 + ES 连接预热（失败不阻断启动）
    try:
        from utils.kb.tasks import recover_interrupted
        await recover_interrupted()
    except Exception as e:
        from utils.getLogs import kb_logger
        kb_logger.error(f"kb 启动恢复失败: {e}")
    yield
    try:
        await close_httpx_client(app)
    except Exception:
        pass
    try:
        from utils.kb.es_client import close_es
        from utils.kb.minio_client import close_client
        await close_es()
        await close_client()
    except Exception:
        pass
    try:
        # 异步日志优雅关停放最后：上面关停过程产生的日志也要刷盘
        from utils.getLogs import shutdown_logging
        shutdown_logging()
    except Exception:
        pass


app = FastAPI(title="数字人对话通用接口文档", docs_url="/digitalhuman/api/v1",
              lifespan=lifespan)

app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
app.mount("/static", StaticFiles(directory="static"), name="static")
app.include_router(user_router)
app.include_router(tts_router)
app.include_router(llm_router)
app.include_router(asr_router)
app.include_router(stream_router)
app.include_router(video_router)
app.include_router(figure_router)
app.include_router(chat_template_router)
app.include_router(base_plugin_router)
app.include_router(custom_plugin_router)
app.include_router(session_router)
app.include_router(connect_check_router)
app.include_router(llm_test_router)
app.include_router(kb_router)
app.include_router(jev_router)
app.include_router(rhn_workflow_router)
app.include_router(service_proxy_router)


@app.exception_handler(JwtAuthError)
async def jwt_auth_exception_handler(request, exc: Exception):
    return JSONResponse(
            status_code=200,
            content={"code": 401, "msg": "Not authenticated", "data": None}
        )


@app.exception_handler(AdminRequiredError)
async def admin_required_exception_handler(request, exc: Exception):
    """资源池写操作要求 role=admin，非管理员账号触发时返回 403。"""
    return JSONResponse(
            status_code=200,
            content={"code": 403, "msg": "需要管理员权限", "data": None}
        )


# 处理所有异常
@app.exception_handler(Exception)
async def global_exception_handler(request, exc: Exception):
    tb_str = traceback.format_exc()
    # 完整堆栈落日志：此前只回给前端截断信息且不写日志，线上偶发 500 无法事后排查
    LOG(f"未处理异常 {request.method} {request.url.path}: {exc}\n{tb_str}", "ERROR")
    return JSONResponse(
        status_code=200,
        content={"code": 500, "msg": f"Internal Server Error: {str(exc)}, {tb_str[-150:]}", "data": None}
    )


if __name__ == "__main__":
    # 端口固定在 common 段（历史 SERVICES[0] 位置索引在 2026-11-23 新增 kb 段后已错位）
    uvicorn.run(app, host="0.0.0.0", port=get_service("common")["port"])