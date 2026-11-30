"""智慧督办 2.0 第二阶段（青衡设计系统 + 4 项用户决策 + 后端契约增强）全链路单元测试。"""
import asyncio
import io
import json
import os
import re
import sys
from pathlib import Path
from unittest.mock import patch

import openpyxl
from sqlalchemy import create_engine, event, text

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_DIR = REPO_ROOT / "service"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

os.environ.setdefault("JUPYTERHUB_API_URL", "http://hub:8081/hub/api")
os.environ.setdefault("DSH_PUBLIC_ORIGIN", "https://localhost:8443")
os.environ.setdefault("DSH_SUPERVISION_API_TOKEN", "unit-test-token")
os.environ.setdefault("DSH_PLATFORM_SECRET", "unit-test-secret")
os.environ.setdefault("DSH_PLATFORM_INTERNAL_URL", "http://127.0.0.1:59998")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DSH_SUPERVISION_SCHEDULER", "0")
os.environ.setdefault("DSH_SUPERVISION_TEST_HOOKS", "1")

from app import ai_assist, auth_org, categories, cockpit, mreports, task_actions, tasks_flow  # noqa: E402
from app.xlsx_norm import normalize_xlsx  # noqa: E402


class _FakeReq:
    def __init__(self, *, json_body=None, query_params=None, headers=None, cookies=None):
        self._json = json_body
        self.query_params = query_params or {}
        self.headers = headers or {}
        self.cookies = cookies or {}

    async def json(self):
        if self._json is None:
            raise ValueError("no json")
        return self._json


def _make_full_sqlite_engine():
    eng = create_engine("sqlite:///:memory:")

    @event.listens_for(eng, "connect")
    def _reg_funcs(dbapi_conn, _rec):
        dbapi_conn.create_function("now", 0, lambda: "2026-11-26T10:00:00")

    with eng.begin() as conn:
        conn.execute(text("""
            CREATE TABLE departments (
                id INTEGER PRIMARY KEY, name TEXT, isc_org_id TEXT, enabled BOOLEAN DEFAULT 1, sort_no INTEGER DEFAULT 1
            )
        """))
        conn.execute(text("""
            CREATE TABLE dept_roles (
                dept_id INTEGER, role TEXT, username TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE user_departments (
                username TEXT, dept_id INTEGER
            )
        """))
        conn.execute(text("""
            CREATE TABLE platform_roles (
                role TEXT, username TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_settings (
                key TEXT PRIMARY KEY, value TEXT, updated_by TEXT, updated_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_l1_l2_dict (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                l1_name TEXT, l2_name TEXT, sort_no INTEGER DEFAULT 0, enabled BOOLEAN DEFAULT 1,
                created_by TEXT,
                UNIQUE(l1_name, l2_name)
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE, code TEXT, enabled BOOLEAN DEFAULT 1,
                sort_no INTEGER DEFAULT 1, in_cockpit_chart BOOLEAN DEFAULT 1, config TEXT, created_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT, category_id INTEGER, seq INTEGER, seq_no INTEGER,
                code TEXT UNIQUE, assign_date TEXT, title TEXT,
                l1_name TEXT, l2_name TEXT, l3_name TEXT, classify TEXT, extra TEXT,
                dept_id INTEGER, dept_admin TEXT, dept_head TEXT, lead_leader TEXT,
                issue_leader TEXT, issue_leaders TEXT, lead_eq_issue BOOLEAN,
                principal TEXT, executor TEXT, accept_criteria TEXT, feedback_freq TEXT,
                deadline TEXT, progress TEXT, progress_pct REAL, coop_progress_pct REAL,
                overdue_resp_depts TEXT, coop_lag_depts TEXT,
                status TEXT, stage TEXT, score TEXT, included BOOLEAN, remark TEXT,
                created_by TEXT, created_at TEXT, activated_at TEXT, archived_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_task_depts (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER,
                kind TEXT, dept_admin TEXT, supervisor_head TEXT, dept_head TEXT,
                lead_leader TEXT, lead_leaders TEXT, executor TEXT,
                standard TEXT, accept_criteria TEXT, deadline TEXT, freq TEXT, feedback_freq TEXT,
                status TEXT, line_status TEXT, progress_pct REAL, progress_note TEXT,
                report_status TEXT, score TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER,
                period_kind TEXT, period_start TEXT, period_end TEXT, status TEXT,
                late BOOLEAN DEFAULT 0, report_status TEXT, progress_note TEXT, progress_pct REAL,
                delay_note TEXT, submitted_by TEXT, submitted_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_report_checks (
                id INTEGER PRIMARY KEY AUTOINCREMENT, report_id INTEGER, task_id INTEGER, dept_id INTEGER,
                passed BOOLEAN, empty_talk BOOLEAN, lagging BOOLEAN, ignores_directive BOOLEAN,
                issues TEXT, reason TEXT, checked_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, stage TEXT,
                report_id INTEGER, dept_id INTEGER, step_group TEXT, round INTEGER,
                step_no INTEGER, role TEXT, approver TEXT, kind TEXT, status TEXT,
                score TEXT, comment TEXT, acted_at TEXT, created_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_directives (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, author TEXT,
                role TEXT, text TEXT, created_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_directive_targets (
                id INTEGER PRIMARY KEY AUTOINCREMENT, directive_id INTEGER, task_id INTEGER,
                username TEXT, target_role TEXT, acked_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_changes (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER,
                requester TEXT, patch TEXT, reason TEXT, status TEXT, created_at TEXT, decided_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_assessments (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER,
                initiator TEXT, kind TEXT, reason TEXT, detail TEXT, status TEXT, created_at TEXT, decided_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_attachments (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER,
                ref_kind TEXT, ref_id INTEGER, entity_type TEXT, entity_id INTEGER,
                file_name TEXT, mime_type TEXT, file_size INTEGER,
                content_b64 TEXT, uploaded_by TEXT, created_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_task_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT, dept_id INTEGER,
                code_a TEXT, code_b TEXT, reason TEXT, task_a_id INTEGER, task_b_id INTEGER,
                created_by TEXT, created_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_mreport_templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT, dept_id INTEGER, name TEXT, config TEXT, sections TEXT, updated_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_mreport_issues (
                id INTEGER PRIMARY KEY AUTOINCREMENT, month TEXT, template_id INTEGER, opened_by TEXT, created_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_mreports (
                id INTEGER PRIMARY KEY AUTOINCREMENT, issue_id INTEGER, dept_id INTEGER,
                sections TEXT, tables TEXT, tasks_snapshot TEXT, status TEXT,
                submitted_by TEXT, submitted_at TEXT, approved_by TEXT, approved_at TEXT,
                urged_at TEXT, locked_by TEXT, locked_at TEXT,
                version INTEGER NOT NULL DEFAULT 1, updated_by TEXT, updated_at TEXT, reject_reason TEXT
            )
        """))

        conn.execute(text("INSERT INTO departments (id, name, enabled, sort_no) VALUES (10, '技术发展部', 1, 1), (20, '通信建设运维中心', 1, 2)"))
        conn.execute(text("""
            INSERT INTO sup_categories (id, name, code, enabled, sort_no, in_cockpit_chart, config)
            VALUES (1, '周月会部署任务', 'ZYH', 1, 1, 1, :cfg)
        """), {
            "cfg": json.dumps({
                "fields": {"standard": True, "progress_pct": True, "dept_head": True, "lead_leader": True, "issue_leader": True},
                "default_freq": "weekly",
                "in_cockpit_chart": True,
                "custom_fields": [{"key": "cf_risk", "label": "风险等级", "type": "select", "options": ["高", "中", "低"]}],
            })
        })
    return eng


def test_task_detail_held_info_my_actions_and_bounce_prefill():
    eng = _make_full_sqlite_engine()
    with eng.begin() as conn:
        conn.execute(text("""
            INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, title, stage, status, included, issue_leaders)
            VALUES (5, 1, 5, 5, 'GBOUNCE00005', '开展办公终端弱口令清零核查', 'active', '推进中', 1, '["heyingchun"]')
        """))
        conn.execute(text("""
            INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, executor, standard, deadline, freq, line_status, progress_note, progress_pct, report_status)
            VALUES (5, 20, 'coop', 'liyou', 'zhouhang', '清零率100%', '2026-12-10', 'weekly', 'active', '已完成86台终端核查', 86, '已完成')
        """))
        conn.execute(text("""
            INSERT INTO sup_reports (id, task_id, dept_id, period_kind, period_start, period_end, status, report_status, progress_note, progress_pct, submitted_by, submitted_at)
            VALUES (101, 5, 20, 'weekly', '2026-11-16', '2026-11-22', 'done', '已完成', '已完成86台终端核查，剩余2台离线', 86, 'zhouhang', '2026-11-20T10:00:00')
        """))
        conn.execute(text("""
            INSERT INTO sup_steps (id, task_id, stage, dept_id, step_group, round, step_no, role, approver, kind, status, score, comment, acted_at)
            VALUES (301, 5, 'completion', NULL, 'summary', 1, 1, 'issue_leader', 'heyingchun', 'score', 'rejected', '未完成', '离线终端需补充现场断网复核记录', '2026-11-25T15:00:00')
        """))
        line_row = conn.execute(text("SELECT * FROM sup_task_depts WHERE task_id = 5 AND dept_id = 20")).mappings().first()
        rep_id = task_actions.ensure_rectification_report(conn, 5, dict(line_row))
        assert rep_id is not None

    req = _FakeReq()
    fake_org = {"departments": [{"id": 10, "name": "技术发展部"}, {"id": 20, "name": "通信建设运维中心"}]}
    with patch.object(auth_org, "engine", eng), \
         patch.object(tasks_flow, "engine", eng), \
         patch.object(tasks_flow, "_org_map", return_value=fake_org), \
         patch.object(tasks_flow, "_real_names_map", return_value={"zhouhang": "周航", "heyingchun": "何迎春"}), \
         patch.object(tasks_flow, "_require_user", return_value=("zhouhang", None)), \
         patch.object(tasks_flow, "_task_visible", return_value=True):
        det = tasks_flow.sup_task_detail(5, req)

    assert det["held_info"]["username"] == "zhouhang"
    assert det["held_info"]["is_me"] is True
    assert det["held_info"]["display_name"] == "周航"
    assert len(det["my_actions"]) == 1
    act = det["my_actions"][0]
    assert act["kind"] == "report"
    assert act["dept_id"] == 20
    assert act["bounced_comment"] == "离线终端需补充现场断网复核记录"
    assert "已完成86台终端核查" in act["prefill_note"]
    assert act["prefill_pct"] == 86


def test_todos_merge_multiple_open_periods_for_same_task_branch():
    eng = _make_full_sqlite_engine()
    with eng.begin() as conn:
        conn.execute(text("""
            INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, title, stage, status, included)
            VALUES (9, 1, 9, 9, 'GMERGE000009', '多期未交合并测试事项', 'active', '推进中', 1)
        """))
        conn.execute(text("""
            INSERT INTO sup_task_depts (task_id, dept_id, kind, executor, deadline, freq, line_status)
            VALUES (9, 10, 'resp', 'liwenxin', '2026-12-20', 'weekly', 'active')
        """))
        conn.execute(text("""
            INSERT INTO sup_reports (id, task_id, dept_id, period_kind, period_start, period_end, status, late)
            VALUES
              (201, 9, 10, 'weekly', '2026-11-09', '2026-11-15', 'open', 1),
              (202, 9, 10, 'weekly', '2026-11-16', '2026-11-22', 'open', 1),
              (203, 9, 10, 'weekly', '2026-11-23', '2026-11-29', 'open', 0)
        """))

    fake_org = {"departments": [{"id": 10, "name": "技术发展部"}]}
    with patch.object(auth_org, "engine", eng), \
         patch.object(tasks_flow, "engine", eng), \
         patch.object(tasks_flow, "_org_map", return_value=fake_org), \
         patch.object(tasks_flow, "_my_dept_roles", return_value=set()):
        todos = tasks_flow._my_todos("liwenxin")

    rep_todos = [t for t in todos if t["kind"] == "report_fill" and t["task_id"] == 9]
    assert len(rep_todos) == 1, "同一 (task_id, dept_id) 多期未交应合并为单条待办"
    merged = rep_todos[0]
    assert merged["report_id"] == 201  # 最早未交单优先处理
    assert merged["periods_count"] == 3
    assert merged["late_count"] == 2
    assert len(merged["open_reports"]) == 3


def test_mreport_optimistic_lock_preview_only_and_reject_reason():
    eng = _make_full_sqlite_engine()
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO sup_mreport_issues (id, month) VALUES (1, '2026-11')"))
        conn.execute(text("""
            INSERT INTO sup_mreports (id, issue_id, dept_id, sections, tables, status, version)
            VALUES (7, 1, 10, :secs, '[]', 'draft', 1)
        """), {
            "secs": json.dumps({
                "上月工作开展情况": "初始草稿内容",
                "本月工作计划": "",
            }, ensure_ascii=False)
        })

    # 1) 正常携带 base_version=1 保存 -> version 递增至 2
    req_ok = _FakeReq(json_body={
        "base_version": 1,
        "sections": {
            "上月工作开展情况": "第一次保存内容",
            "本月工作计划": "本月计划A",
        },
        "tables": [],
    })
    with patch.object(mreports, "engine", eng), \
         patch.object(mreports, "_require_browser", return_value=("lidehui", None)), \
         patch.object(mreports, "_mr_editable", return_value="lidehui"):
        out1 = asyncio.run(mreports.sup_mreport_save(7, req_ok))
    assert out1["ok"] is True
    assert out1["version"] == 2

    # 2) 携带过期 base_version=1 再次保存 -> 409 中文冲突提示
    req_stale = _FakeReq(json_body={
        "base_version": 1,
        "sections": {"上月工作开展情况": "过期覆盖内容"},
        "tables": [],
    })
    with patch.object(mreports, "engine", eng), \
         patch.object(mreports, "_require_browser", return_value=("other_u", None)), \
         patch.object(mreports, "_mr_editable", return_value="other_u"):
        resp_conflict = asyncio.run(mreports.sup_mreport_save(7, req_stale))
    assert resp_conflict.status_code == 409
    conflict_body = json.loads(resp_conflict.body.decode("utf-8"))
    assert conflict_body["code"] == "conflict"
    assert isinstance(conflict_body["error"], str) and "保存了新版本" in conflict_body["error"]
    assert conflict_body["current_version"] == 2

    # 3) AI 汇编 preview_only=True 仅返回预览，绝不覆盖数据库已存正文
    def _fake_mrep_llm(_sys_p, _usr_p, **_kw):
        return {
            "上月工作开展情况": "AI生成的预览正文",
            "本月工作计划": "AI生成的本月计划",
        }

    req_preview = _FakeReq(json_body={"preview_only": True})
    with patch.object(ai_assist, "engine", eng), \
         patch.object(ai_assist, "_require_browser", return_value=("lidehui", None)), \
         patch.object(ai_assist, "_mr_editable", return_value="lidehui"), \
         patch.object(ai_assist, "call_gateway_json", side_effect=_fake_mrep_llm):
        prev_res = asyncio.run(ai_assist.sup_mreport_ai_draft(7, req_preview))
    assert prev_res["ok"] is True
    assert prev_res["preview_only"] is True
    assert "AI生成的预览正文" in prev_res["sections"]["上月工作开展情况"]

    with eng.begin() as conn:
        db_row = conn.execute(text("SELECT sections, version FROM sup_mreports WHERE id = 7")).mappings().first()
        saved_secs = json.loads(db_row["sections"])
        assert "第一次保存内容" in saved_secs["上月工作开展情况"], "preview_only=True 不得覆盖数据库已保存草稿"
        assert "AI生成的预览正文" not in saved_secs["上月工作开展情况"]
        assert db_row["version"] == 2

    # 4) 退回月报必须填写原因，空原因返回 400 中文错误
    with eng.begin() as conn:
        conn.execute(text("UPDATE sup_mreports SET status = 'submitted' WHERE id = 7"))

    req_blank_reject = _FakeReq(json_body={"reason": "   "})
    req_valid_reject = _FakeReq(json_body={"reason": "请补充配合事项量化节点数据"})
    with patch.object(mreports, "engine", eng), \
         patch.object(mreports, "_require_inspector", return_value=("yikedeng", None)):
        r_bad = asyncio.run(mreports.sup_mreport_reject(7, req_blank_reject))
        assert r_bad.status_code == 400
        assert "退回" in json.loads(r_bad.body.decode("utf-8"))["error"]

        r_good = asyncio.run(mreports.sup_mreport_reject(7, req_valid_reject))
        assert r_good["ok"] is True


def test_decision_a3_editable_task_deadline_and_decision_a4_admin_visibility():
    eng = _make_full_sqlite_engine()
    with eng.begin() as conn:
        conn.execute(text("""
            INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, title, stage, status, deadline, included)
            VALUES (15, 1, 15, 15, 'GDEADLINE015', '专责可直改任务时限测试', 'active', '推进中', '2026-12-10', 1)
        """))
        conn.execute(text("""
            INSERT INTO sup_task_depts (task_id, dept_id, kind, executor, deadline, freq, line_status)
            VALUES (15, 10, 'resp', 'liwenxin', '2026-12-20', 'weekly', 'active')
        """))

    # Decision A3: 督办专责在维护抽屉同时提交 resp_depts(2026-12-20) 与任务级 deadline(2026-12-31) 时，任务级时限直接按编辑值生效
    fake_org = {"departments": [{"id": 10, "name": "技术发展部", "enabled": True}]}
    req_patch = _FakeReq(json_body={
        "deadline": "2026-12-31",
        "resp_depts": [{"dept_id": 10, "executor": "liwenxin", "deadline": "2026-12-20", "freq": "weekly"}],
    })
    with patch.object(tasks_flow, "engine", eng), \
         patch.object(tasks_flow, "_org_map", return_value=fake_org), \
         patch.object(tasks_flow, "_require_inspector_or_admin", return_value=("yikedeng", None)):
        res = asyncio.run(tasks_flow.sup_update_task(15, req_patch))
    assert res["ok"] is True

    with patch.object(auth_org, "engine", eng), eng.begin() as conn:
        row = conn.execute(text("SELECT * FROM sup_tasks WHERE id = 15")).mappings().first()
        assert row["deadline"] == "2026-12-31"
        # Decision A4: 管理员视图可巡检全量任务
        assert tasks_flow._task_visible(row, "dengjunlin", set(), set(), {10}, set(), is_admin_view=True) is True


def test_cockpit_nullable_rate_lossless_excel_roundtrip_and_vocab_seeded_guard():
    eng = _make_full_sqlite_engine()
    # 1) vocab_seeded=1 守卫：首次灌入预置词库后若手工清空词库，重启 _seed_presets 绝不死灰复燃
    with patch.object(categories, "engine", eng):
        categories._seed_presets()
        with eng.begin() as conn:
            cnt1 = conn.execute(text("SELECT COUNT(*) FROM sup_l1_l2_dict")).scalar()
            assert cnt1 > 0
            conn.execute(text("DELETE FROM sup_l1_l2_dict"))
        categories._seed_presets()
        with eng.begin() as conn:
            cnt2 = conn.execute(text("SELECT COUNT(*) FROM sup_l1_l2_dict")).scalar()
            assert cnt2 == 0, "已记录 vocab_seeded=1 后清空词库不得在服务重启时自动复活"

    # 2) 按时反馈率分母为 0 时 on_time_rate_nullable 为 None（前端渲染 —），同时保持数值字段向后兼容
    m_zero = cockpit.compute_cockpit_metrics(
        [],
        [],
        [],
        {"total_reports": 0, "on_time_reports": 0},
        {"today": "2026-11-26", "week_end": "2026-11-29", "month_end": "2026-11-30"},
    )
    assert m_zero["on_time_rate_nullable"] is None
    assert m_zero["on_time_rate"] == 100.0

    # 3) 台账 Excel 全字段（任务类别、下达领导、牵头领导、是否纳入督办、备注、自定义扩展字段）导出 -> 重导零损对称
    with eng.begin() as conn:
        conn.execute(text("""
            INSERT INTO sup_tasks (
                id, category_id, seq, seq_no, code, assign_date, title,
                l1_name, l2_name, l3_name, issue_leaders, deadline, status, stage,
                included, remark, extra
            ) VALUES (
                21, 1, 21, 21, 'GLOSSLESS021', '2026-11-20', '零损导出回导闭环测试事项',
                '数智赋能', '平台建设', '统一网关', '["heyingchun"]', '2026-12-28', '推进中', 'active',
                0, '阶段备注无损保留', :extra
            )
        """), {"extra": json.dumps({"cf_risk": "高"}, ensure_ascii=False)})
        conn.execute(text("""
            INSERT INTO sup_task_depts (task_id, dept_id, kind, lead_leaders, executor, deadline, freq, line_status, progress_note, progress_pct)
            VALUES
              (21, 10, 'resp', '["hechuang"]', 'liwenxin', '2026-12-28', 'weekly', 'active', '已完成灰度验证', 80),
              (21, 20, 'coop', '["huangzhengjie"]', 'zhouhang', '2026-12-25', 'weekly', 'active', '配合链路已通', 90)
        """))

    fake_org = {"departments": [{"id": 10, "name": "技术发展部", "enabled": True}, {"id": 20, "name": "通信建设运维中心", "enabled": True}]}
    fake_pdir = {"users": [
        {"username": "heyingchun", "real_name": "何迎春"},
        {"username": "hechuang", "real_name": "何闯"},
    ]}
    req_exp = _FakeReq()
    with patch.object(cockpit, "engine", eng), \
         patch.object(cockpit, "_org_map", return_value=fake_org), \
         patch.object(cockpit, "_real_names_map", return_value={"heyingchun": "何迎春", "hechuang": "何闯"}), \
         patch.object(cockpit, "_require_inspector", return_value=("yikedeng", None)):
        exp_resp = cockpit.sup_export_tasks(req_exp)

    xlsx_bytes = exp_resp.body
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    ws = wb.active
    headers = [ws.cell(3, c).value for c in range(1, ws.max_column + 1)]
    for col_must in ("任务类别", "任务下达领导", "牵头领导", "是否纳入督办", "备注", "风险等级"):
        assert col_must in headers

    sheets = normalize_xlsx(xlsx_bytes)
    custom_fields = [{"key": "cf_risk", "label": "风险等级", "type": "select", "options": ["高", "中", "低"]}]
    with patch.object(tasks_flow, "_platform_directory", return_value=fake_pdir):
        parsed = tasks_flow._extract_structured_sheet_candidates(sheets, fake_org["departments"], custom_fields)

    assert len(parsed) == 1
    p0 = parsed[0]
    assert p0["code"] == "GLOSSLESS021"
    assert p0["category_name"] == "周月会部署任务"
    assert p0["included"] is False
    assert p0["issue_leaders"] == ["heyingchun"]
    assert p0["lead_leaders"] == ["hechuang"]
    assert p0["remark"] == "阶段备注无损保留"
    assert p0["extra"].get("cf_risk") == "高"


def test_decision_a2_seed_titles_deprefixed_and_match_trial_kit_excel_1to1():
    seed_src = (REPO_ROOT / "tools/demo-seed.py").read_text(encoding="utf-8")
    seed_titles = re.findall(r'ensure_task\(\s*"([^"]+)"', seed_src)
    assert len(seed_titles) == 13, f"demo-seed.py 应包含 13 条预置任务，实际 {len(seed_titles)}"
    for t in seed_titles:
        assert not t.startswith("【"), f"预置任务标题严禁保留【...】前缀: {t}"
        assert not re.search(r"\b[12]\.[123]\b", t), f"预置任务标题严禁出现 1.1~2.3 规格编号: {t}"

    wb = openpyxl.load_workbook(REPO_ROOT / "docs/trial-kit/00_全角色账号密码与测试路径速查表.xlsx")
    ws_accounts = wb["全量账号与角色权限对照表"]
    admin_tabs = None
    insp_tabs = None
    for r in range(4, ws_accounts.max_row + 1):
        u = ws_accounts.cell(r, 3).value
        if u == "dengjunlin":
            admin_tabs = ws_accounts.cell(r, 7).value
        elif u == "yikedeng":
            insp_tabs = ws_accounts.cell(r, 7).value
    assert admin_tabs == "组织与权限 | 驾驶舱 | 台账"
    assert "配置" in (insp_tabs or "")

    ws_tasks = wb["12条全边界预置任务与月报核验表"]
    excel_titles = []
    for r in range(4, ws_tasks.max_row + 1):
        seq_tag = str(ws_tasks.cell(r, 1).value or "")
        if re.fullmatch(r"T\d+(?:\s*·\s*G[A-Z0-9]{11})?", seq_tag):
            excel_titles.append(ws_tasks.cell(r, 5).value)
    assert len(excel_titles) == 13
    assert set(excel_titles) == set(seed_titles), "速查表 Excel 中的 T1~T13 标题集合必须与 demo-seed.py 1:1 完全一致"


def test_audit_batch_approve_clear_principal_clear_executor_task_leader_and_export_ids():
    eng = _make_full_sqlite_engine()
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO platform_roles (role, username) VALUES ('principal', 'heyingchun')"))
        conn.execute(text("""
            INSERT INTO sup_tasks (
                id, category_id, seq, seq_no, code, assign_date, title,
                issue_leaders, deadline, status, stage, included
            ) VALUES
              (31, 1, 31, 31, 'GBATCH000031', '2026-11-20', '批量签批与清空执行人测试A', '["temp_leader"]', '2026-12-20', '推进中', 'active', 1),
              (32, 1, 32, 32, 'GBATCH000032', '2026-11-21', '批量签批与筛选导出测试B', '[]', '2026-12-25', '待承接', 'pending_accept', 1)
        """))
        conn.execute(text("""
            INSERT INTO sup_task_depts (
                task_id, dept_id, kind, dept_head, lead_leaders, executor, deadline, freq, line_status
            ) VALUES
              (31, 10, 'resp', 'lidehui', '["hechuang"]', 'liwenxin', '2026-12-20', 'weekly', 'active'),
              (32, 10, 'resp', 'lidehui', '["hechuang"]', 'liwenxin', '2026-12-25', 'weekly', 'pending_plan')
        """))
        conn.execute(text("""
            INSERT INTO sup_reports (id, task_id, dept_id, period_kind, period_start, period_end, status, report_status, progress_note, progress_pct)
            VALUES (401, 31, 10, 'weekly', '2026-11-23', '2026-11-29', 'flow', '推进中', '本周已完成70%', 70)
        """))
        conn.execute(text("""
            INSERT INTO sup_steps (id, task_id, stage, report_id, dept_id, step_group, round, step_no, role, approver, kind, status)
            VALUES
              (501, 31, 'report', 401, 10, 'branch', 1, 1, 'dept_head', 'lidehui', 'approve', 'active'),
              (502, 31, 'completion', NULL, NULL, 'summary', 1, 1, 'issue_leader', 'lidehui', 'approve', 'active'),
              (503, 31, 'report', 401, 10, 'branch', 1, 2, 'lead_leader', 'hechuang', 'approve', 'pending')
        """))

    # 1) POST /api/supervision/steps/batch-approve：批准常规待我审步骤 501，自动跳过最终四档打分步 502，并激活下一步 503
    req_batch = _FakeReq(json_body={"step_ids": [501, 502], "comment": "批量同意"})
    with patch.object(tasks_flow, "engine", eng), \
         patch.object(tasks_flow, "_require_browser", return_value=("lidehui", None)):
        b_res = asyncio.run(tasks_flow.sup_step_batch_approve(req_batch))
    assert b_res == {"ok": True, "approved_count": 1}

    with eng.begin() as conn:
        st501 = conn.execute(text("SELECT status FROM sup_steps WHERE id = 501")).scalar()
        st502 = conn.execute(text("SELECT status FROM sup_steps WHERE id = 502")).scalar()
        st503 = conn.execute(text("SELECT status FROM sup_steps WHERE id = 503")).scalar()
        assert st501 == "approved"
        assert st502 == "active", "最终四档销项打分节点不得被无分值批量跳过"
        assert st503 == "active"

    # 2) PUT /api/admin/org/principal 支持 {"username": None} 清空单位主要负责人
    req_adm = _FakeReq()
    with patch.object(auth_org, "engine", eng), \
         patch.object(auth_org, "_require_admin", return_value=("dengjunlin", None)):
        clr_res = auth_org.admin_set_principal(req_adm, {"username": None})
    assert clr_res == {"ok": True, "principal": None}
    with eng.begin() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM platform_roles WHERE role = 'principal'")).scalar() == 0

    # 3) PATCH /api/supervision/tasks/{id} 清空支线 executor="" -> 数据库置 NULL 且 pending_plan 回退为 pending_assign
    fake_org = {"departments": [{"id": 10, "name": "技术发展部", "enabled": True}]}
    req_clr_exec = _FakeReq(json_body={
        "resp_depts": [{"dept_id": 10, "executor": "", "deadline": "2026-12-25", "freq": "weekly"}],
    })
    with patch.object(tasks_flow, "engine", eng), \
         patch.object(tasks_flow, "_org_map", return_value=fake_org), \
         patch.object(tasks_flow, "_require_inspector_or_admin", return_value=("yikedeng", None)):
        u_res = asyncio.run(tasks_flow.sup_update_task(32, req_clr_exec))
    assert u_res["ok"] is True
    with eng.begin() as conn:
        ln32 = conn.execute(text("SELECT executor, line_status FROM sup_task_depts WHERE task_id = 32 AND dept_id = 10")).mappings().first()
        assert ln32["executor"] is None
        assert ln32["line_status"] == "pending_assign"

    # 4) GET /api/supervision/me 返回 task_leader=True 给任务级指定下达/牵头领导
    with patch.object(auth_org, "engine", eng), \
         patch.object(tasks_flow, "engine", eng), \
         patch.object(tasks_flow, "_require_user", return_value=("temp_leader", None)):
        me_leader = tasks_flow.sup_me(_FakeReq())
    assert me_leader["task_leader"] is True

    with patch.object(auth_org, "engine", eng), \
         patch.object(tasks_flow, "engine", eng), \
         patch.object(tasks_flow, "_require_user", return_value=("nobody_u", None)):
        me_plain = tasks_flow.sup_me(_FakeReq())
    assert me_plain["task_leader"] is False

    # 5) GET /api/supervision/export/tasks?ids=... 仅导出当前筛选命中的任务行
    req_exp_one = _FakeReq(query_params={"ids": "31"})
    req_exp_none = _FakeReq(query_params={"ids": "none"})
    with patch.object(cockpit, "engine", eng), \
         patch.object(cockpit, "_org_map", return_value=fake_org), \
         patch.object(cockpit, "_real_names_map", return_value={}), \
         patch.object(cockpit, "_require_inspector", return_value=("yikedeng", None)):
        resp_one = cockpit.sup_export_tasks(req_exp_one)
        resp_none = cockpit.sup_export_tasks(req_exp_none)

    sheets_one = normalize_xlsx(resp_one.body)
    assert len(sheets_one[0]["rows"]) == 1
    assert sheets_one[0]["rows"][0][0] == "GBATCH000031"

    wb_none = openpyxl.load_workbook(io.BytesIO(resp_none.body))
    assert wb_none.active.max_row == 3
    sheets_none = normalize_xlsx(resp_none.body)
    assert sheets_none == [] or len(sheets_none[0]["rows"]) == 0


def test_polish_action_summaries_cockpit_qa_guard_and_mreport_live_export():
    import docx

    # 1) task_actions.build_my_actions：承接汇总终审带出主配分组方案，变更签批带出结构化变更摘要
    task_accept = {"id": 41, "stage": "pending_accept", "deadline": "2026-12-30", "feedback_freq": "weekly"}
    dept_lines = [
        {
            "dept_id": 10,
            "dept_name": "技术发展部",
            "kind": "resp",
            "line_status": "branch_approved",
            "standard": "完成核心网关灰度",
            "deadline": "2026-12-25",
            "freq": "weekly",
        },
        {
            "dept_id": 20,
            "dept_name": "通信建设运维中心",
            "kind": "coop",
            "line_status": "branch_approved",
            "standard": "完成链路联调",
            "deadline": "2026-12-20",
            "freq": "monthly",
        },
    ]
    steps_summary = [
        {
            "id": 601,
            "stage": "accept",
            "step_group": "summary",
            "dept_id": None,
            "report_id": None,
            "round": 1,
            "step_no": 1,
            "role": "issue_leader",
            "approver": "heyingchun",
            "kind": "approve",
            "status": "active",
        }
    ]
    acts_sum = task_actions.build_my_actions(
        task_accept,
        dept_lines,
        steps_summary,
        [],
        [],
        [],
        caller="heyingchun",
        dept_roles_me=set(),
        member_depts=set(),
    )
    assert len(acts_sum) == 1
    sg = acts_sum[0]["summary_groups"]
    assert len(sg["resp"]) == 1 and sg["resp"][0]["dept_name"] == "技术发展部"
    assert len(sg["coop"]) == 1 and sg["coop"][0]["freq_label"] == "按月"

    steps_chg = [
        {
            "id": 602,
            "stage": "change",
            "step_group": "branch",
            "dept_id": 10,
            "report_id": 91,
            "round": 1,
            "step_no": 1,
            "role": "dept_head",
            "approver": "lidehui",
            "kind": "approve",
            "status": "active",
        }
    ]
    changes_out = [
        {
            "id": 91,
            "dept_id": 10,
            "dept_name": "技术发展部",
            "new_deadline": "2027-01-15",
            "new_freq": "monthly",
            "new_criteria": "补充压测报告",
            "reason": "配合上游联调窗口顺延",
            "attachments": [{"id": 501, "file_name": "窗口通知单.txt"}],
        }
    ]
    acts_chg = task_actions.build_my_actions(
        {"id": 41, "stage": "active"},
        dept_lines,
        steps_chg,
        changes_out,
        [],
        [],
        caller="lidehui",
        dept_roles_me={10},
        member_depts={10},
    )
    assert len(acts_chg) == 1
    cs = acts_chg[0]["change_summary"]
    assert cs["new_deadline"] == "2027-01-15"
    assert cs["new_freq_label"] == "按月"
    assert cs["new_criteria"] == "补充压测报告"
    assert cs["reason"] == "配合上游联调窗口顺延"
    assert acts_chg[0]["attachments"] == [{"id": 501, "file_name": "窗口通知单.txt"}]

    dept_lines_rep = [
        {
            **dept_lines[0],
            "history_reports": [
                {
                    "id": 301,
                    "progress_note": "正在推进中，一切正常",
                    "report_status": "推进中",
                    "progress_pct": 50,
                    "check": {"has_issue": True, "category": "空话套话", "opinion": "缺少量化进展"},
                    "attachments": [{"id": 502, "file_name": "现场巡检纪要.pdf"}],
                }
            ],
        }
    ]
    steps_rep = [
        {
            "id": 603,
            "stage": "report",
            "step_group": "branch",
            "dept_id": 10,
            "report_id": 301,
            "round": 1,
            "step_no": 1,
            "role": "dept_head",
            "approver": "lidehui",
            "kind": "approve",
            "status": "active",
        }
    ]
    acts_rep = task_actions.build_my_actions(
        {"id": 41, "stage": "active"},
        dept_lines_rep,
        steps_rep,
        [],
        [],
        [],
        caller="lidehui",
        dept_roles_me={10},
        member_depts={10},
    )
    assert len(acts_rep) == 1
    assert acts_rep[0]["report_check"]["category"] == "空话套话"
    assert acts_rep[0]["attachments"] == [{"id": 502, "file_name": "现场巡检纪要.pdf"}]

    # 2) cockpit.sup_cockpit_qa：非法 dept_id 返回 400；kpiMode="overdue" 与驾驶舱口径一致且剔除已归档任务
    fake_slice = {
        "scope_type": "company",
        "departments": [{"id": 10, "name": "技术发展部"}],
        "categories": [{"id": 1, "name": "周月会部署任务"}],
        "bounds": {"today": "2026-11-27", "month_end": "2026-11-30"},
        "tasks": [
            {
                "id": 1,
                "code": "GQAOVERDUE01",
                "title": "整单超期事项",
                "category_id": 1,
                "category_name": "周月会部署任务",
                "l1_name": "",
                "l2_name": "",
                "l3_name": "",
                "resp_dept_ids": [10],
                "coop_dept_ids": [],
                "resp_dept_label": "技术发展部",
                "coop_dept_label": "",
                "resp_branches": [{"dept_id": 10, "dept_name": "技术发展部", "overdue": False, "executor": "liwenxin"}],
                "coop_branches": [],
                "deadline": "2026-11-20",
                "status": "推进中",
                "done": False,
                "overdue": True,
                "overdue_resp_depts": [],
                "coop_lag_depts": [],
                "progress_pct": 60,
                "coop_progress_pct": None,
                "progress": "60%",
                "is_my_lead": True,
            },
            {
                "id": 2,
                "code": "GQAARCHIVED2",
                "title": "已归档旧事项",
                "category_id": 1,
                "category_name": "周月会部署任务",
                "l1_name": "",
                "l2_name": "",
                "l3_name": "",
                "resp_dept_ids": [10],
                "coop_dept_ids": [],
                "resp_dept_label": "技术发展部",
                "coop_dept_label": "",
                "resp_branches": [],
                "coop_branches": [],
                "deadline": "2026-11-10",
                "status": "已归档",
                "done": True,
                "overdue": True,
                "overdue_resp_depts": [],
                "coop_lag_depts": [],
                "progress_pct": 100,
                "coop_progress_pct": None,
                "progress": "100%",
                "is_my_lead": True,
            },
        ],
    }
    with patch.object(cockpit, "_require_user", return_value=("yikedeng", None)), \
         patch.object(cockpit, "_collect_cockpit_slice", return_value=fake_slice):
        bad_qa = asyncio.run(
            cockpit.sup_cockpit_qa(_FakeReq(json_body={"question": "有多少项？", "scope": "dept", "dept_id": "bad"}))
        )
        assert bad_qa.status_code == 400

        captured_payload = {}

        def _fake_qa_llm(_sys_p, usr_p, **_kw):
            captured_payload.update(json.loads(usr_p))
            return {"answer": "当前有 1 项超期 `[GQAOVERDUE01]`。", "cited_codes": ["GQAOVERDUE01"]}

        with patch.object(cockpit, "call_gateway_json", side_effect=_fake_qa_llm):
            ok_qa = asyncio.run(
                cockpit.sup_cockpit_qa(
                    _FakeReq(json_body={"question": "请汇总当前卡片任务", "filter": {"kpiMode": "overdue"}})
                )
            )
        assert ok_qa["ok"] is True
        assert [t["code"] for t in captured_payload["ledger_tasks"]] == ["GQAOVERDUE01"]

    # 3) mreports.sup_mreport_export 未提交草稿动态同步新增任务与统计句 + sup_mreport_urge_batch 过滤停用部门
    eng = _make_full_sqlite_engine()
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO departments (id, name, enabled, sort_no) VALUES (30, '已停用历史部门', 0, 9)"))
        conn.execute(text("INSERT INTO sup_mreport_issues (id, month) VALUES (2, '2026-11')"))
        conn.execute(
            text(
                "INSERT INTO sup_mreports (id, issue_id, dept_id, sections, tables, status, version)"
                " VALUES"
                " (11, 2, 10, :secs, :tbs, 'editing', 2),"
                " (12, 2, 30, '{}', '[]', 'draft', 1)"
            ),
            {
                "secs": json.dumps({"上月工作开展情况": "人工撰写的重点总结段落", "本月工作计划": "下月计划"}, ensure_ascii=False),
                "tbs": json.dumps(
                    [
                        {
                            "name": "一、本部门主办重点工作开展情况表",
                            "role_kind": "resp",
                            "columns": ["任务编号", "任务内容", "工作进展"],
                            "rows": [{"_code": "GMRLIVE00001", "任务编号": "GMRLIVE00001", "任务内容": "旧标题", "工作进展": "人工精修进展85%"}],
                        }
                    ],
                    ensure_ascii=False,
                ),
            },
        )
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, assign_date, title, stage, status, deadline, included)"
                " VALUES"
                " (51, 1, 51, 51, 'GMRLIVE00001', '2026-11-05', '存量主办任务', 'active', '推进中', '2026-11-28', 1),"
                " (52, 1, 52, 52, 'GMRLIVE00002', '2026-11-18', '期次发起后新增任务', 'active', '推进中', '2026-11-30', 1)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id, kind, executor, deadline, freq, line_status, progress_note)"
                " VALUES"
                " (51, 10, 'resp', 'liwenxin', '2026-11-28', 'weekly', 'active', '台账原始进展'),"
                " (52, 10, 'resp', 'liwenxin', '2026-11-30', 'weekly', 'active', '新增任务实时进展')"
            )
        )

    with patch.object(auth_org, "engine", eng), \
         patch.object(mreports, "engine", eng), \
         patch.object(mreports, "_require_inspector", return_value=("yikedeng", None)), \
         patch.object(mreports, "_require_user", return_value=("yikedeng", None)), \
         patch.object(mreports, "_is_inspector", return_value=True):
        urge_res = asyncio.run(mreports.sup_mreport_urge_batch(_FakeReq(json_body={"month": "2026-11"})))
        assert urge_res["urged_count"] == 1
        with eng.connect() as conn:
            u11 = conn.execute(text("SELECT urged_at FROM sup_mreports WHERE id = 11")).scalar()
            u12 = conn.execute(text("SELECT urged_at FROM sup_mreports WHERE id = 12")).scalar()
            assert u11 and "T" in u11
            assert u12 is None, "已停用部门的残留月报记录不得计入催办"

        exp_docx = mreports.sup_mreport_export(11, _FakeReq())
        doc = docx.Document(io.BytesIO(exp_docx.body))
        full_text = "\n".join(p.text for p in doc.paragraphs)
        assert "上月月度会及临时部署重点工作2项" in full_text
        assert "（详见附表）" in full_text
        assert "人工撰写的重点总结段落" in full_text
        t0_cells = [cell.text for row in doc.tables[0].rows for cell in row.cells]
        assert "GMRLIVE00001" not in t0_cells, "公文五列附表严禁裸露内部 12 位任务编号"
        assert "存量主办任务" in t0_cells
        assert "人工精修进展85%" in t0_cells
        assert "期次发起后新增任务" in t0_cells
        assert "新增任务实时进展" in t0_cells

    # 4) QaDrawer 回复正文支持 Markdown 加粗（**文本** -> <strong>）与列表换行渲染，杜绝裸露 ** 星号
    qadrawer_src = (REPO_ROOT / "plugin/dsh-web-supervision/src/features/cockpit/QaDrawer.jsx").read_text(encoding="utf-8")
    assert "export function renderQaMarkdown(" in qadrawer_src
    assert "renderQaMarkdown(turn.answer" in qadrawer_src
    assert "<strong" in qadrawer_src


