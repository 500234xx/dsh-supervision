# Tasks: Paired Folder-Tab Cycle Overview & Unique-Task Todo Closure (v2.5.10)

## 1. 后端唯一任务闭环口径重构
- [x] 1.1 更新 `service/app/tasks_flow.py`：`sup_todos` 新增 `todo_task_count` / `todo_item_count`；同步核验 `_my_todos` 返回字段完备性。
- [x] 1.2 重构 `service/app/cockpit.py`：`build_weekly_tasks` 支持 `viewer_role_mode="personal"|"dept"|"leader"|"company"`、`viewer_todos`、`acked_tids_week`；落实执行人/部门/领导本人关已办即 `+1`、待办必入分母、`全量` 包含历史已归档任务（选项 ①）；`compute_cockpit_metrics` 补齐 `todo_task_count` / `todo_item_count` 并以唯一任务数对齐闭环。

## 2. 前端共享文件夹凸耳连体卡片（款式 ①）
- [x] 2.1 新建 `plugin/dsh-web-supervision/src/shared/CycleOverviewStrip.jsx` 并在 `src/sup.css` 增加青衡 2.0 令牌样式（文件夹凸耳标签 + 连体双格 + 三段进度条 + 外侧独立卡）。
- [x] 2.2 更新 `CockpitView.jsx`、`DeptHomeView.jsx`、`TodoView.jsx` 统一复用 `CycleOverviewStrip`，移除旧悬浮 `本周 | 全量` 控件；更新 `client.jsx`、`DataProvider.jsx`、`Panel.jsx` 顶栏/侧栏角标与待办数统一按唯一任务数计，并在多支线场景展示支线拆解提示。

## 3. 单测、文档、发版与三道防线验收
- [x] 3.1 在 `tests/unit/test_v258_converged_contracts.py` 补齐 `2/5 → 3/5` 全角色闭环回归单测（执行人提交、部门审核、领导签批、要求签收、单任务多支线唯一计数、全量含已归档任务、跨周审批与二轮退回重提）。
- [x] 3.2 升级版本至 `2.5.10`，更新文档与演示手册，重建 `dsh-web-supervision-2.5.10.tgz`，跑通 `verify.py fast --strict`（8/8）、独立盲审、`tools/rollout.py` 外网热更与 5 账号真机 E2E + 视觉 QA，并归档 OpenSpec 变更。
