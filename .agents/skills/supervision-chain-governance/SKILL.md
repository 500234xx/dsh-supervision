---
name: supervision-chain-governance
description: "重点工作督办（dsh-supervision）六大端到端业务与治理链路维护规约、四级复用核查清单与跨模块触点巡检手册。凡修改角色权限与管运分离、领导视野与日历隔离、写接口安全防线、双模网关/模型单档位与 .tgz 打包、纯主办流转/配合只读、纯月报 Univer 协同或全仓共享分页与青衡组件时，必须先阅读本技能并运行 R7 巡检。"
---

# 重点工作督办六大端到端架构链路与治理规约（`supervision-chain-governance`）

本技能是 `dsh-supervision`（「重点工作督办」独立全栈业务应用）跨模块演进与防漂移审查的操作规程，直接对齐 [`docs/architecture.md`](../../../docs/architecture.md) 与 [`openspec/specs/`](../../../openspec/specs/) 六大活规格。

当任务触及以下任一领域时，**必须在改码前对照本技能清点全链路触点，并在交付前跑通 `R7` 自动化巡检**：
1. 角色权限、管运分离（管理员与专责解耦）、领导视野隔离（`本人下达 ∪ 本人牵头` / `company_readonly_view`）或单入口授权名录；
2. 写接口浏览器通道校验、同源 `Origin/Referer`、附件文件名清洗或脚本下载沙箱；
3. 双模 `.tgz` / `compose.yml` 装载、前端双前缀探活禁写重放、宿主 `host.js` 令牌或模型/OCR Fail-Loud 网关；
4. 四阶段任务状态机、纯主办流转/只读配合（含 `_can_manage_links`）、无损草稿保留、专责考核或领导下达要求；
5. 纯月报模板发起（不推待办）、底座 ADR 0010 Univer 协同与静默台账回写；
6. 五面板驾驶舱、隔离工作日历、全仓共享 `Pagination.jsx`、青衡 `@dsh-web/ui` 同步或「督办助手」自包含知识库。

---

## 一、六大端到端业务与治理链路触点地图

### 链路 1：单入口授权名录、管运分离与领导视野隔离
- **端到端路径**：底座 `GET /api/idp/directory?app=dsh-web-supervision&authorized_only=1` → `service/app/auth_org.py`（`sup_members`、4 列成员 Excel、`_is_inspector` / `_is_sup_admin` / `_is_admin`）→ `plugin/dsh-web-supervision/src/app/useRoles.js`（可组合多角色导航矩阵）→ 顶栏与各角色视图（`OrgAdminView`、`LedgerView`、`CockpitView`、`DeptHomeView`、`TodoView`）。
- **硬契约与不变式**：
  - `_is_inspector` 严格仅查 `_inspectors()`（不含底座 `_is_admin`），前端 `isInspector = Boolean(me.inspector)`、`canCreateImport = Boolean(isInspector)`；督办场景管理员已统一并入 `督办专责（inspector）`（直接享有完整 `系统管理`），底座 `platform_admin` 仅留 `系统管理` 兜底不附带全公司视野；4 大业务角色（督办专责/领导/部门负责人/执行人）支持无冲突并集叠加。
  - 普通领导严格 `本人下达 ∪ 本人牵头`，无 `principal` 特权；获授 `company_readonly_view=true` 切换 `全公司总览（只读）` 时非本人参办任务写操作标志一律 `false`。
  - 部门简称统一由 `derive_unambiguous_dept_aliases` 与 `GET/PUT /api/admin/org/dept-aliases` 驱动，零机构硬编码字典。

### 链路 2：双模装载、开放网关直连与前端禁写重放
- **端到端路径**：`tools/pack_all_in_one.py` → 唯一 `tools/toolbox/dsh-web-supervision-<ver>.tgz`（Mode A）或 `compose.yml`（Mode B）→ `plugin/dsh-web-supervision/src/app/api.js`（`MANAGED_SUP_BASE` / `OVERLAY_SUP_BASE` 双前缀探测与 `SUPERVISION_BUSINESS_CODES` 禁写重放）+ `host.js`（`Symbol.for('dsh.hostHubToken')`）→ `service/app/{llm,doc_extract,mreport_collab}.py`（`${DSH_OPEN_API_URL}` + `Bearer ${DSH_SERVICE_TOKEN}`）。
- **硬契约与不变式**：
  - `llm.py` `_gateway_candidates()` 仅返回单一配置档位 `[gw_model]`，严禁追加硬编码 `"dsh-default"` 二次回退；大模型与 `/vision/ocr` 严守 Fail-Loud 不兜底。
  - 严禁直连底座表 SQL、严禁越界调 `/hub/api-ext/*`、严禁将督办业务记录写入底座 `action_log`。
  - 前端源码零公网 `http(s)://` URL（`P-CHECK-5`），`package.json` 零禁用客户端注入模块（`P-CHECK-2`）。

### 链路 3：写通道安全防线与附件下载沙箱
- **端到端路径**：所有业务与管理 `POST/PUT/PATCH/DELETE` 路由 → `service/app/auth_org.py` 浏览器通道校验（`BROWSER_SESSION_REQUIRED`）与同源校验（`ORIGIN_FORBIDDEN`）→ 受管模式 `DSH_APP_NAME` 条件信任 `X-DSH-*` → 上传/导入/下载文件名清洗与脚本格式强制 `attachment` + `text/plain` + `nosniff` + `CSP sandbox`。
- **硬契约与不变式**：
  - 实例令牌通道调用业务写接口一律 `403`；未获本场景授权账号全接口与页面一律 `403`；全仓零明文口令留存（`R4`）。

### 链路 4：纯主办流转、无损草稿、批量处理全撤回与唯一最全字段导出
- **端到端路径**：`service/app/{tasks_flow,reports,ledger_sync}.py` ↔ `plugin/dsh-web-supervision/src/features/{create-import,ledger,task,dept,todo}/`。
- **硬契约与不变式**：
  - 配合部门全量纯只读元数据（零派单、零「已知晓」、零随手记、`_can_manage_links` 阻断非主办增删关联 `403`）。
  - 唯一 19 列最全字段 Excel（周月会按时间排序，年度目标纵向合并 `任务名称`/`任务序号`/`分项指标` 且往返无损，混合导出自动拆 Sheet，退役 `/export/briefing`）；全景台账收敛为单一 `批量处理`（修订回导、批量发起填报、批量软删全量写 `sup_ledger_revisions` 支持一键撤回），部门工作台保留单一 `导出台账` 直下按钮；仅领导可发 `下达要求`，仅 `inspector` 可发 `发起考核`。

### 链路 5：五面板驾驶舱、隔离日历、纯月报 Univer 协同与静默回写
- **端到端路径**：`service/app/{cockpit,mreports,mreport_collab}.py` ↔ `plugin/dsh-web-supervision/src/features/{cockpit,mreport}/`。
- **硬契约与不变式**：
  - 驾驶舱 / 部门工作台 / 个人工作台统一 4 格总览与 `本周（默认）| 全量` 切换，任务表默认 `未归档`；专责个人待办收口至 `督办驾驶舱` 首格并在顶栏带角标；`任务类别构成` 环图总数 100% 对齐 `全部任务`；`GET /api/supervision/calendar?view=cockpit|dept|todo|company` 严格按视图隔离。
  - 纯月报（前端源码零 `周月报` 残留）：纯领导与纯管理员隐藏入口，兼任部门管理层可见本部门月报；专责上传母版发起**绝不推 `mreport_fill` 进任何角色待办**，由顶栏「月报」直达；左 Univer 协同（`visibility_scope="app_isolated"`，缺服务平滑降级）右 AI 对照，空进展绝不覆盖台账已有进展。

### 链路 6：青衡 2.0 同源同步、全仓统一分页与自包含「督办助手」
- **端到端路径**：底座 `@dsh-web/ui` → `plugin/dsh-web-supervision/lib/client.js`（`ui-kit-sync`）+ `src/shared/Pagination.jsx`（9 处长列表复用）+ `service/app/help_kb.py`（自包含图文帮助知识库）。
- **硬契约与不变式**：
  - 所有长列表与配置表统一复用 `src/shared/Pagination.jsx`，禁止局部手写第二套分页或退回无分页长列表。
  - `package.json` 固定 `dsh.title="重点工作督办"`、`dsh.appKind="business-app"`、`dsh.backend.serviceName="supervision"`，界面内不展示底座品牌徽章。

---

## 二、四级复用优先级核查清单（改码前必查）

1. **① 宿主与底座开放能力优先**：统一身份与名录消费 `/api/idp/directory`，文档/OCR/模型/Univer 协同消费 `${DSH_OPEN_API_URL}`，UI 组件直接联编 `@dsh-web/ui`。
2. **② 开放标准与同构协议优先**：业务应用包 100% 遵循原生 DSH `.tgz`、`SKILL.md` 与 OpenAPI/JSON 标准。
3. **③ 成熟离线开源库优先**：公文与台账复用 `python-docx` / `openpyxl`，零公网运行时依赖。
4. **④ 仓内共享层同源自复用**：分页统一走 `src/shared/Pagination.jsx`，导出菜单统一走共享导出组件，权限判断统一收口 `auth_org.py` 与 `useRoles.js`。

---

## 三、跨模块变更触点检查表

- [ ] **改了角色权限 / 视野 / 导航**：同步核查 `service/app/auth_org.py`、`cockpit.py`、`tasks_flow.py`、`mreports.py`、`useRoles.js` 及 `tests/unit/` 六角色断言。
- [ ] **改了 `plugin/` 或 `service/` 代码**：同步运行 `python3 tools/pack_all_in_one.py` 更新唯一 `.tgz`，并通过 `js-check`（`oxlint` + Cordis 严格 Proxy `host.js` + `client.js` 冒烟）、`ui-kit-sync`（含 `build.mjs --check`）与 `ui-lint`。
- [ ] **改了用户可见行为或交互**：通过 OpenSpec 增量规格同步 `openspec/specs/`，更新 `docs/specs/supervision.md`、`docs/manual.md`、`service/app/help_kb.py`、`CHANGELOG.md`，并重跑 `build_manual.py` / `build_quickstart.py` / `build_demo_html.py`；交付前自动完成独立只读 `code-review` 盲审（`>=3` 文件）+ `rollout.py` 刷新在线实例 + 动作级真机多角色点测（`0 console error` + `0 非预期 4xx/5xx`）。

---

## 四、验收与门禁运行手册（Runbook）

```bash
# 1. 六大链路跨模块不变量专项巡检（R7）
python3 .agents/skills/supervision-chain-governance/scripts/audit_chains.py

# 2. JS/JSX 语义（oxlint no-undef/TDZ/Hooks）+ Cordis 严格 Proxy 宿主与 client.js 冒烟
node --no-warnings tools/js-check.mjs --strict

# 3. OpenSpec 活规格严格校验（R8）与仓内文档红线巡检（R1 ~ R8）
openspec validate --all --strict --no-interactive
python3 tools/repo-check.py --strict

# 4. 全栈一体包打包（改动 plugin/ 或 service/ 后必跑）
python3 tools/pack_all_in_one.py

# 5. 仓内日常统一严格快检门禁（8 项全检：ruff + ui-lint + js-check + shell-syntax + ui-kit-sync + repo-check R1-R8 + compose-config + unit-tests）
python3 tools/verify.py fast --strict

# 6. 模式 A 安全热更与全量在线用户实例插件刷新（防半新半旧容器）
python3 tools/rollout.py --dry-run
```
