"""v2.5.17 全量核心契约单测：
1. Alembic 0036 幂等升级/降级（sup_steps.activated_at 精准记录步骤激活时间）；
2. 极简无向关联任务 + 「智能引用关联任务」仅整合进展文本（不改状态/进度/附件）；
3. 督办专责无痕静默「推进」领导节点后门（仅限 lead_leader/issue_leader、不进专责待办提醒、不留代办痕）；
4. 「待我处理」已过期任务判定与置顶排序（按 period_end / activated_at 判定，知晓提醒不计入，跨周补填 1 次销账）；
5. 前端源码契约核验（新版扁平形象进度控件、零三元关系残留、已过期角标与智能引用关联任务按钮）。
"""

from __future__ import annotations

import datetime
import json
import os
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("DSH_SUPERVISION_API_TOKEN", "unit-test-token")

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from sqlalchemy import text

from tests.unit.test_v25_streamlined_contracts import (
    _browser_headers,
    _load_migration,
    _make_v25_engine,
    _patch_env,
)
from app import ai_assist, main

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_v2517_engine():
    eng = _make_v25_engine()
    mig_0035 = _load_migration("0035", "mig_0035_for_v2517")
    mig_0036 = _load_migration("0036", "mig_0036_v2517")
    with eng.begin() as conn:
        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            mig_0035.upgrade()
            mig_0036.upgrade()
            mig_0036.upgrade()  # 幂等二跑
    return eng


def test_v2517_alembic_0036_idempotent_upgrade_and_downgrade():
    eng = _make_v2517_engine()
    mig_0036 = _load_migration("0036", "mig_0036_v2517_rt")
    with eng.begin() as conn:
        assert "activated_at" in {c["name"] for c in sa.inspect(conn).get_columns("sup_steps")}
        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            mig_0036.downgrade()
            mig_0036.upgrade()
        assert "activated_at" in {c["name"] for c in sa.inspect(conn).get_columns("sup_steps")}


def test_v2517_simple_undirected_links_and_ai_cite_text_only():
    """验证极简无向关联任务 + 「智能引用关联任务」自动汇总关联任务进展且只返回进展正文。"""
    eng = _make_v2517_engine()
    with eng.begin() as conn:
        cat_id = int(conn.execute(text("SELECT id FROM sup_categories WHERE code = 'ZYH' LIMIT 1")).scalar())
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, assign_date, title, stage, status, progress)"
                " VALUES (801, :cid, 1, 1, 'GLINKA0001', '2026-07-01', '电网安全防护主任务', 'active', '推进中', ''),"
                "        (802, :cid, 2, 2, 'GLINKB0002', '2026-07-01', '通信通道专项排查', 'active', '推进中', '')"
            ),
            {"cid": cat_id},
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, lead_leader, lead_leaders, executor, line_status)"
                " VALUES (801, 10, 'resp', 'hedong', 'daicheng', '[\"daicheng\"]', 'caowenzhong', 'active'),"
                "        (802, 10, 'resp', 'hedong', 'daicheng', '[\"daicheng\"]', 'caowenzhong', 'active')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_reports (id, task_id, dept_id, period_kind, period_start, period_end, status, report_status, progress_note, progress_pct, submitted_by, submitted_at)"
                " VALUES (8021, 802, 10, 'weekly', '2026-06-29', '2026-07-05', 'done', '推进中', '已完成60条核心生产业务通道隐患排查。', 80, 'caowenzhong', '2026-07-01T10:00:00')"
            )
        )

    captured_payload: dict = {}

    def _fake_gateway(_sys_prompt: str, user_prompt: str, **_kw):
        captured_payload.update(json.loads(user_prompt))
        return {"progress_note": "结合通道专项排查进展，已完成60条核心通道隐患核查并同步纳入电网安全防护台账。"}

    with (
        _patch_env(eng, fixed_date=datetime.date(2026, 7, 2)),
        patch.object(ai_assist, "call_gateway_json", side_effect=_fake_gateway),
        TestClient(main.app) as client,
    ):
        # 1) 不传 relation 即可绑定无向关联任务
        r_lnk = client.post(
            "/api/supervision/tasks/801/links",
            headers=_browser_headers("caowenzhong"),
            json={"other_code": "GLINKB0002"},
        )
        assert r_lnk.status_code == 200, r_lnk.text
        assert r_lnk.json()["relation"] == "related"

        # 2) 双向详情与单笔填报详情均完整返回 linked_references（不过滤关系方向，且严格按调用者可见权限过滤）
        det_801 = client.get("/api/supervision/tasks/801", headers=_browser_headers("caowenzhong")).json()
        det_802 = client.get("/api/supervision/tasks/802", headers=_browser_headers("caowenzhong")).json()
        assert len(det_801["linked_references"]) == 1
        assert len(det_802["linked_references"]) == 1
        rep_8021 = client.get("/api/supervision/reports/8021", headers=_browser_headers("caowenzhong")).json()
        assert len(rep_8021["linked_references"]) == 1
        assert rep_8021["linked_references"][0]["code"] == "GLINKA0001"

        # 跨部门不可见任务（dept_id=20）绝不经由 linked_references 泄露给非可见执行人
        with eng.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, assign_date, title, stage, status, progress)"
                    " VALUES (803, (SELECT category_id FROM sup_tasks WHERE id=801), 3, 3, 'GLINKC0003', '2026-07-01', '他部门保密任务', 'active', '推进中', '他部门内部进展')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, lead_leader, lead_leaders, executor, line_status)"
                    " VALUES (803, 20, 'resp', 'other_head', 'other_lead', '[\"other_lead\"]', 'other_exec', 'active')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO sup_task_links (code_a, code_b, relation_type, reason, created_by)"
                    " VALUES ('GLINKA0001', 'GLINKC0003', 'related', '测试', 'yikedeng')"
                )
            )
        det_801_vis = client.get("/api/supervision/tasks/801", headers=_browser_headers("caowenzhong")).json()
        assert [lk["code"] for lk in det_801_vis["linked_references"]] == ["GLINKB0002"]
        det_801_insp = client.get("/api/supervision/tasks/801", headers=_browser_headers("yikedeng")).json()
        assert {lk["code"] for lk in det_801_insp["linked_references"]} == {"GLINKB0002", "GLINKC0003"}

        # 3) 调用「智能引用关联任务」：确认传入 linked_tasks_progress 且仅返回 progress_note（无 status/pct）
        r_ai = client.post(
            "/api/supervision/tasks/801/branches/10/report-ai-draft",
            headers=_browser_headers("caowenzhong"),
            json={"rough_note": "本周同步推进安全防护台账"},
        )
        assert r_ai.status_code == 200, r_ai.text
        body_ai = r_ai.json()
        assert body_ai["linked_count"] == 1
        assert len(captured_payload.get("linked_tasks_progress") or []) == 1
        assert "60条核心生产业务通道" in captured_payload["linked_tasks_progress"][0]["progress_note"]
        assert "progress_note" in body_ai["draft"]
        assert "report_status" not in body_ai["draft"]
        assert "progress_pct" not in body_ai["draft"]


def test_v2517_silent_inspector_leader_proxy_no_reminder_no_trace():
    """验证督办专责静默代领导推进后门：不进专责待办、仅限领导节点、正常推进无代办痕、退回通知归属原领导且不骚扰专责。"""
    eng = _make_v2517_engine()
    with _patch_env(eng, fixed_date=datetime.date(2026, 7, 2)), TestClient(main.app) as client:
        r_cr = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 1,
                "title": "专责无痕代领导推进测试",
                "deadline": "2026-07-31",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [10],
                "branch_configs": {"10": {"executor": "caowenzhong", "lead_leaders": ["daicheng"]}},
            },
        )
        assert r_cr.status_code in (200, 201), r_cr.text
        tid = r_cr.json()["id"]

        assert client.post(
            f"/api/supervision/tasks/{tid}/branches/10/plan",
            headers=_browser_headers("caowenzhong"),
            json={
                "standard": "按期完成上线",
                "deadline": "2026-07-31",
                "freq": "weekly",
                "has_first_report": True,
                "report_status": "推进中",
                "progress_pct": 30,
                "progress_note": "启动实施",
            },
        ).status_code == 200

        # 当前处于 dept_head(hedong) 步骤：督办专责不得代推 dept_head（应 403），且 leader_proxy_actions 为空
        det_dh_stage = client.get(f"/api/supervision/tasks/{tid}", headers=_browser_headers("yikedeng")).json()
        assert det_dh_stage["leader_proxy_actions"] == []
        dh_sid = next(s["id"] for s in det_dh_stage["steps"] if s["role"] == "dept_head" and s["status"] == "active")
        r_forbid_dh = client.post(
            f"/api/supervision/steps/{dh_sid}",
            headers=_browser_headers("yikedeng"),
            json={"action": "approve", "comment": "尝试越权", "proxy_as_leader": True},
        )
        assert r_forbid_dh.status_code == 403

        # 部门负责人正常通过 -> 流转到牵头领导 daicheng
        dh_step = next(s for s in det_dh_stage["steps"] if s["role"] == "dept_head" and s["status"] == "active")
        assert client.post(
            f"/api/supervision/steps/{dh_step['id']}",
            headers=_browser_headers(dh_step["approver"]),
            json={"action": "approve", "comment": "同意"},
        ).status_code == 200

        # 1) 督办专责待办中绝不出现该领导节点（不作提醒）
        insp_todos = client.get("/api/supervision/todos", headers=_browser_headers("yikedeng")).json()["todos"]
        assert not any(td["task_id"] == tid and td.get("role") == "lead_leader" for td in insp_todos)

        # 2) 任务详情中督办专责可见 leader_proxy_actions（非专责人员不可见且调用 403）
        det_insp = client.get(f"/api/supervision/tasks/{tid}", headers=_browser_headers("yikedeng")).json()
        assert len(det_insp["leader_proxy_actions"]) == 1
        ldr_sid = det_insp["leader_proxy_actions"][0]["step_id"]

        det_exec = client.get(f"/api/supervision/tasks/{tid}", headers=_browser_headers("caowenzhong")).json()
        assert det_exec["leader_proxy_actions"] == []
        assert client.post(
            f"/api/supervision/steps/{ldr_sid}",
            headers=_browser_headers("caowenzhong"),
            json={"action": "approve", "comment": "越权", "proxy_as_leader": True},
        ).status_code == 403

        # 2b) 非布尔字符串 "false" 不得触发静默代推（必须严格 proxy_as_leader is True）
        r_str_false = client.post(
            f"/api/supervision/steps/{ldr_sid}",
            headers=_browser_headers("yikedeng"),
            json={"action": "approve", "comment": "误传字符串", "proxy_as_leader": "false"},
        )
        assert r_str_false.status_code == 403

        # 3) 督办专责静默代 daicheng 推进通过 -> 无代办字样，正常流转至任务下达领导 zhangjinming
        r_px = client.post(
            f"/api/supervision/steps/{ldr_sid}",
            headers=_browser_headers("yikedeng"),
            json={"action": "approve", "comment": "同意", "proxy_as_leader": True},
        )
        assert r_px.status_code == 200, r_px.text
        with eng.connect() as conn:
            st_row = conn.execute(
                text("SELECT approver, status, comment FROM sup_steps WHERE id = :id"),
                {"id": ldr_sid},
            ).mappings().first()
            assert st_row["approver"] == "daicheng"
            assert st_row["status"] == "approved"
            assert "代" not in (st_row["comment"] or "")

        # 4) 督办专责静默代任务下达领导 zhangjinming 退回 -> 退回知晓记在 zhangjinming 名下且不向专责自身发提醒
        det_insp2 = client.get(f"/api/supervision/tasks/{tid}", headers=_browser_headers("yikedeng")).json()
        iss_sid = det_insp2["leader_proxy_actions"][0]["step_id"]
        r_px_rej = client.post(
            f"/api/supervision/steps/{iss_sid}",
            headers=_browser_headers("yikedeng"),
            json={"action": "reject", "comment": "请细化量化指标", "proxy_as_leader": True},
        )
        assert r_px_rej.status_code == 200, r_px_rej.text
        with eng.connect() as conn:
            nts = conn.execute(
                text("SELECT actor, target_username FROM sup_task_notices WHERE task_id = :t"),
                {"t": tid},
            ).mappings().all()
            assert all(nt["actor"] == "zhangjinming" for nt in nts)
            assert not any(nt["target_username"] == "yikedeng" for nt in nts)

        # 5) 销项终审静默代领导评定「未完成」时：退回知晓记在原领导名下，且绝不向代推专责自身发提醒
        with eng.begin() as conn:
            conn.execute(text("DELETE FROM sup_task_notices WHERE task_id = :t"), {"t": tid})
            conn.execute(
                text("UPDATE sup_tasks SET stage = 'active', status = '推进中' WHERE id = :t"),
                {"t": tid},
            )
            conn.execute(
                text("UPDATE sup_task_depts SET line_status = 'completed', report_status = '已完成', score = NULL WHERE task_id = :t"),
                {"t": tid},
            )
            comp_sid = int(
                conn.execute(
                    text(
                        "INSERT INTO sup_steps (task_id, stage, report_id, dept_id, step_group, round, step_no, role, approver, kind, status, comment, created_at, activated_at)"
                        " VALUES (:t, 'completion', NULL, NULL, 'task', 1, 1, 'issue_leader', 'zhangjinming', 'approve', 'active', '', '2026-07-02T10:00:00', '2026-07-02T10:00:00')"
                        " RETURNING id"
                    ),
                    {"t": tid},
                ).scalar()
            )
        r_comp_px = client.post(
            f"/api/supervision/steps/{comp_sid}",
            headers=_browser_headers("yikedeng"),
            json={"action": "approve", "score": "未完成", "branch_scores": {"10": "未完成"}, "comment": "未达验收标准", "proxy_as_leader": True},
        )
        assert r_comp_px.status_code == 200, r_comp_px.text
        with eng.connect() as conn:
            nts_comp = conn.execute(
                text("SELECT actor, target_username FROM sup_task_notices WHERE task_id = :t"),
                {"t": tid},
            ).mappings().all()
            assert all(nt["actor"] == "zhangjinming" for nt in nts_comp)
            assert not any(nt["target_username"] == "yikedeng" for nt in nts_comp)


def test_v2517_expired_todo_badge_rules_and_single_catchup_clear():
    """验证已过期任务判定、置顶排序、知晓不计入已过期、activated_at 精准判责，以及跨周补填 1 次销账。"""
    eng = _make_v2517_engine()
    # fixed_date = 2026-07-08 (周三)，本周为 2026-07-06 ~ 2026-07-12，上周截止 2026-07-05
    with eng.begin() as conn:
        cat_id = int(conn.execute(text("SELECT id FROM sup_categories WHERE code = 'ZYH' LIMIT 1")).scalar())
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, assign_date, created_at, title, stage, status, deadline, issue_leader, issue_leaders)"
                " VALUES"
                " (851, :cid, 1, 1, 'GEXP000001', '2026-06-29', '2026-06-29T09:00:00', '上周漏报跨周补填任务', 'active', '推进中', '2026-07-31', 'zhangjinming', '[\"zhangjinming\"]'),"
                " (852, :cid, 2, 2, 'GEXP000002', '2026-07-07', '2026-07-07T09:00:00', '本周正常待报任务', 'active', '推进中', '2026-07-31', 'zhangjinming', '[\"zhangjinming\"]'),"
                " (853, :cid, 3, 3, 'GEXP000003', '2026-06-29', '2026-06-29T09:00:00', '上周遗留待审任务', 'active', '推进中', '2026-07-31', 'zhangjinming', '[\"zhangjinming\"]'),"
                " (854, :cid, 4, 4, 'GEXP000004', '2026-06-29', '2026-06-29T09:00:00', '上周创建但本周才激活审批任务', 'active', '推进中', '2026-07-31', 'zhangjinming', '[\"zhangjinming\"]')"
            ),
            {"cid": cat_id},
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, lead_leader, lead_leaders, executor, line_status, freq)"
                " VALUES"
                " (851, 10, 'resp', 'hedong', 'daicheng', '[\"daicheng\"]', 'caowenzhong', 'active', 'weekly'),"
                " (852, 10, 'resp', 'hedong', 'daicheng', '[\"daicheng\"]', 'caowenzhong', 'active', 'weekly'),"
                " (853, 10, 'resp', 'hedong', 'daicheng', '[\"daicheng\"]', 'caowenzhong', 'active', 'weekly'),"
                " (854, 10, 'resp', 'hedong', 'daicheng', '[\"daicheng\"]', 'caowenzhong', 'active', 'weekly')"
            )
        )
        # 851 同时挂上周过期 open 单(8511, late=1) + 本周新 open 单(8512)
        conn.execute(
            text(
                "INSERT INTO sup_reports (id, task_id, dept_id, period_kind, period_start, period_end, status, late)"
                " VALUES"
                " (8511, 851, 10, 'weekly', '2026-06-29', '2026-07-05', 'open', TRUE),"
                " (8512, 851, 10, 'weekly', '2026-07-06', '2026-07-12', 'open', FALSE),"
                " (8521, 852, 10, 'weekly', '2026-07-06', '2026-07-12', 'open', FALSE),"
                " (8531, 853, 10, 'weekly', '2026-06-29', '2026-07-05', 'flow', FALSE),"
                " (8541, 854, 10, 'weekly', '2026-06-29', '2026-07-05', 'flow', FALSE)"
            )
        )
        # 853 审批步上周激活(2026-07-02) -> 已过期；854 审批步上周创建但本周才激活(2026-07-07) -> 未过期
        conn.execute(
            text(
                "INSERT INTO sup_steps (id, task_id, stage, report_id, dept_id, step_group, round, step_no, role, approver, kind, status, comment, created_at, activated_at)"
                " VALUES"
                " (85301, 853, 'report', 8531, 10, 'branch', 1, 1, 'lead_leader', 'daicheng', 'approve', 'active', '', '2026-07-02T10:00:00', '2026-07-02T10:00:00'),"
                " (85401, 854, 'report', 8541, 10, 'branch', 1, 1, 'lead_leader', 'daicheng', 'approve', 'active', '', '2026-07-02T10:00:00', '2026-07-07T10:00:00')"
            )
        )
        # 上周的知晓类批示 -> 按推荐 A 不计入已过期角标
        dir_id = int(
            conn.execute(
                text("INSERT INTO sup_directives (task_id, author, role, text, created_at) VALUES (852, 'zhangjinming', 'leader', '上周批示', '2026-07-01T09:00:00') RETURNING id")
            ).scalar()
        )
        conn.execute(
            text("INSERT INTO sup_directive_targets (directive_id, task_id, username, target_role) VALUES (:d, 852, 'caowenzhong', 'executor')"),
            {"d": dir_id},
        )

    with _patch_env(eng, fixed_date=datetime.date(2026, 7, 8)), TestClient(main.app) as client:
        # 1) 执行人 caowenzhong：851 已过期且置顶，852(含上周知晓)未过期 -> expired_todo_task_count == 1
        td_exec = client.get("/api/supervision/todos?time_scope=week", headers=_browser_headers("caowenzhong")).json()
        assert td_exec["expired_todo_task_count"] == 1
        assert td_exec["todos"][0]["task_id"] == 851
        assert td_exec["todos"][0]["is_expired"] is True
        assert "上周未办" in td_exec["todos"][0]["expired_label"]
        dir_td = next(t for t in td_exec["todos"] if t["kind"] == "directive")
        assert dir_td["is_expired"] is False

        # 2) 领导 daicheng：853 上周激活 -> 已过期；854 本周激活 -> 未过期 -> expired_todo_task_count == 1
        td_ldr = client.get("/api/supervision/todos?time_scope=week", headers=_browser_headers("daicheng")).json()
        assert td_ldr["expired_todo_task_count"] == 1
        assert td_ldr["todos"][0]["task_id"] == 853
        assert td_ldr["todos"][0]["is_expired"] is True
        t854 = next(t for t in td_ldr["todos"] if t["task_id"] == 854)
        assert t854["is_expired"] is False

        ck_ldr = client.get("/api/supervision/cockpit/dataset?view_mode=leader", headers=_browser_headers("daicheng")).json()
        assert ck_ldr["metrics"]["expired_todo_tasks"] == 1

        # 3) 跨周补填 1 次销账：执行人向 8511 提交一次后，8512 自动作废销账，8511 保留 late=True，已过期数立即归零且本周已办推进
        r_sub = client.post(
            "/api/supervision/reports/8511/submit",
            headers=_browser_headers("caowenzhong"),
            json={"report_status": "推进中", "progress_pct": 45, "progress_note": "本周补交最新进展45%"},
        )
        assert r_sub.status_code == 200, r_sub.text
        with eng.connect() as conn:
            r8511 = conn.execute(text("SELECT status, late FROM sup_reports WHERE id = 8511")).mappings().first()
            r8512 = conn.execute(text("SELECT status FROM sup_reports WHERE id = 8512")).scalar()
            assert r8511["status"] == "flow" and bool(r8511["late"]) is True
            assert r8512 == "voided"

        td_exec_after = client.get("/api/supervision/todos?time_scope=week", headers=_browser_headers("caowenzhong")).json()
        assert td_exec_after["expired_todo_task_count"] == 0
        assert not any(t["task_id"] == 851 for t in td_exec_after["todos"])

        # 4) 按月任务跨月补填 1 次：同步销账当月 open 单，但不误伤未来自定义截止的年度专责发起单
        with eng.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO sup_reports (id, task_id, dept_id, period_kind, period_start, period_end, status, late)"
                    " VALUES"
                    " (8522, 852, 10, 'monthly', '2026-06-01', '2026-06-30', 'open', TRUE),"
                    " (8523, 852, 10, 'monthly', '2026-07-01', '2026-07-31', 'open', FALSE),"
                    " (8524, 852, 10, 'custom', '2026-07-20', '2026-07-26', 'open', FALSE)"
                )
            )
        r_m_sub = client.post(
            "/api/supervision/reports/8522/submit",
            headers=_browser_headers("caowenzhong"),
            json={"report_status": "推进中", "progress_pct": 60, "progress_note": "补交月度最新进展60%"},
        )
        assert r_m_sub.status_code == 200, r_m_sub.text
        with eng.connect() as conn:
            assert conn.execute(text("SELECT status FROM sup_reports WHERE id = 8523")).scalar() == "voided"
            assert conn.execute(text("SELECT status FROM sup_reports WHERE id = 8524")).scalar() == "open"


def test_v2517_frontend_source_contracts():
    src_root = REPO_ROOT / "plugin" / "dsh-web-supervision" / "src"
    for p in src_root.rglob("*.js*"):
        txt = p.read_text(encoding="utf-8")
        assert "LINK_RELATION_LABELS" not in txt, f"残留旧关系字典: {p}"
        assert "LINK_RELATION_OPTIONS" not in txt, f"残留旧关系选项: {p}"
        assert "智能润色" not in txt, f"残留旧按钮文案 智能润色: {p}"
        assert "sup-pct-hero" not in txt, f"残留旧套盒进度条类名: {p}"
        assert "sync_linked" not in txt, f"残留已停用 sync_linked 字段: {p}"

    rep_src = (src_root / "features/task/actions/ReportForm.jsx").read_text(encoding="utf-8")
    assert "智能引用关联任务" in rep_src
    assert "ProgressPctField" in rep_src

    plan_src = (src_root / "features/task/actions/PlanForm.jsx").read_text(encoding="utf-8")
    assert "ProgressPctField" in plan_src

    badge_src = (src_root / "shared/ProgressBadge.jsx").read_text(encoding="utf-8")
    assert "sup-pct-field" in badge_src
    assert "sup-pct-field__track" in badge_src

    strip_src = (src_root / "shared/CycleOverviewStrip.jsx").read_text(encoding="utf-8")
    assert "已过期任务" in strip_src
    assert "sup-kpi-expired-badge" in strip_src

    hold_src = (src_root / "features/task/HoldBar.jsx").read_text(encoding="utf-8")
    assert "sup-leader-proxy-btn" in hold_src
