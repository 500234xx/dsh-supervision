# dsh-supervision

平级底座仓 `../dsh-web-intranet`（内网多用户智能体平台底座）之上的独立全栈 GUI **「业务应用」**仓：**「重点工作督办（智能督察督办 2.5.18）」**。底座负责统一身份（ISC_SSO）、个人 DSH 容器、开放模型与公共能力网关（含 ADR 0010 Univer 多人实时协同 `/api/open/v1/collab/*`）、个人资料库/工具箱/数字员工与合规审计；本仓独立承载督办全生命周期闭环管控，界面内不展示底座品牌徽章。

## 6 条场景不变式

1. **独立业务应用与底座只读挂载契约（零跨仓混码）**：支持 **模式 A（生产首选 · 全栈一体包 `.tgz`）** 经底座 `/ops` 7 项离线兼容性体检后一键部署 `dsh-app-supervision`（`32200~32299` + 独立库 `DSH_APP_DB_URL` + `:31081/services/platform/apps/supervision/*` 受信反代）与 **模式 B（开发叠加 · `compose.yml`）** `:31081/services/supervision/*`；100% 通过 `GET /api/idp/directory?app=dsh-web-supervision&authorized_only=1` 与 `${DSH_OPEN_API_URL}` + `Bearer ${DSH_SERVICE_TOKEN}`（单一配置模型档位，禁追加硬编码 `"dsh-default"`）对接底座；**严禁跨仓改底座代码、严禁直连底座表 SQL、严禁越界调 `/hub/api-ext/*`、严禁写底座 `action_log`**。
2. **4 大标准业务角色无冲突叠加、平台管理员边界与写通道安全防线**：督办场景统一收敛为 **`督办专责（inspector，直接含完整「系统管理」规则与组织权限管理）`、`领导（leader）`、`部门负责人（dept_head，含全部部门管理能力）`、`执行人（executor）`** 4 大业务角色并支持任意叠加并集；底座 `platform_admin` 仅保留 `系统管理` 兜底入口，绝不自动附带全景台账、建单导入、维护删单、14 列修订回滚、月报全局管理或全公司视野；普通领导默认严格 `本人下达 ∪ 本人牵头`（按人按需可授只读 `company_readonly_view`）；配合部门全量纯只读零流转零关联写权限；工作日历按 `view=cockpit|dept|todo|company` 严格隔离；所有写接口强制校验 `source == "browser"` + 同源 `Origin/Referer`（非浏览器通道一律 `403`）；前端 `api.js` 对写操作与非 HTML 结构化 JSON 错误立即停止跨网关重放；全仓零明文口令留存（`R4`）。
3. **先对齐、先落档、后编码，源头直改禁补丁与 Fail-Loud**：边界不清先用 `grilling` + `domain-modeling` 对齐，结论通过 `/openspec-propose` 落入 `openspec/changes/`（重大取舍落 `docs/adr/`），验收后 `/openspec-archive-change` 合入 `openspec/specs/`；结构演进直接在源头模块重构并清零旧接口/旧文案（禁补丁与双轨兼容）；大模型与 OCR 调用必须剥离 `data:image` 噪音并完整传文，遇异常或 `503` 直接 Fail-Loud 报清晰错误，严禁伪造数据或正则假兜底。
4. **四级复用优先级与全参数动态可配**：优先复用宿主原生接缝、底座开放网关（`/llm/v1` `/doc/extract` `/doc/convert` `/vision/ocr` `/collab/*`）、`@dsh-web/ui` 青衡组件与成熟开源库（`openpyxl` / `python-docx`）；严禁硬编码域名/IP/端口、机构简称字典（由 `derive_unambiguous_dept_aliases` + `GET/PUT /api/admin/org/dept-aliases` 驱动）或固定模型回退档位。
5. **青衡 2.0 统一质感、全仓共享分页与唯一最新 `.tgz` 产物**：前端直接联编底座 `@dsh-web/ui`（`ui-kit-sync`）并通过 `ui-lint`（零硬编码色、零 Emoji、零规格章节号、零原生文件/复选/数字/确认控件、琥珀橘警示令牌），全仓长列表统一复用 `src/shared/Pagination.jsx`；凡改动 `plugin/` 或 `service/` 须运行 `python3 tools/pack_all_in_one.py`，`tools/toolbox/` 仅保留唯一最新 `dsh-web-supervision-<ver>.tgz` 并同步更新 `CHANGELOG.md`。
6. **开发后三道防线自动收尾与如实声明未验证边界（零新增插件，严禁叠加 Superpowers 等同域重叠包）**：
   - **防线 ① 仓内静态与宿主硬门禁**：每次提交与交付前必跑 `python3 tools/verify.py fast --strict`（8 项全绿：`ruff` + `ui-lint` + `js-check`［Node `--check` + `oxlint` `no-undef`/TDZ/`rules-of-hooks` + Cordis 严格 Proxy `host.js` + `client.js` 冒烟］+ `shell-syntax` + `ui-kit-sync`［含 `build.mjs --check` 产物鲜度］+ `repo-check R1–R8` + `compose-config` + 全量单测）并附原始终端输出；
   - **防线 ② 发版同步清旧容器防半新半旧**：模式 A 统一走 `python3 tools/rollout.py`（前置门禁 → ACL 快照 → 7 项 `preflight` → 原地上传与 ACL 守护 → `/healthz` 就绪 → 自动刷新全部在线用户实例 `reset-plugins`）；模式 B 镜像更新同步协同底座 `../dsh-web-intranet/deploy/dshctl.sh rollout` 回收旧镜像长驻容器；
   - **防线 ③ 自动独立盲审 + 动作级真机点测**：凡改动 `>= 3` 个源码文件、新增功能或改动权限/状态机/写通道，无需用户再喊，自动按 Matt Pocock `code-review` 派**独立只读子智能体**审 `git diff`、活规格与六维洁净度并清零「必须改」；凡改动 UI 或接口，交付前必按受影响角色在真实浏览器**真点通核心增删改导出动作**（硬核验 `0 console/page error`、`0 非预期 4xx/5xx`、组件非空渲染与截图自检），把第一轮真机试错消化在交付前；真环境未实测范围必须如实声明（见 [docs/agents/review.md](docs/agents/review.md)）。

## 已清退能力黑名单（严禁复活）

- `platform_admin` 隐式附带全景台账、建单导入、任务直改删除或全公司任务视野；以及已合并撤销的独立 `sup_admin` / `dept_admin` 分裂角色项
- `主要负责人（principal）` 岗位特权、`默认任务下达领导`、`特批全局视野领导`、`所属单位（unit_tag）` 与按人手工建号/清空开关
- 配合部门线上流转、配合待办、配合「已知晓」、配合协同随手记与配合部门增删任务关联写权限
- `周月报` 双周期口径（周报、月报主任审签关、经办人素材征集、截稿倒计时、公司级总报告、手动发送月报提醒按钮及将 `mreport_fill` 推入 `/todos` 待办列表）
- 独立上会通报标绿导出（`GET /api/supervision/export/briefing`）与多套平行 Excel 导出格式（统一收敛为唯一最全字段 19 列格式与 `批量处理` / `导出台账`）
- 部门督办工作台 `批量移交执行人` 按钮、`向任务下达领导汇报`、手工里程碑编辑 UI 及界面裸露内部 `code`
- 后端硬编码 `"dsh-default"` 二次模型回退、前端源码公网 URL（`P-CHECK-5`）与明文口令残留（`R4`）

## 仓内验证与运维命令

- 日常快检门禁（必跑）：`python3 tools/verify.py fast --strict`（8 项：`ruff` / `ui-lint` / `js-check`［`oxlint` + Cordis 严格 Proxy `host.js` + `client.js`］/ `shell-syntax` / `ui-kit-sync`［含 `build.mjs --check`］/ `repo-check R1–R8` / `compose-config` / 全量单测）
- 模式 A 一键安全热更与全量在线实例插件刷新：`python3 tools/rollout.py`（支持 `--dry-run` / `--skip-pack` / `--extra-users`；模式 B 底座容器滚动回收走 `../dsh-web-intranet/deploy/dshctl.sh rollout`）
- OpenSpec 规格强校验：`openspec validate --all --strict --no-interactive`（归档校验加 `--archived`）
- 六大链路不变量巡检（`R7`）：`python3 .agents/skills/supervision-chain-governance/scripts/audit_chains.py`
- 仓内文档与合规防漂移巡检（`R1–R8`）：`python3 tools/repo-check.py --strict`
- 前端构建与全栈一体包打包：`python3 tools/pack_all_in_one.py`（自动生成唯一 `tools/toolbox/dsh-web-supervision-2.5.18.tgz`）
- 一键规范发版（Tag + Release + 成品附件 + SHA256）：`python3 tools/release_github.py`（支持 `--dry-run` / `--bump X.Y.Z`）
- 本机叠加底座起栈（含 `mock-isc` / `mock-llm`）：
  `SCENARIO_DIR=$(pwd) docker compose --profile dev-mock -f ../dsh-web-intranet/deploy/docker-compose.yml -f compose.yml up -d --build`
- 停止释放资源（保留数据卷）：同上将 `up -d --build` 换为 `stop`，并 `docker ps -q --filter name=dsh-web | xargs -r docker stop`
- 场景端到端测试：`cd tests && pytest . -x -q`

## 文档唯一事实索引与双层迭代体系（各管一摊，不重复抄写）

- **上游规格与变更管理（OpenSpec）**：[openspec/config.yaml](openspec/config.yaml)、`openspec/specs/*/spec.md`（6 大督办能力域唯一活规格）、`openspec/changes/`（进行中增量变更）与 `openspec/changes/archive/`（永久归档）；场景总览与历史修订台账见 [docs/specs/supervision.md](docs/specs/supervision.md)（演进规则 [docs/agents/spec.md](docs/agents/spec.md)）
- **下游执行与开发后自动收尾（Matt Pocock + 链路门禁，禁装 Superpowers 等重叠包）**：需求对齐 `grilling` / `domain-modeling` → 提案 `/openspec-propose` → 实现 `/openspec-apply-change` + `tdd` / `diagnosing-bugs` → **开发后三道防线**（`verify.py fast --strict` 8 项硬门禁 → 自动只读 `code-review` + [supervision-chain-governance](.agents/skills/supervision-chain-governance/SKILL.md) 六维洁净度盲审 → `rollout.py` 清旧插件 + 动作级真机多角色点测 `0 console error / 0 4xx·5xx`）→ 归档 `/openspec-archive-change` → GitHub PR/CI/Release（`tools/release_github.py`）
- **词汇表 / 不可变 ADR 基线 / 五维架构**：[GLOSSARY.md](GLOSSARY.md)（底座共用术语只读参阅 `../dsh-web-intranet/GLOSSARY.md`）、[docs/adr/0001-qingheng-ui-and-modular-layout.md](docs/adr/0001-qingheng-ui-and-modular-layout.md)、[docs/architecture.md](docs/architecture.md)
- **工程、审查与 GitHub 票据规范（仅用 `S` 域）**：[docs/agents/engineering.md](docs/agents/engineering.md)、[docs/agents/review.md](docs/agents/review.md)、[docs/agents/domain.md](docs/agents/domain.md)、[docs/agents/issue-tracker.md](docs/agents/issue-tracker.md)、[docs/agents/triage-labels.md](docs/agents/triage-labels.md)
- **场景全景、变更账本与用户手册**：[docs/scenario-overview.md](docs/scenario-overview.md)、[CHANGELOG.md](CHANGELOG.md)、[docs/manual.md](docs/manual.md)（[docs/督办操作手册.docx](docs/督办操作手册.docx)）、[docs/重点工作督办-全角色功能演示手册.html](docs/重点工作督办-全角色功能演示手册.html)、[docs/督办分角色快速上手指南.md](docs/督办分角色快速上手指南.md)（[docs/督办分角色快速上手指南.docx](docs/督办分角色快速上手指南.docx)）
- **底座契约只读参考（严禁在本仓会话跨仓修改）**：`../dsh-web-intranet/GLOSSARY.md`、`../dsh-web-intranet/docs/specs/platform.md`、`../dsh-web-intranet/docs/adr/`、`../dsh-web-intranet/docs/scenario-onboarding.md`
