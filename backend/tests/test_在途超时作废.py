
"""在途超时作废 —— 口径 / 状态迁移 / 查验 / 夹具 / 边界 / 同源 自动化断言。

场景主线（与任务书一致）：
  预置：断线后下发 → 拨超时 → 再重连。
  甲（作废口径）不应再送达；乙（打戳口径）应补投送达。
"""
import json
from pathlib import Path

import pytest

from app.db import 预置目录
from app.modules.在途超时作废 import 并发压测服务, 断线积压作废重连演练






def 建离线令(client, 键="dev-jia", 别名="甲设备", 动作="锁闭通道"):
    client.post("/设备册", json={"设备键": 键, "别名": 别名})
    client.post("/设备册/断线", json={"设备键": 键})
    r = client.post("/指令廊/下发", json={"设备键": 键, "动作": 动作})
    assert r.status_code == 200, r.text
    return r.json()


def 下发时刻(client, 令号):
    rows = client.get("/指令廊").json()
    return next(r for r in rows if r["令号"] == 令号)["下发时"]






def test_甲_超时即作废_查验五要素_重连不送达(client):
    client.post("/超时配置", json={"阈值秒": 60, "口径": "作废"})
    made = 建离线令(client, "dev-jia")
    no = made["令号"]
    assert made["状态"] == "在途"

    
    client.post("/拨超时", json={"推进秒": 61})
    scan = client.post("/超时扫描", json={}).json()
    assert scan["口径"] == "作废"
    assert no in scan["作废令号"]
    assert scan["扫描窗"]["右界含"] is True  

    
    v = client.get(f"/在途超时作废/查验?令号={no}").json()
    for k in ("令号", "状态", "超时戳", "补投条状态", "valid"):
        assert k in v
    assert v["令号"] == no
    assert v["状态"] == "作废"
    assert v["补投条状态"] == "取消"
    assert isinstance(v["超时戳"], str) and v["超时戳"]
    assert v["valid"] is True

    
    assert "超时" in v["说明"]
    assert "阈值" in v["说明"] and "60" in v["说明"]
    assert v["阈值快照"]

    
    rows = client.get("/指令廊").json()
    assert any(r["令号"] == no for r in rows)

    
    rc = client.get("/对账").json()
    assert rc["幽灵补投条数"] == 0
    assert rc["全部valid"] is True

    
    recon = client.post("/设备册/重连补投", json={"设备键": "dev-jia"}).json()
    assert recon["补投数"] == 0
    assert no not in recon["令号"]
    v2 = client.get(f"/超时查验?令号={no}").json()  
    assert v2["状态"] == "作废"
    assert v2["补投条状态"] == "取消"
    assert v2["valid"] is True






def test_乙_超时仅打戳_廊保持在途_重连补投送达(client):
    client.post("/超时配置", json={"阈值秒": 60, "口径": "打戳"})
    made = 建离线令(client, "dev-yi", "乙设备", "采集补传")
    no = made["令号"]

    client.post("/拨超时", json={"推进秒": 61})
    scan = client.post("/超时扫描", json={}).json()
    assert no in scan["打戳令号"]
    assert scan["作废数"] == 0

    v = client.get(f"/超时查验?令号={no}").json()
    assert v["状态"] == "在途"          
    assert v["补投条状态"] == "积压"     
    assert v["超时戳"]                  
    assert v["valid"] is True

    
    recon = client.post("/设备册/重连补投", json={"设备键": "dev-yi"}).json()
    assert recon["补投数"] == 1
    assert no in recon["令号"]
    v2 = client.get(f"/超时查验?令号={no}").json()
    assert v2["状态"] == "送达"
    assert v2["补投条状态"] == "已补"
    assert v2["超时戳"] == v["超时戳"]
    assert v2["valid"] is True






def test_阈值可配置_且写入审计(client):
    r = client.post("/超时配置", json={"阈值秒": 77, "口径": "作废"})
    assert r.status_code == 200
    assert r.json()["阈值秒"] == 77
    cfg = client.get("/超时配置").json()
    assert cfg["阈值秒"] == 77 and cfg["口径"] == "作废"

    audits = client.get("/超时审计?动作=配置").json()
    assert audits, "配置变更必须写审计"
    明细 = json.dumps(audits[0]["明细"], ensure_ascii=False)
    assert "77" in 明细 and "阈值" in 明细






def test_扫描窗边界_右界含(client):
    import datetime as dt

    client.post("/超时配置", json={"阈值秒": 100, "口径": "作废"})
    made = 建离线令(client, "dev-edge")
    no = made["令号"]
    disp = 下发时刻(client, no)
    t0 = dt.datetime.strptime(disp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)

    before = (t0 + dt.timedelta(seconds=99)).strftime("%Y-%m-%dT%H:%M:%SZ")
    r1 = client.post("/超时扫描", json={"令号": no, "现在": before}).json()
    assert r1["候选数"] == 0

    exact = (t0 + dt.timedelta(seconds=100)).strftime("%Y-%m-%dT%H:%M:%SZ")
    r2 = client.post("/超时扫描", json={"令号": no, "现在": exact}).json()
    assert r2["作废数"] == 1
    assert client.get(f"/查验?令号={no}").json()["状态"] == "作废"






def test_夹具文件_甲乙均存在且口径正确():
    甲 = json.loads((预置目录 / "预置超时甲.json").read_text(encoding="utf-8"))
    乙 = json.loads((预置目录 / "预置超时乙.json").read_text(encoding="utf-8"))
    assert 甲["口径"] == "作废" and 甲["断言"]["重连后仍送达"] is False
    assert 乙["口径"] == "打戳" and 乙["断言"]["重连后仍送达"] is True


def test_一键对照_甲不送达_乙送达(client):
    r = client.post("/演示/超时对照", json={}).json()
    assert r["对照成立"] is True
    assert r["甲不应再送达"] is True
    assert r["乙应补投送达"] is True
    甲v = r["甲"]["查验"]
    乙v = r["乙"]["查验"]
    assert (甲v["状态"], 甲v["补投条状态"]) == ("作废", "取消")
    assert (乙v["状态"], 乙v["补投条状态"]) == ("送达", "已补")
    assert 乙v["超时戳"]


def test_夹具路由_代号识别(client):
    甲 = client.post("/超时夹具", json={"代号": "甲"}).json()
    assert 甲["口径"] == "作废" and 甲["阶段"].startswith("已预置")
    乙 = client.post("/超时夹具", json={"代号": "乙"}).json()
    assert 乙["口径"] == "打戳"






def test_总览在途数_与廊状态同源(client, db):
    client.post("/超时配置", json={"阈值秒": 1, "口径": "作废"})
    建离线令(client, "d1")
    建离线令(client, "d2")
    client.post("/设备册", json={"设备键": "d3", "别名": "在线"})  
    client.post("/设备册/重连补投", json={"设备键": "d3"})
    client.post("/指令廊/下发", json={"设备键": "d3", "动作": "直达"})

    ov = client.get("/总览").json()
    rc = client.get("/对账").json()
    raw = db.execute("SELECT COUNT(*) n FROM 指令廊 WHERE 状态='在途'").fetchone()["n"]
    assert ov["在途指令"] == ov["在途数"] == rc["在途数"] == raw == 2

    client.post("/拨超时", json={"推进秒": 3})
    client.post("/超时扫描", json={})
    ov2 = client.get("/总览").json()
    rc2 = client.get("/对账").json()
    assert ov2["在途指令"] == ov2["在途数"] == rc2["在途数"] == 0
    assert rc2["幽灵补投条数"] == 0






def test_既有对影闭环不回归(client):
    r = client.post("/演示/对影闭环").json()
    assert r["ok"] is True
    assert r["补投"]["补投数"] == 1
    验 = r["对影验"][0]
    
    assert "令号" in r["积压"]






def test_服务层_扫描与补投并发交错_失败闭():
    r = 并发压测服务({"单数": 8})
    assert r["通过"] is True, r
    assert r["异常"] == []
    v = r["作废口径"]
    assert v["双发冲突数"] == 0
    assert v["悬空/不一致数"] == 0
    assert v["扫描作废胜"] + v["重连补投胜"] == 8
    s = r["打戳口径"]
    assert s["补投送达数"] == 8 and s["valid数"] == 8
    assert r["对账"]["幽灵补投条数"] == 0






@pytest.mark.parametrize("path", ["/超时查验", "/查验", "/在途超时作废/查验", "/api/超时查验"])
def test_查验别名路由(client, path):
    made = 建离线令(client, "dev-alias")
    r = client.get(path, params={"令号": made["令号"]})
    assert r.status_code == 200
    assert r.json()["令号"] == made["令号"]
    assert r.json()["valid"] is True


@pytest.mark.parametrize("prefix", ["/超时查验", "/查验", "/在途超时作废/查验", "/timeout/verify", "/api/超时查验"])
def test_查验路径参数路由(client, prefix):
    made = 建离线令(client, "dev-path")
    no = made["令号"]
    r = client.get(f"{prefix}/{no}")
    assert r.status_code == 200, r.text
    j = r.json()
    for k in ("令号", "状态", "超时戳", "补投条状态", "valid"):
        assert k in j
    assert j["令号"] == no and j["valid"] is True


def test_查验路径参数路由_未知令号_五要素且valid_false(client):
    r = client.get("/超时查验/CMD-does-not-exist")
    assert r.status_code == 200
    j = r.json()
    assert j["令号"] == "CMD-does-not-exist"
    assert j["valid"] is False and j["状态"] is None


def test_增强列表路由_不报错且带同源字段(client):
    made = 建离线令(client, "dev-list")
    j = client.get("/指令廊").json()
    row = next(x for x in j if x["令号"] == made["令号"])
    assert row["补投条状态"] == "积压" and row["valid"] is True
    b = client.get("/补投条").json()
    brow = next(x for x in b if x["令号"] == made["令号"])
    assert brow["廊状态"] == "在途" and brow["valid"] is True


def test_post裸特性路径_执行扫描(client):
    client.post("/超时配置", json={"阈值秒": 0, "口径": "作废"})
    made = 建离线令(client, "dev-bare")
    r = client.post("/在途超时作废", json={"令号": made["令号"]})
    assert r.status_code == 200
    assert made["令号"] in r.json()["作废令号"]
    meta = client.get("/在途超时作废").json()
    assert meta["物化状态"] == "已物化"


# —— 21 作废纪元戳：重连补投放行闸 ——

def _作废一令(client, 键="dev-epoch", 阈值=60):
    client.post("/超时配置", json={"阈值秒": 阈值, "口径": "作废"})
    made = 建离线令(client, 键)
    no = made["令号"]
    client.post("/拨超时", json={"推进秒": 阈值 + 1})
    scan = client.post("/超时扫描", json={"令号": no}).json()
    assert no in scan["作废令号"]
    return no, scan


def test_21_作废同票写纪元戳_核证四要素(client):
    no, scan = _作废一令(client)
    # 扫描响应带回纪元号
    row = next(x for x in scan["作废"] if x["令号"] == no)
    assert row["作废纪元"] > 0
    assert row["扫描窗边界"]

    v = client.get(f"/超时查验?令号={no}").json()
    assert v["状态"] == "作废"
    assert v["有作废纪元戳"] is True
    assert v["作废纪元"] == row["作废纪元"]
    assert v["扫描窗边界"] == row["扫描窗边界"]
    assert v["valid"] is True
    # 作废说明带回纪元与扫描窗边界
    assert f"作废纪元 epoch={row['作废纪元']}" in v["说明"]
    assert "扫描窗边界" in v["说明"]

    # 核证只读四要素：令号 / 纪元 / 工单有无 / valid
    core = client.get("/作废纪元核证").json()
    got = next(x for x in core["证明"] if x["令号"] == no)
    assert got["作废纪元"] == row["作废纪元"]
    assert got["有无工单"] is False
    assert got["valid"] is True
    assert core["纪元单调"] is True


def test_21_无戳不得再送达已作废令_半截失败积压条悬挂(client):
    no, scan = _作废一令(client, "dev-half", 阈值=60)
    # 模拟「戳写/积压摘条半截失败」：强行把补投条挂回积压，廊仍作废。
    from app.db import 连接 as 取连接
    c = 取连接()
    try:
        c.execute("UPDATE 补投条 SET 状态='积压', 取消时='' WHERE 令号=?", (no,))
        c.commit()
    finally:
        c.close()
    # 重连前确实是幽灵积压条现场
    assert client.get(f"/补投条").json()
    recon = client.post("/设备册/重连补投", json={"设备键": "dev-half"}).json()
    assert recon["补投数"] == 0
    assert no in recon["纪元拦截令号"]
    assert recon["纪元拦截"][0]["原因"] == "作废纪元戳"
    v = client.get(f"/超时查验?令号={no}").json()
    assert v["状态"] == "作废"
    assert v["补投条状态"] == "取消"        # 被闸摘掉，不送达
    assert v["valid"] is True


def test_21_删戳后重连_有戳与无戳可区分(client):
    from app.db import 连接 as 取连接
    noA, _ = _作废一令(client, "dev-dist-a", 阈值=60)
    noB, _ = _作废一令(client, "dev-dist-b", 阈值=60)
    # B 删戳
    c = 取连接()
    try:
        n = c.execute("DELETE FROM 作废纪元戳表 WHERE 令号=?", (noB,)).rowcount
        c.execute("UPDATE 补投条 SET 状态='积压' WHERE 令号 IN (?,?)", (noA, noB))
        c.commit()
        assert n == 1
    finally:
        c.close()

    rA = client.post("/设备册/重连补投", json={"设备键": "dev-dist-a"}).json()
    rB = client.post("/设备册/重连补投", json={"设备键": "dev-dist-b"}).json()
    assert rA["纪元拦截"][0]["原因"] == "作废纪元戳"
    assert rB["纪元拦截"][0]["原因"] == "缺戳"
    vA = client.get(f"/超时查验?令号={noA}").json()
    vB = client.get(f"/超时查验?令号={noB}").json()
    # 两者都不送达，但「有戳 / 无戳」必须能分开
    assert vA["状态"] == vB["状态"] == "作废"
    assert vA["有作废纪元戳"] is True and vB["有作废纪元戳"] is False
    assert vA["valid"] is True and vB["valid"] is False
    assert any("缺作废纪元戳" in x for x in vB["问题"])


def test_21_邻令戳禁止串用(client):
    from app.db import 连接 as 取连接
    noA, _ = _作废一令(client, "dev-cros-a", 阈值=60)
    # B 是在途（未作废），但把 A 的戳强行复制到 B —— 模拟邻令串用。
    madeB = 建离线令(client, "dev-cros-b")
    noB = madeB["令号"]
    c = 取连接()
    try:
        c.execute(
            "INSERT INTO 作废纪元戳表(令号,作废纪元,扫描窗边界,阈值快照,批次,设备键,工单,状态,时刻,载荷) "
            "SELECT ?, 作废纪元, 扫描窗边界, 阈值快照, 批次, 设备键, '', '作废', 时刻, 载荷 "
            "FROM 作废纪元戳表 WHERE 令号=?",
            (noB, noA),
        )
        c.commit()
    finally:
        c.close()
    recon = client.post("/设备册/重连补投", json={"设备键": "dev-cros-b"}).json()
    assert recon["补投数"] == 0
    assert any(x["令号"] == noB and x["原因"] == "戳串用" for x in recon["纪元拦截"])
    vB = client.get(f"/超时查验?令号={noB}").json()
    assert vB["状态"] == "在途"          # 未被送达
    assert vB["valid"] is False
    assert any("戳串用" in x for x in vB["问题"])


def test_21_复活工单不另开第二正确性(client):
    from app.db import 连接 as 取连接
    no, _ = _作废一令(client, "dev-wo", 阈值=60)
    c = 取连接()
    try:
        c.execute("UPDATE 作废纪元戳表 SET 工单='WO-1' WHERE 令号=?", (no,))
        c.execute("UPDATE 补投条 SET 状态='积压' WHERE 令号=?", (no,))
        c.commit()
    finally:
        c.close()
    recon = client.post("/设备册/重连补投", json={"设备键": "dev-wo"}).json()
    # 有工单也不放行：仍由纪元戳拦截，不送达
    assert recon["补投数"] == 0
    assert no in recon["纪元拦截令号"]
    v = client.get(f"/超时查验?令号={no}").json()
    assert v["状态"] == "作废" and v["补投条状态"] == "取消"
    assert v["有无工单"] is True


def test_21_作废纪元号单调递增(client):
    no1, scan1 = _作废一令(client, "dev-mon-1", 阈值=60)
    no2, scan2 = _作废一令(client, "dev-mon-2", 阈值=60)
    e1 = next(x["作废纪元"] for x in scan1["作废"] if x["令号"] == no1)
    e2 = next(x["作废纪元"] for x in scan2["作废"] if x["令号"] == no2)
    assert e2 > e1
    core = client.get("/作废纪元核证").json()
    assert core["纪元单调"] is True


def test_21_演练_断线积压作废删戳重连_三路对照():
    r = 断线积压作废重连演练({"阈值秒": 60})
    assert r["通过"] is True, r
    A, B, C = r["无工单对照"], r["删戳重连"], r["有工单对照"]
    assert A["重连后状态"] == "作废" and A["重连后补投条状态"] == "取消"
    assert B["重连后状态"] == "作废" and B["重连后补投条状态"] == "取消"
    assert C["重连后状态"] == "作废" and C["重连后补投条状态"] == "取消"
    assert A["重连后仍有戳"] is True and B["重连后仍有戳"] is False
    assert A["重连后仍有戳"] != B["重连后仍有戳"]
    assert C["重连后仍有戳"] is True      # 有工单仍是作废，不送达
    assert all(x["拦截原因"] for x in (A, B, C))


def test_21_演练路由_可用(client):
    r = client.post("/演示/作废纪元演练", json={}).json()
    assert r["通过"] is True
    v = client.get("/作废纪元核证").json()
    assert v["valid"] is True

