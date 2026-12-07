# dsh-supervision

平级底座仓 `../dsh-web-intranet`（「渝电小信」）之上的独立业务应用仓：**「重点工作督办（智能督察督办 2.2）」**。底座负责统一身份（ISC_SSO）、个人 DSH 容器、唯一模型池网关、开放公共能力网关、个人资料库/工具箱/数字员工与静态合规审计；本仓作为独立 GUI **「业务应用」** 经底座以用户为中心授权挂载侧栏，负责督办全生命周期（纯人员与 Excel 内部归口角色配置、一二三级标准分类词库与自定义类别字段、Fail-Loud 纪要原文识文［含 `.ofd` 与扫描件 PDF `vision/ocr` 兜底及个人资料库纪要/台账一键选件导入］与 `DB-YYYY-NNN` 展示编号立项、1.2 主配同构落实/错派退转/确认完成标准与后置合并审批、生效即开放常态填报与周期履约考核、变更/专责直改/双推最新要求/专项考核、千人千面单主场交叉联动与顶栏全角色「督办助手」抽屉、双周期自动就绪公文周月报与五列合并附表 Univer 版式预览及导出）。

## 与底座的挂载契约、安全红线及跨仓规矩

1. **三大标准挂载契约（零侵入底座）**：
   - **双模服务与路由**：支持 **模式 A（生产首选 · 全栈一体包 `.tgz`）** 在底座 `/ops` 经 7 项离线兼容性体检通过后一键部署 `dsh-app-supervision`（`32200~32299` 端口池 + 独立隔离库 `DSH_APP_DB_URL` + `:31081/services/platform/apps/supervision/*` 受信反代），以及 **模式 B（开发叠加 · `compose.yml`）** 经 `DSH_SEED_SERVICES` 自注册 `:31081/services/supervision/*`（配 `GET /healthz` 探针与北京时间实名业务审计日志）。
   - **身份、禁写防伪与名录**：不自建账号体系，复用底座统一会话与宿主代理 `Symbol.for('dsh.hostHubToken')`；所有业务写接口强制校验浏览器通道（`source == "browser"`）与同源 `Origin / Referer`（实例通道调用写接口一律 `403`）；**严禁直连底座表 SQL、严禁在代码/文档留存明文口令、严禁越界调 `/hub/api-ext/*`**，100% 经底座标准只读接口 `GET /api/idp/directory` 与 `/api/idp/user_groups` 消费实名账号（零强依赖底座 `orgs` 组织树，由督办内部维护 `sup_members` 成员归口配置表与 Excel 批量导入）。
   - **业务应用标准装载**：`tools/toolbox/` 内**仅保留唯一现行最新版本全栈一体包 `dsh-web-supervision-2.2.1.tgz`**，经底座 `/ops` 授权并在实例启动期自动履约挂载侧栏（全角色「督办助手」图文指南/分角色速查卡/台账智能问数三合一内聚于本应用顶栏右侧抽屉，不在底座对话侧另设督办数字员工）；督办审批链与填报历史属本仓 `sup_*` 业务表，绝不写入底座 `action_log`。
2. **跨仓边界与联调**：
   - 本仓会话可**只读查阅**底座仓 `../dsh-web-intranet/GLOSSARY.md`、`../dsh-web-intranet/docs/specs/platform.md`、`../dsh-web-intranet/docs/adr/` 与 `../dsh-web-intranet/docs/scenario-onboarding.md` 对齐契约，但**严禁在本仓会话中跨仓混入业务代码**；若需底座调整通用契约，先向维护者提出契约需求由底座仓先行落地。
   - 凡改动 `plugin/` 或 `service/`，须同步运行 `python3 tools/pack_all_in_one.py` 重新生成唯一全栈一体包 `tools/toolbox/dsh-web-supervision-2.2.1.tgz`（递增版本号时同步删除旧 `.tgz`），并通过底座 7 项离线兼容性预检与 `python3 tools/verify.py fast --strict`。

## Workflow & 铁律（与底座仓完全同标）

严格遵循底座工程准则 `../dsh-web-intranet/docs/agents/engineering.md`、场景准入十条红线 `../dsh-web-intranet/docs/scenario-onboarding.md` 及审查规范 `../dsh-web-intranet/docs/agents/review.md`：

1. **先对齐、先落档、后编码**：需求或流转边界不清先用 `grilling` 对齐；结论必须先落入 [docs/specs/supervision.md](docs/specs/supervision.md) 或 [docs/architecture.md](docs/architecture.md)（共用术语对齐底座 `GLOSSARY.md`），再按文档编码，禁止凭对话记忆裸改。票域仅用 `S` 系列。
2. **复用底座原始能力与成熟开源项目（严禁从 0 造轮子）**：统一身份会话、组织人员名录（`GET /api/idp/directory`）、唯一模型网关、开放公共能力网关（`/api/open/v1/*` 文档转换与结构化提取等）、前端交互控件（`@dsh-web/ui` 青衡组件库）及公文/台账解析生成（`python-docx` / `openpyxl` 等成熟开源库）一律优先直接复用，本仓仅聚焦督办状态机、履约考核口径与千人千面业务编排，严禁从 0 自建账号/模型/通用文档解析轮子或重复手写基础 UI 控件。
3. **源头直改，保持模块化，禁补丁、禁历史兼容与禁静默假兜底**：结构变更直接在源头模块重构（后端 `service/app/` 模块化、前端 `plugin/dsh-web-supervision/src/` 模块化，严禁退回单文件巨石），同步清零被替代的旧接口、旧列、死组件与全仓/界面/手册旧文案；大模型与文档解析调用严守 **Fail-Loud 不兜底铁律**（清洗内嵌图片等噪音后传完整上下文，严禁短截断与伪造数据/正则硬切/模板拼凑式假兜底，失败直接报清晰错误）。
4. **实测留痕与未验证边界如实声明**：提交与交付前必跑 `python3 tools/verify.py fast` 并附原始终端输出；用户可见改动须在**真实浏览器**按受影响角色从入口走到结果并留截图；真环境未实测范围必须显式声明。
5. **开发与审查职责分离**：独立审查会话严格保持**只读**（不改代码、不提交、不推送），按「必须改 / 建议改 / 没问题」输出带 `文件:行号`、`verify fast` 原输出、代码洁净度审查与未验证边界声明的核验报告。

## 仓内验证与运维命令

- 日常快检门禁（必跑）：`python3 tools/verify.py fast`（CI 开启 `--strict`）
- 仓内文档与合规防漂移巡检：`python3 tools/repo-check.py`（加 `--strict` 严检 `.docx` 同步）
- 前端构建与全栈一体包打包：`python3 tools/pack_all_in_one.py`（自动编译 `plugin/dsh-web-supervision` 并生成唯一全栈一体包 `tools/toolbox/dsh-web-supervision-2.2.1.tgz`）
- 本机叠加底座起栈（含 `mock-isc` / `mock-llm`）：
  `SCENARIO_DIR=$(pwd) docker compose --profile dev-mock -f ../dsh-web-intranet/deploy/docker-compose.yml -f compose.yml up -d --build`
- 停止释放资源（保留数据卷）：同上将 `up -d --build` 换为 `stop`，并 `docker ps -q --filter name=dsh-web | xargs -r docker stop`
- 场景端到端测试：`cd tests && pytest . -x -q`

## 文档唯一事实索引

- **权威业务规格**：[docs/specs/supervision.md](docs/specs/supervision.md)
- **五维架构与模块图谱**：[docs/architecture.md](docs/architecture.md)
- **系统功能与操作说明书**：[docs/manual.md](docs/manual.md)（[docs/督办操作手册.docx](docs/督办操作手册.docx)）
- **分角色快速上手指南**：[docs/督办分角色快速上手指南.md](docs/督办分角色快速上手指南.md)（[docs/督办分角色快速上手指南.docx](docs/督办分角色快速上手指南.docx)）
- **演示栈初始化、门禁与手册构建脚本**：`tools/`（`verify.py` / `repo-check.py` / `ui-lint.mjs` / `_demo_common.py` / `demo-isc-sync.py` / `demo-org-setup.py` / `demo-toolbox-publish.py` / `demo-declare.py` / `demo-seed.py` / `build_manual.py` / `build_quickstart.py`）
