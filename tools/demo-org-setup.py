"""重点工作督办 2.1 内部成员归口与角色初始化（零组织树强依赖）：
- 直接通过督办内部「督办成员与归口配置表」接口（POST /api/admin/members/import）导入成员归口与角色；
- 授予邓钧霖（dengjunlin）与易剋燈（yikedeng）督办管理员（sup_admin）；
- 设置主要负责人张津铭（zhangjinming）、督办专责易剋燈（yikedeng），
  并按业务归口配置全部 10 个部门/中心三权角色（分管领导：汤卫中 / 谢禄江 / 戴诚 / 郑元兵 / 郑颖 / 宋丽萍）。

用法：python3 tools/demo-org-setup.py [ORIGIN]
"""
import os

from _demo_common import login as _isc_login, require_env_pass, resolve_origin, resolve_supervision_api

ORIGIN = resolve_origin()
UNIT_NAME = os.environ.get("DSH_DEMO_UNIT_TAG", "国网重庆信通公司")

DEPT_ROLES_BY_NAME = {
    "综合管理部": {"admin": "zhangju", "head": "moting", "leader": "tangweizhong"},
    "技术发展部": {"admin": "huluona", "head": "zhangxing", "leader": "daicheng"},
    "安全监察部": {"admin": "xiangjiaxing", "head": "zhengwei", "leader": "zhengyuanbing"},
    "党委党建部": {"admin": "liangshichen", "head": "chenfan", "leader": "zhengying"},
    "财务资产部": {"admin": "tangyu", "head": "liangtao", "leader": "songliping"},
    "调控中心": {"admin": "xuzhongyu", "head": "tianbojin", "leader": "daicheng"},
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
    API = resolve_supervision_api(ORIGIN, sa)
    rows = [
        {"username": "zhangjinming", "unit_tag": UNIT_NAME, "dept_tag": "", "roles": ["主要负责人"]},
        {"username": "dengjunlin", "unit_tag": UNIT_NAME, "dept_tag": "数字平台架构中心", "roles": ["督办管理员", "承办人"]},
        {"username": "yikedeng", "unit_tag": UNIT_NAME, "dept_tag": "综合管理部", "roles": ["督办管理员", "督办专责"]},
    ]
    for dept_name, rmap in DEPT_ROLES_BY_NAME.items():
        rows.append({"username": rmap["head"], "unit_tag": UNIT_NAME, "dept_tag": dept_name, "roles": ["部门负责人"]})
        rows.append({"username": rmap["admin"], "unit_tag": UNIT_NAME, "dept_tag": dept_name, "roles": ["部门管理员"]})
        rows.append({"username": rmap["leader"], "unit_tag": UNIT_NAME, "dept_tag": dept_name, "roles": ["分管领导"]})

    r = sa.post(f"{API}/admin/members/import", json={"rows": rows}, timeout=30)
    assert r.status_code == 200, f"members import failed: {r.status_code} {r.text}"
    print("[members/import]", r.json())

    org = sa.get(f"{API}/org", timeout=15).json()
    for dp in org.get("departments", []):
        roles = DEPT_ROLES_BY_NAME.get(dp["name"])
        if roles:
            rr = sa.put(f"{API}/admin/departments/{dp['id']}/roles", json=roles, timeout=15)
            assert rr.status_code == 200, f"roles {dp['name']}: {rr.text}"
            print(f"[roles] {dp['name']} -> {roles}")

    print("[org] zero-org-tree member & role setup DONE")
