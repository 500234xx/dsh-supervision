"""0024: 督办 2.0 二期（清衡重塑）数据库演进。

1. sup_mreports 增加乐观并发版本号 version（默认 1）、最后保存人 updated_by、
   最后保存时间 updated_at 及退回原因 reject_reason（全部幂等检查列是否存在）。
2. sup_settings 记录 vocab_seeded = '1' 初始化标记，使管理员清空标准词库后重启服务不再自动回填。
"""

import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if insp.has_table("sup_mreports"):
        mr_cols = {c["name"] for c in insp.get_columns("sup_mreports")}
        if "version" not in mr_cols:
            op.add_column(
                "sup_mreports",
                sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            )
        if "updated_by" not in mr_cols:
            op.add_column(
                "sup_mreports",
                sa.Column("updated_by", sa.Text(), nullable=True),
            )
        if "updated_at" not in mr_cols:
            op.add_column(
                "sup_mreports",
                sa.Column("updated_at", sa.Text(), nullable=True),
            )
        if "reject_reason" not in mr_cols:
            op.add_column(
                "sup_mreports",
                sa.Column("reject_reason", sa.Text(), nullable=True),
            )

    if insp.has_table("sup_settings") and insp.has_table("sup_l1_l2_dict"):
        dict_cnt = bind.execute(sa.text("SELECT COUNT(*) FROM sup_l1_l2_dict")).scalar() or 0
        if dict_cnt > 0:
            set_cols = {c["name"] for c in insp.get_columns("sup_settings")}
            if {"key", "value", "updated_by", "updated_at"} <= set_cols:
                bind.execute(
                    sa.text(
                        "INSERT INTO sup_settings (key, value, updated_by, updated_at)"
                        " VALUES ('vocab_seeded', '1', 'system', CURRENT_TIMESTAMP)"
                        " ON CONFLICT (key) DO NOTHING"
                    )
                )
            elif {"key", "value"} <= set_cols:
                bind.execute(
                    sa.text(
                        "INSERT INTO sup_settings (key, value)"
                        " VALUES ('vocab_seeded', '1')"
                        " ON CONFLICT (key) DO NOTHING"
                    )
                )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if insp.has_table("sup_mreports"):
        mr_cols = {c["name"] for c in insp.get_columns("sup_mreports")}
        for col in ("reject_reason", "updated_at", "updated_by", "version"):
            if col in mr_cols:
                op.drop_column("sup_mreports", col)

    if insp.has_table("sup_settings"):
        bind.execute(sa.text("DELETE FROM sup_settings WHERE key = 'vocab_seeded'"))
