# Monthly Report & Collaboration Specification

## Purpose

定义「重点工作督办」纯月报的模板发起、自动无审批填写通知、底座 ADR 0010 Univer 多人实时协同与平滑降级、右栏 AI 对照与静默台账回写、封期只读锁定及导出契约。

## Requirements

### Requirement: Pure Monthly Report Scope and Role Visibility
Reporting SHALL operate strictly on a monthly cadence (`月报`) with weekly reports, department-head approval gates, executor material collection, countdown banners, and company master report retired; pure `leader` and pure `platform_admin` SHALL hide the `月报` entry, whereas `inspector`, `dept_head`, and `executor` (even when stacked with `leader` or `platform_admin`) SHALL retain monthly report access.

#### Scenario: Pure company leader opens supervision workspace
- **WHEN** a user holds only `leader` (not `dept_head`, `dept_admin`, `executor`, or `inspector`)
- **THEN** the top bar hides the `月报` entry

#### Scenario: Leader dual-hatting department head opens monthly report
- **WHEN** a user holds both `leader` and `dept_head`
- **THEN** the user can open `月报` and edit only their own department's monthly report

### Requirement: Template Launch with Automatic Non-Approval Fill Notifications
When an `inspector` uploads a monthly Word template and launches a period, the service SHALL push non-approval `mreport_fill` notices into `待我处理` for participating departments (excluding non-department-management inspectors from self-notification, with no manual reminder button); each notice SHALL open the split editor directly and auto-clear upon save or period close.

#### Scenario: Inspector launches a monthly report period
- **WHEN** an `inspector` uploads the monthly `.docx` template and clicks launch
- **THEN** participating departments receive `mreport_fill` items in `待我处理`, non-dept-management inspectors do not receive a self-fill notification, and saving the department report clears the notification without any approval step

### Requirement: Base ADR 0010 Univer Real-Time Collaboration and Graceful Fallback
The monthly report editor SHALL render a full-height split layout — left collaborative canvas via base ADR 0010 `/api/open/v1/collab/*` (`visibility_scope="app_isolated"`) and right AI reference panel with left-aligned `表1-1 / 表2-1` task pills opening `TaskDrawer` — hiding raw task `code` and degrading cleanly to single-user canvas plus dual attached tables if collab is unreachable.

#### Scenario: Collab service is temporarily unavailable
- **WHEN** a department editor opens the monthly report while the base `/api/open/v1/collab/*` service is unreachable
- **THEN** the UI degrades smoothly to single-user canvas and dual attached-table editing without crashing or losing the right-side AI reference panel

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
