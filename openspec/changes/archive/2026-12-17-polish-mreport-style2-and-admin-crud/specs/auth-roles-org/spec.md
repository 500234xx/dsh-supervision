## ADDED Requirements

### Requirement: Full Administrative CRUD for Categories, Classification Tree, and Departments
`系统管理` SHALL support full create, edit, and safe delete operations for task categories (`DELETE /api/supervision/categories/{id}`), default-expanded L1→L2→L3 business classification tree (`PATCH/DELETE /api/supervision/dict/node`), report templates, and business departments (`DELETE /api/admin/departments/{id}`), blocking deletion with HTTP `409` when referenced by active records, and SHALL unify inspector role editing in the member table without a duplicate standalone card.

#### Scenario: Inspector edits and safely deletes an unused task category or department
- **WHEN** an `inspector` renames a custom task category or department and deletes an unused custom category or department in `系统管理`
- **THEN** the rename updates immediately across the workspace and the unused item is deleted after confirmation, while attempting to delete an item still referenced by tasks or members returns HTTP `409` with clear guidance to disable instead

#### Scenario: Inspector maintains L1, L2, and L3 classifications in expanded tree view
- **WHEN** an `inspector` opens `系统管理 → 规则与分类配置 → 分类词库`
- **THEN** all L1 → L2 → L3 classifications render directly expanded in tree order with inline create, rename, and delete actions at every level
