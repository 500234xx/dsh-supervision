# dsh-supervision

**DSH 底座场景：智能督察督办。** 本仓库是一个跑在
[dsh-web-intranet](https://github.com/500234xx/dsh-web-intranet)（DSH 多用户底座）
之上的**场景**——底座管账号/实例/模型/工具箱/审计这些基础能力，本仓库只管督办业务：
公司重点工作从交办到销项的全生命周期管控（立项/落实/周期填报/审批/变更/考核/月报）。

**与底座的概念边界**：底座与场景之间不存在代码级依赖，只有部署期接线（服务接入
注册 + 插件经底座构建上下文/工具箱进入实例）。审计是底座的安全回溯能力，只审平台
通道行为；督办的审批链/填报历史是本场景自身的业务数据，在场景内呈现。

## 仓库结构

- `service/` — 督办后端（FastAPI + 自有 alembic，表 `sup_*`，独立版本表
  `sup_alembic_version`，与底座库共用 PostgreSQL 实例）
- `plugin/dsh-web-supervision/` — DSH 插件（浏览器侧面板 + 宿主代理 + headless
  MCP 补位 `mcp.mjs`；构建产物 `lib/` 随库提交，改 `src/` 后跑 `npm run build`）
- `tests/` — 场景 e2e（S 系列 20 个用例文件；夹具引用底座 checkout）
- `docs/architecture.md` — 场景四张架构视图（业务/应用/数据/技术）
- `compose.yml` — 场景编排片段（叠加底座 compose 使用）
- `docs/materials/` — 需求材料（流程图 + 属性设计 v2）
- `docs/specs/supervision.md` — 场景权威 spec（行为契约 + 四视角设计）
- `docs/manual.md` — 操作手册（按角色分功能点，供逐条试用）

## 部署（在底座之上，两步）

```sh
# 1. 起底座（不含任何场景）：见 dsh-web-intranet/deploy
# 2. 接入本场景：
git clone <本仓库> dsh-supervision && cd dsh-supervision
#    插件进底座镜像构建上下文（底座按目录原样 COPY+预装）
cp -R plugin/dsh-web-supervision <底座>/deploy/instance/plugins/
#    .env 里设置：
#      DSH_SUPERVISION_API_TOKEN=<随机长串>
docker compose -f <底座>/deploy/docker-compose.yml -f compose.yml up -d supervision
```

接线说明：hub 侧 `/services/supervision` 代理、iptables 放行名单、实例内服务地址
表（`DSH_SERVICE_URLS`）全部由底座按**服务接入注册表**自动生成——本场景在
`DSH_SEED_SERVICES` 里登记自己即可（见 compose.yml），底座不写死任何场景名。

## 测试

e2e 依赖一个底座 checkout（默认平级目录，或 `DSH_BASE_DIR` 指定）：

```sh
cd tests && python -m pytest . -q
```

夹具会：把插件放进底座构建上下文 → 底座 compose + 本片段一起拉起（含 mock-llm
假模型）→ 跑 S 系列。底座自身的 a/f/g/i/p 系列在底座仓库跑，互不依赖。
