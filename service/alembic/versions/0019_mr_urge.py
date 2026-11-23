"""月报催办（S24）：sup_mreports 加 urged_at

专责对未开始/被驳回的部门月报一键催办——部门负责人的待办出现
「月报催办」，负责人打开月报编辑（取锁）即消。

纯加列，无回填。
"""

import sqlalchemy as sa

from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sup_mreports",
        sa.Column("urged_at", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("sup_mreports", "urged_at")
