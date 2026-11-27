"""生成智慧督办 2.0 场景操作手册 docx（面向单人完整试用的九章全功能与全边界指南，内嵌实机截图）：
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


def add_h2(doc: Document, text: str):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(9)
    p.paragraph_format.space_after = Pt(3)
    _zh_font(p.add_run(text), size=11.5, bold=True, color=DARK)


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
        "智慧督办 2.0 场景功能介绍与全流程试用操作手册",
        "单人全角色闭环通关指南 · 含 13 条预置边界任务与 trial-kit 实操测试文件说明 · 2026-11",
    )
    add_para(
        doc,
        "智慧督办 2.0 作为挂载于「信通千问」左侧导航栏的独立业务应用（访问入口 https://dsh.500234.cn，全员统一口令 Cqep.1234），"
        "严守「全周期唯一不变任务编号」与「大模型异常响亮报错可重试」准则，完整覆盖立项抽取、主配同构承接与同人合并审批、"
        "定时周期填报与 AI 质量诊断、四档独立销项锁分、过程中途调整变更、专项考核、两级联动驾驶舱（配右下角悬浮督办问答）及双附表周月报。"
        "配套文件夹 docs/trial-kit/ 已备齐可直接上传测试的会议纪要、批示件、标准/异常容错 Excel 台账及中途变更考核佐证文档。",
    )

    add_h1(doc, "第一章：全角色试用账号与 13 条预置边界任务速查")
    add_table(doc, ["角色分组", "推荐账号（口令 Cqep.1234）", "可见页签", "主要试用职责"], [
        ["公司主要负责人", "heyingchun（何迎春）", "驾驶舱 | 我的待办 | 台账", "公司驾驶舱全景穿透、悬浮智能问数、下达要求、T4 汇总终审、T7 四档销项打分"],
        ["分管领导", "hechuang / huangzhengjie", "驾驶舱 | 我的待办 | 台账", "切换 [我分管/牵头 | 全公司总览]、对比 T9 主办超期红灯与 T10 配合滞后黄灯"],
        ["督办专责兼管理员", "yikedeng（易剋㔁）", "台账 | 我的待办 | 驾驶舱 | 周月报 | 配置 | 组织与权限", "纪要/表格导入立项、风险关注条诊断、T13 多主多配中途调整、专项考核、月报催办退回"],
        ["平台兼督办管理员", "dengjunlin（邓钧霖）", "组织与权限 | 驾驶舱 | 台账", "ISC 接入组织锚定与同步、全局角色与 10 个部门三权角色配置"],
        ["部门负责人/监管主任", "lidehui / liyou / shenzhenghua / chenyu", "我的待办 | 台账 | 驾驶舱 | 周月报", "T2 对称指派执行人与监管主任、T9 查看质量诊断并退回重填、T11 变更审批、双附表月报编制"],
        ["一线具体执行人", "liwenxin / zhouhang / linjing / wangrui", "我的待办（单视图）", "T3 拟定方案与相似绑定、T5 周期填报与 AI 润色同步、T8 局部退回带草稿重填、签收领导要求"],
        ["跨单位隔离验证", "chengxiao（程晓 · 外单位）", "不挂载督办（403 拦截）", "验证非信通公司账号侧栏隐藏入口及直连 403 中文受限卡片"],
    ])

    add_table(doc, ["预置序号", "任务标题摘要", "预置状态与核心测试边界"], [
        ["T1", "开展技术发展部常态化科技档案数字化归档整理", "未纳入督办内部事项：不进驾驶舱总数，但自动归入技发部周月报附表"],
        ["T2", "迅速开展冬季极端天气通信光缆防冻融特护与隐患复查", "领导指示批示类（精简字段）：待技发部 lidehui 与通信中心 liyou 对称指派执行人"],
        ["T3", "组织核心枢纽光传输网双路由倒换实测与应急预案修订", "含跨部门任务监管主任 shenzhenghua：待 liwenxin / zhouhang 制定方案并绑定相似事项"],
        ["T4", "构建全域数据资产目录与信通千问知识库高质量语料底座", "多领导串行审批 + 何迎春跨级「同人后置合并」跳过支线层，停在全单汇总终审"],
        ["T5 & T6", "大模型分档网关压测优化 ↔ 迎峰度冬核心机房AI巡检保供", "双向绑定相似事项 + T6 含扩展字段「保供风险等级」且通信中心支线已「先完免催」"],
        ["T7 & T8", "基层数字减负工具箱（待打分）/ 终端弱口令清零（局部退回）", "T7 待四档独立评定（二次确认）；T8 验证安监部首轮「优秀」严格锁分、仅通信中心重报"],
        ["T9 & T10", "配电通信隐患治理（主办超期）/ 应急指挥车联调（仅配合滞后）", "T9 敷衍填报命中 AI 质量诊断待 liyou 退回；T10 验证仅配合超期亮琥珀灯不污染主办"],
        ["T11 & T12", "态势感知探针升级（延期变更+双推要求）/ 统一认证基线（归档标杆）", "T11 在途变更待审 + 领导要求双推待阅；T12 评定优秀归档 + 正向督办考核佐证备案"],
        ["T13", "建设全域信通设备数字孪生台账与跨专业告警闭环机制", "双主办（技发+平台）+ 双配合（通信+安监先完免催）：供专责实测中途增删部门与换执行人"],
    ])

    add_h1(doc, "第二章：任务台账扫视与多渠道立项发布（账号：yikedeng）")
    add_para(doc, "1. 台账扫视与风险诊断条：顶部提供类别页签、关键词搜索、部门/阶段筛选及行内计数筛选（在办、主办超期、配合滞后、临期、待我处理）；单行提醒条汇总 AI 质检异常填报与待核对纪要批次，列表状态列直接显示当前卡点责任人与动作。\n"
             "2. 手动新建与扩展字段：点击「+ 新建任务」，支持配置多主办、多配合部门、是否纳入督办及自定义类别扩展字段。\n"
             "3. 纪要/批示件 AI 抽取与脏表容错导入：点击「导入与导出 → 导入文档或表格」，可上传 trial-kit 中的 01（多主多配与简称映射纪要）、03（领导批示件）、02（标准台账）及 07（带合并大标题空首行与未知外部处室的容错测试表），在候选列表逐条核对修订后批量入库；导出 Excel 修改后再导入可按唯一编号原地幂等更新。")
    add_fig(doc, "01_sup_ledger_scan.png", "图 2-1 督办台账扫视态、行内计数筛选与右下角悬浮督办问答按钮")

    add_h1(doc, "第三章：主办/配合同构承接与多级合并终审")
    add_para(doc, "1. 部门主任指派（T2，账号 lidehui / liyou）：在任务抽屉首屏高亮「轮到你」主卡指派本部门执行人及可选任务监管主任。\n"
             "2. 执行人拟定方案与相似关联（T3，账号 liwenxin / zhouhang）：一线执行人登录后直达沉浸式单视图「我的待办」，填写量化标准、时限与反馈频率，并通过 AI 推荐或检索双向绑定相似任务。\n"
             "3. 同人跨级后置合并终审（T4，账号 heyingchun）：同一领导跨支线与全单终审自动合并为最后一次签批，全单通过即转入推进阶段。")
    add_fig(doc, "03a_sup_zhouhang_todo.png", "图 3-1 一线具体执行人沉浸式单视图「我的待办」")

    add_h1(doc, "第四章：定时周期填报、AI 润色质检与四档销项锁分")
    add_para(doc, "1. 定时催报、先完免催与 AI 润色（T5/T6，账号 liwenxin）：按周/月/季定时生单，已结项支线免催；填报支持「带入上期」「带入关联进展」「智能润色（前后对比采纳）」与勾选同步更新关联任务。\n"
             "2. AI 质量诊断与退回保留原草稿（T9，账号 liyou → zhouhang）：敷衍空话填报自动触发质量诊断并在专责与部门主任支线卡醒目提示；退回后执行人顶部见红底退回理由且自动带入原草稿免重敲。\n"
             "3. 四档独立评定二次确认与锁分保护（T7/T8，账号 heyingchun）：对各支线独立评定「优秀/良好/合格/未完成」并弹窗二次确认；含「未完成」时仅退回该支线整改，首轮已达标支线评分严格锁定不连坐。")
    add_fig(doc, "03_sup_task_drawer_action.png", "图 4-1 任务详情抽屉「轮到你」主卡、退回意见提示与草稿自动保留")

    add_h1(doc, "第五章：过程中途调整、延期变更、双推要求与专项考核")
    add_para(doc, "1. 专责中途直改维护（T13，账号 yikedeng）：点击详情右上角「维护任务」，支持在途增删主办/配合部门、更换支线执行人、修改扩展字段或点击「取主办最晚时限」一键对齐。\n"
             "2. 经办延期变更与附件在线预览（T11，账号 liwenxin → shenzhenghua）：右上角「⋯ → 申请任务变更」可上传 trial-kit/08 延期说明 .docx，审批人在弹窗内免下载直接预览文档正文并签批。\n"
             "3. 领导双推最新要求与专项督办考核（T11/T12）：领导下达要求同步双推专责与全体执行人独立确认知晓；专责通过「⋯ → 发起任务考核」选择「正向激励」或「负向问责」并上传依据归档。")

    add_h1(doc, "第六章：两级无框驾驶舱与右下角悬浮「督办问答」")
    add_para(doc, "1. 2×2 无框联动驾驶舱（账号 heyingchun / hechuang）：顶部 6 格指标条（督办总数恒等于五类统计环图之和，点击「本周应办反馈」滑出周单集中批量签批抽屉）+ 中部 2×2 面板（部门履约排行内聚 [主办履约 | 配合协同] 切换、任务类别构成环图、12 周办结趋势/本月到期日历、重点关注 Top 4 行内下达要求），任意维度点击全局交叉联动。\n"
             "2. 右下角悬浮弹出式「督办问答」：平时收起为右下角「督办问答」胶囊按钮，点击弹出独立对话小窗，结合当前权限与筛选口径支持多轮追问（如追问配合部门滞后详情）并附可点击穿透的任务编号卡片，按 Escape 即可收起。")
    add_fig(doc, "04a_sup_cockpit_fab_closed.png", "图 6-1 两级 2×2 无框驾驶舱（默认态：右下角悬浮「督办问答」胶囊按钮）")
    add_fig(doc, "04b_sup_cockpit_qa_answered.png", "图 6-2 点击悬浮按钮弹出「督办智能问答」多轮对话与任务编号穿透")

    add_h1(doc, "第七章：部门双附表周月报、业务配置与组织权限治理")
    add_para(doc, "1. 创作态双附表周月报（账号 lidehui / liyou / yikedeng）：960px 宽屏抽屉内含月报正文 + 自动汇入的主办表与配合表（含未纳入驾驶舱的部门内部任务），支持进度直编、乐观锁防覆盖、「智能汇编」预览采纳、一键批量催办、退回重编及标准公文 Word 导出。\n"
             "2. 业务配置与组织权限（账号 yikedeng / dengjunlin / chengxiao）：在「配置」页签维护 5+N 类别字段开关与自定义扩展字段、一二级标准分类词库、月报模板；在「组织与权限」维护 ISC 组织锚点与 10 个部门三角色；用外单位账号 chengxiao 验证跨组织 403 严密隔离。")
    add_fig(doc, "06_sup_mreport_editor.png", "图 7-1 创作态双附表周月报编辑器（主办重点工作表 + 配合协同工作表）")
    add_fig(doc, "02b_sup_inspector_config_tab.png", "图 7-2 业务配置中心：任务类别矩阵、扩展字段与标准分类词库")

    if missing:
        raise SystemExit(
            f"Fail-Loud: 缺少实机浏览器截图文件，拒绝生成残缺督办操作手册（可通过 DSH_SUP_SHOTS_DIR 指定目录）: {missing}"
        )

    SUP_DOCX.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(SUP_DOCX))
    print("Saved:", SUP_DOCX)


if __name__ == "__main__":
    main()
