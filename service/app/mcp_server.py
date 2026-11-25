"""督办场景 MCP Streamable-HTTP 服务端（/mcp）。"""

import json

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import text

from app.auth_org import (
    _identify,
    _inspectors,
    _is_admin,
    _is_inspector,
    _is_principal,
    _is_sup_admin,
    _my_dept_roles,
    _my_leader_depts,
    _org_map,
    _user_member_depts,
    _user_for_token,
)
from app.db import engine
from app.mreports import _sup_mreport_draft_write
from app.reports import _DRAFT_KEYS, _report_out, _sup_report_draft_write
from app.tasks_flow import (
    SUP_FIELDS,
    _line_people,
    _my_todos,
    _resp_lines,
    _task_lines,
    _task_out,
    _task_visible,
)


def _mcp_text(payload):
    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(payload, ensure_ascii=False,
                                 default=str),
            }
        ],
        "isError": False,
    }


def _sup_tasks_payload(name):
    """调用者可见任务列表（MCP sup_tasks）——与 REST 列表
    同一口径。"""
    inspectors = _inspectors()
    dept_admin_of = _my_dept_roles(name)
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT * FROM sup_tasks ORDER BY id"),
        ).mappings().all()
        cats = conn.execute(
            text("SELECT id, name FROM sup_categories")
        ).all()
        line_rows = conn.execute(
            text(
                "SELECT task_id, dept_id, kind, executor, dept_admin,"
                " dept_head, lead_leader FROM sup_task_depts"
            )
        ).mappings().all()
    cat_names = {c.id: c.name for c in cats}
    involved: dict[int, set[int]] = {}
    line_ppl: dict[int, set[str]] = {}
    for lr in line_rows:
        involved.setdefault(lr.task_id, set()).add(lr.dept_id)
        line_ppl.setdefault(lr.task_id, set()).update(
            _line_people(lr))
    out = []
    for r in rows:
        if not _task_visible(r, name, inspectors, dept_admin_of,
                             involved.get(r.id),
                             line_ppl.get(r.id)):
            continue
        out.append(_task_out(r, cat_names))
    return {"tasks": out}


def _sup_task_payload(name, task_id):
    with engine.connect() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"),
            {"i": task_id},
        ).mappings().first()
        lines = _task_lines(conn, task_id)
        if not task or not _task_visible(
            task, name, _inspectors(), _my_dept_roles(name),
            {l["dept_id"] for l in lines},
            set().union(*(_line_people(l) for l in lines))
            if lines else None,
        ):
            return None
        reps = conn.execute(
            text(
                "SELECT * FROM sup_reports WHERE task_id = :t"
                " ORDER BY id"
            ),
            {"t": task_id},
        ).mappings().all()
        task = dict(task)
        exec_of = {l["dept_id"]: l["executor"] for l in lines}
        task["assign_date"] = str(task["assign_date"])
        if task.get("deadline") is not None:
            task["deadline"] = str(task["deadline"])
        task["reports"] = [
            {
                "id": r["id"], "dept_id": r["dept_id"],
                "period_kind": r["period_kind"],
                "period_start": r["period_start"],
                "period_end": r["period_end"],
                "status": r["status"], "late": r["late"],
                "report_status": r["report_status"],
                "progress_note": r["progress_note"],
                "progress_pct": r["progress_pct"],
                "delay_note": r["delay_note"],
                "submitted_by": r["submitted_by"],
                "submitted_at": str(r["submitted_at"]),
                # 草稿只给该线执行人本人
                "draft": (
                    r["draft"]
                    if name == (
                        exec_of.get(r["dept_id"])
                        or task["executor"])
                    else None
                ),
            }
            for r in reps
        ]
        return task


_MCP_TOOLS = [
    {
        "name": "whoami",
        "description": "返回当前调用者的用户名（平台按实例令牌认定，"
        "实例不能冒充别的用户）",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "sup_tasks",
        "description": "督办：返回调用者可见范围内的任务列表"
        "（牵头/分管/负责人/执行人/专责/申报线），"
        "只含可见任务，不含别人的任务。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "sup_task_detail",
        "description": "督办：返回某条任务的详情和历次进展填报"
        "（含草稿），仅限调用者可见的任务。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "integer"},
            },
            "required": ["task_id"],
        },
    },
    {
        "name": "sup_todos",
        "description": "督办：返回调用者本人当前的待办"
        "（落实/填报/审批/知晓领导要求）。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "sup_report_draft",
        "description": "督办：把起草的进展写进某条填报的草稿"
        "（仅调用者是该部门线执行人的填报）。草稿不是提交，"
        "提交仍需执行人在页面操作。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "report_id": {"type": "integer"},
                "report_status": {"type": "string"},
                "progress_note": {"type": "string"},
                "progress_pct": {"type": "number"},
                "delay_note": {"type": "string"},
            },
            "required": ["report_id"],
        },
    },
    {
        "name": "sup_mreport_draft",
        "description": "督办月报：把起草的各章正文写进某份部门月报"
        "（mreport_id），仅限调用者可编辑的部门月报（部门"
        "管理员/负责人）。首章统计句由平台直算，不受草稿"
        "影响；提交仍需负责人在页面确认。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mreport_id": {"type": "integer"},
                "sections": {"type": "object"},
            },
            "required": ["mreport_id", "sections"],
        },
    },
]


async def mcp(request: Request):
    """平台 MCP 服务（streamable-http）：所有实例的工具都加在这里。

    身份 = Authorization: token <实例的 JUPYTERHUB_API_TOKEN>，
    回查 hub 得到令牌属主——谁调用就是谁，报不出别人的名字。
    """
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("token "):
        return JSONResponse({"error": "login required"}, status_code=401)
    parts = auth.split(None, 1)
    if len(parts) != 2 or not parts[1].strip():
        return JSONResponse({"error": "invalid token"}, status_code=401)
    name = _user_for_token(parts[1].strip())
    if not name:
        return JSONResponse({"error": "invalid token"}, status_code=401)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON body"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "invalid JSON body"}, status_code=400)
    method = body.get("method", "")
    mid = body.get("id")

    def _result(res):
        return {"jsonrpc": "2.0", "id": mid, "result": res}

    def _error(code, msg):
        return {
            "jsonrpc": "2.0",
            "id": mid,
            "error": {"code": code, "message": msg},
        }

    if method == "initialize":
        return _result(
            {
                "protocolVersion": body.get("params", {}).get(
                    "protocolVersion", "2024-11-05"
                ),
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {
                    "name": "dsh-web-platform",
                    "version": "0.1.0",
                },
            }
        )
    if method == "ping":
        return _result({})
    if method.startswith("notifications/"):

        return Response(status_code=202)
    if method == "tools/list":
        return _result({"tools": _MCP_TOOLS})
    if method == "tools/call":
        params = body.get("params")
        if not isinstance(params, dict):
            params = {}
        tool = params.get("name")
        args = params.get("arguments")
        if not isinstance(args, dict):
            args = {}
        if tool == "whoami":
            return _result(
                {
                    "content": [{"type": "text", "text": name}],
                    "isError": False,
                }
            )
        if tool == "sup_tasks":
            return _result(_mcp_text(_sup_tasks_payload(name)))
        if tool == "sup_task_detail":
            tid = args.get("task_id")
            if not isinstance(tid, int) or tid <= 0:
                return _error(-32602, "task_id must be a positive int")
            payload = _sup_task_payload(name, tid)
            if payload is None:
                return _error(-32004, "task not found or not visible")
            return _result(_mcp_text(payload))
        if tool == "sup_todos":
            return _result(_mcp_text(_my_todos(name)))
        if tool == "sup_report_draft":
            rid = args.get("report_id")
            if not isinstance(rid, int) or rid <= 0:
                return _error(-32602, "report_id must be a positive int")
            draft = {k: args.get(k) for k in _DRAFT_KEYS if k in args}
            err = _sup_report_draft_write(name, rid, draft)
            if err is not None:
                return _error(err[0], err[1])
            return _result(_mcp_text({"ok": True}))
        if tool == "sup_mreport_draft":
            rid = args.get("mreport_id")
            if not isinstance(rid, int) or rid <= 0:
                return _error(
                    -32602, "mreport_id must be a positive int")
            secs = args.get("sections")
            if not isinstance(secs, dict):
                return _error(-32602, "sections must be an object")
            err = _sup_mreport_draft_write(name, rid, secs)
            if err is not None:
                return _error(err[0], err[1])
            return _result(_mcp_text({"ok": True}))
        return _error(-32601, f"unknown tool: {params.get('name')}")
    return _error(-32601, f"method not found: {method}")

