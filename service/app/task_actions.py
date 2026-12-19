"""督办 2.0 任务卡点责任画像（held_info）、当前登录人可执行动作清单（my_actions）与局部退回整改结转辅助模块。"""

import calendar as _cal
import datetime
import json
import re

import sqlalchemy as sa
from sqlalchemy import text

from app.db import _jload_dict, _jload_list, _now_iso, _safe_date, date_str_cn, today_cn


V32_TASK_DEPT_TEXT_COLS = (
    "coop_note",
    "coop_note_by",
    "coop_note_at",
    "milestones",
    "saved_draft",
    "mreport_sync_hint",
)


def _ensure_v32_ledger_cols(conn) -> set[str]:
    """确保 sup_task_depts 具备 v2.4.0 (0032) 新增文本列（兼容未跑 Alembic 迁移的内存 SQLite 单测）。"""
    insp = sa.inspect(conn)
    if not insp.has_table("sup_task_depts"):
        return set()
    cols = {c["name"] for c in insp.get_columns("sup_task_depts")}
    for col in V32_TASK_DEPT_TEXT_COLS:
        if col not in cols:
            conn.execute(text(f"ALTER TABLE sup_task_depts ADD COLUMN {col} TEXT"))
            cols.add(col)
    return cols


def parse_milestones_col(raw_val) -> list[dict]:
    """安全解析 sup_task_depts.milestones JSON 数组列。"""
    if not raw_val:
        return []
    arr = raw_val if isinstance(raw_val, list) else _jload_list(raw_val)
    out: list[dict] = []
    for idx, item in enumerate(arr, start=1):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or item.get("name") or "").strip()
        if not title:
            continue
        due_date = str(item.get("due_date") or item.get("deadline") or "").strip()
        done = bool(item.get("done", False))
        out.append(
            {
                "id": str(item.get("id") or f"m{idx}").strip() or f"m{idx}",
                "title": title,
                "due_date": due_date,
                "done": done,
                "done_at": str(item.get("done_at") or "").strip() if done else "",
            }
        )
    return out


def normalize_milestones(raw_val) -> tuple[list[dict], str | None]:
    """校验并规整阶段里程碑节点数组：[{id, title, due_date, done, done_at}]。"""
    if raw_val is None or raw_val == "":
        return [], None
    if isinstance(raw_val, str):
        try:
            parsed = json.loads(raw_val)
        except Exception:
            return [], "阶段里程碑须为合法的 JSON 数组"
        raw_list = parsed
    else:
        raw_list = raw_val
    if not isinstance(raw_list, list):
        return [], "阶段里程碑参数须为数组"

    cleaned: list[dict] = []
    seen_ids: set[str] = set()
    now_s = _now_iso()
    for idx, item in enumerate(raw_list, start=1):
        if not isinstance(item, dict):
            return [], f"第 {idx} 个里程碑节点格式非法"
        title = str(item.get("title") or item.get("name") or "").strip()
        due_date = str(item.get("due_date") or item.get("deadline") or "").strip()
        if not title and not due_date:
            continue
        if not title:
            return [], f"第 {idx} 个里程碑节点缺少节点目标说明"
        if due_date and not (re.fullmatch(r"\d{4}-\d{2}-\d{2}", due_date) and _safe_date(due_date)):
            return [], f"里程碑「{title}」节点时限须为 YYYY-MM-DD 有效日期：{due_date}"
        base_id = str(item.get("id") or f"m{idx}").strip() or f"m{idx}"
        mid = base_id
        suffix = 2
        while mid in seen_ids:
            mid = f"{base_id}_{suffix}"
            suffix += 1
        seen_ids.add(mid)
        done = bool(item.get("done", False))
        done_at = str(item.get("done_at") or "").strip() if done else ""
        if done and not done_at:
            done_at = now_s
        cleaned.append(
            {
                "id": mid,
                "title": title[:300],
                "due_date": due_date,
                "done": done,
                "done_at": done_at,
            }
        )
    return cleaned, None


def apply_milestone_updates(
    existing_raw,
    updates_raw,
    *,
    now_iso: str | None = None,
) -> tuple[list[dict] | None, str | None]:
    """在周期填报提交时勾选/更新阶段里程碑节点完成状态。"""
    if updates_raw is None:
        return None, None
    now_s = now_iso or _now_iso()
    if isinstance(updates_raw, dict):
        cur = parse_milestones_col(existing_raw)
        for k, v in updates_raw.items():
            mid = str(k or "").strip()
            done_flag = bool(v.get("done") if isinstance(v, dict) else v)
            for m in cur:
                if m["id"] == mid:
                    if done_flag and not m["done"]:
                        m["done_at"] = now_s
                    elif not done_flag:
                        m["done_at"] = ""
                    m["done"] = done_flag
        return cur, None
    if not isinstance(updates_raw, list):
        return None, "milestone_updates 须为数组"
    # 若直接传入带 title 的完整里程碑清单，走完整规整校验
    if updates_raw and all(isinstance(x, dict) and str(x.get("title") or "").strip() for x in updates_raw):
        return normalize_milestones(updates_raw)
    cur = parse_milestones_col(existing_raw)
    by_id = {m["id"]: m for m in cur}
    for item in updates_raw:
        if not isinstance(item, dict):
            return None, "milestone_updates 元素须为对象"
        mid = str(item.get("id") or "").strip()
        if not mid or mid not in by_id:
            continue
        done_flag = bool(item.get("done", False))
        target = by_id[mid]
        if done_flag and not target["done"]:
            target["done_at"] = str(item.get("done_at") or now_s)
        elif not done_flag:
            target["done_at"] = ""
        target["done"] = done_flag
    return cur, None


def summarize_milestones(
    raw_val,
    today_iso: str | None = None,
    *,
    branch_done: bool = False,
) -> dict:
    """计算支线里程碑完成计数、下一节点与里程碑超期预警状态。"""
    ms = parse_milestones_col(raw_val)
    t_iso = today_iso or today_cn().isoformat()
    total = len(ms)
    done_cnt = sum(1 for m in ms if m.get("done"))
    overdue_ms = [
        m
        for m in ms
        if (not branch_done)
        and (not m.get("done"))
        and m.get("due_date")
        and _safe_date(m["due_date"])
        and m["due_date"] < t_iso
    ]
    undone_sorted = sorted(
        [m for m in ms if not m.get("done")],
        key=lambda x: (x.get("due_date") or "9999-99-99"),
    )
    return {
        "milestones": ms,
        "milestone_total_count": total,
        "milestone_done_count": done_cnt,
        "milestone_overdue": len(overdue_ms) > 0,
        "overdue_milestones": overdue_ms,
        "next_milestone": undone_sorted[0] if undone_sorted else None,
    }


def parse_optional_json_dict(raw_val) -> dict | None:
    if not raw_val:
        return None
    d = raw_val if isinstance(raw_val, dict) else _jload_dict(raw_val)
    return d if d else None


def restore_saved_draft_to_open_report(
    conn,
    *,
    task_id: int,
    dept_id: int,
    report_id: int,
    raw_saved_draft,
) -> bool:
    """将变更/专责直改前暂存的填报草稿与原佐证附件无损恢复并改绑至新生成的 open 填报单。"""
    draft = parse_optional_json_dict(raw_saved_draft)
    if not draft or draft.get("restored_report_id"):
        return False
    insp = sa.inspect(conn)
    rep_cols = (
        {c["name"] for c in insp.get_columns("sup_reports")}
        if insp.has_table("sup_reports")
        else set()
    )
    sets = [
        "report_status = COALESCE(NULLIF(report_status, ''), :rs)",
        "progress_note = CASE WHEN progress_note IS NULL OR progress_note = '' THEN :pn ELSE progress_note END",
        "progress_pct = COALESCE(progress_pct, :pp)",
    ]
    params: dict = {
        "rs": str(draft.get("report_status") or "推进中"),
        "pn": str(draft.get("progress_note") or ""),
        "pp": draft.get("progress_pct"),
        "rid": int(report_id),
    }
    if "delay_note" in rep_cols:
        sets.append(
            "delay_note = CASE WHEN delay_note IS NULL OR delay_note = '' THEN :dn ELSE delay_note END"
        )
        params["dn"] = str(draft.get("delay_note") or "")
    if "completed_date" in rep_cols and draft.get("completed_date"):
        sets.append("completed_date = COALESCE(NULLIF(completed_date, ''), :cd)")
        params["cd"] = str(draft["completed_date"])
    conn.execute(
        text(f"UPDATE sup_reports SET {', '.join(sets)} WHERE id = :rid AND status = 'open'"),
        params,
    )

    att_ids = [int(x) for x in (draft.get("attachment_ids") or []) if str(x).isdigit()]
    if att_ids and insp.has_table("sup_attachments"):
        conn.execute(
            text(
                "UPDATE sup_attachments SET entity_id = :rid"
                " WHERE task_id = :tid AND entity_type = 'report' AND id IN :aids"
            ).bindparams(sa.bindparam("aids", expanding=True)),
            {"rid": int(report_id), "tid": int(task_id), "aids": att_ids},
        )

    draft["restored_report_id"] = int(report_id)
    td_cols = _ensure_v32_ledger_cols(conn)
    if "saved_draft" in td_cols:
        conn.execute(
            text(
                "UPDATE sup_task_depts SET saved_draft = :sd"
                " WHERE task_id = :tid AND dept_id = :did"
            ),
            {
                "sd": json.dumps(draft, ensure_ascii=False),
                "tid": int(task_id),
                "did": int(dept_id),
            },
        )
    return True


def compute_no_progress_fuse_state(
    conn,
    task_row,
    line_row,
    today_d: datetime.date | None = None,
) -> tuple[int, bool, str]:
    """计算支线「本周/本月无进展」防躺平熔断状态：(prev_consecutive_no_progress, fuse_active, fuse_hint)。
    严格兼容首次填报（progress_pct is None 且 prev_consecutive == 0 时始终免理由一键通过）：
    - (a) 前序最近已交填报已为无进展（prev_consecutive_no_progress >= 1，即连续第 2+ 次无进展）；
    - (b) line.progress_pct 非空且 < 50%，同时距完成时限 <= 3 天（或已超期且曾有已交填报）。
    """
    if not line_row or str(line_row.get("kind") or "resp") == "coop":
        return 0, False, ""
    insp = sa.inspect(conn)
    if not insp.has_table("sup_reports"):
        return 0, False, ""
    rep_cols = {c["name"] for c in insp.get_columns("sup_reports")}
    np_sel = ", no_progress" if "no_progress" in rep_cols else ""
    priors = conn.execute(
        text(
            f"SELECT id, report_status, progress_note, progress_pct{np_sel}"
            " FROM sup_reports"
            " WHERE task_id = :t AND dept_id = :d"
            " AND submitted_at IS NOT NULL AND status != 'voided'"
            " ORDER BY id DESC"
        ),
        {"t": task_row["id"], "d": line_row["dept_id"]},
    ).mappings().all()

    consecutive = 0
    np_statuses = {"本周无进展", "本月无进展", "本季无进展", "无新进展"}
    for pr in priors:
        is_np = bool(pr.get("no_progress")) or str(pr.get("report_status") or "").strip() in np_statuses
        if is_np:
            consecutive += 1
        else:
            break

    if consecutive >= 1:
        return (
            consecutive,
            True,
            f"本支线已连续 {consecutive} 期提报无新进展，本次为连续第 {consecutive + 1} 次，请说明具体卡点原因",
        )

    raw_pct = line_row.get("progress_pct")
    dl_str = str(line_row.get("deadline") or task_row.get("deadline") or "").strip()
    dl_date = _safe_date(dl_str)
    ref_d = today_d or today_cn()
    if raw_pct is not None and dl_date is not None:
        try:
            pct_val = float(raw_pct)
        except (TypeError, ValueError):
            pct_val = None
        if pct_val is not None and pct_val < 50.0:
            days_left = (dl_date - ref_d).days
            if 0 <= days_left <= 3:
                return (
                    consecutive,
                    True,
                    f"距完成时限（{dl_str}）仅剩 {days_left} 天且当前进度仅 {pct_val:g}%，提报无进展须填写原因说明",
                )
            if days_left < 0 and len(priors) >= 1:
                return (
                    consecutive,
                    True,
                    f"已逾完成时限（{dl_str}）且当前进度仅 {pct_val:g}%，提报无进展须填写原因说明",
                )

    return consecutive, False, ""


def evaluate_branch_state(
    branch,
    *,
    task_stage: str,
    today_iso: str | None = None,
) -> dict:
    """单一权威支线状态判定（已办结 / 超期）：配合支线仅指派与已知晓，绝不产生超期或阻塞。"""
    today_s = today_iso or today_cn().isoformat()
    raw_status = str(branch.get("line_status") or "")
    is_coop = str(branch.get("kind") or "resp") == "coop"
    eff_status = "archived" if task_stage == "archived" else raw_status
    if is_coop:
        done = task_stage == "archived" or raw_status in ("coop_acked", "active", "line_completed", "archived")
        overdue = False
    else:
        done = task_stage == "archived" or raw_status in ("line_completed", "archived")
        dl = str(branch.get("deadline") or "").strip()
        overdue = bool((not done) and dl and _safe_date(dl) and dl < today_s)
    return {
        "done": done,
        "overdue": overdue,
        "line_status": eff_status,
    }


def compute_flow_stage(
    task,
    *,
    has_pending_change: bool = False,
    has_active_completion: bool = False,
) -> str:
    """四阶段流转口径计算：draft(立项派单) / plan_change(标准确认·变更) / active(常态推进) / closing(销项归档)。"""
    stage = str((task or {}).get("stage") or "")
    if stage == "archived" or has_active_completion:
        return "closing"
    if stage == "pending_accept" or has_pending_change:
        return "plan_change"
    return "active"


def evaluate_task_state(
    task,
    lines: list | None = None,
    *,
    dept_names: dict[int, str] | None = None,
    today_iso: str | None = None,
) -> dict:
    """单一权威任务状态判定（已办结 / 主办超期）：严格仅按主办支线判定，配合支线零阻塞。"""
    today_s = today_iso or today_cn().isoformat()
    stage = str(task.get("stage") or "")
    done = stage == "archived"
    t_dl = str(task.get("deadline") or "").strip()
    t_lines = list(lines or [])
    dmap = dept_names or {}

    if done:
        return {
            "done": True,
            "overdue": False,
            "coop_lag": False,
            "overdue_resp_depts": [],
            "coop_lag_depts": [],
        }

    resp_lines = [l for l in t_lines if str(l.get("kind") or "resp") == "resp"]
    if resp_lines:
        overdue_resp: list[str] = []
        has_uncompleted_resp = False
        for line in resp_lines:
            st = evaluate_branch_state(line, task_stage=stage, today_iso=today_s)
            did = line.get("dept_id")
            dnm = (
                (dmap.get(did) if did is not None else None)
                or line.get("dept_name")
                or line.get("dept_tag")
                or (f"#{did}" if did is not None else "")
            )
            if not st["done"]:
                has_uncompleted_resp = True
                if st["overdue"] and dnm and dnm not in overdue_resp:
                    overdue_resp.append(dnm)
        overdue = bool(
            len(overdue_resp) > 0
            or (has_uncompleted_resp and t_dl and _safe_date(t_dl) and t_dl < today_s)
        )
        return {
            "done": False,
            "overdue": overdue,
            "coop_lag": False,
            "overdue_resp_depts": overdue_resp,
            "coop_lag_depts": [],
        }

    overdue_resp = _jload_list(task.get("overdue_resp_depts"))
    overdue = bool(
        len(overdue_resp) > 0
        or (t_dl and _safe_date(t_dl) and t_dl < today_s)
    )
    return {
        "done": False,
        "overdue": overdue,
        "coop_lag": False,
        "overdue_resp_depts": overdue_resp,
        "coop_lag_depts": [],
    }

ROLE_LABELS: dict[str, str] = {
    "executor": "具体执行人",
    "dept_admin": "部门管理员",
    "supervisor_head": "任务监管主任",
    "dept_head": "部门负责人",
    "lead_leader": "牵头领导",
    "issue_leader": "任务下达领导",
    "principal": "主要负责人",
    "inspector": "督办专责",
}

FREQ_LABELS: dict[str, str] = {
    "weekly": "按周",
    "monthly": "按月",
    "quarterly": "按季",
}

STEP_ACTION_LABELS: dict[tuple[str, str], str] = {
    ("accept", "summary"): "终审完成标准",
    ("accept", "branch"): "审核完成标准",
    ("report", "branch"): "审核周期填报",
    ("report", "summary"): "审核周期填报",
    ("completion", "summary"): "四档销项评定",
    ("completion", "branch"): "四档销项评定",
    ("change", "branch"): "签批变更申请",
    ("change", "summary"): "签批变更申请",
    ("assess", "summary"): "签批任务考核",
    ("assess", "branch"): "签批任务考核",
}


def compute_held_detail(
    task,
    lines: list,
    active_steps: list,
    open_reps: list,
    *,
    pending_leader_reports: list | None = None,
    caller: str = "",
    real_names: dict[str, str] | None = None,
    inspectors: set[str] | None = None,
) -> tuple[str | None, str, dict]:
    """统一计算任务当前卡点责任串（held_by）、环节说明（held_label）及结构化责任对象（held_info）。"""
    rnames = real_names or {}

    def _disp(usernames: list[str]) -> str:
        return "、".join(rnames.get(u, u) for u in usernames if u)

    if task["stage"] == "archived":
        return (
            None,
            "已归档结项",
            {
                "username": "",
                "usernames": [],
                "display_name": "",
                "role": "",
                "role_label": "",
                "action": "已归档结项",
                "is_me": False,
            },
        )

    if active_steps:
        holders = list(dict.fromkeys(s["approver"] for s in active_steps if s.get("approver")))
        my_step = next((s for s in active_steps if caller and s.get("approver") == caller), None)
        st0 = my_step or active_steps[0]
        stg = str(st0.get("stage") or "")
        sg = str(st0.get("step_group") or "branch")
        role_code = str(st0.get("role") or "")
        lbl = (
            "待牵头汇总把关" if stg == "accept" and sg == "summary" and role_code == "lead_leader"
            else "待汇总终审" if stg == "accept" and sg == "summary"
            else "承接审批中" if stg == "accept"
            else "待牵头完结把关" if stg == "completion" and role_code == "lead_leader" and len(active_steps) >= 1 and st0.get("score_required") is False
            else "待四档评定" if stg == "completion"
            else "变更审批中" if stg == "change"
            else "考核审批中" if stg == "assess"
            else "待下达领导审批" if stg == "report" and role_code == "issue_leader"
            else "填报审核中"
        )
        act_lbl = STEP_ACTION_LABELS.get((stg, sg), lbl)
        primary_u = (caller if caller and caller in holders else (holders[0] if holders else ""))
        return (
            ("、".join(holders) if holders else None),
            lbl,
            {
                "username": primary_u,
                "usernames": holders,
                "display_name": _disp(holders),
                "role": role_code,
                "role_label": ROLE_LABELS.get(role_code, ""),
                "action": act_lbl,
                "is_me": bool(caller and caller in holders),
            },
        )

    if pending_leader_reports:
        lr_holders: list[str] = []
        for lr in pending_leader_reports:
            for u in (lr.get("target_leaders") or []):
                if u and u not in lr_holders:
                    lr_holders.append(u)
        if lr_holders:
            primary_u = caller if caller and caller in lr_holders else lr_holders[0]
            return (
                "、".join(lr_holders),
                "待审阅阶段汇报",
                {
                    "username": primary_u,
                    "usernames": lr_holders,
                    "display_name": _disp(lr_holders),
                    "role": "issue_leader",
                    "role_label": ROLE_LABELS["issue_leader"],
                    "action": "审阅阶段汇报",
                    "is_me": bool(caller and caller in lr_holders),
                },
            )

    if task["stage"] == "pending_accept":
        resp_lines = [l for l in lines if str(l.get("kind") or "resp") == "resp"]
        returned_lines = [l for l in resp_lines if l["line_status"] == "returned_inspector"]
        if returned_lines:
            insp_holders = list(dict.fromkeys(
                ([task.get("created_by")] if task.get("created_by") else [])
                + sorted(inspectors or set())
            ))
            primary_u = caller if caller and caller in insp_holders else (insp_holders[0] if insp_holders else "")
            return (
                ("、".join(insp_holders) if insp_holders else None),
                "已退回专责",
                {
                    "username": primary_u,
                    "usernames": insp_holders,
                    "display_name": _disp(insp_holders),
                    "role": "inspector",
                    "role_label": ROLE_LABELS["inspector"],
                    "action": "核实改派部门",
                    "is_me": bool(caller and caller in insp_holders),
                },
            )

        assign_holders: list[str] = []
        assign_roles: list[str] = []
        plan_holders: list[str] = []
        for l in resp_lines:
            if l["line_status"] == "pending_assign":
                if l.get("dept_head"):
                    u, r_code = l["dept_head"], "dept_head"
                else:
                    u, r_code = l.get("dept_admin"), "dept_admin"
                if u and u not in assign_holders:
                    assign_holders.append(u)
                    assign_roles.append(r_code)
            elif l["line_status"] in ("pending_plan", "rejected"):
                if l.get("executor") and l["executor"] not in plan_holders:
                    plan_holders.append(l["executor"])

        if caller and caller in plan_holders:
            return (
                "、".join(plan_holders),
                "待确认完成标准",
                {
                    "username": caller,
                    "usernames": plan_holders,
                    "display_name": _disp(plan_holders),
                    "role": "executor",
                    "role_label": ROLE_LABELS["executor"],
                    "action": "确认完成标准",
                    "is_me": True,
                },
            )
        if assign_holders:
            primary_u = caller if caller and caller in assign_holders else assign_holders[0]
            r_code = assign_roles[0] if assign_roles else "dept_head"
            return (
                "、".join(assign_holders),
                "待指派执行人",
                {
                    "username": primary_u,
                    "usernames": assign_holders,
                    "display_name": _disp(assign_holders),
                    "role": r_code,
                    "role_label": ROLE_LABELS.get(r_code, "部门负责人"),
                    "action": "指派执行人",
                    "is_me": bool(caller and caller in assign_holders),
                },
            )
        if plan_holders:
            primary_u = caller if caller and caller in plan_holders else plan_holders[0]
            return (
                "、".join(plan_holders),
                "待确认完成标准",
                {
                    "username": primary_u,
                    "usernames": plan_holders,
                    "display_name": _disp(plan_holders),
                    "role": "executor",
                    "role_label": ROLE_LABELS["executor"],
                    "action": "确认完成标准",
                    "is_me": bool(caller and caller in plan_holders),
                },
            )
        lbl = "待汇总终审" if (resp_lines and all(l["line_status"] == "branch_approved" for l in resp_lines)) else "待承接"
        return (
            None,
            lbl,
            {
                "username": "",
                "usernames": [],
                "display_name": "",
                "role": "",
                "role_label": "",
                "action": lbl,
                "is_me": False,
            },
        )

    if open_reps:
        line_map = {l["dept_id"]: l for l in lines}
        holders: list[str] = []
        for rp in open_reps:
            ln = line_map.get(rp["dept_id"])
            if ln and (ln.get("kind") == "coop" or ln["line_status"] != "active"):
                continue
            u = (ln["executor"] if ln else None) or task.get("executor")
            if u and u not in holders:
                holders.append(u)
        if holders:
            primary_u = caller if caller and caller in holders else holders[0]
            return (
                "、".join(holders),
                "待周期填报",
                {
                    "username": primary_u,
                    "usernames": holders,
                    "display_name": _disp(holders),
                    "role": "executor",
                    "role_label": ROLE_LABELS["executor"],
                    "action": "提交周期填报",
                    "is_me": bool(caller and caller in holders),
                },
            )

    return (
        None,
        "",
        {
            "username": "",
            "usernames": [],
            "display_name": "",
            "role": "",
            "role_label": "",
            "action": "推进中",
            "is_me": False,
        },
    )


def period_bounds_for_date(freq: str, ref_date: datetime.date) -> tuple[str, str]:
    """根据频率与参考日期计算标准自然周期起止日期（月=YYYY-MM-01..月末，季=季首..季末，周=周一..周日）。"""
    if freq == "monthly":
        last_day = _cal.monthrange(ref_date.year, ref_date.month)[1]
        return (
            datetime.date(ref_date.year, ref_date.month, 1).isoformat(),
            datetime.date(ref_date.year, ref_date.month, last_day).isoformat(),
        )
    if freq == "quarterly":
        q_idx = (ref_date.month - 1) // 3
        start_month = q_idx * 3 + 1
        end_month = start_month + 2
        end_day = _cal.monthrange(ref_date.year, end_month)[1]
        return (
            datetime.date(ref_date.year, start_month, 1).isoformat(),
            datetime.date(ref_date.year, end_month, end_day).isoformat(),
        )
    monday = ref_date - datetime.timedelta(days=ref_date.weekday())
    sunday = monday + datetime.timedelta(days=6)
    return monday.isoformat(), sunday.isoformat()


def current_natural_period(freq: str, today: datetime.date) -> tuple[str, str]:
    """统一自然周期窗口计算（weekly: 本周一~周日；monthly: 本月1日~月末；quarterly: 本季首日~季末）。"""
    fq = freq if freq in ("weekly", "monthly", "quarterly") else "weekly"
    return period_bounds_for_date(fq, today)


def ensure_rectification_report(
    conn,
    task_id: int,
    line_row,
    today_d: datetime.date | None = None,
) -> int | None:
    """当支线在销项阶段被评为「未完成」或退回整改时，确保存在一条预填上期进展的 open 整改填报单。"""
    insp = sa.inspect(conn)
    if not insp.has_table("sup_reports"):
        return None
    rep_cols = {c["name"] for c in insp.get_columns("sup_reports")}
    dept_id = line_row["dept_id"]

    # 查找最近一条已提交或有内容的历史填报作为结转源
    prior = None
    if "dept_id" in rep_cols:
        prior = conn.execute(
            text(
                "SELECT * FROM sup_reports"
                " WHERE task_id = :t AND dept_id = :d AND status != 'voided'"
                " ORDER BY CASE WHEN submitted_at IS NOT NULL THEN 0 ELSE 1 END, id DESC LIMIT 1"
            ),
            {"t": task_id, "d": dept_id},
        ).mappings().first()

    carry_note = (
        (prior.get("progress_note") if prior else None)
        or line_row.get("progress_note")
        or ""
    )
    carry_status = (
        (prior.get("report_status") if prior and prior.get("report_status") else None)
        or line_row.get("report_status")
        or "推进中"
    )
    carry_pct = (
        prior["progress_pct"]
        if (prior and prior.get("progress_pct") is not None)
        else line_row.get("progress_pct")
    )
    if carry_pct is not None:
        try:
            carry_pct = int(round(float(carry_pct)))
        except (TypeError, ValueError):
            carry_pct = None

    # 若当前已有 open 单，回填结转字段后直接复用
    existing_open = conn.execute(
        text(
            "SELECT id, progress_note, report_status, progress_pct FROM sup_reports"
            " WHERE task_id = :t AND dept_id = :d AND status = 'open'"
            " ORDER BY id DESC LIMIT 1"
        ),
        {"t": task_id, "d": dept_id},
    ).mappings().first()
    if existing_open:
        conn.execute(
            text(
                "UPDATE sup_reports SET"
                " progress_note = COALESCE(NULLIF(progress_note, ''), :pn),"
                " report_status = COALESCE(NULLIF(report_status, ''), :rs),"
                " progress_pct = COALESCE(progress_pct, :pp)"
                " WHERE id = :id"
            ),
            {
                "pn": carry_note,
                "rs": carry_status,
                "pp": carry_pct,
                "id": existing_open["id"],
            },
        )
        return int(existing_open["id"])

    # 若既无历史填报单、支线自身也无任何历史进展，仍创建标准整改待报单以便执行人立即填报
    ref_d = today_d or today_cn()
    freq = str(line_row.get("freq") or "weekly")
    if freq not in ("weekly", "monthly", "quarterly"):
        freq = "weekly"
    base_start, p_end = period_bounds_for_date(freq, ref_d)

    p_start = base_start
    clash = conn.execute(
        text(
            "SELECT 1 FROM sup_reports"
            " WHERE task_id = :t AND dept_id = :d AND period_start = :ps LIMIT 1"
        ),
        {"t": task_id, "d": dept_id, "ps": p_start},
    ).first()
    if clash:
        suffix = 1
        while conn.execute(
            text(
                "SELECT 1 FROM sup_reports"
                " WHERE task_id = :t AND dept_id = :d AND period_start = :ps LIMIT 1"
            ),
            {"t": task_id, "d": dept_id, "ps": f"{base_start}#R{suffix}"},
        ).first():
            suffix += 1
        p_start = f"{base_start}#R{suffix}"

    insert_cols = ["task_id", "period_start", "period_end", "status", "report_status", "progress_note", "progress_pct"]
    params: dict = {
        "task_id": task_id,
        "period_start": p_start,
        "period_end": p_end,
        "status": "open",
        "report_status": carry_status,
        "progress_note": carry_note,
        "progress_pct": carry_pct,
    }
    if "dept_id" in rep_cols:
        insert_cols.append("dept_id")
        params["dept_id"] = dept_id
    if "period_kind" in rep_cols:
        insert_cols.append("period_kind")
        params["period_kind"] = freq
    if "created_at" in rep_cols:
        insert_cols.append("created_at")
        params["created_at"] = _now_iso()

    col_sql = ", ".join(insert_cols)
    val_sql = ", ".join(f":{c}" for c in insert_cols)
    new_id = conn.execute(
        text(f"INSERT INTO sup_reports ({col_sql}) VALUES ({val_sql}) RETURNING id"),
        params,
    ).scalar()
    return int(new_id) if new_id is not None else None


def build_my_actions(
    task,
    dept_lines: list[dict],
    steps_out: list[dict],
    changes_out: list[dict],
    assessments_out: list[dict],
    directives_out: list[dict],
    *,
    leader_reports_out: list[dict] | None = None,
    notices_out: list[dict] | None = None,
    caller: str,
    dept_roles_me: set[int],
    member_depts: set[int],
    real_names: dict[str, str] | None = None,
    is_inspector: bool = False,
) -> list[dict]:
    """汇总当前登录人在本任务单上可立即执行的全部动作（前端零权限猜测直接渲染动作卡）。"""
    if not caller:
        return []
    rnames = real_names or {}
    actions: list[dict] = []
    line_by_dept = {dl["dept_id"]: dl for dl in dept_lines}

    def _base_item(kind: str, **extra) -> dict:
        bounced_by_u = extra.pop("bounced_by", "") or ""
        return {
            "kind": kind,
            "step_id": None,
            "report_id": None,
            "directive_id": None,
            "change_id": None,
            "assessment_id": None,
            "dept_id": None,
            "dept_name": "",
            "branch_kind": None,
            "bounced_comment": "",
            "bounced_by": bounced_by_u,
            "bounced_by_name": rnames.get(bounced_by_u, bounced_by_u) if bounced_by_u else "",
            "bounced_at": "",
            "prefill_note": "",
            "prefill_status": "",
            "prefill_pct": None,
            **extra,
        }

    # 0.5 v2.5.0 全量取消配合部门线上流转（会办/配合部门仅作为只读元数据展示，不产生指派/知晓/随手记动作）

    # 1. 主办支线承接阶段：错派退回专责重派（returned_reassign）、指派执行人（assign）与确认完成标准（plan）
    if task["stage"] == "pending_accept":
        for dl in dept_lines:
            if dl.get("kind") == "coop":
                continue
            did = dl["dept_id"]
            if dl["line_status"] == "returned_inspector" and is_inspector:
                actions.append(
                    _base_item(
                        "returned_reassign",
                        dept_id=did,
                        dept_name=dl["dept_name"],
                        branch_kind=dl["kind"],
                        bounced_comment=dl.get("bounced_comment") or "",
                        bounced_by=dl.get("bounced_by") or "",
                        bounced_at=dl.get("bounced_at") or "",
                    )
                )
            elif dl["line_status"] == "pending_assign" and (
                caller in (dl.get("dept_head"), dl.get("dept_admin"))
                or caller in (dl.get("dept_heads") or [])
                or did in dept_roles_me
            ):
                actions.append(
                    _base_item(
                        "assign",
                        dept_id=did,
                        dept_name=dl["dept_name"],
                        branch_kind=dl["kind"],
                        is_first_report=True,
                        prefill_executor=dl.get("executor") or "",
                        prefill_dept_head=dl.get("dept_head") or "",
                        prefill_dept_heads=dl.get("dept_heads") or ([dl["dept_head"]] if dl.get("dept_head") else []),
                        prefill_note=dl.get("standard") or "",
                        prefill_deadline=dl.get("deadline") or task.get("deadline") or "",
                        prefill_freq=dl.get("freq") or task.get("feedback_freq") or "weekly",
                        prefill_status=dl.get("report_status") or "推进中",
                        prefill_pct=dl.get("progress_pct"),
                        prefill_progress_note=dl.get("progress_note") or "",
                    )
                )
            elif dl["line_status"] in ("pending_plan", "rejected") and (
                dl.get("executor") == caller
                or caller in (dl.get("dept_head"), dl.get("dept_admin"))
                or caller in (dl.get("dept_heads") or [])
                or did in dept_roles_me
            ):
                ex_u = str(dl.get("executor") or "")
                first_rep_cands = [
                    rp_c
                    for rp_c in (dl.get("open_reports") or []) + ([dl["flow_report"]] if dl.get("flow_report") else [])
                    if rp_c
                ]
                first_rep_cand = next(
                    (rp_c for rp_c in first_rep_cands if rp_c.get("is_first_report")),
                    first_rep_cands[0] if first_rep_cands else None,
                )
                first_rep_atts = (first_rep_cand.get("attachments") or []) if first_rep_cand else []
                actions.append(
                    _base_item(
                        "plan",
                        dept_id=did,
                        dept_name=dl["dept_name"],
                        branch_kind=dl["kind"],
                        is_first_report=True,
                        is_proxy=bool(ex_u and ex_u != caller),
                        executor=ex_u,
                        executor_name=rnames.get(ex_u, ex_u) if ex_u else "",
                        bounced_comment=dl.get("bounced_comment") or "",
                        bounced_by=dl.get("bounced_by") or "",
                        bounced_at=dl.get("bounced_at") or "",
                        prefill_note=dl.get("standard") or "",
                        prefill_deadline=dl.get("deadline") or task.get("deadline") or "",
                        prefill_freq=dl.get("freq") or task.get("feedback_freq") or "weekly",
                        prefill_status=dl.get("report_status") or "推进中",
                        prefill_pct=dl.get("progress_pct"),
                        prefill_progress_note=dl.get("progress_note") or "",
                        prefill_delay_note=str((first_rep_cand or {}).get("delay_note") or ""),
                        prefill_offline_reported=bool((first_rep_cand or {}).get("offline_reported")),
                        prefill_milestones=dl.get("milestones") or [],
                        attachments=first_rep_atts,
                    )
                )

    # 2. 推进阶段：仅主办支线走常态随时填报（report）与流转中撤回重填（withdraw_report）
    if task["stage"] == "active":
        today_d = today_cn()
        for dl in dept_lines:
            if dl.get("kind") == "coop" or dl["line_status"] != "active":
                continue
            flow_rep = dl.get("flow_report") or next(
                (rp for rp in (dl.get("open_reports") or []) if rp.get("status") == "flow"),
                None,
            )
            ex_u = str(dl.get("executor") or "")
            is_exec = ex_u == caller or (
                not ex_u and dl["dept_id"] in member_depts
            )
            is_mgr = (
                caller in (dl.get("dept_head"), dl.get("dept_admin"))
                or caller in (dl.get("dept_heads") or [])
                or dl["dept_id"] in dept_roles_me
            )
            if flow_rep is not None:
                active_rep_steps = [
                    s
                    for s in steps_out
                    if s.get("stage") == "report"
                    and s.get("report_id") == flow_rep["id"]
                    and s.get("status") == "active"
                ]
                is_cur_approver = any(
                    s.get("approver") == caller for s in active_rep_steps
                )
                if (is_exec or flow_rep.get("submitted_by") == caller or is_mgr) and not is_cur_approver:
                    if active_rep_steps:
                        first_st = active_rep_steps[0]
                        ro_nm = ROLE_LABELS.get(str(first_st.get("role") or ""), "")
                        ap_names: list[str] = []
                        for s_item in active_rep_steps:
                            ap_u = str(s_item.get("approver") or "")
                            ap_nm = rnames.get(ap_u, ap_u)
                            if ap_nm and ap_nm not in ap_names:
                                ap_names.append(ap_nm)
                        joined_nm = " / ".join(ap_names)
                        approver_label = f"{ro_nm} · {joined_nm}" if (ro_nm and joined_nm) else (joined_nm or ro_nm)
                    else:
                        hb = str(flow_rep.get("held_by") or "")
                        approver_label = flow_rep.get("approver_label") or (rnames.get(hb, hb) if hb else "")
                    actions.append(
                        _base_item(
                            "withdraw_report",
                            report_id=flow_rep["id"],
                            dept_id=dl["dept_id"],
                            dept_name=dl["dept_name"],
                            branch_kind=dl["kind"],
                            is_proxy=not is_exec and flow_rep.get("submitted_by") != caller,
                            executor=ex_u,
                            executor_name=rnames.get(ex_u, ex_u) if ex_u else "",
                            prefill_status=flow_rep.get("report_status") or flow_rep.get("prefill_status") or "推进中",
                            prefill_pct=(
                                flow_rep.get("progress_pct")
                                if flow_rep.get("progress_pct") is not None
                                else flow_rep.get("prefill_pct")
                            ),
                            prefill_note=flow_rep.get("progress_note") or flow_rep.get("prefill_note") or "",
                            prefill_delay_note=flow_rep.get("delay_note") or "",
                            submitted_at=str(flow_rep.get("submitted_at") or ""),
                            approver_label=approver_label,
                            attachments=flow_rep.get("attachments") or [],
                        )
                    )
                continue

            if not (is_exec or is_mgr):
                continue

            freq = (
                dl.get("freq")
                if dl.get("freq") in FREQ_LABELS
                else (
                    task.get("feedback_freq")
                    if task.get("feedback_freq") in FREQ_LABELS
                    else "weekly"
                )
            )
            freq_label = FREQ_LABELS.get(freq, "按周")
            if "period_satisfied" in dl:
                period_satisfied = bool(dl["period_satisfied"])
            else:
                nat_s, nat_e = period_bounds_for_date(freq, today_d)
                hist_candidates = list(dl.get("history_reports") or [])
                if dl.get("prior"):
                    hist_candidates.append(dl["prior"])
                period_satisfied = any(
                    rp
                    and rp.get("status") != "voided"
                    and rp.get("submitted_at")
                    and (
                        (nat_s <= str(rp.get("period_start") or "")[:10] <= nat_e)
                        or (nat_s <= date_str_cn(rp.get("submitted_at")) <= nat_e)
                    )
                    for rp in hist_candidates
                )

            branch_open = [
                rp for rp in (dl.get("open_reports") or []) if rp.get("status") == "open"
            ]
            prior_rep = dl.get("prior") or ((dl.get("history_reports") or [None])[0]) or {}
            last_note = prior_rep.get("progress_note") or dl.get("progress_note") or ""
            last_pct = (
                prior_rep.get("progress_pct")
                if prior_rep.get("progress_pct") is not None
                else dl.get("progress_pct")
            )

            if branch_open:
                branch_open_sorted = sorted(branch_open, key=lambda r: r["id"])
                primary_rep = branch_open_sorted[0]
                latest_open = branch_open_sorted[-1]
                has_bounce = bool(dl.get("bounced_comment") or latest_open.get("bounced_comment"))
                prefill_note = (
                    latest_open.get("progress_note")
                    or primary_rep.get("progress_note")
                    or (prior_rep.get("progress_note") if has_bounce else "")
                    or ""
                )
                prefill_status = (
                    latest_open.get("report_status")
                    or primary_rep.get("report_status")
                    or (prior_rep.get("report_status") if has_bounce else "")
                    or "推进中"
                )
                prefill_pct = (
                    latest_open.get("progress_pct")
                    if latest_open.get("progress_pct") is not None
                    else (
                        primary_rep.get("progress_pct")
                        if primary_rep.get("progress_pct") is not None
                        else last_pct
                    )
                )
                actions.append(
                    _base_item(
                        "report",
                        report_id=primary_rep["id"],
                        dept_id=dl["dept_id"],
                        dept_name=dl["dept_name"],
                        branch_kind=dl["kind"],
                        is_proxy=not is_exec,
                        executor=ex_u,
                        executor_name=rnames.get(ex_u, ex_u) if ex_u else "",
                        freq=freq,
                        freq_label=freq_label,
                        period_satisfied=period_satisfied,
                        bounced_comment=latest_open.get("bounced_comment") or dl.get("bounced_comment") or "",
                        bounced_by=latest_open.get("bounced_by") or dl.get("bounced_by") or "",
                        bounced_at=latest_open.get("bounced_at") or dl.get("bounced_at") or "",
                        prefill_note=prefill_note,
                        prefill_status=prefill_status,
                        prefill_pct=prefill_pct,
                        prefill_delay_note=latest_open.get("delay_note") or "",
                        prefill_offline_reported=bool(
                            latest_open.get("offline_reported") or primary_rep.get("offline_reported")
                        ),
                        last_note=last_note,
                        last_pct=last_pct,
                        periods_count=len(branch_open_sorted),
                        late_count=sum(1 for rp in branch_open_sorted if rp.get("late")),
                        attachments=latest_open.get("attachments") or primary_rep.get("attachments") or [],
                        draft_restored=bool(dl.get("draft_restored")),
                        milestones=dl.get("milestones") or [],
                        mreport_sync_hint=dl.get("mreport_sync_hint"),
                        consecutive_no_progress=int(dl.get("consecutive_no_progress") or 0),
                        no_progress_fuse_active=bool(dl.get("no_progress_fuse_active")),
                        no_progress_fuse_hint=str(dl.get("no_progress_fuse_hint") or ""),
                        open_reports=[
                            {
                                "id": rp["id"],
                                "period_kind": rp["period_kind"],
                                "period_start": rp["period_start"],
                                "period_end": rp["period_end"],
                                "late": rp["late"],
                            }
                            for rp in branch_open_sorted
                        ],
                    )
                )
            else:
                bounced_cm = dl.get("bounced_comment") or ""
                prefill_note = (prior_rep.get("progress_note") or dl.get("progress_note") or "") if bounced_cm else ""
                prefill_status = (
                    (prior_rep.get("report_status") or dl.get("report_status") or "推进中")
                    if bounced_cm
                    else "推进中"
                )
                actions.append(
                    _base_item(
                        "report",
                        report_id=None,
                        dept_id=dl["dept_id"],
                        dept_name=dl["dept_name"],
                        branch_kind=dl["kind"],
                        is_proxy=not is_exec,
                        executor=ex_u,
                        executor_name=rnames.get(ex_u, ex_u) if ex_u else "",
                        freq=freq,
                        freq_label=freq_label,
                        period_satisfied=period_satisfied,
                        bounced_comment=bounced_cm,
                        bounced_by=dl.get("bounced_by") or "",
                        bounced_at=dl.get("bounced_at") or "",
                        prefill_note=prefill_note,
                        prefill_status=prefill_status,
                        prefill_pct=last_pct,
                        prefill_delay_note="",
                        prefill_offline_reported=False,
                        last_note=last_note,
                        last_pct=last_pct,
                        periods_count=0,
                        late_count=0,
                        attachments=[],
                        draft_restored=bool(dl.get("draft_restored")),
                        milestones=dl.get("milestones") or [],
                        mreport_sync_hint=dl.get("mreport_sync_hint"),
                        consecutive_no_progress=int(dl.get("consecutive_no_progress") or 0),
                        no_progress_fuse_active=bool(dl.get("no_progress_fuse_active")),
                        no_progress_fuse_hint=str(dl.get("no_progress_fuse_hint") or ""),
                        open_reports=[],
                    )
                )

    # 3. 各阶段轮到本人签批的步骤（approve_accept / approve_report / score_completion / approve_change / approve_assess）
    stage_action_map = {
        "accept": "approve_accept",
        "report": "approve_report",
        "completion": "score_completion",
        "change": "approve_change",
        "assess": "approve_assess",
    }
    change_by_id = {c["id"]: c for c in changes_out}
    assess_by_id = {a["id"]: a for a in assessments_out}
    rep_by_id = {}
    for dl in dept_lines:
        if dl.get("flow_report"):
            rep_by_id[dl["flow_report"]["id"]] = dl["flow_report"]
        for rp in (dl.get("open_reports") or []) + (dl.get("history_reports") or []):
            rep_by_id[rp["id"]] = rp

    for st in steps_out:
        if st.get("status") != "active" or st.get("kind") != "approve" or st.get("approver") != caller:
            continue
        stg = st.get("stage") or ""
        did = st.get("dept_id")
        dl = line_by_dept.get(did) if did else None
        has_later = any(
            s2.get("stage") == stg
            and s2.get("step_group") == st.get("step_group")
            and s2.get("dept_id") == did
            and s2.get("report_id") == st.get("report_id")
            and s2.get("round") == st.get("round")
            and (s2.get("step_no") or 0) > (st.get("step_no") or 0)
            and s2.get("status") == "pending"
            for s2 in steps_out
        )
        if stg == "completion" and has_later:
            act_kind = "approve_completion"
        else:
            act_kind = stage_action_map.get(stg, "approve_report")

        rep_obj = rep_by_id.get(st.get("report_id")) if stg == "report" else None
        ch_obj = change_by_id.get(st.get("report_id")) if stg == "change" else None
        as_obj = assess_by_id.get(st.get("report_id")) if stg == "assess" else None

        # 向任务下达领导透出前序牵头领导（分管领导）签署的把关汇报意见，以及同层已签销项会签领导评定意见
        leader_endorsements: list[dict] = []
        if st.get("role") in ("issue_leader", "principal"):
            seen_endorsers: set[tuple[str, str]] = set()
            for s_prev in steps_out:
                if s_prev.get("status") != "approved":
                    continue
                is_prev_lead = s_prev.get("role") == "lead_leader"
                is_peer_comp = bool(
                    stg == "completion"
                    and s_prev.get("stage") == "completion"
                    and s_prev.get("round") == st.get("round")
                    and s_prev.get("role") == st.get("role")
                    and s_prev.get("id") != st.get("id")
                )
                if not is_prev_lead and not is_peer_comp:
                    continue
                same_ctx = False
                if is_peer_comp:
                    same_ctx = True
                elif stg in ("report", "change", "assess"):
                    same_ctx = (
                        s_prev.get("stage") == stg
                        and s_prev.get("report_id") == st.get("report_id")
                    )
                elif stg == "accept":
                    same_ctx = s_prev.get("stage") == "accept"
                elif stg == "completion":
                    same_ctx = s_prev.get("stage") in ("completion", "report")
                if not same_ctx:
                    continue
                ap_u = str(s_prev.get("approver") or "")
                raw_cm = str(s_prev.get("comment") or "").strip()
                if is_peer_comp:
                    sc_txt = str(s_prev.get("score") or "").strip()
                    cm_txt = (
                        f"同层会签已评定「{sc_txt}」" + (f"：{raw_cm}" if raw_cm else "")
                        if sc_txt
                        else (raw_cm or "同层会签已同意")
                    )
                    dept_lbl = "同层会签"
                else:
                    cm_txt = raw_cm or "核实同意，呈报任务下达领导审定"
                    dept_lbl = s_prev.get("dept_name") or "整单牵头"
                key_pair = (ap_u, cm_txt)
                if ap_u and key_pair not in seen_endorsers:
                    seen_endorsers.add(key_pair)
                    leader_endorsements.append(
                        {
                            "approver": ap_u,
                            "approver_name": rnames.get(ap_u, ap_u),
                            "dept_name": dept_lbl,
                            "comment": cm_txt,
                            "acted_at": str(s_prev.get("acted_at") or ""),
                        }
                    )

        has_task_issuer = bool(task.get("issue_leader") or task.get("issue_leaders"))
        is_reporting_to_issuer = bool(
            st.get("role") == "lead_leader"
            and (has_later or (stg in ("accept", "completion") and has_task_issuer))
        )

        summary_groups = None
        plan_summary = None
        change_summary = None
        if stg in ("accept", "completion"):
            if (st.get("step_group") or "branch") == "summary":
                summary_groups = {
                    "resp": [
                        {
                            "dept_id": l["dept_id"],
                            "dept_name": l["dept_name"],
                            "executor_name": l.get("executor_name") or rnames.get(l.get("executor") or "", l.get("executor") or ""),
                            "standard": l.get("standard") or "",
                            "deadline": l.get("deadline") or "",
                            "report_status": l.get("report_status") or "",
                            "progress_note": l.get("progress_note") or "",
                            "progress_pct": l.get("progress_pct"),
                            "freq_label": FREQ_LABELS.get(l.get("freq") or "weekly", "按周"),
                        }
                        for l in dept_lines
                        if l.get("kind") == "resp"
                    ],
                    "coop": [
                        {
                            "dept_id": l["dept_id"],
                            "dept_name": l["dept_name"],
                            "standard": l.get("standard") or "",
                            "deadline": l.get("deadline") or "",
                            "progress_note": l.get("progress_note") or "",
                            "progress_pct": l.get("progress_pct"),
                            "freq_label": FREQ_LABELS.get(l.get("freq") or "weekly", "按周"),
                        }
                        for l in dept_lines
                        if l.get("kind") == "coop"
                    ],
                }
            elif dl and stg == "accept":
                plan_summary = {
                    "dept_name": dl["dept_name"],
                    "executor_name": dl.get("executor_name") or rnames.get(dl.get("executor") or "", dl.get("executor") or ""),
                    "standard": dl.get("standard") or "",
                    "deadline": dl.get("deadline") or "",
                    "freq_label": FREQ_LABELS.get(dl.get("freq") or "weekly", "按周"),
                    "report_status": dl.get("report_status") or "",
                    "progress_pct": dl.get("progress_pct"),
                    "progress_note": dl.get("progress_note") or "",
                }
        elif stg == "change" and ch_obj:
            change_summary = {
                "dept_name": ch_obj.get("dept_name") or (dl["dept_name"] if dl else ""),
                "new_deadline": ch_obj.get("new_deadline") or "",
                "new_freq_label": FREQ_LABELS.get(ch_obj.get("new_freq") or "", ch_obj.get("new_freq") or ""),
                "new_criteria": ch_obj.get("new_criteria") or "",
                "reason": ch_obj.get("reason") or "",
            }

        actions.append(
            _base_item(
                act_kind,
                step_id=st["id"],
                report_id=st.get("report_id") if stg == "report" else None,
                change_id=st.get("report_id") if stg == "change" else None,
                assessment_id=st.get("report_id") if stg == "assess" else None,
                dept_id=did,
                dept_name=st.get("dept_name") or (dl["dept_name"] if dl else "全单汇总"),
                branch_kind=dl["kind"] if dl else None,
                role=st.get("role") or "",
                role_label=ROLE_LABELS.get(st.get("role") or "", ""),
                step_group=st.get("step_group") or "branch",
                is_first_report=bool(stg == "accept"),
                score_required=bool(stg == "completion" and not has_later),
                is_reporting_to_issuer=is_reporting_to_issuer,
                leader_endorsements=leader_endorsements,
                delay_note=rep_obj.get("delay_note") or "" if rep_obj else "",
                summary_groups=summary_groups,
                plan_summary=plan_summary,
                change_summary=change_summary,
                report_check=rep_obj.get("check") if rep_obj else None,
                attachments=(
                    (rep_obj.get("attachments") if rep_obj else None)
                    or (
                        (dl.get("flow_report") or {}).get("attachments")
                        if stg == "accept" and dl
                        else None
                    )
                    or (ch_obj.get("attachments") if ch_obj else None)
                    or (as_obj.get("attachments") if as_obj else None)
                    or []
                ),
                prefill_note=(
                    (rep_obj.get("progress_note") if rep_obj else "")
                    or (ch_obj.get("reason") if ch_obj else "")
                    or (as_obj.get("note") if as_obj else "")
                    or (dl.get("standard") if dl and stg == "accept" else "")
                    or ""
                ),
                prefill_status=rep_obj.get("report_status") if rep_obj else "",
                prefill_pct=rep_obj.get("progress_pct") if rep_obj else None,
            )
        )

    # 4. 牵头领导向任务下达领导提交的阶段汇报待本人审阅（review_leader_report）
    for lr in leader_reports_out or []:
        if lr.get("can_review") and lr.get("status") == "pending":
            au = lr.get("author") or ""
            actions.append(
                _base_item(
                    "review_leader_report",
                    leader_report_id=lr["id"],
                    prefill_note=lr.get("summary") or "",
                    leader_report_summary=lr.get("summary") or "",
                    leader_report_author=au,
                    leader_report_author_name=lr.get("author_name") or rnames.get(au, au),
                    leader_report_created_at=str(lr.get("created_at") or ""),
                    attachments=lr.get("attachments") or [],
                )
            )

    # 5. 领导最新要求待本人知晓（ack_directive）
    for d in directives_out:
        if d.get("my_unacked"):
            author_u = d.get("author") or ""
            actions.append(
                _base_item(
                    "ack_directive",
                    directive_id=d["id"],
                    prefill_note=d.get("text") or d.get("note") or "",
                    directive_text=d.get("text") or d.get("note") or "",
                    directive_author=author_u,
                    directive_author_name=rnames.get(author_u, author_u),
                    directive_created_at=str(d.get("created_at") or ""),
                )
            )

    # 6. 任务退回知晓提醒（ack_return_notice：部门负责人/管理员、牵头领导、督办专责）
    for nt in notices_out or []:
        if nt.get("acked_at"):
            continue
        act_u = str(nt.get("actor") or "")
        actions.append(
            _base_item(
                "ack_return_notice",
                notice_id=nt["id"],
                dept_id=nt.get("dept_id"),
                dept_name=nt.get("dept_name") or "",
                ref_stage=nt.get("ref_stage") or "",
                ref_stage_label=nt.get("ref_stage_label") or "任务退回",
                bounced_comment=nt.get("comment") or "",
                bounced_by=act_u,
                bounced_at=str(nt.get("created_at") or ""),
                notice_actor=act_u,
                notice_actor_name=nt.get("actor_name") or rnames.get(act_u, act_u),
                notice_comment=nt.get("comment") or "",
                notice_created_at=str(nt.get("created_at") or ""),
            )
        )

    actions.sort(key=lambda a: 1 if a.get("is_proxy") else 0)
    return actions
