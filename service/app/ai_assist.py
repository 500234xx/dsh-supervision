"""督办场景内嵌原位 AI 接口（周期填报起草、月报正文汇编、文档/台账候选抽取）。"""

import datetime
import json
import re

from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.auth_org import (
    _is_inspector,
    _org_map,
    _require_browser,
    _require_inspector,
    _user_member_depts,
)
from app.db import engine
from app.llm import _call_gateway_chat
from app.mreports import (
    _MR_DEFAULT_TEMPLATE,
    _mr_dept_tasks,
    _mr_editable,
    _mr_guard_stats,
    _mr_latest_progress,
    _mr_stats_sentence,
    _mr_template_cfg,
)
from app.tasks_flow import _get_import


async def sup_report_ai_draft(report_id: int, request: Request):
    """原位智能起草本期填报（不跳会话页）：基于任务要求、上期进展与领导新要求
    直接生成结构化草稿回填表单，供责任部门员工核对修改后提交。"""
    name, err = _require_browser(request)
    if err:
        return err
    with engine.connect() as conn:
        r = conn.execute(
            text("SELECT * FROM sup_reports WHERE id = :i"), {"i": report_id}
        ).mappings().first()
        if not r:
            return JSONResponse({"error": "not found"}, 404)
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": r["task_id"]}
        ).mappings().first()
        line = conn.execute(
            text("SELECT * FROM sup_task_depts WHERE task_id = :t AND dept_id = :d"),
            {"t": r["task_id"], "d": r["dept_id"]},
        ).mappings().first()
        if not line or (line["executor"] != name and r["dept_id"] not in _user_member_depts(name) and not _is_inspector(name)):
            return JSONResponse({"error": "forbidden"}, 403)
        prior = conn.execute(
            text(
                "SELECT report_status, progress_note, progress_pct, delay_note, submitted_at"
                " FROM sup_reports WHERE task_id = :t AND dept_id = :d"
                " AND submitted_at IS NOT NULL ORDER BY id DESC LIMIT 2"
            ),
            {"t": r["task_id"], "d": r["dept_id"]},
        ).mappings().all()
        dirs = conn.execute(
            text("SELECT text, author, created_at FROM sup_directives WHERE task_id = :t ORDER BY id DESC LIMIT 2"),
            {"t": r["task_id"]},
        ).mappings().all()
    prior_note = (prior[0]["progress_note"] or "") if prior else ""
    prior_pct = prior[0]["progress_pct"] if prior and prior[0]["progress_pct"] is not None else 40
    dir_txt = dirs[0]["text"] if dirs else ""
    ctx = {
        "title": task["title"],
        "deadline": str(task["deadline"] or ""),
        "accept_criteria": task["accept_criteria"] or "",
        "period": f"{r['period_start']} ~ {r['period_end']}",
        "prior_progress": prior_note,
        "prior_pct": prior_pct,
        "latest_directive": dir_txt,
    }
    raw = _call_gateway_chat(
        "你是国网信通公司重点工作督办填报助手。根据任务内容、完成标准、上期进展和领导最新要求，"
        "起草一段简洁务实、无空话套话的本期工作进展。只返回合法 JSON 对象："
        '{"report_status":"推进中","progress_note":"...","progress_pct":65,"delay_note":""}。',
        json.dumps(ctx, ensure_ascii=False),
    )
    out = None
    if raw:
        m = re.search(r"\{.*\}", raw, re.S)
        if m:
            try:
                parsed = json.loads(m.group(0))
                if isinstance(parsed, dict) and parsed.get("progress_note"):
                    out = {
                        "report_status": parsed.get("report_status") if parsed.get("report_status") in ("推进中", "已完成", "延期", "滞后") else "推进中",
                        "progress_note": str(parsed.get("progress_note") or "").strip(),
                        "progress_pct": parsed.get("progress_pct"),
                        "delay_note": str(parsed.get("delay_note") or "").strip(),
                    }
            except Exception:
                pass
    if not out:
        next_pct = min(95, int((prior_pct or 30) + 15))
        note_parts = [f"围绕「{task['title']}」按计划推进落实"]
        if prior_note:
            note_parts.append(f"接续上期进展（{prior_note[:60]}）完成阶段性核验与推进")
        if dir_txt:
            note_parts.append(f"已对照领导最新要求（{dir_txt[:50]}）逐项落实")
        if task["deadline"]:
            note_parts.append(f"预计按时限（{task['deadline']}）完成阶段目标")
        out = {
            "report_status": "推进中",
            "progress_note": "；".join(note_parts) + "。",
            "progress_pct": next_pct,
            "delay_note": "",
        }
    return {"ok": True, "draft": out}


async def sup_mreport_ai_draft(report_id: int, request: Request):
    """原位自动生成部门月报正文（不跳会话页）：基于本部门当月全部重点任务与最新填报进展，
    直接生成四章正文并保留首章平台直算统计句。"""
    name, err = _require_browser(request)
    if err:
        return err
    with engine.connect() as conn:
        mr = conn.execute(
            text(
                "SELECT m.*, i.month, i.template_id, d.name AS dept_name"
                " FROM sup_mreports m"
                " JOIN sup_mreport_issues i ON i.id = m.issue_id"
                " JOIN departments d ON d.id = m.dept_id"
                " WHERE m.id = :i"
            ),
            {"i": report_id},
        ).mappings().first()
        if not mr:
            return JSONResponse({"error": "not found"}, 404)
        if not _mr_editable(request, mr):
            return JSONResponse({"error": "forbidden"}, 403)
        if mr["status"] == "submitted":
            return JSONResponse({"error": "已提交月报不可编辑"}, 409)
        cfg = _mr_template_cfg(conn, mr["template_id"])
        sec_names = list(cfg.get("sections") or _MR_DEFAULT_TEMPLATE["sections"])
        tasks = _mr_dept_tasks(conn, mr["dept_id"], mr["month"])
        items = []
        for t in tasks:
            prog = _mr_latest_progress(conn, t["id"], mr["dept_id"], mr["month"])
            items.append({
                "title": t["title"],
                "status": t["status"],
                "deadline": str(t["deadline"] or ""),
                "progress_pct": prog["progress_pct"] if prog else None,
                "progress_note": (prog["progress_note"] or t["progress"] or "") if prog else (t["progress"] or ""),
            })
        stats_line = _mr_stats_sentence(conn, mr["dept_id"], mr["month"])
    raw = _call_gateway_chat(
        "你是国网信通公司部门月度工作情况汇报撰写助手。严格基于给定任务进展，按给定章节名生成公文风格、"
        "简练务实的月报正文（首章开头统计句系统会自动拼接，正文无需重复统计句）。"
        f"只返回合法 JSON 对象，键严格为 {json.dumps(sec_names, ensure_ascii=False)}。",
        json.dumps({"dept": mr["dept_name"], "month": mr["month"], "tasks": items}, ensure_ascii=False),
        timeout=30,
    )
    sections = None
    if raw:
        m = re.search(r"\{.*\}", raw, re.S)
        if m:
            try:
                parsed = json.loads(m.group(0))
                if isinstance(parsed, dict) and any(parsed.get(k) for k in sec_names):
                    sections = {k: str(parsed.get(k) or "").strip() for k in sec_names}
            except Exception:
                pass
    if not sections:
        done_lines = [
            f"{idx + 1}. {it['title']}：{it['progress_note'] or '正按节点有序推进'}（状态：{it['status']}）。"
            for idx, it in enumerate(items[:8])
        ]
        plan_lines = [
            f"{idx + 1}. 持续推进「{it['title']}」，力争在 {it['deadline'] or '月底前'} 完成关键节点目标。"
            for idx, it in enumerate([x for x in items if x["status"] != "已完成"][:5])
        ]
        lag_items = [x for x in items if x["status"] in ("延期", "滞后")]
        sections = {}
        for idx, k in enumerate(sec_names):
            if idx == 0:
                sections[k] = "\n".join(done_lines) if done_lines else "各项重点督办工作总体按计划稳步推进。"
            elif "计划" in k:
                sections[k] = "\n".join(plan_lines) if plan_lines else "持续跟进在办重点任务，做好节点督办与材料归档。"
            elif "提醒" in k:
                sections[k] = "请各相关班组重点关注临近时限任务，提前做好跨专业协同与风险排查。"
            else:
                sections[k] = (
                    f"当前存在 {len(lag_items)} 项滞后/延期风险事项（" + "、".join(x["title"][:20] for x in lag_items[:3]) + "），建议加强资源协调与周跟踪。"
                    if lag_items else "当前各项重点任务推进平稳，暂无突出卡点问题。"
                )
    sections = _mr_guard_stats(sections, stats_line, sec_names[0] if sec_names else None)
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE sup_mreports SET sections = :s,"
                " urged_at = NULL,"
                " status = CASE WHEN status = 'draft' THEN 'editing' ELSE status END"
                " WHERE id = :i"
            ),
            {"s": json.dumps(sections, ensure_ascii=False), "i": report_id},
        )
    return {"ok": True, "sections": sections, "stats": stats_line}


async def sup_import_ai_extract(import_id: int, request: Request):
    """原位自动识别纪要/Excel 条目（不跳会话页）：直接将已上传并规整的文档/表格
    抽取为结构化候选任务表并写入 sup_imports，返回给导入抽屉核对入库。"""
    name, err = _require_inspector(request)
    if err:
        return err
    org = _org_map()
    dept_names = [d["name"] for d in org["departments"] if d.get("enabled", True)]
    today = datetime.date.today()
    default_dl = (today + datetime.timedelta(days=21)).isoformat()
    with engine.connect() as conn:
        r = _get_import(conn, import_id, name)
        if not r:
            return JSONResponse({"error": "not found"}, 404)
        cat = conn.execute(
            text("SELECT name, code, config FROM sup_categories WHERE id = :c"),
            {"c": r["category_id"]},
        ).mappings().first()
    norm = json.loads(r["normalized"] or "{}")
    is_doc = isinstance(norm, dict) and norm.get("kind") == "doc"
    sheet_sample = [
        {"sheet": sh.get("sheet"), "headers": sh.get("headers"), "rows": (sh.get("rows") or [])[:15]}
        for sh in (norm[:2] if isinstance(norm, list) else [])
    ]
    prompt_payload = {
        "category": cat["name"] if cat else "",
        "valid_departments": dept_names,
        "today": today.isoformat(),
        "content": (norm.get("text") or "")[:5000] if is_doc else sheet_sample,
    }
    raw = _call_gateway_chat(
        "你是国网信通公司督办立项解析专家。从会议纪要或 Excel 表格中抽取督办任务候选条目（最多 15 条）。"
        "责任部门和配合部门尽量匹配 valid_departments 中的准确名称；提取完成时限（YYYY-MM-DD，未明确则结合语义推算）。"
        '只返回合法 JSON 数组：[{"title":"任务内容","dept_names":["部门名"],"assist_names":[],"assign_date":"YYYY-MM-DD","classify":[],"deadline":"YYYY-MM-DD","status":"推进中"}]。',
        json.dumps(prompt_payload, ensure_ascii=False),
        timeout=18,
    )
    cands = None
    if raw:
        m = re.search(r"\[.*\]", raw, re.S)
        if m:
            try:
                parsed = json.loads(m.group(0))
                if isinstance(parsed, list) and parsed:
                    cands = [
                        {
                            "title": str(c.get("title") or "").strip(),
                            "dept_names": [str(x).strip() for x in (c.get("dept_names") or []) if str(x).strip()],
                            "assist_names": [str(x).strip() for x in (c.get("assist_names") or []) if str(x).strip()],
                            "assign_date": str(c.get("assign_date") or today.isoformat())[:10],
                            "classify": [str(x).strip() for x in (c.get("classify") or []) if str(x).strip()],
                            "deadline": str(c.get("deadline") or default_dl)[:10],
                            "status": c.get("status") if c.get("status") in ("推进中", "已完成", "延期", "滞后") else "推进中",
                        }
                        for c in parsed if isinstance(c, dict) and str(c.get("title") or "").strip()
                    ]
            except Exception:
                cands = None
    if not cands:
        cands = []
        if is_doc:
            for ln in str(norm.get("text") or "").splitlines():
                t = re.sub(r"^\s*([一二三四五六七八九十\d]+[、.．)]|\(\d+\)|[-•])\s*", "", ln.strip())
                if len(t) < 8:
                    continue
                matched_depts = [dn for dn in dept_names if dn in t or (len(dn) >= 3 and dn[:2] in t)]
                dl_m = re.search(r"(20\d{2}[-/.年]\d{1,2}[-/.月]\d{1,2})", t)
                dl = re.sub(r"[/.年月]", "-", dl_m.group(1)).rstrip("-") if dl_m else default_dl
                cands.append({
                    "title": t[:240],
                    "dept_names": matched_depts[:2] or (dept_names[:1] if dept_names else []),
                    "assist_names": [],
                    "assign_date": today.isoformat(),
                    "classify": [],
                    "deadline": dl,
                    "status": "推进中",
                })
                if len(cands) >= 20:
                    break
        elif isinstance(norm, list):
            for sh in norm:
                headers = [str(h or "").strip() for h in (sh.get("headers") or [])]
                idx_title = next((i for i, h in enumerate(headers) if any(k in h for k in ("任务", "事项", "内容", "举措", "工作"))), 0)
                idx_dept = next((i for i, h in enumerate(headers) if any(k in h for k in ("责任部门", "牵头部门", "部门", "中心"))), -1)
                idx_dl = next((i for i, h in enumerate(headers) if any(k in h for k in ("时限", "截止", "完成时间", "计划"))), -1)
                for row in (sh.get("rows") or [])[:50]:
                    title = str(row[idx_title] if idx_title < len(row) else "").strip()
                    if len(title) < 4:
                        continue
                    d_raw = str(row[idx_dept] if 0 <= idx_dept < len(row) else "").strip()
                    d_list = [x.strip() for x in re.split(r"[/,，、\s]+", d_raw) if x.strip()]
                    d_matched = [dn for dn in dept_names if any(dn in x or x in dn for x in d_list)] or (dept_names[:1] if dept_names else [])
                    dl_raw = str(row[idx_dl] if 0 <= idx_dl < len(row) else "").strip()
                    dl_m = re.search(r"20\d{2}-\d{1,2}-\d{1,2}", dl_raw.replace("/", "-").replace(".", "-"))
                    cands.append({
                        "title": title[:240],
                        "dept_names": d_matched[:2],
                        "assist_names": [],
                        "assign_date": today.isoformat(),
                        "classify": [],
                        "deadline": dl_m.group(0) if dl_m else default_dl,
                        "status": "推进中",
                    })
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE sup_imports SET candidates = :c, status = 'candidates' WHERE id = :i"),
            {"c": json.dumps(cands, ensure_ascii=False), "i": import_id},
        )
    return {"ok": True, "count": len(cands), "candidates": cands}

