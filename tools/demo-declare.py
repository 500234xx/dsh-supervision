"""智慧督办 2.0 业务应用安装声明脚本：为信通分公司演示账号在底座能力目录启用 dsh-web-supervision（POST /api/catalog/toggle）。

用法：python3 tools/demo-declare.py [ORIGIN] [账号...]
"""
import os
import re
import sys
import urllib3

import requests

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

ORIGIN = (sys.argv[1] if len(sys.argv) > 1 else os.environ.get("DSH_PUBLIC_ORIGIN", "https://localhost:8443")).rstrip("/")
USERS = sys.argv[2:] or [
    "zhangwg", "lim", "daic", "liuy", "maj", "dengll", "zhaop",
    "xielj", "chenmh", "xuf", "zhout", "zhengj", "pengyz", "wangss",
    "liumc", "wux", "huy",
]
ITEMS = ["dsh-web-supervision"]
PW = os.environ.get("DSH_DEMO_PASS", "Demo@2026")


def login(username, password):
    s = requests.Session()
    s.trust_env = False
    s.verify = False
    r = s.get(f"{ORIGIN}/hub/login", timeout=30)
    assert "isc_sso/oauth2.0/authorize" in r.url, r.url
    hidden = dict(re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', r.text))
    r = s.post(r.url, data={
        "login_name": username,
        "password": password,
        **hidden,
    }, timeout=30, allow_redirects=True)
    assert "账号或口令错误" not in r.text and "已停用" not in r.text, f"ISC 登录失败: {username}"
    r = s.get(f"{ORIGIN}/services/platform/oauth_login", timeout=30, allow_redirects=True)
    assert r.status_code == 200, f"OAuth 回跳失败: {r.status_code}"
    return s


if __name__ == "__main__":
    for u in USERS:
        s = login(u, PW)
        for item in ITEMS:
            r = s.post(
                f"{ORIGIN}/services/platform/api/catalog/toggle",
                json={"item": item, "enabled": True},
                timeout=30,
            )
            assert r.status_code == 200, f"{u} 启用 {item}: {r.status_code} {r.text[:120]}"
        print(f"[declare] {u} -> {ITEMS}")

    admin_user = os.environ.get("DSH_ADMIN_LOGIN", "dengjl4430")
    admin_pass = os.environ.get("DSH_ADMIN_PASS", "wsad8246")
    sa = login(admin_user, admin_pass)
    for item in ITEMS:
        r = sa.post(
            f"{ORIGIN}/services/platform/api/catalog/toggle",
            json={"item": item, "enabled": True},
            timeout=30,
        )
        assert r.status_code == 200, f"{admin_user} 启用 {item}: {r.status_code} {r.text[:120]}"
    print(f"[declare] {admin_user} -> {ITEMS}")
    print("DONE")
