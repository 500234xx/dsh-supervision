"""督办场景周期填报生成、填报提交与 AI 质检。"""

import calendar as _cal
import datetime
import json

from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.auth_org import (
    _identify,
    _inspectors,
    _is_admin,
    _is_inspector,
    _is_principal,
    _is_sup_admin,
    _my_dept_roles,
    _my_leader_depts,
    _require_admin,
    _require_browser,
    _require_inspector,
    _require_user,
    _user_member_depts,
)
from app.db import engine
from app.llm import _llm_check
from app.tasks_flow import (
    _cat_config,
    _dept_ctx,
    _finish_report,
    _insert_steps,
    _line_people,
    _resolve_steps,
    _seed_presets,
    _stage_step_cfgs,
    _task_visible,
)


def _seed_task_open_reports(conn, task_id: int, cat_id: int, dept_ids):
    """下发即生效：立即为该任务的责任部门生成本期 open 填报单，
    使部门内一线员工打开待办即可直接填报，免去前置派单摩擦。"""
    if not dept_ids:
        return
    row = conn.execute(
        text("SELECT config FROM sup_categories WHERE id = :c"),
        {"c": cat_id},
    ).mappings().first()
    periods = []
    if row:
        try:
            periods = ((json.loads(row["config"]) or {}).get("report") or {}).get("periods") or []
        except Exception:
            periods = []
    if not periods:
        periods = [{"period": "weekly", "gen_day": 1, "due_day": 5, "steps": [{"role": "dept_head", "kind": "approve"}]}]
    today = datetime.date.today()
    for p in periods:
        kind = p.get("period", "weekly")
        gen_d = int(p.get("gen_day") or 1)
        due_d = int(p.get("due_day") or 5)
        start, end = _period_current(kind, gen_d, due_d, today)
        sc = json.dumps(p.get("steps") or [], ensure_ascii=False)
        for did in dept_ids:
            conn.execute(
                text(
                    "INSERT INTO sup_reports (task_id, dept_id,"
                    " period_kind, period_start, period_end,"
                    " status, step_cfgs, created_at)"
                    " VALUES (:t, :d, :k, :s, :e, 'open', :sc, now())"
                    " ON CONFLICT (task_id, dept_id, period_kind, period_start)"
                    " DO NOTHING"
                ),
                {"t": task_id, "d": did, "k": kind, "s": start, "e": end, "sc": sc},
            )


def _quality_payload(conn, task, rep) -> str:
    """组织质检输入（纯读，随提交事务跑）。"""
    dirs = conn.execute(
        text(
            "SELECT text FROM sup_directives WHERE task_id = :t"
            " ORDER BY id"
        ),
        {"t": task["id"]},
    ).scalars().all()
    priors = conn.execute(
        text(
            "SELECT period_end, progress_note, progress_pct"
            " FROM sup_reports WHERE task_id = :t AND dept_id = :d AND id < :i"
            " AND submitted_at IS NOT NULL ORDER BY id"
        ),
        {"t": task["id"], "d": rep["dept_id"], "i": rep["id"]},
    ).mappings().all()
    return "\n".join(
        [
            f"任务内容：{task['title']}",
            f"完成标准：{task['accept_criteria'] or '-'}",
            f"完成时限：{task['deadline']}",
            f"本次填报周期：{rep.get('period_start', '')} 至 {rep.get('period_end', '')}",
            "最新要求：" + ("；".join(dirs) if dirs else "-"),
            "历次进展：" + (
                "；".join(
                    f"{p['period_end']}:{p['progress_note']}"
                    f"({p['progress_pct']}%)"
                    for p in priors)
                or "-"),
            f"本次填报：{rep['report_status']}，"
            f"进展：{rep['progress_note']}，"
            f"进度：{rep['progress_pct']}%，"
            f"延期说明：{rep['delay_note'] or '-'}",
        ]
    )


def _quality_check_write(task, rep, payload: str) -> None:
    """事务外调模型写 sup_report_checks（S18 相似比对同款纪律：
    模型慢/挂不拖死提交事务——idle_in_transaction 30s 会杀）；
    失败什么都不写。"""
    verdict = _llm_check(payload)
    if verdict is None:
        return
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO sup_report_checks"
                " (report_id, task_id, has_issue, category, opinion,"
                " created_at) VALUES (:r, :t, :h, :c, :o, now())"
            ),
            {
                "r": rep["id"], "t": task["id"],
                "h": verdict["has_issue"], "c": verdict["category"],
                "o": verdict["opinion"],
            },
        )


def sup_attention(request: Request):
    """需要关注：质检有问题的填报（仅督办专责）。"""
    name, err = _require_inspector(request)
    if err:
        return err
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT c.*, t.title, t.code, r.period_end,"
                " r.progress_note, r.progress_pct FROM"
                " sup_report_checks c"
                " JOIN sup_tasks t ON t.id = c.task_id"
                " JOIN sup_reports r ON r.id = c.report_id"
                " WHERE c.has_issue ORDER BY c.id DESC"
            ),
        ).mappings().all()
    return {"items": [dict(r) for r in rows]}


_DRAFT_KEYS = ("report_status", "progress_note",
               "progress_pct", "delay_note")


def _sup_report_draft_write(name, report_id, draft):
    """MCP 草稿写入：返回 None 成功，或 (code, message)。"""
    with engine.begin() as conn:
        rep = conn.execute(
            text("SELECT * FROM sup_reports WHERE id = :i"),
            {"i": report_id},
        ).mappings().first()
        if not rep:
            return (-32004, "report not found")
        line = conn.execute(
            text(
                "SELECT executor FROM sup_task_depts"
                " WHERE task_id = :t AND dept_id = :d"
            ),
            {"t": rep["task_id"], "d": rep["dept_id"]},
        ).mappings().first()
        if not line or (
            line["executor"] != name
            and rep["dept_id"] not in _user_member_depts(name)
        ):
            return (-32003, "only dept member or executor")
        if rep["status"] != "open":
            return (-32003, "report not open")
        conn.execute(
            text(
                "UPDATE sup_reports SET draft = :d WHERE id = :i"
            ),
            {"d": json.dumps(draft, ensure_ascii=False),
             "i": report_id},
        )
    return None


REPORT_FIELDS = (
    "id", "task_id", "dept_id", "period_kind", "period_start",
    "period_end", "status", "late",
    "report_status", "progress_note", "progress_pct", "delay_note",
    "submitted_by", "submitted_at", "created_at",
)


def _report_chain(conn, task, period_kind) -> list[dict]:
    cfg = _cat_config(conn, task["category_id"])
    return _stage_step_cfgs(cfg, "report", period_kind)


def _period_current(kind: str, gen: int, due: int,
                    today: datetime.date) -> tuple[str, str]:
    """当前生效期（period_start, period_end）：最近的已过生成日
    所在那一期。weekly：生成日/截止日都是星期几；monthly：每月
    几号生成、同月几号截止；quarterly：季末月几号生成/截止
    （spec"按季的季度最后一周"）。错过生成日补跑仍得到同一期
    ——幂等靠 (task_id, period_kind, period_start) 唯一约束。"""
    if kind == "monthly":
        last = _cal.monthrange(today.year, today.month)[1]
        g = today.replace(day=min(gen, last))
        if today < g:
            m = today.replace(day=1) - datetime.timedelta(days=1)
            g = m.replace(day=min(gen, _cal.monthrange(m.year,
                                                     m.month)[1]))
        start = g.replace(day=1).isoformat()
        end = g.replace(day=min(
            due, _cal.monthrange(g.year, g.month)[1])).isoformat()
    elif kind == "quarterly":
        q = (today.month - 1) // 3 + 1
        g = datetime.date(today.year, q * 3, 1)
        g = g.replace(day=min(gen, _cal.monthrange(g.year,
                                                 g.month)[1]))
        if today < g:
            q = q - 1 or 4
            y = today.year if q < 4 else today.year - 1
            g = datetime.date(y, q * 3, min(
                gen, _cal.monthrange(y, q * 3)[1]))
        start = f"{g.year}-Q{(g.month - 1) // 3 + 1}"
        end = g.replace(day=min(
            due, _cal.monthrange(g.year, g.month)[1])).isoformat()
    else:  # weekly
        g = today - datetime.timedelta(
            days=(today.isoweekday() - gen) % 7)
        start = g.isoformat()
        end = (g + datetime.timedelta(
            days=(due - gen) % 7 or 7)).isoformat()
    return start, end


def _report_cfg() -> list[dict]:
    """各类别的全部填报周期（生成日/截止日/审批链）。停用只挡
    新建任务，在办任务继续按周期跑直到销项。"""
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT id, config FROM sup_categories")
        ).mappings().all()
    out = []
    for r in rows:
        for p in (json.loads(r["config"]).get("report") or {}) \
                .get("periods") or []:
            if p.get("gen_day") and p.get("due_day"):
                out.append({"id": r["id"], **p})
    return out


def _run_report_cycle(today: datetime.date) -> dict:
    """周期任务本体（日跑）：各类别每个周期给生效任务开本期
    填报——本期生成日已过且还没有本期填报就补上（停机/重启错过
    当天也补）；过了截止日还没提交过的标 late（提交过又被退回
    不算逾期）。重跑/重启都幂等。"""
    created = marked = 0
    with engine.begin() as conn:
        for cfg in _report_cfg():
            kind = cfg.get("period", "weekly")
            start, end = _period_current(
                kind, cfg["gen_day"], cfg["due_day"], today)
            # 每条生效的责任部门线各出一期填报（S7）
            lines = conn.execute(
                text(
                    "SELECT d.task_id, d.dept_id FROM sup_task_depts d"
                    " JOIN sup_tasks t ON t.id = d.task_id"
                    " WHERE t.category_id = :c AND d.kind = 'resp'"
                    " AND d.status = 'active'"
                    " AND NOT EXISTS ("
                    "   SELECT 1 FROM sup_steps s"
                    "   WHERE s.task_id = t.id"
                    "   AND s.stage = 'completion' AND s.kind = 'approve'"
                    "   AND s.status IN ('active', 'pending')"
                    " )"
                ),
                {"c": cfg["id"]},
            ).all()
            for l in lines:
                r = conn.execute(
                    text(
                        "INSERT INTO sup_reports (task_id, dept_id,"
                        " period_kind, period_start, period_end,"
                        " status, step_cfgs, created_at)"
                        " VALUES (:t, :d, :k, :s, :e, 'open', :sc,"
                        " now())"
                        " ON CONFLICT (task_id, dept_id, period_kind,"
                        " period_start) DO NOTHING"
                    ),
                    {
                        "t": l.task_id, "d": l.dept_id,
                        "k": kind, "s": start, "e": end,
                        "sc": json.dumps(cfg.get("steps") or []),
                    },
                )
                created += r.rowcount
        marked = conn.execute(
            text(
                "UPDATE sup_reports SET late = true"
                " WHERE status = 'open' AND period_end < :d"
                " AND submitted_at IS NULL"
            ),
            {"d": today.isoformat()},
        ).rowcount
    return {"generated": created, "marked_late": marked}


async def _cycle_hook(request: Request):
    """测试钩子：拨动时间跑周期（DSH_SUPERVISION_TEST_HOOKS 开启才挂，
    且只有浏览器里的平台管理员能调）。线上靠 APScheduler 日任务
    跑同一函数。"""
    _, err = _require_admin(request)
    if err:
        return err
    body = await request.json()
    today = datetime.date.fromisoformat(body["date"])
    return _run_report_cycle(today)


async def _seed_hook(request: Request):
    """测试钩子：重跑出厂类别种子（DSH_SUPERVISION_TEST_HOOKS，
    平台管理员）。验证"重复初装不重复不覆盖"用。"""
    _, err = _require_admin(request)
    if err:
        return err
    return {"created": _seed_presets()}


def _report_visible(task, name, inspectors, dept_admin_of,
                    involved=None, people=None) -> bool:
    return _task_visible(task, name, inspectors, dept_admin_of,
                         involved, people)


def _task_involved(conn, task_ids) -> tuple[dict, dict]:
    """task_id → (部门线 id 集, 线上人名集)，用于可见性判断。"""
    if not task_ids:
        return {}, {}
    depts: dict[int, set[int]] = {}
    people: dict[int, set[str]] = {}
    for lr in conn.execute(
        text(
            "SELECT task_id, dept_id, executor, dept_admin,"
            " dept_head, lead_leader FROM sup_task_depts"
            " WHERE task_id = ANY(:ids)"
        ),
        {"ids": list(task_ids)},
    ).mappings().all():
        depts.setdefault(lr["task_id"], set()).add(lr["dept_id"])
        people.setdefault(lr["task_id"], set()).update(
            _line_people(lr))
    return depts, people


def _report_out(r, task) -> dict:
    row = {f: r[f] for f in REPORT_FIELDS}
    row["task_code"] = task["code"] if task else None
    row["task_title"] = task["title"] if task else None
    return row


def sup_reports(request: Request):
    """填报列表：按任务可见范围过滤；可用 task_id/late 过滤。"""
    name, err = _require_user(request)
    if err:
        return err
    inspectors = _inspectors()
    dept_admin_of = _my_dept_roles(name)
    task_id = request.query_params.get("task_id")
    late = request.query_params.get("late")
    sql = (
        "SELECT r.*, t.code, t.title, t.category_id,"
        " t.executor, t.lead_leader, t.issue_leader, t.principal"
        " FROM sup_reports r JOIN sup_tasks t ON t.id = r.task_id"
    )
    cond, params = [], {}
    if task_id:
        cond.append("r.task_id = :t")
        params["t"] = int(task_id)
    if late in ("1", "true"):
        cond.append("r.late = true")
    if cond:
        sql += " WHERE " + " AND ".join(cond)
    sql += " ORDER BY r.id"
    out = []
    with engine.connect() as conn:
        rows = conn.execute(text(sql), params).mappings().all()
        depts, people = _task_involved(
            conn, {r["task_id"] for r in rows})
        for r in rows:
            if _report_visible(
                r, name, inspectors, dept_admin_of,
                depts.get(r["task_id"]), people.get(r["task_id"]),
            ):
                out.append(_report_out(r, r))
    return {"reports": out}


def sup_report_detail(report_id: int, request: Request):
    name, err = _require_user(request)
    if err:
        return err
    with engine.connect() as conn:
        r = conn.execute(
            text("SELECT * FROM sup_reports WHERE id = :i"),
            {"i": report_id},
        ).mappings().first()
        if not r:
            return JSONResponse({"error": "not found"}, 404)
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"),
            {"i": r["task_id"]},
        ).mappings().first()
        depts, people = _task_involved(conn, {r["task_id"]})
        if not _task_visible(
            task, name, _inspectors(), _my_dept_roles(name),
            depts.get(r["task_id"]), people.get(r["task_id"]),
        ):
            return JSONResponse({"error": "not found"}, 404)
        steps = conn.execute(
            text(
                "SELECT * FROM sup_steps WHERE report_id = :r"
                " AND stage = 'report'"
                " ORDER BY round, step_no"
            ),
            {"r": report_id},
        ).mappings().all()
    return {**_report_out(r, task), "steps": [dict(s) for s in steps]}


async def sup_report_submit(report_id: int, request: Request):
    """执行人填报：完成状态/完成情况/形象进度（延期必填延期情况），
    提交后按类别配置开新一轮审批步骤（退回后回到 open 可重提交）。"""
    name, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    status = (body.get("report_status") or "").strip()
    note = (body.get("progress_note") or "").strip()
    pct = body.get("progress_pct")
    delay = (body.get("delay_note") or "").strip()
    if not status:
        return JSONResponse({"error": "report_status required"}, 400)
    if status == "延期" and not delay:
        return JSONResponse(
            {"error": "delay_note required when 延期"}, 400
        )
    if pct is not None and pct != "":
        try:
            pct = float(pct)
        except (TypeError, ValueError):
            return JSONResponse(
                {"error": "progress_pct must be a number"}, 400)
    else:
        pct = None
    with engine.begin() as conn:
        r = conn.execute(
            text("SELECT * FROM sup_reports WHERE id = :i"),
            {"i": report_id},
        ).mappings().first()
        if not r:
            return JSONResponse({"error": "not found"}, 404)
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"),
            {"i": r["task_id"]},
        ).mappings().first()
        line = conn.execute(
            text(
                "SELECT * FROM sup_task_depts"
                " WHERE task_id = :t AND dept_id = :d"
            ),
            {"t": r["task_id"], "d": r["dept_id"]},
        ).mappings().first()
        depts, people = _task_involved(conn, {r["task_id"]})
        if not _task_visible(
            task, name, _inspectors(), _my_dept_roles(name),
            depts.get(r["task_id"]), people.get(r["task_id"]),
        ):
            return JSONResponse({"error": "not found"}, 404)
        if r["status"] != "open":
            return JSONResponse({"error": "report not open"}, 409)
        # 责任部门任一成员（含下属班组一线员工）或指定执行人均可填报；
        # 提交时自动记录当前填报人为该部门线经办人，便于后续批示与退回精准回流
        member_depts = _user_member_depts(name)
        if not line or (line["executor"] != name and r["dept_id"] not in member_depts):
            return JSONResponse({"error": "not a member of this department"}, 403)
        conn.execute(
            text(
                "UPDATE sup_task_depts SET executor = :u"
                " WHERE task_id = :t AND dept_id = :d"
            ),
            {"u": name, "t": r["task_id"], "d": r["dept_id"]},
        )
        conn.execute(
            text(
                "UPDATE sup_tasks SET executor = :u"
                " WHERE id = :t AND (dept_id = :d OR executor IS NULL)"
            ),
            {"u": name, "t": r["task_id"], "d": r["dept_id"]},
        )
        steps_cfg = (
            json.loads(r["step_cfgs"])
            if r["step_cfgs"]
            else _report_chain(conn, task, r["period_kind"])
        )
        approve, reads, missing = _resolve_steps(
            _dept_ctx(conn, task, line), steps_cfg)
        if missing:
            return JSONResponse(
                {"error": "approver roles unresolved: "
                          + ", ".join(missing)},
                400,
            )
        last_round = conn.execute(
            text(
                "SELECT COALESCE(MAX(round), 0) AS r FROM sup_steps"
                " WHERE report_id = :i AND stage = 'report'"
            ),
            {"i": report_id},
        ).scalar()
        new_status = "done" if not approve else "flow"
        # late 只看首次提交是否过截止——按时交过被退回重提不误标；
        # 条件 UPDATE 兜并发重复提交（第二个请求 rowcount=0）
        upd = conn.execute(
            text(
                "UPDATE sup_reports SET report_status = :rs,"
                " progress_note = :n, progress_pct = :p,"
                " delay_note = :d, status = :s,"
                " submitted_by = :u, submitted_at = now(),"
                " draft = NULL,"
                " late = (late OR (submitted_at IS NULL"
                " AND period_end < CURRENT_DATE::text))"
                " WHERE id = :i AND status = 'open'"
            ),
            {
                "rs": status, "n": note, "p": pct, "d": delay,
                "s": new_status, "u": name, "i": report_id,
            },
        )
        if upd.rowcount == 0:
            return JSONResponse({"error": "report not open"}, 409)
        # 提交填报时同步刷新任务主表最新进展文本（状态在审批或无审批时更新）
        if note:
            conn.execute(
                text(
                    "UPDATE sup_tasks SET progress = :p WHERE id = :i"
                ),
                {"p": note, "i": r["task_id"]},
            )
        _insert_steps(conn, r["task_id"], "report", report_id,
                      last_round + 1, approve, "approve",
                      dept_id=r["dept_id"])
        _insert_steps(conn, r["task_id"], "report", report_id,
                      last_round + 1, reads, "read",
                      start_no=len(approve) + 1,
                      dept_id=r["dept_id"],
                      defer_read=bool(approve))
        if not approve:
            # 无审批链直接办结："已完成"照常开销项环节
            _finish_report(conn, report_id)
        qc_payload = _quality_payload(conn, task, {
            **dict(r), "report_status": status,
            "progress_note": note, "progress_pct": pct,
            "delay_note": delay,
        })
    # 质检在提交事务落定后跑：模型慢/挂不影响已提交的填报
    _quality_check_write(task, r, qc_payload)
    return {"ok": True, "status": new_status, "steps": len(approve)}

