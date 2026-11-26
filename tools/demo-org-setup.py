"""智慧督办 2.0 真实试用组织初始化：
- 锚定 ISC「信息通信分公司 (o1)」（自动隔离非信通人员如 chengxiao）；
- 授予邓钧霖（dengjunlin）与易剋㔁（yikedeng）督办场景管理员（sup_admin）；
- 设置主要负责人何迎春（heyingchun）、督办专责易剋㔁（yikedeng），并配置全部部门三权角色（分管领导：何闯 / 黄正杰）。

用法：python3 tools/demo-org-setup.py [ORIGIN]
"""
import os
import re
import sys
import urllib3

import requests

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

ORIGIN = (sys.argv[1] if len(sys.argv) > 1 else os.environ.get("DSH_PUBLIC_ORIGIN", "https://dsh.500234.cn")).rstrip("/")
API = f"{ORIGIN}/services/supervision/api"

DEPT_ROLES_BY_NAME = {
    "综合管理部": {"admin": "yikedeng", "head": "yikedeng", "leader": "hechuang"},
    "技术发展部": {"admin": "lidehui", "head": "lidehui", "leader": "hechuang"},
    "安全监察部": {"admin": "chenyu", "head": "chenyu", "leader": "huangzhengjie"},
    "党委党建部": {"admin": "yikedeng", "head": "yikedeng", "leader": "heyingchun"},
    "财务资产部": {"admin": "yikedeng", "head": "yikedeng", "leader": "huangzhengjie"},
    "调控中心": {"admin": "liyou", "head": "liyou", "leader": "huangzhengjie"},
    "数字业务服务中心": {"admin": "shenzhenghua", "head": "shenzhenghua", "leader": "hechuang"},
    "数字平台架构中心": {"admin": "shenzhenghua", "head": "shenzhenghua", "leader": "hechuang"},
    "数据资产运营中心": {"admin": "lidehui", "head": "lidehui", "leader": "hechuang"},
    "通信建设运维中心": {"admin": "liyou", "head": "liyou", "leader": "huangzhengjie"},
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
        os.environ.get("DSH_ADMIN_LOGIN", "dengjunlin"),
        os.environ.get("DSH_ADMIN_PASS", "Cqep.1234"),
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

    r = sa.put(f"{API}/admin/org/principal", json={"username": "heyingchun"}, timeout=15)
    assert r.status_code == 200, r.text
    r = sa.put(f"{API}/admin/org/inspectors", json={"usernames": ["yikedeng"]}, timeout=15)
    assert r.status_code == 200, r.text
    r = sa.put(f"{API}/admin/org/admins", json={"usernames": ["dengjunlin", "yikedeng"]}, timeout=15)
    assert r.status_code == 200, r.text
    print("[org] principal=heyingchun, inspectors=['yikedeng'], sup_admins=['dengjunlin','yikedeng'] DONE")
