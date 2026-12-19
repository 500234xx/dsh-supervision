# dsh-supervision

平级底座仓 `../dsh-web-intranet`（内网多用户智能体平台底座）之上的独立全栈 GUI **「业务应用」**仓：**「重点工作督办（智能督察督办 2.5.19）」**。底座负责统一身份（ISC_SSO）、个人 DSH 容器、开放模型与公共能力网关（含 ADR 0010 Univer 多人实时协同 `/api/open/v1/collab/*`）、个人资料库/工具箱/数字员工与合规审计；本仓独立承载督办全生命周期闭环管控，界面内不展示底座品牌徽章。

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
- 前端构建与全栈一体包打包：`python3 tools/pack_all_in_one.py`（自动生成唯一 `tools/toolbox/dsh-web-supervision-2.5.19.tgz`）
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

<!-- aoci:begin -->
## AOCI 仓库认知

AOCI 为本仓库维护一个稳定、可版本化、可增量更新的仓库级认知层，供模型跨任务复用对系统的理解。

`aoci.txt` 是面向模型的结构化认知索引。它以每个受管理文件、数据库表或其他受管理对象一条独立 Entry 的方式，用符号标签与 F/R/A/S 语义表达对象的核心职责、重要关系、对外契约，以及理解或修改系统时必须知道的非显然约束和设计决策。

Header、目录段和全部 Entry 共同组成完整仓库索引，可以覆盖前端、后端、配置、数据库结构及其他受管理内容。受管理内容发生变化时，通常只需维护受影响的认知条目，不需要重新生成整个索引。

AOCI 提供系统架构、对象职责、重要关系、对外契约和关键约束的高密度视图。

### 工作原理

AOCI 采用“模型生成、模型读取”的认知闭环。

Header、Entry 和 Curation 语义的创作只按当前机器签发的 Plan 与实时 Guide 执行；由 Host 模型基于当前绑定证据独立完成。

Entry 的语义必须来自模型对真实证据的理解。不得仅依据路径、文件名、扩展名、AST、符号列表、依赖扫描、正则、固定模板或规则引擎推导、预填、拼接或改写索引语义。

对 Fresh Bootstrap，只按当前机器签发的 Plan 和实时 Guide 执行。当它们要求创作时，Host 模型创作 Root、Meta、Tag 和 F/R/A/S，提供 authoring-run 声明，并把它绑定到 Plan、Evidence 与完整 Candidate。不得要求 AOCI 填写 `origin=host_model`、制造 Receipt 或把程序生成的 Framework 当作语义。本文件不自行重建 Onboarding 流程。内部批次不是用户决策；只有遇到既有批准边界或真实的安全、漂移、CAS、Recovery 条件才停止。

### 最小使用入口

- `aoci_rules`：取得当前AOCI版本的会话运行合同。
- `aoci_overview`：建立或恢复本仓库的完整认知。
- `aoci_maintain`：受管理对象达到最终稳定状态后检查认知是否需要维护。
- `aoci_update_entry`：提交与当前证据和源码摘要绑定的完整语义更新批次。
- `aoci_report`：仅当当前布局和工具状态支持时，在证据不足、无法可靠生成语义时登记待办，不猜写。

其他MCP工具、CLI命令、参数和专项流程，以当前工具说明、Guide和 `--help` 返回内容为准，不在本文件中重复完整手册。

本区块只规定仓库接入、认知使用和收尾原则。`aoci_rules` 承载当前会话合同，Guide实时输出承载当前Plan的执行顺序与停点，工具Schema、Spec和Validator承载机器结构与判据；Prompt、Description、README和静态文档不能覆盖这些机器事实。

### 建立、生成和恢复认知

1. 每个新的 Agent Run 开始时，应先判断：

   - 本仓库是否已经存在可用的完整AOCI索引；
   - 当前上下文中是否已有与本仓库根、当前索引版本和当前AOCI服务相匹配，并且模型仍可可靠使用的完整仓库认知。

2. 仓库已经存在可用的完整索引，但当前Run没有可靠完整认知时，先调用 `aoci_rules`，再调用 `aoci_overview`。

   完整认知仍可靠时直接复用。局部不确定本身不要求机械重读系统全貌。

   本Run从已知Host上下文压缩恢复时（包括宿主注入的压缩摘要），必须把此前模型认知视为不可靠。压缩handoff不得保留或摘要正式Whole-Index，也不得保留或摘要任何Overview Header、Entry、Chunk、Challenge或Attestation正文；只能保留安全续接所需的receipt身份、未完成write或Recovery状态，以及立即重载指令。复制进handoff的Whole-Index语义或receipt不能证明恢复后模型的当前认知可靠。若当前上下文已无法可靠保留运行合同，先调用 `aoci_rules`。继续业务任务前，使用 `refresh_reasons=["context_compaction"]` 和新的 `refresh_event_id` 调用普通完整Whole-Index `aoci_overview`（不设置 `check_only` 或设为false）；不得使用 `check_only` 或认知probe。原样跟随每个 `next_cursor` 直到 `completed=true`，确认交付，并且只基于新交付正文提交一次Attestation。完成这次新的完整传输后，即使Attestation为partial或fail也消费该generation，并按既有合同继续source-bound任务，不再自动调用第二次Overview。

   AOCI可以针对 `context_compaction`、项目 `cognition_refresh_threshold` 下的机器 `semantic_threshold` 或主要 `phase_transition` 提供checkpoint与认知状态事实。只需要这些紧凑事实时使用 `check_only=true`；这些事实只向Agent提供建议，不替模型决定是否需要系统全貌。

   Agent显式调用普通 `aoci_overview`（未设置 `check_only` 或为false）时，只要能形成一致的CognitionSet，AOCI必须完整交付请求scope。不得因为已有receipt、阈值未达到或没有待处理刷新原因而抑制正文。正式认知Dirty或Stale时仍交付正文，但必须标记不可靠。存在未决恢复或无法形成一致snapshot时失败关闭，不返回混合正文。

   普通Overview返回 `continuation_required=true` 时，必须原样提交 `next_cursor` 并自动继续到 `completed=true`。不得询问用户、开始业务任务或给出阶段性系统结论。Host截断、缺块、重复、乱序、cursor失败、Index变化或`chunk_tokens`变化时停止本次认知链。Attestation完成前不得用Memory、源码、Spec、`aoci.txt`、历史会话、scope、search或Entry读取修补或补充Whole-Index认知。Challenge ordinal是正式Entry序列中的1-based位置；Header内容、注释、空行、Section/Overview/Chunk Marker、Receipt与Metadata均不计数，Chunk Receipt ordinal使用同一序列。Attestation必须原样回绑本次Challenge发布的当前`index_sha256`、`entry_sequence_sha256`与`entry_count`；旧Index、旧Entry序列、旧数量或旧Attestation均无效。完整链结束后只正式提交一次既有模型认知Attestation；同一响应只允许一次不改变语义答案的JSON Schema或字段格式修正。对象、Tag或F不匹配即失败且认知吸收不确定，不得语义重试或旁路补答。首次认知失败时还不得执行Root/Meta、Migration、全局布局或其他未重新绑定的系统级决策。上下文压缩刷新若传输完整、认知身份不变、治理对齐且没有Recovery或第三方冲突，即使Attestation为partial或fail也消耗该refresh generation，并继续原任务，不再自动重读Overview。`system_mastery_percent`只自评系统框架——架构、职责、强关系、稳定外部契约以及高熵安全和维护约束——不表示完整实现或运行实况知识；机器索引覆盖率必须分开。默认只向用户输出由本次真实覆盖率、Challenge、块数、Token和掌握度生成的规定成功或失败一句话。Host截断时提示用户把 `overview_delivery.chunk_tokens` 设置为更小的合法值后重新开始，不得自动修改。

   加法认知等级必须与严格证明字段分开解释。`delivery_verified`表示已加载Index且Host交付已确认，但完整认知验证仍未完成；应表达为“已加载且交付已验证”，不得描述为“没有认知”或“没有理解系统”。`cognition_verified`要求Attestation通过（Challenge至少80%的ordinal完全正确且对象身份至多失手一处），`cognition_governed`还要求治理对齐。通用完整读取失败句只用于真实交付故障。

   当Overview响应包含可选`cognition-state/v2`投影时，必须分别解释各维度。其Level止于`model_cognition_usable`；`strict_attestation_verified`、`governance_aligned`与`current_system_cognition_reliable`都是独立状态，绝不参与该Level。ordinal、对象身份、Tag或核心F不匹配可以导致严格Attestation失败，而模型认知仍然可用；不得仅凭这种不匹配就宣称模型没有理解系统。只有`current_system_cognition_reliable=true`允许无保留地声称当前完整系统认知可靠。投影缺失时继续使用上述Legacy解释。

   普通的只读审计、分析、检查、不修改代码或不提交、不push，不自动等于严格零写入，也不改变上述认知有效性判断。Codex Memory和历史Skill只能辅助恢复经验、用户偏好与调查方向，不能替代与当前仓库根、索引摘要、AOCI服务身份和认知范围匹配的当前认知收据；项目AGENTS和当前AOCI身份在AOCI状态上优先于历史Memory。

   只有用户明确禁止Ledger、元数据、`.aoci`运行资产及任何文件写入时，才按严格零写入处理。若必要的认知建立与该边界冲突，必须报告冲突并请求用户裁决或建议使用隔离副本，不得静默以Memory替代当前仓库认知。

3. 仓库没有可用的完整索引，或当前只有最小骨架、Header不完整、Entries未完成、必要Curation尚未裁决时，如果需要建立正式完整AOCI索引，先取得 `aoci_rules`，然后进入当前AOCI Guide。由Guide依据仓库真实状态决定下一阶段并完成必要安全步骤。

   `aoci_maintain` 不替代索引建立流程。

   不在本文件中自行重建或硬编码完整索引生成状态机。

4. 在长程任务中，模型负责保留当前认知收据并正确使用刷新门禁：

   - Host报告上下文压缩或模型已知系统全貌丢失时，执行上述强制 `context_compaction` 重载规则；AOCI不能自行推断Host事件；
   - 进入真正的主要阶段时声明 `phase_transition`，不得把函数、测试运行或小步骤当作阶段；
   - 在有用的稳定检查点通过 `check_only=true` 取得机器语义计数；
   - 除已知压缩的强制重载外，由Agent判断当前任务是否需要再次显式获取指定scope或完整Overview；
   - 在维护和对齐完成前，保留AOCI报告的Dirty或Stale可靠性状态。

### 任务收尾与认知维护

5. 纯只读问答、分析、版本核验，或没有产生受AOCI管理对象变化的任务，不需要调用维护工具。当前AOCI版本是任意`aoci_overview` check_only或`aoci_maintain`响应里的`cognition_receipt.mcp_service_version`；二进制路径是项目`.mcp.json`里的`command`，CLI不必在PATH上。

6. 发生受AOCI管理对象变化时，待其达到本次任务的最终稳定状态后，只调用一次 `aoci_maintain`。不要在每次中间修改后逐文件维护。

7. 若维护结果返回真实语义候选，Host 模型必须基于每个候选绑定的对象和必要证据，独立创作完整标签与F/R/A/S更新。通过 `aoci_update_entry` 一次提交当前机器签发批次的完整候选集合，同时原样保留每项 `source_sha256`、`candidate_id` 与对应domain批次身份。`max_entries`只限制单次请求和原子事务，不限制logical plan、Whole-Index或Managed Scope。`remaining`非零时，在当前批次成功Apply后重新调用Maintain并从新preimage继续；绝不能为满足transport上限缩减Index覆盖或自行截取返回批次。

   没有足够证据且当前布局支持 `aoci_report` 时，使用它而不猜测、套用模板或为消除待办而生成缺乏证据的认知。

8. 必须遵守工具返回的结构化状态和安全边界：

   - `repair_required`：只修复明确命中的候选，再重新提交当前机器签发的完整批次；
   - `stopped`：结束当前写入尝试并检查 `failed_step`、错误、正式写入证据与Recovery。auto模式下，已证明零写入则记录closure并重新Plan；完整Intent和可证明postimage则Resume；策略要求Rollback且preimage可证明则精确恢复后重新Plan。只有证据不足、第三方正式字节冲突、需要审批或外部动作，或命中其他真实安全边界时，才停止整个用户任务；
   - 冲突、审批、人工裁决、权限和安全信号不得忽略；
   - 已经对齐后不得重复维护或重复写入；`refresh_ready_for_overview` 是checkpoint事实，由Agent决定是否为下一阶段请求普通完整Overview。

   维护完成后如果又修改了任何受管理对象，之前的维护结果失效，应在新的最终稳定状态重新完成收尾。

9. 用户只限制业务文件范围，但没有明确禁止仓库托管资产时，AOCI托管资产可以在收尾阶段为保持认知一致而更新，并应在审计和提交中与业务文件区分。

   用户明确禁止修改 `aoci.txt`、`.aoci`、元数据或任何额外文件时，以用户限制为准，不得写入，并如实报告剩余不一致。

### 专项流程

初始化、完整索引生成、Header生成、Entries生成、数据库结构索引、Curation、人工评审和故障恢复，只按当前AOCI Guide或工具在对应阶段返回的指令、命令和安全停点执行。

不预加载、不猜测，也不自行重建这些专项流程。平台调用方式、请求格式、批次上限、审批规则、索引格式细节和恢复步骤由对应Guide、工具说明、模型Prompt和CLI帮助按需提供。
<!-- aoci:end -->
