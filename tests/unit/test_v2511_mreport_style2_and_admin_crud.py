"""v2.5.11 核心契约回归：月报显式发起与部门勾选、协同房 ACL 实时同步与自愈、系统管理全量 CRUD、款式 ② 与批量处理内置筛选。"""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import patch
import zipfile

from fastapi.testclient import TestClient
from sqlalchemy import text

from app import main, mreport_collab
from tests.unit.test_v25_streamlined_contracts import (
    _browser_headers,
    _make_v25_engine,
    _patch_env,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_v2511_mreport_explicit_launch_participants_and_collab_acl_refresh():
    """验证月报不再静默全员生成草稿、支持勾选参与部门与事后增减、打包导出仅含参与部门，且打开旧协同房必刷新 ACL 并在 404 时自愈重建。"""
    eng = _make_v25_engine()
    with eng.begin() as conn:
        cat_id = int(conn.execute(text("SELECT id FROM sup_categories WHERE code = 'ZYH' LIMIT 1")).scalar())
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, assign_date, title, stage, status)"
                " VALUES (501, :cid, 1, 1, 'G2511MR0001', '2026-07-02', '月报部门筛选测试任务', 'active', '推进中')"
            ),
            {"cid": cat_id},
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id, kind, dept_head, executor, line_status, progress_pct, progress_note)"
                " VALUES (501, 10, 'resp', 'hedong', 'denglingli', 'active', 40, '推进正常')"
            )
        )

    with _patch_env(eng), TestClient(main.app) as client:
        # 1. 未发起月份：不自动生成草稿，返回 initiated=False 与带主办任务计数的候选部门列表
        r_uninit = client.get("/api/supervision/mreports?month=2026-07", headers=_browser_headers("yikedeng"))
        assert r_uninit.status_code == 200
        d_uninit = r_uninit.json()
        assert d_uninit["initiated"] is False
        assert d_uninit["items"] == []
        cand_map = {c["id"]: c for c in d_uninit["dept_candidates"]}
        assert 10 in cand_map and 20 in cand_map
        assert cand_map[10]["resp_count"] == 1
        assert cand_map[20]["resp_count"] == 0
        assert cand_map[10]["participating"] is False

        # 2. 发起时若显式传空 dept_ids 必须报 400
        r_empty = client.post(
            "/api/supervision/mreport/initiate",
            headers=_browser_headers("yikedeng"),
            json={"month": "2026-07", "dept_ids": []},
        )
        assert r_empty.status_code == 400

        # 3. 仅勾选部门 10 发起（不选部门 20）
        class _RespCreateOk:
            status_code = 200
            text = '{"collab_id":"clb_2511_10","rev":1,"locked":false}'
            content = b""
            headers = {}

            def json(self):
                return {"collab_id": "clb_2511_10", "rev": 1, "locked": False}

        with patch.object(mreport_collab.httpx, "post", return_value=_RespCreateOk()):
            r_init = client.post(
                "/api/supervision/mreport/initiate",
                headers=_browser_headers("yikedeng"),
                json={"month": "2026-07", "dept_ids": [10]},
            )
            assert r_init.status_code == 200, r_init.text
            assert r_init.json()["dept_count"] == 1
            assert r_init.json()["rooms_created"] == 1

        r_after = client.get("/api/supervision/mreports?month=2026-07", headers=_browser_headers("yikedeng")).json()
        assert r_after["initiated"] is True
        assert [it["dept_id"] for it in r_after["items"]] == [10]
        mr10_id = r_after["items"][0]["id"]

        # 部门 20 未参与，成员看不到 2026-07 月报，打包导出 ZIP 也只包含部门 10
        assert client.get("/api/supervision/mreports?month=2026-07", headers=_browser_headers("chenlu")).json()["items"] == []
        r_zip = client.get(
            "/api/supervision/mreport/export-all-words?period_type=monthly&period=2026-07&include_empty=1",
            headers=_browser_headers("yikedeng"),
        )
        assert r_zip.status_code == 200
        with zipfile.ZipFile(io.BytesIO(r_zip.content)) as zf:
            names = zf.namelist()
            assert len(names) == 1
            assert "技术发展部" in names[0]

        # 4. 打开已有 collab_id 的部门 10 月报时，ensure-collab 必实时刷新 ACL（包含调用者 yikedeng）
        captured_put_calls = []

        class _RespAclPutOk:
            status_code = 200
            text = '{"ok":true,"rev":2}'
            content = b""
            headers = {}

            def json(self):
                return {"ok": True, "rev": 2}

        def _fake_put(url, json=None, headers=None, timeout=None):
            captured_put_calls.append({"url": url, "json": json})
            return _RespAclPutOk()

        with patch.object(mreport_collab.httpx, "put", side_effect=_fake_put):
            r_ec = client.post(
                f"/api/supervision/mreports/{mr10_id}/ensure-collab",
                headers=_browser_headers("yikedeng"),
                json={},
            )
            assert r_ec.status_code == 200
            assert r_ec.json()["collab_available"] is True
            assert r_ec.json()["collab_id"] == "clb_2511_10"
            assert len(captured_put_calls) == 1
            acl_users = {a["username"] for a in captured_put_calls[0]["json"]["acl"]}
            assert "yikedeng" in acl_users
            assert "hedong" in acl_users

        # 5. 若底座旧协同房返回 404 文档不存在，ensure-collab 自动自愈重建新房间
        class _RespRoom404:
            status_code = 404
            text = '{"error":"协同文档不存在"}'
            content = b""
            headers = {}

            def json(self):
                return {"error": "协同文档不存在"}

        class _RespRecreateOk:
            status_code = 200
            text = '{"collab_id":"clb_2511_10_rebuilt","rev":1,"locked":false}'
            content = b""
            headers = {}

            def json(self):
                return {"collab_id": "clb_2511_10_rebuilt", "rev": 1, "locked": False}

        with patch.object(mreport_collab.httpx, "put", return_value=_RespRoom404()), \
             patch.object(mreport_collab.httpx, "post", return_value=_RespRecreateOk()):
            r_heal = client.post(
                f"/api/supervision/mreports/{mr10_id}/ensure-collab",
                headers=_browser_headers("yikedeng"),
                json={},
            )
            assert r_heal.status_code == 200
            assert r_heal.json()["collab_id"] == "clb_2511_10_rebuilt"

        # 6. 事后调整参与部门：增加部门 20，再试图移除已有编辑的部门 10（自动保护保留）并移除未编辑的部门 20
        with patch.object(mreport_collab.httpx, "post", return_value=_RespCreateOk()):
            r_add = client.put(
                "/api/supervision/mreport/participants",
                headers=_browser_headers("yikedeng"),
                json={"month": "2026-07", "dept_ids": [10, 20]},
            )
            assert r_add.status_code == 200
            assert r_add.json()["added_count"] == 1
            assert r_add.json()["dept_count"] == 2

        # 部门 10 保存编辑后受保护，取消勾选部门 10 时自动保留
        det10 = client.get(f"/api/supervision/mreports/{mr10_id}", headers=_browser_headers("hedong")).json()
        assert client.put(
            f"/api/supervision/mreports/{mr10_id}",
            headers=_browser_headers("hedong"),
            json={"sections": {**det10["sections"], "本月工作计划": "已手工填写计划"}, "tables": det10["tables"]},
        ).status_code == 200

        r_adj = client.put(
            "/api/supervision/mreport/participants",
            headers=_browser_headers("yikedeng"),
            json={"month": "2026-07", "dept_ids": [20]},
        )
        assert r_adj.status_code == 200
        assert "技术发展部" in r_adj.json()["skipped_edited_depts"]

        r_rm20 = client.put(
            "/api/supervision/mreport/participants",
            headers=_browser_headers("yikedeng"),
            json={"month": "2026-07", "dept_ids": [10]},
        )
        assert r_rm20.status_code == 200
        assert r_rm20.json()["removed_count"] == 1
        assert r_rm20.json()["dept_count"] == 1


def test_v2511_system_settings_full_crud_categories_dict_tree_and_departments():
    """验证系统管理完整增删改：任务类别删除守卫、业务分类一二级节点整枝改名与删除、部门重命名与删除守卫。"""
    eng = _make_v25_engine()
    with _patch_env(eng), TestClient(main.app) as client:
        hdr = _browser_headers("yikedeng")

        # 1. 任务类别增、改名、删除未引用类别成功；删除已被任务引用的类别返回 409
        r_new_cat = client.post(
            "/api/supervision/categories",
            headers=hdr,
            json={"name": "临时专项测试类", "code": "LSZX", "config": {"default_freq": "monthly"}},
        )
        assert r_new_cat.status_code == 201
        cid = r_new_cat.json()["id"]
        assert client.patch(
            f"/api/supervision/categories/{cid}",
            headers=hdr,
            json={"name": "临时专项测试类-已更名"},
        ).status_code == 200
        r_del_ok = client.delete(f"/api/supervision/categories/{cid}", headers=hdr)
        assert r_del_ok.status_code == 200 and r_del_ok.json()["deleted_id"] == cid

        # 已绑定任务的类别受保护（409）
        zyh_id = next(
            c["id"] for c in client.get("/api/supervision/categories", headers=hdr).json()["categories"] if c["code"] == "ZYH"
        )
        with eng.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, assign_date, title, stage, status)"
                    " VALUES (601, :cid, 1, 1, 'G2511CAT01', '2026-07-02', '引用类别保护任务', 'active', '推进中')"
                ),
                {"cid": zyh_id},
            )
        r_del_block = client.delete(f"/api/supervision/categories/{zyh_id}", headers=hdr)
        assert r_del_block.status_code == 409

        # 2. 业务分类一/二/三级树节点级重命名与删除
        assert client.post(
            "/api/supervision/dict",
            headers=hdr,
            json={"l1_name": "测试大类A", "l2_name": "测试子类1", "l3_name": "细项甲", "sort_no": 10},
        ).status_code == 201
        assert client.post(
            "/api/supervision/dict",
            headers=hdr,
            json={"l1_name": "测试大类A", "l2_name": "测试子类1", "l3_name": "细项乙", "sort_no": 20},
        ).status_code == 201

        r_ren_l2 = client.patch(
            "/api/supervision/dict/node",
            headers=hdr,
            json={"level": "l2", "l1_name": "测试大类A", "old_l2": "测试子类1", "new_l2": "测试子类1-改"},
        )
        assert r_ren_l2.status_code == 200 and r_ren_l2.json()["updated_count"] == 2

        r_ren_l1 = client.patch(
            "/api/supervision/dict/node",
            headers=hdr,
            json={"level": "l1", "old_l1": "测试大类A", "new_l1": "测试大类A-改"},
        )
        assert r_ren_l1.status_code == 200 and r_ren_l1.json()["updated_count"] == 2

        r_del_l1 = client.request(
            "DELETE",
            "/api/supervision/dict/node",
            headers=hdr,
            json={"level": "l1", "l1_name": "测试大类A-改"},
        )
        assert r_del_l1.status_code == 200 and r_del_l1.json()["deleted_count"] == 2

        # 3. 部门新增、重命名、空闲删除成功；有角色/任务/成员引用的部门删除返回 409
        r_new_dept = client.post(
            "/api/admin/departments",
            headers=hdr,
            json={"name": "临时专班测试中心"},
        )
        assert r_new_dept.status_code == 201
        did = r_new_dept.json()["id"]
        assert client.patch(
            f"/api/admin/departments/{did}",
            headers=hdr,
            json={"name": "临时专班测试中心-已更名"},
        ).status_code == 200
        # 若该部门绑了 dept_roles（如部门负责人），不可静默删掉，必须拦阻 409
        assert client.put(
            f"/api/admin/departments/{did}/roles",
            headers=hdr,
            json={"head": "hedong"},
        ).status_code == 200
        assert client.delete(f"/api/admin/departments/{did}", headers=hdr).status_code == 409
        assert client.put(
            f"/api/admin/departments/{did}/roles",
            headers=hdr,
            json={"head": None, "admin": None, "leader": None},
        ).status_code == 200
        r_del_dept = client.delete(f"/api/admin/departments/{did}", headers=hdr)
        assert r_del_dept.status_code == 200 and r_del_dept.json()["deleted_id"] == did

        # 部门 10 有归口成员，禁止误删（409）
        assert client.delete("/api/admin/departments/10", headers=hdr).status_code == 409

        # 非法 JSON 体请求 dict/node 返回 400 而非 500
        assert client.patch("/api/supervision/dict/node", headers=hdr, content=b"not-json").status_code == 400
        assert client.patch("/api/supervision/dict/node", headers=hdr, json=["bad"]).status_code == 400

        # 全无效 dept_ids 发起月报必须返回 400，不得建空期次
        assert client.post(
            "/api/supervision/mreport/initiate",
            headers=hdr,
            json={"month": "2026-08", "dept_ids": [999999]},
        ).status_code == 400


def test_v2511_frontend_style2_mreport_tree_and_batch_picker_contracts():
    """验证前端 v2.5.11 源码契约：款式 ② 无「截至当前」、宽幅可拖拽单一协同月报、展开一二三级业务分类、批量处理内置筛选勾选与精简去冗余。"""
    src_root = REPO_ROOT / "plugin" / "dsh-web-supervision" / "src"

    strip_src = (src_root / "shared" / "CycleOverviewStrip.jsx").read_text(encoding="utf-8")
    assert "sup-cycle-bridge" in strip_src
    assert "截至当前" not in strip_src

    mr_view_src = (src_root / "features" / "mreport" / "MReportView.jsx").read_text(encoding="utf-8")
    assert "sup-mr-dept-picker" in mr_view_src
    assert "sup-mr-uninitiated-state" in mr_view_src
    assert "/mreport/participants" in mr_view_src

    mr_ed_src = (src_root / "features" / "mreport" / "MReportEditor.jsx").read_text(encoding="utf-8")
    assert "sup-mr-drawer-resizer" in mr_ed_src
    assert "sup-mr-paired-workbench" in mr_ed_src
    assert "sup-mr-toggle-ref-btn" in mr_ed_src
    assert "Word 版式预览" not in mr_ed_src
    assert "sup-mr-left-mode" not in mr_ed_src

    tpl_src = (src_root / "features" / "mreport" / "TemplateSection.jsx").read_text(encoding="utf-8")
    assert "周报模板" not in tpl_src
    assert "配合重点工作开展情况表" not in tpl_src

    ov_src = (src_root / "features" / "task" / "sections" / "OverviewSection.jsx").read_text(encoding="utf-8")
    assert "一级分类" in ov_src and "二级分类" in ov_src and "三级分类" in ov_src
    assert "业务分类" not in ov_src

    dict_src = (src_root / "features" / "admin" / "DictConfigPanel.jsx").read_text(encoding="utf-8")
    assert "sup-dict-tree" in dict_src
    assert "/dict/node" in dict_src

    cat_src = (src_root / "features" / "admin" / "CategoryConfigPanel.jsx").read_text(encoding="utf-8")
    assert "sup-cat-edit-" in cat_src and "sup-cat-del-" in cat_src

    org_src = (src_root / "features" / "admin" / "OrgAdminView.jsx").read_text(encoding="utf-8")
    assert "sup-admin-dept-edit-" in org_src and "sup-admin-dept-more-" in org_src
    assert "sup-admin-inspectors" not in org_src

    batch_src = (src_root / "features" / "ledger" / "BatchProcessDrawer.jsx").read_text(encoding="utf-8")
    assert "sup-batch-search" in batch_src
    assert "sup-batch-dept-select" in batch_src
    assert "sup-batch-select-all" in batch_src
    assert "sup-batch-task-chk-" in batch_src


def test_v2514_executor_link_candidates_allows_assigned_branch_dept():
    """回归：执行人档案部门名（如全称）与被指派主办支线部门（如简称）不一致时，检索该支线部门关联候选必须返回 200，同时继续拦阻无关第三部门 403。"""
    eng = _make_v25_engine()
    with eng.begin() as conn:
        cat_id = int(conn.execute(text("SELECT id FROM sup_categories WHERE code = 'ZYH' LIMIT 1")).scalar())
        conn.execute(text("INSERT INTO departments (id, name, enabled) VALUES (301, '调控中心', 1)"))
        conn.execute(text("INSERT INTO departments (id, name, enabled) VALUES (302, '财务资产部', 1)"))
        # 用户 chenlu 档案归口在其他部门，但被指派为任务 701 在部门 301（调控中心）的执行人
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, assign_date, title, stage, status)"
                " VALUES (701, :cid, 1, 1, 'T-701', '2026-12-17', '通信运行方式任务A', 'active', '推进中'),"
                "        (702, :cid, 2, 2, 'T-702', '2026-12-17', '调控中心同类任务B', 'active', '推进中'),"
                "        (703, :cid, 3, 3, 'T-703', '2026-12-17', '财务无关任务C', 'active', '推进中')"
            ),
            {"cid": cat_id},
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id, kind, executor, line_status)"
                " VALUES (701, 301, 'resp', 'chenlu', 'active'),"
                "        (702, 301, 'resp', 'other_exec', 'active'),"
                "        (703, 302, 'resp', 'fin_exec', 'active')"
            )
        )

    with _patch_env(eng), TestClient(main.app) as client:
        hdr = _browser_headers("chenlu")
        r_ok = client.get("/api/supervision/tasks/701/link-candidates?dept_id=301", headers=hdr)
        assert r_ok.status_code == 200, r_ok.text
        ids = [item["id"] for item in r_ok.json().get("items") or []]
        assert 702 in ids and 703 not in ids

        r_deny = client.get("/api/supervision/tasks/701/link-candidates?dept_id=302", headers=hdr)
        assert r_deny.status_code == 403


def test_v2515_dept_merge_alias_normalization_and_batch_leaders():
    """v2.5.15：重复部门原子合并（任务/月报融合/岗位补齐/冲突约束防碰撞/自动登记别名）、防再次分裂及批量设置任务领导与撤回。"""
    import json as _json

    eng = _make_v25_engine()
    with eng.begin() as conn:
        cat_id = int(conn.execute(text("SELECT id FROM sup_categories WHERE code = 'ZYH' LIMIT 1")).scalar())
        conn.execute(text("INSERT INTO departments (id, name, enabled) VALUES (401, '调控中心', 1)"))
        conn.execute(
            text(
                "INSERT INTO departments (id, name, enabled)"
                " VALUES (402, '调度控制（网安）（保密检查检测）中心', 1)"
            )
        )
        conn.execute(text("INSERT INTO dept_roles (dept_id, role, username) VALUES (401, 'leader', 'daicheng')"))
        conn.execute(text("INSERT INTO dept_roles (dept_id, role, username) VALUES (402, 'head', 'duanli')"))
        conn.execute(text("INSERT INTO dept_roles (dept_id, role, username) VALUES (402, 'leader', 'zhengyuanbing')"))
        conn.execute(
            text(
                "INSERT INTO user_departments (username, dept_id) VALUES ('caowenzhong', 402)"
                " ON CONFLICT (username) DO UPDATE SET dept_id = 402"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_members (username, display_name, dept_tag, roles)"
                " VALUES ('caowenzhong', '曹文中', '调度控制（网安）（保密检查检测）中心', '[\"executor\"]')"
                " ON CONFLICT (username) DO UPDATE SET dept_tag = EXCLUDED.dept_tag, roles = EXCLUDED.roles"
            )
        )
        # 两条任务：801 在 401，802 在 402（且 801 在两部门均存在同周 open 报送与支线以测试碰撞无异常）
        conn.execute(
            text(
                "INSERT INTO sup_tasks (id, category_id, seq, seq_no, code, assign_date, title, stage, status, dept_id, issue_leader, issue_leaders)"
                " VALUES (801, :cid, 1, 1, 'T-801', '2026-12-10', '调控中心任务一', 'active', '推进中', 401, 'zhangjinming', '[\"zhangjinming\"]'),"
                "        (802, :cid, 2, 2, 'T-802', '2026-12-11', '调控中心任务二', 'active', '推进中', 402, 'zhangjinming', '[\"zhangjinming\"]')"
            ),
            {"cid": cat_id},
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_depts (task_id, dept_id, kind, executor, lead_leader, lead_leaders, line_status)"
                " VALUES (801, 401, 'resp', 'hedong', 'daicheng', '[\"daicheng\"]', 'active'),"
                "        (801, 402, 'coop', '', '', '[]', 'active'),"
                "        (802, 402, 'resp', 'caowenzhong', '', '[]', 'active')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_reports (task_id, dept_id, period_kind, period_start, period_end, status, progress_note)"
                " VALUES (801, 401, 'week', '2026-12-14', '2026-12-20', 'open', '已填写进展'),"
                "        (801, 402, 'week', '2026-12-14', '2026-12-20', 'open', '')"
            )
        )
        # 同月双份月报冲突（401 已填 1 条，402 空白）
        conn.execute(
            text(
                "INSERT INTO sup_mreport_issues (id, month, period_type, closed)"
                " VALUES (91, '2026-12', 'monthly', 0)"
            )
        )
        t401 = _json.dumps(
            [{"name": "表2", "role_kind": "resp", "rows": [{"_code": "T-801", "col5": "进展90%"}]}],
            ensure_ascii=False,
        )
        t402 = _json.dumps(
            [{"name": "表2", "role_kind": "resp", "rows": [{"_code": "T-802", "col5": ""}]}],
            ensure_ascii=False,
        )
        conn.execute(
            text(
                "INSERT INTO sup_mreports (id, issue_id, dept_id, status, sections, tables, collab_id, collab_rev, updated_by)"
                " VALUES (901, 91, 401, 'draft', '{}', :t401, 'clb_old_1', 1, ''),"
                "        (902, 91, 402, 'draft', '{}', :t402, 'clb_old_2', 1, '')"
            ),
            {"t401": t401, "t402": t402},
        )

    with _patch_env(eng), TestClient(main.app) as client:
        insp_hdr = _browser_headers("yikedeng")
        # 1. 合并 402 -> 401
        r_merge = client.post(
            "/api/admin/departments/402/merge",
            headers=insp_hdr,
            json={"target_dept_id": 401},
        )
        assert r_merge.status_code == 200, r_merge.text
        md = r_merge.json()
        assert md["ok"] is True
        assert md["target_name"] == "调控中心"
        assert md["merged"]["branches"] == 1
        assert md["merged"]["branches_deduped"] == 1
        assert md["merged"]["mreports_merged"] == 1
        assert md["merged"]["roles_filled"] == 1

        with eng.connect() as conn:
            # 402 已删，401 保留
            assert conn.execute(text("SELECT COUNT(*) FROM departments WHERE id = 402")).scalar() == 0
            # 岗位补齐 head=duanli，且不覆盖原有 leader=daicheng
            roles_401 = {
                r.role: r.username
                for r in conn.execute(text("SELECT role, username FROM dept_roles WHERE dept_id = 401")).all()
            }
            assert roles_401.get("head") == "duanli"
            assert roles_401.get("leader") == "daicheng"
            # 成员归口已规范为 调控中心
            assert (
                conn.execute(text("SELECT dept_tag FROM sup_members WHERE username = 'caowenzhong'")).scalar()
                == "调控中心"
            )
            assert (
                conn.execute(text("SELECT dept_id FROM user_departments WHERE username = 'caowenzhong'")).scalar()
                == 401
            )
            # 月报仅剩 1 份，且附表已融合 T-801 与 T-802 两条任务、collab_id 已清空待重建
            mrs = conn.execute(text("SELECT id, tables, collab_id FROM sup_mreports WHERE issue_id = 91")).mappings().all()
            assert len(mrs) == 1
            assert str(mrs[0]["collab_id"] or "") == ""
            all_codes = {
                row.get("_code")
                for tb in _json.loads(mrs[0]["tables"] or "[]")
                for row in (tb.get("rows") or [])
            }
            assert {"T-801", "T-802"} <= all_codes

        # 2. 别名已生效：再用全称创建部门应 409，导入成员全称自动归一化不新建重复部门
        r_dup = client.post(
            "/api/admin/departments",
            headers=insp_hdr,
            json={"name": "调度控制（网安）（保密检查检测）中心"},
        )
        assert r_dup.status_code == 409, r_dup.text

        r_up = client.put(
            "/api/admin/members/chenlu",
            headers=insp_hdr,
            json={"dept_tag": "调度控制（网安）（保密检查检测）中心", "roles": ["executor"]},
        )
        assert r_up.status_code == 200, r_up.text
        with eng.connect() as conn:
            assert (
                conn.execute(text("SELECT dept_tag FROM sup_members WHERE username = 'chenlu'")).scalar()
                == "调控中心"
            )
            assert (
                conn.execute(
                    text("SELECT COUNT(*) FROM departments WHERE name LIKE '调度控制%'")
                ).scalar()
                == 0
            )

        # 3. 批量设置周月会任务领导 + 一键撤回
        r_bl = client.post(
            "/api/supervision/tasks/batch-leaders",
            headers=insp_hdr,
            json={
                "task_ids": [801, 802],
                "issue_leaders": ["daicheng"],
                "lead_leaders": ["daicheng", "zhengyuanbing"],
            },
        )
        assert r_bl.status_code == 200, r_bl.text
        bl_data = r_bl.json()
        assert bl_data["updated_tasks"] == 2
        rev_id = bl_data["revision_id"]
        assert rev_id

        with eng.connect() as conn:
            for tid in (801, 802):
                t_row = conn.execute(
                    text("SELECT issue_leader, issue_leaders FROM sup_tasks WHERE id = :id"),
                    {"id": tid},
                ).mappings().first()
                assert t_row["issue_leader"] == "daicheng"
                assert _json.loads(t_row["issue_leaders"]) == ["daicheng"]
                d_row = conn.execute(
                    text("SELECT lead_leader, lead_leaders FROM sup_task_depts WHERE task_id = :id AND kind = 'resp'"),
                    {"id": tid},
                ).mappings().first()
                # 自动去重掉已选为下达领导的 daicheng，仅保留 zhengyuanbing
                assert d_row["lead_leader"] == "zhengyuanbing"
                assert _json.loads(d_row["lead_leaders"]) == ["zhengyuanbing"]

        r_rb = client.post(
            f"/api/supervision/ledger/revisions/{rev_id}/rollback",
            headers=insp_hdr,
            json={},
        )
        assert r_rb.status_code == 200, r_rb.text
        with eng.connect() as conn:
            t801 = conn.execute(
                text("SELECT issue_leader FROM sup_tasks WHERE id = 801")
            ).scalar()
            d801 = conn.execute(
                text("SELECT lead_leader FROM sup_task_depts WHERE task_id = 801 AND kind = 'resp'")
            ).scalar()
            assert t801 == "zhangjinming"
            assert d801 == "daicheng"
