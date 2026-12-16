# Cockpit, Calendar & Assistant Specification

## Purpose

定义「重点工作督办」的可组合多角色导航、专责待办收口驾驶舱、五面板指挥驾驶舱、统一三层树形钻取抽屉、按视图严格隔离的工作日历、内聚「督办助手」与全仓统一分页契约。

## Requirements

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
