"""新增场景配置表 sup_settings（存接入根组织锚点 scope_org_id）与部门完整 ISC 路径列。

- sup_settings(key, value, updated_by, updated_at)
- departments 新增 isc_org_path 保留完整组织层级路径
"""

import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sup_settings",
        sa.Column("key", sa.Text, primary_key=True),
        sa.Column("value", sa.Text, nullable=False, server_default=""),
        sa.Column("updated_by", sa.Text, nullable=False, server_default=""),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.add_column(
        "departments",
        sa.Column("isc_org_path", sa.Text, nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_column("departments", "isc_org_path")
    op.drop_table("sup_settings")
