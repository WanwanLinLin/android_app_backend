# -*- coding：utf-8 -*-
"""服务代理鉴权：复用账号级 API Key（UserApiKey，sk-xxx）。

与知识库开放接口 utils/api_key_auth.current_api_key 完全同一套 key 与
校验口径，只是这里 HTTP 与 WebSocket 两条链路都要用，而 WebSocket 无法
走 HTTPHeader 依赖注入，故单独收口成本函数。

凭证来源两个，任一命中即放行（不是「只认其中一个」）：
  - Authorization: Bearer sk-xxx —— HTTP 与既有终端的主口径；
  - query ?apikey=sk-xxx        —— 浏览器原生 WebSocket 握手带不了自定义
    Header，故为此场景开放（2026-11-27 用户拍板），WS 场景实际只有这一条可用。

安全口径与 current_api_key 一致：sk- 前缀 + SHA256 命中 + 启用中；
失败统一抛 JwtAuthError（HTTP 全局处理器返回 code=401），不区分
「key 不存在 / 已停用」，不给探测者反馈。
"""
from utils.api_key_auth import hash_key, KEY_PREFIX
from utils.apierror import JwtAuthError


def _candidates(apikey_query, authorization):
    """按优先级给出待校验的候选明文（Header 优先，query 兜底）。

    Header 优先的必要性（2026-12-03 线上实测踩到）：调用方 URL 里带了无关或
    占位的 ?apikey=xxx 时，若把 query 当唯一口径会把合法的 Bearer 顶掉导致
    误判 401；改为逐个尝试、任一有效即通过，两种传法都能正常工作。
    """
    out = []
    if authorization and authorization.startswith("Bearer "):
        v = authorization[len("Bearer "):].strip()
        if v:
            out.append(v)
    if apikey_query:
        v = apikey_query.strip()
        if v and v not in out:
            out.append(v)
    return out


async def check_service_proxy_key(apikey_query=None, authorization=None):
    """校验 API Key，返回归属记录 dict（id/name/created_by/owner_name）。

    Header 与 query 两种传法都接受，任一命中即放行（见模块说明）。都不命中
    抛 JwtAuthError。

    apikey 值只用于本地校验，端点默认 forward_query=False 不会转发给上游；
    但 uvicorn 访问日志会记录完整 query，用 query 传 key 会落访问日志，
    浏览器调试场景可接受，高敏环境仍建议 Header 方式。
    """
    from mybatisPlus import api_key_orm

    for plain in _candidates(apikey_query, authorization):
        if not plain.startswith(KEY_PREFIX):
            continue
        rec = await api_key_orm.get_api_key_by_hash(hash_key(plain))
        if rec:
            return rec
    raise JwtAuthError()
