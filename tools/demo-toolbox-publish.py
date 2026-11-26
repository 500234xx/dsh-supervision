"""智慧督办 2.0 业务应用发布脚本：将 dsh-web-supervision-1.0.0.tgz 发布至底座能力目录（POST /api/admin/catalog）。

用法：python3 tools/demo-toolbox-publish.py [ORIGIN] [tgz目录]
"""
import os
import re
import sys
import urllib3
from pathlib import Path

import requests

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

ORIGIN = (sys.argv[1] if len(sys.argv) > 1 else os.environ.get("DSH_PUBLIC_ORIGIN", "https://localhost:8443")).rstrip("/")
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
        os.environ.get("DSH_ADMIN_LOGIN", "dengjl4430"),
        os.environ.get("DSH_ADMIN_PASS", "wsad8246"),
    )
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
    print("DONE")
