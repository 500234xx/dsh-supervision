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
    "月报怎么左右分栏协同编辑并导出 Word？",
    "如何导出最全字段台账线下修订打分并回导或一键撤回？",
]


def _asset_url(filename: str) -> str:
    return f"{HELP_ASSET_URL_PREFIX}/{filename}"


HELP_ASSETS_CATALOG: list[dict] = [
    {
        "filename": "executor_home.png",
        "caption": "具体执行人「个人工作台」单主场：顶部「本周/全量」切换与 4 格总览（待我处理、已办/应办、超期任务、全部任务）",
        "roles": ["executor"],
    },
    {
        "filename": "executor_report_drawer.png",
        "caption": "任务详情抽屉：四阶段流转进度条、常态推进填报主卡、智能引用关联任务与申请变更入口",
        "roles": ["executor", "dept_head"],
    },
    {
        "filename": "executor_withdraw_card.png",
        "caption": "在途填报流转卡片与一键「撤回重填」按钮（终审完结前可主动撤回修改重提）",
        "roles": ["executor"],
    },
    {
        "filename": "dept_head_home.png",
        "caption": "部门负责人「部门督办工作台」：顶部 4 指标（待我处理、本周已办/应办、全部任务、超期任务）原地驱动本部门任务与按需跳转月报",
        "roles": ["dept_head"],
    },
    {
        "filename": "mreport_workspace.png",
        "caption": "纯月报工作台：专责显式勾选参与部门并可选传母版发起、纯中文期次切换、各参与部门直编与一键打包导出 Word",
        "roles": ["dept_head", "inspector"],
    },
    {
        "filename": "mreport_official_header.png",
        "caption": "宽幅可拖拽月报左右对照工作台：左侧纯文本忠实还原母版正文与双附表 + 右侧逐行 1:1 对应 AI 与历史进展参考栏（仅复制不代填）",
        "roles": ["dept_head", "inspector"],
    },
    {
        "filename": "mreport_five_col_table.png",
        "caption": "月报纯主办双附表（附表 1 年度重点 7 列与附表 2 周月会任务 5 列，序号展示隐藏任务编号）及导出公文 Word",
        "roles": ["dept_head", "inspector"],
    },
    {
        "filename": "leader_cockpit_overview.png",
        "caption": "公司领导极简「领导驾驶舱」：4 格指标（橘色降噪超期）、通讯录顺序部门排行、可选月工作日历与统一三层树形抽屉",
        "roles": ["leader", "inspector"],
    },
    {
        "filename": "leader_cockpit_drilldown.png",
        "caption": "领导驾驶舱部门下钻：查看执行人本周应办任务与履约明细并按子集实时联动",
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
        "audience": "各承办部门一线具体执行人",
        "home_view": "个人工作台",
        "summary": "进入督办直达「个人工作台」极简主场，顶栏直达「工作日历」（支持翻月、自动投影完成标准隐式子时间节点与上月月报本月工作计划）和本部门「月报」；顶部通过「本周（默认）| 全量」切换与统一 4 格总览（待我处理、已办/应办、超期任务、全部任务，默认未归档）统揽周月任务与年度任务的主办事项（会办/配合部门仅作为纯只读元数据展示，零配合待办与线上流转）。",
        "steps": [
            {
                "step_no": 1,
                "title": "确认完成标准（系统后台静默提取隐式子时间节点）",
                "detail": "主办支线执行人在「待我办理」拉开新派事项抽屉，填写量化完成标准、中文完成时限与反馈频率（按周 / 按月 / 按季），无需手工录入里程碑表单——系统在后台静默解析完成标准中的子时间要求并自动推送至工作日历与滞后提醒；提交后自动关窗送审。",
            },
            {
                "step_no": 2,
                "title": "5% 步进填报、关联任务参考卡、实际完成时间与防躺平熔断",
                "detail": "在「待我办理」或「我的工作台账」点击填报进展：形象进度按每 5% 递增点选，可点击「+ 关联任务」并借助右侧「关联任务填报参考」一键「引用此参考」复用文本；状态切至「已完成」经终审通过后常规任务即自动归档；首次点击「本周无进展」免审完成本期，连续第 2 次无进展或距截止日 3 天内且进度低于 50% 自动要求填写客观原因。",
            },
            {
                "step_no": 3,
                "title": "流转中一键「撤回重填」与退回补正",
                "detail": "填报提交进入签批流转期间，若发现进度数据有误或漏传佐证附件，在终审完结前打开任务详情，点击顶部流转卡片右下角「撤回重填」即可退回编辑态并完整保留原填草稿；若被上级退回，琥珀橘提醒意见置顶高亮且原草稿自动保留。",
            },
            {
                "step_no": 4,
                "title": "顶栏「工作日历」翻月排期与本部门「月报」协作",
                "detail": "点击顶栏「工作日历」打开全角色可选月紧凑日历，查看到期节点、完成标准隐式子节点与上月月报的「本月工作计划」；点击顶栏「月报」可直接查看和协同编辑本部门月度汇报，保存进展时静默回写台账。",
            },
        ],
        "rules": [
            "周期最低履约口径：常规任务按周/月/季自然周期考核最低履约；年度目标任务立项即直达常态推进并默认按季，不触发常规周度自动催报，仅在督办专责定向勾选「发起填报」时推入待办。",
            "配合部门纯只读零流转：会办/配合部门（中心）仅作为任务详情与台账中的静态参考字段留存，不产生配合待办、不需点击已知晓、不阻断主办流转与归档。",
            "单支线在途唯一守卫：同一主办支线同一时刻最多保留 1 条处于审批流转中的填报记录；发起「申请变更」时自动无损快照草稿与附件，审结重发后自动恢复。",
            "常规任务已完成直接归档：常规督办任务报结「已完成」经各级审批通过后直接办结归档，取消繁琐四档打分弹窗；年度目标考核统一由专责通过「批量处理」导出最全字段标准表线下打分回导完成。",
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
        "title": "部门负责人速查卡：派单指派/错派退转、质量把关与月报协同",
        "audience": "各承办部门负责人（统一包含部门全部管理能力）",
        "home_view": "部门工作台",
        "summary": "进入督办直达「部门工作台」（支持顶栏切换「个人工作台」），顶栏一键直达本部门「工作日历」与本部门「月报」（兼任领导或专责时自动叠加对应页签零冲突）；通过顶部「本周（默认）| 全量」切换与 4 格总览（待我处理、已办/应办、超期任务、全部任务，支持任务类别筛选与默认未归档）统管本部门周月与年度任务指派、批量审批/知晓、一键「去指派 / 代办」、勾选「导出台账」直下与月报协作。",
        "steps": [
            {
                "step_no": 1,
                "title": "新事项指派执行人、错派退转与应办一键「代办」",
                "detail": "点击首格「待我处理」指派本部门具体执行人（不确定归口可「退回督办专责」或「转发其他部门」）；执行人临时不在或需要部门补位时，在「本周/全量已办·应办」或「全部任务」（含专责发起的年度任务填报单）直接点击「代办」即可替执行人代填进展或确认标准。",
            },
            {
                "step_no": 2,
                "title": "审核完成标准与周期进展、一键「导出台账」供线下汇报",
                "detail": "在任务详情「审核完成标准 / 审核进展填报」卡中核验量化完成标准与阶段进展，常规任务「已完成」终审通过后直接归档；在「全部任务 / 超期任务」表左侧勾选任务（或按类别/归档筛选）后，点击工具栏「导出台账」即可直接下载本部门最全字段 Excel（年度任务自动纵向合并分类单元格）。",
            },
            {
                "step_no": 3,
                "title": "顶栏「月报」直达左右对照无格式纯文本填报（不打扰待办）",
                "detail": "督办专责勾选参与部门并可选上传模板发起本月月报后不会推送冗余待办干扰「待我处理」，本部门负责人与执行人直接点击顶栏「月报」即可进入宽幅左右对照工作台：左侧按母版忠实还原正文章节与附表 1（年度 7 列）/附表 2（周月会 5 列），粘贴自动剥离富文本；右侧按章节与任务逐行 1:1 对齐历史进展与 AI 参考（仅提供「复制」按钮，绝不自动代填）。",
            },
            {
                "step_no": 4,
                "title": "暂存草稿、禁空正式提交并导出标准公文 Word",
                "detail": "未写完可随时点击「暂存草稿」并实时同步填写进度给督办专责；正文与附表全部补齐后点击「提交月报」正式提交并自动回写台账进展；支持随时导出本部门标准公文 Word，专责封期后锁定为只读。",
            },
        ],
        "rules": [
            "全量主办任务防漏报：月报附表严格拆分为「附表1 · 年度重点工作任务（7列）」与「附表2 · 周月会部署任务（5列）」两张纯主办表，去除配合附表与冗余周报。",
            "纯文本防污染与禁空提交守卫：左侧录入与粘贴自动净化为无格式纯文本，提交月报前强制校验正文与附表进展不留空；保存时附带乐观锁版本号防多人覆盖。",
            "零任务防占位符守卫：若本部门当期无关联督办事项，AI 参考自动生成如实简明说明，绝不输出方括号模板占位符。",
            "封期只读保护：督办专责「关闭本期收集」后当期月报自动锁定为只读，如需补充修改可由专责一键重新开启。",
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
        "home_view": "领导驾驶舱",
        "summary": "五面板「领导驾驶舱」（4 格核心指标 + 按通讯录顺序排列的部门/领导履约排行 + 琥珀橘本周未办督导榜 + 任务类别环图 + 近 12 周办结趋势 + 可选月工作日历）与严格「本人下达 ∪ 本人牵头」视野隔离；管理员可按人灵活配置叠加「全景驾驶舱」只读监督视图；纯公司领导顶栏自动隐藏「月报」入口，四大抽屉统一为三层树形高效批处理模板。",
        "steps": [
            {
                "step_no": 1,
                "title": "统一三层树形抽屉与按类别/按部门「一键处理」",
                "detail": "点击「待我处理 / 本周已办·应办 / 全部任务 / 超期任务」滑出统一三层树形抽屉：默认仅展开「周月会部署任务」、其余类别折叠免喧宾夺主；每个类别行配「一键处理所有部门」，每个部门行配「一键处理本部门」，并支持复选框自由勾选底部「批量处理已选（N）」。",
            },
            {
                "step_no": 2,
                "title": "五面板全局巡检：履约排行、琥珀橘督导榜、环图趋势与可选月日历",
                "detail": "中排并列「部门/领导履约排行」与琥珀橘「本周应办 / 未办督导榜」；下排展示「任务类别构成」环图、「近 12 周办结趋势」与支持「< YYYY年M月 >」自由翻月的紧凑「工作日历」（含上月月报「本月工作计划」）；点击任意图表项均滑出统一三层树抽屉。",
            },
            {
                "step_no": 3,
                "title": "专属「下达要求」、审批专责「发起考核」与常规任务直审归档",
                "detail": "任务详情「下达要求」权限严格收窄仅限「任务下达领导」与「牵头领导」使用，要求同步直达各方待办；督办专责发起的专项考核（附佐证材料）同步推送至牵头/下达领导待办审批；常规督办任务报结「已完成」经终审通过后直接归档。",
            },
            {
                "step_no": 4,
                "title": "严格本人视野隔离与台账智能问数",
                "detail": "所有公司与分管领导默认严格仅查看「本人下达 ∪ 本人牵头」相关事项，确保界面清爽聚焦；点击顶栏「督办助手 → 台账智能问数」可在本人视野内多轮追问并点击 DB-YYYY-NNN 直穿任务详情。",
            },
        ],
        "rules": [
            "极简降噪视野：纯公司领导自动隐藏「月报」入口；全界面超期预警改用青衡温和琥珀橘，仅在危险删除二次确认保留红色。",
            "纯主办口径零阻塞：整单主形象进度、超期预警与结项归档严格仅按主办支线计算；会办/配合部门为纯只读信息，不阻塞审批。",
            "多领导并排并行会签与同人后置合并：同一层级配置多位领导时同步并行会签；同一位领导兼任牵头领导与任务下达领导时系统自动跳过前序节点仅审一次。",
            "亮暗双主题无缝跟随：驾驶舱指标、排行与可选月工作日历自动适配平台浅色与深色主题。",
        ],
        "images": _pick_images(
            "leader_cockpit_overview.png",
            "leader_cockpit_drilldown.png",
            "cockpit_smart_qa.png",
        ),
    },
    {
        "id": "inspector",
        "short_title": "督办专责",
        "title": "督办专责速查卡：纪要即传即析、全周期督导、月报统筹与系统管理",
        "audience": "公司督办专责（统一包含全量督办业务与完整「系统管理」权限；底座平台管理员仅保留「系统管理」初始化兜底）",
        "home_view": "重点工作督办（全景台账）",
        "summary": "督办场景统一收敛为 4 大业务角色（督办专责、领导、部门负责人、执行人），督办管理员与督办专责彻底合一：凡配置为「督办专责」即同时拥有全景台账（默认未归档）、全景驾驶舱、纪要/年度分解表导入、一站式「批量处理」（唯一最全字段导出［年度目标自动合并单元格］+ 线下修订打分回导 + 批量发起填报［自定义截止时间与直接撤回］+ 批量设置领导 + 批量软删，全量支持一键撤回）、专责独有「发起考核」、纯「月报」全局管理与完整「系统管理」（支持部门负责人多选或签、按人配置模块化驾驶舱与通讯录排序导入）；底座平台管理员仅保留「系统管理」兜底入口。",
        "steps": [
            {
                "step_no": 1,
                "title": "纪要/台账「即传即析」（含反馈频率、弹性年月日期与多领导智能配对）",
                "detail": "点击顶栏「导入纪要/台账」，支持本地或从个人资料库载入 .doc/.docx/.pdf/.ofd/.xlsx 文件，候选行提供「反馈频率」快捷切换；完成时限支持「2026年6月」自动折算月末日；单部门多位分管领导自动并行绑定零告警，多部门等长时按序 1 对 1 自动配对；年度目标任务发布即直达常态推进并默认按季。",
            },
            {
                "step_no": 2,
                "title": "一站式「批量处理」：统一最全字段导出、修订打分回导与全量撤回",
                "detail": "点击工具栏唯一按钮「批量处理」一站完成：导出当前筛选或勾选的最全字段 19 列 Excel（周月会按时间排、年度目标按任务名称/任务序号/分项指标纵向合并单元格且支持无损回导、混合导出自动拆 Sheet）→ 线下微调/修订/打分 → 上传回导左右 Diff 核对入库；「操作记录与撤回」支持对修订回导、批量发起填报与批量删除一键撤回。",
            },
            {
                "step_no": 3,
                "title": "批量发起填报、免审直改与专责独有「发起考核」",
                "detail": "全景台账勾选任意在办任务点击「发起填报（N）」或进入「批量处理 → 批量发起填报」即可向主办支线推送本期填报待办（年度目标派单立即可见于各部门本周应办，且支持撤回未交填报单）；打开任意任务详情右上角可执行「维护任务」免审直改或专责独有的「发起考核」。",
            },
            {
                "step_no": 4,
                "title": "纯「月报」母版发起/封期打包与「系统管理」",
                "detail": "在「月报」工作台点击「导入本月模板发起」上传当月 Word 母版，各部门从顶栏「月报」直达协同编辑（不推送冗余待办）；月底点击「关闭本期收集」锁定全员只读并一键「打包导出全部门 Word」；类别启停、词库与成员权限收敛于顶栏「系统管理」。",
            },
        ],
        "rules": [
            "双轨编号终身不断链：界面外显易读编号（DB-YYYY-NNN），唯一最全字段导出表首列锚定 12 位不可变任务编号，保障线下修订/打分（含年度合并单元格表）回导精准匹配且绝不断链；月报附表采用连续「序号」展示。",
            "年度任务与周月任务分轨管控：默认仅启用「周月会部署任务」与「年度目标任务」（其余 3 类可在系统管理按需开启）；年度任务直达推进且默认按季，靠「发起填报」柔性推进与统一大表回导终评归档。",
            "全量批量操作快照一键撤回：手工删除保留二次确认防误删，Excel 修订回导、批量发起填报与批量软删均写入操作快照，可随时在「批量处理 → 操作记录与撤回」一键无损撤回。",
            "统一「系统管理」与单入口授权名录：仅从底座 /ops 同步获授督办权限的在用实名账号（orgs=[] 亦正常运行），在「系统管理」内一站维护类别启停、词库、成员归口、多中心分管与部门简称。",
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
        "question": "页面显示的 DB-2026-001 编号与导出 Excel 首列的 12 位任务编号有什么区别？年度目标导出的表格会自动合并单元格吗？",
        "answer": "系统采用双轨编号设计：界面统一外显易读的「展示编号（DB-YYYY-NNN）」，唯一最全字段 19 列导出表首列保留终身不可修改的 12 位「任务编号」支持离线微调/修订原地无损回导；周月会任务导出按时间排序，年度目标任务导出自动按「任务名称 → 任务序号 → 分项指标」归组并纵向合并相同单元格，混合导出自动拆为多个 Sheet；专责通过全景台账「批量处理」导出或回导，部门负责人通过部门工作台「导出台账」直接下载本部门范围。",
        "roles": ["inspector", "dept_head", "executor", "leader"],
        "images": _pick_images("inspector_ledger_home.png"),
    },
    {
        "id": "faq-04",
        "question": "会办/配合部门会有线上待办或阻塞主任务吗？常规任务报结「已完成」还要打四档分吗？",
        "answer": "会办/配合部门（中心）仅作为纯只读参考字段展示在任务详情与台账中，彻底零配合待办、无需点击已知晓，也不参与月报附表或阻塞主任务流转。常规任务填报「已完成」并经部门负责人、牵头领导（若有）及任务下达领导审批通过后即直接办结归档，无需弹出四档打分窗；年度目标考核统一由专责通过「批量处理」导出最全字段标准表线下打分回导完成。",
        "roles": ["executor", "dept_head", "leader", "inspector"],
        "images": _pick_images("leader_cockpit_overview.png"),
    },
    {
        "id": "faq-05",
        "question": "月报怎么左右对照填报并借助右侧 AI 参考？为什么纯公司领导顶栏看不到「月报」？",
        "answer": "「月报」面向所属部门全员与督办专责开放（纯公司领导顶栏自动隐藏以减少干扰）。进入编辑页后采用左右逐行 1:1 对照工作台：左侧忠实还原专责导入的母版正文与两张纯主办附表（附表 1 年度任务 7 列、附表 2 周月会任务 5 列，统一以序号隐藏任务编号），粘贴自动剥离格式防止排版污染；右侧与左侧章节和每一项任务逐行对齐展示历史最新进展及「生成 AI 参考」，仅提供「复制」按钮供核对后按需粘贴、绝不自动代填。未写完可点「暂存草稿」实时上报填写进度，写完补齐所有空白项后点「提交月报」正式提交并同步台账，专责封期后锁定只读并一键打包导出全部门标准公文 Word。",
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
        "question": "经办人休假临时无法填报怎么办？流转中途改派部门、专责发起考核或误建测试单据怎么处理？",
        "answer": "经办人临时休假或需要部门补位时，部门负责人在「部门督办工作台」的「本周已办 / 应办」或「全部任务」中直接点击该事项的「代办」，即可替执行人代填进展或确认标准；跨部门调整或全局纠偏由督办专责在任务详情点击「维护任务」免审直改；督办专责独有详情右上角「发起考核」（正向激励/负向考核 + 必填佐证 → 牵头/下达领导审批归档）；清理误建单据可点击详情右上角「删除任务」或列表勾选「删除（N）」。",
        "roles": ["inspector", "dept_head"],
        "images": _pick_images("inspector_ledger_home.png"),
    },
    {
        "id": "faq-10",
        "question": "如何在一处管理任务类别、分类词库和成员组织权限？怎么使用「批量处理」导出修订并一键撤回？",
        "answer": "原「规则配置」与「组织与权限」已合并为顶栏单一入口「系统管理」，默认启用「周月会部署任务」与「年度目标任务」（其余未上线类别可按需开启），可在同一页面维护分类词库、成员部门中心归口、多中心分管与部门简称。督办专责在全景台账点击「批量处理」抽屉，可一站导出唯一最全字段 19 列大表（年度任务自动合并分类单元格）、线下增改删打分后上传预览左右 Diff 入库、批量发起填报，且修订回导、批量发起填报与批量软删均可在「操作记录与撤回」页签一键无损撤回。",
        "roles": ["inspector", "dept_head", "leader", "executor"],
        "images": _pick_images("inspector_ledger_home.png"),
    },
]

GUIDE_SECTIONS: list[dict] = [
    {
        "id": "sec-homes",
        "title": "四大标准业务角色无冲突叠加单主场与吸顶工具栏",
        "keywords": ["主场", "导航", "界面", "工作台", "我的督办", "部门督办工作台", "领导驾驶舱", "全景驾驶舱", "重点工作督办", "系统管理", "顶栏", "角色叠加", "主题"],
        "related_cards": ["executor", "dept_head", "leader", "inspector"],
        "images": ["leader_cockpit_overview.png", "dept_head_home.png", "executor_home.png", "inspector_ledger_home.png"],
        "content": (
            "系统统一收敛为 4 大标准业务角色并支持任意无冲突叠加，且支持按人模块化配置可见驾驶舱与工作台（全景驾驶舱 / 领导驾驶舱 / 部门工作台 / 个人工作台）；三类工作台统一 4 格总览（待我处理 → 本周/全量已办·应办 → 超期任务 → 全部任务）并配顶部「本周（默认）| 全量」切换与默认「未归档」筛选：\n"
            "1. 督办专责（含完整「系统管理」）：默认直达「全景台账」，顶栏配「全景台账 | 全景驾驶舱（带个人待办角标）」，兼任领导或手动配置时同步叠加「领导驾驶舱」，右侧配「月报」「系统管理」「督办助手」「导入纪要/台账」「新建任务」；\n"
            "2. 领导（公司领导 / 分管领导）：默认直达五面板「领导驾驶舱」（严格仅看本人下达或本人牵头任务），管理员可按人手动配置叠加「全景驾驶舱」（全公司只读监督视角）；纯领导自动隐藏「月报」，兼任部门负责人时叠加「部门工作台」与本部门「月报」；\n"
            "3. 部门负责人（含全部部门管理能力）：默认直达「部门工作台」（支持切换「个人工作台」，顶栏直达按部门隔离的「工作日历」与本部门「月报」），支持周月与年度任务筛选、派单指派、一键「代办」、审核把关与单一「导出台账」直下；\n"
            "4. 执行人：默认直达「个人工作台」（统一 4 格总览 + 本周/全量切换，顶栏直达仅含本人事项的「工作日历」与本部门「月报」）；\n"
            "底座平台管理员仅保留「系统管理」初始化兜底入口，绝不隐式附带全景台账或全公司任务数据视野。"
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
            "1. 人类易读「展示编号」（格式 DB-YYYY-NNN，如 DB-2026-001）：在列表、详情抽屉与台账智能问数回答中统一外显（月报附表采用连续序号展示），点击智能问数中的 DB-YYYY-NNN 按钮可直接穿透打开对应任务详情；\n"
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
        "title": "年度分解表多级列头继承、各部门/各中心通配拆单与统一最全字段导出回导",
        "keywords": ["Excel", "台账导入", "分解表", "各部门", "各中心", "导出", "批量处理", "合并单元格", "回导", "撤回", "表格", "未知单位", "外部单位", "表头", "批量更新"],
        "related_cards": ["inspector"],
        "images": ["inspector_ledger_home.png", "inspector_auto_import.png"],
        "content": (
            "督办专责可通过 Excel 高效批量建单、离线维护台账并导出汇报：\n"
            "1. 年度分解表多级列头继承与通配责任单位动态展开：上传 .xlsx 时自动跳过顶部合并大标题行，识别「任务名称 → Ⅰ级分类」「分项指标 → Ⅱ级分类」「工作要求 / 重点工作任务分解」并对留空分组单元格自动向下继承（同时带入既有进展）；遇到「各部门、各中心」「全体部门」自动展开为全部启用部门，「各部门」展开为各部室，「各中心」展开为各中心；单主办部门对应多位牵头领导时自动并行绑定零告警；\n"
            "2. 未知外部单位硬拦截：若表格中的主协办单位名称无法匹配当前组织名录，系统前后端双重标红硬拦截，专责在候选行内下拉改选合法内部部门或一键移除未知单位标签后确认发布；\n"
            "3. 唯一最全字段 19 列导出与无损回导：专责通过全景台账「批量处理」导出（部门通过部门工作台「导出台账」直下），首列锚定 12 位不可变「任务编号」；周月会按时间排序，年度目标自动按任务名称/任务序号/分项指标纵向合并相同单元格，混合导出自动拆为多个 Sheet；线下微调、增删或终评打分后上传回导左右 Diff 核对入库，空白下达时间绝不产生假变更，随时可在「操作记录与撤回」一键无损撤回。"
        ),
    },
    {
        "id": "sec-accept-flow",
        "title": "主办自适应承接、隐式子标准提取、配合纯只读与多支线矩阵",
        "keywords": ["承接", "指派", "代办", "子标准", "紧凑矩阵", "确认完成标准", "完成标准", "保存", "提交", "退回督办专责", "转发其他部门", "反馈频率", "相似任务", "后置合并"],
        "related_cards": ["executor", "dept_head", "leader"],
        "images": ["dept_head_home.png", "executor_report_drawer.png"],
        "content": (
            "单条任务严格区分主办与配合两类职责：\n"
            "1. 部门指派、错派退转与一键「代办」：部门负责人或管理员在「部门督办工作台」指派执行人（支持「退回督办专责」或「转发其他部门」）；执行人临时不在或需要部门补位时直接点击「代办」代填进展或确认标准；\n"
            "2. 配合部门纯只读零流转：会办/配合部门仅作为任务详情与台账的静态只读元数据留存，零配合待办、无须点击已知晓、无关联写权限，永不阻塞主办流转；\n"
            "3. 主办确认完成标准与隐式子时间节点：主办执行人填写量化完成标准、中文完成时限与反馈频率，后台静默提取完成标准中的子时间节点自动投影至工作日历，按一/两级自适应审批链终审生效；5 个及以上承办支线的大单默认展示「紧凑矩阵 | 详情卡片」视图。"
        ),
    },
    {
        "id": "sec-anytime-report",
        "title": "常态随时填报、隐式子时间节点、防躺平熔断与智能引用关联任务",
        "keywords": ["填报", "推进填报", "随时填报", "进展", "形象进度", "子时间节点", "无进展", "熔断", "智能引用关联任务", "关联任务", "带入上期", "佐证", "附件", "预览", "延期", "已完成", "已过期任务"],
        "related_cards": ["executor", "dept_head"],
        "images": ["executor_home.png", "executor_report_drawer.png"],
        "content": (
            "任务整单进入「常态推进」后立即开放常态随时填报，彻底取消等待固定日生单封锁：\n"
            "1. 随时填报进展、5%步进与无进展防躺平熔断：执行人按每 5% 递增点选形象进度并填写进展（完成标准中的子时间要求由后台静默提取自动投影至工作日历与滞后预警，无需手工维护里程碑表单）；勾选「已线下汇报领导」免空话检测；首次点「本周无进展」一键免审清零，连续第 2 次无进展或距截止日 3 天内且进度低于 50% 自动触发熔断，要求填写客观原因并纳入预警；跨周未填报事项在「待我处理」醒目标注「已过期任务」并置顶，补填 1 次即可清零同支线历史欠单；\n"
            "2. 辅助提效与简化关联任务：支持点击「带入上期」或「+ 关联任务」绑定相关任务（纯无向关联，不再区分复杂方向关系），在右侧「关联任务填报参考」一键「引用内容」仅带入填报文字绝不覆盖进度与状态；点击「智能引用关联任务」结合全部关联任务最新进展与当前任务要点智能编写规范表述并左右对比采纳；支持上传 PDF、图片、文本或 Office 佐证材料（审批人可在页内免下载直接预览）。"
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
            "2. 三类填报质量自动诊断：每次提交进展后，后台自动检测三类问题——空话套话（无实质动作与数据）、进展滞后脱节（形象进度滞后或未呼应隐式子时间节点）、回避问题（对领导下达的最新要求避而不谈）；命中后推送诊断意见供授权角色核查，不阻塞正常流转。"
        ),
    },
    {
        "id": "sec-completion-score",
        "title": "主办支线先完免催、常规完成直归档与年度打分归档",
        "keywords": ["结项", "归档", "销项", "打分", "常规任务", "年度目标", "超期", "主办"],
        "related_cards": ["leader", "inspector", "executor"],
        "images": ["leader_cockpit_overview.png", "inspector_ledger_home.png"],
        "content": (
            "1. 先完支线免催与常规任务直接归档：主办支线提报「已完成」并经本支线审批链（部门负责人 → 牵头领导［若有］ → 任务下达领导）通过后即标记「本部门已结项」，常规任务全部主办支线完成后直接正式归档，无需弹出四档打分窗；\n"
            "2. 年度目标任务统一走最全字段大表线下打分回导：督办专责在「批量处理」抽屉导出最全字段 19 列标准表（含最终评分、考核评语、是否归档列），线下评定后上传回导经左右 Diff 确认一键归档；\n"
            "3. 整单进度与超期合并公式：整单主形象进度与主完成时限按主办支线合并计算（均值与最晚截止日），任一未完结主办支线超期则整单以琥珀橘预警并点名部门。"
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
        "title": "纯月报左右对照纯文本工作台、填写进度跟踪与标准公文导出",
        "keywords": ["月报", "母版", "封期", "打包导出", "AI参考", "附表", "暂存草稿", "提交月报", "回写台账"],
        "related_cards": ["dept_head", "inspector", "executor"],
        "images": ["mreport_workspace.png", "mreport_official_header.png", "mreport_five_col_table.png"],
        "content": (
            "1. 专责显式发起与顶栏直达（不打扰待办）：督办专责在月报工作台勾选本月需要填报的部门中心并可选上传当月公文 Word 母版发起收集，绝不向任何角色的「待我处理」推送冗余待办；各参与部门成员直接点击顶栏「月报」进入工作台（纯公司领导隐藏月报入口，兼任部门负责人正常可见本部门月报）；\n"
            "2. 左右逐行 1:1 对照无格式纯文本填报：左侧忠实还原专责导入的母版正文与两张纯主办附表（附表 1 为年度重点 7 列、附表 2 为周月会部署任务 5 列，统一以连续序号隐藏任务编号），粘贴自动净化富文本；右侧与左侧章节和每项任务逐行对齐展示历史台账进展，点击「生成 AI 参考」获取正文撰写建议，右侧仅提供「复制」按钮、绝不自动代填；\n"
            "3. 暂存草稿、禁空正式提交、封期只读与全部门 Word 打包：未写完可随时「暂存草稿」并向专责实时展示「已填 X/Y 项进展 · 正文 A/B 章」进度条；正式「提交月报」强制校验正文与附表进展不留空并同步回写台账；月底专责一键「关闭本期收集」锁定只读并「打包导出 Word」。"
        ),
    },
    {
        "id": "sec-config-org",
        "title": "系统管理一站式配置（任务类别矩阵、分类词库与组织权限名录）",
        "keywords": ["系统管理", "规则配置", "配置", "任务类别", "月报归集分组", "分类词库", "组织与权限", "全公司只读", "全局只读监督", "部门简称", "403", "授权"],
        "related_cards": ["inspector", "leader"],
        "images": ["inspector_ledger_home.png", "mreport_workspace.png"],
        "content": (
            "原「规则配置」与「组织与权限」已合并为顶栏单一入口「系统管理」，内设两大一级页签：\n"
            "1. 规则与分类配置：\n"
            "   - 任务类别管理：预置 5 大类别并支持「新建任务类别」，勾选启用内置字段与审批角色、通过结构化表格配置自定义扩展字段与下拉候选项、设置「月报归集分组（年度重点目标表 / 例会与批示临时工作）」、默认反馈频率及驾驶舱环图统计开关；\n"
            "   - 一二三级标准分类词库：支持在线增删改查一、二、三级标准分类词条（三级分类仅对督办专责显示）、下载标准 Excel 模板及批量上传导入词库；\n"
            "2. 组织与权限管理：仅从底座 /ops 同步已获授权在用实名账号，支持按人编辑部门中心（浮层联想）、多选分管部门中心、勾选授予「全公司只读监督视野」（驾驶舱可切换全公司只读总览）、拖拽弹窗导入 4 列标准成员 Excel 模板、配置质量诊断可见范围及「部门简称与报表短名映射」结构化数据表。"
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
        "1. 分步清晰指引具体入口、按钮名称与核心业务规则（如顶栏单一「系统管理」、纯「月报」顶栏直达不进待办及左右对照无格式纯文本填报与右侧逐行参考栏仅复制不代填、暂存草稿与禁空正式提交、全角色可选月「工作日历」与后台隐式子时间节点、驾驶舱/部门工作台/个人工作台统一 4 格总览与「本周 | 全量」切换、全景台账一站式「批量处理」［统一 19 列最全字段导出含年度任务纵向合并单元格 + Diff 修订打分回导 + 批量发起填报 + 批量软删全量一键撤回］、部门工作台单一「导出台账」直下、年度任务直达推进与专责发起填报、统一三层树形批处理抽屉、配合部门纯只读零流转、下达要求收窄至牵头/下达领导、常规任务已完成直审归档、流转中撤回重填与琥珀橘视觉降噪等），绝不编造系统中不存在的菜单、开关或按钮；\n"
        f"2. 必须从 `available_screenshots` 清单中挑选 1~2 张最匹配的实机截图，以独立行 Markdown 图片语法 `![图题]({HELP_ASSET_URL_PREFIX}/xxx.png)` 嵌入回答正文中，严禁编造清单之外的图片文件名或外部链接；\n"
        "3. 行文简洁专业，严禁使用任何 Emoji 表情符号，严禁出现 1.1/1.2/2.1 等内部规格编号；\n"
        "4. 严格只返回合法 JSON 对象：\n"
        f'{{"answer":"分步 Markdown 操作说明（内嵌 1~2 张清单内实机图 ![图题]({HELP_ASSET_URL_PREFIX}/xxx.png)）","related_cards":["executor","dept_head","leader","inspector 中最相关的 1~2 个角色ID"]}}'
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
