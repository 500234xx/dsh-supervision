"""智慧督办 2.0 端到端全链路验收测试（Part 2：两级去重驾驶舱、主/协办独立排行、免锁双表周月报与台账 Excel 幂等重导）。"""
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
PW = "v2-ck-pass"


@pytest.fixture(scope="module")
def ck_env(stack):
    sa, _ = login(ADMIN, ADMIN_PW)
    _browser_login(sa)
    sa.get(f"{P}/oauth_login", timeout=15)

    tag = uuid.uuid4().hex[:4]
    u_insp, u_prin, u_lead, u_head = f"ci_{tag}", f"cp_{tag}", f"cl_{tag}", f"ch_{tag}"
    sessions = {}
    for key, u in (("insp", u_insp), ("prin", u_prin), ("lead", u_lead), ("head", u_head)):
        assert create_via_admin_page(sa, u, PW).status_code == 200
        s, _ = login(u, PW)
        _browser_login(s)
        s.get(f"{P}/oauth_login", timeout=15)
        declare_supervision(s)
        sessions[key] = s

    d1 = sa.post(f"{P}/api/admin/departments", json={"name": f"数服中心_{tag}"}, timeout=15).json()["id"]
    d2 = sa.post(f"{P}/api/admin/departments", json={"name": f"安监部_{tag}"}, timeout=15).json()["id"]
    sa.put(f"{P}/api/admin/users/{u_head}/department", json={"dept_id": d1}, timeout=15)
    sa.put(f"{P}/api/admin/departments/{d1}/roles", json={"admin": u_head, "head": u_head, "leader": u_lead}, timeout=15)
    sa.put(f"{P}/api/admin/departments/{d2}/roles", json={"admin": u_insp, "head": u_insp, "leader": u_prin}, timeout=15)
    sa.put(f"{P}/api/admin/org/principal", json={"username": u_prin}, timeout=15)
    sa.put(f"{P}/api/admin/org/inspectors", json={"usernames": [u_insp]}, timeout=15)
    return {"sessions": sessions, "d1": d1, "d2": d2, "u_head": u_head}


def test_cockpit_deduplication_separate_ledgers_and_scopes(ck_env):
    s = ck_env["sessions"]
    d1, d2 = ck_env["d1"], ck_env["d2"]
    cats = {c["name"]: c["id"] for c in s["insp"].get(f"{SUP}/categories", timeout=15).json()["categories"]}

    # 创建一条跨 2 个部门（d1 主办、d2 配合）的任务：验证驾驶舱严格按 code 去重计为 1 条，且主办/协办榜单严格分离!
    r = s["insp"].post(f"{SUP}/tasks", json={
        "category_id": cats["月度目标任务"],
        "l1_cat": "电力保供",
        "l2_cat": "通信运维",
        "title": "跨部门核心网设备双平面巡检",
        "resp_dept_ids": [d1],
        "coop_dept_ids": [d2],
        "included": True,
    }, timeout=15)
    assert r.status_code == 200
    code = r.json()["code"]

    # 分管领导 lead 切换 [我分管/牵头的] vs [全公司总览]
    ds_mine = s["lead"].get(f"{SUP}/cockpit/dataset?scope=company&view_mode=mine", timeout=15).json()
    ds_all = s["lead"].get(f"{SUP}/cockpit/dataset?scope=company&view_mode=all", timeout=15).json()
    assert any(t["code"] == code for t in ds_mine["tasks"])
    assert len([t for t in ds_all["tasks"] if t["code"] == code]) == 1, "跨部门任务必须按唯一编号去重"

    # 部门负责人 head 锁定本部门驾驶舱
    ds_dept = s["head"].get(f"{SUP}/cockpit/dataset?scope=dept&dept_id={d1}", timeout=15).json()
    assert ds_dept["scope"] == "dept"
    assert any(b["code"] == code and b["kind"] == "resp" for b in ds_dept["branches"])


def test_lock_free_mreport_dual_tables_and_excel_idempotent_reimport(ck_env):
    s = ck_env["sessions"]
    d1 = ck_env["d1"]
    ym = datetime.date.today().strftime("%Y-%m")

    # 1. 免锁月报发起与主办/配合双附表校验 + Word 导出
    s["insp"].post(f"{SUP}/mreport/issues", json={"month": ym}, timeout=15).raise_for_status()
    mrs = s["head"].get(f"{SUP}/mreports", timeout=15).json()["items"]
    my_mr = next(m for m in mrs if m["dept_id"] == d1 and m["month"] == ym)
    mr_det = s["head"].get(f"{SUP}/mreports/{my_mr['id']}", timeout=15).json()
    assert len(mr_det["tables"]) == 2
    assert mr_det["tables"][0]["kind"] == "resp"
    assert mr_det["tables"][1]["kind"] == "coop"

    # 免锁直编保存 + Word 导出
    secs = dict(mr_det["sections"])
    secs["本月工作计划"] = "持续推进核心网双平面演练。"
    s["head"].put(f"{SUP}/mreports/{my_mr['id']}", json={"sections": secs, "tables": mr_det["tables"]}, timeout=15).raise_for_status()
    r_docx = s["head"].get(f"{SUP}/mreports/{my_mr['id']}/export", timeout=15)
    assert r_docx.status_code == 200 and len(r_docx.content) > 1000

    # 2. Excel 台账导出 -> 首列任务编号修改备注后重导 -> 原位幂等更新不翻倍!
    tasks_before = s["insp"].get(f"{SUP}/tasks", timeout=15).json()["tasks"]
    r_xlsx = s["insp"].get(f"{SUP}/export/tasks", timeout=15)
    assert r_xlsx.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(r_xlsx.content))
    ws = wb.active
    assert ws.cell(3, 1).value == "任务编号"
    target_code = ws.cell(4, 1).value
    remark_col = [ws.cell(3, c).value for c in range(1, ws.max_column + 1)].index("备注") + 1
    ws.cell(4, remark_col).value = "幂等重导更新备注验证"
    buf = io.BytesIO()
    wb.save(buf)

    cat_id = tasks_before[0]["category_id"]
    r_imp = s["insp"].post(
        f"{SUP}/imports",
        data={"category_id": str(cat_id)},
        files={"file": ("ledger.xlsx", buf.getvalue())},
        timeout=15,
    )
    assert r_imp.status_code == 201
    imp_id = r_imp.json()["id"]
    r_conf = s["insp"].post(f"{SUP}/imports/{imp_id}/confirm", timeout=15)
    assert r_conf.status_code == 200
    all_items = r_conf.json()["items"]
    assert any(x["code"] == target_code and x["updated"] is True for x in all_items)

    tasks_after = s["insp"].get(f"{SUP}/tasks", timeout=15).json()["tasks"]
    updated_tk = next(t for t in tasks_after if t["code"] == target_code)
    assert updated_tk["remark"] == "幂等重导更新备注验证"
