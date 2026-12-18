"""督办 2.5 公文双节版式 Word 导出（竖版 A4 四章正文 + 横版 A4 五列合并附表）。"""

import io
import re

import docx
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt

_CN_NUMS = ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十"]
_HEADING_LINE_RE = re.compile(r"^[一二三四五六七八九十百]+[、.．]")
_SUBHEADING_LINE_RE = re.compile(r"^[（(][一二三四五六七八九十百]+[）)]")
_ASPECT_LINE_RE = re.compile(r"^\d+[.、．].*方面")
_INSTRUCTION_PAREN_RE = re.compile(
    r"[（(]\s*(?:原则上[^）)]*|[^）)]*(?:整体篇幅|字数不|填写说明|选填|必填)[^）)]*)[)）]"
)


def clean_chapter_title(raw_title: str) -> str:
    """剥离章节标题前缀编号与模板填表说明括号（如「（原则上内容不少于整体篇幅40%）」）。"""
    text = re.sub(r"^[一二三四五六七八九十百]+[、.．]\s*", "", str(raw_title or "").strip())
    text = _INSTRUCTION_PAREN_RE.sub("", text)
    return text.strip()


def apply_exact_30pt_spacing(para) -> None:
    """设置国企公文正文标准固定值 30 磅行距。"""
    para.paragraph_format.line_spacing = Pt(30)
    para.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY


def classify_body_line_font(line: str) -> tuple[str, bool]:
    """按四级公文字体层级判定段落字体与加粗：
    - 一级「一、」：方正黑体_GBK 16pt
    - 二级「（一）」：方正楷体_GBK 16pt
    - 三级方面小标题「1.××方面」：方正仿宋_GBK 16pt 加粗
    - 四级及常规正文：方正仿宋_GBK 16pt
    """
    stripped = str(line or "").strip()
    if _HEADING_LINE_RE.match(stripped):
        return "方正黑体_GBK", False
    if _SUBHEADING_LINE_RE.match(stripped):
        return "方正楷体_GBK", False
    if _ASPECT_LINE_RE.match(stripped):
        return "方正仿宋_GBK", True
    return "方正仿宋_GBK", False


def _attach_official_page_footer(section) -> None:
    """为公文节添加「- 1 -」方正仿宋_GBK 3号（16pt）动态页码页脚。"""
    footer = section.footer
    footer.is_linked_to_previous = False
    fp = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
    fp.text = ""
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fp.paragraph_format.first_line_indent = Pt(0)
    fp.paragraph_format.space_before = Pt(0)
    fp.paragraph_format.space_after = Pt(0)

    _add_cn_run(fp, "- ", "方正仿宋_GBK", 16)

    r_begin = _add_cn_run(fp, "", "方正仿宋_GBK", 16)
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    r_begin._r.append(fld_begin)

    r_instr = _add_cn_run(fp, "", "方正仿宋_GBK", 16)
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    r_instr._r.append(instr)

    r_sep = _add_cn_run(fp, "", "方正仿宋_GBK", 16)
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    r_sep._r.append(fld_sep)

    _add_cn_run(fp, "1", "方正仿宋_GBK", 16)

    r_end = _add_cn_run(fp, "", "方正仿宋_GBK", 16)
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    r_end._r.append(fld_end)

    _add_cn_run(fp, " -", "方正仿宋_GBK", 16)


def _add_cn_run(
    para,
    text: str,
    font_name: str,
    size_pt: float,
    *,
    bold: bool = False,
):
    run = para.add_run(text)
    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.bold = bold
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.get_or_add_rFonts()
    rfonts.set(qn("w:eastAsia"), font_name)
    rfonts.set(qn("w:ascii"), font_name)
    rfonts.set(qn("w:hAnsi"), font_name)
    return run


def _set_cell_content(
    cell,
    text: str,
    *,
    font_name: str = "宋体",
    size_pt: float = 12,
    bold: bool = False,
    align=WD_ALIGN_PARAGRAPH.LEFT,
):
    cell.text = ""
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    p = cell.paragraphs[0]
    p.alignment = align
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.first_line_indent = Pt(0)
    _add_cn_run(p, str(text or ""), font_name, size_pt, bold=bold)


def _mark_docx_row_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    if tr_pr.find(qn("w:tblHeader")) is None:
        tr_pr.append(OxmlElement("w:tblHeader"))
    if tr_pr.find(qn("w:cantSplit")) is None:
        tr_pr.append(OxmlElement("w:cantSplit"))


def _mark_docx_row_no_split(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    if tr_pr.find(qn("w:cantSplit")) is None:
        tr_pr.append(OxmlElement("w:cantSplit"))


def _ensure_docx_table_borders(table) -> None:
    """显式写入 <w:tblBorders> 细黑框线，兼容缺失英文 'Table Grid' 样式的中文 WPS/Word 公文母版。"""
    tbl_pr = table._tbl.tblPr
    borders = tbl_pr.find(qn("w:tblBorders"))
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        before_tags = {qn("w:tblLayout"), qn("w:tblCellMar"), qn("w:tblLook")}
        inserted = False
        for idx, child in enumerate(tbl_pr):
            if child.tag in before_tags:
                tbl_pr.insert(idx, borders)
                inserted = True
                break
        if not inserted:
            tbl_pr.append(borders)
    for b_name in ("top", "left", "bottom", "right", "insideH", "insideV"):
        b_el = borders.find(qn(f"w:{b_name}"))
        if b_el is None:
            b_el = OxmlElement(f"w:{b_name}")
            borders.append(b_el)
        b_el.set(qn("w:val"), "single")
        b_el.set(qn("w:sz"), "6")
        b_el.set(qn("w:space"), "0")
        b_el.set(qn("w:color"), "000000")


def _render_official_5col_table(doc, rows: list[dict]) -> None:
    # 横版 A4 正文版心宽 246.2mm：列宽总计 246mm，保证「牵头部门（中心）」8 字单行不断词且一二级分类 4 字不断行
    col_widths = [Mm(22), Mm(24), Mm(92), Mm(38), Mm(70)]
    table = doc.add_table(rows=1 + len(rows), cols=5)
    try:
        table.style = "Table Grid"
    except KeyError:
        pass
    _ensure_docx_table_borders(table)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False

    for ci, w in enumerate(col_widths):
        table.columns[ci].width = w

    # 表头行：第 0~2 列合并写入「工作任务」，第 3 列「牵头部门（中心）」，第 4 列「工作进展」
    _mark_docx_row_header(table.rows[0])
    hdr = table.rows[0].cells
    for ci, w in enumerate(col_widths):
        hdr[ci].width = w
    hdr[1].text = ""
    hdr[2].text = ""
    merged_task_hdr = hdr[0].merge(hdr[2])
    merged_task_hdr.width = Mm(22 + 24 + 92)
    _set_cell_content(
        merged_task_hdr,
        "工作任务",
        font_name="宋体",
        size_pt=12,
        bold=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
    )
    _set_cell_content(
        hdr[3],
        "牵头部门（中心）",
        font_name="宋体",
        size_pt=12,
        bold=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
    )
    _set_cell_content(
        hdr[4],
        "工作进展",
        font_name="宋体",
        size_pt=12,
        bold=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
    )

    norm_rows: list[dict] = []
    for ri, row in enumerate(rows, start=1):
        _mark_docx_row_no_split(table.rows[ri])
        c1 = str(row.get("col1") if "col1" in row else row.get("Ⅰ级分类", "") or "")
        c2 = str(row.get("col2") if "col2" in row else row.get("Ⅱ级分类", "") or "")
        c3 = str(row.get("col3") if "col3" in row else row.get("任务内容", "") or "")
        c4 = str(row.get("col4") if "col4" in row else row.get("牵头部门（中心）", "") or "")
        c5 = str(row.get("col5") if "col5" in row else row.get("工作进展", "") or "")
        gk = str(row.get("group_kind") or ("meeting" if c2.isdigit() else "annual"))
        norm_rows.append({"col1": c1, "col2": c2, "col3": c3, "col4": c4, "col5": c5, "group_kind": gk})

        rcells = table.rows[ri].cells
        for ci, w in enumerate(col_widths):
            rcells[ci].width = w
        _set_cell_content(rcells[0], c1, align=WD_ALIGN_PARAGRAPH.CENTER)
        _set_cell_content(rcells[1], c2, align=WD_ALIGN_PARAGRAPH.CENTER)
        _set_cell_content(rcells[2], c3, align=WD_ALIGN_PARAGRAPH.LEFT)
        _set_cell_content(rcells[3], c4, align=WD_ALIGN_PARAGRAPH.CENTER)
        _set_cell_content(rcells[4], c5, align=WD_ALIGN_PARAGRAPH.LEFT)

    # 第 0 列相邻相同 col1 纵向单元格合并
    total_data = len(norm_rows)
    start = 0
    while start < total_data:
        val1 = norm_rows[start]["col1"].strip()
        end = start + 1
        while end < total_data and val1 and norm_rows[end]["col1"].strip() == val1:
            end += 1
        if end - start > 1:
            for r_clear in range(start + 1, end):
                table.cell(r_clear + 1, 0).text = ""
            m_cell = table.cell(start + 1, 0).merge(table.cell(end, 0))
            _set_cell_content(m_cell, norm_rows[start]["col1"], align=WD_ALIGN_PARAGRAPH.CENTER)
        start = end

    # 第 1 列：group_kind == "annual" 且相邻 (col1, col2) 相同时纵向单元格合并
    start = 0
    while start < total_data:
        r_s = norm_rows[start]
        end = start + 1
        if r_s["group_kind"] == "annual" and r_s["col1"].strip() and r_s["col2"].strip():
            while (
                end < total_data
                and norm_rows[end]["group_kind"] == "annual"
                and norm_rows[end]["col1"].strip() == r_s["col1"].strip()
                and norm_rows[end]["col2"].strip() == r_s["col2"].strip()
            ):
                end += 1
            if end - start > 1:
                for r_clear in range(start + 1, end):
                    table.cell(r_clear + 1, 1).text = ""
                m_cell = table.cell(start + 1, 1).merge(table.cell(end, 1))
                _set_cell_content(m_cell, r_s["col2"], align=WD_ALIGN_PARAGRAPH.CENTER)
        start = end


def _render_annual_7col_table(doc, rows: list[dict]) -> None:
    """渲染 7 列横版 A4《年度重点工作任务》附表（序号 | 工作任务 | 分项指标 | 工作要求 | 完成标准 | 牵头部门（中心） | 工作进展），
    相邻相同「工作任务」与「分项指标」自动纵向合并单元格。"""
    headers = ["序号", "工作任务", "分项指标", "工作要求", "完成标准", "牵头部门（中心）", "工作进展"]
    col_widths = [Mm(12), Mm(24), Mm(24), Mm(50), Mm(48), Mm(28), Mm(60)]
    table = doc.add_table(rows=1 + len(rows), cols=7)
    try:
        table.style = "Table Grid"
    except KeyError:
        pass
    _ensure_docx_table_borders(table)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    _mark_docx_row_header(table.rows[0])
    for ci, (h_txt, w) in enumerate(zip(headers, col_widths, strict=True)):
        table.columns[ci].width = w
        table.rows[0].cells[ci].width = w
        _set_cell_content(
            table.rows[0].cells[ci],
            h_txt,
            font_name="宋体",
            size_pt=11,
            bold=True,
            align=WD_ALIGN_PARAGRAPH.CENTER,
        )

    norm_rows: list[dict] = []
    for ri, row in enumerate(rows, start=1):
        _mark_docx_row_no_split(table.rows[ri])
        seq_s = str(row.get("seq") or row.get("序号") or ri)
        c1 = str(row.get("col1") if "col1" in row else (row.get("工作任务") or row.get("Ⅰ级分类") or ""))
        c2 = str(row.get("col2") if "col2" in row else (row.get("分项指标") or row.get("Ⅱ级分类") or ""))
        c3 = str(row.get("col3") if "col3" in row else (row.get("工作要求") or row.get("任务内容") or ""))
        std = str(row.get("standard") if "standard" in row else (row.get("完成标准") or ""))
        c4 = str(row.get("col4") if "col4" in row else (row.get("牵头部门（中心）") or ""))
        c5 = str(row.get("col5") if "col5" in row else (row.get("工作进展") or ""))
        norm_rows.append({"col1": c1, "col2": c2})
        vals = [seq_s, c1, c2, c3, std, c4, c5]
        aligns = [
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.LEFT,
        ]
        rcells = table.rows[ri].cells
        for ci, (v, w, al) in enumerate(zip(vals, col_widths, aligns, strict=True)):
            rcells[ci].width = w
            _set_cell_content(rcells[ci], v, font_name="宋体", size_pt=10.5, align=al)

    total_data = len(norm_rows)
    start = 0
    while start < total_data:
        v1 = norm_rows[start]["col1"].strip()
        end = start + 1
        while end < total_data and v1 and norm_rows[end]["col1"].strip() == v1:
            end += 1
        if end - start > 1:
            for r_clear in range(start + 1, end):
                table.cell(r_clear + 1, 1).text = ""
            m_cell = table.cell(start + 1, 1).merge(table.cell(end, 1))
            _set_cell_content(m_cell, norm_rows[start]["col1"], font_name="宋体", size_pt=10.5, align=WD_ALIGN_PARAGRAPH.CENTER)
        start = end

    start = 0
    while start < total_data:
        v1 = norm_rows[start]["col1"].strip()
        v2 = norm_rows[start]["col2"].strip()
        end = start + 1
        while (
            end < total_data
            and v1
            and v2
            and norm_rows[end]["col1"].strip() == v1
            and norm_rows[end]["col2"].strip() == v2
        ):
            end += 1
        if end - start > 1:
            for r_clear in range(start + 1, end):
                table.cell(r_clear + 1, 2).text = ""
            m_cell = table.cell(start + 1, 2).merge(table.cell(end, 2))
            _set_cell_content(m_cell, norm_rows[start]["col2"], font_name="宋体", size_pt=10.5, align=WD_ALIGN_PARAGRAPH.CENTER)
        start = end


def _render_meeting_5col_table(doc, rows: list[dict]) -> None:
    """渲染 5 列横版 A4《周月会部署任务》附表（序号 | 工作任务 | 完成标准 | 牵头部门（中心） | 工作进展）。"""
    headers = ["序号", "工作任务", "完成标准", "牵头部门（中心）", "工作进展"]
    col_widths = [Mm(14), Mm(64), Mm(62), Mm(32), Mm(74)]
    table = doc.add_table(rows=1 + len(rows), cols=5)
    try:
        table.style = "Table Grid"
    except KeyError:
        pass
    _ensure_docx_table_borders(table)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    _mark_docx_row_header(table.rows[0])
    for ci, (h_txt, w) in enumerate(zip(headers, col_widths, strict=True)):
        table.columns[ci].width = w
        table.rows[0].cells[ci].width = w
        _set_cell_content(
            table.rows[0].cells[ci],
            h_txt,
            font_name="宋体",
            size_pt=11,
            bold=True,
            align=WD_ALIGN_PARAGRAPH.CENTER,
        )

    for ri, row in enumerate(rows, start=1):
        _mark_docx_row_no_split(table.rows[ri])
        seq_s = str(row.get("seq") or row.get("序号") or ri)
        c3 = str(row.get("col3") if "col3" in row else (row.get("工作任务") or row.get("任务内容") or ""))
        std = str(row.get("standard") if "standard" in row else (row.get("完成标准") or ""))
        c4 = str(row.get("col4") if "col4" in row else (row.get("牵头部门（中心）") or ""))
        c5 = str(row.get("col5") if "col5" in row else (row.get("工作进展") or ""))
        vals = [seq_s, c3, std, c4, c5]
        aligns = [
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.LEFT,
        ]
        rcells = table.rows[ri].cells
        for ci, (v, w, al) in enumerate(zip(vals, col_widths, aligns, strict=True)):
            rcells[ci].width = w
            _set_cell_content(rcells[ci], v, font_name="宋体", size_pt=10.5, align=al)


def render_mreport_table_by_layout(doc, tb: dict) -> None:
    """按附表 layout 统一渲染标准公文 Word 附表（年度 7 列 / 周月会 5 列 / 兼容旧 5 列 / 通用表）。"""
    rows = tb.get("rows") or []
    layout = str(tb.get("layout") or "").strip()
    if layout == "annual_7col":
        _render_annual_7col_table(doc, rows)
    elif layout == "meeting_5col":
        _render_meeting_5col_table(doc, rows)
    elif layout == "official_5col" or (rows and isinstance(rows[0], dict) and "col1" in rows[0]):
        _render_official_5col_table(doc, rows)
    else:
        _render_generic_table(doc, tb.get("columns") or [], rows)


def _render_generic_table(doc, cols: list[str], rows: list[dict]) -> None:
    ncols = max(1, len(cols))
    weights = [
        3.2 if any(k in str(c) for k in ("内容", "进展", "标准", "说明", "描述")) else 1.2
        for c in (cols or [""])
    ]
    total_w = sum(weights) or 1.0
    col_widths = [Mm(round(246.0 * w / total_w, 1)) for w in weights]
    table = doc.add_table(rows=1 + len(rows), cols=ncols)
    try:
        table.style = "Table Grid"
    except KeyError:
        pass
    _ensure_docx_table_borders(table)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    _mark_docx_row_header(table.rows[0])
    for ci, col_name in enumerate(cols):
        table.columns[ci].width = col_widths[ci]
        table.rows[0].cells[ci].width = col_widths[ci]
        _set_cell_content(
            table.rows[0].cells[ci],
            col_name,
            font_name="宋体",
            size_pt=12,
            bold=True,
            align=WD_ALIGN_PARAGRAPH.CENTER,
        )
    for ri, row in enumerate(rows, start=1):
        _mark_docx_row_no_split(table.rows[ri])
        for ci, col_name in enumerate(cols):
            table.rows[ri].cells[ci].width = col_widths[ci]
            is_short = any(k in str(col_name) for k in ("编号", "序号", "时限", "状态", "部门"))
            _set_cell_content(
                table.rows[ri].cells[ci],
                str(row.get(col_name, "") or ""),
                font_name="宋体",
                size_pt=12,
                align=WD_ALIGN_PARAGRAPH.CENTER if is_short else WD_ALIGN_PARAGRAPH.LEFT,
            )


def export_mreport_docx(
    title: str,
    sections: dict,
    tables: list,
    *,
    dept_name: str = "",
    period_subtitle: str = "",
    period_type: str = "monthly",
) -> bytes:
    """渲染 1:1 国企标准公文双节版式 Word：
    - 第 0 节：竖版 A4（210mm × 297mm），小标宋 22pt 标题 + 仿宋 16pt 期次与部门署名 + 四章黑体/仿宋正文；
    - 第 1 节：当附表非空时新增横版 A4（297mm × 210mm），5 列合并表头（工作任务 colspan=3）+ 一二级分类纵向合并。
    """
    doc = docx.Document()

    # 第 0 节：正文（竖版 A4 210mm × 297mm）
    sec0 = doc.sections[0]
    sec0.orientation = WD_ORIENT.PORTRAIT
    sec0.page_width = Mm(210)
    sec0.page_height = Mm(297)
    sec0.top_margin = Mm(25.4)
    sec0.bottom_margin = Mm(25.4)
    sec0.left_margin = Mm(31.8)
    sec0.right_margin = Mm(30.8)
    _attach_official_page_footer(sec0)

    main_title = (
        ("周度工作情况汇报" if period_type == "weekly" else "月度工作情况汇报")
        if (dept_name or period_subtitle)
        else (title or "月度工作情况汇报")
    )
    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title.paragraph_format.space_before = Pt(0)
    p_title.paragraph_format.space_after = Pt(6)
    _add_cn_run(p_title, main_title, "方正小标宋_GBK", 22)

    if period_subtitle:
        p_sub = doc.add_paragraph()
        p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_sub.paragraph_format.space_before = Pt(0)
        p_sub.paragraph_format.space_after = Pt(4)
        apply_exact_30pt_spacing(p_sub)
        _add_cn_run(p_sub, period_subtitle, "方正仿宋_GBK", 16)

    if dept_name:
        p_dept = doc.add_paragraph()
        p_dept.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_dept.paragraph_format.space_before = Pt(0)
        p_dept.paragraph_format.space_after = Pt(14)
        apply_exact_30pt_spacing(p_dept)
        _add_cn_run(p_dept, dept_name, "方正仿宋_GBK", 16)

    for idx, (sec_name, sec_text) in enumerate((sections or {}).items()):
        clean_name = clean_chapter_title(sec_name)
        num_prefix = _CN_NUMS[idx] if idx < len(_CN_NUMS) else str(idx + 1)
        p_h = doc.add_paragraph()
        p_h.paragraph_format.first_line_indent = Pt(32)
        p_h.paragraph_format.space_before = Pt(0)
        p_h.paragraph_format.space_after = Pt(0)
        apply_exact_30pt_spacing(p_h)
        _add_cn_run(p_h, f"{num_prefix}、{clean_name}", "方正黑体_GBK", 16)

        lines = [
            ln.strip()
            for ln in str(sec_text or "").splitlines()
            if ln.strip()
        ]
        if not lines:
            lines = ["无。"]
        for ln in lines:
            cleaned_ln = _INSTRUCTION_PAREN_RE.sub("", ln).strip() or ln
            p_b = doc.add_paragraph()
            p_b.paragraph_format.first_line_indent = Pt(32)
            p_b.paragraph_format.space_before = Pt(0)
            p_b.paragraph_format.space_after = Pt(0)
            apply_exact_30pt_spacing(p_b)
            font_name, is_bold = classify_body_line_font(cleaned_ln)
            _add_cn_run(p_b, cleaned_ln, font_name, 16, bold=is_bold)

    # 第 1 节：附表（当主办或配合附表至少有 1 行数据时新增横版 A4）
    non_empty_tables = [
        tb for tb in (tables or []) if isinstance(tb, dict) and (tb.get("rows") or [])
    ]
    if non_empty_tables:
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
            t_name = str(tb.get("name") or ("重点工作开展情况表" if period_type == "weekly" else "年度重点工作开展情况表"))
            p_tn = doc.add_paragraph()
            p_tn.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_tn.paragraph_format.first_line_indent = Pt(0)
            p_tn.paragraph_format.space_before = Pt(12 if tb_i > 0 else 2)
            p_tn.paragraph_format.space_after = Pt(8)
            _add_cn_run(p_tn, t_name, "方正小标宋_GBK", 22)

            render_mreport_table_by_layout(doc, tb)

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


MASTER_MREPORT_SECTION_TITLES = [
    "一、本期总体完成情况",
    "二、重点亮点工作成效",
    "三、存在问题与滞后风险",
    "四、下期重点工作安排",
]

_MASTER_SECTION_ALIASES = {
    "一、本期总体完成情况": (
        "一、本期总体完成情况",
        "本期总体完成情况",
        "总体完成情况",
    ),
    "二、重点亮点工作成效": (
        "二、重点亮点工作成效",
        "二、重点亮点工作",
        "重点亮点工作成效",
        "重点亮点工作",
    ),
    "三、存在问题与滞后风险": (
        "三、存在问题与滞后风险",
        "三、存在问题及滞后风险",
        "存在问题与滞后风险",
        "存在问题及建议",
    ),
    "四、下期重点工作安排": (
        "四、下期重点工作安排",
        "四、下阶段重点工作安排",
        "下期重点工作安排",
        "下阶段重点工作安排",
    ),
}


def normalize_master_sections(raw_sections: dict | None) -> dict[str, str]:
    """将公司级综合总报告四章字典归一化为标准四章标题键名（兼容无前缀或近义键名）。"""
    src = raw_sections if isinstance(raw_sections, dict) else {}
    cleaned_src = {str(k or "").strip(): str(v or "").strip() for k, v in src.items() if str(k or "").strip()}
    bare_src = {clean_chapter_title(k): v for k, v in cleaned_src.items()}
    prefix_src = {}
    for k, v in cleaned_src.items():
        m = re.match(r"^([一二三四])[、.．]", k)
        if m:
            prefix_src[m.group(1)] = v

    out: dict[str, str] = {}
    for idx, canonical in enumerate(MASTER_MREPORT_SECTION_TITLES):
        val = ""
        for alias in _MASTER_SECTION_ALIASES.get(canonical, (canonical,)):
            if alias in cleaned_src and cleaned_src[alias]:
                val = cleaned_src[alias]
                break
            alias_bare = clean_chapter_title(alias)
            if alias_bare in bare_src and bare_src[alias_bare]:
                val = bare_src[alias_bare]
                break
        if not val and idx < len(_CN_NUMS) and _CN_NUMS[idx] in prefix_src:
            val = prefix_src[_CN_NUMS[idx]]
        out[canonical] = val
    return out


def export_master_mreport_docx(
    title: str,
    master_sections: dict | None,
    *,
    annual_rows: list[dict] | None = None,
    meeting_rows: list[dict] | None = None,
    tables: list[dict] | None = None,
    org_name: str = "",
    period_subtitle: str = "",
    period_type: str = "monthly",
) -> bytes:
    """渲染《公司级综合总报告.docx》标准公文双节版式 Word：
    - 第 0 节：竖版 A4，方正小标宋 22pt 标题 + 仿宋 16pt 期次/单位署名 + 30pt 固定行距四级公文字体四章综合正文 + 页码页脚；
    - 第 1 节：横版 A4，全公司五列合并汇总总表（年度重点工作总体推进情况表 + 例会及临时重点工作总体推进情况表）。
    """
    norm_secs = normalize_master_sections(master_sections)
    resolved_tables: list[dict] = []
    if tables:
        resolved_tables = [
            tb for tb in tables if isinstance(tb, dict) and (tb.get("rows") or [])
        ]
    else:
        if annual_rows:
            resolved_tables.append(
                {
                    "name": (
                        "重点工作总体推进情况表"
                        if period_type == "weekly"
                        else "年度重点工作总体推进情况表"
                    ),
                    "layout": "official_5col",
                    "rows": list(annual_rows),
                }
            )
        if meeting_rows:
            resolved_tables.append(
                {
                    "name": (
                        "周例会及临时重点工作总体推进情况表"
                        if period_type == "weekly"
                        else "例会及临时重点工作总体推进情况表"
                    ),
                    "layout": "official_5col",
                    "rows": list(meeting_rows),
                }
            )

    doc = docx.Document()
    sec0 = doc.sections[0]
    sec0.orientation = WD_ORIENT.PORTRAIT
    sec0.page_width = Mm(210)
    sec0.page_height = Mm(297)
    sec0.top_margin = Mm(25.4)
    sec0.bottom_margin = Mm(25.4)
    sec0.left_margin = Mm(31.8)
    sec0.right_margin = Mm(30.8)
    _attach_official_page_footer(sec0)

    main_title = str(title or "").strip() or (
        "周度工作综合总报告" if period_type == "weekly" else "月度工作综合总报告"
    )
    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title.paragraph_format.space_before = Pt(0)
    p_title.paragraph_format.space_after = Pt(6)
    _add_cn_run(p_title, main_title, "方正小标宋_GBK", 22)

    if period_subtitle:
        p_sub = doc.add_paragraph()
        p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_sub.paragraph_format.space_before = Pt(0)
        p_sub.paragraph_format.space_after = Pt(4 if org_name else 14)
        apply_exact_30pt_spacing(p_sub)
        _add_cn_run(p_sub, period_subtitle, "方正仿宋_GBK", 16)

    if org_name:
        p_org = doc.add_paragraph()
        p_org.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_org.paragraph_format.space_before = Pt(0)
        p_org.paragraph_format.space_after = Pt(14)
        apply_exact_30pt_spacing(p_org)
        _add_cn_run(p_org, org_name, "方正仿宋_GBK", 16)

    for idx, (sec_name, sec_text) in enumerate(norm_secs.items()):
        clean_name = clean_chapter_title(sec_name)
        num_prefix = _CN_NUMS[idx] if idx < len(_CN_NUMS) else str(idx + 1)
        p_h = doc.add_paragraph()
        p_h.paragraph_format.first_line_indent = Pt(32)
        p_h.paragraph_format.space_before = Pt(0)
        p_h.paragraph_format.space_after = Pt(0)
        apply_exact_30pt_spacing(p_h)
        _add_cn_run(p_h, f"{num_prefix}、{clean_name}", "方正黑体_GBK", 16)

        lines = [
            ln.strip()
            for ln in str(sec_text or "").splitlines()
            if ln.strip()
        ]
        if not lines:
            lines = ["无。"]
        for ln in lines:
            cleaned_ln = _INSTRUCTION_PAREN_RE.sub("", ln).strip() or ln
            p_b = doc.add_paragraph()
            p_b.paragraph_format.first_line_indent = Pt(32)
            p_b.paragraph_format.space_before = Pt(0)
            p_b.paragraph_format.space_after = Pt(0)
            apply_exact_30pt_spacing(p_b)
            font_name, is_bold = classify_body_line_font(cleaned_ln)
            _add_cn_run(p_b, cleaned_ln, font_name, 16, bold=is_bold)

    if resolved_tables:
        sec1 = doc.add_section(WD_SECTION.NEW_PAGE)
        sec1.orientation = WD_ORIENT.LANDSCAPE
        sec1.page_width = Mm(297)
        sec1.page_height = Mm(210)
        sec1.top_margin = Mm(31.8)
        sec1.bottom_margin = Mm(30.8)
        sec1.left_margin = Mm(25.4)
        sec1.right_margin = Mm(25.4)
        _attach_official_page_footer(sec1)

        p_att = doc.add_paragraph()
        p_att.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p_att.paragraph_format.first_line_indent = Pt(0)
        p_att.paragraph_format.space_before = Pt(0)
        p_att.paragraph_format.space_after = Pt(6)
        _add_cn_run(p_att, "附表", "方正黑体_GBK", 16)

        for tb_i, tb in enumerate(resolved_tables):
            rows = tb.get("rows") or []
            t_name = str(tb.get("name") or "重点工作总体推进情况表")
            p_tn = doc.add_paragraph()
            p_tn.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_tn.paragraph_format.first_line_indent = Pt(0)
            p_tn.paragraph_format.space_before = Pt(12 if tb_i > 0 else 2)
            p_tn.paragraph_format.space_after = Pt(8)
            _add_cn_run(p_tn, t_name, "方正小标宋_GBK", 22)
            _render_official_5col_table(doc, rows)

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
