"""0031: 督办 2.3.0 周月报跨部门合并、Word 公文母版识别套打、期次快照回滚与实际完成时间扩展。"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    # 1. sup_mreport_templates: Word 母版文件名、Base64 内容与章节/锚点标记 JSON
    if insp.has_table("sup_mreport_templates"):
        cols = {c["name"] for c in insp.get_columns("sup_mreport_templates")}
        if "docx_filename" not in cols:
            op.add_column("sup_mreport_templates", sa.Column("docx_filename", sa.Text(), nullable=True))
        if "docx_data" not in cols:
            op.add_column("sup_mreport_templates", sa.Column("docx_data", sa.Text(), nullable=True))
        if "markers" not in cols:
            op.add_column("sup_mreport_templates", sa.Column("markers", sa.Text(), nullable=True))

    # 2. sup_mreport_issues: 合并审计状态与退回重编导致的旧总表失效标记
    if insp.has_table("sup_mreport_issues"):
        cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
        if "merged_at" not in cols:
            op.add_column("sup_mreport_issues", sa.Column("merged_at", sa.Text(), nullable=True))
        if "merged_by" not in cols:
            op.add_column("sup_mreport_issues", sa.Column("merged_by", sa.Text(), nullable=True))
        if "merged_stale" not in cols:
            op.add_column(
                "sup_mreport_issues",
                sa.Column("merged_stale", sa.Boolean(), nullable=False, server_default=sa.false()),
            )
        if "merged_stale_reason" not in cols:
            op.add_column("sup_mreport_issues", sa.Column("merged_stale_reason", sa.Text(), nullable=True))

    # 3. sup_mreport_snapshots: 期次关键节点（submit / reject / merge / rollback）全量快照表
    if not insp.has_table("sup_mreport_snapshots"):
        op.create_table(
            "sup_mreport_snapshots",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("issue_id", sa.Integer(), nullable=False),
            sa.Column("snapshot_type", sa.Text(), nullable=False),
            sa.Column("summary", sa.Text(), nullable=False, server_default=""),
            sa.Column("payload", sa.Text(), nullable=False),
            sa.Column("created_by", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.Text(), nullable=False, server_default=""),
        )
        op.create_index(
            "ix_sup_mreport_snapshots_issue_id",
            "sup_mreport_snapshots",
            ["issue_id"],
        )
    else:
        idx_names = {ix.get("name") for ix in insp.get_indexes("sup_mreport_snapshots")}
        if "ix_sup_mreport_snapshots_issue_id" not in idx_names:
            op.create_index(
                "ix_sup_mreport_snapshots_issue_id",
                "sup_mreport_snapshots",
                ["issue_id"],
            )

    # 4. sup_task_depts & sup_reports: 实际完成时间 completed_date
    for tbl_name in ("sup_task_depts", "sup_reports"):
        if insp.has_table(tbl_name):
            cols = {c["name"] for c in insp.get_columns(tbl_name)}
            if "completed_date" not in cols:
                op.add_column(tbl_name, sa.Column("completed_date", sa.Text(), nullable=True))

    # 5. sup_imports: 原始上传分解表 .xlsx Base64（用于合并导出时可选附带源分解表回填 sheet）
    if insp.has_table("sup_imports"):
        cols = {c["name"] for c in insp.get_columns("sup_imports")}
        if "raw_xlsx_b64" not in cols:
            op.add_column("sup_imports", sa.Column("raw_xlsx_b64", sa.Text(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if insp.has_table("sup_imports"):
        cols = {c["name"] for c in insp.get_columns("sup_imports")}
        if "raw_xlsx_b64" in cols:
            op.drop_column("sup_imports", "raw_xlsx_b64")

    for tbl_name in ("sup_reports", "sup_task_depts"):
        if insp.has_table(tbl_name):
            cols = {c["name"] for c in insp.get_columns(tbl_name)}
            if "completed_date" in cols:
                op.drop_column(tbl_name, "completed_date")

    if insp.has_table("sup_mreport_snapshots"):
        idx_names = {ix.get("name") for ix in insp.get_indexes("sup_mreport_snapshots")}
        if "ix_sup_mreport_snapshots_issue_id" in idx_names:
            op.drop_index("ix_sup_mreport_snapshots_issue_id", table_name="sup_mreport_snapshots")
        op.drop_table("sup_mreport_snapshots")

    if insp.has_table("sup_mreport_issues"):
        cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
        for col in ("merged_stale_reason", "merged_stale", "merged_by", "merged_at"):
            if col in cols:
                op.drop_column("sup_mreport_issues", col)

    if insp.has_table("sup_mreport_templates"):
        cols = {c["name"] for c in insp.get_columns("sup_mreport_templates")}
        for col in ("markers", "docx_data", "docx_filename"):
            if col in cols:
                op.drop_column("sup_mreport_templates", col)
