# Cockpit, Calendar & Assistant Delta Specification

## MODIFIED Requirements

### Requirement: Five-Panel Cockpit and Deduplicated Four KPIs
Personal overview views and `部门工作台` SHALL render a shared folder-tab paired card (`本周 | 全量`) unifying `待我处理` and `已办 / 应办` (with a 3-segment progress bar) alongside standalone `超期任务` and `全部任务` cards; paired counts SHALL count unique tasks, guarantee `已办 + 待我处理 + 推进待交 = 应办`, advance `已办 / 应办` immediately upon completing a viewer's pending task, and include archived tasks as completed in `全量` mode.

#### Scenario: Category donut matches total task count
- **WHEN** a workspace contains tasks belonging to a disabled or archived category
- **THEN** the cockpit `任务类别构成` donut groups them under `其他类别` so the sum of donut segments equals the `全部任务` count exactly

#### Scenario: Switching time scope from 本周 to 全量 reveals future-deadline tasks
- **WHEN** a user switches the `本周 | 全量` folder tab from `本周` to `全量` in a personal overview or `部门工作台`
- **THEN** `全量已办 / 应办` includes all historically archived tasks (counted as completed) and all active tasks with future deadlines while `超期任务` and `全部任务` remain standalone outside the tabbed frame

#### Scenario: Task detail drawer opens inspector edit drawer cleanly above itself
- **WHEN** an `inspector` opens `TaskDrawer` and clicks `维护任务`
- **THEN** `InspectorEditDrawer` renders visibly above `TaskDrawer` and accepts edits without being occluded behind the parent drawer

#### Scenario: Completing a pending task immediately advances the paired done/due ratio
- **WHEN** a viewer has `待我处理 = 1` and `本周已办 / 应办 = 2 / 5` and completes that pending task (submitting as executor, approving out of department as dept head, approving as leader, or acknowledging a directive)
- **THEN** `待我处理` drops to `0`, `本周已办 / 应办` immediately updates to `3 / 5`, and the 3-segment progress bar shifts the amber pending slice into the teal completed slice

#### Scenario: Multi-branch task assigned to the same user counts as one unique pending task
- **WHEN** a user holds two pending responsible branches belonging to the same task
- **THEN** `待我处理` and top-bar badges display `1` unique task while noting `含 2 条支线待办` in the subtitle and listing both branches inside the drilldown drawer so pending tasks never exceed due tasks
