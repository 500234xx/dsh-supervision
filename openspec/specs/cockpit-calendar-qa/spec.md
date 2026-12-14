# Cockpit, Calendar & Assistant Specification

## Purpose

定义「重点工作督办」的可组合多角色导航、专责待办收口驾驶舱、五面板指挥驾驶舱、统一三层树形钻取抽屉、按视图严格隔离的工作日历、内聚「督办助手」与全仓统一分页契约。

## Requirements

### Requirement: Composable Multi-Role Navigation and Inspector Todo Convergence
`useRoles` SHALL compose the 4 business roles additively without conflict: `inspector` personal todos SHALL converge into `指挥驾驶舱`'s first KPI (`待我处理`) with a top-bar count badge; pure `dept_head` SHALL stay on `部门督办工作台` (with top-bar `工作日历` and no redundant cockpit tab); `leader + dept_head` SHALL switch `指挥驾驶舱 | 部门工作台`; stacking `executor` with `leader` or `inspector` without `dept_head` SHALL also expose `我的督办`.

#### Scenario: Inspector has pending personal todos
- **WHEN** an `inspector` views `全景台账` while having pending review/notice items
- **THEN** `全景台账` renders no redundant personal todo block while the `指挥驾驶舱` top-bar tab displays the numeric badge leading to the first KPI `待我处理`

#### Scenario: Pure department head opens supervision
- **WHEN** a user holds only `dept_head` (without `leader`, `inspector`, or `company_readonly_view`)
- **THEN** the user lands on `部门督办工作台`, sees `工作日历` and `月报` controls in the top bar, and has no redundant `指挥驾驶舱` tab

### Requirement: Five-Panel Cockpit and Deduplicated Four KPIs
The command cockpit SHALL display 4 deduplicated KPI cards (`待我处理`, `本周已办 / 应办`, `全部任务`, `超期任务`) plus 5 panels — middle row (`部门/领导履约排行` + amber-orange `本周应办/未办督导榜`) and bottom row (`任务类别构成` donut totaling 100% of `全部任务` + `近 12 周办结趋势` + `可选月工作日历与本月计划`) — with pure issuer leaders counting only their 6 actionable categories in `本周已办 / 应办`.

#### Scenario: Category donut matches total task count
- **WHEN** a workspace contains tasks belonging to a disabled or archived category
- **THEN** the cockpit `任务类别构成` donut groups them under `其他类别` so the sum of donut segments equals the `全部任务` KPI count exactly

### Requirement: Unified Three-Level Tree Drilldown Drawers and Batch Handling
All four cockpit drilldown drawers (`待我处理`, `本周已办 / 应办`, `全部任务`, `超期任务`) SHALL render the unified three-level tree `【未办/已办】→【任务类别】→【各部门中心】`, auto-expanding single/small categories, showing batch buttons only for multi-item groups, hydrating pending report summaries in `_my_todos`, and executing multi-selected quick actions via `POST /api/supervision/todos/batch-handle`.

#### Scenario: Leader batch-handles multiple pending approvals and notices
- **WHEN** a leader selects multiple routine approval and notice checkboxes in the `待我处理` drawer and clicks `批量处理（N）`
- **THEN** all selected items complete atomically while items requiring form input or person selection remain non-selectable for individual handling

### Requirement: Silent Sub-Deadline Extraction and View-Isolated Work Calendar
The backend SHALL silently extract sub-deadlines from completion standards without exposing manual milestone editor UI, and `GET /api/supervision/calendar` SHALL accept `view=cockpit|dept|todo|company` to strictly isolate due items and prior-month plan items to the active view and caller role; pure department managers and executors SHALL have direct top-bar access to the `工作日历` drawer.

#### Scenario: Leader and executor inspect work calendar in different views
- **WHEN** a dual-role leader views `工作日历` inside `指挥驾驶舱` (`view=cockpit`) or an executor opens `工作日历` (`view=todo`)
- **THEN** the cockpit calendar shows only `本人下达 ∪ 本人牵头` items (excluding unrelated department tasks) and the executor calendar shows only tasks assigned to that executor (excluding peers in the same department)

### Requirement: Self-Contained Supervision Assistant Drawer
The top-bar right **「督办助手」** drawer SHALL be open to all authorized roles, pinning the current role's 3-step quickstart card first alongside illustrated guide search (`/help/docs`, `/help/assets/{name}`, `/help/qa`) and management ledger Q&A, packaged 100% inside `dsh-supervision` with zero help files in the base repo.

#### Scenario: Executor opens Supervision Assistant from the top bar
- **WHEN** an executor clicks `督办助手` in the top bar
- **THEN** the drawer opens with the executor 3-step quickstart card pinned at the top and illustrated guide search available locally

### Requirement: Full-App Shared Pagination for Long Lists
All long tables and configuration lists across `系统管理`, panoramic ledger, draft inbox, department workbench, executor ledger, monthly report list, quality diagnostics, and revision history SHALL adopt shared `Pagination.jsx` with page-size switching and automatic hiding when item counts fit on one page.

#### Scenario: Administrator browses a long member list in System Management
- **WHEN** `组织与权限` contains more members than the selected page size
- **THEN** shared `Pagination` renders page navigation and page-size switching, and hides cleanly when filtered results fit within a single page
