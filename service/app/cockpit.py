"""督办 2.0 两级高交互可视化驾驶舱后端（一屏六区全量去重切片、主配严格分账、原位 Fail-Loud 智能问数与幂等台账导出）。"""

import asyncio
import calendar as _cal
import datetime
import json
import re

import sqlalchemy as sa
from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.auth_org import (
    PRODUCT_NAME,
    UNASSIGNED_DEPT_LABEL,
    _has_company_readonly_view,
    _has_leader_role,
    _inspectors,
    _load_sup_members_map,
    _my_admin_depts,
    _my_head_depts,
    _my_supervisor_depts,
    _org_map,
    _real_names_map,
    _require_user,
    _user_member_depts,
    can_user_view_qc,
    get_org_name,
)
from app.categories import get_l1_l2_dict_rows, normalize_category_config
from app.db import (
    _jload_dict,
    _jload_list,
    _safe_date,
    date_str_cn,
    engine,
    format_display_code,
    today_cn,
)
from app.llm import LLMServiceError, call_gateway_json
from app.task_actions import (
    compute_flow_stage,
    current_natural_period,
    evaluate_branch_state,
    evaluate_task_state,
    parse_optional_json_dict,
    period_bounds_for_date,
    summarize_milestones,
)
from app.tasks_flow import (
    _my_todos,
    get_dept_abbrev_map,
    line_leaders,
)


def _aggregate_by_dept(tasks: list[dict], depts: list[dict]) -> list[dict]:
    """按督办部门中心精准聚合责任部门履约情况（未配归口自动归入「待分配归口」）。"""
    by_tag: dict[str, dict] = {}
    for idx_d, d in enumerate(depts or []):
        dt = str(d.get("dept_tag") or d.get("name") or "").strip() or UNASSIGNED_DEPT_LABEL
        sn = int(d.get("sort_no")) if d.get("sort_no") is not None else (1000 + idx_d)
        by_tag[dt] = {
            "dept_id": int(d["id"]) if d.get("id") is not None else 0,
            "dept_tag": dt,
            "dept_name": dt,
            "sort_no": sn,
            "resp_total": 0,
            "resp_done": 0,
            "resp_overdue": 0,
            "coop_total": 0,
            "coop_done": 0,
            "coop_overdue": 0,
        }

    def _bucket(dt_raw: str, did: int = 0) -> dict:
        dt = str(dt_raw or "").strip() or UNASSIGNED_DEPT_LABEL
        if dt not in by_tag:
            by_tag[dt] = {
                "dept_id": did if dt != UNASSIGNED_DEPT_LABEL else 0,
                "dept_tag": dt,
                "dept_name": dt,
                "sort_no": 999999 if dt == UNASSIGNED_DEPT_LABEL else 50000,
                "resp_total": 0,
                "resp_done": 0,
                "resp_overdue": 0,
                "coop_total": 0,
                "coop_done": 0,
                "coop_overdue": 0,
            }
        return by_tag[dt]

    for tk in tasks or []:
        t_done = bool(tk.get("done"))
        resp_brs = tk.get("resp_branches") or []
        coop_brs = tk.get("coop_branches") or []
        if not resp_brs and not coop_brs:
            rec = _bucket(UNASSIGNED_DEPT_LABEL, 0)
            rec["resp_total"] += 1
            if t_done:
                rec["resp_done"] += 1
            elif tk.get("overdue"):
                rec["resp_overdue"] += 1
            continue
        for b in resp_brs:
            rec = _bucket(b.get("dept_tag") or b.get("dept_name") or "", int(b.get("dept_id") or 0))
            rec["resp_total"] += 1
            if t_done or b.get("done"):
                rec["resp_done"] += 1
            elif b.get("overdue"):
                rec["resp_overdue"] += 1
        for b in coop_brs:
            rec = _bucket(b.get("dept_tag") or b.get("dept_name") or "", int(b.get("dept_id") or 0))
            rec["coop_total"] += 1
            if t_done or b.get("done"):
                rec["coop_done"] += 1
            elif b.get("overdue"):
                rec["coop_overdue"] += 1

    return sorted(
        by_tag.values(),
        key=lambda x: (
            1 if x["dept_tag"] == UNASSIGNED_DEPT_LABEL else 0,
            int(x.get("sort_no") if x.get("sort_no") is not None else 50000),
            int(x.get("dept_id") or 0),
            x["dept_tag"],
        ),
    )


def _has_coop_lag(task: dict) -> bool:
    return bool(task["coop_lag"]) if "coop_lag" in task else bool(task.get("coop_lag_depts"))


def compute_cockpit_metrics(
    tasks: list[dict],
    due_reps: list[dict],
    todos: list[dict],
    health: dict,
    bounds: dict,
    weekly_tasks: list[dict] | None = None,
) -> dict:
    """统一计算驾驶舱与部门工作台 4 大核心指标：待我处理、本周已办/应办(按唯一任务)、全部任务、超期任务。"""
    today = bounds["today"]
    week_end = bounds["week_end"]
    month_end = bounds["month_end"]
    active_tasks = [t for t in tasks if not t["done"]]
    archived_tasks = [t for t in tasks if t["done"]]
    overdue_tasks = [t for t in active_tasks if t["overdue"]]
    due_month_tasks = [
        t for t in active_tasks if t["deadline"] and today <= t["deadline"] <= month_end
    ]
    due_week_tasks = [
        t for t in active_tasks if t["deadline"] and today <= t["deadline"] <= week_end
    ]
    if weekly_tasks is not None:
        week_due_tasks = len(weekly_tasks)
        week_done_tasks = sum(1 for wt in weekly_tasks if wt.get("done"))
    else:
        week_due_tasks = len({r["task_id"] for r in due_reps})
        week_done_tasks = len({r["task_id"] for r in due_reps if r.get("reported")})
    total_sched = int(health.get("total_reports") or 0)
    on_time_cnt = int(health.get("on_time_reports") or 0)
    on_time_nullable = (
        round(on_time_cnt * 100.0 / total_sched, 1) if total_sched > 0 else None
    )
    uniq_todo_tids = {
        int(td["task_id"]) for td in (todos or []) if td.get("task_id") is not None
    }
    non_task_todos = sum(1 for td in (todos or []) if td.get("task_id") is None)
    todo_task_count = len(uniq_todo_tids) + non_task_todos
    todo_item_count = len(todos or [])
    expired_todo_tids = {
        int(td["task_id"])
        for td in (todos or [])
        if td.get("is_expired") and td.get("task_id") is not None
    }
    expired_non_task = sum(
        1 for td in (todos or []) if td.get("is_expired") and td.get("task_id") is None
    )
    expired_todo_tasks = len(expired_todo_tids) + expired_non_task
    return {
        "total": len(tasks),
        "active": len(active_tasks),
        "archived": len(archived_tasks),
        "overdue": len(overdue_tasks),
        "coop_lag": 0,
        "due_week": len(due_week_tasks),
        "due_month": len(due_month_tasks),
        "week_due_tasks": week_due_tasks,
        "week_done_tasks": week_done_tasks,
        "due": week_due_tasks,
        "due_reported": week_done_tasks,
        "todo": todo_task_count,
        "todo_task_count": todo_task_count,
        "todo_item_count": todo_item_count,
        "expired_todo_tasks": expired_todo_tasks,
        "on_time_rate": on_time_nullable,
        "on_time_rate_nullable": on_time_nullable,
    }


def build_weekly_tasks(
    tasks: list[dict],
    rep_rows: list,
    step_rows: list,
    change_rows: list,
    bounds: dict,
    *,
    filter_dept_id: int | None = None,
    lr_rows: list | None = None,
    assess_rows: list | None = None,
    categories: list[dict] | None = None,
    viewer_username: str = "",
    viewer_role_mode: str = "all",
    time_scope: str = "week",
    viewer_todos: list[dict] | None = None,
    acked_tids_week: set[int] | None = None,
) -> list[dict]:
    """按唯一任务构建「已办 / 应办」工单详情列表（支持 time_scope='week' 本周默认 与 'all' 全量累计）：
    - 统一按唯一任务计数，严格满足「已办 + 待我处理 + 推进待交 = 应办」；
    - 按查看者角色（personal / dept / leader / company）判定本人/本部门本关是否已办：
      执行人提交后、部门审核流转出部门后、领导签批本人步骤后或签收要求后即刻已办 +1（被退回自动回落未办）；
    - 任意处于 viewer_todos 的任务必纳入应办分母且标记未办，确保待我处理任务数恒 <= 未办任务数；
    - time_scope='all' 纳入全部历史已归档完结任务（计为已办）与全部在办任务。
    """
    is_all_scope = str(time_scope or "week").strip().lower() == "all"
    role_mode = str(viewer_role_mode or "all").strip().lower()
    ws_str = str(bounds["week_start"])
    we_str = str(bounds["week_end"])
    today_d = _safe_date(bounds["today"]) or today_cn()
    week_start = _safe_date(ws_str) or today_d
    week_end = _safe_date(we_str) or today_d
    month_end = _safe_date(bounds["month_end"]) or week_end

    is_last_week_of_month = bool(week_start <= month_end <= week_end)
    q_end_month = ((today_d.month - 1) // 3 + 1) * 3
    quarter_end = datetime.date(
        today_d.year, q_end_month, _cal.monthrange(today_d.year, q_end_month)[1]
    )
    is_last_week_of_quarter = bool(week_start <= quarter_end <= week_end)

    reps_by_tb: dict[tuple[int, int], list] = {}
    for rp in rep_rows or []:
        if rp.get("status") == "voided" or rp.get("report_status") == "已作废" or rp.get("period_kind") == "import":
            continue
        reps_by_tb.setdefault((int(rp["task_id"]), int(rp["dept_id"] or 0)), []).append(rp)

    changes_by_tb: dict[tuple[int, int], list] = {}
    for ch in change_rows or []:
        changes_by_tb.setdefault((int(ch["task_id"]), int(ch["dept_id"] or 0)), []).append(ch)

    lr_by_task: dict[int, list] = {}
    for lr in lr_rows or []:
        lr_by_task.setdefault(int(lr["task_id"]), []).append(lr)

    cat_fields_by_id: dict = {
        c.get("id"): ((c.get("config") or {}).get("fields") or {})
        for c in (categories or [])
        if isinstance(c, dict)
    }

    assess_by_task: dict[int, list] = {}
    for asr in assess_rows or []:
        assess_by_task.setdefault(int(asr["task_id"]), []).append(asr)

    DEPT_STEP_ROLES = {"supervisor_head", "dept_head", "dept_admin"}
    comp_active_by_task: dict[int, bool] = {}
    accept_summary_pending: dict[int, bool] = {}
    steps_by_task: dict[int, list] = {}
    rejected_report_ids: set[int] = set()
    acted_this_week_rep_ids: set[int] = set()
    my_acted_this_week_rep_ids: set[int] = set()
    dept_active_rep_ids: set[int] = set()
    dept_active_chg_ids: set[int] = set()
    dept_active_acc_tb: set[tuple[int, int]] = set()
    dept_active_comp_tids: set[int] = set()

    # 预先计算每条审批链的最新轮次（防止退回重提二轮审批时误读一轮 approved 记录导致提前标 done=True）
    latest_round_by_key: dict[tuple[str, int, int, int], int] = {}
    for st in step_rows or []:
        tid = int(st["task_id"])
        st_stage = str(st.get("stage") or "")
        st_rid = int(st["report_id"]) if st.get("report_id") else 0
        st_did = int(st.get("dept_id") or 0)
        rnd = int(st.get("round") or 0)
        rk = (st_stage, tid, st_did, st_rid)
        if rnd > latest_round_by_key.get(rk, -1):
            latest_round_by_key[rk] = rnd

    my_open_rep_ids: set[int] = set()
    my_approved_rep_ids: set[int] = set()
    my_open_chg_ids: set[int] = set()
    my_approved_chg_ids: set[int] = set()
    my_open_acc_tb: set[tuple[int, int]] = set()
    my_approved_acc_tb: set[tuple[int, int]] = set()
    my_open_comp_tids: set[int] = set()
    my_approved_comp_tids: set[int] = set()

    for st in step_rows or []:
        tid = int(st["task_id"])
        st_stage = str(st.get("stage") or "")
        st_status = st.get("status")
        st_role = st.get("role")
        st_app = st.get("approver")
        st_rid = int(st["report_id"]) if st.get("report_id") else None
        st_did = int(st.get("dept_id") or 0)
        rnd = int(st.get("round") or 0)
        is_latest_round = rnd == latest_round_by_key.get((st_stage, tid, st_did, st_rid or 0), rnd)
        steps_by_task.setdefault(tid, []).append(st)
        if st_status == "rejected" and st_stage == "report" and st_rid:
            rejected_report_ids.add(st_rid)
        if st_stage == "report" and st_rid and st_status in ("approved", "rejected"):
            if ws_str <= date_str_cn(st.get("acted_at")) <= we_str:
                acted_this_week_rep_ids.add(st_rid)
                if viewer_username and st_app == viewer_username:
                    my_acted_this_week_rep_ids.add(st_rid)
        if st_status in ("active", "pending"):
            if st_stage == "completion":
                comp_active_by_task[tid] = True
                if st_role in DEPT_STEP_ROLES:
                    dept_active_comp_tids.add(tid)
            elif st_stage == "accept" and st.get("step_group") == "summary":
                accept_summary_pending[tid] = True
            if st_stage == "report" and st_rid and st_role in DEPT_STEP_ROLES:
                dept_active_rep_ids.add(st_rid)
            if st_stage == "change" and st_rid and st_role in DEPT_STEP_ROLES:
                dept_active_chg_ids.add(st_rid)
            if st_stage == "accept" and st_role in DEPT_STEP_ROLES:
                dept_active_acc_tb.add((tid, st_did))
        if viewer_username and st_app == viewer_username and is_latest_round:
            if st_stage == "report" and st_rid:
                if st_status in ("active", "pending"):
                    my_open_rep_ids.add(st_rid)
                elif st_status == "approved":
                    my_approved_rep_ids.add(st_rid)
            elif st_stage == "change" and st_rid:
                if st_status in ("active", "pending"):
                    my_open_chg_ids.add(st_rid)
                elif st_status == "approved":
                    my_approved_chg_ids.add(st_rid)
            elif st_stage == "accept":
                if st_status in ("active", "pending"):
                    my_open_acc_tb.add((tid, st_did))
                elif st_status == "approved":
                    my_approved_acc_tb.add((tid, st_did))
            elif st_stage == "completion":
                if st_status in ("active", "pending"):
                    my_open_comp_tids.add(tid)
                elif st_status == "approved":
                    my_approved_comp_tids.add(tid)

    my_approved_rep_ids -= my_open_rep_ids
    my_approved_chg_ids -= my_open_chg_ids
    my_approved_acc_tb -= my_open_acc_tb
    my_approved_comp_tids -= my_open_comp_tids

    my_todo_by_task: dict[int, list[dict]] = {}
    for td in viewer_todos or []:
        if td.get("task_id") is not None:
            my_todo_by_task.setdefault(int(td["task_id"]), []).append(td)
    acked_week_set = set(acked_tids_week or ())

    def _append_standard_branch_orders(
        tid: int, stage: str, orders: list[dict], b: dict, has_comp_active: bool
    ) -> None:
        did = int(b["dept_id"])
        ex_nm = b.get("executor_name") or "待指派"
        ch_list = changes_by_tb.get((tid, did), [])
        pend_ch = next((c for c in ch_list if c.get("status") == "flow"), None)
        done_ch_week = next(
            (
                c
                for c in ch_list
                if c.get("status") in ("approved", "rejected")
                and ws_str <= date_str_cn(c.get("decided_at")) <= we_str
            ),
            None,
        )
        if pend_ch:
            ch_id = int(pend_ch["id"]) if pend_ch.get("id") else None
            ch_done = False
            if role_mode == "personal":
                ch_done = bool(
                    ch_id not in my_open_chg_ids
                    and (ch_id in my_approved_chg_ids or (viewer_username and b.get("executor") == viewer_username))
                )
            elif role_mode == "dept":
                ch_done = bool(ch_id not in dept_active_chg_ids and ch_id not in my_open_chg_ids)
            elif role_mode == "leader":
                ch_done = bool(ch_id in my_approved_chg_ids and ch_id not in my_open_chg_ids)
            orders.append(
                {
                    "order_type": "任务变更",
                    "dept_id": did,
                    "dept_name": b["dept_name"],
                    "done": ch_done,
                    "no_progress": False,
                    "status_label": "已签待会签" if ch_done else "变更审批中",
                    "executor_name": ex_nm,
                }
            )
            return

        if stage == "active" and b.get("line_status") == "active" and not has_comp_active:
            fq = b.get("freq") if b.get("freq") in ("weekly", "monthly", "quarterly") else "weekly"
            nat_ps, nat_pe = period_bounds_for_date(fq, today_d)
            tb_reps = reps_by_tb.get((tid, did), [])
            week_reps = [
                rp
                for rp in tb_reps
                if ws_str <= date_str_cn(rp.get("submitted_at")) <= we_str
            ]
            nat_reps = [
                rp
                for rp in tb_reps
                if (nat_ps <= str(rp.get("period_start") or "")[:10] <= nat_pe)
                or (nat_ps <= date_str_cn(rp.get("submitted_at")) <= nat_pe)
            ]
            open_rej = next(
                (
                    rp
                    for rp in reversed(tb_reps)
                    if rp.get("status") == "open" and int(rp["id"]) in rejected_report_ids
                ),
                None,
            )
            open_dispatched = next(
                (
                    rp
                    for rp in reversed(tb_reps)
                    if rp.get("status") == "open" and int(rp["id"]) not in rejected_report_ids
                ),
                None,
            )
            flow_rep = next((rp for rp in reversed(tb_reps) if rp.get("status") == "flow"), None)
            acted_wk_rep = next(
                (
                    rp
                    for rp in reversed(tb_reps)
                    if int(rp["id"]) in (my_acted_this_week_rep_ids if role_mode == "personal" else acted_this_week_rep_ids)
                ),
                None,
            )
            is_weekly_exec_personal = bool(
                role_mode == "personal"
                and not is_all_scope
                and fq == "weekly"
                and viewer_username
                and b.get("executor") == viewer_username
            )
            if is_weekly_exec_personal:
                rep = (
                    open_rej
                    or open_dispatched
                    or flow_rep
                    or (week_reps[-1] if week_reps else None)
                    or acted_wk_rep
                )
            else:
                rep = (
                    open_rej
                    or open_dispatched
                    or flow_rep
                    or (week_reps[-1] if week_reps else None)
                    or acted_wk_rep
                    or (nat_reps[-1] if nat_reps else (tb_reps[-1] if is_all_scope and tb_reps else None))
                )
            rep_id = int(rep["id"]) if rep and rep.get("id") is not None else None
            sub_d = date_str_cn(rep.get("submitted_at")) if rep else ""
            sub_this_week = bool(sub_d and ws_str <= sub_d <= we_str)
            is_flow = bool(rep and rep.get("status") == "flow")
            is_no_prog = bool(rep and rep.get("no_progress"))
            is_done_rep = bool(rep and (rep.get("status") == "done" or is_no_prog))
            is_bounced_open = bool(open_rej)
            has_open_dispatched = bool(open_dispatched)

            viewer_done_flow = False
            if is_flow and not is_bounced_open and not has_open_dispatched:
                if role_mode == "personal":
                    viewer_done_flow = bool(
                        rep_id not in my_open_rep_ids
                        and (
                            (viewer_username and b.get("executor") == viewer_username)
                            or rep_id in my_approved_rep_ids
                        )
                    )
                elif role_mode == "dept":
                    viewer_done_flow = bool(
                        rep_id not in dept_active_rep_ids and rep_id not in my_open_rep_ids
                    )
                elif role_mode == "leader":
                    viewer_done_flow = bool(
                        rep_id in my_approved_rep_ids and rep_id not in my_open_rep_ids
                    )

            acted_this_week = bool(rep_id and rep_id in acted_this_week_rep_ids)
            open_disp_pe = str((open_dispatched or {}).get("period_end") or "").strip()[:10]
            open_disp_due_this_week = bool(
                has_open_dispatched and (not open_disp_pe or open_disp_pe <= we_str)
            )
            should_include = False
            if is_all_scope or fq == "weekly" or is_bounced_open or open_disp_due_this_week:
                should_include = True
            elif is_flow or sub_this_week or acted_this_week:
                should_include = True
            elif fq == "monthly" and is_last_week_of_month:
                if not (is_done_rep and sub_d and sub_d < ws_str):
                    should_include = True
            elif fq == "quarterly" and is_last_week_of_quarter:
                if not (is_done_rep and sub_d and sub_d < ws_str):
                    should_include = True

            if should_include:
                order_done = bool((is_done_rep or viewer_done_flow) and not is_bounced_open and not has_open_dispatched)
                if is_bounced_open:
                    lbl = "退回整改待重提"
                elif has_open_dispatched:
                    lbl = "待填报"
                elif is_no_prog:
                    lbl = "无进展办结"
                elif is_done_rep:
                    lbl = "已审结"
                elif viewer_done_flow:
                    lbl = "已批待终审" if role_mode == "leader" else "已提交待审"
                elif is_flow:
                    lbl = "待审核签批"
                else:
                    lbl = "待填报"
                orders.append(
                    {
                        "order_type": "周期填报",
                        "dept_id": did,
                        "dept_name": b["dept_name"],
                        "done": order_done,
                        "no_progress": is_no_prog,
                        "status_label": lbl,
                        "executor_name": ex_nm,
                        "report_id": rep_id,
                        "freq": fq,
                    }
                )
        elif stage == "active" and b.get("line_status") == "line_completed":
            tb_reps = reps_by_tb.get((tid, did), [])
            done_this_wk = next(
                (
                    rp
                    for rp in reversed(tb_reps)
                    if (rp.get("status") == "done" or rp.get("no_progress"))
                    and ws_str <= date_str_cn(rp.get("submitted_at")) <= we_str
                ),
                None,
            )
            if is_all_scope or done_this_wk or done_ch_week:
                orders.append(
                    {
                        "order_type": "周期填报",
                        "dept_id": did,
                        "dept_name": b["dept_name"],
                        "done": True,
                        "no_progress": bool(done_this_wk and done_this_wk.get("no_progress")),
                        "status_label": "本部门已结项",
                        "executor_name": ex_nm,
                    }
                )
        elif done_ch_week:
            orders.append(
                {
                    "order_type": "任务变更",
                    "dept_id": did,
                    "dept_name": b["dept_name"],
                    "done": True,
                    "no_progress": False,
                    "status_label": "变更已审结",
                    "executor_name": ex_nm,
                }
            )

    weekly_tasks: list[dict] = []
    for tk in tasks or []:
        tid = int(tk["id"])
        has_my_todo_or_ack = bool(tid in my_todo_by_task or tid in acked_week_set)
        arch_d = str(tk.get("archived_date") or date_str_cn(tk.get("archived_at")) or "")
        if not is_all_scope and not has_my_todo_or_ack and tk.get("stage") == "archived" and (not arch_d or arch_d < ws_str):
            continue

        resp_branches = [
            b
            for b in (tk.get("resp_branches") or [])
            if filter_dept_id is None or int(b["dept_id"]) == int(filter_dept_id)
        ]
        if not resp_branches and not has_my_todo_or_ack:
            continue

        orders: list[dict] = []
        stage = str(tk.get("stage") or "")
        t_steps = steps_by_task.get(tid, [])

        task_ils = set(tk.get("issue_leaders") or [])
        is_leader_view = bool(viewer_role_mode == "leader" and viewer_username)
        is_viewer_issuer = bool(is_leader_view and viewer_username in task_ils)
        my_ll_dids = (
            {int(b["dept_id"]) for b in resp_branches if viewer_username in (b.get("lead_leaders") or [])}
            if is_leader_view
            else set()
        )
        # 仅在「领导驾驶舱视角 + 本人是该任务下达领导 + 并非本线牵头领导」时按 6 类精简应办口径判定
        issuer_strict_mode = bool(is_viewer_issuer)

        if issuer_strict_mode:
            # === 任务下达领导视角（仅计入本周本人须把关的 6 类事项；兼任牵头领导的支线仍按牵头口径） ===
            has_comp_active = bool(comp_active_by_task.get(tid))

            # ① 标准确认汇总终审（待审或本周已审结）
            my_acc_sum = [
                s
                for s in t_steps
                if s.get("stage") == "accept"
                and s.get("step_group") == "summary"
                and s.get("approver") == viewer_username
                and s.get("kind") == "approve"
            ]
            my_acc_active = next((s for s in my_acc_sum if s.get("status") in ("active", "pending")), None)
            my_acc_done_wk = next(
                (
                    s
                    for s in my_acc_sum
                    if s.get("status") == "approved"
                    and ws_str <= date_str_cn(s.get("acted_at")) <= we_str
                ),
                None,
            )
            if my_acc_active:
                orders.append(
                    {
                        "order_type": "标准确认",
                        "dept_id": 0,
                        "dept_name": tk.get("resp_dept_label") or "",
                        "done": False,
                        "no_progress": False,
                        "status_label": "待标准终审",
                        "executor_name": "",
                    }
                )
            elif my_acc_done_wk:
                orders.append(
                    {
                        "order_type": "标准确认",
                        "dept_id": 0,
                        "dept_name": tk.get("resp_dept_label") or "",
                        "done": True,
                        "no_progress": False,
                        "status_label": "标准已终审",
                        "executor_name": "",
                    }
                )

            # 支线级：本人兼牵头领导的支线 / ② 无牵头领导单级支线 / ③ 进入最后周期（到期周或超期）/ ⑤ 延期滞后异常升级 / ⑥ 变更
            tk_cat_fields = cat_fields_by_id.get(tk.get("category_id"), {})
            lead_leader_enabled = tk_cat_fields.get("lead_leader", True)
            for b in resp_branches:
                did = int(b["dept_id"])
                ex_nm = b.get("executor_name") or "待指派"
                br_lls = (b.get("lead_leaders") or []) if lead_leader_enabled else []
                if did in my_ll_dids or not br_lls:
                    # 本人直接兼任牵头或无牵头单级任务 -> 按常规周期口径（待承接阶段若是无牵头单级且已有审批单也计入）
                    if stage == "pending_accept":
                        my_br_acc = [
                            s
                            for s in t_steps
                            if s.get("stage") == "accept"
                            and int(s.get("dept_id") or 0) == did
                            and s.get("approver") == viewer_username
                        ]
                        if any(s.get("status") in ("active", "pending") for s in my_br_acc):
                            orders.append(
                                {
                                    "order_type": "标准确认",
                                    "dept_id": did,
                                    "dept_name": b["dept_name"],
                                    "done": False,
                                    "no_progress": False,
                                    "status_label": "待审核标准",
                                    "executor_name": ex_nm,
                                }
                            )
                        elif did in my_ll_dids:
                            ls = str(b.get("line_status") or "")
                            orders.append(
                                {
                                    "order_type": "标准确认",
                                    "dept_id": did,
                                    "dept_name": b["dept_name"],
                                    "done": ls == "branch_approved",
                                    "no_progress": False,
                                    "status_label": "标准已审" if ls == "branch_approved" else "待确认标准",
                                    "executor_name": ex_nm,
                                }
                            )
                        elif (tid, did) in my_approved_acc_tb:
                            orders.append(
                                {
                                    "order_type": "标准确认",
                                    "dept_id": did,
                                    "dept_name": b["dept_name"],
                                    "done": True,
                                    "no_progress": False,
                                    "status_label": "标准已审",
                                    "executor_name": ex_nm,
                                }
                            )
                    else:
                        _append_standard_branch_orders(tid, stage, orders, b, has_comp_active)
                    continue

                # 有其他牵头领导的两级支线：仅在 ③ 最后周期 / ⑤ 延期滞后异常升级 / ⑥ 变更 时计入下达领导应办
                ch_list = changes_by_tb.get((tid, did), [])
                pend_ch = next((c for c in ch_list if c.get("status") == "flow"), None)
                done_ch_wk = next(
                    (
                        c
                        for c in ch_list
                        if c.get("status") in ("approved", "rejected")
                        and ws_str <= date_str_cn(c.get("decided_at")) <= we_str
                    ),
                    None,
                )
                if pend_ch:
                    my_ch_steps = [
                        s
                        for s in t_steps
                        if s.get("stage") == "change"
                        and s.get("report_id") == pend_ch.get("id")
                        and s.get("approver") == viewer_username
                    ]
                    if my_ch_steps or tk_cat_fields.get("issue_leader", True):
                        my_ch_done = bool(
                            my_ch_steps
                            and any(s.get("status") == "approved" for s in my_ch_steps)
                            and not any(s.get("status") in ("active", "pending") for s in my_ch_steps)
                        )
                        orders.append(
                            {
                                "order_type": "任务变更",
                                "dept_id": did,
                                "dept_name": b["dept_name"],
                                "done": my_ch_done,
                                "no_progress": False,
                                "status_label": "变更已签待会签" if my_ch_done else "变更待审",
                                "executor_name": ex_nm,
                            }
                        )
                elif done_ch_wk:
                    my_ch_hist = any(
                        s.get("stage") == "change"
                        and s.get("report_id") == done_ch_wk.get("id")
                        and s.get("approver") == viewer_username
                        for s in t_steps
                    )
                    if my_ch_hist or tk_cat_fields.get("issue_leader", True):
                        orders.append(
                            {
                                "order_type": "任务变更",
                                "dept_id": did,
                                "dept_name": b["dept_name"],
                                "done": True,
                                "no_progress": False,
                                "status_label": "变更已审结",
                                "executor_name": ex_nm,
                            }
                        )

                if stage == "active" and b.get("line_status") == "active" and not has_comp_active:
                    tb_reps = reps_by_tb.get((tid, did), [])
                    week_reps = [
                        rp
                        for rp in tb_reps
                        if ws_str <= date_str_cn(rp.get("submitted_at")) <= we_str
                    ]
                    open_rej = next(
                        (
                            rp
                            for rp in reversed(tb_reps)
                            if rp.get("status") == "open" and int(rp["id"]) in rejected_report_ids
                        ),
                        None,
                    )
                    flow_rep = next((rp for rp in reversed(tb_reps) if rp.get("status") == "flow"), None)
                    acted_wk_rep = next(
                        (rp for rp in reversed(tb_reps) if int(rp["id"]) in acted_this_week_rep_ids),
                        None,
                    )
                    latest_wk_rep = (
                        open_rej
                        or flow_rep
                        or (week_reps[-1] if week_reps else None)
                        or acted_wk_rep
                        or (tb_reps[-1] if is_all_scope and tb_reps else None)
                    )

                    # ⑤ 延期/滞后异常升级（在途、被退回整改中、本周提交或本周审批）
                    abn_rep = next(
                        (
                            rp
                            for rp in reversed(tb_reps)
                            if rp.get("report_status") in ("延期", "滞后")
                            and (
                                rp.get("status") == "flow"
                                or (open_rej and rp.get("id") == open_rej.get("id"))
                                or (ws_str <= date_str_cn(rp.get("submitted_at")) <= we_str)
                                or int(rp["id"]) in acted_this_week_rep_ids
                            )
                        ),
                        None,
                    )
                    eff_dl = str(b.get("deadline") or tk.get("deadline") or "").strip()[:10]
                    dl_d = _safe_date(eff_dl)
                    is_last_cycle = bool(dl_d and dl_d <= week_end)

                    if abn_rep:
                        abn_rid = int(abn_rep["id"]) if abn_rep.get("id") is not None else None
                        is_abn_bounced = bool(open_rej and abn_rep.get("id") == open_rej.get("id"))
                        my_abn_done = bool(
                            not is_abn_bounced
                            and abn_rid is not None
                            and abn_rid in my_approved_rep_ids
                            and abn_rid not in my_open_rep_ids
                        )
                        abn_done = bool(not is_abn_bounced and (abn_rep.get("status") == "done" or my_abn_done))
                        abn_lbl = (
                            "退回整改待重提"
                            if is_abn_bounced
                            else ("异常已审结" if abn_done else f"{abn_rep.get('report_status')}待审")
                        )
                        orders.append(
                            {
                                "order_type": "异常升级",
                                "dept_id": did,
                                "dept_name": b["dept_name"],
                                "done": abn_done,
                                "no_progress": False,
                                "status_label": abn_lbl,
                                "executor_name": ex_nm,
                                "report_id": abn_rep.get("id"),
                            }
                        )
                    elif is_last_cycle or is_all_scope:
                        lc_rid = int(latest_wk_rep["id"]) if latest_wk_rep and latest_wk_rep.get("id") is not None else None
                        is_lc_bounced = bool(open_rej)
                        is_no_prog = bool(not is_lc_bounced and latest_wk_rep and latest_wk_rep.get("no_progress"))
                        my_lc_done = bool(
                            not is_lc_bounced
                            and lc_rid is not None
                            and lc_rid in my_approved_rep_ids
                            and lc_rid not in my_open_rep_ids
                        )
                        is_done_rep = bool(
                            not is_lc_bounced
                            and latest_wk_rep
                            and (latest_wk_rep.get("status") == "done" or is_no_prog or my_lc_done)
                        )
                        is_flow = bool(not is_lc_bounced and latest_wk_rep and latest_wk_rep.get("status") == "flow")
                        lbl = (
                            "退回整改待重提"
                            if is_lc_bounced
                            else (
                                "无进展办结"
                                if is_no_prog
                                else (
                                    "已审结"
                                    if is_done_rep
                                    else ("待终审把关" if is_flow else ("到期周待报" if is_last_cycle else "推进中"))
                                )
                            )
                        )
                        orders.append(
                            {
                                "order_type": "到期周把关" if is_last_cycle else "全量跟踪",
                                "dept_id": did,
                                "dept_name": b["dept_name"],
                                "done": is_done_rep,
                                "no_progress": is_no_prog,
                                "status_label": lbl,
                                "executor_name": ex_nm,
                                "report_id": latest_wk_rep.get("id") if latest_wk_rep else None,
                            }
                        )

            # ④ 提前办结待销项终审（或本周已销项归档）
            if stage == "active" and has_comp_active:
                comp_steps_all = [s for s in t_steps if s.get("stage") == "completion"]
                latest_comp_round = max((int(s.get("round") or 0) for s in comp_steps_all), default=0)
                my_comp_cur = [
                    s
                    for s in comp_steps_all
                    if int(s.get("round") or 0) == latest_comp_round and s.get("approver") == viewer_username
                ]
                my_comp_done = bool(
                    my_comp_cur
                    and any(s.get("status") == "approved" for s in my_comp_cur)
                    and not any(s.get("status") in ("active", "pending") for s in my_comp_cur)
                )
                orders.append(
                    {
                        "order_type": "销项归档",
                        "dept_id": 0,
                        "dept_name": tk.get("resp_dept_label") or "",
                        "done": my_comp_done,
                        "no_progress": False,
                        "status_label": "已评定待会签" if my_comp_done else "待销项评定",
                        "executor_name": "",
                    }
                )
            elif stage == "archived" and (is_all_scope or (arch_d and ws_str <= arch_d <= we_str)):
                orders.append(
                    {
                        "order_type": "销项归档",
                        "dept_id": 0,
                        "dept_name": tk.get("resp_dept_label") or "",
                        "done": True,
                        "no_progress": False,
                        "status_label": "已销项归档",
                        "executor_name": "",
                    }
                )

            # ⑥ 牵头领导阶段专报 & 专项考核
            for lr in lr_by_task.get(tid, []):
                targets = _jload_list(lr.get("target_leaders"))
                if viewer_username not in targets:
                    continue
                if lr.get("status") == "pending":
                    orders.append(
                        {
                            "order_type": "阶段汇报",
                            "dept_id": 0,
                            "dept_name": tk.get("resp_dept_label") or "",
                            "done": False,
                            "no_progress": False,
                            "status_label": "待审阅专报",
                            "executor_name": "",
                        }
                    )
                elif lr.get("status") == "reviewed" and ws_str <= date_str_cn(lr.get("replied_at")) <= we_str:
                    orders.append(
                        {
                            "order_type": "阶段汇报",
                            "dept_id": 0,
                            "dept_name": tk.get("resp_dept_label") or "",
                            "done": True,
                            "no_progress": False,
                            "status_label": "专报已阅",
                            "executor_name": "",
                        }
                    )
            for asr in assess_by_task.get(tid, []):
                my_as_steps = [
                    s
                    for s in t_steps
                    if s.get("stage") == "assess"
                    and s.get("report_id") == asr.get("id")
                    and s.get("approver") == viewer_username
                ]
                if not my_as_steps:
                    continue
                if asr.get("status") == "flow":
                    my_as_done = bool(
                        any(s.get("status") == "approved" for s in my_as_steps)
                        and not any(s.get("status") in ("active", "pending") for s in my_as_steps)
                    )
                    orders.append(
                        {
                            "order_type": "任务考核",
                            "dept_id": 0,
                            "dept_name": tk.get("resp_dept_label") or "",
                            "done": my_as_done,
                            "no_progress": False,
                            "status_label": "考核已签待会签" if my_as_done else "考核待签批",
                            "executor_name": "",
                        }
                    )
                elif asr.get("status") in ("archived", "rejected") and ws_str <= date_str_cn(asr.get("decided_at")) <= we_str:
                    orders.append(
                        {
                            "order_type": "任务考核",
                            "dept_id": 0,
                            "dept_name": tk.get("resp_dept_label") or "",
                            "done": True,
                            "no_progress": False,
                            "status_label": "考核已审结",
                            "executor_name": "",
                        }
                    )
        else:
            # === 部门中心 / 督办专责 / 牵头领导常规执行履约口径 ===
            if stage == "pending_accept":
                for b in resp_branches:
                    ls = str(b.get("line_status") or "")
                    ex_nm = b.get("executor_name") or "待指派"
                    if ls in ("pending_assign", "returned_inspector"):
                        orders.append(
                            {
                                "order_type": "指派执行人",
                                "dept_id": b["dept_id"],
                                "dept_name": b["dept_name"],
                                "done": False,
                                "no_progress": False,
                                "status_label": "退回专责" if ls == "returned_inspector" else "待指派执行人",
                                "executor_name": ex_nm,
                            }
                        )
                    elif ls in ("pending_plan", "rejected"):
                        orders.append(
                            {
                                "order_type": "标准确认",
                                "dept_id": b["dept_id"],
                                "dept_name": b["dept_name"],
                                "done": False,
                                "no_progress": False,
                                "status_label": "退回确认标准" if ls == "rejected" else "待确认完成标准",
                                "executor_name": ex_nm,
                            }
                        )
                    elif ls == "pending_accept":
                        did_b = int(b["dept_id"])
                        acc_done = False
                        if role_mode == "personal":
                            acc_done = bool(
                                (tid, did_b) not in my_open_acc_tb
                                and (
                                    (viewer_username and b.get("executor") == viewer_username)
                                    or (tid, did_b) in my_approved_acc_tb
                                )
                            )
                        elif role_mode == "dept":
                            acc_done = bool(
                                (tid, did_b) not in dept_active_acc_tb
                                and (tid, did_b) not in my_open_acc_tb
                            )
                        elif role_mode == "leader":
                            acc_done = bool(
                                (tid, did_b) in my_approved_acc_tb
                                and (tid, did_b) not in my_open_acc_tb
                            )
                        orders.append(
                            {
                                "order_type": "标准确认",
                                "dept_id": b["dept_id"],
                                "dept_name": b["dept_name"],
                                "done": acc_done,
                                "no_progress": False,
                                "status_label": "标准已审" if acc_done and role_mode == "leader" else ("已提标准待审" if acc_done else "标准审核中"),
                                "executor_name": ex_nm,
                            }
                        )
                    elif ls == "branch_approved":
                        did_b = int(b["dept_id"])
                        if role_mode in ("personal", "dept", "leader"):
                            br_done = (tid, 0) not in my_open_acc_tb and (tid, did_b) not in my_open_acc_tb
                        else:
                            sum_pending = comp_active_by_task.get(tid) or accept_summary_pending.get(tid) or (filter_dept_id is None)
                            br_done = not sum_pending
                        orders.append(
                            {
                                "order_type": "标准确认",
                                "dept_id": b["dept_id"],
                                "dept_name": b["dept_name"],
                                "done": br_done,
                                "no_progress": False,
                                "status_label": "标准已审" if br_done and role_mode == "leader" else ("本部门已审" if br_done else "待汇总终审"),
                                "executor_name": ex_nm,
                            }
                        )
            else:
                has_comp_active = bool(comp_active_by_task.get(tid))
                for b in resp_branches:
                    _append_standard_branch_orders(tid, stage, orders, b, has_comp_active)

                if stage == "active" and has_comp_active:
                    comp_done = False
                    if role_mode == "personal":
                        comp_done = bool(
                            tid not in my_open_comp_tids
                            and (
                                tid in my_approved_comp_tids
                                or any(viewer_username and b.get("executor") == viewer_username for b in resp_branches)
                            )
                        )
                    elif role_mode == "dept":
                        comp_done = bool(tid not in dept_active_comp_tids and tid not in my_open_comp_tids)
                    elif role_mode == "leader":
                        comp_done = bool(tid in my_approved_comp_tids and tid not in my_open_comp_tids)
                    orders.append(
                        {
                            "order_type": "销项归档",
                            "dept_id": 0,
                            "dept_name": tk.get("resp_dept_label") or "",
                            "done": comp_done,
                            "no_progress": False,
                            "status_label": "已提销项待评" if comp_done else "待销项评定",
                            "executor_name": "",
                        }
                    )
                elif stage == "archived" and (is_all_scope or (arch_d and ws_str <= arch_d <= we_str)):
                    orders.append(
                        {
                            "order_type": "销项归档",
                            "dept_id": 0,
                            "dept_name": tk.get("resp_dept_label") or "",
                            "done": True,
                            "no_progress": False,
                            "status_label": "已销项归档",
                            "executor_name": "",
                        }
                    )

        # 闭环兜底：凡当前停留在「待我处理」的任务必纳入应办分母且标记未办；本周刚签收要求/提醒且无其他未办者记已办
        t_todos = my_todo_by_task.get(tid) or []
        if t_todos:
            if not orders or all(o["done"] for o in orders):
                kind_labels = {
                    "directive": ("工作要求", "待签收要求"),
                    "return_notice": ("退回提醒", "待确认知晓"),
                    "branch_assign": ("指派执行人", "待指派执行人"),
                    "branch_returned": ("退回重派", "退回待处理"),
                    "assess_approve": ("任务考核", "考核待签批"),
                    "leader_report_review": ("阶段汇报", "待审阅专报"),
                }
                seen_k: set[tuple[str, int]] = set()
                for td in t_todos:
                    kd = str(td.get("kind") or "")
                    did_td = int(td.get("dept_id") or 0)
                    if (kd, did_td) in seen_k:
                        continue
                    seen_k.add((kd, did_td))
                    ot, sl = kind_labels.get(kd, ("待我处理", "待我处理"))
                    orders.append(
                        {
                            "order_type": ot,
                            "dept_id": did_td,
                            "dept_name": td.get("dept_name") or tk.get("resp_dept_label") or "",
                            "done": False,
                            "no_progress": False,
                            "status_label": sl,
                            "executor_name": "",
                        }
                    )
        elif not orders and tid in acked_week_set:
            orders.append(
                {
                    "order_type": "要求签收",
                    "dept_id": 0,
                    "dept_name": tk.get("resp_dept_label") or "",
                    "done": True,
                    "no_progress": False,
                    "status_label": "已确认知晓",
                    "executor_name": "",
                }
            )

        if not orders:
            continue
        task_done = all(o["done"] for o in orders) and not t_todos
        weekly_tasks.append(
            {
                "task_id": tid,
                "code": tk["code"],
                "display_code": tk["display_code"],
                "title": tk["title"],
                "category_id": tk["category_id"],
                "category_name": tk["category_name"],
                "stage": stage,
                "flow_stage": tk.get("flow_stage") or "active",
                "is_my_lead": bool(tk.get("is_my_lead")),
                "resp_dept_ids": tk.get("resp_dept_ids") or [],
                "resp_dept_label": tk.get("resp_dept_label") or "",
                "deadline": tk.get("deadline") or "",
                "done": task_done,
                "done_orders": sum(1 for o in orders if o["done"]),
                "total_orders": len(orders),
                "orders": orders,
            }
        )
    return weekly_tasks


def _collect_cockpit_slice(
    username: str,
    *,
    force_company_readonly: bool = False,
    force_dept_scope: bool = False,
    force_leader_scope: bool = False,
) -> dict:
    """构建两级驾驶舱一屏六区完整切片：
    - 全盘任务严格以唯一固定 `code` 去重（1 单 = 1 项），included=false 自动排除；
    - 部门排行与部门中心驾驶舱严格分离 `resp`（主办履约）与 `coop`（配合协同）两本账，绝不混加；
    - 分管领导默认实施严格 本人下达 ∪ 本人牵头 视野隔离；仅在显式开通 company_readonly_view 且传 view_mode=company 时开放全公司只读监督视野。
    """
    today = today_cn()
    today_iso = today.isoformat()
    week_start = today - datetime.timedelta(days=today.weekday())
    week_end = week_start + datetime.timedelta(days=6)
    month_start = today.replace(day=1)
    month_end = today.replace(day=_cal.monthrange(today.year, today.month)[1])

    org = _org_map()
    enabled_depts = [
        {
            "id": d["id"],
            "name": d["name"],
            "dept_tag": d.get("dept_tag") or d["name"],
            "sort_no": d.get("sort_no", 0),
        }
        for d in org["departments"]
        if d.get("enabled", True)
    ]
    dept_names = {d["id"]: d["name"] for d in org["departments"]}
    members_map = _load_sup_members_map()
    real_names = _real_names_map()

    inspectors = _inspectors()
    has_crv = _has_company_readonly_view(username)
    is_comp = bool(username in inspectors)
    is_readonly_comp = bool(not is_comp and force_company_readonly and has_crv)
    is_leader_role = _has_leader_role(username)
    my_mgmt_depts = _my_head_depts(username) | _my_admin_depts(username) | _my_supervisor_depts(username)
    my_member_depts = _user_member_depts(username)

    with engine.connect() as conn:
        cat_rows = conn.execute(
            text(
                "SELECT id, name, code, enabled, sort_no, in_cockpit_chart, config"
                " FROM sup_categories ORDER BY sort_no, id"
            )
        ).mappings().all()
        all_task_rows = conn.execute(
            text("SELECT * FROM sup_tasks ORDER BY id DESC")
        ).mappings().all()
        from app.ledger_sync import is_task_soft_deleted

        task_rows = [r for r in all_task_rows if not is_task_soft_deleted(r)]
        excluded_task_rows = []
        line_rows = conn.execute(
            text(
                "SELECT * FROM sup_task_depts"
                " ORDER BY CASE WHEN kind = 'resp' THEN 0 ELSE 1 END, id"
            )
        ).mappings().all()
        rep_rows = conn.execute(
            text("SELECT * FROM sup_reports WHERE status != 'voided' ORDER BY id")
        ).mappings().all()
        all_step_rows = conn.execute(
            text("SELECT * FROM sup_steps ORDER BY id")
        ).mappings().all()
        active_rep_steps = [
            s for s in all_step_rows if s["stage"] == "report" and s["status"] == "active"
        ]
        change_rows = (
            conn.execute(text("SELECT * FROM sup_changes ORDER BY id")).mappings().all()
            if sa.inspect(conn).has_table("sup_changes")
            else []
        )
        lr_rows = (
            conn.execute(text("SELECT * FROM sup_leader_reports ORDER BY id")).mappings().all()
            if sa.inspect(conn).has_table("sup_leader_reports")
            else []
        )
        assess_rows = (
            conn.execute(text("SELECT * FROM sup_assessments ORDER BY id")).mappings().all()
            if sa.inspect(conn).has_table("sup_assessments")
            else []
        )
        acked_tids_week: set[int] = set()
        ws_iso_q = week_start.isoformat()
        we_iso_q = week_end.isoformat()
        if sa.inspect(conn).has_table("sup_directive_targets") and sa.inspect(conn).has_table("sup_directives"):
            for ar in conn.execute(
                text(
                    "SELECT d.task_id, dt.acked_at FROM sup_directive_targets dt"
                    " JOIN sup_directives d ON d.id = dt.directive_id"
                    " WHERE dt.username = :u AND dt.acked_at IS NOT NULL"
                ),
                {"u": username},
            ).mappings().all():
                if ws_iso_q <= date_str_cn(ar.get("acked_at")) <= we_iso_q:
                    acked_tids_week.add(int(ar["task_id"]))
        if sa.inspect(conn).has_table("sup_task_notices"):
            for ar in conn.execute(
                text(
                    "SELECT task_id, acked_at FROM sup_task_notices"
                    " WHERE target_username = :u AND acked_at IS NOT NULL"
                ),
                {"u": username},
            ).mappings().all():
                if ws_iso_q <= date_str_cn(ar.get("acked_at")) <= we_iso_q:
                    acked_tids_week.add(int(ar["task_id"]))
        qc_issue_cnt = (
            conn.execute(
                text("SELECT COUNT(*) FROM sup_report_checks WHERE has_issue = true")
            ).scalar()
            or 0
        )
        dict_rows = get_l1_l2_dict_rows(conn)

    categories = []
    cat_by_id = {}
    for cr in cat_rows:
        cfg = normalize_category_config(_jload_dict(cr["config"]), bool(cr["in_cockpit_chart"]))
        c_obj = {
            "id": cr["id"],
            "name": cr["name"],
            "code": cr["code"],
            "enabled": bool(cr["enabled"]),
            "sort_no": int(cr["sort_no"] or 100),
            "in_cockpit_chart": bool(cfg["in_cockpit_chart"]),
            "cockpit_collapse": bool(cfg["cockpit_collapse"]),
            "default_freq": cfg["default_freq"],
            "keywords": cfg.get("keywords") or [],
            "fields": cfg["fields"],
        }
        categories.append(c_obj)
        cat_by_id[cr["id"]] = c_obj

    lines_by_task: dict[int, list] = {}
    for lr in line_rows:
        lines_by_task.setdefault(lr["task_id"], []).append(lr)

    # 判断分管领导角色：被登记为部门分管领导，或在任一任务担任牵头领导/下达领导
    is_task_leader = False
    pending_chg_tids = {int(c["task_id"]) for c in change_rows if c.get("status") == "flow"}
    active_comp_tids = {
        int(s["task_id"])
        for s in all_step_rows
        if s.get("stage") == "completion" and s.get("status") in ("active", "pending")
    }

    for tr in task_rows:
        if username in _jload_list(tr.get("issue_leaders")) or tr["issue_leader"] == username:
            is_task_leader = True
            break
        for lr in lines_by_task.get(tr["id"], []):
            if username in line_leaders(lr):
                is_task_leader = True
                break
        if is_task_leader:
            break

    lock_depts = my_mgmt_depts or my_member_depts
    if force_dept_scope and my_mgmt_depts:
        scope_type = "dept"
        default_leader_filter = "dept"
        lock_depts = my_mgmt_depts
    elif force_leader_scope:
        scope_type = "leader"
        default_leader_filter = "mine"
    elif is_comp or is_readonly_comp:
        scope_type = "company"
        default_leader_filter = "all"
    elif is_leader_role or is_task_leader:
        scope_type = "leader"
        default_leader_filter = "mine"
    else:
        scope_type = "dept"
        default_leader_filter = "dept"

    # 按唯一 code 去重构建任务切片（所有领导平等实施严格 本人下达 ∪ 本人牵头 视野隔离）
    raw_my_todos = _my_todos(username)
    my_todo_tids_all = {int(td["task_id"]) for td in raw_my_todos if td.get("task_id") is not None}
    my_any_step_tids = {
        int(s["task_id"])
        for s in all_step_rows
        if s.get("approver") == username and s.get("status") in ("active", "pending", "approved")
    }
    seen_codes: set[str] = set()
    tasks_out: list[dict] = []
    vis_task_ids: set[int] = set()
    vis_branch_keys: set[tuple[int, int]] = set()
    involved_vis_depts: set[int] = set()

    for tr in task_rows:
        code = tr["code"]
        if code in seen_codes:
            continue
        t_lines = lines_by_task.get(tr["id"], [])
        involved_depts = {l["dept_id"] for l in t_lines}

        if scope_type == "dept":
            in_dept_or_exec = bool(
                (involved_depts & lock_depts)
                or any(l.get("executor") == username for l in t_lines)
            )
            in_personal_cross = bool(
                not force_dept_scope
                and (
                    int(tr["id"]) in my_todo_tids_all
                    or int(tr["id"]) in acked_tids_week
                    or int(tr["id"]) in my_any_step_tids
                )
            )
            if not (in_dept_or_exec or in_personal_cross):
                continue

        issue_leaders = _jload_list(tr.get("issue_leaders"))
        if not issue_leaders and tr.get("issue_leader"):
            issue_leaders = [tr["issue_leader"]]

        is_my_issue = bool(username in issue_leaders)
        is_my_branch_lead = any(
            username in line_leaders(l) for l in t_lines if str(l.get("kind") or "resp") == "resp"
        )
        is_my_lead = bool(is_my_issue or is_my_branch_lead)
        is_my_mgmt_or_exec = bool(
            (involved_depts & my_mgmt_depts)
            or any(l.get("executor") == username for l in t_lines)
        )

        if force_leader_scope:
            if not is_my_lead:
                continue
        elif scope_type == "leader" and not (is_my_lead or is_my_mgmt_or_exec):
            continue

        # 跨中心会办场景下：非本单任务下达领导的牵头领导，仅查看本人担任牵头领导的主办支线（领导驾驶舱严禁混入部门/执行人任务）
        if force_leader_scope and not is_my_issue:
            visible_lines = [
                l
                for l in t_lines
                if str(l.get("kind") or "resp") == "resp" and username in line_leaders(l)
            ]
        elif scope_type == "leader" and not is_my_issue:
            visible_lines = [
                l
                for l in t_lines
                if (
                    (str(l.get("kind") or "resp") == "resp" and username in line_leaders(l))
                    or (l["dept_id"] in my_mgmt_depts)
                    or (l.get("executor") == username)
                )
            ]
        elif scope_type == "dept":
            visible_lines = [
                l
                for l in t_lines
                if l["dept_id"] in lock_depts or l.get("executor") == username
            ]
        else:
            visible_lines = t_lines

        seen_codes.add(code)
        vis_task_ids.add(tr["id"])
        for l in visible_lines:
            vis_branch_keys.add((tr["id"], l["dept_id"]))
            involved_vis_depts.add(l["dept_id"])

        resp_branches = []
        coop_branches = []
        for l in visible_lines:
            dl = l["deadline"] or ""
            b_st = evaluate_branch_state(l, task_stage=tr["stage"], today_iso=today_iso)
            ex_u = l["executor"] or ""
            m_info = members_map.get(ex_u) or {}
            resolved_dept_tag = (
                dept_names.get(l["dept_id"])
                or m_info.get("dept_tag")
                or UNASSIGNED_DEPT_LABEL
            )
            is_coop_b = str(l.get("kind") or "resp") == "coop"
            br_lls = [] if is_coop_b else line_leaders(l)
            eff_lls = [] if is_coop_b else (br_lls if br_lls else list(issue_leaders))
            ms_info = (
                {
                    "milestones": [],
                    "milestone_total_count": 0,
                    "milestone_done_count": 0,
                    "milestone_overdue": False,
                    "next_milestone": None,
                }
                if is_coop_b
                else summarize_milestones(l.get("milestones"), today_iso, branch_done=b_st["done"])
            )
            coop_note_val = str(l.get("coop_note") or "") if is_coop_b else ""
            b_item = {
                "dept_id": l["dept_id"] if l["dept_id"] in dept_names else 0,
                "dept_name": resolved_dept_tag,
                "dept_tag": resolved_dept_tag,
                "kind": l["kind"],
                "executor": ex_u,
                "executor_name": real_names.get(ex_u, ex_u) if ex_u else "待指派",
                "supervisor_head": "" if is_coop_b else (l.get("supervisor_head") or ""),
                "dept_head": l.get("dept_head") or "",
                "dept_admin": l.get("dept_admin") or "",
                "lead_leaders": br_lls,
                "effective_leaders": eff_lls,
                "line_status": b_st["line_status"],
                "done": b_st["done"],
                "overdue": b_st["overdue"],
                "deadline": "" if is_coop_b else dl,
                "freq": "" if is_coop_b else (l.get("freq") or "weekly"),
                "standard": "" if is_coop_b else (l.get("standard") or l.get("accept_criteria") or ""),
                "progress_pct": None if is_coop_b else l.get("progress_pct"),
                "progress_note": coop_note_val if is_coop_b else (l.get("progress_note") or ""),
                "coop_note": coop_note_val,
                "coop_note_by": str(l.get("coop_note_by") or "") if is_coop_b else "",
                "coop_note_at": str(l.get("coop_note_at") or "") if is_coop_b else "",
                "mreport_sync_hint": None if is_coop_b else parse_optional_json_dict(l.get("mreport_sync_hint")),
                "milestones": ms_info["milestones"],
                "milestone_total_count": ms_info["milestone_total_count"],
                "milestone_done_count": ms_info["milestone_done_count"],
                "milestone_overdue": ms_info["milestone_overdue"],
                "next_milestone": ms_info["next_milestone"],
                "report_status": "" if is_coop_b else (l.get("report_status") or "推进中"),
                "completed_date": "" if is_coop_b else str(l.get("completed_date") or ""),
                "score": "" if is_coop_b else (l.get("score") or ""),
                "acked_at": str(l.get("acked_at") or ""),
                "acked_by": l.get("acked_by") or "",
            }
            if l["kind"] == "resp":
                resp_branches.append(b_item)
            else:
                coop_branches.append(b_item)

        t_dl = tr["deadline"] or ""
        t_state = evaluate_task_state(
            tr,
            resp_branches + coop_branches,
            dept_names=dept_names,
            today_iso=today_iso,
        )
        t_done = t_state["done"]
        t_overdue = t_state["overdue"]
        t_coop_lag = t_state["coop_lag"]
        overdue_resp = t_state["overdue_resp_depts"]
        coop_lag = t_state["coop_lag_depts"]
        cat_info = cat_by_id.get(tr["category_id"]) or {}

        task_lead_leaders: list[str] = []
        task_eff_leaders: list[str] = []
        for b in resp_branches:
            for u in b.get("lead_leaders") or []:
                if u and u not in task_lead_leaders:
                    task_lead_leaders.append(u)
            for u in b.get("effective_leaders") or []:
                if u and u not in task_eff_leaders:
                    task_eff_leaders.append(u)
        if not task_eff_leaders:
            task_eff_leaders = list(issue_leaders)
        coop_lead_leaders: list[str] = []
        lead_leader_names = [real_names.get(u, u) for u in task_lead_leaders]
        resp_comp_dates = [b["completed_date"] for b in resp_branches if b.get("completed_date")]
        task_comp_date = (
            max(resp_comp_dates)
            if resp_comp_dates
            else (date_str_cn(tr.get("archived_at")) if t_done else "")
        )
        t_ms_total = sum(int(b.get("milestone_total_count") or 0) for b in resp_branches)
        t_ms_done = sum(int(b.get("milestone_done_count") or 0) for b in resp_branches)
        t_ms_overdue = bool((not t_done) and any(b.get("milestone_overdue") for b in resp_branches))
        t_next_cands = [
            b["next_milestone"]
            for b in resp_branches
            if b.get("next_milestone")
        ]
        t_next_ms = (
            sorted(t_next_cands, key=lambda x: (x.get("due_date") or "9999-99-99"))[0]
            if t_next_cands
            else None
        )

        tasks_out.append(
            {
                "id": tr["id"],
                "code": code,
                "display_code": format_display_code(tr),
                "seq_no": tr.get("seq_no") or tr["seq"],
                "title": tr["title"],
                "category_id": tr["category_id"],
                "category_name": cat_info.get("name") or "",
                "in_cockpit_chart": bool(cat_info.get("in_cockpit_chart", True)),
                "cockpit_collapse": bool(cat_info.get("cockpit_collapse", False)),
                "l1_name": tr.get("l1_name") or "",
                "l2_name": tr.get("l2_name") or "",
                "l3_name": tr.get("l3_name") or "",
                "l1_cat": tr.get("l1_name") or "",
                "l2_cat": tr.get("l2_name") or "",
                "l3_cat": tr.get("l3_name") or "",
                "stage": tr["stage"],
                "flow_stage": compute_flow_stage(
                    tr,
                    has_pending_change=(tr["id"] in pending_chg_tids),
                    has_active_completion=(tr["id"] in active_comp_tids),
                ),
                "status": tr["status"] or "推进中",
                "done": t_done,
                "overdue": t_overdue,
                "coop_lag": t_coop_lag,
                "overdue_resp_depts": overdue_resp,
                "coop_lag_depts": coop_lag,
                "lagging_coop_depts": coop_lag,
                "milestone_total_count": t_ms_total,
                "milestone_done_count": t_ms_done,
                "milestone_overdue": t_ms_overdue,
                "next_milestone": t_next_ms,
                "progress_pct": tr.get("progress_pct"),
                "resp_progress_pct": tr.get("progress_pct"),
                "coop_progress_pct": tr.get("coop_progress_pct"),
                "progress": tr.get("progress") or "",
                "assign_date": tr["assign_date"] or "",
                "deadline": t_dl,
                "created_at": date_str_cn(tr.get("created_at")),
                "activated_at": date_str_cn(tr.get("activated_at") or tr.get("created_at")),
                "archived_at": date_str_cn(tr.get("archived_at")),
                "archived_date": date_str_cn(tr.get("archived_at")),
                "completed_date": task_comp_date,
                "lead_leaders": task_lead_leaders,
                "effective_leaders": task_eff_leaders,
                "lead_leader_names": lead_leader_names,
                "lead_leader_label": "、".join(lead_leader_names),
                "coop_lead_leaders": coop_lead_leaders,
                "issue_leaders": issue_leaders,
                "issue_leader_names": [real_names.get(u, u) for u in issue_leaders],
                "is_my_lead": is_my_lead,
                "dual_lead": len(resp_branches) > 1,
                "dept_ids": [b["dept_id"] for b in resp_branches],
                "assist_ids": [b["dept_id"] for b in coop_branches],
                "resp_dept_ids": [b["dept_id"] for b in resp_branches],
                "coop_dept_ids": [b["dept_id"] for b in coop_branches],
                "resp_dept_label": "、".join(b["dept_name"] for b in resp_branches),
                "coop_dept_label": "、".join(b["dept_name"] for b in coop_branches),
                "resp_branches": resp_branches,
                "coop_branches": coop_branches,
            }
        )

    excluded_count = 0
    seen_excluded_codes: set[str] = set()
    for er in excluded_task_rows:
        ecode = er["code"]
        if ecode in seen_codes or ecode in seen_excluded_codes:
            continue
        e_lines = lines_by_task.get(er["id"], [])
        e_depts = {l["dept_id"] for l in e_lines}
        if scope_type == "dept" and not (e_depts & lock_depts):
            continue
        if scope_type == "leader":
            e_issue = _jload_list(er.get("issue_leaders")) or ([er["issue_leader"]] if er.get("issue_leader") else [])
            e_my = bool(
                username in e_issue
                or any(username in line_leaders(l) for l in e_lines if str(l.get("kind") or "resp") == "resp")
            )
            if not e_my:
                continue
        seen_excluded_codes.add(ecode)
        excluded_count += 1

    month_end_iso = month_end.isoformat()

    def _risk_sort_key(t: dict) -> tuple:
        if t["done"]:
            rank = 5
        elif t["overdue"]:
            rank = 0
        elif t.get("coop_lag"):
            rank = 1
        elif t["stage"] == "active" and t["deadline"] and today_iso <= t["deadline"] <= month_end_iso:
            rank = 2
        elif t["stage"] == "active":
            rank = 3
        else:
            rank = 4
        return (rank, t["deadline"] or "9999-99-99", -t["id"])

    tasks_out.sort(key=_risk_sort_key)

    task_map = {t["id"]: t for t in tasks_out}
    rep_step_for_me = {
        s["report_id"]: s["id"]
        for s in active_rep_steps
        if s["approver"] == username and s["report_id"]
    }
    line_map = {(l["task_id"], l["dept_id"]): l for l in line_rows}

    # 本周期应办提醒单与全量履约台账 report_ledger（支撑前端按分管/部门/类别/执行人实时重算按时反馈率）
    due_this_week = []
    report_ledger = []
    total_sched_reps = 0
    on_time_reps = 0
    late_reps = 0

    for rp in rep_rows:
        tid = rp["task_id"]
        if (
            tid not in vis_task_ids
            or rp["period_kind"] == "import"
            or rp["status"] == "voided"
            or rp.get("report_status") == "已作废"
        ):
            continue
        if (tid, rp["dept_id"]) not in vis_branch_keys:
            continue
        tk = task_map[tid]
        ln = line_map.get((tid, rp["dept_id"]))
        l_st = (ln["line_status"] if ln else "") or ""
        b_kind = (ln["kind"] if ln else "resp") or "resp"
        if b_kind == "coop":
            continue
        if rp["status"] == "open" and (tk["stage"] != "active" or l_st != "active"):
            continue
        ex_u = (ln["executor"] if ln else "") or ""
        ex_nm = real_names.get(ex_u, ex_u) if ex_u else "待指派"
        submitted = bool(rp["submitted_at"] is not None or rp["status"] in ("flow", "done"))
        is_late = bool(rp["late"])
        is_on_time = bool(not is_late and (submitted or str(rp["period_end"] or "") >= today_iso))

        total_sched_reps += 1
        if is_late:
            late_reps += 1
        elif is_on_time:
            on_time_reps += 1

        report_ledger.append(
            {
                "report_id": rp["id"],
                "task_id": tid,
                "code": tk["code"],
                "display_code": tk["display_code"],
                "category_id": tk["category_id"],
                "is_my_lead": tk["is_my_lead"],
                "dept_id": rp["dept_id"] if rp["dept_id"] in dept_names else 0,
                "dept_name": dept_names.get(rp["dept_id"], UNASSIGNED_DEPT_LABEL),
                "kind": b_kind,
                "branch_kind": b_kind,
                "executor": ex_u,
                "executor_name": ex_nm,
                "period_kind": rp["period_kind"],
                "period_start": rp["period_start"],
                "period_end": rp["period_end"],
                "submitted": submitted,
                "reported": submitted,
                "late": is_late,
                "on_time": is_on_time,
                "status": rp["status"],
            }
        )

        if tk["stage"] != "active" or l_st in ("line_completed", "archived"):
            continue

        pe = _safe_date(rp["period_end"])
        ps = _safe_date(rp["period_start"])
        sub_d = _safe_date(date_str_cn(rp.get("submitted_at")))
        in_this_week = bool(
            (pe and week_start <= pe <= week_end)
            or (ps and week_start <= ps <= week_end)
            or (sub_d and week_start <= sub_d <= week_end)
        )
        in_cur_period = bool(ps and pe and ps <= today <= pe)
        is_pending_cycle = rp["status"] in ("open", "flow")
        if in_this_week or in_cur_period or is_pending_cycle:
            due_this_week.append(
                {
                    "report_id": rp["id"],
                    "task_id": tid,
                    "code": tk["code"],
                    "display_code": tk["display_code"],
                    "title": tk["title"],
                    "category_id": tk["category_id"],
                    "category_name": tk["category_name"],
                    "cockpit_collapse": tk["cockpit_collapse"],
                    "is_my_lead": tk["is_my_lead"],
                    "dept_id": rp["dept_id"] if rp["dept_id"] in dept_names else 0,
                    "dept_name": dept_names.get(rp["dept_id"], UNASSIGNED_DEPT_LABEL),
                    "kind": b_kind,
                    "branch_kind": b_kind,
                    "executor": ex_u,
                    "executor_name": ex_nm,
                    "period_kind": rp["period_kind"],
                    "period_start": rp["period_start"],
                    "period_end": rp["period_end"],
                    "status": rp["status"],
                    "submitted": submitted,
                    "reported": submitted,
                    "late": is_late,
                    "on_time": is_on_time,
                    "report_status": rp["report_status"] or ("待填报" if rp["status"] == "open" else "推进中"),
                    "standard": (ln.get("standard") or ln.get("accept_criteria") or "") if ln else "",
                    "progress_pct": rp["progress_pct"],
                    "progress_note": rp["progress_note"] or "",
                    "completed_date": str(rp.get("completed_date") or ""),
                    "offline_reported": bool(rp.get("offline_reported")),
                    "no_progress": bool(rp.get("no_progress")),
                    "my_step_id": rep_step_for_me.get(rp["id"]),
                }
            )

    covered_cur_cycle = {
        (int(item["task_id"]), int(item["dept_id"]))
        for item in due_this_week
    }
    for (tid, did), ln in line_map.items():
        if tid not in vis_task_ids or (tid, did) not in vis_branch_keys:
            continue
        tk = task_map.get(tid)
        if not tk or tk["stage"] != "active" or ln.get("kind") == "coop" or ln["line_status"] != "active":
            continue
        if (tid, did) in covered_cur_cycle:
            continue
        fq = ln["freq"] if ln.get("freq") in ("weekly", "monthly", "quarterly") else "weekly"
        ps_iso, pe_iso = current_natural_period(fq, today)
        ex_u = ln.get("executor") or ""
        ex_nm = real_names.get(ex_u, ex_u) if ex_u else "待指派"
        b_kind = ln.get("kind") or "resp"
        due_this_week.append(
            {
                "report_id": None,
                "task_id": tid,
                "code": tk["code"],
                "display_code": tk["display_code"],
                "title": tk["title"],
                "category_id": tk["category_id"],
                "category_name": tk["category_name"],
                "cockpit_collapse": tk["cockpit_collapse"],
                "is_my_lead": tk["is_my_lead"],
                    "dept_id": did if did in dept_names else 0,
                    "dept_name": dept_names.get(did, UNASSIGNED_DEPT_LABEL),
                "kind": b_kind,
                "branch_kind": b_kind,
                "executor": ex_u,
                "executor_name": ex_nm,
                "period_kind": fq,
                "period_start": ps_iso,
                "period_end": pe_iso,
                "status": "open",
                "submitted": False,
                "reported": False,
                "late": False,
                "on_time": True,
                "report_status": "待填报",
                "standard": ln.get("standard") or ln.get("accept_criteria") or "",
                "progress_pct": ln.get("progress_pct"),
                "progress_note": ln.get("progress_note") or "",
                "completed_date": str(ln.get("completed_date") or ""),
                "offline_reported": False,
                "no_progress": False,
                "my_step_id": None,
            }
        )

    # 近 12 周时间轴边界（供前端交叉筛选时毫秒级重算周趋势曲线）
    weeks_12 = []
    for i in range(11, -1, -1):
        ws = week_start - datetime.timedelta(days=7 * i)
        we = ws + datetime.timedelta(days=6)
        weeks_12.append(
            {
                "label": f"{ws.month:02d}/{ws.day:02d}",
                "start": ws.isoformat(),
                "end": we.isoformat(),
            }
        )

    all_todos = [
        td for td in raw_my_todos if td.get("task_id") in vis_task_ids
    ]
    on_time_rate_nullable = (
        round(on_time_reps * 100.0 / total_sched_reps, 1)
        if total_sched_reps > 0
        else None
    )
    on_time_rate = on_time_rate_nullable

    dept_summary = _aggregate_by_dept(tasks_out, enabled_depts)
    scope_label = get_org_name() or PRODUCT_NAME

    return {
        "scope_type": scope_type,
        "default_leader_filter": default_leader_filter,
        "company_readonly_view": has_crv,
        "readonly_supervision": is_readonly_comp,
        "scope_org_name": scope_label,
        "product_name": PRODUCT_NAME,
        "unassigned_dept_label": UNASSIGNED_DEPT_LABEL,
        "excluded_count": excluded_count,
        "dept_summary": dept_summary,
        "my_dept_ids": sorted(lock_depts) if scope_type == "dept" else sorted(my_mgmt_depts),
        "my_dept_names": [
            dept_names[d]
            for d in (sorted(lock_depts) if scope_type == "dept" else sorted(my_mgmt_depts))
            if d in dept_names
        ],
        "can_edit_cat_chart": bool(username in inspectors),
        "can_direct": bool(is_leader_role or is_task_leader),
        "leaders": sorted(
            [
                {
                    "username": u,
                    "name": real_names.get(u, u),
                    "sort_no": int((members_map.get(u) or {}).get("sort_no") if (members_map.get(u) or {}).get("sort_no") is not None else 1000),
                    "dept_ids": sorted(
                        d["id"]
                        for d in org["departments"]
                        if d.get("enabled", True) and (d.get("roles") or {}).get("leader") == u
                    ),
                }
                for u in dict.fromkeys(
                    [
                        u2
                        for tk in tasks_out
                        for u2 in (tk.get("effective_leaders") or []) + (tk.get("issue_leaders") or [])
                        if u2
                    ]
                )
                if u
            ],
            key=lambda x: (int(x.get("sort_no") if x.get("sort_no") is not None else 1000), x["name"]),
        ),
        "categories": categories,
        "departments": (
            [d for d in enabled_depts if d["id"] in lock_depts]
            if scope_type == "dept"
            else (
                [d for d in enabled_depts if d["id"] in involved_vis_depts]
                if scope_type == "leader"
                else enabled_depts
            )
        ),
        "dict_items": dict_rows,
        "tasks": tasks_out,
        "due_reps": due_this_week,
        "due_this_week": due_this_week,
        "rep_rows_all": rep_rows,
        "step_rows_all": all_step_rows,
        "change_rows_all": change_rows,
        "lr_rows_all": lr_rows,
        "assess_rows_all": assess_rows,
        "acked_tids_week": acked_tids_week,
        "report_ledger": report_ledger,
        "todos": all_todos,
        "health": {
            "total_reports": total_sched_reps,
            "on_time_reports": on_time_reps,
            "late_reports": late_reps,
            "on_time_rate": on_time_rate,
            "on_time_rate_nullable": on_time_rate_nullable,
            "quality_alert_count": (
                int(qc_issue_cnt)
                if can_user_view_qc(username, qc_policy=org.get("qc_policy"))
                else 0
            ),
        },
        "bounds": {
            "today": today_iso,
            "week_start": week_start.isoformat(),
            "week_end": week_end.isoformat(),
            "month_start": month_start.isoformat(),
            "month_end": month_end.isoformat(),
            "weeks_12": weeks_12,
        },
    }


def sup_cockpit_dataset(request: Request):
    """驾驶舱与工作台数据集端点（支持 scope=dept|personal|company / view_mode / dept_id / time_scope=week|all 参数）。"""
    name, err = _require_user(request)
    if err:
        return err
    req_scope = (request.query_params.get("scope") or "").strip().lower()
    view_mode = (request.query_params.get("view_mode") or "").strip().lower()
    want_dept = request.query_params.get("dept_id")
    time_scope = (request.query_params.get("time_scope") or "week").strip().lower()
    if time_scope not in ("week", "all"):
        time_scope = "week"
    want_company_ro = bool(
        (view_mode == "company" or req_scope == "company")
        and _has_company_readonly_view(name)
    )
    want_leader_mode = bool(view_mode == "leader" or req_scope == "leader")
    ds = _collect_cockpit_slice(
        name,
        force_company_readonly=want_company_ro,
        force_dept_scope=(req_scope == "dept"),
        force_leader_scope=want_leader_mode,
    )

    tasks = ds["tasks"]
    if (view_mode in ("mine", "leader") or req_scope == "leader") and ds["scope_type"] in ("leader", "company"):
        tasks = [t for t in tasks if t["is_my_lead"]]
    if req_scope == "dept" and want_dept:
        if not str(want_dept).isdigit():
            return JSONResponse({"error": "dept_id 参数格式非法"}, status_code=400)
        did = int(want_dept)
        tasks = [t for t in tasks if did in t["resp_dept_ids"] or did in t["coop_dept_ids"]]
    elif req_scope == "personal":
        my_mgmt_set = _my_head_depts(name) | _my_admin_depts(name) | _my_supervisor_depts(name)
        my_step_tb_any: set[tuple[int, int]] = set()
        my_step_summary_tids: set[int] = set()
        for s in ds.get("step_rows_all") or []:
            if s.get("approver") != name or s.get("status") not in ("active", "pending", "approved"):
                continue
            s_tid = int(s["task_id"])
            s_did = int(s.get("dept_id") or 0)
            if s_did > 0:
                my_step_tb_any.add((s_tid, s_did))
            else:
                my_step_summary_tids.add(s_tid)
        my_todo_dids_by_tid: dict[int, set[int]] = {}
        for td in ds.get("todos") or []:
            if td.get("task_id") is not None:
                my_todo_dids_by_tid.setdefault(int(td["task_id"]), set()).add(int(td.get("dept_id") or 0))
        acked_p = ds.get("acked_tids_week") or set()
        personal_tasks: list[dict] = []
        for t in tasks:
            tid_int = int(t["id"])
            if name in (t.get("issue_leaders") or []):
                personal_tasks.append(t)
                continue
            todo_dids = my_todo_dids_by_tid.get(tid_int) or set()
            my_brs = [
                b
                for b in (t.get("resp_branches") or [])
                if (
                    name in (b.get("lead_leaders") or [])
                    or b.get("executor") == name
                    or int(b.get("dept_id") or 0) in todo_dids
                    or (tid_int, int(b.get("dept_id") or 0)) in my_step_tb_any
                    or (
                        t.get("stage") == "pending_accept"
                        and b.get("line_status") == "pending_assign"
                        and int(b.get("dept_id") or 0) in my_mgmt_set
                    )
                )
            ]
            if my_brs:
                personal_tasks.append(
                    {
                        **t,
                        "resp_branches": my_brs,
                        "resp_dept_ids": [b["dept_id"] for b in my_brs],
                    }
                )
            elif tid_int in my_todo_dids_by_tid or tid_int in acked_p or tid_int in my_step_summary_tids:
                personal_tasks.append(t)
        tasks = personal_tasks

    flat_branches = []
    for t in tasks:
        for b in t["resp_branches"] + t["coop_branches"]:
            if req_scope == "dept" and want_dept and b["dept_id"] != int(want_dept):
                continue
            flat_branches.append(
                {
                    **b,
                    "code": t["code"],
                    "display_code": t["display_code"],
                    "task_id": t["id"],
                    "category_id": t["category_id"],
                }
            )

    trend = []
    for w in ds["bounds"]["weeks_12"]:
        ws, we = w["start"], w["end"]
        due_cnt = 0
        done_cnt = 0
        for t in tasks:
            dl = t["deadline"]
            if dl and ws <= dl <= we:
                due_cnt += 1
                if t["done"] and (not t["archived_at"] or t["archived_at"] <= dl):
                    done_cnt += 1
        trend.append({"week": w["label"], "due": due_cnt, "done_on_time": done_cnt})

    scoped_ids = {t["id"] for t in tasks}
    scoped_weekly = [
        {**r, "state": r["status"]}
        for r in ds["due_this_week"]
        if r["task_id"] in scoped_ids
        and (not (req_scope == "dept" and want_dept) or r["dept_id"] == int(want_dept))
    ]
    scoped_ledger = [
        r
        for r in (ds.get("report_ledger") or [])
        if r["task_id"] in scoped_ids
        and (not (req_scope == "dept" and want_dept) or r["dept_id"] == int(want_dept))
    ]
    if view_mode in ("mine", "leader") or req_scope == "leader" or (req_scope == "dept" and want_dept):
        tot_r = len(scoped_ledger)
        ot_r = sum(1 for r in scoped_ledger if r["on_time"])
        lt_r = sum(1 for r in scoped_ledger if r["late"])
        otr_null = round(ot_r * 100.0 / tot_r, 1) if tot_r > 0 else None
        eff_health = {
            **ds["health"],
            "total_reports": tot_r,
            "on_time_reports": ot_r,
            "late_reports": lt_r,
            "on_time_rate": otr_null,
            "on_time_rate_nullable": otr_null,
        }
    else:
        eff_health = ds["health"]

    scoped_all_todos = [
        td
        for td in ds["todos"]
        if (not td.get("task_id") or td.get("task_id") in scoped_ids)
        and (
            not (req_scope == "dept" and want_dept)
            or not td.get("dept_id")
            or td.get("dept_id") == int(want_dept)
        )
    ]
    scoped_week_todos = [
        td
        for td in scoped_all_todos
        if td.get("kind") != "report_fill" or td.get("in_week_due", True)
    ]
    scoped_todos = scoped_all_todos if time_scope == "all" else scoped_week_todos
    scoped_steps = [td for td in scoped_todos if td.get("step_id")]
    if req_scope == "personal":
        eff_role_mode = "personal"
    elif req_scope == "dept" or ds["scope_type"] == "dept":
        eff_role_mode = "dept"
    elif ds["scope_type"] == "leader":
        eff_role_mode = "leader"
    else:
        eff_role_mode = "company"
    acked_wk = ds.get("acked_tids_week") or set()
    week_due_tasks = build_weekly_tasks(
        tasks,
        ds.get("rep_rows_all") or [],
        ds.get("step_rows_all") or [],
        ds.get("change_rows_all") or [],
        ds["bounds"],
        filter_dept_id=int(want_dept) if (req_scope == "dept" and want_dept) else None,
        lr_rows=ds.get("lr_rows_all") or [],
        assess_rows=ds.get("assess_rows_all") or [],
        categories=ds.get("categories") or [],
        viewer_username=name,
        viewer_role_mode=eff_role_mode,
        time_scope="week",
        viewer_todos=scoped_week_todos,
        acked_tids_week=acked_wk,
    )
    all_due_tasks = build_weekly_tasks(
        tasks,
        ds.get("rep_rows_all") or [],
        ds.get("step_rows_all") or [],
        ds.get("change_rows_all") or [],
        ds["bounds"],
        filter_dept_id=int(want_dept) if (req_scope == "dept" and want_dept) else None,
        lr_rows=ds.get("lr_rows_all") or [],
        assess_rows=ds.get("assess_rows_all") or [],
        categories=ds.get("categories") or [],
        viewer_username=name,
        viewer_role_mode=eff_role_mode,
        time_scope="all",
        viewer_todos=scoped_all_todos,
        acked_tids_week=acked_wk,
    )
    scoped_weekly_tasks = all_due_tasks if time_scope == "all" else week_due_tasks
    week_metrics = compute_cockpit_metrics(
        tasks, scoped_weekly, scoped_week_todos, eff_health, ds["bounds"], weekly_tasks=week_due_tasks
    )
    all_metrics = compute_cockpit_metrics(
        tasks, scoped_weekly, scoped_all_todos, eff_health, ds["bounds"], weekly_tasks=all_due_tasks
    )
    metrics = all_metrics if time_scope == "all" else week_metrics
    scoped_dept_summary = _aggregate_by_dept(tasks, ds.get("departments") or [])

    return {
        **{
            k: v
            for k, v in ds.items()
            if k not in ("rep_rows_all", "step_rows_all", "change_rows_all", "lr_rows_all", "assess_rows_all", "acked_tids_week")
        },
        "scope": (
            "personal"
            if req_scope == "personal"
            else ("dept" if req_scope == "dept" or ds["scope_type"] == "dept" else ds["scope_type"])
        ),
        "view_mode": "company" if want_company_ro else (view_mode or ""),
        "time_scope": time_scope,
        "readonly_supervision": bool(ds.get("readonly_supervision")),
        "tasks": tasks,
        "branches": flat_branches,
        "dept_summary": scoped_dept_summary,
        "trend": trend,
        "due_reps": scoped_weekly,
        "weekly_due_reports": scoped_weekly,
        "weekly_tasks": scoped_weekly_tasks,
        "week_due_tasks": week_due_tasks,
        "all_due_tasks": all_due_tasks,
        "report_ledger": scoped_ledger,
        "todos": scoped_todos,
        "week_todos": scoped_week_todos,
        "all_todos": scoped_all_todos,
        "week_metrics": week_metrics,
        "all_metrics": all_metrics,
        "pending_steps": scoped_steps,
        "health": eff_health,
        "metrics": metrics,
    }


def sup_stats(request: Request):
    """顶部核心统计指标（严格按唯一固定任务编号去重计数，供督办台账与通用指标条消费）。"""
    name, err = _require_user(request)
    if err:
        return err
    ds = _collect_cockpit_slice(name)
    bounds = ds["bounds"]
    today = bounds["today"]
    week_end = bounds["week_end"]
    month_end = bounds["month_end"]

    tasks = (
        [t for t in ds["tasks"] if t["is_my_lead"]]
        if ds["scope_type"] == "leader"
        else ds["tasks"]
    )
    due_reps = [
        r
        for r in ds["due_this_week"]
        if ds["scope_type"] != "leader" or r["is_my_lead"]
    ]
    stats_task_ids = {t["id"] for t in tasks}
    stats_todos = [
        td
        for td in ds["todos"]
        if (not td.get("task_id") or td.get("task_id") in stats_task_ids)
        and (td.get("kind") != "report_fill" or td.get("in_week_due", True))
    ]
    wt_list = build_weekly_tasks(
        tasks,
        ds.get("rep_rows_all") or [],
        ds.get("step_rows_all") or [],
        ds.get("change_rows_all") or [],
        bounds,
        lr_rows=ds.get("lr_rows_all") or [],
        assess_rows=ds.get("assess_rows_all") or [],
        categories=ds.get("categories") or [],
        viewer_username=name,
        viewer_role_mode="leader" if ds["scope_type"] == "leader" else ("dept" if ds["scope_type"] == "dept" else "company"),
        viewer_todos=stats_todos,
        acked_tids_week=ds.get("acked_tids_week") or set(),
    )
    metrics = compute_cockpit_metrics(
        tasks, due_reps, stats_todos, ds["health"], bounds, weekly_tasks=wt_list
    )
    due_open_ids = sorted({w["task_id"] for w in wt_list if not w["done"]})
    todo_ids = sorted({td["task_id"] for td in stats_todos if td.get("task_id")})

    rates: dict[str, dict] = {}
    for w in wt_list:
        cid = str(w["category_id"])
        st = rates.setdefault(cid, {"reported": 0, "total": 0})
        st["total"] += 1
        if w["done"]:
            st["reported"] += 1

    return {
        "counts": {
            "total": metrics["total"],
            "active": metrics["active"],
            "archived": metrics["archived"],
            "due_week": metrics["due_week"],
            "due_month": metrics["due_month"],
            "overdue": metrics["overdue"],
            "coop_lag": 0,
            "week_due_tasks": metrics["week_due_tasks"],
            "week_done_tasks": metrics["week_done_tasks"],
            "due": metrics["due"],
            "due_reported": metrics["due_reported"],
            "todo": metrics["todo"],
            "on_time_rate": metrics["on_time_rate"],
            "on_time_rate_nullable": metrics["on_time_rate_nullable"],
        },
        "ids": {
            "due": due_open_ids,
            "todo": todo_ids,
        },
        "rates": rates,
        "bounds": {
            "today": today,
            "week_start": bounds["week_start"],
            "week_end": week_end,
            "month_end": month_end,
        },
    }


async def sup_cockpit_qa(request: Request):
    """驾驶舱底栏内嵌督办智能问答（结合 Ⅰ/Ⅱ/Ⅲ级分类与实时台账精准问数，严守 Fail-Loud 零兜底铁律）。"""
    name, err = _require_user(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    question = str((body or {}).get("question") or "").strip()
    if not question:
        return JSONResponse({"error": "请输入提问内容"}, status_code=400)

    view_filter = (body or {}).get("filter") if isinstance((body or {}).get("filter"), dict) else {}
    req_scope = str((body or {}).get("scope") or "").strip()
    want_dept = (body or {}).get("dept_id")
    leader_mode = str(
        (body or {}).get("view_mode") or (body or {}).get("leader_mode") or ""
    ).strip()
    top_role_mode = str((body or {}).get("role_mode") or "").strip()

    want_qa_company_ro = bool(
        (leader_mode == "company" or req_scope == "company")
        and _has_company_readonly_view(name)
    )
    want_qa_leader = bool(leader_mode in ("leader", "mine") or req_scope == "leader")
    ds = _collect_cockpit_slice(
        name,
        force_company_readonly=want_qa_company_ro,
        force_dept_scope=(req_scope == "dept"),
        force_leader_scope=want_qa_leader,
    )
    all_ds_tasks = [
        {**t, "display_code": t.get("display_code") or format_display_code(t)}
        for t in (ds.get("tasks") or [])
    ]
    tasks = all_ds_tasks
    if (ds["scope_type"] == "leader" and leader_mode != "all") or (
        leader_mode in ("mine", "leader") and ds["scope_type"] in ("leader", "company")
    ):
        tasks = [t for t in tasks if t["is_my_lead"]]
    if req_scope == "dept" and want_dept:
        if not str(want_dept).isdigit():
            return JSONResponse({"error": "dept_id 参数格式非法"}, status_code=400)
        did_sc = int(want_dept)
        tasks = [t for t in tasks if did_sc in t["resp_dept_ids"] or did_sc in t["coop_dept_ids"]]

    # 尊重当前交叉联动视角（类别显隐、扇区、部门/执行人柱条、主配模式、到期日历、顶部预警卡）
    vis_cats = view_filter.get("visibleCatIds")
    if isinstance(vis_cats, list) and vis_cats:
        vis_set = {int(x) for x in vis_cats if str(x).isdigit()}
        if vis_set:
            tasks = [t for t in tasks if t["category_id"] in vis_set]
    if view_filter.get("categoryId"):
        tasks = [t for t in tasks if str(t["category_id"]) == str(view_filter["categoryId"])]
    rmode = view_filter.get("roleMode") or top_role_mode or "resp"
    if view_filter.get("leadLeader"):
        want_ll = str(view_filter["leadLeader"]).strip()
        if want_ll:
            tasks = [
                t
                for t in tasks
                if want_ll in (
                    (t.get("coop_lead_leaders") or [])
                    if rmode == "coop"
                    else (t.get("lead_leaders") or ["__unassigned__"])
                )
            ]
    if view_filter.get("deptId") and str(view_filter["deptId"]).isdigit():
        did = int(view_filter["deptId"])
        tasks = [
            t
            for t in tasks
            if did in (t["coop_dept_ids"] if rmode == "coop" else t["resp_dept_ids"])
        ]
    if view_filter.get("executor"):
        ex = str(view_filter["executor"])
        tasks = [
            t
            for t in tasks
            if any(
                (b["executor"] or "__unassigned__") == ex
                for b in (t["coop_branches"] if rmode == "coop" else t["resp_branches"])
            )
        ]
    if view_filter.get("dueDate"):
        due_d = str(view_filter["dueDate"])
        if rmode == "coop":
            tasks = [
                t
                for t in tasks
                if any(b.get("deadline") == due_d for b in (t.get("coop_branches") or []))
            ]
        else:
            tasks = [t for t in tasks if t["deadline"] == due_d]
    kpi_mode = view_filter.get("kpiMode")
    if kpi_mode == "overdue":
        tasks = [t for t in tasks if not t["done"] and t["overdue"]]
    elif kpi_mode == "coop_lag":
        tasks = [t for t in tasks if not t["done"] and _has_coop_lag(t)]
    elif kpi_mode == "due_month":
        tasks = [
            t
            for t in tasks
            if not t["done"]
            and t["deadline"]
            and ds["bounds"]["today"] <= t["deadline"] <= ds["bounds"]["month_end"]
        ]

    # S13：按问题中的部门/可配置简称、任务类别(code/keywords)、状态关键字预筛选候选任务，并暴露 truncated 与零命中标识
    q_low = question.lower()
    matched_dept_ids: set[int] = set()
    ds_depts = ds.get("departments") or []
    ds_cats = ds.get("categories") or []
    name_to_did = {d["name"]: d["id"] for d in ds_depts if d.get("name")}
    for d in ds_depts:
        if d.get("name") and d["name"] in question:
            matched_dept_ids.add(d["id"])
    for abbr, full_nm in get_dept_abbrev_map().items():
        if abbr in question and full_nm in name_to_did:
            matched_dept_ids.add(name_to_did[full_nm])

    matched_cat_ids: set[int] = set()
    for c in ds_cats:
        cname = str(c.get("name") or "")
        ccode = str(c.get("code") or "").strip()
        ckws = [str(k).strip().lower() for k in (c.get("keywords") or []) if str(k or "").strip()]
        code_tokens = [
            tok.lower()
            for tok in re.findall(r"[A-Za-z0-9]{3,}", ccode)
            if tok
        ] + [
            num
            for num in re.findall(r"\d{3,}", ccode)
            if num
        ]
        if cname and (cname in question or (len(cname) >= 4 and cname[:4] in question)):
            matched_cat_ids.add(c["id"])
        elif ccode and len(ccode) >= 2 and ccode.lower() in q_low:
            matched_cat_ids.add(c["id"])
        elif any(kw in q_low for kw in ckws) or any(tok in q_low for tok in code_tokens):
            matched_cat_ids.add(c["id"])

    want_overdue = any(k in question for k in ("超期", "逾期", "红灯"))
    want_coop_lag = "配合滞后" in question
    want_pending_accept = any(k in question for k in ("待承接", "未承接", "待指派"))
    want_archived = any(k in question for k in ("已归档", "已办结"))

    has_kw_filter = bool(
        matched_dept_ids or matched_cat_ids or want_overdue or want_coop_lag or want_pending_accept or want_archived
    )
    filter_conditions: list[str] = []
    if matched_dept_ids:
        filter_conditions.append(
            "部门=" + "、".join(d["name"] for d in ds_depts if d["id"] in matched_dept_ids)
        )
    if matched_cat_ids:
        filter_conditions.append(
            "类别=" + "、".join(c["name"] for c in ds_cats if c["id"] in matched_cat_ids)
        )
    if want_overdue:
        filter_conditions.append("状态=主办超期")
    if want_coop_lag:
        filter_conditions.append("状态=配合滞后")
    if want_pending_accept:
        filter_conditions.append("阶段=待承接")
    if want_archived:
        filter_conditions.append("阶段=已归档")

    candidate_tasks = tasks
    if has_kw_filter:
        kw_subset = []
        for t in tasks:
            if matched_dept_ids and not (
                (set(t["resp_dept_ids"]) | set(t["coop_dept_ids"])) & matched_dept_ids
            ):
                continue
            if matched_cat_ids and t["category_id"] not in matched_cat_ids:
                continue
            if want_overdue and not t["overdue"]:
                continue
            if want_coop_lag and not _has_coop_lag(t):
                continue
            if want_pending_accept and t["stage"] != "pending_accept":
                continue
            if want_archived and not t["done"]:
                continue
            kw_subset.append(t)
        # 严守 Fail-Loud：条件/关键词筛选结果为 0 时绝不静默回退全量台账
        candidate_tasks = kw_subset

    prompt_limit = 120
    truncated = len(candidate_tasks) > prompt_limit

    # 构建完整准确的台账快照送入底座模型网关（严禁编造或本地正则假答兜底；配合模式下清晰透出各协办支线进度与滞后详情）
    compact_tasks = [
        {
            "display_code": t["display_code"],
            "code": t["code"],
            "title": t["title"],
            "category": t["category_name"],
            "l1": t["l1_name"],
            "l2": t["l2_name"],
            "l3": t["l3_name"],
            "lead_leaders": t.get("lead_leader_label") or "",
            "resp_depts": t["resp_dept_label"],
            "coop_depts": t["coop_dept_label"],
            "deadline": t["deadline"],
            "status": "已归档" if t["done"] else ("超期" if t["overdue"] else t["status"]),
            "resp_progress_pct": t["progress_pct"],
            "coop_progress_pct": t["coop_progress_pct"],
            "coop_lag": _has_coop_lag(t),
            "coop_lag_depts": t["coop_lag_depts"],
            "latest_progress": (t["progress"] or "")[:180],
            **(
                {
                    "coop_branches_detail": [
                        {
                            "dept": b.get("dept_name", ""),
                            "executor": b.get("executor_name") or b.get("executor") or "",
                            "deadline": b.get("deadline", ""),
                            "progress_pct": b.get("progress_pct"),
                            "progress_note": (b.get("progress_note") or "")[:120],
                            "line_status": b.get("line_status", ""),
                            "lagging": bool(b.get("overdue")),
                        }
                        for b in (t.get("coop_branches") or [])
                    ]
                }
                if (t.get("coop_branches") or rmode == "coop")
                else {}
            ),
        }
        for t in candidate_tasks[:prompt_limit]
    ]
    zero_match = bool(has_kw_filter and len(candidate_tasks) == 0)
    summary = {
        "today": ds["bounds"]["today"],
        "role_mode": rmode,
        "total_unique_tasks": len(tasks),
        "filter_applied": has_kw_filter,
        "filter_conditions": filter_conditions,
        "matched_filter_tasks": len(candidate_tasks),
        "zero_match": zero_match,
        "truncated": truncated,
        "active_tasks": sum(1 for t in tasks if not t["done"]),
        "archived_tasks": sum(1 for t in tasks if t["done"]),
        "overdue_tasks": sum(1 for t in tasks if t["overdue"]),
        "coop_lag_tasks": sum(1 for t in tasks if _has_coop_lag(t)),
        "due_this_month": sum(
            1
            for t in tasks
            if not t["done"]
            and t["deadline"]
            and ds["bounds"]["today"] <= t["deadline"] <= ds["bounds"]["month_end"]
        ),
    }

    raw_history = (body or {}).get("history") if isinstance((body or {}).get("history"), list) else []
    clean_history = [
        {"q": str(h.get("q") or "")[:200], "answer": str(h.get("answer") or "")[:400]}
        for h in raw_history[-4:]
        if isinstance(h, dict) and str(h.get("q") or "").strip()
    ]

    org_title = get_org_name()
    try:
        parsed = await asyncio.to_thread(
            call_gateway_json,
            f"你是{org_title}全景驾驶舱的「智能问数」决策参谋。请严格依据给定的实时督办台账 JSON（含易读展示编号 display_code、Ⅰ/Ⅱ/Ⅲ级分类、主办/配合部门及最新进展）与上下文对话历史回答问题：\n"
            "1. 严禁编造任何不在台账中的任务编号或虚假数字；\n"
            "2. 提及具体任务时，必须在正文中优先引用其易读展示编号与任务简称（例如 `[DB-2026-001]`），严禁在回答正文裸露 12 位内部随机串 code；\n"
            "3. 统计口径严守：全盘按唯一任务去重，部门主办与配合分账表述；\n"
            "4. 当 `summary.zero_match` 为 `true`（即 `summary.matched_filter_tasks == 0`）时，必须明确如实告知用户当前筛选条件下命中 0 项（可同时列出命中的筛选条件），严禁引用或臆造筛选范围外的其他任务，且 `cited_codes` 必须返回空数组 `[]`；\n"
            "5. 严格只返回合法 JSON 对象：\n"
            '{"answer":"简练专业的 Markdown 分析结论（250字以内，用 [DB-YYYY-NNN] 引用具体事项，严禁裸露12位随机串）","cited_codes":["DB-YYYY-NNN"]}',
            json.dumps(
                {
                    "question": question,
                    **({"history": clean_history} if clean_history else {}),
                    "summary": summary,
                    "ledger_tasks": compact_tasks,
                },
                ensure_ascii=False,
            ),
            expect_type=dict,
        )
    except LLMServiceError as exc:
        return JSONResponse(
            {"error": exc.message, "retryable": True}, status_code=exc.status_code
        )

    answer = str(parsed.get("answer") or "").strip()
    if not answer:
        return JSONResponse(
            {"error": "大模型未生成有效问答结论，请点击「重试」。", "retryable": True},
            status_code=422,
        )

    raw_codes = parsed.get("cited_codes") if isinstance(parsed.get("cited_codes"), list) else []
    inline_codes = re.findall(r"\[([A-Za-z0-9_-]{4,24})\]", answer)
    inline_db_codes = re.findall(r"\b(DB-\d{4}-\d{3,})\b", answer, flags=re.IGNORECASE)
    wanted_refs = list(
        dict.fromkeys(
            str(c).strip()
            for c in raw_codes + inline_codes + inline_db_codes
            if str(c).strip()
        )
    )

    by_code = {t["code"]: t for t in tasks}
    by_display = {t["display_code"].upper(): t for t in tasks}
    matched_tasks: list[dict] = []
    seen_matched_ids: set[int] = set()
    for ref in wanted_refs:
        hit = by_code.get(ref) or by_display.get(ref.upper())
        if hit and hit["id"] not in seen_matched_ids:
            seen_matched_ids.add(hit["id"])
            matched_tasks.append(hit)

    # 后端正则替换兜底：将回答正文中出现的任何已知 12 位内部随机串 code 替换为对应易读 display_code
    for t in all_ds_tasks:
        raw_c = str(t.get("code") or "")
        if len(raw_c) >= 10 and raw_c in answer:
            answer = re.sub(re.escape(raw_c), t["display_code"], answer)
            if t["id"] not in seen_matched_ids and t in tasks:
                seen_matched_ids.add(t["id"])
                matched_tasks.append(t)

    if not matched_tasks:
        # 若回答为宏观汇总未点单号，关联卡片默认呈现当前筛选口径下最需关注的超期/临期任务
        matched_tasks = sorted(
            [t for t in candidate_tasks if not t["done"]],
            key=lambda x: (0 if x["overdue"] else 1, x["deadline"] or "9999"),
        )[:4]

    return {
        "ok": True,
        "answer": answer,
        "truncated": truncated,
        "filter_applied": has_kw_filter,
        "matched_count": len(candidate_tasks),
        "cited_codes": [t["code"] for t in matched_tasks],
        "cited_display_codes": [t["display_code"] for t in matched_tasks],
        "related_tasks": matched_tasks[:6],
        "tasks": matched_tasks[:6],
    }


def sup_export_tasks(request: Request):
    """全系统唯一最全字段标准台账导出（督办专责全量、部门负责人仅本部门、领导仅本人下达∪牵头）。
    直接复用 ledger_sync.export_unified_ledger_response：周月会按时间排序，年度目标按类型纵向合并单元格，支持无损回导。
    """
    from app.ledger_sync import export_unified_ledger_response

    return export_unified_ledger_response(request, inspector_only=False)
