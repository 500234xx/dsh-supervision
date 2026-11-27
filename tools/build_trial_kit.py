"""生成智能督办单人全功能测试资料包与预填反馈表：
1. 同源维护 docs/trial-kit/ 下全部仿真样件与速查表（保持单元门禁 1:1 对齐）；
2. 用 openpyxl 生成专业美观、首行冻结、自动列宽、带下拉数据验证与顶部自动汇总统计卡片的
   《01_智能督办全流程试用走查与优化反馈表.xlsx》（按单人 6 站通关顺序完整预填 22 个核心功能与异常边界测试点）；
3. 一键打包生成 docs/智能督办试用资料包.zip（内含 00_ 手册 Word、01_ 预填反馈表 Excel、02_ 13条预置任务速查表 Excel
   及 03~09 号会议纪要 Word、领导批示 Word、标准与合并大标题异常 Excel、延期考核依据 Word、复制粘贴素材 txt、分类词库导入 Excel）。
"""
from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = REPO_ROOT / "docs"
KIT_DIR = DOCS_DIR / "trial-kit"
ZIP_PATH = DOCS_DIR / "智能督办试用资料包.zip"
MANUAL_DOCX = DOCS_DIR / "督办操作手册.docx"

THIN_BORDER = Border(
    left=Side(style="thin", color="D5E0DD"),
    right=Side(style="thin", color="D5E0DD"),
    top=Side(style="thin", color="D5E0DD"),
    bottom=Side(style="thin", color="D5E0DD"),
)
INPUT_BORDER = Border(
    left=Side(style="thin", color="8AB8B0"),
    right=Side(style="thin", color="8AB8B0"),
    top=Side(style="thin", color="8AB8B0"),
    bottom=Side(style="thin", color="8AB8B0"),
)


def _zh(run, font_name="仿宋_GB2312", size=14, bold=False, color=None):
    run.font.name = font_name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), font_name)
    run.font.size = Pt(size)
    run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color


def build_01_minutes_docx() -> Path:
    doc = Document()
    p_h = doc.add_paragraph()
    p_h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _zh(p_h.add_run("国网重庆信通公司冬季安全生产暨年末重点工作专题会议纪要"), "方正小标宋简体", 20, bold=True, color=RGBColor(0xC4, 0x1E, 0x1E))

    p_sub = doc.add_paragraph()
    p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _zh(p_sub.add_run("渝电信通纪〔2026〕24号"), "仿宋_GB2312", 13)

    p_meta = doc.add_paragraph()
    _zh(
        p_meta.add_run(
            "会议时间：2026年11月27日    主持：何迎春\n"
            "参会人员：何闯、黄正杰，综合部、技发部、安监部、平台中心、通信中心、调控中心、数运中心负责人。"
        ),
        size=13,
    )

    items = [
        (
            "一、办公楼与机房冬季用电安全联合检查：",
            "由技发部、数字平台架构中心共同牵头主办，通信建设运维中心、安监部配合，于2026年12月25日前完成全部办公楼层大功率电器排查与机房备用电源带载测试，确保冬季用电零隐患。",
        ),
        (
            "二、年末重点采购合同履约验收与结算归档：",
            "由安全监察部主办，综合部、数运中心配合，于2026年12月18日前完成年度安全技改类合同到货验收单核对与档案移交。",
        ),
        (
            "三、年度信息化运维服务满意度调查（测试模糊日期留空补齐）：",
            "由数字业务服务中心主办，财务资产部配合，于12月下旬前完成各部门办公电脑与网络运维满意度问卷统计（原文未写明具体哪一天，导入核对时系统保持留空，由专责手动选定具体日期）。",
        ),
        (
            "四、园区食堂卫生与冬季绿植防寒日常巡查（测试日常事务取消纳入督办）：",
            "由综合管理部按月做好员工食堂留样检查与园区绿植防冻维护（属于部门日常例行工作，导入核对时可取消勾选“纳入督办”，仅入部门月报而不计入公司督办总数）。",
        ),
    ]
    for title, body in items:
        p = doc.add_paragraph()
        p.paragraph_format.first_line_indent = Pt(28)
        p.paragraph_format.line_spacing = Pt(26)
        _zh(p.add_run(title), "黑体", 14, bold=True)
        _zh(p.add_run(body), "仿宋_GB2312", 14)

    out = KIT_DIR / "01_督办专责_AI导入测试_迎峰度冬保电专题会议纪要.docx"
    doc.save(out)
    return out


def build_02_standard_ledger_xlsx() -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "四季度重点督办台账"
    headers = [
        "任务编号", "任务类别", "一级分类", "二级分类", "三级分类",
        "重点工作事项", "主办部门", "配合部门", "交办日期", "完成时限", "反馈频率", "是否纳入督办", "备注",
    ]
    ws.append(headers)
    fill = PatternFill("solid", fgColor="EDF6F4")
    for idx in range(1, len(headers) + 1):
        c = ws.cell(1, idx)
        c.font = Font(name="PingFang SC", bold=True, color="005447")
        c.fill = fill
        c.border = THIN_BORDER

    rows = [
        [
            "", "周月会部署任务", "安全生产", "应急管理", "车辆与物资",
            "开展冬季雨雪天气公务及抢修车辆防滑链配备与安全检查",
            "通信建设运维中心、调控中心", "安全监察部、综合管理部",
            "2026-11-27", "2026-12-22", "按周", "是",
            "双主办+双配合部门协同示例",
        ],
        [
            "", "年度目标任务", "企业治理", "综合行政", "预算结算",
            "完成四季度各部门专项项目预算执行进度核对与报销入账",
            "数据资产运营中心", "财务资产部、数字平台架构中心",
            "2026-11-27", "2026-12-28", "按月", "是",
            "按月反馈跨部门协同示例",
        ],
        [
            "", "周月会部署任务", "企业治理", "综合行政", "图书资料",
            "完成四季度部门专业书籍与培训教材登记归档",
            "综合管理部", "",
            "2026-11-27", "2026-12-30", "按月", "否",
            "日常内部事项（不计入公司督办总数，仅进部门月报）",
        ],
    ]
    for r in rows:
        ws.append(r)
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, max_col=len(headers)):
        for c in row:
            c.alignment = Alignment(vertical="center", wrap_text=True)
            c.border = THIN_BORDER
    widths = [14, 18, 14, 14, 14, 42, 24, 24, 14, 14, 12, 14, 28]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    out = KIT_DIR / "02_督办专责_AI导入测试_四季度数字化重点工作督办台账.xlsx"
    wb.save(out)
    return out


def build_03_directive_docx() -> Path:
    doc = Document()
    p_h = doc.add_paragraph()
    p_h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _zh(p_h.add_run("公司领导专项工作批示单"), "方正小标宋简体", 20, bold=True, color=RGBColor(0xC4, 0x1E, 0x1E))

    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = Pt(26)
    _zh(
        p.add_run(
            "批示日期：2026年11月27日    批示领导：何迎春\n\n"
            "【批示内容】\n"
            "近期气温骤降，请通信建设运维中心牵头，技术发展部、调控中心配合，"
            "于12月10日前完成各办公点及机房空调制热、供水管道防冻与应急电源全面检查，发现问题立行立改；"
            "请安全监察部同步做好现场安全抽查。"
        ),
        size=14,
    )
    out = KIT_DIR / "03_督办专责_领导专项批示件导入样例.docx"
    doc.save(out)
    return out


def build_07_dirty_edge_xlsx() -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "基层原始报送汇总表"
    ws.append(["2026年四季度重点工作基层原始汇总表（含顶部合并大标题、空行、部门简称与外部未知单位）", "", "", "", "", "", ""])
    ws.merge_cells("A1:G1")
    ws["A1"].font = Font(name="PingFang SC", size=13, bold=True, color="141A19")
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 28
    ws.append([])
    ws.append(["工作事项名称", "主办单位", "协办单位", "一级分类", "二级分类", "要求时限", "备注说明"])
    head_fill = PatternFill("solid", fgColor="EDF6F4")
    for idx in range(1, 8):
        c = ws.cell(3, idx)
        c.font = Font(name="PingFang SC", bold=True, color="005447")
        c.fill = head_fill
        c.border = THIN_BORDER
    ws.append([
        "完成新办公区会议室投屏与视频会议设备调试",
        "通信中心",
        "技发部、平台中心",
        "企业治理",
        "综合行政",
        "2026-12-19",
        "测试“通信中心/技发部/平台中心”简称自动识别为正式部门全称",
    ])
    ws.append([
        "配合外部设计院完成新机房装修消防图纸复核",
        "技术发展部",
        "市建筑设计研究院",
        "安全生产",
        "安全管理",
        "2026-12-26",
        "含公司外未知单位名称，导入核对时应标红拦截提示人工行内修正",
    ])
    widths = [40, 18, 22, 14, 14, 14, 34]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    out = KIT_DIR / "07_专责异常容错测试_带空行大标题与外部未知处室台账.xlsx"
    wb.save(out)
    return out


def build_08_midstream_change_and_assess_docx() -> Path:
    doc = Document()
    p_h = doc.add_paragraph()
    p_h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _zh(p_h.add_run("督办任务延期申请函与专项考核通报依据样件"), "方正小标宋简体", 18, bold=True)

    p1 = doc.add_paragraph()
    _zh(p1.add_run("一、关于申请顺延《升级办公内网安全监测告警系统》完成时限的说明"), "黑体", 14, bold=True)
    p1b = doc.add_paragraph()
    _zh(
        p1b.add_run(
            "因上级单位统一安排在12月5日夜间窗口进行主站升级，本部门联调测试需顺延一周完成，"
            "特申请将完成时限调整至2026-12-18，验收标准保持不变。"
        ),
        size=13,
    )

    p2 = doc.add_paragraph()
    _zh(p2.add_run("二、督办专项考核依据（通报表扬 / 督办问责通用附件）"), "黑体", 14, bold=True)
    p2b = doc.add_paragraph()
    _zh(
        p2b.add_run(
            "依据公司《重点工作督办管理办法》：对按期高质量完成重点攻坚并获评“优秀”的部门予以通报表扬加分；"
            "对无故超期或连续敷衍填报被退回的予以督办通报提醒。"
        ),
        size=13,
    )
    out = KIT_DIR / "08_过程中途调整与专项考核佐证包_延期申请函与考核通报依据.docx"
    doc.save(out)
    return out


def build_09_dict_import_xlsx() -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "一二级分类词库"
    head_fill = PatternFill("solid", fgColor="EDF6F4")
    headers = ["Ⅰ级分类", "Ⅱ级分类", "排序号（可选）"]
    ws.append(headers)
    for i in range(1, 4):
        c = ws.cell(1, i)
        c.font = Font(name="PingFang SC", bold=True, color="005447")
        c.fill = head_fill
        c.border = THIN_BORDER
    sample_rows = [
        ["电力保供", "极端天气特巡", 55],
        ["数智赋能", "智能办公应用", 105],
        ["企业治理", "资产盘点核查", 165],
    ]
    for r in sample_rows:
        ws.append(r)
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, max_col=3):
        for c in row:
            c.border = THIN_BORDER
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 26
    ws.column_dimensions["C"].width = 18
    ws.freeze_panes = "A2"
    out = KIT_DIR / "10_分类词库导入样件_一二级标准分类词库扩展表.xlsx"
    wb.save(out)
    return out


def build_copy_paste_txt_and_mds() -> Path:
    txt = """====================================================================
智能督办单人全功能测试 · 直接复制粘贴素材卡（对应第 1 / 2 / 3 / 5 站）
====================================================================

【第 1 站 · 手工新建并测试末 4 位二次确认删除的临时任务标题】
【测试新建与删除】临时通信电源巡检测试单

--------------------------------------------------------------------
【第 2 站 · 部门主任 liyou 退回敷衍填报意见（测试点 10）】
（对应任务：《完成老旧办公楼与机房消防设施隐患排查整改》）
请写清楚目前已排查了几栋楼、更换了多少具过期灭火器，以及剩余隐患哪天改完，补充具体数字后再提交。

--------------------------------------------------------------------
【第 3 站 · 一线经办人 liwenxin 拟定承接方案量化完成标准（测试点 13）】
（对应任务：《组织核心机房备用通信链路切换演练与预案修订》）
12月15日前完成主备通信线路现场切换演练，整理演练记录表并修订应急值班手册。

--------------------------------------------------------------------
【第 3 站 · 一线经办人 liwenxin 周进度口语草稿（测试点 14“智能润色”对比）】
（对应任务：《开展各部门智能办公助手实操培训与使用情况摸底》）
这周已经给综合部、财务部等6个部门做了现场培训，大家试用了写公文和做表格，收集了38条意见，下周把剩下4个部门培训完。

--------------------------------------------------------------------
【第 3 站 · 反例测试：输入空话套话触发黄色“质量诊断”】
正在推进中，一切正常

--------------------------------------------------------------------
【第 5 站 · 公司领导 heyingchun 右下角“督办问答”多轮连续追问参考词（测试点 20）】
第 1 问：请分点列出当前主办超期和配合滞后的部门名称及对应督办事项。
第 2 问（多轮追问）：技术发展部手头正在推进哪些重点任务？目前进展百分比各是多少？
第 3 问：目前已按期办结归档的任务是哪一项？
"""
    txt_path = KIT_DIR / "08_复制粘贴素材_填报润色草稿与退回意见及督办问答参考词.txt"
    txt_path.write_text(txt, encoding="utf-8")

    (KIT_DIR / "04_一线经办_周期填报与AI润色及变更申请素材.md").write_text(
        "# 一线经办人（liwenxin / zhouhang）测试复制素材\n\n" + txt, encoding="utf-8"
    )
    (KIT_DIR / "05_部门负责人_审核把关与部门驾驶舱及免锁月报素材.md").write_text(
        "# 部门负责人（liyou / lidehui / shenzhenghua）测试素材\n\n"
        "- 新单派人（liyou）：打开《开展冬季寒潮通信线路防冻巡检与隐患排查》指派周航。\n"
        "- 空话退回（liyou）：打开《完成老旧办公楼与机房消防设施隐患排查整改》，查看黄色质量诊断并退回重填。\n"
        "- 页内预览签批（shenzhenghua）：打开《升级办公内网安全监测告警系统并完善值班响应流程》，点附件弹窗在线阅读并签批。\n"
        "- 双表月报（lidehui）：进入「周月报」打开技术发展部月报，点「智能分类汇编」预览采纳并导出 Word。\n",
        encoding="utf-8",
    )
    (KIT_DIR / "06_公司领导_驾驶舱穿透批示与智能问数指令集.md").write_text(
        "# 公司领导（heyingchun / hechuang）测试指令卡\n\n"
        "- 驾驶舱全联动：对比红字「主办超期」与琥珀字「配合滞后」；点「本周应办反馈」测长周期折叠与本类批量签批；切换「办结趋势 | 到期日历」。\n"
        "- 右下角「督办问答」：点击绿色悬浮按钮多轮追问并点击任务单号穿透详情。\n"
        "- 待办审批（heyingchun）：《梳理汇总全公司规章制度并建立共享知识库目录》测同人免重审；《上线基层班组常用公文模板与报表自动汇总工具》测四档打分。\n",
        encoding="utf-8",
    )
    (KIT_DIR / "09_单人通关剧本_督办全流程闭环与十二大业务边界演练清单.md").write_text(
        (DOCS_DIR / "manual.md").read_text(encoding="utf-8") if (DOCS_DIR / "manual.md").exists() else txt,
        encoding="utf-8",
    )
    return txt_path


ACCOUNT_ROWS = [
    ["1. 督办专责兼管理员", "易剋㔁", "yikedeng", "Cqep.1234", "综合管理部", "督办专责 + 督办管理员 + 综管/党建/财资主任", "台账 | 我的待办 | 驾驶舱 | 周月报 | 配置 | 组织与权限", "台账", "第 1 站主测（测试点 1~8）：配置中心三面板、台账多维筛选与卡点栏、手工建单与末4位确认删除、纪要/批示识文、标准与异常表导入、导出回导、中途维护任务、正负向考核与月报批量催办"],
    ["2. 公司主要负责人", "何迎春", "heyingchun", "Cqep.1234", "信息通信分公司领导班子", "主要负责人 + 任务下达领导 + 党建部分管", "驾驶舱 | 我的待办 | 台账", "驾驶舱（全公司）", "第 5 站主测（测试点 18~21）：全公司驾驶舱、本周应办折叠与批量签批、主配排行/环图/到期日历全联动、悬浮「督办问答」多轮追问、免重复终审、办结四档打分与优秀锁分"],
    ["3. 公司分管领导", "何闯", "hechuang", "Cqep.1234", "信息通信分公司领导班子", "分管领导（技发/综管/业务/平台/数资）+ 牵头领导", "驾驶舱 | 我的待办 | 台账", "驾驶舱（分管）", "第 5 站联测：默认展示本人分管事项，顶栏一键切换「我分管/牵头 | 全公司总览」，对重点事项下达最新要求"],
    ["3. 公司分管领导", "黄正杰", "huangzhengjie", "Cqep.1234", "信息通信分公司领导班子", "分管领导（安监/财资/调控/通信）+ 牵头领导", "驾驶舱 | 我的待办 | 台账", "驾驶舱（分管）", "切换「主办履约 | 配合协同」排行视角，对比通信中心主办超期红灯与配合滞后黄灯"],
    ["4. 部门主任", "李由", "liyou", "Cqep.1234", "通信建设运维中心", "部门负责人 + 部门管理员（通信/调控）", "我的待办 | 台账 | 驾驶舱 | 周月报", "我的待办", "第 2 站主测（测试点 9~11）：给新任务指派经办人、查看“一切正常”空话黄色质量诊断并退回重填、核验已提交月报防篡改锁定态"],
    ["4. 部门主任 / 监管主任", "沈正华", "shenzhenghua", "Cqep.1234", "数字平台架构中心", "部门负责人 + 跨部门任务监管主任", "我的待办 | 台账 | 驾驶舱 | 周月报", "我的待办", "第 2 站联测（测试点 11）：点击延期申请附件弹出「页内免下载预览弹窗」在线阅读正文并签批通过"],
    ["4. 部门主任", "李德辉", "lidehui", "Cqep.1234", "技术发展部", "部门负责人 + 部门管理员（技发/数资）", "我的待办 | 台账 | 驾驶舱 | 周月报", "我的待办", "第 4 站主测（测试点 16~17）：技术发展部月报（主办+配合双附表含日常事项防漏报、乐观锁保存、智能分类汇编对比采纳、确认提交与导出 Word）"],
    ["4. 部门主任", "陈宇", "chenyu", "Cqep.1234", "安全监察部", "部门负责人 + 部门管理员（安监部）", "我的待办 | 台账 | 驾驶舱 | 周月报", "我的待办", "安全监察部任务指派、周期填报审核与部门驾驶舱查看"],
    ["5. 一线经办人", "周航", "zhouhang", "Cqep.1234", "通信建设运维中心", "具体执行人", "我的待办（单页面）", "我的待办", "第 3 站主测（测试点 12）：纯一线极简待办单视图、多期逾期合并提示、退回修改意见置顶高亮且原填报文字与进度自动保留"],
    ["5. 一线经办人", "李文鑫", "liwenxin", "Cqep.1234", "技术发展部", "具体执行人", "我的待办（单页面）", "我的待办", "第 3 站主测（测试点 13~15）：拟定方案并打开「检索并关联同源督办事项」弹窗（含智能初选推荐）、周期填报智能润色与同步关联任务、先完免催、签收领导要求与申请变更"],
    ["5. 一线经办人", "林静", "linjing", "Cqep.1234", "数字平台架构中心", "具体执行人", "我的待办（单页面）", "我的待办", "数字平台架构中心在办任务周期填报与方案协同"],
    ["5. 一线经办人", "王睿", "wangrui", "Cqep.1234", "安全监察部", "具体执行人", "我的待办（单页面）", "我的待办", "安全监察部配合支线先行办结示例执行人"],
    ["6. 平台兼督办管理员", "邓钧霖", "dengjunlin", "Cqep.1234", "数字平台架构中心", "平台管理员 + 督办管理员", "组织与权限 | 驾驶舱 | 台账", "组织与权限", "第 6 站联测（测试点 22）：核验接入组织范围锚点、立即同步组织与人员、维护主要负责人/督办专责与各部门三角色"],
    ["7. 外部单位人员（测隔离）", "张外", "waibuce", "Cqep.1234", "星河供电公司（非信通公司范围）", "无督办接入范围权限", "左侧栏不显示督办（403 拦截）", "无权受限页", "第 6 站主测（测试点 22）：专用外单位对照小号，验证左侧无督办入口、直连督办页面与 API 接口均严格拦截返回 403"],
]

SEED_TASK_ROWS = [
    ["纪要导入待办批次", "周月会部署任务", "待专责核对发布（3条候选）", "第1站 · yikedeng", "2026年11月信通公司周月例会重点工作部署纪要.docx", "含2条重点工作 + 1条日常办公用品巡查（建议取消纳入督办）；点台账顶部提醒条即可核对发布"],
    ["T1 · GKEZ7HSJDUQY", "月度目标任务", "部门日常工作（不计入公司督办）", "第4站 · lidehui / yikedeng", "整理归档年度科技项目纸质与电子档案", "主办：技术发展部。不计入公司驾驶舱总数，但自动收进技术发展部当月「周月报」主办附表"],
    ["T2 · GDJJWEM9X52A", "领导指示批示任务", "待部门主任指派经办人", "第2站 · liyou / lidehui", "开展冬季寒潮通信线路防冻巡检与隐患排查", "主办：技术发展部；配合：通信建设运维中心。部门主任点开即可选择经办人与可选监管主任"],
    ["T3 · GRSWLXN4TJLV", "周月会部署任务", "待经办人制定计划（测相似关联弹窗）", "第3站 · liwenxin / zhouhang", "组织核心机房备用通信链路切换演练与预案修订", "由李文鑫、周航填写完成标准、计划时限与频率，点「关联相似任务」打开检索与智能推荐弹窗"],
    ["T4 · G2GBCGL2FD7N", "年度目标任务", "待主要领导一次终审（免重复审批）", "第5站 · heyingchun", "梳理汇总全公司规章制度并建立共享知识库目录", "何迎春同时在部门牵头链和全单终审位，前序自动合并跳过，只需在最后一步点一次通过"],
    ["T5 · GLSGDS1D336S", "周月会部署任务", "本周待填报进度（测智能润色与同步关联）", "第3站 · liwenxin", "开展各部门智能办公助手实操培训与使用情况摸底", "李文鑫测带入进展、输入口语要点点「智能润色」、开启同步更新关联任务开关"],
    ["T6 · GZD6PJSQYLLS", "迎峰度冬保供专项任务", "配合部门先干完免催报 + 自定义字段", "第3站 · liwenxin / zhouhang", "做好迎峰度冬重点机房值班巡检与应急物资储备", "带自定义扩展字段「保供风险等级=Ⅰ级特保」；配合部门通信中心已提前结项不再每周催报"],
    ["T7 · G95SR5MNATHP", "“1388”“235”落地举措", "各部门均已完成 · 待领导四档打分", "第5站 · heyingchun", "上线基层班组常用公文模板与报表自动汇总工具", "按上主办/下配合分栏为各部门必选「优秀 / 良好 / 合格 / 未完成」四档等次"],
    ["T8 · GW0LQMKXMXG0", "周月会部署任务", "局部退回重改 + 已评优秀部门锁分", "第3/5站 · zhouhang / heyingchun", "开展全公司办公电脑弱口令整改与网络安全抽查", "安全监察部已评「优秀」锁分不连坐；仅通信中心评「未完成」单独退回补充，原草稿自动保留"],
    ["T9 · GZQ04FAA445V", "月度目标任务", "主办超期红灯 + 敷衍空话自动标黄", "第2/3站 · liyou → zhouhang", "完成老旧办公楼与机房消防设施隐患排查整改", "通信中心主办超期3天，且经办人填报空话「正在推进中，一切正常」被黄色质量诊断提醒退回"],
    ["T10 · GAECFGHU2KM6", "周月会部署任务", "仅配合部门滞后亮黄灯（主办正常）", "第5站 · heyingchun / hechuang", "完成应急通信保障车设备检修与现场联调测试", "技发部主办正常推进75%，仅通信中心配合超期，单独亮琥珀色「配合滞后」不冤枉主办部门"],
    ["T11 · GLFX32GBAMNN", "周月会部署任务", "申请延期页内预览签批 + 领导最新要求", "第2/3站 · shenzhenghua / liwenxin", "升级办公内网安全监测告警系统并完善值班响应流程", "沈正华点附件触发「页内免下载预览弹窗」审阅签批延期；李文鑫点「确认知晓」签收何迎春最新要求"],
    ["T12 · GS2GBZ73864K", "年度目标任务", "已按期办结归档（优秀）+ 通报表扬记录", "第1站 · yikedeng", "完成分公司统一账号单点登录改造与上线验收", "主协办均获评「优秀」归档，附通报表扬正向考核记录（可在线预览与下载考核依据文件）"],
    ["T13 · GETRDWNSPVVA", "年度目标任务", "双主办+双配合大单 + 中途维护任务", "第1站 · yikedeng", "开展年末固定资产与机房设备台账联合盘点核查", "2个主办（技发部+平台中心）+ 2个配合（通信中心+安监部已先结项）；供测试中途加部门、换人、对齐时限"],
    ["当月双表月报", "部门周月报", "技发部待汇编 / 通信中心已提交", "第4/2站 · lidehui / liyou", "2026年当月部门工作情况汇报（主办表 + 配合表）", "自动汇总本部门主办与配合双附表，支持自定义模板、智能分类汇编生成正文并导出标准公文 Word"],
]


def _write_quick_ref_workbook(out_path: Path, *, sheet1_name: str, sheet2_name: str) -> Path:
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = sheet1_name

    title_fill = PatternFill("solid", fgColor="006B5B")
    sub_fill = PatternFill("solid", fgColor="EDF6F4")
    head_fill = PatternFill("solid", fgColor="E2F1EE")

    h1 = ["角色分组", "姓名", "登录账号", "统一密码", "所属部门 / 组织", "系统角色", "可见导航页签", "默认首页", "单人全功能测试重点说明"]
    ws1.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(h1))
    ws1.cell(1, 1, "智能督办全角色测试账号与权限视图速查表（单人 6 站通关配套）").font = Font(name="PingFang SC", size=14, bold=True, color="FFFFFF")
    ws1.cell(1, 1).fill = title_fill
    ws1.cell(1, 1).alignment = Alignment(horizontal="center", vertical="center")
    ws1.row_dimensions[1].height = 28

    ws1.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(h1))
    ws1.cell(2, 1, "测试网址：https://dsh.500234.cn  |  统一密码：Cqep.1234  |  接入组织范围：国网重庆信通公司（信息通信分公司）").font = Font(name="PingFang SC", size=10, bold=True, color="005447")
    ws1.cell(2, 1).fill = sub_fill
    ws1.cell(2, 1).alignment = Alignment(horizontal="center", vertical="center")
    ws1.row_dimensions[2].height = 22

    for c_idx, col_name in enumerate(h1, 1):
        c = ws1.cell(3, c_idx, col_name)
        c.font = Font(name="PingFang SC", size=10, bold=True, color="005447")
        c.fill = head_fill
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = THIN_BORDER
    ws1.row_dimensions[3].height = 24

    for r_idx, row in enumerate(ACCOUNT_ROWS, 4):
        for c_idx, val in enumerate(row, 1):
            c = ws1.cell(r_idx, c_idx, val)
            c.font = Font(name="PingFang SC", size=9.5, bold=(c_idx == 3))
            c.alignment = Alignment(vertical="center", wrap_text=True, horizontal="center" if c_idx in (2, 3, 4, 8) else "left")
            c.border = THIN_BORDER
            if r_idx % 2 == 1:
                c.fill = PatternFill("solid", fgColor="F9FBFA")
        ws1.row_dimensions[r_idx].height = 36

    w1 = [20, 10, 15, 12, 22, 28, 30, 15, 54]
    for i, w in enumerate(w1, 1):
        ws1.column_dimensions[get_column_letter(i)].width = w
    ws1.freeze_panes = "A4"

    ws2 = wb.create_sheet(sheet2_name)
    h2 = ["预置序号 / 任务编号", "任务类别", "当前所处环节与边界场景", "对应测试站次与账号", "线上预置任务精确标题", "主办/配合分工与核验要点"]
    ws2.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(h2))
    ws2.cell(1, 1, "系统预置 13 条督办测试任务、待核对纪要批次与部门月报速查清单").font = Font(name="PingFang SC", size=14, bold=True, color="FFFFFF")
    ws2.cell(1, 1).fill = title_fill
    ws2.cell(1, 1).alignment = Alignment(horizontal="center", vertical="center")
    ws2.row_dimensions[1].height = 28

    ws2.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(h2))
    ws2.cell(2, 1, "全部预置任务已就绪，可直接按任务标题搜索或进入对应账号「我的待办」打开验证").font = Font(name="PingFang SC", size=10, bold=True, color="005447")
    ws2.cell(2, 1).fill = sub_fill
    ws2.cell(2, 1).alignment = Alignment(horizontal="center", vertical="center")
    ws2.row_dimensions[2].height = 22

    for c_idx, col_name in enumerate(h2, 1):
        c = ws2.cell(3, c_idx, col_name)
        c.font = Font(name="PingFang SC", size=10, bold=True, color="005447")
        c.fill = head_fill
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = THIN_BORDER
    ws2.row_dimensions[3].height = 24

    for r_idx, row in enumerate(SEED_TASK_ROWS, 4):
        for c_idx, val in enumerate(row, 1):
            c = ws2.cell(r_idx, c_idx, val)
            c.font = Font(name="PingFang SC", size=9.5, bold=(c_idx in (1, 5)))
            c.alignment = Alignment(vertical="center", wrap_text=True)
            c.border = THIN_BORDER
            if r_idx % 2 == 1:
                c.fill = PatternFill("solid", fgColor="F9FBFA")
        ws2.row_dimensions[r_idx].height = 36

    w2 = [22, 22, 28, 24, 38, 54]
    for i, w in enumerate(w2, 1):
        ws2.column_dimensions[get_column_letter(i)].width = w
    ws2.freeze_panes = "A4"

    wb.save(out_path)
    return out_path


FEEDBACK_ITEMS = [
    # ==================== 第 1 站：yikedeng（8 项） ====================
    (
        "第 1 站\nyikedeng（督办专责）",
        "1. 配置中心：类别开关、扩展字段、折叠策略、词库与月报模板",
        "登录 yikedeng 点顶栏「配置」：①「任务类别」核验 5 类标准与迎峰度冬自定义类别（标准/进度开关、长周期驾驶舱折叠策略、计入驾驶舱开关、扩展字段「保供风险等级」，可点 +新建任务类别）；②「分类词库」增删改并上传《09_分类词库导入样件...xlsx》；③「月报模板」点新建/编辑自定义章节与附表列头。",
        "10 项字段显隐开关与自定义字段配置即时生效；词库 Excel 批量幂等导入正常；月报模板支持自定义正文章节与主配双附表结构（超 6 列自动拦截提醒）。",
    ),
    (
        "第 1 站\nyikedeng（督办专责）",
        "2. 台账多维检索、快捷筛选、诊断抽屉与卡点责任栏",
        "切回「台账」：切换类别标签、输入编号/关键词搜索、选承办部门与流转阶段、点右侧「在办/主办超期/配合滞后/临期/待我处理」计数筛选；点黄色提醒条「填报需关注」拉开诊断面板；点开《完成应急通信保障车设备检修与现场联调测试》查看标题下方卡点状态栏。",
        "各维筛选组合准确；诊断抽屉列出敷衍填报预警；详情顶部卡点状态栏清晰显示主状态圆点、「当前责任：姓名（角色）· 待办动作」及琥珀色「配合滞后」黄标。",
    ),
    (
        "第 1 站\nyikedeng（督办专责）",
        "3. 手动新建督办单与「编号末 4 位」二次确认删除",
        "点右上角「+ 新建任务」：选迎峰度冬专项类别（联动出现「保供风险等级」下拉框），填分类与《08_复制粘贴素材...txt》测试标题，多选主配部门、配置支线牵头领导串行与纳入驾驶舱开关后点「立项发布」；随后打开该测试单点右上角「⋯ → 删除任务」。",
        "手动建单自动分配唯一 G 开头 12 位编号并按支线生成同构流转；删除弹窗强制要求输入任务编号末 4 位方可解锁「确认永久删除」，防误删正式单据。",
    ),
    (
        "第 1 站\nyikedeng（督办专责）",
        "4. 上传会议纪要与领导批示 Word AI 自动拆单",
        "点击黄色提醒条「1 批纪要待核对」，或点「导入与导出 → 导入文档或表格」上传《03_会议纪要导入样件_迎峰度冬安全生产专题会议纪要.docx》与《04_领导批示导入样件_公司领导专项工作批示单.docx》并执行智能提取。",
        "过滤抬头参会名单拆分为原子事项；“技发部/通信中心”简称转标准全称；“12月下旬”模糊日期保持留空待补齐；日常食堂巡查可取消勾选「纳入督办」后批量发布。",
    ),
    (
        "第 1 站\nyikedeng（督办专责）",
        "5. 标准 Excel 导入与合并大标题/未知单位异常表容错",
        "在「导入文档或表格」先后上传《05_标准台账导入样件_四季度重点督办工作台账.xlsx》与《06_异常容错导入样件_带合并大标题空行与外部单位汇总表.xlsx》。",
        "05 号多主配任务准确解析；06 号自动越过顶部合并大标题与空行定位表头、消除主配同部门冲突，并将未知外部单位「市建筑设计研究院」标红拦截提示行内修正。",
    ),
    (
        "第 1 站\nyikedeng（督办专责）",
        "6. 台账一键导出 Excel 与按编号原地回导更新",
        "点击「导入与导出 → 导出当前台账」下载 Excel，保持首列「任务编号」不变，修改某条备注或完成时限后重新导入确认。",
        "导出表完整包含主配进展与扩展字段；重导时按唯一任务编号原地幂等更新原单，不重复产生新单。",
    ),
    (
        "第 1 站\nyikedeng（督办专责）",
        "7. 专责「维护任务」中途增删部门、换人与对齐时限",
        "在台账打开《开展年末固定资产与机房设备台账联合盘点核查》（2 主办 + 2 配合），点右上角「维护任务」：增勾一个配合部门、更换某支线执行人、点完成时限旁「取主办最晚时限」并保存。",
        "无需回退重走立项，修改即时生效并同步刷新当前责任人；原有技发部 65% 进展与安全监察部已结项状态完好保留。",
    ),
    (
        "第 1 站\nyikedeng（督办专责）",
        "8. 发起正/负向任务考核与专责一键批量催办周月报",
        "打开任意任务点右上角「⋯ → 发起任务考核」，选正向激励或负向问责并上传《07_延期与考核佐证样件...docx》（归档考核见《完成分公司统一账号单点登录改造与上线验收》）；切顶栏「周月报」点「催办未交部门」。",
        "考核未传佐证时拦截提示必传，提交后生成领导审批链；周月报支持切换月份、发起期次、一键批量催办全部未提交部门及退回重编。",
    ),
    # ==================== 第 2 站：liyou -> shenzhenghua（3 项） ====================
    (
        "第 2 站\nliyou（通信中心主任）",
        "9. 新下发任务接单分派经办人与可选监管主任",
        "换登 liyou，在「我的待办」打开《开展冬季寒潮通信线路防冻巡检与隐患排查》，在首屏「轮到你」主卡选择执行人周航（可选指派任务监管主任）并提交。",
        "部门主任仅操作本部门支线，指派后立即流转至经办人拟定承接方案，各主配部门独立并行互不阻塞。",
    ),
    (
        "第 2 站\nliyou（通信中心主任）",
        "10. AI 空话套话黄牌质量诊断识别与退回重填",
        "在 liyou「我的待办」打开《完成老旧办公楼与机房消防设施隐患排查整改》，查看针对「正在推进中，一切正常」的黄色「质量诊断 · 空话套话」框；粘贴《08_复制粘贴素材...txt》退回意见点击「退回修改」。",
        "支线卡醒目展示黄色质量诊断意见；不填退回意见点退回被拦截提示必填；退回后单据准确回到经办人周航待办。",
    ),
    (
        "第 2 站\nliyou → shenzhenghua",
        "11. 已提交月报防篡改保护与「页内免下载预览弹窗」签批",
        "在 liyou「周月报」打开通信中心已提交月报核验锁定态；换登 shenzhenghua 在「我的待办」打开《升级办公内网安全监测告警系统并完善值班响应流程》，点击附件《周末停机升级窗口通知单.txt》弹窗阅读并点「签批通过」。",
        "已提交月报禁止直接改字；点击附件弹出页内免下载预览弹窗直接阅读正文（兼备下载原件按钮），审批顺畅。",
    ),
    # ==================== 第 3 站：zhouhang -> liwenxin（4 项） ====================
    (
        "第 3 站\nzhouhang（一线经办人）",
        "12. 纯一线极简待办单视图与退回置顶、原文字保留",
        "换登 zhouhang 核验顶栏与待办分组；点开《开展全公司办公电脑弱口令整改与网络安全抽查》（及刚退回的消防整改单）查看顶部退回意见框与输入框预填文字。",
        "纯经办人无多余管理页签，多期逾期自动合并；退回修改意见置顶高亮、安全监察部优秀锁分，且上次填写的进度数字与文字完整保留免重敲。",
    ),
    (
        "第 3 站\nliwenxin（一线经办人）",
        "13. 拟定承接方案与「检索并关联同源督办事项」弹窗",
        "换登 liwenxin 打开《组织核心机房备用通信链路切换演练与预案修订》，填入 08 号完成标准、时限与按周频率，点击「关联相似任务」打开弹窗：测关键词搜索、点击「智能初选推荐」、选择关联历史单号后点「提交承接方案」。",
        "相似关联弹窗仅检索本部门可见范围任务（零越权），AI 智能初选推荐准确，支持双向绑定/解绑单号并顺延提交监管主任与部门主任审批。",
    ),
    (
        "第 3 站\nliwenxin（一线经办人）",
        "14. 周期填报、带入进展、大白话智能润色、同步关联与先完免催",
        "打开《开展各部门智能办公助手实操培训与使用情况摸底》，测「带入上期填报/带入关联任务进展」，粘贴 08 号口语草稿点「智能润色」对比采纳，传附件并开启「同步更新已关联任务」提交；查看《做好迎峰度冬重点机房值班巡检与应急物资储备》。",
        "智能润色左右对比完整保留真实数字；选「延期」强制要求填说明；开启同步后关联单同步刷新；先完工审结的配合部门标「本部门已结项」后续免催报。",
    ),
    (
        "第 3 站\nliwenxin（一线经办人）",
        "15. 签收领导最新要求与上传函件发起任务变更",
        "打开《升级办公内网安全监测告警系统并完善值班响应流程》点「确认知晓」签收何迎春最新要求；打开任一在办任务点右上角「⋯ → 申请任务变更」，修改时限/频率并上传《07_延期与考核佐证样件...docx》提交。",
        "点知晓后本人待办提醒消除且历史要求留存在「领导要求」区；变更申请成功挂载附件（文件名自动安全清洗防路径穿越）并进入逐级审批。",
    ),
    # ==================== 第 4 站：lidehui（2 项） ====================
    (
        "第 4 站\nlidehui（技发部主任）",
        "16. 部门月报主配双附表自动带出（含日常任务）与乐观锁保存",
        "换登 lidehui 点顶栏「周月报」打开技术发展部当月汇报：核对首段主配分账统计句与下方「主办重点工作表 + 配合协同工作表」，手工微调某行进展点「保存草稿」后关闭重开。",
        "未纳入公司驾驶舱的日常任务《整理归档年度科技项目纸质与电子档案》自动收进主办附表防漏报；重开后手工修改内容完整保留且带版本号并发保护。",
    ),
    (
        "第 4 站\nlidehui（技发部主任）",
        "17. 月报一键「智能分类汇编」预览采纳、提交与导出 Word",
        "在技术发展部月报右上角点「智能分类汇编」查看对比预览并采纳，点击「导出 Word」打开下载的 .docx 文件检查排版，并可测试「确认提交」。",
        "AI 按一二级分类提炼主办成效并单独总结配合任务（预览不静默覆盖原稿）；导出的公文 Word 含四章正文与横向双附表同分类自动合并单元格。",
    ),
    # ==================== 第 5 站：heyingchun / hechuang（4 项） ====================
    (
        "第 5 站\nheyingchun（可选 hechuang）",
        "18. 两级驾驶舱切换、统计类别过滤与「本周应办」折叠批量签批",
        "换登 heyingchun 看全公司「驾驶舱」（可选登 hechuang 测左上「我分管/牵头 | 全公司总览」切换），点右上「统计类别（5）」过滤；对比红字「主办超期」与琥珀字「配合滞后」；点击「本周应办反馈」滑出抽屉。",
        "事项总数按单号去重且恒等于环图之和；本周应办抽屉对周部署平铺展示、对长周期类别折叠聚合，支持「本类批量签批」与底部「批量签批待我审」。",
    ),
    (
        "第 5 站\nheyingchun（公司主要领导）",
        "19. 驾驶舱 2×2 四大图表全联动（主配排行、环图、到期日历、下达要求）",
        "在驾驶舱依次测试：① 左上排行切换「主办履约 | 配合协同」，单击部门柱条与下钻个人排行；② 右上点击类别环图扇区；③ 左下切换「办结趋势 | 到期日历」并点击带事项圆点的日期；④ 右下重点事项点「下达要求」与「查看全部」。",
        "点击部门柱条高亮筛选时其余对比柱条保持可见不坍缩；到期日历按日期精准联动；点「下达要求」双推至督办专责与各支线经办人待办。",
    ),
    (
        "第 5 站\nheyingchun（公司主要领导）",
        "20. 右下角悬浮「督办问答」多轮追问、富文本渲染与单号穿透",
        "点击页面右下角绿色「督办问答」悬浮按钮弹出小窗，输入《08_复制粘贴素材...txt》中的问题连续追问两轮，并点击回答下方的关联任务编号卡片。",
        "回复采用清晰分点与加粗富文本排版（无裸露 ** 星号），结合当前驾驶舱筛选上下文准确作答，点击单号卡片直接拉开任务详情抽屉。",
    ),
    (
        "第 5 站\nheyingchun（公司主要领导）",
        "21. 同人免重复终审、主配分栏四档打分与「优秀锁分不连坐」",
        "切到「我的待办」：① 打开《梳理汇总全公司规章制度并建立共享知识库目录》点签批；② 打开《上线基层班组常用公文模板与报表自动汇总工具》按上主办/下配合分栏评四档等次；③ 打开《开展全公司办公电脑弱口令整改与网络安全抽查》。",
        "同一领导跨级重复自动合并只签最后一次；四档打分漏选拦截且带汇总确认框；已评「优秀」的安全监察部严格锁分，仅「未完成」支线单独退回重改。",
    ),
    # ==================== 第 6 站：dengjunlin -> waibuce（1 项） ====================
    (
        "第 6 站\ndengjunlin → waibuce",
        "22. 组织与权限岗位配置、五类角色视图核对与外单位 403 硬隔离",
        "先登管理员 dengjunlin 查看「组织与权限」（接入组织锚点、立即同步组织与人员、主要领导/督办专责/各部门三角色配置）；再退出换登专用外单位对照小号 waibuce / Cqep.1234（张外 · 星河供电公司）检查左侧栏并直连 /services/supervision/ 及 /api/supervision/tasks。",
        "组织锚点与岗位授权清晰可控；外单位对照小号 waibuce（张外 · 星河供电公司）左侧栏无督办入口，直连页面返回 403 中文受限卡、直连 API 返回 HTTP 403，严防跨组织越权访问。",
    ),
]


def build_feedback_xlsx() -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "单人6站全流程测试与反馈表"

    brand_fill = PatternFill("solid", fgColor="006B5B")
    meta_fill = PatternFill("solid", fgColor="EDF6F4")
    kpi_lbl_fill = PatternFill("solid", fgColor="F3F8F7")
    kpi_val_fill = PatternFill("solid", fgColor="FFFFFF")
    head_fill = PatternFill("solid", fgColor="005447")
    input_fill = PatternFill("solid", fgColor="FFFDF7")

    ws.merge_cells("A1:H1")
    ws["A1"] = "智能督办全功能与边界测试走查及优化反馈表（单人 6 站 22 项全覆盖预填版）"
    ws["A1"].font = Font(name="PingFang SC", size=15, bold=True, color="FFFFFF")
    ws["A1"].fill = brand_fill
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 32

    ws.merge_cells("A2:H2")
    ws["A2"] = "测试人姓名：____________    所属部门：__________________    测试日期：2026-11-____    测试环境：https://dsh.500234.cn（统一密码 Cqep.1234）"
    ws["A2"].font = Font(name="PingFang SC", size=10.5, bold=True, color="005447")
    ws["A2"].fill = meta_fill
    ws["A2"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[2].height = 24

    start_r = 7
    end_r = start_r + len(FEEDBACK_ITEMS) - 1
    cards = [
        ("A3:A4", None, "预填测试总项数", f"=COUNTA(B{start_r}:B{end_r})", "141A19"),
        ("B3:B4", None, "已完成测试项数", f'=COUNTIF(E{start_r}:E{end_r},"<>未测")', "006B5B"),
        ("C3:C4", None, "顺畅通过项数", f'=COUNTIF(E{start_r}:E{end_r},"顺畅通过")', "006B5B"),
        ("D3:D4", None, "体验一般 / 存在问题数", f'=COUNTIF(E{start_r}:E{end_r},"体验一般")+COUNTIF(E{start_r}:E{end_r},"存在问题")', "C97A10"),
        ("E3:F4", ("E3:F3", "E4:F4"), "平均顺滑度评分（满分5分）", f'=IFERROR(ROUND(AVERAGE(F{start_r}:F{end_r}),2),"待打分")', "005447"),
    ]
    ws.row_dimensions[3].height = 19
    ws.row_dimensions[4].height = 25

    for col_idx, (_, spans, lbl, formula, val_color) in enumerate(cards, 1):
        if spans:
            ws.merge_cells(spans[0])
            ws.merge_cells(spans[1])
            c_lbl = ws[spans[0].split(":")[0]]
            c_val = ws[spans[1].split(":")[0]]
        else:
            c_lbl = ws.cell(3, col_idx)
            c_val = ws.cell(4, col_idx)
        c_lbl.value = lbl
        c_lbl.font = Font(name="PingFang SC", size=9.5, bold=True, color="4B5856")
        c_lbl.fill = kpi_lbl_fill
        c_lbl.alignment = Alignment(horizontal="center", vertical="center")
        c_val.value = formula
        c_val.font = Font(name="PingFang SC", size=13, bold=True, color=val_color)
        c_val.fill = kpi_val_fill
        c_val.alignment = Alignment(horizontal="center", vertical="center")

    ws.merge_cells("G3:H4")
    ws["G3"] = (
        "【填表说明】已按《00_先看我_智能督办单人全流程试用手册.docx》6 站顺序完整预填 22 个测试点：\n"
        "只需在 E 列下拉选结果、F 列下拉打分（1-5分），并在 G、H 浅黄格直接记录卡顿/表意不清处与具体优化建议。"
    )
    ws["G3"].font = Font(name="PingFang SC", size=9.5, color="2B3836")
    ws["G3"].fill = kpi_lbl_fill
    ws["G3"].alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

    for r_i in (3, 4):
        for c_i in range(1, 9):
            ws.cell(r_i, c_i).border = THIN_BORDER

    ws.row_dimensions[5].height = 8

    headers = [
        "通关站次与登录账号",
        "测试环节与边界场景",
        "具体操作步骤与配套样件（精确到任务名与文件名）",
        "预期效果与合规校验点",
        "试用结果（下拉：顺畅通过 / 体验一般 / 存在问题 / 未测）",
        "顺滑度评分（1-5分下拉）",
        "不好用/卡顿/表意不清的地方",
        "您的具体优化建议",
    ]
    ws.row_dimensions[6].height = 32
    for c_idx, h in enumerate(headers, 1):
        c = ws.cell(6, c_idx, h)
        c.font = Font(name="PingFang SC", size=10, bold=True, color="FFFFFF")
        c.fill = head_fill
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = THIN_BORDER

    station_fills = {
        "第 1 站": "F4FAF8",
        "第 2 站": "FFFFFF",
        "第 3 站": "F4FAF8",
        "第 4 站": "FFFFFF",
        "第 5 站": "F4FAF8",
        "第 6 站": "FFFFFF",
    }

    for idx, (station, scene, steps_txt, expected_txt) in enumerate(FEEDBACK_ITEMS, start=start_r):
        st_key = station[:5]
        row_bg = PatternFill("solid", fgColor=station_fills.get(st_key, "FFFFFF"))
        row_vals = [station, scene, steps_txt, expected_txt, "未测", None, "", ""]
        for c_idx, val in enumerate(row_vals, 1):
            c = ws.cell(idx, c_idx, val)
            if c_idx <= 4:
                c.font = Font(name="PingFang SC", size=9.6, bold=(c_idx in (1, 2)), color="141A19")
                c.fill = row_bg
                c.border = THIN_BORDER
                c.alignment = Alignment(
                    horizontal="center" if c_idx == 1 else "left",
                    vertical="center",
                    wrap_text=True,
                )
            elif c_idx in (5, 6):
                c.font = Font(name="PingFang SC", size=10, bold=True, color="005447")
                c.fill = input_fill
                c.border = INPUT_BORDER
                c.alignment = Alignment(horizontal="center", vertical="center")
            else:
                c.font = Font(name="PingFang SC", size=9.6, color="141A19")
                c.fill = input_fill
                c.border = INPUT_BORDER
                c.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)

        max_lines = max(
            len(steps_txt) // 24 + 1,
            len(expected_txt) // 21 + 1,
            3,
        )
        ws.row_dimensions[idx].height = max(46, min(84, max_lines * 14 + 8))

    dv_result = DataValidation(
        type="list",
        formula1='"顺畅通过,体验一般,存在问题,未测"',
        allow_blank=False,
        showDropDown=False,
    )
    dv_result.promptTitle = "选择试用结果"
    dv_result.prompt = "请下拉选择：顺畅通过 / 体验一般 / 存在问题 / 未测"
    ws.add_data_validation(dv_result)
    dv_result.add(f"E{start_r}:E{end_r}")

    dv_score = DataValidation(
        type="list",
        formula1='"5,4,3,2,1"',
        allow_blank=True,
        showDropDown=False,
    )
    dv_score.promptTitle = "顺滑度评分（1-5分）"
    dv_score.prompt = "5=非常顺畅，4=较好，3=一般，2=较差，1=阻塞不可用"
    ws.add_data_validation(dv_score)
    dv_score.add(f"F{start_r}:F{end_r}")

    col_widths = [21, 28, 50, 44, 20, 17, 34, 36]
    for i, w in enumerate(col_widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = f"A{start_r}"

    ws2 = wb.create_sheet("整体评价与优先改进建议")
    ws2.merge_cells("A1:C1")
    ws2["A1"] = "智能督办整体试用综合评价与优先优化建议汇总"
    ws2["A1"].font = Font(name="PingFang SC", size=14, bold=True, color="FFFFFF")
    ws2["A1"].fill = brand_fill
    ws2["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws2.row_dimensions[1].height = 30

    h_s2 = ["反馈维度", "参考关注问题", "您的综合反馈与具体修改建议（请直接填写）"]
    ws2.row_dimensions[2].height = 26
    for i, h in enumerate(h_s2, 1):
        c = ws2.cell(2, i, h)
        c.font = Font(name="PingFang SC", size=10, bold=True, color="FFFFFF")
        c.fill = head_fill
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = THIN_BORDER

    overall_questions = [
        ("1. 业务流转贴合度", "「配置词库 → 立项导入 → 部门接单定计划绑相似任务 → 定期填报 → 四档打分锁分 → 部门月报汇总」是否符合日常督办实际？", ""),
        ("2. AI 功能实用性", "纪要识别拆单、相似任务智能推荐、口语填报「智能润色」、空话质量诊断、悬浮「督办问答」、月报「智能分类汇编」准确度与速度如何？", ""),
        ("3. 界面与文案易懂度", "各角色页面布局、驾驶舱 2×2 图表联动、按钮命名与提示文字是否有费解、容易误点或层级过深的地方？", ""),
        ("4. 缺陷与安全合规核查", "测试过程中是否遇到报错弹窗、统计数字对不上、附件预览异常或权限隔离漏洞？", ""),
        ("5. 最迫切的前 3 项改进", "如果上线前优先改 3 个地方让您和各部门同事用起来更顺手，您最希望改哪 3 点？", ""),
    ]
    for r_i, (dim, guide, ans) in enumerate(overall_questions, 3):
        c1 = ws2.cell(r_i, 1, dim)
        c2 = ws2.cell(r_i, 2, guide)
        c3 = ws2.cell(r_i, 3, ans)
        c1.font = Font(name="PingFang SC", size=10, bold=True, color="005447")
        c2.font = Font(name="PingFang SC", size=9.8, color="2B3836")
        c3.font = Font(name="PingFang SC", size=10, color="141A19")
        c1.fill = meta_fill
        c2.fill = PatternFill("solid", fgColor="F9FBFA")
        c3.fill = input_fill
        c1.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c2.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        c3.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
        c1.border = THIN_BORDER
        c2.border = THIN_BORDER
        c3.border = INPUT_BORDER
        ws2.row_dimensions[r_i].height = 60

    ws2.column_dimensions["A"].width = 22
    ws2.column_dimensions["B"].width = 48
    ws2.column_dimensions["C"].width = 62
    ws2.freeze_panes = "A3"

    out = KIT_DIR / "01_智能督办全流程试用走查与优化反馈表.xlsx"
    wb.save(out)
    return out


def pack_trial_zip(
    feedback_xlsx: Path,
    quick_ref_xlsx: Path,
    minutes_docx: Path,
    directive_docx: Path,
    std_xlsx: Path,
    dirty_xlsx: Path,
    evidence_docx: Path,
    copy_txt: Path,
    dict_xlsx: Path,
) -> Path | None:
    if not MANUAL_DOCX.exists():
        print("Skip zip packing (manual docx not built yet):", MANUAL_DOCX)
        return None

    entries = [
        (MANUAL_DOCX, "智能督办试用资料包/00_先看我_智能督办单人全流程试用手册.docx"),
        (feedback_xlsx, "智能督办试用资料包/01_智能督办全流程试用走查与优化反馈表.xlsx"),
        (quick_ref_xlsx, "智能督办试用资料包/02_系统预置13条督办任务速查表.xlsx"),
        (minutes_docx, "智能督办试用资料包/03_会议纪要导入样件_迎峰度冬安全生产专题会议纪要.docx"),
        (directive_docx, "智能督办试用资料包/04_领导批示导入样件_公司领导专项工作批示单.docx"),
        (std_xlsx, "智能督办试用资料包/05_标准台账导入样件_四季度重点督办工作台账.xlsx"),
        (dirty_xlsx, "智能督办试用资料包/06_异常容错导入样件_带合并大标题空行与外部单位汇总表.xlsx"),
        (evidence_docx, "智能督办试用资料包/07_延期与考核佐证样件_任务延期申请函与考核通报依据.docx"),
        (copy_txt, "智能督办试用资料包/08_复制粘贴素材_填报润色草稿与退回意见及督办问答参考词.txt"),
        (dict_xlsx, "智能督办试用资料包/09_分类词库导入样件_一二级标准分类词库扩展表.xlsx"),
    ]
    tmp_zip = ZIP_PATH.with_suffix(".tmp.zip")
    with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for src, arcname in entries:
            zf.write(src, arcname=arcname)
    shutil.move(str(tmp_zip), str(ZIP_PATH))
    print("Packed trial zip:", ZIP_PATH, f"({ZIP_PATH.stat().st_size} bytes)")
    return ZIP_PATH


def main():
    KIT_DIR.mkdir(parents=True, exist_ok=True)
    f_minutes = build_01_minutes_docx()
    f_std = build_02_standard_ledger_xlsx()
    f_directive = build_03_directive_docx()
    f_dirty = build_07_dirty_edge_xlsx()
    f_evidence = build_08_midstream_change_and_assess_docx()
    f_dict = build_09_dict_import_xlsx()
    f_txt = build_copy_paste_txt_and_mds()

    _write_quick_ref_workbook(
        KIT_DIR / "00_全角色账号密码与测试路径速查表.xlsx",
        sheet1_name="全量账号与角色权限对照表",
        sheet2_name="12条全边界预置任务与月报核验表",
    )
    f_quick_clean = _write_quick_ref_workbook(
        KIT_DIR / "02_系统预置13条督办任务速查表.xlsx",
        sheet1_name="角色测试账号速查表",
        sheet2_name="系统预置13条督办任务与月报速查",
    )
    f_feedback = build_feedback_xlsx()
    pack_trial_zip(
        feedback_xlsx=f_feedback,
        quick_ref_xlsx=f_quick_clean,
        minutes_docx=f_minutes,
        directive_docx=f_directive,
        std_xlsx=f_std,
        dirty_xlsx=f_dirty,
        evidence_docx=f_evidence,
        copy_txt=f_txt,
        dict_xlsx=f_dict,
    )
    print("Built plain-Chinese Supervision single-tester trial kit in:", KIT_DIR)


if __name__ == "__main__":
    main()
