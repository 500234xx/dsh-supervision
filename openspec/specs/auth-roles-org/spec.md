# Auth, Roles & Organization Specification

## Purpose

定义「重点工作督办」与底座的统一身份只读对接、单入口授权名录、成员归口配置、严格管运分离、领导视野隔离、零硬编码部门简称派生以及写接口与附件安全防线。

## Requirements

### Requirement: Single-Entry Authorized Directory and Zero Org-Tree Dependency
The service SHALL sync authorized real-name users exclusively via `GET /api/idp/directory?app=dsh-web-supervision&authorized_only=1` with zero external org-tree dependency, SHALL manage internal department tags and roles in `sup_members` (with 4-column Excel import/export), and SHALL NOT store passwords, `unit_tag`, or query base tables directly.

#### Scenario: Base platform has zero synced organization tree nodes
- **WHEN** `GET /api/idp/directory?app=dsh-web-supervision&authorized_only=1` returns authorized users without organization tree hierarchy
- **THEN** supervision member management, task dispatch, and cockpit aggregation operate solely from `sup_members.dept_tag` (defaulting to `待分配归口` when unassigned)

#### Scenario: Unauthorized external account calls any supervision endpoint
- **WHEN** a user not authorized for `dsh-web-supervision` in base `/ops` requests supervision pages or APIs
- **THEN** the service responds with HTTP `403` and discloses no task or member data

### Requirement: Unified Four Additive Business Roles and Platform-Admin Isolation
The system SHALL standardize supervision configuration on four freely composable additive business roles — `inspector` (`督办专责`, unifying supervision administration with full operations and full `系统管理`), `leader` (`领导`), `dept_head` (`部门负责人`, subsuming all department management capabilities), and `executor` (`执行人`) — while base `platform_admin` SHALL grant solely bootstrap `系统管理` access without implicitly granting panoramic ledger, create/import, or company-wide visibility.

#### Scenario: Inspector opens System Management without separate admin role
- **WHEN** a user holds `inspector` (without `platform_admin`) and clicks `系统管理`
- **THEN** both `规则与分类配置` and `组织与权限管理` tabs are accessible and writable

#### Scenario: Leader who is also a platform administrator logs in
- **WHEN** a user holds `leader` and `platform_admin` roles without explicit `inspector` assignment or manual `全景驾驶舱` grant
- **THEN** the user lands strictly on `领导驾驶舱` scoped to `本人下达 ∪ 本人牵头`, sees `系统管理` in the top bar, and has zero access to `全景台账`, task creation/import, or global monthly report management

#### Scenario: Executor stacks with leader or platform administrator
- **WHEN** a user holds `executor` alongside `leader` or `platform_admin`
- **THEN** additive composition preserves access to personal `个人工作台` tasks, department monthly report, and work calendar without trapping the user in admin-only mode

### Requirement: Equal Leader Visibility Isolation and Configurable Modular Dashboards
Leaders SHALL default to `本人下达 ∪ 本人牵头` visibility without `principal` or department-role privilege. Dashboard tabs (`company_cockpit` `全景驾驶舱`, `leader_cockpit` `领导驾驶舱`, `dept` `部门工作台`, `todo` `个人工作台`) SHALL default from additive roles and be configurable per member in `sup_members.dashboard_views`, enforcing read-only supervision for non-inspectors on `全景驾驶舱`.

#### Scenario: Department lead leader is not selected on a task
- **WHEN** a leader is configured as `分管领导` of a department but is neither `任务下达领导` nor `牵头领导` of a specific task
- **THEN** that task is excluded from the leader's default `领导驾驶舱`, ledger, calendar, and Q&A results

#### Scenario: Leader is granted Panaromic Cockpit in Organization Settings
- **WHEN** an administrator configures `dashboard_views` to include `company_cockpit` (`全景驾驶舱`) alongside `leader_cockpit` (`领导驾驶舱`) for a leader
- **THEN** both `领导驾驶舱` and `全景驾驶舱` appear in the top navigation bar; `全景驾驶舱` loads full company-wide tasks and metrics in read-only supervision mode while all write, approval, and directive actions on non-participant tasks are disabled and rejected server-side

### Requirement: Canonical Full-Name Organization Mapping, Duplicate Merge, and Configurable Roster Ordering
The service SHALL support atomic duplicate-department merge (`POST /api/admin/departments/{id}/merge` with explicit alias registration), atomic duplicate-account merge (`POST /api/admin/members/merge`), and runtime-configurable `sort_no` ordering (`POST /api/admin/org/reorder` and `POST /api/admin/org/import-roster`) with zero hardcoded organization or leader lists.

#### Scenario: Duplicate department is merged into canonical full name
- **WHEN** an administrator merges a short-name duplicate department into its canonical full-name department
- **THEN** all tasks, responsible/cooperating branches (deduping collisions cleanly), reports, monthly report tables (rebuilding Univer collab on next open), unfilled `dept_roles`, and member assignments migrate atomically, and the short name is registered as an explicit alias preventing future split creation

#### Scenario: Duplicate test account is merged into canonical roster account
- **WHEN** an administrator merges a duplicate legacy username into the canonical roster username
- **THEN** all task leader fields, branch assignments, approval steps, reports, notices, roles, and member records migrate atomically to the canonical username

### Requirement: Zero-Hardcoded Department Alias Derivation and Runtime Configuration
The service SHALL derive unambiguous short department names generically via `derive_unambiguous_dept_aliases` without hardcoded unit dictionaries, and SHALL expose `GET/PUT /api/admin/org/dept-aliases` with precedence `sup_settings` database > environment variables (`DSH_SUP_DEPT_ABBREV_MAP` / `DSH_SUP_DEPT_SHORT_MAP`) > runtime derivation.

#### Scenario: New department name is added without code edits
- **WHEN** a new department center is introduced in `sup_members` or configured via `PUT /api/admin/org/dept-aliases`
- **THEN** reports, cockpit rankings, and ledger exports reflect the configured or derived alias immediately without modifying source code

### Requirement: Browser Write-Channel Guard and Managed Identity Trust
All business and administrative write endpoints SHALL enforce browser-initiated session channel (`source == "browser"`) and same-origin `Origin` / `Referer` checks (returning HTTP `403` for instance tokens or cross-origin calls), and SHALL trust `X-DSH-*` identity headers only when managed Mode A (`DSH_APP_NAME`) is active.

#### Scenario: Instance service token attempts a supervision write endpoint
- **WHEN** an automated container or non-browser client calls a `POST`/`PUT`/`PATCH`/`DELETE` supervision endpoint with `source != "browser"`
- **THEN** the backend rejects the request with HTTP `403` before mutating any state

### Requirement: Attachment Filename Sanitization and Scriptable Download Sandbox
All upload, document import, and download endpoints SHALL sanitize filenames (stripping path separators, `..`, leading/trailing dots, and control characters) and MUST serve scriptable formats (`HTML`, `SVG`, `XML`, `JS`) as `Content-Disposition: attachment` with `text/plain`, `X-Content-Type-Options: nosniff`, and `CSP sandbox`.

#### Scenario: User downloads an uploaded HTML or SVG attachment
- **WHEN** a browser requests an uploaded attachment whose filename or MIME type is scriptable (`html`, `svg`, `xml`, `js`)
- **THEN** the response forces `Content-Disposition: attachment`, `Content-Type: text/plain`, `X-Content-Type-Options: nosniff`, and a sandbox CSP header

### Requirement: Full Administrative CRUD for Categories, Classification Tree, and Departments
`系统管理` SHALL support full create, edit, and safe delete operations for task categories (`DELETE /api/supervision/categories/{id}`), default-expanded L1→L2→L3 business classification tree (`PATCH/DELETE /api/supervision/dict/node`), report templates, and business departments (`DELETE /api/admin/departments/{id}`), blocking deletion with HTTP `409` when referenced by active records, and SHALL unify inspector role editing in the member table without a duplicate standalone card.

#### Scenario: Inspector edits and safely deletes an unused task category or department
- **WHEN** an `inspector` renames a custom task category or department and deletes an unused custom category or department in `系统管理`
- **THEN** the rename updates immediately across the workspace and the unused item is deleted after confirmation, while attempting to delete an item still referenced by tasks or members returns HTTP `409` with clear guidance to disable instead

#### Scenario: Inspector maintains L1, L2, and L3 classifications in expanded tree view
- **WHEN** an `inspector` opens `系统管理 → 规则与分类配置 → 分类词库`
- **THEN** all L1 → L2 → L3 classifications render directly expanded in tree order with inline create, rename, and delete actions at every level
