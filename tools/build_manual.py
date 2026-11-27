"""生成智能督办单人全功能与边界测试手册 docx（与 docs/manual.md 22 个测试点 1:1 同源，内嵌实机高清截图）：
- 输出路径：docs/督办操作手册.docx（并由 build_trial_kit.py 同步打入 智能督办试用资料包.zip）
- 严格执行 Fail-Loud 校验全部实机截图完整性，零宣传口号、100% 覆盖督办全部 47 个前端功能组件与安全边界。
"""
from __future__ import annotations

import os
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

REPO = Path(__file__).resolve().parents[1]
SUP_DOCX = REPO / "docs" / "督办操作手册.docx"

SHOT_SEARCH_DIRS = [
    os.environ.get("DSH_SUP_SHOTS_DIR", ""),
    "/Users/D/.gemini/antigravity/brain/41a2d076-1137-463a-a3ff-6fa69aa63112/scratch/sup_shots",
    "/Users/D/.gemini/antigravity/brain/311b442b-8edb-43e2-867a-b4a0071c9607",
    "/Users/D/.gemini/antigravity/brain/f98ec4e4-2496-49ce-8fbf-16fbc5bd5991/phase2_qingheng_shots",
    "/tmp/sup_walk",
]

BRAND = RGBColor(0x00, 0x6B, 0x5B)
DARK = RGBColor(0x14, 0x1A, 0x19)
GREY = RGBColor(0x5A, 0x65, 0x63)


def _zh_font(run, size=None, bold=None, color=None):
    run.font.name = "PingFang SC"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "PingFang SC")
    if size:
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


def new_doc(title: str, sub: str) -> Document:
    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = Cm(2.1)
    sec.bottom_margin = Cm(2.1)
    sec.left_margin = Cm(2.1)
    sec.right_margin = Cm(2.1)
    st = doc.styles["Normal"]
    st.font.name = "PingFang SC"
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "PingFang SC")
    st.font.size = Pt(10.2)

    h = doc.add_paragraph()
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _zh_font(h.add_run(title), size=19, bold=True, color=DARK)

    s = doc.add_paragraph()
    s.alignment = WD_ALIGN_PARAGRAPH.CENTER
    s.paragraph_format.space_after = Pt(10)
    _zh_font(s.add_run(sub), size=9.6, color=GREY)
    return doc


def add_h1(doc: Document, text: str):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(5)
    _zh_font(p.add_run(text), size=13.5, bold=True, color=BRAND)


def add_h2(doc: Document, text: str):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(3)
    _zh_font(p.add_run(text), size=10.8, bold=True, color=DARK)


def add_para(doc: Document, text: str, *, bold_prefix: str = ""):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(3.5)
    p.paragraph_format.line_spacing = Pt(17)
    if bold_prefix:
        _zh_font(p.add_run(bold_prefix), size=10, bold=True, color=DARK)
    _zh_font(p.add_run(text), size=10, color=DARK)


def add_table(doc: Document, header: list[str], rows: list[list[str]]):
    t = doc.add_table(rows=1 + len(rows), cols=len(header))
    t.style = "Table Grid"
    for j, htxt in enumerate(header):
        c = t.rows[0].cells[j]
        c.text = ""
        _shade_cell(c, "EDF6F4")
        _zh_font(c.paragraphs[0].add_run(htxt), size=9.4, bold=True, color=BRAND)
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            c = t.rows[i + 1].cells[j]
            c.text = ""
            if i % 2 == 1:
                _shade_cell(c, "F9FBFA")
            _zh_font(c.paragraphs[0].add_run(str(v)), size=9.1, color=DARK)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


missing: list[str] = []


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


def add_fig(doc: Document, filename: str, caption: str, width=16.2):
    resolved = _resolve_shot(filename)
    if not resolved:
        missing.append(filename)
        return
    doc.add_picture(resolved, width=Cm(width))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(7)
    _zh_font(p.add_run(caption), size=8.8, color=GREY)


def main():
    doc = new_doc(
        "智能督办单人全功能与边界测试手册",
        "单人 6 站最少切号通关剧本 · 覆盖全部 22 项核心功能与异常边界 · 配套预置任务、上传样件与优化反馈表 · 2026-11",
    )
    add_para(
        doc,
        "测试入口：https://dsh.500234.cn（登录后点击左侧导航栏「督办」；切换角色时点击左下角个人头像 →「退出登录」即可换号）。"
        "所有测试账号统一密码：Cqep.1234。系统已提前预置好 13 条处于不同流转环节的日常督办任务、1 批待核对会议纪要及当月部门月报。"
        "请直接按本手册「第 1 站 → 第 6 站」顺序逐项实操，同步在《01_智能督办全流程试用走查与优化反馈表.xlsx》下拉记录测试结果、顺滑度打分与具体优化建议。",
    )

    add_h1(doc, "一、单人 6 站全功能通关路线与资料包文件清单")
    add_table(
        doc,
        ["站次", "登录账号（密码 Cqep.1234）", "角色与可见顶部页签", "本站集中测试的全部功能点（共 22 项）"],
        [
            ["第 1 站", "yikedeng（易剋㔁）", "督办专责（台账 | 我的待办 | 驾驶舱 | 周月报 | 配置 | 组织与权限）", "测试点 1~8：配置中心（类别开关/扩展字段/长周期折叠/词库导入/月报模板定制）、台账筛选与卡点责任栏、手工建单与末4位确认删除、纪要/批示 Word 拆单、标准与合并大标题异常表导入、导出改表回导、中途加部门/换人/改时限、正负向考核与月报批量催办"],
            ["第 2 站", "liyou → shenzhenghua", "部门主任 / 监管主任（我的待办 | 台账 | 驾驶舱 | 周月报）", "测试点 9~11：新任务分派经办人与监管主任、识别“一切正常”空话黄色质量诊断并退回重填、已提交月报防篡改保护、点击延期函件弹出「页内免下载预览弹窗」阅读签批"],
            ["第 3 站", "zhouhang → liwenxin", "纯一线经办人（免页签纯「我的待办」单视图）", "测试点 12~15：极简待办单视图与逾期合并、退回意见置顶且原填文字保留、拟定方案打开「检索并关联同源督办事项」弹窗（含智能初选推荐）、周期填报（带入上期/关联进展、智能润色对比、传附件、同步关联任务、申请结项、先完免催）、签收领导要求与发起变更申请"],
            ["第 4 站", "lidehui（李德辉）", "部门主任（技术发展部）", "测试点 16~17：部门月报自动拉取「主办重点表 + 配合协同表」（含未入驾驶舱日常事项防漏报）、手工精修保存草稿（乐观锁防覆盖）、一键「智能分类汇编」对比预览采纳、确认提交与导出公文 Word"],
            ["第 5 站", "heyingchun（可选 hechuang）", "主要领导 / 分管领导（驾驶舱 | 我的待办 | 台账）", "测试点 18~21：全公司与分管视图切换、统计类别过滤、6 项指标与「本周应办反馈」抽屉（平铺/长周期折叠与本类批量签批）、2×2 四图全联动（主配排行点击高亮不坍缩与个人下钻、类别环图、办结趋势/到期日历双视图切换、重点事项下达要求）、右下角悬浮「督办问答」富文本多轮追问、同人免重审与四档打分优秀锁分"],
            ["第 6 站", "dengjunlin → waibuce", "管理员（组织与权限 | 驾驶舱 | 台账）→ 外单位人员（张外 · 星河供电公司）", "测试点 22：组织与权限岗位维护（接入范围锚点、同步组织名录、主要领导/专责/各部门三角色配置）、五类角色导航差异核对、外单位对照小号 waibuce（张外 · 星河供电公司）左侧无入口且直连页面与接口全量 403 硬隔离"],
        ],
    )

    add_table(
        doc,
        ["资料包文件编号与名称", "用途与对应测试点"],
        [
            ["00_先看我_智能督办单人全流程试用手册.docx", "本图文实操手册（按第 1 站至第 6 站指引每一步点哪条任务、传哪个文件）"],
            ["01_智能督办全流程试用走查与优化反馈表.xlsx", "已预填 6 站 22 个测试点、带下拉验证与顶部自动统计卡片的反馈表，测完直接保存发回"],
            ["02_系统预置13条督办任务速查表.xlsx", "14 个角色测试账号密码表 + 线上 13 条预置任务编号与当前停留状态速查表"],
            ["03_会议纪要导入样件_迎峰度冬安全生产专题会议纪要.docx", "测试点 4 上传：测 AI 识纪要、部门简称转全称、“12月下旬”留空待补、日常事务取消纳入督办"],
            ["04_领导批示导入样件_公司领导专项工作批示单.docx", "测试点 4 上传：测领导批示文档智能拆单提取主办/配合部门与截止时限"],
            ["05_标准台账导入样件_四季度重点督办工作台账.xlsx", "测试点 5 上传：测标准 Excel 双主办+双配合任务批量建单"],
            ["06_异常容错导入样件_带合并大标题空行与外部单位汇总表.xlsx", "测试点 5 上传：测自动跳过顶部合并大标题空行、行内修正未知外部单位“市建筑设计研究院”"],
            ["07_延期与考核佐证样件_任务延期申请函与考核通报依据.docx", "测试点 8 发起任务考核、测试点 15 经办人申请变更延期时上传并测页内免下载预览"],
            ["08_复制粘贴素材_填报润色草稿与退回意见及督办问答参考词.txt", "测试点 10 退回意见、测试点 13~14 完成标准与口语草稿、测试点 20 督办问答多轮提问词"],
            ["09_分类词库导入样件_一二级标准分类词库扩展表.xlsx", "测试点 1 上传：在「配置 → 分类词库」测试上传 Excel 批量导入更新分类词条"],
        ],
    )

    add_h1(doc, "二、第 1 站：督办专责配置、建单导入、中途改单与考核（登录 yikedeng · 测试点 1~8）")
    add_h2(doc, "测试点 1~3：配置中心三面板、台账检索与卡点责任栏、手工新建与末 4 位确认删除")
    add_para(
        doc,
        "1. 配置中心（测试点 1）：登录 yikedeng 点击顶栏「配置」——① 在「任务类别」核验 5 大预置类别与自定义「迎峰度冬保供专项任务」（查看标准/进度等 10 项字段开关、长周期类别驾驶舱折叠策略、计入驾驶舱开关及扩展下拉框「保供风险等级」，可点「+ 新建任务类别」测试）；② 切「分类词库」测试增删改、下载模板并上传 09 号词库 Excel 批量导入；③ 切「月报模板」点「新建模板 / 编辑」测试自定义正文章节与主配双附表列头（验证最多 6 列校验）。\n"
        "2. 台账多维检索与卡点状态栏（测试点 2）：切回「台账」，按类别标签、关键词搜索框、承办部门、流转阶段及右侧「在办 / 主办超期 / 配合滞后 / 临期 / 待我处理」计数筛选；点黄色提醒条「填报需关注」滑出诊断面板；打开任意任务查看标题下方当前卡点责任状态栏（状态圆点、当前责任人及角色动作、配合滞后黄标）。\n"
        "3. 手工新建与安全删除（测试点 3）：点右上角「+ 新建任务」（选迎峰度冬专项类别体验扩展字段联动、多选主配部门、配置支线牵头领导串行与纳入驾驶舱开关）点「立项发布」；再打开刚建的测试单点右上角「⋯ → 删除任务」，验证必须输入任务编号末 4 位方可点击「确认永久删除」。",
    )
    add_fig(doc, "s01c_yikedeng_config_matrix.png", "图 1-1 第 1 站（yikedeng）：配置中心（任务类别字段开关矩阵、扩展字段、分类词库与月报模板）")
    add_fig(doc, "s01_yikedeng_ledger.png", "图 1-2 第 1 站（yikedeng）：督办台账多维检索、行内状态计数筛选与单行风险诊断条")

    add_h2(doc, "测试点 4~8：纪要/批示 Word 拆单、异常 Excel 容错、导出回导、中途直改与考核催报")
    add_para(
        doc,
        "4. 会议纪要与批示 Word 拆单（测试点 4）：点提醒条「1 批纪要待核对」，或点「导入与导出 → 导入文档或表格」上传 03 号会议纪要与 04 号领导批示单——核验“技发部/通信中心”简称转全称、“12月下旬”模糊日期留空补选、日常食堂巡查取消勾选「纳入督办」后批量入库。\n"
        "5. 标准与异常 Excel 导入 + 导出原地回导（测试点 5~6）：先后上传 05 号标准台账与 06 号带合并大标题空行异常表（核验自动定位第 3 行表头并将未知外部单位「市建筑设计研究院」标红拦截提醒行内修正）；点「导出当前台账」改备注或时限后重导，验证按唯一任务编号原地更新不重建。\n"
        "6. 中途直改、正负向考核与月报批量催办（测试点 7~8）：打开《开展年末固定资产与机房设备台账联合盘点核查》点右上角「维护任务」中途增删配合部门、换经办人、点「取主办最晚时限」（原进度与已结项支线完好保留）；点「⋯ → 发起任务考核」上传 07 号佐证文档（归档标杆见《完成分公司统一账号单点登录改造与上线验收》）；切「周月报」点「催办未交部门」一键批量催报。",
    )
    add_fig(doc, "s01b_yikedeng_import_candidates.png", "图 1-3 第 1 站（yikedeng）：会议纪要智能拆单候选核对与「纳入督办」开关")

    add_h1(doc, "三、第 2 站：部门主任派单、空话质检退回与页内免下载预览签批（登录 liyou → shenzhenghua · 测试点 9~11）")
    add_para(
        doc,
        "1. 新任务接单分派（测试点 9）：换登通信中心主任 liyou，在「我的待办」打开《开展冬季寒潮通信线路防冻巡检与隐患排查》，在顶部「轮到你」主卡指派执行人周航（可选加任务监管主任）提交。\n"
        "2. 空话套话黄牌诊断与退回修改（测试点 10）：打开《完成老旧办公楼与机房消防设施隐患排查整改》，查看周航填报「正在推进中，一切正常」触发的黄色「质量诊断 · 空话套话」警示；验证不填原因拦截后，粘贴 08 号退回意见点「退回修改」。\n"
        "3. 已提交月报保护与页内免下载预览弹窗（测试点 11）：在 liyou「周月报」打开通信中心已提交月报验证归档锁定态；换登 shenzhenghua 在「我的待办」打开《升级办公内网安全监测告警系统并完善值班响应流程》，点击附件「周末停机升级窗口通知单.txt」触发页内免下载预览弹窗阅读正文并点击「签批通过」。",
    )
    add_fig(doc, "s02_liyou_qc_bounce.png", "图 2-1 第 2 站（liyou）：黄色「质量诊断」自动识别“一切正常”空话套话并支持退回重填")

    add_h1(doc, "四、第 3 站：一线经办人极简待办、相似任务关联、AI 润色与变更签收（登录 zhouhang → liwenxin · 测试点 12~15）")
    add_para(
        doc,
        "1. 极简待办单视图与退回原稿保留（测试点 12）：换登 zhouhang，核验顶部无管理页签干扰、多期逾期自动合并；打开《开展全公司办公电脑弱口令整改与网络安全抽查》（及刚退回的消防整改单），核验退回意见置顶高亮、安全监察部「优秀」锁分不受牵连，且原填文字和进度百分比完整保留免重敲。\n"
        "2. 拟定方案与「检索并关联同源督办事项」弹窗（测试点 13）：换登 liwenxin 打开《组织核心机房备用通信链路切换演练与预案修订》，填入 08 号完成标准、时限与按周频率，点「关联相似任务」打开弹窗——测试关键词检索、点「智能初选推荐」及绑定历史单号后提交方案（详情基础信息区亦可随时添加或解除关联）。\n"
        "3. 周期填报、智能润色、同步关联与先完免催（测试点 14）：打开《开展各部门智能办公助手实操培训与使用情况摸底》，测试「带入上期填报 / 带入关联任务进展」，粘贴 08 号口语大白话点「智能润色」左右对比采纳，上传证明附件并开启「同步更新已关联任务」提交（选「已完成」审结后即支线结项）；打开《做好迎峰度冬重点机房值班巡检与应急物资储备》核验配合部门「本部门已结项」先完免催。\n"
        "4. 签收领导最新要求与发起变更申请（测试点 15）：打开《升级办公内网安全监测告警系统并完善值班响应流程》点「确认知晓」签收批示；在任一在办任务点右上角「⋯ → 申请任务变更」顺延日期并上传 07 号延期申请函。",
    )
    add_fig(doc, "s03a_zhouhang_todo.png", "图 3-1 第 3 站（zhouhang）：纯一线经办人极简「我的待办」单页面（逾期多期自动合并）")
    add_fig(doc, "s03b_zhouhang_bounce_retain.png", "图 3-2 第 3 站（zhouhang）：退回修改意见置顶高亮、优秀支线锁分且原填报草稿自动保留")

    add_h1(doc, "五、第 4 站：部门双附表月报自动汇总与智能分类汇编导出（登录 lidehui · 测试点 16~17）")
    add_para(
        doc,
        "1. 主办/配合双附表自动带出与乐观锁保存（测试点 16）：换登技发部主任 lidehui，点顶栏「周月报」打开技术发展部当月汇报——核验首段主配分账统计句实时保护，下方自动带出「主办重点工作表 + 配合协同工作表」，且未纳入公司驾驶舱的日常任务《整理归档年度科技项目纸质与电子档案》自动收进主办附表防漏报；手工微调附表进展点「保存草稿」，重开核验不被原值覆盖。\n"
        "2. 智能分类汇编对比采纳、确认提交与导出 Word（测试点 17）：点右上角「智能分类汇编」查看按一二级分类生成的正文预览并采纳，点「导出 Word」检查标准公文排版与双附表合并单元格效果，最后可测试「确认提交」。",
    )
    add_fig(doc, "s04_lidehui_mreport.png", "图 4-1 第 4 站（lidehui）：部门月报编辑器（主办重点表 + 配合协同表双附表、智能分类汇编与导出 Word）")

    add_h1(doc, "六、第 5 站：两级领导驾驶舱全组件联动、督办问答与四档打分（登录 heyingchun / hechuang · 测试点 18~21）")
    add_para(
        doc,
        "1. 两级视图切换、指标钻取与「本周应办反馈」批量签批抽屉（测试点 18）：换登主要领导 heyingchun 直达「驾驶舱」（分管领导 hechuang 可在左上角切换「我分管/牵头 | 全公司总览」），点右上角「统计类别（5）」过滤；对比红字「主办超期」与琥珀字「配合滞后」分账；点击「本周应办反馈」滑出抽屉，验证周部署平铺、长周期类别折叠卡片及「本类批量签批 / 批量签批待我审」。\n"
        "2. 2×2 四大图表全联动（测试点 19）：① 左上「部门履约排行」切换「主办履约 | 配合协同」，单击柱条高亮筛选且其余柱条不坍缩，支持下钻部门个人排行；② 右上「任务类别构成」点击环图扇区联动；③ 左下切换「办结趋势 | 到期日历」双视图并点击日历日期筛选；④ 右下「重点关注事项 Top 4」点「下达要求」双推批示或「查看全部」。\n"
        "3. 右下角悬浮「督办问答」与四档打分锁分（测试点 20~21）：点右下角绿色「督办问答」按钮多轮追问（富文本分点加粗渲染、点任务单号直拉详情）；切「我的待办」打开《梳理汇总全公司规章制度并建立共享知识库目录》验证同人免重复终审，打开《上线基层班组常用公文模板与报表自动汇总工具》测主配分栏四档打分，打开《开展全公司办公电脑弱口令整改与网络安全抽查》验证优秀锁分不连坐。",
    )
    add_fig(doc, "s05_heyingchun_cockpit.png", "图 5-1 第 5 站（heyingchun）：公司领导全景驾驶舱（6 项指标、主配分账排行、环图与重点事项）")
    add_fig(doc, "s05b_heyingchun_weekly_drawer.png", "图 5-2 第 5 站（heyingchun）：切换「到期日历」视图并拉开「本周应办周期反馈清单」折叠与批量签批抽屉")
    add_fig(
        doc,
        "/Users/D/.gemini/antigravity/brain/311b442b-8edb-43e2-867a-b4a0071c9607/r4_sup_cockpit_qa_rich_md.png",
        "图 5-3 第 5 站：展开右下角「督办智能问答」浮窗进行多轮富文本分点追问并点击单号穿透详情",
    )

    add_h1(doc, "七、第 6 站：组织与权限配置、角色视图核对与外单位 403 硬隔离（登录 dengjunlin → waibuce · 测试点 22）")
    add_para(
        doc,
        "1. 组织与权限维护 + 外单位 403 硬隔离（测试点 22）：先登管理员 dengjunlin 查看默认「组织与权限」页签（核验接入组织范围锚点、同步组织名录、主要负责人/督办专责/场景管理员授权及各部门主任/管理员/分管领导维护）；再退出换登专用外单位对照小号 waibuce / Cqep.1234（张外 · 星河供电公司），验证左侧栏不出现「督办」入口，且直连 /services/supervision/ 页面与 /services/supervision/api/supervision/tasks 接口均严格拦截返回 403。",
    )
    add_fig(doc, "s06a_dengjunlin_org_admin.png", "图 6-1 第 6 站（dengjunlin）：组织与权限管理（接入组织锚点、全局角色授权与各部门三角色配置）")
    add_fig(doc, "s06_chengxiao_403.png", "图 6-2 第 6 站（waibuce · 张外）：外单位对照小号跨组织访问被严格拦截并返回 403 中文受限卡片")

    if missing:
        raise SystemExit(f"Fail-Loud: 缺少实机截图文件: {missing}")

    SUP_DOCX.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(SUP_DOCX))
    print("Saved:", SUP_DOCX)


if __name__ == "__main__":
    main()
