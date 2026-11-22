"""类别配置对齐需求材料（2026-11-23 核对补缺）

表0/表5：周月会任务带 Ⅰ/Ⅱ/Ⅲ级分类字段（月报归类与检索命中
依据，材料 1.1）；表3表5：年度重点工作按 任务名称→分项指标→
工作要求 三级挂任务。均为 sup_categories.config 内的数据配置，
不动表结构。

- ZYH：custom_fields 增 Ⅰ级分类/Ⅱ级分类/Ⅲ级分类（文本）。
- ZN：仅当该类别存在（专责自建）时给 levels 任务名称/分项指标/
  工作要求；全新库没有 ZN，条件更新自然空跑，幂等。
  导入时 AI 自动归类 Ⅰ/Ⅱ/Ⅲ 是跟进项（材料 1.1 的 AI 部分），
  本迁移只落字段位。
"""

import sqlalchemy as sa

from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

_ZYH_CLS = (
    '[{"key":"cls1","label":"Ⅰ级分类","type":"text"},'
    '{"key":"cls2","label":"Ⅱ级分类","type":"text"},'
    '{"key":"cls3","label":"Ⅲ级分类","type":"text"}]'
)
_ZN_LEVELS = (
    '[{"name":"任务名称"},{"name":"分项指标"},{"name":"工作要求"}]'
)


def upgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE sup_categories SET config = jsonb_set("
            "  config::jsonb, '{custom_fields}', CAST(:cls AS jsonb))::text"
            " WHERE code = 'ZYH'"
        ).bindparams(cls=_ZYH_CLS)
    )
    op.execute(
        sa.text(
            "UPDATE sup_categories SET config = jsonb_set("
            "  config::jsonb, '{levels}', CAST(:lv AS jsonb))::text"
            " WHERE code = 'ZN'"
        ).bindparams(lv=_ZN_LEVELS)
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE sup_categories SET config = jsonb_set("
            "  config::jsonb, '{custom_fields}', '[]'::jsonb)::text"
            " WHERE code = 'ZYH'"
        )
    )
    op.execute(
        sa.text(
            "UPDATE sup_categories SET config = jsonb_set("
            "  config::jsonb, '{levels}', '[]'::jsonb)::text"
            " WHERE code = 'ZN'"
        )
    )
