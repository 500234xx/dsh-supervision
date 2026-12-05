"""智慧督办 2.1 核心升级契约单测：
1. 品牌对齐「渝电小信」（支持环境变量动态覆盖）；
2. 零外部组织树依赖（底座 orgs=[], companies=[]）下：督办成员与归口配置表（sup_members）按人直编、
   标准 Excel 模板一键下载与批量导入、立项派单流转、驾驶舱按 unit_tag / dept_tag 精准聚合与「待分配归口」兜底；
3. 纪要识文支持 .ofd 与扫描版无文本层 PDF 联动底座开放网关 /doc/extract + /doc/convert(png_pages) + /vision/ocr，
   以及外部视觉服务返回 503 时向前端返回清晰中文提示；
4. 跨场景会议纪要立项接收契约（JSON text 导入 & 前端 dsh.scenario.intent / create_from_minutes 监听并清理缓存）。
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook, load_workbook
from sqlalchemy import create_engine, text

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_DIR = REPO_ROOT / "service"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

os.environ.setdefault("JUPYTERHUB_API_URL", "http://127.0.0.1:59997/hub/api")
os.environ.setdefault("DSH_PUBLIC_ORIGIN", "http://127.0.0.1:31081")
os.environ.setdefault("DSH_SUPERVISION_API_TOKEN", "test-sup-21-token")
os.environ.setdefault("DSH_PLATFORM_SECRET", "test-sup-21-secret")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DSH_SUPERVISION_SCHEDULER", "0")

from app import ai_assist, auth_org, cockpit, doc_extract, tasks_flow  # noqa: E402


class _FakeUpload:
    def __init__(self, filename: str, content: bytes):
        self.filename = filename
        self._content = content

    async def read(self) -> bytes:
        return self._content


class _FakeReq:
    def __init__(
        self,
        *,
        method: str = "GET",
        json_body=None,
        form_data: dict | None = None,
        query_params: dict | None = None,
        headers: dict | None = None,
    ):
        self.method = method
        self._json = json_body
        self._form = form_data or {}
        self.query_params = query_params or {}
        base_headers = {"origin": "http://127.0.0.1:31081", "host": "127.0.0.1:31081"}
        if form_data is not None:
            base_headers["content-type"] = "multipart/form-data; boundary=---sup21"
        elif json_body is not None:
            base_headers["content-type"] = "application/json"
        if headers:
            base_headers.update(headers)
        self.headers = base_headers
        self.cookies = {}

    async def json(self):
        if self._json is None:
            raise ValueError("no json")
        return self._json

    async def form(self):
        return self._form


def _make_v21_engine():
    eng = create_engine("sqlite:///:memory:")
    with eng.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE sup_settings (key TEXT PRIMARY KEY, value TEXT, updated_by TEXT, updated_at TEXT)"
            )
        )
        conn.execute(text("CREATE TABLE platform_roles (role TEXT, username TEXT)"))
        conn.execute(
            text(
                "CREATE TABLE departments ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL,"
                " enabled BOOLEAN DEFAULT 1, company_id TEXT DEFAULT '',"
                " company_name TEXT DEFAULT '', isc_org_id TEXT DEFAULT '',"
                " isc_org_path TEXT DEFAULT '', parent_id INTEGER, sort_no INTEGER DEFAULT 100)"
            )
        )
        conn.execute(
            text("CREATE TABLE user_departments (username TEXT PRIMARY KEY, dept_id INTEGER)")
        )
        conn.execute(
            text(
                "CREATE TABLE dept_roles ("
                " dept_id INTEGER, role TEXT, username TEXT, PRIMARY KEY (dept_id, role))"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_members ("
                " username TEXT PRIMARY KEY, display_name TEXT NOT NULL DEFAULT '',"
                " unit_tag TEXT NOT NULL DEFAULT '', dept_tag TEXT NOT NULL DEFAULT '',"
                " roles TEXT NOT NULL DEFAULT '[]', updated_by TEXT NOT NULL DEFAULT '',"
                " updated_at TEXT NOT NULL DEFAULT '')"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_categories ("
                " id INTEGER PRIMARY KEY, name TEXT, code TEXT, enabled BOOLEAN,"
                " sort_no INTEGER, in_cockpit_chart BOOLEAN, config TEXT)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_categories VALUES (1, '周月会部署任务', 'ZYH', 1, 1, 1, :cfg)"
            ),
            {
                "cfg": json.dumps(
                    {
                        "fields": {
                            "standard": True,
                            "progress_pct": True,
                            "dept_head": True,
                            "lead_leader": True,
                            "issue_leader": True,
                        },
                        "in_cockpit_chart": True,
                        "default_freq": "weekly",
                    }
                )
            },
        )
        conn.execute(
            text(
                "CREATE TABLE sup_l1_l2_dict ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, l1_name TEXT, l2_name TEXT,"
                " l3_name TEXT DEFAULT '', sort_no INTEGER, created_by TEXT, updated_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_tasks ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, category_id INTEGER, seq INTEGER, seq_no INTEGER,"
                " code TEXT, assign_date TEXT, title TEXT,"
                " l1_name TEXT, l2_name TEXT, l3_name TEXT, classify TEXT, extra TEXT,"
                " dept_id INTEGER, dept_admin TEXT, dept_head TEXT, lead_leader TEXT,"
                " issue_leader TEXT, issue_leaders TEXT, lead_eq_issue BOOLEAN,"
                " principal TEXT, executor TEXT, accept_criteria TEXT, feedback_freq TEXT,"
                " deadline TEXT, progress TEXT, progress_pct REAL, coop_progress_pct REAL,"
                " overdue_resp_depts TEXT, coop_lag_depts TEXT,"
                " status TEXT, stage TEXT, score TEXT, included BOOLEAN, remark TEXT,"
                " created_by TEXT, created_at TEXT, activated_at TEXT, archived_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_task_depts ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER,"
                " kind TEXT, dept_admin TEXT, supervisor_head TEXT, dept_head TEXT,"
                " lead_leader TEXT, lead_leaders TEXT, executor TEXT,"
                " standard TEXT, accept_criteria TEXT, deadline TEXT, freq TEXT, feedback_freq TEXT,"
                " status TEXT, line_status TEXT, progress_pct REAL, progress_note TEXT,"
                " report_status TEXT, score TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_reports ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER,"
                " period_kind TEXT, period_start TEXT, period_end TEXT, status TEXT,"
                " late BOOLEAN, report_status TEXT, progress_note TEXT, progress_pct REAL,"
                " delay_note TEXT, offline_reported BOOLEAN DEFAULT 0, no_progress BOOLEAN DEFAULT 0,"
                " submitted_by TEXT, submitted_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_report_checks ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, report_id INTEGER, task_id INTEGER,"
                " has_issue BOOLEAN, reason TEXT, raw TEXT, checked_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_steps ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, stage TEXT,"
                " report_id INTEGER, dept_id INTEGER, step_group TEXT, round INTEGER,"
                " step_no INTEGER, role TEXT, approver TEXT, kind TEXT, status TEXT,"
                " score TEXT, comment TEXT, acted_at TEXT, created_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_directives ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, author TEXT,"
                " role TEXT, text TEXT, created_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_directive_targets ("
                " directive_id INTEGER, username TEXT, target_role TEXT, acked_at TEXT,"
                " PRIMARY KEY (directive_id, username))"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_changes ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, dept_id INTEGER,"
                " applicant TEXT, new_standard TEXT, new_deadline TEXT, new_freq TEXT,"
                " reason TEXT, status TEXT, created_at TEXT, decided_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_assessments ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER,"
                " note TEXT, file_name TEXT, file_data TEXT,"
                " status TEXT, created_by TEXT, created_at TEXT, decided_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_imports ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, category_id INTEGER,"
                " default_issue_leaders TEXT DEFAULT '[]',"
                " filename TEXT, normalized TEXT, raw_text TEXT, candidates TEXT, status TEXT,"
                " created_by TEXT, created_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_mreport_issues ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, month TEXT, template_id INTEGER,"
                " created_by TEXT, created_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_mreports ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, issue_id INTEGER, dept_id INTEGER,"
                " status TEXT, urged_at TEXT, submitted_by TEXT, submitted_at TEXT,"
                " sections TEXT, tables TEXT, created_at TEXT)"
            )
        )
    return eng


def test_brand_default_yudian_xiaoxin():
    """默认品牌名升级为「渝电小信」且无旧品牌字样残留。"""
    assert auth_org.PRODUCT_NAME == "渝电小信"
    assert cockpit.PRODUCT_NAME == "渝电小信"


def test_zero_org_tree_members_excel_import_and_cockpit_unit_dept_aggregation():
    """底座返回 orgs=[]、companies=[] 且人员无部门字段时，纯靠督办内部配置与 Excel 导入 100% 闭环运转。"""
    eng = _make_v21_engine()
    empty_org_pdir = {
        "companies": [],
        "orgs": [],
        "users": [
            {"username": "adm_root", "real_name": "陈管理", "enabled": True},
            {"username": "ldr_wang", "real_name": "王分管", "enabled": True},
            {"username": "head_li", "real_name": "李主任", "enabled": True},
            {"username": "exec_zhao", "real_name": "赵工", "enabled": True},
            {"username": "insp_sun", "real_name": "孙专责", "enabled": True},
            {"username": "unassigned_zhou", "real_name": "周新员", "enabled": True},
        ],
    }
    users_dir = {u["username"]: True for u in empty_org_pdir["users"]}

    with (
        patch.object(auth_org, "engine", eng),
        patch.object(cockpit, "engine", eng),
        patch.object(tasks_flow, "engine", eng),
        patch.object(auth_org, "_platform_directory", return_value=empty_org_pdir),
        patch.object(auth_org, "_users_directory", return_value=users_dir),
        patch.object(auth_org, "_is_admin", side_effect=lambda u: u == "adm_root"),
        patch.object(auth_org, "_identify", return_value=("adm_root", "browser")),
    ):
        # 1) 标准 Excel 模板一键下载（校验五列表头）
        tpl_resp = auth_org.admin_members_template(_FakeReq())
        assert tpl_resp.status_code == 200
        wb_tpl = load_workbook(io.BytesIO(tpl_resp.body))
        headers = [c.value for c in wb_tpl.worksheets[0][1]]
        assert headers == ["账号", "姓名", "所属单位", "业务归口部门", "督办角色"]

        # 2) 批量导入「账号 | 姓名 | 所属单位 | 业务归口部门 | 督办角色」Excel
        wb_imp = Workbook()
        ws = wb_imp.active
        ws.append(["账号", "姓名", "所属单位", "业务归口部门", "督办角色"])
        ws.append(["insp_sun", "孙专责", "国网重庆信通公司", "综合管理部", "督办专责"])
        ws.append(["ldr_wang", "王分管", "国网重庆信通公司", "数字化专班", "分管领导"])
        ws.append(["head_li", "李主任", "国网重庆信通公司", "数字化专班", "部门负责人"])
        ws.append(["exec_zhao", "赵工", "国网重庆信通公司", "数字化专班", "承办人"])
        buf = io.BytesIO()
        wb_imp.save(buf)

        imp_res = asyncio.run(
            auth_org.admin_members_import(
                _FakeReq(
                    method="POST",
                    form_data={"file": _FakeUpload("members.xlsx", buf.getvalue())},
                )
            )
        )
        assert imp_res["ok"] is True
        assert imp_res["imported"] == 4
        assert set(imp_res["created_depts"]) == {"综合管理部", "数字化专班"}

        # 3) 按人员直接编辑角色与归口标签（PUT /api/admin/members/{username}）
        up_res = asyncio.run(
            auth_org.admin_upsert_member(
                "adm_root",
                _FakeReq(
                    method="PUT",
                    json_body={
                        "display_name": "陈管理",
                        "unit_tag": "国网重庆信通公司",
                        "dept_tag": "综合管理部",
                        "roles": ["principal", "sup_admin"],
                    },
                ),
            )
        )
        assert up_res["ok"] is True
        assert "主要负责人" in up_res["member"]["roles_zh"]

        # 4) 核验名录与成员表：未配归口人员（unassigned_zhou）标记为「待分配归口」且绝不崩溃
        snap = auth_org.admin_list_members(_FakeReq())
        by_u = {m["username"]: m for m in snap["members"]}
        assert by_u["exec_zhao"]["unit_tag"] == "国网重庆信通公司"
        assert by_u["exec_zhao"]["dept_tag"] == "数字化专班"
        assert by_u["unassigned_zhou"]["dept_display"] == "待分配归口"

        # 5) 核验驾驶舱聚合：按 unit_tag / dept_tag 精准汇总，且无归口任务自动归入「待分配归口」
        org = auth_org._org_map()
        spec_dept = next(d for d in org["departments"] if d["name"] == "数字化专班")
        with eng.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, assign_date, title,"
                    " issue_leader, issue_leaders, deadline, status, stage, included, created_by, created_at)"
                    " VALUES"
                    " (101, 1, 1, 1, 'T21Assigned01', '2026-12-01', '完成主网态势感知联调', 'adm_root', '[\"adm_root\"]', '2026-12-25', '推进中', 'active', 1, 'insp_sun', '2026-12-01'),"
                    " (102, 1, 2, 2, 'T21Unassign02', '2026-12-01', '历史迁移待归口任务', 'adm_root', '[\"adm_root\"]', '2026-12-28', '推进中', 'active', 1, 'insp_sun', '2026-12-01')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, lead_leader, lead_leaders, executor, deadline, freq, status, line_status)"
                    " VALUES (101, :did, 'resp', 'head_li', 'ldr_wang', '[\"ldr_wang\"]', 'exec_zhao', '2026-12-25', 'weekly', '推进中', 'active')"
                ),
                {"did": spec_dept["id"]},
            )

        ds = cockpit.sup_cockpit_dataset(_FakeReq())
        assert ds["product_name"] == "渝电小信"
        dept_sum = {r["dept_tag"]: r for r in ds["dept_summary"]}
        assert dept_sum["数字化专班"]["resp_total"] == 1
        assert dept_sum["数字化专班"]["unit_tag"] == "国网重庆信通公司"
        assert dept_sum["待分配归口"]["resp_total"] == 1

        unit_sum = {r["unit_tag"]: r for r in ds["unit_summary"]}
        assert unit_sum["国网重庆信通公司"]["resp_total"] == 1
        assert unit_sum["待分配归口"]["resp_total"] == 1


def test_ofd_and_scanned_pdf_open_gateway_ocr_and_503_fail_loud(monkeypatch):
    """纪要识文：.ofd 与无文本层扫描件 PDF 自动联动 /doc/convert(png_pages) + /vision/ocr，503 时返回清晰中文提示。"""
    assert doc_extract.is_doc_name("总经理办公会纪要.ofd") is True

    calls: list[str] = []

    class _Resp:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload, ensure_ascii=False)

        def json(self):
            return self._payload

    def _mock_post_ok(url: str, *, headers=None, json=None, timeout=90):
        calls.append(url)
        if url.endswith("/doc/extract"):
            return _Resp(200, {"ok": True, "markdown": ""})
        if url.endswith("/doc/convert"):
            assert (json or {}).get("target_format") == "png_pages"
            return _Resp(200, {"ok": True, "pages": [{"content_base64": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAAB"}]})
        if url.endswith("/vision/ocr"):
            return _Resp(200, {"ok": True, "text": "会议决定：请数字化专班于12月20日前完成电网调度数据对账。"})
        raise AssertionError(f"unexpected url: {url}")

    # 验证未显式配 DSH_OPEN_API_URL 时默认回退 ${PLATFORM_INTERNAL_URL}/api/open/v1
    monkeypatch.delenv("DSH_OPEN_API_URL", raising=False)
    monkeypatch.setenv("DSH_PLATFORM_INTERNAL_URL", "http://platform-internal:8000")
    monkeypatch.setattr(doc_extract.httpx, "post", _mock_post_ok)

    ofd_text = doc_extract.extract_text("专题公文纪要.ofd", b"OFD-BINARY-MOCK")
    assert "数字化专班" in ofd_text
    assert "http://platform-internal:8000/api/open/v1/doc/convert" in calls
    assert "http://platform-internal:8000/api/open/v1/vision/ocr" in calls

    # 验证扫描版无文本层 PDF 同样自动走 /doc/convert + /vision/ocr
    calls.clear()
    monkeypatch.setattr(doc_extract, "_extract_local_office_or_pdf", lambda ext, data: "")
    pdf_text = doc_extract.extract_text("扫描版会议纪要.pdf", b"%PDF-1.4-SCANNED")
    assert "电网调度数据对账" in pdf_text
    assert any(u.endswith("/vision/ocr") for u in calls)

    # 验证外部 vision 未配置返回 503 时，sup_import_create 向前端返回 HTTP 503 清晰中文错误
    def _mock_post_503(url: str, *, headers=None, json=None, timeout=90):
        if url.endswith("/doc/extract"):
            return _Resp(200, {"ok": True, "markdown": ""})
        if url.endswith("/doc/convert"):
            return _Resp(200, {"ok": True, "pages": ["iVBORw0KGgoAAAANSUhEUgAAAAEAAAAB"]})
        return _Resp(503, {"error": "外部视觉模型节点未配置"})

    monkeypatch.setattr(doc_extract.httpx, "post", _mock_post_503)
    eng = _make_v21_engine()
    with (
        patch.object(auth_org, "engine", eng),
        patch.object(tasks_flow, "engine", eng),
        patch.object(auth_org, "_is_admin", return_value=True),
        patch.object(auth_org, "_identify", return_value=("adm_root", "browser")),
    ):
        resp_503 = asyncio.run(
            tasks_flow.sup_import_create(
                _FakeReq(
                    method="POST",
                    form_data={
                        "category_id": "1",
                        "file": _FakeUpload("扫描件纪要.ofd", b"OFD-SCANNED"),
                    },
                )
            )
        )
    assert resp_503.status_code == 503
    err_msg = json.loads(resp_503.body)["error"]
    assert "vision/ocr" in err_msg and "503" in err_msg


def test_cross_scenario_create_from_minutes_contract():
    """验证跨场景「智能会议纪要」定稿推送立项契约（后端 JSON text 导入 + 前端意图监听与清理）。"""
    eng = _make_v21_engine()
    with (
        patch.object(auth_org, "engine", eng),
        patch.object(tasks_flow, "engine", eng),
        patch.object(ai_assist, "engine", eng),
        patch.object(auth_org, "_is_admin", return_value=True),
        patch.object(auth_org, "_identify", return_value=("adm_root", "browser")),
    ):
        resp = asyncio.run(
            tasks_flow.sup_import_create(
                _FakeReq(
                    method="POST",
                    json_body={
                        "category_id": 1,
                        "filename": "周例会智能纪要定稿.md",
                        "text": "一、请数字化专班牵头完成智能督办跨场景联调，12月22日前报送结果。",
                    },
                )
            )
        )
    assert resp.status_code == 201
    res = json.loads(resp.body)
    assert res["id"] > 0
    assert res["kind"] == "doc"
    assert "跨场景联调" in res["text"]

    provider_src = (REPO_ROOT / "plugin/dsh-web-supervision/src/app/DataProvider.jsx").read_text(encoding="utf-8")
    drawer_src = (
        REPO_ROOT / "plugin/dsh-web-supervision/src/features/create-import/ImportDrawer.jsx"
    ).read_text(encoding="utf-8")
    assert "dsh.scenario.intent" in provider_src
    assert "dsh:scenario-intent" in provider_src
    assert "create_from_minutes" in provider_src
    assert "removeItem('dsh.scenario.intent')" in provider_src
    assert ".ofd" in drawer_src
