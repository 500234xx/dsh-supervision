# dsh-supervision

**重点工作督办（`dsh-web-supervision@2.4.0` 全栈一体包双模正式版）**——运行于 [dsh-web-intranet](https://github.com/500234xx/dsh-web-intranet)（内网多用户智能体平台底座 V3）之上的独立全栈 GUI **业务应用**。底座负责统一身份（ISC_SSO）、每用户独立隔离容器、开放公共能力与逻辑模型网关（`DSH_OPEN_API_URL` + `DSH_SERVICE_TOKEN`）、能力目录挂载、容器安全防线与静态合规审计；督办场景独立承载重点工作全生命周期闭环管控，界面保持纯业务顶栏定位（不显示底座平台品牌徽章）。

> **快速了解当前场景全貌**：推荐优先阅读 [重点工作督办（v2.4.0）业务场景全景与实际落地详述](docs/scenario-overview.md)（内含纯业务界面实测截图、一/两级自适应审批与同层多领导并行会签流程图、可授全公司只读监督视野、阶段里程碑与防躺平熔断、周月报素材征集/主任审签/跨期兑现核查与《公司级综合总报告》统稿机制）。

## 核心能力与 2.4.0 现行基线

| 能力域 | 现行实现与关键契约 |
|---|---|
| **1. 单入口授权、只读监督视野与零硬编码治理** | 仅通过 `GET /api/idp/directory?app=dsh-web-supervision&authorized_only=1` 同步底座 `/ops` 获授本场景的在用实名账号（零强依赖外部组织树）；内部维护 `sup_members`、多中心分管映射（`leader_dept_ids`）、按人可授 **`全公司只读监督视野（company_readonly_view）`**、周月报主任审签策略开关（`GET/PUT /api/admin/org/mreport-policy`）及 4 列标准 Excel 导入导出；支持通用中文构词简称派生 `derive_unambiguous_dept_aliases` 与在线结构化简称/报表短名配置（`GET/PUT /api/admin/org/dept-aliases`） |
| **2. 开放网关直连与双前缀容错** | 模型网关按 `DSH_LLM_BASE_URL` / `DSH_LLM_GATEWAY_URL` → `${DSH_OPEN_API_URL}/llm/v1`、密钥 `DSH_LLM_API_KEY` → `DSH_SERVICE_TOKEN` 单一档位直连（取消硬编码 `"dsh-default"` 二次追加）；文档抽取与扫描件/OFD OCR 走 `/doc/extract`、`/doc/convert`、`/vision/ocr`（Fail-Loud 不兜底）；前端 `api.js` 对写操作及非 HTML 结构化 JSON 错误立即停止跨网关重放，杜绝 `502/503/504 -> 403` 假报错 |
| **3. 规则配置、纪要/分解表拆单与弹性通报导出** | 预置 5 大类别 + 可扩展自定义类别（结构化下拉选项表、周月报归集分组 `mreport_group: annual / meeting`、`?` 帮助气泡）与一二三级标准分类词库（三级分类仅专责可见）；支持本地或「从个人资料库选择」上传 `.doc/.docx/.pdf/.ofd` 即传即析；年度重点工作分解表 `.xlsx` 原生支持多级列头映射与向下继承及 `各部门` / `各中心` / `各部门、各中心` 零硬编码动态通配拆单；前置手动必选 `任务下达领导 *`，按主办部门建议可选 `牵头领导`（重合自动留空），`暂存核对` 自动关窗入专责独占 `立项派单` 列；发布生成不可变 12 位 `code` + `DB-YYYY-NNN` 展示编号，支持按 `code` 零损原地回导、弹性时间窗（`近 7 天 / 自然本周 / 指定日期以来`）一键导出上会通报版督办台账（`/export/briefing`，含 `总体情况` 导语、`推进中60%` 合并列与 `#C6EFCE` 淡绿高亮）及未知外部单位双端硬拦截 |
| **4. 自适应并行会签、退回知晓、配合随手记与 AB 角移交** | 主办支线未设 `牵头领导` 时按 **`执行人 → 部门负责人 → 任务下达领导`** 一级到顶，设有 `牵头领导` 时中间周期正常推进审至牵头领导即结、最后周期/标准/异常/变更/销项走两级协同（同层级多领导并排纯姓名展示与**并行会签**、跨级同人后置合并、退回全链路 `sup_task_notices` 知晓；`≥ 5` 支线任务默认 `紧凑矩阵 \| 详情卡片` 视图与一键汇总呈批）；支持有向任务关联（`等于 / 包含 / 被包含`）；配合支线点击 **`已知晓`** 零阻塞主线并支持 **`配合协同随手记`**（`/coop-note` 免审直通周月报）；部门工作台支持 **`批量移交执行人`**（`/depts/{id}/batch-reassign`）AB 角交接 |
| **5. 阶段里程碑、无进展防躺平熔断与无损草稿保留** | 主办支线支持结构化 **`阶段里程碑`** 与 AI 智能提取（`/milestones-ai`），填报时可直接勾选节点、节点逾期自动触发 `里程碑滞后` 预警；`0%–100%` 每 5% 步进下拉、可选 `实际完成时间`、`已线下汇报领导` 免空话检测、流转中一键 `撤回重填`、`<DocumentSurface />` 附件预览；首次 `本周无进展` 一键免审清零，**连续第 2 次无进展或临期（≤3天）进度 `<50%` 自动触发防躺平熔断**（必填客观原因并记入预警）；执行人 `申请变更` 或专责 `维护任务` 自动撤回在途工单时**无损保留原填报草稿与已传附件**（`saved_draft` 自动恢复）；全主办完成后四档销项评定（`未完成` 局部退回整改、已达标锁分不连坐） |
| **6. 6 类精简周应办驾驶舱、周月报素材征集与公司总报告** | 领导默认严格执行 **`本人下达 ∪ 本人牵头`** 视野隔离（获授 `company_readonly_view` 的领导可切换 `全公司总览（只读）` 监督巡检），任务下达领导 `本周已办/应办` 严格收敛为须本人把关的 6 类事项，统一 `待我处理` 支持审批/要求/配合/退回知晓多选一键 **`批量处理`**；周报+月报自动幂等就绪，支持**期次例会实绩统计时间窗与截稿倒计时牌**、一键 **`复制催办通报词`**、部门内 **`征集经办人素材`** 与一键采纳（`sup_mreport_inputs`）、**`呈主任审签 / 主任签发上报`**（`pending_head`）、`.docx` 母版防幻觉套打与线下 Word 回填、跨部门 `【部门简称】进展` 合并回写台账留痕与状态联动提醒、**`跨期计划兑现核查`**（`/mreport/fulfillment-check`）、**《公司级综合总报告.docx》AI 四章统稿与总附表导出**（`/mreport/export-master-docx`）及期次快照一键回滚；顶栏内聚全角色「督办助手」抽屉 |

## 仓库结构

- `service/` — 督办后端（FastAPI + 18 领域模块 + 独立 Alembic 迁移 `0001..0033`，表前缀 `sup_*`，版本表 `sup_alembic_version`）
- `plugin/dsh-web-supervision/` — 独立业务应用前端包（`appKind: "business-app"`，直接联编底座 `@dsh-web/ui` 青衡 2.0 组件与 `Univer` 文档画布；含实例侧只读代理 `host.js` 与 `lib/client.js` 构建产物）
- `tools/` — 全栈一体包构建器（`pack_all_in_one.py` → 唯一产物 `tools/toolbox/dsh-web-supervision-2.4.0.tgz`）、验证门禁（`verify.py` / `repo-check.py` / `ui-lint.mjs`）、演示初始化脚本与手册构建器（`build_manual.py` / `build_quickstart.py`）
- `compose.yml` — 开发联调叠加编排片段（可选与底座 `deploy/docker-compose.yml` 组合启动）
- `.github/workflows/ci.yml` — 单仓独立 CI 严格快检流水线（`pack_all_in_one.py --skip-build` + `verify.py fast --strict`）
- `docs/` — 场景唯一权威文档套件（规格、五维架构、ADR、操作手册与分角色指南，含同源 `.docx`）
- `tests/` — 单元测试套件（`tests/unit/`）与端到端场景测试（`S` 系列）

## 部署与发布（生产全栈一体包 / 开发叠加编排双模）

```sh
# 方式 A（生产首选）：构建全栈一体包并在底座 /ops「运营管控 -> 能力目录与上架审批」通过 7 项体检后上传授权
python3 tools/pack_all_in_one.py
# 唯一输出 tools/toolbox/dsh-web-supervision-2.4.0.tgz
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
| `python3 tools/verify.py fast --strict` | **日常必跑严格快检（6 项）**：`ruff` / `ui-lint` / `ui-kit-sync` / `repo-check --strict` / `compose-config` / 全量单元测试 |
| `python3 tools/repo-check.py --strict` | 仓内文档防漂移、零明文口令（红线 02）、唯一 `.tgz` 与 `.md`/`.docx` 同步严检 |
| `python3 tools/pack_all_in_one.py` | 自动构建前端 `lib/client.js` 并生成唯一全栈一体包 `tools/toolbox/dsh-web-supervision-2.4.0.tgz` |
| `python3 tools/build_manual.py` | 重建《重点工作督办 · 系统功能与操作说明书》配套 Word 文档 [docs/督办操作手册.docx](docs/督办操作手册.docx) |
| `python3 tools/build_quickstart.py` | 基于 [service/app/help_kb.py](service/app/help_kb.py) 同源重建 [docs/督办分角色快速上手指南.md](docs/督办分角色快速上手指南.md) 与 `.docx` |
| `python3 tools/release_github.py` | 一键严格门禁校验、算 `SHA256SUMS.txt`、打 `v<版本>` 标签并发布带 `.tgz` 与 `.docx` 附件的 GitHub Release（支持 `--dry-run` / `--bump`） |

## 仍未验证与待联调清单（Honest Unverified Ledger）

> 凡未在真实内网目标环境实测的边界均如实登记；单元测试、本地 `mock-isc`/`mock-llm` 或云端联调环境不替代真实内网生产环境终验。

- **已实测验证（2026-12-08 云端全栈容器、真实 PostgreSQL 16 迁移与 2.4.0 全量契约套件）**：全栈一体包 `dsh-web-supervision-2.4.0.tgz` 延续底座 `7/7` 离线兼容性体检与受管拉起规范，已完成「督办管理员 / 专责 / 领导 / 部门负责人 / 执行人」全角色关键路径、`本人下达 ∪ 本人牵头` 隔离与可授 `全公司只读监督视野`、阶段里程碑与无进展防躺平熔断、变更无损草稿保留、AB 角批量移交、周月报经办人素材征集/主任审签/母版套打/跨期计划兑现核查/《公司级综合总报告.docx》统稿导出、年度分解表通配拆单与弹性时间窗上会通报 `.xlsx` 导出核验。
- **待真实内网联调**：真实国网重庆内网 `ISC_SSO` 单点登录/注销/403 全链路，以及内网真实大模型池、文档转换引擎与视觉 OCR 服务在公文批量 `.ofd` / 扫描件 PDF 上的并发稳定性验证。

## 文档导航（唯一事实源）

- [docs/scenario-overview.md](docs/scenario-overview.md) — **重点工作督办（v2.4.0）业务场景全景与实际落地详述（含 9 张纯业务界面实测截图，推荐首读）**
- [CHANGELOG.md](CHANGELOG.md) — **标准版本变更账本（Keep a Changelog · SemVer）**
- [AGENTS.md](AGENTS.md) — 场景挂载契约、跨仓边界与工程工作流铁律
- [docs/specs/supervision.md](docs/specs/supervision.md) — 重点工作督办权威行为规格（唯一业务规则契约主页）
- [docs/architecture.md](docs/architecture.md) — 业务 / 应用 / 数据 / 技术 / 调用时序五维架构视图
- [docs/adr/0001-qingheng-ui-and-modular-layout.md](docs/adr/0001-qingheng-ui-and-modular-layout.md) — 青衡 2.0 视觉体系与前后端领域模块化架构决策记录
- [docs/manual.md](docs/manual.md) — 系统功能与操作说明书（同源 Word 版：[docs/督办操作手册.docx](docs/督办操作手册.docx)）
- [docs/督办分角色快速上手指南.md](docs/督办分角色快速上手指南.md) — 四类岗位一页纸速查卡与排障 FAQ 10 问（同源 Word 版：[docs/督办分角色快速上手指南.docx](docs/督办分角色快速上手指南.docx)）
