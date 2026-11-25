"""督办场景周月报模板、发期、免锁直编、提交、计划转任务与 Word 导出。"""

import calendar as _cal
import datetime
import io
import json
import re
import urllib.parse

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
    _org_map,
    _require_browser,
    _require_inspector,
    _require_inspector_or_admin,
    _require_user,
    _user_member_depts,
)
from app.db import engine
from app.tasks_flow import _insert_task_rows


def sup_mreport_export(report_id: int, request: Request):
    """部门月报导出公文 Word：可编辑人（部门角色/专责）。"""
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
            return JSONResponse({"error": "not found"}, 404)
        if not (_is_inspector(name)
                or mr["dept_id"] in _my_dept_roles(name)):
            return JSONResponse({"error": "not found"}, 404)
        sections = json.loads(mr["sections"] or "{}")
        tables = json.loads(mr["tables"] or "[]")
        tpl = conn.execute(
            text(
                "SELECT config FROM sup_mreport_templates"
                " WHERE id = :t"
            ),
            {"t": mr["template_id"]},
        ).scalar()
        # 未填章节也按模板顺序占位导出
        names = (json.loads(tpl or "{}").get("sections")
                 or list(sections))
        sections = {n: sections.get(n, "") for n in names}
    from app.xexport import export_mreport_docx

    data = export_mreport_docx(
        f"{mr['dept_name']}{mr['month']}月报", sections, tables)
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument"
                   ".wordprocessingml.document",
        headers={"content-disposition":
                 f"attachment; filename=mreport-{report_id}.docx"},
    )


_MR_DEFAULT_TEMPLATE = {
    "sections": ["上月工作开展情况", "本月工作计划",
                 "工作提醒", "存在问题及建议"],
    "tables": [
        {
            "name": "年度重点工作开展情况表",
            "categories": ["NDMB", "A1388", "A235"],
            "columns": ["任务名称", "分项指标", "任务内容",
                        "责任部门", "工作进展"],
        },
        {
            "name": "上月月度会及临时工作表",
            "categories": ["ZYH", "LDZS", "YDMB"],
            "columns": ["任务内容", "责任部门", "工作进展", "完成状态"],
        },
    ],
}


def _mr_template_cfg(conn, template_id) -> dict:
    row = conn.execute(
        text("SELECT config FROM sup_mreport_templates"
             " WHERE id = :i"),
        {"i": template_id},
    ).mappings().first()
    return json.loads(row["config"]) if row         else _MR_DEFAULT_TEMPLATE


def _mr_dept_tasks(conn, dept_id: int, month: str = ""):
    """部门的责任线任务：包含在办任务以及当月仍有提交记录的已归档任务。"""
    if month:
        return conn.execute(
            text(
                "SELECT DISTINCT t.* FROM sup_tasks t"
                " JOIN sup_task_depts d ON d.task_id = t.id"
                " WHERE d.dept_id = :d AND d.kind = 'resp'"
                " AND (t.stage != 'archived' OR EXISTS ("
                "   SELECT 1 FROM sup_reports r WHERE r.task_id = t.id"
                "   AND r.dept_id = :d AND left(r.submitted_at::text, 7) = :m"
                " )) ORDER BY t.id"
            ),
            {"d": dept_id, "m": month},
        ).mappings().all()
    return conn.execute(
        text(
            "SELECT DISTINCT t.* FROM sup_tasks t"
            " JOIN sup_task_depts d ON d.task_id = t.id"
            " WHERE d.dept_id = :d AND d.kind = 'resp'"
            " AND t.stage != 'archived' ORDER BY t.id"
        ),
        {"d": dept_id},
    ).mappings().all()


def _mr_latest_progress(conn, task_id: int, dept_id: int,
                        month: str):
    """该线当月最新已提交进展；没有则取该线最近一次历史提交。"""
    rows = conn.execute(
        text(
            "SELECT progress_note, progress_pct, submitted_at"
            " FROM sup_reports WHERE task_id = :t AND dept_id = :d"
            " AND submitted_at IS NOT NULL ORDER BY id DESC"
        ),
        {"t": task_id, "d": dept_id},
    ).mappings().all()
    if not rows:
        return None
    for r in rows:
        if str(r["submitted_at"])[:7] == month:
            return r
    return rows[0]


def _mr_fill_tables(conn, cfg, dept_id: int, month: str,
                    dept_name: str) -> list:
    """按部门线生成附表行：责任线取该线当月最新填报，配合线
    取该线的配合进展 notes，责任部门列显示真正的责任部门；
    层级列取值任务分类并按父组合并。"""
    lines = conn.execute(
        text(
            "SELECT d.kind AS line_kind, d.notes AS line_notes,"
            " t.* FROM sup_task_depts d"
            " JOIN sup_tasks t ON t.id = d.task_id"
            " WHERE d.dept_id = :d"
            " AND (t.stage != 'archived' OR EXISTS ("
            "   SELECT 1 FROM sup_reports r WHERE r.task_id = t.id"
            "   AND r.dept_id = :d AND left(r.submitted_at::text, 7) = :m"
            " )) ORDER BY t.id"
        ),
        {"d": dept_id, "m": month},
    ).mappings().all()
    resp_names = {}
    for r in conn.execute(
        text(
            "SELECT l.task_id, d.name FROM sup_task_depts l"
            " JOIN departments d ON d.id = l.dept_id"
            " WHERE l.kind = 'resp'"
        ),
    ).all():
        resp_names.setdefault(r.task_id, []).append(r.name)
    # 每个类别的分类层级定义/名称/编码，供附表 "类别"/层级列取值及按编码过滤
    cat_lv = {}
    cat_nm = {}
    cat_cd = {}
    for l in lines:
        cid = l["category_id"]
        if cid not in cat_lv:
            row = conn.execute(
                text(
                    "SELECT name, code, config FROM sup_categories"
                    " WHERE id = :i"),
                {"i": cid}).mappings().first()
            if not row:
                cat_lv[cid], cat_nm[cid], cat_cd[cid] = [], "", ""
                continue
            cc = json.loads(row["config"])
            cat_lv[cid] = [
                lv["name"] if isinstance(lv, dict) else str(lv)
                for lv in (cc.get("levels") or [])
            ]
            cat_nm[cid] = row["name"]
            cat_cd[cid] = row["code"] or ""
    out = []
    for tbl in cfg.get("tables") or []:
        cats = tbl.get("categories")
        tcols = tbl.get("columns") or []
        rows = []
        group_cols = []
        for l in lines:
            if cats and (l["category_id"] not in cats and cat_cd.get(l["category_id"]) not in cats):
                continue
            if l["line_kind"] == "assist":
                notes = l["line_notes"] or []
                cur = [n for n in notes
                       if str(n.get("at") or "")[:7] == month]
                pick = (cur or notes)[-1] if (cur or notes) else None
                note = (pick or {}).get("note") or ""
                resp = "/".join(resp_names.get(l["id"]) or [])
            else:
                prog = _mr_latest_progress(
                    conn, l["id"], dept_id, month)
                note = (prog["progress_note"] if prog else "") or (l["progress"] or "")
                resp = dept_name
            lv_names = cat_lv.get(l["category_id"], [])
            cvals = json.loads(l["classify"] or "[]")
            rowmap = {
                "任务名称": str(cvals[0]) if len(cvals) > 0 else l["title"],
                "分项指标": str(cvals[1]) if len(cvals) > 1 else "",
                "任务内容": l["title"],
                "牵头领导": l["lead_leader"] or "",
                "责任部门": resp,
                "工作进展": note,
                "完成时限": l["deadline"] or "",
                "完成状态": l["status"],
                "类别": cat_nm.get(l["category_id"], ""),
            }
            for i, ln in enumerate(lv_names):
                rowmap[ln] = (
                    str(cvals[i]) if i < len(cvals) else "")
                if ln in tcols and ln not in group_cols:
                    group_cols.append(ln)
            for fallback_grp in ("任务名称", "分项指标"):
                if fallback_grp in tcols and fallback_grp not in group_cols and len(cvals) > 0:
                    group_cols.append(fallback_grp)
            rows.append({c: rowmap.get(c, "") for c in tcols})
        # 层级列相邻才能合并——按组值排序行
        if group_cols:
            rows.sort(key=lambda r: tuple(
                str(r.get(g) or "") for g in group_cols))
        out.append({"name": tbl["name"],
                    "columns": tcols,
                    "group_cols": group_cols,
                    "rows": rows})
    return out


def _mr_stats_sentence(conn, dept_id: int, month: str) -> str:
    """"上月工作开展情况"开头统计句：平台按数据直算，不过模型。
    月度会布置 = 当月 assign_date 的责任线任务；年度重点 =
    年度类类别（出厂 NDMB 或名含"年度"）的责任线任务。"""
    tasks = _mr_dept_tasks(conn, dept_id, month)
    assigned = [t for t in tasks
                if str(t["assign_date"])[:7] == month]
    def _lag(t):
        return bool(t["deadline"]
                    and str(t["deadline"]) < f"{month}-31"
                    and t["status"] not in ("已完成",))
    a = len(assigned)
    a_ok = a - sum(1 for t in assigned if _lag(t))
    cat_map = {
        r.id: (r.name or "", r.code or "") for r in conn.execute(
            text("SELECT id, name, code FROM sup_categories")).all()}
    def _annual(t):
        nm, cd = cat_map.get(t["category_id"], ("", ""))
        return cd == "NDMB" or "年度" in nm
    annual = [t for t in tasks if _annual(t)]
    c = len(annual)
    c_lag = sum(1 for t in annual if _lag(t))
    return (
        f"上月月度会布置{a}项、正常推进{a_ok}项；"
        f"承担年度重点工作{c}项、正常推进{c - c_lag}项、"
        f"滞后{c_lag}项。"
    )


_STATS_RE = re.compile(
    r"^上月月度会布置\d+项、正常推进\d+项；"
    r"承担年度重点工作\d+项、正常推进\d+项、滞后\d+项。\n*")


def _mr_guard_stats(sections, stats: str, first: str | None) -> dict:
    """写 sections 时保住首章统计句：剥掉旧统计句（号码可能
    已变），重拼平台直算句——草稿/保存都不能覆盖。"""
    out = dict(sections)
    if first and first in out:
        body = _STATS_RE.sub("", str(out[first] or ""))
        out[first] = stats + ("\n" + body if body.strip() else "")
    return out


def _mr_issue_ctx(conn, mr):
    """月报行的期次上下文：(month, 模板章节序)。"""
    issue = conn.execute(
        text("SELECT month, template_id FROM sup_mreport_issues"
             " WHERE id = :i"),
        {"i": mr["issue_id"]},
    ).mappings().first()
    cfg = _mr_template_cfg(conn, issue["template_id"])
    return issue["month"], (cfg.get("sections") or [])


def _mr_mine(conn, name: str):
    """我（部门管理员/负责人）可编辑的部门 id 集合。"""
    return _my_dept_roles(name)


def sup_mreport_templates(request: Request):
    """模板列表（识别用户可读——编辑页要按模板渲染）。"""
    name, err = _require_user(request)
    if err:
        return err
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT * FROM sup_mreport_templates ORDER BY id"),
        ).mappings().all()
    return {"templates": [
        {**dict(r), "config": json.loads(r["config"])}
        for r in rows
    ]}


def _mr_cfg_err(cfg):
    """模板 config 校验：sections/tables 必须是 list；table 需
    name+columns。"""
    if (not isinstance(cfg, dict)
            or not isinstance(cfg.get("sections"), list)
            or not isinstance(cfg.get("tables"), list)):
        return "config.sections/tables must be lists"
    for t in cfg["tables"]:
        if (not isinstance(t, dict) or not t.get("name")
                or not isinstance(t.get("columns"), list)
                or not t["columns"]):
            return "each table needs name + columns list"
        # 导出模板固定 6 列：配超在模板时就报，不等导出静默丢列
        if len(t["columns"]) > 6:
            return "each table max 6 columns (export layout)"
    return None


async def sup_mreport_template_create(request: Request):
    """专责或督办管理员维护模板。"""
    name, err = _require_inspector_or_admin(request)
    if err:
        return err
    body = await request.json()
    bad = _mr_cfg_err(body.get("config"))
    if bad:
        return JSONResponse({"error": bad}, 400)
    tname = (body.get("name") or "").strip()
    if not tname:
        return JSONResponse({"error": "name required"}, 400)
    with engine.begin() as conn:
        tid = conn.execute(
            text(
                "INSERT INTO sup_mreport_templates"
                " (name, config, created_by, created_at) VALUES"
                " (:n, :c, :u, now()) RETURNING id"
            ),
            {"n": tname,
             "c": json.dumps(body["config"], ensure_ascii=False),
             "u": name},
        ).scalar()
    return {"ok": True, "id": tid}


async def sup_mreport_template_update(template_id: int,
                                      request: Request):
    """改模板：name/config/enabled 可单独改。"""
    name, err = _require_inspector_or_admin(request)
    if err:
        return err
    body = await request.json()
    sets, params = [], {"i": template_id}
    if "name" in body:
        tname = (body.get("name") or "").strip()
        if not tname:
            return JSONResponse({"error": "name required"}, 400)
        sets.append("name = :n")
        params["n"] = tname
    if "config" in body:
        bad = _mr_cfg_err(body.get("config"))
        if bad:
            return JSONResponse({"error": bad}, 400)
        sets.append("config = :c")
        params["c"] = json.dumps(body["config"], ensure_ascii=False)
    if "enabled" in body:
        sets.append("enabled = :e")
        params["e"] = bool(body.get("enabled"))
    if not sets:
        return JSONResponse({"error": "nothing to update"}, 400)
    with engine.begin() as conn:
        n = conn.execute(
            text(
                f"UPDATE sup_mreport_templates SET {', '.join(sets)}"
                " WHERE id = :i"
            ),
            params,
        ).rowcount
    if not n:
        return JSONResponse({"error": "not found"}, 404)
    return {"ok": True}


async def sup_mreport_template_delete(template_id: int,
                                      request: Request):
    """删模板：已被期次引用的模板停用而不是删除。"""
    name, err = _require_inspector_or_admin(request)
    if err:
        return err
    with engine.begin() as conn:
        used = conn.execute(
            text(
                "SELECT 1 FROM sup_mreport_issues"
                " WHERE template_id = :i LIMIT 1"
            ),
            {"i": template_id},
        ).first()
        if used:
            conn.execute(
                text(
                    "UPDATE sup_mreport_templates"
                    " SET enabled = false WHERE id = :i"
                ),
                {"i": template_id},
            )
            return {"ok": True, "disabled": True}
        n = conn.execute(
            text("DELETE FROM sup_mreport_templates WHERE id = :i"),
            {"i": template_id},
        ).rowcount
    if not n:
        return JSONResponse({"error": "not found"}, 404)
    return {"ok": True}


async def sup_mreport_issue_create(request: Request):
    """专责为某月发起一期：每个部门一份，附表自动填 +
    统计句直算写进首章。"""
    name, err = _require_inspector(request)
    if err:
        return err
    body = await request.json()
    month = (body.get("month") or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}", month):
        return JSONResponse({"error": "month: YYYY-MM"}, 400)
    with engine.begin() as conn:
        tpl = body.get("template_id") or conn.execute(
            text(
                "SELECT id FROM sup_mreport_templates"
                " WHERE enabled ORDER BY id LIMIT 1"
            ),
        ).scalar()
        if not tpl:
            # 无模板时种默认四章+年度重点工作开展情况表
            tpl = conn.execute(
                text(
                    "INSERT INTO sup_mreport_templates"
                    " (name, config, created_by, created_at)"
                    " VALUES ('默认月报模板', :c, :u, now())"
                    " RETURNING id"
                ),
                {"c": json.dumps(_MR_DEFAULT_TEMPLATE,
                                 ensure_ascii=False),
                 "u": name},
            ).scalar()
        cfg = _mr_template_cfg(conn, tpl)
        depts = conn.execute(
            text("SELECT id, name FROM departments WHERE enabled = true ORDER BY id"),
        ).mappings().all()
        try:
            issue = conn.execute(
                text(
                    "INSERT INTO sup_mreport_issues"
                    " (month, template_id, created_by, created_at)"
                    " VALUES (:m, :t, :u, now()) RETURNING id"
                ),
                {"m": month, "t": tpl, "u": name},
            ).scalar()
        except IntegrityError:
            return JSONResponse(
                {"error": "issue for month exists"}, 409)
        for d in depts:
            tables = _mr_fill_tables(
                conn, cfg, d["id"], month, d["name"])
            secs = cfg.get("sections") or []
            sections = {s: "" for s in secs}
            if secs:
                sections[secs[0]] = _mr_stats_sentence(
                    conn, d["id"], month)
            conn.execute(
                text(
                    "INSERT INTO sup_mreports (issue_id, dept_id,"
                    " sections, tables, status, created_at) VALUES"
                    " (:i, :d, :s, :t, 'draft', now())"
                ),
                {"i": issue, "d": d["id"],
                 "s": json.dumps(sections, ensure_ascii=False),
                 "t": json.dumps(tables, ensure_ascii=False)},
            )
    return {"ok": True, "issue_id": issue}


def _mr_editable(request, mr) -> str | None:
    """返回可编辑者用户名或 None：该部门成员/管理员/负责人、专责。"""
    name, _src = _identify(request)
    if not name:
        return None
    if _is_inspector(name) or _is_sup_admin(name) or _is_admin(name):
        return name
    if mr["dept_id"] in _my_dept_roles(name) or mr["dept_id"] in _user_member_depts(name):
        return name
    return None


def sup_mreports_list(request: Request):
    """本期各部门状态：专责/主要负责人/管理员全见；部门角色与成员见本部门。"""
    name, err = _require_user(request)
    if err:
        return err
    month = request.query_params.get("month")
    with engine.connect() as conn:
        sql = (
            "SELECT m.*, i.month, i.template_id, d.name AS dept_name,"
            " (SELECT COUNT(*) FROM sup_task_depts td JOIN sup_tasks t ON t.id = td.task_id"
            "  WHERE td.dept_id = m.dept_id AND t.stage != 'archived') AS task_count"
            " FROM sup_mreports m"
            " JOIN sup_mreport_issues i ON i.id = m.issue_id"
            " JOIN departments d ON d.id = m.dept_id"
        )
        params = {}
        where = ["d.enabled = true"]
        if month:
            where.append("i.month = :m")
            params["m"] = month
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY i.month DESC, task_count DESC, m.dept_id"
        rows = conn.execute(text(sql), params).mappings().all()
        my_depts = _my_dept_roles(name) | _user_member_depts(name) | _my_leader_depts(name)
        see_all = _is_inspector(name) or _is_principal(name) or _is_sup_admin(name) or _is_admin(name)
        out = [
            dict(r) for r in rows
            if see_all or r["dept_id"] in my_depts
        ]
    return {"items": out}


def sup_mreport_detail(report_id: int, request: Request):
    name, err = _require_user(request)
    if err:
        return err
    with engine.begin() as conn:
        mr = conn.execute(
            text(
                "SELECT m.*, i.month, i.template_id,"
                " d.name AS dept_name"
                " FROM sup_mreports m"
                " JOIN sup_mreport_issues i ON i.id = m.issue_id"
                " JOIN departments d ON d.id = m.dept_id"
                " WHERE m.id = :i"
            ),
            {"i": report_id},
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "not found"}, 404)
        my_depts = _my_dept_roles(name) | _user_member_depts(name) | _my_leader_depts(name)
        see_all = _is_inspector(name) or _is_principal(name) or _is_sup_admin(name) or _is_admin(name)
        if not (see_all or mr["dept_id"] in my_depts):
            return JSONResponse({"error": "not found"}, 404)
        out = dict(mr)
        out["sections"] = json.loads(mr["sections"] or "{}")
        cfg = _mr_template_cfg(conn, mr["template_id"])
        stored_tables = json.loads(mr["tables"] or "[]")
        # 草稿态若附表为空或任务有更新，自动按当前在办任务同步填充附表
        if mr["status"] != "submitted" and not any((tb.get("rows") or []) for tb in stored_tables):
            fresh_tables = _mr_fill_tables(conn, cfg, mr["dept_id"], mr["month"], mr["dept_name"])
            if any((tb.get("rows") or []) for tb in fresh_tables):
                stored_tables = fresh_tables
                conn.execute(
                    text("UPDATE sup_mreports SET tables = :t WHERE id = :i"),
                    {"t": json.dumps(stored_tables, ensure_ascii=False), "i": report_id},
                )
        out["tables"] = stored_tables
        out["section_order"] = cfg.get("sections") or []
        out["stats"] = _mr_stats_sentence(
            conn, mr["dept_id"], mr["month"])
    return out


async def sup_mreport_urge(report_id: int, request: Request):
    """催办（S24，专责）：未开始/被驳回的部门月报一键催——
    部门负责人待办出现「月报催办」，部门保存编辑即消。"""
    name, err = _require_inspector(request)
    if err:
        return err
    with engine.begin() as conn:
        mr = conn.execute(
            text("SELECT * FROM sup_mreports WHERE id = :i"),
            {"i": report_id},
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "not found"}, 404)
        if mr["status"] not in ("draft", "rejected"):
            return JSONResponse(
                {"error": f"only draft/rejected can be urged"
                          f" (now {mr['status']})"}, 409)
        conn.execute(
            text("UPDATE sup_mreports SET urged_at = now()"
                 " WHERE id = :i"), {"i": report_id},
        )
    return {"ok": True}


async def sup_mreport_save(report_id: int, request: Request):
    """在线修改正文各章节 + 附表工作进展栏：当前编辑人。"""
    name, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    sections = body.get("sections")
    tables = body.get("tables")
    if not isinstance(sections, dict)             or not isinstance(tables, list):
        return JSONResponse(
            {"error": "sections dict / tables list required"}, 400)
    with engine.begin() as conn:
        mr = conn.execute(
            text("SELECT * FROM sup_mreports WHERE id = :i"),
            {"i": report_id},
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "not found"}, 404)
        if not _mr_editable(request, mr):
            return JSONResponse({"error": "not editable"}, 403)
        if mr["status"] == "submitted":
            return JSONResponse(
                {"error": "已提交月报不可编辑"}, 409)
        month, secs = _mr_issue_ctx(conn, mr)
        stats = _mr_stats_sentence(conn, mr["dept_id"], month)
        sections = _mr_guard_stats(
            sections, stats, secs[0] if secs else None)
        conn.execute(
            text(
                "UPDATE sup_mreports SET sections = :s,"
                " tables = :t, urged_at = NULL,"
                " status = CASE WHEN status = 'draft' THEN 'editing' ELSE status END"
                " WHERE id = :i"
            ),
            {"s": json.dumps(sections, ensure_ascii=False),
             "t": json.dumps(tables, ensure_ascii=False),
             "i": report_id},
        )
    return {"ok": True}


def _sup_mreport_draft_write(name, report_id, sections):
    """草稿写 sections：返回 None 成功，或 (code, message)。
    部门可编辑者/专责可写；统计句不被覆盖。"""
    with engine.begin() as conn:
        mr = conn.execute(
            text("SELECT * FROM sup_mreports WHERE id = :i"),
            {"i": report_id},
        ).mappings().first()
        if not mr:
            return (-32004, "mreport not found")
        if not (_is_inspector(name)
                or mr["dept_id"] in _my_dept_roles(name)):
            return (-32003, "not editable")
        if mr["status"] == "submitted":
            return (-32006, "已提交月报不可编辑")
        month, secs = _mr_issue_ctx(conn, mr)
        stats = _mr_stats_sentence(conn, mr["dept_id"], month)
        cur = json.loads(mr["sections"] or "{}")
        cur.update({k: str(v) for k, v in sections.items()})
        cur = _mr_guard_stats(cur, stats, secs[0] if secs else None)
        conn.execute(
            text(
                "UPDATE sup_mreports SET sections = :s WHERE id = :i"
            ),
            {"s": json.dumps(cur, ensure_ascii=False),
             "i": report_id},
        )
    return None


async def sup_mreport_draft(report_id: int, request: Request):
    """智能体起草正文：实例身份=该部门管理员/负责人才可写；
    写 sections（各章文本）。提交仍是页面动作。"""
    name, _src = _identify(request)
    if not name:
        return JSONResponse({"error": "login required"}, 401)
    body = await request.json()
    sections = body.get("sections")
    if not isinstance(sections, dict):
        return JSONResponse(
            {"error": "sections dict required"}, 400)
    err = _sup_mreport_draft_write(name, report_id, sections)
    if err is not None:
        code = {32004: 404, 32003: 403}.get(-err[0], 400)
        return JSONResponse({"error": err[1]}, code)
    return {"ok": True}


async def sup_mreport_submit(report_id: int, request: Request):
    """部门负责人确认提交；专责可退回（body.action=reject）。"""
    name, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    action = (body.get("action") or "submit").strip()
    with engine.begin() as conn:
        mr = conn.execute(
            text(
                "SELECT m.*, d.id AS did FROM sup_mreports m"
                " JOIN departments d ON d.id = m.dept_id"
                " WHERE m.id = :i"
            ),
            {"i": report_id},
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "not found"}, 404)
        if action == "reject":
            if not _is_inspector(name):
                return JSONResponse(
                    {"error": "inspectors only"}, 403)
            conn.execute(
                text(
                    "UPDATE sup_mreports SET status = 'rejected',"
                    " submitted_at = NULL"
                    " WHERE id = :i"
                ),
                {"i": report_id},
            )
            return {"ok": True}
        # 提交 = 部门负责人在页面上确认
        head = conn.execute(
            text(
                "SELECT username FROM dept_roles"
                " WHERE dept_id = :d AND role = 'head'"
            ),
            {"d": mr["dept_id"]},
        ).scalar()
        if name != head and not _is_inspector(name):
            return JSONResponse(
                {"error": "dept head or inspector only"}, 403)
        conn.execute(
            text(
                "UPDATE sup_mreports SET status = 'submitted',"
                " submitted_by = :u, submitted_at = now()"
                " WHERE id = :i"
            ),
            {"u": name, "i": report_id},
        )
    return {"ok": True}


async def sup_mreport_plan_to_task(report_id: int, request: Request):
    """"本月工作计划"条目转下月任务候选：走 dept 申报源
    （进 S10 申报流程，不直接生效）。专责和该部门可编辑
    的填写人（管理员/负责人）都能转。"""
    name, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    items = body.get("items")
    if not isinstance(items, list) or not items:
        return JSONResponse({"error": "items required"}, 400)
    with engine.begin() as conn:
        mr = conn.execute(
            text(
                "SELECT m.*, i.month FROM sup_mreports m"
                " JOIN sup_mreport_issues i ON i.id = m.issue_id"
                " WHERE m.id = :i"
            ),
            {"i": report_id},
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "not found"}, 404)
        if not _mr_editable(request, mr):
            return JSONResponse({"error": "not editable"}, 403)
        # 候选进申报流程：dept 来源类别（未指定则第一个开申报的）
        cat_id = body.get("category_id")
        if cat_id:
            cat = conn.execute(
                text("SELECT * FROM sup_categories WHERE id = :i"),
                {"i": cat_id},
            ).mappings().first()
        else:
            cat = next(
                (c for c in conn.execute(
                    text("SELECT * FROM sup_categories"
                         " WHERE enabled ORDER BY id")
                ).mappings().all()
                 if "dept" in (json.loads(c["config"])
                               .get("sources") or [])),
                None,
            )
        if not cat:
            return JSONResponse(
                {"error": "no dept-source category"}, 400)
        org = _org_map()
        depts = {d["id"]: d for d in org["departments"]}
        principal = org.get("principal")
        y, m = map(int, mr["month"].split("-"))
        m += 1
        if m > 12:
            y, m = y + 1, 1
        assign = f"{y:04d}-{m:02d}-01"
        last_day = _cal.monthrange(y, m)[1]
        dept_roles = (depts.get(mr["dept_id"]) or {}).get("roles") or {}
        creator = dept_roles.get("admin") or name
        created = []
        for title in items:
            t = str(title).strip()
            if not t:
                continue
            _tid, code, _seq = _insert_task_rows(
                conn, cat["id"], cat["code"], depts, {
                    "category_id": cat["id"],
                    "title": t, "assign_date": assign,
                    "dept_id": mr["dept_id"],
                    "deadline": f"{y:04d}-{m:02d}-{last_day:02d}",
                    "dept_admin": dept_roles.get("admin"),
                    "dept_head": dept_roles.get("head"),
                    "lead_leader": dept_roles.get("leader"),
                    "principal": principal,
                    "created_by": creator,
                    "self_declared": True,
                },
                {mr["dept_id"]}, set())
            created.append(code)
    return {"ok": True, "codes": created}

