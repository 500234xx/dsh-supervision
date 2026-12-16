# Design: Converge Workbench Semantics, Unified Batch Processing & Full-Field Export (v2.5.8)

## 一、四级复用策略

- **① 宿主与平台底座复用**：保持 `host.js`、`api.js` 双前缀网关、`/api/idp/directory` 单入口鉴权与 `@dsh-web/ui` 青衡 2.0 联编不变；零底座仓修改。
- **② 开放标准与往返兼容**：唯一最全字段 Excel 完整遵循公司年度目标标准表头与合并单元格布局，并直接复用 `service/app/xlsx_norm.py` 的合并单元格展开与分组向下继承能力，实现「导出 → 人工微调/修订/增删/终评 → 回导」100% 往返无损闭环。
- **③ 成熟开源库复用**：继续复用 `openpyxl`（`ws.merge_cells` 纵向合并与细框线样式）处理 `.xlsx` 导出解析，不引入新依赖。
- **④ 仓内共享层同源自复用**：
  - 统一 `service/app/ledger_sync.py` 作为全系统**唯一**台账导出与批量操作快照/撤回引擎（`/export/tasks` 与 `/ledger/export-revision` 同源复用同一构建器，彻底清零 `export/briefing` 与双套表格）；
  - 统一前端 `src/shared/ArchiveStatusFilter.jsx`（原 `FinishDateRangeFilter.jsx` 源头演进）为全仓一致的 `未归档（默认）| 已归档 | 全部` + 完结日期区间筛选组件；
  - 彻底删除冗余共享组件 `src/shared/ExportLedgerMenu.jsx`（源头直改，零僵尸文件）。

## 二、后端架构与接口变更

### 1. 默认启停预置类别（`service/app/categories.py`）
- `PRESET_CATEGORIES` 为每项声明 `default_enabled`：`ZYH`、`NDMB` 为 `True`，`L1388_235`、`YDMB`、`LDZS` 为 `False`。
- `_seed_presets()` 在新建类别时按 `default_enabled` 写入 `enabled`；对存量库通过 `sup_settings.key = 'v258_category_scope_applied'` 执行一次性幂等停用 `L1388_235` / `YDMB` / `LDZS`（后续管理员若在系统管理手动重新启用，重启不会覆盖）。

### 2. 月报彻底不进待办（`service/app/tasks_flow.py`）
- 删除 `_my_todos()` 第 5 段 `mreport_fill` 生成逻辑与关联 `batch_handleable` 分支；`sup_todos` 与顶栏待办角标严格只含任务待办，彻底消除角标与 `待我处理` 计数漂移。

### 3. 多领导单部门并行绑定 & 修订 `assign_date` 零假 Diff（`service/app/ledger_sync.py` & `service/app/tasks_flow.py`）
- `pair_leaders_with_depts(lead_leaders, resp_dept_ids)`：新增 `if len(clean_d) == 1: return {clean_d[0]: list(clean_l)}, None`，实现「多个领导 + 单个主办部门」按并行复数绑定（`领导1-某部门、领导2-某部门`）且零误报告警。
- `_parse_14col_rows()`：解析 `assign_date` 时改为 `normalize_flex_date(_v(idx_assign), default_today=False)`，保存原始空字符串；在 `sup_ledger_import_revision_preview()` 对比既有任务时，若上传单元格留空则保留既有任务 `assign_date`（不产生假 Diff），仅在 `sup_ledger_import_revision_apply()` 插入**新增任务**且 `assign_date` 为空时默认写入 `today_cn().isoformat()`。

### 4. 唯一最全字段导出 & 年度合并单元格（`service/app/ledger_sync.py` & `service/app/cockpit.py` & `service/app/xexport.py` & `service/app/main.py`）
- 统一导出列头（19 列最全字段，支持直接修订/终评回导）：
  `任务编号`、`序号`、`任务名称`、`任务序号`、`分项指标`、`工作要求`、`重点工作任务分解`、`任务下达领导`、`分管/牵头领导`、`主办/牵头部门（中心）`、`会办/配合部门（中心）`、`执行人`、`任务下达时间`、`完成时限`、`执行情况`、`完成状态`、`最终评分`、`考核评语`、`是否归档`。
- 排序与分 Sheet 策略：
  - 仅导出 `周月会部署任务`：单 Sheet `周月会部署任务`，按 `(assign_date or '9999-99-99', deadline or '9999-99-99', id)` 时间排序，不合并分类列；
  - 仅导出 `年度目标任务`：单 Sheet `年度目标任务`，按 `(l1_name 出现/字典序, item_seq 数值序, l2_name, seq_no, id)` 分组排序，并对连续相同且非空的 **`任务名称`**、**`任务序号`（同属同一 `任务名称+分项指标`）**、**`分项指标`（同属同一 `任务名称`）** 三列调用 `ws.merge_cells(...)` 纵向合并居中加框线；
  - 混合导出多类别：同一工作簿自动拆为对应类别 Sheet（如 `周月会部署任务`、`年度目标任务`），各自套用上述排序与合并规则；
- 权限与接口收敛：
  - `GET /api/supervision/export/tasks`（供专责批量处理 & 部门工作台直出）与 `GET /api/supervision/ledger/export-revision`（供修订兼容调用）底层调用同一导出函数 `build_unified_ledger_workbook(...)`，按调用人视野隔离（专责全公司 / 部门负责人本部门 / 领导本人下达∪牵头），支持 `ids`、`category_id`、`dept_id`、`archive_status` 过滤；
  - 移除已退役的 `GET /api/supervision/export/briefing` 路由、`sup_export_briefing_tasks`、`export_briefing_ledger_xlsx` 与旧 `export_tasks_xlsx`（源头清零）。

### 5. 全量批量操作快照与一键撤回（`service/app/ledger_sync.py` & `service/app/tasks_flow.py`）
- `sup_tasks_batch_dispatch_report`：收集本次新建的所有 `sup_reports.id` 与涉及任务/支线摘要，写入 `sup_ledger_revisions`（`revision_type='batch_dispatch'`，返回 `revision_id`）。
- `sup_batch_delete_tasks`：改为事务内软删除（`soft_deleted=TRUE, deleted_at, deleted_by`）并在 `sup_ledger_revisions` 留存快照（`revision_type='batch_delete'`，返回 `revision_id`）。
- `sup_ledger_revision_rollback`：按 `revision_type` 分发原子无损回滚：
  - `excel_sync`：沿用既有完整快照恢复；
  - `batch_dispatch`：仅对快照中仍处于 `status='open'` 且 `submitted_at IS NULL` 的填报单执行作废（`status='voided', report_status='已作废'`），已提前提交的保留并在返回结果中透明告知 `skipped_submitted` 数量；
  - `batch_delete`：按快照恢复被软删任务的 `soft_deleted=FALSE, deleted_at=NULL, deleted_by=NULL` 并重算聚合状态。

### 6. `本周 | 全量` 时间范围与年度目标 `open` 派单计入应办（`service/app/cockpit.py`）
- `build_weekly_tasks(..., time_scope: str = "week")`：
  - 修复断点：在 `_append_standard_branch_orders` 中，凡存在未提交 `open` 填报单（包括专责对 `NDMB` 年度目标主动发起的填报单）无论是否季末周均 `should_include = True`！
  - 新增 `time_scope="all"` 模式：所有未归档的在办主办支线（含未来截止日期、含 `pending_accept`、含常态推进 `active`）全部计入应办清单，其中本周期已审结/无进展办结/本部门已结项/本周已归档标 `done=True`，其余待填报/待审批/待指派/待确认标 `done=False`，严格保持 `未办 + 已办 = 应办`；
  - `sup_cockpit_dataset` 新增查询参数 `time_scope=week|all`（默认 `week`），同时返回 `time_scope` 及 `all_due_tasks`（或按参数计算 `weekly_tasks`），确保前端切换 `本周 | 全量` 时毫秒级准确闭环，并支持 `scope=personal` 供普通执行人/部门负责人的「个人工作台」精准拉取个人应办数据。

## 三、前端重构清单

1. **嵌套编辑抽屉层级 Bug 修复**（`src/sup.css`）：
   - 保持 `[data-testid="sup-task-drawer"] { z-index: 1020; }`，增加 `[data-testid="sup-inspector-edit-drawer"] { z-index: 1035; }` 以及嵌套抽屉对应的 `.q-scrim` 层级规则（`z-index: 1034`），彻底解决「维护任务点不开」。
2. **全界面统一 `任务下达时间`**（`OverviewSection.jsx`、`InspectorEditDrawer.jsx`、`CreateDrawer.jsx`、`CandidateList.jsx`、`CategoryConfigPanel.jsx`）：
   - 全部将「交办时间」统一为「任务下达时间」。
3. **统一「批量处理」抽屉与部门工作台单键导出**：
   - 将 `LedgerRevisionDrawer.jsx` 演进重构为 `BatchProcessDrawer.jsx`（3 页签：`导出与修订回导`、`批量发起填报`、`操作记录与撤回`）；
   - `LedgerToolbar.jsx` 右侧移除独立的 `发起填报`、`线下修订 / 打分`、`导出台账 ▾`，收敛为唯一的 **`批量处理`** 按钮（勾选任务行时选中条同步快捷打开批量发起填报 / 批量导出 / 批量软删，且全部可撤回）；
   - `DeptHomeView.jsx` 移除 `ExportLedgerMenu`，右侧仅保留单一直接下载按钮 **`导出台账`**（调用统一 `/export/tasks`），并补齐「任务类别」下拉筛选（默认含周月会 + 年度目标）。
   - 删除死文件 `src/shared/ExportLedgerMenu.jsx`。
4. **个人总览语义统一、`本周 | 全量` 切换与 `未归档（默认）| 已归档 | 全部` 筛选**：
   - `useRoles.js` / `Panel.jsx`：领导 `指挥驾驶舱`、专责 `督办驾驶舱` + `全景台账`、部门负责人 `个人工作台` + `部门工作台`（默认落 `部门工作台`）、执行人 `个人工作台`；
   - `CockpitView.jsx`、`DeptHomeView.jsx`、`TodoView.jsx`：
     - 4 个统计格统一顺序 **`待我处理` → `已办 / 应办` → `超期任务` → `全部任务`**，并在上方提供 **`本周（默认）| 全量`** 分段切换；
     - `TodoView.jsx`（个人工作台）采用统一 4 格（`待我处理`、`已办 / 应办`、`超期任务`、`全部任务`，轻量化呈现零冗余大屏图表，真正闭环 `待我处理 + 已办 = 应办`）；
     - 彻底移除 `mreport_fill` 在 `TodoView`、`DeptHomeView`、`DueApprovalDrawer`、`TodoGroup`、`UnifiedTaskTreeDrawer` 中的死代码分支；
   - `FinishDateRangeFilter.jsx` 演进为 `ArchiveStatusFilter.jsx`（提供 `未归档（默认）| 已归档 | 全部` + 完结日期区间），在 `LedgerView`、`DeptHomeView`、`TodoView`、`CockpitDrillDrawer` 统一复用。
