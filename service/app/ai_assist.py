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
    _my_dept_roles,
    _org_map,
    _real_names_map,
    _require_browser,
    _require_inspector,
    _user_member_depts,
    get_org_name,
)
from app.categories import build_dict_hierarchy, get_category_row, get_l1_l2_dict_rows
from app.db import _jload_list, _now_iso, _safe_date, engine, format_display_code, today_cn
from app.llm import LLMServiceError, call_gateway_json
from app.task_actions import current_natural_period
from app.mreports import (
    _can_edit_mreport_status,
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
    _COMPOUND_ALL_DEPTS_RE,
    _get_import,
    get_dept_abbrev_map,
    resolve_dept_names,
)


def _dept_aliases_for_id(org_depts: list[dict]) -> dict[int, set[str]]:
    """收集每个归口部门的全部合法名称与可配置简称（零依赖底座 orgs 组织树）。"""
    aliases: dict[int, set[str]] = {}
    by_name: dict[str, int] = {}
    for d in org_depts:
        did = d["id"]
        nm = (d.get("name") or "").strip()
        if nm:
            aliases.setdefault(did, set()).add(nm)
            by_name[nm] = did

    for abbr, full_nm in get_dept_abbrev_map(org_depts=org_depts).items():
        if full_nm in by_name:
            aliases.setdefault(by_name[full_nm], set()).add(abbr)
    return aliases


_LEADING_ENUM_RE = re.compile(
    r"^\s*(?:会议(?:强调|要求|指出)[，,：:]\s*)?"
    r"(?:[一二三四五六七八九十百]+是[，,、\s]*|\d+\s*[.、．]\s*|[（(]\d+[)）]\s*|[一二三四五六七八九十]+[、.．]\s*)"
)
_EMPHASIS_SPLIT_RE = re.compile(
    r"(?:^|[。；！？\n])\s*(?:会议(?:强调|要求|指出)[，,：:]\s*)?([一二三四五六七八九十]+是)[，,、\s]*"
)
_SECTION_HEADING_RE = re.compile(
    r"^\s*(?:[一二三四五六七八九十]+[、.．]|[（(][一二三四五六七八九十]+[)）])\s*(.+?)\s*$"
)
_NUMBERED_LINE_RE = re.compile(r"^\s*(?:\d+\s*[.、．]|[（(]\d+[)）])\s*(.+?)\s*$")
_DOC_HEADER_META_RE = re.compile(
    r"^\s*(?:出席|请假|列席|主持|记录|参会(?:人员|部门|单位)?|会议(?:时间|地点))\s*[：:]?"
)
_DOC_FOOTER_STOP_RE = re.compile(
    r"^\s*(?:抄送|主送|发至|分送|印发|[（(]?此件(?:不公开|公开发布|依申请公开))"
)


def _strip_enum_prefix(text_val: str) -> str:
    return _LEADING_ENUM_RE.sub("", str(text_val or "").strip()).strip()


def _is_section_heading_line(line: str) -> bool:
    m = _SECTION_HEADING_RE.match(line)
    if not m:
        return False
    body = (m.group(1) or "").strip()
    if not body or body[-1] in "。；！？":
        return False
    if len(body) < 12:
        return True
    return len(body) <= 32 and bool(
        re.search(r"(?:方面|重点工作|工作|事项|要求|情况|安排|部署|任务)\s*$", body)
    )


def _parse_verbatim_doc_segments(source_text: str) -> list[dict]:
    """从会议纪要原文中切分出带原始完整文字与所属章节小标题的条目片段（仅用于大模型抽取后的原文一字不落对齐与重点项判定）。"""
    if not source_text or not isinstance(source_text, str):
        return []
    segments: list[dict] = []
    current_heading = ""
    for raw_line in source_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if _DOC_HEADER_META_RE.match(line):
            continue
        if _DOC_FOOTER_STOP_RE.match(line):
            if segments:
                break
            continue
        if _is_section_heading_line(line):
            current_heading = line
            continue

        emp_matches = list(_EMPHASIS_SPLIT_RE.finditer(line))
        if emp_matches:
            for i, m in enumerate(emp_matches):
                seg_start = m.end()
                seg_end = emp_matches[i + 1].start() + 1 if i + 1 < len(emp_matches) else len(line)
                clause = line[seg_start:seg_end].strip()
                if clause and clause[-1] not in "。；！？" and seg_end <= len(line):
                    if seg_end < len(line) and line[seg_end - 1] in "。；！？":
                        clause = clause + line[seg_end - 1]
                    elif not clause.endswith("。"):
                        clause = clause + "。"
                if len(clause) >= 6:
                    segments.append(
                        {
                            "text": clause,
                            "is_emphasis": True,
                            "section_heading": current_heading,
                        }
                    )
            continue

        num_m = _NUMBERED_LINE_RE.match(line)
        if num_m:
            body = num_m.group(1).strip()
            if len(body) >= 6:
                segments.append(
                    {
                        "text": body,
                        "is_emphasis": False,
                        "section_heading": current_heading,
                    }
                )
            continue

        cn_top_m = re.match(r"^\s*[一二三四五六七八九十]+[、.．]\s*(.+?)\s*$", line)
        if cn_top_m and len(cn_top_m.group(1).strip()) >= 12:
            segments.append(
                {
                    "text": cn_top_m.group(1).strip(),
                    "is_emphasis": False,
                    "section_heading": current_heading,
                }
            )
    return segments


def _cjk_chars_and_bigrams(s: str) -> tuple[set[str], set[str]]:
    norm = re.sub(r"[\s，。、；：！？“”‘’（）()《》【】—\-·,.!?;:'\"]+", "", s)
    chars = set(norm)
    bigrams = {norm[i : i + 2] for i in range(len(norm) - 1)} if len(norm) >= 2 else set()
    return chars, bigrams


def _snap_to_verbatim_segment_with_heading(
    llm_title: str,
    doc_segments: list[dict],
    used_indices: set[int],
) -> tuple[str, bool | None, str]:
    """将大模型提取的事项与原文自然条目比对，无损还原原文并返回 (text, is_emphasis, section_heading)。"""
    cleaned = _strip_enum_prefix(llm_title)
    if not cleaned or not doc_segments:
        return cleaned or llm_title, None, ""

    norm_clean = re.sub(r"\s+", "", cleaned).rstrip("。；")
    for idx, seg in enumerate(doc_segments):
        if idx in used_indices:
            continue
        seg_norm = re.sub(r"\s+", "", seg["text"]).rstrip("。；")
        if norm_clean == seg_norm or (len(norm_clean) >= 8 and norm_clean in seg_norm):
            used_indices.add(idx)
            return seg["text"], seg["is_emphasis"], str(seg.get("section_heading") or "")

    q_chars, q_bi = _cjk_chars_and_bigrams(cleaned)
    if not q_chars:
        return cleaned, None, ""

    best_idx = -1
    best_score = 0.0
    for idx, seg in enumerate(doc_segments):
        if idx in used_indices:
            continue
        s_chars, s_bi = _cjk_chars_and_bigrams(seg["text"])
        if not s_chars:
            continue
        char_recall = len(q_chars & s_chars) / len(q_chars)
        bi_recall = (len(q_bi & s_bi) / len(q_bi)) if q_bi else char_recall
        score = 0.65 * bi_recall + 0.35 * char_recall
        if char_recall >= 0.68 and bi_recall >= 0.42 and score > best_score:
            best_score = score
            best_idx = idx

    if best_idx >= 0:
        used_indices.add(best_idx)
        seg_hit = doc_segments[best_idx]
        return seg_hit["text"], seg_hit["is_emphasis"], str(seg_hit.get("section_heading") or "")
    return cleaned, None, ""


def _snap_to_verbatim_segment(
    llm_title: str,
    doc_segments: list[dict],
    used_indices: set[int],
) -> tuple[str, bool | None]:
    txt, emp, _ = _snap_to_verbatim_segment_with_heading(llm_title, doc_segments, used_indices)
    return txt, emp


def _filter_explicit_depts_in_text(
    dept_ids: list[int], item_text: str, aliases_by_id: dict[int, set[str]]
) -> list[int]:
    """硬规则 4 二次护栏：仅该事项自身原文明确写出具体部门全称/简称（或明确写「各部门/各中心/各部门、中心/全体部门/所有部门」）才保留，杜绝把「相关部门、中心」脑补为默认部门。"""
    if not dept_ids or not item_text:
        return []
    if _COMPOUND_ALL_DEPTS_RE.search(item_text) or (
        "各部门" in item_text and "各中心" in item_text
    ):
        return dept_ids

    has_each_bu = "各部门" in item_text
    has_each_zx = "各中心" in item_text
    any_bu_in_org = any(
        any(nm.endswith("部") for nm in names) for names in aliases_by_id.values()
    )
    any_zx_in_org = any(
        any(nm.endswith("中心") for nm in names) for names in aliases_by_id.values()
    )

    kept = []
    for did in dept_ids:
        names = aliases_by_id.get(did, set())
        if any(nm and nm in item_text for nm in names):
            kept.append(did)
            continue
        if has_each_bu and (not any_bu_in_org or any(nm.endswith("部") for nm in names)):
            kept.append(did)
            continue
        if has_each_zx and (not any_zx_in_org or any(nm.endswith("中心") for nm in names)):
            kept.append(did)
            continue
    return kept


async def sup_import_ai_extract(import_id: int, request: Request):
    """1.1 AI 智能提取候选任务（100% 原文一字不落 + 三级词库自动归类 + 重点/分项折叠标记 + Fail-Loud 零兜底）。"""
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

    dict_hierarchy = build_dict_hierarchy(dict_rows)

    norm = json.loads(r["normalized"] or "{}")
    is_doc = isinstance(norm, dict) and norm.get("kind") == "doc"
    full_source_content = norm.get("text") or "" if is_doc else norm
    source_plain_text = (
        full_source_content
        if isinstance(full_source_content, str)
        else json.dumps(full_source_content, ensure_ascii=False)
    )

    doc_segments = _parse_verbatim_doc_segments(source_plain_text) if is_doc else []
    use_deterministic_doc_items = bool(is_doc and len(doc_segments) >= 2)

    org_title = get_org_name()
    alias_examples = "、".join(
        f"{item['aliases'][0]}→{item['name']}"
        for item in dept_hint_list
        if item.get("aliases")
    )[:180]
    alias_clause = f"（含常用简称映射，如 {alias_examples}）" if alias_examples else "（含 department_hints 中的简称映射）"
    system_prompt = (
        f"你是{org_title}重点工作督办立项智能抽取专家。请严格遵循以下 6 条硬规则从给定全文或表格数据中提取工作任务：\n"
        "1. 【任务内容 100% 原文一字不落（最高铁律，严禁总结缩写）】：彻底过滤公文标题、会议时间地点、主持人、参会/请假名单及通报套话；"
        "若输入已提供 verbatim_items 列表，必须严格按 verbatim_items 的每一项逐条对应输出（保留相同 index，严禁拆分、合并、遗漏或总结改写 title）；"
        "对每一条具体工作部署事项，除剥离最开头的序号前缀（如「一是」「二是」「三是」「四是」「1.」「2.」「（1）」）外，"
        "title 字段必须 **100% 逐字原样照抄原文整句/整段内容（包含前置背景状语、部门简称提法、具体要求及句末句号）**，严禁做任何总结、归纳、改写、缩写或漏字！\n"
        "2. 【重点强调项标识（is_emphasis）】：凡属纪要开篇「会议强调 / 会议要求：一是…二是…三是…四是…」核心强调部署事项，is_emphasis 设为 true；"
        "其余各专业章节（如一、安全生产方面 1. 2. …）下的分项任务，is_emphasis 设为 false；\n"
        "3. 【一、二、三级标准分类自动匹配】：优先从给定的 standard_l1_l2_l3_dict 三级标准词库中匹配最贴切的 l1_name（Ⅰ级分类）、l2_name（Ⅱ级分类）和 l3_name（Ⅲ级分类）；词库无贴切三级项时可留空或生成简练分类名；\n"
        f"4. 【责任部门与配合部门】：resp_dept_names（责任/牵头/主办部门）和 coop_dept_names（配合/协办部门）均为字符串数组。仅当该条事项原文明确点名某具体部门{alias_clause}时才填入对应的标准部门全称；若原文仅写「相关部门、中心」「相关中心」而未点名具体部门，必须返回空数组 []，严禁猜测填充！\n"
        "5. 【交办时间与完成时限】：assign_date 仅提取原文明确记载的会议召开日或文件印发日（YYYY-MM-DD），deadline 仅提取该事项原文明确写出的具体截止日（YYYY-MM-DD，若原文仅写「本月」「本月底前」可结合会议召开月份换算为当月最后一天 YYYY-MM-DD，未提及任何时间则必须返回 \"\"）；\n"
        "6. 【输出格式】：严格只返回合法 JSON 数组（字符串内若含英文双引号如 \"1388\" 请正确转义为 \\\"），格式为：\n"
        '[{"index":0,"code":"若原表自带任务编号则保留否则留空","title":"原文一字不落完整内容","is_emphasis":true,"l1_name":"Ⅰ级分类","l2_name":"Ⅱ级分类","l3_name":"Ⅲ级分类","resp_dept_names":[],"coop_dept_names":[],"assign_date":"","deadline":""}]'
    )
    user_payload = {
        "target_category": cat["name"] if cat else "",
        "standard_l1_l2_l3_dict": dict_hierarchy,
        "valid_departments": dept_hint_list,
        "source_kind": "document_full_text" if is_doc else "normalized_excel_sheets",
        "source_content": full_source_content,
        **(
            {
                "verbatim_items": [
                    {"index": idx, "text": seg["text"], "is_emphasis": seg["is_emphasis"]}
                    for idx, seg in enumerate(doc_segments)
                ]
            }
            if use_deterministic_doc_items
            else {}
        ),
    }

    try:
        parsed_list = await asyncio.to_thread(
            call_gateway_json,
            system_prompt,
            json.dumps(user_payload, ensure_ascii=False),
            expect_type=list,
        )
    except LLMServiceError as exc:
        return JSONResponse(
            {"error": exc.message, "retryable": True}, status_code=exc.status_code
        )

    valid_llm_items = [it for it in (parsed_list or []) if isinstance(it, dict)]
    id_to_name = {d["id"]: d["name"] for d in enabled_depts}
    id_to_leader = {
        d["id"]: [d["roles"]["leader"]]
        for d in enabled_depts
        if d.get("roles", {}).get("leader")
    }

    def _build_cand_from_item(
        item: dict,
        locked_title: str,
        locked_emp: bool,
        section_heading: str = "",
    ) -> dict:
        l1 = str(item.get("l1_name") or "").strip()
        l2 = str(item.get("l2_name") or "").strip()
        l3 = str(item.get("l3_name") or "").strip()
        if not l1 and isinstance(item.get("classify"), list) and item["classify"]:
            l1 = str(item["classify"][0] or "").strip()
            if len(item["classify"]) > 1:
                l2 = str(item["classify"][1] or "").strip()
            if len(item["classify"]) > 2:
                l3 = str(item["classify"][2] or "").strip()

        raw_resp = item.get("resp_dept_names") or item.get("dept_names") or []
        raw_coop = item.get("coop_dept_names") or item.get("assist_names") or []
        resp_ids, bad_resp = resolve_dept_names(
            raw_resp if isinstance(raw_resp, list) else [raw_resp], enabled_depts
        )
        coop_ids, bad_coop = resolve_dept_names(
            raw_coop if isinstance(raw_coop, list) else [raw_coop], enabled_depts
        )
        explicit_ctx = f"{section_heading}\n{locked_title}" if section_heading else locked_title
        if is_doc:
            resp_ids = _filter_explicit_depts_in_text(resp_ids, explicit_ctx, aliases_by_id)
            coop_ids = _filter_explicit_depts_in_text(coop_ids, explicit_ctx, aliases_by_id)
            bad_resp = [b for b in bad_resp if b in explicit_ctx]
            bad_coop = [b for b in bad_coop if b in explicit_ctx]
        coop_ids = [d for d in coop_ids if d not in resp_ids]

        from app.ledger_sync import is_annual_direct_active_category, normalize_flex_date

        assign_date = normalize_flex_date(item.get("assign_date"), default_today=False)
        deadline = normalize_flex_date(item.get("deadline"), default_today=False)
        cat_default_freq = (
            "quarterly"
            if is_annual_direct_active_category(cat)
            else str((cat or {}).get("config", {}).get("default_freq") or "weekly")
        )
        raw_fq = str(item.get("feedback_freq") or item.get("freq") or "").strip()
        eff_fq = raw_fq if raw_fq in ("weekly", "monthly", "quarterly") else cat_default_freq

        default_lls: list[str] = []
        for r_did in resp_ids:
            for ldr in id_to_leader.get(r_did, []):
                if ldr and ldr not in default_lls:
                    default_lls.append(ldr)

        return {
            "code": str(item.get("code") or "").strip(),
            "title": locked_title,
            "is_emphasis": locked_emp,
            "l1_name": l1,
            "l2_name": l2,
            "l3_name": l3,
            "resp_dept_ids": resp_ids,
            "coop_dept_ids": coop_ids,
            "lead_leaders": default_lls,
            "dept_names": [id_to_name[d] for d in resp_ids if d in id_to_name],
            "assist_names": [id_to_name[d] for d in coop_ids if d in id_to_name],
            "unresolved_resp_depts": bad_resp,
            "unresolved_coop_depts": bad_coop,
            "assign_date": assign_date,
            "deadline": deadline,
            "feedback_freq": eff_fq,
            "included": True,
            "remark": "",
        }

    cands: list[dict] = []
    if use_deterministic_doc_items and valid_llm_items:
        # 结构化纪要 100% 确定性原文锁定：首次/二次/多次重导均严格与原文自然条目 1:1 对齐，零总结、零截断、零拆碎
        doc_assign_fallback = next(
            (
                str(it.get("assign_date") or "").strip()[:10]
                for it in valid_llm_items
                if _safe_date(str(it.get("assign_date") or "").strip()[:10])
            ),
            "",
        )
        by_explicit_idx: dict[int, dict] = {}
        for it in valid_llm_items:
            raw_idx = it.get("index")
            if isinstance(raw_idx, int) and 0 <= raw_idx < len(doc_segments) and raw_idx not in by_explicit_idx:
                by_explicit_idx[raw_idx] = it

        used_llm_pos: set[int] = set()
        for seg_idx, seg in enumerate(doc_segments):
            matched_it: dict | None = None
            if seg_idx in by_explicit_idx:
                matched_it = by_explicit_idx[seg_idx]
                for pos, cand_it in enumerate(valid_llm_items):
                    if cand_it is matched_it:
                        used_llm_pos.add(pos)
                        break
            else:
                s_chars, s_bi = _cjk_chars_and_bigrams(seg["text"])
                best_pos = -1
                best_sc = -1.0
                for pos, cand_it in enumerate(valid_llm_items):
                    if pos in used_llm_pos:
                        continue
                    q_txt = _strip_enum_prefix(str(cand_it.get("title") or ""))
                    q_chars, q_bi = _cjk_chars_and_bigrams(q_txt)
                    if not q_chars or not s_chars:
                        continue
                    c_rec = len(q_chars & s_chars) / len(q_chars)
                    b_rec = (len(q_bi & s_bi) / len(q_bi)) if q_bi else c_rec
                    sc = 0.65 * b_rec + 0.35 * c_rec
                    if sc > best_sc and c_rec >= 0.30:
                        best_sc = sc
                        best_pos = pos
                if best_pos >= 0:
                    used_llm_pos.add(best_pos)
                    matched_it = valid_llm_items[best_pos]

            eff_item = dict(matched_it or {})
            if not eff_item.get("assign_date") and doc_assign_fallback:
                eff_item["assign_date"] = doc_assign_fallback
            cands.append(
                _build_cand_from_item(
                    eff_item,
                    seg["text"],
                    bool(seg["is_emphasis"]),
                    str(seg.get("section_heading") or ""),
                )
            )
    else:
        used_seg_indices: set[int] = set()
        for item in valid_llm_items:
            raw_title = str(item.get("title") or "").strip()
            if not raw_title:
                continue
            snapped_emp: bool | None = None
            snapped_heading = ""
            if is_doc and doc_segments:
                title, snapped_emp, snapped_heading = _snap_to_verbatim_segment_with_heading(
                    raw_title, doc_segments, used_seg_indices
                )
            else:
                title = _strip_enum_prefix(raw_title) or raw_title
            if not title:
                continue
            if snapped_emp is not None:
                is_emphasis = bool(snapped_emp)
            elif "is_emphasis" in item:
                is_emphasis = bool(item.get("is_emphasis"))
            else:
                is_emphasis = not is_doc or len(valid_llm_items) == 1
            cands.append(_build_cand_from_item(item, title, is_emphasis, snapped_heading))

        if cands and not any(c.get("is_emphasis") for c in cands) and len(cands) == 1:
            cands[0]["is_emphasis"] = True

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
            and actor not in (line.get("dept_head"), line.get("dept_admin"))
            and eff_did not in _my_dept_roles(actor)
            and eff_did not in _user_member_depts(actor)
            and not _is_inspector(actor)
        ):
            return JSONResponse({"error": "无权操作该填报单"}, status_code=403)
        if not period_str:
            fq = line["freq"] if line.get("freq") in ("weekly", "monthly", "quarterly") else "weekly"
            ps, pe = current_natural_period(fq, today_cn())
            period_str = f"{ps} ~ {pe}"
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

        # 汇聚当前用户可见的关联任务最新进展文本（只引用填报内容，供「智能引用关联任务」结合编写）
        from app.auth_org import _has_leader_role, _inspectors
        from app.tasks_flow import _linked_tasks_for_code, _task_lines, _task_people, _task_visible

        raw_links = _linked_tasks_for_code(conn, str(task.get("code") or ""))
        linked_ctx: list[dict] = []
        if raw_links:
            insp_set_ai = _inspectors()
            dept_roles_ai = _my_dept_roles(actor, conn=conn)
            is_ldr_ai = _has_leader_role(actor)
            mem_depts_ai = set() if (actor in insp_set_ai or is_ldr_ai) else _user_member_depts(actor)
            for lk in raw_links:
                ot_row = conn.execute(
                    text("SELECT * FROM sup_tasks WHERE id = :i"),
                    {"i": int(lk["task_id"])},
                ).mappings().first()
                if not ot_row:
                    continue
                ot_lines = _task_lines(conn, ot_row["id"])
                if not _task_visible(
                    ot_row,
                    actor,
                    insp_set_ai,
                    dept_roles_ai,
                    {ol["dept_id"] for ol in ot_lines},
                    _task_people(ot_row, ot_lines),
                    member_depts=mem_depts_ai,
                    is_leader_user=is_ldr_ai,
                ):
                    continue
                lk_note = str(((lk.get("latest") or {}).get("progress_note")) or "").strip()
                if lk_note:
                    linked_ctx.append(
                        {
                            "display_code": lk.get("display_code") or "",
                            "title": lk.get("title") or "",
                            "progress_note": lk_note,
                        }
                    )

    ctx = {
        "display_code": format_display_code(task),
        "title": task["title"],
        "branch_role": "主办部门" if line["kind"] == "resp" else "配合部门",
        "standard": line.get("standard") or task.get("accept_criteria") or "",
        "deadline": line.get("deadline") or task.get("deadline") or "",
        "period": period_str,
        "executor_rough_note": rough_note,
        "prior_reports": [
            {"progress_note": str(p.get("progress_note") or "").strip()}
            for p in prior
            if str(p.get("progress_note") or "").strip()
        ],
        "linked_tasks_progress": linked_ctx,
        "latest_directives": [d["text"] for d in dirs],
    }
    org_title = get_org_name()
    try:
        parsed = await asyncio.to_thread(
            call_gateway_json,
            f"你是{org_title}重点工作督办「智能引用关联任务」编写助手。请严格依据当前任务要求、执行人已写要点（executor_rough_note）、"
            "关联任务已填报的最新进展（linked_tasks_progress）、本任务上期进展及领导最新要求，"
            "结合当前任务语境整合改写为务实具体、事实准确、无空话套话的「本期进展」正文。"
            "要求：① 若 linked_tasks_progress 非空，只提炼与当前任务直接相关的客观推进事实与量化数据融入正文，避免机械整段照搬无关内容；"
            "② 若 executor_rough_note 非空必须完整保留其真实数据与节点事实；③ 严禁编造不存在的数据或改动任务状态与百分比。"
            '严格只返回合法 JSON 对象：{"progress_note":"整合编写后的具体进展正文"}。',
            json.dumps(ctx, ensure_ascii=False),
            expect_type=dict,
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

    draft = {
        "progress_note": note,
        "linked_count": len(linked_ctx),
    }
    return {
        "ok": True,
        "progress_note": note,
        "linked_count": len(linked_ctx),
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
        insp = sa.inspect(conn)
        iss_cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
        extra_iss_cols = "".join(
            f", i.{c}" for c in ("period_type", "stats_from", "stats_to", "closed", "template_docx_b64") if c in iss_cols
        )
        mr = conn.execute(
            text(
                f"SELECT m.*, i.month, i.template_id{extra_iss_cols}, d.name AS dept_name"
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
        if bool(mr.get("closed")):
            return JSONResponse({"error": "本期月报收集已关闭并锁定为只读，无法执行 AI 汇编"}, status_code=409)
        st_ok, st_err = _can_edit_mreport_status(conn, actor, mr)
        if not st_ok:
            return JSONResponse({"error": st_err}, status_code=409)

        pt = normalize_period_type(mr.get("period_type"), mr["month"])
        meta = format_period_meta(pt, mr["month"])
        iss_sf = str(mr.get("stats_from") or "")
        iss_st = str(mr.get("stats_to") or "")
        cfg = _mr_template_cfg(conn, mr.get("template_id"), period_type=pt)
        tpl_markers: dict = {}
        if mr.get("template_id") and insp.has_table("sup_mreport_templates"):
            tpl_cols = {c["name"] for c in insp.get_columns("sup_mreport_templates")}
            if "markers" in tpl_cols:
                raw_mk = conn.execute(
                    text("SELECT markers FROM sup_mreport_templates WHERE id = :i"),
                    {"i": mr["template_id"]},
                ).scalar()
                if raw_mk:
                    try:
                        parsed_mk = json.loads(raw_mk) if isinstance(raw_mk, str) else raw_mk
                        if isinstance(parsed_mk, dict):
                            tpl_markers = parsed_mk
                    except Exception:
                        tpl_markers = {}
        from app.mreports import _extract_issue_template_spec

        tpl_spec = _extract_issue_template_spec(conn, dict(mr), pt)
        sec_names = list(tpl_spec["section_order"])
        branches = get_dept_mreport_branches(
            conn,
            mr["dept_id"],
            mr["month"],
            period_type=pt,
            stats_from=iss_sf,
            stats_to=iss_st,
        )
        stats_line = _mr_stats_sentence(
            conn,
            mr["dept_id"],
            mr["month"],
            period_type=pt,
            stats_from=iss_sf,
            stats_to=iss_st,
        )
        collected_inputs_raw = []
        if insp.has_table("sup_mreport_inputs"):
            collected_inputs_raw = [
                dict(r)
                for r in conn.execute(
                    text(
                        "SELECT assignee, status, task_updates, next_plan_note"
                        " FROM sup_mreport_inputs"
                        " WHERE mreport_id = :m AND status IN ('submitted', 'adopted')"
                        " ORDER BY id"
                    ),
                    {"m": int(report_id)},
                )
                .mappings()
                .all()
            ]

    rnames = _real_names_map() if collected_inputs_raw else {}
    input_notes_by_tid: dict[tuple[str, int], str] = {}
    input_notes_by_code: dict[tuple[str, str], str] = {}
    collected_executor_inputs: list[dict] = []
    for ir in collected_inputs_raw:
        un = str(ir.get("assignee") or "")
        tus = _jload_list(ir.get("task_updates"))
        np_note = str(ir.get("next_plan_note") or "").strip()
        for tu in tus:
            if not isinstance(tu, dict):
                continue
            p_txt = str(tu.get("progress_note") or "").strip()
            if not p_txt:
                continue
            rk_u = "coop" if str(tu.get("kind") or "") == "coop" else "resp"
            if tu.get("task_id"):
                try:
                    input_notes_by_tid[(rk_u, int(tu["task_id"]))] = p_txt
                except (TypeError, ValueError):
                    pass
            cd_u = str(tu.get("_code") or "").strip()
            if cd_u:
                input_notes_by_code[(rk_u, cd_u)] = p_txt
        collected_executor_inputs.append(
            {
                "assignee": rnames.get(un, un) if un else "经办人",
                "task_updates": [
                    {
                        "display_code": str(tu.get("display_code") or ""),
                        "title": str(tu.get("title") or ""),
                        "kind": str(tu.get("kind") or "resp"),
                        "progress_note": str(tu.get("progress_note") or "").strip(),
                    }
                    for tu in tus
                    if isinstance(tu, dict) and str(tu.get("progress_note") or "").strip()
                ],
                "next_plan_note": np_note,
            }
        )

    zero_tasks = len(branches) == 0 and not any(
        x["task_updates"] or x["next_plan_note"] for x in collected_executor_inputs
    )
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
        eff_prog = (
            manual_notes.get((b["line_kind"], b["code"]))
            or input_notes_by_tid.get((b["line_kind"], int(b["task_id"])))
            or input_notes_by_code.get((b["line_kind"], b["code"]))
            or b["progress_note"]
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
            "progress_note": eff_prog,
        }
        if b["line_kind"] == "resp":
            resp_grouped.setdefault(cls_key, []).append(entry)
        else:
            entry["resp_dept"] = b["resp_dept_label"]
            coop_items.append(entry)

    style_ref: dict[str, str] | str | None = None
    raw_sample_secs = cfg.get("sample_sections") or tpl_markers.get("sample_sections")
    if isinstance(raw_sample_secs, dict):
        cleaned_samples = {
            str(k).strip(): str(v).strip()
            for k, v in raw_sample_secs.items()
            if str(k or "").strip() and str(v or "").strip()
        }
        if cleaned_samples:
            style_ref = cleaned_samples
    elif isinstance(raw_sample_secs, str) and raw_sample_secs.strip():
        style_ref = raw_sample_secs.strip()
    if not style_ref:
        raw_style_str = str(
            cfg.get("style_sample") or tpl_markers.get("style_sample") or ""
        ).strip()
        if raw_style_str:
            style_ref = raw_style_str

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
    if collected_executor_inputs:
        prompt_ctx["collected_executor_inputs"] = collected_executor_inputs
    if style_ref:
        prompt_ctx["style_reference_sample"] = style_ref
    custom_prompt_hint = str(cfg.get("prompt") or "").strip()
    style_clause = (
        "【范文句式与结构参考（严禁照抄范文事实与数字）】：输入 style_reference_sample 提供了标杆范文的句式节奏、分段结构与公文表达风格；"
        "请模仿其行文节奏与结构层次，但所有具体任务进展、业务事实与量化数字必须 100% 源自本部门当前真实任务数据，"
        "严禁照抄或借用范文中的任何数字、指标、项目名称或虚构事实！\n"
        if style_ref
        else ""
    )

    org_title = get_org_name()
    if zero_tasks:
        sys_prompt = (
            f"你是{org_title}部门{period_word}工作情况汇报撰写专家。当前部门在本周期（{meta['period_label']}）系统台账中关联督办事项数为 0。\n"
            "请严格遵守以下规则生成干净实事求是的四章公文草稿提示：\n"
            "1. 第一章简要如实说明本周期暂无挂账督办重点事项，提示部门可结合日常业务补充重点工作开展情况；\n"
            "2. 第二章简要引导补充下一阶段日常重点工作计划；\n"
            "3. 第三章（工作提醒）与第四章（存在问题及建议）直接填写「无。」；\n"
            "4. 严禁编造任何虚假任务或数字，严禁输出任何方括号占位符（如 [Ⅰ级分类名称]、[××方面]、[具体内容] 等）！\n"
            + (f"5. {style_clause}" if style_clause else "")
            + f"严格只返回合法 JSON 对象，键名必须完全匹配：{json.dumps(sec_names, ensure_ascii=False)}。"
        )
    else:
        sys_prompt = (
            f"你是{org_title}部门{period_word}工作情况汇报撰写专家。请严格基于本部门真实任务进展生成规范公文四章正文：\n"
            "1. 第一章（工作开展情况）按实际分类分条提炼主办重点工作成效，若有配合事项单独简要说明（首段统计导语系统会自动前置拼接，请勿重复写统计总项数句）；\n"
            "2. 第二章（工作计划）按 `1.××方面` 分块、下辖 `（1）...（2）...` 列出具体推进节点与量化目标；\n"
            "3. 第三章（工作提醒）与第四章（存在问题及建议）若数据中无明确滞后风险或问题，直接填「无。」；\n"
            "4. 严禁输出任何 `[Ⅰ级分类名称]` 等方括号模板占位符，严禁裸露 12 位内部随机串（如需点单号仅可用 `DB-YYYY-NNN`），严禁编造给定数据之外的虚假任务或数字；\n"
            + (f"5. {style_clause}" if style_clause else "")
            + (f"6. 补充模板要求：{custom_prompt_hint}\n" if custom_prompt_hint else "")
            + f"严格只返回合法 JSON 对象，键名必须完全匹配：{json.dumps(sec_names, ensure_ascii=False)}。"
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
    # 构建与左侧月报章节与两张附表逐项对齐的右侧 AI 辅助参考卡（支持点击任务徽章滑出 TaskDrawer）
    aligned_cards: list[dict] = []
    all_related_tasks = [
        {
            "task_id": int(b["task_id"]),
            "title": b["title"],
            "group_kind": b["group_kind"],
            "status": b["status_label"],
            "progress_pct": b["progress_pct"],
            "progress_note": b["progress_note"],
        }
        for b in branches
        if b.get("line_kind") == "resp"
    ]
    for s_key in sec_names:
        aligned_cards.append(
            {
                "kind": "section",
                "target_key": s_key,
                "title": s_key,
                "suggested_text": sections.get(s_key, ""),
                "related_tasks": all_related_tasks[:6] if ("开展" in s_key or "计划" in s_key) else [],
            }
        )
    if preview_only:
        return {
            "ok": True,
            "preview_only": True,
            "sections": sections,
            "aligned_cards": aligned_cards,
            "stats": stats_line,
            "version": int(mr.get("version") or 1),
        }

    old_ver = int(mr.get("version") or 1)
    new_ver = old_ver + 1
    now_iso = _now_iso()
    with engine.begin() as conn:
        ver_sets, ver_params = _mr_version_sets(conn, new_ver, actor, now_iso)
        extra_sql = (", " + ", ".join(ver_sets)) if ver_sets else ""
        has_ver_col = "ver" in ver_params
        where_sql = "WHERE id = :i AND COALESCE(version, 1) = :old_ver" if has_ver_col else "WHERE id = :i"
        upd_params = {"s": json.dumps(sections, ensure_ascii=False), "i": report_id, **ver_params}
        if has_ver_col:
            upd_params["old_ver"] = old_ver
        res = conn.execute(
            text(
                f"UPDATE sup_mreports SET sections = :s, urged_at = NULL{extra_sql},"
                " status = CASE WHEN status = 'draft' THEN 'editing' ELSE status END"
                f" {where_sql}"
            ),
            upd_params,
        )
        if res.rowcount != 1:
            latest = (
                conn.execute(
                    text("SELECT version, updated_by, updated_at FROM sup_mreports WHERE id = :i"),
                    {"i": report_id},
                )
                .mappings()
                .first()
                if has_ver_col
                else None
            )
            cur_ver = int((latest or {}).get("version") or old_ver)
            upd_by = str((latest or {}).get("updated_by") or "")
            upd_at = str((latest or {}).get("updated_at") or "")
            return JSONResponse(
                {
                    "error": f"AI 汇编期间该报告已更新至新版本（v{cur_ver}），为防覆盖并发编辑未写入，请刷新最新内容后重试",
                    "code": "conflict",
                    "current_version": cur_ver,
                    "updated_by": upd_by,
                    "updated_at": upd_at,
                },
                status_code=409,
            )
    return {
        "ok": True,
        "preview_only": False,
        "sections": sections,
        "aligned_cards": aligned_cards,
        "stats": stats_line,
        "version": new_ver,
    }
