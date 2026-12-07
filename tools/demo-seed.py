"""智慧督办 2.0 真实名录全边界业务数据种子（100% 幂等，聚焦数据资产运营中心与数字平台架构中心）：
使用信通分公司真实通讯录代表账号（口令通过环境变量 DSH_DEMO_PASS / DSH_ADMIN_PASS 传入），通过真实 HTTP 接口完整构造：
- 5 大出厂预置任务类别 + 1 个自定义任务类别（含扩展字段）；
- 1 份待督办专责（yikedeng）核对发布的会议纪要抽取候选批次；
- 12 条覆盖全流程与全部真实办公边界条件的督办任务（以数据资产运营中心、数字平台架构中心为主体）；
- 当月「周月报」期次（数据资产运营中心 duanli 与数字平台架构中心 wangjizhe 均自动生成非空「主办 + 配合」双附表）。

用法：python3 tools/demo-seed.py [ORIGIN]
"""
import base64
import datetime
import io
import os
import re
from zoneinfo import ZoneInfo

import requests
from docx import Document

from _demo_common import login as _isc_login, require_env_pass, resolve_origin, resolve_supervision_api

ORIGIN = resolve_origin()
SUP = f"{resolve_supervision_api(ORIGIN)}/supervision"
ADMIN_USER = os.environ.get("DSH_ADMIN_LOGIN", "dengjunlin")
TODAY = datetime.datetime.now(ZoneInfo("Asia/Shanghai")).date()
MONDAY = TODAY - datetime.timedelta(days=TODAY.weekday())
LAST_MONDAY = MONDAY - datetime.timedelta(days=7)


def login(username: str, password: str | None = None) -> requests.Session:
    global SUP
    pw = password or require_env_pass("DSH_DEMO_PASS")
    s = _isc_login(ORIGIN, username, pw, service="supervision")
    SUP = f"{resolve_supervision_api(ORIGIN, s)}/supervision"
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
    doc.add_heading("国网重庆信通公司2026年周例会重点工作部署纪要", level=1)
    doc.add_paragraph(
        f"会议时间：{TODAY.isoformat()}  主持：张津铭  参会：各部门、各中心主要负责人。"
    )
    doc.add_paragraph(
        "会议强调：一是各中心要压紧压实冬季核心平台与数据底座安全运行责任，确保各项重点任务高质高效闭环。"
    )
    doc.add_paragraph(
        "二是数运中心与平台中心要深化协同联动，加快推进人工智能规模化应用与数据资产目录治理。"
    )
    doc.add_paragraph("一、数字化与平台运行方面")
    doc.add_paragraph(
        "1. 数运中心牵头，平台中心配合，于2026年12月20日前完成全域数据资产目录梳理与数据质量核验。"
    )
    doc.add_paragraph(
        "2. 平台中心牵头，数运中心配合，于2026年12月15日前完成人工智能算力底座巡检与中台服务压测。"
    )
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def make_text_attachment(filename: str, content: str) -> dict:
    return {
        "file_name": filename,
        "mime_type": "text/plain; charset=utf-8",
        "file_data": base64.b64encode(content.encode("utf-8")).decode("ascii"),
    }


def main() -> None:
    users = [
        "zhangjinming",
        "tangweizhong",
        "xielujiang",
        "daicheng",
        "yikedeng",
        "moting",
        "duanli",
        "zhuyunyou",
        "caowenzhong",
        "piyuxi",
        "likeyi",
        "zhangzekun",
        "wangjizhe",
        "wulinxia",
        "gonglihuiqian",
        "luosang",
        "yili",
        "wangshasha",
        "zhangxing",
        "zhengwei",
        "zhangdao",
    ]
    demo_pw = require_env_pass("DSH_DEMO_PASS")
    admin_pw = require_env_pass("DSH_ADMIN_PASS", "DSH_DEMO_PASS")
    sess: dict[str, requests.Session] = {u: login(u, demo_pw) for u in users}
    sess[ADMIN_USER] = login(ADMIN_USER, admin_pw)

    s_insp = sess["yikedeng"]
    s_prin = sess["zhangjinming"]
    s_admin = sess[ADMIN_USER]

    s_admin.post(f"{SUP}/_seed", json={}, timeout=60)
    cats_list = s_insp.get(f"{SUP}/categories", timeout=60).json()["categories"]
    cats = {c["name"]: c["id"] for c in cats_list}

    custom_cat_name = "迎峰度冬保供专项任务"
    if custom_cat_name not in cats:
        rc = s_insp.post(
            f"{SUP}/categories",
            json={
                "name": custom_cat_name,
                "in_cockpit_chart": True,
                "config": {
                    "fields": {
                        "standard": True,
                        "progress_pct": True,
                        "dept_head": True,
                        "lead_leader": True,
                        "issue_leader": True,
                    },
                    "default_freq": "weekly",
                    "in_cockpit_chart": True,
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
            timeout=60,
        )
        assert rc.status_code in (200, 201), f"创建自定义类别失败: {rc.text}"
        cats[custom_cat_name] = rc.json()["id"]

    depts = {
        d["name"]: d["id"]
        for d in s_insp.get(f"{SUP}/depts", timeout=60).json()["departments"]
        if d.get("enabled", True)
    }
    for req_d in ("数据资产运营中心", "数字平台架构中心", "技术发展部", "安全监察部", "综合管理部"):
        assert req_d in depts, f"缺少启用部门 {req_d}，请先执行 demo-org-setup.py"

    # 1. 待督办专责（yikedeng）核对发布的会议纪要候选批次
    imp_filename = "2026年信通公司周例会重点工作部署纪要.docx"
    imp_list = s_insp.get(f"{SUP}/imports", timeout=60).json().get("imports", [])
    cands_payload = [
        {
            "title": "各中心要压紧压实冬季核心平台与数据底座安全运行责任，确保各项重点任务高质高效闭环。",
            "is_emphasis": True,
            "l1_name": "大安全生产",
            "l2_name": "信息通信安全运行管理",
            "l3_name": "检修管理",
            "dept_names": [],
            "assist_names": [],
            "lead_leaders": ["xielujiang"],
            "assign_date": TODAY.isoformat(),
            "deadline": "",
            "included": True,
        },
        {
            "title": "数运中心与平台中心要深化协同联动，加快推进人工智能规模化应用与数据资产目录治理。",
            "is_emphasis": True,
            "l1_name": "重点工作",
            "l2_name": "信息",
            "l3_name": "人工智能规模化应用",
            "dept_names": ["数据资产运营中心", "数字平台架构中心"],
            "assist_names": [],
            "lead_leaders": ["xielujiang"],
            "assign_date": TODAY.isoformat(),
            "deadline": "",
            "included": True,
        },
        {
            "title": "数运中心牵头，平台中心配合，于2026年12月20日前完成全域数据资产目录梳理与数据质量核验。",
            "is_emphasis": False,
            "l1_name": "重点工作",
            "l2_name": "信息",
            "l3_name": "企业级实时量测中心与数据中台建设应用",
            "dept_names": ["数据资产运营中心"],
            "assist_names": ["数字平台架构中心"],
            "lead_leaders": ["xielujiang"],
            "assign_date": TODAY.isoformat(),
            "deadline": "2026-12-20",
            "included": True,
        },
        {
            "title": "平台中心牵头，数运中心配合，于2026年12月15日前完成人工智能算力底座巡检与中台服务压测。",
            "is_emphasis": False,
            "l1_name": "重点工作",
            "l2_name": "信息",
            "l3_name": "人工智能规模化应用",
            "dept_names": ["数字平台架构中心"],
            "assist_names": ["数据资产运营中心"],
            "lead_leaders": ["xielujiang"],
            "assign_date": TODAY.isoformat(),
            "deadline": "2026-12-15",
            "included": True,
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
    s_insp.post(f"{SUP}/imports/{imp_id}", json={"candidates": cands_payload}, timeout=60).raise_for_status()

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
            return t["id"], t["code"], False
        if title in existing_by_clean:
            t = existing_by_clean[title]
            return t["id"], t["code"], False
        r = s_insp.post(f"{SUP}/tasks", json={"title": title, **payload}, timeout=20)
        assert r.status_code == 200, f"create task '{title}' failed: {r.text}"
        b = r.json()
        print(f"[created] {b['code']} #{b['id']} {title}")
        return b["id"], b["code"], True

    # ---------------- Task 1: 待部门主任指派经办人（数据资产运营中心 + 数字平台架构中心） ----------------
    ensure_task(
        "开展冬季核心云平台与数据中台双活容灾切换隐患排查",
        {
            "category_id": cats["领导指示批示任务"],
            "l1_cat": "大安全生产",
            "l2_cat": "信息通信安全运行管理",
            "l3_cat": "运行方式及风险预警管理",
            "assign_date": TODAY.isoformat(),
            "resp_dept_ids": [depts["数字平台架构中心"]],
            "coop_dept_ids": [depts["数据资产运营中心"]],
            "lead_leaders": ["xielujiang"],
            "issue_leaders": ["zhangjinming"],
            "included": True,
        },
    )

    # ---------------- Task 2: 待一线经办人确认完成标准 ----------------
    t2_id, _, t2_new = ensure_task(
        "完成企业级实时量测中心与数据中台核心表血缘梳理及质量核验",
        {
            "category_id": cats["周月会部署任务"],
            "l1_cat": "重点工作",
            "l2_cat": "信息",
            "l3_cat": "企业级实时量测中心与数据中台建设应用",
            "assign_date": TODAY.isoformat(),
            "resp_dept_ids": [depts["数据资产运营中心"]],
            "coop_dept_ids": [depts["数字平台架构中心"]],
            "lead_leaders": ["xielujiang"],
            "issue_leaders": ["zhangjinming"],
            "included": True,
        },
    )
    if t2_new:
        sess["duanli"].post(f"{SUP}/tasks/{t2_id}/branches/{depts['数据资产运营中心']}/assign", json={"executor": "caowenzhong"}, timeout=60).raise_for_status()
        sess["wangjizhe"].post(f"{SUP}/tasks/{t2_id}/branches/{depts['数字平台架构中心']}/assign", json={"executor": "gonglihuiqian"}, timeout=60).raise_for_status()

    # ---------------- Task 3: 待主要领导终审拍板（同人后置合并免重审） ----------------
    t3_id, _, t3_new = ensure_task(
        "构建公司共享知识库高质量语料目录与数据资产服务清单",
        {
            "category_id": cats["年度目标任务"],
            "l1_cat": "重点工作",
            "l2_cat": "信息",
            "l3_cat": "人工智能规模化应用",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_branches": [{"dept_id": depts["数据资产运营中心"], "lead_leaders": ["xielujiang", "zhangjinming"]}],
            "coop_branches": [{"dept_id": depts["数字平台架构中心"], "lead_leaders": ["xielujiang"]}],
            "issue_leaders": ["zhangjinming"],
            "included": True,
        },
    )
    if t3_new:
        sess["duanli"].post(f"{SUP}/tasks/{t3_id}/branches/{depts['数据资产运营中心']}/assign", json={"executor": "piyuxi"}, timeout=60).raise_for_status()
        sess["wangjizhe"].post(f"{SUP}/tasks/{t3_id}/branches/{depts['数字平台架构中心']}/assign", json={"executor": "yili"}, timeout=60).raise_for_status()
        ddl3 = (TODAY + datetime.timedelta(days=28)).isoformat()
        sess["piyuxi"].post(f"{SUP}/tasks/{t3_id}/branches/{depts['数据资产运营中心']}/plan", json={"standard": "梳理汇总不少于120份现行数据资产与知识文档并建立三级目录", "deadline": ddl3, "freq": "monthly"}, timeout=60).raise_for_status()
        sess["yili"].post(f"{SUP}/tasks/{t3_id}/branches/{depts['数字平台架构中心']}/plan", json={"standard": "完成向量检索服务接口联调与权限隔离验证", "deadline": ddl3, "freq": "monthly"}, timeout=60).raise_for_status()
        for actor_u in ("duanli", "wangjizhe", "xielujiang"):
            det3 = sess[actor_u].get(f"{SUP}/tasks/{t3_id}", timeout=60).json()
            for st in det3["accept_steps"]:
                if st["status"] == "active" and st["approver"] == actor_u and st["dept_id"] is not None:
                    sess[actor_u].post(f"{SUP}/steps/{st['id']}", json={"action": "approve"}, timeout=60).raise_for_status()

    # ---------------- Task 4: 配合部门已先干完免催报（自定义保供类别） ----------------
    t4_id, t4_code, t4_new = ensure_task(
        "做好迎峰度冬人工智能算力底座巡检与中台运行值班保障",
        {
            "category_id": cats[custom_cat_name],
            "l1_cat": "大安全生产",
            "l2_cat": "电力保供",
            "l3_cat": "迎峰度冬（夏）保供",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["数字平台架构中心"]],
            "coop_dept_ids": [depts["数据资产运营中心"]],
            "lead_leaders": ["xielujiang"],
            "issue_leaders": ["zhangjinming"],
            "included": True,
            "extra": {"cf1": "Ⅰ级特保"},
        },
    )
    if t4_new:
        sess["wangjizhe"].post(f"{SUP}/tasks/{t4_id}/branches/{depts['数字平台架构中心']}/assign", json={"executor": "gonglihuiqian"}, timeout=60).raise_for_status()
        sess["duanli"].post(f"{SUP}/tasks/{t4_id}/branches/{depts['数据资产运营中心']}/assign", json={"executor": "zhangzekun"}, timeout=60).raise_for_status()
        sess["gonglihuiqian"].post(f"{SUP}/tasks/{t4_id}/branches/{depts['数字平台架构中心']}/plan", json={"standard": "排定迎峰度冬值班表并完成GPU算力集群与基础平台双电源检查", "deadline": (TODAY + datetime.timedelta(days=14)).isoformat(), "freq": "weekly"}, timeout=60).raise_for_status()
        sess["zhangzekun"].post(f"{SUP}/tasks/{t4_id}/branches/{depts['数据资产运营中心']}/plan", json={"standard": "完成保供专题监测宽表自动化巡检脚本配置与验证", "deadline": (TODAY + datetime.timedelta(days=10)).isoformat(), "freq": "weekly"}, timeout=60).raise_for_status()
        approve_all_active(sess, t4_id, "accept_steps")

    # ---------------- Task 5: 本周待填报进度 + 与 Task 4 双向同源关联 ----------------
    t5_id, _, t5_new = ensure_task(
        "推进人工智能规模化应用典型场景上线与各部门实操推广",
        {
            "category_id": cats["周月会部署任务"],
            "l1_cat": "重点工作",
            "l2_cat": "信息",
            "l3_cat": "人工智能规模化应用",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["数据资产运营中心"]],
            "coop_dept_ids": [depts["数字平台架构中心"]],
            "lead_leaders": ["xielujiang"],
            "issue_leaders": ["zhangjinming"],
            "included": True,
        },
    )
    if t5_new:
        sess["duanli"].post(f"{SUP}/tasks/{t5_id}/branches/{depts['数据资产运营中心']}/assign", json={"executor": "caowenzhong"}, timeout=60).raise_for_status()
        sess["wangjizhe"].post(f"{SUP}/tasks/{t5_id}/branches/{depts['数字平台架构中心']}/assign", json={"executor": "gonglihuiqian"}, timeout=60).raise_for_status()
        ddl5 = (TODAY + datetime.timedelta(days=12)).isoformat()
        sess["caowenzhong"].post(f"{SUP}/tasks/{t5_id}/branches/{depts['数据资产运营中心']}/plan", json={"standard": "完成各专业部门人工智能典型场景实操培训并收集50条优化建议", "deadline": ddl5, "freq": "weekly", "similar_codes": [t4_code]}, timeout=60).raise_for_status()
        sess["gonglihuiqian"].post(f"{SUP}/tasks/{t5_id}/branches/{depts['数字平台架构中心']}/plan", json={"standard": "完成模型网关并发扩容与推理时延压测保障", "deadline": ddl5, "freq": "weekly"}, timeout=60).raise_for_status()
        approve_all_active(sess, t5_id, "accept_steps")
    sess["caowenzhong"].post(f"{SUP}/tasks/{t5_id}/links", json={"other_code": t4_code}, timeout=60)

    # ---------------- Task 6: 各支线均已完成 -> 待主要领导四档打分销项 ----------------
    t6_id, _, t6_new = ensure_task(
        "上线基层班组数据报表自动汇总工具与智能问数服务",
        {
            "category_id": cats["“1388”“235”落地举措"],
            "l1_cat": "重点工作",
            "l2_cat": "数智赋能",
            "l3_cat": "基层数字减负",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["数据资产运营中心"]],
            "coop_dept_ids": [depts["数字平台架构中心"]],
            "lead_leaders": ["xielujiang"],
            "issue_leaders": ["zhangjinming"],
            "included": True,
        },
    )
    if t6_new:
        sess["duanli"].post(f"{SUP}/tasks/{t6_id}/branches/{depts['数据资产运营中心']}/assign", json={"executor": "likeyi"}, timeout=60).raise_for_status()
        sess["wangjizhe"].post(f"{SUP}/tasks/{t6_id}/branches/{depts['数字平台架构中心']}/assign", json={"executor": "wangshasha"}, timeout=60).raise_for_status()
        ddl6 = (TODAY + datetime.timedelta(days=7)).isoformat()
        sess["likeyi"].post(f"{SUP}/tasks/{t6_id}/branches/{depts['数据资产运营中心']}/plan", json={"standard": "上线5套高频数据自动汇总报表并通过3个班组试用核验", "deadline": ddl6, "freq": "weekly"}, timeout=60).raise_for_status()
        sess["wangshasha"].post(f"{SUP}/tasks/{t6_id}/branches/{depts['数字平台架构中心']}/plan", json={"standard": "完成中台数据服务接口授权与高可用部署", "deadline": ddl6, "freq": "weekly"}, timeout=60).raise_for_status()
        approve_all_active(sess, t6_id, "accept_steps")

    # ---------------- Task 7: 主办超期红灯 + 敷衍空话填报被 AI 质检命中 ----------------
    t7_id, _, t7_new = ensure_task(
        "开展中台运行环境老旧中间件安全补丁升级与漏洞清零",
        {
            "category_id": cats["月度目标任务"],
            "l1_cat": "大安全生产",
            "l2_cat": "网络安全",
            "l3_cat": "系统隐患治理",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["数字平台架构中心"]],
            "coop_dept_ids": [depts["数据资产运营中心"]],
            "lead_leaders": ["xielujiang"],
            "issue_leaders": ["zhangjinming"],
            "included": True,
        },
    )
    if t7_new:
        sess["wangjizhe"].post(f"{SUP}/tasks/{t7_id}/branches/{depts['数字平台架构中心']}/assign", json={"executor": "luosang"}, timeout=60).raise_for_status()
        sess["duanli"].post(f"{SUP}/tasks/{t7_id}/branches/{depts['数据资产运营中心']}/assign", json={"executor": "piyuxi"}, timeout=60).raise_for_status()
        sess["luosang"].post(f"{SUP}/tasks/{t7_id}/branches/{depts['数字平台架构中心']}/plan", json={"standard": "完成全部中台节点中间件高危漏洞修复与回归验证", "deadline": (TODAY - datetime.timedelta(days=3)).isoformat(), "freq": "weekly"}, timeout=60).raise_for_status()
        sess["piyuxi"].post(f"{SUP}/tasks/{t7_id}/branches/{depts['数据资产运营中心']}/plan", json={"standard": "配合完成数据抽取任务重跑与一致性校验", "deadline": (TODAY + datetime.timedelta(days=10)).isoformat(), "freq": "weekly"}, timeout=60).raise_for_status()
        approve_all_active(sess, t7_id, "accept_steps")

    # ---------------- Task 8: 经办人发起延期变更待审 + 领导下达最新要求 ----------------
    t8_id, _, t8_new = ensure_task(
        "升级数据异常监测告警平台并完善7×24小时响应闭环流程",
        {
            "category_id": cats["周月会部署任务"],
            "l1_cat": "大安全生产",
            "l2_cat": "信息通信安全运行管理",
            "l3_cat": "调度监控管理",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["数据资产运营中心"]],
            "coop_dept_ids": [depts["数字平台架构中心"]],
            "lead_leaders": ["xielujiang"],
            "issue_leaders": ["zhangjinming"],
            "included": True,
        },
    )
    if t8_new:
        sess["duanli"].post(f"{SUP}/tasks/{t8_id}/branches/{depts['数据资产运营中心']}/assign", json={"executor": "piyuxi"}, timeout=60).raise_for_status()
        sess["wangjizhe"].post(f"{SUP}/tasks/{t8_id}/branches/{depts['数字平台架构中心']}/assign", json={"executor": "yili"}, timeout=60).raise_for_status()
        ddl8 = (TODAY + datetime.timedelta(days=11)).isoformat()
        sess["piyuxi"].post(f"{SUP}/tasks/{t8_id}/branches/{depts['数据资产运营中心']}/plan", json={"standard": "完成数据质量监测告警阈值调优并将误报率压降至5%以内", "deadline": ddl8, "freq": "weekly"}, timeout=60).raise_for_status()
        sess["yili"].post(f"{SUP}/tasks/{t8_id}/branches/{depts['数字平台架构中心']}/plan", json={"standard": "完成短信与工作台消息推送通道对接联调", "deadline": ddl8, "freq": "weekly"}, timeout=60).raise_for_status()
        approve_all_active(sess, t8_id, "accept_steps")
        sess["piyuxi"].post(
            f"{SUP}/tasks/{t8_id}/changes",
            json={
                "dept_id": depts["数据资产运营中心"],
                "new_deadline": (TODAY + datetime.timedelta(days=21)).isoformat(),
                "reason": "需配合上级数据中台周末统一停机窗口进行元数据割接，申请顺延10天",
                "attachments": [make_text_attachment("数据中台周末停机割接窗口通知.txt", "上级统一割接窗口定于下周六凌晨01:00-05:00实施。")],
            },
            timeout=60,
        ).raise_for_status()
        s_prin.post(f"{SUP}/tasks/{t8_id}/directives", json={"note": "请数运中心与平台中心提前做好割接回退预案，本周五前报送演练准备情况。"}, timeout=60).raise_for_status()

    # ---------------- Task 9: 已按期办结归档“优秀”标杆 + 通报表扬考核记录 ----------------
    t9_id, _, t9_new = ensure_task(
        "建成分公司统一身份认证对接与基础平台安全接入基线",
        {
            "category_id": cats["年度目标任务"],
            "l1_cat": "重点工作",
            "l2_cat": "信息",
            "l3_cat": "基础平台建设",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["数字平台架构中心"]],
            "coop_dept_ids": [depts["数据资产运营中心"]],
            "lead_leaders": ["xielujiang"],
            "issue_leaders": ["zhangjinming"],
            "included": True,
        },
    )
    if t9_new:
        sess["wangjizhe"].post(f"{SUP}/tasks/{t9_id}/branches/{depts['数字平台架构中心']}/assign", json={"executor": "gonglihuiqian"}, timeout=60).raise_for_status()
        sess["duanli"].post(f"{SUP}/tasks/{t9_id}/branches/{depts['数据资产运营中心']}/assign", json={"executor": "caowenzhong"}, timeout=60).raise_for_status()
        ddl9 = (TODAY + datetime.timedelta(days=5)).isoformat()
        sess["gonglihuiqian"].post(f"{SUP}/tasks/{t9_id}/branches/{depts['数字平台架构中心']}/plan", json={"standard": "实现统一身份单点登录直达全部内部数字化应用", "deadline": ddl9, "freq": "weekly"}, timeout=60).raise_for_status()
        sess["caowenzhong"].post(f"{SUP}/tasks/{t9_id}/branches/{depts['数据资产运营中心']}/plan", json={"standard": "完成数据门户细粒度组织权限同步验收", "deadline": ddl9, "freq": "weekly"}, timeout=60).raise_for_status()
        approve_all_active(sess, t9_id, "accept_steps")

    # ==================== 第一轮拨期（联调栈开启测试钩子时回拨上周一；生产栈直接复用生效即开放的首期填报槽位） ====================
    rc_prev = s_admin.post(f"{SUP}/_cycle", json={"date": LAST_MONDAY.isoformat()}, timeout=20)
    assert rc_prev.status_code in (200, 404), f"_cycle LAST_MONDAY failed: {rc_prev.text}"
    has_test_hooks = rc_prev.status_code == 200

    det4 = s_insp.get(f"{SUP}/tasks/{t4_id}", timeout=60).json()
    for rp in det4.get("reports", []):
        if rp["state"] == "open" and rp["dept_id"] == depts["数据资产运营中心"]:
            sess["zhangzekun"].post(f"{SUP}/reports/{rp['id']}/submit", json={"report_status": "已完成", "progress_note": "已完成保供专题监测宽表自动化巡检脚本上线与数据核验。", "progress_pct": 100, "attachments": [make_text_attachment("保供数据巡检核验单.txt", "核心保供指标宽表32张全部通过准点率核验。")]}, timeout=60).raise_for_status()
        elif rp["state"] == "open" and rp["dept_id"] == depts["数字平台架构中心"]:
            sess["gonglihuiqian"].post(f"{SUP}/reports/{rp['id']}/submit", json={"report_status": "推进中", "progress_note": "已排定值班表并完成算力集群双电源切换实测。", "progress_pct": 70}, timeout=60).raise_for_status()
    approve_all_active(sess, t4_id, "report_steps")

    det6 = s_insp.get(f"{SUP}/tasks/{t6_id}", timeout=60).json()
    for rp in det6.get("reports", []):
        if rp["state"] == "open":
            actor_u = "likeyi" if rp["dept_id"] == depts["数据资产运营中心"] else "wangshasha"
            sess[actor_u].post(f"{SUP}/reports/{rp['id']}/submit", json={"report_status": "已完成", "progress_note": "5套基层高频自动汇总报表与数据接口已全部投运并通过试用核验。", "progress_pct": 100}, timeout=60).raise_for_status()
    approve_all_active(sess, t6_id, "report_steps")

    det9 = s_insp.get(f"{SUP}/tasks/{t9_id}", timeout=60).json()
    if det9["stage"] != "archived":
        for rp in det9.get("reports", []):
            if rp["state"] == "open":
                actor_u = "gonglihuiqian" if rp["dept_id"] == depts["数字平台架构中心"] else "caowenzhong"
                sess[actor_u].post(f"{SUP}/reports/{rp['id']}/submit", json={"report_status": "已完成", "progress_note": "统一身份单点登录与数据门户权限同步已全面投运。", "progress_pct": 100, "attachments": [make_text_attachment("统一认证上线验收单.txt", "验收结论：单点登录与组织权限隔离测试100%通过。")]}, timeout=60).raise_for_status()
        approve_all_active(sess, t9_id, "report_steps")
        det9_comp = s_prin.get(f"{SUP}/tasks/{t9_id}", timeout=60).json()
        comp9 = next((st for st in det9_comp.get("completion_steps", []) if st["status"] == "active"), None)
        if comp9:
            s_prin.post(
                f"{SUP}/steps/{comp9['id']}",
                json={"action": "approve", "score": "优秀", "branch_scores": {str(depts["数字平台架构中心"]): "优秀", str(depts["数据资产运营中心"]): "优秀"}, "comment": "按期高质量完成上线，评定优秀标杆。"},
                timeout=60,
            ).raise_for_status()

    det9_after = s_insp.get(f"{SUP}/tasks/{t9_id}", timeout=60).json()
    if not det9_after.get("assessments"):
        rass = s_insp.post(
            f"{SUP}/tasks/{t9_id}/assess",
            data={"note": "项目按期高质量上线，予以通报表扬正向激励备案"},
            files={"file": ("督办通报表扬依据.txt", "渝电司信通督〔2026〕18号：予以专项通报表扬。".encode("utf-8"), "text/plain")},
            timeout=20,
        )
        assert rass.status_code == 201, rass.text
        approve_all_active(sess, t9_id, "steps")

    # ==================== 第二轮拨期（仅在开启测试钩子的联调栈触发本周一 + 今日周期演进） ====================
    if has_test_hooks:
        s_admin.post(f"{SUP}/_cycle", json={"date": MONDAY.isoformat()}, timeout=20).raise_for_status()
        s_admin.post(f"{SUP}/_cycle", json={"date": TODAY.isoformat()}, timeout=20).raise_for_status()

    det7 = s_insp.get(f"{SUP}/tasks/{t7_id}", timeout=60).json()
    rep7_target = None
    for rp in det7.get("reports", []):
        if rp["dept_id"] == depts["数字平台架构中心"]:
            if rp["state"] == "open":
                sess["luosang"].post(f"{SUP}/reports/{rp['id']}/submit", json={"report_status": "推进中", "progress_note": "正在推进中，一切正常", "progress_pct": 30}, timeout=20).raise_for_status()
                rep7_target = rp["id"]
                break
            if rp.get("progress_note") == "正在推进中，一切正常":
                rep7_target = rp["id"]

    if rep7_target:
        det7_chk = s_insp.get(f"{SUP}/tasks/{t7_id}", timeout=60).json()
        has_qc = any(r["id"] == rep7_target and r.get("check") and r["check"].get("has_issue") for r in det7_chk.get("reports", []))
        if not has_qc:
            s_insp.post(f"{SUP}/reports/{rep7_target}/ai-check", json={}, timeout=70)

    cur_month = TODAY.strftime("%Y-%m")
    mr_items = s_insp.get(f"{SUP}/mreports?month={cur_month}", timeout=20).json().get("items", [])
    for target_dept_name, head_u in (("数据资产运营中心", "duanli"), ("数字平台架构中心", "wangjizhe")):
        mr_row = next((m for m in mr_items if m["dept_name"] == target_dept_name), None)
        assert mr_row, f"未找到 {target_dept_name} 的 {cur_month} 期月报"
        mr_det = s_insp.get(f"{SUP}/mreports/{mr_row['id']}", timeout=60).json()
        tbls = mr_det.get("tables", [])
        assert len(tbls) >= 2
        if target_dept_name == "数据资产运营中心" and mr_det.get("status") != "submitted":
            secs = dict(mr_det.get("sections") or {})
            sec_order = mr_det.get("section_order") or list(secs.keys())
            if len(sec_order) >= 1:
                secs[sec_order[0]] = "本月高质量推进人工智能规模化应用推广、实时量测中心与数据中台资产目录治理。"
            if len(sec_order) >= 2:
                secs[sec_order[1]] = "下月重点完成全域数据质量监测阈值调优与知识库语料扩充。"
            sess[head_u].put(f"{SUP}/mreports/{mr_row['id']}", json={"sections": secs, "tables": tbls}, timeout=60).raise_for_status()
            sess[head_u].post(f"{SUP}/mreports/{mr_row['id']}/submit", json={"action": "submit"}, timeout=60).raise_for_status()

    print("FULL REAL-DIRECTORY SEED DONE")


if __name__ == "__main__":
    main()
