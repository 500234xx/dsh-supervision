"""智慧督办 v2.4.0（Alembic 0032）台账与督办核心模块全链路契约单测：
- P0-2 配合支线免审协同进展随手记（0 审批步、pending_ack 自动推进 active、留痕事件）
- P0-3 全公司只读监督视野（严禁读 platform_roles.principal、默认保持 leader 本人视野、view_mode/scope=company 解锁只读）与周月报主任签发开关策略接口
- P0-4 周月报主任审签（mreport_signoff）与经办人素材征集（mreport_input）待办联动
- P1-1 上会通报台账 Excel 导出标绿时间窗（week / 7d / since_date）与全公司只读视野导出
- P1-2 长周期重点任务阶段里程碑节点（立项/承接/直改/填报勾选、AI Fail-Loud 拆解、超期预警）
- P1-3 无进展防躺平熔断（首次无进展 100% 一键免理由兼容、连续第 2+ 次或临期低进度熔断）与变更/直改无损草稿及附件保留
- P1-4 部门内执行人批量移交 / AB 角代办（无缝保留标准与在途填报单、留痕 batch_reassign）
"""

import asyncio
import base64
import datetime
import io
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook
from sqlalchemy import text

REPO_ROOT = Path(__file__).resolve().parents[2]
for p in (str(REPO_ROOT / "service"), str(REPO_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ.setdefault("JUPYTERHUB_API_URL", "http://hub:8081/hub/api")
os.environ.setdefault("DSH_PUBLIC_ORIGIN", "https://localhost:8443")
os.environ.setdefault("DSH_SUPERVISION_API_TOKEN", "unit-test-token")
os.environ.setdefault("DSH_PLATFORM_SECRET", "unit-test-secret")
os.environ.setdefault("DSH_PLATFORM_INTERNAL_URL", "http://127.0.0.1:59999")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DSH_SUPERVISION_SCHEDULER", "0")
os.environ.setdefault("DSH_SUPERVISION_TEST_HOOKS", "1")

from app import auth_org, categories, cockpit, db, main, reports, tasks_flow  # noqa: E402
from app.llm import LLMServiceError  # noqa: E402
from tests.unit.test_v27_leader_hierarchy import _FakeReq, _make_v27_engine, _patch_all  # noqa: E402


def _upgrade_report_cols(eng) -> None:
    with eng.begin() as conn:
        conn.execute(text("ALTER TABLE sup_reports ADD COLUMN offline_reported BOOLEAN DEFAULT 0"))
        conn.execute(text("ALTER TABLE sup_reports ADD COLUMN no_progress BOOLEAN DEFAULT 0"))
        conn.execute(text("ALTER TABLE sup_reports ADD COLUMN completed_date TEXT"))
        conn.connection.executescript(
            """
            DROP TABLE IF EXISTS sup_mreports;
            CREATE TABLE sup_mreports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                issue_id INTEGER NOT NULL,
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
            """
        )


def _get_zyh_category_id() -> int:
    with patch.object(categories, "_require_user", return_value=("yikedeng", None)):
        return next(
            c["id"]
            for c in categories.sup_categories(_FakeReq(method="GET"))["categories"]
            if c["code"] == "ZYH"
        )


def _create_and_activate_task(
    *,
    zyh_id: int,
    title: str,
    issue_leader: str = "zhangjinming",
    resp_dept_id: int = 10,
    lead_leader: str = "tangweizhong",
    executor: str = "caowenzhong",
    dept_head: str = "duanli",
    coop_dept_ids: list[int] | None = None,
    coop_configs: dict | None = None,
    deadline: str = "2026-12-25",
    standard: str = "完成阶段开发并通过全链路验收",
    milestones: list[dict] | None = None,
) -> int:
    b_cfgs = {
        str(resp_dept_id): {
            "lead_leaders": [lead_leader],
            "executor": executor,
            "dept_head": dept_head,
        }
    }
    if coop_configs:
        b_cfgs.update(coop_configs)
    with patch.object(tasks_flow, "_require_inspector", return_value=("yikedeng", None)):
        created = asyncio.run(
            tasks_flow.sup_create_task(
                _FakeReq(
                    json_body={
                        "category_id": zyh_id,
                        "title": title,
                        "issue_leaders": [issue_leader],
                        "resp_dept_ids": [resp_dept_id],
                        "coop_dept_ids": coop_dept_ids or [],
                        "branch_configs": b_cfgs,
                        "deadline": deadline,
                    }
                )
            )
        )
    tid = int(created["id"])
    plan_body: dict = {
        "standard": standard,
        "deadline": deadline,
        "freq": "weekly",
    }
    if milestones is not None:
        plan_body["milestones"] = milestones
    with patch.object(tasks_flow, "_require_browser", return_value=(executor, None)):
        asyncio.run(tasks_flow.sup_branch_plan(tid, resp_dept_id, _FakeReq(json_body=plan_body)))

    for approver in (dept_head, lead_leader, issue_leader):
        with patch.object(tasks_flow, "_require_user", return_value=(approver, None)):
            det = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
        active_steps = [
            s for s in det["steps"] if s["status"] == "active" and s["approver"] == approver
        ]
        for st in active_steps:
            with patch.object(tasks_flow, "_require_browser", return_value=(approver, None)):
                asyncio.run(
                    tasks_flow.sup_step_act(
                        st["id"], _FakeReq(json_body={"action": "approve", "comment": "同意"})
                    )
                )
    return tid


def test_p03_company_readonly_view_and_mreport_policy():
    eng = _make_v27_engine()
    _upgrade_report_cols(eng)
    # 模拟历史遗留 platform_roles.principal 数据，验证绝不会触发越权全局视野（Landmine 1）
    with eng.begin() as conn:
        conn.execute(
            text("INSERT INTO platform_roles (role, username) VALUES ('principal', 'tangweizhong')")
        )
        conn.execute(text("INSERT INTO user_departments VALUES ('wulinxia', 10)"))

    with _patch_all(eng):
        zyh_id = _get_zyh_category_id()
        t1 = _create_and_activate_task(
            zyh_id=zyh_id,
            title="数据中心牵头任务T1",
            resp_dept_id=10,
            lead_leader="tangweizhong",
            executor="caowenzhong",
            dept_head="duanli",
        )
        t2 = _create_and_activate_task(
            zyh_id=zyh_id,
            title="平台中心牵头任务T2",
            resp_dept_id=20,
            lead_leader="xielujiang",
            executor="chenlu",
            dept_head="wangjizhe",
        )

        # 未开启 company_readonly_view 时：即便存在 principal 行，tangweizhong 仍严格只见 t1，传 view_mode=company 亦不可越权
        with patch.object(tasks_flow, "_require_user", return_value=("tangweizhong", None)):
            me0 = tasks_flow.sup_me(_FakeReq(method="GET"))
            assert me0["company_readonly_view"] is False
            assert me0["company_view"] is False
            tlist0 = tasks_flow.sup_tasks(
                _FakeReq(method="GET", query_params={"scope": "company"})
            )
            assert [x["id"] for x in tlist0["tasks"]] == [t1]
            denied_det = tasks_flow.sup_task_detail(t2, _FakeReq(method="GET"))
            assert denied_det.status_code == 404

        with patch.object(cockpit, "_require_user", return_value=("tangweizhong", None)):
            ds0 = cockpit.sup_cockpit_dataset(
                _FakeReq(method="GET", query_params={"view_mode": "company"})
            )
            assert ds0["scope_type"] == "leader"
            assert [x["id"] for x in ds0["tasks"]] == [t1]

        # 管理员为 tangweizhong 显式开通 company_readonly_view=True
        with (
            patch.object(auth_org, "_require_admin", return_value=("admin", None)),
            patch.object(auth_org, "_is_admin", return_value=True),
            patch.object(auth_org, "_check_selectable", return_value=None),
        ):
            up_res = asyncio.run(
                auth_org.admin_upsert_member(
                    "tangweizhong",
                    _FakeReq(
                        method="PUT",
                        json_body={
                            "display_name": "汤卫中",
                            "dept_tag": "数字化数据中心",
                            "roles": ["leader"],
                            "leader_dept_ids": [10],
                            "company_readonly_view": True,
                        },
                    ),
                )
            )
            assert up_res["ok"] is True
            assert up_res["member"]["company_readonly_view"] is True
            snap = auth_org.admin_list_members(_FakeReq(method="GET"))
            twz_row = next(m for m in snap["members"] if m["username"] == "tangweizhong")
            assert twz_row["company_readonly_view"] is True

        # 开通后：默认不传 view_mode=company / scope=company 时，100% 保持 leader 视野（仅见 t1）
        with patch.object(cockpit, "_require_user", return_value=("tangweizhong", None)):
            ds_default = cockpit.sup_cockpit_dataset(_FakeReq(method="GET"))
            assert ds_default["scope_type"] == "leader"
            assert [x["id"] for x in ds_default["tasks"]] == [t1]

            # 显式传 view_mode=company 时解锁全公司只读总览
            ds_comp = cockpit.sup_cockpit_dataset(
                _FakeReq(method="GET", query_params={"view_mode": "company"})
            )
            assert ds_comp["scope_type"] == "company"
            assert ds_comp["view_mode"] == "company"
            assert ds_comp["readonly_supervision"] is True
            assert ds_comp["can_edit_cat_chart"] is False
            assert {x["id"] for x in ds_comp["tasks"]} == {t1, t2}

        with patch.object(tasks_flow, "_require_user", return_value=("tangweizhong", None)):
            me1 = tasks_flow.sup_me(_FakeReq(method="GET"))
            assert me1["company_readonly_view"] is True
            assert me1["company_view"] is False

            tlist_def = tasks_flow.sup_tasks(_FakeReq(method="GET"))
            assert [x["id"] for x in tlist_def["tasks"]] == [t1]

            tlist_comp = tasks_flow.sup_tasks(
                _FakeReq(method="GET", query_params={"scope": "company"})
            )
            assert tlist_comp["readonly_supervision"] is True
            assert {x["id"] for x in tlist_comp["tasks"]} == {t1, t2}

            # 跨分管只读查看 t2 详情：所有动作与写标志严格置空/置 False
            det_t2 = tasks_flow.sup_task_detail(t2, _FakeReq(method="GET"))
            assert det_t2["id"] == t2
            assert det_t2["readonly_supervision"] is True
            assert det_t2["my_actions"] == []
            assert det_t2["can_leader_report"] is False
            for ln in det_t2["lines"]:
                assert ln["can_assign"] is False
                assert ln["can_plan"] is False
                assert ln["can_report"] is False
                assert ln["can_coop_ack"] is False
                assert ln["can_edit_coop_note"] is False

        # 只读监督视野不可越权在 t2 下达要求或填报
        with patch.object(tasks_flow, "_require_browser", return_value=("tangweizhong", None)):
            dir_resp = asyncio.run(
                tasks_flow.sup_directive_create(t2, _FakeReq(json_body={"text": "越权批示测试"}))
            )
            assert dir_resp.status_code == 403

        # 周月报主任签发开关策略读写与非浏览器会话拦截
        non_browser_req = _FakeReq(method="PUT", json_body={"require_head_signoff": True})
        with patch.object(auth_org, "_identify", return_value=("admin", "instance")):
            nb_res = asyncio.run(main._admin_put_mreport_policy_proxy(non_browser_req))
            assert nb_res.status_code == 403

        with (
            patch.object(auth_org, "_require_browser", return_value=("admin", None)),
            patch.object(auth_org, "_require_admin", return_value=("admin", None)),
        ):
            pol0 = asyncio.run(main._admin_get_mreport_policy_proxy(_FakeReq(method="GET")))
            assert pol0["ok"] is True
            assert pol0["require_head_signoff"] is False

            bad_pol = asyncio.run(
                main._admin_put_mreport_policy_proxy(_FakeReq(method="PUT", json_body={}))
            )
            assert bad_pol.status_code == 400

            pol1 = asyncio.run(
                main._admin_put_mreport_policy_proxy(
                    _FakeReq(method="PUT", json_body={"require_head_signoff": True})
                )
            )
            assert pol1["ok"] is True
            assert pol1["require_head_signoff"] is True

        org_snap = auth_org._org_map()
        assert org_snap["mreport_policy"] == {"require_head_signoff": True}


def test_p02_coop_note_zero_steps_and_p01_sync_hint_clear():
    eng = _make_v27_engine()
    _upgrade_report_cols(eng)

    with _patch_all(eng):
        zyh_id = _get_zyh_category_id()
        tid = _create_and_activate_task(
            zyh_id=zyh_id,
            title="跨部门协同接口治理任务",
            resp_dept_id=10,
            coop_dept_ids=[20],
            coop_configs={"20": {"executor": "chenlu"}},
        )

        # 初始配合支线在 chenlu 待办中有 coop_ack
        with patch.object(tasks_flow, "_require_user", return_value=("chenlu", None)):
            tds0 = tasks_flow.sup_todos(_FakeReq(method="GET"))["todos"]
            assert any(td["kind"] == "coop_ack" and td["task_id"] == tid for td in tds0)

        # 非浏览器实例 token 调用写接口 -> 403
        with patch.object(auth_org, "_identify", return_value=("chenlu", "instance")):
            nb = asyncio.run(
                main._sup_branch_coop_note_proxy(
                    tid, 20, _FakeReq(json_body={"coop_note": "非浏览器拦截"})
                )
            )
            assert nb.status_code == 403

        # 无关部门人员调用 -> 403
        with patch.object(tasks_flow, "_require_browser", return_value=("caowenzhong", None)):
            forbid = asyncio.run(
                tasks_flow.sup_branch_coop_note(
                    tid, 20, _FakeReq(json_body={"coop_note": "跨部门越权"})
                )
            )
            assert forbid.status_code == 403

        # 配合执行人保存免审随手记：0 审批步，pending_ack -> active，自动清零 coop_ack 待办并留痕
        with eng.connect() as conn:
            steps_before = conn.execute(
                text("SELECT COUNT(*) FROM sup_steps WHERE task_id = :t"), {"t": tid}
            ).scalar()

        with patch.object(tasks_flow, "_require_browser", return_value=("chenlu", None)):
            cn_res = asyncio.run(
                main._sup_branch_coop_note_proxy(
                    tid,
                    20,
                    _FakeReq(
                        json_body={
                            "coop_note": "已完成配合侧数据字典字段映射与联调核验",
                            "ack_if_pending": True,
                        }
                    ),
                )
            )
        assert cn_res["ok"] is True
        assert cn_res["line_status"] == "active"
        assert cn_res["coop_note"] == "已完成配合侧数据字典字段映射与联调核验"
        assert cn_res["coop_note_by"] == "chenlu"

        with eng.connect() as conn:
            steps_after = conn.execute(
                text("SELECT COUNT(*) FROM sup_steps WHERE task_id = :t"), {"t": tid}
            ).scalar()
            assert steps_after == steps_before
            ev = conn.execute(
                text(
                    "SELECT action, actor, comment FROM sup_branch_events"
                    " WHERE task_id = :t AND action = 'coop_note'"
                ),
                {"t": tid},
            ).mappings().first()
            assert ev is not None
            assert ev["actor"] == "chenlu"

        with patch.object(tasks_flow, "_require_user", return_value=("chenlu", None)):
            tds1 = tasks_flow.sup_todos(_FakeReq(method="GET"))["todos"]
            assert not any(td["kind"] == "coop_ack" and td["task_id"] == tid for td in tds1)
            det = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
            coop_ln = next(l for l in det["coop_lines"] if l["dept_id"] == 20)
            assert coop_ln["coop_note"] == "已完成配合侧数据字典字段映射与联调核验"
            assert coop_ln["can_edit_coop_note"] is True

        # P0-1 mreport_sync_hint 透出并在正式填报后自动清除
        hint_obj = {
            "synced_at": "2026-12-08T10:00:00+08:00",
            "synced_by": "hedong",
            "period_label": "2026年12月",
            "note": "周月报已写全面完成",
            "suggest_done": True,
        }
        with eng.begin() as conn:
            conn.execute(
                text(
                    "UPDATE sup_task_depts SET mreport_sync_hint = :h"
                    " WHERE task_id = :t AND dept_id = 10"
                ),
                {"h": json.dumps(hint_obj, ensure_ascii=False), "t": tid},
            )

        with patch.object(tasks_flow, "_require_user", return_value=("caowenzhong", None)):
            det_hint = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
            resp_ln = next(l for l in det_hint["resp_lines"] if l["dept_id"] == 10)
            assert resp_ln["mreport_sync_hint"]["suggest_done"] is True
            rep_act = next(a for a in det_hint["my_actions"] if a["kind"] == "report")
            assert rep_act["mreport_sync_hint"]["suggest_done"] is True

        with (
            patch.object(reports, "_require_browser", return_value=("caowenzhong", None)),
            patch.object(reports, "_run_qc_jobs_async", lambda jobs: None),
        ):
            sub = asyncio.run(
                reports.sup_branch_report_submit(
                    tid,
                    10,
                    _FakeReq(
                        json_body={
                            "report_status": "推进中",
                            "progress_note": "正式同步台账形象进度至90%",
                            "progress_pct": 90,
                        }
                    ),
                )
            )
            assert sub["ok"] is True

        with patch.object(tasks_flow, "_require_user", return_value=("caowenzhong", None)):
            det_cleared = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
            resp_ln2 = next(l for l in det_cleared["resp_lines"] if l["dept_id"] == 10)
            assert resp_ln2["mreport_sync_hint"] is None


def test_p03_p04_todos_mreport_signoff_and_input_collection():
    eng = _make_v27_engine()
    _upgrade_report_cols(eng)
    with eng.begin() as conn:
        conn.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS sup_mreport_inputs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mreport_id INTEGER NOT NULL,
                issue_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                assignee TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                task_updates TEXT NOT NULL DEFAULT '[]',
                next_plan_note TEXT NOT NULL DEFAULT '',
                requested_by TEXT NOT NULL DEFAULT '',
                requested_at TEXT NOT NULL DEFAULT '',
                submitted_at TEXT
            );
            """
        )
        conn.execute(
            text("INSERT INTO sup_mreport_issues (id, month, period_type) VALUES (1, '2026-12', 'monthly')")
        )
        conn.execute(
            text("INSERT INTO sup_mreports (id, issue_id, dept_id, status) VALUES (11, 1, 10, 'pending_head')")
        )
        conn.execute(
            text(
                "INSERT INTO sup_mreport_inputs"
                " (id, mreport_id, issue_id, dept_id, assignee, status, task_updates, next_plan_note, requested_by)"
                " VALUES (21, 11, 1, 10, 'caowenzhong', 'pending', :tu, '下月推进压测验收', 'duanli')"
            ),
            {
                "tu": json.dumps(
                    [{"task_id": 1, "kind": "resp", "title": "测试任务", "progress_note": "完成80%"}],
                    ensure_ascii=False,
                )
            },
        )

    with _patch_all(eng):
        # 部门主任 duanli 收到 mreport_signoff 待办
        with patch.object(tasks_flow, "_require_user", return_value=("duanli", None)):
            head_todos = tasks_flow.sup_todos(_FakeReq(method="GET"))["todos"]
        signoff_td = next((t for t in head_todos if t["kind"] == "mreport_signoff"), None)
        assert signoff_td is not None
        assert signoff_td["mreport_id"] == 11
        assert signoff_td["dept_id"] == 10
        assert signoff_td["period"] == "2026-12"
        assert "审签" in signoff_td["title"]

        # 经办人 caowenzhong 收到 mreport_input 素材征集待办（不收主任审签待办）
        with patch.object(tasks_flow, "_require_user", return_value=("caowenzhong", None)):
            exec_todos = tasks_flow.sup_todos(_FakeReq(method="GET"))["todos"]
        assert not any(t["kind"] == "mreport_signoff" for t in exec_todos)
        inp_td = next((t for t in exec_todos if t["kind"] == "mreport_input"), None)
        assert inp_td is not None
        assert inp_td["input_id"] == 21
        assert inp_td["mreport_id"] == 11
        assert len(inp_td["task_updates"]) == 1
        assert inp_td["next_plan_note"] == "下月推进压测验收"


def test_p11_briefing_export_highlight_windows_and_company_scope():
    eng = _make_v27_engine()
    _upgrade_report_cols(eng)
    ref_wed = datetime.date(2026, 12, 9)  # 周三：本周 [12-07..12-13]，近7天 [12-03..12-09]

    with (
        _patch_all(eng),
        patch.object(db, "today_cn", return_value=ref_wed),
        patch.object(tasks_flow, "today_cn", return_value=ref_wed),
        patch.object(reports, "today_cn", return_value=ref_wed),
        patch.object(cockpit, "today_cn", return_value=ref_wed),
    ):
        zyh_id = _get_zyh_category_id()
        t_wk = _create_and_activate_task(zyh_id=zyh_id, title="本周一刚更新任务", resp_dept_id=10)
        t_7d = _create_and_activate_task(zyh_id=zyh_id, title="上周五更新任务", resp_dept_id=10)
        t_old = _create_and_activate_task(
            zyh_id=zyh_id,
            title="上月下旬更新任务",
            resp_dept_id=20,
            lead_leader="xielujiang",
            executor="chenlu",
            dept_head="wangjizhe",
        )

        with eng.begin() as conn:
            for tid_i, sub_ts in (
                (t_wk, "2026-12-07T11:00:00+08:00"),
                (t_7d, "2026-12-04T15:00:00+08:00"),
                (t_old, "2026-11-25T09:30:00+08:00"),
            ):
                conn.execute(
                    text(
                        "UPDATE sup_reports SET status = 'done', report_status = '推进中',"
                        " progress_note = '阶段进展更新', progress_pct = 50, submitted_at = :ts"
                        " WHERE task_id = :t"
                    ),
                    {"ts": sub_ts, "t": tid_i},
                )

        def _count_green_rows_and_a2(resp) -> tuple[int, str]:
            wb = load_workbook(io.BytesIO(resp.body))
            ws = wb.active
            green = 0
            for r_idx in range(4, ws.max_row + 1):
                fg = str(ws.cell(row=r_idx, column=1).fill.fgColor.rgb or "").upper()
                if fg.endswith("C6EFCE"):
                    green += 1
            return green, str(ws["A2"].value or "")

        with patch.object(cockpit, "_require_user", return_value=("yikedeng", None)):
            # 非法参数校验 -> 400
            bad1 = cockpit.sup_export_briefing_tasks(
                _FakeReq(method="GET", query_params={"highlight_window": "bad"})
            )
            assert bad1.status_code == 400
            bad2 = cockpit.sup_export_briefing_tasks(
                _FakeReq(
                    method="GET",
                    query_params={"highlight_window": "since_date", "since_date": "2026-02-30"},
                )
            )
            assert bad2.status_code == 400

            r_week = cockpit.sup_export_briefing_tasks(_FakeReq(method="GET"))
            g_wk, a2_wk = _count_green_rows_and_a2(r_week)
            assert g_wk == 1
            assert "本周更新进度1项" in a2_wk

            r_7d = cockpit.sup_export_briefing_tasks(
                _FakeReq(method="GET", query_params={"highlight_window": "7d"})
            )
            g_7d, a2_7d = _count_green_rows_and_a2(r_7d)
            assert g_7d == 2
            assert "近7天更新进度2项" in a2_7d

            r_since = cockpit.sup_export_briefing_tasks(
                _FakeReq(
                    method="GET",
                    query_params={"highlight_window": "since_date", "since_date": "2026-11-20"},
                )
            )
            g_sc, a2_sc = _count_green_rows_and_a2(r_since)
            assert g_sc == 3
            assert "2026-11-20以来更新进度3项" in a2_sc


def test_p12_milestones_lifecycle_ai_fail_loud_and_attention_alert():
    eng = _make_v27_engine()
    _upgrade_report_cols(eng)
    ref_day = datetime.date(2026, 12, 10)

    with (
        _patch_all(eng),
        patch.object(db, "today_cn", return_value=ref_day),
        patch.object(tasks_flow, "today_cn", return_value=ref_day),
        patch.object(reports, "today_cn", return_value=ref_day),
        patch.object(cockpit, "today_cn", return_value=ref_day),
    ):
        zyh_id = _get_zyh_category_id()
        tid = _create_and_activate_task(
            zyh_id=zyh_id,
            title="长周期信创底座迁移建设",
            resp_dept_id=10,
            deadline="2026-12-30",
            milestones=[
                {"id": "m1", "title": "完成架构方案评审", "due_date": "2026-12-05", "done": False},
                {"id": "m2", "title": "完成双轨灰度割接", "due_date": "2026-12-20", "done": False},
            ],
        )

        # AI 提取里程碑：验证不传 max_tokens / reasoning_effort，且严格 Fail-Loud
        captured_kwargs: dict = {}

        def _fake_llm_ok(sys_p, usr_p, **kwargs):
            captured_kwargs.update(kwargs)
            return {
                "milestones": [
                    {"id": "m1", "title": "完成需求冻结", "due_date": "2026-12-12", "done": False},
                    {"id": "m2", "title": "完成联调上线", "due_date": "2026-12-28", "done": False},
                ]
            }

        with (
            patch.object(tasks_flow, "_require_browser", return_value=("caowenzhong", None)),
            patch.object(tasks_flow, "call_gateway_json", side_effect=_fake_llm_ok),
        ):
            ai_ok = asyncio.run(main._sup_branch_milestones_ai_proxy(tid, 10, _FakeReq(json_body={})))
            assert ai_ok["ok"] is True
            assert len(ai_ok["milestones"]) == 2
            assert "max_tokens" not in captured_kwargs
            assert "reasoning_effort" not in captured_kwargs

        with (
            patch.object(tasks_flow, "_require_browser", return_value=("caowenzhong", None)),
            patch.object(
                tasks_flow,
                "call_gateway_json",
                side_effect=LLMServiceError("模型网关响应超时", status_code=504),
            ),
        ):
            ai_err = asyncio.run(main._sup_branch_milestones_ai_proxy(tid, 10, _FakeReq(json_body={})))
            assert ai_err.status_code == 504
            err_body = json.loads(ai_err.body)
            assert err_body["retryable"] is True

        # m1 节点时限 2026-12-05 < 2026-12-10 -> 支线与任务标 milestone_overdue=True，且推入专责「需要关注」
        with patch.object(tasks_flow, "_require_user", return_value=("caowenzhong", None)):
            det0 = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
            assert det0["milestone_overdue"] is True
            assert det0["milestone_total_count"] == 2
            assert det0["milestone_done_count"] == 0
            assert det0["resp_lines"][0]["milestone_overdue"] is True

        with patch.object(reports, "_require_inspector", return_value=("yikedeng", None)):
            att0 = reports.sup_attention(_FakeReq(method="GET"))["items"]
            assert any(
                it["task_id"] == tid and it["category"] == "阶段里程碑超期" for it in att0
            )

        # 执行人提交周期填报时勾选 m1 已完成 -> 超期预警自动解除
        with (
            patch.object(reports, "_require_browser", return_value=("caowenzhong", None)),
            patch.object(reports, "_run_qc_jobs_async", lambda jobs: None),
        ):
            sub_res = asyncio.run(
                reports.sup_branch_report_submit(
                    tid,
                    10,
                    _FakeReq(
                        json_body={
                            "report_status": "推进中",
                            "progress_note": "已完成架构方案专家评审并印发纪要",
                            "progress_pct": 50,
                            "milestone_updates": [{"id": "m1", "done": True}],
                        }
                    ),
                )
            )
            assert sub_res["ok"] is True

        with patch.object(tasks_flow, "_require_user", return_value=("caowenzhong", None)):
            det1 = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
            assert det1["milestone_overdue"] is False
            assert det1["milestone_done_count"] == 1
            assert det1["next_milestone"]["id"] == "m2"

        with patch.object(reports, "_require_inspector", return_value=("yikedeng", None)):
            att1 = reports.sup_attention(_FakeReq(method="GET"))["items"]
            assert not any(
                it["task_id"] == tid and it["category"] == "阶段里程碑超期" for it in att1
            )


def test_p13_no_progress_fuse_and_first_time_compatibility():
    eng = _make_v27_engine()
    _upgrade_report_cols(eng)
    wk1 = datetime.date(2026, 12, 2)
    wk2 = datetime.date(2026, 12, 9)

    with (
        _patch_all(eng),
        patch.object(db, "today_cn", return_value=wk1),
        patch.object(tasks_flow, "today_cn", return_value=wk1),
        patch.object(reports, "today_cn", return_value=wk1),
    ):
        zyh_id = _get_zyh_category_id()
        tid = _create_and_activate_task(
            zyh_id=zyh_id,
            title="防躺平熔断契约测试任务",
            resp_dept_id=10,
            deadline="2026-12-25",
        )

        # 第 1 次提报「本周无进展」（progress_pct=None, prev_consecutive=0）：必须免理由一键 200 OK，0 质检预警
        with patch.object(reports, "_require_browser", return_value=("caowenzhong", None)):
            np1 = asyncio.run(
                reports.sup_branch_report_submit(tid, 10, _FakeReq(json_body={"no_progress": True}))
            )
        assert np1["ok"] is True
        assert np1["status"] == "done"
        assert np1["steps"] == 0
        assert np1["fuse_triggered"] is False
        with eng.connect() as conn:
            chk_cnt0 = conn.execute(
                text("SELECT COUNT(*) FROM sup_report_checks WHERE task_id = :t"), {"t": tid}
            ).scalar()
            assert chk_cnt0 == 0

    # 进入第 2 周：连续第 2 次提报无进展 -> 触发熔断！空理由 400，填 >=5 字说明后放行并写入「无进展熔断预警」
    with (
        _patch_all(eng),
        patch.object(db, "today_cn", return_value=wk2),
        patch.object(tasks_flow, "today_cn", return_value=wk2),
        patch.object(reports, "today_cn", return_value=wk2),
    ):
        reports._run_report_cycle(wk2)
        with patch.object(tasks_flow, "_require_user", return_value=("caowenzhong", None)):
            det_wk2 = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
            ln10 = det_wk2["resp_lines"][0]
            assert ln10["consecutive_no_progress"] == 1
            assert ln10["no_progress_fuse_active"] is True

        with patch.object(reports, "_require_browser", return_value=("caowenzhong", None)):
            np2_blocked = asyncio.run(
                reports.sup_branch_report_submit(tid, 10, _FakeReq(json_body={"no_progress": True}))
            )
            assert np2_blocked.status_code == 400
            err_payload = json.loads(np2_blocked.body)
            assert err_payload["code"] == "NO_PROGRESS_REASON_REQUIRED"
            assert err_payload["fuse_triggered"] is True

            np2_ok = asyncio.run(
                reports.sup_branch_report_submit(
                    tid,
                    10,
                    _FakeReq(
                        json_body={
                            "no_progress": True,
                            "no_progress_reason": "等待外部密码机厂商安全固件补丁到货后联调",
                        }
                    ),
                )
            )
            assert np2_ok["ok"] is True
            assert np2_ok["status"] == "done"
            assert np2_ok["steps"] == 0
            assert np2_ok["fuse_triggered"] is True

        with patch.object(reports, "_require_inspector", return_value=("yikedeng", None)):
            att_items = reports.sup_attention(_FakeReq(method="GET"))["items"]
            assert any(
                it["task_id"] == tid and it["category"] == "无进展熔断预警" for it in att_items
            )

        # 场景 (b)：非连续无进展，但距时限 <=3 天且已报进度 < 50% -> 同样触发临期低进度熔断
        tid_near = _create_and_activate_task(
            zyh_id=zyh_id,
            title="临期低进度熔断测试任务",
            resp_dept_id=10,
            deadline="2026-12-11",  # 距 wk2 (12-09) 仅 2 天
        )
        with eng.begin() as conn:
            conn.execute(
                text(
                    "UPDATE sup_task_depts SET progress_pct = 30, progress_note = '前期准备'"
                    " WHERE task_id = :t AND dept_id = 10"
                ),
                {"t": tid_near},
            )
        with patch.object(reports, "_require_browser", return_value=("caowenzhong", None)):
            near_blk = asyncio.run(
                reports.sup_branch_report_submit(
                    tid_near, 10, _FakeReq(json_body={"no_progress": True})
                )
            )
            assert near_blk.status_code == 400
            assert json.loads(near_blk.body)["code"] == "NO_PROGRESS_REASON_REQUIRED"


def test_p13_lossless_draft_and_attachment_preservation_on_edit_and_change():
    eng = _make_v27_engine()
    _upgrade_report_cols(eng)
    raw_b64 = base64.b64encode(b"supervision-proof-pdf-bytes").decode("ascii")

    with _patch_all(eng):
        zyh_id = _get_zyh_category_id()
        tid = _create_and_activate_task(
            zyh_id=zyh_id,
            title="变更与专责直改无损保留草稿及附件测试",
            resp_dept_id=10,
            deadline="2026-12-20",
        )

        # 执行人提交带佐证附件的填报单（进入 flow 待审态）
        with (
            patch.object(reports, "_require_browser", return_value=("caowenzhong", None)),
            patch.object(reports, "_run_qc_jobs_async", lambda jobs: None),
        ):
            sub0 = asyncio.run(
                reports.sup_branch_report_submit(
                    tid,
                    10,
                    _FakeReq(
                        json_body={
                            "report_status": "推进中",
                            "progress_note": "已完成核心接口开发与第一轮压测报告",
                            "progress_pct": 75,
                            "completed_date": "2026-12-02",
                            "attachments": [
                                {
                                    "file_name": "压测佐证报告.pdf",
                                    "mime_type": "application/pdf",
                                    "file_data": raw_b64,
                                }
                            ],
                        }
                    ),
                )
            )
            assert sub0["ok"] is True
            old_rid = sub0["report_id"]

        # 督办专责直改该支线时限 -> 旧 flow 单作废，自动生成新 open 单并无损恢复文字、百分比、完成时间与附件
        with patch.object(tasks_flow, "_require_inspector_or_admin", return_value=("yikedeng", None)):
            upd = asyncio.run(
                tasks_flow.sup_update_task(
                    tid,
                    _FakeReq(
                        method="PATCH",
                        json_body={
                            "deadline": "2026-12-28",
                            "branch_configs": {"10": {"deadline": "2026-12-28"}},
                        },
                    ),
                )
            )
            assert upd["ok"] is True

        with patch.object(tasks_flow, "_require_user", return_value=("caowenzhong", None)):
            det = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
            ln10 = det["resp_lines"][0]
            assert ln10["draft_restored"] is True
            open_reps = [r for r in ln10["open_reports"] if r["status"] == "open"]
            assert len(open_reps) == 1
            new_rep = open_reps[0]
            assert new_rep["id"] != old_rid
            assert new_rep["progress_note"] == "已完成核心接口开发与第一轮压测报告"
            assert new_rep["progress_pct"] == 75
            assert new_rep["completed_date"] == "2026-12-02"
            assert len(new_rep["attachments"]) == 1
            assert new_rep["attachments"][0]["file_name"] == "压测佐证报告.pdf"

            rep_act = next(a for a in det["my_actions"] if a["kind"] == "report")
            assert rep_act["draft_restored"] is True
            assert rep_act["prefill_note"] == "已完成核心接口开发与第一轮压测报告"
            assert rep_act["prefill_pct"] == 75
            assert len(rep_act["attachments"]) == 1

        # 再次验证发起任务变更申请（sup_change_create -> 审结）同样无损保留草稿与附件
        with patch.object(tasks_flow, "_require_browser", return_value=("caowenzhong", None)):
            chg = asyncio.run(
                tasks_flow.sup_change_create(
                    tid,
                    _FakeReq(
                        json_body={
                            "dept_id": 10,
                            "new_deadline": "2026-12-31",
                            "reason": "配合集团统推窗口顺延3天",
                        }
                    ),
                )
            )
            assert chg["ok"] is True

        for approver in ("duanli", "tangweizhong", "zhangjinming"):
            with patch.object(tasks_flow, "_require_user", return_value=(approver, None)):
                d_chg = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
            for st in [
                s
                for s in d_chg["steps"]
                if s["stage"] == "change" and s["status"] == "active" and s["approver"] == approver
            ]:
                with patch.object(tasks_flow, "_require_browser", return_value=(approver, None)):
                    asyncio.run(
                        tasks_flow.sup_step_act(
                            st["id"], _FakeReq(json_body={"action": "approve", "comment": "同意变更"})
                        )
                    )

        with patch.object(tasks_flow, "_require_user", return_value=("caowenzhong", None)):
            det_after_chg = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
            ln_after = det_after_chg["resp_lines"][0]
            assert ln_after["draft_restored"] is True
            open_after = [r for r in ln_after["open_reports"] if r["status"] == "open"]
            assert len(open_after) == 1
            assert open_after[0]["progress_note"] == "已完成核心接口开发与第一轮压测报告"
            assert len(open_after[0]["attachments"]) == 1


def test_p14_dept_batch_reassign_ab_role():
    eng = _make_v27_engine()
    _upgrade_report_cols(eng)
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO user_departments VALUES ('wulinxia', 10)"))

    with _patch_all(eng):
        zyh_id = _get_zyh_category_id()
        t_a = _create_and_activate_task(zyh_id=zyh_id, title="移交任务A", resp_dept_id=10)
        t_b = _create_and_activate_task(zyh_id=zyh_id, title="移交任务B", resp_dept_id=10)
        t_arch = _create_and_activate_task(zyh_id=zyh_id, title="已归档不移交任务", resp_dept_id=10)
        with eng.begin() as conn:
            conn.execute(
                text("UPDATE sup_tasks SET stage = 'archived' WHERE id = :t"), {"t": t_arch}
            )
            conn.execute(
                text("UPDATE sup_task_depts SET line_status = 'archived' WHERE task_id = :t"),
                {"t": t_arch},
            )

        # 普通执行人越权调用 -> 403
        with patch.object(tasks_flow, "_require_browser", return_value=("caowenzhong", None)):
            denied = asyncio.run(
                main._sup_dept_batch_reassign_proxy(
                    10,
                    _FakeReq(json_body={"from_user": "caowenzhong", "to_user": "wulinxia"}),
                )
            )
            assert denied.status_code == 403

        # 部门主任 duanli 批量移交 caowenzhong -> wulinxia
        with patch.object(tasks_flow, "_require_browser", return_value=("duanli", None)):
            same_err = asyncio.run(
                main._sup_dept_batch_reassign_proxy(
                    10,
                    _FakeReq(json_body={"from_user": "caowenzhong", "to_user": "caowenzhong"}),
                )
            )
            assert same_err.status_code == 400

            res = asyncio.run(
                main._sup_dept_batch_reassign_proxy(
                    10,
                    _FakeReq(
                        json_body={
                            "from_user": "caowenzhong",
                            "to_user": "wulinxia",
                            "reason": "驻场培训期间AB角顶岗接管",
                        }
                    ),
                )
            )
        assert res["ok"] is True
        assert res["reassigned_count"] == 2
        assert set(res["task_ids"]) == {t_a, t_b}

        # 验证标准与在途 open 填报单未作废，且新执行人 wulinxia 待办立即接管两单
        with patch.object(tasks_flow, "_require_user", return_value=("wulinxia", None)):
            w_todos = tasks_flow.sup_todos(_FakeReq(method="GET"))["todos"]
            fill_tids = {td["task_id"] for td in w_todos if td["kind"] == "report_fill"}
            assert {t_a, t_b} <= fill_tids
            det_a = tasks_flow.sup_task_detail(t_a, _FakeReq(method="GET"))
            assert det_a["resp_lines"][0]["executor"] == "wulinxia"
            assert any(ev["action"] == "batch_reassign" for ev in det_a["branch_events"])

        # 已归档任务保持原执行人不变
        with eng.connect() as conn:
            arch_exec = conn.execute(
                text("SELECT executor FROM sup_task_depts WHERE task_id = :t AND dept_id = 10"),
                {"t": t_arch},
            ).scalar()
            assert arch_exec == "caowenzhong"
