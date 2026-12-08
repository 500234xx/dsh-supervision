# dsh-supervision

**重点工作督办（`dsh-web-supervision@2.2.2` 全栈一体包双模正式版）**——运行于 [dsh-web-intranet](https://github.com/500234xx/dsh-web-intranet)（内网多用户智能体平台底座 V3）之上的独立全栈 GUI **业务应用**。底座负责统一身份（ISC_SSO）、每用户独立隔离容器、开放公共能力与逻辑模型网关（`DSH_OPEN_API_URL` + `DSH_SERVICE_TOKEN`）、能力目录挂载、容器安全防线与静态合规审计；督办场景独立承载重点工作全生命周期闭环管控，界面保持纯业务顶栏定位（不显示底座平台品牌徽章）。

> **快速了解当前场景全貌**：推荐优先阅读 [重点工作督办（v2.2.2）业务场景全景与实际落地详述](docs/scenario-overview.md)（内含 9 张纯业务界面实测截图、一/两级自适应审批流程图、严格领导视野隔离口径与四阶段真实运行机制）。

## 核心能力与 2.2.2 现行基线

| 能力域 | 现行实现与关键契约 |
|---|---|
| **1. 单入口授权与零硬编码组织治理** | 仅通过 `GET /api/idp/directory?app=dsh-web-supervision&authorized_only=1` 同步底座 `/ops` 获授本场景的在用实名账号（零强依赖外部组织树）；内部维护 `sup_members`、多中心分管映射（`leader_dept_ids`）及 4 列标准 Excel 导入导出（`账号 \| 姓名 \| 部门中心 \| 督办角色`）；支持通用中文构词简称派生 `derive_unambiguous_dept_aliases` 与在线结构化简称/报表短名配置（`GET/PUT /api/admin/org/dept-aliases`） |
| **2. 开放网关直连与双前缀容错** | 模型网关按 `DSH_LLM_BASE_URL` / `DSH_LLM_GATEWAY_URL` → `${DSH_OPEN_API_URL}/llm/v1`、密钥 `DSH_LLM_API_KEY` → `DSH_SERVICE_TOKEN` 单一档位直连（取消硬编码 `"dsh-default"` 二次追加）；文档抽取与扫描件/OFD OCR 走 `/doc/extract`、`/doc/convert`、`/vision/ocr`（Fail-Loud 不兜底）；前端 `api.js` 对写操作及非 HTML 结构化 JSON 错误立即停止跨网关重放，杜绝 `502/503/504 -> 403` 假报错 |
| **3. 规则配置、纪要识文与台账往返** | 预置 5 大类别 + 可扩展自定义类别（结构化下拉选项表、周月报归集分组 `mreport_group: annual / meeting`、`?` 帮助气泡）与一二三级标准分类词库（三级分类仅专责可见）；支持本地或「从个人资料库选择」上传 `.doc/.docx/.pdf/.ofd` 即传即析（跳过 `主持/出席/列席/请假` 元数据行不截断，继承章节小标题校验点名部门）；前置手动必选 `任务下达领导 *`，按主办部门建议可选 `牵头领导`（与下达领导重合自动留空），`暂存核对` 自动关窗入专责独占 `立项派单` 列；发布生成不可变 12 位 `code` + `DB-YYYY-NNN` 展示编号，Excel 导出支持按 `code` 零损原地回导与未知外部单位双端硬拦截 |
| **4. 扁平自适应审批与主配职责分离** | 主办支线未设 `牵头领导` 时，确认完成标准、全部周期填报、变更与销项均按 **`执行人 → 部门负责人 → 任务下达领导`** 一级到顶；设有 `牵头领导` 时，正常推进审至 `牵头领导` 即结（支持向任务下达领导阶段专报），标准、异常延期/滞后、变更与销项按 **`牵头领导 → 任务下达领导`** 两级流转（同人跨级后置合并）；配合支线仅由部门指派执行人并点击 **`已知晓`** 移入个人只读台账，全程零阻塞主线 |
| **5. 常态填报、变更撤回与四档销项锁分** | 立项生效当刻及周/月/季首日向执行人 `待我办理` 推入待填（提交或点击 `本周无进展` 免审清零并自动关窗）；`0%–100%` 每 5% 步进下拉、`已线下汇报领导` 免空话检测、流转中一键 `撤回重填`、`<DocumentSurface />`（`Univer` / 高清页卡）附件预览、可配置可见范围的异步 AI 三类质检；执行人 `申请变更` 或专责 `维护任务` 调整核心参数立即自动撤回在途工单并重发；领导 `下达要求` 四方直推，专责随时 `发起考核`，全主办完成后四档销项评定（`未完成` 局部退回整改、已达标锁分不连坐） |
| **6. 千人千面驾驶舱、批量处理与双周期周月报** | 所有领导严格执行 **`本人下达 ∪ 本人牵头`** 视野隔离（仅督办专责与管理员享全公司视野）；驾驶舱与部门工作台统一采用 `待我处理`（统一单口径，左对齐复选框多选 + 底部 **`批量处理（N）`** `POST /api/supervision/todos/batch-handle`）、`本周已办 / 应办`（按唯一任务计数，月/季末周自动纳入 + 主动填报动态计入）、`全部任务`（默认在办 + 近 30 天完结配完结日历区间）与 `超期任务` 4 格指标，排行默认 `按部门中心 \| 按牵头领导`；周报（每周一）+ 月报（每月 1 日）自动幂等就绪（防串期、0 事项不催办不出占位符、`version` 乐观锁），支持 `Univer` 公文预览与竖横混排五列合并附表 `.docx` 导出；顶栏右侧内聚全角色「督办助手」三合一抽屉 |

## 仓库结构

- `service/` — 督办后端（FastAPI + 15 领域模块 + 独立 Alembic 迁移 `0001..0030`，表前缀 `sup_*`，版本表 `sup_alembic_version`）
- `plugin/dsh-web-supervision/` — 独立业务应用前端包（`appKind: "business-app"`，直接联编底座 `@dsh-web/ui` 青衡 2.0 组件与 `Univer` 文档画布；含实例侧只读代理 `host.js` 与 `lib/client.js` 构建产物）
- `tools/` — 全栈一体包构建器（`pack_all_in_one.py` → 唯一产物 [dsh-web-supervision-2.2.2.tgz](tools/toolbox/dsh-web-supervision-2.2.2.tgz)）、验证门禁（`verify.py` / `repo-check.py` / `ui-lint.mjs`）、演示初始化脚本与手册构建器（`build_manual.py` / `build_quickstart.py`）
- `compose.yml` — 开发联调叠加编排片段（可选与底座 `deploy/docker-compose.yml` 组合启动）
- `.github/workflows/ci.yml` — 单仓独立 CI 严格快检流水线（`pack_all_in_one.py --skip-build` + `verify.py fast --strict`）
- `docs/` — 场景唯一权威文档套件（规格、五维架构、ADR、操作手册与分角色指南，含同源 `.docx`）
- `tests/` — 单元测试套件（`tests/unit/`）与端到端场景测试（`S` 系列）

## 部署与发布（生产全栈一体包 / 开发叠加编排双模）

```sh
# 方式 A（生产首选）：构建全栈一体包并在底座 /ops「运营管控 -> 能力目录与上架审批」通过 7 项体检后上传授权
python3 tools/pack_all_in_one.py
# 唯一输出 tools/toolbox/dsh-web-supervision-2.2.2.tgz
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
| `python3 tools/pack_all_in_one.py` | 自动构建前端 `lib/client.js` 并生成唯一全栈一体包 `tools/toolbox/dsh-web-supervision-2.2.2.tgz` |
| `python3 tools/build_manual.py` | 重建《重点工作督办 · 系统功能与操作说明书》配套 Word 文档 [docs/督办操作手册.docx](docs/督办操作手册.docx) |
| `python3 tools/build_quickstart.py` | 基于 [service/app/help_kb.py](service/app/help_kb.py) 同源重建 [docs/督办分角色快速上手指南.md](docs/督办分角色快速上手指南.md) 与 `.docx` |
| `python3 tools/release_github.py` | 一键严格门禁校验、算 `SHA256SUMS.txt`、打 `v<版本>` 标签并发布带 `.tgz` 与 `.docx` 附件的 GitHub Release（支持 `--dry-run` / `--bump`） |

## 仍未验证与待联调清单（Honest Unverified Ledger）

> 凡未在真实内网目标环境实测的边界均如实登记；单元测试、本地 `mock-isc`/`mock-llm` 或云端联调环境不替代真实内网生产环境终验。

- **已实测验证（2026-12-08 云端全栈容器与 Playwright 浏览器）**：模式 A 全栈一体包 `dsh-web-supervision-2.2.1.tgz` 通过底座 `7/7` 离线兼容性体检与受管拉起，已完成「督办管理员 / 专责 / 领导 / 部门负责人 / 执行人」全角色关键路径与跨领导 `本人下达 ∪ 本人牵头` 视野隔离、统一 `待我处理` + `批量处理`、1/2 级自适应流转、4 列成员配置及多中心分管联调截图验收。
- **待真实内网联调**：真实国网重庆内网 `ISC_SSO` 单点登录/注销/403 全链路，以及内网真实大模型池、文档转换引擎与视觉 OCR 服务在公文批量 `.ofd` / 扫描件 PDF 上的并发稳定性验证。

## 文档导航（唯一事实源）

- [docs/scenario-overview.md](docs/scenario-overview.md) — **重点工作督办（v2.2.2）业务场景全景与实际落地详述（含 9 张纯业务界面实测截图，推荐首读）**
- [CHANGELOG.md](CHANGELOG.md) — **标准版本变更账本（Keep a Changelog · SemVer）**
- [AGENTS.md](AGENTS.md) — 场景挂载契约、跨仓边界与工程工作流铁律
- [docs/specs/supervision.md](docs/specs/supervision.md) — 重点工作督办权威行为规格（唯一业务规则契约主页）
- [docs/architecture.md](docs/architecture.md) — 业务 / 应用 / 数据 / 技术 / 调用时序五维架构视图
- [docs/adr/0001-qingheng-ui-and-modular-layout.md](docs/adr/0001-qingheng-ui-and-modular-layout.md) — 青衡 2.0 视觉体系与前后端领域模块化架构决策记录
- [docs/manual.md](docs/manual.md) — 系统功能与操作说明书（同源 Word 版：[docs/督办操作手册.docx](docs/督办操作手册.docx)）
- [docs/督办分角色快速上手指南.md](docs/督办分角色快速上手指南.md) — 四类岗位一页纸速查卡与排障 FAQ 10 问（同源 Word 版：[docs/督办分角色快速上手指南.docx](docs/督办分角色快速上手指南.docx)）
