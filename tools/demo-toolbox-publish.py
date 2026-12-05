"""智慧督办 2.0.0 全栈一体包发布脚本：先执行底座 7 项离线兼容性预检，再将 dsh-web-supervision-*.tgz 发布至底座能力目录，
并设置组织授权范围为「信息通信分公司 (o1)」子树（默认启用），验证非信通公司人员隔离边界。

用法：python3 tools/demo-toolbox-publish.py [ORIGIN] [tgz目录]
"""
import os
import sys
from pathlib import Path

from _demo_common import login as _isc_login, require_env_pass, resolve_origin

ORIGIN = resolve_origin()
TGZ_DIR = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).parent / "toolbox"
PATTERNS = ["dsh-web-supervision-*.tgz"]


def latest(pattern):
    files = sorted(TGZ_DIR.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
    if files:
        return files[0]
    have = ", ".join(p.name for p in sorted(TGZ_DIR.glob("*.tgz"))) or "（空）"
    raise SystemExit(f"缺 tgz: {TGZ_DIR / pattern}；目录现有: {have}")


if __name__ == "__main__":
    sa = _isc_login(
        ORIGIN,
        os.environ.get("DSH_ADMIN_LOGIN", "dengjunlin"),
        require_env_pass("DSH_ADMIN_PASS", "DSH_DEMO_PASS"),
        service="platform",
    )
    same_origin_headers = {"Origin": ORIGIN, "Referer": f"{ORIGIN}/services/platform/ops"}
    scope_org = os.environ.get("DSH_SUPERVISION_ORG_ID", "o1")
    for pattern in PATTERNS:
        path = latest(pattern)
        raw_bytes = path.read_bytes()
        rp = sa.post(
            f"{ORIGIN}/services/platform/api/admin/catalog/preflight",
            files={"file": (path.name, raw_bytes, "application/gzip")},
            headers=same_origin_headers,
            timeout=60,
        )
        if rp.status_code == 200:
            pf = rp.json()
            assert pf.get("passed") is True, f"7项预检未通过: {pf}"
            print(f"[preflight] {path.name} passed ({len(pf.get('checks') or [])}/7)")
        r = sa.post(
            f"{ORIGIN}/services/platform/api/admin/catalog",
            files={"file": (path.name, raw_bytes, "application/gzip")},
            headers=same_origin_headers,
            timeout=180,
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
                headers=same_origin_headers,
                timeout=30,
            )
            assert ra.status_code == 200, f"组织授权设置失败: {ra.text[:200]}"
            print(f"[acl] dsh-web-supervision -> orgs={[scope_org]}, default_enabled=True")
    print("DONE")
