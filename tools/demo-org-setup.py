"""智慧督办 2.0 真实通讯录组织与角色初始化：
- 锚定 ISC「信息通信分公司 (o1)」（自动隔离非信通人员如 waibuce / zhoumin）；
- 授予邓钧霖（dengjunlin）与易剋燈（yikedeng）督办场景管理员（sup_admin）；
- 设置主要负责人张津铭（zhangjinming）、督办专责易剋燈（yikedeng），
  并按真实通讯录配置全部 10 个部门/中心三权角色（重点覆盖数据资产运营中心与数字平台架构中心，分管领导：汤卫中 / 谢禄江 / 戴诚）。

用法：python3 tools/demo-org-setup.py [ORIGIN]
"""
import os

from _demo_common import login as _isc_login, require_env_pass, resolve_origin

ORIGIN = resolve_origin()
API = f"{ORIGIN}/services/supervision/api"

DEPT_ROLES_BY_NAME = {
    "综合管理部": {"admin": "zhangju", "head": "moting", "leader": "tangweizhong"},
    "技术发展部": {"admin": "huluona", "head": "zhangxing", "leader": "daicheng"},
    "安全监察部": {"admin": "xiangjiaxing", "head": "zhengwei", "leader": "zhengyuanbing"},
    "党委党建部": {"admin": "liangshichen", "head": "chenfan", "leader": "zhengying"},
    "财务资产部": {"admin": "tangyu", "head": "liangtao", "leader": "songliping"},
    "调控中心": {"admin": "xuzhongyu", "head": "tianbojin", "leader": "daicheng"},
    "调度控制（网安）中心": {"admin": "xuzhongyu", "head": "tianbojin", "leader": "daicheng"},
    "数字业务服务中心": {"admin": "wangwenjuan", "head": "zhuoling", "leader": "xielujiang"},
    "数字平台架构中心": {"admin": "wulinxia", "head": "wangjizhe", "leader": "xielujiang"},
    "数据资产运营中心": {"admin": "zhuyunyou", "head": "duanli", "leader": "xielujiang"},
    "通信建设运维中心": {"admin": "chenke", "head": "zhangdao", "leader": "zhengyuanbing"},
}


if __name__ == "__main__":
    sa = _isc_login(
        ORIGIN,
        os.environ.get("DSH_ADMIN_LOGIN", "dengjunlin"),
        require_env_pass("DSH_ADMIN_PASS", "DSH_DEMO_PASS"),
        service="supervision",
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

    r = sa.put(f"{API}/admin/org/principal", json={"username": "zhangjinming"}, timeout=15)
    assert r.status_code == 200, r.text
    r = sa.put(f"{API}/admin/org/inspectors", json={"usernames": ["yikedeng"]}, timeout=15)
    assert r.status_code == 200, r.text
    r = sa.put(f"{API}/admin/org/admins", json={"usernames": ["dengjunlin", "yikedeng"]}, timeout=15)
    assert r.status_code == 200, r.text
    print("[org] principal=zhangjinming, inspectors=['yikedeng'], sup_admins=['dengjunlin','yikedeng'] DONE")
