# PR 与交付审查约定

本仓库所有交付（含常规分支 PR 与维护者授权的快修提交）共享同一验收标准，与平台底座 `../dsh-web-intranet/docs/agents/review.md` 同标。独立审查保持**只读**（不改代码、不提交、不推送）；开发方自审按同格式逐项核验。

## 追溯与文档完备性

- **常规 PR**：正文须按 `.github/pull_request_template.md` 注明 `Closes #<票>`（或维护者直派说明）及对应 OpenSpec 变更单路径（`openspec/changes/<name>/` 或归档路径）；缺需求来源列为「必须改」。
- **文档与产物同步（必检）**：凡改动可见行为、权限口径、界面文案或前后端代码，同一交付内须经 OpenSpec 增量规格同步 `openspec/specs/`，更新 [docs/specs/supervision.md](../specs/supervision.md) 修订记录、[GLOSSARY.md](../../GLOSSARY.md)、[docs/architecture.md](../architecture.md)、[CHANGELOG.md](../../CHANGELOG.md) 及相关手册/`.docx`；改动 `plugin/` 或 `service/` 须同步执行 `python3 tools/pack_all_in_one.py` 保持唯一 `.tgz` 同步。

## 开发后强制三步收尾闭环（零新增插件 · 自动触发）

本仓库已完备配备 **OpenSpec + Matt Pocock（`grilling`/`tdd`/`diagnosing-bugs`/`code-review`）+ `supervision-chain-governance`**，严格遵循「同域只留一套主力能力」原则，**严禁再引入与现有 TDD/Debug/Code-Review 重叠的外部元技能包（如 Superpowers）**。每次代码或交互开发完成后、向维护者交付前，必须自动走完以下三道防线（不得等维护者口头催促才执行）：

1. **防线 ① · 仓内静态与宿主硬门禁（拦截 ~70% 低级运行时崩溃）**：
   - 必跑 `python3 tools/verify.py fast --strict` 并附**原始终端输出**（8 项 0 FAIL：`ruff`、`ui-lint`、`js-check`［Node `--check` + `oxlint` `no-undef`/TDZ/`react/rules-of-hooks` + Cordis 严格 `ctx` Proxy 挂载 `host.js` + `lib/client.js` 沙箱冒烟］、`shell-syntax`、`ui-kit-sync`［含 `build.mjs --check` 产物字节鲜度］、`repo-check R1–R8` 含 `R7` 链路治理与 `R8` OpenSpec 强校验、`compose-config` 及 `pytest tests/unit`）。
2. **防线 ② · 发版同步清旧容器防半新半旧（拦截 ~10% 环境错位）**：
   - **模式 A（全栈一体包热更）**：统一通过 `python3 tools/rollout.py` 执行「前置门禁 → 现有 ACL 快照 → 底座 7 项 `preflight` → 原地上传与 ACL 守护 → `/healthz` 就绪探针 → 自动枚举全部在线用户长驻实例执行 `reset-plugins` 刷新」，杜绝后端已新、用户容器仍跑旧前端的半新半旧故障；
   - **模式 B（本地叠加底座）**：若同步重建底座实例镜像，配合底座 `../dsh-web-intranet/deploy/dshctl.sh rollout` 自动优雅回收旧镜像在线用户容器。
3. **防线 ③ · 自动触发独立盲审 + 动作级真机浏览器点测（消化 ~20% 交互/反代/冗余漏删）**：
   - **自动独立盲审**：凡本次改动 **`>= 3` 个源码文件**、**新增功能**、**修改角色权限/状态机/写通道** 或 **发版前**，必须自动按 Matt Pocock `code-review` 技能派生**独立只读子智能体**审查 `git diff`、对应 `openspec/specs/` 活规格与下方**六维代码与产品表面洁净度**，所有「必须改」清零后方可交付（独立审查方严格只读，不改码、不提交、不推送）；
   - **动作级真机点测**：凡涉及 UI 或后端接口改动，向维护者汇报前必须在真实运行环境按受影响角色（`inspector` / `leader` / `dept_head` / `executor` 及复合叠加账号）由浏览器/Playwright **真点通核心增删改导出动作**（含空值、错误提示、越权拦截、反代 HTTPS 同源 `Origin` 与翻页边界），硬核验 **`0 console/page error` + `0 非预期 4xx/5xx` + 目标组件非空渲染 + 截图视觉自检**，把第一轮真机试错彻底消化在 Agent 内部；
   - **未验证边界显式声明（必附）**：必须单独列出本次尚未在真实目标环境实测的范围（如真实国网 `ISC_SSO`、真实内网大模型池/OCR 并发、Univer 多人实时协同服务等），严禁以单测或 `mock-isc` 冒充真环境通过。

## 六维代码与产品表面洁净度必检清单

对照 [docs/agents/engineering.md](engineering.md) 与 `.agents/skills/supervision-chain-governance/SKILL.md` 逐维核查，命中任一红线一律列为「必须改」：

1. **孤立僵尸文件与废弃产物**：无孤立未引用模块、旧版 `.tgz` 残留、临时备份文件或个人本机绝对路径（`R1` / `R5` 硬拦截）。
2. **未引用导出与不可达死代码**：清零零调用函数/组件/路由/CSS 类（注意保留 `host.js`、`client.js`、FastAPI 路由与 Alembic 迁移链动态入口）。
3. **迭代残留兼容层与静默兜底**：源头直改，清零旧字段兼容分支、恒真/恒假开关、大段注释旧代码、吞异常空 `catch` 及 AI/OCR 假兜底。
4. **同仓重复造轮子与组件收敛**：分页统一走 `shared/Pagination.jsx`、导出选单统一走共享组件、UI 控件统一联编 `@dsh-web/ui`（`ui-kit-sync`），杜绝同仓两套重复实现。
5. **死依赖、明文密钥与过期配置**：零无用依赖、零明文口令（`R4`）、零前端公网 URL（`R5`）、零越界调底座接口或写 `action_log`（`R7`）。
6. **交互入口与能力域正交收敛（专防 AST 存活但体验冗余）**：能力升格为主页面/工作台后清零旧位置旁路按钮与旧抽屉，严禁两处不同名入口触发同一弹窗或动作；同一任务域只留一套主力 Skill/Plugin（严禁叠加 Superpowers 等同域重叠元技能包）；有状态点或构建按钮必须提供透明结果查看入口（低频维护动作收进 `⋯`，危险操作收纳层级一致）；外部插件注入全局设置/顶栏的私货槽位显式裁剪。

## 输出格式

结论按三组列出，指明 `文件:行号` 与依据；`python3 tools/verify.py fast --strict` 原始输出、「代码洁净度审查」结论、「未验证边界声明」及（涉及界面改动时的）浏览器走查过程各自单独成节：

- **必须改**：验收不达标、越权或视野泄漏、前后端契约/文案失真、破坏既有功能、泄露凭据、违反源头直改/洁净度/底座边界红线、缺 `verify fast` 原输出或隐瞒未验证边界的问题。
- **建议改**：不影响当前功能正确性但有明确简化空间的点。
- **没问题**：已实际过手核实的链路要点。

「必须改」清零且验证门禁全绿后标注 **审查通过**。
