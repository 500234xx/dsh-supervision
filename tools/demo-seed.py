"""智慧督办 2.0 演示业务数据种子：真实走完 1.1 交办 → 1.2 三步承接审批(含同人后置合并) → 2.1 定时拨期与填报。

用法：python3 tools/demo-seed.py [ORIGIN]
"""
import datetime
import os
import re
import sys
import urllib3

import requests

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

ORIGIN = (sys.argv[1] if len(sys.argv) > 1 else os.environ.get("DSH_PUBLIC_ORIGIN", "https://localhost:8443")).rstrip("/")
SUP = f"{ORIGIN}/services/supervision/api/supervision"
PW = os.environ.get("DSH_DEMO_PASS", "Demo@2026")
TODAY = datetime.date.today()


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
    s_insp = login("lim", PW)       # 督办专责
    s_prin = login("zhangwg", PW)   # 主要负责人 / 下达领导
    s_liuy = login("liuy", PW)      # 技术发展部负责人
    s_maj = login("maj", PW)        # 技术发展部执行人
    s_daic = login("daic", PW)      # 分管领导
    s_wux = login("wux", PW)        # 通信建设运维中心负责人
    s_huy = login("huy", PW)        # 通信建设运维中心执行人

    cats = {c["name"]: c["id"] for c in s_insp.get(f"{SUP}/categories", timeout=15).json()["categories"]}
    depts = {d["name"]: d["id"] for d in s_insp.get(f"{SUP}/depts", timeout=15).json()["departments"]}

    existing = {t["title"]: t for t in s_insp.get(f"{SUP}/tasks", timeout=15).json()["tasks"]}
    title1 = "完成信通人工智能平台底座智能督办2.0双节点灰度上线与验收"
    if title1 not in existing:
        r = s_insp.post(f"{SUP}/tasks", json={
            "category_id": cats["周月会部署任务"],
            "l1_cat": "数智赋能",
            "l2_cat": "人工智能",
            "l3_cat": "场景建设",
            "assign_date": TODAY.isoformat(),
            "title": title1,
            "resp_dept_ids": [depts["技术发展部"]],
            "coop_dept_ids": [depts["通信建设运维中心"]],
            "issue_leaders": ["zhangwg"],
            "included": True,
        }, timeout=15)
        assert r.status_code == 200, r.text
        t1_id = r.json()["id"]
        t1_code = r.json()["code"]
        print(f"[1.1 created] {t1_code} #{t1_id}")

        # 1.2 Step 1: 主办与协办分别指派执行人
        s_liuy.post(f"{SUP}/tasks/{t1_id}/branches/{depts['技术发展部']}/assign", json={
            "executor": "maj",
        }, timeout=15).raise_for_status()
        s_wux.post(f"{SUP}/tasks/{t1_id}/branches/{depts['通信建设运维中心']}/assign", json={
            "executor": "huy",
        }, timeout=15).raise_for_status()

        # 1.2 Step 2: 主办与协办执行人分别拟定标准、时限、频率
        ddl = (TODAY + datetime.timedelta(days=14)).isoformat()
        s_maj.post(f"{SUP}/tasks/{t1_id}/branches/{depts['技术发展部']}/plan", json={
            "standard": "完成全部五类台账闭环与驾驶舱压测，平均响应<200ms",
            "deadline": ddl,
            "freq": "weekly",
        }, timeout=15).raise_for_status()
        s_huy.post(f"{SUP}/tasks/{t1_id}/branches/{depts['通信建设运维中心']}/plan", json={
            "standard": "完成双机内网专线与负载均衡策略联调",
            "deadline": ddl,
            "freq": "weekly",
        }, timeout=15).raise_for_status()

        # 1.2 Step 3: 支线审核 -> 汇总终审 (zhangwg 同人后置合并一次拍板生效!)
        for sess in (s_liuy, s_daic, s_wux, s_prin):
            det = sess.get(f"{SUP}/tasks/{t1_id}", timeout=15).json()
            me_u = sess.get(f"{SUP}/me", timeout=15).json()["username"]
            for st in det["accept_steps"]:
                if st["status"] == "active" and st["approver"] == me_u:
                    sess.post(f"{SUP}/steps/{st['id']}", json={"action": "approve"}, timeout=15).raise_for_status()

        det_final = s_insp.get(f"{SUP}/tasks/{t1_id}", timeout=15).json()
        assert det_final["stage"] == "active", det_final
        print(f"[1.2 activated] {t1_code} -> active")

    # 触发本周一定时推送钩子（若开启 DSH_SUPERVISION_TEST_HOOKS）
    mon = TODAY - datetime.timedelta(days=TODAY.weekday())
    sa = login(os.environ.get("DSH_ADMIN_LOGIN", "dengjl4430"), os.environ.get("DSH_ADMIN_PASS", "wsad8246"))
    rc = sa.post(f"{SUP}/_cycle", json={"date": mon.isoformat()}, timeout=15)
    if rc.status_code == 200:
        print("[2.1 _cycle]", rc.json())
    print("SEED DONE")
