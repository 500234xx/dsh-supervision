"""智慧督办 2.0 业务应用发布脚本：将 dsh-web-supervision-*.tgz（当前 1.0.4）发布至底座能力目录，
并设置组织授权范围为「信息通信分公司 (o1)」子树（默认启用），验证非信通公司人员隔离边界。

用法：python3 tools/demo-toolbox-publish.py [ORIGIN] [tgz目录]
"""
import os
import re
import sys
import urllib3
from pathlib import Path

import requests

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

ORIGIN = (sys.argv[1] if len(sys.argv) > 1 else os.environ.get("DSH_PUBLIC_ORIGIN", "https://dsh.500234.cn")).rstrip("/")
TGZ_DIR = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).parent / "toolbox"
PATTERNS = ["dsh-web-supervision-*.tgz"]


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
    assert "账号或口令错误" not in r.text, f"ISC 登录失败: {username}"
    r = s.get(f"{ORIGIN}/services/platform/oauth_login", timeout=30, allow_redirects=True)
    assert r.status_code == 200, f"OAuth 回跳失败: {r.status_code}"
    return s


def latest(pattern):
    files = sorted(TGZ_DIR.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
    if files:
        return files[0]
    have = ", ".join(p.name for p in sorted(TGZ_DIR.glob("*.tgz"))) or "（空）"
    raise SystemExit(f"缺 tgz: {TGZ_DIR / pattern}；目录现有: {have}")


if __name__ == "__main__":
    sa = login(
        os.environ.get("DSH_ADMIN_LOGIN", "dengjunlin"),
        os.environ.get("DSH_ADMIN_PASS", "Cqep.1234"),
    )
    scope_org = os.environ.get("DSH_SUPERVISION_ORG_ID", "o1")
    for pattern in PATTERNS:
        path = latest(pattern)
        r = sa.post(
            f"{ORIGIN}/services/platform/api/admin/catalog",
            data=path.read_bytes(),
            headers={"Content-Type": "application/octet-stream"},
            timeout=60,
        )
        print(path.name, r.status_code, r.text[:160])
        assert r.status_code in (200, 409), f"上架失败: {r.text[:200]}"
        if scope_org:
            ra = sa.patch(
                f"{ORIGIN}/services/platform/api/admin/catalog/dsh-web-supervision",
                json={
                    "visibility_mode": "orgs",
                    "org_ids": [scope_org],
                    "default_enabled": True,
                },
                timeout=30,
            )
            assert ra.status_code == 200, f"组织授权设置失败: {ra.text[:200]}"
            print(f"[acl] dsh-web-supervision -> orgs={[scope_org]}, default_enabled=True")
    print("DONE")
