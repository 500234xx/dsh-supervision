"""督办浏览器级 e2e 助手：底座 DshPage 复用 + 场景专属入口。"""
import time

from browser import DshPage  # 底座 tests/e2e 的通用 DshPage

SUP_CLICK = (
    'button:has-text("督办"), [role="button"]:has-text("督办"),'
    ' a:has-text("督办"), [class*=panelRow]:has-text("督办"),'
    ' button:has-text("Supervision"),'
    ' [role="button"]:has-text("Supervision"),'
    ' a:has-text("Supervision"),'
    ' [class*=panelRow]:has-text("Supervision")'
)


def open_supervision_panel(dsh, username):
    """点侧栏督办入口；首进提示登录平台时走一遍 OAuth 往返。"""
    dsh.dismiss_first_run_dialogs()
    dsh.page.locator(SUP_CLICK).first.click()
    dsh.page.wait_for_selector(
        "[data-testid='sup-panel'], [data-testid='sup-login']", timeout=60_000)
    if dsh.page.locator("[data-testid='sup-login']").count():
        dsh.page.locator("[data-testid='sup-login']").click()
        dsh.page.wait_for_url(lambda u: "/user/" in u, timeout=60_000)
        dsh.open_dsh(username)
        dsh.dismiss_first_run_dialogs()
        dsh.page.locator(SUP_CLICK).first.click()
    try:
        dsh.page.wait_for_selector("[data-testid='sup-panel']", timeout=60_000)
    except Exception:
        page = dsh.page
        print(f"[sup-panel 未出现] url={page.url}")
        print(f"[sup-panel 未出现] sup-login="
              f"{page.locator('[data-testid=sup-login]').count()}"
              f" sup-click-matches={page.locator(SUP_CLICK).count()}"
              f" dialogs={page.locator('[role=dialog]').count()}"
              f" inert={page.locator('div[inert]').count()}")
        body = page.locator("body").inner_text()[:800]
        print(f"[sup-panel 未出现] body={body!r}")
        page.screenshot(path="/tmp/sup_panel_fail.png")
        raise


def wait_ready(page, username, timeout=240_000):
    """DSH SPA 就绪轮询（首跑含拉起容器）。"""
    deadline = time.time() + timeout / 1000
    while time.time() < deadline:
        if page.locator("text=/示例插件|督办/").count() > 0:
            return True
        page.wait_for_timeout(3000)
        if "/user/" not in page.url and "spawn" not in page.url:
            page.goto(f"http://127.0.0.1:8000/hub/user/{username}/",
                      wait_until="domcontentloaded")
    raise AssertionError(f"DSH 页面没就绪，停在 {page.url}")
