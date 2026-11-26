# dsh-supervision

**DSH 底座独立业务应用：智慧督办 2.0（`dsh-web-supervision@1.0.0`）。** 本仓库运行在
[dsh-web-intranet](https://github.com/500234xx/dsh-web-intranet)（DSH 内网多用户底座）之上——
底座负责统一身份（ISC_SSO）、每用户独立容器、底座模型网关、能力目录与平台通道审计；
本仓库专注督办全生命周期闭环管控：**1.1 交办抽取 → 1.2 同构承接与角色审批 → 2.1 严格定时填报与四档销项 → 2.2/2.3 动态管控与考核 → 两级高交互驾驶舱 → 免锁周月报**。

## 仓库结构

- `service/` — 督办后端（FastAPI + 自有 Alembic 迁移，表 `sup_*`，独立版本表 `sup_alembic_version`）
- `plugin/dsh-web-supervision/` — 独立业务应用包（`appKind: "business-app"`，含全屏 React 视图与实例侧只读代理；构建产物 `lib/client.js` 与 `tools/toolbox/dsh-web-supervision-1.0.0.tgz` 随仓同步）
- `compose.yml` — 场景编排片段（叠加底座 `deploy/docker-compose.yml` 使用）
- `tools/` — 演示环境初始化脚本（组织锚定同步、能力目录单包发布、用户启用声明、2.0 全链路种子数据）
- `docs/specs/supervision.md` — 权威行为契约（唯一规格主页）
- `docs/architecture.md` — 业务/应用/数据/技术四视图与页面联动图谱
- `docs/manual.md` — 分角色操作核验手册
- `tests/` — 单元契约测试与 S 系列全链路端到端验证套件

## 部署与发布（叠加底座）

```sh
# 1. 启动底座服务（见 dsh-web-intranet/deploy）
# 2. 启动督办场景后端（自动执行 Alembic 迁移并预置 5 大任务类别与一二级分类标准词库）：
SCENARIO_DIR=$(pwd) docker compose -f ../dsh-web-intranet/deploy/docker-compose.yml -f compose.yml up -d --build

# 3. 构建并打包业务应用（源码改动后执行）：
cd plugin/dsh-web-supervision && npm run build && npm pack --pack-destination ../../tools/toolbox/

# 4. 演示环境一键初始化（组织锚定 → 发布 dsh-web-supervision-1.0.0.tgz 至能力目录 → 启用声明 → 2.0 种子数据）：
python3 tools/demo-org-setup.py https://localhost:8443
python3 tools/demo-toolbox-publish.py https://localhost:8443 tools/toolbox/
python3 tools/demo-declare.py https://localhost:8443
python3 tools/demo-seed.py https://localhost:8443
```

## 验证门禁

```sh
# 文档门禁检查（0 Errors, 0 Warnings）
node ~/.codex/scripts/check-agents-docs.mjs .

# 单元测试与全链路 E2E 测试
pytest tests/ -q
```
