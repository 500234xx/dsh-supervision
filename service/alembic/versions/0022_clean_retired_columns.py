"""0022: 清零已退役的前置落实审批快照列与月报抢锁列。

- sup_tasks.accept_steps：专责下发即生效生期后前置落实审批链退役，删列清零。
- sup_mreports.editor / editor_at：周月报改免抢锁直编后旧编辑锁列退役，删列消除 15 分钟隐式锁死。
- 历史遗留状态收敛：sup_tasks.stage IN ('accept_fill','accept_flow') → 'active'；
  sup_task_depts.status IN ('fill','flow') → 'active'；sup_steps WHERE stage='accept' 清零。
"""

import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DELETE FROM sup_steps WHERE stage = 'accept'")
    op.execute(
        "UPDATE sup_tasks SET stage = 'active'"
        " WHERE stage IN ('accept_fill', 'accept_flow')"
    )
    op.execute(
        "UPDATE sup_task_depts SET status = 'active'"
        " WHERE status IN ('fill', 'flow')"
    )
    op.drop_column("sup_tasks", "accept_steps")
    op.drop_column("sup_mreports", "editor_at")
    op.drop_column("sup_mreports", "editor")


def downgrade() -> None:
    op.add_column("sup_mreports", sa.Column("editor", sa.Text(), nullable=True))
    op.add_column(
        "sup_mreports",
        sa.Column("editor_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("sup_tasks", sa.Column("accept_steps", sa.Text(), nullable=True))
