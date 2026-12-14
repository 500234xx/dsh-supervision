# 领域文档消费约定

本仓库为独立业务应用仓（「重点工作督办」），在平级底座仓 `../dsh-web-intranet` 提供的通用平台能力之上维护独立的督办业务领域模型。

## 编码与开票前必读

1. **[`GLOSSARY.md`](../../GLOSSARY.md)**（仓库根）：督办领域标准词条与禁用旧词（底座共用术语见平级仓 `../dsh-web-intranet/GLOSSARY.md`）。写代码标识、OpenSpec 规格、Issue/PR 标题、测试名与界面文案时严格使用词表用词，禁止自造同义词或沿用已废除旧词（如「周月报」「拟定方案」「纳入督办统计」）。
2. **[`docs/adr/`](../adr/)**：记录难以逆转且存在真实取舍的架构决策（如 [ADR 0001](../adr/0001-qingheng-ui-and-modular-layout.md) 青衡 2.0 视觉体系与前后端领域模块化）。

## 维护纪律

- `GLOSSARY.md` 只写督办业务概念定义，不堆代码实现细节；权威行为契约归 `openspec/specs/*/spec.md`（总览索引与历史修订记录见 [docs/specs/supervision.md](../specs/supervision.md)）。
- 新需求与既有 ADR 或底座挂载契约冲突时，必须先向维护者指出并在拍板后新增/修订 ADR 或向底座提出通用契约需求，禁止在代码里静默推翻或跨仓混码。
