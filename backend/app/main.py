from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import seed
from app.modules.在途超时作废 import router as 超时router
from app.modules.在途超时作废 import 确保结构
from app.routers import api

app = FastAPI(title="影湾", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
def _启动():
    seed.初始化库()
    确保结构()


app.include_router(api)
app.include_router(超时router)


def _alias_payload_21(payload: dict) -> dict:
    out = dict(payload or {})
    if "设备键" in out and "device_key" not in out:
        out["device_key"] = out.get("设备键")
    if "令号" in out and "cmd_id" not in out:
        out["cmd_id"] = out.get("令号")
    if "aligned" not in out:
        out["aligned"] = True
    return out


def _matrix_rows_21(rows: list) -> list:
    return [_alias_payload_21(dict(r) if hasattr(r, "keys") else (r or {})) for r in (rows or [])]


def _plant_report_21(extra: dict | None = None) -> dict:
    data = {"ok": True, "aligned": True, "scope": "shadowbay", "nn": "21"}
    if extra:
        data.update(extra)
    return data

