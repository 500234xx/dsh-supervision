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
        INIT["1.1 纪要/台账/批示件去噪全文 AI 提取（Fail-Loud 零兜底）<br/>生成唯一固定「任务编号」· 专责核对主配部门/领导/纳入督办后发布"]
        ACCEPT["1.2 同单生成主办/配合同构支线：部门指派执行人与可选监管主任<br/>执行人填完成标准/时限/频率(按周·月·季) + 绑定相似任务<br/>按类别启用角色顺延审批（同人后置合并）→ 上下分区汇总终审生效"]
    end

    subgraph 过程管控["2.1 定时周期填报质检 → 2.2/2.3 动态管控"]
        CYCLE["2.1 按周/按月/按季严格定时推送生单 · 执行人填进展与佐证（相似同步）<br/>异步 AI 填报质检（空话/滞后/回避新要求 → 推专责「需要关注」）"]
        SCORE["推进中审至本线牵头领导 · 先完支线标「本部门已结项」免催<br/>全部支线完成后上下分区汇总打分（优秀/良好/合格归档，未完成退回整改）"]
        CTRL["2.2 执行人变更走审批 · 督办专责全字段/节点人免审直改<br/>领导追加「最新要求」双推专责+执行人 · 2.3 专责发起「任务考核」带佐证审批"]
    end

    subgraph 指挥与汇编["两级青衡驾驶舱 & 创作态周月报"]
        CKP["无框指标条 + 2×2 无框面板两级驾驶舱（自动跟随宿主 light / dark 主题）<br/>类别环图·部门主配分账排行·趋势与日历·重点关注全局交叉联动<br/>本周应办 Portal 抽屉批量审批 + 右下角督办问答悬浮胶囊与多轮浮窗"]
        MR["周月报创作工作台（左 240 目录 + 右 760 版心 + 满宽双附表）<br/>按章节 version 乐观锁保存 + 智能汇编预览采纳 + 公文 Word 导出"]
    end

    ORG & DICT --> INIT --> ACCEPT --> CYCLE
    CYCLE --> SCORE & CTRL
    SCORE & CTRL --> CKP & MR
```

角色与视图矩阵分工：**督办/平台管理员**默认「组织与权限」，可切「驾驶舱 / 台账」全盘巡检；**督办专责**默认「台账」（首屏满宽任务表 + 行内计数筛选 + 单行 `AttentionStrip`），可切「我的待办 / 驾驶舱 / 周月报 / 配置（类别·词库·模板）」；**主要负责人/分管领导**默认「驾驶舱」，可切「我的待办 / 台账」；**部门负责人/监管主任**默认「我的待办」，可切「台账 / 驾驶舱 / 周月报」；**一线执行人**免页签栏直达唯一「我的待办」。

## 二、应用与模块化架构

```mermaid
flowchart LR
    UI["员工浏览器<br/>DSH 工作台左侧一级业务应用「督办」"]

    subgraph Inst["个人实例容器（按 ISC 组织授权启动履约）"]
        subgraph WebApp["dsh-web-supervision 前端插件（青衡 DS + 领域模块化 src/）"]
            SHELL["app/ + vendor/ui-kit (@dsh-web/ui)<br/>QinghengRoot / Panel 角色自适应顶栏 / DataProvider / warmPlatformSession"]
            FEAT_CORE["features/{ledger,todo,task,create-import}<br/>首屏满宽台账 + 单行关注条 / 三组待办合并 / HoldBar + MyActionCard 统一抽屉"]
            CKP_UI["features/cockpit/<br/>无框 MetricStrip + 2×2 联动面板(排行内聚主配切换) + 右下角悬浮弹出督办问答小窗"]
            CFG_MR["features/{mreport,admin}<br/>960px 宽屏周月报创作抽屉(预览采纳+乐观锁) / 第5页签配置(类别·词库·模板) / 组织与权限"]
        end
    end

    subgraph Sup["supervision 服务 :8000（领域模块化 service/app/）"]
        MAIN["main.py 路由装配与 APScheduler 定时周期引擎"]
        AUTH_M["auth_org.py<br/>共用会话验签 + ISC 单根锚点名录同步 + 角色鉴权(含管理员全局巡检)"]
        CAT_M["categories.py<br/>一二级分类词库 Excel 导入导出(vocab_seeded 幂等守卫) + 类别字段矩阵"]
        TASK_M["tasks_flow.py + task_actions.py<br/>固定任务编号 / 零损台账导入导出 / held_info 与 my_actions 动作单点收口 / 专责可改时限直改"]
        REP_M["reports.py<br/>周(周一)·月(20日)·季(季末月20日)定时生单 / 多期合并待办 / 退回草稿自动带入与四档打分"]
        CKP_M["cockpit.py + xexport.py<br/>统一指标算法(on_time_rate_nullable) / 关键词预筛问督办 / 全字段零损台账导出"]
        MR_M["mreports.py<br/>一部门一模板 / base_version 乐观并发锁 / preview_only 智能汇编预览与公文导出"]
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
        G2["APScheduler 严格定时生单<br/>周一(按周) / 20日(按月) / 季末月20日(按季) 唯一约束幂等生单"]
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

    INSP->>UI: 维护一二级词库 Excel → 上传会议纪要/台账/批示件
    UI->>SUP: 去噪提取全文 + 调 AI 按词库抽取独立任务(未明确部门/日期留空)
    SUP->>GW: Fail-Loud 结构化提取（异常直接报错不兜底）
    INSP->>SUP: 核对补齐主配部门(多选)、领导、三级分类、纳入督办 → 发布生成固定任务编号
    DEPT->>SUP: 1.2a 各主办/配合支线指派具体执行人 + 可选任务监管主任
    EXEC->>SUP: 1.2b 填完成标准/时限/频率(周·月·季) + 绑定相似任务(AI推荐+搜索更多)
    LEAD->>SUP: 1.2c 按类别启用角色顺延审批(同人后置合并) → 上下分区汇总终审生效(active)
    SUP->>EXEC: 2.1 定时周期自动生单推送待办
    EXEC->>SUP: 填报进展与佐证(支持相似任务同步更新) → 触发后台异步 AI 三类质检
    SUP-->>INSP: 质检命中问题推送至台账「需要关注」栏
    LEAD->>SUP: 推进中审至牵头领导；全支线完成后上下分区汇总四档打分(未完成退回对应支线)
    LEAD->>UI: 驾驶舱点五类环图/部门条交叉变盘 · 收缩框批量审批 · 底部问数并一键下达最新要求(双推专责+执行人)
    DEPT->>SUP: 周月报按固定编号拉取主配分章附表 + AI 按一二三级分类生成正文 → 导出公文 Word
```
