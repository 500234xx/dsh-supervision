"""S22 四视角：角色自适应默认 + 手动切换。

逐项验收：
- /me 身份快照：principal / dept_leader_of / dept_head_of /
  dept_admin_of / inspector——四视角默认的判定依据
- 默认视角按 spec 四视角拍板：专责→台账、主要负责人→驾驶舱、
  分管领导→审批、其余（执行人）→办理
- 视角人人可手动切，手选后不回退身份默认
"""

import uuid

import pytest
from playwright.sync_api import sync_playwright

from sup_browser import DshPage
from test_a1_stack import ADMIN, ADMIN_PW, ORIGIN, login
from test_a4_admin import create_via_admin_page
from test_p1_platform import _browser_login

P = f"{ORIGIN}/services/supervision"
SUP = f"{P}/api/supervision"
PW = "s22-pass"
INSP = f"s22i{uuid.uuid4().hex[:4]}"
AD, HD, LD, PR, EX = (f"s22{r}{uuid.uuid4().hex[:3]}"
                      for r in ("a", "h", "l", "p", "e"))
DEPT = f"S22部{uuid.uuid4().hex[:3]}"
USERS = (INSP, AD, HD, LD, PR, EX)

_state = {}


def _bs(u):
    s, _ = login(u, PW)
    assert _browser_login(s).status_code == 200
    return s


@pytest.fixture(scope="module")
def org(stack):  # noqa: F811
    sa, _ = login(ADMIN, ADMIN_PW)
    for u in USERS:
        assert create_via_admin_page(sa, u, PW).status_code == 200
    # ADR 0001 正路：替本模块全部用户声明三件套（四视角测试都要开面板）
    from sup_browser import declare_trio

    for u in USERS:
        declare_trio(_bs(u))
    _browser_login(sa)
    r = sa.post(f"{P}/api/admin/departments", json={"name": DEPT},
                timeout=15)
    did = r.json()["id"]
    for role, user in (("admin", AD), ("head", HD), ("leader", LD)):
        assert sa.put(f"{P}/api/admin/departments/{did}/roles",
                      json={role: user}, timeout=15).status_code == 200
    assert sa.put(f"{P}/api/admin/org/principal",
                  json={"username": PR}, timeout=15).status_code == 200
    assert sa.put(f"{P}/api/admin/org/inspectors",
                  json={"usernames": [INSP]}, timeout=15).status_code == 200
    return did


def test_me_identity_fields(org):
    """/me 给面板的身份快照：四视角默认的判定依据。"""
    me = _bs(EX).get(f"{SUP}/me", timeout=15).json()
    assert me == {
        "username": EX, "inspector": False, "principal": False,
        "platform_admin": False,
        "dept_admin_of": [], "dept_head_of": [], "dept_leader_of": [],
    }, me
    for u, field, want in (
        (INSP, "inspector", True), (PR, "principal", True),
        (AD, "dept_admin_of", [org]), (HD, "dept_head_of", [org]),
        (LD, "dept_leader_of", [org]),
    ):
        me = _bs(u).get(f"{SUP}/me", timeout=15).json()
        assert me[field] == want, f"{u}.{field}: {me}"


def _open(pw, username):
    dsh = DshPage(pw)
    dsh.login(username, PW)
    dsh.page.goto(f"{ORIGIN}/services/platform/oauth_login",
                  wait_until="domcontentloaded")
    dsh.open_dsh(username)
    dsh.open_supervision_panel(username)
    return dsh


def _assert_view(page, view):
    # 身份默认在 /me 返回后才生效：先渲染办理兜底，再翻到默认视角
    page.wait_for_selector(
        f"[data-testid='sup-view-{view}'].on", timeout=30_000)
    assert page.locator(
        f"[data-testid='sup-view-body-{view}']").count() > 0


@pytest.mark.parametrize("username,view", [
    (INSP, "ledger"), (PR, "cockpit"), (LD, "approve"),
    (AD, "approve"),
])
def test_default_view_by_role(org, username, view):
    """默认视角按身份自适应（spec 四视角拍板）。"""
    pw = sync_playwright().start()
    try:
        dsh = _open(pw, username)
        _assert_view(dsh.page, view)
    finally:
        pw.stop()


def test_executor_sees_only_work(org):
    """纯执行人只有办理一档——视角按身份发放，不全员塞满。"""
    pw = sync_playwright().start()
    try:
        dsh = _open(pw, EX)
        _assert_view(dsh.page, "work")
        for hidden in ("approve", "cockpit", "ledger"):
            assert dsh.page.locator(
                f"[data-testid='sup-view-{hidden}']").count() == 0
    finally:
        pw.stop()


def test_leader_can_switch_views(org):
    """分管领导视角可手切（审批↔驾驶舱），手选后不回退。"""
    pw = sync_playwright().start()
    try:
        dsh = _open(pw, LD)
        _assert_view(dsh.page, "approve")
        dsh.page.locator("[data-testid='sup-view-cockpit']").click()
        _assert_view(dsh.page, "cockpit")
    finally:
        pw.stop()


def test_admin_default_view_follows_layering(stack):
    """访问面分层（2026-11-24 拍板）：platform-admin ≠ 督办业务管理员。
    admin 未挂业务角色时默认落「身份空态」页（S24 的「默认管理」旧契约
    退役），空态一键进管理视图；被业务用例挂过角色的仍按业务默认，
    「管理」标签始终在视角清单里可手动切换。"""
    from playwright.sync_api import sync_playwright

    from sup_browser import DshPage
    from test_a1_stack import ADMIN, ADMIN_PW

    pw = sync_playwright().start()
    try:
        dsh = DshPage(pw)
        dsh.login(ADMIN, ADMIN_PW)
        dsh.page.goto(
            f"{ORIGIN}/services/platform/oauth_login",
            wait_until="domcontentloaded")
        dsh.open_dsh(ADMIN)
        dsh.open_supervision_panel(ADMIN)
        page = dsh.page
        # 管理标签：管理员的视角清单里始终在位（业务身份在身时默认
        # 视角随业务，管理走手动切换）
        page.locator(
            "[data-testid='sup-view-manage']").wait_for(
                timeout=60_000)
        # 新栈 admin 未挂业务角色：默认就是身份空态页——一键进管理；
        # 已被业务用例挂过角色（默认随业务）则直接切管理标签
        try:
            page.wait_for_selector(
                "[data-testid='sup-view-body-intro']", timeout=5_000)
            page.locator("[data-testid='sup-intro-enter']").click()
        except Exception:
            page.locator("[data-testid='sup-view-manage']").click()
        page.wait_for_selector("[data-testid='sup-manage']",
                                timeout=60_000)
        page.wait_for_selector("text=主要负责人与督办专责",
                               timeout=30_000)
    finally:
        pw.stop()
