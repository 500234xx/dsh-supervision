---
status: Accepted
date: 2026-11-26
---

# ADR 0001：智慧督办 2.0 青衡视觉重绘与前后端领域模块化架构

- **状态**：已接受（2026-11-26）
- **关联文档**：[`docs/specs/supervision.md`](../specs/supervision.md)、[`docs/architecture.md`](../architecture.md)

## 背景

`dsh-supervision` 2.0 首版上线后，前后端存在两类结构性债：
1. **界面挤迫与 AI 模板感**：详情抽屉存在三层套娃边框，台账首屏被统计大卡与展开的风险条挤占，驾驶舱使用七彩顶线与毛玻璃渐变；同时长文区（完成标准、进展、AI 诊断）缺乏舒适阅读行距。
2. **大文件耦合**：前端 `constants.js` 硬编码数百行样式字符串，`TaskDetailDrawer.jsx` / `TaskDetailParts.jsx` 混杂状态判定与多种角色表单；后端 `tasks_flow.py` 体量较大，缺少向前端直接输出结构化 `my_actions` 待办聚合清单。

## 决策

1. **构建期接入底座 `@dsh-web/ui` 青衡设计系统**：
   - 删除 `constants.js` 内联样式墙与全部 Emoji 装饰符，全部组件切换至 `var(--q-*)` 语义令牌与线性 SVG 图标；
   - 自动跟随宿主 `[data-theme="light|dark"]` 浅色/深色主题（不设独立装饰性大屏模式），抽屉、弹窗与下拉浮层经 `Portal` 挂载至 `.q-root` 宿主主题层，智能问答收口为右下角悬浮胶囊与多轮浮窗。
2. **前端 `plugin/dsh-web-supervision/src/` 按功能域模块化**：
   - `app/`（`Panel`、`DataProvider`、`useRoles`、`api`）、`features/ledger/`、`features/todo/`、`features/task/`（含 `HoldBar`、`MyActionCard`、各动作表单与阅读页签）、`features/create-import/`、`features/cockpit/`、`features/mreport/`、`features/admin/`（含专责「配置」页签与督办管理员「组织与权限」视图）。
3. **后端契约增强与职责收敛**：
   - 任务详情输出结构化 `held_by` 与当前登录人专属 `my_actions` 数组，待办接口合并同任务同支线多期逾期填报；
   - 保留专责直接修改任务总时限的能力，周月报新增按章节 `version` 乐观锁与智能汇编预览接口，种子数据去除测试编号前缀并将场景说明迁入 `备注`。
