"""0029: 督办 2.1 零组织树强依赖重构 —— 新增督办成员与业务归口配置表 sup_members 并清退旧 ISC 子树锚点配置。"""

from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import op

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if not insp.has_table("sup_members"):
        op.create_table(
            "sup_members",
            sa.Column("username", sa.Text(), primary_key=True),
            sa.Column("display_name", sa.Text(), nullable=False, server_default=""),
            sa.Column("unit_tag", sa.Text(), nullable=False, server_default=""),
            sa.Column("dept_tag", sa.Text(), nullable=False, server_default=""),
            sa.Column("roles", sa.Text(), nullable=False, server_default="[]"),
            sa.Column("updated_by", sa.Text(), nullable=True),
            sa.Column("updated_at", sa.Text(), nullable=True),
        )

    # 将既有部门成员与角色平滑回填至 sup_members，确保升级零丢配置
    dept_map: dict[int, tuple[str, str]] = {}
    if insp.has_table("departments"):
        d_cols = {c["name"] for c in insp.get_columns("departments")}
        cname_expr = "company_name" if "company_name" in d_cols else "'' AS company_name"
        for row in bind.execute(sa.text(f"SELECT id, name, {cname_expr} FROM departments")).mappings():
            dept_map[int(row["id"])] = (
                str(row["name"] or "").strip(),
                str(row["company_name"] or "").strip(),
            )

    by_user: dict[str, dict] = {}

    def _ensure(u: str) -> dict:
        return by_user.setdefault(
            u,
            {"dept_tag": "", "unit_tag": "", "roles": []},
        )

    if insp.has_table("user_departments"):
        for row in bind.execute(sa.text("SELECT username, dept_id FROM user_departments")).mappings():
            un = str(row["username"] or "").strip()
            if not un:
                continue
            rec = _ensure(un)
            d_nm, u_nm = dept_map.get(int(row["dept_id"]), ("", ""))
            if d_nm:
                rec["dept_tag"] = d_nm
            if u_nm:
                rec["unit_tag"] = u_nm
            if "executor" not in rec["roles"]:
                rec["roles"].append("executor")

    if insp.has_table("dept_roles"):
        role_map = {"head": "dept_head", "admin": "dept_admin", "leader": "leader"}
        for row in bind.execute(sa.text("SELECT dept_id, role, username FROM dept_roles")).mappings():
            un = str(row["username"] or "").strip()
            mapped = role_map.get(str(row["role"] or "").strip())
            if not un or not mapped:
                continue
            rec = _ensure(un)
            d_nm, u_nm = dept_map.get(int(row["dept_id"]), ("", ""))
            if d_nm and not rec["dept_tag"]:
                rec["dept_tag"] = d_nm
            if u_nm and not rec["unit_tag"]:
                rec["unit_tag"] = u_nm
            if mapped not in rec["roles"]:
                rec["roles"].append(mapped)

    if insp.has_table("platform_roles"):
        for row in bind.execute(sa.text("SELECT role, username FROM platform_roles")).mappings():
            un = str(row["username"] or "").strip()
            rk = str(row["role"] or "").strip()
            if not un or rk not in ("sup_admin", "inspector", "principal"):
                continue
            rec = _ensure(un)
            if rk not in rec["roles"]:
                rec["roles"].append(rk)

    for un, rec in by_user.items():
        exists = bind.execute(
            sa.text("SELECT 1 FROM sup_members WHERE username = :u"),
            {"u": un},
        ).first()
        if not exists:
            bind.execute(
                sa.text(
                    "INSERT INTO sup_members (username, display_name, unit_tag, dept_tag, roles, updated_by)"
                    " VALUES (:u, '', :ut, :dt, :rs, 'migration_0029')"
                ),
                {
                    "u": un,
                    "ut": rec["unit_tag"],
                    "dt": rec["dept_tag"],
                    "rs": json.dumps(rec["roles"], ensure_ascii=False),
                },
            )

    if insp.has_table("sup_settings"):
        bind.execute(
            sa.text(
                "DELETE FROM sup_settings"
                " WHERE key IN ('scope_org_id', 'scope_org_name', 'scope_org_path')"
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if insp.has_table("sup_members"):
        op.drop_table("sup_members")
