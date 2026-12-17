# Tasks

- [x] 1. Backend: Fix `sup_mreport_ensure_collab` ACL live sync & self-heal, make `GET /api/supervision/mreports` explicit-launch (no silent all-dept creation), and support `dept_ids` selection on `POST /api/supervision/mreport/initiate` + `PUT /api/supervision/mreport/participants`.
- [x] 2. Backend: Add safe `DELETE /api/supervision/categories/{category_id}`, node-level `PATCH/DELETE /api/supervision/dict/node`, and safe `DELETE /api/admin/departments/{dept_id}`.
- [x] 3. Frontend: Upgrade `CycleOverviewStrip.jsx` + `sup.css` to Style ② centered straddling capsule bridge, stronger progress track contrast, frameless right indicators, and remove `截至当前`.
- [x] 4. Frontend: Refactor `MReportView.jsx`, `MReportList.jsx`, and `MReportEditor.jsx` (explicit launch with department multi-select & post-launch adjustment, wide draggable/resizable drawer + splitter + collapsible AI bar, single-mode Univer collab when available).
- [x] 5. Frontend: Directly expand `一级分类 / 二级分类 / 三级分类` in `OverviewSection.jsx` and rebuild `DictConfigPanel.jsx` as a default-expanded L1→L2→L3 tree with full CRUD.
- [x] 6. Frontend: Complete full CRUD in `CategoryConfigPanel.jsx` (edit category, edit custom fields, safe delete) and `OrgAdminView.jsx` (rename/delete department, remove duplicate standalone inspector card); clean retired weekly/coop leftovers in `TemplateSection.jsx`.
- [x] 7. Frontend: Add inline filters (keyword, any enabled category, department, status) and task checkboxes directly inside `BatchProcessDrawer.jsx` for both `导出与修订回导` and `批量发起填报`.
- [x] 8. Tests, docs & release prep: Add unit tests covering new backend APIs and ACL refresh, bump version to `2.5.12`, update `docs/specs/supervision.md`, `docs/manual.md`, `service/app/help_kb.py`, `CHANGELOG.md`, rebuild manuals/demo/`dsh-web-supervision-2.5.12.tgz`, and pass `verify.py fast --strict`.
- [x] 9. Defense ② & ③: Run independent read-only `code-review` blind audit, fix all must-fix items, deploy `v2.5.12` via `tools/rollout.py`, execute live multi-role browser E2E + Visual QA on `https://dsh.500234.cn`, archive OpenSpec, and push `origin/main`.
