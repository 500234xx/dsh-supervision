# 督办场景部署与使用（迁自底座 deployment.md 的 S1 章）

## 督办（S1）

- **入口**：侧栏"督办"→ 督办页面；类别按区块折叠展示任务表，
  点行原地展开详情；督办专责有"新建任务"侧边面板。
- **数据**：类别配置和任务都在平台库（`sup_categories`/`sup_tasks`）；
  出厂预置"周月会部署任务"（流程图审批链写在 config JSON 里，
  不是代码分支）。编号 = `<类别码>-<年>-<流水号4位>`，流水号按
  类别递增。
- **权限**：可见范围由 supervision 后端按身份过滤（督办专责全见；部门
  管理员/负责人看本部门任务；执行人看自己；任务上写着的牵头
  领导/下达领导/主要负责人能看）。建任务、取部门带出名单仅
  督办专责（`platform_roles` 的 `inspector`，经
`PUT /api/admin/org/inspectors` 登记）。
- **接口**：`GET/POST /api/supervision/*`（categories、me、depts、
  tasks、tasks/<id>、todos、tasks/<id>/accept、steps/<id>）；
  插件宿主侧按实例令牌代理只读路径（直连
  `http://supervision:8000`），写操作浏览器走
  `/services/supervision/...` 直连。选定责任部门后自动带出部门
  管理员/负责人/分管领导（默认牵头领导）和主要负责人，可改。
- **落实生效（S2）**：任务下发先进 `accept_fill` 环节——出现在
  责任部门部门管理员的"待办"；他填执行人/完成标准/完成时限/
  反馈频率提交后，按类别 `config.accept.steps`（`{role, kind}` 列表）生成步骤
  （角色名解析到任务上的同名字段，相邻同人合并为一步），逐级
  审批；退回带意见回到落实人、可改后重提交（步骤记 round）。
  全部通过后任务 `stage=active` 生效。审批机制是通用的：
  填报、完成、变更环节复用 `sup_steps` 同一套流转。
- **写操作边界**：建任务/落实/审批/填报只认 browser 会话，
  经插件代理或实例令牌发起的写调用一律 403（智能体通道
  是只读的）。页面无会话时 supervision 的 `/oauth_login`
  转去平台完成认证再回页。
- **周期填报（S3）**：supervision 内 APScheduler 每天跑一次周期任务
  `_run_report_cycle`——到类别 `config.report.gen_day`（默认周一）
  给每条生效任务生成本期填报
  （`(task_id, dept_id, period_kind, period_start)` 唯一——多部门
  任务各线各一份，
  重跑/重启不重复），过了 `due_day`（默认周五）还没提交的标
  `late`（未按时反馈，督办专责按 `?late=1` 可查）。执行人原地
  填报完成状态/完成情况/形象进度（"延期"必填延期情况），提交
  后按 `config.report.periods[].steps`（`{role, kind}` 列表）逐级审批（复用 S2 的
  `sup_steps`，stage=`report`）；退回回到执行人可重提交。
  `DSH_SUPERVISION_TEST_HOOKS=1` 时挂 `POST /api/supervision/_cycle`
  （仅平台管理员）供测试拨动时间；compose 默认不开，e2e 环境
  在 `deploy/.env` 里显式置 1，正式部署保持置空。
- **完成销项（S4）**：填报"已完成"并通过周期审批后，按类别
  `config.completion` 开销项步骤——`approver`/`approvers` 为
  审批链，`read` 为查阅对象（进对方"待阅"不卡流程，阅后消失）。
  `completion.score` 为真时最后一步审批必须给评分档
  （优秀/良好/合格/未完成）：未完成 → 任务回推进中，下周期
  继续填报；其余 → 任务 `stage=archived` 归档、不再生成填报、
  仍可查看。销项链任一步"退回"会把该期填报重新置 open 交还
  执行人重提，同轮其余 pending 审批步作废（`voided`）。
- **类别配置（S5）**：督办专责在面板"类别管理"建/改/停用
  类别。配置规范化：`columns`（列显隐）/`required`（建单必填，
  流程必需字段强制在列）/`sources`（upload/sheet/manual/dept）
  /`levels`（分类层级，`field:"dept"` 级由责任部门带出）/
  `custom_fields`（text/number/date/select/user/dept，可必填）
  /各环节 `steps: [{role, kind}]`（kind=approve 卡流程、read
  只阅不卡）。任务建单时快照落实链，周期生成时快照填报链
  （`step_cfgs`/`comp_cfgs`），配置改动不影响在途。季度按
  季末月生成。校验：steps 非 dict→400、weekly 限 1..7、
  due 不早于 gen、period kind 去重、periods 至少一条、
  score 需审批步。停用类别在办任务继续出填报。
- **多责任部门（S7）**：`dept_ids` 多选/`all_depts` 各部门——
  每部门一条线（`sup_task_depts`）独立落实/填报/审批/销项；
  `assist_dept_ids` 配合部门只查看+补充本部门进展
  （POST /tasks/{id}/notes，不走审批）。全部责任线归档任务
  才归档。角色按线解析：线上空缺部门角色回落 dept_roles，
  不回落任务级字段。
- **出厂预置（S8）**：启动幂等补齐六个类别——周月会部署
  （ZYH）、年度目标（NDMB）、"1388"（A1388）、"235"（A235）、
  月度目标（YDMB）、领导指示批示（LDZS）；已有同名/同码
  跳过不覆盖。`完成标准`/`配合部门` 为内置字段。
- **变更和延期申请（S9）**：执行人对本部门线提完成标准/
  完成时限变更（`POST /tasks/{id}/changes`，理由必填）→ 走
  类别 `change.steps` 审批；批过即生效（线字段+主责任线镜像
  任务字段），退回终止。同线一个在途。`sup_steps.report_id`
  为多态父级 id（change 环节存变更 id）。
- **部门自行申报（S10）**：`sources` 含 `dept` 的类别（如月度
  目标任务），部门管理员可申报本部门任务（唯一责任部门、
  不带配合部门），记 `self_declared` 直接进落实审批。主要负责
  人在落实审批时可指定不纳入督办（`included=false`，默认
  纳入）；未纳入任务仍可填报/审批、详情有标记、列表按
  `?included=0` 过滤——只是不进总览统计（S13/S14 按此过滤）。
- **台账导入（S11）**：`sources` 含 `sheet` 的类别头部出现
  "台账导入"。专责上传 Excel → 平台规整（`xlsx_norm`：合并
  单元格回填、跳标题行、去隐藏列、纯数字日期转 ISO、0~1
  小数进度转百分数）存 `sup_imports.normalized` → 专责实例
  里的智能体经插件代理 `GET/POST /import?id=` 读表并交回
  候选任务表 → 专责在页面增删改后"确认导入"才逐条建任务
  （一格多部门拆多责任线），台账已有完成情况补一条
  `period_kind='import'` 的已完成填报当最近一期进展。
  上传/确认/作废只认 browser 专责；读和交候选专责实例会话
  亦可。确认前不产生任何任务。
- **文件识别（S12）**：`sources` 含 `upload` 的类别头部出现
  "文件识别"。专责上传 Word/PDF → 平台文档模块
  （`doc_extract`，MarkItDown）转文本存 `sup_imports`，扫描件
  等转不出文字 422 明确提示 → 智能体同样经
  `GET/POST /import?id=` 读文本交候选（交办时间/建议部门）→
  专责在同一候选表增删改后确认入库。识别协议写成插件预装
  技能 `skills/sup-doc-import`。
- **总览与角标（S13）**：`GET /stats` 按当前用户可见范围算
  六个数（在办/到期周·月/超期/本周应办/待办/待阅，
  `included=false` 不计）+ 点击过滤 id 集 + 各启用类别本期
  上报率（各责任线最新一期填报已提交/全部）。面板顶部数字
  条点击筛选、类别/部门/状态筛选行、类别头上报率、待办
  勾选"批量通过"（前端逐条走步骤端点）、侧边栏
  督办入口图标右上角未办数角标 20s 轮询（`sidebar.toggle.badge`
  是全局单例槽、被 settings-general 占用，故挂自家图标）。
- **图表区（S14）**：面板底部"图表"默认折叠，展开才调
  `GET /charts`（可见范围、未纳入不计）。部门承办数/办结率
  柱线双轴、类别占比饼图、近 12 周应办结/按时办结折线、
  本月到期日历（自绘月网格，点日出任务清单）。ECharts 按需
  打包进插件 bundle，文本色跟随 DSH 主题变量。
- **领导追加要求（S15）**：牵头领导/下达领导/主要负责人
  （含线牵头领导）在可见任务上 `POST /tasks/{id}/directives`
  追加最新要求 → 未知晓前挂专责待办（`directive`），专责
  `POST /directives/{id}/ack` 知晓即消；详情 `directives`
  留历次记录，执行人填报横幅带最新一条。
- **智能体工具（S16）**：平台 /mcp 暴露
  `sup_tasks`/`sup_task_detail`/`sup_todos` 只读 +
  `sup_report_draft`（仅执行人可写草稿）；无提交/审批/
  评分工具——责任动作只认浏览器会话。填报页"让智能体
  起草"开预填会话，草稿 `sup_reports.draft` 回显进表单，
  提交后清空。
- **填报质检与考核（S17）**：提交填报后平台后端经模型网关
  （`DSH_LLM_GATEWAY_URL`+`LITELLM_MASTER_KEY`，不经实例）
  出质检判定写 `sup_report_checks`——只给专责看；坏填报进
  `GET /attention`"需要关注"；模型失败/超时提交照常。
  专责 `POST /tasks/{id}/assess` 发起考核（说明+佐证 base64），
  类别 `assess.steps` 定审批链，预置空链录入即归档。
- **相似任务关联（S18）**：新任务入库时平台后端调模型与
  在办任务比对（限在办+最近100控规模；失败不挡入库），
  候选写 `sup_similar`(pending)；专责 confirm/dismiss 或
  手工 `POST /links` 绑定、`DELETE` 解除。详情 `links`
  带对方最新进展供填报"引用"；绑定不自动同步。
- **月报（S19）**：模板 `sup_mreport_templates`（正文章节+
  附表）；`POST /mreport/issues` 发起某月一期→每部门一份
  `sup_mreports`：附表自动填当月最新进展、首章统计句平台
  直算。编辑锁一人（POST /lock），PUT 存正文+附表，
  /draft 供智能体写 sections，负责人 /submit 提交、专责
  action=reject 退回；/plan-tasks 把本月工作计划转下月
  dept 申报候选。
