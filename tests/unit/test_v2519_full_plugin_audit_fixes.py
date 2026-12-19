"""v2.5.19 全插件系统性排障、对齐精修与前后端契约回归测试：
1. 后端 `_normalize_branch_specs` + `_sync_task_branches_on_edit`：
   - 支持多选 `dept_heads` 持久化落库（UPDATE & INSERT）；
   - 显式传入空 `standard` / `deadline` 时允许清空，未传时保持原值不变；
2. 后端 `_insert_directive_targets`：向主办支线全部多选 `dept_heads` 推送领导最新要求；
3. 后端 `sup_calendar`（`ledger_sync.py`）：`company` / `leader_cockpit` 视图支持 `dept_id` 过滤与支线时限聚合；
4. 后端 `help_kb.py`：同步纯文本左右对照月报最新口径（清除旧 Univer / 核对无误代填文案）；
5. 前端全插件契约：
   - `sup.css` 抬升 `.q-pop` `z-index: 1280` 根治 Modal 内下拉菜单被遮挡；
   - `OrgAdminView.jsx` 收口 `⋯` `DropdownMenu` 与单行 `纪要智能识别别名映射`；
   - `QaDrawer.jsx` 防止 `/help/docs` 异常无限重试循环且无硬编码示例部门名；
   - `ScoreForm.jsx` / `ApproveForm.jsx` 清零只读配合打分/标准并补齐「专项考核说明」卡片；
   - `MReportEditor.jsx` 修复 409 冲突载荷读取（`err?.payload || err?.data`）与竞态保护；
   - `BatchProcessDrawer.jsx` 候选软删默认不勾选；
   - `LedgerView.jsx` 销项归档包含在途销项任务且勾选随筛选收口；
   - `InspectorEditDrawer.jsx` 支持多选部门负责人；
   - `TaskListDrawer.jsx` 孤立废弃文件彻底移除；
   - `client.jsx` 支持样式热更新与切后台暂停轮询。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, text

os.environ.setdefault("JUPYTERHUB_API_URL", "http://hub:8081/hub/api")
os.environ.setdefault("DSH_PUBLIC_ORIGIN", "https://localhost:8443")
os.environ.setdefault("DSH_SUPERVISION_API_TOKEN", "unit-test-token")
os.environ.setdefault("DSH_PLATFORM_SECRET", "unit-test-secret")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DSH_SUPERVISION_SCHEDULER", "0")
os.environ.setdefault("DSH_SUPERVISION_TEST_HOOKS", "1")

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_DIR = REPO_ROOT / "service"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

from app import help_kb, ledger_sync, tasks_flow  # noqa: E402


class _FakeReq:
    def __init__(self, *, user: str = "dengjl4430", query_params: dict | None = None, json_body: dict | None = None):
        self.headers = {
            "x-dsh-user": user,
            "x-dsh-source": "browser",
            "origin": "http://localhost:31081",
            "host": "localhost:31081",
            "content-type": "application/json",
        }
        self.query_params = query_params or {}
        self._json = json_body if json_body is not None else {}

    async def json(self):
        return self._json


def _make_edit_sync_engine():
    eng = create_engine("sqlite:///:memory:", future=True)
    with eng.begin() as conn:
        conn.execute(text("""
            CREATE TABLE departments (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                enabled BOOLEAN DEFAULT 1,
                sort_no INTEGER DEFAULT 0,
                head_users TEXT NOT NULL DEFAULT '[]'
            )
        """))
        conn.execute(text("""
            CREATE TABLE platform_roles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                role TEXT NOT NULL,
                dept_id INTEGER
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_id INTEGER NOT NULL,
                code TEXT NOT NULL,
                title TEXT NOT NULL,
                stage TEXT DEFAULT 'active',
                deadline TEXT DEFAULT '',
                issue_leaders TEXT DEFAULT '[]',
                lead_leader TEXT,
                soft_deleted BOOLEAN DEFAULT 0,
                archived_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_task_depts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                kind TEXT NOT NULL DEFAULT 'resp',
                dept_admin TEXT,
                supervisor_head TEXT,
                dept_head TEXT,
                dept_heads TEXT NOT NULL DEFAULT '[]',
                lead_leader TEXT,
                lead_leaders TEXT NOT NULL DEFAULT '[]',
                executor TEXT,
                standard TEXT DEFAULT '',
                accept_criteria TEXT DEFAULT '',
                deadline TEXT DEFAULT '',
                freq TEXT DEFAULT 'weekly',
                feedback_freq TEXT DEFAULT 'weekly',
                status TEXT DEFAULT 'active',
                line_status TEXT DEFAULT 'active',
                completed_date TEXT,
                milestones TEXT DEFAULT '[]'
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                status TEXT DEFAULT 'open',
                report_status TEXT DEFAULT '',
                submitted_at TEXT,
                voided BOOLEAN DEFAULT 0
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                dept_id INTEGER,
                status TEXT DEFAULT 'active'
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_directive_targets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                directive_id INTEGER NOT NULL,
                task_id INTEGER NOT NULL,
                username TEXT NOT NULL,
                target_role TEXT NOT NULL,
                UNIQUE(directive_id, username)
            )
        """))
        conn.execute(text("INSERT INTO departments (id, name, enabled, head_users) VALUES (1, '调控中心', 1, '[\"tbj\",\"head2\"]')"))
        conn.execute(text("INSERT INTO departments (id, name, enabled, head_users) VALUES (2, '财务资产部', 1, '[\"fin1\"]')"))
        conn.execute(text("INSERT INTO platform_roles (username, role) VALUES ('dengjl4430', 'inspector')"))
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, category_id, code, title, stage, deadline, issue_leaders)"
                " VALUES (10, 1, 'T00000000010', '电网运行监控优化', 'active', '2026-12-31', '[\"leader_boss\"]')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts"
                " (task_id, dept_id, kind, dept_head, dept_heads, lead_leader, lead_leaders, executor, standard, accept_criteria, deadline, freq, feedback_freq, line_status)"
                " VALUES (10, 1, 'resp', 'tbj', '[\"tbj\"]', 'daicheng', '[\"daicheng\"]', 'zuxueying', '旧标准', '旧标准', '2026-12-25', 'weekly', 'weekly', 'active')"
            )
        )
    return eng


def test_sync_branches_persists_multi_dept_heads_and_explicit_clear():
    eng = _make_edit_sync_engine()
    depts_by_id = {
        1: {"id": 1, "name": "调控中心", "roles": {"heads": ["tbj", "head2"], "head": "tbj", "leader": "daicheng"}},
        2: {"id": 2, "name": "财务资产部", "roles": {"heads": ["fin1"], "head": "fin1", "leader": "songlp"}},
    }
    # 1. 显式传入多选 dept_heads 且显式清空 standard/deadline，同时新增 dept 2 带多选 dept_heads
    resp_specs, err = tasks_flow._normalize_branch_specs(
        [
            {
                "dept_id": 1,
                "dept_heads": ["tbj", "head2"],
                "lead_leaders": ["daicheng"],
                "executor": "zuxueying",
                "standard": "",
                "deadline": "",
                "freq": "weekly",
            },
            {
                "dept_id": 2,
                "dept_heads": ["fin1", "fin2"],
                "lead_leaders": ["songlp"],
                "executor": "fin_exec",
                "standard": "完成对账",
                "deadline": "2026-12-28",
                "freq": "monthly",
            },
        ],
        None,
        depts_by_id,
        "weekly",
    )
    assert err is None
    with eng.begin() as conn:
        task = conn.execute(text("SELECT * FROM sup_tasks WHERE id = 10")).mappings().first()
        tasks_flow._sync_task_branches_on_edit(conn, task, resp_specs, [], "2026-12-31", preserve_roles_when_omitted=False)
        rows = {
            r["dept_id"]: dict(r)
            for r in conn.execute(text("SELECT * FROM sup_task_depts WHERE task_id = 10")).mappings().all()
        }

    assert rows[1]["dept_head"] == "tbj"
    assert json.loads(rows[1]["dept_heads"]) == ["tbj", "head2"]
    assert rows[1]["standard"] == ""
    assert rows[1]["accept_criteria"] == ""
    assert rows[1]["deadline"] == ""
    assert rows[2]["dept_head"] == "fin1"
    assert json.loads(rows[2]["dept_heads"]) == ["fin1", "fin2"]

    # 2. 未显式传 standard / deadline 时，保持已有标准与时限不被误清
    resp_omit, err2 = tasks_flow._normalize_branch_specs(
        [{"dept_id": 2, "executor": "fin_exec2"}],
        None,
        depts_by_id,
        "weekly",
    )
    assert err2 is None
    with eng.begin() as conn:
        task = conn.execute(text("SELECT * FROM sup_tasks WHERE id = 10")).mappings().first()
        tasks_flow._sync_task_branches_on_edit(conn, task, resp_omit, [], "2026-12-31", preserve_roles_when_omitted=False)
        row2 = conn.execute(text("SELECT * FROM sup_task_depts WHERE task_id = 10 AND dept_id = 2")).mappings().first()
    assert row2["standard"] == "完成对账"
    assert row2["deadline"] == "2026-12-28"
    assert row2["executor"] == "fin_exec2"


def test_directive_targets_include_all_multi_dept_heads():
    eng = _make_edit_sync_engine()
    with eng.begin() as conn:
        conn.execute(text("UPDATE sup_task_depts SET dept_heads = '[\"tbj\",\"head2\"]' WHERE task_id = 10 AND dept_id = 1"))
        task = conn.execute(text("SELECT * FROM sup_tasks WHERE id = 10")).mappings().first()
        lines = [dict(r) for r in conn.execute(text("SELECT * FROM sup_task_depts WHERE task_id = 10")).mappings().all()]
        tasks_flow._insert_directive_targets(
            conn,
            directive_id=99,
            task_id=10,
            actor="daicheng",
            author_role="lead_leader",
            task=task,
            lines=lines,
            cat_fields={"lead_leader": True},
        )
        targets = {
            r["username"]: r["target_role"]
            for r in conn.execute(text("SELECT username, target_role FROM sup_directive_targets WHERE directive_id = 99")).mappings().all()
        }
    assert targets.get("tbj") == "dept_head"
    assert targets.get("head2") == "dept_head"
    assert targets.get("zuxueying") == "executor"
    assert targets.get("dengjl4430") == "inspector"


def test_calendar_supports_dept_id_filter_and_branch_deadlines():
    eng = create_engine("sqlite:///:memory:", future=True)
    with eng.begin() as conn:
        conn.execute(text("""
            CREATE TABLE departments (id INTEGER PRIMARY KEY, name TEXT NOT NULL, enabled BOOLEAN DEFAULT 1)
        """))
        conn.execute(text("""
            CREATE TABLE sup_categories (id INTEGER PRIMARY KEY, name TEXT NOT NULL)
        """))
        conn.execute(text("""
            CREATE TABLE sup_tasks (
                id INTEGER PRIMARY KEY,
                category_id INTEGER DEFAULT 1,
                code TEXT NOT NULL,
                seq_no INTEGER DEFAULT 1,
                seq INTEGER DEFAULT 1,
                title TEXT NOT NULL,
                stage TEXT DEFAULT 'active',
                deadline TEXT DEFAULT '',
                issue_leaders TEXT DEFAULT '[]',
                soft_deleted BOOLEAN DEFAULT 0
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_task_depts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                kind TEXT DEFAULT 'resp',
                executor TEXT DEFAULT '',
                dept_head TEXT DEFAULT '',
                dept_heads TEXT DEFAULT '[]',
                lead_leaders TEXT DEFAULT '[]',
                deadline TEXT DEFAULT '',
                line_status TEXT DEFAULT 'active',
                milestones TEXT DEFAULT '[]',
                standard TEXT DEFAULT ''
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_mreport_issues (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                month TEXT NOT NULL,
                period_type TEXT DEFAULT 'monthly'
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_mreports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                issue_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                sections TEXT DEFAULT '{}'
            )
        """))
        conn.execute(text("INSERT INTO departments (id, name, enabled) VALUES (1, '调控中心', 1)"))
        conn.execute(text("INSERT INTO departments (id, name, enabled) VALUES (2, '财务资产部', 1)"))
        conn.execute(text("INSERT INTO sup_categories (id, name) VALUES (1, '周月会部署任务')"))
        conn.execute(text("INSERT INTO sup_tasks (id, category_id, code, title, stage, deadline) VALUES (101, 1, 'C101', '全单跨部门任务', 'active', '2026-12-30')"))
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id, kind, deadline, line_status)"
                " VALUES (101, 1, 'resp', '2026-12-18', 'active')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id, kind, deadline, line_status)"
                " VALUES (101, 2, 'resp', '2026-12-22', 'active')"
            )
        )
        conn.execute(text("INSERT INTO sup_mreport_issues (id, month, period_type) VALUES (1, '2026-11', 'monthly')"))
        conn.execute(
            text(
                "INSERT INTO sup_mreports (issue_id, dept_id, sections)"
                " VALUES (1, 2, '{\"plan\": \"财务资产部绝密月度计划\"}')"
            )
        )

    with (
        patch.object(ledger_sync, "engine", eng),
        patch.object(ledger_sync, "_ensure_v25_schema_once", return_value=None),
        patch.object(ledger_sync, "_require_user", return_value=("dengjl4430", None)),
        patch.object(ledger_sync, "_inspectors", return_value={"dengjl4430"}),
        patch.object(ledger_sync, "_my_dept_roles", return_value=[]),
        patch.object(ledger_sync, "_my_supervisor_depts", return_value=[]),
        patch.object(ledger_sync, "_has_leader_role", return_value=False),
        patch.object(ledger_sync, "_user_member_depts", return_value=[]),
        patch.object(ledger_sync, "_has_company_readonly_view", return_value=True),
    ):
        req = _FakeReq(query_params={"month": "2026-12", "view": "company", "dept_id": "1"})
        data = ledger_sync.sup_calendar(req)
        # 仅选中部门 1 时，应精准透出部门 1 的支线时限 2026-12-18，不混入部门 2 的 2026-12-22
        assert "2026-12-18" in data["by_date"]
        assert "2026-12-22" not in data["by_date"]
        assert any("调控中心" in (it.get("dept_names") or []) for it in data["by_date"]["2026-12-18"])

    # 安全隔离回归：非专责/无权用户携带 ?view=cockpit&dept_id=2 绝不可越权读取部门 2 上月计划
    with (
        patch.object(ledger_sync, "engine", eng),
        patch.object(ledger_sync, "_ensure_v25_schema_once", return_value=None),
        patch.object(ledger_sync, "_require_user", return_value=("unauth_user", None)),
        patch.object(ledger_sync, "_inspectors", return_value={"dengjl4430"}),
        patch.object(ledger_sync, "_my_dept_roles", return_value=[]),
        patch.object(ledger_sync, "_my_supervisor_depts", return_value=[]),
        patch.object(ledger_sync, "_has_leader_role", return_value=True),
        patch.object(ledger_sync, "_user_member_depts", return_value=[]),
        patch.object(ledger_sync, "_has_company_readonly_view", return_value=False),
    ):
        req_unauth = _FakeReq(user="unauth_user", query_params={"month": "2026-12", "view": "cockpit", "dept_id": "2"})
        data_unauth = ledger_sync.sup_calendar(req_unauth)
        assert data_unauth["by_date"] == {}
        assert data_unauth["prev_month_plan"] is None


def test_help_kb_synced_to_pure_text_mreport_copy():
    doc_src = (SERVICE_DIR / "app" / "help_kb.py").read_text(encoding="utf-8")
    assert "核对无误 · 填入左侧" not in doc_src
    assert "多人实时协同" not in doc_src
    assert "左右对照" in doc_src
    assert "7 列" in doc_src and "5 列" in doc_src
    # 确认公共章节接口可正常返回内容
    assert len(help_kb.HELP_ASSETS_CATALOG) >= 5


def test_v2519_frontend_full_plugin_audit_contracts():
    src = REPO_ROOT / "plugin" / "dsh-web-supervision" / "src"

    sup_css = (src / "sup.css").read_text(encoding="utf-8")
    assert "z-index: 1280" in sup_css
    assert ".sup-admin-cell-bar" in sup_css
    assert ".sup-legend-swatch--overdue" in sup_css

    org_jsx = (src / "features" / "admin" / "OrgAdminView.jsx").read_text(encoding="utf-8")
    assert "DropdownMenu" in org_jsx
    assert "sup-admin-dept-more-" in org_jsx
    assert "纪要智能识别别名映射" in org_jsx
    assert "月报短名" not in org_jsx

    qa_jsx = (src / "features" / "cockpit" / "QaDrawer.jsx").read_text(encoding="utf-8")
    assert "!docsErr" in qa_jsx
    assert "数字平台架构中心" not in qa_jsx

    score_jsx = (src / "features" / "task" / "actions" / "ScoreForm.jsx").read_text(encoding="utf-8")
    assert "配合部门（协办）" not in score_jsx

    approve_jsx = (src / "features" / "task" / "actions" / "ApproveForm.jsx").read_text(encoding="utf-8")
    assert "配合部门协同标准" not in approve_jsx
    assert "sup-approve-assess-box" in approve_jsx
    assert "专项考核说明" in approve_jsx

    mr_editor_jsx = (src / "features" / "mreport" / "MReportEditor.jsx").read_text(encoding="utf-8")
    assert "err?.payload || err?.data" in mr_editor_jsx
    assert "sup-mr-conflict-banner" in mr_editor_jsx
    assert "detailSeq.current" in mr_editor_jsx

    batch_jsx = (src / "features" / "ledger" / "BatchProcessDrawer.jsx").read_text(encoding="utf-8")
    assert "setExcludedDeleteCodes(new Set((res.deleted || []).map" in batch_jsx

    edit_jsx = (src / "features" / "task" / "InspectorEditDrawer.jsx").read_text(encoding="utf-8")
    assert "sup-edit-dept-heads-" in edit_jsx

    panel_jsx = (src / "app" / "Panel.jsx").read_text(encoding="utf-8")
    assert not (src / "features" / "create-import" / "TaskListDrawer.jsx").exists()
    assert "TaskListDrawer" not in panel_jsx

    client_jsx = (src / "client.jsx").read_text(encoding="utf-8")
    assert "visibilitychange" in client_jsx
