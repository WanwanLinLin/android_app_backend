# -*- coding：utf-8 -*-
"""第三方服务反向代理端点数据访问层（ProxyEndpoint）。

约定与其余 *_orm 一致：全部 async、返回 dict 或 GeneticResponse；
is_delete 历史可能为 NULL，过滤一律用 _alive 兼容；不使用数据库外键。

运行时解析（resolve）与后台管理（CRUD）分列：resolve 供
modules/service_proxy 的通配代理路由每次请求调用，只返回启用中的行。
"""
import json
import re

from sqlalchemy import select

from .tables.industrial_park import ProxyEndpoint, STATUS_ACTIVE, STATUS_OFF_SHELF
from .tables.sqlcli import AsyncSessionLocal
from utils.common.schema import GeneticResponse

# 端点 name 直接进对外 URL，限制为小写字母/数字/-/_，避免歧义与注入
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def _alive(m):
    return (m.is_delete.is_(None)) | (m.is_delete.is_(False))


def _ser(p: ProxyEndpoint) -> dict:
    return {"id": p.id, "name": p.name, "desc": p.desc, "category": p.category,
            "protocol": p.protocol, "upstream_url": p.upstream_url,
            "upstream_path": p.upstream_path,
            "forward_query": bool(p.forward_query) if p.forward_query is not None else False,
            "auth_required": (p.auth_required if p.auth_required is not None else True),
            "status": p.status or STATUS_ACTIVE,
            "create_time": p.create_time.strftime("%Y-%m-%d %H:%M:%S") if p.create_time else None,
            "update_time": p.update_time.strftime("%Y-%m-%d %H:%M:%S") if p.update_time else None}


def validate_endpoint(name: str, protocol: str, upstream_url: str, upstream_path: str):
    """新增/更新前的字段校验，返回错误信息（None 表示通过）。"""
    if not NAME_RE.match(name or ""):
        return "name 只能包含小写字母、数字、- 和 _，且以字母或数字开头"
    if protocol not in ("http", "ws"):
        return "protocol 只能是 http 或 ws"
    if protocol == "http" and not (upstream_url or "").startswith(("http://", "https://")):
        return "http 端点的 upstream_url 必须以 http:// 或 https:// 开头"
    if protocol == "ws" and not (upstream_url or "").startswith(("ws://", "wss://")):
        return "ws 端点的 upstream_url 必须以 ws:// 或 wss:// 开头"
    if (upstream_url or "").endswith("/"):
        return "upstream_url 不能以 / 结尾"
    if not (upstream_path or "").startswith("/"):
        return "upstream_path 必须以 / 开头"
    return None


async def resolve(name: str):
    """运行时解析：按 name 取启用中的端点，下架/不存在返回 None。"""
    async with AsyncSessionLocal() as session:
        p = await session.scalar(select(ProxyEndpoint).where(
            ProxyEndpoint.name == name, _alive(ProxyEndpoint)))
        if not p:
            return None
        # NULL 视为在售，与全局上下架语义一致（判定下架必须是 == off_shelf）
        if (p.status or STATUS_ACTIVE) == STATUS_OFF_SHELF:
            return None
        return _ser(p)


async def get_proxy_endpoint_list():
    async with AsyncSessionLocal() as session:
        rows = (await session.scalars(
            select(ProxyEndpoint).where(_alive(ProxyEndpoint))
            .order_by(ProxyEndpoint.id.desc()))).all()
        return {"rows": [_ser(r) for r in rows], "total": len(rows)}


async def get_proxy_endpoint(endpoint_id: int):
    async with AsyncSessionLocal() as session:
        p = await session.get(ProxyEndpoint, endpoint_id)
        if not p or p.is_delete:
            return None
        return _ser(p)


async def _name_taken(name: str, exclude_id: int = None):
    async with AsyncSessionLocal() as session:
        stmt = select(ProxyEndpoint.id).where(ProxyEndpoint.name == name, _alive(ProxyEndpoint))
        if exclude_id is not None:
            stmt = stmt.where(ProxyEndpoint.id != exclude_id)
        return (await session.scalar(stmt)) is not None


async def add_proxy_endpoint(name: str, protocol: str, upstream_url: str, upstream_path: str,
                             desc: str = None, category: str = "ASR",
                             forward_query: bool = False, auth_required: bool = True):
    err = validate_endpoint(name, protocol, upstream_url, upstream_path)
    if err:
        return GeneticResponse(code=400, msg=err)
    if await _name_taken(name):
        return GeneticResponse(code=400, msg=f"端点名 {name} 已存在")
    async with AsyncSessionLocal() as session:
        session.add(ProxyEndpoint(name=name, desc=desc, category=category, protocol=protocol,
                                  upstream_url=upstream_url, upstream_path=upstream_path,
                                  forward_query=forward_query, auth_required=auth_required,
                                  status=STATUS_ACTIVE))
        await session.commit()
        return GeneticResponse()


async def update_proxy_endpoint(endpoint_id: int, **fields):
    p = await get_proxy_endpoint(endpoint_id)
    if not p:
        return GeneticResponse(code=400, msg="data not exist")
    merged = {**p, **{k: v for k, v in fields.items() if v is not None}}
    err = validate_endpoint(merged["name"], merged["protocol"],
                            merged["upstream_url"], merged["upstream_path"])
    if err:
        return GeneticResponse(code=400, msg=err)
    if await _name_taken(merged["name"], exclude_id=endpoint_id):
        return GeneticResponse(code=400, msg=f"端点名 {merged['name']} 已被占用")
    async with AsyncSessionLocal() as session:
        row = await session.get(ProxyEndpoint, endpoint_id)
        for k, v in fields.items():
            if v is not None:
                setattr(row, k, v)
        await session.commit()
        return GeneticResponse()


async def delete_proxy_endpoint(endpoint_id: int):
    async with AsyncSessionLocal() as session:
        row = await session.get(ProxyEndpoint, endpoint_id)
        if not row:
            return GeneticResponse(code=400, msg="data not exist")
        row.is_delete = True
        await session.commit()
        return GeneticResponse()


async def set_proxy_endpoint_shelf(endpoint_id: int, status: str):
    async with AsyncSessionLocal() as session:
        row = await session.get(ProxyEndpoint, endpoint_id)
        if not row:
            return GeneticResponse(code=400, msg="data not exist")
        row.status = status
        await session.commit()
        return GeneticResponse()
