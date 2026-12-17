"""智慧督办 2.0 端到端全链路验收测试（Part 1：分类词库、5+N类别矩阵、1.1→1.2同构承接与后置合并、2.1定时填报与四档分线结项、2.2/2.3动态管控）。"""
import datetime
import io
import uuid

import openpyxl
import pytest

from sup_browser import declare_supervision
from test_a1_stack import ADMIN, ADMIN_PW, ORIGIN, login
from test_a4_admin import create_via_admin_page
from test_p1_platform import _browser_login

P = f"{ORIGIN}/services/supervision"
SUP = f"{P}/api/supervision"
PW = "v2-e2e-pass"


@pytest.fixture(scope="module")
def env_users(stack):
    sa, _ = login(ADMIN, ADMIN_PW)
    _browser_login(sa)
    sa.get(f"{P}/oauth_login", timeout=15)

    tag = uuid.uuid4().hex[:4]
    names = {
        "insp": f"insp_{tag}",
        "prin": f"prin_{tag}",
        "lead": f"lead_{tag}",
        "h_resp": f"hr_{tag}",
        "e_resp": f"er_{tag}",
        "h_coop": f"hc_{tag}",
        "e_coop": f"ec_{tag}",
    }
    sessions = {"admin": sa}
    for key, u in names.items():
        assert create_via_admin_page(sa, u, PW).status_code == 200
        s, _ = login(u, PW)
        _browser_login(s)
        s.get(f"{P}/oauth_login", timeout=15)
        declare_supervision(s)
        sessions[key] = s

    r1 = sa.post(f"{P}/api/admin/departments", json={"name": f"技术发展部_{tag}"}, timeout=15)
    r2 = sa.post(f"{P}/api/admin/departments", json={"name": f"通信运维中心_{tag}"}, timeout=15)
    assert r1.status_code == 201 and r2.status_code == 201
    d_resp, d_coop = r1.json()["id"], r2.json()["id"]

    sa.put(f"{P}/api/admin/users/{names['e_resp']}/department", json={"dept_id": d_resp}, timeout=15)
    sa.put(f"{P}/api/admin/users/{names['h_resp']}/department", json={"dept_id": d_resp}, timeout=15)
    sa.put(f"{P}/api/admin/users/{names['e_coop']}/department", json={"dept_id": d_coop}, timeout=15)
    sa.put(f"{P}/api/admin/users/{names['h_coop']}/department", json={"dept_id": d_coop}, timeout=15)

    # d_resp: lead != prin；d_coop: lead == prin (验证同人跨级后置合并!)
    sa.put(f"{P}/api/admin/departments/{d_resp}/roles", json={
        "admin": names["h_resp"], "head": names["h_resp"], "leader": names["lead"],
    }, timeout=15)
    sa.put(f"{P}/api/admin/departments/{d_coop}/roles", json={
        "admin": names["h_coop"], "head": names["h_coop"], "leader": names["prin"],
    }, timeout=15)
    sa.put(f"{P}/api/admin/org/principal", json={"username": names["prin"]}, timeout=15)
    sa.put(f"{P}/api/admin/org/inspectors", json={"usernames": [names["insp"]]}, timeout=15)

    return {"names": names, "sessions": sessions, "d_resp": d_resp, "d_coop": d_coop, "tag": tag}


def test_dict_crud_template_and_five_categories_matrix(env_users):
    si = env_users["sessions"]["insp"]
    # 1. 一二级分类词库：预置种子 + 模板下载 + Excel 批量导入 + CRUD
    items = si.get(f"{SUP}/dict", timeout=15).json()["items"]
    assert len(items) >= 15
    tpl = si.get(f"{SUP}/dict/template", timeout=15)
    assert tpl.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(tpl.content))
    ws = wb.active
    ws.append(["专项保供", "极端天气防御"])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    ri = si.post(f"{SUP}/dict/import", files={"file": ("dict.xlsx", buf.getvalue())}, timeout=15)
    assert ri.status_code == 200 and ri.json()["imported"] >= 1

    # 2. 5 大预置类别 + 新建自定义类别
    cats = si.get(f"{SUP}/categories", timeout=15).json()["categories"]
    cat_map = {c["name"]: c for c in cats}
    for required_name in ("周月会部署任务", "年度目标任务", "“1388”“235”落地举措", "月度目标任务", "领导指示批示任务"):
        assert required_name in cat_map
    assert cat_map["月度目标任务"]["config"]["fields"]["issue_leader"] is True
    ld_fields = cat_map["领导指示批示任务"]["config"]["fields"]
    assert {
        k: ld_fields[k]
        for k in ("standard", "progress_pct", "dept_head", "lead_leader", "issue_leader", "supervisor_head")
    } == {
        "standard": True, "progress_pct": False, "dept_head": True, "lead_leader": True, "issue_leader": True, "supervisor_head": False,
    }

    rc = si.post(f"{SUP}/categories", json={
        "name": f"网络安全专项_{env_users['tag']}",
        "in_cockpit_chart": True,
        "config": {"fields": {"standard": True, "progress_pct": True, "dept_head": True, "lead_leader": True, "issue_leader": False}},
    }, timeout=15)
    assert rc.status_code == 201


def test_full_v2_lifecycle_homogeneous_branches_deferred_merge_and_scoring(env_users):
    s = env_users["sessions"]
    u = env_users["names"]
    d_resp, d_coop = env_users["d_resp"], env_users["d_coop"]
    cats = {c["name"]: c["id"] for c in s["insp"].get(f"{SUP}/categories", timeout=15).json()["categories"]}

    # 1.1 发布：1个主办 + 1个协办，issue_leaders=[prin]，其中协办支线 lead_leader 也是 prin -> 触发同人后置合并!
    r_create = s["insp"].post(f"{SUP}/tasks", json={
        "category_id": cats["周月会部署任务"],
        "l1_cat": "数智赋能",
        "l2_cat": "人工智能",
        "l3_cat": "闭环验收",
        "title": "建设新一代主协办对称督办引擎",
        "resp_dept_ids": [d_resp],
        "coop_dept_ids": [d_coop],
        "issue_leaders": [u["prin"]],
        "included": True,
    }, timeout=15)
    assert r_create.status_code == 200
    tid = r_create.json()["id"]
    immutable_code = r_create.json()["code"]
    assert immutable_code.startswith("G") and len(immutable_code) == 12

    det0 = s["insp"].get(f"{SUP}/tasks/{tid}", timeout=15).json()
    assert det0["stage"] == "pending_accept"
    assert det0["lead_eq_issue"] is True

    # 再建一条同部门历史任务用于 1.2 Step 2 双向相似绑定
    r_other = s["insp"].post(f"{SUP}/tasks", json={
        "category_id": cats["领导指示批示任务"],
        "title": "关联底层算力扩容保障",
        "resp_dept_ids": [d_resp],
    }, timeout=15)
    other_id, other_code = r_other.json()["id"], r_other.json()["code"]

    # 1.2 Step 1：主办指派 e_resp；协办指派 e_coop
    s["h_resp"].post(f"{SUP}/tasks/{tid}/branches/{d_resp}/assign", json={
        "executor": u["e_resp"],
    }, timeout=15).raise_for_status()
    s["h_coop"].post(f"{SUP}/tasks/{tid}/branches/{d_coop}/assign", json={
        "executor": u["e_coop"],
    }, timeout=15).raise_for_status()

    # 1.2 Step 2：执行人确认完成标准/时限/频率 + 按 code 双向绑定相似任务
    today = datetime.date.today()
    s["e_resp"].post(f"{SUP}/tasks/{tid}/links", json={"other_code": other_code}, timeout=15).raise_for_status()
    s["e_resp"].post(f"{SUP}/tasks/{tid}/branches/{d_resp}/plan", json={
        "standard": "完成核心服务联调", "deadline": (today + datetime.timedelta(days=10)).isoformat(), "freq": "weekly",
    }, timeout=15).raise_for_status()
    # 协办时限设为昨天，用于验证「主办正常、协办超期仅标黄不标红整单」!
    s["e_coop"].post(f"{SUP}/tasks/{tid}/branches/{d_coop}/plan", json={
        "standard": "完成专线割接", "deadline": (today - datetime.timedelta(days=1)).isoformat(), "freq": "weekly",
    }, timeout=15).raise_for_status()

    det_plan = s["insp"].get(f"{SUP}/tasks/{tid}", timeout=15).json()
    coop_steps = [st for st in det_plan["accept_steps"] if st["dept_id"] == d_coop]
    # 协办支线 prin 与终审 issue_leader 同人 -> 支线阶段 prin 自动标记为 merged，无需审两次!
    assert any(st["approver"] == u["prin"] and st["status"] == "merged" for st in coop_steps)

    # 1.2 Step 3：逐级审批（主办 h_resp -> lead；协办 h_coop）-> 汇总至 prin 一次拍板生效!
    for key in ("h_resp", "lead", "h_coop", "prin"):
        sess = s[key]
        uname = u[key]
        d_cur = sess.get(f"{SUP}/tasks/{tid}", timeout=15).json()
        for st in d_cur["accept_steps"]:
            if st["status"] == "active" and st["approver"] == uname:
                sess.post(f"{SUP}/steps/{st['id']}", json={"action": "approve"}, timeout=15).raise_for_status()

    det_active = s["insp"].get(f"{SUP}/tasks/{tid}", timeout=15).json()
    assert det_active["stage"] == "active"
    # 验证零歧义整单状态：主办未超期、协办超期 -> 主状态保持推进中，overdue_resp_depts 为空，lagging_coop_depts 标黄点名协办!
    assert det_active["overdue_resp_depts"] == []
    assert len(det_active["lagging_coop_depts"]) == 1

    # 激活关联任务 other_id 以便测试 2.1 同步更新关联任务
    s["h_resp"].post(f"{SUP}/tasks/{other_id}/branches/{d_resp}/assign", json={"executor": u["e_resp"]}, timeout=15).raise_for_status()
    s["e_resp"].post(f"{SUP}/tasks/{other_id}/branches/{d_resp}/plan", json={
        "standard": "完成底层算力扩容保障", "deadline": (today + datetime.timedelta(days=10)).isoformat(), "freq": "weekly",
    }, timeout=15).raise_for_status()
    for key in ("h_resp", "lead", "prin"):
        sess_o = s[key]
        uname_o = u[key]
        d_oth = sess_o.get(f"{SUP}/tasks/{other_id}", timeout=15).json()
        for st in d_oth["accept_steps"]:
            if st["status"] == "active" and st["approver"] == uname_o:
                sess_o.post(f"{SUP}/steps/{st['id']}", json={"action": "approve"}, timeout=15).raise_for_status()
    assert s["insp"].get(f"{SUP}/tasks/{other_id}", timeout=15).json()["stage"] == "active"

    # 2.1 严格定时推送：非周一（周二）触发 _cycle 不生成周报；周一触发才生成!
    tuesday = datetime.date(2026, 11, 24)
    r_tue = s["admin"].post(f"{SUP}/_cycle", json={"date": tuesday.isoformat()}, timeout=15).json()
    assert r_tue["generated"] == 0

    monday = datetime.date(2026, 11, 23)
    r_mon = s["admin"].post(f"{SUP}/_cycle", json={"date": monday.isoformat()}, timeout=15).json()
    assert r_mon["generated"] >= 3

    # 执行人提交主办已完成(100%) & 协办已完成(100%)（v2.5.17 简化为纯无向关联，提交不再静默覆盖关联任务）
    det_r = s["e_resp"].get(f"{SUP}/tasks/{tid}", timeout=15).json()
    rep_resp = next(r for r in det_r["reports"] if r["dept_id"] == d_resp and r["state"] == "open")
    rep_coop = next(r for r in det_r["reports"] if r["dept_id"] == d_coop and r["state"] == "open")

    s["e_resp"].post(f"{SUP}/reports/{rep_resp['id']}/submit", json={
        "report_status": "已完成",
        "progress_note": "已完成全量引擎压测与双机交付",
        "progress_pct": 100,
    }, timeout=15).raise_for_status()

    # 验证关联任务详情可读到引用参考，但不会被静默覆盖提交
    det_oth_after = s["e_resp"].get(f"{SUP}/tasks/{other_id}", timeout=15).json()
    assert any(lk["code"] == det_r["code"] for lk in (det_oth_after.get("linked_references") or det_oth_after.get("links") or []))
    assert not any(r["state"] in ("flow", "done") and "双机交付" in (r["progress_note"] or "") for r in det_oth_after["reports"])

    s["e_coop"].post(f"{SUP}/reports/{rep_coop['id']}/submit", json={
        "report_status": "已完成",
        "progress_note": "专线割接测试完成",
        "progress_pct": 100,
    }, timeout=15).raise_for_status()

    # 支线填报审结 -> 各自进入 line_completed -> 整单牵头领导 lead 把关呈报 -> 汇总至 prin 四档打分
    for key in ("sup_resp", "h_resp", "lead", "h_coop"):
        sess = s[key]
        uname = u[key]
        d_cur = sess.get(f"{SUP}/tasks/{tid}", timeout=15).json()
        for st in d_cur["report_steps"]:
            if st["status"] == "active" and st["approver"] == uname:
                sess.post(f"{SUP}/steps/{st['id']}", json={"action": "approve"}, timeout=15).raise_for_status()

    d_lead_comp = s["lead"].get(f"{SUP}/tasks/{tid}", timeout=15).json()
    for st in d_lead_comp["completion_steps"]:
        if st["status"] == "active" and st["approver"] == u["lead"]:
            s["lead"].post(f"{SUP}/steps/{st['id']}", json={"action": "approve", "comment": "主配支线核验完毕，呈请销项评定"}, timeout=15).raise_for_status()

    det_comp = s["prin"].get(f"{SUP}/tasks/{tid}", timeout=15).json()
    comp_step = next(st for st in det_comp["completion_steps"] if st["status"] == "active")

    # prin 四档打分：主办评「优秀」，协办评「未完成」 -> 仅协办退回 active，主办保持 line_completed 不陪绑!
    s["prin"].post(f"{SUP}/steps/{comp_step['id']}", json={
        "action": "approve",
        "branch_scores": {str(d_resp): "优秀", str(d_coop): "未完成"},
        "comment": "协办需补充光缆双路由佐证",
    }, timeout=15).raise_for_status()

    det_partial = s["insp"].get(f"{SUP}/tasks/{tid}", timeout=15).json()
    assert det_partial["stage"] == "active"
    ln_map = {ln["dept_id"]: ln for ln in det_partial["lines"]}
    assert ln_map[d_resp]["line_status"] == "line_completed" and ln_map[d_resp]["score"] == "优秀"
    assert ln_map[d_coop]["line_status"] == "active" and ln_map[d_coop]["score"] == "未完成"

    # 2.2 专责直接修改标题与三级分类 -> 任务编号 code 100% 保持不变!
    s["insp"].patch(f"{SUP}/tasks/{tid}", json={
        "title": "建设新一代主协办对称督办引擎（修订版）",
        "l3_cat": "双路由整改",
    }, timeout=15).raise_for_status()
    assert s["insp"].get(f"{SUP}/tasks/{tid}", timeout=15).json()["code"] == immutable_code

    # 2.2 领导下达最新要求 -> 同步双推至督办专责 insp + 主协办全部执行人 (e_resp, e_coop)!
    s["prin"].post(f"{SUP}/tasks/{tid}/directives", json={"note": "请于周五前补齐双路由演练记录"}, timeout=15).raise_for_status()
    for target_key in ("insp", "e_resp", "e_coop"):
        todos = s[target_key].get(f"{SUP}/todos", timeout=15).json()["todos"]
        assert any(td["kind"] == "directive" and td["code"] == immutable_code for td in todos), target_key

    # 2.3 发起督办考核（含依据文件）
    r_ass = s["insp"].post(
        f"{SUP}/tasks/{tid}/assess",
        data={"note": "协办首次交付未附演练记录，予以通报提醒"},
        files={"file": ("evidence.txt", b"drill-audit-log", "text/plain")},
        timeout=15,
    )
    assert r_ass.status_code == 201
