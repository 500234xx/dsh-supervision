# 架构视图

督办场景的四张架构图：业务、应用、数据、技术。与底座
[dsh-web-intranet](https://github.com/500234xx/dsh-web-intranet) 的
`docs/architecture.md` 配套阅读——底座管账号/实例/模型/工具箱/审计，
本场景只是跑在其上的一个插件。

## 业务架构

```mermaid
flowchart TB
    subgraph 立项["立项（任务进池）"]
        IMP["导入/识别<br/>纪要、台账（AI 提条目）"]
        MAN["专责手工建单<br/>部门申报"]
    end
    subgraph 落实["落实（任务生效）"]
        ACC["部门管理员定执行人/<br/>标准/时限/频率 → 审批链过"]
        SIM["相似任务强绑定<br/>（AI 比对，专责确认）"]
    end
    subgraph 管控["过程管控"]
        REP["周期填报<br/>执行人报，负责人/领导逐级审"]
        CHG["变更延期<br/>执行人提，三级审"]
        DIR["追加要求<br/>领导随时加，专责知晓"]
        QC["填报质检<br/>AI 三类问题，专责关注"]
    end
    subgraph 收口["收口"]
        CMP["销项打分<br/>领导审批打分（优秀/良好/合格/未完成）"]
        MR["月报汇编<br/>模板生成，一部门一份，导出"]
    end
    IMP --> ACC
    MAN --> ACC
    ACC --> SIM
    ACC --> REP
    REP --> CHG
    DIR --> REP
    REP --> QC
    REP --> CMP
    CMP --> MR
```

角色与联动：**督办专责**管池（建/导入/质检/绑定/月报），**部门管理员**
落实与初审，**部门负责人/分管领导**逐级审批，**主要负责人**终审打分+
追加要求，**执行人**填报与变更。同一人多角色时审批合并只签一次。

## 应用架构

```mermaid
flowchart LR
    UI["同事浏览器<br/>DSH 实例 /user/<名>/"]

    subgraph Inst["用户实例（每用户一容器）"]
        PANEL["dsh-web-supervision 插件<br/>四视角工作台（办理/审批/驾驶舱/台账）<br/>+ 组织管理页 /admin"]
        HOSTJS["host.js 宿主代理<br/>读 DSH_SERVICE_URLS"]
        MCPH["mcp.mjs<br/>headless 智能体 MCP 补位"]
    end

    subgraph Sup["supervision 服务 :8000（本仓）"]
        API["FastAPI /api/supervision/*<br/>任务/填报/审批/变更/考核/月报"]
        ORG["组织与角色<br/>部门三角色/主要负责人/专责"]
        ADM["/admin 管理页<br/>分配角色（人选来自平台名录）"]
        CYC["周期调度<br/>APScheduler 生成各期填报"]
        LLM["AI 四点<br/>识别/查重/质检/月报（经模型网关）"]
    end

    subgraph Base["底座（dsh-web-intranet）"]
        HUB["hub<br/>会话/实例"]
        PLAT["platform<br/>oauth_login 签发共用会话"]
        GW["model-gateway"]
        DBX[("platform-db")]
    end

    UI --> PANEL --> HOSTJS --> API
    MCPH --> API
    API --> DBX
    ORG --> DBX
    LLM --> GW
    API -->|"oauth_login 转平台"| PLAT
    ADM -->|"名录经 hub API"| HUB
```

## 数据架构

```mermaid
flowchart TB
    subgraph PD[("platform-db（与底座共用实例）")]
        subgraph ORG_T["组织域（本场景自管）"]
            D1[("departments / dept_roles<br/>/ user_departments / platform_roles")]
        end
        subgraph SUP_T["业务域（sup_* 前缀）"]
            T1[("sup_tasks / sup_task_depts<br/>任务与部门线（执行人/三角色）")]
            T2[("sup_reports / sup_steps<br/>周期填报与审批链")]
            T3[("sup_changes / sup_directives<br/>变更与追加要求")]
            T4[("sup_categories<br/>类别=可配置（列/层级/自定义字段/流程）")]
            T5[("sup_imports / sup_similar<br/>导入件与相似绑定")]
            T6[("sup_reports_checks / sup_assessments<br/>质检与考核")]
            T7[("sup_mreport_*<br/>月报模板/期次/每部门一份")]
            V[("sup_alembic_version<br/>场景独立迁移链 0002→0018")]
        end
        subgraph BASE_T["底座域（只读不碰）"]
            B1[("isc_users / isc_bizorgs<br/>人名录（ISC 推送，平台落库）")]
        end
    end
    ORG_T -->|"角色映射的是人名录账号<br/>（经 hub 名单，不直连 ISC）"| BASE_T
    SUP_T -->|"唯一例外：seen_users 可用性标记<br/>写平台 0001 迁移建的表<br/>（服务可用性隐含依赖底座迁移先落）"| BASE_T
```

审计边界：底座 `action_log` 只记平台通道行为；本场景审批链/填报历史是
`sup_steps`/`sup_reports` 业务数据，在任务详情内呈现，两向无管道。

## 技术架构

```mermaid
flowchart TB
    subgraph Compose["docker compose（叠加底座编排）"]
        SVC["supervision 服务<br/>compose 片段只声明增量"]
    end
    subgraph Wire["通用接入契约（底座机制，场景不自建）"]
        W1["DSH_SEED_SERVICES<br/>服务自登记 → 反向代理/内网放行/服务地址表"]
        W2["工具箱目录 + 用户安装声明<br/>插件/技能/MCP 三件套 tgz 上架与按需装载"]
        W3["DSH_HEADLESS_INSERTS<br/>headless 智能体 MCP 补位（构建上下文提供 mcp.mjs）"]
    end
    subgraph Ops["运行要点"]
        R1["alembic 自管<br/>版本表在=正常 upgrade<br/>（旧链库 stamp 收编）"]
        R2["--timeout-keep-alive 75<br/>防 CHP 复用竞态"]
        R3["DSH_SUPERVISION_TEST_HOOKS<br/>联调拨期，正式置空"]
    end
    Compose --> Wire
    SVC --> R1
```

测试形态：`tests/` 自带 149+ 用例 e2e（conftest 拉起底座 compose +
本片段，mock-llm 假模型），底座 checkout 经 `DSH_BASE_DIR` 引用，两仓
互不进对方代码。
