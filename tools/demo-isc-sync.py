"""模拟 ISC 名录一键热同步脚本：合并保留原有联调账号与国网重庆信通公司新版通讯录代表账号（冲突项以新版为准），
通过 mock-isc 标准管理接口（/admin/org/save、/admin/user/save、/admin/user/toggle）幂等同步组织与人员，
并自动触发 SOAP syncOrg / syncUser 推送至 DSH 平台底座，零重启生效（兼容本机 :9100 与远端 https://isc.500234.cn）。

用法：
  DSH_MOCK_ISC_ADMIN_KEY=<密钥> DSH_DEMO_PASS=<口令> python3 tools/demo-isc-sync.py [ISC_ORIGIN]
"""
import os
import re
import sys

import requests

from _demo_common import DEMO_ISC_ORGS, DEMO_ISC_USERS, require_env_pass


def main() -> None:
    default_pw = require_env_pass("DSH_DEMO_PASS")
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    isc_origin = (args[0] if args else os.environ.get("DSH_ISC_PUBLIC_BASE", "http://127.0.0.1:9100")).rstrip("/")
    admin_key = (
        os.environ.get("DSH_MOCK_ISC_ADMIN_KEY", "").strip()
        or os.environ.get("DSH_PLATFORM_API_TOKEN", "").strip()
    )
    if not admin_key:
        raise SystemExit("缺少管理密钥：请通过环境变量 DSH_MOCK_ISC_ADMIN_KEY（或 DSH_PLATFORM_API_TOKEN）传入")

    s = requests.Session()
    s.trust_env = False
    s.verify = False
    hdrs = {"X-Admin-Key": admin_key}

    r_adm = s.get(f"{isc_origin}/admin", headers=hdrs, timeout=20)
    assert r_adm.status_code == 200, f"访问 {isc_origin}/admin 失败 ({r_adm.status_code}): {r_adm.text[:200]}"

    for org in DEMO_ISC_ORGS:
        r = s.post(f"{isc_origin}/admin/org/save", data=org, headers=hdrs, allow_redirects=False, timeout=20)
        assert r.status_code in (200, 303), f"保存组织 {org['bizorg_name']} 失败: {r.status_code}"
        print(f"[org] synced {org['bizorg_id']} -> {org['bizorg_name']}")

    for u in DEMO_ISC_USERS:
        payload = {**u, "password": default_pw}
        r = s.post(f"{isc_origin}/admin/user/save", data=payload, headers=hdrs, allow_redirects=False, timeout=20)
        assert r.status_code in (200, 303), f"保存用户 {u['login_name']} 失败: {r.status_code}"
        print(f"[user] synced {u['login_name']:<15} {u['real_name']} ({u['position_name']})")

    # 确保所有合并名录用户均处于启用状态（若历史环境曾停用某账号则自动恢复）
    page = s.get(f"{isc_origin}/admin", headers=hdrs, timeout=20).text
    for m in re.finditer(
        r'<form[^>]+action="/admin/user/toggle"[^>]*>\s*<input[^>]+name="login_name"[^>]+value="([^"]+)"[^>]*>\s*<button[^>]*>启用</button>',
        page,
    ):
        disabled_login = m.group(1)
        s.post(f"{isc_origin}/admin/user/toggle", data={"login_name": disabled_login}, headers=hdrs, allow_redirects=False, timeout=15)
        print(f"[reenable] enabled {disabled_login}")

    hz = s.get(f"{isc_origin}/healthz", timeout=15).json()
    print(f"ISC SYNC DONE -> {isc_origin} healthz={hz}")


if __name__ == "__main__":
    main()
