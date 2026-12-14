# dsh-supervision

**重点工作督办（`dsh-web-supervision@2.5.7` 全栈一体包双模正式版）**——运行于 [dsh-web-intranet](https://github.com/500234xx/dsh-web-intranet)（内网多用户智能体平台底座 V3）之上的独立全栈 GUI **业务应用**。底座负责统一身份（ISC_SSO）、每用户独立隔离容器、开放公共能力与逻辑模型网关（`DSH_OPEN_API_URL` + `DSH_SERVICE_TOKEN`，含 ADR 0010 Univer 多人实时协同 `/api/open/v1/collab/*`）、能力目录挂载、容器安全防线与静态合规审计；督办场景独立承载重点工作全生命周期闭环管控，界面保持纯业务顶栏定位（不显示底座平台品牌徽章）。

> **快速了解当前场景全貌**：推荐优先阅读 [交互式全角色功能演示手册（离线网页）](docs/重点工作督办-全角色功能演示手册.html)、[重点工作督办（v2.5.7）业务场景全景与实际落地详述](docs/scenario-overview.md) 或 [系统功能与操作说明书](docs/manual.md)。

## 核心能力与 2.5.7 现行基线

| 能力域（对应 `openspec/specs/`） | 现行实现与关键契约 |
|---|---|
| **1. 身份名录、4 角色叠加与安全防线**（`auth-roles-org`） | 仅通过 `GET /api/idp/directory?app=dsh-web-supervision&authorized_only=1` 同步底座 `/ops` 获授本场景的在用实名账号（零强依赖外部组织树）；内部维护 `sup_members`、4 列成员 Excel、通用简称派生与在线配置（`GET/PUT /api/admin/org/dept-aliases`）；**统一收敛为 4 大无冲突可叠加业务角色**（`督办专责`［直接含完整「系统管理」］、`领导`、`部门负责人`［含全部部门管理能力］、`执行人`），底座 `platform_admin` 仅留 `系统管理` 兜底不附带全公司业务视野；领导默认严格 `本人下达 ∪ 本人牵头`（按人按需可授只读 `company_readonly_view`）；全部写接口强制 `source == "browser"` + 同源校验与附件下载沙箱 |
| **2. 任务双轨编号与纯主办闭环**（`task-lifecycle-flow`） | 创建即生成不可变 12 位 `code` + 人类易读 `DB-YYYY-NNN`；四阶段流程（`立项派单`［专责独占草稿箱］→ `标准确认/变更` → `常态推进` → `销项归档`）与专责独占三级分类词库；**全量取消配合流转**（`会办/配合部门` 仅作只读元数据，`_can_manage_links` 阻断非主办改关联）；前置手选 `任务下达领导 *` + 自动建议可选 `牵头领导`（自适应一/两级流转、同层并排纯姓名并行会签、退回全链路 `sup_task_notices` 知晓、常规任务完成终审直归档）；5% 步进填报、无进展防躺平熔断、变更/直改无损草稿保留（`saved_draft`）、有向关联（`+ 关联任务` 与右侧参考一键引用）、仅领导 `下达要求` 与**督办专责独有 `发起考核`** |
| **3. AI 识文导入、14 列修订回滚与统一导出**（`ledger-sync-import`） | 支持本地及「从个人资料库选择」上传 `.doc/.docx/.pdf/.ofd/.txt/.md`，经 `${DSH_OPEN_API_URL}` 串联 `/doc/extract` + `/doc/convert` + `/vision/ocr` **Fail-Loud 零兜底**解析；导入支持可编辑 `反馈频率`、弹性年月折算月末日、多领导-多部门按序 1 对 1 配对、零硬编码通配拆单及可续编/可作废草稿箱；`年度目标任务` 直达 `常态推进`（默认按季），专责常驻勾选 `发起填报` 与一站式 `线下修订 / 打分`（14/17 列导出 → 左右 Diff 回导 → `sup_ledger_revisions` 一键回滚）；专责与部门统一共享勾选 **`导出台账 ▾`**（调用人视野内标准 Excel `/export/tasks` 与弹性时间窗 `#C6EFCE` 标绿上会通报 `/export/briefing`） |
| **4. 多角色导航、五面板驾驶舱、日历与分页**（`cockpit-calendar-qa`） | `useRoles` 可组合多角色导航（专责待办统一收口 `指挥驾驶舱` 首格 KPI 且顶栏带角标、纯部门管理层单主场 `部门督办工作台` 并开放顶栏 `工作日历`、兼任部门负责人的分管领导双切、纯管理员直达 `系统管理`）；4 格去重 KPI（纯下达领导 6 类本周应办）+ 丰满 5 面板（排行 + 琥珀橘本周未办榜 + 全量对齐类别环图 + 12 周趋势 + 可选月日历与本月计划）；四大抽屉统一三层树形模板与 `批量处理`；后台静默提取完成标准子时间节点 + 按 `view=cockpit\|dept\|todo\|company` 严格隔离日历；顶栏全角色「督办助手」与全仓 9 处长列表共享 `Pagination.jsx` |
| **5. 纯月报与底座 Univer 实时协同**（`mreport-collab`） | 收敛为纯月报（纯领导与纯管理员隐藏入口，兼任部门管理层可见本部门月报）；专责上传月度 Word 母版发起后自动向承办部门推送无审批 `mreport_fill` 填写通知进入 `待我处理`；一屏左底座 ADR 0010 Univer 多人实时协同画布（`visibility_scope="app_isolated"`，缺服务平滑降级单人画布+双附表，隐藏任务 `code`）右 AI 对照栏（点击任务滑出 `TaskDrawer`）；纯主办进度计数口径统一、静默回写台账留痕（空进展不覆盖）、手动封期锁定只读与合并表/全部门 Word `.zip` 导出 |
| **6. 双模全栈装载、开放网关与青衡合规**（`platform-packaging`） | 支持模式 A 全栈一体包（唯一 `tools/toolbox/dsh-web-supervision-2.5.7.tgz` 通过底座 7 项离线体检）与模式 B `compose.yml` 叠加；模型网关直连 `${DSH_OPEN_API_URL}/llm/v1` + `Bearer ${DSH_SERVICE_TOKEN}` 单一配置档位（禁追加硬编码 `"dsh-default"`）；前端 `api.js` 双前缀探测并对写操作与结构化 JSON 错误立即停止跨网关重放；直接联编底座 `@dsh-web/ui`（`ui-kit-sync`）并通过 `ui-lint` 与 `R1–R8` 严格门禁 |

## 仓库结构

- `openspec/` — 上游 OpenSpec 活规格目录（`openspec/config.yaml` + 6 大能力域 `openspec/specs/*/spec.md` + 增量变更与归档 `openspec/changes/`）
- `.agents/skills/` — OpenSpec 编排技能与本仓专属六大链路巡检技能 `supervision-chain-governance`（`R7`）
- `service/` — 督办后端（FastAPI + 领域模块化 `service/app/` + 独立 Alembic 迁移 `0001..0034`，表前缀 `sup_*`，版本表 `sup_alembic_version`）
- `plugin/dsh-web-supervision/` — 独立业务应用前端包（`appKind: "business-app"`，直接联编底座 `@dsh-web/ui` 青衡 2.0 组件与 `Univer` 多人协同/版式画布；含实例侧只读代理 `host.js` 与 `lib/client.js` 构建产物）
- `tools/` — 全栈一体包构建器（`pack_all_in_one.py` → 唯一产物 `tools/toolbox/dsh-web-supervision-2.5.7.tgz`）、验证门禁（`verify.py` / `repo-check.py` `R1–R8` / `ui-lint.mjs`）、演示初始化脚本与手册构建器（`build_manual.py` / `build_quickstart.py`）
- `compose.yml` — 开发联调叠加编排片段（可选与底座 `deploy/docker-compose.yml` 组合启动）
- `.github/` — GitHub 原生迭代闭环（`workflows/ci.yml` 严格快检含 OpenSpec 强校验、`pull_request_template.md` 与 `ISSUE_TEMPLATE/`）
- `docs/` — 场景权威文档套件（规格总览、五维架构、ADR、`docs/agents/` 协作准则、操作手册与分角色指南，含同源 `.docx`）
- `tests/` — 单元测试套件（`tests/unit/`）与端到端场景测试（`S` 系列）

## 部署与发布（生产全栈一体包 / 开发叠加编排双模）

```sh
# 方式 A（生产首选）：构建全栈一体包并在底座 /ops「运营管控 -> 能力目录与上架审批」通过 7 项体检后上传授权
python3 tools/pack_all_in_one.py
# 唯一输出 tools/toolbox/dsh-web-supervision-2.5.7.tgz
# 底座自动分配独立库 DSH_APP_DB_URL 与 32200~32299 端口拉起 dsh-app-supervision，
# 经 /services/platform/apps/supervision/* 反代并注入受信 X-DSH-User / X-DSH-Source / X-DSH-Is-Admin

# 方式 B（本机开发叠加底座）：联动 mock-isc / mock-llm 起栈联调
SCENARIO_DIR=$(pwd) docker compose --profile dev-mock -f ../dsh-web-intranet/deploy/docker-compose.yml -f compose.yml up -d --build

# 演示环境一键初始化（口令通过环境变量 DSH_DEMO_PASS / DSH_ADMIN_PASS 传入，严禁明文硬编码）：
export DSH_DEMO_PASS='<账号口令>' DSH_ADMIN_PASS='<管理员口令>'
python3 tools/demo-toolbox-publish.py http://127.0.0.1:31081 tools/toolbox/
python3 tools/demo-org-setup.py http://127.0.0.1:31081
python3 tools/demo-seed.py http://127.0.0.1:31081
```

### 关键环境变量（去硬编码全可配）

| 变量名 | 用途说明 | 缺省 / 回退规则 |
|---|---|---|
| `DSH_OPEN_API_URL` | 底座开放公共能力网关基址（`/doc/extract`、`/doc/convert`、`/vision/ocr`、`/llm/v1`） | 回退 `${DSH_PLATFORM_INTERNAL_URL \| DSH_PLATFORM_URL}/api/open/v1` |
| `DSH_SERVICE_TOKEN` | 托管业务应用单一持久开放网关访问令牌 | 兼容 `DSH_SUPERVISION_API_TOKEN` / `DSH_OPEN_API_KEY` |
| `DSH_LLM_BASE_URL` / `DSH_PLATFORM_MODEL` | 显式覆盖模型网关地址与逻辑模型档位（仅请求单一档位） | 地址回退 `${DSH_OPEN_API_URL}/llm/v1`；模型默认 `dsh-default` |
| `DSH_APP_DB_URL` / `DATABASE_URL` | 独立业务库连接串（Alembic `sup_alembic_version`） | 未设时回退 `DSH_PLATFORM_DB_DSN` + `DSH_PLATFORM_DB_PASSWORD` |
| `DSH_SUP_DEPT_ABBREV_MAP` / `DSH_SUP_DEPT_SHORT_MAP` | 部门简称与报表短名可选环境覆写 JSON | 优先使用 `sup_settings` 在线配置，其次按部门名通用构词派生 |
| `DSH_PRODUCT_NAME` | 后端默认产品显示名 | `重点工作督办` |

## 验证门禁与手册构建

| 命令 | 说明 |
|---|---|
| `python3 tools/verify.py fast --strict` | **日常必跑严格快检（8 项）**：`ruff` / `ui-lint` / `js-check`（`oxlint` + Cordis 严格 Proxy `host.js` + `client.js`） / `shell-syntax` / `ui-kit-sync`（含 `build.mjs --check`） / `repo-check --strict`（含 `R1–R8`） / `compose-config` / 全量单元测试 |
| `python3 tools/rollout.py` | **模式 A 安全热更与全量在线实例插件刷新**：前置门禁 → ACL 快照 → 7 项 `preflight` → 原地上传与 ACL 守护 → `/healthz` 就绪 → 刷新全部在线运行用户实例 `reset-plugins`（防半新半旧） |
| `openspec validate --all --strict --no-interactive` | OpenSpec 6 大能力域活规格与增量变更严格结构校验（`R8`） |
| `python3 tools/repo-check.py --strict` | 仓内文档防漂移、零明文口令（`R4`）、唯一 `.tgz`（`R5`）、`.docx` 同步（`R6`）、六大链路巡检（`R7`）与 OpenSpec 强校验（`R8`） |
| `python3 tools/pack_all_in_one.py` | 自动构建前端 `lib/client.js` 并生成唯一全栈一体包 `tools/toolbox/dsh-web-supervision-2.5.7.tgz` |
| `python3 tools/build_manual.py` | 重建《重点工作督办 · 系统功能与操作说明书》配套 Word 文档 [docs/督办操作手册.docx](docs/督办操作手册.docx) |
| `python3 tools/build_quickstart.py` | 基于 [service/app/help_kb.py](service/app/help_kb.py) 同源重建 [docs/督办分角色快速上手指南.md](docs/督办分角色快速上手指南.md) 与 `.docx` |
| `python3 tools/release_github.py` | 一键严格门禁校验、算 `SHA256SUMS.txt`、打 `v<版本>` 标签并发布带 `.tgz` 与 `.docx` 附件的 GitHub Release（支持 `--dry-run` / `--bump`） |

## 仍未验证与待联调清单（Honest Unverified Ledger）

> 凡未在真实内网目标环境实测的边界均如实登记；单元测试、本地 `mock-isc`/`mock-llm` 或云端联调环境不替代真实内网生产环境终验。

- **已实测验证（2026-12-14 云端全栈容器、真实 PostgreSQL 16 迁移与 2.5.4 六角色全链路实测）**：全栈一体包 `dsh-web-supervision-2.5.4.tgz` 通过底座 `7/7` 离线兼容性体检并保留现网 336 名已授权用户 ACL，已完成管运分离（管理员与专责解耦，兼任平台管理员的领导严格无全景台账且仅见本人下达∪牵头任务）与全仓长列表统一分页的六角色真浏览器核验。
- **待真实内网联调**：真实国网重庆内网 `ISC_SSO` 单点登录/注销/403 全链路，以及内网真实大模型池、文档转换引擎与视觉 OCR 服务在公文批量 `.ofd` / 扫描件 PDF 上的并发稳定性验证。

## 文档导航（唯一事实源）

- [docs/scenario-overview.md](docs/scenario-overview.md) — **重点工作督办（v2.5.4）业务场景全景与实际落地详述（推荐首读）**
- [AGENTS.md](AGENTS.md) — 6 条场景不变式、双层 AI 研发闭环（OpenSpec + Matt Pocock + 链路门禁）与运维命令总纲
- [openspec/config.yaml](openspec/config.yaml) & `openspec/specs/*/spec.md` — **6 大能力域权威活规格（OpenSpec 真相源）**
- [docs/specs/supervision.md](docs/specs/supervision.md) — 场景行为规格总览索引与完整历史修订台账
- [GLOSSARY.md](GLOSSARY.md) — 督办领域标准术语表与禁用旧词
- [docs/agents/spec.md](docs/agents/spec.md) / [engineering.md](docs/agents/engineering.md) / [review.md](docs/agents/review.md) — OpenSpec 演进、工程准则、开发后三道防线收尾与六维洁净度审查规范
- [CHANGELOG.md](CHANGELOG.md) — **标准版本变更账本（Keep a Changelog · SemVer）**
- [docs/architecture.md](docs/architecture.md) — 业务 / 应用 / 数据 / 技术 / 调用时序五维架构视图
- [docs/adr/0001-qingheng-ui-and-modular-layout.md](docs/adr/0001-qingheng-ui-and-modular-layout.md) — 青衡 2.0 视觉体系与前后端领域模块化架构决策记录
- [docs/manual.md](docs/manual.md) — 系统功能与操作说明书（同源 Word 版：[docs/督办操作手册.docx](docs/督办操作手册.docx)）
- [docs/督办分角色快速上手指南.md](docs/督办分角色快速上手指南.md) — 四类岗位一页纸速查卡与排障 FAQ 10 问（同源 Word 版：[docs/督办分角色快速上手指南.docx](docs/督办分角色快速上手指南.docx)）
