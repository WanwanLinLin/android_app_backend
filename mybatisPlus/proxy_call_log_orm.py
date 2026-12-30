# -*- coding: utf-8 -*-
"""服务代理 API Key 调用日志的数据访问层。

日志是只追加的审计数据：不保存明文 API Key，也不提供删除接口。
列表按调用开始时间倒序，再按 id 倒序，保证同一时间的记录也有稳定顺序。
"""
from sqlalchemy import func, select

from .tables.industrial_park import ProxyApiCallLog, UserApiKey
from .tables.sqlcli import AsyncSessionLocal


def _ser(log: ProxyApiCallLog) -> dict:
    return {
        "id": log.id,
        "endpoint_id": log.endpoint_id,
        "endpoint_name": log.endpoint_name,
        "endpoint_desc": log.endpoint_desc,
        "protocol": log.protocol,
        "api_key_id": log.api_key_id,
        "api_key_name": log.api_key_name,
        "key_prefix": log.key_prefix,
        "owner_name": log.owner_name,
        "call_time": log.call_time.strftime("%Y-%m-%d %H:%M:%S") if log.call_time else None,
        "duration_ms": round(float(log.duration_ms or 0), 3),
    }


async def record_proxy_call(endpoint_id: int, endpoint_name: str, endpoint_desc: str,
                            protocol: str, api_key_id: int, api_key_name: str,
                            key_prefix: str, owner_name: str, call_time, duration_ms: float):
    """写入一条已鉴权的代理调用日志；调用方负责捕获写入异常，避免影响转发。"""
    async with AsyncSessionLocal() as session:
        session.add(ProxyApiCallLog(
            endpoint_id=endpoint_id, endpoint_name=endpoint_name,
            endpoint_desc=endpoint_desc, protocol=protocol,
            api_key_id=api_key_id, api_key_name=api_key_name,
            key_prefix=key_prefix, owner_name=owner_name,
            call_time=call_time, duration_ms=duration_ms))
        await session.commit()


async def get_proxy_call_log_list(page: int = 1, size: int = 20, user_id: int = None):
    """分页查询调用日志，默认第一页且最新记录在前。

    user_id 不为 None 时只返回该用户创建的 API Key 的日志；不过滤 key 的
    is_delete，确保已软删 key 的历史调用记录仍对归属用户可见。
    """
    page = max(int(page or 1), 1)
    size = min(max(1, int(size or 20)), 100)
    async with AsyncSessionLocal() as session:
        count_stmt = select(func.count()).select_from(ProxyApiCallLog)
        stmt = select(ProxyApiCallLog)
        if user_id is not None:
            key_join = UserApiKey.id == ProxyApiCallLog.api_key_id
            owner_condition = UserApiKey.created_by == user_id
            count_stmt = count_stmt.join(UserApiKey, key_join).where(owner_condition)
            stmt = stmt.join(UserApiKey, key_join).where(owner_condition)
        total = await session.scalar(count_stmt) or 0
        rows = (await session.scalars(
            stmt.order_by(ProxyApiCallLog.call_time.desc(), ProxyApiCallLog.id.desc())
            .offset((page - 1) * size).limit(size))).all()
        return {"rows": [_ser(row) for row in rows], "total": total}
