"""督办 2.0 原位 AI 智能辅助接口（严守 Fail-Loud 零兜底铁律）。

包含：
1. 1.1 会议纪要 / 批示件 / 台账 AI 抽取（6 条硬规则，去噪全文输入，零截断，零假兜底）；
2. 2.1 周期进展填报原位 AI 起草（零模板拼凑兜底）；
3. 周月报按 Ⅰ、Ⅱ、Ⅲ级分类与主配分章 AI 自动归集生成正文（零模板兜底）。
"""

import asyncio
import json
import re

import sqlalchemy as sa
from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.auth_org import (
    _is_inspector,
    _org_map,
    _platform_directory,
    _require_browser,
    _require_inspector,
    _user_member_depts,
)
from app.categories import get_category_row, get_l1_l2_dict_rows
from app.db import _jload_list, _now_iso, _safe_date, engine, format_display_code, today_cn
from app.llm import LLMServiceError, call_gateway_json
from app.task_actions import current_natural_period
from app.mreports import (
    _default_tpl_for_period_type,
    _mr_editable,
    _mr_guard_stats,
    _mr_stats_sentence,
    _mr_template_cfg,
    _mr_version_sets,
    format_period_meta,
    get_dept_mreport_branches,
    normalize_period_type,
)
from app.tasks_flow import (
    DEPT_ABBREV_MAP,
    _get_import,
    resolve_dept_names,
)


def _dept_aliases_for_id(org_depts: list[dict]) -> dict[int, set[str]]:
    """收集每个部门的全部合法名称与简称（用于校验原文是否真实点名该部门）。"""
    aliases: dict[int, set[str]] = {}
    by_isc: dict[str, int] = {}
    by_name: dict[str, int] = {}
    for d in org_depts:
        did = d["id"]
        nm = (d.get("name") or "").strip()
        if nm:
            aliases.setdefault(did, set()).add(nm)
            by_name[nm] = did
        io = (d.get("isc_org_id") or "").strip()
        if io:
            by_isc[io] = did

    pdir = _platform_directory() or {}
    for o in pdir.get("orgs") or []:
        oid = (o.get("bizorg_id") or "").strip()
        short = (o.get("short_name") or "").strip()
        if oid in by_isc and short:
            aliases.setdefault(by_isc[oid], set()).add(short)

    for abbr, full_nm in DEPT_ABBREV_MAP.items():
        if full_nm in by_name:
            aliases.setdefault(by_name[full_nm], set()).add(abbr)
    return aliases


def _filter_explicit_depts_in_text(
    dept_ids: list[int], source_text: str, aliases_by_id: dict[int, set[str]]
) -> list[int]:
    """硬规则 4 二次护栏：仅原文明确写出部门全称/简称（或写明「各部门/各中心」）才保留，杜绝模型脑补。"""
    if not dept_ids or not source_text:
        return []
    if any(kw in source_text for kw in ("各部门", "各中心", "全体部门")):
        return dept_ids
    kept = []
    for did in dept_ids:
        names = aliases_by_id.get(did, set())
        if any(nm and nm in source_text for nm in names):
            kept.append(did)
    return kept


async def sup_import_ai_extract(import_id: int, request: Request):
    """1.1 AI 智能提取候选任务（严格执行 6 条硬规则 + Fail-Loud 零兜底）。"""
    actor, err = _require_inspector(request)
    if err:
        return err

    with engine.connect() as conn:
        r = _get_import(conn, import_id, actor)
        if not r:
            return JSONResponse({"error": "导入批次不存在"}, status_code=404)
        if r["status"] not in ("pending", "candidates"):
            return JSONResponse(
                {"error": f"当前导入批次已处理（{r['status']}），不可重复抽取发布"},
                status_code=409,
            )
        cat = get_category_row(conn, r["category_id"])
        dict_rows = get_l1_l2_dict_rows(conn)

    org = _org_map()
    enabled_depts = [d for d in org["departments"] if d.get("enabled", True)]
    dept_names = [d["name"] for d in enabled_depts]
    aliases_by_id = _dept_aliases_for_id(enabled_depts)
    dept_hint_list = [
        {
            "name": d["name"],
            "aliases": sorted(aliases_by_id.get(d["id"], {d["name"]}) - {d["name"]}),
        }
        for d in enabled_depts
    ]

    dict_tree: dict[str, list[str]] = {}
    for dr in dict_rows:
        dict_tree.setdefault(dr["l1_name"], [])
        if dr["l2_name"] not in dict_tree[dr["l1_name"]]:
            dict_tree[dr["l1_name"]].append(dr["l2_name"])

    norm = json.loads(r["normalized"] or "{}")
    is_doc = isinstance(norm, dict) and norm.get("kind") == "doc"
    full_source_content = norm.get("text") or "" if is_doc else norm
    source_plain_text = (
        full_source_content
        if isinstance(full_source_content, str)
        else json.dumps(full_source_content, ensure_ascii=False)
    )

    system_prompt = (
        "你是国网信通公司重点工作督办立项智能抽取专家。请严格遵循以下 6 条硬规则从给定全文或表格数据中提取工作任务：\n"
        "1. 【任务内容拆分】：按语义精准拆分为独立、原子的单条工作事项（title），彻底过滤公文标题、会议时间地点、主持人、参会人员名单及套话背景；\n"
        "2. 【Ⅰ级与Ⅱ级分类】：优先从给定的 standard_l1_l2_dict 标准词库中匹配最贴切的 l1_name（Ⅰ级分类）和 l2_name（Ⅱ级分类）；若标准词库实在无相似项，请根据事项语义直接生成简练准确的 4~6 字新分类名；\n"
        "3. 【Ⅲ级分类固定留空】：l3_name 必须始终返回空字符串 \"\"，留交督办专责人工填写；\n"
        "4. 【责任部门与配合部门】：resp_dept_names（责任/牵头/主办部门）和 coop_dept_names（配合/协办部门）均为字符串数组。仅当原文明确点名某部门（含简称，如技发部→技术发展部、安监部→安全监察部、综合部→综合管理部、平台中心→数字平台架构中心、通信中心/运检中心→通信建设运维中心等）时才填入对应的标准部门全称；原文未明确点名的必须返回空数组 []，严禁猜测或填充默认部门；\n"
        "5. 【交办时间与完成时限】：assign_date 仅提取原文明确记载的会议召开日或文件印发日（YYYY-MM-DD），deadline 仅提取该事项原文明确写出的完成截止日（YYYY-MM-DD）；原文未明确写出的必须返回空字符串 \"\"，严禁推算或编造默认日期；\n"
        "6. 【输出格式】：严格只返回合法 JSON 数组，格式为：\n"
        '[{"code":"若原表自带任务编号则保留否则留空","title":"独立事项内容","l1_name":"Ⅰ级分类","l2_name":"Ⅱ级分类","l3_name":"","resp_dept_names":[],"coop_dept_names":[],"assign_date":"","deadline":"","remark":""}]'
    )
    user_payload = {
        "target_category": cat["name"] if cat else "",
        "standard_l1_l2_dict": dict_tree,
        "valid_departments": dept_hint_list,
        "source_kind": "document_full_text" if is_doc else "normalized_excel_sheets",
        "source_content": full_source_content,
    }

    try:
        parsed_list = await asyncio.to_thread(
            call_gateway_json,
            system_prompt,
            json.dumps(user_payload, ensure_ascii=False),
            expect_type=list,
            timeout=90,
            max_tokens=4096,
        )
    except LLMServiceError as exc:
        return JSONResponse(
            {"error": exc.message, "retryable": True}, status_code=exc.status_code
        )

    cands: list[dict] = []
    for item in parsed_list:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        l1 = str(item.get("l1_name") or "").strip()
        l2 = str(item.get("l2_name") or "").strip()
        if not l1 and isinstance(item.get("classify"), list) and item["classify"]:
            l1 = str(item["classify"][0] or "").strip()
            if len(item["classify"]) > 1:
                l2 = str(item["classify"][1] or "").strip()

        raw_resp = item.get("resp_dept_names") or item.get("dept_names") or []
        raw_coop = item.get("coop_dept_names") or item.get("assist_names") or []
        resp_ids, bad_resp = resolve_dept_names(
            raw_resp if isinstance(raw_resp, list) else [raw_resp], enabled_depts
        )
        coop_ids, bad_coop = resolve_dept_names(
            raw_coop if isinstance(raw_coop, list) else [raw_coop], enabled_depts
        )
        if is_doc:
            resp_ids = _filter_explicit_depts_in_text(resp_ids, source_plain_text, aliases_by_id)
            coop_ids = _filter_explicit_depts_in_text(coop_ids, source_plain_text, aliases_by_id)
            bad_resp = [b for b in bad_resp if b in source_plain_text]
            bad_coop = [b for b in bad_coop if b in source_plain_text]
        coop_ids = [d for d in coop_ids if d not in resp_ids]

        raw_ad = str(item.get("assign_date") or "").strip()[:10]
        raw_dl = str(item.get("deadline") or "").strip()[:10]
        assign_date = raw_ad if _safe_date(raw_ad) else ""
        deadline = raw_dl if _safe_date(raw_dl) else ""

        id_to_name = {d["id"]: d["name"] for d in enabled_depts}
        cands.append(
            {
                "code": str(item.get("code") or "").strip(),
                "title": title,
                "l1_name": l1,
                "l2_name": l2,
                "l3_name": "",  # 硬规则 3：Ⅲ级分类提取时固定留空
                "resp_dept_ids": resp_ids,
                "coop_dept_ids": coop_ids,
                "dept_names": [id_to_name[d] for d in resp_ids if d in id_to_name],
                "assist_names": [id_to_name[d] for d in coop_ids if d in id_to_name],
                "unresolved_resp_depts": bad_resp,
                "unresolved_coop_depts": bad_coop,
                "assign_date": assign_date,
                "deadline": deadline,
                "included": True,
                "remark": str(item.get("remark") or "").strip(),
            }
        )

    if not cands:
        return JSONResponse(
            {
                "error": "大模型未从当前材料中识别出任何可立项的工作事项，请核查文档内容或点击「重试」。",
                "retryable": True,
            },
            status_code=422,
        )

    with engine.begin() as conn:
        upd = conn.execute(
            text(
                "UPDATE sup_imports SET candidates = :c, status = 'candidates'"
                " WHERE id = :i AND status IN ('pending', 'candidates')"
            ),
            {"c": json.dumps(cands, ensure_ascii=False), "i": import_id},
        )
        if upd.rowcount != 1:
            return JSONResponse({"error": "当前导入批次已确认或已作废，不可覆盖"}, status_code=409)
    return {
        "ok": True,
        "count": len(cands),
        "candidates": cands,
        "valid_departments": dept_names,
    }


async def _handle_report_ai_draft(
    request: Request,
    *,
    report_id: int = 0,
    task_id: int | None = None,
    dept_id: int | None = None,
):
    """2.5 常态进展填报原位 AI 起草/润色（兼容已有 report_id 与无预生成单时的 task_id + dept_id）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    rough_note = str((body or {}).get("rough_note") or "").strip()

    with engine.connect() as conn:
        if report_id and int(report_id) > 0:
            r = conn.execute(
                text("SELECT * FROM sup_reports WHERE id = :i"), {"i": int(report_id)}
            ).mappings().first()
            if not r:
                return JSONResponse({"error": "填报单不存在"}, status_code=404)
            eff_tid = int(r["task_id"])
            eff_did = int(r["dept_id"])
            period_str = f"{r['period_start']} ~ {r['period_end']}"
        else:
            raw_tid = task_id if task_id is not None else ((body or {}).get("task_id") or request.query_params.get("task_id"))
            raw_did = dept_id if dept_id is not None else ((body or {}).get("dept_id") or request.query_params.get("dept_id"))
            try:
                eff_tid = int(raw_tid)
                eff_did = int(raw_did)
            except (TypeError, ValueError):
                return JSONResponse({"error": "请提供有效的 task_id 与 dept_id"}, status_code=400)
            r = None
            period_str = ""

        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": eff_tid}
        ).mappings().first()
        line = conn.execute(
            text("SELECT * FROM sup_task_depts WHERE task_id = :t AND dept_id = :d"),
            {"t": eff_tid, "d": eff_did},
        ).mappings().first()
        if not task or not line:
            return JSONResponse({"error": "关联任务或部门支线不存在"}, status_code=404)
        if (
            line["executor"] != actor
            and eff_did not in _user_member_depts(actor)
            and not _is_inspector(actor)
        ):
            return JSONResponse({"error": "无权操作该填报单"}, status_code=403)
        if not period_str:
            fq = line["freq"] if line.get("freq") in ("weekly", "monthly", "quarterly") else "weekly"
            ps, pe = current_natural_period(fq, today_cn())
            period_str = f"{ps} ~ {pe}"
        cat = get_category_row(conn, task["category_id"])
        has_pct = (cat or {}).get("config", {}).get("fields", {}).get("progress_pct", True)
        prior = conn.execute(
            text(
                "SELECT report_status, progress_note, progress_pct, delay_note"
                " FROM sup_reports WHERE task_id = :t AND dept_id = :d"
                " AND submitted_at IS NOT NULL AND status != 'voided' ORDER BY id DESC LIMIT 2"
            ),
            {"t": eff_tid, "d": eff_did},
        ).mappings().all()
        dirs = conn.execute(
            text("SELECT text, author, created_at FROM sup_directives WHERE task_id = :t ORDER BY id DESC LIMIT 3"),
            {"t": eff_tid},
        ).mappings().all()

    ctx = {
        "display_code": format_display_code(task),
        "title": task["title"],
        "branch_role": "主办部门" if line["kind"] == "resp" else "配合部门",
        "standard": line.get("standard") or task.get("accept_criteria") or "",
        "deadline": line.get("deadline") or task.get("deadline") or "",
        "period": period_str,
        "executor_rough_note": rough_note,
        "prior_reports": [dict(p) for p in prior],
        "latest_directives": [d["text"] for d in dirs],
    }
    try:
        parsed = await asyncio.to_thread(
            call_gateway_json,
            "你是国网信通公司重点工作督办填报起草与润色助手。请严格依据给定任务要求、执行人草稿要点（executor_rough_note）、上期进展及领导最新要求，"
            "将执行人的口语/零散要点润色提炼为务实具体、数据清晰、无空话套话的规范督办进展汇报（若 executor_rough_note 非空必须完整保留其真实数据与节点事实；若存在领导最新要求必须正面回应落实情况）。"
            '严格只返回合法 JSON 对象：{"report_status":"推进中|已完成|延期|滞后","progress_note":"具体进展正文","progress_pct":65,"delay_note":""}。',
            json.dumps(ctx, ensure_ascii=False),
            expect_type=dict,
            timeout=60,
        )
    except LLMServiceError as exc:
        return JSONResponse(
            {"error": exc.message, "retryable": True}, status_code=exc.status_code
        )

    note = str(parsed.get("progress_note") or "").strip()
    if not note:
        return JSONResponse(
            {"error": "大模型返回的进展正文为空，请点击「重试」。", "retryable": True},
            status_code=422,
        )
    st = str(parsed.get("report_status") or "推进中").strip()
    if st not in ("推进中", "已完成", "延期", "滞后"):
        st = "推进中"
    pct_val = parsed.get("progress_pct") if has_pct else None
    if pct_val is not None:
        try:
            pct_val = max(0, min(100, int(round(float(pct_val)))))
        except (TypeError, ValueError):
            pct_val = None

    draft = {
        "report_status": st,
        "progress_note": note,
        "progress_pct": pct_val,
        "delay_note": str(parsed.get("delay_note") or "").strip(),
    }
    return {
        "ok": True,
        **draft,
        "draft": draft,
    }


async def sup_report_ai_draft(report_id: int, request: Request):
    return await _handle_report_ai_draft(request, report_id=report_id)


async def sup_branch_report_ai_draft(task_id: int, dept_id: int, request: Request):
    return await _handle_report_ai_draft(
        request, report_id=0, task_id=task_id, dept_id=dept_id
    )


_BRACKET_PLACEHOLDER_RE = re.compile(
    r"\[[^\]]*(?:分类|名称|占位|填写|示例|待补充|××|XX|此处|任务编号)[^\]]*\]"
    r"|【[^】]*(?:分类|名称|占位|填写|示例|待补充|××|XX|此处)[^】]*】"
)


def _clean_mreport_section_text(
    raw_text: str,
    *,
    zero_tasks: bool,
    code_to_display: dict[str, str],
) -> str:
    txt = str(raw_text or "").strip()
    if not txt:
        return ""
    for raw_c, disp_c in code_to_display.items():
        if len(raw_c) >= 10 and raw_c in txt:
            txt = re.sub(re.escape(raw_c), disp_c, txt)
    txt = _BRACKET_PLACEHOLDER_RE.sub("", txt)
    if zero_tasks:
        txt = re.sub(r"\[[^\]\n]{1,32}\]", "", txt)
    txt = re.sub(r"[ \t]{2,}", " ", txt)
    txt = re.sub(r"\n{3,}", "\n\n", txt).strip()
    return txt


async def sup_mreport_ai_draft(report_id: int, request: Request):
    """周报/月报四章公文正文 AI 自动分类汇编（严格 Fail-Loud，0 任务严禁输出任何方括号占位符，支持 preview_only）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    preview_only = bool((body or {}).get("preview_only", False))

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
        if not _mr_editable(request, mr):
            return JSONResponse({"error": "无权编辑该部门报告"}, status_code=403)
        if mr["status"] == "submitted":
            return JSONResponse({"error": "已提交归档的报告不可重新生成"}, status_code=409)

        pt = normalize_period_type(mr.get("period_type"), mr["month"])
        meta = format_period_meta(pt, mr["month"])
        cfg = _mr_template_cfg(conn, mr.get("template_id"), period_type=pt)
        sec_names = list(cfg.get("sections") or _default_tpl_for_period_type(pt)["sections"])
        branches = get_dept_mreport_branches(conn, mr["dept_id"], mr["month"], period_type=pt)
        stats_line = _mr_stats_sentence(conn, mr["dept_id"], mr["month"], period_type=pt)

    zero_tasks = len(branches) == 0
    code_to_display = {b["code"]: b["display_code"] for b in branches if b.get("code")}

    manual_notes: dict[tuple[str, str], str] = {}
    for ptb in _jload_list(mr.get("tables")):
        if not isinstance(ptb, dict):
            continue
        rk = ptb.get("role_kind") or ptb.get("kind") or ("coop" if "配合" in (ptb.get("name") or "") else "resp")
        for pr in ptb.get("rows") or []:
            if not isinstance(pr, dict):
                continue
            cd = str(pr.get("_code") or pr.get("任务编号") or "").strip()
            nt = str(pr.get("col5") or pr.get("工作进展") or pr.get("配合进展") or "").strip()
            if cd and nt:
                manual_notes[(rk, cd)] = nt

    resp_grouped: dict[str, list[dict]] = {}
    coop_items: list[dict] = []
    for b in branches:
        cls_key = (
            " / ".join(x for x in (b["raw_l1"], b["raw_l2"], b["l3_name"]) if x)
            or b["category_name"]
        )
        entry = {
            "display_code": b["display_code"],
            "classify": cls_key,
            "group_kind": b["group_kind"],
            "category": b["category_name"],
            "title": b["title"],
            "deadline": b["deadline"],
            "status": b["status_label"],
            "progress_pct": b["progress_pct"],
            "progress_note": manual_notes.get((b["line_kind"], b["code"])) or b["progress_note"],
        }
        if b["line_kind"] == "resp":
            resp_grouped.setdefault(cls_key, []).append(entry)
        else:
            entry["resp_dept"] = b["resp_dept_label"]
            coop_items.append(entry)

    period_word = "周度" if pt == "weekly" else "月度"
    prompt_ctx = {
        "department": mr["dept_name"],
        "period_type": pt,
        "period": mr["month"],
        "period_label": meta["period_label"],
        "task_count": len(branches),
        "resp_tasks_by_l1_l2_l3": resp_grouped,
        "coop_tasks": coop_items,
    }
    custom_prompt_hint = str(cfg.get("prompt") or "").strip()

    if zero_tasks:
        sys_prompt = (
            f"你是国网信通公司部门{period_word}工作情况汇报撰写专家。当前部门在本周期（{meta['period_label']}）系统台账中关联督办事项数为 0。\n"
            "请严格遵守以下规则生成干净实事求是的四章公文草稿提示：\n"
            "1. 第一章简要如实说明本周期暂无挂账督办重点事项，提示部门可结合日常业务补充重点工作开展情况；\n"
            "2. 第二章简要引导补充下一阶段日常重点工作计划；\n"
            "3. 第三章（工作提醒）与第四章（存在问题及建议）直接填写「无。」；\n"
            "4. 严禁编造任何虚假任务或数字，严禁输出任何方括号占位符（如 [Ⅰ级分类名称]、[××方面]、[具体内容] 等）！\n"
            f"5. 严格只返回合法 JSON 对象，键名必须完全匹配：{json.dumps(sec_names, ensure_ascii=False)}。"
        )
    else:
        sys_prompt = (
            f"你是国网信通公司部门{period_word}工作情况汇报撰写专家。请严格基于本部门真实任务进展生成规范公文四章正文：\n"
            "1. 第一章（工作开展情况）按实际分类分条提炼主办重点工作成效，若有配合事项单独简要说明（首段统计导语系统会自动前置拼接，请勿重复写统计总项数句）；\n"
            "2. 第二章（工作计划）按 `1.××方面` 分块、下辖 `（1）...（2）...` 列出具体推进节点与量化目标；\n"
            "3. 第三章（工作提醒）与第四章（存在问题及建议）若数据中无明确滞后风险或问题，直接填「无。」；\n"
            "4. 严禁输出任何 `[Ⅰ级分类名称]` 等方括号模板占位符，严禁裸露 12 位内部随机串（如需点单号仅可用 `DB-YYYY-NNN`），严禁编造给定数据之外的虚假任务或数字；\n"
            + (f"5. 补充模板要求：{custom_prompt_hint}\n" if custom_prompt_hint else "")
            + f"严格只返回合法 JSON 对象，键名必须完全匹配：{json.dumps(sec_names, ensure_ascii=False)}。"
        )

    try:
        parsed = await asyncio.to_thread(
            call_gateway_json,
            sys_prompt,
            json.dumps(prompt_ctx, ensure_ascii=False),
            expect_type=dict,
            timeout=90,
            max_tokens=4096,
        )
    except LLMServiceError as exc:
        return JSONResponse(
            {"error": exc.message, "retryable": True}, status_code=exc.status_code
        )

    if isinstance(parsed.get("sections"), dict) and not any(
        str(parsed.get(k) or "").strip() for k in sec_names
    ):
        parsed = parsed["sections"]

    if not any(str(parsed.get(k) or "").strip() for k in sec_names):
        return JSONResponse(
            {"error": "大模型未返回有效的报告章节内容，请点击「重试」。", "retryable": True},
            status_code=422,
        )

    sections: dict[str, str] = {}
    for idx, k in enumerate(sec_names):
        cleaned = _clean_mreport_section_text(
            str(parsed.get(k) or ""),
            zero_tasks=zero_tasks,
            code_to_display=code_to_display,
        )
        if not cleaned and (idx >= 2 or "提醒" in k or "问题" in k):
            cleaned = "无。"
        sections[k] = cleaned

    sections = _mr_guard_stats(
        sections, stats_line, sec_names[0] if sec_names else None
    )
    if preview_only:
        return {
            "ok": True,
            "preview_only": True,
            "sections": sections,
            "stats": stats_line,
            "version": int(mr.get("version") or 1),
        }

    new_ver = int(mr.get("version") or 1) + 1
    now_iso = _now_iso()
    with engine.begin() as conn:
        ver_sets, ver_params = _mr_version_sets(conn, new_ver, actor, now_iso)
        extra_sql = (", " + ", ".join(ver_sets)) if ver_sets else ""
        conn.execute(
            text(
                f"UPDATE sup_mreports SET sections = :s, urged_at = NULL{extra_sql},"
                " status = CASE WHEN status = 'draft' THEN 'editing' ELSE status END"
                " WHERE id = :i"
            ),
            {"s": json.dumps(sections, ensure_ascii=False), "i": report_id, **ver_params},
        )
    return {
        "ok": True,
        "preview_only": False,
        "sections": sections,
        "stats": stats_line,
        "version": new_ver,
    }
