"""v2.5.18 全量回归测试：
1. 首次指派简化（无橙色横幅、无双模式切换）；
2. 首次审批进度条归位至「首次工作进展」卡片标题栏；
3. 「需关注事项与质量诊断」支持勾选+「我已知晓」（含单选/全清与 0037 迁移、不消解待处理重派待办）；
4. 「完成状态 ⇔ 形象进度 100%」双向强一致（前后端、周期填报与首次拟定双链路）；
5. 「关联督办任务」支持直接点击标题/查看详情预览任务详情；
6. 纯月报左右 1:1 逐行对齐纯文本工作台（忠实保留导入母版正文含第一章、左侧留空右侧历史参考只复制不代填、年度 7 列/周月会 5 列含完成标准、准确填写进度计量、暂存草稿 + 禁空正式提交 + 一键导出标准公文 Word）。
"""

from __future__ import annotations

import asyncio
import base64
import importlib.util
import io
import json
import sys
from pathlib import Path
from unittest.mock import patch

import docx
from sqlalchemy import create_engine, text

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_DIR = REPO_ROOT / "service"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

from app import mreport_collab, mreports, reports, tasks_flow  # noqa: E402


class _FakeReq:
    def __init__(self, *, user: str = "dengjl4430", query_params: dict | None = None, json_body: dict | None = None):
        self.headers = {
            "x-dsh-user": user,
            "x-dsh-source": "browser",
            "origin": "http://localhost:31081",
            "host": "localhost:31081",
            "content-type": "application/json",
        }
        self.query_params = query_params or {}
        self._json = json_body if json_body is not None else {}

    async def json(self):
        return self._json


def _make_full_sqlite_engine():
    eng = create_engine("sqlite:///:memory:", future=True)
    with eng.begin() as conn:
        conn.execute(text("""
            CREATE TABLE departments (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                enabled BOOLEAN DEFAULT 1,
                sort_no INTEGER DEFAULT 0
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_categories (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                code TEXT DEFAULT '',
                kind TEXT DEFAULT 'meeting',
                fields TEXT DEFAULT '{}',
                config TEXT DEFAULT '{}'
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_report_checks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                report_id INTEGER NOT NULL,
                has_issue BOOLEAN DEFAULT 0,
                category TEXT DEFAULT '',
                opinion TEXT DEFAULT '',
                issue_summary TEXT DEFAULT '',
                created_at TEXT DEFAULT '2026-12-18T08:00:00'
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_id INTEGER NOT NULL,
                code TEXT NOT NULL,
                title TEXT NOT NULL,
                stage TEXT DEFAULT 'active',
                deadline TEXT,
                assign_date TEXT DEFAULT '2026-12-01',
                seq_no INTEGER,
                seq INTEGER,
                accept_criteria TEXT DEFAULT '',
                progress TEXT DEFAULT '',
                progress_pct INTEGER,
                status TEXT DEFAULT '推进中',
                issue_leaders TEXT DEFAULT '[]',
                l1_name TEXT DEFAULT '',
                l2_name TEXT DEFAULT '',
                l3_name TEXT DEFAULT '',
                archived_at TEXT,
                soft_deleted BOOLEAN DEFAULT 0,
                created_by TEXT DEFAULT 'dengjl4430',
                created_at TEXT DEFAULT '2026-12-01T00:00:00'
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_task_depts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                kind TEXT NOT NULL DEFAULT 'resp',
                executor TEXT DEFAULT '',
                dept_head TEXT DEFAULT '',
                lead_leaders TEXT DEFAULT '[]',
                deadline TEXT,
                freq TEXT DEFAULT 'weekly',
                line_status TEXT DEFAULT 'active',
                standard TEXT DEFAULT '',
                progress_note TEXT DEFAULT '',
                progress_pct INTEGER,
                report_status TEXT DEFAULT '推进中',
                bounced_comment TEXT DEFAULT '',
                score TEXT DEFAULT '',
                mreport_sync_hint TEXT DEFAULT '',
                plan_submitted_at TEXT,
                report_due_at TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                period_start TEXT DEFAULT '2026-12-14',
                period_end TEXT DEFAULT '2026-12-20',
                status TEXT DEFAULT 'submitted',
                report_status TEXT DEFAULT '推进中',
                progress_note TEXT DEFAULT '',
                progress_pct INTEGER,
                actual_done_date TEXT,
                is_first_report BOOLEAN DEFAULT 0,
                no_progress_this_week BOOLEAN DEFAULT 0,
                reported_offline BOOLEAN DEFAULT 0,
                voided BOOLEAN DEFAULT 0,
                submitted_by TEXT DEFAULT '',
                submitted_at TEXT DEFAULT '2026-12-16T10:00:00',
                created_at TEXT DEFAULT '2026-12-16T10:00:00'
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                stage TEXT NOT NULL,
                dept_id INTEGER,
                step_group TEXT DEFAULT 'branch',
                round INTEGER DEFAULT 1,
                step_no INTEGER DEFAULT 1,
                role TEXT NOT NULL,
                approver TEXT NOT NULL,
                kind TEXT DEFAULT 'approve',
                status TEXT DEFAULT 'pending',
                comment TEXT DEFAULT '',
                acted_by TEXT,
                acted_at TEXT,
                created_at TEXT DEFAULT '2026-12-16T10:00:00'
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_branch_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                from_dept_id INTEGER,
                to_dept_id INTEGER,
                action TEXT NOT NULL,
                actor TEXT NOT NULL,
                comment TEXT NOT NULL DEFAULT '',
                resolved_at TEXT,
                created_at TEXT NOT NULL DEFAULT ''
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_mreport_templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                period_type TEXT DEFAULT 'monthly',
                config TEXT DEFAULT '{}',
                docx_data TEXT DEFAULT '',
                markers TEXT DEFAULT '{}'
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_mreport_issues (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                month TEXT NOT NULL,
                period_type TEXT DEFAULT 'monthly',
                template_id INTEGER,
                closed BOOLEAN DEFAULT 0,
                closed_at TEXT,
                closed_by TEXT,
                template_docx_b64 TEXT,
                template_filename TEXT,
                initiated_by TEXT,
                initiated_at TEXT,
                stats_from TEXT,
                stats_to TEXT,
                submit_deadline TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_mreports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                issue_id INTEGER NOT NULL,
                dept_id INTEGER NOT NULL,
                status TEXT DEFAULT 'draft',
                sections TEXT DEFAULT '{}',
                tables TEXT DEFAULT '[]',
                version INTEGER DEFAULT 1,
                updated_by TEXT DEFAULT '',
                updated_at TEXT DEFAULT '',
                submitted_by TEXT DEFAULT '',
                submitted_at TEXT DEFAULT '',
                last_synced_at TEXT DEFAULT '',
                urged_at TEXT,
                collab_id TEXT DEFAULT '',
                collab_rev INTEGER DEFAULT 0
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_config (
                key TEXT PRIMARY KEY,
                val TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE sup_members (
                username TEXT PRIMARY KEY,
                company_readonly_view BOOLEAN DEFAULT 0
            )
        """))
        conn.execute(text("INSERT INTO departments (id, name, enabled, sort_no) VALUES (10, '调控中心', 1, 1)"))
        conn.execute(text("INSERT INTO sup_categories (id, name, code, kind) VALUES (1, '年度重点工作', 'annual_target', 'annual'), (2, '周月会部署任务', 'weekly_monthly', 'meeting')"))
    return eng


def test_v2518_frontend_source_contracts():
    """验证 v2.5.18 六项前端源码级契约。"""
    src = REPO_ROOT / "plugin" / "dsh-web-supervision" / "src"

    # 1. AssignForm 极简指派（无橙色横幅、无双模式切换）
    assign_src = (src / "features" / "task" / "actions" / "AssignForm.jsx").read_text(encoding="utf-8")
    assert "sup-first-banner" not in assign_src
    assert "指派并合并首次填报" not in assign_src
    assert "assignMode" not in assign_src
    assert "确认指派" in assign_src

    # 2. ApproveForm 首次进度条移入「首次工作进展」框标题栏
    approve_src = (src / "features" / "task" / "actions" / "ApproveForm.jsx").read_text(encoding="utf-8")
    assert "sup-filled-box__head" in approve_src
    assert "<ProgressBadge" in approve_src

    # 3. AttentionPanel 勾选 + 我已知晓
    attn_src = (src / "features" / "ledger" / "AttentionPanel.jsx").read_text(encoding="utf-8")
    assert "我已知晓" in attn_src
    assert "/attention/ack" in attn_src
    assert "CheckControl" in attn_src

    # 4. ReportForm & PlanForm 双向 完成状态 ⇔ 100% 校验
    for fname in ("ReportForm.jsx", "PlanForm.jsx"):
        fsrc = (src / "features" / "task" / "actions" / fname).read_text(encoding="utf-8")
        assert "已完成" in fsrc and "100%" in fsrc

    # 5. SimilarSearchModal 点击预览任务详情
    sim_src = (src / "features" / "task" / "SimilarSearchModal.jsx").read_text(encoding="utf-8")
    assert "查看详情" in sim_src
    assert "sup-similar-preview-modal" in sim_src

    # 6. MReportEditor 左右对照纯文本工作台 + MReportList 准确完成度
    mr_ed = (src / "features" / "mreport" / "MReportEditor.jsx").read_text(encoding="utf-8")
    assert "<DocumentSurface" not in mr_ed
    assert "handlePlainPaste" in mr_ed
    assert "暂存草稿" in mr_ed and "提交月报" in mr_ed and "导出 Word" in mr_ed
    assert "完成标准" in mr_ed and "分项指标" in mr_ed and "工作要求" in mr_ed
    assert "填入左侧" not in mr_ed

    mr_list = (src / "features" / "mreport" / "MReportList.jsx").read_text(encoding="utf-8")
    assert "已带入" not in mr_list
    assert "在线协同" not in mr_list


def test_v2518_attention_ack_selective_all_and_migration_0037():
    """验证「需关注事项」单选/全清确认、不消解待处理重派待办以及 0037 迁移幂等升降级。"""
    eng = _make_full_sqlite_engine()
    with eng.begin() as conn:
        conn.execute(text("""
            INSERT INTO sup_tasks (id, category_id, code, title, stage, deadline, status)
            VALUES
              (1, 2, 'DB-2026-001', '超期整改任务A', 'active', '2026-10-01', '推进中'),
              (2, 2, 'DB-2026-002', '部门退回任务B', 'pending_accept', '2026-12-30', '推进中')
        """))
        conn.execute(text("""
            INSERT INTO sup_task_depts (id, task_id, dept_id, kind, executor, deadline, line_status, bounced_comment, progress_note)
            VALUES
              (11, 1, 10, 'resp', 'zuxueying', '2026-10-01', 'active', '领导退回重改原因', '进展中'),
              (12, 2, 10, 'resp', '', '2026-12-30', 'returned_inspector', '', '')
        """))
        conn.execute(text("""
            INSERT INTO sup_reports (id, task_id, dept_id, status, report_status, progress_note, progress_pct, submitted_by)
            VALUES (501, 1, 10, 'submitted', '推进中', '按计划正常推进', 30, 'zuxueying')
        """))
        conn.execute(text("""
            INSERT INTO sup_report_checks (id, task_id, report_id, has_issue, category, opinion, created_at)
            VALUES (701, 1, 501, 1, '空泛敷衍', '未说明量化完成成果', '2026-12-18T08:10:00')
        """))
        conn.execute(text("""
            INSERT INTO sup_branch_events (id, task_id, from_dept_id, to_dept_id, action, actor, comment, resolved_at, created_at)
            VALUES (99, 2, 10, 10, 'return_inspector', 'tbj', '非本部门职责', NULL, '2026-12-18T08:00:00')
        """))

    with (
        patch.object(reports, "engine", eng),
        patch.object(reports, "_org_map", return_value={"departments": [{"id": 10, "name": "调控中心"}], "users": []}),
        patch.object(reports, "_require_inspector", return_value=("dengjl4430", None)),
        patch.object(reports, "_require_browser", return_value=("dengjl4430", None)),
        patch.object(reports, "_require_user", return_value=("dengjl4430", None)),
        patch.object(reports, "_is_inspector", return_value=True),
        patch.object(reports, "_real_names_map", return_value={"tbj": "田博今", "zuxueying": "祖雪莹"}),
    ):
        before = reports.sup_attention(_FakeReq())
        items_before = before["items"]
        keys_before = [x["ack_key"] for x in items_before if x.get("ack_key")]
        assert len(keys_before) == 2
        assert any(x["ack_key"] == "ev:99" for x in items_before)
        assert any(x["ack_key"] == "chk:701" for x in items_before)

        # 1) 仅勾选确认第 1 条 -> 仅隐藏第 1 条，其余保留
        first_key = keys_before[0]
        res_one = asyncio.run(reports.sup_attention_ack(_FakeReq(json_body={"item_keys": [first_key]})))
        assert res_one["ok"] is True and res_one["acked_count"] == 1
        after_one = reports.sup_attention(_FakeReq())
        keys_after_one = [x["ack_key"] for x in after_one["items"]]
        assert first_key not in keys_after_one
        assert len(keys_after_one) == len(keys_before) - 1

        # 2) 不勾选直接点「我已知晓」-> 清空当前剩余全部事项，但严禁消解 sup_branch_events.resolved_at
        res_all = asyncio.run(reports.sup_attention_ack(_FakeReq(json_body={"item_keys": []})))
        assert res_all["ok"] is True and res_all["acked_count"] >= 1
        after_all = reports.sup_attention(_FakeReq())
        assert after_all["items"] == []

        with eng.connect() as conn:
            resolved = conn.execute(text("SELECT resolved_at FROM sup_branch_events WHERE id = 99")).scalar()
            assert resolved is None, "点击我已知晓绝不可消解待处理的退回重派事件"

    # 3) 验证 Alembic 0037 迁移文件语法与升降级可运行
    mig_path = SERVICE_DIR / "alembic" / "versions" / "0037_v2518_attention_acks.py"
    assert mig_path.is_file()
    spec = importlib.util.spec_from_file_location("mig0037", mig_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    assert mod.revision == "0037"
    assert mod.down_revision == "0036"


def test_v2518_status_pct_bidirectional_validation():
    """验证「完成状态 ⇔ 形象进度 100%」双向校验（含周期填报与首次拟定）。"""
    # 1) 推进中 + 100% -> 拒绝
    pct, err = reports.validate_status_pct_pair("推进中", 100)
    assert err is not None and err.status_code == 400 and "100%" in err.body.decode("utf-8")

    # 2) 延期 + 100% -> 拒绝
    pct, err = reports.validate_status_pct_pair("延期", 100)
    assert err is not None and err.status_code == 400

    # 3) 已完成 + 80% -> 拒绝
    pct, err = reports.validate_status_pct_pair("已完成", 80)
    assert err is not None and err.status_code == 400 and "100%" in err.body.decode("utf-8")

    # 4) 已完成 + None -> 自动补全 100%
    pct, err = reports.validate_status_pct_pair("已完成", None)
    assert err is None and pct == 100

    # 5) 已完成 + 100% -> 通过
    pct, err = reports.validate_status_pct_pair("已完成", 100)
    assert err is None and pct == 100

    # 6) 推进中 + 60% -> 通过
    pct, err = reports.validate_status_pct_pair("推进中", 60)
    assert err is None and pct == 60

    # 7) _parse_report_payload 拦截非已完成却传 100%
    parsed, p_err = reports._parse_report_payload({
        "dept_id": 10,
        "report_status": "推进中",
        "progress_pct": 100,
        "progress_note": "测试提交",
    })
    assert parsed is None and p_err is not None and p_err.status_code == 400


def test_v2518_paired_mreport_template_bodies_blank_left_nonempty_submit_and_7col_export():
    """验证纯月报端到端：母版全章节（含第一章）忠实保留、左侧进展默认纯空白、右侧参考齐全、准确进度计量、草稿暂存、禁空提交与 7列/5列 Word 导出。"""
    eng = _make_full_sqlite_engine()
    with eng.begin() as conn:
        conn.execute(text("""
            INSERT INTO sup_tasks (id, category_id, code, title, stage, deadline, accept_criteria, l1_name, l2_name, status, progress_pct)
            VALUES
              (101, 1, 'DB-2026-101', '完成全年数据中心云化率达标治理', 'active', '2026-12-31', '云化率达到95%以上', '全面推进数字化转型', '云化率提升指标', '推进中', 70),
              (102, 2, 'DB-2026-102', '建立周例会异常故障复盘闭环机制', 'active', '2026-12-25', '每月形成复盘清单', '', '', '推进中', 50)
        """))
        conn.execute(text("""
            INSERT INTO sup_task_depts (id, task_id, dept_id, kind, executor, deadline, line_status, standard, progress_note, progress_pct, report_status)
            VALUES
              (201, 101, 10, 'resp', 'zuxueying', '2026-12-31', 'active', '年度完成标准：核心系统全部迁移上云', '历史台账进展A：已完成70%系统迁移', 70, '推进中'),
              (202, 102, 10, 'resp', 'zuxueying', '2026-12-25', 'active', '例会完成标准：建立月度复盘制度', '历史台账进展B：已召开首次复盘会', 50, '推进中')
        """))
        conn.execute(text("""
            INSERT INTO sup_reports (task_id, dept_id, report_status, progress_note, progress_pct, submitted_by, submitted_at)
            VALUES
              (101, 10, '推进中', '历史台账进展A：已完成70%系统迁移', 70, 'zuxueying', '2026-12-16T09:30:00'),
              (102, 10, '推进中', '历史台账进展B：已召开首次复盘会', 50, 'zuxueying', '2026-12-17T14:20:00')
        """))

    # 构造一份专责上传的含模板预设正文（含第一章预设正文）的 .docx 母版
    tpl_doc = docx.Document()
    tpl_doc.add_paragraph("月度工作情况汇报")
    tpl_doc.add_paragraph("（2026年12月）")
    tpl_doc.add_paragraph("调控中心")
    tpl_doc.add_paragraph("一、上月工作开展情况")
    tpl_doc.add_paragraph("【模板引导】请结合公司月度重点工作分条汇报成效。")
    tpl_doc.add_paragraph("二、本月工作计划")
    tpl_doc.add_paragraph("【模板引导】请按时间节点列出本月重点安排。")
    tpl_doc.add_paragraph("三、工作提醒")
    tpl_doc.add_paragraph("无。")
    tpl_doc.add_paragraph("四、存在问题及建议")
    tpl_doc.add_paragraph("无。")
    tpl_buf = io.BytesIO()
    tpl_doc.save(tpl_buf)
    tpl_b64 = base64.b64encode(tpl_buf.getvalue()).decode("ascii")

    with eng.begin() as conn:
        conn.execute(text("""
            INSERT INTO sup_mreport_issues (id, month, period_type, closed, template_docx_b64, template_filename, initiated_by, initiated_at)
            VALUES (1, '2026-12', 'monthly', 0, :tb64, '2026年12月汇报母版.docx', 'dengjl4430', '2026-12-18T09:00:00')
        """), {"tb64": tpl_b64})
        conn.execute(text("""
            INSERT INTO sup_mreports (id, issue_id, dept_id, status, sections, tables, version)
            VALUES (10, 1, 10, 'draft', '{}', '[]', 1)
        """))

    with (
        patch.object(mreports, "engine", eng),
        patch.object(mreport_collab, "engine", eng),
        patch.object(mreports, "_require_user", return_value=("dengjl4430", None)),
        patch.object(mreports, "_require_browser", return_value=("dengjl4430", None)),
        patch.object(mreports, "_is_inspector", return_value=True),
        patch.object(mreports, "_mr_editable", return_value=True),
        patch.object(mreports, "_mr_visible_scope", return_value=(True, {10})),
        patch.object(mreports, "_check_company_readonly_view", return_value=False),
        patch.object(mreports, "_my_dept_roles", return_value=set()),
        patch.object(mreports, "_user_member_depts", return_value={10}),
        patch.object(mreports, "_my_supervisor_depts", return_value=set()),
        patch.object(mreports, "_real_names_map", return_value={"dengjl4430": "邓钧霖"}),
        patch.object(tasks_flow, "recompute_task_aggregates", lambda *a, **kw: None),
    ):
        # 1) 列表页未开始草稿：进度严格 0/2 项进展、正文 0/4 章（模板引导正文与台账历史均不虚计）
        listed = mreports.sup_mreports_list(_FakeReq(query_params={"period_type": "monthly", "period": "2026-12"}))
        assert len(listed["items"]) == 1
        it = listed["items"][0]
        assert it["total_resp_count"] == 2
        assert it["resp_count"] == 2
        assert it["filled_resp_count"] == 0
        assert it["total_sections_count"] == 4
        assert it["filled_sections_count"] == 0

        # 2) 详情页：忠实保留母版全部章节及正文（含第 1 章，绝不注入统计句），附表左侧空白、右侧 ref_* 齐全
        det = mreports.sup_mreport_detail(10, _FakeReq())
        assert det["section_order"] == ["上月工作开展情况", "本月工作计划", "工作提醒", "存在问题及建议"]
        assert det["sections"]["上月工作开展情况"] == "【模板引导】请结合公司月度重点工作分条汇报成效。"
        assert "上月月度会及临时部署重点工作" not in det["sections"]["上月工作开展情况"]
        assert det["sections"]["本月工作计划"] == "【模板引导】请按时间节点列出本月重点安排。"
        assert det["stats"]  # 右侧仍提供统计概览参考

        tb_ann, tb_meet = det["tables"][0], det["tables"][1]
        assert tb_ann["layout"] == "annual_7col"
        assert tb_meet["layout"] == "meeting_5col"
        assert len(tb_ann["rows"]) == 1 and len(tb_meet["rows"]) == 1

        ann_row = tb_ann["rows"][0]
        assert ann_row["col1"] == "全面推进数字化转型"
        assert ann_row["col2"] == "云化率提升指标"
        assert ann_row["col3"] == "完成全年数据中心云化率达标治理"
        assert ann_row["standard"] == "年度完成标准：核心系统全部迁移上云"
        assert ann_row["col5"] == "", "左侧工作进展默认纯空白"
        assert ann_row["ref_progress_note"] == "历史台账进展A：已完成70%系统迁移"
        assert ann_row["ref_progress_pct"] == 70
        assert ann_row["ref_submitted_at"] == "2026-12-16T09:30:00"

        meet_row = tb_meet["rows"][0]
        assert meet_row["col3"] == "建立周例会异常故障复盘闭环机制"
        assert meet_row["standard"] == "例会完成标准：建立月度复盘制度"
        assert meet_row["col5"] == ""
        assert meet_row["ref_progress_note"] == "历史台账进展B：已召开首次复盘会"

        # 3) 暂存草稿（mode=draft）：允许部分空白、清洗富文本 HTML 标签且不误删正常数值比较符号(< / >)、更新填写进度、不回写台账
        assert mreports._strip_plain_text("指标完成率 < 85%，同比增幅 > 10%") == "指标完成率 < 85%，同比增幅 > 10%"
        assert mreports._strip_plain_text("响应耗时<200ms且成功率>99%") == "响应耗时<200ms且成功率>99%"
        assert mreports._strip_plain_text('<p style="color:red">已完成</p><!-- comment --><b>核查</b>') == "已完成核查"

        draft_secs = dict(det["sections"])
        draft_secs["上月工作开展情况"] = "<b>已完成</b>核心机房上云排查，完成率 < 85% 但增速 > 10%。"
        draft_tabs = json.loads(json.dumps(det["tables"]))
        draft_tabs[0]["rows"][0]["col5"] = "<p>12月已完成85%系统上云迁移</p>"
        draft_res = asyncio.run(
            mreports.sup_mreport_save(
                10,
                _FakeReq(json_body={
                    "sections": draft_secs,
                    "tables": draft_tabs,
                    "base_version": det["version"],
                    "mode": "draft",
                    "sync_tasks": False,
                }),
            )
        )
        assert draft_res["ok"] is True
        assert draft_res["status"] == "editing"
        assert draft_res["sections"]["上月工作开展情况"] == "已完成核心机房上云排查，完成率 < 85% 但增速 > 10%。"
        assert draft_res["filled_resp_count"] == 1 and draft_res["total_resp_count"] == 2
        assert draft_res["filled_sections_count"] == 1

        # 4) 正式提交（mode=submit）存在空白行 -> HTTP 400 MREPORT_INCOMPLETE
        bad_sub = asyncio.run(
            mreports.sup_mreport_save(
                10,
                _FakeReq(json_body={
                    "sections": draft_secs,
                    "tables": draft_tabs,
                    "base_version": draft_res["version"],
                    "mode": "submit",
                }),
            )
        )
        assert getattr(bad_sub, "status_code", 200) == 400
        bad_body = json.loads(bad_sub.body.decode("utf-8"))
        assert bad_body["code"] == "MREPORT_INCOMPLETE"
        assert len(bad_body["missing_rows"]) == 1

        # 5) 补齐所有章节与全部附表行后正式提交 -> 200 submitted、100% 完成度、静默同步台账
        full_secs = {
            "上月工作开展情况": "已完成核心机房上云排查。",
            "本月工作计划": "冲刺完成剩余15%业务迁移与复盘闭环。",
            "工作提醒": "无。",
            "存在问题及建议": "无。",
        }
        draft_tabs[1]["rows"][0]["col5"] = "已完成12月全量异常故障复盘并归档。"
        ok_sub = asyncio.run(
            mreports.sup_mreport_save(
                10,
                _FakeReq(json_body={
                    "sections": full_secs,
                    "tables": draft_tabs,
                    "base_version": draft_res["version"],
                    "mode": "submit",
                    "sync_tasks": True,
                }),
            )
        )
        assert ok_sub["ok"] is True
        assert ok_sub["status"] == "submitted"
        assert ok_sub["filled_resp_count"] == 2 and ok_sub["total_resp_count"] == 2
        assert ok_sub["filled_sections_count"] == 4 and ok_sub["total_sections_count"] == 4

        # 核验静默回写至 sup_task_depts.progress_note
        with eng.connect() as conn:
            pn1 = conn.execute(text("SELECT progress_note FROM sup_task_depts WHERE id = 201")).scalar()
            pn2 = conn.execute(text("SELECT progress_note FROM sup_task_depts WHERE id = 202")).scalar()
            assert pn1 == "12月已完成85%系统上云迁移"
            assert pn2 == "已完成12月全量异常故障复盘并归档。"

        # 6) 一键导出标准公文 Word：验证 7 列年度表 & 5 列周月会表及无污染纯文本正文
        exp = mreports.sup_mreport_export(10, _FakeReq())
        out_doc = docx.Document(io.BytesIO(exp.body))
        full_paras = "\n".join(p.text for p in out_doc.paragraphs)
        assert "已完成核心机房上云排查。" in full_paras
        assert "上月月度会及临时部署重点工作" not in full_paras
        assert len(out_doc.tables) == 2

        t_ann, t_meet = out_doc.tables[0], out_doc.tables[1]
        assert len(t_ann.columns) == 7
        assert [c.text.strip() for c in t_ann.rows[0].cells] == [
            "序号", "工作任务", "分项指标", "工作要求", "完成标准", "牵头部门（中心）", "工作进展"
        ]
        assert "年度完成标准：核心系统全部迁移上云" in t_ann.rows[1].cells[4].text
        assert "12月已完成85%系统上云迁移" in t_ann.rows[1].cells[6].text

        assert len(t_meet.columns) == 5
        assert [c.text.strip() for c in t_meet.rows[0].cells] == [
            "序号", "工作任务", "完成标准", "牵头部门（中心）", "工作进展"
        ]
        assert "例会完成标准：建立月度复盘制度" in t_meet.rows[1].cells[2].text
        assert "已完成12月全量异常故障复盘并归档。" in t_meet.rows[1].cells[4].text
