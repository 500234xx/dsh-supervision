"""真机走查缺陷清零回归单测套件（SQLite 内存库严格约束 + 异常台账工作簿内存构造验证）。

覆盖验证：
1. P0 · PATCH /api/supervision/tasks/{id}（sup_update_task）扩展字段 extra 与支线执行人 executor
   参数解耦回归：在 sup_tasks.extra NOT NULL 严格约束下，同时传 extra={"risk_level": "一级"} 且
   ① executor=None（未指派执行人）、② executor="liwenxin"（已指派执行人）均返回 200 且 extra JSON 完整无损；
2. P1 · 带合并大标题空行、基层同义表头与外部未知处室的异常汇总表 Excel 容错与拦截：
   准确识别「主办单位 / 协办单位 / 要求时限」同义词表头、映射简称（通信中心 / 技发部 / 平台中心）、
   捕获未知协办单位「市建筑设计研究院」，未消解前 POST /imports/{id}/confirm 硬拦截返回 HTTP 400（零入库），
   消解未知单位后再次确认成功入库；
3. 交互加固与 1.0.4 构建产物同步校验：Combobox Escape capture 防穿透、TodoView「我承办的在办事项」折叠分组、
   ImportDrawer / CandidateList 未知单位胶囊清理与编译产物 lib/client.js 一致性。
"""
import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, event, text

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_DIR = REPO_ROOT / "service"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

os.environ.setdefault("JUPYTERHUB_API_URL", "http://hub:8081/hub/api")
os.environ.setdefault("DSH_PUBLIC_ORIGIN", "https://dsh.500234.cn")
os.environ.setdefault("DSH_SUPERVISION_API_TOKEN", "unit-test-token")
os.environ.setdefault("DSH_PLATFORM_SECRET", "unit-test-secret")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DSH_SUPERVISION_SCHEDULER", "0")
os.environ.setdefault("DSH_SUPERVISION_TEST_HOOKS", "1")

from app import auth_org  # noqa: E402
from app import main as app_main  # noqa: E402
from app import tasks_flow  # noqa: E402


class _FakeUploadFile:
    def __init__(self, filename: str, data: bytes):
        self.filename = filename
        self._data = data

    async def read(self) -> bytes:
        return self._data


class _FakeReq:
    def __init__(self, *, json_body=None, form_data=None, query_params=None, headers=None, cookies=None):
        self._json = json_body
        self._form = form_data or {}
        self.query_params = query_params or {}
        self.headers = headers or {"origin": "https://dsh.500234.cn"}
        self.cookies = cookies or {}

    async def json(self):
        if self._json is None:
            raise ValueError("empty json")
        return self._json

    async def form(self):
        return self._form


def _unwrap_response(res):
    status = getattr(res, "status_code", 200)
    if isinstance(res, dict):
        return 200, res
    body_bytes = getattr(res, "body", b"")
    data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
    return status, data


def _make_strict_sqlite_engine():
    eng = create_engine("sqlite:///:memory:")

    @event.listens_for(eng, "connect")
    def _reg_funcs(dbapi_conn, _rec):
        dbapi_conn.create_function("now", 0, lambda: "2026-11-29T15:00:00")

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
        # 注意：extra TEXT NOT NULL 严格复刻 PostgreSQL sup_tasks.extra NOT NULL 约束
        conn.execute(text("""
            CREATE TABLE sup_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT, category_id INTEGER, seq INTEGER, seq_no INTEGER,
                code TEXT UNIQUE, assign_date TEXT, title TEXT,
                l1_name TEXT, l2_name TEXT, l3_name TEXT, classify TEXT,
                extra TEXT NOT NULL DEFAULT '{}',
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
                new_criteria TEXT, new_deadline TEXT, new_freq TEXT,
                reason TEXT, status TEXT, submitted_by TEXT, submitted_at TEXT, decided_at TEXT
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
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, task_code TEXT, dept_id INTEGER,
                ref_kind TEXT, ref_id INTEGER, entity_type TEXT, entity_id INTEGER,
                file_name TEXT, mime_type TEXT, file_size INTEGER,
                content_b64 TEXT, uploaded_by TEXT, created_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_task_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT, dept_id INTEGER,
                code_a TEXT, code_b TEXT, reason TEXT,
                created_by TEXT, created_at TEXT,
                UNIQUE(code_a, code_b)
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_imports (
                id INTEGER PRIMARY KEY AUTOINCREMENT, category_id INTEGER, created_by TEXT,
                filename TEXT, normalized TEXT, candidates TEXT, status TEXT, created_at TEXT
            )
        """))

        conn.execute(text("""
            INSERT INTO platform_roles (role, username) VALUES ('inspector', 'yikedeng')
        """))
        conn.execute(text("""
            INSERT INTO departments (id, name, isc_org_id, enabled, sort_no) VALUES
              (10, '技术发展部', 'o10', 1, 1),
              (20, '通信建设运维中心', 'o20', 1, 2),
              (30, '数字平台架构中心', 'o30', 1, 3)
        """))
        conn.execute(text("""
            INSERT INTO sup_categories (id, name, code, enabled, sort_no, in_cockpit_chart, config)
            VALUES (1, '迎峰度冬保供专项任务', 'YFDD', 1, 1, 1, :cfg)
        """), {
            "cfg": json.dumps({
                "fields": {
                    "assign_date": True,
                    "l1_l2_l3": True,
                    "coop_depts": True,
                    "standard": True,
                    "progress_pct": True,
                    "supervisor_head": True,
                    "dept_head": True,
                    "lead_leader": True,
                    "issue_leader": True,
                    "remark": True,
                },
                "default_freq": "weekly",
                "in_cockpit_chart": True,
                "sources": ["upload", "sheet", "manual"],
                "custom_fields": [
                    {"key": "risk_level", "label": "保供风险等级", "type": "select", "options": ["一级", "二级", "三级"]}
                ],
            }, ensure_ascii=False)
        })
    return eng


def _fake_org_map():
    return {
        "principal": "heyingchun",
        "inspectors": ["yikedeng"],
        "departments": [
            {
                "id": 10,
                "name": "技术发展部",
                "isc_org_id": "o10",
                "enabled": True,
                "admin": "lidehui",
                "head": "lidehui",
                "leaders": ["hechuang"],
            },
            {
                "id": 20,
                "name": "通信建设运维中心",
                "isc_org_id": "o20",
                "enabled": True,
                "admin": "liyou",
                "head": "liyou",
                "leaders": ["hechuang"],
            },
            {
                "id": 30,
                "name": "数字平台架构中心",
                "isc_org_id": "o30",
                "enabled": True,
                "admin": "zhangsan",
                "head": "zhangsan",
                "leaders": ["hechuang"],
            },
        ],
    }


def test_patch_task_preserves_extra_json_for_unassigned_and_assigned_executor():
    """回归验证 P0：PATCH /api/supervision/tasks/{id} 同时更新 extra 与 resp_depts 时，
    在 executor=None 与 executor='liwenxin' 两种场景均返回 200 且 extra JSON 不被覆盖或触发 500。
    """
    eng = _make_strict_sqlite_engine()
    patch_route = next(
        r for r in app_main.app.routes
        if r.path == "/api/supervision/tasks/{task_id}" and "PATCH" in r.methods
    )
    get_route = next(
        r for r in app_main.app.routes
        if r.path == "/api/supervision/tasks/{task_id}" and "GET" in r.methods
    )

    with patch.object(tasks_flow, "engine", eng), \
         patch.object(auth_org, "engine", eng), \
         patch.object(tasks_flow, "_org_map", _fake_org_map), \
         patch.object(auth_org, "_platform_directory", return_value={"orgs": [], "users": []}), \
         patch.object(tasks_flow, "_real_names_map", return_value={}), \
         patch.object(tasks_flow, "_require_inspector", return_value=("yikedeng", None)), \
         patch.object(tasks_flow, "_require_inspector_or_admin", return_value=("yikedeng", None)), \
         patch.object(tasks_flow, "_require_user", return_value=("yikedeng", None)), \
         patch.object(tasks_flow, "_is_inspector", return_value=True):

        # 先立项一条初始未指派执行人的任务
        create_res = asyncio.run(
            tasks_flow.sup_create_task(
                _FakeReq(
                    json_body={
                        "category_id": 1,
                        "title": "开展核心枢纽机房双路电源切换演练",
                        "l1_name": "安全生产",
                        "l2_name": "电力保供",
                        "deadline": "2026-12-20",
                        "issue_leaders": ["heyingchun"],
                        "dept_ids": [10],
                        "extra": {"risk_level": "二级"},
                    }
                )
            )
        )
        c_status, c_body = _unwrap_response(create_res)
        assert c_status == 200 and c_body["ok"] is True
        task_id = c_body["id"]

        # 场景 ①：未指派具体执行人（executor=None）时调用 PATCH /api/supervision/tasks/{id}
        res_unassigned = asyncio.run(
            patch_route.endpoint(
                task_id,
                _FakeReq(
                    json_body={
                        "category_id": 1,
                        "title": "开展核心枢纽机房双路电源切换演练",
                        "extra": {"risk_level": "一级"},
                        "resp_depts": [
                            {
                                "dept_id": 10,
                                "dept_admin": "lidehui",
                                "dept_head": "lidehui",
                                "lead_leaders": ["hechuang"],
                                "executor": None,
                                "deadline": "2026-12-20",
                                "freq": "weekly",
                            }
                        ],
                    }
                ),
            )
        )
        st1, body1 = _unwrap_response(res_unassigned)
        assert st1 == 200 and body1["ok"] is True

        detail1_st, detail1 = _unwrap_response(get_route.endpoint(task_id, _FakeReq()))
        assert detail1_st == 200
        assert detail1["extra"] == {"risk_level": "一级"}
        assert detail1["executor"] == ""

        with eng.connect() as conn:
            row1 = conn.execute(
                text("SELECT extra, executor FROM sup_tasks WHERE id = :i"), {"i": task_id}
            ).mappings().first()
        assert json.loads(row1["extra"]) == {"risk_level": "一级"}
        assert row1["executor"] is None

        # 场景 ②：已指派具体执行人（executor="liwenxin"）时调用 PATCH /api/supervision/tasks/{id}
        res_assigned = asyncio.run(
            patch_route.endpoint(
                task_id,
                _FakeReq(
                    json_body={
                        "category_id": 1,
                        "title": "开展核心枢纽机房双路电源切换演练（已指派）",
                        "extra": {"risk_level": "一级"},
                        "resp_depts": [
                            {
                                "dept_id": 10,
                                "dept_admin": "lidehui",
                                "dept_head": "lidehui",
                                "lead_leaders": ["hechuang"],
                                "executor": "liwenxin",
                                "deadline": "2026-12-22",
                                "freq": "weekly",
                            }
                        ],
                    }
                ),
            )
        )
        st2, body2 = _unwrap_response(res_assigned)
        assert st2 == 200 and body2["ok"] is True

        detail2_st, detail2 = _unwrap_response(get_route.endpoint(task_id, _FakeReq()))
        assert detail2_st == 200
        assert detail2["extra"] == {"risk_level": "一级"}
        assert detail2["executor"] == "liwenxin"

        with eng.connect() as conn:
            row2 = conn.execute(
                text("SELECT extra, executor FROM sup_tasks WHERE id = :i"), {"i": task_id}
            ).mappings().first()
        assert json.loads(row2["extra"]) == {"risk_level": "一级"}
        assert row2["executor"] == "liwenxin"


def test_abnormal_xlsx_synonyms_and_unknown_unit_guard():
    """回归验证 P1：构造带合并大标题空行、基层同义表头与外部未知单位的汇总表 Excel，
    断言识别『主办单位 / 协办单位 / 要求时限』、识别未知协办单位『市建筑设计研究院』并硬拦截发布，
    消解未知单位后成功入库。
    """
    import io
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "基层原始报送汇总表"
    ws.append(["2026年四季度重点工作基层原始汇总表（含顶部合并大标题、空行、部门简称与外部未知单位）", None, None, None, None, None, None])
    ws.merge_cells("A1:G1")
    ws.append([None, None, None, None, None, None, None])
    ws.append(["工作事项名称", "主办单位", "协办单位", "一级分类", "二级分类", "要求时限", "备注说明"])
    ws.append(["完成新办公区会议室投屏与视频会议设备调试", "通信中心", "技发部、平台中心", "企业治理", "综合行政", "2026-12-19", "简称自动映射全称"])
    ws.append(["配合外部设计院完成新机房装修消防图纸复核", "技术发展部", "市建筑设计研究院", "安全生产", "安全管理", "2026-12-26", "含外部未知单位硬拦截"])
    buf = io.BytesIO()
    wb.save(buf)
    xlsx_bytes = buf.getvalue()

    eng = _make_strict_sqlite_engine()
    with patch.object(tasks_flow, "engine", eng), \
         patch.object(tasks_flow, "_org_map", _fake_org_map), \
         patch.object(auth_org, "_platform_directory", return_value={"orgs": [], "users": []}), \
         patch.object(tasks_flow, "_require_inspector", return_value=("yikedeng", None)):

        # 1) 上传异常容错 Excel 样件
        up_res = asyncio.run(
            tasks_flow.sup_import_create(
                _FakeReq(
                    form_data={
                        "category_id": "1",
                        "file": _FakeUploadFile("abnormal_ledger.xlsx", xlsx_bytes),
                    }
                )
            )
        )
        up_status, up_body = _unwrap_response(up_res)
        assert up_status == 201
        import_id = up_body["id"]
        cands = up_body["candidates"]
        assert len(cands) == 2

        # 第 1 条：通信中心 -> 通信建设运维中心(20)，技发部、平台中心 -> 技术发展部(10) + 数字平台架构中心(30)
        assert cands[0]["title"] == "完成新办公区会议室投屏与视频会议设备调试"
        assert cands[0]["resp_dept_ids"] == [20]
        assert cands[0]["dept_names"] == ["通信建设运维中心"]
        assert cands[0]["coop_dept_ids"] == [10, 30]
        assert cands[0]["assist_names"] == ["技术发展部", "数字平台架构中心"]
        assert cands[0]["deadline"] == "2026-12-19"
        assert cands[0]["unresolved_resp_depts"] == []
        assert cands[0]["unresolved_coop_depts"] == []

        # 第 2 条：技术发展部(10) + 未知外部协办单位「市建筑设计研究院」
        assert cands[1]["title"] == "配合外部设计院完成新机房装修消防图纸复核"
        assert cands[1]["resp_dept_ids"] == [10]
        assert cands[1]["dept_names"] == ["技术发展部"]
        assert cands[1]["coop_dept_ids"] == []
        assert cands[1]["unresolved_resp_depts"] == []
        assert cands[1]["unresolved_coop_depts"] == ["市建筑设计研究院"]
        assert cands[1]["deadline"] == "2026-12-26"

        # 2) 未消解未知协办单位「市建筑设计研究院」时直接调用 confirm，必须返回 HTTP 400 硬拦截且零入库
        bad_confirm_res = asyncio.run(
            tasks_flow.sup_import_confirm(
                import_id,
                _FakeReq(json_body={"candidates": cands}),
            )
        )
        bad_st, bad_body = _unwrap_response(bad_confirm_res)
        assert bad_st == 400
        assert "市建筑设计研究院" in bad_body["error"]
        assert "未知单位" in bad_body["error"]

        with eng.connect() as conn:
            task_cnt = conn.execute(text("SELECT COUNT(*) FROM sup_tasks")).scalar()
            imp_st = conn.execute(
                text("SELECT status FROM sup_imports WHERE id = :i"), {"i": import_id}
            ).scalar()
        assert task_cnt == 0
        assert imp_st == "candidates"

        # 3) 消解未知单位（移除外部未知协办或改选合法协办部门）后再次确认发布，应成功入库 2 条任务
        resolved_cands = [
            {**dict(cands[0]), "issue_leaders": ["heyingchun"]},
            {**cands[1], "issue_leaders": ["heyingchun"], "unresolved_coop_depts": []},
        ]
        ok_confirm_res = asyncio.run(
            tasks_flow.sup_import_confirm(
                import_id,
                _FakeReq(json_body={"candidates": resolved_cands}),
            )
        )
        ok_st, ok_body = _unwrap_response(ok_confirm_res)
        assert ok_st == 200 and ok_body["ok"] is True
        assert len(ok_body["created"]) == 2

        with eng.connect() as conn:
            rows = conn.execute(
                text("SELECT title, deadline, dept_id FROM sup_tasks ORDER BY id")
            ).mappings().all()
        assert [(r["title"], r["deadline"], r["dept_id"]) for r in rows] == [
            ("完成新办公区会议室投屏与视频会议设备调试", "2026-12-19", 20),
            ("配合外部设计院完成新机房装修消防图纸复核", "2026-12-26", 10),
        ]


def test_ui_escape_capture_undertaken_collapse_and_bundle_sync():
    assert not (REPO_ROOT / "plugin/dsh-web-supervision/vendor/ui-kit").exists()
    bundle_src = (REPO_ROOT / "plugin/dsh-web-supervision/lib/client.js").read_text(encoding="utf-8")
    assert "stopImmediatePropagation" in bundle_src
    assert "DocumentSurface" in bundle_src

    todo_src = (
        REPO_ROOT / "plugin/dsh-web-supervision/src/features/todo/TodoView.jsx"
    ).read_text(encoding="utf-8")
    assert "待我办理" in todo_src
    assert "我的工作台账" in todo_src
    assert "sup-exec-kpi-ledger" in todo_src
    assert "sup-exec-ledger-stage" in todo_src

    helpers_src = (
        REPO_ROOT / "plugin/dsh-web-supervision/src/lib/helpers.js"
    ).read_text(encoding="utf-8")
    cand_src = (
        REPO_ROOT / "plugin/dsh-web-supervision/src/features/create-import/CandidateList.jsx"
    ).read_text(encoding="utf-8")
    imp_src = (
        REPO_ROOT / "plugin/dsh-web-supervision/src/features/create-import/ImportDrawer.jsx"
    ).read_text(encoding="utf-8")
    assert "unresolved_coop_depts" in helpers_src and "unresolved_resp_depts" in helpers_src
    assert "extractUnresolvedDepts" in cand_src and "sup-unknown-tag" in cand_src
    assert "extractUnresolvedDepts" in imp_src

    bundle_js = (
        REPO_ROOT / "plugin/dsh-web-supervision/lib/client.js"
    ).read_text(encoding="utf-8")
    assert "stopImmediatePropagation" in bundle_js
    assert "sup-unknown-tag" in bundle_js
