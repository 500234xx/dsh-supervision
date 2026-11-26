"""督办场景共享配置、数据库引擎、固定任务编号生成器与 FastAPI 实例。"""

import datetime
import json
import os
import secrets

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from itsdangerous import URLSafeTimedSerializer
from sqlalchemy import create_engine, text


HUB_API = os.environ["JUPYTERHUB_API_URL"].rstrip("/")

PUBLIC_ORIGIN = os.environ["DSH_PUBLIC_ORIGIN"].rstrip("/")

SERVICE_TOKEN = os.environ["DSH_SUPERVISION_API_TOKEN"]

DATABASE_URL = os.environ["DATABASE_URL"]

SERVICE_PATH = "/services/supervision"

SESSION_COOKIE = "dsh-platform-session"

signer = URLSafeTimedSerializer(
    os.environ["DSH_PLATFORM_SECRET"], salt="dsh-platform"
)

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    connect_args=(
        {
            "options": "-c lock_timeout=10s"
                       " -c idle_in_transaction_session_timeout=30s"
        }
        if DATABASE_URL.startswith("postgresql")
        else {}
    ),
)

app = FastAPI(title="dsh-web supervision")

HUB_ADMIN_ROLE = "platform-admin"

DEPT_ROLES = ("admin", "head", "leader")

PLATFORM_INTERNAL_URL = os.environ.get(
    "DSH_PLATFORM_INTERNAL_URL", "http://platform:8000"
).rstrip("/")

_CODE_ALPHABET = "0123456789ABCDEFGHJKLMNPQRSTUVWXYZ"


class _AuthDenied(Exception):
    """已识别的浏览器身份被平台拒绝（停用/状态不可核验）。"""

    def __init__(self, message: str, status: int):
        self.message = message
        self.status = status


@app.exception_handler(_AuthDenied)
async def _auth_denied(request: Request, exc: _AuthDenied):
    return JSONResponse({"error": exc.message}, status_code=exc.status)


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _safe_date(v) -> datetime.date | None:
    if not v:
        return None
    try:
        return datetime.date.fromisoformat(str(v).strip()[:10])
    except (TypeError, ValueError):
        return None


def _jload_list(raw) -> list:
    if isinstance(raw, list):
        return raw
    if not raw:
        return []
    try:
        val = json.loads(raw)
        return val if isinstance(val, list) else []
    except Exception:
        return []


def _jload_dict(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        val = json.loads(raw)
        return val if isinstance(val, dict) else {}
    except Exception:
        return {}


def generate_task_code(conn) -> str:
    """生成全局唯一、终身不可修改的 12 位任务编号（如 G0S78Q2KQPKW）。"""
    for _ in range(32):
        candidate = "G" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(11))
        dup = conn.execute(
            text("SELECT 1 FROM sup_tasks WHERE code = :c LIMIT 1"),
            {"c": candidate},
        ).first()
        if not dup:
            return candidate
    raise RuntimeError("无法生成唯一任务编号")
