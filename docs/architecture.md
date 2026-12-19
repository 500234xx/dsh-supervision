# 架构视图（2.5.4 现行基线）

督办业务应用（`dsh-supervision @ 2.5.4`）的五维架构图：业务、应用、数据、技术与全生命周期闭环时序。与底座 `dsh-web-intranet` 平台底座的 `docs/architecture.md` 配套阅读——底座统一收口身份（ISC_SSO）、隔离实例、唯一模型池网关、开放公共能力网关（`/api/open/v1/*`，含 ADR 0010 Univer 多人实时协同 `/api/open/v1/collab/*`）、容器出站白名单与静态合规审计；本仓作为独立 **「业务应用」** 经底座授权挂载员工侧栏，独立负责督办业务全生命周期（彻底摆脱对底座 `orgs` 组织树的强依赖，应用顶栏与场景界面不展示底座品牌徽章）。

## 一、业务架构

```mermaid
flowchart TB
    subgraph 前置治理["前置治理 · DSH 授权单入口同步与部门中心分管维护"]
        ORG["督办/平台管理员维护「督办成员与归口配置表」(消费 /api/idp/directory?app=dsh-web-supervision&authorized_only=1)<br/>按人配置部门中心归口、多中心分管领导(leader_dept_ids)与角色，取消所属单位与主要负责人特权"]
        DICT["督办专责维护「一、二、三级分类标准词库」（预置八大类全量目录 · Excel 导入/CRUD）<br/>5 大标准类别全开两级领导 + 支持新建类别自定义字段显隐与统计开关"]
    end

    subgraph 立项生效["1.1 纪要识文 & 14列大表修订/年度打分 → 1.2 纯主办承接（年度直达常态）"]
        INIT["1.1 纪要/台账即传即析(含反馈频率·弹性年月日期·领导部门1对1配对) & 14/17列标准大表导出/线下修订打分/左右Diff回导/一键回滚<br/>会办/配合部门降级为纯只读元数据（零配合待办与线上流转）"]
        ACCEPT["1.2 常规任务：部门指派 → 主办执行人确认完成标准（后台静默提取隐式子时间节点）→ 逐级审结生效<br/>年度目标任务：发布直达常态推进(active·quarterly)，免常规周催报，专责勾选「发起填报（N）」柔性推单"]
    end

    subgraph 过程管控["2.1 5%步进/关联参考卡/无进展防躺平 → 2.2 常规已完成直归档 & 仅领导下达要求"]
        CYCLE["2.1 生效即推常态填报（+ 关联任务与右侧参考卡一键引用 · 实际完成时间 · 流转撤回重填）<br/>异步 AI 填报质检 · 变更与专责直改无损快照恢复原填报草稿与附件"]
        SCORE["有牵头领导时正常推进审至牵头领导止、异常/完结呈下达领导；常规任务报结「已完成」终审直接归档（零四档弹窗）<br/>年度目标任务结项由专责经 17 列大表线下终评打分回导归档（自动作废在途工单）"]
        CTRL["2.2 执行人申请变更 / 专责免审维护任务<br/>「下达要求」权限收窄仅限任务下达领导与牵头领导（专责 403）· 督办专责独有「发起考核」（正向/负向+必填佐证→牵头/下达领导审结）"]
    end

    subgraph 指挥与汇编["丰满五面板驾驶舱（三层树抽屉·琥珀橘降噪·可选月日历）& 纯月报 Univer 协同与自动通知"]
        CKP["4 格核心指标 + 中排(部门/领导排行 + 琥珀橘本周未办督导榜) + 下排(任务类别环图 + 12周办结趋势 + 可选月工作日历)<br/>普通领导严格本人下达∪本人牵头 · 四大抽屉统一三层树形模板（仅周月会默认展开，支持按类/按部门一键处理）"]
        MR["纯「月报」（纯公司领导隐藏入口，兼任部门负责人/全员可见本部门）：专责传母版发起即自动推无审批「月报填写通知」至待我处理 / 封期只读 / 打包 Word<br/>左底座 ADR 0010 Univer 实时协同（未开通透明降级双附表直编·序号隐藏编号）+ 右 AI 参考栏（表1/表2标序可滑出抽屉）+ 静默回写台账"]
    end

    ORG & DICT --> INIT --> ACCEPT --> CYCLE
    CYCLE --> SCORE & CTRL
    SCORE & CTRL --> CKP & MR
```

角色单主场与可组合导航分工（顶栏原 `规则配置` + `组织与权限` 合并为唯一 **`系统管理`**）：**公司/分管领导与督办专责巡检**直达丰满五面板 **「指挥驾驶舱」**（4 格核心指标［督办专责个人待办统一收口至首格 `待我处理` 且顶栏驾驶舱页签带数字角标］+ 中排排行与琥珀橘本周未办督导榜 + 下排类别环图［全量对齐全部任务总数］、12 周趋势与按视图严格隔离的可选月工作日历；普通领导严格仅看本人下达∪本人牵头，兼任部门负责人的分管领导可切 `指挥驾驶舱 | 部门工作台`；四大抽屉统一三层树形模板；纯公司领导自动隐藏 `月报`）；**纯部门负责人/部门管理员**直达唯一主页「部门督办工作台」（同源 4 格指标 + 待我审批/知晓一键批处理 + 本周应办一键 `去指派/代办` + 复选框多选统一 **`导出台账 ▾`** + 顶栏直达 `工作日历` 与本部门 `月报`）；**具体执行人**直达「我的督办」（`待我办理 / 我的工作台账`，顶栏直达 `工作日历` 与本部门 `月报`）；**督办专责**直达「全景台账」（6 阶段流程卡 + 错派质检单行提醒条 + 常驻 `发起填报` + 一站式 `线下修订 / 打分` 抽屉 + 统一 **`导出台账 ▾`**，详情页独有 `发起考核`）；**纯督办/平台管理员**单页直达 `系统管理`（严格管运分离，不自动附带全景台账、驾驶舱、建单导入或月报；兼任管理员的分管领导主场仍为 `指挥驾驶舱`，仅顶栏多一个 `系统管理` 入口）。全仓长表格与长列表统一接入共享 `Pagination` 分页控件。全界面超期与滞后预警采用青衡温和琥珀橘降噪，红色仅保留在危险删除二次确认。

## 二、应用与模块化架构

```mermaid
flowchart LR
    UI["员工浏览器<br/>DSH 工作台左侧一级业务应用「重点工作督办」"]

    subgraph Inst["个人实例容器（按底座 /ops 人员级 assigned 授权启动履约）"]
        subgraph WebApp["dsh-web-supervision 前端插件（青衡 2.0 + 千人千面单主场 src/）"]
            SHELL["app/ + 共享 @dsh-web/ui<br/>QinghengRoot / DocumentSurface(Univer) / 吸顶 Panel(无底座品牌徽章) / 全角色督办助手抽屉(QaDrawer)"]
            FEAT_CORE["features/{ledger,todo,dept,task,create-import}<br/>专责全景台 / 部门工作台 / 我的督办 / 流转进度条 + 外露动作详情抽屉(Done Auto-Close)"]
            CKP_UI["features/cockpit/<br/>4 指标 MetricStrip + 5 面板(排行/橘色未办榜/类别环图/12周趋势/可选月日历) + 统一三层树形抽屉(UnifiedTaskTreeDrawer)"]
            CFG_MR["features/{mreport,admin}<br/>纯月报左右分栏(Univer协同/双附表直编 + 右侧AI参考栏) / 合并单一「系统管理」(AdminHubView)"]
        end
    end

    subgraph Sup["supervision 服务 :8000（领域模块化 service/app/）"]
        MAIN["main.py 路由装配与 APScheduler 周期履约/月报自动就绪引擎"]
        AUTH_M["auth_org.py<br/>共用会话验签 + 单入口 authorized_only 名录 + 4列Excel/多中心分管 + 角色鉴权"]
        CAT_M["categories.py<br/>一二三级分类词库 Excel 导入导出(vocab_seeded 幂等守卫) + 类别字段矩阵与月报分组"]
        TASK_M["tasks_flow.py + task_actions.py + db.py<br/>code + DB-YYYY-NNN / 分解表继承与各部门·各中心通配拆单 / 一两级自适应 / 变更撤回重发 / batch-handle"]
        REP_M["reports.py<br/>生效即开放随时填报 / completed_date / 在途 withdraw / 5%步进与无进展免审 / 最低履约考核与四档打分"]
        CKP_M["cockpit.py + xexport.py + xlsx_norm.py<br/>严格本人下达∪本人牵头视野隔离 / 任务级本周已办·应办 / DB-YYYY-NNN 问数 / 零损台账与上会通报导出"]
        MR_M["mreports.py + mreport_merge.py + mreport_docx_tpl.py<br/>自动幂等建期 / .docx母版防幻觉解析套打与线下回填 / 跨部门合并总表·全套Word打包·回写台账 / 期次快照回滚"]
        AI_M["ai_assist.py + doc_extract.py + llm.py<br/>去 base64 纪要头部continue+章节继承抽取 / 母版样章节奏参考 / Fail-Loud 网关 / 质检"]
        HELP_M["help_kb.py + help_assets/*.png<br/>场景自闭环「督办助手」：4类岗位速查卡 / 10条FAQ / 实机图同源伺服 / 图文问答"]
    end

    subgraph Base["平台底座（dsh-web-intranet V3）"]
        HUB["hub :31081<br/>统一门户与反向代理 (/services/platform/apps/supervision/* 或 /services/supervision/*)"]
        PLAT["platform :8000<br/>全栈一体包托管反代 + /api/idp/directory + /api/open/v1/*"]
        GW["开放模型网关 ${DSH_OPEN_API_URL}/llm/v1 (Bearer DSH_SERVICE_TOKEN · 单一配置档位)"]
        DBX[("PostgreSQL 16 (dsh_app_supervision 独立库 / platform-db · Alembic 0001..0034)")]
    end

    UI --> SHELL --> FEAT_CORE & CKP_UI & CFG_MR
    FEAT_CORE & CKP_UI & CFG_MR -->|"同源双模自动探测直连"| HUB --> PLAT --> MAIN
    MAIN --> AUTH_M & CAT_M & TASK_M & REP_M & CKP_M & MR_M & AI_M & HELP_M
    AUTH_M & AI_M -->|"100% 标准 HTTP 消费"| PLAT
    AI_M & CKP_M & MR_M & HELP_M --> GW
    AUTH_M & CAT_M & TASK_M & REP_M & CKP_M & MR_M --> DBX
```

## 三、数据架构

```mermaid
flowchart TB
    subgraph PD[("platform-db（逻辑分域隔离，零跨仓 SQL 耦合）")]
        subgraph ORG_T["督办组织与配置域"]
            D1[("departments / dept_roles / user_departments / sup_members / sup_settings<br/>部门中心、分管领导多中心映射(leader_dept_ids)与可授全公司只读监督(company_readonly_view)")]
            D2[("sup_l1_l2_dict / sup_categories<br/>一二三级标准分类词库 + 任务类别字段显隐与统计开关配置")]
        end
        subgraph SUP_T["督办核心业务域（唯一固定 code 贯穿关联）"]
            T1[("sup_tasks（唯一不可变 code + seq_no）<br/>公共属性、一二三级分类、手工必填任务下达领导、主办合并主状态/主进度")]
            T2[("sup_task_depts（kind='resp'|'coop'）<br/>主办(resp)：执行人/负责人/可选牵头领导/标准/时限/隐式子节点 milestones/saved_draft/mreport_sync_hint<br/>配合(coop)：line_status='readonly' 纯只读元数据，零配合待办与流转")]
            T3[("sup_steps（多阶段统一审批引擎）<br/>accept / report / change 同层多领导并行会签与同人后置合并步（常规已完成审结直归档）")]
            T4[("sup_reports / sup_report_checks / sup_attachments<br/>常态填报(含 completed_date 与无进展熔断预警)、AI 质检诊断、各类佐证附件")]
            T5[("sup_task_links(relation_type) / sup_task_notices / sup_changes / sup_directives / sup_ledger_revisions<br/>有向关联参考、退回知晓、变更单、仅领导下达要求、14列大表修订快照一键回滚")]
            T6[("sup_imports / sup_mreport_templates / sup_mreport_issues(template_docx_b64·closed) / sup_mreports(collab_id·collab_rev·last_synced_at)<br/>纯月报当月母版、封期只读控制、底座 ADR 0010 Univer 协同房绑定与静默台账回写")]
            V[("sup_alembic_version<br/>独立迁移版本表")]
        end
        subgraph BASE_T["平台底座域（严禁场景 SQL 直查）"]
            B1[("isc_users / isc_bizorgs / isc_user_orgs / catalog_items / user_enables / action_log")]
        end
    end
    ORG_T -->|"仅经标准 HTTP：/api/idp/directory?app=dsh-web-supervision&authorized_only=1 & /api/idp/user_groups"| BASE_T
    T1 ---|"以固定 code / id 聚合"| T2 & T3 & T4 & T5 & T6
```

## 四、技术挂载、核心路由域与质量门禁

```mermaid
flowchart TB
    subgraph Mount["底座 V3 标准双模业务应用挂载"]
        W1["模式 A 生产首选：全栈一体包 dsh-web-supervision-2.5.19.tgz<br/>底座 /ops 7 项离线兼容性体检 → 自动分配 DSH_APP_DB_URL 与 32200~32299 端口拉起"]
        W2["模式 B 开发叠加 + 单一 DSH_SERVICE_TOKEN 开放网关<br/>compose.yml DSH_SEED_SERVICES 自注册 / /ops 人员级 assigned 授权 / api.js 禁写误回退"]
    end
    subgraph Guard["工程与运行硬保障（verify.py fast --strict + CI）"]
        G1["Fail-Loud 大模型与原文防幻觉链路<br/>剥离内嵌 base64 噪音 + 头部 continue/章节继承 + 母版锚点逐字原文校验，异常直报绝不假兜底"]
        G2["自适应流转、周月报合并与快照回滚引擎<br/>有/无牵头领导 1/2 级自适应 · 变更直改撤回重发 · 跨部门【简称】合并回写与 merged_stale 失效护栏"]
        G3["计数确定性与严格视野隔离<br/>全盘按唯一 code 去重计 1 项 · 主办合并/配合已知晓零阻塞 · 严格本人下达∪本人牵头隔离"]
    end
    Mount --> Guard
```

核心新增与演进接口域（完整装配见 [service/app/main.py](../service/app/main.py)）：
- **组织、只读视野与零硬编码治理**：`GET /api/admin/directory`、`GET /api/admin/members/template`、`POST /api/admin/members/import`、`PUT /api/admin/members/{username}`（含 `company_readonly_view`）、`PUT /api/admin/org/qc-policy`、`GET|PUT /api/admin/org/dept-aliases`
- **唯一 19 列最全字段导出（含年度合并单元格）、批量处理全撤回及按视图隔离的全角色工作日历**：`GET /api/supervision/export/tasks`、`GET /api/supervision/ledger/export-revision`、`POST /api/supervision/ledger/import-revision/{preview,apply}`、`GET /api/supervision/ledger/revisions`、`POST /api/supervision/ledger/revisions/{id}/rollback`、`POST /api/supervision/tasks/batch-dispatch-report`、`POST /api/supervision/tasks/batch-delete`、`GET /api/supervision/calendar?month=YYYY-MM&view=cockpit|dept|todo|company`
- **统一 4 格总览（本周/全量）、待办三层树、退回知晓与批量处理**：`GET /api/supervision/cockpit/dataset?scope=dept|personal&time_scope=week|all`、`GET /api/supervision/todos`、`POST /api/supervision/todos/batch-handle`、`POST /api/supervision/notices/{id}/ack`
- **纯主办流转、隐式子标准、AB 角移交与仅领导下达要求**：`POST .../assign`、`POST /api/supervision/depts/{id}/batch-reassign`、`POST .../return-inspector`、`POST .../transfer-dept`、`POST .../plan`、`POST .../report`（含 `completed_date`、无进展熔断与关联任务参考）、`POST .../changes`、`POST .../directives`（仅下达/牵头领导）
- **纯月报底座 Univer 协同与 AI 对照栏**：`POST /api/supervision/mreport/initiate`、`POST /api/supervision/mreport/close-period`、`GET /api/supervision/mreport/export-all-words`、`GET|PUT /api/supervision/mreports/{id}`、`POST /api/supervision/mreports/{id}/sync-tasks`、`POST /api/supervision/mreports/{id}/save-to-library`、`POST /api/supervision/mreports/{id}/ai-draft`、`GET /api/supervision/mreports/{id}/export`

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

    INSP->>UI: 维护一二三级词库 Excel → 上传或从个人资料库选入纪要/台账（即传即析）
    UI->>SUP: 去噪提取全文（跳过头部元数据行 + 继承章节标题点名）调 AI 100% 原文抽取独立任务
    SUP->>GW: Fail-Loud 结构化提取（${DSH_OPEN_API_URL}/llm/v1 · 异常直接报错不兜底）
    INSP->>SUP: 手选必填「任务下达领导 *」+ 主配部门与可选牵头领导（按中心分管建议）→ 暂存或发布 DB-YYYY-NNN
    DEPT->>SUP: 1.2a 主办/配合支线指派具体执行人（若错派可一键退回专责或转发其他部门）
    EXEC->>SUP: 1.2b 主办确认完成标准/时限/频率；配合支线仅点击「已知晓」即移入个人只读台账（零阻塞）
    LEAD->>SUP: 1.2c 本部门负责人 → [有牵头领导则经牵头领导] → 任务下达领导终审生效(active)
    EXEC->>SUP: 2.1 生效即推 + 周期推送填报(5%步进/已线下汇报/本周无进展免审/撤回重填) → 异步 AI 质检
    SUP-->>INSP: 质检命中问题推送至专责全景台「需要关注」栏与授权角色审核卡
    LEAD->>SUP: 有牵头领导时正常推进审至牵头领导止、异常/销项呈下达领导；无牵头领导时全部直达任务下达领导止
    LEAD->>UI: 严格本人下达∪牵头驾驶舱 · 首格「待我处理」复选框多选一键「批量处理」 · 督办助手问数与下达要求
    DEPT->>SUP: 纯月报左右分栏协同（左 Univer 协同/纯主办双表 + 右 AI 辅助参考栏）· 实时静默回写督办台账
    INSP->>SUP: 唯一 19 列最全字段导出（年度合并单元格）与「批量处理」（修订/发起填报/软删全撤回）· 纯月报母版发起 / 封期只读 / 一键打包全部门 Word
```
