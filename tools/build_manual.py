"""生成正式上线版《重点工作督办 · 系统功能与操作说明书》Word 文档（与 docs/manual.md 1:1 同源）：
- 输出路径：docs/督办操作手册.docx
- 视觉规范：青衡 2.0 专业公文视觉（独立封面、清晰章节层级、深青绿 #0F6B58 表头 + 斑马纹细框表格、居中实机图解与编号图题）
- 严格执行 Fail-Loud 实机截图完整性校验，内嵌 26 张最新实机高清截图，完整覆盖 4 大统一角色 + 3 类核心业务（周月任务 / 年度任务 / 月报）及交叉联动。
"""
import os
from pathlib import Path

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

REPO = Path(__file__).resolve().parents[1]
SUP_DOCX = REPO / "docs" / "督办操作手册.docx"

SHOT_SEARCH_DIRS = [
    os.environ.get("DSH_SUP_SHOTS_DIR", ""),
    str(REPO / "docs" / "assets" / "manual_shots"),
]

BRAND = RGBColor(0x0F, 0x6B, 0x58)
BRAND_DARK = RGBColor(0x09, 0x4A, 0x3C)
DARK = RGBColor(0x14, 0x1A, 0x19)
GREY = RGBColor(0x52, 0x5E, 0x5B)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

HEADER_HEX = "0F6B58"
ZEBRA_HEX = "F4F9F7"
SOFT_BG_HEX = "EDF6F3"
BORDER_HEX = "CFDCD8"


def _zh_font(run, size=None, bold=None, color=None, font_name="PingFang SC"):
    run.font.name = font_name
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.get_or_add_rFonts()
    rfonts.set(qn("w:eastAsia"), font_name)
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


def _set_cell_margins(cell, top=90, bottom=90, left=120, right=120):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def _set_table_borders(table, border_hex=BORDER_HEX):
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), border_hex)
        borders.append(el)
    tbl_pr.append(borders)


def _add_h1_bottom_rule(paragraph):
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "10")
    bottom.set(qn("w:space"), "4")
    bottom.set(qn("w:color"), HEADER_HEX)
    p_bdr.append(bottom)
    p_pr.append(p_bdr)


def _add_header_footer(doc: Document):
    sec = doc.sections[0]
    sec.different_first_page_header_footer = True
    hdr = sec.header
    hp = hdr.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    _zh_font(hp.add_run("重点工作督办 · 系统功能与操作说明书（v2.5.18）"), size=8.5, color=GREY)
    ftr = sec.footer
    fp = ftr.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _zh_font(
        fp.add_run("重点工作督办业务应用 · 四大标准角色无冲突叠加与周月/年度/月报全闭环管控"),
        size=8.5,
        color=GREY,
    )


def new_doc() -> Document:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.top_margin = Cm(2.0)
    sec.bottom_margin = Cm(2.0)
    sec.left_margin = Cm(2.0)
    sec.right_margin = Cm(2.0)

    st = doc.styles["Normal"]
    st.font.name = "PingFang SC"
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "PingFang SC")
    st.font.size = Pt(10.0)
    _add_header_footer(doc)

    spacer_top = doc.add_paragraph()
    spacer_top.paragraph_format.space_before = Pt(66)

    badge = doc.add_paragraph()
    badge.alignment = WD_ALIGN_PARAGRAPH.CENTER
    badge.paragraph_format.space_after = Pt(10)
    _zh_font(badge.add_run("重点工作督办 · 独立全栈业务应用"), size=11.5, bold=True, color=BRAND)

    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_p.paragraph_format.space_after = Pt(8)
    _zh_font(title_p.add_run("重点工作督办"), size=26, bold=True, color=DARK)

    sub_p = doc.add_paragraph()
    sub_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub_p.paragraph_format.space_after = Pt(18)
    _zh_font(sub_p.add_run("系统功能与操作说明书（青衡 2.0）"), size=18, bold=True, color=BRAND)

    desc_p = doc.add_paragraph()
    desc_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    desc_p.paragraph_format.line_spacing = Pt(20)
    desc_p.paragraph_format.space_after = Pt(40)
    _zh_font(
        desc_p.add_run(
            "四大标准业务角色无冲突叠加 · 三大核心业务（周月任务 / 年度任务 / 月报）闭环与四大交叉联动\n"
            "统一 4 格总览与本周/全量口径 · 单一最全字段导出（年度合并单元格）与批量处理全撤回 · Univer 月报协同"
        ),
        size=10.0,
        color=GREY,
    )

    meta_rows = [
        ["应用包与版本", "dsh-web-supervision @ 2.5.18（青衡 2.0 · 全栈一体包正式版）"],
        ["四大标准角色", "督办专责（含完整系统管理）、领导、部门负责人（含部门管理）、执行人；支持任意叠加零冲突"],
        ["三类核心业务", "周月任务（常规闭环直归档）、年度任务（直达推进 + 合并单元格大表打分）、纯月报（顶栏直达不进待办 + 静默回写）"],
        ["配套交付形式", "本 Word 打印版、同目录交互式离线 HTML 功能演示手册、分角色快速上手指南与线上「督办助手」"],
        ["编制更新日期", "2026 年 12 月"],
    ]
    mt = doc.add_table(rows=len(meta_rows), cols=2)
    mt.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(mt)
    col_widths = [Cm(4.0), Cm(12.2)]
    for i, (k, v) in enumerate(meta_rows):
        c0, c1 = mt.rows[i].cells[0], mt.rows[i].cells[1]
        c0.width, c1.width = col_widths[0], col_widths[1]
        c0.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        c1.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _shade_cell(c0, SOFT_BG_HEX)
        _shade_cell(c1, "FFFFFF" if i % 2 == 0 else ZEBRA_HEX)
        _set_cell_margins(c0, top=105, bottom=105, left=140, right=140)
        _set_cell_margins(c1, top=105, bottom=105, left=140, right=140)
        _zh_font(c0.paragraphs[0].add_run(k), size=9.5, bold=True, color=BRAND_DARK)
        _zh_font(c1.paragraphs[0].add_run(v), size=9.5, color=DARK)

    doc.add_page_break()
    return doc


def add_h1(doc: Document, text: str, page_break_before: bool = False):
    if page_break_before:
        doc.add_page_break()
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(7)
    p.paragraph_format.keep_with_next = True
    _add_h1_bottom_rule(p)
    _zh_font(p.add_run(text), size=14.5, bold=True, color=BRAND)


def add_h2(doc: Document, text: str):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    _zh_font(p.add_run(text), size=11.4, bold=True, color=DARK)


def add_para(doc: Document, text: str, *, bold_prefix: str = "", space_after: float = 4.0):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = Pt(17.2)
    if bold_prefix:
        _zh_font(p.add_run(bold_prefix), size=9.8, bold=True, color=BRAND_DARK)
    _zh_font(p.add_run(text), size=9.8, color=DARK)


def add_bullet(doc: Document, lead: str, body: str):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(0.42)
    p.paragraph_format.space_after = Pt(3.0)
    p.paragraph_format.line_spacing = Pt(16.6)
    _zh_font(p.add_run("▪ "), size=9.4, bold=True, color=BRAND)
    if lead:
        _zh_font(p.add_run(lead), size=9.6, bold=True, color=DARK)
    _zh_font(p.add_run(body), size=9.6, color=DARK)


def add_table(doc: Document, header: list[str], rows: list[list[str]], widths_cm: list[float] | None = None):
    t = doc.add_table(rows=1 + len(rows), cols=len(header))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(t)

    hdr_row = t.rows[0]
    hdr_row._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    for j, htxt in enumerate(header):
        c = hdr_row.cells[j]
        c.text = ""
        if widths_cm and j < len(widths_cm):
            c.width = Cm(widths_cm[j])
        c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _shade_cell(c, HEADER_HEX)
        _set_cell_margins(c, top=95, bottom=95, left=105, right=105)
        _zh_font(c.paragraphs[0].add_run(htxt), size=9.0, bold=True, color=WHITE)

    for i, row in enumerate(rows):
        r = t.rows[i + 1]
        fill_hex = ZEBRA_HEX if i % 2 == 1 else "FFFFFF"
        for j, v in enumerate(row):
            c = r.cells[j]
            c.text = ""
            if widths_cm and j < len(widths_cm):
                c.width = Cm(widths_cm[j])
            c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            _shade_cell(c, fill_hex)
            _set_cell_margins(c, top=80, bottom=80, left=105, right=105)
            p = c.paragraphs[0]
            p.paragraph_format.line_spacing = Pt(14.2)
            _zh_font(p.add_run(str(v)), size=8.6, bold=(j == 0), color=BRAND_DARK if j == 0 else DARK)

    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(4)
    return t


missing_shots: list[str] = []
embedded_shots: list[str] = []


def _resolve_shot(name: str) -> str | None:
    if os.path.isabs(name) and os.path.exists(name):
        return name
    fname = Path(name).name
    for d in SHOT_SEARCH_DIRS:
        if not d:
            continue
        cand = Path(d) / fname
        if cand.exists():
            return str(cand)
    return None


def add_fig(doc: Document, filename: str, caption: str, width_cm: float = 16.2):
    resolved = _resolve_shot(filename)
    if not resolved:
        missing_shots.append(filename)
        return
    embedded_shots.append(resolved)
    img_p = doc.add_paragraph()
    img_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    img_p.paragraph_format.space_before = Pt(5)
    img_p.paragraph_format.space_after = Pt(2)
    img_p.paragraph_format.keep_with_next = True
    img_p.add_run().add_picture(resolved, width=Cm(width_cm))

    cap_p = doc.add_paragraph()
    cap_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap_p.paragraph_format.space_after = Pt(8)
    _zh_font(cap_p.add_run(caption), size=8.6, bold=True, color=GREY)


def main():
    doc = new_doc()

    # ═══════════════ 第 1 章 ═══════════════
    add_h1(doc, "第 1 章  系统定位与设计原则")
    add_para(
        doc,
        "重点工作督办是挂载于智能化平台底座之上的独立全栈 GUI 业务应用，面向公司全层级提供「部署立项 → 承接推进 → 过程督导 → 月报联动 → 考核归档」全生命周期闭环管控能力。"
        "系统复用底座统一身份认证（ISC_SSO）、开放能力网关（纪要与扫描件 OCR 解析、AI 润色与质检、Univer 多人实时协同）与受控单入口成员同步，零依赖外部组织树，所有写接口强制校验浏览器会话与同源 Origin/Referer 安全防线。",
    )
    add_bullet(doc, "四大标准业务角色无冲突叠加：", "督办场景统一收敛为「督办专责（含完整系统管理）」「领导」「部门负责人（含全部部门管理）」「执行人」4 类业务角色；同一账号勾选多项自动取纯并集，绝不互相覆盖或丢待办；底座平台管理员仅保留「系统管理」初始化兜底，绝不隐式附带全景台账或全公司视野。")
    add_bullet(doc, "三类核心业务分轨闭环 + 四大自动联动：", "针对「周月任务」「年度任务」「月报」三类最高频业务建立差异化流转轨道，并通过自动归集双附表、静默回写台账、隐式子节点投影工作日历与共享导出台账四大机制消除重复劳动。")
    add_bullet(doc, "纯主办流转、配合纯只读：", "会办/配合部门仅作为静态只读参考元数据展示，零配合待办、无须确认已知晓、无关联写权限、不入月报附表，绝不阻塞主线流转。")
    add_bullet(doc, "双轨编号与 Fail-Loud 铁律：", "界面与问数外显易读编号 DB-YYYY-NNN（月报附表用连续序号），14/17 列大表首列锚定 12 位不可变 code 保障离线修订/年度打分终身不断链；大模型或转换异常一律明确提示重试，严禁静默假兜底。")

    # ═══════════════ 第 2 章 ═══════════════
    add_h1(doc, "第 2 章  四大标准业务角色与无冲突叠加规则", page_break_before=True)
    add_h2(doc, "2.1 四大标准业务角色权责速览")
    add_table(
        doc,
        ["角色名称", "默认直达主场", "顶栏主视图与右侧工具", "核心职责与专属边界"],
        [
            ["督办专责\n（含系统管理）", "全景台账", "全景台账 | 指挥驾驶舱（带待办角标）；右侧：月报、系统管理、督办助手、导入纪要/台账、+ 新建任务", "全公司任务台账（个人待办收口驾驶舱首格）；纪要/年度表即传即析；年度任务常驻「发起填报」；14/17列「线下修订/打分」与回滚；共享「导出台账 ▾」；专责独有「发起考核」；月报母版发起/封期/打包；完整「系统管理」"],
            ["领导\n（公司 / 分管）", "指挥驾驶舱", "纯领导清爽单主场（获授全公司只读监督视野可切只读总览）；右侧：督办助手（纯领导隐藏月报）", "默认严格本人下达 ∪ 本人牵头视野；五面板驾驶舱 + 三层树形批处理抽屉；领导专属「下达要求」四方直推；审批完成标准、进展、变更与专责考核；周月任务终审直归档"],
            ["部门负责人\n（含部门管理）", "部门督办工作台", "纯部门负责人聚焦单主场（多部门配所辖部门切换）；右侧：工作日历、月报、督办助手", "同源4格指标（琥珀橘超期降噪）；派单指派执行人、错派退转、本周一键「代办」；批处理审核把关；复选框多选「导出台账 ▾」；协同编辑本部门月报导出 Word；按部门隔离工作日历"],
            ["执行人\n（一线经办）", "我的督办", "待我办理 | 我的工作台账；右侧：工作日历、月报、督办助手", "周月任务确认完成标准（自动提取隐式子节点入日历）；5%步进填报、关联任务参考、在途「撤回重填」、「申请变更」无损草稿、防躺平熔断；年度任务按发起填报推进；协同编辑本部门月报；个人工作日历"],
            ["底座平台管理员\n（运维兜底）", "系统管理\n（仅纯运维时）", "仅开放「系统管理」，不附带全景台账、月报、日历或全公司任务数据", "仅用于首次启盘在组织权限中指定督办专责与初始归口；若兼任业务角色则按其业务角色纯并集展示对应工作台"],
        ],
        widths_cm=[2.8, 2.4, 4.4, 6.8],
    )

    add_h2(doc, "2.2 多角色无冲突叠加对照表")
    add_table(
        doc,
        ["复合角色组合", "顶栏自动呈现入口", "数据视野与无冲突隔离规则"],
        [
            ["督办专责 + 执行人", "全景台账 | 指挥驾驶舱 | 我的督办 + 月报 + 系统管理 + 导入/新建", "统筹全公司台账与驾驶舱的同时，保留「我的督办」承接本人主办填报任务，不丢个人待办"],
            ["领导 + 部门负责人", "指挥驾驶舱 | 部门工作台 + 月报 + 督办助手（切部门台现工作日历）", "驾驶舱严格仅看本人下达 ∪ 牵头；切部门工作台自动按 scope=dept 返回所辖部门全部任务与周履约，保留本部门月报"],
            ["领导 + 执行人", "指挥驾驶舱 | 我的督办 + 月报 + 督办助手", "驾驶舱看本人下达/牵头全局；我的督办与月报承接本人主办任务"],
            ["领导 + 平台管理员", "单主场 指挥驾驶舱 + 系统管理 + 督办助手（无全景台账、无月报）", "严守管运分离：仅开放系统管理入口，绝不附带全公司台账或解锁专责业务写接口"],
            ["执行人 + 平台管理员", "单主场 我的督办 + 工作日历 + 月报 + 系统管理 + 督办助手", "正常接收本人任务待办与月报填写通知，不被锁死在纯管理界面"],
        ],
        widths_cm=[3.2, 5.2, 8.0],
    )

    # ═══════════════ 第 3 章 ═══════════════
    add_h1(doc, "第 3 章  三类核心业务全闭环与四大交叉联动", page_break_before=True)
    add_h2(doc, "3.1 周月任务、年度任务与月报三类业务对比")
    add_table(
        doc,
        ["对比维度", "周月任务（常规任务）", "年度任务（年度目标）", "月报（纯月报协同）"],
        [
            ["典型类别", "周月会部署任务、月度目标任务、领导指示批示任务、专项任务", "年度目标任务、“1388”“235”落地举措", "全公司按月开展的部门工作情况汇报（已取消周报）"],
            ["立项 / 发起", "专责纪要/批示即传即析、Excel 导入或手工新建（支持暂存核对草稿）", "专责导入年度分解表（多级列头继承、各部门/各中心通配拆单）或新建", "专责上传当月 Word 母版点击「导入本月模板发起」，自动推送无审批通知"],
            ["初始阶段与节奏", "进「标准确认/变更」：指派 → 确认标准 → 部门/牵头/下达审批 → 常态推进（按周/月）", "跳过标准确认直达「常态推进」，默认按季；专责按需勾选常驻「发起填报」推送", "部门负责人与执行人在待办点击直达左右分栏协同编辑，保存即消解通知"],
            ["过程管控", "5%步进、关联参考、撤回重填、申请变更无损草稿、领导专属下达要求、专责发起考核", "执行人填报/部门一键代办；批量调整元数据走 14 列大表 Diff 回导", "零审批流、零主任审签；左 Univer/双表直编 + 右 AI 参考栏（胶囊直穿详情）"],
            ["结项 / 封期", "报结「已完成」终审通过直接归档（取消四档打分弹窗）", "年末走「线下修订/打分」导出 17 列打分大表 → 线下终评 → Diff 回导归档", "月底专责「关闭本期收集」锁只读并一键「打包导出全部门 Word」（.zip）"],
        ],
        widths_cm=[2.6, 4.6, 4.6, 4.6],
    )

    add_h2(doc, "3.2 三类业务之间的四大交叉联动")
    add_bullet(doc, "联动 ① 周月 + 年度 → 月报自动归集纯主办双附表：", "月报按任务类别的 mreport_group 配置，自动将年度任务归入「附表 1 · 年度重点工作开展情况表」（Ⅰ/Ⅱ级纵向合并），将周月会/批示等归入「附表 2 · 本月重点督办及在办例会任务进展表」（连续序号），自动带入最新主办进展并彻底排除配合部门。")
    add_bullet(doc, "联动 ② 月报 → 反向静默回写周月/年度任务台账：", "部门在月报附表更新非空进展并保存时，系统静默回写至督办台账（mreport_sync 留痕，不触发审批流），空进展绝不覆盖原台账；月报提及完成而台账未结项时自动触发报结提醒。")
    add_bullet(doc, "联动 ③ 周月/年度完成标准 + 上月月报计划 → 共同驱动「工作日历」：", "后台从周月与年度任务完成标准静默提取的隐式子时间节点 + 任务到期日 + 上月月报第二章「本月工作计划」，三方汇入按 view=cockpit|dept|todo|company 严格隔离的紧凑工作日历。")
    add_bullet(doc, "联动 ④ 周月 + 年度 → 五面板驾驶舱与共享「导出台账 ▾」统一收口：", "驾驶舱类别环图全量对齐全部任务总数，三层树抽屉默认展开周月会、折叠年度目标；专责与部门工作台共享复选框勾选「导出台账 ▾」（含标绿上会通报）。")

    add_h2(doc, "3.3 四角色 × 三类业务 权责对照矩阵")
    add_table(
        doc,
        ["业务动作", "督办专责（含系统管理）", "领导", "部门负责人（含部门管理）", "执行人"],
        [
            ["周月任务：立项导入 / 维护任务 / 删除任务", "独享", "—", "—", "—"],
            ["周月任务：指派执行人 / 错派退转 / 本周代办", "维护可调整", "—", "核心职责", "—"],
            ["周月任务：确认标准 / 填报 / 撤回重填 / 申请变更", "兼任执行人时", "兼任执行人时", "可一键代办", "核心职责"],
            ["周月任务：审批标准、进展、变更与报结直归档", "—", "牵头/终审把关", "部门首审把关", "—"],
            ["周月任务：下达要求（四方直推）", "接收知晓", "专属权限", "接收知晓", "接收知晓"],
            ["周月任务：发起考核（正负向激励问责）", "独有发起权", "审批归档", "—", "—"],
            ["年度任务：分解表通配导入 / 勾选发起填报 / 14·17列回导", "独享", "查阅结果", "查阅/代办", "按推送填报"],
            ["月报：传母版发起 / 关闭收集 / 打包全部门 Word", "独享", "纯领导隐藏", "—", "—"],
            ["月报：协同编辑 / AI 参考采纳 / 导出本部门 Word", "全公司可编", "兼任部门负责人时", "本部门协同", "本部门协同"],
            ["系统管理：任务类别、词库、成员 4 角色与部门简称", "完整权限", "—", "—", "—"],
        ],
        widths_cm=[5.6, 2.8, 2.4, 3.0, 2.6],
    )

    # ═══════════════ 第 4 章 ═══════════════
    add_h1(doc, "第 4 章  督办专责操作实务（含完整系统管理）", page_break_before=True)
    add_h2(doc, "4.1 全景台账、常驻发起填报与共享导出台账")
    add_para(doc, "督办专责登录直达「重点工作督办（全景台账）」，顶栏可切换「指挥驾驶舱（带本人待办角标）」，个人待办统一收口驾驶舱首格。勾选任意在办任务即高亮「发起填报（N）」「导出台账 ▾」（标准 Excel / 上会通报标绿）与批量「删除（N）」；顶部提醒条点击滑出待核对草稿、错派退回与 AI 质量诊断抽屉。")
    add_fig(doc, "01_insp_ledger_home.png", "图 4-1 督办专责「全景台账」主场（四阶段指标筛选、单行诊断提醒与复合角色顶栏）")
    add_fig(doc, "02_insp_ledger_select_export.png", "图 4-2 勾选任务高亮常驻「发起填报」与共享「导出台账 ▾」下拉菜单（含上会通报标绿）")
    add_fig(doc, "23c_insp_attention_drawer.png", "图 4-3 需注意事项与质量诊断抽屉（集中处理待核对导入批次、错派退回与质检预警）")

    add_h2(doc, "4.2 纪要/年度分解表即传即析、手工新建与 14/17 列线下修订打分")
    add_para(doc, "点击顶栏「导入纪要/台账」支持本地上传或从个人资料库载入 Word/PDF/OFD/扫描件及年度分解表 Excel（支持「各部门/各中心」通配展开、未知单位硬拦截与「暂存核对」）；点击「+ 新建任务」手工立项（会办/配合部门明确只读）；点击工具栏「线下修订 / 打分」一站导出 14/17 列大表、Diff 对照回导与历史一键回滚。")
    add_fig(doc, "03_insp_import_drawer.png", "图 4-4 「导入会议纪要或督办台账」即传即析抽屉（含暂存核对待发布草稿与资料库选件）")
    add_fig(doc, "04_insp_create_drawer.png", "图 4-5 「新建督办任务」抽屉（前置手选下达领导、主办自动建议牵头领导、配合纯只读提示）")
    add_fig(doc, "05_insp_revision_drawer.png", "图 4-6 「标准 14 列台账修订 / 17 列年度打分」一站式抽屉（导出、Diff 回导与无损回滚）")

    add_h2(doc, "4.3 专责独有「发起考核」、免审维护与全公司驾驶舱巡检")
    add_para(doc, "在任务详情抽屉右上角，督办专责独享「发起考核」（正向激励/负向考核 + 必填佐证 → 牵头/下达领导审批归档）、「维护任务」与「删除任务」，并自动隐藏领导专属「下达要求」；切至「指挥驾驶舱」可巡检全公司五面板态势。")
    add_fig(doc, "06_insp_task_detail.png", "图 4-7 督办专责任务详情抽屉（外露发起考核、维护任务、删除任务及关联任务/主办进展）")
    add_fig(doc, "07_insp_assess_modal.png", "图 4-8 督办专责独有「发起专项考核」弹窗（正向激励/负向考核切换与必填佐证文件）")
    add_fig(doc, "08_insp_cockpit.png", "图 4-9 督办专责全公司五面板「指挥驾驶舱」（4 格指标、排行、未办榜、环图、12周趋势与完整日历）")

    add_h2(doc, "4.4 统一「系统管理」（规则与分类配置 + 组织与权限管理）")
    add_para(doc, "原规则配置与组织权限合并为顶栏唯一入口「系统管理」，督办专责直接拥有全部管理权限：在「规则与分类配置」维护任务类别、月报归集分组、扩展字段与一二三级分类词库（界面零裸露内部编码）；在「组织与权限管理」分页维护已授权实名成员的所属部门中心与 4 大标准业务角色（零分裂管理员项）。")
    add_fig(doc, "10_insp_admin_config.png", "图 4-10 系统管理 ——「规则与分类配置」任务类别矩阵（清爽业务命名，零裸露内部编码）")
    add_fig(doc, "11_insp_admin_org.png", "图 4-11 系统管理 ——「组织与权限管理」分页成员名录、Excel 批量导入与督办专责配置")
    add_fig(doc, "12_insp_member_4roles_modal.png", "图 4-12 成员编辑弹窗（纯净 4 大标准业务角色复选框、所属部门中心联想与全公司只读视野开关）")

    # ═══════════════ 第 5 章 ═══════════════
    add_h1(doc, "第 5 章  公司与分管领导操作实务", page_break_before=True)
    add_para(doc, "公司与分管领导登录直达五面板「指挥驾驶舱」，默认严格隔离为「本人下达 ∪ 本人牵头」视野（纯领导隐藏月报与系统管理）。点击任意指标卡或图表滑出统一三层树形批处理抽屉（默认展开周月会、折叠年度，支持按类别/按部门一键批处理）；点击部门排行「下钻 ›」查看执行人本周明细；详情右上角专属外露「下达要求」（四方直推）。")
    add_fig(doc, "13_leader_cockpit_5panels.png", "图 5-1 纯公司/分管领导「指挥驾驶舱」五面板全景（严格本人视野，顶栏极简隐藏月报）")
    add_fig(doc, "14_leader_tree_drawer.png", "图 5-2 统一三层树形抽屉（按任务类别与部门中心分组，支持下达要求与一键批处理）")
    add_fig(doc, "15b_leader_ranking_drilldown.png", "图 5-3 驾驶舱部门排行「下钻 ›」执行人本周应办与履约明细视图")
    add_fig(doc, "15_leader_task_detail.png", "图 5-4 领导视角任务详情抽屉（右上角专属外露「下达要求」，隐藏专责专属按钮）")
    add_fig(doc, "16_leader_directive_modal.png", "图 5-5 领导专属「下达最新工作要求」弹窗（提交后四方直推并纳入下期 AI 质检）")

    # ═══════════════ 第 6 章 ═══════════════
    add_h1(doc, "第 6 章  部门负责人操作实务（含全部部门管理）", page_break_before=True)
    add_para(doc, "部门负责人统一涵盖部门全部管理职能，登录直达「部门督办工作台」：通过同源 4 格指标完成新任务指派、错派退转、本周应办一键「代办」与审核把关；在任务列表勾选后点击「导出台账 ▾」导出本部门标准 Excel 或上会通报（会办/配合任务仅只读展示）；点击顶栏「工作日历」查看按本部门严格隔离（view=dept）的日程节点。")
    add_fig(doc, "18_dept_workbench_home.png", "图 6-1 部门负责人「部门督办工作台」（同源 4 格指标、待指派卡片与顶栏工作日历/月报入口）")
    add_fig(doc, "19_dept_tasks_export.png", "图 6-2 部门工作台「全部任务」勾选与共享「导出台账 ▾」（会办/配合明确标示仅展示、无写按钮）")
    add_fig(doc, "20_dept_calendar_drawer.png", "图 6-3 部门负责人可选月「工作日历与本月计划」抽屉（view=dept 严格隔离）")

    # ═══════════════ 第 7 章 ═══════════════
    add_h1(doc, "第 7 章  执行人操作实务", page_break_before=True)
    add_para(doc, "一线具体执行人登录直达「个人工作台」，在「待我处理 / 已办应办 / 超期任务 / 全部任务」间切换：确认完成标准（后台静默提取隐式子节点入日历）、5% 步进常态随时填报、借助右侧「关联任务填报参考」一键引用内容、AI「智能引用关联任务」、在途一键「撤回重填」、「申请变更」无损保留草稿，以及顶栏直达仅含本人事项（view=todo）的「工作日历」。")
    add_fig(doc, "22_exec_home_todo.png", "图 7-1 具体执行人「个人工作台」首屏（「待我处理」周期清零列表与顶栏工作日历/月报入口）")
    add_fig(doc, "23_exec_task_drawer.png", "图 7-2 执行人进展填报主抽屉（5% 步进、关联任务参考一键引用内容、智能引用关联任务与无进展开关）")
    add_fig(doc, "23b_exec_ledger_home.png", "图 7-3 执行人「我的工作台账」四态筛选主视图（主办与只读配合清晰区分）")
    add_fig(doc, "24_exec_calendar_drawer.png", "图 7-4 执行人个人「工作日历与本月计划」抽屉（view=todo 仅展示本人事项）")

    # ═══════════════ 第 8 章 ═══════════════
    add_h1(doc, "第 8 章  纯「月报」左右分栏协同与双向回写", page_break_before=True)
    add_para(doc, "系统取消周报、主任审签关与审批流，聚焦「月报」多人协同：专责上传 Word 母版点击「导入本月模板发起」自动向各承办部门负责人与执行人推送无审批填写通知；进入左右分栏协同页，左侧接入底座 Univer 多人实时协同（降级为结构化表单 + Word 版式预览），右侧配 AI 辅助参考栏（点击表1-1/表2-1 胶囊直滑任务详情）；底部自动呈现「附表 1 · 年度重点工作开展情况表」与「附表 2 · 本月重点督办及在办例会任务进展表」两张纯主办表，保存即静默回写督办台账，月底封期只读并打包导出全部门 Word。")
    add_fig(doc, "09_insp_mreport_list.png", "图 8-1 「月报工作台」总览（专责传母版发起通知、关闭收集与各部门编写状态及打包导出）")
    add_fig(doc, "21_dept_mreport_split.png", "图 8-2 月报左右分栏协同编辑首屏（左四章正文/Univer 切换，右 AI 辅助参考与关联任务胶囊）")
    add_fig(doc, "21b_mreport_dual_tables.png", "图 8-3 月报底部纯主办双附表（附表 1 年度重点与附表 2 本月例会进展，连续序号展示）")

    # ═══════════════ 第 9 章 ═══════════════
    add_h1(doc, "第 9 章  「督办助手」与多角色叠加实机核验", page_break_before=True)
    add_para(doc, "吸顶顶栏右侧随时点击「督办助手」，自动匹配当前角色呈现速查卡与图文指南（管理层同步开放「台账智能问数」）；下方同步附真实多角色叠加账号在实机环境下的无冲突导航与数据隔离核验图解。")
    add_fig(doc, "17_leader_assistant_drawer.png", "图 9-1 领导视角「督办助手」（自动定位分管与主要领导速查卡，开放台账智能问数）")
    add_fig(doc, "25_exec_assistant_card.png", "图 9-2 执行人视角「督办助手」（自动定位具体执行人 3 步速查卡，智能收起问数页签）")
    add_fig(doc, "26_dual_leader_dept_cockpit.png", "图 9-3 复合角色「领导 + 部门负责人」驾驶舱视角（严格本人视野，顶栏叠加部门工作台与月报）")
    add_fig(doc, "27_dual_leader_dept_workbench.png", "图 9-4 复合角色「领导 + 部门负责人」切至部门工作台（按 scope=dept 准确呈现所辖部门周应办统计）")
    add_fig(doc, "28_dual_leader_platform_admin.png", "图 9-5 复合角色「领导 + 底座平台管理员」实机验证（严守管运分离：有系统管理，零全景台账与全公司泄漏）")

    # ═══════════════ 附录：S-01 ～ S-28 全量功能点总表 ═══════════════
    add_h1(doc, "附录  系统全量功能点清单总表（S-01 ～ S-28）", page_break_before=True)
    add_table(
        doc,
        ["编号", "模块", "功能点名称", "现行实现与业务规则", "适用角色"],
        [
            ["S-01", "单主场与助手", "领导五面板指挥驾驶舱与视野隔离", "默认本人下达∪本人牵头（按人可授全公司只读视野）；4格指标+排行+琥珀橘未办榜+环图+12周趋势+可选月日历", "领导、专责"],
            ["S-02", "单主场与助手", "三层树形批处理抽屉与任务级周履约", "四大抽屉统一三层树形模板（默认展开周月会、折叠年度），支持按类/按部门一键批处理；本周已办按唯一任务计", "领导、专责"],
            ["S-03", "单主场与助手", "部门督办工作台与一键代办", "统一含全部部门管理能力；同源4格指标、指派/错派退转、本周一键代办、勾选导出台账与按部门隔离日历", "部门负责人"],
            ["S-04", "单主场与助手", "执行人「我的督办」周期清零", "待我办理 | 我的工作台账两格主页（纯主办流转、配合纯只读）；顶栏直达个人工作日历与本部门月报", "执行人"],
            ["S-05", "单主场与助手", "专责「全景台账」与待办收口", "4阶段筛选（含专责独占立项派单草稿）、单行诊断提醒、常驻勾选发起填报与批量删除；个人待办收口驾驶舱", "督办专责"],
            ["S-06", "单主场与助手", "顶栏「督办助手」三合一抽屉", "功能使用指南、分角色速查卡与管理层台账智能问数，支持权限感知多轮追问与 DB-YYYY-NNN 直穿详情", "全角色"],
            ["S-07", "立项与导入", "手工新建督办事项与主配分置", "前置手选必填任务下达领导，主办按分管建议牵头领导，会办/配合明确纯只读零流转", "督办专责"],
            ["S-08", "立项与导入", "纪要/批示件即传即析原文拆单", "支持本地/资料库 Word/PDF/OFD/扫描件 OCR 原文提取，暂存核对进专责独占立项派单", "督办专责"],
            ["S-09", "立项与导入", "年度分解表多级列头与通配拆单", "向下继承Ⅰ/Ⅱ级分类，展开各部门/各中心通配单位，未知单位硬拦截；年度任务发布直达常态推进默认按季", "督办专责"],
            ["S-10", "立项与导入", "共享导出台账与 14/17 列回导回滚", "专责与部门共享勾选导出标准 Excel 与标绿上会通报；专责 14/17 列大表 Diff 回导与一键回滚", "专责、部门负责人"],
            ["S-11", "承接与标准", "主办指派、错派退转与配合纯只读", "主办走指派→确认标准→审批；错派可退回专责或转发他部门；配合部门纯只读零待办零阻塞", "部门负责人"],
            ["S-12", "承接与标准", "确认完成标准与后台隐式子节点", "执行人填写量化完成标准、中文时限与周期，后台静默提取隐式子时间节点投影至工作日历", "执行人"],
            ["S-13", "承接与标准", "相似同源任务 AI 推荐与简化关联参考", "AI 推荐与检索绑定无向关联任务，填报右侧参考卡一键引用内容（仅引用正文，配合无写权）", "执行人、部门、专责"],
            ["S-14", "承接与标准", "自适应一/两级审批与同人合并", "未设牵头领导自动一级直推下达领导；设牵头两级顺延（同人跨级后置合并仅批一次，多领导并行会签）", "部门负责人、领导"],
            ["S-15", "常态推进", "5%步进填报、智能引用关联任务与防躺平熔断", "生效即随时填报，5%步进、AI 智能引用关联任务、线下汇报开关；连续2次无进展或临期低进度触发熔断须填原因", "执行人、部门负责人"],
            ["S-16", "常态推进", "在途唯一守卫与一键撤回重填", "单支线同时仅 1 条在途填报，终审前可一键撤回重填完整保留草稿与附件；退回置顶高亮并保留原稿", "执行人"],
            ["S-17", "常态推进", "佐证附件清洗与免下载版式预览", "上传自动清洗路径；点击附件弹出统一预览窗（.docx/.xlsx 打开 Univer，.pptx/.pdf/.ofd/.doc/.xls/.ppt 打开逐页高清图）", "全角色"],
            ["S-18", "常态推进", "周期最低履约与可配置 AI 质检", "按周/月/季考核履约（年度靠专责勾选发起填报推进）；异步筛查空话套话、滞后与回避要求", "专责、授权角色"],
            ["S-19", "常态推进", "先完免催、周月直归档与年度打分", "先完主办支线标已结项免催；周月报结已完成终审直接归档；年度统一走 17 列大表线下终评回导归档", "领导、督办专责"],
            ["S-20", "过程管控", "执行人申请变更无损快照草稿", "提交标准/时限/频率变更自动快照在途草稿与附件并撤回在途工单，审结重发自动无损恢复", "执行人、部门、领导"],
            ["S-21", "过程管控", "专责维护任务与显眼/批量删除", "免审直改核心参数同步无损保留草稿重发；详情外露红色删除任务，台账支持多选批量删除", "督办专责"],
            ["S-22", "过程管控", "领导专属「下达要求」四方直推", "权限严格收窄至任务下达/牵头领导，一键直推四方待办并注入下期 AI 质检比对防回避", "领导"],
            ["S-23", "过程管控", "专责独有「发起考核」激励问责", "不限是否超期，专责随时发起正向激励/负向问责（附必填佐证），经牵头/下达领导审批归档", "督办专责、领导"],
            ["S-24", "月报与治理", "纯月报母版发起通知与封期打包", "取消周报与审批流；传母版发起自动推无审批月报填写通知，月底关期只读并一键打包全部门 Word（.zip）", "专责、部门、执行人"],
            ["S-25", "月报与治理", "左右分栏 Univer 协同与 AI 参考栏", "左 Univer 多人实时协同/结构化表单与版式预览，右 AI 参考一键采纳及任务胶囊直滑详情，保存静默回写台账", "部门、执行人、专责"],
            ["S-26", "月报与治理", "纯主办双附表与标准公文导出", "自动装配附表 1（年度重点）与附表 2（本月例会进展），连续序号隐藏编号，导出 30 磅行距竖横混排 Word", "部门、执行人、专责"],
            ["S-27", "月报与治理", "统一「系统管理」— 规则与词库", "一站维护任务类别、月报归集分组、结构化扩展字段及一二三级标准分类词库（分页检索、零裸露内部编码）", "督办专责"],
            ["S-28", "月报与治理", "统一「系统管理」— 组织与 4 角色", "消费底座已授权实名账号，分页维护所属部门中心、纯净 4 角色无冲突叠加、多中心分管、只读视野与简称映射", "督办专责"],
        ],
        widths_cm=[1.3, 2.2, 3.6, 6.9, 2.4],
    )

    if missing_shots:
        raise SystemExit(f"Fail-Loud: 缺少实机截图文件: {missing_shots}")
    if len(embedded_shots) < 20:
        raise SystemExit(f"Fail-Loud: 内嵌实机截图数量不足 20 张（实际 {len(embedded_shots)} 张）")

    SUP_DOCX.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(SUP_DOCX))
    print(
        f"[build_manual] OK: {SUP_DOCX.name} "
        f"({SUP_DOCX.stat().st_size // 1024} KB, paragraphs={len(doc.paragraphs)}, "
        f"tables={len(doc.tables)}, images={len(embedded_shots)})"
    )


if __name__ == "__main__":
    main()
