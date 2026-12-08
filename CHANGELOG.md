# Changelog（版本更新日志）

本仓库所有面向业务与平台集成的重要变更均记录于此。格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [语义化版本 2.0.0（SemVer）](https://semver.org/lang/zh-CN/)。

---

## [2.4.0] - 2026-12-08

### 新增 (Added)
- **P0-1 周月报回写督办台账留痕与状态/进度不一致智能联动提醒**：周月报提交或合并回写督办台账时自动写入 `sup_branch_events(action='mreport_sync')` 流转留痕（`周月报统稿校准`）；当回写正文提及 `已完成 / 已办结 / 全面完成 / 100%` 而主办支线仍处于未达 `100%` 的在办状态时，自动标记 `sup_task_depts.mreport_sync_hint` 并在任务详情提示同步提报正式办结（正式填报后自动清除）。
- **P0-2 配合支线「免审协同随手记」（零审批直通本部门周月报）**：新增 `POST /api/supervision/tasks/{id}/branches/{dept_id}/coop-note`（`sup_task_depts.{coop_note,coop_note_by,coop_note_at}`），配合执行人或部门管理层在确认知晓前后均可免审批随时记录协同进展（自动完成待知晓确认、0 审批节点、零阻塞主线），并自动带入本部门周月报《配合重点工作开展情况表》第 5 列。
- **P0-3 按人可授「全公司只读监督视野」与周月报「部门负责人审签关」**：成员配置新增 `company_readonly_view`（`全局只读监督` 徽章），默认保持 `我的分管与下达`（`本人下达 ∪ 本人牵头`），获授领导可在驾驶舱切换 `我的分管与下达 | 全公司总览（只读）`（`?view_mode=company` / `?scope=company`）只读巡检全公司驾驶舱、台账、任务详情与周月报；新增周月报审签策略 `GET|PUT /api/admin/org/mreport-policy` 与第 7 态 `待主任签发（pending_head）`，支持部门管理员 `呈主任审签`、部门负责人待办（`mreport_signoff`）一键 `主任签发上报` 或 `退回综合员修改`（内部退回不触发已合并总表失效）。
- **P0-4 部门内周月报向经办人一键征集素材（`sup_mreport_inputs`）**：新增迁移 `0032` `sup_mreport_inputs` 表及 `GET /api/supervision/mreports/{id}/inputs`、`POST .../inputs/{request,submit,adopt}`；部门管理层在周月报编辑器点击 `征集经办人素材` 一键向本部门当期事项经办人派发征集待办（`mreport_input`），经办人在「我的督办 → 待我办理」弹窗回传事项进展与下期计划要点，支持编辑器内 **`一键采纳已回传素材入稿`** 并同步作为 AI 智能分类汇编事实源。
- **P1-1 上会通报台账弹性标绿时间窗与周月报例会实绩统计窗口**：`GET /api/supervision/export/briefing` 新增 `highlight_window=7d|week|since_date`（配 `since_date=YYYY-MM-DD`），支持按「近 7 天更新标绿（推荐例会）/ 自然本周更新标绿 / 指定日期以来标绿」切换 `#C6EFCE` 淡绿高亮范围；新增 `PUT /api/supervision/mreport/period-config`（`stats_from / stats_to / submit_deadline`）支持按例会周期自定义周月报实绩统计起止日并实时重算统计导语。
- **P1-2 复杂长周期任务阶段里程碑节点与 AI 智能拆解预警**：主办支线新增结构化阶段里程碑表（`sup_task_depts.milestones`：节点目标、中文节点时限、完成勾选）与 `POST /api/supervision/tasks/{id}/branches/{dept_id}/milestones-ai`（Fail-Loud 大模型智能提炼 2～5 个阶段节点）；常态填报支持勾选已完成节点，未完成节点逾期自动打标 `里程碑滞后` 并推入专责 `需要关注` 预警。
- **P1-3 连续/临期「无进展」防躺平熔断与变更/直改无损草稿附件保留**：首次 `本周无进展` 保持一键免审清零；当连续第 2 次及以上点击无进展，或距截止日 ≤ 3 天（含超期）且进度 `< 50%` 时自动触发熔断，要求填写不少于 5 字客观原因（`no_progress_reason`）并自动写入 `无进展熔断预警`；执行人发起变更或专责维护修改核心参数自动撤回在途工单前，系统自动将已填草稿与附件快照存入 `sup_task_depts.saved_draft`，重发新单时自动无损恢复原草稿并重绑附件。
- **P1-4 部门内执行人批量移交（AB 角代办）与多支线（`≥ 5`）紧凑矩阵视图 / 一键汇总呈批**：新增 `POST /api/supervision/depts/{dept_id}/batch-reassign` 与部门工作台 `批量移交执行人` 弹窗，无缝移交本部门在办支线与在途待填工单；任务详情支线数 `≥ 5` 时自动默认呈现 `紧凑矩阵 | 详情卡片` 分段视图（异常滞后部门置顶），并支持牵头领导与专责 `一键汇总各支线进展呈报下达领导`。
- **P2-1 跨期计划兑现核查、《公司级综合总报告.docx》AI 统稿套打与截稿倒计时催办通报词**：周月报工作台新增期次截稿倒计时牌与 `复制催办通报词` 一键群发文案复制；新增 `GET /api/supervision/mreport/fulfillment-check` 自动核查上期工作计划要点与在办事项在本期的兑现率；新增 `POST /api/supervision/mreport/master-ai-draft`、`PUT .../master-sections` 与 `GET .../export-master-docx`，一键 AI 提炼并精修全公司四章综合正文 + 横版 A4 合并五列总附表导出《公司级综合总报告.docx》。

---

## [2.3.0] - 2026-12-08

### 新增 (Added)
- **跨部门周月报合并预览、总表导出、全套 Word 打包与台账双向回写**：新增 `GET /api/supervision/mreport/merge-preview`、`POST /api/supervision/mreport/merge`、`GET /api/supervision/mreport/export-merged-xlsx` 与 `GET /api/supervision/mreport/export-all-words`；支持单部门进展直出、多部门按序以 `【部门简称】进展` 自动聚合（空进展绝不覆盖原台账数据），一键导出多工作表合并总任务表 `.xlsx`（含源分解表原位回填页）与全部门公文 Word `.zip` 压缩包，并支持部门提交或专责合并时同步将微调进展回写督办任务台账与部门支线。
- **公文 Word 母版（`.docx`）上传识别、高保真套打与线下 Word 回收回填**：新增 `POST /api/supervision/mreport/templates/parse-docx`（支持确定性规则嗅探与 Fail-Loud 大模型原文逐字防幻觉章节/锚点识别）及 `POST /api/supervision/mreports/{id}/import-docx` 线下填报 Word 一键解析回填；导出时原位保留母版页眉页脚与奇偶页码、自动剥离 `备注：` 填表说明段落并守护竖版至横版 `<w:sectPr>` 分节符，内置生成与母版套打统一遵循固定值 30 磅行距及黑体/楷体/仿宋四级公文字体规范（AI 智能汇编同步支持参考母版样章句式节奏）。
- **周月报期次快照时间线、一键回滚与已合并退回失效护栏**：新增 `sup_mreport_snapshots` 表（迁移 `0031`）与 `GET /api/supervision/mreport/snapshots`、`POST .../snapshots/{id}/rollback`、`GET .../snapshots/{id}/download`，在提交、退回、合并、回滚关键节点自动留存快照；已合并（`merged`）部门被退回重编时自动标记当期 `merged_stale=true`，醒目提醒旧汇总总表已失效需待重交后重新合并。
- **年度重点工作分解表多级列头向下继承、`各部门/各中心` 零硬编码通配拆单与实际完成时间（`completed_date`）**：Excel 导入原生适配多级分解表列头（自动识别 `任务名称 → Ⅰ级分类`、`分项指标 → Ⅱ级分类`、`重点工作任务分解 / 工作要求 → 任务内容` 并支持分组空单元格向下继承及既有进展/状态百分比带入），动态零硬编码展开 `各部门`（`*部`）、`各中心`（`*中心`）与 `各部门、各中心`（全部启用部门）通配责任单位；进展填报与任务维护新增可选 `实际完成时间（completed_date）`。
- **上会通报版督办台账一键导出**：新增 `GET /api/supervision/export/briefing` 与全景台账 `导出上会通报台账` 入口，按当前角色权限视野与筛选条件自动生成带 `总体情况` 统计导语、`推进中60%` 状态进度合并列、`实际完成时间` 列及本周更新事项淡绿底（`#C6EFCE`）高亮的标准通报 `.xlsx`。

### 优化变更 (Changed)
- **周月报协同列表与编辑器体验升级**：周月报列表新增状态胶囊筛选栏（`全部 | 草稿待编 | 编写中 | 已退回 | 已提交 | 已合并`）与 `已填 X/Y 项进展 · 正文 M/N 章` 完成度进度条；编辑器新增完成度汇总条、1.2s 防抖静默自动保存状态胶囊（守护中文输入法 `isComposing` 零打断并在预览/导出/提交前自动刷盘）以及提交前漏填项核对与台账回写确认弹窗。
- **零原生系统控件清零与全量青衡 `@dsh-web/ui` 组件化**：全面清退浏览器原生 `<datalist>`、`<input type="file|checkbox|number">` 与 `window.confirm`，统一升级为青衡 `@dsh-web/ui` 交互组件——公文 `.docx` 母版挂载、周月报「导入 Word 回填」弹窗与 4 列成员配置 Excel 批量导入弹窗统一采用拖拽与点击双模 `FileDropzone`；一二三级分类词库与成员部门中心归口输入统一采用 `isComposing` 安全的 Portal 浮层联想 `SuggestInput`；全量多选复选框、排序号/数字扩展字段、部门简称映射表与二次确认统一采用无障碍 `CheckControl`、`NumberStepper`、带引导空态 `DataTable`（`一键带入建议行`）及 `useConfirm` 模态确认。
- **青衡 2.0 企业级微交互与动效系统**：新增基于 GPU 友好 `transform` / `opacity` 与非对称缓动令牌（`--sup-ease-*` / `--sup-dur-*`）的微交互体系，覆盖跨视图平滑切场、卡片与待办列表错落渐显、条件区块 `CollapseBox` `0fr -> 1fr` 零抖动渐进展开、履约排行与周月报完成度进度条生长动画、自动保存状态胶囊呼吸反馈、聚焦自适应拓宽 `SearchInput`、结构化骨架屏加载态（`Skeleton` / `TableSkeleton`）及 `prefers-reduced-motion` 无障碍减动效适配。

---

## [2.2.1] - 2026-12-08

### 新增 (Added)
- **扁平「手动必填任务下达领导 + 可选牵头领导」一/两级自适应审批**：新建与纪要导入将必填 `任务下达领导 *` 前置且默认留空；选入主办部门按中心分管领导自动建议可选 `牵头领导`（与下达领导重合自动留空）；无牵头领导支线直达 `任务下达领导` 一级终审，有牵头领导支线走两级协同流转（同人跨级后置合并）。
- **统一 `待我处理` 抽屉与一键 `批量处理`**：合并驾驶舱多口径待办入口为统一 `待我处理`，全行左侧对齐复选框，新增底部 `批量处理（N）` 与后端事务化聚合接口 `POST /api/supervision/todos/batch-handle`（一次完成常规审批、最新要求知晓、配合知晓与阶段汇报审阅）。
- **主办闭环与配合「已知晓」零阻塞拆分**：配合支线仅保留部门内指派与配合人员点击 `已知晓` 即移入个人只读台账，不填完成标准与进展，全程零阻塞主线汇总生效与销项。
- **四阶段流程与专责独占 `立项派单` 草稿箱**：全生命周期收敛为 `立项派单`（仅督办专责可见，`暂存核对` 自动关窗入库）→ `标准确认/变更` → `常态推进` → `销项归档`；支持从「个人资料库」一键选入会议纪要或台账。
- **零硬编码部门简称派生与结构化配置改造**：新增通用汉语机构构词法简称自动派生 `derive_unambiguous_dept_aliases` 与在线配置接口 `GET/PUT /api/admin/org/dept-aliases`；任务类别开放 `周月报归集分组（annual / meeting）`；模板章节/列头、类别下拉选项与部门简称映射全面升级为结构化可编辑表格，所有说明收敛进 `?` 帮助气泡。
- **场景全景落地详述与一键发版基础设施**：新增 [docs/scenario-overview.md](docs/scenario-overview.md)（附 9 张纯业务界面实测截图）、根目录 [CHANGELOG.md](CHANGELOG.md) 与一键规范发版脚本 [tools/release_github.py](tools/release_github.py)。

### 优化变更 (Changed)
- **底座开放能力与模型网关收敛**：模型网关统一按 `DSH_LLM_BASE_URL` / `DSH_LLM_GATEWAY_URL` → `${DSH_OPEN_API_URL}/llm/v1` 寻址，采用单一持久令牌 `DSH_SERVICE_TOKEN` 与单一配置模型档位（移除硬编码 `"dsh-default"` 二次兜底）；服务端默认应用名收敛为 `重点工作督办`，业务顶栏去除底座品牌徽章。
- **DSH 单入口授权名录、多中心分管与 4 列 Excel**：成员来源收口为 `GET /api/idp/directory?app=dsh-web-supervision&authorized_only=1`，支持按人编辑部门中心与多选 `分管部门中心（leader_dept_ids）`，导出/导入精简为 4 列标准模板（`账号 | 姓名 | 部门中心 | 督办角色`）；`组织与权限` 开放 `空话套话质量检测` 可见角色与特批名单配置。
- **严格 `本人下达 ∪ 本人牵头` 领导视野隔离与驾驶舱 4 指标**：所有领导平等仅查看本人下达或本人牵头任务（仅督办专责与管理员见全公司全量）；驾驶舱与部门工作台统一 4 格核心指标（含任务级 `本周已办/应办` 月季末周折算、默认在办+近 30 天完结配完结区间），排行默认优先展示 `按部门中心 | 按牵头领导`。
- **常态填报体验与变更自动撤回重发工单**：形象进度改为 5% 递增下拉，新增 `已线下汇报领导`（免空话检测）与 `本周无进展` 一键免审关窗；执行人 `申请变更` 或专责 `维护任务` 修改核心参数时自动撤回在途工单并按新标准重发；`下达要求` 升级为四方直推。

### 缺陷修复 (Fixed)
- **跨网关误回退假 `403` 修复**：修复 `api.js` 对写操作（非 `GET/HEAD`）及非 HTML 结构化 JSON `5xx` 错误错误重放至备选前缀导致吞掉真实后端错误的问题。
- **纪要解析头部截断与章节继承修复**：拆分会议头部元数据行（`主持/出席/列席/请假` 改为 `continue` 不再截断正文）与文末版记停止行；显式部门点名校验继承所属上级章节小标题上下文，防止子句省略部门名时被误清空。
- **表单容错、中文导出与独立 CI 加固**：补充 `CreateDrawer` / `InspectorEditDrawer` / `ImportDrawer` 未保存修改关闭确认、`DatePickerCn` 中文日期校验与红框警示、RFC 5987 中文导出文件名，并在 GitHub Actions CI 中补齐前端测试依赖 `esbuild`。

### 清理移除 (Removed)
- 清退 `主要负责人（principal）` 特权、导入顶部 `批次默认任务下达领导`、`允许切换全公司总览` 开关、`所属单位（unit_tag）` / `按所属单位` 排行及历史冗余 `docs/materials/`、`docs/plans/` 目录。

---

## [2.2.0] - 2026-12-06

### 优化变更 (Changed)
- **全平台组件库与 `Univer` 预览同源收敛**：删除静态旧组件副本，前端构建直接联编底座 `@dsh-web/ui` 最新组件库；任务 `.docx/.xlsx` 附件与周月报版式预览统一接入 `<DocumentSurface />`（`Univer` 在线版式与免 PDFium 高清逐页图）。
- **文档抽取统一收口与单仓 CI**：后端移除冗余本地抽取依赖，统一调用底座 `/api/open/v1/doc/extract`；补充 `.github/workflows/ci.yml` 独立门禁流水线与演示脚本双模自动探测。

---

## [2.1.0] - 2026-12-05

### 新增 (Added)
- **青衡 2.0 视觉重绘与零组织树成员归口表**：全面接入青衡 2.0 语义令牌与亮暗双主题适配；新增 `sup_members` 表实现脱离外部组织树的独立成员部门归口与角色管理。
- **`.ofd` 与扫描件 PDF OCR 兜底及周月报防串屏守卫**：打通开放网关 `/doc/convert` + `/vision/ocr` 全链路识别；周报与月报严格绑定当前选中期次禁止异步串屏回写，0 事项部门禁止发送催办。

---

## [2.0.0] - 2026-12-04

### 新增 (Added)
- **DSH V3 双模全栈一体包架构定版**：新增 `tools/pack_all_in_one.py` 一键生成基于 `FROM dsh-web-platform:local` 100% 纯离线容器的 `dsh-web-supervision-<version>.tgz`，支持 `/ops` 7 项兼容性预检一键上架托管独立隔离库与端口池，同时兼容 `compose.yml` 开发叠加运行。

---

## [1.0.11] - 2026-12-03

### 新增 (Added)
- **重点工作督办核心闭环基线**：确立全局唯一不可变 12 位 `code` + 人类易读 `DB-YYYY-NNN` 双轨编号、一二三级标准分类词库、100% 原文一字不落纪要拆单、生效即开放常态随时填报与在途 `撤回重填`、异步 AI 三类质检、四档销项局部退回不连坐、双周期自动就绪四章公文与横版 A4 五列纵向合并附表周月报及自闭环「督办助手」。
