# Task Lifecycle & Workflow Specification

## Purpose

定义「重点工作督办」的双轨任务标识、四阶段状态机、纯主办自适应审批链、周期填报与防躺平熔断、无损草稿保留、任务关联、领导下达要求与督办专责独有考核闭环。

## Requirements

### Requirement: Dual-Track Immutable Code and Human-Readable Display Code
Every created task SHALL receive an immutable globally unique 12-character internal `code` and monotonic `seq_no` deriving human-readable `display_code` (`DB-YYYY-NNN`); cross-table references, task links, monthly merges, and Excel round-trip imports SHALL anchor strictly on `code`, while interactive tables and monthly reports SHALL hide raw `code`.

#### Scenario: Task title and owners are edited after creation
- **WHEN** an inspector edits a task's title, deadline, or responsible departments after launch
- **THEN** its immutable `code` remains unchanged and all historical reports, links, and Excel round-trip sync continue matching the same task without duplicates

### Requirement: Four-Stage Lifecycle and Role-Scoped Category Taxonomy
Tasks SHALL follow the four-stage lifecycle `立项派单` (draft batches in `sup_imports`, visible exclusively to `inspector`) → `标准确认/变更` → `常态推进` → `销项归档`; categories SHALL configure field matrix visibility and `mreport_group` (`annual` or `meeting`) via structured tables with `?` `HelpTip` guidance; `Ⅰ/Ⅱ/Ⅲ级` taxonomy SHALL be visible exclusively to `inspector`.

#### Scenario: Non-inspector user views task list and detail drawer
- **WHEN** a leader, department head, department admin, or executor opens task filters or a task detail drawer
- **THEN** the `立项派单` draft stage and `Ⅰ/Ⅱ/Ⅲ级` classification fields are completely hidden

### Requirement: Pure Responsible-Branch Workflow and Read-Only Cooperating Metadata
All execution, standard confirmation, periodic reporting, change requests, assessments, and completion approvals SHALL run exclusively on responsible branches (`kind='resp'`); cooperating departments (`会办/配合部门`) SHALL remain read-only metadata with zero dispatch, zero `已知晓`, zero `coop-note`, and zero task-link write permissions (`_can_manage_links` MUST reject non-responsible branches with `403`).

#### Scenario: Cooperating department member attempts to modify task links
- **WHEN** a user belonging only to a task's cooperating department calls a task-link add or delete endpoint
- **THEN** the backend rejects the operation with HTTP `403` and the frontend exposes no link-management controls

### Requirement: Adaptive One/Two-Level Leader Chain and Parallel Co-Sign
Task creation/import SHALL place required `任务下达领导 *` before `主办部门 *` and suggest optional `牵头领导` only if distinct from issuer; branches without `牵头领导` SHALL route `执行人 → 部门负责人 → 任务下达领导`, while branches with `牵头领导` SHALL finish normal mid-cycle progress at `牵头领导` and escalate standard/abnormal/final-cycle/change/completion to `任务下达领导`.

#### Scenario: One leader rejects during parallel co-sign
- **WHEN** a tier has multiple parallel leader approvers (displayed side-by-side without numbering arrows) and one leader rejects the submission
- **THEN** sibling pending steps at that tier invalidate immediately, the item returns for revision, and rejection notices (`sup_task_notices`) notify relevant managers, lead leaders, and inspectors without duplicating the rejecting actor

### Requirement: Direct Archive on Regular Task Completion Approval
When a regular task branch submits completion (`已完成`) and passes final approval, the task SHALL transition directly to archived state without an extra redundant evaluation step.

#### Scenario: Regular task completion report receives final approval
- **WHEN** an executor submits a regular task report marked `已完成` and the final approver approves it
- **THEN** the task transitions directly to archived state and clears all pending completion actions

### Requirement: Merged First-Time Standard Confirmation and Initial Progress Report
On newly issued meeting tasks (`pending_accept`), `AssignForm` SHALL assign executor and department heads directly with a compact `首次` badge (no inline merge-fill toggle; managers proxy via Department Workbench). Standard confirmation and initial progress SHALL merge into one submission and approval cycle, with the progress bar inside the `首次工作进展` box.

#### Scenario: Weekly meeting task completes first-time merged submission and approval
- **WHEN** a department assigns an executor and submits completion standard, deadline, frequency, and initial progress together on a newly issued `周月会部署任务`
- **THEN** approvers see the progress bar inside the `首次工作进展` box alongside the `首次` badge, and final approval activates the task and completes the first period

### Requirement: Periodic Reporting, Status-Progress Consistency and Attention Ack
Reporting SHALL use 5% step progress (omitting `实际完成时间`), enforce bidirectional consistency (`已完成` ⇔ `100%`) in UI and backend, support `已线下汇报领导` and `撤回重填`, and trigger anti-slacking fuse on 2nd+ `无进展` or near-deadline `< 50%`. Inspectors SHALL select and acknowledge (`我已知晓`, or all when unchecked) items in `需关注事项与质量诊断` (`sup_attention_acks`).

#### Scenario: Executor submits contradictory status and 100% progress
- **WHEN** an executor selects `推进中` with `100%` progress or selects `已完成` with `< 100%` progress
- **THEN** the UI automatically syncs `已完成` ⇔ `100%` and backend validation rejects contradictory payloads with HTTP `400`

#### Scenario: Inspector acknowledges quality diagnosis items in AttentionPanel
- **WHEN** an `inspector` opens `需关注事项与质量诊断` and clicks `我已知晓` with specific items checked (or none checked to acknowledge all)
- **THEN** the acknowledged items are recorded in `sup_attention_acks` and cleared from the attention strip and drawer without silently resolving pending `branch_returned` re-assignment todos

#### Scenario: Executor submits second consecutive no-progress report
- **WHEN** a responsible branch clicks `无进展` for the second consecutive cycle
- **THEN** the form requires an objective reason of at least 5 characters and writes a `无进展熔断预警` entry to `sup_report_checks`

### Requirement: Lossless Draft Preservation, Simplified Task Links and AI Citation
Changes or inspector direct edits SHALL snapshot in-flight report fields and attachment IDs into `saved_draft` and restore them (`draft_restored`). Task links (`sup_task_links`) SHALL be simple undirected links; `SimilarSearchModal` SHALL support in-place task detail preview without losing active form drafts; quoting or running `智能引用关联任务` SHALL only update progress text.

#### Scenario: Inspector directly edits a branch deadline while an executor report is in flight
- **WHEN** an inspector updates a responsible branch's standard, deadline, frequency, or executor while a report is under review
- **THEN** the system saves in-flight report fields and attachment IDs into `saved_draft`, withdraws the stale ticket, and restores the saved draft when the new cycle ticket opens

#### Scenario: Executor cites or runs 智能引用关联任务 from linked tasks
- **WHEN** an executor links another task (without choosing a relation type) and clicks `引用内容` or `智能引用关联任务`
- **THEN** only the `本期进展` text field is populated/drafted from the linked tasks and current task context, leaving `完成状态`, `形象进度`, and attachments untouched

#### Scenario: Single catch-up submission clears overdue prior-week open tickets
- **WHEN** a responsible branch missed last week's report and has an overdue open ticket (`period_end < today`) when the executor submits once in the new week
- **THEN** that single submission clears all open tickets for the branch in one pass while preserving `late=true` for on-time statistics and advancing the current week's done count

### Requirement: Silent Inspector Leader-Step Advancement
When an active approval step belongs to `lead_leader` or `issue_leader`, an `inspector` SHALL have a quiet advancement action inside `TaskDrawer` (`proxy_as_leader=true`) to approve (with completion rating when required) or reject on the leader's behalf when unavailable. Leader steps SHALL NOT enter the inspector's `待我处理` queue or badges, and advancement SHALL record identically to normal leader approval without proxy markers or extra reminders.

#### Scenario: Inspector quietly advances a stalled leader approval step
- **WHEN** an `inspector` opens a task stalled at an active `lead_leader` or `issue_leader` step and advances it from `TaskDrawer`
- **THEN** the workflow advances (or archives with selected rating on final completion) identically to normal leader action without adding proxy labels to the timeline or creating inspector todo reminders

### Requirement: Leader-Only Directives and Inspector-Exclusive Assessments
`下达要求` SHALL be restricted exclusively to the task's `任务下达领导` and `牵头领导` (pushing notices to lead leader, department head, executor, and inspector); `发起考核` SHALL be restricted exclusively to `inspector` (`正向激励` or `负向考核`, description, and mandatory `FileDropzone` evidence) and SHALL route through merged `牵头领导 / 任务下达领导` approval into the task archive.

#### Scenario: Inspector initiates a formal task assessment
- **WHEN** an `inspector` opens a task detail drawer and submits `发起考核` with direction, description, and required evidence attachment
- **THEN** the assessment enters the assigned leader's `待我处理` queue and archives onto the task upon approval, while non-inspector roles cannot see or invoke the endpoint
