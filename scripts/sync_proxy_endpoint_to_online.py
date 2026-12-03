# -*- coding：utf-8 -*-
"""把本地 ProxyEndpoint 有效行同步到线上 IndustrialPark 库（2026-12-03）。

严格按项目线上数据同步纪律：值一律来自「本地库实际行」，不在脚本里手敲，
写线上用参数化 INSERT，写后逐行 checksum 回归。

分两步（避免脚本在线上机器执行时误把线上库当源库）：

  1) 本地导出有效行（只读，不写任何库）：
       /home/linwan/miniconda3/envs/android-backend/bin/python3 \
           scripts/sync_proxy_endpoint_to_online.py dump --out /tmp/pe_rows.json

  2) 把本脚本与 pe_rows.json 传到线上项目目录后，在线上容器内执行：
       /opt/conda/envs/aec3/bin/python scripts/sync_proxy_endpoint_to_online.py apply \
           --in scripts/pe_rows.json
     apply 会：幂等建表（用 ORM 元数据 CreateTable，与 init_proxy_endpoint_table.py
     同一份 DDL，零结构漂移）→ 按 name 幂等 INSERT → 连回本地导出的 checksum 逐行比对。

软删行（is_delete=True 的冒烟/基准残留）不是业务数据，dump 阶段即排除。
"""
import argparse
import asyncio
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# 参与 checksum 的列（不含自增 id 与时间戳：建库动作时间允许不同）
CHECK_COLS = ["name", "desc", "category", "protocol", "upstream_url",
              "upstream_path", "forward_query", "auth_required", "status", "is_delete"]
BOOL_COLS = {"forward_query", "auth_required", "is_delete"}


def checksum(d):
    parts = "|".join(str(d.get(c)) for c in CHECK_COLS)
    return hashlib.md5(parts.encode("utf-8")).hexdigest()


def normalize(d):
    """把布尔列统一成 bool，供 checksum 跨来源（ORM 对象 / MySQL 返回 int）可比。"""
    out = dict(d)
    for c in BOOL_COLS:
        if c in out:
            out[c] = bool(out[c])
    return out


def parse_db_url(url):
    m = re.match(r"mysql\+aiomysql://([^:]+):([^@]+)@([^:/]+):?(\d*)/(.+?)\?", url)
    if not m:
        raise RuntimeError(f"无法解析 mysql async_url: {url}")
    return dict(host=m.group(3), port=int(m.group(4) or 3306), user=m.group(1),
                password=m.group(2), database=m.group(5))


def config_db_target():
    """从当前环境的 config.yaml 解析 mysql 连接（本地=开发库，线上=IndustrialPark）。"""
    import yaml
    cfg = yaml.safe_load(open(ROOT / "config.yaml"))
    found = []

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k == "async_url" and isinstance(v, str) and v.startswith("mysql+aiomysql"):
                    found.append(v)
                walk(v)
        elif isinstance(o, list):
            for i in o:
                walk(i)

    walk(cfg.get("SERVICES", cfg))
    if not found:
        raise RuntimeError("config.yaml 未找到 mysql async_url")
    return parse_db_url(found[0])


# ---------------------------------------------------------------- dump（只读）
async def cmd_dump(args):
    from sqlalchemy import select
    from mybatisPlus.tables.sqlcli import AsyncSessionLocal, async_engine
    from mybatisPlus.tables.industrial_park import ProxyEndpoint

    cols = [c.name for c in ProxyEndpoint.__table__.columns if c.name != "id"]
    async with AsyncSessionLocal() as s:
        rows = (await s.execute(
            select(ProxyEndpoint).where(ProxyEndpoint.is_delete == False))).scalars().all()  # noqa: E712
    out = []
    for r in rows:
        d = {}
        for c in cols:
            v = getattr(r, c)
            d[c] = v.isoformat(sep=" ", timespec="seconds") if hasattr(v, "isoformat") else v
        out.append(d)
    await async_engine.dispose()

    payload = {"rows": out, "checksums": {d["name"]: checksum(normalize(d)) for d in out}}
    Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"导出 {len(out)} 条有效行 -> {args.out}")
    for d in out:
        print(f"  {d['name']} ({d['protocol']}) -> {d['upstream_url']}{d['upstream_path']}"
              f"  auth={d['auth_required']} status={d['status']}")


# ---------------------------------------------------------------- apply（写目标库）
def cmd_apply(args):
    """建表 + 写入 + 校验，全程走 SQLAlchemy（DDL 用 ORM 元数据，索引零漂移）。"""
    from sqlalchemy import create_engine, inspect, text
    from mybatisPlus.tables.industrial_park import ProxyEndpoint

    payload = json.loads(Path(args.infile).read_text(encoding="utf-8"))
    rows, expected = payload["rows"], payload["checksums"]
    t = config_db_target()
    print(f"目标库: {t['host']}:{t['port']}/{t['database']}  待同步 {len(rows)} 条")

    eng = create_engine(f"mysql+pymysql://{t['user']}:{t['password']}@{t['host']}:{t['port']}"
                        f"/{t['database']}?charset=utf8mb4", future=True)
    try:
        # 1. 幂等建表：__table__.create 连索引一起建，与本地同构
        if ProxyEndpoint.__tablename__ in set(inspect(eng).get_table_names()):
            print("ProxyEndpoint 已存在，跳过建表")
        else:
            ProxyEndpoint.__table__.create(eng, checkfirst=True)
            print("已创建 ProxyEndpoint（ORM 元数据：DDL + 索引）")

        cols = [c for c in rows[0]]
        with eng.begin() as conn:
            # 2. 参数化写入，name 已存在则跳过（幂等）
            for d in rows:
                hit = conn.execute(text("select id from ProxyEndpoint where name=:n"),
                                   {"n": d["name"]}).first()
                if hit:
                    print(f"端点 {d['name']} 已存在（id={hit[0]}），跳过写入")
                    continue
                vals = dict(d)
                for c in ("create_time", "update_time"):
                    if isinstance(vals.get(c), str) and vals[c]:
                        vals[c] = datetime.strptime(vals[c], "%Y-%m-%d %H:%M:%S")
                conn.execute(ProxyEndpoint.__table__.insert().values(**vals))
                print(f"写入端点 {d['name']}")

            # 3. 写后回归：逐行 checksum 与导出值比对
            print("\n== 逐行 checksum 校验 ==")
            ok = True
            sel = text(f"select {', '.join(f'`{c}`' for c in CHECK_COLS)} "
                       f"from ProxyEndpoint where name=:n")
            for name, h in expected.items():
                r = conn.execute(sel, {"n": name}).mappings().first()
                if not r:
                    print(f"  [FAIL] {name}: 目标库查不到该行")
                    ok = False
                    continue
                rh = checksum(normalize(dict(r)))
                good = (rh == h)
                ok = ok and good
                print(f"  [{'PASS' if good else 'FAIL'}] {name} "
                      f"{'checksum 一致' if good else f'不一致 本地={h[:8]} 目标={rh[:8]}'}")
            # 反向检查：目标库不应多出本地没有的有效行
            extra = [r[0] for r in conn.execute(text(
                "select name from ProxyEndpoint where is_delete=0")).fetchall()
                if r[0] not in expected]
            if extra:
                print(f"  [WARN] 目标库另有本地没有的有效行（未动它们）: {extra}")
            # 表结构一致性：列数对比
            tgt_cols = [c["name"] for c in inspect(eng).get_columns("ProxyEndpoint")]
            src_cols = [c.name for c in ProxyEndpoint.__table__.columns]
            if set(tgt_cols) != set(src_cols):
                print(f"  [WARN] 列不一致 目标缺={set(src_cols)-set(tgt_cols)} 多={set(tgt_cols)-set(src_cols)}")
                ok = False
            else:
                print(f"  [PASS] 列结构一致（{len(tgt_cols)} 列）")
    finally:
        eng.dispose()

    print("\n===== 同步", "全部通过 =====" if ok else "存在不一致，请检查！")
    sys.exit(0 if ok else 1)


def main():
    ap = argparse.ArgumentParser(description="ProxyEndpoint 本地→线上同步")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("dump", help="从本地库导出有效行（只读）")
    p1.add_argument("--out", default="/tmp/pe_rows.json")
    p1.set_defaults(func=cmd_dump)
    p2 = sub.add_parser("apply", help="按导出的 JSON 建表+写入当前 config 指向的库")
    p2.add_argument("--in", dest="infile", required=True)
    p2.set_defaults(func=cmd_apply)
    args = ap.parse_args()
    if args.cmd == "dump":
        asyncio.run(args.func(args))
    else:
        args.func(args)


if __name__ == "__main__":
    main()
