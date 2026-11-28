"""21 作废纪元戳 · 删戳夹具（独立脚本，勿与并发夹具合并）。

演练：断线积压 → 超时作废（同票写纪元戳）→ 令积压条悬挂（半截失败现场）
     → 删戳 / 不删戳 / 写工单 三路 → 重连。

钉死：
* 廊作废成功却戳空禁止（扫描在同票内写戳，写不成整票回滚）；
* 无戳不得再送达已作废令（缺戳 → 拦截、摘积压、不送达）；
* 删戳与有戳重连必须可区分（有作废纪元戳 True/False + 拦截原因分野）；
* 复活工单不另开第二正确性（有工单仍拦截）；
* 邻令戳禁止串用。
"""
import json

from app.db import 连接, 预置目录
from app.modules.在途超时作废 import 断线积压作废重连演练


def _夹具():
    p = 预置目录 / "void_reconnect" / "delete_stamp.json"
    return json.loads(p.read_text(encoding="utf-8"))


def test_删戳夹具_存在且声明可区分():
    j = _夹具()
    assert j["arm"] == "纪元戳表臂"
    assert "可区分" in j["expect"]
    assert set(j["distinguish"]) == {"有戳", "无戳"}


def test_删戳重连与有戳重连可区分(净库):
    r = 断线积压作废重连演练({"阈值秒": 60})
    assert r["通过"] is True, r
    A, B, C = r["无工单对照"], r["删戳重连"], r["有工单对照"]

    # 断线积压确实存在过（重连前积压条为积压）
    assert A["重连前积压条"] == "积压"
    assert B["重连前积压条"] == "积压"

    # 三路都未被送达，且都是被纪元戳闸（而非扫描摘条）拦下
    for x in (A, B, C):
        assert x["重连后状态"] == "作废"
        assert x["重连后补投条状态"] == "取消"
        assert x["重连补投数"] == 0
        assert x["令号"] in x["纪元拦截令号"]

    # 删戳与有戳可分：拦截原因 & 戳存在性都不同
    assert A["拦截原因"] == "作废纪元戳"
    assert B["拦截原因"] == "缺戳"
    assert C["拦截原因"] == "作废纪元戳"
    assert A["重连后仍有戳"] is True
    assert B["重连后仍有戳"] is False
    assert A["重连后仍有戳"] != B["重连后仍有戳"]
    # 有工单不改变正确性：仍作废、不送达
    assert C["工单"] and C["重连后状态"] == "作废"


def test_作废纪元在删戳后仍可回翻(净库):
    r = 断线积压作废重连演练({"阈值秒": 60})
    A, B = r["无工单对照"], r["删戳重连"]
    assert A["作废纪元"] > 0 and B["作废纪元"] > 0
    assert A["扫描窗边界"] and B["扫描窗边界"]
    assert B["作废纪元"] > A["作废纪元"]      # 单调递增


def test_核证表_删戳后令号不再有戳_邻令不受影响(净库):
    断线积压作废重连演练({"阈值秒": 60})
    c = 连接()
    try:
        rows = {r["令号"]: dict(r) for r in c.execute(
            "SELECT * FROM 作废纪元戳表"
        ).fetchall()}
    finally:
        c.close()
    # 删戳那一路（标签 B）应无戳行；A/C 有（按戳行的设备键标签区分）
    b_rows = [v for v in rows.values() if "-B-" in str(v.get("设备键", ""))]
    a_rows = [v for v in rows.values() if "-A-" in str(v.get("设备键", ""))]
    c_rows = [v for v in rows.values() if "-C-" in str(v.get("设备键", ""))]
    assert not b_rows
    assert len(a_rows) == 1 and len(c_rows) == 1
    assert c_rows[0]["工单"]
