# Design: Monthly Report Single-Mode Resizable Collab, Style-2 Strip, Classification Tree & System CRUD

## 1. Monthly Report Explicit Launch & Collab ACL Self-Healing
- **Explicit initiation vs auto-creation**:
  - `GET /api/supervision/mreports` no longer calls `ensure_period_mreports` for all enabled departments. Instead it queries `sup_mreport_issues` for `(period_type='monthly', month=norm_key)`.
  - If no `sup_mreport_issues` row exists (or `initiated_at` is empty and zero `sup_mreports` rows exist), return `initiated: false`, `items: []`, plus `dept_candidates` (enabled departments with current month's responsible-branch counts so the inspector immediately sees which departments have tasks!).
  - `POST /api/supervision/mreport/initiate` accepts optional `dept_ids: list[int]` (both JSON and multipart form field `dept_ids` as JSON/comma list). If provided, only those enabled departments are ensured into `sup_mreports` (and unedited empty drafts for deselected departments can be removed cleanly when updating participating departments via `PUT /api/supervision/mreport/participants` or re-initiating, while preserving any department that already has edits or warning clearly).
  - Existing historical months that already have `sup_mreports` rows remain `initiated: true` and work seamlessly without data migration loss.
- **Collab ACL live sync (`sup_mreport_ensure_collab`)**:
  - Keep `POST /api/supervision/mreports/{id}/ensure-collab` strictly guarded by `_mr_editable` (403 for unauthorized or read-only callers); read-only viewers (closed period or `company_readonly_view`) render 1:1 Univer Word via `GET /mreports/{id}/export` into `<DocumentSurface bytes={previewBytes} readOnly />` without requiring write-room ACL.
  - Compute fresh ACL (`_build_dept_mreport_acl`) including `inspectors ∪ dept_head/admin ∪ dept_members ∪ {actor}` as `editor`.
  - When `existing_cid` is present, ALWAYS call `update_collab_acl(existing_cid, acl=acl, locked=bool(mr.closed))` before returning `collab_id`. If the base platform returns `404` (`room_missing`), self-heal by recreating the room (when open & editable) and persisting the new `collab_id`; on transient non-404 errors, fail cleanly without overwriting existing collab content.
- **Single-Mode Resizable `MReportEditor.jsx`**:
  - CSS variable `--sup-mr-drawer-w` (default `min(94vw, 1480px)`, min `720px`, max `98vw`, persisted in `localStorage`) controlled by a smooth left-edge vertical drag handle (`sup-mr-resize-edge`).
  - CSS variable `--sup-mr-ai-w` (default `380px`, min `260px`, max `560px`, persisted in `localStorage`) controlled by a center splitter (`sup-mr-splitter`), plus a top-right button to collapse/expand the AI sidebar for full-width editing.
  - Mode convergence: when `collabInfo.available && collabInfo.collabId`, render ONLY `DocumentSurface(collabId=...)` (no `Segmented` mode switcher, no structured form tab, no Word preview tab). Only when collab service is unavailable (`!collabInfo.available`) fall back to the structured form editor + Word preview toggle.

## 2. Style-2 Paired Cycle Overview Strip (`CycleOverviewStrip.jsx` + `sup.css`)
- Adopt Style ② geometry from the approved visual prototype:
  - Left paired card (`sup-cycle-group` / `sup-cycle-pair`): light neutral border (`1px solid var(--q-line)`), soft surface (`var(--q-surface-1)`), generous top padding (`padding-top: 14px`) to accommodate the centered straddling capsule bridge (`sup-cycle-bridge`: `position: absolute; top: 0; left: 50%; transform: translate(-50%, -50%)`, pill-shaped with `1px solid var(--q-line)`, active segment filled in `--q-brand` with `--q-brand-fg`).
  - Bridge labels: `本周 12/14–20` | `全量` (**zero** `截至当前` anywhere in tab or metric subtitle!).
  - Progress bar track contrast: use `color-mix(in srgb, var(--q-line) 70%, var(--q-surface-2))` (pure token-based, no hardcoded hex) so the full track is crisp on white cards.
  - Right standalone metrics (`sup-overview-side`): clean frameless 2-column strip with subtle center hairline divider (`border-left: 1px solid var(--q-line)`), hover surface tint, and clear active indicator.

## 3. Expanded L1/L2/L3 Classification & Full System CRUD
- **Task Detail (`OverviewSection.jsx`)**:
  - When `catFields.l1_l2_l3 !== false` and any of `l1_name`, `l2_name`, `l3_name` is non-empty, render three distinct key-value items: `一级分类`、`二级分类`、`三级分类` (visible to all roles viewing the task, not hidden behind `isInspector`).
- **Expanded Classification Tree (`DictConfigPanel.jsx` + `categories.py`)**:
  - Group `dictItems` into `L1 → L2 → L3` hierarchy and render all nodes expanded by default (`一级分类` cards → `二级分类` rows → `三级分类` chips/items), with live keyword filtering.
  - Support direct Create / Edit / Delete at every level:
    - Add L1+L2(+L3) directly, or click `+ 新增二级` under an L1, or `+ 新增三级` under an L2;
    - Rename or delete an entire L1 or L2 node via new backend endpoints `PATCH /api/supervision/dict/node` and `DELETE /api/supervision/dict/node` (batch updates/deletes matching rows transactionally with conflict detection and confirmation), and edit/delete individual L3 leaf rows via existing `PATCH/DELETE /api/supervision/dict/{id}`.
- **Category & Department Full CRUD**:
  - `DELETE /api/supervision/categories/{category_id}` (`categories.py`): blocks deletion with HTTP `409` and clear guidance (`该任务类别下存在 N 项督办任务，请先迁移或改为停用`) if referenced by `sup_tasks` or `sup_imports`; otherwise deletes cleanly. `CategoryConfigPanel.jsx` adds Edit Category modal (name, freq, mreport_group), Edit Custom Field modal (edit existing custom field inline instead of delete+recreate), and Delete Category button with confirmation.
  - `DELETE /api/admin/departments/{dept_id}` (`auth_org.py`): blocks deletion with HTTP `409` if referenced by `sup_task_depts`, `sup_mreports`, `user_departments`, `dept_roles`, or `sup_members.dept_tag`; otherwise deletes cleanly. `OrgAdminView.jsx` adds Rename Department modal, Delete Department button with confirmation, and removes the duplicate standalone `督办专责配置` panel (keeping role management unified in the member table).
  - `TemplateSection.jsx`: removes retired `周报模板` segmented switch and `配合重点工作开展情况表` option; adds delete confirmation.

## 4. Flexible Inline Filter & Selection in `BatchProcessDrawer.jsx`
- Add drawer-local filter bar (`关键词搜索` + `任务类别` [all enabled categories, clearable] + `主办部门` + `状态/归档` filter) and local `drawerSelectedIds` state initialized from main ledger's `selectedIds` whenever the drawer opens.
- Render a clean selectable task checklist (with select-all / clear-selection / pagination) directly inside both `导出与修订回导` and `批量发起填报` tabs so the inspector can filter and pick exact tasks without leaving the drawer.
- Keep category selection flexible across all enabled categories (`周月会部署任务`, `年度目标任务`, and any newly enabled category) in both tabs; in `批量发起填报`, show only `常态推进` (`stage === 'active'`) tasks matching filters with clear count and per-row checkboxes.
