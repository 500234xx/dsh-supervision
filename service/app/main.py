"""重点工作督办 2.2 场景后端入口：路由装配与启动生命周期。

本服务与平台底座（deploy/platform）平级独立运行：
- 浏览器经 Hub/Platform 反代共享统一会话；
- 实例内侧栏徽标（SideBadge）经只读代理持 JUPYTERHUB_API_TOKEN 自证；
- 智能抽取、相似推荐、填报质检、驾驶舱问答与月报起草直连模型网关，严格执行 Fail-Loud；
- 仅从底座标准 /api/idp/directory 同步实名账号，由督办内部 sup_members 维护业务归口与角色（零组织树强依赖）。
"""

import asyncio
import datetime
import inspect
import os
import sys
import zlib
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.middleware.gzip import GZipMiddleware

from app.ai_assist import (
    sup_branch_report_ai_draft,
    sup_import_ai_extract,
    sup_mreport_ai_draft,
    sup_report_ai_draft,
)
from app.org_roster import (
    admin_import_roster_excel,
    admin_merge_member,
    admin_org_reorder,
)
from app.auth_org import (
    _DIR_CACHE,
    _browser_user,
    admin_create_dept,
    admin_delete_dept,
    admin_directory,
    admin_get_dept_aliases,
    admin_list_members,
    admin_members_import,
    admin_members_template,
    admin_merge_dept,
    admin_put_dept_aliases,
    admin_set_dept_roles,
    admin_set_inspectors,
    admin_set_qc_policy,
    admin_set_sup_admins,
    admin_set_user_dept,
    admin_update_dept,
    admin_upsert_member,
    healthz,
    oauth_login,
    org_overview,
    root_page,
    user_directory,
    user_org,
    whoami,
)
from app.categories import (
    _seed_presets,
    sup_categories,
    sup_create_category,
    sup_delete_category,
    sup_dict_create,
    sup_dict_delete,
    sup_dict_import,
    sup_dict_list,
    sup_dict_node_delete,
    sup_dict_node_update,
    sup_dict_template,
    sup_dict_update,
    sup_update_category,
)
from app.cockpit import (
    sup_cockpit_dataset,
    sup_cockpit_qa,
    sup_export_tasks,
    sup_stats,
)
from app.db import (
    CN_TZ,
    SERVICE_PATH,
    _AuthDenied,
    _env_int,
    close_shared_http_client,
    today_cn,
)
from app.help_kb import sup_help_asset, sup_help_docs, sup_help_qa
from app.ledger_sync import (
    sup_calendar,
    sup_ledger_export_revision,
    sup_ledger_import_revision_apply,
    sup_ledger_import_revision_preview,
    sup_ledger_revision_rollback,
    sup_ledger_revisions_list,
    sup_tasks_batch_dispatch_report,
    sup_tasks_batch_set_leaders,
)
from app.mreport_collab import (
    sup_mreport_close_period,
    sup_mreport_ensure_collab,
    sup_mreport_initiate,
    sup_mreport_save_to_library,
    sup_mreport_sync_tasks,
    sup_mreport_update_participants,
)
from app.mreports import (
    sup_mreport_detail,
    sup_mreport_export,
    sup_mreport_export_all_words_zip,
    sup_mreport_export_master_docx,
    sup_mreport_export_merged_xlsx,
    sup_mreport_fulfillment_check,
    sup_mreport_import_docx,
    sup_mreport_inputs_adopt,
    sup_mreport_inputs_list,
    sup_mreport_inputs_request,
    sup_mreport_inputs_submit,
    sup_mreport_master_ai_draft,
    sup_mreport_master_sections_save,
    sup_mreport_merge_execute,
    sup_mreport_merge_preview,
    sup_mreport_period_config_update,
    sup_mreport_reject,
    sup_mreport_save,
    sup_mreport_snapshot_download,
    sup_mreport_snapshot_rollback,
    sup_mreport_snapshots_list,
    sup_mreport_submit,
    sup_mreport_template_create,
    sup_mreport_template_delete,
    sup_mreport_template_parse_docx,
    sup_mreport_template_update,
    sup_mreport_templates,
    sup_mreport_urge,
    sup_mreport_urge_batch,
    sup_mreports_list,
)
from app.reports import (
    _cycle_hook,
    _run_report_cycle,
    _seed_hook,
    shutdown_qc_executor,
    sup_attention,
    sup_attention_ack,
    sup_branch_report_submit,
    sup_report_ai_check,
    sup_report_detail,
    sup_report_submit,
    sup_report_withdraw,
    sup_reports,
)
from app.tasks_flow import (
    sup_assess_create,
    sup_assessment_file,
    sup_attachment_serve,
    sup_batch_delete_tasks,
    sup_branch_assign,
    sup_branch_coop_ack,
    sup_branch_plan,
    sup_branch_return_inspector,
    sup_branch_transfer_dept,
    sup_change_create,
    sup_create_task,
    sup_delete_task,
    sup_depts,
    sup_directive_ack,
    sup_directive_create,
    sup_import_candidates,
    sup_import_confirm,
    sup_import_create,
    sup_import_detail,
    sup_import_discard,
    sup_import_list,
    sup_leader_report_create,
    sup_leader_report_review,
    sup_link_candidates,
    sup_link_create,
    sup_link_delete,
    sup_me,
    sup_notice_ack,
    sup_similar_recommend,
    sup_step_act,
    sup_step_batch_approve,
    sup_task_detail,
    sup_tasks,
    sup_todos,
    sup_todos_batch_handle,
    sup_update_task,
)


def _admin_get_mreport_policy_proxy(request: Request):
    from app.auth_org import admin_get_mreport_policy

    return admin_get_mreport_policy(request)


async def _admin_put_mreport_policy_proxy(request: Request):
    from app.auth_org import admin_put_mreport_policy

    res = admin_put_mreport_policy(request)
    return (await res) if inspect.isawaitable(res) else res


async def _sup_branch_coop_note_proxy(task_id: int, dept_id: int, request: Request):
    from app.tasks_flow import sup_branch_coop_note

    res = sup_branch_coop_note(task_id, dept_id, request)
    return (await res) if inspect.isawaitable(res) else res


async def _sup_branch_milestones_ai_proxy(task_id: int, dept_id: int, request: Request):
    from app.tasks_flow import sup_branch_milestones_ai

    res = sup_branch_milestones_ai(task_id, dept_id, request)
    return (await res) if inspect.isawaitable(res) else res


async def _sup_dept_batch_reassign_proxy(dept_id: int, request: Request):
    from app.tasks_flow import sup_dept_batch_reassign

    res = sup_dept_batch_reassign(dept_id, request)
    return (await res) if inspect.isawaitable(res) else res


def _register_routes() -> None:
    """挂载业务路由：根路径（容器直连）与 /services/supervision（Hub 代理）双前缀一致。"""
    routes = [
        ("/", root_page, ["GET"]),
        ("/api/whoami", whoami, ["GET"]),
        ("/oauth_login", oauth_login, ["GET"]),
        ("/healthz", healthz, ["GET"]),
        ("/api/org", org_overview, ["GET"]),
        ("/api/directory", user_directory, ["GET"]),
        ("/api/users/{username}/org", user_org, ["GET"]),
        # 管理端点（平台管理员或督办管理员 · 零组织树依赖成员与归口管理）
        ("/api/admin/directory", admin_directory, ["GET"]),
        ("/api/admin/members/template", admin_members_template, ["GET"]),
        ("/api/admin/members/import", admin_members_import, ["POST"]),
        ("/api/admin/members/merge", admin_merge_member, ["POST"]),
        ("/api/admin/members", admin_list_members, ["GET"]),
        ("/api/admin/members/{username}", admin_upsert_member, ["PUT"]),
        ("/api/admin/org/admins", admin_set_sup_admins, ["PUT"]),
        ("/api/admin/org/reorder", admin_org_reorder, ["POST"]),
        ("/api/admin/org/import-roster", admin_import_roster_excel, ["POST"]),
        ("/api/admin/departments", admin_create_dept, ["POST"]),
        ("/api/admin/departments/{dept_id}", admin_update_dept, ["PATCH"]),
        ("/api/admin/departments/{dept_id}", admin_delete_dept, ["DELETE"]),
        ("/api/admin/departments/{dept_id}/merge", admin_merge_dept, ["POST"]),
        ("/api/admin/users/{username}/department", admin_set_user_dept, ["PUT"]),
        ("/api/admin/departments/{dept_id}/roles", admin_set_dept_roles, ["PUT"]),
        ("/api/admin/org/qc-policy", admin_set_qc_policy, ["PUT"]),
        ("/api/admin/org/mreport-policy", _admin_get_mreport_policy_proxy, ["GET"]),
        ("/api/admin/org/mreport-policy", _admin_put_mreport_policy_proxy, ["PUT"]),
        ("/api/admin/org/dept-aliases", admin_get_dept_aliases, ["GET"]),
        ("/api/admin/org/dept-aliases", admin_put_dept_aliases, ["PUT"]),
        ("/api/admin/org/inspectors", admin_set_inspectors, ["PUT"]),
        # 5 大预置任务类别 + 自定义类别 + 一二级分类标准词库（静态路由先于参数路由）
        ("/api/supervision/categories", sup_categories, ["GET"]),
        ("/api/supervision/categories", sup_create_category, ["POST"]),
        ("/api/supervision/categories/{category_id}", sup_update_category, ["PATCH"]),
        ("/api/supervision/categories/{category_id}", sup_delete_category, ["DELETE"]),
        ("/api/supervision/dict/template", sup_dict_template, ["GET"]),
        ("/api/supervision/dict/import", sup_dict_import, ["POST"]),
        ("/api/supervision/dict/node", sup_dict_node_update, ["PATCH"]),
        ("/api/supervision/dict/node", sup_dict_node_delete, ["DELETE"]),
        ("/api/supervision/dict", sup_dict_list, ["GET"]),
        ("/api/supervision/dict", sup_dict_create, ["POST"]),
        ("/api/supervision/dict/{item_id}", sup_dict_update, ["PATCH"]),
        ("/api/supervision/dict/{item_id}", sup_dict_delete, ["DELETE"]),
        # 身份、部门与任务生命周期（1.1 → 1.2 → 2.1 → 2.2 → 2.3）
        ("/api/supervision/me", sup_me, ["GET"]),
        ("/api/supervision/depts", sup_depts, ["GET"]),
        ("/api/supervision/depts/{dept_id}/batch-reassign", _sup_dept_batch_reassign_proxy, ["POST"]),
        ("/api/supervision/tasks", sup_tasks, ["GET"]),
        ("/api/supervision/tasks", sup_create_task, ["POST"]),
        ("/api/supervision/tasks/batch-delete", sup_batch_delete_tasks, ["POST"]),
        ("/api/supervision/tasks/batch-dispatch-report", sup_tasks_batch_dispatch_report, ["POST"]),
        ("/api/supervision/tasks/batch-leaders", sup_tasks_batch_set_leaders, ["POST"]),
        ("/api/supervision/ledger/export-revision", sup_ledger_export_revision, ["GET"]),
        ("/api/supervision/ledger/import-revision/preview", sup_ledger_import_revision_preview, ["POST"]),
        ("/api/supervision/ledger/import-revision/apply", sup_ledger_import_revision_apply, ["POST"]),
        ("/api/supervision/ledger/revisions", sup_ledger_revisions_list, ["GET"]),
        ("/api/supervision/ledger/revisions/{revision_id}/rollback", sup_ledger_revision_rollback, ["POST"]),
        ("/api/supervision/calendar", sup_calendar, ["GET"]),
        ("/api/supervision/tasks/{task_id}", sup_task_detail, ["GET"]),
        ("/api/supervision/tasks/{task_id}", sup_update_task, ["PATCH"]),
        ("/api/supervision/tasks/{task_id}", sup_delete_task, ["DELETE"]),
        ("/api/supervision/tasks/{task_id}/branches/{dept_id}/assign", sup_branch_assign, ["POST"]),
        ("/api/supervision/tasks/{task_id}/branches/{dept_id}/coop-ack", sup_branch_coop_ack, ["POST"]),
        ("/api/supervision/tasks/{task_id}/branches/{dept_id}/coop-note", _sup_branch_coop_note_proxy, ["POST"]),
        ("/api/supervision/tasks/{task_id}/branches/{dept_id}/return-inspector", sup_branch_return_inspector, ["POST"]),
        ("/api/supervision/tasks/{task_id}/branches/{dept_id}/transfer-dept", sup_branch_transfer_dept, ["POST"]),
        ("/api/supervision/tasks/{task_id}/branches/{dept_id}/plan", sup_branch_plan, ["POST"]),
        ("/api/supervision/tasks/{task_id}/branches/{dept_id}/milestones-ai", _sup_branch_milestones_ai_proxy, ["POST"]),
        ("/api/supervision/tasks/{task_id}/branches/{dept_id}/report", sup_branch_report_submit, ["POST"]),
        ("/api/supervision/tasks/{task_id}/branches/{dept_id}/report-ai-draft", sup_branch_report_ai_draft, ["POST"]),
        ("/api/supervision/tasks/{task_id}/link-candidates", sup_link_candidates, ["GET"]),
        ("/api/supervision/tasks/{task_id}/similar-recommend", sup_similar_recommend, ["POST"]),
        ("/api/supervision/tasks/{task_id}/links", sup_link_create, ["POST"]),
        ("/api/supervision/tasks/{task_id}/links/{other_ref}", sup_link_delete, ["DELETE"]),
        ("/api/supervision/tasks/{task_id}/changes", sup_change_create, ["POST"]),
        ("/api/supervision/tasks/{task_id}/directives", sup_directive_create, ["POST"]),
        ("/api/supervision/tasks/{task_id}/leader-reports", sup_leader_report_create, ["POST"]),
        ("/api/supervision/leader-reports/{report_id}/review", sup_leader_report_review, ["POST"]),
        ("/api/supervision/directives/{directive_id}/ack", sup_directive_ack, ["POST"]),
        ("/api/supervision/notices/{notice_id}/ack", sup_notice_ack, ["POST"]),
        ("/api/supervision/tasks/{task_id}/assess", sup_assess_create, ["POST"]),
        ("/api/supervision/assessments/{assessment_id}/file", sup_assessment_file, ["GET"]),
        ("/api/supervision/attachments/{attachment_id}", sup_attachment_serve, ["GET"]),
        ("/api/supervision/steps/batch-approve", sup_step_batch_approve, ["POST"]),
        ("/api/supervision/steps/{step_id}", sup_step_act, ["POST"]),
        ("/api/supervision/todos", sup_todos, ["GET"]),
        ("/api/supervision/todos/batch-handle", sup_todos_batch_handle, ["POST"]),
        # 两级高交互驾驶舱与导出
        ("/api/supervision/cockpit/dataset", sup_cockpit_dataset, ["GET"]),
        ("/api/supervision/cockpit/qa", sup_cockpit_qa, ["POST"]),
        ("/api/supervision/stats", sup_stats, ["GET"]),
        ("/api/supervision/export/tasks", sup_export_tasks, ["GET"]),
        # 场景自闭环「督办助手」图文帮助知识库（速查卡 / 实机截图 / 图文检索问答）
        ("/api/supervision/help/docs", sup_help_docs, ["GET"]),
        ("/api/supervision/help/qa", sup_help_qa, ["POST"]),
        ("/api/supervision/help/assets/{filename}", sup_help_asset, ["GET"]),
        ("/api/supervision/help/assets/{filename:path}", sup_help_asset, ["GET"]),
        # 周月报（免锁直编 + 主办/配合双表 + 分类 AI 汇编 + 母版套打 + 跨部门合并与期次快照）
        ("/api/supervision/mreport/templates/parse-docx", sup_mreport_template_parse_docx, ["POST"]),
        ("/api/supervision/mreport/templates", sup_mreport_templates, ["GET"]),
        ("/api/supervision/mreport/templates", sup_mreport_template_create, ["POST"]),
        ("/api/supervision/mreport/templates/{template_id}", sup_mreport_template_update, ["PUT"]),
        ("/api/supervision/mreport/templates/{template_id}", sup_mreport_template_delete, ["DELETE"]),
        ("/api/supervision/mreport/period-config", sup_mreport_period_config_update, ["PUT"]),
        ("/api/supervision/mreport/fulfillment-check", sup_mreport_fulfillment_check, ["GET"]),
        ("/api/supervision/mreport/master-ai-draft", sup_mreport_master_ai_draft, ["POST"]),
        ("/api/supervision/mreport/master-sections", sup_mreport_master_sections_save, ["PUT"]),
        ("/api/supervision/mreport/export-master-docx", sup_mreport_export_master_docx, ["GET"]),
        ("/api/supervision/mreport/merge-preview", sup_mreport_merge_preview, ["GET"]),
        ("/api/supervision/mreport/merge", sup_mreport_merge_execute, ["POST"]),
        ("/api/supervision/mreport/export-merged-xlsx", sup_mreport_export_merged_xlsx, ["GET"]),
        ("/api/supervision/mreport/initiate", sup_mreport_initiate, ["POST"]),
        ("/api/supervision/mreport/participants", sup_mreport_update_participants, ["PUT"]),
        ("/api/supervision/mreport/close-period", sup_mreport_close_period, ["POST"]),
        ("/api/supervision/mreport/export-all-words", sup_mreport_export_all_words_zip, ["GET"]),
        ("/api/supervision/mreport/snapshots", sup_mreport_snapshots_list, ["GET"]),
        ("/api/supervision/mreport/snapshots/{snapshot_id}/rollback", sup_mreport_snapshot_rollback, ["POST"]),
        ("/api/supervision/mreport/snapshots/{snapshot_id}/download", sup_mreport_snapshot_download, ["GET"]),
        ("/api/supervision/mreport/urge-all", sup_mreport_urge_batch, ["POST"]),
        ("/api/supervision/mreports", sup_mreports_list, ["GET"]),
        ("/api/supervision/mreports/{report_id}/ensure-collab", sup_mreport_ensure_collab, ["POST"]),
        ("/api/supervision/mreports/{report_id}/sync-tasks", sup_mreport_sync_tasks, ["POST"]),
        ("/api/supervision/mreports/{report_id}/save-to-library", sup_mreport_save_to_library, ["POST"]),
        ("/api/supervision/mreports/{report_id}/inputs", sup_mreport_inputs_list, ["GET"]),
        ("/api/supervision/mreports/{report_id}/inputs/request", sup_mreport_inputs_request, ["POST"]),
        ("/api/supervision/mreports/{report_id}/inputs/submit", sup_mreport_inputs_submit, ["POST"]),
        ("/api/supervision/mreports/{report_id}/inputs/adopt", sup_mreport_inputs_adopt, ["POST"]),
        ("/api/supervision/mreports/{report_id}/import-docx", sup_mreport_import_docx, ["POST"]),
        ("/api/supervision/mreports/{report_id}", sup_mreport_detail, ["GET"]),
        ("/api/supervision/mreports/{report_id}", sup_mreport_save, ["PUT"]),
        ("/api/supervision/mreports/{report_id}/urge", sup_mreport_urge, ["POST"]),
        ("/api/supervision/mreports/{report_id}/ai-draft", sup_mreport_ai_draft, ["POST"]),
        ("/api/supervision/mreports/{report_id}/submit", sup_mreport_submit, ["POST"]),
        ("/api/supervision/mreports/{report_id}/reject", sup_mreport_reject, ["POST"]),
        ("/api/supervision/mreports/{report_id}/export", sup_mreport_export, ["GET"]),
        # 严格定时周期填报、AI 质检与文档/Excel 导入
        ("/api/supervision/attention", sup_attention, ["GET"]),
        ("/api/supervision/attention/ack", sup_attention_ack, ["POST"]),
        ("/api/supervision/reports", sup_reports, ["GET"]),
        ("/api/supervision/reports/{report_id}", sup_report_detail, ["GET"]),
        ("/api/supervision/reports/{report_id}/submit", sup_report_submit, ["POST"]),
        ("/api/supervision/reports/{report_id}/withdraw", sup_report_withdraw, ["POST"]),
        ("/api/supervision/reports/{report_id}/ai-draft", sup_report_ai_draft, ["POST"]),
        ("/api/supervision/reports/{report_id}/ai-check", sup_report_ai_check, ["POST"]),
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


def _start_scheduler():
    """严格按周期（周=周一、月=20日、季=季末月20日）自动推送填报单。"""
    if os.environ.get("DSH_SUPERVISION_SCHEDULER", "1") != "1":
        return None
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
    except ImportError:
        print(
            "[supervision] apscheduler 未安装：后台定时触发停用，"
            "可通过 DSH_SUPERVISION_TEST_HOOKS 拨期触发",
            file=sys.stderr,
        )
        return None
    sch = BackgroundScheduler(timezone=CN_TZ)
    sch.add_job(
        lambda: _run_report_cycle(today_cn()),
        "cron",
        hour=0,
        minute=5,
        id="report-cycle",
        replace_existing=True,
    )
    sch.start()
    try:
        _run_report_cycle(today_cn())
    except Exception as exc:
        print(f"[supervision] startup report-cycle skipped: {exc}", file=sys.stderr)
    return sch


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    """初装/升级启动时补齐 5 大预置任务类别与一二级标准词库，并启动周期推送调度器。"""
    _seed_presets()
    sch = _start_scheduler()
    try:
        yield
    finally:
        if sch is not None:
            sch.shutdown(wait=False)
        shutdown_qc_executor()
        close_shared_http_client()


_GZIP_SKIP_CONTENT_TYPE_PREFIXES: tuple[str, ...] = (
    "application/vnd.openxmlformats",
    "application/zip",
    "application/x-zip",
    "application/gzip",
    "application/x-gzip",
    "application/pdf",
    "image/",
    "audio/",
    "video/",
    "text/event-stream",
)


def _should_skip_gzip_content_type(content_type: str) -> bool:
    media_type = str(content_type or "").partition(";")[0].strip().lower()
    if not media_type:
        return False
    return any(media_type.startswith(pfx) for pfx in _GZIP_SKIP_CONTENT_TYPE_PREFIXES)


def _add_vary_accept_encoding(headers: list[tuple[bytes, bytes]]) -> list[tuple[bytes, bytes]]:
    out: list[tuple[bytes, bytes]] = []
    found_vary = False
    for k, v in headers:
        if k.lower() == b"vary":
            found_vary = True
            existing = [part.strip() for part in v.decode("latin-1").split(",") if part.strip()]
            if not any(part.lower() == "accept-encoding" for part in existing):
                existing.append("Accept-Encoding")
            out.append((k, ", ".join(existing).encode("latin-1")))
        else:
            out.append((k, v))
    if not found_vary:
        out.append((b"vary", b"Accept-Encoding"))
    return out


class _SafeGZipResponder:
    def __init__(self, app, minimum_size: int, compresslevel: int = 6) -> None:
        self.app = app
        self.minimum_size = minimum_size
        self.compresslevel = compresslevel
        self.send = None
        self.initial_message: dict = {}
        self.started = False
        self.passthrough = False
        self._compressor = None

    def _compress_sync(self, body: bytes, more_body: bool) -> bytes:
        if self._compressor is None:
            self._compressor = zlib.compressobj(
                self.compresslevel, zlib.DEFLATED, 16 + zlib.MAX_WBITS
            )
        if more_body:
            return self._compressor.compress(body) + self._compressor.flush(zlib.Z_SYNC_FLUSH)
        return self._compressor.compress(body) + self._compressor.flush()

    async def _compress(self, body: bytes, more_body: bool) -> bytes:
        if len(body) >= 128 * 1024:
            return await asyncio.to_thread(self._compress_sync, body, more_body)
        return self._compress_sync(body, more_body)

    async def __call__(self, scope, receive, send) -> None:
        self.send = send
        await self.app(scope, receive, self._send_with_gzip)

    async def _send_with_gzip(self, message: dict) -> None:
        msg_type = message["type"]
        if msg_type == "http.response.start":
            raw_headers = list(message.get("headers") or [])
            content_type = ""
            has_encoding = False
            for k, v in raw_headers:
                kl = k.lower()
                if kl == b"content-encoding":
                    has_encoding = True
                elif kl == b"content-type":
                    content_type = v.decode("latin-1")
            if (
                has_encoding
                or message.get("status") == 206
                or _should_skip_gzip_content_type(content_type)
            ):
                self.passthrough = True
                await self.send(message)
                return
            self.initial_message = {**message, "headers": raw_headers}
            return

        if msg_type == "http.response.body":
            if self.passthrough:
                await self.send(message)
                return
            body = message.get("body", b"") or b""
            more_body = bool(message.get("more_body", False))
            if not self.started:
                self.started = True
                if len(body) < self.minimum_size and not more_body:
                    await self.send(self.initial_message)
                    await self.send(message)
                    return
                compressed = await self._compress(body, more_body)
                headers = [
                    (k, v)
                    for k, v in self.initial_message.get("headers", [])
                    if k.lower() != b"content-length"
                ]
                headers = _add_vary_accept_encoding(headers)
                headers.append((b"content-encoding", b"gzip"))
                if not more_body and not self.initial_message.get("trailers", False):
                    headers.append((b"content-length", str(len(compressed)).encode("latin-1")))
                self.initial_message["headers"] = headers
                await self.send(self.initial_message)
                await self.send({**message, "body": compressed})
                return
            compressed = await self._compress(body, more_body)
            await self.send({**message, "body": compressed})
            return

        if msg_type == "http.response.pathsend":
            if not self.passthrough and not self.started:
                self.passthrough = True
                await self.send(self.initial_message)
            await self.send(message)
            return

        await self.send(message)


class _SafeGZipMiddleware(GZipMiddleware):
    """跳过已压缩二进制与流式响应的 GZip 中间件：
    对 .xlsx/.docx/.zip/.pdf/图片/音视频/SSE 零压缩直通，消除并发导出时的双倍内存与 CPU 抖动。
    """

    def __init__(self, app, minimum_size: int = 500, compresslevel: int = 6) -> None:
        super().__init__(app, minimum_size=minimum_size)
        self.app = app
        self.minimum_size = minimum_size
        self.compresslevel = compresslevel

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        accepts_gzip = False
        for k, v in scope.get("headers") or ():
            if k.lower() == b"accept-encoding" and b"gzip" in v.lower():
                accepts_gzip = True
                break
        if not accepts_gzip:
            await self.app(scope, receive, send)
            return
        responder = _SafeGZipResponder(
            self.app,
            minimum_size=self.minimum_size,
            compresslevel=self.compresslevel,
        )
        await responder(scope, receive, send)


app = FastAPI(title="dsh-web supervision", lifespan=_lifespan)
app.add_middleware(
    _SafeGZipMiddleware,
    minimum_size=_env_int("DSH_SUP_GZIP_MIN_SIZE", 1024, minimum=1),
)

_AUDIT_SKIP_PATHS = frozenset(
    {
        "/api/supervision/cockpit/qa",
        "/api/supervision/help/qa",
        f"{SERVICE_PATH}/api/supervision/cockpit/qa",
        f"{SERVICE_PATH}/api/supervision/help/qa",
    }
)


@app.middleware("http")
async def _beijing_audit_log(request: Request, call_next):
    resp = await call_next(request)
    if (
        request.method in ("POST", "PUT", "PATCH", "DELETE")
        and resp.status_code < 400
        and request.url.path not in _AUDIT_SKIP_PATHS
    ):
        actor = (request.headers.get("x-dsh-user") or "").strip() or _browser_user(request) or ""
        if actor:
            cached = _DIR_CACHE.get("data") or {}
            real_name = next(
                (
                    u.get("real_name") or actor
                    for u in (cached.get("users") or [])
                    if u.get("username") == actor
                ),
                actor,
            )
            now_str = datetime.datetime.now(CN_TZ).strftime("%Y-%m-%d %H:%M:%S")
            print(
                f"[督办审计] {now_str} 操作人={actor} 姓名={real_name} 动作={request.method} {request.url.path} 状态={resp.status_code}",
                flush=True,
            )
    return resp


@app.exception_handler(_AuthDenied)
async def _auth_denied(request: Request, exc: _AuthDenied):
    return JSONResponse({"error": exc.message}, status_code=exc.status)


@app.exception_handler(HTTPException)
async def _http_exc_handler(request: Request, exc: HTTPException):
    detail = exc.detail
    if isinstance(detail, dict):
        return JSONResponse(detail, status_code=exc.status_code)
    return JSONResponse({"error": str(detail)}, status_code=exc.status_code)


_register_routes()
