"""督办场景共享配置、数据库引擎、固定任务编号生成器与 FastAPI 实例。"""

import datetime
import json
import os
import secrets
from zoneinfo import ZoneInfo

from itsdangerous import URLSafeTimedSerializer
from sqlalchemy import create_engine, text


CN_TZ = ZoneInfo("Asia/Shanghai")

APP_NAME = os.environ.get("DSH_APP_NAME", "").strip()
IS_MANAGED_APP = bool(APP_NAME)

HUB_API = (
    os.environ.get("JUPYTERHUB_API_URL")
    if IS_MANAGED_APP
    else os.environ["JUPYTERHUB_API_URL"]
)
HUB_API = (HUB_API or "http://hub:8081/hub/api").rstrip("/")

PUBLIC_ORIGIN = (
    os.environ.get("DSH_PUBLIC_ORIGIN", "")
    if IS_MANAGED_APP
    else os.environ["DSH_PUBLIC_ORIGIN"]
).rstrip("/")

SERVICE_TOKEN = (
    os.environ.get("DSH_SUPERVISION_API_TOKEN")
    or os.environ.get("DSH_SERVICE_TOKEN")
    or os.environ["DSH_SUPERVISION_API_TOKEN"]
)

DATABASE_URL = (
    os.environ.get("DATABASE_URL")
    or os.environ.get("DSH_APP_DB_URL")
    or os.environ["DATABASE_URL"]
)

SERVICE_PATH = (
    f"/services/platform/apps/{APP_NAME}"
    if IS_MANAGED_APP
    else "/services/supervision"
)

SESSION_COOKIE = "dsh-platform-session"

signer = URLSafeTimedSerializer(
    os.environ.get("DSH_PLATFORM_SECRET")
    or (SERVICE_TOKEN if IS_MANAGED_APP else os.environ["DSH_PLATFORM_SECRET"]),
    salt="dsh-platform",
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

HUB_ADMIN_ROLE = "platform-admin"

DEPT_ROLES = ("admin", "head", "leader")

PLATFORM_INTERNAL_URL = (
    os.environ.get("DSH_PLATFORM_INTERNAL_URL")
    or os.environ.get("DSH_PLATFORM_URL")
    or "http://platform:8000"
).rstrip("/")

_CODE_ALPHABET = "0123456789ABCDEFGHJKLMNPQRSTUVWXYZ"


class _AuthDenied(Exception):
    """已识别的浏览器身份被平台拒绝（停用/状态不可核验）。"""

    def __init__(self, message: str, status: int):
        self.message = message
        self.status = status


def today_cn() -> datetime.date:
    """统一以东八区（Asia/Shanghai）自然日作为业务判定基准，消除 UTC 00:00~08:00 跨日偏差。"""
    return datetime.datetime.now(CN_TZ).date()


def _now_iso() -> str:
    """统一生成带 +08:00 时区偏移的 ISO 时间戳，保证字符串前缀 YYYY-MM-DD 与北京时间自然日一致。"""
    return datetime.datetime.now(CN_TZ).isoformat(timespec="seconds")


def date_str_cn(val) -> str:
    """将数据库中的时间戳或日期对象转换为北京时间 YYYY-MM-DD 字符串。"""
    if not val:
        return ""
    if isinstance(val, datetime.datetime):
        dt = val.astimezone(CN_TZ) if val.tzinfo else val.replace(tzinfo=datetime.timezone.utc).astimezone(CN_TZ)
        return dt.date().isoformat()
    if isinstance(val, datetime.date):
        return val.isoformat()
    s = str(val).strip()
    if len(s) == 10 and s[4:5] == "-" and s[7:8] == "-":
        return s
    try:
        norm = s[:-1] + "+00:00" if s.endswith("Z") else s
        dt = datetime.datetime.fromisoformat(norm)
        if dt.tzinfo is not None:
            dt = dt.astimezone(CN_TZ)
        return dt.date().isoformat()
    except Exception:
        return s[:10]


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


def format_display_code(task_row) -> str:
    """生成人类易读展示编号 DB-YYYY-NNN（如 DB-2026-001）：
    年份取 assign_date 或 created_at 前 4 位（兜底 2026），序号取 seq_no（兜底 seq / id）。
    """
    if task_row is None:
        return "DB-2026-001"

    def _get(k):
        if isinstance(task_row, dict) or hasattr(task_row, "get"):
            return task_row.get(k)
        return getattr(task_row, k, None)

    year = "2026"
    for field in ("assign_date", "created_at"):
        raw = str(_get(field) or "").strip()
        cand = raw[:4]
        if len(cand) == 4 and cand.isdigit() and 1990 <= int(cand) <= 2100:
            year = cand
            break

    raw_seq = _get("seq_no") or _get("seq") or _get("id") or 1
    try:
        seq_int = max(1, int(raw_seq))
    except (TypeError, ValueError):
        seq_int = 1
    return f"DB-{year}-{seq_int:03d}"

