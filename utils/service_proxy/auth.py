# -*- coding：utf-8 -*-
"""服务代理鉴权：复用账号级 API Key（UserApiKey，sk-xxx）。

与知识库开放接口 utils/api_key_auth.current_api_key 完全同一套 key 与
校验口径，只是这里 HTTP 与 WebSocket 两条链路都要用，而 WebSocket 无法
走 HTTPHeader 依赖注入，故单独收口成本函数。凭证口径：WS 以 query
?apikey=sk-xxx 为主（浏览器握手带不了自定义 Header），HTTP/旧终端兼容
Authorization: Bearer sk-xxx，query 优先。

安全口径与 current_api_key 一致：sk- 前缀 + SHA256 命中 + 启用中；
失败统一抛 JwtAuthError（HTTP 全局处理器返回 code=401），不区分
「key 不存在 / 已停用」，不给探测者反馈。
"""
from utils.api_key_auth import hash_key, KEY_PREFIX
from utils.apierror import JwtAuthError


async def check_service_proxy_key(apikey_query=None, authorization=None):
    """校验 API Key，返回归属记录 dict（id/name/created_by/owner_name）。

    WS 链路以 query 参数 ?apikey=sk-xxx 为主口径（浏览器原生 WebSocket
    握手无法携带自定义 Header，2026-11-27 用户拍板改为此方式）；
    Authorization: Bearer sk-xxx 保留兼容（HTTP 与旧终端）。两者都缺、
    格式错或不命中一律抛 JwtAuthError。

    apikey 值只用于本地校验，端点默认 forward_query=False 不会转发给
    上游；但 uvicorn 访问日志会记录完整 query，key 会落访问日志，
    浏览器调试场景可接受，高敏环境仍建议 Header 方式。
    """
    plain = None
    if apikey_query:
        plain = apikey_query.strip()
    elif authorization and authorization.startswith("Bearer "):
        plain = authorization[len("Bearer "):].strip()
    if not plain or not plain.startswith(KEY_PREFIX):
        raise JwtAuthError()
    from mybatisPlus import api_key_orm
    rec = await api_key_orm.get_api_key_by_hash(hash_key(plain))
    if not rec:
        raise JwtAuthError()
    return rec
