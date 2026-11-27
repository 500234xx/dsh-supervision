"""督办 2.0 周月报统一协同填报工具（一部门一模板、按固定任务编号拉取、主配自动分章分表、免锁直编与公文 Word 导出）。"""

import json
import re

import sqlalchemy as sa
from fastapi import Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.auth_org import (
    _identify,
    _is_admin,
    _is_inspector,
    _is_principal,
    _is_sup_admin,
    _my_dept_roles,
    _my_leader_depts,
    _my_supervisor_depts,
    _platform_directory,
    _require_browser,
    _require_inspector,
    _require_inspector_or_admin,
    _require_user,
    _user_member_depts,
)
from app.db import _jload_dict, _jload_list, _now_iso, engine


_MR_DEFAULT_TEMPLATE = {
    "sections": [
        "上月工作开展情况",
        "本月工作计划",
        "工作提醒",
        "存在问题及建议",
    ],
    "tables": [
        {
            "name": "一、本部门主办重点工作开展情况表",
            "role_kind": "resp",
            "columns": [
                "任务编号",
                "分类",
                "任务内容",
                "完成时限",
                "工作进展",
                "完成状态",
            ],
        },
        {
            "name": "二、本部门配合协同工作开展情况表",
            "role_kind": "coop",
            "columns": [
                "任务编号",
                "主办部门",
                "任务内容",
                "完成时限",
                "工作进展",
                "完成状态",
            ],
        },
    ],
}

_LINE_STATUS_ZH = {
    "pending_assign": "待指派",
    "pending_plan": "待填方案",
    "pending_accept": "方案审批中",
    "branch_approved": "待终审",
    "active": "推进中",
    "line_completed": "本部门已结项",
    "archived": "已归档",
}


def _mr_template_cfg(conn, template_id: int | None) -> dict:
    if template_id:
        row = conn.execute(
            text("SELECT config FROM sup_mreport_templates WHERE id = :i"),
            {"i": template_id},
        ).mappings().first()
        if row:
            return _jload_dict(row["config"]) or _MR_DEFAULT_TEMPLATE
    return _MR_DEFAULT_TEMPLATE


def get_dept_mreport_branches(conn, dept_id: int, month: str = "") -> list[dict]:
    """按固定任务编号（code）拉取本部门全部主办与配合支线（含未纳入驾驶舱统计的一般任务）。"""
    sql = (
        "SELECT d.kind AS line_kind, d.line_status, d.standard AS line_standard,"
        " d.deadline AS line_deadline, d.progress_pct AS line_pct,"
        " d.progress_note AS line_note, d.report_status AS line_rep_status,"
        " t.id AS task_id, t.code, t.title, t.category_id,"
        " t.l1_name, t.l2_name, t.l3_name, t.assign_date, t.deadline,"
        " t.status AS task_status, t.stage, t.included, c.name AS category_name"
        " FROM sup_task_depts d"
        " JOIN sup_tasks t ON t.id = d.task_id"
        " JOIN sup_categories c ON c.id = t.category_id"
        " WHERE d.dept_id = :d"
    )
    params: dict = {"d": dept_id}
    if month:
        sql += (
            " AND (t.stage != 'archived' OR SUBSTR(COALESCE(t.archived_at, ''), 1, 7) = :m"
            "  OR EXISTS ("
            "    SELECT 1 FROM sup_reports r WHERE r.task_id = t.id AND r.dept_id = :d"
            "    AND SUBSTR(COALESCE(r.submitted_at, ''), 1, 7) = :m"
            "  ))"
        )
        params["m"] = month
    else:
        sql += " AND t.stage != 'archived'"
    sql += " ORDER BY CASE WHEN d.kind = 'resp' THEN 0 ELSE 1 END, t.l1_name, t.l2_name, t.id"

    rows = conn.execute(text(sql), params).mappings().all()
    resp_dept_names: dict[int, list[str]] = {}
    for rr in conn.execute(
        text(
            "SELECT l.task_id, dp.name FROM sup_task_depts l"
            " JOIN departments dp ON dp.id = l.dept_id"
            " WHERE l.kind = 'resp' ORDER BY l.id"
        )
    ).all():
        resp_dept_names.setdefault(rr.task_id, []).append(rr.name)

    out = []
    for r in rows:
        latest_rep = conn.execute(
            text(
                "SELECT report_status, progress_note, progress_pct, submitted_at"
                " FROM sup_reports WHERE task_id = :t AND dept_id = :d"
                " AND submitted_at IS NOT NULL ORDER BY id DESC LIMIT 1"
            ),
            {"t": r["task_id"], "d": dept_id},
        ).mappings().first()
        note = (
            (latest_rep["progress_note"] if latest_rep else "")
            or r["line_note"]
            or ""
        )
        pct = (
            latest_rep["progress_pct"]
            if latest_rep and latest_rep["progress_pct"] is not None
            else r["line_pct"]
        )
        st = (
            "已完成"
            if r["line_status"] in ("line_completed", "archived")
            else (
                (latest_rep["report_status"] if latest_rep else "")
                or r["line_rep_status"]
                or _LINE_STATUS_ZH.get(r["line_status"], "推进中")
            )
        )
        cls_label = "/".join(
            x for x in (r["l1_name"], r["l2_name"], r["l3_name"]) if x
        ) or r["category_name"]
        out.append(
            {
                "task_id": r["task_id"],
                "code": r["code"],
                "title": r["title"],
                "category_id": r["category_id"],
                "category_name": r["category_name"],
                "l1_name": r["l1_name"] or "综合重点工作",
                "l2_name": r["l2_name"] or "常规推进",
                "l3_name": r["l3_name"] or "",
                "classify_label": cls_label,
                "line_kind": r["line_kind"],
                "line_status": r["line_status"],
                "resp_dept_label": "、".join(resp_dept_names.get(r["task_id"]) or []),
                "deadline": r["line_deadline"] or r["deadline"] or "",
                "progress_note": note,
                "progress_pct": pct,
                "status_label": st,
                "included": bool(r["included"]),
            }
        )
    return out


def _mr_fill_tables(conn, cfg: dict, dept_id: int, month: str, dept_name: str, prev_tables: list | None = None) -> list[dict]:
    """按固定任务编号生成主办与配合分章附表（保留用户在附表上已保存的手工修改列值，不覆盖已存编辑）。"""
    branches = get_dept_mreport_branches(conn, dept_id, month)
    prev_rows_by_key: dict[tuple[str, str], dict] = {}
    for pt in prev_tables or []:
        rk = pt.get("role_kind") or ("coop" if "配合" in (pt.get("name") or "") else "resp")
        for pr in pt.get("rows") or []:
            if not isinstance(pr, dict):
                continue
            cd = str(pr.get("任务编号") or pr.get("_code") or "").strip()
            if cd:
                prev_rows_by_key[(rk, cd)] = dict(pr)

    tpl_tables = cfg.get("tables") or _MR_DEFAULT_TEMPLATE["tables"]
    out = []
    for tb in tpl_tables:
        t_name = tb.get("name") or "工作开展情况表"
        rk = tb.get("role_kind") or tb.get("kind")
        if rk not in ("resp", "coop"):
            rk = "coop" if "配合" in t_name else "resp"
        tcols = [
            ("分类" if c == "一二级分类" else c)
            for c in (tb.get("columns") or _MR_DEFAULT_TEMPLATE["tables"][0]["columns"])
        ]
        cats_filter = tb.get("categories") or []

        rows = []
        for b in branches:
            if b["line_kind"] != rk:
                continue
            if cats_filter and b["category_id"] not in cats_filter:
                continue
            saved_row = prev_rows_by_key.get((rk, b["code"])) or {}
            saved_prog = str(saved_row.get("工作进展") or saved_row.get("配合进展") or "").strip()
            prog_txt = saved_prog or b["progress_note"]
            if not saved_prog:
                if b["progress_pct"] is not None and prog_txt and f"{int(b['progress_pct'])}%" not in prog_txt:
                    prog_txt = f"{prog_txt}（{int(b['progress_pct'])}%）"
                elif b["progress_pct"] is not None and not prog_txt:
                    prog_txt = f"形象进度 {int(b['progress_pct'])}%"

            live_dict = {
                "_code": b["code"],
                "任务编号": b["code"],
                "分类": b["classify_label"],
                "一二级分类": b["classify_label"],
                "Ⅰ级分类": b["l1_name"],
                "Ⅱ级分类": b["l2_name"],
                "Ⅲ级分类": b["l3_name"],
                "类别": b["category_name"],
                "任务内容": b["title"],
                "责任部门": dept_name if rk == "resp" else b["resp_dept_label"],
                "主办部门": b["resp_dept_label"] or dept_name,
                "完成时限": b["deadline"],
                "工作进展": prog_txt,
                "配合进展": prog_txt,
                "完成状态": b["status_label"],
                "本线状态": b["status_label"],
            }
            merged_cells = {}
            for c in tcols:
                if c in ("任务编号", "_code"):
                    merged_cells[c] = b["code"]
                elif c in saved_row and str(saved_row[c] or "").strip() != "":
                    merged_cells[c] = saved_row[c]
                elif c == "分类" and str(saved_row.get("一二级分类") or "").strip() != "":
                    merged_cells[c] = saved_row["一二级分类"]
                else:
                    merged_cells[c] = live_dict.get(c, "")
            rows.append({"_code": b["code"], **merged_cells})

        group_cols = [c for c in ("分类", "一二级分类", "Ⅰ级分类", "主办部门") if c in tcols]
        out.append(
            {
                "name": t_name,
                "role_kind": rk,
                "kind": rk,
                "columns": tcols,
                "group_cols": group_cols,
                "rows": rows,
            }
        )
    return out


def _mr_stats_sentence(conn, dept_id: int, month: str) -> str:
    """平台直算首段统计句（主办与配合严格分账表述，绝不相加混充）。"""
    branches = get_dept_mreport_branches(conn, dept_id, month)
    resp = [b for b in branches if b["line_kind"] == "resp"]
    coop = [b for b in branches if b["line_kind"] == "coop"]
    r_done = sum(1 for b in resp if b["status_label"] == "已完成")
    r_lag = sum(1 for b in resp if b["status_label"] in ("滞后", "延期"))
    r_normal = max(0, len(resp) - r_done - r_lag)
    c_done = sum(1 for b in coop if b["status_label"] == "已完成")
    return (
        f"本期本部门共承担主办重点任务{len(resp)}项（已完成{r_done}项、正常推进{r_normal}项、滞后或延期{r_lag}项），"
        f"参与跨部门配合协同任务{len(coop)}项（已完成配合{c_done}项）。"
    )


_STATS_GUARD_RE = re.compile(
    r"^(?:本期本部门共承担主办重点任务\d+项[^。]*。|上月月度会布置\d+项[^。]*。)\n*"
)


def _mr_guard_stats(sections: dict, stats: str, first_sec: str | None) -> dict:
    out = dict(sections or {})
    if first_sec and first_sec in out:
        body = _STATS_GUARD_RE.sub("", str(out[first_sec] or ""))
        out[first_sec] = stats + ("\n" + body if body.strip() else "")
    return out


def _mr_editable(request: Request, mr) -> str | None:
    name, _ = _identify(request)
    if not name:
        return None
    if _is_inspector(name) or _is_sup_admin(name) or _is_admin(name):
        return name
    if (
        mr["dept_id"] in _my_dept_roles(name)
        or mr["dept_id"] in _user_member_depts(name)
        or mr["dept_id"] in _my_supervisor_depts(name)
    ):
        return name
    return None


def sup_mreport_templates(request: Request):
    _, err = _require_user(request)
    if err:
        return err
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT * FROM sup_mreport_templates ORDER BY id")
        ).mappings().all()
    return {
        "templates": [{**dict(r), "config": _jload_dict(r["config"])} for r in rows]
    }


def _mr_cfg_err(cfg) -> str | None:
    if (
        not isinstance(cfg, dict)
        or not isinstance(cfg.get("sections"), list)
        or not isinstance(cfg.get("tables"), list)
    ):
        return "模板配置须包含 sections 与 tables 列表"
    for t in cfg["tables"]:
        if (
            not isinstance(t, dict)
            or not t.get("name")
            or not isinstance(t.get("columns"), list)
            or not t["columns"]
        ):
            return "每张附表须配置表名与列名列表"
        if len(t["columns"]) > 6:
            return "公文导出每张附表最多支持 6 列"
    return None


async def sup_mreport_template_create(request: Request):
    actor, err = _require_inspector_or_admin(request)
    if err:
        return err
    body = await request.json()
    bad = _mr_cfg_err(body.get("config"))
    if bad:
        return JSONResponse({"error": bad}, status_code=400)
    tname = str(body.get("name") or "").strip()
    if not tname:
        return JSONResponse({"error": "模板名称不能为空"}, status_code=400)
    with engine.begin() as conn:
        tid = conn.execute(
            text(
                "INSERT INTO sup_mreport_templates (name, config, created_by, created_at)"
                " VALUES (:n, :c, :u, :now) RETURNING id"
            ),
            {"n": tname, "c": json.dumps(body["config"], ensure_ascii=False), "u": actor, "now": _now_iso()},
        ).scalar()
    return {"ok": True, "id": tid}


async def sup_mreport_template_update(template_id: int, request: Request):
    _, err = _require_inspector_or_admin(request)
    if err:
        return err
    body = await request.json()
    sets, params = [], {"i": template_id}
    if "name" in body:
        tname = str(body.get("name") or "").strip()
        if not tname:
            return JSONResponse({"error": "模板名称不能为空"}, status_code=400)
        sets.append("name = :n")
        params["n"] = tname
    if "config" in body:
        bad = _mr_cfg_err(body.get("config"))
        if bad:
            return JSONResponse({"error": bad}, status_code=400)
        sets.append("config = :c")
        params["c"] = json.dumps(body["config"], ensure_ascii=False)
    if "enabled" in body:
        sets.append("enabled = :e")
        params["e"] = bool(body.get("enabled"))
    if not sets:
        return JSONResponse({"error": "无可更新字段"}, status_code=400)
    with engine.begin() as conn:
        n = conn.execute(
            text(f"UPDATE sup_mreport_templates SET {', '.join(sets)} WHERE id = :i"),
            params,
        ).rowcount
    if not n:
        return JSONResponse({"error": "模板不存在"}, status_code=404)
    return {"ok": True}


async def sup_mreport_template_delete(template_id: int, request: Request):
    _, err = _require_inspector_or_admin(request)
    if err:
        return err
    with engine.begin() as conn:
        used = conn.execute(
            text("SELECT 1 FROM sup_mreport_issues WHERE template_id = :i LIMIT 1"),
            {"i": template_id},
        ).first()
        if used:
            conn.execute(
                text("UPDATE sup_mreport_templates SET enabled = false WHERE id = :i"),
                {"i": template_id},
            )
            return {"ok": True, "disabled": True}
        n = conn.execute(
            text("DELETE FROM sup_mreport_templates WHERE id = :i"),
            {"i": template_id},
        ).rowcount
    if not n:
        return JSONResponse({"error": "模板不存在"}, status_code=404)
    return {"ok": True}


async def sup_mreport_issue_create(request: Request):
    """督办专责发起某月周月报期次：一部门一份，自动关联任务编号生成主办/配合双附表与统计句。"""
    actor, err = _require_inspector(request)
    if err:
        return err
    body = await request.json()
    month = str(body.get("month") or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}", month):
        return JSONResponse({"error": "月份格式须为 YYYY-MM"}, status_code=400)

    now_iso = _now_iso()
    with engine.begin() as conn:
        tpl = body.get("template_id") or conn.execute(
            text("SELECT id FROM sup_mreport_templates WHERE enabled ORDER BY id LIMIT 1")
        ).scalar()
        if not tpl:
            tpl = conn.execute(
                text(
                    "INSERT INTO sup_mreport_templates (name, config, created_by, created_at)"
                    " VALUES ('标准主配分章月报模板', :c, :u, :now) RETURNING id"
                ),
                {"c": json.dumps(_MR_DEFAULT_TEMPLATE, ensure_ascii=False), "u": actor, "now": now_iso},
            ).scalar()
        cfg = _mr_template_cfg(conn, tpl)
        depts = conn.execute(
            text("SELECT id, name FROM departments WHERE enabled = true ORDER BY sort_no, id")
        ).mappings().all()
        existing_issue = conn.execute(
            text("SELECT id, template_id FROM sup_mreport_issues WHERE month = :m"),
            {"m": month},
        ).mappings().first()
        if existing_issue:
            issue_id = existing_issue["id"]
            cfg = _mr_template_cfg(conn, existing_issue["template_id"])
            have_depts = set(
                conn.execute(
                    text("SELECT dept_id FROM sup_mreports WHERE issue_id = :i"),
                    {"i": issue_id},
                ).scalars().all()
            )
            missing_depts = [d for d in depts if d["id"] not in have_depts]
            if not missing_depts:
                return JSONResponse(
                    {"error": f"{month} 期周月报已存在，请直接在列表中查阅或编辑"},
                    status_code=409,
                )
            depts_to_seed = missing_depts
        else:
            issue_id = conn.execute(
                text(
                    "INSERT INTO sup_mreport_issues (month, template_id, created_by, created_at)"
                    " VALUES (:m, :t, :u, :now) RETURNING id"
                ),
                {"m": month, "t": tpl, "u": actor, "now": now_iso},
            ).scalar()
            depts_to_seed = depts

        for d in depts_to_seed:
            tables = _mr_fill_tables(conn, cfg, d["id"], month, d["name"])
            secs = cfg.get("sections") or _MR_DEFAULT_TEMPLATE["sections"]
            sections = {s: "" for s in secs}
            if secs:
                sections[secs[0]] = _mr_stats_sentence(conn, d["id"], month)
            conn.execute(
                text(
                    "INSERT INTO sup_mreports (issue_id, dept_id, sections, tables, status, created_at)"
                    " VALUES (:i, :d, :s, :t, 'draft', :now)"
                ),
                {
                    "i": issue_id,
                    "d": d["id"],
                    "s": json.dumps(sections, ensure_ascii=False),
                    "t": json.dumps(tables, ensure_ascii=False),
                    "now": now_iso,
                },
            )
    return {"ok": True, "issue_id": issue_id}


def sup_mreports_list(request: Request):
    name, err = _require_user(request)
    if err:
        return err
    month = request.query_params.get("month")
    my_depts = (
        _my_dept_roles(name)
        | _user_member_depts(name)
        | _my_leader_depts(name)
        | _my_supervisor_depts(name)
    )
    see_all = _is_inspector(name) or _is_principal(name) or _is_sup_admin(name) or _is_admin(name)

    with engine.connect() as conn:
        sql = (
            "SELECT m.*, i.month, i.template_id, d.name AS dept_name"
            " FROM sup_mreports m"
            " JOIN sup_mreport_issues i ON i.id = m.issue_id"
            " JOIN departments d ON d.id = m.dept_id"
        )
        where = ["d.enabled = true"]
        params = {}
        if month:
            where.append("i.month = :m")
            params["m"] = month
        sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY i.month DESC, d.sort_no, m.dept_id"
        rows = conn.execute(text(sql), params).mappings().all()

        items = []
        for r in rows:
            if not (see_all or r["dept_id"] in my_depts):
                continue
            branches = get_dept_mreport_branches(conn, r["dept_id"], r["month"])
            resp_cnt = sum(1 for b in branches if b["line_kind"] == "resp")
            coop_cnt = sum(1 for b in branches if b["line_kind"] == "coop")
            items.append(
                {
                    **dict(r),
                    "version": int(r.get("version") or 1),
                    "updated_by": r.get("updated_by") or "",
                    "updated_at": str(r.get("updated_at") or ""),
                    "reject_reason": r.get("reject_reason") or "",
                    "resp_count": resp_cnt,
                    "coop_count": coop_cnt,
                    "task_count": resp_cnt + coop_cnt,
                }
            )
    return {"items": items}


def sup_mreport_detail(report_id: int, request: Request):
    """查询单部门周月报详情（纯只读：绝不在 GET 中覆盖已存 tables，同时动态合并新增任务行）。"""
    name, err = _require_user(request)
    if err:
        return err
    with engine.connect() as conn:
        mr = conn.execute(
            text(
                "SELECT m.*, i.month, i.template_id, d.name AS dept_name"
                " FROM sup_mreports m"
                " JOIN sup_mreport_issues i ON i.id = m.issue_id"
                " JOIN departments d ON d.id = m.dept_id"
                " WHERE m.id = :i"
            ),
            {"i": report_id},
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "月报不存在"}, status_code=404)
        my_depts = (
            _my_dept_roles(name)
            | _user_member_depts(name)
            | _my_leader_depts(name)
            | _my_supervisor_depts(name)
        )
        see_all = _is_inspector(name) or _is_principal(name) or _is_sup_admin(name) or _is_admin(name)
        if not (see_all or mr["dept_id"] in my_depts):
            return JSONResponse({"error": "无权查看该部门月报"}, status_code=404)

        cfg = _mr_template_cfg(conn, mr["template_id"])
        stored_tables = _jload_list(mr["tables"])
        if mr["status"] != "submitted":
            stored_tables = _mr_fill_tables(
                conn, cfg, mr["dept_id"], mr["month"], mr["dept_name"], prev_tables=stored_tables
            )
        stats = _mr_stats_sentence(conn, mr["dept_id"], mr["month"])
        secs_order = cfg.get("sections") or _MR_DEFAULT_TEMPLATE["sections"]
        sections = _mr_guard_stats(
            _jload_dict(mr["sections"]), stats, secs_order[0] if secs_order else None
        )
    return {
        **dict(mr),
        "version": int(mr.get("version") or 1),
        "updated_by": mr.get("updated_by") or "",
        "updated_at": str(mr.get("updated_at") or ""),
        "reject_reason": mr.get("reject_reason") or "",
        "sections": sections,
        "tables": stored_tables,
        "section_order": secs_order,
        "stats": stats,
    }


def _mr_user_display(username: str) -> str:
    if not username:
        return "其他协作者"
    pdir = _platform_directory() or {}
    for u in pdir.get("users") or []:
        if u.get("username") == username and u.get("real_name"):
            return str(u["real_name"])
    return username


def _check_mr_base_version(mr, raw_base_version) -> JSONResponse | None:
    if raw_base_version is None or raw_base_version == "":
        return None
    try:
        req_ver = int(raw_base_version)
    except (TypeError, ValueError):
        return JSONResponse({"error": "base_version 参数格式非法", "code": "bad_request"}, status_code=400)
    cur_ver = int(mr.get("version") or 1)
    if req_ver != cur_ver:
        upd_by = str(mr.get("updated_by") or "")
        upd_at = str(mr.get("updated_at") or "")
        who = _mr_user_display(upd_by)
        return JSONResponse(
            {
                "error": f"当前月报已由 {who} 保存了新版本（v{cur_ver}），请先加载最新内容后再继续提交修改",
                "code": "conflict",
                "current_version": cur_ver,
                "updated_by": upd_by,
                "updated_by_name": who,
                "updated_at": upd_at,
            },
            status_code=409,
        )
    return None


async def sup_mreport_save(report_id: int, request: Request):
    """乐观并发保护协同直编：保存各章节正文与主配分表进展（支持 base_version 冲突检测）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    sections = body.get("sections")
    tables = body.get("tables")
    if not isinstance(sections, dict) or not isinstance(tables, list):
        return JSONResponse({"error": "sections 与 tables 格式非法"}, status_code=400)
    now_iso = _now_iso()
    with engine.begin() as conn:
        mr_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_mreports")}
        mr = conn.execute(
            text(
                "SELECT m.*, i.month, i.template_id FROM sup_mreports m"
                " JOIN sup_mreport_issues i ON i.id = m.issue_id WHERE m.id = :i"
            ),
            {"i": report_id},
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "月报不存在"}, status_code=404)
        if not _mr_editable(request, mr):
            return JSONResponse({"error": "无权编辑该部门月报"}, status_code=403)
        if mr["status"] == "submitted":
            return JSONResponse({"error": "已提交归档的月报不可直接修改（需专责退回后修改）"}, status_code=409)
        conflict_resp = _check_mr_base_version(mr, body.get("base_version"))
        if conflict_resp is not None:
            return conflict_resp

        cfg = _mr_template_cfg(conn, mr["template_id"])
        secs_order = cfg.get("sections") or _MR_DEFAULT_TEMPLATE["sections"]
        stats = _mr_stats_sentence(conn, mr["dept_id"], mr["month"])
        guarded = _mr_guard_stats(
            sections, stats, secs_order[0] if secs_order else None
        )
        new_ver = int(mr.get("version") or 1) + 1
        sets = [
            "sections = :s",
            "tables = :t",
            "urged_at = NULL",
            "status = CASE WHEN status = 'draft' THEN 'editing' ELSE status END",
        ]
        params: dict = {
            "s": json.dumps(guarded, ensure_ascii=False),
            "t": json.dumps(tables, ensure_ascii=False),
            "i": report_id,
        }
        if "version" in mr_cols:
            sets.append("version = :ver")
            params["ver"] = new_ver
        if "updated_by" in mr_cols:
            sets.append("updated_by = :uby")
            params["uby"] = actor
        if "updated_at" in mr_cols:
            sets.append("updated_at = :uat")
            params["uat"] = now_iso
        conn.execute(text(f"UPDATE sup_mreports SET {', '.join(sets)} WHERE id = :i"), params)
    return {
        "ok": True,
        "version": new_ver,
        "updated_by": actor,
        "updated_at": now_iso,
        "sections": guarded,
        "stats": stats,
    }


async def sup_mreport_patch_sections(report_id: int, request: Request):
    """按章节增量更新月报正文（支持 base_version 乐观并发校验）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    patch_secs = body.get("sections")
    if not isinstance(patch_secs, dict):
        return JSONResponse({"error": "sections 必须为对象"}, status_code=400)
    now_iso = _now_iso()
    with engine.begin() as conn:
        mr_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_mreports")}
        mr = conn.execute(
            text(
                "SELECT m.*, i.month, i.template_id FROM sup_mreports m"
                " JOIN sup_mreport_issues i ON i.id = m.issue_id WHERE m.id = :i"
            ),
            {"i": report_id},
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "月报不存在"}, status_code=404)
        if not _mr_editable(request, mr):
            return JSONResponse({"error": "无权编辑该部门月报"}, status_code=403)
        if mr["status"] == "submitted":
            return JSONResponse({"error": "已提交归档的月报不可直接修改（需专责退回后修改）"}, status_code=409)
        conflict_resp = _check_mr_base_version(mr, body.get("base_version"))
        if conflict_resp is not None:
            return conflict_resp

        cfg = _mr_template_cfg(conn, mr["template_id"])
        secs_order = cfg.get("sections") or _MR_DEFAULT_TEMPLATE["sections"]
        stats = _mr_stats_sentence(conn, mr["dept_id"], mr["month"])
        merged_secs = {**_jload_dict(mr["sections"]), **patch_secs}
        guarded = _mr_guard_stats(
            merged_secs, stats, secs_order[0] if secs_order else None
        )
        new_ver = int(mr.get("version") or 1) + 1
        sets = [
            "sections = :s",
            "urged_at = NULL",
            "status = CASE WHEN status = 'draft' THEN 'editing' ELSE status END",
        ]
        params: dict = {
            "s": json.dumps(guarded, ensure_ascii=False),
            "i": report_id,
        }
        if "tables" in body and isinstance(body["tables"], list):
            sets.append("tables = :t")
            params["t"] = json.dumps(body["tables"], ensure_ascii=False)
        if "version" in mr_cols:
            sets.append("version = :ver")
            params["ver"] = new_ver
        if "updated_by" in mr_cols:
            sets.append("updated_by = :uby")
            params["uby"] = actor
        if "updated_at" in mr_cols:
            sets.append("updated_at = :uat")
            params["uat"] = now_iso
        conn.execute(text(f"UPDATE sup_mreports SET {', '.join(sets)} WHERE id = :i"), params)
    return {
        "ok": True,
        "version": new_ver,
        "updated_by": actor,
        "updated_at": now_iso,
        "sections": guarded,
        "stats": stats,
    }


async def sup_mreport_urge(report_id: int, request: Request):
    """督办专责催办单份未提交月报。"""
    _, err = _require_inspector(request)
    if err:
        return err
    with engine.begin() as conn:
        mr = conn.execute(
            text("SELECT * FROM sup_mreports WHERE id = :i"), {"i": report_id}
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "月报不存在"}, status_code=404)
        if mr["status"] == "submitted":
            return JSONResponse({"error": "该部门月报已提交，无需催办"}, status_code=409)
        conn.execute(
            text("UPDATE sup_mreports SET urged_at = :now WHERE id = :i"),
            {"now": _now_iso(), "i": report_id},
        )
    return {"ok": True}


async def sup_mreport_urge_batch(request: Request):
    """督办专责一键催办某期全部未交部门。"""
    _, err = _require_inspector(request)
    if err:
        return err
    body = await request.json()
    month = str(body.get("month") or "").strip()
    now_iso = _now_iso()
    with engine.begin() as conn:
        has_depts = sa.inspect(conn).has_table("departments")
        dept_clause = (
            " AND dept_id IN (SELECT id FROM departments WHERE enabled = true)"
            if has_depts
            else ""
        )
        if month:
            res = conn.execute(
                text(
                    "UPDATE sup_mreports SET urged_at = :now"
                    " WHERE issue_id IN (SELECT id FROM sup_mreport_issues WHERE month = :m)"
                    f" AND status != 'submitted'{dept_clause}"
                ),
                {"now": now_iso, "m": month},
            )
        else:
            res = conn.execute(
                text(
                    "UPDATE sup_mreports SET urged_at = :now"
                    f" WHERE status != 'submitted'{dept_clause}"
                ),
                {"now": now_iso},
            )
    cnt = int(res.rowcount or 0)
    return {"ok": True, "urged_count": cnt, "urged": cnt}


def _execute_mr_reject(conn, report_id: int, mr, actor: str, reason: str) -> dict:
    mr_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_mreports")}
    now_iso = _now_iso()
    new_ver = int(mr.get("version") or 1) + 1
    sets = ["status = 'rejected'", "submitted_at = NULL"]
    params: dict = {"i": report_id}
    if "reject_reason" in mr_cols:
        sets.append("reject_reason = :rr")
        params["rr"] = reason
    if "version" in mr_cols:
        sets.append("version = :ver")
        params["ver"] = new_ver
    if "updated_by" in mr_cols:
        sets.append("updated_by = :uby")
        params["uby"] = actor
    if "updated_at" in mr_cols:
        sets.append("updated_at = :uat")
        params["uat"] = now_iso
    conn.execute(text(f"UPDATE sup_mreports SET {', '.join(sets)} WHERE id = :i"), params)
    return {"ok": True, "status": "rejected", "reject_reason": reason, "version": new_ver}


async def sup_mreport_reject(report_id: int, request: Request):
    """督办专责退回月报重编（必填退回原因）。"""
    actor, err = _require_inspector(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    reason = str((body or {}).get("comment") or (body or {}).get("reason") or "").strip()
    if not reason:
        return JSONResponse({"error": "退回月报必须填写退回原因", "code": "bad_request"}, status_code=400)
    with engine.begin() as conn:
        mr = conn.execute(
            text("SELECT * FROM sup_mreports WHERE id = :i"), {"i": report_id}
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "月报不存在"}, status_code=404)
        return _execute_mr_reject(conn, report_id, mr, actor, reason)


async def sup_mreport_submit(report_id: int, request: Request):
    """部门负责人、部门管理员或督办专责确认提交月报；督办专责可退回重编。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    action = str(body.get("action") or "submit").strip()
    with engine.begin() as conn:
        mr = conn.execute(
            text("SELECT * FROM sup_mreports WHERE id = :i"), {"i": report_id}
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "月报不存在"}, status_code=404)
        if action == "reject":
            if not _is_inspector(actor):
                return JSONResponse({"error": "仅督办专责可退回月报"}, status_code=403)
            reason = str(body.get("comment") or body.get("reason") or "").strip()
            if not reason:
                return JSONResponse({"error": "退回月报必须填写退回原因", "code": "bad_request"}, status_code=400)
            return _execute_mr_reject(conn, report_id, mr, actor, reason)
        allowed_dept_submitter = bool(
            conn.execute(
                text(
                    "SELECT 1 FROM dept_roles"
                    " WHERE dept_id = :d AND role IN ('head', 'admin') AND username = :u LIMIT 1"
                ),
                {"d": mr["dept_id"], "u": actor},
            ).first()
        )
        if not (
            allowed_dept_submitter
            or _is_inspector(actor)
            or _is_sup_admin(actor)
            or _is_admin(actor)
        ):
            return JSONResponse({"error": "仅本部门负责人、部门管理员或督办专责可确认提交月报"}, status_code=403)
        mr_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_mreports")}
        now_iso = _now_iso()
        new_ver = int(mr.get("version") or 1) + 1
        sets = [
            "status = 'submitted'",
            "urged_at = NULL",
            "submitted_by = :u",
            "submitted_at = :now",
        ]
        params: dict = {"u": actor, "now": now_iso, "i": report_id}
        if "reject_reason" in mr_cols:
            sets.append("reject_reason = NULL")
        if "version" in mr_cols:
            sets.append("version = :ver")
            params["ver"] = new_ver
        if "updated_by" in mr_cols:
            sets.append("updated_by = :u")
        if "updated_at" in mr_cols:
            sets.append("updated_at = :now")
        conn.execute(text(f"UPDATE sup_mreports SET {', '.join(sets)} WHERE id = :i"), params)
    return {"ok": True}


def sup_mreport_export(report_id: int, request: Request):
    """一键导出标准公文格式 Word（.docx，含主办与配合分章附表）。"""
    name, err = _require_user(request)
    if err:
        return err
    with engine.connect() as conn:
        mr = conn.execute(
            text(
                "SELECT m.*, i.month, i.template_id, d.name AS dept_name"
                " FROM sup_mreports m"
                " JOIN sup_mreport_issues i ON i.id = m.issue_id"
                " JOIN departments d ON d.id = m.dept_id"
                " WHERE m.id = :i"
            ),
            {"i": report_id},
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "月报不存在"}, status_code=404)
        my_depts = (
            _my_dept_roles(name)
            | _user_member_depts(name)
            | _my_leader_depts(name)
            | _my_supervisor_depts(name)
        )
        see_all = _is_inspector(name) or _is_principal(name) or _is_sup_admin(name) or _is_admin(name)
        if not (see_all or mr["dept_id"] in my_depts):
            return JSONResponse({"error": "无权导出该部门月报"}, status_code=404)

        cfg = _mr_template_cfg(conn, mr["template_id"])
        secs_order = cfg.get("sections") or _MR_DEFAULT_TEMPLATE["sections"]
        raw_secs = _jload_dict(mr["sections"])
        tables = _jload_list(mr["tables"])
        if mr["status"] != "submitted":
            tables = _mr_fill_tables(
                conn, cfg, mr["dept_id"], mr["month"], mr["dept_name"], prev_tables=tables
            )
            stats = _mr_stats_sentence(conn, mr["dept_id"], mr["month"])
            raw_secs = _mr_guard_stats(
                raw_secs, stats, secs_order[0] if secs_order else None
            )
        sections = {s: raw_secs.get(s, "") for s in secs_order}

    from app.xexport import export_mreport_docx

    data = export_mreport_docx(f"{mr['dept_name']}{mr['month']}工作情况汇报", sections, tables)
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"content-disposition": f"attachment; filename=mreport-{mr['month']}-{report_id}.docx"},
    )
