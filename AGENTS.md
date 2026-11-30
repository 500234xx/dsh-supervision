# dsh-supervision

平级底座仓 `/Users/D/Desktop/dsh-web-intranet`（「信通千问」）之上的独立业务应用仓：**「智能督察督办」**。底座负责统一身份（ISC_SSO）、个人 DSH 容器、唯一模型池网关、资料库/工具箱/数字员工与静态合规审计；本仓作为独立 GUI **「业务应用」** 按 ISC 组织授权直挂侧栏，负责督办全生命周期（一二级分类词库与自定义类别字段、Fail-Loud 纪要识文与 `DB-YYYY-NNN` 展示编号立项、1.2 主配同构落实与后置合并审批、生效即开放常态填报与周期履约考核、变更/专责直改/双推最新要求/专项考核、千人千面单主场交叉联动与顶栏智能问数抽屉、双周期自动就绪公文周月报与五列合并附表导出）。

## 与底座的挂载契约及跨仓联调规矩

1. **三大标准挂载契约（零侵入底座）**：
   - **服务与路由**：经 `compose.yml` 的 `DSH_SEED_SERVICES` 向底座自注册，统一从 `:8000/services/supervision/*` 同源暴露。
   - **身份与名录**：不自建账号体系，复用底座签发的 `dsh-platform-session` 共用 Cookie 与宿主代理 `Symbol.for('dsh.hostHubToken')`；**严禁直连底座表 SQL 或越界调 `/hub/api-ext/*`**，100% 经底座标准只读接口 `GET /api/idp/directory` 与 `/api/idp/user_groups` 消费组织及人员。
   - **业务应用组织级装载**：`tools/toolbox/` 内每类包**仅保留唯一现行最新版本 `.tgz`**，其中 `dsh-web-supervision` 作为业务应用经底座 `/ops` 按 ISC 组织子树授权并在实例启动期自动履约挂载侧栏（督办「智能问数」内聚于本应用顶栏右侧抽屉，不在底座对话侧另设督办数字员工）；督办审批链与填报历史属本仓 `sup_*` 业务表，绝不写入底座 `action_log`。
2. **跨仓边界与联调**：
   - 本仓会话可**只读查阅**底座仓 `/Users/D/Desktop/dsh-web-intranet/GLOSSARY.md`、`docs/specs/platform.md`、`docs/adr/` 对齐契约，但**严禁在本仓会话中跨仓修改底座代码**；若需底座调整或新增通用契约，先向维护者提出契约需求由底座仓先行落地。
   - 本机只有一套 `:8000` Docker 栈（项目名 `dsh-web`），联调时必须用下方双 `-f` 命令叠加底座编排起栈（勿与底座会话并发抢占启停）；凡改动 `plugin/` 前端包，须递增 `package.json` 版本号（当前 `1.0.5`）、重跑构建、`npm pack` 替换 `tools/toolbox/` 旧包、重新上架并 `docker restart dsh-web-<账号>` 让 `fulfill-plugins.sh` 升级生效后再走浏览器验证。

## Workflow & 铁律（与底座仓完全同标）

严格遵循全局 `~/.codex/guides/agent-dev-workflow.md`、底座工程准则 `/Users/D/Desktop/dsh-web-intranet/docs/agents/engineering.md` 及审查规范 `/Users/D/Desktop/dsh-web-intranet/docs/agents/review.md`：

1. **先对齐、先落档、后编码**：需求或流转边界不清先用 `grilling` 对齐；结论必须先落入 [docs/specs/supervision.md](docs/specs/supervision.md) 或 [docs/architecture.md](docs/architecture.md)（共用术语对齐底座 `GLOSSARY.md`），再按文档改代码，禁止凭对话记忆裸改。票域仅用 `S` 系列。
2. **源头直改，保持模块化，禁补丁、禁历史兼容与禁静默假兜底**：结构变更直接在源头模块重构（后端 `service/app/` 10 模块、前端 `plugin/dsh-web-supervision/src/` 12 模块，严禁退回单文件巨石），同步清零被替代的旧接口、旧列、死组件与全仓/界面/手册旧文案；大模型与文档解析调用严守 **Fail-Loud 不兜底铁律**（清洗内嵌图片等噪音后传完整上下文，严禁短截断与伪造数据/正则硬切/模板拼凑式假兜底，失败直接报清晰错误）。
3. **全链路与跨机验证硬门禁**：开发自测与独立只读审查均须满足——① 启动叠加栈，按每个受影响角色在**真实浏览器**从入口走到结果并留截图；② 本地测试套件与文档门禁全绿；③ 先在 Mac 本机栈验证通过，再同步部署至 Linux 笔记本正式栈。
4. **开发与审查职责分离**：独立审查会话严格保持**只读**（不改代码、不提交、不推送），按「必须改 / 建议改 / 没问题」输出带 `文件:行号` 与浏览器走查截图的核验报告。

## Run / Verify

- 前端插件构建与打包：`cd plugin/dsh-web-supervision && npm run build`（发包时删旧 `.tgz` 后 `npm pack --pack-destination ../../tools/toolbox/`）
- 本机叠加底座起栈（含 `mock-isc` / `mock-llm`）：
  `SCENARIO_DIR=/Users/D/Desktop/dsh-supervision docker compose --profile dev-mock -f /Users/D/Desktop/dsh-web-intranet/deploy/docker-compose.yml -f /Users/D/Desktop/dsh-supervision/compose.yml up -d --build`
- 停止释放资源（保留数据卷）：同上将 `up -d --build` 换为 `stop`，并 `docker stop $(docker ps -q --filter name=dsh-web)`
- 场景端到端测试：`cd tests && /Users/D/Desktop/dsh-web-intranet/.venv/bin/python -m pytest . -x -q`
- 文档门禁：`node /Users/D/.codex/scripts/check-agents-docs.mjs /Users/D/Desktop/dsh-supervision`

## 文档唯一事实索引

- **权威业务规格**：[docs/specs/supervision.md](docs/specs/supervision.md)
- **五维架构与模块图谱**：[docs/architecture.md](docs/architecture.md)
- **分角色操作手册与实操资料包**：[docs/manual.md](docs/manual.md)、`docs/督办操作手册.docx`、`docs/trial-kit/`
- **演示栈初始化脚本**：`tools/`（`demo-org-setup.py` / `demo-toolbox-publish.py` / `demo-declare.py` / `demo-seed.py`）
