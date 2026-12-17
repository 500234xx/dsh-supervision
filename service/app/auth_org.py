"""督办 2.1 身份鉴权、底座实名账号消费（/api/idp/directory 零组织树依赖）与内部「督办成员与归口配置表」管理。"""

from __future__ import annotations

import asyncio
import html
import io
import json
import logging
import os
import re
import threading
import time
import urllib.parse
import weakref
from typing import NoReturn

import httpx
import sqlalchemy as sa
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from itsdangerous import BadSignature
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import text

from app.db import (
    DEPT_ROLES,
    HUB_ADMIN_ROLE,
    HUB_API,
    IS_MANAGED_APP,
    PLATFORM_INTERNAL_URL,
    PUBLIC_ORIGIN,
    SERVICE_PATH,
    SERVICE_TOKEN,
    SESSION_COOKIE,
    _AuthDenied,
    _jload_list,
    _now_iso,
    check_content_length_limit,
    engine,
    http_get,
    read_upload_bounded,
    signer,
)
from app.xlsx_norm import iter_sheet_rows_bounded

UNASSIGNED_DEPT_LABEL = "待分配归口"
SCOPE_DENIED_MSG = "当前账号未在督办成员准入名单内，请联系督办管理员开通"
PRODUCT_NAME = (os.environ.get("DSH_PRODUCT_NAME") or "重点工作督办").strip() or "重点工作督办"

_log = logging.getLogger("supervision.auth_org")

_SCHEMA_CAP_LOCK = threading.Lock()
_SCHEMA_CAP_CACHE: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def _conn_bind_engine(conn):
    return getattr(conn, "engine", None)


def _cached_has_table(conn, table_name: str) -> bool:
    """按 SQLAlchemy Engine 实例缓存表存在性探测结果，消除每请求重复查询 information_schema / sqlite_master。"""
    eng = _conn_bind_engine(conn)
    if eng is None:
        return bool(sa.inspect(conn).has_table(table_name))
    with _SCHEMA_CAP_LOCK:
        entry = _SCHEMA_CAP_CACHE.get(eng)
        if entry is not None and table_name in entry["tables"]:
            return entry["tables"][table_name]
    exists = bool(sa.inspect(conn).has_table(table_name))
    with _SCHEMA_CAP_LOCK:
        entry = _SCHEMA_CAP_CACHE.get(eng)
        if entry is None:
            entry = {"tables": {}, "columns": {}}
            _SCHEMA_CAP_CACHE[eng] = entry
        entry["tables"][table_name] = exists
    return exists


def _cached_table_columns(conn, table_name: str) -> frozenset[str]:
    """按 SQLAlchemy Engine 实例缓存表列集合探测结果，DDL 变更后经 _invalidate_schema_cache 刷新。"""
    eng = _conn_bind_engine(conn)
    if eng is None:
        insp = sa.inspect(conn)
        if not insp.has_table(table_name):
            return frozenset()
        return frozenset(c["name"] for c in insp.get_columns(table_name))
    with _SCHEMA_CAP_LOCK:
        entry = _SCHEMA_CAP_CACHE.get(eng)
        if entry is not None and table_name in entry["columns"]:
            return entry["columns"][table_name]
    if not _cached_has_table(conn, table_name):
        cols: frozenset[str] = frozenset()
    else:
        cols = frozenset(c["name"] for c in sa.inspect(conn).get_columns(table_name))
    with _SCHEMA_CAP_LOCK:
        entry = _SCHEMA_CAP_CACHE.get(eng)
        if entry is None:
            entry = {"tables": {}, "columns": {}}
            _SCHEMA_CAP_CACHE[eng] = entry
        entry["columns"][table_name] = cols
    return cols


def _invalidate_schema_cache(conn_or_engine, table_name: str | None = None) -> None:
    eng = (
        conn_or_engine
        if hasattr(conn_or_engine, "pool")
        else _conn_bind_engine(conn_or_engine)
    )
    if eng is None:
        return
    with _SCHEMA_CAP_LOCK:
        if table_name is None:
            _SCHEMA_CAP_CACHE.pop(eng, None)
        else:
            entry = _SCHEMA_CAP_CACHE.get(eng)
            if entry is not None:
                entry["tables"].pop(table_name, None)
                entry["columns"].pop(table_name, None)


def _fail_loud_auth_db(context: str, exc: Exception) -> NoReturn:
    """权限与策略数据库查询异常一律 Fail-Loud（记日志并抛 HTTP 503），严禁静默吞错或返回假安全态。"""
    if isinstance(exc, HTTPException):
        raise exc
    _log.exception("[auth_org] %s failed: %s", context, exc)
    raise HTTPException(
        status_code=503,
        detail=f"权限与配置数据读取异常（{context}），请稍后重试",
    ) from exc


def get_org_name(*, conn=None) -> str:
    """动态读取当前组织/单位显示名（优先 sup_settings['org_name'] -> DSH_ORG_NAME -> PRODUCT_NAME）。"""
    def _read_setting(c) -> str:
        if not _cached_has_table(c, "sup_settings"):
            return ""
        val = c.execute(
            text("SELECT value FROM sup_settings WHERE key = 'org_name' LIMIT 1")
        ).scalar()
        return str(val or "").strip()

    try:
        db_val = _read_setting(conn) if conn is not None else ""
        if conn is None:
            with engine.connect() as c_new:
                db_val = _read_setting(c_new)
        if db_val:
            return db_val
    except Exception as exc:
        _log.warning("[auth_org] 读取 org_name 配置失败，回退环境变量: %s", exc)
    env_org = (os.environ.get("DSH_ORG_NAME") or "").strip()
    if env_org:
        return env_org
    env_prod = (os.environ.get("DSH_PRODUCT_NAME") or "").strip()
    return env_prod or PRODUCT_NAME

# 督办内部 4 大标准业务角色（v2.5.5 统一收敛：督办管理员并入督办专责、部门管理员能力并入部门负责人，支持任意多角色无冲突叠加）
MEMBER_ROLE_DEFS: tuple[tuple[str, str], ...] = (
    ("inspector", "督办专责"),
    ("leader", "领导"),
    ("dept_head", "部门负责人"),
    ("executor", "执行人"),
)

ROLE_CODE_TO_ZH: dict[str, str] = dict(MEMBER_ROLE_DEFS)
ROLE_ALIAS_TO_CODE: dict[str, str] = {
    "sup_admin": "inspector",
    "督办管理员": "inspector",
    "督办场景管理员": "inspector",
    "管理员": "inspector",
    "inspector": "inspector",
    "督办专责": "inspector",
    "专责": "inspector",
    "leader": "leader",
    "分管领导": "leader",
    "牵头领导": "leader",
    "任务牵头领导": "leader",
    "任务下达领导": "leader",
    "主要负责人": "leader",
    "单位主要负责人": "leader",
    "公司领导": "leader",
    "领导": "leader",
    "dept_head": "dept_head",
    "head": "dept_head",
    "部门负责人": "dept_head",
    "部门主任": "dept_head",
    "中心主任": "dept_head",
    "专班负责人": "dept_head",
    "归口负责人": "dept_head",
    "dept_admin": "dept_head",
    "admin": "dept_head",
    "部门管理员": "dept_head",
    "部门综合员": "dept_head",
    "executor": "executor",
    "承办人": "executor",
    "具体执行人": "executor",
    "执行人": "executor",
    "经办人": "executor",
}
ROLE_ORDER_INDEX: dict[str, int] = {code: idx for idx, (code, _) in enumerate(MEMBER_ROLE_DEFS)}

# 可配置驾驶舱/工作台标准标识（按角色默认派生，督办专责/管理员可按人手动叠加或定制）
VALID_DASHBOARD_VIEWS: tuple[str, ...] = (
    "company_cockpit",
    "leader_cockpit",
    "dept",
    "todo",
)
DASHBOARD_VIEW_LABELS: dict[str, str] = {
    "company_cockpit": "全景驾驶舱",
    "leader_cockpit": "领导驾驶舱",
    "dept": "部门工作台",
    "todo": "个人工作台",
}
_DASHBOARD_VIEW_ORDER: dict[str, int] = {k: i for i, k in enumerate(VALID_DASHBOARD_VIEWS)}


def parse_dashboard_views(raw) -> list[str] | None:
    """解析成员自定义可见驾驶舱配置：None 表示跟随角色默认；非空/空列表校验全部标识合法性（Fail-Loud）。"""
    if raw is None:
        return None
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return None
        try:
            raw = json.loads(s)
        except Exception as exc:
            raise ValueError("dashboard_views JSON 格式非法") from exc
    if not isinstance(raw, list):
        raise ValueError("dashboard_views 必须为数组或 null")
    out: list[str] = []
    bad: list[str] = []
    for item in raw:
        v = str(item or "").strip()
        if not v:
            continue
        if v not in VALID_DASHBOARD_VIEWS:
            bad.append(v)
        elif v not in out:
            out.append(v)
    if bad:
        raise ValueError(f"包含不支持的驾驶舱配置项：{'、'.join(bad)}")
    out.sort(key=lambda k: _DASHBOARD_VIEW_ORDER.get(k, 99))
    return out


def compute_default_dashboard_views(
    *,
    is_inspector: bool = False,
    is_leader: bool = False,
    is_dept_manager: bool = False,
    is_executor: bool = False,
    is_platform_admin: bool = False,
    company_readonly_view: bool = False,
) -> list[str]:
    """根据用户当前角色自动派生默认可见驾驶舱/工作台列表。"""
    views: list[str] = []
    if is_inspector or company_readonly_view:
        views.append("company_cockpit")
    if is_leader:
        views.append("leader_cockpit")
    if is_dept_manager:
        views.append("dept")
    if is_executor or (not views and not is_platform_admin):
        views.append("todo")
    views.sort(key=lambda k: _DASHBOARD_VIEW_ORDER.get(k, 99))
    return views


def resolve_user_dashboard_views(
    *,
    custom_views: list[str] | None,
    is_inspector: bool = False,
    is_leader: bool = False,
    is_dept_manager: bool = False,
    is_executor: bool = False,
    is_platform_admin: bool = False,
    company_readonly_view: bool = False,
) -> tuple[list[str], list[str] | None, list[str]]:
    """返回 (effective_views, custom_views, default_views)。"""
    defaults = compute_default_dashboard_views(
        is_inspector=is_inspector,
        is_leader=is_leader,
        is_dept_manager=is_dept_manager,
        is_executor=is_executor,
        is_platform_admin=is_platform_admin,
        company_readonly_view=company_readonly_view,
    )
    if custom_views is not None:
        eff = list(custom_views)
        if company_readonly_view and "company_cockpit" not in eff:
            eff.append("company_cockpit")
        eff.sort(key=lambda k: _DASHBOARD_VIEW_ORDER.get(k, 99))
        return eff, list(custom_views), defaults
    return defaults, None, defaults


def parse_member_roles(raw_roles) -> list[str]:
    """解析角色数组或分隔符文本为标准去重有序代码列表；遇到未知角色名立即抛 ValueError（Fail-Loud）。"""
    tokens: list[str] = []
    if isinstance(raw_roles, list):
        for item in raw_roles:
            for sub in re.split(r"[/,，、；;|\s]+", str(item or "").strip()):
                if sub.strip():
                    tokens.append(sub.strip())
    elif isinstance(raw_roles, str):
        for sub in re.split(r"[/,，、；;|\s]+", raw_roles.strip()):
            if sub.strip():
                tokens.append(sub.strip())
    elif raw_roles is not None:
        raise ValueError("角色字段格式非法")

    out: list[str] = []
    bad: list[str] = []
    for tok in tokens:
        if tok in ("无", "-", "—"):
            continue
        code = ROLE_ALIAS_TO_CODE.get(tok) or ROLE_ALIAS_TO_CODE.get(tok.lower())
        if not code:
            bad.append(tok)
        elif code not in out:
            out.append(code)
    if bad:
        valid_labels = "、".join(zh for _, zh in MEMBER_ROLE_DEFS)
        raise ValueError(f"包含不支持的督办角色「{'、'.join(bad)}」（可选角色：{valid_labels}）")
    out.sort(key=lambda c: ROLE_ORDER_INDEX.get(c, 99))
    return out


def format_member_roles_zh(roles: list[str]) -> list[str]:
    return [ROLE_CODE_TO_ZH.get(r, r) for r in roles if r in ROLE_CODE_TO_ZH]


def _ensure_sup_members_table(conn) -> None:
    """确保 sup_members 表及 company_readonly_view / sort_no / dashboard_views 字段存在（兼容未跑 Alembic 的内存 SQLite 单元测试环境）。"""
    if not _cached_has_table(conn, "sup_members"):
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS sup_members ("
                " username TEXT PRIMARY KEY,"
                " display_name TEXT NOT NULL DEFAULT '',"
                " unit_tag TEXT NOT NULL DEFAULT '',"
                " dept_tag TEXT NOT NULL DEFAULT '',"
                " roles TEXT NOT NULL DEFAULT '[]',"
                " company_readonly_view BOOLEAN NOT NULL DEFAULT FALSE,"
                " sort_no INTEGER NOT NULL DEFAULT 1000,"
                " dashboard_views TEXT,"
                " updated_by TEXT,"
                " updated_at TEXT"
                ")"
            )
        )
        _invalidate_schema_cache(conn, "sup_members")
        return
    cols = _cached_table_columns(conn, "sup_members")
    if not {"company_readonly_view", "sort_no", "dashboard_views"} <= cols:
        live_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_members")}
        if live_cols != cols:
            _invalidate_schema_cache(conn, "sup_members")
            cols = live_cols
    altered = False
    if "company_readonly_view" not in cols:
        conn.execute(
            text(
                "ALTER TABLE sup_members"
                " ADD COLUMN company_readonly_view BOOLEAN NOT NULL DEFAULT FALSE"
            )
        )
        altered = True
    if "sort_no" not in cols:
        conn.execute(
            text(
                "ALTER TABLE sup_members"
                " ADD COLUMN sort_no INTEGER NOT NULL DEFAULT 1000"
            )
        )
        altered = True
    if "dashboard_views" not in cols:
        conn.execute(
            text(
                "ALTER TABLE sup_members"
                " ADD COLUMN dashboard_views TEXT"
            )
        )
        altered = True
    if altered:
        _invalidate_schema_cache(conn, "sup_members")


def _ensure_dept_extra_cols(conn) -> set[str]:
    cols = set(_cached_table_columns(conn, "departments"))
    if _cached_has_table(conn, "departments") and "head_users" not in cols:
        live_cols = {c["name"] for c in sa.inspect(conn).get_columns("departments")}
        if "head_users" not in live_cols:
            conn.execute(
                text("ALTER TABLE departments ADD COLUMN head_users TEXT NOT NULL DEFAULT '[]'")
            )
        _invalidate_schema_cache(conn, "departments")
        cols = set(_cached_table_columns(conn, "departments"))
    return cols


def _get_dept_heads_in_tx(conn, dept_id: int) -> list[str]:
    """读取部门全部负责人列表（departments.head_users 与 dept_roles(head) 并集保序；纯只读不触发 DDL）。"""
    d_cols = (
        set(_cached_table_columns(conn, "departments"))
        if _cached_has_table(conn, "departments")
        else set()
    )
    out: list[str] = []
    if "head_users" in d_cols:
        raw = conn.execute(
            text("SELECT head_users FROM departments WHERE id = :i"),
            {"i": int(dept_id)},
        ).scalar()
        for u in _jload_list(raw):
            cu = str(u or "").strip()
            if cu and cu not in out:
                out.append(cu)
    if _cached_has_table(conn, "dept_roles"):
        r_head = conn.execute(
            text("SELECT username FROM dept_roles WHERE dept_id = :i AND role = 'head' LIMIT 1"),
            {"i": int(dept_id)},
        ).scalar()
        cu = str(r_head or "").strip()
        if cu and cu not in out:
            out.insert(0, cu)
    return out


def _save_dept_heads_in_tx(conn, dept_id: int, heads: list[str]) -> list[str]:
    """写入部门多位负责人并同步 dept_roles(role='head') 为首位负责人。"""
    cleaned: list[str] = []
    for u in heads or []:
        cu = str(u or "").strip()
        if cu and cu not in cleaned:
            cleaned.append(cu)
    d_cols = _ensure_dept_extra_cols(conn)
    if "head_users" in d_cols:
        conn.execute(
            text("UPDATE departments SET head_users = :hu WHERE id = :i"),
            {"hu": json.dumps(cleaned, ensure_ascii=False), "i": int(dept_id)},
        )
    if _cached_has_table(conn, "dept_roles"):
        if cleaned:
            conn.execute(
                text(
                    "INSERT INTO dept_roles (dept_id, role, username)"
                    " VALUES (:d, 'head', :u) ON CONFLICT (dept_id, role)"
                    " DO UPDATE SET username = :u"
                ),
                {"d": int(dept_id), "u": cleaned[0]},
            )
        else:
            conn.execute(
                text("DELETE FROM dept_roles WHERE dept_id = :d AND role = 'head'"),
                {"d": int(dept_id)},
            )
    return cleaned


def _user_for_token(token: str) -> str | None:
    """用调用方的令牌问 hub 它是谁的；无效返回 None。"""
    try:
        r = http_get(
            f"{HUB_API}/user",
            headers={"Authorization": f"token {token}"},
            timeout=10,
        )
    except httpx.HTTPError:
        return None
    if r.status_code != 200:
        return None
    return r.json().get("name")


def _browser_user(request: Request) -> str | None:
    raw = request.cookies.get(SESSION_COOKIE)
    if not raw:
        return None
    try:
        return signer.loads(raw, max_age=86400).get("u")
    except BadSignature:
        return None


def _managed_header_identity(request: Request) -> tuple[str | None, str | None]:
    """仅在 V3 全栈一体包受管容器（IS_MANAGED_APP）内采信底座反代剥离客户端伪造头后注入的 X-DSH-* 头。"""
    if not IS_MANAGED_APP:
        return None, None
    headers = getattr(request, "headers", None) or {}
    uname = (headers.get("x-dsh-user") or "").strip()
    if not uname:
        return None, None
    raw_src = (headers.get("x-dsh-source") or "instance").strip().lower()
    src = "browser" if raw_src == "browser" else "instance"
    return uname, src


def whoami(request: Request):
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("token "):
        name = _user_for_token(auth.split(None, 1)[1])
        if not name:
            return JSONResponse({"error": "invalid token"}, status_code=401)
        return {"username": name, "source": "instance", "authenticated": True}
    is_probe = request.query_params.get("probe") == "1"
    m_name, m_src = _managed_header_identity(request)
    if m_name:
        try:
            _check_enabled(m_name)
            return {"username": m_name, "source": m_src, "authenticated": True}
        except Exception:
            if is_probe:
                return {"username": None, "authenticated": False}
            raise
    name = _browser_user(request)
    if name:
        try:
            _check_enabled(name)
            return {"username": name, "source": "browser", "authenticated": True}
        except Exception:
            if is_probe:
                return {"username": None, "authenticated": False}
            raise
    if is_probe:
        return {"username": None, "authenticated": False}
    return JSONResponse(
        {
            "error": "login required",
            "login_url": f"{SERVICE_PATH}/oauth_login",
        },
        status_code=401,
    )


async def oauth_login(request: Request):
    """会话统一由平台签发：跳到平台的 oauth_login，认证完成回 next。"""
    next_url = request.query_params.get("next") or SERVICE_PATH + "/"
    if not next_url.startswith("/") or next_url.startswith("//"):
        next_url = SERVICE_PATH + "/"
    origin_prefix = PUBLIC_ORIGIN if PUBLIC_ORIGIN else ""
    return RedirectResponse(
        f"{origin_prefix}/services/platform/oauth_login?next="
        + urllib.parse.quote(next_url, safe="")
    )


async def healthz():
    return {"ok": True, "product_name": PRODUCT_NAME}


def _render_root_card_html(
    title: str,
    subtitle: str,
    action_href: str,
    action_label: str,
    *,
    is_denied: bool = False,
) -> str:
    accent = "#DC2626" if is_denied else "#006B5B"
    badge = "403 督办访问受限" if is_denied else "重点工作督办"
    return (
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>" + html.escape(title) + "</title>"
        "<style>"
        "body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;"
        "background:#F4F7F6;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;color:#182220;padding:20px}"
        ".card{max-width:460px;width:100%;background:#fff;border:1px solid #E5EBE9;"
        f"border-top:4px solid {accent};border-radius:12px;padding:28px 26px;box-shadow:0 6px 24px rgba(17,27,25,.06)}}"
        f".tag{{display:inline-block;padding:3px 10px;border-radius:999px;font-size:12px;font-weight:600;color:{accent};background:rgba(0,107,91,.08);margin-bottom:12px}}"
        "h1{margin:0 0 10px;font-size:20px;font-weight:600;color:#111B19}"
        "p{margin:0 0 20px;font-size:13.5px;line-height:1.65;color:#5F6E6B}"
        ".btn{display:inline-flex;align-items:center;justify-content:center;height:36px;padding:0 18px;"
        "border-radius:8px;background:#006B5B;color:#fff;text-decoration:none;font-size:13.5px;font-weight:500}"
        ".btn:hover{background:#005447}"
        "</style></head><body><div class='card'>"
        f"<div class='tag'>{html.escape(badge)}</div>"
        f"<h1>{html.escape(title)}</h1>"
        f"<p>{html.escape(subtitle)}</p>"
        f"<a class='btn' href='{html.escape(action_href)}'>{html.escape(action_label)}</a>"
        "</div></body></html>"
    )


def root_page(request: Request):
    """服务根路径：未登录送去认证；范围外账号返回中文 403 卡片；正常账号引导进入工作台督办面板。"""
    name, _ = _identify(request)
    if not name:
        return RedirectResponse(f"{SERVICE_PATH}/oauth_login")
    if not _is_in_supervision_scope(name):
        return HTMLResponse(
            _render_root_card_html(
                SCOPE_DENIED_MSG,
                f"账号「{name}」尚未加入当前督办业务成员名单。如需开通请联系督办管理员在「组织与权限」中配置或导入。",
                f"{PUBLIC_ORIGIN}/",
                "返回平台工作台",
                is_denied=True,
            ),
            status_code=403,
        )
    return HTMLResponse(
        _render_root_card_html(
            "重点工作督办服务运行正常",
            f"当前已登录账号：{name}。请前往平台工作台左侧栏点击「重点工作督办」进入业务面板。",
            f"{PUBLIC_ORIGIN}/",
            "进入平台工作台",
        ),
        status_code=200,
    )


def _check_enabled(username: str):
    """停用账号的浏览器会话立即失效；查不到状态时按平台故障拒绝。"""
    directory = _users_directory(force=False)
    if directory is None or username not in directory:
        directory = _users_directory(force=True)
    if directory is None:
        raise _AuthDenied("无法核验账号启用状态，请稍后重试", 503)
    if not directory.get(username, False):
        raise _AuthDenied("当前账号已停用或未授权", 401)


def _identify(request: Request):
    """返回 (username, source)；未认出时 (None, None)。"""
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("token "):
        name = _user_for_token(auth.split(None, 1)[1])
        if name:
            _check_enabled(name)
            return (name, "instance")
        return (None, None)
    m_name, m_src = _managed_header_identity(request)
    if m_name:
        _check_enabled(m_name)
        return (m_name, m_src)
    name = _browser_user(request)
    if name:
        _check_enabled(name)
        return (name, "browser")
    return (None, None)


def _hub_get(path: str) -> httpx.Response:
    return http_get(
        f"{HUB_API}{path}",
        headers={"Authorization": f"token {SERVICE_TOKEN}"},
        timeout=10,
    )


_DIR_CACHE: dict = {"at": 0.0, "fail_at": 0.0, "data": None}
_USERS_DIR_CACHE: dict = {"at": 0.0, "data": None}


def _invalidate_dir_cache() -> None:
    _DIR_CACHE["at"] = 0.0
    _DIR_CACHE["fail_at"] = 0.0
    _DIR_CACHE["data"] = None
    _USERS_DIR_CACHE["at"] = 0.0
    _USERS_DIR_CACHE["data"] = None


def _is_user_app_authorized(user_obj: dict) -> bool:
    """判定平台名录记录是否对本应用有效授权：启用且未被 app_authorized=false 排除。"""
    if not isinstance(user_obj, dict) or not user_obj.get("username"):
        return False
    if not bool(user_obj.get("enabled", True)):
        return False
    if "app_authorized" in user_obj and not bool(user_obj.get("app_authorized")):
        return False
    return True


def _platform_directory(force: bool = False) -> dict | None:
    """从底座 GET /api/idp/directory?app=...&authorized_only=1 拉取已获授本场景的在用实名账号名录。"""
    now = time.monotonic()
    if not force:
        if _DIR_CACHE["data"] is not None and (now - _DIR_CACHE["at"]) < 15.0:
            return _DIR_CACHE["data"]
        if _DIR_CACHE["data"] is None and _DIR_CACHE["fail_at"] and (now - _DIR_CACHE["fail_at"]) < 3.0:
            return None
    app_slug = (os.environ.get("DSH_APP_NAME") or "dsh-web-supervision").strip() or "dsh-web-supervision"
    try:
        r = http_get(
            f"{PLATFORM_INTERNAL_URL}/api/idp/directory",
            params={"app": app_slug, "authorized_only": "1"},
            headers={"Authorization": f"token {SERVICE_TOKEN}"},
            timeout=5,
        )
        if r.status_code == 200:
            data = r.json()
            _DIR_CACHE["at"] = now
            _DIR_CACHE["fail_at"] = 0.0
            _DIR_CACHE["data"] = data
            return data
    except httpx.HTTPError:
        _DIR_CACHE["fail_at"] = now
    return _DIR_CACHE["data"]


def _coerce_bool_col(val) -> bool:
    if isinstance(val, bool):
        return val
    if val is None:
        return False
    return str(val).strip().lower() in ("1", "true", "yes", "t")


def _load_sup_members_map(*, conn=None) -> dict[str, dict]:
    """读取督办自身数据库维护的「督办成员与归口配置表（sup_members）」。"""
    out: dict[str, dict] = {}

    def _read(c) -> None:
        if not _cached_has_table(c, "sup_members"):
            return
        sm_cols = _cached_table_columns(c, "sup_members")
        crv_sel = (
            "company_readonly_view"
            if "company_readonly_view" in sm_cols
            else "0 AS company_readonly_view"
        )
        sn_sel = "sort_no" if "sort_no" in sm_cols else "1000 AS sort_no"
        dv_sel = "dashboard_views" if "dashboard_views" in sm_cols else "NULL AS dashboard_views"
        rows = c.execute(
            text(
                "SELECT username, display_name, unit_tag, dept_tag, roles,"
                f" {crv_sel}, {sn_sel}, {dv_sel}, updated_by, updated_at"
                " FROM sup_members"
            )
        ).mappings().all()
        for r in rows:
            un = str(r["username"] or "").strip()
            if not un:
                continue
            raw_roles = _jload_list(r["roles"])
            try:
                dv_parsed = parse_dashboard_views(r.get("dashboard_views"))
            except ValueError:
                dv_parsed = None
            try:
                sn_val = int(r.get("sort_no")) if r.get("sort_no") is not None else 1000
            except (TypeError, ValueError):
                sn_val = 1000
            out[un] = {
                "username": un,
                "display_name": str(r["display_name"] or "").strip(),
                "unit_tag": str(r["unit_tag"] or "").strip(),
                "dept_tag": str(r["dept_tag"] or "").strip(),
                "roles": [str(x).strip() for x in raw_roles if str(x).strip()],
                "company_readonly_view": _coerce_bool_col(r.get("company_readonly_view")),
                "sort_no": sn_val,
                "dashboard_views": dv_parsed,
                "updated_by": str(r["updated_by"] or ""),
                "updated_at": str(r["updated_at"] or ""),
            }

    try:
        if conn is not None:
            _read(conn)
        else:
            with engine.connect() as c_new:
                _read(c_new)
    except Exception as exc:
        _fail_loud_auth_db("读取督办成员配置", exc)
    return out


def _has_company_readonly_view(username: str, *, conn=None) -> bool:
    """判定账号是否显式开通「全景驾驶舱/全公司只读监督视野」（依据 sup_members.company_readonly_view 或 dashboard_views 含 company_cockpit）。"""
    un = str(username or "").strip()
    if not un:
        return False
    m = _load_sup_members_map(conn=conn).get(un)
    if not m:
        return False
    dv = m.get("dashboard_views")
    if isinstance(dv, list):
        return "company_cockpit" in dv
    return bool(m.get("company_readonly_view"))


def _real_names_map() -> dict[str, str]:
    """统一构建 username -> 真实姓名映射表（融合底座 /api/idp/directory 实名与督办内部成员表 display_name）。"""
    pdir = _platform_directory() or {}
    names: dict[str, str] = {}
    for u in pdir.get("users") or []:
        un = str(u.get("username") or "").strip()
        if un:
            names[un] = str(u.get("real_name") or un).strip() or un
    for un, m in _load_sup_members_map().items():
        disp = m.get("display_name") or ""
        if disp:
            names[un] = disp
        elif un not in names:
            names[un] = un
    return names


_ADMIN_CACHE: dict[str, tuple[float, bool]] = {}


def _is_admin(username: str) -> bool:
    """平台管理员：通过底座标准 HTTP 接口 /api/idp/user_groups/{username} 查询（15s 缓存）。"""
    now = time.monotonic()
    cached = _ADMIN_CACHE.get(username)
    if cached and (now - cached[0]) < 15.0:
        return cached[1]
    u = urllib.parse.quote(username, safe="")
    try:
        r = http_get(
            f"{PLATFORM_INTERNAL_URL}/api/idp/user_groups/{u}",
            headers={"Authorization": f"token {SERVICE_TOKEN}"},
            timeout=5,
        )
        if r.status_code == 200:
            is_adm = HUB_ADMIN_ROLE in (r.json().get("groups") or [])
            _ADMIN_CACHE[username] = (now, is_adm)
            return is_adm
    except httpx.HTTPError:
        pass
    try:
        r = _hub_get("/users/" + u)
    except httpx.HTTPError:
        res = cached[1] if cached else False
        _ADMIN_CACHE[username] = (now - 12.0, res)
        return res
    if r.status_code != 200:
        res = cached[1] if cached else False
        _ADMIN_CACHE[username] = (now - 12.0, res)
        return res
    is_adm = HUB_ADMIN_ROLE in (r.json().get("roles") or [])
    _ADMIN_CACHE[username] = (now, is_adm)
    return is_adm


def _users_directory(force: bool = False) -> dict | None:
    """账号是否可用：统一消费底座标准 /api/idp/directory 启停状态 + Hub 名录（10s 缓存）。"""
    now = time.monotonic()
    if not force and _USERS_DIR_CACHE["data"] is not None and (now - _USERS_DIR_CACHE["at"]) < 10.0:
        return _USERS_DIR_CACHE["data"]
    native: dict[str, bool] = {}
    pdir = _platform_directory(force=force)
    if pdir and isinstance(pdir.get("users"), list):
        for u in pdir["users"]:
            un = u.get("username")
            if un:
                native[un] = _is_user_app_authorized(u)
    if not IS_MANAGED_APP or not native:
        try:
            listed = _hub_get("/users")
            if listed.status_code == 200:
                for user in listed.json():
                    name = user.get("name")
                    if name and name not in native:
                        native[name] = True
        except httpx.HTTPError:
            pass
    if native:
        _USERS_DIR_CACHE["at"] = now
        _USERS_DIR_CACHE["data"] = native
        return native
    return _USERS_DIR_CACHE["data"]


def _sup_admins() -> set[str]:
    """督办场景管理员已统一并入督办专责（inspector），返回统一专责集合。"""
    return _inspectors()


def _is_sup_admin(username: str) -> bool:
    return username in _sup_admins()


def _verify_same_origin(request: Request) -> JSONResponse | None:
    """浏览器写操作同源校验：若请求携带 Origin 或 Referer 头，必须匹配平台公开源或当前 Host，拦截跨站 CSRF。"""
    method = str(getattr(request, "method", "POST") or "POST").upper()
    if method in ("GET", "HEAD", "OPTIONS"):
        return None
    headers = getattr(request, "headers", None) or {}
    origin = (headers.get("origin") or "").strip()
    referer = (headers.get("referer") or "").strip()
    if not origin and not referer:
        return None
    candidate = origin or referer
    if candidate.lower() == "null":
        return JSONResponse({"error": "拒绝跨站请求来源", "code": "ORIGIN_FORBIDDEN"}, status_code=403)
    parsed = urllib.parse.urlparse(candidate)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return JSONResponse({"error": "拒绝跨站请求来源", "code": "ORIGIN_FORBIDDEN"}, status_code=403)
    allowed_hosts: set[str] = set()
    pub_netloc = urllib.parse.urlparse(PUBLIC_ORIGIN).netloc.lower()
    if pub_netloc:
        allowed_hosts.add(pub_netloc)
    xfh = (headers.get("x-forwarded-host") or "").split(",")[0].strip().lower()
    if xfh:
        allowed_hosts.add(xfh)
    req_host = (headers.get("host") or "").split(",")[0].strip().lower()
    if req_host:
        allowed_hosts.add(req_host)
    if not allowed_hosts or parsed.netloc.lower() not in allowed_hosts:
        return JSONResponse({"error": "拒绝跨站请求来源", "code": "ORIGIN_FORBIDDEN"}, status_code=403)
    return None


def _require_platform_admin(request: Request):
    """底座平台管理员专属（最高权：授/撤督办场景管理员）。"""
    name, source = _identify(request)
    if not name:
        return None, JSONResponse({"error": "login required", "code": "LOGIN_REQUIRED"}, 401)
    if source != "browser":
        return None, JSONResponse(
            {"error": "admin actions require browser session", "code": "BROWSER_SESSION_REQUIRED"}, 403
        )
    origin_err = _verify_same_origin(request)
    if origin_err is not None:
        return None, origin_err
    if not _is_admin(name):
        return None, JSONResponse({"error": "not a platform admin", "code": "ADMIN_FORBIDDEN"}, 403)
    return name, None


def _require_admin(request: Request):
    """督办系统管理端点：浏览器登录 +（督办专责 或 底座平台管理员兜底）。"""
    name, source = _identify(request)
    if not name:
        return None, JSONResponse({"error": "login required", "code": "LOGIN_REQUIRED"}, 401)
    if source != "browser":
        return None, JSONResponse(
            {"error": "admin actions require browser session", "code": "BROWSER_SESSION_REQUIRED"}, 403
        )
    origin_err = _verify_same_origin(request)
    if origin_err is not None:
        return None, origin_err
    if not (_is_admin(name) or _is_inspector(name)):
        return None, JSONResponse({"error": "not a supervision admin", "code": "ADMIN_FORBIDDEN"}, 403)
    return name, None


def _check_selectable(username: str):
    """被选为角色的人：必须在平台启用名录内（若平台名录暂空但已在 sup_members 登记亦允许）。"""
    directory = _users_directory(force=True)
    if directory is None:
        return JSONResponse(
            {"error": "cannot verify account status"}, status_code=503
        )
    if username not in directory:
        members = _load_sup_members_map()
        if username in members:
            return None
        return JSONResponse({"error": f"no such user: {username}"}, 404)
    if not directory[username]:
        return JSONResponse(
            {"error": f"user disabled: {username}"}, status_code=409
        )
    return None


def _get_member_only_access(*, conn=None) -> bool:
    """可选开关：是否仅允许已配置在督办成员表/角色表内的账号访问督办（默认 false 全员实名账号放行）。"""
    def _read(c) -> bool:
        if not _cached_has_table(c, "sup_settings"):
            return False
        val = c.execute(
            text("SELECT value FROM sup_settings WHERE key = 'member_only_access' LIMIT 1")
        ).scalar()
        return str(val or "").strip().lower() in ("1", "true", "yes")

    try:
        if conn is not None:
            return _read(conn)
        with engine.connect() as c_new:
            return _read(c_new)
    except Exception as exc:
        _fail_loud_auth_db("读取准入策略", exc)


def _is_in_supervision_scope(username: str) -> bool:
    """校验用户是否允许进入督办业务（仅以底座 /ops 场景授权为准）：
    - 平台管理员 / 督办管理员始终放行；
    - 消费底座 /api/idp/directory?app=dsh-web-supervision&authorized_only=1 返回的实名授权名录：
      若平台返回了名录列表，仅在名单内且 enabled & app_authorized 为真时放行，外部未授权账号一律 403；
    - 若平台名录暂不可达（如离线单测），放行已存在内部配置或全员（受 member_only_access 保底）。
    """
    if not username:
        return False
    if _is_admin(username) or _is_inspector(username):
        return True
    pdir = _platform_directory()
    if pdir and isinstance(pdir.get("users"), list) and len(pdir["users"]) > 0:
        matched = next(
            (u for u in pdir["users"] if isinstance(u, dict) and u.get("username") == username),
            None,
        )
        if matched is None or not _is_user_app_authorized(matched):
            return False
    if not _get_member_only_access():
        return True
    try:
        with engine.connect() as conn:
            if _cached_has_table(conn, "sup_members"):
                in_m = conn.execute(
                    text("SELECT 1 FROM sup_members WHERE username = :u LIMIT 1"),
                    {"u": username},
                ).first()
                if in_m:
                    return True
            if _cached_has_table(conn, "platform_roles"):
                in_pr = conn.execute(
                    text("SELECT 1 FROM platform_roles WHERE username = :u LIMIT 1"),
                    {"u": username},
                ).first()
                if in_pr:
                    return True
            has_depts = _cached_has_table(conn, "departments")
            if has_depts and _cached_has_table(conn, "dept_roles"):
                in_dr = conn.execute(
                    text(
                        "SELECT 1 FROM dept_roles dr JOIN departments d ON d.id = dr.dept_id"
                        " WHERE dr.username = :u AND d.enabled = true LIMIT 1"
                    ),
                    {"u": username},
                ).first()
                if in_dr:
                    return True
            if has_depts and _cached_has_table(conn, "user_departments"):
                in_ud = conn.execute(
                    text(
                        "SELECT 1 FROM user_departments ud JOIN departments d ON d.id = ud.dept_id"
                        " WHERE ud.username = :u AND d.enabled = true LIMIT 1"
                    ),
                    {"u": username},
                ).first()
                if in_ud:
                    return True
    except Exception as exc:
        _fail_loud_auth_db("校验督办访问准入", exc)
    return False


def _resolve_canonical_dept_name(conn, raw_name: str) -> str:
    """将输入的部门名/显式配置别名归一到唯一启用态正式部门名（仅采信精确匹配与显式配置别名，绝不靠启发式猜词或盲目去括号误吞独立合法部门）。"""
    clean = str(raw_name or "").strip()
    if not clean:
        return ""
    if not _cached_has_table(conn, "departments"):
        return clean
    rows = [
        dict(r)
        for r in conn.execute(
            text("SELECT id, name, enabled FROM departments ORDER BY id")
        ).mappings().all()
    ]
    if not rows:
        return clean
    enabled_names = {
        str(r["name"] or "").strip()
        for r in rows
        if r.get("enabled") and str(r["name"] or "").strip()
    }
    if clean in enabled_names:
        return clean

    explicit_aliases: dict[str, str] = {}
    env_raw = (os.environ.get("DSH_SUP_DEPT_ABBREV_MAP") or "").strip()
    if env_raw:
        try:
            env_obj = json.loads(env_raw)
            if isinstance(env_obj, dict):
                for k, v in env_obj.items():
                    ck, cv = str(k or "").strip(), str(v or "").strip()
                    if ck and cv:
                        explicit_aliases[ck] = cv
        except Exception:
            pass
    explicit_aliases.update(_read_setting_json_dict(conn, "dept_abbrev_map"))

    mapped = str(explicit_aliases.get(clean) or "").strip()
    if mapped and mapped in enabled_names:
        return mapped
    return clean


def _ensure_dept_for_tag(conn, dept_tag: str, unit_tag: str = "") -> tuple[int, bool]:
    """根据内部配置的 dept_tag（及可选 unit_tag）幂等获取或创建启用态归口部门，返回 (dept_id, created)。"""
    dept_tag = _resolve_canonical_dept_name(conn, dept_tag)
    d_cols = _ensure_dept_extra_cols(conn)
    has_cname = "company_name" in d_cols
    has_cid = "company_id" in d_cols

    row = conn.execute(
        text("SELECT id FROM departments WHERE name = :n ORDER BY id LIMIT 1"),
        {"n": dept_tag},
    ).first()
    if row:
        did = int(row.id)
        if has_cname and unit_tag:
            conn.execute(
                text(
                    "UPDATE departments SET enabled = true, company_name = :cn WHERE id = :i"
                ),
                {"cn": unit_tag, "i": did},
            )
        else:
            conn.execute(
                text("UPDATE departments SET enabled = true WHERE id = :i"),
                {"i": did},
            )
        return did, False

    if has_cid and has_cname:
        did = conn.execute(
            text(
                "INSERT INTO departments (name, company_id, company_name, enabled)"
                " VALUES (:n, '', :cn, true) RETURNING id"
            ),
            {"n": dept_tag, "cn": unit_tag},
        ).scalar()
    else:
        did = conn.execute(
            text("INSERT INTO departments (name, enabled) VALUES (:n, true) RETURNING id"),
            {"n": dept_tag},
        ).scalar()
    return int(did), True


def _refresh_sup_member_from_tables(conn, username: str, *, actor: str = "system") -> None:
    """当通过部门角色矩阵或全局角色快捷卡片修改时，反向同步维护 sup_members，保持单一事实源。"""
    un = str(username or "").strip()
    if not un:
        return
    _ensure_sup_members_table(conn)
    cur = conn.execute(
        text("SELECT display_name, unit_tag, dept_tag, roles FROM sup_members WHERE username = :u"),
        {"u": un},
    ).mappings().first()

    d_cols = _ensure_dept_extra_cols(conn)
    cname_sel = ", d.company_name" if "company_name" in d_cols else ", '' AS company_name"
    ud = conn.execute(
        text(
            f"SELECT d.name{cname_sel} FROM user_departments u"
            " JOIN departments d ON d.id = u.dept_id WHERE u.username = :u LIMIT 1"
        ),
        {"u": un},
    ).mappings().first()

    proles = {
        r.role
        for r in conn.execute(
            text("SELECT role FROM platform_roles WHERE username = :u"),
            {"u": un},
        ).all()
    }
    droles = conn.execute(
        text(
            f"SELECT dr.role, d.name{cname_sel} FROM dept_roles dr"
            " JOIN departments d ON d.id = dr.dept_id WHERE dr.username = :u ORDER BY dr.dept_id"
        ),
        {"u": un},
    ).mappings().all()
    head_dept_names: list[str] = []
    if "head_users" in d_cols:
        for dr_hu in conn.execute(
            text("SELECT name, head_users FROM departments WHERE head_users LIKE :pat ORDER BY id"),
            {"pat": f"%{un}%"},
        ).mappings().all():
            if un in _jload_list(dr_hu.get("head_users")):
                head_dept_names.append(str(dr_hu.get("name") or "").strip())

    roles_set: set[str] = set()
    if cur:
        for rk in _jload_list(cur["roles"]):
            if rk in ("executor", "leader"):
                roles_set.add(rk)
    if "inspector" in proles or "sup_admin" in proles:
        roles_set.add("inspector")
    drole_map = {"head": "dept_head", "admin": "dept_head", "leader": "leader"}
    first_role_dept = ""
    for dr in droles:
        mapped = drole_map.get(dr["role"])
        if mapped:
            roles_set.add(mapped)
        if not first_role_dept and dr["name"]:
            first_role_dept = str(dr["name"]).strip()
    if head_dept_names:
        roles_set.add("dept_head")
        if not first_role_dept:
            first_role_dept = head_dept_names[0]
    if ud and not (roles_set & {"inspector", "leader", "dept_head"}):
        roles_set.add("executor")

    dept_tag = (
        str(ud["name"]).strip()
        if ud and ud["name"]
        else ((cur["dept_tag"] if cur and cur["dept_tag"] else "") or first_role_dept)
    )
    disp = str(cur["display_name"] if cur else "").strip()
    if not disp:
        pdir = _platform_directory() or {}
        iu = next((u for u in (pdir.get("users") or []) if u.get("username") == un), None)
        disp = str((iu or {}).get("real_name") or "").strip()

    ordered_roles = sorted(roles_set, key=lambda c: ROLE_ORDER_INDEX.get(c, 99))
    now_iso = _now_iso()
    conn.execute(
        text(
            "INSERT INTO sup_members (username, display_name, unit_tag, dept_tag, roles, updated_by, updated_at)"
            " VALUES (:u, :dn, '', :dt, :rs, :by, :now)"
            " ON CONFLICT (username) DO UPDATE SET"
            " display_name = CASE WHEN :dn != '' THEN :dn ELSE sup_members.display_name END,"
            " unit_tag = '', dept_tag = :dt, roles = :rs, updated_by = :by, updated_at = :now"
        ),
        {
            "u": un,
            "dn": disp,
            "dt": dept_tag,
            "rs": json.dumps(ordered_roles, ensure_ascii=False),
            "by": actor,
            "now": now_iso,
        },
    )


def _upsert_member_in_tx(
    conn,
    *,
    username: str,
    display_name: str,
    dept_tag: str,
    roles: list[str],
    actor: str,
    actor_is_platform_admin: bool,
    now_iso: str,
    leader_dept_ids: list[int] | None = None,
    company_readonly_view: bool | None = None,
    sort_no: int | None = None,
    dashboard_views_provided: bool = False,
    dashboard_views: list[str] | None = None,
) -> tuple[bool, str]:
    """在单事务内原子写入 sup_members 并同步映射 departments / user_departments / dept_roles / platform_roles。
    支持同时维护多中心分管范围（leader_dept_ids）、看板排序号（sort_no）与按人可配置驾驶舱（dashboard_views）。
    返回 (created_dept, canonical_dept_tag)。
    """
    _ensure_sup_members_table(conn)
    dept_tag = _resolve_canonical_dept_name(conn, dept_tag)
    norm_roles: list[str] = []
    for raw_r in roles or []:
        mapped_r = ROLE_ALIAS_TO_CODE.get(str(raw_r or "").strip(), str(raw_r or "").strip())
        if mapped_r in ROLE_CODE_TO_ZH and mapped_r not in norm_roles:
            norm_roles.append(mapped_r)
    eff_roles = list(norm_roles)
    if dept_tag and not eff_roles:
        eff_roles = ["executor"]
    eff_roles = sorted(
        {r for r in eff_roles if r in ROLE_CODE_TO_ZH},
        key=lambda c: ROLE_ORDER_INDEX.get(c, 99),
    )

    cur_sm = conn.execute(
        text(
            "SELECT company_readonly_view, sort_no, dashboard_views FROM sup_members WHERE username = :u LIMIT 1"
        ),
        {"u": username},
    ).mappings().first()

    # 同步 company_readonly_view 与 dashboard_views，保证新旧契约零漂移（以显式 dashboard_views 为唯一真相源）
    if dashboard_views_provided:
        dv_val_sql = (
            json.dumps(dashboard_views, ensure_ascii=False)
            if dashboard_views is not None
            else None
        )
        if dashboard_views is not None:
            eff_crv = bool("company_cockpit" in dashboard_views and "inspector" not in eff_roles)
        else:
            eff_crv = bool(company_readonly_view) if company_readonly_view is not None else False
    else:
        dv_val_sql = cur_sm.get("dashboard_views") if cur_sm else None
        if company_readonly_view is None:
            eff_crv = _coerce_bool_col(cur_sm.get("company_readonly_view")) if cur_sm else False
        else:
            eff_crv = bool(company_readonly_view)

    eff_sort_no = (
        int(sort_no)
        if sort_no is not None
        else (int(cur_sm.get("sort_no")) if cur_sm and cur_sm.get("sort_no") is not None else 1000)
    )

    conn.execute(
        text(
            "INSERT INTO sup_members (username, display_name, unit_tag, dept_tag, roles,"
            " company_readonly_view, sort_no, dashboard_views, updated_by, updated_at)"
            " VALUES (:u, :dn, '', :dt, :rs, :crv, :sn, :dv, :by, :now)"
            " ON CONFLICT (username) DO UPDATE SET"
            " display_name = :dn, unit_tag = '', dept_tag = :dt,"
            " roles = :rs, company_readonly_view = :crv, sort_no = :sn,"
            " dashboard_views = :dv, updated_by = :by, updated_at = :now"
        ),
        {
            "u": username,
            "dn": display_name,
            "dt": dept_tag,
            "rs": json.dumps(eff_roles, ensure_ascii=False),
            "crv": eff_crv,
            "sn": eff_sort_no,
            "dv": dv_val_sql,
            "by": actor,
            "now": now_iso,
        },
    )

    created_dept = False
    did: int | None = None
    d_cols_up = _ensure_dept_extra_cols(conn)
    if dept_tag:
        did, created_dept = _ensure_dept_for_tag(conn, dept_tag)
        conn.execute(
            text(
                "INSERT INTO user_departments (username, dept_id)"
                " VALUES (:u, :d) ON CONFLICT (username) DO UPDATE SET dept_id = :d"
            ),
            {"u": username, "d": did},
        )
        if "dept_head" in eff_roles:
            # 多部门负责人支持：把该成员加入本部门 head_users（不覆盖已有其他负责人），同时从其他已脱离部门移除
            if "head_users" in d_cols_up:
                for other_d in conn.execute(
                    text("SELECT id, head_users FROM departments WHERE id != :d AND head_users LIKE :pat"),
                    {"d": did, "pat": f"%{username}%"},
                ).mappings().all():
                    other_heads = _jload_list(other_d.get("head_users"))
                    if username in other_heads:
                        _save_dept_heads_in_tx(
                            conn,
                            int(other_d["id"]),
                            [u for u in other_heads if u != username],
                        )
            conn.execute(
                text("DELETE FROM dept_roles WHERE username = :u AND role = 'head' AND dept_id != :d"),
                {"u": username, "d": did},
            )
            cur_heads = _get_dept_heads_in_tx(conn, did)
            if username not in cur_heads:
                cur_heads.append(username)
            _save_dept_heads_in_tx(conn, did, cur_heads)
        else:
            if "head_users" in d_cols_up:
                for other_d in conn.execute(
                    text("SELECT id, head_users FROM departments WHERE head_users LIKE :pat"),
                    {"pat": f"%{username}%"},
                ).mappings().all():
                    other_heads = _jload_list(other_d.get("head_users"))
                    if username in other_heads:
                        _save_dept_heads_in_tx(
                            conn,
                            int(other_d["id"]),
                            [u for u in other_heads if u != username],
                        )
            conn.execute(
                text("DELETE FROM dept_roles WHERE username = :u AND role IN ('head', 'admin')"),
                {"u": username},
            )
    else:
        conn.execute(
            text("DELETE FROM user_departments WHERE username = :u"),
            {"u": username},
        )
        if "dept_head" not in eff_roles:
            if "head_users" in d_cols_up:
                for other_d in conn.execute(
                    text("SELECT id, head_users FROM departments WHERE head_users LIKE :pat"),
                    {"pat": f"%{username}%"},
                ).mappings().all():
                    other_heads = _jload_list(other_d.get("head_users"))
                    if username in other_heads:
                        _save_dept_heads_in_tx(
                            conn,
                            int(other_d["id"]),
                            [u for u in other_heads if u != username],
                        )
            conn.execute(
                text("DELETE FROM dept_roles WHERE username = :u AND role IN ('head', 'admin')"),
                {"u": username},
            )

    # 同步分管部门中心（leader_dept_ids=None 时保留既有跨部门映射，若尚无则绑定所属 dept_tag）
    if "leader" not in eff_roles:
        conn.execute(
            text("DELETE FROM dept_roles WHERE username = :u AND role = 'leader'"),
            {"u": username},
        )
    elif leader_dept_ids is not None:
        conn.execute(
            text("DELETE FROM dept_roles WHERE username = :u AND role = 'leader'"),
            {"u": username},
        )
        valid_dept_ids = {
            int(r.id)
            for r in conn.execute(text("SELECT id FROM departments WHERE enabled = true")).all()
        }
        for raw_id in leader_dept_ids:
            try:
                ld_id = int(raw_id)
            except (TypeError, ValueError):
                continue
            if ld_id in valid_dept_ids:
                conn.execute(
                    text(
                        "INSERT INTO dept_roles (dept_id, role, username)"
                        " VALUES (:d, 'leader', :u) ON CONFLICT (dept_id, role)"
                        " DO UPDATE SET username = :u"
                    ),
                    {"d": ld_id, "u": username},
                )
    elif did is not None:
        has_any_leader_dept = conn.execute(
            text("SELECT 1 FROM dept_roles WHERE username = :u AND role = 'leader' LIMIT 1"),
            {"u": username},
        ).first()
        if not has_any_leader_dept:
            conn.execute(
                text(
                    "INSERT INTO dept_roles (dept_id, role, username)"
                    " VALUES (:d, 'leader', :u) ON CONFLICT (dept_id, role)"
                    " DO UPDATE SET username = :u"
                ),
                {"d": did, "u": username},
            )

    conn.execute(text("DELETE FROM platform_roles WHERE role IN ('principal', 'sup_admin', 'inspector') AND username = :u"), {"u": username})
    if "inspector" in eff_roles:
        conn.execute(
            text("INSERT INTO platform_roles (role, username) VALUES ('inspector', :u)"),
            {"u": username},
        )

    return created_dept, dept_tag


def _org_map():
    with engine.connect() as conn:
        d_cols = (
            set(_cached_table_columns(conn, "departments"))
            if _cached_has_table(conn, "departments")
            else set()
        )
        sel_parts = ["id", "name", "enabled"]
        for opt_col, default_sql in (
            ("company_id", "'' AS company_id"),
            ("company_name", "'' AS company_name"),
            ("isc_org_id", "'' AS isc_org_id"),
            ("isc_org_path", "'' AS isc_org_path"),
            ("parent_id", "NULL AS parent_id"),
            ("sort_no", "1000 AS sort_no"),
            ("head_users", "'[]' AS head_users"),
        ):
            sel_parts.append(opt_col if opt_col in d_cols else default_sql)
        order_sql = "COALESCE(sort_no, 1000), id" if "sort_no" in d_cols else "id"
        depts = (
            conn.execute(
                text(f"SELECT {', '.join(sel_parts)} FROM departments ORDER BY {order_sql}")
            )
            .mappings()
            .all()
        )
        members = conn.execute(
            text("SELECT username, dept_id FROM user_departments")
        ).all()
        droles = conn.execute(
            text("SELECT dept_id, role, username FROM dept_roles")
        ).all()
        proles = conn.execute(
            text("SELECT role, username FROM platform_roles")
        ).all()

    by_dept: dict[int, dict] = {}
    for d in depts:
        item = dict(d)
        raw_hu = _jload_list(item.pop("head_users", "[]"))
        item["dept_tag"] = item["name"]
        item["members"] = []
        item["roles"] = {"heads": [str(u).strip() for u in raw_hu if str(u).strip()]}
        by_dept[item["id"]] = item

    for m in members:
        if m.dept_id in by_dept and m.username not in by_dept[m.dept_id]["members"]:
            by_dept[m.dept_id]["members"].append(m.username)
    for r in droles:
        if r.dept_id in by_dept:
            by_dept[r.dept_id]["roles"][r.role] = r.username
            if r.role == "head" and r.username:
                h_list = by_dept[r.dept_id]["roles"].setdefault("heads", [])
                if r.username not in h_list:
                    h_list.insert(0, r.username)
    for item in by_dept.values():
        h_list = item["roles"].get("heads") or []
        if h_list and not item["roles"].get("head"):
            item["roles"]["head"] = h_list[0]

    inspectors = sorted({r.username for r in proles if r.role in ("inspector", "sup_admin")})
    sup_admins = list(inspectors)
    qc_policy = _get_qc_policy()
    mreport_policy = _get_mreport_policy()
    return {
        "departments": list(by_dept.values()),
        "inspectors": inspectors,
        "sup_admins": sup_admins,
        "qc_policy": qc_policy,
        "mreport_policy": mreport_policy,
        "unassigned_dept_label": UNASSIGNED_DEPT_LABEL,
        "product_name": PRODUCT_NAME,
    }


def org_overview(request: Request):
    """其他模块的组织与归口查询入口：业务归口部门/角色/督办专责。"""
    name, _ = _identify(request)
    if not name:
        return JSONResponse({"error": "请先登录平台"}, 401)
    if not _is_in_supervision_scope(name):
        return JSONResponse({"error": SCOPE_DENIED_MSG}, status_code=403)
    return _org_map()


def user_org(username: str, request: Request):
    """某用户所属的业务归口部门及公司级/部门级督办角色。"""
    name, _ = _identify(request)
    if not name:
        return JSONResponse({"error": "请先登录平台"}, 401)
    if not _is_in_supervision_scope(name):
        return JSONResponse({"error": SCOPE_DENIED_MSG}, status_code=403)
    with engine.connect() as conn:
        dept = (
            conn.execute(
                text(
                    "SELECT d.id, d.name FROM departments d"
                    " JOIN user_departments u ON u.dept_id = d.id"
                    " WHERE u.username = :u"
                ),
                {"u": username},
            )
            .mappings()
            .first()
        )
        roles = conn.execute(
            text("SELECT role, dept_id FROM dept_roles WHERE username = :u"),
            {"u": username},
        ).all()
        proles = conn.execute(
            text("SELECT role FROM platform_roles WHERE username = :u"),
            {"u": username},
        ).all()
        sm_map = _load_sup_members_map(conn=conn)
    sm = sm_map.get(username) or {}
    return {
        "username": username,
        "dept_tag": (dept["name"] if dept else "") or sm.get("dept_tag") or "",
        "dept_display": (dept["name"] if dept else "") or sm.get("dept_tag") or UNASSIGNED_DEPT_LABEL,
        "department": dict(dept) if dept else None,
        "dept_roles": [{"role": r.role, "dept_id": r.dept_id} for r in roles],
        "inspector": any(r.role == "inspector" for r in proles),
    }


def admin_create_dept(request: Request, body: dict):
    _, err = _require_admin(request)
    if err:
        return err
    name = (body.get("name") or body.get("dept_tag") or "").strip()
    if not name:
        return JSONResponse({"error": "请输入部门中心名称"}, 400)
    with engine.begin() as conn:
        dup = conn.execute(
            text("SELECT 1 FROM departments WHERE name = :n"),
            {"n": name},
        ).first()
        if dup:
            return JSONResponse({"error": f"部门中心「{name}」已存在"}, 409)
        canonical = _resolve_canonical_dept_name(conn, name)
        if canonical and canonical != name:
            return JSONResponse(
                {"error": f"「{name}」已对应现有部门「{canonical}」的别名，无需重复新建"},
                409,
            )
        did, _ = _ensure_dept_for_tag(conn, name)
    return JSONResponse(
        {
            "id": did,
            "name": name,
            "dept_tag": name,
            "enabled": True,
        },
        201,
    )


def _dept_name_taken(conn, name: str, exclude_id: int) -> bool:
    return (
        conn.execute(
            text("SELECT 1 FROM departments WHERE name = :n AND id != :i"),
            {"n": name, "i": exclude_id},
        ).first()
        is not None
    )


def admin_update_dept(dept_id: int, request: Request, body: dict):
    """改名 / 改所属单位标签 / 停用（软删除保留历史数据）。"""
    _, err = _require_admin(request)
    if err:
        return err
    with engine.begin() as conn:
        cur = conn.execute(
            text("SELECT id, name FROM departments WHERE id = :i"),
            {"i": dept_id},
        ).mappings().first()
        if not cur:
            return JSONResponse({"error": "no such department"}, 404)
        d_cols = _ensure_dept_extra_cols(conn)
        if ("unit_tag" in body or "company_name" in body) and "company_name" in d_cols:
            ut = str(body.get("unit_tag") if "unit_tag" in body else body.get("company_name") or "").strip()
            conn.execute(
                text("UPDATE departments SET company_name = :cn WHERE id = :i"),
                {"cn": ut, "i": dept_id},
            )
        if "name" in body:
            new_name = (body["name"] or "").strip()
            if not new_name:
                return JSONResponse({"error": "name required"}, 400)
            if _dept_name_taken(conn, new_name, dept_id):
                return JSONResponse({"error": "duplicate name"}, 409)
            old_name = cur["name"]
            conn.execute(
                text("UPDATE departments SET name = :n WHERE id = :i"),
                {"n": new_name, "i": dept_id},
            )
            if _cached_has_table(conn, "sup_members") and old_name != new_name:
                conn.execute(
                    text("UPDATE sup_members SET dept_tag = :nn WHERE dept_tag = :on"),
                    {"nn": new_name, "on": old_name},
                )
        if "enabled" in body:
            conn.execute(
                text("UPDATE departments SET enabled = :e WHERE id = :i"),
                {"e": bool(body["enabled"]), "i": dept_id},
            )
        if "sort_no" in body and "sort_no" in d_cols:
            try:
                sn_val = int(body["sort_no"])
            except (TypeError, ValueError):
                return JSONResponse({"error": "sort_no 必须为整数"}, 400)
            conn.execute(
                text("UPDATE departments SET sort_no = :sn WHERE id = :i"),
                {"sn": sn_val, "i": dept_id},
            )
    _invalidate_dir_cache()
    return {"ok": True}


def admin_delete_dept(dept_id: int, request: Request):
    """安全删除未被引用的业务归口部门中心（校验全部主表/支线/月报/流转/角色/成员引用，存在引用或外键冲突时返回 409 引导停用）。"""
    _, err = _require_admin(request)
    if err:
        return err
    from sqlalchemy.exc import IntegrityError

    with engine.begin() as conn:
        cur = conn.execute(
            text("SELECT id, name FROM departments WHERE id = :i"),
            {"i": dept_id},
        ).mappings().first()
        if not cur:
            return JSONResponse({"error": "部门中心不存在"}, status_code=404)
        dept_name = str(cur["name"] or "")
        insp = sa.inspect(conn)

        def _table_has_col(tbl: str, col: str) -> bool:
            if not _cached_has_table(conn, tbl):
                return False
            return col in {c["name"] for c in insp.get_columns(tbl)}

        reasons: list[str] = []
        task_refs = 0
        if _table_has_col("sup_tasks", "dept_id"):
            task_refs += int(
                conn.execute(
                    text("SELECT COUNT(1) FROM sup_tasks WHERE dept_id = :i"),
                    {"i": dept_id},
                ).scalar()
                or 0
            )
        if _table_has_col("sup_task_depts", "dept_id"):
            task_refs += int(
                conn.execute(
                    text("SELECT COUNT(1) FROM sup_task_depts WHERE dept_id = :i"),
                    {"i": dept_id},
                ).scalar()
                or 0
            )
        if task_refs > 0:
            reasons.append(f"{task_refs} 条督办任务记录")

        hist_refs = 0
        for tbl, col in (
            ("sup_reports", "dept_id"),
            ("sup_steps", "dept_id"),
            ("sup_changes", "dept_id"),
            ("sup_task_notices", "dept_id"),
            ("sup_mreport_inputs", "dept_id"),
        ):
            if _table_has_col(tbl, col):
                hist_refs += int(
                    conn.execute(text(f"SELECT COUNT(1) FROM {tbl} WHERE {col} = :i"), {"i": dept_id}).scalar()
                    or 0
                )
        if _table_has_col("sup_branch_events", "from_dept_id"):
            hist_refs += int(
                conn.execute(
                    text("SELECT COUNT(1) FROM sup_branch_events WHERE from_dept_id = :i OR to_dept_id = :i"),
                    {"i": dept_id},
                ).scalar()
                or 0
            )
        if hist_refs > 0:
            reasons.append(f"{hist_refs} 条历史流转记录")

        if _table_has_col("sup_mreports", "dept_id"):
            c = int(
                conn.execute(
                    text("SELECT COUNT(1) FROM sup_mreports WHERE dept_id = :i"),
                    {"i": dept_id},
                ).scalar()
                or 0
            )
            if c > 0:
                reasons.append(f"{c} 份月报记录")

        if _table_has_col("dept_roles", "dept_id"):
            c = int(
                conn.execute(
                    text("SELECT COUNT(1) FROM dept_roles WHERE dept_id = :i"),
                    {"i": dept_id},
                ).scalar()
                or 0
            )
            if c > 0:
                reasons.append(f"{c} 项部门负责人/分管领导绑定")

        if _table_has_col("departments", "parent_id"):
            c = int(
                conn.execute(
                    text("SELECT COUNT(1) FROM departments WHERE parent_id = :i AND id != :i"),
                    {"i": dept_id},
                ).scalar()
                or 0
            )
            if c > 0:
                reasons.append(f"{c} 个下级部门")

        mem_cnt = 0
        if _table_has_col("user_departments", "dept_id"):
            mem_cnt += int(
                conn.execute(
                    text("SELECT COUNT(1) FROM user_departments WHERE dept_id = :i"),
                    {"i": dept_id},
                ).scalar()
                or 0
            )
        if _table_has_col("sup_members", "dept_tag") and dept_name:
            mem_cnt = max(
                mem_cnt,
                int(
                    conn.execute(
                        text("SELECT COUNT(1) FROM sup_members WHERE dept_tag = :n"),
                        {"n": dept_name},
                    ).scalar()
                    or 0
                ),
            )
        if mem_cnt > 0:
            reasons.append(f"{mem_cnt} 名归口成员")

        if reasons:
            return JSONResponse(
                {
                    "error": f"部门「{dept_name}」仍关联{'、'.join(reasons)}，不可直接删除；请先解除关联或通过开关改为停用。"
                },
                status_code=409,
            )
        try:
            conn.execute(text("DELETE FROM departments WHERE id = :i"), {"i": dept_id})
        except IntegrityError:
            return JSONResponse(
                {"error": f"部门「{dept_name}」仍被历史记录引用，不可直接删除；请通过开关改为停用。"},
                status_code=409,
            )
    return {"ok": True, "deleted_id": dept_id}


def _mreport_richness_score(mr: dict) -> tuple[int, int, int, int]:
    """比较同月两份部门月报的内容丰富度（优先保留人工协同改过、已填正文或进展较多的那份）。"""
    collab_rev = int(mr.get("collab_rev") or 0)
    sec_chars = 0
    raw_secs = mr.get("sections")
    if isinstance(raw_secs, str) and raw_secs.strip():
        try:
            sec_obj = json.loads(raw_secs)
            if isinstance(sec_obj, dict):
                sec_chars = sum(len(str(v or "").strip()) for v in sec_obj.values())
        except Exception:
            sec_chars = len(raw_secs.strip())
    filled_rows = 0
    raw_tbls = mr.get("tables")
    if isinstance(raw_tbls, str) and raw_tbls.strip():
        try:
            tbls = json.loads(raw_tbls)
            if isinstance(tbls, list):
                for tb in tbls:
                    for row in (tb.get("rows") or []) if isinstance(tb, dict) else []:
                        if isinstance(row, dict) and str(row.get("col5") or row.get("工作进展") or "").strip():
                            filled_rows += 1
        except Exception:
            pass
    has_editor = 1 if str(mr.get("updated_by") or "").strip() else 0
    return (1 if collab_rev > 1 else 0, has_editor, filled_rows, sec_chars)


async def admin_merge_dept(dept_id: int, request: Request, body: dict):
    """委托 org_roster.admin_merge_dept 执行原子合并重复部门。"""
    from app.org_roster import admin_merge_dept as _impl

    return await _impl(dept_id, request, body)


def admin_set_user_dept(username: str, request: Request, body: dict):
    actor, err = _require_admin(request)
    if err:
        return err
    err = _check_selectable(username)
    if err:
        return err
    dept_id = body.get("dept_id")
    with engine.begin() as conn:
        if dept_id is None:
            conn.execute(
                text("DELETE FROM user_departments WHERE username = :u"),
                {"u": username},
            )
            if _cached_has_table(conn, "sup_members"):
                conn.execute(
                    text("UPDATE sup_members SET dept_tag = '' WHERE username = :u"),
                    {"u": username},
                )
            return {"ok": True, "department": None}
        dept = (
            conn.execute(
                text("SELECT name, enabled FROM departments WHERE id = :i"),
                {"i": int(dept_id)},
            )
            .mappings()
            .first()
        )
        if not dept:
            return JSONResponse({"error": "no such department"}, 404)
        if not dept["enabled"]:
            return JSONResponse(
                {"error": "department disabled"}, status_code=409
            )
        conn.execute(
            text(
                "INSERT INTO user_departments (username, dept_id)"
                " VALUES (:u, :d) ON CONFLICT (username)"
                " DO UPDATE SET dept_id = :d"
            ),
            {"u": username, "d": int(dept_id)},
        )
        _refresh_sup_member_from_tables(conn, username, actor=actor)
    return {"ok": True, "department": int(dept_id)}


def admin_set_dept_roles(dept_id: int, request: Request, body: dict):
    """登记业务归口部门角色：{heads: [...], head, admin, leader}（支持部门负责人多选或签），并同步 sup_members。"""
    actor, err = _require_admin(request)
    if err:
        return err
    with engine.connect() as conn:
        d_cols = (
            set(_cached_table_columns(conn, "departments"))
            if _cached_has_table(conn, "departments")
            else set()
        )
        hu_sel = ", head_users" if "head_users" in d_cols else ", '[]' AS head_users"
        dept = (
            conn.execute(
                text(f"SELECT enabled{hu_sel} FROM departments WHERE id = :i"),
                {"i": dept_id},
            )
            .mappings()
            .first()
        )
        prev_holders = {
            r.username
            for r in conn.execute(
                text("SELECT username FROM dept_roles WHERE dept_id = :i"),
                {"i": dept_id},
            ).all()
            if r.username
        }
        if dept:
            for u in _jload_list(dept.get("head_users")):
                if u:
                    prev_holders.add(str(u).strip())
    if not dept:
        return JSONResponse({"error": "no such department"}, 404)
    touched_users = set(prev_holders)

    heads_provided = "heads" in body
    cleaned_heads: list[str] = []
    if heads_provided:
        raw_heads = body.get("heads")
        if raw_heads is None:
            raw_heads = []
        if not isinstance(raw_heads, list):
            return JSONResponse({"error": "heads 必须为数组"}, status_code=400)
        for item in raw_heads:
            u = str(item or "").strip()
            if not u:
                continue
            if not dept["enabled"]:
                return JSONResponse({"error": "department disabled"}, status_code=409)
            err = _check_selectable(u)
            if err:
                return err
            if u not in cleaned_heads:
                cleaned_heads.append(u)
            touched_users.add(u)

    for role in DEPT_ROLES:
        if role == "head" and heads_provided:
            continue
        if role not in body or body[role] is None:
            continue
        if not dept["enabled"]:
            return JSONResponse(
                {"error": "department disabled"}, status_code=409
            )
        err = _check_selectable(body[role])
        if err:
            return err
        touched_users.add(body[role])
    with engine.begin() as conn:
        if heads_provided:
            _save_dept_heads_in_tx(conn, dept_id, cleaned_heads)
        elif "head" in body:
            if body["head"] is None:
                _save_dept_heads_in_tx(conn, dept_id, [])
            else:
                _save_dept_heads_in_tx(conn, dept_id, [str(body["head"]).strip()])
        for role in DEPT_ROLES:
            if role == "head" or role not in body:
                continue
            if body[role] is None:
                conn.execute(
                    text("DELETE FROM dept_roles WHERE dept_id = :d AND role = :r"),
                    {"d": dept_id, "r": role},
                )
                continue
            conn.execute(
                text(
                    "INSERT INTO dept_roles (dept_id, role, username)"
                    " VALUES (:d, :r, :u) ON CONFLICT (dept_id, role)"
                    " DO UPDATE SET username = :u"
                ),
                {"d": dept_id, "r": role, "u": body[role]},
            )
        for u in touched_users:
            _refresh_sup_member_from_tables(conn, u, actor=actor)
    _invalidate_dir_cache()
    return {"ok": True}


def admin_set_inspectors(request: Request, body: dict):
    actor, err = _require_admin(request)
    if err:
        return err
    usernames = body.get("usernames")
    if not isinstance(usernames, list):
        return JSONResponse({"error": "usernames must be a list"}, 400)
    usernames = sorted({str(u or "").strip() for u in usernames if str(u or "").strip()})
    for u in usernames:
        err = _check_selectable(u)
        if err:
            return err
    with engine.connect() as conn:
        prev = {
            r.username
            for r in conn.execute(
                text("SELECT username FROM platform_roles WHERE role IN ('inspector', 'sup_admin')")
            ).all()
        }
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM platform_roles WHERE role IN ('inspector', 'sup_admin')"))
        for u in usernames:
            conn.execute(
                text("INSERT INTO platform_roles (role, username) VALUES ('inspector', :u)"),
                {"u": u},
            )
        for u in prev | set(usernames):
            _refresh_sup_member_from_tables(conn, u, actor=actor)
    return {"ok": True, "inspectors": sorted(usernames), "sup_admins": sorted(usernames)}


def admin_set_sup_admins(request: Request, body: dict):
    """督办场景管理员已统一并入督办专责（inspector），兼容旧接口入口并同步更新督办专责名单。"""
    return admin_set_inspectors(request, body)


# ==================== 2.1 督办成员与归口配置表（按人直编 + 标准 Excel 模板下载与批量导入） ====================


def _build_merged_members_snapshot(*, admin_view: bool = False) -> dict:
    """融合底座实名授权名录与督办内部 sup_members / 部门归属 / 分管部门快照。"""
    directory = _users_directory() or {}
    pdir = _platform_directory() or {}
    p_users_raw = pdir.get("users") if isinstance(pdir.get("users"), list) else None
    p_users_by_u: dict[str, dict] = {}
    if p_users_raw is not None:
        for u in p_users_raw:
            un = str((u or {}).get("username") or "").strip()
            if un and _is_user_app_authorized(u):
                p_users_by_u[un] = u

    org = _org_map()
    dept_by_id = {d["id"]: d for d in org["departments"]}

    with engine.connect() as conn:
        _ensure_sup_members_table(conn)
        sm_map = _load_sup_members_map(conn=conn)
        ud_map = {
            r.username: int(r.dept_id)
            for r in conn.execute(text("SELECT username, dept_id FROM user_departments")).all()
            if r.username and r.dept_id
        }
        drole_rows = conn.execute(
            text("SELECT dept_id, role, username FROM dept_roles")
        ).all()
        prole_rows = conn.execute(
            text("SELECT role, username FROM platform_roles")
        ).all()

    derived_roles: dict[str, set[str]] = {}
    derived_dept_tag: dict[str, str] = {}
    leader_depts_by_u: dict[str, list[int]] = {}
    drole_code_map = {"head": "dept_head", "admin": "dept_head", "leader": "leader"}
    for dr in drole_rows:
        un = str(dr.username or "").strip()
        mc = drole_code_map.get(dr.role)
        if not un or not mc:
            continue
        derived_roles.setdefault(un, set()).add(mc)
        d_obj = dept_by_id.get(int(dr.dept_id))
        if dr.role == "leader" and d_obj and d_obj.get("enabled", True):
            leader_depts_by_u.setdefault(un, [])
            if int(dr.dept_id) not in leader_depts_by_u[un]:
                leader_depts_by_u[un].append(int(dr.dept_id))
        if d_obj and un not in derived_dept_tag:
            derived_dept_tag[un] = d_obj["name"]
    for pr in prole_rows:
        un = str(pr.username or "").strip()
        if un and pr.role in ("sup_admin", "inspector"):
            derived_roles.setdefault(un, set()).add("inspector")
    for un, did in ud_map.items():
        d_obj = dept_by_id.get(did)
        if d_obj:
            derived_dept_tag[un] = d_obj["name"]

    if p_users_raw:
        all_usernames = sorted(p_users_by_u.keys())
    else:
        all_usernames = sorted(
            {un for un, ok in directory.items() if ok}
            | set(sm_map.keys())
            | set(derived_roles.keys())
            | set(ud_map.keys())
        )

    members_out: list[dict] = []
    dept_tags_set: set[str] = {d["name"] for d in org["departments"] if d.get("enabled", True) and d.get("name")}

    for un in all_usernames:
        iu = p_users_by_u.get(un) or {}
        sm = sm_map.get(un) or {}
        auth_ok = bool(directory.get(un, True))
        if not admin_view and not auth_ok:
            continue

        disp = (
            sm.get("display_name")
            or str(iu.get("real_name") or "").strip()
            or un
        )
        ref_dept = str(iu.get("dept_name") or iu.get("dept_path") or "").split("/")[-1].strip()
        dept_tag = sm.get("dept_tag") or derived_dept_tag.get(un) or ""
        sm_norm_roles = {
            ROLE_ALIAS_TO_CODE.get(str(r or "").strip(), str(r or "").strip())
            for r in (sm.get("roles") or [])
        }
        combined_roles = (sm_norm_roles | derived_roles.get(un, set())) & set(ROLE_CODE_TO_ZH.keys())
        if (
            un in ud_map
            and un in derived_dept_tag
            and not (combined_roles & {"inspector", "leader", "dept_head"})
        ):
            combined_roles.add("executor")
        role_codes = sorted(
            combined_roles,
            key=lambda c: ROLE_ORDER_INDEX.get(c, 99),
        )
        configured = bool(un in sm_map or dept_tag or role_codes)
        ldr_ids = sorted(leader_depts_by_u.get(un, []))
        ldr_names = [dept_by_id[i]["name"] for i in ldr_ids if i in dept_by_id]

        if dept_tag:
            dept_tags_set.add(dept_tag)

        eff_views, custom_views, def_views = resolve_user_dashboard_views(
            custom_views=sm.get("dashboard_views"),
            is_inspector="inspector" in role_codes,
            is_leader="leader" in role_codes or bool(ldr_ids),
            is_dept_manager="dept_head" in role_codes,
            is_executor="executor" in role_codes,
            company_readonly_view=bool(sm.get("company_readonly_view", False)),
        )
        rec = {
            "username": un,
            "authorized": auth_ok,
            "display_name": disp,
            "real_name": disp,
            "dept_tag": dept_tag,
            "dept_display": dept_tag if dept_tag else UNASSIGNED_DEPT_LABEL,
            "roles": role_codes,
            "roles_zh": format_member_roles_zh(role_codes),
            "leader_dept_ids": ldr_ids,
            "leader_dept_names": ldr_names,
            "company_readonly_view": bool(
                sm.get("company_readonly_view", False)
                or (isinstance(custom_views, list) and "company_cockpit" in custom_views)
            ),
            "sort_no": int(sm.get("sort_no") if sm.get("sort_no") is not None else 1000),
            "dashboard_views": eff_views,
            "dashboard_views_custom": custom_views,
            "default_dashboard_views": def_views,
            "configured": configured,
            "dept_path": dept_tag or ref_dept,
            "dept_paths": [dept_tag] if dept_tag else ([ref_dept] if ref_dept else []),
            "position_name": str(iu.get("position_name") or iu.get("duty") or "").strip(),
            "in_scope": True,
        }
        if admin_view:
            rec["employ_no"] = str(iu.get("employ_no") or "").strip()
            rec["ref_dept_hint"] = ref_dept
            rec["updated_at"] = sm.get("updated_at") or ""
        members_out.append(rec)

    members_out.sort(key=lambda m: (int(m.get("sort_no") if m.get("sort_no") is not None else 1000), m["username"]))

    return {
        "members": members_out,
        "dept_tags": sorted(dept_tags_set),
        "role_options": [{"value": code, "label": zh} for code, zh in MEMBER_ROLE_DEFS],
        "dashboard_view_options": [
            {"value": k, "label": DASHBOARD_VIEW_LABELS[k]} for k in VALID_DASHBOARD_VIEWS
        ],
        "unassigned_dept_label": UNASSIGNED_DEPT_LABEL,
        "product_name": PRODUCT_NAME,
    }


def _enriched_directory(*, admin_view: bool = False) -> dict:
    """兼容前端名录查询（/api/directory & /api/admin/directory）：零依赖底座 orgs 组织树，直接返回内部归口增强人员清单。"""
    snap = _build_merged_members_snapshot(admin_view=admin_view)
    return {
        "companies": [],
        "orgs": [],
        "scope": {
            "scope_org_id": "",
            "scope_org_name": "",
            "scope_org_path": "",
        },
        "users": snap["members"],
        "dept_tags": snap["dept_tags"],
        "product_name": PRODUCT_NAME,
    }


def user_directory(request: Request):
    """业务只读人员名录：供立项、指派、转交、选领导组件消费（即使底座 orgs=[] 亦 100% 正常选人）。"""
    name, _ = _identify(request)
    if not name:
        return JSONResponse({"error": "请先登录平台"}, 401)
    if not _is_in_supervision_scope(name):
        return JSONResponse({"error": SCOPE_DENIED_MSG}, status_code=403)
    is_adm = _is_admin(name) or _is_inspector(name)
    return _enriched_directory(admin_view=is_adm)


def admin_directory(request: Request):
    """管理页人员名录。"""
    _, err = _require_admin(request)
    if err:
        return err
    directory = _users_directory()
    if directory is None:
        return JSONResponse({"error": "无法核验账号启用状态"}, status_code=503)
    return _enriched_directory(admin_view=True)


def admin_list_members(request: Request):
    """查询「督办成员与归口配置表」全量人员（含底座已同步实名账号与督办已配归口/角色状态）。"""
    _, err = _require_admin(request)
    if err:
        return err
    return _build_merged_members_snapshot(admin_view=True)


async def admin_upsert_member(username: str, request: Request):
    """按人员直接编辑角色、部门中心归口与多中心分管范围（username / display_name / dept_tag / roles / leader_dept_ids）。"""
    actor, err = _require_admin(request)
    if err:
        return err
    target_u = str(username or "").strip()
    if not target_u:
        return JSONResponse({"error": "账号不能为空"}, status_code=400)
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        return JSONResponse({"error": "请求体须为 JSON 对象"}, status_code=400)

    sel_err = _check_selectable(target_u)
    if sel_err is not None and sel_err.status_code == 409:
        return sel_err

    try:
        roles = parse_member_roles(body.get("roles", []))
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    leader_dept_ids: list[int] | None = None
    if "leader_dept_ids" in body:
        raw_ld = body.get("leader_dept_ids")
        if raw_ld is None:
            leader_dept_ids = []
        elif not isinstance(raw_ld, list):
            return JSONResponse({"error": "leader_dept_ids 须为部门 ID 数组"}, status_code=400)
        else:
            leader_dept_ids = []
            for x in raw_ld:
                try:
                    did = int(x)
                    if did not in leader_dept_ids:
                        leader_dept_ids.append(did)
                except (TypeError, ValueError):
                    return JSONResponse({"error": "leader_dept_ids 包含无效部门 ID"}, status_code=400)

    crv_arg: bool | None = None
    if "company_readonly_view" in body:
        raw_crv = body.get("company_readonly_view")
        if isinstance(raw_crv, bool):
            crv_arg = raw_crv
        elif raw_crv in (0, 1, "0", "1", "true", "false", "True", "False"):
            crv_arg = _coerce_bool_col(raw_crv)
        elif raw_crv is None:
            crv_arg = False
        else:
            return JSONResponse({"error": "company_readonly_view 须为布尔值"}, status_code=400)

    sort_no_arg: int | None = None
    if "sort_no" in body and body.get("sort_no") is not None and str(body.get("sort_no")).strip() != "":
        try:
            sort_no_arg = int(body.get("sort_no"))
        except (TypeError, ValueError):
            return JSONResponse({"error": "sort_no 须为整数"}, status_code=400)

    dv_provided = "dashboard_views" in body
    dv_arg: list[str] | None = None
    if dv_provided:
        try:
            dv_arg = parse_dashboard_views(body.get("dashboard_views"))
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    pdir = _platform_directory() or {}
    iu = next((u for u in (pdir.get("users") or []) if u.get("username") == target_u), None) or {}
    display_name = str(body.get("display_name") or iu.get("real_name") or target_u).strip()
    dept_tag = str(body.get("dept_tag") or "").strip()
    if dept_tag == UNASSIGNED_DEPT_LABEL:
        dept_tag = ""

    is_plat_adm = _is_admin(actor)
    now_iso = _now_iso()
    try:
        with engine.begin() as conn:
            created_dept, canonical_dept_tag = _upsert_member_in_tx(
                conn,
                username=target_u,
                display_name=display_name,
                dept_tag=dept_tag,
                roles=roles,
                actor=actor,
                actor_is_platform_admin=is_plat_adm,
                now_iso=now_iso,
                leader_dept_ids=leader_dept_ids,
                company_readonly_view=crv_arg,
                sort_no=sort_no_arg,
                dashboard_views_provided=dv_provided,
                dashboard_views=dv_arg,
            )
            ldr_rows = conn.execute(
                text(
                    "SELECT d.id, d.name FROM dept_roles dr"
                    " JOIN departments d ON d.id = dr.dept_id"
                    " WHERE dr.username = :u AND dr.role = 'leader' AND d.enabled = true"
                    " ORDER BY COALESCE(d.sort_no, 1000), d.id"
                ),
                {"u": target_u},
            ).all()
            sm_row = conn.execute(
                text(
                    "SELECT company_readonly_view, sort_no, dashboard_views"
                    " FROM sup_members WHERE username = :u"
                ),
                {"u": target_u},
            ).mappings().first()
            eff_crv = _coerce_bool_col(sm_row["company_readonly_view"]) if sm_row else False
            eff_sn = int(sm_row["sort_no"]) if sm_row and sm_row.get("sort_no") is not None else 1000
            raw_dv = parse_dashboard_views(sm_row.get("dashboard_views")) if sm_row else None
    except PermissionError as exc:
        return JSONResponse({"error": str(exc)}, status_code=403)

    eff_views, custom_views, def_views = resolve_user_dashboard_views(
        custom_views=raw_dv,
        is_inspector="inspector" in roles,
        is_leader="leader" in roles or bool(ldr_rows),
        is_dept_manager="dept_head" in roles,
        is_executor="executor" in roles,
        company_readonly_view=eff_crv,
    )
    _invalidate_dir_cache()
    return {
        "ok": True,
        "created_dept": created_dept,
        "member": {
            "username": target_u,
            "display_name": display_name,
            "dept_tag": canonical_dept_tag,
            "dept_display": canonical_dept_tag or UNASSIGNED_DEPT_LABEL,
            "roles": roles,
            "roles_zh": format_member_roles_zh(roles),
            "leader_dept_ids": [int(r.id) for r in ldr_rows],
            "leader_dept_names": [str(r.name) for r in ldr_rows],
            "company_readonly_view": bool(eff_crv or (isinstance(custom_views, list) and "company_cockpit" in custom_views)),
            "sort_no": eff_sn,
            "dashboard_views": eff_views,
            "dashboard_views_custom": custom_views,
            "default_dashboard_views": def_views,
        },
    }


def admin_members_template(request: Request):
    """下载标准 Excel 模板：「账号 | 姓名 | 部门中心 | 督办角色」。"""
    _, err = _require_admin(request)
    if err:
        return err

    snap = _build_merged_members_snapshot(admin_view=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "督办成员与归口配置"

    head_fill = PatternFill(start_color="EEF6F4", end_color="EEF6F4", fill_type="solid")
    head_font = Font(bold=True, color="006B5B", size=11)
    headers = ["账号", "姓名", "部门中心", "督办角色"]
    widths = [20, 16, 28, 36]
    ws.row_dimensions[1].height = 26
    for col_idx, (h, w) in enumerate(zip(headers, widths), start=1):
        cell = ws.cell(row=1, column=col_idx, value=h)
        cell.font = head_font
        cell.fill = head_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[chr(64 + col_idx)].width = w

    body_align = Alignment(horizontal="left", vertical="center", wrap_text=True)
    rows_data = snap["members"]
    if rows_data:
        for row_idx, m in enumerate(rows_data, start=2):
            vals = (
                m["username"],
                m["display_name"],
                m["dept_tag"],
                "、".join(m["roles_zh"]),
            )
            for c_idx, val in enumerate(vals, start=1):
                c = ws.cell(row=row_idx, column=c_idx, value=val)
                c.alignment = body_align
    else:
        examples = [
            ("zhangsan", "张三", "综合管理部", "督办管理员、督办专责"),
            ("lisi", "李四", "技术发展部", "分管领导"),
            ("wangwu", "王五", "技术发展部", "部门负责人"),
            ("zhaoliu", "赵六", "技术发展部", "承办人"),
        ]
        for row_idx, ex in enumerate(examples, start=2):
            for c_idx, val in enumerate(ex, start=1):
                c = ws.cell(row=row_idx, column=c_idx, value=val)
                c.alignment = body_align

    ws_guide = wb.create_sheet("填写说明")
    ws_guide.column_dimensions["A"].width = 24
    ws_guide.column_dimensions["B"].width = 72
    ws_guide.row_dimensions[1].height = 26
    guide_rows = [
        ("字段名", "填写规范说明"),
        ("账号（必填）", "对应平台统一身份认证登录名（username），仅同步底座 /ops 已授权本场景的账号。"),
        ("姓名", "人员展示姓名；留空时自动取平台实名名录中的真实姓名。"),
        ("部门中心", "所属部门中心名称（如：技术发展部、通信建设运维中心）；导入时自动匹配或创建并启用该部门中心，留空则归入「待分配归口」。"),
        ("督办角色", "支持多角色顿号/逗号分隔：督办管理员、督办专责、分管领导、部门负责人、部门管理员、承办人。"),
    ]
    for r_i, (k, v) in enumerate(guide_rows, start=1):
        c1 = ws_guide.cell(row=r_i, column=1, value=k)
        c2 = ws_guide.cell(row=r_i, column=2, value=v)
        if r_i == 1:
            c1.font = head_font
            c2.font = head_font
            c1.fill = head_fill
            c2.fill = head_fill
            c1.alignment = Alignment(horizontal="center", vertical="center")
            c2.alignment = Alignment(horizontal="center", vertical="center")
        else:
            c1.alignment = Alignment(horizontal="left", vertical="center")
            c2.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

    buf = io.BytesIO()
    wb.save(buf)
    filename_cn = urllib.parse.quote("督办成员与部门中心导入模板.xlsx")
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename=\"sup_members_template.xlsx\"; filename*=UTF-8''{filename_cn}"
        },
    )


def _parse_members_excel_bytes(raw_bytes: bytes) -> list[dict]:
    """解析成员批量导入 Excel（兼容顶部合并说明行及常见表头同义词）。"""
    wb = load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
    try:
        ws = wb.worksheets[0]
        all_rows = iter_sheet_rows_bounded(ws)
    finally:
        wb.close()
    if not all_rows:
        raise ValueError("上传的 Excel 文件为空")

    header_row_idx = -1
    col_map: dict[str, int] = {}
    aliases = {
        "username": ("账号", "登录名", "用户名", "工号账号", "username", "login_name"),
        "display_name": ("姓名", "真实姓名", "人员姓名", "display_name", "real_name"),
        "dept_tag": ("部门中心", "业务归口部门", "归口部门", "督办归口部门", "承办部门", "部门", "专班", "dept_tag"),
        "roles": ("督办角色", "角色", "岗位角色", "权限角色", "roles"),
    }

    for r_idx, row in enumerate(all_rows[:10]):
        cells = [re.sub(r"[（(].*?[)）]|\*", "", str(c or "")).strip() for c in row]
        cand_map: dict[str, int] = {}
        for field_key, kw_tuple in aliases.items():
            for c_i, cell_txt in enumerate(cells):
                if cell_txt and (cell_txt in kw_tuple or any(k == cell_txt.lower() for k in kw_tuple)):
                    cand_map[field_key] = c_i
                    break
        if "username" in cand_map and ("dept_tag" in cand_map or "roles" in cand_map):
            header_row_idx = r_idx
            col_map = cand_map
            break

    if header_row_idx < 0:
        raise ValueError(
            "未识别到标准表头，请使用标准模板（包含列：账号 | 姓名 | 部门中心 | 督办角色）"
        )

    parsed_rows: list[dict] = []
    for offset, row in enumerate(all_rows[header_row_idx + 1 :], start=header_row_idx + 2):
        def _cell(key: str, _r=row) -> str:
            idx = col_map.get(key, -1)
            if idx < 0 or idx >= len(_r) or _r[idx] is None:
                return ""
            return str(_r[idx]).strip()

        un = _cell("username")
        dn = _cell("display_name")
        dt = _cell("dept_tag")
        rs_raw = _cell("roles")
        if not any((un, dn, dt, rs_raw)):
            continue
        if not un:
            raise ValueError(f"第 {offset} 行缺少必填「账号」")
        try:
            roles = parse_member_roles(rs_raw)
        except ValueError as exc:
            raise ValueError(f"第 {offset} 行（账号 {un}）：{exc}") from exc
        if dt == UNASSIGNED_DEPT_LABEL:
            dt = ""
        parsed_rows.append(
            {
                "row_no": offset,
                "username": un,
                "display_name": dn,
                "dept_tag": dt,
                "roles": roles,
            }
        )
    if not parsed_rows:
        raise ValueError("Excel 模板中未读取到任何有效成员数据行")
    return parsed_rows


async def admin_members_import(request: Request):
    """批量导入「账号 | 姓名 | 部门中心 | 督办角色」Excel（或 JSON rows）。"""
    actor, err = _require_admin(request)
    if err:
        return err
    cl_err = check_content_length_limit(request, label="成员配置 Excel")
    if cl_err is not None:
        return cl_err

    ctype = (request.headers.get("content-type") or "").lower()
    rows_to_import: list[dict] = []
    if "multipart/form-data" in ctype:
        form = await request.form()
        f = form.get("file")
        if f is None or not getattr(f, "filename", ""):
            return JSONResponse({"error": "请上传 .xlsx 成员配置表"}, status_code=400)
        fname = str(f.filename or "").lower()
        if not fname.endswith((".xlsx", ".xlsm")):
            return JSONResponse({"error": "仅支持上传标准 .xlsx 格式文件"}, status_code=400)
        raw_bytes, size_err = await read_upload_bounded(f, label="成员配置 Excel")
        if size_err is not None:
            return size_err
        try:
            rows_to_import = await asyncio.to_thread(_parse_members_excel_bytes, raw_bytes)
        except Exception as exc:
            return JSONResponse({"error": f"成员 Excel 解析失败：{exc}"}, status_code=400)
    else:
        try:
            body = await request.json()
        except Exception:
            body = {}
        raw_rows = body.get("rows") if isinstance(body, dict) else None
        if not isinstance(raw_rows, list) or not raw_rows:
            return JSONResponse({"error": "请上传 Excel 文件或提供非空 rows 数组"}, status_code=400)
        for idx, item in enumerate(raw_rows, start=1):
            if not isinstance(item, dict):
                return JSONResponse({"error": f"第 {idx} 项格式非法"}, status_code=400)
            un = str(item.get("username") or "").strip()
            if not un:
                return JSONResponse({"error": f"第 {idx} 项缺少账号 username"}, status_code=400)
            try:
                roles = parse_member_roles(item.get("roles", []))
            except ValueError as exc:
                return JSONResponse({"error": f"第 {idx} 项（{un}）：{exc}"}, status_code=400)
            dt = str(item.get("dept_tag") or "").strip()
            if dt == UNASSIGNED_DEPT_LABEL:
                dt = ""
            rows_to_import.append(
                {
                    "row_no": idx,
                    "username": un,
                    "display_name": str(item.get("display_name") or "").strip(),
                    "dept_tag": dt,
                    "roles": roles,
                }
            )

    pdir = _platform_directory() or {}
    p_real_names = {
        str(u.get("username")).strip(): str(u.get("real_name") or "").strip()
        for u in (pdir.get("users") or [])
        if u.get("username")
    }
    directory = _users_directory() or {}
    for item in rows_to_import:
        un = item["username"]
        if un in directory and not directory[un]:
            return JSONResponse(
                {"error": f"第 {item['row_no']} 行账号「{un}」在平台已停用或未获授督办应用权限，请先在底座处理或移除该行"},
                status_code=409,
            )

    is_plat_adm = _is_admin(actor)
    now_iso = _now_iso()
    created_depts: list[str] = []
    try:
        with engine.begin() as conn:
            for item in rows_to_import:
                un = item["username"]
                dn = item["display_name"] or p_real_names.get(un) or un
                created, canon_dt = _upsert_member_in_tx(
                    conn,
                    username=un,
                    display_name=dn,
                    dept_tag=item["dept_tag"],
                    roles=item["roles"],
                    actor=actor,
                    actor_is_platform_admin=is_plat_adm,
                    now_iso=now_iso,
                )
                if created and canon_dt and canon_dt not in created_depts:
                    created_depts.append(canon_dt)
    except PermissionError as exc:
        return JSONResponse({"error": str(exc)}, status_code=403)

    _invalidate_dir_cache()
    return {
        "ok": True,
        "imported": len(rows_to_import),
        "created_depts": created_depts,
    }


def _require_user(request: Request):
    """业务端点入口：browser 或 instance 任一已识别身份且通过督办准入校验。"""
    name, _ = _identify(request)
    if not name:
        return None, JSONResponse(
            {
                "error": "请先登录平台",
                "login_url": f"{SERVICE_PATH}/oauth_login",
            },
            401,
        )
    if not _is_in_supervision_scope(name):
        return None, JSONResponse({"error": SCOPE_DENIED_MSG, "code": "SUPERVISION_SCOPE_DENIED"}, status_code=403)
    return name, None


def _require_browser(request: Request):
    """写操作只认“人在页面”：实例通道与跨站来源一律 403。"""
    name, source = _identify(request)
    if not name:
        return None, JSONResponse({"error": "请先登录平台", "code": "LOGIN_REQUIRED"}, 401)
    if source != "browser":
        return None, JSONResponse(
            {"error": "该业务操作须在浏览器页面人工发起", "code": "BROWSER_SESSION_REQUIRED"}, 403
        )
    origin_err = _verify_same_origin(request)
    if origin_err is not None:
        return None, origin_err
    if not _is_in_supervision_scope(name):
        return None, JSONResponse({"error": SCOPE_DENIED_MSG, "code": "SUPERVISION_SCOPE_DENIED"}, status_code=403)
    return name, None


def _inspectors() -> set[str]:
    """督办专责集合（已统一合并督办场景管理员 sup_admin，不含底座 platform_admin）。"""
    out: set[str] = set()
    try:
        with engine.connect() as conn:
            if _cached_has_table(conn, "platform_roles"):
                rows = conn.execute(
                    text("SELECT username FROM platform_roles WHERE role IN ('inspector', 'sup_admin')")
                ).all()
                out.update(r.username for r in rows if r.username)
            if _cached_has_table(conn, "sup_members"):
                for mr in conn.execute(text("SELECT username, roles FROM sup_members")).all():
                    mr_roles = set(_jload_list(mr.roles))
                    if mr_roles & {"inspector", "sup_admin"}:
                        out.add(mr.username)
    except Exception as exc:
        _fail_loud_auth_db("读取督办专责名单", exc)
    return out


def _is_inspector(username: str) -> bool:
    return username in _inspectors()


def _has_explicit_executor_role(username: str) -> tuple[bool, bool]:
    """返回 (explicit_executor_role, has_assigned_resp_branch)：
    用于 4 大角色无冲突叠加判定（如 领导+执行人、平台管理员+执行人 均可正常看到个人待办、月报与工作日历）。
    """
    un = str(username or "").strip()
    if not un:
        return False, False
    explicit_role = False
    has_branch = False
    try:
        with engine.connect() as conn:
            if _cached_has_table(conn, "sup_members"):
                mr = conn.execute(
                    text("SELECT roles FROM sup_members WHERE username = :u LIMIT 1"),
                    {"u": un},
                ).first()
                if mr and "executor" in _jload_list(mr.roles):
                    explicit_role = True
            if _cached_has_table(conn, "sup_task_depts") and _cached_has_table(conn, "sup_tasks"):
                t_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_tasks")}
                sd_clause = " AND COALESCE(t.soft_deleted, FALSE) = FALSE" if "soft_deleted" in t_cols else ""
                hit = conn.execute(
                    text(
                        "SELECT 1 FROM sup_task_depts d JOIN sup_tasks t ON t.id = d.task_id"
                        f" WHERE d.executor = :u AND COALESCE(d.kind, 'resp') = 'resp'{sd_clause}"
                        " LIMIT 1"
                    ),
                    {"u": un},
                ).first()
                has_branch = bool(hit)
    except Exception:
        pass
    return explicit_role, has_branch


def _my_dept_roles(username: str, *, conn=None) -> set[int]:
    """我是哪些归口部门的部门管理员/部门负责人（兼容多负责人 head_users 与 dept_roles；支持复用外部事务连接）。"""
    out = set(_my_head_depts(username, conn=conn))

    def _run(c) -> None:
        rows = c.execute(
            text(
                "SELECT dept_id FROM dept_roles WHERE username = :u"
                " AND role IN ('admin','head')"
            ),
            {"u": username},
        ).all()
        out.update(int(r.dept_id) for r in rows if r.dept_id is not None)

    if conn is not None:
        _run(conn)
    else:
        with engine.connect() as c:
            _run(c)
    return out


def _user_member_depts(username: str) -> set[int]:
    """用户所属的全部业务归口部门 id（纯内部 dept_roles + head_users + user_departments + sup_members.dept_tag 映射，零依赖底座 orgs）。"""
    out = set(_my_dept_roles(username))
    with engine.connect() as conn:
        for r in conn.execute(
            text("SELECT dept_id FROM user_departments WHERE username = :u"),
            {"u": username},
        ).all():
            if r.dept_id:
                out.add(r.dept_id)
        if _cached_has_table(conn, "sup_members"):
            mr = conn.execute(
                text("SELECT dept_tag FROM sup_members WHERE username = :u"),
                {"u": username},
            ).first()
            if mr and mr.dept_tag:
                d_row = conn.execute(
                    text("SELECT id FROM departments WHERE enabled = true AND name = :n LIMIT 1"),
                    {"n": str(mr.dept_tag).strip()},
                ).first()
                if d_row:
                    out.add(int(d_row.id))
    return out


def _my_head_depts(username: str, *, conn=None) -> set[int]:
    """我是哪些归口部门的部门负责人（同时支持 dept_roles(head) 与 departments.head_users 多选；只读查询零 DDL）。"""
    un = str(username or "").strip()
    if not un:
        return set()
    out: set[int] = set()

    def _run(c) -> None:
        rows = c.execute(
            text(
                "SELECT dept_id FROM dept_roles WHERE username = :u"
                " AND role = 'head'"
            ),
            {"u": un},
        ).all()
        out.update(int(r.dept_id) for r in rows if r.dept_id is not None)
        d_cols = (
            set(_cached_table_columns(c, "departments"))
            if _cached_has_table(c, "departments")
            else set()
        )
        if "head_users" in d_cols:
            for dr in c.execute(
                text("SELECT id, head_users FROM departments WHERE enabled = true AND head_users LIKE :pat"),
                {"pat": f"%{un}%"},
            ).mappings().all():
                if un in _jload_list(dr.get("head_users")):
                    out.add(int(dr["id"]))

    if conn is not None:
        _run(conn)
    else:
        with engine.connect() as c:
            _run(c)
    return out


def _my_admin_depts(username: str) -> set[int]:
    """我是哪些归口部门的部门管理员。"""
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT dept_id FROM dept_roles WHERE username = :u"
                " AND role = 'admin'"
            ),
            {"u": username},
        ).all()
    return {r.dept_id for r in rows}


def _my_leader_depts(username: str) -> set[int]:
    """我是哪些归口部门的分管领导。"""
    with engine.connect() as conn:
        if not _cached_has_table(conn, "dept_roles"):
            return set()
        rows = conn.execute(
            text(
                "SELECT dept_id FROM dept_roles WHERE username = :u"
                " AND role = 'leader'"
            ),
            {"u": username},
        ).all()
    return {r.dept_id for r in rows}


def _my_supervisor_depts(username: str) -> set[int]:
    """我被指派为任务监管主任（supervisor_head）的部门集合。"""
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT DISTINCT dept_id FROM sup_task_depts"
                " WHERE supervisor_head = :u"
            ),
            {"u": username},
        ).all()
    return {r.dept_id for r in rows}


def _has_leader_role(username: str) -> bool:
    """判定用户是否具备领导角色（sup_members 含 leader 或任意 dept_roles(role='leader')）。"""
    if not username:
        return False
    try:
        if _my_leader_depts(username):
            return True
        with engine.connect() as conn:
            if _cached_has_table(conn, "sup_members"):
                mr = conn.execute(
                    text("SELECT roles FROM sup_members WHERE username = :u"),
                    {"u": username},
                ).first()
                if mr and "leader" in _jload_list(mr.roles):
                    return True
    except Exception as exc:
        _fail_loud_auth_db("读取领导角色配置", exc)
    return False


VALID_QC_ROLES = (
    "inspector",
    "sup_admin",
    "dept_head",
    "dept_admin",
    "lead_leader",
    "issue_leader",
    "executor",
)
DEFAULT_QC_ROLES = ["inspector", "sup_admin", "dept_head"]


def _get_qc_policy(*, conn=None) -> dict:
    """读取空话套话质量检测（sup_report_checks）可见范围配置。"""
    kv: dict[str, str] = {}

    def _load_on(c) -> None:
        if not _cached_has_table(c, "sup_settings"):
            return
        rows = c.execute(
            text(
                "SELECT key, value FROM sup_settings"
                " WHERE key IN ('qc_visible_roles', 'qc_visible_users')"
            )
        ).all()
        kv.update({r.key: (r.value or "") for r in rows})

    try:
        if conn is not None:
            _load_on(conn)
        else:
            with engine.connect() as c_new:
                _load_on(c_new)
    except Exception as exc:
        _fail_loud_auth_db("读取质检可见策略", exc)

    roles_out: list[str]
    if "qc_visible_roles" in kv:
        try:
            raw_r = json.loads(kv["qc_visible_roles"] or "[]")
        except Exception:
            raw_r = DEFAULT_QC_ROLES
        roles_out = [
            str(x).strip()
            for x in (raw_r if isinstance(raw_r, list) else [])
            if str(x).strip() in VALID_QC_ROLES
        ]
    else:
        roles_out = list(DEFAULT_QC_ROLES)

    users_out: list[str] = []
    if kv.get("qc_visible_users"):
        try:
            raw_u = json.loads(kv["qc_visible_users"] or "[]")
        except Exception:
            raw_u = []
        if isinstance(raw_u, list):
            for x in raw_u:
                u = str(x or "").strip()
                if u and u not in users_out:
                    users_out.append(u)

    return {"roles": roles_out, "users": users_out}


def admin_set_qc_policy(request: Request, body: dict):
    """管理员配置空话套话质量检测模块可见角色与特定人员名单。"""
    actor, err = _require_admin(request)
    if err:
        return err

    updates: dict[str, str] = {}
    if "roles" in body:
        raw_roles = body.get("roles")
        if not isinstance(raw_roles, list):
            return JSONResponse({"error": "roles 必须为数组"}, status_code=400)
        cleaned_roles: list[str] = []
        for item in raw_roles:
            rk = str(item or "").strip()
            if not rk:
                continue
            if rk not in VALID_QC_ROLES:
                return JSONResponse({"error": f"不支持的角色标识: {rk}"}, status_code=400)
            if rk not in cleaned_roles:
                cleaned_roles.append(rk)
        updates["qc_visible_roles"] = json.dumps(cleaned_roles, ensure_ascii=False)

    if "users" in body:
        raw_users = body.get("users")
        if not isinstance(raw_users, list):
            return JSONResponse({"error": "users 必须为数组"}, status_code=400)
        cleaned_users: list[str] = []
        for item in raw_users:
            u = str(item or "").strip()
            if u and u not in cleaned_users:
                cleaned_users.append(u)
        for u in cleaned_users:
            sel_err = _check_selectable(u)
            if sel_err:
                return sel_err
        updates["qc_visible_users"] = json.dumps(cleaned_users, ensure_ascii=False)

    if updates:
        now_iso = _now_iso()
        with engine.begin() as conn:
            for k, v in updates.items():
                conn.execute(
                    text(
                        "INSERT INTO sup_settings (key, value, updated_by, updated_at)"
                        " VALUES (:k, :v, :u, :now)"
                        " ON CONFLICT (key) DO UPDATE SET"
                        " value = EXCLUDED.value, updated_by = EXCLUDED.updated_by,"
                        " updated_at = :now"
                    ),
                    {"k": k, "v": v, "u": actor, "now": now_iso},
                )
    return {"ok": True, "qc_policy": _get_qc_policy()}


def can_user_view_qc(
    username: str,
    *,
    task=None,
    lines: list | None = None,
    qc_policy: dict | None = None,
) -> bool:
    """判定当前用户是否被授权查看空话套话等填报质量诊断结果。"""
    if not username:
        return False
    pol = qc_policy if isinstance(qc_policy, dict) else _get_qc_policy()
    if username in (pol.get("users") or []):
        return True
    roles = set(pol.get("roles") or [])
    if not roles:
        return False

    if ("inspector" in roles or "sup_admin" in roles) and username in _inspectors():
        return True
    if "sup_admin" in roles and _is_admin(username):
        return True

    def _parse_jlist(val) -> list[str]:
        if isinstance(val, list):
            return [str(x).strip() for x in val if str(x).strip()]
        if isinstance(val, str) and val.strip():
            try:
                arr = json.loads(val)
                if isinstance(arr, list):
                    return [str(x).strip() for x in arr if str(x).strip()]
            except Exception:
                return [val.strip()]
        return []

    if lines is not None:
        head_depts = _my_head_depts(username)
        admin_depts = _my_admin_depts(username)
        for ln in lines:
            did = ln.get("dept_id")
            if ("dept_head" in roles or "dept_admin" in roles) and (
                ln.get("dept_head") == username
                or ln.get("dept_admin") == username
                or did in head_depts
                or did in admin_depts
            ):
                return True
            if "executor" in roles and ln.get("executor") == username:
                return True
            if "lead_leader" in roles:
                lls = _parse_jlist(ln.get("lead_leaders")) or _parse_jlist(ln.get("lead_leader"))
                if username in lls:
                    return True
        if "issue_leader" in roles and task is not None:
            ils = _parse_jlist(task.get("issue_leaders")) or _parse_jlist(task.get("issue_leader"))
            if username in ils:
                return True
        return False

    if ("dept_head" in roles or "dept_admin" in roles) and bool(_my_head_depts(username) | _my_admin_depts(username)):
        return True
    if ("lead_leader" in roles or "issue_leader" in roles) and _has_leader_role(username):
        return True
    if "executor" in roles and bool(_user_member_depts(username)):
        return True
    return False


def _require_inspector(request: Request):
    """建单/导入/维护/删单/催报/14列修订/月报全局管理等督办专责业务动作：严格仅限督办专责（管运分离）。"""
    name, err = _require_browser(request)
    if err:
        return None, err
    if not _is_inspector(name):
        return None, JSONResponse(
            {"error": "仅督办专责可执行该操作", "code": "INSPECTOR_REQUIRED"}, 403
        )
    return name, None


def _require_inspector_or_admin(request: Request):
    """系统管理 · 业务配置（类别配置/标准分类词库/月报模板维护）：督办专责或平台管理员均可维护。"""
    name, err = _require_browser(request)
    if err:
        return None, err
    if not (_is_inspector(name) or _is_admin(name)):
        return None, JSONResponse(
            {"error": "仅督办专责或平台管理员可执行该配置操作", "code": "INSPECTOR_REQUIRED"}, 403
        )
    return name, None


def _read_setting_json_dict(conn, key: str) -> dict[str, str]:
    if not _cached_has_table(conn, "sup_settings"):
        return {}
    raw = conn.execute(
        text("SELECT value FROM sup_settings WHERE key = :k LIMIT 1"),
        {"k": key},
    ).scalar()
    if not raw or not str(raw).strip():
        return {}
    try:
        obj = json.loads(str(raw))
    except Exception:
        return {}
    if not isinstance(obj, dict):
        return {}
    out: dict[str, str] = {}
    for k, v in obj.items():
        ck = str(k or "").strip()
        cv = str(v or "").strip()
        if ck and cv:
            out[ck] = cv
    return out


def _build_dept_aliases_payload(conn) -> dict:
    from app.tasks_flow import (
        derive_unambiguous_dept_aliases,
        get_dept_abbrev_map,
        get_dept_short_map,
    )

    d_cols = (
        set(_cached_table_columns(conn, "departments"))
        if _cached_has_table(conn, "departments")
        else set()
    )
    sel_parts = [
        "id",
        "name",
        "enabled",
        "company_name" if "company_name" in d_cols else "'' AS company_name",
        "unit_tag" if "unit_tag" in d_cols else "'' AS unit_tag",
    ]
    order_sql = "sort_no, id" if "sort_no" in d_cols else "id"
    dept_rows = [
        dict(r)
        for r in conn.execute(
            text(f"SELECT {', '.join(sel_parts)} FROM departments ORDER BY {order_sql}")
        )
        .mappings()
        .all()
    ]
    enabled_depts = [
        {
            **d,
            "unit_tag": str(d.get("unit_tag") or d.get("company_name") or "").strip(),
        }
        for d in dept_rows
        if d.get("enabled", True)
    ]
    derived_abbrev, derived_short = derive_unambiguous_dept_aliases(enabled_depts)
    custom_abbrev = _read_setting_json_dict(conn, "dept_abbrev_map")
    custom_short = _read_setting_json_dict(conn, "dept_short_map")
    effective_abbrev = get_dept_abbrev_map(conn=conn, org_depts=enabled_depts)
    effective_short = get_dept_short_map(conn=conn, org_depts=enabled_depts)

    derived_by_dept: dict[str, list[str]] = {}
    for abbr, full_nm in derived_abbrev.items():
        derived_by_dept.setdefault(full_nm, []).append(abbr)

    custom_by_dept: dict[str, list[str]] = {}
    for abbr, full_nm in custom_abbrev.items():
        custom_by_dept.setdefault(full_nm, []).append(abbr)

    rows = []
    for d in enabled_depts:
        nm = str(d["name"]).strip()
        rows.append(
            {
                "dept_id": d["id"],
                "dept_name": nm,
                "unit_tag": d.get("unit_tag") or "",
                "aliases": custom_by_dept.get(nm, []),
                "short_name": custom_short.get(nm, ""),
                "derived_aliases": derived_by_dept.get(nm, []),
                "derived_short_name": derived_short.get(nm, nm),
                "effective_short_name": effective_short.get(nm, nm),
            }
        )

    return {
        "departments": enabled_depts,
        "derived_abbrev_map": derived_abbrev,
        "derived_short_map": derived_short,
        "custom_abbrev_map": custom_abbrev,
        "custom_short_map": custom_short,
        "effective_abbrev_map": effective_abbrev,
        "effective_short_map": effective_short,
        "rows": rows,
    }


def admin_get_dept_aliases(request: Request):
    """查询部门简称与报表短名在线映射（含基于当前启用部门的无歧义自动派生预览）。"""
    _, err = _require_admin(request)
    if err:
        return err
    with engine.connect() as conn:
        return _build_dept_aliases_payload(conn)


def admin_put_dept_aliases(request: Request, body: dict):
    """保存结构化部门简称（纪要识别）与周月报短名映射，持久化至 sup_settings。"""
    actor, err = _require_admin(request)
    if err:
        return err

    if not isinstance(body, dict):
        return JSONResponse({"error": "请求体必须为 JSON 对象"}, status_code=400)

    new_abbrev: dict[str, str] = {}
    new_short: dict[str, str] = {}

    if isinstance(body.get("rows"), list):
        for idx, row in enumerate(body["rows"], start=1):
            if not isinstance(row, dict):
                return JSONResponse({"error": f"第 {idx} 行配置格式无效"}, status_code=400)
            dept_name = str(row.get("dept_name") or "").strip()
            if not dept_name:
                continue
            raw_aliases = row.get("aliases") or []
            if not isinstance(raw_aliases, list):
                return JSONResponse({"error": f"「{dept_name}」的简称列表必须为数组"}, status_code=400)
            for raw_al in raw_aliases:
                al = str(raw_al or "").strip()
                if not al or al == dept_name:
                    continue
                if al in new_abbrev and new_abbrev[al] != dept_name:
                    return JSONResponse(
                        {
                            "error": f"简称「{al}」同时指向了「{new_abbrev[al]}」与「{dept_name}」，请保持简称唯一"
                        },
                        status_code=400,
                    )
                new_abbrev[al] = dept_name
            sn = str(row.get("short_name") or "").strip()
            if sn:
                new_short[dept_name] = sn
    else:
        raw_abbrev = body.get("abbrev_map") if "abbrev_map" in body else body.get("dept_abbrev_map")
        raw_short = body.get("short_map") if "short_map" in body else body.get("dept_short_map")
        if raw_abbrev is not None:
            if not isinstance(raw_abbrev, dict):
                return JSONResponse({"error": "abbrev_map 必须为对象"}, status_code=400)
            for k, v in raw_abbrev.items():
                ck = str(k or "").strip()
                cv = str(v or "").strip()
                if ck and cv:
                    new_abbrev[ck] = cv
        if raw_short is not None:
            if not isinstance(raw_short, dict):
                return JSONResponse({"error": "short_map 必须为对象"}, status_code=400)
            for k, v in raw_short.items():
                ck = str(k or "").strip()
                cv = str(v or "").strip()
                if ck and cv:
                    new_short[ck] = cv

    now_iso = _now_iso()
    with engine.begin() as conn:
        for k, val_obj in (
            ("dept_abbrev_map", new_abbrev),
            ("dept_short_map", new_short),
        ):
            conn.execute(
                text(
                    "INSERT INTO sup_settings (key, value, updated_by, updated_at)"
                    " VALUES (:k, :v, :u, :now)"
                    " ON CONFLICT (key) DO UPDATE SET"
                    " value = EXCLUDED.value, updated_by = EXCLUDED.updated_by,"
                    " updated_at = :now"
                ),
                {
                    "k": k,
                    "v": json.dumps(val_obj, ensure_ascii=False),
                    "u": actor,
                    "now": now_iso,
                },
            )
        payload = _build_dept_aliases_payload(conn)
    return {"ok": True, **payload}


def _get_mreport_policy(*, conn=None) -> dict:
    """读取周月报部门主任签发开关策略（默认 false 保持既有部门管理员直接上报兼容）。"""

    def _read_on(c) -> bool:
        if not _cached_has_table(c, "sup_settings"):
            return False
        raw = c.execute(
            text(
                "SELECT value FROM sup_settings"
                " WHERE key = 'mreport_require_head_signoff' LIMIT 1"
            )
        ).scalar()
        return _coerce_bool_col(raw)

    try:
        flag = _read_on(conn) if conn is not None else False
        if conn is None:
            with engine.connect() as c_new:
                flag = _read_on(c_new)
    except Exception as exc:
        _fail_loud_auth_db("读取周月报签发策略", exc)
    return {"require_head_signoff": bool(flag)}


def admin_get_mreport_policy(request: Request):
    """查询周月报部门主任签发开关策略（GET /api/admin/org/mreport-policy）。"""
    _, err = _require_admin(request)
    if err:
        return err
    pol = _get_mreport_policy()
    return {"ok": True, **pol, "mreport_policy": pol}


async def admin_put_mreport_policy(request: Request, body: dict | None = None):
    """保存周月报部门主任签发开关策略（PUT /api/admin/org/mreport-policy）。"""
    _, br_err = _require_browser(request)
    if br_err:
        return br_err
    actor, err = _require_admin(request)
    if err:
        return err
    if body is None:
        try:
            body = await request.json()
        except Exception:
            body = {}
    if not isinstance(body, dict):
        return JSONResponse({"error": "请求体必须为 JSON 对象"}, status_code=400)

    key_name = (
        "require_head_signoff"
        if "require_head_signoff" in body
        else ("mreport_require_head_signoff" if "mreport_require_head_signoff" in body else "")
    )
    if not key_name:
        return JSONResponse({"error": "缺少 require_head_signoff 布尔参数"}, status_code=400)
    raw_val = body.get(key_name)
    if isinstance(raw_val, bool):
        flag = raw_val
    elif raw_val in (0, 1, "0", "1", "true", "false", "True", "False"):
        flag = _coerce_bool_col(raw_val)
    else:
        return JSONResponse({"error": "require_head_signoff 必须为布尔值"}, status_code=400)

    now_iso = _now_iso()
    with engine.begin() as conn:
        if not _cached_has_table(conn, "sup_settings"):
            conn.execute(
                text(
                    "CREATE TABLE IF NOT EXISTS sup_settings ("
                    " key TEXT PRIMARY KEY,"
                    " value TEXT NOT NULL DEFAULT '',"
                    " updated_by TEXT,"
                    " updated_at TEXT"
                    ")"
                )
            )
            _invalidate_schema_cache(conn, "sup_settings")
        conn.execute(
            text(
                "INSERT INTO sup_settings (key, value, updated_by, updated_at)"
                " VALUES ('mreport_require_head_signoff', :v, :u, :now)"
                " ON CONFLICT (key) DO UPDATE SET"
                " value = EXCLUDED.value, updated_by = EXCLUDED.updated_by, updated_at = :now"
            ),
            {"v": "true" if flag else "false", "u": actor, "now": now_iso},
        )
    pol = {"require_head_signoff": flag}
    return {"ok": True, **pol, "mreport_policy": pol}
