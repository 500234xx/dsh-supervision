"""智慧督办 2.0 真实名录全边界业务数据种子（100% 幂等）：
使用真实 14 人试用名录（统一口令 Cqep.1234），通过真实 HTTP 接口完整构造：
- 5 大出厂预置任务类别 + 1 个自定义任务类别（含扩展字段）；
- 1 份待督办专责（yikedeng）核定「是否纳入督办」并发布的 AI 会议纪要抽取候选批次；
- 12 条覆盖 1.1 → 1.2 → 2.1 → 2.2 → 2.3 全阶段与全部边界条件的督办任务：
  1) 1.1 未纳入督办（included=False，不计入驾驶舱总数但正常进入部门周月报）；
  2) 1.2a 待部门负责人指派执行人（技术发展部 lidehui 主办 + 通信建设运维中心 liyou 配合，领导指示批示类）；
  3) 1.2b 待一线具体执行人拟定承接方案（liwenxin 主办 + zhouhang 配合，跨部门监管主任 shenzhenghua）；
  4) 1.2c 多领导串行审批 + 同人跨级后置合并（停在主要负责人 heyingchun 全单汇总终审）；
  5) 2.1 在办按周推送待填报 + 与任务 6 双向绑定相似关联（供 liwenxin 测试 AI 润色、传附件与同步关联任务）；
  6) 2.1 多部门「先完免催」（配合通信中心 zhouhang/liyou 已达「本部门已结项」，主办技发部 liwenxin 在办）；
  7) 2.1 全支线均结项汇聚至 heyingchun「四档销项打分」待审卡；
  8) 2.1 四档打分局部退回二审保护（主办安监部 chenyu/wangrui 已锁定「优秀」，配合通信中心 zhouhang 评「未完成」退回整改）；
  9) 主办超期红灯预警（通信中心主办时限 TODAY-3d 触发整单超期 + 敷衍填报「正在推进中，一切正常」命中 AI 质检预警）；
  10) 仅配合滞后黄灯预警（技发部主办时限 TODAY+15d 正常推进，通信中心配合时限 TODAY-2d 独立黄标「配合滞后」）；
  11) 2.2 执行人变更延期申请（liwenxin 提交待监管主任 shenzhenghua 审批）+ heyingchun 双推「最新要求」（待 yikedeng 与执行人知晓）；
  12) 2.3 已按期办结归档标杆任务（评定「优秀」）+ 督办考核归档记录（含依据附件）；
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
    """按审批链顺序逐级签批指定阶段（accept_steps / report_steps）全部当前激活步骤。"""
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
        "一、由技术发展部牵头，数字平台架构中心配合，于2026年12月20日前完成信通千问通用办公技能包在各中心的实操培训与效能评估。"
    )
    doc.add_paragraph(
        "二、由安全监察部负责，通信建设运维中心配合，于2026年12月15日前完成核心通信枢纽站消防联动告警全量抽检。"
    )
    doc.add_paragraph(
        "三、由综合管理部按例开展月度办公用品盘点与节能巡查（常规行政事务，建议不纳入公司级督办统计）。"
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

    # 0. 确保 5 大预置类别 + 1 个自定义任务类别齐全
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
        print(f"[category] created custom category '{custom_cat_name}' (in_cockpit_chart=False) -> #{cats[custom_cat_name]}")
    else:
        cur_custom = next((c for c in cats_list if c["id"] == cats[custom_cat_name]), None)
        if cur_custom and cur_custom.get("in_cockpit_chart") is not False:
            s_insp.patch(
                f"{SUP}/categories/{cats[custom_cat_name]}",
                json={"in_cockpit_chart": False},
                timeout=15,
            ).raise_for_status()
            print(f"[category] updated '{custom_cat_name}' -> in_cockpit_chart=False")

    depts = {
        d["name"]: d["id"]
        for d in s_insp.get(f"{SUP}/depts", timeout=15).json()["departments"]
        if d.get("enabled", True)
    }
    for req_d in ("技术发展部", "通信建设运维中心", "数字平台架构中心", "安全监察部", "综合管理部"):
        assert req_d in depts, f"缺少启用部门 {req_d}，请先执行 demo-org-setup.py"

    # 1. 构造 1 份待督办专责（yikedeng）核定「是否纳入督办」的 AI 纪要候选批次
    imp_filename = "2026年11月信通公司周月例会重点工作部署纪要.docx"
    imp_list = s_insp.get(f"{SUP}/imports", timeout=15).json().get("imports", [])
    if not any(x["filename"] == imp_filename and x["status"] in ("pending", "candidates") for x in imp_list):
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
        cands_payload = [
            {
                "title": "完成信通千问通用办公技能包在各中心的实操培训与效能评估",
                "l1_name": "数智赋能",
                "l2_name": "人工智能",
                "l3_name": "",
                "dept_names": ["技术发展部"],
                "assist_names": ["数字平台架构中心"],
                "assign_date": TODAY.isoformat(),
                "deadline": "2026-12-20",
                "included": True,
                "remark": "纪要第一条重点部署",
            },
            {
                "title": "完成核心通信枢纽站消防联动告警全量抽检",
                "l1_name": "安全生产",
                "l2_name": "安全管理",
                "l3_name": "",
                "dept_names": ["安全监察部"],
                "assist_names": ["通信建设运维中心"],
                "assign_date": TODAY.isoformat(),
                "deadline": "2026-12-15",
                "included": True,
                "remark": "纪要第二条安全硬指标",
            },
            {
                "title": "按例开展月度办公用品盘点与节能巡查",
                "l1_name": "企业治理",
                "l2_name": "综合行政",
                "l3_name": "",
                "dept_names": ["综合管理部"],
                "assist_names": [],
                "assign_date": TODAY.isoformat(),
                "deadline": "",
                "included": False,
                "remark": "常规事务建议不纳入驾驶舱统计",
            },
        ]
        rcand = s_insp.post(f"{SUP}/imports/{imp_id}", json={"candidates": cands_payload}, timeout=15)
        assert rcand.status_code == 200, rcand.text
        print(f"[import] seeded pending review batch #{imp_id} ({imp_filename})")

    raw_existing = s_insp.get(f"{SUP}/tasks", timeout=20).json()["tasks"]
    existing = {t["title"]: t for t in raw_existing}
    existing_by_clean = {}
    for t in raw_existing:
        import re as _re
        clean_t = _re.sub(r"^【[^】]+】\s*", "", t["title"]).strip()
        if clean_t not in existing_by_clean:
            existing_by_clean[clean_t] = t

    def ensure_task(title: str, payload: dict) -> tuple[int, str, bool]:
        if title in existing:
            t = existing[title]
            if payload.get("remark") and t.get("remark") != payload["remark"]:
                s_insp.patch(f"{SUP}/tasks/{t['id']}", json={"remark": payload["remark"]}, timeout=15)
            return t["id"], t["code"], False
        if title in existing_by_clean:
            t = existing_by_clean[title]
            s_insp.patch(
                f"{SUP}/tasks/{t['id']}",
                json={"title": title, "remark": payload.get("remark", t.get("remark") or "")},
                timeout=15,
            ).raise_for_status()
            print(f"[migrated-title] {t['code']} #{t['id']} -> {title}")
            return t["id"], t["code"], False
        r = s_insp.post(f"{SUP}/tasks", json={"title": title, **payload}, timeout=20)
        assert r.status_code == 200, f"create task '{title}' failed: {r.text}"
        b = r.json()
        print(f"[created] {b['code']} #{b['id']} {title}")
        return b["id"], b["code"], True

    # ---------------- Task 1: 立项阶段 · 未纳入督办 (included=False) ----------------
    t1_id, t1_code, t1_new = ensure_task(
        "开展技术发展部常态化科技档案数字化归档整理",
        {
            "category_id": cats["月度目标任务"],
            "l1_cat": "企业治理",
            "l2_cat": "综合行政",
            "l3_cat": "档案整理",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["技术发展部"]],
            "included": False,
            "remark": "立项阶段 · 未纳入驾驶舱督办统计（included=False），自动归集入部门月报主办附表",
        },
    )
    if t1_new:
        sess["lidehui"].post(
            f"{SUP}/tasks/{t1_id}/branches/{depts['技术发展部']}/assign",
            json={"executor": "liwenxin"},
            timeout=15,
        ).raise_for_status()
        sess["liwenxin"].post(
            f"{SUP}/tasks/{t1_id}/branches/{depts['技术发展部']}/plan",
            json={
                "standard": "完成年度立项批复及验收归档目录电子化核验",
                "deadline": (TODAY + datetime.timedelta(days=20)).isoformat(),
                "freq": "monthly",
            },
            timeout=15,
        ).raise_for_status()
        approve_all_active(sess, t1_id, "accept_steps")

    # ---------------- Task 2: 承接阶段 · 待部门负责人指派执行人（领导指示批示任务） ----------------
    ensure_task(
        "迅速开展冬季极端天气通信光缆防冻融特护与隐患复查",
        {
            "category_id": cats["领导指示批示任务"],
            "l1_cat": "电力保供",
            "l2_cat": "通信运维",
            "l3_cat": "防冻融特护",
            "assign_date": TODAY.isoformat(),
            "resp_dept_ids": [depts["技术发展部"]],
            "coop_dept_ids": [depts["通信建设运维中心"]],
            "included": True,
            "remark": "承接阶段 · 待主办与配合部门负责人指派具体执行人（领导指示批示精简字段矩阵）",
        },
    )

    # ---------------- Task 3: 承接阶段 · 待一线执行人拟定承接方案（含任务监管主任 shenzhenghua） ----------------
    t3_id, _, t3_new = ensure_task(
        "组织核心枢纽光传输网双路由倒换实测与应急预案修订",
        {
            "category_id": cats["周月会部署任务"],
            "l1_cat": "电力保供",
            "l2_cat": "应急演练",
            "l3_cat": "双路由倒换",
            "assign_date": TODAY.isoformat(),
            "resp_dept_ids": [depts["技术发展部"]],
            "coop_dept_ids": [depts["通信建设运维中心"]],
            "issue_leaders": ["heyingchun"],
            "included": True,
            "remark": "承接阶段 · 待具体执行人拟定承接方案（含跨部门任务监管主任前置跟进）",
        },
    )
    if t3_new:
        sess["lidehui"].post(
            f"{SUP}/tasks/{t3_id}/branches/{depts['技术发展部']}/assign",
            json={"executor": "liwenxin", "supervisor_head": "shenzhenghua"},
            timeout=15,
        ).raise_for_status()
        sess["liyou"].post(
            f"{SUP}/tasks/{t3_id}/branches/{depts['通信建设运维中心']}/assign",
            json={"executor": "zhouhang"},
            timeout=15,
        ).raise_for_status()

    # ---------------- Task 4: 承接阶段 · 多领导串行审批 + 同人跨级后置合并（待 heyingchun 汇总终审） ----------------
    t4_id, _, t4_new = ensure_task(
        "构建全域数据资产目录与信通千问知识库高质量语料底座",
        {
            "category_id": cats["年度目标任务"],
            "l1_cat": "数智赋能",
            "l2_cat": "数据治理",
            "l3_cat": "语料工程",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_branches": [
                {
                    "dept_id": depts["数字平台架构中心"],
                    "lead_leaders": ["hechuang", "heyingchun"],
                }
            ],
            "coop_branches": [
                {
                    "dept_id": depts["技术发展部"],
                    "lead_leaders": ["hechuang"],
                }
            ],
            "issue_leaders": ["heyingchun"],
            "included": True,
            "remark": "承接阶段 · 多领导串行审批及牵头领导与下达领导同人跨级后置合并终审",
        },
    )
    if t4_new:
        sess["shenzhenghua"].post(
            f"{SUP}/tasks/{t4_id}/branches/{depts['数字平台架构中心']}/assign",
            json={"executor": "linjing"},
            timeout=15,
        ).raise_for_status()
        sess["lidehui"].post(
            f"{SUP}/tasks/{t4_id}/branches/{depts['技术发展部']}/assign",
            json={"executor": "liwenxin"},
            timeout=15,
        ).raise_for_status()
        ddl4 = (TODAY + datetime.timedelta(days=28)).isoformat()
        sess["linjing"].post(
            f"{SUP}/tasks/{t4_id}/branches/{depts['数字平台架构中心']}/plan",
            json={"standard": "梳理不少于120份制度标准形成结构化高质量知识语料库", "deadline": ddl4, "freq": "monthly"},
            timeout=15,
        ).raise_for_status()
        sess["liwenxin"].post(
            f"{SUP}/tasks/{t4_id}/branches/{depts['技术发展部']}/plan",
            json={"standard": "输出科技标准分类映射规则与元数据质检清单", "deadline": ddl4, "freq": "monthly"},
            timeout=15,
        ).raise_for_status()
        # 仅签批支线步骤（shenzhenghua, lidehui, hechuang），保留 heyingchun 全单汇总终审待办！
        for actor_u in ("shenzhenghua", "lidehui", "hechuang"):
            det4 = sess[actor_u].get(f"{SUP}/tasks/{t4_id}", timeout=15).json()
            for st in det4["accept_steps"]:
                if st["status"] == "active" and st["approver"] == actor_u and st["dept_id"] is not None:
                    sess[actor_u].post(f"{SUP}/steps/{st['id']}", json={"action": "approve"}, timeout=15).raise_for_status()

    # ---------------- Task 6: 推进阶段 · 多部门「先完免催」（自定义类别 #6） ----------------
    t6_id, t6_code, t6_new = ensure_task(
        "迎峰度冬信通核心机房AI巡检联动与专线保障攻坚",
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
            "remark": "推进阶段 · 多部门先完免催（配合支线已结项免催报，自定义类别不计入驾驶舱环图）",
        },
    )
    if t6_new:
        sess["lidehui"].post(
            f"{SUP}/tasks/{t6_id}/branches/{depts['技术发展部']}/assign",
            json={"executor": "liwenxin"},
            timeout=15,
        ).raise_for_status()
        sess["liyou"].post(
            f"{SUP}/tasks/{t6_id}/branches/{depts['通信建设运维中心']}/assign",
            json={"executor": "zhouhang"},
            timeout=15,
        ).raise_for_status()
        sess["liwenxin"].post(
            f"{SUP}/tasks/{t6_id}/branches/{depts['技术发展部']}/plan",
            json={
                "standard": "完成核心机房温湿度与双电源AI视觉告警模型联调上线",
                "deadline": (TODAY + datetime.timedelta(days=14)).isoformat(),
                "freq": "weekly",
            },
            timeout=15,
        ).raise_for_status()
        sess["zhouhang"].post(
            f"{SUP}/tasks/{t6_id}/branches/{depts['通信建设运维中心']}/plan",
            json={
                "standard": "完成全部特保站点汇聚专线双路由测试与备纤核验",
                "deadline": (TODAY + datetime.timedelta(days=10)).isoformat(),
                "freq": "weekly",
            },
            timeout=15,
        ).raise_for_status()
        approve_all_active(sess, t6_id, "accept_steps")

    # ---------------- Task 5: 推进阶段 · 在办周报待填报 + 与 Task 6 双向关联 ----------------
    t5_id, t5_code, t5_new = ensure_task(
        "完成信通千问大模型分档网关压测与推理时延优化",
        {
            "category_id": cats["周月会部署任务"],
            "l1_cat": "数智赋能",
            "l2_cat": "人工智能",
            "l3_cat": "模型网关",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["技术发展部"]],
            "coop_dept_ids": [depts["数字平台架构中心"]],
            "issue_leaders": ["heyingchun"],
            "included": True,
            "remark": "推进阶段 · 本周待周期填报，支持智能润色对比预览与同源关联任务一键同步更新",
        },
    )
    if t5_new:
        sess["lidehui"].post(
            f"{SUP}/tasks/{t5_id}/branches/{depts['技术发展部']}/assign",
            json={"executor": "liwenxin"},
            timeout=15,
        ).raise_for_status()
        sess["shenzhenghua"].post(
            f"{SUP}/tasks/{t5_id}/branches/{depts['数字平台架构中心']}/assign",
            json={"executor": "linjing"},
            timeout=15,
        ).raise_for_status()
        ddl5 = (TODAY + datetime.timedelta(days=12)).isoformat()
        sess["liwenxin"].post(
            f"{SUP}/tasks/{t5_id}/branches/{depts['技术发展部']}/plan",
            json={
                "standard": "完成50并发推理压测与minimal思考档位配置，P95首包响应<3秒",
                "deadline": ddl5,
                "freq": "weekly",
                "similar_codes": [t6_code],
            },
            timeout=15,
        ).raise_for_status()
        sess["linjing"].post(
            f"{SUP}/tasks/{t5_id}/branches/{depts['数字平台架构中心']}/plan",
            json={
                "standard": "完成容器网关连接池参数调优与监控指标接入",
                "deadline": ddl5,
                "freq": "weekly",
            },
            timeout=15,
        ).raise_for_status()
        approve_all_active(sess, t5_id, "accept_steps")
    # 幂等确保 Task 5 <-> Task 6 双向关联
    sess["liwenxin"].post(f"{SUP}/tasks/{t5_id}/links", json={"other_code": t6_code}, timeout=15)

    # ---------------- Task 7: 推进收口 · 全支线已完成 -> 待 heyingchun 四档销项评定 ----------------
    t7_id, _, t7_new = ensure_task(
        "全面建成基层班组数字减负工具箱与公文智能核验服务",
        {
            "category_id": cats["“1388”“235”落地举措"],
            "l1_cat": "数智赋能",
            "l2_cat": "基层减负",
            "l3_cat": "办公工具箱",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["数字平台架构中心"]],
            "coop_dept_ids": [depts["技术发展部"]],
            "issue_leaders": ["heyingchun"],
            "included": True,
            "remark": "推进收口 · 主办与配合支线均已结项，待下达领导开展四档销项评定",
        },
    )
    if t7_new:
        sess["shenzhenghua"].post(
            f"{SUP}/tasks/{t7_id}/branches/{depts['数字平台架构中心']}/assign",
            json={"executor": "linjing"},
            timeout=15,
        ).raise_for_status()
        sess["lidehui"].post(
            f"{SUP}/tasks/{t7_id}/branches/{depts['技术发展部']}/assign",
            json={"executor": "liwenxin"},
            timeout=15,
        ).raise_for_status()
        ddl7 = (TODAY + datetime.timedelta(days=7)).isoformat()
        sess["linjing"].post(
            f"{SUP}/tasks/{t7_id}/branches/{depts['数字平台架构中心']}/plan",
            json={"standard": "上线GB/T 9704公文体检与新旧制度差异比对等4项MCP工具", "deadline": ddl7, "freq": "weekly"},
            timeout=15,
        ).raise_for_status()
        sess["liwenxin"].post(
            f"{SUP}/tasks/{t7_id}/branches/{depts['技术发展部']}/plan",
            json={"standard": "编制6套通用业务技能规程并完成准确率评测", "deadline": ddl7, "freq": "weekly"},
            timeout=15,
        ).raise_for_status()
        approve_all_active(sess, t7_id, "accept_steps")

    # ---------------- Task 8: 推进整改 · 四档局部退回边界（安监部锁定「优秀」，通信中心「未完成」退回整改） ----------------
    t8_id, _, t8_new = ensure_task(
        "开展全公司办公终端弱口令清零与内网边界策略核查",
        {
            "category_id": cats["周月会部署任务"],
            "l1_cat": "安全生产",
            "l2_cat": "网络安全",
            "l3_cat": "边界核查",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["安全监察部"]],
            "coop_dept_ids": [depts["通信建设运维中心"]],
            "issue_leaders": ["heyingchun"],
            "included": True,
            "remark": "推进整改 · 销项四档局部退回（主办首轮评优秀已锁定，配合评未完成退回整改并预填上轮进展）",
        },
    )
    if t8_new:
        sess["chenyu"].post(
            f"{SUP}/tasks/{t8_id}/branches/{depts['安全监察部']}/assign",
            json={"executor": "wangrui"},
            timeout=15,
        ).raise_for_status()
        sess["liyou"].post(
            f"{SUP}/tasks/{t8_id}/branches/{depts['通信建设运维中心']}/assign",
            json={"executor": "zhouhang"},
            timeout=15,
        ).raise_for_status()
        ddl8 = (TODAY + datetime.timedelta(days=9)).isoformat()
        sess["wangrui"].post(
            f"{SUP}/tasks/{t8_id}/branches/{depts['安全监察部']}/plan",
            json={"standard": "完成全员终端基线扫描与弱口令100%闭环清零", "deadline": ddl8, "freq": "weekly"},
            timeout=15,
        ).raise_for_status()
        sess["zhouhang"].post(
            f"{SUP}/tasks/{t8_id}/branches/{depts['通信建设运维中心']}/plan",
            json={"standard": "完成各汇聚站点防火墙ACL冗余策略清理与复测报告", "deadline": ddl8, "freq": "weekly"},
            timeout=15,
        ).raise_for_status()
        approve_all_active(sess, t8_id, "accept_steps")

    # ---------------- Task 9: 主办超期红灯预警（TODAY - 3d）+ 敷衍填报命中 AI 质检 ----------------
    t9_id, _, t9_new = ensure_task(
        "完成老旧配电通信接入网隐患台账治理与光缆纤芯普查",
        {
            "category_id": cats["月度目标任务"],
            "l1_cat": "电力保供",
            "l2_cat": "设备检修",
            "l3_cat": "纤芯普查",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["通信建设运维中心"]],
            "coop_dept_ids": [depts["安全监察部"]],
            "included": True,
            "remark": "推进预警 · 主办超期红灯预警，且周期填报触发质量诊断提醒",
        },
    )
    if t9_new:
        sess["liyou"].post(
            f"{SUP}/tasks/{t9_id}/branches/{depts['通信建设运维中心']}/assign",
            json={"executor": "zhouhang"},
            timeout=15,
        ).raise_for_status()
        sess["chenyu"].post(
            f"{SUP}/tasks/{t9_id}/branches/{depts['安全监察部']}/assign",
            json={"executor": "wangrui"},
            timeout=15,
        ).raise_for_status()
        sess["zhouhang"].post(
            f"{SUP}/tasks/{t9_id}/branches/{depts['通信建设运维中心']}/plan",
            json={
                "standard": "完成38条老旧配电光缆纤芯衰耗实测与隐患整改闭环",
                "deadline": (TODAY - datetime.timedelta(days=3)).isoformat(),
                "freq": "weekly",
            },
            timeout=15,
        ).raise_for_status()
        sess["wangrui"].post(
            f"{SUP}/tasks/{t9_id}/branches/{depts['安全监察部']}/plan",
            json={
                "standard": "配合开展现场作业安全督查与高风险工序旁站",
                "deadline": (TODAY + datetime.timedelta(days=10)).isoformat(),
                "freq": "weekly",
            },
            timeout=15,
        ).raise_for_status()
        approve_all_active(sess, t9_id, "accept_steps")

    # ---------------- Task 10: 仅配合滞后黄灯预警（主办 TODAY+15d 正常，配合 TODAY-2d 滞后） ----------------
    t10_id, _, t10_new = ensure_task(
        "推进新一代应急通信指挥车卫星链路入网联调",
        {
            "category_id": cats["周月会部署任务"],
            "l1_cat": "安全生产",
            "l2_cat": "运行管理",
            "l3_cat": "卫星通信",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["技术发展部"]],
            "coop_dept_ids": [depts["通信建设运维中心"]],
            "issue_leaders": ["heyingchun"],
            "included": True,
            "remark": "推进预警 · 仅配合支线超期滞后（主办正常推进，独立标记配合滞后预警）",
        },
    )
    if t10_new:
        sess["lidehui"].post(
            f"{SUP}/tasks/{t10_id}/branches/{depts['技术发展部']}/assign",
            json={"executor": "liwenxin"},
            timeout=15,
        ).raise_for_status()
        sess["liyou"].post(
            f"{SUP}/tasks/{t10_id}/branches/{depts['通信建设运维中心']}/assign",
            json={"executor": "zhouhang"},
            timeout=15,
        ).raise_for_status()
        sess["liwenxin"].post(
            f"{SUP}/tasks/{t10_id}/branches/{depts['技术发展部']}/plan",
            json={
                "standard": "完成卫星车载终端协议适配与指挥调度大厅视音频联调",
                "deadline": (TODAY + datetime.timedelta(days=15)).isoformat(),
                "freq": "weekly",
            },
            timeout=15,
        ).raise_for_status()
        sess["zhouhang"].post(
            f"{SUP}/tasks/{t10_id}/branches/{depts['通信建设运维中心']}/plan",
            json={
                "standard": "完成车载天线馈线防水加固及基站频点入网核准",
                "deadline": (TODAY - datetime.timedelta(days=2)).isoformat(),
                "freq": "weekly",
            },
            timeout=15,
        ).raise_for_status()
        approve_all_active(sess, t10_id, "accept_steps")

    # ---------------- Task 11: 变更阶段 · 在途变更申请（liwenxin -> shenzhenghua 待审）+ 双推领导最新要求 ----------------
    t11_id, _, t11_new = ensure_task(
        "升级电力监控系统网络安全态势感知探针与告警联动",
        {
            "category_id": cats["周月会部署任务"],
            "l1_cat": "安全生产",
            "l2_cat": "网络安全",
            "l3_cat": "态势感知",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["技术发展部"]],
            "coop_dept_ids": [depts["安全监察部"]],
            "issue_leaders": ["heyingchun"],
            "included": True,
            "remark": "变更阶段 · 执行人发起时限变更申请待任务监管主任签批，并含领导双推最新工作要求",
        },
    )
    if t11_new:
        sess["lidehui"].post(
            f"{SUP}/tasks/{t11_id}/branches/{depts['技术发展部']}/assign",
            json={"executor": "liwenxin", "supervisor_head": "shenzhenghua"},
            timeout=15,
        ).raise_for_status()
        sess["chenyu"].post(
            f"{SUP}/tasks/{t11_id}/branches/{depts['安全监察部']}/assign",
            json={"executor": "wangrui"},
            timeout=15,
        ).raise_for_status()
        ddl11 = (TODAY + datetime.timedelta(days=11)).isoformat()
        sess["liwenxin"].post(
            f"{SUP}/tasks/{t11_id}/branches/{depts['技术发展部']}/plan",
            json={"standard": "完成12套核心节点探针特征库升级与误报率压降", "deadline": ddl11, "freq": "weekly"},
            timeout=15,
        ).raise_for_status()
        sess["wangrui"].post(
            f"{SUP}/tasks/{t11_id}/branches/{depts['安全监察部']}/plan",
            json={"standard": "完成告警联动处置闭环演练与合规复核", "deadline": ddl11, "freq": "weekly"},
            timeout=15,
        ).raise_for_status()
        approve_all_active(sess, t11_id, "accept_steps")

        # 发起执行人变更申请（当前停留在任务监管主任 shenzhenghua 待审）
        sess["liwenxin"].post(
            f"{SUP}/tasks/{t11_id}/changes",
            json={
                "dept_id": depts["技术发展部"],
                "new_deadline": (TODAY + datetime.timedelta(days=21)).isoformat(),
                "reason": "需配合省调安全Ⅲ区周末联合检修窗口实施探针热升级，申请顺延10天完成最终压测",
                "attachments": [
                    make_text_attachment("检修窗口排期沟通纪要.txt", "省调检修窗口批复单号：CQ-2026-1128，定于下周末凌晨01:00-05:00割接。")
                ],
            },
            timeout=15,
        ).raise_for_status()

        # 主要负责人 heyingchun 下达最新要求 -> 双推至 yikedeng + liwenxin + wangrui 待办
        s_prin.post(
            f"{SUP}/tasks/{t11_id}/directives",
            json={"note": "请技发部与安监部联合开展态势感知探针漏报率实测，本周五前报送阶段实绩数据。"},
            timeout=15,
        ).raise_for_status()

    # ---------------- Task 12: 考核与归档 · 已按期归档标杆任务（评「优秀」）+ 任务考核归档记录 ----------------
    t12_id, _, t12_new = ensure_task(
        "建成信通分公司统一身份认证与云桌面安全接入基线",
        {
            "category_id": cats["年度目标任务"],
            "l1_cat": "数智赋能",
            "l2_cat": "平台建设",
            "l3_cat": "统一认证",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["技术发展部"]],
            "coop_dept_ids": [depts["通信建设运维中心"]],
            "issue_leaders": ["heyingchun"],
            "included": True,
            "remark": "考核与归档 · 按期高质量办结归档（评定优秀），并附任务考核备案记录",
        },
    )
    if t12_new:
        sess["lidehui"].post(
            f"{SUP}/tasks/{t12_id}/branches/{depts['技术发展部']}/assign",
            json={"executor": "liwenxin"},
            timeout=15,
        ).raise_for_status()
        sess["liyou"].post(
            f"{SUP}/tasks/{t12_id}/branches/{depts['通信建设运维中心']}/assign",
            json={"executor": "zhouhang"},
            timeout=15,
        ).raise_for_status()
        ddl12 = (TODAY + datetime.timedelta(days=5)).isoformat()
        sess["liwenxin"].post(
            f"{SUP}/tasks/{t12_id}/branches/{depts['技术发展部']}/plan",
            json={"standard": "实现ISC单点登录与信通千问全栈免密贯通，切换可用率99.99%", "deadline": ddl12, "freq": "weekly"},
            timeout=15,
        ).raise_for_status()
        sess["zhouhang"].post(
            f"{SUP}/tasks/{t12_id}/branches/{depts['通信建设运维中心']}/plan",
            json={"standard": "完成内网反向代理与SSL证书高可用负载配置", "deadline": ddl12, "freq": "weekly"},
            timeout=15,
        ).raise_for_status()
        approve_all_active(sess, t12_id, "accept_steps")

    # ==================== 第一轮拨期（上周一）：推进历史完成、先完免催、四档打分与局部退回 ====================
    rc_prev = s_admin.post(f"{SUP}/_cycle", json={"date": LAST_MONDAY.isoformat()}, timeout=20)
    assert rc_prev.status_code == 200, f"_cycle LAST_MONDAY failed (需开启 DSH_SUPERVISION_TEST_HOOKS=1): {rc_prev.text}"

    # Task 6（先完免催）：上周通信中心（配合）提交「已完成」并审结进入 line_completed；技发部（主办）提交阶段推进中(65%)
    det6 = s_insp.get(f"{SUP}/tasks/{t6_id}", timeout=15).json()
    for rp in det6.get("reports", []):
        if rp["state"] == "open" and rp["dept_id"] == depts["通信建设运维中心"]:
            sess["zhouhang"].post(
                f"{SUP}/reports/{rp['id']}/submit",
                json={
                    "report_status": "已完成",
                    "progress_note": "已完成18座特保站点汇聚专线双路由实测与备纤核验，误码率全优。",
                    "progress_pct": 100,
                    "attachments": [make_text_attachment("专线双路由实测台账.txt", "18座站点双路由自动切换耗时均<35ms，全部合格。")],
                },
                timeout=15,
            ).raise_for_status()
        elif rp["state"] == "open" and rp["dept_id"] == depts["技术发展部"]:
            sess["liwenxin"].post(
                f"{SUP}/reports/{rp['id']}/submit",
                json={
                    "report_status": "推进中",
                    "progress_note": "已完成核心机房AI巡检模型部署与8路视频流接入联调。",
                    "progress_pct": 65,
                },
                timeout=15,
            ).raise_for_status()
    approve_all_active(sess, t6_id, "report_steps")

    # Task 7（全支线完成 -> 待 heyingchun 四档打分）
    det7 = s_insp.get(f"{SUP}/tasks/{t7_id}", timeout=15).json()
    for rp in det7.get("reports", []):
        if rp["state"] == "open":
            actor_u = "linjing" if rp["dept_id"] == depts["数字平台架构中心"] else "liwenxin"
            sess[actor_u].post(
                f"{SUP}/reports/{rp['id']}/submit",
                json={
                    "report_status": "已完成",
                    "progress_note": "已全部完成办公MCP工具与6套标准技能上架验证并通过实测。",
                    "progress_pct": 100,
                },
                timeout=15,
            ).raise_for_status()
    approve_all_active(sess, t7_id, "report_steps")

    # Task 8（局部四档退回：安监部评「优秀」锁定，通信中心评「未完成」退回整改）
    det8 = s_insp.get(f"{SUP}/tasks/{t8_id}", timeout=15).json()
    if not any(ln.get("score") == "优秀" for ln in det8.get("lines", [])):
        for rp in det8.get("reports", []):
            if rp["state"] == "open":
                actor_u = "wangrui" if rp["dept_id"] == depts["安全监察部"] else "zhouhang"
                sess[actor_u].post(
                    f"{SUP}/reports/{rp['id']}/submit",
                    json={
                        "report_status": "已完成",
                        "progress_note": "已完成弱口令排查清理与策略核对。",
                        "progress_pct": 100,
                    },
                    timeout=15,
                ).raise_for_status()
        approve_all_active(sess, t8_id, "report_steps")
        det8_comp = s_prin.get(f"{SUP}/tasks/{t8_id}", timeout=15).json()
        comp8 = next((st for st in det8_comp.get("completion_steps", []) if st["status"] == "active"), None)
        if comp8:
            s_prin.post(
                f"{SUP}/steps/{comp8['id']}",
                json={
                    "action": "approve",
                    "score": "未完成",
                    "branch_scores": {
                        str(depts["安全监察部"]): "优秀",
                        str(depts["通信建设运维中心"]): "未完成",
                    },
                    "comment": "安全监察部终端清零扎实评定优秀；通信中心尚缺2座变电站汇聚交换机ACL复测记录，退回补充整改。",
                },
                timeout=15,
            ).raise_for_status()

    # Task 10（配合滞后预警）：技发部主办提交正常推进 75% 并审结
    det10 = s_insp.get(f"{SUP}/tasks/{t10_id}", timeout=15).json()
    for rp in det10.get("reports", []):
        if rp["state"] == "open" and rp["dept_id"] == depts["技术发展部"]:
            sess["liwenxin"].post(
                f"{SUP}/reports/{rp['id']}/submit",
                json={
                    "report_status": "推进中",
                    "progress_note": "已完成应急指挥车卫星调制解调器协议对接与大厅联调，进度75%。",
                    "progress_pct": 75,
                },
                timeout=15,
            ).raise_for_status()
    approve_all_active(sess, t10_id, "report_steps")

    # Task 12（已归档标杆 + 2.3 督办考核）
    det12 = s_insp.get(f"{SUP}/tasks/{t12_id}", timeout=15).json()
    if det12["stage"] != "archived":
        for rp in det12.get("reports", []):
            if rp["state"] == "open":
                actor_u = "liwenxin" if rp["dept_id"] == depts["技术发展部"] else "zhouhang"
                sess[actor_u].post(
                    f"{SUP}/reports/{rp['id']}/submit",
                    json={
                        "report_status": "已完成",
                        "progress_note": "统一身份认证与云桌面免密基线已全量投运，实测切换成功率100%。",
                        "progress_pct": 100,
                        "attachments": [make_text_attachment("统一认证投运验收单.txt", "验收结论：14个演示与生产席位全部通过SSO单点核验。")],
                    },
                    timeout=15,
                ).raise_for_status()
        approve_all_active(sess, t12_id, "report_steps")
        det12_comp = s_prin.get(f"{SUP}/tasks/{t12_id}", timeout=15).json()
        comp12 = next((st for st in det12_comp.get("completion_steps", []) if st["status"] == "active"), None)
        if comp12:
            s_prin.post(
                f"{SUP}/steps/{comp12['id']}",
                json={
                    "action": "approve",
                    "score": "优秀",
                    "branch_scores": {
                        str(depts["技术发展部"]): "优秀",
                        str(depts["通信建设运维中心"]): "优秀",
                    },
                    "comment": "提前高标准达成全栈统一认证，评定优秀标杆。",
                },
                timeout=15,
            ).raise_for_status()

    det12_after = s_insp.get(f"{SUP}/tasks/{t12_id}", timeout=15).json()
    if not det12_after.get("assessments"):
        rass = s_insp.post(
            f"{SUP}/tasks/{t12_id}/assess",
            data={"note": "项目按期高质量投运，依据专项激励办法予以通报表扬考核备案"},
            files={"file": ("督办通报表扬考核依据.txt", "渝电司信通督〔2026〕18号：予以专项正向考核激励。".encode("utf-8"), "text/plain")},
            timeout=20,
        )
        assert rass.status_code == 201, rass.text
        approve_all_active(sess, t12_id, "steps")

    # ---------------- Task 13: 双主办 + 双配合跨分管领导协同 + 中途修改演练 ----------------
    t13_id, _, t13_new = ensure_task(
        "建设全域信通设备数字孪生台账与跨专业告警闭环机制",
        {
            "category_id": cats["年度目标任务"],
            "l1_cat": "数智赋能",
            "l2_cat": "平台建设",
            "l3_cat": "数字孪生",
            "assign_date": LAST_MONDAY.isoformat(),
            "resp_dept_ids": [depts["技术发展部"], depts["数字平台架构中心"]],
            "coop_dept_ids": [depts["通信建设运维中心"], depts["安全监察部"]],
            "issue_leaders": ["heyingchun"],
            "included": True,
            "remark": "多主多配与中途调整演练 · 双主办（技发部+平台中心）+ 双配合（通信中心+安监部先完免催），支持专责实测中途增删协办部门、改派经办人与取主办最晚时限",
        },
    )
    if t13_new:
        sess["lidehui"].post(
            f"{SUP}/tasks/{t13_id}/branches/{depts['技术发展部']}/assign",
            json={"executor": "liwenxin"},
            timeout=15,
        ).raise_for_status()
        sess["shenzhenghua"].post(
            f"{SUP}/tasks/{t13_id}/branches/{depts['数字平台架构中心']}/assign",
            json={"executor": "linjing"},
            timeout=15,
        ).raise_for_status()
        sess["liyou"].post(
            f"{SUP}/tasks/{t13_id}/branches/{depts['通信建设运维中心']}/assign",
            json={"executor": "zhouhang"},
            timeout=15,
        ).raise_for_status()
        sess["chenyu"].post(
            f"{SUP}/tasks/{t13_id}/branches/{depts['安全监察部']}/assign",
            json={"executor": "wangrui"},
            timeout=15,
        ).raise_for_status()
        ddl13_a = (TODAY + datetime.timedelta(days=18)).isoformat()
        ddl13_b = (TODAY + datetime.timedelta(days=22)).isoformat()
        sess["liwenxin"].post(
            f"{SUP}/tasks/{t13_id}/branches/{depts['技术发展部']}/plan",
            json={"standard": "完成核心机房与传输网元数字孪生模型标准字典及主数据贯通", "deadline": ddl13_a, "freq": "weekly"},
            timeout=15,
        ).raise_for_status()
        sess["linjing"].post(
            f"{SUP}/tasks/{t13_id}/branches/{depts['数字平台架构中心']}/plan",
            json={"standard": "建成跨专业告警统一汇聚总线与可视化拓扑联动看板", "deadline": ddl13_b, "freq": "weekly"},
            timeout=15,
        ).raise_for_status()
        sess["zhouhang"].post(
            f"{SUP}/tasks/{t13_id}/branches/{depts['通信建设运维中心']}/plan",
            json={"standard": "完成光传输网告警采集接口映射联调", "deadline": ddl13_a, "freq": "weekly"},
            timeout=15,
        ).raise_for_status()
        sess["wangrui"].post(
            f"{SUP}/tasks/{t13_id}/branches/{depts['安全监察部']}/plan",
            json={"standard": "完成模型接口访问控制策略与脱敏合规审查", "deadline": ddl13_a, "freq": "weekly"},
            timeout=15,
        ).raise_for_status()
        approve_all_active(sess, t13_id, "accept_steps")
        s_admin.post(f"{SUP}/_cycle", json={"date": LAST_MONDAY.isoformat()}, timeout=20).raise_for_status()
        det13 = s_insp.get(f"{SUP}/tasks/{t13_id}", timeout=15).json()
        for rp in det13.get("reports", []):
            if rp["state"] != "open":
                continue
            if rp["dept_id"] == depts["安全监察部"]:
                sess["wangrui"].post(
                    f"{SUP}/reports/{rp['id']}/submit",
                    json={"report_status": "已完成", "progress_note": "已完成安全边界与接口脱敏策略审查备案，本配合支线先行结项。", "progress_pct": 100},
                    timeout=15,
                ).raise_for_status()
            elif rp["dept_id"] == depts["技术发展部"]:
                sess["liwenxin"].post(
                    f"{SUP}/reports/{rp['id']}/submit",
                    json={"report_status": "推进中", "progress_note": "已完成8类核心网元数字孪生主数据映射（完成率65%）。", "progress_pct": 65},
                    timeout=15,
                ).raise_for_status()
        approve_all_active(sess, t13_id, "report_steps")

    # ==================== 第二轮拨期（本周一 + 今日）：生成本周待填报单并刷新超期/配合滞后标记 ====================
    s_admin.post(f"{SUP}/_cycle", json={"date": MONDAY.isoformat()}, timeout=20).raise_for_status()
    s_admin.post(f"{SUP}/_cycle", json={"date": TODAY.isoformat()}, timeout=20).raise_for_status()

    # Task 9（主办超期红灯）：zhouhang 提交敷衍填报「正在推进中，一切正常」并触发 AI 质检预警
    det9 = s_insp.get(f"{SUP}/tasks/{t9_id}", timeout=15).json()
    rep9_target = None
    for rp in det9.get("reports", []):
        if rp["dept_id"] == depts["通信建设运维中心"]:
            if rp["state"] == "open":
                sess["zhouhang"].post(
                    f"{SUP}/reports/{rp['id']}/submit",
                    json={
                        "report_status": "推进中",
                        "progress_note": "正在推进中，一切正常",
                        "progress_pct": 30,
                    },
                    timeout=20,
                ).raise_for_status()
                rep9_target = rp["id"]
                break
            if rp.get("progress_note") == "正在推进中，一切正常":
                rep9_target = rp["id"]

    if rep9_target:
        det9_chk = s_insp.get(f"{SUP}/tasks/{t9_id}", timeout=15).json()
        has_qc = any(
            r["id"] == rep9_target and r.get("check") and r["check"].get("has_issue")
            for r in det9_chk.get("reports", [])
        )
        if not has_qc:
            qc_res = s_insp.post(f"{SUP}/reports/{rep9_target}/ai-check", json={}, timeout=70)
            print(f"[ai-check] report #{rep9_target} -> {qc_res.status_code} {qc_res.text[:140]}")

    # ==================== 发起当月周月报期次并核验双附表（主办 + 配合） ====================
    cur_month = TODAY.strftime("%Y-%m")
    r_mr = s_insp.post(f"{SUP}/mreport/issues", json={"month": cur_month}, timeout=20)
    assert r_mr.status_code in (200, 409), f"mreport issue failed: {r_mr.text}"

    mr_items = s_insp.get(f"{SUP}/mreports?month={cur_month}", timeout=15).json().get("items", [])
    for target_dept_name in ("技术发展部", "通信建设运维中心"):
        mr_row = next((m for m in mr_items if m["dept_name"] == target_dept_name), None)
        assert mr_row, f"未找到 {target_dept_name} 的 {cur_month} 期月报"
        mr_det = s_insp.get(f"{SUP}/mreports/{mr_row['id']}", timeout=15).json()
        tbls = mr_det.get("tables", [])
        assert len(tbls) >= 2, f"{target_dept_name} 月报缺少主办/配合双附表"
        if target_dept_name == "通信建设运维中心" and mr_det.get("status") != "submitted":
            # 保存双附表与简要汇报正文并由主任 liyou 正式提交（形成 1/10 已提交真实对照）
            secs = dict(mr_det.get("sections") or {})
            sec_order = mr_det.get("section_order") or list(secs.keys())
            if len(sec_order) >= 1:
                secs[sec_order[0]] = (secs.get(sec_order[0]) or "") + "\n一、电力保供与通信运维：高质量完成汇聚专线双路由实测与统一认证反向代理负载上线。"
            if len(sec_order) >= 2:
                secs[sec_order[1]] = "持续推进冬季防冻融特护与配电通信接入网隐患消缺闭环。"
            sess["liyou"].put(
                f"{SUP}/mreports/{mr_row['id']}",
                json={"sections": secs, "tables": tbls},
                timeout=15,
            ).raise_for_status()
            sess["liyou"].post(
                f"{SUP}/mreports/{mr_row['id']}/submit",
                json={"action": "submit"},
                timeout=15,
            ).raise_for_status()
            print(f"[mreport] submitted {cur_month} {target_dept_name} by liyou")
        print(
            f"[mreport] {cur_month} {target_dept_name}: "
            f"主办表 {len(tbls[0].get('rows', []))} 项, 配合表 {len(tbls[1].get('rows', []))} 项"
        )

    print("FULL 12-TASK EDGE-CASE SEED DONE")


if __name__ == "__main__":
    main()
