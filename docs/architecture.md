# 架构视图（2.4.0 现行基线）

督办业务应用（`dsh-supervision @ 2.4.0`）的五维架构图：业务、应用、数据、技术与全生命周期闭环时序。与底座 `dsh-web-intranet` 平台底座的 `docs/architecture.md` 配套阅读——底座统一收口身份（ISC_SSO）、隔离实例、唯一模型池网关、开放公共能力网关（`/api/open/v1/*`）、容器出站白名单与静态合规审计；本仓作为独立 **「业务应用」** 经底座授权挂载员工侧栏，独立负责督办业务全生命周期（彻底摆脱对底座 `orgs` 组织树的强依赖，应用顶栏与场景界面不展示底座品牌徽章）。

## 一、业务架构

```mermaid
flowchart TB
    subgraph 前置治理["前置治理 · DSH 授权单入口同步与部门中心分管维护"]
        ORG["督办/平台管理员维护「督办成员与归口配置表」(消费 /api/idp/directory?app=dsh-web-supervision&authorized_only=1)<br/>按人配置部门中心归口、多中心分管领导(leader_dept_ids)与角色，取消所属单位与主要负责人特权"]
        DICT["督办专责维护「一、二、三级分类标准词库」（预置八大类全量目录 · Excel 导入/CRUD）<br/>5 大标准类别全开两级领导 + 支持新建类别自定义字段显隐与统计开关"]
    end

    subgraph 立项生效["1.1 原文识文 & 分解表通配拆单 → 1.2 手工下达领导与可选牵头领导独立审批"]
        INIT["1.1 纪要/台账即传即析(.doc/.docx/.pdf/.ofd + vision/ocr · 年度分解表多级列头向下继承与各部门/各中心通配展开)<br/>先手选「任务下达领导 *」，选入主办部门按分管领导自动建议可选「牵头领导」(可清空) · 发布生成 DB-YYYY-NNN"]
        ACCEPT["1.2 部门主任或部门管理员指派执行人（错派退转 · 部门管理员全流程代办补位但无审批权）<br/>执行人「确认完成标准」 → 本中心负责人审批 → [若有牵头领导则经牵头领导] → 任务下达领导终审生效"]
    end

    subgraph 过程管控["2.1 5%步进/实际完成时间/线下汇报免检/无进展免审 → 2.2/2.3 动态管控"]
        CYCLE["2.1 生效即推 + 周期首日推入「待我办理」（填报或点「本周无进展」免推免审即刻清零）<br/>5% 步进下拉 · 可选实际完成时间(completed_date) · 「已线下汇报领导」免空话检测 · 管理员可配质检可见角色范围"]
        SCORE["有牵头领导时正常推进审至牵头领导止、异常/销项呈下达领导；无牵头领导时全部直达任务下达领导止<br/>全支线完成后统一呈任务下达领导四档销项评定（未完成单独退回整改）"]
        CTRL["2.2 执行人(或部门管理员代办)变更经本线负责人+[可选牵头领导]呈下达领导终审 · 专责免审直改<br/>下达领导「最新要求」直推四级角色 · 2.3 专项任务考核"]
    end

    subgraph 指挥与汇编["千人千面单主场（零列表强交互驾驶舱·上会通报导出）& 周月报合并套打/快照回滚"]
        CKP["首页去底部长表 + 高频看板置前 · 上会通报版督办台账导出(总体情况导语 + 本周更新#C6EFCE淡绿高亮)<br/>点击任意指标卡/横条色段/未办部门/扇区/周柱/日历滑出「联动事项快览抽屉」"]
        MR["周报(周一)+月报(1日)自动幂等就绪（含已合并胶囊筛选 · 完成度条 · 1.2s静默保存 · 线下Word回填）<br/>.docx母版防幻觉套打(30磅行距四级字体) + 跨部门【简称】合并总表/全套Word打包/回写台账 + 期次快照一键回滚"]
    end

    ORG & DICT --> INIT --> ACCEPT --> CYCLE
    CYCLE --> SCORE & CTRL
    SCORE & CTRL --> CKP & MR
```

角色单主场分工（全流程统一划分为 **`立项派单`（仅督办专责可见，`暂存核对` 草稿自动关窗入库）→ `标准确认/变更` → `常态推进` → `销项归档`**）：**公司领导 / 督办专责巡检**展示精简 **4 指标驾驶舱**（`待我处理`统一汇集全部待办与签批并支持多选勾选一键 **`批量处理`** / `本周已办·应办`按任务维度统计+月季末周自动折算与主动填报动态计入 / `全部任务`默认在办+近30天完结配完结日历区间 / `超期任务`），督办专责驾驶舱可见全公司全部任务；**部门负责人/部门管理员**直达「部门督办工作台」（同样收敛为同款 4 指标，支持切换本部门驾驶舱，部门管理员除无审批权外拥有完整指派与代填报权）；**具体执行人**直达「我的督办」（`待我办理 / 我的工作台账`，主办完整填报与变更自动撤回在途工单并重发，配合仅指派并点击「已知晓」即移入只读台账且零阻塞主链路）；**督办专责**直达「重点工作督办」（`立项派单` 专责独占与全量 4 阶段流程筛选 + 多选批量删除）；**纯督办/平台管理员**默认「组织与权限」。所有弹窗与抽屉提交/操作完成后自动关闭，表单必填 `*` 统一标红，搜索框无编号提示，填报开关去掉括号文案。

## 二、应用与模块化架构

```mermaid
flowchart LR
    UI["员工浏览器<br/>DSH 工作台左侧一级业务应用「重点工作督办」"]

    subgraph Inst["个人实例容器（按底座 /ops 人员级 assigned 授权启动履约）"]
        subgraph WebApp["dsh-web-supervision 前端插件（青衡 2.0 + 千人千面单主场 src/）"]
            SHELL["app/ + 共享 @dsh-web/ui<br/>QinghengRoot / DocumentSurface(Univer) / 吸顶 Panel(无底座品牌徽章) / 全角色督办助手抽屉(QaDrawer)"]
            FEAT_CORE["features/{ledger,todo,dept,task,create-import}<br/>专责全景台 / 部门工作台 / 我的督办 / 流转进度条 + 外露动作详情抽屉(Done Auto-Close)"]
            CKP_UI["features/cockpit/<br/>4 指标 MetricStrip + 统一「待我处理(多选批量处理)」+ 按部门中心/牵头领导排行 + 联动快览抽屉"]
            CFG_MR["features/{mreport,admin}<br/>周报+月报双周期工作台(合并总表/快照回滚/线下Word回填/Univer预览) / 结构化规则配置(.docx母版) / 组织与权限"]
        end
    end

    subgraph Sup["supervision 服务 :8000（领域模块化 service/app/）"]
        MAIN["main.py 路由装配与 APScheduler 周期履约/周月报自动就绪引擎"]
        AUTH_M["auth_org.py<br/>共用会话验签 + 单入口 authorized_only 名录 + 4列Excel/多中心分管 + 角色鉴权"]
        CAT_M["categories.py<br/>一二三级分类词库 Excel 导入导出(vocab_seeded 幂等守卫) + 类别字段矩阵与周月报分组"]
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
        DBX[("PostgreSQL 16 (dsh_app_supervision 独立库 / platform-db · Alembic 0001..0033)")]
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
            D1[("departments / dept_roles / user_departments / sup_members / sup_settings<br/>部门中心、分管领导多中心映射(leader_dept_ids)、可授全公司只读监督(company_readonly_view)与周月报主任审签策略")]
            D2[("sup_l1_l2_dict / sup_categories<br/>一二三级标准分类词库 + 任务类别字段显隐与统计开关配置")]
        end
        subgraph SUP_T["督办核心业务域（唯一固定 code 贯穿关联）"]
            T1[("sup_tasks（唯一不可变 code + seq_no）<br/>公共属性、一二三级分类、手工必填任务下达领导、主办合并主状态/主进度")]
            T2[("sup_task_depts（kind='resp'|'coop' 职责分离支线）<br/>主办(resp)：执行人/负责人/可选牵头领导/标准/时限/completed_date/阶段里程碑/saved_draft/mreport_sync_hint<br/>配合(coop)：部门与配合人员 + 已知晓(acked_at) + 免审协同随手记(coop_note)，零阻塞主线")]
            T3[("sup_steps（多阶段统一审批引擎）<br/>accept / report / completion / change / assess 同层多领导并行会签与同人后置合并步")]
            T4[("sup_reports / sup_report_checks / sup_leader_reports / sup_attachments<br/>常态填报(含 completed_date 与无进展熔断预警)、AI 质检诊断、牵头领导阶段专报、各类佐证附件")]
            T5[("sup_task_links(relation_type) / sup_task_notices / sup_changes / sup_directives / sup_assessments<br/>有向关联(等于/包含/被包含)、退回全链路知晓、变更单、最新要求与签收、专项考核")]
            T6[("sup_imports(raw_xlsx_b64) / sup_mreport_templates(docx_data·markers) / sup_mreport_issues(merged_stale·stats_from/to·master_sections) / sup_mreports / sup_mreport_inputs / sup_mreport_snapshots<br/>分解表存档、Word母版配置、经办人素材征集、主任审签、公司级综合总报告草稿与期次快照回滚")]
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
        W1["模式 A 生产首选：全栈一体包 dsh-web-supervision-2.4.0.tgz<br/>底座 /ops 7 项离线兼容性体检 → 自动分配 DSH_APP_DB_URL 与 32200~32299 端口拉起"]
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
- **组织、只读视野与零硬编码治理**：`GET /api/admin/directory`、`GET /api/admin/members/template`、`POST /api/admin/members/import`、`PUT /api/admin/members/{username}`（含 `company_readonly_view`）、`PUT /api/admin/org/qc-policy`、`GET|PUT /api/admin/org/mreport-policy`、`GET|PUT /api/admin/org/dept-aliases`
- **待办统一、退回知晓、批量处理与上会通报导出**：`GET /api/supervision/todos`、`POST /api/supervision/todos/batch-handle`、`POST /api/supervision/notices/{id}/ack`、`GET /api/supervision/export`、`GET /api/supervision/export/briefing`（含 `highlight_window`）
- **主配流转、里程碑、随手记、AB 角移交与阶段汇报**：`POST .../assign`、`POST .../coop-ack`、`POST .../coop-note`、`POST .../milestones-ai`、`POST /api/supervision/depts/{id}/batch-reassign`、`POST .../return-inspector`、`POST .../transfer-dept`、`POST .../plan`、`POST .../report`（含 `completed_date` 与无进展熔断）、`POST .../changes`、`POST .../directives`、`POST .../leader-reports`
- **周月报素材征集、主任审签、母版套打、合并核查与公司总报告**：`GET|POST /api/supervision/mreports/{id}/inputs*`、`POST /api/supervision/mreport/templates/parse-docx`、`POST /api/supervision/mreports/{id}/import-docx`、`PUT /api/supervision/mreport/period-config`、`GET /api/supervision/mreport/merge-preview`、`POST /api/supervision/mreport/merge`、`GET /api/supervision/mreport/fulfillment-check`、`POST /api/supervision/mreport/master-ai-draft`、`PUT /api/supervision/mreport/master-sections`、`GET /api/supervision/mreport/export-master-docx`、`GET /api/supervision/mreport/export-merged-xlsx`、`GET /api/supervision/mreport/export-all-words`、`GET|POST /api/supervision/mreport/snapshots*`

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
    DEPT->>SUP: 周初/月初自动就绪周月报(1.2s静默保存/线下Word回填) · 母版高保真套打导出 Word 并提交回写台账
    INSP->>SUP: 跨部门【简称】合并预览与执行(留存快照) · 导出合并总表 .xlsx / 全部门 Word .zip / 上会通报台账
```
