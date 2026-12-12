"""0034: 督办 2.5.0 极简收敛与底座协同融合（14 列标准大表修订/打分/软删回滚、年度直达推进、纯月报 Univer 协同房与封期控制）。"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    # 1. sup_tasks: 任务序号 item_seq、离线年度评分/评语、软删除与回收审计列
    if insp.has_table("sup_tasks"):
        cols = {c["name"] for c in insp.get_columns("sup_tasks")}
        for col_name in ("item_seq", "final_score", "final_score_note", "deleted_at", "deleted_by"):
            if col_name not in cols:
                op.add_column("sup_tasks", sa.Column(col_name, sa.Text(), nullable=True))
        if "soft_deleted" not in cols:
            op.add_column(
                "sup_tasks",
                sa.Column(
                    "soft_deleted",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                ),
            )

    # 2. sup_mreports: 底座 ADR 0010 Univer 协同文档房间 ID、协同版本号与最近台账回写时间
    if insp.has_table("sup_mreports"):
        cols = {c["name"] for c in insp.get_columns("sup_mreports")}
        if "collab_id" not in cols:
            op.add_column("sup_mreports", sa.Column("collab_id", sa.Text(), nullable=True))
        if "collab_rev" not in cols:
            op.add_column(
                "sup_mreports",
                sa.Column("collab_rev", sa.Integer(), nullable=False, server_default="0"),
            )
        if "last_synced_at" not in cols:
            op.add_column("sup_mreports", sa.Column("last_synced_at", sa.Text(), nullable=True))

    # 3. sup_mreport_issues: 当月专责上传 Word 母版、手动封期状态与发起留痕
    if insp.has_table("sup_mreport_issues"):
        cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
        for col_name in (
            "template_docx_b64",
            "template_filename",
            "closed_at",
            "closed_by",
            "initiated_by",
            "initiated_at",
        ):
            if col_name not in cols:
                op.add_column("sup_mreport_issues", sa.Column(col_name, sa.Text(), nullable=True))
        if "closed" not in cols:
            op.add_column(
                "sup_mreport_issues",
                sa.Column(
                    "closed",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                ),
            )

    # 4. sup_ledger_revisions: 14 列标准大表导入修订前全量快照（支持一键回滚）
    if not insp.has_table("sup_ledger_revisions"):
        op.create_table(
            "sup_ledger_revisions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("revision_type", sa.Text(), nullable=False, server_default="excel_sync"),
            sa.Column("filename", sa.Text(), nullable=False, server_default=""),
            sa.Column("summary_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("snapshot_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("created_by", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.Text(), nullable=False, server_default=""),
            sa.Column("rolled_back_at", sa.Text(), nullable=True),
            sa.Column("rolled_back_by", sa.Text(), nullable=True),
        )
        op.create_index(
            "ix_sup_ledger_revisions_created_at",
            "sup_ledger_revisions",
            ["created_at"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if insp.has_table("sup_ledger_revisions"):
        idx_names = {ix.get("name") for ix in insp.get_indexes("sup_ledger_revisions")}
        if "ix_sup_ledger_revisions_created_at" in idx_names:
            op.drop_index("ix_sup_ledger_revisions_created_at", table_name="sup_ledger_revisions")
        op.drop_table("sup_ledger_revisions")

    if insp.has_table("sup_mreport_issues"):
        cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
        for col in (
            "closed",
            "initiated_at",
            "initiated_by",
            "closed_by",
            "closed_at",
            "template_filename",
            "template_docx_b64",
        ):
            if col in cols:
                op.drop_column("sup_mreport_issues", col)

    if insp.has_table("sup_mreports"):
        cols = {c["name"] for c in insp.get_columns("sup_mreports")}
        for col in ("last_synced_at", "collab_rev", "collab_id"):
            if col in cols:
                op.drop_column("sup_mreports", col)

    if insp.has_table("sup_tasks"):
        cols = {c["name"] for c in insp.get_columns("sup_tasks")}
        for col in (
            "soft_deleted",
            "deleted_by",
            "deleted_at",
            "final_score_note",
            "final_score",
            "item_seq",
        ):
            if col in cols:
                op.drop_column("sup_tasks", col)
