"""演示栈安装声明：替演示账号逐个登录、逐个声明督办三件套
（插件/技能/MCP——底座 docs/adr/0001 的「安装 = 用户声明」）。

装载由声明驱动：声明后每个账号下次启动实例自动装齐（或演示中现场
点「安装」即时生效——插件类可热装）。幂等：声明行 ON CONFLICT
覆盖写，重跑无害。

用法：uv run --with requests python tools/demo-declare.py [ORIGIN] [账号...]
账号缺省 = 手册账号表里的全部演示账号。
"""
import re
import sys

import requests

ORIGIN = (sys.argv[1] if len(sys.argv) > 1
          else "https://djl-lenovo-xiaoxinair-15itl-2021.tailc74bfe.ts.net:8443")
USERS = sys.argv[2:] or [
    "zhangwg", "sunl", "zhout", "zhengj", "maj", "wux", "liuy", "huy",
    "lim", "chenmh", "xuf", "wangyy", "zhaop",
]
ITEMS = ["dsh-web-supervision", "sup-doc-import", "sup-mcp"]
PW = "Demo@2026"


def login(username, password):
    s = requests.Session()
    s.trust_env = False
    r = s.get(f"{ORIGIN}/hub/login", timeout=30)
    assert "isc_sso/oauth2.0/authorize" in r.url, r.url
    hidden = dict(re.findall(
        r'<input type="hidden" name="([^"]+)" value="([^"]*)"', r.text))
    r = s.post(r.url, data={
        "login_name": username, "password": password, **hidden,
    }, timeout=30, allow_redirects=True)
    assert "账号或口令错误" not in r.text and "已停用" not in r.text, \
        f"ISC 登录失败: {username}"
    r = s.get(f"{ORIGIN}/services/platform/oauth_login",
              timeout=30, allow_redirects=True)
    assert r.status_code == 200, f"OAuth 回跳失败: {r.status_code}"
    return s


for u in USERS:
    s = login(u, PW)
    for item in ITEMS:
        r = s.post(f"{ORIGIN}/services/platform/api/toolbox/install",
                   json={"name": item}, timeout=30)
        assert r.status_code == 200, \
            f"{u} 声明 {item}: {r.status_code} {r.text[:120]}"
    print(f"[declare] {u} +{len(ITEMS)} 件")

# 平台管理员也声明：演示「访问面分层」要能走通 admin 打开督办面板 →
# 身份空态页 → 一键进管理视图（无声明则面板入口都不出现）
sa = login("admin", "wsad8246")
for item in ITEMS:
    r = sa.post(f"{ORIGIN}/services/platform/api/toolbox/install",
                json={"name": item}, timeout=30)
    assert r.status_code == 200, \
        f"admin 声明 {item}: {r.status_code} {r.text[:120]}"
print(f"[declare] admin +{len(ITEMS)} 件")
print("DONE")
