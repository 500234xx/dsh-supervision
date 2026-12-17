"""重点工作督办 v2.4.0（Migration 0033）周月报治理模块全量契约单元测试：
1. Alembic 0032 -> 0033 -> 0032 -> 0033 幂等升降级循环（覆盖全部 4 组表/列/索引演进）；
2. P0-1 & P0-2：周月报回写台账 sup_branch_events(mreport_sync) 审计轨迹、完成词与在办状态不一致提醒（mreport_sync_hint & status_mismatch_hints）、配合支线 coop_note 优先带入；
3. P0-3：全公司只读监督视野（sup_members.company_readonly_view 显式开关，严防 principal 越权）与周月报部门主任审签关（pending_head / submit_review / return_draft / approve_signoff 及默认关闭兼容）；
4. P0-4：部门内周月报向经办人一键征集素材（自动发现经办人 -> 回传进展与计划 -> AI 汇编注入 -> 一键采纳入稿递增版本）；
5. P1-1 & P2-1：期次自定义例会实绩统计时间窗（stats_from/stats_to）、截稿倒计时牌与未交部门催办通报词、跨期计划兑现核查、《公司级综合总报告.docx》AI 统稿（Fail-Loud）与双节公文导出及全量写接口同源/权限护栏。
"""

from __future__ import annotations

import datetime
import importlib.util
import io
import json
import os
import sys
import urllib.parse
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import docx
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_LINE_SPACING
from docx.shared import Pt
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.pool import StaticPool

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_DIR = REPO_ROOT / "service"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

os.environ.setdefault("JUPYTERHUB_API_URL", "http://hub:8081/hub/api")
os.environ.setdefault("DSH_PUBLIC_ORIGIN", "https://localhost:8443")
os.environ.setdefault("DSH_SUPERVISION_API_TOKEN", "unit-test-token")
os.environ.setdefault("DSH_PLATFORM_SECRET", "unit-test-secret")
os.environ.setdefault("DSH_PLATFORM_INTERNAL_URL", "http://127.0.0.1:59999")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DSH_SUPERVISION_SCHEDULER", "0")

from app import (  # noqa: E402
    ai_assist,
    auth_org,
    categories,
    cockpit,
    llm,
    main,
    mreport_merge,
    mreports,
    reports,
    tasks_flow,
)


def _load_migration_module(prefix: str, mod_alias: str):
    versions_dir = SERVICE_DIR / "alembic" / "versions"
    matches = sorted(versions_dir.glob(f"{prefix}_*.py"))
    assert matches, f"缺少 Alembic {prefix} 迁移脚本"
    spec = importlib.util.spec_from_file_location(mod_alias, matches[0])
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_v32_engine(*, run_0032: bool = True):
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(eng, "connect")
    def _reg_funcs(dbapi_conn, _rec):
        dbapi_conn.create_function("now", 0, lambda: "2026-12-08T10:00:00+08:00")

    mig_0031 = _load_migration_module("0031", "mig_0031_for_v33")
    mig_0032 = _load_migration_module("0032", "mig_0032_for_v33")
    mig_0033 = _load_migration_module("0033", "mig_0033_for_v33")
    assert mig_0031.revision == "0031"
    assert mig_0031.down_revision == "0030"
    assert mig_0032.revision == "0032"
    assert mig_0032.down_revision == "0031"
    assert mig_0033.revision == "0033"
    assert mig_0033.down_revision == "0032"

    with eng.begin() as conn:
        conn.connection.executescript(
            """
            CREATE TABLE departments (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                enabled BOOLEAN DEFAULT 1,
                company_id TEXT DEFAULT '',
                company_name TEXT DEFAULT '',
                isc_org_id TEXT DEFAULT '',
                isc_org_path TEXT DEFAULT '',
                parent_id INTEGER,
                sort_no INTEGER DEFAULT 1
            );
            CREATE TABLE dept_roles (
                dept_id INTEGER,
                role TEXT,
                username TEXT,
                PRIMARY KEY (dept_id, role)
            );
            CREATE TABLE user_departments (username TEXT PRIMARY KEY, dept_id INTEGER);
            CREATE TABLE platform_roles (role TEXT, username TEXT);
            CREATE TABLE sup_members (
                username TEXT PRIMARY KEY,
                display_name TEXT DEFAULT '',
                unit_tag TEXT DEFAULT '',
                dept_tag TEXT DEFAULT '',
                roles TEXT DEFAULT '[]',
                updated_by TEXT DEFAULT '',
                updated_at TEXT DEFAULT ''
            );
            CREATE TABLE sup_settings (key TEXT PRIMARY KEY, value TEXT, updated_by TEXT, updated_at TEXT);
            CREATE TABLE sup_categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                code TEXT NOT NULL,
                builtin BOOLEAN DEFAULT 0,
                sort_no INTEGER DEFAULT 100,
                in_cockpit_chart BOOLEAN DEFAULT 1,
                cockpit_collapse BOOLEAN DEFAULT 0,
                enabled BOOLEAN DEFAULT 1,
                config TEXT NOT NULL DEFAULT '{}',
                created_at TEXT DEFAULT ''
            );
            CREATE TABLE sup_l1_l2_dict (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                l1_name TEXT NOT NULL,
                l2_name TEXT NOT NULL,
                l3_name TEXT NOT NULL DEFAULT '',
                sort_no INTEGER DEFAULT 100,
                enabled BOOLEAN DEFAULT 1,
                created_by TEXT DEFAULT 'system',
                updated_at TEXT DEFAULT '2026-12-08',
                created_at TEXT DEFAULT '2026-12-08',
                UNIQUE (l1_name, l2_name, l3_name)
            );
            CREATE TABLE sup_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_id INTEGER NOT NULL,
                seq INTEGER NOT NULL DEFAULT 1,
                seq_no INTEGER NOT NULL DEFAULT 1,
                code TEXT NOT NULL UNIQUE,
                assign_date TEXT DEFAULT '',
                title TEXT NOT NULL,
                l1_name TEXT DEFAULT '',
                l2_name TEXT DEFAULT '',
                l3_name TEXT DEFAULT '',
                classify TEXT DEFAULT '[]',
                extra TEXT DEFAULT '{}',
                dept_id INTEGER,
                dept_admin TEXT,
                dept_head TEXT,
                lead_leader TEXT,
                issue_leader TEXT,
                issue_leaders TEXT DEFAULT '[]',
                lead_eq_issue BOOLEAN DEFAULT 0,
                principal TEXT,
                executor TEXT,
                accept_criteria TEXT DEFAULT '',
                feedback_freq TEXT DEFAULT 'weekly',
                deadline TEXT DEFAULT '',
                progress TEXT DEFAULT '',
                progress_pct REAL,
                coop_progress_pct REAL,
                overdue_resp_depts TEXT DEFAULT '[]',
                coop_lag_depts TEXT DEFAULT '[]',
                status TEXT DEFAULT '推进中',
                stage TEXT DEFAULT 'active',
                score TEXT,
                included BOOLEAN DEFAULT 1,
                remark TEXT DEFAULT '',
                created_by TEXT DEFAULT 'yikedeng',
                created_at TEXT DEFAULT '2026-12-08T09:00:00+08:00',
                activated_at TEXT,
                archived_at TEXT
            );
            CREATE TABLE sup_task_depts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                kind TEXT NOT NULL DEFAULT 'resp',
                dept_admin TEXT,
                supervisor_head TEXT,
                dept_head TEXT,
                lead_leader TEXT,
                lead_leaders TEXT DEFAULT '[]',
                executor TEXT,
                standard TEXT DEFAULT '',
                accept_criteria TEXT DEFAULT '',
                deadline TEXT DEFAULT '',
                freq TEXT DEFAULT 'weekly',
                feedback_freq TEXT DEFAULT 'weekly',
                progress_pct REAL,
                progress_note TEXT DEFAULT '',
                report_status TEXT DEFAULT '推进中',
                status TEXT DEFAULT 'active',
                line_status TEXT DEFAULT 'active',
                score TEXT,
                assigned_at TEXT,
                plan_submitted_at TEXT,
                acked_at TEXT,
                acked_by TEXT
            );
            CREATE TABLE sup_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                period_kind TEXT DEFAULT 'weekly',
                period_start TEXT DEFAULT '2026-11-01',
                period_end TEXT DEFAULT '2026-11-30',
                status TEXT DEFAULT 'open',
                late BOOLEAN DEFAULT 0,
                report_status TEXT DEFAULT '',
                progress_note TEXT DEFAULT '',
                progress_pct REAL,
                delay_note TEXT DEFAULT '',
                offline_reported BOOLEAN DEFAULT 0,
                no_progress BOOLEAN DEFAULT 0,
                submitted_by TEXT,
                submitted_at TEXT,
                created_at TEXT DEFAULT '2026-12-08T09:00:00+08:00'
            );
            CREATE TABLE sup_imports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_id INTEGER NOT NULL,
                filename TEXT NOT NULL,
                text TEXT DEFAULT '',
                normalized TEXT DEFAULT '{}',
                candidates TEXT DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'pending',
                created_by TEXT NOT NULL,
                created_at TEXT DEFAULT '2026-12-08T09:00:00+08:00'
            );
            CREATE TABLE sup_mreport_templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dept_id INTEGER,
                name TEXT NOT NULL,
                period_type TEXT NOT NULL DEFAULT 'monthly',
                config TEXT NOT NULL DEFAULT '{}',
                sections TEXT DEFAULT '[]',
                enabled BOOLEAN DEFAULT 1,
                created_by TEXT DEFAULT 'system',
                created_at TEXT DEFAULT '2026-12-08T09:00:00+08:00',
                updated_at TEXT DEFAULT '2026-12-08T09:00:00+08:00'
            );
            CREATE TABLE sup_mreport_issues (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                period_type TEXT NOT NULL DEFAULT 'monthly',
                month TEXT NOT NULL,
                template_id INTEGER,
                opened_by TEXT DEFAULT 'system',
                created_at TEXT DEFAULT '2026-12-08T09:00:00+08:00',
                UNIQUE (period_type, month)
            );
            CREATE TABLE sup_mreports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                issue_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                sections TEXT DEFAULT '{}',
                tables TEXT DEFAULT '[]',
                tasks_snapshot TEXT DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'draft',
                submitted_by TEXT,
                submitted_at TEXT,
                approved_by TEXT,
                approved_at TEXT,
                urged_at TEXT,
                locked_by TEXT,
                locked_at TEXT,
                version INTEGER NOT NULL DEFAULT 1,
                updated_by TEXT DEFAULT '',
                updated_at TEXT DEFAULT '2026-12-08T09:00:00+08:00',
                reject_reason TEXT,
                created_at TEXT DEFAULT '2026-12-08T09:00:00+08:00'
            );

            INSERT INTO departments (id, name, enabled, sort_no) VALUES
                (10, '技术发展部', 1, 1),
                (20, '通信运维中心', 1, 2),
                (30, '安全监察部', 1, 3);

            INSERT INTO dept_roles (dept_id, role, username) VALUES
                (10, 'head', 'zhangxing'), (10, 'admin', 'huluona'), (10, 'leader', 'daicheng'),
                (20, 'head', 'wangjizhe'), (20, 'admin', 'wulinxia'), (20, 'leader', 'xielujiang'),
                (30, 'head', 'sec_head'), (30, 'admin', 'sec_admin'), (30, 'leader', 'daicheng');

            INSERT INTO user_departments (username, dept_id) VALUES
                ('denglingli', 10), ('zhangxing', 10), ('huluona', 10),
                ('chenlu', 20), ('wangjizhe', 20), ('wulinxia', 20),
                ('sec_exec', 30), ('sec_head', 30), ('sec_admin', 30),
                ('yikedeng', 10), ('ro_observer', 10);

            INSERT INTO platform_roles (role, username) VALUES
                ('principal', 'zhangjinming'),
                ('inspector', 'yikedeng'),
                ('sup_admin', 'dengjunlin');
            """
        )
        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            mig_0031.upgrade()
            mig_0032.upgrade()
            if run_0032:
                mig_0033.upgrade()

    with patch.object(categories, "engine", eng):
        categories._seed_presets()
    return eng


def _patch_v32_env(eng, *, fixed_date: datetime.date = datetime.date(2026, 11, 20)):
    fake_users = {
        u: True
        for u in (
            "zhangjinming",
            "ro_observer",
            "daicheng",
            "xielujiang",
            "yikedeng",
            "dengjunlin",
            "zhangxing",
            "huluona",
            "denglingli",
            "wangjizhe",
            "wulinxia",
            "chenlu",
            "sec_head",
            "sec_admin",
            "sec_exec",
            "outsider_u",
        )
    }
    fake_names = {
        "zhangjinming": "张负责人",
        "ro_observer": "王监督员",
        "daicheng": "戴分管",
        "xielujiang": "谢分管",
        "yikedeng": "易专责",
        "dengjunlin": "邓管理员",
        "zhangxing": "张主任",
        "huluona": "胡综合员",
        "denglingli": "邓经办",
        "wangjizhe": "王主任",
        "wulinxia": "吴综合员",
        "chenlu": "陈经办",
        "sec_head": "安监主任",
        "sec_admin": "安监综合员",
        "sec_exec": "安监经办",
        "outsider_u": "外部账号",
    }
    fixed_iso = f"{fixed_date.isoformat()}T10:00:00+08:00"

    st = ExitStack()
    for mod_name, mod_obj in list(sys.modules.items()):
        if (mod_name == "app" or mod_name.startswith("app.")) and mod_obj is not None:
            if hasattr(mod_obj, "engine"):
                st.enter_context(patch.object(mod_obj, "engine", eng))
            if hasattr(mod_obj, "today_cn"):
                st.enter_context(patch.object(mod_obj, "today_cn", return_value=fixed_date))
            if hasattr(mod_obj, "_now_iso"):
                st.enter_context(patch.object(mod_obj, "_now_iso", return_value=fixed_iso))

    st.enter_context(patch.object(auth_org, "IS_MANAGED_APP", False))
    st.enter_context(patch.object(auth_org, "_is_admin", return_value=False))
    st.enter_context(patch.object(auth_org, "_platform_directory", return_value=None))
    st.enter_context(patch.object(auth_org, "_users_directory", return_value=fake_users))
    st.enter_context(
        patch.object(
            auth_org,
            "_user_for_token",
            side_effect=lambda tok: "yikedeng" if tok == "inst-tok-yikedeng" else None,
        )
    )
    for mod_obj in (auth_org, tasks_flow, cockpit, mreports, reports, ai_assist):
        if hasattr(mod_obj, "_real_names_map"):
            st.enter_context(patch.object(mod_obj, "_real_names_map", return_value=fake_names))
    st.enter_context(patch.object(reports, "_run_qc_jobs_async", lambda *_a, **_kw: None))
    return st


def _browser_headers(username: str, *, origin_override: str | None = None) -> dict[str, str]:
    pub_origin = auth_org.PUBLIC_ORIGIN or "https://localhost:8443"
    eff_origin = origin_override if origin_override is not None else pub_origin
    token = auth_org.signer.dumps({"u": username})
    return {
        "Origin": eff_origin,
        "Referer": f"{eff_origin}/user/{username}/",
        "Cookie": f"{auth_org.SESSION_COOKIE}={token}",
    }


def test_v32_alembic_0031_to_0032_idempotent_upgrade_and_downgrade_cycle():
    eng = _make_v32_engine(run_0032=False)
    mig_0032 = _load_migration_module("0033", "mig_0033_cycle")

    with eng.begin() as conn:
        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            mig_0032.upgrade()
            # 二次执行验证完全幂等
            mig_0032.upgrade()

        insp = sa.inspect(conn)
        assert "company_readonly_view" in {c["name"] for c in insp.get_columns("sup_members")}
        td_cols = {c["name"] for c in insp.get_columns("sup_task_depts")}
        for col in ("coop_note", "coop_note_by", "coop_note_at", "milestones", "saved_draft", "mreport_sync_hint"):
            assert col in td_cols
        iss_cols = {c["name"] for c in insp.get_columns("sup_mreport_issues")}
        for col in ("submit_deadline", "stats_from", "stats_to", "master_sections"):
            assert col in iss_cols
        assert insp.has_table("sup_mreport_inputs")
        idx_names = {ix["name"] for ix in insp.get_indexes("sup_mreport_inputs")}
        assert "ix_sup_mreport_inputs_mreport_id" in idx_names
        assert "ix_sup_mreport_inputs_assignee" in idx_names

        # 执行 downgrade 回退至 0031，再重新 upgrade 至 0032
        with Operations.context(ctx):
            mig_0032.downgrade()
            mig_0032.downgrade()

        insp_down = sa.inspect(conn)
        assert not insp_down.has_table("sup_mreport_inputs")
        assert "company_readonly_view" not in {c["name"] for c in insp_down.get_columns("sup_members")}
        assert "mreport_sync_hint" not in {c["name"] for c in insp_down.get_columns("sup_task_depts")}
        assert "master_sections" not in {c["name"] for c in insp_down.get_columns("sup_mreport_issues")}

        with Operations.context(ctx):
            mig_0032.upgrade()
        assert sa.inspect(conn).has_table("sup_mreport_inputs")


def test_v32_p0_1_mreport_sync_audit_hint_and_coop_note_seeding():
    eng = _make_v32_engine()
    with eng.begin() as conn:
        cat_id = int(conn.execute(text("SELECT id FROM sup_categories ORDER BY id LIMIT 1")).scalar())
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, assign_date, title, l1_name, l2_name, stage, status)"
                " VALUES (101, :cid, 1, 1, 'GTESTV320101', '2026-11-02', '建设智能巡检数据底座', '数字化转型', '平台建设', 'active', '推进中')"
            ),
            {"cid": cat_id},
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id, kind, executor, line_status, progress_pct, progress_note, coop_note)"
                " VALUES"
                " (101, 10, 'resp', 'denglingli', 'active', 45, '完成架构设计', NULL),"
                " (101, 20, 'coop', 'chenlu', 'coop_acked', NULL, '旧配合记录', '已完成通信链路参数核对与联调')"
            )
        )

    with _patch_v32_env(eng), TestClient(main.app) as client:
        with eng.begin() as conn:
            mreports.ensure_period_mreports(conn, "monthly", "2026-11", actor="yikedeng")
        # 1) v2.5.0：月报彻底取消配合附表，全部附表均为 role_kind='resp'（配合部门 20 仅配合则无附表行）
        r_list_20 = client.get(
            "/api/supervision/mreports?period_type=monthly&period=2026-11",
            headers=_browser_headers("wulinxia"),
        )
        assert r_list_20.status_code == 200
        rep_20_id = next(x["id"] for x in r_list_20.json()["items"] if x["dept_id"] == 20)
        r_det_20 = client.get(
            f"/api/supervision/mreports/{rep_20_id}",
            headers=_browser_headers("wulinxia"),
        )
        assert r_det_20.status_code == 200
        assert all(tb["role_kind"] == "resp" for tb in r_det_20.json()["tables"])
        assert sum(len(tb["rows"]) for tb in r_det_20.json()["tables"]) == 0

        # 2) 主办部门 10 在月报中填写含有“已完成”字样的进展，但台账进度仍为 45% 且在办
        rep_10_id = next(
            x["id"]
            for x in client.get(
                "/api/supervision/mreports?period_type=monthly&period=2026-11",
                headers=_browser_headers("huluona"),
            ).json()["items"]
            if x["dept_id"] == 10
        )
        det_10 = client.get(
            f"/api/supervision/mreports/{rep_10_id}",
            headers=_browser_headers("huluona"),
        ).json()
        tables_10 = det_10["tables"]
        t10_idx = next(i for i, tb in enumerate(tables_10) if tb["rows"])
        tables_10[t10_idx]["rows"][0]["col5"] = "已完成全部功能研发与上线验收"

        r_save = client.put(
            f"/api/supervision/mreports/{rep_10_id}",
            headers=_browser_headers("huluona"),
            json={"sections": det_10["sections"], "tables": tables_10},
        )
        assert r_save.status_code == 200

        r_sub = client.post(
            f"/api/supervision/mreports/{rep_10_id}/submit",
            headers=_browser_headers("huluona"),
            json={"action": "submit"},
        )
        assert r_sub.status_code == 200
        sub_data = r_sub.json()
        assert sub_data["status"] == "submitted"
        assert sub_data["synced_count"] == 1
        assert len(sub_data["status_mismatch_hints"]) == 1
        hint = sub_data["status_mismatch_hints"][0]
        assert hint["task_id"] == 101
        assert hint["suggest_done"] is True

        # 验证数据库已写入 sup_branch_events(mreport_sync) 留痕与 sup_task_depts.mreport_sync_hint
        with eng.connect() as conn:
            ev = conn.execute(
                text("SELECT action, actor, comment FROM sup_branch_events WHERE task_id = 101 AND from_dept_id = 10")
            ).mappings().first()
            assert ev is not None
            assert ev["action"] == "mreport_sync"
            assert ev["actor"] == "huluona"
            assert "已完成全部功能研发与上线验收" in ev["comment"]

            td_row = conn.execute(
                text("SELECT progress_note, mreport_sync_hint FROM sup_task_depts WHERE task_id = 101 AND dept_id = 10")
            ).mappings().first()
            assert td_row["progress_note"] == "已完成全部功能研发与上线验收"
            saved_hint = json.loads(td_row["mreport_sync_hint"])
            assert saved_hint["suggest_done"] is True

        # 3) 督办专责执行合并同样返回 status_mismatch_hints，且不重复刷同一文本的 mreport_sync 事件
        r_merge = client.post(
            "/api/supervision/mreport/merge",
            headers=_browser_headers("yikedeng"),
            json={"period_type": "monthly", "period": "2026-11"},
        )
        assert r_merge.status_code == 200
        assert len(r_merge.json()["status_mismatch_hints"]) == 1
        with eng.connect() as conn:
            ev_cnt = conn.execute(
                text("SELECT COUNT(*) FROM sup_branch_events WHERE task_id = 101 AND action = 'mreport_sync'")
            ).scalar()
            assert ev_cnt == 1


def test_v32_p0_3_company_readonly_view_and_head_signoff_workflow():
    eng = _make_v32_engine()
    with eng.begin() as conn:
        # zhangjinming 拥有 platform_roles.principal 但未开启 company_readonly_view
        conn.execute(
            text(
                "INSERT INTO sup_members (username, display_name, company_readonly_view)"
                " VALUES ('zhangjinming', '张负责人', 0), ('ro_observer', '王监督员', 1)"
            )
        )

    with _patch_v32_env(eng), TestClient(main.app) as client:
        with eng.begin() as conn:
            mreports.ensure_period_mreports(conn, "monthly", "2026-11", actor="yikedeng")
        # 1) principal 未开 company_readonly_view 时，即使传 scope=company 也绝不可解锁全公司报告
        r_prin = client.get(
            "/api/supervision/mreports?period_type=monthly&period=2026-11&scope=company",
            headers=_browser_headers("zhangjinming"),
        )
        assert r_prin.status_code == 200
        assert r_prin.json()["items"] == []

        # 2) ro_observer 显式开启 company_readonly_view：默认仅见本部门(10)，传 scope=company 解锁全公司只读视野
        r_ro_default = client.get(
            "/api/supervision/mreports?period_type=monthly&period=2026-11",
            headers=_browser_headers("ro_observer"),
        )
        assert [x["dept_id"] for x in r_ro_default.json()["items"]] == [10]

        r_ro_company = client.get(
            "/api/supervision/mreports?period_type=monthly&period=2026-11&scope=company",
            headers=_browser_headers("ro_observer"),
        )
        assert r_ro_company.status_code == 200
        ro_data = r_ro_company.json()
        assert ro_data["readonly_supervision"] is True
        assert {x["dept_id"] for x in ro_data["items"]} == {10, 20, 30}
        item_20 = next(x for x in ro_data["items"] if x["dept_id"] == 20)
        assert item_20["can_edit"] is False

        # 只读监督员可查看与导出非本部门(20)详情，但 PUT 保存硬拦截 403
        assert client.get(
            f"/api/supervision/mreports/{item_20['id']}",
            headers=_browser_headers("ro_observer"),
        ).status_code == 200
        assert client.get(
            f"/api/supervision/mreports/{item_20['id']}/export",
            headers=_browser_headers("ro_observer"),
        ).status_code == 200
        assert client.put(
            f"/api/supervision/mreports/{item_20['id']}",
            headers=_browser_headers("ro_observer"),
            json={"sections": {}, "tables": []},
        ).status_code == 403

        # 3) 开启全局 mreport_require_head_signoff=true 后，综合员 submit 自动进入 pending_head
        with eng.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO sup_settings (key, value, updated_by, updated_at)"
                    " VALUES ('mreport_require_head_signoff', 'true', 'dengjunlin', '2026-11-20')"
                )
            )
        rep_10_id = next(x["id"] for x in ro_data["items"] if x["dept_id"] == 10)
        r_route_head = client.post(
            f"/api/supervision/mreports/{rep_10_id}/submit",
            headers=_browser_headers("huluona"),
            json={"action": "submit"},
        )
        assert r_route_head.status_code == 200
        assert r_route_head.json()["status"] == "pending_head"
        assert r_route_head.json()["routed_to_head"] is True

        # pending_head 状态下综合员不可直改(409)，也不可越权签发(403)
        assert client.put(
            f"/api/supervision/mreports/{rep_10_id}",
            headers=_browser_headers("huluona"),
            json={"sections": {}, "tables": []},
        ).status_code == 409
        assert client.post(
            f"/api/supervision/mreports/{rep_10_id}/submit",
            headers=_browser_headers("huluona"),
            json={"action": "approve_signoff"},
        ).status_code == 403

        # 部门主任 return_draft 必须填原因，退回后回到 editing 且绝不污染 merged_stale
        assert client.post(
            f"/api/supervision/mreports/{rep_10_id}/submit",
            headers=_browser_headers("zhangxing"),
            json={"action": "return_draft", "reason": ""},
        ).status_code == 400
        r_ret = client.post(
            f"/api/supervision/mreports/{rep_10_id}/submit",
            headers=_browser_headers("zhangxing"),
            json={"action": "return_draft", "reason": "请补充量化投运指标"},
        )
        assert r_ret.status_code == 200
        assert r_ret.json()["status"] == "editing"

        # 综合员修改后显式 submit_review -> 部门主任 approve_signoff -> submitted
        r_sr = client.post(
            f"/api/supervision/mreports/{rep_10_id}/submit",
            headers=_browser_headers("huluona"),
            json={"action": "submit_review"},
        )
        assert r_sr.status_code == 200
        assert r_sr.json()["status"] == "pending_head"

        r_app = client.post(
            f"/api/supervision/mreports/{rep_10_id}/submit",
            headers=_browser_headers("zhangxing"),
            json={"action": "approve_signoff"},
        )
        assert r_app.status_code == 200
        assert r_app.json()["status"] == "submitted"
        det_after = client.get(
            f"/api/supervision/mreports/{rep_10_id}",
            headers=_browser_headers("zhangxing"),
        ).json()
        assert det_after["approved_by"] == "zhangxing"


def test_v32_p0_4_executor_material_collection_and_ai_draft_integration():
    eng = _make_v32_engine()
    with eng.begin() as conn:
        cat_id = int(conn.execute(text("SELECT id FROM sup_categories ORDER BY id LIMIT 1")).scalar())
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, assign_date, title, l1_name, l2_name, stage, status)"
                " VALUES (201, :cid, 2, 2, 'GTESTV320201', '2026-11-03', '建设自动化调度态势感知模块', '电网数字化', '调度协同', 'active', '推进中')"
            ),
            {"cid": cat_id},
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id, kind, executor, line_status, progress_pct, progress_note)"
                " VALUES (201, 10, 'resp', 'denglingli', 'active', 60, '初版原型研发')"
            )
        )

    captured_prompts: list[str] = []

    def _fake_gateway(sys_p: str, user_p: str, *, expect_type=dict):
        captured_prompts.append(user_p)
        return {
            "上月工作开展情况": "自动化调度态势感知模块已完成核心算法压测。",
            "本月工作计划": "1.调度协同方面\n（1）推进全网联调试运行。",
            "工作提醒": "无。",
            "存在问题及建议": "无。",
        }

    with _patch_v32_env(eng), TestClient(main.app) as client:
        with eng.begin() as conn:
            mreports.ensure_period_mreports(conn, "monthly", "2026-11", actor="yikedeng")
        rep_10_id = next(
            x["id"]
            for x in client.get(
                "/api/supervision/mreports?period_type=monthly&period=2026-11",
                headers=_browser_headers("huluona"),
            ).json()["items"]
            if x["dept_id"] == 10
        )

        # 普通经办人不可发起征集（403）
        assert client.post(
            f"/api/supervision/mreports/{rep_10_id}/inputs/request",
            headers=_browser_headers("denglingli"),
            json={},
        ).status_code == 403

        # 部门综合员一键发起征集：自动发现经办人 denglingli 并预填任务清单
        r_req = client.post(
            f"/api/supervision/mreports/{rep_10_id}/inputs/request",
            headers=_browser_headers("huluona"),
            json={},
        )
        assert r_req.status_code == 200
        req_data = r_req.json()
        assert req_data["requested_count"] == 1
        assert req_data["inputs"][0]["assignee"] == "denglingli"
        assert req_data["inputs"][0]["status"] == "pending"
        assert req_data["inputs"][0]["task_updates"][0]["task_id"] == 201

        # 经办人不可冒充他人回传（403），本人回传进展与下期计划成功（200）
        assert client.post(
            f"/api/supervision/mreports/{rep_10_id}/inputs/submit",
            headers=_browser_headers("denglingli"),
            json={"assignee": "chenlu", "task_updates": [], "next_plan_note": "越权"},
        ).status_code == 403

        r_sub_in = client.post(
            f"/api/supervision/mreports/{rep_10_id}/inputs/submit",
            headers=_browser_headers("denglingli"),
            json={
                "task_updates": [{"task_id": 201, "progress_note": "已完成核心算法压测与接口联调（75%）"}],
                "next_plan_note": "12月中旬完成试点单位割接上线",
            },
        )
        assert r_sub_in.status_code == 200
        assert r_sub_in.json()["input"]["status"] == "submitted"

        # AI 自动汇编直接注入已回传的经办人素材（且绝不传 max_tokens/reasoning_effort）
        with patch.object(ai_assist, "call_gateway_json", side_effect=_fake_gateway):
            r_ai = client.post(
                f"/api/supervision/mreports/{rep_10_id}/ai-draft",
                headers=_browser_headers("huluona"),
                json={"preview_only": True},
            )
            assert r_ai.status_code == 200
        assert captured_prompts
        prompt_obj = json.loads(captured_prompts[0])
        assert "collected_executor_inputs" in prompt_obj
        assert "已完成核心算法压测与接口联调（75%）" in json.dumps(prompt_obj, ensure_ascii=False)

        # 综合员一键采纳素材入稿：更新附表 col5、追加【姓名】计划并递增版本
        ver_before = client.get(
            f"/api/supervision/mreports/{rep_10_id}",
            headers=_browser_headers("huluona"),
        ).json()["version"]
        r_adopt = client.post(
            f"/api/supervision/mreports/{rep_10_id}/inputs/adopt",
            headers=_browser_headers("huluona"),
            json={"append_next_plan": True},
        )
        assert r_adopt.status_code == 200
        adopt_data = r_adopt.json()
        assert adopt_data["adopted_count"] == 1
        assert adopt_data["updated_rows_count"] == 1
        assert adopt_data["version"] == ver_before + 1
        adopted_rows = [r for tb in adopt_data["tables"] for r in (tb.get("rows") or [])]
        assert adopted_rows[0]["col5"] == "已完成核心算法压测与接口联调（75%）"
        assert "【邓经办】12月中旬完成试点单位割接上线" in adopt_data["sections"]["本月工作计划"]
        assert adopt_data["summary"]["adopted"] == 1


def test_v32_p1_1_and_p2_1_period_window_deadline_fulfillment_and_master_docx():
    eng = _make_v32_engine()
    with eng.begin() as conn:
        cat_id = int(conn.execute(text("SELECT id FROM sup_categories ORDER BY id LIMIT 1")).scalar())
        # 任务 301：10月25日归档（在自定义例会统计窗 2026-10-21 ~ 2026-11-20 内，默认 11 月自然月不含）
        # 任务 302：11月05日交办在办（在窗口内）
        # 任务 303：11月26日交办（晚于统计止日 2026-11-20，应排除在 11 月例会统计窗外）
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, assign_date, title, l1_name, l2_name, stage, status, archived_at)"
                " VALUES"
                " (301, :cid, 11, 11, 'GTESTV320301', '2026-10-08', '完成核心机房双路电源改造', '基础设施', '机房治理', 'archived', '已完成', '2026-10-25T16:00:00+08:00'),"
                " (302, :cid, 12, 12, 'GTESTV320302', '2026-11-05', '推进边缘网关安全加固专项治理', '网络安全', '终端防护', 'active', '推进中', NULL),"
                " (303, :cid, 13, 13, 'GTESTV320303', '2026-11-26', '开展年末应急演练复盘评估', '应急管理', '演练复盘', 'active', '推进中', NULL)"
            ),
            {"cid": cat_id},
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id, kind, executor, line_status, progress_pct, progress_note)"
                " VALUES"
                " (301, 10, 'resp', 'denglingli', 'archived', 100, '已竣工投运'),"
                " (302, 10, 'resp', 'denglingli', 'active', 80, '已完成全量网关固件升级与安全基线核查'),"
                " (303, 10, 'resp', 'denglingli', 'active', 10, '刚立项'),"
                " (302, 20, 'resp', 'chenlu', 'active', 30, '待排期')"
            )
        )

    assert mreport_merge.compute_previous_period_key("monthly", "2026-01") == "2025-12"
    assert mreport_merge.compute_previous_period_key("weekly", "2026-W10") == "2026-W09"

    with _patch_v32_env(eng, fixed_date=datetime.date(2026, 11, 20)), TestClient(main.app) as client:
        # 0) 写接口同源 CSRF / 非浏览器会话 / 非专责角色硬拦截 403
        assert client.put(
            "/api/supervision/mreport/period-config",
            headers={"Authorization": "token inst-tok-yikedeng"},
            json={"period_type": "monthly", "period": "2026-11", "stats_from": "2026-10-21"},
        ).status_code == 403
        assert client.put(
            "/api/supervision/mreport/period-config",
            headers=_browser_headers("yikedeng", origin_override="https://evil.example"),
            json={"period_type": "monthly", "period": "2026-11", "stats_from": "2026-10-21"},
        ).status_code == 403
        assert client.put(
            "/api/supervision/mreport/period-config",
            headers=_browser_headers("huluona"),
            json={"period_type": "monthly", "period": "2026-11", "stats_from": "2026-10-21"},
        ).status_code == 403

        # 1) 校验起止日期反转返回 400，合法保存期次统计窗口与截稿时间返回 200
        assert client.put(
            "/api/supervision/mreport/period-config",
            headers=_browser_headers("yikedeng"),
            json={
                "period_type": "monthly",
                "period": "2026-11",
                "stats_from": "2026-11-25",
                "stats_to": "2026-11-20",
            },
        ).status_code == 400

        r_cfg = client.put(
            "/api/supervision/mreport/period-config",
            headers=_browser_headers("yikedeng"),
            json={
                "period_type": "monthly",
                "period": "2026-11",
                "stats_from": "2026-10-21",
                "stats_to": "2026-11-20",
                "submit_deadline": "2099-12-31T18:00",
            },
        )
        assert r_cfg.status_code == 200
        cfg_data = r_cfg.json()
        assert cfg_data["stats_from"] == "2026-10-21"
        assert cfg_data["stats_to"] == "2026-11-20"
        assert cfg_data["countdown_hours"] > 0
        assert cfg_data["is_past_deadline"] is False

        # 验证 11 月列表应用 [2026-10-21, 2026-11-20] 窗口后：部门 10 包含 301 与 302（共 2 项），排除 11-26 新建的 303，且生成标准催办通报词
        r_list = client.get(
            "/api/supervision/mreports?period_type=monthly&period=2026-11",
            headers=_browser_headers("yikedeng"),
        )
        assert r_list.status_code == 200
        list_data = r_list.json()
        item_10 = next(x for x in list_data["items"] if x["dept_id"] == 10)
        assert item_10["task_count"] == 2
        assert "技术发展部" in list_data["unsubmitted_urge_text"]
        assert "通信运维中心" in list_data["unsubmitted_urge_text"]

        # 2) 构造上一期（2026-10）部门 10 已提交的工作计划，并在本期（2026-11）提交兑现其中第 1 条
        with eng.begin() as conn:
            mreports.ensure_period_mreports(conn, "monthly", "2026-10", actor="yikedeng")
        r_oct = client.get(
            "/api/supervision/mreports?period_type=monthly&period=2026-10",
            headers=_browser_headers("huluona"),
        ).json()
        oct_10_id = next(x["id"] for x in r_oct["items"] if x["dept_id"] == 10)
        oct_det = client.get(
            f"/api/supervision/mreports/{oct_10_id}",
            headers=_browser_headers("huluona"),
        ).json()
        oct_secs = dict(oct_det["sections"])
        oct_secs["本月工作计划"] = (
            "1.网络安全方面\n"
            "（1）全面完成边缘网关安全加固与固件升级。\n"
            "（2）启动跨省灾备演练方案编制与评审。"
        )
        assert client.put(
            f"/api/supervision/mreports/{oct_10_id}",
            headers=_browser_headers("huluona"),
            json={"sections": oct_secs, "tables": oct_det["tables"]},
        ).status_code == 200
        assert client.post(
            f"/api/supervision/mreports/{oct_10_id}/submit",
            headers=_browser_headers("huluona"),
            json={"action": "submit"},
        ).status_code == 200

        # 本期（2026-11）部门 10 提交报告（含边缘网关安全加固进展，不含跨省灾备演练）
        nov_10_id = item_10["id"]
        nov_det = client.get(
            f"/api/supervision/mreports/{nov_10_id}",
            headers=_browser_headers("huluona"),
        ).json()
        nov_secs = dict(nov_det["sections"])
        nov_secs["上月工作开展情况"] = "已完成边缘网关安全加固与全量固件升级。"
        assert client.put(
            f"/api/supervision/mreports/{nov_10_id}",
            headers=_browser_headers("huluona"),
            json={"sections": nov_secs, "tables": nov_det["tables"]},
        ).status_code == 200
        assert client.post(
            f"/api/supervision/mreports/{nov_10_id}/submit",
            headers=_browser_headers("huluona"),
            json={"action": "submit"},
        ).status_code == 200

        r_ful = client.get(
            "/api/supervision/mreport/fulfillment-check?period_type=monthly&period=2026-11",
            headers=_browser_headers("yikedeng"),
        )
        assert r_ful.status_code == 200
        ful_data = r_ful.json()
        assert ful_data["prev_period"] == "2026-10"
        ful_10 = next(x for x in ful_data["items"] if x["dept_id"] == 10)
        assert ful_10["total_points"] == 2
        assert ful_10["fulfilled_count"] == 1
        assert ful_10["unfulfilled_count"] == 1
        assert ful_10["prev_plan_points"][0]["matched"] is True
        assert ful_10["prev_plan_points"][0]["status"] == "已兑现"
        assert ful_10["prev_plan_points"][1]["matched"] is False
        assert ful_10["prev_plan_points"][1]["status"] == "待核实"

        # 3) 公司级综合总报告 AI 统稿：严格 Fail-Loud（504 透传零兜底）+ 正常四章持久化 + 手工编辑 + 双节公文 Word 导出
        with patch.object(
            mreports,
            "call_gateway_json",
            side_effect=llm.LLMServiceError("模型网关响应超时", 504),
        ):
            r_fail = client.post(
                "/api/supervision/mreport/master-ai-draft",
                headers=_browser_headers("yikedeng"),
                json={"period_type": "monthly", "period": "2026-11"},
            )
            assert r_fail.status_code == 504
            assert r_fail.json()["retryable"] is True

        def _fake_master_llm(sys_p: str, user_p: str, *, expect_type=dict):
            return {
                "一、本期总体完成情况": "全公司重点工作总体平稳推进，已完成机房双路电源改造。（详见附表）",
                "二、重点亮点工作成效": "（一）基础设施与安全提升\n1.终端防护方面\n完成边缘网关安全加固与固件升级。",
                "三、存在问题与滞后风险": "部分配合支线排期需进一步压实。",
                "四、下期重点工作安排": "加快推进年度收官各项重点工作闭环销号。",
            }

        with patch.object(mreports, "call_gateway_json", side_effect=_fake_master_llm):
            r_mai = client.post(
                "/api/supervision/mreport/master-ai-draft",
                headers=_browser_headers("yikedeng"),
                json={"period_type": "monthly", "period": "2026-11"},
            )
            assert r_mai.status_code == 200
            ms_ai = r_mai.json()["master_sections"]
            assert "机房双路电源改造" in ms_ai["一、本期总体完成情况"]

        # 在线微调保存总报告正文
        ms_edited = dict(ms_ai)
        ms_edited["四、下期重点工作安排"] = "统筹抓好12月冲刺收官与风险销号。"
        r_ms_put = client.put(
            "/api/supervision/mreport/master-sections",
            headers=_browser_headers("yikedeng"),
            json={
                "period_type": "monthly",
                "period": "2026-11",
                "master_sections": ms_edited,
            },
        )
        assert r_ms_put.status_code == 200

        # 导出《公司级综合总报告.docx》并核验双节版式（竖版 A4 30pt 四章正文 + 横版 A4 五列合并总表）
        r_mdoc = client.get(
            "/api/supervision/mreport/export-master-docx?period_type=monthly&period=2026-11",
            headers=_browser_headers("yikedeng"),
        )
        assert r_mdoc.status_code == 200
        cd = r_mdoc.headers.get("content-disposition", "")
        assert urllib.parse.quote("2026年11月公司综合总报告.docx") in cd

        doc = docx.Document(io.BytesIO(r_mdoc.content))
        assert len(doc.sections) == 2
        assert doc.sections[0].orientation == WD_ORIENT.PORTRAIT
        assert doc.sections[1].orientation == WD_ORIENT.LANDSCAPE
        all_para_texts = [p.text for p in doc.paragraphs if p.text.strip()]
        assert any("一、本期总体完成情况" in t for t in all_para_texts)
        assert any("二、重点亮点工作成效" in t for t in all_para_texts)
        assert any("统筹抓好12月冲刺收官与风险销号" in t for t in all_para_texts)
        body_p = next(p for p in doc.paragraphs if "统筹抓好12月冲刺收官" in p.text)
        assert body_p.paragraph_format.line_spacing == Pt(30)
        assert body_p.paragraph_format.line_spacing_rule == WD_LINE_SPACING.EXACTLY
        assert len(doc.tables) >= 1
        assert doc.tables[0].rows[0].cells[0].text.strip() == "工作任务"
        assert doc.tables[0].rows[0].cells[3].text.strip() == "牵头部门（中心）"
        assert doc.tables[0].rows[0].cells[4].text.strip() == "工作进展"
