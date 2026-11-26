"""生成智慧督办 2.0 场景操作手册 docx（带实机截图，严格 Fail-Loud 校验截图完整性）：
- 场景手册：docs/督办操作手册.docx（与 docs/manual.md 同源）
"""
import os
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

REPO = Path(__file__).resolve().parents[1]
SUP_DOCX = REPO / "docs" / "督办操作手册.docx"
SW = os.environ.get("DSH_SUP_SHOTS_DIR", "/tmp/sup_walk")
GREY = RGBColor(0x76, 0x76, 0x76)


def _zh_font(run, size=None, bold=None):
    run.font.name = "PingFang SC"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "PingFang SC")
    if size:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold


def new_doc(title, sub):
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = "PingFang SC"
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "PingFang SC")
    st.font.size = Pt(11)
    h = doc.add_paragraph()
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _zh_font(h.add_run(title), size=22, bold=True)
    s = doc.add_paragraph()
    s.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _zh_font(s.add_run(sub), size=10)
    for r in s.runs:
        r.font.color.rgb = GREY
    return doc


def h1(doc, text):
    p = doc.add_paragraph()
    _zh_font(p.add_run(text), size=15, bold=True)
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(6)


def point(doc, no, title, body):
    p = doc.add_paragraph()
    _zh_font(p.add_run(f"{no}. {title}"), size=11.5, bold=True)
    p.paragraph_format.space_before = Pt(8)
    if body:
        for line in body.split("\n"):
            b = doc.add_paragraph()
            b.paragraph_format.space_after = Pt(2)
            _zh_font(b.add_run(line), size=10.5)


def table(doc, header, rows):
    t = doc.add_table(rows=1 + len(rows), cols=len(header))
    t.style = "Table Grid"
    for j, htxt in enumerate(header):
        c = t.rows[0].cells[j]
        c.text = ""
        _zh_font(c.paragraphs[0].add_run(htxt), size=10.5, bold=True)
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            c = t.rows[i + 1].cells[j]
            c.text = ""
            _zh_font(c.paragraphs[0].add_run(str(v)), size=10.5)
    return t


missing = []


def _resolve_shot(path: str) -> str | None:
    for c in (path, str(Path(SW) / Path(path).name)):
        if os.path.exists(c):
            return c
    return None


def fig(doc, path, caption, width=15.2):
    resolved = _resolve_shot(path)
    if not resolved:
        missing.append(path)
        return
    doc.add_picture(resolved, width=Cm(width))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(caption)
    _zh_font(r, size=9)
    r.font.color.rgb = GREY


sup_doc = new_doc(
    "智慧督办 2.0 场景操作手册（青衡设计系统版）",
    "唯一任务编号锚定 · 主配同构流转 · 青衡去框驾驶舱 · 创作态双表周月报 · 2026-11",
)
sup_doc.add_paragraph(
    "智慧督办 2.0 作为挂载于「信通千问」底座侧栏的独立业务应用（dsh-web-supervision），"
    "严守「全周期唯一不变任务编号（code）」与「AI 响亮报错（零假模板兜底）」两大铁律，"
    "全面采用青衡设计系统（@dsh-web/ui）实现「扫视决策态 / 深度阅读创作态」密度分层："
    "覆盖立项抽取与发布、主配对称承接与同一领导后置合并审批、定时周期推送与四档独立评定锁分、"
    "专责维护与领导双推要求、督办考核、无框两级驾驶舱（含纯深底大屏）及按章节乐观锁双附表周月报全闭环。"
)
table(sup_doc, ["角色分组", "代表账号", "口令", "默认首页与可见视图"], [
    ["公司主要负责人", "heyingchun", "Cqep.1234", "何迎春 · 驾驶舱 | 我的待办 | 台账"],
    ["分管领导", "hechuang / huangzhengjie", "Cqep.1234", "何闯 / 黄正杰 · 驾驶舱（我分管的 | 全公司）| 我的待办 | 台账"],
    ["督办专责", "yikedeng", "Cqep.1234", "易剋㔁 · 台账 | 我的待办 | 驾驶舱 | 周月报 | 配置"],
    ["平台兼督办管理员", "dengjunlin", "Cqep.1234", "邓钧霖 · 组织与权限 | 驾驶舱 | 台账"],
    ["部门负责人/监管主任", "lidehui / liyou / shenzhenghua / chenyu", "Cqep.1234", "李德辉 / 李由 / 沈正华 / 陈宇 · 我的待办 | 台账 | 驾驶舱 | 周月报"],
    ["一线具体执行人", "liwenxin / zhouhang / linjing / wangrui", "Cqep.1234", "李文鑫 / 周航 / 林静 / 王睿 · 我的待办（单视图免页签栏）"],
    ["跨单位隔离验证", "chengxiao", "Cqep.1234", "程晓（非信通公司）· 侧栏不挂载督办且接口严格返回 403"],
])

h1(sup_doc, "一、督办专责与管理员：台账扫视、配置中心与组织权限")
point(sup_doc, 1, "台账扫视态与单行风险诊断条",
      "台账首屏直接展示满宽无框任务表，工具栏提供分类页签、搜索、部门/阶段筛选与行内计数筛选（在办、主办超期、配合滞后、临期、待我处理）；"
      "顶部单行 AttentionStrip 汇总需关注填报与待核对纪要，点击滑出完整 AI 质量诊断抽屉；状态列直接透出当前处理人与动作。")
fig(sup_doc, f"{SW}/01_sup_ledger_scan.png", "图1 督办台账扫视态与当前卡点展示")

point(sup_doc, 2, "「配置」中心（任务类别矩阵、分类词库与月报模板）与组织权限",
      "督办专责在「配置」页签集中维护 5+N 任务类别开关矩阵（保存后抽屉保持打开）、一二级标准分类词库与月报模板；"
      "督办管理员在「组织与权限」维护接入组织范围与各部门三角色人员选择器，亦可切换驾驶舱与台账巡检。")
fig(sup_doc, f"{SW}/02_sup_config_and_org.png", "图2 配置中心与组织权限视图")

h1(sup_doc, "二、执行人与部门负责人：「轮到你」主卡、退回预填与全文深读")
point(sup_doc, 3, "「我的待办」分组列表与详情抽屉「轮到你」主卡",
      "待办按「需要我决定 / 需要我填报 / 需要我知晓」分组呈现（同任务多期逾期自动合并）；"
      "打开 720px 任务详情抽屉后，首屏突出唯一高亮「轮到你」主卡：支持指派执行人、拟定方案、智能润色对比采纳、退回红底通知与上轮草稿自动预填、以及四档必选独立评定（二次汇总确认，已达标支线锁分保护）；"
      "下方概览与支线页签以 15/26 舒适行距完整展示完成标准、进展、AI 诊断与批示全文，绝不截断。")
fig(sup_doc, f"{SW}/03_sup_task_drawer_action.png", "图3 任务详情抽屉「轮到你」主卡与退回自动预填")

h1(sup_doc, "三、分管领导与主要负责人：青衡无框驾驶舱与创作态周月报")
point(sup_doc, 4, "两级无框驾驶舱、首屏智能问答小窗口与纯深底大屏模式",
      "顶部无框指标条（事项总数恒等于统计环图类别之和）+ 中部三列无框图表（部门履约排行内聚「主办履约 | 配合协同」切换、任务类别环图、办结趋势/到期日历）+ 底部双栏（左侧首屏直出「督办智能问答」小窗口，右侧重点关注 Top 4 支持一键下达要求）；\n"
      "支持一键切换纯深色 #0D1214 大屏主题，点击「本周应办反馈」经 Portal 独立挂载清晰高对比度集中签批抽屉。")
fig(sup_doc, f"{SW}/04_sup_cockpit_light.png", "图4 督办驾驶舱（浅色工作台主题）")
fig(sup_doc, f"{SW}/05_sup_cockpit_command.png", "图5 督办驾驶舱（纯深底大屏主题与 Portal 抽屉）")

point(sup_doc, 5, "创作态双附表周月报（乐观锁协同与智能分类汇编预览采纳）",
      "采用 960px 宽屏阅读创作抽屉（一、月报正文 + 二、主办与配合分章满宽双附表），列表与附表共用统一统计口径；\n"
      "支持 base_version 乐观锁防并发覆盖、「智能分类汇编」只读预览后采纳、退回必填理由及标准公文 .docx 导出。")
fig(sup_doc, f"{SW}/06_sup_mreport_editor.png", "图6 创作态双附表周月报编辑器")

if missing:
    raise SystemExit(
        f"Fail-Loud: 缺少实机浏览器截图文件，拒绝生成残缺督办操作手册（可通过 DSH_SUP_SHOTS_DIR 指定目录）: {missing}"
    )

SUP_DOCX.parent.mkdir(parents=True, exist_ok=True)
sup_doc.save(str(SUP_DOCX))
print("Saved:", SUP_DOCX)
