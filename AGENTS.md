# dsh-supervision

平级底座仓 `../dsh-web-intranet`（内网多用户智能体平台底座）之上的独立业务应用仓：**「重点工作督办（智能督察督办 2.5.4）」**。底座负责统一身份（ISC_SSO）、个人 DSH 容器、开放模型与公共能力网关（含 ADR 0010 Univer 多人实时协同 `/api/open/v1/collab/*`）、个人资料库/工具箱/数字员工与静态合规审计；本仓作为独立 GUI **「业务应用」** 经底座以用户为中心授权挂载侧栏（界面内不展示底座品牌徽章），负责督办全生命周期（单入口授权名录 + 4 列成员 Excel + 合并顶栏 `系统管理`、全量取消配合流转仅留只读元数据与配合零写关联、14 列标准大表导出/线下修订打分/左右 Diff 回导与 `sup_ledger_revisions` 一键回滚、年度目标直达 `常态推进` 与专责常驻按勾选柔性 `发起填报`、专责与部门统一选单 `导出台账 ▾`、导入页可编辑 `反馈频率` 与年月自动折算月末日及领导-部门按序 1 对 1 匹配、后台静默提取完成标准子时间节点与全角色按当前视图严格隔离视野的可选月紧凑工作日历［含上月计划］、仅下达/牵头领导可发 `下达要求` 与常规任务完成直归档、督办专责独有 `发起考核`［正向/负向+必填佐证→领导审结］、填报页内 `+ 关联任务` 与右侧 `关联任务填报参考` 一键引用、可组合多角色导航与丰满五面板驾驶舱［4 KPI + 专责待办收口驾驶舱首格并顶栏带角标 + 排行/琥珀橘本周未办榜 + 全量对齐类别环图/12周趋势/可选月日历，普通领导严格本人下达∪牵头］与四大抽屉统一三层树一键处理、以及对接底座 Univer 协同的纯月报一屏左文档右 AI 对照栏［发起即推无审批填写通知］与静默台账回写）。

## 与底座的挂载契约、安全红线及跨仓规矩

1. **三大标准挂载契约（零侵入底座）**：
   - **双模服务与路由**：支持 **模式 A（生产首选 · 全栈一体包 `.tgz`）** 在底座 `/ops` 经 7 项离线兼容性体检通过后一键部署 `dsh-app-supervision`（`32200~32299` 端口池 + 独立隔离库 `DSH_APP_DB_URL` + `:31081/services/platform/apps/supervision/*` 受信反代），以及 **模式 B（开发叠加 · `compose.yml`）** 经 `DSH_SEED_SERVICES` 自注册 `:31081/services/supervision/*`（配 `GET /healthz` 探针与北京时间实名业务审计日志）；模型与开放能力统一消费 `${DSH_OPEN_API_URL}`（`/llm/v1`、`/doc/extract`、`/doc/convert`、`/vision/ocr`）+ `Bearer ${DSH_SERVICE_TOKEN}` 单一持久令牌（单一配置模型档位，不追加硬编码 `"dsh-default"`），前端 `api.js` 对写操作与非 HTML 结构化 JSON 错误立即停止跨网关重放。
   - **身份、禁写防伪与名录**：不自建账号体系，复用底座统一会话与宿主代理 `Symbol.for('dsh.hostHubToken')`；所有业务写接口强制校验浏览器通道（`source == "browser"`）与同源 `Origin / Referer`（实例通道调用写接口一律 `403`）；**严禁直连底座表 SQL、严禁在代码/文档留存明文口令、严禁越界调 `/hub/api-ext/*`**，100% 经底座标准只读接口 `GET /api/idp/directory?app=dsh-web-supervision&authorized_only=1` 与 `/api/idp/user_groups` 消费已在底座 `/ops` 获授本场景的在用实名账号（零强依赖底座 `orgs` 组织树，由督办内部维护 `sup_members` 成员归口配置表与 4 列 Excel 批量导入）。
   - **业务应用标准装载**：`tools/toolbox/` 内**仅保留唯一现行最新版本全栈一体包 `dsh-web-supervision-2.5.4.tgz`**，经底座 `/ops` 授权并在实例启动期自动履约挂载侧栏（全角色「督办助手」图文指南/分角色速查卡/台账智能问数三合一内聚于本应用顶栏右侧抽屉，不在底座对话侧另设督办数字员工）；督办审批链与填报历史属本仓 `sup_*` 业务表，绝不写入底座 `action_log`。
2. **跨仓边界与联调**：
   - 本仓会话可**只读查阅**底座仓 `../dsh-web-intranet/GLOSSARY.md`、`../dsh-web-intranet/docs/specs/platform.md`、`../dsh-web-intranet/docs/adr/` 与 `../dsh-web-intranet/docs/scenario-onboarding.md` 对齐契约，但**严禁在本仓会话中跨仓混入业务代码**；若需底座调整通用契约，先向维护者提出契约需求由底座仓先行落地。
   - 凡改动 `plugin/` 或 `service/`，须同步运行 `python3 tools/pack_all_in_one.py` 重新生成唯一全栈一体包 `tools/toolbox/dsh-web-supervision-2.5.4.tgz`（递增版本号时同步删除旧 `.tgz`），并通过底座 7 项离线兼容性预检与 `python3 tools/verify.py fast --strict`。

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
- 前端构建与全栈一体包打包：`python3 tools/pack_all_in_one.py`（自动编译 `plugin/dsh-web-supervision` 并生成唯一全栈一体包 `tools/toolbox/dsh-web-supervision-2.5.4.tgz`）
- 一键规范发版（Tag + Release + 成品附件 + SHA256）：`python3 tools/release_github.py`（支持 `--dry-run` 预演与 `--bump X.Y.Z` 升版）
- 本机叠加底座起栈（含 `mock-isc` / `mock-llm`）：
  `SCENARIO_DIR=$(pwd) docker compose --profile dev-mock -f ../dsh-web-intranet/deploy/docker-compose.yml -f compose.yml up -d --build`
- 停止释放资源（保留数据卷）：同上将 `up -d --build` 换为 `stop`，并 `docker ps -q --filter name=dsh-web | xargs -r docker stop`
- 场景端到端测试：`cd tests && pytest . -x -q`

## 文档唯一事实索引

- **场景全景与当前实际落地详述**：[docs/scenario-overview.md](docs/scenario-overview.md)
- **版本更新日志**：[CHANGELOG.md](CHANGELOG.md)
- **权威业务规格**：[docs/specs/supervision.md](docs/specs/supervision.md)
- **五维架构与模块图谱**：[docs/architecture.md](docs/architecture.md)
- **系统功能与操作说明书**：[docs/manual.md](docs/manual.md)（[docs/督办操作手册.docx](docs/督办操作手册.docx)）
- **分角色快速上手指南**：[docs/督办分角色快速上手指南.md](docs/督办分角色快速上手指南.md)（[docs/督办分角色快速上手指南.docx](docs/督办分角色快速上手指南.docx)）
- **演示栈初始化、门禁、发版与手册构建脚本**：`tools/`（`verify.py` / `repo-check.py` / `ui-lint.mjs` / `release_github.py` / `pack_all_in_one.py` / `_demo_common.py` / `demo-isc-sync.py` / `demo-org-setup.py` / `demo-toolbox-publish.py` / `demo-declare.py` / `demo-seed.py` / `build_manual.py` / `build_quickstart.py`）
