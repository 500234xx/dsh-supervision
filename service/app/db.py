"""督办场景共享配置、数据库引擎与 FastAPI 实例。"""

import datetime
import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from itsdangerous import URLSafeTimedSerializer
from sqlalchemy import create_engine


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
    connect_args={
        "options": "-c lock_timeout=10s"
                   " -c idle_in_transaction_session_timeout=30s"
    },
)


app = FastAPI(title="dsh-web supervision")


HUB_ADMIN_ROLE = "platform-admin"


DEPT_ROLES = ("admin", "head", "leader")


PLATFORM_INTERNAL_URL = os.environ.get(
    "DSH_PLATFORM_INTERNAL_URL", "http://platform:8000"
).rstrip("/")


class _AuthDenied(Exception):
    """已识别的浏览器身份被平台拒绝（停用/状态不可核验）。"""

    def __init__(self, message: str, status: int):
        self.message = message
        self.status = status


@app.exception_handler(_AuthDenied)
async def _auth_denied(request: Request, exc: _AuthDenied):
    return JSONResponse({"error": exc.message}, status_code=exc.status)


def _safe_date(v):
    try:
        return datetime.date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None

