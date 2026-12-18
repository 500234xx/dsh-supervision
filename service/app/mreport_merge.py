"""督办 2.3.0 周月报跨部门合并总表引擎、完成度度量、期次快照与一键回滚、多表 Excel 与全部门公文 Word 打包导出。"""

from __future__ import annotations

import base64
import datetime
import io
import json
import re
import zipfile
from copy import copy

import openpyxl
import sqlalchemy as sa
from openpyxl import Workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy import text

from app.db import (
    _jload_dict,
    _jload_list,
    _now_iso,
    format_display_code,
)
from app.doc_extract import sanitize_filename
from app.mreport_docx_tpl import normalize_task_match_key
from app.tasks_flow import get_dept_short_map, shorten_dept_name
from app.xexport import MASTER_MREPORT_SECTION_TITLES, clean_chapter_title, normalize_master_sections
from app.xlsx_norm import xlsx_max_cols, xlsx_max_empty_streak, xlsx_max_rows

_STATUS_ZH_MAP = {
    "draft": "草稿待编",
    "editing": "编写中",
    "pending_head": "待主任签发",
    "rejected": "已退回",
    "submitted": "已提交",
    "merged": "已合并",
}

_SNAPSHOT_TYPE_ZH = {
    "submit": "部门提交",
    "reject": "退回重编",
    "merge": "合并总表",
    "rollback": "快照回滚",
}

_XL_THIN = Border(
    left=Side(style="thin", color="000000"),
    right=Side(style="thin", color="000000"),
    top=Side(style="thin", color="000000"),
    bottom=Side(style="thin", color="000000"),
)
_XL_SONG = Font(name="宋体", size=11)
_XL_SONG_TITLE = Font(name="宋体", size=14, bold=True)
_XL_SONG_HEADER = Font(name="宋体", size=11, bold=True)
_XL_HEADER_FILL = PatternFill(fill_type="solid", start_color="EEF6F4", end_color="EEF6F4")
_XL_CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
_XL_LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)


def _is_placeholder_section_text(raw_text: str) -> bool:
    txt = str(raw_text or "").strip()
    if not txt:
        return True
    return "？？" in txt or "XXX" in txt


def compute_mreport_fill_counts(
    sections: dict,
    tables: list,
    section_order: list[str],
    *,
    template_section_bodies: dict[str, str] | None = None,
) -> dict:
    """计算单份月报的正文章节实际填写数与主办附表工作进展实际填写数（未改动的模板引导文本不虚计为已填）。"""
    order = list(section_order or [])
    secs_map = sections if isinstance(sections, dict) else {}
    tpl_map = template_section_bodies if isinstance(template_section_bodies, dict) else {}
    tpl_bare = {clean_chapter_title(k): str(v or "").strip() for k, v in tpl_map.items() if str(v or "").strip()}
    total_secs = len(order)
    filled_secs = 0
    for sec_name in order:
        cur_txt = str(secs_map.get(sec_name) or "").strip()
        if _is_placeholder_section_text(cur_txt):
            continue
        raw_tpl = str(tpl_map.get(sec_name) or tpl_bare.get(clean_chapter_title(sec_name)) or "").strip()
        if raw_tpl and cur_txt == raw_tpl:
            continue
        filled_secs += 1

    total_resp = 0
    filled_resp = 0
    total_coop = 0
    filled_coop = 0

    for tb in tables or []:
        if not isinstance(tb, dict):
            continue
        rk = tb.get("role_kind") or tb.get("kind")
        if rk not in ("resp", "coop"):
            rk = "coop" if "配合" in str(tb.get("name") or "") else "resp"
        for row in tb.get("rows") or []:
            if not isinstance(row, dict):
                continue
            c5 = str(
                row.get("col5") if "col5" in row else (row.get("工作进展") or "")
            ).strip()
            if rk == "coop":
                total_coop += 1
                if c5:
                    filled_coop += 1
            else:
                total_resp += 1
                if c5:
                    filled_resp += 1

    return {
        "filled_sections_count": filled_secs,
        "total_sections_count": total_secs,
        "filled_resp_count": filled_resp,
        "total_resp_count": total_resp,
        "filled_coop_count": filled_coop,
        "total_coop_count": total_coop,
        "filled_progress_count": filled_resp + filled_coop,
        "total_progress_count": total_resp + total_coop,
    }


def ensure_v32_mreport_schema(conn) -> None:
    """幂等确保 v2.4.0 (0032) 周月报相关新增列与 sup_mreport_inputs 表存在（兼容轻量内存 SQLite 单测）。"""
    insp = sa.inspect(conn)
    if insp.has_table("sup_mreport_issues"):
        iss_cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
        for col_name in ("submit_deadline", "stats_from", "stats_to", "master_sections"):
            if col_name not in iss_cols:
                conn.execute(text(f"ALTER TABLE sup_mreport_issues ADD COLUMN {col_name} TEXT"))

    if insp.has_table("sup_task_depts"):
        td_cols = {c["name"] for c in insp.get_columns("sup_task_depts")}
        for col_name in ("coop_note", "coop_note_by", "coop_note_at", "mreport_sync_hint"):
            if col_name not in td_cols:
                conn.execute(text(f"ALTER TABLE sup_task_depts ADD COLUMN {col_name} TEXT"))

    if insp.has_table("sup_mreports") and not insp.has_table("sup_mreport_inputs"):
        pk_ddl = (
            "INTEGER PRIMARY KEY AUTOINCREMENT"
            if conn.dialect.name == "sqlite"
            else "SERIAL PRIMARY KEY"
        )
        conn.execute(
            text(
                f"CREATE TABLE IF NOT EXISTS sup_mreport_inputs ("
                f" id {pk_ddl},"
                " mreport_id INTEGER NOT NULL,"
                " issue_id INTEGER NOT NULL,"
                " dept_id INTEGER NOT NULL,"
                " assignee TEXT NOT NULL,"
                " status TEXT NOT NULL DEFAULT 'pending',"
                " task_updates TEXT NOT NULL DEFAULT '[]',"
                " next_plan_note TEXT NOT NULL DEFAULT '',"
                " requested_by TEXT NOT NULL DEFAULT '',"
                " requested_at TEXT NOT NULL DEFAULT '',"
                " submitted_at TEXT,"
                " adopted_at TEXT,"
                " UNIQUE (mreport_id, assignee)"
                ")"
            )
        )
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_sup_mreport_inputs_mreport_id"
                " ON sup_mreport_inputs (mreport_id)"
            )
        )
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_sup_mreport_inputs_assignee"
                " ON sup_mreport_inputs (assignee)"
            )
        )


def resolve_effective_stats_window(
    stats_from: str | None = None,
    stats_to: str | None = None,
    meta: dict | None = None,
) -> tuple[str, str] | None:
    """当期次配置了自定义例会实绩统计起止日（stats_from / stats_to）时返回归一化 [sd, ed] 窗口。"""
    sf = str(stats_from or "").strip()[:10]
    st = str(stats_to or "").strip()[:10]
    if not sf and not st:
        return None
    eff_from = sf or str((meta or {}).get("start_date") or "")[:10] or "1900-01-01"
    eff_to = st or str((meta or {}).get("end_date") or "")[:10] or "2099-12-31"
    return eff_from, eff_to


def extract_issue_merge_meta(issue_row) -> dict:
    """从 sup_mreport_issues 行安全提取合并与期次配置元信息（兼容未跑 0031/0032 迁移的轻量测试库）。"""
    if not issue_row:
        return {
            "issue_id": None,
            "merged_at": "",
            "merged_by": "",
            "merged_stale": False,
            "merged_stale_reason": "",
            "submit_deadline": "",
            "stats_from": "",
            "stats_to": "",
            "master_sections": {},
        }
    raw_master = _jload_dict(issue_row.get("master_sections"))
    norm_master = normalize_master_sections(raw_master) if raw_master else {}
    return {
        "issue_id": int(issue_row["id"]) if issue_row.get("id") is not None else None,
        "merged_at": str(issue_row.get("merged_at") or ""),
        "merged_by": str(issue_row.get("merged_by") or ""),
        "merged_stale": bool(issue_row.get("merged_stale") or False),
        "merged_stale_reason": str(issue_row.get("merged_stale_reason") or ""),
        "submit_deadline": str(issue_row.get("submit_deadline") or ""),
        "stats_from": str(issue_row.get("stats_from") or ""),
        "stats_to": str(issue_row.get("stats_to") or ""),
        "master_sections": norm_master if any(norm_master.values()) else {},
    }


_COMPLETION_HINT_KWS = ("已完成", "已办结", "全面完成", "100%")


def _parse_optional_sync_pct(raw_val) -> int | None:
    if raw_val is None or str(raw_val).strip() == "":
        return None
    try:
        pct = int(round(float(raw_val)))
    except (TypeError, ValueError):
        return None
    return max(0, min(100, pct))


def _apply_single_branch_mreport_sync(
    conn,
    *,
    task_id: int,
    dept_id: int,
    role_kind: str,
    note_text: str,
    sync_pct: int | None = None,
    actor: str = "",
    period_label: str = "",
    now_iso: str,
    td_cols: set[str],
    dept_name_cache: dict[int, str],
) -> tuple[bool, dict | None]:
    """执行单条支线进展回写、写入 sup_branch_events(mreport_sync) 留痕，并检测完成词与在办状态不一致提醒。"""
    c5 = str(note_text or "").strip()
    if not c5:
        return False, None

    rk = "coop" if role_kind == "coop" else "resp"
    line_row = conn.execute(
        text(
            "SELECT kind, line_status, progress_note, progress_pct"
            " FROM sup_task_depts WHERE task_id = :t AND dept_id = :d AND kind = :k LIMIT 1"
        ),
        {"t": int(task_id), "d": int(dept_id), "k": rk},
    ).mappings().first()
    if not line_row and rk == "resp":
        line_row = conn.execute(
            text(
                "SELECT kind, line_status, progress_note, progress_pct"
                " FROM sup_task_depts WHERE task_id = :t AND dept_id = :d LIMIT 1"
            ),
            {"t": int(task_id), "d": int(dept_id)},
        ).mappings().first()
    if not line_row:
        return False, None

    eff_kind = str(line_row.get("kind") or rk)
    prev_note = str(line_row.get("progress_note") or "").strip()
    prev_pct = line_row.get("progress_pct")
    line_status = str(line_row.get("line_status") or "active")

    sets = ["progress_note = :p"]
    params: dict = {
        "p": c5,
        "t": int(task_id),
        "d": int(dept_id),
        "k": eff_kind,
    }
    pct_changed = False
    if sync_pct is not None and "progress_pct" in td_cols:
        sets.append("progress_pct = :pct")
        params["pct"] = sync_pct
        try:
            pct_changed = prev_pct is None or int(round(float(prev_pct))) != sync_pct
        except (TypeError, ValueError):
            pct_changed = True

    mismatch_hint: dict | None = None
    eff_pct_num = sync_pct
    if eff_pct_num is None and prev_pct is not None:
        try:
            eff_pct_num = int(round(float(prev_pct)))
        except (TypeError, ValueError):
            eff_pct_num = 0
    eff_pct_val = eff_pct_num if eff_pct_num is not None else 0

    if (
        eff_kind == "resp"
        and any(kw in c5 for kw in _COMPLETION_HINT_KWS)
        and line_status not in ("line_completed", "archived")
        and eff_pct_val < 100
    ):
        hint_obj = {
            "synced_at": now_iso,
            "synced_by": actor or "system",
            "period_label": period_label,
            "note": c5[:120],
            "suggest_done": True,
        }
        if "mreport_sync_hint" in td_cols:
            sets.append("mreport_sync_hint = :msh")
            params["msh"] = json.dumps(hint_obj, ensure_ascii=False)

        t_meta = conn.execute(
            text("SELECT id, code, seq_no, title, assign_date, created_at FROM sup_tasks WHERE id = :t"),
            {"t": int(task_id)},
        ).mappings().first()
        if int(dept_id) not in dept_name_cache:
            d_nm = ""
            if sa.inspect(conn).has_table("departments"):
                d_nm = str(
                    conn.execute(
                        text("SELECT name FROM departments WHERE id = :d"),
                        {"d": int(dept_id)},
                    ).scalar()
                    or ""
                )
            dept_name_cache[int(dept_id)] = d_nm or f"部门#{dept_id}"
        mismatch_hint = {
            "task_id": int(task_id),
            "code": str((t_meta or {}).get("code") or ""),
            "display_code": format_display_code(t_meta) if t_meta else f"#{task_id}",
            "title": str((t_meta or {}).get("title") or ""),
            "dept_id": int(dept_id),
            "dept_name": dept_name_cache[int(dept_id)],
            "line_status": line_status,
            "progress_pct": eff_pct_num,
            "progress_note": c5[:120],
            "suggest_done": True,
        }

    n = conn.execute(
        text(
            f"UPDATE sup_task_depts SET {', '.join(sets)}"
            " WHERE task_id = :t AND dept_id = :d AND kind = :k"
        ),
        params,
    ).rowcount

    if n and (prev_note != c5 or pct_changed):
        from app.tasks_flow import _ensure_branch_events_table

        _ensure_branch_events_table(conn)
        lbl = str(period_label or "周月报").strip()
        pct_suffix = f"（进度 {sync_pct}%）" if sync_pct is not None and pct_changed else ""
        comment_txt = f"经 {lbl} 统稿回写进展{pct_suffix}：{c5[:120]}"
        conn.execute(
            text(
                "INSERT INTO sup_branch_events"
                " (task_id, from_dept_id, to_dept_id, branch_kind, action, actor, comment, resolved_at, created_at)"
                " VALUES (:t, :fd, NULL, :bk, 'mreport_sync', :u, :cm, NULL, :now)"
            ),
            {
                "t": int(task_id),
                "fd": int(dept_id),
                "bk": eff_kind,
                "u": actor or "system",
                "cm": comment_txt,
                "now": now_iso,
            },
        )

    return bool(n), mismatch_hint


def sync_report_progress_to_ledger(
    conn,
    dept_id: int,
    tables: list,
    *,
    actor: str = "",
    period_label: str = "",
    return_hints: bool = False,
):
    """将单部门周月报附表中的非空工作进展（col5）及可选 sync_pct 回写至 sup_task_depts，
    记录 sup_branch_events(action='mreport_sync') 审计轨迹并输出完成状态不一致提醒。"""
    insp = sa.inspect(conn)
    if not (insp.has_table("sup_task_depts") and insp.has_table("sup_tasks")):
        return (0, []) if return_hints else 0

    ensure_v32_mreport_schema(conn)
    td_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_task_depts")}
    from app.tasks_flow import recompute_task_aggregates

    now_iso = _now_iso()
    resp_touched_tids: list[int] = []
    synced = 0
    mismatch_hints: list[dict] = []
    dept_name_cache: dict[int, str] = {}

    for tb in tables or []:
        if not isinstance(tb, dict):
            continue
        rk = tb.get("role_kind") or tb.get("kind")
        if rk not in ("resp", "coop"):
            rk = "coop" if "配合" in str(tb.get("name") or "") else "resp"
        for row in tb.get("rows") or []:
            if not isinstance(row, dict):
                continue
            c5 = str(
                row.get("col5") if "col5" in row else (row.get("工作进展") or "")
            ).strip()
            if not c5:
                continue

            tid = row.get("task_id")
            if not tid:
                code = str(row.get("_code") or "").strip()
                if code:
                    tid = conn.execute(
                        text("SELECT id FROM sup_tasks WHERE code = :c LIMIT 1"),
                        {"c": code},
                    ).scalar()
            if not tid:
                continue
            tid_int = int(tid)
            sync_pct = _parse_optional_sync_pct(
                row.get("sync_pct") if "sync_pct" in row else row.get("progress_pct")
            ) if ("sync_pct" in row) else None

            updated, hint = _apply_single_branch_mreport_sync(
                conn,
                task_id=tid_int,
                dept_id=int(dept_id),
                role_kind=rk,
                note_text=c5,
                sync_pct=sync_pct,
                actor=actor,
                period_label=period_label,
                now_iso=now_iso,
                td_cols=td_cols,
                dept_name_cache=dept_name_cache,
            )
            if updated:
                synced += 1
                if rk == "resp" and tid_int not in resp_touched_tids:
                    resp_touched_tids.append(tid_int)
            if hint is not None:
                mismatch_hints.append(hint)

    for tid_int in resp_touched_tids:
        recompute_task_aggregates(conn, tid_int)

    if return_hints:
        return synced, mismatch_hints
    return synced


def ensure_snapshots_table(conn) -> bool:
    """幂等确保 sup_mreport_snapshots 表存在（兼容未执行 Alembic 0031 的内存 SQLite 单测）。"""
    insp = sa.inspect(conn)
    if not (insp.has_table("sup_mreport_issues") and insp.has_table("sup_mreports")):
        return False
    if insp.has_table("sup_mreport_snapshots"):
        return True

    pk_ddl = (
        "INTEGER PRIMARY KEY AUTOINCREMENT"
        if conn.dialect.name == "sqlite"
        else "SERIAL PRIMARY KEY"
    )
    conn.execute(
        text(
            f"CREATE TABLE IF NOT EXISTS sup_mreport_snapshots ("
            f" id {pk_ddl},"
            " issue_id INTEGER NOT NULL,"
            " snapshot_type TEXT NOT NULL,"
            " summary TEXT NOT NULL DEFAULT '',"
            " payload TEXT NOT NULL,"
            " created_by TEXT NOT NULL DEFAULT '',"
            " created_at TEXT NOT NULL DEFAULT ''"
            ")"
        )
    )
    conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_sup_mreport_snapshots_issue_id"
            " ON sup_mreport_snapshots (issue_id)"
        )
    )
    return True


def _collect_issue_task_ids_from_reports(reports_rows: list) -> set[int]:
    tids: set[int] = set()
    for rep in reports_rows:
        for tb in _jload_list(rep.get("tables")):
            if not isinstance(tb, dict):
                continue
            for r in tb.get("rows") or []:
                if isinstance(r, dict) and r.get("task_id"):
                    try:
                        tids.add(int(r["task_id"]))
                    except (TypeError, ValueError):
                        pass
    return tids


def create_issue_snapshot(
    conn,
    issue_id: int,
    snapshot_type: str,
    *,
    actor: str = "system",
    summary: str = "",
) -> dict | None:
    """在 submit / reject / merge / rollback 关键节点自动留存期次全量状态快照。"""
    if not ensure_snapshots_table(conn):
        return None

    insp = sa.inspect(conn)
    issue = conn.execute(
        text("SELECT * FROM sup_mreport_issues WHERE id = :i"),
        {"i": int(issue_id)},
    ).mappings().first()
    if not issue:
        return None

    has_depts = insp.has_table("departments")
    if has_depts:
        rep_rows = conn.execute(
            text(
                "SELECT m.*, d.name AS dept_name FROM sup_mreports m"
                " LEFT JOIN departments d ON d.id = m.dept_id"
                " WHERE m.issue_id = :i ORDER BY m.dept_id"
            ),
            {"i": int(issue_id)},
        ).mappings().all()
    else:
        rep_rows = conn.execute(
            text("SELECT * FROM sup_mreports WHERE issue_id = :i ORDER BY dept_id"),
            {"i": int(issue_id)},
        ).mappings().all()

    serialized_reports = []
    for r in rep_rows:
        serialized_reports.append(
            {
                "id": int(r["id"]),
                "dept_id": int(r["dept_id"]),
                "dept_name": str(r.get("dept_name") or ""),
                "status": str(r.get("status") or "draft"),
                "sections": _jload_dict(r.get("sections")),
                "tables": _jload_list(r.get("tables")),
                "submitted_by": r.get("submitted_by"),
                "submitted_at": r.get("submitted_at"),
                "approved_by": r.get("approved_by"),
                "approved_at": r.get("approved_at"),
                "urged_at": r.get("urged_at"),
                "version": int(r.get("version") or 1),
                "updated_by": r.get("updated_by"),
                "updated_at": r.get("updated_at"),
                "reject_reason": r.get("reject_reason"),
            }
        )

    task_snapshot = {"tasks": [], "task_depts": []}
    if insp.has_table("sup_tasks") and insp.has_table("sup_task_depts"):
        tids = sorted(_collect_issue_task_ids_from_reports(rep_rows))
        if tids:
            placeholders = ", ".join(f":t{idx}" for idx in range(len(tids)))
            t_params = {f"t{idx}": tid for idx, tid in enumerate(tids)}
            for trow in conn.execute(
                text(f"SELECT id, code, progress FROM sup_tasks WHERE id IN ({placeholders})"),
                t_params,
            ).mappings().all():
                task_snapshot["tasks"].append(
                    {
                        "task_id": int(trow["id"]),
                        "code": str(trow.get("code") or ""),
                        "progress": str(trow.get("progress") or ""),
                    }
                )
            for drow in conn.execute(
                text(
                    "SELECT task_id, dept_id, kind, progress_note"
                    f" FROM sup_task_depts WHERE task_id IN ({placeholders})"
                ),
                t_params,
            ).mappings().all():
                task_snapshot["task_depts"].append(
                    {
                        "task_id": int(drow["task_id"]),
                        "dept_id": int(drow["dept_id"]),
                        "kind": str(drow.get("kind") or "resp"),
                        "progress_note": str(drow.get("progress_note") or ""),
                    }
                )

    now_iso = _now_iso()
    issue_meta = extract_issue_merge_meta(issue)
    payload_obj = {
        "snapshot_type": snapshot_type,
        "summary": summary,
        "created_by": actor,
        "created_at": now_iso,
        "issue": {
            "id": int(issue["id"]),
            "period_type": str(issue.get("period_type") or "monthly"),
            "month": str(issue.get("month") or ""),
            "template_id": issue.get("template_id"),
            **issue_meta,
        },
        "reports": serialized_reports,
        "task_progress": task_snapshot,
    }

    sid = conn.execute(
        text(
            "INSERT INTO sup_mreport_snapshots"
            " (issue_id, snapshot_type, summary, payload, created_by, created_at)"
            " VALUES (:iid, :st, :sm, :pl, :cb, :ca) RETURNING id"
        ),
        {
            "iid": int(issue_id),
            "st": snapshot_type,
            "sm": summary,
            "pl": json.dumps(payload_obj, ensure_ascii=False),
            "cb": actor,
            "ca": now_iso,
        },
    ).scalar()

    return {
        "id": int(sid),
        "issue_id": int(issue_id),
        "snapshot_type": snapshot_type,
        "snapshot_type_label": _SNAPSHOT_TYPE_ZH.get(snapshot_type, snapshot_type),
        "summary": summary,
        "created_by": actor,
        "created_at": now_iso,
    }


def list_issue_snapshots(conn, issue_id: int, real_names: dict[str, str] | None = None) -> list[dict]:
    if not ensure_snapshots_table(conn):
        return []
    rnames = real_names or {}
    rows = conn.execute(
        text(
            "SELECT id, issue_id, snapshot_type, summary, created_by, created_at"
            " FROM sup_mreport_snapshots WHERE issue_id = :i ORDER BY id DESC"
        ),
        {"i": int(issue_id)},
    ).mappings().all()
    out = []
    for r in rows:
        cb = str(r.get("created_by") or "")
        st = str(r.get("snapshot_type") or "")
        out.append(
            {
                "id": int(r["id"]),
                "issue_id": int(r["issue_id"]),
                "snapshot_type": st,
                "snapshot_type_label": _SNAPSHOT_TYPE_ZH.get(st, st),
                "summary": str(r.get("summary") or ""),
                "created_by": cb,
                "created_by_name": rnames.get(cb, cb) if cb else "系统",
                "created_at": str(r.get("created_at") or ""),
            }
        )
    return out


def get_snapshot_record(conn, snapshot_id: int) -> dict | None:
    if not ensure_snapshots_table(conn):
        return None
    row = conn.execute(
        text("SELECT * FROM sup_mreport_snapshots WHERE id = :i"),
        {"i": int(snapshot_id)},
    ).mappings().first()
    return dict(row) if row else None


def rollback_issue_snapshot(
    conn,
    snapshot_id: int,
    *,
    actor: str,
) -> dict | None:
    """将指定期次回滚至历史快照状态，并自动追加一条 rollback 审计快照。"""
    snap = get_snapshot_record(conn, snapshot_id)
    if not snap:
        return None

    issue_id = int(snap["issue_id"])
    payload = _jload_dict(snap["payload"])
    insp = sa.inspect(conn)
    now_iso = _now_iso()

    issue_payload = payload.get("issue") or {}
    iss_cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
    iss_sets = []
    iss_params: dict = {"i": issue_id}
    if "merged_at" in iss_cols:
        iss_sets.append("merged_at = :mat")
        iss_params["mat"] = issue_payload.get("merged_at") or None
    if "merged_by" in iss_cols:
        iss_sets.append("merged_by = :mby")
        iss_params["mby"] = issue_payload.get("merged_by") or None
    if "merged_stale" in iss_cols:
        iss_sets.append("merged_stale = :ms")
        iss_params["ms"] = bool(issue_payload.get("merged_stale") or False)
    if "merged_stale_reason" in iss_cols:
        iss_sets.append("merged_stale_reason = :msr")
        iss_params["msr"] = str(issue_payload.get("merged_stale_reason") or "")
    if iss_sets:
        conn.execute(
            text(f"UPDATE sup_mreport_issues SET {', '.join(iss_sets)} WHERE id = :i"),
            iss_params,
        )

    mr_cols = {c["name"] for c in insp.get_columns("sup_mreports")}
    cur_by_dept = {
        int(r["dept_id"]): dict(r)
        for r in conn.execute(
            text("SELECT * FROM sup_mreports WHERE issue_id = :i"),
            {"i": issue_id},
        )
        .mappings()
        .all()
    }

    restored_reports = 0
    for rep in payload.get("reports") or []:
        if not isinstance(rep, dict) or rep.get("dept_id") is None:
            continue
        did = int(rep["dept_id"])
        cur = cur_by_dept.get(did)
        if not cur:
            continue

        new_ver = max(int(cur.get("version") or 1), int(rep.get("version") or 1)) + 1
        sets = ["status = :st"]
        params: dict = {"st": str(rep.get("status") or "draft"), "id": int(cur["id"])}
        if "sections" in mr_cols:
            sets.append("sections = :sec")
            params["sec"] = json.dumps(rep.get("sections") or {}, ensure_ascii=False)
        if "tables" in mr_cols:
            sets.append("tables = :tbl")
            params["tbl"] = json.dumps(rep.get("tables") or [], ensure_ascii=False)
        if "submitted_by" in mr_cols:
            sets.append("submitted_by = :sby")
            params["sby"] = rep.get("submitted_by")
        if "submitted_at" in mr_cols:
            sets.append("submitted_at = :sat")
            params["sat"] = rep.get("submitted_at")
        if "urged_at" in mr_cols:
            sets.append("urged_at = :uat_u")
            params["uat_u"] = rep.get("urged_at")
        if "reject_reason" in mr_cols:
            sets.append("reject_reason = :rr")
            params["rr"] = rep.get("reject_reason")
        if "version" in mr_cols:
            sets.append("version = :ver")
            params["ver"] = new_ver
        if "updated_by" in mr_cols:
            sets.append("updated_by = :uby")
            params["uby"] = actor
        if "updated_at" in mr_cols:
            sets.append("updated_at = :uat")
            params["uat"] = now_iso

        conn.execute(
            text(f"UPDATE sup_mreports SET {', '.join(sets)} WHERE id = :id"),
            params,
        )
        restored_reports += 1

    tp = payload.get("task_progress") or {}
    if insp.has_table("sup_tasks") and insp.has_table("sup_task_depts"):
        for td in tp.get("task_depts") or []:
            if isinstance(td, dict) and td.get("task_id") and td.get("dept_id"):
                conn.execute(
                    text(
                        "UPDATE sup_task_depts SET progress_note = :pn"
                        " WHERE task_id = :t AND dept_id = :d AND kind = :k"
                    ),
                    {
                        "pn": str(td.get("progress_note") or ""),
                        "t": int(td["task_id"]),
                        "d": int(td["dept_id"]),
                        "k": str(td.get("kind") or "resp"),
                    },
                )
        for tk in tp.get("tasks") or []:
            if isinstance(tk, dict) and tk.get("task_id"):
                conn.execute(
                    text("UPDATE sup_tasks SET progress = :pg WHERE id = :t"),
                    {"pg": str(tk.get("progress") or ""), "t": int(tk["task_id"])},
                )

    orig_type_zh = _SNAPSHOT_TYPE_ZH.get(
        str(snap.get("snapshot_type") or ""), str(snap.get("snapshot_type") or "")
    )
    rb_summary = f"回滚至快照 #{snapshot_id}（{snap.get('summary') or orig_type_zh}）"
    rb_snap = create_issue_snapshot(
        conn,
        issue_id,
        "rollback",
        actor=actor,
        summary=rb_summary,
    )
    return {
        "ok": True,
        "issue_id": issue_id,
        "rolled_back_to": int(snapshot_id),
        "restored_reports_count": restored_reports,
        "snapshot_id": rb_snap["id"] if rb_snap else None,
    }


def _query_period_tasks(
    conn,
    period_type: str,
    norm_key: str,
    meta: dict,
    extra_tids: set[int],
    *,
    stats_from: str = "",
    stats_to: str = "",
) -> list[dict]:
    """查询本期涉及的全部任务（支持期次自定义 stats_from/stats_to 例会统计窗 + 已存报告引用任务并集）。"""
    insp = sa.inspect(conn)
    if not all(
        insp.has_table(t)
        for t in ("sup_tasks", "sup_task_depts", "sup_categories", "departments")
    ):
        return []

    sql = (
        "SELECT DISTINCT t.*, c.name AS category_name, c.code AS category_code, c.config AS category_config"
        " FROM sup_tasks t"
        " JOIN sup_categories c ON c.id = t.category_id"
        " JOIN sup_task_depts d ON d.task_id = t.id"
        " JOIN departments dp ON dp.id = d.dept_id"
        " WHERE dp.enabled = true"
    )
    params: dict = {}
    conds = []
    custom_win = resolve_effective_stats_window(stats_from, stats_to, meta)
    if custom_win is not None:
        eff_sd, eff_ed = custom_win
        conds.append(
            "((COALESCE(t.assign_date, '') = '' OR SUBSTR(t.assign_date, 1, 10) <= :ed)"
            " AND (t.stage != 'archived'"
            "  OR SUBSTR(COALESCE(t.archived_at, ''), 1, 10) BETWEEN :sd AND :ed"
            "  OR EXISTS ("
            "    SELECT 1 FROM sup_reports r WHERE r.task_id = t.id"
            "    AND r.status != 'voided'"
            "    AND SUBSTR(COALESCE(r.submitted_at, ''), 1, 10) BETWEEN :sd AND :ed"
            "  )))"
        )
        params["sd"] = eff_sd
        params["ed"] = eff_ed
    elif period_type == "weekly" and meta.get("start_date"):
        conds.append(
            "(t.stage != 'archived'"
            " OR SUBSTR(COALESCE(t.archived_at, ''), 1, 10) BETWEEN :sd AND :ed"
            " OR EXISTS ("
            "   SELECT 1 FROM sup_reports r WHERE r.task_id = t.id"
            "   AND r.status != 'voided'"
            "   AND SUBSTR(COALESCE(r.submitted_at, ''), 1, 10) BETWEEN :sd AND :ed"
            " ))"
        )
        params["sd"] = meta["start_date"]
        params["ed"] = meta["end_date"]
    else:
        conds.append(
            "(t.stage != 'archived'"
            " OR SUBSTR(COALESCE(t.archived_at, ''), 1, 7) = :m"
            " OR EXISTS ("
            "   SELECT 1 FROM sup_reports r WHERE r.task_id = t.id"
            "   AND r.status != 'voided'"
            "   AND SUBSTR(COALESCE(r.submitted_at, ''), 1, 7) = :m"
            " ))"
        )
        params["m"] = norm_key

    if extra_tids:
        ph = ", ".join(f":et{i}" for i in range(len(extra_tids)))
        for i, tid in enumerate(sorted(extra_tids)):
            params[f"et{i}"] = tid
        sql += f" AND ({conds[0]} OR t.id IN ({ph}))"
    else:
        sql += f" AND {conds[0]}"

    sql += " ORDER BY t.id"
    return [dict(r) for r in conn.execute(text(sql), params).mappings().all()]


def build_period_merge_preview(
    conn,
    period_type: str,
    norm_key: str,
    *,
    real_names: dict[str, str] | None = None,
) -> dict:
    """聚合本期所有已提交（submitted）与已合并（merged）部门报告的工作进展：
    - 单一贡献部门：直接输出裸进展文本；
    - 多贡献部门：严格按 sup_task_depts.id（主办 resp 在前、配合 coop 在后）排序，输出【部门简称】进展（换行分隔）；
    - 空进展绝不覆盖既有 sup_tasks.progress，统一进入 empty_items 预警清单。
    """
    from app.mreports import (
        _classify_branch_group_kind,
        _default_tpl_for_period_type,
        _mr_fill_tables,
        _mr_guard_stats,
        _mr_stats_sentence,
        _mr_template_cfg,
        ensure_period_mreports,
        format_period_meta,
        get_dept_mreport_branches,
        normalize_period_type,
    )

    pt = normalize_period_type(period_type, norm_key)
    meta = format_period_meta(pt, norm_key)
    rnames = real_names or {}
    ensure_period_mreports(conn, pt, norm_key, actor="system")

    insp = sa.inspect(conn)
    iss_cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
    if "period_type" in iss_cols:
        issue = conn.execute(
            text("SELECT * FROM sup_mreport_issues WHERE period_type = :pt AND month = :m LIMIT 1"),
            {"pt": pt, "m": norm_key},
        ).mappings().first()
    else:
        issue = conn.execute(
            text("SELECT * FROM sup_mreport_issues WHERE month = :m LIMIT 1"),
            {"m": norm_key},
        ).mappings().first()

    issue_meta = extract_issue_merge_meta(issue)
    issue_id = issue_meta["issue_id"]
    tpl_id = issue.get("template_id") if issue else None
    cfg = _mr_template_cfg(conn, tpl_id, period_type=pt)
    secs_order = cfg.get("sections") or _default_tpl_for_period_type(pt)["sections"]

    dept_cols = {c["name"] for c in insp.get_columns("departments")}
    sort_expr = "d.sort_no" if "sort_no" in dept_cols else "m.dept_id"
    rep_rows = conn.execute(
        text(
            f"SELECT m.*, d.name AS dept_name, {sort_expr} AS _sort_no"
            " FROM sup_mreports m"
            " JOIN departments d ON d.id = m.dept_id"
            " WHERE m.issue_id = :iid AND d.enabled = true"
            f" ORDER BY {sort_expr}, m.dept_id"
        ),
        {"iid": issue_id},
    ).mappings().all()

    short_map = get_dept_short_map(conn=conn)
    departments_out: list[dict] = []

    # 收集各部门附表中每项任务的行记录
    by_dept_task_id: dict[tuple[int, int], dict] = {}
    by_dept_code: dict[tuple[int, str], dict] = {}
    by_dept_norm_title: dict[tuple[int, str], dict] = {}
    rep_status_by_dept: dict[int, str] = {}
    extra_tids: set[int] = set()

    for r in rep_rows:
        did = int(r["dept_id"])
        dname = str(r["dept_name"])
        dshort = shorten_dept_name(dname, short_map=short_map)
        st = str(r.get("status") or "draft")
        rep_status_by_dept[did] = st

        stored_tables = _jload_list(r.get("tables"))
        raw_secs = _jload_dict(r.get("sections"))
        if st not in ("submitted", "merged"):
            eff_tables = _mr_fill_tables(
                conn,
                cfg,
                did,
                norm_key,
                dname,
                prev_tables=stored_tables,
                period_type=pt,
                preserve_empty_saved=(st != "draft"),
                stats_from=issue_meta["stats_from"],
                stats_to=issue_meta["stats_to"],
            )
            stats_s = _mr_stats_sentence(
                conn,
                did,
                norm_key,
                period_type=pt,
                stats_from=issue_meta["stats_from"],
                stats_to=issue_meta["stats_to"],
            )
            eff_secs = _mr_guard_stats(
                raw_secs, stats_s, secs_order[0] if secs_order else None
            )
        else:
            eff_tables = stored_tables
            eff_secs = raw_secs

        branches = get_dept_mreport_branches(
            conn,
            did,
            norm_key,
            period_type=pt,
            stats_from=issue_meta["stats_from"],
            stats_to=issue_meta["stats_to"],
        )
        resp_cnt = sum(1 for b in branches if b["line_kind"] == "resp")
        coop_cnt = sum(1 for b in branches if b["line_kind"] == "coop")
        fill_counts = compute_mreport_fill_counts(eff_secs, eff_tables, secs_order)

        for tb in eff_tables or []:
            if not isinstance(tb, dict):
                continue
            rk = tb.get("role_kind") or tb.get("kind") or (
                "coop" if "配合" in str(tb.get("name") or "") else "resp"
            )
            for row in tb.get("rows") or []:
                if not isinstance(row, dict):
                    continue
                c5 = str(
                    row.get("col5") if "col5" in row else (row.get("工作进展") or "")
                ).strip()
                c3 = str(
                    row.get("col3") if "col3" in row else (row.get("任务内容") or "")
                ).strip()
                entry = {"col5": c5, "role_kind": rk, "col3": c3}
                if row.get("task_id"):
                    try:
                        tid_val = int(row["task_id"])
                        extra_tids.add(tid_val)
                        if (did, tid_val) not in by_dept_task_id or rk == "resp":
                            by_dept_task_id[(did, tid_val)] = entry
                    except (TypeError, ValueError):
                        pass
                cd = str(row.get("_code") or "").strip().upper()
                if cd and ((did, cd) not in by_dept_code or rk == "resp"):
                    by_dept_code[(did, cd)] = entry
                nt = normalize_task_match_key(c3)
                if nt and ((did, nt) not in by_dept_norm_title or rk == "resp"):
                    by_dept_norm_title[(did, nt)] = entry

        sub_by = str(r.get("submitted_by") or "")
        departments_out.append(
            {
                "report_id": int(r["id"]),
                "dept_id": did,
                "dept_name": dname,
                "dept_short": dshort,
                "status": st,
                "status_label": _STATUS_ZH_MAP.get(st, st),
                "resp_count": resp_cnt,
                "coop_count": coop_cnt,
                "task_count": resp_cnt + coop_cnt,
                "submitted_by": sub_by,
                "submitted_by_name": rnames.get(sub_by, sub_by) if sub_by else "",
                "submitted_at": str(r.get("submitted_at") or ""),
                "updated_at": str(r.get("updated_at") or ""),
                **fill_counts,
            }
        )

    period_tasks = _query_period_tasks(
        conn,
        pt,
        norm_key,
        meta,
        extra_tids,
        stats_from=issue_meta["stats_from"],
        stats_to=issue_meta["stats_to"],
    )
    branches_by_task: dict[int, list[dict]] = {}
    if period_tasks:
        tids = [int(t["id"]) for t in period_tasks]
        ph = ", ".join(f":t{i}" for i in range(len(tids)))
        b_params = {f"t{i}": tid for i, tid in enumerate(tids)}
        for br in conn.execute(
            text(
                "SELECT l.id AS branch_id, l.task_id, l.dept_id, l.kind, dp.name AS dept_name"
                " FROM sup_task_depts l"
                " JOIN departments dp ON dp.id = l.dept_id"
                f" WHERE l.task_id IN ({ph}) AND dp.enabled = true"
                " ORDER BY CASE WHEN l.kind = 'resp' THEN 0 ELSE 1 END, l.id"
            ),
            b_params,
        ).mappings().all():
            branches_by_task.setdefault(int(br["task_id"]), []).append(dict(br))

    annual_tasks = []
    meeting_tasks = []
    for t in period_tasks:
        raw_l1 = str(t.get("l1_name") or "").strip()
        gk = _classify_branch_group_kind(
            t.get("category_code") or "",
            t.get("category_config"),
            raw_l1,
        )
        t["_group_kind"] = gk
        if gk == "annual":
            annual_tasks.append(t)
        else:
            meeting_tasks.append(t)

    annual_tasks.sort(
        key=lambda x: (
            str(x.get("l1_name") or "").strip() or str(x.get("category_name") or ""),
            str(x.get("l2_name") or "").strip() or str(x.get("category_name") or ""),
            int(x["id"]),
        )
    )
    meeting_tasks.sort(key=lambda x: int(x["id"]))

    meeting_col1_label = (
        "本周周例会及临时工作" if pt == "weekly" else "上月月度会及临时工作"
    )
    empty_items: list[dict] = []

    def _build_task_merge_row(t: dict, seq_idx: int, gk: str) -> dict:
        tid = int(t["id"])
        code_upper = str(t.get("code") or "").strip().upper()
        norm_t = normalize_task_match_key(t.get("title") or "")
        disp_code = format_display_code(t)
        t_branches = branches_by_task.get(tid) or []

        resp_full: list[str] = []
        resp_short: list[str] = []
        coop_full: list[str] = []
        coop_short: list[str] = []
        contribs: list[dict] = []
        missing_depts: list[dict] = []
        seen_contrib_depts: set[int] = set()

        for br in t_branches:
            did = int(br["dept_id"])
            dnm = str(br["dept_name"])
            dsh = shorten_dept_name(dnm, short_map=short_map)
            kind = str(br["kind"] or "resp")
            if kind == "resp":
                if dnm not in resp_full:
                    resp_full.append(dnm)
                if dsh not in resp_short:
                    resp_short.append(dsh)
            else:
                if dnm not in coop_full:
                    coop_full.append(dnm)
                if dsh not in coop_short:
                    coop_short.append(dsh)

            mr_st = rep_status_by_dept.get(did, "draft")
            entry = (
                by_dept_task_id.get((did, tid))
                or (by_dept_code.get((did, code_upper)) if code_upper else None)
                or (by_dept_norm_title.get((did, norm_t)) if norm_t else None)
            )
            c5 = str((entry or {}).get("col5") or "").strip()

            if mr_st in ("submitted", "merged"):
                if c5 and did not in seen_contrib_depts:
                    seen_contrib_depts.add(did)
                    contribs.append(
                        {
                            "dept_id": did,
                            "dept_name": dnm,
                            "dept_short": dsh,
                            "kind": kind,
                            "branch_id": int(br["branch_id"]),
                            "progress": c5,
                        }
                    )
                elif not c5 and kind == "resp":
                    missing_depts.append(
                        {
                            "dept_id": did,
                            "dept_name": dnm,
                            "dept_short": dsh,
                            "kind": kind,
                            "report_status": mr_st,
                            "reason": "已提交报告但该项未填工作进展",
                        }
                    )
            elif kind == "resp":
                missing_depts.append(
                    {
                        "dept_id": did,
                        "dept_name": dnm,
                        "dept_short": dsh,
                        "kind": kind,
                        "report_status": mr_st,
                        "reason": "部门尚未提交本期报告",
                    }
                )

        if len(contribs) == 0:
            merged_prog = ""
        elif len(contribs) == 1:
            merged_prog = contribs[0]["progress"]
        else:
            merged_prog = "\n".join(
                f"【{c['dept_short']}】{c['progress']}" for c in contribs
            )

        existing_prog = str(t.get("progress") or "").strip()
        effective_prog = merged_prog if merged_prog else existing_prog

        raw_l1 = str(t.get("l1_name") or "").strip()
        raw_l2 = str(t.get("l2_name") or "").strip()
        cat_nm = str(t.get("category_name") or "")
        col1 = (raw_l1 or cat_nm) if gk == "annual" else meeting_col1_label
        col2 = (raw_l2 or cat_nm) if gk == "annual" else str(seq_idx)
        cls_label = f"{col1} / {col2}" if gk == "annual" else f"第 {seq_idx} 项"
        resp_label = "、".join(resp_short)

        if not merged_prog:
            miss_names = "、".join(m["dept_short"] for m in missing_depts) or resp_label
            has_submitted_empty = any(
                m["report_status"] in ("submitted", "merged") for m in missing_depts
            )
            reason_txt = (
                f"{miss_names} 未填报进展，保留台账既有记录"
                if has_submitted_empty
                else f"{miss_names} 尚未提交本期报告，保留台账既有记录"
            )
            empty_items.append(
                {
                    "task_id": tid,
                    "code": str(t.get("code") or ""),
                    "display_code": disp_code,
                    "title": str(t.get("title") or ""),
                    "group_kind": gk,
                    "resp_dept_label": resp_label,
                    "dept_name": miss_names,
                    "existing_progress": existing_prog,
                    "reason": reason_txt,
                }
            )

        return {
            "seq": seq_idx,
            "task_id": tid,
            "code": str(t.get("code") or ""),
            "display_code": disp_code,
            "group_kind": gk,
            "category_id": t.get("category_id"),
            "category_name": cat_nm,
            "l1_name": raw_l1 or cat_nm,
            "l2_name": raw_l2 or cat_nm,
            "classify_label": cls_label,
            "assign_date": str(t.get("assign_date") or ""),
            "deadline": str(t.get("deadline") or ""),
            "title": str(t.get("title") or ""),
            "col1": col1,
            "col2": col2,
            "col3": str(t.get("title") or ""),
            "col4": resp_label,
            "col5": effective_prog,
            "resp_dept_label": resp_label,
            "resp_full_label": "、".join(resp_full),
            "coop_dept_label": "、".join(coop_short),
            "coop_full_label": "、".join(coop_full),
            "merged_progress": merged_prog,
            "existing_progress": existing_prog,
            "effective_progress": effective_prog,
            "will_update": bool(merged_prog),
            "contributing_depts": contribs,
            "missing_depts": missing_depts,
            "extra": _jload_dict(t.get("extra")),
        }

    annual_rows = [
        _build_task_merge_row(t, idx, "annual")
        for idx, t in enumerate(annual_tasks, start=1)
    ]
    meeting_rows = [
        _build_task_merge_row(t, idx, "meeting")
        for idx, t in enumerate(meeting_tasks, start=1)
    ]
    all_rows = [*annual_rows, *meeting_rows]

    merged_dept_cnt = sum(1 for d in departments_out if d["status"] == "merged")
    submitted_dept_cnt = sum(1 for d in departments_out if d["status"] == "submitted")
    pending_head_dept_cnt = sum(1 for d in departments_out if d["status"] == "pending_head")
    rejected_dept_cnt = sum(1 for d in departments_out if d["status"] == "rejected")
    pending_dept_cnt = sum(
        1
        for d in departments_out
        if d["status"] in ("draft", "editing", "pending_head") and d["task_count"] > 0
    )
    will_write_cnt = sum(1 for r in all_rows if r["will_update"])
    empty_cnt = len(empty_items)

    summary_stats = {
        "merged_dept_count": merged_dept_cnt,
        "submitted_dept_count": submitted_dept_cnt,
        "pending_head_dept_count": pending_head_dept_cnt,
        "pending_dept_count": pending_dept_cnt,
        "rejected_dept_count": rejected_dept_cnt,
        "will_write_task_count": will_write_cnt,
        "writable_task_count": will_write_cnt,
        "empty_progress_count": empty_cnt,
        "empty_task_count": empty_cnt,
        "total_task_count": len(all_rows),
        "annual_task_count": len(annual_rows),
        "meeting_task_count": len(meeting_rows),
        "total_dept_count": len(departments_out),
    }

    m_by = issue_meta["merged_by"]
    return {
        "period_type": pt,
        "period": norm_key,
        "month": norm_key,
        "period_label": meta["period_label"],
        "doc_title": meta["doc_title"],
        "doc_subtitle": meta["doc_subtitle"],
        **issue_meta,
        "merged_by_name": rnames.get(m_by, m_by) if m_by else "",
        **summary_stats,
        "summary": summary_stats,
        "stats": summary_stats,
        "departments": departments_out,
        "department_stats": departments_out,
        "annual_rows": annual_rows,
        "annual_items": annual_rows,
        "meeting_rows": meeting_rows,
        "meeting_items": meeting_rows,
        "empty_items": empty_items,
    }


def execute_period_merge(
    conn,
    period_type: str,
    norm_key: str,
    *,
    actor: str,
    sync_to_ledger: bool = True,
    real_names: dict[str, str] | None = None,
) -> tuple[dict | None, str | None, int]:
    """执行跨部门合并：
    1) 将本期已提交（submitted）报告标记为已合并（merged）；
    2) 更新 sup_mreport_issues（merged_at, merged_by, merged_stale=false, merged_stale_reason=''）；
    3) 当 sync_to_ledger=True 时，将贡献进展同步至 sup_task_depts.progress_note 与 sup_tasks.progress（空进展绝不覆盖原台账）；
    4) 自动记录 merge 快照。
    """
    preview = build_period_merge_preview(conn, period_type, norm_key, real_names=real_names)
    issue_id = preview["issue_id"]
    if not issue_id:
        return None, "期次记录不存在", 404

    eligible_depts = [
        d for d in preview["departments"] if d["status"] in ("submitted", "merged")
    ]
    if not eligible_depts:
        return None, "当前期次尚无已提交的部门报告，请待部门提交后再执行合并", 409

    insp = sa.inspect(conn)
    now_iso = _now_iso()
    mr_cols = {c["name"] for c in insp.get_columns("sup_mreports")}

    submitted_rows = conn.execute(
        text("SELECT id, version FROM sup_mreports WHERE issue_id = :i AND status = 'submitted'"),
        {"i": int(issue_id)},
    ).mappings().all()

    for sr in submitted_rows:
        new_ver = int(sr.get("version") or 1) + 1
        sets = ["status = 'merged'"]
        params: dict = {"id": int(sr["id"])}
        if "approved_by" in mr_cols:
            sets.append("approved_by = :aby")
            params["aby"] = actor
        if "approved_at" in mr_cols:
            sets.append("approved_at = :aat")
            params["aat"] = now_iso
        if "version" in mr_cols:
            sets.append("version = :ver")
            params["ver"] = new_ver
        if "updated_by" in mr_cols:
            sets.append("updated_by = :uby")
            params["uby"] = actor
        if "updated_at" in mr_cols:
            sets.append("updated_at = :uat")
            params["uat"] = now_iso
        conn.execute(
            text(f"UPDATE sup_mreports SET {', '.join(sets)} WHERE id = :id"),
            params,
        )

    iss_cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
    iss_sets = []
    iss_params: dict = {"i": int(issue_id)}
    if "merged_at" in iss_cols:
        iss_sets.append("merged_at = :mat")
        iss_params["mat"] = now_iso
    if "merged_by" in iss_cols:
        iss_sets.append("merged_by = :mby")
        iss_params["mby"] = actor
    if "merged_stale" in iss_cols:
        iss_sets.append("merged_stale = :ms")
        iss_params["ms"] = False
    if "merged_stale_reason" in iss_cols:
        iss_sets.append("merged_stale_reason = :msr")
        iss_params["msr"] = ""
    if iss_sets:
        conn.execute(
            text(f"UPDATE sup_mreport_issues SET {', '.join(iss_sets)} WHERE id = :i"),
            iss_params,
        )

    synced_tasks = 0
    mismatch_hints: list[dict] = []
    all_rows = [*preview["annual_rows"], *preview["meeting_rows"]]
    if sync_to_ledger and insp.has_table("sup_tasks") and insp.has_table("sup_task_depts"):
        ensure_v32_mreport_schema(conn)
        td_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_task_depts")}
        dept_name_cache: dict[int, str] = {}
        from app.tasks_flow import recompute_task_aggregates

        for row in all_rows:
            if not row["merged_progress"]:
                continue
            tid = int(row["task_id"])
            for c in row["contributing_depts"]:
                if not c["progress"]:
                    continue
                _, hint = _apply_single_branch_mreport_sync(
                    conn,
                    task_id=tid,
                    dept_id=int(c["dept_id"]),
                    role_kind=str(c["kind"] or "resp"),
                    note_text=str(c["progress"]),
                    sync_pct=None,
                    actor=actor,
                    period_label=preview["period_label"],
                    now_iso=now_iso,
                    td_cols=td_cols,
                    dept_name_cache=dept_name_cache,
                )
                if hint is not None:
                    mismatch_hints.append(hint)
            recompute_task_aggregates(conn, tid)
            # 以跨部门标准格式（单部门裸进展 / 多部门【简称】进展换行）写回总表执行情况
            conn.execute(
                text("UPDATE sup_tasks SET progress = :mp WHERE id = :t"),
                {"mp": row["merged_progress"], "t": tid},
            )
            synced_tasks += 1

    snap = create_issue_snapshot(
        conn,
        int(issue_id),
        "merge",
        actor=actor,
        summary=f"合并 {preview['period_label']} 报告（{len(eligible_depts)} 个部门，更新 {preview['will_write_task_count']} 项重点工作）",
    )

    refreshed = build_period_merge_preview(conn, period_type, norm_key, real_names=real_names)
    return (
        {
            "ok": True,
            "issue_id": int(issue_id),
            "period_type": refreshed["period_type"],
            "period": refreshed["period"],
            "merged_at": now_iso,
            "merged_by": actor,
            "merged_stale": False,
            "merged_stale_reason": "",
            "newly_merged_count": len(submitted_rows),
            "merged_report_count": refreshed["merged_dept_count"],
            "merged_dept_count": refreshed["merged_dept_count"],
            "synced_task_count": synced_tasks,
            "status_mismatch_hints": mismatch_hints,
            "snapshot_id": snap["id"] if snap else None,
            "preview": refreshed,
        },
        None,
        200,
    )


def _merge_vertical_cells(ws, start_data_row: int, values: list[str], col_idx: int, group_keys: list[str] | None = None) -> None:
    n = len(values)
    i = 0
    while i < n:
        val = values[i].strip()
        gk = group_keys[i].strip() if group_keys else val
        j = i + 1
        if val:
            while (
                j < n
                and values[j].strip() == val
                and (not group_keys or group_keys[j].strip() == gk)
            ):
                j += 1
            if j - i > 1:
                ws.merge_cells(
                    start_row=start_data_row + i,
                    start_column=col_idx,
                    end_row=start_data_row + j - 1,
                    end_column=col_idx,
                )
        i = j


def load_source_backfill_payload(
    conn, all_rows: list[dict]
) -> tuple[bytes, list[dict]] | None:
    """在短事务内读取源分解表原件字节与匹配的回填行，使后续 openpyxl 样式复制完全脱离数据库事务。"""
    source_rows = [
        r
        for r in all_rows
        if isinstance(r.get("extra"), dict) and r["extra"].get("_source_row")
    ]
    if not source_rows:
        return None

    insp = sa.inspect(conn)
    if not insp.has_table("sup_imports"):
        return None
    imp_cols = {c["name"] for c in insp.get_columns("sup_imports")}
    if "raw_xlsx_b64" not in imp_cols:
        return None

    # 优先从年度重点工作任务解析关联的源分解表 import_id，防止多源导入跨表行号串位
    annual_src = [r for r in source_rows if r.get("group_kind") == "annual"]
    preferred_src = annual_src or source_rows
    req_imp_id = next(
        (
            r["extra"].get("_import_id") or r["extra"].get("import_id")
            for r in preferred_src
            if r["extra"].get("_import_id") or r["extra"].get("import_id")
        ),
        None,
    )

    cat_sel = ", category_id" if "category_id" in imp_cols else ""
    imp_row = None
    if req_imp_id:
        imp_row = conn.execute(
            text(f"SELECT id, raw_xlsx_b64{cat_sel} FROM sup_imports WHERE id = :i"),
            {"i": int(req_imp_id)},
        ).mappings().first()

    if not imp_row or not imp_row.get("raw_xlsx_b64"):
        cat_ids = sorted({int(r["category_id"]) for r in preferred_src if r.get("category_id")})
        if cat_ids and "category_id" in imp_cols:
            imp_row = conn.execute(
                text(
                    f"SELECT id, raw_xlsx_b64{cat_sel} FROM sup_imports"
                    " WHERE category_id = :cid AND raw_xlsx_b64 IS NOT NULL AND raw_xlsx_b64 != ''"
                    " ORDER BY id DESC LIMIT 1"
                ),
                {"cid": cat_ids[0]},
            ).mappings().first()
        if not imp_row or not imp_row.get("raw_xlsx_b64"):
            imp_row = conn.execute(
                text(
                    f"SELECT id, raw_xlsx_b64{cat_sel} FROM sup_imports"
                    " WHERE raw_xlsx_b64 IS NOT NULL AND raw_xlsx_b64 != ''"
                    " ORDER BY id DESC LIMIT 1"
                )
            ).mappings().first()

    if not imp_row or not imp_row.get("raw_xlsx_b64"):
        return None

    resolved_imp_id = int(imp_row["id"])
    resolved_cat_id = imp_row.get("category_id")
    raw_b64 = imp_row["raw_xlsx_b64"]

    # 严格仅回填属于该同一导入源（或同一类别且无跨源 _import_id）的任务行
    matched_rows = []
    for r in source_rows:
        ext = r.get("extra") or {}
        r_imp = ext.get("_import_id") or ext.get("import_id")
        if r_imp is not None and str(r_imp).strip() != "":
            try:
                if int(r_imp) == resolved_imp_id:
                    matched_rows.append(r)
            except (TypeError, ValueError):
                continue
        elif resolved_cat_id is not None and r.get("category_id") is not None:
            if int(r["category_id"]) == int(resolved_cat_id):
                matched_rows.append(r)
        else:
            matched_rows.append(r)

    if not matched_rows:
        return None

    try:
        raw_bytes = base64.b64decode(str(raw_b64))
    except Exception:
        return None
    return raw_bytes, matched_rows


def _append_source_backfill_sheet_from_payload(
    wb: Workbook, payload: tuple[bytes, list[dict]] | None
) -> bool:
    if not payload:
        return False
    raw_bytes, matched_rows = payload
    cap_r = xlsx_max_rows()
    cap_c = xlsx_max_cols()
    cap_empty = xlsx_max_empty_streak()
    try:
        src_wb = openpyxl.load_workbook(io.BytesIO(raw_bytes))
    except Exception:
        return False

    try:
        src_ws = src_wb.active
        scan_r = min(src_ws.max_row or 0, cap_r)
        scan_c = min(src_ws.max_column or 0, cap_c)
        if scan_r <= 0 or scan_c <= 0:
            return False

        prog_col = None
        header_row = None
        for hr in range(1, min(8, scan_r) + 1):
            for hc in range(1, scan_c + 1):
                val = str(src_ws.cell(hr, hc).value or "").strip()
                if val in ("执行情况", "完成情况", "工作进展"):
                    prog_col = hc
                    header_row = hr
                    break
            if prog_col is not None:
                break

        if prog_col is None or header_row is None:
            return False

        # 探测实际有效数据区边界（连续空行熔断 + 覆盖已匹配 _source_row），防 1_048_576 格式化空行 OOM
        eff_max_r = header_row
        eff_max_c = prog_col
        empty_streak = 0
        for r_idx, row_vals in enumerate(
            src_ws.iter_rows(
                min_row=1,
                max_row=scan_r,
                min_col=1,
                max_col=scan_c,
                values_only=True,
            ),
            start=1,
        ):
            row_non_empty = False
            for c_idx, val in enumerate(row_vals, start=1):
                if val not in (None, ""):
                    row_non_empty = True
                    if c_idx > eff_max_c:
                        eff_max_c = c_idx
            if row_non_empty:
                eff_max_r = max(eff_max_r, r_idx)
                empty_streak = 0
            else:
                empty_streak += 1
                if empty_streak > cap_empty:
                    break

        for r in matched_rows:
            try:
                s_row = int(r["extra"]["_source_row"])
            except (TypeError, ValueError):
                continue
            if header_row < s_row <= scan_r:
                eff_max_r = max(eff_max_r, s_row)

        dst_ws = wb.create_sheet("源分解表回填")
        for r_i in range(1, eff_max_r + 1):
            if src_ws.row_dimensions[r_i].height is not None:
                dst_ws.row_dimensions[r_i].height = src_ws.row_dimensions[r_i].height
            for c_i in range(1, eff_max_c + 1):
                sc = src_ws.cell(r_i, c_i)
                if isinstance(sc, MergedCell):
                    dc = dst_ws.cell(r_i, c_i)
                else:
                    dc = dst_ws.cell(r_i, c_i, value=sc.value)
                if sc.has_style:
                    dc.font = copy(sc.font)
                    dc.border = copy(sc.border)
                    dc.fill = copy(sc.fill)
                    dc.number_format = sc.number_format
                    dc.alignment = copy(sc.alignment)

        for col_letter, dim in src_ws.column_dimensions.items():
            if dim.width is not None:
                dst_ws.column_dimensions[col_letter].width = dim.width

        for m_range in src_ws.merged_cells.ranges:
            if m_range.max_row <= eff_max_r and m_range.max_col <= eff_max_c:
                dst_ws.merge_cells(str(m_range))

        header_bottom_row = header_row
        for mr in dst_ws.merged_cells.ranges:
            if mr.min_row <= header_row <= mr.max_row and mr.min_col <= prog_col <= mr.max_col:
                header_bottom_row = max(header_bottom_row, mr.max_row)

        for r in matched_rows:
            try:
                s_row = int(r["extra"]["_source_row"])
            except (TypeError, ValueError):
                continue
            if s_row <= header_bottom_row or s_row > dst_ws.max_row:
                continue
            if not r["effective_progress"]:
                continue
            target_cell = dst_ws.cell(s_row, prog_col)
            if isinstance(target_cell, MergedCell):
                enclosing = next(
                    (
                        mr
                        for mr in dst_ws.merged_cells.ranges
                        if mr.min_row <= s_row <= mr.max_row and mr.min_col <= prog_col <= mr.max_col
                    ),
                    None,
                )
                if enclosing is None or enclosing.min_row <= header_bottom_row:
                    continue
                target_cell = dst_ws.cell(enclosing.min_row, enclosing.min_col)
            target_cell.value = r["effective_progress"]

        return True
    finally:
        src_wb.close()


def _try_append_source_backfill_sheet(wb: Workbook, conn, all_rows: list[dict]) -> bool:
    """若任务关联了含 raw_xlsx_b64 的导入源分解表且 extra._source_row 存在，附加「源分解表回填」页签。"""
    return _append_source_backfill_sheet_from_payload(
        wb, load_source_backfill_payload(conn, all_rows)
    )


def build_merged_workbook_bytes(
    conn,
    preview: dict,
    *,
    backfill_payload: tuple[bytes, list[dict]] | None = None,
    backfill_preloaded: bool = False,
) -> bytes:
    """生成多页签合并总表 Excel：
    - Sheet 1: 年度重点工作合并总表（含一二级分类纵向合并 + 合并后执行情况）
    - Sheet 2: 例会及临时工作汇总表
    - Sheet 3: 各部门报送状态
    - Sheet 4 (可选): 源分解表回填（当存在上传分解表原件与 _source_row 时自动附加）
    """
    wb = Workbook()
    period_label = preview["period_label"]

    # Sheet 1: 年度重点工作合并总表
    ws1 = wb.active
    ws1.title = "年度重点工作合并总表"
    h1 = [
        "序号",
        "展示编号",
        "Ⅰ级分类",
        "Ⅱ级分类",
        "任务内容",
        "主办/牵头部门（中心）",
        "会办/配合部门（中心）",
        "完成时限",
        "执行情况",
    ]
    w1 = [6.0, 14.0, 18.0, 20.0, 38.0, 20.0, 18.0, 13.0, 46.0]
    ws1.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(h1))
    ws1.cell(1, 1, value=f"{period_label}年度重点工作合并总表").font = _XL_SONG_TITLE
    ws1.cell(1, 1).alignment = _XL_CENTER
    ws1.row_dimensions[1].height = 28
    ws1.row_dimensions[2].height = 26
    for ci, hdr in enumerate(h1, start=1):
        ws1.cell(1, ci).border = _XL_THIN
        c = ws1.cell(2, ci, value=hdr)
        c.font = _XL_SONG_HEADER
        c.fill = _XL_HEADER_FILL
        c.alignment = _XL_CENTER
        c.border = _XL_THIN
        ws1.column_dimensions[get_column_letter(ci)].width = w1[ci - 1]

    ann_rows = preview["annual_rows"]
    for idx, r in enumerate(ann_rows, start=1):
        rn = idx + 2
        vals = [
            idx,
            r["display_code"],
            r["col1"],
            r["col2"],
            r["title"],
            r["resp_dept_label"],
            r["coop_dept_label"],
            r["deadline"],
            r["effective_progress"],
        ]
        for ci, v in enumerate(vals, start=1):
            c = ws1.cell(rn, ci, value=v)
            c.font = _XL_SONG
            c.border = _XL_THIN
            c.alignment = _XL_CENTER if ci in {1, 2, 3, 4, 6, 7, 8} else _XL_LEFT

    if len(ann_rows) > 1:
        col1_vals = [r["col1"] for r in ann_rows]
        col2_vals = [r["col2"] for r in ann_rows]
        _merge_vertical_cells(ws1, 3, col1_vals, 3)
        _merge_vertical_cells(ws1, 3, col2_vals, 4, group_keys=col1_vals)

    # Sheet 2: 例会及临时工作汇总表
    ws2 = wb.create_sheet("例会及临时工作汇总表")
    h2 = [
        "序号",
        "展示编号",
        "交办时间",
        "任务内容",
        "主办/牵头部门（中心）",
        "会办/配合部门（中心）",
        "完成时限",
        "执行情况",
    ]
    w2 = [6.0, 14.0, 13.0, 40.0, 20.0, 18.0, 13.0, 46.0]
    ws2.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(h2))
    ws2.cell(1, 1, value=f"{period_label}例会及临时工作汇总表").font = _XL_SONG_TITLE
    ws2.cell(1, 1).alignment = _XL_CENTER
    ws2.row_dimensions[1].height = 28
    ws2.row_dimensions[2].height = 26
    for ci, hdr in enumerate(h2, start=1):
        ws2.cell(1, ci).border = _XL_THIN
        c = ws2.cell(2, ci, value=hdr)
        c.font = _XL_SONG_HEADER
        c.fill = _XL_HEADER_FILL
        c.alignment = _XL_CENTER
        c.border = _XL_THIN
        ws2.column_dimensions[get_column_letter(ci)].width = w2[ci - 1]

    for idx, r in enumerate(preview["meeting_rows"], start=1):
        rn = idx + 2
        vals = [
            idx,
            r["display_code"],
            r["assign_date"],
            r["title"],
            r["resp_dept_label"],
            r["coop_dept_label"],
            r["deadline"],
            r["effective_progress"],
        ]
        for ci, v in enumerate(vals, start=1):
            c = ws2.cell(rn, ci, value=v)
            c.font = _XL_SONG
            c.border = _XL_THIN
            c.alignment = _XL_CENTER if ci in {1, 2, 3, 5, 6, 7} else _XL_LEFT

    # Sheet 3: 各部门报送状态
    ws3 = wb.create_sheet("各部门报送状态")
    h3 = [
        "序号",
        "部门（中心）",
        "报送状态",
        "主办事项数",
        "配合事项数",
        "进展填写完成度",
        "正文章节完成度",
        "提交/更新时间",
    ]
    w3 = [6.0, 22.0, 14.0, 12.0, 12.0, 16.0, 16.0, 22.0]
    ws3.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(h3))
    ws3.cell(1, 1, value=f"{period_label}各部门报送及合并状态").font = _XL_SONG_TITLE
    ws3.cell(1, 1).alignment = _XL_CENTER
    ws3.row_dimensions[1].height = 28
    ws3.row_dimensions[2].height = 26
    for ci, hdr in enumerate(h3, start=1):
        ws3.cell(1, ci).border = _XL_THIN
        c = ws3.cell(2, ci, value=hdr)
        c.font = _XL_SONG_HEADER
        c.fill = _XL_HEADER_FILL
        c.alignment = _XL_CENTER
        c.border = _XL_THIN
        ws3.column_dimensions[get_column_letter(ci)].width = w3[ci - 1]

    for idx, d in enumerate(preview["departments"], start=1):
        rn = idx + 2
        vals = [
            idx,
            d["dept_name"],
            d["status_label"],
            d["resp_count"],
            d["coop_count"],
            f"{d['filled_progress_count']}/{d['total_progress_count']}",
            f"{d['filled_sections_count']}/{d['total_sections_count']}",
            d["submitted_at"] or d["updated_at"] or "",
        ]
        for ci, v in enumerate(vals, start=1):
            c = ws3.cell(rn, ci, value=v)
            c.font = _XL_SONG
            c.border = _XL_THIN
            c.alignment = _XL_CENTER if ci != 2 else _XL_LEFT

    if backfill_preloaded:
        _append_source_backfill_sheet_from_payload(wb, backfill_payload)
    elif conn is not None:
        _try_append_source_backfill_sheet(
            wb, conn, [*preview["annual_rows"], *preview["meeting_rows"]]
        )

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def sanitize_zip_entry_name(raw_name: str) -> str:
    cleaned = sanitize_filename(raw_name, fallback="部门工作情况汇报")
    cleaned = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]+', "_", cleaned).strip(". ")
    return cleaned or "部门工作情况汇报"


def prepare_all_words_zip_items(
    conn,
    period_type: str,
    norm_key: str,
    *,
    include_empty: bool = False,
) -> tuple[list[tuple[str, dict]], dict]:
    """在短事务内准备本期各部门 Word 渲染所需的全部纯内存数据，避免 python-docx 与 ZIP 压缩占用数据库连接。"""
    from app.mreports import (
        format_period_meta,
        get_dept_mreport_branches,
        normalize_period_type,
        prepare_single_mreport_docx_data,
    )

    pt = normalize_period_type(period_type, norm_key)
    meta = format_period_meta(pt, norm_key)

    insp = sa.inspect(conn)
    iss_cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
    dept_cols = {c["name"] for c in insp.get_columns("departments")}
    sort_expr = "d.sort_no" if "sort_no" in dept_cols else "m.dept_id"
    pt_col = ", i.period_type" if "period_type" in iss_cols else ""

    iss_win_cols = "".join(
        f", i.{c}" for c in ("stats_from", "stats_to", "template_docx_b64") if c in iss_cols
    )
    sql = (
        f"SELECT m.*, i.month, i.template_id{pt_col}{iss_win_cols}, d.name AS dept_name"
        " FROM sup_mreports m"
        " JOIN sup_mreport_issues i ON i.id = m.issue_id"
        " JOIN departments d ON d.id = m.dept_id"
        " WHERE d.enabled = true AND i.month = :m"
    )
    params: dict = {"m": norm_key}
    if "period_type" in iss_cols:
        sql += " AND i.period_type = :pt"
        params["pt"] = pt
    sql += f" ORDER BY {sort_expr}, m.dept_id"

    rows = conn.execute(text(sql), params).mappings().all()

    items: list[tuple[str, dict]] = []
    used_names: set[str] = set()
    for r in rows:
        did = int(r["dept_id"])
        st = str(r.get("status") or "draft")
        task_cnt = len(
            get_dept_mreport_branches(
                conn,
                did,
                norm_key,
                period_type=pt,
                stats_from=str(r.get("stats_from") or ""),
                stats_to=str(r.get("stats_to") or ""),
            )
        )
        if not (
            include_empty
            or task_cnt > 0
            or st in ("editing", "pending_head", "submitted", "merged")
        ):
            continue

        prepared = prepare_single_mreport_docx_data(conn, r, pt=pt, meta=meta)
        base_fn = sanitize_zip_entry_name(
            f"{meta['period_label']}{meta['doc_title']}（{r['dept_name']}）"
        )
        fn = f"{base_fn}.docx"
        suffix = 2
        while fn in used_names:
            fn = f"{base_fn}_{suffix}.docx"
            suffix += 1
        used_names.add(fn)
        items.append((fn, prepared))

    return items, meta


def render_all_words_zip_bytes(items: list[tuple[str, dict]]) -> bytes:
    """脱离数据库事务执行各部门 Word 渲染与 ZIP 归档打包。"""
    from app.mreports import render_prepared_mreport_docx

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fn, prepared in items:
            docx_bytes = render_prepared_mreport_docx(prepared)
            zf.writestr(fn, docx_bytes)
    return buf.getvalue()


def build_all_words_zip_bytes(
    conn,
    period_type: str,
    norm_key: str,
    *,
    include_empty: bool = False,
) -> tuple[bytes, dict]:
    """将本期有事项或已编辑/提交/合并（或 include_empty=True 时全部启用部门）的公文 Word 报告打包为 .zip。"""
    items, meta = prepare_all_words_zip_items(
        conn, period_type, norm_key, include_empty=include_empty
    )
    return render_all_words_zip_bytes(items), meta


def compute_previous_period_key(period_type: str, norm_key: str) -> str:
    """计算紧邻上一周期键（YYYY-MM -> 上一月；YYYY-Wnn -> 上一 ISO 周）。"""
    pt = str(period_type or "monthly").strip().lower()
    pk = str(norm_key or "").strip().upper()
    if pt == "weekly":
        m = re.fullmatch(r"(\d{4})-W(\d{2})", pk)
        if m:
            y, w = int(m.group(1)), int(m.group(2))
            prev_mon = datetime.date.fromisocalendar(y, w, 1) - datetime.timedelta(days=7)
            py, pw, _ = prev_mon.isocalendar()
            return f"{py:04d}-W{pw:02d}"
        return ""

    m = re.fullmatch(r"(\d{4})-(\d{2})", pk)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
        if mo <= 1:
            return f"{y - 1:04d}-12"
        return f"{y:04d}-{mo - 1:02d}"
    return ""


_PLAN_PREFIX_STRIP_RE = re.compile(
    r"^(?:[（(]\d+[）)]|\d+[.、．]|[一二三四五六七八九十]+[是、.．]|[①②③④⑤⑥⑦⑧⑨⑩]|[-•·])\s*"
)
_PLAN_SUBITEM_HEAD_RE = re.compile(r"^(?:[（(]\d+[）)]|[①②③④⑤⑥⑦⑧⑨⑩]|[-•·])\s*")
_FULFILL_STOP_BIGRAMS = frozenset(
    {
        "工作",
        "继续",
        "推进",
        "开展",
        "做好",
        "完成",
        "加强",
        "落实",
        "持续",
        "本月",
        "下月",
        "上月",
        "本周",
        "下周",
        "上周",
        "重点",
        "方面",
        "部门",
        "公司",
        "相关",
        "进一步",
        "组织",
        "协调",
        "加快",
        "推动",
        "确保",
        "计划",
        "情况",
        "任务",
        "事项",
    }
)
_DISP_CODE_RE = re.compile(r"DB-\d{4}-\d{3}", re.IGNORECASE)


def _extract_plan_bullet_points(plan_text: str) -> list[str]:
    """从上期第二章（工作计划）正文中抽取实质性计划条目（自动合并方面小标题或跳过空条目）。"""
    raw_lines = [ln.strip() for ln in str(plan_text or "").splitlines() if ln.strip()]
    filtered: list[str] = []
    for ln in raw_lines:
        if ln in ("无", "无。", "暂无", "暂无。") or _is_placeholder_section_text(ln):
            continue
        filtered.append(ln)

    points: list[str] = []
    cur_aspect = ""
    for idx, ln in enumerate(filtered):
        stripped = _PLAN_PREFIX_STRIP_RE.sub("", ln).strip()
        if not stripped or stripped in ("无", "无。"):
            continue
        next_ln = filtered[idx + 1] if idx + 1 < len(filtered) else ""
        is_pure_aspect = (
            len(stripped) <= 16
            and (stripped.endswith("方面") or stripped.endswith("方面：") or stripped.endswith("方面:"))
            and bool(_PLAN_SUBITEM_HEAD_RE.match(next_ln))
        )
        if is_pure_aspect:
            cur_aspect = stripped.rstrip("：:")
            continue
        if _PLAN_SUBITEM_HEAD_RE.match(ln) and cur_aspect and cur_aspect not in stripped:
            points.append(f"{cur_aspect}：{stripped}")
        else:
            if not _PLAN_SUBITEM_HEAD_RE.match(ln):
                cur_aspect = ""
            if len(stripped) >= 4:
                points.append(stripped)
    return points


def _tokenize_fulfillment_text(text_val: str) -> set[str]:
    """提取中文二元词组与数字英文标识词集合，用于跨期计划与本期实绩高信噪比匹配。"""
    s = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]+", " ", str(text_val or ""))
    tokens: set[str] = set()
    for part in s.split():
        if re.fullmatch(r"[A-Za-z0-9_-]{2,}", part):
            tokens.add(part.upper())
            continue
        cjk = "".join(ch for ch in part if "\u4e00" <= ch <= "\u9fff")
        if len(cjk) == 2 and cjk not in _FULFILL_STOP_BIGRAMS:
            tokens.add(cjk)
        elif len(cjk) >= 3:
            for i in range(len(cjk) - 1):
                bg = cjk[i : i + 2]
                if bg not in _FULFILL_STOP_BIGRAMS:
                    tokens.add(bg)
    return tokens


def _match_plan_point_against_evidence(point_text: str, evidence_pool: list[str]) -> tuple[bool, str]:
    """判定单条上期计划是否在本期正文/附表进展/台账支线中得到兑现及最佳佐证摘要。"""
    codes_in_point = {m.upper() for m in _DISP_CODE_RE.findall(point_text)}
    core_cjk_runs = [
        run
        for run in re.findall(r"[\u4e00-\u9fff]{4,}", re.sub(r"^[^：:]{2,14}[：:]", "", point_text))
        if run not in ("工作开展情况", "重点工作任务")
    ]
    pt_tokens = _tokenize_fulfillment_text(point_text)

    best_score = 0.0
    best_ev = ""
    for ev in evidence_pool:
        ev_clean = str(ev or "").strip()
        if not ev_clean:
            continue
        ev_upper = ev_clean.upper()
        if codes_in_point and any(cd in ev_upper for cd in codes_in_point):
            return True, ev_clean[:120]

        for run in core_cjk_runs:
            for sub_len in (min(len(run), 6), 5, 4):
                if len(run) >= sub_len:
                    for pos in range(0, len(run) - sub_len + 1):
                        seg = run[pos : pos + sub_len]
                        if seg in ev_clean and seg not in ("重点工作", "工作任务", "工作计划", "推进情况"):
                            return True, ev_clean[:120]

        if pt_tokens:
            ev_tokens = _tokenize_fulfillment_text(ev_clean)
            overlap = len(pt_tokens & ev_tokens)
            ratio = overlap / max(1, min(len(pt_tokens), 8))
            if overlap >= 2 and ratio > best_score:
                best_score = ratio
                best_ev = ev_clean[:120]

    if best_score >= 0.34 and best_ev:
        return True, best_ev
    return False, ""


def build_period_fulfillment_check(
    conn,
    period_type: str,
    norm_key: str,
) -> dict:
    """P2-1 跨期计划兑现核查：自动比对上一期各部门『工作计划』及在途重点任务与本期实际进展。"""
    from app.mreports import (
        _STATS_GUARD_RE,
        _default_tpl_for_period_type,
        _mr_fill_tables,
        _mr_template_cfg,
        ensure_period_mreports,
        format_period_meta,
        get_dept_mreport_branches,
        normalize_period_type,
    )

    pt = normalize_period_type(period_type, norm_key)
    curr_meta = format_period_meta(pt, norm_key)
    prev_key = compute_previous_period_key(pt, norm_key)
    prev_meta = format_period_meta(pt, prev_key) if prev_key else {"period_label": ""}

    ensure_period_mreports(conn, pt, norm_key, actor="system")
    insp = sa.inspect(conn)
    iss_cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}

    def _find_issue(pkey: str):
        if not pkey:
            return None
        if "period_type" in iss_cols:
            return conn.execute(
                text("SELECT * FROM sup_mreport_issues WHERE period_type = :pt AND month = :m LIMIT 1"),
                {"pt": pt, "m": pkey},
            ).mappings().first()
        return conn.execute(
            text("SELECT * FROM sup_mreport_issues WHERE month = :m LIMIT 1"),
            {"m": pkey},
        ).mappings().first()

    curr_issue = _find_issue(norm_key)
    prev_issue = _find_issue(prev_key)
    if not prev_issue:
        return {
            "ok": True,
            "period_type": pt,
            "period": norm_key,
            "period_label": curr_meta["period_label"],
            "prev_period": prev_key,
            "prev_period_label": prev_meta.get("period_label") or prev_key,
            "has_prev_issue": False,
            "summary": {
                "dept_count": 0,
                "total_points": 0,
                "fulfilled_count": 0,
                "unfulfilled_count": 0,
                "fulfillment_pct": 0.0,
            },
            "items": [],
        }

    curr_meta_ext = extract_issue_merge_meta(curr_issue)
    curr_cfg = _mr_template_cfg(
        conn, curr_issue.get("template_id") if curr_issue else None, period_type=pt
    )
    prev_cfg = _mr_template_cfg(conn, prev_issue.get("template_id"), period_type=pt)
    curr_secs_order = curr_cfg.get("sections") or _default_tpl_for_period_type(pt)["sections"]
    prev_secs_order = prev_cfg.get("sections") or _default_tpl_for_period_type(pt)["sections"]

    dept_cols = {c["name"] for c in insp.get_columns("departments")}
    sort_expr = "d.sort_no" if "sort_no" in dept_cols else "m.dept_id"
    prev_reps = conn.execute(
        text(
            f"SELECT m.*, d.name AS dept_name FROM sup_mreports m"
            " JOIN departments d ON d.id = m.dept_id"
            " WHERE m.issue_id = :iid AND d.enabled = true"
            f" ORDER BY {sort_expr}, m.dept_id"
        ),
        {"iid": int(prev_issue["id"])},
    ).mappings().all()

    curr_reps_by_dept: dict[int, dict] = {}
    if curr_issue:
        for cr in conn.execute(
            text("SELECT * FROM sup_mreports WHERE issue_id = :iid"),
            {"iid": int(curr_issue["id"])},
        ).mappings().all():
            curr_reps_by_dept[int(cr["dept_id"])] = dict(cr)

    has_submitted_prev = any(
        str(pr.get("status") or "") in ("submitted", "merged") for pr in prev_reps
    )

    items_out: list[dict] = []
    sum_total = 0
    sum_fulfilled = 0

    for pr in prev_reps:
        prev_st = str(pr.get("status") or "draft")
        if has_submitted_prev and prev_st not in ("submitted", "merged"):
            continue
        did = int(pr["dept_id"])
        dname = str(pr["dept_name"])
        prev_secs = _jload_dict(pr.get("sections"))
        prev_tables = _jload_list(pr.get("tables"))

        plan_sec_key = prev_secs_order[1] if len(prev_secs_order) > 1 else ""
        plan_txt = str(prev_secs.get(plan_sec_key) or "").strip() if plan_sec_key else ""
        if not plan_txt:
            for sk, sv in prev_secs.items():
                if "计划" in str(sk) and str(sv or "").strip():
                    plan_txt = str(sv).strip()
                    break

        plan_bullets = _extract_plan_bullet_points(plan_txt)

        curr_rep = curr_reps_by_dept.get(did) or {}
        curr_st = str(curr_rep.get("status") or "draft")
        curr_secs = _jload_dict(curr_rep.get("sections"))
        curr_tables = _jload_list(curr_rep.get("tables"))
        if curr_st not in ("submitted", "merged"):
            curr_tables = _mr_fill_tables(
                conn,
                curr_cfg,
                did,
                norm_key,
                dname,
                prev_tables=curr_tables,
                period_type=pt,
                preserve_empty_saved=(curr_st != "draft"),
                stats_from=curr_meta_ext["stats_from"],
                stats_to=curr_meta_ext["stats_to"],
            )

        curr_branches = get_dept_mreport_branches(
            conn,
            did,
            norm_key,
            period_type=pt,
            stats_from=curr_meta_ext["stats_from"],
            stats_to=curr_meta_ext["stats_to"],
        )
        branch_by_tid = {int(b["task_id"]): b for b in curr_branches if b.get("task_id")}
        branch_by_code = {str(b["code"]).upper(): b for b in curr_branches if b.get("code")}

        evidence_pool: list[str] = []
        ch1_key = curr_secs_order[0] if curr_secs_order else ""
        ch1_raw = str(curr_secs.get(ch1_key) or "")
        ch1_body = _STATS_GUARD_RE.sub("", ch1_raw).strip()
        for ln in ch1_body.splitlines():
            ln_s = ln.strip()
            if ln_s and not _is_placeholder_section_text(ln_s):
                evidence_pool.append(ln_s)

        curr_row_by_tid: dict[int, dict] = {}
        curr_row_by_code: dict[str, dict] = {}
        for ctb in curr_tables or []:
            if not isinstance(ctb, dict):
                continue
            for crow in ctb.get("rows") or []:
                if not isinstance(crow, dict):
                    continue
                c3 = str(crow.get("col3") or crow.get("任务内容") or "").strip()
                c5 = str(crow.get("col5") if "col5" in crow else (crow.get("工作进展") or "")).strip()
                if c5:
                    evidence_pool.append(f"{c3}：{c5}" if c3 else c5)
                if crow.get("task_id"):
                    try:
                        curr_row_by_tid[int(crow["task_id"])] = crow
                    except (TypeError, ValueError):
                        pass
                cd = str(crow.get("_code") or "").strip().upper()
                if cd:
                    curr_row_by_code[cd] = crow

        for cb in curr_branches:
            if cb.get("progress_note") or cb.get("status_label") == "已完成":
                evidence_pool.append(
                    f"{cb['display_code']} {cb['title']}：{cb.get('progress_note') or cb['status_label']}"
                )

        prev_plan_points: list[dict] = []
        for idx, bp in enumerate(plan_bullets, start=1):
            matched, ev = _match_plan_point_against_evidence(bp, evidence_pool)
            prev_plan_points.append(
                {
                    "index": idx,
                    "text": bp,
                    "matched": matched,
                    "status": "已兑现" if matched else "待核实",
                    "evidence": ev,
                }
            )

        task_deltas: list[dict] = []
        seen_prev_tasks: set[str] = set()
        for ptb in prev_tables or []:
            if not isinstance(ptb, dict):
                continue
            for prow in ptb.get("rows") or []:
                if not isinstance(prow, dict):
                    continue
                p_tid = prow.get("task_id")
                p_code = str(prow.get("_code") or "").strip().upper()
                p_title = str(prow.get("col3") or prow.get("任务内容") or "").strip()
                p_c5 = str(prow.get("col5") if "col5" in prow else (prow.get("工作进展") or "")).strip()
                dedup_k = f"id:{p_tid}" if p_tid else (f"cd:{p_code}" if p_code else f"t:{p_title}")
                if not dedup_k or dedup_k in seen_prev_tasks:
                    continue
                seen_prev_tasks.add(dedup_k)

                p_st_lbl = str(prow.get("status_label") or "")
                if p_st_lbl == "已完成":
                    continue

                crow = None
                br = None
                if p_tid:
                    try:
                        crow = curr_row_by_tid.get(int(p_tid))
                        br = branch_by_tid.get(int(p_tid))
                    except (TypeError, ValueError):
                        pass
                if crow is None and p_code:
                    crow = curr_row_by_code.get(p_code)
                if br is None and p_code:
                    br = branch_by_code.get(p_code)

                curr_c5 = str(
                    (crow or {}).get("col5")
                    if (crow and "col5" in crow)
                    else ((crow or {}).get("工作进展") or (br or {}).get("progress_note") or "")
                ).strip()
                curr_st_lbl = str((br or {}).get("status_label") or (crow or {}).get("status_label") or "推进中")
                is_done = curr_st_lbl == "已完成" or (br or {}).get("line_status") in ("line_completed", "archived")
                progressed = bool(is_done or (curr_c5 and curr_c5 != p_c5))
                task_deltas.append(
                    {
                        "task_id": int(p_tid) if p_tid else ((br or {}).get("task_id")),
                        "display_code": str(prow.get("display_code") or (br or {}).get("display_code") or ""),
                        "title": p_title or str((br or {}).get("title") or ""),
                        "prev_progress": p_c5,
                        "curr_progress": curr_c5,
                        "status_label": curr_st_lbl,
                        "is_completed": is_done,
                        "progressed": progressed,
                    }
                )

        if not prev_plan_points and not task_deltas:
            continue

        if prev_plan_points:
            f_cnt = sum(1 for p in prev_plan_points if p["matched"])
            tot_cnt = len(prev_plan_points)
        else:
            f_cnt = sum(1 for td in task_deltas if td["progressed"])
            tot_cnt = len(task_deltas)
        unf_cnt = max(0, tot_cnt - f_cnt)
        pct = round(100.0 * f_cnt / tot_cnt, 1) if tot_cnt > 0 else 0.0

        sum_total += tot_cnt
        sum_fulfilled += f_cnt
        items_out.append(
            {
                "dept_id": did,
                "dept_name": dname,
                "prev_status": prev_st,
                "curr_status": curr_st,
                "prev_plan_points": prev_plan_points,
                "task_deltas": task_deltas,
                "fulfilled_count": f_cnt,
                "unfulfilled_count": unf_cnt,
                "total_points": tot_cnt,
                "fulfillment_pct": pct,
            }
        )

    sum_unfulfilled = max(0, sum_total - sum_fulfilled)
    sum_pct = round(100.0 * sum_fulfilled / sum_total, 1) if sum_total > 0 else 0.0
    return {
        "ok": True,
        "period_type": pt,
        "period": norm_key,
        "period_label": curr_meta["period_label"],
        "prev_period": prev_key,
        "prev_period_label": prev_meta.get("period_label") or prev_key,
        "has_prev_issue": True,
        "summary": {
            "dept_count": len(items_out),
            "total_points": sum_total,
            "fulfilled_count": sum_fulfilled,
            "unfulfilled_count": sum_unfulfilled,
            "fulfillment_pct": sum_pct,
        },
        "items": items_out,
    }


def build_baseline_master_sections(preview: dict, dept_reports: list[dict]) -> dict[str, str]:
    """当尚未保存 AI 统稿草稿但直接导出《公司级综合总报告.docx》时，基于真实合并数据组装事实基线正文（非 AI 假兜底）。"""
    p_lbl = preview.get("period_label") or preview.get("period") or ""
    tot_t = int(preview.get("total_task_count") or 0)
    ann_t = int(preview.get("annual_task_count") or 0)
    mtg_t = int(preview.get("meeting_task_count") or 0)
    sub_d = int(preview.get("submitted_dept_count") or 0) + int(preview.get("merged_dept_count") or 0)
    pend_d = int(preview.get("pending_dept_count") or 0)
    upd_t = int(preview.get("will_write_task_count") or 0)

    ch1 = (
        f"{p_lbl}全公司共跟踪重点督办工作{tot_t}项（其中年度重点工作{ann_t}项，例会及临时重点工作{mtg_t}项）。"
        f"截至目前，已报送/合并{sub_d}个部门（中心），待报送{pend_d}个部门（中心），本期汇总更新进展{upd_t}项。（详见附表）"
    )
    highlights: list[str] = []
    problems: list[str] = []
    plans: list[str] = []
    for dr in dept_reports:
        dnm = dr.get("dept_name") or ""
        secs = dr.get("sections") or {}
        vals = list(secs.values())
        if len(vals) >= 1 and str(vals[0] or "").strip():
            first_lines = [
                ln.strip()
                for ln in str(vals[0]).splitlines()
                if ln.strip() and "详见附表" not in ln
            ]
            if first_lines:
                highlights.append(f"【{dnm}】{first_lines[0]}")
        if len(vals) >= 2 and str(vals[1] or "").strip() and str(vals[1]).strip() not in ("无", "无。"):
            plan_lines = [ln.strip() for ln in str(vals[1]).splitlines() if ln.strip()]
            if plan_lines:
                plans.append(f"【{dnm}】{plan_lines[0]}")
        for idx in (2, 3):
            if len(vals) > idx:
                v_txt = str(vals[idx] or "").strip()
                if v_txt and v_txt not in ("无", "无。"):
                    problems.append(f"【{dnm}】{v_txt.splitlines()[0].strip()}")

    return {
        MASTER_MREPORT_SECTION_TITLES[0]: ch1,
        MASTER_MREPORT_SECTION_TITLES[1]: "\n".join(highlights) if highlights else "详见附表各重点工作推进情况。",
        MASTER_MREPORT_SECTION_TITLES[2]: "\n".join(problems) if problems else "无。",
        MASTER_MREPORT_SECTION_TITLES[3]: "\n".join(plans) if plans else "按计划持续推进各项年度及例会重点工作。",
    }
