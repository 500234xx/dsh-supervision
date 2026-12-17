# Cockpit, Calendar & Assistant Specification

## Purpose

定义「重点工作督办」的可组合多角色导航、专责待办收口驾驶舱、五面板指挥驾驶舱、统一三层树形钻取抽屉、按视图严格隔离的工作日历、内聚「督办助手」与全仓统一分页契约。

## Requirements

### Requirement: Configurable Multi-Cockpit Navigation and Inspector Todo Convergence
`useRoles` SHALL compose visible dashboard/workbench tabs from each member's role-derived defaults or administrator-configured `dashboard_views`: `inspector` defaults to `全景台账` + `全景驾驶舱` (with personal todos converged into `全景驾驶舱` and top-bar badge strictly equal to `本周待我处理`), `leader` defaults to `领导驾驶舱` (and may additionally be granted `全景驾驶舱` in read-only mode), `dept_head` defaults to `部门工作台` + `个人工作台`, and pure `executor` defaults to `个人工作台`.

#### Scenario: Inspector has pending personal todos
- **WHEN** an `inspector` views `全景台账` while having pending review/notice items
- **THEN** `全景台账` renders no redundant personal todo block while the `全景驾驶舱` top-bar tab displays the exact numeric badge matching `待我处理`

#### Scenario: Pure department head opens supervision
- **WHEN** a user holds only `dept_head` (without `leader`, `inspector`, or manual `全景驾驶舱` grant)
- **THEN** the user lands on `部门工作台`, can switch to `个人工作台`, sees `工作日历` and `月报` controls in the top bar, and has no full-company cockpit tab

#### Scenario: Dashboard department and leader rankings follow roster sort order
- **WHEN** a user views `全景驾驶舱` or `领导驾驶舱` rankings (`按部门中心`, `按牵头领导`, and `应办 / 未办督导榜`)
- **THEN** departments and leaders render strictly in configured `sort_no` roster order rather than arbitrary count ordering, with prominent visual progress percentage indicators across lists, branch cards, and reporting forms

### Requirement: Five-Panel Cockpit and Deduplicated Four KPIs
Personal overview views and `部门工作台` SHALL render a Style-2 shared paired card (`本周 | 全量`) unifying `待我处理` and `已办 / 应办` alongside frameless standalone `超期任务` (`deadline < today`) and `全部任务`. Actionable todos (reporting/approval/assignment/plan, excluding ack notices) past `period_end < today` or `activated_at < week_start` SHALL be flagged expired, display an `已过期任务 X 个` badge on `待我处理`, and pin highlighted to the top of todo lists.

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

#### Scenario: Unhandled prior-week todos surface expired badge and top highlight
- **WHEN** a user has 2 actionable tasks (periodic reporting or approvals activated before Monday) still unhandled in the new week
- **THEN** `待我处理` displays the `已过期任务 2 个` alert badge, retains them in the current week's pending/due denominator alongside this week's items, and pins them highlighted at the top of the todo list with prior-week labels

#### Scenario: Task detail displays business classification directly across L1, L2, and L3
- **WHEN** any authorized viewer opens `TaskDrawer` for a task with business classifications configured
- **THEN** `基础信息` directly expands and displays `一级分类`, `二级分类`, and `三级分类` as separate fields instead of a single collapsed `业务分类` string

### Requirement: Unified Three-Level Tree Drilldown Drawers and Batch Handling
All four cockpit drilldown drawers (`待我处理`, `本周已办 / 应办`, `全部任务`, `超期任务`) SHALL render the unified three-level tree `【未办/已办】→【任务类别】→【各部门中心】`, auto-expanding single/small categories, showing batch buttons only for multi-item groups, hydrating pending report summaries in `_my_todos`, and executing multi-selected quick actions via `POST /api/supervision/todos/batch-handle`.

#### Scenario: Leader batch-handles multiple pending approvals and notices
- **WHEN** a leader selects multiple routine approval and notice checkboxes in the `待我处理` drawer and clicks `批量处理（N）`
- **THEN** all selected items complete atomically while items requiring form input or person selection remain non-selectable for individual handling

### Requirement: Silent Sub-Deadline Extraction and View-Isolated Work Calendar
The backend SHALL silently extract sub-deadlines from completion standards without exposing manual milestone editor UI, and `GET /api/supervision/calendar` SHALL accept `view=cockpit|dept|todo|company` to strictly isolate due items and prior-month plan items to the active view and caller role; pure department managers and executors SHALL have direct top-bar access to the `工作日历` drawer.

#### Scenario: Leader and executor inspect work calendar in different views
- **WHEN** a dual-role leader views `工作日历` inside `领导驾驶舱` (`view=cockpit`) or an executor opens `工作日历` (`view=todo`)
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
