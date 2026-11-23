"""演示栈三件套上架：把督办插件/技能/MCP 三个 tgz 经运营台
「工具箱货源」端点发进内网源（POST /services/platform/api/admin/toolbox，
tgz 原体进 body）。上架即全员：market_installs 落行，实例下次启动
由 dsh-web-market 宿主侧履约装齐（插件 pnpm 直装、技能解包进
skills/、MCP 注册）。

用法：uv run --with requests python tools/demo-toolbox-publish.py \
       [ORIGIN] [tgz目录]
tgz 缺省取脚本同目录的 toolbox/；三个包名固定：
dsh-web-supervision / sup-doc-import / sup-mcp。
打包：cd plugin/dsh-web-supervision && npm pack（技能与 MCP 同法
pack 各自目录）。同版本重传会被端点明确拒绝（409 人话）——改版本号。
"""
import re
import sys
from pathlib import Path

import requests

ORIGIN = (sys.argv[1] if len(sys.argv) > 1
          else "https://djl-lenovo-xiaoxinair-15itl-2021.tailc74bfe.ts.net:8443")
TGZ_DIR = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).parent / "toolbox"
FILES = [
    "dsh-web-supervision.tgz",
    "sup-doc-import.tgz",
    "sup-mcp.tgz",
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


sa = login("admin", "wsad8246")
for name in FILES:
    path = TGZ_DIR / name
    assert path.is_file(), f"缺 tgz: {path}（先在 plugin 各目录 npm pack）"
    r = sa.post(f"{ORIGIN}/services/platform/api/admin/toolbox",
                data=path.read_bytes(),
                headers={"Content-Type": "application/octet-stream"},
                timeout=60)
    print(name, r.status_code, r.text[:120])
    assert r.status_code == 200, f"上架失败: {r.text[:200]}"
print("DONE")
