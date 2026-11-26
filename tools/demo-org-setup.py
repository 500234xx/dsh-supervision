"""智慧督办 2.0 演示组织初始化：锚定 ISC「信通分公司 (org_xt_01)」、同步 10 个部门/中心并配置三权角色。

用法：python3 tools/demo-org-setup.py [ORIGIN]
"""
import os
import re
import sys
import urllib3

import requests

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

ORIGIN = (sys.argv[1] if len(sys.argv) > 1 else os.environ.get("DSH_PUBLIC_ORIGIN", "https://localhost:8443")).rstrip("/")
API = f"{ORIGIN}/services/supervision/api"

# 按部门名称配置部门管理员 / 部门负责人 / 分管领导（幂等）
DEPT_ROLES_BY_NAME = {
    "综合管理部": {"admin": "lim", "head": "daic", "leader": "zhangwg"},
    "技术发展部": {"admin": "liuy", "head": "liuy", "leader": "daic"},
    "安全监察部": {"admin": "zhaop", "head": "zhaop", "leader": "zhangwg"},
    "党委党建部": {"admin": "xielj", "head": "xielj", "leader": "zhangwg"},
    "财务资产部": {"admin": "chenmh", "head": "chenmh", "leader": "daic"},
    "调控中心": {"admin": "zhout", "head": "zhout", "leader": "zhangwg"},
    "数字业务服务中心": {"admin": "pengyz", "head": "pengyz", "leader": "daic"},
    "数字平台架构中心": {"admin": "wangss", "head": "wangss", "leader": "daic"},
    "数据资产运营中心": {"admin": "liumc", "head": "liumc", "leader": "daic"},
    "通信建设运维中心": {"admin": "wux", "head": "wux", "leader": "zhangwg"},
}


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
    r = s.get(f"{ORIGIN}/services/supervision/oauth_login", timeout=30, allow_redirects=True)
    assert r.status_code == 200, f"OAuth 回跳失败: {r.status_code}"
    return s


if __name__ == "__main__":
    sa = login(
        os.environ.get("DSH_ADMIN_LOGIN", "dengjl4430"),
        os.environ.get("DSH_ADMIN_PASS", "wsad8246"),
    )
    tree = sa.get(f"{API}/admin/org/scope", timeout=20).json().get("orgs", [])
    xt = next(
        (o for o in tree if "信息通信分公司" in (o.get("bizorg_name") or "") or o.get("bizorg_id") == "o1"),
        None,
    )
    target_org_id = os.environ.get("DSH_SCOPE_ORG_ID") or (xt["bizorg_id"] if xt else "o1")
    r = sa.put(f"{API}/admin/org/scope", json={
        "scope_org_id": target_org_id,
        "sync": True,
        "disable_outside": True,
    }, timeout=30)
    assert r.status_code == 200, f"scope sync failed: {r.status_code} {r.text}"
    print("[scope]", r.json().get("scope"), r.json().get("sync"))

    org = sa.get(f"{API}/org", timeout=15).json()
    for dp in org.get("departments", []):
        roles = DEPT_ROLES_BY_NAME.get(dp["name"])
        if roles:
            rr = sa.put(f"{API}/admin/departments/{dp['id']}/roles", json=roles, timeout=15)
            assert rr.status_code == 200, f"roles {dp['name']}: {rr.text}"
            print(f"[roles] {dp['name']} -> {roles}")

    r = sa.put(f"{API}/admin/org/principal", json={"username": "zhangwg"}, timeout=15)
    assert r.status_code == 200, r.text
    r = sa.put(f"{API}/admin/org/inspectors", json={"usernames": ["lim"]}, timeout=15)
    assert r.status_code == 200, r.text
    print("[org] principal=zhangwg, inspectors=['lim'] DONE")
