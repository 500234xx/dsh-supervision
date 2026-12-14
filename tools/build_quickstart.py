"""生成可打印《督办分角色快速上手指南》（同源消费 service/app/help_kb.py 知识库）：
- 输出路径：docs/督办分角色快速上手指南.md 与 docs/督办分角色快速上手指南.docx
- 覆盖 4 张分岗位一页极速上手卡 + 10 条高频问题排障 FAQ + 内嵌高清实机截图
- 严守零内测剧本字眼、零测试账号口令、零规格编号、零 Emoji 与 Fail-Loud 缺图校验。
"""

import os
import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

REPO_ROOT = Path(__file__).resolve().parents[1]
SERVICE_DIR = REPO_ROOT / "service"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

os.environ.setdefault("JUPYTERHUB_API_URL", "http://hub:8081/hub/api")
os.environ.setdefault("DSH_PUBLIC_ORIGIN", "https://localhost:8443")
os.environ.setdefault("DSH_SUPERVISION_API_TOKEN", "quickstart-build")
os.environ.setdefault("DSH_PLATFORM_SECRET", "quickstart-build")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DSH_SUPERVISION_SCHEDULER", "0")

from app.help_kb import FAQ_ITEMS, HELP_ASSETS_DIR, ROLE_CARDS  # noqa: E402

OUT_MD = REPO_ROOT / "docs" / "督办分角色快速上手指南.md"
OUT_DOCX = REPO_ROOT / "docs" / "督办分角色快速上手指南.docx"

BRAND = RGBColor(0x0F, 0x6B, 0x58)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
DARK = RGBColor(0x14, 0x1A, 0x19)
GREY = RGBColor(0x56, 0x61, 0x60)

FORBIDDEN_MARKERS = (
    "Cqep.1234",
    "waibuce",
    "yikedeng",
    "lidehui",
    "liwenxin",
    "heyingchun",
    "第 1 站",
    "第1站",
    "测试点 1",
    "测试负责人",
    "【1.1",
    "【1.2",
    "【2.1",
    "【2.2",
    "【2.3",
)

ROLE_OVERVIEW_ROWS = [
    [
        "执行人（一线经办）",
        "我的督办",
        "周月任务确认完成标准（后台隐式提取子时间节点）、关联任务参考填报、5%步进常态填报与在途撤回重填、申请变更；年度任务按专责发起填报通知推进；协同编辑本部门月报",
        "工作日历、月报、督办助手（功能使用指南 / 分角色速查卡）",
    ],
    [
        "部门负责人（含部门管理）",
        "部门督办工作台",
        "新任务派单指派执行人、错派退转与本周应办一键「代办」、审核完成标准与进展（支持一键批处理）、复选框多选「导出台账 ▾」、接收月报填写通知并左右分栏协同编辑导出 Word",
        "工作日历、月报、督办助手（含台账智能问数）",
    ],
    [
        "领导（公司 / 分管领导）",
        "指挥驾驶舱",
        "五面板看板（排行 + 琥珀橘未办榜 + 类别环图 + 12周趋势 + 可选月工作日历，默认严格本人下达∪本人牵头，按人可授全公司只读视野）、三层树抽屉一键处理、专属「下达要求」、审批专责「发起考核」、周月任务终审直归档（兼任部门负责人无冲突叠加部门工作台与月报；纯领导隐藏月报）",
        "督办助手（含台账智能问数）",
    ],
    [
        "督办专责（含系统管理）",
        "重点工作督办（全景台账）",
        "纪要与年度分解表即传即析、年度任务发布直达常态推进并常驻勾选「发起填报」、14/17列大表线下修订打分与回滚、专责独有「发起考核」、个人待办收口驾驶舱、月报母版发起（自动发通知）/封期/一键打包、完整「系统管理」（规则分类 + 组织权限）",
        "月报、系统管理、督办助手、导入纪要/台账、新建任务",
    ],
]


def _zh_font(run, size: float | None = None, bold: bool | None = None, color: RGBColor | None = None):
    run.font.name = "PingFang SC"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "PingFang SC")
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color


def _shade_cell(cell, hex_color: str):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tc_pr.append(shd)


def _set_cell_margins(cell, top=100, bottom=100, left=140, right=140):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def _add_h1(doc: Document, text: str):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(6)
    _zh_font(p.add_run(text), size=14, bold=True, color=BRAND)


def _add_h2(doc: Document, text: str):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(9)
    p.paragraph_format.space_after = Pt(4)
    _zh_font(p.add_run(text), size=11, bold=True, color=DARK)


def _add_para(doc: Document, text: str, *, bold_prefix: str = ""):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = Pt(17)
    if bold_prefix:
        _zh_font(p.add_run(bold_prefix), size=10, bold=True, color=DARK)
    _zh_font(p.add_run(text), size=10, color=DARK)


def _add_table(doc: Document, header: list[str], rows: list[list[str]]):
    tbl = doc.add_table(rows=1 + len(rows), cols=len(header))
    tbl.style = "Table Grid"
    for j, htxt in enumerate(header):
        c = tbl.rows[0].cells[j]
        c.text = ""
        _shade_cell(c, "0F6B58")
        _set_cell_margins(c)
        _zh_font(c.paragraphs[0].add_run(htxt), size=9.5, bold=True, color=WHITE)
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            c = tbl.rows[i + 1].cells[j]
            c.text = ""
            if i % 2 == 1:
                _shade_cell(c, "F5F8F7")
            _set_cell_margins(c)
            _zh_font(c.paragraphs[0].add_run(str(val)), size=9.2, color=DARK)
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Pt(3)
    return tbl


def _add_figure(doc: Document, filename: str, fig_label: str, width_cm: float = 15.8):
    img_path = HELP_ASSETS_DIR / filename
    if not img_path.is_file():
        raise FileNotFoundError(f"缺少督办速查配图：{img_path}")
    doc.add_picture(str(img_path), width=Cm(width_cm))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.space_after = Pt(8)
    _zh_font(cap.add_run(fig_label), size=8.8, color=GREY)


def build_markdown() -> str:
    lines: list[str] = [
        "# 重点工作督办 · 分角色快速上手指南",
        "",
        "> 适用范围：重点工作督办业务应用已授权全部 4 类标准业务角色（执行人、部门负责人［含部门管理］、领导、督办专责［含系统管理］），多角色叠加自动取并集零冲突；底座平台管理员仅保留「系统管理」初始化兜底。",
        "> 在线就地查阅：进入左侧导航栏「重点工作督办」后，随时点击页面右上角 **「督办助手」**，即可在线进行图文操作问答或切换查看本岗位速查卡。",
        "",
        "## 一、四类岗位专属单主场与权责速览",
        "",
        "| 岗位角色 | 登录直达单主场 | 核心日常职责 | 顶栏快捷入口 |",
        "|---|---|---|---|",
    ]
    for row in ROLE_OVERVIEW_ROWS:
        lines.append(f"| {row[0]} | {row[1]} | {row[2]} | {row[3]} |")
    lines.append("")

    cn_nums = ["二", "三", "四", "五"]
    for idx, card in enumerate(ROLE_CARDS):
        sec_num = cn_nums[idx]
        lines.extend(
            [
                f"## {sec_num}、{card['title']}",
                "",
                f"- **适用对象**：{card['audience']}",
                f"- **默认单主场**：`{card['home_view']}`",
                f"- **核心定位**：{card['summary']}",
                "",
                "### 核心操作步骤",
                "",
            ]
        )
        for st in card["steps"]:
            lines.append(f"{st['step_no']}. **{st['title']}**：{st['detail']}")
        lines.extend(["", "### 关键业务规则与防呆要点", ""])
        for rule in card["rules"]:
            lines.append(f"- {rule}")
        lines.extend(["", "### 实机界面图示", ""])
        for im_idx, im in enumerate(card["images"], start=1):
            rel_img = f"../service/app/help_assets/{im['filename']}"
            lines.append(f"![图 {idx + 1}-{im_idx} {im['caption']}]({rel_img})")
            lines.append("")

    lines.extend(
        [
            "## 六、高频问题与排障速查（FAQ 10 问）",
            "",
        ]
    )
    for f_idx, fq in enumerate(FAQ_ITEMS, start=1):
        lines.append(f"### Q{f_idx}：{fq['question']}")
        lines.append("")
        lines.append(f"**答**：{fq['answer']}")
        lines.append("")
        if fq.get("images"):
            im0 = fq["images"][0]
            lines.append(
                f"![图 F-{f_idx} {im0['caption']}](../service/app/help_assets/{im0['filename']})"
            )
            lines.append("")

    md_text = "\n".join(lines).strip() + "\n"
    for bad in FORBIDDEN_MARKERS:
        if bad in md_text:
            raise AssertionError(f"Markdown 速查指南检测到禁用字眼：{bad}")
    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text(md_text, encoding="utf-8")
    return md_text


def build_docx() -> int:
    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = Cm(2.0)
    sec.bottom_margin = Cm(2.0)
    sec.left_margin = Cm(2.0)
    sec.right_margin = Cm(2.0)

    normal_style = doc.styles["Normal"]
    normal_style.font.name = "PingFang SC"
    normal_style.element.rPr.rFonts.set(qn("w:eastAsia"), "PingFang SC")
    normal_style.font.size = Pt(10)

    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _zh_font(title_p.add_run("重点工作督办 · 分角色快速上手指南"), size=20, bold=True, color=DARK)

    sub_p = doc.add_paragraph()
    sub_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub_p.paragraph_format.space_after = Pt(10)
    _zh_font(
        sub_p.add_run("四类岗位一页极速上手卡 · 十条高频排障问答 · 配套线上「督办助手」图文指南"),
        size=9.8,
        color=GREY,
    )

    _add_para(
        doc,
        "使用提示：登录平台后点击左侧一级导航栏「重点工作督办」即直达您所属岗位的专属单主场；日常操作遇到任何疑问，点击督办页面顶栏右侧「督办助手」，即可在线检索图文使用指南、查看本岗位速查卡或使用管理层台账智能问数。",
    )

    _add_h1(doc, "一、四类岗位专属单主场与权责速览")
    _add_table(
        doc,
        ["岗位角色", "登录直达单主场", "核心日常职责", "顶栏快捷入口"],
        ROLE_OVERVIEW_ROWS,
    )

    cn_nums = ["二", "三", "四", "五"]
    embedded_images = 0

    for idx, card in enumerate(ROLE_CARDS):
        doc.add_page_break()
        _add_h1(doc, f"{cn_nums[idx]}、{card['title']}")
        _add_table(
            doc,
            ["适用对象", "默认单主场", "岗位工作主线"],
            [[card["audience"], card["home_view"], card["summary"]]],
        )

        _add_h2(doc, "1. 核心操作步骤")
        step_rows = [
            [f"步骤 {st['step_no']}", st["title"], st["detail"]]
            for st in card["steps"]
        ]
        _add_table(doc, ["序号", "关键动作", "操作说明与入口"], step_rows)

        _add_h2(doc, "2. 关键业务规则与防呆要点")
        for r_idx, rule in enumerate(card["rules"], start=1):
            _add_para(doc, rule, bold_prefix=f"要点 {r_idx}：")

        _add_h2(doc, "3. 实机界面图解")
        for im_idx, im in enumerate(card["images"], start=1):
            _add_figure(
                doc,
                im["filename"],
                f"图 {idx + 1}-{im_idx}  {im['caption']}",
            )
            embedded_images += 1

    doc.add_page_break()
    _add_h1(doc, "六、高频问题与排障速查（FAQ 10 问）")
    faq_rows = [
        [f"Q{i}", fq["question"], fq["answer"]]
        for i, fq in enumerate(FAQ_ITEMS, start=1)
    ]
    _add_table(doc, ["编号", "常见操作疑问", "标准解答与处理路径"], faq_rows)

    # 精选 2 张高频排障核心配图附于 FAQ 末备查
    _add_figure(
        doc,
        "executor_withdraw_card.png",
        "图 6-1  填报流转中一键「撤回重填」与并排多领导展示界面",
    )
    _add_figure(
        doc,
        "mreport_five_col_table.png",
        "图 6-2  部门月报纯主办双附表（序号展示）与导出 Word 界面",
    )
    embedded_images += 2

    OUT_DOCX.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(OUT_DOCX))

    # 自检验证生成产物完整性
    verify_doc = Document(str(OUT_DOCX))
    all_text = "\n".join(p.text for p in verify_doc.paragraphs) + "\n" + "\n".join(
        c.text for t in verify_doc.tables for r in t.rows for c in r.cells
    )
    for bad in FORBIDDEN_MARKERS:
        if bad in all_text:
            raise AssertionError(f"DOCX 速查指南检测到禁用字眼：{bad}")
    assert len(verify_doc.inline_shapes) == embedded_images and embedded_images >= 12
    return embedded_images


def main():
    md_text = build_markdown()
    img_count = build_docx()
    print(
        f"[build_quickstart] OK: {OUT_MD.name} ({len(md_text)} chars), "
        f"{OUT_DOCX.name} ({OUT_DOCX.stat().st_size // 1024} KB, {img_count} embedded screenshots)"
    )


if __name__ == "__main__":
    main()
