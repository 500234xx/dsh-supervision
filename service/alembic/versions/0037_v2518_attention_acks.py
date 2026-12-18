"""0037: 督办 2.5.18 错派退转与质量诊断知晓表 sup_attention_acks。"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("sup_attention_acks"):
        op.create_table(
            "sup_attention_acks",
            sa.Column("item_key", sa.Text(), primary_key=True),
            sa.Column("acked_by", sa.Text(), nullable=False, server_default=""),
            sa.Column("acked_at", sa.Text(), nullable=False, server_default=""),
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if insp.has_table("sup_attention_acks"):
        op.drop_table("sup_attention_acks")
