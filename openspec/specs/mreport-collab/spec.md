# Monthly Report & Collaboration Specification

## Purpose

定义「重点工作督办」纯月报的模板发起、自动无审批填写通知、底座 ADR 0010 Univer 多人实时协同与平滑降级、右栏 AI 对照与静默台账回写、封期只读锁定及导出契约。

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

### Requirement: Base ADR 0010 Univer Real-Time Collaboration and Graceful Fallback
The monthly report editor SHALL open in a wide resizable drawer (draggable left edge, draggable center split, collapsible AI reference panel) and converge to a single left-pane mode: showing ONLY the Univer collaborative document via `/api/open/v1/collab/*` (`visibility_scope="app_isolated"`) when available, and falling back to structured form editing only when collab is unreachable. Opening any existing collab room SHALL refresh its ACL and self-heal if missing.

#### Scenario: Collab service is temporarily unavailable
- **WHEN** a department editor opens the monthly report while the base `/api/open/v1/collab/*` service is unreachable
- **THEN** the UI degrades smoothly to single-user structured form editing without crashing or losing the right-side AI reference panel

#### Scenario: Newly granted inspector opens an existing department collaborative report
- **WHEN** an `inspector` opens another department's monthly report that already has a `collab_id`
- **THEN** `POST /api/supervision/mreports/{id}/ensure-collab` refreshes the room's ACL with current authorized editors before returning `collab_id` so the Univer iframe loads cleanly without authorization errors

#### Scenario: Collab service is active without redundant mode switches
- **WHEN** the base `/api/open/v1/collab/*` service is available
- **THEN** the editor renders only the live collaborative document canvas alongside the resizable/collapsible AI reference sidebar with no redundant structured-form or preview tabs

### Requirement: Responsible-Branch Metering and Silent Ledger Write-Back
Monthly report progress statistics and summary prose SHALL count strictly responsible-branch metrics (`filled_resp_count / total_resp_count`), distinguishing auto-imported progress from manual edits; saving department edits SHALL silently sync non-empty progress updates back to the ledger with `mreport_sync` trace and MUST NEVER overwrite existing progress with blank text.

#### Scenario: Department saves a monthly report with an unchanged empty row
- **WHEN** a department saves monthly report edits where one task row's progress cell is empty while another row has updated text
- **THEN** only the non-empty row syncs to the supervision ledger with an `mreport_sync` trace and the existing ledger progress on the empty row remains intact

### Requirement: Period Read-Only Lock and Multi-Format Export
Inspectors SHALL be able to manually close an active monthly report period into read-only lock, clearing remaining `mreport_fill` notices, and export both merged Excel workbooks and all-department Word `.zip` archives.

#### Scenario: Inspector closes a monthly report period
- **WHEN** an `inspector` closes an active monthly report period
- **THEN** all department reports in that period become read-only, pending `mreport_fill` notices clear, and merged Excel / all-department `.zip` Word exports remain available
