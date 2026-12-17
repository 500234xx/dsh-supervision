## MODIFIED Requirements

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
