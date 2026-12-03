"""单元测试：场景自闭环「督办助手」图文帮助知识库（/help/docs、/help/assets/*、/help/qa）与 1.0.6 前端/速查指南契约。"""

import asyncio
import json
import os
import sys
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import docx
from sqlalchemy import create_engine, text

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_DIR = REPO_ROOT / "service"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

os.environ.setdefault("JUPYTERHUB_API_URL", "http://hub:8081/hub/api")
os.environ.setdefault("DSH_PUBLIC_ORIGIN", "https://localhost:8443")
os.environ.setdefault("DSH_SUPERVISION_API_TOKEN", "unit-test-token")
os.environ.setdefault("DSH_PLATFORM_SECRET", "unit-test-secret")
os.environ.setdefault("DSH_PLATFORM_INTERNAL_URL", "http://127.0.0.1:59998")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DSH_SUPERVISION_SCHEDULER", "0")

from app import auth_org, db, help_kb  # noqa: E402
from app.llm import LLMServiceError  # noqa: E402


class _FakeReq:
    def __init__(self, *, method="GET", json_body=None, query_params=None, headers=None, cookies=None):
        self.method = method
        self._json = json_body
        self.query_params = query_params or {}
        self.headers = headers or {}
        self.cookies = cookies or {}

    async def json(self):
        if self._json is None:
            raise ValueError("empty body")
        return self._json


def _make_scope_engine():
    eng = create_engine("sqlite:///:memory:")
    with eng.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE departments ("
                " id INTEGER PRIMARY KEY, name TEXT, isc_org_id TEXT DEFAULT '',"
                " enabled BOOLEAN DEFAULT 1, sort_no INTEGER DEFAULT 1)"
            )
        )
        conn.execute(text("CREATE TABLE dept_roles (dept_id INTEGER, role TEXT, username TEXT)"))
        conn.execute(text("CREATE TABLE user_departments (username TEXT, dept_id INTEGER)"))
        conn.execute(text("CREATE TABLE platform_roles (role TEXT, username TEXT)"))
        conn.execute(
            text("CREATE TABLE sup_settings (key TEXT PRIMARY KEY, value TEXT, updated_by TEXT, updated_at TEXT)")
        )
        conn.execute(
            text(
                "INSERT INTO sup_settings (key, value) VALUES"
                " ('scope_org_id', 'org-ict'),"
                " ('scope_org_name', '信息通信分公司')"
            )
        )
        conn.execute(
            text("INSERT INTO departments (id, name, isc_org_id, enabled) VALUES (10, '技术发展部', 'org-tech', 1)")
        )
        conn.execute(text("INSERT INTO user_departments (username, dept_id) VALUES ('emp_zhang', 10)"))
    return eng


def _patch_scope_env(eng, *, username: str | None, source: str = "browser"):
    stack = ExitStack()
    for mod in (db, auth_org):
        if hasattr(mod, "engine"):
            stack.enter_context(patch.object(mod, "engine", eng))
    stack.enter_context(patch.object(auth_org, "_is_admin", return_value=False))
    stack.enter_context(
        patch.object(
            auth_org,
            "_platform_directory",
            return_value={
                "orgs": [
                    {"bizorg_id": "org-ict", "parent_bizorg_id": ""},
                    {"bizorg_id": "org-tech", "parent_bizorg_id": "org-ict"},
                    {"bizorg_id": "org-outside", "parent_bizorg_id": ""},
                ],
                "users": [
                    {"username": "emp_zhang", "bizorg_id": "org-tech", "enabled": True},
                    {"username": "outside_user", "bizorg_id": "org-outside", "enabled": True},
                ],
            },
        )
    )
    stack.enter_context(
        patch.object(
            auth_org,
            "_users_directory",
            return_value={"emp_zhang": True, "outside_user": True},
        )
    )
    ident_val = (username, source) if username else (None, None)
    stack.enter_context(patch.object(auth_org, "_identify", return_value=ident_val))
    return stack


def test_help_docs_four_role_cards_and_ten_faqs():
    """验证 /help/docs 返回完整 4 类角色速查卡与 10 条高频排障 FAQ，且配图 URL 均对齐 /services/supervision 同源前缀。"""
    eng = _make_scope_engine()
    with _patch_scope_env(eng, username="emp_zhang"):
        res = help_kb.sup_help_docs(_FakeReq())

    assert res["ok"] is True
    cards = res["cards"]
    assert [c["id"] for c in cards] == ["executor", "dept_head", "leader", "inspector"]
    assert set(res["cards_by_role"].keys()) == {"executor", "dept_head", "leader", "inspector"}

    for card in cards:
        assert card["title"]
        assert card["audience"]
        assert card["home_view"]
        assert 3 <= len(card["steps"]) <= 4
        assert len(card["rules"]) >= 3
        assert len(card["images"]) >= 2
        for img in card["images"]:
            assert img["url"].startswith("/services/supervision/api/supervision/help/assets/")
            assert (help_kb.HELP_ASSETS_DIR / img["filename"]).is_file()

    faqs = res["faq"]
    assert len(faqs) == 10
    for fq in faqs:
        assert fq["question"]
        assert fq["answer"]
        for img in fq.get("images") or []:
            assert img["url"].startswith("/services/supervision/api/supervision/help/assets/")
            assert (help_kb.HELP_ASSETS_DIR / img["filename"]).is_file()


def test_help_assets_serve_png_and_block_traversal():
    """验证 /help/assets/*.png 返回 200 image/png + 安全响应头，且严格拦截 ../ 与非法文件名。"""
    eng = _make_scope_engine()
    png_files = sorted(help_kb.HELP_ASSETS_DIR.glob("*.png"))
    assert 10 <= len(png_files) <= 12

    with _patch_scope_env(eng, username="emp_zhang"):
        for pf in png_files:
            resp = help_kb.sup_help_asset(pf.name, _FakeReq())
            assert resp.status_code == 200
            assert resp.media_type == "image/png"
            assert resp.body[:8] == b"\x89PNG\r\n\x1a\n"
            assert resp.headers.get("Cache-Control") == "private, max-age=3600"
            assert resp.headers.get("X-Content-Type-Options") == "nosniff"

        for malicious in (
            "../main.py",
            "../../etc/passwd",
            "..%2fmain.py",
            "sub/executor_home.png",
            ".hidden.png",
            "UPPERCASE.png",
            "executor_home.svg",
            "executor_home.png.bak",
            "",
        ):
            bad_resp = help_kb.sup_help_asset(malicious, _FakeReq())
            assert bad_resp.status_code == 400

        missing_resp = help_kb.sup_help_asset("valid_name_but_missing.png", _FakeReq())
        assert missing_resp.status_code == 404


def test_help_qa_relevance_whitelist_and_fail_loud():
    """验证 /help/qa 关键词相关性检索、图片白名单过滤（剔除模型臆造图与外链）、Fail-Loud 错误直透与写源保护。"""
    eng = _make_scope_engine()
    captured = []

    def _mock_llm(sys_p, user_p, **_kw):
        captured.append((sys_p, json.loads(user_p)))
        return {
            "answer": (
                "1. 打开任务详情抽屉，点击 **撤回重填** 按钮即可修改。\n"
                "![在途撤回卡片](/services/supervision/api/supervision/help/assets/executor_withdraw_card.png)\n"
                "![简称合法图](executor_report_drawer.png)\n"
                "![模型臆造不存在图](/services/supervision/api/supervision/help/assets/non_existent_fake_99.png)\n"
                "![外部危险链接](https://evil.example.com/executor_home.png)\n"
                "![路径穿越图](/services/supervision/api/supervision/help/assets/../main.py)"
            ),
            "related_cards": ["executor", "invalid_role_xyz"],
        }

    with (
        _patch_scope_env(eng, username="emp_zhang"),
        patch.object(help_kb, "call_gateway_json", side_effect=_mock_llm),
    ):
        qa_res = asyncio.run(
            help_kb.sup_help_qa(
                _FakeReq(
                    method="POST",
                    headers={"origin": "https://localhost:8443"},
                    json_body={"question": "填报提交错了怎么撤回重填？", "history": []},
                )
            )
        )

    assert qa_res["ok"] is True
    ans = qa_res["answer"]
    assert "/services/supervision/api/supervision/help/assets/executor_withdraw_card.png" in ans
    assert "/services/supervision/api/supervision/help/assets/executor_report_drawer.png" in ans
    assert "non_existent_fake_99.png" not in ans
    assert "evil.example.com" not in ans
    assert "../main.py" not in ans
    assert qa_res["related_cards"] == ["executor"]
    assert captured[-1][1]["knowledge_sections"][0]["id"] == "sec-withdraw"

    # Fail-Loud：大模型超时直接返回可读错误与 retryable=True，绝不静默拼凑假回答
    with (
        _patch_scope_env(eng, username="emp_zhang"),
        patch.object(
            help_kb,
            "call_gateway_json",
            side_effect=LLMServiceError("大模型推理响应超时（>60s），请点击「重试」再次发起。", status_code=504),
        ),
    ):
        err_resp = asyncio.run(
            help_kb.sup_help_qa(_FakeReq(method="POST", json_body={"question": "周月报怎么导出？"}))
        )
    assert err_resp.status_code == 504
    err_data = json.loads(err_resp.body)
    assert err_data["retryable"] is True
    assert "重试" in err_data["error"]

    # 跨站 Origin 与非浏览器实例令牌通道严格拦截 403
    with _patch_scope_env(eng, username="emp_zhang"):
        csrf_resp = asyncio.run(
            help_kb.sup_help_qa(
                _FakeReq(
                    method="POST",
                    headers={"origin": "https://csrf-attacker.example.com"},
                    json_body={"question": "怎么撤回？"},
                )
            )
        )
        assert csrf_resp.status_code == 403

    with _patch_scope_env(eng, username="emp_zhang", source="instance"):
        inst_resp = asyncio.run(
            help_kb.sup_help_qa(_FakeReq(method="POST", json_body={"question": "怎么撤回？"}))
        )
        assert inst_resp.status_code == 403


def test_help_endpoints_enforce_scope_403_and_unauth_401():
    """验证组织范围外账号访问 3 个帮助接口全部严格返回 403，未登录返回 401。"""
    eng = _make_scope_engine()

    with _patch_scope_env(eng, username="outside_user"):
        r_docs = help_kb.sup_help_docs(_FakeReq())
        r_asset = help_kb.sup_help_asset("executor_home.png", _FakeReq())
        r_qa = asyncio.run(help_kb.sup_help_qa(_FakeReq(method="POST", json_body={"question": "怎么填报？"})))
        assert r_docs.status_code == 403
        assert r_asset.status_code == 403
        assert r_qa.status_code == 403

    with _patch_scope_env(eng, username=None):
        u_docs = help_kb.sup_help_docs(_FakeReq())
        u_asset = help_kb.sup_help_asset("executor_home.png", _FakeReq())
        u_qa = asyncio.run(help_kb.sup_help_qa(_FakeReq(method="POST", json_body={"question": "怎么填报？"})))
        assert u_docs.status_code == 401
        assert u_asset.status_code == 401
        assert u_qa.status_code == 401


def test_frontend_drawer_and_printable_quickstart_deliverables():
    """验证前端 1.0.6 督办助手全角色开放契约与可打印《督办分角色快速上手指南》双格式交付物。"""
    roles_src = (REPO_ROOT / "plugin/dsh-web-supervision/src/app/useRoles.js").read_text(encoding="utf-8")
    panel_src = (REPO_ROOT / "plugin/dsh-web-supervision/src/app/Panel.jsx").read_text(encoding="utf-8")
    drawer_src = (REPO_ROOT / "plugin/dsh-web-supervision/src/features/cockpit/QaDrawer.jsx").read_text(encoding="utf-8")

    assert "canHelp: true" in roles_src
    assert "defaultHelpCard" in roles_src
    assert "roleProfile.canHelp" in panel_src
    assert "督办助手" in panel_src
    for marker in ("功能使用指南", "分角色速查卡", "台账智能问数", "sup-help-shot-modal", "/help/docs", "/help/qa"):
        assert marker in drawer_src

    md_path = REPO_ROOT / "docs" / "督办分角色快速上手指南.md"
    docx_path = REPO_ROOT / "docs" / "督办分角色快速上手指南.docx"
    assert md_path.is_file() and md_path.stat().st_size > 4000
    assert docx_path.is_file() and docx_path.stat().st_size > 100_000

    doc = docx.Document(str(docx_path))
    assert len(doc.inline_shapes) >= 12
    assert len(doc.tables) >= 6
