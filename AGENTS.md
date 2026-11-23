# dsh-supervision

**DSH 底座（`dsh-web-intranet`）之上的「智能督察督办」业务场景仓库**。底座能力（账号、实例生命周期、模型分档、工具箱分发、平台通道审计）归平级底座仓 `/Users/D/Desktop/dsh-web-intranet`；本仓只负责督办业务全生命周期（组织与督办角色、任务立项/导入、落实、周期填报、四视角审批与驾驶舱、变更、AI 质检、销项打分、月报汇编导出）。

## Workflow & 铁律

继承底座仓 `AGENTS.md` 与 `docs/agents/engineering.md` 同一套协作及工程铁律：

1. **先对齐、先落档、后编码**：需求或角色流转边界不清先用 `grilling` 对齐，先更新本仓 `docs/specs/supervision.md` / `docs/architecture.md`，再改代码。
2. **源头直改，禁打补丁与历史兼容**：结构调整直接改源头（`service/` 后端与 `plugin/dsh-web-supervision/src/` 前端源码并重跑 `npm run build`），同步清零过期文案与死代码。
3. **严守底座/场景边界**：不自建账号认证，复用底座 `dsh-platform-session` 共用会话与 `DSH_SERVICE_URLS`；督办审批链与填报历史属本场景业务数据（`sup_steps`/`sup_reports`），在任务详情内呈现，绝不写入底座 `action_log`。
4. **票域**：仅使用 `S` 系列（督办业务票）。

## Run / Verify

- 前端插件构建：`cd plugin/dsh-web-supervision && npm run build`（产出 `lib/client.js`）
- 叠加起栈（需平级目录存在 `dsh-web-intranet` 或指定 `DSH_BASE_DIR`）：
  `SCENARIO_DIR=/Users/D/Desktop/dsh-supervision docker compose -f /Users/D/Desktop/dsh-web-intranet/deploy/docker-compose.yml -f /Users/D/Desktop/dsh-supervision/compose.yml up -d --build`
- 场景端到端测试：`cd tests && python -m pytest . -q`
- 文档门禁：`node /Users/D/.codex/scripts/check-agents-docs.mjs /Users/D/Desktop/dsh-supervision`

## 文档索引

- **权威业务规格**：`docs/specs/supervision.md`
- **四张架构视图与角色流转**：`docs/architecture.md`
- **分角色操作手册**：`docs/manual.md` 及同源生成的 `docs/督办操作手册.docx`
- **演示栈初始化工具**：`tools/`（`demo-org-setup.py` / `demo-toolbox-publish.py` / `demo-declare.py` / `demo-seed.py`）
