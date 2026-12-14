# 分诊与模块标签

## 分诊状态标签（五选一）

| 标签 | 含义 |
| --- | --- |
| `needs-triage` | 待维护者评估范围与方案 |
| `needs-info` | 待补充业务场景或前置条件 |
| `ready-for-agent` | 规格与边界已钉死，Agent 可直接认领实现 |
| `ready-for-human` | 需维护者本人确认、签核或执行内网操作 |
| `wontfix` | 明确不做或应归属底座仓 |

## 模块标签（`area/*`，仅限督办场景范畴）

| 标签 | 范围 |
| --- | --- |
| `area/auth-org` | 身份名录、成员归口、管运分离、领导视野与写通道安全防线 |
| `area/task-flow` | 双轨编号、四阶段状态机、纯主办审批链、填报熔断、考核与要求 |
| `area/ledger-import` | AI 纪要/OCR 识文、草稿箱、14 列台账修订回滚与统一选单导出 |
| `area/cockpit-ui` | 多角色导航、五面板驾驶舱、三层树抽屉、隔离日历、督办助手与分页 |
| `area/mreport` | 纯月报模板发起、无审批填写通知、Univer 协同、回写与封期导出 |
| `area/packaging-ci` | 全栈一体包 `.tgz`、`compose.yml`、开放网关契约、CI 与治理规范 |

*注：底座通用能力（`A/P/F/G/H/C/O/T` 域）归平级仓库 `../dsh-web-intranet`，本仓票域仅用 `S` 系列。*
