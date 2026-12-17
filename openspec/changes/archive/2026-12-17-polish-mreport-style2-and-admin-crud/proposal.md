# Proposal: Polish Monthly Report Collaboration, Style-2 Paired Overview, Classification Tree & System CRUD

## Why

Live multi-role inspection on `https://dsh.500234.cn` surfaced five concrete usability and correctness gaps:
1. **Monthly report launch, editor sizing, dual-mode confusion, and live collab ACL error**: Opening any month silently auto-created drafts for every department even before launch; launching forced all departments with no opt-in checklist; the editor drawer was too narrow and non-resizable; three overlapping left-pane tabs created dual-save confusion; and opening an existing Univer collab room skipped ACL refresh, throwing `{"error":"您不在该协同文档的授权名单内，无权访问"}` when a newly assigned inspector/editor opened another department's report.
2. **Paired cycle overview card visual polish**: Style ①'s thick green frame, protruding tab, faint progress track, and `全量 截至当前` wording felt heavy and awkward.
3. **Business classification visibility and hierarchy maintenance**: Task detail compressed L1/L2/L3 into one inspector-only `业务分类` string, and `系统管理 → 分类词库` displayed a flat table rather than an expanded L1→L2→L3 tree.
4. **Incomplete System Management CRUD & retired leftovers**: `任务类别` lacked rename/edit/delete and custom-field edit; `业务归口部门` lacked rename/delete; `报告模板` still carried retired `周报模板` and `配合重点工作开展情况表` options; `组织与权限管理` duplicated inspector assignment in a separate standalone card.
5. **Batch Processing drawer lacked inline filtering and task selection**: Users had to leave the drawer, filter/check rows on the main ledger, and reopen the drawer.

## What Changes

- **Monthly Report (`mreport-collab`)**:
  - Stop silently auto-generating all-department drafts on read (`GET /api/supervision/mreports`); uninitiated months show a clear initiation prompt.
  - Add department multi-select checklist to monthly report initiation (`POST /api/supervision/mreport/initiate` accepts `dept_ids`) and post-launch department adjustment (`PUT /api/supervision/mreport/period-depts` or re-initiate sync) so exempt departments stay out of the list and ZIP exports.
  - Fix `sup_mreport_ensure_collab` to always refresh collab room ACL (guaranteeing current authorized editors/viewers are synced, and self-healing if the base room is missing) before returning `collab_id`.
  - Widen `MReportEditor` drawer (`94vw` up to `1480px`), add draggable left-edge width resize handle, draggable center split divider between document and AI sidebar, and collapsible AI reference sidebar.
  - Converge `MReportEditor` strictly to single mode: when base collab service is live, render **only** the Univer live collaborative document (no redundant structured form or preview tabs); automatically fall back to structured form (+ preview) only when collab is unavailable.
  - Clean retired weekly template tab and `配合重点工作开展情况表` from `TemplateSection.jsx`.
- **Style-2 Paired Overview Card (`cockpit-calendar-qa`)**:
  - Upgrade `CycleOverviewStrip.jsx` + `sup.css` to Style ② (centered straddling capsule bridge `本周 MM/DD–DD | 全量`, light-bordered paired card, higher-contrast progress track, frameless right-side `超期任务` / `全部任务` slots) and remove `截至当前` completely.
- **Expanded L1/L2/L3 Classification & Full System CRUD (`auth-roles-org`)**:
  - Expand `OverviewSection.jsx` to render `一级分类` / `二级分类` / `三级分类` directly as three explicit fields visible to all task viewers (when enabled by category config).
  - Refactor `DictConfigPanel.jsx` into a directly expanded L1 → L2 → L3 hierarchy tree with direct add/edit/delete at every level (including level-wide rename/delete endpoints `PATCH/DELETE /api/supervision/dict/node`), search filter, and Excel import/template.
  - Complete full CRUD in `CategoryConfigPanel.jsx` + `categories.py` (rename/edit category, edit custom fields, safe `DELETE /api/supervision/categories/{id}`) and `OrgAdminView.jsx` + `auth_org.py` (rename department, safe `DELETE /api/admin/departments/{id}`), and remove the redundant standalone `督办专责配置` card in `OrgAdminView.jsx`.
- **Flexible Inline Filtering & Selection in Batch Processing (`ledger-sync-import`)**:
  - Add inline search, category, department, and status filters plus task checkboxes (with select-all-filtered) directly inside `BatchProcessDrawer.jsx` across both `导出与修订回导` and `批量发起填报`, keeping all enabled categories flexible without hard-locking categories.

## Impact

- Backend: `service/app/mreport_collab.py`, `service/app/mreports.py`, `service/app/categories.py`, `service/app/auth_org.py`, `service/app/main.py`
- Frontend: `CycleOverviewStrip.jsx`, `sup.css`, `MReportView.jsx`, `MReportEditor.jsx`, `MReportList.jsx`, `TemplateSection.jsx`, `OverviewSection.jsx`, `DictConfigPanel.jsx`, `CategoryConfigPanel.jsx`, `OrgAdminView.jsx`, `BatchProcessDrawer.jsx`, `LedgerView.jsx`
- Docs & Bundle: `docs/specs/supervision.md`, `docs/manual.md`, `service/app/help_kb.py`, `CHANGELOG.md`, `tools/toolbox/dsh-web-supervision-2.5.11.tgz`
