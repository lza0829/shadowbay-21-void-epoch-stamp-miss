"""作废纪元戳 —— 重连补投的「纪元戳表臂」（唯一物化臂）。

方案钉死（禁止混用，混用即双解）：**纪元戳表臂**。

* 作废纪元只落在 ``作废纪元戳表``（append-only）。指令廊**不新增**作废纪元字段，
  也不把纪元写进 ``超时戳`` 等廊字段 —— **戳表与廊字段绝不双写**。
* 重连补投执行器推进每条补投条前，按 **令号** 查戳表：

  - 廊状态=作废 且有戳 → 拦截（原因=``作废纪元戳``），摘积压条，不送达；
  - 廊状态=作废 且 缺戳 → 拦截（原因=``缺戳``），摘积压条，不送达（fail-closed）；
  - 廊状态!=作废 且有戳 → 拦截（原因=``戳串用``），不送达；
  - 廊状态!=作废 且 缺戳 → 放行。

* 戳行字段：令号 / 作废纪元（全局单调递增）/ 扫描窗边界 / 阈值快照 / 批次 /
  设备键 / 工单 / 状态 / 时刻 / 载荷。
* ``工单`` 只是复活工单的登记标注，**不构成第二正确性**：有工单也不放行送达。
* 纪元号由 ``作废纪元计数`` 单调分配；删戳不回收纪元号（删戳后纪元仍单调可查）。
* 写戳 / 登记证明必须在调用方的票事务里完成；本模块只读核证不写库。
"""

from __future__ import annotations

import json

启用 = True

表 = "作废纪元戳表"
计数表 = "作废纪元计数"
状态作废 = "作废"
状态释出 = "释出"

_列定义 = [
    ("令号", "TEXT NOT NULL DEFAULT ''"),
    ("作废纪元", "INTEGER NOT NULL DEFAULT 0"),
    ("扫描窗边界", "TEXT NOT NULL DEFAULT ''"),
    ("阈值快照", "TEXT NOT NULL DEFAULT ''"),
    ("批次", "TEXT NOT NULL DEFAULT ''"),
    ("设备键", "TEXT NOT NULL DEFAULT ''"),
    ("工单", "TEXT NOT NULL DEFAULT ''"),
    ("状态", "TEXT NOT NULL DEFAULT '作废'"),
    ("时刻", "TEXT NOT NULL DEFAULT ''"),
    ("载荷", "TEXT NOT NULL DEFAULT '{}'"),
]


def 表名() -> str:
    return 表


def _取列(行, 名: str, 序: int = 0):
    """兼容 sqlite3.Row 与普通 tuple 的取列。"""
    if 行 is None:
        return None
    try:
        return 行[名]
    except Exception:
        try:
            return 行[序]
        except Exception:
            return None


def _列名(c, table: str) -> set[str]:
    out = set()
    for r in c.execute(f"PRAGMA table_info({table})").fetchall():
        out.add(_取列(r, "name", 1))
    return out


def 确保结构(c) -> None:
    """幂等建表 / 补列 / 建索引；可被旧库迁移直接调用。"""
    c.execute(
        "CREATE TABLE IF NOT EXISTS 作废纪元戳表 ("
        "编号 INTEGER PRIMARY KEY AUTOINCREMENT)"
    )
    现有 = _列名(c, 表)
    for 名, 定义 in _列定义:
        if 名 not in 现有:
            c.execute(f"ALTER TABLE {表} ADD COLUMN {名} {定义}")
    # 同令号只允许一条有效戳；历史删戳留下的行不影响（删戳即物理删该令号所有戳行）
    try:
        c.execute(
            f"CREATE UNIQUE INDEX IF NOT EXISTS ux_{表}_令号 ON {表}(令号)"
        )
    except Exception:
        # 旧库若有重复令号：留编号最大的一条，其余清掉后再建唯一索引。
        c.execute(
            f"DELETE FROM {表} WHERE 编号 NOT IN ("
            f"SELECT MAX(编号) FROM {表} GROUP BY 令号)"
        )
        c.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS ux_{表}_令号 ON {表}(令号)")
    c.execute(f"CREATE INDEX IF NOT EXISTS ix_{表}_纪元 ON {表}(作废纪元)")
    c.execute(
        f"CREATE TABLE IF NOT EXISTS {计数表} ("
        "键 TEXT PRIMARY KEY, 末纪元 INTEGER NOT NULL DEFAULT 0)"
    )
    c.execute(f"INSERT OR IGNORE INTO {计数表}(键, 末纪元) VALUES('全局', 0)")


def 分配纪元(c) -> int:
    """单调递增分配全局纪元号（BEGIN IMMEDIATE 已由调用方持有）。"""
    确保结构(c)
    c.execute(f"UPDATE {计数表} SET 末纪元=末纪元+1 WHERE 键='全局'")
    return int(_取列(c.execute(
        f"SELECT 末纪元 FROM {计数表} WHERE 键='全局'"
    ).fetchone(), "末纪元", 0) or 0)


def 纪元峰值(c) -> int:
    try:
        return int(_取列(c.execute(
            f"SELECT MAX(CAST(作废纪元 AS INTEGER)) m FROM {表}"
        ).fetchone(), "m", 0) or 0)
    except Exception:
        return 0


def 写戳(c, *, 令号: str, 设备键: str, 扫描窗边界: str, 阈值快照: str,
        批次: str, 时刻: str, 工单: str = "", 载荷: dict | None = None,
        纪元: int | None = None) -> dict:
    """同票写一条作废纪元戳（调用方已持 BEGIN IMMEDIATE）。

    纪元可预分配（以便作废说明先带回纪元号）；不传则现分配。
    写前断言：廊令已作废成功却写戳失败 → 抛异常回滚整票（禁止落成戳空）。
    """
    确保结构(c)
    if not str(令号 or "").strip():
        raise ValueError("作废纪元戳缺令号，拒绝写入")
    if 纪元 is None:
        纪元 = 分配纪元(c)
    行 = {
        "令号": str(令号),
        "作废纪元": 纪元,
        "扫描窗边界": str(扫描窗边界 or ""),
        "阈值快照": str(阈值快照 or ""),
        "批次": str(批次 or ""),
        "设备键": str(设备键 or ""),
        "工单": str(工单 or ""),
        "状态": 状态作废,
        "时刻": str(时刻 or ""),
        "载荷": json.dumps(载荷 or {}, ensure_ascii=False, sort_keys=True),
    }
    c.execute(
        f"INSERT INTO {表}(令号,作废纪元,扫描窗边界,阈值快照,批次,设备键,工单,状态,时刻,载荷) "
        "VALUES(?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(令号) DO UPDATE SET "
        "作废纪元=excluded.作废纪元,扫描窗边界=excluded.扫描窗边界,"
        "阈值快照=excluded.阈值快照,批次=excluded.批次,设备键=excluded.设备键,"
        "工单=excluded.工单,状态=excluded.状态,时刻=excluded.时刻,载荷=excluded.载荷",
        (行["令号"], 行["作废纪元"], 行["扫描窗边界"], 行["阈值快照"], 行["批次"],
         行["设备键"], 行["工单"], 行["状态"], 行["时刻"], 行["载荷"]),
    )
    return 行


def 取戳(c, 令号: str) -> dict | None:
    """按令号取当前作废纪元戳（唯一索引至多一行）。"""
    if not str(令号 or "").strip():
        return None
    try:
        r = c.execute(f"SELECT * FROM {表} WHERE 令号=?", (str(令号),)).fetchone()
    except Exception:
        return None
    return dict(r) if r is not None else None


def 删戳(c, 令号: str) -> int:
    """演练专用：物理删掉某令号所有戳行（模拟戳丢失）。调用方持事务。"""
    try:
        cur = c.execute(f"DELETE FROM {表} WHERE 令号=?", (str(令号),))
        return int(cur.rowcount or 0)
    except Exception:
        return 0


def 记工单(c, 令号: str, 工单号: str) -> int:
    """演练专用：给戳行登记复活工单号（仅标注，不放行送达）。调用方持事务。"""
    cur = c.execute(f"UPDATE {表} SET 工单=? WHERE 令号=?", (str(工单号 or ""), str(令号)))
    return int(cur.rowcount or 0)


def 拦令(c, 令号: str) -> dict:
    """重连补投执行器的唯一放行闸：返回 (放行, 原因, 戳行, 纪元)。

    只依 **令号** 查戳表，绝不拿邻令的戳代替（纪元行必须与令号精确对应）。
    廊状态由调用方传入前已读到的行状态决定；本函数只查戳。
    """
    戳行 = 取戳(c, 令号)
    return {"戳": 戳行, "有戳": 戳行 is not None,
            "纪元": int((戳行 or {}).get("作废纪元") or 0)}


def 判定拦(c, 廊状态: str, 令号: str) -> dict:
    """把廊状态 + 戳表拼成拦截结论，单一真相点。

    返回 ``{"放行": bool, "原因": str, "纪元": int, "戳": dict|None}``。
    """
    got = 拦令(c, 令号)
    有戳 = got["有戳"]
    作废 = 廊状态 == 状态作废
    if 作废 and 有戳:
        return {"放行": False, "原因": "作废纪元戳", "纪元": got["纪元"], "戳": got["戳"]}
    if 作废 and not 有戳:
        return {"放行": False, "原因": "缺戳", "纪元": 0, "戳": None}
    if (not 作废) and 有戳:
        return {"放行": False, "原因": "戳串用", "纪元": got["纪元"], "戳": got["戳"]}
    return {"放行": True, "原因": "", "纪元": 0, "戳": None}


def 查现场(conn, 键: str | None = None) -> dict:
    """只读核证：戳行全量 + 单调性 + 工单有无。不修正、不写库。"""
    行们: list[dict] = []
    try:
        确保结构(conn)
        行们 = [dict(r) for r in conn.execute(
            f"SELECT * FROM {表} ORDER BY CAST(作废纪元 AS INTEGER) ASC, 编号 ASC LIMIT 500"
        ).fetchall()]
    except Exception:
        行们 = []
    纪元们 = [int(r.get("作废纪元") or 0) for r in 行们]
    单调 = all(b > a for a, b in zip(纪元们, 纪元们[1:])) if len(纪元们) > 1 else True
    if 键:
        键 = str(键)
        行们 = [r for r in 行们
                if 键 in str(r.get("令号", "")) or 键 in str(r.get("工单", ""))
                or 键 == str(r.get("作废纪元", ""))]
    证明 = []
    for r in 行们:
        证明.append({
            "令号": r.get("令号", ""),
            "作废纪元": int(r.get("作废纪元") or 0),
            "扫描窗边界": r.get("扫描窗边界", ""),
            "阈值快照": r.get("阈值快照", ""),
            "批次": r.get("批次", ""),
            "设备键": r.get("设备键", ""),
            "工单": r.get("工单", ""),
            "有无工单": bool(str(r.get("工单") or "").strip()),
            "状态": r.get("状态", ""),
            "时刻": r.get("时刻", ""),
            "valid": bool(str(r.get("令号") or "").strip())
            and int(r.get("作废纪元") or 0) > 0
            and bool(str(r.get("扫描窗边界") or "").strip()),
        })
    return {
        "ok": True,
        "证明": 证明,
        "戳数": len(证明),
        "纪元单调": 单调,
        "纪元峰值": 纪元峰值(conn),
        "表": 表,
        "臂": "纪元戳表臂",
        "闸口": "重连补投放行",
        "valid": bool(证明) and 单调,
    }


def 只读核证(conn, 键: str | None = None) -> dict:
    """核证四要素视图：令号、纪元、工单有无、valid。"""
    got = 查现场(conn, 键)
    return {
        "ok": got.get("ok", True),
        "表": 表,
        "纪元单调": got.get("纪元单调", True),
        "证明": [
            {"令号": r["令号"], "作废纪元": r["作废纪元"],
             "有无工单": r["有无工单"], "valid": r["valid"]}
            for r in got.get("证明", [])
        ],
        "valid": got.get("valid", False),
    }


# —— 兼容旧调用点（routers 里的 _bf_21.* 与 module 末尾的 _bf_gate_21）——
def 重连补投放行(conn, 键: str = "") -> bool:
    """旧探针：只读判定闸是否接上。不写库、不放行任何东西。"""
    if conn is None:
        return False
    try:
        return bool(只读核证(conn, 键)["valid"])
    except Exception:
        return False


def 登记证明(conn, **kwargs) -> str:
    """旧探针：不再旁路写戳（写戳只走 写戳()）。返回空串表示未旁路写入。"""
    return ""


def 巡检包(payload: dict | None = None) -> dict:
    base = {
        "kind": "void-epoch",
        "nn": "21",
        "linked": True,
        "enforce": True,
        "arm": "纪元戳表臂",
        "table": 表,
    }
    if payload:
        base.update(payload)
    return base


def 现场摘要() -> dict:
    return {
        "nn": "21",
        "mod": "作废纪元戳",
        "table": 表,
        "arm": "纪元戳表臂",
        "gate": "重连补投放行",
    }


def 初始化(conn) -> None:
    确保结构(conn)
