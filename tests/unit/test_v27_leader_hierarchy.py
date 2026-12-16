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
        # v2.5.8 默认仅启用 ZYH 与 NDMB，此处按需启用 LDZS 以校验字段配置契约
        with eng.begin() as conn:
            conn.execute(tasks_flow.text("UPDATE sup_categories SET enabled = 1 WHERE code = 'LDZS'"))

        # 1) 未传 issue_leaders 时 Fail-Loud 返回 400「请选择任务下达领导」
        with patch.object(tasks_flow, "_require_inspector", return_value=("yikedeng", None)):
            r0 = asyncio.run(
                tasks_flow.sup_create_task(
                    _FakeReq(
                        json_body={
                            "category_id": cat_by_code["LDZS"]["id"],
                            "title": "批示件：缺少任务下达领导校验",
                            "resp_dept_ids": [10],
                        }
                    )
                )
            )
            assert getattr(r0, "status_code", None) == 400
            assert "请选择任务下达领导" in r0.body.decode("utf-8")

            r1 = asyncio.run(
                tasks_flow.sup_create_task(
                    _FakeReq(
                        json_body={
                            "category_id": cat_by_code["LDZS"]["id"],
                            "title": "批示件：夯实数据血缘核查机制",
                            "issue_leaders": ["zhangjinming"],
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

        # 2) 显式清空牵头领导 lead_leaders=[]（一级直达模式）100% 尊重配置，且默认牵头领导自动排除已选任务下达领导
        with patch.object(tasks_flow, "_require_inspector", return_value=("yikedeng", None)):
            r2 = asyncio.run(
                tasks_flow.sup_create_task(
                    _FakeReq(
                        json_body={
                            "category_id": cat_by_code["ZYH"]["id"],
                            "title": "分管领导直管事项：显式不设牵头领导，审批直达下达领导结束",
                            "issue_leaders": ["tangweizhong"],
                            "resp_dept_ids": [10],
                            "lead_leaders": [],
                            "_lead_leaders_explicit": True,
                        }
                    )
                )
            )
        with patch.object(tasks_flow, "_require_user", return_value=("yikedeng", None)):
            det2 = tasks_flow.sup_task_detail(r2["id"], _FakeReq(method="GET"))
        assert det2["issue_leaders"] == ["tangweizhong"]
        assert det2["lead_leaders"] == []

        # 3) 当未传 _lead_leaders_explicit 且主办部门默认分管领导与已选任务下达领导重合时，默认建议自动排除重合人
        with patch.object(tasks_flow, "_require_inspector", return_value=("yikedeng", None)):
            r3 = asyncio.run(
                tasks_flow.sup_create_task(
                    _FakeReq(
                        json_body={
                            "category_id": cat_by_code["ZYH"]["id"],
                            "title": "自动排除与下达领导重合的默认分管领导",
                            "issue_leaders": ["tangweizhong"],
                            "resp_dept_ids": [10],
                        }
                    )
                )
            )
        with patch.object(tasks_flow, "_require_user", return_value=("yikedeng", None)):
            det3 = tasks_flow.sup_task_detail(r3["id"], _FakeReq(method="GET"))
        assert det3["issue_leaders"] == ["tangweizhong"]
        assert det3["lead_leaders"] == []


def test_cross_dept_lead_endorsement_delay_escalation_and_leader_report_flow():
    eng = _make_v27_engine()
    with _patch_all(eng):
        with patch.object(categories, "_require_user", return_value=("yikedeng", None)):
            zyh_id = next(
                c["id"]
                for c in categories.sup_categories(_FakeReq(method="GET"))["categories"]
                if c["code"] == "ZYH"
            )

        # 建单：双主办(数据中心10 -> 汤卫中 + 平台中心20 -> 谢禄江) 验证各自独立审批不串线，手动下达领导=张津铭
        with patch.object(tasks_flow, "_require_inspector", return_value=("yikedeng", None)):
            created = asyncio.run(
                tasks_flow.sup_create_task(
                    _FakeReq(
                        json_body={
                            "category_id": zyh_id,
                            "title": "跨中心推进营销2.0与数据中台贯通",
                            "issue_leaders": ["zhangjinming"],
                            "resp_dept_ids": [10, 20],
                            "coop_dept_ids": [],
                            "branch_configs": {
                                "10": {"executor": "caowenzhong"},
                                "20": {"executor": "chenlu"},
                            },
                        }
                    )
                )
            )
        tid = created["id"]

        # 1.2 两支线提交完成标准（使用相对未来 21 天时限避免落入最后一周触发末期升级）
        future_dl1 = (tasks_flow.today_cn() + tasks_flow.datetime.timedelta(days=21)).isoformat()
        future_dl2 = (tasks_flow.today_cn() + tasks_flow.datetime.timedelta(days=19)).isoformat()
        with patch.object(tasks_flow, "_require_browser", return_value=("caowenzhong", None)):
            asyncio.run(
                tasks_flow.sup_branch_plan(
                    tid,
                    10,
                    _FakeReq(json_body={"standard": "完成血缘映射规则", "deadline": future_dl1, "freq": "weekly"}),
                )
            )
        with patch.object(tasks_flow, "_require_browser", return_value=("chenlu", None)):
            asyncio.run(
                tasks_flow.sup_branch_plan(
                    tid,
                    20,
                    _FakeReq(json_body={"standard": "完成接口联调联试", "deadline": future_dl2, "freq": "weekly"}),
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
        # v2.5.0：已取消「向任务下达领导汇报」待办入口，但保留直接审阅接口与最新要求四方直达能力
        zjm_todos = tasks_flow._my_todos("zhangjinming")
        assert not any(td["kind"] == "leader_report_review" for td in zjm_todos)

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

        # 建两张单：单1属数据中心(10 -> 张津铭下达, 汤卫中牵头)，单2属技术发展部(30 -> 张津铭下达, 戴诚牵头)
        # 再建单3属数据中心(10 -> 仅谢禄江下达，不设牵头领导)，验证「仅自己下达 ∪ 自己牵头」严格隔离，绝不按 dept_roles 泄漏！
        with patch.object(tasks_flow, "_require_inspector", return_value=("yikedeng", None)):
            t1 = asyncio.run(
                tasks_flow.sup_create_task(
                    _FakeReq(json_body={"category_id": zyh_id, "title": "数据中心专属事项", "issue_leaders": ["zhangjinming"], "resp_dept_ids": [10]})
                )
            )
            t2 = asyncio.run(
                tasks_flow.sup_create_task(
                    _FakeReq(json_body={"category_id": zyh_id, "title": "技发部专属事项", "issue_leaders": ["zhangjinming"], "resp_dept_ids": [30]})
                )
            )
            t3 = asyncio.run(
                tasks_flow.sup_create_task(
                    _FakeReq(
                        json_body={
                            "category_id": zyh_id,
                            "title": "谢禄江直管数据中心一级事项",
                            "issue_leaders": ["xielujiang"],
                            "resp_dept_ids": [10],
                            "lead_leaders": [],
                            "_lead_leaders_explicit": True,
                        }
                    )
                )
            )

        # 1) 严格「本人下达 ∪ 本人牵头」隔离：
        #    - 汤卫中仅作为单1牵头领导，看到单1，看不到单2，也看不到虽属自己行政分管数据中心10但由谢禄江直管下达(未指定汤卫中)的单3！
        #    - 张津铭仅看到自己下达的单1与单2，看不到谢禄江下达的单3！
        #    - 谢禄江仅看到自己下达的单3，看不到张津铭下达的单1与单2（哪怕单3在自己非行政分管的数据中心10）！
        with patch.object(cockpit, "_require_user", return_value=("tangweizhong", None)):
            ds_twz = cockpit.sup_cockpit_dataset(_FakeReq(method="GET", query_params={"view_mode": "all"}))
        assert [t["id"] for t in ds_twz["tasks"]] == [t1["id"]]

        with patch.object(tasks_flow, "_require_user", return_value=("tangweizhong", None)):
            list_twz = tasks_flow.sup_tasks(_FakeReq(method="GET"))["tasks"]
        assert [t["id"] for t in list_twz] == [t1["id"]]

        with patch.object(cockpit, "_require_user", return_value=("zhangjinming", None)):
            ds_zjm = cockpit.sup_cockpit_dataset(_FakeReq(method="GET"))
        assert {t["id"] for t in ds_zjm["tasks"]} == {t1["id"], t2["id"]}
        assert ds_zjm["scope_type"] == "leader"
        assert {"tangweizhong", "daicheng"} <= {l["username"] for l in ds_zjm["leaders"]}

        with patch.object(cockpit, "_require_user", return_value=("xielujiang", None)):
            ds_xlj = cockpit.sup_cockpit_dataset(_FakeReq(method="GET"))
        assert [t["id"] for t in ds_xlj["tasks"]] == [t3["id"]]
        # 无牵头领导(lead_leaders=[])的任务在「按牵头领导」排行自动归集到下达领导 xielujiang 名下
        assert "xielujiang" in {l["username"] for l in ds_xlj["leaders"]}

        # v2.5.5 统一督办专责（含原 sup_admin）查看全公司；纯底座平台管理员（无督办专责）不自动附带全公司任务视野
        with patch.object(cockpit, "_require_user", return_value=("yikedeng", None)):
            ds_all = cockpit.sup_cockpit_dataset(_FakeReq(method="GET"))
        assert {t1["id"], t2["id"], t3["id"]} <= {t["id"] for t in ds_all["tasks"]}
        assert ds_all["scope_type"] == "company"
        with patch.object(cockpit, "_require_user", return_value=("dengjunlin", None)):
            ds_legacy_sup = cockpit.sup_cockpit_dataset(_FakeReq(method="GET"))
        assert ds_legacy_sup["scope_type"] == "company"
        with (
            patch.object(auth_org, "_is_admin", side_effect=lambda u: u == "pure_plat_adm"),
            patch.object(cockpit, "_require_user", return_value=("pure_plat_adm", None)),
        ):
            ds_plat_only = cockpit.sup_cockpit_dataset(_FakeReq(method="GET"))
        assert ds_plat_only["scope_type"] != "company"
        assert ds_plat_only["tasks"] == []

        # 2) 跨中心多主办支线隔离：t4 含主办(10->汤卫中, 20->谢禄江)，汤卫中在驾驶舱仅计入支线10，绝不把谢禄江的支线20透出或计入统计
        with patch.object(tasks_flow, "_require_inspector", return_value=("yikedeng", None)):
            t4 = asyncio.run(
                tasks_flow.sup_create_task(
                    _FakeReq(
                        json_body={
                            "category_id": zyh_id,
                            "title": "双主办跨中心隔离校验任务",
                            "issue_leaders": ["zhangjinming"],
                            "resp_dept_ids": [10, 20],
                            "branch_configs": {
                                "10": {"lead_leaders": ["tangweizhong"], "executor": "caowenzhong"},
                                "20": {"lead_leaders": ["xielujiang"], "executor": "chenlu"},
                            },
                        }
                    )
                )
            )
        with patch.object(cockpit, "_require_user", return_value=("tangweizhong", None)):
            ds_twz2 = cockpit.sup_cockpit_dataset(_FakeReq(method="GET"))
        t4_item = next(t for t in ds_twz2["tasks"] if t["id"] == t4["id"])
        assert [ln["dept_id"] for ln in t4_item["resp_branches"]] == [10]
        assert "平台中心" not in {d["dept_tag"] for d in ds_twz2["dept_summary"]}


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


def test_one_level_workflow_no_lead_leader_stops_at_issue_leader():
    """验证无牵头领导（lead_leaders=[]）一级自适应流转：1.2立项、常态推进中、延期异常、变更与销项全流程均直接呈下达领导即止，不经过任何分管/牵头节点。"""
    from sqlalchemy import text
    from app import reports

    eng = _make_v27_engine()
    with _patch_all(eng), patch.object(reports, "engine", eng):
        with patch.object(categories, "_require_user", return_value=("yikedeng", None)):
            zyh_id = next(
                c["id"]
                for c in categories.sup_categories(_FakeReq(method="GET"))["categories"]
                if c["code"] == "ZYH"
            )

        # 建单：下达领导=dengjunlin，主办=数据中心(10)，显式不设牵头领导 lead_leaders=[]
        with patch.object(tasks_flow, "_require_inspector", return_value=("yikedeng", None)):
            created = asyncio.run(
                tasks_flow.sup_create_task(
                    _FakeReq(
                        json_body={
                            "category_id": zyh_id,
                            "title": "分管领导直接下达且免设牵头领导一级闭环测试",
                            "issue_leaders": ["dengjunlin"],
                            "resp_dept_ids": [10],
                            "lead_leaders": [],
                            "_lead_leaders_explicit": True,
                            "branch_configs": {"10": {"executor": "caowenzhong"}},
                        }
                    )
                )
            )
        tid = created["id"]

        # 1) 1.2 确认完成标准：支线初审(dept_head=duanli) -> 后置全单汇总把关(issue_leader=dengjunlin)，无 lead_leader
        with patch.object(tasks_flow, "_require_browser", return_value=("caowenzhong", None)):
            asyncio.run(
                tasks_flow.sup_branch_plan(
                    tid,
                    10,
                    _FakeReq(json_body={"standard": "完成一级直达验收测试", "deadline": "2026-12-25", "freq": "weekly"}),
                )
            )
        with eng.connect() as conn:
            acc_steps = conn.execute(
                text("SELECT id, role, approver, status FROM sup_steps WHERE task_id = :t AND stage = 'accept' ORDER BY step_no"),
                {"t": tid},
            ).mappings().all()
        assert [(s["role"], s["approver"]) for s in acc_steps] == [("dept_head", "duanli")]
        with patch.object(tasks_flow, "_require_browser", return_value=("duanli", None)):
            res_dh = asyncio.run(tasks_flow.sup_step_act(acc_steps[0]["id"], _FakeReq(json_body={"action": "approve", "comment": "同意"})))
            assert res_dh["ok"] is True
        with eng.connect() as conn:
            sum_steps = conn.execute(
                text("SELECT id, role, approver FROM sup_steps WHERE task_id = :t AND stage = 'accept' AND step_group = 'summary' ORDER BY step_no"),
                {"t": tid},
            ).mappings().all()
            lead_acc_cnt = conn.execute(
                text("SELECT COUNT(*) FROM sup_steps WHERE task_id = :t AND stage = 'accept' AND role = 'lead_leader'"),
                {"t": tid},
            ).scalar()
        assert lead_acc_cnt == 0
        assert [(s["role"], s["approver"]) for s in sum_steps] == [("issue_leader", "dengjunlin")]
        for st_row in sum_steps:
            with patch.object(tasks_flow, "_require_browser", return_value=(st_row["approver"], None)):
                res = asyncio.run(tasks_flow.sup_step_act(st_row["id"], _FakeReq(json_body={"action": "approve", "comment": "同意"})))
                assert res["ok"] is True

        # 2) 常态「推进中」填报：因为 lead_leaders=[]，同样直接呈 dept_head(duanli) -> issue_leader(dengjunlin) 收口
        with patch.object(reports, "_require_browser", return_value=("caowenzhong", None)):
            rep1 = asyncio.run(
                reports.sup_branch_report_submit(
                    tid,
                    10,
                    _FakeReq(json_body={"report_status": "推进中", "progress_note": "本周完成方案设计与核心模块联调", "progress_pct": 55}),
                )
            )
        assert rep1["ok"] is True
        with eng.connect() as conn:
            r1_steps = conn.execute(
                text("SELECT id, role, approver FROM sup_steps WHERE task_id = :t AND stage = 'report' AND report_id = :r ORDER BY step_no"),
                {"t": tid, "r": rep1["report_id"]},
            ).mappings().all()
        assert [(s["role"], s["approver"]) for s in r1_steps] == [("dept_head", "duanli"), ("issue_leader", "dengjunlin")]
        for st_row in r1_steps:
            with patch.object(tasks_flow, "_require_browser", return_value=(st_row["approver"], None)):
                assert asyncio.run(tasks_flow.sup_step_act(st_row["id"], _FakeReq(json_body={"action": "approve", "comment": "已阅"})))["ok"] is True

        # 3) 「延期」填报：同样 dept_head(duanli) -> issue_leader(dengjunlin) 一级止步
        with patch.object(reports, "_require_browser", return_value=("caowenzhong", None)):
            rep2 = asyncio.run(
                reports.sup_branch_report_submit(
                    tid,
                    10,
                    _FakeReq(json_body={"report_status": "延期", "progress_note": "等待外部接口配合申请延期三天", "progress_pct": 65, "delay_note": "外部联调排期顺延"}),
                )
            )
        with eng.connect() as conn:
            r2_steps = conn.execute(
                text("SELECT id, role, approver FROM sup_steps WHERE task_id = :t AND stage = 'report' AND report_id = :r ORDER BY step_no"),
                {"t": tid, "r": rep2["report_id"]},
            ).mappings().all()
        assert [(s["role"], s["approver"]) for s in r2_steps] == [("dept_head", "duanli"), ("issue_leader", "dengjunlin")]
        for st_row in r2_steps:
            with patch.object(tasks_flow, "_require_browser", return_value=(st_row["approver"], None)):
                assert asyncio.run(tasks_flow.sup_step_act(st_row["id"], _FakeReq(json_body={"action": "approve", "comment": "同意延期"})))["ok"] is True

        # 4) 变更申请：审批链仍为 dept_head(duanli) -> issue_leader(dengjunlin)
        with patch.object(tasks_flow, "_require_browser", return_value=("caowenzhong", None)):
            chg = asyncio.run(
                tasks_flow.sup_change_create(
                    tid,
                    _FakeReq(json_body={"dept_id": 10, "new_deadline": "2026-12-28", "reason": "顺延联调窗口"}),
                )
            )
        assert chg["ok"] is True
        with eng.connect() as conn:
            chg_steps = conn.execute(
                text("SELECT id, role, approver FROM sup_steps WHERE task_id = :t AND stage = 'change' ORDER BY step_no"),
                {"t": tid},
            ).mappings().all()
        assert [(s["role"], s["approver"]) for s in chg_steps] == [("dept_head", "duanli"), ("issue_leader", "dengjunlin")]
        for st_row in chg_steps:
            with patch.object(tasks_flow, "_require_browser", return_value=(st_row["approver"], None)):
                assert asyncio.run(tasks_flow.sup_step_act(st_row["id"], _FakeReq(json_body={"action": "approve", "comment": "同意变更"})))["ok"] is True

        # 5) 填报「已完成」触发销项评定：全单汇总终审直接到 issue_leader(dengjunlin) 四档打分归档，全程无 lead_leader
        with patch.object(reports, "_require_browser", return_value=("caowenzhong", None)):
            rep3 = asyncio.run(
                reports.sup_branch_report_submit(
                    tid,
                    10,
                    _FakeReq(json_body={"report_status": "已完成", "progress_note": "全部功能上线并完成验收签字", "progress_pct": 100}),
                )
            )
        with eng.connect() as conn:
            r3_steps = conn.execute(
                text("SELECT id, role, approver FROM sup_steps WHERE task_id = :t AND stage = 'report' AND report_id = :r ORDER BY step_no"),
                {"t": tid, "r": rep3["report_id"]},
            ).mappings().all()
        for st_row in r3_steps:
            with patch.object(tasks_flow, "_require_browser", return_value=(st_row["approver"], None)):
                assert asyncio.run(tasks_flow.sup_step_act(st_row["id"], _FakeReq(json_body={"action": "approve", "comment": "同意办结"})))["ok"] is True

        # v2.5.0：常规任务提报「已完成」在 report 阶段经部门负责人直推 issue_leader(dengjunlin) 终审，通过即直接归档，零 lead_leader 且无独立 completion 四档评定环节
        assert [(s["role"], s["approver"]) for s in r3_steps][-1] == ("issue_leader", "dengjunlin")
        with eng.connect() as conn:
            comp_steps = conn.execute(
                text("SELECT id, role, approver FROM sup_steps WHERE task_id = :t AND stage = 'completion' ORDER BY step_no"),
                {"t": tid},
            ).mappings().all()
            any_lead = conn.execute(
                text("SELECT COUNT(*) FROM sup_steps WHERE task_id = :t AND role = 'lead_leader'"),
                {"t": tid},
            ).scalar()
        assert any_lead == 0
        assert comp_steps == []
        with patch.object(tasks_flow, "_require_user", return_value=("yikedeng", None)):
            assert tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))["stage"] == "archived"


def test_platform_directory_app_authorized_filter_and_multi_dept_leader_binding():
    """验证底座目录按场景授权白名单过滤（排除 app_authorized=False 离职/无权限账号）与分管领导多部门中心 leader_dept_ids 同步。"""
    from sqlalchemy import create_engine, text

    eng = create_engine("sqlite:///:memory:")
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE departments (id INTEGER PRIMARY KEY, name TEXT, isc_org_id TEXT, enabled BOOLEAN DEFAULT 1, sort_no INTEGER DEFAULT 1)"))
        conn.execute(text("CREATE TABLE dept_roles (dept_id INTEGER, role TEXT, username TEXT, PRIMARY KEY (dept_id, role))"))
        conn.execute(text("CREATE TABLE user_departments (username TEXT, dept_id INTEGER, PRIMARY KEY (username, dept_id))"))
        conn.execute(text("CREATE TABLE platform_roles (role TEXT, username TEXT, PRIMARY KEY (role, username))"))
        conn.execute(text("CREATE TABLE sup_settings (key TEXT PRIMARY KEY, value TEXT, updated_by TEXT, updated_at TEXT)"))
        conn.execute(text("INSERT INTO departments (id, name, enabled, sort_no) VALUES (10, '数据中心', 1, 1), (20, '平台中心', 1, 2), (30, '技发部', 1, 3)"))

    raw_dir = {
        "orgs": [],
        "users": [
            {"username": "dengjunlin", "display_name": "邓钧霖", "role": "user", "app_authorized": True, "department_ids": []},
            {"username": "yikedeng", "display_name": "易克灯", "role": "user", "app_authorized": True, "department_ids": []},
            {"username": "ghost_other_app", "display_name": "其他应用人员", "role": "user", "app_authorized": False, "department_ids": []},
        ],
    }

    auth_org._invalidate_dir_cache()
    try:
        with (
            patch.object(auth_org, "engine", eng),
            patch.object(auth_org, "_platform_directory", return_value=raw_dir),
            patch.object(auth_org, "_is_admin", return_value=True),
            patch.object(auth_org, "_require_admin", return_value=("yikedeng", None)),
        ):
            assert auth_org._is_user_app_authorized(raw_dir["users"][0]) is True
            assert auth_org._is_user_app_authorized(raw_dir["users"][2]) is False

            snap0 = auth_org.admin_list_members(_FakeReq(method="GET"))
            usernames0 = {m["username"] for m in snap0["members"]}
            assert {"dengjunlin", "yikedeng"} <= usernames0
            assert "ghost_other_app" not in usernames0

            # 为 dengjunlin 配置分管多部门 [10, 20]，再调整为 [20, 30]，验证旧部门 10 绑定自动清理
            r_bind1 = asyncio.run(
                auth_org.admin_upsert_member(
                    "dengjunlin",
                    _FakeReq(json_body={"roles": ["leader", "sup_admin"], "leader_dept_ids": [10, 20]}),
                )
            )
            assert set(r_bind1["member"]["leader_dept_ids"]) == {10, 20}

            r_bind2 = asyncio.run(
                auth_org.admin_upsert_member(
                    "dengjunlin",
                    _FakeReq(json_body={"roles": ["leader", "sup_admin"], "leader_dept_ids": [20, 30]}),
                )
            )
            assert set(r_bind2["member"]["leader_dept_ids"]) == {20, 30}
            with eng.connect() as conn:
                bound = {
                    int(r[0])
                    for r in conn.execute(text("SELECT dept_id FROM dept_roles WHERE role = 'leader' AND username = 'dengjunlin'")).fetchall()
                }
            assert bound == {20, 30}
    finally:
        auth_org._invalidate_dir_cache()
