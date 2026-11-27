"""智慧督办 2.0 真实名录全边界业务数据种子（100% 幂等，日常易懂办公示例版）：
使用真实 14 人试用名录（统一口令 Cqep.1234），通过真实 HTTP 接口完整构造：
- 5 大出厂预置任务类别 + 1 个自定义任务类别（含扩展字段）；
- 1 份待督办专责（yikedeng）核定「是否纳入督办」并发布的会议纪要抽取候选批次；
- 13 条覆盖全流程与全部真实办公边界条件的督办任务；
- 当月「周月报」期次（技术发展部 lidehui 与通信建设运维中心 liyou 均自动生成非空「主办 + 配合」双附表）。

用法：python3 tools/demo-seed.py [ORIGIN]
"""
import base64
import datetime
import io
import os
import re
import sys
import urllib3
from zoneinfo import ZoneInfo

import requests
from docx import Document

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

ORIGIN = (sys.argv[1] if len(sys.argv) > 1 else os.environ.get("DSH_PUBLIC_ORIGIN", "https://dsh.500234.cn")).rstrip("/")
SUP = f"{ORIGIN}/services/supervision/api/supervision"
PW = os.environ.get("DSH_DEMO_PASS", "Cqep.1234")
ADMIN_USER = os.environ.get("DSH_ADMIN_LOGIN", "dengjunlin")
ADMIN_PASS = os.environ.get("DSH_ADMIN_PASS", "Cqep.1234")
TODAY = datetime.datetime.now(ZoneInfo("Asia/Shanghai")).date()
MONDAY = TODAY - datetime.timedelta(days=TODAY.weekday())
LAST_MONDAY = MONDAY - datetime.timedelta(days=7)

LEGACY_TITLE_TO_NEW = {
    "开展技术发展部常态化科技档案数字化归档整理": "整理归档年度科技项目纸质与电子档案",
    "迅速开展冬季极端天气通信光缆防冻融特护与隐患复查": "开展冬季寒潮通信线路防冻巡检与隐患排查",
    "组织核心枢纽光传输网双路由倒换实测与应急预案修订": "组织核心机房备用通信链路切换演练与预案修订",
    "构建全域数据资产目录与信通千问知识库高质量语料底座": "梳理汇总全公司规章制度并建立共享知识库目录",
    "完成信通千问大模型分档网关压测与推理时延优化": "开展各部门智能办公助手实操培训与使用情况摸底",
    "迎峰度冬信通核心机房AI巡检联动与专线保障攻坚": "做好迎峰度冬重点机房值班巡检与应急物资储备",
    "全面建成基层班组数字减负工具箱与公文智能核验服务": "上线基层班组常用公文模板与报表自动汇总工具",
    "开展全公司办公终端弱口令清零与内网边界策略核查": "开展全公司办公电脑弱口令整改与网络安全抽查",
    "完成老旧配电通信接入网隐患台账治理与光缆纤芯普查": "完成老旧办公楼与机房消防设施隐患排查整改",
    "推进新一代应急通信指挥车卫星链路入网联调": "完成应急通信保障车设备检修与现场联调测试",
    "升级电力监控系统网络安全态势感知探针与告警联动": "升级办公内网安全监测告警系统并完善值班响应流程",
    "建成信通分公司统一身份认证与云桌面安全接入基线": "完成分公司统一账号单点登录改造与上线验收",
    "建设全域信通设备数字孪生台账与跨专业告警闭环机制": "开展年末固定资产与机房设备台账联合盘点核查",
}
NEW_TO_LEGACY = {v: k for k, v in LEGACY_TITLE_TO_NEW.items()}


def login(username: str, password: str = PW) -> requests.Session:
    s = requests.Session()
    s.trust_env = False
    s.verify = False
    r = s.get(f"{ORIGIN}/hub/login", timeout=30)
    assert "isc_sso/oauth2.0/authorize" in r.url, f"未跳转 SSO: {r.url}"
    hidden = dict(re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', r.text))
    r = s.post(
        r.url,
        data={"login_name": username, "password": password, **hidden},
        timeout=30,
        allow_redirects=True,
    )
    assert "账号或口令错误" not in r.text and "已停用" not in r.text, f"ISC 登录失败: {username}"
    r = s.get(f"{ORIGIN}/services/supervision/oauth_login", timeout=30, allow_redirects=True)
    assert r.status_code == 200, f"Supervision OAuth 回跳失败 ({username}): {r.status_code}"
    return s


def approve_all_active(sessions_by_user: dict[str, requests.Session], task_id: int, stage_key: str) -> None:
    insp = sessions_by_user["yikedeng"]
    for _ in range(16):
        det = insp.get(f"{SUP}/tasks/{task_id}", timeout=20).json()
        steps = [st for st in det.get(stage_key, []) if st["status"] == "active"]
        if not steps:
            break
        progressed = False
        for st in steps:
            approver = st["approver"]
            sess = sessions_by_user.get(approver)
            if not sess:
                sess = login(approver)
                sessions_by_user[approver] = sess
            r = sess.post(f"{SUP}/steps/{st['id']}", json={"action": "approve", "comment": "同意按计划推进"}, timeout=20)
            assert r.status_code == 200, f"approve step {st['id']} ({approver}) failed: {r.text}"
            progressed = True
        if not progressed:
            break


def build_minutes_docx_bytes() -> bytes:
    doc = Document()
    doc.add_heading("国网重庆信通公司2026年11月周月例会重点工作部署纪要", level=1)
    doc.add_paragraph(
        f"会议时间：{TODAY.isoformat()}  主持：何迎春  参会：各部门、各中心主要负责人。"
    )
    doc.add_paragraph(
        "一、由技术发展部牵头，数字平台架构中心配合，于2026年12月20日前组织开展新入职员工信息安全保密培训与准入考试。"
    )
    doc.add_paragraph(
        "二、由安全监察部负责，通信建设运维中心配合，于2026年12月15日前完成办公园区灭火器年检换药与消防通道专项检查。"
    )
    doc.add_paragraph(
        "三、由综合管理部按例做好月度办公用品领用登记与节水节电巡查（部门日常例行事务，建议不纳入公司级督办统计）。"
    )
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def make_text_attachment(filename: str, content: str) -> dict:
    return {
        "filename": filename,
        "file_name": filename,
        "mime_type": "text/plain; charset=utf-8",
        "file_data": base64.b64encode(content.encode("utf-8")).decode("ascii"),
    }


def main() -> None:
    users = [
        "heyingchun",
        "hechuang",
        "huangzhengjie",
        "yikedeng",
        "lidehui",
        "liwenxin",
        "liyou",
        "zhouhang",
        "shenzhenghua",
        "linjing",
        "chenyu",
        "wangrui",
    ]
    sess: dict[str, requests.Session] = {u: login(u, PW) for u in users}
    sess[ADMIN_USER] = login(ADMIN_USER, ADMIN_PASS)

    s_insp = sess["yikedeng"]
    s_prin = sess["heyingchun"]
    s_admin = sess[ADMIN_USER]

    s_admin.post(f"{SUP}/_seed", json={}, timeout=15)
    cats_list = s_insp.get(f"{SUP}/categories", timeout=15).json()["categories"]
    cats = {c["name"]: c["id"] for c in cats_list}

    custom_cat_name = "迎峰度冬保供专项任务"
    if custom_cat_name not in cats:
        rc = s_insp.post(
            f"{SUP}/categories",
            json={
                "name": custom_cat_name,
                "in_cockpit_chart": False,
                "config": {
                    "fields": {
                        "standard": True,
                        "progress_pct": True,
                        "dept_head": True,
                        "lead_leader": True,
                        "issue_leader": True,
                    },
                    "default_freq": "weekly",
                    "in_cockpit_chart": False,
                    "custom_fields": [
                        {
                            "key": "cf1",
                            "label": "保供风险等级",
                            "type": "select",
                            "options": ["Ⅰ级特保", "Ⅱ级重点", "Ⅲ级常态"],
                        }
                    ],
                },
            },
            timeout=15,
        )
        assert rc.status_code in (200, 201), f"创建自定义类别失败: {rc.text}"
        cats[custom_cat_name] = rc.json()["id"]
    else:
        cur_custom = next((c for c in cats_list if c["id"] == cats[custom_cat_name]), None)
        if cur_custom and cur_custom.get("in_cockpit_chart") is not False:
            s_insp.patch(
                f"{SUP}/categories/{cats[custom_cat_name]}",
                json={"in_cockpit_chart": False},
                timeout=15,
            ).raise_for_status()

    depts = {
        d["name"]: d["id"]
        for d in s_insp.get(f"{SUP}/depts", timeout=15).json()["departments"]
        if d.get("enabled", True)
    }
    for req_d in ("技术发展部", "通信建设运维中心", "数字平台架构中心", "安全监察部", "综合管理部"):
        assert req_d in depts, f"缺少启用部门 {req_d}，请先执行 demo-org-setup.py"

    # 1. 待督办专责（yikedeng）核定发布的会议纪要候选批次
    imp_filename = "2026年11月信通公司周月例会重点工作部署纪要.docx"
    imp_list = s_insp.get(f"{SUP}/imports", timeout=15).json().get("imports", [])
    cands_payload = [
        {
            "title": "组织开展新入职员工信息安全保密培训与准入考试",
            "l1_name": "安全生产",
            "l2_name": "安全管理",
            "l3_name": "",
            "dept_names": ["技术发展部"],
            "assist_names": ["数字平台架构中心"],
            "assign_date": TODAY.isoformat(),
            "deadline": "2026-12-20",
            "included": True,
            "remark": "例会第一项重点工作",
        },
        {
            "title": "完成办公园区灭火器年检换药与消防通道专项检查",
            "l1_name": "安全生产",
            "l2_name": "安全管理",
            "l3_name": "",
            "dept_names": ["安全监察部"],
            "assist_names": ["通信建设运维中心"],
            "assign_date": TODAY.isoformat(),
            "deadline": "2026-12-15",
            "included": True,
            "remark": "例会第二项冬季安全检查",
        },
        {
            "title": "做好月度办公用品领用登记与节水节电日常巡查",
            "l1_name": "企业治理",
            "l2_name": "综合行政",
            "l3_name": "",
            "dept_names": ["综合管理部"],
            "assist_names": [],
            "assign_date": TODAY.isoformat(),
            "deadline": "",
            "included": False,
            "remark": "日常行政例行工作，建议取消纳入公司级督办",
        },
    ]
    existing_imp = next((x for x in imp_list if x["filename"] == imp_filename and x["status"] in ("pending", "candidates")), None)
    if not existing_imp:
        ri = s_insp.post(
            f"{SUP}/imports",
            data={"category_id": str(cats["周月会部署任务"])},
            files={
                "file": (
                    imp_filename,
                    build_minutes_docx_bytes(),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            timeout=30,
        )
        assert ri.status_code == 201, f"上传待核对纪要失败: {ri.text}"
        imp_id = ri.json()["id"]
    else:
        imp_id = existing_imp["id"]
    s_insp.post(f"{SUP}/imports/{imp_id}", json={"candidates": cands_payload}, timeout=15).raise_for_status()

    raw_existing = s_insp.get(f"{SUP}/tasks", timeout=20).json()["tasks"]
    existing = {t["title"]: t for t in raw_existing}
    existing_by_clean = {}
    for t in raw_existing:
        clean_t = re.sub(r"^【[^】]+】\s*", "", t["title"]).strip()
        if clean_t not in existing_by_clean:
            existing_by_clean[clean_t] = t

    def ensure_task(title: str, payload: dict) -> tuple[int, str, bool]:
        if title in existing:
            t = existing[title]
            if payload.get("remark") and t.get("remark") != payload["remark"]:
                s_insp.patch(f"{SUP}/tasks/{t['id']}", json={"remark": payload["remark"]}, timeout=15)
            return t["id"], t["code"], False
        legacy_t = NEW_TO_LEGACY.get(title)
        cand_existing = (existing.get(legacy_t) if legacy_t else None) or existing_by_clean.get(title) or (existing_by_clean.get(legacy_t) if legacy_t else None)
        if cand_existing:
            t = cand_existing
            s_insp.patch(
                f"{SUP}/tasks/{t['id']}",
                json={
                    "title": title,
                    "l1_cat": payload.get("l1_cat", t.get("l1_name") or ""),
                    "l2_cat": payload.get("l2_cat", t.get("l2_name") or ""),
                    "l3_cat": payload.get("l3_cat", t.get("l3_name") or ""),
                    "remark": payload.get("remark", t.get("remark") or ""),
                },
                timeout=15,
            ).raise_for_status()
            print(f"[migrated-title] {t['code']} #{t['id']} -> {title}")
            return t["id"], t["code"], False
        r = s_insp.post(f"{SUP}/tasks", json={"title": title, **payload}, timeout=20)
        assert r.status_code == 200, f"create task '{title}' failed: {r.text}"
        b = r.json()
        print(f"[created] {b['code']} #{b['id']} {title}")
        return b["id"], b["code"], True

    # ---------------- Task 1: 部门日常事项（未纳入公司督办，仅进部门月报） ----------------
    t1_id, t1_code, t1_new = ensure_task(
        "整理归档年度科技项目纸质与电子档案",
        {
            "category_id": cats["月度目标任务"],
            "l1_cat": "企业治理",
            "l2_cat": "综合行政",
            "l3_cat": "档案整理",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["技术发展部"]],
            "included": False,
            "remark": "部门内部日常事项：不计入公司驾驶舱督办总数，但自动归入本部门月报附表",
        },
    )
    if t1_new:
        sess["lidehui"].post(f"{SUP}/tasks/{t1_id}/branches/{depts['技术发展部']}/assign", json={"executor": "liwenxin"}, timeout=15).raise_for_status()
        sess["liwenxin"].post(
            f"{SUP}/tasks/{t1_id}/branches/{depts['技术发展部']}/plan",
            json={"standard": "完成年度全部立项批复及验收材料的目录核对与装盒归档", "deadline": (TODAY + datetime.timedelta(days=20)).isoformat(), "freq": "monthly"},
            timeout=15,
        ).raise_for_status()
        approve_all_active(sess, t1_id, "accept_steps")

    # ---------------- Task 2: 待部门主任指派经办人（领导指示批示任务） ----------------
    ensure_task(
        "开展冬季寒潮通信线路防冻巡检与隐患排查",
        {
            "category_id": cats["领导指示批示任务"],
            "l1_cat": "电力保供",
            "l2_cat": "通信运维",
            "l3_cat": "防冻巡检",
            "assign_date": TODAY.isoformat(),
            "resp_dept_ids": [depts["技术发展部"]],
            "coop_dept_ids": [depts["通信建设运维中心"]],
            "included": True,
            "remark": "新下发待指派：请部门负责人（李德辉 / 李由）指派本部门具体经办人",
        },
    )

    # ---------------- Task 3: 待一线经办人制定工作计划（含跨部门监管主任） ----------------
    t3_id, _, t3_new = ensure_task(
        "组织核心机房备用通信链路切换演练与预案修订",
        {
            "category_id": cats["周月会部署任务"],
            "l1_cat": "电力保供",
            "l2_cat": "应急演练",
            "l3_cat": "备用切换",
            "assign_date": TODAY.isoformat(),
            "resp_dept_ids": [depts["技术发展部"]],
            "coop_dept_ids": [depts["通信建设运维中心"]],
            "issue_leaders": ["heyingchun"],
            "included": True,
            "remark": "待制定方案：请经办人（李文鑫 / 周航）填写完成标准、计划时限与反馈频率，含监管主任沈正华前置把关",
        },
    )
    if t3_new:
        sess["lidehui"].post(f"{SUP}/tasks/{t3_id}/branches/{depts['技术发展部']}/assign", json={"executor": "liwenxin", "supervisor_head": "shenzhenghua"}, timeout=15).raise_for_status()
        sess["liyou"].post(f"{SUP}/tasks/{t3_id}/branches/{depts['通信建设运维中心']}/assign", json={"executor": "zhouhang"}, timeout=15).raise_for_status()

    # ---------------- Task 4: 待主要领导终审拍板（同一位领导免重复审批） ----------------
    t4_id, _, t4_new = ensure_task(
        "梳理汇总全公司规章制度并建立共享知识库目录",
        {
            "category_id": cats["年度目标任务"],
            "l1_cat": "数智赋能",
            "l2_cat": "数据治理",
            "l3_cat": "制度整理",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_branches": [{"dept_id": depts["数字平台架构中心"], "lead_leaders": ["hechuang", "heyingchun"]}],
            "coop_branches": [{"dept_id": depts["技术发展部"], "lead_leaders": ["hechuang"]}],
            "issue_leaders": ["heyingchun"],
            "included": True,
            "remark": "待领导终审：何迎春同时在部门审批链与全单终审位，前序自动合并跳过，最后仅需审批一次",
        },
    )
    if t4_new:
        sess["shenzhenghua"].post(f"{SUP}/tasks/{t4_id}/branches/{depts['数字平台架构中心']}/assign", json={"executor": "linjing"}, timeout=15).raise_for_status()
        sess["lidehui"].post(f"{SUP}/tasks/{t4_id}/branches/{depts['技术发展部']}/assign", json={"executor": "liwenxin"}, timeout=15).raise_for_status()
        ddl4 = (TODAY + datetime.timedelta(days=28)).isoformat()
        sess["linjing"].post(f"{SUP}/tasks/{t4_id}/branches/{depts['数字平台架构中心']}/plan", json={"standard": "梳理汇总不少于120份现行规章制度并按部门建立清晰分类目录", "deadline": ddl4, "freq": "monthly"}, timeout=15).raise_for_status()
        sess["liwenxin"].post(f"{SUP}/tasks/{t4_id}/branches/{depts['技术发展部']}/plan", json={"standard": "核对科技与项目管理类制度废改立清单并移交最新正本", "deadline": ddl4, "freq": "monthly"}, timeout=15).raise_for_status()
        for actor_u in ("shenzhenghua", "lidehui", "hechuang"):
            det4 = sess[actor_u].get(f"{SUP}/tasks/{t4_id}", timeout=15).json()
            for st in det4["accept_steps"]:
                if st["status"] == "active" and st["approver"] == actor_u and st["dept_id"] is not None:
                    sess[actor_u].post(f"{SUP}/steps/{st['id']}", json={"action": "approve"}, timeout=15).raise_for_status()

    # ---------------- Task 6: 配合部门已先干完免催报（自定义保供类别） ----------------
    t6_id, t6_code, t6_new = ensure_task(
        "做好迎峰度冬重点机房值班巡检与应急物资储备",
        {
            "category_id": cats[custom_cat_name],
            "l1_cat": "电力保供",
            "l2_cat": "迎峰度冬",
            "l3_cat": "机房巡检",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["技术发展部"]],
            "coop_dept_ids": [depts["通信建设运维中心"]],
            "issue_leaders": ["heyingchun"],
            "included": True,
            "extra": {"cf1": "Ⅰ级特保"},
            "remark": "先完免催示例：配合部门（通信中心）已提前办结不再每周催报，仅主办部门继续按周填报",
        },
    )
    if t6_new:
        sess["lidehui"].post(f"{SUP}/tasks/{t6_id}/branches/{depts['技术发展部']}/assign", json={"executor": "liwenxin"}, timeout=15).raise_for_status()
        sess["liyou"].post(f"{SUP}/tasks/{t6_id}/branches/{depts['通信建设运维中心']}/assign", json={"executor": "zhouhang"}, timeout=15).raise_for_status()
        sess["liwenxin"].post(f"{SUP}/tasks/{t6_id}/branches/{depts['技术发展部']}/plan", json={"standard": "排定迎峰度冬24小时值班表并完成重点机房温湿度与双电源检查", "deadline": (TODAY + datetime.timedelta(days=14)).isoformat(), "freq": "weekly"}, timeout=15).raise_for_status()
        sess["zhouhang"].post(f"{SUP}/tasks/{t6_id}/branches/{depts['通信建设运维中心']}/plan", json={"standard": "清点补齐应急抢修光缆、油机与防寒物资台账", "deadline": (TODAY + datetime.timedelta(days=10)).isoformat(), "freq": "weekly"}, timeout=15).raise_for_status()
        approve_all_active(sess, t6_id, "accept_steps")

    # ---------------- Task 5: 本周待填报进度 + 与 Task 6 相互关联 ----------------
    t5_id, t5_code, t5_new = ensure_task(
        "开展各部门智能办公助手实操培训与使用情况摸底",
        {
            "category_id": cats["周月会部署任务"],
            "l1_cat": "数智赋能",
            "l2_cat": "人工智能",
            "l3_cat": "全员培训",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["技术发展部"]],
            "coop_dept_ids": [depts["数字平台架构中心"]],
            "issue_leaders": ["heyingchun"],
            "included": True,
            "remark": "本周待填报：李文鑫可输入简单工作要点体验「智能润色」，并一键同步更新关联任务",
        },
    )
    if t5_new:
        sess["lidehui"].post(f"{SUP}/tasks/{t5_id}/branches/{depts['技术发展部']}/assign", json={"executor": "liwenxin"}, timeout=15).raise_for_status()
        sess["shenzhenghua"].post(f"{SUP}/tasks/{t5_id}/branches/{depts['数字平台架构中心']}/assign", json={"executor": "linjing"}, timeout=15).raise_for_status()
        ddl5 = (TODAY + datetime.timedelta(days=12)).isoformat()
        sess["liwenxin"].post(f"{SUP}/tasks/{t5_id}/branches/{depts['技术发展部']}/plan", json={"standard": "完成全部10个部门现场实操培训并收集不少于50条试用反馈", "deadline": ddl5, "freq": "weekly", "similar_codes": [t6_code]}, timeout=15).raise_for_status()
        sess["linjing"].post(f"{SUP}/tasks/{t5_id}/branches/{depts['数字平台架构中心']}/plan", json={"standard": "准备培训操作手册、演示账号与现场答疑保障", "deadline": ddl5, "freq": "weekly"}, timeout=15).raise_for_status()
        approve_all_active(sess, t5_id, "accept_steps")
    sess["liwenxin"].post(f"{SUP}/tasks/{t5_id}/links", json={"other_code": t6_code}, timeout=15)

    # ---------------- Task 7: 各部门均已完成 -> 待领导四档打分办结 ----------------
    t7_id, _, t7_new = ensure_task(
        "上线基层班组常用公文模板与报表自动汇总工具",
        {
            "category_id": cats["“1388”“235”落地举措"],
            "l1_cat": "数智赋能",
            "l2_cat": "基层减负",
            "l3_cat": "办公工具",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["数字平台架构中心"]],
            "coop_dept_ids": [depts["技术发展部"]],
            "issue_leaders": ["heyingchun"],
            "included": True,
            "remark": "待打分结项：主办与配合部门均已完成，待主要负责人何迎春开展「优秀/良好/合格/未完成」四档打分",
        },
    )
    if t7_new:
        sess["shenzhenghua"].post(f"{SUP}/tasks/{t7_id}/branches/{depts['数字平台架构中心']}/assign", json={"executor": "linjing"}, timeout=15).raise_for_status()
        sess["lidehui"].post(f"{SUP}/tasks/{t7_id}/branches/{depts['技术发展部']}/assign", json={"executor": "liwenxin"}, timeout=15).raise_for_status()
        ddl7 = (TODAY + datetime.timedelta(days=7)).isoformat()
        sess["linjing"].post(f"{SUP}/tasks/{t7_id}/branches/{depts['数字平台架构中心']}/plan", json={"standard": "整理发布通知、纪要、汇报PPT等5套标准母版与自动汇总表格工具", "deadline": ddl7, "freq": "weekly"}, timeout=15).raise_for_status()
        sess["liwenxin"].post(f"{SUP}/tasks/{t7_id}/branches/{depts['技术发展部']}/plan", json={"standard": "组织3个一线班组试用并验证报表汇总结果准确无误", "deadline": ddl7, "freq": "weekly"}, timeout=15).raise_for_status()
        approve_all_active(sess, t7_id, "accept_steps")

    # ---------------- Task 8: 局部退回整改（安监部已评“优秀”锁分、仅通信中心重改） ----------------
    t8_id, _, t8_new = ensure_task(
        "开展全公司办公电脑弱口令整改与网络安全抽查",
        {
            "category_id": cats["周月会部署任务"],
            "l1_cat": "安全生产",
            "l2_cat": "网络安全",
            "l3_cat": "弱口令整改",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["安全监察部"]],
            "coop_dept_ids": [depts["通信建设运维中心"]],
            "issue_leaders": ["heyingchun"],
            "included": True,
            "remark": "局部退回示例：安全监察部已评「优秀」锁定不连坐，仅通信中心评「未完成」单独退回补充整改",
        },
    )
    if t8_new:
        sess["chenyu"].post(f"{SUP}/tasks/{t8_id}/branches/{depts['安全监察部']}/assign", json={"executor": "wangrui"}, timeout=15).raise_for_status()
        sess["liyou"].post(f"{SUP}/tasks/{t8_id}/branches/{depts['通信建设运维中心']}/assign", json={"executor": "zhouhang"}, timeout=15).raise_for_status()
        ddl8 = (TODAY + datetime.timedelta(days=9)).isoformat()
        sess["wangrui"].post(f"{SUP}/tasks/{t8_id}/branches/{depts['安全监察部']}/plan", json={"standard": "完成全公司办公电脑密码强度检查并督促100%整改到位", "deadline": ddl8, "freq": "weekly"}, timeout=15).raise_for_status()
        sess["zhouhang"].post(f"{SUP}/tasks/{t8_id}/branches/{depts['通信建设运维中心']}/plan", json={"standard": "完成外场值班室备用电脑系统补丁更新与复查记录", "deadline": ddl8, "freq": "weekly"}, timeout=15).raise_for_status()
        approve_all_active(sess, t8_id, "accept_steps")

    # ---------------- Task 9: 主办超期红灯 + 敷衍空话填报被智能质检发现 ----------------
    t9_id, _, t9_new = ensure_task(
        "完成老旧办公楼与机房消防设施隐患排查整改",
        {
            "category_id": cats["月度目标任务"],
            "l1_cat": "电力保供",
            "l2_cat": "设备检修",
            "l3_cat": "消防整改",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["通信建设运维中心"]],
            "coop_dept_ids": [depts["安全监察部"]],
            "included": True,
            "remark": "超期与敷衍填报预警：通信中心已超期3天，且经办人填报空话「正在推进中，一切正常」被系统自动标黄提醒",
        },
    )
    if t9_new:
        sess["liyou"].post(f"{SUP}/tasks/{t9_id}/branches/{depts['通信建设运维中心']}/assign", json={"executor": "zhouhang"}, timeout=15).raise_for_status()
        sess["chenyu"].post(f"{SUP}/tasks/{t9_id}/branches/{depts['安全监察部']}/assign", json={"executor": "wangrui"}, timeout=15).raise_for_status()
        sess["zhouhang"].post(f"{SUP}/tasks/{t9_id}/branches/{depts['通信建设运维中心']}/plan", json={"standard": "完成全部老旧机房烟感探头、灭火器与应急照明灯逐项排查更换", "deadline": (TODAY - datetime.timedelta(days=3)).isoformat(), "freq": "weekly"}, timeout=15).raise_for_status()
        sess["wangrui"].post(f"{SUP}/tasks/{t9_id}/branches/{depts['安全监察部']}/plan", json={"standard": "配合开展现场消防整改复核与安全验收签字", "deadline": (TODAY + datetime.timedelta(days=10)).isoformat(), "freq": "weekly"}, timeout=15).raise_for_status()
        approve_all_active(sess, t9_id, "accept_steps")

    # ---------------- Task 10: 主办正常推进、仅配合部门滞后亮黄灯 ----------------
    t10_id, _, t10_new = ensure_task(
        "完成应急通信保障车设备检修与现场联调测试",
        {
            "category_id": cats["周月会部署任务"],
            "l1_cat": "安全生产",
            "l2_cat": "运行管理",
            "l3_cat": "车辆检修",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["技术发展部"]],
            "coop_dept_ids": [depts["通信建设运维中心"]],
            "issue_leaders": ["heyingchun"],
            "included": True,
            "remark": "配合滞后黄灯示例：主办部门（技发部）正常推进未到期，仅配合部门（通信中心）超期，独立提示「配合滞后」",
        },
    )
    if t10_new:
        sess["lidehui"].post(f"{SUP}/tasks/{t10_id}/branches/{depts['技术发展部']}/assign", json={"executor": "liwenxin"}, timeout=15).raise_for_status()
        sess["liyou"].post(f"{SUP}/tasks/{t10_id}/branches/{depts['通信建设运维中心']}/assign", json={"executor": "zhouhang"}, timeout=15).raise_for_status()
        sess["liwenxin"].post(f"{SUP}/tasks/{t10_id}/branches/{depts['技术发展部']}/plan", json={"standard": "完成车载通信设备通电测试与指挥大厅音视频画面联调", "deadline": (TODAY + datetime.timedelta(days=15)).isoformat(), "freq": "weekly"}, timeout=15).raise_for_status()
        sess["zhouhang"].post(f"{SUP}/tasks/{t10_id}/branches/{depts['通信建设运维中心']}/plan", json={"standard": "完成车辆发电油机保养与车顶天线防水密封检修", "deadline": (TODAY - datetime.timedelta(days=2)).isoformat(), "freq": "weekly"}, timeout=15).raise_for_status()
        approve_all_active(sess, t10_id, "accept_steps")

    # ---------------- Task 11: 经办人发起延期变更待审 + 领导下达最新要求 ----------------
    t11_id, _, t11_new = ensure_task(
        "升级办公内网安全监测告警系统并完善值班响应流程",
        {
            "category_id": cats["周月会部署任务"],
            "l1_cat": "安全生产",
            "l2_cat": "网络安全",
            "l3_cat": "告警值班",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["技术发展部"]],
            "coop_dept_ids": [depts["安全监察部"]],
            "issue_leaders": ["heyingchun"],
            "included": True,
            "remark": "延期申请与领导催办示例：李文鑫提交延期申请待沈正华审批，同时何迎春下达了最新工作要求待签收",
        },
    )
    if t11_new:
        sess["lidehui"].post(f"{SUP}/tasks/{t11_id}/branches/{depts['技术发展部']}/assign", json={"executor": "liwenxin", "supervisor_head": "shenzhenghua"}, timeout=15).raise_for_status()
        sess["chenyu"].post(f"{SUP}/tasks/{t11_id}/branches/{depts['安全监察部']}/assign", json={"executor": "wangrui"}, timeout=15).raise_for_status()
        ddl11 = (TODAY + datetime.timedelta(days=11)).isoformat()
        sess["liwenxin"].post(f"{SUP}/tasks/{t11_id}/branches/{depts['技术发展部']}/plan", json={"standard": "完成内网安全告警平台版本升级并压降误报弹窗", "deadline": ddl11, "freq": "weekly"}, timeout=15).raise_for_status()
        sess["wangrui"].post(f"{SUP}/tasks/{t11_id}/branches/{depts['安全监察部']}/plan", json={"standard": "修订夜间安全告警30分钟响应处置值班规程", "deadline": ddl11, "freq": "weekly"}, timeout=15).raise_for_status()
        approve_all_active(sess, t11_id, "accept_steps")
        sess["liwenxin"].post(
            f"{SUP}/tasks/{t11_id}/changes",
            json={
                "dept_id": depts["技术发展部"],
                "new_deadline": (TODAY + datetime.timedelta(days=21)).isoformat(),
                "reason": "需配合上级单位周末统一停机窗口进行系统升级，申请将完成时限顺延10天",
                "attachments": [make_text_attachment("周末停机升级窗口通知单.txt", "上级统一升级窗口定于下周六凌晨01:00-05:00实施。")],
            },
            timeout=15,
        ).raise_for_status()
        s_prin.post(f"{SUP}/tasks/{t11_id}/directives", json={"note": "请技发部与安监部提前做好升级回退预案，本周五前报送准备情况。"}, timeout=15).raise_for_status()

    # ---------------- Task 12: 已按期办结归档“优秀”标杆 + 通报表扬考核记录 ----------------
    t12_id, _, t12_new = ensure_task(
        "完成分公司统一账号单点登录改造与上线验收",
        {
            "category_id": cats["年度目标任务"],
            "l1_cat": "数智赋能",
            "l2_cat": "平台建设",
            "l3_cat": "单点登录",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["技术发展部"]],
            "coop_dept_ids": [depts["通信建设运维中心"]],
            "issue_leaders": ["heyingchun"],
            "included": True,
            "remark": "已办结归档标杆：按期高质量完成并评定「优秀」，附通报表扬正向考核记录",
        },
    )
    if t12_new:
        sess["lidehui"].post(f"{SUP}/tasks/{t12_id}/branches/{depts['技术发展部']}/assign", json={"executor": "liwenxin"}, timeout=15).raise_for_status()
        sess["liyou"].post(f"{SUP}/tasks/{t12_id}/branches/{depts['通信建设运维中心']}/assign", json={"executor": "zhouhang"}, timeout=15).raise_for_status()
        ddl12 = (TODAY + datetime.timedelta(days=5)).isoformat()
        sess["liwenxin"].post(f"{SUP}/tasks/{t12_id}/branches/{depts['技术发展部']}/plan", json={"standard": "实现员工一个账号一次登录直达全部办公应用", "deadline": ddl12, "freq": "weekly"}, timeout=15).raise_for_status()
        sess["zhouhang"].post(f"{SUP}/tasks/{t12_id}/branches/{depts['通信建设运维中心']}/plan", json={"standard": "完成内网域名与安全证书配置并通过验收测试", "deadline": ddl12, "freq": "weekly"}, timeout=15).raise_for_status()
        approve_all_active(sess, t12_id, "accept_steps")

    # ---------------- Task 13: 双主办 + 双配合跨部门协同 + 中途调整演练 ----------------
    t13_id, _, t13_new = ensure_task(
        "开展年末固定资产与机房设备台账联合盘点核查",
        {
            "category_id": cats["年度目标任务"],
            "l1_cat": "企业治理",
            "l2_cat": "综合行政",
            "l3_cat": "资产盘点",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["技术发展部"], depts["数字平台架构中心"]],
            "coop_dept_ids": [depts["通信建设运维中心"], depts["安全监察部"]],
            "issue_leaders": ["heyingchun"],
            "included": True,
            "remark": "多部门协同与中途修改示例：2个主办（技发部+平台中心）+ 2个配合（通信中心+安监部已先完结），可测试中途加减部门、换经办人、改总时限",
        },
    )
    if t13_new:
        sess["lidehui"].post(f"{SUP}/tasks/{t13_id}/branches/{depts['技术发展部']}/assign", json={"executor": "liwenxin"}, timeout=15).raise_for_status()
        sess["shenzhenghua"].post(f"{SUP}/tasks/{t13_id}/branches/{depts['数字平台架构中心']}/assign", json={"executor": "linjing"}, timeout=15).raise_for_status()
        sess["liyou"].post(f"{SUP}/tasks/{t13_id}/branches/{depts['通信建设运维中心']}/assign", json={"executor": "zhouhang"}, timeout=15).raise_for_status()
        sess["chenyu"].post(f"{SUP}/tasks/{t13_id}/branches/{depts['安全监察部']}/assign", json={"executor": "wangrui"}, timeout=15).raise_for_status()
        ddl13_a = (TODAY + datetime.timedelta(days=18)).isoformat()
        ddl13_b = (TODAY + datetime.timedelta(days=22)).isoformat()
        sess["liwenxin"].post(f"{SUP}/tasks/{t13_id}/branches/{depts['技术发展部']}/plan", json={"standard": "完成研发与测试实验室设备实物贴码与账实核对", "deadline": ddl13_a, "freq": "weekly"}, timeout=15).raise_for_status()
        sess["linjing"].post(f"{SUP}/tasks/{t13_id}/branches/{depts['数字平台架构中心']}/plan", json={"standard": "完成服务器与存储设备资产卡片盘点汇总表", "deadline": ddl13_b, "freq": "weekly"}, timeout=15).raise_for_status()
        sess["zhouhang"].post(f"{SUP}/tasks/{t13_id}/branches/{depts['通信建设运维中心']}/plan", json={"standard": "配合核对各站点通信机柜与仪器仪表在库清单", "deadline": ddl13_a, "freq": "weekly"}, timeout=15).raise_for_status()
        sess["wangrui"].post(f"{SUP}/tasks/{t13_id}/branches/{depts['安全监察部']}/plan", json={"standard": "配合完成报废待处置设备的安全消磁核查", "deadline": ddl13_a, "freq": "weekly"}, timeout=15).raise_for_status()
        approve_all_active(sess, t13_id, "accept_steps")

    # ==================== 第一轮拨期（上周一） ====================
    rc_prev = s_admin.post(f"{SUP}/_cycle", json={"date": LAST_MONDAY.isoformat()}, timeout=20)
    assert rc_prev.status_code == 200, f"_cycle LAST_MONDAY failed: {rc_prev.text}"

    det6 = s_insp.get(f"{SUP}/tasks/{t6_id}", timeout=15).json()
    for rp in det6.get("reports", []):
        if rp["state"] == "open" and rp["dept_id"] == depts["通信建设运维中心"]:
            sess["zhouhang"].post(f"{SUP}/reports/{rp['id']}/submit", json={"report_status": "已完成", "progress_note": "已完成应急抢修光缆、发电油机与防寒大衣清点入库，台账齐备。", "progress_pct": 100, "attachments": [make_text_attachment("迎峰度冬应急物资盘点表.txt", "应急光缆12盘、便携油机4台、防寒物资30套全部核验完好。")]}, timeout=15).raise_for_status()
        elif rp["state"] == "open" and rp["dept_id"] == depts["技术发展部"]:
            sess["liwenxin"].post(f"{SUP}/reports/{rp['id']}/submit", json={"report_status": "推进中", "progress_note": "已排定12月值班表并完成1号、2号核心机房双电源切换检查。", "progress_pct": 65}, timeout=15).raise_for_status()
    approve_all_active(sess, t6_id, "report_steps")

    det7 = s_insp.get(f"{SUP}/tasks/{t7_id}", timeout=15).json()
    for rp in det7.get("reports", []):
        if rp["state"] == "open":
            actor_u = "linjing" if rp["dept_id"] == depts["数字平台架构中心"] else "liwenxin"
            sess[actor_u].post(f"{SUP}/reports/{rp['id']}/submit", json={"report_status": "已完成", "progress_note": "5套常用公文母版与报表汇总工具已全部上线并通过3个班组试用验证。", "progress_pct": 100}, timeout=15).raise_for_status()
    approve_all_active(sess, t7_id, "report_steps")

    det8 = s_insp.get(f"{SUP}/tasks/{t8_id}", timeout=15).json()
    if not any(ln.get("score") == "优秀" for ln in det8.get("lines", [])):
        for rp in det8.get("reports", []):
            if rp["state"] == "open":
                actor_u = "wangrui" if rp["dept_id"] == depts["安全监察部"] else "zhouhang"
                sess[actor_u].post(f"{SUP}/reports/{rp['id']}/submit", json={"report_status": "已完成", "progress_note": "已完成办公电脑弱口令排查与整改。", "progress_pct": 100}, timeout=15).raise_for_status()
        approve_all_active(sess, t8_id, "report_steps")
        det8_comp = s_prin.get(f"{SUP}/tasks/{t8_id}", timeout=15).json()
        comp8 = next((st for st in det8_comp.get("completion_steps", []) if st["status"] == "active"), None)
        if comp8:
            s_prin.post(
                f"{SUP}/steps/{comp8['id']}",
                json={
                    "action": "approve",
                    "score": "未完成",
                    "branch_scores": {str(depts["安全监察部"]): "优秀", str(depts["通信建设运维中心"]): "未完成"},
                    "comment": "安全监察部检查扎实评定优秀；通信中心尚缺2处外场值班室备用电脑复查签字单，退回补充整改。",
                },
                timeout=15,
            ).raise_for_status()

    det10 = s_insp.get(f"{SUP}/tasks/{t10_id}", timeout=15).json()
    for rp in det10.get("reports", []):
        if rp["state"] == "open" and rp["dept_id"] == depts["技术发展部"]:
            sess["liwenxin"].post(f"{SUP}/reports/{rp['id']}/submit", json={"report_status": "推进中", "progress_note": "已完成应急保障车音视频联调测试，当前进度75%。", "progress_pct": 75}, timeout=15).raise_for_status()
    approve_all_active(sess, t10_id, "report_steps")

    det12 = s_insp.get(f"{SUP}/tasks/{t12_id}", timeout=15).json()
    if det12["stage"] != "archived":
        for rp in det12.get("reports", []):
            if rp["state"] == "open":
                actor_u = "liwenxin" if rp["dept_id"] == depts["技术发展部"] else "zhouhang"
                sess[actor_u].post(f"{SUP}/reports/{rp['id']}/submit", json={"report_status": "已完成", "progress_note": "统一账号单点登录已全面投运，员工一次登录即可通行各系统。", "progress_pct": 100, "attachments": [make_text_attachment("单点登录上线验收单.txt", "验收结论：全部部门账号单点登录测试100%通过。")]}, timeout=15).raise_for_status()
        approve_all_active(sess, t12_id, "report_steps")
        det12_comp = s_prin.get(f"{SUP}/tasks/{t12_id}", timeout=15).json()
        comp12 = next((st for st in det12_comp.get("completion_steps", []) if st["status"] == "active"), None)
        if comp12:
            s_prin.post(
                f"{SUP}/steps/{comp12['id']}",
                json={"action": "approve", "score": "优秀", "branch_scores": {str(depts["技术发展部"]): "优秀", str(depts["通信建设运维中心"]): "优秀"}, "comment": "按期高质量完成改造，评定优秀标杆。"},
                timeout=15,
            ).raise_for_status()

    det12_after = s_insp.get(f"{SUP}/tasks/{t12_id}", timeout=15).json()
    if not det12_after.get("assessments"):
        rass = s_insp.post(
            f"{SUP}/tasks/{t12_id}/assess",
            data={"note": "项目按期高质量上线，予以通报表扬正向激励备案"},
            files={"file": ("督办通报表扬依据.txt", "渝电司信通督〔2026〕18号：予以专项通报表扬。".encode("utf-8"), "text/plain")},
            timeout=20,
        )
        assert rass.status_code == 201, rass.text
        approve_all_active(sess, t12_id, "steps")

    det13 = s_insp.get(f"{SUP}/tasks/{t13_id}", timeout=15).json()
    for rp in det13.get("reports", []):
        if rp["state"] != "open":
            continue
        if rp["dept_id"] == depts["安全监察部"]:
            sess["wangrui"].post(f"{SUP}/reports/{rp['id']}/submit", json={"report_status": "已完成", "progress_note": "已完成待报废设备安全消磁核查，本配合部门工作先行办结。", "progress_pct": 100}, timeout=15).raise_for_status()
        elif rp["dept_id"] == depts["技术发展部"]:
            sess["liwenxin"].post(f"{SUP}/reports/{rp['id']}/submit", json={"report_status": "推进中", "progress_note": "已完成3间实验室设备实物贴码与台账核对（进度65%）。", "progress_pct": 65}, timeout=15).raise_for_status()
    approve_all_active(sess, t13_id, "report_steps")

    # ==================== 第二轮拨期（本周一 + 今日） ====================
    s_admin.post(f"{SUP}/_cycle", json={"date": MONDAY.isoformat()}, timeout=20).raise_for_status()
    s_admin.post(f"{SUP}/_cycle", json={"date": TODAY.isoformat()}, timeout=20).raise_for_status()

    det9 = s_insp.get(f"{SUP}/tasks/{t9_id}", timeout=15).json()
    rep9_target = None
    for rp in det9.get("reports", []):
        if rp["dept_id"] == depts["通信建设运维中心"]:
            if rp["state"] == "open":
                sess["zhouhang"].post(f"{SUP}/reports/{rp['id']}/submit", json={"report_status": "推进中", "progress_note": "正在推进中，一切正常", "progress_pct": 30}, timeout=20).raise_for_status()
                rep9_target = rp["id"]
                break
            if rp.get("progress_note") == "正在推进中，一切正常":
                rep9_target = rp["id"]

    if rep9_target:
        det9_chk = s_insp.get(f"{SUP}/tasks/{t9_id}", timeout=15).json()
        has_qc = any(r["id"] == rep9_target and r.get("check") and r["check"].get("has_issue") for r in det9_chk.get("reports", []))
        if not has_qc:
            s_insp.post(f"{SUP}/reports/{rep9_target}/ai-check", json={}, timeout=70)

    cur_month = TODAY.strftime("%Y-%m")
    r_mr = s_insp.post(f"{SUP}/mreport/issues", json={"month": cur_month}, timeout=20)
    assert r_mr.status_code in (200, 409), f"mreport issue failed: {r_mr.text}"

    mr_items = s_insp.get(f"{SUP}/mreports?month={cur_month}", timeout=15).json().get("items", [])
    for target_dept_name in ("技术发展部", "通信建设运维中心"):
        mr_row = next((m for m in mr_items if m["dept_name"] == target_dept_name), None)
        assert mr_row, f"未找到 {target_dept_name} 的 {cur_month} 期月报"
        mr_det = s_insp.get(f"{SUP}/mreports/{mr_row['id']}", timeout=15).json()
        tbls = mr_det.get("tables", [])
        assert len(tbls) >= 2
        if target_dept_name == "通信建设运维中心" and mr_det.get("status") != "submitted":
            secs = dict(mr_det.get("sections") or {})
            sec_order = mr_det.get("section_order") or list(secs.keys())
            if len(sec_order) >= 1:
                secs[sec_order[0]] = "本月按期完成迎峰度冬应急物资储备盘点与单点登录改造配合任务。"
            if len(sec_order) >= 2:
                secs[sec_order[1]] = "加快推进老旧办公楼消防隐患整改与冬季通信线路防冻巡检。"
            sess["liyou"].put(f"{SUP}/mreports/{mr_row['id']}", json={"sections": secs, "tables": tbls}, timeout=15).raise_for_status()
            sess["liyou"].post(f"{SUP}/mreports/{mr_row['id']}/submit", json={"action": "submit"}, timeout=15).raise_for_status()

    print("FULL 13-TASK PLAIN-CHINESE SEED DONE")


if __name__ == "__main__":
    main()
