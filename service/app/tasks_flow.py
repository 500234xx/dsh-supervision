"""督办 2.0 任务全周期流转引擎（1.1 立项发布 → 1.2 主配同构落实与后置合并审批 → 2.2 变更/专责直改/双推最新要求 → 2.3 任务考核）。"""

import base64
import datetime
import json
import math
import mimetypes
import re
import urllib.parse

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import bindparam, text

from app.auth_org import (
    _inspectors,
    _is_admin,
    _is_inspector,
    _is_principal,
    _is_sup_admin,
    _my_admin_depts,
    _my_dept_roles,
    _my_head_depts,
    _my_leader_depts,
    _my_supervisor_depts,
    _org_map,
    _platform_directory,
    _require_browser,
    _require_inspector,
    _require_inspector_or_admin,
    _require_user,
    _user_member_depts,
    _users_directory,
)
from app.categories import get_category_row, get_l1_l2_dict_rows
from app.db import (
    _jload_dict,
    _jload_list,
    _now_iso,
    _safe_date,
    engine,
    generate_task_code,
)
from app.doc_extract import NoTextExtracted, extract_text, is_doc_name
from app.llm import LLMServiceError, llm_similar_tasks
from app.xlsx_norm import normalize_xlsx

VALID_FREQS = ("weekly", "monthly", "quarterly")
VALID_STATUSES = ("推进中", "已完成", "延期", "滞后")
SCORE_TIERS = ("优秀", "良好", "合格", "未完成")

# 国网信通部门常用简称映射表
DEPT_ABBREV_MAP = {
    "综合部": "综合管理部",
    "办公室": "综合管理部",
    "技发部": "技术发展部",
    "发展部": "技术发展部",
    "科技部": "技术发展部",
    "安监部": "安全监察部",
    "安全部": "安全监察部",
    "党建部": "党委党建部",
    "政工部": "党委党建部",
    "财务部": "财务资产部",
    "财资部": "财务资产部",
    "信通调控": "调控中心",
    "数服中心": "数字业务服务中心",
    "业务中心": "数字业务服务中心",
    "平台中心": "数字平台架构中心",
    "架构中心": "数字平台架构中心",
    "数据中心": "数据资产运营中心",
    "数运中心": "数据资产运营中心",
    "通信中心": "通信建设运维中心",
    "运检中心": "通信建设运维中心",
    "建运中心": "通信建设运维中心",
    "通信运检中心": "通信建设运维中心",
}


def build_dept_alias_lookup(org_depts: list[dict]) -> dict[str, int]:
    """构建「全称 + ISC简称 + 国网常用简称 → dept_id」精确解析字典。"""
    enabled = [d for d in org_depts if d.get("enabled", True)]
    all_d = enabled + [d for d in org_depts if not d.get("enabled", True)]
    by_name: dict[str, int] = {}
    by_isc: dict[str, int] = {}
    for d in all_d:
        nm = (d.get("name") or "").strip()
        if nm and nm not in by_name:
            by_name[nm] = d["id"]
        io = (d.get("isc_org_id") or "").strip()
        if io:
            by_isc[io] = d["id"]

    pdir = _platform_directory() or {}
    for o in pdir.get("orgs") or []:
        oid = (o.get("bizorg_id") or "").strip()
        short = (o.get("short_name") or "").strip()
        if oid in by_isc and short and short not in by_name:
            by_name[short] = by_isc[oid]

    for abbr, full_nm in DEPT_ABBREV_MAP.items():
        if full_nm in by_name and abbr not in by_name:
            by_name[abbr] = by_name[full_nm]
    return by_name


def resolve_dept_names(raw_names: list, org_depts: list[dict]) -> tuple[list[int], list[str]]:
    """将部门名称/简称数组解析为去重保序的 (dept_ids, unresolved_names)。严禁无中生有塞默认部门。"""
    lookup = build_dept_alias_lookup(org_depts)
    ids: list[int] = []
    bad: list[str] = []
    for item in raw_names or []:
        for token in re.split(r"[/,，、；;\s]+", str(item or "").strip()):
            tok = token.strip()
            if not tok:
                continue
            did = lookup.get(tok)
            if did is None:
                bad.append(tok)
            elif did not in ids:
                ids.append(did)
    return ids, bad


def _clean_user_list(val) -> list[str]:
    """规整有序人员列表（去空、保序；同列表重复保留最后一次出现以符合后置合并）。"""
    if isinstance(val, str):
        raw = [x.strip() for x in re.split(r"[,，、/\s]+", val) if x.strip()]
    elif isinstance(val, list):
        raw = [str(x or "").strip() for x in val if str(x or "").strip()]
    else:
        raw = []
    dedup_rev: list[str] = []
    for u in reversed(raw):
        if u not in dedup_rev:
            dedup_rev.append(u)
    return list(reversed(dedup_rev))


def _task_lines(conn, task_id: int) -> list:
    return (
        conn.execute(
            text(
                "SELECT * FROM sup_task_depts WHERE task_id = :i"
                " ORDER BY CASE WHEN kind = 'resp' THEN 0 ELSE 1 END, id"
            ),
            {"i": task_id},
        )
        .mappings()
        .all()
    )


def _line_people(line) -> set[str]:
    ppl = {
        p
        for p in (
            line.get("executor"),
            line.get("supervisor_head"),
            line.get("dept_admin"),
            line.get("dept_head"),
            line.get("lead_leader"),
        )
        if p
    }
    ppl.update(_jload_list(line.get("lead_leaders")))
    return ppl


def _task_people(task, lines=None) -> set[str]:
    ppl = {
        p
        for p in (
            task["executor"],
            task["lead_leader"],
            task["issue_leader"],
            task["principal"],
        )
        if p
    }
    ppl.update(_jload_list(task.get("issue_leaders")))
    for l in lines or []:
        ppl.update(_line_people(l))
    return ppl


def _task_visible(
    task,
    username: str,
    inspectors: set[str],
    dept_roles_of: set[int],
    involved: set[int] | None = None,
    people: set[str] | None = None,
    is_principal: bool | None = None,
) -> bool:
    """可见范围：督办专责/主要负责人全见；任一主办/配合部门成员与角色可见；流程干系人可见。"""
    if username in inspectors:
        return True
    if is_principal if is_principal is not None else _is_principal(username):
        return True
    depts = involved if involved is not None else ({task["dept_id"]} if task["dept_id"] else set())
    if depts & (dept_roles_of | _user_member_depts(username) | _my_leader_depts(username)):
        return True
    if people and username in people:
        return True
    return username in _task_people(task)


def _compute_lead_eq_issue(cat_fields: dict, issue_leaders: list[str], branch_rows: list[dict]) -> bool:
    """自动标识同一人是否跨级重复出现在支线节点与任务下达领导（触发同人后置合并）。"""
    issue_set = set(issue_leaders) if cat_fields.get("issue_leader", True) else set()
    for br in branch_rows:
        sup = br.get("supervisor_head") or ""
        dh = (br.get("dept_head") or "") if cat_fields.get("dept_head", True) else ""
        lls = _clean_user_list(br.get("lead_leaders")) if cat_fields.get("lead_leader", True) else []
        chain = [u for u in ([sup, dh] + lls) if u]
        if len(chain) != len(set(chain)):
            return True
        if issue_set and (set(chain) & issue_set):
            return True
    return False


def recompute_task_aggregates(conn, task_id: int, today: datetime.date | None = None) -> dict:
    """零歧义整单状态与进度合并公式：
    - 整单主进度 = 主办（resp）支线进度均值；配合（coop）进度独立存 coop_progress_pct，绝不混算；
    - 整单主完成时限 = 主办（resp）支线最晚完成时限；
    - 任一主办支线超期 -> 整单标滞后并记录 overdue_resp_depts（红标点名超期主办部门）；
    - 主办均正常、仅配合支线超期 -> 整单主状态保持推进中，记录 coop_lag_depts（独立黄标 [配合滞后：××]）。
    """
    today_d = today or datetime.date.today()
    today_iso = today_d.isoformat()
    task = conn.execute(
        text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
    ).mappings().first()
    if not task:
        return {}
    lines = _task_lines(conn, task_id)
    dept_names = {
        r.id: r.name
        for r in conn.execute(text("SELECT id, name FROM departments")).all()
    }
    resp_lines = [l for l in lines if l["kind"] == "resp"]
    coop_lines = [l for l in lines if l["kind"] == "coop"]

    def _avg_pct(subset) -> float | None:
        if not subset:
            return None
        vals = []
        any_reported = False
        for l in subset:
            if l["line_status"] in ("line_completed", "archived"):
                vals.append(100.0 if l["progress_pct"] is None else float(l["progress_pct"]))
                any_reported = True
            elif l["progress_pct"] is not None:
                vals.append(float(l["progress_pct"]))
                any_reported = True
            else:
                vals.append(0.0)
        return round(sum(vals) / len(vals), 1) if any_reported else None

    resp_pct = _avg_pct(resp_lines)
    coop_pct = _avg_pct(coop_lines)

    resp_deadlines = [
        str(l["deadline"]).strip()
        for l in resp_lines
        if l["deadline"] and _safe_date(l["deadline"])
    ]
    main_deadline = max(resp_deadlines) if resp_deadlines else (task["deadline"] or "")

    overdue_resp: list[str] = []
    coop_lag: list[str] = []
    if task["stage"] != "archived":
        for l in resp_lines:
            dl = _safe_date(l["deadline"])
            if dl and dl.isoformat() < today_iso and l["line_status"] not in ("line_completed", "archived"):
                dnm = dept_names.get(l["dept_id"], f"#{l['dept_id']}")
                if dnm not in overdue_resp:
                    overdue_resp.append(dnm)
        for l in coop_lines:
            dl = _safe_date(l["deadline"])
            if dl and dl.isoformat() < today_iso and l["line_status"] not in ("line_completed", "archived"):
                dnm = dept_names.get(l["dept_id"], f"#{l['dept_id']}")
                if dnm not in coop_lag:
                    coop_lag.append(dnm)

    if task["stage"] == "archived":
        main_status = "已完成"
    elif overdue_resp:
        main_status = "滞后"
    elif any(l["report_status"] == "延期" for l in resp_lines):
        main_status = "延期"
    elif any(l["report_status"] == "滞后" for l in resp_lines):
        main_status = "滞后"
    elif resp_lines and all(l["line_status"] in ("line_completed", "archived") for l in resp_lines):
        main_status = "已完成"
    else:
        main_status = "推进中"

    notes = []
    for l in resp_lines:
        if l["progress_note"]:
            dnm = dept_names.get(l["dept_id"], "")
            notes.append(f"{dnm}：{l['progress_note']}" if len(resp_lines) > 1 and dnm else l["progress_note"])
    main_progress = "；".join(notes) if notes else (task["progress"] or "")

    conn.execute(
        text(
            "UPDATE sup_tasks SET"
            " deadline = :dl,"
            " progress_pct = :rp,"
            " coop_progress_pct = :cp,"
            " overdue_resp_depts = :ord,"
            " coop_lag_depts = :cld,"
            " status = :st,"
            " progress = :pg"
            " WHERE id = :i"
        ),
        {
            "dl": main_deadline,
            "rp": resp_pct,
            "cp": coop_pct,
            "ord": json.dumps(overdue_resp, ensure_ascii=False),
            "cld": json.dumps(coop_lag, ensure_ascii=False),
            "st": main_status,
            "pg": main_progress,
            "i": task_id,
        },
    )
    return {
        "deadline": main_deadline,
        "progress_pct": resp_pct,
        "coop_progress_pct": coop_pct,
        "overdue_resp_depts": overdue_resp,
        "coop_lag_depts": coop_lag,
        "status": main_status,
    }


def build_deduped_steps(
    raw_pairs: list[tuple[str, str]],
    later_users: set[str] | None = None,
    later_label: str = "上级汇总节点",
) -> list[dict]:
    """同人后置合并引擎：若同一人在后续节点（或 later_users）再次出现，前序节点标 merged 自动跳过，
    仅保留其最后一道最高节点为待批状态（首个可执行节点标 active，后续可执行节点标 pending）。
    """
    later = set(later_users or set())
    valid = [(role, str(u).strip()) for role, u in raw_pairs if str(u or "").strip()]
    built: list[dict] = []
    first_active_assigned = False
    for idx, (role, user) in enumerate(valid):
        appears_later_in_chain = any(u2 == user for _, u2 in valid[idx + 1 :])
        appears_in_summary = user in later
        if appears_later_in_chain or appears_in_summary:
            target_desc = later_label if appears_in_summary and not appears_later_in_chain else "后续更高节点"
            built.append(
                {
                    "step_no": idx + 1,
                    "role": role,
                    "approver": user,
                    "status": "merged",
                    "comment": f"同人后置合并（留至{target_desc}统一签批一次）",
                }
            )
        else:
            st = "active" if not first_active_assigned else "pending"
            first_active_assigned = True
            built.append(
                {
                    "step_no": idx + 1,
                    "role": role,
                    "approver": user,
                    "status": st,
                    "comment": "",
                }
            )
    return built


def insert_step_rows(
    conn,
    *,
    task_id: int,
    stage: str,
    round_no: int,
    step_defs: list[dict],
    report_id: int | None = None,
    dept_id: int | None = None,
    step_group: str = "branch",
) -> int:
    """将步骤写入 sup_steps，返回需要人工审批（active/pending）的步骤数。"""
    actionable = 0
    now_iso = _now_iso()
    for sd in step_defs:
        if sd["status"] in ("active", "pending"):
            actionable += 1
        conn.execute(
            text(
                "INSERT INTO sup_steps"
                " (task_id, stage, report_id, dept_id, step_group, round, step_no,"
                "  role, approver, kind, status, comment, acted_at, created_at)"
                " VALUES (:t, :st, :rid, :d, :sg, :r, :n, :ro, :ap, 'approve', :s, :cm, :acted, :now)"
            ),
            {
                "t": task_id,
                "st": stage,
                "rid": report_id,
                "d": dept_id,
                "sg": step_group,
                "r": round_no,
                "n": sd["step_no"],
                "ro": sd["role"],
                "ap": sd["approver"],
                "s": sd["status"],
                "cm": sd.get("comment") or "",
                "acted": now_iso if sd["status"] == "merged" else None,
                "now": now_iso,
            },
        )
    return actionable


def _branch_role_pairs(cat_fields: dict, branch) -> list[tuple[str, str]]:
    """按任务类别启用的角色字段构建单支线审批序列：任务监管主任(可选) → 部门负责人 → 本线牵头领导(有序串行)。"""
    pairs: list[tuple[str, str]] = []
    if cat_fields.get("supervisor_head", True) and branch.get("supervisor_head"):
        pairs.append(("supervisor_head", branch["supervisor_head"]))
    if cat_fields.get("dept_head", True) and branch.get("dept_head"):
        pairs.append(("dept_head", branch["dept_head"]))
    if cat_fields.get("lead_leader", True):
        lls = _clean_user_list(_jload_list(branch.get("lead_leaders")))
        if not lls and branch.get("lead_leader"):
            lls = [branch["lead_leader"]]
        for u in lls:
            pairs.append(("lead_leader", u))
    return pairs


def _task_issue_leaders(cat_fields: dict, task) -> list[str]:
    if not cat_fields.get("issue_leader", True):
        return []
    ils = _clean_user_list(_jload_list(task.get("issue_leaders")))
    if not ils and task.get("issue_leader"):
        ils = [task["issue_leader"]]
    return ils


def _advance_accept_convergence(conn, task_id: int) -> None:
    """检查 1.2 所有主办+配合支线是否均已完成本线审批：
    - 若全部支线均达 branch_approved：
      * 若该类别启用且配置了 issue_leaders：生成上下分区汇总终审步（step_group='summary'）；
      * 否则（无任务下达领导）：整单直接转为 active 生效，所有支线进入 active 在办态！
    """
    task = conn.execute(
        text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
    ).mappings().first()
    if not task or task["stage"] != "pending_accept":
        return
    lines = _task_lines(conn, task_id)
    if not lines or any(l["line_status"] != "branch_approved" for l in lines):
        return

    # 检查是否已有在途 summary 步
    existing_summary = conn.execute(
        text(
            "SELECT 1 FROM sup_steps"
            " WHERE task_id = :t AND stage = 'accept' AND step_group = 'summary'"
            " AND status IN ('active', 'pending') LIMIT 1"
        ),
        {"t": task_id},
    ).first()
    if existing_summary:
        return

    cat = get_category_row(conn, task["category_id"])
    cat_fields = (cat or {}).get("config", {}).get("fields", {})
    issue_leaders = _task_issue_leaders(cat_fields, task)
    if issue_leaders:
        next_round = (
            conn.execute(
                text(
                    "SELECT COALESCE(MAX(round), 0) + 1 FROM sup_steps"
                    " WHERE task_id = :t AND stage = 'accept' AND step_group = 'summary'"
                ),
                {"t": task_id},
            ).scalar()
            or 1
        )
        step_defs = build_deduped_steps(
            [("issue_leader", u) for u in issue_leaders]
        )
        actionable = insert_step_rows(
            conn,
            task_id=task_id,
            stage="accept",
            round_no=int(next_round),
            step_defs=step_defs,
            dept_id=None,
            step_group="summary",
        )
        if actionable > 0:
            return

    # 无需任务下达领导终审：整单正式生效（active）
    _activate_task(conn, task_id)


def _activate_task(conn, task_id: int) -> None:
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    conn.execute(
        text(
            "UPDATE sup_tasks SET stage = 'active', activated_at = COALESCE(activated_at, :at)"
            " WHERE id = :i"
        ),
        {"at": now_iso, "i": task_id},
    )
    conn.execute(
        text(
            "UPDATE sup_task_depts SET line_status = 'active'"
            " WHERE task_id = :t AND line_status NOT IN ('line_completed', 'archived')"
        ),
        {"t": task_id},
    )
    recompute_task_aggregates(conn, task_id)


def _highest_completion_approvers(cat_fields: dict, task, lines: list) -> list[tuple[str, str]]:
    """2.1 全部支线完成后的四档销项打分审批人：取该任务类别启用的最高审批角色。"""
    ils = _task_issue_leaders(cat_fields, task)
    if ils:
        return [("issue_leader", u) for u in ils]
    if cat_fields.get("lead_leader", True):
        leaders: list[str] = []
        for l in lines:
            for u in _clean_user_list(_jload_list(l.get("lead_leaders"))):
                leaders.append(u)
            if not _jload_list(l.get("lead_leaders")) and l.get("lead_leader"):
                leaders.append(l["lead_leader"])
        if leaders:
            return [("lead_leader", u) for u in _clean_user_list(leaders)]
    heads = [
        l["dept_head"]
        for l in lines
        if l["kind"] == "resp" and l.get("dept_head")
    ] or [l["dept_head"] for l in lines if l.get("dept_head")]
    return [("dept_head", u) for u in _clean_user_list(heads)]


def trigger_completion_convergence(conn, task_id: int, report_id: int | None = None) -> None:
    """当所有主办与配合支线均达 line_completed（本部门已结项）时，开启上下分区合并四档打分审批。"""
    task = conn.execute(
        text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
    ).mappings().first()
    if not task or task["stage"] != "active":
        return
    lines = _task_lines(conn, task_id)
    if not lines or any(l["line_status"] != "line_completed" for l in lines):
        return
    in_flight = conn.execute(
        text(
            "SELECT 1 FROM sup_steps"
            " WHERE task_id = :t AND stage = 'completion'"
            " AND status IN ('active', 'pending') LIMIT 1"
        ),
        {"t": task_id},
    ).first()
    if in_flight:
        return

    cat = get_category_row(conn, task["category_id"])
    cat_fields = (cat or {}).get("config", {}).get("fields", {})
    raw_pairs = _highest_completion_approvers(cat_fields, task, lines)
    step_defs = build_deduped_steps(raw_pairs)
    next_round = (
        conn.execute(
            text(
                "SELECT COALESCE(MAX(round), 0) + 1 FROM sup_steps"
                " WHERE task_id = :t AND stage = 'completion'"
            ),
            {"t": task_id},
        ).scalar()
        or 1
    )
    actionable = insert_step_rows(
        conn,
        task_id=task_id,
        stage="completion",
        round_no=int(next_round),
        step_defs=step_defs,
        report_id=report_id,
        dept_id=None,
        step_group="summary",
    )
    if actionable == 0:
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        conn.execute(
            text(
                "UPDATE sup_tasks SET stage = 'archived', status = '已完成',"
                " archived_at = :at WHERE id = :i"
            ),
            {"at": now_iso, "i": task_id},
        )
        conn.execute(
            text("UPDATE sup_task_depts SET line_status = 'archived' WHERE task_id = :t"),
            {"t": task_id},
        )
        recompute_task_aggregates(conn, task_id)


def _save_attachments(
    conn,
    *,
    task_id: int,
    task_code: str,
    entity_type: str,
    entity_id: int,
    attachments: list | None,
    uploaded_by: str,
) -> list[dict]:
    saved = []
    for att in attachments or []:
        if not isinstance(att, dict):
            continue
        fname = str(att.get("file_name") or att.get("filename") or "").strip()
        fdata = str(att.get("file_data") or att.get("data_base64") or "").strip()
        if not fname or not fdata:
            continue
        if "," in fdata and fdata.startswith("data:"):
            fdata = fdata.split(",", 1)[1]
        mime = str(att.get("mime_type") or att.get("content_type") or "").strip()
        if not mime:
            mime = mimetypes.guess_type(fname)[0] or "application/octet-stream"
        try:
            raw_bytes = base64.b64decode(fdata)
            fsize = len(raw_bytes)
        except Exception:
            fsize = 0
        aid = conn.execute(
            text(
                "INSERT INTO sup_attachments"
                " (task_id, task_code, entity_type, entity_id, file_name, mime_type, file_size, file_data, uploaded_by)"
                " VALUES (:tid, :tc, :et, :eid, :fn, :mt, :fs, :fd, :u) RETURNING id"
            ),
            {
                "tid": task_id,
                "tc": task_code,
                "et": entity_type,
                "eid": entity_id,
                "fn": fname,
                "mt": mime,
                "fs": fsize,
                "fd": fdata,
                "u": uploaded_by,
            },
        ).scalar()
        saved.append({"id": aid, "file_name": fname, "mime_type": mime, "file_size": fsize})
    return saved


def _attachments_by_entity(conn, task_id: int) -> dict[tuple[str, int], list[dict]]:
    rows = conn.execute(
        text(
            "SELECT id, entity_type, entity_id, file_name, mime_type, file_size,"
            " uploaded_by, created_at FROM sup_attachments WHERE task_id = :t ORDER BY id"
        ),
        {"t": task_id},
    ).mappings().all()
    out: dict[tuple[str, int], list[dict]] = {}
    for r in rows:
        out.setdefault((r["entity_type"], r["entity_id"]), []).append(
            {
                "id": r["id"],
                "filename": r["file_name"],
                "file_name": r["file_name"],
                "content_type": r["mime_type"],
                "mime_type": r["mime_type"],
                "url": f"/api/supervision/attachments/{r['id']}",
                "file_size": r["file_size"],
                "uploaded_by": r["uploaded_by"],
                "created_at": str(r["created_at"] or ""),
            }
        )
    return out


# ==================== 面板身份与任务主干接口 ====================


def sup_me(request: Request):
    """返回当前登录人全量督办业务身份快照。"""
    name, err = _require_user(request)
    if err:
        return err
    return {
        "username": name,
        "inspector": _is_inspector(name),
        "principal": _is_principal(name),
        "platform_admin": _is_admin(name),
        "sup_admin": _is_sup_admin(name),
        "dept_admin_of": sorted(_my_admin_depts(name)),
        "dept_head_of": sorted(_my_head_depts(name)),
        "dept_leader_of": sorted(_my_leader_depts(name)),
        "supervisor_head_of": sorted(_my_supervisor_depts(name)),
        "supervisor_dept_ids": sorted(_my_supervisor_depts(name)),
        "member_dept_ids": sorted(_user_member_depts(name)),
    }


def sup_depts(request: Request):
    """承办部门及三角色快照（已登录用户可读，供立项多选与人员回显）。"""
    _, err = _require_user(request)
    if err:
        return err
    org = _org_map()
    return {
        "departments": [
            {
                "id": d["id"],
                "name": d["name"],
                "enabled": d["enabled"],
                "roles": d["roles"],
                "members": d.get("members") or [],
            }
            for d in org["departments"]
        ],
        "principal": org["principal"],
        "inspectors": org["inspectors"],
    }


def _serialize_task_row(r, cat_map: dict, lines: list, held_by: str | None = None) -> dict:
    cat = cat_map.get(r["category_id"]) or {}
    resp_lines = [l for l in lines if l["kind"] == "resp"]
    coop_lines = [l for l in lines if l["kind"] == "coop"]
    resp_ids = [l["dept_id"] for l in resp_lines]
    coop_ids = [l["dept_id"] for l in coop_lines]
    execs = [l["executor"] for l in lines if l.get("executor")]
    leaders = []
    heads = []
    sup_heads = []
    for l in lines:
        for u in _jload_list(l.get("lead_leaders")):
            if u not in leaders:
                leaders.append(u)
        if l.get("lead_leader") and l["lead_leader"] not in leaders:
            leaders.append(l["lead_leader"])
        if l.get("dept_head") and l["dept_head"] not in heads:
            heads.append(l["dept_head"])
        if l.get("supervisor_head") and l["supervisor_head"] not in sup_heads:
            sup_heads.append(l["supervisor_head"])

    issue_leaders = _jload_list(r.get("issue_leaders"))
    if not issue_leaders and r.get("issue_leader"):
        issue_leaders = [r["issue_leader"]]

    return {
        "id": r["id"],
        "code": r["code"],
        "seq": r["seq"],
        "seq_no": r.get("seq_no") or r["seq"],
        "category_id": r["category_id"],
        "category_name": cat.get("name") or "",
        "category_code": cat.get("code") or "",
        "assign_date": r["assign_date"] or "",
        "title": r["title"],
        "l1_name": r.get("l1_name") or "",
        "l2_name": r.get("l2_name") or "",
        "l3_name": r.get("l3_name") or "",
        "l1_cat": r.get("l1_name") or "",
        "l2_cat": r.get("l2_name") or "",
        "l3_cat": r.get("l3_name") or "",
        "classify": [r.get("l1_name") or "", r.get("l2_name") or "", r.get("l3_name") or ""],
        "extra": _jload_dict(r.get("extra")),
        "dept_id": r["dept_id"],
        "dept_ids": resp_ids,
        "coop_ids": coop_ids,
        "assist_ids": coop_ids,
        "lead_leader": leaders[0] if leaders else (r["lead_leader"] or ""),
        "lead_leaders": leaders,
        "issue_leader": issue_leaders[0] if issue_leaders else (r["issue_leader"] or ""),
        "issue_leaders": issue_leaders,
        "lead_eq_issue": bool(r.get("lead_eq_issue")),
        "principal": r["principal"] or "",
        "dept_admin": r["dept_admin"] or "",
        "dept_head": r["dept_head"] or "",
        "executor": r["executor"] or (execs[0] if execs else ""),
        "accept_criteria": r["accept_criteria"] or "",
        "feedback_freq": r["feedback_freq"] or "",
        "deadline": r["deadline"] or "",
        "progress": r["progress"] or "",
        "progress_pct": r.get("progress_pct"),
        "resp_progress_pct": r.get("progress_pct"),
        "coop_progress_pct": r.get("coop_progress_pct"),
        "overdue_resp_depts": _jload_list(r.get("overdue_resp_depts")),
        "coop_lag_depts": _jload_list(r.get("coop_lag_depts")),
        "lagging_coop_depts": _jload_list(r.get("coop_lag_depts")),
        "status": r["status"] or "推进中",
        "stage": r["stage"],
        "score": r["score"],
        "included": bool(r["included"]),
        "remark": r["remark"] or "",
        "created_by": r["created_by"],
        "created_at": str(r["created_at"] or ""),
        "activated_at": str(r.get("activated_at") or ""),
        "archived_at": str(r.get("archived_at") or ""),
        "line_executors": execs,
        "line_lead_leaders": leaders,
        "line_dept_heads": heads,
        "line_supervisor_heads": sup_heads,
        "held_by": held_by,
        "branches_summary": [
            {
                "dept_id": l["dept_id"],
                "kind": l["kind"],
                "line_status": l["line_status"],
                "executor": l["executor"],
                "deadline": l["deadline"] or "",
                "freq": l["freq"] or "weekly",
                "progress_pct": l["progress_pct"],
                "report_status": l["report_status"] or "推进中",
                "score": l["score"],
            }
            for l in lines
        ],
    }


def _compute_held_by(task, lines: list, active_steps: list, open_reps: list) -> str | None:
    if active_steps:
        return "、".join(dict.fromkeys(s["approver"] for s in active_steps if s.get("approver")))
    if task["stage"] == "pending_accept":
        holders = []
        for l in lines:
            if l["line_status"] == "pending_assign":
                u = l.get("dept_head") or l.get("dept_admin")
                if u and u not in holders:
                    holders.append(u)
            elif l["line_status"] == "pending_plan":
                if l.get("executor") and l["executor"] not in holders:
                    holders.append(l["executor"])
        return "、".join(holders) if holders else None
    if open_reps:
        line_exec = {l["dept_id"]: l["executor"] for l in lines}
        holders = []
        for rp in open_reps:
            u = line_exec.get(rp["dept_id"]) or task.get("executor")
            if u and u not in holders:
                holders.append(u)
        return "、".join(holders) if holders else None
    return None


def sup_tasks(request: Request):
    """查询当前用户可见范围内的督办任务列表。"""
    name, err = _require_user(request)
    if err:
        return err
    inspectors = _inspectors()
    is_prin = _is_principal(name)
    dept_roles_of = _my_dept_roles(name)
    cat_id = request.query_params.get("category_id")
    inc = request.query_params.get("included")

    where, params = [], {}
    if cat_id:
        where.append("category_id = :c")
        params["c"] = int(cat_id)
    if inc in ("0", "1"):
        where.append("included = :inc")
        params["inc"] = inc == "1"
    sql = "SELECT * FROM sup_tasks"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC"

    with engine.connect() as conn:
        rows = conn.execute(text(sql), params).mappings().all()
        cats = conn.execute(text("SELECT id, name, code FROM sup_categories")).mappings().all()
        line_rows = conn.execute(
            text(
                "SELECT * FROM sup_task_depts"
                " ORDER BY CASE WHEN kind = 'resp' THEN 0 ELSE 1 END, id"
            )
        ).mappings().all()
        active_steps = conn.execute(
            text(
                "SELECT task_id, approver FROM sup_steps"
                " WHERE status = 'active' AND kind = 'approve' ORDER BY id"
            )
        ).mappings().all()
        open_reps = conn.execute(
            text("SELECT task_id, dept_id FROM sup_reports WHERE status = 'open'")
        ).mappings().all()

    cat_map = {c["id"]: dict(c) for c in cats}
    lines_by_task: dict[int, list] = {}
    for lr in line_rows:
        lines_by_task.setdefault(lr["task_id"], []).append(lr)
    steps_by_task: dict[int, list] = {}
    for st in active_steps:
        steps_by_task.setdefault(st["task_id"], []).append(st)
    reps_by_task: dict[int, list] = {}
    for rp in open_reps:
        reps_by_task.setdefault(rp["task_id"], []).append(rp)

    out = []
    for r in rows:
        t_lines = lines_by_task.get(r["id"], [])
        involved = {l["dept_id"] for l in t_lines}
        ppl = _task_people(r, t_lines)
        if not _task_visible(r, name, inspectors, dept_roles_of, involved, ppl, is_principal=is_prin):
            continue
        held = _compute_held_by(
            r, t_lines, steps_by_task.get(r["id"], []), reps_by_task.get(r["id"], [])
        )
        out.append(_serialize_task_row(r, cat_map, t_lines, held_by=held))
    return {"tasks": out}


def _linked_tasks_for_code(conn, code: str) -> list[dict]:
    """按唯一固定任务编号双向查询已绑定的相似关联任务及最新填报。"""
    if not code:
        return []
    pairs = conn.execute(
        text(
            "SELECT code_a, code_b, reason, created_by, created_at"
            " FROM sup_task_links WHERE code_a = :c OR code_b = :c ORDER BY id"
        ),
        {"c": code},
    ).mappings().all()
    other_codes = [p["code_b"] if p["code_a"] == code else p["code_a"] for p in pairs]
    if not other_codes:
        return []
    reason_map = {
        (p["code_b"] if p["code_a"] == code else p["code_a"]): p["reason"]
        for p in pairs
    }
    tasks = conn.execute(
        text(
            "SELECT id, code, title, category_id, status, stage, deadline, progress_pct, progress"
            " FROM sup_tasks WHERE code IN :cs"
        ).bindparams(bindparam("cs", expanding=True)),
        {"cs": other_codes},
    ).mappings().all()
    out = []
    for ot in tasks:
        last_rep = conn.execute(
            text(
                "SELECT id, dept_id, report_status, progress_note, progress_pct, delay_note,"
                " period_end, submitted_at FROM sup_reports"
                " WHERE task_id = :t AND submitted_at IS NOT NULL"
                " ORDER BY id DESC LIMIT 1"
            ),
            {"t": ot["id"]},
        ).mappings().first()
        out.append(
            {
                "task_id": ot["id"],
                "code": ot["code"],
                "title": ot["title"],
                "status": ot["status"],
                "stage": ot["stage"],
                "deadline": ot["deadline"] or "",
                "reason": reason_map.get(ot["code"], ""),
                "latest": (
                    {
                        "report_status": last_rep["report_status"],
                        "progress_note": last_rep["progress_note"] or "",
                        "progress_pct": last_rep["progress_pct"],
                        "delay_note": last_rep["delay_note"] or "",
                        "period_end": last_rep["period_end"] or "",
                        "submitted_at": str(last_rep["submitted_at"] or ""),
                    }
                    if last_rep
                    else (
                        {
                            "report_status": ot["status"] or "推进中",
                            "progress_note": ot["progress"] or "",
                            "progress_pct": ot["progress_pct"],
                            "delay_note": "",
                            "period_end": "",
                            "submitted_at": "",
                        }
                        if ot["progress"]
                        else None
                    )
                ),
            }
        )
        out[-1]["latest_report"] = out[-1]["latest"]
    return out


def sup_task_detail(task_id: int, request: Request):
    """查询任务全生命周期详情（主配上下分区支线、审批链、历次填报与附件、变更、批示、考核、相似关联）。"""
    name, err = _require_user(request)
    if err:
        return err
    org = _org_map()
    dept_names = {d["id"]: d["name"] for d in org["departments"]}
    dept_roles_me = _my_dept_roles(name)
    member_depts = _user_member_depts(name)
    is_insp = _is_inspector(name)

    with engine.connect() as conn:
        r = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not r:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        lines = _task_lines(conn, task_id)
        if not _task_visible(
            r,
            name,
            _inspectors(),
            dept_roles_me,
            {l["dept_id"] for l in lines},
            _task_people(r, lines),
        ):
            return JSONResponse({"error": "无权查看该任务"}, status_code=404)

        cat = get_category_row(conn, r["category_id"])
        steps = conn.execute(
            text(
                "SELECT * FROM sup_steps WHERE task_id = :i"
                " ORDER BY stage, step_group,"
                " CASE WHEN dept_id IS NULL THEN 1 ELSE 0 END, dept_id,"
                " CASE WHEN report_id IS NULL THEN 0 ELSE 1 END, report_id,"
                " round, step_no"
            ),
            {"i": task_id},
        ).mappings().all()
        reps = conn.execute(
            text("SELECT * FROM sup_reports WHERE task_id = :i ORDER BY id"),
            {"i": task_id},
        ).mappings().all()
        att_map = _attachments_by_entity(conn, task_id)
        changes = conn.execute(
            text("SELECT * FROM sup_changes WHERE task_id = :i ORDER BY id DESC"),
            {"i": task_id},
        ).mappings().all()
        directives = conn.execute(
            text("SELECT * FROM sup_directives WHERE task_id = :i ORDER BY id DESC"),
            {"i": task_id},
        ).mappings().all()
        dir_targets = conn.execute(
            text(
                "SELECT directive_id, username, target_role, acked_at"
                " FROM sup_directive_targets WHERE task_id = :i"
            ),
            {"i": task_id},
        ).mappings().all()
        checks = conn.execute(
            text("SELECT * FROM sup_report_checks WHERE task_id = :i ORDER BY id DESC"),
            {"i": task_id},
        ).mappings().all()
        assessments = conn.execute(
            text("SELECT * FROM sup_assessments WHERE task_id = :i ORDER BY id DESC"),
            {"i": task_id},
        ).mappings().all()
        links = _linked_tasks_for_code(conn, r["code"])

    targets_by_dir: dict[int, list[dict]] = {}
    for dt in dir_targets:
        targets_by_dir.setdefault(dt["directive_id"], []).append(
            {
                "username": dt["username"],
                "target_role": dt["target_role"],
                "acked_at": str(dt["acked_at"] or ""),
            }
        )

    check_by_rep = {
        ck["report_id"]: {
            "passed": not bool(ck["has_issue"]),
            "has_issue": bool(ck["has_issue"]),
            "category": ck.get("category") or "",
            "note": (
                f"[{ck['category']}] {ck['opinion']}"
                if ck.get("category")
                else (ck.get("opinion") or "")
            ),
        }
        for ck in checks
    }

    def _serialize_rep(rp, line_obj):
        active_s = next(
            (
                s
                for s in steps
                if s["stage"] == "report"
                and s["report_id"] == rp["id"]
                and s["status"] == "active"
            ),
            None,
        )
        held = (
            (line_obj["executor"] if line_obj else r["executor"])
            if rp["status"] == "open"
            else (active_s["approver"] if active_s else None)
        )
        bounced_cm = ""
        if rp["status"] == "open":
            last_rej = next(
                (
                    s
                    for s in reversed(steps)
                    if s["stage"] == "report"
                    and s["report_id"] == rp["id"]
                    and s["status"] == "rejected"
                    and s.get("comment")
                ),
                None,
            )
            if last_rej:
                bounced_cm = str(last_rej["comment"] or "")
        return {
            "id": rp["id"],
            "task_id": rp["task_id"],
            "dept_id": rp["dept_id"],
            "dept_name": dept_names.get(rp["dept_id"], ""),
            "period_kind": rp["period_kind"],
            "period_start": rp["period_start"],
            "period_end": rp["period_end"],
            "status": rp["status"],
            "state": rp["status"],
            "late": bool(rp["late"]),
            "held_by": held,
            "report_status": rp["report_status"] or "",
            "progress_note": rp["progress_note"] or "",
            "progress_pct": rp["progress_pct"],
            "delay_note": rp["delay_note"] or "",
            "bounced_comment": bounced_cm,
            "submitted_by": rp["submitted_by"] or "",
            "submitted_at": str(rp["submitted_at"] or ""),
            "attachments": att_map.get(("report", rp["id"]), []),
            "check": check_by_rep.get(rp["id"]),
        }

    reps_by_dept: dict[int, list] = {}
    for rp in reps:
        reps_by_dept.setdefault(rp["dept_id"], []).append(rp)

    dept_lines = []
    for l in lines:
        l_reps = reps_by_dept.get(l["dept_id"], [])
        cur_rep = _serialize_rep(l_reps[-1], l) if l_reps else None
        submitted_reps = [rp for rp in l_reps if rp["submitted_at"] is not None]
        prior_rep = _serialize_rep(submitted_reps[-1], l) if submitted_reps else None
        has_unapproved_rep = any(rp["status"] in ("open", "flow") for rp in l_reps)
        score_locked = bool(
            l["line_status"] == "line_completed"
            and l.get("score") in ("优秀", "良好", "合格")
            and not has_unapproved_rep
        )
        lls = _clean_user_list(_jload_list(l.get("lead_leaders")))
        if not lls and l.get("lead_leader"):
            lls = [l["lead_leader"]]
        can_assign = bool(
            r["stage"] == "pending_accept"
            and l["line_status"] == "pending_assign"
            and (
                name in (l.get("dept_head"), l.get("dept_admin"))
                or l["dept_id"] in dept_roles_me
                or is_insp
            )
        )
        can_plan = bool(
            r["stage"] == "pending_accept"
            and l["line_status"] == "pending_plan"
            and (l.get("executor") == name or is_insp)
        )
        dept_lines.append(
            {
                "id": l["id"],
                "dept_id": l["dept_id"],
                "dept_name": dept_names.get(l["dept_id"], f"#{l['dept_id']}"),
                "kind": l["kind"],
                "line_status": l["line_status"],
                "status": l["line_status"],
                "dept_admin": l["dept_admin"] or "",
                "supervisor_head": l.get("supervisor_head") or "",
                "dept_head": l["dept_head"] or "",
                "lead_leaders": lls,
                "lead_leader": lls[0] if lls else "",
                "executor": l["executor"] or "",
                "standard": l.get("standard") or l.get("accept_criteria") or "",
                "accept_criteria": l.get("standard") or l.get("accept_criteria") or "",
                "deadline": l["deadline"] or "",
                "freq": l.get("freq") or "weekly",
                "feedback_freq": l.get("freq") or "weekly",
                "progress_pct": l.get("progress_pct"),
                "progress_note": l.get("progress_note") or "",
                "report_status": l.get("report_status") or "推进中",
                "score": l.get("score") or "",
                "score_locked": score_locked,
                "can_assign": can_assign,
                "can_plan": can_plan,
                "can_report": bool(
                    r["stage"] == "active"
                    and l["line_status"] == "active"
                    and (l.get("executor") == name or l["dept_id"] in member_depts)
                ),
                "current_report": cur_rep,
                "prior": prior_rep,
                "open_reports": [
                    _serialize_rep(rp, l) for rp in l_reps if rp["status"] in ("open", "flow")
                ],
                "history_reports": [_serialize_rep(rp, l) for rp in reversed(submitted_reps)],
            }
        )

    line_by_dept = {l["dept_id"]: l for l in lines}
    open_reports = [
        _serialize_rep(rp, line_by_dept.get(rp["dept_id"]))
        for rp in reps
        if rp["status"] in ("open", "flow")
    ]
    current_report = (
        _serialize_rep(reps[-1], line_by_dept.get(reps[-1]["dept_id"])) if reps else None
    )
    active_approve_steps = [
        s for s in steps if s["status"] == "active" and s["kind"] == "approve"
    ]
    held_by = _compute_held_by(
        r, lines, active_approve_steps, [rp for rp in reps if rp["status"] == "open"]
    )
    base_task = _serialize_task_row(
        r, {cat["id"]: cat} if cat else {}, lines, held_by=held_by
    )

    steps_out = [
        {
            **dict(s),
            "dept_name": dept_names.get(s["dept_id"], "") if s.get("dept_id") else "",
            "acted_at": str(s["acted_at"] or ""),
            "created_at": str(s["created_at"] or ""),
        }
        for s in steps
    ]
    all_reports_out = [
        _serialize_rep(rp, line_by_dept.get(rp["dept_id"]))
        for rp in reversed(reps)
    ]

    return {
        **base_task,
        "category": cat,
        "category_config": cat["config"] if cat else {},
        "steps": steps_out,
        "accept_steps": [s for s in steps_out if s["stage"] == "accept"],
        "report_steps": [s for s in steps_out if s["stage"] == "report"],
        "completion_steps": [s for s in steps_out if s["stage"] == "completion"],
        "lines": dept_lines,
        "dept_lines": dept_lines,
        "resp_lines": [dl for dl in dept_lines if dl["kind"] == "resp"],
        "coop_lines": [dl for dl in dept_lines if dl["kind"] == "coop"],
        "reports": all_reports_out,
        "current_report": current_report,
        "open_reports": open_reports,
        "changes": [
            {
                **dict(c),
                "state": c["status"],
                "proposer": c["submitted_by"],
                "dept_name": dept_names.get(c["dept_id"], ""),
                "attachments": att_map.get(("change", c["id"]), []),
                "steps": [s for s in steps_out if s["stage"] == "change" and s["report_id"] == c["id"]],
            }
            for c in changes
        ],
        "directives": [
            {
                **dict(d),
                "note": d["text"],
                "targets": targets_by_dir.get(d["id"], []),
                "my_unacked": any(
                    t["username"] == name and not t["acked_at"]
                    for t in targets_by_dir.get(d["id"], [])
                ),
            }
            for d in directives
        ],
        "assessments": [
            {
                "id": a["id"],
                "note": a["note"],
                "file_name": a["file_name"],
                "filename": a["file_name"],
                "status": a["status"],
                "state": a["status"],
                "created_by": a["created_by"],
                "proposer": a["created_by"],
                "created_at": str(a["created_at"] or ""),
                "decided_at": str(a["decided_at"] or ""),
                "attachments": att_map.get(("assessment", a["id"]), []),
                "steps": [s for s in steps_out if s["stage"] == "assess" and s["report_id"] == a["id"]],
            }
            for a in assessments
        ],
        "links": links,
        "linked_tasks": links,
        **({"checks": [dict(c) for c in checks]} if is_insp else {}),
    }


# ==================== 1.1 任务初始化与发布 ====================


def _normalize_branch_specs(
    raw_specs, raw_ids, depts_by_id: dict, default_freq: str
) -> tuple[list[dict], str | None]:
    specs: list[dict] = []
    seen: set[int] = set()
    if isinstance(raw_specs, list) and raw_specs:
        for item in raw_specs:
            if isinstance(item, int):
                did = item
                obj = {}
            elif isinstance(item, dict):
                try:
                    did = int(item.get("dept_id"))
                except (TypeError, ValueError):
                    return [], "部门 ID 格式非法"
                obj = item
            else:
                return [], "部门列表格式非法"
            if did not in depts_by_id:
                return [], f"部门不存在: #{did}"
            if did in seen:
                continue
            seen.add(did)
            roles = depts_by_id[did].get("roles") or {}
            lls = _clean_user_list(obj.get("lead_leaders"))
            if not lls and obj.get("lead_leader"):
                lls = _clean_user_list(obj.get("lead_leader"))
            if not lls and roles.get("leader"):
                lls = [roles["leader"]]
            fq = str(obj.get("freq") or default_freq).strip()
            if fq not in VALID_FREQS:
                fq = default_freq
            raw_sh = obj.get("supervisor_head") if "supervisor_head" in obj else None
            specs.append(
                {
                    "dept_id": did,
                    "dept_admin": str(obj.get("dept_admin") or roles.get("admin") or "").strip() or None,
                    "supervisor_head": None if raw_sh is None else str(raw_sh).strip(),
                    "dept_head": str(obj.get("dept_head") or roles.get("head") or "").strip() or None,
                    "lead_leaders": lls,
                    "executor": str(obj.get("executor") or "").strip() or None,
                    "standard": str(obj.get("standard") or "").strip(),
                    "deadline": str(obj.get("deadline") or "").strip(),
                    "freq": fq,
                }
            )
    elif raw_ids:
        for raw_d in raw_ids:
            try:
                did = int(raw_d)
            except (TypeError, ValueError):
                return [], "部门 ID 格式非法"
            if did not in depts_by_id:
                return [], f"部门不存在: #{did}"
            if did in seen:
                continue
            seen.add(did)
            roles = depts_by_id[did].get("roles") or {}
            specs.append(
                {
                    "dept_id": did,
                    "dept_admin": roles.get("admin") or None,
                    "supervisor_head": None,
                    "dept_head": roles.get("head") or None,
                    "lead_leaders": [roles["leader"]] if roles.get("leader") else [],
                    "executor": None,
                    "standard": "",
                    "deadline": "",
                    "freq": default_freq,
                }
            )
    return specs, None


def create_or_update_task_record(
    conn,
    *,
    actor: str,
    cat: dict,
    depts_by_id: dict,
    principal_user: str | None,
    payload: dict,
    existing_code: str | None = None,
) -> tuple[dict | None, str | None]:
    """统一立项/幂等回导落库核心：
    - 若 existing_code 命中既有任务：原地幂等更新非编号属性与主配支线，保留一切历史记录与关联；
    - 否则生成全新不可变 12 位任务编号 code + 递增流水号 seq_no，进入 1.2 pending_accept。
    """
    title = str(payload.get("title") or "").strip()
    if not title:
        return None, "任务内容不能为空"

    cat_cfg = cat["config"]
    cat_fields = cat_cfg["fields"]
    default_freq = cat_cfg.get("default_freq", "weekly")

    assign_date = str(payload.get("assign_date") or "").strip()
    deadline = str(payload.get("deadline") or "").strip()
    for d_key, d_val in (("交办时间", assign_date), ("完成时限", deadline)):
        if d_val and not _safe_date(d_val):
            return None, f"{d_key}日期格式须为 YYYY-MM-DD"

    l1_name = str(payload.get("l1_name") or payload.get("l1_cat") or "").strip()
    l2_name = str(payload.get("l2_name") or payload.get("l2_cat") or "").strip()
    l3_name = str(payload.get("l3_name") or payload.get("l3_cat") or "").strip()
    raw_cls = payload.get("classify")
    if isinstance(raw_cls, list) and not (l1_name or l2_name or l3_name):
        l1_name = str(raw_cls[0] or "").strip() if len(raw_cls) > 0 else ""
        l2_name = str(raw_cls[1] or "").strip() if len(raw_cls) > 1 else ""
        l3_name = str(raw_cls[2] or "").strip() if len(raw_cls) > 2 else ""

    if payload.get("all_depts"):
        raw_resp_ids = [d["id"] for d in depts_by_id.values() if d.get("enabled", True)]
    else:
        raw_resp_ids = payload.get("resp_dept_ids") or payload.get("dept_ids") or (
            [payload["dept_id"]] if payload.get("dept_id") else []
        )
    resp_specs, err = _normalize_branch_specs(
        payload.get("resp_depts") or payload.get("resp_branches"), raw_resp_ids, depts_by_id, default_freq
    )
    if err:
        return None, err
    if not resp_specs:
        return None, "请至少选择一个责任部门（主办）"

    # 单责任部门时兼容顶层角色覆盖参数
    if len(resp_specs) == 1 and not (payload.get("resp_depts") or payload.get("resp_branches")):
        s0 = resp_specs[0]
        if payload.get("dept_admin"):
            s0["dept_admin"] = str(payload["dept_admin"]).strip()
        if payload.get("dept_head"):
            s0["dept_head"] = str(payload["dept_head"]).strip()
        if payload.get("supervisor_head"):
            s0["supervisor_head"] = str(payload["supervisor_head"]).strip()
        if payload.get("executor"):
            s0["executor"] = str(payload["executor"]).strip()
        if payload.get("lead_leaders") or payload.get("lead_leader"):
            s0["lead_leaders"] = _clean_user_list(
                payload.get("lead_leaders") or payload.get("lead_leader")
            )

    raw_coop_ids = payload.get("coop_dept_ids") or payload.get("assist_dept_ids") or []
    coop_specs, err = _normalize_branch_specs(
        payload.get("coop_depts") or payload.get("coop_branches"), raw_coop_ids, depts_by_id, default_freq
    )
    if err:
        return None, err
    resp_set = {s["dept_id"] for s in resp_specs}
    coop_specs = [s for s in coop_specs if s["dept_id"] not in resp_set]

    issue_leaders = (
        _clean_user_list(payload.get("issue_leaders") or payload.get("issue_leader"))
        if cat_fields.get("issue_leader", True)
        else []
    )
    included = bool(payload.get("included", True))
    remark = str(payload.get("remark") or "").strip()

    cf_defs = {f["key"]: f for f in (cat_cfg.get("custom_fields") or [])}
    extra_in = payload.get("extra") or {}
    extra = {
        k: v
        for k, v in (extra_in.items() if isinstance(extra_in, dict) else [])
        if k in cf_defs and v not in (None, "")
    }
    for k, fd in cf_defs.items():
        if fd.get("required") and k not in extra:
            return None, f"必填扩展字段缺失: {fd.get('label') or k}"

    lead_eq_issue = _compute_lead_eq_issue(cat_fields, issue_leaders, resp_specs + coop_specs)
    primary_resp = resp_specs[0]

    existing = None
    if existing_code:
        existing = conn.execute(
            text("SELECT * FROM sup_tasks WHERE code = :c"),
            {"c": existing_code.strip()},
        ).mappings().first()

    if existing:
        task_id = existing["id"]
        code = existing["code"]
        seq_no = existing["seq_no"] or existing["seq"]
        conn.execute(
            text(
                "UPDATE sup_tasks SET"
                " category_id = :cid, assign_date = :ad, title = :ti,"
                " l1_name = :l1, l2_name = :l2, l3_name = :l3,"
                " classify = :cls, extra = :ex,"
                " dept_id = :did, dept_admin = :da, dept_head = :dh,"
                " lead_leader = :ll, issue_leader = :il, issue_leaders = :ils,"
                " lead_eq_issue = :lei, deadline = COALESCE(NULLIF(:dl, ''), deadline),"
                " included = :inc, remark = :rm WHERE id = :id"
            ),
            {
                "cid": cat["id"],
                "ad": assign_date or existing["assign_date"] or "",
                "ti": title,
                "l1": l1_name,
                "l2": l2_name,
                "l3": l3_name,
                "cls": json.dumps([l1_name, l2_name, l3_name], ensure_ascii=False),
                "ex": json.dumps(extra, ensure_ascii=False),
                "did": primary_resp["dept_id"],
                "da": primary_resp["dept_admin"],
                "dh": primary_resp["dept_head"],
                "ll": primary_resp["lead_leaders"][0] if primary_resp["lead_leaders"] else None,
                "il": issue_leaders[0] if issue_leaders else None,
                "ils": json.dumps(issue_leaders, ensure_ascii=False),
                "lei": lead_eq_issue,
                "dl": deadline,
                "inc": included,
                "rm": remark,
                "id": task_id,
            },
        )
        _sync_task_branches_on_edit(conn, existing, resp_specs, coop_specs, deadline)
        refreshed_existing = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        updated_lines_ex = [dict(l) for l in _task_lines(conn, task_id)]
        _rebuild_unapproved_chain_steps(conn, refreshed_existing, cat_fields, updated_lines_ex, issue_leaders)
        recompute_task_aggregates(conn, task_id)
        _advance_accept_convergence(conn, task_id)
        return {"id": task_id, "code": code, "seq_no": seq_no, "updated": True}, None

    seq_no = (
        conn.execute(text("SELECT COALESCE(MAX(seq_no), 0) + 1 FROM sup_tasks")).scalar()
        or 1
    )
    code = generate_task_code(conn)
    task_id = conn.execute(
        text(
            "INSERT INTO sup_tasks ("
            " category_id, seq, seq_no, code, assign_date, title,"
            " l1_name, l2_name, l3_name, classify, extra,"
            " dept_id, dept_admin, dept_head, lead_leader,"
            " issue_leader, issue_leaders, lead_eq_issue, principal, executor,"
            " accept_criteria, feedback_freq, deadline, progress, status,"
            " stage, included, remark, created_by, created_at"
            ") VALUES ("
            " :cid, :seq, :seq_no, :code, :ad, :ti,"
            " :l1, :l2, :l3, :cls, :ex,"
            " :did, :da, :dh, :ll,"
            " :il, :ils, :lei, :prin, :exec,"
            " '', :fq, :dl, '', '推进中',"
            " 'pending_accept', :inc, :rm, :cb, :now"
            ") RETURNING id"
        ),
        {
            "cid": cat["id"],
            "seq": int(seq_no),
            "seq_no": int(seq_no),
            "code": code,
            "ad": assign_date,
            "ti": title,
            "l1": l1_name,
            "l2": l2_name,
            "l3": l3_name,
            "cls": json.dumps([l1_name, l2_name, l3_name], ensure_ascii=False),
            "ex": json.dumps(extra, ensure_ascii=False),
            "did": primary_resp["dept_id"],
            "da": primary_resp["dept_admin"],
            "dh": primary_resp["dept_head"],
            "ll": primary_resp["lead_leaders"][0] if primary_resp["lead_leaders"] else None,
            "il": issue_leaders[0] if issue_leaders else None,
            "ils": json.dumps(issue_leaders, ensure_ascii=False),
            "lei": lead_eq_issue,
            "prin": principal_user,
            "exec": primary_resp["executor"],
            "fq": default_freq,
            "dl": deadline,
            "inc": included,
            "rm": remark,
            "cb": actor,
            "now": _now_iso(),
        },
    ).scalar()

    for kind, spec_list in (("resp", resp_specs), ("coop", coop_specs)):
        for sp in spec_list:
            init_line_status = "pending_plan" if sp.get("executor") else "pending_assign"
            br_dl = sp.get("deadline") or deadline or ""
            conn.execute(
                text(
                    "INSERT INTO sup_task_depts ("
                    " task_id, dept_id, kind, dept_admin, supervisor_head, dept_head,"
                    " lead_leader, lead_leaders, executor, standard, accept_criteria,"
                    " deadline, freq, feedback_freq, status, line_status"
                    ") VALUES ("
                    " :t, :d, :k, :da, :sh, :dh,"
                    " :ll, :lls, :ex, :std, :std,"
                    " :dl, :fq, :fq, 'active', :ls"
                    ")"
                ),
                {
                    "t": task_id,
                    "d": sp["dept_id"],
                    "k": kind,
                    "da": sp["dept_admin"],
                    "sh": sp["supervisor_head"] or None,
                    "dh": sp["dept_head"],
                    "ll": sp["lead_leaders"][0] if sp["lead_leaders"] else None,
                    "lls": json.dumps(sp["lead_leaders"], ensure_ascii=False),
                    "ex": sp["executor"],
                    "std": sp["standard"],
                    "dl": br_dl,
                    "fq": sp["freq"],
                    "ls": init_line_status,
                },
            )
    recompute_task_aggregates(conn, task_id)
    return {"id": task_id, "code": code, "seq_no": int(seq_no), "updated": False}, None


async def sup_create_task(request: Request):
    """1.1 督办专责手工立项发布（进入 1.2 pending_accept 同构落实环节）。"""
    actor, err = _require_inspector(request)
    if err:
        return err
    body = await request.json()
    try:
        cat_id = int(body.get("category_id"))
    except (TypeError, ValueError):
        return JSONResponse({"error": "请选择有效的任务类别"}, status_code=400)

    org = _org_map()
    depts_by_id = {d["id"]: d for d in org["departments"]}
    with engine.begin() as conn:
        cat = get_category_row(conn, cat_id)
        if not cat or not cat["enabled"]:
            return JSONResponse({"error": "任务类别不存在或已停用"}, status_code=400)
        res, err_msg = create_or_update_task_record(
            conn,
            actor=actor,
            cat=cat,
            depts_by_id=depts_by_id,
            principal_user=org.get("principal"),
            payload=body,
        )
        if err_msg:
            return JSONResponse({"error": err_msg}, status_code=400)
    return {"ok": True, "id": res["id"], "code": res["code"], "seq": res["seq_no"], "seq_no": res["seq_no"]}


# ==================== 1.2 主配同构落实与逐级后置合并审批 ====================


async def sup_branch_assign(task_id: int, dept_id: int, request: Request):
    """1.2 第 1 步 · 各主办/配合支线部门负责人或部门管理员指派具体执行人与可选任务监管主任。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    executor = str(body.get("executor") or "").strip()
    supervisor_head = str(body.get("supervisor_head") or "").strip() or None
    if not executor:
        return JSONResponse({"error": "请指派具体执行人（任务处理人）"}, status_code=400)

    dept_roles_me = _my_dept_roles(actor)
    is_insp = _is_inspector(actor)
    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        line = conn.execute(
            text("SELECT * FROM sup_task_depts WHERE task_id = :t AND dept_id = :d"),
            {"t": task_id, "d": dept_id},
        ).mappings().first()
        if not line:
            return JSONResponse({"error": "部门办理支线不存在"}, status_code=404)
        allowed = (
            is_insp
            or actor in (line.get("dept_head"), line.get("dept_admin"))
            or dept_id in dept_roles_me
        )
        if not allowed:
            return JSONResponse({"error": "仅本部门负责人、部门管理员或督办专责可指派人选"}, status_code=403)
        dept_head = str(body.get("dept_head") or line.get("dept_head") or "").strip() or None
        cat = get_category_row(conn, task["category_id"])
        cat_fields = (cat or {}).get("config", {}).get("fields", {})
        if cat_fields.get("dept_head", True) and not dept_head:
            return JSONResponse({"error": "请确认本支线部门负责人"}, status_code=400)

        next_status = "pending_plan" if line["line_status"] in ("pending_assign", "pending_plan") else line["line_status"]
        conn.execute(
            text(
                "UPDATE sup_task_depts SET executor = :ex, supervisor_head = :sh,"
                " dept_head = :dh, line_status = :ls WHERE id = :id"
            ),
            {
                "ex": executor,
                "sh": supervisor_head,
                "dh": dept_head,
                "ls": next_status,
                "id": line["id"],
            },
        )
        if task["dept_id"] == dept_id:
            conn.execute(
                text("UPDATE sup_tasks SET executor = :ex, dept_head = COALESCE(:dh, dept_head) WHERE id = :t"),
                {"ex": executor, "dh": dept_head, "t": task_id},
            )
        all_lines = [dict(l) for l in _task_lines(conn, task_id)]
        lei = _compute_lead_eq_issue(
            cat_fields, _task_issue_leaders(cat_fields, task), all_lines
        )
        conn.execute(
            text("UPDATE sup_tasks SET lead_eq_issue = :lei WHERE id = :t"),
            {"lei": lei, "t": task_id},
        )
    return {"ok": True, "line_status": next_status}


async def sup_branch_plan(task_id: int, dept_id: int, request: Request):
    """1.2 第 2 步 · 具体执行人填报落实方案（完成标准 / 完成时限 / 反馈频率）+ 绑定相似任务，提交触发第 3 步顺延审批。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    standard = str(body.get("standard") if "standard" in body else body.get("accept_criteria") or "").strip()
    deadline = str(body.get("deadline") or "").strip()
    freq = str(body.get("freq") or body.get("feedback_freq") or "").strip()
    similar_codes = body.get("similar_codes") or []

    if not deadline or not _safe_date(deadline):
        return JSONResponse({"error": "请填写合法的完成时限（YYYY-MM-DD）"}, status_code=400)
    if freq not in VALID_FREQS:
        return JSONResponse({"error": "反馈频率须为 按周(weekly) / 按月(monthly) / 按季(quarterly)"}, status_code=400)

    is_insp = _is_inspector(actor)
    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        if task["stage"] != "pending_accept":
            return JSONResponse({"error": "当前任务不在落实立项环节"}, status_code=409)
        line = conn.execute(
            text("SELECT * FROM sup_task_depts WHERE task_id = :t AND dept_id = :d"),
            {"t": task_id, "d": dept_id},
        ).mappings().first()
        if not line:
            return JSONResponse({"error": "部门办理支线不存在"}, status_code=404)
        if line["line_status"] == "pending_assign" or not line.get("executor"):
            return JSONResponse({"error": "请先由部门负责人指派具体执行人后再提交落实方案"}, status_code=409)
        if line["executor"] != actor and not is_insp:
            return JSONResponse({"error": "仅本支线具体执行人可提交落实方案"}, status_code=403)
        if line["line_status"] != "pending_plan":
            return JSONResponse({"error": "本支线方案已提交审批，请勿重复提交"}, status_code=409)

        cat = get_category_row(conn, task["category_id"])
        cat_fields = (cat or {}).get("config", {}).get("fields", {})
        if cat_fields.get("standard", True) and not standard:
            return JSONResponse({"error": "该任务类别要求填写量化「完成标准」"}, status_code=400)
        if not cat_fields.get("standard", True):
            standard = ""

        # 绑定勾选的相似任务（以固定 code 双向存储）
        if isinstance(similar_codes, list):
            for oc in similar_codes:
                oc_str = str(oc or "").strip()
                if not oc_str or oc_str == task["code"]:
                    continue
                exists_other = conn.execute(
                    text("SELECT code FROM sup_tasks WHERE code = :c"),
                    {"c": oc_str},
                ).scalar()
                if exists_other:
                    ca, cb = sorted((task["code"], oc_str))
                    conn.execute(
                        text(
                            "INSERT INTO sup_task_links (code_a, code_b, reason, created_by)"
                            " VALUES (:a, :b, '落实环节关联', :u)"
                            " ON CONFLICT (code_a, code_b) DO NOTHING"
                        ),
                        {"a": ca, "b": cb, "u": actor},
                    )

        # 生成本支线第 3 步审批链（同人后置合并：若审批人亦在 issue_leaders 中，留至终审签一次）
        issue_leaders = _task_issue_leaders(cat_fields, task)
        raw_pairs = _branch_role_pairs(cat_fields, line)
        if cat_fields.get("dept_head", True) and not line.get("dept_head"):
            return JSONResponse({"error": "本支线尚未配置部门负责人，无法提交审批"}, status_code=400)

        step_defs = build_deduped_steps(
            raw_pairs,
            later_users=set(issue_leaders),
            later_label="任务下达领导终审",
        )
        next_round = (
            conn.execute(
                text(
                    "SELECT COALESCE(MAX(round), 0) + 1 FROM sup_steps"
                    " WHERE task_id = :t AND stage = 'accept' AND dept_id = :d"
                ),
                {"t": task_id, "d": dept_id},
            ).scalar()
            or 1
        )
        actionable = insert_step_rows(
            conn,
            task_id=task_id,
            stage="accept",
            round_no=int(next_round),
            step_defs=step_defs,
            dept_id=dept_id,
            step_group="branch",
        )
        new_line_status = "pending_accept" if actionable > 0 else "branch_approved"

        conn.execute(
            text(
                "UPDATE sup_task_depts SET"
                " standard = :std, accept_criteria = :std, deadline = :dl,"
                " freq = :fq, feedback_freq = :fq, line_status = :ls,"
                " plan_submitted_at = :now WHERE id = :id"
            ),
            {
                "std": standard,
                "dl": deadline,
                "fq": freq,
                "ls": new_line_status,
                "now": _now_iso(),
                "id": line["id"],
            },
        )
        if task["dept_id"] == dept_id:
            conn.execute(
                text(
                    "UPDATE sup_tasks SET accept_criteria = :std, feedback_freq = :fq"
                    " WHERE id = :t"
                ),
                {"std": standard, "fq": freq, "t": task_id},
            )
        recompute_task_aggregates(conn, task_id)
        _advance_accept_convergence(conn, task_id)
        final_stage = conn.execute(
            text("SELECT stage FROM sup_tasks WHERE id = :t"), {"t": task_id}
        ).scalar()
    return {"ok": True, "line_status": new_line_status, "task_stage": final_stage}


# ==================== 相似任务候选检索与绑定（以固定 code 双向关联） ====================


def sup_link_candidates(task_id: int, request: Request):
    """「更多」相似任务检索列表：返回当前用户所属部门或可见范围内的全部在办/历史任务（按关键词过滤）。"""
    name, err = _require_user(request)
    if err:
        return err
    kw = (request.query_params.get("q") or "").strip().lower()
    dept_id_q = request.query_params.get("dept_id")
    member_depts = _user_member_depts(name) | _my_dept_roles(name)
    is_insp = _is_inspector(name)

    with engine.connect() as conn:
        cur = conn.execute(
            text("SELECT id, code FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not cur:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        rows = conn.execute(
            text(
                "SELECT t.id, t.code, t.title, t.l1_name, t.l2_name, t.l3_name,"
                " t.deadline, t.status, t.stage, t.progress, c.name AS category_name"
                " FROM sup_tasks t"
                " JOIN sup_categories c ON c.id = t.category_id"
                " WHERE t.id != :tid ORDER BY t.id DESC LIMIT 200"
            ),
            {"tid": task_id},
        ).mappings().all()
        line_depts: dict[int, set[int]] = {}
        line_details: dict[int, list[dict]] = {}
        for lr in conn.execute(
            text("SELECT task_id, dept_id, kind, progress_note FROM sup_task_depts ORDER BY id")
        ).mappings().all():
            line_depts.setdefault(lr["task_id"], set()).add(lr["dept_id"])
            line_details.setdefault(lr["task_id"], []).append(dict(lr))

    target_depts = {int(dept_id_q)} if dept_id_q and dept_id_q.isdigit() else member_depts
    out = []
    for r in rows:
        dset = line_depts.get(r["id"], set())
        if not is_insp and target_depts and not (dset & target_depts):
            continue
        if kw:
            hay = f"{r['code']} {r['title']} {r['l1_name']} {r['l2_name']} {r['l3_name']} {r['category_name']}".lower()
            if kw not in hay:
                continue
        all_brs = line_details.get(r["id"], [])
        matched_brs = [b for b in all_brs if b["dept_id"] in target_depts] if target_depts else all_brs
        if not matched_brs:
            matched_brs = all_brs
        branch_kind = "resp" if any(b.get("kind") == "resp" for b in matched_brs) else "coop"
        latest_note = next(
            (str(b.get("progress_note") or "").strip() for b in matched_brs if str(b.get("progress_note") or "").strip()),
            str(r.get("progress") or "").strip(),
        )
        out.append(
            {
                "id": r["id"],
                "code": r["code"],
                "title": r["title"],
                "category_name": r["category_name"],
                "l1_name": r["l1_name"] or "",
                "l2_name": r["l2_name"] or "",
                "deadline": r["deadline"] or "",
                "status": r["status"] or "推进中",
                "stage": r["stage"],
                "branch_kind": branch_kind,
                "latest_note": latest_note,
            }
        )
    return {"items": out}


async def sup_similar_recommend(task_id: int, request: Request):
    """1.2 相似任务 AI 智能初选推荐（Fail-Loud：模型异常直接报错支持点击重试）。"""
    name, err = _require_browser(request)
    if err:
        return err
    member_depts = _user_member_depts(name) | _my_dept_roles(name)
    is_insp = _is_inspector(name)
    with engine.connect() as conn:
        task = conn.execute(
            text("SELECT id, code, title, l1_name, l2_name FROM sup_tasks WHERE id = :i"),
            {"i": task_id},
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        rows = conn.execute(
            text(
                "SELECT t.id, t.code, t.title, t.deadline, c.name AS category_name"
                " FROM sup_tasks t JOIN sup_categories c ON c.id = t.category_id"
                " WHERE t.id != :tid AND t.stage != 'archived'"
                " ORDER BY t.id DESC LIMIT 80"
            ),
            {"tid": task_id},
        ).mappings().all()
        line_depts: dict[int, set[int]] = {}
        for lr in conn.execute(text("SELECT task_id, dept_id FROM sup_task_depts")).all():
            line_depts.setdefault(lr.task_id, set()).add(lr.dept_id)

    cands = [
        dict(r)
        for r in rows
        if is_insp or not member_depts or (line_depts.get(r["id"], set()) & member_depts)
    ]
    if not cands:
        cands = [dict(r) for r in rows[:40]]
    if not cands:
        return {"items": []}

    try:
        hits = llm_similar_tasks(task["title"], cands)
    except LLMServiceError as exc:
        return JSONResponse(
            {"error": exc.message, "retryable": True}, status_code=exc.status_code
        )
    return {"items": hits}


def _can_manage_links(conn, task_id: int, username: str) -> bool:
    if _is_inspector(username) or _is_sup_admin(username) or _is_admin(username):
        return True
    lines = _task_lines(conn, task_id)
    member_depts = _user_member_depts(username) | _my_dept_roles(username)
    return any(
        l["executor"] == username or l["dept_id"] in member_depts for l in lines
    )


async def sup_link_create(task_id: int, request: Request):
    """绑定相似关联任务（具体执行人或督办专责，按唯一固定 code 双向去重绑定）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    other_code = str(body.get("other_code") or "").strip()
    other_id = body.get("other_id")

    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT id, code FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        if not _can_manage_links(conn, task_id, actor):
            return JSONResponse({"error": "仅任务执行人或督办专责可维护相似关联"}, status_code=403)

        if other_code:
            other_row = conn.execute(
                text("SELECT id, code FROM sup_tasks WHERE code = :c"),
                {"c": other_code},
            ).mappings().first()
        elif isinstance(other_id, int) and other_id > 0:
            other_row = conn.execute(
                text("SELECT id, code FROM sup_tasks WHERE id = :i"),
                {"i": other_id},
            ).mappings().first()
        else:
            return JSONResponse({"error": "请提供关联任务编号"}, status_code=400)

        if not other_row:
            return JSONResponse({"error": "未找到目标任务编号"}, status_code=404)
        if other_row["code"] == task["code"]:
            return JSONResponse({"error": "不能关联任务自身"}, status_code=400)

        ca, cb = sorted((task["code"], other_row["code"]))
        conn.execute(
            text(
                "INSERT INTO sup_task_links (code_a, code_b, reason, created_by)"
                " VALUES (:a, :b, :r, :u)"
                " ON CONFLICT (code_a, code_b) DO NOTHING"
            ),
            {
                "a": ca,
                "b": cb,
                "r": str(body.get("reason") or "手工关联").strip(),
                "u": actor,
            },
        )
    return {"ok": True, "linked_code": other_row["code"]}


async def sup_link_delete(task_id: int, other_ref: str, request: Request):
    """解除相似关联任务（支持传入对方 task_id 或固定任务编号 code）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT id, code FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        if not _can_manage_links(conn, task_id, actor):
            return JSONResponse({"error": "仅任务执行人或督办专责可解除关联"}, status_code=403)
        ref = str(other_ref or "").strip()
        if ref.isdigit():
            other_code = conn.execute(
                text("SELECT code FROM sup_tasks WHERE id = :i"), {"i": int(ref)}
            ).scalar()
        else:
            other_code = ref
        if not other_code:
            return JSONResponse({"error": "目标任务不存在"}, status_code=404)
        ca, cb = sorted((task["code"], other_code))
        conn.execute(
            text("DELETE FROM sup_task_links WHERE code_a = :a AND code_b = :b"),
            {"a": ca, "b": cb},
        )
    return {"ok": True}


# ==================== 督办专责免审批全字段与节点人员直改 ====================


def _rebuild_unapproved_chain_steps(
    conn,
    task_row,
    cat_fields: dict,
    all_lines: list[dict],
    issue_leaders: list[str],
) -> None:
    """当督办专责修改支线审核人员或多人串行牵头领导 / 下达领导时，按最新串行顺序与同人后置合并规则
    重建在途审批链中尚未人工签批（active / pending / merged）的节点，完整保留已签批（approved）历史。
    """
    task_id = task_row["id"]
    step_rows = conn.execute(
        text("SELECT * FROM sup_steps WHERE task_id = :t ORDER BY step_no, id"),
        {"t": task_id},
    ).mappings().all()
    if not step_rows:
        return

    chains: dict[tuple, list[dict]] = {}
    for sr in step_rows:
        key = (sr["stage"], sr["step_group"], sr["dept_id"], sr["report_id"], sr["round"])
        chains.setdefault(key, []).append(dict(sr))

    line_by_dept = {l["dept_id"]: l for l in all_lines}
    role_rank = {"supervisor_head": 1, "dept_head": 2, "lead_leader": 3, "issue_leader": 4, "principal": 5}

    for (stage, step_group, dept_id, report_id, round_no), c_rows in chains.items():
        if not any(r["status"] in ("active", "pending") for r in c_rows):
            continue

        later_u: set[str] = set()
        if stage == "accept" and step_group == "branch":
            ln = line_by_dept.get(dept_id)
            if not ln:
                continue
            full_pairs = _branch_role_pairs(cat_fields, ln)
            later_u = set(issue_leaders)
        elif stage == "accept" and step_group == "summary":
            full_pairs = [("issue_leader", u) for u in issue_leaders]
        elif stage == "report":
            ln = line_by_dept.get(dept_id)
            if not ln:
                continue
            full_pairs = _branch_role_pairs(cat_fields, ln)
        elif stage == "completion":
            full_pairs = _highest_completion_approvers(cat_fields, task_row, all_lines)
        elif stage == "change":
            ln = line_by_dept.get(dept_id)
            if not ln:
                continue
            full_pairs = _branch_role_pairs(cat_fields, ln) + [("issue_leader", u) for u in issue_leaders]
        elif stage == "assess":
            lead_all: list[str] = []
            if cat_fields.get("lead_leader", True):
                for l in all_lines:
                    for u in _clean_user_list(_jload_list(l.get("lead_leaders")) or ([l["lead_leader"]] if l.get("lead_leader") else [])):
                        if u not in lead_all:
                            lead_all.append(u)
            full_pairs = [("lead_leader", u) for u in lead_all] + [("issue_leader", u) for u in issue_leaders]
        else:
            continue

        approved_rows = [r for r in c_rows if r["status"] == "approved"]
        approved_pairs = {(r["role"], r["approver"]) for r in approved_rows}
        max_approved_rank = max((role_rank.get(r["role"], 0) for r in approved_rows), default=0)

        remaining_pairs = [
            (ro, ap)
            for ro, ap in full_pairs
            if (ro, ap) not in approved_pairs and role_rank.get(ro, 0) >= max_approved_rank
        ]

        unapproved_ids = [
            int(r["id"]) for r in c_rows if r["status"] in ("active", "pending", "merged")
        ]
        if unapproved_ids:
            from sqlalchemy import bindparam

            conn.execute(
                text("DELETE FROM sup_steps WHERE id IN :ids").bindparams(
                    bindparam("ids", expanding=True)
                ),
                {"ids": unapproved_ids},
            )

        rem_defs = build_deduped_steps(
            remaining_pairs,
            later_users=later_u,
            later_label="任务下达领导" if later_u else "上级汇总节点",
        )
        base_no = max((int(r["step_no"] or 0) for r in approved_rows), default=0)
        for idx, sd in enumerate(rem_defs, start=1):
            sd["step_no"] = base_no + idx

        actionable = insert_step_rows(
            conn,
            task_id=task_id,
            stage=stage,
            round_no=round_no,
            step_defs=rem_defs,
            report_id=report_id,
            dept_id=dept_id,
            step_group=step_group,
        )
        if actionable == 0:
            if stage == "accept" and step_group == "branch" and dept_id:
                conn.execute(
                    text(
                        "UPDATE sup_task_depts SET line_status = 'branch_approved'"
                        " WHERE task_id = :t AND dept_id = :d AND line_status = 'pending_accept'"
                    ),
                    {"t": task_id, "d": dept_id},
                )
            elif stage == "accept" and step_group == "summary":
                _activate_task(conn, task_id)
            elif stage == "report" and report_id:
                _finish_report_approval(conn, report_id)
            elif stage == "completion":
                _finish_completion_scoring(conn, task_id, "合格", {})
            elif stage == "change" and report_id:
                _apply_approved_change(conn, report_id)
            elif stage == "assess" and report_id:
                conn.execute(
                    text("UPDATE sup_assessments SET status = 'archived', decided_at = :now WHERE id = :i"),
                    {"now": _now_iso(), "i": report_id},
                )


def _sync_task_branches_on_edit(
    conn, task, resp_specs: list[dict], coop_specs: list[dict], task_deadline: str
) -> None:
    """专责修改责任/配合部门或节点人员时同步更新支线表及在途待批步骤负责人，绝不断链。"""
    existing_lines = {l["dept_id"]: dict(l) for l in _task_lines(conn, task["id"])}
    desired: list[tuple[str, dict]] = (
        [("resp", s) for s in resp_specs] + [("coop", s) for s in coop_specs]
    )
    desired_ids = {s["dept_id"] for _, s in desired}

    # 移除已被取消勾选的支线（仅删未提交 open 填报与未审步骤，保留历史已交记录）
    for old_did in set(existing_lines.keys()) - desired_ids:
        conn.execute(
            text(
                "DELETE FROM sup_reports WHERE task_id = :t AND dept_id = :d AND submitted_at IS NULL"
            ),
            {"t": task["id"], "d": old_did},
        )
        conn.execute(
            text(
                "UPDATE sup_steps SET status = 'voided'"
                " WHERE task_id = :t AND dept_id = :d AND status IN ('active', 'pending')"
            ),
            {"t": task["id"], "d": old_did},
        )
        conn.execute(
            text("DELETE FROM sup_task_depts WHERE task_id = :t AND dept_id = :d"),
            {"t": task["id"], "d": old_did},
        )

    for kind, sp in desired:
        did = sp["dept_id"]
        lls_json = json.dumps(sp["lead_leaders"], ensure_ascii=False)
        ll_first = sp["lead_leaders"][0] if sp["lead_leaders"] else None
        if did in existing_lines:
            cur = existing_lines[did]
            new_exec = sp["executor"] if sp.get("executor") is not None else cur["executor"]
            new_ls = cur["line_status"]
            if new_ls == "pending_assign" and new_exec:
                new_ls = "pending_plan"
            raw_sh = sp.get("supervisor_head")
            sh_clear = 1 if raw_sh == "" else 0
            sh_val = raw_sh if raw_sh else None
            conn.execute(
                text(
                    "UPDATE sup_task_depts SET"
                    " kind = :k,"
                    " dept_admin = COALESCE(:da, dept_admin),"
                    " supervisor_head = CASE WHEN :sh_clear = 1 THEN NULL ELSE COALESCE(:sh, supervisor_head) END,"
                    " dept_head = COALESCE(:dh, dept_head),"
                    " lead_leader = :ll,"
                    " lead_leaders = :lls,"
                    " executor = :ex,"
                    " standard = CASE WHEN :std <> '' THEN :std ELSE standard END,"
                    " accept_criteria = CASE WHEN :std <> '' THEN :std ELSE accept_criteria END,"
                    " deadline = CASE WHEN :dl <> '' THEN :dl ELSE deadline END,"
                    " freq = COALESCE(NULLIF(:fq, ''), freq),"
                    " feedback_freq = COALESCE(NULLIF(:fq, ''), feedback_freq),"
                    " line_status = :ls"
                    " WHERE id = :id"
                ),
                {
                    "k": kind,
                    "da": sp.get("dept_admin"),
                    "sh_clear": sh_clear,
                    "sh": sh_val,
                    "dh": sp.get("dept_head"),
                    "ll": ll_first,
                    "lls": lls_json,
                    "ex": new_exec,
                    "std": sp.get("standard") or "",
                    "dl": sp.get("deadline") or "",
                    "fq": sp.get("freq") or "",
                    "ls": new_ls,
                    "id": cur["id"],
                },
            )
        else:
            init_ls = (
                "active"
                if task["stage"] == "active"
                else ("pending_plan" if sp.get("executor") else "pending_assign")
            )
            conn.execute(
                text(
                    "INSERT INTO sup_task_depts ("
                    " task_id, dept_id, kind, dept_admin, supervisor_head, dept_head,"
                    " lead_leader, lead_leaders, executor, standard, accept_criteria,"
                    " deadline, freq, feedback_freq, status, line_status"
                    ") VALUES ("
                    " :t, :d, :k, :da, :sh, :dh,"
                    " :ll, :lls, :ex, :std, :std,"
                    " :dl, :fq, :fq, 'active', :ls"
                    ")"
                ),
                {
                    "t": task["id"],
                    "d": did,
                    "k": kind,
                    "da": sp.get("dept_admin"),
                    "sh": sp.get("supervisor_head") or None,
                    "dh": sp.get("dept_head"),
                    "ll": ll_first,
                    "lls": lls_json,
                    "ex": sp.get("executor"),
                    "std": sp.get("standard") or "",
                    "dl": sp.get("deadline") or task_deadline or "",
                    "fq": sp.get("freq") or "weekly",
                    "ls": init_ls,
                },
            )


async def sup_update_task(task_id: int, request: Request):
    """督办专责免审批直接手动修改任意非编号字段及全流程节点人员（同步刷新当前节点负责人）。"""
    actor, err = _require_inspector_or_admin(request)
    if err:
        return err
    body = await request.json()
    org = _org_map()
    depts_by_id = {d["id"]: d for d in org["departments"]}

    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)

        if "code" in body and str(body["code"]).strip() != task["code"]:
            return JSONResponse(
                {"error": "任务编号终身唯一锁定，禁止修改"}, status_code=400
            )
        if "seq_no" in body and int(body["seq_no"] or 0) != (task["seq_no"] or task["seq"]):
            return JSONResponse(
                {"error": "任务流水号终身唯一锁定，禁止修改"}, status_code=400
            )

        new_cat_id = int(body.get("category_id") or task["category_id"])
        cat = get_category_row(conn, new_cat_id)
        if not cat:
            return JSONResponse({"error": "任务类别不存在"}, status_code=404)
        cat_fields = cat["config"]["fields"]
        default_freq = cat["config"].get("default_freq", "weekly")

        sets = ["category_id = :cid"]
        params: dict = {"i": task_id, "cid": new_cat_id}

        if "title" in body:
            ti = str(body.get("title") or "").strip()
            if not ti:
                return JSONResponse({"error": "任务内容不能为空"}, status_code=400)
            sets.append("title = :ti")
            params["ti"] = ti

        for col in ("assign_date", "deadline"):
            if col in body:
                val = str(body.get(col) or "").strip()
                if val and not _safe_date(val):
                    return JSONResponse({"error": f"{col} 日期格式须为 YYYY-MM-DD"}, status_code=400)
                sets.append(f"{col} = :{col}")
                params[col] = val

        l1 = str(body.get("l1_name", body.get("l1_cat", task["l1_name"])) or "").strip()
        l2 = str(body.get("l2_name", body.get("l2_cat", task["l2_name"])) or "").strip()
        l3 = str(body.get("l3_name", body.get("l3_cat", task["l3_name"])) or "").strip()
        if "classify" in body and isinstance(body["classify"], list) and not any(k in body for k in ("l1_name", "l2_name", "l3_name", "l1_cat", "l2_cat", "l3_cat")):
            cls = body["classify"]
            l1 = str(cls[0] or "").strip() if len(cls) > 0 else ""
            l2 = str(cls[1] or "").strip() if len(cls) > 1 else ""
            l3 = str(cls[2] or "").strip() if len(cls) > 2 else ""
        sets.extend(["l1_name = :l1", "l2_name = :l2", "l3_name = :l3", "classify = :cls"])
        params.update(
            {
                "l1": l1,
                "l2": l2,
                "l3": l3,
                "cls": json.dumps([l1, l2, l3], ensure_ascii=False),
            }
        )

        if "included" in body:
            sets.append("included = :inc")
            params["inc"] = bool(body["included"])
        if "remark" in body:
            sets.append("remark = :rm")
            params["rm"] = str(body.get("remark") or "").strip()
        if "extra" in body and isinstance(body["extra"], dict):
            sets.append("extra = :ex")
            params["ex"] = json.dumps(body["extra"], ensure_ascii=False)

        if "issue_leaders" in body or "issue_leader" in body:
            ils = _clean_user_list(
                body.get("issue_leaders") if "issue_leaders" in body else body.get("issue_leader")
            )
            sets.extend(["issue_leaders = :ils", "issue_leader = :il"])
            params["ils"] = json.dumps(ils, ensure_ascii=False)
            params["il"] = ils[0] if ils else None
        else:
            ils = _task_issue_leaders(cat_fields, task)

        # 更新部门支线及支线节点人员
        has_branch_update = any(
            k in body
            for k in ("resp_depts", "resp_branches", "coop_depts", "coop_branches", "resp_dept_ids", "dept_ids", "coop_dept_ids", "assist_ids")
        )
        if has_branch_update:
            cur_lines = _task_lines(conn, task_id)
            cur_resp_specs = [
                {
                    "dept_id": l["dept_id"],
                    "dept_admin": l["dept_admin"],
                    "supervisor_head": l.get("supervisor_head"),
                    "dept_head": l["dept_head"],
                    "lead_leaders": _jload_list(l.get("lead_leaders")) or ([l["lead_leader"]] if l.get("lead_leader") else []),
                    "executor": l["executor"],
                    "standard": l.get("standard") or "",
                    "deadline": l["deadline"] or "",
                    "freq": l.get("freq") or default_freq,
                }
                for l in cur_lines
                if l["kind"] == "resp"
            ]
            cur_coop_specs = [
                {
                    "dept_id": l["dept_id"],
                    "dept_admin": l["dept_admin"],
                    "supervisor_head": l.get("supervisor_head"),
                    "dept_head": l["dept_head"],
                    "lead_leaders": _jload_list(l.get("lead_leaders")) or ([l["lead_leader"]] if l.get("lead_leader") else []),
                    "executor": l["executor"],
                    "standard": l.get("standard") or "",
                    "deadline": l["deadline"] or "",
                    "freq": l.get("freq") or default_freq,
                }
                for l in cur_lines
                if l["kind"] == "coop"
            ]
            if any(k in body for k in ("resp_depts", "resp_branches", "resp_dept_ids", "dept_ids")):
                resp_specs, b_err = _normalize_branch_specs(
                    body.get("resp_depts") or body.get("resp_branches"),
                    body.get("resp_dept_ids") if "resp_dept_ids" in body else body.get("dept_ids"),
                    depts_by_id,
                    default_freq,
                )
                if b_err:
                    return JSONResponse({"error": b_err}, status_code=400)
                if not resp_specs:
                    return JSONResponse({"error": "至少保留一个责任部门（主办）"}, status_code=400)
            else:
                resp_specs = cur_resp_specs

            if any(k in body for k in ("coop_depts", "coop_branches", "coop_dept_ids", "assist_ids")):
                raw_cids = body.get("coop_dept_ids") if "coop_dept_ids" in body else body.get("assist_ids")
                coop_specs, b_err = _normalize_branch_specs(
                    body.get("coop_depts") or body.get("coop_branches"), raw_cids, depts_by_id, default_freq
                )
                if b_err:
                    return JSONResponse({"error": b_err}, status_code=400)
            else:
                coop_specs = cur_coop_specs

            resp_set = {s["dept_id"] for s in resp_specs}
            coop_specs = [s for s in coop_specs if s["dept_id"] not in resp_set]
            _sync_task_branches_on_edit(
                conn, task, resp_specs, coop_specs, params.get("deadline", task["deadline"] or "")
            )
            p0 = resp_specs[0]
            sets.extend(["dept_id = :did", "dept_admin = :da", "dept_head = :dh", "lead_leader = :ll", "executor = :ex"])
            params.update(
                {
                    "did": p0["dept_id"],
                    "da": p0["dept_admin"],
                    "dh": p0["dept_head"],
                    "ll": p0["lead_leaders"][0] if p0["lead_leaders"] else None,
                    "ex": p0["executor"],
                }
            )

        updated_lines = [dict(l) for l in _task_lines(conn, task_id)]
        lei = _compute_lead_eq_issue(cat_fields, ils, updated_lines)
        sets.append("lead_eq_issue = :lei")
        params["lei"] = lei

        conn.execute(text(f"UPDATE sup_tasks SET {', '.join(sets)} WHERE id = :i"), params)
        refreshed_task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        _rebuild_unapproved_chain_steps(conn, refreshed_task, cat_fields, updated_lines, ils)
        recompute_task_aggregates(conn, task_id)
        _advance_accept_convergence(conn, task_id)
    return {"ok": True, "id": task_id, "code": task["code"]}


async def sup_delete_task(task_id: int, request: Request):
    """督办专责或督办管理员删除误建任务。"""
    _, err = _require_inspector_or_admin(request)
    if err:
        return err
    with engine.begin() as conn:
        t = conn.execute(
            text("SELECT id, code FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not t:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        for tbl in (
            "sup_attachments",
            "sup_directive_targets",
            "sup_directives",
            "sup_report_checks",
            "sup_steps",
            "sup_reports",
            "sup_changes",
            "sup_assessments",
            "sup_task_depts",
        ):
            conn.execute(text(f"DELETE FROM {tbl} WHERE task_id = :i"), {"i": task_id})
        conn.execute(
            text("DELETE FROM sup_task_links WHERE code_a = :c OR code_b = :c"),
            {"c": t["code"]},
        )
        conn.execute(text("DELETE FROM sup_tasks WHERE id = :i"), {"i": task_id})
    return {"ok": True}


# ==================== 2.2 执行人发起任务变更（标准 / 时限 / 频率 + 可选附件） ====================


async def sup_change_create(task_id: int, request: Request):
    """2.2 具体执行人发起本支线任务变更（完成标准 / 完成时限 / 反馈频率 + 理由 + 可选佐证附件），按同 1.2 审批链逐级审批。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    new_criteria = str(body.get("new_criteria") or body.get("new_standard") or "").strip()
    new_deadline = str(body.get("new_deadline") or "").strip()
    new_freq = str(body.get("new_freq") or "").strip()
    reason = str(body.get("reason") or "").strip()
    attachments = body.get("attachments") or []

    if not (new_criteria or new_deadline or new_freq):
        return JSONResponse(
            {"error": "请至少填写一项变更内容（新完成标准 / 新完成时限 / 新反馈频率）"},
            status_code=400,
        )
    if new_deadline and not _safe_date(new_deadline):
        return JSONResponse({"error": "新完成时限须为 YYYY-MM-DD 格式"}, status_code=400)
    if new_freq and new_freq not in VALID_FREQS:
        return JSONResponse({"error": "新反馈频率须为 weekly / monthly / quarterly"}, status_code=400)
    if not reason:
        return JSONResponse({"error": "变更理由不能为空"}, status_code=400)

    member_depts = _user_member_depts(actor) | _my_dept_roles(actor)
    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        if task["stage"] != "active":
            return JSONResponse({"error": "仅已生效的在办任务可发起变更"}, status_code=409)

        lines = _task_lines(conn, task_id)
        want_dept = body.get("dept_id")
        line = next(
            (
                l
                for l in lines
                if (want_dept is not None and l["dept_id"] == int(want_dept))
                or (want_dept is None and (l["executor"] == actor or l["dept_id"] in member_depts))
            ),
            None,
        )
        if not line:
            return JSONResponse({"error": "未找到对应的部门办理支线"}, status_code=404)
        if line["executor"] != actor and line["dept_id"] not in member_depts:
            return JSONResponse({"error": "仅本支线执行人或部门成员可发起变更申请"}, status_code=403)
        if line["line_status"] != "active":
            return JSONResponse({"error": "该部门支线已结项或未在办，无法申请变更"}, status_code=409)

        dup = conn.execute(
            text(
                "SELECT 1 FROM sup_changes WHERE task_id = :t AND dept_id = :d AND status = 'flow'"
            ),
            {"t": task_id, "d": line["dept_id"]},
        ).first()
        if dup:
            return JSONResponse({"error": "本支线已有在途变更申请待审批"}, status_code=409)

        cat = get_category_row(conn, task["category_id"])
        cat_fields = (cat or {}).get("config", {}).get("fields", {})
        raw_pairs = _branch_role_pairs(cat_fields, line) + [
            ("issue_leader", u) for u in _task_issue_leaders(cat_fields, task)
        ]
        step_defs = build_deduped_steps(raw_pairs)

        ch_id = conn.execute(
            text(
                "INSERT INTO sup_changes"
                " (task_id, dept_id, new_criteria, new_deadline, new_freq, reason,"
                "  status, submitted_by, submitted_at)"
                " VALUES (:t, :d, :nc, :nd, :nf, :r, 'flow', :u, :now) RETURNING id"
            ),
            {
                "t": task_id,
                "d": line["dept_id"],
                "nc": new_criteria or None,
                "nd": new_deadline or None,
                "nf": new_freq or None,
                "r": reason,
                "u": actor,
                "now": _now_iso(),
            },
        ).scalar()
        _save_attachments(
            conn,
            task_id=task_id,
            task_code=task["code"],
            entity_type="change",
            entity_id=ch_id,
            attachments=attachments,
            uploaded_by=actor,
        )
        actionable = insert_step_rows(
            conn,
            task_id=task_id,
            stage="change",
            round_no=1,
            step_defs=step_defs,
            report_id=ch_id,
            dept_id=line["dept_id"],
            step_group="branch",
        )
        if actionable == 0:
            _apply_approved_change(conn, ch_id)
    return {"ok": True, "change_id": ch_id}


def _apply_approved_change(conn, change_id: int) -> None:
    ch = conn.execute(
        text("SELECT * FROM sup_changes WHERE id = :i"), {"i": change_id}
    ).mappings().first()
    if not ch:
        return
    conn.execute(
        text("UPDATE sup_changes SET status = 'approved', decided_at = :now WHERE id = :i"),
        {"now": _now_iso(), "i": change_id},
    )
    sets, params = [], {"t": ch["task_id"], "d": ch["dept_id"]}
    if ch["new_criteria"]:
        sets.extend(["standard = :nc", "accept_criteria = :nc"])
        params["nc"] = ch["new_criteria"]
    if ch["new_deadline"]:
        sets.append("deadline = :nd")
        params["nd"] = ch["new_deadline"]
    if ch.get("new_freq"):
        sets.extend(["freq = :nf", "feedback_freq = :nf"])
        params["nf"] = ch["new_freq"]
    if sets:
        conn.execute(
            text(f"UPDATE sup_task_depts SET {', '.join(sets)} WHERE task_id = :t AND dept_id = :d"),
            params,
        )
    recompute_task_aggregates(conn, ch["task_id"])


# ==================== 领导最新要求双推机制 & 2.3 任务考核 ====================


async def sup_directive_create(task_id: int, request: Request):
    """领导随时追加最新要求（双推机制：同时直推「督办专责」与各支线「具体执行人」待办，各自独立点知晓消除）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    txt = str(body.get("text") or body.get("note") or "").strip()
    if not txt:
        return JSONResponse({"error": "最新要求内容不能为空"}, status_code=400)

    is_prin = _is_principal(actor)
    is_insp = _is_inspector(actor)
    leader_depts = _my_leader_depts(actor)
    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        lines = _task_lines(conn, task_id)

        role = None
        if is_prin or task["principal"] == actor:
            role = "principal"
        elif actor in _jload_list(task.get("issue_leaders")) or task["issue_leader"] == actor:
            role = "issue_leader"
        elif any(
            actor in _jload_list(l.get("lead_leaders"))
            or l.get("lead_leader") == actor
            or l["dept_id"] in leader_depts
            for l in lines
        ):
            role = "lead_leader"
        elif is_insp:
            role = "inspector"

        if not role:
            return JSONResponse(
                {"error": "仅公司主要负责人、任务下达领导或分管/牵头领导可下达最新要求"},
                status_code=403,
            )

        did = conn.execute(
            text(
                "INSERT INTO sup_directives (task_id, author, role, text, created_at)"
                " VALUES (:t, :a, :r, :x, :now) RETURNING id"
            ),
            {"t": task_id, "a": actor, "r": role, "x": txt, "now": _now_iso()},
        ).scalar()

        # 双推目标集：① 全体督办专责；② 各主办与配合支线的具体执行人（若尚未派执行人则推该支线负责人/管理员）
        inspectors = _inspectors()
        for insp_u in inspectors:
            conn.execute(
                text(
                    "INSERT INTO sup_directive_targets (directive_id, task_id, username, target_role)"
                    " VALUES (:did, :tid, :u, 'inspector') ON CONFLICT DO NOTHING"
                ),
                {"did": did, "tid": task_id, "u": insp_u},
            )
        for l in lines:
            target_u = l.get("executor") or l.get("dept_head") or l.get("dept_admin")
            if target_u:
                conn.execute(
                    text(
                        "INSERT INTO sup_directive_targets (directive_id, task_id, username, target_role)"
                        " VALUES (:did, :tid, :u, 'executor') ON CONFLICT DO NOTHING"
                    ),
                    {"did": did, "tid": task_id, "u": target_u},
                )
    return {"ok": True, "id": did}


def sup_directive_ack(directive_id: int, request: Request):
    """督办专责或具体执行人点击「知晓」消除本人待办提醒（历史最新要求永久留存任务详情）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    with engine.begin() as conn:
        d = conn.execute(
            text("SELECT id, task_id FROM sup_directives WHERE id = :i"),
            {"i": directive_id},
        ).mappings().first()
        if not d:
            return JSONResponse({"error": "最新要求不存在"}, status_code=404)
        now_iso = _now_iso()
        res = conn.execute(
            text(
                "UPDATE sup_directive_targets SET acked_at = :now"
                " WHERE directive_id = :did AND username = :u AND acked_at IS NULL"
            ),
            {"now": now_iso, "did": directive_id, "u": actor},
        )
        if res.rowcount == 0:
            # 若系同部门成员代签或补充知晓，校验可见性后记录
            lines = _task_lines(conn, d["task_id"])
            member_depts = _user_member_depts(actor)
            if not (
                _is_inspector(actor)
                or any(l["executor"] == actor or l["dept_id"] in member_depts for l in lines)
            ):
                return JSONResponse({"error": "无权签收该要求"}, status_code=403)
            conn.execute(
                text(
                    "INSERT INTO sup_directive_targets (directive_id, task_id, username, target_role, acked_at)"
                    " VALUES (:did, :tid, :u, 'executor', :now)"
                    " ON CONFLICT (directive_id, username) DO UPDATE SET acked_at = COALESCE(sup_directive_targets.acked_at, :now)"
                ),
                {"did": directive_id, "tid": d["task_id"], "u": actor, "now": now_iso},
            )
    return {"ok": True}


async def sup_assess_create(task_id: int, request: Request):
    """2.3 督办专责随时发起任务考核（不限是否超期）：说明 + 必填佐证文件 → 牵头领导(若有) → 任务下达领导(若有)同人合并审批归档。"""
    actor, err = _require_inspector(request)
    if err:
        return err
    ctype = (request.headers.get("content-type") or "").lower()
    attachments = []
    file_name = None
    file_data = None
    mime_type = None
    if "multipart/form-data" in ctype:
        form = await request.form()
        note = str(form.get("note") or "").strip()
        f = form.get("file")
        if f is not None and getattr(f, "filename", ""):
            raw = await f.read()
            if raw:
                file_name = str(f.filename).strip()
                file_data = base64.b64encode(raw).decode("ascii")
                mime_type = getattr(f, "content_type", None) or None
    else:
        body = await request.json()
        note = str(body.get("note") or "").strip()
        attachments = body.get("attachments") or []
        file_name = str(body.get("file_name") or body.get("filename") or "").strip() or None
        file_data = body.get("file_data") or body.get("data_base64") or None
        if not file_data and attachments and isinstance(attachments[0], dict):
            file_name = str(
                attachments[0].get("file_name") or attachments[0].get("filename") or ""
            ).strip() or None
            file_data = attachments[0].get("file_data") or attachments[0].get("data_base64")
            mime_type = attachments[0].get("mime_type") or attachments[0].get("content_type")
    if not note:
        return JSONResponse({"error": "请填写任务考核说明"}, status_code=400)
    if not file_name or not file_data:
        return JSONResponse({"error": "发起任务考核必须上传任务考核佐证文件"}, status_code=400)
    if isinstance(file_data, str) and "," in file_data and file_data.startswith("data:"):
        file_data = file_data.split(",", 1)[1]

    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        lines = _task_lines(conn, task_id)
        cat = get_category_row(conn, task["category_id"])
        cat_fields = (cat or {}).get("config", {}).get("fields", {})

        raw_pairs: list[tuple[str, str]] = []
        if cat_fields.get("lead_leader", True):
            for l in lines:
                for u in _clean_user_list(_jload_list(l.get("lead_leaders"))):
                    raw_pairs.append(("lead_leader", u))
                if not _jload_list(l.get("lead_leaders")) and l.get("lead_leader"):
                    raw_pairs.append(("lead_leader", l["lead_leader"]))
        for u in _task_issue_leaders(cat_fields, task):
            raw_pairs.append(("issue_leader", u))

        step_defs = build_deduped_steps(raw_pairs)
        now_iso = _now_iso()
        # 佐证文件字节流统一唯一落库至 sup_attachments，避免 sup_assessments.file_data 双份冗余存储
        aid = conn.execute(
            text(
                "INSERT INTO sup_assessments"
                " (task_id, note, file_name, file_data, status, created_by, created_at)"
                " VALUES (:t, :n, :fn, NULL, 'flow', :u, :now) RETURNING id"
            ),
            {"t": task_id, "n": note, "fn": file_name, "u": actor, "now": now_iso},
        ).scalar()

        att_list = (
            attachments
            if attachments
            else [{"file_name": file_name, "file_data": file_data, "mime_type": mime_type}]
        )
        _save_attachments(
            conn,
            task_id=task_id,
            task_code=task["code"],
            entity_type="assessment",
            entity_id=aid,
            attachments=att_list,
            uploaded_by=actor,
        )

        actionable = insert_step_rows(
            conn,
            task_id=task_id,
            stage="assess",
            round_no=1,
            step_defs=step_defs,
            report_id=aid,
            dept_id=None,
            step_group="summary",
        )
        if actionable == 0:
            conn.execute(
                text("UPDATE sup_assessments SET status = 'archived', decided_at = :now WHERE id = :i"),
                {"now": now_iso, "i": aid},
            )
    return JSONResponse({"ok": True, "id": aid, "assessment_id": aid}, status_code=201)


def sup_attachment_serve(attachment_id: int, request: Request):
    """通用佐证附件在线高清预览与下载端点。"""
    name, err = _require_user(request)
    if err:
        return err
    download = request.query_params.get("download") == "1"
    with engine.connect() as conn:
        att = conn.execute(
            text("SELECT * FROM sup_attachments WHERE id = :i"), {"i": attachment_id}
        ).mappings().first()
        if not att:
            return JSONResponse({"error": "附件不存在"}, status_code=404)
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": att["task_id"]}
        ).mappings().first()
        lines = _task_lines(conn, att["task_id"]) if task else []
        if not task or not _task_visible(
            task,
            name,
            _inspectors(),
            _my_dept_roles(name),
            {l["dept_id"] for l in lines},
            _task_people(task, lines),
        ):
            return JSONResponse({"error": "附件不存在"}, status_code=404)
    raw = base64.b64decode(att["file_data"])
    fname = urllib.parse.quote(att["file_name"] or "attachment")
    disp = "attachment" if download else "inline"
    return Response(
        raw,
        media_type=att["mime_type"] or "application/octet-stream",
        headers={"content-disposition": f"{disp}; filename*=UTF-8''{fname}"},
    )


def sup_assessment_file(assessment_id: int, request: Request):
    """兼容下载考核佐证文件（优先读取 sup_attachments 唯一文件表，回退历史 file_data）。"""
    name, err = _require_user(request)
    if err:
        return err
    with engine.connect() as conn:
        a = conn.execute(
            text("SELECT * FROM sup_assessments WHERE id = :i"), {"i": assessment_id}
        ).mappings().first()
        if not a:
            return JSONResponse({"error": "文件不存在"}, status_code=404)
        att = conn.execute(
            text(
                "SELECT file_name, mime_type, file_data FROM sup_attachments"
                " WHERE entity_type = 'assessment' AND entity_id = :i ORDER BY id LIMIT 1"
            ),
            {"i": assessment_id},
        ).mappings().first()
        raw_b64 = (att["file_data"] if att else None) or a.get("file_data")
        if not raw_b64:
            return JSONResponse({"error": "文件不存在"}, status_code=404)
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": a["task_id"]}
        ).mappings().first()
        lines = _task_lines(conn, a["task_id"]) if task else []
        if not task or not _task_visible(
            task,
            name,
            _inspectors(),
            _my_dept_roles(name),
            {l["dept_id"] for l in lines},
            _task_people(task, lines),
        ):
            return JSONResponse({"error": "文件不存在"}, status_code=404)
    out_name = (att["file_name"] if att else None) or a.get("file_name") or "evidence"
    fname = urllib.parse.quote(out_name)
    mime = (
        (att["mime_type"] if att and att.get("mime_type") else None)
        or mimetypes.guess_type(out_name)[0]
        or "application/octet-stream"
    )
    return Response(
        base64.b64decode(raw_b64),
        media_type=mime,
        headers={"content-disposition": f"inline; filename*=UTF-8''{fname}"},
    )


# ==================== 多阶段统一审批引擎（1.2 / 2.1 / 2.2 / 2.3） ====================


def _activate_next_step_in_chain(conn, step) -> bool:
    """激活同轮串行链中下一个 pending 步骤；若已全部通过返回 False。"""
    nxt = conn.execute(
        text(
            "SELECT id FROM sup_steps"
            " WHERE task_id = :t AND stage = :s"
            " AND step_group = :sg"
            " AND (report_id = :rid OR (report_id IS NULL AND :rid IS NULL))"
            " AND (dept_id = :d OR (dept_id IS NULL AND :d IS NULL))"
            " AND round = :r AND step_no > :n"
            " AND status = 'pending' AND kind = 'approve'"
            " ORDER BY step_no ASC LIMIT 1"
        ),
        {
            "t": step["task_id"],
            "s": step["stage"],
            "sg": step["step_group"],
            "rid": step["report_id"],
            "d": step["dept_id"],
            "r": step["round"],
            "n": step["step_no"],
        },
    ).first()
    if nxt:
        conn.execute(
            text("UPDATE sup_steps SET status = 'active' WHERE id = :i"),
            {"i": nxt.id},
        )
        return True
    return False


def _finish_report_approval(conn, report_id: int) -> None:
    """2.1 支线填报本线审批完成：
    - 若填报状态为「推进中 / 延期 / 滞后」：本期审结（status='done'），刷新整单聚合；
    - 若填报状态为「已完成」：本支线标记 line_status='line_completed'（本部门已结项，后续周期免催），
      当全部支线均达 line_completed 时自动触发上下分区四档销项打分！
    """
    rep = conn.execute(
        text("SELECT * FROM sup_reports WHERE id = :i"), {"i": report_id}
    ).mappings().first()
    if not rep:
        return
    conn.execute(
        text("UPDATE sup_reports SET status = 'done' WHERE id = :i"), {"i": report_id}
    )
    if rep["dept_id"]:
        new_ls_sql = (
            "'line_completed'" if rep["report_status"] == "已完成" else "line_status"
        )
        conn.execute(
            text(
                f"UPDATE sup_task_depts SET line_status = {new_ls_sql},"
                " progress_pct = COALESCE(:pct, progress_pct),"
                " progress_note = COALESCE(NULLIF(:pn, ''), progress_note),"
                " report_status = COALESCE(NULLIF(:rs, ''), report_status)"
                " WHERE task_id = :t AND dept_id = :d"
            ),
            {
                "pct": rep["progress_pct"],
                "pn": rep["progress_note"] or "",
                "rs": rep["report_status"] or "",
                "t": rep["task_id"],
                "d": rep["dept_id"],
            },
        )
    recompute_task_aggregates(conn, rep["task_id"])
    if rep["report_status"] == "已完成":
        trigger_completion_convergence(conn, rep["task_id"], report_id=report_id)


def _finish_completion_scoring(
    conn, task_id: int, default_score: str, branch_scores: dict | None
) -> None:
    """2.1 上下分区汇总四档销项打分结项：
    - 第 2+ 轮打分时严格锁定并保护前轮已达标（line_status='line_completed' 且既有 score 为 优秀/良好/合格 且无新未审填报）的支线，
      绝不被 default_score 覆盖或连坐退回；
    - 全部支线均评为 优秀/良好/合格 -> 整单归档（archived）；
    - 若某支线评为「未完成」 -> 仅退回该未达标支线恢复 active 下周期继续整改，不连累已达标支线重填！
    """
    lines = _task_lines(conn, task_id)
    unapproved_depts = set(
        conn.execute(
            text(
                "SELECT DISTINCT dept_id FROM sup_reports"
                " WHERE task_id = :t AND status IN ('open', 'flow') AND dept_id IS NOT NULL"
            ),
            {"t": task_id},
        )
        .scalars()
        .all()
    )
    b_map = {str(k): str(v).strip() for k, v in (branch_scores or {}).items() if str(v).strip()}
    failed_depts: list[int] = []
    resp_scores: list[str] = []

    for l in lines:
        existing_sc = str(l.get("score") or "").strip()
        is_locked = (
            l["line_status"] == "line_completed"
            and existing_sc in ("优秀", "良好", "合格")
            and l["dept_id"] not in unapproved_depts
        )
        if is_locked:
            sc = existing_sc
        else:
            sc = b_map.get(str(l["dept_id"])) or default_score
            if sc not in SCORE_TIERS:
                sc = default_score or "合格"

        if l["kind"] == "resp":
            resp_scores.append(sc)
        if sc == "未完成":
            failed_depts.append(l["dept_id"])
            conn.execute(
                text(
                    "UPDATE sup_task_depts SET score = :sc, line_status = 'active',"
                    " report_status = '推进中' WHERE id = :id"
                ),
                {"sc": sc, "id": l["id"]},
            )
        else:
            conn.execute(
                text("UPDATE sup_task_depts SET score = :sc WHERE id = :id"),
                {"sc": sc, "id": l["id"]},
            )

    main_score = "未完成" if failed_depts else (resp_scores[0] if resp_scores else default_score)
    if failed_depts:
        conn.execute(
            text("UPDATE sup_tasks SET status = '推进中', score = :sc WHERE id = :i"),
            {"sc": main_score, "i": task_id},
        )
    else:
        now_iso = _now_iso()
        conn.execute(
            text(
                "UPDATE sup_tasks SET stage = 'archived', status = '已完成',"
                " score = :sc, archived_at = :at WHERE id = :i"
            ),
            {"sc": main_score, "at": now_iso, "i": task_id},
        )
        conn.execute(
            text("UPDATE sup_task_depts SET line_status = 'archived' WHERE task_id = :t"),
            {"t": task_id},
        )
    recompute_task_aggregates(conn, task_id)


async def sup_step_act(step_id: int, request: Request):
    """执行单步审批动作：approve（通过）/ reject（退回对应支线具体执行人重提）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    action = str(body.get("action") or "").strip()
    comment = str(body.get("comment") or "").strip()
    if action == "reject" and not comment:
        return JSONResponse({"error": "退回时必须填写退回修改意见"}, status_code=400)

    now_iso = _now_iso()
    with engine.begin() as conn:
        step = conn.execute(
            text("SELECT * FROM sup_steps WHERE id = :i"), {"i": step_id}
        ).mappings().first()
        if not step:
            return JSONResponse({"error": "审批步骤不存在"}, status_code=404)
        if step["approver"] != actor:
            return JSONResponse({"error": "当前未轮到您审批该节点"}, status_code=403)
        if step["status"] != "active":
            return JSONResponse({"error": "该步骤已处理或尚未激活"}, status_code=409)

        if action == "approve":
            score = str(body.get("score") or "").strip()
            branch_scores = body.get("branch_scores") if isinstance(body.get("branch_scores"), dict) else {}

            # 判断是否为销项打分最后一步
            has_later_pending = bool(
                conn.execute(
                    text(
                        "SELECT 1 FROM sup_steps"
                        " WHERE task_id = :t AND stage = :s AND step_group = :sg"
                        " AND (report_id = :rid OR (report_id IS NULL AND :rid IS NULL))"
                        " AND (dept_id = :d OR (dept_id IS NULL AND :d IS NULL))"
                        " AND round = :r AND step_no > :n"
                        " AND status = 'pending' AND kind = 'approve' LIMIT 1"
                    ),
                    {
                        "t": step["task_id"],
                        "s": step["stage"],
                        "sg": step["step_group"],
                        "rid": step["report_id"],
                        "d": step["dept_id"],
                        "r": step["round"],
                        "n": step["step_no"],
                    },
                ).first()
            )
            if step["stage"] == "completion" and not has_later_pending:
                if not score and branch_scores:
                    clean_vals = [str(v).strip() for v in branch_scores.values() if str(v).strip()]
                    if "未完成" in clean_vals:
                        score = "未完成"
                    elif clean_vals:
                        score = clean_vals[0]
                if score not in SCORE_TIERS:
                    return JSONResponse(
                        {"error": "销项终审必须评定四档分（优秀 / 良好 / 合格 / 未完成）"},
                        status_code=400,
                    )

            conn.execute(
                text(
                    "UPDATE sup_steps SET status = 'approved', score = COALESCE(:sc, score),"
                    " comment = :c, acted_at = :now WHERE id = :i"
                ),
                {"sc": score or None, "c": comment, "now": now_iso, "i": step_id},
            )
            if _activate_next_step_in_chain(conn, step):
                return {"ok": True, "next": "step"}

            # 本链全部通过：推进对应业务阶段
            st = step["stage"]
            if st == "accept":
                if step["step_group"] == "branch" and step["dept_id"]:
                    conn.execute(
                        text(
                            "UPDATE sup_task_depts SET line_status = 'branch_approved'"
                            " WHERE task_id = :t AND dept_id = :d"
                        ),
                        {"t": step["task_id"], "d": step["dept_id"]},
                    )
                    _advance_accept_convergence(conn, step["task_id"])
                else:
                    _activate_task(conn, step["task_id"])
            elif st == "report" and step["report_id"]:
                _finish_report_approval(conn, step["report_id"])
            elif st == "completion":
                _finish_completion_scoring(conn, step["task_id"], score, branch_scores)
            elif st == "change" and step["report_id"]:
                _apply_approved_change(conn, step["report_id"])
            elif st == "assess" and step["report_id"]:
                conn.execute(
                    text(
                        "UPDATE sup_assessments SET status = 'archived',"
                        " decided_at = :now WHERE id = :i"
                    ),
                    {"now": now_iso, "i": step["report_id"]},
                )
            return {"ok": True}

        if action == "reject":
            conn.execute(
                text(
                    "UPDATE sup_steps SET status = 'rejected', comment = :c,"
                    " acted_at = :now WHERE id = :i"
                ),
                {"c": comment, "now": now_iso, "i": step_id},
            )
            conn.execute(
                text(
                    "UPDATE sup_steps SET status = 'voided'"
                    " WHERE task_id = :t AND stage = :s AND step_group = :sg"
                    " AND (report_id = :rid OR (report_id IS NULL AND :rid IS NULL))"
                    " AND (dept_id = :d OR (dept_id IS NULL AND :d IS NULL))"
                    " AND round = :r AND status = 'pending'"
                ),
                {
                    "t": step["task_id"],
                    "s": step["stage"],
                    "sg": step["step_group"],
                    "rid": step["report_id"],
                    "d": step["dept_id"],
                    "r": step["round"],
                },
            )
            st = step["stage"]
            reject_depts = body.get("reject_dept_ids")
            if st == "accept":
                if step["dept_id"]:
                    conn.execute(
                        text(
                            "UPDATE sup_task_depts SET line_status = 'pending_plan'"
                            " WHERE task_id = :t AND dept_id = :d"
                        ),
                        {"t": step["task_id"], "d": step["dept_id"]},
                    )
                else:
                    # 汇总终审退回：支持指定退回部分支线或默认退回全部支线
                    if isinstance(reject_depts, list) and reject_depts:
                        conn.execute(
                            text(
                                "UPDATE sup_task_depts SET line_status = 'pending_plan'"
                                " WHERE task_id = :t AND dept_id IN :ds"
                            ).bindparams(bindparam("ds", expanding=True)),
                            {"t": step["task_id"], "ds": [int(x) for x in reject_depts]},
                        )
                    else:
                        conn.execute(
                            text(
                                "UPDATE sup_task_depts SET line_status = 'pending_plan'"
                                " WHERE task_id = :t"
                            ),
                            {"t": step["task_id"]},
                        )
            elif st == "report" and step["report_id"]:
                conn.execute(
                    text("UPDATE sup_reports SET status = 'open' WHERE id = :i"),
                    {"i": step["report_id"]},
                )
            elif st == "completion":
                if isinstance(reject_depts, list) and reject_depts:
                    conn.execute(
                        text(
                            "UPDATE sup_task_depts SET line_status = 'active', report_status = '推进中', score = NULL"
                            " WHERE task_id = :t AND dept_id IN :ds"
                        ).bindparams(bindparam("ds", expanding=True)),
                        {"t": step["task_id"], "ds": [int(x) for x in reject_depts]},
                    )
                else:
                    conn.execute(
                        text(
                            "UPDATE sup_task_depts SET line_status = 'active', report_status = '推进中', score = NULL"
                            " WHERE task_id = :t"
                        ),
                        {"t": step["task_id"]},
                    )
                recompute_task_aggregates(conn, step["task_id"])
            elif st == "change" and step["report_id"]:
                conn.execute(
                    text("UPDATE sup_changes SET status = 'rejected', decided_at = :now WHERE id = :i"),
                    {"now": now_iso, "i": step["report_id"]},
                )
            elif st == "assess" and step["report_id"]:
                conn.execute(
                    text("UPDATE sup_assessments SET status = 'rejected', decided_at = :now WHERE id = :i"),
                    {"now": now_iso, "i": step["report_id"]},
                )
            return {"ok": True}

    return JSONResponse({"error": "未知审批操作，仅支持 approve / reject"}, status_code=400)


# ==================== 我的待办（全流程汇聚 + 明确标识 [主办] / [配合]） ====================


def _my_todos(name: str) -> list[dict]:
    """统一汇聚当前用户的全部待办事项：
    1. 1.2 第 1 步派单指派（branch_assign，[主办]/[配合]）；
    2. 1.2 第 2 步方案落实（branch_plan，[主办]/[配合]）；
    3. 2.1 定时周期填报（report_fill，[主办]/[配合]）；
    4. 各环节待我审批（accept_approve / report_approve / completion_approve / change_approve / assess_approve）；
    5. 领导最新要求双推知晓（directive）；
    6. 周月报催办（mr_urge）。
    """
    dept_roles_me = _my_dept_roles(name)
    is_pure_sys_admin = (_is_admin(name) or _is_sup_admin(name)) and not (
        _is_inspector(name)
        or _is_principal(name)
        or dept_roles_me
        or _my_leader_depts(name)
        or _my_supervisor_depts(name)
    )
    if is_pure_sys_admin:
        return []

    member_depts = _user_member_depts(name)
    todos: list[dict] = []

    with engine.connect() as conn:
        dept_names = {
            r.id: r.name
            for r in conn.execute(text("SELECT id, name FROM departments")).all()
        }

        # 1. 1.2 派单指派 & 方案填报
        pending_lines = conn.execute(
            text(
                "SELECT d.*, t.code, t.title, t.category_id, t.stage"
                " FROM sup_task_depts d"
                " JOIN sup_tasks t ON t.id = d.task_id"
                " WHERE t.stage = 'pending_accept'"
                " AND d.line_status IN ('pending_assign', 'pending_plan')"
                " ORDER BY d.id DESC"
            )
        ).mappings().all()
        for l in pending_lines:
            dnm = dept_names.get(l["dept_id"], "")
            if l["line_status"] == "pending_assign":
                if name in (l.get("dept_head"), l.get("dept_admin")) or l["dept_id"] in dept_roles_me:
                    todos.append(
                        {
                            "kind": "branch_assign",
                            "task_id": l["task_id"],
                            "code": l["code"],
                            "title": l["title"],
                            "category_id": l["category_id"],
                            "dept_id": l["dept_id"],
                            "dept_name": dnm,
                            "branch_kind": l["kind"],
                        }
                    )
            elif l["line_status"] == "pending_plan":
                if l.get("executor") == name:
                    todos.append(
                        {
                            "kind": "branch_plan",
                            "task_id": l["task_id"],
                            "code": l["code"],
                            "title": l["title"],
                            "category_id": l["category_id"],
                            "dept_id": l["dept_id"],
                            "dept_name": dnm,
                            "branch_kind": l["kind"],
                            "deadline": l["deadline"] or "",
                        }
                    )

        # 2. 2.1 定时周期填报（仅限 active 支线的 open 填报单）
        open_reps = conn.execute(
            text(
                "SELECT r.*, t.code, t.title, t.category_id, d.kind AS branch_kind, d.executor"
                " FROM sup_reports r"
                " JOIN sup_tasks t ON t.id = r.task_id"
                " JOIN sup_task_depts d ON d.task_id = r.task_id AND d.dept_id = r.dept_id"
                " WHERE r.status = 'open' AND t.stage = 'active' AND d.line_status = 'active'"
                " ORDER BY r.id DESC"
            )
        ).mappings().all()
        for rp in open_reps:
            if rp["executor"] == name or (not rp["executor"] and rp["dept_id"] in member_depts):
                todos.append(
                    {
                        "kind": "report_fill",
                        "task_id": rp["task_id"],
                        "code": rp["code"],
                        "title": rp["title"],
                        "category_id": rp["category_id"],
                        "report_id": rp["id"],
                        "period_end": rp["period_end"],
                        "late": bool(rp["late"]),
                        "dept_id": rp["dept_id"],
                        "dept_name": dept_names.get(rp["dept_id"], ""),
                        "branch_kind": rp["branch_kind"],
                    }
                )

        # 3. 各阶段轮到本人审批的节点
        active_steps = conn.execute(
            text(
                "SELECT s.*, t.code, t.title, t.category_id,"
                " d.kind AS branch_kind"
                " FROM sup_steps s"
                " JOIN sup_tasks t ON t.id = s.task_id"
                " LEFT JOIN sup_task_depts d ON d.task_id = s.task_id AND d.dept_id = s.dept_id"
                " WHERE s.approver = :u AND s.status = 'active' AND s.kind = 'approve'"
                " ORDER BY s.id DESC"
            ),
            {"u": name},
        ).mappings().all()
        stage_to_kind = {
            "accept": "accept_approve",
            "report": "report_approve",
            "completion": "completion_approve",
            "change": "change_approve",
            "assess": "assess_approve",
        }
        for s in active_steps:
            has_later = False
            if s["stage"] == "completion":
                has_later = bool(
                    conn.execute(
                        text(
                            "SELECT 1 FROM sup_steps"
                            " WHERE task_id = :t AND stage = 'completion'"
                            " AND round = :r AND step_no > :n"
                            " AND status = 'pending' LIMIT 1"
                        ),
                        {"t": s["task_id"], "r": s["round"], "n": s["step_no"]},
                    ).first()
                )
            todos.append(
                {
                    "kind": stage_to_kind.get(s["stage"], "report_approve"),
                    "task_id": s["task_id"],
                    "code": s["code"],
                    "title": s["title"],
                    "category_id": s["category_id"],
                    "step_id": s["id"],
                    "stage": s["stage"],
                    "step_group": s["step_group"],
                    "role": s["role"],
                    "dept_id": s["dept_id"],
                    "dept_name": dept_names.get(s["dept_id"], "") if s["dept_id"] else "全单汇总",
                    "branch_kind": s["branch_kind"] or "resp",
                    "score_required": bool(s["stage"] == "completion" and not has_later),
                }
            )

        # 4. 领导最新要求双推待知晓
        unacked_dirs = conn.execute(
            text(
                "SELECT d.id AS directive_id, d.task_id, d.author, d.role AS author_role,"
                " d.text, d.created_at, dt.target_role, t.code, t.title, t.category_id"
                " FROM sup_directive_targets dt"
                " JOIN sup_directives d ON d.id = dt.directive_id"
                " JOIN sup_tasks t ON t.id = d.task_id"
                " WHERE dt.username = :u AND dt.acked_at IS NULL"
                " ORDER BY d.id DESC"
            ),
            {"u": name},
        ).mappings().all()
        for ud in unacked_dirs:
            b_kind = conn.execute(
                text(
                    "SELECT kind FROM sup_task_depts"
                    " WHERE task_id = :t AND executor = :u LIMIT 1"
                ),
                {"t": ud["task_id"], "u": name},
            ).scalar()
            todos.append(
                {
                    "kind": "directive",
                    "task_id": ud["task_id"],
                    "code": ud["code"],
                    "title": ud["title"],
                    "category_id": ud["category_id"],
                    "directive_id": ud["directive_id"],
                    "author": ud["author"],
                    "text": ud["text"],
                    "note": ud["text"],
                    "target_role": ud["target_role"],
                    "branch_kind": b_kind or "resp",
                }
            )

        # 5. 周月报催办提醒
        urged = conn.execute(
            text(
                "SELECT m.id, i.month, m.status, m.dept_id, d.name AS dept_name"
                " FROM sup_mreports m"
                " JOIN sup_mreport_issues i ON i.id = m.issue_id"
                " JOIN departments d ON d.id = m.dept_id"
                " JOIN dept_roles r ON r.dept_id = m.dept_id"
                " AND r.role IN ('head', 'admin') AND r.username = :u"
                " WHERE m.urged_at IS NOT NULL AND m.status IN ('draft', 'editing', 'rejected')"
                " ORDER BY m.id DESC"
            ),
            {"u": name},
        ).mappings().all()
        for m in urged:
            todos.append(
                {
                    "kind": "mr_urge",
                    "task_id": None,
                    "mreport_id": m["id"],
                    "report_id": m["id"],
                    "month": m["month"],
                    "dept_id": m["dept_id"],
                    "dept_name": m["dept_name"],
                    "branch_kind": "resp",
                }
            )

        for td in todos:
            if "branch_label" not in td and td.get("branch_kind"):
                td["branch_label"] = "配合" if td["branch_kind"] == "coop" else "主办"

    return todos


def sup_todos(request: Request):
    name, err = _require_user(request)
    if err:
        return err
    return {"todos": _my_todos(name)}


# ==================== 1.1 文档/Excel 台账上传解析与幂等回导确认 ====================


def _extract_structured_sheet_candidates(
    sheets: list[dict], org_depts: list[dict]
) -> list[dict]:
    """当上传的是标准督办台账 Excel（如平台导出的台账回导）时，按精确列名提取行数据（绝不编造默认部门或默认日期）。"""
    cands: list[dict] = []
    for sh in sheets or []:
        headers = [str(h or "").strip() for h in (sh.get("headers") or [])]
        if not headers:
            continue

        def _col(*keys) -> int:
            return next(
                (i for i, h in enumerate(headers) if any(k == h or k in h for k in keys)),
                -1,
            )

        idx_code = _col("任务编号")
        idx_title = _col("任务内容", "工作事项", "重点任务", "督办事项", "落地举措")
        if idx_title < 0:
            continue
        idx_l1 = _col("Ⅰ级分类", "一级分类", "I级分类")
        idx_l2 = _col("Ⅱ级分类", "二级分类", "II级分类")
        idx_l3 = _col("Ⅲ级分类", "三级分类", "III级分类")
        idx_resp = _col("责任部门", "主办部门", "牵头部门")
        idx_coop = _col("配合部门", "协办部门")
        idx_assign = _col("交办时间", "下达时间", "印发日期")
        idx_dl = _col("完成时限", "截止日期", "计划完成时间")
        idx_rm = _col("备注")
        idx_inc = _col("是否纳入督办", "纳入督办")

        for row in sh.get("rows") or []:
            def _val(idx: int) -> str:
                return str(row[idx] if 0 <= idx < len(row) and row[idx] is not None else "").strip()

            title = _val(idx_title)
            if not title:
                continue
            code_val = _val(idx_code)
            raw_resp = [x for x in re.split(r"[/,，、；;\s]+", _val(idx_resp)) if x]
            # 剔除导出时的状态后缀（如「平台中心(在办)」→「平台中心」）
            clean_resp = [re.sub(r"[（(].*?[)）]$", "", x).strip() for x in raw_resp]
            resp_ids, bad_resp = resolve_dept_names(clean_resp, org_depts)

            raw_coop = [x for x in re.split(r"[/,，、；;\s]+", _val(idx_coop)) if x]
            clean_coop = [re.sub(r"[（(].*?[)）]$", "", x).strip() for x in raw_coop]
            coop_ids, bad_coop = resolve_dept_names(clean_coop, org_depts)

            ad_raw = _val(idx_assign)[:10]
            dl_raw = _val(idx_dl)[:10]
            inc_raw = _val(idx_inc)
            included = False if inc_raw in ("否", "0", "false", "False", "未纳入") else True

            id_to_name = {d["id"]: d["name"] for d in org_depts}
            clean_coop_ids = [d for d in coop_ids if d not in resp_ids]
            l1_v, l2_v, l3_v = _val(idx_l1), _val(idx_l2), _val(idx_l3)
            cands.append(
                {
                    "code": code_val,
                    "title": title,
                    "l1_name": l1_v,
                    "l2_name": l2_v,
                    "l3_name": l3_v,
                    "l1_cat": l1_v,
                    "l2_cat": l2_v,
                    "l3_cat": l3_v,
                    "resp_dept_ids": resp_ids,
                    "coop_dept_ids": clean_coop_ids,
                    "dept_names": [id_to_name[d] for d in resp_ids if d in id_to_name],
                    "assist_names": [id_to_name[d] for d in clean_coop_ids if d in id_to_name],
                    "unresolved_resp_depts": bad_resp,
                    "unresolved_coop_depts": bad_coop,
                    "assign_date": ad_raw if _safe_date(ad_raw) else "",
                    "deadline": dl_raw if _safe_date(dl_raw) else "",
                    "included": included,
                    "remark": _val(idx_rm),
                }
            )
    return cands


async def sup_import_create(request: Request):
    """上传周月会纪要（Word/PDF）、领导批示件或重点任务台账（Excel）。"""
    actor, err = _require_inspector(request)
    if err:
        return err
    form = await request.form()
    f = form.get("file")
    try:
        cat_id = int(form.get("category_id"))
    except (TypeError, ValueError):
        return JSONResponse({"error": "请选择导入目标任务类别"}, status_code=400)
    if f is None or not getattr(f, "filename", ""):
        return JSONResponse({"error": "请上传文件"}, status_code=400)

    data = await f.read()
    fname = f.filename
    if is_doc_name(fname):
        kind, source = "doc", "upload"
    elif fname.lower().endswith((".xlsx", ".xlsm")):
        kind, source = "sheet", "sheet"
    else:
        return JSONResponse(
            {"error": "不支持的文件格式，请上传 .docx / .pdf 纪要批示件或 .xlsx 台账"},
            status_code=400,
        )

    org = _org_map()
    with engine.connect() as conn:
        cat = get_category_row(conn, cat_id)
    if not cat or not cat["enabled"]:
        return JSONResponse({"error": "任务类别不存在或已停用"}, status_code=400)
    if source not in (cat["config"].get("sources") or ["upload", "sheet", "manual"]):
        return JSONResponse({"error": f"当前任务类别未开启 {source} 导入通道"}, status_code=403)

    auto_cands: list[dict] = []
    if kind == "doc":
        try:
            text_body = extract_text(fname, data)
        except NoTextExtracted:
            return JSONResponse(
                {"error": "未能从文件中提取出有效文本内容（可能为纯图片或扫描件），请上传含可提取文字的 Word/PDF 文档"},
                status_code=422,
            )
        except Exception as exc:
            return JSONResponse(
                {"error": f"文档解析失败：{exc}"},
                status_code=400,
            )
        normalized = {"kind": "doc", "text": text_body}
    else:
        try:
            sheets = normalize_xlsx(data)
        except Exception as exc:
            return JSONResponse({"error": f"Excel 表格读取失败：{exc}"}, status_code=400)
        if not sheets:
            return JSONResponse({"error": "Excel 文件中未发现有效数据表"}, status_code=400)
        normalized = sheets
        auto_cands = _extract_structured_sheet_candidates(sheets, org["departments"])

    init_status = "candidates" if auto_cands else "pending"
    with engine.begin() as conn:
        iid = conn.execute(
            text(
                "INSERT INTO sup_imports (category_id, created_by, filename, normalized, candidates, status, created_at)"
                " VALUES (:c, :u, :f, :n, :cand, :st, :now) RETURNING id"
            ),
            {
                "c": cat_id,
                "u": actor,
                "f": fname,
                "n": json.dumps(normalized, ensure_ascii=False),
                "cand": json.dumps(auto_cands, ensure_ascii=False) if auto_cands else None,
                "st": init_status,
                "now": _now_iso(),
            },
        ).scalar()

    out = {
        "id": iid,
        "kind": kind,
        "status": init_status,
        "candidates": auto_cands,
    }
    if kind == "doc":
        out["text"] = normalized["text"]
    else:
        out["sheets"] = normalized
    return JSONResponse(out, status_code=201)


def _get_import(conn, import_id: int, actor: str):
    return conn.execute(
        text("SELECT * FROM sup_imports WHERE id = :i AND created_by = :u"),
        {"i": import_id, "u": actor},
    ).mappings().first()


def sup_import_list(request: Request):
    actor, err = _require_inspector(request)
    if err:
        return err
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, category_id, filename, status, created_at"
                " FROM sup_imports WHERE created_by = :u ORDER BY id DESC"
            ),
            {"u": actor},
        ).mappings().all()
    return {"imports": [dict(r) for r in rows]}


def sup_import_detail(import_id: int, request: Request):
    actor, err = _require_inspector(request)
    if err:
        return err
    with engine.connect() as conn:
        r = _get_import(conn, import_id, actor)
        if not r:
            return JSONResponse({"error": "导入记录不存在"}, status_code=404)
        cat = get_category_row(conn, r["category_id"])
        dict_rows = get_l1_l2_dict_rows(conn)
    norm = json.loads(r["normalized"])
    return {
        "id": r["id"],
        "category_id": r["category_id"],
        "filename": r["filename"],
        "status": r["status"],
        "kind": "doc" if isinstance(norm, dict) else "sheet",
        "normalized": norm,
        "candidates": _jload_list(r["candidates"]),
        "custom_fields": (cat or {}).get("config", {}).get("custom_fields", []),
        "dict_items": dict_rows,
        "created_at": r["created_at"],
    }


async def sup_import_candidates(import_id: int, request: Request):
    """专责在页面核对/编辑候选条目后保存候选清单。"""
    actor, err = _require_inspector(request)
    if err:
        return err
    body = await request.json()
    cands = body.get("candidates")
    if not isinstance(cands, list) or not all(isinstance(c, dict) for c in cands):
        return JSONResponse({"error": "candidates 必须为对象数组"}, status_code=400)
    with engine.begin() as conn:
        r = _get_import(conn, import_id, actor)
        if not r:
            return JSONResponse({"error": "导入记录不存在"}, status_code=404)
        if r["status"] not in ("pending", "candidates"):
            return JSONResponse({"error": f"当前导入批次已 {r['status']}"}, status_code=409)
        conn.execute(
            text("UPDATE sup_imports SET candidates = :c, status = 'candidates' WHERE id = :i"),
            {"c": json.dumps(cands, ensure_ascii=False), "i": import_id},
        )
    return {"ok": True, "count": len(cands)}


async def sup_import_confirm(import_id: int, request: Request):
    """1.1 专责核对确认发布候选表（支持带固定 code 幂等原地更新，无 code 自动分配新固定编号并进入 1.2）。"""
    actor, err = _require_inspector(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}

    org = _org_map()
    depts_by_id = {d["id"]: d for d in org["departments"]}

    with engine.begin() as conn:
        r = _get_import(conn, import_id, actor)
        if not r:
            return JSONResponse({"error": "导入记录不存在"}, status_code=404)
        if r["status"] == "confirmed":
            return JSONResponse({"error": "该导入批次已确认入库，请勿重复操作"}, status_code=409)
        if r["status"] == "discarded":
            return JSONResponse({"error": "该导入批次已放弃"}, status_code=409)

        cands = body.get("candidates") if isinstance(body.get("candidates"), list) else _jload_list(r["candidates"])
        if not cands:
            return JSONResponse({"error": "候选清单为空，无法发布"}, status_code=400)

        cat = get_category_row(conn, r["category_id"])
        if not cat:
            return JSONResponse({"error": "目标任务类别不存在"}, status_code=404)

        results = []
        for idx, cand in enumerate(cands, start=1):
            resp_ids = list(cand.get("resp_dept_ids") or [])
            if not resp_ids and cand.get("dept_names"):
                r_ids, bad = resolve_dept_names(cand.get("dept_names") or [], org["departments"])
                if bad:
                    return JSONResponse(
                        {"error": f"第 {idx} 条候选存在未识别部门：{'、'.join(bad)}"},
                        status_code=400,
                    )
                resp_ids = r_ids

            coop_ids = list(cand.get("coop_dept_ids") or [])
            if not coop_ids and cand.get("assist_names"):
                c_ids, bad = resolve_dept_names(cand.get("assist_names") or [], org["departments"])
                if bad:
                    return JSONResponse(
                        {"error": f"第 {idx} 条候选存在未识别配合部门：{'、'.join(bad)}"},
                        status_code=400,
                    )
                coop_ids = c_ids

            payload = {
                "title": cand.get("title"),
                "l1_name": cand.get("l1_name") or cand.get("l1_cat") or "",
                "l2_name": cand.get("l2_name") or cand.get("l2_cat") or "",
                "l3_name": cand.get("l3_name") or cand.get("l3_cat") or "",
                "classify": cand.get("classify"),
                "assign_date": cand.get("assign_date", ""),
                "deadline": cand.get("deadline", ""),
                "dept_ids": resp_ids,
                "resp_depts": cand.get("resp_depts") or cand.get("resp_branches"),
                "coop_dept_ids": coop_ids,
                "coop_depts": cand.get("coop_depts") or cand.get("coop_branches"),
                "issue_leaders": cand.get("issue_leaders") or body.get("issue_leaders") or [],
                "included": cand.get("included", True),
                "remark": cand.get("remark", ""),
                "extra": cand.get("extra") or {},
            }
            rec, err_msg = create_or_update_task_record(
                conn,
                actor=actor,
                cat=cat,
                depts_by_id=depts_by_id,
                principal_user=org.get("principal"),
                payload=payload,
                existing_code=str(cand.get("code") or "").strip() or None,
            )
            if err_msg:
                return JSONResponse(
                    {"error": f"第 {idx} 条（{str(cand.get('title') or '')[:24]}）：{err_msg}"},
                    status_code=400,
                )
            results.append(
                {
                    "id": rec["id"],
                    "code": rec["code"],
                    "seq_no": rec["seq_no"],
                    "title": str(cand.get("title") or "").strip(),
                    "updated": rec["updated"],
                }
            )

        conn.execute(
            text(
                "UPDATE sup_imports SET candidates = :c, status = 'confirmed' WHERE id = :i"
            ),
            {"c": json.dumps(cands, ensure_ascii=False), "i": import_id},
        )
    return {
        "ok": True,
        "created": [x for x in results if not x["updated"]],
        "updated": [x for x in results if x["updated"]],
        "items": results,
    }


def sup_import_discard(import_id: int, request: Request):
    actor, err = _require_inspector(request)
    if err:
        return err
    with engine.begin() as conn:
        r = _get_import(conn, import_id, actor)
        if not r:
            return JSONResponse({"error": "导入记录不存在"}, status_code=404)
        if r["status"] == "confirmed":
            return JSONResponse({"error": "已确认入库的批次不可放弃"}, status_code=409)
        conn.execute(
            text("UPDATE sup_imports SET status = 'discarded' WHERE id = :i"),
            {"i": import_id},
        )
    return {"ok": True}
