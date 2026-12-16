"""生产级全量审计加固单元测试（覆盖 P0/P1/P2 全部硬门禁）：
1. LLM 思考模型 `<think>` 剥离、`choices=[None]`/list content/空 content+`reasoning_content`+`finish_reason=length`、
   `DSH_LLM_REASONING_EFFORT` 默认不注入及 400/422 跨语言去参重试、有界 `DSH_LLM_READ_TIMEOUT` 与精确路径直连；
2. 上传大小上限 `SUP_MAX_UPLOAD_MB`（413）覆盖导入、考核、Word 模板/导入、分类词库与成员导入；
3. Excel `max_row=1_048_576` 空格式行炸弹防护与 `wb.close()` 释放；
4. `_SafeGZipMiddleware` 跳过已压缩二进制与 SSE、仅压缩可压缩文本/JSON；
5. `doc_extract` `/vision/ocr` 单份 `content_base64` 发送不翻倍、422 回退单份 `image_base64`；
6. 统一最全字段导出（`ledger_sync.build_unified_ledger_workbook`）替代已清退的通报绿底导出；
7. `help_kb.sup_help_qa` 系统提示词动态使用 `HELP_ASSET_URL_PREFIX`（受管应用模式不误剥截图）；
8. `ai_assist.sup_mreport_ai_draft` 与 `mreports.sup_mreport_import_docx` 并发乐观锁 `AND version = :old_ver` 返回 409；
9. `mreports.sup_mreport_templates` 仅查元数据不拉 `docx_data`、`auth_org` per-engine `sa.inspect` 缓存、
   SQLite WAL + busy_timeout、同步路由代理与有界 QC 线程池、前端附件限流与 Blob 30s 释放。
"""

from __future__ import annotations

import asyncio
import base64
import gzip
import inspect
import io
import json
import os
import sys
import zipfile
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
import sqlalchemy as sa
from openpyxl import Workbook, load_workbook
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_DIR = REPO_ROOT / "service"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

os.environ.setdefault("JUPYTERHUB_API_URL", "http://127.0.0.1:59997/hub/api")
os.environ.setdefault("DSH_PUBLIC_ORIGIN", "http://127.0.0.1:31081")
os.environ.setdefault("DSH_SUPERVISION_API_TOKEN", "test-hardening-token")
os.environ.setdefault("DSH_PLATFORM_SECRET", "test-hardening-secret")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DSH_SUPERVISION_SCHEDULER", "0")
os.environ.setdefault("DSH_SUPERVISION_TEST_HOOKS", "1")

from app import (  # noqa: E402
    ai_assist,
    auth_org,
    categories,
    db,
    doc_extract,
    help_kb,
    llm,
    main,
    mreport_merge,
    mreports,
    reports,
    tasks_flow,
    xlsx_norm,
)


class _ChunkUpload:
    def __init__(self, filename: str, content: bytes, content_type: str = "application/octet-stream"):
        self.filename = filename
        self._buf = io.BytesIO(content)
        self.content_type = content_type

    async def read(self, size: int = -1) -> bytes:
        return self._buf.read(size)


class _FakeReq:
    def __init__(
        self,
        *,
        method: str = "POST",
        json_body=None,
        form_data: dict | None = None,
        query_params: dict | None = None,
        headers: dict | None = None,
    ):
        self.method = method
        self._json = json_body
        self._form = form_data or {}
        self.query_params = query_params or {}
        base_headers = {"origin": "http://127.0.0.1:31081", "host": "127.0.0.1:31081"}
        if form_data is not None:
            base_headers["content-type"] = "multipart/form-data; boundary=---h"
        elif json_body is not None:
            base_headers["content-type"] = "application/json"
        if headers:
            base_headers.update(headers)
        self.headers = base_headers
        self.cookies = {}

    async def json(self):
        if self._json is None:
            raise ValueError("no json")
        return self._json

    async def form(self):
        return self._form


# ---------------------------------------------------------------------------
# 1. LLM 思考模型、<think> 剥离、422 重试、有界读取超时与精确路径
# ---------------------------------------------------------------------------


def test_llm_think_strip_list_content_and_malformed_choices(monkeypatch):
    monkeypatch.setenv("DSH_LLM_BASE_URL", "http://mock-llm/v1")
    monkeypatch.setenv("DSH_LLM_API_KEY", "sk-test")
    monkeypatch.delenv("DSH_LLM_REASONING_EFFORT", raising=False)
    monkeypatch.delenv("DSH_LLM_TIMEOUT", raising=False)
    monkeypatch.setenv("DSH_LLM_READ_TIMEOUT", "95")

    # (a) _extract_json_value 先剥离 <think> 内干扰大括号后再提取真实 JSON
    raw_think = '<think>分析如下：假设临时对象 {"fake": 1} 不对</think>\n{"answer": "ok", "count": 3}'
    assert llm._extract_json_value(raw_think, dict) == {"answer": "ok", "count": 3}

    # (b) content 为 list-of-parts（含 thinking 块）+ <think> 剥离 + 默认不传 reasoning_effort + read=95s
    captured = {}

    def _post_parts(url, *, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["json"] = json
        captured["timeout"] = timeout
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": [
                                {"type": "thinking", "text": "内部思考 {bad}"},
                                {"type": "text", "text": '<think>再想一下</think>{"ok": true}'},
                            ]
                        },
                        "finish_reason": "stop",
                    }
                ]
            },
        )

    with patch.object(httpx, "post", side_effect=_post_parts):
        parsed = llm.call_gateway_json("sys", "usr")
    assert parsed == {"ok": True}
    assert "reasoning_effort" not in captured["json"]
    assert isinstance(captured["timeout"], httpx.Timeout) and captured["timeout"].read == 95.0

    # (c) choices=[None] 不抛 AttributeError/500，清晰抛 LLMServiceError(502)
    with patch.object(httpx, "post", return_value=httpx.Response(200, json={"choices": [None]})):
        with pytest.raises(llm.LLMServiceError) as exc1:
            llm.call_gateway_text("sys", "usr")
        assert exc1.value.status_code == 502

    # (d) 空 content + reasoning_content + finish_reason=length 清晰提示思考链超长
    with patch.object(
        httpx,
        "post",
        return_value=httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"content": "", "reasoning_content": "很长很长的思考..."},
                        "finish_reason": "length",
                    }
                ]
            },
        ),
    ):
        with pytest.raises(llm.LLMServiceError) as exc2:
            llm.call_gateway_text("sys", "usr")
        assert exc2.value.status_code == 502
        assert "finish_reason=length" in exc2.value.message


def test_llm_reasoning_effort_422_retry_and_exact_path_urls(monkeypatch):
    monkeypatch.setenv("DSH_LLM_API_KEY", "sk-test")
    monkeypatch.setenv("DSH_LLM_REASONING_EFFORT", "minimal")

    # Exact-path URL resolution checks
    assert llm._resolve_chat_completions_url("http://gw:4000") == "http://gw:4000/chat/completions"
    assert llm._resolve_chat_completions_url("http://gw:4000/v1") == "http://gw:4000/v1/chat/completions"
    assert (
        llm._resolve_chat_completions_url("http://platform:8000/api/open/v1/llm/v1/")
        == "http://platform:8000/api/open/v1/llm/v1/chat/completions"
    )
    assert (
        llm._resolve_chat_completions_url("http://gw:4000/v1/chat/completions")
        == "http://gw:4000/v1/chat/completions"
    )
    assert (
        llm._resolve_chat_completions_url("https://gw.internal/custom/inference/chat")
        == "https://gw.internal/custom/inference/chat"
    )

    # HTTP 422 with Chinese-only error body still triggers stripping reasoning_effort retry
    monkeypatch.setenv("DSH_LLM_BASE_URL", "https://gw.internal/custom/inference/chat")
    seen: list[tuple[str, dict]] = []

    def _post_422(url, *, headers=None, json=None, timeout=None):
        seen.append((url, dict(json or {})))
        if "reasoning_effort" in (json or {}):
            return httpx.Response(422, text='{"error":"参数校验未通过"}')
        return httpx.Response(200, json={"choices": [{"message": {"content": "回答完成"}}]})

    with patch.object(httpx, "post", side_effect=_post_422):
        txt = llm.call_gateway_text("sys", "usr")
    assert txt == "回答完成"
    assert len(seen) == 2
    assert seen[0][0] == "https://gw.internal/custom/inference/chat"
    assert seen[0][1].get("reasoning_effort") == "minimal"
    assert "reasoning_effort" not in seen[1][1]


# ---------------------------------------------------------------------------
# 2. Excel max_row=1_048_576 空格式列炸弹防护与 wb.close()
# ---------------------------------------------------------------------------


def _build_bomb_xlsx_bytes(headers: list[str], rows: list[list], *, inflated_dim: str = "A1:XFD1048576") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    raw = io.BytesIO()
    wb.save(raw)
    wb.close()

    # 将 sheet1.xml 中的 <dimension ref="..."/> 篡改为 1_048_576 行 × 16_384 列炸弹
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw.getvalue()), "r") as zin, zipfile.ZipFile(
        out, "w", compression=zipfile.ZIP_DEFLATED
    ) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                xml = data.decode("utf-8")
                import re

                xml = re.sub(r'<dimension ref="[^"]+"', f'<dimension ref="{inflated_dim}"', xml, count=1)
                data = xml.encode("utf-8")
            zout.writestr(item, data)
    return out.getvalue()


def test_excel_bomb_guards_and_close_across_readers(monkeypatch):
    monkeypatch.setenv("SUP_XLSX_MAX_ROWS", "500")
    monkeypatch.setenv("SUP_XLSX_MAX_COLS", "50")
    monkeypatch.setenv("SUP_XLSX_MAX_EMPTY_STREAK", "20")

    # 1) xlsx_norm.normalize_xlsx
    bomb_ledger = _build_bomb_xlsx_bytes(
        ["序号", "任务名称", "责任部门", "完成时限", "完成状态"],
        [[1, "电网安全专项检查", "安监部", "2026-12-30", "推进中60%"]],
    )
    sheets = xlsx_norm.normalize_xlsx(bomb_ledger)
    assert len(sheets) == 1
    assert len(sheets[0]["rows"]) == 1
    assert sheets[0]["rows"][0][1] == "电网安全专项检查"

    # 2) categories._read_dict_excel_rows (read_only + bounded + close)
    bomb_dict = _build_bomb_xlsx_bytes(
        ["Ⅰ级分类", "Ⅱ级分类", "Ⅲ级分类", "排序"],
        [["安全管理", "设备运维", "主网巡检", 10]],
    )
    dict_rows = categories._read_dict_excel_rows(bomb_dict)
    assert len(dict_rows) == 2
    assert dict_rows[1][0] == "安全管理"

    # 3) auth_org._parse_members_excel_bytes (read_only + bounded + close)
    bomb_members = _build_bomb_xlsx_bytes(
        ["账号", "姓名", "部门中心", "督办角色"],
        [["u_zhang", "张三", "综合部", "承办人"]],
    )
    parsed_members = auth_org._parse_members_excel_bytes(bomb_members)
    assert len(parsed_members) == 1
    assert parsed_members[0]["username"] == "u_zhang"

    # 4) mreport_merge._append_source_backfill_sheet_from_payload (bounded style copy + close)
    bomb_src = _build_bomb_xlsx_bytes(
        ["序号", "任务内容", "执行情况"],
        [[1, "年度任务A", "原进展"]],
    )
    dst_wb = Workbook()
    ok = mreport_merge._append_source_backfill_sheet_from_payload(
        dst_wb,
        (
            bomb_src,
            [{"extra": {"_source_row": 2}, "effective_progress": "最新回填进展"}],
        ),
    )
    assert ok is True
    ws_bf = dst_wb["源分解表回填"]
    assert ws_bf.max_row <= 10
    assert ws_bf.cell(2, 3).value == "最新回填进展"
    dst_wb.close()


# ---------------------------------------------------------------------------
# 3. SUP_MAX_UPLOAD_MB 413 限流覆盖全入口
# ---------------------------------------------------------------------------


def test_upload_cap_413_enforced_across_endpoints(monkeypatch):
    monkeypatch.setenv("SUP_MAX_UPLOAD_MB", "1")
    over_bytes = b"X" * (1024 * 1024 + 128)
    over_b64 = base64.b64encode(over_bytes).decode("ascii")

    # 1) tasks_flow.sup_import_create
    with patch.object(tasks_flow, "_require_inspector", return_value=("insp", None)):
        r1 = asyncio.run(
            tasks_flow.sup_import_create(
                _FakeReq(
                    form_data={
                        "category_id": "1",
                        "file": _ChunkUpload("big.docx", over_bytes),
                    }
                )
            )
        )
    assert r1.status_code == 413

    # 2) tasks_flow.sup_assess_create (multipart + JSON b64)
    with patch.object(tasks_flow, "_require_browser", return_value=("insp", None)), \
         patch.object(tasks_flow, "_is_inspector", return_value=True):
        r2a = asyncio.run(
            tasks_flow.sup_assess_create(
                1,
                _FakeReq(
                    form_data={
                        "note": "考核说明",
                        "file": _ChunkUpload("big.pdf", over_bytes),
                    }
                ),
            )
        )
        r2b = asyncio.run(
            tasks_flow.sup_assess_create(
                1,
                _FakeReq(
                    json_body={
                        "note": "考核说明",
                        "file_name": "big.pdf",
                        "file_data": over_b64,
                    }
                ),
            )
        )
    assert r2a.status_code == 413
    assert r2b.status_code == 413

    # 3) mreports._extract_uploaded_docx (multipart + JSON b64)
    _, _, _, r3a = asyncio.run(
        mreports._extract_uploaded_docx(
            _FakeReq(form_data={"file": _ChunkUpload("big.docx", over_bytes)})
        )
    )
    _, _, _, r3b = asyncio.run(
        mreports._extract_uploaded_docx(
            _FakeReq(json_body={"file_name": "big.docx", "file_data": over_b64})
        )
    )
    assert r3a is not None and r3a.status_code == 413
    assert r3b is not None and r3b.status_code == 413

    # 4) categories.sup_dict_import
    with patch.object(categories, "_require_inspector_or_admin", return_value=("insp", None)):
        r4 = asyncio.run(
            categories.sup_dict_import(
                _FakeReq(form_data={"file": _ChunkUpload("dict.xlsx", over_bytes)})
            )
        )
    assert r4.status_code == 413

    # 5) auth_org.admin_members_import
    with patch.object(auth_org, "_require_admin", return_value=("adm", None)):
        r5 = asyncio.run(
            auth_org.admin_members_import(
                _FakeReq(form_data={"file": _ChunkUpload("members.xlsx", over_bytes)})
            )
        )
    assert r5.status_code == 413


# ---------------------------------------------------------------------------
# 4. _SafeGZipMiddleware 跳过已压缩二进制与 SSE、正常压缩 JSON
# ---------------------------------------------------------------------------


def test_safe_gzip_middleware_skips_binary_and_sse_compresses_json():
    async def _run_asgi(content_type: str, body: bytes):
        async def inner_app(scope, receive, send):
            await send(
                {
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [
                        (b"content-type", content_type.encode("latin-1")),
                        (b"content-length", str(len(body)).encode("latin-1")),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body, "more_body": False})

        mw = main._SafeGZipMiddleware(inner_app, minimum_size=100)
        sent: list[dict] = []

        async def _recv():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def _send(msg):
            sent.append(msg)

        scope = {
            "type": "http",
            "method": "GET",
            "path": "/test",
            "headers": [(b"accept-encoding", b"gzip, deflate")],
        }
        await mw(scope, _recv, _send)
        start_msg = next(m for m in sent if m["type"] == "http.response.start")
        out_headers = {k.lower().decode(): v.decode() for k, v in start_msg["headers"]}
        out_body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
        return out_headers, out_body

    payload = b"A" * 4096
    for skip_ct in (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/zip",
        "application/pdf",
        "image/png",
        "audio/mpeg",
        "video/mp4",
        "text/event-stream; charset=utf-8",
    ):
        hdrs, out_body = asyncio.run(_run_asgi(skip_ct, payload))
        assert "content-encoding" not in hdrs, f"{skip_ct} should skip gzip"
        assert out_body == payload

    json_payload = json.dumps({"items": ["重点工作督办"] * 100}, ensure_ascii=False).encode("utf-8")
    hdrs_j, body_j = asyncio.run(_run_asgi("application/json; charset=utf-8", json_payload))
    assert hdrs_j.get("content-encoding") == "gzip"
    assert "Accept-Encoding" in hdrs_j.get("vary", "")
    assert gzip.decompress(body_j) == json_payload


# ---------------------------------------------------------------------------
# 5. doc_extract /vision/ocr 不再双份发送 Base64；xexport 直传窗口短语
# ---------------------------------------------------------------------------


def test_ocr_single_base64_field_and_briefing_direct_window_phrase(monkeypatch):
    seen_ocr_payloads: list[dict] = []

    class _Resp:
        def __init__(self, code: int, body: dict):
            self.status_code = code
            self._b = body
            self.text = json.dumps(body)

        def json(self):
            return self._b

    def _mock_post(url, *, headers=None, json=None, timeout=90):
        if url.endswith("/doc/convert"):
            return _Resp(200, {"pages": ["QUJD"]})
        if url.endswith("/vision/ocr"):
            seen_ocr_payloads.append(dict(json or {}))
            if len(seen_ocr_payloads) == 1:
                return _Resp(422, {"error": "expect image_base64"})
            return _Resp(200, {"text": "识别成功内容"})
        raise AssertionError(url)

    monkeypatch.setattr(doc_extract.httpx, "post", _mock_post)
    txt = doc_extract._ocr_via_open_gateway("scan.pdf", b"%PDF", open_url="http://plat/api/open/v1")
    assert txt == "识别成功内容"
    assert len(seen_ocr_payloads) == 2
    assert seen_ocr_payloads[0] == {"filename": "page_1.png", "content_base64": "QUJD"}
    assert "image_base64" not in seen_ocr_payloads[0]
    assert seen_ocr_payloads[1] == {"filename": "page_1.png", "image_base64": "QUJD"}
    assert "content_base64" not in seen_ocr_payloads[1]

    # 统一最全字段导出（已清退独立 briefing 导出）
    from app import ledger_sync

    xlsx_bytes = ledger_sync.build_unified_ledger_workbook(
        [{"id": 1, "category_id": 1, "code": "G0TEST000001", "title": "测试任务", "status": "推进中", "stage": "active"}],
        {1: []},
        {},
        {1: {"id": 1, "name": "周月会部署任务", "code": "ZYH", "sort_no": 1}},
        {},
    )
    wb = load_workbook(io.BytesIO(xlsx_bytes), read_only=True)
    try:
        hdrs = [c.value for c in next(wb.active.iter_rows(min_row=1, max_row=1))]
    finally:
        wb.close()
    assert hdrs == list(ledger_sync.UNIFIED_EXPORT_HEADERS)


# ---------------------------------------------------------------------------
# 6. help_kb 动态 HELP_ASSET_URL_PREFIX 提示词
# ---------------------------------------------------------------------------


def test_help_kb_system_prompt_uses_dynamic_asset_prefix(monkeypatch):
    managed_prefix = "/services/platform/apps/supervision/api/supervision/help/assets"
    monkeypatch.setattr(help_kb, "HELP_ASSET_URL_PREFIX", managed_prefix)
    patched_map = {
        fn: {**meta, "url": f"{managed_prefix}/{fn}"}
        for fn, meta in help_kb.VALID_ASSET_MAP.items()
    }
    monkeypatch.setattr(help_kb, "VALID_ASSET_MAP", patched_map)

    captured_sys: list[str] = []

    def _mock_llm(sys_p, user_p, **_kw):
        captured_sys.append(sys_p)
        return {
            "answer": f"步骤如下：\n![撤回]({managed_prefix}/executor_withdraw_card.png)",
            "related_cards": ["executor"],
        }

    with (
        patch.object(help_kb, "_require_browser", return_value=("emp_zhang", None)),
        patch.object(help_kb, "call_gateway_json", side_effect=_mock_llm),
    ):
        res = asyncio.run(
            help_kb.sup_help_qa(
                _FakeReq(json_body={"question": "怎么撤回重填？", "history": []})
            )
        )

    assert res["ok"] is True
    assert managed_prefix in captured_sys[0]
    assert "/services/supervision/api/supervision/help/assets" not in captured_sys[0]
    assert f"{managed_prefix}/executor_withdraw_card.png" in res["answer"]


# ---------------------------------------------------------------------------
# 7. ai_assist & mreports 乐观锁 409、模板列表不查 docx_data、schema 缓存与 SQLite WAL
# ---------------------------------------------------------------------------


def _make_mreport_lock_engine():
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with eng.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE departments (id INTEGER PRIMARY KEY, name TEXT, enabled BOOLEAN DEFAULT 1)"
            )
        )
        conn.execute(text("INSERT INTO departments (id, name, enabled) VALUES (10, '数字化部', 1)"))
        conn.execute(
            text(
                "CREATE TABLE sup_mreport_templates ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, config TEXT,"
                " enabled BOOLEAN DEFAULT 1, period_type TEXT DEFAULT 'monthly',"
                " docx_filename TEXT, docx_data TEXT, markers TEXT,"
                " created_by TEXT, created_at TEXT)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_mreport_templates (id, name, config, enabled, period_type, docx_filename, docx_data)"
                " VALUES (1, '月报模板', :cfg, 1, 'monthly', 'tpl.docx', :blob)"
            ),
            {
                "cfg": json.dumps({"sections": ["一、本期工作进展", "二、下期计划"], "tables": []}),
                "blob": base64.b64encode(b"FAKE-DOCX-BYTES").decode("ascii"),
            },
        )
        conn.execute(
            text(
                "CREATE TABLE sup_mreport_issues ("
                " id INTEGER PRIMARY KEY, month TEXT, period_type TEXT DEFAULT 'monthly',"
                " template_id INTEGER, stats_from TEXT, stats_to TEXT, submit_deadline TEXT)"
            )
        )
        conn.execute(
            text("INSERT INTO sup_mreport_issues (id, month, period_type, template_id) VALUES (1, '2026-12', 'monthly', 1)")
        )
        conn.execute(
            text(
                "CREATE TABLE sup_mreports ("
                " id INTEGER PRIMARY KEY, issue_id INTEGER, dept_id INTEGER,"
                " status TEXT, version INTEGER DEFAULT 1, updated_by TEXT, updated_at TEXT,"
                " urged_at TEXT, sections TEXT, tables TEXT)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sup_mreports (id, issue_id, dept_id, status, version, sections, tables)"
                " VALUES (7, 1, 10, 'editing', 1, :s, '[]')"
            ),
            {"s": json.dumps({"一、本期工作进展": "初始正文"})},
        )
    return eng


def test_optimistic_lock_409_for_ai_draft_and_import_docx():
    eng = _make_mreport_lock_engine()

    # 1) sup_mreport_ai_draft: 模拟 LLM 推理期间他人并发更新到 v2 -> 写入时命中乐观锁返回 409
    def _concurrent_llm(*_a, **_kw):
        with eng.begin() as c:
            c.execute(
                text(
                    "UPDATE sup_mreports SET version = 2, updated_by = 'other_user',"
                    " sections = :s WHERE id = 7"
                ),
                {"s": json.dumps({"一、本期工作进展": "他人并发保存内容"})},
            )
        return {"一、本期工作进展": "AI 草稿内容", "二、下期计划": "AI 计划"}

    with (
        patch.object(ai_assist, "engine", eng),
        patch.object(mreports, "engine", eng),
        patch.object(auth_org, "engine", eng),
        patch.object(ai_assist, "_require_browser", return_value=("editor_a", None)),
        patch.object(ai_assist, "_mr_editable", return_value="editor_a"),
        patch.object(ai_assist, "_can_edit_mreport_status", return_value=(True, "")),
        patch.object(ai_assist, "get_dept_mreport_branches", return_value=[]),
        patch.object(ai_assist, "_mr_stats_sentence", return_value="本月无在办事项。"),
        patch.object(ai_assist, "call_gateway_json", side_effect=_concurrent_llm),
    ):
        resp_ai = asyncio.run(ai_assist.sup_mreport_ai_draft(7, _FakeReq(json_body={})))
    assert resp_ai.status_code == 409
    assert json.loads(resp_ai.body)["code"] == "conflict"
    with eng.connect() as c:
        saved = json.loads(
            c.execute(text("SELECT sections FROM sup_mreports WHERE id = 7")).scalar()
        )
        assert saved["一、本期工作进展"] == "他人并发保存内容"

    # 2) sup_mreport_import_docx: 模拟 Word 解析期间他人并发更新到 v3 -> 返回 409 且不覆盖
    def _concurrent_parse(_docx_bytes, _secs):
        with eng.begin() as c:
            c.execute(
                text(
                    "UPDATE sup_mreports SET version = 3, updated_by = 'other_user',"
                    " sections = :s WHERE id = 7"
                ),
                {"s": json.dumps({"一、本期工作进展": "v3 并发内容"})},
            )
        return {"sections": {"一、本期工作进展": "导入正文"}, "progress_by_col3": {}}

    with (
        patch.object(mreports, "engine", eng),
        patch.object(auth_org, "engine", eng),
        patch.object(mreports, "_require_browser", return_value=("editor_a", None)),
        patch.object(mreports, "_mr_editable", return_value="editor_a"),
        patch.object(mreports, "_can_edit_mreport_status", return_value=(True, "")),
        patch.object(mreports, "_mr_stats_sentence", return_value="本月无在办事项。"),
        patch.object(mreports, "_mr_fill_tables", return_value=[]),
        patch.object(mreports, "parse_filled_department_docx", side_effect=_concurrent_parse),
        patch.object(auth_org, "_real_names_map", return_value={"other_user": "王同事"}),
    ):
        resp_imp = asyncio.run(
            mreports.sup_mreport_import_docx(
                7,
                _FakeReq(
                    json_body={
                        "file_name": "filled.docx",
                        "file_data": base64.b64encode(b"PK\x03\x04dummy").decode("ascii"),
                    }
                ),
            )
        )
    assert resp_imp.status_code == 409
    assert json.loads(resp_imp.body)["current_version"] == 3

    # 3) sup_mreport_templates 仅查元数据（has_docx=True 且响应无 docx_data 字段）
    with (
        patch.object(mreports, "engine", eng),
        patch.object(mreports, "_require_user", return_value=("editor_a", None)),
    ):
        tpl_res = mreports.sup_mreport_templates(_FakeReq(method="GET"))
    tpl1 = next(t for t in tpl_res["templates"] if t["id"] == 1)
    assert tpl1["has_docx"] is True
    assert tpl1["docx_filename"] == "tpl.docx"
    assert "docx_data" not in tpl1


def test_auth_schema_cache_sqlite_wal_sync_proxy_qc_pool_and_frontend_guards(tmp_path):
    # 1) auth_org per-engine sa.inspect caching
    eng = create_engine("sqlite:///:memory:")
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE sup_settings (key TEXT PRIMARY KEY, value TEXT)"))
    real_inspect = sa.inspect
    inspect_calls = 0

    def _counting_inspect(subject):
        nonlocal inspect_calls
        inspect_calls += 1
        return real_inspect(subject)

    with patch.object(auth_org.sa, "inspect", side_effect=_counting_inspect):
        with eng.connect() as conn:
            assert auth_org._cached_has_table(conn, "sup_settings") is True
            assert auth_org._cached_has_table(conn, "sup_settings") is True
            assert auth_org._cached_has_table(conn, "sup_settings") is True
    assert inspect_calls == 1

    # 2) SQLite WAL + busy_timeout on file-backed SQLite engine
    db_file = tmp_path / "wal_check.sqlite3"
    wal_eng = create_engine(f"sqlite:///{db_file}", connect_args={"timeout": 30})
    db.configure_sqlite_pragmas(wal_eng)
    try:
        with wal_eng.connect() as conn:
            jmode = str(conn.execute(text("PRAGMA journal_mode")).scalar() or "").lower()
            bto = int(conn.execute(text("PRAGMA busy_timeout")).scalar() or 0)
        assert jmode == "wal"
        assert bto >= 30000
    finally:
        wal_eng.dispose()

    # 3) Sync proxy stays sync def (not coroutine function) for FastAPI threadpool dispatch
    assert not inspect.iscoroutinefunction(main._admin_get_mreport_policy_proxy)
    assert not hasattr(main, "_sup_export_briefing_proxy")

    # 4) Bounded QC ThreadPoolExecutor
    ex = reports._get_qc_executor()
    assert getattr(ex, "_max_workers", 0) == 4
    reports.shutdown_qc_executor()

    # 5) Frontend helpers.js size limits & 30000ms revokeObjectURL delay
    helpers_src = (
        REPO_ROOT / "plugin/dsh-web-supervision/src/lib/helpers.js"
    ).read_text(encoding="utf-8")
    assert "MAX_ATTACHMENT_FILE_BYTES = 10 * 1024 * 1024" in helpers_src
    assert "MAX_ATTACHMENT_TOTAL_BYTES = 30 * 1024 * 1024" in helpers_src
    assert "URL.revokeObjectURL(url), 30000" in helpers_src
