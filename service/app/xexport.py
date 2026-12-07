"""督办 2.5 公文双节版式 Word 导出（竖版 A4 四章正文 + 横版 A4 五列合并附表）与台账 Excel 导出。"""

import io
import re

import docx
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

_CN_NUMS = ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十"]
_ASPECT_LINE_RE = re.compile(r"^\d+[.、．].*方面")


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


def _render_official_5col_table(doc, rows: list[dict]) -> None:
    # 横版 A4 正文版心宽 246.2mm：列宽总计 246mm，保证「牵头部门（中心）」8 字单行不断词且一二级分类 4 字不断行
    col_widths = [Mm(22), Mm(24), Mm(92), Mm(38), Mm(70)]
    table = doc.add_table(rows=1 + len(rows), cols=5)
    table.style = "Table Grid"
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


def _render_generic_table(doc, cols: list[str], rows: list[dict]) -> None:
    ncols = max(1, len(cols))
    weights = [
        3.2 if any(k in str(c) for k in ("内容", "进展", "标准", "说明", "描述")) else 1.2
        for c in (cols or [""])
    ]
    total_w = sum(weights) or 1.0
    col_widths = [Mm(round(246.0 * w / total_w, 1)) for w in weights]
    table = doc.add_table(rows=1 + len(rows), cols=ncols)
    table.style = "Table Grid"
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
        _add_cn_run(p_sub, period_subtitle, "方正仿宋_GBK", 16)

    if dept_name:
        p_dept = doc.add_paragraph()
        p_dept.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_dept.paragraph_format.space_before = Pt(0)
        p_dept.paragraph_format.space_after = Pt(14)
        _add_cn_run(p_dept, dept_name, "方正仿宋_GBK", 16)

    for idx, (sec_name, sec_text) in enumerate((sections or {}).items()):
        clean_name = re.sub(
            r"^[一二三四五六七八九十]+[、.．]\s*", "", str(sec_name or "").strip()
        )
        num_prefix = _CN_NUMS[idx] if idx < len(_CN_NUMS) else str(idx + 1)
        p_h = doc.add_paragraph()
        p_h.paragraph_format.first_line_indent = Pt(32)
        p_h.paragraph_format.space_before = Pt(8)
        p_h.paragraph_format.space_after = Pt(4)
        _add_cn_run(p_h, f"{num_prefix}、{clean_name}", "方正黑体_GBK", 16)

        lines = [
            ln.strip()
            for ln in str(sec_text or "").splitlines()
            if ln.strip()
        ]
        if not lines:
            lines = ["无。"]
        for ln in lines:
            p_b = doc.add_paragraph()
            p_b.paragraph_format.first_line_indent = Pt(32)
            p_b.paragraph_format.space_before = Pt(2)
            p_b.paragraph_format.space_after = Pt(2)
            is_aspect = bool(_ASPECT_LINE_RE.match(ln))
            _add_cn_run(p_b, ln, "方正仿宋_GBK", 16, bold=is_aspect)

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
            rows = tb.get("rows") or []
            t_name = str(tb.get("name") or ("重点工作开展情况表" if period_type == "weekly" else "年度重点工作开展情况表"))
            p_tn = doc.add_paragraph()
            p_tn.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_tn.paragraph_format.first_line_indent = Pt(0)
            p_tn.paragraph_format.space_before = Pt(12 if tb_i > 0 else 2)
            p_tn.paragraph_format.space_after = Pt(8)
            _add_cn_run(p_tn, t_name, "方正小标宋_GBK", 22)

            is_official_5col = (
                tb.get("layout") == "official_5col"
                or (rows and isinstance(rows[0], dict) and "col1" in rows[0])
            )
            if is_official_5col:
                _render_official_5col_table(doc, rows)
            else:
                _render_generic_table(doc, tb.get("columns") or [], rows)

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


_TITLE_FONT = Font(bold=True, size=15, color="111B19")
_SUB_FONT = Font(bold=True, size=10, color="006B5B")
_HEAD_FONT = Font(bold=True, size=10.5, color="005447")
_HEAD_FILL = PatternFill(start_color="EEF6F4", end_color="EEF6F4", fill_type="solid")


def _xlsx_display_width(value: object) -> float:
    text = str(value or "")
    best = 0.0
    for line in text.splitlines() or [""]:
        w = sum(2.05 if ord(ch) > 127 else 1.05 for ch in line)
        if w > best:
            best = w
    return best


_CENTER_HEADERS = {"任务编号", "交办时间", "完成时限", "完成状态"}


def export_tasks_xlsx(
    cat_name: str, headers: list[str], rows: list[list], summary: str
) -> bytes:
    """导出标准督办台账 Excel：
    第 1 列恒为唯一不可变「任务编号」，支持原表修改后直接幂等回导更新，不产生重复单。
    """
    wb = Workbook()
    ws = wb.active
    ws.title = (cat_name or "督办台账")[:28]
    span = max(len(headers), 1)

    ws.row_dimensions[1].height = 30
    t_cell = ws.cell(row=1, column=1, value=f"{cat_name} · 重点工作督办台账")
    t_cell.font = _TITLE_FONT
    t_cell.alignment = Alignment(horizontal="center", vertical="center")
    if span > 1:
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=span)

    ws.row_dimensions[2].height = 22
    s_cell = ws.cell(row=2, column=1, value=summary)
    s_cell.font = _SUB_FONT
    s_cell.alignment = Alignment(horizontal="left", vertical="center")
    if span > 1:
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=span)

    ws.row_dimensions[3].height = 26
    for ci, h in enumerate(headers, start=1):
        c = ws.cell(row=3, column=ci, value=h)
        c.font = _HEAD_FONT
        c.fill = _HEAD_FILL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=False)

    min_widths = {
        "任务编号": 16,
        "任务类别": 18,
        "Ⅰ级分类": 16,
        "Ⅱ级分类": 18,
        "Ⅲ级分类": 18,
        "任务内容": 44,
        "交办时间": 14,
        "任务下达领导": 16,
        "牵头领导": 16,
        "责任部门": 22,
        "主办进展与状态": 28,
        "配合部门": 22,
        "配合进展与状态": 26,
        "完成时限": 14,
        "完成状态": 14,
    }
    col_max = [max(min_widths.get(h, 16), _xlsx_display_width(h) + 5) for h in headers]

    for ri, row in enumerate(rows, start=4):
        for ci, val in enumerate(row, start=1):
            col_name = headers[ci - 1] if ci - 1 < len(headers) else ""
            is_num = isinstance(val, (int, float)) and not isinstance(val, bool)
            h_align = (
                "right"
                if is_num
                else ("center" if col_name in _CENTER_HEADERS else "left")
            )
            cell = ws.cell(row=ri, column=ci, value=val)
            cell.alignment = Alignment(
                horizontal=h_align,
                vertical="center",
                wrap_text=not is_num and col_name not in _CENTER_HEADERS,
            )
            if ci - 1 < len(col_max):
                col_max[ci - 1] = max(col_max[ci - 1], min(52.0, _xlsx_display_width(val) + 4))

    for ci, w in enumerate(col_max, start=1):
        ws.column_dimensions[get_column_letter(ci)].width = round(w, 1)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
