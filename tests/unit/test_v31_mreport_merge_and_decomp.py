"""重点工作督办 v2.3.0（Migration 0032）全量契约单元测试：
T1. 跨部门周月报合并预览、合并执行、台账支线同步、合并总表 Excel 与全部门公文 Word .zip 导出及写操作权限/同源护栏；
T2. 期次快照自动留存（submit / merge / reject / rollback）、已合并部门退回触发 merged_stale 旧总表失效提示及一键回滚；
T3. 公文 Word 母版（.docx）上传、规则嗅探 + LLM 原文防幻觉识别与 Fail-Loud、固定值 30 磅行距及四级公文字体套打、线下编辑 Word 回收回填；
T4. 年度重点工作任务分解表多级列头向下继承、`各部门 / 各中心` 零硬编码通配拆单、实际完成时间（completed_date）与上会通报版督办台账（#C6EFCE 标绿）导出。
"""

from __future__ import annotations

import base64
import datetime
import importlib
import importlib.util
import io
import json
import os
import re
import sys
import zipfile
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import docx
import openpyxl
import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml.ns import qn
from docx.shared import Mm, Pt
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import create_engine, event, text
from sqlalchemy.pool import StaticPool

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_DIR = REPO_ROOT / "service"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

os.environ.setdefault("JUPYTERHUB_API_URL", "http://hub:8081/hub/api")
os.environ.setdefault("DSH_PUBLIC_ORIGIN", "https://localhost:8443")
os.environ.setdefault("DSH_SUPERVISION_API_TOKEN", "unit-test-token")
os.environ.setdefault("DSH_PLATFORM_SECRET", "unit-test-secret")
os.environ.setdefault("DSH_PLATFORM_INTERNAL_URL", "http://127.0.0.1:59999")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DSH_SUPERVISION_SCHEDULER", "0")

from app import (
    ai_assist,
    auth_org,
    categories,
    cockpit,
    llm,
    main,
    mreports,
    reports,
    tasks_flow,
    xexport,
)


def _find_0031_migration_path() -> Path:
    versions_dir = SERVICE_DIR / "alembic" / "versions"
    matches = sorted(versions_dir.glob("0032_*.py"))
    assert matches, "缺少 Alembic 0032 迁移脚本 (service/alembic/versions/0032_*.py)"
    return matches[0]


def _run_0031_upgrade(conn) -> object:
    mig_path = _find_0031_migration_path()
    spec = importlib.util.spec_from_file_location("mig_0032_v32", mig_path)
    assert spec is not None and spec.loader is not None
    mig_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig_mod)
    assert mig_mod.revision == "0032"
    assert mig_mod.down_revision == "0031"
    ctx = MigrationContext.configure(conn)
    with Operations.context(ctx):
        mig_mod.upgrade()
    return mig_mod


def _make_v31_engine():
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(eng, "connect")
    def _reg_funcs(dbapi_conn, _rec):
        dbapi_conn.create_function("now", 0, lambda: "2026-12-08T10:00:00+08:00")

    with eng.begin() as conn:
        conn.connection.executescript(
            """
            CREATE TABLE departments (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                enabled BOOLEAN DEFAULT 1,
                company_id TEXT DEFAULT '',
                company_name TEXT DEFAULT '',
                isc_org_id TEXT DEFAULT '',
                isc_org_path TEXT DEFAULT '',
                parent_id INTEGER,
                sort_no INTEGER DEFAULT 1
            );
            CREATE TABLE dept_roles (
                dept_id INTEGER,
                role TEXT,
                username TEXT,
                PRIMARY KEY (dept_id, role)
            );
            CREATE TABLE user_departments (username TEXT PRIMARY KEY, dept_id INTEGER);
            CREATE TABLE platform_roles (role TEXT, username TEXT);
            CREATE TABLE sup_members (
                username TEXT PRIMARY KEY,
                display_name TEXT DEFAULT '',
                unit_tag TEXT DEFAULT '',
                dept_tag TEXT DEFAULT '',
                roles TEXT DEFAULT '[]',
                updated_by TEXT DEFAULT '',
                updated_at TEXT DEFAULT ''
            );
            CREATE TABLE sup_settings (key TEXT PRIMARY KEY, value TEXT, updated_by TEXT, updated_at TEXT);
            CREATE TABLE sup_categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                code TEXT NOT NULL,
                builtin BOOLEAN DEFAULT 0,
                sort_no INTEGER DEFAULT 100,
                in_cockpit_chart BOOLEAN DEFAULT 1,
                cockpit_collapse BOOLEAN DEFAULT 0,
                enabled BOOLEAN DEFAULT 1,
                config TEXT NOT NULL DEFAULT '{}',
                created_at TEXT DEFAULT ''
            );
            CREATE TABLE sup_l1_l2_dict (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                l1_name TEXT NOT NULL,
                l2_name TEXT NOT NULL,
                l3_name TEXT NOT NULL DEFAULT '',
                sort_no INTEGER DEFAULT 100,
                enabled BOOLEAN DEFAULT 1,
                created_by TEXT DEFAULT 'system',
                updated_at TEXT DEFAULT '2026-12-08',
                created_at TEXT DEFAULT '2026-12-08',
                UNIQUE (l1_name, l2_name, l3_name)
            );
            CREATE TABLE sup_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_id INTEGER NOT NULL,
                seq INTEGER NOT NULL DEFAULT 1,
                seq_no INTEGER NOT NULL DEFAULT 1,
                code TEXT NOT NULL UNIQUE,
                assign_date TEXT DEFAULT '',
                title TEXT NOT NULL,
                l1_name TEXT DEFAULT '',
                l2_name TEXT DEFAULT '',
                l3_name TEXT DEFAULT '',
                classify TEXT DEFAULT '[]',
                extra TEXT DEFAULT '{}',
                dept_id INTEGER,
                dept_admin TEXT,
                dept_head TEXT,
                lead_leader TEXT,
                issue_leader TEXT,
                issue_leaders TEXT DEFAULT '[]',
                lead_eq_issue BOOLEAN DEFAULT 0,
                principal TEXT,
                executor TEXT,
                accept_criteria TEXT DEFAULT '',
                feedback_freq TEXT DEFAULT 'weekly',
                deadline TEXT DEFAULT '',
                progress TEXT DEFAULT '',
                progress_pct REAL,
                coop_progress_pct REAL,
                overdue_resp_depts TEXT DEFAULT '[]',
                coop_lag_depts TEXT DEFAULT '[]',
                status TEXT DEFAULT '待承接',
                stage TEXT DEFAULT 'pending_accept',
                score TEXT,
                included BOOLEAN DEFAULT 1,
                remark TEXT DEFAULT '',
                created_by TEXT DEFAULT 'yikedeng',
                created_at TEXT DEFAULT '2026-12-08T09:00:00+08:00',
                activated_at TEXT,
                archived_at TEXT
            );
            CREATE TABLE sup_task_depts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                kind TEXT NOT NULL DEFAULT 'resp',
                dept_admin TEXT,
                supervisor_head TEXT,
                dept_head TEXT,
                lead_leader TEXT,
                lead_leaders TEXT DEFAULT '[]',
                executor TEXT,
                standard TEXT DEFAULT '',
                accept_criteria TEXT DEFAULT '',
                deadline TEXT DEFAULT '',
                freq TEXT DEFAULT 'weekly',
                feedback_freq TEXT DEFAULT 'weekly',
                progress_pct REAL,
                progress_note TEXT DEFAULT '',
                report_status TEXT DEFAULT '推进中',
                status TEXT DEFAULT 'active',
                line_status TEXT DEFAULT 'pending_assign',
                score TEXT,
                assigned_at TEXT,
                plan_submitted_at TEXT,
                acked_at TEXT,
                acked_by TEXT
            );
            CREATE TABLE sup_steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                stage TEXT NOT NULL,
                report_id INTEGER,
                dept_id INTEGER,
                step_group TEXT NOT NULL DEFAULT 'branch',
                round INTEGER NOT NULL DEFAULT 1,
                step_no INTEGER NOT NULL DEFAULT 1,
                role TEXT NOT NULL,
                approver TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'approve',
                status TEXT NOT NULL DEFAULT 'pending',
                score TEXT,
                comment TEXT DEFAULT '',
                acted_at TEXT,
                created_at TEXT DEFAULT '2026-12-08T09:00:00+08:00'
            );
            CREATE TABLE sup_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                period_kind TEXT DEFAULT 'weekly',
                period_start TEXT DEFAULT '2026-12-07',
                period_end TEXT DEFAULT '2026-12-13',
                status TEXT DEFAULT 'open',
                late BOOLEAN DEFAULT 0,
                report_status TEXT DEFAULT '',
                progress_note TEXT DEFAULT '',
                progress_pct REAL,
                delay_note TEXT DEFAULT '',
                offline_reported BOOLEAN DEFAULT 0,
                no_progress BOOLEAN DEFAULT 0,
                submitted_by TEXT,
                submitted_at TEXT,
                created_at TEXT DEFAULT '2026-12-08T09:00:00+08:00'
            );
            CREATE TABLE sup_report_checks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                report_id INTEGER NOT NULL,
                has_issue BOOLEAN DEFAULT 0,
                category TEXT DEFAULT '',
                opinion TEXT DEFAULT '',
                created_at TEXT DEFAULT '2026-12-08T09:00:00+08:00'
            );
            CREATE TABLE sup_attachments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                task_code TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id INTEGER NOT NULL,
                file_name TEXT NOT NULL,
                mime_type TEXT DEFAULT 'text/plain',
                file_size INTEGER DEFAULT 0,
                file_data TEXT DEFAULT '',
                uploaded_by TEXT DEFAULT '',
                created_at TEXT DEFAULT '2026-12-08T09:00:00+08:00'
            );
            CREATE TABLE sup_task_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code_a TEXT NOT NULL,
                code_b TEXT NOT NULL,
                reason TEXT DEFAULT '',
                created_by TEXT DEFAULT '',
                created_at TEXT DEFAULT '2026-12-08T09:00:00+08:00'
            );
            CREATE TABLE sup_changes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                new_criteria TEXT,
                new_deadline TEXT,
                new_freq TEXT,
                reason TEXT NOT NULL,
                status TEXT DEFAULT 'flow',
                submitted_by TEXT,
                submitted_at TEXT,
                decided_at TEXT
            );
            CREATE TABLE sup_directives (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                author TEXT NOT NULL,
                role TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at TEXT DEFAULT '2026-12-08T09:00:00+08:00'
            );
            CREATE TABLE sup_directive_targets (
                directive_id INTEGER NOT NULL,
                task_id INTEGER NOT NULL,
                username TEXT NOT NULL,
                target_role TEXT NOT NULL,
                acked_at TEXT,
                PRIMARY KEY (directive_id, username)
            );
            CREATE TABLE sup_assessments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                note TEXT NOT NULL,
                file_name TEXT DEFAULT '',
                status TEXT DEFAULT 'flow',
                created_by TEXT,
                created_at TEXT DEFAULT '2026-12-08T09:00:00+08:00',
                decided_at TEXT
            );
            CREATE TABLE sup_leader_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                author TEXT NOT NULL,
                target_leaders TEXT NOT NULL DEFAULT '[]',
                summary TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                reply_comment TEXT NOT NULL DEFAULT '',
                replied_by TEXT,
                replied_at TEXT,
                created_at TEXT DEFAULT '2026-12-08T09:00:00+08:00'
            );
            CREATE TABLE sup_imports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_id INTEGER NOT NULL,
                filename TEXT NOT NULL,
                text TEXT DEFAULT '',
                normalized TEXT DEFAULT '{}',
                candidates TEXT DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'pending',
                created_by TEXT NOT NULL,
                created_at TEXT DEFAULT '2026-12-08T09:00:00+08:00'
            );
            CREATE TABLE sup_mreport_templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dept_id INTEGER,
                name TEXT NOT NULL,
                period_type TEXT NOT NULL DEFAULT 'monthly',
                config TEXT NOT NULL DEFAULT '{}',
                sections TEXT DEFAULT '[]',
                enabled BOOLEAN DEFAULT 1,
                created_by TEXT DEFAULT 'system',
                created_at TEXT DEFAULT '2026-12-08T09:00:00+08:00',
                updated_at TEXT DEFAULT '2026-12-08T09:00:00+08:00'
            );
            CREATE TABLE sup_mreport_issues (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                period_type TEXT NOT NULL DEFAULT 'monthly',
                month TEXT NOT NULL,
                template_id INTEGER,
                opened_by TEXT DEFAULT 'system',
                created_at TEXT DEFAULT '2026-12-08T09:00:00+08:00',
                UNIQUE (period_type, month)
            );
            CREATE TABLE sup_mreports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                issue_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                sections TEXT DEFAULT '{}',
                tables TEXT DEFAULT '[]',
                tasks_snapshot TEXT DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'draft',
                submitted_by TEXT,
                submitted_at TEXT,
                approved_by TEXT,
                approved_at TEXT,
                urged_at TEXT,
                locked_by TEXT,
                locked_at TEXT,
                version INTEGER NOT NULL DEFAULT 1,
                updated_by TEXT DEFAULT '',
                updated_at TEXT DEFAULT '2026-12-08T09:00:00+08:00',
                reject_reason TEXT,
                created_at TEXT DEFAULT '2026-12-08T09:00:00+08:00'
            );

            INSERT INTO departments (id, name, enabled, sort_no) VALUES
                (10, '技术发展部', 1, 1),
                (20, '通信建设运维中心', 1, 2),
                (30, '安全监察部', 1, 3),
                (40, '综合管理部', 1, 4),
                (50, '数字化运营中心', 1, 5),
                (99, '已停用历史专班部', 0, 99);

            INSERT INTO dept_roles (dept_id, role, username) VALUES
                (10, 'head', 'zhangxing'), (10, 'admin', 'huluona'), (10, 'leader', 'daicheng'),
                (20, 'head', 'wangjizhe'), (20, 'admin', 'wulinxia'), (20, 'leader', 'xielujiang'),
                (30, 'head', 'sec_head'), (30, 'admin', 'sec_admin'), (30, 'leader', 'daicheng'),
                (40, 'head', 'zh_head'), (40, 'admin', 'zh_admin'), (40, 'leader', 'tianpeng'),
                (50, 'head', 'dig_head'), (50, 'admin', 'dig_admin'), (50, 'leader', 'xielujiang');

            INSERT INTO user_departments (username, dept_id) VALUES
                ('denglingli', 10), ('zhangxing', 10), ('huluona', 10),
                ('chenlu', 20), ('wangjizhe', 20), ('wulinxia', 20),
                ('sec_exec', 30), ('sec_head', 30), ('sec_admin', 30),
                ('zh_exec', 40), ('zh_head', 40), ('zh_admin', 40),
                ('dig_exec', 50), ('dig_head', 50), ('dig_admin', 50),
                ('yikedeng', 40);

            INSERT INTO platform_roles (role, username) VALUES
                ('principal', 'zhangjinming'),
                ('inspector', 'yikedeng'),
                ('sup_admin', 'dengjunlin');

            INSERT INTO sup_settings (key, value, updated_by, updated_at) VALUES
                ('dept_short_map', '{"综合管理部": "综合部"}', 'dengjunlin', '2026-12-08T09:00:00+08:00');
            """
        )
        # 执行 0031 迁移两次以验证 SQLite 幂等兼容
        _run_0031_upgrade(conn)
        _run_0031_upgrade(conn)

    with patch.object(categories, "engine", eng):
        categories._seed_presets()
    return eng


def _patch_v31_env(eng, *, fixed_date: datetime.date = datetime.date(2026, 12, 8)):
    for opt_mod in ("app.mreport_merge", "app.mreport_docx_tpl"):
        try:
            importlib.import_module(opt_mod)
        except ModuleNotFoundError:
            pass

    fake_users = {
        u: True
        for u in (
            "zhangjinming",
            "daicheng",
            "xielujiang",
            "tianpeng",
            "yikedeng",
            "dengjunlin",
            "zhangxing",
            "huluona",
            "denglingli",
            "wangjizhe",
            "wulinxia",
            "chenlu",
            "sec_head",
            "sec_admin",
            "sec_exec",
            "zh_head",
            "zh_admin",
            "zh_exec",
            "dig_head",
            "dig_admin",
            "dig_exec",
        )
    }
    fake_names = {
        "zhangjinming": "张津铭",
        "daicheng": "戴诚",
        "xielujiang": "谢禄江",
        "tianpeng": "田鹏",
        "yikedeng": "易剋燈",
        "dengjunlin": "邓钧霖",
        "zhangxing": "张兴",
        "huluona": "胡罗娜",
        "denglingli": "邓灵莉",
        "wangjizhe": "王吉哲",
        "wulinxia": "吴林霞",
        "chenlu": "陈露",
        "sec_head": "安监主任",
        "sec_admin": "安监管理员",
        "sec_exec": "安监专干",
        "zh_head": "综合主任",
        "zh_admin": "综合管理员",
        "zh_exec": "综合专干",
        "dig_head": "数运主任",
        "dig_admin": "数运管理员",
        "dig_exec": "数运专干",
    }
    fixed_iso = f"{fixed_date.isoformat()}T10:00:00+08:00"

    st = ExitStack()
    for mod_name, mod_obj in list(sys.modules.items()):
        if (mod_name == "app" or mod_name.startswith("app.")) and mod_obj is not None:
            if hasattr(mod_obj, "engine"):
                st.enter_context(patch.object(mod_obj, "engine", eng))
            if hasattr(mod_obj, "today_cn"):
                st.enter_context(patch.object(mod_obj, "today_cn", return_value=fixed_date))
            if hasattr(mod_obj, "_now_iso"):
                st.enter_context(patch.object(mod_obj, "_now_iso", return_value=fixed_iso))

    st.enter_context(patch.object(auth_org, "IS_MANAGED_APP", False))
    st.enter_context(patch.object(auth_org, "_is_admin", return_value=False))
    st.enter_context(patch.object(auth_org, "_platform_directory", return_value=None))
    st.enter_context(patch.object(auth_org, "_users_directory", return_value=fake_users))
    st.enter_context(patch.object(auth_org, "_user_for_token", side_effect=lambda tok: "yikedeng" if tok == "inst-tok-yikedeng" else None))
    for mod_obj in (auth_org, tasks_flow, cockpit, mreports, reports):
        if hasattr(mod_obj, "_real_names_map"):
            st.enter_context(patch.object(mod_obj, "_real_names_map", return_value=fake_names))
    st.enter_context(patch.object(reports, "_run_qc_jobs_async", lambda *_a, **_kw: None))
    return st


def _browser_headers_and_cookies(username: str, *, origin_override: str | None = None) -> tuple[dict[str, str], None]:
    pub_origin = auth_org.PUBLIC_ORIGIN or "https://localhost:8443"
    eff_origin = origin_override if origin_override is not None else pub_origin
    token = auth_org.signer.dumps({"u": username})
    headers = {
        "Origin": eff_origin,
        "Referer": f"{eff_origin}/user/{username}/",
        "Cookie": f"{auth_org.SESSION_COOKIE}={token}",
    }
    return headers, None


def _make_client() -> TestClient:
    pub_origin = auth_org.PUBLIC_ORIGIN or "https://localhost:8443"
    return TestClient(main.app, base_url=pub_origin)


def _find_preview_task_item(preview_payload: dict, *, task_id: int, code: str, title: str) -> dict:
    buckets: list = []
    for key in (
        "annual",
        "annual_items",
        "annual_tasks",
        "meeting",
        "meeting_items",
        "meeting_tasks",
        "items",
        "tasks",
        "rows",
    ):
        val = preview_payload.get(key)
        if isinstance(val, list):
            buckets.extend(x for x in val if isinstance(x, dict))
    for item in buckets:
        if (
            item.get("task_id") == task_id
            or item.get("id") == task_id
            or (code and (item.get("code") == code or item.get("_code") == code))
            or (title and (item.get("title") == title or item.get("col3") == title or item.get("任务内容") == title))
        ):
            return item
    raise AssertionError(f"在 merge-preview 响应中未找到目标事项 task_id={task_id} title={title}: {preview_payload}")


def _extract_preview_progress(item: dict) -> str:
    for key in ("merged_progress", "progress", "col5", "执行情况", "工作进展", "progress_note"):
        if key in item and item[key] is not None:
            return str(item[key])
    raise AssertionError(f"merge-preview 任务项缺少合并进展字段: {item}")


def _seed_active_task(
    conn,
    *,
    category_code: str,
    code: str,
    seq_no: int,
    title: str,
    resp_dept_ids: list[int],
    coop_dept_ids: list[int] | None = None,
    l1_name: str = "",
    l2_name: str = "",
    deadline: str = "2026-12-28",
    initial_progress: str = "",
    progress_pct: float | None = 50.0,
) -> int:
    cat_id = conn.execute(
        text("SELECT id FROM sup_categories WHERE code = :c LIMIT 1"),
        {"c": category_code},
    ).scalar()
    if not cat_id:
        cat_id = conn.execute(text("SELECT id FROM sup_categories ORDER BY id LIMIT 1")).scalar()
    tid = int(
        conn.execute(
            text(
                "INSERT INTO sup_tasks ("
                " category_id, seq, seq_no, code, assign_date, title, l1_name, l2_name,"
                " dept_id, issue_leader, issue_leaders, feedback_freq, deadline,"
                " progress, progress_pct, status, stage, included, created_by, created_at, activated_at"
                ") VALUES ("
                " :cid, :seq, :seq, :code, '2026-12-01', :title, :l1, :l2,"
                " :did, 'zhangjinming', '[\"zhangjinming\"]', 'monthly', :dl,"
                " :prog, :pct, '推进中', 'active', 1, 'yikedeng', '2026-12-01T09:00:00+08:00', '2026-12-01T09:30:00+08:00'"
                ") RETURNING id"
            ),
            {
                "cid": cat_id,
                "seq": seq_no,
                "code": code,
                "title": title,
                "l1": l1_name,
                "l2": l2_name,
                "did": resp_dept_ids[0],
                "dl": deadline,
                "prog": initial_progress,
                "pct": progress_pct,
            },
        ).scalar()
    )
    exec_by_dept = {
        10: ("denglingli", "zhangxing", "daicheng"),
        20: ("chenlu", "wangjizhe", "xielujiang"),
        30: ("sec_exec", "sec_head", "daicheng"),
        40: ("zh_exec", "zh_head", "tianpeng"),
        50: ("dig_exec", "dig_head", "xielujiang"),
    }
    for did in resp_dept_ids:
        ex, hd, ld = exec_by_dept[did]
        conn.execute(
            text(
                "INSERT INTO sup_task_depts ("
                " task_id, dept_id, kind, dept_head, lead_leader, lead_leaders, executor,"
                " standard, accept_criteria, deadline, freq, feedback_freq,"
                " progress_pct, progress_note, report_status, status, line_status"
                ") VALUES ("
                " :tid, :did, 'resp', :hd, :ld, :lds, :ex,"
                " '按期完成量化目标', '按期完成量化目标', :dl, 'monthly', 'monthly',"
                " :pct, :prog, '推进中', 'active', 'active'"
                ")"
            ),
            {
                "tid": tid,
                "did": did,
                "hd": hd,
                "ld": ld,
                "lds": json.dumps([ld]),
                "ex": ex,
                "dl": deadline,
                "pct": progress_pct,
                "prog": initial_progress,
            },
        )
    for did in coop_dept_ids or []:
        ex, hd, _ = exec_by_dept[did]
        conn.execute(
            text(
                "INSERT INTO sup_task_depts ("
                " task_id, dept_id, kind, dept_head, executor, status, line_status"
                ") VALUES (:tid, :did, 'coop', :hd, :ex, 'active', 'coop_acked')"
            ),
            {"tid": tid, "did": did, "hd": hd, "ex": ex},
        )
    return tid


def _build_synthetic_mother_template_docx() -> bytes:
    """构造自包含国企公文月报母版 .docx（竖版封面+四章+备注说明 -> 分节符 -> 横版五列占位附表）。"""
    doc = docx.Document()

    sec0 = doc.sections[0]
    sec0.orientation = WD_ORIENT.PORTRAIT
    sec0.page_width = Mm(210)
    sec0.page_height = Mm(297)
    sec0.header.paragraphs[0].text = "重点工作月报公文母版页眉"

    def _add_styled_para(txt: str, font_name: str, size_pt: float, *, center: bool = False) -> None:
        p = doc.add_paragraph()
        if center:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(txt)
        r.font.name = font_name
        r.font.size = Pt(size_pt)
        rpr = r._element.get_or_add_rPr()
        rf = rpr.get_or_add_rFonts()
        rf.set(qn("w:eastAsia"), font_name)
        rf.set(qn("w:ascii"), font_name)
        rf.set(qn("w:hAnsi"), font_name)

    # p[0]..p[13] 均非空，保证段落索引在全量段落与非空段落两种口径下完全一致
    _add_styled_para("月度工作情况汇报（模板）", "方正小标宋_GBK", 22, center=True)  # idx 0
    _add_styled_para("（2026年5月）", "方正仿宋_GBK", 16, center=True)  # idx 1
    _add_styled_para("部门、中心、分公司", "方正仿宋_GBK", 16, center=True)  # idx 2
    _add_styled_para("一、上月工作开展情况", "方正黑体_GBK", 16)  # idx 3
    _add_styled_para("1.上月月度会上布置了？？项重点工作，具体详见附表。", "方正仿宋_GBK", 16)  # idx 4
    _add_styled_para("二、本月工作计划（原则上内容不少于整体篇幅40%）", "方正黑体_GBK", 16)  # idx 5
    _add_styled_para("1.XXX：XXX。", "方正仿宋_GBK", 16)  # idx 6
    _add_styled_para("三、工作提醒", "方正黑体_GBK", 16)  # idx 7
    _add_styled_para("XXX。", "方正仿宋_GBK", 16)  # idx 8
    _add_styled_para("四、存在问题及建议", "方正黑体_GBK", 16)  # idx 9
    _add_styled_para("XXX。", "方正仿宋_GBK", 16)  # idx 10
    _add_styled_para(
        "备注：总体内容要求日常工作不重复，聚焦重点、言简意赅，汇报不超过5分钟。",
        "方正仿宋_GBK",
        14,
    )  # idx 11
    _add_styled_para(
        "1.正文的结构层次依次按照“一、”、“（一）”、“1.”、“（1）”标注，第一层黑体，第二层楷体。",
        "方正仿宋_GBK",
        14,
    )  # idx 12
    _add_styled_para("2.页码格式：奇偶数不同，方正仿宋3号（例子：-1-）。", "方正仿宋_GBK", 14)  # idx 13

    # 新增横版分节（python-docx 自动插入带 w:sectPr 的分节段落）
    sec1 = doc.add_section(WD_SECTION.NEW_PAGE)
    sec1.orientation = WD_ORIENT.LANDSCAPE
    sec1.page_width = Mm(297)
    sec1.page_height = Mm(210)

    _add_styled_para("附表", "方正黑体_GBK", 16)
    _add_styled_para("年度重点工作开展情况表", "方正小标宋_GBK", 20, center=True)

    tbl = doc.add_table(rows=2, cols=5)
    tbl.style = "Table Grid"
    hdr = tbl.rows[0].cells
    merged_hdr = hdr[0].merge(hdr[2])
    merged_hdr.text = "工作任务"
    hdr[3].text = "牵头部门（中心）"
    hdr[4].text = "工作进展"
    row1 = tbl.rows[1].cells
    row1[0].text = "示例分类"
    row1[1].text = "示例指标"
    row1[2].text = "示例任务内容"
    row1[3].text = "示例部门"
    row1[4].text = "示例进展"

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _run_effective_font_name(run) -> str:
    rpr = run._element.find(qn("w:rPr"))
    if rpr is not None:
        rf = rpr.find(qn("w:rFonts"))
        if rf is not None:
            ea = rf.get(qn("w:eastAsia"))
            if ea:
                return ea
            asc = rf.get(qn("w:ascii"))
            if asc:
                return asc
    return run.font.name or ""


def _build_synthetic_0320_decomposition_xlsx() -> bytes:
    """构造与 0320 年度重点工作任务分解表同构的内存 .xlsx（含向下空白分组单元格与各部门/各中心通配符）。"""
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"

    ws.cell(1, 1, "2026年重点工作任务分解表")
    ws.merge_cells("A1:K1")
    ws.cell(2, 1, "备注：共分解重点工作任务1个方面，2个分项指标，3项具体任务。")
    ws.merge_cells("A2:K2")

    headers = [
        "序号",
        "任务名称",
        "任务序号",
        "分项指标",
        "工作要求",
        "重点工作任务分解",
        "执行情况",
        "分管/牵头领导",
        "主办/牵头部门（中心）",
        "会办/配合部门（中心）",
        "完成时限",
    ]
    for col_idx, h in enumerate(headers, start=1):
        ws.cell(3, col_idx, h)
        ws.merge_cells(start_row=3, start_column=col_idx, end_row=4, end_column=col_idx)

    data_rows = [
        # Row 5: 重点工作任务分解为空 -> title 取「工作要求」；执行情况="不填" 应清空；"各部门、各中心" 展开全部启用部门
        [
            "1",
            "全面夯实安全管理根基",
            "1",
            "筑牢大电网安全意识",
            "全面落实电网安全责任制，压实各级安全红线。",
            None,
            "不填",
            "戴诚",
            "各部门、各中心",
            None,
            "2026-12-25",
        ],
        # Row 6: 任务名称/任务序号/分项指标向下留空继承；重点工作任务分解非空优先作为 title；"各部门" 仅展开 *部
        [
            "2",
            None,
            None,
            None,
            "（2）强化机关本部安全生产规程制度学习。",
            "每月开展机关各部门安全生产规程制度抽查并通报。",
            None,
            "戴诚",
            "各部门",
            None,
            "2026-12-28",
        ],
        # Row 7: 任务名称继续向下留空继承，分项指标切换新值；重点工作任务分解为空 -> title 取「工作要求」；"各中心" 仅展开 *中心
        [
            "3",
            None,
            "2",
            "强化数字运维中心保障",
            "完成双中心核心生产平台灾备切换演练。",
            None,
            "已完成双中心预案评审",
            "谢禄江",
            "各中心",
            "安监部",
            "2026-12-30",
        ],
    ]
    for offset, row_vals in enumerate(data_rows, start=5):
        for col_idx, val in enumerate(row_vals, start=1):
            ws.cell(offset, col_idx, val)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_v31_t1_multidept_merge_preview_execute_ledger_sync_and_guards():
    """T1: 多部门周月报合并预览（【综合部】+【技发部】/单部门裸文本/空进展不覆盖）、合并回写台账、总表与压缩包导出及权限护栏。"""
    eng = _make_v31_engine()
    with _patch_v31_env(eng):
        # 校验 0031 迁移列与新表均已就绪
        with eng.connect() as conn:
            insp = sa.inspect(conn)
            assert insp.has_table("sup_mreport_snapshots")
            assert {"docx_filename", "docx_data", "markers"}.issubset(
                {c["name"] for c in insp.get_columns("sup_mreport_templates")}
            )
            assert {"merged_at", "merged_by", "merged_stale", "merged_stale_reason"}.issubset(
                {c["name"] for c in insp.get_columns("sup_mreport_issues")}
            )
            assert "completed_date" in {c["name"] for c in insp.get_columns("sup_task_depts")}
            assert "completed_date" in {c["name"] for c in insp.get_columns("sup_reports")}
            assert "raw_xlsx_b64" in {c["name"] for c in insp.get_columns("sup_imports")}

        with eng.begin() as conn:
            # 1) 双主办部门年度重点工作（综合管理部=40 在前，技术发展部=10 在后）
            t_multi = _seed_active_task(
                conn,
                category_code="NDMB",
                code="G230MULTI001",
                seq_no=1,
                title="推进数智督办底座跨部门协同治理",
                resp_dept_ids=[40, 10],
                l1_name="数智赋能",
                l2_name="平台底座建设",
                initial_progress="立项初始进展",
                progress_pct=50.0,
            )
            # 2) 单主办部门周月例会任务（综合管理部=40）
            t_meet = _seed_active_task(
                conn,
                category_code="ZYH",
                code="G230MEET0002",
                seq_no=2,
                title="抓实年末机房消防与应急值班抽查",
                resp_dept_ids=[40],
                initial_progress="",
                progress_pct=40.0,
            )
            # 3) 单主办年度重点工作（技术发展部=10），台账已有历史进展，月报留空验证绝不覆盖既有进展
            t_keep = _seed_active_task(
                conn,
                category_code="NDMB",
                code="G230EMPTY003",
                seq_no=3,
                title="存量历史进展防空值覆盖保护事项",
                resp_dept_ids=[10],
                l1_name="安全生产",
                l2_name="电网安全",
                initial_progress="台账既有历史进展记录",
                progress_pct=None,
            )

        client = _make_client()
        insp_hdr, insp_ck = _browser_headers_and_cookies("yikedeng")
        zh_hdr, zh_ck = _browser_headers_and_cookies("zh_head")
        jf_hdr, jf_ck = _browser_headers_and_cookies("zhangxing")
        exec_hdr, exec_ck = _browser_headers_and_cookies("denglingli")

        # 拉取 2026-12 月报列表（幂等初始化各启用部门草稿）
        r_list0 = client.get(
            "/api/supervision/mreports?period_type=monthly&period=2026-12",
            headers=insp_hdr,
            cookies=insp_ck,
        )
        assert r_list0.status_code == 200
        items0 = r_list0.json()["items"]
        zh_item = next(x for x in items0 if x["dept_id"] == 40)
        jf_item = next(x for x in items0 if x["dept_id"] == 10)
        zh_rid = zh_item["id"]
        jf_rid = jf_item["id"]

        # 填写综合管理部月报：正文填 3 章（第 4 章留空），附表 2 项全部填写
        zh_det = client.get(f"/api/supervision/mreports/{zh_rid}", headers=zh_hdr, cookies=zh_ck).json()
        zh_tables = zh_det["tables"]
        for tb in zh_tables:
            for row in tb.get("rows") or []:
                if row.get("_code") == "G230MULTI001":
                    row["col5"] = "已完成制度宣贯与跨部门统筹90%"
                    row["工作进展"] = row["col5"]
                elif row.get("_code") == "G230MEET0002":
                    row["col5"] = "已印发例会重点督办通知单并完成首轮抽查"
                    row["工作进展"] = row["col5"]
        zh_secs = {
            "上月工作开展情况": "扎实推进综合行政与督办协同。",
            "本月工作计划": "组织完成年度总结材料汇编。",
            "工作提醒": "请各部门按期报送迎峰度冬值班安排。",
            "存在问题及建议": "",
        }
        r_save_zh = client.put(
            f"/api/supervision/mreports/{zh_rid}",
            json={"sections": zh_secs, "tables": zh_tables, "base_version": zh_det["version"]},
            headers=zh_hdr,
            cookies=zh_ck,
        )
        assert r_save_zh.status_code == 200

        # 校验完成度统计字段（filled_progress_count=2/2，filled_sections_count=3/4）
        zh_det_after = client.get(f"/api/supervision/mreports/{zh_rid}", headers=zh_hdr, cookies=zh_ck).json()
        assert zh_det_after["filled_progress_count"] == 2
        assert zh_det_after["total_progress_count"] == 2
        assert zh_det_after["filled_sections_count"] == 3
        assert zh_det_after["total_sections_count"] == 4

        # 填写技术发展部月报：正文填满 4 章，G230MULTI001 填进展，G230EMPTY003 显式留空 ""
        jf_det = client.get(f"/api/supervision/mreports/{jf_rid}", headers=jf_hdr, cookies=jf_ck).json()
        jf_tables = jf_det["tables"]
        for tb in jf_tables:
            for row in tb.get("rows") or []:
                if row.get("_code") == "G230MULTI001":
                    row["col5"] = "已完成核心架构压测与接口联调85%"
                    row["工作进展"] = row["col5"]
                elif row.get("_code") == "G230EMPTY003":
                    row["col5"] = ""
                    row["工作进展"] = ""
        jf_secs = {
            "上月工作开展情况": "完成平台核心模块研发。",
            "本月工作计划": "推进全链路压测与上线评审。",
            "工作提醒": "做好接口变更窗口报备。",
            "存在问题及建议": "无。",
        }
        r_save_jf = client.put(
            f"/api/supervision/mreports/{jf_rid}",
            json={"sections": jf_secs, "tables": jf_tables, "base_version": jf_det["version"]},
            headers=jf_hdr,
            cookies=jf_ck,
        )
        assert r_save_jf.status_code == 200
        jf_det_after = client.get(f"/api/supervision/mreports/{jf_rid}", headers=jf_hdr, cookies=jf_ck).json()
        assert jf_det_after["filled_progress_count"] == 1
        assert jf_det_after["total_progress_count"] == 2
        assert jf_det_after["filled_sections_count"] == 4
        assert jf_det_after["total_sections_count"] == 4

        # 两部门提交月报（先设 sync_to_ledger=False，专门验证后续 merge(sync_to_ledger=True) 的回写能力）
        r_sub_zh = client.post(
            f"/api/supervision/mreports/{zh_rid}/submit",
            json={"action": "submit", "sync_to_ledger": False},
            headers=zh_hdr,
            cookies=zh_ck,
        )
        assert r_sub_zh.status_code == 200
        r_sub_jf = client.post(
            f"/api/supervision/mreports/{jf_rid}/submit",
            json={"action": "submit", "sync_to_ledger": False},
            headers=jf_hdr,
            cookies=jf_ck,
        )
        assert r_sub_jf.status_code == 200

        # 验证 GET /api/supervision/mreport/merge-preview 聚合格式
        r_prev = client.get(
            "/api/supervision/mreport/merge-preview?period_type=monthly&period=2026-12",
            headers=insp_hdr,
            cookies=insp_ck,
        )
        assert r_prev.status_code == 200
        prev_data = r_prev.json()

        item_multi = _find_preview_task_item(
            prev_data,
            task_id=t_multi,
            code="G230MULTI001",
            title="推进数智督办底座跨部门协同治理",
        )
        assert _extract_preview_progress(item_multi) == (
            "【综合部】已完成制度宣贯与跨部门统筹90%\n"
            "【技发部】已完成核心架构压测与接口联调85%"
        )

        item_meet = _find_preview_task_item(
            prev_data,
            task_id=t_meet,
            code="G230MEET0002",
            title="抓实年末机房消防与应急值班抽查",
        )
        assert _extract_preview_progress(item_meet) == "已印发例会重点督办通知单并完成首轮抽查"

        # 写操作安全护栏校验：
        # 1) 非浏览器实例令牌调用 POST /mreport/merge -> 403
        r_non_browser = client.post(
            "/api/supervision/mreport/merge",
            json={"period_type": "monthly", "period": "2026-12", "sync_to_ledger": True},
            headers={"Authorization": "token inst-tok-yikedeng"},
        )
        assert r_non_browser.status_code == 403

        # 2) 跨站 Origin 伪造请求调用 POST /mreport/merge -> 403
        bad_origin_hdr, _ = _browser_headers_and_cookies("yikedeng", origin_override="https://evil.invalid")
        r_bad_origin = client.post(
            "/api/supervision/mreport/merge",
            json={"period_type": "monthly", "period": "2026-12", "sync_to_ledger": True},
            headers=bad_origin_hdr,
            cookies=insp_ck,
        )
        assert r_bad_origin.status_code == 403

        # 3) 非督办专责普通执行人浏览器调用 POST /mreport/merge -> 403
        r_non_insp = client.post(
            "/api/supervision/mreport/merge",
            json={"period_type": "monthly", "period": "2026-12", "sync_to_ledger": True},
            headers=exec_hdr,
            cookies=exec_ck,
        )
        assert r_non_insp.status_code == 403

        # 督办专责执行正式合并（sync_to_ledger=True）
        r_merge = client.post(
            "/api/supervision/mreport/merge",
            json={"period_type": "monthly", "period": "2026-12", "sync_to_ledger": True},
            headers=insp_hdr,
            cookies=insp_ck,
        )
        assert r_merge.status_code == 200
        assert r_merge.json().get("ok") is True

        # 验证已提交报告状态流转为 merged，且锁定不可直接编辑
        r_list_merged = client.get(
            "/api/supervision/mreports?period_type=monthly&period=2026-12",
            headers=insp_hdr,
            cookies=insp_ck,
        )
        assert r_list_merged.status_code == 200
        merged_body = r_list_merged.json()
        assert bool(merged_body.get("merged_stale")) is False
        assert merged_body.get("merged_by") == "yikedeng"
        items_after_merge = {x["dept_id"]: x for x in merged_body["items"]}
        assert items_after_merge[40]["status"] == "merged"
        assert items_after_merge[10]["status"] == "merged"

        r_edit_locked = client.put(
            f"/api/supervision/mreports/{zh_rid}",
            json={"sections": zh_secs, "tables": zh_tables},
            headers=zh_hdr,
            cookies=zh_ck,
        )
        assert r_edit_locked.status_code in (403, 409)

        # 验证台账支线 sup_task_depts.progress_note 与 sup_tasks.progress 已回写，且空进展未覆盖既有历史记录
        with eng.connect() as conn:
            note_40 = conn.execute(
                text("SELECT progress_note FROM sup_task_depts WHERE task_id = :t AND dept_id = 40"),
                {"t": t_multi},
            ).scalar()
            note_10 = conn.execute(
                text("SELECT progress_note FROM sup_task_depts WHERE task_id = :t AND dept_id = 10"),
                {"t": t_multi},
            ).scalar()
            task_multi_prog = conn.execute(
                text("SELECT progress FROM sup_tasks WHERE id = :t"),
                {"t": t_multi},
            ).scalar()
            task_meet_prog = conn.execute(
                text("SELECT progress FROM sup_tasks WHERE id = :t"),
                {"t": t_meet},
            ).scalar()
            task_keep_prog = conn.execute(
                text("SELECT progress FROM sup_tasks WHERE id = :t"),
                {"t": t_keep},
            ).scalar()
            note_keep_10 = conn.execute(
                text("SELECT progress_note FROM sup_task_depts WHERE task_id = :t AND dept_id = 10"),
                {"t": t_keep},
            ).scalar()

        assert note_40 == "已完成制度宣贯与跨部门统筹90%"
        assert note_10 == "已完成核心架构压测与接口联调85%"
        assert "已完成制度宣贯与跨部门统筹90%" in str(task_multi_prog or "")
        assert "已完成核心架构压测与接口联调85%" in str(task_multi_prog or "")
        assert "已印发例会重点督办通知单并完成首轮抽查" in str(task_meet_prog or "")
        assert task_keep_prog == "台账既有历史进展记录"
        assert note_keep_10 == "台账既有历史进展记录"

        # 校验 GET /api/supervision/mreport/export-merged-xlsx 导出有效多 Sheet 工作簿且含合并「执行情况」
        r_xlsx = client.get(
            "/api/supervision/mreport/export-merged-xlsx?period_type=monthly&period=2026-12",
            headers=insp_hdr,
            cookies=insp_ck,
        )
        assert r_xlsx.status_code == 200
        wb = openpyxl.load_workbook(io.BytesIO(r_xlsx.content))
        assert len(wb.sheetnames) >= 2
        all_xlsx_texts: list[str] = []
        has_exec_header = False
        for sname in wb.sheetnames:
            ws = wb[sname]
            for r in range(1, ws.max_row + 1):
                for c in range(1, ws.max_column + 1):
                    v = ws.cell(r, c).value
                    if v is not None:
                        sv = str(v)
                        all_xlsx_texts.append(sv)
                        if "执行情况" in sv:
                            has_exec_header = True
        assert has_exec_header, f"合并总表缺少「执行情况」列头: {wb.sheetnames}"
        joined_xlsx = "\n".join(all_xlsx_texts)
        assert "【综合部】已完成制度宣贯与跨部门统筹90%\n【技发部】已完成核心架构压测与接口联调85%" in joined_xlsx
        assert "已印发例会重点督办通知单并完成首轮抽查" in joined_xlsx

        # 校验 GET /api/supervision/mreport/export-all-words 返回包含各报送部门 .docx 的合法 .zip
        r_zip = client.get(
            "/api/supervision/mreport/export-all-words?period_type=monthly&period=2026-12",
            headers=insp_hdr,
            cookies=insp_ck,
        )
        assert r_zip.status_code == 200
        with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zf:
            docx_names = [n for n in zf.namelist() if n.lower().endswith(".docx")]
            assert len(docx_names) >= 2
            assert any("综合管理部" in n for n in docx_names)
            assert any("技术发展部" in n for n in docx_names)
            for dn in docx_names:
                parsed_doc = docx.Document(io.BytesIO(zf.read(dn)))
                assert len(parsed_doc.paragraphs) > 0


def test_v31_t2_snapshots_merged_stale_and_rollback():
    """T2: 验证 submit / merge / reject 快照留存，已合并部门退回触发 merged_stale，回滚 merge 快照恢复状态与内容并记录 rollback 快照。"""
    eng = _make_v31_engine()
    with _patch_v31_env(eng):
        with eng.begin() as conn:
            _seed_active_task(
                conn,
                category_code="NDMB",
                code="G230SNAP0001",
                seq_no=1,
                title="期次快照回滚与旧总表失效护栏验证任务",
                resp_dept_ids=[40, 10],
                l1_name="数智赋能",
                l2_name="数据治理",
            )

        client = _make_client()
        insp_hdr, insp_ck = _browser_headers_and_cookies("yikedeng")
        zh_hdr, zh_ck = _browser_headers_and_cookies("zh_head")
        jf_hdr, jf_ck = _browser_headers_and_cookies("zhangxing")

        items = client.get(
            "/api/supervision/mreports?period_type=monthly&period=2026-12",
            headers=insp_hdr,
            cookies=insp_ck,
        ).json()["items"]
        zh_rid = next(x["id"] for x in items if x["dept_id"] == 40)
        jf_rid = next(x["id"] for x in items if x["dept_id"] == 10)

        # 保存并提交两个部门
        for rid, hdr, ck, prog_txt, plan_txt in (
            (zh_rid, zh_hdr, zh_ck, "综合部已合并定稿进展V1", "综合部原定本月工作计划V1"),
            (jf_rid, jf_hdr, jf_ck, "技发部已合并定稿进展V1", "技发部原定本月工作计划V1"),
        ):
            det = client.get(f"/api/supervision/mreports/{rid}", headers=hdr, cookies=ck).json()
            tbs = det["tables"]
            for tb in tbs:
                for row in tb.get("rows") or []:
                    row["col5"] = prog_txt
                    row["工作进展"] = prog_txt
            secs = dict(det["sections"])
            secs["本月工作计划"] = plan_txt
            assert (
                client.put(
                    f"/api/supervision/mreports/{rid}",
                    json={"sections": secs, "tables": tbs, "base_version": det["version"]},
                    headers=hdr,
                    cookies=ck,
                ).status_code
                == 200
            )
            assert (
                client.post(
                    f"/api/supervision/mreports/{rid}/submit",
                    json={"action": "submit"},
                    headers=hdr,
                    cookies=ck,
                ).status_code
                == 200
            )

        # 执行合并 -> 生成 merge 快照
        assert (
            client.post(
                "/api/supervision/mreport/merge",
                json={"period_type": "monthly", "period": "2026-12", "sync_to_ledger": True},
                headers=insp_hdr,
                cookies=insp_ck,
            ).status_code
            == 200
        )

        r_snaps_1 = client.get(
            "/api/supervision/mreport/snapshots?period_type=monthly&period=2026-12",
            headers=insp_hdr,
            cookies=insp_ck,
        )
        assert r_snaps_1.status_code == 200
        snaps_1 = r_snaps_1.json().get("snapshots") or r_snaps_1.json().get("items") or []
        snap_types_1 = [s["snapshot_type"] for s in snaps_1]
        assert "submit" in snap_types_1
        assert "merge" in snap_types_1
        merge_snap = next(s for s in snaps_1 if s["snapshot_type"] == "merge")

        # 验证快照备份可下载
        r_dl = client.get(
            f"/api/supervision/mreport/snapshots/{merge_snap['id']}/download",
            headers=insp_hdr,
            cookies=insp_ck,
        )
        assert r_dl.status_code == 200

        # 专责退回已处于 merged 状态的技术发展部报告 -> 状态变 rejected 且期次标记 merged_stale=True
        r_rej = client.post(
            f"/api/supervision/mreports/{jf_rid}/reject",
            json={"reason": "请补充测试验收报告文号后重交"},
            headers=insp_hdr,
            cookies=insp_ck,
        )
        assert r_rej.status_code == 200
        assert r_rej.json()["status"] == "rejected"

        list_after_rej = client.get(
            "/api/supervision/mreports?period_type=monthly&period=2026-12",
            headers=insp_hdr,
            cookies=insp_ck,
        ).json()
        assert list_after_rej["merged_stale"] is True
        assert "技术发展部" in str(list_after_rej.get("merged_stale_reason") or "")
        jf_row_rej = next(x for x in list_after_rej["items"] if x["dept_id"] == 10)
        assert jf_row_rej["status"] == "rejected"

        # 确认 reject 快照已记录
        snaps_2 = (
            client.get(
                "/api/supervision/mreport/snapshots?period_type=monthly&period=2026-12",
                headers=insp_hdr,
                cookies=insp_ck,
            )
            .json()
            .get("snapshots")
            or []
        )
        assert any(s["snapshot_type"] == "reject" for s in snaps_2)

        # 技术发展部退回后改写草稿内容，随后专责一键回滚至 merge 快照
        jf_det_rej = client.get(f"/api/supervision/mreports/{jf_rid}", headers=jf_hdr, cookies=jf_ck).json()
        tampered_secs = dict(jf_det_rej["sections"])
        tampered_secs["本月工作计划"] = "退回后临时改写的未定稿内容"
        tampered_tbs = jf_det_rej["tables"]
        for tb in tampered_tbs:
            for row in tb.get("rows") or []:
                row["col5"] = "退回后临时改写进展"
                row["工作进展"] = "退回后临时改写进展"
        assert (
            client.put(
                f"/api/supervision/mreports/{jf_rid}",
                json={"sections": tampered_secs, "tables": tampered_tbs, "base_version": jf_det_rej["version"]},
                headers=jf_hdr,
                cookies=jf_ck,
            ).status_code
            == 200
        )

        # 回滚到 merge 快照
        r_rb = client.post(
            f"/api/supervision/mreport/snapshots/{merge_snap['id']}/rollback",
            json={},
            headers=insp_hdr,
            cookies=insp_ck,
        )
        assert r_rb.status_code == 200
        assert r_rb.json().get("ok") is True

        # 验证回滚后：技术发展部恢复 merged 状态与合并时定稿内容，merged_stale 恢复 False，且新增 rollback 快照
        list_after_rb = client.get(
            "/api/supervision/mreports?period_type=monthly&period=2026-12",
            headers=insp_hdr,
            cookies=insp_ck,
        ).json()
        assert bool(list_after_rb.get("merged_stale")) is False
        jf_row_rb = next(x for x in list_after_rb["items"] if x["dept_id"] == 10)
        assert jf_row_rb["status"] == "merged"

        jf_det_rb = client.get(f"/api/supervision/mreports/{jf_rid}", headers=jf_hdr, cookies=jf_ck).json()
        assert jf_det_rb["status"] == "merged"
        assert jf_det_rb["sections"]["本月工作计划"] == "技发部原定本月工作计划V1"
        restored_col5 = [
            row["col5"]
            for tb in jf_det_rb["tables"]
            for row in (tb.get("rows") or [])
            if row.get("_code") == "G230SNAP0001"
        ]
        assert restored_col5 == ["技发部已合并定稿进展V1"]

        snaps_3 = (
            client.get(
                "/api/supervision/mreport/snapshots?period_type=monthly&period=2026-12",
                headers=insp_hdr,
                cookies=insp_ck,
            )
            .json()
            .get("snapshots")
            or []
        )
        assert any(s["snapshot_type"] == "rollback" for s in snaps_3)


def test_v31_t3_docx_mother_template_parse_render_and_offline_import():
    """T3: .docx 母版规则/LLM防幻觉解析与 Fail-Loud、30 磅行距+四级字体+剥离备注+竖横双节五列套打导出、线下编辑 .docx 回收回填。"""
    eng = _make_v31_engine()
    tpl_bytes = _build_synthetic_mother_template_docx()
    tpl_b64 = base64.b64encode(tpl_bytes).decode("ascii")

    with _patch_v31_env(eng):
        with eng.begin() as conn:
            _seed_active_task(
                conn,
                category_code="NDMB",
                code="G230DOCX0001",
                seq_no=1,
                title="建成新一代应急通信骨干环网双路由工程",
                resp_dept_ids=[40],
                l1_name="基础设施",
                l2_name="通信骨干网",
                initial_progress="已完成设备到货验收",
                progress_pct=70.0,
            )

        client = _make_client()
        insp_hdr, insp_ck = _browser_headers_and_cookies("yikedeng")
        zh_hdr, zh_ck = _browser_headers_and_cookies("zh_head")

        # 1) 规则模式解析 .docx 母版
        r_parse_rule = client.post(
            "/api/supervision/mreport/templates/parse-docx",
            json={"file_name": "template.docx", "file_data": tpl_b64, "use_llm": False},
            headers=insp_hdr,
            cookies=insp_ck,
        )
        assert r_parse_rule.status_code == 200
        rule_data = r_parse_rule.json()
        raw_secs = rule_data.get("sections") or []
        rule_titles = [s if isinstance(s, str) else str(s.get("title") or "") for s in raw_secs]
        assert len(rule_titles) == 4
        assert any("上月工作开展情况" in t for t in rule_titles)
        assert any("本月工作计划" in t for t in rule_titles)
        assert any("工作提醒" in t for t in rule_titles)
        assert any("存在问题及建议" in t for t in rule_titles)
        assert rule_data.get("has_task_table") is True
        markers = rule_data.get("markers") or {}
        assert markers.get("cover_title_prefix") == "月度工作情况汇报"
        assert any("备注" in p for p in (markers.get("notes_prefixes") or []))
        assert any("附表" in a for a in (markers.get("appendix_anchors") or []))

        # 2) LLM 模式：验证虚构幻觉章节标题被原文逐字过滤器剔除
        tpl_mod = importlib.import_module("app.mreport_docx_tpl")

        def _fake_llm_with_hallucinations(_sys_p, _usr_p, **_kw):
            return {
                "sections": [
                    {"paragraph_index": 3, "index": 3, "number_label": "一", "title": "上月工作开展情况"},
                    {"paragraph_index": 5, "index": 5, "number_label": "二", "title": "本月工作计划"},
                    {"paragraph_index": 5, "index": 5, "number_label": "五", "title": "大模型凭空捏造的第五章标题"},
                    {"paragraph_index": 7, "index": 7, "number_label": "三", "title": "工作提醒"},
                    {"paragraph_index": 9, "index": 9, "number_label": "四", "title": "存在问题及建议"},
                    {"paragraph_index": 999, "index": 999, "number_label": "六", "title": "越界虚构章节"},
                ],
                "cover_title_prefix": "月度工作情况汇报",
                "department_placeholder_keywords": ["部门", "中心", "分公司"],
                "notes_prefix": "备注：",
                "notes_prefixes": ["备注："],
                "appendix_anchors": ["附表", "年度重点工作开展情况表"],
            }

        with ExitStack() as llm_stack:
            llm_stack.enter_context(patch.object(llm, "call_gateway_json", side_effect=_fake_llm_with_hallucinations))
            if hasattr(tpl_mod, "call_gateway_json"):
                llm_stack.enter_context(
                    patch.object(tpl_mod, "call_gateway_json", side_effect=_fake_llm_with_hallucinations)
                )
            r_parse_llm = client.post(
                "/api/supervision/mreport/templates/parse-docx",
                json={"file_name": "template.docx", "file_data": tpl_b64, "use_llm": True},
                headers=insp_hdr,
                cookies=insp_ck,
            )
        assert r_parse_llm.status_code == 200
        llm_secs = [
            s if isinstance(s, str) else str(s.get("title") or "")
            for s in (r_parse_llm.json().get("sections") or [])
        ]
        assert len(llm_secs) == 4
        assert not any("捏造" in t or "虚构" in t for t in llm_secs)

        # 3) LLM 模式：网关故障严格 Fail-Loud（禁止静默降级回规则解析）
        def _fake_llm_down(*_a, **_kw):
            raise llm.LLMServiceError("模型网关连接超时（503）", status_code=503)

        with ExitStack() as err_stack:
            err_stack.enter_context(patch.object(llm, "call_gateway_json", side_effect=_fake_llm_down))
            if hasattr(tpl_mod, "call_gateway_json"):
                err_stack.enter_context(patch.object(tpl_mod, "call_gateway_json", side_effect=_fake_llm_down))
            r_llm_err = client.post(
                "/api/supervision/mreport/templates/parse-docx",
                json={"file_name": "template.docx", "file_data": tpl_b64, "use_llm": True},
                headers=insp_hdr,
                cookies=insp_ck,
            )
        assert r_llm_err.status_code >= 400
        assert r_llm_err.json().get("error")

        # 3b) LLM 模式：若模型返回的章节全部为原文不存在的幻觉标题，也必须 Fail-Loud 拒绝（不得静默生成空章节）
        def _fake_llm_all_hallucinated(*_a, **_kw):
            return {
                "sections": [
                    {"paragraph_index": 3, "index": 3, "number_label": "一", "title": "完全不存在于模板原文的幻觉标题"},
                ],
            }

        with ExitStack() as hall_stack:
            hall_stack.enter_context(patch.object(llm, "call_gateway_json", side_effect=_fake_llm_all_hallucinated))
            if hasattr(tpl_mod, "call_gateway_json"):
                hall_stack.enter_context(
                    patch.object(tpl_mod, "call_gateway_json", side_effect=_fake_llm_all_hallucinated)
                )
            r_all_hall = client.post(
                "/api/supervision/mreport/templates/parse-docx",
                json={"file_name": "template.docx", "file_data": tpl_b64, "use_llm": True},
                headers=insp_hdr,
                cookies=insp_ck,
            )
        assert r_all_hall.status_code >= 400

        # 3c) 内置零母版生成器 xexport.export_mreport_docx 同样遵循 30 磅固定行距、二级楷体与括号说明清洗
        builtin_docx_bytes = xexport.export_mreport_docx(
            "月度工作情况汇报",
            {
                "上月工作开展情况": "完成重点工程验收。",
                "本月工作计划（原则上内容不少于整体篇幅40%）": "（一）重点工程收官\n1.光缆工程方面：完成全线贯通。",
            },
            [],
            dept_name="综合管理部",
            period_subtitle="（2026年12月）",
            period_type="monthly",
        )
        builtin_doc = docx.Document(io.BytesIO(builtin_docx_bytes))
        assert not any("不少于整体篇幅40%" in p.text for p in builtin_doc.paragraphs)
        bp_sub = next(p for p in builtin_doc.paragraphs if "（一）重点工程收官" in p.text)
        assert bp_sub.paragraph_format.line_spacing_rule == WD_LINE_SPACING.EXACTLY
        assert bp_sub.paragraph_format.line_spacing == Pt(30)
        assert "方正楷体_GBK" in {_run_effective_font_name(r) for r in bp_sub.runs if r.text.strip()}

        # 4) 保存挂载了 docx_data 的月报母版（含 sample_sections 范文参考），验证列表返回 has_docx=True 且不泄露庞大 docx_data
        tpl_list_0 = client.get(
            "/api/supervision/mreport/templates?period_type=monthly",
            headers=insp_hdr,
            cookies=insp_ck,
        ).json()["templates"]
        monthly_tpl = tpl_list_0[0]
        clean_sec_names = ["上月工作开展情况", "本月工作计划", "工作提醒", "存在问题及建议"]
        upd_cfg = dict(monthly_tpl["config"])
        upd_cfg["sections"] = clean_sec_names
        upd_cfg["sample_sections"] = {"本月工作计划": "1.综合行政：一是统筹推进重点会议保障。"}
        markers_with_sample = {**markers, "sample_sections": upd_cfg["sample_sections"]}
        r_upd_tpl = client.put(
            f"/api/supervision/mreport/templates/{monthly_tpl['id']}",
            json={
                "name": monthly_tpl["name"],
                "period_type": "monthly",
                "config": upd_cfg,
                "docx_filename": "template.docx",
                "docx_data": tpl_b64,
                "markers": markers_with_sample,
            },
            headers=insp_hdr,
            cookies=insp_ck,
        )
        assert r_upd_tpl.status_code == 200

        tpl_list_1 = client.get(
            "/api/supervision/mreport/templates?period_type=monthly",
            headers=insp_hdr,
            cookies=insp_ck,
        ).json()["templates"]
        saved_tpl = next(t for t in tpl_list_1 if t["id"] == monthly_tpl["id"])
        assert saved_tpl["has_docx"] is True
        assert saved_tpl["docx_filename"] == "template.docx"
        assert not saved_tpl.get("docx_data")

        # 5) 编辑综合管理部月报（含二级标题「（一）」、三级方面标题「1.××方面」及普通正文），导出并核验公文套打版式
        m_items = client.get(
            "/api/supervision/mreports?period_type=monthly&period=2026-12",
            headers=insp_hdr,
            cookies=insp_ck,
        ).json()["items"]
        zh_rid = next(x["id"] for x in m_items if x["dept_id"] == 40)
        zh_det = client.get(f"/api/supervision/mreports/{zh_rid}", headers=zh_hdr, cookies=zh_ck).json()
        zh_tbs = zh_det["tables"]
        for tb in zh_tbs:
            for row in tb.get("rows") or []:
                if row.get("_code") == "G230DOCX0001":
                    row["col5"] = "线上初稿：完成骨干环网A段熔接测试80%"
                    row["工作进展"] = row["col5"]
        rich_secs = {
            "上月工作开展情况": "扎实推进骨干通信网建设。",
            "本月工作计划": (
                "（一）通信骨干网攻坚\n"
                "1.光缆割接方面：完成核心枢纽双路由切换演练。\n"
                "常态化开展无人值守机房电源巡检与隐患闭环。"
            ),
            "工作提醒": "请各中心于25日前完成应急物资盘点。",
            "存在问题及建议": "无。",
        }
        assert (
            client.put(
                f"/api/supervision/mreports/{zh_rid}",
                json={"sections": rich_secs, "tables": zh_tbs, "base_version": zh_det["version"]},
                headers=zh_hdr,
                cookies=zh_ck,
            ).status_code
            == 200
        )

        r_exp = client.get(
            f"/api/supervision/mreports/{zh_rid}/export",
            headers=zh_hdr,
            cookies=zh_ck,
        )
        assert r_exp.status_code == 200
        exported_bytes = r_exp.content
        out_doc = docx.Document(io.BytesIO(exported_bytes))

        # 核验母版页眉保留、封面部门占位替换、「备注：」说明块彻底剥离、章节括号说明剥离
        assert "重点工作月报公文母版页眉" in out_doc.sections[0].header.paragraphs[0].text
        para_texts = [p.text.strip() for p in out_doc.paragraphs if p.text.strip()]
        assert any(t == "综合管理部" for t in para_texts)
        assert not any("部门、中心、分公司" in t for t in para_texts)
        assert not any(t.startswith("备注：") or "汇报不超过5分钟" in t for t in para_texts)
        assert not any("不少于整体篇幅40%" in t for t in para_texts)

        # 核验第 0 节竖版 PORTRAIT、第 1 节横版 LANDSCAPE
        assert len(out_doc.sections) >= 2
        assert out_doc.sections[0].orientation == WD_ORIENT.PORTRAIT
        assert out_doc.sections[1].orientation == WD_ORIENT.LANDSCAPE

        # 核验固定值 30 磅行距与四级公文字体（一、方正黑体_GBK；（一）方正楷体_GBK；正文/方面 方正仿宋_GBK）
        p_ch2 = next(p for p in out_doc.paragraphs if "二、本月工作计划" in p.text)
        p_sub = next(p for p in out_doc.paragraphs if "（一）通信骨干网攻坚" in p.text)
        p_body = next(p for p in out_doc.paragraphs if "常态化开展无人值守机房电源巡检" in p.text)

        for target_p in (p_ch2, p_sub, p_body):
            assert target_p.paragraph_format.line_spacing_rule == WD_LINE_SPACING.EXACTLY
            assert target_p.paragraph_format.line_spacing == Pt(30)

        ch2_fonts = {_run_effective_font_name(r) for r in p_ch2.runs if r.text.strip()}
        sub_fonts = {_run_effective_font_name(r) for r in p_sub.runs if r.text.strip()}
        body_fonts = {_run_effective_font_name(r) for r in p_body.runs if r.text.strip()}
        assert "方正黑体_GBK" in ch2_fonts
        assert "方正楷体_GBK" in sub_fonts
        assert "方正仿宋_GBK" in body_fonts

        # 核验横版五列合并附表完整
        assert len(out_doc.tables) >= 1
        t0 = out_doc.tables[0]
        assert len(t0.columns) == 5
        hdr_texts = [c.text.strip() for c in t0.rows[0].cells]
        assert "工作任务" in hdr_texts[0]
        assert "牵头部门" in hdr_texts[3]
        assert "工作进展" in hdr_texts[4]
        assert any("建成新一代应急通信骨干环网双路由工程" in c.text for r in t0.rows[1:] for c in r.cells)

        # 6) 模拟业务人员线下在 Word 中修改章节正文与第 5 列「工作进展」，回传 POST /mreports/{id}/import-docx
        offline_doc = docx.Document(io.BytesIO(exported_bytes))
        for p in offline_doc.paragraphs:
            if "常态化开展无人值守机房电源巡检" in p.text:
                p.text = "线下Word修订：已完成12座核心机房双电源倒换实测。"
            elif "请各中心于25日前完成应急物资盘点" in p.text:
                p.text = "线下Word提醒：请于22日17时前报送极寒天气通信保障预案。"
        for row in offline_doc.tables[0].rows[1:]:
            if "建成新一代应急通信骨干环网双路由工程" in row.cells[2].text:
                row.cells[4].text = "线下Word回填：已完成全线24芯光缆成端测试95%"

        edited_buf = io.BytesIO()
        offline_doc.save(edited_buf)
        edited_b64 = base64.b64encode(edited_buf.getvalue()).decode("ascii")

        ver_before = client.get(f"/api/supervision/mreports/{zh_rid}", headers=zh_hdr, cookies=zh_ck).json()["version"]
        r_imp_docx = client.post(
            f"/api/supervision/mreports/{zh_rid}/import-docx",
            json={"file_name": "综合管理部线下修订版.docx", "file_data": edited_b64},
            headers=zh_hdr,
            cookies=zh_ck,
        )
        assert r_imp_docx.status_code == 200
        imp_res = r_imp_docx.json()
        assert imp_res["version"] == ver_before + 1

        zh_det_imported = client.get(f"/api/supervision/mreports/{zh_rid}", headers=zh_hdr, cookies=zh_ck).json()
        assert zh_det_imported["version"] == ver_before + 1
        assert "线下Word修订：已完成12座核心机房双电源倒换实测。" in zh_det_imported["sections"]["本月工作计划"]
        assert "线下Word提醒：请于22日17时前报送极寒天气通信保障预案。" in zh_det_imported["sections"]["工作提醒"]
        imported_col5 = [
            row["col5"]
            for tb in zh_det_imported["tables"]
            for row in (tb.get("rows") or [])
            if row.get("_code") == "G230DOCX0001"
        ]
        assert imported_col5 == ["线下Word回填：已完成全线24芯光缆成端测试95%"]

        # 7) 验证 AI 起草月报透传模板范文句式参考（style_reference_sample）
        captured_ai_prompts: list[str] = []

        def _fake_ai_draft_gw(_sys_p, usr_p, **_kw):
            captured_ai_prompts.append(f"{_sys_p}\n{usr_p}")
            return {
                "sections": {
                    "上月工作开展情况": "完成新一代应急通信骨干环网工程成端测试。",
                    "本月工作计划": "1.通信运维：一是持续推进骨干环网割接投运。",
                    "工作提醒": "无。",
                    "存在问题及建议": "无。",
                }
            }

        with (
            patch.object(ai_assist, "call_gateway_json", side_effect=_fake_ai_draft_gw),
            patch.object(llm, "call_gateway_json", side_effect=_fake_ai_draft_gw),
        ):
            r_ai_draft = client.post(
                f"/api/supervision/mreports/{zh_rid}/ai-draft",
                json={},
                headers=zh_hdr,
                cookies=zh_ck,
            )
        assert r_ai_draft.status_code == 200
        assert captured_ai_prompts and "统筹推进重点会议保障" in captured_ai_prompts[0]


def test_v31_t4_annual_decomp_wildcards_completed_date_and_briefing_export():
    """T4: 0320 年度分解表列头映射与空白分组继承、各部门/各中心通配符零硬编码展开、completed_date 与上会通报台账标绿导出。"""
    eng = _make_v31_engine()
    xlsx_bytes = _build_synthetic_0320_decomposition_xlsx()

    # 固定日期 2026-12-08（周二，所属 ISO 周为 2026-12-07 ~ 2026-12-13）
    with _patch_v31_env(eng, fixed_date=datetime.date(2026, 12, 8)):
        with eng.connect() as conn:
            ndmb_cid = conn.execute(
                text("SELECT id FROM sup_categories WHERE code = 'NDMB' LIMIT 1")
            ).scalar()
            if not ndmb_cid:
                ndmb_cid = conn.execute(text("SELECT id FROM sup_categories ORDER BY id LIMIT 1")).scalar()

        client = _make_client()
        insp_hdr, insp_ck = _browser_headers_and_cookies("yikedeng")
        exec_hdr, exec_ck = _browser_headers_and_cookies("denglingli")

        # 1) 上传并解析 0320 年度重点工作任务分解表
        r_imp = client.post(
            "/api/supervision/imports",
            data={"category_id": str(ndmb_cid)},
            files={
                "file": (
                    "2026年重点工作任务分解表0320.xlsx",
                    xlsx_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
            headers=insp_hdr,
            cookies=insp_ck,
        )
        assert r_imp.status_code == 201, r_imp.text
        imp_body = r_imp.json()
        imp_id = imp_body["id"]
        cands = imp_body["candidates"]
        assert len(cands) == 3

        # 校验 0 未识别部门错误、列头映射（任务名称->l1、分项指标->l2、工作要求/重点工作任务分解->title）与向下继承
        for idx, c in enumerate(cands, start=1):
            assert c.get("unresolved_resp_depts") in ([], None), f"第 {idx} 行存在未识别主办部门: {c}"
            assert c.get("unresolved_coop_depts") in ([], None), f"第 {idx} 行存在未识别配合部门: {c}"
            l1_val = c.get("l1_name") or c.get("l1_cat")
            assert l1_val == "全面夯实安全管理根基", f"第 {idx} 行 任务名称 向下继承失败: {c}"

        c1, c2, c3 = cands
        assert (c1.get("l2_name") or c1.get("l2_cat")) == "筑牢大电网安全意识"
        assert c1["title"] == "全面落实电网安全责任制，压实各级安全红线。"
        # "各部门、各中心" -> 全部 5 个启用部门（10, 20, 30, 40, 50），严格排除已停用部门 99
        assert set(c1["resp_dept_ids"]) == {10, 20, 30, 40, 50}
        assert 99 not in c1["resp_dept_ids"]

        assert (c2.get("l2_name") or c2.get("l2_cat")) == "筑牢大电网安全意识"
        # v2.5.0 标准 14 列口径：「工作要求」-> title，「重点工作任务分解」-> standard
        assert c2["title"] == "（2）强化机关本部安全生产规程制度学习。"
        assert c2["standard"] == "每月开展机关各部门安全生产规程制度抽查并通报。"
        # "各部门" -> 仅展开名称以「部」结尾的启用部门（10 技术发展部, 30 安全监察部, 40 综合管理部）
        assert set(c2["resp_dept_ids"]) == {10, 30, 40}

        assert (c3.get("l2_name") or c3.get("l2_cat")) == "强化数字运维中心保障"
        assert c3["title"] == "完成双中心核心生产平台灾备切换演练。" or c3["standard"] == "完成双中心核心生产平台灾备切换演练。"
        # "各中心" -> 仅展开名称以「中心」结尾的启用部门（20 通信建设运维中心, 50 数字化运营中心），配合部门 安监部 -> {30}
        assert set(c3["resp_dept_ids"]) == {20, 50}
        assert set(c3["coop_dept_ids"]) == {30}

        # 确认入库
        r_confirm = client.post(
            f"/api/supervision/imports/{imp_id}/confirm",
            json={},
            headers=insp_hdr,
            cookies=insp_ck,
        )
        assert r_confirm.status_code == 200, r_confirm.text
        created_items = r_confirm.json()["created"]
        assert len(created_items) == 3

        with eng.connect() as conn:
            raw_b64_saved = conn.execute(
                text("SELECT raw_xlsx_b64 FROM sup_imports WHERE id = :i"),
                {"i": imp_id},
            ).scalar()
            assert raw_b64_saved, "sup_imports.raw_xlsx_b64 应保存原始分解表供回填使用"
            t1_row = conn.execute(
                text("SELECT * FROM sup_tasks WHERE id = :i"),
                {"i": created_items[0]["id"]},
            ).mappings().first()
            t3_row = conn.execute(
                text("SELECT * FROM sup_tasks WHERE id = :i"),
                {"i": created_items[2]["id"]},
            ).mappings().first()
            assert t1_row["l1_name"] == "全面夯实安全管理根基"
            assert t1_row["l2_name"] == "筑牢大电网安全意识"
            assert (t1_row["progress"] or "") == ""  # "不填" 已被清洗为空
            assert "已完成双中心预案评审" in (t3_row["progress"] or "")

        # 2) 构造周月例会督办任务验证 completed_date 校验/持久化 与 GET /api/supervision/export/briefing 上会通报台账导出
        with eng.begin() as conn:
            # 任务 X：本周（2026-12-08）提交新进展 + completed_date="2026-12-08"，进度 65% -> 应标淡绿 #C6EFCE 且显示「推进中65%」
            tid_week = _seed_active_task(
                conn,
                category_code="ZYH",
                code="G230BRF00001",
                seq_no=10,
                title="完成电网调控生产区边界防火墙策略收敛",
                resp_dept_ids=[10],
                deadline="2026-12-20",
                initial_progress="前期策略盘点完成",
                progress_pct=30.0,
            )
            tasks_flow._ensure_active_task_period_reports(conn, tid_week)

            # 任务 Y：上月提交过历史进展、本周无更新 -> 不应标绿
            tid_old = _seed_active_task(
                conn,
                category_code="ZYH",
                code="G230BRF00002",
                seq_no=11,
                title="完成历史备份磁带库异地封存核查",
                resp_dept_ids=[40],
                deadline="2026-12-25",
                initial_progress="11月已完成盘点造册",
                progress_pct=50.0,
            )
            conn.execute(
                text(
                    "INSERT INTO sup_reports ("
                    " task_id, dept_id, period_kind, period_start, period_end, status,"
                    " report_status, progress_note, progress_pct, submitted_by, submitted_at, created_at"
                    ") VALUES ("
                    " :tid, 40, 'weekly', '2026-11-16', '2026-11-22', 'done',"
                    " '推进中', '11月已完成盘点造册', 50, 'zh_exec', '2026-11-18T10:00:00+08:00', '2026-11-16T09:00:00+08:00'"
                    ")"
                ),
                {"tid": tid_old},
            )

        # 非法日期格式 completed_date 必须返回 400
        r_bad_date = client.post(
            f"/api/supervision/tasks/{tid_week}/branches/10/report",
            json={
                "report_status": "推进中",
                "progress_pct": 65,
                "progress_note": "本周完成核心策略割接",
                "completed_date": "2026-13-99",
            },
            headers=exec_hdr,
            cookies=exec_ck,
        )
        assert r_bad_date.status_code == 400

        # 合法提交 completed_date="2026-12-08" + 进度 65%
        r_rep_ok = client.post(
            f"/api/supervision/tasks/{tid_week}/branches/10/report",
            json={
                "report_status": "推进中",
                "progress_pct": 65,
                "progress_note": "本周已完成核心防火墙高危端口收敛与压测",
                "completed_date": "2026-12-08",
                "offline_reported": True,
            },
            headers=exec_hdr,
            cookies=exec_ck,
        )
        assert r_rep_ok.status_code == 200, r_rep_ok.text

        det_week = client.get(
            f"/api/supervision/tasks/{tid_week}",
            headers=insp_hdr,
            cookies=insp_ck,
        ).json()
        line_10 = next(ln for ln in det_week["lines"] if ln["dept_id"] == 10)
        assert line_10.get("completed_date") == "2026-12-08"

        # 校验执行人视角 my_actions (withdraw_report -> withdraw -> report) 无损透传 prefill_completed_date
        det_exec_flow = client.get(
            f"/api/supervision/tasks/{tid_week}",
            headers=exec_hdr,
        ).json()
        wd_act = next(a for a in det_exec_flow["my_actions"] if a["kind"] == "withdraw_report")
        assert wd_act.get("prefill_completed_date") == "2026-12-08"
        assert wd_act.get("completed_date") == "2026-12-08"

        # 导出上会通报台账 Excel（仅筛选这两项周月例会任务，验证表头、总体情况导语、推进中65%、实际完成时间与 #C6EFCE 标绿）
        r_brief = client.get(
            f"/api/supervision/export/briefing?ids={tid_week},{tid_old}",
            headers=insp_hdr,
            cookies=insp_ck,
        )
        assert r_brief.status_code == 200
        wb_b = openpyxl.load_workbook(io.BytesIO(r_brief.content))
        ws_b = wb_b.active

        row2_summary = str(ws_b["A2"].value or "")
        assert row2_summary.startswith("总体情况："), f"Row 2 缺少总体情况导语: {row2_summary}"
        assert "推进中" in row2_summary
        assert "本周更新进度1项" in row2_summary or "本周更新进度" in row2_summary

        row3_headers = [str(ws_b.cell(3, c).value or "").strip() for c in range(1, ws_b.max_column + 1)]
        assert "实际完成时间" in row3_headers
        assert "完成状态" in row3_headers
        assert "完成情况" in row3_headers

        col_title = row3_headers.index("任务内容") + 1
        col_cdate = row3_headers.index("实际完成时间") + 1
        col_status = row3_headers.index("完成状态") + 1
        col_prog = row3_headers.index("完成情况") + 1

        found_updated_row = None
        found_old_row = None
        for r_idx in range(4, ws_b.max_row + 1):
            t_val = str(ws_b.cell(r_idx, col_title).value or "")
            if "边界防火墙策略收敛" in t_val:
                found_updated_row = r_idx
            elif "历史备份磁带库异地封存核查" in t_val:
                found_old_row = r_idx

        assert found_updated_row is not None, "通报台账未找到本周更新任务行"
        assert found_old_row is not None, "通报台账未找到未更新对照任务行"

        assert str(ws_b.cell(found_updated_row, col_cdate).value or "") == "2026-12-08"
        assert str(ws_b.cell(found_updated_row, col_status).value or "") == "推进中65%"
        assert "高危端口收敛与压测" in str(ws_b.cell(found_updated_row, col_prog).value or "")

        upd_fill_rgb = str(ws_b.cell(found_updated_row, col_title).fill.fgColor.rgb or "").upper()
        old_fill_rgb = str(ws_b.cell(found_old_row, col_title).fill.fgColor.rgb or "").upper()
        assert upd_fill_rgb.endswith("C6EFCE"), f"本周更新行应填充淡绿 #C6EFCE，实际: {upd_fill_rgb}"
        assert not old_fill_rgb.endswith("C6EFCE"), f"历史未更新行不应标绿，实际: {old_fill_rgb}"


def test_v31_t5_alembic_0031_source_backfill_frontend_schema_parity_and_isolation():
    """T5 (Phase 2 扩展契约):
    (a) Alembic 0031 upgrade -> downgrade -> upgrade 往返幂等 + 0320 源分解表「源分解表回填」Sheet 原位回写；
    (b) 前后端 JSON Schema 精确对齐（MReportMergeDrawer / MReportSnapshotDrawer / TemplateSection / MReportEditor / briefing）；
    (c) 领导「本人下达 ∪ 本人牵头」可见域在 /export/briefing 严格隔离 + 全部新增写/专责接口 403 护栏矩阵。
    """
    # (a.1) Alembic 0031 upgrade -> downgrade -> upgrade 往返校验
    mig_eng = create_engine("sqlite:///:memory:")
    with mig_eng.begin() as conn:
        conn.connection.executescript(
            """
            CREATE TABLE sup_mreport_templates (id INTEGER PRIMARY KEY, name TEXT, config TEXT);
            CREATE TABLE sup_mreport_issues (id INTEGER PRIMARY KEY, period_type TEXT, month TEXT);
            CREATE TABLE sup_task_depts (id INTEGER PRIMARY KEY, task_id INTEGER, dept_id INTEGER);
            CREATE TABLE sup_reports (id INTEGER PRIMARY KEY, task_id INTEGER, dept_id INTEGER);
            CREATE TABLE sup_imports (id INTEGER PRIMARY KEY, category_id INTEGER, filename TEXT);
            """
        )
        mig_mod = _run_0031_upgrade(conn)
        assert sa.inspect(conn).has_table("sup_mreport_snapshots")
        idx_names = {ix["name"] for ix in sa.inspect(conn).get_indexes("sup_mreport_snapshots")}
        assert "ix_sup_mreport_snapshots_issue_id" in idx_names

        ctx_down = MigrationContext.configure(conn)
        with Operations.context(ctx_down):
            mig_mod.downgrade()
        assert not sa.inspect(conn).has_table("sup_mreport_snapshots")
        assert "docx_data" not in {c["name"] for c in sa.inspect(conn).get_columns("sup_mreport_templates")}
        assert "merged_stale" not in {c["name"] for c in sa.inspect(conn).get_columns("sup_mreport_issues")}
        assert "completed_date" not in {c["name"] for c in sa.inspect(conn).get_columns("sup_task_depts")}
        assert "raw_xlsx_b64" not in {c["name"] for c in sa.inspect(conn).get_columns("sup_imports")}

        # 再次 upgrade 验证完全可重入
        _run_0031_upgrade(conn)
        assert sa.inspect(conn).has_table("sup_mreport_snapshots")
        assert "docx_data" in {c["name"] for c in sa.inspect(conn).get_columns("sup_mreport_templates")}

    # (a.2) + (b) + (c) 完整联调环境
    eng = _make_v31_engine()
    xlsx_bytes = _build_synthetic_0320_decomposition_xlsx()
    tpl_bytes = _build_synthetic_mother_template_docx()
    tpl_b64 = base64.b64encode(tpl_bytes).decode("ascii")

    with _patch_v31_env(eng, fixed_date=datetime.date(2026, 12, 8)):
        with eng.connect() as conn:
            ndmb_cid = conn.execute(
                text("SELECT id FROM sup_categories WHERE code = 'NDMB' LIMIT 1")
            ).scalar()

        client = _make_client()
        insp_hdr, _ = _browser_headers_and_cookies("yikedeng")
        jf_hdr, _ = _browser_headers_and_cookies("zhangxing")
        zh_hdr, _ = _browser_headers_and_cookies("zh_head")
        exec_hdr, _ = _browser_headers_and_cookies("denglingli")
        ldr_dai_hdr, _ = _browser_headers_and_cookies("daicheng")

        # 1) 导入并确认 0320 分解表，激活任务后通过 2026-12 月报合并导出「源分解表回填」页签
        r_imp = client.post(
            "/api/supervision/imports",
            data={"category_id": str(ndmb_cid)},
            files={
                "file": (
                    "0320年度分解表.xlsx",
                    xlsx_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
            headers=insp_hdr,
        )
        assert r_imp.status_code == 201
        imp_id = r_imp.json()["id"]
        r_conf = client.post(f"/api/supervision/imports/{imp_id}/confirm", json={}, headers=insp_hdr)
        assert r_conf.status_code == 200
        created_tasks = r_conf.json()["created"]
        row5_tid = created_tasks[1]["id"]  # Row 5: "每月开展机关各部门安全生产规程制度抽查并通报。" ("各部门" -> 10, 30, 40)

        with eng.begin() as conn:
            zyh_cid_for_dup = conn.execute(text("SELECT id FROM sup_categories WHERE code = 'ZYH' LIMIT 1")).scalar()
            conn.execute(
                text("UPDATE sup_tasks SET stage = 'active', status = '推进中', assign_date = '2026-12-01' WHERE id = :t"),
                {"t": row5_tid},
            )
            conn.execute(
                text("UPDATE sup_task_depts SET line_status = 'active' WHERE task_id = :t"),
                {"t": row5_tid},
            )

        # 同时导入第二份周月会台账 Excel（其数据行 _source_row=4 恰好对应 0320 原表第 4 行纵向合并表头 MergedCell G3:G4！）
        wb_other = Workbook()
        ws_o = wb_other.active
        for ci, h in enumerate(["序号", "交办时间", "任务内容", "牵头领导", "责任部门（中心）", "完成时限", "完成情况", "完成状态"], start=1):
            ws_o.cell(3, ci, h)
        ws_o.cell(4, 1, "1")
        ws_o.cell(4, 2, "2026-12-03")
        ws_o.cell(4, 3, "跨导入批次_source_row=4防撞车例会任务")
        ws_o.cell(4, 4, "田鹏")
        ws_o.cell(4, 5, "综合部")
        ws_o.cell(4, 6, "2026-12-20")
        ws_o.cell(4, 7, "例会初始进展")
        ws_o.cell(4, 8, "推进中50%")
        buf_o = io.BytesIO()
        wb_other.save(buf_o)
        r_imp2 = client.post(
            "/api/supervision/imports",
            data={"category_id": str(zyh_cid_for_dup)},
            files={"file": ("0720周月例会督办.xlsx", buf_o.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=insp_hdr,
        )
        assert r_imp2.status_code == 201
        assert client.post(f"/api/supervision/imports/{r_imp2.json()['id']}/confirm", json={}, headers=insp_hdr).status_code == 200

        # (b.1) parse-docx Schema 与前端 TemplateSection.jsx applyParsedDocxResult 对齐校验（sections 必须为纯字符串数组）
        r_parse = client.post(
            "/api/supervision/mreport/templates/parse-docx",
            json={"file_name": "template.docx", "file_data": tpl_b64, "use_llm": False},
            headers=insp_hdr,
        )
        assert r_parse.status_code == 200
        parse_json = r_parse.json()
        assert {"ok", "file_name", "sections", "markers", "section_bodies", "has_task_table"}.issubset(parse_json.keys())
        assert isinstance(parse_json["sections"], list) and len(parse_json["sections"]) == 4
        assert all(isinstance(s, str) and "[object" not in s for s in parse_json["sections"])

        # 拉取 2026-12 月报，让技术发展部(10)与综合管理部(40)填写并提交 row5_tid 的进展
        mr_list = client.get(
            "/api/supervision/mreports?period_type=monthly&period=2026-12",
            headers=insp_hdr,
        ).json()["items"]
        jf_rid = next(x["id"] for x in mr_list if x["dept_id"] == 10)
        zh_rid = next(x["id"] for x in mr_list if x["dept_id"] == 40)

        for rid, hdr, note_txt in (
            (jf_rid, jf_hdr, "已完成技术口规程抽查100%"),
            (zh_rid, zh_hdr, "已汇总通报机关各部门抽查结果"),
        ):
            det = client.get(f"/api/supervision/mreports/{rid}", headers=hdr).json()
            tbs = det["tables"]
            for tb in tbs:
                for row in tb.get("rows") or []:
                    if row.get("task_id") == row5_tid:
                        row["col5"] = note_txt
                        row["工作进展"] = note_txt
            secs = dict(det["sections"])
            secs["本月工作计划"] = "持续强化安全规程常态化抽查。"
            assert (
                client.put(
                    f"/api/supervision/mreports/{rid}",
                    json={"sections": secs, "tables": tbs, "base_version": det["version"]},
                    headers=hdr,
                ).status_code
                == 200
            )

        # (b.2) 验证 import-docx 精确返回 MReportEditor.jsx 消费的统计与版本字段
        exp_zh = client.get(f"/api/supervision/mreports/{zh_rid}/export", headers=zh_hdr)
        assert exp_zh.status_code == 200
        imp_zh_res = client.post(
            f"/api/supervision/mreports/{zh_rid}/import-docx",
            json={
                "file_name": "综合管理部回传.docx",
                "file_data": base64.b64encode(exp_zh.content).decode("ascii"),
            },
            headers=zh_hdr,
        )
        assert imp_zh_res.status_code == 200
        imp_zh_json = imp_zh_res.json()
        assert {
            "ok",
            "version",
            "sections",
            "tables",
            "matched_sections_count",
            "matched_rows_count",
            "filled_sections_count",
            "total_sections_count",
            "filled_progress_count",
            "total_progress_count",
        }.issubset(imp_zh_json.keys())
        assert imp_zh_json["matched_sections_count"] >= 2
        assert imp_zh_json["matched_rows_count"] >= 1

        # 提交两部门报告
        assert client.post(f"/api/supervision/mreports/{jf_rid}/submit", json={"action": "submit"}, headers=jf_hdr).status_code == 200
        assert client.post(f"/api/supervision/mreports/{zh_rid}/submit", json={"action": "submit"}, headers=zh_hdr).status_code == 200

        # (b.3) 验证 merge-preview 精确返回 MReportMergeDrawer.jsx 消费的统计与列表键
        prev_res = client.get(
            "/api/supervision/mreport/merge-preview?period_type=monthly&period=2026-12",
            headers=insp_hdr,
        )
        assert prev_res.status_code == 200
        prev_json = prev_res.json()
        assert {
            "annual_rows",
            "meeting_rows",
            "empty_items",
            "departments",
            "department_stats",
            "stats",
            "summary",
            "merged_dept_count",
            "submitted_dept_count",
            "pending_dept_count",
            "rejected_dept_count",
            "writable_task_count",
            "empty_task_count",
            "merged_at",
            "merged_by",
            "merged_stale",
            "merged_stale_reason",
        }.issubset(prev_json.keys())
        ann_r5 = next(r for r in prev_json["annual_rows"] if r["task_id"] == row5_tid)
        assert {
            "task_id",
            "code",
            "display_code",
            "l1_name",
            "l2_name",
            "title",
            "resp_dept_label",
            "merged_progress",
        }.issubset(ann_r5.keys())
        assert ann_r5["merged_progress"] == "【技发部】已完成技术口规程抽查100%\n【综合部】已汇总通报机关各部门抽查结果"

        # 执行合并并校验返回 Schema + 快照列表 Schema（含 created_by_name 实名）
        m_res = client.post(
            "/api/supervision/mreport/merge",
            json={"period_type": "monthly", "period": "2026-12", "sync_to_ledger": True},
            headers=insp_hdr,
        )
        assert m_res.status_code == 200
        m_json = m_res.json()
        assert {
            "ok",
            "merged_report_count",
            "merged_dept_count",
            "synced_task_count",
            "snapshot_id",
            "merged_stale",
            "preview",
        }.issubset(m_json.keys())

        # 已合并（merged）状态严禁通过直接调用 /submit 静默降级回 submitted（必须返回 409）
        r_resub_merged = client.post(
            f"/api/supervision/mreports/{zh_rid}/submit",
            json={"action": "submit"},
            headers=zh_hdr,
        )
        assert r_resub_merged.status_code == 409

        snaps_json = client.get(
            "/api/supervision/mreport/snapshots?period_type=monthly&period=2026-12",
            headers=insp_hdr,
        ).json()
        assert isinstance(snaps_json.get("snapshots"), list) and len(snaps_json["snapshots"]) >= 3
        merge_snap_item = next(s for s in snaps_json["snapshots"] if s["snapshot_type"] == "merge")
        assert {
            "id",
            "issue_id",
            "snapshot_type",
            "summary",
            "created_by",
            "created_by_name",
            "created_at",
        }.issubset(merge_snap_item.keys())
        assert merge_snap_item["created_by_name"] == "易剋燈"

        # 导出合并总表 Excel -> 校验包含 4 个 Sheet（含「源分解表回填」），不因跨批次 _source_row=4 命中 G3:G4 MergedCell 崩溃，且原表第 6 行第 7 列（执行情况）已精准回填
        r_merged_xl = client.get(
            "/api/supervision/mreport/export-merged-xlsx?period_type=monthly&period=2026-12",
            headers=insp_hdr,
        )
        assert r_merged_xl.status_code == 200
        wb_m = openpyxl.load_workbook(io.BytesIO(r_merged_xl.content))
        assert {"年度重点工作合并总表", "例会及临时工作汇总表", "各部门报送状态", "源分解表回填"}.issubset(
            set(wb_m.sheetnames)
        )
        ws_backfill = wb_m["源分解表回填"]
        assert ws_backfill.cell(3, 7).value == "执行情况"
        assert ws_backfill.cell(6, 7).value == "【技发部】已完成技术口规程抽查100%\n【综合部】已汇总通报机关各部门抽查结果"

        # (c.1) 领导可见域隔离：戴诚（daicheng）在 /api/supervision/export/briefing 仅能导出「本人下达 ∪ 本人牵头」事项
        with eng.begin() as conn:
            zyh_cid = conn.execute(text("SELECT id FROM sup_categories WHERE code = 'ZYH' LIMIT 1")).scalar()
            # L1: 戴诚本人下达（承办部门为田鹏分管的综合管理部=40） -> 戴诚可见
            tid_l1 = int(
                conn.execute(
                    text(
                        "INSERT INTO sup_tasks ("
                        " category_id, seq, seq_no, code, assign_date, title, dept_id,"
                        " issue_leader, issue_leaders, status, stage, included, created_by"
                        ") VALUES (:cid, 51, 51, 'GLDRVIS00051', '2026-12-02', '戴诚本人下达的综合行政督办项', 40,"
                        " 'daicheng', '[\"daicheng\"]', '推进中', 'active', 1, 'yikedeng') RETURNING id"
                    ),
                    {"cid": zyh_cid},
                ).scalar()
            )
            conn.execute(
                text(
                    "INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, lead_leader, lead_leaders, executor, status, line_status)"
                    " VALUES (:t, 40, 'resp', 'zh_head', 'tianpeng', '[\"tianpeng\"]', 'zh_exec', 'active', 'active')"
                ),
                {"t": tid_l1},
            )
            # L2: 张津铭下达、戴诚牵头分管（技术发展部=10，lead_leaders=["daicheng"]） -> 戴诚可见
            tid_l2 = _seed_active_task(
                conn,
                category_code="ZYH",
                code="GLDRVIS00052",
                seq_no=52,
                title="戴诚本人牵头分管的技发攻坚项",
                resp_dept_ids=[10],
            )
            # L3: 张津铭下达、谢禄江牵头分管（通信建设运维中心=20，lead_leaders=["xielujiang"]） -> 戴诚严格不可见
            tid_l3 = _seed_active_task(
                conn,
                category_code="ZYH",
                code="GLDRVIS00053",
                seq_no=53,
                title="谢禄江牵头且与戴诚无关的通信保密项",
                resp_dept_ids=[20],
            )

        # 戴诚即使显式传入 ?ids=L1,L2,L3 试探越权导出，返回表内也绝不能包含 L3
        r_ldr_brief = client.get(
            f"/api/supervision/export/briefing?ids={tid_l1},{tid_l2},{tid_l3}",
            headers=ldr_dai_hdr,
        )
        assert r_ldr_brief.status_code == 200
        assert "filename*=UTF-8''" in (r_ldr_brief.headers.get("content-disposition") or "")
        wb_ldr = openpyxl.load_workbook(io.BytesIO(r_ldr_brief.content))
        ws_ldr = wb_ldr.active
        ldr_headers = [str(ws_ldr.cell(3, c).value or "").strip() for c in range(1, ws_ldr.max_column + 1)]
        assert ldr_headers == [
            "序号",
            "交办时间",
            "任务内容",
            "牵头领导",
            "责任部门（中心）",
            "完成时限",
            "实际完成时间",
            "完成情况",
            "完成状态",
            "最新要求",
        ]
        ldr_titles = [str(ws_ldr.cell(r, 3).value or "") for r in range(4, ws_ldr.max_row + 1)]
        assert any("戴诚本人下达的综合行政督办项" in t for t in ldr_titles)
        assert any("戴诚本人牵头分管的技发攻坚项" in t for t in ldr_titles)
        assert not any("谢禄江牵头且与戴诚无关的通信保密项" in t for t in ldr_titles)

        # 对照：督办专责导出相同 ids 可见全部 3 项
        r_insp_brief = client.get(
            f"/api/supervision/export/briefing?ids={tid_l1},{tid_l2},{tid_l3}",
            headers=insp_hdr,
        )
        ws_insp = openpyxl.load_workbook(io.BytesIO(r_insp_brief.content)).active
        insp_titles = [str(ws_insp.cell(r, 3).value or "") for r in range(4, ws_insp.max_row + 1)]
        assert any("谢禄江牵头且与戴诚无关的通信保密项" in t for t in insp_titles)

        # (c.2) 全量新增 2.3.0 写端点与专责端点的非浏览器 / 跨站 Origin / 越权角色 403 护栏矩阵
        inst_headers = {"Authorization": "token inst-tok-yikedeng"}
        evil_origin_hdr, _ = _browser_headers_and_cookies("yikedeng", origin_override="https://evil.invalid")
        snap_id = merge_snap_item["id"]

        write_calls = [
            ("POST", "/api/supervision/mreport/templates/parse-docx", {"file_name": "t.docx", "file_data": tpl_b64}),
            ("POST", "/api/supervision/mreport/merge", {"period_type": "monthly", "period": "2026-12"}),
            ("POST", f"/api/supervision/mreport/snapshots/{snap_id}/rollback", {}),
            ("POST", f"/api/supervision/mreports/{zh_rid}/import-docx", {"file_name": "a.docx", "file_data": tpl_b64}),
        ]
        for method, path, payload in write_calls:
            # 1) 实例通道 Token（非浏览器会话）一律 403
            r_inst = client.request(method, path, json=payload, headers=inst_headers)
            assert r_inst.status_code == 403, f"实例通道写操作未拦截 {path}: {r_inst.status_code}"
            # 2) 跨站伪造 Origin 一律 403
            r_csrf = client.request(method, path, json=payload, headers=evil_origin_hdr)
            assert r_csrf.status_code == 403, f"跨站 Origin 写操作未拦截 {path}: {r_csrf.status_code}"
            # 3) 普通执行人（技术发展部 denglingli，无专责权且非综合管理部成员）一律 403
            r_unauth = client.request(method, path, json=payload, headers=exec_hdr)
            assert r_unauth.status_code == 403, f"非授权角色写操作未拦截 {path}: {r_unauth.status_code}"

        inspector_read_paths = [
            "/api/supervision/mreport/merge-preview?period_type=monthly&period=2026-12",
            "/api/supervision/mreport/export-merged-xlsx?period_type=monthly&period=2026-12",
            "/api/supervision/mreport/export-all-words?period_type=monthly&period=2026-12",
            "/api/supervision/mreport/snapshots?period_type=monthly&period=2026-12",
            f"/api/supervision/mreport/snapshots/{snap_id}/download",
        ]
        for r_path in inspector_read_paths:
            r_ro_unauth = client.get(r_path, headers=exec_hdr)
            assert r_ro_unauth.status_code == 403, f"专责只读接口未拦截普通执行人 {r_path}: {r_ro_unauth.status_code}"


def test_v31_t6_zero_native_controls_qingheng_composites_and_motion_css():
    """T6: 全仓 plugin/dsh-web-supervision/src 零原生浏览器控件与 window.confirm/alert/prompt 硬门禁，以及青衡复合组件与动效 CSS 契约校验。"""
    src_root = REPO_ROOT / "plugin" / "dsh-web-supervision" / "src"
    assert src_root.is_dir(), f"未找到前端源码目录: {src_root}"

    source_files = sorted(
        p for p in src_root.rglob("*") if p.is_file() and p.suffix in (".js", ".jsx", ".css")
    )
    assert len(source_files) >= 60, f"前端源码文件数异常: {len(source_files)}"

    forbidden_patterns: list[tuple[str, re.Pattern[str]]] = [
        ("<select", re.compile(r"<\s*select\b", re.IGNORECASE)),
        ("<datalist", re.compile(r"<\s*datalist\b", re.IGNORECASE)),
        ("<option", re.compile(r"<\s*option\b", re.IGNORECASE)),
        (
            "<input type=checkbox|radio|file|number|date|month|week>",
            re.compile(
                r"<\s*input\b[^>]*\btype\s*=\s*['\"](?:checkbox|radio|file|number|date|month|week)['\"]",
                re.IGNORECASE | re.DOTALL,
            ),
        ),
        ("window.confirm/alert/prompt", re.compile(r"\bwindow\.(?:confirm|alert|prompt)\b")),
    ]

    violations: list[str] = []
    for fpath in source_files:
        rel = fpath.relative_to(src_root).as_posix()
        content = fpath.read_text(encoding="utf-8")
        # 剥离单行与多行注释后再匹配，避免代码顶部设计说明注释误触发标签扫描
        stripped = re.sub(r"/\*.*?\*/", "", content, flags=re.DOTALL)
        stripped = re.sub(r"(?m)^\s*//.*$", "", stripped)
        for label, pat in forbidden_patterns:
            m = pat.search(stripped)
            if m:
                line_no = stripped[: m.start()].count("\n") + 1
                violations.append(f"{rel}:{line_no} 命中禁用原生控件/弹窗 {label}: {m.group(0)!r}")

    assert not violations, "发现残留原生 HTML 控件或浏览器弹窗:\n" + "\n".join(violations)

    shim_src = (src_root / "shared" / "ui-shim.jsx").read_text(encoding="utf-8")
    for exported_comp in ("CheckControl", "SuggestInput", "NumberStepper", "CollapseBox"):
        assert re.search(
            rf"\bexport\s+function\s+{exported_comp}\b", shim_src
        ), f"shared/ui-shim.jsx 未导出 {exported_comp}"

    sup_css = (src_root / "sup.css").read_text(encoding="utf-8")
    for required_token in (
        "--sup-ease-out",
        "--sup-ease-spring",
        "@keyframes sup-view-in",
        "@keyframes sup-stagger-in",
        ".sup-collapse",
        ".sup-check-ctrl",
        ".sup-suggest",
        ".sup-num-stepper",
        "@media (prefers-reduced-motion: reduce)",
    ):
        assert required_token in sup_css, f"sup.css 缺少动效/组件样式契约: {required_token}"


if __name__ == "__main__":
    pytest.main([__file__, "-q"])
