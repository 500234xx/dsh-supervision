# Monthly Report & Collaboration Specification

## Purpose

定义「重点工作督办」纯月报的模板发起、左右一一对应无格式纯文本编辑（左侧完整承接模板正文并留白附表进展、右侧带出 AI 与任务历史最新进展参考且绝不代填）、任务单字段对齐双附表（年度 7 列含完成标准、周月会 5 列纯主办）、专责填写进度计量与禁空提交校验、静默台账回写、封期只读锁定及统一公文版式 Word 导出契约。

## Requirements

### Requirement: Pure Monthly Report Scope and Role Visibility
Reporting and template configuration SHALL operate strictly on a monthly cadence (`月报`) with weekly reports, weekly templates, cooperative-department tables, head approval gates, executor material collection, countdown banners, and master report retired. Pure `leader` and pure `platform_admin` SHALL hide the `月报` entry, while `inspector`, `dept_head`, and `executor` retain access.

#### Scenario: Pure company leader opens supervision workspace
- **WHEN** a user holds only `leader` (not `dept_head`, `dept_admin`, `executor`, or `inspector`)
- **THEN** the top bar hides the `月报` entry

#### Scenario: Leader dual-hatting department head opens monthly report
- **WHEN** a user holds both `leader` and `dept_head`
- **THEN** the user can open `月报` and edit only their own department's monthly report

#### Scenario: Inspector configures report templates in System Management
- **WHEN** an `inspector` opens `系统管理 → 规则与分类配置 → 报告模板`
- **THEN** only monthly report templates and responsible-department attached tables are shown, with zero retired weekly template tabs or cooperative-table options

### Requirement: Template Launch with Automatic Non-Approval Fill Notifications
Monthly report periods SHALL require explicit initiation rather than auto-creating all-department drafts on read. During initiation (and post-launch updates), an `inspector` MAY select participating departments (`dept_ids`) and optionally upload a monthly `.docx` template; participating departments edit directly via the top-bar `月报` entry with no approval gate, manual reminder button, or `mreport_fill` items in `GET /api/supervision/todos`.

#### Scenario: Inspector launches a monthly report period
- **WHEN** an `inspector` uploads the monthly `.docx` template and clicks launch
- **THEN** participating departments can open and collaboratively edit the period directly from the top-bar `月报` entry without any approval step, and `GET /api/supervision/todos` returns zero `mreport_fill` items for all roles

#### Scenario: Uninitiated month shows clear launch guidance without fake all-department drafts
- **WHEN** an `inspector` switches the monthly report workbench to a month that has not been initiated yet
- **THEN** the list remains empty with an explicit launch prompt instead of auto-generating drafts for every enabled department

#### Scenario: Inspector selects only participating departments when launching monthly report
- **WHEN** an `inspector` unchecks exempt departments in the launch dialog and clicks launch
- **THEN** only the checked departments receive monthly report drafts, appear in the period list, and are included in all-department `.zip` Word exports

### Requirement: Paired Plain-Text Monthly Report Workbench and Aligned Task Tables
The monthly report editor SHALL open as a 1-to-1 row-aligned left-edit / right-reference workbench (collapsible reference): left preserves all inspector-imported template chapters/body and renders aligned tables (`附表1` 7-col annual with `完成标准`; `附表2` 5-col meeting) with blank `工作进展` inputs stripping paste formatting to plain text; right shows aligned AI drafts and latest task history with plain-text `复制` only (no auto-fill). Export SHALL apply official Word formatting.

#### Scenario: Department opens a newly initiated monthly report
- **WHEN** a department member opens a freshly initiated monthly report whose inspector uploaded a `.docx` template
- **THEN** the left pane displays all template chapters and template body text with every table row's `工作进展` left blank, while the right pane aligns 1-to-1 showing each task's latest historical progress from the ledger with plain-text copy and task-detail inspection

#### Scenario: User pastes formatted text into the monthly report editor
- **WHEN** a user copies formatted text from Word, a webpage, or the right reference panel and pastes it into a left chapter or table progress input
- **THEN** all rich formatting is stripped into plain text during editing, and official government Word typography is uniformly applied when exporting `.docx`

### Requirement: Fill Progress Metering, Non-Empty Submission and Silent Write-Back
Inspector lists SHALL meter user-authored progress (`已填 X/N 项进展 · 正文 A/B 章`) excluding untouched template boilerplate or historical prefill, with `N` equal to responsible-branch table rows. Draft saves (`暂存草稿`) SHALL update progress bars live; formal submission (`提交月报`) SHALL reject blank chapters or table rows with HTTP `400`; saving/submitting SHALL silently sync only non-empty progress updates (`mreport_sync`) without overwriting ledger progress with blanks.

#### Scenario: Department saves a partial draft and attempts premature submission
- **WHEN** a department fills 2 of 4 table rows and clicks `暂存草稿`, then clicks `提交月报` while 2 rows remain blank
- **THEN** `暂存草稿` succeeds and the inspector list immediately reflects `已填 2/4 项进展`, while `提交月报` rejects with HTTP `400` naming the blank chapters/rows until all items are completed, and only the 2 non-empty rows sync to the ledger without overwriting the 2 blank tasks' historical progress

### Requirement: Period Read-Only Lock and Multi-Format Export
Inspectors SHALL be able to manually close an active monthly report period into read-only lock, clearing remaining `mreport_fill` notices, and export both merged Excel workbooks and all-department Word `.zip` archives.

#### Scenario: Inspector closes a monthly report period
- **WHEN** an `inspector` closes an active monthly report period
- **THEN** all department reports in that period become read-only, pending `mreport_fill` notices clear, and merged Excel / all-department `.zip` Word exports remain available
