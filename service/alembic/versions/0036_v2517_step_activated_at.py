"""0036: 督办 2.5.17 审批步骤激活时间 activated_at（精准判定跨周遗留已过期待办）。"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if insp.has_table("sup_steps"):
        st_cols = {c["name"] for c in insp.get_columns("sup_steps")}
        if "activated_at" not in st_cols:
            op.add_column(
                "sup_steps",
                sa.Column("activated_at", sa.Text(), nullable=True),
            )
        bind.execute(
            sa.text(
                "UPDATE sup_steps SET activated_at = created_at"
                " WHERE activated_at IS NULL AND status IN ('active', 'approved', 'rejected', 'merged')"
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if insp.has_table("sup_steps"):
        st_cols = {c["name"] for c in insp.get_columns("sup_steps")}
        if "activated_at" in st_cols:
            with op.batch_alter_table("sup_steps") as batch_op:
                batch_op.drop_column("activated_at")
