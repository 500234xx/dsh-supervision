# dsh-supervision

**「渝电小信」底座独立业务应用：重点工作督办（`dsh-web-supervision@2.2.1` 全栈一体包双模版）。** 本仓库运行在
[dsh-web-intranet](https://github.com/500234xx/dsh-web-intranet)（内网多用户智能体平台底座 V3）之上——
底座负责统一身份（ISC_SSO OAuth2.0 / CAS 3.0）、每用户独立容器、唯一逻辑模型池网关、开放公共能力网关、能力目录与平台通道审计；
本仓库专注督办全生命周期闭环管控：**纯人员 + Excel 内部归口角色配置（彻底零组织树依赖） → 一二三级分类词库与类别配置 → 纪要原文识文（`.doc/.docx/.pdf/.ofd` 及扫描件 `vision/ocr` 兜底 + 个人资料库纪要/台账一键选件导入）与台账导入导出 → 主办完整闭环审批、配合仅指派与点击「已知晓」零阻塞移入台账 → 变更自动撤回在途工单并重发 → 生效即开放常态填报、5% 步进下拉、本周无进展免推免审、AI 质检与四档销项锁分 → 四阶段流程（立项派单·专责专属/标准确认变更/常态推进/销项归档）与全角色统一 4 指标联动驾驶舱/部门台 → 双周期自动就绪公文周月报与五列合并附表导出**。

## 仓库结构

- `service/` — 督办后端（FastAPI + 自有 Alembic 迁移，表 `sup_*`，独立版本表 `sup_alembic_version`）
- `plugin/dsh-web-supervision/` — 独立业务应用包（`appKind: "business-app"`，青衡 2.0 视觉体系，含全屏 React 视图与实例侧只读代理；构建产物 `lib/client.js` 与全栈一体包 `tools/toolbox/dsh-web-supervision-2.2.1.tgz` 随仓同步）
- `compose.yml` — 开发联调编排片段（可选叠加底座 `deploy/docker-compose.yml` 使用；生产环境推荐直接通过 `/ops` 上传全栈一体包 `.tgz` 一键装载）
- `tools/` — 全栈一体包打包器（`pack_all_in_one.py`）、统一验证门禁（`verify.py` / `repo-check.py` / `ui-lint.mjs`）、演示初始化脚本与手册构建脚本（`build_manual.py` / `build_quickstart.py`）
- `docs/specs/supervision.md` — 权威行为契约（唯一规格主页）
- `docs/architecture.md` — 业务/应用/数据/技术四视图与页面联动图谱
- `docs/manual.md` — 系统功能与操作说明书（同源构建 `docs/督办操作手册.docx`）
- `docs/督办分角色快速上手指南.md` — 分角色一页纸速查卡与 FAQ（同源构建 `docs/督办分角色快速上手指南.docx`）
- `tests/` — 单元契约测试与 S 系列全链路端到端验证套件

## 部署与发布（生产全栈一体包一键上架 / 开发叠加编排双模）

```sh
# 方式 A（生产推荐）：构建全栈一体包并在底座 /ops「运营管控 -> 能力目录与上架审批」通过 7 项体检后一键上传授权
python3 tools/pack_all_in_one.py
# 产出 tools/toolbox/dsh-web-supervision-2.2.1.tgz，底座自动分配独立库与 32200~32299 高端口拉起 dsh-app-supervision

# 方式 B（本机开发叠加编排）：启动底座与督办场景服务
SCENARIO_DIR=$(pwd) docker compose -f ../dsh-web-intranet/deploy/docker-compose.yml -f compose.yml up -d --build

# 演示环境一键初始化（口令通过环境变量 DSH_DEMO_PASS / DSH_ADMIN_PASS 传入，零明文硬编码）：
export DSH_DEMO_PASS='<账号口令>' DSH_ADMIN_PASS='<管理员口令>'
python3 tools/demo-org-setup.py http://127.0.0.1:31081
python3 tools/demo-toolbox-publish.py http://127.0.0.1:31081 tools/toolbox/
python3 tools/demo-declare.py http://127.0.0.1:31081
python3 tools/demo-seed.py http://127.0.0.1:31081
```

## 验证门禁

```sh
# 一键快检门禁（含 ruff、ui-lint、repo-check、compose-config 与全量单元测试）
python3 tools/verify.py fast

# 仓内文档防漂移与 .docx 同源同步严检
python3 tools/repo-check.py --strict
```
