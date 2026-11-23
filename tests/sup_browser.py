"""督办浏览器级 e2e 助手：底座 DshPage 复用 + 场景专属入口。

入口以方法形式绑回 DshPage（历史 s 系列都是 dsh.open_supervision_panel
的调用形态），场景不改动底座 browser.py。
"""
import time

from browser import ADMIN, DshPage  # 底座 tests/e2e 的通用 DshPage
from test_a1_stack import ORIGIN

# 工具箱三件套（ADR 0001：上架由会话夹具完成，装载靠各用户安装声明）
TRIO = ("dsh-web-supervision", "sup-doc-import", "sup-mcp")


def declare_trio(session):
    """替当前会话用户声明三件套（幂等，重跑 200）。"""
    for name in TRIO:
        r = session.post(
            f"{ORIGIN}/services/platform/api/toolbox/install",
            json={"name": name}, timeout=30)
        assert r.status_code == 200, \
            f"声明 {name} 失败: {r.status_code} {r.text[:200]}"


SUP_CLICK = (
    'button:has-text("督办"), [role="button"]:has-text("督办"),'
    ' a:has-text("督办"), [class*=panelRow]:has-text("督办"),'
    ' button:has-text("Supervision"),'
    ' [role="button"]:has-text("Supervision"),'
    ' a:has-text("Supervision"),'
    ' [class*=panelRow]:has-text("Supervision")'
)


def open_supervision_panel(self, username=ADMIN):
    """点侧栏督办入口；首进提示登录平台时走一遍 OAuth 往返。"""
    self.dismiss_first_run_dialogs()
    # 全套负载下新拉实例的插件注册会慢半拍：给足与面板等待
    # 同级的预算（默认 30s 在满栈时不够）
    self.page.locator(SUP_CLICK).first.click(timeout=240_000)
    self.page.wait_for_selector(
        "[data-testid='sup-panel'], [data-testid='sup-login']", timeout=60_000)
    if self.page.locator("[data-testid='sup-login']").count():
        self.page.locator("[data-testid='sup-login']").click()
        self.page.wait_for_url(lambda u: "/user/" in u, timeout=60_000)
        self.open_dsh(username)
        self.dismiss_first_run_dialogs()
        self.page.locator(SUP_CLICK).first.click()
    try:
        self.page.wait_for_selector("[data-testid='sup-panel']",
                                     timeout=60_000)
    except Exception:
        page = self.page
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


DshPage.open_supervision_panel = open_supervision_panel
