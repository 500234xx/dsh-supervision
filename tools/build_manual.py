"""生成智能督办操作手册 docx（面向单人完整试用的日常大白话指南，内嵌最新实机截图）：
- 输出路径：docs/督办操作手册.docx（与 docs/manual.md 同源，严格 Fail-Loud 校验截图完整性）
"""
from __future__ import annotations

import os
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

REPO = Path(__file__).resolve().parents[1]
SUP_DOCX = REPO / "docs" / "督办操作手册.docx"

DEFAULT_SHOTS = "/Users/D/.gemini/antigravity/brain/f98ec4e4-2496-49ce-8fbf-16fbc5bd5991/phase2_qingheng_shots"
SW = os.environ.get("DSH_SUP_SHOTS_DIR", DEFAULT_SHOTS if os.path.isdir(DEFAULT_SHOTS) else "/tmp/sup_walk")

BRAND = RGBColor(0x00, 0x6B, 0x5B)
DARK = RGBColor(0x14, 0x1A, 0x19)
GREY = RGBColor(0x66, 0x70, 0x6E)


def _zh_font(run, size=None, bold=None, color=None):
    run.font.name = "PingFang SC"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "PingFang SC")
    if size:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color


def new_doc(title: str, sub: str) -> Document:
    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = Cm(2.4)
    sec.bottom_margin = Cm(2.4)
    sec.left_margin = Cm(2.4)
    sec.right_margin = Cm(2.4)
    st = doc.styles["Normal"]
    st.font.name = "PingFang SC"
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "PingFang SC")
    st.font.size = Pt(10.5)

    h = doc.add_paragraph()
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _zh_font(h.add_run(title), size=20, bold=True, color=DARK)

    s = doc.add_paragraph()
    s.alignment = WD_ALIGN_PARAGRAPH.CENTER
    s.paragraph_format.space_after = Pt(10)
    _zh_font(s.add_run(sub), size=10, color=GREY)
    return doc


def add_h1(doc: Document, text: str):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(15)
    p.paragraph_format.space_after = Pt(6)
    _zh_font(p.add_run(text), size=14.5, bold=True, color=BRAND)


def add_para(doc: Document, text: str, *, bold_prefix: str = ""):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = Pt(18)
    if bold_prefix:
        _zh_font(p.add_run(bold_prefix), size=10.5, bold=True, color=DARK)
    _zh_font(p.add_run(text), size=10.5, color=DARK)


def add_table(doc: Document, header: list[str], rows: list[list[str]]):
    t = doc.add_table(rows=1 + len(rows), cols=len(header))
    t.style = "Table Grid"
    for j, htxt in enumerate(header):
        c = t.rows[0].cells[j]
        c.text = ""
        _zh_font(c.paragraphs[0].add_run(htxt), size=9.8, bold=True, color=DARK)
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            c = t.rows[i + 1].cells[j]
            c.text = ""
            _zh_font(c.paragraphs[0].add_run(str(v)), size=9.5, color=DARK)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


missing: list[str] = []


def _resolve_shot(name: str) -> str | None:
    for c in (str(Path(SW) / Path(name).name), name, str(Path("/tmp/sup_walk") / Path(name).name)):
        if os.path.exists(c):
            return c
    return None


def add_fig(doc: Document, filename: str, caption: str, width=15.4):
    resolved = _resolve_shot(filename)
    if not resolved:
        missing.append(filename)
        return
    doc.add_picture(resolved, width=Cm(width))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(8)
    _zh_font(p.add_run(caption), size=9, color=GREY)


def main():
    doc = new_doc(
        "智能督办功能介绍与全流程试用操作手册",
        "单人全角色通关指南 · 已预置 13 条日常办公示例任务与配套上传测试文件 · 2026-11",
    )
    add_para(
        doc,
        "智能督办挂载于「信通千问」工作台左侧栏（试用网址 https://dsh.500234.cn，所有账号统一密码 Cqep.1234）。"
        "单人测试时，可通过左下角头像「退出登录」切换不同岗位角色，完整体验「建单/导入会议纪要 → 部门指派经办人与制定计划 → "
        "领导合并审批 → 每周填报与 AI 防敷衍体检 → 中途增减部门/延期变更 → 办结四档打分（优秀部门锁分不连坐） → 驾驶舱与右下角悬浮督办问答 → 自动汇总部门月报」全流程。"
        "配套文件夹 docs/trial-kit/ 已备好会议纪要 Word、领导批示 Word、Excel 台账及延期申请函，可直接上传体验。",
    )

    add_h1(doc, "第一章：角色测试账号与线上预置示例任务速查")
    add_table(doc, ["角色身份", "推荐账号（密码 Cqep.1234）", "进去后看到的栏目", "主要体验内容"], [
        ["督办专责（主测账号）", "yikedeng（易剋㔁）", "台账 | 我的待办 | 驾驶舱 | 周月报 | 配置 | 组织与权限", "上传纪要/表格智能建单、查看风险提醒、中途加部门/换经办人、催交月报、发起表扬或问责考核"],
        ["公司主要领导", "heyingchun（何迎春）", "驾驶舱 | 我的待办 | 台账", "看全公司驾驶舱、用右下角「督办问答」、一次拍板终审、办结四档打分"],
        ["公司分管领导", "hechuang / huangzhengjie", "驾驶舱 | 我的待办 | 台账", "右上角一键切换「我分管 / 全公司总览」，对比主办超期红灯与配合滞后黄灯"],
        ["部门主任 / 协管主任", "lidehui / liyou / shenzhenghua", "我的待办 | 台账 | 驾驶舱 | 周月报", "给新任务派经办人、退回“一切正常”敷衍填报、审延期申请、一键智能汇编部门月报"],
        ["一线经办人", "liwenxin / zhouhang / wangrui", "我的待办（清爽单页面）", "制定具体工作计划、每周报进度并用 AI 润色、处理退回修改（原草稿自动保留）、签收领导要求"],
        ["外单位人员（测隔离）", "chengxiao（程晓 · 外单位）", "左侧不显示督办（无权拦截）", "验证外单位人员看不到本单位任何督办数据"],
    ])

    add_table(doc, ["屏幕上看到的任务标题（已提前建好）", "演示的场景与看点", "推荐用哪个账号点开体验"], [
        ["开展冬季寒潮通信线路防冻巡检与隐患排查", "新下发任务：待主办与配合部门主任分别指派本部门经办人", "lidehui / liyou"],
        ["组织核心机房备用通信链路切换演练与预案修订", "待经办人填写完成标准与截止日期，含跨部门协管主任前置把关", "liwenxin / zhouhang"],
        ["梳理汇总全公司规章制度并建立共享知识库目录", "同一位领导身兼多职自动合并，何迎春只需在最后一步点一次通过", "heyingchun"],
        ["开展各部门智能办公助手实操培训与使用情况摸底", "本周待填报进度：可体验口语大白话一键「智能润色」并同步更新关联任务", "liwenxin"],
        ["做好迎峰度冬重点机房值班巡检与应急物资储备", "先干完免催报：配合部门（通信中心）已提前办结，每周不再重复催报", "yikedeng / liwenxin"],
        ["上线基层班组常用公文模板与报表自动汇总工具", "各部门均已完工，待主要领导何迎春开展「优秀/良好/合格/未完成」四档打分", "heyingchun"],
        ["开展全公司办公电脑弱口令整改与网络安全抽查", "局部退回保护：安全监察部已评「优秀」锁分不受牵连，仅通信中心退回重改", "zhouhang / heyingchun"],
        ["完成老旧办公楼与机房消防设施隐患排查整改", "主办超期红灯 + 经办人填套话「正在推进中，一切正常」被系统标黄提醒退回", "liyou → zhouhang"],
        ["完成应急通信保障车设备检修与现场联调测试", "主办部门正常推进、仅配合部门超期：单独亮黄色「配合滞后」不冤枉主办", "yikedeng / hechuang"],
        ["升级办公内网安全监测告警系统并完善值班响应流程", "经办人提交延期申请（可在线查看停机通知附件）+ 领导下达最新要求待签收", "shenzhenghua / liwenxin"],
        ["开展年末固定资产与机房设备台账联合盘点核查", "2个主办 + 2个配合大单：供专责测试中途加减配合部门、换经办人、对齐截止日", "yikedeng"],
        ["完成分公司统一账号单点登录改造与上线验收", "已按期办结归档的「优秀」标杆任务，附通报表扬考核备案文件", "yikedeng"],
        ["整理归档年度科技项目纸质与电子档案", "未勾选纳入公司督办的部门日常工作：不进公司驾驶舱，但自动收进本部门月报", "lidehui"],
    ])

    add_h1(doc, "第二章：督办专责建单、AI 识纪要与表格导入导出（账号：yikedeng）")
    add_para(doc, "1. 台账一眼看清卡点：顶部可按任务类别切换，搜索框旁可直接点击「在办、主办超期、配合滞后、临期、待我处理」数字筛选；下方提醒条实时提示「填报需关注」和「纪要待核对」，列表右侧直接写明当前卡在谁手里。\n"
             "2. 上传会议纪要 Word 自动提取任务：点击提醒条里的「1 批纪要待核对」，或点右上「导入与导出 → 导入文档或表格」上传 trial-kit 中的 01 号会议纪要或 03 号领导批示单——AI 自动识别主办/配合部门（把“技发部”等简称自动转成全称），您可给“12月下旬”补上具体日期、把日常食堂巡查取消纳入督办后一键发布。\n"
             "3. Excel 导入容错与改表回导：上传 07 号测试表可验证自动跳过表头空行并标红提醒外部未知单位；点「导出当前台账」改完截止日期再导回，系统会自动更新原任务而不会重复建单。")
    add_fig(doc, "01_sup_ledger_scan.png", "图 2-1 督办台账列表、状态计数筛选与右下角悬浮「督办问答」按钮")

    add_h1(doc, "第三章：部门接单指派与领导一次拍板终审")
    add_para(doc, "1. 部门主任指派经办人（账号 lidehui / liyou）：在「我的待办」打开《开展冬季寒潮通信线路防冻巡检与隐患排查》，在顶部「轮到你」卡片选定经办人（重点事项可加选协管主任）。\n"
             "2. 一线经办人定计划（账号 liwenxin）：登录后直接进入清爽的「我的待办」单页面，打开《组织核心机房备用通信链路切换演练与预案修订》，填写完成标准、截止日期与反馈频率，还可一键关联本部门相近任务。\n"
             "3. 同一位领导免重复审批（账号 heyingchun）：打开《梳理汇总全公司规章制度并建立共享知识库目录》，前序重复节点已自动合并跳过，何迎春只需最后点一次通过即刻启动。")
    add_fig(doc, "03a_sup_zhouhang_todo.png", "图 3-1 一线经办人清爽单视图「我的待办」")

    add_h1(doc, "第四章：每周报进度、防敷衍体检与办结四档打分")
    add_para(doc, "1. 进度填报与 AI 润色（账号 liwenxin）：打开《开展各部门智能办公助手实操培训与使用情况摸底》，输入几句口语进展点「智能润色」，左右对比满意后一键采纳，并可勾选同步刷新关联任务；先完工的配合部门（见《做好迎峰度冬重点机房值班巡检与应急物资储备》）显示「本部门已结项」，不再每周被催。\n"
             "2. 敷衍套话提醒与退回保留原稿（账号 liyou → zhouhang）：打开《完成老旧办公楼与机房消防设施隐患排查整改》，可见针对「正在推进中，一切正常」的黄色质量诊断提醒；主任退回后，经办人重开时上次写的内容完整保留免重敲。\n"
             "3. 办结四档打分与优秀锁分（账号 heyingchun）：打开《上线基层班组常用公文模板与报表自动汇总工具》为各部门分别评定「优秀/良好/合格/未完成」；哪个部门未完成只退回哪个部门重改，已评优秀的部门分数严格锁定不受牵连（见《开展全公司办公电脑弱口令整改与网络安全抽查》）。")
    add_fig(doc, "03_sup_task_drawer_action.png", "图 4-1 任务详情「轮到你」主操作卡、退回原因提醒与原草稿自动保留")

    add_h1(doc, "第五章：中途灵活改单、申请延期与专项考核")
    add_para(doc, "1. 中途加部门、换人、改期限（账号 yikedeng）：打开跨部门大单《开展年末固定资产与机房设备台账联合盘点核查》，点右上角「维护任务」，可随时增删配合部门、更换经办人或点「取主办最晚时限」一键对齐。\n"
             "2. 经办人申请延期与附件在线查看（账号 shenzhenghua）：打开《升级办公内网安全监测告警系统并完善值班响应流程》，点开附件可直接在线阅读停机说明并签批延期；专责也可在任意任务右上角「⋯ → 发起任务考核」登记通报表扬或督办问责。")

    add_h1(doc, "第六章：全景驾驶舱、右下角悬浮「督办问答」与自动周月报")
    add_para(doc, "1. 驾驶舱主配分账与全局联动（账号 heyingchun / hechuang）：顶部 6 格数字清晰区分红色「主办超期」与黄色「配合滞后」，点「本周应办反馈」可滑出列表批量审批；点击任意柱条、饼图或日历日期全页同步筛选。\n"
             "2. 右下角悬浮「督办问答」小窗：点右下角绿色胶囊弹出对话小窗，支持快捷问题与多轮追问，回答里带可点击的任务编号卡片，一键打开对应任务详情。\n"
             "3. 部门双附表周月报（账号 lidehui / yikedeng）：点开当月月报，下方已自动汇总本部门主办工作表与配合工作表（连未进公司驾驶舱的部门日常档案整理也自动收进表内），点「智能汇编」一键生成月报初稿，确认后直接导出标准公文 Word。")
    add_fig(doc, "04a_sup_cockpit_fab_closed.png", "图 6-1 全景驾驶舱（右下角常驻轻量「督办问答」悬浮按钮）")
    add_fig(doc, "04b_sup_cockpit_qa_answered.png", "图 6-2 点击悬浮按钮弹出「督办智能问答」小窗并直达关联任务")
    add_fig(doc, "06_sup_mreport_editor.png", "图 6-3 部门月报编辑器（自动汇总主办工作表 + 配合工作表 + 智能汇编）")
    add_fig(doc, "02b_sup_inspector_config_tab.png", "图 6-4 配置中心：任务类别字段开关、自定义下拉项与分类词库")

    if missing:
        raise SystemExit(f"Fail-Loud: 缺少实机截图文件: {missing}")

    SUP_DOCX.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(SUP_DOCX))
    print("Saved:", SUP_DOCX)


if __name__ == "__main__":
    main()
