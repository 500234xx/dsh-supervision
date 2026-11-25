"""departments 增加多公司边界与 ISC 组织字段，解除全局同名部门约束。

- departments 新增: company_id, company_name, isc_org_id, parent_id, sort_no
- 唯一约束从 UNIQUE(name) 改为 UNIQUE(company_id, name)，支持多公司同名「办公室」共存
"""

import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "departments",
        sa.Column("company_id", sa.Text, nullable=False, server_default=""),
    )
    op.add_column(
        "departments",
        sa.Column("company_name", sa.Text, nullable=False, server_default=""),
    )
    op.add_column(
        "departments",
        sa.Column("isc_org_id", sa.Text, nullable=False, server_default=""),
    )
    op.add_column(
        "departments",
        sa.Column("parent_id", sa.Integer, nullable=True),
    )
    op.add_column(
        "departments",
        sa.Column("sort_no", sa.Integer, nullable=False, server_default="0"),
    )
    op.execute("ALTER TABLE departments DROP CONSTRAINT IF EXISTS departments_name_key")
    op.create_unique_constraint(
        "uq_departments_company_name", "departments", ["company_id", "name"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_departments_company_name", "departments", type_="unique")
    op.create_unique_constraint("departments_name_key", "departments", ["name"])
    for col in ("sort_no", "parent_id", "isc_org_id", "company_name", "company_id"):
        op.drop_column("departments", col)
