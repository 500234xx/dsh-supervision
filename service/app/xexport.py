"""督办 2.0 公文 Word 导出（周月报主配分表）与台账 Excel 导出（首列固定任务编号，支持幂等回导）。"""

import io
from pathlib import Path

from docxtpl import DocxTemplate
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

_TPL = str(Path(__file__).parent / "templates" / "mreport.docx")


def _merge_table_grouped(table, merge_cols):
    for k, ci in enumerate(merge_cols):
        start = 1
        while start < len(table.rows):
            end = start + 1
            while end < len(table.rows):
                row_e, row_s = table.rows[end], table.rows[start]
                if not row_s.cells[ci].text.strip():
                    break
                if row_e.cells[ci].text != row_s.cells[ci].text:
                    break
                if any(
                    row_e.cells[p].text != row_s.cells[p].text
                    for p in merge_cols[:k]
                ):
                    break
                end += 1
            if end - start > 1:
                merged = table.rows[start].cells[ci]
                for ri in range(start + 1, end):
                    merged = merged.merge(table.rows[ri].cells[ci])
            start = end


def export_mreport_docx(title: str, sections: dict, tables: list) -> bytes:
    """渲染标准公文格式月报 Word（A4 纵向四章正文 + 横向主配分章附表）。"""
    tpl = DocxTemplate(_TPL)
    ctx = {
        "title": title,
        "sections": [{"name": k, "text": v} for k, v in sections.items()],
        "tables": [
            {
                "name": tb["name"],
                **{
                    f"c{i + 1}": (
                        tb["columns"][i] if i < len(tb["columns"]) else ""
                    )
                    for i in range(6)
                },
                "rows": [
                    {
                        f"c{i + 1}": (
                            str(row.get(col, "") or "")
                            if i < len(tb["columns"])
                            else ""
                        )
                        for i, col in enumerate((tb["columns"] + [""] * 6)[:6])
                    }
                    for row in (tb.get("rows") or [])
                ],
            }
            for tb in tables
        ],
    }
    tpl.render(ctx, autoescape=True)
    buf = io.BytesIO()
    tpl.save(buf)

    import docx

    buf.seek(0)
    d = docx.Document(buf)
    for t_i, tb in enumerate(tables):
        if t_i >= len(d.tables):
            break
        cols = tb.get("columns") or []
        group_names = [
            g for g in (tb.get("group_cols") or []) if g in cols[:6] and g != "任务编号"
        ]
        if group_names:
            merge_cols = [cols.index(n) for n in group_names]
            _merge_table_grouped(d.tables[t_i], merge_cols)
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


_TITLE_FONT = Font(bold=True, size=15, color="111B19")
_SUB_FONT = Font(bold=True, size=10, color="006B5B")
_HEAD_FONT = Font(bold=True, size=10.5, color="005447")
_HEAD_FILL = PatternFill(start_color="EEF6F4", end_color="EEF6F4", fill_type="solid")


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

    t_cell = ws.cell(row=1, column=1, value=f"{cat_name} · 重点工作督办台账")
    t_cell.font = _TITLE_FONT
    t_cell.alignment = Alignment(horizontal="center", vertical="center")
    if span > 1:
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=span)

    s_cell = ws.cell(row=2, column=1, value=summary)
    s_cell.font = _SUB_FONT
    if span > 1:
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=span)

    for ci, h in enumerate(headers, start=1):
        c = ws.cell(row=3, column=ci, value=h)
        c.font = _HEAD_FONT
        c.fill = _HEAD_FILL
        c.alignment = Alignment(horizontal="center", vertical="center")

    for ri, row in enumerate(rows, start=4):
        for ci, val in enumerate(row, start=1):
            cell = ws.cell(row=ri, column=ci, value=val)
            cell.alignment = Alignment(vertical="top", wrap_text=True)

    widths = {
        "任务编号": 16,
        "任务类别": 18,
        "Ⅰ级分类": 14,
        "Ⅱ级分类": 16,
        "Ⅲ级分类": 16,
        "任务内容": 42,
        "交办时间": 13,
        "任务下达领导": 16,
        "牵头领导": 16,
        "责任部门": 20,
        "主办进展与状态": 26,
        "配合部门": 20,
        "配合进展与状态": 24,
        "完成时限": 13,
        "完成状态": 12,
        "是否纳入督办": 13,
        "备注": 20,
    }
    for ci, h in enumerate(headers, start=1):
        ws.column_dimensions[get_column_letter(ci)].width = widths.get(h, 16)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
