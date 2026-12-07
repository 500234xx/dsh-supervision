"""智慧督办 2.0 浏览器级 E2E 助手：装载单一业务应用包 `dsh-web-supervision` 并打开督办视图。"""
from browser import ADMIN, DshPage
from test_a1_stack import ORIGIN

APP_PACKAGES = ("dsh-web-supervision",)


def declare_supervision(session):
    """为当前登录会话在能力目录启用智慧督办业务应用（幂等）。"""
    for name in APP_PACKAGES:
        r = session.post(
            f"{ORIGIN}/services/platform/api/catalog/toggle",
            json={"item": name, "enabled": True},
            timeout=30,
        )
        assert r.status_code == 200, f"启用 {name} 失败: {r.status_code} {r.text[:200]}"


SUP_CLICK = (
    'button:has-text("重点工作督办"), [role="button"]:has-text("重点工作督办"),'
    ' a:has-text("重点工作督办"), [class*=panelRow]:has-text("重点工作督办"),'
    ' button:has-text("督办"), [role="button"]:has-text("督办"),'
    ' a:has-text("督办"), [class*=panelRow]:has-text("督办"),'
    ' button:has-text("Supervision"),'
    ' [role="button"]:has-text("Supervision"),'
    ' a:has-text("Supervision"),'
    ' [class*=panelRow]:has-text("Supervision")'
)


def open_supervision_panel(self, username=ADMIN):
    """点击侧边栏「督办」入口并等待业务面板渲染完成。"""
    self.dismiss_first_run_dialogs()
    self.page.locator(SUP_CLICK).first.click(timeout=240_000)
    self.page.wait_for_selector(
        "[data-testid='sup-panel'], [data-testid='sup-login']",
        timeout=60_000,
    )
    if self.page.locator("[data-testid='sup-login']").count():
        self.page.locator("[data-testid='sup-login']").click()
        self.page.wait_for_url(lambda u: "/user/" in u, timeout=60_000)
        self.open_dsh(username)
        self.dismiss_first_run_dialogs()
        self.page.locator(SUP_CLICK).first.click()
    self.page.wait_for_selector("[data-testid='sup-panel']", timeout=60_000)


DshPage.open_supervision_panel = open_supervision_panel
