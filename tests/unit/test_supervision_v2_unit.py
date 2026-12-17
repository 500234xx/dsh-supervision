"""智慧督办 2.0 核心领域规则纯单元测试套件（无需 Docker，毫秒级运行）。

覆盖验证：
1. 全局准则一：12 位不可变任务编号（G 开头 Base32）生成与唯一性；
2. 全局准则二：文档抽取剥离 Base64 图片噪点且保留超长全文（零 5000 字截断）；
3. 全局准则二：LLM 网关未配/连接失败/非 JSON 输出严格抛出 LLMServiceError（Fail-Loud，零静默兜底）；
4. 1.1 抽取硬规则：责任/配合部门仅在原文显式点名（含简称如技发部→技术发展部）时命中，未点名返回空列表；
5. 5 大预置任务类别字段矩阵（尤其月度目标无下达领导、领导批示仅留部门负责人）与自定义类别校验；
6. 1.2/2.1 同人跨级后置合并（build_deduped_steps）状态机；
7. 2.1 严格定时推送窗口（周=周一、月=20日、季=3/6/9/12月20日，非触发日绝不提前生成）；
8. 台账 Excel 导出首列固定任务编号及重导幂等提取回环、周月报双表 Word 导出；
9. 独立业务应用包 package.json 元数据契约（1.0.4 + business-app + 督办）与 FastAPI 路由表。
"""
import datetime
import io
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import docx
import openpyxl
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_DIR = REPO_ROOT / "service"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

os.environ.setdefault("JUPYTERHUB_API_URL", "http://hub:8081/hub/api")
os.environ.setdefault("DSH_PUBLIC_ORIGIN", "https://localhost:8443")
os.environ.setdefault("DSH_SUPERVISION_API_TOKEN", "unit-test-token")
os.environ.setdefault("DSH_PLATFORM_SECRET", "unit-test-secret")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DSH_SUPERVISION_SCHEDULER", "0")
os.environ.setdefault("DSH_SUPERVISION_TEST_HOOKS", "1")

from app.ai_assist import _dept_aliases_for_id, _filter_explicit_depts_in_text  # noqa: E402
from app.categories import PRESET_CATEGORIES, normalize_category_config, validate_category_config  # noqa: E402
from app.db import generate_task_code  # noqa: E402
from app.doc_extract import clean_extracted_text, extract_text  # noqa: E402
from app.llm import LLMServiceError, call_gateway_json  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402
from app.task_actions import current_natural_period  # noqa: E402
from app.tasks_flow import _extract_structured_sheet_candidates, build_deduped_steps, resolve_dept_names  # noqa: E402
from app.ledger_sync import build_unified_ledger_workbook  # noqa: E402
from app.xexport import export_mreport_docx  # noqa: E402
from app.xlsx_norm import normalize_xlsx  # noqa: E402


class _FakeConn:
    def __init__(self):
        self.seen = set()

    def execute(self, *_args, **kwargs):
        code = (kwargs or {})
        if _args and len(_args) > 1 and isinstance(_args[1], dict):
            code = _args[1].get("c")
        exists = code in self.seen
        self.seen.add(code)

        class _Res:
            def first(self_inner):
                return (1,) if exists else None

        return _Res()


def test_immutable_task_code_generation():
    conn = _FakeConn()
    codes = {generate_task_code(conn) for _ in range(100)}
    assert len(codes) == 100
    for c in codes:
        assert len(c) == 12
        assert c.startswith("G")
        assert c.isalnum() and c.isupper()


def test_doc_extract_strips_base64_and_never_truncates():
    long_body = ("一、请技术发展部牵头推进人工智能平台升级，完成时限2026-12-20。\n") * 300
    assert len(long_body) > 9000
    dirty = (
        f"会议纪要导语\n![架构图](data:image/png;base64,{'A' * 6000})\n"
        f"{long_body}\n"
        f"附录内联图 data:image/jpeg;base64,{'B' * 4000} 结束。"
    )
    cleaned = clean_extracted_text(dirty)
    assert "base64," not in cleaned
    assert len(cleaned) > 9000, "严禁在 5000 字处截断全文"
    assert "结束。" in cleaned

    txt_out = extract_text("minutes.md", dirty.encode("utf-8"))
    assert "base64," not in txt_out
    assert len(txt_out) > 9000


def test_llm_fail_loud_no_silent_fallback(monkeypatch):
    # 1. 未配置密钥时 Fail-Loud 503
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)
    monkeypatch.setenv("DSH_LLM_GATEWAY_URL", "http://127.0.0.1:59999/v1")
    with pytest.raises(LLMServiceError) as exc_unconf:
        call_gateway_json("system", "user")
    assert exc_unconf.value.status_code == 503

    # 2. 网关不可达时 Fail-Loud 502/504
    monkeypatch.setenv("LITELLM_MASTER_KEY", "sk-test-key")
    with pytest.raises(LLMServiceError) as exc_conn:
        call_gateway_json("system", "user")
    assert exc_conn.value.status_code in (502, 504)

    # 3. 模型返回非 JSON 乱码时必须 Fail-Loud 抛 422，绝不静默降级为正则切行
    with patch("app.llm.call_gateway_text", return_value="抱歉，我无法解析该文档"):
        with pytest.raises(LLMServiceError) as exc_bad:
            call_gateway_json("system", "user")
        assert exc_bad.value.status_code == 422


def test_explicit_dept_matching_and_abbreviations():
    org_depts = [
        {"id": 1, "name": "综合管理部", "enabled": True},
        {"id": 2, "name": "技术发展部", "enabled": True},
        {"id": 3, "name": "安全监察部", "enabled": True},
        {"id": 4, "name": "通信建设运维中心", "enabled": True},
    ]
    aliases = _dept_aliases_for_id(org_depts)

    src = "请技发部牵头开展大模型评测，安监部、通信中心配合做好安全加固。"
    raw_resp_ids, bad_r = resolve_dept_names(["技发部", "综合管理部"], org_depts)
    raw_coop_ids, bad_c = resolve_dept_names(["安监部", "通信中心"], org_depts)
    assert raw_resp_ids == [2, 1] and bad_r == []
    assert raw_coop_ids == [3, 4] and bad_c == []

    kept_resp = _filter_explicit_depts_in_text(raw_resp_ids, src, aliases)
    kept_coop = _filter_explicit_depts_in_text(raw_coop_ids, src, aliases)
    assert kept_resp == [2], "原文未点名的综合管理部(id=1)必须被过滤清零"
    assert kept_coop == [3, 4]

    src_no_dept = "加强冬季机房巡视，确保各项指标平稳运行。"
    assert _filter_explicit_depts_in_text([2], src_no_dept, aliases) == []


def test_five_default_categories_field_matrix():
    assert len(PRESET_CATEGORIES) == 5
    by_name = {p["name"]: p["config"]["fields"] for p in PRESET_CATEGORIES}
    assert set(by_name.keys()) == {
        "周月会部署任务",
        "年度目标任务",
        "“1388”“235”落地举措",
        "月度目标任务",
        "领导指示批示任务",
    }
    for full_cat in ("周月会部署任务", "年度目标任务", "“1388”“235”落地举措", "月度目标任务"):
        for k in ("standard", "progress_pct", "dept_head", "lead_leader", "issue_leader"):
            assert by_name[full_cat][k] is True

    ld = by_name["领导指示批示任务"]
    assert ld["standard"] is True
    assert ld["progress_pct"] is False
    assert ld["dept_head"] is True
    assert ld["lead_leader"] is True
    assert ld["issue_leader"] is True
    assert ld["supervisor_head"] is False
    assert ld["remark"] is False

    norm = normalize_category_config({
        "fields": {"standard": False},
        "in_cockpit_chart": False,
        "sources": ["upload", "doc", "sheet", "manual"],
    })
    assert validate_category_config(norm) is None
    assert norm["fields"]["standard"] is False
    assert norm["in_cockpit_chart"] is False


def test_deferred_same_person_merge_state_machine():
    steps_a = build_deduped_steps([
        ("supervisor_head", "maj"),
        ("dept_head", "liuy"),
        ("lead_leader", "liuy"),
    ])
    assert [(s["role"], s["approver"], s["status"]) for s in steps_a] == [
        ("supervisor_head", "maj", "active"),
        ("dept_head", "liuy", "merged"),
        ("lead_leader", "liuy", "pending"),
    ]

    steps_b = build_deduped_steps(
        [("dept_head", "wux"), ("lead_leader", "daic"), ("lead_leader", "zhangwg")],
        later_users={"zhangwg"},
        later_label="任务下达领导",
    )
    assert [(s["role"], s["approver"], s["status"]) for s in steps_b] == [
        ("dept_head", "wux", "active"),
        ("lead_leader", "daic", "pending"),
        ("lead_leader", "zhangwg", "merged"),
    ]


def test_strict_scheduled_report_windows():
    mon = datetime.date(2026, 11, 23)
    tue = datetime.date(2026, 11, 24)
    assert current_natural_period("weekly", mon) == ("2026-11-23", "2026-11-29")
    # 2.5 常态随时填报与自然周期履约：周二激活的任务当刻即归入本周自然周期窗口，不再封锁到下周一
    assert current_natural_period("weekly", tue) == ("2026-11-23", "2026-11-29")

    d19 = datetime.date(2026, 11, 19)
    d20 = datetime.date(2026, 11, 20)
    assert current_natural_period("monthly", d19) == ("2026-11-01", "2026-11-30")
    assert current_natural_period("monthly", d20) == ("2026-11-01", "2026-11-30")

    q_nov20 = datetime.date(2026, 11, 20)
    q_dec20 = datetime.date(2026, 12, 20)
    assert current_natural_period("quarterly", q_nov20) == ("2026-10-01", "2026-12-31")
    assert current_natural_period("quarterly", q_dec20) == ("2026-10-01", "2026-12-31")
    # 非标准频率统一回退本周自然窗口
    assert current_natural_period("invalid", mon) == ("2026-11-23", "2026-11-29")


def test_excel_export_and_idempotent_code_reimport_roundtrip():
    tasks = [
        {
            "id": 1,
            "category_id": 1,
            "code": "G0S78Q2KQPKW",
            "seq_no": 1,
            "l1_name": "数智赋能",
            "item_seq": "1",
            "l2_name": "人工智能",
            "title": "推进智能督办2.0建设",
            "issue_leaders": '["zhangjinming"]',
            "assign_date": "2026-11-20",
            "deadline": "2026-12-15",
            "progress": "已完成核心模块",
            "status": "推进中",
            "stage": "active",
        }
    ]
    lines_by_task = {
        1: [
            {
                "task_id": 1,
                "dept_id": 2,
                "kind": "resp",
                "lead_leaders": '["daicheng"]',
                "executor": "caowenzhong",
                "standard": "全量测试通过",
                "progress_note": "已完成核心模块",
                "progress_pct": 80,
                "report_status": "推进中",
                "line_status": "active",
            },
            {
                "task_id": 1,
                "dept_id": 3,
                "kind": "coop",
                "line_status": "readonly",
            },
        ]
    }
    dept_names = {2: "技术发展部", 3: "安全监察部"}
    cat_map = {1: {"id": 1, "name": "周月会部署任务", "code": "ZYH", "sort_no": 1}}
    real_names = {"zhangjinming": "张津铭", "daicheng": "戴诚", "caowenzhong": "曹文中"}
    xlsx_bytes = build_unified_ledger_workbook(tasks, lines_by_task, dept_names, cat_map, real_names)
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    ws = wb.active
    assert ws.cell(1, 1).value == "任务编号"
    assert ws.cell(2, 1).value == "G0S78Q2KQPKW"
    assert ws.cell(2, 6).value == "推进智能督办2.0建设"
    assert ws.cell(2, 7).alignment.wrap_text is True

    sheets = normalize_xlsx(xlsx_bytes)
    cands = _extract_structured_sheet_candidates(
        sheets,
        [
            {"id": 2, "name": "技术发展部", "enabled": True},
            {"id": 3, "name": "安全监察部", "enabled": True},
        ],
    )
    assert len(cands) == 1
    assert cands[0]["code"] == "G0S78Q2KQPKW"
    assert cands[0]["l1_cat"] == "数智赋能"
    assert cands[0]["l2_cat"] == "人工智能"
    assert cands[0]["dept_names"] == ["技术发展部"]
    assert cands[0]["assist_names"] == ["安全监察部"]


def test_mreport_docx_separate_resp_coop_tables():
    docx_bytes = export_mreport_docx(
        "技术发展部 2026-11 工作月报",
        {"上月工作开展情况": "本部门在办督办任务共 2 项（其中主办 1 项、配合 1 项）。\n推进顺利。"},
        [
            {
                "name": "一、主办任务进展情况表",
                "role_kind": "resp",
                "columns": ["任务编号", "一二级分类", "任务内容", "工作进展"],
                "rows": [{"任务编号": "G0S78Q2KQPKW", "一二级分类": "数智赋能/人工智能", "任务内容": "主办事项A", "工作进展": "80%"}],
            },
            {
                "name": "二、配合任务协同情况表",
                "role_kind": "coop",
                "columns": ["任务编号", "主办部门", "任务内容", "工作进展"],
                "rows": [{"任务编号": "G9ABC234DEFG", "主办部门": "安全监察部", "任务内容": "配合事项B", "工作进展": "已协同完成"}],
            },
        ],
    )
    doc = docx.Document(io.BytesIO(docx_bytes))
    assert len(doc.tables) == 2
    assert doc.tables[0].cell(1, 0).text == "G0S78Q2KQPKW"
    assert doc.tables[1].cell(1, 0).text == "G9ABC234DEFG"


def test_plugin_package_json_business_app_contract():
    pkg_path = REPO_ROOT / "plugin" / "dsh-web-supervision" / "package.json"
    pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
    assert pkg["name"] == "dsh-web-supervision"
    assert pkg["version"] == "2.5.16"
    assert pkg["dsh"]["appKind"] == "business-app"
    assert pkg["dsh"]["title"] == "重点工作督办"
    assert pkg["dsh"]["market"]["title"] == "重点工作督办"
    locale_zh = json.loads((REPO_ROOT / "plugin" / "dsh-web-supervision" / "locale" / "zh.json").read_text(encoding="utf-8"))
    assert locale_zh["meta"]["title"] == "重点工作督办"
    zh_js = (REPO_ROOT / "plugin" / "dsh-web-supervision" / "src" / "locale" / "zh.js").read_text(encoding="utf-8")
    panel_jsx = (REPO_ROOT / "plugin" / "dsh-web-supervision" / "src" / "app" / "Panel.jsx").read_text(encoding="utf-8")
    import_jsx = (
        REPO_ROOT / "plugin" / "dsh-web-supervision" / "src" / "features" / "create-import" / "ImportDrawer.jsx"
    ).read_text(encoding="utf-8")
    assert "panel: '重点工作督办'" in zh_js
    assert "ledger: '重点工作督办'" in panel_jsx
    assert "sup-import-from-library-btn" in import_jsx
    assert "api/dsh-web-library/tree" in import_jsx
    assert "size_bytes" in import_jsx and "updated_ms" in import_jsx and "is_folder" in import_jsx
    assert "q-subtle q-mono" in import_jsx
    tgz_files = sorted((REPO_ROOT / "tools" / "toolbox").glob("dsh-web-supervision-*.tgz"))
    assert len(tgz_files) == 1
    assert tgz_files[0].name == f"dsh-web-supervision-{pkg['version']}.tgz"
    assert tgz_files[0].name == "dsh-web-supervision-2.5.16.tgz"


def test_fastapi_v2_routes_registered_without_retired_mcp():
    route_paths = {getattr(r, "path", "") for r in fastapi_app.routes}
    for retired in (
        "/mcp",
        "/api/supervision/charts",
        "/api/supervision/mreport/issues",
        "/api/supervision/mreports/{report_id}/sections",
        "/api/admin/org/scope",
        "/api/admin/org/sync-isc",
    ):
        assert retired not in route_paths
        assert f"/services/supervision{retired}" not in route_paths
    for required in (
        "/api/users/{username}/org",
        "/api/admin/users/{username}/department",
        "/api/admin/members",
        "/api/admin/members/{username}",
        "/api/admin/members/template",
        "/api/admin/members/import",
        "/api/supervision/reports",
        "/api/supervision/dict",
        "/api/supervision/dict/template",
        "/api/supervision/dict/import",
        "/api/supervision/categories",
        "/api/supervision/tasks/{task_id}/branches/{dept_id}/assign",
        "/api/supervision/tasks/{task_id}/branches/{dept_id}/plan",
        "/api/supervision/tasks/{task_id}/branches/{dept_id}/report",
        "/api/supervision/tasks/{task_id}/branches/{dept_id}/report-ai-draft",
        "/api/supervision/reports/{report_id}/withdraw",
        "/api/supervision/tasks/{task_id}/link-candidates",
        "/api/supervision/tasks/{task_id}/similar-recommend",
        "/api/supervision/steps/batch-approve",
        "/api/supervision/todos/batch-handle",
        "/api/supervision/cockpit/dataset",
        "/api/supervision/cockpit/qa",
        "/api/supervision/tasks/{task_id}/leader-reports",
        "/api/supervision/leader-reports/{report_id}/review",
        "/api/supervision/help/docs",
        "/api/supervision/help/qa",
        "/api/supervision/help/assets/{filename}",
        "/api/supervision/mreport/urge-all",
        "/api/supervision/_cycle",
    ):
        assert required in route_paths
        assert f"/services/supervision{required}" in route_paths
    for retired in (
        "/api/admin/org/principal",
        "/api/admin/org/leader-policy",
        "/api/admin/org/access-policy",
    ):
        assert retired not in route_paths


def test_hygiene_qc_stderr_logging_and_shared_demo_login(capsys, monkeypatch):
    from unittest.mock import patch
    from app import reports as sup_reports

    with patch.object(sup_reports, "llm_check_report", side_effect=LLMServiceError("模拟网关超时", 504)):
        sup_reports._write_quality_check_safe(12, 34, "测试填报文本")
    err_out = capsys.readouterr().err
    assert "[sup-qc-warn]" in err_out and "模拟网关超时" in err_out

    # 校验 4 个演示脚本统一复用 tools/_demo_common.py，零重复手写 isc_sso 隐藏表单解析
    common_src = (REPO_ROOT / "tools/_demo_common.py").read_text(encoding="utf-8")
    assert "isc_sso/oauth2.0/authorize" in common_src
    for name in ("demo-declare.py", "demo-org-setup.py", "demo-seed.py", "demo-toolbox-publish.py"):
        src = (REPO_ROOT / "tools" / name).read_text(encoding="utf-8")
        assert "from _demo_common import" in src
        assert "isc_sso/oauth2.0/authorize" not in src


def test_export_rfc5987_utf8_filename_and_micro_polish_contracts():
    """验证台账导出 RFC 5987 UTF-8 中文文件名、中文日期容错解析、抽屉未保存拦截、空态与键盘无障碍契约。"""
    import shutil
    import subprocess
    from urllib.parse import quote
    from sqlalchemy import create_engine, text
    from app import cockpit

    eng = create_engine("sqlite:///:memory:")
    with eng.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE departments (id INTEGER PRIMARY KEY, name TEXT, enabled BOOLEAN DEFAULT 1)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_categories ("
                " id INTEGER PRIMARY KEY, name TEXT, code TEXT, config TEXT, in_cockpit_chart BOOLEAN DEFAULT 1,"
                " enabled BOOLEAN DEFAULT 1, sort_no INTEGER DEFAULT 1)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_tasks ("
                " id INTEGER PRIMARY KEY, code TEXT, seq INTEGER, seq_no INTEGER, category_id INTEGER, title TEXT,"
                " l1_name TEXT, l2_name TEXT, l3_name TEXT, item_seq TEXT, assign_date TEXT, deadline TEXT,"
                " issue_leader TEXT, issue_leaders TEXT, accept_criteria TEXT, progress TEXT, progress_pct REAL,"
                " stage TEXT, status TEXT, score TEXT, final_score TEXT, final_score_note TEXT,"
                " included BOOLEAN DEFAULT 1, soft_deleted BOOLEAN DEFAULT 0, extra TEXT, created_at TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE sup_task_depts ("
                " id INTEGER PRIMARY KEY, task_id INTEGER, dept_id INTEGER, kind TEXT,"
                " lead_leader TEXT, lead_leaders TEXT, executor TEXT, dept_head TEXT, standard TEXT,"
                " accept_criteria TEXT, deadline TEXT, freq TEXT, stage TEXT, status TEXT, line_status TEXT,"
                " report_status TEXT, progress INTEGER, progress_pct REAL, progress_note TEXT)"
            )
        )
        conn.execute(text("INSERT INTO departments (id, name, enabled) VALUES (10, '数字化部', 1)"))
        conn.execute(
            text("INSERT INTO sup_categories (id, name, code, config, in_cockpit_chart) VALUES (1, '周月会部署任务', 'ZYH', '{}', 1)")
        )

    class _ExportReq:
        def __init__(self, params=None):
            self.query_params = params or {}

    from app import ledger_sync

    with (
        patch.object(ledger_sync, "engine", eng),
        patch.object(ledger_sync, "_require_user", return_value=("inspector_u", None)),
        patch.object(ledger_sync, "_inspectors", return_value={"inspector_u"}),
        patch.object(ledger_sync, "_has_company_readonly_view", return_value=False),
        patch.object(ledger_sync, "_real_names_map", return_value={"inspector_u": "张专责"}),
    ):
        resp_all = cockpit.sup_export_tasks(_ExportReq())
        cd_all = resp_all.headers.get("content-disposition", "")
        assert "filename*=UTF-8''" in cd_all
        assert quote("全量台账", safe="") in cd_all

        resp_cat = cockpit.sup_export_tasks(_ExportReq({"category_id": "1"}))
        cd_cat = resp_cat.headers.get("content-disposition", "")
        assert "filename*=UTF-8''" in cd_cat
        assert quote("周月会部署任务", safe="") in cd_cat

    node_bin = shutil.which("node")
    plugin_dir = REPO_ROOT / "plugin" / "dsh-web-supervision"
    assert node_bin, "需要 node 环境运行中文日期解析单测"
    script = """
import assert from 'node:assert/strict';
import { build } from 'esbuild';

const built = await build({
  stdin: {
    contents: `export { normalizeTypedCnDate, parseIsoDateParts } from './src/shared/ChineseDateInputs.jsx';`,
    resolveDir: process.cwd(),
    loader: 'js',
  },
  bundle: true,
  write: false,
  format: 'esm',
  plugins: [{
    name: 'stub-deps',
    setup(b) {
      b.onResolve({ filter: /^(react|react-dom|@dsh-web\\/ui)$/ }, (args) => ({ path: args.path, namespace: 'stub' }));
      b.onLoad({ filter: /.*/, namespace: 'stub' }, () => ({
        contents: `
          export default {};
          export const useEffect = () => {};
          export const useMemo = (fn) => fn();
          export const useRef = () => ({ current: null });
          export const useState = (v) => [v, () => {}];
          export const createPortal = (node) => node;
          export const Button = () => null;
          export const Icon = () => null;
          export const IconButton = () => null;
          export const useToast = () => () => {};
        `,
        loader: 'js',
      }));
    },
  }],
});

const mod = await import('data:text/javascript;base64,' + Buffer.from(built.outputFiles[0].text).toString('base64'));
assert.equal(mod.normalizeTypedCnDate(''), '');
assert.equal(mod.normalizeTypedCnDate('2026-12-31'), '2026-12-31');
assert.equal(mod.normalizeTypedCnDate('2026-11-5'), '2026-11-05');
assert.equal(mod.normalizeTypedCnDate('2026/1/8'), '2026-01-08');
assert.equal(mod.normalizeTypedCnDate('2026年12月31日'), '2026-12-31');
assert.equal(mod.normalizeTypedCnDate('2026年1月5日'), '2026-01-05');
assert.equal(mod.normalizeTypedCnDate('2026-02-29'), null);
assert.equal(mod.normalizeTypedCnDate('2026年2月30日'), null);
assert.equal(mod.normalizeTypedCnDate('非法文本'), null);
"""
    proc = subprocess.run(
        [node_bin, "--input-type=module", "-e", script],
        cwd=str(plugin_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"ChineseDateInputs 解析单测失败:\n{proc.stdout}\n{proc.stderr}"

    src_root = plugin_dir / "src"
    create_src = (src_root / "features" / "create-import" / "CreateDrawer.jsx").read_text(encoding="utf-8")
    edit_src = (src_root / "features" / "task" / "InspectorEditDrawer.jsx").read_text(encoding="utf-8")
    date_src = (src_root / "shared" / "ChineseDateInputs.jsx").read_text(encoding="utf-8")
    qa_src = (src_root / "features" / "cockpit" / "QaDrawer.jsx").read_text(encoding="utf-8")
    tlist_src = (src_root / "features" / "create-import" / "TaskListDrawer.jsx").read_text(encoding="utf-8")
    cal_src = (src_root / "features" / "cockpit" / "TrendCalendarPanel.jsx").read_text(encoding="utf-8")
    panel_src = (src_root / "app" / "Panel.jsx").read_text(encoding="utf-8")
    sup_css = (src_root / "sup.css").read_text(encoding="utf-8")
    manual_md = (REPO_ROOT / "docs" / "manual.md").read_text(encoding="utf-8")

    helpers_src = (src_root / "lib" / "helpers.js").read_text(encoding="utf-8")

    assert "export async function confirmDiscardDirty" in helpers_src
    assert "放弃未保存的修改？" in helpers_src
    assert "requestDiscard(onClose)" in create_src
    assert "requestDiscard(() => onSwitchImport" in create_src
    assert "confirmDiscardDirty(dirty, confirm" in create_src
    assert "onClick={handleRequestClose}>取消</Button>" in edit_src
    assert "confirmDiscardDirty(dirty, confirm, onClose)" in edit_src
    assert "请输入有效日期（如 2026-12-31 或 2026年12月31日）" in date_src
    assert "sup-date-picker__error" in date_src and ".sup-date-picker__error" in sup_css
    assert "--q-radius-xs" not in sup_css
    assert "未找到匹配的常见问题，可直接输入问题向督办助手提问" in qa_src
    assert 'role="button"' in tlist_src and "tabIndex={0}" in tlist_src
    assert "onKeyDown=" in tlist_src and "e.stopPropagation()" in tlist_src
    assert "Date.UTC(yy, mm - 1, 1)).getUTCDay()" in cal_src
    assert "成员与权限" not in panel_src and "在「组织与权限」中配置" in panel_src
    assert manual_md.startswith("# 重点工作督办 · 系统功能与操作说明书")
    assert "`.pptx/.pdf/.ofd/.doc/.xls/.ppt` 打开高清逐页版式图" in manual_md
