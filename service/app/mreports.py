"""督办 2.5 双周期（月报+周报）自动幂等就绪、1:1 国企公文四章正文与标准五列合并附表协同工具。"""

import asyncio
import base64
import calendar as _cal
import datetime
import hashlib
import json
import os
import re
import urllib.parse

import sqlalchemy as sa
from fastapi import Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import text

from app.auth_org import (
    _identify,
    _is_inspector,
    _my_dept_roles,
    _my_supervisor_depts,
    _real_names_map,
    _require_browser,
    _require_inspector,
    _require_inspector_or_admin,
    _require_user,
    _user_member_depts,
    get_org_name,
)
from app.db import (
    CN_TZ,
    _jload_dict,
    _jload_list,
    _now_iso,
    _safe_date,
    check_b64_size_limit,
    check_bytes_limit,
    check_content_length_limit,
    engine,
    format_display_code,
    read_upload_bounded,
    today_cn,
)
from app.doc_extract import sanitize_filename
from app.llm import LLMServiceError, call_gateway_json
from app.mreport_docx_tpl import (
    decode_markers,
    normalise_markers,
    normalize_task_match_key,
    parse_docx_template_llm,
    parse_docx_template_rules,
    parse_filled_department_docx,
    render_mreport_with_docx_template,
)
from app.mreport_merge import (
    build_baseline_master_sections,
    build_merged_workbook_bytes,
    build_period_fulfillment_check,
    build_period_merge_preview,
    compute_mreport_fill_counts,
    create_issue_snapshot,
    ensure_v32_mreport_schema,
    execute_period_merge,
    extract_issue_merge_meta,
    get_snapshot_record,
    list_issue_snapshots,
    load_source_backfill_payload,
    prepare_all_words_zip_items,
    render_all_words_zip_bytes,
    resolve_effective_stats_window,
    rollback_issue_snapshot,
    sync_report_progress_to_ledger,
)
from app.tasks_flow import get_dept_short_map, shorten_dept_name
from app.xexport import (
    MASTER_MREPORT_SECTION_TITLES,
    clean_chapter_title,
    export_master_mreport_docx,
    export_mreport_docx,
    normalize_master_sections,
)

_OFFICIAL_5COL_HEADERS = [
    "Ⅰ级分类",
    "Ⅱ级分类",
    "任务内容",
    "牵头部门（中心）",
    "工作进展",
]
_ANNUAL_7COL_HEADERS = [
    "序号",
    "工作任务",
    "分项指标",
    "工作要求",
    "完成标准",
    "牵头部门（中心）",
    "工作进展",
]
_MEETING_5COL_HEADERS = [
    "序号",
    "工作任务",
    "完成标准",
    "牵头部门（中心）",
    "工作进展",
]

_HTML_TAG_STRIP_RE = re.compile(
    r"<!--[\s\S]*?-->|</?[a-zA-Z][a-zA-Z0-9-]*(?:\s[^<>]*?)?/?>"
)
_CTRL_STRIP_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_ISSUE_TPL_SPEC_CACHE: dict[str, dict] = {}


def _strip_plain_text(raw: object) -> str:
    """剥离粘贴或外部带入的富文本标签与控制字符，保留干净纯文本与换行。"""
    s = str(raw or "").replace("\r\n", "\n").replace("\r", "\n")
    s = _HTML_TAG_STRIP_RE.sub("", s)
    s = _CTRL_STRIP_RE.sub("", s)
    return s


def _lookup_section_val(sec_map: dict, sec_name: str) -> tuple[bool, str]:
    if not isinstance(sec_map, dict):
        return False, ""
    if sec_name in sec_map:
        return True, str(sec_map.get(sec_name) or "")
    target_bare = clean_chapter_title(sec_name)
    if target_bare:
        for k, v in sec_map.items():
            if clean_chapter_title(k) == target_bare:
                return True, str(v or "")
    return False, ""


def _extract_issue_template_spec(conn, issue_or_mr: dict | None, pt: str) -> dict:
    """提取当期月报有效章节顺序与督办专责导入母版全部章节正文（含第 1 章模板内容，不丢任何模板原文）。"""
    tpl_id = (issue_or_mr or {}).get("template_id")
    tpl_rec = _mr_template_record(conn, tpl_id, period_type=pt)
    cfg = tpl_rec["config"]
    default_secs = list(cfg.get("sections") or _default_tpl_for_period_type(pt)["sections"])
    base_bodies = dict((tpl_rec.get("markers") or {}).get("section_bodies") or cfg.get("section_bodies") or {})

    raw_b64 = str((issue_or_mr or {}).get("template_docx_b64") or "").strip()
    if not raw_b64:
        raw_b64 = str(tpl_rec.get("docx_data") or "").strip()
    if raw_b64:
        digest = hashlib.sha256(raw_b64.encode("ascii", errors="ignore")).hexdigest()
        cached = _ISSUE_TPL_SPEC_CACHE.get(digest)
        if cached is not None:
            return {
                "section_order": list(cached["section_order"]),
                "template_section_bodies": dict(cached["template_section_bodies"]),
                "has_uploaded_template": bool(cached["has_uploaded_template"]),
            }
        try:
            tpl_bytes = _decode_docx_b64(raw_b64)
            parsed = parse_docx_template_rules(tpl_bytes)
            raw_secs = parsed.get("sections") or []
            p_secs: list[str] = []
            seen_secs: set[str] = set()
            for s in raw_secs:
                raw_t = str(s.get("title") if isinstance(s, dict) else s or "").strip()
                cleaned_t = clean_chapter_title(raw_t) or raw_t
                if cleaned_t and cleaned_t not in seen_secs:
                    seen_secs.add(cleaned_t)
                    p_secs.append(cleaned_t)
            p_bodies = parsed.get("section_bodies") or {}
            eff_order = p_secs or default_secs
            eff_bodies: dict[str, str] = {}
            for s_name in eff_order:
                val = str(p_bodies.get(s_name) or "").strip()
                if not val:
                    s_bare = clean_chapter_title(s_name)
                    for bk, bv in p_bodies.items():
                        if clean_chapter_title(bk) == s_bare and str(bv or "").strip():
                            val = str(bv).strip()
                            break
                eff_bodies[s_name] = _strip_plain_text(val) if val else ""
            spec = {
                "section_order": eff_order,
                "template_section_bodies": eff_bodies,
                "has_uploaded_template": True,
            }
            if len(_ISSUE_TPL_SPEC_CACHE) > 64:
                _ISSUE_TPL_SPEC_CACHE.clear()
            _ISSUE_TPL_SPEC_CACHE[digest] = spec
            return {
                "section_order": list(spec["section_order"]),
                "template_section_bodies": dict(spec["template_section_bodies"]),
                "has_uploaded_template": True,
            }
        except Exception:
            pass

    eff_bodies_fb: dict[str, str] = {}
    for s_name in default_secs:
        val = str(base_bodies.get(s_name) or "").strip()
        if not val:
            s_bare = clean_chapter_title(s_name)
            for bk, bv in base_bodies.items():
                if clean_chapter_title(bk) == s_bare and str(bv or "").strip():
                    val = str(bv).strip()
                    break
        eff_bodies_fb[s_name] = _strip_plain_text(val) if val else ""
    return {
        "section_order": default_secs,
        "template_section_bodies": eff_bodies_fb,
        "has_uploaded_template": False,
    }

_MR_DEFAULT_MONTHLY_TEMPLATE = {
    "sections": [
        "上月工作开展情况",
        "本月工作计划",
        "工作提醒",
        "存在问题及建议",
    ],
    "tables": [
        {
            "name": "附表1 · 年度重点工作开展情况表",
            "table_kind": "annual",
            "role_kind": "resp",
            "layout": "official_5col",
            "columns": list(_OFFICIAL_5COL_HEADERS),
        },
        {
            "name": "附表2 · 本月重点督办及在办例会任务进展表",
            "table_kind": "meeting",
            "role_kind": "resp",
            "layout": "official_5col",
            "columns": list(_OFFICIAL_5COL_HEADERS),
        },
    ],
}

_MR_DEFAULT_WEEKLY_TEMPLATE = {
    "sections": [
        "本周工作开展情况",
        "下周工作计划",
        "工作提醒",
        "存在问题及建议",
    ],
    "tables": [
        {
            "name": "附表1 · 年度重点工作开展情况表",
            "table_kind": "annual",
            "role_kind": "resp",
            "layout": "official_5col",
            "columns": list(_OFFICIAL_5COL_HEADERS),
        },
        {
            "name": "附表2 · 本月重点督办及在办例会任务进展表",
            "table_kind": "meeting",
            "role_kind": "resp",
            "layout": "official_5col",
            "columns": list(_OFFICIAL_5COL_HEADERS),
        },
    ],
}

_LINE_STATUS_ZH = {
    "pending_assign": "待指派",
    "pending_ack": "待配合知晓",
    "coop_acked": "已知晓配合",
    "pending_plan": "待确认完成标准",
    "pending_accept": "完成标准审核中",
    "branch_approved": "待终审",
    "active": "推进中",
    "line_completed": "本部门已结项",
    "archived": "已归档",
}


def normalize_period_type(raw_pt: str | None, period_key: str | None = None) -> str:
    pt = str(raw_pt or "").strip().lower()
    if pt in ("weekly", "monthly"):
        return pt
    pk = str(period_key or "").strip()
    if re.fullmatch(r"\d{4}-W\d{2}", pk, flags=re.IGNORECASE):
        return "weekly"
    return "monthly"


def default_period_key(period_type: str, today: datetime.date | None = None) -> str:
    d = today or today_cn()
    if period_type == "weekly":
        iy, iw, _ = d.isocalendar()
        return f"{iy:04d}-W{iw:02d}"
    return f"{d.year:04d}-{d.month:02d}"


def validate_period_key(period_type: str, raw_key: str) -> tuple[str | None, str | None]:
    pk = str(raw_key or "").strip().upper()
    if period_type == "weekly":
        m = re.fullmatch(r"(\d{4})-W(\d{2})", pk)
        if not m:
            return None, "周次格式须为 YYYY-Www（如 2026-W48）"
        try:
            datetime.date.fromisocalendar(int(m.group(1)), int(m.group(2)), 1)
        except ValueError:
            return None, f"无效的 ISO 周次：{pk}"
        return f"{int(m.group(1)):04d}-W{int(m.group(2)):02d}", None

    m = re.fullmatch(r"(\d{4})-(0[1-9]|1[0-2])", pk)
    if not m:
        return None, "月份格式须为 YYYY-MM（如 2026-11）"
    return pk, None


def format_period_meta(period_type: str, period_key: str) -> dict:
    pt = normalize_period_type(period_type, period_key)
    pk = str(period_key or "").strip()
    if pt == "weekly":
        m = re.fullmatch(r"(\d{4})-W(\d{2})", pk, flags=re.IGNORECASE)
        if m:
            y, w = int(m.group(1)), int(m.group(2))
            try:
                mon = datetime.date.fromisocalendar(y, w, 1)
                sun = datetime.date.fromisocalendar(y, w, 7)
                rng = f"{mon.month}月{mon.day}日—{sun.month}月{sun.day}日"
                norm_pk = f"{y:04d}-W{w:02d}"
                return {
                    "period_type": "weekly",
                    "period": norm_pk,
                    "period_label": f"{y}年第{w}周（{rng}）",
                    "doc_title": "周度工作情况汇报",
                    "doc_subtitle": f"（{y}年第{w}周 · {rng}）",
                    "start_date": mon.isoformat(),
                    "end_date": sun.isoformat(),
                }
            except ValueError:
                pass
        return {
            "period_type": "weekly",
            "period": pk,
            "period_label": pk,
            "doc_title": "周度工作情况汇报",
            "doc_subtitle": f"（{pk}）" if pk else "",
            "start_date": "",
            "end_date": "",
        }

    m = re.fullmatch(r"(\d{4})-(\d{2})", pk)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
        if 1 <= mo <= 12:
            ld = _cal.monthrange(y, mo)[1]
            norm_pk = f"{y:04d}-{mo:02d}"
            return {
                "period_type": "monthly",
                "period": norm_pk,
                "period_label": f"{y}年{mo}月",
                "doc_title": "月度工作情况汇报",
                "doc_subtitle": f"（{y}年{mo}月）",
                "start_date": f"{y:04d}-{mo:02d}-01",
                "end_date": f"{y:04d}-{mo:02d}-{ld:02d}",
            }
    return {
        "period_type": "monthly",
        "period": pk,
        "period_label": pk,
        "doc_title": "月度工作情况汇报",
        "doc_subtitle": f"（{pk}）" if pk else "",
        "start_date": "",
        "end_date": "",
    }


def _default_tpl_for_period_type(period_type: str) -> dict:
    return (
        _MR_DEFAULT_WEEKLY_TEMPLATE
        if period_type == "weekly"
        else _MR_DEFAULT_MONTHLY_TEMPLATE
    )


def _mr_template_record(
    conn, template_id: int | None, period_type: str = "monthly"
) -> dict:
    """读取模板配置、Word 母版 Base64 及识别锚点（兼容未跑 0031 迁移的轻量测试表）。"""
    fallback = _default_tpl_for_period_type(period_type)
    insp = sa.inspect(conn)
    if template_id and insp.has_table("sup_mreport_templates"):
        row = conn.execute(
            text("SELECT * FROM sup_mreport_templates WHERE id = :i"),
            {"i": template_id},
        ).mappings().first()
        if row:
            loaded = _jload_dict(row.get("config")) or fallback
            raw_markers = row.get("markers")
            markers = (
                decode_markers(raw_markers)
                if raw_markers
                else decode_markers(loaded.get("markers"))
            )
            return {
                "config": loaded,
                "docx_filename": str(row.get("docx_filename") or ""),
                "docx_data": str(row.get("docx_data") or ""),
                "markers": markers,
            }
    return {
        "config": fallback,
        "docx_filename": "",
        "docx_data": "",
        "markers": normalise_markers(None),
    }


def _mr_template_cfg(
    conn, template_id: int | None, period_type: str = "monthly"
) -> dict:
    return _mr_template_record(conn, template_id, period_type=period_type)["config"]


def _ensure_default_templates_in_tx(conn) -> None:
    insp = sa.inspect(conn)
    if not insp.has_table("sup_mreport_templates"):
        return
    tpl_cols = {c["name"] for c in insp.get_columns("sup_mreport_templates")}
    pt_sel = ", period_type" if "period_type" in tpl_cols else ""
    rows = conn.execute(
        text(f"SELECT id, name{pt_sel} FROM sup_mreport_templates ORDER BY id")
    ).mappings().all()

    has_monthly = False
    has_weekly = False
    for r in rows:
        pt = str(
            r.get("period_type")
            or ("weekly" if "周报" in str(r.get("name") or "") else "monthly")
        )
        if pt == "weekly":
            has_weekly = True
        else:
            has_monthly = True

    now_iso = _now_iso()

    def _insert_tpl(name: str, pt: str, cfg: dict) -> int:
        cols = ["name", "config"]
        params: dict = {"name": name, "config": json.dumps(cfg, ensure_ascii=False)}
        if "period_type" in tpl_cols:
            cols.append("period_type")
            params["period_type"] = pt
        if "enabled" in tpl_cols:
            cols.append("enabled")
            params["enabled"] = True
        if "created_by" in tpl_cols:
            cols.append("created_by")
            params["created_by"] = "system"
        if "created_at" in tpl_cols:
            cols.append("created_at")
            params["created_at"] = now_iso
        col_sql = ", ".join(cols)
        val_sql = ", ".join(f":{c}" for c in cols)
        return int(
            conn.execute(
                text(f"INSERT INTO sup_mreport_templates ({col_sql}) VALUES ({val_sql}) RETURNING id"),
                params,
            ).scalar()
            or 0
        )

    if not has_monthly:
        _insert_tpl("标准公文月报模板", "monthly", _MR_DEFAULT_MONTHLY_TEMPLATE)
    if not has_weekly and ("period_type" in tpl_cols or not rows):
        _insert_tpl("标准公文周报模板", "weekly", _MR_DEFAULT_WEEKLY_TEMPLATE)


def _configured_code_set(env_key: str, default_codes: tuple[str, ...]) -> set[str]:
    raw = (os.environ.get(env_key) or "").strip()
    if raw:
        parsed = {tok.strip().upper() for tok in re.split(r"[,，;\s]+", raw) if tok.strip()}
        if parsed:
            return parsed
    return {c.upper() for c in default_codes}


def _classify_branch_group_kind(
    category_code: str,
    category_config,
    raw_l1: str,
) -> str:
    """按任务类别配置（config.mreport_group）与类别 code 动态归类为年度重点(annual)或会议部署(meeting)。"""
    cfg = category_config if isinstance(category_config, dict) else _jload_dict(category_config)
    explicit = str(cfg.get("mreport_group") or "").strip().lower()
    if explicit in ("annual", "meeting"):
        return explicit

    code = str(category_code or "").strip().upper()
    annual_codes = _configured_code_set("DSH_SUP_ANNUAL_CATEGORY_CODES", ("NDMB", "L1388_235"))
    meeting_codes = _configured_code_set("DSH_SUP_MEETING_CATEGORY_CODES", ("ZYH", "LDZS"))
    if code in annual_codes:
        return "annual"
    if code in meeting_codes:
        return "meeting"

    l1 = str(raw_l1 or "").strip()
    if l1 and l1 != "综合重点工作":
        return "annual"
    if cfg.get("cockpit_collapse") is True or cfg.get("default_freq") in ("monthly", "quarterly"):
        return "annual"
    return "meeting"


def get_dept_mreport_branches(
    conn,
    dept_id: int,
    month: str = "",
    *,
    period_type: str | None = None,
    stats_from: str = "",
    stats_to: str = "",
) -> list[dict]:
    """按固定任务编号（code）拉取本部门全部主办与配合支线（兼容月报、周报与自定义例会实绩统计窗口，配合支线优先读取 coop_note）。"""
    pt = normalize_period_type(period_type, month)
    meta = format_period_meta(pt, month) if month else None
    insp = sa.inspect(conn)
    td_cols = {c["name"] for c in insp.get_columns("sup_task_depts")} if insp.has_table("sup_task_depts") else set()
    t_cols = {c["name"] for c in insp.get_columns("sup_tasks")} if insp.has_table("sup_tasks") else set()
    coop_sel = ", d.coop_note AS line_coop_note" if "coop_note" in td_cols else ""
    exec_sel = ", d.executor AS line_executor" if "executor" in td_cols else ""
    sd_where = " AND COALESCE(t.soft_deleted, FALSE) = FALSE" if "soft_deleted" in t_cols else ""

    sql = (
        "SELECT d.kind AS line_kind, d.line_status, d.standard AS line_standard,"
        " d.deadline AS line_deadline, d.progress_pct AS line_pct,"
        " d.progress_note AS line_note, d.report_status AS line_rep_status"
        f"{coop_sel}{exec_sel},"
        " t.*, c.name AS category_name, c.code AS category_code, c.config AS category_config"
        " FROM sup_task_depts d"
        " JOIN sup_tasks t ON t.id = d.task_id"
        " JOIN sup_categories c ON c.id = t.category_id"
        f" WHERE d.dept_id = :d AND d.kind = 'resp'{sd_where}"
    )
    params: dict = {"d": dept_id}
    custom_win = resolve_effective_stats_window(stats_from, stats_to, meta)
    if custom_win is not None:
        eff_sd, eff_ed = custom_win
        sql += (
            " AND ((COALESCE(t.assign_date, '') = '' OR SUBSTR(t.assign_date, 1, 10) <= :ed)"
            "  AND (t.stage != 'archived'"
            "   OR SUBSTR(COALESCE(t.archived_at, ''), 1, 10) BETWEEN :sd AND :ed"
            "   OR EXISTS ("
            "     SELECT 1 FROM sup_reports r WHERE r.task_id = t.id AND r.dept_id = :d"
            "     AND r.status != 'voided'"
            "     AND SUBSTR(COALESCE(r.submitted_at, ''), 1, 10) BETWEEN :sd AND :ed"
            "   )))"
        )
        params["sd"] = eff_sd
        params["ed"] = eff_ed
    elif month and pt == "weekly" and meta and meta["start_date"]:
        sql += (
            " AND (t.stage != 'archived'"
            "  OR SUBSTR(COALESCE(t.archived_at, ''), 1, 10) BETWEEN :sd AND :ed"
            "  OR EXISTS ("
            "    SELECT 1 FROM sup_reports r WHERE r.task_id = t.id AND r.dept_id = :d"
            "    AND r.status != 'voided'"
            "    AND SUBSTR(COALESCE(r.submitted_at, ''), 1, 10) BETWEEN :sd AND :ed"
            "  ))"
        )
        params["sd"] = meta["start_date"]
        params["ed"] = meta["end_date"]
    elif month:
        sql += (
            " AND (t.stage != 'archived' OR SUBSTR(COALESCE(t.archived_at, ''), 1, 7) = :m"
            "  OR EXISTS ("
            "    SELECT 1 FROM sup_reports r WHERE r.task_id = t.id AND r.dept_id = :d"
            "    AND r.status != 'voided'"
            "    AND SUBSTR(COALESCE(r.submitted_at, ''), 1, 7) = :m"
            "  ))"
        )
        params["m"] = month
    else:
        sql += " AND t.stage != 'archived'"
    sql += " ORDER BY CASE WHEN d.kind = 'resp' THEN 0 ELSE 1 END, t.l1_name, t.l2_name, t.id"

    rows = conn.execute(text(sql), params).mappings().all()
    resp_dept_names: dict[int, list[str]] = {}
    if insp.has_table("departments"):
        for rr in conn.execute(
            text(
                "SELECT l.task_id, dp.name FROM sup_task_depts l"
                " JOIN departments dp ON dp.id = l.dept_id"
                " WHERE l.kind = 'resp' ORDER BY l.id"
            )
        ).all():
            resp_dept_names.setdefault(rr.task_id, []).append(rr.name)

    short_map = get_dept_short_map(conn=conn)
    out = []
    for r in rows:
        latest_rep = conn.execute(
            text(
                "SELECT report_status, progress_note, progress_pct, submitted_at"
                " FROM sup_reports WHERE task_id = :t AND dept_id = :d"
                " AND submitted_at IS NOT NULL AND status != 'voided' ORDER BY id DESC LIMIT 1"
            ),
            {"t": r["id"], "d": dept_id},
        ).mappings().first()
        coop_note_txt = str(r.get("line_coop_note") or "").strip()
        if r["line_kind"] == "coop" and coop_note_txt:
            note = coop_note_txt
        else:
            note = (
                (latest_rep["progress_note"] if latest_rep else "")
                or r["line_note"]
                or ""
            )
        pct = (
            latest_rep["progress_pct"]
            if latest_rep and latest_rep["progress_pct"] is not None
            else r["line_pct"]
        )
        st = (
            "已完成"
            if r["line_status"] in ("line_completed", "archived")
            else (
                (latest_rep["report_status"] if latest_rep else "")
                or r["line_rep_status"]
                or _LINE_STATUS_ZH.get(r["line_status"], "推进中")
            )
        )
        raw_l1 = str(r.get("l1_name") or "").strip()
        raw_l2 = str(r.get("l2_name") or "").strip()
        raw_l3 = str(r.get("l3_name") or "").strip()
        cls_label = "/".join(x for x in (raw_l1, raw_l2, raw_l3) if x) or r["category_name"]
        group_kind = _classify_branch_group_kind(
            r.get("category_code") or "",
            r.get("category_config"),
            raw_l1,
        )
        resp_full_list = resp_dept_names.get(r["id"]) or []
        resp_short_list = [shorten_dept_name(nm, short_map=short_map) for nm in resp_full_list if nm]
        out.append(
            {
                "task_id": r["id"],
                "code": r["code"],
                "display_code": format_display_code(r),
                "title": r["title"],
                "category_id": r["category_id"],
                "category_name": r["category_name"],
                "raw_l1": raw_l1,
                "raw_l2": raw_l2,
                "l1_name": raw_l1 or "综合重点工作",
                "l2_name": raw_l2 or "常规推进",
                "l3_name": raw_l3,
                "classify_label": cls_label,
                "group_kind": group_kind,
                "line_kind": r["line_kind"],
                "line_status": r["line_status"],
                "executor": str(r.get("line_executor") or "").strip(),
                "coop_note": coop_note_txt,
                "resp_dept_label": "、".join(resp_full_list),
                "resp_short_label": "、".join(resp_short_list),
                "standard": str(r.get("line_standard") or r.get("accept_criteria") or "").strip(),
                "deadline": r["line_deadline"] or r.get("deadline") or "",
                "progress_note": note,
                "progress_pct": pct,
                "status_label": st,
                "latest_submitted_at": str(latest_rep["submitted_at"] or "") if latest_rep else "",
                "included": bool(r.get("included", True)),
            }
        )
    return out


def _mr_fill_tables(
    conn,
    cfg: dict,
    dept_id: int,
    month: str,
    dept_name: str,
    prev_tables: list | None = None,
    *,
    period_type: str | None = None,
    preserve_empty_saved: bool = False,
    stats_from: str = "",
    stats_to: str = "",
) -> list[dict]:
    """按唯一不可变 _code 生成官方五列合并附表（彻底去掉裸露的「任务编号」列，保留已保存行内编辑）。"""
    pt = normalize_period_type(period_type, month)
    branches = get_dept_mreport_branches(
        conn, dept_id, month, period_type=pt, stats_from=stats_from, stats_to=stats_to
    )

    prev_rows_by_code: dict[tuple[str, str], dict] = {}
    prev_rows_by_disp: dict[tuple[str, str], dict] = {}
    for ptb in prev_tables or []:
        if not isinstance(ptb, dict):
            continue
        rk_prev = ptb.get("role_kind") or ("coop" if "配合" in str(ptb.get("name") or "") else "resp")
        for pr in ptb.get("rows") or []:
            if not isinstance(pr, dict):
                continue
            cd = str(pr.get("_code") or pr.get("任务编号") or "").strip()
            if cd:
                prev_rows_by_code[(rk_prev, cd)] = dict(pr)
            dc = str(pr.get("display_code") or "").strip()
            if dc:
                prev_rows_by_disp[(rk_prev, dc)] = dict(pr)

    meeting_col1_label = (
        "本周周例会及临时工作" if pt == "weekly" else "上月月度会及临时工作"
    )

    out = []
    # v2.5.0 纯月报仅保留主办双附表（取消配合附表，彻底隐藏任务编号改用序号 1, 2, 3...）：
    # 附表 1：年度目标任务表；附表 2：本月专责导入重点事项（置顶）+ 跨月在办周月会/批示任务进展表
    resp_branches = [b for b in branches if b["line_kind"] == "resp"]
    annual_items = sorted(
        [b for b in resp_branches if b["group_kind"] == "annual"],
        key=lambda x: (
            x["raw_l1"] or x["category_name"],
            x["raw_l2"] or x["category_name"],
            x["task_id"],
        ),
    )
    meeting_items = sorted(
        [b for b in resp_branches if b["group_kind"] != "annual"],
        key=lambda x: (
            0 if (month and str(x.get("deadline") or "").startswith(month)) else 1,
            x["task_id"],
        ),
    )

    def _build_rows(items: list[dict], *, table_kind: str) -> list[dict]:
        rows_out: list[dict] = []
        for seq_i, b in enumerate(items, start=1):
            col1 = (b["raw_l1"] or b["category_name"]) if table_kind == "annual" else meeting_col1_label
            col2 = (b["raw_l2"] or str(seq_i)) if table_kind == "annual" else str(seq_i)
            saved_row = (
                prev_rows_by_code.get(("resp", b["code"]))
                or prev_rows_by_disp.get(("resp", b["display_code"]))
                or {}
            )
            saved_title = str(
                saved_row.get("col3") or saved_row.get("任务内容") or ""
            ).strip()
            col3 = str(saved_row.get("col3") or "").strip() or b["title"] or saved_title
            default_col4 = b["resp_dept_label"] or dept_name
            col4 = (
                str(saved_row.get("col4") or saved_row.get("牵头部门（中心）") or "").strip()
                or default_col4
            )
            saved_prog = _strip_plain_text(
                saved_row.get("col5") if "col5" in saved_row else (saved_row.get("工作进展") or "")
            ).strip()
            # 左侧工作进展默认纯空白留给用户填写本期最新，绝不代填历史进展；历史最新统一放右侧 ref_* 参考字段
            col5 = saved_prog
            std_txt = str(b.get("standard") or "").strip()
            row_item = {
                "seq": seq_i,
                "_code": b["code"],
                "task_id": b["task_id"],
                "display_code": b["display_code"],
                "group_kind": b["group_kind"],
                "status_label": b["status_label"],
                "progress_pct": b["progress_pct"],
                "col1": col1,
                "col2": col2,
                "col3": col3,
                "standard": std_txt,
                "col4": col4,
                "col5": col5,
                "ref_progress_note": str(b.get("progress_note") or "").strip(),
                "ref_progress_pct": b.get("progress_pct"),
                "ref_status_label": str(b.get("status_label") or "").strip(),
                "ref_submitted_at": str(b.get("latest_submitted_at") or "").strip(),
                "deadline": str(b.get("deadline") or "").strip(),
                "序号": seq_i,
                "Ⅰ级分类": col1,
                "Ⅱ级分类": col2,
                "工作任务": col1 if table_kind == "annual" else col3,
                "分项指标": col2 if table_kind == "annual" else "",
                "工作要求": col3,
                "任务内容": col3,
                "完成标准": std_txt,
                "牵头部门（中心）": col4,
                "工作进展": col5,
            }
            if "sync_pct" in saved_row and saved_row["sync_pct"] is not None:
                row_item["sync_pct"] = saved_row["sync_pct"]
            rows_out.append(row_item)
        return rows_out

    out.append(
        {
            "name": "附表1 · 年度重点工作任务",
            "table_kind": "annual",
            "role_kind": "resp",
            "kind": "resp",
            "layout": "annual_7col",
            "columns": list(_ANNUAL_7COL_HEADERS),
            "group_cols": ["工作任务", "分项指标"],
            "rows": _build_rows(annual_items, table_kind="annual"),
        }
    )
    out.append(
        {
            "name": "附表2 · 周月会部署任务",
            "table_kind": "meeting",
            "role_kind": "resp",
            "kind": "resp",
            "layout": "meeting_5col",
            "columns": list(_MEETING_5COL_HEADERS),
            "group_cols": [],
            "rows": _build_rows(meeting_items, table_kind="meeting"),
        }
    )
    return out


def _fmt_status_breakdown(items: list[dict]) -> str:
    done_n = sum(1 for b in items if b["status_label"] == "已完成")
    lag_n = sum(1 for b in items if b["status_label"] in ("滞后", "延期"))
    norm_n = max(0, len(items) - done_n - lag_n)
    parts: list[str] = []
    if done_n > 0:
        parts.append(f"已完成{done_n}项")
    if norm_n > 0 or (done_n == 0 and lag_n == 0):
        parts.append(f"正常推进{norm_n}项")
    if lag_n > 0:
        parts.append(f"滞后{lag_n}项")
    return "，".join(parts)


def _mr_stats_sentence(
    conn,
    dept_id: int,
    month: str,
    *,
    period_type: str | None = None,
    stats_from: str = "",
    stats_to: str = "",
) -> str:
    """平台直算第一章统计导语：
    - 若本部门本期关联任务数为 0，严格返回空串 ""（严禁输出 0 项冗余导语或占位符）；
    - 对有任务部门，贴合国企公文真实口径分条统计会议/临时部署与年度重点工作（仅主办事项，不含只读配合），末句落（详见附表）。
    """
    pt = normalize_period_type(period_type, month)
    branches = get_dept_mreport_branches(
        conn, dept_id, month, period_type=pt, stats_from=stats_from, stats_to=stats_to
    )
    if not branches:
        return ""

    resp = [b for b in branches if b["line_kind"] == "resp"]
    annual_resp = [b for b in resp if b.get("group_kind") == "annual"]
    meeting_resp = [b for b in resp if b.get("group_kind") != "annual"]

    meeting_prefix = (
        "本周周例会及临时部署重点工作"
        if pt == "weekly"
        else "上月月度会及临时部署重点工作"
    )
    clauses: list[str] = []
    if meeting_resp:
        clauses.append(
            f"{meeting_prefix}{len(meeting_resp)}项，{_fmt_status_breakdown(meeting_resp)}。"
        )
    if annual_resp:
        clauses.append(
            f"本部门承担公司年度重点工作{len(annual_resp)}项，{_fmt_status_breakdown(annual_resp)}。"
        )
    if not clauses:
        return ""

    if len(clauses) == 1:
        return clauses[0][:-1] + "。（详见附表）"

    numbered = [f"{i}.{c}" for i, c in enumerate(clauses, start=1)]
    numbered[-1] = numbered[-1][:-1] + "。（详见附表）"
    return "\n".join(numbered)


_STATS_GUARD_RE = re.compile(
    r"^(?:"
    r"(?:\d+\.(?:上月月度会|本周周例会|本部门承担公司年度重点工作|参与跨部门配合重点工作)[^\n]*\n?)+"
    r"|(?:上月月度会|本周周例会|本部门承担公司年度重点工作|参与跨部门配合重点工作)[^。\n]*。?(?:（详见附表）)?\n*"
    r"|本期本部门共承担主办重点任务\d+项[^。]*。\n*"
    r"|上月月度会布置\d+项[^。]*。\n*"
    r")+"
)


def _mr_guard_stats(sections: dict, stats: str, first_sec: str | None) -> dict:
    out = dict(sections or {})
    if first_sec and first_sec in out:
        body = _STATS_GUARD_RE.sub("", str(out[first_sec] or "")).lstrip("\n")
        if stats:
            out[first_sec] = stats + ("\n" + body if body.strip() else "")
        else:
            out[first_sec] = body
    return out


def ensure_period_mreports(
    conn,
    period_type: str,
    period_key: str,
    *,
    actor: str = "system",
    template_id: int | None = None,
    dept_ids: list[int] | set[int] | None = None,
) -> int | None:
    """按需幂等确保指定 (period_type, period_key) 下期次记录与目标启用部门草稿行完整就绪（支持按 dept_ids 仅生成参与部门）。"""
    insp = sa.inspect(conn)
    if not (
        insp.has_table("sup_mreport_issues")
        and insp.has_table("sup_mreports")
        and insp.has_table("departments")
    ):
        return None

    pt = normalize_period_type(period_type, period_key)
    norm_key, v_err = validate_period_key(pt, period_key)
    if v_err or not norm_key:
        return None

    now_iso = _now_iso()
    has_tpl_table = insp.has_table("sup_mreport_templates")
    if has_tpl_table:
        _ensure_default_templates_in_tx(conn)
        tpl_cols = {c["name"] for c in insp.get_columns("sup_mreport_templates")}
        if template_id:
            tpl_id = template_id
        elif "period_type" in tpl_cols:
            tpl_id = conn.execute(
                text(
                    "SELECT id FROM sup_mreport_templates"
                    " WHERE enabled = true AND period_type = :pt ORDER BY id LIMIT 1"
                ),
                {"pt": pt},
            ).scalar()
        else:
            tpl_id = conn.execute(
                text("SELECT id FROM sup_mreport_templates WHERE enabled = true ORDER BY id LIMIT 1")
            ).scalar()
    else:
        tpl_id = template_id or 1

    iss_cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
    if "period_type" in iss_cols:
        existing_issue = conn.execute(
            text("SELECT * FROM sup_mreport_issues WHERE period_type = :pt AND month = :m LIMIT 1"),
            {"pt": pt, "m": norm_key},
        ).mappings().first()
    else:
        existing_issue = conn.execute(
            text("SELECT * FROM sup_mreport_issues WHERE month = :m LIMIT 1"),
            {"m": norm_key},
        ).mappings().first()

    if existing_issue:
        issue_id = int(existing_issue["id"])
        eff_tpl_id = existing_issue.get("template_id") or tpl_id
        iss_sf = str(existing_issue.get("stats_from") or "")
        iss_st = str(existing_issue.get("stats_to") or "")
    else:
        iss_sf = ""
        iss_st = ""
        ins_cols = ["month"]
        ins_params: dict = {"month": norm_key}
        if "period_type" in iss_cols:
            ins_cols.append("period_type")
            ins_params["period_type"] = pt
        if "template_id" in iss_cols:
            ins_cols.append("template_id")
            ins_params["template_id"] = tpl_id or 1
        if "created_by" in iss_cols:
            ins_cols.append("created_by")
            ins_params["created_by"] = actor
        elif "opened_by" in iss_cols:
            ins_cols.append("opened_by")
            ins_params["opened_by"] = actor
        if "created_at" in iss_cols:
            ins_cols.append("created_at")
            ins_params["created_at"] = now_iso
        col_sql = ", ".join(ins_cols)
        val_sql = ", ".join(f":{c}" for c in ins_cols)
        issue_id = int(
            conn.execute(
                text(f"INSERT INTO sup_mreport_issues ({col_sql}) VALUES ({val_sql}) RETURNING id"),
                ins_params,
            ).scalar()
        )
        eff_tpl_id = tpl_id

    tpl_rec = _mr_template_record(conn, eff_tpl_id, period_type=pt)
    cfg = tpl_rec["config"]
    tpl_spec = _extract_issue_template_spec(
        conn,
        dict(existing_issue) if existing_issue else {"template_id": eff_tpl_id},
        pt,
    )
    tpl_sec_bodies = tpl_spec["template_section_bodies"]
    dept_cols = {c["name"] for c in insp.get_columns("departments")}
    order_sql = "ORDER BY sort_no, id" if "sort_no" in dept_cols else "ORDER BY id"
    depts = conn.execute(
        text(f"SELECT id, name FROM departments WHERE enabled = true {order_sql}")
    ).mappings().all()
    if dept_ids is not None:
        allow_dids = {int(x) for x in dept_ids}
        depts = [d for d in depts if int(d["id"]) in allow_dids]

    have_depts = set(
        conn.execute(
            text("SELECT dept_id FROM sup_mreports WHERE issue_id = :i"),
            {"i": issue_id},
        )
        .scalars()
        .all()
    )
    mr_cols = {c["name"] for c in insp.get_columns("sup_mreports")}
    secs_list = tpl_spec["section_order"]

    for d in depts:
        if d["id"] in have_depts:
            continue
        tables = _mr_fill_tables(
            conn,
            cfg,
            d["id"],
            norm_key,
            d["name"],
            period_type=pt,
            stats_from=iss_sf,
            stats_to=iss_st,
        )
        # 完整承接督办专责导入母版的所有章节及模板内容（含第 1 章），绝不代填统计句或历史进展
        sections = {s_name: str(tpl_sec_bodies.get(s_name) or "") for s_name in secs_list}

        m_ins_cols = ["issue_id", "dept_id", "status"]
        m_params: dict = {"issue_id": issue_id, "dept_id": d["id"], "status": "draft"}
        if "month" in mr_cols:
            m_ins_cols.append("month")
            m_params["month"] = norm_key
        if "period_type" in mr_cols:
            m_ins_cols.append("period_type")
            m_params["period_type"] = pt
        if "sections" in mr_cols:
            m_ins_cols.append("sections")
            m_params["sections"] = json.dumps(sections, ensure_ascii=False)
        if "tables" in mr_cols:
            m_ins_cols.append("tables")
            m_params["tables"] = json.dumps(tables, ensure_ascii=False)
        if "created_at" in mr_cols:
            m_ins_cols.append("created_at")
            m_params["created_at"] = now_iso
        c_sql = ", ".join(m_ins_cols)
        v_sql = ", ".join(f":{c}" for c in m_ins_cols)
        conn.execute(
            text(f"INSERT INTO sup_mreports ({c_sql}) VALUES ({v_sql})"),
            m_params,
        )

    return issue_id


def _user_mreport_depts(name: str) -> set[int]:
    """计算单人可见/可编月报的归属部门集合（4 角色无冲突叠加）：
    - 部门负责人/管理员看所辖部门；
    - 执行人（含叠加了领导或平台管理员的显式执行人/在办经办人）看归属部门；
    - 纯公司领导与纯平台管理员无月报归属部门（隐藏月报）。
    """
    from app.auth_org import _has_explicit_executor_role, _has_leader_role, _is_admin

    mgmt_depts = _my_dept_roles(name) | _my_supervisor_depts(name)
    explicit_exec, has_exec_tasks = _has_explicit_executor_role(name)
    if explicit_exec or has_exec_tasks or not (_has_leader_role(name) or _is_admin(name)):
        return mgmt_depts | _user_member_depts(name)
    return mgmt_depts


def _mr_editable(request: Request, mr) -> str | None:
    name, _ = _identify(request)
    if not name:
        return None
    if _is_inspector(name):
        return name
    if mr["dept_id"] in _user_mreport_depts(name):
        return name
    return None


def _strip_data_url_b64(raw_b64: str) -> str:
    txt = str(raw_b64 or "").strip()
    if txt.startswith("data:") and ";base64," in txt:
        txt = txt.split(";base64,", 1)[1].strip()
    return txt


def _decode_docx_b64(raw_b64: str) -> bytes:
    clean_b64 = _strip_data_url_b64(raw_b64)
    if not clean_b64:
        raise ValueError("未提供 Word 文件内容")
    try:
        return base64.b64decode(clean_b64, validate=False)
    except Exception as exc:
        raise ValueError("Word 文件 Base64 编码格式非法") from exc


async def _extract_uploaded_docx(
    request: Request,
) -> tuple[str, bytes, dict, JSONResponse | None]:
    """统一支持 multipart/form-data 上传文件与 JSON {file_name, file_data} Base64 上传。"""
    cl_err = check_content_length_limit(request, label="Word 文件")
    if cl_err is not None:
        return "", b"", {}, cl_err
    ctype = str((getattr(request, "headers", None) or {}).get("content-type") or "").lower()
    if "multipart/form-data" in ctype and hasattr(request, "form"):
        form = await request.form()
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            return "", b"", {}, JSONResponse({"error": "请上传 .docx 文件"}, status_code=400)
        fname = sanitize_filename(
            getattr(upload, "filename", ""), fallback="uploaded.docx"
        )
        data, size_err = await read_upload_bounded(upload, label="Word 文件")
        if size_err is not None:
            return "", b"", {}, size_err
        raw_llm = str(form.get("use_llm") or "").strip().lower()
        return (
            fname,
            data,
            {
                "use_llm": raw_llm in ("1", "true", "yes"),
                "base_version": form.get("base_version"),
            },
            None,
        )

    try:
        body = await request.json()
    except Exception:
        return "", b"", {}, JSONResponse({"error": "请求体须为合法 JSON 或 multipart 表单"}, status_code=400)
    if not isinstance(body, dict):
        return "", b"", {}, JSONResponse({"error": "请求体格式非法"}, status_code=400)

    fname = sanitize_filename(
        body.get("file_name") or body.get("filename"), fallback="uploaded.docx"
    )
    raw_b64 = str(body.get("file_data") or body.get("docx_data") or "").strip()
    b64_err = check_b64_size_limit(raw_b64, label="Word 文件")
    if b64_err is not None:
        return "", b"", {}, b64_err
    try:
        data = _decode_docx_b64(raw_b64)
    except ValueError as exc:
        return "", b"", {}, JSONResponse({"error": str(exc)}, status_code=400)
    bytes_err = check_bytes_limit(data, label="Word 文件")
    if bytes_err is not None:
        return "", b"", {}, bytes_err
    return fname, data, {
        "use_llm": bool(body.get("use_llm", False)),
        "base_version": body.get("base_version"),
    }, None


async def sup_mreport_template_parse_docx(request: Request):
    """解析公文 Word 母版（use_llm=False 走确定性规则嗅探；use_llm=True 走大模型原文逐字防幻觉识别，严守 Fail-Loud）。"""
    _, b_err = _require_browser(request)
    if b_err:
        return b_err
    _, err = _require_inspector_or_admin(request)
    if err:
        return err

    fname, docx_bytes, opts, f_err = await _extract_uploaded_docx(request)
    if f_err is not None:
        return f_err

    use_llm = bool(opts.get("use_llm"))
    try:
        parsed = await asyncio.to_thread(
            parse_docx_template_llm if use_llm else parse_docx_template_rules,
            docx_bytes,
        )
    except LLMServiceError as exc:
        return JSONResponse(
            {"error": exc.message, "code": "llm_error"},
            status_code=exc.status_code,
        )
    except ValueError as exc:
        return JSONResponse(
            {"error": str(exc), "code": "bad_template"},
            status_code=422 if use_llm else 400,
        )

    return {
        "ok": True,
        "file_name": fname,
        **parsed,
    }


def sup_mreport_templates(request: Request):
    _, err = _require_user(request)
    if err:
        return err
    want_pt = (request.query_params.get("period_type") or "").strip().lower()
    with engine.begin() as conn:
        _ensure_default_templates_in_tx(conn)
        tpl_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_mreport_templates")}
        meta_cols = [c for c in (
            "id",
            "name",
            "config",
            "enabled",
            "period_type",
            "docx_filename",
            "markers",
            "created_by",
            "created_at",
        ) if c in tpl_cols]
        has_docx_expr = (
            "(docx_data IS NOT NULL AND TRIM(docx_data) != '') AS has_docx"
            if "docx_data" in tpl_cols
            else "0 AS has_docx"
        )
        select_sql = ", ".join([*meta_cols, has_docx_expr])
        rows = conn.execute(
            text(f"SELECT {select_sql} FROM sup_mreport_templates ORDER BY id")
        ).mappings().all()

    items = []
    for r in rows:
        row_dict = dict(r)
        has_docx = bool(row_dict.pop("has_docx", False))
        raw_docx_fn = str(row_dict.get("docx_filename") or "").strip()
        docx_fn = (
            sanitize_filename(raw_docx_fn, fallback="template.docx")
            if raw_docx_fn
            else ""
        )
        cfg = _jload_dict(row_dict.get("config"))
        raw_markers = row_dict.get("markers")
        markers = (
            decode_markers(raw_markers)
            if raw_markers
            else (decode_markers(cfg.get("markers")) if cfg.get("markers") else normalise_markers(None))
        )
        pt = str(
            row_dict.get("period_type")
            or ("weekly" if "周报" in str(row_dict.get("name") or "") else "monthly")
        )
        if want_pt in ("monthly", "weekly") and pt != want_pt:
            continue
        items.append(
            {
                **row_dict,
                "period_type": pt,
                "config": cfg,
                "has_docx": has_docx,
                "docx_filename": docx_fn if has_docx else "",
                "markers": markers,
            }
        )
    return {"templates": items}


def _mr_cfg_err(cfg) -> str | None:
    if (
        not isinstance(cfg, dict)
        or not isinstance(cfg.get("sections"), list)
        or not isinstance(cfg.get("tables"), list)
    ):
        return "模板配置须包含 sections 与 tables 列表"
    for t in cfg["tables"]:
        if not isinstance(t, dict) or not t.get("name"):
            return "每张附表须配置表名"
        cols = t.get("columns")
        if cols is not None:
            if not isinstance(cols, list) or not cols:
                return "每张附表须配置列名列表"
            if len(cols) > 6:
                return "公文导出每张附表最多支持 6 列"
    return None


def _prepare_template_docx_and_markers(body: dict) -> tuple[str | None, str | None, dict | None, str | None]:
    """校验并归一化模板新建/编辑请求中的 docx_filename, docx_data, markers（含 sample_sections）。"""
    docx_fn: str | None = None
    docx_b64: str | None = None
    markers_obj: dict | None = None

    if "docx_data" in body:
        raw_d = str(body.get("docx_data") or "").strip()
        if raw_d == "":
            docx_b64 = ""
            docx_fn = ""
        else:
            clean_b64 = _strip_data_url_b64(raw_d)
            try:
                docx_bytes = _decode_docx_b64(clean_b64)
                parsed = parse_docx_template_rules(docx_bytes)
            except ValueError as exc:
                return None, None, None, str(exc)
            docx_b64 = clean_b64
            docx_fn = sanitize_filename(
                body.get("docx_filename"), fallback="template.docx"
            )
            if "markers" not in body or not body.get("markers"):
                markers_obj = parsed["markers"]

    if "docx_filename" in body and docx_b64 != "":
        raw_fn_val = str(body.get("docx_filename") or "").strip()
        fn_val = (
            sanitize_filename(raw_fn_val, fallback="template.docx")
            if raw_fn_val
            else ""
        )
        if docx_fn is None:
            docx_fn = fn_val

    if "markers" in body and body.get("markers") is not None:
        raw_m = body.get("markers")
        if isinstance(raw_m, dict):
            markers_obj = normalise_markers(raw_m)
        elif isinstance(raw_m, str):
            markers_obj = decode_markers(raw_m)
        else:
            return None, None, None, "markers 字段须为对象"

    if "sample_sections" in body and body.get("sample_sections") is not None:
        markers_obj = normalise_markers(markers_obj)
        markers_obj["sample_sections"] = body["sample_sections"]

    return docx_fn, docx_b64, markers_obj, None


async def sup_mreport_template_create(request: Request):
    actor, err = _require_inspector_or_admin(request)
    if err:
        return err
    body = await request.json()
    cfg_in = dict(body.get("config") or {}) if isinstance(body.get("config"), dict) else body.get("config")
    bad = _mr_cfg_err(cfg_in)
    if bad:
        return JSONResponse({"error": bad}, status_code=400)
    tname = str(body.get("name") or "").strip()
    if not tname:
        return JSONResponse({"error": "模板名称不能为空"}, status_code=400)
    docx_fn, docx_b64, markers_obj, d_err = _prepare_template_docx_and_markers(body)
    if d_err:
        return JSONResponse({"error": d_err}, status_code=400)

    pt = normalize_period_type(body.get("period_type"))
    if body.get("sample_sections") is not None and "sample_sections" not in cfg_in:
        cfg_in["sample_sections"] = body["sample_sections"]
    with engine.begin() as conn:
        tpl_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_mreport_templates")}
        if markers_obj is not None and "markers" not in tpl_cols:
            cfg_in["markers"] = markers_obj
        cols = ["name", "config", "created_by", "created_at"]
        params: dict = {
            "name": tname,
            "config": json.dumps(cfg_in, ensure_ascii=False),
            "created_by": actor,
            "created_at": _now_iso(),
        }
        if "period_type" in tpl_cols:
            cols.append("period_type")
            params["period_type"] = pt
        if docx_fn is not None and "docx_filename" in tpl_cols:
            cols.append("docx_filename")
            params["docx_filename"] = docx_fn or None
        if docx_b64 is not None and "docx_data" in tpl_cols:
            cols.append("docx_data")
            params["docx_data"] = docx_b64 or None
        if markers_obj is not None and "markers" in tpl_cols:
            cols.append("markers")
            params["markers"] = json.dumps(markers_obj, ensure_ascii=False)
        c_sql = ", ".join(cols)
        v_sql = ", ".join(f":{c}" for c in cols)
        tid = conn.execute(
            text(f"INSERT INTO sup_mreport_templates ({c_sql}) VALUES ({v_sql}) RETURNING id"),
            params,
        ).scalar()
    return {"ok": True, "id": tid, "period_type": pt, "has_docx": bool(docx_b64)}


async def sup_mreport_template_update(template_id: int, request: Request):
    _, err = _require_inspector_or_admin(request)
    if err:
        return err
    body = await request.json()
    docx_fn, docx_b64, markers_obj, d_err = _prepare_template_docx_and_markers(body)
    if d_err:
        return JSONResponse({"error": d_err}, status_code=400)

    sets, params = [], {"i": template_id}
    if "name" in body:
        tname = str(body.get("name") or "").strip()
        if not tname:
            return JSONResponse({"error": "模板名称不能为空"}, status_code=400)
        sets.append("name = :n")
        params["n"] = tname
    cfg_in = None
    if "config" in body:
        cfg_in = dict(body["config"]) if isinstance(body.get("config"), dict) else body.get("config")
        bad = _mr_cfg_err(cfg_in)
        if bad:
            return JSONResponse({"error": bad}, status_code=400)
        if body.get("sample_sections") is not None and "sample_sections" not in cfg_in:
            cfg_in["sample_sections"] = body["sample_sections"]
    if "enabled" in body:
        sets.append("enabled = :e")
        params["e"] = bool(body.get("enabled"))
    with engine.begin() as conn:
        tpl_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_mreport_templates")}
        if cfg_in is not None:
            if markers_obj is not None and "markers" not in tpl_cols:
                cfg_in["markers"] = markers_obj
            sets.append("config = :c")
            params["c"] = json.dumps(cfg_in, ensure_ascii=False)
        if "period_type" in body and "period_type" in tpl_cols:
            sets.append("period_type = :pt")
            params["pt"] = normalize_period_type(body.get("period_type"))
        if docx_fn is not None and "docx_filename" in tpl_cols:
            sets.append("docx_filename = :dfn")
            params["dfn"] = docx_fn or None
        if docx_b64 is not None and "docx_data" in tpl_cols:
            sets.append("docx_data = :dd")
            params["dd"] = docx_b64 or None
        if markers_obj is not None and "markers" in tpl_cols:
            sets.append("markers = :mk")
            params["mk"] = json.dumps(markers_obj, ensure_ascii=False)
        if not sets:
            return JSONResponse({"error": "无可更新字段"}, status_code=400)
        n = conn.execute(
            text(f"UPDATE sup_mreport_templates SET {', '.join(sets)} WHERE id = :i"),
            params,
        ).rowcount
    if not n:
        return JSONResponse({"error": "模板不存在"}, status_code=404)
    return {"ok": True}


async def sup_mreport_template_delete(template_id: int, request: Request):
    _, err = _require_inspector_or_admin(request)
    if err:
        return err
    with engine.begin() as conn:
        used = conn.execute(
            text("SELECT 1 FROM sup_mreport_issues WHERE template_id = :i LIMIT 1"),
            {"i": template_id},
        ).first()
        if used:
            conn.execute(
                text("UPDATE sup_mreport_templates SET enabled = false WHERE id = :i"),
                {"i": template_id},
            )
            return {"ok": True, "disabled": True}
        n = conn.execute(
            text("DELETE FROM sup_mreport_templates WHERE id = :i"),
            {"i": template_id},
        ).rowcount
    if not n:
        return JSONResponse({"error": "模板不存在"}, status_code=404)
    return {"ok": True}


def _mr_visible_scope(name: str) -> tuple[bool, set[int]]:
    """v2.5.3 管运分离：月报全局视野仅限督办专责；各部门全员/管理层（含兼任部门负责人的领导）可见本部门月报，纯公司领导与纯管理员严格隐藏。"""
    see_all = _is_inspector(name)
    if see_all:
        return True, set()
    return False, _user_mreport_depts(name)


def _check_company_readonly_view(conn, username: str) -> bool:
    """统一复用 auth_org._has_company_readonly_view（同源判定 sup_members.dashboard_views / company_readonly_view）。"""
    from app.auth_org import _has_company_readonly_view

    return _has_company_readonly_view(username, conn=conn)


def _get_require_head_signoff(conn) -> bool:
    """读取周月报是否强制启用部门负责人审签关（sup_settings['mreport_require_head_signoff']，默认 false）。"""
    insp = sa.inspect(conn)
    if not insp.has_table("sup_settings"):
        return False
    cols = {c["name"] for c in insp.get_columns("sup_settings")}
    if "key" in cols and "value" in cols:
        raw = conn.execute(
            text("SELECT value FROM sup_settings WHERE key = 'mreport_require_head_signoff' LIMIT 1")
        ).scalar()
    elif "k" in cols and "v" in cols:
        raw = conn.execute(
            text("SELECT v FROM sup_settings WHERE k = 'mreport_require_head_signoff' LIMIT 1")
        ).scalar()
    else:
        return False
    return str(raw or "").strip().lower() in ("1", "true", "yes", "on")


def _get_dept_role_flags(conn, dept_id: int, username: str) -> tuple[bool, bool]:
    """查询用户在指定部门的 (is_head, is_admin) 角色布尔对。"""
    un = str(username or "").strip()
    if not un or not sa.inspect(conn).has_table("dept_roles"):
        return False, False
    roles = {
        str(r)
        for r in conn.execute(
            text("SELECT role FROM dept_roles WHERE dept_id = :d AND username = :u"),
            {"d": int(dept_id), "u": un},
        )
        .scalars()
        .all()
    }
    return ("head" in roles), ("admin" in roles)


def _is_dept_manager_or_inspector(
    conn, dept_id: int, username: str, *, is_insp_or_sup: bool | None = None
) -> bool:
    insp_flag = (
        is_insp_or_sup
        if is_insp_or_sup is not None
        else _is_inspector(username)
    )
    if insp_flag:
        return True
    is_head, is_adm = _get_dept_role_flags(conn, dept_id, username)
    return is_head or is_adm


def _can_edit_mreport_status(
    conn, actor: str, mr, *, is_insp_or_sup: bool | None = None
) -> tuple[bool, str | None]:
    """校验当前报告状态是否允许 actor 编辑正文/附表：
    - merged：一律锁定（409）；
    - pending_head：仅本部门负责人（head）或督办专责/管理员可调整或签发，综合员/普通成员锁定（409）；
    - draft / editing / rejected / submitted（封期前）：可编辑或修订重提。
    """
    st = str(mr.get("status") or "draft")
    if st == "merged":
        return False, "已合并归档的报告不可直接修改（需专责退回后修改）"
    if st == "pending_head":
        insp_flag = (
            is_insp_or_sup
            if is_insp_or_sup is not None
            else _is_inspector(actor)
        )
        is_head, _ = _get_dept_role_flags(conn, int(mr["dept_id"]), actor)
        if not (is_head or insp_flag):
            return False, "当前报告正待部门负责人审签，如需修改请先由部门负责人退回"
    return True, None


def _parse_deadline_dt(raw_deadline: str) -> datetime.datetime | None:
    s = str(raw_deadline or "").strip()
    if not s:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        try:
            d = datetime.date.fromisoformat(s)
            return datetime.datetime(d.year, d.month, d.day, 18, 0, 0, tzinfo=CN_TZ)
        except ValueError:
            return None
    try:
        norm = s[:-1] + "+00:00" if s.endswith("Z") else s
        dt = datetime.datetime.fromisoformat(norm)
        return dt.astimezone(CN_TZ) if dt.tzinfo is not None else dt.replace(tzinfo=CN_TZ)
    except ValueError:
        return None


def _compute_deadline_countdown(
    submit_deadline: str, now_dt: datetime.datetime | None = None
) -> tuple[float | None, bool]:
    dt = _parse_deadline_dt(submit_deadline)
    if dt is None:
        return None, False
    ref = now_dt or datetime.datetime.now(CN_TZ)
    hours = round((dt - ref).total_seconds() / 3600.0, 1)
    return hours, bool(hours < 0)


def _build_unsubmitted_urge_text(
    *,
    period_label: str,
    doc_title: str,
    submit_deadline: str,
    countdown_hours: float | None,
    unsubmitted_names: list[str],
) -> str:
    if not unsubmitted_names:
        return f"【督办通报】{period_label}《{doc_title}》全部应报部门（中心）均已按期提交完毕。"
    dl_clause = ""
    if submit_deadline and countdown_hours is not None:
        if countdown_hours < 0:
            dl_clause = f"（截止时间：{submit_deadline}，已逾时 {abs(countdown_hours):.1f} 小时）"
        else:
            dl_clause = f"（截止时间：{submit_deadline}，剩余 {countdown_hours:.1f} 小时）"
    elif submit_deadline:
        dl_clause = f"（截止时间：{submit_deadline}）"
    return (
        f"【督办通报提醒】截至目前，{period_label}《{doc_title}》尚有 {len(unsubmitted_names)} 个有重点工作任务的部门（中心）未完成报送"
        f"{dl_clause}：{'、'.join(unsubmitted_names)}。请上述部门抓紧核实进展并完成线上审签提交。"
    )


def _mr_version_sets(
    conn,
    new_ver: int,
    actor: str,
    now_iso: str,
    *,
    reject_reason: str | None = None,
    clear_reject: bool = False,
) -> tuple[list[str], dict]:
    """统一生成 sup_mreports 乐观锁与审计列更新片段（兼容轻量测试表）。"""
    mr_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_mreports")}
    sets: list[str] = []
    params: dict = {}
    if reject_reason is not None and "reject_reason" in mr_cols:
        sets.append("reject_reason = :rr")
        params["rr"] = reject_reason
    elif clear_reject and "reject_reason" in mr_cols:
        sets.append("reject_reason = NULL")
    if "version" in mr_cols:
        sets.append("version = :ver")
        params["ver"] = new_ver
    if "updated_by" in mr_cols:
        sets.append("updated_by = :uby")
        params["uby"] = actor
    if "updated_at" in mr_cols:
        sets.append("updated_at = :uat")
        params["uat"] = now_iso
    return sets, params


def sup_mreports_list(request: Request):
    """查询指定月份已发起的各部门月报列表：不静默自动生成草稿；同时向专责返回各部门候选及主办事项计数供发起/调整勾选。"""
    name, err = _require_user(request)
    if err:
        return err
    raw_pt = request.query_params.get("period_type")
    raw_period = request.query_params.get("period") or request.query_params.get("month")
    pt = normalize_period_type(raw_pt, raw_period)
    period_key = str(raw_period or "").strip() or default_period_key(pt)
    norm_key, v_err = validate_period_key(pt, period_key)
    if v_err or not norm_key:
        return JSONResponse({"error": v_err or "期次格式非法"}, status_code=400)

    q_sf = str(request.query_params.get("stats_from") or "").strip()
    q_st = str(request.query_params.get("stats_to") or "").strip()
    if q_sf and _safe_date(q_sf) is None:
        return JSONResponse({"error": "stats_from 日期格式须为 YYYY-MM-DD"}, status_code=400)
    if q_st and _safe_date(q_st) is None:
        return JSONResponse({"error": "stats_to 日期格式须为 YYYY-MM-DD"}, status_code=400)
    if q_sf and q_st and q_sf[:10] > q_st[:10]:
        return JSONResponse({"error": "实绩统计起日不能晚于统计止日"}, status_code=400)

    scope_q = str(request.query_params.get("scope") or "").strip().lower()
    meta = format_period_meta(pt, norm_key)
    see_all, my_depts = _mr_visible_scope(name)
    edit_scope_depts = (
        _my_dept_roles(name)
        | _user_member_depts(name)
        | _my_supervisor_depts(name)
    )
    is_insp_or_sup = _is_inspector(name)

    with engine.begin() as conn:
        from app.ledger_sync import ensure_v25_schema

        ensure_v25_schema(conn)
        has_ro_company = _check_company_readonly_view(conn, name)
        readonly_supervision = bool(has_ro_company and scope_q == "company" and not see_all)
        eff_see_all = see_all or (has_ro_company and scope_q == "company")
        req_signoff = _get_require_head_signoff(conn)

        insp = sa.inspect(conn)
        iss_cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
        dept_cols = {c["name"] for c in insp.get_columns("departments")}
        sort_expr = "d.sort_no" if "sort_no" in dept_cols else "m.dept_id"
        dept_order = "sort_no, id" if "sort_no" in dept_cols else "id"

        if "period_type" in iss_cols:
            issue_row = conn.execute(
                text("SELECT * FROM sup_mreport_issues WHERE period_type = :pt AND month = :m LIMIT 1"),
                {"pt": pt, "m": norm_key},
            ).mappings().first()
        else:
            issue_row = conn.execute(
                text("SELECT * FROM sup_mreport_issues WHERE month = :m LIMIT 1"),
                {"m": norm_key},
            ).mappings().first()
        issue_meta = extract_issue_merge_meta(issue_row)
        eff_sf = q_sf[:10] if q_sf else issue_meta["stats_from"]
        eff_st = q_st[:10] if q_st else issue_meta["stats_to"]
        issue_meta_out = {
            **issue_meta,
            "stats_from": eff_sf,
            "stats_to": eff_st,
            "closed": bool(issue_row.get("closed")) if issue_row else False,
            "closed_at": str(issue_row.get("closed_at") or "") if issue_row else "",
            "closed_by": str(issue_row.get("closed_by") or "") if issue_row else "",
            "template_filename": str(issue_row.get("template_filename") or "") if issue_row else "",
            "initiated_by": str(issue_row.get("initiated_by") or "") if issue_row else "",
            "initiated_at": str(issue_row.get("initiated_at") or "") if issue_row else "",
        }
        countdown_hours, is_past_deadline = _compute_deadline_countdown(
            issue_meta_out["submit_deadline"]
        )

        tpl_cfg = _mr_template_cfg(
            conn, issue_row.get("template_id") if issue_row else None, period_type=pt
        )
        tpl_spec = _extract_issue_template_spec(
            conn, dict(issue_row) if issue_row else None, pt
        )
        secs_order = tpl_spec["section_order"]
        tpl_sec_bodies = tpl_spec["template_section_bodies"]

        rows = []
        if issue_row:
            pt_col = ", i.period_type" if "period_type" in iss_cols else ""
            sql = (
                f"SELECT m.*, i.month, i.template_id{pt_col}, d.name AS dept_name, {sort_expr} AS _dept_sort_no"
                " FROM sup_mreports m"
                " JOIN sup_mreport_issues i ON i.id = m.issue_id"
                " JOIN departments d ON d.id = m.dept_id"
            )
            where = ["d.enabled = true", "i.id = :iid"]
            params: dict = {"iid": int(issue_row["id"])}
            sql += " WHERE " + " AND ".join(where)
            sql += f" ORDER BY {sort_expr}, m.dept_id"
            rows = conn.execute(text(sql), params).mappings().all()

        initiated = bool(issue_row and (issue_row.get("initiated_at") or len(rows) > 0))
        existing_by_dept = {int(r["dept_id"]): r for r in rows}

        dept_candidates: list[dict] = []
        if is_insp_or_sup:
            all_enabled_depts = conn.execute(
                text(f"SELECT id, name FROM departments WHERE enabled = true ORDER BY {dept_order}")
            ).mappings().all()
            for d in all_enabled_depts:
                did = int(d["id"])
                brs = get_dept_mreport_branches(
                    conn,
                    did,
                    norm_key,
                    period_type=pt,
                    stats_from=eff_sf,
                    stats_to=eff_st,
                )
                mr_ex = existing_by_dept.get(did)
                has_edits = bool(
                    mr_ex
                    and (
                        str(mr_ex.get("status") or "draft") != "draft"
                        or mr_ex.get("updated_at")
                        or mr_ex.get("last_synced_at")
                        or int(mr_ex.get("collab_rev") or 0) > 1
                    )
                )
                dept_candidates.append(
                    {
                        "id": did,
                        "name": str(d["name"]),
                        "resp_count": sum(1 for b in brs if b["line_kind"] == "resp"),
                        "participating": did in existing_by_dept,
                        "has_edits": has_edits,
                    }
                )

        items = []
        for r in rows:
            if not (eff_see_all or r["dept_id"] in my_depts):
                continue
            is_mine = bool(r["dept_id"] in my_depts)
            can_edit_item = bool(
                not issue_meta_out["closed"]
                and (is_insp_or_sup or (r["dept_id"] in edit_scope_depts))
                and _can_edit_mreport_status(
                    conn, name, r, is_insp_or_sup=is_insp_or_sup
                )[0]
            )

            is_untouched_draft = (
                str(r.get("status") or "draft") == "draft"
                and not r.get("updated_at")
                and not r.get("last_synced_at")
            )
            eff_tables = [] if is_untouched_draft else _jload_list(r.get("tables"))
            eff_secs = (
                {s: str(tpl_sec_bodies.get(s) or "") for s in secs_order}
                if is_untouched_draft
                else _jload_dict(r.get("sections"))
            )
            if r["status"] != "merged":
                eff_tables = _mr_fill_tables(
                    conn,
                    tpl_cfg,
                    r["dept_id"],
                    norm_key,
                    r["dept_name"],
                    prev_tables=eff_tables,
                    period_type=pt,
                    preserve_empty_saved=True,
                    stats_from=eff_sf,
                    stats_to=eff_st,
                )
            fill_counts = compute_mreport_fill_counts(
                eff_secs,
                eff_tables,
                secs_order,
                template_section_bodies=(
                    None if r["status"] in ("submitted", "merged") else tpl_sec_bodies
                ),
            )
            eff_resp_cnt = fill_counts["total_resp_count"]

            items.append(
                {
                    **dict(r),
                    "period_type": pt,
                    "period": norm_key,
                    "month": norm_key,
                    "period_label": meta["period_label"],
                    "doc_title": meta["doc_title"],
                    "doc_subtitle": meta["doc_subtitle"],
                    "is_my_dept": is_mine,
                    "can_edit": can_edit_item,
                    "version": int(r.get("version") or 1),
                    "updated_by": r.get("updated_by") or "",
                    "updated_at": str(r.get("updated_at") or ""),
                    "reject_reason": r.get("reject_reason") or "",
                    "resp_count": eff_resp_cnt,
                    "coop_count": 0,
                    "task_count": eff_resp_cnt,
                    **issue_meta_out,
                    **fill_counts,
                }
            )

    unsubmitted_names = [
        str(x["dept_name"])
        for x in items
        if x["task_count"] > 0 and x.get("status") not in ("submitted", "merged")
    ]
    pending_head_cnt = sum(1 for x in items if x.get("status") == "pending_head")
    urge_text = _build_unsubmitted_urge_text(
        period_label=meta["period_label"],
        doc_title=meta["doc_title"],
        submit_deadline=issue_meta_out["submit_deadline"],
        countdown_hours=countdown_hours,
        unsubmitted_names=unsubmitted_names,
    )

    items.sort(
        key=lambda x: (
            0 if x["is_my_dept"] else 1,
            0 if x["task_count"] > 0 else 1,
            int(x.pop("_dept_sort_no", 0) or 0),
            x["dept_id"],
        )
    )
    return {
        "period_type": pt,
        "period": norm_key,
        "month": norm_key,
        "period_label": meta["period_label"],
        "doc_title": meta["doc_title"],
        "doc_subtitle": meta["doc_subtitle"],
        "initiated": initiated,
        "dept_candidates": dept_candidates,
        **issue_meta_out,
        "countdown_hours": countdown_hours,
        "is_past_deadline": is_past_deadline,
        "require_head_signoff": req_signoff,
        "readonly_supervision": readonly_supervision,
        "pending_head_count": pending_head_cnt,
        "unsubmitted_count": len(unsubmitted_names),
        "unsubmitted_depts": unsubmitted_names,
        "unsubmitted_urge_text": urge_text,
        "items": items,
    }


def sup_mreport_detail(report_id: int, request: Request):
    """查询单部门周月报详情（纯只读：绝不在 GET 中覆盖已存 tables，同时动态合并新增任务为五列公文附表）。"""
    name, err = _require_user(request)
    if err:
        return err
    with engine.connect() as conn:
        iss_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_mreport_issues")}
        extra_iss_sel = "".join(
            f" i.{col},"
            for col in (
                "period_type",
                "merged_at",
                "merged_by",
                "merged_stale",
                "merged_stale_reason",
                "submit_deadline",
                "stats_from",
                "stats_to",
                "closed",
                "closed_at",
                "closed_by",
                "template_filename",
                "template_docx_b64",
                "initiated_by",
                "initiated_at",
            )
            if col in iss_cols
        )
        mr = conn.execute(
            text(
                "SELECT m.*, i.month, i.template_id,"
                + extra_iss_sel
                + " d.name AS dept_name"
                " FROM sup_mreports m"
                " JOIN sup_mreport_issues i ON i.id = m.issue_id"
                " JOIN departments d ON d.id = m.dept_id"
                " WHERE m.id = :i"
            ),
            {"i": report_id},
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "报告不存在"}, status_code=404)
        see_all, my_depts = _mr_visible_scope(name)
        has_ro_company = _check_company_readonly_view(conn, name)
        if not (see_all or has_ro_company or mr["dept_id"] in my_depts):
            return JSONResponse({"error": "无权查看该部门报告"}, status_code=404)

        iss_sf = str(mr.get("stats_from") or "")
        iss_st = str(mr.get("stats_to") or "")
        req_signoff = _get_require_head_signoff(conn)
        is_head, is_dept_adm = _get_dept_role_flags(conn, int(mr["dept_id"]), name)
        is_insp_or_sup = _is_inspector(name)
        is_period_closed = bool(mr.get("closed") or False)
        can_edit_detail = bool(
            not is_period_closed
            and _mr_editable(request, mr)
            and _can_edit_mreport_status(conn, name, mr)[0]
        )
        can_signoff = bool(is_head or is_insp_or_sup)
        readonly_sup = bool(has_ro_company and not see_all and mr["dept_id"] not in my_depts)

        pt = normalize_period_type(mr.get("period_type"), mr["month"])
        meta = format_period_meta(pt, mr["month"])
        cfg = _mr_template_cfg(conn, mr.get("template_id"), period_type=pt)
        tpl_spec = _extract_issue_template_spec(conn, dict(mr), pt)
        secs_order = tpl_spec["section_order"]
        tpl_sec_bodies = tpl_spec["template_section_bodies"]
        is_untouched_draft = (
            str(mr.get("status") or "draft") == "draft"
            and not mr.get("updated_at")
            and not mr.get("last_synced_at")
        )
        stored_tables = [] if is_untouched_draft else _jload_list(mr["tables"])
        stored_tables = _mr_fill_tables(
            conn,
            cfg,
            mr["dept_id"],
            mr["month"],
            mr["dept_name"],
            prev_tables=stored_tables,
            period_type=pt,
            preserve_empty_saved=True,
            stats_from=iss_sf,
            stats_to=iss_st,
        )
        stats = _mr_stats_sentence(
            conn,
            mr["dept_id"],
            mr["month"],
            period_type=pt,
            stats_from=iss_sf,
            stats_to=iss_st,
        )
        raw_saved_secs = {} if is_untouched_draft else _jload_dict(mr["sections"])
        sections: dict[str, str] = {}
        for s_name in secs_order:
            found_s, val_s = _lookup_section_val(raw_saved_secs, s_name)
            if found_s:
                sections[s_name] = _strip_plain_text(val_s)
            else:
                sections[s_name] = str(tpl_sec_bodies.get(s_name) or "")
        fill_counts = compute_mreport_fill_counts(
            sections,
            stored_tables,
            secs_order,
            template_section_bodies=(
                None if str(mr.get("status") or "") in ("submitted", "merged") else tpl_sec_bodies
            ),
        )
        branches_cnt = fill_counts["total_resp_count"]
        issue_meta = {
            "issue_id": int(mr["issue_id"]),
            "merged_at": str(mr.get("merged_at") or ""),
            "merged_by": str(mr.get("merged_by") or ""),
            "merged_stale": bool(mr.get("merged_stale") or False),
            "merged_stale_reason": str(mr.get("merged_stale_reason") or ""),
            "submit_deadline": str(mr.get("submit_deadline") or ""),
            "stats_from": iss_sf,
            "stats_to": iss_st,
            "closed": is_period_closed,
            "closed_at": str(mr.get("closed_at") or ""),
            "closed_by": str(mr.get("closed_by") or ""),
            "template_filename": str(mr.get("template_filename") or ""),
            "initiated_by": str(mr.get("initiated_by") or ""),
            "initiated_at": str(mr.get("initiated_at") or ""),
            "collab_id": str(mr.get("collab_id") or ""),
            "collab_rev": int(mr.get("collab_rev") or 0),
            "last_synced_at": str(mr.get("last_synced_at") or ""),
        }
    mr_out = {k: v for k, v in dict(mr).items() if k != "template_docx_b64"}
    return {
        **mr_out,
        "period_type": pt,
        "period": mr["month"],
        "period_label": meta["period_label"],
        "period_subtitle": meta["doc_subtitle"],
        "doc_title": meta["doc_title"],
        "doc_subtitle": meta["doc_subtitle"],
        "task_count": branches_cnt,
        "can_edit": can_edit_detail,
        "can_signoff": can_signoff,
        "can_request_inputs": bool(is_head or is_dept_adm or is_insp_or_sup),
        "require_head_signoff": req_signoff,
        "readonly_supervision": readonly_sup,
        "version": int(mr.get("version") or 1),
        "updated_by": mr.get("updated_by") or "",
        "updated_at": str(mr.get("updated_at") or ""),
        "reject_reason": mr.get("reject_reason") or "",
        "sections": sections,
        "tables": stored_tables,
        "section_order": secs_order,
        "template_section_bodies": tpl_sec_bodies,
        "stats": stats,
        **issue_meta,
        **fill_counts,
    }


def _mr_user_display(username: str) -> str:
    if not username:
        return "其他协作者"
    return _real_names_map().get(username, username)


def _check_mr_base_version(mr, raw_base_version) -> JSONResponse | None:
    if raw_base_version is None or raw_base_version == "":
        return None
    try:
        req_ver = int(raw_base_version)
    except (TypeError, ValueError):
        return JSONResponse({"error": "base_version 参数格式非法", "code": "bad_request"}, status_code=400)
    cur_ver = int(mr.get("version") or 1)
    if req_ver != cur_ver:
        upd_by = str(mr.get("updated_by") or "")
        upd_at = str(mr.get("updated_at") or "")
        who = _mr_user_display(upd_by)
        return JSONResponse(
            {
                "error": f"当前报告已由 {who} 保存了新版本（v{cur_ver}），请先加载最新内容后再继续提交修改",
                "code": "conflict",
                "current_version": cur_ver,
                "updated_by": upd_by,
                "updated_by_name": who,
                "updated_at": upd_at,
            },
            status_code=409,
        )
    return None


def _load_mreport_with_issue(conn, report_id: int):
    iss_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_mreport_issues")}
    extra_cols = "".join(
        f", i.{c}"
        for c in ("period_type", "stats_from", "stats_to", "submit_deadline", "closed", "template_docx_b64")
        if c in iss_cols
    )
    return conn.execute(
        text(
            f"SELECT m.*, i.month, i.template_id{extra_cols} FROM sup_mreports m"
            " JOIN sup_mreport_issues i ON i.id = m.issue_id WHERE m.id = :i"
        ),
        {"i": report_id},
    ).mappings().first()


async def sup_mreport_save(report_id: int, request: Request):
    """乐观并发保护无格式纯文本直编保存与禁空正式提交（mode=draft 暂存草稿更新完成度 / mode=submit 校验非空并同步台账）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    sections = body.get("sections")
    tables = body.get("tables")
    if not isinstance(sections, dict) or not isinstance(tables, list):
        return JSONResponse({"error": "sections 与 tables 格式非法"}, status_code=400)
    save_mode = str(body.get("mode") or "draft").strip().lower()
    if save_mode not in ("draft", "submit"):
        save_mode = "draft"
    now_iso = _now_iso()
    with engine.begin() as conn:
        mr = _load_mreport_with_issue(conn, report_id)
        if not mr:
            return JSONResponse({"error": "报告不存在"}, status_code=404)
        if not _mr_editable(request, mr):
            return JSONResponse({"error": "无权编辑该部门报告"}, status_code=403)
        if bool(mr.get("closed")):
            return JSONResponse({"error": "本期月报收集已关闭并锁定为只读，如需修改请联系督办专责重新开启"}, status_code=409)
        st_ok, st_err = _can_edit_mreport_status(conn, actor, mr)
        if not st_ok:
            return JSONResponse({"error": st_err}, status_code=409)
        conflict_resp = _check_mr_base_version(mr, body.get("base_version"))
        if conflict_resp is not None:
            return conflict_resp

        pt = normalize_period_type(mr.get("period_type"), mr["month"])
        tpl_spec = _extract_issue_template_spec(conn, dict(mr), pt)
        secs_order = tpl_spec["section_order"]
        tpl_sec_bodies = tpl_spec["template_section_bodies"]
        stats = _mr_stats_sentence(
            conn,
            mr["dept_id"],
            mr["month"],
            period_type=pt,
            stats_from=str(mr.get("stats_from") or ""),
            stats_to=str(mr.get("stats_to") or ""),
        )
        # 严格纯文本清洗：不向正文第 1 章强塞自动统计句，完整尊重用户输入与模板结构
        cleaned_secs: dict[str, str] = {}
        for k, v in sections.items():
            cleaned_secs[str(k)] = _strip_plain_text(v)
        for s_name in secs_order:
            cleaned_secs.setdefault(s_name, "")

        # 清洗并同步附表纯文本工作进展
        for tb in tables:
            if isinstance(tb, dict):
                for row in tb.get("rows") or []:
                    if isinstance(row, dict):
                        c5 = _strip_plain_text(row.get("col5") if "col5" in row else row.get("工作进展") or "")
                        if "col5" in row or "工作进展" in row:
                            row["col5"] = c5
                            row["工作进展"] = c5
                        if "col3" in row or "任务内容" in row:
                            c3 = _strip_plain_text(row.get("col3") if "col3" in row else row.get("任务内容") or "")
                            row["col3"] = c3
                            row["任务内容"] = c3

        if save_mode == "submit":
            missing_sections: list[str] = []
            for s_name in secs_order:
                val = str(cleaned_secs.get(s_name) or "").strip()
                if not val or "？？" in val or "XXX" in val:
                    missing_sections.append(s_name)
            missing_rows: list[dict] = []
            for tb_idx, tb in enumerate(tables):
                if not isinstance(tb, dict):
                    continue
                rk = tb.get("role_kind") or tb.get("kind")
                if rk == "coop":
                    continue
                for r_idx, row in enumerate(tb.get("rows") or []):
                    if not isinstance(row, dict):
                        continue
                    c5 = str(row.get("col5") if "col5" in row else row.get("工作进展") or "").strip()
                    if not c5:
                        missing_rows.append(
                            {
                                "table_idx": tb_idx,
                                "row_idx": r_idx,
                                "seq": row.get("seq") or (r_idx + 1),
                                "title": str(row.get("col3") or row.get("任务内容") or "")[:36],
                            }
                        )
            if missing_sections or missing_rows:
                parts: list[str] = []
                if missing_sections:
                    parts.append(f"正文空白章节 {len(missing_sections)} 处（{'、'.join(missing_sections[:3])}）")
                if missing_rows:
                    parts.append(f"附表未填工作进展 {len(missing_rows)} 项")
                return JSONResponse(
                    {
                        "error": f"提交月报前不能留空：{'；'.join(parts)}。如暂未写完请先点「暂存草稿」。",
                        "code": "MREPORT_INCOMPLETE",
                        "missing_sections": missing_sections,
                        "missing_rows": missing_rows,
                    },
                    status_code=400,
                )

        old_ver = int(mr.get("version") or 1)
        new_ver = old_ver + 1
        ver_sets, ver_params = _mr_version_sets(conn, new_ver, actor, now_iso)
        has_ver_col = "ver" in ver_params
        old_status = str(mr.get("status") or "draft")
        if save_mode == "submit":
            next_status = "submitted"
            next_status_sql = "'submitted'"
        elif old_status in ("draft", "submitted", "rejected"):
            next_status = "editing"
            next_status_sql = "'editing'"
        else:
            next_status = old_status
            next_status_sql = "status"
        sets = [
            "sections = :s",
            "tables = :t",
            "urged_at = NULL",
            f"status = {next_status_sql}",
            *ver_sets,
        ]
        params: dict = {
            "s": json.dumps(cleaned_secs, ensure_ascii=False),
            "t": json.dumps(tables, ensure_ascii=False),
            "i": report_id,
            **ver_params,
        }
        if save_mode == "submit":
            sets.extend(["submitted_by = :sub_by", "submitted_at = :sub_at"])
            params["sub_by"] = actor
            params["sub_at"] = now_iso
        where_sql = "WHERE id = :i AND COALESCE(version, 1) = :old_ver" if has_ver_col else "WHERE id = :i"
        if has_ver_col:
            params["old_ver"] = old_ver
        res = conn.execute(text(f"UPDATE sup_mreports SET {', '.join(sets)} {where_sql}"), params)
        if res.rowcount != 1:
            latest = _load_mreport_with_issue(conn, report_id)
            if latest:
                conflict = _check_mr_base_version(latest, old_ver)
                if conflict is not None:
                    return conflict
            return JSONResponse(
                {"error": "报告已被他人更新，请刷新最新内容后重试", "code": "conflict"},
                status_code=409,
            )
        sync_summary = None
        should_sync = bool(body.get("sync_tasks", save_mode == "submit"))
        if should_sync:
            from app.mreport_collab import sync_mreport_tables_to_tasks_in_tx

            sync_summary = sync_mreport_tables_to_tasks_in_tx(
                conn,
                report_id=report_id,
                dept_id=int(mr["dept_id"]),
                tables=tables,
                actor=actor,
            )
        fill_counts = compute_mreport_fill_counts(
            cleaned_secs,
            tables,
            secs_order,
            template_section_bodies=(None if save_mode == "submit" else tpl_sec_bodies),
        )
    return {
        "ok": True,
        "status": next_status,
        "version": new_ver,
        "updated_by": actor,
        "updated_at": now_iso,
        "sections": cleaned_secs,
        "stats": stats,
        **fill_counts,
        **({"sync_summary": sync_summary} if sync_summary is not None else {}),
    }


def _build_task_import_alt_keys(conn, tables: list) -> dict[int, list[str]]:
    """为导入源分解表拆单任务收集候选同源文本键（如 0320 分解表中同行的『工作要求』与『重点工作任务分解』），
    使历史线下导出的 Word 附表（以『工作要求』为第 3 列）在 import-docx 时也能精确匹配回填。"""
    tids: set[int] = set()
    for tb in tables or []:
        if not isinstance(tb, dict):
            continue
        for row in tb.get("rows") or []:
            if isinstance(row, dict) and row.get("task_id"):
                try:
                    tids.add(int(row["task_id"]))
                except (TypeError, ValueError):
                    pass
    if not tids:
        return {}

    insp = sa.inspect(conn)
    if not insp.has_table("sup_tasks"):
        return {}
    t_cols = {c["name"] for c in insp.get_columns("sup_tasks")}
    if "extra" not in t_cols:
        return {}

    ph = ", ".join(f":t{i}" for i in range(len(tids)))
    t_params = {f"t{i}": tid for i, tid in enumerate(sorted(tids))}
    task_rows = conn.execute(
        text(f"SELECT id, extra FROM sup_tasks WHERE id IN ({ph})"),
        t_params,
    ).mappings().all()

    has_imports = insp.has_table("sup_imports") and "normalized" in {
        c["name"] for c in insp.get_columns("sup_imports")
    }
    imp_sheets_cache: dict[int, list] = {}
    alt_keys: dict[int, list[str]] = {}

    for tr in task_rows:
        tid = int(tr["id"])
        ext = _jload_dict(tr.get("extra"))
        if not ext:
            continue
        cands: list[str] = []
        for k, v in ext.items():
            if not str(k).startswith("_") and isinstance(v, str) and len(v.strip()) >= 4:
                nk = normalize_task_match_key(v)
                if nk and nk not in cands:
                    cands.append(nk)

        s_row = ext.get("_source_row")
        imp_id = ext.get("_import_id") or ext.get("import_id")
        if has_imports and s_row and imp_id:
            try:
                s_row_int = int(s_row)
                imp_id_int = int(imp_id)
            except (TypeError, ValueError):
                s_row_int = 0
                imp_id_int = 0
            if s_row_int > 0 and imp_id_int > 0:
                if imp_id_int not in imp_sheets_cache:
                    raw_norm = conn.execute(
                        text("SELECT normalized FROM sup_imports WHERE id = :i"),
                        {"i": imp_id_int},
                    ).scalar()
                    imp_sheets_cache[imp_id_int] = _jload_list(raw_norm)
                for sh in imp_sheets_cache[imp_id_int]:
                    if not isinstance(sh, dict):
                        continue
                    rnums = sh.get("row_numbers") or []
                    hdrs = [str(h or "").strip() for h in (sh.get("headers") or [])]
                    rows_arr = sh.get("rows") or []
                    title_col_indices = [
                        ci
                        for ci, h in enumerate(hdrs)
                        if any(
                            kw in h
                            for kw in ("工作要求", "重点工作任务分解", "任务内容", "具体事项", "工作任务")
                        )
                    ]
                    for r_pos, rn in enumerate(rnums):
                        if rn == s_row_int and r_pos < len(rows_arr):
                            r_cells = rows_arr[r_pos] or []
                            cols_to_check = title_col_indices or list(range(len(r_cells)))
                            for ci in cols_to_check:
                                if 0 <= ci < len(r_cells) and r_cells[ci]:
                                    nk = normalize_task_match_key(str(r_cells[ci]))
                                    if nk and len(nk) >= 4 and nk not in cands:
                                        cands.append(nk)
        if cands:
            alt_keys[tid] = cands

    return alt_keys


async def sup_mreport_import_docx(report_id: int, request: Request):
    """从线下填报的部门公文 .docx 导入四章正文与五列附表工作进展（col5），递增乐观锁版本。"""
    actor, err = _require_browser(request)
    if err:
        return err

    fname, docx_bytes, opts, f_err = await _extract_uploaded_docx(request)
    if f_err is not None:
        return f_err

    # 1) 短连接校验权限、状态并读取章节顺序与初始版本号（避免在数据库事务内解析 Word）
    with engine.connect() as conn:
        mr = _load_mreport_with_issue(conn, report_id)
        if not mr:
            return JSONResponse({"error": "报告不存在"}, status_code=404)
        if not _mr_editable(request, mr):
            return JSONResponse({"error": "无权编辑该部门报告"}, status_code=403)
        if bool(mr.get("closed")):
            return JSONResponse({"error": "本期月报收集已关闭并锁定为只读，如需修改请联系督办专责重新开启"}, status_code=409)
        st_ok, st_err = _can_edit_mreport_status(conn, actor, mr)
        if not st_ok:
            return JSONResponse({"error": st_err}, status_code=409)
        conflict_resp = _check_mr_base_version(mr, opts.get("base_version"))
        if conflict_resp is not None:
            return conflict_resp

        pt = normalize_period_type(mr.get("period_type"), mr["month"])
        cfg = _mr_template_cfg(conn, mr.get("template_id"), period_type=pt)
        secs_order = cfg.get("sections") or _default_tpl_for_period_type(pt)["sections"]
        old_ver = int(mr.get("version") or 1)

    # 2) 在工作线程离线解析上传的 .docx（不阻塞事件循环、不持有数据库事务）
    try:
        parsed = await asyncio.to_thread(parse_filled_department_docx, docx_bytes, secs_order)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    # 3) 短事务回写并严格校验乐观锁 version = old_ver（防并发编辑覆盖）
    now_iso = _now_iso()
    with engine.begin() as conn:
        mr = _load_mreport_with_issue(conn, report_id)
        if not mr:
            return JSONResponse({"error": "报告不存在"}, status_code=404)
        if not _mr_editable(request, mr):
            return JSONResponse({"error": "无权编辑该部门报告"}, status_code=403)
        if bool(mr.get("closed")):
            return JSONResponse({"error": "本期月报收集已关闭并锁定为只读，如需修改请联系督办专责重新开启"}, status_code=409)
        st_ok, st_err = _can_edit_mreport_status(conn, actor, mr)
        if not st_ok:
            return JSONResponse({"error": st_err}, status_code=409)

        dept_name = ""
        if sa.inspect(conn).has_table("departments"):
            dept_name = str(
                conn.execute(
                    text("SELECT name FROM departments WHERE id = :d"),
                    {"d": mr["dept_id"]},
                ).scalar()
                or ""
            )

        pt = normalize_period_type(mr.get("period_type"), mr["month"])
        cfg = _mr_template_cfg(conn, mr.get("template_id"), period_type=pt)
        secs_order = cfg.get("sections") or _default_tpl_for_period_type(pt)["sections"]
        iss_sf = str(mr.get("stats_from") or "")
        iss_st = str(mr.get("stats_to") or "")

        cur_secs = _jload_dict(mr["sections"])
        matched_sec_cnt = 0
        for sec_name, body_txt in (parsed.get("sections") or {}).items():
            if str(body_txt or "").strip():
                cur_secs[sec_name] = str(body_txt).strip()
                matched_sec_cnt += 1

        stats = _mr_stats_sentence(
            conn, mr["dept_id"], mr["month"], period_type=pt, stats_from=iss_sf, stats_to=iss_st
        )
        guarded = _mr_guard_stats(
            cur_secs, stats, secs_order[0] if secs_order else None
        )

        tables = _mr_fill_tables(
            conn,
            cfg,
            mr["dept_id"],
            mr["month"],
            dept_name,
            prev_tables=_jload_list(mr["tables"]),
            period_type=pt,
            preserve_empty_saved=(mr["status"] != "draft"),
            stats_from=iss_sf,
            stats_to=iss_st,
        )
        prog_map = parsed.get("progress_by_col3") or {}
        alt_keys_by_tid = _build_task_import_alt_keys(conn, tables) if prog_map else {}
        matched_prog_cnt = 0
        for tb in tables:
            if not isinstance(tb, dict):
                continue
            for row in tb.get("rows") or []:
                if not isinstance(row, dict):
                    continue
                c3 = str(row.get("col3") if "col3" in row else (row.get("任务内容") or ""))
                nk = normalize_task_match_key(c3)
                matched_val = prog_map.get(nk) if nk else None
                if matched_val is None and row.get("task_id"):
                    try:
                        r_tid = int(row["task_id"])
                    except (TypeError, ValueError):
                        r_tid = 0
                    for alt_nk in alt_keys_by_tid.get(r_tid, ()):
                        if alt_nk in prog_map:
                            matched_val = prog_map[alt_nk]
                            break
                if matched_val is not None:
                    row["col5"] = matched_val
                    row["工作进展"] = matched_val
                    matched_prog_cnt += 1

        new_ver = old_ver + 1
        ver_sets, ver_params = _mr_version_sets(conn, new_ver, actor, now_iso)
        has_ver_col = "ver" in ver_params
        sets = [
            "sections = :s",
            "tables = :t",
            "urged_at = NULL",
            "status = CASE WHEN status = 'draft' THEN 'editing' ELSE status END",
            *ver_sets,
        ]
        params: dict = {
            "s": json.dumps(guarded, ensure_ascii=False),
            "t": json.dumps(tables, ensure_ascii=False),
            "i": report_id,
            **ver_params,
        }
        where_sql = "WHERE id = :i AND COALESCE(version, 1) = :old_ver" if has_ver_col else "WHERE id = :i"
        if has_ver_col:
            params["old_ver"] = old_ver
        res = conn.execute(text(f"UPDATE sup_mreports SET {', '.join(sets)} {where_sql}"), params)
        if res.rowcount != 1:
            latest = _load_mreport_with_issue(conn, report_id)
            if latest:
                conflict = _check_mr_base_version(latest, old_ver)
                if conflict is not None:
                    return conflict
            return JSONResponse(
                {"error": "报告已被他人更新，请刷新最新内容后重试", "code": "conflict"},
                status_code=409,
            )
        fill_counts = compute_mreport_fill_counts(guarded, tables, secs_order)

    return {
        "ok": True,
        "file_name": fname,
        "version": new_ver,
        "updated_by": actor,
        "updated_at": now_iso,
        "sections": guarded,
        "tables": tables,
        "stats": stats,
        "matched_sections_count": matched_sec_cnt,
        "updated_sections_count": matched_sec_cnt,
        "matched_progress_count": matched_prog_cnt,
        "updated_progress_count": matched_prog_cnt,
        "matched_rows_count": matched_prog_cnt,
        "updated_rows_count": matched_prog_cnt,
        **fill_counts,
    }


def _count_period_branches(conn, dept_id: int, period_key: str, period_type: str) -> int | None:
    """本期承办事项数（主办 + 配合）。相关表不齐时返回 None，催办保持原行为。"""
    insp = sa.inspect(conn)
    if not all(insp.has_table(name) for name in ("sup_tasks", "sup_task_depts", "sup_categories")):
        return None
    return len(
        get_dept_mreport_branches(
            conn, int(dept_id), str(period_key or ""), period_type=period_type
        )
    )


def _load_report_for_urge(conn, report_id: int):
    iss_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_mreport_issues")}
    pt_col = ", i.period_type" if "period_type" in iss_cols else ""
    return conn.execute(
        text(
            f"SELECT m.*, i.month AS issue_month{pt_col} FROM sup_mreports m"
            " JOIN sup_mreport_issues i ON i.id = m.issue_id WHERE m.id = :i"
        ),
        {"i": report_id},
    ).mappings().first()


async def sup_mreport_urge(report_id: int, request: Request):
    """督办专责催办单份未提交周月报。本期没有承办事项时拒绝。"""
    _, err = _require_inspector(request)
    if err:
        return err
    with engine.begin() as conn:
        mr = _load_report_for_urge(conn, report_id)
        if not mr:
            return JSONResponse({"error": "报告不存在"}, status_code=404)
        if mr["status"] in ("submitted", "merged"):
            return JSONResponse({"error": "该部门报告已提交，无需催办"}, status_code=409)
        pk = str(mr.get("issue_month") or "")
        pt = normalize_period_type(mr.get("period_type"), pk)
        branch_count = _count_period_branches(conn, mr["dept_id"], pk, pt)
        if branch_count == 0:
            return JSONResponse({"error": "该部门本期无承办事项，无需催办"}, status_code=409)
        conn.execute(
            text("UPDATE sup_mreports SET urged_at = :now WHERE id = :i"),
            {"now": _now_iso(), "i": report_id},
        )
    return {"ok": True}


async def sup_mreport_urge_batch(request: Request):
    """督办专责一键催办某期未交且确有承办事项的部门（兼容 month 与 period_type + period）。"""
    _, err = _require_inspector(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body or {}
    period_key = str(body.get("period") or body.get("month") or "").strip()
    raw_pt = body.get("period_type")
    now_iso = _now_iso()
    with engine.begin() as conn:
        insp = sa.inspect(conn)
        has_depts = insp.has_table("departments")
        iss_cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
        pt_sel = ", i.period_type" if "period_type" in iss_cols else ""
        sql = (
            "SELECT m.id, m.dept_id, i.month AS issue_month"
            f"{pt_sel} FROM sup_mreports m"
            " JOIN sup_mreport_issues i ON i.id = m.issue_id"
            " WHERE m.status NOT IN ('submitted', 'merged')"
        )
        params: dict = {}
        if has_depts:
            sql += " AND m.dept_id IN (SELECT id FROM departments WHERE enabled = true)"
        if period_key:
            pt_filter = normalize_period_type(raw_pt, period_key)
            norm_key, _ = validate_period_key(pt_filter, period_key)
            sql += " AND i.month = :m"
            params["m"] = norm_key or period_key
            if "period_type" in iss_cols:
                sql += " AND i.period_type = :pt"
                params["pt"] = pt_filter
        rows = conn.execute(text(sql), params).mappings().all()
        ids: list[int] = []
        for r in rows:
            pk = str(r.get("issue_month") or "")
            pt = normalize_period_type(raw_pt if period_key else r.get("period_type"), pk)
            branch_count = _count_period_branches(conn, int(r["dept_id"]), pk, pt)
            if branch_count is None or branch_count > 0:
                ids.append(int(r["id"]))
        for rid in ids:
            conn.execute(
                text("UPDATE sup_mreports SET urged_at = :now WHERE id = :i"),
                {"now": now_iso, "i": rid},
            )
    cnt = len(ids)
    return {"ok": True, "urged_count": cnt, "urged": cnt}


def _lookup_dept_name(conn, dept_id: int) -> str:
    if sa.inspect(conn).has_table("departments"):
        nm = conn.execute(
            text("SELECT name FROM departments WHERE id = :d"),
            {"d": int(dept_id)},
        ).scalar()
        if nm:
            return str(nm)
    return f"部门#{dept_id}"


def _execute_mr_reject(conn, report_id: int, mr, actor: str, reason: str) -> dict:
    now_iso = _now_iso()
    was_merged = str(mr.get("status") or "") == "merged"
    dept_name = _lookup_dept_name(conn, int(mr["dept_id"]))

    insp = sa.inspect(conn)
    stale_marked = False
    stale_reason = ""
    if insp.has_table("sup_mreport_issues") and mr.get("issue_id"):
        iss_cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
        issue = conn.execute(
            text("SELECT * FROM sup_mreport_issues WHERE id = :i"),
            {"i": int(mr["issue_id"])},
        ).mappings().first()
        if was_merged or bool(issue and issue.get("merged_at")):
            stale_marked = True
            stale_reason = f"{dept_name} 已退回重编，请重新合并生成最新总表"
            iss_sets = []
            iss_params: dict = {"i": int(mr["issue_id"])}
            if "merged_stale" in iss_cols:
                iss_sets.append("merged_stale = :ms")
                iss_params["ms"] = True
            if "merged_stale_reason" in iss_cols:
                iss_sets.append("merged_stale_reason = :msr")
                iss_params["msr"] = stale_reason
            if iss_sets:
                conn.execute(
                    text(f"UPDATE sup_mreport_issues SET {', '.join(iss_sets)} WHERE id = :i"),
                    iss_params,
                )

    new_ver = int(mr.get("version") or 1) + 1
    ver_sets, ver_params = _mr_version_sets(
        conn, new_ver, actor, now_iso, reject_reason=reason
    )
    sets = ["status = 'rejected'", "submitted_at = NULL", *ver_sets]
    params: dict = {"i": report_id, **ver_params}
    conn.execute(text(f"UPDATE sup_mreports SET {', '.join(sets)} WHERE id = :i"), params)

    if mr.get("issue_id"):
        create_issue_snapshot(
            conn,
            int(mr["issue_id"]),
            "reject",
            actor=actor,
            summary=f"退回 {dept_name} 报告重编：{reason}",
        )

    return {
        "ok": True,
        "status": "rejected",
        "reject_reason": reason,
        "version": new_ver,
        "merged_stale": stale_marked,
        "merged_stale_reason": stale_reason,
    }


async def sup_mreport_reject(report_id: int, request: Request):
    """督办专责退回周月报重编（必填退回原因）。"""
    actor, err = _require_inspector(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    reason = str((body or {}).get("comment") or (body or {}).get("reason") or "").strip()
    if not reason:
        return JSONResponse({"error": "退回报告必须填写退回原因", "code": "bad_request"}, status_code=400)
    with engine.begin() as conn:
        mr = conn.execute(
            text("SELECT * FROM sup_mreports WHERE id = :i"), {"i": report_id}
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "报告不存在"}, status_code=404)
        return _execute_mr_reject(conn, report_id, mr, actor, reason)


async def sup_mreport_submit(report_id: int, request: Request):
    """部门周月报提交流转：
    - action='reject'：督办专责退回已提交/已合并报告重编（触发 merged_stale 失效标记）；
    - action='return_draft'：部门负责人或专责将待主任签发（pending_head）报告退回综合员修改（不触发 merged_stale）；
    - action='submit_review'：呈送部门负责人审签（流转至 pending_head）；
    - action='approve_signoff' / 'submit'：
      * 当全局开启 mreport_require_head_signoff 且操作人为纯部门管理员（非主任/非专责）时，action='submit' 自动路由至 pending_head；
      * 否则正式提交上报（submitted）、回写台账（带 mreport_sync 留痕与状态不一致提醒）并留存 submit 快照。
    """
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    action = str(body.get("action") or "submit").strip()
    if action not in ("submit", "submit_review", "approve_signoff", "return_draft", "reject"):
        return JSONResponse({"error": f"不支持的提交动作：{action}"}, status_code=400)

    with engine.begin() as conn:
        mr = conn.execute(
            text("SELECT * FROM sup_mreports WHERE id = :i"), {"i": report_id}
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "报告不存在"}, status_code=404)

        is_insp_or_sup = _is_inspector(actor)
        if action == "reject":
            if not is_insp_or_sup:
                return JSONResponse({"error": "仅督办专责或督办管理员可退回报告"}, status_code=403)
            reason = str(body.get("comment") or body.get("reason") or "").strip()
            if not reason:
                return JSONResponse({"error": "退回报告必须填写退回原因", "code": "bad_request"}, status_code=400)
            return _execute_mr_reject(conn, report_id, mr, actor, reason)

        is_head, is_dept_adm = _get_dept_role_flags(conn, int(mr["dept_id"]), actor)
        is_head_or_insp = is_head or is_insp_or_sup

        if action == "return_draft":
            if str(mr.get("status") or "") != "pending_head":
                return JSONResponse(
                    {"error": "仅待主任签发状态的报告可执行退回综合员修改"},
                    status_code=409,
                )
            if not is_head_or_insp:
                return JSONResponse(
                    {"error": "仅本部门负责人或督办专责可退回待审签报告"},
                    status_code=403,
                )
            reason = str(body.get("comment") or body.get("reason") or "").strip()
            if not reason:
                return JSONResponse(
                    {"error": "退回修改必须填写退回意见", "code": "bad_request"},
                    status_code=400,
                )
            now_iso = _now_iso()
            new_ver = int(mr.get("version") or 1) + 1
            ver_sets, ver_params = _mr_version_sets(
                conn, new_ver, actor, now_iso, reject_reason=reason
            )
            sets = ["status = 'editing'", *ver_sets]
            conn.execute(
                text(f"UPDATE sup_mreports SET {', '.join(sets)} WHERE id = :i"),
                {"i": report_id, **ver_params},
            )
            return {
                "ok": True,
                "status": "editing",
                "reject_reason": reason,
                "version": new_ver,
            }

        if mr["status"] in ("submitted", "merged"):
            return JSONResponse(
                {"error": "该部门报告已提交或已合并归档，不可重复提交（需专责退回后重提）"},
                status_code=409,
            )

        if action == "submit_review":
            if not (is_head or is_dept_adm or is_insp_or_sup or bool(_mr_editable(request, mr))):
                return JSONResponse({"error": "无权呈送该部门报告审签"}, status_code=403)
        else:
            if not (is_head or is_dept_adm or is_insp_or_sup):
                return JSONResponse({"error": "仅本部门负责人、部门管理员或督办专责可确认提交报告"}, status_code=403)
            if (action == "approve_signoff" or mr["status"] == "pending_head") and not is_head_or_insp:
                return JSONResponse({"error": "仅本部门负责人或督办专责可签发上报"}, status_code=403)

        now_iso = _now_iso()
        dept_name = _lookup_dept_name(conn, int(mr["dept_id"]))
        mr_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_mreports")}
        stored_tables = _jload_list(mr.get("tables"))
        period_lbl = ""

        # 若关联期次与任务表齐备，冻结提交时刻的最新附表结构（无损保留全部已编辑 col5）
        insp = sa.inspect(conn)
        if mr.get("issue_id") and insp.has_table("sup_mreport_issues"):
            iss = conn.execute(
                text("SELECT * FROM sup_mreport_issues WHERE id = :i"),
                {"i": int(mr["issue_id"])},
            ).mappings().first()
            if iss:
                pt = normalize_period_type(iss.get("period_type"), iss["month"])
                period_lbl = format_period_meta(pt, iss["month"])["period_label"]
                iss_sf = str(iss.get("stats_from") or "")
                iss_st = str(iss.get("stats_to") or "")
                if all(
                    insp.has_table(t) for t in ("sup_tasks", "sup_task_depts", "sup_categories")
                ):
                    cfg = _mr_template_cfg(conn, iss.get("template_id"), period_type=pt)
                    has_live_branches = bool(
                        get_dept_mreport_branches(
                            conn,
                            mr["dept_id"],
                            iss["month"],
                            period_type=pt,
                            stats_from=iss_sf,
                            stats_to=iss_st,
                        )
                    )
                    if has_live_branches or not stored_tables:
                        stored_tables = _mr_fill_tables(
                            conn,
                            cfg,
                            mr["dept_id"],
                            iss["month"],
                            dept_name,
                            prev_tables=stored_tables,
                            period_type=pt,
                            preserve_empty_saved=(mr["status"] != "draft"),
                            stats_from=iss_sf,
                            stats_to=iss_st,
                        )

        route_to_pending_head = (
            action == "submit_review"
            or (
                action == "submit"
                and not is_head_or_insp
                and _get_require_head_signoff(conn)
            )
        )
        new_ver = int(mr.get("version") or 1) + 1
        ver_sets, ver_params = _mr_version_sets(
            conn, new_ver, actor, now_iso, clear_reject=True
        )

        if route_to_pending_head:
            sets = [
                "status = 'pending_head'",
                "urged_at = NULL",
                *ver_sets,
            ]
            params: dict = {"i": report_id, **ver_params}
            if "tables" in mr_cols and stored_tables:
                sets.append("tables = :tbl_frozen")
                params["tbl_frozen"] = json.dumps(stored_tables, ensure_ascii=False)
            conn.execute(text(f"UPDATE sup_mreports SET {', '.join(sets)} WHERE id = :i"), params)
            return {
                "ok": True,
                "status": "pending_head",
                "routed_to_head": bool(action == "submit"),
                "version": new_ver,
                "synced_count": 0,
                "status_mismatch_hints": [],
            }

        sets = [
            "status = 'submitted'",
            "urged_at = NULL",
            "submitted_by = :u",
            "submitted_at = :now",
            *ver_sets,
        ]
        params = {"u": actor, "now": now_iso, "i": report_id, **ver_params}
        if is_head_or_insp:
            if "approved_by" in mr_cols:
                sets.append("approved_by = :aby")
                params["aby"] = actor
            if "approved_at" in mr_cols:
                sets.append("approved_at = :aat")
                params["aat"] = now_iso
        if "tables" in mr_cols and stored_tables:
            sets.append("tables = :tbl_frozen")
            params["tbl_frozen"] = json.dumps(stored_tables, ensure_ascii=False)
        conn.execute(text(f"UPDATE sup_mreports SET {', '.join(sets)} WHERE id = :i"), params)

        sync_to_ledger = bool(body.get("sync_to_ledger", True))
        synced_cnt = 0
        mismatch_hints: list[dict] = []
        if sync_to_ledger:
            synced_cnt, mismatch_hints = sync_report_progress_to_ledger(
                conn,
                int(mr["dept_id"]),
                stored_tables,
                actor=actor,
                period_label=period_lbl,
                return_hints=True,
            )

        if mr.get("issue_id"):
            create_issue_snapshot(
                conn,
                int(mr["issue_id"]),
                "submit",
                actor=actor,
                summary=f"{dept_name} 提交报告",
            )
    return {
        "ok": True,
        "status": "submitted",
        "version": new_ver,
        "synced_count": synced_cnt,
        "status_mismatch_hints": mismatch_hints,
    }


def prepare_single_mreport_docx_data(conn, mr, *, pt: str, meta: dict) -> dict:
    """在已打开连接内读取渲染单份部门公文 Word 所需的全部纯内存数据（脱离 DB 后再统一按公文格式渲染）。"""
    tpl_rec = _mr_template_record(conn, mr.get("template_id"), period_type=pt)
    cfg = tpl_rec["config"]
    tpl_spec = _extract_issue_template_spec(conn, dict(mr), pt)
    secs_order = tpl_spec["section_order"]
    tpl_sec_bodies = tpl_spec["template_section_bodies"]
    is_untouched = (
        str(mr.get("status") or "draft") == "draft"
        and not mr.get("updated_at")
        and not mr.get("last_synced_at")
    )
    raw_secs = {} if is_untouched else _jload_dict(mr.get("sections"))
    tables = [] if is_untouched else _jload_list(mr.get("tables"))
    iss_sf = str(mr.get("stats_from") or "")
    iss_st = str(mr.get("stats_to") or "")
    tables = _mr_fill_tables(
        conn,
        cfg,
        mr["dept_id"],
        mr["month"],
        mr["dept_name"],
        prev_tables=tables,
        period_type=pt,
        preserve_empty_saved=True,
        stats_from=iss_sf,
        stats_to=iss_st,
    )
    sections = {}
    for s in secs_order:
        found_s, val_s = _lookup_section_val(raw_secs, s)
        sections[s] = _strip_plain_text(val_s if found_s else tpl_sec_bodies.get(s, ""))
    issue_tpl_b64 = str(mr.get("template_docx_b64") or "").strip()
    return {
        "raw_tpl_b64": issue_tpl_b64 or str(tpl_rec.get("docx_data") or "").strip(),
        "markers": None if issue_tpl_b64 else tpl_rec.get("markers"),
        "doc_title": meta["doc_title"],
        "sections": sections,
        "tables": tables,
        "dept_name": mr["dept_name"],
        "period_subtitle": meta["doc_subtitle"],
        "period_type": pt,
    }


def render_prepared_mreport_docx(prepared: dict) -> bytes:
    """纯内存执行单份部门公文 Word 渲染：统一由纯文本数据套用标准公文版式（黑体/楷体/仿宋 30 磅 + 横版 7列/5列附表）。"""
    raw_tpl_b64 = prepared.get("raw_tpl_b64") or ""
    if raw_tpl_b64:
        tpl_bytes = _decode_docx_b64(raw_tpl_b64)
        return render_mreport_with_docx_template(
            tpl_bytes,
            prepared.get("markers"),
            prepared["doc_title"],
            prepared["sections"],
            prepared["tables"],
            dept_name=prepared["dept_name"],
            period_subtitle=prepared["period_subtitle"],
            period_type=prepared["period_type"],
        )
    return export_mreport_docx(
        prepared["doc_title"],
        prepared["sections"],
        prepared["tables"],
        dept_name=prepared["dept_name"],
        period_subtitle=prepared["period_subtitle"],
        period_type=prepared["period_type"],
    )


def render_single_mreport_docx_in_conn(conn, mr, *, pt: str, meta: dict) -> bytes:
    """在已打开连接内渲染单份部门公文 Word（若有挂载 .docx 母版则高保真套打，否则走内置标准公文生成器）。"""
    return render_prepared_mreport_docx(
        prepare_single_mreport_docx_data(conn, mr, pt=pt, meta=meta)
    )


def sup_mreport_export(report_id: int, request: Request):
    """一键导出 1:1 国企标准公文双节版式 Word（优先套打挂载的 .docx 母版，否则内置双节生成）。"""
    name, err = _require_user(request)
    if err:
        return err
    with engine.connect() as conn:
        iss_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_mreport_issues")}
        extra_cols = "".join(
            f", i.{c}" for c in ("period_type", "stats_from", "stats_to", "template_docx_b64") if c in iss_cols
        )
        mr = conn.execute(
            text(
                f"SELECT m.*, i.month, i.template_id{extra_cols}, d.name AS dept_name"
                " FROM sup_mreports m"
                " JOIN sup_mreport_issues i ON i.id = m.issue_id"
                " JOIN departments d ON d.id = m.dept_id"
                " WHERE m.id = :i"
            ),
            {"i": report_id},
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "报告不存在"}, status_code=404)
        see_all, my_depts = _mr_visible_scope(name)
        has_ro_company = _check_company_readonly_view(conn, name)
        if not (see_all or has_ro_company or mr["dept_id"] in my_depts):
            return JSONResponse({"error": "无权导出该部门报告"}, status_code=404)

        pt = normalize_period_type(mr.get("period_type"), mr["month"])
        meta = format_period_meta(pt, mr["month"])
        prepared = prepare_single_mreport_docx_data(conn, mr, pt=pt, meta=meta)

    data = render_prepared_mreport_docx(prepared)

    prefix = "wreport" if pt == "weekly" else "mreport"
    safe_cn_doc = sanitize_filename(
        f"{meta['period_label']}{meta['doc_title']}（{mr['dept_name']}）.docx",
        fallback=f"{prefix}-{mr['month']}-{report_id}.docx",
    )
    cn_fn = urllib.parse.quote(safe_cn_doc)
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={
            "content-disposition": f"attachment; filename={prefix}-{mr['month']}-{report_id}.docx; filename*=UTF-8''{cn_fn}"
        },
    )


def _require_inspector_read(request: Request):
    name, err = _require_user(request)
    if err:
        return None, err
    if not _is_inspector(name):
        return None, JSONResponse(
            {"error": "仅督办专责可查看与导出跨部门合并数据", "code": "INSPECTOR_REQUIRED"},
            status_code=403,
        )
    return name, None


def _parse_period_from_query(request: Request) -> tuple[str, str | None, JSONResponse | None]:
    raw_pt = request.query_params.get("period_type")
    raw_period = request.query_params.get("period") or request.query_params.get("month")
    pt = normalize_period_type(raw_pt, raw_period)
    pk = str(raw_period or "").strip() or default_period_key(pt)
    norm_key, v_err = validate_period_key(pt, pk)
    if v_err or not norm_key:
        return pt, None, JSONResponse({"error": v_err or "期次格式非法"}, status_code=400)
    return pt, norm_key, None


def sup_mreport_merge_preview(request: Request):
    """预览本期跨部门报告进展合并总表（不修改任何数据库状态，幂等就绪期次草稿）。"""
    _, err = _require_inspector_read(request)
    if err:
        return err
    pt, norm_key, p_err = _parse_period_from_query(request)
    if p_err or not norm_key:
        return p_err
    rnames = _real_names_map()
    with engine.begin() as conn:
        return build_period_merge_preview(conn, pt, norm_key, real_names=rnames)


async def sup_mreport_merge_execute(request: Request):
    """督办专责确认执行本期跨部门周月报合并，锁定为已合并（merged）、同步总表台账并记录 merge 快照。"""
    _, b_err = _require_browser(request)
    if b_err:
        return b_err
    actor, err = _require_inspector(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body or {}
    raw_pt = body.get("period_type") or request.query_params.get("period_type")
    raw_period = (
        body.get("period")
        or body.get("month")
        or request.query_params.get("period")
        or request.query_params.get("month")
    )
    pt = normalize_period_type(raw_pt, raw_period)
    pk = str(raw_period or "").strip() or default_period_key(pt)
    norm_key, v_err = validate_period_key(pt, pk)
    if v_err or not norm_key:
        return JSONResponse({"error": v_err or "期次格式非法"}, status_code=400)

    sync_to_ledger = bool(body.get("sync_to_ledger", True))

    def _run_merge_tx():
        rnames = _real_names_map()
        with engine.begin() as conn:
            return execute_period_merge(
                conn,
                pt,
                norm_key,
                actor=actor,
                sync_to_ledger=sync_to_ledger,
                real_names=rnames,
            )

    result, err_msg, status_code = await asyncio.to_thread(_run_merge_tx)
    if err_msg:
        return JSONResponse({"error": err_msg}, status_code=status_code)
    return result


def sup_mreport_export_merged_xlsx(request: Request):
    """导出本期多页签合并总任务表 Excel（年度重点工作合并总表 / 例会及临时工作汇总表 / 各部门报送状态 / 可选源分解表回填）。"""
    _, err = _require_inspector_read(request)
    if err:
        return err
    pt, norm_key, p_err = _parse_period_from_query(request)
    if p_err or not norm_key:
        return p_err
    rnames = _real_names_map()
    with engine.begin() as conn:
        preview = build_period_merge_preview(conn, pt, norm_key, real_names=rnames)
        backfill_payload = load_source_backfill_payload(
            conn, [*preview["annual_rows"], *preview["meeting_rows"]]
        )
    xlsx_bytes = build_merged_workbook_bytes(
        None,
        preview,
        backfill_payload=backfill_payload,
        backfill_preloaded=True,
    )

    safe_xlsx_name = sanitize_filename(
        f"{preview['period_label']}重点工作合并总表.xlsx",
        fallback=f"mreport-merged-{norm_key}.xlsx",
    )
    cn_name = urllib.parse.quote(safe_xlsx_name)
    return Response(
        xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "content-disposition": f"attachment; filename=mreport-merged-{norm_key}.xlsx; filename*=UTF-8''{cn_name}"
        },
    )


def sup_mreport_export_all_words_zip(request: Request):
    """一键打包下载本期各部门公文 Word 报告（.zip，中文标准命名）。"""
    _, err = _require_inspector_read(request)
    if err:
        return err
    pt, norm_key, p_err = _parse_period_from_query(request)
    if p_err or not norm_key:
        return p_err
    inc_empty = str(request.query_params.get("include_empty") or "").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    with engine.begin() as conn:
        zip_items, meta = prepare_all_words_zip_items(
            conn, pt, norm_key, include_empty=inc_empty
        )
    zip_bytes = render_all_words_zip_bytes(zip_items)

    safe_zip_name = sanitize_filename(
        f"{meta['period_label']}{meta['doc_title']}合集.zip",
        fallback=f"mreport-words-{norm_key}.zip",
    )
    cn_name = urllib.parse.quote(safe_zip_name)
    return Response(
        zip_bytes,
        media_type="application/zip",
        headers={
            "content-disposition": f"attachment; filename=mreport-words-{norm_key}.zip; filename*=UTF-8''{cn_name}"
        },
    )


def sup_mreport_snapshots_list(request: Request):
    """查询指定期次的历史快照时间线列表。"""
    _, err = _require_inspector_read(request)
    if err:
        return err
    raw_issue_id = request.query_params.get("issue_id")
    rnames = _real_names_map()
    with engine.begin() as conn:
        if raw_issue_id and str(raw_issue_id).isdigit():
            issue_id = int(raw_issue_id)
            iss = conn.execute(
                text("SELECT * FROM sup_mreport_issues WHERE id = :i"),
                {"i": issue_id},
            ).mappings().first()
            if not iss:
                return JSONResponse({"error": "期次不存在"}, status_code=404)
            pt = normalize_period_type(iss.get("period_type"), iss["month"])
            norm_key = str(iss["month"])
        else:
            pt, norm_key, p_err = _parse_period_from_query(request)
            if p_err or not norm_key:
                return p_err
            issue_id = ensure_period_mreports(conn, pt, norm_key, actor="system")

        items = list_issue_snapshots(conn, int(issue_id), real_names=rnames) if issue_id else []

    return {
        "period_type": pt,
        "period": norm_key,
        "issue_id": issue_id,
        "snapshots": items,
        "items": items,
    }


async def sup_mreport_snapshot_rollback(snapshot_id: int, request: Request):
    """将期次状态一键回滚至指定快照，并自动留存一条 rollback 审计快照。"""
    _, b_err = _require_browser(request)
    if b_err:
        return b_err
    actor, err = _require_inspector(request)
    if err:
        return err
    with engine.begin() as conn:
        res = rollback_issue_snapshot(conn, int(snapshot_id), actor=actor)
        if res is None:
            return JSONResponse({"error": "快照不存在"}, status_code=404)
    return res


def sup_mreport_snapshot_download(snapshot_id: int, request: Request):
    """下载单条期次快照完整 JSON 备份包。"""
    _, err = _require_inspector_read(request)
    if err:
        return err
    with engine.begin() as conn:
        rec = get_snapshot_record(conn, int(snapshot_id))
        if not rec:
            return JSONResponse({"error": "快照不存在"}, status_code=404)
        payload = _jload_dict(rec.get("payload"))

    raw_json = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    return Response(
        raw_json,
        media_type="application/json; charset=utf-8",
        headers={
            "content-disposition": f"attachment; filename=mreport-snapshot-{snapshot_id}.json"
        },
    )


_INPUT_STATUS_ZH = {
    "pending": "待填报",
    "submitted": "已回传",
    "adopted": "已采纳",
}


def _serialize_mreport_input_row(row, rnames: dict[str, str]) -> dict:
    assignee = str(row.get("assignee") or "")
    req_by = str(row.get("requested_by") or "")
    st = str(row.get("status") or "pending")
    return {
        "id": int(row["id"]),
        "mreport_id": int(row["mreport_id"]),
        "issue_id": int(row["issue_id"]),
        "dept_id": int(row["dept_id"]),
        "assignee": assignee,
        "assignee_name": rnames.get(assignee, assignee) if assignee else "",
        "status": st,
        "status_label": _INPUT_STATUS_ZH.get(st, st),
        "task_updates": _jload_list(row.get("task_updates")),
        "next_plan_note": str(row.get("next_plan_note") or ""),
        "requested_by": req_by,
        "requested_by_name": rnames.get(req_by, req_by) if req_by else "",
        "requested_at": str(row.get("requested_at") or ""),
        "submitted_at": str(row.get("submitted_at") or ""),
        "adopted_at": str(row.get("adopted_at") or ""),
    }


def _summarize_mreport_inputs(items: list[dict]) -> dict:
    return {
        "total": len(items),
        "pending": sum(1 for x in items if x["status"] == "pending"),
        "submitted": sum(1 for x in items if x["status"] == "submitted"),
        "adopted": sum(1 for x in items if x["status"] == "adopted"),
    }


def _list_serialized_mreport_inputs(conn, report_id: int, rnames: dict[str, str]) -> list[dict]:
    if not sa.inspect(conn).has_table("sup_mreport_inputs"):
        return []
    rows = conn.execute(
        text("SELECT * FROM sup_mreport_inputs WHERE mreport_id = :m ORDER BY id"),
        {"m": int(report_id)},
    ).mappings().all()
    return [_serialize_mreport_input_row(r, rnames) for r in rows]


def sup_mreport_inputs_list(report_id: int, request: Request):
    """P0-4 查询单部门周月报经办人素材征集列表与汇总统计。"""
    name, err = _require_user(request)
    if err:
        return err
    rnames = _real_names_map()
    with engine.connect() as conn:
        mr = _load_mreport_with_issue(conn, report_id)
        if not mr:
            return JSONResponse({"error": "报告不存在"}, status_code=404)
        see_all, my_depts = _mr_visible_scope(name)
        has_ro_company = _check_company_readonly_view(conn, name)
        is_assignee = False
        if sa.inspect(conn).has_table("sup_mreport_inputs"):
            is_assignee = bool(
                conn.execute(
                    text(
                        "SELECT 1 FROM sup_mreport_inputs"
                        " WHERE mreport_id = :m AND assignee = :u LIMIT 1"
                    ),
                    {"m": int(report_id), "u": name},
                ).first()
            )
        if not (see_all or has_ro_company or mr["dept_id"] in my_depts or is_assignee):
            return JSONResponse({"error": "无权查看该部门报告素材"}, status_code=404)

        items = _list_serialized_mreport_inputs(conn, report_id, rnames)
    return {
        "ok": True,
        "report_id": int(report_id),
        "inputs": items,
        "summary": _summarize_mreport_inputs(items),
    }


async def sup_mreport_inputs_request(report_id: int, request: Request):
    """P0-4 部门综合员/主任或专责向本部门经办人一键发起周月报素材征集。"""
    actor, err = _require_browser(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}

    rnames = _real_names_map()
    is_insp_or_sup = _is_inspector(actor)
    now_iso = _now_iso()
    with engine.begin() as conn:
        ensure_v32_mreport_schema(conn)
        mr = _load_mreport_with_issue(conn, report_id)
        if not mr:
            return JSONResponse({"error": "报告不存在"}, status_code=404)
        if not _is_dept_manager_or_inspector(
            conn, int(mr["dept_id"]), actor, is_insp_or_sup=is_insp_or_sup
        ):
            return JSONResponse(
                {"error": "仅本部门负责人、部门管理员或督办专责可发起素材征集"},
                status_code=403,
            )
        if mr["status"] in ("submitted", "merged"):
            return JSONResponse(
                {"error": "该部门报告已提交或合并归档，不可再发起素材征集"},
                status_code=409,
            )

        pt = normalize_period_type(mr.get("period_type"), mr["month"])
        iss_sf = str(mr.get("stats_from") or "")
        iss_st = str(mr.get("stats_to") or "")
        branches = get_dept_mreport_branches(
            conn,
            int(mr["dept_id"]),
            str(mr["month"]),
            period_type=pt,
            stats_from=iss_sf,
            stats_to=iss_st,
        )

        raw_assignees = body.get("assignees")
        assignees: list[str] = []
        if isinstance(raw_assignees, list) and any(str(a or "").strip() for a in raw_assignees):
            for a in raw_assignees:
                un = str(a or "").strip()
                if un and un not in assignees:
                    assignees.append(un)
        else:
            for b in branches:
                ex = str(b.get("executor") or "").strip()
                if ex and ex not in assignees:
                    assignees.append(ex)

        for un in assignees:
            my_branches = [b for b in branches if b.get("executor") == un]
            existing = conn.execute(
                text(
                    "SELECT * FROM sup_mreport_inputs"
                    " WHERE mreport_id = :m AND assignee = :a LIMIT 1"
                ),
                {"m": int(report_id), "a": un},
            ).mappings().first()

            prev_notes_by_tid: dict[int, str] = {}
            prev_notes_by_code: dict[str, str] = {}
            if existing:
                for pu in _jload_list(existing.get("task_updates")):
                    if not isinstance(pu, dict):
                        continue
                    pnt = str(pu.get("progress_note") or "").strip()
                    if not pnt:
                        continue
                    if pu.get("task_id"):
                        try:
                            prev_notes_by_tid[int(pu["task_id"])] = pnt
                        except (TypeError, ValueError):
                            pass
                    pcd = str(pu.get("_code") or "").strip()
                    if pcd:
                        prev_notes_by_code[pcd] = pnt

            seeded_updates = [
                {
                    "task_id": int(b["task_id"]),
                    "_code": str(b["code"]),
                    "display_code": str(b["display_code"]),
                    "kind": str(b["line_kind"]),
                    "title": str(b["title"]),
                    "progress_note": (
                        prev_notes_by_tid.get(int(b["task_id"]))
                        or prev_notes_by_code.get(str(b["code"]))
                        or str(b.get("progress_note") or "")
                    ),
                }
                for b in my_branches
            ]

            if existing:
                conn.execute(
                    text(
                        "UPDATE sup_mreport_inputs"
                        " SET status = 'pending', task_updates = :tu,"
                        " requested_by = :rb, requested_at = :ra"
                        " WHERE id = :id"
                    ),
                    {
                        "tu": json.dumps(seeded_updates, ensure_ascii=False),
                        "rb": actor,
                        "ra": now_iso,
                        "id": int(existing["id"]),
                    },
                )
            else:
                conn.execute(
                    text(
                        "INSERT INTO sup_mreport_inputs"
                        " (mreport_id, issue_id, dept_id, assignee, status, task_updates,"
                        "  next_plan_note, requested_by, requested_at)"
                        " VALUES (:m, :iid, :did, :a, 'pending', :tu, '', :rb, :ra)"
                    ),
                    {
                        "m": int(report_id),
                        "iid": int(mr["issue_id"]),
                        "did": int(mr["dept_id"]),
                        "a": un,
                        "tu": json.dumps(seeded_updates, ensure_ascii=False),
                        "rb": actor,
                        "ra": now_iso,
                    },
                )

        items = _list_serialized_mreport_inputs(conn, report_id, rnames)
    return {
        "ok": True,
        "report_id": int(report_id),
        "requested_count": len(assignees),
        "inputs": items,
        "summary": _summarize_mreport_inputs(items),
    }


async def sup_mreport_inputs_submit(report_id: int, request: Request):
    """P0-4 经办人回传本人负责事项的周月报进展与下期工作计划要点。"""
    actor, err = _require_browser(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "请求体须为合法 JSON"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "请求体格式非法"}, status_code=400)

    raw_updates = body.get("task_updates")
    if raw_updates is not None and not isinstance(raw_updates, list):
        return JSONResponse({"error": "task_updates 须为列表"}, status_code=400)
    next_plan_note = str(body.get("next_plan_note") or "").strip()

    rnames = _real_names_map()
    is_insp_or_sup = _is_inspector(actor)
    edit_scope_depts = (
        _my_dept_roles(actor)
        | _user_member_depts(actor)
        | _my_supervisor_depts(actor)
    )
    now_iso = _now_iso()
    with engine.begin() as conn:
        ensure_v32_mreport_schema(conn)
        mr = _load_mreport_with_issue(conn, report_id)
        if not mr:
            return JSONResponse({"error": "报告不存在"}, status_code=404)
        if mr["status"] in ("submitted", "merged"):
            return JSONResponse({"error": "该期部门报告已提交归档，不可再回传素材"}, status_code=409)

        req_assignee = str(body.get("assignee") or "").strip()
        is_mgr = _is_dept_manager_or_inspector(
            conn, int(mr["dept_id"]), actor, is_insp_or_sup=is_insp_or_sup
        )
        if req_assignee and req_assignee != actor:
            if not is_mgr:
                return JSONResponse({"error": "不可代他人回传周月报素材"}, status_code=403)
            target_assignee = req_assignee
        else:
            target_assignee = actor

        existing = conn.execute(
            text(
                "SELECT * FROM sup_mreport_inputs"
                " WHERE mreport_id = :m AND assignee = :a LIMIT 1"
            ),
            {"m": int(report_id), "a": target_assignee},
        ).mappings().first()

        pt = normalize_period_type(mr.get("period_type"), mr["month"])
        branches = get_dept_mreport_branches(
            conn,
            int(mr["dept_id"]),
            str(mr["month"]),
            period_type=pt,
            stats_from=str(mr.get("stats_from") or ""),
            stats_to=str(mr.get("stats_to") or ""),
        )
        is_branch_exec = any(b.get("executor") == target_assignee for b in branches)
        base_editable = bool(is_insp_or_sup or (mr["dept_id"] in edit_scope_depts))
        if not (existing or is_mgr or is_branch_exec or base_editable):
            return JSONResponse(
                {"error": "非本部门成员或任务经办人，无权提交周月报素材"},
                status_code=403,
            )

        br_by_tid = {int(b["task_id"]): b for b in branches if b.get("task_id")}
        br_by_code = {str(b["code"]): b for b in branches if b.get("code")}
        prev_by_tid: dict[int, dict] = {}
        prev_by_code: dict[str, dict] = {}
        if existing:
            for pu in _jload_list(existing.get("task_updates")):
                if isinstance(pu, dict):
                    if pu.get("task_id"):
                        try:
                            prev_by_tid[int(pu["task_id"])] = pu
                        except (TypeError, ValueError):
                            pass
                    if pu.get("_code"):
                        prev_by_code[str(pu["_code"])] = pu

        norm_updates: list[dict] = []
        for item in raw_updates or []:
            if not isinstance(item, dict):
                continue
            tid_val = None
            if item.get("task_id") is not None and str(item.get("task_id")).strip() != "":
                try:
                    tid_val = int(item["task_id"])
                except (TypeError, ValueError):
                    tid_val = None
            cd_val = str(item.get("_code") or item.get("code") or "").strip()
            ref_br = (
                (br_by_tid.get(tid_val) if tid_val is not None else None)
                or (br_by_code.get(cd_val) if cd_val else None)
            )
            ref_prev = (
                (prev_by_tid.get(tid_val) if tid_val is not None else None)
                or (prev_by_code.get(cd_val) if cd_val else None)
                or {}
            )
            eff_tid = tid_val if tid_val is not None else (ref_br or {}).get("task_id") or ref_prev.get("task_id")
            eff_code = cd_val or str((ref_br or {}).get("code") or ref_prev.get("_code") or "")
            eff_disp = str(
                item.get("display_code")
                or (ref_br or {}).get("display_code")
                or ref_prev.get("display_code")
                or ""
            )
            eff_kind = str(
                item.get("kind")
                or (ref_br or {}).get("line_kind")
                or ref_prev.get("kind")
                or "resp"
            )
            eff_title = str(
                item.get("title")
                or (ref_br or {}).get("title")
                or ref_prev.get("title")
                or ""
            )
            p_note = str(
                item.get("progress_note")
                if "progress_note" in item
                else (item.get("col5") or "")
            ).strip()
            norm_updates.append(
                {
                    "task_id": int(eff_tid) if eff_tid is not None else None,
                    "_code": eff_code,
                    "display_code": eff_disp,
                    "kind": eff_kind,
                    "title": eff_title,
                    "progress_note": p_note,
                }
            )

        if existing:
            conn.execute(
                text(
                    "UPDATE sup_mreport_inputs"
                    " SET status = 'submitted', task_updates = :tu,"
                    " next_plan_note = :np, submitted_at = :sa"
                    " WHERE id = :id"
                ),
                {
                    "tu": json.dumps(norm_updates, ensure_ascii=False),
                    "np": next_plan_note,
                    "sa": now_iso,
                    "id": int(existing["id"]),
                },
            )
            row_id = int(existing["id"])
        else:
            row_id = int(
                conn.execute(
                    text(
                        "INSERT INTO sup_mreport_inputs"
                        " (mreport_id, issue_id, dept_id, assignee, status, task_updates,"
                        "  next_plan_note, requested_by, requested_at, submitted_at)"
                        " VALUES (:m, :iid, :did, :a, 'submitted', :tu, :np, :rb, :ra, :sa)"
                        " RETURNING id"
                    ),
                    {
                        "m": int(report_id),
                        "iid": int(mr["issue_id"]),
                        "did": int(mr["dept_id"]),
                        "a": target_assignee,
                        "tu": json.dumps(norm_updates, ensure_ascii=False),
                        "np": next_plan_note,
                        "rb": actor,
                        "ra": now_iso,
                        "sa": now_iso,
                    },
                ).scalar()
            )

        saved_row = conn.execute(
            text("SELECT * FROM sup_mreport_inputs WHERE id = :id"),
            {"id": row_id},
        ).mappings().first()
        serialized = _serialize_mreport_input_row(saved_row, rnames)
    return {"ok": True, "report_id": int(report_id), "input": serialized}


async def sup_mreport_inputs_adopt(report_id: int, request: Request):
    """P0-4 部门综合员/主任或专责一键采纳经办人回传素材入稿（回填附表 col5 + 可选追加第二章工作计划）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}

    raw_ids = body.get("input_ids")
    append_next_plan = bool(body.get("append_next_plan", True))
    rnames = _real_names_map()
    is_insp_or_sup = _is_inspector(actor)
    now_iso = _now_iso()

    with engine.begin() as conn:
        ensure_v32_mreport_schema(conn)
        mr = _load_mreport_with_issue(conn, report_id)
        if not mr:
            return JSONResponse({"error": "报告不存在"}, status_code=404)
        if not _is_dept_manager_or_inspector(
            conn, int(mr["dept_id"]), actor, is_insp_or_sup=is_insp_or_sup
        ):
            return JSONResponse(
                {"error": "仅本部门负责人、部门管理员或督办专责可采纳素材入稿"},
                status_code=403,
            )
        st_ok, st_err = _can_edit_mreport_status(
            conn, actor, mr, is_insp_or_sup=is_insp_or_sup
        )
        if not st_ok:
            return JSONResponse({"error": st_err}, status_code=409)

        if isinstance(raw_ids, list) and raw_ids:
            clean_ids = []
            for x in raw_ids:
                try:
                    clean_ids.append(int(x))
                except (TypeError, ValueError):
                    pass
            if not clean_ids:
                return JSONResponse({"error": "input_ids 参数格式非法"}, status_code=400)
            ph = ", ".join(f":id{i}" for i in range(len(clean_ids)))
            id_params = {f"id{i}": cid for i, cid in enumerate(clean_ids)}
            target_rows = conn.execute(
                text(
                    f"SELECT * FROM sup_mreport_inputs WHERE mreport_id = :m"
                    f" AND id IN ({ph}) AND status IN ('submitted', 'adopted') ORDER BY id"
                ),
                {"m": int(report_id), **id_params},
            ).mappings().all()
        else:
            target_rows = conn.execute(
                text(
                    "SELECT * FROM sup_mreport_inputs"
                    " WHERE mreport_id = :m AND status = 'submitted' ORDER BY id"
                ),
                {"m": int(report_id)},
            ).mappings().all()

        if not target_rows:
            return JSONResponse({"error": "当前暂无待采纳的已回传素材"}, status_code=400)

        dept_name = _lookup_dept_name(conn, int(mr["dept_id"]))
        pt = normalize_period_type(mr.get("period_type"), mr["month"])
        cfg = _mr_template_cfg(conn, mr.get("template_id"), period_type=pt)
        secs_order = cfg.get("sections") or _default_tpl_for_period_type(pt)["sections"]
        iss_sf = str(mr.get("stats_from") or "")
        iss_st = str(mr.get("stats_to") or "")

        tables = _mr_fill_tables(
            conn,
            cfg,
            int(mr["dept_id"]),
            str(mr["month"]),
            dept_name,
            prev_tables=_jload_list(mr.get("tables")),
            period_type=pt,
            preserve_empty_saved=(mr["status"] != "draft"),
            stats_from=iss_sf,
            stats_to=iss_st,
        )

        notes_by_tid: dict[tuple[str, int], list[str]] = {}
        notes_by_code: dict[tuple[str, str], list[str]] = {}
        notes_any_tid: dict[int, list[str]] = {}
        notes_any_code: dict[str, list[str]] = {}
        plan_additions: list[str] = []

        for tr in target_rows:
            who_un = str(tr.get("assignee") or "")
            who_nm = rnames.get(who_un, who_un) if who_un else "经办人"
            for tu in _jload_list(tr.get("task_updates")):
                if not isinstance(tu, dict):
                    continue
                p_txt = str(tu.get("progress_note") or "").strip()
                if not p_txt:
                    continue
                rk_u = "coop" if str(tu.get("kind") or "") == "coop" else "resp"
                if tu.get("task_id"):
                    try:
                        t_int = int(tu["task_id"])
                        lst = notes_by_tid.setdefault((rk_u, t_int), [])
                        if p_txt not in lst:
                            lst.append(p_txt)
                        lst_any = notes_any_tid.setdefault(t_int, [])
                        if p_txt not in lst_any:
                            lst_any.append(p_txt)
                    except (TypeError, ValueError):
                        pass
                cd_u = str(tu.get("_code") or "").strip()
                if cd_u:
                    lst_c = notes_by_code.setdefault((rk_u, cd_u), [])
                    if p_txt not in lst_c:
                        lst_c.append(p_txt)
                    lst_ca = notes_any_code.setdefault(cd_u, [])
                    if p_txt not in lst_ca:
                        lst_ca.append(p_txt)

            np_txt = str(tr.get("next_plan_note") or "").strip()
            if append_next_plan and np_txt:
                plan_additions.append(f"【{who_nm}】{np_txt}")

        updated_rows_cnt = 0
        for tb in tables:
            if not isinstance(tb, dict):
                continue
            rk_tb = tb.get("role_kind") or tb.get("kind") or (
                "coop" if "配合" in str(tb.get("name") or "") else "resp"
            )
            for row in tb.get("rows") or []:
                if not isinstance(row, dict):
                    continue
                matched_notes: list[str] | None = None
                if row.get("task_id"):
                    try:
                        r_tid = int(row["task_id"])
                        matched_notes = notes_by_tid.get((rk_tb, r_tid)) or notes_any_tid.get(r_tid)
                    except (TypeError, ValueError):
                        pass
                if not matched_notes:
                    r_cd = str(row.get("_code") or "").strip()
                    if r_cd:
                        matched_notes = notes_by_code.get((rk_tb, r_cd)) or notes_any_code.get(r_cd)
                if matched_notes:
                    merged_txt = "；".join(matched_notes)
                    row["col5"] = merged_txt
                    row["工作进展"] = merged_txt
                    updated_rows_cnt += 1

        cur_secs = _jload_dict(mr.get("sections"))
        for s_name in secs_order:
            cur_secs.setdefault(s_name, "")
        if append_next_plan and plan_additions and secs_order:
            plan_key = secs_order[1] if len(secs_order) > 1 else secs_order[-1]
            existing_plan = str(cur_secs.get(plan_key) or "").strip()
            if existing_plan in ("无", "无。") or ("？？" in existing_plan or "XXX" in existing_plan):
                existing_plan = ""
            lines_acc = [ln for ln in existing_plan.splitlines() if ln.strip()] if existing_plan else []
            for add_ln in plan_additions:
                if add_ln not in lines_acc:
                    lines_acc.append(add_ln)
            cur_secs[plan_key] = "\n".join(lines_acc)

        stats = _mr_stats_sentence(
            conn,
            int(mr["dept_id"]),
            str(mr["month"]),
            period_type=pt,
            stats_from=iss_sf,
            stats_to=iss_st,
        )
        guarded = _mr_guard_stats(
            cur_secs, stats, secs_order[0] if secs_order else None
        )

        for tr in target_rows:
            conn.execute(
                text(
                    "UPDATE sup_mreport_inputs"
                    " SET status = 'adopted', adopted_at = :aa WHERE id = :id"
                ),
                {"aa": now_iso, "id": int(tr["id"])},
            )

        new_ver = int(mr.get("version") or 1) + 1
        ver_sets, ver_params = _mr_version_sets(conn, new_ver, actor, now_iso)
        sets = [
            "sections = :s",
            "tables = :t",
            "urged_at = NULL",
            "status = CASE WHEN status = 'draft' THEN 'editing' ELSE status END",
            *ver_sets,
        ]
        conn.execute(
            text(f"UPDATE sup_mreports SET {', '.join(sets)} WHERE id = :i"),
            {
                "s": json.dumps(guarded, ensure_ascii=False),
                "t": json.dumps(tables, ensure_ascii=False),
                "i": int(report_id),
                **ver_params,
            },
        )
        all_inputs = _list_serialized_mreport_inputs(conn, report_id, rnames)

    return {
        "ok": True,
        "report_id": int(report_id),
        "adopted_count": len(target_rows),
        "updated_rows_count": updated_rows_cnt,
        "version": new_ver,
        "sections": guarded,
        "tables": tables,
        "stats": stats,
        "inputs": all_inputs,
        "summary": _summarize_mreport_inputs(all_inputs),
    }


async def sup_mreport_period_config_update(request: Request):
    """P1-1 & P2-1 配置期次自定义例会实绩统计时间窗（stats_from / stats_to）与报送截稿时间（submit_deadline）。"""
    _, b_err = _require_browser(request)
    if b_err:
        return b_err
    actor, err = _require_inspector(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "请求体须为合法 JSON"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "请求体格式非法"}, status_code=400)

    raw_pt = body.get("period_type") or request.query_params.get("period_type")
    raw_period = (
        body.get("period")
        or body.get("month")
        or request.query_params.get("period")
        or request.query_params.get("month")
    )
    pt = normalize_period_type(raw_pt, raw_period)
    pk = str(raw_period or "").strip() or default_period_key(pt)
    norm_key, v_err = validate_period_key(pt, pk)
    if v_err or not norm_key:
        return JSONResponse({"error": v_err or "期次格式非法"}, status_code=400)

    sf_in = str(body.get("stats_from") or "").strip() if "stats_from" in body else None
    st_in = str(body.get("stats_to") or "").strip() if "stats_to" in body else None
    dl_in = str(body.get("submit_deadline") or "").strip() if "submit_deadline" in body else None

    if sf_in:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", sf_in) or _safe_date(sf_in) is None:
            return JSONResponse({"error": "stats_from 格式须为合法 YYYY-MM-DD 日期"}, status_code=400)
    if st_in:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", st_in) or _safe_date(st_in) is None:
            return JSONResponse({"error": "stats_to 格式须为合法 YYYY-MM-DD 日期"}, status_code=400)
    if dl_in:
        if _parse_deadline_dt(dl_in) is None:
            return JSONResponse(
                {"error": "submit_deadline 格式须为合法 YYYY-MM-DD 或 YYYY-MM-DDTHH:MM"},
                status_code=400,
            )

    with engine.begin() as conn:
        ensure_v32_mreport_schema(conn)
        issue_id = ensure_period_mreports(conn, pt, norm_key, actor=actor)
        if not issue_id:
            return JSONResponse({"error": "期次初始化失败"}, status_code=404)

        cur_iss = conn.execute(
            text("SELECT * FROM sup_mreport_issues WHERE id = :i"),
            {"i": int(issue_id)},
        ).mappings().first()
        eff_sf = sf_in if sf_in is not None else str((cur_iss or {}).get("stats_from") or "")
        eff_st = st_in if st_in is not None else str((cur_iss or {}).get("stats_to") or "")
        eff_dl = dl_in if dl_in is not None else str((cur_iss or {}).get("submit_deadline") or "")

        if eff_sf and eff_st and eff_sf > eff_st:
            return JSONResponse({"error": "实绩统计起日不能晚于统计止日"}, status_code=400)

        conn.execute(
            text(
                "UPDATE sup_mreport_issues"
                " SET stats_from = :sf, stats_to = :st, submit_deadline = :dl"
                " WHERE id = :i"
            ),
            {
                "sf": eff_sf or None,
                "st": eff_st or None,
                "dl": eff_dl or None,
                "i": int(issue_id),
            },
        )

    countdown_hours, is_past_deadline = _compute_deadline_countdown(eff_dl)
    return {
        "ok": True,
        "issue_id": int(issue_id),
        "period_type": pt,
        "period": norm_key,
        "stats_from": eff_sf,
        "stats_to": eff_st,
        "submit_deadline": eff_dl,
        "countdown_hours": countdown_hours,
        "is_past_deadline": is_past_deadline,
    }


def sup_mreport_fulfillment_check(request: Request):
    """P2-1 查询跨期计划兑现核查对比结果（上一周期工作计划与在途重点工作 vs 本期实际进展）。"""
    _, err = _require_inspector_read(request)
    if err:
        return err
    pt, norm_key, p_err = _parse_period_from_query(request)
    if p_err or not norm_key:
        return p_err
    with engine.begin() as conn:
        ensure_v32_mreport_schema(conn)
        return build_period_fulfillment_check(conn, pt, norm_key)


_MASTER_PLACEHOLDER_STRIP_RE = re.compile(
    r"\[[^\]]*(?:分类|名称|占位|填写|示例|待补充|××|XX|此处|任务编号)[^\]]*\]"
    r"|【[^】]*(?:分类|名称|占位|填写|示例|待补充|××|XX|此处)[^】]*】"
)


def _clean_master_section_text(raw_text: str, code_to_display: dict[str, str]) -> str:
    txt = str(raw_text or "").strip()
    if not txt:
        return ""
    for raw_c, disp_c in code_to_display.items():
        if len(raw_c) >= 10 and raw_c in txt:
            txt = re.sub(re.escape(raw_c), disp_c, txt)
    txt = _MASTER_PLACEHOLDER_STRIP_RE.sub("", txt)
    txt = re.sub(r"[ \t]{2,}", " ", txt)
    txt = re.sub(r"\n{3,}", "\n\n", txt).strip()
    return txt


async def sup_mreport_master_ai_draft(request: Request):
    """P2-1 基于本期各部门已提交报告与全公司重点任务推进总表，调用大模型提炼四章《公司级综合总报告》（严格 Fail-Loud）。"""
    _, b_err = _require_browser(request)
    if b_err:
        return b_err
    actor, err = _require_inspector(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}

    raw_pt = body.get("period_type") or request.query_params.get("period_type")
    raw_period = (
        body.get("period")
        or body.get("month")
        or request.query_params.get("period")
        or request.query_params.get("month")
    )
    pt = normalize_period_type(raw_pt, raw_period)
    pk = str(raw_period or "").strip() or default_period_key(pt)
    norm_key, v_err = validate_period_key(pt, pk)
    if v_err or not norm_key:
        return JSONResponse({"error": v_err or "期次格式非法"}, status_code=400)

    rnames = _real_names_map()
    with engine.begin() as conn:
        ensure_v32_mreport_schema(conn)
        preview = build_period_merge_preview(conn, pt, norm_key, real_names=rnames)
        issue_id = preview["issue_id"]
        if not issue_id:
            return JSONResponse({"error": "期次记录不存在"}, status_code=404)

        rep_rows = conn.execute(
            text(
                "SELECT m.dept_id, m.status, m.sections, d.name AS dept_name"
                " FROM sup_mreports m"
                " JOIN departments d ON d.id = m.dept_id"
                " WHERE m.issue_id = :iid AND d.enabled = true"
                " AND m.status IN ('submitted', 'merged')"
                " ORDER BY m.dept_id"
            ),
            {"iid": int(issue_id)},
        ).mappings().all()

    if not rep_rows and preview["total_task_count"] == 0:
        return JSONResponse(
            {"error": "当前期次尚无已提交的部门报告或重点工作数据，请待部门提交后再提炼公司总报告"},
            status_code=409,
        )

    dept_reports_ctx = [
        {
            "department": str(r["dept_name"]),
            "status": str(r["status"]),
            "sections": _jload_dict(r.get("sections")),
        }
        for r in rep_rows
    ]
    all_rows = [*preview["annual_rows"], *preview["meeting_rows"]]
    code_to_display = {
        str(r["code"]): str(r["display_code"])
        for r in all_rows
        if r.get("code") and r.get("display_code")
    }
    tasks_ctx = [
        {
            "display_code": r["display_code"],
            "group_kind": r["group_kind"],
            "classify": r["classify_label"],
            "title": r["title"],
            "resp_dept": r["resp_dept_label"],
            "coop_dept": r["coop_dept_label"],
            "deadline": r["deadline"],
            "progress": r["effective_progress"],
        }
        for r in all_rows
    ]

    org_title = get_org_name()
    period_word = "周度" if pt == "weekly" else "月度"
    prompt_ctx = {
        "organization": org_title,
        "period_type": pt,
        "period": norm_key,
        "period_label": preview["period_label"],
        "summary_stats": preview["summary"],
        "submitted_department_reports": dept_reports_ctx,
        "company_tasks": tasks_ctx,
    }
    sys_prompt = (
        f"你是{org_title}综合督办{period_word}总报告统稿专家。请严格基于各部门已报送汇报与全公司重点任务台账实绩，"
        f"提炼生成全公司级四章综合总报告正文：\n"
        "1. 「一、本期总体完成情况」：精准概括全公司重点工作总项数、部门报送覆盖面与整体推进态势（末句可注明详见附表）；\n"
        "2. 「二、重点亮点工作成效」：按业务板块（可使用 `（一）...` 或 `1.××方面`）提炼各部门最具代表性的实质成效与量化节点；\n"
        "3. 「三、存在问题与滞后风险」：如实归纳跨部门协同堵点、延期风险或未报送预警，若无明显问题直接填「无。」；\n"
        "4. 「四、下期重点工作安排」：统筹提炼下一周期全公司重点攻坚方向与督办要求；\n"
        "5. 严禁编造输入数据之外的虚假事实或数字，严禁输出任何方括号占位符（如 `[××]`），严禁裸露 12 位内部随机编号。\n"
        f"严格只返回合法 JSON 对象，键名必须完全匹配：{json.dumps(MASTER_MREPORT_SECTION_TITLES, ensure_ascii=False)}。"
    )

    try:
        parsed = await asyncio.to_thread(
            call_gateway_json,
            sys_prompt,
            json.dumps(prompt_ctx, ensure_ascii=False),
            expect_type=dict,
        )
    except LLMServiceError as exc:
        return JSONResponse(
            {"error": exc.message, "retryable": True},
            status_code=exc.status_code,
        )

    if isinstance(parsed.get("master_sections"), dict):
        parsed = parsed["master_sections"]
    elif isinstance(parsed.get("sections"), dict):
        parsed = parsed["sections"]

    norm_secs = normalize_master_sections(parsed)
    for k in list(norm_secs.keys()):
        norm_secs[k] = _clean_master_section_text(norm_secs[k], code_to_display)

    if not any(norm_secs.values()):
        return JSONResponse(
            {"error": "大模型未返回有效的公司总报告章节内容，请点击重试。", "retryable": True},
            status_code=422,
        )
    if not norm_secs[MASTER_MREPORT_SECTION_TITLES[2]]:
        norm_secs[MASTER_MREPORT_SECTION_TITLES[2]] = "无。"

    with engine.begin() as conn:
        ensure_v32_mreport_schema(conn)
        conn.execute(
            text("UPDATE sup_mreport_issues SET master_sections = :ms WHERE id = :i"),
            {"ms": json.dumps(norm_secs, ensure_ascii=False), "i": int(issue_id)},
        )

    return {
        "ok": True,
        "issue_id": int(issue_id),
        "period_type": pt,
        "period": norm_key,
        "master_sections": norm_secs,
        "updated_by": actor,
    }


async def sup_mreport_master_sections_save(request: Request):
    """P2-1 保存督办专责在线编辑后的《公司级综合总报告》四章正文草稿。"""
    _, b_err = _require_browser(request)
    if b_err:
        return b_err
    actor, err = _require_inspector(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "请求体须为合法 JSON"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "请求体格式非法"}, status_code=400)

    raw_pt = body.get("period_type") or request.query_params.get("period_type")
    raw_period = (
        body.get("period")
        or body.get("month")
        or request.query_params.get("period")
        or request.query_params.get("month")
    )
    pt = normalize_period_type(raw_pt, raw_period)
    pk = str(raw_period or "").strip() or default_period_key(pt)
    norm_key, v_err = validate_period_key(pt, pk)
    if v_err or not norm_key:
        return JSONResponse({"error": v_err or "期次格式非法"}, status_code=400)

    raw_secs = body.get("master_sections") if "master_sections" in body else body.get("sections")
    if not isinstance(raw_secs, dict):
        return JSONResponse({"error": "master_sections 字段须为对象"}, status_code=400)

    norm_secs = normalize_master_sections(raw_secs)
    with engine.begin() as conn:
        ensure_v32_mreport_schema(conn)
        issue_id = ensure_period_mreports(conn, pt, norm_key, actor=actor)
        if not issue_id:
            return JSONResponse({"error": "期次记录不存在"}, status_code=404)
        conn.execute(
            text("UPDATE sup_mreport_issues SET master_sections = :ms WHERE id = :i"),
            {"ms": json.dumps(norm_secs, ensure_ascii=False), "i": int(issue_id)},
        )

    return {
        "ok": True,
        "issue_id": int(issue_id),
        "period_type": pt,
        "period": norm_key,
        "master_sections": norm_secs,
        "updated_by": actor,
    }


def sup_mreport_export_master_docx(request: Request):
    """P2-1 导出标准公文双节版式《公司级综合总报告.docx》（竖版 A4 四章综合正文 + 横版 A4 五列合并总表）。"""
    _, err = _require_inspector_read(request)
    if err:
        return err
    pt, norm_key, p_err = _parse_period_from_query(request)
    if p_err or not norm_key:
        return p_err

    rnames = _real_names_map()
    org_nm = get_org_name()
    with engine.begin() as conn:
        ensure_v32_mreport_schema(conn)
        preview = build_period_merge_preview(conn, pt, norm_key, real_names=rnames)
        master_secs = preview.get("master_sections") or {}
        if not any(str(v or "").strip() for v in master_secs.values()):
            rep_rows = conn.execute(
                text(
                    "SELECT m.sections, d.name AS dept_name"
                    " FROM sup_mreports m"
                    " JOIN departments d ON d.id = m.dept_id"
                    " WHERE m.issue_id = :iid AND d.enabled = true"
                    " AND m.status IN ('submitted', 'merged')"
                    " ORDER BY m.dept_id"
                ),
                {"iid": int(preview["issue_id"] or 0)},
            ).mappings().all()
            dept_reps = [
                {"dept_name": str(r["dept_name"]), "sections": _jload_dict(r.get("sections"))}
                for r in rep_rows
            ]
            master_secs = build_baseline_master_sections(preview, dept_reps)

    doc_title = "周度工作综合总报告" if pt == "weekly" else "月度工作综合总报告"
    docx_bytes = export_master_mreport_docx(
        doc_title,
        master_secs,
        annual_rows=preview["annual_rows"],
        meeting_rows=preview["meeting_rows"],
        org_name=org_nm,
        period_subtitle=preview["doc_subtitle"],
        period_type=pt,
    )

    safe_doc_name = sanitize_filename(
        f"{preview['period_label']}公司综合总报告.docx",
        fallback=f"master-mreport-{norm_key}.docx",
    )
    cn_name = urllib.parse.quote(safe_doc_name)
    return Response(
        docx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={
            "content-disposition": f"attachment; filename=master-mreport-{norm_key}.docx; filename*=UTF-8''{cn_name}"
        },
    )
