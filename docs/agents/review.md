# PR 与交付审查约定

本仓库所有交付（含常规分支 PR 与维护者授权的快修提交）共享同一验收标准，与平台底座 `../dsh-web-intranet/docs/agents/review.md` 同标。独立审查保持**只读**（不改代码、不提交、不推送）；开发方自审按同格式逐项核验。

## 追溯与文档完备性

- **常规 PR**：正文须按 `.github/pull_request_template.md` 注明 `Closes #<票>`（或维护者直派说明）及对应 OpenSpec 变更单路径（`openspec/changes/<name>/` 或归档路径）；缺需求来源列为「必须改」。
- **文档与产物同步（必检）**：凡改动可见行为、权限口径、界面文案或前后端代码，同一交付内须经 OpenSpec 增量规格同步 `openspec/specs/`，更新 [docs/specs/supervision.md](../specs/supervision.md) 修订记录、[GLOSSARY.md](../../GLOSSARY.md)、[docs/architecture.md](../architecture.md)、[CHANGELOG.md](../../CHANGELOG.md) 及相关手册/`.docx`；改动 `plugin/` 或 `service/` 须同步执行 `python3 tools/pack_all_in_one.py` 保持唯一 `.tgz` 同步。

## 审查与验证方式

- **统一快检门禁原输出（必附）**：每次交付与审查报告必须附带 `python3 tools/verify.py fast --strict` 的**原始终端输出**（含 `ruff`、`ui-lint`、`ui-kit-sync`、`repo-check` `R1–R8` 含 `supervision-chain-governance` 与 `openspec validate`、`compose-config` 及 `pytest tests/unit` 汇总行，0 FAILED）。
- **未验证边界显式声明（必附）**：必须单独列出本次尚未在真实目标环境实测的范围（如真实国网 `ISC_SSO`、真实内网大模型池/OCR 并发、云端或 GitHub Actions CI 远端运行等），严禁以单测或 `mock-isc` 冒充真环境通过。
- **多角色真实浏览器走查（界面/权限改动硬门禁）**：凡用户可见改动，须按受影响角色（如 `inspector` / `leader` / `leader+platform_admin` / `dept_head` / `executor` / `pure_admin`）在真实浏览器从入口走到结果并留截图，重点核验管运分离、视野隔离、日历隔离、分页与按钮文案一致性。

## 五维代码洁净度必检清单

对照 [docs/agents/engineering.md](engineering.md) 与 `.agents/skills/supervision-chain-governance/SKILL.md` 逐维核查，命中任一红线一律列为「必须改」：

1. **孤立僵尸文件与废弃产物**：无孤立未引用模块、旧版 `.tgz` 残留、临时备份文件或个人本机绝对路径（`R1` / `R5` 硬拦截）。
2. **未引用导出与不可达死代码**：清零零调用函数/组件/路由/CSS 类（注意保留 `host.js`、`client.js`、FastAPI 路由与 Alembic 迁移链动态入口）。
3. **迭代残留兼容层与静默兜底**：源头直改，清零旧字段兼容分支、恒真/恒假开关、大段注释旧代码、吞异常空 `catch` 及 AI/OCR 假兜底。
4. **同仓重复造轮子与组件收敛**：分页统一走 `shared/Pagination.jsx`、导出选单统一走共享组件、UI 控件统一联编 `@dsh-web/ui`（`ui-kit-sync`），杜绝同仓两套重复实现。
5. **死依赖、明文密钥与过期配置**：零无用依赖、零明文口令（`R4`）、零前端公网 URL（`R5`）、零越界调底座接口或写 `action_log`（`R7`）。

## 输出格式

结论按三组列出，指明 `文件:行号` 与依据；`python3 tools/verify.py fast --strict` 原始输出、「代码洁净度审查」结论、「未验证边界声明」及（涉及界面改动时的）浏览器走查过程各自单独成节：

- **必须改**：验收不达标、越权或视野泄漏、前后端契约/文案失真、破坏既有功能、泄露凭据、违反源头直改/洁净度/底座边界红线、缺 `verify fast` 原输出或隐瞒未验证边界的问题。
- **建议改**：不影响当前功能正确性但有明确简化空间的点。
- **没问题**：已实际过手核实的链路要点。

「必须改」清零且验证门禁全绿后标注 **审查通过**。
