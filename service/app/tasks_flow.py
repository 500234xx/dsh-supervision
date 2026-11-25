"""督办场景类别配置、任务全周期流转、双向待办、变更/批示/考核、相似关联与文档导入。"""

import base64
import datetime
import json
import math
import os
import re
import time
import urllib.parse

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.auth_org import (
    _identify,
    _inspectors,
    _is_admin,
    _is_inspector,
    _is_principal,
    _is_sup_admin,
    _my_admin_depts,
    _my_dept_roles,
    _my_head_depts,
    _my_leader_depts,
    _org_map,
    _require_browser,
    _require_inspector,
    _require_inspector_or_admin,
    _require_user,
    _user_member_depts,
    _users_directory,
)
from app.db import _safe_date, engine
from app.doc_extract import NoTextExtracted, extract_text, is_doc_name
from app.llm import _llm_similar
from app.xlsx_norm import normalize_xlsx


def _task_lines(conn, task_id: int) -> list:
    """任务的部门线（责任 resp + 配合 assist）。"""
    return conn.execute(
        text(
            "SELECT * FROM sup_task_depts WHERE task_id = :i"
            " ORDER BY id"
        ),
        {"i": task_id},
    ).mappings().all()


def _resp_lines(lines) -> list:
    return [l for l in lines if l["kind"] == "resp"]


def _dept_ctx(conn, task, line) -> dict:
    """部门线维度的角色解析上下文：dept_* / lead_leader / executor
    取线上的；线上空缺的部门角色查该部门自己的 dept_roles——不
    回落任务级字段（那是牵头线的人）；任务级角色
    （issue_leader/principal）才回落任务。"""
    ctx = dict(task)
    dept_role = {
        "dept_admin": "admin", "dept_head": "head",
        "lead_leader": "leader",
    }
    found = {}
    if any(line[k] is None for k in dept_role):
        rows = conn.execute(
            text(
                "SELECT role, username FROM dept_roles"
                " WHERE dept_id = :d"
            ),
            {"d": line["dept_id"]},
        ).mappings().all()
        found = {r["role"]: r["username"] for r in rows}
    for k, role in dept_role.items():
        ctx[k] = (
            line[k] if line[k] is not None else found.get(role)
        )
    ctx["dept_id"] = line["dept_id"]
    ctx["executor"] = line["executor"]
    return ctx


def _task_visible(task, username: str, inspectors: set[str],
                 dept_admin_of: set[int],
                 involved: set[int] | None = None,
                 people: set[str] | None = None) -> bool:
    """可见范围：督办专责/主要负责人全见；任一责任/配合部门的全体成员
    （含管理员、负责人与中心下属班组一线员工）可见本部门任务；执行人/
    牵头领导/下达领导可见本人相关任务。"""
    if username in inspectors:
        return True
    depts = involved if involved is not None else (
        {task.dept_id} if task.dept_id else set())
    if depts & (dept_admin_of | _user_member_depts(username)):
        return True
    if people and username in people:
        return True
    return username in (
        task.executor, task.lead_leader, task.issue_leader, task.principal,
    )


def _line_people(line) -> set[str]:
    return {p for p in (
        line["executor"], line["dept_admin"],
        line["dept_head"], line["lead_leader"],
    ) if p}


def _refresh_task_stage(conn, task_id: int):
    """任务环节收敛：立项直达生效（active），归档（archived）不动。"""
    t = conn.execute(
        text("SELECT stage FROM sup_tasks WHERE id = :i"),
        {"i": task_id},
    ).mappings().first()
    if not t or t["stage"] == "archived":
        return
    if t["stage"] != "active":
        conn.execute(
            text("UPDATE sup_tasks SET stage = 'active' WHERE id = :i"),
            {"i": task_id},
        )

SUP_FIELDS = (
    "id", "category_id", "seq", "code", "assign_date", "title",
    "lead_leader", "dept_id", "dept_admin", "dept_head", "issue_leader",
    "principal", "executor", "deadline", "progress", "status", "remark",
    "created_by", "created_at",
    "stage", "accept_criteria", "feedback_freq", "score",
    "self_declared", "included",
)


def _task_out(task, cat_names: dict) -> dict:
    row = {f: getattr(task, f) for f in SUP_FIELDS}
    row["category_name"] = cat_names.get(task.category_id)
    # 分类层级值/自定义字段值以 JSON 存列里
    row["classify"] = json.loads(getattr(task, "classify", None) or "[]")
    row["extra"] = json.loads(getattr(task, "extra", None) or "{}")
    return row


def sup_categories(request: Request):
    """类别列表：所有已识别用户（页面渲染需要）。"""
    name, err = _require_user(request)
    if err:
        return err
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, name, code, enabled, config FROM sup_categories"
                " ORDER BY id"
            )
        ).mappings().all()
    return {
        "categories": [
            {**dict(r), "config": json.loads(r["config"])} for r in rows
        ]
    }


BUILTIN_FIELDS = (
    "交办时间", "任务内容", "完成标准", "牵头领导", "责任部门",
    "配合部门", "完成时限", "完成情况", "完成状态", "备注",
)


FLOW_REQUIRED = ("任务内容", "责任部门", "完成时限", "完成状态")


TASK_SOURCES = ("upload", "sheet", "manual", "dept")


PERIOD_KINDS = ("weekly", "monthly", "quarterly")


CUSTOM_FIELD_TYPES = ("text", "number", "date", "select", "user", "dept")


LEVEL_FIELDS = ("dept",)


FIELD_FORM = {
    "交办时间": "assign_date", "任务内容": "title",
    "完成标准": "accept_criteria", "牵头领导": "lead_leader",
    "责任部门": "dept_id", "配合部门": "assist_dept_ids",
    "完成时限": "deadline", "完成情况": "progress",
    "完成状态": "status", "备注": "remark",
}


def _steps_valid(steps) -> str | None:
    if not isinstance(steps, list):
        return "steps must be a list"
    for s in steps:
        if not isinstance(s, dict):
            return "steps: step must be an object"
        if s.get("role") not in STEP_ROLES:
            return f"unknown step role: {s.get('role')}"
        if s.get("kind", "approve") not in ("approve", "read"):
            return f"unknown step kind: {s.get('kind')}"
    return None


def _levels_valid(levels) -> str | None:
    if not isinstance(levels, list) or len(levels) > 3:
        return "levels: 0 到 3 级"
    for lv in levels:
        if not isinstance(lv, dict) or not (
                (lv.get("name") or "").strip()):
            return "levels: 每级要有名称"
        if lv.get("field") is not None \
                and lv["field"] not in LEVEL_FIELDS:
            return f"levels: unknown field {lv.get('field')}"
    return None


def _custom_fields_valid(fields) -> str | None:
    if not isinstance(fields, list):
        return "custom_fields must be a list"
    keys = set()
    for f in fields:
        if not isinstance(f, dict):
            return "custom_fields: field must be an object"
        key = f.get("key") or ""
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", key):
            return f"custom_fields: bad key {key!r}"
        if key in keys:
            return f"custom_fields: duplicate key {key}"
        keys.add(key)
        if f.get("type") not in CUSTOM_FIELD_TYPES:
            return f"custom_fields: bad type {f.get('type')}"
        if not (f.get("label") or "").strip():
            return f"custom_fields: {key} needs label"
        if f["type"] == "select":
            opts = f.get("options")
            if not isinstance(opts, list) \
                    or not all(isinstance(o, str) and o for o in opts):
                return f"custom_fields: {key} select needs options"
    return None


def _cat_config_valid(cfg) -> str | None:
    """类别配置校验：字段/必填/来源/各环节步骤/周期合法才收。"""
    if not isinstance(cfg, dict):
        return "config must be an object"
    cols = cfg.get("columns") or []
    if not isinstance(cols, list) or any(
            c not in BUILTIN_FIELDS for c in cols):
        return "columns: unknown field"
    if any(f not in cols for f in FLOW_REQUIRED):
        return f"columns: {FLOW_REQUIRED} are required by the flow"
    req = cfg.get("required") or []
    if any(f not in cols for f in req):
        return "required: must be a subset of columns"
    src = cfg.get("sources") or []
    if any(s not in TASK_SOURCES for s in src):
        return f"sources: allowed are {TASK_SOURCES}"
    for stage in ("accept", "completion", "change", "assess"):
        sec = cfg.get(stage) or {}
        if not isinstance(sec, dict):
            return f"{stage} must be an object"
        err = _steps_valid(sec.get("steps") or [])
        if err:
            return f"{stage}.{err}"
    comp = cfg.get("completion") or {}
    if isinstance(comp, dict) and comp.get("score") and not any(
            isinstance(s, dict) and
            s.get("kind", "approve") == "approve"
            for s in (comp.get("steps") or [])):
        return "completion.score requires an approve step"
    rep = cfg.get("report") or {}
    if not isinstance(rep, dict):
        return "report must be an object"
    periods = rep.get("periods") or []
    if not periods:
        return "report.periods: at least one period required"
    seen = set()
    for p in periods:
        if not isinstance(p, dict):
            return "report.periods: period must be an object"
        if p.get("period") not in PERIOD_KINDS:
            return f"report.periods: unknown period {p.get('period')}"
        if p["period"] in seen:
            return f"report.periods: duplicate period {p['period']}"
        seen.add(p["period"])
        hi = 7 if p["period"] == "weekly" else 31
        for k in ("gen_day", "due_day"):
            if not isinstance(p.get(k), int) or not (1 <= p[k] <= hi):
                return f"report.periods: {k} out of range 1..{hi}"
        if p["due_day"] < p["gen_day"]:
            return "report.periods: due_day before gen_day"
        err = _steps_valid(p.get("steps") or [])
        if err:
            return f"report.periods.{err}"
    err = _levels_valid(cfg.get("levels") or [])
    if err:
        return err
    err = _custom_fields_valid(cfg.get("custom_fields") or [])
    if err:
        return err
    return None


def _step(role, kind="approve"):
    return {"role": role, "kind": kind}


_REQ = list(FLOW_REQUIRED)


_COLS_ZH = [
    "交办时间", "任务内容", "牵头领导", "责任部门",
    "完成时限", "完成情况", "完成状态", "备注",
]


PRESET_CATEGORIES = [
    {
        "name": "年度目标任务", "code": "NDMB",
        "config": {
            "columns": [
                "交办时间", "任务内容", "牵头领导", "责任部门",
                "配合部门", "完成时限", "完成情况", "完成状态",
            ],
            "required": _REQ,
            "sources": ["upload", "sheet"],
            "classify": [],
            "levels": [{"name": "任务名称"},
                       {"name": "分项指标"},
                       {"name": "工作要求"}],
            "custom_fields": [],
            "accept": {"steps": [_step("lead_leader"),
                               _step("principal")]},
            "report": {"periods": [
                {"period": "monthly", "gen_day": 25, "due_day": 31,
                 "steps": [_step("dept_head"),
                           _step("lead_leader", "read")]},
                {"period": "quarterly", "gen_day": 25, "due_day": 31,
                 "steps": [_step("dept_head"),
                           _step("lead_leader")]},
            ]},
            "completion": {"steps": [_step("principal")],
                           "score": True},
            "change": {"steps": [_step("dept_head"),
                               _step("lead_leader"),
                               _step("principal")]},
        },
    },
] + [
    {
        "name": name, "code": code,
        "config": {
            "columns": [
                "任务内容", "责任部门", "完成时限",
                "完成情况", "完成状态",
            ],
            "required": _REQ,
            "sources": ["sheet", "manual"],
            "classify": [],
            "levels": [{"name": "板块"},
                       {"name": "工作要求"},
                       {"name": "子项"}],
            "custom_fields": [],
            "accept": {"steps": [_step("lead_leader"),
                               _step("principal")]},
            "report": {"periods": [
                {"period": "quarterly", "gen_day": 25, "due_day": 31,
                 "steps": [_step("dept_head"),
                           _step("lead_leader")]},
            ]},
            "completion": {"steps": [_step("principal")],
                           "score": True},
            "change": {"steps": [_step("dept_head"),
                               _step("lead_leader"),
                               _step("principal")]},
        },
    }
    for name, code in (('"1388"落地举措', "A1388"),
                       ('"235"落地举措', "A235"))
] + [
    {
        "name": "月度目标任务", "code": "YDMB",
        "config": {
            "columns": [
                "任务内容", "完成标准", "责任部门", "完成时限",
                "完成情况", "完成状态",
            ],
            "required": _REQ,
            "sources": ["upload", "dept"],
            "classify": [],
            "levels": [{"name": "部门", "field": "dept"}],
            "custom_fields": [
                {"key": "reflect", "label": "思考与提升",
                 "type": "text"},
            ],
            "accept": {"steps": [_step("lead_leader"),
                               _step("principal")]},
            "report": {"periods": [
                {"period": "monthly", "gen_day": 25, "due_day": 31,
                 "steps": [_step("dept_head"),
                           _step("lead_leader")]},
            ]},
            "completion": {"steps": [_step("lead_leader")],
                           "score": False},
            "change": {"steps": [_step("dept_head"),
                               _step("lead_leader")]},
        },
    },
    {
        "name": "领导指示批示任务", "code": "LDZS",
        "config": {
            "columns": _COLS_ZH,
            "required": [*_REQ, "交办时间"],
            "sources": ["upload", "manual"],
            "classify": [], "levels": [], "custom_fields": [],
            "accept": {"steps": []},
            "report": {"periods": [
                {"period": "weekly", "gen_day": 1, "due_day": 5,
                 "steps": [_step("dept_head"),
                           _step("lead_leader", "read")]},
            ]},
            "completion": {"steps": [_step("dept_head"),
                                   _step("lead_leader", "read")],
                           "score": False},
            "change": {"steps": [_step("dept_head"),
                               _step("lead_leader")]},
        },
    },
]


def _seed_presets() -> int:
    """出厂类别落库：code 或 name 已存在就跳过——重装/重启
    不重复、不覆盖专责改过的配置。返回本次新增条数。"""
    created = 0
    with engine.begin() as conn:
        for p in PRESET_CATEGORIES:
            res = conn.execute(
                text(
                    "INSERT INTO sup_categories"
                    " (name, code, enabled, config, created_at)"
                    " SELECT :n, :c, true, :cfg, now()"
                    " WHERE NOT EXISTS ("
                    "   SELECT 1 FROM sup_categories"
                    "   WHERE code = :c OR name = :n)"
                ),
                {"n": p["name"], "c": p["code"],
                 "cfg": json.dumps(p["config"],
                                   ensure_ascii=False)},
            )
            created += res.rowcount or 0
    return created


async def sup_create_category(request: Request):
    """新建类别：名称 + 编号前缀 + 配置（缺省给一套可跑通的默认）。
    督办专责或督办管理员可维护；配置先过 _cat_config_valid。"""
    name, err = _require_inspector_or_admin(request)
    if err:
        return err
    body = await request.json()
    cat_name = (body.get("name") or "").strip()
    code = (body.get("code") or "").strip()
    if not cat_name or not code:
        return JSONResponse({"error": "name/code required"}, 400)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,16}", code):
        return JSONResponse(
            {"error": "code: [A-Za-z0-9_-]{1,16}"}, 400)
    cfg = body.get("config") or {
        "columns": list(BUILTIN_FIELDS),
        "required": list(FLOW_REQUIRED),
        "sources": ["manual"],
        "classify": [],
        "levels": [],
        "custom_fields": [],
        "accept": {"steps": []},
        "report": {"periods": [
            {"period": "weekly", "gen_day": 1, "due_day": 5,
             "steps": []},
        ]},
        "completion": {"steps": [], "score": False},
        "change": {"steps": []},
    }
    bad = _cat_config_valid(cfg)
    if bad:
        return JSONResponse({"error": bad}, 400)
    with engine.begin() as conn:
        dup = conn.execute(
            text(
                "SELECT 1 FROM sup_categories WHERE name = :n"
                " OR code = :c"
            ),
            {"n": cat_name, "c": code},
        ).first()
        if dup:
            return JSONResponse({"error": "duplicate name/code"}, 409)
        row = conn.execute(
            text(
                "INSERT INTO sup_categories (name, code, enabled,"
                " config, created_at) VALUES (:n, :c, true, :cfg,"
                " now()) RETURNING id"
            ),
            {"n": cat_name, "c": code,
             "cfg": json.dumps(cfg, ensure_ascii=False)},
        ).first()
    return JSONResponse(
        {"id": row.id, "name": cat_name, "code": code,
         "enabled": True, "config": cfg}, 201)


async def sup_update_category(category_id: int, request: Request):
    """改类别：name/enabled/config 局部更新。配置改动只影响之后
    开始的环节——在途步骤已物化在 sup_steps。"""
    _, err = _require_inspector_or_admin(request)
    if err:
        return err
    body = await request.json()
    with engine.begin() as conn:
        cat = conn.execute(
            text(
                "SELECT * FROM sup_categories WHERE id = :i"
            ),
            {"i": category_id},
        ).mappings().first()
        if not cat:
            return JSONResponse({"error": "not found"}, 404)
        if "name" in body:
            nm = (body["name"] or "").strip()
            if not nm:
                return JSONResponse({"error": "name empty"}, 400)
            dup = conn.execute(
                text(
                    "SELECT 1 FROM sup_categories"
                    " WHERE name = :n AND id != :i"
                ),
                {"n": nm, "i": category_id},
            ).first()
            if dup:
                return JSONResponse(
                    {"error": "duplicate name"}, 409)
            conn.execute(
                text(
                    "UPDATE sup_categories SET name = :n WHERE id = :i"
                ),
                {"n": nm, "i": category_id},
            )
        if "enabled" in body:
            conn.execute(
                text(
                    "UPDATE sup_categories SET enabled = :e"
                    " WHERE id = :i"
                ),
                {"e": bool(body["enabled"]), "i": category_id},
            )
        if "config" in body:
            bad = _cat_config_valid(body["config"])
            if bad:
                return JSONResponse({"error": bad}, 400)
            conn.execute(
                text(
                    "UPDATE sup_categories SET config = :cfg"
                    " WHERE id = :i"
                ),
                {"cfg": json.dumps(body["config"],
                                   ensure_ascii=False),
                 "i": category_id},
            )
    return {"ok": True}


def sup_me(request: Request):
    """面板身份快照：四视角默认 + 新建/落实入口的判定依据。

    principal/dept_leader_of 是 S22 补的身份字段——主要负责人默认
    驾驶舱、分管领导默认审批收件，权限仍由各业务端点自己判。
    """
    name, err = _require_user(request)
    if err:
        return err
    return {
        "username": name,
        "inspector": _is_inspector(name),
        "principal": _is_principal(name),
        "platform_admin": _is_admin(name),
        "sup_admin": _is_sup_admin(name),
        "dept_admin_of": sorted(_my_admin_depts(name)),
        "dept_head_of": sorted(_my_head_depts(name)),
        "dept_leader_of": sorted(_my_leader_depts(name)),
        "member_dept_ids": sorted(_user_member_depts(name)),
    }


def sup_depts(request: Request):
    """建任务的部门下拉和自动带出：只有督办专责能取。"""
    name, err = _require_user(request)
    if err:
        return err
    if not _is_inspector(name):
        return JSONResponse({"error": "inspector only"}, 403)
    org = _org_map()
    return {
        "departments": [
            {
                "id": d["id"],
                "name": d["name"],
                "enabled": d["enabled"],
                "roles": d["roles"],
            }
            for d in org["departments"]
        ],
        "principal": org["principal"],
    }


def sup_tasks(request: Request):
    """任务列表：按当前用户可见范围过滤。"""
    name, err = _require_user(request)
    if err:
        return err
    inspectors = _inspectors()
    dept_admin_of = _my_dept_roles(name)
    cat_id = request.query_params.get("category_id")
    sql = "SELECT * FROM sup_tasks"
    params = {}
    where = []
    if cat_id:
        where.append("category_id = :c")
        params["c"] = int(cat_id)
    inc = request.query_params.get("included")
    if inc in ("0", "1"):
        where.append("included = :inc")
        params["inc"] = inc == "1"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id"
    with engine.connect() as conn:
        rows = conn.execute(text(sql), params).mappings().all()
        cats = conn.execute(
            text("SELECT id, name FROM sup_categories")
        ).all()
        # 部门线一次取回：可见性判断 + 列表的多部门展示
        line_rows = conn.execute(
            text(
                "SELECT task_id, dept_id, kind, executor, dept_admin,"
                " dept_head, lead_leader FROM sup_task_depts"
            )
        ).mappings().all()
    cat_names = {c.id: c.name for c in cats}
    involved: dict[int, set[int]] = {}
    resp_ids: dict[int, set[int]] = {}
    assist_ids: dict[int, set[int]] = {}
    line_ppl: dict[int, set[str]] = {}
    resp_execs: dict[int, set[str]] = {}
    resp_leaders: dict[int, set[str]] = {}
    resp_heads: dict[int, set[str]] = {}
    for lr in line_rows:
        involved.setdefault(lr.task_id, set()).add(lr.dept_id)
        if lr.kind == "assist":
            assist_ids.setdefault(lr.task_id, set()).add(lr.dept_id)
        else:
            resp_ids.setdefault(lr.task_id, set()).add(lr.dept_id)
            if lr["executor"]:
                resp_execs.setdefault(
                    lr.task_id, set()).add(lr["executor"])
            if lr["lead_leader"]:
                resp_leaders.setdefault(
                    lr.task_id, set()).add(lr["lead_leader"])
            if lr["dept_head"]:
                resp_heads.setdefault(
                    lr.task_id, set()).add(lr["dept_head"])
        line_ppl.setdefault(lr.task_id, set()).update(
            _line_people(lr))
    out = []
    for r in rows:
        if not _task_visible(r, name, inspectors, dept_admin_of,
                             involved.get(r.id),
                             line_ppl.get(r.id)):
            continue
        row = _task_out(r, cat_names)
        row["dept_ids"] = sorted(resp_ids.get(r.id) or [])
        row["assist_ids"] = sorted(assist_ids.get(r.id) or [])
        # 各责任线的执行人/分管领导/部门负责人：供办理与驾驶舱视角精确筛选
        row["line_executors"] = sorted(resp_execs.get(r.id) or [])
        row["line_lead_leaders"] = sorted(resp_leaders.get(r.id) or [])
        row["line_dept_heads"] = sorted(resp_heads.get(r.id) or [])
        out.append(row)
    return {"tasks": out}


def sup_task_detail(task_id: int, request: Request):
    name, err = _require_user(request)
    if err:
        return err
    with engine.connect() as conn:
        r = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not r:
            return JSONResponse({"error": "not found"}, 404)
        lines = _task_lines(conn, task_id)
        if not _task_visible(
            r, name, _inspectors(), _my_dept_roles(name),
            {l["dept_id"] for l in lines},
            set().union(*(_line_people(l) for l in lines))
            if lines else None,
        ):
            return JSONResponse({"error": "not found"}, 404)
        steps = conn.execute(
            text(
                "SELECT * FROM sup_steps WHERE task_id = :i"
                " ORDER BY stage, report_id, round, step_no"
            ),
            {"i": task_id},
        ).mappings().all()
        # 未结填报：open/flow 的全部期次（多期并存可各自补填/
        # 补批）；current_report 指最新一期，面板填报表单取它
        reps = conn.execute(
            text(
                "SELECT * FROM sup_reports WHERE task_id = :i"
                " ORDER BY id"
            ),
            {"i": task_id},
        ).mappings().all()

    def _rep_out(rep):
        held_by = None
        line = next(
            (l for l in lines
             if l["dept_id"] == rep["dept_id"]),
            None,
        )
        if rep["status"] == "open":
            held_by = (
                line["executor"] if line else r["executor"])
        else:
            active = next(
                (
                    s
                    for s in steps
                    if s["stage"] == "report"
                    and s["report_id"] == rep["id"]
                    and s["status"] == "active"
                ),
                None,
            )
            held_by = active["approver"] if active else None
        return {
            "id": rep["id"], "task_id": rep["task_id"],
            "dept_id": rep["dept_id"],
            "period_kind": rep["period_kind"],
            "period_start": rep["period_start"],
            "period_end": rep["period_end"], "status": rep["status"],
            "late": rep["late"], "held_by": held_by,
            "report_status": rep["report_status"],
            "progress_note": rep["progress_note"],
            "progress_pct": rep["progress_pct"],
            "delay_note": rep["delay_note"],
            "submitted_by": rep["submitted_by"],
            "submitted_at": rep["submitted_at"],
            # 草稿是执行人的预填内容，只回给该线执行人本人
            "draft": (
                rep["draft"]
                if name == ((line or {}).get("executor")
                            or r["executor"])
                else None
            ),
        }

    open_reports = [
        _rep_out(rp) for rp in reps if rp["status"] in ("open", "flow")
    ]
    current = _rep_out(reps[-1]) if reps else None
    # 各部门线最近一期已提交内容（S24「带入上期」）
    last_submitted = {}
    for rp in reps:
        if rp["submitted_at"]:
            last_submitted[rp["dept_id"]] = _rep_out(rp)
    # 任务层面"卡在谁手里"：待落实在部门管理员；有待批步骤在
    # 审批人；填报待填在执行人（查阅步不算卡流程）
    held = None
    active_step = next(
        (
            s for s in steps
            if s["status"] == "active" and s["kind"] == "approve"
        ),
        None,
    )
    if active_step:
        held = active_step["approver"]
    elif current and current["held_by"]:
        held = current["held_by"]

    with engine.connect() as conn:
        cat = conn.execute(
            text("SELECT config FROM sup_categories WHERE id = :c"),
            {"c": r["category_id"]},
        ).mappings().first()
        # 在途销项按开单时的 comp_cfgs 快照判断评分必填，
        # 与 sup_step_act 的快照校验同口径（配置中途改动
        # 不翻在途）；没有在途销项回落当前配置
        comp_step = next(
            (
                s for s in steps
                if s["stage"] == "completion"
                and s["report_id"] is not None
                and s["status"] in ("pending", "active")
            ),
            None,
        )
        snap = (
            conn.execute(
                text(
                    "SELECT comp_cfgs FROM sup_reports"
                    " WHERE id = :i"
                ),
                {"i": comp_step["report_id"]},
            ).scalar()
            if comp_step
            else None
        )
    if snap:
        comp = json.loads(snap)
    else:
        comp = (json.loads(cat["config"]).get("completion") or {}) \
            if cat else {}
    # 部门线明细：每条线的状态/执行人/各自审批步骤/各自最新填报；
    # 操作权限由后端在写接口校验，这里带 mine 供界面提示
    dept_roles_me = _my_dept_roles(name)
    dept_names = {
        d["id"]: d["name"] for d in _org_map()["departments"]
    }
    line_reports = {}
    with engine.connect() as conn:
        for rp in conn.execute(
            text(
                "SELECT * FROM sup_reports WHERE task_id = :i"
                " ORDER BY id"
            ),
            {"i": task_id},
        ).mappings().all():
            line_reports.setdefault(rp["dept_id"], []).append(rp)
    dept_lines = []
    for l in lines:
        reps = line_reports.get(l["dept_id"], [])
        cur = reps[-1] if reps else None
        prev_submitted = [
            rp for rp in reps if rp["submitted_at"] is not None
        ]
        prior_rep = prev_submitted[-1] if prev_submitted else None
        dept_lines.append({
            "dept_id": l["dept_id"], "dept_name": dept_names.get(l["dept_id"]),
            "kind": l["kind"], "status": l["status"],
            "dept_admin": l["dept_admin"], "dept_head": l["dept_head"],
            "lead_leader": l["lead_leader"], "executor": l["executor"],
            "accept_criteria": l["accept_criteria"],
            "deadline": l["deadline"],
            "feedback_freq": l["feedback_freq"],
            "notes": l["notes"] or [],
            "current_report": (
                {
                    "id": cur["id"],
                    "period_kind": cur["period_kind"],
                    "period_start": cur["period_start"],
                    "period_end": cur["period_end"],
                    "status": cur["status"], "late": cur["late"],
                    "report_status": cur["report_status"],
                    "progress_note": cur["progress_note"],
                    "progress_pct": cur["progress_pct"],
                    "delay_note": cur["delay_note"],
                    "submitted_by": cur["submitted_by"],
                    "submitted_at": (
                        str(cur["submitted_at"]) if cur["submitted_at"] else None
                    ),
                }
                if cur else None
            ),
            "prior": (
                {
                    "report_status": prior_rep["report_status"],
                    "progress_note": prior_rep["progress_note"],
                    "progress_pct": prior_rep["progress_pct"],
                    "delay_note": prior_rep["delay_note"],
                }
                if prior_rep else None
            ),
            # 该线全部未结填报（多周期并存时不止最新一期）
            "open_reports": [
                {
                    "id": rp["id"], "task_id": rp["task_id"],
                    "period_kind": rp["period_kind"],
                    "period_start": rp["period_start"],
                    "period_end": rp["period_end"],
                    "status": rp["status"], "late": rp["late"],
                    "report_status": rp["report_status"],
                    "progress_note": rp["progress_note"],
                    "progress_pct": rp["progress_pct"],
                    "delay_note": rp["delay_note"],
                    "submitted_by": rp["submitted_by"],
                    "submitted_at": (
                        str(rp["submitted_at"]) if rp["submitted_at"] else None
                    ),
                    # 草稿只给该线执行人本人
                    "draft": (
                        rp["draft"]
                        if name == l["executor"] else None
                    ),
                }
                for rp in reps if rp["status"] in ("open", "flow")
            ],
            "mine": l["dept_id"] in dept_roles_me,
        })
    with engine.connect() as conn:
        changes = conn.execute(
            text(
                "SELECT * FROM sup_changes WHERE task_id = :i"
                " ORDER BY id"
            ),
            {"i": task_id},
        ).mappings().all()
        directives = conn.execute(
            text(
                "SELECT * FROM sup_directives WHERE task_id = :i"
                " ORDER BY id"
            ),
            {"i": task_id},
        ).mappings().all()
        checks = conn.execute(
            text(
                "SELECT * FROM sup_report_checks WHERE task_id = :i"
                " ORDER BY id"
            ),
            {"i": task_id},
        ).mappings().all()
        assessments = conn.execute(
            text(
                "SELECT * FROM sup_assessments WHERE task_id = :i"
                " ORDER BY id"
            ),
            {"i": task_id},
        ).mappings().all()
        sims = conn.execute(
            text(
                "SELECT * FROM sup_similar WHERE"
                " task_id = :i OR other_id = :i ORDER BY id"
            ),
            {"i": task_id},
        ).mappings().all()
        other_ids = {
            x["other_id"] if x["task_id"] == task_id
            else x["task_id"]
            for x in sims
        }
        oid_code = {}
        for oid in other_ids:
            oc = conn.execute(
                text("SELECT code FROM sup_tasks WHERE id = :i"),
                {"i": oid}).scalar()
            if oc:
                oid_code[oid] = oc
        link_ids = [
            x["other_id"] if x["task_id"] == task_id
            else x["task_id"]
            for x in sims if x["status"] == "confirmed"
        ]
        links = []
        for oid in link_ids:
            ot = conn.execute(
                text("SELECT id, title, code FROM sup_tasks"
                     " WHERE id = :i"),
                {"i": oid},
            ).mappings().first()
            if not ot:
                continue
            last = conn.execute(
                text(
                    "SELECT progress_note, progress_pct,"
                    " report_status, period_end FROM sup_reports"
                    " WHERE task_id = :i"
                    " AND submitted_at IS NOT NULL"
                    " ORDER BY id DESC LIMIT 1"
                ),
                {"i": oid},
            ).mappings().first()
            links.append({
                "task_id": oid, "title": ot["title"],
                "code": ot["code"],
                "latest": dict(last) if last else None,
            })
    return {
        **_task_out(r, {}),
        "steps": [dict(s) for s in steps],
        "current_report": current,
        "open_reports": open_reports,
        "last_submitted": last_submitted,
        "dept_lines": dept_lines,
        "directives": [dict(d) for d in directives],
        "changes": [dict(c) for c in changes],
        "assessments": [
            {k: a[k] for k in (
                "id", "note", "file_name", "status",
                "created_by", "created_at")}
            for a in assessments
        ],
        "links": links,
        # 质检结果 + 待确认相似候选只给督办专责
        **({
            "checks": [dict(c) for c in checks],
            "similar_candidates": [
                {
                    "id": x["id"],
                    "other_id": x["other_id"]
                    if x["task_id"] == task_id else x["task_id"],
                    "other_code": (
                        oid_code.get(
                            x["other_id"]
                            if x["task_id"] == task_id
                            else x["task_id"])),
                    "reason": x["reason"],
                    "status": x["status"],
                }
                for x in sims if x["status"] == "pending"
            ],
        } if _is_inspector(name) else {}),
        "held_by": held,
        "completion_score_required": bool(comp.get("score")),
    }


def _extra_value_bad(fd, v, dept_names) -> str | None:
    """自定义字段值校验；user 型返回 "user" 由调用方查名单。"""
    t = fd["type"]
    if t == "text":
        return None if isinstance(v, str) else "not a string"
    if t == "number":
        if isinstance(v, bool):
            return "not a number"
        try:
            f = float(v)
        except (TypeError, ValueError):
            return "not a number"
        return None if math.isfinite(f) else "not a number"
    if t == "date":
        try:
            datetime.date.fromisoformat(str(v))
        except ValueError:
            return "not a date"
        return None
    if t == "select":
        return (
            None if v in (fd.get("options") or []) else "not in options"
        )
    if t == "dept":
        return None if v in dept_names else "unknown dept"
    if t == "user":
        return "user"
    return "bad type"


def sup_create_task(request: Request, body: dict):
    """新建任务两条通道（都只认 browser 会话）：
    - 督办专责：manual 来源类别，多责任部门/配合部门/各部门皆可；
    - 部门管理员：dept 来源类别"部门自行申报"，只能申报本部门
      为唯一责任部门，任务记 self_declared，由主要负责人在
      落实审批时定是否纳入督办。
    选定部门后其管理员/负责人/分管领导自动带出；编号和流水号
    由系统生成。"""
    name, err = _require_browser(request)
    if err:
        return err
    category_id = body.get("category_id")
    title = (body.get("title") or "").strip()
    assign_date = (body.get("assign_date") or "").strip()
    deadline = (body.get("deadline") or "").strip()
    org = _org_map()
    depts = {d["id"]: d for d in org["departments"]}
    # 责任部门集合：all_depts 展开全部启用部门；否则 dept_ids 或
    # 单部门 dept_id（旧调用兼容）
    raw_assist = body.get("assist_dept_ids") or []
    if not isinstance(raw_assist, list):
        return JSONResponse({"error": "assist_dept_ids must be a list"},
                            400)
    try:
        assist_ids = [int(x) for x in raw_assist]
        if body.get("all_depts"):
            resp_ids = [
                d["id"] for d in org["departments"] if d["enabled"]]
        else:
            raw = body.get("dept_ids")
            if raw is None:
                raw = ([body.get("dept_id")]
                       if body.get("dept_id") else [])
            if not isinstance(raw, list):
                return JSONResponse(
                    {"error": "dept_ids must be a list"}, 400)
            resp_ids = list(dict.fromkeys(int(x) for x in raw))
    except (TypeError, ValueError):
        return JSONResponse({"error": "bad dept id"}, 400)
    assist_ids = [x for x in assist_ids if x not in resp_ids]
    if not (category_id and title and resp_ids and deadline):
        return JSONResponse(
            {"error": "category_id/title/dept_id(s)/deadline"
                      " required"},
            400,
        )
    status_in = (body.get("status") or "").strip() or "推进中"
    if status_in not in ("推进中", "已完成", "延期", "滞后"):
        return JSONResponse(
            {"error": "status must be 推进中/已完成/延期/滞后"}, 400)
    for k in ("deadline", "assign_date"):
        v = (body.get(k) or "").strip()
        if v and not _safe_date(v):
            return JSONResponse(
                {"error": f"{k} must be an ISO date"}, 400)
    if any(i not in depts for i in resp_ids + assist_ids):
        return JSONResponse({"error": "no such department"}, 400)
    dept_id = resp_ids[0]  # 主责任部门（列表展示/旧字段冗余）
    dept = depts[dept_id]
    roles = dept["roles"]

    def _pick(field, default=None):
        v = (body.get(field) or "").strip()
        return v or default

    fields = {
        "category_id": category_id,
        "assign_date": assign_date,
        "title": title,
        "dept_id": dept_id,
        "lead_leader": _pick("lead_leader", roles.get("leader")),
        "dept_admin": _pick("dept_admin", roles.get("admin")),
        "dept_head": _pick("dept_head", roles.get("head")),
        "issue_leader": _pick("issue_leader"),
        "principal": _pick("principal", org["principal"]),
        "executor": _pick("executor"),
        "accept_criteria": _pick("accept_criteria", ""),
        "deadline": deadline,
        "progress": _pick("progress", ""),
        "status": status_in,
        "remark": _pick("remark", ""),
        "created_by": name,
    }
    with engine.begin() as conn:
        cat = conn.execute(
            text(
                "SELECT id, name, code, enabled, config"
                " FROM sup_categories WHERE id = :c"
            ),
            {"c": category_id},
        ).mappings().first()
        if not cat or not cat.enabled:
            return JSONResponse(
                {"error": "no such (enabled) category"}, 400
            )
        cat_cfg = json.loads(cat["config"])
        declaring = not _is_inspector(name)
        if declaring:
            # 部门自行申报：dept 来源类别 + 唯一责任部门是本人
            # 管理的部门 + 不带配合部门
            if (
                "dept" not in (cat_cfg.get("sources") or [])
                or body.get("all_depts")
                or len(resp_ids) != 1
                or resp_ids[0] not in _my_admin_depts(name)
                or assist_ids
            ):
                return JSONResponse(
                    {"error": "self-declare: dept source, own "
                              "single dept, no assist required"},
                    403,
                )
            # 主要负责人只能取部门配置——申报人不得覆盖成
            # 自己再自批 included=false；同理三类部门角色和
            # 下达领导全部按部门/组织带出，不采用 body 值，
            # 防止申报人借可见角色把任务暴露给任意用户
            fields["principal"] = org["principal"]
            fields["lead_leader"] = roles.get("leader")
            fields["dept_admin"] = roles.get("admin")
            fields["dept_head"] = roles.get("head")
            fields["issue_leader"] = ""
            fields["self_declared"] = True
        elif "manual" not in (cat_cfg.get("sources") or []):
            return JSONResponse(
                {"error": "manual source not enabled for category"},
                400,
            )
        # 类别配置的必填字段在建单时强制
        for f in (cat_cfg.get("required") or []):
            k = FIELD_FORM.get(f)
            v = assist_ids if k == "assist_dept_ids" \
                else fields.get(k)
            if k and not v:
                return JSONResponse(
                    {"error": f"required by category: {f}"}, 400)
        # 分类层级：值与 config.levels 位置对齐；field:"dept" 级
        # 由责任部门自动带出（S6）
        levels_cfg = cat_cfg.get("levels") or []
        raw_cl = body.get("classify") or []
        if not isinstance(raw_cl, list) \
                or len(raw_cl) > len(levels_cfg):
            return JSONResponse(
                {"error": "classify: 超出类别层级数"}, 400)
        classify = ["" if v is None else str(v) for v in raw_cl]
        classify += [""] * (len(levels_cfg) - len(classify))
        for i, lv in enumerate(levels_cfg):
            if lv.get("field") == "dept":
                classify[i] = dept["name"]
        fields["classify"] = json.dumps(classify, ensure_ascii=False)
        # 自定义字段：只收声明过的 key，按类型校验值（S6）
        cf_defs = {
            f["key"]: f
            for f in (cat_cfg.get("custom_fields") or [])
        }
        extra_in = body.get("extra") or {}
        if not isinstance(extra_in, dict):
            return JSONResponse({"error": "extra must be an object"}, 400)
        extra = {}
        directory = None
        dept_names = {d["name"] for d in org["departments"]}
        for k, v in extra_in.items():
            fd = cf_defs.get(k)
            if not fd:
                return JSONResponse(
                    {"error": f"extra: unknown field {k}"}, 400)
            if v is None or v == "":
                continue
            bad = _extra_value_bad(fd, v, dept_names)
            if bad == "user":
                if directory is None:
                    directory = _users_directory() or {}
                if not directory.get(v):
                    return JSONResponse(
                        {"error": f"extra: unknown user {v}"}, 400)
            elif bad:
                return JSONResponse(
                    {"error": f"extra: {k} {bad}"}, 400)
            extra[k] = v
        for k, fd in cf_defs.items():
            if fd.get("required") and k not in extra:
                return JSONResponse(
                    {"error": f"extra: {k} required"}, 400)
        fields["extra"] = json.dumps(extra, ensure_ascii=False)
        task_id, code, seq = _insert_task_rows(
            conn, cat["id"], cat["code"], depts, fields,
            resp_ids, assist_ids)
    # S18：相似比对在事务提交后跑——模型慢/挂不拖垮建单
    _find_similar(task_id, fields.get("title", ""))
    return {"ok": True, "code": code, "seq": seq}


def _insert_task_rows(conn, cat_id, cat_code, depts, fields,
                      resp_ids, assist_ids):
    """编号/流水号 + 写任务行 + 建部门线。专责确认下发即生效（直接 active
    并生成本期 open 填报单），砍掉繁琐的前置部门落实派单与多级落实审批。"""
    seq = (
        conn.execute(
            text(
                "SELECT COALESCE(MAX(seq), 0) + 1 AS s FROM sup_tasks"
                " WHERE category_id = :c"
            ),
            {"c": cat_id},
        ).scalar()
    )
    fields["seq"] = seq
    fields["code"] = (
        f"{cat_code}-{datetime.date.today().year}-{seq:04d}"
    )
    fields["stage"] = "active"
    line_status = "active"
    task_id = conn.execute(
        text(
            "INSERT INTO sup_tasks ("
            + ", ".join(fields.keys())
            + ", created_at) VALUES ("
            + ", ".join(f":{k}" for k in fields.keys())
            + ", now()) RETURNING id"
        ),
        fields,
    ).scalar()
    single_resp = len(resp_ids) == 1
    for did in resp_ids:
        r = depts[did]["roles"]
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id,"
                " kind, dept_admin, dept_head, lead_leader,"
                " executor, accept_criteria, deadline, feedback_freq, status)"
                " VALUES (:t, :d, 'resp', :a, :h, :l, :ex, :ac, :dl, :fq, :st)"
            ),
            {
                "t": task_id,
                "d": did,
                "a": (fields.get("dept_admin") if single_resp else None) or r.get("admin"),
                "h": (fields.get("dept_head") if single_resp else None) or r.get("head"),
                "l": (fields.get("lead_leader") if single_resp else None) or r.get("leader"),
                "ex": (fields.get("executor") if single_resp else None) or None,
                "ac": fields.get("accept_criteria") or None,
                "dl": fields.get("deadline") or None,
                "fq": fields.get("feedback_freq") or None,
                "st": line_status,
            },
        )
    for did in assist_ids:
        r = depts[did]["roles"]
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id,"
                " kind, dept_admin, dept_head, lead_leader, status)"
                " VALUES (:t, :d, 'assist', :a, :h, :l, 'active')"
            ),
            {"t": task_id, "d": did, "a": r.get("admin"),
             "h": r.get("head"), "l": r.get("leader")},
        )
    if fields.get("status") != "已完成":
        from app.reports import _seed_task_open_reports
        _seed_task_open_reports(conn, task_id, cat_id, resp_ids)
    return task_id, fields["code"], seq


async def sup_update_task(task_id: int, request: Request):
    """调整/修改任务（督办专责、督办管理员或主要负责人切换纳入状态）：支持修改任务内容、
    类别、责任/配合部门、时限、反馈频率、状态、完成标准、牵头领导、备注、分类与是否纳入督办。"""
    name, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    is_mgr = _is_inspector(name) or _is_sup_admin(name) or _is_admin(name)
    if not is_mgr and not (_is_principal(name) and set(body.keys()) <= {"included"}):
        return JSONResponse({"error": "inspectors or admins only"}, 403)
    org = _org_map()
    depts = {d["id"]: d for d in org["departments"]}
    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"),
            {"i": task_id},
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "not found"}, 404)
        sets, params = [], {"i": task_id}
        editable = (
            "title", "deadline", "status", "feedback_freq",
            "accept_criteria", "remark", "lead_leader", "issue_leader",
            "assign_date",
        )
        for k in editable:
            if k in body:
                v = body[k]
                if k == "title" and not str(v or "").strip():
                    return JSONResponse({"error": "title cannot be empty"}, 400)
                if k == "status" and v not in ("推进中", "已完成", "延期", "滞后"):
                    return JSONResponse({"error": "invalid status"}, 400)
                sets.append(f"{k} = :{k}")
                params[k] = str(v).strip() if v is not None else None
        if "included" in body:
            sets.append("included = :included")
            params["included"] = bool(body["included"])
        new_cat_id = task["category_id"]
        if "category_id" in body and body["category_id"]:
            cid = int(body["category_id"])
            if not conn.execute(text("SELECT 1 FROM sup_categories WHERE id = :c"), {"c": cid}).first():
                return JSONResponse({"error": "category not found"}, 404)
            sets.append("category_id = :category_id")
            params["category_id"] = cid
            new_cat_id = cid
        if "classify" in body and isinstance(body["classify"], list):
            sets.append("classify = :classify")
            params["classify"] = json.dumps([str(x) for x in body["classify"]], ensure_ascii=False)
        if "dept_ids" in body and isinstance(body["dept_ids"], list):
            resp_ids = [int(d) for d in body["dept_ids"] if int(d) in depts]
            if not resp_ids:
                return JSONResponse({"error": "at least one valid responsibility department required"}, 400)
            resp_ids = list(dict.fromkeys(resp_ids))
            sets.append("dept_id = :dept_id")
            params["dept_id"] = resp_ids[0]
            r0 = depts[resp_ids[0]]["roles"]
            sets.append("dept_admin = :da")
            sets.append("dept_head = :dh")
            params["da"] = r0.get("admin")
            params["dh"] = r0.get("head")
            if "lead_leader" not in body:
                sets.append("lead_leader = :ll")
                params["ll"] = r0.get("leader")
            existing_resp = {
                r.dept_id for r in conn.execute(
                    text("SELECT dept_id FROM sup_task_depts WHERE task_id = :t AND kind = 'resp'"),
                    {"t": task_id},
                ).all()
            }
            for did in existing_resp - set(resp_ids):
                conn.execute(
                    text("DELETE FROM sup_reports WHERE task_id = :t AND dept_id = :d AND submitted_at IS NULL"),
                    {"t": task_id, "d": did},
                )
                conn.execute(
                    text("DELETE FROM sup_task_depts WHERE task_id = :t AND dept_id = :d AND kind = 'resp'"),
                    {"t": task_id, "d": did},
                )
            added = []
            for did in resp_ids:
                if did not in existing_resp:
                    rr = depts[did]["roles"]
                    conn.execute(
                        text(
                            "INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_admin, dept_head, lead_leader, status)"
                            " VALUES (:t, :d, 'resp', :a, :h, :l, 'active')"
                        ),
                        {"t": task_id, "d": did, "a": rr.get("admin"), "h": rr.get("head"), "l": rr.get("leader")},
                    )
                    added.append(did)
            if added and task["stage"] != "archived":
                from app.reports import _seed_task_open_reports
                _seed_task_open_reports(conn, task_id, new_cat_id, added)
        if "assist_ids" in body and isinstance(body["assist_ids"], list):
            assist_ids = [int(d) for d in body["assist_ids"] if int(d) in depts]
            conn.execute(
                text("DELETE FROM sup_task_depts WHERE task_id = :t AND kind = 'assist'"),
                {"t": task_id},
            )
            for did in dict.fromkeys(assist_ids):
                rr = depts[did]["roles"]
                conn.execute(
                    text(
                        "INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_admin, dept_head, lead_leader, status)"
                        " VALUES (:t, :d, 'assist', :a, :h, :l, 'active')"
                    ),
                    {"t": task_id, "d": did, "a": rr.get("admin"), "h": rr.get("head"), "l": rr.get("leader")},
                )
        if sets:
            conn.execute(
                text(f"UPDATE sup_tasks SET {', '.join(sets)} WHERE id = :i"),
                params,
            )
    return {"ok": True, "id": task_id}


async def sup_delete_task(task_id: int, request: Request):
    """删除误建任务（督办专责或督办管理员）。"""
    _, err = _require_inspector_or_admin(request)
    if err:
        return err
    with engine.begin() as conn:
        exists = conn.execute(
            text("SELECT 1 FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).first()
        if not exists:
            return JSONResponse({"error": "not found"}, 404)
        for tbl in (
            "sup_report_checks", "sup_steps", "sup_reports",
            "sup_directives", "sup_changes", "sup_assessments",
            "sup_task_depts",
        ):
            conn.execute(text(f"DELETE FROM {tbl} WHERE task_id = :i"), {"i": task_id})
        conn.execute(
            text("DELETE FROM sup_similar WHERE task_id = :i OR other_id = :i"),
            {"i": task_id},
        )
        conn.execute(text("DELETE FROM sup_tasks WHERE id = :i"), {"i": task_id})
    return {"ok": True}


STEP_ROLES = ("dept_head", "lead_leader", "issue_leader", "principal")


def _resolve_steps(task, step_cfgs):
    """把 [{role, kind}] 配置解析成人：approve 步相邻同人合并；
    read 步同人只留一条、不卡流程。
    返回 (approve_pairs, read_pairs, missing)——missing 是
    approve 步配了但任务上没填人的角色。"""
    approve, read, missing = [], [], []
    for sc in step_cfgs or []:
        role = sc.get("role")
        kind = sc.get("kind", "approve")
        person = task[role] if role in STEP_ROLES else None
        if not person:
            if kind != "read":
                missing.append(role)
            continue
        if kind == "read":
            if person not in [p for _, p in read]:
                read.append((role, person))
            continue
        if approve and approve[-1][1] == person:
            continue  # 相邻同一人只批一次
        approve.append((role, person))
    return approve, read, missing


def _stage_step_cfgs(cat_config: dict, stage: str,
                     report_kind: str = ""):
    """某环节的步骤配置：accept/completion/change 直接取 steps；
    report 按 period_kind 找对应周期。"""
    if stage == "report":
        periods = (cat_config.get("report") or {}).get("periods") or []
        for p in periods:
            if p.get("period") == report_kind:
                return p.get("steps") or []
        return []
    return ((cat_config.get(stage) or {}).get("steps")) or []


def _cat_config(conn, category_id) -> dict:
    cat = conn.execute(
        text("SELECT config FROM sup_categories WHERE id = :c"),
        {"c": category_id},
    ).mappings().first()
    return json.loads(cat["config"]) if cat else {}


async def sup_dept_note(task_id: int, request: Request):
    """配合部门补充进展（S7）：assist 线的部门管理员/负责人在本
    部门线上追加一条进展记录，不走审批、非必填。"""
    name, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    note = (body.get("note") or "").strip()
    if not note:
        return JSONResponse({"error": "note required"}, 400)
    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"),
            {"i": task_id},
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "not found"}, 404)
        lines = _task_lines(conn, task_id)
        my_depts = _my_dept_roles(name)
        if not _task_visible(
            task, name, _inspectors(), my_depts,
            {l["dept_id"] for l in lines},
            set().union(*(_line_people(l) for l in lines))
            if lines else None,
        ):
            return JSONResponse({"error": "not found"}, 404)
        want = body.get("dept_id")
        line = next(
            (l for l in lines
             if l["kind"] == "assist" and l["dept_id"] in my_depts
             and (want is None or l["dept_id"] == want)),
            None,
        )
        if not line:
            return JSONResponse(
                {"error": "not an assist dept admin/head"}, 403,
            )
        notes = list(line["notes"] or [])
        notes.append({
            "author": name, "note": note,
            "at": datetime.datetime.now(
                datetime.timezone.utc).isoformat(),
        })
        conn.execute(
            text(
                "UPDATE sup_task_depts SET notes = CAST(:n AS JSONB)"
                " WHERE id = :i"
            ),
            {"n": json.dumps(notes, ensure_ascii=False),
             "i": line["id"]},
        )
    return {"ok": True}


async def sup_change_create(task_id: int, request: Request):
    """变更/延期申请（S9）：部门线执行人提交新完成标准或新完成
    时限+理由，按类别 change.steps 审批；批过生效，退回终止。
    审批期间周期填报与超期计算照旧。"""
    name, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    new_criteria = (body.get("new_criteria") or "").strip()
    new_deadline = (body.get("new_deadline") or "").strip()
    reason = (body.get("reason") or "").strip()
    if not (new_criteria or new_deadline):
        return JSONResponse(
            {"error": "new_criteria or new_deadline required"}, 400)
    try:
        if new_deadline:
            datetime.date.fromisoformat(new_deadline)
    except ValueError:
        return JSONResponse({"error": "new_deadline: YYYY-MM-DD"}, 400)
    if not reason:
        return JSONResponse({"error": "reason required"}, 400)
    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "not found"}, 404)
        lines = _task_lines(conn, task_id)
        if not _task_visible(
            task, name, _inspectors(), _my_dept_roles(name),
            {l["dept_id"] for l in lines},
            set().union(*(_line_people(l) for l in lines))
            if lines else None,
        ):
            return JSONResponse({"error": "not found"}, 404)
        want = body.get("dept_id") or task["dept_id"]
        line = next(
            (l for l in _resp_lines(lines) if l["dept_id"] == want),
            None,
        )
        if not line:
            return JSONResponse({"error": "no such dept line"}, 404)
        if (
            line["executor"] != name
            and line["dept_id"] not in _user_member_depts(name)
            and line["dept_id"] not in _my_dept_roles(name)
        ):
            return JSONResponse(
                {"error": "only dept member or executor"}, 403)
        # 任务生效（线在办、未归档）才允许申请
        if line["status"] != "active" or task["stage"] == "archived":
            return JSONResponse(
                {"error": "line not active"}, 409)
        # 同线同时只准一个在途申请
        pending = conn.execute(
            text(
                "SELECT 1 FROM sup_changes WHERE task_id = :t"
                " AND dept_id = :d AND status = 'flow'"
            ),
            {"t": task_id, "d": line["dept_id"]},
        ).first()
        if pending:
            return JSONResponse(
                {"error": "change already pending"}, 409)
        # 先解析审批链再落库——缺审批人时不留无步骤的死申请
        cfgs = _stage_step_cfgs(
            _cat_config(conn, task["category_id"]), "change")
        approve, reads, missing = _resolve_steps(
            _dept_ctx(conn, task, line), cfgs)
        if missing:
            return JSONResponse(
                {"error": "approver roles unresolved: "
                          + ", ".join(missing)},
                400,
            )
        ch_id = conn.execute(
            text(
                "INSERT INTO sup_changes (task_id, dept_id,"
                " new_criteria, new_deadline, reason, status,"
                " submitted_by, submitted_at) VALUES"
                " (:t, :d, :c, :dl, :r, 'flow', :u, now())"
                " RETURNING id"
            ),
            {
                "t": task_id, "d": line["dept_id"],
                "c": new_criteria or None,
                "dl": new_deadline or None, "r": reason, "u": name,
            },
        ).scalar()
        _insert_steps(conn, task_id, "change", ch_id, 1,
                      approve, "approve", dept_id=line["dept_id"])
        _insert_steps(conn, task_id, "change", ch_id, 1,
                      reads, "read", start_no=len(approve) + 1,
                      dept_id=line["dept_id"])
        if not approve:
            _finish_change(conn, ch_id)  # 无审批链直接生效
    return {"ok": True, "change_id": ch_id}


def _completion_cfg(conn, task) -> dict:
    """类别销项配置：steps 是 [{role,kind}]，score 是否必评。"""
    cfg = (_cat_config(conn, task["category_id"])
           .get("completion") or {})
    return {
        "steps": cfg.get("steps") or [],
        "score": bool(cfg.get("score")),
    }


def _insert_steps(conn, task_id, stage, report_id, round_,
                  pairs, kind, start_no=1, dept_id=None,
                  defer_read: bool = False):
    """落一轮步骤：approve 第一步 active 其余 pending；
    read 若同轮存在前置 approve 步（defer_read=True），先落 pending 等审批
    通过后再激活（修复 LDZS 部门负责人未审、分管领导就看到待阅的问题）。"""
    for i, (role, person) in enumerate(pairs, start=start_no):
        if kind == "read":
            status = "pending" if defer_read else "active"
        else:
            status = "active" if i == start_no else "pending"
        conn.execute(
            text(
                "INSERT INTO sup_steps (task_id, stage, report_id,"
                " dept_id, round, step_no, role, approver, kind,"
                " status, comment, created_at) VALUES (:t, :s, :rid,"
                " :d, :r, :n, :ro, :a, :k, :st, '', now())"
            ),
            {
                "t": task_id, "s": stage, "rid": report_id,
                "d": dept_id,
                "r": round_, "n": i, "ro": role, "a": person,
                "k": kind, "st": status,
            },
        )


def _finish_report(conn, report_id, last_approver: str = "", last_score: str = ""):
    """填报审批链批完：填报 done + 回写 sup_tasks.progress/status；
    填报状态是"已完成"则该部门线标 done，全部责任线完成才开销项环节（S7）。
    同人跨 report→completion 自动合并只批一次。"""
    conn.execute(
        text("UPDATE sup_reports SET status = 'done' WHERE id = :i"),
        {"i": report_id},
    )
    rep = conn.execute(
        text("SELECT * FROM sup_reports WHERE id = :i"),
        {"i": report_id},
    ).mappings().first()
    task = conn.execute(
        text("SELECT * FROM sup_tasks WHERE id = :i"),
        {"i": rep["task_id"]},
    ).mappings().first()
    # 回写最新审批通过的进展与状态到任务主表，解决任务表与导出「完成情况」永远空白
    if rep["progress_note"] or rep["report_status"]:
        conn.execute(
            text(
                "UPDATE sup_tasks SET progress = COALESCE(NULLIF(:p, ''), progress),"
                " status = CASE WHEN stage = 'archived' THEN status"
                "  WHEN :rs = '已完成' THEN status"
                "  WHEN :rs <> '' THEN :rs ELSE status END"
                " WHERE id = :i"
            ),
            {
                "p": rep["progress_note"] or "",
                "rs": rep["report_status"] or "",
                "i": task["id"],
            },
        )
    if rep["report_status"] != "已完成":
        return
    # 该部门线完成——只标这条线，不依赖任务级 stage（别的线
    # 还在落实/填报时任务未必 active，不能把这条线卡住）
    if rep["dept_id"]:
        conn.execute(
            text(
                "UPDATE sup_task_depts SET status = 'done'"
                " WHERE task_id = :t AND dept_id = :d"
            ),
            {"t": rep["task_id"], "d": rep["dept_id"]},
        )
    lines = _resp_lines(_task_lines(conn, rep["task_id"]))
    if task["stage"] != "active" or (
            lines and any(l["status"] != "done" for l in lines)):
        return
    cfg = _completion_cfg(conn, task)
    conn.execute(
        text(
            "UPDATE sup_reports SET comp_cfgs = :c WHERE id = :i"
        ),
        {"c": json.dumps(cfg), "i": report_id},
    )
    approvers, reads, _ = _resolve_steps(task, cfg["steps"])
    # 同人跨阶段合并：若刚批完 report 的最后审批人与 completion 首步审批人是同一人，
    # 且不需要打分（或已在本次带入评分），自动跳过重复审批！
    if (
        approvers
        and last_approver
        and approvers[0][1] == last_approver
        and (not cfg["score"] or last_score in ("优秀", "良好", "合格", "未完成"))
    ):
        approvers = approvers[1:]
    round_ = conn.execute(
        text(
            "SELECT COALESCE(MAX(round), 0) + 1 AS r FROM sup_steps"
            " WHERE task_id = :t AND stage = 'completion'"
        ),
        {"t": task["id"]},
    ).scalar()
    _insert_steps(
        conn, task["id"], "completion", report_id, round_,
        approvers, "approve",
    )
    _insert_steps(
        conn, task["id"], "completion", report_id, round_,
        reads, "read", start_no=len(approvers) + 1,
        defer_read=bool(approvers),
    )
    if not approvers:
        _finish_completion(conn, task["id"], last_score if cfg["score"] else "")


def _finish_completion(conn, task_id, score):
    """销项最后一步批完：评为"未完成"回推进中继续填报；
    其余评分（或类别不评分）归档——不再生成新填报期。"""
    if score == "未完成":
        conn.execute(
            text(
                "UPDATE sup_tasks SET status = '推进中',"
                " score = :s WHERE id = :i"
            ),
            {"s": score, "i": task_id},
        )
        # 回推进中：已完成的部门线重新激活，下周期继续填报
        conn.execute(
            text(
                "UPDATE sup_task_depts SET status = 'active'"
                " WHERE task_id = :i AND status = 'done'"
            ),
            {"i": task_id},
        )
    else:
        conn.execute(
            text(
                "UPDATE sup_tasks SET stage = 'archived',"
                " status = '已完成', score = :s WHERE id = :i"
            ),
            {"s": score or None, "i": task_id},
        )


def _finish_change(conn, change_id: int):
    """变更申请末步批过：新标准/时限落到该部门线（主责任线
    同步任务级冗余字段），申请记 approved。"""
    ch = conn.execute(
        text("SELECT * FROM sup_changes WHERE id = :i"),
        {"i": change_id},
    ).mappings().first()
    conn.execute(
        text(
            "UPDATE sup_changes SET status = 'approved',"
            " decided_at = now() WHERE id = :i"
        ),
        {"i": change_id},
    )
    sets, params = [], {}
    if ch["new_criteria"]:
        sets.append("accept_criteria = :nc")
        params["nc"] = ch["new_criteria"]
    if ch["new_deadline"]:
        sets.append("deadline = :nd")
        params["nd"] = ch["new_deadline"]
    if not sets:
        return
    conn.execute(
        text(
            f"UPDATE sup_task_depts SET {', '.join(sets)}"
            " WHERE task_id = :t AND dept_id = :d"
        ),
        {**params, "t": ch["task_id"], "d": ch["dept_id"]},
    )
    task = conn.execute(
        text("SELECT dept_id FROM sup_tasks WHERE id = :i"),
        {"i": ch["task_id"]},
    ).mappings().first()
    if task and task["dept_id"] == ch["dept_id"]:
        conn.execute(
            text(
                f"UPDATE sup_tasks SET {', '.join(sets)}"
                " WHERE id = :i"
            ),
            {**params, "i": ch["task_id"]},
        )


async def sup_step_act(step_id: int, request: Request):
    """审批一步：{action: approve|reject, comment}。
    approve 推进到下一步，最后一步通过后任务生效；
    reject（须填意见）退回落实人，可改后重新提交开新一轮。"""
    name, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    action = body.get("action")
    comment = (body.get("comment") or "").strip()
    if action == "reject" and not comment:
        return JSONResponse(
            {"error": "comment required for reject"}, 400
        )
    with engine.begin() as conn:
        step = conn.execute(
            text("SELECT * FROM sup_steps WHERE id = :i"), {"i": step_id}
        ).mappings().first()
        if not step:
            return JSONResponse({"error": "not found"}, 404)
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"),
            {"i": step["task_id"]},
        ).mappings().first()
        if step["approver"] != name:
            return JSONResponse(
                {"error": "not the current approver"}, 403
            )
        if step["status"] != "active":
            return JSONResponse(
                {"error": "step not awaiting action"}, 409
            )
        if step["kind"] == "read":
            # 查阅步骤：只能标记已阅，不卡流程
            if action != "read":
                return JSONResponse(
                    {"error": "read step accepts action 'read' only"},
                    400,
                )
            conn.execute(
                text(
                    "UPDATE sup_steps SET status = 'read',"
                    " acted_at = now() WHERE id = :i"
                ),
                {"i": step_id},
            )
            return {"ok": True}
        if action == "approve":
            score = (body.get("score") or "").strip()
            if step["stage"] == "completion":
                # 销项审批：类别配置了评分则必须给档；
                # 这步是不是最后一步决定要不要立刻要分
                nxt_exists = conn.execute(
                    text(
                        "SELECT 1 FROM sup_steps WHERE task_id = :t"
                        " AND stage = 'completion' AND round = :r"
                        " AND step_no > :n AND kind = 'approve'"
                        " AND status = 'pending'"
                    ),
                    {
                        "t": step["task_id"], "r": step["round"],
                        "n": step["step_no"],
                    },
                ).first()
                # 评分开关按开销项时的快照读——在途不随配置改动
                snap = conn.execute(
                    text(
                        "SELECT comp_cfgs FROM sup_reports"
                        " WHERE id = :i"
                    ),
                    {"i": step["report_id"]},
                ).scalar()
                cfg = (
                    json.loads(snap) if snap
                    else _completion_cfg(conn, task)
                )
                if score and not cfg["score"]:
                    return JSONResponse(
                        {"error": "score not enabled "
                                  "for this category"}, 400,
                    )
                if not cfg["score"] or nxt_exists:
                    score = ""
                elif score not in ("优秀", "良好", "合格", "未完成"):
                    return JSONResponse(
                        {"error": "score required: "
                                  "优秀/良好/合格/未完成"},
                        400,
                    )
            else:
                score = ""
            conn.execute(
                text(
                    "UPDATE sup_steps SET status = 'approved',"
                    " comment = :c, acted_at = now() WHERE id = :i"
                ),
                {"c": comment, "i": step_id},
            )
            nxt = conn.execute(
                text(
                    "UPDATE sup_steps SET status = 'active'"
                    " WHERE task_id = :t AND stage = :s"
                    " AND report_id IS NOT DISTINCT FROM :rid"
                    " AND round = :r AND step_no = :n"
                    " AND status = 'pending' AND kind = 'approve'"
                    " AND dept_id IS NOT DISTINCT FROM :d"
                ),
                {
                    "t": step["task_id"], "s": step["stage"],
                    "rid": step["report_id"],
                    "r": step["round"], "n": step["step_no"] + 1,
                    "d": step["dept_id"],
                },
            )
            if nxt.rowcount == 0:
                # 本轮 approve 全部通过：激活同轮延迟的 read（待阅）步
                conn.execute(
                    text(
                        "UPDATE sup_steps SET status = 'active'"
                        " WHERE task_id = :t AND stage = :s"
                        " AND report_id IS NOT DISTINCT FROM :rid"
                        " AND round = :r AND kind = 'read'"
                        " AND status = 'pending'"
                        " AND dept_id IS NOT DISTINCT FROM :d"
                    ),
                    {
                        "t": step["task_id"], "s": step["stage"],
                        "rid": step["report_id"], "r": step["round"],
                        "d": step["dept_id"],
                    },
                )
                # 最后一步批完：按环节推进主体状态
                if step["stage"] == "report" and step["report_id"]:
                    _finish_report(
                        conn, step["report_id"],
                        last_approver=name,
                        last_score=(body.get("score") or "").strip(),
                    )
                elif step["stage"] == "completion":
                    _finish_completion(conn, step["task_id"], score)
                elif step["stage"] == "change" and step["report_id"]:
                    _finish_change(conn, step["report_id"])
                elif step["stage"] == "assess" and step["report_id"]:
                    conn.execute(
                        text(
                            "UPDATE sup_assessments"
                            " SET status = 'archived',"
                            " decided_at = now() WHERE id = :i"
                        ),
                        {"i": step["report_id"]},
                    )
        elif action == "reject":
            conn.execute(
                text(
                    "UPDATE sup_steps SET status = 'rejected',"
                    " comment = :c, acted_at = now() WHERE id = :i"
                ),
                {"c": comment, "i": step_id},
            )
            # 退回：回到该环节该部门线的提交人手里，不影响其他线
            if step["stage"] in ("report", "completion") \
                    and step["report_id"]:
                conn.execute(
                    text(
                        "UPDATE sup_reports SET status = 'open'"
                        " WHERE id = :i"
                    ),
                    {"i": step["report_id"]},
                )
                # 退回作废同轮剩余 pending 步——否则 generation 的
                # "有 pending 销项不生成"检查会让任务永远不出新期
                conn.execute(
                    text(
                        "UPDATE sup_steps SET status = 'voided'"
                        " WHERE task_id = :t AND stage = :s"
                        " AND report_id = :r AND round = :d"
                        " AND status = 'pending'"
                    ),
                    {
                        "t": step["task_id"], "s": step["stage"],
                        "r": step["report_id"], "d": step["round"],
                    },
                )
            elif step["stage"] == "change" and step["report_id"]:
                conn.execute(
                    text(
                        "UPDATE sup_changes SET status = 'rejected',"
                        " decided_at = now() WHERE id = :i"
                    ),
                    {"i": step["report_id"]},
                )
                # 与填报/销项退回一致：作废同轮剩余 pending 步
                conn.execute(
                    text(
                        "UPDATE sup_steps SET status = 'voided'"
                        " WHERE task_id = :t AND stage = 'change'"
                        " AND report_id = :r AND round = :d"
                        " AND status = 'pending'"
                    ),
                    {
                        "t": step["task_id"], "r": step["report_id"],
                        "d": step["round"],
                    },
                )
            elif step["stage"] == "assess" and step["report_id"]:
                conn.execute(
                    text(
                        "UPDATE sup_assessments"
                        " SET status = 'rejected',"
                        " decided_at = now() WHERE id = :i"
                    ),
                    {"i": step["report_id"]},
                )
        else:
            return JSONResponse({"error": "unknown action"}, 400)
    return {"ok": True}


def _my_todos(name: str) -> list[dict]:
    """统一待办清单（不拆部门/个人双池）：
    1. 本部门/中心（含下属班组）所有本期未填报任务 + 我曾填报/退回修改的待填报任务；
    2. 轮到我审批或待阅的步骤；
    3. 领导新批示（督办专责及曾填报该任务的经办人直接可见并可确认）；
    4. 月报催办（部门负责人）。"""
    dept_admin_of = _my_admin_depts(name)
    if (_is_admin(name) or _is_sup_admin(name)) and not (
        _is_inspector(name)
        or _is_principal(name)
        or dept_admin_of
        or _my_head_depts(name)
        or _my_leader_depts(name)
    ):
        return []
    member_depts = _user_member_depts(name)
    with engine.connect() as conn:
        steps = conn.execute(
            text(
                "SELECT s.*, t.title, t.code FROM sup_steps s"
                " JOIN sup_tasks t ON t.id = s.task_id"
                " WHERE s.approver = :u AND s.status = 'active'"
                " AND s.round = ("
                "   SELECT MAX(round) FROM sup_steps s2"
                "   WHERE s2.task_id = s.task_id AND s2.stage = s.stage"
                "   AND s2.report_id IS NOT DISTINCT FROM s.report_id"
                "   AND s2.dept_id IS NOT DISTINCT FROM s.dept_id"
                " ) ORDER BY s.id"
            ),
            {"u": name},
        ).mappings().all()
        # 统一待填报：我是经办人 OR 属于本部门/中心（含下属班组）且本期 open 未交
        reports = conn.execute(
            text(
                "SELECT DISTINCT ON (r.id) r.*, t.title, t.code, d.executor AS line_executor"
                " FROM sup_reports r"
                " JOIN sup_tasks t ON t.id = r.task_id"
                " JOIN sup_task_depts d ON d.task_id = r.task_id"
                " AND d.dept_id = r.dept_id"
                " WHERE r.status = 'open' AND t.stage != 'archived'"
                " AND (d.executor = :u OR d.dept_id = ANY(:mids))"
                " ORDER BY r.id"
            ),
            {"u": name, "mids": list(member_depts)},
        ).mappings().all()
    todos = [
        {
            "kind": "report_fill",
            "task_id": r["task_id"], "title": r["title"],
            "code": r["code"], "report_id": r["id"],
            "period_end": r["period_end"], "late": r["late"],
            "dept_id": r["dept_id"],
        }
        for r in reports
    ] + [
        {
            "kind": (
                "read" if s["kind"] == "read" else
                "completion_approve" if s["stage"] == "completion" else
                "change_approve" if s["stage"] == "change" else
                "assess_approve" if s["stage"] == "assess"
                else "report_approve"
            ),
            "task_id": s["task_id"], "title": s["title"],
            "code": s["code"], "step_id": s["id"], "role": s["role"],
            "stage": s["stage"], "dept_id": s["dept_id"],
        }
        for s in steps
    ]
    # 销项末步且开评分的待办标 score_required——批量通过
    # 会 400，前端不给勾选（连接已随 with 归还，这里单开）
    if any(td.get("kind") == "completion_approve" for td in todos):
        with engine.connect() as conn2:
            for td in todos:
                if td.get("kind") != "completion_approve":
                    continue
                st = next(x for x in steps
                          if x["id"] == td["step_id"])
                snap = conn2.execute(
                    text(
                        "SELECT comp_cfgs FROM sup_reports"
                        " WHERE id = :i"),
                    {"i": st["report_id"]},
                ).scalar()
                later = conn2.execute(
                    text(
                        "SELECT 1 FROM sup_steps WHERE task_id = :t"
                        " AND stage = 'completion'"
                        " AND report_id IS NOT DISTINCT FROM :r"
                        " AND round = :ro AND kind = 'approve'"
                        " AND step_no > :n"
                        " AND status IN ('pending', 'active')"),
                    {"t": st["task_id"], "r": st["report_id"],
                     "ro": st["round"], "n": st["step_no"]},
                ).first()
                td["score_required"] = bool(
                    (json.loads(snap) if snap else {}).get("score")
                ) and not later
    # 领导最新批示（向下流转）：督办专责全见；责任部门/中心全体成员在统一待办中均可见
    with engine.connect() as conn:
        if _is_inspector(name):
            dirs = conn.execute(
                text(
                    "SELECT d.*, t.title, t.code FROM sup_directives d"
                    " JOIN sup_tasks t ON t.id = d.task_id"
                    " WHERE d.acked_at IS NULL ORDER BY d.id"
                )
            ).mappings().all()
        else:
            dirs = conn.execute(
                text(
                    "SELECT DISTINCT d.*, t.title, t.code FROM sup_directives d"
                    " JOIN sup_tasks t ON t.id = d.task_id"
                    " LEFT JOIN sup_task_depts td ON td.task_id = t.id AND td.kind = 'resp'"
                    " WHERE d.acked_at IS NULL"
                    " AND (t.executor = :u OR td.executor = :u OR td.dept_id = ANY(:mids) OR t.dept_id = ANY(:mids))"
                    " ORDER BY d.id"
                ),
                {"u": name, "mids": list(member_depts)},
            ).mappings().all()
    todos += [
        {
            "kind": "directive", "task_id": d["task_id"],
            "title": d["title"], "code": d["code"],
            "directive_id": d["id"], "author": d["author"],
            "text": d["text"],
        }
        for d in dirs
    ]
    # S24 月报催办：被催的部门月报挂到该部门负责人的待办，
    # 取锁编辑（进编辑器）即消
    with engine.connect() as conn:
        urged = conn.execute(
            text(
                "SELECT m.id, i.month, m.status, m.dept_id,"
                " d.name AS dept_name FROM sup_mreports m"
                " JOIN sup_mreport_issues i ON i.id = m.issue_id"
                " JOIN departments d ON d.id = m.dept_id"
                " JOIN dept_roles r ON r.dept_id = m.dept_id"
                " AND r.role = 'head' AND r.username = :u"
                " WHERE m.urged_at IS NOT NULL"
                " AND m.status IN ('draft', 'rejected')"
                " ORDER BY m.id"
            ),
            {"u": name},
        ).mappings().all()
    todos += [
        {
            "kind": "mr_urge", "task_id": None,
            "mreport_id": m["id"], "month": m["month"],
            "dept_id": m["dept_id"], "dept_name": m["dept_name"],
        }
        for m in urged
    ]
    return todos


def sup_todos(request: Request):
    """我的待办：待我落实的任务 + 当前轮到我审批的步骤。"""
    name, err = _require_user(request)
    if err:
        return err
    return {"todos": _my_todos(name)}


def _find_similar(task_id: int, title: str) -> None:
    """新任务入库后比相似（限定在办、最近 100 条控规模），
    命中写 pending 候选待专责确认。模型调用耗时不可控
    （30s 超时），全程不持有建单事务——模型失败/超时
    只是没有候选，任务已落库不受影响。"""
    try:
        with engine.connect() as conn:
            cands = conn.execute(
                text(
                    "SELECT id, title, deadline FROM sup_tasks"
                    " WHERE id != :i AND stage != 'archived'"
                    " ORDER BY id DESC LIMIT 100"
                ),
                {"i": task_id},
            ).mappings().all()
        hits = _llm_similar(title, [dict(c) for c in cands])
        if not hits:
            return
        with engine.begin() as conn:
            for h in hits:
                # 归一化方向（小 id 在前）——与手工绑定同
                # 一对 (a,b) 不会因插入顺序产生重复行
                a, b = sorted((task_id, int(h["id"])))
                conn.execute(
                    text(
                        "INSERT INTO sup_similar"
                        " (task_id, other_id, reason, status,"
                        " origin, created_at) VALUES"
                        " (:t, :o, :r, 'pending', 'model', now())"
                        " ON CONFLICT (task_id, other_id)"
                        " DO NOTHING"
                    ),
                    {"t": a, "o": b, "r": h["reason"]},
                )
    except Exception:
        pass


def _similar_row(conn, task_id: int, other_id: int):
    return conn.execute(
        text(
            "SELECT * FROM sup_similar WHERE"
            " (task_id = :t AND other_id = :o)"
            " OR (task_id = :o AND other_id = :t)"
        ),
        {"t": task_id, "o": other_id},
    ).mappings().first()


def _similar_status(conn, task_id: int, other_id: int,
                    status: str, name: str):
    row = _similar_row(conn, task_id, other_id)
    if not row:
        return JSONResponse({"error": "not found"}, 404)
    conn.execute(
        text("UPDATE sup_similar SET status = :s WHERE id = :i"),
        {"s": status, "i": row["id"]},
    )
    return {"ok": True}


async def sup_similar_act(task_id: int, other_id: int,
                          request: Request):
    """专责确认/解除相似候选；动作 body.action=confirm|dismiss。"""
    name, err = _require_inspector(request)
    if err:
        return err
    body = await request.json()
    action = (body.get("action") or "").strip()
    if action not in ("confirm", "dismiss"):
        return JSONResponse(
            {"error": "action must be confirm|dismiss"}, 400)
    with engine.begin() as conn:
        return _similar_status(
            conn, task_id, other_id,
            "confirmed" if action == "confirm" else "dismissed",
            name)


async def sup_link_create(task_id: int, request: Request):
    """专责手工绑定两条任务。"""
    name, err = _require_inspector(request)
    if err:
        return err
    body = await request.json()
    other = body.get("other_id")
    other_code = (body.get("other_code") or "").strip()
    with engine.begin() as conn:
        if other_code:
            other = conn.execute(
                text("SELECT id FROM sup_tasks WHERE code = :c"),
                {"c": other_code}).scalar()
            if other is None:
                return JSONResponse(
                    {"error": "other not found"}, 404)
        if not isinstance(other, int) or other <= 0:
            return JSONResponse(
                {"error": "other_id invalid"}, 400)
        if other == task_id:
            return JSONResponse(
                {"error": "other_id invalid"}, 400)
        if not conn.execute(
                text("SELECT 1 FROM sup_tasks WHERE id = :i"),
                {"i": other}).first():
            return JSONResponse({"error": "other not found"}, 404)
        a, b = sorted((task_id, other))
        conn.execute(
            text(
                "INSERT INTO sup_similar (task_id, other_id, reason,"
                " status, origin, created_by, created_at) VALUES"
                " (:t, :o, 'manual', 'confirmed', 'manual', :u,"
                " now())"
                " ON CONFLICT (task_id, other_id)"
                " DO UPDATE SET status = 'confirmed'"
            ),
            {"t": a, "o": b, "u": name},
        )
    return {"ok": True}


async def sup_link_delete(task_id: int, other_id: int,
                          request: Request):
    """专责解除绑定。"""
    name, err = _require_inspector(request)
    if err:
        return err
    with engine.begin() as conn:
        conn.execute(
            text(
                "DELETE FROM sup_similar WHERE"
                " (task_id = :t AND other_id = :o)"
                " OR (task_id = :o AND other_id = :t)"
            ),
            {"t": task_id, "o": other_id},
        )
    return {"ok": True}


async def sup_assess_create(task_id: int, request: Request):
    """督办专责发起考核：说明 + 可选佐证文件（base64）。
    类别 assess.steps 为空 → 录入直接归档（预置口径）。"""
    name, err = _require_browser(request)
    if err:
        return err
    if not _is_inspector(name):
        return JSONResponse({"error": "inspectors only"}, 403)
    body = await request.json()
    note = (body.get("note") or "").strip()
    if not note:
        return JSONResponse({"error": "note required"}, 400)
    file_name = (body.get("file_name") or "").strip() or None
    file_data = body.get("file_data") or None
    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"),
            {"i": task_id},
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "not found"}, 404)
        # 任务级环节：角色解析上下文用第一条责任线（部门角色
        # 落到该线部门；任务级角色本就回落任务）。校验先于
        # INSERT——校验不过不能留下已提交的考核行
        line = next(
            (l for l in _resp_lines(_task_lines(conn, task_id))),
            None,
        )
        if not line:
            return JSONResponse(
                {"error": "no dept line"}, 400)
        cfgs = _stage_step_cfgs(
            _cat_config(conn, task["category_id"]), "assess")
        approve, reads, missing = _resolve_steps(
            _dept_ctx(conn, task, line), cfgs)
        if missing:
            return JSONResponse(
                {"error": "approver roles unresolved: "
                          + ", ".join(missing)},
                400,
            )
        aid = conn.execute(
            text(
                "INSERT INTO sup_assessments (task_id, note,"
                " file_name, file_data, status, created_by,"
                " created_at) VALUES (:t, :n, :fn, :fd, 'flow',"
                " :u, now()) RETURNING id"
            ),
            {"t": task_id, "n": note, "fn": file_name,
             "fd": file_data, "u": name},
        ).scalar()
        _insert_steps(conn, task_id, "assess", aid, 1,
                      approve, "approve")
        _insert_steps(conn, task_id, "assess", aid, 1,
                      reads, "read", start_no=len(approve) + 1)
        if not approve:
            conn.execute(
                text(
                    "UPDATE sup_assessments SET status = 'archived',"
                    " decided_at = now() WHERE id = :i"
                ),
                {"i": aid},
            )
    return {"ok": True, "assessment_id": aid}


def sup_assessment_file(assessment_id: int, request: Request):
    """下载考核佐证文件：任务可见者可取。"""
    name, err = _require_user(request)
    if err:
        return err
    with engine.connect() as conn:
        a = conn.execute(
            text(
                "SELECT * FROM sup_assessments WHERE id = :i"
            ),
            {"i": assessment_id},
        ).mappings().first()
        if not a or not a["file_data"]:
            return JSONResponse({"error": "not found"}, 404)
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"),
            {"i": a["task_id"]},
        ).mappings().first()
        lines = _task_lines(conn, a["task_id"])
        if not _task_visible(
            task, name, _inspectors(), _my_dept_roles(name),
            {l["dept_id"] for l in lines},
            set().union(*(_line_people(l) for l in lines))
            if lines else None,
        ):
            return JSONResponse({"error": "not found"}, 404)
    fname = urllib.parse.quote(a["file_name"] or "file")
    return Response(
        base64.b64decode(a["file_data"]),
        media_type="application/octet-stream",
        headers={
            "content-disposition":
            f"attachment; filename*=UTF-8''{fname}"},
    )


DIRECTIVE_ROLES = ("lead_leader", "issue_leader", "principal")


async def sup_directive_create(task_id: int, request: Request):
    """追加最新要求：本人须是任务上的牵头领导/下达领导/主要
    负责人（含部门线的牵头领导）且对该任务有可见权。"""
    name, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    txt = (body.get("text") or "").strip()
    if not txt:
        return JSONResponse({"error": "text required"}, 400)
    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"),
            {"i": task_id},
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "not found"}, 404)
        lines = _task_lines(conn, task_id)
        role = next(
            (r for r in DIRECTIVE_ROLES if task[r] == name), None)
        if not role and any(
                l["lead_leader"] == name for l in lines):
            role = "lead_leader"
        visible = _task_visible(
            task, name, _inspectors(), _my_dept_roles(name),
            {l["dept_id"] for l in lines},
            set().union(*(_line_people(l) for l in lines))
            if lines else None,
        )
        if not role or not visible:
            return JSONResponse({"error": "not allowed"}, 403)
        did = conn.execute(
            text(
                "INSERT INTO sup_directives (task_id, author, role,"
                " text, created_at) VALUES (:t, :a, :r, :x, now())"
                " RETURNING id"
            ),
            {"t": task_id, "a": name, "r": role, "x": txt},
        ).scalar()
    return {"ok": True, "id": did}


def sup_directive_ack(directive_id: int, request: Request):
    """督办专责或该任务经办人"知晓"：从待办消失，记录留在详情。"""
    name, err = _require_browser(request)
    if err:
        return err
    with engine.begin() as conn:
        row = conn.execute(
            text(
                "SELECT d.id, d.task_id, t.executor FROM sup_directives d"
                " JOIN sup_tasks t ON t.id = d.task_id WHERE d.id = :i"
            ),
            {"i": directive_id},
        ).mappings().first()
        if not row:
            return JSONResponse({"error": "not found"}, 404)
        member_depts = _user_member_depts(name)
        is_line_member = conn.execute(
            text(
                "SELECT 1 FROM sup_task_depts"
                " WHERE task_id = :t AND (executor = :u OR dept_id = ANY(:mids)) LIMIT 1"
            ),
            {"t": row["task_id"], "u": name, "mids": list(member_depts)},
        ).first()
        if not (_is_inspector(name) or row["executor"] == name or is_line_member):
            return JSONResponse({"error": "forbidden"}, 403)
        conn.execute(
            text(
                "UPDATE sup_directives SET acked_by = :u,"
                " acked_at = now() WHERE id = :i"
                " AND acked_at IS NULL"
            ),
            {"u": name, "i": directive_id},
        )
    return {"ok": True}


def _import_row(r) -> dict:
    normalized = json.loads(r["normalized"])
    # 本类别的自定义字段定义一并给出：智能体按内容语义归类
    # （如周月会的 Ⅰ/Ⅱ/Ⅲ级分类）填进候选的 extra（材料 1.1）
    cf = []
    with engine.connect() as conn:
        cat = conn.execute(
            text("SELECT config FROM sup_categories WHERE id = :c"),
            {"c": r["category_id"]},
        ).scalar()
    if cat:
        cf = [
            {"key": f["key"], "label": f["label"]}
            for f in (json.loads(cat).get("custom_fields") or [])
        ]
    return {
        "id": r["id"], "category_id": r["category_id"],
        "filename": r["filename"], "status": r["status"],
        "kind": "doc" if isinstance(normalized, dict) else "sheet",
        "normalized": normalized,
        "custom_fields": cf,
        "candidates": json.loads(r["candidates"] or "[]"),
        "created_at": r["created_at"],
    }


def _get_import(conn, iid, name):
    return conn.execute(
        text(
            "SELECT * FROM sup_imports WHERE id = :i"
            " AND created_by = :u"
        ),
        {"i": iid, "u": name},
    ).mappings().first()


def _import_user(request: Request):
    """导入读/候选：专责本人，browser 或其实例会话皆可。"""
    name, err = _require_user(request)
    if err:
        return None, err
    if not _is_inspector(name):
        return None, JSONResponse(
            {"error": "inspector only"}, 403)
    return name, None


async def sup_import_create(request: Request):
    """上传台账 Excel（browser 专责）：规整后存 normalized。"""
    name, err = _require_inspector(request)
    if err:
        return err
    form = await request.form()
    f = form.get("file")
    try:
        cat_id = int(form.get("category_id"))
    except (TypeError, ValueError):
        return JSONResponse({"error": "category_id required"}, 400)
    if f is None or not getattr(f, "filename", ""):
        return JSONResponse({"error": "file required"}, 400)
    data = await f.read()
    fname = f.filename
    # sheet=Excel 台账规整；upload=Word/PDF 文件转文本（S12）。
    # 先按扩展名验来源门控，再花成本抽取/规整——抽取在事务外
    # （大 PDF/大表超 30s 会撞 idle_in_transaction 被整单杀掉）
    if is_doc_name(fname):
        kind, source = "doc", "upload"
    elif fname.lower().endswith((".doc", ".ppt", ".pptx")):
        return JSONResponse(
            {"error": "unsupported format; upload .docx/.pdf "
                      "or .xlsx"}, 400)
    else:
        kind, source = "sheet", "sheet"
    with engine.connect() as conn:
        cat = conn.execute(
            text(
                "SELECT id, enabled, config FROM sup_categories"
                " WHERE id = :c"
            ),
            {"c": cat_id},
        ).mappings().first()
    if not cat or not cat["enabled"] \
            or source not in (
                json.loads(cat["config"]).get("sources") or []):
        return JSONResponse(
            {"error": f"{source} source not enabled for "
                      "category"},
            403,
        )
    if kind == "doc":
        try:
            text_body = extract_text(fname, data)
        except NoTextExtracted:
            return JSONResponse(
                {"error": "file has no extractable text "
                          "(scanned/image-only)"},
                422,
            )
        except Exception:
            return JSONResponse(
                {"error": "not a readable document"}, 400)
        normalized = {"kind": "doc", "text": text_body}
    else:
        try:
            sheets = normalize_xlsx(data)
        except Exception:
            return JSONResponse(
                {"error": "not a readable xlsx"}, 400)
        if not sheets:
            return JSONResponse(
                {"error": "no usable sheet"}, 400)
        normalized = sheets
    with engine.begin() as conn:
        iid = conn.execute(
            text(
                "INSERT INTO sup_imports (category_id, created_by,"
                " filename, normalized, status, created_at)"
                " VALUES (:c, :u, :f, :n, 'pending', now())"
                " RETURNING id"
            ),
            {"c": cat_id, "u": name, "f": fname,
             "n": json.dumps(normalized, ensure_ascii=False)},
        ).scalar()
    out = {"id": iid, "kind": kind}
    if kind == "doc":
        out["text"] = normalized["text"]
    else:
        out["sheets"] = normalized
    return out


def sup_import_list(request: Request):
    """我的导入会话列表（专责；实例同身份可读）。"""
    name, err = _import_user(request)
    if err:
        return err
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, category_id, filename, status, created_at"
                " FROM sup_imports WHERE created_by = :u ORDER BY id"
            ),
            {"u": name},
        ).mappings().all()
    return {"imports": [dict(r) for r in rows]}


def sup_import_detail(import_id: int, request: Request):
    """规整结果 + 候选表：专责本人或其实例会话（智能体）可读。"""
    name, err = _import_user(request)
    if err:
        return err
    with engine.connect() as conn:
        r = _get_import(conn, import_id, name)
    if not r:
        return JSONResponse({"error": "not found"}, 404)
    return _import_row(r)


async def sup_import_candidates(import_id: int, request: Request):
    """提交/替换候选任务表：实例会话（智能体读规整结果后提交）
    或专责页面改完直传。"""
    name, err = _import_user(request)
    if err:
        return err
    body = await request.json()
    cands = body.get("candidates")
    if not isinstance(cands, list) \
            or not all(isinstance(c, dict) for c in cands):
        return JSONResponse(
            {"error": "candidates: list of objects required"}, 400)
    with engine.begin() as conn:
        r = _get_import(conn, import_id, name)
        if not r:
            return JSONResponse({"error": "not found"}, 404)
        if r["status"] not in ("pending", "candidates"):
            return JSONResponse(
                {"error": f"import already {r['status']}"}, 409)
        conn.execute(
            text(
                "UPDATE sup_imports SET candidates = :c,"
                " status = 'candidates' WHERE id = :i"
            ),
            {"c": json.dumps(cands, ensure_ascii=False),
             "i": import_id},
        )
    return {"ok": True, "count": len(cands)}


def sup_import_confirm(import_id: int, request: Request):
    """确认入库（browser 专责）：先全量校验（标题/时限/部门名
    可解析），逐条候选建任务建部门线；带 progress 的补一条
    kind='import' 已完成填报当最近一期进展。"""
    name, err = _require_inspector(request)
    if err:
        return err
    org = _org_map()
    depts = {d["id"]: d for d in org["departments"]}
    dept_by_name = {d["name"]: d["id"] for d in org["departments"]}
    today = datetime.date.today().isoformat()
    created = []
    with engine.begin() as conn:
        r = _get_import(conn, import_id, name)
        if not r:
            return JSONResponse({"error": "not found"}, 404)
        if r["status"] == "confirmed":
            return JSONResponse(
                {"error": "already confirmed"}, 409)
        if r["status"] == "discarded":
            return JSONResponse(
                {"error": "already discarded"}, 409)
        cands = json.loads(r["candidates"] or "[]")
        if not cands:
            return JSONResponse({"error": "no candidates"}, 400)
        cat = conn.execute(
            text(
                "SELECT id, code, config FROM sup_categories"
                " WHERE id = :c"
            ),
            {"c": r["category_id"]},
        ).mappings().first()
        cat_cfg = json.loads(cat["config"])
        levels_cfg = cat_cfg.get("levels") or []
        cf_defs = {
            f["key"]: f
            for f in (cat_cfg.get("custom_fields") or [])
        }
        # 先全量校验，任何一条不过关整个不入库
        prepared = []
        for i, cand in enumerate(cands):
            title = (cand.get("title") or "").strip()
            deadline = (cand.get("deadline") or "").strip()
            ids = []
            bad_names = []
            for n in (cand.get("dept_names") or []):
                did = dept_by_name.get(str(n).strip())
                if did is None:
                    bad_names.append(str(n))
                else:
                    ids.append(did)
            assist_ids = []
            for n in (cand.get("assist_names") or []):
                did = dept_by_name.get(str(n).strip())
                if did is None:
                    bad_names.append(str(n))
                elif did not in ids:
                    assist_ids.append(did)
            if bad_names:
                return JSONResponse(
                    {"error": f"candidate #{i + 1}: unknown "
                              "departments: " + ", ".join(bad_names)},
                    400,
                )
            resp_ids = list(dict.fromkeys(ids))
            assist_ids = list(dict.fromkeys(assist_ids))
            if not (title and deadline and resp_ids):
                return JSONResponse(
                    {"error": f"candidate #{i + 1}: "
                              "title/deadline/dept_names required"},
                    400,
                )
            cand_status = (cand.get("status") or "").strip() \
                or "推进中"
            if cand_status not in (
                    "推进中", "已完成", "延期", "滞后"):
                return JSONResponse(
                    {"error": f"candidate #{i + 1}: status must be"
                              " 推进中/已完成/延期/滞后"},
                    400,
                )
            prepared.append(
                (cand, title, deadline, resp_ids, assist_ids))
        for cand, title, deadline, resp_ids, assist_ids in prepared:
            roles = depts[resp_ids[0]]["roles"]

            def _pick(k, default=None):
                v = cand.get(k)
                return str(v).strip() if v not in (None, "") \
                    else default

            classify = [""] * len(levels_cfg)
            for i_, v in enumerate(cand.get("classify") or []):
                if i_ < len(classify):
                    classify[i_] = str(v)
            for i_, lv in enumerate(levels_cfg):
                if lv.get("field") == "dept":
                    classify[i_] = depts[resp_ids[0]]["name"]
            extra = {
                k: v for k, v in (cand.get("extra") or {}).items()
                if k in cf_defs and v not in (None, "")
            }
            fields = {
                "category_id": cat["id"],
                "assign_date": _pick("assign_date", today),
                "title": title,
                "dept_id": resp_ids[0],
                "lead_leader": _pick(
                    "lead_leader", roles.get("leader")),
                "dept_admin": _pick(
                    "dept_admin", roles.get("admin")),
                "dept_head": _pick(
                    "dept_head", roles.get("head")),
                "issue_leader": _pick("issue_leader"),
                "principal": _pick("principal", org["principal"]),
                "executor": _pick("executor"),
                "accept_criteria": _pick("accept_criteria", ""),
                "deadline": deadline,
                # 台账进展只进 import 期 sup_reports；任务
                # progress 列是文本，不塞字典字符串
                "progress": "",
                "status": _pick("status", "推进中"),
                "remark": _pick("remark", ""),
                "created_by": name,
                "classify": json.dumps(classify, ensure_ascii=False),
                "extra": json.dumps(extra, ensure_ascii=False),
            }
            task_id, code, _ = _insert_task_rows(
                conn, cat["id"], cat["code"], depts, fields,
                resp_ids, assist_ids)
            # 台账已有的完成情况 → import 期已完成填报
            prog = cand.get("progress")
            if isinstance(prog, dict) and any(
                    v not in (None, "") for v in prog.values()):
                conn.execute(
                    text(
                        "INSERT INTO sup_reports (task_id, dept_id,"
                        " period_kind, period_start, period_end,"
                        " status, late, report_status,"
                        " progress_note, progress_pct, delay_note,"
                        " submitted_by, submitted_at, created_at)"
                        " VALUES (:t, :d, 'import', :ps, :pe,"
                        " 'done', false, :rs, :n, :p, :dn,"
                        " :u, now(), now())"
                    ),
                    {"t": task_id, "d": resp_ids[0],
                     "ps": today, "pe": deadline,
                     "rs": prog.get("report_status") or "推进中",
                     "n": prog.get("progress_note") or "",
                     "p": prog.get("progress_pct"),
                     "dn": prog.get("delay_note") or "",
                     "u": name},
                )
            created.append(
                {"id": task_id, "code": code, "title": title})
        conn.execute(
            text(
                "UPDATE sup_imports SET status = 'confirmed'"
                " WHERE id = :i"
            ),
            {"i": import_id},
        )
    # S18：台账确认入库的任务同样过相似比对（事务外，
    # 模型慢/挂不影响已入库任务）
    for c in created:
        _find_similar(c["id"], c["title"])
    return {"ok": True, "created": created}


def sup_import_discard(import_id: int, request: Request):
    """放弃本次导入：不建任何任务。"""
    name, err = _require_inspector(request)
    if err:
        return err
    with engine.begin() as conn:
        r = _get_import(conn, import_id, name)
        if not r:
            return JSONResponse({"error": "not found"}, 404)
        if r["status"] == "confirmed":
            return JSONResponse(
                {"error": "already confirmed"}, 409)
        conn.execute(
            text(
                "UPDATE sup_imports SET status = 'discarded'"
                " WHERE id = :i"
            ),
            {"i": import_id},
        )
    return {"ok": True}

