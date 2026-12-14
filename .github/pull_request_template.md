## 关联票据与 OpenSpec 变更单

- Closes #<issue>（无关联票时写 `N/A（维护者直派）`）
- OpenSpec 变更单：`openspec/changes/<name>/`（已归档写 `openspec/changes/archive/<YYYY-MM-DD>-<name>/`；单文件极小修复写 `N/A`）

## 改动摘要

- <核心改动 1>
- <核心改动 2>

## 提交前自检（6 项必勾）

- [ ] 已执行 `python3 tools/verify.py fast --strict`（含 `R1–R8`、`supervision-chain-governance` 与 `openspec validate --all --strict --no-interactive`）且 **0 FAILED**，并在下方贴出原始输出摘要
- [ ] 如改动可见行为、权限或契约，已通过 OpenSpec 增量规格同步至 `openspec/specs/<domain>/spec.md`，并更新 `docs/specs/supervision.md` 修订记录、`GLOSSARY.md`、`CHANGELOG.md` 及配套 `.docx` 手册
- [ ] 如改动 `plugin/` 或 `service/`，已运行 `python3 tools/pack_all_in_one.py` 更新唯一 `.tgz` 产物（并验证无旧版 `.tgz` 残留、如有 Alembic 迁移已验证无损升级）
- [ ] 已对照 `docs/agents/review.md` 完成五维代码洁净度自检（无补丁债、无死代码、无个人路径、无明文口令、零越界调底座接口）
- [ ] 如涉及前端、权限或流转改动，已在真实浏览器按受影响角色从入口走到结果并留截图（或在下文明示暂缓原因）
- [ ] 已在下文明示本次**未验证边界**（不以单测或 `mock-isc` 冒充真实内网生产环境通过）

## `python3 tools/verify.py fast --strict` 原始输出摘要

```text
<粘贴命令原始汇总输出>
```

## 未验证边界声明

- <例如：未在真实国网内网 ISC_SSO / 内网大模型池 / 真浏览器环境实测>
