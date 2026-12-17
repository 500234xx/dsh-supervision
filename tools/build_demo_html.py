"""生成单文件离线交互式《重点工作督办 · 全角色功能演示手册》HTML：
- 输出路径：docs/重点工作督办-全角色功能演示手册.html
- 零公网外链（100% 离线直接浏览器打开），遵循青衡 2.0 浅/深双主题设计语言
- 内嵌全部实机高清截图（自动转高效 WebP Base64，支持点击全屏灯箱放大与键盘 ←/→/Esc 切换）
- 核心内容：
  1. 四大标准业务角色（督办专责[含系统管理]、领导、部门负责人[含部门管理]、执行人）与无冲突叠加演示
  2. 三大核心业务（周月任务 / 年度任务 / 月报）全生命周期流程与四大跨业务交叉联动图解
  3. 交互式分角色沉浸演练（切换角色查看该角色各场景实机画面与步骤说明）
  4. 四角色 × 三类业务权责矩阵 + 高频 FAQ 10 问 + 实机测试验证留痕
"""
from __future__ import annotations

import base64
import html
import io
import json
import os
import sys
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
SHOT_DIR = REPO_ROOT / "docs" / "assets" / "manual_shots"
OUT_HTML = REPO_ROOT / "docs" / "重点工作督办-全角色功能演示手册.html"

SERVICE_DIR = REPO_ROOT / "service"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))
os.environ.setdefault("JUPYTERHUB_API_URL", "http://hub:8081/hub/api")
os.environ.setdefault("DSH_PUBLIC_ORIGIN", "https://localhost:8443")
os.environ.setdefault("DSH_SUPERVISION_API_TOKEN", "demo-html-build")
os.environ.setdefault("DSH_PLATFORM_SECRET", "demo-html-build")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DSH_SUPERVISION_SCHEDULER", "0")

from app.help_kb import FAQ_ITEMS  # noqa: E402


def img_to_data_uri(filename: str, max_w: int = 1280, quality: int = 80) -> str:
    p = SHOT_DIR / filename
    if not p.is_file():
        raise FileNotFoundError(f"缺少实机截图：{p}")
    with Image.open(p) as im:
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGB")
        if im.width > max_w:
            ratio = max_w / im.width
            im = im.resize((max_w, int(round(im.height * ratio))), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="WEBP", quality=quality, method=5)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/webp;base64,{b64}"


ROLE_TOURS = [
    {
        "id": "inspector",
        "name": "督办专责（含系统管理）",
        "badge": "全周期统筹 · 含规则与组织权限",
        "home": "重点工作督办（全景台账）",
        "topbar": "全景台账 | 指挥驾驶舱（带待办角标）· 月报 · 系统管理 · 督办助手 · 导入纪要/台账 · + 新建任务",
        "summary": "督办管理员已与督办专责彻底合一：凡配置为「督办专责」即同时拥有全公司任务立项、年度分解表导入、常驻勾选「发起填报」、14/17 列大表线下修订打分与回滚、专责独有「发起考核」、月报母版发起/封期打包以及完整「系统管理」权限；个人待办统一收口至驾驶舱首格。",
        "biz_focus": {
            "周月任务": "上传纪要/批示件即传即析或手工新建（支持暂存核对草稿），跟进错派退回与 AI 质检，详情独享「发起考核」「维护任务」「删除任务」。",
            "年度任务": "导入年度分解表（自动识别一/二级分类与各部门/各中心通配），发布直达常态推进默认按季；平时勾选常驻「发起填报」推进，年末走 17 列大表打分 Diff 回导归档。",
            "月报": "点击「导入本月模板发起」上传当月母版自动推送无审批通知；月底「关闭本期收集」锁只读并一键「打包导出全部门 Word」。",
        },
        "shots": [
            ("01_insp_ledger_home.png", "全景台账首页", "四阶段流程总览（立项派单草稿专责独占、标准确认/变更、常态推进、销项归档、超期任务）与单行质量诊断提醒；兼任执行人时自动叠加「我的督办」零冲突。"),
            ("02_insp_ledger_select_export.png", "常驻「发起填报」与共享「导出台账 ▾」", "勾选任务即高亮「发起填报（N）」（年度/阶段任务柔性推送）及「导出台账 ▾」（标准 Excel 与内置近 7 天/本周标绿上会通报）。"),
            ("03_insp_import_drawer.png", "纪要与年度分解表「即传即析」", "支持本地上传或从个人资料库载入 Word/PDF/OFD/扫描件与 Excel 分解表；自动展开「各部门/各中心」通配责任单位，暂存核对进入专责独占立项派单。"),
            ("04_insp_create_drawer.png", "手工「新建督办任务」", "前置手选必填任务下达领导，选入主办部门按分管关系建议可选牵头领导；会办/配合部门清晰标注「仅展示，不触发线上流转」。"),
            ("05_insp_revision_drawer.png", "14/17 列大表「线下修订 / 打分」与回滚", "一站导出 14 列标准大表或 17 列年度终评打分表（首列锚定不可变 code），线下修订打分后上传左右 Diff 预览入库，随时支持一键无损回滚。"),
            ("06_insp_task_detail.png", "专责任务详情与管控工具条", "头部并列外露「发起考核（专责独有）」「维护任务」「删除任务」，自动隐藏领导专属「下达要求」；下方完整呈现关联任务与主办进展。"),
            ("07_insp_assess_modal.png", "专责独有「发起专项考核」弹窗", "不限是否超期，可发起正向激励（通报表扬）或负向考核（督办问责），上传必填佐证材料送牵头/下达领导审批归档。"),
            ("23c_insp_attention_drawer.png", "需注意事项与质量诊断抽屉", "集中展示待核对导入批次、部门错派退回原因及 AI 填报质量诊断预警，一键直达核查处置。"),
            ("08_insp_cockpit.png", "全公司五面板「指挥驾驶舱」巡检", "专责切至指挥驾驶舱享全公司全量视野，个人待办收口首格，中下排完整呈现履约排行、琥珀橘未办榜、类别环图、12 周趋势与可选月工作日历。"),
            ("09_insp_mreport_list.png", "纯「月报工作台」全局统筹", "上传母版发起本月月报自动发无审批通知，实时跟进各部门编辑状态，月底关闭本期收集并一键打包导出全部门 Word。"),
            ("10_insp_admin_config.png", "统一「系统管理」— 规则与分类配置", "一站维护 5+N 任务类别（默认周期、月报归集分组、字段显隐与扩展字段）及一二三级分类词库，界面零裸露内部编码。"),
            ("11_insp_admin_org.png", "统一「系统管理」— 组织与权限管理", "单入口同步平台已授权在用实名账号，支持分页检索、4 列标准 Excel 导入导出、督办专责与部门负责人/分管领导及简称映射维护。"),
            ("12_insp_member_4roles_modal.png", "纯净 4 大业务角色配置弹窗", "彻底清理独立管理员分裂项，仅保留「督办专责、领导、部门负责人、执行人」4 项无冲突复选框与按人可授「全公司只读监督视野」。"),
        ],
    },
    {
        "id": "leader",
        "name": "领导（公司 / 分管领导）",
        "badge": "本人下达 ∪ 本人牵头 · 极简决策指挥",
        "home": "指挥驾驶舱",
        "topbar": "纯领导清爽单主场（兼任部门负责人自动叠加「部门工作台」与「月报」）· 督办助手",
        "summary": "所有公司与分管领导默认严格实施「本人下达 ∪ 本人牵头」视野隔离（按人可授「全公司只读监督视野」按需切换只读总览）；纯领导自动隐藏月报与系统管理。通过丰满五面板看板 + 统一三层树形批处理抽屉实现秒级决策与审批。",
        "biz_focus": {
            "周月任务": "审批完成标准、周期进展、申请变更与专责发起的专项考核（同人跨级自动后置合并仅批一次，多领导并行会签）；专属使用「下达要求」四方直推；周月任务报结「已完成」终审通过直接归档。",
            "年度任务": "在驾驶舱环图、三层树抽屉（默认折叠年度目标防刷屏）和部门排行中掌握推进进度，年末审阅专责 17 列终评打分结果。",
            "月报": "纯领导自动隐藏月报入口减少干扰；若同时兼任部门负责人，则自动叠加「部门工作台」与本部门「月报」入口零冲突。",
        },
        "shots": [
            ("13_leader_cockpit_5panels.png", "纯领导五面板「指挥驾驶舱」", "顶部 4 格核心指标（琥珀橘降噪超期）、中排履约排行 + 本周未办督导榜、下排全量对齐类别环图 + 12 周趋势 + 可选月工作日历。"),
            ("14_leader_tree_drawer.png", "统一三层树形批处理抽屉", "四大 KPI 抽屉统一按「未办/已办 → 任务类别 → 部门中心」三层展示，默认仅展开周月会部署任务，支持按类别/按部门一键批处理。"),
            ("15b_leader_ranking_drilldown.png", "部门履约排行「下钻 ›」明细", "点击任意部门行末「下钻 ›」，直看该部门内各位执行人的本周应办、超期及具体任务，指标与环图实时联动。"),
            ("15_leader_task_detail.png", "领导视角任务详情抽屉", "右上角严格仅外露领导专属「下达要求」（隐藏专责维护/删除/考核按钮），清晰展示各主办部门进度与历次填报折叠记录。"),
            ("16_leader_directive_modal.png", "领导专属「下达最新工作要求」", "录入具体工作指示后，系统瞬间四方直推至牵头领导、部门负责人、具体执行人与督办专责待办，并纳入下期 AI 质检比对。"),
            ("17_leader_assistant_drawer.png", "领导「督办助手」与台账智能问数", "自动定位分管与主要领导速查卡，同步开放「台账智能问数」，严格在本人视野内统计答疑并点击 DB-YYYY-NNN 直穿任务详情。"),
        ],
    },
    {
        "id": "dept_head",
        "name": "部门负责人（含部门管理）",
        "badge": "部门全权统筹 · 派单代办 · 月报协同",
        "home": "部门督办工作台",
        "topbar": "部门督办工作台（多部门可切换所辖部门）· 工作日历 · 月报 · 督办助手",
        "summary": "原部门管理员全部能力统一并入「部门负责人」角色，登录直达唯一主场「部门督办工作台」；采用与驾驶舱同源的 4 格核心指标统筹指派、错派退转、一键代办、审批把关、勾选导出台账及本部门月报协同。",
        "biz_focus": {
            "周月任务": "新任务指派本部门执行人（错派可退回专责或转发他部门）；审核完成标准、周期进展与申请变更；执行人休假或需补位时直接点击「代办」代填或确认标准。",
            "年度任务": "跟进专责定向「发起填报」的年度任务，审核把关或一键代办；在全部任务列表勾选目标事项点击「导出台账 ▾」导出本部门标准表或上会通报。",
            "月报": "收到专责发出的无审批「月报填写通知」点击直达左右分栏协同编辑，借助右侧 AI 参考栏一键采纳，核对纯主办双附表并导出本部门 Word（保存自动静默回写台账）。",
        },
        "shots": [
            ("18_dept_workbench_home.png", "部门督办工作台首页", "同源 4 格核心指标（待我处理、本周已办/应办、全部任务、超期任务），顶栏直达工作日历与月报，已彻底清理冗余批量移交按钮。"),
            ("19_dept_tasks_export.png", "任务清单、只读配合与共享「导出台账 ▾」", "主办任务配「去指派/代办」，会办/配合任务标示「配合 仅展示」零写操作；复选框勾选即可一键导出标准 Excel 或标绿上会通报。"),
            ("20_dept_calendar_drawer.png", "按部门严格隔离的「工作日历」", "点击顶栏工作日历滑出紧凑可选月日历（view=dept），聚合本部门任务到期日、完成标准隐式子节点与上月月报本月工作计划。"),
            ("21_dept_mreport_split.png", "月报左右分栏协同编辑首屏", "左侧支持 Univer 多人实时协同 / 结构化表单 / Word 版式预览切换；右侧 AI 辅助参考栏列出关联任务胶囊（表1-1/表2-1），点击直滑详情抽屉。"),
            ("21b_mreport_dual_tables.png", "纯主办双附表与静默回写台账", "底部自动呈现「附表 1 · 年度重点工作开展情况表」与「附表 2 · 本月重点督办及在办例会任务进展表」，连续序号展示，保存自动静默回写督办台账。"),
        ],
    },
    {
        "id": "executor",
        "name": "执行人（一线经办）",
        "badge": "零干扰闭环 · 5%步进 · 撤回重填",
        "home": "我的督办",
        "topbar": "待我办理 | 我的工作台账 · 工作日历 · 月报 · 督办助手",
        "summary": "一线经办人员直达极简零干扰「我的督办」工作台：在「待我办理」逐项清零周期任务与月报通知，在「我的工作台账」按四态管理全部个人承办事项，顶栏直达仅含本人事项的工作日历与本部门月报。",
        "biz_focus": {
            "周月任务": "确认量化完成标准（后台静默提取隐式子时间节点入日历）；按周/月 5% 步进填报进展、引用关联任务内容、AI「智能引用关联任务」；终审前支持一键「撤回重填」，「申请变更」自动无损快照草稿与附件。",
            "年度任务": "平时免受高频周催报打扰，收到专责「发起填报」推送时直接在「待我办理」填报阶段进展并提交审核。",
            "月报": "收到本部门「月报填写通知」后直接进入左右分栏协同编辑本部门月报，保存即自动消解通知并同步回写台账。",
        },
        "shots": [
            ("22_exec_home_todo.png", "「我的督办」— 待我办理首屏", "顶部 2 格总览卡聚焦「待我办理」周期待填项与「我的工作台账」，顶栏一键直达个人工作日历、本部门月报与督办助手。"),
            ("23_exec_task_drawer.png", "进展填报主抽屉（5%步进 + 关联参考）", "内置 5% 步进扁平进度条、关联任务右侧参考卡（一键「引用内容」）、AI「智能引用关联任务」、「已线下汇报领导」与「无进展」（含防躺平熔断）开关。"),
            ("23b_exec_ledger_home.png", "「我的工作台账」四态筛选视图", "支持按全部、标准确认/变更、常态推进、销项归档快速筛选个人主办与只读配合任务，随时主动补报或申请变更。"),
            ("24_exec_calendar_drawer.png", "个人专属「工作日历与本月计划」", "严格按 view=todo 隔离，仅呈现本人承办任务的到期日、完成标准隐式子时间节点及上月月报工作计划。"),
            ("25_exec_assistant_card.png", "执行人「督办助手」3 步速查卡", "自动识别执行人身份展开 3 步极速上手卡与图文功能使用指南，并自动收起管理层问数页签保持清爽。"),
        ],
    },
]

COMPOSITE_CASES = [
    (
        "26_dual_leader_dept_cockpit.png",
        "领导 + 部门负责人（驾驶舱视角）",
        "顶栏自动融合「指挥驾驶舱 | 部门工作台」并保留「月报」入口；停留在指挥驾驶舱时严格仅展示本人下达 ∪ 本人牵头任务，环图总数与上方全部任务 100% 对齐。",
    ),
    (
        "27_dual_leader_dept_workbench.png",
        "领导 + 部门负责人（切换至部门工作台）",
        "一键切至「部门工作台」时，顶栏同步出现「工作日历」，且底层自动切为 scope=dept 返回所辖部门全部任务与真实「本周已办 / 应办」统计，彻底消除角色冲突。",
    ),
    (
        "28_dual_leader_platform_admin.png",
        "领导 + 底座平台管理员（严守管运分离）",
        "同时具备领导与底座平台管理员身份时，顶栏仅保留「指挥驾驶舱」与右侧「系统管理」，绝不附带「全景台账」「月报」或任何全公司任务数据泄漏。",
    ),
]


def build_html() -> str:
    # Build image registry for lightbox + cards
    all_img_files: list[str] = []
    for r in ROLE_TOURS:
        for fn, _, _ in r["shots"]:
            if fn not in all_img_files:
                all_img_files.append(fn)
    for fn, _, _ in COMPOSITE_CASES:
        if fn not in all_img_files:
            all_img_files.append(fn)

    img_uris = {fn: img_to_data_uri(fn) for fn in all_img_files}
    print(f"[build_demo_html] encoded {len(img_uris)} WebP screenshots")

    # Build role tour panels HTML
    role_tabs_html = []
    role_panels_html = []
    gallery_items_js = []

    for r_idx, role in enumerate(ROLE_TOURS):
        active_cls = " active" if r_idx == 0 else ""
        role_tabs_html.append(
            f'<button class="role-tab{active_cls}" data-role="{role["id"]}" onclick="switchRole(\'{role["id"]}\')">'
            f'<span class="role-tab-name">{html.escape(role["name"])}</span>'
            f'<span class="role-tab-badge">{html.escape(role["badge"])}</span>'
            f'</button>'
        )

        cards_html = []
        for s_idx, (fn, title, desc) in enumerate(role["shots"], 1):
            g_idx = len(gallery_items_js)
            gallery_items_js.append({
                "src": img_uris[fn],
                "title": f"{role['name']} · {title}",
                "desc": desc,
            })
            cards_html.append(
                f'<article class="shot-card">'
                f'  <div class="shot-thumb-wrap" onclick="openLightbox({g_idx})" title="点击全屏放大查看">'
                f'    <img src="{img_uris[fn]}" alt="{html.escape(title)}" loading="lazy" />'
                f'    <span class="shot-zoom-badge">点击放大</span>'
                f'  </div>'
                f'  <div class="shot-body">'
                f'    <div class="shot-meta"><span class="shot-step">场景 {s_idx:02d}</span><h4>{html.escape(title)}</h4></div>'
                f'    <p>{html.escape(desc)}</p>'
                f'  </div>'
                f'</article>'
            )

        biz_cards = "".join(
            f'<div class="biz-mini"><strong>{html.escape(k)}</strong><p>{html.escape(v)}</p></div>'
            for k, v in role["biz_focus"].items()
        )

        role_panels_html.append(
            f'<div class="role-panel{active_cls}" id="panel-{role["id"]}">'
            f'  <div class="role-hero">'
            f'    <div class="role-hero-top">'
            f'      <div><span class="pill-brand">默认主场：{html.escape(role["home"])}</span>'
            f'      <h3>{html.escape(role["name"])}</h3></div>'
            f'      <div class="topbar-preview"><span>顶栏导航：</span><code>{html.escape(role["topbar"])}</code></div>'
            f'    </div>'
            f'    <p class="role-summary">{html.escape(role["summary"])}</p>'
            f'    <div class="biz-mini-grid">{biz_cards}</div>'
            f'  </div>'
            f'  <div class="shots-grid">{"".join(cards_html)}</div>'
            f'</div>'
        )

    # Composite stacking proof cards
    composite_html = []
    for fn, title, desc in COMPOSITE_CASES:
        g_idx = len(gallery_items_js)
        gallery_items_js.append({
            "src": img_uris[fn],
            "title": f"复合角色实机验证 · {title}",
            "desc": desc,
        })
        composite_html.append(
            f'<article class="shot-card">'
            f'  <div class="shot-thumb-wrap" onclick="openLightbox({g_idx})" title="点击全屏放大查看">'
            f'    <img src="{img_uris[fn]}" alt="{html.escape(title)}" loading="lazy" />'
            f'    <span class="shot-zoom-badge">点击放大</span>'
            f'  </div>'
            f'  <div class="shot-body">'
            f'    <div class="shot-meta"><span class="shot-step">复合叠加</span><h4>{html.escape(title)}</h4></div>'
            f'    <p>{html.escape(desc)}</p>'
            f'  </div>'
            f'</article>'
        )

    # FAQ accordion
    faq_html = []
    for idx, fq in enumerate(FAQ_ITEMS, 1):
        faq_html.append(
            f'<details class="faq-item">'
            f'  <summary><span class="faq-qno">Q{idx:02d}</span><span>{html.escape(fq["question"])}</span></summary>'
            f'  <div class="faq-ans">{html.escape(fq["answer"])}</div>'
            f'</details>'
        )

    gallery_json = json.dumps(gallery_items_js, ensure_ascii=False).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="zh-CN" data-theme="light">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>重点工作督办 · 全角色功能演示手册（v2.5.17）</title>
<style>
  :root {{
    --bg: #f4f8f6;
    --surface: #ffffff;
    --surface-soft: #eef5f2;
    --ink: #13201d;
    --muted: #52635e;
    --line: #d6e3de;
    --brand: #0f6b58;
    --brand-dark: #094a3c;
    --brand-soft: #e4f3ee;
    --amber: #c26d09;
    --amber-soft: #fef4e6;
    --shadow: 0 8px 24px rgba(15, 107, 88, 0.08);
    --radius: 14px;
  }}
  [data-theme="dark"] {{
    --bg: #0f1614;
    --surface: #17221f;
    --surface-soft: #1d2b27;
    --ink: #ecf4f1;
    --muted: #9eb2ab;
    --line: #2a3d37;
    --brand: #2fb393;
    --brand-dark: #5dd3b5;
    --brand-soft: rgba(47, 179, 147, 0.16);
    --amber: #f3a847;
    --amber-soft: rgba(243, 168, 71, 0.14);
    --shadow: 0 10px 28px rgba(0, 0, 0, 0.35);
  }}
  * {{ box-sizing: border-box; }}
  html {{ scroll-behavior: smooth; }}
  body {{
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    background: var(--bg);
    color: var(--ink);
    line-height: 1.65;
  }}
  .topbar {{
    position: sticky; top: 0; z-index: 50;
    background: color-mix(in srgb, var(--surface) 92%, transparent);
    backdrop-filter: blur(12px);
    border-bottom: 1px solid var(--line);
  }}
  .topbar-inner {{
    max-width: 1360px; margin: 0 auto; padding: 12px 24px;
    display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap;
  }}
  .brand-title {{ display: flex; align-items: center; gap: 10px; font-weight: 700; font-size: 16px; color: var(--brand); }}
  .brand-dot {{ width: 10px; height: 10px; border-radius: 99px; background: var(--brand); box-shadow: 0 0 0 4px var(--brand-soft); }}
  .nav-links {{ display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }}
  .nav-links a {{
    text-decoration: none; color: var(--muted); font-size: 13.5px; font-weight: 500;
    padding: 6px 12px; border-radius: 999px; transition: all .18s;
  }}
  .nav-links a:hover {{ background: var(--brand-soft); color: var(--brand); }}
  .theme-btn {{
    border: 1px solid var(--line); background: var(--surface); color: var(--ink);
    padding: 6px 13px; border-radius: 999px; cursor: pointer; font-size: 13px; font-weight: 500;
  }}
  .theme-btn:hover {{ border-color: var(--brand); color: var(--brand); }}

  .container {{ max-width: 1360px; margin: 0 auto; padding: 28px 24px 64px; }}
  .hero {{
    background: linear-gradient(135deg, var(--brand) 0%, #0b5244 100%);
    color: #fff; border-radius: 18px; padding: 34px 36px; box-shadow: var(--shadow);
    display: grid; grid-template-columns: 1.45fr 1fr; gap: 24px; align-items: center;
  }}
  @media (max-width: 900px) {{ .hero {{ grid-template-columns: 1fr; }} }}
  .hero h1 {{ margin: 0 0 10px; font-size: 28px; letter-spacing: -0.01em; }}
  .hero p {{ margin: 0 0 16px; opacity: 0.92; font-size: 14.5px; }}
  .hero-badges {{ display: flex; gap: 8px; flex-wrap: wrap; }}
  .hero-badge {{
    background: rgba(255,255,255,0.16); border: 1px solid rgba(255,255,255,0.24);
    padding: 4px 12px; border-radius: 999px; font-size: 12.5px; font-weight: 500;
  }}
  .hero-stats {{
    display: grid; grid-template-columns: repeat(2, 1fr); gap: 12px;
  }}
  .hero-stat {{
    background: rgba(255,255,255,0.12); border: 1px solid rgba(255,255,255,0.2);
    border-radius: 12px; padding: 14px 16px;
  }}
  .hero-stat .num {{ font-size: 24px; font-weight: 700; line-height: 1.2; }}
  .hero-stat .lbl {{ font-size: 12.5px; opacity: 0.88; margin-top: 2px; }}

  section {{ margin-top: 44px; scroll-margin-top: 76px; }}
  .sec-head {{ margin-bottom: 18px; }}
  .sec-head h2 {{
    margin: 0 0 6px; font-size: 22px; color: var(--ink);
    display: flex; align-items: center; gap: 10px;
  }}
  .sec-head h2::before {{
    content: ""; width: 5px; height: 22px; border-radius: 99px; background: var(--brand); display: inline-block;
  }}
  .sec-head p {{ margin: 0; color: var(--muted); font-size: 14px; }}

  /* Workflow 3-tab cards & Cross-linkage */
  .wf-tabs {{ display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 16px; }}
  .wf-tab {{
    border: 1px solid var(--line); background: var(--surface); color: var(--ink);
    padding: 10px 18px; border-radius: 12px; cursor: pointer; font-weight: 600; font-size: 14px;
    transition: all .18s;
  }}
  .wf-tab.active {{ background: var(--brand); border-color: var(--brand); color: #fff; box-shadow: var(--shadow); }}
  .wf-panel {{ display: none; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius); padding: 22px 24px; box-shadow: var(--shadow); }}
  .wf-panel.active {{ display: block; }}
  .flow-steps {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; margin-top: 14px; }}
  .flow-step {{
    background: var(--surface-soft); border: 1px solid var(--line); border-radius: 12px; padding: 14px;
    position: relative;
  }}
  .flow-step .step-tag {{
    display: inline-block; background: var(--brand-soft); color: var(--brand);
    font-size: 11.5px; font-weight: 700; padding: 2px 8px; border-radius: 999px; margin-bottom: 6px;
  }}
  .flow-step h4 {{ margin: 0 0 6px; font-size: 14.5px; }}
  .flow-step p {{ margin: 0; font-size: 13px; color: var(--muted); }}

  .linkage-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); gap: 14px; margin-top: 18px; }}
  .linkage-card {{
    background: var(--surface); border: 1px solid var(--line); border-top: 3px solid var(--brand);
    border-radius: var(--radius); padding: 16px 18px; box-shadow: var(--shadow);
  }}
  .linkage-card.amber {{ border-top-color: var(--amber); }}
  .linkage-card .link-kicker {{ font-size: 12px; font-weight: 700; color: var(--brand); margin-bottom: 4px; }}
  .linkage-card.amber .link-kicker {{ color: var(--amber); }}
  .linkage-card h4 {{ margin: 0 0 6px; font-size: 15px; }}
  .linkage-card p {{ margin: 0; font-size: 13.2px; color: var(--muted); }}

  /* Role Switcher */
  .role-tabs {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 18px; }}
  @media (max-width: 900px) {{ .role-tabs {{ grid-template-columns: repeat(2, 1fr); }} }}
  .role-tab {{
    text-align: left; border: 1px solid var(--line); background: var(--surface); color: var(--ink);
    padding: 14px 16px; border-radius: var(--radius); cursor: pointer; transition: all .18s;
    display: flex; flex-direction: column; gap: 4px;
  }}
  .role-tab:hover {{ border-color: var(--brand); transform: translateY(-1px); }}
  .role-tab.active {{
    background: var(--brand); border-color: var(--brand); color: #fff; box-shadow: var(--shadow);
  }}
  .role-tab-name {{ font-size: 15px; font-weight: 700; }}
  .role-tab-badge {{ font-size: 12px; opacity: 0.82; }}
  .role-panel {{ display: none; }}
  .role-panel.active {{ display: block; }}
  .role-hero {{
    background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius);
    padding: 20px 24px; margin-bottom: 18px; box-shadow: var(--shadow);
  }}
  .role-hero-top {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }}
  .role-hero h3 {{ margin: 6px 0 0; font-size: 20px; }}
  .pill-brand {{
    display: inline-block; background: var(--brand-soft); color: var(--brand);
    font-size: 12px; font-weight: 600; padding: 3px 10px; border-radius: 999px;
  }}
  .topbar-preview {{
    background: var(--surface-soft); border: 1px solid var(--line); border-radius: 10px;
    padding: 8px 12px; font-size: 12.5px; color: var(--muted); max-width: 620px;
  }}
  .topbar-preview code {{ color: var(--ink); font-family: inherit; font-weight: 600; }}
  .role-summary {{ margin: 12px 0 14px; font-size: 14px; color: var(--muted); }}
  .biz-mini-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; }}
  @media (max-width: 820px) {{ .biz-mini-grid {{ grid-template-columns: 1fr; }} }}
  .biz-mini {{
    background: var(--surface-soft); border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px;
  }}
  .biz-mini strong {{ color: var(--brand); font-size: 13.5px; display: block; margin-bottom: 4px; }}
  .biz-mini p {{ margin: 0; font-size: 12.8px; color: var(--muted); }}

  /* Screenshot Cards */
  .shots-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(380px, 1fr)); gap: 18px; }}
  @media (max-width: 500px) {{ .shots-grid {{ grid-template-columns: 1fr; }} }}
  .shot-card {{
    background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius);
    overflow: hidden; box-shadow: var(--shadow); display: flex; flex-direction: column;
    transition: transform .18s, border-color .18s;
  }}
  .shot-card:hover {{ transform: translateY(-2px); border-color: var(--brand); }}
  .shot-thumb-wrap {{
    position: relative; background: #0f1614; cursor: zoom-in; aspect-ratio: 16 / 10; overflow: hidden;
    border-bottom: 1px solid var(--line);
  }}
  .shot-thumb-wrap img {{ width: 100%; height: 100%; object-fit: cover; object-position: top center; display: block; }}
  .shot-zoom-badge {{
    position: absolute; right: 10px; bottom: 10px; background: rgba(15, 22, 20, 0.78); color: #fff;
    font-size: 11.5px; padding: 3px 9px; border-radius: 999px; opacity: 0; transition: opacity .16s;
  }}
  .shot-thumb-wrap:hover .shot-zoom-badge {{ opacity: 1; }}
  .shot-body {{ padding: 14px 16px 16px; flex: 1; }}
  .shot-meta {{ display: flex; align-items: center; gap: 8px; margin-bottom: 6px; }}
  .shot-step {{
    background: var(--brand-soft); color: var(--brand); font-size: 11px; font-weight: 700;
    padding: 2px 7px; border-radius: 6px; white-space: nowrap;
  }}
  .shot-body h4 {{ margin: 0; font-size: 15px; }}
  .shot-body p {{ margin: 0; font-size: 13px; color: var(--muted); }}

  /* Tables */
  .table-wrap {{
    overflow-x: auto; background: var(--surface); border: 1px solid var(--line);
    border-radius: var(--radius); box-shadow: var(--shadow);
  }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13.3px; min-width: 720px; }}
  th {{
    background: var(--brand); color: #fff; text-align: left; padding: 11px 14px; font-weight: 600;
  }}
  td {{ padding: 10px 14px; border-top: 1px solid var(--line); vertical-align: top; }}
  tbody tr:nth-child(even) {{ background: var(--surface-soft); }}
  .tag-ok {{ display: inline-block; padding: 2px 8px; border-radius: 999px; background: var(--brand-soft); color: var(--brand); font-weight: 600; font-size: 12px; }}
  .tag-excl {{ display: inline-block; padding: 2px 8px; border-radius: 999px; background: var(--amber-soft); color: var(--amber); font-weight: 600; font-size: 12px; }}
  .tag-none {{ color: var(--muted); font-size: 12.5px; }}

  /* FAQ */
  .faq-list {{ display: flex; flex-direction: column; gap: 10px; }}
  .faq-item {{
    background: var(--surface); border: 1px solid var(--line); border-radius: 12px; padding: 12px 16px;
  }}
  .faq-item summary {{
    cursor: pointer; font-weight: 600; font-size: 14.2px; display: flex; align-items: center; gap: 10px;
    list-style: none;
  }}
  .faq-item summary::-webkit-details-marker {{ display: none; }}
  .faq-qno {{
    background: var(--brand-soft); color: var(--brand); font-size: 11.5px; font-weight: 700;
    padding: 2px 7px; border-radius: 6px;
  }}
  .faq-ans {{ margin-top: 10px; padding-top: 10px; border-top: 1px dashed var(--line); font-size: 13.5px; color: var(--muted); }}

  /* Lightbox */
  .lightbox {{
    position: fixed; inset: 0; z-index: 100; background: rgba(8, 13, 12, 0.9);
    display: none; flex-direction: column; align-items: center; justify-content: center; padding: 20px;
  }}
  .lightbox.open {{ display: flex; }}
  .lb-bar {{
    width: min(1240px, 96vw); display: flex; justify-content: space-between; align-items: center;
    color: #fff; margin-bottom: 10px; gap: 12px;
  }}
  .lb-title {{ font-weight: 600; font-size: 15px; }}
  .lb-controls {{ display: flex; gap: 8px; }}
  .lb-btn {{
    background: rgba(255,255,255,0.14); color: #fff; border: 1px solid rgba(255,255,255,0.24);
    border-radius: 8px; padding: 6px 12px; cursor: pointer; font-size: 13px;
  }}
  .lb-btn:hover {{ background: rgba(255,255,255,0.26); }}
  .lb-img-box {{
    max-width: min(1280px, 96vw); max-height: 78vh; overflow: auto;
    border-radius: 10px; border: 1px solid rgba(255,255,255,0.2); background: #0f1614;
  }}
  .lb-img-box img {{ display: block; max-width: 100%; height: auto; }}
  .lb-desc {{
    width: min(1240px, 96vw); color: rgba(255,255,255,0.88); font-size: 13.5px; margin-top: 10px;
    text-align: center;
  }}
  footer {{
    margin-top: 56px; padding-top: 20px; border-top: 1px solid var(--line);
    text-align: center; color: var(--muted); font-size: 13px;
  }}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <div class="brand-title"><span class="brand-dot"></span>重点工作督办 · 全角色功能演示手册（v2.5.17）</div>
    <nav class="nav-links">
      <a href="#workflows">三类业务与交叉联动</a>
      <a href="#roles">四角色实机演练</a>
      <a href="#composite">复合角色叠加验证</a>
      <a href="#matrix">4×3 权责矩阵</a>
      <a href="#faq">高频 FAQ</a>
      <button class="theme-btn" id="themeBtn" onclick="toggleTheme()">切换深色</button>
    </nav>
  </div>
</header>

<main class="container">
  <section class="hero" style="margin-top: 0;">
    <div>
      <h1>一页看懂重点工作督办全流程</h1>
      <p>
        本手册基于实机真实运行环境采集的 <strong>{len(gallery_items_js)} 张高清界面图解</strong> 编制，无需反复切换不同角色账号登录，直接在本页按 <strong>4 大标准业务角色</strong> 切换浏览全部界面、操作动线、复合叠加规则，以及 <strong>周月任务 / 年度任务 / 月报</strong> 三大业务的完整闭环与交叉联动。
      </p>
      <div class="hero-badges">
        <span class="hero-badge">4 大角色无冲突叠加</span>
        <span class="hero-badge">督办专责含完整系统管理</span>
        <span class="hero-badge">周月 / 年度 / 月报四大联动</span>
        <span class="hero-badge">100% 离线单文件 · 点击图片全屏放大</span>
      </div>
    </div>
    <div class="hero-stats">
      <div class="hero-stat"><div class="num">4 类</div><div class="lbl">统一标准业务角色（纯并集零冲突）</div></div>
      <div class="hero-stat"><div class="num">3 大</div><div class="lbl">核心业务轨道（周月 / 年度 / 月报）</div></div>
      <div class="hero-stat"><div class="num">4 项</div><div class="lbl">自动交叉联动（归集 / 回写 / 日历 / 导出）</div></div>
      <div class="hero-stat"><div class="num">{len(gallery_items_js)} 张</div><div class="lbl">实机真实环境高清截图（可灯箱放大）</div></div>
    </div>
  </section>

  <!-- 1. 三类业务与四大交叉联动 -->
  <section id="workflows">
    <div class="sec-head">
      <h2>三大核心业务闭环与四大交叉联动</h2>
      <p>点击下方业务标签分别查看「周月任务」「年度任务」「月报」的端到端流转步骤，以及三者之间的自动协同关系。</p>
    </div>

    <div class="wf-tabs">
      <button class="wf-tab active" data-wf="wf-weekly" onclick="switchWf('wf-weekly')">周月任务（常规全闭环）</button>
      <button class="wf-tab" data-wf="wf-annual" onclick="switchWf('wf-annual')">年度任务（直达推进 + 合并大表打分）</button>
      <button class="wf-tab" data-wf="wf-mreport" onclick="switchWf('wf-mreport')">纯月报（顶栏直达不进待办 + Univer 协同）</button>
    </div>

    <div class="wf-panel active" id="wf-weekly">
      <strong>适用类别：</strong>周月会部署任务、月度目标任务、领导指示批示任务、专项任务（默认进入标准确认，报结已完成终审直接归档，取消四档打分弹窗）。
      <div class="flow-steps">
        <div class="flow-step"><span class="step-tag">第 1 步 · 专责立项</span><h4>纪要/批示即传即析或新建</h4><p>支持本地或资料库上传 Word/PDF/OFD/扫描件拆单，可「暂存核对」进专责独占立项派单；配合部门纯只读零流转。</p></div>
        <div class="flow-step"><span class="step-tag">第 2 步 · 部门指派</span><h4>负责人指派或错派退转</h4><p>部门负责人在部门工作台指派具体执行人（错派一键退回专责或转发他部门）；执行人休假可一键「代办」。</p></div>
        <div class="flow-step"><span class="step-tag">第 3 步 · 标准确认</span><h4>量化标准 + 隐式子节点</h4><p>执行人填报完成标准、时限与周期（后台静默解析标准中的时间子节点入日历）→ 部门负责人 →（牵头 →）下达领导终审生效。</p></div>
        <div class="flow-step"><span class="step-tag">第 4 步 · 常态推进</span><h4>5% 步进填报与过程督导</h4><p>随时填报、引用关联任务参考、在途「撤回重填」、「申请变更」无损草稿；领导专属「下达要求」，专责独有「发起考核」。</p></div>
        <div class="flow-step"><span class="step-tag">第 5 步 · 直接归档</span><h4>已完成终审自动归档</h4><p>执行人提报「已完成」并经部门与领导审结后直接办结归档，同时自动更新月报附表 2 与驾驶舱统计。</p></div>
      </div>
    </div>

    <div class="wf-panel" id="wf-annual">
      <strong>适用类别：</strong>年度目标任务、“1388”“235”落地举措（跳过标准确认直达常态推进、默认按季免刷屏，靠专责「发起填报」与年末 17 列打分大表闭环）。
      <div class="flow-steps">
        <div class="flow-step"><span class="step-tag">第 1 步 · 批量导入</span><h4>年度分解表多级列头导入</h4><p>自动继承 Ⅰ/Ⅱ 级分类与既有进展，动态展开「各部门/各中心」通配责任单位，弹性解析「2026年6月」为月末日。</p></div>
        <div class="flow-step"><span class="step-tag">第 2 步 · 直达推进</span><h4>跳过标准确认 · 默认按季</h4><p>发布瞬间即处于「常态推进」态，默认按季反馈，平时不触发周度高频催报，避免年度大单淹没日常周月会看板。</p></div>
        <div class="flow-step"><span class="step-tag">第 3 步 · 柔性推进</span><h4>专责常驻勾选「发起填报」</h4><p>季度/半年度摸底时，专责在全景台账勾选年度任务点击「发起填报（N）」，即时推送填报单至各主办执行人待办。</p></div>
        <div class="flow-step"><span class="step-tag">第 4 步 · 线下修订</span><h4>14 列大表 Diff 回导与回滚</h4><p>中期指标调整时，导出锚定不可变 code 的 14 列大表线下批量修订，上传左右 Diff 核对入库，随时支持一键回滚。</p></div>
        <div class="flow-step"><span class="step-tag">第 5 步 · 年末终评</span><h4>17 列年度打分大表统一归档</h4><p>年底导出含评分 3 列的 17 列打分表线下评定等第与评语，上传 Diff 确认后统一归档并沉淀年度考核结果。</p></div>
      </div>
    </div>

    <div class="wf-panel" id="wf-mreport">
      <strong>设计理念：</strong>彻底取消多余周报、主任审签关、手动催办与审批流，纯「月报」采用「母版发起通知 + 左右分栏协同 + 自动回写台账 + 封期打包」极简闭环。
      <div class="flow-steps">
        <div class="flow-step"><span class="step-tag">第 1 步 · 母版发起</span><h4>专责上传当月 Word 母版</h4><p>专责在月报工作台点击「导入本月模板发起」，系统自动向各承办部门负责人与执行人的「待我处理」推送无审批填写通知。</p></div>
        <div class="flow-step"><span class="step-tag">第 2 步 · 自动归集</span><h4>纯主办双附表自动装配</h4><p>系统按类别自动装入「附表 1 · 年度重点工作开展情况表」与「附表 2 · 本月重点督办及在办例会任务进展表」（隐藏内部编号）。</p></div>
        <div class="flow-step"><span class="step-tag">第 3 步 · 分栏协同</span><h4>左 Univer/表单 + 右 AI 参考</h4><p>左侧多人实时协同或结构化编辑 + Word 版式预览，右侧 AI 辅助参考栏支持一键采纳，点击表1-1/表2-1胶囊直滑任务详情抽屉。</p></div>
        <div class="flow-step"><span class="step-tag">第 4 步 · 静默回写</span><h4>保存即消通知并回写台账</h4><p>部门保存月报后待办通知自动消解，附表非空进展静默回写至督办台账（mreport_sync）；随时可导出本部门标准 Word。</p></div>
        <div class="flow-step"><span class="step-tag">第 5 步 · 封期打包</span><h4>月底关期只读与一键打包</h4><p>专责点击「关闭本期收集」锁定全员只读，一键「打包导出全部门 Word」（.zip）；如需补充可随时重新开启。</p></div>
      </div>
    </div>

    <div class="linkage-grid">
      <div class="linkage-card">
        <div class="link-kicker">交叉联动 ① · 周月 + 年度 → 月报</div>
        <h4>自动归集纯主办双附表（零重复抄录）</h4>
        <p>年度任务自动归入月报「附表 1（年度重点）」，周月会/批示等任务自动归入「附表 2（本月例会进展）」，自动带入最新主办进展，配合部门零混入。</p>
      </div>
      <div class="linkage-card">
        <div class="link-kicker">交叉联动 ② · 月报 → 反向回写周月/年度</div>
        <h4>非空进展静默回写督办台账</h4>
        <p>部门在月报附表更新非空进展并保存时，自动静默回写至对应周月/年度任务台账（留痕 mreport_sync，不触发审批）；空进展绝不覆盖原台账。</p>
      </div>
      <div class="linkage-card amber">
        <div class="link-kicker">交叉联动 ③ · 完成标准 + 到期日 + 上月月报 → 工作日历</div>
        <h4>三源汇聚且按视角严格隔离</h4>
        <p>后台从周月/年度完成标准静默提取的隐式子时间节点、任务到期日与上月月报第二章「本月工作计划」，共同汇入按 view=cockpit|dept|todo 隔离的紧凑日历。</p>
      </div>
      <div class="linkage-card amber">
        <div class="link-kicker">交叉联动 ④ · 周月 + 年度 → 驾驶舱与共享导出</div>
        <h4>环图全量对齐 + 三层树分层 + 共享标绿导出</h4>
        <p>驾驶舱类别环图全量对齐全部任务，三层树抽屉默认展开周月会、折叠年度目标；专责与部门工作台共享复选框勾选「导出台账 ▾」（标准 Excel + 上会通报标绿）。</p>
      </div>
    </div>
  </section>

  <!-- 2. 四角色沉浸演练 -->
  <section id="roles">
    <div class="sec-head">
      <h2>四大标准业务角色实机功能演练</h2>
      <p>点击切换角色标签，直观查看该角色的默认主场、顶栏导航、在三类业务中的核心动作及全部实机高清截图（点击任意截图可全屏放大）。</p>
    </div>
    <div class="role-tabs">{"".join(role_tabs_html)}</div>
    {"".join(role_panels_html)}
  </section>

  <!-- 3. 复合角色叠加验证 -->
  <section id="composite">
    <div class="sec-head">
      <h2>多角色无冲突叠加与平台管理员边界实机验证</h2>
      <p>同一账号勾选多个业务角色自动取并集零冲突；底座平台管理员仅保留「系统管理」初始化兜底，绝不隐式泄漏全景台账或全公司视野。</p>
    </div>
    <div class="shots-grid">{"".join(composite_html)}</div>
  </section>

  <!-- 4. 四角色 x 三类业务权责矩阵 -->
  <section id="matrix">
    <div class="sec-head">
      <h2>四角色 × 三类业务 权责速查总表</h2>
      <p>一表厘清各角色在不同业务类型中的操作权、审批权与专属禁区。</p>
    </div>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th style="width: 34%;">业务类型与核心动作</th>
            <th>督办专责（含系统管理）</th>
            <th>领导（公司 / 分管）</th>
            <th>部门负责人（含部门管理）</th>
            <th>执行人（一线经办）</th>
          </tr>
        </thead>
        <tbody>
          <tr><td><strong>周月任务</strong> · 纪要/批示拆单、手工新建、维护与删除</td><td><span class="tag-excl">独享操作</span></td><td><span class="tag-none">无权限</span></td><td><span class="tag-none">无权限</span></td><td><span class="tag-none">无权限</span></td></tr>
          <tr><td><strong>周月任务</strong> · 派单指派执行人、错派退转、本周一键代办</td><td><span class="tag-ok">维护可调</span></td><td><span class="tag-none">无权限</span></td><td><span class="tag-excl">核心职责</span></td><td><span class="tag-none">无权限</span></td></tr>
          <tr><td><strong>周月任务</strong> · 确认完成标准、5%填报、撤回重填、申请变更</td><td><span class="tag-none">兼任执行人时</span></td><td><span class="tag-none">兼任执行人时</span></td><td><span class="tag-ok">可一键代办</span></td><td><span class="tag-excl">核心职责</span></td></tr>
          <tr><td><strong>周月任务</strong> · 审核标准/进展/变更与报结「已完成」直归档</td><td><span class="tag-none">不替领导批</span></td><td><span class="tag-excl">牵头 / 终审</span></td><td><span class="tag-ok">部门首审</span></td><td><span class="tag-none">无权限</span></td></tr>
          <tr><td><strong>周月任务</strong> · <strong>下达要求</strong>（四方直推 + 下期质检比对）</td><td><span class="tag-none">仅收知晓</span></td><td><span class="tag-excl">领导专属</span></td><td><span class="tag-none">仅收知晓</span></td><td><span class="tag-none">仅收知晓</span></td></tr>
          <tr><td><strong>周月任务</strong> · <strong>发起考核</strong>（正向激励 / 负向问责 + 必填佐证）</td><td><span class="tag-excl">专责独有</span></td><td><span class="tag-ok">审批归档</span></td><td><span class="tag-none">无权限</span></td><td><span class="tag-none">无权限</span></td></tr>
          <tr><td><strong>年度任务</strong> · 分解表通配导入、常驻勾选「发起填报」</td><td><span class="tag-excl">独享操作</span></td><td><span class="tag-none">无权限</span></td><td><span class="tag-none">无权限</span></td><td><span class="tag-none">无权限</span></td></tr>
          <tr><td><strong>年度任务</strong> · 14 列修订 / 17 列终评打分 Diff 回导与回滚</td><td><span class="tag-excl">独享操作</span></td><td><span class="tag-ok">查阅结果</span></td><td><span class="tag-ok">查阅 / 代办</span></td><td><span class="tag-ok">按推送填报</span></td></tr>
          <tr><td><strong>月报</strong> · 上传 Word 母版发起通知、关闭收集、打包全部门 Word</td><td><span class="tag-excl">独享操作</span></td><td><span class="tag-none">纯领导隐藏</span></td><td><span class="tag-none">无权限</span></td><td><span class="tag-none">无权限</span></td></tr>
          <tr><td><strong>月报</strong> · 左右分栏协同编辑、AI 参考采纳、静默回写与导出 Word</td><td><span class="tag-ok">全公司可编</span></td><td><span class="tag-none">兼部门负责人时</span></td><td><span class="tag-ok">本部门协同</span></td><td><span class="tag-ok">本部门协同</span></td></tr>
          <tr><td><strong>公共能力</strong> · 勾选「导出台账 ▾」/ 工作日历 / 督办助手</td><td><span class="tag-ok">全公司 + 驾驶舱</span></td><td><span class="tag-ok">驾驶舱 + 问数</span></td><td><span class="tag-ok">本部门 + 问数</span></td><td><span class="tag-ok">个人日历 + 指南</span></td></tr>
          <tr><td><strong>系统管理</strong> · 类别矩阵、一二三级词库、成员 4 角色与部门简称</td><td><span class="tag-excl">完整权限</span></td><td><span class="tag-none">无权限</span></td><td><span class="tag-none">无权限</span></td><td><span class="tag-none">无权限</span></td></tr>
        </tbody>
      </table>
    </div>
  </section>

  <!-- 5. 高频 FAQ -->
  <section id="faq">
    <div class="sec-head">
      <h2>高频操作问答（FAQ 10 问）</h2>
      <p>与系统右上角在线「督办助手」知识库同源，点击任意问题展开标准处置路径。</p>
    </div>
    <div class="faq-list">{"".join(faq_html)}</div>
  </section>

  <footer>
    重点工作督办（dsh-web-supervision @ v2.5.17 · 青衡 2.0） · 单文件离线交互式演示手册 · 由 tools/build_demo_html.py 自动同源构建
  </footer>
</main>

<!-- 全屏图片灯箱 -->
<div class="lightbox" id="lightbox" onclick="if(event.target===this) closeLightbox()">
  <div class="lb-bar">
    <div class="lb-title" id="lbTitle"></div>
    <div class="lb-controls">
      <button class="lb-btn" onclick="stepLightbox(-1)">上一张 (←)</button>
      <button class="lb-btn" onclick="stepLightbox(1)">下一张 (→)</button>
      <button class="lb-btn" onclick="closeLightbox()">关闭 (Esc)</button>
    </div>
  </div>
  <div class="lb-img-box"><img id="lbImg" src="" alt="" /></div>
  <div class="lb-desc" id="lbDesc"></div>
</div>

<script>
const GALLERY = {gallery_json};
let lbIdx = 0;

function switchRole(id) {{
  document.querySelectorAll('.role-tab').forEach(b => b.classList.toggle('active', b.dataset.role === id));
  document.querySelectorAll('.role-panel').forEach(p => p.classList.toggle('active', p.id === 'panel-' + id));
}}

function switchWf(id) {{
  document.querySelectorAll('.wf-tab').forEach(b => b.classList.toggle('active', b.dataset.wf === id));
  document.querySelectorAll('.wf-panel').forEach(p => p.classList.toggle('active', p.id === id));
}}

function toggleTheme() {{
  const root = document.documentElement;
  const next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
  root.setAttribute('data-theme', next);
  document.getElementById('themeBtn').textContent = next === 'dark' ? '切换浅色' : '切换深色';
}}

function renderLightbox() {{
  const item = GALLERY[lbIdx];
  if (!item) return;
  document.getElementById('lbImg').src = item.src;
  document.getElementById('lbTitle').textContent = `[${{lbIdx + 1}} / ${{GALLERY.length}}] ` + item.title;
  document.getElementById('lbDesc').textContent = item.desc;
}}

function openLightbox(idx) {{
  lbIdx = idx;
  renderLightbox();
  document.getElementById('lightbox').classList.add('open');
  document.body.style.overflow = 'hidden';
}}

function closeLightbox() {{
  document.getElementById('lightbox').classList.remove('open');
  document.body.style.overflow = '';
}}

function stepLightbox(delta) {{
  lbIdx = (lbIdx + delta + GALLERY.length) % GALLERY.length;
  renderLightbox();
}}

document.addEventListener('keydown', (e) => {{
  const lb = document.getElementById('lightbox');
  if (!lb.classList.contains('open')) return;
  if (e.key === 'Escape') closeLightbox();
  else if (e.key === 'ArrowLeft') stepLightbox(-1);
  else if (e.key === 'ArrowRight') stepLightbox(1);
}});
</script>
</body>
</html>
"""


def main():
    content = build_html()
    OUT_HTML.parent.mkdir(parents=True, exist_ok=True)
    OUT_HTML.write_text(content, encoding="utf-8")
    size_kb = OUT_HTML.stat().st_size // 1024
    print(f"[build_demo_html] OK: {OUT_HTML.name} ({size_kb} KB, 100% offline self-contained)")


if __name__ == "__main__":
    main()
