"""督办 2.5 常态随时填报、流转中撤回重填、自然周期履约考核、异步 AI 三类质检与分级结项汇总打分引擎（2.1）。"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import datetime
import json
import re
import sys
import threading

import sqlalchemy as sa
from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy import bindparam, text

from app.auth_org import (
    _has_company_readonly_view,
    _has_leader_role,
    _inspectors,
    _is_inspector,
    _my_dept_roles,
    _org_map,
    _real_names_map,
    _require_browser,
    _require_inspector,
    _require_inspector_or_admin,
    _require_user,
    _user_member_depts,
)
from app.categories import _seed_presets, get_category_row
from app.db import (
    _env_int,
    _now_iso,
    _safe_date,
    engine,
    format_display_code,
    today_cn,
)
from app.llm import LLMServiceError, llm_check_report
from app.task_actions import (
    _ensure_v32_ledger_cols,
    apply_milestone_updates,
    compute_no_progress_fuse_state,
    current_natural_period,
    evaluate_branch_state,
    restore_saved_draft_to_open_report,
    summarize_milestones,
)
from app.tasks_flow import (
    VALID_STATUSES,
    _attachments_by_entity,
    _branch_role_pairs,
    _finish_report_approval,
    _save_attachments,
    line_dept_heads,
    _task_issue_leaders,
    _task_lines,
    _task_people,
    _task_visible,
    build_deduped_steps,
    insert_step_rows,
    recompute_task_aggregates,
    should_escalate_report_to_issue_leader,
)


def _insert_open_report_row(
    conn,
    *,
    rep_cols: set[str],
    task_id: int,
    dept_id: int,
    freq: str,
    p_start: str,
    p_end: str,
    now_iso: str,
    report_status: str | None = None,
    progress_note: str | None = None,
    progress_pct: int | None = None,
) -> int:
    cols = ["task_id", "period_start", "period_end", "status", "report_status", "progress_note", "progress_pct"]
    params: dict = {
        "task_id": task_id,
        "period_start": p_start,
        "period_end": p_end,
        "status": "open",
        "report_status": report_status,
        "progress_note": progress_note,
        "progress_pct": progress_pct,
    }
    if "dept_id" in rep_cols:
        cols.append("dept_id")
        params["dept_id"] = dept_id
    if "period_kind" in rep_cols:
        cols.append("period_kind")
        params["period_kind"] = freq
    if "late" in rep_cols:
        cols.append("late")
        params["late"] = False
    if "created_at" in rep_cols:
        cols.append("created_at")
        params["created_at"] = now_iso
    col_sql = ", ".join(cols)
    val_sql = ", ".join(f":{c}" for c in cols)
    rid = conn.execute(
        text(f"INSERT INTO sup_reports ({col_sql}) VALUES ({val_sql}) RETURNING id"),
        params,
    ).scalar()
    return int(rid)


def _run_report_cycle(today: datetime.date) -> dict:
    """2.5 自然周期最低履约检查与周报/月报自动幂等就绪引擎（日跑 & _cycle 测试钩子同源）。
    任何 stage='active' & line_status='active' 的支线，若在当前自然周期 [start, end] 内既无已提交填报
    也无 open/flow 行，幂等补齐 1 条 open 待填提醒单；仅当 period_end < today 且该周期内无任何已提交填报时标 late=true。
    """
    created = 0
    with engine.begin() as conn:
        insp = sa.inspect(conn)
        td_cols_cycle = _ensure_v32_ledger_cols(conn)
        rep_cols = {c["name"] for c in insp.get_columns("sup_reports")} if insp.has_table("sup_reports") else set()
        sd_sel_cycle = ", d.saved_draft" if "saved_draft" in td_cols_cycle else ""

        t_cols_cyc = {c["name"] for c in insp.get_columns("sup_tasks")} if insp.has_table("sup_tasks") else set()
        sd_cyc = " AND COALESCE(t.soft_deleted, FALSE) = FALSE" if "soft_deleted" in t_cols_cyc else ""
        cat_code_map = (
            {int(c.id): str(c.code or "") for c in conn.execute(text("SELECT id, code FROM sup_categories")).all()}
            if insp.has_table("sup_categories")
            else {}
        )
        active_branches = conn.execute(
            text(
                "SELECT d.task_id, d.dept_id, d.freq, d.score, d.progress_note,"
                f" d.report_status, d.progress_pct{sd_sel_cycle}, t.category_id, t.activated_at, t.created_at"
                " FROM sup_task_depts d"
                " JOIN sup_tasks t ON t.id = d.task_id"
                f" WHERE t.stage = 'active'{sd_cyc} AND d.kind = 'resp' AND d.line_status = 'active'"
                " AND NOT EXISTS ("
                "   SELECT 1 FROM sup_steps s"
                "   WHERE s.task_id = t.id AND s.stage = 'completion'"
                "   AND s.status IN ('active', 'pending')"
                " )"
            )
        ).mappings().all()

        now_iso = _now_iso()
        for br in active_branches:
            # v2.5.0：年度目标任务（NDMB）默认按季不自动强催，由专责按需勾选「发起填报」定向推单
            if cat_code_map.get(int(br.get("category_id") or 0)) == "NDMB":
                continue
            freq = br["freq"] if br["freq"] in ("weekly", "monthly", "quarterly") else "weekly"
            p_start, p_end = current_natural_period(freq, today)

            already_covered = conn.execute(
                text(
                    "SELECT 1 FROM sup_reports"
                    " WHERE task_id = :t AND dept_id = :d AND status != 'voided'"
                    " AND ("
                    "   status = 'flow'"
                    "   OR (status = 'open' AND period_start <= :e AND period_end >= :s)"
                    "   OR ("
                    "     submitted_at IS NOT NULL"
                    "     AND ("
                    "       (period_start >= :s AND period_start <= :e)"
                    "       OR (SUBSTR(submitted_at, 1, 10) >= :s AND SUBSTR(submitted_at, 1, 10) <= :e)"
                    "     )"
                    "   )"
                    " )"
                    " LIMIT 1"
                ),
                {"t": br["task_id"], "d": br["dept_id"], "s": p_start, "e": p_end},
            ).first()
            if already_covered:
                continue

            carry_rs = None
            carry_pn = None
            carry_pp = None
            if str(br.get("score") or "") == "未完成":
                prior = conn.execute(
                    text(
                        "SELECT report_status, progress_note, progress_pct"
                        " FROM sup_reports"
                        " WHERE task_id = :t AND dept_id = :d AND submitted_at IS NOT NULL AND status != 'voided'"
                        " ORDER BY id DESC LIMIT 1"
                    ),
                    {"t": br["task_id"], "d": br["dept_id"]},
                ).mappings().first()
                carry_rs = (prior["report_status"] if prior and prior.get("report_status") else None) or br.get("report_status") or "推进中"
                carry_pn = (prior["progress_note"] if prior and prior.get("progress_note") else None) or br.get("progress_note") or ""
                raw_pp = prior["progress_pct"] if (prior and prior.get("progress_pct") is not None) else br.get("progress_pct")
                carry_pp = int(round(float(raw_pp))) if raw_pp is not None else None

            new_cycle_rid = _insert_open_report_row(
                conn,
                rep_cols=rep_cols,
                task_id=br["task_id"],
                dept_id=br["dept_id"],
                freq=freq,
                p_start=p_start,
                p_end=p_end,
                now_iso=now_iso,
                report_status=carry_rs,
                progress_note=carry_pn,
                progress_pct=carry_pp,
            )
            if br.get("saved_draft"):
                restore_saved_draft_to_open_report(
                    conn,
                    task_id=br["task_id"],
                    dept_id=br["dept_id"],
                    report_id=new_cycle_rid,
                    raw_saved_draft=br.get("saved_draft"),
                )
            created += 1

        # 若某已结束周期的 open 提醒单其实同周期内已有其他已提交填报，自动作废该冗余空单，绝不误判逾期
        conn.execute(
            text(
                "UPDATE sup_reports SET status = 'voided', report_status = '已作废'"
                " WHERE status = 'open' AND period_end < :d AND submitted_at IS NULL"
                " AND EXISTS ("
                "   SELECT 1 FROM sup_reports r2"
                "   WHERE r2.task_id = sup_reports.task_id"
                "   AND r2.dept_id = sup_reports.dept_id"
                "   AND r2.id != sup_reports.id"
                "   AND r2.status != 'voided'"
                "   AND r2.submitted_at IS NOT NULL"
                "   AND ("
                "     (r2.period_start = sup_reports.period_start AND r2.period_end = sup_reports.period_end)"
                "     OR (SUBSTR(r2.submitted_at, 1, 10) >= sup_reports.period_start"
                "         AND SUBSTR(r2.submitted_at, 1, 10) <= sup_reports.period_end)"
                "   )"
                " )"
            ),
            {"d": today.isoformat()},
        )

        marked = conn.execute(
            text(
                "UPDATE sup_reports SET late = true"
                " WHERE status = 'open' AND period_end < :d AND submitted_at IS NULL"
                " AND late = false"
                " AND NOT EXISTS ("
                "   SELECT 1 FROM sup_reports r2"
                "   WHERE r2.task_id = sup_reports.task_id"
                "   AND r2.dept_id = sup_reports.dept_id"
                "   AND r2.status != 'voided'"
                "   AND r2.submitted_at IS NOT NULL"
                "   AND ("
                "     (r2.period_start = sup_reports.period_start AND r2.period_end = sup_reports.period_end)"
                "     OR (SUBSTR(r2.submitted_at, 1, 10) >= sup_reports.period_start"
                "         AND SUBSTR(r2.submitted_at, 1, 10) <= sup_reports.period_end)"
                "   )"
                " )"
            ),
            {"d": today.isoformat()},
        ).rowcount

        # 同步刷新在办任务超期/配合滞后聚合标（自动跳过已批量软删任务）
        t_cols_cyc = {c["name"] for c in insp.get_columns("sup_tasks")}
        active_sql = (
            "SELECT id FROM sup_tasks WHERE stage = 'active' AND COALESCE(soft_deleted, FALSE) = FALSE"
            if "soft_deleted" in t_cols_cyc
            else "SELECT id FROM sup_tasks WHERE stage = 'active'"
        )
        all_active_ids = conn.execute(text(active_sql)).scalars().all()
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
    except LLMServiceError as exc:
        print(
            f"[sup-qc-warn] report={report_id} task={task_id} AI 质检调用失败: {exc}",
            file=sys.stderr,
            flush=True,
        )
        return
    except Exception as exc:
        print(
            f"[sup-qc-warn] report={report_id} task={task_id} AI 质检未预期异常: {exc}",
            file=sys.stderr,
            flush=True,
        )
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
    except Exception as exc:
        print(
            f"[sup-qc-warn] report={report_id} task={task_id} 写入质检结果失败: {exc}",
            file=sys.stderr,
            flush=True,
        )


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


def _ensure_attention_acks_table(conn) -> None:
    """幂等确保错派退转与质量诊断知晓表存在（兼容轻量 SQLite 单测）。"""
    if not sa.inspect(conn).has_table("sup_attention_acks"):
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS sup_attention_acks ("
                " item_key TEXT PRIMARY KEY,"
                " acked_by TEXT NOT NULL DEFAULT '',"
                " acked_at TEXT NOT NULL DEFAULT ''"
                ")"
            )
        )


def _collect_attention_items(
    conn,
    *,
    dept_names: dict[int, str],
    real_names: dict[str, str],
    include_acked: bool = False,
) -> list[dict]:
    """聚合当前在办任务的错派退转、里程碑滞后与填报质量诊断项，按 sup_attention_acks 过滤已知晓项。"""
    insp_att = sa.inspect(conn)
    acked_keys: set[str] = set()
    if not include_acked and insp_att.has_table("sup_attention_acks"):
        acked_keys = {
            str(x)
            for x in conn.execute(text("SELECT item_key FROM sup_attention_acks")).scalars().all()
            if x
        }
    task_att_cols = {c["name"] for c in insp_att.get_columns("sup_tasks")}
    sd_filter = " AND COALESCE(t.soft_deleted, FALSE) = FALSE" if "soft_deleted" in task_att_cols else ""
    rows = conn.execute(
        text(
            "SELECT c.*, t.title, t.code, t.assign_date AS task_assign_date,"
            " t.created_at AS task_created_at, t.seq_no AS task_seq_no, t.seq AS task_seq,"
            " r.dept_id, r.period_end,"
            " r.report_status, r.progress_note, r.progress_pct, r.submitted_by,"
            " d.kind AS branch_kind"
            " FROM sup_report_checks c"
            " JOIN sup_tasks t ON t.id = c.task_id"
            " JOIN sup_reports r ON r.id = c.report_id"
            " LEFT JOIN sup_task_depts d ON d.task_id = r.task_id AND d.dept_id = r.dept_id"
            f" WHERE c.has_issue AND t.stage != 'archived' AND r.status != 'voided'{sd_filter}"
            " ORDER BY c.id DESC"
        )
    ).mappings().all()
    ev_rows = []
    if insp_att.has_table("sup_branch_events"):
        ev_rows = conn.execute(
            text(
                "SELECT e.*, t.title, t.code, t.assign_date AS task_assign_date,"
                " t.created_at AS task_created_at, t.seq_no AS task_seq_no, t.seq AS task_seq"
                " FROM sup_branch_events e"
                " JOIN sup_tasks t ON t.id = e.task_id"
                f" WHERE t.stage != 'archived'{sd_filter}"
                " AND ((e.action = 'return_inspector' AND e.resolved_at IS NULL)"
                "      OR e.action = 'transfer_dept')"
                " ORDER BY e.id DESC LIMIT 50"
            )
        ).mappings().all()
    ms_rows = []
    if insp_att.has_table("sup_task_depts"):
        td_att_cols = {c["name"] for c in insp_att.get_columns("sup_task_depts")}
        if "milestones" in td_att_cols:
            ms_rows = conn.execute(
                text(
                    "SELECT d.id AS line_id, d.task_id, d.dept_id, d.kind AS branch_kind,"
                    " d.line_status, d.executor, d.milestones,"
                    " t.title, t.code, t.stage AS task_stage,"
                    " t.assign_date AS task_assign_date, t.created_at AS task_created_at,"
                    " t.seq_no AS task_seq_no, t.seq AS task_seq"
                    " FROM sup_task_depts d"
                    " JOIN sup_tasks t ON t.id = d.task_id"
                    f" WHERE t.stage != 'archived'{sd_filter} AND d.kind = 'resp'"
                    " AND d.milestones IS NOT NULL AND d.milestones != '' AND d.milestones != '[]'"
                    " ORDER BY d.id DESC"
                )
            ).mappings().all()

    today_att_iso = today_cn().isoformat()
    milestone_items = []
    for mr in ms_rows:
        b_st = evaluate_branch_state(mr, task_stage=mr["task_stage"], today_iso=today_att_iso)
        ms_info = summarize_milestones(mr.get("milestones"), today_att_iso, branch_done=b_st["done"])
        if not ms_info["milestone_overdue"]:
            continue
        due_sig = ",".join(sorted({str(m.get("due_date") or "") for m in ms_info["overdue_milestones"]}))
        ack_key = f"ms:{mr['line_id']}:{due_sig}"
        if ack_key in acked_keys:
            continue
        disp = format_display_code(
            {
                "id": mr["task_id"],
                "seq_no": mr.get("task_seq_no") or mr.get("task_seq"),
                "assign_date": mr.get("task_assign_date"),
                "created_at": mr.get("task_created_at"),
            }
        )
        dnm = dept_names.get(mr["dept_id"], f"#{mr['dept_id']}")
        ex_u = str(mr.get("executor") or "")
        ex_nm = real_names.get(ex_u, ex_u) if ex_u else "待指派"
        od_desc = "、".join(
            f"「{m['title']}」（节点时限 {m['due_date']}）"
            for m in ms_info["overdue_milestones"]
        )
        op_txt = f"{dnm}（{ex_nm}）阶段里程碑滞后未完成：{od_desc}"
        milestone_items.append(
            {
                "id": f"ms-{mr['line_id']}",
                "ack_key": ack_key,
                "task_id": mr["task_id"],
                "code": mr["code"],
                "display_code": disp,
                "title": mr["title"],
                "dept_id": mr["dept_id"],
                "dept_name": dnm,
                "branch_kind": "resp",
                "has_issue": True,
                "category": "阶段里程碑超期",
                "opinion": op_txt,
                "note": f"[阶段里程碑超期] {op_txt}",
                "created_at": today_att_iso,
            }
        )

    event_items = []
    for ev in ev_rows:
        ack_key = f"ev:{ev['id']}"
        if ack_key in acked_keys:
            continue
        disp = format_display_code(
            {
                "id": ev["task_id"],
                "seq_no": ev.get("task_seq_no") or ev.get("task_seq"),
                "assign_date": ev.get("task_assign_date"),
                "created_at": ev.get("task_created_at"),
            }
        )
        from_nm = dept_names.get(ev["from_dept_id"], f"#{ev['from_dept_id']}")
        to_nm = dept_names.get(ev["to_dept_id"], "") if ev.get("to_dept_id") else ""
        actor_nm = real_names.get(ev["actor"], ev["actor"])
        if ev["action"] == "return_inspector":
            cat_label = "错派退回重派"
            op_txt = f"{from_nm}（{actor_nm}）退回专责重派：{ev.get('comment') or '非本部门职责'}"
        else:
            cat_label = "部门转派留痕"
            op_txt = (
                f"{from_nm}（{actor_nm}）已转发至「{to_nm}」"
                + (f"：{ev['comment']}" if ev.get("comment") else "")
            )
        event_items.append(
            {
                "id": f"ev-{ev['id']}",
                "ack_key": ack_key,
                "task_id": ev["task_id"],
                "code": ev["code"],
                "display_code": disp,
                "title": ev["title"],
                "dept_id": ev["to_dept_id"] or ev["from_dept_id"],
                "dept_name": to_nm or from_nm,
                "branch_kind": ev.get("branch_kind") or "resp",
                "has_issue": True,
                "category": cat_label,
                "opinion": op_txt,
                "note": f"[{cat_label}] {op_txt}",
                "created_at": str(ev.get("created_at") or ""),
            }
        )

    check_items = []
    for r in rows:
        ack_key = f"chk:{r['id']}"
        if ack_key in acked_keys:
            continue
        check_items.append(
            {
                **dict(r),
                "ack_key": ack_key,
                "display_code": format_display_code(
                    {
                        "id": r["task_id"],
                        "seq_no": r.get("task_seq_no") or r.get("task_seq"),
                        "assign_date": r.get("task_assign_date"),
                        "created_at": r.get("task_created_at"),
                    }
                ),
                "dept_name": dept_names.get(r["dept_id"], ""),
                "note": (
                    f"[{r['category']}] {r['opinion']}"
                    if r.get("category")
                    else (r.get("opinion") or "")
                ),
            }
        )

    return event_items + milestone_items + check_items


def sup_attention(request: Request):
    """督办专责台账顶部「需要关注」质检诊断与错派退转提醒栏。"""
    _, err = _require_inspector(request)
    if err:
        return err
    org = _org_map()
    dept_names = {d["id"]: d["name"] for d in org["departments"]}
    real_names = _real_names_map()
    with engine.connect() as conn:
        items = _collect_attention_items(conn, dept_names=dept_names, real_names=real_names)
    return {"items": items}


async def sup_attention_ack(request: Request):
    """督办专责确认已知晓「错派退回与质量诊断」提醒（传入 item_keys 时仅消除已勾选项；空或未传时全部消除）。"""
    actor, b_err = _require_browser(request)
    if b_err:
        return b_err
    _, err = _require_inspector(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    raw_keys = (body or {}).get("item_keys")
    if raw_keys is not None and not isinstance(raw_keys, list):
        return JSONResponse({"error": "item_keys 须为字符串数组"}, status_code=400)
    selected_keys = [str(k or "").strip() for k in (raw_keys or []) if str(k or "").strip()]

    org = _org_map()
    dept_names = {d["id"]: d["name"] for d in org["departments"]}
    real_names = _real_names_map()
    now_iso = _now_iso()
    with engine.begin() as conn:
        _ensure_attention_acks_table(conn)
        current_items = _collect_attention_items(conn, dept_names=dept_names, real_names=real_names)
        current_key_set = {it["ack_key"] for it in current_items if it.get("ack_key")}
        if selected_keys:
            keys_to_ack = [k for k in dict.fromkeys(selected_keys) if k in current_key_set]
        else:
            keys_to_ack = [it["ack_key"] for it in current_items if it.get("ack_key")]
        for k in keys_to_ack:
            conn.execute(
                text(
                    "INSERT INTO sup_attention_acks (item_key, acked_by, acked_at)"
                    " VALUES (:k, :by, :at)"
                    " ON CONFLICT (item_key) DO NOTHING"
                ),
                {"k": k, "by": actor, "at": now_iso},
            )
        remaining = max(0, len(current_key_set) - len(set(keys_to_ack)))
    return {
        "ok": True,
        "acked_count": len(keys_to_ack),
        "acked_keys": keys_to_ack,
        "remaining_count": remaining,
    }


NO_PROGRESS_LABELS = {
    "weekly": "本周无进展",
    "monthly": "本月无进展",
    "quarterly": "本季无进展",
}


def _clear_sibling_open_reports_on_submit(
    conn,
    *,
    report_id: int,
    task_id: int,
    dept_id: int,
    today_d: datetime.date,
) -> None:
    """跨周补填 1 次即销账：提交本次填报时合并结清同支线历史过期欠单及本周期其他 open 单，保留 late=true 供统计。"""
    _, cur_wk_end = current_natural_period("weekly", today_d)
    today_iso = today_d.isoformat()
    rep_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_reports")}
    if "period_kind" in rep_cols and "period_start" in rep_cols:
        extra_cur_period = (
            " OR ("
            "   period_kind IN ('monthly', 'quarterly')"
            "   AND period_start IS NOT NULL AND period_start != ''"
            "   AND period_start <= :td AND period_end >= :td"
            " )"
        )
    else:
        extra_cur_period = ""
    siblings = conn.execute(
        text(
            "SELECT id, period_end, late FROM sup_reports"
            " WHERE task_id = :t AND dept_id = :d AND status = 'open' AND id != :rid"
            f" AND (period_end IS NULL OR period_end = '' OR period_end <= :we{extra_cur_period})"
        ),
        {"t": task_id, "d": dept_id, "rid": report_id, "we": cur_wk_end, "td": today_iso},
    ).mappings().all()
    if not siblings:
        return
    has_late_sib = any(
        bool(s.get("late"))
        or (
            bool(str(s.get("period_end") or "").strip())
            and str(s.get("period_end") or "").strip()[:10] < today_iso
        )
        for s in siblings
    )
    if has_late_sib:
        conn.execute(
            text("UPDATE sup_reports SET late = true WHERE id = :rid"),
            {"rid": report_id},
        )
    for sib in siblings:
        conn.execute(
            text(
                "UPDATE sup_reports SET status = 'voided', report_status = '已作废'"
                " WHERE id = :sid AND status = 'open'"
            ),
            {"sid": int(sib["id"])},
        )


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
    offline_reported: bool = False,
    no_progress: bool = False,
    completed_date: str = "",
    has_completed_date: bool = False,
    fuse_triggered: bool = False,
    fuse_opinion: str = "",
    updated_milestones: list[dict] | None = None,
) -> tuple[str, int, str]:
    """提交单条支线周期填报并生成本线审批链，返回 (new_rep_status, step_count, qc_payload)。
    - no_progress=True：本周期无新进展，免往上推、免审批，直接 status='done' 闭环本期（若命中防躺平熔断则同步写预警）；
    - offline_reported=True：已线下向领导汇报，免 AI 空话套话检测，线上正常走本中心负责人→分管领导签批。
    """
    cat = get_category_row(conn, task_row["category_id"])
    cat_fields = (cat or {}).get("config", {}).get("fields", {})
    if not cat_fields.get("progress_pct", True):
        pct = None

    insp = sa.inspect(conn)
    rep_cols = {c["name"] for c in insp.get_columns("sup_reports")} if insp.has_table("sup_reports") else set()
    td_cols = _ensure_v32_ledger_cols(conn)
    extra_flag_sql = ""
    extra_flag_params: dict = {}
    if "offline_reported" in rep_cols:
        extra_flag_sql += ", offline_reported = :off_rep"
        extra_flag_params["off_rep"] = bool(offline_reported and not no_progress)
    if "no_progress" in rep_cols:
        extra_flag_sql += ", no_progress = :no_prog"
        extra_flag_params["no_prog"] = bool(no_progress)
    if "completed_date" in rep_cols and has_completed_date:
        extra_flag_sql += ", completed_date = :comp_d"
        extra_flag_params["comp_d"] = completed_date or None
    td_cd_sql = ""
    td_cd_params: dict = {}
    if "completed_date" in td_cols and has_completed_date:
        td_cd_sql += ", completed_date = :comp_d"
        td_cd_params["comp_d"] = completed_date or None
    if "saved_draft" in td_cols:
        td_cd_sql += ", saved_draft = NULL"
    if not no_progress and "mreport_sync_hint" in td_cols:
        td_cd_sql += ", mreport_sync_hint = NULL"
    if updated_milestones is not None and "milestones" in td_cols:
        td_cd_sql += ", milestones = :upd_ms"
        td_cd_params["upd_ms"] = json.dumps(updated_milestones, ensure_ascii=False)

    now_iso = _now_iso()
    today_iso = today_cn().isoformat()

    if no_progress:
        freq = line_row.get("freq") if line_row.get("freq") in ("weekly", "monthly", "quarterly") else "weekly"
        np_label = NO_PROGRESS_LABELS.get(freq, "本周无进展")
        eff_note = note or np_label
        keep_pct = line_row.get("progress_pct") if cat_fields.get("progress_pct", True) else None
        upd = conn.execute(
            text(
                "UPDATE sup_reports SET"
                " report_status = :rs, progress_note = :n, progress_pct = :p,"
                " delay_note = '', status = 'done', submitted_by = :u, submitted_at = :now,"
                f" late = (late OR (submitted_at IS NULL AND period_end < :today_iso)){extra_flag_sql}"
                " WHERE id = :i AND status = 'open'"
            ),
            {
                "rs": np_label,
                "n": eff_note,
                "p": int(round(float(keep_pct))) if keep_pct is not None else None,
                "u": actor,
                "now": now_iso,
                "today_iso": today_iso,
                "i": report_row["id"],
                **extra_flag_params,
            },
        )
        if upd.rowcount == 0:
            raise ValueError("该填报单已提交或不在待填报状态")

        keep_line_rs = line_row.get("report_status")
        if not keep_line_rs or keep_line_rs in ("本周无进展", "本月无进展", "本季无进展"):
            keep_line_rs = "推进中"
        conn.execute(
            text(
                "UPDATE sup_task_depts SET"
                " executor = COALESCE(executor, :u),"
                " progress_note = :n,"
                f" report_status = :rs{td_cd_sql}"
                " WHERE id = :lid"
            ),
            {
                "u": actor,
                "n": eff_note,
                "rs": keep_line_rs,
                "lid": line_row["id"],
                **td_cd_params,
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
        if insp.has_table("sup_report_checks"):
            conn.execute(
                text("DELETE FROM sup_report_checks WHERE report_id = :r"),
                {"r": report_row["id"]},
            )
            if fuse_triggered:
                conn.execute(
                    text(
                        "INSERT INTO sup_report_checks"
                        " (report_id, task_id, has_issue, category, opinion, created_at)"
                        " VALUES (:r, :t, :h, :c, :o, :now)"
                    ),
                    {
                        "r": report_row["id"],
                        "t": task_row["id"],
                        "h": True,
                        "c": "无进展熔断预警",
                        "o": (fuse_opinion or f"无进展熔断预警：{eff_note}")[:2000],
                        "now": now_iso,
                    },
                )
        _clear_sibling_open_reports_on_submit(
            conn,
            report_id=int(report_row["id"]),
            task_id=int(task_row["id"]),
            dept_id=int(report_row["dept_id"]),
            today_d=today_cn(),
        )
        recompute_task_aggregates(conn, task_row["id"])
        return "done", 0, ""

    # 两级自适应流转 + 最后周期升级推送任务下达领导（与专责直改链路重建同源共用）：
    # - 支线有牵头领导：中间周期正常「推进中」审至牵头领导即止；「延期/滞后」或进入最后周期（完成时限落在本周或已超期）升级推送任务下达领导把关；「已完成」本线审完进入全单四档评定；
    # - 支线无牵头领导：所有周期填报（「推进中」「延期」「滞后」）均直接呈送任务下达领导一级审批终结（已完成仍由全单销项评定收口）。
    if should_escalate_report_to_issue_leader(cat_fields, task_row, line_row, status):
        issue_leaders = _task_issue_leaders(cat_fields, task_row)
        raw_pairs = (
            _branch_role_pairs(cat_fields, line_row, conn=conn)
            + [("issue_leader", u) for u in issue_leaders]
        )
    else:
        raw_pairs = _branch_role_pairs(cat_fields, line_row, conn=conn)
    # v2.5.0 常规任务填报「已完成」直接走完整审批链（部门负责人 -> [牵头领导] -> 任务下达领导），
    # 审批通过即由 trigger_completion_convergence 直接归档，不再切出二次四档打分弹窗。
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

    upd = conn.execute(
        text(
            "UPDATE sup_reports SET"
            " report_status = :rs, progress_note = :n, progress_pct = :p,"
            " delay_note = :d, status = :s, submitted_by = :u, submitted_at = :now,"
            f" late = (late OR (submitted_at IS NULL AND period_end < :today_iso)){extra_flag_sql}"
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
            **extra_flag_params,
        },
    )
    if upd.rowcount == 0:
        raise ValueError("该填报单已提交或不在待填报状态")

    _clear_sibling_open_reports_on_submit(
        conn,
        report_id=int(report_row["id"]),
        task_id=int(task_row["id"]),
        dept_id=int(report_row["dept_id"]),
        today_d=today_cn(),
    )

    conn.execute(
        text(
            "UPDATE sup_task_depts SET"
            " executor = COALESCE(executor, :u),"
            " progress_pct = COALESCE(:pct, progress_pct),"
            " progress_note = :n,"
            f" report_status = :rs{td_cd_sql}"
            " WHERE id = :lid"
        ),
        {
            "u": actor,
            "pct": pct,
            "n": note,
            "rs": status,
            "lid": line_row["id"],
            **td_cd_params,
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

    if offline_reported:
        if insp.has_table("sup_report_checks"):
            conn.execute(
                text("DELETE FROM sup_report_checks WHERE report_id = :r"),
                {"r": report_row["id"]},
            )
        return new_rep_status, actionable, ""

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


def validate_status_pct_pair(status: str, pct: float | None) -> tuple[float | None, JSONResponse | None]:
    """双向强校验「完成状态」与「形象进度」一致性：已完成 ⇔ 100%。"""
    if status == "已完成":
        if pct is None:
            return 100.0, None
        if round(pct) != 100:
            return None, JSONResponse(
                {"error": "完成状态为「已完成」时，形象进度必须为 100%"},
                status_code=400,
            )
        return 100.0, None
    if pct is not None and round(pct) >= 100:
        return None, JSONResponse(
            {"error": "形象进度为 100% 时，完成状态必须选择「已完成」"},
            status_code=400,
        )
    return pct, None


def _parse_report_payload(body: dict) -> tuple[dict | None, JSONResponse | None]:
    status = str(body.get("report_status") or "").strip()
    note = str(body.get("progress_note") or "").strip()
    raw_pct = body.get("progress_pct")
    delay = str(body.get("delay_note") or "").strip()
    attachments = body.get("attachments") or []
    offline_reported = bool(body.get("offline_reported", False))
    no_progress = bool(body.get("no_progress", False)) or status in (
        "本周无进展",
        "本月无进展",
        "本季无进展",
        "无新进展",
    )

    no_progress_reason = str(body.get("no_progress_reason") or "").strip()
    has_ms_updates = (
        ("milestone_updates" in body and body.get("milestone_updates") is not None)
        or ("milestones" in body and body.get("milestones") is not None)
    )
    raw_ms_updates = (
        body.get("milestone_updates")
        if ("milestone_updates" in body and body.get("milestone_updates") is not None)
        else (body.get("milestones") if has_ms_updates else None)
    )

    has_completed_date = "completed_date" in body and body.get("completed_date") is not None
    completed_date = str(body.get("completed_date") or "").strip() if has_completed_date else ""
    if completed_date and not (
        re.fullmatch(r"\d{4}-\d{2}-\d{2}", completed_date) and _safe_date(completed_date)
    ):
        return None, JSONResponse({"error": "实际完成时间须为 YYYY-MM-DD 有效日期"}, status_code=400)

    if no_progress:
        eff_np_note = no_progress_reason or note
        return {
            "status": "推进中",
            "note": eff_np_note,
            "no_progress_reason": eff_np_note,
            "pct": None,
            "delay": "",
            "attachments": attachments,
            "offline_reported": False,
            "no_progress": True,
            "completed_date": completed_date,
            "has_completed_date": has_completed_date,
            "milestone_updates": raw_ms_updates,
            "has_milestone_updates": has_ms_updates,
        }, None

    if status not in VALID_STATUSES:
        return None, JSONResponse({"error": "请选择合法的完成状态（推进中/已完成/延期/滞后）"}, status_code=400)
    if not note:
        return None, JSONResponse({"error": "请填写本期完成情况"}, status_code=400)
    if status == "延期" and not delay:
        return None, JSONResponse({"error": "完成状态选「延期」时必须填写延期情况说明"}, status_code=400)

    pct: float | None = None
    if raw_pct is not None and raw_pct != "":
        try:
            pct = float(raw_pct)
        except (TypeError, ValueError):
            return None, JSONResponse({"error": "形象进度须为 0~100 数字"}, status_code=400)
        if not (0 <= pct <= 100):
            return None, JSONResponse({"error": "形象进度须在 0~100 之间"}, status_code=400)
    pct, sp_err = validate_status_pct_pair(status, pct)
    if sp_err is not None:
        return None, sp_err

    return {
        "status": status,
        "note": note,
        "no_progress_reason": "",
        "pct": pct,
        "delay": delay,
        "attachments": attachments,
        "offline_reported": offline_reported,
        "no_progress": False,
        "completed_date": completed_date,
        "has_completed_date": has_completed_date,
        "milestone_updates": raw_ms_updates,
        "has_milestone_updates": has_ms_updates,
    }, None


_QC_EXECUTOR: ThreadPoolExecutor | None = None
_QC_EXECUTOR_LOCK = threading.Lock()


def _get_qc_executor() -> ThreadPoolExecutor:
    global _QC_EXECUTOR
    if _QC_EXECUTOR is None:
        with _QC_EXECUTOR_LOCK:
            if _QC_EXECUTOR is None:
                max_workers = _env_int("DSH_SUP_QC_MAX_WORKERS", 4, minimum=1)
                _QC_EXECUTOR = ThreadPoolExecutor(
                    max_workers=max_workers,
                    thread_name_prefix="sup-qc",
                )
    return _QC_EXECUTOR


def shutdown_qc_executor() -> None:
    global _QC_EXECUTOR
    with _QC_EXECUTOR_LOCK:
        ex = _QC_EXECUTOR
        _QC_EXECUTOR = None
    if ex is not None:
        ex.shutdown(wait=False, cancel_futures=True)


def _run_qc_jobs_async(qc_jobs: list[tuple[int, int, str]]) -> None:
    if not qc_jobs:
        return
    executor = _get_qc_executor()
    for t_id, r_id, pl in qc_jobs:
        executor.submit(_write_quality_check_safe, t_id, r_id, pl)


async def sup_report_submit(report_id: int, request: Request):
    """2.1 具体执行人提交指定 open 填报单（含佐证附件上传与「☑ 同步更新关联任务」联动）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    parsed, p_err = _parse_report_payload(body)
    if p_err:
        return p_err
    status = parsed["status"]
    note = parsed["note"]
    pct = parsed["pct"]
    delay = parsed["delay"]
    attachments = parsed["attachments"]
    offline_reported = parsed["offline_reported"]
    no_progress = parsed["no_progress"]
    completed_date = parsed["completed_date"]
    has_completed_date = parsed["has_completed_date"]

    member_depts = _user_member_depts(actor) | _my_dept_roles(actor)
    is_insp = _is_inspector(actor)
    qc_jobs: list[tuple[int, int, str]] = []

    with engine.begin() as conn:
        rep = conn.execute(
            text("SELECT * FROM sup_reports WHERE id = :i"), {"i": report_id}
        ).mappings().first()
        if not rep:
            return JSONResponse({"error": "填报单不存在"}, status_code=404)
        if rep["status"] == "flow":
            return JSONResponse(
                {"error": "当前支线已有签批流转中的填报单，请等待审结或先撤回重填"},
                status_code=409,
            )
        if rep["status"] != "open":
            return JSONResponse({"error": "该填报单已提交，不在待填报状态"}, status_code=409)
        in_flow = conn.execute(
            text(
                "SELECT 1 FROM sup_reports"
                " WHERE task_id = :t AND dept_id = :d AND status = 'flow' LIMIT 1"
            ),
            {"t": rep["task_id"], "d": rep["dept_id"]},
        ).first()
        if in_flow:
            return JSONResponse(
                {"error": "当前支线已有签批流转中的填报单，请等待审结或先撤回重填"},
                status_code=409,
            )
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
        if (
            line["executor"] != actor
            and actor not in line_dept_heads(line, include_org_heads=True, conn=conn)
            and actor != line.get("dept_admin")
            and rep["dept_id"] not in member_depts
            and not is_insp
        ):
            return JSONResponse({"error": "仅本支线执行人、部门管理员或本部门成员可提交填报"}, status_code=403)

        if line["line_status"] == "rejected":
            conn.execute(
                text("UPDATE sup_task_depts SET line_status = 'active' WHERE id = :id"),
                {"id": line["id"]},
            )
            line = {**dict(line), "line_status": "active"}

        cat = get_category_row(conn, task["category_id"])
        cat_fields = (cat or {}).get("config", {}).get("fields", {})
        if not no_progress and cat_fields.get("progress_pct", True) and pct is None:
            if status == "已完成":
                pct = 100.0
            else:
                prev_pct = float(line.get("progress_pct") or 0.0)
                pct = 0.0 if prev_pct >= 100.0 else prev_pct

        fuse_triggered = False
        fuse_opinion = ""
        if no_progress:
            consec_np, fuse_active, fuse_hint = compute_no_progress_fuse_state(
                conn, task, line, today_cn()
            )
            if fuse_active:
                reason_txt = str(parsed.get("no_progress_reason") or note or "").strip()
                if len(reason_txt) < 5 or reason_txt in (
                    "本周无进展",
                    "本月无进展",
                    "本季无进展",
                    "无新进展",
                ):
                    return JSONResponse(
                        {
                            "error": fuse_hint
                            or "当前已连续无进展或临期进度偏低，请填写不少于 5 字的具体原因说明",
                            "code": "NO_PROGRESS_REASON_REQUIRED",
                            "fuse_triggered": True,
                            "consecutive_no_progress": consec_np,
                        },
                        status_code=400,
                    )
                fuse_triggered = True
                fuse_opinion = f"{fuse_hint}；执行人原因说明：{reason_txt}"

        updated_ms = None
        if parsed.get("has_milestone_updates"):
            updated_ms, ms_err = apply_milestone_updates(
                line.get("milestones"), parsed.get("milestone_updates")
            )
            if ms_err:
                return JSONResponse({"error": ms_err}, status_code=400)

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
                offline_reported=offline_reported,
                no_progress=no_progress,
                completed_date=completed_date,
                has_completed_date=has_completed_date,
                fuse_triggered=fuse_triggered,
                fuse_opinion=fuse_opinion,
                updated_milestones=updated_ms,
            )
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
        if qc_payload:
            qc_jobs.append((task["id"], rep["id"], qc_payload))

    if qc_jobs:
        await asyncio.to_thread(_run_qc_jobs_async, qc_jobs)
    return {
        "ok": True,
        "report_id": rep["id"],
        "status": new_status,
        "steps": step_cnt,
        "no_progress": no_progress,
        "fuse_triggered": fuse_triggered,
        "offline_reported": offline_reported,
    }


async def sup_branch_report_submit(task_id: int, dept_id: int, request: Request):
    """2.5 生效即开放常态随时填报接口：若有 open 单复用提交，否则按当前自然周期即时建单并提交审批流。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    parsed, p_err = _parse_report_payload(body)
    if p_err:
        return p_err
    status = parsed["status"]
    note = parsed["note"]
    pct = parsed["pct"]
    delay = parsed["delay"]
    attachments = parsed["attachments"]
    offline_reported = parsed["offline_reported"]
    no_progress = parsed["no_progress"]
    completed_date = parsed["completed_date"]
    has_completed_date = parsed["has_completed_date"]

    member_depts = _user_member_depts(actor)
    dept_roles_me = _my_dept_roles(actor)
    is_insp = _is_inspector(actor)
    qc_jobs: list[tuple[int, int, str]] = []

    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        line = conn.execute(
            text("SELECT * FROM sup_task_depts WHERE task_id = :t AND dept_id = :d"),
            {"t": task_id, "d": dept_id},
        ).mappings().first()
        if not task or not line:
            return JSONResponse({"error": "关联任务或部门支线不存在"}, status_code=404)
        if line.get("kind") == "coop":
            return JSONResponse({"error": "会办/配合部门仅只读展示，无需提交进度填报"}, status_code=400)
        if task["stage"] != "active":
            return JSONResponse({"error": "当前任务未处于在办阶段，无法提交填报"}, status_code=409)
        if line["line_status"] not in ("active", "rejected"):
            return JSONResponse({"error": "本部门支线已结项或未激活，无需重复填报"}, status_code=409)

        is_mgr = (
            actor in line_dept_heads(line, include_org_heads=True, conn=conn)
            or actor == line.get("dept_admin")
            or dept_id in dept_roles_me
        )
        if line.get("executor"):
            allowed = line["executor"] == actor or is_mgr or is_insp
        else:
            allowed = dept_id in member_depts or is_mgr or is_insp
        if not allowed:
            return JSONResponse({"error": "仅本支线具体执行人、部门管理员、部门负责人或督办专责可提交填报"}, status_code=403)

        in_flow = conn.execute(
            text(
                "SELECT id FROM sup_reports"
                " WHERE task_id = :t AND dept_id = :d AND status = 'flow' LIMIT 1"
            ),
            {"t": task_id, "d": dept_id},
        ).first()
        if in_flow:
            return JSONResponse(
                {"error": "当前支线已有签批流转中的填报单，请等待审结或先撤回重填"},
                status_code=409,
            )

        if line["line_status"] == "rejected":
            conn.execute(
                text("UPDATE sup_task_depts SET line_status = 'active' WHERE id = :id"),
                {"id": line["id"]},
            )
            line = {**dict(line), "line_status": "active"}

        fuse_triggered = False
        fuse_opinion = ""
        if no_progress:
            consec_np, fuse_active, fuse_hint = compute_no_progress_fuse_state(
                conn, task, line, today_cn()
            )
            if fuse_active:
                reason_txt = str(parsed.get("no_progress_reason") or note or "").strip()
                if len(reason_txt) < 5 or reason_txt in (
                    "本周无进展",
                    "本月无进展",
                    "本季无进展",
                    "无新进展",
                ):
                    return JSONResponse(
                        {
                            "error": fuse_hint
                            or "当前已连续无进展或临期进度偏低，请填写不少于 5 字的具体原因说明",
                            "code": "NO_PROGRESS_REASON_REQUIRED",
                            "fuse_triggered": True,
                            "consecutive_no_progress": consec_np,
                        },
                        status_code=400,
                    )
                fuse_triggered = True
                fuse_opinion = f"{fuse_hint}；执行人原因说明：{reason_txt}"

        updated_ms = None
        if parsed.get("has_milestone_updates"):
            updated_ms, ms_err = apply_milestone_updates(
                line.get("milestones"), parsed.get("milestone_updates")
            )
            if ms_err:
                return JSONResponse({"error": ms_err}, status_code=400)

        rep = conn.execute(
            text(
                "SELECT * FROM sup_reports"
                " WHERE task_id = :t AND dept_id = :d AND status = 'open'"
                " ORDER BY id ASC LIMIT 1"
            ),
            {"t": task_id, "d": dept_id},
        ).mappings().first()
        if not rep:
            rep_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_reports")}
            freq = line["freq"] if line.get("freq") in ("weekly", "monthly", "quarterly") else "weekly"
            p_start, p_end = current_natural_period(freq, today_cn())
            new_rid = _insert_open_report_row(
                conn,
                rep_cols=rep_cols,
                task_id=task_id,
                dept_id=dept_id,
                freq=freq,
                p_start=p_start,
                p_end=p_end,
                now_iso=_now_iso(),
            )
            if line.get("saved_draft"):
                restore_saved_draft_to_open_report(
                    conn,
                    task_id=task_id,
                    dept_id=dept_id,
                    report_id=new_rid,
                    raw_saved_draft=line.get("saved_draft"),
                )
            rep = conn.execute(
                text("SELECT * FROM sup_reports WHERE id = :i"), {"i": new_rid}
            ).mappings().first()

        cat = get_category_row(conn, task["category_id"])
        cat_fields = (cat or {}).get("config", {}).get("fields", {})
        if not no_progress and cat_fields.get("progress_pct", True) and pct is None:
            if status == "已完成":
                pct = 100.0
            else:
                prev_pct = float(line.get("progress_pct") or 0.0)
                pct = 0.0 if prev_pct >= 100.0 else prev_pct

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
                offline_reported=offline_reported,
                no_progress=no_progress,
                completed_date=completed_date,
                has_completed_date=has_completed_date,
                fuse_triggered=fuse_triggered,
                fuse_opinion=fuse_opinion,
                updated_milestones=updated_ms,
            )
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
        if qc_payload:
            qc_jobs.append((task["id"], rep["id"], qc_payload))

    if qc_jobs:
        await asyncio.to_thread(_run_qc_jobs_async, qc_jobs)
    return {
        "ok": True,
        "report_id": rep["id"],
        "status": new_status,
        "steps": step_cnt,
        "no_progress": no_progress,
        "fuse_triggered": fuse_triggered,
        "offline_reported": offline_reported,
    }


async def sup_report_withdraw(report_id: int, request: Request):
    """2.5 在途填报单撤回重填：作废未审结步骤与旧质检记录，恢复 status='open' 并保留已填草稿供执行人修改重提。"""
    actor, err = _require_browser(request)
    if err:
        return err
    with engine.begin() as conn:
        rep = conn.execute(
            text("SELECT * FROM sup_reports WHERE id = :i"), {"i": report_id}
        ).mappings().first()
        if not rep:
            return JSONResponse({"error": "填报单不存在"}, status_code=404)
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": rep["task_id"]}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "关联任务不存在"}, status_code=404)
        if task["stage"] == "archived":
            return JSONResponse({"error": "当前任务已归档，无法撤回填报"}, status_code=409)
        if rep["status"] != "flow":
            return JSONResponse({"error": "当前填报单不在签批流转中，无法撤回"}, status_code=409)

        line = conn.execute(
            text("SELECT * FROM sup_task_depts WHERE task_id = :t AND dept_id = :d"),
            {"t": rep["task_id"], "d": rep["dept_id"]},
        ).mappings().first()
        allowed = (
            (
                line is not None
                and (
                    line.get("executor") == actor
                    or actor in line_dept_heads(line, include_org_heads=True, conn=conn)
                    or actor == line.get("dept_admin")
                    or rep["dept_id"] in _my_dept_roles(actor, conn=conn)
                )
            )
            or rep.get("submitted_by") == actor
            or _is_inspector(actor)
        )
        if not allowed:
            return JSONResponse({"error": "仅本支线具体执行人、部门管理员、部门负责人、原提交人或督办专责可撤回重填"}, status_code=403)

        upd = conn.execute(
            text(
                "UPDATE sup_reports SET status = 'open', submitted_at = NULL"
                " WHERE id = :i AND status = 'flow'"
            ),
            {"i": report_id},
        )
        if upd.rowcount != 1:
            return JSONResponse({"error": "当前填报单状态已变化，请刷新重试"}, status_code=409)

        conn.execute(
            text(
                "UPDATE sup_steps SET status = 'voided'"
                " WHERE report_id = :r AND stage = 'report'"
                " AND status IN ('active', 'pending', 'merged')"
            ),
            {"r": report_id},
        )
        if sa.inspect(conn).has_table("sup_report_checks"):
            conn.execute(
                text("DELETE FROM sup_report_checks WHERE report_id = :r"),
                {"r": report_id},
            )

        if line is not None:
            rep_cols_w = {c["name"] for c in sa.inspect(conn).get_columns("sup_reports")}
            td_cols_w = {c["name"] for c in sa.inspect(conn).get_columns("sup_task_depts")}
            sel_cd_sql = ", completed_date" if "completed_date" in rep_cols_w else ""
            prev_done = conn.execute(
                text(
                    f"SELECT report_status, progress_note, progress_pct{sel_cd_sql} FROM sup_reports"
                    " WHERE task_id = :t AND dept_id = :d AND id != :rid"
                    " AND submitted_at IS NOT NULL AND status != 'voided'"
                    " ORDER BY id DESC LIMIT 1"
                ),
                {"t": rep["task_id"], "d": rep["dept_id"], "rid": report_id},
            ).mappings().first()
            upd_cd_sql = ", completed_date = :cd" if "completed_date" in td_cols_w else ""
            upd_cd_p = (
                {"cd": (prev_done.get("completed_date") or None) if prev_done else None}
                if upd_cd_sql
                else {}
            )
            conn.execute(
                text(
                    "UPDATE sup_task_depts SET"
                    f" progress_pct = :pct, progress_note = :pn, report_status = :rs{upd_cd_sql}"
                    " WHERE id = :lid"
                ),
                {
                    "pct": prev_done["progress_pct"] if prev_done else None,
                    "pn": (prev_done["progress_note"] or "") if prev_done else "",
                    "rs": (prev_done["report_status"] or "推进中") if prev_done else "推进中",
                    "lid": line["id"],
                    **upd_cd_p,
                },
            )
        recompute_task_aggregates(conn, task["id"])

    return {"ok": True, "report_id": report_id}


def sup_reports(request: Request):
    """查询可见任务的历史与当前周期填报列表。"""
    name, err = _require_user(request)
    if err:
        return err
    inspectors = _inspectors()
    dept_roles_of = _my_dept_roles(name)
    has_comp = bool(name in inspectors)
    is_ldr_user = _has_leader_role(name)
    my_member_depts = set() if (has_comp or is_ldr_user) else _user_member_depts(name)
    task_id = request.query_params.get("task_id")
    late = request.query_params.get("late")

    sql = (
        "SELECT r.*, t.code AS task_code, t.title AS task_title, t.category_id,"
        " t.assign_date AS task_assign_date, t.created_at AS task_created_at,"
        " t.seq_no AS task_seq_no, t.seq AS task_seq,"
        " t.executor, t.lead_leader, t.issue_leader, t.issue_leaders, t.principal, t.dept_id AS main_dept_id"
        " FROM sup_reports r JOIN sup_tasks t ON t.id = r.task_id"
    )
    cond, params = [], {}
    if task_id:
        cond.append("r.task_id = :t")
        params["t"] = int(task_id)
    if late in ("1", "true"):
        cond.append("r.late = true")
    with engine.connect() as conn:
        t_cols_rep = {c["name"] for c in sa.inspect(conn).get_columns("sup_tasks")}
        if "soft_deleted" in t_cols_rep:
            cond.append("COALESCE(t.soft_deleted, FALSE) = FALSE")
        if cond:
            sql += " WHERE " + " AND ".join(cond)
        sql += " ORDER BY r.id DESC"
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
            member_depts=my_member_depts,
            is_leader_user=is_ldr_user,
        ) and not (
            (request.query_params.get("scope") == "company" or request.query_params.get("view_mode") == "company")
            and _has_company_readonly_view(name)
        ):
            continue
        disp = format_display_code(
            {
                "id": r["task_id"],
                "seq_no": r.get("task_seq_no") or r.get("task_seq"),
                "assign_date": r.get("task_assign_date"),
                "created_at": r.get("task_created_at"),
            }
        )
        out.append(
            {
                "id": r["id"],
                "task_id": r["task_id"],
                "task_code": r["task_code"],
                "display_code": disp,
                "task_display_code": disp,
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
                "completed_date": str(r.get("completed_date") or ""),
                "submitted_by": r["submitted_by"] or "",
                "submitted_at": str(r["submitted_at"] or ""),
                "created_at": str(r.get("created_at") or ""),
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
        inspectors_set = _inspectors()
        dept_roles_me = _my_dept_roles(name)
        has_co_ro = _has_company_readonly_view(name, conn=conn)
        if not task or (
            not _task_visible(
                task,
                name,
                inspectors_set,
                dept_roles_me,
                {l["dept_id"] for l in lines},
                _task_people(task, lines),
            )
            and not has_co_ro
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
        from app.tasks_flow import _linked_tasks_for_code

        linked_refs = _linked_tasks_for_code(
            conn,
            task["code"],
            viewer=name,
            inspectors_set=inspectors_set,
            dept_roles_viewer=dept_roles_me,
            allow_all=has_co_ro,
        )
    disp = format_display_code(task)
    return {
        **dict(r),
        "completed_date": str(r.get("completed_date") or ""),
        "task_code": task["code"],
        "display_code": disp,
        "task_display_code": disp,
        "task_title": task["title"],
        "steps": [dict(s) for s in steps],
        "attachments": atts,
        "linked_references": linked_refs,
    }
