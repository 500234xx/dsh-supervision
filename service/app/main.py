"""督办场景后端入口：路由装配与启动生命周期。

本服务与平台底座（deploy/platform）平级独立运行：
- 浏览器经 Hub 代理 /services/supervision/*，共享 dsh-platform-session Cookie；
- 实例内 MCP 直连 http://supervision:8000/mcp，持 JUPYTERHUB_API_TOKEN 自证；
- 人员与组织名录 100% 消费底座标准 /api/idp/directory。
"""

import datetime
import os
import sys

from app.ai_assist import (
    sup_import_ai_extract,
    sup_mreport_ai_draft,
    sup_report_ai_draft,
)
from app.auth_org import (
    admin_create_dept,
    admin_directory,
    admin_get_scope,
    admin_set_dept_roles,
    admin_set_inspectors,
    admin_set_principal,
    admin_set_scope,
    admin_set_sup_admins,
    admin_set_user_dept,
    admin_sync_isc_org,
    admin_update_dept,
    healthz,
    oauth_login,
    org_overview,
    root_page,
    user_directory,
    user_org,
    whoami,
)
from app.cockpit import (
    sup_charts,
    sup_cockpit_qa,
    sup_export_tasks,
    sup_stats,
)
from app.db import SERVICE_PATH, app
from app.mcp_server import mcp
from app.mreports import (
    sup_mreport_detail,
    sup_mreport_draft,
    sup_mreport_export,
    sup_mreport_issue_create,
    sup_mreport_plan_to_task,
    sup_mreport_save,
    sup_mreport_submit,
    sup_mreport_template_create,
    sup_mreport_template_delete,
    sup_mreport_template_update,
    sup_mreport_templates,
    sup_mreport_urge,
    sup_mreports_list,
)
from app.reports import (
    _cycle_hook,
    _run_report_cycle,
    _seed_hook,
    sup_attention,
    sup_report_detail,
    sup_report_submit,
    sup_reports,
)
from app.tasks_flow import (
    _seed_presets,
    sup_assess_create,
    sup_assessment_file,
    sup_categories,
    sup_change_create,
    sup_create_category,
    sup_create_task,
    sup_delete_task,
    sup_dept_note,
    sup_depts,
    sup_directive_ack,
    sup_directive_create,
    sup_import_candidates,
    sup_import_confirm,
    sup_import_create,
    sup_import_detail,
    sup_import_discard,
    sup_import_list,
    sup_link_create,
    sup_link_delete,
    sup_me,
    sup_similar_act,
    sup_step_act,
    sup_task_detail,
    sup_tasks,
    sup_todos,
    sup_update_category,
    sup_update_task,
)


def _register_routes() -> None:
    """挂载业务路由：根路径（容器直连）与 /services/supervision（Hub 代理）双前缀一致。"""
    routes = [
        ("/", root_page, ["GET"]),
        ("/api/whoami", whoami, ["GET"]),
        ("/oauth_login", oauth_login, ["GET"]),
        ("/healthz", healthz, ["GET"]),
        ("/mcp", mcp, ["POST"]),
        ("/api/org", org_overview, ["GET"]),
        ("/api/directory", user_directory, ["GET"]),
        ("/api/users/{username}/org", user_org, ["GET"]),
        # 管理端点（平台管理员或督办管理员）
        ("/api/admin/directory", admin_directory, ["GET"]),
        ("/api/admin/org/scope", admin_get_scope, ["GET"]),
        ("/api/admin/org/scope", admin_set_scope, ["PUT"]),
        ("/api/admin/org/admins", admin_set_sup_admins, ["PUT"]),
        ("/api/admin/org/sync-isc", admin_sync_isc_org, ["POST"]),
        ("/api/admin/departments", admin_create_dept, ["POST"]),
        ("/api/admin/departments/{dept_id}", admin_update_dept, ["PATCH"]),
        ("/api/admin/users/{username}/department", admin_set_user_dept, ["PUT"]),
        ("/api/admin/departments/{dept_id}/roles", admin_set_dept_roles, ["PUT"]),
        ("/api/admin/org/principal", admin_set_principal, ["PUT"]),
        ("/api/admin/org/inspectors", admin_set_inspectors, ["PUT"]),
        # 类别与任务主干
        ("/api/supervision/categories", sup_categories, ["GET"]),
        ("/api/supervision/categories", sup_create_category, ["POST"]),
        ("/api/supervision/categories/{category_id}", sup_update_category, ["PATCH"]),
        ("/api/supervision/me", sup_me, ["GET"]),
        ("/api/supervision/depts", sup_depts, ["GET"]),
        ("/api/supervision/tasks", sup_tasks, ["GET"]),
        ("/api/supervision/tasks", sup_create_task, ["POST"]),
        ("/api/supervision/tasks/{task_id}", sup_task_detail, ["GET"]),
        ("/api/supervision/tasks/{task_id}", sup_update_task, ["PATCH"]),
        ("/api/supervision/tasks/{task_id}", sup_delete_task, ["DELETE"]),
        ("/api/supervision/todos", sup_todos, ["GET"]),
        ("/api/supervision/stats", sup_stats, ["GET"]),
        ("/api/supervision/charts", sup_charts, ["GET"]),
        ("/api/supervision/cockpit/qa", sup_cockpit_qa, ["POST"]),
        ("/api/supervision/tasks/{task_id}/changes", sup_change_create, ["POST"]),
        ("/api/supervision/tasks/{task_id}/notes", sup_dept_note, ["POST"]),
        ("/api/supervision/tasks/{task_id}/directives", sup_directive_create, ["POST"]),
        ("/api/supervision/export/tasks", sup_export_tasks, ["GET"]),
        # 周月报（免锁直编）
        ("/api/supervision/mreports/{report_id}/export", sup_mreport_export, ["GET"]),
        ("/api/supervision/mreport/templates", sup_mreport_templates, ["GET"]),
        ("/api/supervision/mreport/templates", sup_mreport_template_create, ["POST"]),
        ("/api/supervision/mreport/templates/{template_id}", sup_mreport_template_update, ["PUT"]),
        ("/api/supervision/mreport/templates/{template_id}", sup_mreport_template_delete, ["DELETE"]),
        ("/api/supervision/mreport/issues", sup_mreport_issue_create, ["POST"]),
        ("/api/supervision/mreports", sup_mreports_list, ["GET"]),
        ("/api/supervision/mreports/{report_id}", sup_mreport_detail, ["GET"]),
        ("/api/supervision/mreports/{report_id}", sup_mreport_save, ["PUT"]),
        ("/api/supervision/mreports/{report_id}/urge", sup_mreport_urge, ["POST"]),
        ("/api/supervision/mreports/{report_id}/draft", sup_mreport_draft, ["POST"]),
        ("/api/supervision/mreports/{report_id}/ai-draft", sup_mreport_ai_draft, ["POST"]),
        ("/api/supervision/mreports/{report_id}/submit", sup_mreport_submit, ["POST"]),
        ("/api/supervision/mreports/{report_id}/plan-tasks", sup_mreport_plan_to_task, ["POST"]),
        # 相似关联、质检、考核、批示与步骤审批
        ("/api/supervision/tasks/{task_id}/similar/{other_id}", sup_similar_act, ["POST"]),
        ("/api/supervision/tasks/{task_id}/links", sup_link_create, ["POST"]),
        ("/api/supervision/tasks/{task_id}/links/{other_id}", sup_link_delete, ["DELETE"]),
        ("/api/supervision/attention", sup_attention, ["GET"]),
        ("/api/supervision/tasks/{task_id}/assess", sup_assess_create, ["POST"]),
        ("/api/supervision/assessments/{assessment_id}/file", sup_assessment_file, ["GET"]),
        ("/api/supervision/directives/{directive_id}/ack", sup_directive_ack, ["POST"]),
        ("/api/supervision/steps/{step_id}", sup_step_act, ["POST"]),
        # 周期填报与台账导入
        ("/api/supervision/reports", sup_reports, ["GET"]),
        ("/api/supervision/reports/{report_id}", sup_report_detail, ["GET"]),
        ("/api/supervision/reports/{report_id}/submit", sup_report_submit, ["POST"]),
        ("/api/supervision/reports/{report_id}/ai-draft", sup_report_ai_draft, ["POST"]),
        ("/api/supervision/imports", sup_import_create, ["POST"]),
        ("/api/supervision/imports", sup_import_list, ["GET"]),
        ("/api/supervision/imports/{import_id}", sup_import_detail, ["GET"]),
        ("/api/supervision/imports/{import_id}", sup_import_candidates, ["POST"]),
        ("/api/supervision/imports/{import_id}/ai-extract", sup_import_ai_extract, ["POST"]),
        ("/api/supervision/imports/{import_id}/confirm", sup_import_confirm, ["POST"]),
        ("/api/supervision/imports/{import_id}/discard", sup_import_discard, ["POST"]),
    ]
    if os.environ.get("DSH_SUPERVISION_TEST_HOOKS"):
        routes.extend([
            ("/api/supervision/_cycle", _cycle_hook, ["POST"]),
            ("/api/supervision/_seed", _seed_hook, ["POST"]),
        ])
    for prefix in ("", SERVICE_PATH):
        for path, fn, methods in routes:
            app.add_api_route(prefix + path, fn, methods=methods)


_register_routes()


@app.on_event("startup")
def _seed_preset_categories():
    """初装/升级启动时补齐出厂类别（S8）。已有同名/同码类别一律跳过，不覆盖专责修改。"""
    _seed_presets()


@app.on_event("startup")
def _start_scheduler():
    """周期生成的真实驱动：每天跑一次 _run_report_cycle。"""
    if os.environ.get("DSH_SUPERVISION_SCHEDULER", "1") != "1":
        return
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
    except ImportError:
        print(
            "[supervision] apscheduler 未装：周期生成静默停用，"
            "靠 DSH_SUPERVISION_TEST_HOOKS 拨期或手工触发",
            file=sys.stderr,
        )
        return
    sch = BackgroundScheduler()
    sch.add_job(
        lambda: _run_report_cycle(datetime.date.today()),
        "cron",
        hour=0,
        minute=5,
        id="report-cycle",
        replace_existing=True,
    )
    sch.start()
    try:
        _run_report_cycle(datetime.date.today())
    except Exception:
        pass
