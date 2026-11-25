"""督办场景两级驾驶舱统计、图表、智能问数与台账 Excel 导出。"""

import calendar as _cal
import datetime
import io
import json
import os
import re
import urllib.parse

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import text

from app.auth_org import (
    _inspectors,
    _is_admin,
    _is_inspector,
    _is_principal,
    _is_sup_admin,
    _my_dept_roles,
    _my_head_depts,
    _my_leader_depts,
    _org_map,
    _platform_directory,
    _require_inspector,
    _require_user,
    _user_member_depts,
)
from app.db import _safe_date, engine
from app.llm import _call_gateway_chat
from app.tasks_flow import (
    SUP_FIELDS,
    _line_people,
    _my_todos,
    _resp_lines,
    _task_lines,
    _task_out,
    _task_visible,
)


def sup_stats(request: Request):
    """顶部数字（S13）：当前用户可见范围统计，未纳入督办
    （included=false）一律不计。计数由后端算，筛选 id 集返回
    给前端做点击过滤；各启用类别给本期上报率。"""
    name, err = _require_user(request)
    if err:
        return err
    today = datetime.date.today()
    week_start = today - datetime.timedelta(days=today.weekday())
    week_end = week_start + datetime.timedelta(days=6)
    month_end = today.replace(day=_cal.monthrange(
        today.year, today.month)[1])
    inspectors = _inspectors()
    dept_admin_of = _my_dept_roles(name)
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT * FROM sup_tasks WHERE included")
        ).mappings().all()
        line_rows = conn.execute(
            text(
                "SELECT task_id, dept_id, kind, executor, dept_admin,"
                " dept_head, lead_leader FROM sup_task_depts"
            )
        ).mappings().all()
        reps = conn.execute(
            text(
                "SELECT task_id, dept_id, status, period_kind,"
                " period_start, period_end, submitted_at"
                " FROM sup_reports"
            )
        ).mappings().all()
    involved, line_ppl = {}, {}
    for lr in line_rows:
        involved.setdefault(lr["task_id"], set()).add(lr["dept_id"])
        line_ppl.setdefault(lr["task_id"], set()).update(
            _line_people(lr))
    vis = {
        r["id"] for r in rows
        if _task_visible(r, name, inspectors, dept_admin_of,
                         involved.get(r["id"]), line_ppl.get(r["id"]))
    }
    active = due_week = due_month = overdue = 0
    for r in rows:
        if r["id"] not in vis or r["stage"] == "archived":
            continue
        active += 1
        dl = _safe_date(r["deadline"])
        if not dl:
            continue
        if dl < today:
            overdue += 1
        else:
            if dl <= week_end:
                due_week += 1
            # 到期（本月）：含本周，只排超期（不与 overdue 重复计）
            if dl <= month_end:
                due_month += 1
    # 本周应办（已报上来 / 应报）：本期截止日落本周的非
    # import 填报；period_end 一律 ISO 日期，季度类别也认
    due_ids = set()
    due_total = due_reported = 0
    for rp in reps:
        if rp["task_id"] not in vis or rp["period_kind"] == "import":
            continue
        pe = _safe_date(rp["period_end"])
        if not pe or not (week_start <= pe <= week_end):
            continue
        due_total += 1
        if rp["status"] in ("flow", "done") or rp["submitted_at"]:
            due_reported += 1
        else:
            due_ids.add(rp["task_id"])
    # 待办/待阅：与 sup_todos 同一口径（不计 included=false 任务）
    todos = _my_todos(name)
    todo_ids, read_ids = set(), set()
    for td in todos:
        if td["task_id"] not in vis:
            continue
        (read_ids if td["kind"] == "read" else todo_ids).add(
            td["task_id"])
    # 本期上报率：各责任线最新一期填报（非 import），
    # 已提交(flow/done)/全部
    latest, rates = {}, {}
    for rp in reps:
        if rp["task_id"] not in vis or rp["period_kind"] == "import":
            continue
        k = (rp["task_id"], rp["dept_id"])
        if k not in latest or rp["period_start"] > latest[k][0]:
            latest[k] = (rp["period_start"], rp["status"],
                         rp["task_id"])
    cat_of = {r["id"]: r["category_id"] for r in rows}
    for _k, (_ps, st, tid) in latest.items():
        c = rates.setdefault(cat_of.get(tid), [0, 0])
        c[1] += 1
        if st in ("flow", "done"):
            c[0] += 1
    return {
        "counts": {
            "active": active, "due_week": due_week,
            "due_month": due_month, "overdue": overdue,
            "due": due_total, "due_reported": due_reported,
            "todo": len(todo_ids), "read": len(read_ids),
        },
        "ids": {
            "due": sorted(due_ids), "todo": sorted(todo_ids),
            "read": sorted(read_ids),
        },
        "rates": {
            str(k): {"reported": v[0], "total": v[1]}
            for k, v in rates.items() if k is not None
        },
        # 本周/本月边界由服务端给（UTC），前端筛选不猜时区
        "bounds": {
            "today": today.isoformat(),
            "week_end": week_end.isoformat(),
            "month_end": month_end.isoformat(),
        },
    }


def sup_charts(request: Request):
    """图表区数据（S14）：当前用户可见范围、未纳入督办不计。
    部门承办数/办结率、类别占比、近 12 周应办结/按时办结趋势、
    本月到期日历。"""
    name, err = _require_user(request)
    if err:
        return err
    today = datetime.date.today()
    inspectors = _inspectors()
    dept_admin_of = _my_dept_roles(name)
    month_start = today.replace(day=1)
    month_end = today.replace(day=_cal.monthrange(
        today.year, today.month)[1])
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT * FROM sup_tasks WHERE included")
        ).mappings().all()
        line_rows = conn.execute(
            text(
                "SELECT task_id, dept_id, kind, executor, dept_admin,"
                " dept_head, lead_leader FROM sup_task_depts"
            )
        ).mappings().all()
        # 办结时刻 = 归档触发的最后事件：最后一条已批步骤的
        # acted_at 或最后一次填报提交（销项链为空时归档跟随
        # 填报批完/提交发生，无独立时间戳列）。被退回（评分
        # 未完成）的已批步骤不算——届时任务已非归档也进不了
        # archived 判定，但时刻取全任务最后已批步与归档真实
        # 时刻吻合
        done_steps = conn.execute(
            text(
                "SELECT task_id, MAX(acted_at) AS at"
                " FROM sup_steps WHERE status = 'approved'"
                " GROUP BY task_id"
            )
        ).mappings().all()
        last_sub = conn.execute(
            text(
                "SELECT task_id, MAX(submitted_at) AS at"
                " FROM sup_reports WHERE submitted_at IS NOT NULL"
                " GROUP BY task_id"
            )
        ).mappings().all()
        cats = conn.execute(
            text("SELECT id, name FROM sup_categories")
        ).mappings().all()
    involved, resp_involved, line_ppl = {}, {}, {}
    for lr in line_rows:
        involved.setdefault(lr["task_id"], set()).add(lr["dept_id"])
        if lr["kind"] == "resp":
            resp_involved.setdefault(
                lr["task_id"], set()).add(lr["dept_id"])
        line_ppl.setdefault(lr["task_id"], set()).update(
            _line_people(lr))
    vis = {
        r["id"]: r for r in rows
        if _task_visible(r, name, inspectors, dept_admin_of,
                         involved.get(r["id"]), line_ppl.get(r["id"]))
    }
    dept_stats, cat_stats, exec_stats = {}, {}, {}
    exec_lines = {}
    for lr in line_rows:
        if lr["kind"] == "resp" and lr["executor"]:
            exec_lines.setdefault(lr["task_id"], set()).add(lr["executor"])
    for r in vis.values():
        c = cat_stats.setdefault(r["category_id"], 0)
        cat_stats[r["category_id"]] = c + 1
        # 承办只算责任部门线；配合部门与"责任部门"筛选同口径
        dids = resp_involved.get(r["id"]) or {r["dept_id"]}
        is_done = r["stage"] == "archived"
        dl = _safe_date(r["deadline"])
        is_over = bool(not is_done and dl and dl < today)
        for did in dids:
            d = dept_stats.setdefault(did, {"total": 0, "done": 0, "overdue": 0})
            d["total"] += 1
            if is_done:
                d["done"] += 1
            if is_over:
                d["overdue"] += 1
        exes = exec_lines.get(r["id"]) or ({r["executor"]} if r["executor"] else set())
        for ex in exes:
            e = exec_stats.setdefault(ex, {"total": 0, "done": 0, "overdue": 0})
            e["total"] += 1
            if is_done:
                e["done"] += 1
            if is_over:
                e["overdue"] += 1
    dept_names = {
        d["id"]: d["name"] for d in _org_map()["departments"]
    }
    pdir = _platform_directory() or {}
    real_names = {
        u["username"]: (u.get("real_name") or u["username"])
        for u in (pdir.get("users") or []) if u.get("username")
    }
    cat_names = {c["id"]: c["name"] for c in cats}
    # 两级驾驶舱作用域：公司级(主要负责人/督办专责) / 分管级(分管领导) / 部门中心级(部门负责人/管理员)
    is_comp_level = (name in inspectors) or _is_principal(name)
    my_leader_depts = _my_leader_depts(name)
    my_head_depts = _my_head_depts(name)
    if is_comp_level:
        scope_level = "company"
        scope_dept_names = []
    elif my_leader_depts:
        scope_level = "leader"
        scope_dept_names = [dept_names[d] for d in sorted(my_leader_depts) if d in dept_names]
    else:
        scope_level = "dept"
        d_scope = sorted(my_head_depts or dept_admin_of)
        scope_dept_names = [dept_names[d] for d in d_scope if d in dept_names]
    # 近 12 周趋势：deadline 落在该周 = 应办结；销项最后一批
    # acted_at 落在该周且 <= deadline = 按时办结
    monday = today - datetime.timedelta(days=today.weekday())
    done_at = {}
    for ds in list(done_steps) + list(last_sub):
        if ds["task_id"] not in vis or not ds["at"]:
            continue
        prev = done_at.get(ds["task_id"])
        done_at[ds["task_id"]] = (
            max(prev, ds["at"]) if prev else ds["at"])
    trend = []
    for i in range(11, -1, -1):
        ws = monday - datetime.timedelta(days=7 * i)
        we = ws + datetime.timedelta(days=6)
        due = done = 0
        for tid, r in vis.items():
            dl = _safe_date(r["deadline"])
            if dl and ws <= dl <= we:
                due += 1
            last = done_at.get(tid)
            # 按时办结只认已归档任务：评分退回的任务虽有已批
            # 销项步但未办结；空销项链的归档取最后事件时刻
            if r["stage"] == "archived" and last and dl:
                try:
                    at_d = datetime.date.fromisoformat(
                        str(last)[:10])
                except ValueError:
                    continue
                if ws <= at_d <= we and at_d <= dl:
                    done += 1
        trend.append({
            "week": ws.isoformat(), "due": due, "done": done})
    # 本月到期日历
    due_days = {}
    for tid, r in vis.items():
        dl = _safe_date(r["deadline"])
        if dl and month_start <= dl <= month_end:
            due_days.setdefault(dl.isoformat(), []).append(tid)
    return {
        "scope_level": scope_level,
        "scope_dept_names": scope_dept_names,
        "departments": [
            {"dept_id": k, "name": dept_names.get(k, str(k)),
             "total": v["total"], "done": v["done"], "overdue": v["overdue"],
             "rate": round(v["done"] / v["total"] * 100, 1)
             if v["total"] else 0}
            for k, v in sorted(dept_stats.items())
        ],
        "executors": [
            {"username": u, "name": real_names.get(u, u),
             "total": v["total"], "done": v["done"], "overdue": v["overdue"],
             "rate": round(v["done"] / v["total"] * 100, 1)
             if v["total"] else 0}
            for u, v in sorted(exec_stats.items(), key=lambda kv: (-kv[1]["total"], kv[0]))
        ],
        "categories": [
            {"category_id": k, "name": cat_names.get(k, str(k)),
             "total": v}
            for k, v in sorted(cat_stats.items())
        ],
        "trend": trend,
        "due_days": [
            {"date": d, "task_ids": ids}
            for d, ids in sorted(due_days.items())
        ],
    }


async def sup_cockpit_qa(request: Request):
    """驾驶舱原位督办智能问答：严格按当前登录人权限范围汇总实时台账、超期、
    临期、部门办结率及待办审批，优先经模型网关自然语言提炼，网关为 mock 或异常时
    自动给出精准数据驱动结论，并返回可点击直开侧抽屉的相关任务胶囊。"""
    name, err = _require_user(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    question = (body.get("question") or "").strip()
    if not question:
        return JSONResponse({"error": "question required"}, 400)

    today = datetime.date.today()
    week_end = today + datetime.timedelta(days=(6 - today.weekday()))
    month_end = today.replace(day=_cal.monthrange(today.year, today.month)[1])
    inspectors = _inspectors()
    dept_admin_of = _my_dept_roles(name)
    dept_names = {d["id"]: d["name"] for d in _org_map()["departments"]}
    pdir = _platform_directory() or {}
    real_names = {
        u["username"]: (u.get("real_name") or u["username"])
        for u in (pdir.get("users") or []) if u.get("username")
    }
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT * FROM sup_tasks WHERE included ORDER BY id DESC")
        ).mappings().all()
        line_rows = conn.execute(
            text(
                "SELECT task_id, dept_id, kind, executor, dept_admin,"
                " dept_head, lead_leader FROM sup_task_depts"
            )
        ).mappings().all()
        cats = {
            r.id: r.name for r in conn.execute(
                text("SELECT id, name FROM sup_categories")
            ).all()
        }
        latest_reps = {}
        for rp in conn.execute(
            text(
                "SELECT task_id, progress_pct, progress_note, report_status, delay_note"
                " FROM sup_reports WHERE submitted_at IS NOT NULL ORDER BY id DESC"
            )
        ).mappings().all():
            latest_reps.setdefault(rp["task_id"], rp)

    involved, resp_involved, line_ppl = {}, {}, {}
    for lr in line_rows:
        involved.setdefault(lr["task_id"], set()).add(lr["dept_id"])
        if lr["kind"] == "resp":
            resp_involved.setdefault(lr["task_id"], set()).add(lr["dept_id"])
        line_ppl.setdefault(lr["task_id"], set()).update(_line_people(lr))

    vis_tasks = [
        r for r in rows
        if _task_visible(r, name, inspectors, dept_admin_of,
                         involved.get(r["id"]), line_ppl.get(r["id"]))
    ]
    todos = [td for td in _my_todos(name) if any(t["id"] == td["task_id"] for t in vis_tasks)]

    def _t_card(r):
        dl = _safe_date(r["deadline"])
        is_done = r["stage"] == "archived" or r["status"] == "已完成"
        is_over = bool(not is_done and dl and dl < today)
        dids = sorted(resp_involved.get(r["id"]) or {r["dept_id"]})
        dname = "、".join(dept_names.get(d, str(d)) for d in dids if d)
        rep = latest_reps.get(r["id"])
        return {
            "id": r["id"],
            "code": r["code"] or f"#{r['id']}",
            "title": r["title"],
            "category": cats.get(r["category_id"], ""),
            "dept_name": dname,
            "executor": real_names.get(r["executor"] or "", r["executor"] or ""),
            "status": r["status"],
            "stage": r["stage"],
            "deadline": str(r["deadline"] or ""),
            "overdue": is_over,
            "due_week": bool(not is_done and dl and today <= dl <= week_end),
            "due_month": bool(not is_done and dl and today <= dl <= month_end),
            "progress_pct": rep["progress_pct"] if rep else None,
            "progress_note": (rep["progress_note"] or "") if rep else "",
            "delay_note": (rep["delay_note"] or "") if rep else "",
        }

    cards = [_t_card(r) for r in vis_tasks]
    active = [c for c in cards if c["stage"] != "archived" and c["status"] != "已完成"]
    done = [c for c in cards if c["stage"] == "archived" or c["status"] == "已完成"]
    overdue = [c for c in active if c["overdue"]]
    due_month = [c for c in active if c["due_month"]]
    due_week = [c for c in active if c["due_week"]]

    # 部门聚合
    d_agg = {}
    for c in cards:
        dn = c["dept_name"] or "未分部门"
        st = d_agg.setdefault(dn, {"total": 0, "done": 0, "overdue": 0})
        st["total"] += 1
        if c["stage"] == "archived" or c["status"] == "已完成":
            st["done"] += 1
        if c["overdue"]:
            st["overdue"] += 1
    dept_rank = sorted(
        [{"name": k, **v, "rate": round(v["done"] * 100 / v["total"], 1) if v["total"] else 0}
         for k, v in d_agg.items()],
        key=lambda x: (-x["overdue"], x["rate"], -x["total"]),
    )

    # 按问题关键词挑选最相关的任务胶囊
    q = question
    if any(k in q for k in ("超期", "滞后", "延期", "风险", "落后")):
        picked = overdue or active[:6]
    elif any(k in q for k in ("本月", "到期", "临期", "本周", "近期")):
        picked = sorted(overdue + due_month, key=lambda x: x["deadline"] or "9999")[:8]
    elif any(k in q for k in ("审批", "待办", "关注", "待阅", "我要")):
        todo_ids = {td["task_id"] for td in todos}
        picked = [c for c in cards if c["id"] in todo_ids][:8] or overdue[:6]
    else:
        # 按部门名/类别名/标题关键词匹配
        matched = [
            c for c in cards
            if (c["dept_name"] and any(part in q for part in c["dept_name"].split("、") if len(part) >= 2))
            or (c["category"] and c["category"][:2] in q)
            or any(tok in c["title"] for tok in re.findall(r"[\u4e00-\u9fffA-Za-z0-9]{2,}", q) if tok not in ("哪些", "什么", "情况", "任务", "进展", "汇总", "统计", "部门", "公司", "督办"))
        ]
        picked = (matched or overdue or active)[:8]

    # 构造数据驱动的结构化回答（既可作底座事实也可在 mock-llm 时直出）
    def _build_local_answer() -> str:
        lines_out = []
        rate = round(len(done) * 100 / len(cards), 1) if cards else 0
        if any(k in q for k in ("审批", "待办", "待阅", "我要")):
            if todos:
                lines_out.append(f"当前您共有 **{len(todos)} 项** 待处理事项（含审批/批示/待阅）：")
                for td in todos[:6]:
                    lines_out.append(f"- **[{td.get('code') or '#' + str(td['task_id'])}]** {td.get('title') or ''}（{td.get('kind')}）")
            else:
                lines_out.append(f"您当前没有积压的待审批件。您管辖范围内共有在办任务 **{len(active)} 项**，其中超期 **{len(overdue)} 项**、本月到期 **{len(due_month)} 项**。")
        elif any(k in q for k in ("部门", "排行", "排名", "办结率")):
            lines_out.append(f"当前管辖范围累计任务 **{len(cards)} 项**（在办 {len(active)} 项、已办结 {len(done)} 项，整体办结率 **{rate}%**）。各责任部门情况如下：")
            for dr in dept_rank[:8]:
                warn = f"（⚠ 超期 {dr['overdue']} 项）" if dr["overdue"] else ""
                lines_out.append(f"- **{dr['name']}**：承办 {dr['total']} 项，办结 {dr['done']} 项（办结率 {dr['rate']}%）{warn}")
        elif any(k in q for k in ("超期", "滞后", "延期", "风险")):
            if overdue:
                lines_out.append(f"当前共有 **{len(overdue)} 项** 超期未办结任务，建议重点督办：")
                for c in overdue[:6]:
                    note = f"；最新进展：{c['progress_note']}" if c["progress_note"] else ""
                    lines_out.append(f"- **[{c['code']}] {c['title']}**（{c['dept_name']}，原定 {c['deadline']}，状态：{c['status']}{note}）")
            else:
                lines_out.append(f"当前管辖范围内**无超期任务**，在办 {len(active)} 项中本周到期 {len(due_week)} 项、本月到期 {len(due_month)} 项，整体推进正常。")
        elif any(k in q for k in ("本月", "到期", "临期", "本周")):
            urgent = sorted(overdue + due_month, key=lambda x: x["deadline"] or "9999")
            lines_out.append(f"截至 {today.isoformat()}，共有 **超期 {len(overdue)} 项**、**本周到期 {len(due_week)} 项**、**本月到期 {len(due_month)} 项**（合计需重点盯办 {len(urgent)} 项）：")
            for c in urgent[:6]:
                tag = "⚠ 已超期" if c["overdue"] else f"截止 {c['deadline']}"
                lines_out.append(f"- **[{c['code']}] {c['title']}**（{c['dept_name']} · {c['category']} · {tag}）")
            if not urgent:
                lines_out.append("- 本月暂无临期未办结事项。")
        else:
            lines_out.append(f"当前管辖范围共有督办任务 **{len(cards)} 项**（在办 {len(active)}、已办结 {len(done)}、办结率 **{rate}%**；超期 {len(overdue)} 项、本月到期 {len(due_month)} 项、您的待办 {len(todos)} 项）。")
            if picked:
                lines_out.append("重点相关事项：")
                for c in picked[:5]:
                    tag = "超期" if c["overdue"] else c["status"]
                    pct = f"（进度 {c['progress_pct']}%）" if c["progress_pct"] is not None else ""
                    lines_out.append(f"- **[{c['code']}] {c['title']}** — {c['dept_name']} · {tag}{pct} · 时限 {c['deadline'] or '未设'}")
        lines_out.append("\n提示：点击下方任一任务胶囊，可直接从右侧滑出详情并追加领导最新要求。")
        return "\n".join(lines_out)

    answer = None
    model_used = "grounded-stats"
    ctx_obj = {
        "today": today.isoformat(),
        "summary": {
            "total": len(cards), "active": len(active), "done": len(done),
            "overdue": len(overdue), "due_week": len(due_week),
            "due_month": len(due_month), "my_todos": len(todos),
        },
        "dept_rank": dept_rank[:10],
        "tasks": [
            {k: c[k] for k in ("code", "title", "category", "dept_name", "status", "deadline", "overdue", "progress_pct", "progress_note")}
            for c in (picked[:12] if picked else cards[:12])
        ],
    }
    txt = _call_gateway_chat(
        "你是国网信通公司「信通千问」督办驾驶舱的领导决策助手。"
        "只能严格依据给定 JSON 实时台账数据回答，严禁编造任务或数字。"
        "用简洁、专业的管理汇报口吻，分点给出核心数字、风险点与行动建议（200字以内）。",
        f"领导提问：{question}\n实时督办台账数据：{json.dumps(ctx_obj, ensure_ascii=False)}",
        timeout=20,
    )
    if txt and len(txt) >= 12 and not txt.startswith("领导提问："):
        answer = txt
        model_used = os.environ.get("DSH_PLATFORM_MODEL", "dsh-std")
    if not answer:
        answer = _build_local_answer()

    return {
        "answer": answer,
        "model_used": model_used,
        "related_tasks": [
            {k: c[k] for k in ("id", "code", "title", "status", "deadline", "dept_name", "category", "overdue")}
            for c in picked[:6]
        ],
    }


def sup_export_tasks(request: Request):
    """专责导某类别台账 Excel（列含分类层级；汇总行直算）。"""
    name, err = _require_inspector(request)
    if err:
        return err
    cat_id = request.query_params.get("category_id")
    if not cat_id:
        return JSONResponse({"error": "category_id required"}, 400)
    with engine.connect() as conn:
        cat = conn.execute(
            text("SELECT * FROM sup_categories WHERE id = :i"),
            {"i": int(cat_id)},
        ).mappings().first()
        if not cat:
            return JSONResponse({"error": "not found"}, 404)
        cfg = json.loads(cat["config"])
        tasks = conn.execute(
            text(
                "SELECT * FROM sup_tasks WHERE category_id = :c"
                " AND included ORDER BY id"
            ),
            {"c": int(cat_id)},
        ).mappings().all()
        recent = conn.execute(
            text(
                "SELECT DISTINCT task_id FROM sup_reports"
                " WHERE submitted_at IS NOT NULL"
                " AND submitted_at::date"
                " >= CURRENT_DATE - INTERVAL '7 days'"
            ),
        ).scalars().all()
        # 责任/配合部门取任务全部部门线（责任线可多部门、
        # 配合线单列）
        line_rows = conn.execute(
            text(
                "SELECT task_id, dept_id, kind FROM sup_task_depts"
                " WHERE task_id = ANY(:ids) ORDER BY id"
            ),
            {"ids": [t["id"] for t in tasks] or [-1]},
        ).mappings().all()
    recent = set(recent)
    dept_names = {d["id"]: d["name"]
                  for d in _org_map()["departments"]}
    line_map = {}
    for lr in line_rows:
        line_map.setdefault(lr["task_id"], {"resp": [],
                                            "assist": []})
        line_map[lr["task_id"]][lr["kind"]].append(
            dept_names.get(lr["dept_id"], ""))
    colmap = {
        "交办时间": "assign_date", "任务内容": "title",
        "完成标准": "accept_criteria", "牵头领导": "lead_leader",
        "完成时限": "deadline", "完成情况": "progress",
        "完成状态": "status", "备注": "remark",
        "下达领导": "issue_leader", "主要负责人": "principal",
        "编号": "code",
    }
    levels = cfg.get("levels") or []
    level_names = [
        lv["name"] if isinstance(lv, dict) else str(lv)
        for lv in levels
    ]
    columns = list(cfg.get("columns") or [])
    custom_fields = cfg.get("custom_fields") or []
    export_cols = columns + [cf["name"] for cf in custom_fields if cf.get("name")]
    rows = []
    doing = 0
    for t in tasks:
        classify = json.loads(t["classify"] or "[]")
        extra_map = json.loads(t["extra"] or "{}")
        cvals = [
            str(classify[i]) if i < len(classify) else ""
            for i in range(len(level_names))
        ]
        dept = dept_names.get(t["dept_id"], "")
        lm = line_map.get(t["id"], {"resp": [], "assist": []})
        row = list(cvals)
        for c in columns:
            if c == "责任部门":
                row.append("、".join(lm["resp"]) or dept)
            elif c == "配合部门":
                row.append("、".join(lm["assist"]))
            else:
                row.append(t[colmap.get(c, "title")] or "")
        for cf in custom_fields:
            if cf.get("name"):
                row.append(extra_map.get(cf["key"], "") or "")
        rows.append(row)
        if t["status"] == "推进中":
            doing += 1
    updated = sum(1 for t in tasks if t["id"] in recent)
    summary = (
        f"{cat['name']}督办任务有 {doing} 项推进中，"
        f"本周更新进度 {updated} 项"
    )
    from app.xexport import export_tasks_xlsx

    data = export_tasks_xlsx(
        cat["name"], export_cols, level_names, rows, summary)
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument"
                   ".spreadsheetml.sheet",
        headers={"content-disposition":
                 f"attachment; filename=tasks-{cat_id}.xlsx"},
    )

