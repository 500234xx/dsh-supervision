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
    "智慧督办 2.0 场景操作手册（分角色完整版）",
    "唯一任务编号锚定 · 主协办同构流转 · 两级跨图联动驾驶舱 · 免抢锁双表周月报 · 2026-11",
)
sup_doc.add_paragraph(
    "智慧督办 2.0 作为挂载于「信通千问」底座侧栏的独立业务应用（dsh-web-supervision），"
    "严守「全周期唯一不变任务编号（code）」与「100% Fail-Loud 响亮报错（零假模板/零正则兜底）」两大铁律，"
    "覆盖 1.1 立项发布、1.2 主协办对称三步承接与同人跨级后置合并、2.1 严格定时推送与四档独立结项、"
    "2.2 专责直改与双推批示、2.3 督办考核、两级高交互一屏驾驶舱及免抢锁双附表周月报全闭环。"
)
table(sup_doc, ["角色分组", "代表账号", "口令", "默认首页与可见视图"], [
    ["公司主要负责人", "heyingchun", "Cqep.1234", "何迎春 · 驾驶舱 | 我的待办 | 督办台账"],
    ["分管领导", "hechuang / huangzhengjie", "Cqep.1234", "何闯 / 黄正杰 · 驾驶舱（[我分管/牵头的 | 全公司总览]）| 我的待办 | 督办台账"],
    ["督办专责兼督办管理员", "yikedeng", "Cqep.1234", "易剋㔁 · 督办台账 | 我的待办 | 驾驶舱 | 周月报 | 组织与权限"],
    ["平台兼督办管理员", "dengjunlin", "Cqep.1234", "邓钧霖 · 组织与权限（单视图免页签栏）"],
    ["部门负责人/监管主任", "lidehui / liyou / shenzhenghua / chenyu", "Cqep.1234", "李德辉 / 李由 / 沈正华 / 陈宇 · 我的待办 | 驾驶舱 | 周月报 | 督办台账"],
    ["一线具体执行人", "liwenxin / zhouhang / linjing / wangrui", "Cqep.1234", "李文鑫 / 周航 / 林静 / 王睿 · 我的待办（单视图免页签栏）"],
    ["跨单位隔离验证", "chengxiao", "Cqep.1234", "程晓（非信通公司）· 侧栏不挂载督办且接口严格隔离"],
])

h1(sup_doc, "一、督办专责（yikedeng）：标准词库、5 类字段矩阵与 1.1 立项管控")
point(sup_doc, 1, "一二级分类标准词库与 5 大预置任务类别矩阵",
      "支持下载标准 .xlsx 模板批量导入或在线增删改分类词条；预置周月会部署、年度目标、“1388”“235”落地举措、"
      "月度目标、领导指示批示 5 大类别差异化字段矩阵，并支持新建自定义类别及驾驶舱环图显隐开关。")
fig(sup_doc, f"{SW}/02_lim_dict_drawer.png", "图1 一、二级分类标准词库维护")
fig(sup_doc, f"{SW}/03_lim_categories_matrix.png", "图2 五大标准任务类别与字段显隐矩阵")

point(sup_doc, 2, "1.1 纪要 AI 智能抽取（6 条硬规则）与唯一编号锁定维护",
      "上传会议纪要自动剥离内嵌图片 Base64 噪点，调用底座大模型按 6 条硬规则精准拆解任务候选，由专责核定「是否纳入督办」与下达领导后发布；"
      "2.2 支持专责免审批直接维护非编号字段与节点人员（任务编号全周期锁定），2.3 支持上传依据文件随时发起督办考核。")
fig(sup_doc, f"{SW}/04d_lim_doc_ai_extract_success.png", "图3 会议纪要 AI 智能抽取候选核对表")
fig(sup_doc, f"{SW}/06_lim_direct_edit_code_locked.png", "图4 专责直接维护任务（唯一任务编号锁定）")

h1(sup_doc, "二、部门负责人、任务监管主任与执行人：1.2 同构承接与 2.1 定时填报")
point(sup_doc, 3, "1.2 主办与配合对称三步承接及同人后置合并",
      "第一步由主办/配合部门指派具体执行人与可选监管主任；第二步由具体执行人在单视图「我的待办」拟定标准、时限、频率并按唯一编号双向绑定相似任务；"
      "第三步逐级串行审批，同一人在后续更高节点重复出现时前置节点自动标为「同人后置合并」，最终上下分区汇总至下达领导一次拍板生效。")
fig(sup_doc, f"{SW}/08b_liuy_step1_assign.png", "图5 部门负责人指派具体执行人与任务监管主任")
fig(sup_doc, f"{SW}/12_zhangwg_summary_accept_convergence.png", "图6 主办与配合支线上下分区汇总终审")

point(sup_doc, 4, "2.1 严格定时推送填报、先完免催与四档独立打分",
      "仅在约定周期窗口生成填报单（支持 AI 辅助润色、佐证附件在线预览及勾选同步更新关联任务）；"
      "已审结完成的支线标记「本部门已结项」免除后续催报；全支线结项后按优秀/良好/合格/未完成四档独立打分，未完成仅退回对应支线。")
fig(sup_doc, f"{SW}/14b_maj_report_filled_with_att_and_sync.png", "图7 周期填报提交、佐证附件与关联任务同步")
fig(sup_doc, f"{SW}/15a_zhangwg_4tier_scoring_card.png", "图8 全支线结项汇总四档独立打分")

h1(sup_doc, "三、分管领导与主要负责人：两级高交互驾驶舱与免抢锁双表周月报")
point(sup_doc, 5, "两级高交互驾驶舱、跨图毫秒联动与大屏指挥舱模式",
      "一屏 6 区严格按唯一任务编号去重（顶部督办事项总数恒等于五类环形图之和），支持主办履约/配合协同独立排行切换、"
      "大屏深色模式、本周应办（已办/应办）差异化折叠批量签批、底部内嵌智能问答（引用编号穿透详情）及重点卡片双推下达指令。")
fig(sup_doc, f"{SW}/16a_zhangwg_cockpit_light.png", "图9 全局督办指挥驾驶舱（浅色工作台模式）")
fig(sup_doc, f"{SW}/17_zhangwg_cockpit_dark_mode.png", "图10 大屏指挥舱深色主题模式")
fig(sup_doc, f"{SW}/19a_zhangwg_cockpit_qa_citations.png", "图11 驾驶舱内嵌督办智能问答与唯一编号穿透")

point(sup_doc, 6, "免抢锁双附表周月报与标准公文导出",
      "自动按主办重点任务表与配合协同任务表分章归集本部门任务，支持 AI 按分类自动汇编章节正文、首段统计句防篡改校验与 .docx 导出。")
fig(sup_doc, f"{SW}/23b_liuy_mreport_dual_tables_before_ai.png", "图12 免抢锁周月报主办/配合双附表在线直编")

if missing:
    raise SystemExit(
        f"Fail-Loud: 缺少实机浏览器截图文件，拒绝生成残缺督办操作手册（可通过 DSH_SUP_SHOTS_DIR 指定目录）: {missing}"
    )

SUP_DOCX.parent.mkdir(parents=True, exist_ok=True)
sup_doc.save(str(SUP_DOCX))
print("Saved:", SUP_DOCX)
