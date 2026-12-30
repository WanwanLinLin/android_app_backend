# -*- coding：utf-8 -*-
"""第三方服务反向代理（apikey 鉴权，端点表驱动）。

把「自身没有真实鉴权」的第三方服务收口到平台统一入口后放行：调用方持
平台账号级 API Key（UserApiKey，管理接口 /v1/user/apikey/* 签发），校验
通过才转发。WS 入口凭证以 query ?apikey=sk-xxx 为主（浏览器原生
WebSocket 握手无法携带自定义 Header）；HTTP 与旧终端兼容
Authorization: Bearer sk-xxx，query 优先。代理目标存 ProxyEndpoint 表，
每个第三方接口一行，后台 /v1/proxy-endpoint/* 维护，无需改代码即可接入新服务。

运行时入口（两条通配路由，按端点 protocol 分发）：
  WS   /v1/proxy/{name}  → 上游（upstream_url + upstream_path 渲染结果）
  HTTP /v1/proxy/{name}  → 同上（任意方法，multipart/JSON 流式透传）

转发实现用 fastapi-reverse-proxy，三个关键口径：
  - WS 前把 scope["subprotocols"] 的空列表归一为 None。库的选择逻辑是
    `subprotocols or scope.get("subprotocols")`，而 ASGI 对「客户端未请求子
    协议」给的是空列表 []，[] 兜底后仍是 []，库把空列表传给 websockets 会
    发送空的 Sec-WebSocket-Protocol 头，上游 uvicorn 直接以 400 拒绝握手
    （fastapi-reverse-proxy 0.4.1 bug，2026-11-27 实测）；None 则不发送该头。
  - WS 必须 override_headers={}：不把客户端原始请求头转发给第三方——
    其中 Authorization 带着平台 apikey，绝不能泄露给上游服务。
  - forward_query 默认 False：调用方 query 不带到上游（同理防平台参数
    泄露），上游参数由端点配置 upstream_path 显式声明。
"""
import time
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request, WebSocket, status
from fastapi.responses import StreamingResponse

from . import schema
from utils.service_proxy.auth import check_service_proxy_key
from utils.admin_auth import current_admin, is_admin, require_admin
from utils.common.schema import GeneticResponse
from utils.getLogs import LOG
from mybatisPlus import proxy_call_log_orm
from mybatisPlus import proxy_endpoint_orm
from mybatisPlus.tables.industrial_park import beijing_now

router = APIRouter(responses={status.HTTP_404_NOT_FOUND: {"description": "Not found"}})


def _render_path(ep: dict, query, owner_name: str = None) -> str:
    """渲染上游路径：支持 {uid} 占位符（调用方 query 的 uid，缺省用 apikey 归属者名）。"""
    path = ep["upstream_path"]
    if "{uid}" in path:
        uid = (query.get("uid") if query else None) or owner_name or "proxy"
        path = path.replace("{uid}", quote(uid, safe=""))
    return path


def _call_log_context(ep: dict, rec: dict, call_time):
    """只在有效 apikey 鉴权后创建日志上下文，不保存明文 key。"""
    if not rec:
        return None
    return {
        "endpoint_id": ep["id"],
        "endpoint_name": ep["name"],
        "endpoint_desc": ep.get("desc"),
        "protocol": ep["protocol"],
        "api_key_id": rec["id"],
        "api_key_name": rec.get("name"),
        "key_prefix": rec.get("key_prefix") or "",
        "owner_name": rec.get("owner_name"),
        "call_time": call_time,
    }


async def _save_call_log(context: dict, started):
    """写入日志失败只告警，绝不影响上游代理结果。"""
    if not context:
        return
    try:
        await proxy_call_log_orm.record_proxy_call(
            **context,
            duration_ms=round((time.perf_counter() - started) * 1000, 3))
    except Exception as exc:
        LOG(f"service_proxy API调用日志写入失败: {exc}", "WARN")


async def _stream_with_call_log(body_iterator, context, started):
    """流式响应结束（含异常/disconnect）后再写入，时长包含响应体传输。"""
    try:
        async for chunk in body_iterator:
            yield chunk
    finally:
        try:
            close = getattr(body_iterator, "aclose", None)
            if close is not None:
                await close()
        finally:
            await _save_call_log(context, started)


# ===================== 运行时代理入口 =====================

@router.websocket("/v1/proxy/{name}")
async def proxy_websocket(websocket: WebSocket, name: str):
    """WS 代理入口：查端点 → apikey 鉴权 → 双向透传到上游。"""
    call_time = beijing_now()
    started = time.perf_counter()
    ep = await proxy_endpoint_orm.resolve(name)
    if not ep or ep["protocol"] != "ws":
        # 尚未 accept，close 即拒绝握手（HTTP 403）
        await websocket.close(code=1008, reason="endpoint not found")
        return
    owner = None
    rec = None
    if ep["auth_required"]:
        try:
            # WS 鉴权口径：query ?apikey=sk-xxx 为主（浏览器握手带不了 Header），
            # Authorization: Bearer 保留兼容
            rec = await check_service_proxy_key(websocket.query_params.get("apikey"),
                                                websocket.headers.get("authorization"))
            owner = rec.get("owner_name")
        except Exception:
            LOG(f"service_proxy WS 鉴权失败: /v1/proxy/{name}", "WARN")
            await websocket.close(code=1008, reason="invalid apikey")
            return
    log_context = _call_log_context(ep, rec, call_time)
    from fastapi_reverse_proxy import proxy_pass_websocket
    # 库 bug 规避：scope 里的空列表会让上游收到空 Sec-WebSocket-Protocol 头
    # 而 400 拒绝握手，归一为 None（= 不发送该头）；客户端真要子协议则原样保留
    if not websocket.scope.get("subprotocols"):
        websocket.scope["subprotocols"] = None
    try:
        await proxy_pass_websocket(websocket, host=ep["upstream_url"],
                                   path=_render_path(ep, websocket.query_params, owner),
                                   forward_query=ep["forward_query"], override_headers={})
    finally:
        # WS 的调用时长按连接存续时间统计；连接关闭/异常退出后落库。
        await _save_call_log(log_context, started)


@router.api_route("/v1/proxy/{name}",
                  methods=["GET", "POST", "PUT", "DELETE", "PATCH"],
                  summary="第三方服务 HTTP 代理入口（apikey 鉴权）", tags=["服务代理"])
async def proxy_http(name: str, request: Request):
    """HTTP 代理入口：查端点 → apikey 鉴权 → 流式透传（响应原样回传）。"""
    call_time = beijing_now()
    started = time.perf_counter()
    ep = await proxy_endpoint_orm.resolve(name)
    if not ep or ep["protocol"] != "http":
        return GeneticResponse(code=404, msg="代理服务端点不存在或已下架")
    owner = None
    rec = None
    if ep["auth_required"]:
        # HTTP 口径不变：Header Bearer 为主，同样兼容 ?apikey=
        rec = await check_service_proxy_key(request.query_params.get("apikey"),
                                            request.headers.get("authorization"))
        owner = rec.get("owner_name")
    log_context = _call_log_context(ep, rec, call_time)
    from fastapi_reverse_proxy import proxy_pass
    try:
        response = await proxy_pass(request, host=ep["upstream_url"],
                                    path=_render_path(ep, request.query_params, owner),
                                    forward_query=ep["forward_query"])
        if isinstance(response, StreamingResponse):
            if log_context is not None:
                # proxy_pass 返回后上游响应仍在流式传输，包装 body iterator 以统计完整耗时。
                response.body_iterator = _stream_with_call_log(
                    response.body_iterator, log_context, started)
        else:
            await _save_call_log(log_context, started)
        return response
    except BaseException:
        # 上游连接/响应头失败也保留审计记录，并原样抛出异常。
        await _save_call_log(log_context, started)
        raise


# ===================== API调用日志（登录用户，普通用户仅看自己的 key）=====================

@router.get("/v1/proxy-call-log/list", summary="API调用日志分页列表", tags=["服务代理"])
async def _list_proxy_call_logs(info: schema.ProxyCallLogQuery = Depends(),
                                admin: dict = Depends(current_admin)):
    user_id = None if is_admin(admin) else admin["id"]
    return GeneticResponse(data=await proxy_call_log_orm.get_proxy_call_log_list(
        page=info.page, size=info.size, user_id=user_id))


# ===================== 端点管理（仅管理员，JWT）=====================

@router.get("/v1/proxy-endpoint/list", summary="代理端点列表", tags=["服务代理"])
async def _list_endpoints(admin: dict = Depends(require_admin)):
    return GeneticResponse(data=await proxy_endpoint_orm.get_proxy_endpoint_list())


@router.post("/v1/proxy-endpoint/add", summary="添加代理端点", tags=["服务代理"])
async def _add_endpoint(info: schema.AddProxyEndpointModel, admin: dict = Depends(require_admin)):
    return await proxy_endpoint_orm.add_proxy_endpoint(**info.model_dump())


@router.get("/v1/proxy-endpoint/get/{id}", summary="获取一个代理端点", tags=["服务代理"])
async def _get_endpoint(id: int, admin: dict = Depends(require_admin)):
    data = await proxy_endpoint_orm.get_proxy_endpoint(id)
    if data:
        return GeneticResponse(data=data)
    return GeneticResponse(code=400, msg="data not exist")


@router.post("/v1/proxy-endpoint/update/{id}", summary="更新代理端点", tags=["服务代理"])
async def _update_endpoint(id: int, info: schema.UpdateProxyEndpointModel,
                           admin: dict = Depends(require_admin)):
    return await proxy_endpoint_orm.update_proxy_endpoint(id, **info.model_dump(exclude_none=True))


@router.post("/v1/proxy-endpoint/delete/{id}", summary="删除代理端点（软删除）", tags=["服务代理"])
async def _delete_endpoint(id: int, admin: dict = Depends(require_admin)):
    return await proxy_endpoint_orm.delete_proxy_endpoint(id)


@router.post("/v1/proxy-endpoint/offShelf/{id}", summary="下架代理端点", tags=["服务代理"])
async def _off_shelf(id: int, admin: dict = Depends(require_admin)):
    return await proxy_endpoint_orm.set_proxy_endpoint_shelf(id, "off_shelf")


@router.post("/v1/proxy-endpoint/onShelf/{id}", summary="上架代理端点", tags=["服务代理"])
async def _on_shelf(id: int, admin: dict = Depends(require_admin)):
    return await proxy_endpoint_orm.set_proxy_endpoint_shelf(id, "active")
