"""智慧督办 v2.7（1.0.10）两级领导权责闭环、向大领导汇报机制与可配置视野隔离契约测试：
1. 5 大预置类别全部默认开启 issue_leader=True & lead_leader=True，新建/导入自动默认绑定单位主要负责人（大领导）与主办分管领导（牵头领导），且支持显式修改或清空；
2. 跨部门（1 主办 + N 配合）全单统管闭环：1.2 完成标准与 2.1 完结销项均先由「主办分管领导（整单牵头领导）」统揽签署把关汇报意见，再呈送「任务下达领导（大领导）」终审/四档打分，且大领导动作卡显式透出 leader_endorsements；
3. 常态「推进中」由牵头领导把关审结减负；异常「延期 / 滞后」经牵头领导核实把关自动升级呈报任务下达领导（大领导）；
4. 牵头领导随时发起「阶段汇报」（POST /tasks/{id}/leader-reports）→ 大领导待办审阅批复（POST /leader-reports/{id}/review）并支持一键转下发最新工作要求；
5. 大领导下达最新要求按责任链同步推送【牵头领导 + 部门负责人 + 具体执行人 + 督办专责】；
6. 驾驶舱与任务视野默认严格分管隔离（牵头领导只看本人牵头/分管部门下的任务，任务下达领导/大领导看全部任务），并支持通过 PUT /api/admin/org/leader-policy 动态配置默认下达领导、特批全局视野领导及分管领导全局视野切换开关。
"""

import asyncio
import json
import os
import sys
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, event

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

from app import auth_org, categories, cockpit, db, reports, tasks_flow  # noqa: E402


class _FakeReq:
    def __init__(self, *, method="POST", json_body=None, query_params=None):
        self.method = method
        self._json = json_body or {}
        self.query_params = query_params or {}
        self.headers = {"origin": "https://localhost:8443"}
        self.cookies = {}

    async def json(self):
        return self._json


def _make_v27_engine():
    eng = create_engine("sqlite:///:memory:")

    @event.listens_for(eng, "connect")
    def _reg_funcs(dbapi_conn, _rec):
        dbapi_conn.create_function("now", 0, lambda: "2026-12-02T12:00:00")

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
                updated_at TEXT DEFAULT '2026-12-01',
                created_at TEXT DEFAULT '2026-12-01',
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
                created_at TEXT DEFAULT '2026-12-02T10:00:00',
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
                plan_submitted_at TEXT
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
                created_at TEXT DEFAULT '2026-12-02T10:00:00'
            );
            CREATE TABLE sup_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                period_kind TEXT DEFAULT 'weekly',
                period_start TEXT DEFAULT '2026-11-30',
                period_end TEXT DEFAULT '2026-12-06',
                status TEXT DEFAULT 'open',
                late BOOLEAN DEFAULT 0,
                report_status TEXT DEFAULT '',
                progress_note TEXT DEFAULT '',
                progress_pct REAL,
                delay_note TEXT DEFAULT '',
                submitted_by TEXT,
                submitted_at TEXT,
                created_at TEXT DEFAULT '2026-12-02T10:00:00'
            );
            CREATE TABLE sup_report_checks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                report_id INTEGER NOT NULL,
                has_issue BOOLEAN DEFAULT 0,
                category TEXT DEFAULT '',
                opinion TEXT DEFAULT '',
                created_at TEXT DEFAULT '2026-12-02T10:00:00'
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
                created_at TEXT DEFAULT '2026-12-02T10:00:00'
            );
            CREATE TABLE sup_task_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code_a TEXT NOT NULL,
                code_b TEXT NOT NULL,
                reason TEXT DEFAULT '',
                created_by TEXT DEFAULT '',
                created_at TEXT DEFAULT '2026-12-02T10:00:00'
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
                created_at TEXT DEFAULT '2026-12-02T10:00:00'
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
                created_at TEXT DEFAULT '2026-12-02T10:00:00',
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
                created_at TEXT DEFAULT '2026-12-02T10:00:00'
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
                created_at TEXT DEFAULT '2026-12-02T10:00:00'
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
                updated_at TEXT DEFAULT '2026-12-02T10:00:00'
            );

            INSERT INTO departments (id, name, enabled, sort_no) VALUES
                (10, '数据资产运营中心', 1, 1),
                (20, '数字平台架构中心', 1, 2),
                (30, '技术发展部', 1, 3);

            INSERT INTO dept_roles (dept_id, role, username) VALUES
                (10, 'head', 'duanli'), (10, 'admin', 'zhuyunyou'), (10, 'leader', 'tangweizhong'),
                (20, 'head', 'wangjizhe'), (20, 'admin', 'wulinxia'), (20, 'leader', 'xielujiang'),
                (30, 'head', 'zhangxing'), (30, 'admin', 'huluona'), (30, 'leader', 'daicheng');

            INSERT INTO user_departments (username, dept_id) VALUES
                ('caowenzhong', 10), ('duanli', 10),
                ('chenlu', 20), ('wangjizhe', 20),
                ('denglingli', 30), ('zhangxing', 30);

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
            "tangweizhong",
            "xielujiang",
            "daicheng",
            "zhengying",
            "yikedeng",
            "dengjunlin",
            "duanli",
            "zhuyunyou",
            "caowenzhong",
            "wangjizhe",
            "wulinxia",
            "chenlu",
            "zhangxing",
            "huluona",
            "denglingli",
        )
    }
    fake_names = {
        "zhangjinming": "张津铭",
        "tangweizhong": "汤卫中",
        "xielujiang": "谢禄江",
        "daicheng": "戴诚",
        "zhengying": "郑颖",
        "yikedeng": "易剋燈",
        "dengjunlin": "邓钧霖",
        "duanli": "段立",
        "wangjizhe": "王吉哲",
        "caowenzhong": "曹文忠",
        "chenlu": "陈露",
        "zhangxing": "张兴",
        "denglingli": "邓灵莉",
    }
    st = ExitStack()
    for mod in (db, auth_org, categories, tasks_flow, reports, cockpit):
        if hasattr(mod, "engine"):
            st.enter_context(patch.object(mod, "engine", eng))
    st.enter_context(patch.object(auth_org, "_users_directory", return_value=fake_users))
    st.enter_context(patch.object(auth_org, "_real_names_map", return_value=fake_names))
    st.enter_context(patch.object(tasks_flow, "_real_names_map", return_value=fake_names))
    st.enter_context(patch.object(cockpit, "_real_names_map", return_value=fake_names))
    st.enter_context(patch.object(reports, "_run_qc_jobs_async", lambda *_a, **_kw: None))
    return st


def test_default_leader_binding_and_explicit_override():
    eng = _make_v27_engine()
    with _patch_all(eng):
        cats = categories.sup_categories(_FakeReq(method="GET"))
        with patch.object(categories, "_require_user", return_value=("yikedeng", None)):
            cats = categories.sup_categories(_FakeReq(method="GET"))["categories"]
        cat_by_code = {c["code"]: c for c in cats}
        assert cat_by_code["YDMB"]["config"]["fields"]["issue_leader"] is True
        assert cat_by_code["LDZS"]["config"]["fields"]["issue_leader"] is True

        # 1) 未传 issue_leaders 时自动默认带入大领导 zhangjinming，且主办部门自动带出分管领导 tangweizhong
        with patch.object(tasks_flow, "_require_inspector", return_value=("yikedeng", None)):
            r1 = asyncio.run(
                tasks_flow.sup_create_task(
                    _FakeReq(
                        json_body={
                            "category_id": cat_by_code["LDZS"]["id"],
                            "title": "批示件：夯实数据血缘核查机制",
                            "resp_dept_ids": [10],
                        }
                    )
                )
            )
        assert r1["id"] > 0
        with patch.object(tasks_flow, "_require_user", return_value=("yikedeng", None)):
            det1 = tasks_flow.sup_task_detail(r1["id"], _FakeReq(method="GET"))
        assert det1["issue_leaders"] == ["zhangjinming"]
        assert det1["lead_leaders"] == ["tangweizhong"]

        # 2) 专责在界面显式修改牵头领导或清空下达领导时 100% 尊重配置，绝不写死
        with patch.object(tasks_flow, "_require_inspector", return_value=("yikedeng", None)):
            r2 = asyncio.run(
                tasks_flow.sup_create_task(
                    _FakeReq(
                        json_body={
                            "category_id": cat_by_code["ZYH"]["id"],
                            "title": "部门内部专项：支持自定义任意牵头领导并清空下达领导",
                            "resp_dept_ids": [10],
                            "lead_leaders": ["zhengying"],
                            "_lead_leaders_explicit": True,
                            "issue_leaders": [],
                            "_issue_leaders_explicit": True,
                        }
                    )
                )
            )
        with patch.object(tasks_flow, "_require_user", return_value=("yikedeng", None)):
            det2 = tasks_flow.sup_task_detail(r2["id"], _FakeReq(method="GET"))
        assert det2["lead_leaders"] == ["zhengying"]
        assert det2["issue_leaders"] == []


def test_cross_dept_lead_endorsement_delay_escalation_and_leader_report_flow():
    eng = _make_v27_engine()
    with _patch_all(eng):
        with patch.object(categories, "_require_user", return_value=("yikedeng", None)):
            zyh_id = next(
                c["id"]
                for c in categories.sup_categories(_FakeReq(method="GET"))["categories"]
                if c["code"] == "ZYH"
            )

        # 建单：1 主办(数据中心10 -> 汤卫中) + 1 配合(平台中心20 -> 谢禄江)，默认下达领导=张津铭
        with patch.object(tasks_flow, "_require_inspector", return_value=("yikedeng", None)):
            created = asyncio.run(
                tasks_flow.sup_create_task(
                    _FakeReq(
                        json_body={
                            "category_id": zyh_id,
                            "title": "跨中心推进营销2.0与数据中台贯通",
                            "resp_dept_ids": [10],
                            "coop_dept_ids": [20],
                            "branch_configs": {
                                "10": {"executor": "caowenzhong"},
                                "20": {"executor": "chenlu"},
                            },
                        }
                    )
                )
            )
        tid = created["id"]

        # 1.2 两支线提交完成标准：主办支线汤卫中后置合并至全单汇总把关，配合支线经王吉哲 -> 谢禄江审核
        with patch.object(tasks_flow, "_require_browser", return_value=("caowenzhong", None)):
            asyncio.run(
                tasks_flow.sup_branch_plan(
                    tid,
                    10,
                    _FakeReq(json_body={"standard": "完成血缘映射规则", "deadline": "2026-12-20", "freq": "weekly"}),
                )
            )
        with patch.object(tasks_flow, "_require_browser", return_value=("chenlu", None)):
            asyncio.run(
                tasks_flow.sup_branch_plan(
                    tid,
                    20,
                    _FakeReq(json_body={"standard": "完成接口联调联试", "deadline": "2026-12-18", "freq": "weekly"}),
                )
            )

        for actor in ("duanli", "wangjizhe", "xielujiang"):
            with patch.object(tasks_flow, "_require_user", return_value=(actor, None)):
                d_cur = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
            for st in d_cur["accept_steps"]:
                if st["status"] == "active" and st["approver"] == actor:
                    with patch.object(tasks_flow, "_require_browser", return_value=(actor, None)):
                        asyncio.run(
                            tasks_flow.sup_step_act(
                                st["id"], _FakeReq(json_body={"action": "approve", "comment": f"{actor}支线审核通过"})
                            )
                        )

        # 全单汇总第 1 步：必须轮到整单牵头领导汤卫中统揽主配签署把关汇报意见！
        with patch.object(tasks_flow, "_require_user", return_value=("tangweizhong", None)):
            d_sum1 = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
        act_twz = next(a for a in d_sum1["my_actions"] if a["kind"] == "approve_accept")
        assert act_twz["is_reporting_to_issuer"] is True
        with patch.object(tasks_flow, "_require_browser", return_value=("tangweizhong", None)):
            asyncio.run(
                tasks_flow.sup_step_act(
                    act_twz["step_id"],
                    _FakeReq(json_body={"action": "approve", "comment": "主配标准衔接清晰，呈请张总审定"}),
                )
            )

        # 全单汇总第 2 步：轮到大领导张津铭，且动作卡显式透出汤卫中的汇报意见 leader_endorsements！
        with patch.object(tasks_flow, "_require_user", return_value=("zhangjinming", None)):
            d_sum2 = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
        act_zjm = next(a for a in d_sum2["my_actions"] if a["kind"] == "approve_accept")
        assert any("呈请张总审定" in ed["comment"] for ed in act_zjm["leader_endorsements"])
        with patch.object(tasks_flow, "_require_browser", return_value=("zhangjinming", None)):
            asyncio.run(
                tasks_flow.sup_step_act(
                    act_zjm["step_id"],
                    _FakeReq(json_body={"action": "approve", "comment": "同意立项生效"}),
                )
            )

        with patch.object(tasks_flow, "_require_user", return_value=("yikedeng", None)):
            assert tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))["stage"] == "active"

        # 2.1 常态「推进中」填报：仅审至牵头领导汤卫中即 done，不打扰大领导张津铭
        with patch.object(reports, "_require_browser", return_value=("caowenzhong", None)):
            res_norm = asyncio.run(
                reports.sup_branch_report_submit(
                    tid,
                    10,
                    _FakeReq(json_body={"report_status": "推进中", "progress_note": "已完成50%字段梳理", "progress_pct": 50}),
                )
            )
        for actor in ("duanli", "tangweizhong"):
            with patch.object(tasks_flow, "_require_user", return_value=(actor, None)):
                d_rp = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
            for st in d_rp["report_steps"]:
                if st["status"] == "active" and st["approver"] == actor:
                    with patch.object(tasks_flow, "_require_browser", return_value=(actor, None)):
                        asyncio.run(tasks_flow.sup_step_act(st["id"], _FakeReq(json_body={"action": "approve"})))
        with patch.object(reports, "_require_user", return_value=("zhangjinming", None)):
            rep_det = reports.sup_report_detail(res_norm["report_id"], _FakeReq(method="GET"))
        assert rep_det["status"] == "done"
        assert all(s["approver"] != "zhangjinming" for s in rep_det["steps"])

        # 2.1 异常「延期」填报：经本中心主任(王吉哲) -> 本中心分管领导(谢禄江，不串他中心领导) -> 自动升级呈报大领导张津铭！
        with patch.object(reports, "_require_browser", return_value=("chenlu", None)):
            asyncio.run(
                reports.sup_branch_report_submit(
                    tid,
                    20,
                    _FakeReq(
                        json_body={
                            "report_status": "延期",
                            "progress_note": "接口联调因防火墙策略待批顺延",
                            "delay_note": "跨网段安全策略审批延迟2天",
                            "progress_pct": 40,
                        }
                    ),
                )
            )
        for actor in ("wangjizhe", "xielujiang"):
            with patch.object(tasks_flow, "_require_user", return_value=(actor, None)):
                d_rp2 = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
            for st in d_rp2["report_steps"]:
                if st["status"] == "active" and st["approver"] == actor:
                    with patch.object(tasks_flow, "_require_browser", return_value=(actor, None)):
                        asyncio.run(
                            tasks_flow.sup_step_act(
                                st["id"],
                                _FakeReq(json_body={"action": "approve", "comment": f"{actor}已督促网安加急放通"}),
                            )
                        )
        # 此时直接升级呈报给大领导张津铭，且张津铭看到本中心分管领导谢禄江的核实把关意见！
        with patch.object(tasks_flow, "_require_user", return_value=("zhangjinming", None)):
            d_zjm_delay = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
        act_delay = next(a for a in d_zjm_delay["my_actions"] if a["kind"] == "approve_report")
        assert any("xielujiang" == ed["approver"] for ed in act_delay["leader_endorsements"])
        assert all("tangweizhong" != ed["approver"] for ed in act_delay["leader_endorsements"])
        with patch.object(tasks_flow, "_require_browser", return_value=("zhangjinming", None)):
            asyncio.run(
                tasks_flow.sup_step_act(
                    act_delay["step_id"],
                    _FakeReq(json_body={"action": "approve", "comment": "知悉，抓紧闭环"}),
                )
            )

        # 牵头领导汤卫中随时发起「向任务下达领导阶段汇报」 -> 张津铭审阅并勾选同步转最新要求下发全责任链！
        with patch.object(tasks_flow, "_require_browser", return_value=("tangweizhong", None)):
            lr_res = asyncio.run(
                tasks_flow.sup_leader_report_create(
                    tid,
                    _FakeReq(json_body={"summary": "防火墙策略已放通，主配两中心将于本周五前完成全量联调。"}),
                )
            )
        assert lr_res["ok"] is True
        zjm_todos = tasks_flow._my_todos("zhangjinming")
        assert any(td["kind"] == "leader_report_review" and td["leader_report_id"] == lr_res["id"] for td in zjm_todos)

        with patch.object(tasks_flow, "_require_browser", return_value=("zhangjinming", None)):
            rev_res = asyncio.run(
                tasks_flow.sup_leader_report_review(
                    lr_res["id"],
                    _FakeReq(
                        json_body={
                            "reply_comment": "务必于周五17点前附上联调压测报告",
                            "sync_directive": True,
                        }
                    ),
                )
            )
        assert rev_res["ok"] is True and rev_res["directive_id"] is not None

        # 验证最新要求四方直达：牵头领导(tangweizhong, xielujiang) + 部门主任(duanli, wangjizhe) + 执行人(caowenzhong, chenlu) + 督办专责(yikedeng) 全收到，下达人本人(zhangjinming)不收
        for must_have in ("tangweizhong", "xielujiang", "duanli", "wangjizhe", "caowenzhong", "chenlu", "yikedeng"):
            u_todos = tasks_flow._my_todos(must_have)
            assert any(td["kind"] == "directive" and td["task_id"] == tid for td in u_todos), must_have
        assert not any(td["kind"] == "directive" for td in tasks_flow._my_todos("zhangjinming"))


def test_cockpit_leader_strict_isolation_and_configurable_policy():
    eng = _make_v27_engine()
    with _patch_all(eng):
        with patch.object(categories, "_require_user", return_value=("yikedeng", None)):
            zyh_id = categories.sup_categories(_FakeReq(method="GET"))["categories"][0]["id"]

        # 建两张单：单1属数据中心(10 -> 汤卫中牵头)，单2属技术发展部(30 -> 戴诚牵头)
        with patch.object(tasks_flow, "_require_inspector", return_value=("yikedeng", None)):
            t1 = asyncio.run(
                tasks_flow.sup_create_task(
                    _FakeReq(json_body={"category_id": zyh_id, "title": "数据中心专属事项", "resp_dept_ids": [10]})
                )
            )
            t2 = asyncio.run(
                tasks_flow.sup_create_task(
                    _FakeReq(json_body={"category_id": zyh_id, "title": "技发部专属事项", "resp_dept_ids": [30]})
                )
            )

        # 1) 默认策略下（allow_company_view=False）：
        #    - 汤卫中在驾驶舱与任务列表中只看到单1（自己分管/牵头部门下的任务），看不到戴诚的单2！
        #    - 大领导张津铭看到全部 2 张单，且返回 leaders 排行元数据！
        with patch.object(cockpit, "_require_user", return_value=("tangweizhong", None)):
            ds_twz = cockpit.sup_cockpit_dataset(_FakeReq(method="GET", query_params={"view_mode": "all"}))
        assert [t["id"] for t in ds_twz["tasks"]] == [t1["id"]]
        assert ds_twz["allow_leader_company_switch"] is False

        with patch.object(tasks_flow, "_require_user", return_value=("tangweizhong", None)):
            list_twz = tasks_flow.sup_tasks(_FakeReq(method="GET"))["tasks"]
        assert [t["id"] for t in list_twz] == [t1["id"]]

        with patch.object(cockpit, "_require_user", return_value=("zhangjinming", None)):
            ds_zjm = cockpit.sup_cockpit_dataset(_FakeReq(method="GET"))
        assert {t["id"] for t in ds_zjm["tasks"]} == {t1["id"], t2["id"]}
        assert ds_zjm["scope_type"] == "company"
        assert {"tangweizhong", "daicheng"} <= {l["username"] for l in ds_zjm["leaders"]}

        # 2) 管理员通过 PUT /api/admin/org/leader-policy 开启 allow_company_view=True 后，分管领导可切换查看全公司总览
        with patch.object(auth_org, "_require_admin", return_value=("dengjunlin", None)):
            pol_res = auth_org.admin_set_leader_policy(
                _FakeReq(method="PUT"),
                {"allow_company_view": True, "global_view_leaders": ["zhengying"]},
            )
        assert pol_res["ok"] is True
        assert pol_res["leader_policy"]["allow_company_view"] is True

        with patch.object(cockpit, "_require_user", return_value=("tangweizhong", None)):
            ds_twz_all = cockpit.sup_cockpit_dataset(_FakeReq(method="GET", query_params={"view_mode": "all"}))
        assert {t["id"] for t in ds_twz_all["tasks"]} == {t1["id"], t2["id"]}
        assert ds_twz_all["allow_leader_company_switch"] is True


def test_repeated_minutes_import_deterministic_verbatim_lock():
    """验证首次导入与第二次重导：即使大模型发生前截断、重度概括归纳或将单条拆成多条，系统均 100% 锁定纪要原文一字不落。"""
    from sqlalchemy import text
    from app import ai_assist

    eng = _make_v27_engine()
    raw_minutes = (
        "2026年10月19日周例会纪要\n"
        "会议强调，一是本周检修任务多、风险等级高，相关中心切勿掉以轻心，要扎实稳妥完成检修任务。"
        "二是为保障市公司安控系统调试期间电网安全稳定运行，相关部门、中心要主动对接市公司，以书面形式明确安控通道保障要求。\n"
        "一、信息通信专业工作方面\n"
        "1.技发部牵头，根据国网科技指南，做好2027年科技项目储备工作。\n"
    )
    expected_titles = [
        "本周检修任务多、风险等级高，相关中心切勿掉以轻心，要扎实稳妥完成检修任务。",
        "为保障市公司安控系统调试期间电网安全稳定运行，相关部门、中心要主动对接市公司，以书面形式明确安控通道保障要求。",
        "技发部牵头，根据国网科技指南，做好2027年科技项目储备工作。",
    ]
    with _patch_all(eng), patch.object(ai_assist, "engine", eng):
        with eng.begin() as conn:
            imp_id = conn.execute(
                text(
                    "INSERT INTO sup_imports (category_id, filename, text, normalized, status, created_by)"
                    " VALUES (1, '周例会纪要.docx', :txt, :norm, 'pending', 'yikedeng') RETURNING id"
                ),
                {
                    "txt": raw_minutes,
                    "norm": json.dumps({"kind": "doc", "text": raw_minutes}, ensure_ascii=False),
                },
            ).scalar()

        # 第一次导入：模拟大模型截掉前半句
        def _llm_round1(_sys, _usr, **_kw):
            return [
                {"title": "扎实稳妥完成本周高风险检修任务", "l1_name": "大安全生产", "assign_date": "2026-10-19"},
                {"title": "主动对接市公司，以书面形式明确安控通道保障要", "l1_name": "电力保供"},
                {"title": "技发部做好科技储备", "l1_name": "信息", "resp_dept_names": ["技术发展部"]},
            ]

        # 第二次重导：模拟大模型大幅归纳改写并擅自多拆出一条碎片
        def _llm_round2(_sys, _usr, **_kw):
            return [
                {"index": 0, "title": "强化高风险检修管理", "l1_name": "大安全生产", "assign_date": "2026-10-19"},
                {"index": 1, "title": "明确安控调试通道保障要求", "l1_name": "电力保供"},
                {"title": "多拆出的碎片干扰项", "l1_name": "电力保供"},
                {"index": 2, "title": "组织开展明年科技项目立项储备", "l1_name": "信息", "resp_dept_names": ["技术发展部"]},
            ]

        for mock_fn in (_llm_round1, _llm_round2):
            with patch.object(ai_assist, "_require_inspector", return_value=("yikedeng", None)), patch.object(
                ai_assist, "call_gateway_json", side_effect=mock_fn
            ):
                res = asyncio.run(ai_assist.sup_import_ai_extract(imp_id, _FakeReq()))
            cands = res["candidates"]
            assert [c["title"] for c in cands] == expected_titles
            assert [c["is_emphasis"] for c in cands] == [True, True, False]
            assert cands[2]["resp_dept_ids"] == [30]
            assert cands[2]["lead_leaders"] == ["daicheng"]
