"""演示栈组织配置：建 8 部门、13 人分部门、部门三角色、主要负责人
与督办专责。ISC 名录经 mock-isc 启动推送只落 isc_* 原始表；平台
`departments`/`dept_roles` 是管理员手工投影（管理视图或本脚本）——
fresh 栈必须跑一遍，否则督办四视角拿不到任何身份。

用法：uv run --with requests python tools/demo-org-setup.py [ORIGIN]
ORIGIN 缺省为试用笔记本的 funnel 地址；管理员 admin/wsad8246。
幂等性：fresh 库按序建并校验 id；重跑撞 409 会响亮报错（防静默错位）。
"""
import re
import sys

import requests

ORIGIN = (sys.argv[1] if len(sys.argv) > 1
          else "https://djl-lenovo-xiaoxinair-15itl-2021.tailc74bfe.ts.net:8443")
API = f"{ORIGIN}/services/supervision/api/admin"

# departments 快照（id 顺序即创建顺序，种子脚本按 id 引用部门）
DEPTS = ["办公室", "信息运维班", "发展策划部", "财务资产部",
         "人力资源部", "安全监察部", "信息通信分公司", "调度自动化班"]
USER_DEPT = {"lim": 1, "zhangwg": 1, "huy": 2, "zhengj": 2, "liuy": 3,
             "maj": 3, "chenmh": 4, "xuf": 4, "wangyy": 5, "zhaop": 6,
             "sunl": 7, "wux": 8, "zhout": 8}
# dept_roles 快照（平台表：每部门 admin/head/leader 三行折成一组 PUT）
DEPT_ROLES = {
    1: {"admin": "lim", "head": "zhangwg", "leader": "sunl"},
    2: {"admin": "zhengj", "head": "zhengj", "leader": "sunl"},
    3: {"admin": "maj", "head": "liuy", "leader": "sunl"},
    4: {"admin": "xuf", "head": "chenmh", "leader": "sunl"},
    5: {"admin": "wangyy", "head": "wangyy", "leader": "sunl"},
    6: {"admin": "zhaop", "head": "zhaop", "leader": "sunl"},
    7: {"admin": "sunl", "head": "sunl"},
    8: {"admin": "zhout", "head": "zhout", "leader": "sunl"},
}


def login(username, password):
    """ISC 登录 → 平台 OAuth 会话 cookie（与业务 API 同源可用）。"""
    s = requests.Session()
    # 宿主 shell 常带 HTTP_PROXY 会劫持本机请求
    s.trust_env = False
    r = s.get(f"{ORIGIN}/hub/login", timeout=30)
    assert "isc_sso/oauth2.0/authorize" in r.url, r.url
    hidden = dict(re.findall(
        r'<input type="hidden" name="([^"]+)" value="([^"]*)"', r.text))
    r = s.post(r.url, data={
        "login_name": username, "password": password, **hidden,
    }, timeout=30, allow_redirects=True)
    assert "账号或口令错误" not in r.text and "已停用" not in r.text, \
        f"ISC 登录失败: {username}"
    r = s.get(f"{ORIGIN}/services/platform/oauth_login",
              timeout=30, allow_redirects=True)
    assert r.status_code == 200, f"OAuth 回跳失败: {r.status_code} {r.url}"
    return s


sa = login("admin", "wsad8246")

# ① 部门：fresh 库按序建（重跑撞 409 会响亮报错，不静默错位）
for i, name in enumerate(DEPTS, start=1):
    r = sa.post(f"{API}/departments", json={"name": name}, timeout=15)
    assert r.status_code == 201, f"建部门 {name}: {r.status_code} {r.text}"
    did = r.json()["id"]
    assert did == i, f"部门 id 错位: {name} 期望 {i} 实得 {did}"
    print(f"[dept] #{did} {name}")

# ② 分部门（13 人）
for u, d in USER_DEPT.items():
    r = sa.put(f"{API}/users/{u}/department", json={"dept_id": d},
               timeout=15)
    assert r.status_code == 200, f"分部门 {u}: {r.status_code} {r.text}"
print("[users] 13 人分部门完成")

# ③ 部门三角色（8 组 PUT，各自全量覆盖）
for d, roles in DEPT_ROLES.items():
    r = sa.put(f"{API}/departments/{d}/roles", json=roles, timeout=15)
    assert r.status_code == 200, f"三角色 dept{d}: {r.status_code} {r.text}"
print("[roles] 8 部门三角色完成")

# ④ 主要负责人 + 督办专责
r = sa.put(f"{API}/org/principal", json={"username": "sunl"}, timeout=15)
assert r.status_code == 200, f"principal: {r.status_code} {r.text}"
r = sa.put(f"{API}/org/inspectors", json={"usernames": ["zhangwg"]},
           timeout=15)
assert r.status_code == 200, f"inspectors: {r.status_code} {r.text}"
print("[org] principal=sunl inspectors=[zhangwg] 完成")
