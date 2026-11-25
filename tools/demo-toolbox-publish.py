"""演示栈三件套上架：把督办插件/技能/MCP 三个 tgz 经运营台
「工具箱货源」端点发进内网源（POST /services/platform/api/admin/toolbox，
tgz 原体进 body）。上架=只进目录（docs/adr/0001）：发现页可见、可被
安装，不装载任何人——装载靠用户安装声明（见 demo-declare.py）。

用法：uv run --with requests python tools/demo-toolbox-publish.py \
       [ORIGIN] [tgz目录]
tgz 缺省取脚本同目录的 toolbox/；按三个包名各取最新版本
（dsh-web-supervision-* / sup-doc-import-* / sup-mcp-*.tgz）。
打包：cd plugin/dsh-web-supervision && npm pack（技能在 skills/ 子目录
同法）。同版本重传会被端点明确拒绝（409 人话）——改版本号。
"""
import os
import re
import sys
from pathlib import Path

import requests

ORIGIN = (sys.argv[1] if len(sys.argv) > 1
          else "https://djl-lenovo-xiaoxinair-15itl-2021.tailc74bfe.ts.net:8443")
TGZ_DIR = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).parent / "toolbox"
PATTERNS = [
    "dsh-web-supervision-*.tgz",
    "sup-doc-import-*.tgz",
    "sup-mcp-*.tgz",
]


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
    assert "账号或口令错误" not in r.text, "ISC 登录失败"
    r = s.get(f"{ORIGIN}/services/platform/oauth_login",
              timeout=30, allow_redirects=True)
    assert r.status_code == 200, f"OAuth 回跳失败: {r.status_code}"
    return s


def latest(pattern):
    """同一包名取最新版本（按 mtime）；一个都没有时列出目录内容报人话。"""
    files = sorted(TGZ_DIR.glob(pattern),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    if files:
        return files[0]
    have = ", ".join(p.name for p in sorted(TGZ_DIR.glob("*.tgz"))) or "（空）"
    raise SystemExit(f"缺 tgz: {TGZ_DIR / pattern}；目录现有: {have}")


sa = login(
    os.environ.get("DSH_ADMIN_LOGIN", "dengjl4430"),
    os.environ.get("DSH_ADMIN_PASS", "wsad8246"),
)
for pattern in PATTERNS:
    path = latest(pattern)
    r = sa.post(f"{ORIGIN}/services/platform/api/admin/toolbox",
                data=path.read_bytes(),
                headers={"Content-Type": "application/octet-stream"},
                timeout=60)
    print(path.name, r.status_code, r.text[:120])
    assert r.status_code == 200, f"上架失败: {r.text[:200]}"
print("DONE")
