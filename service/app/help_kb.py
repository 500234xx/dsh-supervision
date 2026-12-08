"""智慧督办场景自闭环「督办助手」图文帮助知识库（与平台底座物理隔离，严守 Fail-Loud 铁律）。

提供 3 个受督办组织范围准入保护（范围外账号严格 403）的接口：
1. GET  /api/supervision/help/assets/{filename} — 严格校验 ^[a-z0-9_-]+\\.png$ 返回实机界面截图；
2. GET  /api/supervision/help/docs              — 返回 4 类角色一页纸速查卡与 10 条高频排障 FAQ；
3. POST /api/supervision/help/qa                — 浏览器同源守卫 + 关键词相关性检索 + 模型网关图文问答 + 图片白名单清洗。
"""

import asyncio
import json
import re
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse, Response

from app.auth_org import _require_browser, _require_user
from app.db import SERVICE_PATH
from app.llm import LLMServiceError, call_gateway_json

HELP_ASSETS_DIR = (Path(__file__).resolve().parent / "help_assets").resolve()
HELP_ASSET_URL_PREFIX = f"{SERVICE_PATH}/api/supervision/help/assets"
_ASSET_NAME_RE = re.compile(r"^[a-z0-9_-]+\.png$")
_EMOJI_STRIP_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50\u2705\u2728\u2726✓✕✗★☆]"
)

HELP_PRESET_QUESTIONS: list[str] = [
    "填报提交错了怎么撤回重填？",
    "怎么承接任务并确认完成标准？",
    "周报和月报怎么编辑并导出横版附表？",
    "会议纪要怎么上传自动拆单立项？",
]


def _asset_url(filename: str) -> str:
    return f"{HELP_ASSET_URL_PREFIX}/{filename}"


HELP_ASSETS_CATALOG: list[dict] = [
    {
        "filename": "executor_home.png",
        "caption": "具体执行人「我的督办」单主场：待我办理（周期推送·填后清零）与我的工作台账（多维分类筛选）",
        "roles": ["executor"],
    },
    {
        "filename": "executor_report_drawer.png",
        "caption": "任务详情抽屉：四阶段流转进度条、常态推进填报主卡、智能润色与申请变更入口",
        "roles": ["executor", "dept_head"],
    },
    {
        "filename": "executor_withdraw_card.png",
        "caption": "在途填报流转卡片与一键「撤回重填」按钮（终审完结前可主动撤回修改重提）",
        "roles": ["executor"],
    },
    {
        "filename": "dept_head_home.png",
        "caption": "部门负责人「部门督办工作台」：顶部 4 指标（待我处理、本周已办/应办、全部任务、超期任务）原地驱动本部门任务与按需跳转周月报",
        "roles": ["dept_head"],
    },
    {
        "filename": "mreport_workspace.png",
        "caption": "周月报工作台：周报与月报双周期自动就绪、纯中文期次切换、本部门与有事项部门置顶",
        "roles": ["dept_head", "inspector", "leader"],
    },
    {
        "filename": "mreport_official_header.png",
        "caption": "标准公文周月报编辑器：居中公文抬头、首段实时统计导语保护、四章正文与智能分类汇编",
        "roles": ["dept_head", "inspector"],
    },
    {
        "filename": "mreport_five_col_table.png",
        "caption": "标准五列合并附表：工作任务三列合并、一二级分类纵向合并、临时工作序号分组与导出 Word",
        "roles": ["dept_head", "inspector"],
    },
    {
        "filename": "leader_cockpit_overview.png",
        "caption": "公司领导「指挥驾驶舱」主场：4 格核心指标（待我处理、本周已办/应办、全部任务、超期任务）、部门履约排行与联动快览抽屉",
        "roles": ["leader", "inspector"],
    },
    {
        "filename": "leader_cockpit_drilldown.png",
        "caption": "指挥驾驶舱部门下钻：查看执行人本周应办任务与履约明细并按子集实时联动",
        "roles": ["leader"],
    },
    {
        "filename": "cockpit_smart_qa.png",
        "caption": "台账智能问数：结合当前权限与筛选口径统计答疑，点击 DB-YYYY-NNN 编号直穿任务详情",
        "roles": ["leader", "inspector", "dept_head"],
    },
    {
        "filename": "inspector_ledger_home.png",
        "caption": "督办专责「重点工作督办」：4 阶段流程筛选（含专责独占立项派单草稿）、AI 填报质检诊断条、导入纪要与新建任务入口",
        "roles": ["inspector"],
    },
    {
        "filename": "inspector_auto_import.png",
        "caption": "会议纪要与批示件「即传即析」拆单抽屉：上传自动提取候选事项、映射主配部门并核对发布",
        "roles": ["inspector"],
    },
]

VALID_ASSET_MAP: dict[str, dict] = {
    item["filename"]: {**item, "url": _asset_url(item["filename"])}
    for item in HELP_ASSETS_CATALOG
}


def _pick_images(*filenames: str) -> list[dict]:
    out: list[dict] = []
    for fn in filenames:
        meta = VALID_ASSET_MAP.get(fn)
        if meta:
            out.append(
                {
                    "filename": meta["filename"],
                    "url": meta["url"],
                    "caption": meta["caption"],
                }
            )
    return out


ROLE_CARDS: list[dict] = [
    {
        "id": "executor",
        "short_title": "具体执行人",
        "title": "具体执行人速查卡：确认完成标准与常态随时填报、撤回重填",
        "audience": "各承办部门（主办支线 / 配合支线）一线经办人员",
        "home_view": "我的督办",
        "summary": "进入督办直达「我的督办」极简主场，顶部通过「待我办理 / 我的工作台账」两格统揽全周期事项：立项生效及每周一/每月1日/每季首日自动推入「待我办理」，提交填报或点「本周无进展」后立即清零；「我的工作台账」合并推进中与已办结归档事项并支持多维分类筛选与随时补报。",
        "steps": [
            {
                "step_no": 1,
                "title": "确认完成标准与阶段里程碑（主办）/ 点击「已知晓」与随手记（配合）",
                "detail": "主办支线执行人在「待我办理」拉开新派事项抽屉，填写量化完成标准、中文完成时限与反馈频率（按周 / 按月 / 按季），并可添加结构化「阶段里程碑」（或点击「AI 提取里程碑」智能生成节点），提交后自动关窗送审；配合支线执行人点击「已知晓」即零阻塞销号，平时还可随时免审录入「配合协同随手记」直通本部门周月报配合附表；收到本部门周月报素材征集时，直接在「待我办理」弹窗回传事项进展与下期计划要点。",
            },
            {
                "step_no": 2,
                "title": "5% 步进填报、里程碑勾选、实际完成时间与无进展防躺平熔断",
                "detail": "在「待我办理」或「我的工作台账」点击填报进展：形象进度按每 5% 递增点选，同步勾选已完成阶段里程碑并选填「实际完成时间」（切换为已完成时默认当天日期）；若已当面汇报可勾选「已线下汇报领导」；首次点击「本周无进展」一键免审完成本期，若连续第 2 次无进展或距截止日 3 天内且进度低于 50%，系统自动展开说明框要求填写客观原因并记入预警。",
            },
            {
                "step_no": 3,
                "title": "流转中一键「撤回重填」与退回补正",
                "detail": "填报提交进入签批流转期间，若发现进度数据有误或漏传佐证附件，在终审完结前打开任务详情，点击顶部流转卡片右下角「撤回重填」即可退回编辑态并完整保留原填草稿；若被上级退回，红色退回意见置顶高亮且原草稿自动保留。",
            },
            {
                "step_no": 4,
                "title": "个人工作台账 3 阶段筛选、申请变更无损草稿保留与近30天回查",
                "detail": "切换至「我的工作台账」按「标准确认/变更 | 常态推进 | 销项归档」及「主办 / 配合」分类查阅本人全部事项；主办支线发起「申请变更」自动撤回在途填报单时，系统自动无损快照并在重发新单时恢复原填报文字与已传附件，免除重复录入。",
            },
        ],
        "rules": [
            "周期最低履约口径：按周、按月、按季代表每个自然周（周一至周日）/ 自然月 / 自然季内至少完成 1 次有效提交即算按时履约；月度任务在月末周、季度任务在季末周自动纳入当周应办任务统计，非末周主动提交则动态计入当周。",
            "主办推进与配合极简知晓分离：主办支线走完成标准确认、周期填报与销项评定；配合支线仅由部门指派后执行人点击「已知晓」留痕，不阻断主任务生效与归档。",
            "单支线在途唯一守卫：同一主办支线同一时刻最多保留 1 条处于审批流转中的填报记录；发起「申请变更」时自动撤回在途工单，审结后再按新要求重新派发。",
            "局部退回不连坐：整单四档销项评定时，若某主办支线被评为「未完成」退回整改，其余已评合格及以上支线自动锁定原等第，无需重填。",
        ],
        "images": _pick_images(
            "executor_home.png",
            "executor_report_drawer.png",
            "executor_withdraw_card.png",
        ),
    },
    {
        "id": "dept_head",
        "short_title": "部门负责人",
        "title": "部门负责人速查卡：派单指派/错派退转、质量把关与周月报汇编",
        "audience": "各承办部门负责人、部门督办管理员",
        "home_view": "部门督办工作台",
        "summary": "进入督办直达「部门督办工作台」并可在顶栏一键切换本部门「指挥驾驶舱」，通过顶部 4 格核心指标（待我处理、本周已办/应办、全部任务、超期任务）统管本部门分派、代办补位、退回知晓与审核把关，并通过顶栏「周月报」打开双周期公文汇报（部门管理员除无审批权外拥有完整指派、代办与驾驶舱查看权）。",
        "steps": [
            {
                "step_no": 1,
                "title": "新事项指派执行人、错派退转与「批量移交执行人」（AB 角）",
                "detail": "点击首格「待我处理」指派本部门具体执行人（不确定归口可「退回督办专责」或「转发其他部门」）；遇人员轮岗、休假或 AB 角顶岗时，点击工具栏「批量移交执行人」即可按原执行人与接收人一键无损移交在办支线及在途待填工单。",
            },
            {
                "step_no": 2,
                "title": "审核完成标准与周期进展（提交后自动关窗）",
                "detail": "在任务详情「审核完成标准 / 审核进展填报」卡中核验量化完成标准与阶段进展，附件支持页内免下载预览；系统检出空话套话或滞后时展示黄色质量诊断意见，签批或退回完成后抽屉自动关闭。",
            },
            {
                "step_no": 3,
                "title": "打开周初/月初自动就绪的部门周报与月报（含完成度与状态筛选）",
                "detail": "点击顶栏右侧「周月报」按钮进入汇报工作台；系统每周一自动就绪当周周报、每月 1 日自动就绪当月月报（支持按草稿待编/编写中/已退回/已提交/已合并胶囊筛选并查看「已填 X/Y 项进展」完成度条），本部门记录自动置顶，点击「编写」即可打开公文编辑器。",
            },
            {
                "step_no": 4,
                "title": "征集经办人素材、主任审签把关、拖拽导入线下 Word 与回写台账",
                "detail": "在周月报编辑器点击「征集经办人素材」可一键向本部门经办人派发素材征集待办并「一键采纳已回传素材入稿」；编辑期间支持 1.2 秒防抖静默自动保存与「导入 Word 回填」；部门管理员可点击「呈主任审签」送部门负责人执行「主任签发上报」（或退回修改），上报时自动提醒漏填项并支持同步将附表微调进展回写督办任务台账（留存流转记录并智能提示状态校准）。",
            },
        ],
        "rules": [
            "全量督办防漏报：所有已发布督办事项统一纳入督办台账与驾驶舱统计，且自动汇总进入对应承办部门周报与月报附表。",
            "静默自动保存与乐观锁防覆盖：编辑器自动守护中文输入法零打断静默保存，且多人协同保存与导入 Word 回填时自动校验版本号（version）防并发覆盖。",
            "零任务防占位符守卫：若本部门当期无关联督办事项，智能汇编自动生成如实简明说明，绝不输出方括号模板占位符。",
            "已提交与已合并锁定保护：部门确认提交或经专责合并后进入锁定态防止误改；如需补充修订，可联系督办专责退回重编（已合并部门退回时会自动提醒重新合并总表）。",
        ],
        "images": _pick_images(
            "dept_head_home.png",
            "mreport_workspace.png",
            "mreport_official_header.png",
            "mreport_five_col_table.png",
        ),
    },
    {
        "id": "leader",
        "short_title": "牵头与下达领导",
        "title": "任务下达领导与牵头领导速查卡：分级驾驶舱、把关汇报与下达要求",
        "audience": "任务下达领导（公司领导 / 分管领导）、任务牵头领导（分管领导）",
        "home_view": "指挥驾驶舱",
        "summary": "实行扁平「任务下达领导 — 牵头领导（可选）」两级自适应流转与严格「本人下达 ∪ 本人牵头」视野隔离：所有领导平等仅查看本人下达或本人牵头的任务，部门中心分管配置仅用于立项/导入时自动建议牵头领导；无牵头领导的支线直接由任务下达领导一级审批终结。",
        "steps": [
            {
                "step_no": 1,
                "title": "严格按任务隔离视野、可授全公司只读监督与多选批量处理",
                "detail": "所有领导默认仅查看本人作为任务下达领导或牵头领导的任务（若在组织与权限中获授「全公司只读监督视野」，可在驾驶舱顶栏切换「我的分管与下达 | 全公司总览（只读）」免介入审批宏观巡检全盘）；顶部收敛为 4 格核心指标，点击「待我处理」可多选勾选常规审批、最新要求知晓、配合待知晓等事项后一键「批量处理（N）」。",
            },
            {
                "step_no": 2,
                "title": "部门中心排行、任务级本周应办下钻与近30天归档默认视图",
                "detail": "排行面板默认展示「按部门中心」主办履约统计（无牵头领导的事项在按牵头领导视角下自动归并至任务下达领导名下）；点击「下钻 ›」查看执行人本周应办任务；点击「全部任务」默认显示所有在办任务与近 30 天完结归档任务，并支持完结日期区间筛选。",
            },
            {
                "step_no": 3,
                "title": "一/两级自适应审批、多支线紧凑矩阵汇总专报与四方直达要求",
                "detail": "支线设有牵头领导时正常推进审至牵头领导即结、异常/变更/销项呈任务下达领导（5 个及以上承办支线的任务默认展示「紧凑矩阵 | 详情卡片」视图，支持牵头领导「一键汇总各支线进展呈报下达领导」）；未设牵头领导的支线全部直接呈送任务下达领导一级审结。点击「下达要求」同步直达牵头领导、部门负责人、具体执行人与督办专责四方待办。",
            },
            {
                "step_no": 4,
                "title": "主办支线结项把关评定与台账智能问数",
                "detail": "任务全部主办支线完成后，设有牵头领导时先由牵头领导签署完结汇报意见，再由任务下达领导进行「优秀 / 良好 / 合格 / 未完成」四档销项评定；未设牵头领导的支线直接由任务下达领导终审评定（配合支线「已知晓」即止不阻塞销项）。点击顶栏「督办助手 → 台账智能问数」可在本人权限范围内多轮追问并直穿详情。",
            },
        ],
        "rules": [
            "唯一单号去重与角色权责周履约口径：驾驶舱严格按唯一任务去重计数，督办专责驾驶舱始终全盘可见全部已发布任务；任务下达领导「本周已办 / 应办」严格收敛为须本人把关的 6 类事项（含标准终审、无牵头单级任务、最后周期自动推送、销项终审、延期滞后异常升级及变更/考核/阶段专报），退回事项同步向部门、牵头领导与专责推送退回知晓。",
            "主办推进与配合极简知晓：整单主形象进度、超期红灯、完成标准与销项评定仅按主办支线计算；配合支线仅由部门指派执行人点击「已知晓」留痕，彻底零阻塞。",
            "多领导并排并行会签与同人后置合并：多位领导统一并排纯姓名展示（无序号与箭头）；同一层级配置多位领导时同步推送并行会签（须全部审过才进下一层，任一人退回即退回重提）；同一位领导兼任牵头领导与任务下达领导时系统自动跳过前序节点，仅在最高终审节点合并签批一次。",
            "亮暗双主题无缝跟随：驾驶舱图表与指标面板自动适配平台浅色与深色主题，大屏指挥与日常办公均清晰护眼。",
        ],
        "images": _pick_images(
            "leader_cockpit_overview.png",
            "leader_cockpit_drilldown.png",
            "cockpit_smart_qa.png",
        ),
    },
    {
        "id": "inspector",
        "short_title": "督办专责与管理员",
        "title": "督办专责与管理员速查卡：纪要即传即析、全周期督导与规则配置",
        "audience": "公司督办专责、督办场景管理员与平台管理员",
        "home_view": "重点工作督办 / 组织与权限",
        "summary": "在「重点工作督办」统筹「立项派单（专责独占暂存核对草稿）→ 标准确认/变更 → 常态推进 → 销项归档」全生命周期建单拆单、年度分解表通配导入与上会通报导出、填报质检督导、免审直改纠偏（变更自动撤回在途工单并按新口径重发）、专项考核以及跨部门周月报合并总表/母版套打/期次快照回滚；通过顶栏一键进入全盘指挥驾驶舱巡检、规则配置中心与组织权限治理。",
        "steps": [
            {
                "step_no": 1,
                "title": "会议纪要/批示件「即传即析」、暂存核对入「立项派单」与主配分置",
                "detail": "点击顶栏右侧「导入纪要/台账」，支持本地或从个人资料库载入 .doc / .docx / .pdf / .ofd 纪要（跳过头部主持/出席/请假行不截断，结合章节小标题识别部门）；每条任务先手选必填「任务下达领导 *」，选入主办部门按中心分管领导自动建议可选「牵头领导」（与下达领导重合自动留空），配合部门不配置领导与完成标准。点击「暂存核对」立即关闭导入抽屉并自动存入台账「立项派单」列（仅督办专责可见，点开可续编或「确认发布」）。",
            },
            {
                "step_no": 2,
                "title": "年度分解表多级继承、通配拆单、原地回导与弹性时间窗「导出上会通报台账」",
                "detail": "上传年度重点工作分解表或基层 Excel 台账时，自动识别多级列头及留空分组向下继承，动态展开「各部门」「各中心」「各部门、各中心」通配责任单位；列表工具栏提供「导出 Excel」离线原地回导与「导出上会通报台账」（支持切换近 7 天 / 自然本周 / 指定日期以来标绿时间窗，自动生成总体情况导语、推进中60%合并列与淡绿底高亮）。",
            },
            {
                "step_no": 3,
                "title": "4 阶段监管、里程碑与无进展熔断预警、无损草稿「维护任务」与专项考核",
                "detail": "通过顶部 4 阶段与超期筛选台账，点击「需要关注」集中处置 AI 质检异常、阶段里程碑滞后与连续/临期无进展熔断预警；「维护任务」调整主办核心参数自动撤回在途工单时无损保留并恢复原填报草稿与附件。",
            },
            {
                "step_no": 4,
                "title": "截稿倒计时催办、跨期计划兑现核查、《公司级综合总报告》统稿与母版配置",
                "detail": "在「周月报」可配置例会实绩统计起止日与截稿时间（显示倒计时条并一键「复制催办通报词」）；打开「合并预览与总表」可按【部门简称】合并回写台账、查看「跨期计划兑现核查」及使用「公司级总报告统稿」AI 提炼四章正文并导出《公司级综合总报告.docx》，支持「快照历史」一键回滚与公文 .docx 母版防幻觉识别套打。",
            },
        ],
        "rules": [
            "双轨编号终身不断链：界面统一外显人类易读编号（如 DB-2026-001），底层绑定终身不可变 12 位唯一任务编号；改标题、换部门或 Excel 往返重导均保持历次填报、批示与关联关系不断链。",
            "全任务统一闭环流程：系统不设后台跳步开关；针对简单或紧急事项，专责可通过精简类别角色开关或在立项时直接预填具体执行人，使支线自然直入「待确认完成标准」。",
            "高危删除双重防误删：误建任务可从详情抽屉右上角「删除任务」或列表批量删除发起并二次确认方可永久清理。",
            "纯人员内部归口与授权名录单入口同步：仅从底座 /ops 同步获授督办权限的在用实名账号（orgs=[] 亦 100% 正常运行），支持按人编辑部门中心归口、分管部门范围与督办角色或下载 4 列标准 Excel 模板批量导入，未分配归口的自动归入「待分配归口」。",
        ],
        "images": _pick_images(
            "inspector_ledger_home.png",
            "inspector_auto_import.png",
            "mreport_workspace.png",
        ),
    },
]

VALID_CARD_IDS: set[str] = {c["id"] for c in ROLE_CARDS}

FAQ_ITEMS: list[dict] = [
    {
        "id": "faq-01",
        "question": "进展填报刚提交完，发现进度百分比填错或漏传了佐证附件，怎么撤回重填？",
        "answer": "在本轮填报尚未完成最终节点签批前（处于签批流转中），具体执行人打开该任务详情抽屉，在顶部「本期填报正在签批流转中」卡片右下角直接点击「撤回重填」，填报单即刻退回可编辑状态，且原先填写的进展文字、进度百分比与已传附件均完整保留，修改补充后重新提交即可。",
        "roles": ["executor"],
        "images": _pick_images("executor_withdraw_card.png"),
    },
    {
        "id": "faq-02",
        "question": "周二刚立项签批生效的任务需要等固定日才能填报吗？点击「本周无进展」为什么有时要求填原因？",
        "answer": "不需要等待固定日期，立项生效当刻即开放常态随时填报并推入「待我办理」。首次点击「本周无进展」可直接一键免审完成本期；但当同一支线连续第 2 次及以上点击无进展，或距截止日仅剩 3 天内（含超期）且进度仍低于 50% 时，系统会自动触发防躺平熔断，要求如实填写不少于 5 字的客观原因并纳入重点关注预警。",
        "roles": ["executor", "dept_head", "inspector"],
        "images": _pick_images("executor_report_drawer.png"),
    },
    {
        "id": "faq-03",
        "question": "页面显示的 DB-2026-001 编号与导出 Excel 首列的 12 位任务编号有什么区别？上会通报台账能按近 7 天标绿吗？",
        "answer": "系统采用双轨编号设计：界面统一外显易读的「展示编号（DB-YYYY-NNN）」，Excel 标准台账首列保留终身不可修改的 12 位「任务编号」支持离线修订原地无损回导；点击列表工具栏「导出上会通报台账」旁的时间窗选择器，可按「近 7 天更新标绿（推荐例会）」「自然本周更新标绿」或「指定日期以来标绿」生成含总体情况统计导语、推进中60%状态进度合并列与淡绿底高亮的标准通报工作簿。",
        "roles": ["inspector", "dept_head", "executor", "leader"],
        "images": _pick_images("inspector_ledger_home.png"),
    },
    {
        "id": "faq-04",
        "question": "多部门合办任务配合部门会阻塞主任务吗？配合部门怎么把协同工作写进本部门周月报？",
        "answer": "配合支线绝对零阻塞主任务生效与销项评定：配合人点击「已知晓」即刻清零待办，无需填写完成标准、无需定期审批；同时配合执行人或本部门管理层可随时在任务详情填写「配合协同随手记」（零审批节点，保存即自动带入本部门周月报《配合重点工作开展情况表》）。整单销项评定时若某主办支线评为「未完成」退回整改，其余已达标主办支线同样锁定原等第绝不连坐。",
        "roles": ["executor", "dept_head", "leader", "inspector"],
        "images": _pick_images("leader_cockpit_overview.png"),
    },
    {
        "id": "faq-05",
        "question": "部门周月报怎么一键向经办人征集素材并由主任审签？专责怎么核查跨期计划兑现并导出《公司级综合总报告》？",
        "answer": "周月报每周一/每月 1 日自动就绪。部门管理层点击「编写 → 征集经办人素材」即可向本部门经办人派发待办，经办人回传进展与下期计划后一键采纳入稿，综合员可点「呈主任审签」由部门负责人「主任签发上报」（同时支持 1.2 秒静默保存与拖拽导入线下 Word 回填）；督办专责在「合并预览与总表」抽屉内可一键合并回写台账、切换「跨期计划兑现核查」比对上期计划落实率，并在「公司级总报告统稿」一键 AI 提炼四章正文导出《公司级综合总报告.docx》。",
        "roles": ["dept_head", "inspector", "executor"],
        "images": _pick_images("mreport_workspace.png", "mreport_five_col_table.png"),
    },
    {
        "id": "faq-06",
        "question": "导入年度重点工作分解表含「各部门、各中心」通配责任单位怎么处理，提示「未知外部单位」怎么办？",
        "answer": "导入年度重点工作分解表或会议纪要时，系统原生支持多级列头（「任务名称 → Ⅰ级分类」「分项指标 → Ⅱ级分类」「重点工作任务分解/工作要求 → 任务内容」及留空分组向下继承），并自动将「各部门、各中心」动态展开为全部已启用部门、「各部门」展开为各部室、「各中心」展开为各中心；仅当存在真正不属于当前组织名录的外部未知单位时才会标红拦截，专责在候选行内改选正确内部部门或移除未知标签后即可确认发布。",
        "roles": ["inspector"],
        "images": _pick_images("inspector_auto_import.png"),
    },
    {
        "id": "faq-07",
        "question": "同一位公司领导既担任支线牵头领导又是整单任务下达领导，需要审批两次吗？多位领导顺序怎么调？",
        "answer": "不需要重复审批。系统具备「同人跨级后置合并」机制：同一位领导在审批链中跨级重复出现时，前序节点自动合并跳过，统一留在最后一道最高节点只签批一次。若同一节点选择多位领导，界面并排纯姓名展示并实行并行会签——所有会签领导均审批通过后进入下一环节，任一人退回则退回整改并向部门、牵头领导与督办专责推送退回知晓。",
        "roles": ["leader", "inspector"],
        "images": _pick_images("executor_withdraw_card.png"),
    },
    {
        "id": "faq-08",
        "question": "具体执行人申请顺延完成时限或调整标准时，原先已经填了一半的进展草稿和上传的附件会丢失吗？",
        "answer": "不会丢失。执行人打开在办任务详情点击右上角「申请变更」（或督办专责点击「维护任务」修改核心参数）时，系统会先将当前在途填报单中已填写的进展正文、进度百分比、实际完成时间及已上传佐证附件自动快照保存；待变更签批生效重发新填报单时，原草稿与附件会自动无损恢复，核对后即可直接提交。",
        "roles": ["executor", "dept_head", "leader"],
        "images": _pick_images("executor_report_drawer.png"),
    },
    {
        "id": "faq-09",
        "question": "经办人休假轮岗怎么批量移交任务？流转中途改派部门或误建测试单据怎么处理？",
        "answer": "部门内人员轮岗或休假 AB 角顶岗时，部门负责人或管理员可在「部门督办工作台」直接点击「批量移交执行人」，按原执行人与接收执行人一键无损移交本部门全部或指定在办任务（保留既有标准与在途工单）；跨部门增减或全局纠偏由督办专责在任务详情点击「维护任务」免审直改；清理误建单据可点击详情右上角「删除任务」或列表勾选「批量删除」。",
        "roles": ["inspector", "dept_head"],
        "images": _pick_images("inspector_ledger_home.png"),
    },
    {
        "id": "faq-10",
        "question": "如何为领导开启全公司只读监督视野、开启周月报主任审签关或批量导入成员归口与部门简称？",
        "answer": "人员准入由平台底座（/ops）统一授权；督办管理员进入顶栏「组织与权限」，点击成员行「编辑归口与角色」即可配置部门中心、分管部门范围并勾选授予「全公司只读监督视野」（获授领导可在驾驶舱切换「全公司总览（只读）」免审批巡检全盘）；页面中部可一键开启「周月报启用部门负责人审签关」；同时支持弹窗拖拽导入 4 列标准成员 Excel 模板，以及在底部简称映射表点击「一键带入建议行」自动派生无歧义简称。",
        "roles": ["inspector", "dept_head", "leader", "executor"],
        "images": _pick_images("inspector_ledger_home.png"),
    },
]

GUIDE_SECTIONS: list[dict] = [
    {
        "id": "sec-homes",
        "title": "千人千面五类角色单主场与吸顶工具栏",
        "keywords": ["主场", "导航", "界面", "工作台", "我的督办", "部门督办工作台", "指挥驾驶舱", "重点工作督办", "组织与权限", "顶栏", "主题", "深色", "浅色"],
        "related_cards": ["executor", "dept_head", "leader", "inspector"],
        "images": ["leader_cockpit_overview.png", "dept_head_home.png", "executor_home.png", "inspector_ledger_home.png"],
        "content": (
            "系统取消繁琐的横向多页签跳转，根据当前登录人角色直达唯一专属单主场，点击上方指标或图表元素原地过滤下方明细表（先大后小、所见即所得），点击任务行滑出右侧详情抽屉：\n"
            "1. 公司与分管领导直达「指挥驾驶舱」（严格仅看本人下达或牵头的任务）；\n"
            "2. 部门负责人与部门管理员直达「部门督办工作台」，并支持顶栏切换本部门视角「指挥驾驶舱」（部门管理员除无审批权外拥有完整指派与代办补位权）；\n"
            "3. 一线具体执行人直达「我的督办」（含「待我办理」周期定时推送清零与「我的工作台账」合并多维筛选）；\n"
            "4. 督办专责直达「重点工作督办」（顶栏支持切换指挥驾驶舱巡检）；\n"
            "5. 纯督办管理员与平台管理员直达「组织与权限」（顶栏支持切换全景台账与驾驶舱巡检）。\n"
            "全局低频与辅助入口统一收纳于吸顶顶栏右侧：周月报、规则配置（专责与管理员）、组织与权限（管理员）、督办助手（全角色开放）。"
        ),
    },
    {
        "id": "sec-codes",
        "title": "双轨任务编号机制（展示编号 DB-YYYY-NNN 与底层唯一任务编号）",
        "keywords": ["编号", "单号", "DB-", "展示编号", "任务编号", "搜索", "穿透", "关联", "回导"],
        "related_cards": ["inspector", "leader"],
        "images": ["inspector_ledger_home.png", "cockpit_smart_qa.png"],
        "content": (
            "每项督办任务在立项瞬间自动生成两套绑定编号：\n"
            "1. 人类易读「展示编号」（格式 DB-YYYY-NNN，如 DB-2026-001）：在列表、详情抽屉、周月报查阅与台账智能问数回答中统一外显，点击智能问数中的 DB-YYYY-NNN 按钮可直接穿透打开对应任务详情；\n"
            "2. 终身不可变 12 位「任务编号」：作为底层唯一关联主键与 Excel 导出首列主键，搜索框同时支持不区分大小写检索 DB-YYYY-NNN 与 12 位编号；无论后续如何修改标题、更换人员或导出 Excel 离线编辑后再回导，历次填报、批示、考核与同源关联均 100% 保持不断链、绝不重复建单。"
        ),
    },
    {
        "id": "sec-create-import",
        "title": "手工新建任务与会议纪要、领导批示件「即传即析」智能拆单",
        "keywords": ["新建任务", "立项", "建单", "会议纪要", "批示", "拆单", "上传", "识别", "即传即析", "Word", "PDF", "OFD", "资料库", "暂存核对", "预填执行人", "并行会签"],
        "related_cards": ["inspector"],
        "images": ["inspector_auto_import.png", "inspector_ledger_home.png"],
        "content": (
            "督办专责在「重点工作督办」顶栏右侧并列使用「导入纪要/台账」与「新建任务」：\n"
            "1. 纪要与批示件即传即析：点击「导入纪要/台账」，选择目标任务类别后可本地上传或点击「从个人资料库选择」载入 .doc/.docx/.pdf/.ofd（扫描件联动视觉 OCR）文件，系统自动跳过纪要头部出席/主持等元数据行并结合章节小标题提取原文事项（100% 保留原文绝不缩写），开头重点条目默认展开、其余子项缩略折叠（外露快速删除按钮），自动匹配一二三级标准分类词库与部门简称；原文未明确记载的交办时间或完成时限严格留空绝不编造；\n"
            "2. 前置手选下达领导与主配分置：新建与导入均前置手选必填「任务下达领导 *」；选入主办部门时按中心分管领导自动建议可选「牵头领导」（若与下达领导重合自动留空，亦可手动清空或调整）；配合部门极简处理免配领导与完成标准；支持按支线直接预填执行人，点击「暂存核对」自动关窗存入专责独占「立项派单」列表。"
        ),
    },
    {
        "id": "sec-excel-roundtrip",
        "title": "年度分解表多级列头继承、各部门/各中心通配拆单、原地回导与上会通报导出",
        "keywords": ["Excel", "台账导入", "分解表", "各部门", "各中心", "导出", "上会通报", "通报台账", "回导", "表格", "未知单位", "外部单位", "合并单元格", "表头", "批量更新"],
        "related_cards": ["inspector"],
        "images": ["inspector_ledger_home.png", "inspector_auto_import.png"],
        "content": (
            "督办专责可通过 Excel 高效批量建单、离线维护台账并导出上会通报：\n"
            "1. 年度分解表多级列头继承与通配责任单位动态展开：上传 .xlsx 时自动跳过顶部合并大标题行，识别「任务名称 → Ⅰ级分类」「分项指标 → Ⅱ级分类」「重点工作任务分解/工作要求 → 任务内容」并对留空分组单元格自动向下继承（同时带入既有进展、推进中60%状态百分比与实际完成时间）；遇到「各部门、各中心」「全体部门」自动展开为全部启用部门，「各部门」展开为各部室，「各中心」展开为各中心；\n"
            "2. 未知外部单位硬拦截：若表格中的主协办单位名称无法匹配当前组织名录，系统前后端双重标红硬拦截，专责在候选行内下拉改选合法内部部门或一键移除未知单位标签后确认发布；\n"
            "3. 导出原地幂等回导与上会通报版导出：工具栏「导出 Excel」携带首列唯一「任务编号」支持离线编辑原地无损回导；点击「导出上会通报台账」自动生成首部总体情况统计导语、推进中60%状态进度合并列、实际完成时间列及本周更新事项淡绿底高亮的标准通报工作簿。"
        ),
    },
    {
        "id": "sec-accept-flow",
        "title": "主办自适应承接与阶段里程碑、配合已知晓+免审随手记、AB 角批量移交与多支线矩阵",
        "keywords": ["承接", "指派", "批量移交", "AB角", "里程碑", "阶段节点", "紧凑矩阵", "确认完成标准", "完成标准", "保存", "提交", "退回督办专责", "转发其他部门", "反馈频率", "相似任务", "已知晓", "随手记", "后置合并"],
        "related_cards": ["executor", "dept_head", "leader"],
        "images": ["dept_head_home.png", "executor_report_drawer.png"],
        "content": (
            "单条任务严格区分主办与配合两类职责：\n"
            "1. 部门指派、错派退转与 AB 角批量移交：部门负责人或管理员在「部门督办工作台」指派执行人（支持「退回督办专责」或「转发其他部门」）；轮岗休假时点击工具栏「批量移交执行人」一键无损移交在办支线与在途工单；\n"
            "2. 配合极简「已知晓」+「免审协同随手记」：配合执行人点击「已知晓」即零阻塞销号，平时可随时免审保存「配合协同随手记」（零审批直通本部门周月报配合附表）；\n"
            "3. 主办确认完成标准、阶段里程碑与多支线矩阵：主办执行人填写完成标准、中文完成时限与反馈频率，支持配置结构化「阶段里程碑」（或点「AI 提取里程碑」智能拆解），按一/两级自适应审批链终审生效；5 个及以上承办支线的大单默认展示「紧凑矩阵 | 详情卡片」视图并支持「一键汇总各支线进展呈报下达领导」。"
        ),
    },
    {
        "id": "sec-anytime-report",
        "title": "常态随时填报、里程碑勾选、连续/临期无进展防躺平熔断与智能润色",
        "keywords": ["填报", "推进填报", "随时填报", "进展", "形象进度", "里程碑滞后", "无进展", "熔断", "实际完成时间", "智能润色", "带入上期", "佐证", "附件", "预览", "延期", "同步更新", "已完成"],
        "related_cards": ["executor", "dept_head"],
        "images": ["executor_home.png", "executor_report_drawer.png"],
        "content": (
            "任务整单进入「推进中」后立即开放常态随时填报，彻底取消等待固定日生单封锁：\n"
            "1. 随时填报进展、里程碑勾选、实际完成时间与无进展防躺平熔断：执行人按每 5% 递增点选形象进度、勾选已完成阶段里程碑（节点逾期未完成自动标「里程碑滞后」预警）、选填「实际完成时间」并填写进展；勾选「已线下汇报领导」免空话检测；首次点「本周无进展」一键免审清零，连续第 2 次无进展或距截止日 3 天内且进度低于 50% 自动触发熔断，要求填写客观原因并纳入预警；\n"
            "2. 辅助提效与有向任务关联：支持点击「带入上期填报」或「带入关联任务进展」复用前序文本；可先输入口语化关键数据要点，点击「智能润色」生成规范公文表述并左右对比一键采纳；支持上传 PDF、图片、文本或 Office 佐证材料（审批人可在页内免下载直接预览）；有向关联支持「等于 / 包含 / 被包含」双向互显，其中勾选「同步更新等价任务」仅对「等于」关系一次填报多单同步，「包含 / 被包含」仅带入参考绝不互相覆盖整体状态。"
        ),
    },
    {
        "id": "sec-withdraw",
        "title": "在途填报一键「撤回重填」与退回原稿保留机制",
        "keywords": ["撤回", "撤回重填", "填错了", "提交错了", "修改已提交", "在途", "流转中", "退回", "重填", "草稿保留"],
        "related_cards": ["executor"],
        "images": ["executor_withdraw_card.png", "executor_report_drawer.png"],
        "content": (
            "针对执行人提交填报后发现文字笔误、进度填错或漏传附件的高频场景，系统提供无损撤回与退回保护：\n"
            "1. 流转中主动撤回重填：同一部门支线同一时刻最多存在 1 条处于签批流转中的填报记录。在本轮最后一个审批节点签批完结之前，执行人打开任务详情抽屉，在顶部「本期填报正在签批流转中」卡片右下角点击「撤回重填」按钮，该笔填报即刻撤回至待提交编辑态，原先填写的进展正文、进度百分比与附件全部原样保留，修正后再次点击「提交进展填报」即可重新发起签批；\n"
            "2. 审批退回原稿保留：若部门负责人或牵头领导填写意见退回修改，执行人打开详情时顶部以醒目红色提示框展示退回原因，且下方填报框自动预填上一轮原稿免去重新录入。"
        ),
    },
    {
        "id": "sec-compliance-qc",
        "title": "反馈频率最低履约考核口径与异步智能填报质量检测",
        "keywords": ["反馈频率", "按周", "按月", "按季", "按时反馈率", "未按时反馈", "逾期", "质量检测", "质检", "空话套话", "需要关注"],
        "related_cards": ["executor", "dept_head", "inspector"],
        "images": ["inspector_ledger_home.png", "dept_head_home.png"],
        "content": (
            "1. 周期最低履约考核：主办支线完成标准设定的「按周 / 按月 / 按季」定义每个自然周（周一至周日）、自然月或自然季内至少应完成 1 次有效填报；月度任务在月末周、季度任务在季末周自动纳入驾驶舱与部门工作台「本周应办任务」，若非末周主动提交也实时计入本周应办与已办；同一任务本周所有应办工单（填报审核走完、或点无进展、或标准/变更/指派办结）全部完成时计为任务级「本周已办 +1」；\n"
            "2. 三类填报质量自动诊断：每次提交进展后，后台自动检测三类问题——空话套话（无实质动作与数据）、进展滞后脱节（形象进度滞后或未呼应里程碑）、回避问题（对领导下达的最新要求避而不谈）；命中后推送诊断意见供授权角色核查，不阻塞正常流转。"
        ),
    },
    {
        "id": "sec-completion-score",
        "title": "主办支线先完免催、配合极简知晓与四档销项局部退回不连坐",
        "keywords": ["结项", "归档", "销项", "打分", "四档", "优秀", "良好", "合格", "未完成", "局部退回", "不连坐", "先完免催", "配合", "已知晓", "超期"],
        "related_cards": ["leader", "inspector", "executor"],
        "images": ["leader_cockpit_overview.png", "inspector_ledger_home.png"],
        "content": (
            "1. 先完支线免催与配合极简知晓：主办支线提报「已完成」并经本支线审批链通过后即标记「本部门已结项」，后续自然周期不再生成催报提醒；配合支线由部门指派后点击「已知晓」即移入只读台账，永不阻塞主任务承接生效、推进或销项；\n"
            "2. 四档销项评定与局部退回保护：当整单全部主办支线均完成结项后，自动汇总至最高审批角色进行四档销项打分（优秀 / 良好 / 合格 / 未完成）。全部合格及以上则整单正式「已归档」；若将个别未达标主办支线评为「未完成」并退回整改，仅该支线恢复在办，其余已达标部门保留原锁定等第绝不连累重填；\n"
            "3. 整单进度与超期合并公式：整单主形象进度与主完成时限按主办支线合并计算（均值与最晚截止日），任一未完结主办支线超期则整单标红「超期」并点名部门。"
        ),
    },
    {
        "id": "sec-dynamic-control",
        "title": "过程动态管控：变更撤回重发、专责直改、四方最新要求与批量处理",
        "keywords": ["申请变更", "任务变更", "延期申请", "维护任务", "直改", "换人", "加减部门", "删除任务", "批量删除", "下达要求", "最新要求", "批量处理", "发起考核", "专项考核"],
        "related_cards": ["executor", "leader", "inspector"],
        "images": ["executor_report_drawer.png", "leader_cockpit_drilldown.png", "inspector_ledger_home.png"],
        "content": (
            "任务详情抽屉头部直接外露高频过程管控按钮，权责清晰：\n"
            "1. 主办执行人「申请变更」（自动撤回重发）：可对本支线完成标准、完成时限、反馈频率发起变更申请并上传说明函件；提交瞬间自动撤回在途填报/审批单，审批通过或退回后按最新标准重新生成本周期填报；\n"
            "2. 督办专责「维护任务」（免审直改与显眼删除）：专责可随时直接修改任务字段、主配部门及各级人员，改动核心参数时自动撤回并重发在途填报单；详情右上角直接外露红色「删除任务」，台账列表支持多选批量删除；\n"
            "3. 领导「下达要求」（四方直推）与「待我处理」批量处理：领导点击「下达要求」同步推送至牵头领导、部门负责人、具体执行人与督办专责四方待办；驾驶舱与待办抽屉「待我处理」支持复选框多选后点击「批量处理（N）」一键完成审批与要求/配合知晓；\n"
            "4. 督办专责「发起考核」：随时对任意任务发起正向表扬或负向问责考核，上传考核佐证文件经牵头领导（若有）与任务下达领导审定后归档留存。"
        ),
    },
    {
        "id": "sec-mreport",
        "title": "双周期周月报、经办人素材征集、主任审签、母版套打、跨期兑现核查与公司级综合总报告",
        "keywords": ["周报", "月报", "周月报", "征集", "素材", "审签", "待主任签发", "倒计时", "催办通报词", "兑现核查", "综合总报告", "总报告", "智能分类汇编", "导入 Word", "母版", "套打", "合并总表", "快照", "回滚"],
        "related_cards": ["dept_head", "inspector", "leader", "executor"],
        "images": ["mreport_workspace.png", "mreport_official_header.png", "mreport_five_col_table.png"],
        "content": (
            "1. 双周期自动就绪、7 态筛选、例会统计窗与截稿倒计时催办：支持切换「月报 | 周报」与 7 态胶囊筛选（含「待主任签发」「已合并」）；专责可配置例会实绩统计起止日与截稿时间（显示倒计时条并支持一键「复制催办通报词」）；\n"
            "2. 部门内经办人素材征集、主任审签关、1.2s 静默保存与拖拽导入 Word：编辑器点击「征集经办人素材」一键向本部门经办人派发待办并「一键采纳已回传素材入稿」；支持「导入 Word 回填」与「呈主任审签 / 主任签发上报」，提交回写台账时自动留存流转记录并提示已办结状态校准；\n"
            "3. 30 磅行距四级公文字体、母版高保真套打与横版五列合并附表：内置与 .docx 母版套打均遵循固定值 30 磅行距与黑体/楷体/仿宋四级公文字体，原位保留页眉页脚与奇偶页码；\n"
            "4. 跨部门合并总表、跨期计划兑现核查、《公司级综合总报告.docx》统稿与快照回滚（专责）：「合并预览与总表」抽屉内设三大页签——合并总表（按【部门简称】聚合并导出多表 .xlsx 与全部门 Word .zip）、跨期计划兑现核查（比对上期计划要点兑现率）、公司级总报告统稿（AI 提炼全公司四章正文并导出《公司级综合总报告.docx》），同时提供「快照历史」一键回滚。"
        ),
    },
    {
        "id": "sec-config-org",
        "title": "规则配置中心（公文 Word 母版）与组织权限（只读监督视野、主任审签开关与简称映射）",
        "keywords": ["规则配置", "配置", "任务类别", "周月报归集分组", "分类词库", "报告模板", "Word母版", "组织与权限", "全公司只读", "全局只读监督", "审签关", "部门简称", "403", "授权"],
        "related_cards": ["inspector", "leader"],
        "images": ["inspector_ledger_home.png", "mreport_workspace.png"],
        "content": (
            "1. 规则配置中心（督办专责与管理员点击顶栏「规则配置」进入，全部采用结构化表格编辑与 ? 帮助气泡提示）：\n"
            "   - 任务类别管理：预置 5 大类别并支持「新建任务类别」，勾选启用内置字段与审批角色、通过结构化表格配置自定义扩展字段与下拉候选项、设置「周月报归集分组（年度重点目标表 / 例会与批示临时工作）」、默认反馈频率及驾驶舱环图统计开关；\n"
            "   - 一二三级标准分类词库：支持在线增删改查一、二、三级标准分类词条（三级分类仅对督办专责显示）、下载标准 Excel 模板及批量上传导入词库；\n"
            "   - 报告模板管理：分别以结构化章节表与列头表维护周报和月报双套公文模板，弹窗内置拖拽上传区支持上传公文 .docx 母版自动规则嗅探或点击「AI 智能识别章节与锚点」（严格 Fail-Loud 与原文逐字防幻觉校验），导出时原位保留母版页眉页脚样式。\n"
            "2. 组织与权限管理（管理员点击顶栏「组织与权限」进入）：仅从底座 /ops 同步已获授权在用实名账号，支持按人编辑部门中心（浮层联想）、多选分管部门中心、勾选授予「全公司只读监督视野」（驾驶舱可切换全公司只读总览），支持一键开启「周月报启用部门负责人审签关」、拖拽弹窗导入 4 列标准成员 Excel 模板、配置质量诊断可见范围及「部门简称与报表短名映射」结构化数据表（支持「一键带入建议行」）。"
        ),
    },
]


def _extract_query_terms(text_in: str) -> list[str]:
    clean = re.sub(r"[^\w\u4e00-\u9fff-]+", " ", text_in.lower())
    tokens: list[str] = []
    for word in clean.split():
        if len(word) >= 2:
            tokens.append(word)
        cjk_seq = "".join(ch for ch in word if "\u4e00" <= ch <= "\u9fff")
        if len(cjk_seq) >= 2:
            for i in range(len(cjk_seq) - 1):
                tokens.append(cjk_seq[i : i + 2])
        if len(cjk_seq) >= 3:
            for i in range(len(cjk_seq) - 2):
                tokens.append(cjk_seq[i : i + 3])
    return list(dict.fromkeys(tokens))


def rank_help_sections(question: str, history: list[dict] | None = None) -> tuple[list[dict], list[dict]]:
    """对全量功能指南章节与高频 FAQ 做关键词与词组相关性排序，优先返回最匹配知识块（保底覆盖核心章节）。"""
    q_low = question.lower()
    hist_text = " ".join(str(h.get("q") or "") for h in (history or [])[-2:])
    q_terms = _extract_query_terms(question)
    hist_terms = _extract_query_terms(hist_text) if hist_text else []

    scored_secs: list[tuple[float, int, dict]] = []
    for idx, sec in enumerate(GUIDE_SECTIONS):
        score = 0.0
        title_low = sec["title"].lower()
        body_low = sec["content"].lower()
        for kw in sec["keywords"]:
            kw_low = kw.lower()
            if kw_low in q_low:
                score += 8.0 + len(kw_low)
            elif hist_text and kw_low in hist_text.lower():
                score += 2.5
        for term in q_terms:
            if term in title_low:
                score += 3.5
            if term in body_low:
                score += 1.2
        for term in hist_terms:
            if term in title_low:
                score += 0.8
        scored_secs.append((score, -idx, sec))

    scored_secs.sort(reverse=True)
    matched = [s for sc, _, s in scored_secs if sc > 0][:6]
    if len(matched) < 4:
        seen = {s["id"] for s in matched}
        for _, _, s in scored_secs:
            if s["id"] not in seen:
                matched.append(s)
                seen.add(s["id"])
            if len(matched) >= 5:
                break

    scored_faqs: list[tuple[float, int, dict]] = []
    for idx, fq in enumerate(FAQ_ITEMS):
        f_score = 0.0
        fq_text = (fq["question"] + " " + fq["answer"]).lower()
        for term in q_terms:
            if term in fq["question"].lower():
                f_score += 3.0
            elif term in fq_text:
                f_score += 1.0
        scored_faqs.append((f_score, -idx, fq))
    scored_faqs.sort(reverse=True)
    top_faqs = [fq for sc, _, fq in scored_faqs if sc > 0][:4]

    return matched, top_faqs


_MD_IMG_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")


def sanitize_help_markdown(raw_answer: str) -> str:
    """对模型输出的 Markdown 做严格图片白名单校验与净化：
    - 仅放行指向本仓 HELP_ASSETS_CATALOG 内真实存在 PNG 的同源图片链接，统一规范化为 /services/supervision/api/supervision/help/assets/<name>.png；
    - 任何外部域名（http/https///）、路径穿越（..）或模型臆造的不存在文件名一律彻底剔除；
    - 剥离残留 Emoji 符号以符合青衡设计系统规范。
    """
    cleaned = _EMOJI_STRIP_RE.sub("", str(raw_answer or "")).strip()

    def _replace_img(match: re.Match) -> str:
        alt = match.group(1).strip()
        raw_target = match.group(2).strip()
        url_part = raw_target.split()[0].strip("'\"") if raw_target else ""
        if not url_part:
            return ""
        low = url_part.lower()
        if (
            low.startswith(("http://", "https://", "//", "data:", "javascript:"))
            or ".." in url_part
            or "\\" in url_part
        ):
            return ""
        clean_path = url_part.split("?", 1)[0].split("#", 1)[0].strip()
        allowed_prefixes = (
            f"{HELP_ASSET_URL_PREFIX}/",
            "/api/supervision/help/assets/",
            "help/assets/",
            "assets/",
        )
        fname = ""
        for pfx in allowed_prefixes:
            if clean_path.startswith(pfx):
                fname = clean_path[len(pfx) :]
                break
        if not fname and "/" not in clean_path:
            fname = clean_path
        if not fname or not _ASSET_NAME_RE.fullmatch(fname) or fname not in VALID_ASSET_MAP:
            return ""
        meta = VALID_ASSET_MAP[fname]
        final_alt = alt or meta["caption"]
        return f"![{final_alt}]({meta['url']})"

    out = _MD_IMG_RE.sub(_replace_img, cleaned)
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    return out


def sup_help_asset(filename: str, request: Request):
    """GET /api/supervision/help/assets/{filename}：督办组织准入保护 + 严格正则防路径穿越，返回 PNG 实机截图。"""
    _, err = _require_user(request)
    if err:
        return err
    raw_name = str(filename or "").strip()
    if not _ASSET_NAME_RE.fullmatch(raw_name):
        return JSONResponse({"error": "非法的帮助配图文件名"}, status_code=400)
    target = (HELP_ASSETS_DIR / raw_name).resolve()
    if target.parent != HELP_ASSETS_DIR or not target.is_file():
        return JSONResponse({"error": "帮助配图不存在"}, status_code=404)
    return Response(
        target.read_bytes(),
        media_type="image/png",
        headers={
            "Cache-Control": "private, max-age=3600",
            "X-Content-Type-Options": "nosniff",
        },
    )


def sup_help_docs(request: Request):
    """GET /api/supervision/help/docs：返回 4 张分角色一页纸速查卡、10 条高频排障 FAQ 与预设问题。"""
    _, err = _require_user(request)
    if err:
        return err
    return {
        "ok": True,
        "asset_prefix": HELP_ASSET_URL_PREFIX,
        "preset_questions": HELP_PRESET_QUESTIONS,
        "cards": ROLE_CARDS,
        "cards_by_role": {c["id"]: c for c in ROLE_CARDS},
        "faq": FAQ_ITEMS,
    }


async def sup_help_qa(request: Request):
    """POST /api/supervision/help/qa：督办功能使用指南图文检索问答（浏览器同源守卫 + Fail-Loud + 图片白名单）。"""
    _, err = _require_browser(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    question = str((body or {}).get("question") or "").strip()
    if not question:
        return JSONResponse({"error": "请输入要咨询的功能操作问题"}, status_code=400)
    question = question[:500]

    raw_history = (
        (body or {}).get("history") if isinstance((body or {}).get("history"), list) else []
    )
    clean_history = [
        {"q": str(h.get("q") or "")[:200], "answer": str(h.get("answer") or "")[:400]}
        for h in raw_history[-4:]
        if isinstance(h, dict) and str(h.get("q") or "").strip()
    ]

    matched_sections, matched_faqs = rank_help_sections(question, clean_history)

    candidate_img_names: list[str] = []
    for sec in matched_sections:
        for fn in sec.get("images") or []:
            if fn in VALID_ASSET_MAP and fn not in candidate_img_names:
                candidate_img_names.append(fn)
    for fq in matched_faqs:
        for im in fq.get("images") or []:
            if im["filename"] in VALID_ASSET_MAP and im["filename"] not in candidate_img_names:
                candidate_img_names.append(im["filename"])
    for item in HELP_ASSETS_CATALOG:
        if item["filename"] not in candidate_img_names:
            candidate_img_names.append(item["filename"])

    available_screenshots = [
        {
            "markdown": f"![{VALID_ASSET_MAP[fn]['caption']}]({VALID_ASSET_MAP[fn]['url']})",
            "url": VALID_ASSET_MAP[fn]["url"],
            "caption": VALID_ASSET_MAP[fn]["caption"],
        }
        for fn in candidate_img_names
    ]

    system_prompt = (
        "你是智能督办系统内置的「督办助手（功能使用指南顾问）」。请严格依据给定的督办功能指南章节、高频 FAQ 与可用实机截图清单回答用户的操作问题：\n"
        "1. 分步清晰指引具体入口、按钮名称与核心业务规则（如生效即开放常态随时填报、阶段里程碑与连续/临期无进展防躺平熔断、流转中撤回重填与变更无损保留草稿附件、配合免审协同随手记、AB 角批量移交执行人、可授全公司只读监督视野、双轨编号 DB-YYYY-NNN、年度分解表通配拆单与弹性标绿时间窗上会通报导出、周月报经办人素材征集/主任审签/母版套打/跨期计划兑现核查/《公司级综合总报告.docx》统稿与快照回滚、四档销项局部退回不连坐等），绝不编造系统中不存在的菜单、开关或按钮；\n"
        "2. 必须从 `available_screenshots` 清单中挑选 1~2 张最匹配的实机截图，以独立行 Markdown 图片语法 `![图题](/services/supervision/api/supervision/help/assets/xxx.png)` 嵌入回答正文中，严禁编造清单之外的图片文件名或外部链接；\n"
        "3. 行文简洁专业，严禁使用任何 Emoji 表情符号，严禁出现 1.1/1.2/2.1 等内部规格编号；\n"
        "4. 严格只返回合法 JSON 对象：\n"
        '{"answer":"分步 Markdown 操作说明（内嵌 1~2 张清单内实机图 ![图题](/services/supervision/api/supervision/help/assets/xxx.png)）","related_cards":["executor","dept_head","leader","inspector 中最相关的 1~2 个角色ID"]}'
    )

    user_payload = {
        "question": question,
        **({"history": clean_history} if clean_history else {}),
        "knowledge_sections": [
            {
                "id": s["id"],
                "title": s["title"],
                "content": s["content"],
                "related_cards": s["related_cards"],
                "recommended_images": [VALID_ASSET_MAP[fn]["url"] for fn in s["images"] if fn in VALID_ASSET_MAP],
            }
            for s in matched_sections
        ],
        "matched_faqs": [
            {"question": f["question"], "answer": f["answer"], "roles": f["roles"]}
            for f in matched_faqs
        ],
        "available_screenshots": available_screenshots,
    }

    try:
        parsed = await asyncio.to_thread(
            call_gateway_json,
            system_prompt,
            json.dumps(user_payload, ensure_ascii=False),
            expect_type=dict,
        )
    except LLMServiceError as exc:
        return JSONResponse(
            {"error": exc.message, "retryable": True}, status_code=exc.status_code
        )

    clean_answer = sanitize_help_markdown(str(parsed.get("answer") or ""))
    if not clean_answer:
        return JSONResponse(
            {"error": "大模型未生成有效操作指南回复，请点击「重试」。", "retryable": True},
            status_code=422,
        )

    raw_cards = (
        parsed.get("related_cards")
        if isinstance(parsed.get("related_cards"), list)
        else []
    )
    related_cards: list[str] = []
    for cid in raw_cards:
        c_str = str(cid or "").strip()
        if c_str in VALID_CARD_IDS and c_str not in related_cards:
            related_cards.append(c_str)
    if not related_cards:
        for sec in matched_sections[:2]:
            for cid in sec.get("related_cards") or []:
                if cid in VALID_CARD_IDS and cid not in related_cards:
                    related_cards.append(cid)
                if len(related_cards) >= 2:
                    break
            if len(related_cards) >= 2:
                break

    return {
        "ok": True,
        "answer": clean_answer,
        "related_cards": related_cards,
        "matched_sections": [s["id"] for s in matched_sections],
    }
