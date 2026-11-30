# 架构视图（2.0 目标态）

督办业务应用（`dsh-supervision`）的五维架构图：业务、应用、数据、技术与全生命周期闭环时序。与底座 `dsh-web-intranet` 的 `docs/architecture.md` 配套阅读——底座统一收口身份（ISC_SSO）、隔离实例、唯一模型池网关、容器出站白名单与静态合规审计；本仓作为独立 **「业务应用」** 按 ISC 组织授权直挂员工侧栏，独立负责督办业务全生命周期。

## 一、业务架构

```mermaid
flowchart TB
    subgraph 前置治理["前置治理与词库类别配置"]
        ORG["督办/平台管理员配置 ISC 接入根组织锚点<br/>同步部门树 + 授权主要负责人/分管领导/督办专责/部门角色"]
        DICT["督办专责维护「一二级分类标准词库」（Excel 模板导入/CRUD）<br/>预置 5 大标准任务类别 + 支持新建类别自定义字段显隐与统计开关"]
    end

    subgraph 立项生效["1.1 初始化下发 → 1.2 主配同构落实审批"]
        INIT["1.1 纪要/台账/批示件即传即析去噪全文 AI 提取（Fail-Loud 零兜底）<br/>生成固定 code + 易读 DB-YYYY-NNN · 专责核对主配部门/领导顺位/纳入督办后发布"]
        ACCEPT["1.2 全任务统一闭环（不设跳步开关）：部门指派执行人与可选监管主任<br/>执行人填完成标准/时限/频率(按周·月·季) + 绑定相似任务<br/>按类别启用角色顺延审批（①→②串行与同人后置合并）→ 上下分区汇总终审生效"]
    end

    subgraph 过程管控["2.1 常态随时填报与周期考核 → 2.2/2.3 动态管控"]
        CYCLE["2.1 生效即开放常态随时填报或报结（单支线在途唯一 + 支持撤回重填）<br/>按周/按月/按季作最低履约考核口径 + 异步 AI 填报质检（空话/滞后/回避新要求）"]
        SCORE["推进中审至本线牵头领导 · 先完支线标「本部门已结项」免催<br/>全部支线完成后上下分区汇总打分（优秀/良好/合格归档，未完成单独退回整改）"]
        CTRL["2.2 执行人变更走审批 · 督办专责全字段/节点人免审直改<br/>领导追加「最新要求」双推专责+执行人 · 2.3 专责发起「任务考核」带佐证审批"]
    end

    subgraph 指挥与汇编["千人千面单主场（先大后小·所见即所得）& 双周期公文周月报"]
        CKP["五角色专属单主场（领导驾驶舱 / 部门工作台 / 经办我的督办 / 专责全景台 / 管理员）<br/>首格待我签批 + 动态重算指标 + 图表与底部满宽表原地联动 + 顶栏「智能问数」抽屉"]
        MR["周报(周一)+月报(1日)自动幂等就绪（零手动发起，本部门与有事项部门置顶）<br/>1:1 公文四章正文 + 横版 A4 五列合并附表（工作任务 colspan=3 + rowspan）导出"]
    end

    ORG & DICT --> INIT --> ACCEPT --> CYCLE
    CYCLE --> SCORE & CTRL
    SCORE & CTRL --> CKP & MR
```

角色单主场分工（移除横向多页签跳转，吸顶顶栏右侧内聚 `周月报 / 规则配置 / 组织与权限 / 智能问数` 抽屉）：**公司领导**直达「指挥驾驶舱」（顶部 `待我签批` + 动态指标 + 中部图表 + 底部满宽联动明细表）；**部门负责人/监管主任/部门管理员**直达「部门督办工作台」（5 格总览原地切换本部门事项与周月报）；**具体执行人**直达「我的督办」（`待我办理 / 我承办推进中 / 我已办结归档` 3 格原地切换，生效即随时可填报并支持查归档）；**督办专责**直达「全景督办台」（6 格状态总览直驱表格 + 顶栏外露 `导入纪要/台账` 与 `+ 新建任务`）；**纯督办/平台管理员**默认「组织与权限」并可一键切换全景巡检。

## 二、应用与模块化架构

```mermaid
flowchart LR
    UI["员工浏览器<br/>DSH 工作台左侧一级业务应用「督办」"]

    subgraph Inst["个人实例容器（按 ISC 组织授权启动履约）"]
        subgraph WebApp["dsh-web-supervision 前端插件（青衡 DS + 千人千面单主场 src/）"]
            SHELL["app/ + vendor/ui-kit (@dsh-web/ui)<br/>QinghengRoot / 吸顶 Panel 单主场路由 / 纯中文日期周月控件 / 智能问数抽屉"]
            FEAT_CORE["features/{ledger,todo,dept,task,create-import}<br/>专责全景台 / 部门工作台 / 经办三态视图 / 流转进度条 + 外露动作详情抽屉"]
            CKP_UI["features/cockpit/<br/>待我签批首格 MetricStrip + 动态重算图表区 + 底部满宽原地联动任务表"]
            CFG_MR["features/{mreport,admin}<br/>960px 周报+月报双周期自动就绪工作台(五列合并公文预览) / 规则配置抽屉 / 组织与权限"]
        end
    end

    subgraph Sup["supervision 服务 :8000（领域模块化 service/app/）"]
        MAIN["main.py 路由装配与 APScheduler 周期履约/周月报自动就绪引擎"]
        AUTH_M["auth_org.py<br/>共用会话验签 + ISC 单根锚点名录同步 + 角色鉴权(含管理员全局巡检)"]
        CAT_M["categories.py<br/>一二级分类词库 Excel 导入导出(vocab_seeded 幂等守卫) + 类别字段矩阵"]
        TASK_M["tasks_flow.py + task_actions.py<br/>固定 code + DB-YYYY-NNN 展示编号 / 零损导入导出 / held_info 与 my_actions 收口"]
        REP_M["reports.py<br/>active 随时推进填报或报结 / 在途 withdraw 撤回重填 / 周·月·季最低履约考核与四档打分"]
        CKP_M["cockpit.py + xexport.py<br/>按筛选子集实时重算指标(on_time_rate) / DB-YYYY-NNN 引用问数 / 零损台账导出"]
        MR_M["mreports.py<br/>weekly+monthly 自动幂等建期 / 乐观锁 / 1:1 公文四章与横版五列合并附表 Word 导出"]
        AI_M["ai_assist.py + doc_extract.py + llm.py<br/>去 base64 全文解析 + Fail-Loud 纪要抽取 / 相似推荐 / 填报质检"]
    end

    subgraph Base["平台底座（dsh-web-intranet）"]
        HUB["hub :8000<br/>统一反向代理 /services/supervision/*"]
        PLAT["platform :8000<br/>ISC 组织授权 + /api/idp/directory 标准名录"]
        GW["model-gateway :4000（唯一逻辑模型池）"]
        DBX[("platform-db")]
    end

    UI --> SHELL --> FEAT_CORE & CKP_UI & CFG_MR
    FEAT_CORE & CKP_UI & CFG_MR -->|"浏览器同源 Cookie 直连"| HUB --> MAIN
    MAIN --> AUTH_M & CAT_M & TASK_M & REP_M & CKP_M & MR_M & AI_M
    AUTH_M -->|"100% 标准 HTTP 只读消费"| PLAT
    AI_M & CKP_M & MR_M --> GW
    AUTH_M & CAT_M & TASK_M & REP_M & CKP_M & MR_M --> DBX
```

## 三、数据架构

```mermaid
flowchart TB
    subgraph PD[("platform-db（逻辑分域隔离，零跨仓 SQL 耦合）")]
        subgraph ORG_T["督办组织与配置域"]
            D1[("departments / dept_roles / user_departments / sup_settings<br/>ISC 根组织锚点、分管领导映射与部门人员角色")]
            D2[("sup_l1_l2_dict / sup_categories<br/>一二级标准分类词库 + 任务类别字段显隐与统计开关配置")]
        end
        subgraph SUP_T["督办核心业务域（唯一固定 code 贯穿关联）"]
            T1[("sup_tasks（唯一不可变 code + seq_no）<br/>公共属性、一二三级分类、纳入督办标记、主办合并主状态/主进度")]
            T2[("sup_task_depts（kind='resp'|'coop' 同构支线）<br/>各主办/配合部门的执行人、监管主任、完成标准、时限、频率与本线结项态")]
            T3[("sup_steps（多阶段统一审批引擎）<br/>accept / report / completion / change / assess 串行与同人后置合并步")]
            T4[("sup_reports / sup_report_checks / sup_attachments<br/>定时周期填报、异步三类 AI 质检诊断、完成/变更/考核佐证附件")]
            T5[("sup_task_links / sup_changes / sup_directives / sup_directive_targets / sup_assessments<br/>相似任务双向编号绑定、执行人变更单、双推最新要求与签收、专项考核档案")]
            T6[("sup_imports / sup_mreport_templates / sup_mreport_issues / sup_mreports<br/>文档台账导入批次与 version 乐观锁部门周月报（主配分章附表）")]
            V[("sup_alembic_version<br/>独立迁移版本表")]
        end
        subgraph BASE_T["平台底座域（严禁场景 SQL 直查）"]
            B1[("isc_users / isc_bizorgs / isc_user_orgs / catalog_items / user_enables / action_log")]
        end
    end
    ORG_T -->|"仅经标准 HTTP：/api/idp/directory & /api/idp/user_groups"| BASE_T
    T1 ---|"以固定 code / id 聚合"| T2 & T3 & T4 & T5 & T6
```

## 四、技术挂载与质量门禁

```mermaid
flowchart TB
    subgraph Mount["底座 2.0 标准业务应用挂载"]
        W1["DSH_SEED_SERVICES 自注册<br/>Hub 同源路由 / 内网白名单自动放行 / /ops 服务健康探测"]
        W2["业务应用组织级履约<br/>/ops 按 ISC 组织子树授权 dsh-web-supervision → 实例启动自动装载至侧栏"]
    end
    subgraph Guard["工程与运行硬保障"]
        G1["Fail-Loud 大模型链路<br/>剥离内嵌 base64 噪音全文送模，超时/格式错误显式抛错绝不假兜底"]
        G2["常态随时填报 + 周期自动引擎<br/>active 生效即开放随时填报/报结（单支线在途唯一）；周一周报 / 1日月报幂等自动就绪"]
        G3["计数与合并确定性<br/>全盘按唯一 code 去重计 1 项；部门主配两本账物理分算绝不混加"]
    end
    Mount --> Guard
```

## 五、全生命周期闭环调用时序

```mermaid
sequenceDiagram
    autonumber
    actor INSP as 督办专责
    actor DEPT as 部门主任/管理员
    actor EXEC as 具体执行人(主办/配合)
    actor LEAD as 牵头领导 / 任务下达领导
    participant UI as 督办应用前端
    participant SUP as supervision 服务
    participant GW as 底座模型网关

    INSP->>UI: 维护一二级词库 Excel → 上传会议纪要/台账/批示件（即传即析）
    UI->>SUP: 去噪提取全文 + 调 AI 按词库抽取独立任务(未明确部门/日期留空)
    SUP->>GW: Fail-Loud 结构化提取（异常直接报错不兜底）
    INSP->>SUP: 核对补齐主配部门(多选)、串行领导顺位、三级分类、纳入督办 → 发布生成 code + DB-YYYY-NNN
    DEPT->>SUP: 1.2a 各主办/配合支线指派具体执行人 + 可选任务监管主任
    EXEC->>SUP: 1.2b 填完成标准/时限/频率(周·月·季) + 绑定相似任务(AI推荐+搜索更多)
    LEAD->>SUP: 1.2c 按类别启用角色顺延审批(同人后置合并) → 上下分区汇总终审生效(active)
    EXEC->>SUP: 2.1 生效即随时填报进展或已完成(支持流转中撤回重填与相似同步) → 异步 AI 三类质检
    SUP-->>INSP: 质检命中问题推送至专责全景台「需要关注」栏与部门审核卡
    LEAD->>SUP: 推进中审至牵头领导；全支线完成后上下分区汇总四档打分(未完成单独退回对应支线)
    LEAD->>UI: 驾驶舱首格待我签批集中审批 · 图表与满宽表原地联动 · 顶栏智能问数并下达最新要求
    DEPT->>SUP: 周初/月初自动就绪周月报 · 四章公文正文 + 横版 A4 五列合并附表导出 Word
```
