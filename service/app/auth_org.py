"""督办场景身份鉴权、底座标准名录消费（/api/idp/directory）与组织/角色管理。"""

import html
import json
import os
import time
import urllib.parse

import httpx
from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from itsdangerous import BadSignature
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
    _now_iso,
    engine,
    signer,
)

SCOPE_DENIED_MSG = "当前账号不在督办业务接入组织范围内"
PRODUCT_NAME = (os.environ.get("DSH_PRODUCT_NAME") or "渝电光明").strip() or "渝电光明"


def _user_for_token(token: str) -> str | None:
    """用调用方的令牌问 hub 它是谁的；无效返回 None。"""
    try:
        r = httpx.get(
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
        # 实例侧：令牌属主就是用户名，头部/参数里报谁都不算数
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
    return {"ok": True}


def _render_root_card_html(
    title: str,
    subtitle: str,
    action_href: str,
    action_label: str,
    *,
    is_denied: bool = False,
) -> str:
    accent = "#DC2626" if is_denied else "#006B5B"
    badge = "403 组织访问受限" if is_denied else "智慧督办 2.0"
    return (
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html.escape(title)} · {html.escape(PRODUCT_NAME)}</title>"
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
    """服务根路径：未登录送去认证；范围外账号返回中文 403 卡片；范围内账号引导进入工作台督办面板。"""
    name, _ = _identify(request)
    if not name:
        return RedirectResponse(f"{SERVICE_PATH}/oauth_login")
    if not _is_in_supervision_scope(name):
        return HTMLResponse(
            _render_root_card_html(
                "当前账号不在督办业务接入组织范围内",
                f"账号「{name}」不属于当前督办业务锚定组织范围，无法访问信通公司督办数据。如需开通请联系督办管理员。",
                f"{PUBLIC_ORIGIN}/",
                f"返回{PRODUCT_NAME}工作台",
                is_denied=True,
            ),
            status_code=403,
        )
    return HTMLResponse(
        _render_root_card_html(
            "智慧督办服务运行正常",
            f"当前已登录账号：{name}。请前往{PRODUCT_NAME}工作台左侧栏点击「督办」进入业务面板。",
            f"{PUBLIC_ORIGIN}/",
            f"进入{PRODUCT_NAME}工作台",
        ),
        status_code=200,
    )


def _check_enabled(username: str):
    """停用账号的浏览器会话立即失效；查不到状态时按平台故障拒绝
    （优先复用 10s 内存缓存避免单次请求重复拉取全量名录；未命中时强刷一次核验新开账号）。"""
    directory = _users_directory(force=False)
    if directory is None or username not in directory:
        directory = _users_directory(force=True)
    if directory is None:
        raise _AuthDenied("无法核验账号启用状态，请稍后重试", 503)
    if not directory.get(username, False):
        raise _AuthDenied("当前账号已停用或未授权", 401)


def _identify(request: Request):
    """返回 (username, source)；未认出时 (None, None)。

    两个通道同口径：停用账号立即失效——浏览器会话和已签发的
    实例令牌都不能在停用后继续读写（_check_enabled 抛 _AuthDenied）。
    """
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
    return httpx.get(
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


def _platform_directory(force: bool = False) -> dict | None:
    """从底座 GET /api/idp/directory 获取多公司组织树与真实姓名名录（15s 缓存，不可达时 3s 负缓存防重复阻塞）。"""
    now = time.monotonic()
    if not force:
        if _DIR_CACHE["data"] is not None and (now - _DIR_CACHE["at"]) < 15.0:
            return _DIR_CACHE["data"]
        if _DIR_CACHE["data"] is None and _DIR_CACHE["fail_at"] and (now - _DIR_CACHE["fail_at"]) < 3.0:
            return None
    try:
        r = httpx.get(
            f"{PLATFORM_INTERNAL_URL}/api/idp/directory",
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


def _real_names_map() -> dict[str, str]:
    """统一构建 username -> 真实姓名（回退账号名）映射表。"""
    pdir = _platform_directory() or {}
    return {
        u["username"]: (u.get("real_name") or u["username"])
        for u in (pdir.get("users") or [])
        if u.get("username")
    }


_ADMIN_CACHE: dict[str, tuple[float, bool]] = {}


def _is_admin(username: str) -> bool:
    """平台管理员：通过底座标准 HTTP 接口 /api/idp/user_groups/{username} 查询（15s 缓存），
    零直查底座数据库表；底座暂不可达时回退 hub。"""
    now = time.monotonic()
    cached = _ADMIN_CACHE.get(username)
    if cached and (now - cached[0]) < 15.0:
        return cached[1]
    u = urllib.parse.quote(username, safe="")
    try:
        r = httpx.get(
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
    """账号是否还能用：统一消费底座标准 /api/idp/directory 启停状态 + Hub 名录（10s 缓存），
    严禁越界调用 Hub 内部 /api-ext/users。"""
    now = time.monotonic()
    if not force and _USERS_DIR_CACHE["data"] is not None and (now - _USERS_DIR_CACHE["at"]) < 10.0:
        return _USERS_DIR_CACHE["data"]
    native: dict[str, bool] = {}
    pdir = _platform_directory(force=force)
    if pdir and isinstance(pdir.get("users"), list):
        for u in pdir["users"]:
            un = u.get("username")
            if un:
                native[un] = bool(u.get("enabled", True))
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
    """督办场景管理员（sup_admin，不同于底座 platform-admin）。"""
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text("SELECT username FROM platform_roles WHERE role='sup_admin'")
            ).all()
        return {r.username for r in rows}
    except Exception:
        return set()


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
        return JSONResponse({"error": "拒绝跨站请求来源"}, status_code=403)
    parsed = urllib.parse.urlparse(candidate)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return JSONResponse({"error": "拒绝跨站请求来源"}, status_code=403)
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
        return JSONResponse({"error": "拒绝跨站请求来源"}, status_code=403)
    return None


def _require_platform_admin(request: Request):
    """底座平台管理员专属（最高权：授/撤督办场景管理员）。"""
    name, source = _identify(request)
    if not name:
        return None, JSONResponse({"error": "login required"}, 401)
    if source != "browser":
        return None, JSONResponse(
            {"error": "admin actions require browser session"}, 403
        )
    origin_err = _verify_same_origin(request)
    if origin_err is not None:
        return None, origin_err
    if not _is_admin(name):
        return None, JSONResponse({"error": "not a platform admin"}, 403)
    return name, None


def _require_admin(request: Request):
    """督办场景管理端点：浏览器登录 +（督办管理员 或 底座平台管理员兜底）。"""
    name, source = _identify(request)
    if not name:
        return None, JSONResponse({"error": "login required"}, 401)
    if source != "browser":
        return None, JSONResponse(
            {"error": "admin actions require browser session"}, 403
        )
    origin_err = _verify_same_origin(request)
    if origin_err is not None:
        return None, origin_err
    if not (_is_admin(name) or _is_sup_admin(name)):
        return None, JSONResponse({"error": "not a supervision admin"}, 403)
    return name, None


def _check_selectable(username: str):
    """被选为角色的人：必须在 hub 账号表里、且没被停用。"""
    directory = _users_directory(force=True)
    if directory is None:
        return JSONResponse(
            {"error": "cannot verify account status"}, status_code=503
        )
    if username not in directory:
        return JSONResponse({"error": f"no such user: {username}"}, 404)
    if not directory[username]:
        return JSONResponse(
            {"error": f"user disabled: {username}"}, status_code=409
        )
    return None


def _get_scope() -> dict:
    """督办单根接入组织锚点（任意层级：省公司/地市/直属单位/部门/班组）。"""
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT key, value FROM sup_settings"
                    " WHERE key IN ('scope_org_id', 'scope_org_name', 'scope_org_path')"
                )
            ).all()
        kv = {r.key: r.value for r in rows}
    except Exception:
        kv = {}
    return {
        "scope_org_id": kv.get("scope_org_id", ""),
        "scope_org_name": kv.get("scope_org_name", ""),
        "scope_org_path": kv.get("scope_org_path", ""),
    }


def _is_in_supervision_scope(username: str) -> bool:
    """校验用户是否属于当前督办接入组织范围：
    - 平台管理员 / 督办场景管理员始终放行（便于维护组织锚点与权限）；
    - 未配置 scope_org_id 时默认全量放行；
    - 已配置 scope_org_id 时，用户须位于该 ISC 子树内，或已被显式授予启用部门/全局业务角色。"""
    if not username:
        return False
    if _is_admin(username) or _is_sup_admin(username):
        return True
    scope = _get_scope()
    root_id = (scope.get("scope_org_id") or "").strip()
    if not root_id:
        return True
    try:
        with engine.connect() as conn:
            has_role_or_dept = conn.execute(
                text(
                    "SELECT 1 FROM platform_roles WHERE username = :u"
                    " UNION ALL"
                    " SELECT 1 FROM dept_roles dr JOIN departments d ON d.id = dr.dept_id"
                    " WHERE dr.username = :u AND d.enabled = true"
                    " UNION ALL"
                    " SELECT 1 FROM user_departments ud JOIN departments d ON d.id = ud.dept_id"
                    " WHERE ud.username = :u AND d.enabled = true"
                    " LIMIT 1"
                ),
                {"u": username},
            ).first()
            if has_role_or_dept:
                return True
    except Exception:
        pass

    pdir = _platform_directory() or {}
    orgs = pdir.get("orgs") or []
    pusers = pdir.get("users") or []
    if orgs and pusers:
        in_scope_orgs = _subtree_org_ids(orgs, root_id)
        iu = next((u for u in pusers if u.get("username") == username), None)
        if iu:
            oids = iu.get("bizorg_ids") or ([iu["bizorg_id"]] if iu.get("bizorg_id") else [])
            if any(oid in in_scope_orgs for oid in oids):
                return True
        return False
    return False


def _subtree_org_ids(orgs: list, root_id: str) -> set[str]:
    if not root_id:
        return {o["bizorg_id"] for o in orgs if o.get("bizorg_id")}
    children: dict[str, list[str]] = {}
    for o in orgs:
        pid = o.get("parent_bizorg_id") or ""
        oid = o.get("bizorg_id") or ""
        if oid:
            children.setdefault(pid, []).append(oid)
    out = set()
    stack = [root_id]
    while stack:
        cur = stack.pop()
        if cur in out:
            continue
        out.add(cur)
        stack.extend(children.get(cur, []))
    return out


def _org_map():
    with engine.connect() as conn:
        depts = (
            conn.execute(
                text(
                    "SELECT id, name, enabled, company_id, company_name,"
                    " isc_org_id, isc_org_path, parent_id, sort_no"
                    " FROM departments ORDER BY company_id, sort_no, id"
                )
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
    by_dept = {d["id"]: dict(d) for d in depts}
    for d in by_dept.values():
        d["members"] = []
        d["roles"] = {}
    for m in members:
        if m.dept_id in by_dept:
            by_dept[m.dept_id]["members"].append(m.username)
    for r in droles:
        if r.dept_id in by_dept:
            by_dept[r.dept_id]["roles"][r.role] = r.username
    principal = [r.username for r in proles if r.role == "principal"]
    inspectors = sorted(r.username for r in proles if r.role == "inspector")
    sup_admins = sorted(r.username for r in proles if r.role == "sup_admin")
    prin_u = principal[0] if principal else None
    leader_policy = _get_leader_policy(principal_override=prin_u, has_principal=True)
    qc_policy = _get_qc_policy()
    return {
        "departments": list(by_dept.values()),
        "principal": prin_u,
        "inspectors": inspectors,
        "sup_admins": sup_admins,
        "leader_policy": leader_policy,
        "qc_policy": qc_policy,
        "default_issue_leaders": leader_policy["effective_default_issue_leaders"],
        "scope": _get_scope(),
    }


def org_overview(request: Request):
    """其他模块的组织查询入口：部门/角色/主要负责人/督办专责（严格限制接入组织范围内用户访问）。"""
    name, _ = _identify(request)
    if not name:
        return JSONResponse({"error": "请先登录平台"}, 401)
    if not _is_in_supervision_scope(name):
        return JSONResponse({"error": SCOPE_DENIED_MSG}, status_code=403)
    return _org_map()


def user_org(username: str, request: Request):
    """某用户属于哪个部门、在公司级/部门级角色里的位置。"""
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
            text(
                "SELECT role, dept_id FROM dept_roles WHERE username = :u"
            ),
            {"u": username},
        ).all()
        proles = conn.execute(
            text("SELECT role FROM platform_roles WHERE username = :u"),
            {"u": username},
        ).all()
    return {
        "username": username,
        "department": dict(dept) if dept else None,
        "dept_roles": [
            {"role": r.role, "dept_id": r.dept_id} for r in roles
        ],
        "principal": any(r.role == "principal" for r in proles),
        "inspector": any(r.role == "inspector" for r in proles),
    }


def admin_create_dept(request: Request, body: dict):
    _, err = _require_admin(request)
    if err:
        return err
    name = (body.get("name") or "").strip()
    if not name:
        return JSONResponse({"error": "name required"}, 400)
    company_id = (body.get("company_id") or "").strip()
    company_name = (body.get("company_name") or "").strip()
    isc_org_id = (body.get("isc_org_id") or "").strip()
    with engine.begin() as conn:
        dup = conn.execute(
            text(
                "SELECT 1 FROM departments"
                " WHERE company_id = :c AND name = :n"
            ),
            {"c": company_id, "n": name},
        ).first()
        if dup:
            return JSONResponse({"error": "duplicate name"}, 409)
        row = conn.execute(
            text(
                "INSERT INTO departments (name, company_id, company_name, isc_org_id)"
                " VALUES (:n, :c, :cn, :io) RETURNING id"
            ),
            {"n": name, "c": company_id, "cn": company_name, "io": isc_org_id},
        ).first()
    return JSONResponse(
        {
            "id": row.id, "name": name, "enabled": True,
            "company_id": company_id, "company_name": company_name,
            "isc_org_id": isc_org_id,
        },
        201,
    )


def _dept_name_taken(conn, name: str, exclude_id: int, company_id: str = "") -> bool:
    return (
        conn.execute(
            text(
                "SELECT 1 FROM departments"
                " WHERE company_id = :c AND name = :n AND id != :i"
            ),
            {"c": company_id, "n": name, "i": exclude_id},
        ).first()
        is not None
    )


def admin_update_dept(dept_id: int, request: Request, body: dict):
    """改名 / 改归属单位 / 停用。停用是软删除：历史数据保留，名单里标 enabled=false。"""
    _, err = _require_admin(request)
    if err:
        return err
    with engine.begin() as conn:
        cur = conn.execute(
            text("SELECT id, company_id FROM departments WHERE id = :i"),
            {"i": dept_id},
        ).mappings().first()
        if not cur:
            return JSONResponse({"error": "no such department"}, 404)
        cid = (
            (body["company_id"] or "").strip()
            if "company_id" in body else (cur["company_id"] or "")
        )
        if "company_id" in body or "company_name" in body:
            conn.execute(
                text(
                    "UPDATE departments SET company_id = :c,"
                    " company_name = COALESCE(:cn, company_name)"
                    " WHERE id = :i"
                ),
                {
                    "c": cid,
                    "cn": body.get("company_name"),
                    "i": dept_id,
                },
            )
        if "name" in body:
            name = (body["name"] or "").strip()
            if not name:
                return JSONResponse({"error": "name required"}, 400)
            if _dept_name_taken(conn, name, dept_id, cid):
                return JSONResponse({"error": "duplicate name"}, 409)
            conn.execute(
                text("UPDATE departments SET name = :n WHERE id = :i"),
                {"n": name, "i": dept_id},
            )
        if "enabled" in body:
            conn.execute(
                text(
                    "UPDATE departments SET enabled = :e WHERE id = :i"
                ),
                {"e": bool(body["enabled"]), "i": dept_id},
            )
    return {"ok": True}


def admin_set_user_dept(username: str, request: Request, body: dict):
    _, err = _require_admin(request)
    if err:
        return err
    err = _check_selectable(username)
    if err:
        return err
    dept_id = body.get("dept_id")
    with engine.begin() as conn:
        if dept_id is None:
            conn.execute(
                text(
                    "DELETE FROM user_departments WHERE username = :u"
                ),
                {"u": username},
            )
            return {"ok": True, "department": None}
        dept = (
            conn.execute(
                text(
                    "SELECT enabled FROM departments WHERE id = :i"
                ),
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
    return {"ok": True, "department": int(dept_id)}


def admin_set_dept_roles(dept_id: int, request: Request, body: dict):
    """登记部门三类角色：{admin, head, leader} → 用户名或 null。"""
    _, err = _require_admin(request)
    if err:
        return err
    with engine.connect() as conn:
        dept = (
            conn.execute(
                text("SELECT enabled FROM departments WHERE id = :i"),
                {"i": dept_id},
            )
            .mappings()
            .first()
        )
    if not dept:
        return JSONResponse({"error": "no such department"}, 404)
    # 先校验完所有角色再开事务写，避免部分提交
    for role in DEPT_ROLES:
        if role not in body or body[role] is None:
            continue
        if not dept["enabled"]:
            return JSONResponse(
                {"error": "department disabled"}, status_code=409
            )
        err = _check_selectable(body[role])
        if err:
            return err
    with engine.begin() as conn:
        for role in DEPT_ROLES:
            if role not in body:
                continue
            if body[role] is None:
                conn.execute(
                    text(
                        "DELETE FROM dept_roles"
                        " WHERE dept_id = :d AND role = :r"
                    ),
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
    return {"ok": True}


def admin_set_principal(request: Request, body: dict):
    _, err = _require_admin(request)
    if err:
        return err
    if "username" not in body:
        return JSONResponse({"error": "username required"}, 400)
    username = (body.get("username") or "").strip()
    if not username:
        with engine.begin() as conn:
            conn.execute(
                text("DELETE FROM platform_roles WHERE role = 'principal'")
            )
        return {"ok": True, "principal": None}
    err = _check_selectable(username)
    if err:
        return err
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM platform_roles WHERE role = 'principal'")
        )
        conn.execute(
            text(
                "INSERT INTO platform_roles (role, username)"
                " VALUES ('principal', :u)"
            ),
            {"u": username},
        )
    return {"ok": True, "principal": username}


def admin_set_inspectors(request: Request, body: dict):
    _, err = _require_admin(request)
    if err:
        return err
    usernames = body.get("usernames")
    if not isinstance(usernames, list):
        return JSONResponse({"error": "usernames must be a list"}, 400)
    usernames = sorted(set(usernames))
    for u in usernames:
        err = _check_selectable(u)
        if err:
            return err
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM platform_roles WHERE role = 'inspector'")
        )
        for u in usernames:
            conn.execute(
                text(
                    "INSERT INTO platform_roles (role, username)"
                    " VALUES ('inspector', :u)"
                ),
                {"u": u},
            )
    return {"ok": True, "inspectors": sorted(usernames)}


def admin_set_sup_admins(request: Request, body: dict):
    """平台管理员授/撤督办场景管理员（sup_admin，可多人）。"""
    _, err = _require_platform_admin(request)
    if err:
        return err
    usernames = body.get("usernames")
    if not isinstance(usernames, list):
        return JSONResponse({"error": "usernames must be a list"}, 400)
    usernames = sorted(set(u.strip() for u in usernames if str(u or "").strip()))
    for u in usernames:
        err = _check_selectable(u)
        if err:
            return err
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM platform_roles WHERE role = 'sup_admin'")
        )
        for u in usernames:
            conn.execute(
                text(
                    "INSERT INTO platform_roles (role, username)"
                    " VALUES ('sup_admin', :u)"
                ),
                {"u": u},
            )
    return {"ok": True, "sup_admins": usernames}


def _enriched_directory(*, admin_view: bool = False) -> dict:
    """合并底座 ISC 组织树、真实姓名与当前督办接入范围标记（非管理视图严格脱敏工号并裁剪范围外组织）。"""
    directory = _users_directory() or {}
    pdir = _platform_directory() or {}
    orgs = pdir.get("orgs") or []
    scope = _get_scope()
    root_id = scope["scope_org_id"]
    in_scope_orgs = _subtree_org_ids(orgs, root_id) if root_id else set()
    isc_by_u = {u["username"]: u for u in (pdir.get("users") or []) if u.get("username")}
    users = []
    for u, auth in sorted(directory.items()):
        iu = isc_by_u.get(u) or {}
        oids = iu.get("bizorg_ids") or ([iu["bizorg_id"]] if iu.get("bizorg_id") else [])
        in_sc = (not root_id) or any(oid in in_scope_orgs for oid in oids)
        if not admin_view and root_id and not in_sc:
            continue
        item = {
            "username": u,
            "authorized": bool(auth),
            "real_name": iu.get("real_name") or "",
            "company_id": iu.get("company_id") or "",
            "company_name": iu.get("company_name") or "",
            "bizorg_id": iu.get("bizorg_id") or "",
            "bizorg_ids": oids,
            "dept_path": iu.get("dept_path") or "",
            "dept_paths": iu.get("dept_paths") or ([iu["dept_path"]] if iu.get("dept_path") else []),
            "position_name": iu.get("position_name") or "",
            "duty": iu.get("duty") or "",
            "in_scope": bool(in_sc),
        }
        if admin_view:
            item["employ_no"] = iu.get("employ_no") or ""
        users.append(item)
    scoped_orgs = (
        orgs
        if (admin_view or not root_id)
        else [o for o in orgs if (o.get("bizorg_id") or "") in in_scope_orgs]
    )
    return {
        "companies": (pdir.get("companies") or []) if admin_view else [],
        "orgs": scoped_orgs,
        "scope": scope,
        "users": users,
    }


def user_directory(request: Request):
    """业务只读名录：仅督办接入组织范围内用户可查，供前端渲染真实姓名与范围内选人。"""
    name, _ = _identify(request)
    if not name:
        return JSONResponse({"error": "请先登录平台"}, 401)
    if not _is_in_supervision_scope(name):
        return JSONResponse({"error": SCOPE_DENIED_MSG}, status_code=403)
    is_adm = _is_admin(name) or _is_sup_admin(name)
    return _enriched_directory(admin_view=is_adm)


def admin_directory(request: Request):
    """管理页的用户名单：底座多公司 ISC 名录 + Hub 授权状态 + 当前接入范围标记。"""
    _, err = _require_admin(request)
    if err:
        return err
    directory = _users_directory()
    if directory is None:
        return JSONResponse(
            {"error": "无法核验账号启用状态"}, status_code=503
        )
    return _enriched_directory(admin_view=True)


def admin_get_scope(request: Request):
    """获取完整 ISC 组织树（附每节点含下级人数）与当前督办接入根组织锚点。"""
    _, err = _require_admin(request)
    if err:
        return err
    pdir = _platform_directory(force=True) or {}
    orgs = pdir.get("orgs") or []
    users = [u for u in (pdir.get("users") or []) if u.get("enabled", True)]
    direct_cnt: dict[str, int] = {}
    for u in users:
        for oid in (u.get("bizorg_ids") or ([u["bizorg_id"]] if u.get("bizorg_id") else [])):
            direct_cnt[oid] = direct_cnt.get(oid, 0) + 1
    org_tree = []
    for o in orgs:
        oid = o.get("bizorg_id") or ""
        sub = _subtree_org_ids(orgs, oid)
        sub_users = {
            u["username"] for u in users
            if any(x in sub for x in (u.get("bizorg_ids") or ([u["bizorg_id"]] if u.get("bizorg_id") else [])))
        }
        org_tree.append({
            **o,
            "direct_user_count": direct_cnt.get(oid, 0),
            "subtree_user_count": len(sub_users),
        })
    with engine.connect() as conn:
        active_tasks = conn.execute(
            text("SELECT COUNT(*) FROM sup_tasks WHERE stage != 'archived'")
        ).scalar() or 0
    return {
        "scope": _get_scope(),
        "orgs": org_tree,
        "active_task_count": int(active_tasks),
    }


def _sync_from_scope(conn, pdir: dict, scope_org_id: str, disable_outside: bool = False) -> dict:
    """按选定的单根组织锚点同步承办部门与人员归属，完整保留人员 ISC 层级路径。

    规则（灵活 + 受控）：
    - 未设锚点：同步全部非单位部门；
    - 已设锚点 root：
      * 若 root 下有直接子组织 → 直接子组织作为督办承办部门，其下更深层班组/科室人员自动归属到对应承办部门（人名录仍完整保留班组/科室路径）；
      * 若 root 本身是叶子节点（如单拉一个班组）→ root 自身作为唯一承办单元，只拉该班组人员。
    """
    orgs = pdir.get("orgs") or []
    by_id = {o["bizorg_id"]: o for o in orgs if o.get("bizorg_id")}
    users = pdir.get("users") or []

    if scope_org_id and scope_org_id in by_id:
        direct_children = [
            o for o in orgs if (o.get("parent_bizorg_id") or "") == scope_org_id
        ]
        target_orgs = direct_children if direct_children else [by_id[scope_org_id]]
        scope_set = _subtree_org_ids(orgs, scope_org_id)
    else:
        target_orgs = [o for o in orgs if o.get("bizorg_catlog") != "1"]
        scope_set = {o["bizorg_id"] for o in orgs if o.get("bizorg_id")}

    target_ids = {o["bizorg_id"] for o in target_orgs}

    def _owner_target(oid: str) -> str:
        cur, seen = oid, set()
        while cur and cur not in seen:
            if cur in target_ids:
                return cur
            seen.add(cur)
            node = by_id.get(cur)
            if not node:
                break
            cur = node.get("parent_bizorg_id") or ""
        return ""

    created_depts = 0
    synced_users = 0
    isc_to_dept_id: dict[str, int] = {}
    root_node = by_id.get(scope_org_id) if scope_org_id else None

    for o in target_orgs:
        oid = o["bizorg_id"]
        nm = (o.get("bizorg_name") or "").strip()
        cid = (root_node["bizorg_id"] if root_node else (o.get("company_id") or "")).strip()
        cname = (root_node["bizorg_name"] if root_node else (o.get("company_name") or "")).strip()
        opath = (o.get("path") or nm).strip()
        try:
            sno = int(o.get("sort_no") or 0)
        except ValueError:
            sno = 0
        if not nm:
            continue
        row = conn.execute(
            text("SELECT id FROM departments WHERE isc_org_id = :io"),
            {"io": oid},
        ).first()
        if not row:
            row = conn.execute(
                text(
                    "SELECT id FROM departments"
                    " WHERE company_id = :c AND name = :n"
                ),
                {"c": cid, "n": nm},
            ).first()
        if row:
            did = row.id
            conn.execute(
                text(
                    "UPDATE departments SET name = :n, company_id = :c,"
                    " company_name = :cn, isc_org_id = :io, isc_org_path = :ip,"
                    " sort_no = :so, enabled = true WHERE id = :i"
                ),
                {"n": nm, "c": cid, "cn": cname, "io": oid, "ip": opath, "so": sno, "i": did},
            )
        else:
            did = conn.execute(
                text(
                    "INSERT INTO departments"
                    " (name, company_id, company_name, isc_org_id, isc_org_path, sort_no)"
                    " VALUES (:n, :c, :cn, :io, :ip, :so) RETURNING id"
                ),
                {"n": nm, "c": cid, "cn": cname, "io": oid, "ip": opath, "so": sno},
            ).scalar()
            created_depts += 1
        isc_to_dept_id[oid] = did

    if disable_outside and isc_to_dept_id:
        keep_ids = list(isc_to_dept_id.values())
        placeholders = ", ".join(f":k{idx}" for idx in range(len(keep_ids)))
        params = {f"k{idx}": val for idx, val in enumerate(keep_ids)}
        conn.execute(
            text(f"UPDATE departments SET enabled = false WHERE id NOT IN ({placeholders})"),
            params,
        )

    for u in users:
        un = u.get("username")
        if not un or not u.get("enabled", True):
            continue
        oids = u.get("bizorg_ids") or ([u["bizorg_id"]] if u.get("bizorg_id") else [])
        mapped_did = None
        for oid in oids:
            if oid not in scope_set:
                continue
            own = _owner_target(oid)
            if own and own in isc_to_dept_id:
                mapped_did = isc_to_dept_id[own]
                break
        if mapped_did is not None:
            conn.execute(
                text(
                    "INSERT INTO user_departments (username, dept_id)"
                    " VALUES (:u, :d) ON CONFLICT (username)"
                    " DO UPDATE SET dept_id = EXCLUDED.dept_id"
                ),
                {"u": un, "d": mapped_did},
            )
            synced_users += 1

    return {
        "ok": True,
        "scope_org_id": scope_org_id,
        "created_depts": created_depts,
        "total_isc_depts": len(isc_to_dept_id),
        "synced_users": synced_users,
    }


def admin_set_scope(request: Request, body: dict):
    """选定督办接入的根组织锚点（并可选立即同步该范围下的承办部门与人员）。"""
    actor, err = _require_admin(request)
    if err:
        return err
    pdir = _platform_directory(force=True)
    if not pdir:
        return JSONResponse({"error": "platform directory unavailable"}, 503)
    scope_org_id = (body.get("scope_org_id") or "").strip()
    by_id = {o["bizorg_id"]: o for o in (pdir.get("orgs") or []) if o.get("bizorg_id")}
    if scope_org_id and scope_org_id not in by_id:
        return JSONResponse({"error": f"组织不存在: {scope_org_id}"}, 404)
    node = by_id.get(scope_org_id) or {}
    scope_name = (node.get("bizorg_name") or "").strip()
    scope_path = (node.get("path") or scope_name).strip()
    do_sync = bool(body.get("sync", True))
    disable_outside = bool(body.get("disable_outside", True))
    now_iso = _now_iso()
    with engine.begin() as conn:
        for k, v in (
            ("scope_org_id", scope_org_id),
            ("scope_org_name", scope_name),
            ("scope_org_path", scope_path),
        ):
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
        sync_res = (
            _sync_from_scope(conn, pdir, scope_org_id, disable_outside=disable_outside)
            if do_sync and scope_org_id else None
        )
    _invalidate_dir_cache()
    return {
        "ok": True,
        "scope": {
            "scope_org_id": scope_org_id,
            "scope_org_name": scope_name,
            "scope_org_path": scope_path,
        },
        "sync": sync_res,
    }


def admin_sync_isc_org(request: Request):
    """按当前已选接入范围锚点同步 ISC 部门与人员归属。"""
    _, err = _require_admin(request)
    if err:
        return err
    _invalidate_dir_cache()
    pdir = _platform_directory(force=True)
    if not pdir:
        return JSONResponse({"error": "无法获取平台组织名录服务"}, 503)
    scope = _get_scope()
    with engine.begin() as conn:
        res = _sync_from_scope(conn, pdir, scope["scope_org_id"], disable_outside=False)
    _invalidate_dir_cache()
    return res


def _require_user(request: Request):
    """业务端点入口：browser 或 instance 任一已识别身份且必须属于当前接入组织范围。"""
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
        return None, JSONResponse({"error": SCOPE_DENIED_MSG}, status_code=403)
    return name, None


def _require_browser(request: Request):
    """写操作只认“人在页面”且必须属于当前接入组织范围：实例通道与跨站来源一律 403。"""
    name, source = _identify(request)
    if not name:
        return None, JSONResponse({"error": "请先登录平台"}, 401)
    if source != "browser":
        return None, JSONResponse(
            {"error": "该业务操作须在浏览器页面人工发起"}, 403
        )
    origin_err = _verify_same_origin(request)
    if origin_err is not None:
        return None, origin_err
    if not _is_in_supervision_scope(name):
        return None, JSONResponse({"error": SCOPE_DENIED_MSG}, status_code=403)
    return name, None


def _inspectors() -> set[str]:
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT username FROM platform_roles WHERE role='inspector'")
        ).all()
    return {r.username for r in rows}


def _is_inspector(username: str) -> bool:
    return username in _inspectors()


def _my_dept_roles(username: str) -> set[int]:
    """我是哪些部门的部门管理员/部门负责人（看本部门任务的依据）。"""
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT dept_id FROM dept_roles WHERE username = :u"
                " AND role IN ('admin','head')"
            ),
            {"u": username},
        ).all()
    return {r.dept_id for r in rows}


def _user_member_depts(username: str) -> set[int]:
    """用户所属的全部承办部门 id（汇聚 dept_roles + user_departments + ISC 组织树向上归属，
    使中心下属班组的一线员工自动归属所属部门/中心，能看到并填报本部门待办）。"""
    out = set(_my_dept_roles(username))
    with engine.connect() as conn:
        for r in conn.execute(
            text("SELECT dept_id FROM user_departments WHERE username = :u"),
            {"u": username},
        ).all():
            if r.dept_id:
                out.add(r.dept_id)
        dept_by_isc = {
            r.isc_org_id: r.id
            for r in conn.execute(
                text(
                    "SELECT id, isc_org_id FROM departments"
                    " WHERE enabled AND isc_org_id IS NOT NULL"
                )
            ).all()
            if r.isc_org_id
        }
    if dept_by_isc:
        pdir = _platform_directory() or {}
        orgs_by_id = {
            (o.get("bizorg_id") or o.get("id")): o
            for o in (pdir.get("orgs") or [])
            if (o.get("bizorg_id") or o.get("id"))
        }
        user_rec = next(
            (u for u in (pdir.get("users") or []) if u.get("username") == username),
            None,
        )
        if user_rec:
            oids = list(user_rec.get("bizorg_ids") or user_rec.get("org_ids") or [])
            primary_oid = user_rec.get("bizorg_id") or user_rec.get("org_id")
            if primary_oid and primary_oid not in oids:
                oids.append(primary_oid)
            for oid in oids:
                cur = oid
                seen = set()
                while cur and cur not in seen:
                    seen.add(cur)
                    if cur in dept_by_isc:
                        out.add(dept_by_isc[cur])
                    node = orgs_by_id.get(cur) or {}
                    cur = node.get("parent_bizorg_id") or node.get("parent_id") or ""
    return out


def _my_head_depts(username: str) -> set[int]:
    """我是哪些部门的部门负责人（S19 月报提交入口判定）。"""
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT dept_id FROM dept_roles WHERE username = :u"
                " AND role = 'head'"
            ),
            {"u": username},
        ).all()
    return {r.dept_id for r in rows}


def _my_admin_depts(username: str) -> set[int]:
    """我是哪些部门的部门管理员（可落实的口径；负责人不算）。"""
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
    """我是哪些部门的分管领导（驾驶舱默认分管范围与待办视角依据）。"""
    with engine.connect() as conn:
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


def _get_leader_policy(
    conn=None, *, principal_override: str | None = None, has_principal: bool = False
) -> dict:
    """读取可配置的两级领导权责与驾驶舱视野策略（缺表或未配置时自动安全回退默认值）。"""
    kv: dict[str, str] = {}
    prin_u = principal_override

    def _load_on(c):
        nonlocal kv, prin_u
        rows = c.execute(
            text(
                "SELECT key, value FROM sup_settings"
                " WHERE key IN ('leader_allow_company_view', 'global_view_leaders', 'default_issue_leaders')"
            )
        ).all()
        kv = {r.key: (r.value or "") for r in rows}
        if not has_principal:
            prow = c.execute(
                text("SELECT username FROM platform_roles WHERE role = 'principal' LIMIT 1")
            ).first()
            prin_u = prow.username if prow else None

    try:
        if conn is not None:
            _load_on(conn)
        else:
            with engine.connect() as c_new:
                _load_on(c_new)
    except Exception:
        pass

    def _parse_user_list(raw_s: str) -> list[str]:
        if not raw_s:
            return []
        try:
            arr = json.loads(raw_s)
        except Exception:
            arr = []
        if not isinstance(arr, list):
            return []
        out: list[str] = []
        for x in arr:
            u = str(x or "").strip()
            if u and u not in out:
                out.append(u)
        return out

    allow_company = str(kv.get("leader_allow_company_view") or "").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    global_leaders = _parse_user_list(kv.get("global_view_leaders", ""))
    default_issue = _parse_user_list(kv.get("default_issue_leaders", ""))
    eff_default_issue = default_issue if default_issue else ([prin_u] if prin_u else [])
    return {
        "allow_company_view": allow_company,
        "global_view_leaders": global_leaders,
        "default_issue_leaders": default_issue,
        "effective_default_issue_leaders": eff_default_issue,
    }


def _has_company_view(username: str) -> bool:
    """判定是否拥有全公司全量督办视野：主要负责人(大领导)、特批全局领导、督办专责、督办/平台管理员。"""
    if not username:
        return False
    try:
        if (
            username in _inspectors()
            or _is_principal(username)
            or _is_sup_admin(username)
            or _is_admin(username)
        ):
            return True
    except Exception:
        pass
    pol = _get_leader_policy()
    return username in (pol.get("global_view_leaders") or [])


def admin_set_leader_policy(request: Request, body: dict):
    """配置两级领导默认任务下达人选与驾驶舱/台账视野策略。"""
    actor, err = _require_admin(request)
    if err:
        return err

    updates: dict[str, str] = {}
    if "allow_company_view" in body:
        updates["leader_allow_company_view"] = "true" if bool(body.get("allow_company_view")) else "false"

    for field_key in ("global_view_leaders", "default_issue_leaders"):
        if field_key not in body:
            continue
        raw_list = body.get(field_key)
        if not isinstance(raw_list, list):
            return JSONResponse({"error": f"{field_key} 必须为数组"}, status_code=400)
        cleaned: list[str] = []
        for item in raw_list:
            u = str(item or "").strip()
            if u and u not in cleaned:
                cleaned.append(u)
        for u in cleaned:
            sel_err = _check_selectable(u)
            if sel_err:
                return sel_err
        updates[field_key] = json.dumps(cleaned, ensure_ascii=False)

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
    return {"ok": True, "leader_policy": _get_leader_policy()}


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
    except Exception:
        pass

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

    try:
        if "inspector" in roles and username in _inspectors():
            return True
        if "sup_admin" in roles and (_is_sup_admin(username) or _is_admin(username)):
            return True
    except Exception:
        pass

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
        ldr_depts = _my_leader_depts(username)
        for ln in lines:
            did = ln.get("dept_id")
            if "dept_head" in roles and (ln.get("dept_head") == username or did in head_depts):
                return True
            if "dept_admin" in roles and (ln.get("dept_admin") == username or did in admin_depts):
                return True
            if "executor" in roles and ln.get("executor") == username:
                return True
            if "lead_leader" in roles:
                lls = _parse_jlist(ln.get("lead_leaders")) or _parse_jlist(ln.get("lead_leader"))
                if username in lls or did in ldr_depts:
                    return True
        if "issue_leader" in roles and task is not None:
            ils = _parse_jlist(task.get("issue_leaders")) or _parse_jlist(task.get("issue_leader"))
            if username in ils or task.get("principal") == username:
                return True
        return False

    if "dept_head" in roles and bool(_my_head_depts(username)):
        return True
    if "dept_admin" in roles and bool(_my_admin_depts(username)):
        return True
    if "lead_leader" in roles and bool(_my_leader_depts(username)):
        return True
    if "issue_leader" in roles and _is_principal(username):
        return True
    if "executor" in roles and bool(_user_member_depts(username)):
        return True
    return False


def _is_principal(username: str) -> bool:
    """我是不是公司级主要负责人（S22 默认驾驶舱视角的依据）。"""
    with engine.connect() as conn:
        return bool(conn.execute(
            text("SELECT 1 FROM platform_roles"
                 " WHERE role = 'principal' AND username = :u"),
            {"u": username},
        ).first())


def _require_inspector(request: Request):
    """建单/发起月报等专责业务动作：browser 会话 + inspector。"""
    name, err = _require_browser(request)
    if err:
        return None, err
    if not _is_inspector(name):
        return None, JSONResponse({"error": "仅督办专责可执行该操作"}, 403)
    return name, None


def _require_inspector_or_admin(request: Request):
    """类别配置/月报模板维护：督办专责、督办场景管理员或平台管理员均可维护。"""
    name, err = _require_browser(request)
    if err:
        return None, err
    if not (_is_inspector(name) or _is_sup_admin(name) or _is_admin(name)):
        return None, JSONResponse({"error": "仅督办专责或督办管理员可执行该操作"}, 403)
    return name, None

