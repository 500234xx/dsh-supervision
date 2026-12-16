"""智慧督办 v2.8（1.0.11）八大新需求全链路契约单测：
1. 多中心立项/导入按部门 1 对 1 绑定分管领导，各中心支线严格仅经「本中心负责人 → 本中心分管领导」独立审批，全支线审过后呈任务下达领导终审；
2. 立项终审生效当刻立即向各在办支线执行人「待我办理」推入本周期应报事项，提交后即刻清零，跨入下周一（下一自然周期）若未办结自动再次推入；
3. 执行人一键提交「本周无进展」（no_progress=True）：免往上推、免生成审批步、免触发 AI 空话检测，直接闭环本期并清零待办；
4. 勾选「已线下汇报领导」（offline_reported=True）：跳过 AI 空话套话检测，线上仍正常走本中心负责人 → 本中心分管领导签批留痕；
5. 空话套话质量检测可见范围配置（PUT /api/admin/org/qc-policy）：未授权角色自动剥离 check 诊断块，授权后即刻可见；
6. 部门管理员（dept_admin）补位权责：拥有指派/改派执行人、代确认完成标准、代填报进展、代撤回重填、代申请变更及部门驾驶舱/本周期应办未办查看权，且严格不具备审批签批权；
7. 全景督办台多选批量删除（POST /api/supervision/tasks/batch-delete）：专责/管理员级联清理，普通人员 403 拦截。
"""

import asyncio
import datetime
import sys
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import text

REPO_ROOT = Path(__file__).resolve().parents[2]
for p in (str(REPO_ROOT / "service"), str(REPO_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app import auth_org, categories, cockpit, db, reports, tasks_flow  # noqa: E402
from tests.unit.test_v27_leader_hierarchy import _FakeReq, _make_v27_engine, _patch_all  # noqa: E402


def _upgrade_v28_cols(eng):
    with eng.begin() as conn:
        conn.execute(text("ALTER TABLE sup_reports ADD COLUMN offline_reported BOOLEAN DEFAULT 0"))
        conn.execute(text("ALTER TABLE sup_reports ADD COLUMN no_progress BOOLEAN DEFAULT 0"))


def test_per_center_1to1_leaders_independent_approval_and_cycle_push():
    eng = _make_v27_engine()
    _upgrade_v28_cols(eng)
    day_wed = datetime.date(2026, 12, 2)  # 周三（本周 2026-11-30 ~ 2026-12-06）
    next_mon = datetime.date(2026, 12, 7)  # 下周一（下周 2026-12-07 ~ 2026-12-13）
    wed_iso = f"{day_wed.isoformat()}T10:00:00+08:00"
    mon_iso = f"{next_mon.isoformat()}T10:00:00+08:00"

    with (
        _patch_all(eng),
        patch.object(db, "today_cn", return_value=day_wed),
        patch.object(tasks_flow, "today_cn", return_value=day_wed),
        patch.object(reports, "today_cn", return_value=day_wed),
        patch.object(cockpit, "today_cn", return_value=day_wed),
        patch.object(db, "_now_iso", return_value=wed_iso),
        patch.object(tasks_flow, "_now_iso", return_value=wed_iso),
        patch.object(reports, "_now_iso", return_value=wed_iso),
    ):
        with patch.object(categories, "_require_user", return_value=("yikedeng", None)):
            zyh_id = next(
                c["id"]
                for c in categories.sup_categories(_FakeReq(method="GET"))["categories"]
                if c["code"] == "ZYH"
            )

        # 双主办中心立项：数据中心(10 -> 汤卫中) + 平台中心(20 -> 谢禄江)，下达领导=张津铭
        with patch.object(tasks_flow, "_require_inspector", return_value=("yikedeng", None)):
            created = asyncio.run(
                tasks_flow.sup_create_task(
                    _FakeReq(
                        json_body={
                            "category_id": zyh_id,
                            "title": "双中心协同攻坚电网模型治理",
                            "issue_leaders": ["zhangjinming"],
                            "resp_dept_ids": [10, 20],
                            "branch_leaders": {
                                "10": ["tangweizhong"],
                                "20": ["xielujiang"],
                            },
                            "branch_configs": {
                                "10": {"lead_leaders": ["tangweizhong"], "executor": "caowenzhong"},
                                "20": {"lead_leaders": ["xielujiang"], "executor": "chenlu"},
                            },
                        }
                    )
                )
            )
        tid = created["id"]

        with patch.object(tasks_flow, "_require_user", return_value=("yikedeng", None)):
            det0 = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
        line10 = next(l for l in det0["lines"] if l["dept_id"] == 10)
        line20 = next(l for l in det0["lines"] if l["dept_id"] == 20)
        assert line10["lead_leaders"] == ["tangweizhong"]
        assert line20["lead_leaders"] == ["xielujiang"]

        # 两中心各自提交完成标准 -> 各中心仅经本中心主任 + 本中心分管领导审批，绝不交叉互审！
        with patch.object(tasks_flow, "_require_browser", return_value=("caowenzhong", None)):
            asyncio.run(
                tasks_flow.sup_branch_plan(
                    tid, 10, _FakeReq(json_body={"standard": "完成10中心数据清洗", "deadline": "2026-12-25", "freq": "weekly"})
                )
            )
        with patch.object(tasks_flow, "_require_browser", return_value=("chenlu", None)):
            asyncio.run(
                tasks_flow.sup_branch_plan(
                    tid, 20, _FakeReq(json_body={"standard": "完成20中心接口适配", "deadline": "2026-12-25", "freq": "weekly"})
                )
            )

        with patch.object(tasks_flow, "_require_user", return_value=("yikedeng", None)):
            det_plan = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
        st_10_approvers = [s["approver"] for s in det_plan["accept_steps"] if s["dept_id"] == 10]
        st_20_approvers = [s["approver"] for s in det_plan["accept_steps"] if s["dept_id"] == 20]
        assert st_10_approvers == ["duanli", "tangweizhong"]
        assert st_20_approvers == ["wangjizhe", "xielujiang"]

        for actor in ("duanli", "tangweizhong", "wangjizhe", "xielujiang"):
            with patch.object(tasks_flow, "_require_user", return_value=(actor, None)):
                d_cur = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
            for st in d_cur["accept_steps"]:
                if st["status"] == "active" and st["approver"] == actor:
                    with patch.object(tasks_flow, "_require_browser", return_value=(actor, None)):
                        asyncio.run(tasks_flow.sup_step_act(st["id"], _FakeReq(json_body={"action": "approve"})))

        # 全部支线审过后，直接汇总呈任务下达领导张津铭终审生效
        with patch.object(tasks_flow, "_require_user", return_value=("zhangjinming", None)):
            d_sum = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
        sum_step = next(a for a in d_sum["my_actions"] if a["kind"] == "approve_accept")
        with patch.object(tasks_flow, "_require_browser", return_value=("zhangjinming", None)):
            asyncio.run(tasks_flow.sup_step_act(sum_step["step_id"], _FakeReq(json_body={"action": "approve"})))

        # 生效当刻（A3）：两位执行人的「待我办理」立即收到本周应报提醒！
        cwz_todos = [t for t in tasks_flow._my_todos("caowenzhong") if t["kind"] == "report_fill" and t["task_id"] == tid]
        cl_todos = [t for t in tasks_flow._my_todos("chenlu") if t["kind"] == "report_fill" and t["task_id"] == tid]
        assert len(cwz_todos) == 1
        assert len(cl_todos) == 1

        # 1) 陈露点击「本周无进展」（no_progress=True）：免推免审、0 审批步，待我办理立即清零！
        qc_triggered = []
        with (
            patch.object(reports, "_require_browser", return_value=("chenlu", None)),
            patch.object(reports, "_run_qc_jobs_async", lambda jobs: qc_triggered.extend(jobs)),
        ):
            res_np = asyncio.run(
                reports.sup_branch_report_submit(
                    tid, 20, _FakeReq(json_body={"no_progress": True})
                )
            )
        assert res_np["status"] == "done"
        assert res_np["steps"] == 0
        assert res_np["no_progress"] is True
        assert qc_triggered == []
        assert [t for t in tasks_flow._my_todos("chenlu") if t["kind"] == "report_fill" and t["task_id"] == tid] == []
        assert [t for t in tasks_flow._my_todos("wangjizhe") if t["task_id"] == tid] == []

        # 2) 曹文忠勾选「已线下汇报领导」（offline_reported=True）+ 75% 进度：跳过空话检测，线上正常走段立->汤卫中签批，待办立即清零！
        with (
            patch.object(reports, "_require_browser", return_value=("caowenzhong", None)),
            patch.object(reports, "_run_qc_jobs_async", lambda jobs: qc_triggered.extend(jobs)),
        ):
            res_off = asyncio.run(
                reports.sup_branch_report_submit(
                    tid,
                    10,
                    _FakeReq(
                        json_body={
                            "report_status": "推进中",
                            "progress_pct": 75,
                            "progress_note": "已于周二向汤总线下专题汇报方案并获批推进",
                            "offline_reported": True,
                        }
                    ),
                )
            )
        assert res_off["status"] == "flow"
        assert res_off["steps"] == 2
        assert res_off["offline_reported"] is True
        assert qc_triggered == []
        assert [t for t in tasks_flow._my_todos("caowenzhong") if t["kind"] == "report_fill" and t["task_id"] == tid] == []

        # 段立 -> 汤卫中审结曹文忠的进展（不串审到谢禄江或张津铭）
        for actor in ("duanli", "tangweizhong"):
            with patch.object(tasks_flow, "_require_user", return_value=(actor, None)):
                d_r = tasks_flow.sup_task_detail(tid, _FakeReq(method="GET"))
            for st in d_r["report_steps"]:
                if st["status"] == "active" and st["approver"] == actor:
                    with patch.object(tasks_flow, "_require_browser", return_value=(actor, None)):
                        asyncio.run(tasks_flow.sup_step_act(st["id"], _FakeReq(json_body={"action": "approve"})))

        # 本周剩余时间内，两人「待我办理」持续保持 0
        assert [t for t in tasks_flow._my_todos("caowenzhong") if t["kind"] == "report_fill" and t["task_id"] == tid] == []
        assert [t for t in tasks_flow._my_todos("chenlu") if t["kind"] == "report_fill" and t["task_id"] == tid] == []

        # 3) 跨入下周一（next_mon）：任务仍未结束，「待我办理」自动再次推入下周应报提醒！
        with (
            patch.object(db, "today_cn", return_value=next_mon),
            patch.object(tasks_flow, "today_cn", return_value=next_mon),
            patch.object(db, "_now_iso", return_value=mon_iso),
            patch.object(tasks_flow, "_now_iso", return_value=mon_iso),
        ):
            assert len([t for t in tasks_flow._my_todos("caowenzhong") if t["kind"] == "report_fill" and t["task_id"] == tid]) == 1
            assert len([t for t in tasks_flow._my_todos("chenlu") if t["kind"] == "report_fill" and t["task_id"] == tid]) == 1


def test_dept_admin_non_approval_parity_qc_policy_and_batch_delete():
    eng = _make_v27_engine()
    _upgrade_v28_cols(eng)

    with _patch_all(eng):
        with patch.object(categories, "_require_user", return_value=("yikedeng", None)):
            zyh_id = categories.sup_categories(_FakeReq(method="GET"))["categories"][0]["id"]

        # 建 2 张单：单1不预填执行人测试部门管理员 zhuyunyou 全流程补位；单2用于测试批量删除
        with patch.object(tasks_flow, "_require_inspector", return_value=("yikedeng", None)):
            t1 = asyncio.run(
                tasks_flow.sup_create_task(
                    _FakeReq(json_body={"category_id": zyh_id, "title": "测试部门管理员代办任务", "issue_leaders": ["zhangjinming"], "resp_dept_ids": [10]})
                )
            )["id"]
            t2 = asyncio.run(
                tasks_flow.sup_create_task(
                    _FakeReq(json_body={"category_id": zyh_id, "title": "待清理的历史测试任务", "issue_leaders": ["zhangjinming"], "resp_dept_ids": [20]})
                )
            )["id"]

        # 1) 部门管理员 zhuyunyou 指派执行人 caowenzhong（注意绝不污染 dept_head=duanli！）
        with patch.object(tasks_flow, "_require_browser", return_value=("zhuyunyou", None)):
            asg = asyncio.run(
                tasks_flow.sup_branch_assign(t1, 10, _FakeReq(json_body={"executor": "caowenzhong"}))
            )
        assert asg["ok"] is True

        # 2) 执行人出差：部门管理员 zhuyunyou 代确认完成标准！
        with patch.object(tasks_flow, "_require_user", return_value=("zhuyunyou", None)):
            det_da = tasks_flow.sup_task_detail(t1, _FakeReq(method="GET"))
        plan_act = next(a for a in det_da["my_actions"] if a["kind"] == "plan")
        assert plan_act["is_proxy"] is True

        with patch.object(tasks_flow, "_require_browser", return_value=("zhuyunyou", None)):
            pl_res = asyncio.run(
                tasks_flow.sup_branch_plan(
                    t1, 10, _FakeReq(json_body={"standard": "管理员代填量化标准", "deadline": "2026-12-30", "freq": "weekly"})
                )
            )
        assert pl_res["ok"] is True

        # 3) 严格验证：部门管理员 zhuyunyou 绝无审批权！审批人必须是部门负责人 duanli
        with patch.object(tasks_flow, "_require_user", return_value=("zhuyunyou", None)):
            det_after_plan = tasks_flow.sup_task_detail(t1, _FakeReq(method="GET"))
        assert not any(a["kind"].startswith("approve_") for a in det_after_plan["my_actions"])
        active_step = next(s for s in det_after_plan["accept_steps"] if s["status"] == "active")
        assert active_step["approver"] == "duanli"

        with patch.object(tasks_flow, "_require_browser", return_value=("zhuyunyou", None)):
            forbid = asyncio.run(tasks_flow.sup_step_act(active_step["id"], _FakeReq(json_body={"action": "approve"})))
        assert forbid.status_code == 403

        # 负责人 duanli -> 分管 tangweizhong -> 下达 zhangjinming 审批通过进入 active
        for actor in ("duanli", "tangweizhong", "zhangjinming"):
            with patch.object(tasks_flow, "_require_user", return_value=(actor, None)):
                dc = tasks_flow.sup_task_detail(t1, _FakeReq(method="GET"))
            for s in dc["accept_steps"]:
                if s["status"] == "active" and s["approver"] == actor:
                    with patch.object(tasks_flow, "_require_browser", return_value=(actor, None)):
                        asyncio.run(tasks_flow.sup_step_act(s["id"], _FakeReq(json_body={"action": "approve"})))

        # 4) 部门管理员查看本部门驾驶舱与本周期应办/未办，并代执行人提交填报！
        with patch.object(cockpit, "_require_user", return_value=("zhuyunyou", None)):
            ck_da = cockpit.sup_cockpit_dataset(_FakeReq(method="GET"))
        assert ck_da["scope_type"] == "dept"
        assert 10 in ck_da["my_dept_ids"]
        assert any(r["task_id"] == t1 and not r["reported"] for r in ck_da["due_reps"])

        with patch.object(reports, "_require_browser", return_value=("zhuyunyou", None)):
            rep_sub = asyncio.run(
                reports.sup_branch_report_submit(
                    t1,
                    10,
                    _FakeReq(json_body={"report_status": "推进中", "progress_pct": 55, "progress_note": "已完成初步测试"}),
                )
            )
        assert rep_sub["ok"] is True

        # 5) 验证空话套话可见范围配置（PUT /api/admin/org/qc-policy）
        with eng.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO sup_report_checks (task_id, report_id, has_issue, category, opinion)"
                    " VALUES (:t, :r, 1, '空话套话', '表述笼统无具体数据')"
                ),
                {"t": t1, "r": rep_sub["report_id"]},
            )

        # 默认仅 inspector / sup_admin / dept_head 可见，大领导 zhangjinming 默认隐藏诊断块
        with patch.object(tasks_flow, "_require_user", return_value=("zhangjinming", None)):
            det_zjm = tasks_flow.sup_task_detail(t1, _FakeReq(method="GET"))
        assert det_zjm["can_view_qc"] is False
        assert det_zjm["lines"][0]["flow_report"]["check"] is None

        with patch.object(tasks_flow, "_require_user", return_value=("yikedeng", None)):
            det_insp = tasks_flow.sup_task_detail(t1, _FakeReq(method="GET"))
        assert det_insp["can_view_qc"] is True
        assert det_insp["lines"][0]["flow_report"]["check"]["category"] == "空话套话"

        # 管理员开启 issue_leader 可见后，zhangjinming 即可查看
        with patch.object(auth_org, "_require_admin", return_value=("dengjunlin", None)):
            pol_res = auth_org.admin_set_qc_policy(
                _FakeReq(method="PUT"),
                {"roles": ["inspector", "sup_admin", "dept_head", "issue_leader"]},
            )
        assert "issue_leader" in pol_res["qc_policy"]["roles"]
        with patch.object(tasks_flow, "_require_user", return_value=("zhangjinming", None)):
            det_zjm2 = tasks_flow.sup_task_detail(t1, _FakeReq(method="GET"))
        assert det_zjm2["can_view_qc"] is True
        assert det_zjm2["lines"][0]["flow_report"]["check"]["category"] == "空话套话"

        # 6) 批量删除：普通人员 403，督办专责一键级联删除
        with patch.object(tasks_flow, "_require_inspector", return_value=(None, tasks_flow.JSONResponse({"error": "forbidden"}, 403))):
            bad_del = asyncio.run(tasks_flow.sup_batch_delete_tasks(_FakeReq(json_body={"task_ids": [t1, t2]})))
        assert bad_del.status_code == 403

        with patch.object(tasks_flow, "_require_inspector", return_value=("yikedeng", None)):
            ok_del = asyncio.run(tasks_flow.sup_batch_delete_tasks(_FakeReq(json_body={"task_ids": [t1, t2]})))
        assert ok_del["ok"] is True
        assert ok_del["deleted_count"] == 2
        assert int(ok_del.get("revision_id") or 0) >= 1
