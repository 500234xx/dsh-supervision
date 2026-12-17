"""督办 2.5.0 纯月报协同引擎：对接平台底座 ADR 0010 Univer 多人实时协同（/api/open/v1/collab/*）、专责传模板发起、封期锁只读与静默台账回写。"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse
import httpx
import sqlalchemy as sa
from sqlalchemy import text

from app.auth_org import (
    _inspectors,
    _org_map,
    _require_browser,
    _require_inspector,
)
from app.db import (
    PLATFORM_INTERNAL_URL,
    SERVICE_TOKEN,
    _jload_dict,
    _jload_list,
    _now_iso,
    check_content_length_limit,
    engine,
    read_upload_bounded,
)
from app.ledger_sync import ensure_v25_schema

logger = logging.getLogger(__name__)


def _open_api_base() -> str:
    base = (os.environ.get("DSH_OPEN_API_URL") or "").strip().rstrip("/")
    if base:
        return base
    return f"{PLATFORM_INTERNAL_URL}/api/open/v1"


def _service_headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    tok = (os.environ.get("DSH_OPEN_API_KEY") or SERVICE_TOKEN or "").strip()
    hdrs = {"Authorization": f"Bearer {tok}"} if tok else {}
    if extra:
        hdrs.update(extra)
    return hdrs


def _is_collab_unavailable_resp(status_code: int, text_body: str) -> bool:
    if status_code in (404, 501, 502, 503, 504):
        return True
    if "未知的公共能力服务" in (text_body or "") and "collab" in (text_body or ""):
        return True
    return False


def create_collab_room(
    *,
    title: str,
    docx_bytes: bytes,
    acl: list[dict[str, str]],
    source_ref: str,
    owner_username: str = "",
) -> dict[str, Any]:
    """调用底座 POST /api/open/v1/collab/docs 创建应用隔离（app_isolated）Univer 多人实时协同文档。
    当底座尚未部署 ADR 0010 协同服务时透明返回 collab_available=False，供前端自动切换单人版式画布与双表直编。
    """
    url = f"{_open_api_base()}/collab/docs"
    payload = {
        "title": title,
        "doc_type": "docx",
        "filename": title if title.lower().endswith(".docx") else f"{title}.docx",
        "source_app": "dsh-web-supervision",
        "source_ref": source_ref,
        "visibility_scope": "app_isolated",
        "owner_username": owner_username,
        "acl": acl,
        "content_b64": base64.b64encode(docx_bytes).decode("ascii"),
    }
    try:
        resp = httpx.post(url, json=payload, headers=_service_headers(), timeout=30.0)
    except Exception as exc:
        return {
            "collab_available": False,
            "collab_id": "",
            "rev": 0,
            "notice": f"平台多人协同服务暂未连通（{exc.__class__.__name__}），当前已平滑使用单人 Univer 版式与双表直编模式",
        }
    if _is_collab_unavailable_resp(resp.status_code, resp.text):
        return {
            "collab_available": False,
            "collab_id": "",
            "rev": 0,
            "notice": "当前平台底座尚未开启多人实时协同文档服务，已自动切换为单人 Univer 版式与双附表直编模式（底座升级后自动启用多人实时协同）",
        }
    if resp.status_code >= 400:
        err_msg = ""
        try:
            err_msg = str((resp.json() or {}).get("error") or resp.text[:200])
        except Exception:
            err_msg = resp.text[:200]
        return {
            "collab_available": False,
            "collab_id": "",
            "rev": 0,
            "notice": f"初始化多人协同房间失败（HTTP {resp.status_code}：{err_msg}），已暂用单人直编模式",
        }
    data = resp.json() or {}
    return {
        "collab_available": True,
        "collab_id": str(data.get("collab_id") or ""),
        "rev": int(data.get("rev") or 1),
        "locked": bool(data.get("locked")),
        "notice": "",
    }


def update_collab_acl(
    collab_id: str,
    *,
    acl: list[dict[str, str]] | None = None,
    locked: bool | None = None,
) -> dict[str, Any]:
    cid = str(collab_id or "").strip()
    if not cid:
        return {"ok": False, "collab_available": False}
    url = f"{_open_api_base()}/collab/docs/{cid}/acl"
    body: dict[str, Any] = {}
    if acl is not None:
        body["acl"] = acl
    if locked is not None:
        body["locked"] = bool(locked)
    try:
        resp = httpx.put(url, json=body, headers=_service_headers(), timeout=20.0)
    except Exception:
        return {"ok": False, "collab_available": False}
    if resp.status_code == 404 and "未知的公共能力服务" not in (resp.text or ""):
        return {"ok": False, "collab_available": True, "room_missing": True, "status": 404}
    if _is_collab_unavailable_resp(resp.status_code, resp.text):
        return {"ok": False, "collab_available": False, "status": resp.status_code}
    if resp.status_code >= 400:
        return {"ok": False, "collab_available": True, "status": resp.status_code}
    return {"ok": True, "collab_available": True, **(resp.json() or {})}


def export_collab_docx(collab_id: str) -> tuple[bytes | None, int, bool]:
    """从底座拉取最新协同文档二进制 .docx，返回 (bytes_or_none, rev, collab_available)。"""
    cid = str(collab_id or "").strip()
    if not cid:
        return None, 0, False
    url = f"{_open_api_base()}/collab/docs/{cid}/export"
    try:
        resp = httpx.get(url, headers=_service_headers(), timeout=30.0)
    except Exception:
        return None, 0, False
    if _is_collab_unavailable_resp(resp.status_code, resp.text):
        return None, 0, False
    if resp.status_code >= 400:
        return None, 0, True
    rev = int(resp.headers.get("X-Collab-Rev") or 0) if str(resp.headers.get("X-Collab-Rev") or "").isdigit() else 0
    return bytes(resp.content or b""), rev, True


def save_collab_to_library(
    collab_id: str,
    *,
    username: str,
    filename: str,
    folder_path: str = "月报归档",
) -> dict[str, Any]:
    cid = str(collab_id or "").strip()
    if not cid:
        return {"ok": False, "collab_available": False, "error": "当前月报尚未绑定底座多人协同房间"}
    url = f"{_open_api_base()}/collab/docs/{cid}/save-to-library"
    try:
        resp = httpx.post(
            url,
            json={"username": username, "filename": filename, "folder_path": folder_path},
            headers=_service_headers({"X-DSH-User": username}),
            timeout=30.0,
        )
    except Exception as exc:
        return {"ok": False, "collab_available": False, "error": f"底座协同服务暂不可用：{exc}"}
    if _is_collab_unavailable_resp(resp.status_code, resp.text):
        return {"ok": False, "collab_available": False, "error": "当前底座尚未启用协同服务，请直接点击「导出 Word」下载后上传至个人资料库"}
    if resp.status_code >= 400:
        try:
            err_msg = str((resp.json() or {}).get("error") or resp.text[:200])
        except Exception:
            err_msg = resp.text[:200]
        return {"ok": False, "collab_available": True, "error": err_msg, "status": resp.status_code}
    return {"ok": True, "collab_available": True, **(resp.json() or {})}


def _build_dept_mreport_acl(
    conn,
    dept_id: int,
    *,
    org: dict | None = None,
    inspectors: list[str] | set[str] | None = None,
    extra_editors: list[str] | set[str] | None = None,
) -> list[dict[str, str]]:
    """计算某部门月报协同房间成员白名单（本部门全员 + 部门负责人/管理员 + 督办专责 + 显式合法编辑者；纯公司领导不在名单内）。"""
    org_data = org if org is not None else _org_map()
    dept = next((d for d in org_data["departments"] if int(d["id"]) == int(dept_id)), None)
    editors: set[str] = set(inspectors if inspectors is not None else _inspectors())
    if extra_editors:
        for u in extra_editors:
            if u and str(u).strip():
                editors.add(str(u).strip())
    if dept:
        for m in dept.get("members") or []:
            u = str(m.get("username") if isinstance(m, dict) else m or "").strip()
            if u:
                editors.add(u)
        roles = dept.get("roles") or {}
        for rk in ("head", "admin"):
            u = str(roles.get(rk) or "").strip()
            if u:
                editors.add(u)
    if sa.inspect(conn).has_table("user_departments"):
        for r in conn.execute(
            text("SELECT username FROM user_departments WHERE dept_id = :d"),
            {"d": int(dept_id)},
        ).scalars().all():
            if r:
                editors.add(str(r).strip())
    if sa.inspect(conn).has_table("dept_roles"):
        for r in conn.execute(
            text("SELECT username FROM dept_roles WHERE dept_id = :d AND role IN ('head', 'admin')"),
            {"d": int(dept_id)},
        ).scalars().all():
            if r:
                editors.add(str(r).strip())
    return [{"username": u, "role": "editor"} for u in sorted(editors) if u]


def _render_mreport_docx_bytes(conn, mr_row: dict, issue_row: dict | None, dept_name: str) -> bytes:
    from app.mreport_docx_tpl import render_mreport_with_docx_template
    from app.mreports import format_period_meta
    from app.xexport import export_mreport_docx

    month_key = str(mr_row.get("month") or (issue_row or {}).get("month") or "")
    meta = format_period_meta("monthly", month_key)
    secs = _jload_dict(mr_row.get("sections"))
    tables = _jload_list(mr_row.get("tables"))

    tpl_b64 = str((issue_row or {}).get("template_docx_b64") or "").strip()
    if tpl_b64:
        try:
            tpl_bytes = base64.b64decode(tpl_b64)
            return render_mreport_with_docx_template(
                tpl_bytes,
                None,
                meta["doc_title"],
                secs,
                tables,
                dept_name=dept_name,
                period_subtitle=meta["doc_subtitle"],
                period_type="monthly",
            )
        except Exception as exc:
            logger.warning(
                "mreport template render failed for dept=%s month=%s, falling back to builtin docx: %s",
                dept_name,
                month_key,
                exc,
            )

    return export_mreport_docx(
        meta["doc_title"],
        secs,
        tables,
        dept_name=dept_name,
        period_subtitle=meta["doc_subtitle"],
        period_type="monthly",
    )


def sync_mreport_tables_to_tasks_in_tx(
    conn,
    *,
    report_id: int,
    dept_id: int,
    tables: list[dict],
    actor: str,
) -> dict[str, Any]:
    """将月报附表 1 / 附表 2 中非空且变化的「工作进展」静默回写至督办台账（写 mreport_sync 流转留痕，不触发审批；失配行 Fail-Loud 返回清单）。"""
    ensure_v25_schema(conn)
    now_iso = _now_iso()
    synced = 0
    unmatched: list[dict] = []
    if not sa.inspect(conn).has_table("sup_branch_events"):
        id_col = "INTEGER PRIMARY KEY AUTOINCREMENT" if conn.dialect.name == "sqlite" else "SERIAL PRIMARY KEY"
        conn.execute(
            text(
                f"CREATE TABLE IF NOT EXISTS sup_branch_events ("
                f" id {id_col},"
                " task_id INTEGER NOT NULL,"
                " from_dept_id INTEGER,"
                " to_dept_id INTEGER,"
                " action TEXT NOT NULL,"
                " actor TEXT NOT NULL,"
                " comment TEXT NOT NULL DEFAULT '',"
                " resolved_at TEXT,"
                " created_at TEXT NOT NULL DEFAULT ''"
                ")"
            )
        )
    has_events = sa.inspect(conn).has_table("sup_branch_events")
    td_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_task_depts")}

    from app.tasks_flow import recompute_task_aggregates

    for tb in tables or []:
        if not isinstance(tb, dict):
            continue
        if (tb.get("role_kind") or tb.get("kind")) == "coop":
            continue
        for row in tb.get("rows") or []:
            if not isinstance(row, dict):
                continue
            new_prog = str(row.get("col5") or row.get("工作进展") or "").strip()
            if not new_prog:
                continue
            code = str(row.get("_code") or "").strip()
            tid = row.get("task_id")
            title_hint = str(row.get("col3") or row.get("任务内容") or "").strip()
            task = None
            if code:
                task = conn.execute(
                    text("SELECT * FROM sup_tasks WHERE code = :c AND COALESCE(soft_deleted, FALSE) = FALSE"),
                    {"c": code},
                ).mappings().first()
            elif tid and str(tid).isdigit():
                task = conn.execute(
                    text("SELECT * FROM sup_tasks WHERE id = :i AND COALESCE(soft_deleted, FALSE) = FALSE"),
                    {"i": int(tid)},
                ).mappings().first()
            elif title_hint:
                task = conn.execute(
                    text("SELECT * FROM sup_tasks WHERE title = :ti AND COALESCE(soft_deleted, FALSE) = FALSE LIMIT 1"),
                    {"ti": title_hint},
                ).mappings().first()

            if not task:
                unmatched.append({"title": title_hint[:60], "reason": "未匹配到对应的在库督办任务"})
                continue

            br = conn.execute(
                text("SELECT * FROM sup_task_depts WHERE task_id = :t AND dept_id = :d AND kind = 'resp'"),
                {"t": int(task["id"]), "d": int(dept_id)},
            ).mappings().first()
            if not br:
                unmatched.append({"title": task["title"][:60], "reason": "该任务不属于当前部门主办支线"})
                continue

            old_prog = str(br.get("progress_note") or "").strip()
            if old_prog == new_prog:
                continue

            hint_sql = ""
            hint_params: dict[str, Any] = {}
            if "mreport_sync_hint" in td_cols:
                done_kw = any(k in new_prog for k in ("已完成", "已办结", "全面完成", "100%"))
                cur_pct = br.get("progress_pct") or 0
                if done_kw and br.get("line_status") == "active" and cur_pct < 100:
                    hint_sql = ", mreport_sync_hint = :msh"
                    hint_params["msh"] = json.dumps(
                        {
                            "source": "mreport_sync",
                            "suggest_done": True,
                            "message": "月报回写提及已完成，但督办台账尚未提报正式办结，请核对是否发起完结审批。",
                            "synced_at": now_iso,
                        },
                        ensure_ascii=False,
                    )

            conn.execute(
                text(f"UPDATE sup_task_depts SET progress_note = :pn{hint_sql} WHERE id = :id"),
                {"pn": new_prog, "id": int(br["id"]), **hint_params},
            )
            if has_events:
                conn.execute(
                    text(
                        "INSERT INTO sup_branch_events"
                        " (task_id, from_dept_id, to_dept_id, action, actor, comment, created_at)"
                        " VALUES (:t, :d, :d, 'mreport_sync', :a, :c, :now)"
                    ),
                    {
                        "t": int(task["id"]),
                        "d": int(dept_id),
                        "a": actor,
                        "c": f"月报协同回写进展：{new_prog[:120]}",
                        "now": now_iso,
                    },
                )
            recompute_task_aggregates(conn, int(task["id"]), preserve_task_deadline=True)
            synced += 1

    conn.execute(
        text("UPDATE sup_mreports SET last_synced_at = :at WHERE id = :id"),
        {"at": now_iso, "id": int(report_id)},
    )
    return {"synced_count": synced, "unmatched_rows": unmatched, "synced_at": now_iso}


def _parse_dept_ids_param(raw) -> list[int] | None:
    """解析可选的参与部门 ID 列表；None 表示未传（默认全选启用部门）。"""
    if raw is None:
        return None
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, str):
        s = raw.strip()
        if not s:
            return None
        if s.startswith("["):
            try:
                parsed = json.loads(s)
                items = parsed if isinstance(parsed, list) else []
            except Exception:
                items = []
        else:
            items = [tok.strip() for tok in s.split(",") if tok.strip()]
    else:
        return None
    out: list[int] = []
    seen: set[int] = set()
    for x in items:
        try:
            v = int(x)
        except (TypeError, ValueError):
            continue
        if v > 0 and v not in seen:
            seen.add(v)
            out.append(v)
    return out


async def sup_mreport_initiate(request: Request):
    """督办专责勾选参与部门并上传当月公司 Word 母版（可选）发起本期纯月报，仅为所选部门生成草稿并初始化底座 Univer 协同房。"""
    actor, err = _require_inspector(request)
    if err:
        return err
    cl_err = check_content_length_limit(request, label="月报母版 Word")
    if cl_err is not None:
        return cl_err

    from app.mreports import default_period_key, ensure_period_mreports, validate_period_key

    ctype = (request.headers.get("content-type") or "").lower()
    raw_month = ""
    tpl_bytes: bytes | None = None
    tpl_filename = ""
    selected_dept_ids: list[int] | None = None
    has_explicit_depts = False
    if "multipart/form-data" in ctype:
        form = await request.form()
        raw_month = str(form.get("month") or form.get("period") or "").strip()
        if "dept_ids" in form:
            has_explicit_depts = True
            selected_dept_ids = _parse_dept_ids_param(form.get("dept_ids")) or []
        up_file = form.get("file")
        if up_file is not None and getattr(up_file, "filename", ""):
            tpl_filename = str(up_file.filename).strip()
            if not tpl_filename.lower().endswith(".docx"):
                return JSONResponse({"error": "月报母版仅支持 .docx 格式 Word 文件"}, status_code=400)
            tpl_bytes, size_err = await read_upload_bounded(up_file, label="月报母版 Word")
            if size_err is not None:
                return size_err
    else:
        try:
            body = await request.json()
        except Exception:
            body = {}
        if isinstance(body, dict):
            raw_month = str(body.get("month") or body.get("period") or "").strip()
            tpl_filename = str(body.get("template_filename") or "").strip()
            if "dept_ids" in body and body.get("dept_ids") is not None:
                has_explicit_depts = True
                selected_dept_ids = _parse_dept_ids_param(body.get("dept_ids")) or []
            raw_b64 = str(body.get("template_docx_b64") or "").strip()
            if raw_b64:
                tpl_bytes = base64.b64decode(raw_b64)

    if has_explicit_depts and not selected_dept_ids:
        return JSONResponse({"error": "请至少勾选一个参与本期月报的部门中心"}, status_code=400)

    month_key = raw_month or default_period_key("monthly")
    norm_month, v_err = validate_period_key("monthly", month_key)
    if v_err or not norm_month:
        return JSONResponse({"error": v_err or "月份格式须为 YYYY-MM"}, status_code=400)

    now_iso = _now_iso()
    org_snap = _org_map()
    insp_snap = set(_inspectors()) | {actor}
    dept_jobs: list[dict] = []
    preserved_edited_depts: list[str] = []
    with engine.begin() as conn:
        ensure_v25_schema(conn)
        if has_explicit_depts and selected_dept_ids is not None:
            enabled_ids = {
                int(x)
                for x in conn.execute(text("SELECT id FROM departments WHERE enabled = TRUE")).scalars().all()
            }
            valid_selected = [d for d in selected_dept_ids if d in enabled_ids]
            if not valid_selected:
                return JSONResponse({"error": "所选部门均未启用或不存在，请重新勾选有效部门中心"}, status_code=400)
            selected_dept_ids = valid_selected
        ensure_period_mreports(
            conn,
            "monthly",
            norm_month,
            actor=actor,
            dept_ids=selected_dept_ids if has_explicit_depts else None,
        )
        issue = conn.execute(
            text(
                "SELECT * FROM sup_mreport_issues"
                " WHERE month = :m AND (period_type = 'monthly' OR period_type IS NULL)"
                " ORDER BY id DESC LIMIT 1"
            ),
            {"m": norm_month},
        ).mappings().first()
        if not issue:
            return JSONResponse({"error": "初始化当月月报期次失败"}, status_code=500)

        has_inputs_tbl = sa.inspect(conn).has_table("sup_mreport_inputs")
        if has_explicit_depts and selected_dept_ids is not None:
            keep_set = set(selected_dept_ids)
            existing_rows = conn.execute(
                text(
                    "SELECT m.id, m.dept_id, m.status, m.updated_at, m.last_synced_at, m.collab_rev, d.name AS dept_name"
                    " FROM sup_mreports m JOIN departments d ON d.id = m.dept_id"
                    " WHERE m.issue_id = :iid"
                ),
                {"iid": int(issue["id"])},
            ).mappings().all()
            for er in existing_rows:
                if int(er["dept_id"]) in keep_set:
                    continue
                is_untouched = (
                    str(er.get("status") or "draft") == "draft"
                    and not er.get("updated_at")
                    and not er.get("last_synced_at")
                    and int(er.get("collab_rev") or 0) <= 1
                )
                if is_untouched:
                    if has_inputs_tbl:
                        conn.execute(text("DELETE FROM sup_mreport_inputs WHERE mreport_id = :id"), {"id": int(er["id"])})
                    conn.execute(text("DELETE FROM sup_mreports WHERE id = :id"), {"id": int(er["id"])})
                else:
                    preserved_edited_depts.append(str(er["dept_name"]))

        upd_sets = ["closed = FALSE", "closed_at = NULL", "closed_by = NULL", "initiated_by = :ib", "initiated_at = :ia"]
        upd_params: dict[str, Any] = {"ib": actor, "ia": now_iso, "id": int(issue["id"])}
        if tpl_bytes is not None:
            upd_sets.append("template_docx_b64 = :tb64")
            upd_sets.append("template_filename = :tfn")
            upd_params["tb64"] = base64.b64encode(tpl_bytes).decode("ascii")
            upd_params["tfn"] = tpl_filename or f"{norm_month}月度工作汇报母版.docx"
        conn.execute(
            text(f"UPDATE sup_mreport_issues SET {', '.join(upd_sets)} WHERE id = :id"),
            upd_params,
        )
        fresh_issue = dict(
            conn.execute(
                text("SELECT * FROM sup_mreport_issues WHERE id = :id"), {"id": int(issue["id"])}
            ).mappings().first()
        )
        mr_rows = conn.execute(
            text(
                "SELECT m.*, d.name AS dept_name"
                " FROM sup_mreports m JOIN departments d ON d.id = m.dept_id"
                " WHERE m.issue_id = :iid AND d.enabled = TRUE ORDER BY m.id ASC"
            ),
            {"iid": int(issue["id"])},
        ).mappings().all()
        for mr in mr_rows:
            mr_d = dict(mr)
            mr_d["month"] = norm_month
            docx_b = _render_mreport_docx_bytes(conn, mr_d, fresh_issue, mr_d["dept_name"])
            acl = _build_dept_mreport_acl(
                conn,
                int(mr_d["dept_id"]),
                org=org_snap,
                inspectors=insp_snap,
                extra_editors={actor},
            )
            dept_jobs.append(
                {
                    "report_id": int(mr_d["id"]),
                    "dept_name": mr_d["dept_name"],
                    "existing_collab_id": str(mr_d.get("collab_id") or "").strip(),
                    "title": f"{norm_month} {mr_d['dept_name']}月度工作汇报.docx",
                    "docx_bytes": docx_b,
                    "acl": acl,
                }
            )

    collab_available = True
    notice = ""
    rooms_created = 0
    for job in dept_jobs:
        if job["existing_collab_id"]:
            r_upd = await asyncio.to_thread(
                update_collab_acl,
                job["existing_collab_id"],
                acl=job["acl"],
                locked=False,
            )
            if r_upd.get("ok"):
                continue
            if not r_upd.get("collab_available"):
                collab_available = False
                continue
            if not r_upd.get("room_missing"):
                # 非 404 瞬时错误（如 500/429）严禁新建空白房覆盖已有协同内容
                logger.warning("initiate update_collab_acl transient failure for %s: %s", job["existing_collab_id"], r_upd)
                continue
        res = await asyncio.to_thread(
            create_collab_room,
            title=job["title"],
            docx_bytes=job["docx_bytes"],
            acl=job["acl"],
            source_ref=f"mreport:{job['report_id']}",
            owner_username=actor,
        )
        if not res.get("collab_available"):
            collab_available = False
            notice = str(res.get("notice") or "")
            break
        cid = str(res.get("collab_id") or "")
        if cid:
            rooms_created += 1
            with engine.begin() as conn:
                conn.execute(
                    text("UPDATE sup_mreports SET collab_id = :cid, collab_rev = :rev WHERE id = :id"),
                    {"cid": cid, "rev": int(res.get("rev") or 1), "id": job["report_id"]},
                )

    return {
        "ok": True,
        "month": norm_month,
        "template_filename": tpl_filename or str(fresh_issue.get("template_filename") or ""),
        "dept_count": len(dept_jobs),
        "rooms_created": rooms_created,
        "collab_available": collab_available,
        "preserved_edited_depts": preserved_edited_depts,
        "notice": notice,
    }


async def sup_mreport_update_participants(request: Request):
    """督办专责调整已发起期次的参与部门清单（增量补建新选部门，移除未编辑的取消部门，保护已填写内容）。"""
    actor, err = _require_inspector(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        return JSONResponse({"error": "请求体须为 JSON 对象"}, status_code=400)

    from app.mreports import default_period_key, ensure_period_mreports, validate_period_key

    raw_month = str(body.get("month") or body.get("period") or "").strip() or default_period_key("monthly")
    norm_month, v_err = validate_period_key("monthly", raw_month)
    if v_err or not norm_month:
        return JSONResponse({"error": v_err or "月份格式须为 YYYY-MM"}, status_code=400)

    selected_dept_ids = _parse_dept_ids_param(body.get("dept_ids"))
    if not selected_dept_ids:
        return JSONResponse({"error": "请至少保留一个参与本期月报的部门中心"}, status_code=400)
    keep_set = set(selected_dept_ids)

    org_snap = _org_map()
    insp_snap = set(_inspectors()) | {actor}
    removed_count = 0
    skipped_edited_depts: list[str] = []
    added_jobs: list[dict] = []

    with engine.begin() as conn:
        ensure_v25_schema(conn)
        enabled_ids = {
            int(x)
            for x in conn.execute(text("SELECT id FROM departments WHERE enabled = TRUE")).scalars().all()
        }
        valid_selected = [d for d in selected_dept_ids if d in enabled_ids]
        if not valid_selected:
            return JSONResponse({"error": "所选部门均未启用或不存在，请至少勾选一个有效部门中心"}, status_code=400)
        selected_dept_ids = valid_selected
        keep_set = set(selected_dept_ids)

        issue = conn.execute(
            text(
                "SELECT * FROM sup_mreport_issues"
                " WHERE month = :m AND (period_type = 'monthly' OR period_type IS NULL)"
                " ORDER BY id DESC LIMIT 1"
            ),
            {"m": norm_month},
        ).mappings().first()
        if not issue:
            return JSONResponse({"error": f"{norm_month} 月报尚未发起，请先点击「发起本月月报」"}, status_code=404)
        if bool(issue.get("closed")):
            return JSONResponse({"error": "本期月报已关闭收集，请先重新开启收集后再调整参与部门"}, status_code=409)

        has_inputs_tbl = sa.inspect(conn).has_table("sup_mreport_inputs")
        existing_before = {
            int(r["dept_id"]): dict(r)
            for r in conn.execute(
                text(
                    "SELECT m.id, m.dept_id, m.status, m.updated_at, m.last_synced_at, m.collab_rev, d.name AS dept_name"
                    " FROM sup_mreports m JOIN departments d ON d.id = m.dept_id"
                    " WHERE m.issue_id = :iid"
                ),
                {"iid": int(issue["id"])},
            ).mappings().all()
        }

        for did, er in existing_before.items():
            if did in keep_set:
                continue
            is_untouched = (
                str(er.get("status") or "draft") == "draft"
                and not er.get("updated_at")
                and not er.get("last_synced_at")
                and int(er.get("collab_rev") or 0) <= 1
            )
            if is_untouched:
                if has_inputs_tbl:
                    conn.execute(text("DELETE FROM sup_mreport_inputs WHERE mreport_id = :id"), {"id": int(er["id"])})
                conn.execute(text("DELETE FROM sup_mreports WHERE id = :id"), {"id": int(er["id"])})
                removed_count += 1
            else:
                skipped_edited_depts.append(str(er["dept_name"]))

        ensure_period_mreports(conn, "monthly", norm_month, actor=actor, dept_ids=selected_dept_ids)
        fresh_issue = dict(issue)
        mr_rows = conn.execute(
            text(
                "SELECT m.*, d.name AS dept_name"
                " FROM sup_mreports m JOIN departments d ON d.id = m.dept_id"
                " WHERE m.issue_id = :iid AND d.enabled = TRUE ORDER BY m.id ASC"
            ),
            {"iid": int(issue["id"])},
        ).mappings().all()
        total_now = len(mr_rows)
        for mr in mr_rows:
            if int(mr["dept_id"]) in existing_before:
                continue
            mr_d = dict(mr)
            mr_d["month"] = norm_month
            docx_b = _render_mreport_docx_bytes(conn, mr_d, fresh_issue, mr_d["dept_name"])
            acl = _build_dept_mreport_acl(
                conn,
                int(mr_d["dept_id"]),
                org=org_snap,
                inspectors=insp_snap,
                extra_editors={actor},
            )
            added_jobs.append(
                {
                    "report_id": int(mr_d["id"]),
                    "title": f"{norm_month} {mr_d['dept_name']}月度工作汇报.docx",
                    "docx_bytes": docx_b,
                    "acl": acl,
                }
            )

    for job in added_jobs:
        res = await asyncio.to_thread(
            create_collab_room,
            title=job["title"],
            docx_bytes=job["docx_bytes"],
            acl=job["acl"],
            source_ref=f"mreport:{job['report_id']}",
            owner_username=actor,
        )
        if not res.get("collab_available"):
            break
        cid = str(res.get("collab_id") or "")
        if cid:
            with engine.begin() as conn:
                conn.execute(
                    text("UPDATE sup_mreports SET collab_id = :cid, collab_rev = :rev WHERE id = :id"),
                    {"cid": cid, "rev": int(res.get("rev") or 1), "id": job["report_id"]},
                )

    return {
        "ok": True,
        "month": norm_month,
        "added_count": len(added_jobs),
        "removed_count": removed_count,
        "skipped_edited_depts": skipped_edited_depts,
        "dept_count": total_now,
    }


async def sup_mreport_close_period(request: Request):
    """督办专责手动关闭（锁只读 + 终次回写台账）或重开当月月报收集。"""
    actor, err = _require_inspector(request)
    if err:
        return err
    body = await request.json()
    if not isinstance(body, dict):
        return JSONResponse({"error": "请求体须为 JSON 对象"}, status_code=400)
    from app.mreports import default_period_key, validate_period_key

    raw_month = str(body.get("month") or body.get("period") or "").strip() or default_period_key("monthly")
    norm_month, v_err = validate_period_key("monthly", raw_month)
    if v_err or not norm_month:
        return JSONResponse({"error": v_err or "月份格式须为 YYYY-MM"}, status_code=400)
    closed_flag = bool(body.get("closed", True))
    now_iso = _now_iso()

    collab_targets: list[dict] = []
    with engine.connect() as conn:
        issue_pre = conn.execute(
            text(
                "SELECT * FROM sup_mreport_issues"
                " WHERE month = :m AND (period_type = 'monthly' OR period_type IS NULL)"
                " ORDER BY id DESC LIMIT 1"
            ),
            {"m": norm_month},
        ).mappings().first()
        if not issue_pre:
            return JSONResponse({"error": f"未找到 {norm_month} 月报期次"}, status_code=404)
        issue_id = int(issue_pre["id"])
        if closed_flag:
            pre_mrs = conn.execute(
                text("SELECT id, dept_id, collab_id, collab_rev, sections, tables FROM sup_mreports WHERE issue_id = :iid"),
                {"iid": issue_id},
            ).mappings().all()
            for r in pre_mrs:
                cid = str(r.get("collab_id") or "").strip()
                if cid:
                    collab_targets.append(dict(r))

    # 封期前先脱离事务从底座 Univer 协同房拉取最新 Word 并解析正文/附表更新
    pulled_updates: dict[int, tuple[dict, list, int]] = {}
    if closed_flag and collab_targets:
        from app.mreport_docx_tpl import normalize_task_match_key, parse_filled_department_docx

        for tgt in collab_targets:
            cid = str(tgt.get("collab_id") or "").strip()
            raw_docx, new_rev, avail = await asyncio.to_thread(export_collab_docx, cid)
            if not (avail and raw_docx):
                continue
            secs_cur = _jload_dict(tgt.get("sections"))
            tabs_cur = _jload_list(tgt.get("tables"))
            try:
                parsed = parse_filled_department_docx(raw_docx, list(secs_cur.keys()))
                upd_secs = (parsed or {}).get("sections") or {}
                for sk, sv in upd_secs.items():
                    if sv:
                        secs_cur[sk] = sv
                upd_map = (parsed or {}).get("progress_by_col3") or {}
                if upd_map:
                    for tb in tabs_cur:
                        for row in tb.get("rows") or []:
                            t_key = normalize_task_match_key(str(row.get("col3") or row.get("任务内容") or "").strip())
                            if t_key and t_key in upd_map and upd_map[t_key]:
                                row["col5"] = upd_map[t_key]
                                row["工作进展"] = upd_map[t_key]
                pulled_updates[int(tgt["id"])] = (secs_cur, tabs_cur, max(int(tgt.get("collab_rev") or 0), new_rev))
            except Exception as exc:
                logger.warning("close_period collab docx parse failed for report_id=%s: %s", tgt["id"], exc)

    collab_ids: list[str] = []
    synced_total = 0
    unmatched_all: list[dict] = []

    with engine.begin() as conn:
        ensure_v25_schema(conn)
        conn.execute(
            text(
                "UPDATE sup_mreport_issues SET closed = :cl, closed_at = :cat, closed_by = :cby"
                " WHERE id = :id"
            ),
            {
                "cl": closed_flag,
                "cat": now_iso if closed_flag else None,
                "cby": actor if closed_flag else None,
                "id": issue_id,
            },
        )
        mr_rows = conn.execute(
            text("SELECT * FROM sup_mreports WHERE issue_id = :iid"),
            {"iid": issue_id},
        ).mappings().all()
        for mr in mr_rows:
            rid = int(mr["id"])
            cid = str(mr.get("collab_id") or "").strip()
            if cid:
                collab_ids.append(cid)
            if closed_flag:
                tabs_for_sync = _jload_list(mr.get("tables"))
                if rid in pulled_updates:
                    new_secs, new_tabs, new_rev = pulled_updates[rid]
                    tabs_for_sync = new_tabs
                    conn.execute(
                        text("UPDATE sup_mreports SET sections = :s, tables = :t, collab_rev = :r WHERE id = :id"),
                        {
                            "s": json.dumps(new_secs, ensure_ascii=False),
                            "t": json.dumps(new_tabs, ensure_ascii=False),
                            "r": new_rev,
                            "id": rid,
                        },
                    )
                sync_res = sync_mreport_tables_to_tasks_in_tx(
                    conn,
                    report_id=rid,
                    dept_id=int(mr["dept_id"]),
                    tables=tabs_for_sync,
                    actor=actor,
                )
                synced_total += int(sync_res["synced_count"])
                unmatched_all.extend(sync_res["unmatched_rows"])

    locked_rooms = 0
    for cid in collab_ids:
        r_acl = await asyncio.to_thread(update_collab_acl, cid, locked=closed_flag)
        if r_acl.get("ok"):
            locked_rooms += 1

    return {
        "ok": True,
        "month": norm_month,
        "closed": closed_flag,
        "locked_rooms": locked_rooms,
        "synced_count": synced_total,
        "unmatched_rows": unmatched_all,
    }


async def sup_mreport_ensure_collab(report_id: int, request: Request):
    """按需为指定部门月报初始化或获取底座 Univer 协同房（每次打开同步最新授权名单防止越权/漏授权报错，房间缺失时自动重建；底座未启协同服务时透明降级）。"""
    actor, err = _require_browser(request)
    if err:
        return err

    from app.mreports import _mr_editable

    org_snap = _org_map()
    insp_snap = set(_inspectors())
    with engine.begin() as conn:
        ensure_v25_schema(conn)
        mr = conn.execute(
            text(
                "SELECT m.*, i.month, i.closed, i.template_docx_b64, d.name AS dept_name"
                " FROM sup_mreports m"
                " JOIN sup_mreport_issues i ON i.id = m.issue_id"
                " JOIN departments d ON d.id = m.dept_id"
                " WHERE m.id = :id"
            ),
            {"id": report_id},
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "月报不存在"}, status_code=404)
        mr_d = dict(mr)
        if not _mr_editable(request, mr_d):
            return JSONResponse({"error": "无权操作该部门月报协同房间"}, status_code=403)
        existing_cid = str(mr_d.get("collab_id") or "").strip()
        is_closed = bool(mr_d.get("closed"))
        acl = _build_dept_mreport_acl(
            conn,
            int(mr_d["dept_id"]),
            org=org_snap,
            inspectors=insp_snap,
            extra_editors={actor},
        )
        issue_stub = {"month": mr_d["month"], "template_docx_b64": mr_d.get("template_docx_b64")}
        docx_bytes: bytes | None = None
        title = f"{mr_d['month']} {mr_d['dept_name']}月度工作汇报.docx"
        if not existing_cid and not is_closed:
            docx_bytes = _render_mreport_docx_bytes(conn, mr_d, issue_stub, mr_d["dept_name"])

    if existing_cid:
        r_acl = await asyncio.to_thread(
            update_collab_acl,
            existing_cid,
            acl=acl,
            locked=is_closed,
        )
        if r_acl.get("ok"):
            return {
                "ok": True,
                "collab_available": True,
                "collab_id": existing_cid,
                "collab_rev": int(r_acl.get("rev") or mr_d.get("collab_rev") or 1),
                "locked": is_closed,
                "notice": "",
            }
        if not r_acl.get("collab_available"):
            return {
                "ok": True,
                "collab_available": False,
                "collab_id": "",
                "collab_rev": 0,
                "locked": is_closed,
                "notice": "当前平台底座多人实时协同服务暂不可用，已自动切换为结构化表单直编模式",
            }
        if not r_acl.get("room_missing") or is_closed:
            return {
                "ok": True,
                "collab_available": False,
                "collab_id": "",
                "collab_rev": 0,
                "locked": is_closed,
                "notice": f"同步协同文档授权名单失败（HTTP {r_acl.get('status') or '未知'}），已暂用结构化表单模式",
            }
        # 底座原协同房间已丢失且本期未封期：自动按当前最新内容自愈重建
        with engine.connect() as conn:
            docx_bytes = _render_mreport_docx_bytes(conn, mr_d, issue_stub, mr_d["dept_name"])

    if is_closed:
        return {
            "ok": True,
            "collab_available": False,
            "collab_id": "",
            "collab_rev": 0,
            "locked": True,
            "notice": "本期月报已关闭收集并锁定为只读，不再新建在线协同房间",
        }

    res = await asyncio.to_thread(
        create_collab_room,
        title=title,
        docx_bytes=docx_bytes or b"",
        acl=acl,
        source_ref=f"mreport:{report_id}",
        owner_username=actor,
    )
    if res.get("collab_available") and res.get("collab_id"):
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE sup_mreports SET collab_id = :cid, collab_rev = :rev WHERE id = :id"),
                {"cid": res["collab_id"], "rev": int(res.get("rev") or 1), "id": report_id},
            )
    return {
        "ok": True,
        "collab_available": bool(res.get("collab_available")),
        "collab_id": str(res.get("collab_id") or ""),
        "collab_rev": int(res.get("rev") or 0),
        "locked": is_closed,
        "notice": str(res.get("notice") or ""),
    }


async def sup_mreport_sync_tasks(report_id: int, request: Request):
    """手动/自动触发月报附表进展回写督办台账（严格校验部门编辑权与封期只读；优先从底座协同文档拉取最新内容）。"""
    actor, err = _require_browser(request)
    if err:
        return err

    from app.mreports import _mr_editable

    with engine.begin() as conn:
        ensure_v25_schema(conn)
        mr = conn.execute(
            text(
                "SELECT m.*, i.closed FROM sup_mreports m"
                " JOIN sup_mreport_issues i ON i.id = m.issue_id"
                " WHERE m.id = :id"
            ),
            {"id": report_id},
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "月报不存在"}, status_code=404)
        mr_d = dict(mr)
        if not _mr_editable(request, mr_d):
            return JSONResponse({"error": "无权回写该部门月报台账"}, status_code=403)
        if bool(mr_d.get("closed")):
            return JSONResponse({"error": "本期月报收集已关闭并锁定为只读，无法回写督办台账"}, status_code=409)

    tables_to_sync = _jload_list(mr_d.get("tables"))
    cid = str(mr_d.get("collab_id") or "").strip()
    collab_rev = int(mr_d.get("collab_rev") or 0)
    if cid:
        raw_docx, new_rev, avail = await asyncio.to_thread(export_collab_docx, cid)
        if avail and raw_docx:
            from app.mreport_docx_tpl import normalize_task_match_key, parse_filled_department_docx

            try:
                sec_keys = list(_jload_dict(mr_d.get("sections")).keys())
                parsed = parse_filled_department_docx(raw_docx, sec_keys)
                upd_map = (parsed or {}).get("progress_by_col3") or {}
                if upd_map:
                    for tb in tables_to_sync:
                        for row in tb.get("rows") or []:
                            t_key = normalize_task_match_key(str(row.get("col3") or row.get("任务内容") or "").strip())
                            if t_key and t_key in upd_map and upd_map[t_key]:
                                row["col5"] = upd_map[t_key]
                                row["工作进展"] = upd_map[t_key]
                collab_rev = max(collab_rev, new_rev)
            except Exception as exc:
                logger.warning("sup_mreport_sync_tasks collab docx parse failed for report_id=%s: %s", report_id, exc)
                return JSONResponse(
                    {"error": f"解析在线协同文档附表失败（{exc}），请检查附表结构是否完整后重试"},
                    status_code=422,
                )

    with engine.begin() as conn:
        res = sync_mreport_tables_to_tasks_in_tx(
            conn,
            report_id=report_id,
            dept_id=int(mr_d["dept_id"]),
            tables=tables_to_sync,
            actor=actor,
        )
        now_sync = _now_iso()
        mr_upd_sets = [
            "status = CASE WHEN status = 'draft' THEN 'editing' ELSE status END",
            "updated_by = :ub",
            "updated_at = :ua",
        ]
        mr_upd_params: dict[str, Any] = {"ub": actor, "ua": now_sync, "id": report_id}
        if collab_rev:
            mr_upd_sets.extend(["collab_rev = :rev", "tables = :tb"])
            mr_upd_params["rev"] = collab_rev
            mr_upd_params["tb"] = json.dumps(tables_to_sync, ensure_ascii=False)
        conn.execute(
            text(f"UPDATE sup_mreports SET {', '.join(mr_upd_sets)} WHERE id = :id"),
            mr_upd_params,
        )
    return {"ok": True, **res}


async def sup_mreport_save_to_library(report_id: int, request: Request):
    """将当前月报 Word 另存到当前登录人的个人资料库（严格校验月报可见权限；优先调用底座协同文档 save-to-library）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    folder_path = str((body or {}).get("folder_path") or "月报归档").strip()

    from app.mreports import _check_company_readonly_view, _mr_visible_scope

    with engine.begin() as conn:
        ensure_v25_schema(conn)
        mr = conn.execute(
            text(
                "SELECT m.*, i.month, d.name AS dept_name"
                " FROM sup_mreports m"
                " JOIN sup_mreport_issues i ON i.id = m.issue_id"
                " JOIN departments d ON d.id = m.dept_id"
                " WHERE m.id = :id"
            ),
            {"id": report_id},
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "月报不存在"}, status_code=404)
        see_all, my_depts = _mr_visible_scope(actor)
        has_ro_company = _check_company_readonly_view(conn, actor)
        if not (see_all or has_ro_company or int(mr["dept_id"]) in my_depts):
            return JSONResponse({"error": "无权将该部门月报另存至个人资料库"}, status_code=403)
        cid = str(mr.get("collab_id") or "").strip()
        fname = str((body or {}).get("filename") or f"{mr['month']}-{mr['dept_name']}-月度工作汇报.docx").strip()

    res = await asyncio.to_thread(
        save_collab_to_library,
        cid,
        username=actor,
        filename=fname,
        folder_path=folder_path,
    )
    if not res.get("ok"):
        return JSONResponse(
            {"error": res.get("error") or "另存到个人资料库失败", "collab_available": bool(res.get("collab_available"))},
            status_code=int(res.get("status") or 503),
        )
    return {"ok": True, "filename": fname, "folder_path": folder_path, **{k: v for k, v in res.items() if k != "ok"}}
