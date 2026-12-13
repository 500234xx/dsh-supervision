"""督办 2.5.0 核心引擎：
1. 柔性日期归一化（年月自动折算月末日、空下达日默认导入日）；
2. 分管/牵头领导与主办部门按序 1 对 1 配对（1 人全覆盖 / 数量不匹配预警）；
3. 完成标准后台隐式子时间节点提取（零手工表单，驱动日历与滞后提醒）；
4. 14 列标准大表统一导出 → 线下修订/打分 → 左右分栏 Diff 回导与一键回滚（sup_ledger_revisions）；
5. 专责全景台账勾选柔性发起填报（batch-dispatch-report）；
6. 全角色可选月紧凑工作日历 API（含任务总时限、隐式子标准节点与上月月报「本月工作计划」）。
"""

from __future__ import annotations

import asyncio
import calendar
import datetime
import hashlib
import io
import json
import re
import urllib.parse
import weakref
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
import sqlalchemy as sa
from sqlalchemy import text

from app.auth_org import (
    _has_company_readonly_view,
    _has_leader_role,
    _inspectors,
    _is_admin,
    _is_sup_admin,
    _my_dept_roles,
    _my_supervisor_depts,
    _org_map,
    _real_names_map,
    _require_inspector,
    _require_user,
    _user_member_depts,
)
from app.categories import get_category_row
from app.db import (
    _jload_dict,
    _jload_list,
    _now_iso,
    _safe_date,
    check_content_length_limit,
    engine,
    format_display_code,
    read_upload_bounded,
    today_cn,
)
from app.task_actions import current_natural_period, parse_milestones_col
from app.xlsx_norm import normalize_xlsx

STANDARD_14_HEADERS: tuple[str, ...] = (
    "任务编号",
    "序号",
    "任务名称（一级分类）",
    "任务序号",
    "分项指标（二级分类）",
    "工作要求（任务名称）",
    "重点工作任务分解（完成标准）",
    "任务下达领导",
    "分管/牵头领导",
    "主办/牵头部门（中心）",
    "会办/配合部门（中心）",
    "执行人",
    "任务下达时间（默认表导入时间）",
    "完成时限",
)

SCORING_EXTRA_HEADERS: tuple[str, ...] = (
    "最终评分/等第",
    "考核评语",
    "是否归档",
)

_YM_RE = re.compile(r"^(\d{4})\s*[-/\.年]\s*(\d{1,2})\s*(?:月(?:底|末)?(?:前)?)?$")
_YMD_RE = re.compile(r"^(\d{4})\s*[-/\.年]\s*(\d{1,2})\s*[-/\.月]\s*(\d{1,2})\s*(?:日|号)?(?:前)?$")
_YEAR_END_RE = re.compile(r"^(\d{4})\s*年(?:底|末)(?:前)?$")

_SUB_YMD_RE = re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*(?:日|号)(?:前)?")
_SUB_YM_RE = re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月(?:底|末)?(?:前)?")
_SUB_MD_RE = re.compile(r"(?<!\d)(\d{1,2})\s*月\s*(\d{1,2})\s*(?:日|号)(?:前)?")
_SUB_M_END_RE = re.compile(r"(?<!\d)(\d{1,2})\s*月(?:底|末)(?:前)?")
_SUB_M_ONLY_RE = re.compile(r"(?<!\d)(\d{1,2})\s*月(?:前|份前|完成|前完成|底前)")
_SUB_QUARTER_RE = re.compile(r"(?:第)?([一二三四1234])季度(?:末|底)?(?:前)?")
_Q_MONTH_MAP = {"一": 3, "1": 3, "二": 6, "2": 6, "三": 9, "3": 9, "四": 12, "4": 12}


_V25_SCHEMA_READY: weakref.WeakSet = weakref.WeakSet()


def ensure_v25_schema(conn) -> dict[str, set[str]]:
    """幂等补齐 0034 迁移列与表（进程级按 Engine 对象弱引用缓存，杜绝 GC 后 id() 复用撞车）。"""
    eng_obj = getattr(conn, "engine", conn)
    if eng_obj in _V25_SCHEMA_READY:
        return {}
    insp = sa.inspect(conn)
    out: dict[str, set[str]] = {}
    if insp.has_table("sup_tasks"):
        t_cols = {c["name"] for c in insp.get_columns("sup_tasks")}
        for col in ("item_seq", "final_score", "final_score_note", "deleted_at", "deleted_by"):
            if col not in t_cols:
                conn.execute(text(f"ALTER TABLE sup_tasks ADD COLUMN {col} TEXT"))
                t_cols.add(col)
        if "soft_deleted" not in t_cols:
            conn.execute(text("ALTER TABLE sup_tasks ADD COLUMN soft_deleted BOOLEAN NOT NULL DEFAULT FALSE"))
            t_cols.add("soft_deleted")
        out["sup_tasks"] = t_cols
    if insp.has_table("sup_mreports"):
        m_cols = {c["name"] for c in insp.get_columns("sup_mreports")}
        for col in ("collab_id", "last_synced_at"):
            if col not in m_cols:
                conn.execute(text(f"ALTER TABLE sup_mreports ADD COLUMN {col} TEXT"))
                m_cols.add(col)
        if "collab_rev" not in m_cols:
            conn.execute(text("ALTER TABLE sup_mreports ADD COLUMN collab_rev INTEGER NOT NULL DEFAULT 0"))
            m_cols.add("collab_rev")
        out["sup_mreports"] = m_cols
    if insp.has_table("sup_mreport_issues"):
        i_cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
        for col in (
            "template_docx_b64",
            "template_filename",
            "closed_at",
            "closed_by",
            "initiated_by",
            "initiated_at",
        ):
            if col not in i_cols:
                conn.execute(text(f"ALTER TABLE sup_mreport_issues ADD COLUMN {col} TEXT"))
                i_cols.add(col)
        if "closed" not in i_cols:
            conn.execute(text("ALTER TABLE sup_mreport_issues ADD COLUMN closed BOOLEAN NOT NULL DEFAULT FALSE"))
            i_cols.add("closed")
        out["sup_mreport_issues"] = i_cols
    if not insp.has_table("sup_ledger_revisions"):
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS sup_ledger_revisions ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT,"
                " revision_type TEXT NOT NULL DEFAULT 'excel_sync',"
                " filename TEXT NOT NULL DEFAULT '',"
                " summary_json TEXT NOT NULL DEFAULT '{}',"
                " snapshot_json TEXT NOT NULL DEFAULT '{}',"
                " created_by TEXT NOT NULL DEFAULT '',"
                " created_at TEXT NOT NULL DEFAULT '',"
                " rolled_back_at TEXT,"
                " rolled_back_by TEXT"
                ")"
                if conn.dialect.name == "sqlite"
                else "CREATE TABLE IF NOT EXISTS sup_ledger_revisions ("
                " id SERIAL PRIMARY KEY,"
                " revision_type TEXT NOT NULL DEFAULT 'excel_sync',"
                " filename TEXT NOT NULL DEFAULT '',"
                " summary_json TEXT NOT NULL DEFAULT '{}',"
                " snapshot_json TEXT NOT NULL DEFAULT '{}',"
                " created_by TEXT NOT NULL DEFAULT '',"
                " created_at TEXT NOT NULL DEFAULT '',"
                " rolled_back_at TEXT,"
                " rolled_back_by TEXT"
                ")"
            )
        )
    _V25_SCHEMA_READY.add(eng_obj)
    return out


def _ensure_v25_schema_once() -> None:
    if engine in _V25_SCHEMA_READY:
        return
    with engine.begin() as conn:
        ensure_v25_schema(conn)


def has_soft_deleted_col(conn) -> bool:
    insp = sa.inspect(conn)
    if not insp.has_table("sup_tasks"):
        return False
    return "soft_deleted" in {c["name"] for c in insp.get_columns("sup_tasks")}


def is_task_soft_deleted(row: dict | Any) -> bool:
    val = row.get("soft_deleted") if isinstance(row, dict) or hasattr(row, "get") else getattr(row, "soft_deleted", False)
    if isinstance(val, str):
        return val.strip().lower() in ("1", "true", "t", "yes")
    return bool(val)


def normalize_flex_date(raw: Any, *, default_today: bool = False) -> str:
    """柔性日期归一化：
    - 完整年月日（YYYY-MM-DD / YYYY/M/D / YYYY年M月D日）-> YYYY-MM-DD
    - 仅年月（2026年6月 / 2026-06 / 2026年6月底）-> 该月最后一天（如 2026-06-30，闰年自动判定）
    - YYYY年底 / YYYY年末 -> YYYY-12-31
    - 空白且 default_today=True -> 当天北京时间 YYYY-MM-DD
    """
    if isinstance(raw, datetime.datetime):
        return raw.date().isoformat()
    if isinstance(raw, datetime.date):
        return raw.isoformat()
    s = str(raw or "").strip()
    if not s:
        return today_cn().isoformat() if default_today else ""

    m_ymd = _YMD_RE.match(s)
    if m_ymd:
        y, mo, d = int(m_ymd.group(1)), int(m_ymd.group(2)), int(m_ymd.group(3))
        try:
            return datetime.date(y, mo, d).isoformat()
        except ValueError:
            return ""

    m_ym = _YM_RE.match(s)
    if m_ym:
        y, mo = int(m_ym.group(1)), int(m_ym.group(2))
        if 1990 <= y <= 2100 and 1 <= mo <= 12:
            last_day = calendar.monthrange(y, mo)[1]
            return datetime.date(y, mo, last_day).isoformat()
        return ""

    m_ye = _YEAR_END_RE.match(s)
    if m_ye:
        y = int(m_ye.group(1))
        if 1990 <= y <= 2100:
            return f"{y:04d}-12-31"
        return ""

    # 尝试截断 ISO 前 10 位
    if len(s) >= 10 and _safe_date(s[:10]):
        return s[:10]
    return ""


def pair_leaders_with_depts(
    lead_leaders: list[str],
    resp_dept_ids: list[int],
) -> tuple[dict[int, list[str]], str | None]:
    """按顺序 1 对 1 配对「分管/牵头领导」与「主办/牵头部门（中心）」：
    - 0 位领导：返回空映射（后续交由默认分管建议）；
    - 1 位领导：覆盖全部主办部门；
    - 人数 == 部门数：按位置顺序 1 对 1 绑定；
    - 人数 > 1 且 != 部门数：仍尽力按序配对（超出部分忽略、不足部分不强填）并返回中文核对预警文案。
    """
    clean_l = [str(u).strip() for u in (lead_leaders or []) if str(u).strip()]
    clean_d = [int(d) for d in (resp_dept_ids or []) if d]
    if not clean_l or not clean_d:
        return {}, None
    if len(clean_l) == 1:
        return {did: [clean_l[0]] for did in clean_d}, None
    if len(clean_l) == len(clean_d):
        return {did: [ldr] for did, ldr in zip(clean_d, clean_l)}, None
    paired: dict[int, list[str]] = {}
    for idx, did in enumerate(clean_d):
        if idx < len(clean_l):
            paired[did] = [clean_l[idx]]
        else:
            paired[did] = []
    warn = (
        f"分管/牵头领导人数（{len(clean_l)}人）与主办部门数量（{len(clean_d)}个）不一致，"
        "已按顺序配对，请在核对页逐行确认"
    )
    return paired, warn


def is_annual_direct_active_category(cat: dict | None) -> bool:
    """判定该任务类别是否属于「年度目标任务」直达常态推进模式（跳过标准确认与指派环节）。"""
    if not isinstance(cat, dict):
        return False
    code = str(cat.get("code") or "").strip().upper()
    name = str(cat.get("name") or "").strip()
    return code == "NDMB" or name == "年度目标任务"


def extract_substandard_milestones(
    standard_text: str,
    *,
    base_year: int | None = None,
    deadline: str = "",
    existing: list[dict] | None = None,
) -> list[dict]:
    """从「完成标准」正文后台静默提取带明确时间节点的子标准，写入 milestones 供全角色日历展示。"""
    txt = str(standard_text or "").strip()
    if not txt:
        return []
    year = base_year
    if not year and deadline and len(str(deadline)) >= 4 and str(deadline)[:4].isdigit():
        year = int(str(deadline)[:4])
    if not year:
        year = today_cn().year

    existing_done_by_date: dict[str, bool] = {}
    for ex in existing or []:
        if isinstance(ex, dict) and ex.get("due_date") and ex.get("done"):
            existing_done_by_date[str(ex["due_date"])] = True

    clauses = [c.strip() for c in re.split(r"[；;。\n]+", txt) if c.strip()]
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()

    for clause in clauses:
        due = ""
        m = _SUB_YMD_RE.search(clause)
        if m:
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            try:
                due = datetime.date(y, mo, d).isoformat()
            except ValueError:
                due = ""
        if not due:
            m = _SUB_YM_RE.search(clause)
            if m:
                y, mo = int(m.group(1)), int(m.group(2))
                if 1990 <= y <= 2100 and 1 <= mo <= 12:
                    due = datetime.date(y, mo, calendar.monthrange(y, mo)[1]).isoformat()
        if not due:
            m = _SUB_MD_RE.search(clause)
            if m:
                mo, d = int(m.group(1)), int(m.group(2))
                try:
                    due = datetime.date(year, mo, d).isoformat()
                except ValueError:
                    due = ""
        if not due:
            m = _SUB_M_END_RE.search(clause) or _SUB_M_ONLY_RE.search(clause)
            if m:
                mo = int(m.group(1))
                if 1 <= mo <= 12:
                    due = datetime.date(year, mo, calendar.monthrange(year, mo)[1]).isoformat()
        if not due:
            m = _SUB_QUARTER_RE.search(clause)
            if m:
                mo = _Q_MONTH_MAP.get(m.group(1), 0)
                if mo:
                    due = datetime.date(year, mo, calendar.monthrange(year, mo)[1]).isoformat()

        if not due:
            continue
        title = clause[:120]
        dedup_key = (due, title[:28])
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        hid = hashlib.md5(f"{due}:{title}".encode("utf-8")).hexdigest()[:10]
        out.append(
            {
                "id": f"sub_{hid}",
                "title": title,
                "due_date": due,
                "done": bool(existing_done_by_date.get(due, False)),
                "auto": True,
            }
        )

    out.sort(key=lambda item: (item["due_date"], item["title"]))
    return out[:20]


def _content_disposition_xlsx(filename: str) -> str:
    clean = re.sub(r'[\\/:*?"<>|\r\n]+', "_", str(filename or "supervision_ledger.xlsx")).strip() or "supervision_ledger.xlsx"
    if not clean.lower().endswith(".xlsx"):
        clean += ".xlsx"
    ascii_fb = re.sub(r"[^A-Za-z0-9._-]+", "_", clean).strip("_") or "supervision_ledger.xlsx"
    encoded = urllib.parse.quote(clean, safe="")
    return f'attachment; filename="{ascii_fb}"; filename*=UTF-8\'\'{encoded}'


def _parse_bool_flag(raw: Any) -> bool:
    s = str(raw or "").strip().lower()
    return s in ("是", "归档", "已归档", "1", "true", "yes", "y", "√")


def _export_standard_14_workbook(
    rows: list[list[Any]],
    *,
    include_scoring: bool = False,
    sheet_title: str = "督办任务台账",
) -> bytes:
    headers = list(STANDARD_14_HEADERS) + (list(SCORING_EXTRA_HEADERS) if include_scoring else [])
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_title[:28]

    head_font = Font(bold=True, size=10.5, color="005447")
    head_fill = PatternFill(start_color="EEF6F4", end_color="EEF6F4", fill_type="solid")
    ws.row_dimensions[1].height = 28
    for ci, h in enumerate(headers, start=1):
        c = ws.cell(row=1, column=ci, value=h)
        c.font = head_font
        c.fill = head_fill
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    widths = {
        "任务编号": 16,
        "序号": 8,
        "任务名称（一级分类）": 18,
        "任务序号": 10,
        "分项指标（二级分类）": 20,
        "工作要求（任务名称）": 36,
        "重点工作任务分解（完成标准）": 44,
        "任务下达领导": 16,
        "分管/牵头领导": 18,
        "主办/牵头部门（中心）": 24,
        "会办/配合部门（中心）": 22,
        "执行人": 16,
        "任务下达时间（默认表导入时间）": 16,
        "完成时限": 14,
        "最终评分/等第": 14,
        "考核评语": 28,
        "是否归档": 10,
    }
    center_cols = {"任务编号", "序号", "任务序号", "任务下达时间（默认表导入时间）", "完成时限", "最终评分/等第", "是否归档"}

    for ri, rdata in enumerate(rows, start=2):
        for ci, val in enumerate(rdata, start=1):
            col_name = headers[ci - 1] if ci - 1 < len(headers) else ""
            cell = ws.cell(row=ri, column=ci, value=val)
            cell.alignment = Alignment(
                horizontal="center" if col_name in center_cols else "left",
                vertical="center",
                wrap_text=col_name not in center_cols,
            )

    for ci, h in enumerate(headers, start=1):
        ws.column_dimensions[get_column_letter(ci)].width = widths.get(h, 18)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _load_live_tasks_for_revision(
    conn,
    *,
    category_id: int | None = None,
    stage: str = "",
    task_ids: list[int] | None = None,
) -> tuple[list[dict], dict[int, list[dict]], dict[int, str], dict[int, str]]:
    ensure_v25_schema(conn)
    where = ["COALESCE(soft_deleted, FALSE) = FALSE"]
    params: dict[str, Any] = {}
    if category_id is not None:
        where.append("category_id = :cid")
        params["cid"] = int(category_id)
    if stage:
        where.append("stage = :stg")
        params["stg"] = stage
    if task_ids:
        placeholders = ", ".join(f":tid_{i}" for i in range(len(task_ids)))
        where.append(f"id IN ({placeholders})")
        for i, tid in enumerate(task_ids):
            params[f"tid_{i}"] = int(tid)

    t_rows = conn.execute(
        text(f"SELECT * FROM sup_tasks WHERE {' AND '.join(where)} ORDER BY seq_no ASC, id ASC"),
        params,
    ).mappings().all()
    tasks = [dict(r) for r in t_rows]
    lines_by_task: dict[int, list[dict]] = {}
    if tasks:
        tids = [int(t["id"]) for t in tasks]
        ph = ", ".join(f":lt_{i}" for i in range(len(tids)))
        lp = {f"lt_{i}": tid for i, tid in enumerate(tids)}
        l_rows = conn.execute(
            text(
                f"SELECT * FROM sup_task_depts WHERE task_id IN ({ph})"
                " ORDER BY CASE WHEN kind = 'resp' THEN 0 ELSE 1 END, id ASC"
            ),
            lp,
        ).mappings().all()
        for lr in l_rows:
            lines_by_task.setdefault(int(lr["task_id"]), []).append(dict(lr))
    dept_names = {
        int(r.id): str(r.name)
        for r in conn.execute(text("SELECT id, name FROM departments")).all()
    }
    cat_names = {
        int(r.id): str(r.name)
        for r in conn.execute(text("SELECT id, name FROM sup_categories")).all()
    }
    return tasks, lines_by_task, dept_names, cat_names


def _task_to_14_row(
    task: dict,
    lines: list[dict],
    seq_idx: int,
    dept_names: dict[int, str],
    real_names: dict[str, str],
    *,
    include_scoring: bool = False,
) -> list[Any]:
    from app.tasks_flow import line_leaders

    resp = [l for l in lines if l.get("kind") == "resp"]
    coop = [l for l in lines if l.get("kind") == "coop"]

    def _u_disp(u: str) -> str:
        return real_names.get(u, u)

    issue_ls = _jload_list(task.get("issue_leaders")) or ([task["issue_leader"]] if task.get("issue_leader") else [])
    issue_str = "、".join(_u_disp(u) for u in issue_ls if u)

    resp_dept_names: list[str] = []
    lead_seq: list[str] = []
    exec_seq: list[str] = []
    std_parts: list[str] = []
    for rl in resp:
        dnm = dept_names.get(int(rl["dept_id"]), "")
        if dnm:
            resp_dept_names.append(dnm)
        lls = line_leaders(rl)
        if lls:
            lead_seq.append("、".join(_u_disp(u) for u in lls))
        ex = str(rl.get("executor") or "").strip()
        if ex:
            exec_seq.append(_u_disp(ex))
        st_txt = str(rl.get("standard") or rl.get("accept_criteria") or "").strip()
        if st_txt and st_txt not in std_parts:
            std_parts.append(st_txt)

    if not std_parts and task.get("accept_criteria"):
        std_parts.append(str(task["accept_criteria"]).strip())
    coop_dept_names = [dept_names.get(int(cl["dept_id"]), "") for cl in coop if dept_names.get(int(cl["dept_id"]), "")]

    # 如果全部主办支线的牵头领导相同，可精简展示为 1 人（导入时 1 人自动覆盖全部主办部门）
    if len(lead_seq) > 1 and len(set(lead_seq)) == 1:
        lead_str = lead_seq[0]
    else:
        lead_str = "、".join(lead_seq)

    row = [
        str(task.get("code") or ""),
        seq_idx,
        str(task.get("l1_name") or ""),
        str(task.get("item_seq") or ""),
        str(task.get("l2_name") or ""),
        str(task.get("title") or ""),
        "\n".join(std_parts),
        issue_str,
        lead_str,
        "、".join(resp_dept_names),
        "、".join(coop_dept_names),
        "、".join(dict.fromkeys(exec_seq)),
        str(task.get("assign_date") or ""),
        str(task.get("deadline") or ""),
    ]
    if include_scoring:
        row.extend(
            [
                str(task.get("final_score") or task.get("score") or ""),
                str(task.get("final_score_note") or ""),
                "是" if task.get("stage") == "archived" else "否",
            ]
        )
    return row


def sup_ledger_export_revision(request: Request):
    """按原始台账顺序导出标准 14 列大表（可选附带年度终评 3 列），供线下修订/打分后 Diff 回导。"""
    _, err = _require_inspector(request)
    if err:
        return err

    raw_cat = (request.query_params.get("category_id") or "").strip()
    cat_id = int(raw_cat) if raw_cat.isdigit() else None
    stage = (request.query_params.get("stage") or "").strip()
    raw_ids = (request.query_params.get("ids") or "").strip()
    task_ids = [int(x) for x in raw_ids.split(",") if x.strip().isdigit()] if raw_ids else None
    include_scoring = (request.query_params.get("include_scoring") or "").strip().lower() in ("1", "true", "yes")

    real_names = _real_names_map()
    with engine.begin() as conn:
        tasks, lines_by_task, dept_names, cat_names = _load_live_tasks_for_revision(
            conn,
            category_id=cat_id,
            stage=stage,
            task_ids=task_ids,
        )

    rows = [
        _task_to_14_row(
            tk,
            lines_by_task.get(int(tk["id"]), []),
            idx,
            dept_names,
            real_names,
            include_scoring=include_scoring,
        )
        for idx, tk in enumerate(tasks, start=1)
    ]
    cat_label = cat_names.get(cat_id, "全量台账") if cat_id else "全量台账"
    suffix = "终评打分表" if include_scoring else "标准修订台账"
    xlsx_bytes = _export_standard_14_workbook(
        rows,
        include_scoring=include_scoring,
        sheet_title=f"{cat_label}",
    )
    fname = f"重点工作督办-{cat_label}-{suffix}-{today_cn().isoformat()}.xlsx"
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": _content_disposition_xlsx(fname),
            "Cache-Control": "no-store",
        },
    )


def _parse_14col_rows(
    sheets: list[dict],
    org_depts: list[dict],
    user_lookup: dict[str, str],
) -> tuple[list[dict], list[str]]:
    from app.tasks_flow import _resolve_sheet_users, resolve_dept_names

    parsed: list[dict] = []
    warnings: list[str] = []
    id_to_name = {d["id"]: d["name"] for d in org_depts}

    for sh in sheets or []:
        headers = [str(h or "").strip() for h in (sh.get("headers") or [])]
        if not headers:
            continue

        def _col(*keys, _hdrs=headers) -> int:
            exact = next((i for i, h in enumerate(_hdrs) if h in keys), -1)
            if exact >= 0:
                return exact
            return next((i for i, h in enumerate(_hdrs) if any(k and k in h for k in keys)), -1)

        idx_code = _col("任务编号")
        idx_seq = _col("序号")
        idx_l1 = _col("任务名称（一级分类）", "任务名称", "Ⅰ级分类", "一级分类", "I级分类")
        idx_item_seq = _col("任务序号")
        idx_l2 = _col("分项指标（二级分类）", "分项指标", "Ⅱ级分类", "二级分类", "II级分类")
        idx_title = _col("工作要求（任务名称）", "工作要求", "任务内容", "工作任务", "重点任务")
        idx_std = _col("重点工作任务分解（完成标准）", "重点工作任务分解", "完成标准")
        idx_issue = _col("任务下达领导", "下达领导")
        idx_lead = _col("分管/牵头领导", "牵头领导", "分管领导")
        idx_resp = _col("主办/牵头部门（中心）", "责任部门", "主办部门", "牵头部门", "责任部门（中心）")
        idx_coop = _col("会办/配合部门（中心）", "配合部门", "会办部门", "协办部门")
        idx_exec = _col("执行人", "经办人", "具体执行人")
        idx_assign = _col("任务下达时间（默认表导入时间）", "任务下达时间", "交办时间", "下达时间")
        idx_dl = _col("完成时限", "截止日期", "计划完成时间")
        idx_score = _col("最终评分/等第", "最终评分", "考核等第", "评分/等第", "销项等第")
        idx_score_note = _col("考核评语", "评分说明", "评语")
        idx_archive = _col("是否归档", "归档")

        if idx_title < 0 and idx_std < 0:
            continue

        for row_idx, row in enumerate(sh.get("rows") or [], start=1):
            def _v(i: int, _r=row) -> str:
                return str(_r[i] if 0 <= i < len(_r) and _r[i] is not None else "").strip()

            title = _v(idx_title) or _v(idx_std)
            if not title:
                continue
            std_val = _v(idx_std)
            code_val = _v(idx_code)
            seq_val = _v(idx_seq) or str(row_idx)
            l1_val = _v(idx_l1)
            item_seq_val = _v(idx_item_seq)
            l2_val = _v(idx_l2)

            resp_raw = _v(idx_resp)
            resp_ids, bad_resp = resolve_dept_names([resp_raw] if resp_raw else [], org_depts)
            coop_raw = _v(idx_coop)
            coop_ids, bad_coop = resolve_dept_names([coop_raw] if coop_raw else [], org_depts)
            coop_ids = [d for d in coop_ids if d not in resp_ids]

            issue_users = _resolve_sheet_users(_v(idx_issue), user_lookup) if idx_issue >= 0 else []
            lead_users = _resolve_sheet_users(_v(idx_lead), user_lookup) if idx_lead >= 0 else []
            exec_users = _resolve_sheet_users(_v(idx_exec), user_lookup) if idx_exec >= 0 else []

            paired_leaders, pair_warn = pair_leaders_with_depts(lead_users, resp_ids)
            if pair_warn:
                warnings.append(f"第 {row_idx} 行（{title[:18]}）：{pair_warn}")
            if bad_resp:
                warnings.append(f"第 {row_idx} 行（{title[:18]}）：未识别主办部门 {'、'.join(bad_resp)}")
            if bad_coop:
                warnings.append(f"第 {row_idx} 行（{title[:18]}）：未识别配合部门 {'、'.join(bad_coop)}")

            assign_date = normalize_flex_date(_v(idx_assign), default_today=True)
            deadline = normalize_flex_date(_v(idx_dl), default_today=False)

            final_score = _v(idx_score) if idx_score >= 0 else ""
            final_score_note = _v(idx_score_note) if idx_score_note >= 0 else ""
            archive_flag = _parse_bool_flag(_v(idx_archive)) if idx_archive >= 0 else False

            parsed.append(
                {
                    "row_no": row_idx,
                    "seq": seq_val,
                    "code": code_val,
                    "l1_name": l1_val,
                    "item_seq": item_seq_val,
                    "l2_name": l2_val,
                    "title": title,
                    "standard": std_val,
                    "issue_leaders": issue_users,
                    "lead_leaders": lead_users,
                    "branch_leaders": {str(k): v for k, v in paired_leaders.items()},
                    "resp_dept_ids": resp_ids,
                    "resp_dept_names": [id_to_name[d] for d in resp_ids if d in id_to_name],
                    "coop_dept_ids": coop_ids,
                    "coop_dept_names": [id_to_name[d] for d in coop_ids if d in id_to_name],
                    "unresolved_resp_depts": bad_resp,
                    "unresolved_coop_depts": bad_coop,
                    "executors": exec_users,
                    "executor": exec_users[0] if exec_users else "",
                    "assign_date": assign_date,
                    "deadline": deadline,
                    "final_score": final_score,
                    "final_score_note": final_score_note,
                    "archive_flag": archive_flag,
                    "has_scoring_cols": bool(idx_score >= 0 or idx_score_note >= 0 or idx_archive >= 0),
                }
            )
    return parsed, warnings


async def sup_ledger_import_revision_preview(request: Request):
    """上传 14 列标准修订/打分 Excel，按原序产出左右分栏 Diff（新增 / 修改 / 候选软删 / 打分归档）。"""
    _, err = _require_inspector(request)
    if err:
        return err
    cl_err = check_content_length_limit(request, label="修订台账 Excel")
    if cl_err is not None:
        return cl_err

    form = await request.form()
    up_file = form.get("file")
    if up_file is None or not getattr(up_file, "filename", ""):
        return JSONResponse({"error": "请上传 .xlsx 标准台账文件"}, status_code=400)
    fname = str(up_file.filename)
    if not fname.lower().endswith((".xlsx", ".xlsm")):
        return JSONResponse({"error": "仅支持 .xlsx / .xlsm 格式 Excel 台账"}, status_code=400)

    raw_cat = str(form.get("category_id") or "").strip()
    scope_cat_id = int(raw_cat) if raw_cat.isdigit() else None
    raw_bytes, size_err = await read_upload_bounded(up_file, label="修订台账 Excel")
    if size_err is not None:
        return size_err

    try:
        sheets = await asyncio.to_thread(normalize_xlsx, raw_bytes)
    except Exception as exc:
        return JSONResponse({"error": f"Excel 解析失败：{exc}"}, status_code=400)
    if not sheets:
        return JSONResponse({"error": "Excel 中未发现有效数据表"}, status_code=400)

    from app.tasks_flow import _build_user_alias_lookup, line_leaders

    org = _org_map()
    real_names = _real_names_map()
    user_lookup = _build_user_alias_lookup()
    parsed_rows, warnings = _parse_14col_rows(sheets, org["departments"], user_lookup)
    if not parsed_rows:
        return JSONResponse({"error": "未从上传表格中识别出有效任务行，请检查表头是否包含工作要求/任务名称"}, status_code=400)

    with engine.begin() as conn:
        live_tasks, lines_by_task, dept_names, _ = _load_live_tasks_for_revision(
            conn,
            category_id=scope_cat_id,
        )
        # 若未指定类别但上传的所有匹配行属于同一类别，自动把对比范围收窄到该类别防止误删他类！
        all_tasks_by_code = {
            str(r["code"]): dict(r)
            for r in conn.execute(
                text("SELECT * FROM sup_tasks WHERE COALESCE(soft_deleted, FALSE) = FALSE")
            ).mappings().all()
        }

    matched_cat_ids = {
        int(all_tasks_by_code[pr["code"]]["category_id"])
        for pr in parsed_rows
        if pr["code"] and pr["code"] in all_tasks_by_code
    }
    inferred_scope_cat = scope_cat_id
    if inferred_scope_cat is None and len(matched_cat_ids) == 1:
        inferred_scope_cat = next(iter(matched_cat_ids))
        with engine.begin() as conn:
            live_tasks, lines_by_task, dept_names, _ = _load_live_tasks_for_revision(
                conn,
                category_id=inferred_scope_cat,
            )

    live_by_code = {str(t["code"]): t for t in live_tasks}
    seen_codes: set[str] = set()

    added: list[dict] = []
    modified: list[dict] = []
    unchanged_count = 0

    def _u_str(users: list[str]) -> str:
        return "、".join(real_names.get(u, u) for u in users if u)

    for pr in parsed_rows:
        code = pr["code"]
        existing = live_by_code.get(code) or all_tasks_by_code.get(code) if code else None
        if not existing:
            added.append(pr)
            continue
        seen_codes.add(code)
        t_lines = lines_by_task.get(int(existing["id"]))
        if t_lines is None:
            with engine.connect() as conn:
                t_lines = [
                    dict(x)
                    for x in conn.execute(
                        text("SELECT * FROM sup_task_depts WHERE task_id = :t ORDER BY CASE WHEN kind = 'resp' THEN 0 ELSE 1 END, id ASC"),
                        {"t": existing["id"]},
                    ).mappings().all()
                ]
        resp_old = [l for l in t_lines if l["kind"] == "resp"]
        coop_old = [l for l in t_lines if l["kind"] == "coop"]

        old_std = "\n".join(
            dict.fromkeys(
                str(l.get("standard") or l.get("accept_criteria") or "").strip()
                for l in resp_old
                if str(l.get("standard") or l.get("accept_criteria") or "").strip()
            )
        ) or str(existing.get("accept_criteria") or "").strip()
        old_issues = _jload_list(existing.get("issue_leaders")) or (
            [existing["issue_leader"]] if existing.get("issue_leader") else []
        )
        old_leads: list[str] = []
        for rl in resp_old:
            for u in line_leaders(rl):
                if u not in old_leads:
                    old_leads.append(u)
        old_resp_ids = [int(l["dept_id"]) for l in resp_old]
        old_coop_ids = [int(l["dept_id"]) for l in coop_old]
        old_execs = [str(l.get("executor") or "").strip() for l in resp_old if str(l.get("executor") or "").strip()]

        diffs: list[dict] = []

        def _cmp(field: str, label: str, before: str, after: str, _diffs=diffs) -> None:
            b, a = str(before or "").strip(), str(after or "").strip()
            if b != a:
                _diffs.append({"field": field, "label": label, "before": b, "after": a})

        _cmp("l1_name", "一级分类", existing.get("l1_name") or "", pr["l1_name"])
        _cmp("item_seq", "任务序号", existing.get("item_seq") or "", pr["item_seq"])
        _cmp("l2_name", "二级分类", existing.get("l2_name") or "", pr["l2_name"])
        _cmp("title", "任务名称", existing.get("title") or "", pr["title"])
        _cmp("standard", "完成标准", old_std, pr["standard"])
        if pr["issue_leaders"]:
            _cmp("issue_leaders", "任务下达领导", _u_str(old_issues), _u_str(pr["issue_leaders"]))
        if pr["lead_leaders"]:
            _cmp("lead_leaders", "分管/牵头领导", _u_str(old_leads), _u_str(pr["lead_leaders"]))
        if pr["resp_dept_ids"]:
            _cmp(
                "resp_depts",
                "主办部门",
                "、".join(dept_names.get(d, "") for d in old_resp_ids),
                "、".join(pr["resp_dept_names"]),
            )
        if pr["coop_dept_ids"] or old_coop_ids:
            _cmp(
                "coop_depts",
                "配合部门",
                "、".join(dept_names.get(d, "") for d in old_coop_ids),
                "、".join(pr["coop_dept_names"]),
            )
        if pr["executors"]:
            _cmp("executor", "执行人", _u_str(old_execs), _u_str(pr["executors"]))
        _cmp("assign_date", "下达时间", existing.get("assign_date") or "", pr["assign_date"])
        _cmp("deadline", "完成时限", existing.get("deadline") or "", pr["deadline"])
        if pr["has_scoring_cols"]:
            _cmp("final_score", "最终评分/等第", existing.get("final_score") or existing.get("score") or "", pr["final_score"])
            _cmp("final_score_note", "考核评语", existing.get("final_score_note") or "", pr["final_score_note"])
            old_arch = "是" if existing.get("stage") == "archived" else "否"
            new_arch = "是" if pr["archive_flag"] else "否"
            _cmp("archive_flag", "是否归档", old_arch, new_arch)

        if diffs:
            modified.append(
                {
                    "task_id": int(existing["id"]),
                    "code": code,
                    "seq": pr["seq"],
                    "title": pr["title"],
                    "before_title": existing.get("title") or "",
                    "changes": diffs,
                    "row": pr,
                }
            )
        else:
            unchanged_count += 1

    deleted: list[dict] = []
    for idx, tk in enumerate(live_tasks, start=1):
        code = str(tk["code"])
        if code not in seen_codes:
            t_lines = lines_by_task.get(int(tk["id"]), [])
            r_names = [dept_names.get(int(l["dept_id"]), "") for l in t_lines if l["kind"] == "resp"]
            deleted.append(
                {
                    "task_id": int(tk["id"]),
                    "code": code,
                    "seq": str(idx),
                    "title": tk.get("title") or "",
                    "l1_name": tk.get("l1_name") or "",
                    "l2_name": tk.get("l2_name") or "",
                    "resp_dept_names": [x for x in r_names if x],
                    "stage": tk.get("stage") or "",
                }
            )

    return {
        "ok": True,
        "filename": fname,
        "scope_category_id": inferred_scope_cat,
        "total_uploaded": len(parsed_rows),
        "summary": {
            "added": len(added),
            "modified": len(modified),
            "deleted": len(deleted),
            "unchanged": unchanged_count,
        },
        "warnings": warnings,
        "added": added,
        "modified": modified,
        "deleted": deleted,
        "preview_payload": {
            "filename": fname,
            "scope_category_id": inferred_scope_cat,
            "added": added,
            "modified": modified,
            "deleted_codes": [d["code"] for d in deleted],
        },
    }


async def sup_ledger_import_revision_apply(request: Request):
    """原子化应用 14 列修订/打分 Diff，先写全量前快照至 sup_ledger_revisions（支持随时一键回滚）。"""
    actor, err = _require_inspector(request)
    if err:
        return err
    body = await request.json()
    if not isinstance(body, dict):
        return JSONResponse({"error": "请求体须为 JSON 对象"}, status_code=400)

    payload_obj = body.get("preview_payload") if isinstance(body.get("preview_payload"), dict) else body
    filename = str(payload_obj.get("filename") or body.get("filename") or "标准修订台账.xlsx")
    raw_cat_id = body.get("category_id") or payload_obj.get("scope_category_id")
    added = payload_obj.get("added") if isinstance(payload_obj.get("added"), list) else []
    modified = payload_obj.get("modified") if isinstance(payload_obj.get("modified"), list) else []
    apply_deletes = bool(body.get("apply_deletes", True))
    exclude_delete_codes = set(str(c).strip() for c in (body.get("exclude_delete_codes") or []) if str(c).strip())
    deleted_codes = [
        str(c).strip()
        for c in (payload_obj.get("deleted_codes") or [])
        if str(c).strip() and str(c).strip() not in exclude_delete_codes
    ] if apply_deletes else []

    if not added and not modified and not deleted_codes:
        return JSONResponse({"error": "本次修订没有任何变更需要应用"}, status_code=400)

    from app.tasks_flow import create_or_update_task_record, recompute_task_aggregates

    org = _org_map()
    depts_by_id = {d["id"]: d for d in org["departments"]}
    now_iso = _now_iso()

    with engine.begin() as conn:
        ensure_v25_schema(conn)
        default_cat = None
        if raw_cat_id is not None and str(raw_cat_id).isdigit():
            default_cat = get_category_row(conn, int(raw_cat_id))
        if not default_cat:
            first_cid = conn.execute(
                text("SELECT id FROM sup_categories WHERE enabled = TRUE ORDER BY sort_no ASC, id ASC LIMIT 1")
            ).scalar()
            default_cat = get_category_row(conn, int(first_cid)) if first_cid else None
        if not default_cat:
            return JSONResponse({"error": "未找到可用的任务类别"}, status_code=400)

        # 1. 留存修订前全量快照（覆盖所有被改、被删任务的 sup_tasks + sup_task_depts 行）
        affected_codes = [str(m.get("code") or "") for m in modified if m.get("code")] + list(deleted_codes)
        snap_tasks: list[dict] = []
        snap_depts: list[dict] = []
        if affected_codes:
            ph = ", ".join(f":sc_{i}" for i in range(len(affected_codes)))
            sp = {f"sc_{i}": c for i, c in enumerate(affected_codes)}
            t_rows = conn.execute(text(f"SELECT * FROM sup_tasks WHERE code IN ({ph})"), sp).mappings().all()
            snap_tasks = [dict(r) for r in t_rows]
            if snap_tasks:
                tids = [int(t["id"]) for t in snap_tasks]
                tph = ", ".join(f":st_{i}" for i in range(len(tids)))
                tp = {f"st_{i}": tid for i, tid in enumerate(tids)}
                d_rows = conn.execute(text(f"SELECT * FROM sup_task_depts WHERE task_id IN ({tph})"), tp).mappings().all()
                snap_depts = [dict(r) for r in d_rows]

        created_ids: list[int] = []
        created_codes: list[str] = []
        updated_codes: list[str] = []
        archived_codes: list[str] = []

        # 2. 应用新增行
        for idx, item in enumerate(added, start=1):
            if not isinstance(item, dict):
                continue
            issue_ls = list(item.get("issue_leaders") or [])
            if not issue_ls:
                issue_ls = [actor]
            branch_cfgs: dict[str, dict] = {}
            b_ldrs = item.get("branch_leaders") if isinstance(item.get("branch_leaders"), dict) else {}
            execs = list(item.get("executors") or ([] if not item.get("executor") else [item["executor"]]))
            for di, did in enumerate(item.get("resp_dept_ids") or []):
                ex_u = execs[di] if di < len(execs) else (execs[0] if len(execs) == 1 else None)
                ms = extract_substandard_milestones(
                    item.get("standard") or "",
                    deadline=item.get("deadline") or "",
                )
                cfg: dict[str, Any] = {
                    "standard": item.get("standard") or "",
                    "deadline": item.get("deadline") or "",
                    "milestones": ms,
                }
                if ex_u:
                    cfg["executor"] = ex_u
                if str(did) in b_ldrs:
                    cfg["lead_leaders"] = b_ldrs[str(did)]
                branch_cfgs[str(did)] = cfg

            rec, err_msg = create_or_update_task_record(
                conn,
                actor=actor,
                cat=default_cat,
                depts_by_id=depts_by_id,
                payload={
                    "title": item.get("title"),
                    "l1_name": item.get("l1_name") or "",
                    "l2_name": item.get("l2_name") or "",
                    "item_seq": item.get("item_seq") or "",
                    "assign_date": item.get("assign_date") or today_cn().isoformat(),
                    "deadline": item.get("deadline") or "",
                    "dept_ids": item.get("resp_dept_ids") or [],
                    "coop_dept_ids": item.get("coop_dept_ids") or [],
                    "issue_leaders": issue_ls,
                    "_issue_leaders_explicit": True,
                    "branch_configs": branch_cfgs,
                    "accept_criteria": item.get("standard") or "",
                    "final_score": item.get("final_score") or "",
                    "final_score_note": item.get("final_score_note") or "",
                    "_from_sheet": True,
                },
            )
            if err_msg:
                conn.rollback()
                return JSONResponse({"error": f"新增第 {idx} 行失败：{err_msg}"}, status_code=400)
            created_ids.append(int(rec["id"]))
            created_codes.append(str(rec["code"]))
            if item.get("archive_flag"):
                conn.execute(
                    text(
                        "UPDATE sup_tasks SET stage = 'archived', status = '已完成',"
                        " final_score = COALESCE(NULLIF(:fs, ''), final_score),"
                        " score = COALESCE(NULLIF(:fs, ''), score),"
                        " final_score_note = COALESCE(NULLIF(:fn, ''), final_score_note),"
                        " archived_at = :at WHERE id = :id"
                    ),
                    {
                        "fs": item.get("final_score") or "",
                        "fn": item.get("final_score_note") or "",
                        "at": now_iso,
                        "id": int(rec["id"]),
                    },
                )
                conn.execute(
                    text("UPDATE sup_task_depts SET line_status = 'archived' WHERE task_id = :id"),
                    {"id": int(rec["id"])},
                )
                conn.execute(
                    text("UPDATE sup_reports SET status = 'voided' WHERE task_id = :id AND status IN ('open', 'flow')"),
                    {"id": int(rec["id"])},
                )
                conn.execute(
                    text("UPDATE sup_steps SET status = 'voided' WHERE task_id = :id AND status IN ('active', 'pending')"),
                    {"id": int(rec["id"])},
                )
                archived_codes.append(str(rec["code"]))

        # 3. 应用修改行与离线终评打分
        snap_voided_reports: list[dict] = []
        snap_voided_steps: list[dict] = []
        for idx, mod in enumerate(modified, start=1):
            if not isinstance(mod, dict):
                continue
            code = str(mod.get("code") or "").strip()
            row = mod.get("row") if isinstance(mod.get("row"), dict) else mod
            if not code:
                continue
            existing = conn.execute(
                text("SELECT * FROM sup_tasks WHERE code = :c"), {"c": code}
            ).mappings().first()
            if not existing:
                continue
            row_cat = get_category_row(conn, int(existing["category_id"])) or default_cat
            cur_resp_by_did = {
                int(l["dept_id"]): dict(l)
                for l in conn.execute(
                    text("SELECT * FROM sup_task_depts WHERE task_id = :t AND kind = 'resp'"),
                    {"t": int(existing["id"])},
                ).mappings().all()
            }
            b_ldrs = row.get("branch_leaders") if isinstance(row.get("branch_leaders"), dict) else {}
            execs = list(row.get("executors") or ([] if not row.get("executor") else [row["executor"]]))
            branch_cfgs = {}
            explicit_resp_objs: list[dict] = []
            for di, did in enumerate(row.get("resp_dept_ids") or []):
                ex_u = execs[di] if di < len(execs) else (execs[0] if len(execs) == 1 else None)
                ms = extract_substandard_milestones(
                    row.get("standard") or "",
                    deadline=row.get("deadline") or "",
                )
                cur_ln = cur_resp_by_did.get(int(did)) or {}
                eff_lead_leaders = (
                    b_ldrs[str(did)]
                    if str(did) in b_ldrs
                    else _jload_list(cur_ln.get("lead_leaders"))
                )
                eff_executor = ex_u if ex_u is not None else cur_ln.get("executor")
                cfg = {
                    "standard": row.get("standard") or "",
                    "deadline": row.get("deadline") or "",
                    "milestones": ms,
                    "lead_leaders": eff_lead_leaders,
                }
                if eff_executor:
                    cfg["executor"] = eff_executor
                branch_cfgs[str(did)] = cfg
                explicit_resp_objs.append(
                    {
                        "dept_id": int(did),
                        "dept_admin": cur_ln.get("dept_admin"),
                        "dept_head": cur_ln.get("dept_head"),
                        "lead_leaders": eff_lead_leaders,
                        "executor": eff_executor or "",
                        "standard": row.get("standard") or "",
                        "deadline": row.get("deadline") or "",
                        "milestones": ms,
                    }
                )

            present_f = ["l1_name", "l2_name", "assign_date", "deadline"]
            if row.get("issue_leaders"):
                present_f.append("issue_leaders")
            if row.get("resp_dept_ids"):
                present_f.append("resp_depts")
            if "coop_dept_ids" in row:
                present_f.append("coop_depts")

            rec, err_msg = create_or_update_task_record(
                conn,
                actor=actor,
                cat=row_cat,
                depts_by_id=depts_by_id,
                payload={
                    "title": row.get("title") or existing["title"],
                    "l1_name": row.get("l1_name") or "",
                    "l2_name": row.get("l2_name") or "",
                    "item_seq": row.get("item_seq") or "",
                    "assign_date": row.get("assign_date") or existing.get("assign_date") or "",
                    "deadline": row.get("deadline") or existing.get("deadline") or "",
                    "dept_ids": row.get("resp_dept_ids") or [],
                    "resp_depts": explicit_resp_objs,
                    "coop_dept_ids": row.get("coop_dept_ids") or [],
                    "issue_leaders": row.get("issue_leaders") or [],
                    "_issue_leaders_explicit": bool(row.get("issue_leaders")),
                    "branch_configs": branch_cfgs,
                    "accept_criteria": row.get("standard") or "",
                    "_from_sheet": True,
                    "_import_partial": True,
                    "_present_fields": present_f,
                },
                existing_code=code,
            )
            if err_msg:
                conn.rollback()
                return JSONResponse({"error": f"修改任务 {code} 失败：{err_msg}"}, status_code=400)
            updated_codes.append(code)

            # 更新 item_seq、离线最终评分/评语及可选归档
            extra_sets = ["item_seq = :iseq"]
            extra_params: dict[str, Any] = {
                "iseq": str(row.get("item_seq") or ""),
                "id": int(existing["id"]),
            }
            if row.get("has_scoring_cols") or row.get("final_score") or row.get("final_score_note"):
                extra_sets.append("final_score = :fs")
                extra_sets.append("final_score_note = :fn")
                extra_params["fs"] = str(row.get("final_score") or "")
                extra_params["fn"] = str(row.get("final_score_note") or "")
                if row.get("final_score"):
                    extra_sets.append("score = :fs")
            if row.get("archive_flag"):
                extra_sets.extend(["stage = 'archived'", "status = '已完成'", "archived_at = COALESCE(archived_at, :at)"])
                extra_params["at"] = now_iso
                archived_codes.append(code)
            conn.execute(
                text(f"UPDATE sup_tasks SET {', '.join(extra_sets)} WHERE id = :id"),
                extra_params,
            )
            if row.get("archive_flag"):
                conn.execute(
                    text("UPDATE sup_task_depts SET line_status = 'archived' WHERE task_id = :id"),
                    {"id": int(existing["id"])},
                )
                for rr in conn.execute(
                    text("SELECT id, status FROM sup_reports WHERE task_id = :id AND status IN ('open', 'flow')"),
                    {"id": int(existing["id"])},
                ).mappings().all():
                    snap_voided_reports.append({"id": int(rr["id"]), "status": str(rr["status"])})
                for sr in conn.execute(
                    text("SELECT id, status FROM sup_steps WHERE task_id = :id AND status IN ('active', 'pending')"),
                    {"id": int(existing["id"])},
                ).mappings().all():
                    snap_voided_steps.append({"id": int(sr["id"]), "status": str(sr["status"])})
                conn.execute(
                    text("UPDATE sup_reports SET status = 'voided' WHERE task_id = :id AND status IN ('open', 'flow')"),
                    {"id": int(existing["id"])},
                )
                conn.execute(
                    text("UPDATE sup_steps SET status = 'voided' WHERE task_id = :id AND status IN ('active', 'pending')"),
                    {"id": int(existing["id"])},
                )
            recompute_task_aggregates(conn, int(existing["id"]), preserve_task_deadline=True)

        # 4. 应用软删除（不物理清空，一键回滚可 100% 恢复）
        soft_deleted_codes: list[str] = []
        for dcode in deleted_codes:
            upd = conn.execute(
                text(
                    "UPDATE sup_tasks SET soft_deleted = TRUE, deleted_at = :at, deleted_by = :u"
                    " WHERE code = :c AND COALESCE(soft_deleted, FALSE) = FALSE"
                ),
                {"at": now_iso, "u": actor, "c": dcode},
            )
            if upd.rowcount:
                soft_deleted_codes.append(dcode)

        summary_obj = {
            "added": len(created_codes),
            "modified": len(updated_codes),
            "deleted": len(soft_deleted_codes),
            "archived": len(archived_codes),
            "created_codes": created_codes,
            "updated_codes": updated_codes,
            "deleted_codes": soft_deleted_codes,
        }
        snapshot_obj = {
            "created_ids": created_ids,
            "created_codes": created_codes,
            "tasks": snap_tasks,
            "task_depts": snap_depts,
            "deleted_codes": soft_deleted_codes,
            "voided_reports": snap_voided_reports,
            "voided_steps": snap_voided_steps,
        }
        rev_id = conn.execute(
            text(
                "INSERT INTO sup_ledger_revisions"
                " (revision_type, filename, summary_json, snapshot_json, created_by, created_at)"
                " VALUES (:rt, :fn, :sum, :snap, :cb, :at) RETURNING id"
            ),
            {
                "rt": "excel_sync",
                "fn": filename,
                "sum": json.dumps(summary_obj, ensure_ascii=False),
                "snap": json.dumps(snapshot_obj, ensure_ascii=False, default=str),
                "cb": actor,
                "at": now_iso,
            },
        ).scalar()

    return {
        "ok": True,
        "revision_id": int(rev_id),
        "added_count": summary_obj["added"],
        "modified_count": summary_obj["modified"],
        "deleted_count": summary_obj["deleted"],
        "archived_count": summary_obj["archived"],
        "summary": summary_obj,
    }


def sup_ledger_revisions_list(request: Request):
    """查询 14 列台账修订历史记录列表（供专责查看并随时一键回滚）。"""
    _, err = _require_inspector(request)
    if err:
        return err
    real_names = _real_names_map()
    _ensure_v25_schema_once()
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, revision_type, filename, summary_json, created_by, created_at,"
                " rolled_back_at, rolled_back_by"
                " FROM sup_ledger_revisions ORDER BY id DESC LIMIT 50"
            )
        ).mappings().all()
    items = []
    for r in rows:
        sm = _jload_dict(r["summary_json"])
        items.append(
            {
                "id": int(r["id"]),
                "revision_type": r["revision_type"],
                "filename": r["filename"],
                "added_count": int(sm.get("added") or 0),
                "modified_count": int(sm.get("modified") or 0),
                "deleted_count": int(sm.get("deleted") or 0),
                "archived_count": int(sm.get("archived") or 0),
                "summary": sm,
                "created_by": r["created_by"],
                "created_by_name": real_names.get(r["created_by"], r["created_by"]),
                "created_at": r["created_at"],
                "rolled_back_at": r["rolled_back_at"],
                "rolled_back_by": r["rolled_back_by"],
                "rolled_back_by_name": real_names.get(r["rolled_back_by"], r["rolled_back_by"]) if r["rolled_back_by"] else "",
            }
        )
    return {"revisions": items}


async def sup_ledger_revision_rollback(revision_id: int, request: Request):
    """按修订前快照一键无损回滚该次 14 列导入（恢复软删与旧字段，软删本次新增行）。"""
    actor, err = _require_inspector(request)
    if err:
        return err

    from app.tasks_flow import recompute_task_aggregates

    now_iso = _now_iso()
    with engine.begin() as conn:
        ensure_v25_schema(conn)
        rev = conn.execute(
            text("SELECT * FROM sup_ledger_revisions WHERE id = :id"),
            {"id": revision_id},
        ).mappings().first()
        if not rev:
            return JSONResponse({"error": "修订记录不存在"}, status_code=404)
        if rev["rolled_back_at"]:
            return JSONResponse({"error": "该次修订已回滚，请勿重复操作"}, status_code=409)

        snap = _jload_dict(rev["snapshot_json"])
        restored_tasks = 0
        restored_deleted = 0
        reverted_added = 0

        # 1. 软删除本次新增的任务
        for c_id in snap.get("created_ids") or []:
            u = conn.execute(
                text(
                    "UPDATE sup_tasks SET soft_deleted = TRUE, deleted_at = :at, deleted_by = :u"
                    " WHERE id = :id"
                ),
                {"at": now_iso, "u": actor, "id": int(c_id)},
            )
            if u.rowcount:
                reverted_added += 1

        # 2. 还原本次修改和软删除前的 sup_tasks 与 sup_task_depts
        t_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_tasks")}
        td_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_task_depts")}
        deleted_set = set(snap.get("deleted_codes") or [])

        depts_by_tid: dict[int, list[dict]] = {}
        for dr in snap.get("task_depts") or []:
            if isinstance(dr, dict) and dr.get("task_id"):
                depts_by_tid.setdefault(int(dr["task_id"]), []).append(dr)

        restore_task_fields = [
            "category_id",
            "assign_date",
            "title",
            "l1_name",
            "l2_name",
            "l3_name",
            "item_seq",
            "classify",
            "extra",
            "dept_id",
            "dept_admin",
            "dept_head",
            "lead_leader",
            "issue_leader",
            "issue_leaders",
            "lead_eq_issue",
            "executor",
            "accept_criteria",
            "feedback_freq",
            "deadline",
            "progress",
            "status",
            "stage",
            "score",
            "final_score",
            "final_score_note",
            "archived_at",
            "soft_deleted",
            "deleted_at",
            "deleted_by",
        ]
        valid_tf = [f for f in restore_task_fields if f in t_cols]

        for tk in snap.get("tasks") or []:
            if not isinstance(tk, dict) or not tk.get("id"):
                continue
            tid = int(tk["id"])
            set_clauses = [f"{f} = :{f}" for f in valid_tf if f in tk]
            params: dict[str, Any] = {f: tk[f] for f in valid_tf if f in tk}
            params["id"] = tid
            if "soft_deleted" in params:
                params["soft_deleted"] = bool(params["soft_deleted"])
            if set_clauses:
                conn.execute(text(f"UPDATE sup_tasks SET {', '.join(set_clauses)} WHERE id = :id"), params)
                restored_tasks += 1
                if str(tk.get("code") or "") in deleted_set:
                    restored_deleted += 1

            # 还原该任务的支线快照
            if tid in depts_by_tid:
                conn.execute(text("DELETE FROM sup_task_depts WHERE task_id = :tid"), {"tid": tid})
                for dr in depts_by_tid[tid]:
                    cols_ins = [k for k in dr.keys() if k in td_cols and k != "id"]
                    if cols_ins:
                        conn.execute(
                            text(
                                f"INSERT INTO sup_task_depts ({', '.join(cols_ins)})"
                                f" VALUES ({', '.join(':' + k for k in cols_ins)})"
                            ),
                            {k: dr[k] for k in cols_ins},
                        )
            recompute_task_aggregates(conn, tid, preserve_task_deadline=True)

        # 3. 还原因离线打分归档而被作废的在途填报单与审批步
        for vr in snap.get("voided_reports") or []:
            if isinstance(vr, dict) and vr.get("id") and vr.get("status"):
                conn.execute(
                    text("UPDATE sup_reports SET status = :st WHERE id = :id AND status = 'voided'"),
                    {"st": str(vr["status"]), "id": int(vr["id"])},
                )
        for vs in snap.get("voided_steps") or []:
            if isinstance(vs, dict) and vs.get("id") and vs.get("status"):
                conn.execute(
                    text("UPDATE sup_steps SET status = :st WHERE id = :id AND status = 'voided'"),
                    {"st": str(vs["status"]), "id": int(vs["id"])},
                )

        conn.execute(
            text(
                "UPDATE sup_ledger_revisions SET rolled_back_at = :at, rolled_back_by = :u"
                " WHERE id = :id"
            ),
            {"at": now_iso, "u": actor, "id": revision_id},
        )

    return {
        "ok": True,
        "revision_id": revision_id,
        "restored_tasks": restored_tasks,
        "restored_deleted": restored_deleted,
        "reverted_added": reverted_added,
    }


async def sup_tasks_batch_dispatch_report(request: Request):
    """督办专责在全景台账按勾选定向发起填报（为选定在办任务的主办支线生成当前期 open 填报待办）。"""
    actor, err = _require_inspector(request)
    if err:
        return err
    body = await request.json()
    raw_ids = body.get("task_ids") if isinstance(body, dict) else []
    task_ids = [int(x) for x in (raw_ids or []) if str(x).isdigit()]
    if not task_ids:
        return JSONResponse({"error": "请先勾选至少一条需要发起填报的任务"}, status_code=400)

    from app.reports import _insert_open_report_row

    today_d = today_cn()
    dispatched_tasks: set[int] = set()
    dispatched_branches = 0
    skipped_branches = 0

    with engine.begin() as conn:
        ensure_v25_schema(conn)
        rep_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_reports")}
        now_iso = _now_iso()
        for tid in task_ids:
            tk = conn.execute(
                text(
                    "SELECT * FROM sup_tasks"
                    " WHERE id = :i AND COALESCE(soft_deleted, FALSE) = FALSE"
                ),
                {"i": tid},
            ).mappings().first()
            if not tk or tk["stage"] != "active":
                continue
            lines = conn.execute(
                text(
                    "SELECT * FROM sup_task_depts"
                    " WHERE task_id = :t AND kind = 'resp' AND line_status = 'active'"
                ),
                {"t": tid},
            ).mappings().all()
            for ln in lines:
                has_pending = conn.execute(
                    text(
                        "SELECT 1 FROM sup_reports"
                        " WHERE task_id = :t AND dept_id = :d AND status IN ('open', 'flow') LIMIT 1"
                    ),
                    {"t": tid, "d": ln["dept_id"]},
                ).first()
                if has_pending:
                    skipped_branches += 1
                    continue
                fq = ln["freq"] if ln.get("freq") in ("weekly", "monthly", "quarterly") else "weekly"
                p_start, p_end = current_natural_period(fq, today_d)
                _insert_open_report_row(
                    conn,
                    rep_cols=rep_cols,
                    task_id=tid,
                    dept_id=int(ln["dept_id"]),
                    freq=fq,
                    p_start=p_start,
                    p_end=p_end,
                    now_iso=now_iso,
                )
                dispatched_tasks.add(tid)
                dispatched_branches += 1

    return {
        "ok": True,
        "dispatched_by": actor,
        "dispatched_tasks": len(dispatched_tasks),
        "dispatched_branches": dispatched_branches,
        "skipped_branches": skipped_branches,
    }


def _prev_month_key(month_str: str) -> str:
    try:
        y, m = int(month_str[:4]), int(month_str[5:7])
        if m == 1:
            return f"{y - 1:04d}-12"
        return f"{y:04d}-{m - 1:02d}"
    except Exception:
        t = today_cn()
        if t.month == 1:
            return f"{t.year - 1:04d}-12"
        return f"{t.year:04d}-{t.month - 1:02d}"


def _extract_plan_section(sections: dict) -> str:
    for k, v in (sections or {}).items():
        if any(hint in str(k) for hint in ("本月工作计划", "下月工作计划", "下期工作计划", "工作计划")):
            txt = str(v or "").strip()
            if txt and txt not in ("无", "无。"):
                return txt
    return ""


def sup_calendar(request: Request):
    """全角色通用可选月紧凑工作日历：返回当月任务到期日 + 后台提取的完成标准子时间节点 + 上月月报「本月工作计划」。"""
    name, err = _require_user(request)
    if err:
        return err

    raw_month = (request.query_params.get("month") or "").strip()
    today_d = today_cn()
    if re.fullmatch(r"\d{4}-\d{2}", raw_month):
        year, mo = int(raw_month[:4]), int(raw_month[5:7])
        if not (1990 <= year <= 2100 and 1 <= mo <= 12):
            return JSONResponse({"error": "月份参数格式须为 YYYY-MM"}, status_code=400)
        month_key = f"{year:04d}-{mo:02d}"
    else:
        year, mo = today_d.year, today_d.month
        month_key = f"{year:04d}-{mo:02d}"

    last_day = calendar.monthrange(year, mo)[1]
    month_start = f"{month_key}-01"
    month_end = f"{month_key}-{last_day:02d}"
    today_iso = today_d.isoformat()
    prev_month = _prev_month_key(month_key)

    inspectors = _inspectors()
    is_adm = bool(_is_sup_admin(name) or _is_admin(name))
    dept_roles_of = set(_my_dept_roles(name))
    mgmt_depts = dept_roles_of | set(_my_supervisor_depts(name))
    has_comp_view = bool((name in inspectors) or is_adm)
    is_ldr_user = _has_leader_role(name)
    raw_member_depts = set(_user_member_depts(name))
    req_scope = (request.query_params.get("scope") or "").strip().lower()
    req_view = (request.query_params.get("view") or "").strip().lower()
    raw_dept_param = (request.query_params.get("dept_id") or "").strip()
    req_dept_id = int(raw_dept_param) if raw_dept_param.isdigit() else None
    readonly_company_mode = bool(
        not has_comp_view
        and req_scope == "company"
        and _has_company_readonly_view(name)
    )

    # v2.5.2：按当前所处视图（view=cockpit|dept|todo|company）严格隔离日历事件与上月计划，
    # 避免兼任部门负责人的分管领导在驾驶舱混入部门任务，或纯执行人混入同部门同事任务。
    if req_view == "todo":
        cal_mode = "todo"
    elif req_view == "dept":
        cal_mode = "dept"
    elif (
        (req_view == "company" and (has_comp_view or _has_company_readonly_view(name)))
        or readonly_company_mode
        or (has_comp_view and req_view in ("", "cockpit", "ledger"))
    ):
        cal_mode = "company"
    elif req_view == "cockpit" or is_ldr_user:
        cal_mode = "leader_cockpit"
    elif mgmt_depts:
        cal_mode = "dept"
    else:
        cal_mode = "todo"

    dept_scope: set[int] = set()
    if cal_mode == "dept":
        if req_dept_id is not None and (req_dept_id in mgmt_depts or has_comp_view):
            dept_scope = {req_dept_id}
        else:
            dept_scope = set(mgmt_depts)

    events: list[dict] = []
    by_date: dict[str, list[dict]] = {}
    prev_month_plan: dict | None = None
    visible_task_depts: set[int] = set()

    _ensure_v25_schema_once()
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT * FROM sup_tasks"
                " WHERE COALESCE(soft_deleted, FALSE) = FALSE AND stage != 'archived'"
                " ORDER BY seq_no ASC, id ASC"
            )
        ).mappings().all()
        line_rows = conn.execute(
            text("SELECT * FROM sup_task_depts WHERE kind = 'resp' ORDER BY id ASC")
        ).mappings().all()
        dept_names = {
            int(r.id): str(r.name)
            for r in conn.execute(text("SELECT id, name FROM departments")).all()
        }
        cat_names = {
            int(r.id): str(r.name)
            for r in conn.execute(text("SELECT id, name FROM sup_categories")).all()
        }

        lines_by_task: dict[int, list] = {}
        for lr in line_rows:
            lines_by_task.setdefault(int(lr["task_id"]), []).append(lr)

        for r in rows:
            t_lines = lines_by_task.get(int(r["id"]), [])
            scoped_lines = t_lines
            if cal_mode == "company":
                vis = True
            elif cal_mode == "leader_cockpit":
                issue_ls = _jload_list(r.get("issue_leaders")) or (
                    [r["issue_leader"]] if r.get("issue_leader") else []
                )
                is_my_issue = name in issue_ls
                if is_my_issue:
                    vis = True
                    scoped_lines = t_lines
                else:
                    matched_lns = [
                        ln
                        for ln in t_lines
                        if name
                        in (
                            _jload_list(ln.get("lead_leaders"))
                            or ([ln["lead_leader"]] if ln.get("lead_leader") else [])
                        )
                    ]
                    vis = bool(matched_lns)
                    scoped_lines = matched_lns
            elif cal_mode == "dept":
                matched_lns = [ln for ln in t_lines if int(ln["dept_id"]) in dept_scope]
                vis = bool(matched_lns)
                scoped_lines = matched_lns
            else:  # cal_mode == "todo"
                matched_lns = [ln for ln in t_lines if ln.get("executor") == name]
                vis = bool(matched_lns)
                scoped_lines = matched_lns

            if not vis:
                continue
            visible_task_depts.update(int(ln["dept_id"]) for ln in scoped_lines)

            disp = format_display_code(r)
            cat_name = cat_names.get(int(r["category_id"]), "")
            t_dl = str(r.get("deadline") or "").strip()[:10]
            if t_dl and month_start <= t_dl <= month_end:
                ev = {
                    "date": t_dl,
                    "type": "due",
                    "type_label": "任务到期",
                    "task_id": int(r["id"]),
                    "code": r["code"],
                    "display_code": disp,
                    "title": r["title"],
                    "category_name": cat_name,
                    "dept_names": [
                        dept_names.get(int(ln["dept_id"]), "")
                        for ln in scoped_lines
                        if dept_names.get(int(ln["dept_id"]), "")
                    ],
                    "overdue": bool(t_dl < today_iso),
                    "detail": f"完成时限：{t_dl}",
                }
                events.append(ev)
                by_date.setdefault(t_dl, []).append(ev)

            # 后台静默提取的子标准时间节点（若尚无持久化 milestones 则现场提取兜底展示）
            for ln in scoped_lines:
                if ln.get("line_status") in ("line_completed", "archived"):
                    continue
                ms_list = parse_milestones_col(ln.get("milestones"))
                if not ms_list:
                    std_txt = str(ln.get("standard") or ln.get("accept_criteria") or r.get("accept_criteria") or "")
                    ms_list = extract_substandard_milestones(std_txt, deadline=str(ln.get("deadline") or t_dl))
                dnm = dept_names.get(int(ln["dept_id"]), "")
                for ms in ms_list:
                    mdue = str(ms.get("due_date") or "").strip()[:10]
                    if not mdue or not (month_start <= mdue <= month_end):
                        continue
                    if mdue == t_dl and not ms.get("title"):
                        continue
                    ev_sub = {
                        "date": mdue,
                        "type": "substandard",
                        "type_label": "阶段节点",
                        "task_id": int(r["id"]),
                        "code": r["code"],
                        "display_code": disp,
                        "title": r["title"],
                        "category_name": cat_name,
                        "dept_names": [dnm] if dnm else [],
                        "overdue": bool(not ms.get("done") and mdue < today_iso),
                        "done": bool(ms.get("done")),
                        "detail": str(ms.get("title") or "阶段节点要求"),
                    }
                    events.append(ev_sub)
                    by_date.setdefault(mdue, []).append(ev_sub)

        # 读取上月月报的「本月工作计划」作为当月工作计划参考条（严格按当前视图与角色部门视野隔离，严禁泄漏全公司）
        if sa.inspect(conn).has_table("sup_mreports") and sa.inspect(conn).has_table("sup_mreport_issues"):
            all_company_plan = cal_mode == "company"
            if cal_mode == "leader_cockpit":
                target_depts = sorted(visible_task_depts)
            elif cal_mode == "dept":
                target_depts = sorted(dept_scope)
            elif cal_mode == "todo":
                target_depts = sorted(raw_member_depts | visible_task_depts)
            else:
                target_depts = []
            if all_company_plan or target_depts:
                mr_query = (
                    "SELECT m.dept_id, m.sections, d.name AS dept_name"
                    " FROM sup_mreports m"
                    " JOIN sup_mreport_issues i ON i.id = m.issue_id"
                    " LEFT JOIN departments d ON d.id = m.dept_id"
                    " WHERE i.month = :pm AND (i.period_type = 'monthly' OR i.period_type IS NULL)"
                )
                mr_params: dict[str, Any] = {"pm": prev_month}
                if not all_company_plan:
                    ph = ", ".join(f":md_{i}" for i in range(len(target_depts)))
                    mr_query += f" AND m.dept_id IN ({ph})"
                    for i, did in enumerate(target_depts):
                        mr_params[f"md_{i}"] = did
                mr_query += " ORDER BY m.id DESC"
                mr_rows = conn.execute(text(mr_query), mr_params).mappings().all()
                plan_items: list[dict] = []
                for mr in mr_rows:
                    sec_dict = _jload_dict(mr.get("sections"))
                    ptxt = _extract_plan_section(sec_dict)
                    if ptxt:
                        lines_p = [ln.strip() for ln in ptxt.splitlines() if ln.strip()]
                        plan_items.append(
                            {
                                "dept_id": int(mr["dept_id"]),
                                "dept_name": str(mr.get("dept_name") or ""),
                                "text": ptxt,
                                "lines": lines_p[:12],
                            }
                        )
                if plan_items:
                    first_line = plan_items[0]["lines"][0] if plan_items[0]["lines"] else plan_items[0]["text"][:60]
                    prev_month_plan = {
                        "source_period": prev_month,
                        "title": f"{year}年{mo}月工作计划（源自 {prev_month} 月报）",
                        "summary": first_line[:80],
                        "depts": plan_items,
                    }

    events.sort(key=lambda e: (e["date"], 0 if e["type"] == "due" else 1, e["task_id"]))
    return {
        "month": month_key,
        "year": year,
        "month_num": mo,
        "prev_month": prev_month,
        "today": today_iso,
        "events": events,
        "by_date": by_date,
        "prev_month_plan": prev_month_plan,
    }
