"""生成智慧督办 2.0 全流程闭环与复杂业务边界实操测试资料包（docs/trial-kit/）。"""

from __future__ import annotations

from pathlib import Path
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

KIT_DIR = Path(__file__).resolve().parents[1] / "docs" / "trial-kit"


def _zh(run, font_name="仿宋_GB2312", size=14, bold=False, color=None):
    run.font.name = font_name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), font_name)
    run.font.size = Pt(size)
    run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color


def build_01_minutes_docx():
    """01：包含双主办+多配合、部门简称自动归一、模糊日期待补齐、非督办常规事项混合的真实纪要。"""
    doc = Document()
    p_h = doc.add_paragraph()
    p_h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _zh(p_h.add_run("国网重庆信通公司迎峰度冬保供暨数智化攻坚专题会议纪要"), "方正小标宋简体", 20, bold=True, color=RGBColor(0xC4, 0x1E, 0x1E))

    p_sub = doc.add_paragraph()
    p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _zh(p_sub.add_run("渝电信通纪〔2026〕24号"), "仿宋_GB2312", 13)

    p_meta = doc.add_paragraph()
    _zh(
        p_meta.add_run(
            "会议时间：2026年11月27日    主持：何迎春\n"
            "参会人员：何闯、黄正杰，综合部、技发部、安监部、信通平台中心、通信中心、调控中心、数资中心主要负责人。"
        ),
        size=13,
    )

    items = [
        (
            "一、【双主办+多配合协同边界】",
            "由技发部、数字平台架构中心共同牵头主办，通信建设运维中心、调控中心、安监部配合，于2026年12月25日前完成迎峰度冬主网光传输双平面与云平台跨机房自动切负荷联合演练，实现核心业务切换零中断。",
        ),
        (
            "二、【单主办+多配合与简称映射】",
            "由安全监察部主办，综合部、数资中心配合，于2026年12月18日前完成全量研发测试环境高危端口收敛与供应链组件漏洞清零。",
        ),
        (
            "三、【模糊时限待专责人工核定边界】",
            "由数字业务服务中心主办，财务资产部配合，于12月下旬前梳理完成年度信息化运维服务SLA履约评价初稿（原纪要未写具体日，供测试导入核对时人工补齐精确日期）。",
        ),
        (
            "四、【常规行政事务建议不纳入督办统计边界】",
            "由综合管理部按月例行做好园区冬季绿植防寒养护与食堂后厨卫生抽检（日常例行事务，建议取消勾选“纳入督办”，仅入部门月报而不计入公司驾驶舱督办总数）。",
        ),
    ]
    for title, body in items:
        p = doc.add_paragraph()
        p.paragraph_format.first_line_indent = Pt(28)
        p.paragraph_format.line_spacing = Pt(26)
        _zh(p.add_run(title), "黑体", 14, bold=True)
        _zh(p.add_run(body), "仿宋_GB2312", 14)

    doc.save(KIT_DIR / "01_督办专责_AI导入测试_迎峰度冬保电专题会议纪要.docx")


def build_02_standard_ledger_xlsx():
    """02：包含多部门新建 + 既有编号中途更新混合的标准督办台账。"""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "四季度重点督办台账"
    headers = [
        "任务编号",
        "任务类别",
        "一级分类",
        "二级分类",
        "三级分类",
        "重点工作事项",
        "主办部门",
        "配合部门",
        "交办日期",
        "完成时限",
        "反馈频率",
        "是否纳入督办",
        "备注",
    ]
    ws.append(headers)
    fill = PatternFill("solid", fgColor="EDF6F4")
    for idx in range(1, len(headers) + 1):
        c = ws.cell(1, idx)
        c.font = Font(bold=True)
        c.fill = fill

    rows = [
        [
            "",
            "周月会部署任务",
            "安全生产",
            "应急管理",
            "极端天气保供",
            "开展高山微波站与偏远变电站应急卫星便携站盲点测试",
            "通信建设运维中心、调控中心",
            "安全监察部、综合管理部",
            "2026-11-27",
            "2026-12-22",
            "按周",
            "是",
            "新建双主办+双配合事项（无编号自动生成新编号）",
        ],
        [
            "",
            "年度目标任务",
            "数智赋能",
            "数据治理",
            "指标同源",
            "打通经营管理月报关键核心指标自动取数校验链路",
            "数据资产运营中心",
            "财务资产部、数字平台架构中心",
            "2026-11-27",
            "2026-12-28",
            "按月",
            "是",
            "新建按月反馈跨部门协同事项",
        ],
        [
            "",
            "周月会部署任务",
            "企业治理",
            "综合行政",
            "档案整理",
            "完成四季度部门技术图书资料归档编目",
            "综合管理部",
            "",
            "2026-11-27",
            "2026-12-30",
            "按月",
            "否",
            "未纳入督办内部事项样例（仅入部门月报）",
        ],
    ]
    for r in rows:
        ws.append(r)
    ws.freeze_panes = "A2"
    wb.save(KIT_DIR / "02_督办专责_AI导入测试_四季度数字化重点工作督办台账.xlsx")


def build_03_directive_docx():
    """03：领导专项批示件导入样例（验证领导指示批示类精简字段流转）。"""
    doc = Document()
    p_h = doc.add_paragraph()
    p_h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _zh(p_h.add_run("主要领导专项工作批示单"), "方正小标宋简体", 20, bold=True, color=RGBColor(0xC4, 0x1E, 0x1E))

    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = Pt(26)
    _zh(
        p.add_run(
            "批示日期：2026年11月27日    批示领导：何迎春\n\n"
            "【批示原文】\n"
            "近期低温雨雪冰冻天气频发，请通信建设运维中心牵头，技术发展部、调控中心全力配合，"
            "于12月10日前完成跨江关键光缆接头盒防冻巡检与备芯衰耗实测，重要异常情况第一时间直报；"
            "请安全监察部同步抓好现场作业防滑防高坠安全督查。"
        ),
        size=14,
    )
    doc.save(KIT_DIR / "03_督办专责_领导专项批示件导入样例.docx")


def build_07_dirty_edge_xlsx():
    """07：异常边界容错 Excel（含大标题空首行、部门简称、系统外未知处室名）。"""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "外部汇总报送表（含脏数据边界）"
    ws.append(["2026年四季度专项督查工作原始报送汇总表（测试表头偏移与未知部门拦截）", "", "", "", "", "", ""])
    ws.merge_cells("A1:G1")
    ws["A1"].font = Font(size=14, bold=True)
    ws["A1"].alignment = Alignment(horizontal="center")
    ws.append([])  # 空行
    ws.append(["工作事项名称", "主办单位", "协办单位", "一级分类", "二级分类", "要求时限", "备注说明"])
    for idx in range(1, 8):
        ws.cell(3, idx).font = Font(bold=True)
    ws.append([
        "完成核心数据网双平面BGP路由收敛策略核查",
        "通信中心",
        "技发部、平台中心",
        "安全生产",
        "运行管理",
        "2026-12-19",
        "简称自动识别归一为标准部门名",
    ])
    ws.append([
        "协同外部设计院完成新园区机房动力照明图纸会审",
        "技术发展部",
        "外部建筑设计研究院",
        "电力保供",
        "基建配套",
        "2026-12-26",
        "含系统外未知协办单位名称，测试导入候选列表红字提醒人工修正而不静默丢弃",
    ])
    wb.save(KIT_DIR / "07_专责异常容错测试_带空行大标题与外部未知处室台账.xlsx")


def build_08_midstream_change_and_assess_docx():
    """08：供 2.2 中途变更申请与 2.3 专项督办考核上传及在线预览测试的公文佐证包。"""
    doc = Document()
    p_h = doc.add_paragraph()
    p_h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _zh(p_h.add_run("督办事项过程中途变更申请与专项考核佐证材料"), "方正小标宋简体", 18, bold=True)

    p1 = doc.add_paragraph()
    _zh(p1.add_run("附件一：关于申请顺延《电力监控系统网络安全态势感知探针联调》完成时限的说明"), "黑体", 14, bold=True)
    p1b = doc.add_paragraph()
    _zh(
        p1b.add_run(
            "因上游省公司统一安排于12月5日窗口期进行态势感知主站协议升级，本部门探针联调需配合主站新协议窗口同步顺延7个自然日，"
            "特申请将支线完成时限由2026-12-08调整至2026-12-15，其余量化验收标准保持不变。"
        ),
        size=13,
    )

    p2 = doc.add_paragraph()
    _zh(p2.add_run("附件二：督办专项考核通报依据（正向激励 / 负向问责通用测试件）"), "黑体", 14, bold=True)
    p2b = doc.add_paragraph()
    _zh(
        p2b.add_run(
            "依据《重点工作督查督办管理办法》第十六条：对按期高质量完成跨部门攻坚且评定为“优秀”的承办团队予以专项正向激励加分；"
            "对无正当理由连续超期或敷衍塞责填报被退回两次及以上的支线予以督办通报提醒。"
        ),
        size=13,
    )
    doc.save(KIT_DIR / "08_过程中途调整与专项考核佐证包_延期申请函与考核通报依据.docx")


def build_09_master_walkthrough_md():
    md = """# 智慧督办 2.0 单人全流程闭环与十二大业务边界通关剧本

> **适用对象**：独立负责完整测试「智慧督办」场景的试用同事（统一登录入口 `https://dsh.500234.cn`，全员统一口令 `Cqep.1234`）。
> **使用提示**：系统已预置覆盖全阶段与极端边界的 **13 条真实督办任务（T1～T13）** 与 **1 份待核对纪要批次**；本文件夹同时提供可直接上传的 `.docx` / `.xlsx` 真实测试文件，助您零准备模拟真实办公中的各类突发与复杂协同场景。

---

## 十二大真实业务边界核验速览

1. **边界 1 · 多主办 + 多配合跨分管领导协同（对应预置 T13 & 样表 `01` / `02`）**
   - 登录 `yikedeng` 在「台账」点开 `建设全域信通设备数字孪生台账与跨专业告警闭环机制`：可见 **2 个主办部门（技发部 + 平台中心）+ 2 个配合部门（通信中心 + 安监部）** 同单并行，且驾驶舱总数严格按唯一任务编号去重为 1 项，分部门排行独立记账。
2. **边界 2 · 过程中途调整：增删配合部门、改派经办人、直改总时限与取主办最晚时限（对应任意在办单）**
   - 登录督办专责 `yikedeng` 打开 T13 或 T10 → 点击抽屉右上角 **「维护任务」**：
     - 实测中途 **新增第 3 个配合部门**（如勾选「数据资产运营中心」），保存后新支线自动进入待指派而不破坏既有支线在途进度；
     - 实测中途 **更换某支线具体执行人** 或点击总时限旁 **「取主办最晚时限」** 一键对齐。
3. **边界 3 · 经办中途受阻发起延期/标准变更申请与多级签批（对应预置 T11 & 附件 `08`）**
   - 登录经办 `liwenxin` 打开在办任务 → 右上角 `⋯` → **「申请任务变更」**，上传本目录 `08_过程中途调整与专项考核佐证包_延期申请函与考核通报依据.docx` 并提交；随后切 `shenzhenghua`（任务监管主任）→ `lidehui`（部门主任）逐级查看佐证附件在线预览并签批生效。
4. **边界 4 · AI 会议纪要抽取：简称归一、模糊日期补齐与非督办剔除（上传样件 `01`）**
   - 登录 `yikedeng` → 台账「导入与导出 → 导入文档或表格」→ 上传 `01_督办专责_AI导入测试_迎峰度冬保电专题会议纪要.docx`：验证“技发部/信通平台中心”自动映射为标准全称、第 3 条“12月下旬”支持人工补精确日期、第 4 条日常事务可取消勾选「纳入督办」。
5. **边界 5 · 脏表容错导入与导出回导幂等更新（上传样表 `07` & 导出回导）**
   - 上传 `07_专责异常容错测试_带空行大标题与外部未知处室台账.xlsx`：验证跳过顶部合并大标题与空行，并对“外部建筑设计研究院”给出清晰未匹配提示供人工修正；
   - 在台账筛选后点「导出当前台账」，修改 Excel 中某条既有任务时限后重新导入，系统按唯一任务编号原地更新、绝不重复建单。
6. **边界 6 · 同一领导跨级后置合并审批，绝不让同一位领导点两次（对应预置 T4）**
   - 登录主要负责人 `heyingchun` →「我的待办」打开 `构建全域数据资产目录与信通千问知识库高质量语料底座`：何迎春既在平台中心牵头领导链又任全单下达领导，支线层自动标「同人后置合并」跳过，仅在全单汇总终审拍板一次即激活生效。
7. **边界 7 · 先完免催：配合部门提前结项后不再每周被催报（对应预置 T6 & T13）**
   - 打开 T6 或 T13 可见已完成支线状态为 **「本部门已结项」**，后续每周一定时生单仅向仍在办支线推送，提前干完的部门免受打扰。
8. **边界 8 · 敷衍空话填报被 AI 质检拦截 + 主任退回重填自动保留原草稿（对应预置 T9）**
   - 登录部门主任 `liyou` 打开 `完成老旧配电通信接入网隐患台账治理与光缆纤芯普查`：支线卡直接显示针对 `正在推进中，一切正常` 的琥珀色 **「质量诊断」** 提示；点击「退回修改」后，切 `zhouhang` 打开待办，顶部红框展示退回原因且原草稿自动保留免重敲。
9. **边界 9 · 主办正常但仅配合滞后：独立琥珀预警不误伤整单红灯（对应预置 T10）**
   - 在台账与驾驶舱查看 `推进新一代应急通信指挥车卫星链路入网联调`：技发部主办推进正常（绿点），仅通信中心配合超期，整单不误判为主办超期，而是独立亮琥珀色「配合滞后」，驾驶舱切「配合协同」精准定位。
10. **边界 10 · 四档销项局部退回整改 + 首轮「优秀」支线锁分不连坐（对应预置 T7 & T8）**
    - 登录 `heyingchun` 打开 T7 对各部门独立评定 `优秀/良好/合格/未完成`（含二次汇总确认弹窗）；查看 T8 可见首轮已评「优秀」的安全监察部严格锁定，仅「未完成」的通信中心退回整改。
11. **边界 11 · 未纳入督办内部事项 & 自定义不入环图类别的统计严密闭合（对应预置 T1 & T6）**
    - 驾驶舱顶部「督办事项总数」恒等于五类统计环图扇区之和；T1（未纳入督办）虽不进公司驾驶舱，但在 `lidehui` 的「周月报」双附表中自动归集入表，部门工作一项不漏。
12. **边界 12 · 跨单位人员零信任隔离拦截（对应账号 `chengxiao`）**
    - 退出登录并换外单位账号 `chengxiao / Cqep.1234` 登录：左侧栏不挂载「督办」入口，强行访问 `/services/supervision/` 返回友好中文 `403` 组织范围拦截卡片。
"""
    (KIT_DIR / "09_单人通关剧本_督办全流程闭环与十二大业务边界演练清单.md").write_text(md, encoding="utf-8")


def update_00_quick_ref_xlsx():
    path = KIT_DIR / "00_全角色账号密码与测试路径速查表.xlsx"
    wb = openpyxl.load_workbook(path)
    if len(wb.worksheets) >= 2:
        ws2 = wb.worksheets[1]
        found_row = None
        for r in range(1, ws2.max_row + 1):
            v = str(ws2.cell(r, 1).value or "")
            if v.startswith("T13"):
                found_row = r
                break
        row_vals = [
            "T13 · GETRDWNSPVVA",
            "年度目标任务",
            "推进阶段 · 双主办+双配合跨分管领导 + 中途调整演练",
            "yikedeng / liwenxin / linjing / zhouhang / wangrui",
            "建设全域信通设备数字孪生台账与跨专业告警闭环机制",
            "双主办（技发部+平台中心）+ 双配合（通信中心+安监部先完免催）；供专责实测中途增删协办部门、更换执行人、取主办最晚时限及多部门去重统计",
        ]
        if found_row:
            for c_idx, val in enumerate(row_vals, start=1):
                ws2.cell(found_row, c_idx).value = val
        else:
            ws2.append(row_vals)
    wb.save(path)


if __name__ == "__main__":
    KIT_DIR.mkdir(parents=True, exist_ok=True)
    build_01_minutes_docx()
    build_02_standard_ledger_xlsx()
    build_03_directive_docx()
    build_07_dirty_edge_xlsx()
    build_08_midstream_change_and_assess_docx()
    build_09_master_walkthrough_md()
    update_00_quick_ref_xlsx()
    print("Built complete Supervision edge-case trial kit in:", KIT_DIR)
