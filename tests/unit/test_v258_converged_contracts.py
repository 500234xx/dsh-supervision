"""v2.5.8 回归与契约单测：
1. 默认仅启用「周月会部署任务」「年度目标任务」，其余 3 类默认停用且重启保留管理员手动启用；
2. 月报发起后绝不推送 mreport_fill 进入任何角色的 /todos；
3. 多领导 + 单主办部门并行绑定零告警，修订回导空 assign_date 零假 Diff；
4. 唯一最全字段 19 列导出：周月会按时间排、年度目标按分组纵向合并单元格且往返无损、混合导出自动拆 Sheet、部门直出含复合角色隔离、/export/briefing 已 404；
5. 批量发起填报与批量软删均留存快照并支持一键无损撤回（已提交填报单自动跳过保护）；
6. 年度目标专责派单立即可见于本周应办，cockpit / dept / personal 均返回 week_due_tasks 与 all_due_tasks；
7. 前端层级 z-index 与已清退组件物理删除守卫。
"""

import datetime
import io
from pathlib import Path
from unittest.mock import patch

import openpyxl
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import categories, ledger_sync, main, mreport_collab
from tests.unit.test_v25_streamlined_contracts import (
    _browser_headers,
    _make_v25_engine,
    _patch_env,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_v258_default_category_scope_and_idempotent_reenable():
    eng = _make_v25_engine()
    with patch.object(categories, "engine", eng):
        categories._seed_presets()
        with eng.connect() as conn:
            rows = {
                r["code"]: bool(r["enabled"])
                for r in conn.execute(text("SELECT code, enabled FROM sup_categories")).mappings().all()
            }
            flag = conn.execute(
                text("SELECT value FROM sup_settings WHERE key = 'v258_category_scope_applied'")
            ).scalar()
        assert rows["ZYH"] is True
        assert rows["NDMB"] is True
        assert rows["L1388_235"] is False
        assert rows["YDMB"] is False
        assert rows["LDZS"] is False
        assert flag == "1"

        # 管理员按需重新启用 LDZS 后，再次执行 _seed_presets 不得重新覆盖停用
        with eng.begin() as conn:
            conn.execute(text("UPDATE sup_categories SET enabled = 1 WHERE code = 'LDZS'"))
        categories._seed_presets()
        with eng.connect() as conn:
            ldzs_enabled = bool(
                conn.execute(text("SELECT enabled FROM sup_categories WHERE code = 'LDZS'")).scalar()
            )
        assert ldzs_enabled is True


def test_v258_multi_leader_single_dept_and_zero_spurious_assign_date_diff():
    # 1. 多领导 + 单主办部门按并行复数绑定，零告警
    paired, warn = ledger_sync.pair_leaders_with_depts(["daicheng", "zhengyuanbing"], [10])
    assert paired == {10: ["daicheng", "zhengyuanbing"]}
    assert warn is None

    # 多领导 + 多部门且人数 != 部门数，保留告警
    paired2, warn2 = ledger_sync.pair_leaders_with_depts(["daicheng", "zhengyuanbing"], [10, 20, 30])
    assert paired2 == {10: ["daicheng"], 20: ["zhengyuanbing"], 30: []}
    assert warn2 and "不一致" in warn2

    # 2. 既有任务 assign_date 为空时导出并原样回导：严格 0 变更（绝不伪造 (空) -> 今日）
    eng = _make_v25_engine()
    fixed_day = datetime.date(2026, 6, 15)
    with _patch_env(eng, fixed_date=fixed_day), TestClient(main.app) as client:
        r1 = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 2,
                "title": "年度无下达日期回归验证项",
                "l1_name": "安全管理",
                "l2_name": "电网安全",
                "item_seq": "1",
                "deadline": "2026-12-31",
                "issue_leaders": ["zhangjinming"],
                "lead_leaders": ["daicheng", "zhengyuanbing"],
                "resp_dept_ids": [10],
                "_from_sheet": True,
            },
        )
        assert r1.status_code in (200, 201), r1.text
        tid = r1.json()["id"]
        with eng.begin() as conn:
            conn.execute(text("UPDATE sup_tasks SET assign_date = '' WHERE id = :t"), {"t": tid})

        r_exp = client.get(
            "/api/supervision/export/tasks?category_id=2",
            headers=_browser_headers("yikedeng"),
        )
        assert r_exp.status_code == 200
        r_prev = client.post(
            "/api/supervision/ledger/import-revision/preview",
            headers=_browser_headers("yikedeng"),
            data={"category_id": "2"},
            files={
                "file": (
                    "roundtrip.xlsx",
                    r_exp.content,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert r_prev.status_code == 200, r_prev.text
        prev = r_prev.json()
        assert prev["summary"]["modified"] == 0, f"原样回导不应出现假 Diff：{prev['modified']}"
        assert prev["summary"]["added"] == 0
        assert prev["summary"]["deleted"] == 0


def test_v258_unified_export_annual_merged_cells_mixed_sheets_and_dept_scope():
    eng = _make_v25_engine()
    # duanli 兼任部门 10 负责人 + leader，用于验证部门工作台导出不丢非本人牵头任务
    with eng.begin() as conn:
        conn.execute(text("INSERT OR IGNORE INTO platform_roles (role, username) VALUES ('leader', 'duanli')"))

    with _patch_env(eng, fixed_date=datetime.date(2026, 6, 15)), TestClient(main.app) as client:
        # 1. 建 3 条年度目标任务（同任务名称 + 同分项指标连续归组）
        ndmb_payloads = [
            ("全面夯实安全管理根基", "3", "筑牢大电网安全意识", "破除思维盲区，强化交流", "3月制定夜校培训计划", 10, "zhangjinming"),
            ("全面夯实安全管理根基", "5", "强化信息运行管理力度", "提高应急处置能力", "6月底前完成无脚本盲演", 10, "daicheng"),
            ("全面夯实安全管理根基", "5", "强化信息运行管理力度", "地调信息通信机房统一监控", "5月底前完成三遥信号分析", 20, "zhangjinming"),
        ]
        ndmb_ids = []
        for l1, iseq, l2, title, std, did, il in ndmb_payloads:
            r = client.post(
                "/api/supervision/tasks",
                headers=_browser_headers("yikedeng"),
                json={
                    "category_id": 2,
                    "l1_name": l1,
                    "item_seq": iseq,
                    "l2_name": l2,
                    "title": title,
                    "accept_criteria": std,
                    "deadline": "2026-12-31",
                    "issue_leaders": [il],
                    "resp_dept_ids": [did],
                    "_from_sheet": True,
                },
            )
            assert r.status_code in (200, 201), r.text
            ndmb_ids.append(r.json()["id"])

        # 2. 建 2 条周月会部署任务（验证时间顺序排列且不合并分类列）
        r_z1 = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 1,
                "title": "后下达例会项",
                "assign_date": "2026-06-12",
                "deadline": "2026-06-30",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [10],
            },
        )
        r_z2 = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 1,
                "title": "先下达例会项",
                "assign_date": "2026-06-02",
                "deadline": "2026-06-20",
                "issue_leaders": ["daicheng"],
                "resp_dept_ids": [20],
            },
        )
        assert r_z1.status_code in (200, 201) and r_z2.status_code in (200, 201)

        # 3. 退役接口 /export/briefing 必须 404
        assert client.get("/api/supervision/export/briefing", headers=_browser_headers("yikedeng")).status_code == 404

        # 4. 仅导出年度目标任务 -> 验证合并单元格（C2:C4 任务名称、D3:D4 任务序号、E3:E4 分项指标）
        r_ann = client.get("/api/supervision/export/tasks?category_id=2", headers=_browser_headers("yikedeng"))
        assert r_ann.status_code == 200
        wb_ann = openpyxl.load_workbook(io.BytesIO(r_ann.content))
        assert wb_ann.sheetnames == ["年度目标任务"]
        ws_ann = wb_ann["年度目标任务"]
        merged_ranges = {str(rng) for rng in ws_ann.merged_cells.ranges}
        assert "C2:C4" in merged_ranges, f"任务名称列应纵向合并 C2:C4，实际：{merged_ranges}"
        assert "D3:D4" in merged_ranges, f"任务序号列应纵向合并 D3:D4，实际：{merged_ranges}"
        assert "E3:E4" in merged_ranges, f"分项指标列应纵向合并 E3:E4，实际：{merged_ranges}"

        # 含合并单元格的年度目标表直接回导 -> 0 变更往返无损
        r_ann_rt = client.post(
            "/api/supervision/ledger/import-revision/preview",
            headers=_browser_headers("yikedeng"),
            data={"category_id": "2"},
            files={
                "file": (
                    "annual_merged.xlsx",
                    r_ann.content,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert r_ann_rt.status_code == 200, r_ann_rt.text
        rt_json = r_ann_rt.json()
        assert rt_json["summary"] == {"added": 0, "modified": 0, "deleted": 0, "unchanged": 3}

        # 5. 混合导出全量台账 -> 自动拆分为 2 个 Sheet，周月会按时间排无合并，年度目标有合并
        r_mix = client.get("/api/supervision/export/tasks", headers=_browser_headers("yikedeng"))
        assert r_mix.status_code == 200
        wb_mix = openpyxl.load_workbook(io.BytesIO(r_mix.content))
        assert wb_mix.sheetnames == ["周月会部署任务", "年度目标任务"]
        ws_zyh = wb_mix["周月会部署任务"]
        assert len(ws_zyh.merged_cells.ranges) == 0
        assert ws_zyh.cell(2, 6).value == "先下达例会项"
        assert ws_zyh.cell(3, 6).value == "后下达例会项"
        assert "C2:C4" in {str(rng) for rng in wb_mix["年度目标任务"].merged_cells.ranges}

        # 6. 复合角色 duanli（部门10负责人+leader）带 scope=dept 导出本部门全部任务（含他人下达任务），排除部门20
        r_dept = client.get(
            "/api/supervision/export/tasks?scope=dept",
            headers=_browser_headers("duanli"),
        )
        assert r_dept.status_code == 200
        wb_dept = openpyxl.load_workbook(io.BytesIO(r_dept.content))
        all_dept_titles = [
            str(ws.cell(r_i, 6).value or "")
            for ws in wb_dept.worksheets
            for r_i in range(2, ws.max_row + 1)
        ]
        assert "破除思维盲区，强化交流" in all_dept_titles
        assert "提高应急处置能力" in all_dept_titles
        assert "后下达例会项" in all_dept_titles
        assert "地调信息通信机房统一监控" not in all_dept_titles
        assert "先下达例会项" not in all_dept_titles

        # 7. 纯领导 daicheng 即使伪造 ?scope=dept 也严格只看到本人下达/牵头任务
        r_ldr = client.get(
            "/api/supervision/export/tasks?scope=dept",
            headers=_browser_headers("daicheng"),
        )
        assert r_ldr.status_code == 200
        wb_ldr = openpyxl.load_workbook(io.BytesIO(r_ldr.content))
        ldr_titles = [
            str(ws.cell(r_i, 6).value or "")
            for ws in wb_ldr.worksheets
            for r_i in range(2, ws.max_row + 1)
        ]
        assert "先下达例会项" in ldr_titles
        assert "地调信息通信机房统一监控" not in ldr_titles


def test_v258_batch_dispatch_delete_rollback_and_time_scope_visibility():
    eng = _make_v25_engine()
    fixed_day = datetime.date(2026, 6, 15)  # 季中，非季末周
    with _patch_env(eng, fixed_date=fixed_day), TestClient(main.app) as client:
        # 创建 2 条年度目标任务：T1（部门10，执行人 caowenzhong）、T2（部门20，执行人 chenlu）
        r1 = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 2,
                "title": "年度攻坚项甲",
                "deadline": "2026-12-31",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [10],
                "resp_depts": [{"dept_id": 10, "executor": "caowenzhong", "deadline": "2026-12-31", "freq": "quarterly"}],
                "_from_sheet": True,
            },
        )
        r2 = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 2,
                "title": "年度攻坚项乙",
                "deadline": "2026-12-31",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [20],
                "resp_depts": [{"dept_id": 20, "executor": "chenlu", "deadline": "2026-12-31", "freq": "quarterly"}],
                "_from_sheet": True,
            },
        )
        assert r1.status_code in (200, 201) and r2.status_code in (200, 201)
        t1_id, t2_id = r1.json()["id"], r2.json()["id"]

        # 1. 未发起填报前：季中 week_due_tasks 不含年度项，all_due_tasks 包含年度项
        ck_dept_before = client.get("/api/supervision/cockpit/dataset?scope=dept", headers=_browser_headers("duanli")).json()
        assert t1_id not in {x["task_id"] for x in ck_dept_before["week_due_tasks"]}
        assert t1_id in {x["task_id"] for x in ck_dept_before["all_due_tasks"]}

        ck_pers_before = client.get("/api/supervision/cockpit/dataset?scope=personal", headers=_browser_headers("caowenzhong")).json()
        assert t1_id not in {x["task_id"] for x in ck_pers_before["week_due_tasks"]}
        assert t1_id in {x["task_id"] for x in ck_pers_before["all_due_tasks"]}
        assert t2_id not in {x["task_id"] for x in ck_pers_before["all_due_tasks"]}

        # 2. 专责批量发起填报（同时写快照返回 revision_id）-> T1 立即出现在部门/个人/驾驶舱 week_due_tasks 中
        r_disp = client.post(
            "/api/supervision/tasks/batch-dispatch-report",
            headers=_browser_headers("yikedeng"),
            json={"task_ids": [t1_id, t2_id]},
        )
        assert r_disp.status_code == 200, r_disp.text
        disp_json = r_disp.json()
        assert disp_json["dispatched_branches"] == 2
        disp_rev_id = disp_json["revision_id"]
        assert disp_rev_id >= 1

        ck_dept_after = client.get("/api/supervision/cockpit/dataset?scope=dept", headers=_browser_headers("duanli")).json()
        assert t1_id in {x["task_id"] for x in ck_dept_after["week_due_tasks"]}
        ck_pers_after = client.get("/api/supervision/cockpit/dataset?scope=personal", headers=_browser_headers("caowenzhong")).json()
        assert t1_id in {x["task_id"] for x in ck_pers_after["week_due_tasks"]}

        # 3. 部门 10 执行人提前提交了 T1 进展，专责随后一键撤回该次批量发起填报 -> T2 未交填报单作废，T1 已交填报单保留并报 skipped_submitted=1
        r_sub = client.post(
            f"/api/supervision/tasks/{t1_id}/branches/10/report",
            headers=_browser_headers("caowenzhong"),
            json={"report_status": "推进中", "progress_pct": 40, "progress_note": "已完成年度一阶段方案评审"},
        )
        assert r_sub.status_code == 200, r_sub.text

        r_rb_disp = client.post(
            f"/api/supervision/ledger/revisions/{disp_rev_id}/rollback",
            headers=_browser_headers("yikedeng"),
            json={},
        )
        assert r_rb_disp.status_code == 200, r_rb_disp.text
        rb_d = r_rb_disp.json()
        assert rb_d["ok"] is True
        assert rb_d["voided_reports"] == 1
        assert rb_d["skipped_submitted"] == 1

        # 4. 专责批量软删 T1 & T2 -> 返回 revision_id，列表中消失，一键撤回后全量无损恢复
        r_del = client.post(
            "/api/supervision/tasks/batch-delete",
            headers=_browser_headers("yikedeng"),
            json={"task_ids": [t1_id, t2_id]},
        )
        assert r_del.status_code == 200, r_del.text
        del_rev_id = r_del.json()["revision_id"]
        assert del_rev_id >= 1
        live_after_del = {t["id"] for t in client.get("/api/supervision/tasks", headers=_browser_headers("yikedeng")).json()["tasks"]}
        assert t1_id not in live_after_del and t2_id not in live_after_del

        r_rb_del = client.post(
            f"/api/supervision/ledger/revisions/{del_rev_id}/rollback",
            headers=_browser_headers("yikedeng"),
            json={},
        )
        assert r_rb_del.status_code == 200, r_rb_del.text
        assert r_rb_del.json()["restored_tasks"] == 2
        live_after_rb = {t["id"] for t in client.get("/api/supervision/tasks", headers=_browser_headers("yikedeng")).json()["tasks"]}
        assert t1_id in live_after_rb and t2_id in live_after_rb

        # 5. 月报发起对全角色 /todos 零 mreport_fill
        class _Resp404:
            status_code = 404
            text = '{"error":"unavailable"}'
            content = b""
            headers = {}

            def json(self):
                return {"error": "unavailable"}

        with patch.object(mreport_collab.httpx, "post", return_value=_Resp404()):
            assert (
                client.post(
                    "/api/supervision/mreport/initiate",
                    headers=_browser_headers("yikedeng"),
                    json={"month": "2026-06"},
                ).status_code
                == 200
            )
        for u in ("yikedeng", "duanli", "caowenzhong", "daicheng"):
            tds = client.get("/api/supervision/todos", headers=_browser_headers(u)).json()["todos"]
            assert not any(td["kind"] == "mreport_fill" for td in tds)


def test_v258_frontend_zindex_and_retired_files_hygiene():
    src_root = REPO_ROOT / "plugin" / "dsh-web-supervision" / "src"
    assert not (src_root / "features" / "ledger" / "LedgerRevisionDrawer.jsx").exists()
    assert not (src_root / "shared" / "ExportLedgerMenu.jsx").exists()
    assert (src_root / "features" / "ledger" / "BatchProcessDrawer.jsx").is_file()

    css = (src_root / "sup.css").read_text(encoding="utf-8")
    assert '[data-testid="sup-inspector-edit-drawer"]' in css
    assert "z-index: 1035" in css
    assert ".sup-export-menu" not in css
    assert not hasattr(ledger_sync, "STANDARD_14_HEADERS")


def test_v258_defense2_revision_archive_partial_blank_l1_and_composite_dept_scope():
    """锁定 Defense ② 盲审捕获的 4 项高危边界：
    1) 默认未归档导出 + archive_status=unarchived 回导绝不误删已归档任务；
    2) 局部筛选/勾选导出 + partial_mode=1 回导严格跳过缺行软删检测；
    3) 周月会含空分类行跟在有分类行之后导出并原样回导：严格 0 假 Diff（不触发向下继承污染）；
    4) 复合角色 inspector + dept_head 在部门工作台调用 scope=dept 严格收窄为所辖部门（不泄漏全公司）。
    """
    eng = _make_v25_engine()
    # yikedeng 兼任 inspector + 部门 10 负责人，验证 scope=dept 严守部门隔离
    with eng.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO dept_roles (dept_id, role, username) VALUES (10, 'head', 'yikedeng')"
                " ON CONFLICT (dept_id, role) DO UPDATE SET username = 'yikedeng'"
            )
        )

    with _patch_env(eng, fixed_date=datetime.date(2026, 6, 15)), TestClient(main.app) as client:
        # 建 3 条周月会任务：Z1 有 l1/l2（部门 10，未归档）、Z2 空 l1/l2（部门 10，未归档）、Z3 已归档（部门 20）
        r1 = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 1,
                "title": "周月会带分类任务一",
                "l1_name": "安全生产",
                "l2_name": "网络安全",
                "assign_date": "2026-06-01",
                "deadline": "2026-06-20",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [10],
            },
        )
        r2 = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 1,
                "title": "周月会无分类任务二",
                "assign_date": "2026-06-05",
                "deadline": "2026-06-25",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [10],
            },
        )
        r3 = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 1,
                "title": "周月会已归档历史任务三",
                "assign_date": "2026-05-01",
                "deadline": "2026-05-20",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [20],
            },
        )
        assert r1.status_code in (200, 201) and r2.status_code in (200, 201) and r3.status_code in (200, 201)
        t1_id, t3_id = r1.json()["id"], r3.json()["id"]
        with eng.begin() as conn:
            conn.execute(text("UPDATE sup_tasks SET stage = 'archived', status = '已完成' WHERE id = :t"), {"t": t3_id})

        # 1 + 3. 导出「未归档」周月会任务并带 archive_status=unarchived 回导：0 修改（Z2 未被 Z1 分类污染）、0 软删（Z3 已归档绝不误删）
        r_exp_un = client.get(
            "/api/supervision/export/tasks?category_id=1&archive_status=unarchived",
            headers=_browser_headers("yikedeng"),
        )
        assert r_exp_un.status_code == 200
        r_prev_un = client.post(
            "/api/supervision/ledger/import-revision/preview",
            headers=_browser_headers("yikedeng"),
            data={"category_id": "1", "archive_status": "unarchived"},
            files={
                "file": (
                    "zyh_unarchived.xlsx",
                    r_exp_un.content,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert r_prev_un.status_code == 200, r_prev_un.text
        p_un = r_prev_un.json()
        assert p_un["summary"] == {"added": 0, "modified": 0, "deleted": 0, "unchanged": 2}, p_un

        # 2. 仅勾选导出 Z1 + partial_mode=1 回导 -> 严格跳过缺行软删（Z2 不得落入 deleted）
        r_exp_one = client.get(
            f"/api/supervision/export/tasks?ids={t1_id}",
            headers=_browser_headers("yikedeng"),
        )
        r_prev_part = client.post(
            "/api/supervision/ledger/import-revision/preview",
            headers=_browser_headers("yikedeng"),
            data={"category_id": "1", "archive_status": "all", "partial_mode": "1"},
            files={
                "file": (
                    "zyh_partial.xlsx",
                    r_exp_one.content,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert r_prev_part.status_code == 200
        p_part = r_prev_part.json()
        assert p_part["partial_mode"] is True
        assert p_part["deleted"] == []
        assert p_part["summary"]["modified"] == 0

        # 4. 复合角色 inspector + dept_head(dept 10) 调用 scope=dept 导出与驾驶舱切片：严禁泄漏部门 20 任务 Z3
        r_comp_dept_exp = client.get(
            "/api/supervision/export/tasks?scope=dept",
            headers=_browser_headers("yikedeng"),
        )
        assert r_comp_dept_exp.status_code == 200
        wb_cd = openpyxl.load_workbook(io.BytesIO(r_comp_dept_exp.content))
        cd_titles = [
            str(ws.cell(r_i, 6).value or "")
            for ws in wb_cd.worksheets
            for r_i in range(2, ws.max_row + 1)
        ]
        assert "周月会带分类任务一" in cd_titles
        assert "周月会已归档历史任务三" not in cd_titles

        ck_cd = client.get(
            "/api/supervision/cockpit/dataset?scope=dept",
            headers=_browser_headers("yikedeng"),
        ).json()
        assert ck_cd["scope_type"] == "dept"
        assert t3_id not in {tk["id"] for tk in ck_cd["tasks"]}

        # 5. 双主办部门共用同一执行人时导出自动去重，原样回导必须 0 假 Diff（线上实测 NDMB 126 号任务回归）
        r4 = client.post(
            "/api/supervision/tasks",
            headers=_browser_headers("yikedeng"),
            json={
                "category_id": 2,
                "title": "双主办同执行人年度任务",
                "l1_name": "安全管理",
                "l2_name": "机房监控",
                "assign_date": "2026-06-01",
                "deadline": "2026-12-31",
                "issue_leaders": ["zhangjinming"],
                "resp_dept_ids": [10, 20],
            },
        )
        assert r4.status_code in (200, 201), r4.text
        t4_id = r4.json()["id"]
        with eng.begin() as conn:
            conn.execute(
                text("UPDATE sup_task_depts SET executor = 'chenli' WHERE task_id = :t AND kind = 'resp'"),
                {"t": t4_id},
            )
        r_exp_nd = client.get(
            "/api/supervision/export/tasks?category_id=2&archive_status=unarchived",
            headers=_browser_headers("yikedeng"),
        )
        assert r_exp_nd.status_code == 200
        r_prev_nd = client.post(
            "/api/supervision/ledger/import-revision/preview",
            headers=_browser_headers("yikedeng"),
            data={"category_id": "2", "archive_status": "unarchived"},
            files={
                "file": (
                    "ndmb_shared_exec.xlsx",
                    r_exp_nd.content,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert r_prev_nd.status_code == 200, r_prev_nd.text
        assert r_prev_nd.json()["summary"] == {"added": 0, "modified": 0, "deleted": 0, "unchanged": 1}, r_prev_nd.json()
