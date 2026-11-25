"""S7 一条任务多个责任部门。

逐项验收：
- 建任务可多选责任部门 / 一键"各部门" / 配合部门
- 每部门一条进展线：各自落实、各自填报、各自部门链审批
- 一个部门被退回不影响其他线；全员"已完成"才开销项
- 部门管理员/负责人只能操作本部门线，其他线只读
- 配合部门可查看并补充本部门进展（不走审批）
- 单部门任务行为不变（S1–S6 回归覆盖）
"""

import uuid

import pytest
import requests

from test_a1_stack import ADMIN, ADMIN_PW, ORIGIN, login
from test_a4_admin import create_via_admin_page
from test_p1_platform import _browser_login

P = f"{ORIGIN}/services/supervision"
SUP = f"{P}/api/supervision"
PW = "s7-pass"
INSP = f"s7i{uuid.uuid4().hex[:4]}"
A1, H1, L1 = (f"s7a1{uuid.uuid4().hex[:3]}", f"s7h1{uuid.uuid4().hex[:3]}",
              f"s7l1{uuid.uuid4().hex[:3]}")
A2, H2, L2 = (f"s7a2{uuid.uuid4().hex[:3]}", f"s7h2{uuid.uuid4().hex[:3]}",
              f"s7l2{uuid.uuid4().hex[:3]}")
A3, H3 = f"s7a3{uuid.uuid4().hex[:3]}", f"s7h3{uuid.uuid4().hex[:3]}"
E1, E2 = f"s7e1{uuid.uuid4().hex[:3]}", f"s7e2{uuid.uuid4().hex[:3]}"
OUT = f"s7o{uuid.uuid4().hex[:3]}"
DEPT1 = f"S7一部{uuid.uuid4().hex[:3]}"
DEPT2 = f"S7二部{uuid.uuid4().hex[:3]}"
DEPT3 = f"S7配合{uuid.uuid4().hex[:3]}"
CAT = f"S7类{uuid.uuid4().hex[:3]}"
CODE = f"M{uuid.uuid4().hex[:3].upper()}"
MON = "2026-11-23"

_state = {}


def _bs(u):
    s, _ = login(u, PW)
    assert _browser_login(s).status_code == 200
    return s


def _detail(s, tid):
    r = s.get(f"{SUP}/tasks/{tid}", timeout=60)
    assert r.status_code == 200
    return r.json()


def _line(detail, dept_id, kind="resp"):
    return next(l for l in detail["dept_lines"]
                if l["dept_id"] == dept_id and l["kind"] == kind)


@pytest.fixture(scope="module")
def org(stack):  # noqa: F811
    sa, _ = login(ADMIN, ADMIN_PW)
    users = [INSP, A1, H1, L1, A2, H2, L2, A3, H3, E1, E2, OUT]
    for u in users:
        r = create_via_admin_page(sa, u, PW)
        assert r.status_code == 200, f"建号 {u}: {r.status_code}"
    # ADR 0001 正路：替本模块全部用户声明三件套（面板靠声明装载）
    from sup_browser import declare_trio

    for u in users:
        declare_trio(_bs(u))
    _browser_login(sa)
    _state["admin"] = sa
    ids = {}
    for name in (DEPT1, DEPT2, DEPT3):
        r = sa.post(f"{P}/api/admin/departments",
                    json={"name": name}, timeout=60)
        assert r.status_code == 201
        ids[name] = r.json()["id"]
    for did, role_map in (
        (ids[DEPT1], {"admin": A1, "head": H1, "leader": L1}),
        (ids[DEPT2], {"admin": A2, "head": H2, "leader": L2}),
        (ids[DEPT3], {"admin": A3, "head": H3}),
    ):
        for role, user in role_map.items():
            assert sa.put(f"{P}/api/admin/departments/{did}/roles",
                          json={role: user},
                          timeout=15).status_code == 200
    assert sa.put(f"{P}/api/admin/users/{E1}/department", json={"dept_id": ids[DEPT1]}, timeout=15).status_code == 200
    assert sa.put(f"{P}/api/admin/users/{E2}/department", json={"dept_id": ids[DEPT2]}, timeout=15).status_code == 200
    assert sa.put(f"{P}/api/admin/org/inspectors",
                  json={"usernames": [INSP]},
                  timeout=15).status_code == 200
    si = _bs(INSP)
    _state["insp"] = si
    # 类别：落实/填报各走 部门负责人→牵头领导 两步
    r = si.post(f"{SUP}/categories", json={
        "name": CAT, "code": CODE,
        "config": {
            "columns": ["交办时间", "任务内容", "责任部门",
                        "完成时限", "完成状态"],
            "required": ["任务内容", "责任部门", "完成时限",
                         "交办时间"],
            "sources": ["manual"],
            "accept": {"steps": [
                {"role": "dept_head", "kind": "approve"},
                {"role": "lead_leader", "kind": "approve"}]},
            "report": {"periods": [{
                "period": "weekly", "gen_day": 1, "due_day": 5,
                "steps": [
                    {"role": "dept_head", "kind": "approve"},
                    {"role": "lead_leader", "kind": "approve"}]}]},
            "completion": {"steps": [], "score": False},
            "change": {"steps": []},
        }}, timeout=60)
    assert r.status_code == 201, f"{r.status_code} {r.text}"
    _state["cat_id"] = r.json()["id"]
    return ids


def test_create_multi_dept(org):
    """两责任部门 + 一配合部门建单，部门线就位。"""
    si = _state["insp"]
    r = si.post(f"{SUP}/tasks", json={
        "category_id": _state["cat_id"],
        "title": "S7 多部门任务", "assign_date": "2026-11-18",
        "dept_ids": [org[DEPT1], org[DEPT2]],
        "assist_dept_ids": [org[DEPT3]],
        "deadline": "2026-12-31",
    }, timeout=60)
    assert r.status_code == 200, f"{r.status_code} {r.text}"
    code = r.json()["code"]
    tid = next(t["id"] for t in si.get(f"{SUP}/tasks", timeout=60)
               .json()["tasks"] if t["code"] == code)
    _state["tid"] = tid
    d = _detail(si, tid)
    l1 = _line(d, org[DEPT1])
    l2 = _line(d, org[DEPT2])
    l3 = _line(d, org[DEPT3], "assist")
    assert l1["dept_admin"] == A1 and l2["dept_admin"] == A2
    assert l1["lead_leader"] == L1 and l2["lead_leader"] == L2
    assert l1["status"] == l2["status"] == "active"
    assert d["stage"] == "active"


def test_visibility_and_acl(org):
    """各部门相关人员可见可写本线；配合部门可见；局外不可见。"""
    tid = _state["tid"]
    sa1, sa2, sa3, so = _bs(A1), _bs(A2), _bs(A3), _bs(OUT)
    assert _detail(sa1, tid)["id"] == tid
    assert _detail(sa3, tid)["id"] == tid  # 配合部门可见
    assert so.get(f"{SUP}/tasks/{tid}", timeout=15).status_code == 404
    # A1 不能给 A3 的配合线补进展
    assert sa1.post(f"{SUP}/tasks/{tid}/notes",
                    json={"note": "x"}, timeout=60).status_code == 403


def test_reports_per_dept_and_completion_gate(org):
    """每部门线各出一期填报；全部"已完成"才开销项。"""
    tid = _state["tid"]
    si, sa = _state["insp"], _state["admin"]
    r = sa.post(f"{SUP}/_cycle", json={"date": MON}, timeout=60)
    assert r.status_code == 200
    reps = [x for x in si.get(f"{SUP}/reports?task_id={tid}",
                              timeout=15).json()["reports"]
            if x["period_start"] == MON]
    assert {x["dept_id"] for x in reps} == {org[DEPT1], org[DEPT2]}
    rep1 = next(x for x in reps if x["dept_id"] == org[DEPT1])
    rep2 = next(x for x in reps if x["dept_id"] == org[DEPT2])
    # 各自线的执行人填：E1 只能填 rep1
    se1, se2 = _bs(E1), _bs(E2)
    assert se1.post(f"{SUP}/reports/{rep2['id']}/submit",
                    json={"report_status": "推进中"},
                    timeout=15).status_code == 403
    r = se1.post(f"{SUP}/reports/{rep1['id']}/submit",
                 json={"report_status": "已完成",
                       "progress_note": "一部完成"},
                 timeout=15)
    assert r.status_code == 200, r.text
    # D1 链：H1→L1 批完 → 该线 done；D2 未报 → 无销项步骤
    for u in (H1, L1):
        d = _detail(si, tid)
        st = next(s for s in d["steps"]
                  if s["report_id"] == rep1["id"]
                  and s["status"] == "active")
        r = _bs(u).post(f"{SUP}/steps/{st['id']}",
                        json={"action": "approve"}, timeout=60)
        assert r.status_code == 200, f"{u}: {r.text}"
    d = _detail(si, tid)
    assert _line(d, org[DEPT1])["status"] == "done"
    assert _line(d, org[DEPT2])["status"] == "active"
    assert not any(s["stage"] == "completion" for s in d["steps"])
    assert d["stage"] == "active"
    # D2 报"已完成"并过链 → 全部完成 → 销项步骤出现
    r = se2.post(f"{SUP}/reports/{rep2['id']}/submit",
                 json={"report_status": "已完成",
                       "progress_note": "二部完成"},
                 timeout=15)
    assert r.status_code == 200, r.text
    for u in (H2, L2):
        d = _detail(si, tid)
        st = next(s for s in d["steps"]
                  if s["report_id"] == rep2["id"]
                  and s["status"] == "active")
        r = _bs(u).post(f"{SUP}/steps/{st['id']}",
                        json={"action": "approve"}, timeout=60)
        assert r.status_code == 200, f"{u}: {r.text}"
    d = _detail(si, tid)
    assert _line(d, org[DEPT2])["status"] == "done"
    # completion 无审批配置 → 直接归档
    assert d["stage"] == "archived"


def test_assist_note(org):
    """配合部门管理员可补本部门进展，记录挂在本部门线上。"""
    tid = _state["tid"]
    sa3 = _bs(A3)
    r = sa3.post(f"{SUP}/tasks/{tid}/notes",
                 json={"note": "配合部已提供材料"}, timeout=60)
    assert r.status_code == 200, r.text
    d = _detail(_state["insp"], tid)
    notes = _line(d, org[DEPT3], "assist")["notes"]
    assert any("配合部已提供材料" in n["note"] for n in notes)


def test_all_depts_shortcut(org):
    """all_depts：责任线铺开全部启用部门。"""
    si = _state["insp"]
    r = si.post(f"{SUP}/tasks", json={
        "category_id": _state["cat_id"],
        "title": "S7 各部门任务", "assign_date": "2026-11-18",
        "all_depts": True, "deadline": "2026-12-31",
    }, timeout=60)
    assert r.status_code == 200, r.text
    code = r.json()["code"]
    tid = next(t["id"] for t in si.get(f"{SUP}/tasks", timeout=60)
               .json()["tasks"] if t["code"] == code)
    d = _detail(si, tid)
    resp = [l for l in d["dept_lines"] if l["kind"] == "resp"]
    org_map = si.get(f"{P}/api/org", timeout=15).json()
    enabled = {x["id"] for x in org_map["departments"] if x["enabled"]}
    assert {l["dept_id"] for l in resp} == enabled


def test_line_executor_sees_task_in_work_view(org):
    """浏览器级：非主线的线执行人在办理视角看得到任务。

    此前四个视角都只按任务级 executor 过滤，S7 第二条责任线的
    执行人在 UI 上是死角（API 可见、界面不可见）。"""
    from playwright.sync_api import sync_playwright

    from sup_browser import DshPage

    si = _state["insp"]
    r = si.post(f"{SUP}/tasks", json={
        "category_id": _state["cat_id"],
        "title": "S7 线执行人浏览器任务",
        "assign_date": "2026-11-18",
        "dept_ids": [org[DEPT1], org[DEPT2]],
        "deadline": "2026-12-31",
    }, timeout=60)
    assert r.status_code == 200, r.text
    code = r.json()["code"]
    tid = next(t["id"] for t in si.get(f"{SUP}/tasks", timeout=60)
               .json()["tasks"] if t["code"] == code)
    # 立项直达生效，E2 作为 DEPT2 成员在统一待办页直接可见本部门任务
    assert _detail(si, tid)["stage"] == "active"
    pw = sync_playwright().start()
    try:
        dsh = DshPage(pw)
        dsh.login(E2, PW)
        dsh.page.goto(
            f"{ORIGIN}/services/platform/oauth_login",
            wait_until="domcontentloaded")
        dsh.open_dsh(E2)
        dsh.open_supervision_panel(E2)
        page = dsh.page
        # E2 是纯执行人：只有办理一档，且看得到第二条线的任务
        page.wait_for_selector(
            "[data-testid='sup-task-%d']" % tid, timeout=60_000)
        tabs = page.locator("[data-testid='sup-views'] .dws-view")
        assert [x.strip() for x in tabs.all_text_contents()] == ["办理"]
    finally:
        pw.stop()
