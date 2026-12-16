# Cockpit, Calendar & Assistant Delta Specification

## MODIFIED Requirements

### Requirement: Composable Multi-Role Navigation and Inspector Todo Convergence
`useRoles` SHALL compose the 4 business roles additively around a unified personal overview model: `leader` uses `指挥驾驶舱`, `inspector` uses `督办驾驶舱` + `全景台账` (with personal todos converged into `督办驾驶舱` and top-bar badge strictly equal to `待我处理`), `dept_head` uses `部门工作台` + `个人工作台`, and pure `executor` uses the lightweight `个人工作台`.

#### Scenario: Inspector has pending personal todos
- **WHEN** an `inspector` views `全景台账` while having pending review/notice items
- **THEN** `全景台账` renders no redundant personal todo block while the `督办驾驶舱` top-bar tab displays the exact numeric badge matching `待我处理`

#### Scenario: Pure department head opens supervision
- **WHEN** a user holds only `dept_head` (without `leader`, `inspector`, or `company_readonly_view`)
- **THEN** the user lands on `部门工作台`, can switch to `个人工作台`, sees `工作日历` and `月报` controls in the top bar, and has no full-company cockpit tab

### Requirement: Five-Panel Cockpit and Deduplicated Four KPIs
Personal overview views and `部门工作台` SHALL keep the 4 summary cards (`待我处理`, `已办 / 应办`, `超期任务`, `全部任务`) with a top `本周（默认）| 全量` switch preserving `未办（含待我处理）+ 已办 = 应办`; `部门工作台` SHALL show all department task categories including `年度目标任务` with one-click `代办`; task lists SHALL filter by `未归档（默认）| 已归档 | 全部` instead of implicit `recent30`.

#### Scenario: Category donut matches total task count
- **WHEN** a workspace contains tasks belonging to a disabled or archived category
- **THEN** the cockpit `任务类别构成` donut groups them under `其他类别` so the sum of donut segments equals the `全部任务` count exactly

#### Scenario: Switching time scope from 本周 to 全量 reveals future-deadline tasks
- **WHEN** a user switches the time-scope toggle from `本周` to `全量` in a personal overview or `部门工作台`
- **THEN** `已办 / 应办` immediately includes all active unarchived tasks with future deadlines alongside current-week items while preserving `未办 + 已办 = 应办`

#### Scenario: Task detail drawer opens inspector edit drawer cleanly above itself
- **WHEN** an `inspector` opens `TaskDrawer` and clicks `维护任务`
- **THEN** `InspectorEditDrawer` renders visibly above `TaskDrawer` and accepts edits without being occluded behind the parent drawer
