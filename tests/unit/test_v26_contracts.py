"""智慧督办 v2.6（1.0.7）需求迭代全量单元契约测试：
1. 一二三级标准分类词库（112 条预置词条、级联树、Excel 合并行导入与模板导出）；
2. 会议纪要原文一字不落抽取 + 重点条目（一是/二是/三是/四是）is_emphasis=True 与常规子项（1. 2.）is_emphasis=False + 原文自动回Snap保护；
3. 立项/导入多部门牵头领导（lead_leaders）全支线透传 + 统一纳入督办统计（included=True）+ 备注与监管主任清零；
4. 部门派单错派双通道：① 退回督办专责（returned_inspector + 专责待办与关注栏 + 专责维护重派自动销号）与 ② 跨部门直接转发（transfer_dept + 目标主任待办 + 时间线留痕）；
5. 确认完成标准：草稿「保存」（draft=True 保留 pending_plan）与正式「提交」（draft=False 缺失 dept_head 自动回填防死锁、移出执行人本人待办、流转至部门负责人审核）；
6. 前端 1.0.7 源码契约（DatePickerCn 输入即时归一化、候选缩略框、三级分类仅专责可见、卡片化详情、确认完成标准保存+提交、退回专责+转发其他部门）。
"""

import asyncio
import io
import json
import os
import sys
from contextlib import ExitStack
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
os.environ.setdefault("DSH_PLATFORM_INTERNAL_URL", "http://127.0.0.1:59999")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DSH_SUPERVISION_SCHEDULER", "0")

from app import ai_assist, auth_org, categories, db, reports, tasks_flow  # noqa: E402


class _FakeUpload:
    def __init__(self, filename: str, content: bytes):
        self.filename = filename
        self._content = content

    async def read(self) -> bytes:
        return self._content


class _FakeReq:
    def __init__(self, *, method="POST", json_body=None, form_data=None, query_params=None):
        self.method = method
        self._json = json_body
        self._form = form_data or {}
        self.query_params = query_params or {}
        self.headers = {"origin": "https://localhost:8443"}
        self.cookies = {}

    async def json(self):
        return self._json or {}

    async def form(self):
        return self._form


def _make_v26_engine():
    eng = create_engine("sqlite:///:memory:")

    @event.listens_for(eng, "connect")
    def _reg_funcs(dbapi_conn, _rec):
        dbapi_conn.create_function("now", 0, lambda: "2026-12-02T10:00:00")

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
            CREATE TABLE dept_roles (dept_id INTEGER, role TEXT, username TEXT);
            CREATE TABLE user_departments (username TEXT, dept_id INTEGER);
            CREATE TABLE platform_roles (role TEXT, username TEXT);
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
                created_at TEXT DEFAULT '2026-12-01'
            );
            CREATE TABLE sup_l1_l2_dict (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                l1_name TEXT NOT NULL,
                l2_name TEXT NOT NULL,
                l3_name TEXT NOT NULL DEFAULT '',
                sort_no INTEGER DEFAULT 100,
                enabled BOOLEAN DEFAULT 1,
                created_by TEXT DEFAULT 'system',
                updated_at TEXT DEFAULT '2026-12-01',
                created_at TEXT DEFAULT '2026-12-01',
                UNIQUE (l1_name, l2_name, l3_name)
            );
            CREATE TABLE sup_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_id INTEGER,
                seq INTEGER,
                seq_no INTEGER,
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
                activated_at TEXT,
                archived_at TEXT,
                created_by TEXT DEFAULT 'insp',
                created_at TEXT DEFAULT '2026-12-02T09:00:00+08:00'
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
                score TEXT,
                status TEXT DEFAULT 'active',
                line_status TEXT DEFAULT 'pending_assign',
                acked_at TEXT,
                acked_by TEXT,
                plan_submitted_at TEXT
            );
            CREATE TABLE sup_steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                report_id INTEGER,
                dept_id INTEGER,
                stage TEXT NOT NULL,
                step_group TEXT NOT NULL DEFAULT 'branch',
                round INTEGER NOT NULL DEFAULT 1,
                step_no INTEGER NOT NULL,
                role TEXT NOT NULL,
                approver TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'approve',
                status TEXT NOT NULL,
                score TEXT,
                comment TEXT DEFAULT '',
                acted_at TEXT,
                created_at TEXT DEFAULT '2026-12-02T09:00:00+08:00'
            );
            CREATE TABLE sup_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                dept_id INTEGER,
                period_kind TEXT NOT NULL,
                period_start TEXT NOT NULL,
                period_end TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                late BOOLEAN DEFAULT 0,
                report_status TEXT DEFAULT '',
                progress_note TEXT DEFAULT '',
                progress_pct REAL,
                delay_note TEXT DEFAULT '',
                submitted_by TEXT,
                submitted_at TEXT,
                created_at TEXT DEFAULT '2026-12-02T09:00:00+08:00'
            );
            CREATE TABLE sup_report_checks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                report_id INTEGER NOT NULL,
                task_id INTEGER NOT NULL,
                has_issue BOOLEAN DEFAULT 0,
                category TEXT DEFAULT '',
                opinion TEXT DEFAULT '',
                created_at TEXT DEFAULT '2026-12-02T09:00:00+08:00'
            );
            CREATE TABLE sup_changes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                dept_id INTEGER,
                new_criteria TEXT DEFAULT '',
                new_deadline TEXT DEFAULT '',
                new_freq TEXT DEFAULT '',
                reason TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'flow',
                submitted_by TEXT NOT NULL,
                submitted_at TEXT DEFAULT '2026-12-02T09:00:00+08:00',
                decided_at TEXT
            );
            CREATE TABLE sup_directives (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                author TEXT NOT NULL,
                role TEXT DEFAULT '',
                text TEXT NOT NULL,
                created_at TEXT DEFAULT '2026-12-02T09:00:00+08:00'
            );
            CREATE TABLE sup_directive_targets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                directive_id INTEGER NOT NULL,
                task_id INTEGER NOT NULL,
                username TEXT NOT NULL,
                target_role TEXT NOT NULL,
                acked_at TEXT
            );
            CREATE TABLE sup_assessments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                note TEXT NOT NULL,
                file_name TEXT DEFAULT '',
                file_data TEXT DEFAULT '',
                mime_type TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'flow',
                created_by TEXT NOT NULL,
                created_at TEXT DEFAULT '2026-12-02T09:00:00+08:00',
                decided_at TEXT
            );
            CREATE TABLE sup_attachments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                task_code TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id INTEGER NOT NULL,
                file_name TEXT NOT NULL,
                mime_type TEXT NOT NULL,
                file_size INTEGER DEFAULT 0,
                file_data TEXT NOT NULL,
                uploaded_by TEXT NOT NULL,
                created_at TEXT DEFAULT '2026-12-02T09:00:00+08:00'
            );
            CREATE TABLE sup_task_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code_a TEXT NOT NULL,
                code_b TEXT NOT NULL,
                reason TEXT DEFAULT '',
                created_by TEXT DEFAULT '',
                created_at TEXT DEFAULT '2026-12-02T09:00:00+08:00',
                UNIQUE (code_a, code_b)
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
                created_at TEXT DEFAULT '2026-12-02T09:00:00+08:00'
            );
            CREATE TABLE sup_mreport_issues (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                period_type TEXT DEFAULT 'monthly',
                month TEXT NOT NULL
            );
            CREATE TABLE sup_mreports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                issue_id INTEGER,
                period_type TEXT DEFAULT 'monthly',
                month TEXT NOT NULL,
                dept_id INTEGER NOT NULL,
                template_id INTEGER,
                status TEXT DEFAULT 'draft',
                sections TEXT DEFAULT '{}',
                tables TEXT DEFAULT '[]',
                reject_reason TEXT DEFAULT '',
                urged_at TEXT,
                submitted_by TEXT,
                submitted_at TEXT,
                version INTEGER DEFAULT 1,
                updated_at TEXT DEFAULT '2026-12-02T09:00:00+08:00'
            );
            """
        )
        conn.execute(
            text(
                "INSERT INTO departments (id, name, enabled, sort_no) VALUES"
                " (10, '数字平台架构中心', 1, 1),"
                " (20, '人工智能中心', 1, 2),"
                " (30, '电力通信调控中心', 1, 3)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO dept_roles (dept_id, role, username) VALUES"
                " (10, 'admin', 'li_head'), (10, 'head', 'li_head'), (10, 'leader', 'vp_wang'),"
                " (20, 'admin', 'ai_head'), (20, 'head', 'ai_head'), (20, 'leader', 'vp_chen'),"
                " (30, 'admin', 'comm_head'), (30, 'head', 'comm_head'), (30, 'leader', 'vp_wang')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO user_departments (username, dept_id) VALUES"
                " ('emp_zhang', 10), ('emp_zhao', 20), ('emp_sun', 30)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO platform_roles (role, username) VALUES"
                " ('principal', 'gm_liu'), ('inspector', 'insp_zhou')"
            )
        )
    with patch.object(categories, "engine", eng):
        categories._seed_presets()
    return eng


def _patch_env(eng, caller: str):
    stack = ExitStack()
    for mod in (db, auth_org, categories, tasks_flow, reports, ai_assist):
        if hasattr(mod, "engine"):
            stack.enter_context(patch.object(mod, "engine", eng))
    directory = {
        "insp_zhou": True,
        "gm_liu": True,
        "vp_wang": True,
        "vp_chen": True,
        "li_head": True,
        "ai_head": True,
        "comm_head": True,
        "emp_zhang": True,
        "emp_zhao": True,
        "emp_sun": True,
    }
    real_names = {
        "insp_zhou": "周专责",
        "gm_liu": "刘总",
        "vp_wang": "王副总",
        "vp_chen": "陈副总",
        "li_head": "李主任",
        "ai_head": "韩主任",
        "comm_head": "赵主任",
        "emp_zhang": "张工",
        "emp_zhao": "赵工",
        "emp_sun": "孙工",
    }
    for mod in (auth_org, tasks_flow, reports):
        if hasattr(mod, "_users_directory"):
            stack.enter_context(patch.object(mod, "_users_directory", return_value=directory))
        if hasattr(mod, "_is_in_supervision_scope"):
            stack.enter_context(patch.object(mod, "_is_in_supervision_scope", return_value=True))
        if hasattr(mod, "_real_names_map"):
            stack.enter_context(patch.object(mod, "_real_names_map", return_value=real_names))
    for mod in (auth_org, categories, tasks_flow, reports, ai_assist):
        if hasattr(mod, "_identify"):
            stack.enter_context(patch.object(mod, "_identify", return_value=(caller, "browser")))
    stack.enter_context(patch.object(auth_org, "_is_admin", return_value=False))
    return stack


def test_v26_three_level_taxonomy_seed_and_excel_import():
    """验证预置三级分类词库（127 条标准词条）、hierarchy 树结构及三列合并空单元格 Excel 导入。"""
    eng = _make_v26_engine()
    with _patch_env(eng, "insp_zhou"):
        res = categories.sup_dict_list(_FakeReq(method="GET"))
        assert len(res["items"]) == len(categories.SEED_L1_L2_L3_DICT) == 127
        assert "信息" in res["hierarchy"]
        assert "数字基础设施" in res["hierarchy"]["信息"]
        assert "云平台" in res["hierarchy"]["信息"]["数字基础设施"]
        assert "信息" in res["hierarchy"]["国网试点任务"]
        assert "打造统一数据底座" in res["hierarchy"]["国网试点任务"]["信息"]

        # 验证三列纵向合并风格 Excel 导入（首行有大标题，L1/L2 空单元格自动延续上一行）
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["公司背景材料及重点工作成效亮点（汇总）", "", ""])
        ws.append(["一级标题", "二级标题", "三级标题"])
        ws.append(["通信（填报说明）", "通信网建设与升级", "光传输网韧性补强"])
        ws.append(["", "", "变电站无线专网覆盖"])
        buf = io.BytesIO()
        wb.save(buf)

        imp_res = asyncio.run(
            categories.sup_dict_import(
                _FakeReq(form_data={"file": _FakeUpload("taxonomy.xlsx", buf.getvalue())})
            )
        )
        assert imp_res["ok"] is True
        assert imp_res["added"] == 2

        after = categories.sup_dict_list(_FakeReq(method="GET"))
        l3_under_comm = after["hierarchy"]["通信"]["通信网建设与升级"]
        assert "光传输网韧性补强" in l3_under_comm
        assert "变电站无线专网覆盖" in l3_under_comm


def test_v26_minutes_verbatim_extraction_and_emphasis_flag():
    """验证周例会纪要原文一字不落回Snap保护：即使大模型擅自缩写，后置校验仍恢复 100% 纪要原文，且正确标记 is_emphasis。"""
    eng = _make_v26_engine()
    minutes_text = (
        "信通公司2026年10月19日周例会纪要\n"
        "2026年10月19日，公司召开周例会。会议强调：\n"
        "一是要全力抓好四季度电网迎峰度冬信息通信保障，数字平台架构中心牵头在10月30日前完成核心业务系统高可用双活切换演练，严防单点故障风险。\n"
        "二是要深化人工智能规模化场景落地，人工智能中心会同数字平台架构中心加快推进两票智能校核助手在基层班组的试用迭代。\n"
        "各部门重点工作安排：\n"
        "1.请电力通信调控中心做好本周秋检光缆割接现场安全督查，严格执行双监护制度。\n"
        "2.请数字平台架构中心推进云平台国产化算力资源池巡检与容量评估。\n"
    )
    with eng.begin() as conn:
        imp_id = conn.execute(
            text(
                "INSERT INTO sup_imports (category_id, filename, text, normalized, status, created_by)"
                " VALUES (1, '2026年10月19日周例会纪要.docx', :txt, :norm, 'pending', 'insp_zhou') RETURNING id"
            ),
            {
                "txt": minutes_text,
                "norm": json.dumps({"kind": "doc", "text": minutes_text}, ensure_ascii=False),
            },
        ).scalar()

    # 模拟大模型擅自缩短了第一条文本，检验 _snap_to_verbatim_segment 自动恢复原文完整句子
    def _mock_extract_llm(_sys, _usr, **_kw):
        return [
            {
                "title": "抓好四季度电网迎峰度冬信息通信保障，10月30日前完成核心业务系统高可用双活切换演练",
                "is_emphasis": True,
                "l1_name": "电力保供",
                "l2_name": "信息通信系统安全稳定保障",
                "l3_name": "",
                "resp_dept_names": ["数字平台架构中心"],
                "coop_dept_names": [],
                "assign_date": "2026-10-19",
                "deadline": "2026-10-30",
            },
            {
                "title": "要深化人工智能规模化场景落地，人工智能中心会同数字平台架构中心加快推进两票智能校核助手在基层班组的试用迭代。",
                "is_emphasis": True,
                "l1_name": "信息",
                "l2_name": "人工智能规模化应用",
                "l3_name": "智能安监",
                "resp_dept_names": ["人工智能中心"],
                "coop_dept_names": ["数字平台架构中心"],
                "assign_date": "2026-10-19",
                "deadline": "",
            },
            {
                "title": "请电力通信调控中心做好本周秋检光缆割接现场安全督查，严格执行双监护制度。",
                "is_emphasis": False,
                "l1_name": "大安全生产",
                "l2_name": "抓好现场作业安全管控",
                "l3_name": "",
                "resp_dept_names": ["电力通信调控中心"],
                "coop_dept_names": [],
                "assign_date": "2026-10-19",
                "deadline": "",
            },
        ]

    with (
        _patch_env(eng, "insp_zhou"),
        patch.object(ai_assist, "call_gateway_json", side_effect=_mock_extract_llm),
    ):
        res = asyncio.run(ai_assist.sup_import_ai_extract(imp_id, _FakeReq()))
        assert res["ok"] is True
        cands = res["candidates"]
        assert len(cands) == 4
        # 第一条必须被恢复为去掉“一是”后的 100% 纪要原文（包含“严防单点故障风险。”），且大模型漏掉的第 4 条亦被完整保真恢复
        assert cands[0]["title"] == (
            "要全力抓好四季度电网迎峰度冬信息通信保障，数字平台架构中心牵头在10月30日前完成核心业务系统高可用双活切换演练，严防单点故障风险。"
        )
        assert cands[0]["is_emphasis"] is True
        assert cands[0]["lead_leaders"] == ["vp_wang"]
        assert cands[1]["is_emphasis"] is True
        assert cands[1]["l3_name"] == "智能安监"
        assert cands[2]["is_emphasis"] is False
        assert cands[3]["title"] == "请数字平台架构中心推进云平台国产化算力资源池巡检与容量评估。"
        assert cands[3]["is_emphasis"] is False


def test_v26_misroute_return_transfer_and_plan_draft_submit_flow():
    """验证错派退回专责/跨部门转发，以及确认完成标准「保存」草稿 +「提交」（含缺失 dept_head 自动回填与待办即刻移出）。"""
    eng = _make_v26_engine()

    # 1. 启用 LDZS（v2.5.8 默认仅启用 ZYH 与 NDMB）并由专责新建任务
    with eng.begin() as conn:
        conn.execute(text("UPDATE sup_categories SET enabled = 1 WHERE id = 5"))
    with _patch_env(eng, "insp_zhou"):
        created = asyncio.run(
            tasks_flow.sup_create_task(
                _FakeReq(
                    json_body={
                        "category_id": 5,  # 领导指示批示任务（现已支持 standard + lead_leader）
                        "title": "推进大模型推理集群网络专线调优",
                        "assign_date": "2026-12-02",
                        "resp_dept_ids": [10],
                        "issue_leaders": ["gm_liu"],
                        "lead_leaders": ["vp_chen"],
                        "included": False,  # 即使传 False 也统一强制纳入督办统计 True
                        "remark": "旧备注参数应被忽略清零",
                    }
                )
            )
        )
        tid = created["id"]
        det0 = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
        assert det0["included"] is True
        assert det0["remark"] == ""
        assert det0["lead_leaders"] == ["vp_chen"]

    # 2. 部门 10 负责人 li_head 发现非本部门职责 -> 路径① 退回督办专责
    with _patch_env(eng, "li_head"):
        todos_before = tasks_flow.sup_todos(_FakeReq(method="GET"))["todos"]
        assert any(t["task_id"] == tid and t["kind"] == "branch_assign" for t in todos_before)

        ret_res = asyncio.run(
            tasks_flow.sup_branch_return_inspector(
                tid, 10, _FakeReq(json_body={"reason": "该推理专线归口通信或AI中心，请专责核实"})
            )
        )
        assert ret_res["ok"] is True
        assert ret_res["line_status"] == "returned_inspector"
        todos_after_ret = tasks_flow.sup_todos(_FakeReq(method="GET"))["todos"]
        assert not any(t["task_id"] == tid for t in todos_after_ret)

    # 3. 督办专责在待办与关注栏看到退回提醒，并通过维护任务改派给部门 30（电力通信调控中心）
    with _patch_env(eng, "insp_zhou"):
        insp_todos = tasks_flow.sup_todos(_FakeReq(method="GET"))["todos"]
        assert any(t["task_id"] == tid and t["kind"] == "branch_returned" for t in insp_todos)
        att_items = reports.sup_attention(_FakeReq(method="GET"))["items"]
        assert any(a["task_id"] == tid and a["category"] == "错派退回重派" for a in att_items)

        upd_res = asyncio.run(
            tasks_flow.sup_update_task(
                tid,
                _FakeReq(
                    method="PATCH",
                    json_body={
                        "category_id": 5,
                        "title": "推进大模型推理集群网络专线调优",
                        "resp_depts": [{"dept_id": 30, "lead_leaders": ["vp_chen"]}],
                        "coop_depts": [],
                    },
                ),
            )
        )
        assert upd_res["ok"] is True
        att_after_reassign = reports.sup_attention(_FakeReq(method="GET"))["items"]
        assert not any(a["task_id"] == tid and a["category"] == "错派退回重派" for a in att_after_reassign)

    # 4. 部门 30 负责人 comm_head 明确该单应由部门 20（人工智能中心）主办 -> 路径② 转发其他部门
    with _patch_env(eng, "comm_head"):
        tr_res = asyncio.run(
            tasks_flow.sup_branch_transfer_dept(
                tid,
                30,
                _FakeReq(json_body={"target_dept_id": 20, "comment": "推理集群归口人工智能中心牵头"}),
            )
        )
        assert tr_res["ok"] is True
        assert tr_res["target_dept_id"] == 20
        assert not any(t["task_id"] == tid for t in tasks_flow.sup_todos(_FakeReq(method="GET"))["todos"])

    # 5. 部门 20 负责人 ai_head 收到派单并指派赵工（emp_zhao），故意将数据库 dept_head 清空测试防死锁自动回填
    with _patch_env(eng, "ai_head"):
        assert any(t["task_id"] == tid and t["kind"] == "branch_assign" for t in tasks_flow.sup_todos(_FakeReq(method="GET"))["todos"])
        asg = asyncio.run(
            tasks_flow.sup_branch_assign(tid, 20, _FakeReq(json_body={"executor": "emp_zhao"}))
        )
        assert asg["ok"] is True

    with eng.begin() as conn:
        conn.execute(text("UPDATE sup_task_depts SET dept_head = NULL WHERE task_id = :t AND dept_id = 20"), {"t": tid})

    # 6. 赵工（emp_zhao）先点「保存」（draft=True），状态保持 pending_plan 且草稿落库；再点「提交」（draft=False），立即移出赵工待办并流转至韩主任（ai_head）！
    with _patch_env(eng, "emp_zhao"):
        z_todos_0 = tasks_flow.sup_todos(_FakeReq(method="GET"))["todos"]
        assert any(t["task_id"] == tid and t["kind"] == "branch_plan" for t in z_todos_0)

        draft_res = asyncio.run(
            tasks_flow.sup_branch_plan(
                tid,
                20,
                _FakeReq(
                    json_body={
                        "draft": True,
                        "standard": "完成推理集群 RoCE 无损网络调优草稿",
                        "deadline": "",
                        "freq": "weekly",
                    }
                ),
            )
        )
        assert draft_res["ok"] is True
        assert draft_res["draft"] is True
        assert draft_res["line_status"] == "pending_plan"
        # 草稿保存后仍在赵工待办中，且预填草稿内容可读
        det_draft = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
        plan_act = next(a for a in det_draft["my_actions"] if a["kind"] == "plan")
        assert plan_act["prefill_note"] == "完成推理集群 RoCE 无损网络调优草稿"

        # 正式提交（即使此前 dept_head 为 NULL，也会从组织树自动回填 ai_head 绝不报 400 卡死）
        sub_res = asyncio.run(
            tasks_flow.sup_branch_plan(
                tid,
                20,
                _FakeReq(
                    json_body={
                        "draft": False,
                        "standard": "12月20日前完成推理集群 RoCE 专线调优并通过压测验收",
                        "deadline": "2026-12-20",
                        "freq": "weekly",
                    }
                ),
            )
        )
        assert sub_res["ok"] is True
        assert sub_res["line_status"] == "pending_accept"

        # 提交后立即从赵工「待我办理」中消失！
        z_todos_after = tasks_flow.sup_todos(_FakeReq(method="GET"))["todos"]
        assert [t for t in z_todos_after if t["task_id"] == tid] == []

    # 7. 验证任务已准确流转到部门负责人韩主任（ai_head）的待审核列表中，且流转事件完整记录退回与转发轨迹
    with _patch_env(eng, "ai_head"):
        head_todos = tasks_flow.sup_todos(_FakeReq(method="GET"))["todos"]
        assert any(t["task_id"] == tid and t["kind"] == "accept_approve" for t in head_todos)
        det_final = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
        actions_recorded = [ev["action"] for ev in det_final["branch_events"]]
        assert actions_recorded == ["return_inspector", "transfer_dept"]


def test_v26_frontend_ui_contracts():
    """验证前端 1.0.7 关键交互与源码契约。"""
    src_root = REPO_ROOT / "plugin" / "dsh-web-supervision" / "src"
    cand_src = (src_root / "features/create-import/CandidateList.jsx").read_text(encoding="utf-8")
    imp_src = (src_root / "features/create-import/ImportDrawer.jsx").read_text(encoding="utf-8")
    crt_src = (src_root / "features/create-import/CreateDrawer.jsx").read_text(encoding="utf-8")
    ov_src = (src_root / "features/task/sections/OverviewSection.jsx").read_text(encoding="utf-8")
    asg_src = (src_root / "features/task/actions/AssignForm.jsx").read_text(encoding="utf-8")
    pln_src = (src_root / "features/task/actions/PlanForm.jsx").read_text(encoding="utf-8")
    todo_src = (src_root / "features/todo/TodoView.jsx").read_text(encoding="utf-8")
    date_src = (src_root / "shared/ChineseDateInputs.jsx").read_text(encoding="utf-8")

    assert "sup-cand-compact" in cand_src
    assert "sup-cand-del-" in cand_src
    assert "DeptLeaderListPicker" in cand_src
    assert "sup-import-issue-leaders" not in imp_src
    assert "sup-cand-issue-" in cand_src
    assert "sup-import-lead-leaders" not in imp_src
    assert "DeptLeaderListPicker" in crt_src
    assert "catFields.l1_l2_l3 !== false && l1Name" in ov_src
    assert "一级分类" in ov_src and "二级分类" in ov_src and "三级分类" in ov_src
    assert "主办部门" in ov_src and "配合部门" in ov_src
    assert "sup-section-card" in ov_src
    assert "退回督办专责" in asg_src and "转发其他部门" in asg_src
    assert "sup-plan-save" in pln_src and "sup-plan-submit" in pln_src
    assert "resolveFlowStage" in todo_src
    assert "normalized" in date_src
