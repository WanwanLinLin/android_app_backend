# -*- coding：utf-8 -*-
"""代理端点建表 + 初始数据脚本（幂等，仅创建 ProxyEndpoint 一张表）。

ProxyEndpoint 为第三方服务反向代理的端点登记表（modules/service_proxy，
管理接口 /v1/proxy-endpoint/*）。首次建表时登记 Qwen3-ASR 两个接口。

用法（本地开发库）：
    /home/linwan/miniconda3/envs/android-backend/bin/python3 scripts/init_proxy_endpoint_table.py
线上库执行需明确授权，并把 config.yaml 指向线上后再跑。
"""
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import inspect, select  # noqa: E402
from mybatisPlus.tables.sqlcli import async_engine, AsyncSessionLocal  # noqa: E402
from mybatisPlus.tables.industrial_park import ProxyEndpoint, STATUS_ACTIVE  # noqa: E402

# 初始端点：Qwen3-ASR（1.50:18084，上游 uid/token/key_hopesen 必填但不校验值，
# 由平台 apikey 鉴权后注入占位值；{uid} 占位符代入调用方 uid 或 apikey 归属者名）
SEED = [
    dict(name="qwen3-asr-recognition", desc="Qwen3-ASR 流式识别（WebSocket）",
         category="ASR", protocol="ws",
         upstream_url="ws://192.168.1.50:18084",
         upstream_path="/recognition?uid={uid}&token=proxy"),
    dict(name="qwen3-asr", desc="Qwen3-ASR 整段识别（HTTP multipart）",
         category="ASR", protocol="http",
         upstream_url="http://192.168.1.50:18084",
         upstream_path="/v1/asr?key_hopesen=proxy"),
]


async def main():
    async with async_engine.begin() as conn:
        def _create(sync_conn):
            existing = set(inspect(sync_conn).get_table_names())
            if ProxyEndpoint.__tablename__ not in existing:
                ProxyEndpoint.__table__.create(sync_conn)
                print("已创建 ProxyEndpoint")
            else:
                print("ProxyEndpoint 已存在，跳过建表")
        await conn.run_sync(_create)

    async with AsyncSessionLocal() as session:
        for ep in SEED:
            dup = await session.scalar(
                select(ProxyEndpoint.id).where(ProxyEndpoint.name == ep["name"]))
            if dup:
                print(f"端点 {ep['name']} 已存在（id={dup}），跳过")
                continue
            session.add(ProxyEndpoint(**ep, forward_query=False, auth_required=True,
                                      status=STATUS_ACTIVE))
            print(f"登记端点 {ep['name']} → {ep['upstream_url']}{ep['upstream_path']}")
        await session.commit()


if __name__ == "__main__":
    asyncio.run(main())
