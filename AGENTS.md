# dsh-supervision

## 定位（先读这个）

本仓库是 **DSH 底座（dsh-web-intranet）之上的督办场景**，不是底座。
底座能力（账号/审计/模型/工具箱/实例治理）归底座仓库；这里只有督办业务。
改代码前先问自己：这个东西是"督办业务"吗——不是就别动这里，去底座仓库。

## Workflow

通用协作流程（阶段、技能、迭代规则）见底座仓库 `AGENTS.md`，同一套角色规则：

- **开发**：认领 `ready-for-agent` 票，一票一分支开 PR，按审查意见迭代到清零。
- **审查**：三组格式（必须改/建议改/没问题）在 PR 评论交付；UI 改动按底座
  `docs/agents/review.md` 的真实浏览器走查留证据。
- **合并**：全票完成、e2e 绿后按序并入 main。
- **票域**：本仓库只有 S 域（督办）；编号沿用 S 系列（下一个 S22）。

## 底座依赖（开发/测试前确认）

- 需要 dsh-web-intranet checkout：默认平级目录或 `DSH_BASE_DIR` 环境变量
- e2e：`cd tests && python -m pytest . -q`（夹具自动叠加底座 compose + 本片段）
- 底座接口约定变化（服务注册表 / DSH_SERVICE_URLS / DSH_HEADLESS_INSERTS
  / DSH_SEED_SERVICES）属于底座 spec，本场景跟版升级
