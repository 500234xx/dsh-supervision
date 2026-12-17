"""组织通讯录排序、重复部门原子合并、重复账号迁移与通讯录 Excel 通用解析导入（零硬编码）。"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import re

import sqlalchemy as sa
from fastapi import Request
from fastapi.responses import JSONResponse
from openpyxl import load_workbook
from sqlalchemy import text

from app.auth_org import (
    _cached_has_table,
    _ensure_dept_extra_cols,
    _ensure_sup_members_table,
    _invalidate_dir_cache,
    _mreport_richness_score,
    _read_setting_json_dict,
    _refresh_sup_member_from_tables,
    _require_admin,
)
from app.db import (
    _jload_list,
    _now_iso,
    check_content_length_limit,
    engine,
    read_upload_bounded,
)
from app.xlsx_norm import iter_sheet_rows_bounded

_log = logging.getLogger(__name__)

_LINE_STATUS_RANK: dict[str, int] = {
    "archived": 60,
    "line_completed": 50,
    "active": 40,
    "branch_approved": 35,
    "pending_accept": 30,
    "rejected": 25,
    "pending_plan": 20,
    "pending_assign": 10,
    "returned_inspector": 5,
    "coop_acked": 2,
    "pending_ack": 1,
    "readonly": 0,
}


def _dedup_user_json_list(raw_val, src_u: str, dst_u: str) -> tuple[str, bool]:
    arr = _jload_list(raw_val)
    if not arr or src_u not in arr:
        return (raw_val if isinstance(raw_val, str) else "[]"), False
    out: list[str] = []
    for item in arr:
        v = dst_u if item == src_u else item
        if v and v not in out:
            out.append(v)
    return json.dumps(out, ensure_ascii=False), True


async def admin_merge_dept(dept_id: int, request: Request, body: dict):
    """原子合并重复部门：将 source(dept_id) 名下全部任务/支线/填报/流转/月报/成员/空缺岗位无损迁移至 target_dept_id，
    自动登记 src_name → dst_name 显式别名、重算受影响任务聚合状态并重建受影响未封期协同文档。"""
    actor, err = _require_admin(request)
    if err:
        return err
    if not isinstance(body, dict):
        return JSONResponse({"error": "请求体必须为 JSON 对象"}, status_code=400)
    raw_target = body.get("target_dept_id")
    try:
        target_id = int(raw_target)
    except (TypeError, ValueError):
        return JSONResponse({"error": "请选择合并目标部门"}, status_code=400)
    if target_id == int(dept_id):
        return JSONResponse({"error": "来源部门与目标部门不能相同"}, status_code=400)

    counts = {
        "tasks": 0,
        "branches": 0,
        "branches_deduped": 0,
        "reports": 0,
        "mreports_moved": 0,
        "mreports_merged": 0,
        "members": 0,
        "roles_filled": 0,
    }
    collab_warnings: list[str] = []
    now_iso = _now_iso()

    # 预先拉取所有非封期且已被人工在 Univer 协同修改过的月报内容（避免事务内阻塞网络 IO）
    pulled_collab: dict[int, tuple[dict, list]] = {}
    with engine.connect() as conn_pre:
        if _cached_has_table(conn_pre, "sup_mreports") and _cached_has_table(conn_pre, "sup_mreport_issues"):
            mr_cols_pre = {c["name"] for c in sa.inspect(conn_pre).get_columns("sup_mreports")}
            iss_cols_pre = {c["name"] for c in sa.inspect(conn_pre).get_columns("sup_mreport_issues")}
            if {"collab_id", "collab_rev", "issue_id", "dept_id"} <= mr_cols_pre:
                closed_sel = "i.closed" if "closed" in iss_cols_pre else "FALSE AS closed"
                cand_mrs = conn_pre.execute(
                    text(
                        f"SELECT m.id, m.collab_id, m.collab_rev, {closed_sel}"
                        " FROM sup_mreports m"
                        " LEFT JOIN sup_mreport_issues i ON i.id = m.issue_id"
                        " WHERE m.dept_id IN (:src, :dst)"
                    ),
                    {"src": dept_id, "dst": target_id},
                ).mappings().all()
                to_pull = [
                    (int(r["id"]), str(r.get("collab_id") or "").strip())
                    for r in cand_mrs
                    if str(r.get("collab_id") or "").strip()
                    and int(r.get("collab_rev") or 0) > 1
                    and not bool(r.get("closed"))
                ]
            else:
                to_pull = []
        else:
            to_pull = []

    if to_pull:
        from app.mreport_collab import export_collab_docx
        from app.mreport_docx_tpl import parse_filled_mreport_docx

        for mid, cid in to_pull:
            try:
                docx_bytes, status_code, avail = await asyncio.to_thread(export_collab_docx, cid)
                if avail and docx_bytes:
                    parsed = parse_filled_mreport_docx(docx_bytes)
                    if isinstance(parsed, dict):
                        pulled_collab[mid] = (
                            parsed.get("sections") or {},
                            parsed.get("tables") or [],
                        )
                elif not avail or status_code >= 400:
                    collab_warnings.append(
                        f"月报 #{mid} 协同房 {cid} 在线内容拉取失败（HTTP {status_code or '不可达'}），将基于已落库快照融合"
                    )
            except Exception as exc:
                _log.warning("[org_roster] pull collab %s for mreport %s failed: %s", cid, mid, exc)
                collab_warnings.append(f"月报 #{mid} 协同房拉取异常：{exc}")

    from app.tasks_flow import line_leaders, recompute_task_aggregates

    with engine.begin() as conn:
        src = conn.execute(
            text("SELECT id, name FROM departments WHERE id = :i"),
            {"i": dept_id},
        ).mappings().first()
        dst = conn.execute(
            text("SELECT id, name FROM departments WHERE id = :i"),
            {"i": target_id},
        ).mappings().first()
        if not src:
            return JSONResponse({"error": "来源部门中心不存在"}, status_code=404)
        if not dst:
            return JSONResponse({"error": "目标部门中心不存在"}, status_code=404)

        src_name = str(src["name"] or "").strip()
        dst_name = str(dst["name"] or "").strip()
        insp = sa.inspect(conn)

        def _tbl_cols(tbl: str) -> set[str]:
            if not _cached_has_table(conn, tbl):
                return set()
            return {c["name"] for c in insp.get_columns(tbl)}

        touched_task_ids: set[int] = set()

        # 1. sup_tasks 主归口部门
        if "dept_id" in _tbl_cols("sup_tasks"):
            for tr in conn.execute(
                text("SELECT id FROM sup_tasks WHERE dept_id = :src"),
                {"src": dept_id},
            ).all():
                touched_task_ids.add(int(tr.id))
            r_t = conn.execute(
                text("UPDATE sup_tasks SET dept_id = :dst WHERE dept_id = :src"),
                {"dst": target_id, "src": dept_id},
            )
            counts["tasks"] = int(r_t.rowcount or 0)

        # 2. sup_task_depts 支线（处理同 task_id 重复支线碰撞：按 resp > coop 与更高进度状态保真合并）
        td_cols = _tbl_cols("sup_task_depts")
        if "dept_id" in td_cols:
            src_lines = conn.execute(
                text("SELECT * FROM sup_task_depts WHERE dept_id = :src ORDER BY id"),
                {"src": dept_id},
            ).mappings().all()
            for sl in src_lines:
                touched_task_ids.add(int(sl["task_id"]))
                dup = conn.execute(
                    text("SELECT * FROM sup_task_depts WHERE task_id = :tid AND dept_id = :dst LIMIT 1"),
                    {"tid": sl["task_id"], "dst": target_id},
                ).mappings().first()
                if not dup:
                    conn.execute(
                        text("UPDATE sup_task_depts SET dept_id = :dst WHERE id = :id"),
                        {"dst": target_id, "id": sl["id"]},
                    )
                    counts["branches"] += 1
                else:
                    sl_d = dict(sl)
                    dup_d = dict(dup)
                    upd_sets: list[str] = []
                    upd_params: dict = {"id": dup_d["id"]}
                    sl_is_resp = sl_d.get("kind") == "resp"
                    dup_is_resp = dup_d.get("kind") == "resp"
                    promote_sl = (sl_is_resp and not dup_is_resp) or (
                        sl_is_resp == dup_is_resp
                        and _LINE_STATUS_RANK.get(str(sl_d.get("line_status") or ""), 0)
                        > _LINE_STATUS_RANK.get(str(dup_d.get("line_status") or ""), 0)
                    )
                    if sl_is_resp and not dup_is_resp:
                        upd_sets.append("kind = 'resp'")
                    if promote_sl:
                        for st_col in (
                            "line_status",
                            "status",
                            "report_status",
                            "freq",
                            "feedback_freq",
                            "completed_date",
                            "milestones",
                            "saved_draft",
                            "plan_submitted_at",
                        ):
                            if st_col in td_cols and sl_d.get(st_col) is not None and str(sl_d.get(st_col) or "").strip() != "":
                                upd_sets.append(f"{st_col} = :p_{st_col}")
                                upd_params[f"p_{st_col}"] = sl_d[st_col]
                    for fld in (
                        "executor",
                        "dept_head",
                        "dept_admin",
                        "supervisor_head",
                        "standard",
                        "accept_criteria",
                        "deadline",
                        "progress_note",
                        "score",
                    ):
                        if fld in td_cols:
                            dst_val = str(dup_d.get(fld) or "").strip()
                            src_val = str(sl_d.get(fld) or "").strip()
                            if (not dst_val or (promote_sl and src_val)) and src_val:
                                upd_sets.append(f"{fld} = :v_{fld}")
                                upd_params[f"v_{fld}"] = sl_d[fld]
                    # 正确解析 JSON 数组合并牵头领导与多部门负责人（避免 '[]' 判空恒假）
                    dup_lls = line_leaders(dup_d)
                    sl_lls = line_leaders(sl_d)
                    merged_lls = list(dup_lls)
                    for u in sl_lls:
                        if u not in merged_lls:
                            merged_lls.append(u)
                    if merged_lls != dup_lls:
                        if "lead_leaders" in td_cols:
                            upd_sets.append("lead_leaders = :v_lls")
                            upd_params["v_lls"] = json.dumps(merged_lls, ensure_ascii=False)
                        if "lead_leader" in td_cols:
                            upd_sets.append("lead_leader = :v_ll")
                            upd_params["v_ll"] = merged_lls[0] if merged_lls else ""
                    if "dept_heads" in td_cols:
                        dup_dhs = [str(u).strip() for u in _jload_list(dup_d.get("dept_heads")) if str(u).strip()]
                        if not dup_dhs and str(dup_d.get("dept_head") or "").strip():
                            dup_dhs = [str(dup_d["dept_head"]).strip()]
                        sl_dhs = [str(u).strip() for u in _jload_list(sl_d.get("dept_heads")) if str(u).strip()]
                        if not sl_dhs and str(sl_d.get("dept_head") or "").strip():
                            sl_dhs = [str(sl_d["dept_head"]).strip()]
                        merged_dhs = list(dup_dhs)
                        for u in sl_dhs:
                            if u not in merged_dhs:
                                merged_dhs.append(u)
                        if merged_dhs != dup_dhs:
                            upd_sets.append("dept_heads = :v_dhs")
                            upd_params["v_dhs"] = json.dumps(merged_dhs, ensure_ascii=False)
                            if "dept_head" in td_cols and "dept_head = :v_dept_head" not in upd_sets:
                                upd_sets.append("dept_head = :v_dh0")
                                upd_params["v_dh0"] = merged_dhs[0] if merged_dhs else ""
                    if "progress_pct" in td_cols and sl_d.get("progress_pct") is not None:
                        if dup_d.get("progress_pct") is None or promote_sl:
                            upd_sets.append("progress_pct = :v_pct")
                            upd_params["v_pct"] = sl_d["progress_pct"]
                    if upd_sets:
                        conn.execute(
                            text(f"UPDATE sup_task_depts SET {', '.join(upd_sets)} WHERE id = :id"),
                            upd_params,
                        )
                    conn.execute(text("DELETE FROM sup_task_depts WHERE id = :id"), {"id": sl_d["id"]})
                    counts["branches_deduped"] += 1

        # 3. sup_reports / sup_changes / sup_steps / sup_task_notices / sup_branch_events
        has_steps = "dept_id" in _tbl_cols("sup_steps")
        rep_cols = _tbl_cols("sup_reports")
        if "dept_id" in rep_cols:
            if {"task_id", "period_kind", "period_start", "status"} <= rep_cols:
                open_src_reps = conn.execute(
                    text(
                        "SELECT id, task_id, period_kind, period_start FROM sup_reports"
                        " WHERE dept_id = :src AND status = 'open'"
                    ),
                    {"src": dept_id},
                ).mappings().all()
                for orp in open_src_reps:
                    dup_open = conn.execute(
                        text(
                            "SELECT id FROM sup_reports"
                            " WHERE dept_id = :dst AND task_id = :tid"
                            " AND period_kind = :pk AND period_start = :ps AND status = 'open'"
                            " LIMIT 1"
                        ),
                        {
                            "dst": target_id,
                            "tid": orp["task_id"],
                            "pk": orp["period_kind"],
                            "ps": orp["period_start"],
                        },
                    ).first()
                    if dup_open:
                        conn.execute(
                            text(
                                "UPDATE sup_reports SET status = 'voided', report_status = '已作废'"
                                " WHERE id = :id"
                            ),
                            {"id": orp["id"]},
                        )
                        if has_steps:
                            conn.execute(
                                text(
                                    "UPDATE sup_steps SET status = 'voided'"
                                    " WHERE stage = 'report' AND report_id = :rid"
                                    " AND status IN ('active', 'pending')"
                                ),
                                {"rid": orp["id"]},
                            )
            r_m = conn.execute(
                text("UPDATE sup_reports SET dept_id = :dst WHERE dept_id = :src"),
                {"dst": target_id, "src": dept_id},
            )
            counts["reports"] = int(r_m.rowcount or 0)

        chg_cols = _tbl_cols("sup_changes")
        if "dept_id" in chg_cols:
            if {"task_id", "status"} <= chg_cols:
                flow_src_chgs = conn.execute(
                    text("SELECT id, task_id FROM sup_changes WHERE dept_id = :src AND status = 'flow'"),
                    {"src": dept_id},
                ).mappings().all()
                for fch in flow_src_chgs:
                    dup_flow = conn.execute(
                        text(
                            "SELECT id FROM sup_changes"
                            " WHERE dept_id = :dst AND task_id = :tid AND status = 'flow' LIMIT 1"
                        ),
                        {"dst": target_id, "tid": fch["task_id"]},
                    ).first()
                    if dup_flow:
                        conn.execute(
                            text("UPDATE sup_changes SET status = 'voided' WHERE id = :id"),
                            {"id": fch["id"]},
                        )
                        if has_steps:
                            conn.execute(
                                text(
                                    "UPDATE sup_steps SET status = 'voided'"
                                    " WHERE stage = 'change' AND report_id = :cid"
                                    " AND status IN ('active', 'pending')"
                                ),
                                {"cid": fch["id"]},
                            )
            conn.execute(
                text("UPDATE sup_changes SET dept_id = :dst WHERE dept_id = :src"),
                {"dst": target_id, "src": dept_id},
            )

        for tbl in ("sup_steps", "sup_task_notices"):
            if "dept_id" in _tbl_cols(tbl):
                conn.execute(
                    text(f"UPDATE {tbl} SET dept_id = :dst WHERE dept_id = :src"),
                    {"dst": target_id, "src": dept_id},
                )
        be_cols = _tbl_cols("sup_branch_events")
        if "from_dept_id" in be_cols:
            conn.execute(
                text("UPDATE sup_branch_events SET from_dept_id = :dst WHERE from_dept_id = :src"),
                {"dst": target_id, "src": dept_id},
            )
        if "to_dept_id" in be_cols:
            conn.execute(
                text("UPDATE sup_branch_events SET to_dept_id = :dst WHERE to_dept_id = :src"),
                {"dst": target_id, "src": dept_id},
            )

        # 4. sup_mreports 与 sup_mreport_inputs
        mr_cols = _tbl_cols("sup_mreports")
        mri_cols = _tbl_cols("sup_mreport_inputs")
        refreshed_mr_ids: list[tuple[int, list, dict]] = []
        if "dept_id" in mr_cols:
            src_mrs = conn.execute(
                text("SELECT * FROM sup_mreports WHERE dept_id = :src ORDER BY id"),
                {"src": dept_id},
            ).mappings().all()
            has_issue_id = "issue_id" in mr_cols
            has_dept_name = "dept_name" in mr_cols
            for smr in src_mrs:
                smr_d = dict(smr)
                if has_issue_id and smr_d.get("issue_id") is not None:
                    dmr = conn.execute(
                        text("SELECT * FROM sup_mreports WHERE issue_id = :iid AND dept_id = :dst LIMIT 1"),
                        {"iid": smr_d["issue_id"], "dst": target_id},
                    ).mappings().first()
                elif "month" in mr_cols:
                    dmr = conn.execute(
                        text("SELECT * FROM sup_mreports WHERE month = :mo AND dept_id = :dst LIMIT 1"),
                        {"mo": smr_d["month"], "dst": target_id},
                    ).mappings().first()
                else:
                    dmr = None

                src_pulled_secs, src_pulled_tabs = pulled_collab.get(int(smr_d["id"]), ({}, []))
                src_tables = src_pulled_tabs or _jload_list(smr_d.get("tables"))

                if not dmr:
                    set_dn = ", dept_name = :dnm" if has_dept_name else ""
                    params_mr = {"dst": target_id, "id": smr_d["id"]}
                    if has_dept_name:
                        params_mr["dnm"] = dst_name
                    conn.execute(text(f"UPDATE sup_mreports SET dept_id = :dst{set_dn} WHERE id = :id"), params_mr)
                    if "dept_id" in mri_cols:
                        conn.execute(
                            text("UPDATE sup_mreport_inputs SET dept_id = :dst WHERE mreport_id = :mid"),
                            {"dst": target_id, "mid": smr_d["id"]},
                        )
                    refreshed_mr_ids.append((int(smr_d["id"]), src_tables, src_pulled_secs))
                    counts["mreports_moved"] += 1
                else:
                    dmr_d = dict(dmr)
                    keep_id = int(dmr_d["id"])
                    dst_pulled_secs, dst_pulled_tabs = pulled_collab.get(keep_id, ({}, []))
                    dst_tables = dst_pulled_tabs or _jload_list(dmr_d.get("tables"))
                    src_score = _mreport_richness_score(smr_d)
                    dst_score = _mreport_richness_score(dmr_d)
                    if src_score > dst_score:
                        combined_prev_tables = dst_tables + src_tables
                        merged_pulled_secs = {**dst_pulled_secs, **src_pulled_secs}
                        copy_cols = [
                            c
                            for c in (
                                "sections",
                                "tables",
                                "status",
                                "submitted_by",
                                "submitted_at",
                                "reject_reason",
                                "last_synced_at",
                                "version",
                                "updated_by",
                                "updated_at",
                            )
                            if c in mr_cols
                        ]
                        if copy_cols:
                            set_sql = ", ".join(f"{c} = :{c}" for c in copy_cols)
                            copy_params = {c: smr_d.get(c) for c in copy_cols}
                            copy_params["id"] = keep_id
                            conn.execute(text(f"UPDATE sup_mreports SET {set_sql} WHERE id = :id"), copy_params)
                    else:
                        combined_prev_tables = src_tables + dst_tables
                        merged_pulled_secs = {**src_pulled_secs, **dst_pulled_secs}
                    refreshed_mr_ids.append((keep_id, combined_prev_tables, merged_pulled_secs))
                    if "mreport_id" in mri_cols:
                        if "assignee" in mri_cols:
                            conn.execute(
                                text(
                                    "DELETE FROM sup_mreport_inputs"
                                    " WHERE mreport_id = :sid"
                                    " AND assignee IN ("
                                    "  SELECT assignee FROM sup_mreport_inputs WHERE mreport_id = :kid"
                                    " )"
                                ),
                                {"sid": smr_d["id"], "kid": keep_id},
                            )
                        conn.execute(
                            text(
                                "UPDATE sup_mreport_inputs SET mreport_id = :kid, dept_id = :dst"
                                " WHERE mreport_id = :sid"
                            ),
                            {"kid": keep_id, "dst": target_id, "sid": smr_d["id"]},
                        )
                    conn.execute(text("DELETE FROM sup_mreports WHERE id = :id"), {"id": smr_d["id"]})
                    counts["mreports_merged"] += 1

        # 5. dept_roles 与 head_users 多选负责人并集融合
        dropped_role_users: set[str] = set()
        if "dept_id" in _tbl_cols("dept_roles"):
            from app.auth_org import _get_dept_heads_in_tx, _save_dept_heads_in_tx

            dst_heads = _get_dept_heads_in_tx(conn, target_id)
            src_heads = _get_dept_heads_in_tx(conn, dept_id)
            merged_heads = list(dst_heads)
            for u_h in src_heads:
                if u_h not in merged_heads:
                    merged_heads.append(u_h)
            if merged_heads != dst_heads:
                _save_dept_heads_in_tx(conn, target_id, merged_heads)
                counts["roles_filled"] += len(merged_heads) - len(dst_heads)

            src_roles = conn.execute(
                text("SELECT role, username FROM dept_roles WHERE dept_id = :src"),
                {"src": dept_id},
            ).mappings().all()
            existing_dst_roles = {
                r.role
                for r in conn.execute(
                    text("SELECT role FROM dept_roles WHERE dept_id = :dst"),
                    {"dst": target_id},
                ).all()
            }
            for sr in src_roles:
                u_sr = str(sr["username"] or "").strip()
                if sr["role"] == "head":
                    continue
                if sr["role"] not in existing_dst_roles and u_sr:
                    conn.execute(
                        text("INSERT INTO dept_roles (dept_id, role, username) VALUES (:dst, :r, :u)"),
                        {"dst": target_id, "r": sr["role"], "u": u_sr},
                    )
                    existing_dst_roles.add(sr["role"])
                    counts["roles_filled"] += 1
                elif u_sr:
                    dropped_role_users.add(u_sr)
            conn.execute(text("DELETE FROM dept_roles WHERE dept_id = :src"), {"src": dept_id})

        # 6. user_departments 与 sup_members.dept_tag
        if "dept_id" in _tbl_cols("user_departments"):
            r_ud = conn.execute(
                text("UPDATE user_departments SET dept_id = :dst WHERE dept_id = :src"),
                {"dst": target_id, "src": dept_id},
            )
            counts["members"] = max(counts["members"], int(r_ud.rowcount or 0))
        if "dept_tag" in _tbl_cols("sup_members") and src_name:
            r_sm = conn.execute(
                text("UPDATE sup_members SET dept_tag = :dnm WHERE dept_tag = :snm"),
                {"dnm": dst_name, "snm": src_name},
            )
            counts["members"] = max(counts["members"], int(r_sm.rowcount or 0))
        for u_drop in dropped_role_users:
            _refresh_sup_member_from_tables(conn, u_drop, actor=actor)

        # 7. 下级部门 parent_id 与模板 dept_id
        if "parent_id" in _tbl_cols("departments"):
            conn.execute(
                text("UPDATE departments SET parent_id = :dst WHERE parent_id = :src AND id != :dst"),
                {"dst": target_id, "src": dept_id},
            )
        if "dept_id" in _tbl_cols("sup_mreport_templates"):
            conn.execute(
                text("UPDATE sup_mreport_templates SET dept_id = :dst WHERE dept_id = :src"),
                {"dst": target_id, "src": dept_id},
            )

        # 8. 自动登记 src_name -> dst_name 显式别名，并重写已有指向 src_name 的旧别名
        if _cached_has_table(conn, "sup_settings") and src_name and dst_name:
            cur_abbrev = _read_setting_json_dict(conn, "dept_abbrev_map")
            next_abbrev = {
                k: (dst_name if v == src_name else v)
                for k, v in cur_abbrev.items()
                if k != dst_name
            }
            next_abbrev[src_name] = dst_name
            cur_short = _read_setting_json_dict(conn, "dept_short_map")
            cur_short.pop(src_name, None)
            for sk, sval in (("dept_abbrev_map", next_abbrev), ("dept_short_map", cur_short)):
                conn.execute(
                    text(
                        "INSERT INTO sup_settings (key, value, updated_by, updated_at)"
                        " VALUES (:k, :v, :u, :now)"
                        " ON CONFLICT (key) DO UPDATE SET"
                        " value = EXCLUDED.value, updated_by = EXCLUDED.updated_by,"
                        " updated_at = :now"
                    ),
                    {
                        "k": sk,
                        "v": json.dumps(sval, ensure_ascii=False),
                        "u": actor,
                        "now": now_iso,
                    },
                )

        # 9. 确保目标部门启用、删除来源部门、重算受影响任务聚合
        conn.execute(text("UPDATE departments SET enabled = true WHERE id = :dst"), {"dst": target_id})
        conn.execute(text("DELETE FROM departments WHERE id = :src"), {"src": dept_id})
        for tid in sorted(touched_task_ids):
            recompute_task_aggregates(conn, tid, preserve_task_deadline=True)

        # 10. 按合并后全量任务重建全部未封期受影响月报附表与导语，并统一清空 collab_id 以便下次打开自动重建全量 Univer 协同文档
        if refreshed_mr_ids and _cached_has_table(conn, "sup_mreport_issues"):
            from app.mreports import (
                _default_tpl_for_period_type,
                _jload_dict,
                _mr_fill_tables,
                _mr_guard_stats,
                _mr_stats_sentence,
                _mr_template_cfg,
                normalize_period_type,
            )

            iss_cols = _tbl_cols("sup_mreport_issues")
            for keep_id, prev_tabs, pulled_secs in refreshed_mr_ids:
                kept = conn.execute(
                    text("SELECT * FROM sup_mreports WHERE id = :id"),
                    {"id": keep_id},
                ).mappings().first()
                if not kept:
                    continue
                iss = None
                if "issue_id" in mr_cols and kept.get("issue_id") is not None:
                    iss = conn.execute(
                        text("SELECT * FROM sup_mreport_issues WHERE id = :iid"),
                        {"iid": kept["issue_id"]},
                    ).mappings().first()
                if iss and "closed" in iss_cols and bool(iss.get("closed")):
                    continue
                mo = str((iss or {}).get("month") or kept.get("month") or "")
                pt = normalize_period_type((iss or {}).get("period_type"), mo)
                cfg = _mr_template_cfg(conn, (iss or {}).get("template_id"), period_type=pt)
                sf = str((iss or {}).get("stats_from") or "")
                st = str((iss or {}).get("stats_to") or "")
                rebuilt_tables = _mr_fill_tables(
                    conn,
                    cfg,
                    target_id,
                    mo,
                    dst_name,
                    prev_tables=prev_tabs,
                    period_type=pt,
                    preserve_empty_saved=(str(kept.get("status") or "") != "draft"),
                    stats_from=sf,
                    stats_to=st,
                )
                stats_txt = _mr_stats_sentence(conn, target_id, mo, period_type=pt, stats_from=sf, stats_to=st)
                secs_order = cfg.get("sections") or _default_tpl_for_period_type(pt)["sections"]
                base_secs = _jload_dict(kept.get("sections"))
                if pulled_secs:
                    for sk_p, sv_p in pulled_secs.items():
                        if str(sv_p or "").strip():
                            base_secs[sk_p] = sv_p
                rebuilt_secs = _mr_guard_stats(
                    base_secs,
                    stats_txt,
                    secs_order[0] if secs_order else None,
                )
                upd_parts: list[str] = []
                upd_p: dict = {"id": keep_id}
                if "tables" in mr_cols:
                    upd_parts.append("tables = :tabs")
                    upd_p["tabs"] = json.dumps(rebuilt_tables, ensure_ascii=False)
                if "sections" in mr_cols:
                    upd_parts.append("sections = :secs")
                    upd_p["secs"] = json.dumps(rebuilt_secs, ensure_ascii=False)
                if "collab_id" in mr_cols:
                    upd_parts.append("collab_id = ''")
                    if "collab_rev" in mr_cols:
                        upd_parts.append("collab_rev = 0")
                if upd_parts:
                    conn.execute(
                        text(f"UPDATE sup_mreports SET {', '.join(upd_parts)} WHERE id = :id"),
                        upd_p,
                    )

    _invalidate_dir_cache()
    return {
        "ok": True,
        "source_id": dept_id,
        "source_name": src_name,
        "target_id": target_id,
        "target_name": dst_name,
        "alias_registered": f"{src_name} → {dst_name}",
        "merged": counts,
        "warnings": collab_warnings,
    }


def _merge_member_in_tx(conn, src_u: str, dst_u: str, *, actor: str, now_iso: str) -> dict:
    """在单事务内将督办库中所有指向 src_u（旧测试号/重名号）的任务、审批、填报、角色与成员配置无损迁移至 dst_u。"""
    insp = sa.inspect(conn)

    def _tbl_cols(tbl: str) -> set[str]:
        if not _cached_has_table(conn, tbl):
            return set()
        return {c["name"] for c in insp.get_columns(tbl)}

    summary = {
        "tasks": 0,
        "branches": 0,
        "steps": 0,
        "reports": 0,
        "roles_moved": 0,
    }
    touched_tasks: set[int] = set()

    # 1. sup_tasks
    t_cols = _tbl_cols("sup_tasks")
    if t_cols:
        for col in ("created_by", "issue_leader", "lead_leader", "executor", "dept_head"):
            if col in t_cols:
                for r in conn.execute(text(f"SELECT id FROM sup_tasks WHERE {col} = :s"), {"s": src_u}).all():
                    touched_tasks.add(int(r.id))
                res = conn.execute(
                    text(f"UPDATE sup_tasks SET {col} = :d WHERE {col} = :s"),
                    {"d": dst_u, "s": src_u},
                )
                summary["tasks"] += int(res.rowcount or 0)
        for jcol in ("issue_leaders", "lead_leaders"):
            if jcol in t_cols:
                rows_j = conn.execute(
                    text(f"SELECT id, {jcol} AS val FROM sup_tasks WHERE {jcol} LIKE :pat"),
                    {"pat": f"%{src_u}%"},
                ).mappings().all()
                for rj in rows_j:
                    nv, changed = _dedup_user_json_list(rj["val"], src_u, dst_u)
                    if changed:
                        touched_tasks.add(int(rj["id"]))
                        conn.execute(
                            text(f"UPDATE sup_tasks SET {jcol} = :v WHERE id = :id"),
                            {"v": nv, "id": rj["id"]},
                        )
                        summary["tasks"] += 1

    # 2. sup_task_depts
    td_cols = _tbl_cols("sup_task_depts")
    if td_cols:
        for col in ("executor", "dept_head", "dept_admin", "supervisor_head", "lead_leader", "acked_by", "coop_note_by"):
            if col in td_cols:
                for r in conn.execute(
                    text(f"SELECT task_id FROM sup_task_depts WHERE {col} = :s"), {"s": src_u}
                ).all():
                    touched_tasks.add(int(r.task_id))
                res = conn.execute(
                    text(f"UPDATE sup_task_depts SET {col} = :d WHERE {col} = :s"),
                    {"d": dst_u, "s": src_u},
                )
                summary["branches"] += int(res.rowcount or 0)
        for jcol in ("lead_leaders", "dept_heads"):
            if jcol in td_cols:
                rows_j = conn.execute(
                    text(f"SELECT id, task_id, {jcol} AS val FROM sup_task_depts WHERE {jcol} LIKE :pat"),
                    {"pat": f"%{src_u}%"},
                ).mappings().all()
                for rj in rows_j:
                    nv, changed = _dedup_user_json_list(rj["val"], src_u, dst_u)
                    if changed:
                        touched_tasks.add(int(rj["task_id"]))
                        conn.execute(
                            text(f"UPDATE sup_task_depts SET {jcol} = :v WHERE id = :id"),
                            {"v": nv, "id": rj["id"]},
                        )
                        summary["branches"] += 1

    # 3. sup_steps（若同一审批节点已有 dst_u 的在途步，避免重复激活两步）
    st_cols = _tbl_cols("sup_steps")
    if "approver" in st_cols:
        src_steps = conn.execute(
            text(
                "SELECT id, task_id, stage, step_group, report_id, dept_id, round, status"
                " FROM sup_steps WHERE approver = :s"
            ),
            {"s": src_u},
        ).mappings().all()
        for ss in src_steps:
            touched_tasks.add(int(ss["task_id"]))
            if ss["status"] in ("active", "pending"):
                dup_st = conn.execute(
                    text(
                        "SELECT id FROM sup_steps"
                        " WHERE task_id = :t AND stage = :st AND step_group = :sg"
                        " AND (report_id = :rid OR (report_id IS NULL AND :rid IS NULL))"
                        " AND (dept_id = :d OR (dept_id IS NULL AND :d IS NULL))"
                        " AND round = :rnd AND approver = :dst AND status IN ('active', 'pending')"
                        " LIMIT 1"
                    ),
                    {
                        "t": ss["task_id"],
                        "st": ss["stage"],
                        "sg": ss["step_group"],
                        "rid": ss["report_id"],
                        "d": ss["dept_id"],
                        "rnd": ss["round"],
                        "dst": dst_u,
                    },
                ).first()
                if dup_st:
                    conn.execute(
                        text("UPDATE sup_steps SET status = 'voided' WHERE id = :id"),
                        {"id": ss["id"]},
                    )
                    continue
            conn.execute(
                text("UPDATE sup_steps SET approver = :d WHERE id = :id"),
                {"d": dst_u, "id": ss["id"]},
            )
            summary["steps"] += 1
    if "acted_by" in st_cols:
        conn.execute(
            text("UPDATE sup_steps SET acted_by = :d WHERE acted_by = :s"),
            {"d": dst_u, "s": src_u},
        )

    # 4. 其余业务流转记录表（核对全库真实表名与列名）
    for tbl, cols in (
        ("sup_reports", ("submitted_by",)),
        ("sup_changes", ("submitted_by", "requested_by", "decided_by")),
        ("sup_directives", ("author",)),
        ("sup_leader_reports", ("author", "replied_by")),
        ("sup_task_notices", ("target_username", "actor")),
        ("sup_assessments", ("created_by",)),
        ("sup_branch_events", ("actor",)),
        ("sup_mreports", ("editor", "updated_by", "submitted_by", "approved_by", "locked_by")),
        ("sup_imports", ("created_by",)),
        ("sup_ledger_revisions", ("created_by", "rolled_back_by")),
        ("sup_attachments", ("uploaded_by",)),
    ):
        existing_c = _tbl_cols(tbl)
        for col in cols:
            if col in existing_c:
                res = conn.execute(
                    text(f"UPDATE {tbl} SET {col} = :d WHERE {col} = :s"),
                    {"d": dst_u, "s": src_u},
                )
                if tbl == "sup_reports":
                    summary["reports"] += int(res.rowcount or 0)

    if "target_leaders" in _tbl_cols("sup_leader_reports"):
        for lrr in conn.execute(
            text("SELECT id, target_leaders FROM sup_leader_reports WHERE target_leaders LIKE :pat"),
            {"pat": f"%{src_u}%"},
        ).mappings().all():
            nv, changed = _dedup_user_json_list(lrr["target_leaders"], src_u, dst_u)
            if changed:
                conn.execute(
                    text("UPDATE sup_leader_reports SET target_leaders = :v WHERE id = :id"),
                    {"v": nv, "id": lrr["id"]},
                )

    # 唯一键表去重迁移：sup_directive_targets / sup_mreport_inputs
    if {"directive_id", "username"} <= _tbl_cols("sup_directive_targets"):
        conn.execute(
            text(
                "DELETE FROM sup_directive_targets WHERE username = :s"
                " AND directive_id IN (SELECT directive_id FROM sup_directive_targets WHERE username = :d)"
            ),
            {"s": src_u, "d": dst_u},
        )
        conn.execute(
            text("UPDATE sup_directive_targets SET username = :d WHERE username = :s"),
            {"d": dst_u, "s": src_u},
        )
    if {"mreport_id", "assignee"} <= _tbl_cols("sup_mreport_inputs"):
        conn.execute(
            text(
                "DELETE FROM sup_mreport_inputs WHERE assignee = :s"
                " AND mreport_id IN (SELECT mreport_id FROM sup_mreport_inputs WHERE assignee = :d)"
            ),
            {"s": src_u, "d": dst_u},
        )
        conn.execute(
            text("UPDATE sup_mreport_inputs SET assignee = :d WHERE assignee = :s"),
            {"d": dst_u, "s": src_u},
        )

    # 5. departments.head_users / dept_roles / platform_roles / user_departments
    d_cols_m = _tbl_cols("departments")
    if "head_users" in d_cols_m:
        for dr_hu in conn.execute(
            text("SELECT id, head_users FROM departments WHERE head_users LIKE :pat"),
            {"pat": f"%{src_u}%"},
        ).mappings().all():
            nv, changed = _dedup_user_json_list(dr_hu["head_users"], src_u, dst_u)
            if changed:
                conn.execute(
                    text("UPDATE departments SET head_users = :v WHERE id = :id"),
                    {"v": nv, "id": dr_hu["id"]},
                )
                summary["roles_moved"] += 1
    if "username" in _tbl_cols("dept_roles"):
        src_dr = conn.execute(
            text("SELECT dept_id, role FROM dept_roles WHERE username = :s"),
            {"s": src_u},
        ).all()
        for r in src_dr:
            conn.execute(
                text(
                    "UPDATE dept_roles SET username = :d WHERE dept_id = :did AND role = :role AND username = :s"
                ),
                {"d": dst_u, "did": r.dept_id, "role": r.role, "s": src_u},
            )
            summary["roles_moved"] += 1
    if "username" in _tbl_cols("platform_roles"):
        src_pr = conn.execute(
            text("SELECT role FROM platform_roles WHERE username = :s"),
            {"s": src_u},
        ).all()
        for r in src_pr:
            conn.execute(
                text(
                    "INSERT INTO platform_roles (role, username) VALUES (:role, :d)"
                    " ON CONFLICT (role, username) DO NOTHING"
                ),
                {"role": r.role, "d": dst_u},
            )
            summary["roles_moved"] += 1
        conn.execute(text("DELETE FROM platform_roles WHERE username = :s"), {"s": src_u})
    if "username" in _tbl_cols("user_departments"):
        src_ud = conn.execute(
            text("SELECT dept_id FROM user_departments WHERE username = :s LIMIT 1"),
            {"s": src_u},
        ).scalar()
        dst_ud = conn.execute(
            text("SELECT dept_id FROM user_departments WHERE username = :d LIMIT 1"),
            {"d": dst_u},
        ).scalar()
        if src_ud and not dst_ud:
            conn.execute(
                text("INSERT INTO user_departments (username, dept_id) VALUES (:d, :did)"),
                {"d": dst_u, "did": int(src_ud)},
            )
        conn.execute(text("DELETE FROM user_departments WHERE username = :s"), {"s": src_u})

    # 6. sup_members 融合（保留 dst_u 归口与排序，并集非冲突角色与 crv，清空并移除 src_u）
    _ensure_sup_members_table(conn)
    sm_src = conn.execute(
        text("SELECT * FROM sup_members WHERE username = :s"), {"s": src_u}
    ).mappings().first()
    sm_dst = conn.execute(
        text("SELECT * FROM sup_members WHERE username = :d"), {"d": dst_u}
    ).mappings().first()
    if sm_src:
        dst_roles = _jload_list(sm_dst["roles"]) if sm_dst else []
        src_roles = _jload_list(sm_src["roles"])
        merged_roles = list(dst_roles)
        for rk in src_roles:
            if rk and rk not in merged_roles:
                merged_roles.append(rk)
        if not sm_dst:
            conn.execute(
                text(
                    "INSERT INTO sup_members"
                    " (username, display_name, unit_tag, dept_tag, roles, company_readonly_view,"
                    "  sort_no, dashboard_views, updated_by, updated_at)"
                    " VALUES (:u, :dn, '', :dt, :rs, :crv, :sn, :dv, :by, :now)"
                ),
                {
                    "u": dst_u,
                    "dn": str(sm_src.get("display_name") or dst_u),
                    "dt": str(sm_src.get("dept_tag") or ""),
                    "rs": json.dumps(merged_roles, ensure_ascii=False),
                    "crv": bool(sm_src.get("company_readonly_view")),
                    "sn": int(sm_src.get("sort_no") or 1000),
                    "dv": sm_src.get("dashboard_views"),
                    "by": actor,
                    "now": now_iso,
                },
            )
        else:
            crv_merged = bool(sm_dst.get("company_readonly_view")) or bool(sm_src.get("company_readonly_view"))
            dv_merged = sm_dst.get("dashboard_views") or sm_src.get("dashboard_views")
            dt_merged = str(sm_dst.get("dept_tag") or "").strip() or str(sm_src.get("dept_tag") or "").strip()
            conn.execute(
                text(
                    "UPDATE sup_members SET dept_tag = :dt, roles = :rs,"
                    " company_readonly_view = :crv, dashboard_views = :dv,"
                    " updated_by = :by, updated_at = :now WHERE username = :u"
                ),
                {
                    "dt": dt_merged,
                    "rs": json.dumps(merged_roles, ensure_ascii=False),
                    "crv": crv_merged,
                    "dv": dv_merged,
                    "by": actor,
                    "now": now_iso,
                    "u": dst_u,
                },
            )
        conn.execute(text("DELETE FROM sup_members WHERE username = :s"), {"s": src_u})

    if touched_tasks:
        from app.tasks_flow import recompute_task_aggregates

        for tid in sorted(touched_tasks):
            recompute_task_aggregates(conn, tid, preserve_task_deadline=True)

    return summary


async def admin_merge_member(request: Request):
    """原子合并/迁移督办内重名旧账号（支持单对或批量 pairs: [{source_username, target_username}]）。"""
    actor, err = _require_admin(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        return JSONResponse({"error": "请求体必须为 JSON 对象"}, status_code=400)

    raw_pairs = body.get("pairs")
    if isinstance(raw_pairs, list) and raw_pairs:
        pairs: list[tuple[str, str]] = []
        for idx, item in enumerate(raw_pairs, start=1):
            if not isinstance(item, dict):
                return JSONResponse({"error": f"第 {idx} 项格式非法"}, status_code=400)
            s = str(item.get("source_username") or "").strip()
            d = str(item.get("target_username") or "").strip()
            if not s or not d or s == d:
                return JSONResponse({"error": f"第 {idx} 项来源与目标账号须为两个不同的有效账号"}, status_code=400)
            pairs.append((s, d))
    else:
        s = str(body.get("source_username") or "").strip()
        d = str(body.get("target_username") or "").strip()
        if not s or not d or s == d:
            return JSONResponse({"error": "请提供两个不同的来源账号（source_username）与目标账号（target_username）"}, status_code=400)
        pairs = [(s, d)]

    now_iso = _now_iso()
    results = []
    with engine.begin() as conn:
        for src_u, dst_u in pairs:
            stat = _merge_member_in_tx(conn, src_u, dst_u, actor=actor, now_iso=now_iso)
            results.append({"source_username": src_u, "target_username": dst_u, "merged": stat})

    _invalidate_dir_cache()
    return {
        "ok": True,
        "count": len(results),
        "results": results,
    }


async def admin_org_reorder(request: Request):
    """批量保存部门/中心与成员（含领导）的看板排序号（sort_no），即时生效、零硬编码。"""
    actor, err = _require_admin(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        return JSONResponse({"error": "请求体必须为 JSON 对象"}, status_code=400)

    dept_orders = body.get("dept_orders") or []
    member_orders = body.get("member_orders") or []
    if not isinstance(dept_orders, list) or not isinstance(member_orders, list):
        return JSONResponse({"error": "dept_orders 与 member_orders 必须为数组"}, status_code=400)

    dept_updated = 0
    member_updated = 0
    now_iso = _now_iso()

    with engine.begin() as conn:
        d_cols = _ensure_dept_extra_cols(conn)
        if "sort_no" in d_cols:
            for item in dept_orders:
                if not isinstance(item, dict):
                    continue
                try:
                    did = int(item["id"])
                    sn = int(item["sort_no"])
                except (KeyError, TypeError, ValueError):
                    continue
                r = conn.execute(
                    text("UPDATE departments SET sort_no = :sn WHERE id = :id"),
                    {"sn": sn, "id": did},
                )
                dept_updated += int(r.rowcount or 0)

        _ensure_sup_members_table(conn)
        for item in member_orders:
            if not isinstance(item, dict):
                continue
            un = str(item.get("username") or "").strip()
            if not un:
                continue
            try:
                sn = int(item["sort_no"])
            except (KeyError, TypeError, ValueError):
                continue
            dn = str(item.get("display_name") or un).strip()
            conn.execute(
                text(
                    "INSERT INTO sup_members (username, display_name, unit_tag, dept_tag, roles,"
                    " company_readonly_view, sort_no, updated_by, updated_at)"
                    " VALUES (:u, :dn, '', '', '[]', FALSE, :sn, :by, :now)"
                    " ON CONFLICT (username) DO UPDATE SET"
                    " sort_no = :sn, updated_by = :by, updated_at = :now"
                ),
                {"u": un, "dn": dn, "sn": sn, "by": actor, "now": now_iso},
            )
            member_updated += 1

    _invalidate_dir_cache()
    return {
        "ok": True,
        "dept_updated": dept_updated,
        "member_updated": member_updated,
    }


def _parse_roster_excel_bytes(raw_bytes: bytes) -> dict:
    """解析标准单位通讯录 Excel（如：公司名称 | 部门 | 姓名 | 岗位 | ... | 内网邮箱），提取部门顺序与成员顺序。"""
    wb = load_workbook(io.BytesIO(raw_bytes), data_only=True)
    try:
        ws = wb.worksheets[0]
        # 展开合并单元格（向下继承公司与部门名）
        merged_map: dict[tuple[int, int], object] = {}
        for mr in ws.merged_cells.ranges:
            top_val = ws.cell(row=mr.min_row, column=mr.min_col).value
            for r_i in range(mr.min_row, mr.max_row + 1):
                for c_i in range(mr.min_col, mr.max_col + 1):
                    merged_map[(r_i, c_i)] = top_val

        all_rows = iter_sheet_rows_bounded(ws)
    finally:
        wb.close()

    if not all_rows:
        raise ValueError("上传的通讯录文件为空")

    # 用展开后的合并值补齐空单元
    expanded_rows: list[list[str]] = []
    for r_idx, row in enumerate(all_rows, start=1):
        out_r = []
        for c_idx, val in enumerate(row, start=1):
            eff = val if val is not None and str(val).strip() != "" else merged_map.get((r_idx, c_idx))
            out_r.append(str(eff or "").strip())
        expanded_rows.append(out_r)

    header_idx = -1
    col_map: dict[str, int] = {}
    kw_groups = {
        "company": ("公司名称", "公司", "单位", "单位名称"),
        "dept": ("部门", "部门中心", "所属部门", "部门名称"),
        "name": ("姓名", "真实姓名", "员工姓名"),
        "duty": ("岗位", "职务", "职位"),
        "email": ("内网邮箱", "邮箱", "电子邮箱", "账号", "登录名", "email"),
    }
    for r_i, row in enumerate(expanded_rows[:12]):
        cleaned = [re.sub(r"\s+", "", c) for c in row]
        cand: dict[str, int] = {}
        for fk, kws in kw_groups.items():
            for c_i, txt in enumerate(cleaned):
                if txt and (txt in kws or any(k == txt.lower() for k in kws)):
                    cand[fk] = c_i
                    break
        if "dept" in cand and "name" in cand:
            header_idx = r_i
            col_map = cand
            break

    if header_idx < 0:
        raise ValueError("未识别到通讯录表头（需包含「部门」与「姓名」列，建议含「内网邮箱」列）")

    dept_order: list[str] = []
    dept_seen: set[str] = set()
    members_order: list[dict] = []
    seen_users: set[str] = set()
    primary_company = ""

    for row in expanded_rows[header_idx + 1 :]:
        def _c(k: str, _r=row) -> str:
            idx = col_map.get(k, -1)
            return _r[idx].strip() if 0 <= idx < len(_r) else ""

        comp = re.sub(r"\s+", "", _c("company"))
        dept_raw = re.sub(r"\s+", "", _c("dept"))
        name_clean = re.sub(r"\s+", "", _c("name"))
        duty = re.sub(r"\s+", " ", _c("duty")).strip()
        email_raw = _c("email").strip()
        if not name_clean:
            continue
        if not primary_company and comp:
            primary_company = comp

        # 非主公司同名子部门自动加短前缀防撞车（如：子公司-综合管理部）
        dept_name = dept_raw
        if comp and primary_company and comp != primary_company:
            comp_short = re.sub(r"分公司$|公司$", "", comp)
            if dept_raw and dept_raw in dept_seen and not dept_raw.startswith(comp_short):
                dept_name = f"{comp_short}-{dept_raw}"

        if dept_name and dept_name not in dept_seen:
            dept_seen.add(dept_name)
            dept_order.append(dept_name)

        username = ""
        if email_raw and "@" in email_raw:
            username = email_raw.split("@", 1)[0].strip().lower()
        elif email_raw and email_raw != "/" and re.match(r"^[A-Za-z0-9._-]+$", email_raw):
            username = email_raw.strip().lower()

        if username and username not in seen_users:
            seen_users.add(username)
            members_order.append(
                {
                    "username": username,
                    "display_name": name_clean,
                    "dept_name": dept_name,
                    "company": comp,
                    "duty": duty,
                    "sort_no": len(members_order) + 1,
                }
            )

    return {
        "dept_order": dept_order,
        "members_order": members_order,
    }


async def admin_import_roster_excel(request: Request):
    """上传公司通讯录 Excel，按表内真实出现顺序一键刷新部门/中心与领导/成员排序号（零硬编码）。"""
    actor, err = _require_admin(request)
    if err:
        return err
    cl_err = check_content_length_limit(request, label="通讯录 Excel")
    if cl_err is not None:
        return cl_err

    form = await request.form()
    f = form.get("file")
    if f is None or not getattr(f, "filename", ""):
        return JSONResponse({"error": "请上传 .xlsx 通讯录文件"}, status_code=400)
    fname = str(f.filename or "").lower()
    if not fname.endswith((".xlsx", ".xlsm")):
        return JSONResponse({"error": "仅支持标准 .xlsx 通讯录文件"}, status_code=400)
    raw_bytes, size_err = await read_upload_bounded(f, label="通讯录 Excel")
    if size_err is not None:
        return size_err
    try:
        parsed = await asyncio.to_thread(_parse_roster_excel_bytes, raw_bytes)
    except Exception as exc:
        return JSONResponse({"error": f"通讯录解析失败：{exc}"}, status_code=400)

    now_iso = _now_iso()
    dept_updated = 0
    member_updated = 0

    with engine.begin() as conn:
        d_cols = _ensure_dept_extra_cols(conn)
        _ensure_sup_members_table(conn)
        existing_depts = {
            str(r["name"] or "").strip(): int(r["id"])
            for r in conn.execute(text("SELECT id, name FROM departments")).mappings().all()
        }
        cur_abbrev = _read_setting_json_dict(conn, "dept_abbrev_map")
        if "sort_no" in d_cols:
            for idx, dname in enumerate(parsed["dept_order"], start=1):
                did = existing_depts.get(dname)
                if not did:
                    mapped = cur_abbrev.get(dname)
                    if mapped:
                        did = existing_depts.get(mapped)
                if did:
                    conn.execute(
                        text("UPDATE departments SET sort_no = :sn WHERE id = :id"),
                        {"sn": idx * 10, "id": did},
                    )
                    dept_updated += 1

        existing_members = {
            str(r.username or "").strip().lower(): str(r.username or "").strip()
            for r in conn.execute(text("SELECT username FROM sup_members")).all()
            if r.username
        }
        for item in parsed["members_order"]:
            un_key = item["username"].lower()
            real_u = existing_members.get(un_key) or item["username"]
            r_u = conn.execute(
                text(
                    "UPDATE sup_members SET sort_no = :sn, updated_by = :by, updated_at = :now"
                    " WHERE username = :u"
                ),
                {"sn": int(item["sort_no"]) * 10, "by": actor, "now": now_iso, "u": real_u},
            )
            if r_u.rowcount and r_u.rowcount > 0:
                member_updated += 1

    _invalidate_dir_cache()
    return {
        "ok": True,
        "dept_parsed": len(parsed["dept_order"]),
        "dept_updated": dept_updated,
        "member_parsed": len(parsed["members_order"]),
        "member_updated": member_updated,
    }
