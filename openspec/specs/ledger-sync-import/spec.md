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
Import review SHALL support editable `反馈频率`, default `任务下达时间` to import date, normalize year-month deadlines (`YYYY-MM` / `YYYY年M月`) to month-end, pair multiple leaders with responsible departments 1-to-1 by order, expand `各部门`/`各中心`/`各部门、各中心` dynamically without hardcoded names, and hard-block unknown external units.

#### Scenario: Importing a task with year-month deadline and ordered leaders
- **WHEN** an imported row specifies deadline `2026年12月`, two lead leaders, and two responsible departments
- **THEN** the deadline normalizes to `2026-12-31` and the two leaders pair 1-to-1 in order with the two responsible departments

### Requirement: Resumable and Discardable Inspector Draft Inbox
Clicking `暂存核对` during import SHALL save the batch to `sup_imports`, auto-close the drawer, and expose resumable and discardable (`作废`) draft entries in both the inspector-only `立项派单` view and the import empty state.

#### Scenario: Discarding a saved draft batch
- **WHEN** an inspector clicks `作废` on a draft batch in `立项派单` or the import empty state
- **THEN** the draft is removed cleanly after confirmation without affecting any published tasks

### Requirement: Annual Target Fast-Track and Persistent Flexible Dispatch
Tasks imported under `年度目标任务` SHALL enter `常态推进` directly with a default quarterly (`按季`) reporting frequency; the inspector panoramic ledger SHALL keep the primary filter bar independent from the checkbox selection action bar, providing persistent `发起填报（N）` flexible dispatch and a one-stop `线下修订 / 打分` drawer.

#### Scenario: Inspector imports annual target decomposition tasks
- **WHEN** an inspector publishes a batch of `年度目标任务`
- **THEN** the created tasks bypass standard-confirmation blocking, enter `常态推进` directly with default quarterly frequency, and remain eligible for on-demand `发起填报（N）`

### Requirement: 14-Column Ledger Round-Trip Revision, Side-by-Side Diff, and Rollback
The `线下修订 / 打分` workflow SHALL export the standard 14/17-column Excel anchored by immutable `code`, accept offline revisions and annual scoring uploads with a side-by-side Diff confirmation view, persist each applied revision batch in `sup_ledger_revisions`, and support one-click lossless rollback to prior snapshots.

#### Scenario: Inspector imports an offline-revised ledger and rolls back a mistake
- **WHEN** an inspector uploads an edited 14-column Excel, confirms the side-by-side Diff preview, and subsequently triggers rollback from revision history
- **THEN** the service records a revision snapshot in `sup_ledger_revisions` upon apply and restores all affected task and branch fields losslessly upon rollback

### Requirement: Unified Multi-Select Ledger Export Across Inspector and Department Workbenches
Both the inspector panoramic ledger and department workbench (`全部任务` / `超期任务`) SHALL support checkbox multi-selection and share the unified **`导出台账 ▾`** menu exposing caller-scoped standard Excel (`GET /api/supervision/export/tasks`) and meeting briefing Excel (`GET /api/supervision/export/briefing` with `7d|week|since_date` `#C6EFCE` highlight and RFC 5987 filename).

#### Scenario: Department manager exports selected tasks as a meeting briefing
- **WHEN** a department head selects three tasks in the department workbench and chooses `导出上会通报台账` with `highlight_window=7d`
- **THEN** the backend validates visibility to that department's tasks only and streams a valid `.xlsx` briefing highlighting items updated within 7 days in `#C6EFCE` with RFC 5987 filename encoding
