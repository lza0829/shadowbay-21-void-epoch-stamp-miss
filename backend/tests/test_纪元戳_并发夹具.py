"""21 作废纪元戳 · 并发夹具（独立脚本，勿与删戳夹具合并）。

演练：作废写戳 与 重连补投读戳 真实交错。
钉死：
* 每令终态唯一：作废+取消(带纪元戳) 或 送达+已补(无戳)，无双发、无悬空；
* 作废写与补投写同票，抢锁失败闭；
* 对账幽灵条 == 0；
* 总览在途数与廊状态瞬时同源。
"""
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx

from app.db import 连接, 预置目录
from app.modules.在途超时作废 import 并发压测服务


def _夹具():
    p = 预置目录 / "void_reconnect" / "concurrent.json"
    return json.loads(p.read_text(encoding="utf-8"))


def test_并发夹具_存在且声明车道():
    j = _夹具()
    assert j["arm"] == "纪元戳表臂"
    assert set(j["lanes"]) == {"timeout_void_write_stamp", "reconnect_gate_read_stamp"}
    assert j["expect"] == "fail_closed_no_half"


def test_服务层_作废写戳与重连读戳并发_失败闭(净库):
    r = 并发压测服务({"单数": 10})
    assert r["通过"] is True, r
    v = r["作废口径"]
    assert v["双发冲突数"] == 0
    assert v["悬空/不一致数"] == 0
    assert v["扫描作废胜"] + v["重连补投胜"] == 10
    # 作废赢家必带纪元戳，送达赢家必无戳
    assert v["作废带纪元戳数"] == v["扫描作废胜"]
    assert v["送达却带戳数"] == 0
    assert r["对账"]["幽灵补投条数"] == 0


def test_HTTP_作废写戳与重连读戳交错(live_base):
    """真实 uvicorn 线程下：扫描(写戳) × 重连(读戳) 并发，断言纪元戳双向一致。"""
    base = live_base
    K = 8
    with httpx.Client(base_url=base, timeout=30) as h:
        h.post("/超时配置", json={"阈值秒": 0, "口径": "作废"})

    pairs = []
    with httpx.Client(base_url=base, timeout=30) as h:
        for i in range(K):
            dev = f"dev-ve-http-{i}"
            h.post("/设备册", json={"设备键": dev, "别名": dev})
            h.post("/设备册/断线", json={"设备键": dev})
            r = h.post("/指令廊/下发", json={"设备键": dev, "动作": "纪元交错"})
            pairs.append((dev, r.json()["令号"]))

    闸 = threading.Barrier(2 * K)

    def 扫描(no):
        闸.wait()
        with httpx.Client(base_url=base, timeout=30) as h:
            return h.post("/超时扫描", json={"令号": no, "阈值秒": 0, "口径": "作废"}).status_code

    def 重连(dev):
        闸.wait()
        with httpx.Client(base_url=base, timeout=30) as h:
            return h.post("/设备册/重连补投", json={"设备键": dev}).status_code

    with ThreadPoolExecutor(max_workers=2 * K) as ex:
        futs = []
        for dev, no in pairs:
            futs.append(ex.submit(扫描, no))
            futs.append(ex.submit(重连, dev))
        assert all(f.result(timeout=60) == 200 for f in futs)

    with httpx.Client(base_url=base, timeout=30) as h:
        for dev, no in pairs:
            v = h.get(f"/超时查验?令号={no}").json()
            assert v["valid"] is True, v
            assert not (v["状态"] == "作废" and v["补投条状态"] == "已补"), "双发"
            if v["状态"] == "作废":
                assert v["有作废纪元戳"] is True and v["作废纪元"] > 0
                again = h.post("/设备册/重连补投", json={"设备键": dev}).json()
                assert again["补投数"] == 0
                assert no not in again["令号"]
            else:
                assert v["状态"] == "送达"
                assert v["有作废纪元戳"] is False
        o = h.get("/总览").json()
        rr = h.get("/对账").json()
        s = h.get("/同源校验").json()
        assert o["在途指令"] == o["在途数"] == rr["在途数"] == s["在途数"]
        assert rr["幽灵补投条数"] == 0
