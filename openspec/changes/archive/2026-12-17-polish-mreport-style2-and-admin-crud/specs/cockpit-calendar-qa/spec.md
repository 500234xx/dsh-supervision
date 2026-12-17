## MODIFIED Requirements

### Requirement: Five-Panel Cockpit and Deduplicated Four KPIs
Personal overview views and `部门工作台` SHALL render a Style-2 shared paired card with a centered straddling capsule bridge (`本周 MM/DD–DD | 全量`, without `截至当前`) unifying `待我处理` and `已办 / 应办` (with a clear 3-segment progress bar) alongside frameless standalone `超期任务` and `全部任务` indicators. Paired counts SHALL count unique tasks, guarantee `已办 + 待我处理 + 推进待交 = 应办`, advance immediately on completion, and count archived tasks as done in `全量` mode.

#### Scenario: Category donut matches total task count
- **WHEN** a workspace contains tasks belonging to a disabled or archived category
- **THEN** the cockpit `任务类别构成` donut groups them under `其他类别` so the sum of donut segments equals the `全部任务` count exactly

#### Scenario: Switching time scope from 本周 to 全量 reveals future-deadline tasks
- **WHEN** a user switches the Style-2 `本周 | 全量` capsule bridge from `本周` to `全量` in a personal overview or `部门工作台`
- **THEN** `全量已办 / 应办` displays `全量` without `截至当前`, includes all historically archived tasks (counted as completed) and active future-deadline tasks, and keeps `超期任务` and `全部任务` standalone outside the paired card

#### Scenario: Task detail drawer opens inspector edit drawer cleanly above itself
- **WHEN** an `inspector` opens `TaskDrawer` and clicks `维护任务`
- **THEN** `InspectorEditDrawer` renders visibly above `TaskDrawer` and accepts edits without being occluded behind the parent drawer

#### Scenario: Completing a pending task immediately advances the paired done/due ratio
- **WHEN** a viewer has `待我处理 = 1` and `本周已办 / 应办 = 2 / 5` and completes that pending task (submitting as executor, approving out of department as dept head, approving as leader, or acknowledging a directive)
- **THEN** `待我处理` drops to `0`, `本周已办 / 应办` immediately updates to `3 / 5`, and the 3-segment progress bar shifts the amber pending slice into the teal completed slice

#### Scenario: Multi-branch task assigned to the same user counts as one unique pending task
- **WHEN** a user holds two pending responsible branches belonging to the same task
- **THEN** `待我处理` and top-bar badges display `1` unique task while noting `含 2 条支线待办` in the subtitle and listing both branches inside the drilldown drawer so pending tasks never exceed due tasks

#### Scenario: Task detail displays business classification directly across L1, L2, and L3
- **WHEN** any authorized viewer opens `TaskDrawer` for a task with business classifications configured
- **THEN** `基础信息` directly expands and displays `一级分类`, `二级分类`, and `三级分类` as separate fields instead of a single collapsed `业务分类` string
