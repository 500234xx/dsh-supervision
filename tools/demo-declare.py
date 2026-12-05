"""智慧督办 2.0 业务应用安装声明脚本：为信通分公司通讯录代表账号在底座能力目录启用 dsh-web-supervision（POST /api/catalog/toggle）。

用法：python3 tools/demo-declare.py [ORIGIN] [账号...]
"""
import os
import sys

from _demo_common import DEMO_ISC_USERS, login as _isc_login, require_env_pass, resolve_origin

ORIGIN = resolve_origin()
ADMIN_USER = os.environ.get("DSH_ADMIN_LOGIN", "dengjunlin")
USERS = sys.argv[2:] or [
    u["login_name"]
    for u in DEMO_ISC_USERS
    if u["login_name"] != ADMIN_USER and not str(u["bizorg_id"]).startswith("o20") and u["bizorg_id"] not in ("o21", "o22")
]
ITEMS = ["dsh-web-supervision"]


if __name__ == "__main__":
    demo_pw = require_env_pass("DSH_DEMO_PASS")
    for u in USERS:
        s = _isc_login(ORIGIN, u, demo_pw, service="platform")
        for item in ITEMS:
            r = s.post(
                f"{ORIGIN}/services/platform/api/catalog/toggle",
                json={"item": item, "enabled": True},
                timeout=30,
            )
            assert r.status_code == 200, f"{u} 启用 {item}: {r.status_code} {r.text[:120]}"
        print(f"[declare] {u} -> {ITEMS}")

    admin_pass = require_env_pass("DSH_ADMIN_PASS", "DSH_DEMO_PASS")
    sa = _isc_login(ORIGIN, ADMIN_USER, admin_pass, service="platform")
    for item in ITEMS:
        r = sa.post(
            f"{ORIGIN}/services/platform/api/catalog/toggle",
            json={"item": item, "enabled": True},
            timeout=30,
        )
        assert r.status_code == 200, f"{ADMIN_USER} 启用 {item}: {r.status_code} {r.text[:120]}"
    print(f"[declare] {ADMIN_USER} -> {ITEMS}")
    print("DONE")
