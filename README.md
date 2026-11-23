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
- `tools/` — 演示栈部署脚本（组织配置 / 三件套上架 / 业务数据种子）
- `docs/materials/` — 需求材料（流程图 + 属性设计 v2）
- `docs/specs/supervision.md` — 场景权威 spec（行为契约 + 四视角设计）
- `docs/manual.md` — 操作手册（按角色分功能点，供逐条试用）

## 部署（在底座之上）

```sh
# 1. 起底座（不含任何场景）：见 dsh-web-intranet/deploy
# 2. 接入本场景：
git clone <本仓库> dsh-supervision && cd dsh-supervision
# 2a. 插件进底座镜像构建上下文并重建 instance 镜像
#     （底座按目录原样 COPY；预装与否看 2b 的 DSH_PLUGINS 名单）
cp -R plugin/dsh-web-supervision <底座>/deploy/instance/plugins/
docker compose -f <底座>/deploy/docker-compose.yml build instance-image
# 2b. 部署 .env 增补：
#       DSH_PLUGINS=底座名单... dsh-web-supervision
#         ↑ 预装名单必须写上场景插件：compose 的 env 合并是整表替换、
#           做不到「追加」，场景片段刻意不设 DSH_PLUGINS（见 compose.yml）
#       DSH_SUPERVISION_API_TOKEN=<随机长串>
#     重建 hub 使 env 生效：
docker compose -f <底座>/deploy/docker-compose.yml up -d hub
# 2c. 起场景服务：
docker compose -f <底座>/deploy/docker-compose.yml -f compose.yml up -d
```

接线说明：hub 侧 `/services/supervision` 代理、iptables 放行名单、实例内服务地址
表（`DSH_SERVICE_URLS`）全部由底座按**服务接入注册表**自动生成——本场景在
`DSH_SEED_SERVICES` 里登记自己即可（见 compose.yml），底座不写死任何场景名。

场景插件的分发走两条正路，缺一不可：

- **预装**：`.env` 的 `DSH_PLUGINS` 写上 `dsh-web-supervision`（2a 已烘入镜像，
  实例启动即装，spawn 不依赖内网源在位）；
- **目录与技能/MCP**：运营台「工具箱货源」上架三件套（插件/技能/MCP 各一
  tgz，在 `plugin/dsh-web-supervision` 及其 `skills/`、MCP 目录 `npm pack`）——
  上架即全员，实例下次启动由底座 `dsh-web-market` 宿主侧履约装齐；
  纪要识别技能与 MCP 通道只有这条路。

### 演示栈数据（给别人演示四视角时）

fresh 栈只有 ISC 名录原始表（`isc_*`）；平台侧的部门/角色投影与演示业务数据
需要三步（工具在 `tools/`，ORIGIN 传试用入口地址；管理员 admin/wsad8246）：

```sh
# 3. 组织与角色：8 部门、13 人分部门、部门三角色、主要负责人/督办专责
uv run --with requests python tools/demo-org-setup.py <ORIGIN>
# 4. 三件套上架（先 npm pack 出 tgz 放 tools/toolbox/）
uv run --with requests python tools/demo-toolbox-publish.py <ORIGIN> tools/toolbox/
# 5. 种子业务数据：三条任务走完 建单→落实→审批生效，wux 提交一期
#    （周期由调度器启动补跑/每日 00:05 拨出；任务建好后重启一次
#     supervision 容器，让启动补跑带上新任务）
uv run --with requests python tools/demo-seed.py <ORIGIN>
```

## 测试

e2e 依赖一个底座 checkout（默认平级目录，或 `DSH_BASE_DIR` 指定）：

```sh
cd tests && python -m pytest . -q
```

夹具会：把插件放进底座构建上下文 → 底座 compose + 本片段一起拉起（含 mock-llm
假模型）→ 跑 S 系列。底座自身的 a/f/g/i/p 系列在底座仓库跑，互不依赖。
