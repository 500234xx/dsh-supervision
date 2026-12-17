"""智慧督办 2.0 真实 Chromium 浏览器全链路 UI 验收（侧栏业务应用挂载、规则配置视图、主协办立项、详情双分区、驾驶舱单主场与顶栏督办助手）。"""
import re
import uuid

from playwright.sync_api import sync_playwright

from browser import DshPage
from sup_browser import declare_supervision
from test_a1_stack import ADMIN, ADMIN_PW, ORIGIN, login
from test_a4_admin import create_via_admin_page
from test_p1_platform import _browser_login

P = f"{ORIGIN}/services/supervision"
PW = "v2-ui-pass"


def test_supervision_v2_real_browser_workbench_and_cockpit(stack):
    sa, _ = login(ADMIN, ADMIN_PW)
    _browser_login(sa)
    sa.get(f"{P}/oauth_login", timeout=15)

    tag = uuid.uuid4().hex[:4]
    u_insp = f"ui_insp_{tag}"
    u_head = f"ui_head_{tag}"
    for u in (u_insp, u_head):
        assert create_via_admin_page(sa, u, PW).status_code == 200
        su, _ = login(u, PW)
        _browser_login(su)
        su.get(f"{P}/oauth_login", timeout=15)
        declare_supervision(su)

    d_resp = sa.post(f"{P}/api/admin/departments", json={"name": f"架构中心_{tag}"}, timeout=15).json()["id"]
    d_coop = sa.post(f"{P}/api/admin/departments", json={"name": f"调控中心_{tag}"}, timeout=15).json()["id"]
    sa.put(f"{P}/api/admin/departments/{d_resp}/roles", json={"admin": u_head, "head": u_head, "leader": ADMIN}, timeout=15)
    sa.put(f"{P}/api/admin/departments/{d_coop}/roles", json={"admin": u_head, "head": u_head, "leader": ADMIN}, timeout=15)
    sa.put(f"{P}/api/admin/org/principal", json={"username": ADMIN}, timeout=15)
    sa.put(f"{P}/api/admin/org/inspectors", json={"usernames": [u_insp]}, timeout=15)

    with sync_playwright() as pw:
        dp = DshPage(pw)
        try:
            dp.login(u_insp, PW)
            dp.open_dsh(u_insp)
            dp.open_supervision_panel(u_insp)
            page = dp.page

            # 1. 验证督办专责工作台打开：顶栏右侧「规则配置」子视图（任务类别矩阵 + 标准分类词库）
            page.locator("[data-testid='sup-view-config']").click()
            page.wait_for_selector("[data-testid='sup-cat-admin']", timeout=15_000)
            page.wait_for_selector("text=领导指示批示任务", timeout=15_000)

            page.locator("[data-testid='sup-cfg-tab-dict']").click()
            page.wait_for_selector("[data-testid='sup-dict-admin']", timeout=15_000)

            # 2. 返回专责单主场「全景督办台」，真实浏览器手工新建含主办+配合部门的任务（自动生成不可变任务编号与 DB- 展示编号）
            page.locator("[data-testid='sup-back-home']").click()
            page.wait_for_selector("[data-testid='sup-view-body-ledger']", timeout=15_000)
            page.locator("[data-testid='sup-create']").click()
            page.locator("[data-testid='sup-create-l1']").fill("数智赋能")
            page.locator("[data-testid='sup-create-l2']").fill("平台底座")
            page.locator("[data-testid='sup-create-title']").fill(f"浏览器验收主协办对称督办事项_{tag}")
            page.locator(f"[data-testid='sup-resp-{d_resp}']").check()
            page.locator(f"[data-testid='sup-assist-{d_coop}']").check()
            page.locator("[data-testid='sup-create-submit']").click()

            # 3. 台账出现新任务，点击进入详情校验 DB-YYYY-NNN 易读展示编号与上主办/下配合对称支线卡
            row = page.locator(f"tr:has-text('浏览器验收主协办对称督办事项_{tag}')").first
            row.wait_for(timeout=20_000)
            row.click()
            code_txt = page.locator("[data-testid='sup-detail-code']").inner_text(timeout=15_000).strip()
            assert re.fullmatch(r"DB-\d{4}-\d{3,}", code_txt), f"expected DB-YYYY-NNN display code, got {code_txt!r}"
            assert page.locator(f"[data-testid='sup-branch-{d_resp}']").is_visible()
            assert page.locator(f"[data-testid='sup-branch-{d_coop}']").is_visible()
            page.locator("button[aria-label='关闭']").first.click()

            # 4. 经顶栏单主场巡检开关切换到全景驾驶舱：校验去重 KPI、顶栏「督办助手」抽屉唤醒、集中签批与本周期反馈抽屉
            page.locator("[data-testid='sup-view-company-cockpit']").click()
            ck = page.locator("[data-testid='sup-view-body-company-cockpit']")
            ck.wait_for(timeout=20_000)
            assert page.locator("[data-testid='sup-ck-kpis']").is_visible()

            qa_btn = page.locator("[data-testid='sup-qa-btn']")
            assert qa_btn.is_visible()
            qa_btn.click()
            page.wait_for_selector("[data-testid='sup-ck-qa']", timeout=10_000)
            page.locator("[data-testid='sup-ck-qa'] button[aria-label='关闭']").click()

            page.locator("[data-testid='sup-ck-weekly-due']").click()
            page.wait_for_selector("[data-testid='sup-due-approval-drawer']", timeout=15_000)
        finally:
            dp.close()
