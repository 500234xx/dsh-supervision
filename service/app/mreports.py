"""督办 2.5 双周期（月报+周报）自动幂等就绪、1:1 国企公文四章正文与标准五列合并附表协同工具。"""

import calendar as _cal
import datetime
import json
import re

import sqlalchemy as sa
from fastapi import Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import text

from app.auth_org import (
    _identify,
    _is_admin,
    _is_inspector,
    _is_principal,
    _is_sup_admin,
    _my_dept_roles,
    _my_leader_depts,
    _my_supervisor_depts,
    _real_names_map,
    _require_browser,
    _require_inspector,
    _require_inspector_or_admin,
    _require_user,
    _user_member_depts,
)
from app.db import (
    _jload_dict,
    _jload_list,
    _now_iso,
    engine,
    format_display_code,
    today_cn,
)
from app.tasks_flow import shorten_dept_name

_OFFICIAL_5COL_HEADERS = [
    "Ⅰ级分类",
    "Ⅱ级分类",
    "任务内容",
    "牵头部门（中心）",
    "工作进展",
]

_MR_DEFAULT_MONTHLY_TEMPLATE = {
    "sections": [
        "上月工作开展情况",
        "本月工作计划",
        "工作提醒",
        "存在问题及建议",
    ],
    "tables": [
        {
            "name": "年度重点工作开展情况表",
            "role_kind": "resp",
            "layout": "official_5col",
            "columns": list(_OFFICIAL_5COL_HEADERS),
        },
        {
            "name": "配合重点工作开展情况表",
            "role_kind": "coop",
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
            "name": "重点工作开展情况表",
            "role_kind": "resp",
            "layout": "official_5col",
            "columns": list(_OFFICIAL_5COL_HEADERS),
        },
        {
            "name": "配合重点工作开展情况表",
            "role_kind": "coop",
            "layout": "official_5col",
            "columns": list(_OFFICIAL_5COL_HEADERS),
        },
    ],
}

# 向后兼容别名
_MR_DEFAULT_TEMPLATE = _MR_DEFAULT_MONTHLY_TEMPLATE

_LINE_STATUS_ZH = {
    "pending_assign": "待指派",
    "pending_plan": "待填方案",
    "pending_accept": "方案审批中",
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


def _mr_template_cfg(
    conn, template_id: int | None, period_type: str = "monthly"
) -> dict:
    fallback = _default_tpl_for_period_type(period_type)
    if template_id and sa.inspect(conn).has_table("sup_mreport_templates"):
        row = conn.execute(
            text("SELECT config FROM sup_mreport_templates WHERE id = :i"),
            {"i": template_id},
        ).mappings().first()
        if row:
            loaded = _jload_dict(row["config"])
            if loaded:
                return loaded
    return fallback


def _ensure_default_templates_in_tx(conn) -> None:
    insp = sa.inspect(conn)
    if not insp.has_table("sup_mreport_templates"):
        return
    tpl_cols = {c["name"] for c in insp.get_columns("sup_mreport_templates")}
    rows = conn.execute(
        text("SELECT * FROM sup_mreport_templates ORDER BY id")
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


def _classify_branch_group_kind(category_name: str, raw_l1: str) -> str:
    cat_nm = str(category_name or "").strip()
    l1 = str(raw_l1 or "").strip()
    if cat_nm in ("年度目标任务", "“1388”“235”落地举措", '"1388""235"落地举措'):
        return "annual"
    if (
        cat_nm not in ("周月会部署任务", "领导指示批示任务")
        and l1
        and l1 != "综合重点工作"
    ):
        return "annual"
    return "meeting"


def get_dept_mreport_branches(
    conn,
    dept_id: int,
    month: str = "",
    *,
    period_type: str | None = None,
) -> list[dict]:
    """按固定任务编号（code）拉取本部门全部主办与配合支线（含未纳入驾驶舱统计的一般任务，兼容月报与周报窗口）。"""
    pt = normalize_period_type(period_type, month)
    meta = format_period_meta(pt, month) if month else None

    sql = (
        "SELECT d.kind AS line_kind, d.line_status, d.standard AS line_standard,"
        " d.deadline AS line_deadline, d.progress_pct AS line_pct,"
        " d.progress_note AS line_note, d.report_status AS line_rep_status,"
        " t.*, c.name AS category_name"
        " FROM sup_task_depts d"
        " JOIN sup_tasks t ON t.id = d.task_id"
        " JOIN sup_categories c ON c.id = t.category_id"
        " WHERE d.dept_id = :d"
    )
    params: dict = {"d": dept_id}
    if month and pt == "weekly" and meta and meta["start_date"]:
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
    if sa.inspect(conn).has_table("departments"):
        for rr in conn.execute(
            text(
                "SELECT l.task_id, dp.name FROM sup_task_depts l"
                " JOIN departments dp ON dp.id = l.dept_id"
                " WHERE l.kind = 'resp' ORDER BY l.id"
            )
        ).all():
            resp_dept_names.setdefault(rr.task_id, []).append(rr.name)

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
        group_kind = _classify_branch_group_kind(r["category_name"], raw_l1)
        resp_full_list = resp_dept_names.get(r["id"]) or []
        resp_short_list = [shorten_dept_name(nm) for nm in resp_full_list if nm]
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
                "resp_dept_label": "、".join(resp_full_list),
                "resp_short_label": "、".join(resp_short_list),
                "deadline": r["line_deadline"] or r.get("deadline") or "",
                "progress_note": note,
                "progress_pct": pct,
                "status_label": st,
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
) -> list[dict]:
    """按唯一不可变 _code 生成官方五列合并附表（彻底去掉裸露的「任务编号」列，保留已保存行内编辑）。"""
    pt = normalize_period_type(period_type, month)
    branches = get_dept_mreport_branches(conn, dept_id, month, period_type=pt)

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

    default_tpl = _default_tpl_for_period_type(pt)
    tpl_tables = cfg.get("tables") or default_tpl["tables"]
    meeting_col1_label = (
        "本周周例会及临时工作" if pt == "weekly" else "上月月度会及临时工作"
    )

    out = []
    for tb in tpl_tables:
        raw_name = str(tb.get("name") or "").strip()
        rk = tb.get("role_kind") or tb.get("kind")
        if rk not in ("resp", "coop"):
            rk = "coop" if "配合" in raw_name else "resp"

        if rk == "coop":
            t_name = "配合重点工作开展情况表"
        else:
            t_name = "重点工作开展情况表" if pt == "weekly" else "年度重点工作开展情况表"
            if raw_name and raw_name not in (
                "一、本部门主办重点工作开展情况表",
                "年度重点工作开展情况表",
                "重点工作开展情况表",
            ):
                t_name = raw_name

        cats_filter = tb.get("categories") or []
        matched = [
            b
            for b in branches
            if b["line_kind"] == rk
            and (not cats_filter or b["category_id"] in cats_filter)
        ]

        annual_items = sorted(
            [b for b in matched if b["group_kind"] == "annual"],
            key=lambda x: (
                x["raw_l1"] or x["category_name"],
                x["raw_l2"] or x["category_name"],
                x["task_id"],
            ),
        )
        meeting_items = sorted(
            [b for b in matched if b["group_kind"] == "meeting"],
            key=lambda x: x["task_id"],
        )

        rows: list[dict] = []
        ordered_with_cols: list[tuple[dict, str, str]] = [
            (
                b,
                b["raw_l1"] or b["category_name"],
                b["raw_l2"] or b["category_name"],
            )
            for b in annual_items
        ] + [
            (b, meeting_col1_label, str(seq_i))
            for seq_i, b in enumerate(meeting_items, start=1)
        ]

        for b, col1, col2 in ordered_with_cols:
            saved_row = (
                prev_rows_by_code.get((rk, b["code"]))
                or prev_rows_by_disp.get((rk, b["display_code"]))
                or {}
            )
            saved_title = str(
                saved_row.get("col3") or saved_row.get("任务内容") or ""
            ).strip()
            # 仅当用户显式改过 col3（且非旧标题滞后）时优先，默认同步最新任务内容除非 saved_row 明确有 col3
            col3 = str(saved_row.get("col3") or "").strip() or b["title"] or saved_title

            default_col4 = b["resp_short_label"] or shorten_dept_name(dept_name)
            col4 = (
                str(saved_row.get("col4") or saved_row.get("牵头部门（中心）") or "").strip()
                or default_col4
            )

            saved_prog = str(
                saved_row.get("col5")
                or saved_row.get("工作进展")
                or saved_row.get("配合进展")
                or ""
            ).strip()
            prog_txt = saved_prog or b["progress_note"]
            if not saved_prog:
                if (
                    b["progress_pct"] is not None
                    and prog_txt
                    and f"{int(b['progress_pct'])}%" not in prog_txt
                ):
                    prog_txt = f"{prog_txt}（{int(b['progress_pct'])}%）"
                elif b["progress_pct"] is not None and not prog_txt:
                    prog_txt = f"形象进度 {int(b['progress_pct'])}%"
            col5 = prog_txt

            rows.append(
                {
                    "_code": b["code"],
                    "display_code": b["display_code"],
                    "task_id": b["task_id"],
                    "group_kind": b["group_kind"],
                    "status_label": b["status_label"],
                    "col1": col1,
                    "col2": col2,
                    "col3": col3,
                    "col4": col4,
                    "col5": col5,
                    "Ⅰ级分类": col1,
                    "Ⅱ级分类": col2,
                    "任务内容": col3,
                    "牵头部门（中心）": col4,
                    "工作进展": col5,
                }
            )

        out.append(
            {
                "name": t_name,
                "role_kind": rk,
                "kind": rk,
                "layout": "official_5col",
                "columns": list(_OFFICIAL_5COL_HEADERS),
                "group_cols": ["Ⅰ级分类", "Ⅱ级分类"],
                "rows": rows,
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
    conn, dept_id: int, month: str, *, period_type: str | None = None
) -> str:
    """平台直算第一章统计导语：
    - 若本部门本期关联任务数为 0，严格返回空串 ""（严禁输出 0 项冗余导语或占位符）；
    - 对有任务部门，贴合国企公文真实口径分条统计会议/临时部署与年度重点工作（及配合事项），末句落（详见附表）。
    """
    pt = normalize_period_type(period_type, month)
    branches = get_dept_mreport_branches(conn, dept_id, month, period_type=pt)
    if not branches:
        return ""

    resp = [b for b in branches if b["line_kind"] == "resp"]
    coop = [b for b in branches if b["line_kind"] == "coop"]
    meeting_resp = [b for b in resp if b["group_kind"] == "meeting"]
    annual_resp = [b for b in resp if b["group_kind"] == "annual"]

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
    if coop:
        clauses.append(
            f"参与跨部门配合重点工作{len(coop)}项，{_fmt_status_breakdown(coop)}。"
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
    r"|(?:上月月度会|本周周例会|本部门承担公司年度重点工作|参与跨部门配合重点工作)[^。\n]*。（?:详见附表）\n*"
    r"|本期本部门共承担主办重点任务\d+项[^。]*。\n*"
    r"|上月月度会布置\d+项[^。]*。\n*"
    r")"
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
) -> int | None:
    """自动幂等确保指定 (period_type, period_key) 下期次记录与所有启用部门草稿行完整就绪。"""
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
    else:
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

    cfg = _mr_template_cfg(conn, eff_tpl_id, period_type=pt)
    dept_cols = {c["name"] for c in insp.get_columns("departments")}
    order_sql = "ORDER BY sort_no, id" if "sort_no" in dept_cols else "ORDER BY id"
    depts = conn.execute(
        text(f"SELECT id, name FROM departments WHERE enabled = true {order_sql}")
    ).mappings().all()

    have_depts = set(
        conn.execute(
            text("SELECT dept_id FROM sup_mreports WHERE issue_id = :i"),
            {"i": issue_id},
        )
        .scalars()
        .all()
    )
    mr_cols = {c["name"] for c in insp.get_columns("sup_mreports")}
    default_secs = _default_tpl_for_period_type(pt)["sections"]
    secs_list = cfg.get("sections") or default_secs

    for d in depts:
        if d["id"] in have_depts:
            continue
        tables = _mr_fill_tables(
            conn, cfg, d["id"], norm_key, d["name"], period_type=pt
        )
        sections = {s: "" for s in secs_list}
        stats = _mr_stats_sentence(conn, d["id"], norm_key, period_type=pt)
        if secs_list and stats:
            sections[secs_list[0]] = stats

        m_ins_cols = ["issue_id", "dept_id", "status"]
        m_params: dict = {"issue_id": issue_id, "dept_id": d["id"], "status": "draft"}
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


def _mr_editable(request: Request, mr) -> str | None:
    name, _ = _identify(request)
    if not name:
        return None
    if _is_inspector(name) or _is_sup_admin(name) or _is_admin(name):
        return name
    if (
        mr["dept_id"] in _my_dept_roles(name)
        or mr["dept_id"] in _user_member_depts(name)
        or mr["dept_id"] in _my_supervisor_depts(name)
    ):
        return name
    return None


def sup_mreport_templates(request: Request):
    _, err = _require_user(request)
    if err:
        return err
    want_pt = (request.query_params.get("period_type") or "").strip().lower()
    with engine.begin() as conn:
        _ensure_default_templates_in_tx(conn)
        rows = conn.execute(
            text("SELECT * FROM sup_mreport_templates ORDER BY id")
        ).mappings().all()

    items = []
    for r in rows:
        pt = str(
            r.get("period_type")
            or ("weekly" if "周报" in str(r.get("name") or "") else "monthly")
        )
        if want_pt in ("monthly", "weekly") and pt != want_pt:
            continue
        items.append(
            {
                **dict(r),
                "period_type": pt,
                "config": _jload_dict(r["config"]),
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


async def sup_mreport_template_create(request: Request):
    actor, err = _require_inspector_or_admin(request)
    if err:
        return err
    body = await request.json()
    bad = _mr_cfg_err(body.get("config"))
    if bad:
        return JSONResponse({"error": bad}, status_code=400)
    tname = str(body.get("name") or "").strip()
    if not tname:
        return JSONResponse({"error": "模板名称不能为空"}, status_code=400)
    pt = normalize_period_type(body.get("period_type"))
    with engine.begin() as conn:
        tpl_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_mreport_templates")}
        cols = ["name", "config", "created_by", "created_at"]
        params: dict = {
            "name": tname,
            "config": json.dumps(body["config"], ensure_ascii=False),
            "created_by": actor,
            "created_at": _now_iso(),
        }
        if "period_type" in tpl_cols:
            cols.append("period_type")
            params["period_type"] = pt
        c_sql = ", ".join(cols)
        v_sql = ", ".join(f":{c}" for c in cols)
        tid = conn.execute(
            text(f"INSERT INTO sup_mreport_templates ({c_sql}) VALUES ({v_sql}) RETURNING id"),
            params,
        ).scalar()
    return {"ok": True, "id": tid, "period_type": pt}


async def sup_mreport_template_update(template_id: int, request: Request):
    _, err = _require_inspector_or_admin(request)
    if err:
        return err
    body = await request.json()
    sets, params = [], {"i": template_id}
    if "name" in body:
        tname = str(body.get("name") or "").strip()
        if not tname:
            return JSONResponse({"error": "模板名称不能为空"}, status_code=400)
        sets.append("name = :n")
        params["n"] = tname
    if "config" in body:
        bad = _mr_cfg_err(body.get("config"))
        if bad:
            return JSONResponse({"error": bad}, status_code=400)
        sets.append("config = :c")
        params["c"] = json.dumps(body["config"], ensure_ascii=False)
    if "enabled" in body:
        sets.append("enabled = :e")
        params["e"] = bool(body.get("enabled"))
    with engine.begin() as conn:
        tpl_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_mreport_templates")}
        if "period_type" in body and "period_type" in tpl_cols:
            sets.append("period_type = :pt")
            params["pt"] = normalize_period_type(body.get("period_type"))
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


async def sup_mreport_issue_create(request: Request):
    """兼容旧期次发起接口：内部统一调用幂等 ensure_period_mreports 补齐草稿。"""
    actor, err = _require_inspector(request)
    if err:
        return err
    body = await request.json()
    raw_period = str(body.get("period") or body.get("month") or "").strip()
    pt = normalize_period_type(body.get("period_type"), raw_period)
    if not raw_period:
        raw_period = default_period_key(pt)
    norm_key, v_err = validate_period_key(pt, raw_period)
    if v_err or not norm_key:
        return JSONResponse({"error": v_err or "期次格式非法"}, status_code=400)

    with engine.begin() as conn:
        issue_id = ensure_period_mreports(
            conn,
            pt,
            norm_key,
            actor=actor,
            template_id=body.get("template_id"),
        )
    return {"ok": True, "issue_id": issue_id, "period_type": pt, "period": norm_key}


def _mr_visible_scope(name: str) -> tuple[bool, set[int]]:
    """统一计算用户对周月报的全盘可见性与归属/分管部门集合。"""
    my_depts = (
        _my_dept_roles(name)
        | _user_member_depts(name)
        | _my_leader_depts(name)
        | _my_supervisor_depts(name)
    )
    see_all = _is_inspector(name) or _is_principal(name) or _is_sup_admin(name) or _is_admin(name)
    return see_all, my_depts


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
    """查询指定周次或月份的各部门报告列表：读取时自动幂等就绪草稿，本人部门与有任务部门智能置顶。"""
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

    meta = format_period_meta(pt, norm_key)
    see_all, my_depts = _mr_visible_scope(name)

    with engine.begin() as conn:
        ensure_period_mreports(conn, pt, norm_key, actor="system")
        insp = sa.inspect(conn)
        iss_cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
        dept_cols = {c["name"] for c in insp.get_columns("departments")}
        sort_expr = "d.sort_no" if "sort_no" in dept_cols else "m.dept_id"

        pt_col = ", i.period_type" if "period_type" in iss_cols else ""
        sql = (
            f"SELECT m.*, i.month, i.template_id{pt_col}, d.name AS dept_name, {sort_expr} AS _dept_sort_no"
            " FROM sup_mreports m"
            " JOIN sup_mreport_issues i ON i.id = m.issue_id"
            " JOIN departments d ON d.id = m.dept_id"
        )
        where = ["d.enabled = true", "i.month = :m"]
        params: dict = {"m": norm_key}
        if "period_type" in iss_cols:
            where.append("i.period_type = :pt")
            params["pt"] = pt
        sql += " WHERE " + " AND ".join(where)
        sql += f" ORDER BY {sort_expr}, m.dept_id"
        rows = conn.execute(text(sql), params).mappings().all()

        items = []
        for r in rows:
            if not (see_all or r["dept_id"] in my_depts):
                continue
            branches = get_dept_mreport_branches(
                conn, r["dept_id"], norm_key, period_type=pt
            )
            resp_cnt = sum(1 for b in branches if b["line_kind"] == "resp")
            coop_cnt = sum(1 for b in branches if b["line_kind"] == "coop")
            task_cnt = resp_cnt + coop_cnt
            is_mine = bool(r["dept_id"] in my_depts)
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
                    "version": int(r.get("version") or 1),
                    "updated_by": r.get("updated_by") or "",
                    "updated_at": str(r.get("updated_at") or ""),
                    "reject_reason": r.get("reject_reason") or "",
                    "resp_count": resp_cnt,
                    "coop_count": coop_cnt,
                    "task_count": task_cnt,
                }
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
        "items": items,
    }


def sup_mreport_detail(report_id: int, request: Request):
    """查询单部门周月报详情（纯只读：绝不在 GET 中覆盖已存 tables，同时动态合并新增任务为五列公文附表）。"""
    name, err = _require_user(request)
    if err:
        return err
    with engine.connect() as conn:
        mr = conn.execute(
            text(
                "SELECT m.*, i.month, i.template_id,"
                + (
                    " i.period_type,"
                    if "period_type" in {c["name"] for c in sa.inspect(conn).get_columns("sup_mreport_issues")}
                    else ""
                )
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
        if not (see_all or mr["dept_id"] in my_depts):
            return JSONResponse({"error": "无权查看该部门报告"}, status_code=404)

        pt = normalize_period_type(mr.get("period_type"), mr["month"])
        meta = format_period_meta(pt, mr["month"])
        cfg = _mr_template_cfg(conn, mr.get("template_id"), period_type=pt)
        stored_tables = _jload_list(mr["tables"])
        if mr["status"] != "submitted":
            stored_tables = _mr_fill_tables(
                conn,
                cfg,
                mr["dept_id"],
                mr["month"],
                mr["dept_name"],
                prev_tables=stored_tables,
                period_type=pt,
            )
        branches_cnt = len(
            get_dept_mreport_branches(conn, mr["dept_id"], mr["month"], period_type=pt)
        )
        stats = _mr_stats_sentence(conn, mr["dept_id"], mr["month"], period_type=pt)
        default_secs = _default_tpl_for_period_type(pt)["sections"]
        secs_order = cfg.get("sections") or default_secs
        sections = _mr_guard_stats(
            _jload_dict(mr["sections"]), stats, secs_order[0] if secs_order else None
        )
    return {
        **dict(mr),
        "period_type": pt,
        "period": mr["month"],
        "period_label": meta["period_label"],
        "period_subtitle": meta["doc_subtitle"],
        "doc_title": meta["doc_title"],
        "doc_subtitle": meta["doc_subtitle"],
        "task_count": branches_cnt,
        "version": int(mr.get("version") or 1),
        "updated_by": mr.get("updated_by") or "",
        "updated_at": str(mr.get("updated_at") or ""),
        "reject_reason": mr.get("reject_reason") or "",
        "sections": sections,
        "tables": stored_tables,
        "section_order": secs_order,
        "stats": stats,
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
    pt_col = ", i.period_type" if "period_type" in iss_cols else ""
    return conn.execute(
        text(
            f"SELECT m.*, i.month, i.template_id{pt_col} FROM sup_mreports m"
            " JOIN sup_mreport_issues i ON i.id = m.issue_id WHERE m.id = :i"
        ),
        {"i": report_id},
    ).mappings().first()


async def sup_mreport_save(report_id: int, request: Request):
    """乐观并发保护协同直编：保存各章节正文与主配分表进展（支持 base_version 冲突检测）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    sections = body.get("sections")
    tables = body.get("tables")
    if not isinstance(sections, dict) or not isinstance(tables, list):
        return JSONResponse({"error": "sections 与 tables 格式非法"}, status_code=400)
    now_iso = _now_iso()
    with engine.begin() as conn:
        mr = _load_mreport_with_issue(conn, report_id)
        if not mr:
            return JSONResponse({"error": "报告不存在"}, status_code=404)
        if not _mr_editable(request, mr):
            return JSONResponse({"error": "无权编辑该部门报告"}, status_code=403)
        if mr["status"] == "submitted":
            return JSONResponse({"error": "已提交归档的报告不可直接修改（需专责退回后修改）"}, status_code=409)
        conflict_resp = _check_mr_base_version(mr, body.get("base_version"))
        if conflict_resp is not None:
            return conflict_resp

        pt = normalize_period_type(mr.get("period_type"), mr["month"])
        cfg = _mr_template_cfg(conn, mr.get("template_id"), period_type=pt)
        secs_order = cfg.get("sections") or _default_tpl_for_period_type(pt)["sections"]
        stats = _mr_stats_sentence(conn, mr["dept_id"], mr["month"], period_type=pt)
        guarded = _mr_guard_stats(
            sections, stats, secs_order[0] if secs_order else None
        )
        # 同步将行内 col5 / 工作进展互相同步回写，确保预览与导出完全一致
        for tb in tables:
            if isinstance(tb, dict):
                for row in tb.get("rows") or []:
                    if isinstance(row, dict):
                        c5 = str(row.get("col5") if "col5" in row else row.get("工作进展") or "")
                        if "col5" in row or "工作进展" in row:
                            row["col5"] = c5
                            row["工作进展"] = c5
                        if "col3" in row or "任务内容" in row:
                            c3 = str(row.get("col3") if "col3" in row else row.get("任务内容") or "")
                            row["col3"] = c3
                            row["任务内容"] = c3

        new_ver = int(mr.get("version") or 1) + 1
        ver_sets, ver_params = _mr_version_sets(conn, new_ver, actor, now_iso)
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
        conn.execute(text(f"UPDATE sup_mreports SET {', '.join(sets)} WHERE id = :i"), params)
    return {
        "ok": True,
        "version": new_ver,
        "updated_by": actor,
        "updated_at": now_iso,
        "sections": guarded,
        "stats": stats,
    }


async def sup_mreport_patch_sections(report_id: int, request: Request):
    """按章节增量更新报告正文（支持 base_version 乐观并发校验）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    patch_secs = body.get("sections")
    if not isinstance(patch_secs, dict):
        return JSONResponse({"error": "sections 必须为对象"}, status_code=400)
    now_iso = _now_iso()
    with engine.begin() as conn:
        mr = _load_mreport_with_issue(conn, report_id)
        if not mr:
            return JSONResponse({"error": "报告不存在"}, status_code=404)
        if not _mr_editable(request, mr):
            return JSONResponse({"error": "无权编辑该部门报告"}, status_code=403)
        if mr["status"] == "submitted":
            return JSONResponse({"error": "已提交归档的报告不可直接修改（需专责退回后修改）"}, status_code=409)
        conflict_resp = _check_mr_base_version(mr, body.get("base_version"))
        if conflict_resp is not None:
            return conflict_resp

        pt = normalize_period_type(mr.get("period_type"), mr["month"])
        cfg = _mr_template_cfg(conn, mr.get("template_id"), period_type=pt)
        secs_order = cfg.get("sections") or _default_tpl_for_period_type(pt)["sections"]
        stats = _mr_stats_sentence(conn, mr["dept_id"], mr["month"], period_type=pt)
        merged_secs = {**_jload_dict(mr["sections"]), **patch_secs}
        guarded = _mr_guard_stats(
            merged_secs, stats, secs_order[0] if secs_order else None
        )
        new_ver = int(mr.get("version") or 1) + 1
        ver_sets, ver_params = _mr_version_sets(conn, new_ver, actor, now_iso)
        sets = [
            "sections = :s",
            "urged_at = NULL",
            "status = CASE WHEN status = 'draft' THEN 'editing' ELSE status END",
        ]
        params: dict = {
            "s": json.dumps(guarded, ensure_ascii=False),
            "i": report_id,
            **ver_params,
        }
        if "tables" in body and isinstance(body["tables"], list):
            sets.append("tables = :t")
            params["t"] = json.dumps(body["tables"], ensure_ascii=False)
        sets.extend(ver_sets)
        conn.execute(text(f"UPDATE sup_mreports SET {', '.join(sets)} WHERE id = :i"), params)
    return {
        "ok": True,
        "version": new_ver,
        "updated_by": actor,
        "updated_at": now_iso,
        "sections": guarded,
        "stats": stats,
    }


async def sup_mreport_urge(report_id: int, request: Request):
    """督办专责催办单份未提交周月报。"""
    _, err = _require_inspector(request)
    if err:
        return err
    with engine.begin() as conn:
        mr = conn.execute(
            text("SELECT * FROM sup_mreports WHERE id = :i"), {"i": report_id}
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "报告不存在"}, status_code=404)
        if mr["status"] == "submitted":
            return JSONResponse({"error": "该部门报告已提交，无需催办"}, status_code=409)
        conn.execute(
            text("UPDATE sup_mreports SET urged_at = :now WHERE id = :i"),
            {"now": _now_iso(), "i": report_id},
        )
    return {"ok": True}


async def sup_mreport_urge_batch(request: Request):
    """督办专责一键催办某期全部未交部门（兼容 month 与 period_type + period）。"""
    _, err = _require_inspector(request)
    if err:
        return err
    body = await request.json()
    period_key = str((body or {}).get("period") or (body or {}).get("month") or "").strip()
    raw_pt = (body or {}).get("period_type")
    now_iso = _now_iso()
    with engine.begin() as conn:
        insp = sa.inspect(conn)
        has_depts = insp.has_table("departments")
        iss_cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
        dept_clause = (
            " AND dept_id IN (SELECT id FROM departments WHERE enabled = true)"
            if has_depts
            else ""
        )
        if period_key:
            pt = normalize_period_type(raw_pt, period_key)
            if "period_type" in iss_cols:
                res = conn.execute(
                    text(
                        "UPDATE sup_mreports SET urged_at = :now"
                        " WHERE issue_id IN (SELECT id FROM sup_mreport_issues WHERE month = :m AND period_type = :pt)"
                        f" AND status != 'submitted'{dept_clause}"
                    ),
                    {"now": now_iso, "m": period_key, "pt": pt},
                )
            else:
                res = conn.execute(
                    text(
                        "UPDATE sup_mreports SET urged_at = :now"
                        " WHERE issue_id IN (SELECT id FROM sup_mreport_issues WHERE month = :m)"
                        f" AND status != 'submitted'{dept_clause}"
                    ),
                    {"now": now_iso, "m": period_key},
                )
        else:
            res = conn.execute(
                text(
                    "UPDATE sup_mreports SET urged_at = :now"
                    f" WHERE status != 'submitted'{dept_clause}"
                ),
                {"now": now_iso},
            )
    cnt = int(res.rowcount or 0)
    return {"ok": True, "urged_count": cnt, "urged": cnt}


def _execute_mr_reject(conn, report_id: int, mr, actor: str, reason: str) -> dict:
    now_iso = _now_iso()
    new_ver = int(mr.get("version") or 1) + 1
    ver_sets, ver_params = _mr_version_sets(
        conn, new_ver, actor, now_iso, reject_reason=reason
    )
    sets = ["status = 'rejected'", "submitted_at = NULL", *ver_sets]
    params: dict = {"i": report_id, **ver_params}
    conn.execute(text(f"UPDATE sup_mreports SET {', '.join(sets)} WHERE id = :i"), params)
    return {"ok": True, "status": "rejected", "reject_reason": reason, "version": new_ver}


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
    """部门负责人、部门管理员或督办专责确认提交周月报；督办专责可退回重编。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    action = str(body.get("action") or "submit").strip()
    with engine.begin() as conn:
        mr = conn.execute(
            text("SELECT * FROM sup_mreports WHERE id = :i"), {"i": report_id}
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "报告不存在"}, status_code=404)
        if action == "reject":
            if not _is_inspector(actor):
                return JSONResponse({"error": "仅督办专责可退回报告"}, status_code=403)
            reason = str(body.get("comment") or body.get("reason") or "").strip()
            if not reason:
                return JSONResponse({"error": "退回报告必须填写退回原因", "code": "bad_request"}, status_code=400)
            return _execute_mr_reject(conn, report_id, mr, actor, reason)
        allowed_dept_submitter = bool(
            conn.execute(
                text(
                    "SELECT 1 FROM dept_roles"
                    " WHERE dept_id = :d AND role IN ('head', 'admin') AND username = :u LIMIT 1"
                ),
                {"d": mr["dept_id"], "u": actor},
            ).first()
        )
        if not (
            allowed_dept_submitter
            or _is_inspector(actor)
            or _is_sup_admin(actor)
            or _is_admin(actor)
        ):
            return JSONResponse({"error": "仅本部门负责人、部门管理员或督办专责可确认提交报告"}, status_code=403)
        now_iso = _now_iso()
        new_ver = int(mr.get("version") or 1) + 1
        ver_sets, ver_params = _mr_version_sets(
            conn, new_ver, actor, now_iso, clear_reject=True
        )
        sets = [
            "status = 'submitted'",
            "urged_at = NULL",
            "submitted_by = :u",
            "submitted_at = :now",
            *ver_sets,
        ]
        params: dict = {"u": actor, "now": now_iso, "i": report_id, **ver_params}
        conn.execute(text(f"UPDATE sup_mreports SET {', '.join(sets)} WHERE id = :i"), params)
    return {"ok": True}


def sup_mreport_export(report_id: int, request: Request):
    """一键导出 1:1 国企标准公文双节版式 Word（竖版 A4 四章正文 + 横版 A4 五列合并附表）。"""
    name, err = _require_user(request)
    if err:
        return err
    with engine.connect() as conn:
        iss_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_mreport_issues")}
        pt_col = ", i.period_type" if "period_type" in iss_cols else ""
        mr = conn.execute(
            text(
                f"SELECT m.*, i.month, i.template_id{pt_col}, d.name AS dept_name"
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
        if not (see_all or mr["dept_id"] in my_depts):
            return JSONResponse({"error": "无权导出该部门报告"}, status_code=404)

        pt = normalize_period_type(mr.get("period_type"), mr["month"])
        meta = format_period_meta(pt, mr["month"])
        cfg = _mr_template_cfg(conn, mr.get("template_id"), period_type=pt)
        secs_order = cfg.get("sections") or _default_tpl_for_period_type(pt)["sections"]
        raw_secs = _jload_dict(mr["sections"])
        tables = _jload_list(mr["tables"])
        if mr["status"] != "submitted":
            tables = _mr_fill_tables(
                conn,
                cfg,
                mr["dept_id"],
                mr["month"],
                mr["dept_name"],
                prev_tables=tables,
                period_type=pt,
            )
            stats = _mr_stats_sentence(conn, mr["dept_id"], mr["month"], period_type=pt)
            raw_secs = _mr_guard_stats(
                raw_secs, stats, secs_order[0] if secs_order else None
            )
        sections = {s: raw_secs.get(s, "") for s in secs_order}

    from app.xexport import export_mreport_docx

    data = export_mreport_docx(
        meta["doc_title"],
        sections,
        tables,
        dept_name=mr["dept_name"],
        period_subtitle=meta["doc_subtitle"],
        period_type=pt,
    )
    prefix = "wreport" if pt == "weekly" else "mreport"
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"content-disposition": f"attachment; filename={prefix}-{mr['month']}-{report_id}.docx"},
    )
