# Tasks: Converge Workbench Semantics, Unified Batch Processing & Full-Field Export (v2.5.8 / v2.5.9)

## 1. 后端源头重构与缺陷修复
- [x] 1.1 更新 `service/app/categories.py`：默认仅启用 `ZYH`（周月会部署任务）与 `NDMB`（年度目标任务），其余 3 类默认停用并一次性幂等迁移存量库（`v258_category_scope_applied`）。
- [x] 1.2 更新 `service/app/tasks_flow.py`：彻底移除 `_my_todos()` 中的 `mreport_fill` 推送逻辑；`sup_batch_delete_tasks` 改为软删除并写入 `sup_ledger_revisions`（`revision_type='batch_delete'`）支持一键撤回。
- [x] 1.3 更新 `service/app/ledger_sync.py`：
  - 修复 `pair_leaders_with_depts()` 支持多领导单部门并行复数绑定零告警；
  - 修复 `_parse_14col_rows()` 与 `sup_ledger_import_revision_preview()` 既有任务空 `assign_date` 不补当天日期（消除假 Diff），仅新增任务默认取导入当日，并统一多主办同执行人/牵头领导去重口径；
  - 统一重构全系统唯一最全字段导出引擎 `build_unified_ledger_workbook()`（周月会按时间排序、年度目标按 `任务名称`/`任务序号`/`分项指标` 分组排序并纵向合并单元格、混合导出拆双 Sheet）；
  - `sup_tasks_batch_dispatch_report` 写入 `sup_ledger_revisions`（`revision_type='batch_dispatch'`），扩展 `sup_ledger_revision_rollback` 支持 `excel_sync`、`batch_dispatch`、`batch_delete` 全量一键撤回。
- [x] 1.4 更新 `service/app/cockpit.py`、`service/app/xexport.py`、`service/app/main.py`：
  - `build_weekly_tasks()` 补齐 `open` 填报单（含年度目标定向发起）立即计入应办，新增 `time_scope=week|all` 参数与 `scope=personal` 个人应办计算；
  - `sup_export_tasks` 与 `sup_ledger_export_revision` 统一走 `build_unified_ledger_workbook()`，彻底清理已退役的 `/export/briefing` 路由、`sup_export_briefing_tasks`、`export_briefing_ledger_xlsx` 与旧 `export_tasks_xlsx`。

## 2. 前端界面收敛与交互修复
- [x] 2.1 修复 `plugin/dsh-web-supervision/src/sup.css` 嵌套抽屉 `z-index` 层级及抽屉展开态 Toast 底栏偏移，彻底解决点击 `维护任务` 被 `TaskDrawer` 压住及 Toast 遮挡底栏的问题。
- [x] 2.2 全前端统一字段命名 `任务下达时间`（替换 `交办时间`），同步核查 `OverviewSection`、`InspectorEditDrawer`、`CreateDrawer`、`CandidateList`、`CategoryConfigPanel`。
- [x] 2.3 重构 `src/shared/FinishDateRangeFilter.jsx` 为 `未归档（默认）| 已归档 | 全部` 归档状态筛选 + 完结日期区间；删除退役的 `src/shared/ExportLedgerMenu.jsx`。
- [x] 2.4 重构 `LedgerRevisionDrawer.jsx` 为统一 `BatchProcessDrawer.jsx`（导出与修订回导 / 批量发起填报 / 操作记录与一键撤回），收敛 `LedgerToolbar.jsx` 与 `LedgerView.jsx` 右上角为单一 `批量处理` 按钮；收敛 `DeptHomeView.jsx` 右上角为单一直接下载按钮 `导出台账` 并补齐任务类别筛选与全类型代办。
- [x] 2.5 更新 `useRoles.js`、`Panel.jsx`、`CockpitView.jsx`、`DeptHomeView.jsx`、`TodoView.jsx`、`DueApprovalDrawer.jsx`、`CockpitDrillDrawer.jsx`、`TodoGroup.jsx`、`UnifiedTaskTreeDrawer.jsx`：统一各角色个人总览语义（领导 `指挥驾驶舱` / 专责 `督办驾驶舱` / 部门负责人与执行人 `个人工作台`），4 格统计条统一顺序并在上方新增 `本周（默认）| 全量` 切换，彻底清零 `mreport_fill` 待办死代码。

## 3. 测试、文档同步与打包构建
- [x] 3.1 更新受影响的既有单元测试并补充 `v2.5.8`/`v2.5.9` 专项单测（类别默认启停、月报不进待办、多领导单部门零告警、空下达时间与双主办同执行人零假 Diff、年度目标合并单元格导出与回导、全量批量操作一键撤回、`time_scope=week|all` 与年度目标 `open` 单进应办）。
- [x] 3.2 升级版本至 `2.5.9`（`package.json`、`CHANGELOG.md`、`docs/specs/supervision.md`、`GLOSSARY.md`、`docs/architecture.md`、`README.md`、`docs/manual.md`、`service/app/help_kb.py` 等），重跑手册与演示构建脚本及 `python3 tools/pack_all_in_one.py` 生成唯一最新 `.tgz` 并清理旧包。

## 4. 三道防线验收与外网真机点测
- [x] 4.1 运行 `python3 tools/verify.py fast --strict`（8 项全绿，0 FAILED）及 `openspec validate --all --strict --no-interactive`。
- [x] 4.2 自动派独立只读子智能体执行 Matt Pocock `code-review`（规范 + 规格 + 六维洁净度盲审）并清零所有「必须改」。
- [x] 4.3 执行 `python3 tools/rollout.py` 部署 `v2.5.9` 至外网测试环境 `https://dsh.500234.cn` 并刷新全部在线实例，使用真实浏览器按受影响角色逐一实测核心动作（`维护任务` 点开保存、部门工作台查看年度目标并代办、`本周|全量` 切换、`批量处理` 导出合并表/修订零假 Diff/批量发起填报与撤回、默认未归档筛选、月报不进待办，`0 console/page error`、`0 非预期 4xx/5xx`）。
- [x] 4.4 归档 OpenSpec 变更至 `openspec/changes/archive/` 并合入 `openspec/specs/`，推送 `origin/main` 并如实声明验证边界。
