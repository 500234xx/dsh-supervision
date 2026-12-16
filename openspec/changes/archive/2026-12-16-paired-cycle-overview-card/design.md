# Design: Paired Folder-Tab Cycle Overview & Unique-Task Todo Closure

## 1. 唯一任务闭环数学不变量（`service/app/cockpit.py` & `service/app/tasks_flow.py`）
- **统一按唯一任务统计**：
  - `/api/supervision/todos` 返回 `todos`（支线待办明细）及 `todo_task_count`（按 `task_id` 去重任务数）、`todo_item_count`（支线待办总条数）；
  - `compute_cockpit_metrics()` 及前端卡片主数字、顶栏角标均以 `todo_task_count` 为准，副文在 `todo_item_count > todo_task_count` 时显式标注 `含 M 条待办支线`。
- **分视角「本人/本部门已办」判定（`build_weekly_tasks` 扩展 `viewer_role_mode="personal"|"dept"|"leader"|"company"` + `viewer_todos` + `acked_tids_week`）**：
  - `personal`（个人工作台）：执行人已提交本周期进展（`status in ('flow','done')` 且未退回）或本人审批步已 `approved` 且无当前本人待办 → `done=True`；
  - `dept`（部门工作台）：本部门无待指派/待填报/待部门级审批步（`role in ('supervisor_head','dept_head','dept_admin')` 且 `status in ('active','pending')`），球已出部门或已审结 → `done=True`；
  - `leader`（指挥驾驶舱）：本人待审步骤已 `approved` 且无本人待办，或整单已审结 → `done=True`；
  - `company`（督办驾驶舱）：整单/全线完成或本人刚办结专属动作且无剩余未办；
  - 兜底保证：任意 `tid in my_todo_tids` 必定存在于 `week_due_tasks` 与 `all_due_tasks` 且 `done=False`；本周刚签收 `directive` / `return_notice` 且无其他未办项的任务在本周记 `done=True`；
  - `time_scope="all"`（选项 ①）：包含全部历史已归档任务（`done=True`）及全部在办任务（按上述角色已办口径判定）。

## 2. 文件夹凸耳连体卡片 UI 架构（`src/shared/CycleOverviewStrip.jsx` + `src/sup.css`）
- 100% 使用青衡 2.0 语义令牌（`--q-bg-elevated`、`--q-brand`、`--q-warn`、`--q-line`、`--q-text-*`），零硬编码色；
- 左侧 8 列（桌面端）为连体组 `sup-cycle-group`：
  - 顶部居中凸耳标签行 `sup-cycle-tabs`：`本周`（附本周日期如 `12/14–20`）与 `全量`（附 `截至当前`），激活标签底边与连体主体顶边无缝融合；
  - 连体主体 `sup-cycle-pair`：左格 `待我处理`（任务主数字 + 支线拆解副文），右格 `本周/全量已办 / 应办`（`D / N` + 百分比 + 青绿/琥珀/灰三段进度条 + 图例 `已办 D · 待我 P · 推进待交 O`）；
- 右侧 4 列为两张独立卡片：`超期任务`、`全部任务`（清晰落在连体外框之外）。
- `CockpitView`、`DeptHomeView`、`TodoView` 全面复用 `CycleOverviewStrip`，移除分散在页顶的旧 `本周 | 全量` 分段控件。
