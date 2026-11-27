"""督办 2.0 定时周期推送生单、相似任务同步填报、异步 AI 三类质检与分级结项汇总打分引擎（2.1）。"""

import asyncio
import calendar as _cal
import datetime
import json
import threading

from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy import bindparam, text

from app.auth_org import (
    _inspectors,
    _is_inspector,
    _my_dept_roles,
    _org_map,
    _require_browser,
    _require_inspector,
    _require_inspector_or_admin,
    _require_user,
    _user_member_depts,
)
from app.categories import _seed_presets, get_category_row
from app.db import _now_iso, _safe_date, date_str_cn, engine, today_cn
from app.llm import LLMServiceError, llm_check_report
from app.tasks_flow import (
    VALID_STATUSES,
    _attachments_by_entity,
    _branch_role_pairs,
    _finish_report_approval,
    _highest_completion_approvers,
    _linked_tasks_for_code,
    _save_attachments,
    _task_lines,
    _task_people,
    _task_visible,
    build_deduped_steps,
    insert_step_rows,
    recompute_task_aggregates,
)


def compute_due_window(
    freq: str, today: datetime.date, activated_date: datetime.date | None = None
) -> tuple[str, str] | None:
    """严格按 2.1 定时推送规则计算当前应生成的周期窗口（不支持提前主动生单）：
    - weekly（按周）：每周一生成，周日 24:00 截止；
    - monthly（按月）：每月 20 日生成，月末最后一日截止；
    - quarterly（按季）：每季末月（3/6/9/12 月）20 日生成，季末最后一日截止。
    支持停机补跑：若任务在周期生成日当天或之前已激活，本周期内补跑幂等补齐；
    若任务在周期生成日之后才刚立项生效，则严格等待下一周期推送日，绝不提前催报。
    """
    if freq == "weekly":
        monday = today - datetime.timedelta(days=today.weekday())
        sunday = monday + datetime.timedelta(days=6)
        if today == monday:
            return monday.isoformat(), sunday.isoformat()
        if monday < today <= sunday and (activated_date is None or activated_date <= monday):
            return monday.isoformat(), sunday.isoformat()
        return None

    if freq == "monthly":
        last_day = _cal.monthrange(today.year, today.month)[1]
        start_date = datetime.date(today.year, today.month, 1)
        gen_date = datetime.date(today.year, today.month, 20)
        end_date = datetime.date(today.year, today.month, last_day)
        if today == gen_date:
            return start_date.isoformat(), end_date.isoformat()
        if gen_date < today <= end_date and (activated_date is None or activated_date <= gen_date):
            return start_date.isoformat(), end_date.isoformat()
        return None

    if freq == "quarterly":
        if today.month not in (3, 6, 9, 12):
            return None
        start_month = today.month - 2
        last_day = _cal.monthrange(today.year, today.month)[1]
        start_date = datetime.date(today.year, start_month, 1)
        gen_date = datetime.date(today.year, today.month, 20)
        end_date = datetime.date(today.year, today.month, last_day)
        if today == gen_date:
            return start_date.isoformat(), end_date.isoformat()
        if gen_date < today <= end_date and (activated_date is None or activated_date <= gen_date):
            return start_date.isoformat(), end_date.isoformat()
        return None

    return None


def _run_report_cycle(today: datetime.date) -> dict:
    """2.1 严格定时周期生单与超期未报标记（日跑 & _cycle 测试钩子同源）。
    仅对 stage='active' 且支线 line_status='active' 的主办与配合支线按其 freq 生单；
    已标记 line_completed（本部门已结项）的支线自动跳过免催。
    """
    created = 0
    with engine.begin() as conn:
        active_branches = conn.execute(
            text(
                "SELECT d.task_id, d.dept_id, d.freq, d.score, d.progress_note,"
                " d.report_status, d.progress_pct, t.activated_at, t.created_at"
                " FROM sup_task_depts d"
                " JOIN sup_tasks t ON t.id = d.task_id"
                " WHERE t.stage = 'active' AND d.line_status = 'active'"
                " AND NOT EXISTS ("
                "   SELECT 1 FROM sup_steps s"
                "   WHERE s.task_id = t.id AND s.stage = 'completion'"
                "   AND s.status IN ('active', 'pending')"
                " )"
            )
        ).mappings().all()

        now_iso = _now_iso()
        affected_tasks: set[int] = set()
        for br in active_branches:
            freq = br["freq"] if br["freq"] in ("weekly", "monthly", "quarterly") else "weekly"
            act_d = _safe_date(date_str_cn(br["activated_at"] or br["created_at"]))
            win = compute_due_window(freq, today, act_d)
            if not win:
                continue
            p_start, p_end = win
            carry_rs = None
            carry_pn = None
            carry_pp = None
            if str(br.get("score") or "") == "未完成":
                prior = conn.execute(
                    text(
                        "SELECT report_status, progress_note, progress_pct"
                        " FROM sup_reports"
                        " WHERE task_id = :t AND dept_id = :d AND submitted_at IS NOT NULL"
                        " ORDER BY id DESC LIMIT 1"
                    ),
                    {"t": br["task_id"], "d": br["dept_id"]},
                ).mappings().first()
                carry_rs = (prior["report_status"] if prior and prior.get("report_status") else None) or br.get("report_status") or "推进中"
                carry_pn = (prior["progress_note"] if prior and prior.get("progress_note") else None) or br.get("progress_note") or ""
                raw_pp = prior["progress_pct"] if (prior and prior.get("progress_pct") is not None) else br.get("progress_pct")
                carry_pp = int(round(float(raw_pp))) if raw_pp is not None else None
            res = conn.execute(
                text(
                    "INSERT INTO sup_reports"
                    " (task_id, dept_id, period_kind, period_start, period_end, status,"
                    "  report_status, progress_note, progress_pct, created_at)"
                    " VALUES (:t, :d, :k, :s, :e, 'open', :rs, :pn, :pp, :now)"
                    " ON CONFLICT (task_id, dept_id, period_kind, period_start) DO NOTHING"
                ),
                {
                    "t": br["task_id"],
                    "d": br["dept_id"],
                    "k": freq,
                    "s": p_start,
                    "e": p_end,
                    "rs": carry_rs,
                    "pn": carry_pn,
                    "pp": carry_pp,
                    "now": now_iso,
                },
            )
            if res.rowcount:
                created += res.rowcount
                affected_tasks.add(br["task_id"])

        marked = conn.execute(
            text(
                "UPDATE sup_reports SET late = true"
                " WHERE status = 'open' AND period_end < :d AND submitted_at IS NULL"
                " AND late = false"
            ),
            {"d": today.isoformat()},
        ).rowcount

        # 同步刷新在办任务超期/配合滞后聚合标
        all_active_ids = (
            conn.execute(text("SELECT id FROM sup_tasks WHERE stage = 'active'"))
            .scalars()
            .all()
        )
        for tid in all_active_ids:
            recompute_task_aggregates(conn, tid, today=today)

    return {"generated": created, "marked_late": marked, "date": today.isoformat()}


async def _cycle_hook(request: Request):
    """拨期测试钩子（仅 DSH_SUPERVISION_TEST_HOOKS=1 时挂载）：支持模拟任意日期触发周/月/季周期。"""
    _, err = _require_inspector_or_admin(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    raw_date = (body or {}).get("date")
    if raw_date:
        sim_date = _safe_date(raw_date)
        if not sim_date:
            return JSONResponse({"error": "date 须为 YYYY-MM-DD"}, status_code=400)
    else:
        sim_date = today_cn()
    return _run_report_cycle(sim_date)


async def _seed_hook(request: Request):
    """重跑出厂 5 类与标准词库幂等种子测试钩子。"""
    _, err = _require_inspector_or_admin(request)
    if err:
        return err
    return {"created": _seed_presets()}


def _build_quality_payload(conn, task, line, rep_snapshot: dict) -> str:
    dirs = (
        conn.execute(
            text("SELECT text FROM sup_directives WHERE task_id = :t ORDER BY id"),
            {"t": task["id"]},
        )
        .scalars()
        .all()
    )
    priors = conn.execute(
        text(
            "SELECT period_end, progress_note, progress_pct"
            " FROM sup_reports WHERE task_id = :t AND dept_id = :d AND id < :i"
            " AND submitted_at IS NOT NULL ORDER BY id"
        ),
        {"t": task["id"], "d": rep_snapshot["dept_id"], "i": rep_snapshot["id"]},
    ).mappings().all()
    std = (line or {}).get("standard") or task.get("accept_criteria") or "-"
    dl = (line or {}).get("deadline") or task.get("deadline") or "-"
    return "\n".join(
        [
            f"任务编号：{task['code']}",
            f"任务内容：{task['title']}",
            f"本支线角色：{'主办' if (line or {}).get('kind') == 'resp' else '配合'}",
            f"完成标准：{std}",
            f"完成时限：{dl}",
            f"本次填报周期：{rep_snapshot.get('period_start', '')} 至 {rep_snapshot.get('period_end', '')}",
            "领导最新要求：" + ("；".join(dirs) if dirs else "无"),
            "历次已报进展："
            + (
                "；".join(
                    f"{p['period_end']}:{p['progress_note']}"
                    + (f"({p['progress_pct']}%)" if p["progress_pct"] is not None else "")
                    for p in priors
                )
                or "首次填报"
            ),
            f"本次填报状态：{rep_snapshot['report_status']}",
            f"本次完成情况：{rep_snapshot['progress_note']}",
            f"本次形象进度：{rep_snapshot['progress_pct'] if rep_snapshot['progress_pct'] is not None else '无此项'}%",
            f"延期说明：{rep_snapshot.get('delay_note') or '-'}",
        ]
    )


def _write_quality_check_safe(task_id: int, report_id: int, payload: str) -> None:
    """后台异步执行 AI 三类问题质检（不阻断填报提交事务）。"""
    try:
        verdict = llm_check_report(payload)
    except LLMServiceError:
        return
    except Exception:
        return
    try:
        with engine.begin() as conn:
            conn.execute(
                text("DELETE FROM sup_report_checks WHERE report_id = :r"),
                {"r": report_id},
            )
            conn.execute(
                text(
                    "INSERT INTO sup_report_checks"
                    " (report_id, task_id, has_issue, category, opinion, created_at)"
                    " VALUES (:r, :t, :h, :c, :o, :now)"
                ),
                {
                    "r": report_id,
                    "t": task_id,
                    "h": verdict["has_issue"],
                    "c": verdict["category"],
                    "o": verdict["opinion"],
                    "now": _now_iso(),
                },
            )
    except Exception:
        pass


async def sup_report_ai_check(report_id: int, request: Request):
    """督办专责手动触发/重试某期填报的 AI 质量检测（严格 Fail-Loud）。"""
    _, err = _require_inspector(request)
    if err:
        return err
    with engine.connect() as conn:
        rep = conn.execute(
            text("SELECT * FROM sup_reports WHERE id = :i"), {"i": report_id}
        ).mappings().first()
        if not rep:
            return JSONResponse({"error": "填报单不存在"}, status_code=404)
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": rep["task_id"]}
        ).mappings().first()
        line = conn.execute(
            text("SELECT * FROM sup_task_depts WHERE task_id = :t AND dept_id = :d"),
            {"t": rep["task_id"], "d": rep["dept_id"]},
        ).mappings().first()
        payload = _build_quality_payload(conn, task, line, dict(rep))

    try:
        verdict = await asyncio.to_thread(llm_check_report, payload)
    except LLMServiceError as exc:
        return JSONResponse(
            {"error": exc.message, "retryable": True}, status_code=exc.status_code
        )

    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM sup_report_checks WHERE report_id = :r"),
            {"r": report_id},
        )
        conn.execute(
            text(
                "INSERT INTO sup_report_checks"
                " (report_id, task_id, has_issue, category, opinion, created_at)"
                " VALUES (:r, :t, :h, :c, :o, :now)"
            ),
            {
                "r": report_id,
                "t": rep["task_id"],
                "h": verdict["has_issue"],
                "c": verdict["category"],
                "o": verdict["opinion"],
                "now": _now_iso(),
            },
        )
    return {"ok": True, "check": verdict}


def sup_attention(request: Request):
    """督办专责台账顶部「需要关注」质检诊断提醒栏。"""
    _, err = _require_inspector(request)
    if err:
        return err
    org = _org_map()
    dept_names = {d["id"]: d["name"] for d in org["departments"]}
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT c.*, t.title, t.code, r.dept_id, r.period_end,"
                " r.report_status, r.progress_note, r.progress_pct, r.submitted_by,"
                " d.kind AS branch_kind"
                " FROM sup_report_checks c"
                " JOIN sup_tasks t ON t.id = c.task_id"
                " JOIN sup_reports r ON r.id = c.report_id"
                " LEFT JOIN sup_task_depts d ON d.task_id = r.task_id AND d.dept_id = r.dept_id"
                " WHERE c.has_issue AND t.stage != 'archived' AND r.status != 'voided'"
                " ORDER BY c.id DESC"
            )
        ).mappings().all()
    return {
        "items": [
            {
                **dict(r),
                "dept_name": dept_names.get(r["dept_id"], ""),
                "note": (
                    f"[{r['category']}] {r['opinion']}"
                    if r.get("category")
                    else (r.get("opinion") or "")
                ),
            }
            for r in rows
        ]
    }


def _submit_single_report(
    conn,
    *,
    report_row,
    task_row,
    line_row,
    actor: str,
    status: str,
    note: str,
    pct: float | None,
    delay: str,
    attachments: list | None = None,
) -> tuple[str, int, str]:
    """提交单条支线周期填报并生成本线审批链，返回 (new_rep_status, step_count, qc_payload)。"""
    all_lines = _task_lines(conn, task_row["id"])
    cat = get_category_row(conn, task_row["category_id"])
    cat_fields = (cat or {}).get("config", {}).get("fields", {})
    if not cat_fields.get("progress_pct", True):
        pct = None

    raw_pairs = _branch_role_pairs(cat_fields, line_row)
    # 若本次支线填报「已完成」，与后续全单四档销项打分终审人做同人后置合并：
    # - 无下达领导/牵头领导的多部门任务（如领导指示批示任务）：仅当其余支线均已结项（本单审结后立即触发全单汇总打分）
    #   且本线负责人确实位列全单汇总终审节点时才合并，严禁在其他支线尚未完成时跳过本线部门负责人审核！
    will_converge = status == "已完成"
    all_other_done = all(
        l["line_status"] in ("line_completed", "archived")
        for l in all_lines
        if l["id"] != line_row["id"]
    )
    later_comp_users: set[str] = set()
    if will_converge:
        comp_pairs = _highest_completion_approvers(cat_fields, task_row, all_lines)
        comp_roles = {ro for ro, _ in comp_pairs}
        comp_users = {u for _, u in comp_pairs}
        if comp_roles == {"dept_head"}:
            if all_other_done:
                later_comp_users = comp_users
        else:
            later_comp_users = comp_users

    step_defs = build_deduped_steps(
        raw_pairs,
        later_users=later_comp_users,
        later_label="销项打分终审",
    )
    if will_converge and not all_other_done and raw_pairs:
        if sum(1 for s in step_defs if s["status"] in ("active", "pending")) == 0:
            step_defs = build_deduped_steps(raw_pairs)

    next_round = (
        conn.execute(
            text(
                "SELECT COALESCE(MAX(round), 0) + 1 FROM sup_steps"
                " WHERE report_id = :r AND stage = 'report'"
            ),
            {"r": report_row["id"]},
        ).scalar()
        or 1
    )
    actionable = sum(1 for s in step_defs if s["status"] in ("active", "pending"))
    new_rep_status = "flow" if actionable > 0 else "done"
    now_iso = _now_iso()
    today_iso = today_cn().isoformat()

    upd = conn.execute(
        text(
            "UPDATE sup_reports SET"
            " report_status = :rs, progress_note = :n, progress_pct = :p,"
            " delay_note = :d, status = :s, submitted_by = :u, submitted_at = :now,"
            " late = (late OR (submitted_at IS NULL AND period_end < :today_iso))"
            " WHERE id = :i AND status = 'open'"
        ),
        {
            "rs": status,
            "n": note,
            "p": int(round(pct)) if pct is not None else None,
            "d": delay,
            "s": new_rep_status,
            "u": actor,
            "now": now_iso,
            "today_iso": today_iso,
            "i": report_row["id"],
        },
    )
    if upd.rowcount == 0:
        raise ValueError("该填报单已提交或不在待填报状态")

    conn.execute(
        text(
            "UPDATE sup_task_depts SET"
            " executor = COALESCE(executor, :u),"
            " progress_pct = COALESCE(:pct, progress_pct),"
            " progress_note = :n,"
            " report_status = :rs"
            " WHERE id = :lid"
        ),
        {
            "u": actor,
            "pct": pct,
            "n": note,
            "rs": status,
            "lid": line_row["id"],
        },
    )
    _save_attachments(
        conn,
        task_id=task_row["id"],
        task_code=task_row["code"],
        entity_type="report",
        entity_id=report_row["id"],
        attachments=attachments,
        uploaded_by=actor,
    )
    insert_step_rows(
        conn,
        task_id=task_row["id"],
        stage="report",
        round_no=int(next_round),
        step_defs=step_defs,
        report_id=report_row["id"],
        dept_id=report_row["dept_id"],
        step_group="branch",
    )
    if actionable == 0:
        _finish_report_approval(conn, report_row["id"])
    else:
        recompute_task_aggregates(conn, task_row["id"])

    qc_payload = _build_quality_payload(
        conn,
        task_row,
        line_row,
        {
            **dict(report_row),
            "report_status": status,
            "progress_note": note,
            "progress_pct": int(round(pct)) if pct is not None else None,
            "delay_note": delay,
        },
    )
    return new_rep_status, actionable, qc_payload


async def sup_report_submit(report_id: int, request: Request):
    """2.1 具体执行人提交周期填报（含佐证附件上传与「☑ 同步更新关联任务」联动）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    status = str(body.get("report_status") or "").strip()
    note = str(body.get("progress_note") or "").strip()
    raw_pct = body.get("progress_pct")
    delay = str(body.get("delay_note") or "").strip()
    attachments = body.get("attachments") or []
    sync_linked = bool(body.get("sync_linked", False))

    if status not in VALID_STATUSES:
        return JSONResponse({"error": "请选择合法的完成状态（推进中/已完成/延期/滞后）"}, status_code=400)
    if not note:
        return JSONResponse({"error": "请填写本期完成情况"}, status_code=400)
    if status == "延期" and not delay:
        return JSONResponse({"error": "完成状态选「延期」时必须填写延期情况说明"}, status_code=400)

    pct: float | None = None
    if raw_pct is not None and raw_pct != "":
        try:
            pct = float(raw_pct)
        except (TypeError, ValueError):
            return JSONResponse({"error": "形象进度须为 0~100 数字"}, status_code=400)
        if not (0 <= pct <= 100):
            return JSONResponse({"error": "形象进度须在 0~100 之间"}, status_code=400)

    member_depts = _user_member_depts(actor)
    is_insp = _is_inspector(actor)
    qc_jobs: list[tuple[int, int, str]] = []
    synced_codes: list[str] = []

    with engine.begin() as conn:
        rep = conn.execute(
            text("SELECT * FROM sup_reports WHERE id = :i"), {"i": report_id}
        ).mappings().first()
        if not rep:
            return JSONResponse({"error": "填报单不存在"}, status_code=404)
        if rep["status"] != "open":
            return JSONResponse({"error": "该填报单已提交，不在待填报状态"}, status_code=409)
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": rep["task_id"]}
        ).mappings().first()
        line = conn.execute(
            text("SELECT * FROM sup_task_depts WHERE task_id = :t AND dept_id = :d"),
            {"t": rep["task_id"], "d": rep["dept_id"]},
        ).mappings().first()
        if not task or not line:
            return JSONResponse({"error": "关联任务或部门支线不存在"}, status_code=404)
        if task["stage"] != "active":
            return JSONResponse({"error": "当前任务未处于在办阶段，无法提交周期填报"}, status_code=409)
        if line["line_status"] not in ("active", "rejected"):
            return JSONResponse({"error": "本部门支线已结项或未激活，无需重复填报"}, status_code=409)
        if line["executor"] != actor and rep["dept_id"] not in member_depts and not is_insp:
            return JSONResponse({"error": "仅本支线执行人或本部门成员可提交填报"}, status_code=403)

        cat = get_category_row(conn, task["category_id"])
        cat_fields = (cat or {}).get("config", {}).get("fields", {})
        if cat_fields.get("progress_pct", True) and pct is None:
            pct = 100.0 if status == "已完成" else (line.get("progress_pct") or 0.0)

        try:
            new_status, step_cnt, qc_payload = _submit_single_report(
                conn,
                report_row=rep,
                task_row=task,
                line_row=line,
                actor=actor,
                status=status,
                note=note,
                pct=pct,
                delay=delay,
                attachments=attachments,
            )
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
        qc_jobs.append((task["id"], rep["id"], qc_payload))

        # ☑ 同步更新关联任务（按固定 code 双向查绑定的相似任务）
        if sync_linked:
            linked_list = _linked_tasks_for_code(conn, task["code"])
            for lk in linked_list:
                ot = conn.execute(
                    text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": lk["task_id"]}
                ).mappings().first()
                if not ot or ot["stage"] != "active":
                    continue
                oline = conn.execute(
                    text(
                        "SELECT * FROM sup_task_depts"
                        " WHERE task_id = :t AND dept_id = :d AND line_status = 'active'"
                    ),
                    {"t": ot["id"], "d": rep["dept_id"]},
                ).mappings().first()
                if not oline:
                    continue
                orep = conn.execute(
                    text(
                        "SELECT * FROM sup_reports"
                        " WHERE task_id = :t AND dept_id = :d AND status = 'open'"
                        " ORDER BY id DESC LIMIT 1"
                    ),
                    {"t": ot["id"], "d": rep["dept_id"]},
                ).mappings().first()
                if orep:
                    try:
                        _, _, o_qc = _submit_single_report(
                            conn,
                            report_row=orep,
                            task_row=ot,
                            line_row=oline,
                            actor=actor,
                            status=status,
                            note=note,
                            pct=pct,
                            delay=delay,
                            attachments=attachments,
                        )
                        qc_jobs.append((ot["id"], orep["id"], o_qc))
                        synced_codes.append(ot["code"])
                    except ValueError:
                        pass
                else:
                    # 关联任务当前无待填报单时，同步刷新本部门支线最新进展摘要
                    conn.execute(
                        text(
                            "UPDATE sup_task_depts SET progress_note = :n,"
                            " progress_pct = COALESCE(:p, progress_pct),"
                            " report_status = :rs WHERE id = :lid"
                        ),
                        {"n": note, "p": pct, "rs": status, "lid": oline["id"]},
                    )
                    recompute_task_aggregates(conn, ot["id"])
                    synced_codes.append(ot["code"])

    # 事务提交后启动后台异步质检线程（短等待 2.5s 兼顾快速网关即时回显与慢网关零阻塞）
    threads = []
    for t_id, r_id, pl in qc_jobs:
        th = threading.Thread(
            target=_write_quality_check_safe, args=(t_id, r_id, pl), daemon=True
        )
        th.start()
        threads.append(th)
    for th in threads:
        th.join(timeout=2.5)

    return {
        "ok": True,
        "status": new_status,
        "steps": step_cnt,
        "synced_codes": synced_codes,
    }


def sup_reports(request: Request):
    """查询可见任务的历史与当前周期填报列表。"""
    name, err = _require_user(request)
    if err:
        return err
    inspectors = _inspectors()
    dept_roles_of = _my_dept_roles(name)
    task_id = request.query_params.get("task_id")
    late = request.query_params.get("late")

    sql = (
        "SELECT r.*, t.code AS task_code, t.title AS task_title, t.category_id,"
        " t.executor, t.lead_leader, t.issue_leader, t.issue_leaders, t.principal, t.dept_id AS main_dept_id"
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
    sql += " ORDER BY r.id DESC"

    with engine.connect() as conn:
        rows = conn.execute(text(sql), params).mappings().all()
        t_ids = list({r["task_id"] for r in rows})
        lines_by_task: dict[int, list] = {}
        if t_ids:
            for lr in conn.execute(
                text("SELECT * FROM sup_task_depts WHERE task_id IN :ids").bindparams(
                    bindparam("ids", expanding=True)
                ),
                {"ids": t_ids},
            ).mappings().all():
                lines_by_task.setdefault(lr["task_id"], []).append(lr)

    out = []
    for r in rows:
        t_lines = lines_by_task.get(r["task_id"], [])
        fake_task = {
            "id": r["task_id"],
            "dept_id": r["main_dept_id"],
            "executor": r["executor"],
            "lead_leader": r["lead_leader"],
            "issue_leader": r["issue_leader"],
            "issue_leaders": r["issue_leaders"],
            "principal": r["principal"],
        }
        if not _task_visible(
            fake_task,
            name,
            inspectors,
            dept_roles_of,
            {l["dept_id"] for l in t_lines},
            _task_people(fake_task, t_lines),
        ):
            continue
        out.append(
            {
                "id": r["id"],
                "task_id": r["task_id"],
                "task_code": r["task_code"],
                "task_title": r["task_title"],
                "dept_id": r["dept_id"],
                "period_kind": r["period_kind"],
                "period_start": r["period_start"],
                "period_end": r["period_end"],
                "status": r["status"],
                "late": bool(r["late"]),
                "report_status": r["report_status"] or "",
                "progress_note": r["progress_note"] or "",
                "progress_pct": r["progress_pct"],
                "delay_note": r["delay_note"] or "",
                "submitted_by": r["submitted_by"] or "",
                "submitted_at": str(r["submitted_at"] or ""),
                "created_at": str(r["created_at"] or ""),
            }
        )
    return {"reports": out}


def sup_report_detail(report_id: int, request: Request):
    name, err = _require_user(request)
    if err:
        return err
    with engine.connect() as conn:
        r = conn.execute(
            text("SELECT * FROM sup_reports WHERE id = :i"), {"i": report_id}
        ).mappings().first()
        if not r:
            return JSONResponse({"error": "填报单不存在"}, status_code=404)
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": r["task_id"]}
        ).mappings().first()
        lines = _task_lines(conn, r["task_id"]) if task else []
        if not task or not _task_visible(
            task,
            name,
            _inspectors(),
            _my_dept_roles(name),
            {l["dept_id"] for l in lines},
            _task_people(task, lines),
        ):
            return JSONResponse({"error": "填报单不存在"}, status_code=404)
        steps = conn.execute(
            text(
                "SELECT * FROM sup_steps WHERE report_id = :r AND stage = 'report'"
                " ORDER BY round, step_no"
            ),
            {"r": report_id},
        ).mappings().all()
        atts = _attachments_by_entity(conn, r["task_id"]).get(("report", report_id), [])
    return {
        **dict(r),
        "task_code": task["code"],
        "task_title": task["title"],
        "steps": [dict(s) for s in steps],
        "attachments": atts,
    }
