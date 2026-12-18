"""督办 2.3.0 公文 Word 母版（.docx）规则/大模型防幻觉解析、高保真套打导出与线下填报 Word 回收解析。"""

from __future__ import annotations

import io
import json
import re
from copy import deepcopy

import docx
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt

from app import llm as _llm
from app.xexport import (
    _CN_NUMS,
    _INSTRUCTION_PAREN_RE,
    _add_cn_run,
    apply_exact_30pt_spacing,
    classify_body_line_font,
    clean_chapter_title,
    render_mreport_table_by_layout,
)

_ORIG_CALL_GATEWAY_JSON = _llm.call_gateway_json
call_gateway_json = _ORIG_CALL_GATEWAY_JSON

SECTION_PATTERN = re.compile(r"^([一二三四五六七八九十百]+)[、.．]\s*(.+)")
VALID_NUMBER_LABEL = re.compile(r"^(?:[一二三四五六七八九十百]+|[0-9]+)$")
COVER_PERIOD_RE = re.compile(
    r"^[（(]?\s*(?:\d{4}\s*年.*(?:月|周)|期次|YYYY|20\d{2}[-./]\d{1,2})\s*[)）]?$"
)
MAX_PARAGRAPHS_FOR_LLM = 120

DEFAULT_TEMPLATE_MARKERS: dict[str, list[str] | str] = {
    "cover_title_prefix": "月度工作情况汇报",
    "department_placeholder_keywords": ["部门", "中心", "分公司"],
    "notes_prefixes": ["备注：", "备注:", "说明："],
    "appendix_anchors": ["附表", "年度重点工作开展情况表", "重点工作开展情况表"],
}

KNOWN_MONTHLY_SECTIONS = [
    "上月工作开展情况",
    "本月工作计划",
    "工作提醒",
    "存在问题及建议",
]
KNOWN_WEEKLY_SECTIONS = [
    "本周工作开展情况",
    "下周工作计划",
    "工作提醒",
    "存在问题及建议",
]
KNOWN_SECTION_TITLES = list(
    dict.fromkeys([*KNOWN_MONTHLY_SECTIONS, *KNOWN_WEEKLY_SECTIONS])
)

REPORT_TITLE_KEYWORDS = ("汇报", "情况", "总结", "报告", "月报", "周报")
DEPARTMENT_KEYWORDS = ("部门", "中心", "分公司", "单位")
NOTES_PREFIX_HINTS = ("备注", "说明", "注：", "注:", "填写须知", "填表说明")
APPENDIX_HINTS = ("附表", "附录", "附件", "重点工作", "情况表")

A4_PORTRAIT_GEOM = {
    "width": 11906,
    "height": 16838,
    "orient": None,
    "margins": {"top": 1440, "right": 1746, "bottom": 1440, "left": 1800},
}
A4_LANDSCAPE_GEOM = {
    "width": 16838,
    "height": 11906,
    "orient": "landscape",
    "margins": {"top": 1800, "right": 1440, "bottom": 1746, "left": 1440},
}

_RPR_BOLD_ITALIC_TAGS = {"b", "bCs", "i", "iCs"}


def _open_docx_bytes(docx_bytes: bytes):
    if not docx_bytes:
        raise ValueError("上传的 Word 文件内容为空")
    try:
        return docx.Document(io.BytesIO(docx_bytes))
    except Exception as exc:
        raise ValueError("无法读取 Word (.docx) 文件，请确认上传的是标准 .docx 格式") from exc


def default_section_number(sort_order: int) -> str:
    if 1 <= sort_order <= len(_CN_NUMS):
        return _CN_NUMS[sort_order - 1]
    return str(sort_order)


def normalise_markers(value: dict | None) -> dict:
    """标准化模板识别锚点字典，合并默认值并保留可选 section_bodies / sample_sections。"""
    merged: dict = {
        k: (list(v) if isinstance(v, list) else v)
        for k, v in DEFAULT_TEMPLATE_MARKERS.items()
    }
    if not isinstance(value, dict):
        return merged

    for key in DEFAULT_TEMPLATE_MARKERS:
        if key not in value:
            continue
        cand = value[key]
        if isinstance(merged[key], list):
            if isinstance(cand, list):
                cleaned = [str(x).strip() for x in cand if str(x).strip()]
                if cleaned:
                    merged[key] = cleaned
            elif isinstance(cand, str) and cand.strip():
                merged[key] = [cand.strip()]
        elif isinstance(cand, str) and cand.strip():
            merged[key] = cand.strip()

    if isinstance(value.get("section_bodies"), dict):
        merged["section_bodies"] = {
            str(k).strip(): str(v or "")
            for k, v in value["section_bodies"].items()
            if str(k).strip()
        }
    if value.get("sample_sections") is not None:
        merged["sample_sections"] = value["sample_sections"]
    if isinstance(value.get("style_sample"), str) and value["style_sample"].strip():
        merged["style_sample"] = value["style_sample"].strip()
    return merged


def decode_markers(raw) -> dict:
    if isinstance(raw, dict):
        return normalise_markers(raw)
    text = str(raw or "").strip()
    if not text:
        return normalise_markers(None)
    try:
        return normalise_markers(json.loads(text))
    except Exception:
        return normalise_markers(None)


def is_template_tail_start(text: str, markers: dict) -> bool:
    """严格判定段落是否为章节正文结束边界（备注前缀或附表标题开头，不误伤「（详见附表）」）。"""
    stripped = str(text or "").strip()
    if not stripped:
        return False
    for prefix in markers.get("notes_prefixes") or []:
        if prefix and stripped.startswith(prefix):
            return True
    for anchor in markers.get("appendix_anchors") or []:
        if anchor and (stripped == anchor or stripped.startswith(anchor)):
            return True
    return False


def is_appendix_boundary(text: str, markers: dict) -> bool:
    stripped = str(text or "").strip()
    if not stripped:
        return False
    for anchor in markers.get("appendix_anchors") or []:
        if anchor and (stripped == anchor or anchor in stripped):
            return True
    return False


def is_template_tail_paragraph(text: str, markers: dict) -> bool:
    if is_appendix_boundary(text, markers):
        return True
    stripped = str(text or "").strip()
    for prefix in markers.get("notes_prefixes") or []:
        if prefix and stripped.startswith(prefix):
            return True
    return False


def find_task_table(doc):
    """定位公文模板或填报稿中的五列重点工作附表（兼容合并表头「工作任务」与五列独立表头「任务内容」）。"""
    for table in doc.tables:
        if not table.rows:
            continue
        header = " ".join(c.text.strip() for c in table.rows[0].cells)
        has_prog = any(k in header for k in ("工作进展", "配合进展", "执行情况", "完成情况"))
        has_task = any(
            k in header
            for k in ("工作任务", "任务内容", "工作要求", "具体事项", "Ⅰ级分类", "牵头部门")
        )
        if has_prog and has_task:
            return table
    return None


def _first_colon_index(text: str) -> int:
    for idx, ch in enumerate(text):
        if ch in ("：", ":"):
            return idx
    return -1


def _sniff_cover_title(cover_paragraphs) -> str | None:
    for para in cover_paragraphs:
        text = para.text.strip()
        if not text or len(text) > 28:
            continue
        if SECTION_PATTERN.match(text):
            continue
        if any(kw in text for kw in REPORT_TITLE_KEYWORDS):
            cleaned = re.sub(r"[（(]模板[)）]\s*$", "", text).strip()
            return cleaned or text
    return None


def _sniff_department_placeholder(cover_paragraphs) -> list[str] | None:
    for para in cover_paragraphs:
        text = para.text.strip()
        if not text or len(text) > 32:
            continue
        if SECTION_PATTERN.match(text) or COVER_PERIOD_RE.match(text):
            continue
        if any(kw in text for kw in REPORT_TITLE_KEYWORDS):
            continue
        hits = [kw for kw in DEPARTMENT_KEYWORDS if kw in text]
        if len(hits) >= 2:
            m_org = re.search(r"([一-龥]{2,4})(?:分公司|公司)", text)
            extra = [m_org.group(1)] if m_org else []
            return list(dict.fromkeys([*extra, *hits]))
        if len(hits) == 1:
            return list(dict.fromkeys([text, *hits]))
    return None


def _sniff_notes_prefix(paragraphs) -> list[str] | None:
    for para in paragraphs:
        text = para.text.strip()
        if not text:
            continue
        for hint in NOTES_PREFIX_HINTS:
            if text.startswith(hint):
                c_idx = _first_colon_index(text)
                prefix = text[: c_idx + 1] if c_idx != -1 else hint
                return [prefix]
    return None


def _sniff_appendix_anchors(doc) -> list[str] | None:
    body = doc.element.body
    children = list(body.iterchildren())
    table_idx = next(
        (idx for idx, child in enumerate(children) if child.tag == qn("w:tbl")),
        None,
    )
    if table_idx is not None:
        anchors: list[str] = []
        for child in reversed(children[:table_idx]):
            if child.tag != qn("w:p"):
                continue
            txt = _oxml_text(child).strip()
            if not txt:
                continue
            anchors.append(txt)
            if len(anchors) >= 3:
                break
        anchors.reverse()
        filtered = [a for a in anchors if any(h in a for h in APPENDIX_HINTS)]
        if filtered:
            return filtered

    fallback = [
        p.text.strip()
        for p in doc.paragraphs
        if p.text.strip() in ("附表", "年度重点工作开展情况表", "重点工作开展情况表")
    ]
    return fallback or None


def sniff_template_markers_from_doc(doc) -> dict:
    paragraphs = doc.paragraphs
    markers = normalise_markers(None)

    cover_title = _sniff_cover_title(paragraphs[:8])
    if cover_title:
        markers["cover_title_prefix"] = cover_title

    dept_ph = _sniff_department_placeholder(paragraphs[:8])
    if dept_ph:
        markers["department_placeholder_keywords"] = dept_ph

    notes_pf = _sniff_notes_prefix(paragraphs)
    if notes_pf:
        markers["notes_prefixes"] = notes_pf

    app_anc = _sniff_appendix_anchors(doc)
    if app_anc:
        markers["appendix_anchors"] = app_anc

    return markers


def _extract_sections_by_rules(doc, markers: dict) -> list[dict]:
    sections: list[dict] = []
    seen: set[str] = set()

    for para_idx, para in enumerate(doc.paragraphs):
        text = para.text.strip()
        if not text:
            continue
        if is_template_tail_start(text, markers):
            break

        number_label = ""
        title = ""
        m = SECTION_PATTERN.match(text)
        if m:
            number_label = m.group(1)
            title = m.group(2).strip()
        else:
            for kt in KNOWN_SECTION_TITLES:
                if text == kt or text.endswith(kt):
                    title = kt
                    break

        if not title or title in seen:
            continue

        seen.add(title)
        sort_order = len(sections) + 1
        sections.append(
            {
                "sort_order": sort_order,
                "number_label": number_label or default_section_number(sort_order),
                "title": title,
                "paragraph_index": para_idx,
            }
        )

    if not sections:
        cover_t = str(markers.get("cover_title_prefix") or "")
        defaults = KNOWN_WEEKLY_SECTIONS if "周" in cover_t else KNOWN_MONTHLY_SECTIONS
        sections = [
            {
                "sort_order": idx + 1,
                "number_label": default_section_number(idx + 1),
                "title": t,
                "paragraph_index": None,
            }
            for idx, t in enumerate(defaults)
        ]
    return sections


def extract_section_bodies_from_doc(
    doc,
    titles: list[str],
    markers: dict,
) -> dict[str, str]:
    """提取模板中各章节标题下的原始说明/提示文本（纯文本按换行拼接，遇备注或附表锚点即停）。"""
    paragraphs = doc.paragraphs
    located: list[tuple[str, int]] = []
    used_indices: set[int] = set()

    for title in titles:
        bare = clean_chapter_title(title)
        for idx, para in enumerate(paragraphs):
            if idx in used_indices:
                continue
            txt = para.text.strip()
            if not txt:
                continue
            if is_template_tail_start(txt, markers):
                break
            txt_bare = clean_chapter_title(txt)
            if (
                txt == title
                or (title and title in txt)
                or (bare and txt_bare == bare)
            ):
                located.append((title, idx))
                used_indices.add(idx)
                break

    located.sort(key=lambda item: item[1])
    bodies: dict[str, str] = {}
    for pos, (title, start) in enumerate(located):
        end = located[pos + 1][1] if pos + 1 < len(located) else len(paragraphs)
        lines: list[str] = []
        for para in paragraphs[start + 1 : end]:
            txt = para.text.strip()
            if not txt:
                continue
            if is_template_tail_start(txt, markers):
                break
            lines.append(txt)
        bodies[title] = "\n".join(lines)
    return bodies


def parse_docx_template_rules(docx_bytes: bytes) -> dict:
    """基于确定性规则嗅探公文 Word 母版章节、封面/备注/附表锚点、章节示例提示与五列附表。"""
    doc = _open_docx_bytes(docx_bytes)
    markers = sniff_template_markers_from_doc(doc)
    section_items = _extract_sections_by_rules(doc, markers)
    titles = [it["title"] for it in section_items]
    section_bodies = extract_section_bodies_from_doc(doc, titles, markers)
    has_tbl = find_task_table(doc) is not None

    out_markers = dict(markers)
    if any(v.strip() for v in section_bodies.values()):
        out_markers["section_bodies"] = section_bodies

    return {
        "mode": "rules",
        "sections": titles,
        "section_items": section_items,
        "markers": out_markers,
        "section_bodies": section_bodies,
        "has_task_table": has_tbl,
    }


def _validate_llm_sections(
    raw_sections: object,
    paragraphs: list[dict],
    index_to_text: dict[int, str],
) -> list[dict]:
    if not isinstance(raw_sections, list):
        return []

    validated: list[dict] = []
    seen_titles: set[str] = set()

    for item in raw_sections:
        raw_title = ""
        raw_num = ""
        p_idx: int | None = None

        if isinstance(item, dict):
            raw_title = str(item.get("title") or "").strip()
            raw_num = str(item.get("number_label") or "").strip()
            if item.get("paragraph_index") is not None:
                try:
                    p_idx = int(item["paragraph_index"])
                except (TypeError, ValueError):
                    continue
        elif isinstance(item, str):
            raw_title = item.strip()
        else:
            continue

        if not raw_title:
            continue
        stripped_title = re.sub(
            r"^[一二三四五六七八九十百]+[、.．]\s*", "", raw_title
        ).strip() or raw_title

        matched_idx: int | None = None
        eff_title = ""

        if p_idx is not None:
            para_text = index_to_text.get(p_idx)
            if para_text is not None and (
                stripped_title in para_text or raw_title in para_text
            ):
                matched_idx = p_idx
                eff_title = (
                    stripped_title if stripped_title in para_text else raw_title
                )
            elif 0 <= p_idx < len(paragraphs):
                alt = paragraphs[p_idx]
                if stripped_title in alt["text"] or raw_title in alt["text"]:
                    matched_idx = int(alt["index"])
                    eff_title = (
                        stripped_title if stripped_title in alt["text"] else raw_title
                    )
        else:
            for p in paragraphs:
                if stripped_title in p["text"] or raw_title in p["text"]:
                    matched_idx = int(p["index"])
                    eff_title = (
                        stripped_title if stripped_title in p["text"] else raw_title
                    )
                    break

        if matched_idx is None or not eff_title or eff_title in seen_titles:
            continue

        seen_titles.add(eff_title)
        sort_order = len(validated) + 1
        num_label = (
            raw_num
            if (raw_num and VALID_NUMBER_LABEL.match(raw_num))
            else default_section_number(sort_order)
        )
        validated.append(
            {
                "sort_order": sort_order,
                "number_label": num_label,
                "title": eff_title,
                "paragraph_index": matched_idx,
            }
        )

    return validated


def _validate_llm_markers(
    data: dict,
    cover_texts: list[str],
    all_texts: list[str],
) -> dict:
    markers: dict = {}

    cover = data.get("cover_title_prefix")
    if isinstance(cover, str) and cover.strip():
        pf = re.sub(r"[（(]模板[)）]\s*$", "", cover.strip()).strip() or cover.strip()
        if any(t.startswith(pf) or pf in t for t in cover_texts):
            markers["cover_title_prefix"] = pf

    keywords = data.get("department_placeholder_keywords")
    if isinstance(keywords, list):
        cleaned_kw = [
            str(x).strip()
            for x in keywords
            if str(x).strip() and any(str(x).strip() in t for t in all_texts)
        ]
        if cleaned_kw:
            markers["department_placeholder_keywords"] = cleaned_kw

    raw_notes = data.get("notes_prefixes")
    if raw_notes is None and data.get("notes_prefix") is not None:
        raw_notes = [data.get("notes_prefix")]
    if isinstance(raw_notes, str):
        raw_notes = [raw_notes]
    if isinstance(raw_notes, list):
        cleaned_notes = [
            str(x).strip()
            for x in raw_notes
            if str(x).strip() and any(t.startswith(str(x).strip()) for t in all_texts)
        ]
        if cleaned_notes:
            markers["notes_prefixes"] = cleaned_notes

    anchors = data.get("appendix_anchors")
    if isinstance(anchors, list):
        cleaned_anc = [
            str(x).strip()
            for x in anchors
            if str(x).strip()
            and any(
                t.startswith(str(x).strip()) or str(x).strip() == t for t in all_texts
            )
        ]
        if cleaned_anc:
            markers["appendix_anchors"] = cleaned_anc

    return markers


def parse_docx_template_llm(docx_bytes: bytes) -> dict:
    """调用平台大模型网关识别公文 Word 母版章节与锚点：
    - 严守 Fail-Loud 铁律：网关未配置、超时或异常直接向上抛出 LLMServiceError，零静默回退；
    - 严守原文逐字防幻觉校验：凡未在对应原文段落逐字出现的标题或锚点一律剔除，过滤后为空则抛 ValueError。
    """
    doc = _open_docx_bytes(docx_bytes)
    paragraphs: list[dict] = []
    for idx, para in enumerate(doc.paragraphs):
        txt = para.text.strip()
        if txt:
            paragraphs.append({"index": idx, "text": txt})
    if not paragraphs:
        raise ValueError("Word 模板中没有可识别的段落文本")

    table_header = ""
    if doc.tables and doc.tables[0].rows:
        table_header = " ".join(
            c.text.strip() for c in doc.tables[0].rows[0].cells if c.text.strip()
        )

    payload_paragraphs = paragraphs[:MAX_PARAGRAPHS_FOR_LLM]
    system_prompt = (
        "你是国企公文 Word 模板结构分析器。只做原文段落分类与锚点定位，"
        "严禁编造、改写或翻译任何文字。严格只输出合法 JSON 对象。"
    )
    user_prompt = (
        "下面是公文模板的带序号段落列表（index 为原文档段落序号）及首个表格表头。"
        "请识别正文章节标题以及封面/填表备注/附表定位锚点。\n\n"
        "严格输出如下 JSON 对象结构：\n"
        "{\n"
        '  "sections": [{"paragraph_index": 3, "number_label": "一", "title": "上月工作开展情况"}],\n'
        '  "cover_title_prefix": "月度工作情况汇报",\n'
        '  "department_placeholder_keywords": ["部门", "中心", "分公司"],\n'
        '  "notes_prefixes": ["备注："],\n'
        '  "appendix_anchors": ["附表", "年度重点工作开展情况表"]\n'
        "}\n\n"
        "约束规则：\n"
        "1. sections 仅包含正文一级章节标题（如「一、」「二、」），严禁将正文条目、备注说明、附表标题混入章节；\n"
        "2. title 必须是对应段落原文去掉「一、」编号前缀后的逐字子串，严禁任何改写或自造词；\n"
        "3. cover_title_prefix 必须是封面段落（前 8 段）某段原文前缀；\n"
        "4. notes_prefixes 与 appendix_anchors 的每一项都必须是某段原文的开头子串；\n"
        "5. department_placeholder_keywords 中的每个词都必须在封面部门占位段落原文中逐字出现。\n\n"
        f"段落列表：\n{json.dumps(payload_paragraphs, ensure_ascii=False)}\n\n"
        f"首个表格表头：{table_header or '（无）'}"
    )

    cgj = (
        call_gateway_json
        if call_gateway_json is not _ORIG_CALL_GATEWAY_JSON
        else _llm.call_gateway_json
    )
    data = cgj(
        system_prompt,
        user_prompt,
        expect_type=dict,
        temperature=0.0,
    )
    if not isinstance(data, dict):
        raise ValueError("大模型返回结构不是有效的 JSON 对象")

    index_to_text = {int(p["index"]): str(p["text"]) for p in paragraphs}
    all_texts = [str(p["text"]) for p in paragraphs]
    cover_texts = [str(p["text"]) for p in paragraphs if int(p["index"]) < 8] or all_texts[:8]

    section_items = _validate_llm_sections(data.get("sections"), paragraphs, index_to_text)
    if not section_items:
        raise ValueError("大模型未识别出模板原文中真实存在的正文章节，请检查模板内容或改用规则识别")

    validated_markers = _validate_llm_markers(data, cover_texts, all_texts)
    norm_markers = normalise_markers(validated_markers)
    titles = [it["title"] for it in section_items]
    section_bodies = extract_section_bodies_from_doc(doc, titles, norm_markers)
    has_tbl = find_task_table(doc) is not None

    out_markers = dict(norm_markers)
    if any(v.strip() for v in section_bodies.values()):
        out_markers["section_bodies"] = section_bodies

    return {
        "mode": "llm",
        "sections": titles,
        "section_items": section_items,
        "markers": out_markers,
        "section_bodies": section_bodies,
        "has_task_table": has_tbl,
    }


def _snapshot_run_rpr(paragraph):
    for run in paragraph.runs:
        rpr = run._element.find(qn("w:rPr"))
        if rpr is not None:
            tpl = deepcopy(rpr)
            for child in list(tpl):
                tag = child.tag.split("}")[-1]
                if tag in _RPR_BOLD_ITALIC_TAGS:
                    tpl.remove(child)
            return tpl
    return None


def _apply_run_rpr(run, rpr_template) -> None:
    if rpr_template is None:
        return
    existing = run._element.find(qn("w:rPr"))
    if existing is not None:
        run._element.remove(existing)
    run._element.insert(0, deepcopy(rpr_template))


def replace_paragraph_text_keep_rpr(
    paragraph,
    new_text: str,
    *,
    bold: bool | None = None,
    italic: bool | None = None,
) -> None:
    """替换段落文字并原位继承母版首 run 的 <w:rPr> 字体、字号与颜色属性。"""
    rpr_tpl = _snapshot_run_rpr(paragraph)
    paragraph.clear()
    run = paragraph.add_run(str(new_text or ""))
    _apply_run_rpr(run, rpr_tpl)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic


def _apply_official_run_font(
    run,
    font_name: str,
    size_pt: float = 16,
    *,
    bold: bool = False,
) -> None:
    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.bold = bold
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:hint"), "eastAsia")
    for attr in ("ascii", "hAnsi", "eastAsia", "cs"):
        rfonts.set(qn(f"w:{attr}"), font_name)


def _has_numbering(paragraph) -> bool:
    ppr = paragraph._p.pPr
    if ppr is None or ppr.numPr is None:
        return False
    num_id = ppr.numPr.find(qn("w:numId"))
    if num_id is not None and str(num_id.get(qn("w:val")) or "").strip() == "0":
        return False
    return True


def _paragraph_has_section_break(paragraph) -> bool:
    return bool(paragraph._p.xpath("./w:pPr/w:sectPr"))


def _remove_or_clear_paragraph(paragraph) -> None:
    """删除普通段落；若段落挂载了 <w:sectPr> 分节符，仅清空文字 run 以守护分节版式不丢失。"""
    if _paragraph_has_section_break(paragraph):
        paragraph.clear()
        return
    el = paragraph._element
    parent = el.getparent()
    if parent is not None:
        parent.remove(el)


def _insert_paragraph_after(paragraph):
    new_para = paragraph.insert_paragraph_before()
    paragraph._p.addnext(new_para._p)
    new_para.style = paragraph.style
    if paragraph._p.pPr is not None:
        ppr_copy = deepcopy(paragraph._p.pPr)
        # 新插入的正文段落绝不复制 <w:sectPr> 或 <w:numPr>，防止多出分节页或自动编号串位
        for tag_name in ("w:sectPr", "w:numPr"):
            found = ppr_copy.find(qn(tag_name))
            if found is not None:
                ppr_copy.remove(found)
        if new_para._p.pPr is not None:
            new_para._p.remove(new_para._p.pPr)
        new_para._p.insert(0, ppr_copy)
    return new_para


def _replace_cover_placeholders(
    doc,
    *,
    title: str,
    dept_name: str,
    period_subtitle: str,
    markers: dict,
    cover_limit: int,
) -> None:
    cover_prefix = str(markers.get("cover_title_prefix") or "").strip()
    dept_keywords = [str(k).strip() for k in (markers.get("department_placeholder_keywords") or []) if str(k).strip()]
    min_dept_hits = min(2, len(dept_keywords)) if dept_keywords else 0

    title_replaced = False
    period_replaced = False
    dept_replaced = False

    for para in doc.paragraphs[:cover_limit]:
        txt = para.text.strip()
        if not txt:
            continue

        if not title_replaced and (
            (cover_prefix and (txt.startswith(cover_prefix) or cover_prefix in txt))
            or any(k in txt for k in REPORT_TITLE_KEYWORDS)
        ):
            eff_title = title or cover_prefix or re.sub(r"[（(]模板[)）]\s*$", "", txt).strip()
            replace_paragraph_text_keep_rpr(para, eff_title)
            title_replaced = True
            continue

        if not period_replaced and period_subtitle and COVER_PERIOD_RE.match(txt):
            replace_paragraph_text_keep_rpr(para, period_subtitle)
            period_replaced = True
            continue

        if not dept_replaced and dept_name:
            hits = sum(1 for kw in dept_keywords if kw in txt)
            if (min_dept_hits and hits >= min_dept_hits) or any(
                k in txt for k in ("部门", "中心", "分公司", "填报单位")
            ):
                replace_paragraph_text_keep_rpr(para, dept_name)
                dept_replaced = True


def _locate_section_paragraph(
    doc,
    sec_title: str,
    markers: dict,
    *,
    min_index: int = 0,
) -> int | None:
    raw_clean = re.sub(r"^[一二三四五六七八九十百]+[、.．]\s*", "", str(sec_title or "").strip())
    bare = clean_chapter_title(raw_clean)
    for idx in range(min_index, len(doc.paragraphs)):
        txt = doc.paragraphs[idx].text.strip()
        if not txt:
            continue
        if is_template_tail_start(txt, markers):
            break
        txt_raw = re.sub(r"^[一二三四五六七八九十百]+[、.．]\s*", "", txt).strip()
        txt_bare = clean_chapter_title(txt)
        if (
            txt == sec_title
            or (raw_clean and (txt_raw == raw_clean or raw_clean in txt))
            or (bare and txt_bare == bare)
        ):
            return idx
    return None


def _find_tail_or_end_index(doc, start_idx: int, markers: dict) -> int:
    for idx in range(start_idx + 1, len(doc.paragraphs)):
        para = doc.paragraphs[idx]
        if is_template_tail_paragraph(para.text.strip(), markers):
            return idx
    return len(doc.paragraphs)


def _write_chapter_heading(paragraph, idx: int, sec_title: str) -> None:
    cleaned_title = clean_chapter_title(sec_title)
    num_label = default_section_number(idx + 1)
    display_heading = (
        cleaned_title if _has_numbering(paragraph) else f"{num_label}、{cleaned_title}"
    )
    replace_paragraph_text_keep_rpr(paragraph, display_heading, bold=False, italic=False)
    for run in paragraph.runs:
        _apply_official_run_font(run, "方正黑体_GBK", 16, bold=False)
    apply_exact_30pt_spacing(paragraph)


def _write_chapter_body(
    doc,
    start_idx: int,
    end_idx: int,
    body_text: str,
) -> None:
    lines = [
        _INSTRUCTION_PAREN_RE.sub("", ln).strip() or ln.strip()
        for ln in str(body_text or "").splitlines()
        if ln.strip()
    ]
    if not lines:
        lines = ["无。"]

    raw_existing = doc.paragraphs[start_idx + 1 : min(end_idx, len(doc.paragraphs))]
    # 若现有段落中含 <w:sectPr> 分节段落，停在该段落之前以守护横竖分节符
    existing = []
    for p in raw_existing:
        if _paragraph_has_section_break(p):
            break
        existing.append(p)

    ref_para = existing[0] if existing else doc.paragraphs[start_idx]
    body_rpr_fallback = _snapshot_run_rpr(ref_para)

    count = len(lines)
    targets = list(existing[:count])
    anchor = targets[-1] if targets else doc.paragraphs[start_idx]
    while len(targets) < count:
        inserted = _insert_paragraph_after(anchor)
        targets.append(inserted)
        anchor = inserted

    for extra_p in reversed(existing[count:]):
        _remove_or_clear_paragraph(extra_p)

    for target_p, ln in zip(targets, lines):
        snap_rpr = _snapshot_run_rpr(target_p)
        rpr_tpl = snap_rpr if snap_rpr is not None else body_rpr_fallback
        target_p.clear()
        if target_p._p.pPr is not None:
            num_pr = target_p._p.pPr.find(qn("w:numPr"))
            if num_pr is not None:
                target_p._p.pPr.remove(num_pr)
        if target_p.paragraph_format.first_line_indent is None:
            target_p.paragraph_format.first_line_indent = Pt(32)
        apply_exact_30pt_spacing(target_p)
        font_name, is_bold = classify_body_line_font(ln)
        run = target_p.add_run(ln)
        _apply_run_rpr(run, rpr_tpl)
        _apply_official_run_font(run, font_name, 16, bold=is_bold)


def _replace_sections_in_doc(doc, sections: dict, markers: dict) -> None:
    sec_entries = list((sections or {}).items())
    if not sec_entries:
        return

    tpl_rule_secs = _extract_sections_by_rules(doc, markers)
    tpl_indices = [
        it["paragraph_index"]
        for it in tpl_rule_secs
        if it.get("paragraph_index") is not None
    ]

    for idx, (sec_name, sec_text) in enumerate(sec_entries):
        start_idx = _locate_section_paragraph(doc, sec_name, markers)
        if start_idx is None and idx < len(tpl_indices):
            # 若用户在配置中微调了该章标题文字，回退按同序章节位置替换
            cand_idx = _locate_section_paragraph(
                doc, tpl_rule_secs[idx]["title"], markers
            )
            start_idx = cand_idx

        if start_idx is None:
            # 模板中不存在的新增章节：在尾部备注/附表前插入新章节标题与正文
            tail_idx = _find_tail_or_end_index(doc, 0, markers)
            if tail_idx < len(doc.paragraphs):
                h_para = doc.paragraphs[tail_idx].insert_paragraph_before()
            else:
                h_para = doc.add_paragraph()
            h_para.paragraph_format.first_line_indent = Pt(32)
            _write_chapter_heading(h_para, idx, sec_name)
            h_pos = next(
                (i for i, p in enumerate(doc.paragraphs) if p._p is h_para._p),
                len(doc.paragraphs) - 1,
            )
            _write_chapter_body(doc, h_pos, h_pos + 1, sec_text)
            continue

        _write_chapter_heading(doc.paragraphs[start_idx], idx, sec_name)

        # 查找下一章的段落位置作为本章正文上界
        end_idx = None
        for next_offset, (next_sec_name, _) in enumerate(sec_entries[idx + 1 :], start=1):
            n_idx = _locate_section_paragraph(
                doc, next_sec_name, markers, min_index=start_idx + 1
            )
            if n_idx is None and (idx + next_offset) < len(tpl_rule_secs):
                n_idx = _locate_section_paragraph(
                    doc,
                    tpl_rule_secs[idx + next_offset]["title"],
                    markers,
                    min_index=start_idx + 1,
                )
            if n_idx is not None and n_idx > start_idx:
                end_idx = n_idx
                break

        if end_idx is None:
            end_idx = _find_tail_or_end_index(doc, start_idx, markers)

        _write_chapter_body(doc, start_idx, end_idx, sec_text)


def strip_template_notes(doc, markers: dict) -> None:
    """剥离正文末尾到附表之间的「备注：...」填表说明块，同时无损保留任何隐藏分节符。"""
    notes_prefixes = [str(p).strip() for p in (markers.get("notes_prefixes") or []) if str(p).strip()]
    if not notes_prefixes:
        return

    in_notes = False
    to_remove = []
    for para in doc.paragraphs:
        txt = para.text.strip()
        if not in_notes:
            if any(txt.startswith(pf) for pf in notes_prefixes):
                in_notes = True
                to_remove.append(para)
            continue
        if is_appendix_boundary(txt, markers):
            break
        to_remove.append(para)

    for para in to_remove:
        _remove_or_clear_paragraph(para)


def _oxml_text(element) -> str:
    return "".join(node.text or "" for node in element.iter(qn("w:t")))


def _get_or_add_child(parent, tag_name: str):
    child = parent.find(qn(f"w:{tag_name}"))
    if child is None:
        child = OxmlElement(f"w:{tag_name}")
        parent.append(child)
    return child


def _move_section_type_to_schema_position(sect_pr, type_el) -> None:
    if type_el.getparent() is sect_pr:
        sect_pr.remove(type_el)
    insert_idx = 0
    ref_tags = {qn("w:headerReference"), qn("w:footerReference")}
    for idx, child in enumerate(sect_pr):
        if child.tag in ref_tags:
            insert_idx = idx + 1
            continue
        break
    sect_pr.insert(insert_idx, type_el)


def _set_section_properties(sect_pr, geometry: dict, break_type: str | None = None) -> None:
    if break_type:
        type_el = _get_or_add_child(sect_pr, "type")
        type_el.set(qn("w:val"), break_type)
        _move_section_type_to_schema_position(sect_pr, type_el)

    pg_sz = _get_or_add_child(sect_pr, "pgSz")
    pg_sz.set(qn("w:w"), str(geometry["width"]))
    pg_sz.set(qn("w:h"), str(geometry["height"]))
    if geometry["orient"]:
        pg_sz.set(qn("w:orient"), str(geometry["orient"]))
    elif qn("w:orient") in pg_sz.attrib:
        del pg_sz.attrib[qn("w:orient")]

    pg_mar = _get_or_add_child(sect_pr, "pgMar")
    for key, val in geometry["margins"].items():
        pg_mar.set(qn(f"w:{key}"), str(val))


def _find_appendix_start_index(children: list, table_idx: int, markers: dict) -> int:
    app_idx = table_idx
    for idx in range(table_idx - 1, -1, -1):
        child = children[idx]
        if child.tag != qn("w:p"):
            continue
        txt = _oxml_text(child).strip()
        if txt and is_appendix_boundary(txt, markers):
            app_idx = idx
            continue
        if txt:
            break
    return app_idx


def _section_break_before(body, children: list, appendix_idx: int):
    prev = children[appendix_idx - 1] if appendix_idx > 0 else None
    if prev is not None and prev.tag == qn("w:p"):
        sect_pr = prev.find(qn("w:pPr") + "/" + qn("w:sectPr"))
        if sect_pr is not None:
            return sect_pr

    para = OxmlElement("w:p")
    ppr = OxmlElement("w:pPr")
    sect_pr = OxmlElement("w:sectPr")
    ppr.append(sect_pr)
    para.append(ppr)
    body.insert(appendix_idx, para)
    return sect_pr


def _get_body_sect_pr(body):
    sect_pr = body.find(qn("w:sectPr"))
    if sect_pr is None:
        sect_pr = OxmlElement("w:sectPr")
        body.append(sect_pr)
    return sect_pr


def ensure_appendix_section(doc, markers: dict) -> None:
    """确保第 0 节正文为 A4 竖版、第 1 节附表在新页切换为 A4 横版。"""
    task_table = find_task_table(doc)
    if task_table is None:
        return

    body = doc.element.body
    children = list(body.iterchildren())
    table_idx = next(
        (idx for idx, child in enumerate(children) if child is task_table._tbl),
        None,
    )
    if table_idx is None:
        return

    appendix_idx = _find_appendix_start_index(children, table_idx, markers)
    break_sect_pr = _section_break_before(body, children, appendix_idx)
    _set_section_properties(break_sect_pr, A4_PORTRAIT_GEOM, break_type="nextPage")
    _set_section_properties(_get_body_sect_pr(body), A4_LANDSCAPE_GEOM)

    for index, section in enumerate(doc.sections):
        section.orientation = WD_ORIENT.PORTRAIT if index == 0 else WD_ORIENT.LANDSCAPE


def _render_table_for_spec(doc, tb: dict, period_type: str) -> None:
    render_mreport_table_by_layout(doc, tb)


def render_mreport_with_docx_template(
    tpl_docx_bytes: bytes,
    markers: dict | None,
    title: str,
    sections: dict,
    tables: list,
    *,
    dept_name: str = "",
    period_subtitle: str = "",
    period_type: str = "monthly",
) -> bytes:
    """基于上传的公文 .docx 母版高保真套打导出单部门周月报：
    - 原位继承母版封面样式、页眉、奇偶页脚页码；
    - 四章正文强制固定值 30 磅行距与黑体/楷体/仿宋四级公文字体规范；
    - 自动剥离「备注：...」说明块并守护竖版正文 -> 横版附表分节符；
    - 以标准五列合并公文附表替换母版占位表，非空配合附表自动续接在横版附表节中。
    """
    doc = _open_docx_bytes(tpl_docx_bytes)
    norm_markers = normalise_markers(markers)

    # 定位首章起始位置，限定封面替换范围不侵入正文
    tpl_secs = _extract_sections_by_rules(doc, norm_markers)
    first_sec_idx = next(
        (
            int(it["paragraph_index"])
            for it in tpl_secs
            if it.get("paragraph_index") is not None
        ),
        8,
    )
    cover_limit = min(8, max(first_sec_idx, 0))
    eff_title = (
        ("周度工作情况汇报" if period_type == "weekly" else "月度工作情况汇报")
        if (dept_name or period_subtitle)
        else (title or str(norm_markers.get("cover_title_prefix") or "月度工作情况汇报"))
    )
    _replace_cover_placeholders(
        doc,
        title=eff_title,
        dept_name=dept_name,
        period_subtitle=period_subtitle,
        markers=norm_markers,
        cover_limit=cover_limit,
    )

    _replace_sections_in_doc(doc, sections, norm_markers)
    strip_template_notes(doc, norm_markers)

    non_empty_tables = [
        tb for tb in (tables or []) if isinstance(tb, dict) and (tb.get("rows") or [])
    ]
    source_table = find_task_table(doc)

    if source_table is not None:
        if non_empty_tables:
            ensure_appendix_section(doc, norm_markers)
            # 渲染首张附表并原位替换母版占位附表
            _render_table_for_spec(doc, non_empty_tables[0], period_type)
            new_first_tbl = doc.tables[-1]
            source_table._tbl.addnext(new_first_tbl._tbl)
            source_table._tbl.getparent().remove(source_table._tbl)

            anchor_el = new_first_tbl._tbl
            for extra_tb in non_empty_tables[1:]:
                t_name = str(extra_tb.get("name") or "本月重点督办及在办例会任务进展表")
                p_tn = doc.add_paragraph()
                p_tn.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p_tn.paragraph_format.first_line_indent = Pt(0)
                p_tn.paragraph_format.space_before = Pt(12)
                p_tn.paragraph_format.space_after = Pt(8)
                _add_cn_run(p_tn, t_name, "方正小标宋_GBK", 22)
                anchor_el.addnext(p_tn._p)
                anchor_el = p_tn._p

                _render_table_for_spec(doc, extra_tb, period_type)
                extra_tbl = doc.tables[-1]
                anchor_el.addnext(extra_tbl._tbl)
                anchor_el = extra_tbl._tbl
        else:
            # 0 任务部门：移除母版占位空表与附表锚点标题，将页面收束为纯净竖版 A4 正文
            body = doc.element.body
            children = list(body.iterchildren())
            t_idx = next(
                (i for i, ch in enumerate(children) if ch is source_table._tbl),
                None,
            )
            if t_idx is not None:
                app_start = _find_appendix_start_index(children, t_idx, norm_markers)
                for ch in children[app_start : t_idx + 1]:
                    if ch.getparent() is body:
                        body.remove(ch)
                if app_start > 0 and children[app_start - 1].tag == qn("w:p"):
                    ppr = children[app_start - 1].find(qn("w:pPr"))
                    if ppr is not None:
                        sp = ppr.find(qn("w:sectPr"))
                        if sp is not None:
                            ppr.remove(sp)
            _set_section_properties(_get_body_sect_pr(body), A4_PORTRAIT_GEOM)
            for section in doc.sections:
                section.orientation = WD_ORIENT.PORTRAIT
    elif non_empty_tables:
        sec1 = doc.add_section(WD_SECTION.NEW_PAGE)
        sec1.orientation = WD_ORIENT.LANDSCAPE
        sec1.page_width = Mm(297)
        sec1.page_height = Mm(210)
        sec1.top_margin = Mm(31.8)
        sec1.bottom_margin = Mm(30.8)
        sec1.left_margin = Mm(25.4)
        sec1.right_margin = Mm(25.4)

        p_att = doc.add_paragraph()
        p_att.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p_att.paragraph_format.first_line_indent = Pt(0)
        p_att.paragraph_format.space_before = Pt(0)
        p_att.paragraph_format.space_after = Pt(6)
        _add_cn_run(p_att, "附表", "方正黑体_GBK", 16)

        for tb_i, tb in enumerate(non_empty_tables):
            t_name = str(
                tb.get("name")
                or ("重点工作开展情况表" if period_type == "weekly" else "年度重点工作开展情况表")
            )
            p_tn = doc.add_paragraph()
            p_tn.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_tn.paragraph_format.first_line_indent = Pt(0)
            p_tn.paragraph_format.space_before = Pt(12 if tb_i > 0 else 2)
            p_tn.paragraph_format.space_after = Pt(8)
            _add_cn_run(p_tn, t_name, "方正小标宋_GBK", 22)
            _render_table_for_spec(doc, tb, period_type)

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def normalize_task_match_key(value: str) -> str:
    """归一化任务内容匹配键（忽略换行、全半角空白差异）。"""
    return "".join(str(value or "").split())


def parse_filled_department_docx(
    docx_bytes: bytes,
    section_order: list[str],
) -> dict:
    """解析线下编辑后的部门周月报 .docx：
    1) 按 section_order 提取各章正文文本；
    2) 扫描全部五列公文附表提取第 5 列「工作进展」，按归一化任务内容（col3）建立映射。
    """
    doc = _open_docx_bytes(docx_bytes)
    markers = sniff_template_markers_from_doc(doc)
    paragraphs = doc.paragraphs

    # 定位所有一级章节标题在文档中的位置（含 section_order 与其他「一、」标题）
    located_targets: list[tuple[str, int]] = []
    all_heading_indices: set[int] = set()

    for idx, para in enumerate(paragraphs):
        txt = para.text.strip()
        if not txt:
            continue
        if is_template_tail_start(txt, markers):
            break
        if SECTION_PATTERN.match(txt) or txt in KNOWN_SECTION_TITLES:
            all_heading_indices.add(idx)

    used_para_idx: set[int] = set()
    for sec_name in section_order or []:
        raw_clean = re.sub(
            r"^[一二三四五六七八九十百]+[、.．]\s*", "", str(sec_name or "").strip()
        )
        bare = clean_chapter_title(raw_clean)
        for idx, para in enumerate(paragraphs):
            if idx in used_para_idx:
                continue
            txt = para.text.strip()
            if not txt:
                continue
            if is_template_tail_start(txt, markers):
                break
            txt_raw = re.sub(r"^[一二三四五六七八九十百]+[、.．]\s*", "", txt).strip()
            txt_bare = clean_chapter_title(txt)
            if (
                txt == sec_name
                or (raw_clean and (txt_raw == raw_clean or txt.endswith(raw_clean)))
                or (bare and txt_bare == bare)
            ):
                located_targets.append((sec_name, idx))
                used_para_idx.add(idx)
                all_heading_indices.add(idx)
                break

    sorted_headings = sorted(all_heading_indices)
    parsed_sections: dict[str, str] = {}
    for sec_name, start_idx in located_targets:
        next_headings = [h for h in sorted_headings if h > start_idx]
        end_idx = next_headings[0] if next_headings else len(paragraphs)
        lines: list[str] = []
        for para in paragraphs[start_idx + 1 : end_idx]:
            txt = para.text.strip()
            if not txt:
                continue
            if is_template_tail_start(txt, markers) or txt in (
                "附表",
                "年度重点工作开展情况表",
                "附表1 · 年度重点工作开展情况表",
                "附表1 · 年度重点工作任务",
                "重点工作开展情况表",
                "本月重点督办及在办例会任务进展表",
                "附表2 · 本月重点督办及在办例会任务进展表",
                "附表2 · 周月会部署任务",
                "配合重点工作开展情况表",
            ):
                break
            lines.append(txt)
        parsed_sections[sec_name] = "\n".join(lines)

    progress_by_col3: dict[str, str] = {}
    extracted_rows: list[dict] = []
    skip_header_tokens = {"工作任务", "任务内容", "工作要求", "具体事项"}

    for ti, table in enumerate(doc.tables):
        if len(table.rows) < 2 or len(table.columns) < 5:
            continue
        hdr_cells = [c.text.strip() for c in table.rows[0].cells]
        hdr_join = " ".join(hdr_cells)
        if not any(k in hdr_join for k in ("工作进展", "配合进展", "执行情况", "完成情况", "工作任务", "任务内容")):
            continue

        # 兼容年度 7 列（工作要求=3, 工作进展=6）、周月会 5 列（工作任务=1, 工作进展=4）与历史 5 列附表
        col3_idx = 2
        col5_idx = len(hdr_cells) - 1
        found_explicit_title = False
        for ci, h_txt in enumerate(hdr_cells):
            if h_txt in ("任务内容", "工作要求", "具体事项"):
                col3_idx = ci
                found_explicit_title = True
            elif h_txt in ("工作进展", "配合进展", "执行情况", "完成情况"):
                col5_idx = ci
        if not found_explicit_title and "工作任务" in hdr_cells and "分项指标" not in hdr_cells:
            col3_idx = hdr_cells.index("工作任务")

        for row in table.rows[1:]:
            vals = [c.text.strip() for c in row.cells]
            if len(vals) <= max(col3_idx, col5_idx) or not any(vals):
                continue
            c3 = vals[col3_idx]
            c5 = vals[col5_idx]
            if not c3 or c3 in skip_header_tokens:
                continue
            if vals[0] == "无" and not c3 and not c5:
                continue
            norm_c3 = normalize_task_match_key(c3)
            if not norm_c3:
                continue
            extracted_rows.append(
                {
                    "table_index": ti,
                    "col1": vals[0],
                    "col2": vals[1] if len(vals) > 1 else "",
                    "col3": c3,
                    "col4": vals[3] if len(vals) > 3 else "",
                    "col5": c5,
                    "norm_col3": norm_c3,
                }
            )
            if c5:
                progress_by_col3[norm_c3] = c5

    return {
        "sections": parsed_sections,
        "progress_by_col3": progress_by_col3,
        "table_rows": extracted_rows,
    }
