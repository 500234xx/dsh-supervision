"""督办场景共享配置、数据库引擎、固定任务编号生成器与共享 HTTP 连接池。"""

from __future__ import annotations

import datetime
import inspect
import json
import os
import secrets
import threading
from zoneinfo import ZoneInfo

import httpx
from fastapi.responses import JSONResponse
from itsdangerous import URLSafeTimedSerializer
from sqlalchemy import create_engine, event, text


def _env_int(name: str, default: int, *, minimum: int = 1) -> int:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        val = int(raw)
    except ValueError:
        return default
    return max(minimum, val)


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

def configure_sqlite_pragmas(eng) -> None:
    """为 SQLite 引擎挂载连接级 PRAGMA（WAL 日志模式 + 30s 忙等待），降低多并发锁冲突。"""
    busy_ms = _env_int("DSH_SUP_SQLITE_BUSY_TIMEOUT_MS", 30000, minimum=1000)

    @event.listens_for(eng, "connect")
    def _on_sqlite_connect(dbapi_conn, _conn_record):
        cur = dbapi_conn.cursor()
        try:
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute(f"PRAGMA busy_timeout={busy_ms}")
        finally:
            cur.close()


_is_sqlite = DATABASE_URL.startswith("sqlite")
_engine_kwargs: dict = {
    "pool_pre_ping": True,
    "connect_args": (
        {
            "options": "-c lock_timeout=10s"
                       " -c idle_in_transaction_session_timeout=30s"
        }
        if DATABASE_URL.startswith("postgresql")
        else ({"timeout": _env_int("DSH_SUP_SQLITE_TIMEOUT", 30, minimum=1)} if _is_sqlite else {})
    ),
}
if not _is_sqlite:
    _engine_kwargs.update(
        {
            "pool_size": _env_int("DSH_SUP_DB_POOL_SIZE", 8, minimum=1),
            "max_overflow": _env_int("DSH_SUP_DB_MAX_OVERFLOW", 12, minimum=0),
            "pool_recycle": _env_int("DSH_SUP_DB_POOL_RECYCLE", 1800, minimum=1),
            "pool_timeout": _env_int("DSH_SUP_DB_POOL_TIMEOUT", 30, minimum=1),
        }
    )

engine = create_engine(DATABASE_URL, **_engine_kwargs)
if _is_sqlite:
    configure_sqlite_pragmas(engine)

_REAL_HTTPX_GET = getattr(httpx, "get", None)
_REAL_HTTPX_POST = getattr(httpx, "post", None)
_REAL_HTTPX_CLIENT = getattr(httpx, "Client", None)
_HTTP_CLIENT_LOCK = threading.Lock()
_SHARED_HTTP_CLIENT: httpx.Client | None = None


def _get_shared_http_client() -> httpx.Client:
    global _SHARED_HTTP_CLIENT
    client = _SHARED_HTTP_CLIENT
    if client is not None and not client.is_closed:
        return client
    with _HTTP_CLIENT_LOCK:
        if _SHARED_HTTP_CLIENT is None or _SHARED_HTTP_CLIENT.is_closed:
            max_connections = _env_int("DSH_SUP_HTTP_MAX_CONNECTIONS", 80, minimum=1)
            max_keepalive = min(
                max_connections,
                _env_int("DSH_SUP_HTTP_MAX_KEEPALIVE", 30, minimum=1),
            )
            _SHARED_HTTP_CLIENT = _REAL_HTTPX_CLIENT(
                limits=httpx.Limits(
                    max_connections=max_connections,
                    max_keepalive_connections=max_keepalive,
                )
            )
        return _SHARED_HTTP_CLIENT


def close_shared_http_client() -> None:
    """应用关闭时释放共享 httpx 连接池。"""
    global _SHARED_HTTP_CLIENT
    with _HTTP_CLIENT_LOCK:
        client = _SHARED_HTTP_CLIENT
        _SHARED_HTTP_CLIENT = None
    if client is not None and not client.is_closed:
        client.close()


def http_get(url: str, **kwargs) -> httpx.Response:
    """共享连接池 GET；若单测 monkeypatch 了 httpx.get/Client 或处于无 Client 协议桩环境，则自动透传。"""
    if (
        _REAL_HTTPX_CLIENT is None
        or getattr(httpx, "get", None) is not _REAL_HTTPX_GET
        or getattr(httpx, "Client", None) is not _REAL_HTTPX_CLIENT
    ):
        return httpx.get(url, **kwargs)
    return _get_shared_http_client().get(url, **kwargs)


def http_post(url: str, **kwargs) -> httpx.Response:
    """共享连接池 POST；若单测 monkeypatch 了 httpx.post/Client 或处于无 Client 协议桩环境，则自动透传。"""
    if (
        _REAL_HTTPX_CLIENT is None
        or getattr(httpx, "post", None) is not _REAL_HTTPX_POST
        or getattr(httpx, "Client", None) is not _REAL_HTTPX_CLIENT
    ):
        return httpx.post(url, **kwargs)
    return _get_shared_http_client().post(url, **kwargs)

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


def max_upload_mb() -> int:
    """统一上传文件大小上限（MB），由环境变量 SUP_MAX_UPLOAD_MB 控制，默认 30 MB。"""
    return _env_int("SUP_MAX_UPLOAD_MB", 30, minimum=1)


def max_upload_bytes() -> int:
    return max_upload_mb() * 1024 * 1024


def _upload_too_large_resp(label: str, limit_bytes: int) -> JSONResponse:
    limit_mb = max(1, (limit_bytes + 1024 * 1024 - 1) // (1024 * 1024))
    return JSONResponse(
        {
            "error": f"{label}超出大小限制（最大允许 {limit_mb} MB），请压缩或拆分后重试",
            "code": "PAYLOAD_TOO_LARGE",
            "max_bytes": limit_bytes,
        },
        status_code=413,
    )


def check_content_length_limit(
    request,
    *,
    max_bytes: int | None = None,
    multiplier: float = 1.4,
    label: str = "上传文件",
) -> JSONResponse | None:
    """在解析请求体前基于 Content-Length 拦截超大上传，返回 HTTP 413。"""
    limit = max_bytes if max_bytes is not None else max_upload_bytes()
    headers = getattr(request, "headers", None) or {}
    raw_cl = headers.get("content-length")
    if raw_cl is None:
        return None
    try:
        cl = int(str(raw_cl).strip())
    except (TypeError, ValueError):
        return None
    hard_limit = max(int(limit * multiplier), limit + 1024 * 1024)
    if cl > hard_limit:
        return _upload_too_large_resp(label, limit)
    return None


def check_bytes_limit(
    data: bytes,
    *,
    max_bytes: int | None = None,
    label: str = "上传文件",
) -> JSONResponse | None:
    limit = max_bytes if max_bytes is not None else max_upload_bytes()
    if len(data) > limit:
        return _upload_too_large_resp(label, limit)
    return None


def check_b64_size_limit(
    raw_b64: str,
    *,
    max_bytes: int | None = None,
    label: str = "上传文件",
) -> JSONResponse | None:
    """在 base64.b64decode 之前精确估算解码字节数，避免超大 Base64 报文在解码瞬间倍增内存。"""
    limit = max_bytes if max_bytes is not None else max_upload_bytes()
    txt = str(raw_b64 or "").strip()
    if txt.startswith("data:") and ";base64," in txt:
        txt = txt.split(";base64,", 1)[1].strip()
    if not txt:
        return None
    compact = "".join(txt.split()) if ("\n" in txt or "\r" in txt or " " in txt) else txt
    pad = 2 if compact.endswith("==") else (1 if compact.endswith("=") else 0)
    decoded_bytes = (len(compact) * 3) // 4 - pad
    if decoded_bytes > limit:
        return _upload_too_large_resp(label, limit)
    return None


async def read_upload_bounded(
    upload,
    *,
    max_bytes: int | None = None,
    label: str = "上传文件",
) -> tuple[bytes, JSONResponse | None]:
    """流式分块读取上传文件并在超出 SUP_MAX_UPLOAD_MB 时立即终止返回 HTTP 413。"""
    limit = max_bytes if max_bytes is not None else max_upload_bytes()
    declared_size = getattr(upload, "size", None)
    if isinstance(declared_size, int) and declared_size > limit:
        return b"", _upload_too_large_resp(label, limit)

    read_fn = getattr(upload, "read", None)
    if read_fn is None:
        return b"", None
    try:
        sig = inspect.signature(read_fn)
        accepts_size = any(
            p.kind
            in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                inspect.Parameter.VAR_POSITIONAL,
            )
            for p in sig.parameters.values()
        )
    except (TypeError, ValueError):
        accepts_size = False

    if accepts_size:
        chunk_size = min(1024 * 1024, max(64 * 1024, limit // 4 + 1))
        buf = bytearray()
        while True:
            chunk = await read_fn(chunk_size)
            if not chunk:
                break
            buf.extend(chunk)
            if len(buf) > limit:
                return b"", _upload_too_large_resp(label, limit)
        return bytes(buf), None

    raw = bytes(await read_fn() or b"")
    if len(raw) > limit:
        return b"", _upload_too_large_resp(label, limit)
    return raw, None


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

