"""重点工作督办 v2.2.1（Batch A + Batch B）核心契约单元测试：
1. 纪要头部元数据（主持/出席/请假等）不截断正文；文末抄送仅在进入正文后停止；章节小标题上下文化匹配点名部门而单句无点名仍返回 []；
2. llm._gateway_candidates() 优先推导 DSH_OPEN_API_URL + DSH_SERVICE_TOKEN 为 /llm/v1，且不再硬编码追加 "dsh-default"；
3. 无硬编码部门字典（_DEFAULT_DEPT_ABBREV_MAP == {} / _DEFAULT_DEPT_SHORT_MAP == {}），通用中文简称唯一无歧义派生，GET/PUT /api/admin/org/dept-aliases 在线读写与跨部门重名冲突校验；
4. 前端 api.js 写操作及非 HTML 结构化 JSON 5xx 响应立即阻断跨网关重放，且 JSON 5xx 优先级高于未挂载网关 403/404；
5. Batch A 弱配合机制（assign -> pending_ack -> coop-ack -> coop_acked 零阻塞主流程与周期考核）、变更发起与专责编辑立即撤回在途填报并重开当前周期、驾驶舱任务级本周已办/应办统计（含非末周主动填报）。
"""

import asyncio
import json
import os
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, event, text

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

from app import ai_assist, auth_org, categories, cockpit, db, llm, reports, tasks_flow  # noqa: E402


class _FakeReq:
    def __init__(self, *, method="POST", json_body=None, query_params=None):
        self.method = method
        self._json = json_body or {}
        self.query_params = query_params or {}
        self.headers = {"origin": "https://localhost:8443"}
        self.cookies = {}

    async def json(self):
        return self._json


def _make_v30_engine():
    eng = create_engine("sqlite:///:memory:")

    @event.listens_for(eng, "connect")
    def _reg_funcs(dbapi_conn, _rec):
        dbapi_conn.create_function("now", 0, lambda: "2026-12-07T12:00:00")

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
                updated_at TEXT DEFAULT '2026-12-07',
                created_at TEXT DEFAULT '2026-12-07',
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
                status TEXT DEFAULT '待承接',
                stage TEXT DEFAULT 'pending_accept',
                score TEXT,
                included BOOLEAN DEFAULT 1,
                remark TEXT DEFAULT '',
                created_by TEXT DEFAULT 'yikedeng',
                created_at TEXT DEFAULT '2026-12-07T10:00:00',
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
                line_status TEXT DEFAULT 'pending_assign',
                score TEXT,
                assigned_at TEXT,
                plan_submitted_at TEXT,
                acked_at TEXT,
                acked_by TEXT
            );
            CREATE TABLE sup_steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                stage TEXT NOT NULL,
                report_id INTEGER,
                dept_id INTEGER,
                step_group TEXT NOT NULL DEFAULT 'branch',
                round INTEGER NOT NULL DEFAULT 1,
                step_no INTEGER NOT NULL DEFAULT 1,
                role TEXT NOT NULL,
                approver TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'approve',
                status TEXT NOT NULL DEFAULT 'pending',
                score TEXT,
                comment TEXT DEFAULT '',
                acted_at TEXT,
                created_at TEXT DEFAULT '2026-12-07T10:00:00'
            );
            CREATE TABLE sup_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                period_kind TEXT DEFAULT 'weekly',
                period_start TEXT DEFAULT '2026-12-07',
                period_end TEXT DEFAULT '2026-12-13',
                status TEXT DEFAULT 'open',
                late BOOLEAN DEFAULT 0,
                report_status TEXT DEFAULT '',
                progress_note TEXT DEFAULT '',
                progress_pct REAL,
                delay_note TEXT DEFAULT '',
                submitted_by TEXT,
                submitted_at TEXT,
                created_at TEXT DEFAULT '2026-12-07T10:00:00'
            );
            CREATE TABLE sup_report_checks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                report_id INTEGER NOT NULL,
                has_issue BOOLEAN DEFAULT 0,
                category TEXT DEFAULT '',
                opinion TEXT DEFAULT '',
                created_at TEXT DEFAULT '2026-12-07T10:00:00'
            );
            CREATE TABLE sup_attachments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                task_code TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id INTEGER NOT NULL,
                file_name TEXT NOT NULL,
                mime_type TEXT DEFAULT 'text/plain',
                file_size INTEGER DEFAULT 0,
                file_data TEXT DEFAULT '',
                uploaded_by TEXT DEFAULT '',
                created_at TEXT DEFAULT '2026-12-07T10:00:00'
            );
            CREATE TABLE sup_task_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code_a TEXT NOT NULL,
                code_b TEXT NOT NULL,
                reason TEXT DEFAULT '',
                created_by TEXT DEFAULT '',
                created_at TEXT DEFAULT '2026-12-07T10:00:00'
            );
            CREATE TABLE sup_changes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                new_criteria TEXT,
                new_deadline TEXT,
                new_freq TEXT,
                reason TEXT NOT NULL,
                status TEXT DEFAULT 'flow',
                submitted_by TEXT,
                submitted_at TEXT,
                decided_at TEXT
            );
            CREATE TABLE sup_directives (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                author TEXT NOT NULL,
                role TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at TEXT DEFAULT '2026-12-07T10:00:00'
            );
            CREATE TABLE sup_directive_targets (
                directive_id INTEGER NOT NULL,
                task_id INTEGER NOT NULL,
                username TEXT NOT NULL,
                target_role TEXT NOT NULL,
                acked_at TEXT,
                PRIMARY KEY (directive_id, username)
            );
            CREATE TABLE sup_assessments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                note TEXT NOT NULL,
                file_name TEXT DEFAULT '',
                status TEXT DEFAULT 'flow',
                created_by TEXT,
                created_at TEXT DEFAULT '2026-12-07T10:00:00',
                decided_at TEXT
            );
            CREATE TABLE sup_leader_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                author TEXT NOT NULL,
                target_leaders TEXT NOT NULL DEFAULT '[]',
                summary TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                reply_comment TEXT NOT NULL DEFAULT '',
                replied_by TEXT,
                replied_at TEXT,
                created_at TEXT DEFAULT '2026-12-07T10:00:00'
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
                created_at TEXT DEFAULT '2026-12-07T10:00:00'
            );

            INSERT INTO departments (id, name, enabled, sort_no) VALUES
                (10, '技术发展部', 1, 1),
                (20, '通信建设运维中心', 1, 2),
                (30, '安全监察部', 1, 3);

            INSERT INTO dept_roles (dept_id, role, username) VALUES
                (10, 'head', 'zhangxing'), (10, 'admin', 'huluona'), (10, 'leader', 'daicheng'),
                (20, 'head', 'wangjizhe'), (20, 'admin', 'wulinxia'), (20, 'leader', 'xielujiang'),
                (30, 'head', 'sec_head'), (30, 'admin', 'sec_admin'), (30, 'leader', 'sec_leader');

            INSERT INTO user_departments (username, dept_id) VALUES
                ('denglingli', 10), ('zhangxing', 10),
                ('chenlu', 20), ('wangjizhe', 20),
                ('sec_exec', 30), ('sec_head', 30);

            INSERT INTO platform_roles (role, username) VALUES
                ('principal', 'zhangjinming'),
                ('inspector', 'yikedeng'),
                ('sup_admin', 'dengjunlin');
            """
        )

    with patch.object(categories, "engine", eng):
        categories._seed_presets()
    return eng


def _patch_all(eng):
    fake_users = {
        u: True
        for u in (
            "zhangjinming",
            "daicheng",
            "xielujiang",
            "sec_leader",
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
        )
    }
    fake_names = {
        "zhangjinming": "张津铭",
        "daicheng": "戴诚",
        "xielujiang": "谢禄江",
        "sec_leader": "安监分管",
        "yikedeng": "易剋燈",
        "dengjunlin": "邓钧霖",
        "zhangxing": "张兴",
        "denglingli": "邓灵莉",
        "wangjizhe": "王吉哲",
        "chenlu": "陈露",
        "sec_head": "安监主任",
        "sec_exec": "安监专干",
    }
    st = ExitStack()
    for mod in (db, auth_org, categories, tasks_flow, reports, cockpit, ai_assist):
        if hasattr(mod, "engine"):
            st.enter_context(patch.object(mod, "engine", eng))
    st.enter_context(patch.object(auth_org, "_users_directory", return_value=fake_users))
    st.enter_context(patch.object(auth_org, "_real_names_map", return_value=fake_names))
    st.enter_context(patch.object(tasks_flow, "_real_names_map", return_value=fake_names))
    st.enter_context(patch.object(cockpit, "_real_names_map", return_value=fake_names))
    st.enter_context(patch.object(reports, "_run_qc_jobs_async", lambda *_a, **_kw: None))
    return st


def test_minutes_header_does_not_truncate_and_section_heading_propagates():
    sample = "\n".join(
        [
            "第12次周例会会议纪要",
            "会议时间：2026年12月7日",
            "会议地点：1801会议室",
            "主持：张津铭",
            "出席：戴诚、谢禄江",
            "列席：易剋燈",
            "请假：王吉哲",
            "二、通信建设运维中心重点工作",
            "1. 加快推进冬季骨干光缆及电源防寒特巡并形成问题整改闭环。",
            "2. 完成本年度调度系统演练复盘材料归档。",
            "抄送：公司领导、各相关部门。",
            "此件不公开",
        ]
    )
    segs = ai_assist._parse_verbatim_doc_segments(sample)
    assert len(segs) == 2
    assert "冬季骨干光缆" in segs[0]["text"]
    assert segs[0]["section_heading"] == "二、通信建设运维中心重点工作"
    assert segs[1]["section_heading"] == "二、通信建设运维中心重点工作"

    eng = _make_v30_engine()
    with _patch_all(eng):
        with eng.begin() as conn:
            cat_id = conn.execute(text("SELECT id FROM sup_categories ORDER BY id LIMIT 1")).scalar()
            imp_id = conn.execute(
                text(
                    "INSERT INTO sup_imports (category_id, filename, text, normalized, status, created_by)"
                    " VALUES (:cid, 'minutes.docx', :txt, :norm, 'pending', 'yikedeng') RETURNING id"
                ),
                {
                    "cid": cat_id,
                    "txt": sample,
                    "norm": json.dumps({"kind": "doc", "text": sample}, ensure_ascii=False),
                },
            ).scalar()

        # 单句无点名仍返回 []
        aliases_by_id = {20: {"通信建设运维中心", "通信中心"}}
        assert ai_assist._filter_explicit_depts_in_text([20], segs[0]["text"], aliases_by_id) == []

        mock_llm_rows = [
            {
                "index": 0,
                "title": segs[0]["text"],
                "is_emphasis": False,
                "l1_name": "电力保供",
                "l2_name": "特保期重点举措",
                "l3_name": "",
                "resp_dept_names": ["通信建设运维中心"],
                "coop_dept_names": [],
                "assign_date": "2026-12-07",
                "deadline": "",
            },
            {
                "index": 1,
                "title": segs[1]["text"],
                "is_emphasis": False,
                "l1_name": "通信",
                "l2_name": "通信管理",
                "l3_name": "",
                "resp_dept_names": ["通信建设运维中心"],
                "coop_dept_names": [],
                "assign_date": "2026-12-07",
                "deadline": "",
            },
        ]
        with (
            patch.object(ai_assist, "_require_inspector", return_value=("yikedeng", None)),
            patch.object(ai_assist, "call_gateway_json", return_value=mock_llm_rows),
        ):
            res = asyncio.run(ai_assist.sup_import_ai_extract(imp_id, _FakeReq(json_body={})))
        assert not isinstance(res, JSONResponse)
        assert len(res["candidates"]) == 2
        # 因为所属章节小标题包含「通信建设运维中心」，候选责任部门不被误清零
        assert res["candidates"][0]["resp_dept_ids"] == [20]
        assert res["candidates"][1]["resp_dept_ids"] == [20]


def test_llm_gateway_candidates_open_api_derivation_and_no_default_append():
    clean_env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("DSH_LLM_")
        and k not in ("LITELLM_MASTER_KEY", "DSH_OPEN_API_URL", "DSH_PLATFORM_MODEL", "DSH_DEFAULT_MODEL", "DSH_SERVICE_TOKEN")
    }
    clean_env["DSH_OPEN_API_URL"] = "http://gateway.internal:8000/api/open/v1/"
    clean_env["DSH_SERVICE_TOKEN"] = "svc-tok-abc"
    clean_env["DSH_PLATFORM_MODEL"] = "qwen3-max-custom"
    with patch.dict(os.environ, clean_env, clear=True):
        base_url, api_key, models = llm._gateway_candidates()
    assert base_url == "http://gateway.internal:8000/api/open/v1/llm/v1"
    assert api_key == "svc-tok-abc"
    assert models == ["qwen3-max-custom"]
    assert "dsh-default" not in models


def test_zero_hardcoded_dept_aliases_and_admin_api():
    assert tasks_flow._DEFAULT_DEPT_ABBREV_MAP == {}
    assert tasks_flow._DEFAULT_DEPT_SHORT_MAP == {}

    org_depts = [
        {"id": 10, "name": "技术发展部", "enabled": True},
        {"id": 20, "name": "通信建设运维中心", "enabled": True},
        {"id": 30, "name": "安全监察部", "enabled": True},
        {"id": 40, "name": "安全应急部", "enabled": True},
    ]
    abbrev, short = tasks_flow.derive_unambiguous_dept_aliases(org_depts)
    assert abbrev["技发部"] == "技术发展部"
    assert abbrev["安监部"] == "安全监察部"
    assert abbrev["通信中心"] == "通信建设运维中心"
    # "安全部" 在安全监察部与安全应急部同时出现，必须被消歧剔除
    assert "安全部" not in abbrev
    assert short["技术发展部"] == "技发部"

    eng = _make_v30_engine()
    with _patch_all(eng), patch.object(auth_org, "_require_admin", return_value=("dengjunlin", None)):
        got = auth_org.admin_get_dept_aliases(_FakeReq(method="GET"))
        assert got["derived_abbrev_map"]["技发部"] == "技术发展部"

        # 跨部门重复简称校验返回 400
        bad = auth_org.admin_put_dept_aliases(
            _FakeReq(method="PUT"),
            {
                "rows": [
                    {"dept_name": "技术发展部", "aliases": ["重点组"], "short_name": "技发部"},
                    {"dept_name": "安全监察部", "aliases": ["重点组"], "short_name": "安监部"},
                ]
            },
        )
        assert isinstance(bad, JSONResponse) and bad.status_code == 400

        ok = auth_org.admin_put_dept_aliases(
            _FakeReq(method="PUT"),
            {"rows": [{"dept_name": "技术发展部", "aliases": ["技发", "科创部"], "short_name": "技发"}]},
        )
        assert ok["ok"] is True
        assert ok["custom_abbrev_map"]["技发"] == "技术发展部"
        assert tasks_flow.get_dept_short_map()["技术发展部"] == "技发"


def test_api_js_write_and_structured_json_5xx_no_false_403_replay():
    plugin_dir = (REPO_ROOT / "plugin" / "dsh-web-supervision").resolve()
    api_path = (plugin_dir / "src" / "app" / "api.js").resolve()
    script = f"""
import assert from 'node:assert/strict';
import esbuild from 'esbuild';

const built = await esbuild.build({{
  entryPoints: [{json.dumps(str(api_path))}],
  bundle: true,
  write: false,
  format: 'esm',
  plugins: [{{
    name: 'mock-dsh-web-ui',
    setup(build) {{
      build.onResolve({{ filter: /^@dsh-web\\/ui$/ }}, () => ({{ path: 'mock-ui', namespace: 'mock-ui' }}));
      build.onLoad({{ filter: /.*/, namespace: 'mock-ui' }}, () => ({{
        contents: 'export function getInspectContext() {{ return null; }} export async function warmSession() {{}}',
        loader: 'js',
      }}));
    }},
  }}],
}});
const apiUrl = 'data:text/javascript;base64,' + Buffer.from(built.outputFiles[0].text).toString('base64');
const api = await import(apiUrl);

assert.equal(
  api.shouldFallbackGateway(503, {{ method: 'POST', isHtml: false, payload: {{ error: '网关模型未响应' }} }}),
  false,
  'POST structured JSON 503 must not replay across gateways'
);
assert.equal(
  api.shouldFallbackGateway(400, {{ method: 'PUT', isHtml: false, payload: {{ error: '参数校验失败' }} }}),
  false,
  'PUT structured JSON 400 must not replay'
);
assert.equal(
  api.shouldFallbackGateway(404, {{ method: 'GET', isHtml: false, payload: {{ detail: 'Not Found' }} }}),
  true,
  'GET FastAPI 404 route miss may fallback'
);
assert.equal(
  api.shouldFallbackGateway(404, {{ method: 'GET', isHtml: false, payload: {{ error: '任务不存在' }} }}),
  false,
  'GET business 404 must not fallback'
);

assert.ok(
  api.scoreFallbackCandidate({{ status: 503, isHtml: false, payload: {{ error: 'upstream down' }} }})
    > api.scoreFallbackCandidate({{ status: 403, isHtml: true, payload: null }}),
  'Structured JSON 503 must outrank unmounted gateway HTML 403'
);

// End-to-end requestAcrossSupGateways check: POST 503 on first prefix must throw 503 error immediately without calling /services/supervision
const calls = [];
globalThis.window = {{ location: {{ origin: 'https://localhost:8443', pathname: '/user/yikedeng/' }} }};
globalThis.document = {{ cookie: '' }};
globalThis.fetch = async (url, init) => {{
  const reqMethod = (init && init.method) || 'GET';
  calls.push({{ url: String(url), method: reqMethod }});
  if (String(url).includes('/api/whoami')) {{
    return new Response(JSON.stringify({{ authenticated: true, username: 'yikedeng' }}), {{
      status: 200,
      headers: {{ 'content-type': 'application/json' }},
    }});
  }}
  return new Response(JSON.stringify({{ error: 'AI网关超时 503' }}), {{
    status: 503,
    headers: {{ 'content-type': 'application/json' }},
  }});
}};
api.resetSupBaseCache();
let caught = null;
try {{
  await api.supApi('/imports/1/ai-extract', {{ method: 'POST', body: JSON.stringify({{}}) }});
}} catch (err) {{
  caught = err;
}}
assert.ok(caught && caught.status === 503 && caught.message.includes('AI网关超时 503'), 'Expected 503 error preserved');
const postCalls = calls.filter((c) => c.method === 'POST');
assert.equal(postCalls.length, 1, 'POST must not replay to second prefix');
assert.ok(postCalls[0].url.startsWith('/services/platform/apps/supervision/'), 'Should stay on primary gateway');

// Regression (v2.5.14): business JSON 403 on GET must NEVER replay to /services/supervision or poison SUP_BASE
assert.equal(
  api.shouldFallbackGateway(403, {{ method: 'GET', isHtml: false, payload: {{ error: '无权检索其他部门任务' }} }}),
  false,
  'GET business JSON 403 must not fallback to secondary gateway'
);
assert.equal(
  api.shouldFallbackGateway(404, {{ method: 'GET', isHtml: false, payload: {{ error: '业务服务接口暂未挂载或不可达（HTTP 404），请稍后重试或切换同源应用网关', status_code: 404 }} }}),
  true,
  'Hub unmounted 404 JSON must be treated as gateway miss'
);
assert.equal(
  api.shouldFallbackGateway(403, {{ method: 'POST', isHtml: false, payload: {{ error: '业务服务接口暂未挂载或不可达（HTTP 403），请稍后重试或切换同源应用网关', status_code: 403 }} }}),
  true,
  'Hub unmounted 403 JSON on POST must be treated as gateway miss'
);
assert.ok(
  api.scoreFallbackCandidate({{ status: 403, isHtml: false, payload: {{ error: '无权检索其他部门任务' }} }})
    > api.scoreFallbackCandidate({{ status: 403, isHtml: false, payload: {{ error: '业务服务接口暂未挂载或不可达（HTTP 403），请稍后重试或切换同源应用网关' }} }}),
  'Business 403 must outrank Hub unmounted 403'
);

const seqCalls = [];
globalThis.fetch = async (url, init) => {{
  const reqMethod = (init && init.method) || 'GET';
  const u = String(url);
  seqCalls.push({{ url: u, method: reqMethod }});
  if (u.startsWith('/services/platform/apps/supervision/api/whoami')) {{
    return new Response(JSON.stringify({{ authenticated: true, username: 'zuxueying' }}), {{
      status: 200,
      headers: {{ 'content-type': 'application/json' }},
    }});
  }}
  if (u.startsWith('/services/platform/apps/supervision/api/supervision/tasks/111/link-candidates')) {{
    return new Response(JSON.stringify({{ error: '无权检索其他部门任务' }}), {{
      status: 403,
      headers: {{ 'content-type': 'application/json' }},
    }});
  }}
  if (u.startsWith('/services/platform/apps/supervision/api/supervision/reports/238/submit')) {{
    return new Response(JSON.stringify({{ ok: true, report_id: 238 }}), {{
      status: 200,
      headers: {{ 'content-type': 'application/json' }},
    }});
  }}
  return new Response(JSON.stringify({{ error: '业务服务接口暂未挂载或不可达（HTTP 403），请稍后重试或切换同源应用网关', status_code: 403 }}), {{
    status: 403,
    headers: {{ 'content-type': 'application/json' }},
  }});
}};
api.resetSupBaseCache();
let linkErr = null;
try {{
  await api.supApi('/tasks/111/link-candidates?dept_id=6');
}} catch (err) {{
  linkErr = err;
}}
assert.ok(linkErr && linkErr.status === 403 && linkErr.message.includes('无权检索其他部门任务'), 'Expected business 403 preserved');
assert.equal(api.SUP_BASE, '/services/platform/apps/supervision', 'Business 403 must never poison SUP_BASE');
const subRes = await api.supApi('/reports/238/submit', {{ method: 'POST', body: {{ progress_note: 'ok' }} }});
assert.equal(subRes.ok, true, 'Subsequent POST submit must succeed on primary gateway');
assert.equal(
  seqCalls.filter((c) => c.url.startsWith('/services/supervision/')).length,
  0,
  'Unmounted /services/supervision gateway must never be called after business 403'
);
console.log('API_JS_CONTRACT_PASS');
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=str(plugin_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"node failed: {proc.stderr}\n{proc.stdout}"
    assert "API_JS_CONTRACT_PASS" in proc.stdout


def test_batch_a_weak_coop_change_withdraw_and_weekly_tasks():
    eng = _make_v30_engine()
    with _patch_all(eng):
        with eng.begin() as conn:
            conn.execute(text("UPDATE sup_categories SET enabled = 1 WHERE code = 'LDZS'"))
            cat_id = conn.execute(text("SELECT id FROM sup_categories WHERE code = 'LDZS'")).scalar()

        # 1) 创建 1 主办(技术发展部=10) + 1 配合(通信=20)
        with patch.object(tasks_flow, "_require_inspector", return_value=("yikedeng", None)):
            created = asyncio.run(
                tasks_flow.sup_create_task(
                    _FakeReq(
                        json_body={
                            "category_id": cat_id,
                            "title": "弱配合与变更撤回契约测试任务",
                            "issue_leaders": ["zhangjinming"],
                            "resp_dept_ids": [10],
                            "coop_dept_ids": [20],
                            "feedback_freq": "weekly",
                            "deadline": "2026-12-31",
                        }
                    )
                )
            )
        task_id = created["id"]

        # v2.5.0：配合支线默认进入 readonly（纯展示元数据，绝不触发指派/知晓/审批流转）
        with eng.begin() as conn:
            coop_line = conn.execute(
                text("SELECT * FROM sup_task_depts WHERE task_id = :t AND dept_id = 20"), {"t": task_id}
            ).mappings().first()
            assert coop_line["kind"] == "coop"
            assert coop_line["line_status"] == "readonly"

        # 配合部门负责人王吉哲指派执行人陈露 -> 配合支线进入 pending_ack
        with (
            patch.object(tasks_flow, "_require_browser", return_value=("wangjizhe", None)),
            patch.object(tasks_flow, "_my_dept_roles", return_value={20}),
        ):
            r_assign_coop = asyncio.run(
                tasks_flow.sup_branch_assign(task_id, 20, _FakeReq(json_body={"executor": "chenlu"}))
            )
        assert r_assign_coop["ok"] is True
        with eng.begin() as conn:
            coop_line = conn.execute(
                text("SELECT * FROM sup_task_depts WHERE task_id = :t AND dept_id = 20"), {"t": task_id}
            ).mappings().first()
            assert coop_line["line_status"] == "pending_ack"

        # 陈露点击「已知晓」-> 配合支线标记 coop_acked，零周期填报/零审批步骤
        with (
            patch.object(tasks_flow, "_require_browser", return_value=("chenlu", None)),
            patch.object(tasks_flow, "_my_dept_roles", return_value=set()),
        ):
            r_ack = asyncio.run(tasks_flow.sup_branch_coop_ack(task_id, 20, _FakeReq(json_body={})))
        assert r_ack["ok"] is True
        assert r_ack["line_status"] == "coop_acked"
        with eng.begin() as conn:
            coop_reps = conn.execute(
                text("SELECT COUNT(*) FROM sup_reports WHERE task_id = :t AND dept_id = 20"), {"t": task_id}
            ).scalar()
            coop_steps = conn.execute(
                text("SELECT COUNT(*) FROM sup_steps WHERE task_id = :t AND dept_id = 20"), {"t": task_id}
            ).scalar()
            assert coop_reps == 0 and coop_steps == 0

        # 2) 主办部门直激活为在办并验证变更立即撤回在途填报 + 审批通过重开当前周期
        with eng.begin() as conn:
            conn.execute(
                text(
                    "UPDATE sup_tasks SET stage = 'active', status = '推进中', activated_at = '2026-12-07T10:00:00'"
                    " WHERE id = :t"
                ),
                {"t": task_id},
            )
            conn.execute(
                text(
                    "UPDATE sup_task_depts SET executor = 'denglingli', line_status = 'active',"
                    " standard = '初始完成标准', accept_criteria = '初始完成标准', freq = 'weekly', feedback_freq = 'weekly'"
                    " WHERE task_id = :t AND dept_id = 10"
                ),
                {"t": task_id},
            )
            tasks_flow._ensure_active_task_period_reports(conn, task_id)
            open_cnt = conn.execute(
                text("SELECT COUNT(*) FROM sup_reports WHERE task_id = :t AND dept_id = 10 AND status = 'open'"),
                {"t": task_id},
            ).scalar()
            assert open_cnt == 1

        # 执行人发起变更 -> 原在途 open 周期填报被立即 voided
        with (
            patch.object(tasks_flow, "_require_browser", return_value=("denglingli", None)),
            patch.object(tasks_flow, "_user_member_depts", return_value={10}),
            patch.object(tasks_flow, "_my_dept_roles", return_value=set()),
        ):
            ch = asyncio.run(
                tasks_flow.sup_change_create(
                    task_id,
                    _FakeReq(
                        json_body={
                            "dept_id": 10,
                            "new_criteria": "修订后完成标准",
                            "new_deadline": "2026-12-28",
                            "reason": "按最新排期调整",
                        }
                    ),
                )
            )
        assert ch["ok"] is True
        with eng.begin() as conn:
            voided_cnt = conn.execute(
                text("SELECT COUNT(*) FROM sup_reports WHERE task_id = :t AND dept_id = 10 AND status = 'voided'"),
                {"t": task_id},
            ).scalar()
            assert voided_cnt == 1
            # 模拟变更审批链全部通过触发 _apply_approved_change
            tasks_flow._apply_approved_change(conn, ch["change_id"])
            reopened = conn.execute(
                text("SELECT COUNT(*) FROM sup_reports WHERE task_id = :t AND dept_id = 10 AND status = 'open'"),
                {"t": task_id},
            ).scalar()
            assert reopened == 1

        # 3) 专责直接编辑主责支线完成标准/频率也撤回在途并重开周期
        with patch.object(tasks_flow, "_require_inspector", return_value=("yikedeng", None)):
            upd = asyncio.run(
                tasks_flow.sup_update_task(
                    task_id,
                    _FakeReq(
                        method="PUT",
                        json_body={
                            "resp_branches": [
                                {
                                    "dept_id": 10,
                                    "executor": "denglingli",
                                    "standard": "专责直改新标准",
                                    "deadline": "2026-12-30",
                                    "freq": "weekly",
                                }
                            ],
                            "coop_branches": [
                                {"dept_id": 20, "executor": "chenlu"}
                            ],
                        },
                    ),
                )
            )
        assert upd["ok"] is True
        with eng.begin() as conn:
            voided_after_edit = conn.execute(
                text("SELECT COUNT(*) FROM sup_reports WHERE task_id = :t AND dept_id = 10 AND status = 'voided'"),
                {"t": task_id},
            ).scalar()
            open_after_edit = conn.execute(
                text("SELECT COUNT(*) FROM sup_reports WHERE task_id = :t AND dept_id = 10 AND status = 'open'"),
                {"t": task_id},
            ).scalar()
            assert voided_after_edit == 2
            assert open_after_edit == 1

    # 4) 验证 build_weekly_tasks：非末周月度任务主动提交计入本周已办 & 仅全部在途工单处理完才算 done
    bounds = {
        "today": "2026-12-09",
        "week_start": "2026-12-07",
        "week_end": "2026-12-13",
        "month_end": "2026-12-31",
    }
    fake_tasks = [
        {
            "id": 1,
            "code": "DB-2026-001",
            "display_code": "DB-2026-001",
            "title": "月报非末周主动填报",
            "category_id": 1,
            "category_name": "领导指示批示任务",
            "stage": "active",
            "status": "推进中",
            "dept_id": 10,
            "feedback_freq": "monthly",
            "resp_branches": [
                {"dept_id": 10, "dept_name": "技术发展部", "line_status": "active", "freq": "monthly", "executor_name": "邓灵莉"}
            ],
        },
        {
            "id": 2,
            "code": "DB-2026-002",
            "display_code": "DB-2026-002",
            "title": "同任务存在双工单仅完成其一",
            "category_id": 1,
            "category_name": "领导指示批示任务",
            "stage": "active",
            "status": "推进中",
            "dept_id": 10,
            "feedback_freq": "weekly",
            "resp_branches": [
                {"dept_id": 10, "dept_name": "技术发展部", "line_status": "active", "freq": "weekly", "executor_name": "邓灵莉"}
            ],
        },
    ]
    rep_rows = [
        {
            "id": 101,
            "task_id": 1,
            "dept_id": 10,
            "period_kind": "monthly",
            "period_start": "2026-12-01",
            "period_end": "2026-12-31",
            "status": "done",
            "submitted_at": "2026-12-08T10:00:00",
        },
        {
            "id": 102,
            "task_id": 2,
            "dept_id": 10,
            "period_kind": "weekly",
            "period_start": bounds["week_start"],
            "period_end": bounds["week_end"],
            "status": "done",
            "submitted_at": "2026-12-08T09:00:00",
        },
    ]
    step_rows = [
        {
            "id": 201,
            "task_id": 2,
            "dept_id": 10,
            "stage": "completion",
            "status": "active",
            "created_at": "2026-12-08T11:00:00",
            "acted_at": None,
        }
    ]
    wk = cockpit.build_weekly_tasks(fake_tasks, rep_rows, step_rows, [], bounds)
    by_id = {x["task_id"]: x for x in wk}
    assert by_id[1]["done"] is True
    # 任务2 周报已审批通过，但本周还有一张处于 active 的销项审批工单未结 -> 不应提前算已办
    assert by_id[2]["done"] is False


def test_cockpit_dept_center_default_and_import_no_batch_leader():
    src_root = REPO_ROOT / "plugin" / "dsh-web-supervision" / "src"
    rp_src = (src_root / "features/cockpit/RankingPanel.jsx").read_text(encoding="utf-8")
    ck_src = (src_root / "features/cockpit/CockpitView.jsx").read_text(encoding="utf-8")
    imp_src = (src_root / "features/create-import/ImportDrawer.jsx").read_text(encoding="utf-8")
    cand_src = (src_root / "features/create-import/CandidateList.jsx").read_text(encoding="utf-8")

    assert "按部门中心" in rp_src and "按牵头领导" in rp_src
    assert rp_src.index("按部门中心") < rp_src.index("按牵头领导")
    assert "按所属单位" not in rp_src
    assert "按归口部门" not in rp_src
    assert "useState('dept')" in ck_src
    assert "批次默认任务下达领导" not in imp_src
    assert "任务下达领导" in cand_src

    panel_src = (src_root / "app/Panel.jsx").read_text(encoding="utf-8")
    dp_src = (src_root / "app/DataProvider.jsx").read_text(encoding="utf-8")
    due_src = (src_root / "features/cockpit/DueApprovalDrawer.jsx").read_text(encoding="utf-8")
    api_src = (src_root / "app/api.js").read_text(encoding="utf-8")
    assert "scopeName" not in panel_src and "渝电小信" not in panel_src
    assert "scopeName" not in dp_src and "渝电小信" not in dp_src
    assert "待我处理与签批" not in due_src
    assert "批量处理" in due_src and "待我处理" in due_src
    assert "executeBatchTodos" in due_src and "/todos/batch-handle" in api_src


def test_todos_batch_handle_steps_directives_coops_and_leader_reports():
    """统一校验 POST /api/supervision/todos/batch-handle 一键批量处理：
    同时处理常规审批步（accept/report）、最新工作要求（directive）、配合待知晓（coop_ack）与阶段汇报审阅（leader_report_review），
    同时严格跳过需四档人工评定的最终销项节点（score_required）。
    """
    eng = _make_v30_engine()
    with _patch_all(eng):
        with eng.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, assign_date, title, dept_id, issue_leader, issue_leaders, deadline, status, stage, included, created_by)"
                    " VALUES"
                    " (501, 1, 51, 51, 'TBATCH501', '2026-12-01', '统一批量处理测试A', 10, 'dengjunlin', '[\"dengjunlin\"]', '2026-12-25', '推进中', 'active', 1, 'yikedeng'),"
                    " (502, 1, 52, 52, 'TBATCH502', '2026-12-01', '需四档评定销项跳过B', 10, 'dengjunlin', '[\"dengjunlin\"]', '2026-12-25', '推进中', 'active', 1, 'yikedeng')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, lead_leaders, executor, deadline, freq, status, line_status)"
                    " VALUES"
                    " (501, 10, 'resp', 'zhangxing', '[\"daicheng\"]', 'exec1', '2026-12-25', 'weekly', 'active', 'active'),"
                    " (501, 20, 'coop', 'zhangdao', '[]', 'dengjunlin', '', 'weekly', 'active', 'pending_ack'),"
                    " (502, 10, 'resp', 'zhangxing', '[\"daicheng\"]', 'exec1', '2026-12-25', 'weekly', 'active', 'active')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO sup_reports (id, task_id, dept_id, period_kind, period_start, period_end, status, report_status, progress_note, progress_pct)"
                    " VALUES (601, 501, 10, 'weekly', '2026-11-30', '2026-12-06', 'flow', '推进中', '已完成本周联调测试', 75)"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO sup_steps (id, task_id, stage, report_id, dept_id, step_group, round, step_no, role, approver, kind, status)"
                    " VALUES"
                    " (701, 501, 'report', 601, 10, 'branch', 1, 1, 'issue_leader', 'dengjunlin', 'approve', 'active'),"
                    " (702, 502, 'completion', NULL, NULL, 'summary', 1, 1, 'issue_leader', 'dengjunlin', 'approve', 'active')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO sup_directives (id, task_id, author, role, text, created_at)"
                    " VALUES (801, 501, 'zhangjinming', 'issue_leader', '请本周五前上报复盘报告', '2026-12-07T09:00:00')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO sup_directive_targets (directive_id, task_id, username, target_role, acked_at)"
                    " VALUES (801, 501, 'dengjunlin', 'lead_leader', NULL)"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO sup_leader_reports (id, task_id, author, target_leaders, summary, status, created_at)"
                    " VALUES (901, 501, 'daicheng', '[\"dengjunlin\"]', '阶段重点工作整体受控', 'pending', '2026-12-07T10:00:00')"
                )
            )

        with patch.object(tasks_flow, "_require_browser", return_value=("dengjunlin", None)):
            res = asyncio.run(
                tasks_flow.sup_todos_batch_handle(
                    _FakeReq(
                        json_body={
                            "items": [
                                {"kind": "step", "step_id": 701},
                                {"kind": "step", "step_id": 702},
                                {"kind": "directive", "directive_id": 801},
                                {"kind": "coop_ack", "task_id": 501, "dept_id": 20},
                                {"kind": "leader_report_review", "leader_report_id": 901},
                            ],
                            "comment": "已阅同意",
                        }
                    )
                )
            )
        assert res["ok"] is True
        assert res["approved_count"] == 1
        assert res["acked_directives"] == 1
        assert res["acked_coops"] == 1
        assert res["reviewed_reports"] == 1
        assert res["handled_count"] == 4

        with eng.connect() as conn:
            assert conn.execute(text("SELECT status FROM sup_steps WHERE id = 701")).scalar() == "approved"
            assert conn.execute(text("SELECT status FROM sup_steps WHERE id = 702")).scalar() == "active"
            assert conn.execute(text("SELECT acked_at FROM sup_directive_targets WHERE directive_id = 801 AND username = 'dengjunlin'")).scalar() is not None
            assert conn.execute(text("SELECT line_status FROM sup_task_depts WHERE task_id = 501 AND dept_id = 20")).scalar() == "coop_acked"
            assert conn.execute(text("SELECT status FROM sup_leader_reports WHERE id = 901")).scalar() == "reviewed"


def test_llm_json_repair_handles_unescaped_inner_quotes_and_preserves_fail_loud():
    from app import llm

    raw_with_quotes = (
        '[{"index":0,"code":"","title":"贯彻落实"1388"高质量发展总体思路，'
        '赋能增效新渝电建设"235"三年攻坚行动。","is_emphasis":false,'
        '"l1_name":"公司整体情况","l2_name":"重点部署","l3_name":"",'
        '"resp_dept_names":[],"coop_dept_names":[],"assign_date":"","deadline":""},'
        '{"index":1,"code":"T-2","title":"推进"1388", 强化"一公里"\n落地"235"","is_emphasis":true,},]'
    )
    with patch.object(llm, "call_gateway_text", return_value=raw_with_quotes):
        parsed = llm.call_gateway_json("sys", "usr", expect_type=list)

    assert isinstance(parsed, list) and len(parsed) == 2
    assert parsed[0]["title"] == '贯彻落实"1388"高质量发展总体思路，赋能增效新渝电建设"235"三年攻坚行动。'
    assert parsed[0]["l1_name"] == "公司整体情况"
    assert parsed[1]["title"] == '推进"1388", 强化"一公里"\n落地"235"'

    with patch.object(llm, "call_gateway_text", return_value="抱歉，无法解析该文件"):
        with pytest.raises(llm.LLMServiceError) as exc:
            llm.call_gateway_json("sys", "usr", expect_type=list)
        assert exc.value.status_code == 422


def test_llm_gateway_no_hardcoded_max_tokens_or_read_timeout_by_default():
    import httpx
    from app import llm

    captured = {}

    class _FakeResp:
        status_code = 200
        text = '{"choices":[{"message":{"content":"ok"}}]}'

        def json(self):
            return {"choices": [{"message": {"content": "ok"}}]}

    def _fake_post(url, headers=None, json=None, timeout=None):
        captured["json"] = json
        captured["timeout"] = timeout
        return _FakeResp()

    with patch.dict(
        "os.environ",
        {
            "DSH_LLM_BASE_URL": "http://mock-llm/v1",
            "DSH_LLM_API_KEY": "test-key",
            "DSH_LLM_TIMEOUT": "",
            "DSH_LLM_READ_TIMEOUT": "",
            "DSH_LLM_MAX_TOKENS": "",
            "DSH_LLM_REASONING_EFFORT": "",
        },
        clear=False,
    ), patch.object(httpx, "post", side_effect=_fake_post):
        out = llm.call_gateway_text("sys", "usr")

    assert out == "ok"
    assert "max_tokens" not in captured["json"]
    assert "reasoning_effort" not in captured["json"]
    assert isinstance(captured["timeout"], httpx.Timeout)
    assert captured["timeout"].read == 180.0
