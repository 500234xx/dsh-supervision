"""台账 Excel 规整（S11）

真实台账的通病：表头上方有标题行、分类层级/部门分组全用合并
单元格表达、有隐藏列、日期存纯数字（Excel 序列值）、百分比
存 0~1 小数。这里统一规整成 [{sheet, headers, rows}] 交给智能体
做字段映射。
"""

import datetime
import io
import re

from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string
from openpyxl.utils.datetime import from_excel

from app.db import _env_int

_DATE_HINTS = ("时限", "日期", "时间", "下达", "交办", "期限")
_STATUS_PCT = re.compile(
    r"^(推进中|已完成|已销项|未开始|滞后|延期|暂停|终止)\s*"
    r"(\d{1,3}(?:\.\d+)?)\s*%?$"
)

_PCT_HINTS = ("进度", "%", "完成率")
_L1_GROUP_HEADERS = frozenset({"任务名称", "Ⅰ级分类", "一级分类", "I级分类"})
_SUB_GROUP_HEADERS = frozenset({"任务序号", "分项指标", "Ⅱ级分类", "二级分类", "II级分类"})
_GROUP_INHERIT_HEADERS = _L1_GROUP_HEADERS | _SUB_GROUP_HEADERS


def xlsx_max_rows() -> int:
    return _env_int("SUP_XLSX_MAX_ROWS", 20000, minimum=1)


def xlsx_max_cols() -> int:
    return _env_int("SUP_XLSX_MAX_COLS", 200, minimum=1)


def xlsx_max_empty_streak() -> int:
    return _env_int("SUP_XLSX_MAX_EMPTY_STREAK", 200, minimum=1)


def iter_sheet_rows_bounded(
    ws,
    *,
    max_rows: int | None = None,
    max_cols: int | None = None,
    max_empty_streak: int | None = None,
) -> list[tuple]:
    """安全迭代工作表行数据：硬上限 max_rows(<=20000)/max_cols(<=200) + 连续空行熔断，防止格式化空列 Excel 炸弹 OOM。"""
    cap_r = max_rows if max_rows is not None else xlsx_max_rows()
    cap_c = max_cols if max_cols is not None else xlsx_max_cols()
    cap_empty = max_empty_streak if max_empty_streak is not None else xlsx_max_empty_streak()
    ws_r = getattr(ws, "max_row", None)
    ws_c = getattr(ws, "max_column", None)
    eff_r = min(ws_r, cap_r) if isinstance(ws_r, int) and ws_r > 0 else cap_r
    eff_c = min(ws_c, cap_c) if isinstance(ws_c, int) and ws_c > 0 else cap_c

    rows: list[tuple] = []
    empty_streak = 0
    for row in ws.iter_rows(
        min_row=1, max_row=eff_r, min_col=1, max_col=eff_c, values_only=True
    ):
        if any(v not in (None, "") for v in row):
            empty_streak = 0
            rows.append(row)
        else:
            empty_streak += 1
            if empty_streak > cap_empty:
                break
            rows.append(row)
    while rows and not any(v not in (None, "") for v in rows[-1]):
        rows.pop()
    return rows


def _col_hidden(ws, idx: int) -> bool:
    for letter, dim in ws.column_dimensions.items():
        try:
            lo = column_index_from_string(letter)
        except ValueError:
            continue
        if lo == idx and dim.hidden:
            return True
    return False


def _looks_header(cells) -> bool:
    """表头行：>=2 个非空文本格（标题行通常单格跨行合并，
    回填后整行同值——文本格仍会 >=2，靠"重复值占比"区分）。"""
    texts = [c for c in cells if isinstance(c, str) and c.strip()]
    if len(texts) < 2:
        return False
    # 标题行回填后是同一个值重复；表头是不同列名
    return len(set(t.strip() for t in texts)) >= 2


def normalize_xlsx(data: bytes) -> list[dict]:
    cap_r = xlsx_max_rows()
    cap_c = xlsx_max_cols()
    cap_empty = xlsx_max_empty_streak()
    wb = load_workbook(io.BytesIO(data), data_only=True)
    out = []
    try:
        for ws in wb.worksheets:
            if ws.sheet_state != "visible":
                continue
            # 1) 原值 + 合并单元格回填（硬上限行数/列数 + 连续空行熔断，避免 1_048_576 空格式行炸弹）
            grid: dict[tuple[int, int], object] = {}
            scan_r = min(ws.max_row or 0, cap_r)
            scan_c = min(ws.max_column or 0, cap_c)
            if scan_r <= 0 or scan_c <= 0:
                continue
            last_non_empty_r = 0
            last_non_empty_c = 0
            empty_streak = 0
            for r_idx, row_vals in enumerate(
                ws.iter_rows(
                    min_row=1,
                    max_row=scan_r,
                    min_col=1,
                    max_col=scan_c,
                    values_only=True,
                ),
                start=1,
            ):
                row_has_val = False
                for c_idx, val in enumerate(row_vals, start=1):
                    if val not in (None, ""):
                        grid[(r_idx, c_idx)] = val
                        row_has_val = True
                        if c_idx > last_non_empty_c:
                            last_non_empty_c = c_idx
                if row_has_val:
                    last_non_empty_r = r_idx
                    empty_streak = 0
                else:
                    empty_streak += 1
                    if empty_streak > cap_empty:
                        break
            for mr in ws.merged_cells.ranges:
                if mr.min_row > scan_r or mr.min_col > scan_c:
                    continue
                v = grid.get((mr.min_row, mr.min_col))
                if v in (None, ""):
                    continue
                mr_max_r = min(mr.max_row, scan_r)
                mr_max_c = min(mr.max_col, scan_c)
                if mr_max_r > last_non_empty_r:
                    last_non_empty_r = mr_max_r
                if mr_max_c > last_non_empty_c:
                    last_non_empty_c = mr_max_c
                for r in range(mr.min_row, mr_max_r + 1):
                    for c in range(mr.min_col, mr_max_c + 1):
                        if grid.get((r, c)) in (None, ""):
                            grid[(r, c)] = v
            max_r = last_non_empty_r
            max_c = last_non_empty_c
            if max_r <= 0 or max_c <= 0:
                continue
            # 2) 隐藏列
            keep_cols = [
                c for c in range(1, max_c + 1) if not _col_hidden(ws, c)
            ]
            # 3) 表头行：跳过其上的标题行
            header_row = None
            for r in range(1, max_r + 1):
                cells = [grid.get((r, c)) for c in keep_cols]
                if _looks_header(cells):
                    header_row = r
                    break
            if header_row is None:
                continue  # 空表/纯说明表
            headers = [
                str(grid.get((header_row, c)) or "").strip()
                for c in keep_cols
            ]
            date_cols = {
                i for i, h in enumerate(headers)
                if any(k in h for k in _DATE_HINTS)
            }
            pct_cols = {
                i for i, h in enumerate(headers)
                if any(k in h for k in _PCT_HINTS)
            }
            l1_group_cols = {
                i for i, h in enumerate(headers) if h in _L1_GROUP_HEADERS
            }
            sub_group_cols = {
                i for i, h in enumerate(headers) if h in _SUB_GROUP_HEADERS
            }
            inherit_cols = l1_group_cols | sub_group_cols
            substantive_cols = [
                i
                for i, h in enumerate(headers)
                if i not in inherit_cols and h != "序号"
            ]
            last_group_vals: dict[int, object] = {}

            rows = []
            row_numbers = []
            for r in range(header_row + 1, max_r + 1):
                cells = []
                for i, c in enumerate(keep_cols):
                    v = grid.get((r, c))
                    # 4) 纯数字日期（Excel 序列值）转 ISO 日期
                    if i in date_cols and isinstance(v, (int, float)) \
                            and 20000 < v < 80000:
                        v = from_excel(v)
                    if isinstance(v, (datetime.datetime, datetime.date)):
                        v = v.date().isoformat() \
                            if isinstance(v, datetime.datetime) \
                            else v.isoformat()
                    # 5) 0~1 小数百分比转百分数
                    if i in pct_cols and isinstance(v, (int, float)) \
                            and 0 < v <= 1:
                        v = round(v * 100, 2)
                    cells.append(v)
                non_empty_idxs = [
                    i for i, v in enumerate(cells) if v not in (None, "")
                ]
                if not non_empty_idxs:
                    continue
                # 跳过纵向合并跨行表头或分页重复表头行
                if len(non_empty_idxs) >= 2 and all(
                    str(cells[i]).strip() == headers[i] for i in non_empty_idxs
                ):
                    continue
                # 分组/分类列向下继承（仅用于无「任务编号」锚点的手工原始分解表；平台标准导出表的合并格已由 ws.merged_cells 精确展开）
                if inherit_cols and "任务编号" not in headers:
                    has_substantive = (
                        any(cells[i] not in (None, "") for i in substantive_cols)
                        if substantive_cols
                        else True
                    )
                    if has_substantive:
                        l1_changed = False
                        for i in sorted(l1_group_cols):
                            if cells[i] not in (None, ""):
                                prev = last_group_vals.get(i)
                                if prev is not None and str(cells[i]).strip() != str(prev).strip():
                                    l1_changed = True
                                last_group_vals[i] = cells[i]
                            elif i in last_group_vals:
                                cells[i] = last_group_vals[i]
                        if l1_changed:
                            for si in sub_group_cols:
                                last_group_vals.pop(si, None)
                        for i in sorted(sub_group_cols):
                            if cells[i] not in (None, ""):
                                last_group_vals[i] = cells[i]
                            elif i in last_group_vals:
                                cells[i] = last_group_vals[i]
                rows.append(cells)
                row_numbers.append(r)
            # 6) 完成状态列的"推进中80%"拆成状态 + 形象进度；
            #    该列没有任何带数字的值时不造空列
            for hi, h in enumerate(headers):
                if "完成状态" not in h:
                    continue
                m = [
                    _STATUS_PCT.match(str(r[hi] or "").strip())
                    for r in rows
                ]
                if not any(mm and mm.group(2) for mm in m):
                    continue
                headers.append("形象进度(%)")
                for row, mm in zip(rows, m):
                    if mm:
                        row[hi] = mm.group(1)
                        row.append(mm.group(2))
                    else:
                        row.append(None)
                break
            if rows:
                out.append({
                    "sheet": ws.title,
                    "headers": headers,
                    "rows": rows,
                    "row_numbers": row_numbers,
                })
    finally:
        wb.close()
    return out
