# 行为规格（specs）演进规则（OpenSpec + GitHub 原生模式）

规格是**仓内的活文档**，不是工单。本仓采用与平台底座完全一致的 **「上游 OpenSpec + 下游 Matt Pocock 技能集 + 仓内链路门禁 / GitHub CI」** 双层 AI 研发体系：

- **权威活规格**：`openspec/specs/<能力域>/spec.md`（6 大督办能力域，随代码归档同步演进）；[docs/specs/supervision.md](../specs/supervision.md) 作为场景总览索引、总准则摘要与历史修订台账。平台底座规格归平级底座仓 `../dsh-web-intranet/openspec/specs/`。
- **增量变更单**：`openspec/changes/<change-name>/` 承载一次具体需求的 `proposal.md`、增量 `specs/`、`design.md` 与 `tasks.md`；验证通过后执行 `/openspec-archive-change` 合入 `openspec/specs/` 并永久归档至 `openspec/changes/archive/<YYYY-MM-DD>-<change-name>/`。
- **仓库级护栏配置**：[openspec/config.yaml](../../openspec/config.yaml) 固化了与底座的只读对接契约、管运分离与视野隔离红线、Fail-Loud 铁律与唯一 `.tgz` 产物守卫。

## 标准 6 步迭代闭环（与 GitHub 无缝衔接）

1. **立项（可选 Issue）**：中大型需求可在 GitHub 创建 Issue（使用 `.github/ISSUE_TEMPLATE/` 或 `gh issue create`，票域仅用 `S` 系列），日常小快改可直接推进并在 `proposal.md` 标注 `N/A（维护者直派）`。
2. **对齐拍板**：存在多解或权限/交互边界不清时，先用 `grilling` + `domain-modeling` 对齐并给出推荐项；涉及不可逆架构取舍时补充 `docs/adr/`。
3. **提案拆解**：运行 `/openspec-propose` 在 `openspec/changes/<name>/` 一次生成 `proposal.md`、`specs/`、`design.md` 与 `tasks.md`，增量规格严格采用 `ADDED / MODIFIED / REMOVED / RENAMED Requirements`、`SHALL/MUST` 与 `Scenario (WHEN/THEN)`（单条需求正文不超过 500 字符）。
4. **编码实现**：运行 `/openspec-apply-change` 逐项实现（复杂状态机/权限逻辑走 `tdd`，疑难问题走 `diagnosing-bugs`，源头直改禁补丁）；凡改动 `plugin/` 或 `service/` 同步运行 `python3 tools/pack_all_in_one.py` 更新唯一最新 `.tgz`。
5. **审查与实测**：执行 `code-review`（双轴并行审查）+ `supervision-chain-governance` 链路核验 + `python3 tools/verify.py fast --strict`（含 `R1–R8` 与 `openspec validate --all --strict --no-interactive`）；涉及界面/权限/流程改动须在真实浏览器按受影响角色从入口走到结果并留截图。
6. **归档与发版**：验证闭环后运行 `/openspec-archive-change` 自动合入主规格并归档，同步更新 [docs/specs/supervision.md](../specs/supervision.md) 修订记录、[CHANGELOG.md](../../CHANGELOG.md) 及配套 `.docx` 手册；PR（`.github/pull_request_template.md`）或推送 `main` 触发 `.github/workflows/ci.yml`；正式发版执行 `python3 tools/release_github.py`。

## 约定

- 术语定义归 [GLOSSARY.md](../../GLOSSARY.md)（底座共用术语见 `../dsh-web-intranet/GLOSSARY.md`），不在规格正文重复抄写；重大取舍归 `docs/adr/`。
- 砍掉的能力通过 OpenSpec `REMOVED Requirements` 从主规格彻底删除（不留「Deprecated」占位假话），并在修订记录留痕。
- 规格与文档严禁包含个人本机路径、明文口令、内网密钥或未加退役说明的已废除旧口径（由 `tools/repo-check.py` `R1–R4/R8` 在 CI 中硬拦截）。
