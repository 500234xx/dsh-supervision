"""演示栈业务数据种子：按真实组织走完整链路造四视角走查数据。

全程真实 API 会话（登录表单 → 平台 OAuth → 督办接口）：
zhangwg(专责) 建任务 → 部门管理员落实 → sunl 审批生效 →
周期已拨（调度器启动补跑/每日 00:05）→ wux 提交一期 → 产生 zhout
的待审批。幂等：任务按标题复用、周期唯一约束防重，可反复重跑。

用法：uv run --with requests python tools/demo-seed.py [ORIGIN]
前置：tools/demo-org-setup.py 已跑（组织/角色就位）；supervision
容器在任务建好后重启过一次或跨过 00:05（启动补跑拨期）。
"""
import datetime
import re
import sys

import requests

ORIGIN = (sys.argv[1] if len(sys.argv) > 1
          else "https://djl-lenovo-xiaoxinair-15itl-2021.tailc74bfe.ts.net:8443")
SUP = f"{ORIGIN}/services/supervision/api/supervision"
PW = "Demo@2026"
TODAY = datetime.date.today()


def _get(s, url, tries=5):
    """GET 带 502/503/504 重试（CHP 在容器 churn 下偶发抖动）。"""
    for i in range(tries):
        r = s.get(url, timeout=30)
        if r.status_code not in (502, 503, 504):
            return r
    return r


def login(username, password):
    s = requests.Session()
    s.trust_env = False
    r = _get(s, f"{ORIGIN}/hub/login")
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


def detail(s, tid):
    r = s.get(f"{SUP}/tasks/{tid}", timeout=15)
    r.raise_for_status()
    return r.json()


def approve_all(sunl, tid):
    """落实审批链上轮到 sunl 的步骤全部通过（同人合并时是一步）。"""
    d = detail(sunl, tid)
    for st in d["steps"]:
        if st["status"] != "active":
            continue
        r = sunl.post(f"{SUP}/steps/{st['id']}",
                      json={"action": "approve"}, timeout=15)
        assert r.status_code == 200, f"审批: {r.status_code} {r.text}"
    return detail(sunl, tid)["stage"]


def make_task(si, accept_s, cat, dept, title, executor, extra=None):
    # 幂等：标题已存在直接复用（脚本重跑不重复造单）
    for t in si.get(f"{SUP}/tasks", timeout=15).json()["tasks"]:
        if t["title"] == title:
            print(f"[task] 复用 #{t['id']} {t['code']} {title}")
            return t["id"]
    body = {
        "category_id": cat,
        "assign_date": TODAY.isoformat(),
        "title": title,
        "dept_id": dept,
        "issue_leader": "sunl",
        "deadline": "2026-12-31",
    }
    body.update(extra or {})
    r = si.post(f"{SUP}/tasks", json=body, timeout=15)
    assert r.status_code == 200, f"建任务: {r.status_code} {r.text}"
    code = r.json()["code"]
    tid = next(t["id"] for t in si.get(f"{SUP}/tasks", timeout=15)
               .json()["tasks"] if t["code"] == code)
    d = detail(si, tid)
    if d["stage"] != "active":
        r = accept_s.post(f"{SUP}/tasks/{tid}/accept", json={
            "executor": executor,
            "accept_criteria": "按期完成并通过部门复核",
            "deadline": "2026-12-31", "feedback_freq": "每周五",
        }, timeout=15)
        assert r.status_code == 200, f"落实: {r.status_code} {r.text}"
        stage = approve_all(sunl, tid)
        assert stage == "active", f"审批后未生效: {stage}"
    print(f"[task] {code} #{tid} {title} -> active")
    return tid


print(f"today={TODAY} weekday={TODAY.weekday()}（0=周一）")
sa = login("admin", "wsad8246")
si = login("zhangwg", PW)      # 督办专责
s8 = login("zhout", PW)        # 调度自动化班 管理员/负责人
s3 = login("maj", PW)          # 发展策划部 管理员
s2 = login("zhengj", PW)       # 信息运维班 管理员/负责人
sw = login("wux", PW)          # 执行人（调度自动化班）
sunl = login("sunl", PW)       # 主要负责人 + 全部门分管领导

# 部署验证：sup_me 身份字段
me = sunl.get(f"{SUP}/me", timeout=15).json()
print("[me.sunl]", {k: me[k] for k in
                    ("principal", "dept_leader_of", "inspector")})
assert me["principal"] and me["dept_leader_of"] == [1, 2, 3, 4, 5, 6, 8]
me = s8.get(f"{SUP}/me", timeout=15).json()
print("[me.zhout]", {k: me[k] for k in
                     ("dept_admin_of", "dept_head_of", "dept_leader_of")})
me = sw.get(f"{SUP}/me", timeout=15).json()
assert not me["principal"] and not me["dept_leader_of"] \
    and not me["dept_admin_of"], me
print("[me.wux] 纯执行人 ✓")

# 三条任务：周例会(周报) / 1388 举措(季报，审批收缩框) / 领导指示(周报)
t1 = make_task(si, s8, 1, 8, "完成调度自动化主站系统四季度巡检消缺"
               "并归档台账", "wux")
t2 = make_task(si, s3, 3, 3, "编制1388重点落地举措四季度推进台账"
               "并完成对口部门会签", "liuy")
t3 = make_task(si, s2, 6, 2, "落实数字化转型专题会批示：编制信息"
               "运维隐患整改清单", "huy")

# 拨周期：测试钩子拨本周周一；正式部署钩子关闭（404 容忍）——
# 周期由调度器启动补跑/每日 00:05 拍生成，唯一约束防重
mon = TODAY - datetime.timedelta(days=TODAY.weekday())
r = sa.post(f"{SUP}/_cycle", json={"date": mon.isoformat()}, timeout=15)
if r.status_code == 200:
    print(f"[cycle {mon.isoformat()}]", r.json())
else:
    print(f"[cycle] 测试钩子关闭({r.status_code})，依赖调度器补跑")

# wux 提交一期 → 审批链第一步轮到 zhout（部门负责人）
d = detail(sw, t1)
rep = d["current_report"]
assert rep and rep["status"] == "open", d
r = sw.post(f"{SUP}/reports/{rep['id']}/submit", json={
    "report_status": "推进中",
    "progress_note": "已完成主站系统巡检点位 36 处中的 27 处，"
                     "消除缺陷 9 项；剩余点位计划本周五前完成。",
    "progress_pct": 75,
}, timeout=15)
assert r.status_code == 200, f"提交: {r.status_code} {r.text}"
print(f"[report] #{rep['id']} wux 已提交 -> {r.json()}")

# 走查预期快照
for u, s in (("wux", sw), ("zhout", s8), ("sunl", sunl), ("zhangwg", si)):
    td = s.get(f"{SUP}/todos", timeout=15).json()["todos"]
    print(f"[todos {u}]", [(t["kind"], t["code"]) for t in td])
