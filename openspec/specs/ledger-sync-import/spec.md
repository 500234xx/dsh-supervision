# Ledger Sync & Import Specification

## Purpose

定义「重点工作督办」的 Fail-Loud AI 纪要与 OCR 识文、导入核对与草稿箱、14/17 列标准大表线下修订与一键回滚、年度目标直达常态推进与柔性发起填报，以及专责与部门统一选单导出契约。

## Requirements

### Requirement: Fail-Loud AI Document Extraction and Scanned/OFD OCR Fallback
Document import SHALL accept `.doc/.docx/.pdf/.ofd/.txt/.md` locally or via personal library picker (`从个人资料库选择`), SHALL call `${DSH_OPEN_API_URL}/doc/extract` and chain `/doc/convert (png_pages)` + `/vision/ocr` for `.ofd` or scanned PDFs, SHALL strip `data:image` noise without short truncation, and MUST fail loudly on timeout, schema error, or unconfigured OCR (`503`) without fake fallbacks.

#### Scenario: Vision OCR service is not configured when uploading an OFD or scanned PDF
- **WHEN** an inspector uploads an `.ofd` or scanned image PDF and base `/vision/ocr` returns HTTP `503`
- **THEN** the backend returns a clear Fail-Loud Chinese error advising administrator configuration and never produces fabricated task rows

#### Scenario: Meeting minutes contain header metadata and embedded base64 images
- **WHEN** an inspector uploads minutes containing attendance header lines (`出席/主持/列席/请假`) and embedded `data:image` payloads
- **THEN** the parser strips base64 image noise, skips header lines without prematurely truncating body sections, preserves 100% verbatim source text, and inherits section headings for department mention checks

### Requirement: Import Normalization, Wildcard Expansion, and Draft Inbox
Import review SHALL support editable `反馈频率`, standardize the issue-date label as `任务下达时间`, default blank `任务下达时间` to the import date only for new rows (leaving existing blank values untouched during revision diffing), normalize year-month deadlines to month-end, bind multiple leaders to a single responsible department in parallel without mismatch warnings, expand dynamic wildcards, and block unknown external units.

#### Scenario: Importing a task with year-month deadline and ordered leaders
- **WHEN** an imported row specifies deadline `2026年12月`, two lead leaders, and two responsible departments
- **THEN** the deadline normalizes to `2026-12-31` and the two leaders pair 1-to-1 in order with the two responsible departments

#### Scenario: Importing a row with two lead leaders and one responsible department
- **WHEN** an imported row specifies two lead leaders and one responsible department
- **THEN** the parser binds both lead leaders in parallel to that single responsible department without emitting a leader-count mismatch warning

#### Scenario: Re-importing an existing task with empty issue date for revision diff
- **WHEN** an inspector exports a task with empty `assign_date` and uploads it without filling `任务下达时间`
- **THEN** the diff preview keeps `任务下达时间` unchanged and never fabricates a diff to today's date

### Requirement: Resumable and Discardable Inspector Draft Inbox
Clicking `暂存核对` during import SHALL save the batch to `sup_imports`, auto-close the drawer, and expose resumable and discardable (`作废`) draft entries in both the inspector-only `立项派单` view and the import empty state.

#### Scenario: Discarding a saved draft batch
- **WHEN** an inspector clicks `作废` on a draft batch in `立项派单` or the import empty state
- **THEN** the draft is removed cleanly after confirmation without affecting any published tasks

### Requirement: Annual Target Fast-Track and Persistent Flexible Dispatch
Default enabled categories SHALL focus on `周月会部署任务` (`ZYH`) and `年度目标任务` (`NDMB`) while keeping unlaunched preset categories disabled in `系统管理`; `年度目标任务` items SHALL enter `常态推进` directly (`按季`), and any dispatched `open` report SHALL surface immediately in personal and department due-task lists regardless of quarter-end.

#### Scenario: Inspector imports annual target decomposition tasks
- **WHEN** an inspector publishes a batch of `年度目标任务`
- **THEN** the created tasks enter `常态推进` directly with default quarterly frequency and remain eligible for batch dispatch

#### Scenario: Inspector dispatches reporting on annual target tasks mid-quarter
- **WHEN** an inspector runs `批量发起填报` on active `年度目标任务` items during a non-quarter-end week
- **THEN** each dispatched responsible branch immediately appears in the executor's `待我处理` and in the department workbench and cockpit `已办 / 应办` lists

### Requirement: 14-Column Ledger Round-Trip Revision, Side-by-Side Diff, and Rollback
The inspector panoramic ledger toolbar SHALL converge export, offline revision/scoring diff, batch dispatch, and history rollback into one **`批量处理`** drawer with built-in flexible filtering (keyword, any enabled task category, department, status) and per-task checkboxes directly inside the drawer. All batch mutations (`excel_sync`, `batch_dispatch`, `batch_delete`) SHALL store snapshots in `sup_ledger_revisions` and support one-click lossless rollback.

#### Scenario: Inspector imports an offline-revised ledger and rolls back a mistake
- **WHEN** an inspector uploads an edited full-field Excel, confirms the side-by-side Diff preview, and triggers rollback from operation history
- **THEN** the service records a snapshot in `sup_ledger_revisions` upon apply and restores all affected task and branch fields losslessly upon rollback

#### Scenario: Inspector rolls back a batch report dispatch
- **WHEN** an inspector runs `批量发起填报` and triggers rollback on that batch in `操作记录与撤回`
- **THEN** all still-unsubmitted `open` reports created by that batch are voided atomically while already-submitted reports are preserved and reported cleanly

#### Scenario: Inspector rolls back a batch delete
- **WHEN** an inspector batch-deletes selected tasks and triggers rollback in `操作记录与撤回`
- **THEN** the batch delete uses soft-delete snapshots in `sup_ledger_revisions` and rollback restores every deleted task and its branches losslessly

#### Scenario: Inspector filters and selects tasks directly inside Batch Processing drawer
- **WHEN** an `inspector` opens `批量处理` without pre-selecting rows in the main ledger, filters by department, keyword, or any enabled task category, and checks specific tasks inside the drawer
- **THEN** both `导出与修订回导` and `批量发起填报` operate strictly on the drawer-checked tasks (or the drawer-filtered subset when none are checked) without forcing the user to close the drawer or locking out enabled categories

### Requirement: Single Full-Field Standard Ledger Export with Category Layout
The system SHALL provide one single full-field Excel export format (including anchor `任务编号`, standard annual column mapping, progress, status, `最终评分`, `考核评语`, and `是否归档`) accessed via `批量处理` for inspectors and a direct `导出台账` button for department workbenches, sorting `周月会部署任务` chronologically and grouping `年度目标任务` with vertical cell merges on `任务名称`, `任务序号`, and `分项指标` (splitting mixed exports into separate sheets).

#### Scenario: Exporting annual target tasks with vertical category merges
- **WHEN** an inspector or department manager exports multiple `年度目标任务` items sharing the same `任务名称`, `任务序号`, and `分项指标`
- **THEN** the generated `.xlsx` workbook includes all fields, vertically merges contiguous identical cells in `任务名称`, `任务序号`, and `分项指标`, and round-trips cleanly on re-upload

#### Scenario: Department manager exports selected tasks directly
- **WHEN** a department head selects tasks in `部门工作台` and clicks `导出台账`
- **THEN** the backend validates visibility to that department's tasks only and directly streams the single full-field `.xlsx` workbook
