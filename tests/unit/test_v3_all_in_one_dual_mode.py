"""V3 2.1.0 全栈一体包双模挂载、受管网关身份头防伪、虚拟密钥模型池与开放文档 .doc 提取契约测试。"""

from __future__ import annotations

import json
import os
import sys
import tarfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_DIR = REPO_ROOT / "service"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

os.environ.setdefault("JUPYTERHUB_API_URL", "http://127.0.0.1:59997/hub/api")
os.environ.setdefault("DSH_PUBLIC_ORIGIN", "http://127.0.0.1:31081")
os.environ.setdefault("DSH_SUPERVISION_API_TOKEN", "test-sup-svc-token")
os.environ.setdefault("DSH_PLATFORM_SECRET", "test-sup-secret")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from fastapi import Request  # noqa: E402

import app.auth_org as auth_org  # noqa: E402
import app.doc_extract as doc_extract  # noqa: E402
import app.llm as llm_mod  # noqa: E402


def _make_req(headers: dict[str, str], method: str = "POST") -> Request:
    try:
        raw_headers = [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in headers.items()]
        return Request({"type": "http", "method": method, "path": "/", "query_string": b"", "headers": raw_headers})
    except TypeError:
        return Request(headers=headers)


def test_x_dsh_headers_ignored_when_not_managed_app(monkeypatch):
    """非受管容器模式（compose.yml）严禁信任客户端传入的 X-DSH-User 头，防止身份伪造。"""
    monkeypatch.setattr(auth_org, "IS_MANAGED_APP", False)
    req = _make_req({"x-dsh-user": "yikedeng", "x-dsh-source": "browser"})
    name, src = auth_org._identify(req)
    assert (name, src) == (None, None)


def test_managed_app_browser_vs_instance_write_guard(monkeypatch):
    """受管全栈一体包模式（IS_MANAGED_APP=True）正确识别底座反代头，且实例通道写操作严格拦截 403。"""
    monkeypatch.setattr(auth_org, "IS_MANAGED_APP", True)
    monkeypatch.setattr(auth_org, "_users_directory", lambda force=False: {"yikedeng": True, "waibuce": True})
    monkeypatch.setattr(auth_org, "_is_in_supervision_scope", lambda u: u == "yikedeng")

    req_inst = _make_req({"x-dsh-user": "yikedeng", "x-dsh-source": "instance"})
    u_inst, err_inst = auth_org._require_browser(req_inst)
    assert u_inst is None
    assert err_inst is not None and err_inst.status_code == 403

    req_browser = _make_req(
        {
            "x-dsh-user": "yikedeng",
            "x-dsh-source": "browser",
            "origin": "http://127.0.0.1:31081",
            "x-forwarded-host": "127.0.0.1:31081",
        }
    )
    u_ok, err_ok = auth_org._require_browser(req_browser)
    assert err_ok is None
    assert u_ok == "yikedeng"

    req_outside = _make_req(
        {
            "x-dsh-user": "waibuce",
            "x-dsh-source": "browser",
            "origin": "http://127.0.0.1:31081",
            "x-forwarded-host": "127.0.0.1:31081",
        }
    )
    u_out, err_out = auth_org._require_browser(req_outside)
    assert u_out is None
    assert err_out is not None and err_out.status_code == 403


def test_llm_gateway_accepts_v3_managed_virtual_key(monkeypatch):
    """模型网关寻址同时兼容 V3 托管虚拟密钥（DSH_LLM_BASE_URL + DSH_LLM_API_KEY）。"""
    monkeypatch.delenv("DSH_LLM_GATEWAY_URL", raising=False)
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)
    monkeypatch.setenv("DSH_LLM_BASE_URL", "http://model-gateway:4000/v1/")
    monkeypatch.setenv("DSH_LLM_API_KEY", "sk-virtual-supervision")
    monkeypatch.setenv("DSH_DEFAULT_MODEL", "dsh-default")

    gw_url, gw_key, models = llm_mod._gateway_candidates()
    assert gw_url == "http://model-gateway:4000/v1"
    assert gw_key == "sk-virtual-supervision"
    assert models == ["dsh-default"]


def test_doc_extract_legacy_doc_via_open_gateway_and_fail_loud(monkeypatch):
    """纪要解析支持 .doc 旧版公文经 /api/open/v1/doc/extract 提取，未配置时 Fail-Loud 明确报错。"""
    assert doc_extract.is_doc_name("周例会纪要.doc") is True

    monkeypatch.delenv("DSH_OPEN_API_URL", raising=False)
    monkeypatch.setenv("DSH_PLATFORM_INTERNAL_URL", "http://127.0.0.1:59998")
    with pytest.raises(RuntimeError, match="DSH_OPEN_API_URL"):
        doc_extract.extract_text("周例会纪要.doc", b"\xd0\xcf\x11\xe0dummy")

    captured: dict = {}

    class _FakeResp:
        status_code = 200

        @staticmethod
        def json():
            return {"ok": True, "markdown": "会议强调：一是扎实推进迎峰度冬保供工作。"}

    def _fake_post(url, *, headers=None, json=None, timeout=90):
        captured["url"] = url
        captured["headers"] = headers or {}
        captured["json"] = json or {}
        return _FakeResp()

    monkeypatch.setenv("DSH_OPEN_API_URL", "http://platform:8000/api/open/v1")
    monkeypatch.setenv("DSH_SERVICE_TOKEN", "svc-tok-supervision")
    monkeypatch.delenv("DSH_SUPERVISION_API_TOKEN", raising=False)
    monkeypatch.setattr(doc_extract.httpx, "post", _fake_post)

    extracted = doc_extract.extract_text("周例会纪要.doc", b"\xd0\xcf\x11\xe0dummy")
    assert extracted == "会议强调：一是扎实推进迎峰度冬保供工作。"
    assert captured["url"] == "http://platform:8000/api/open/v1/doc/extract"
    assert captured["headers"].get("Authorization") == "Bearer svc-tok-supervision"
    assert captured["json"].get("filename") == "周例会纪要.doc"


def test_all_in_one_tgz_layout_and_offline_dockerfile():
    """验证唯一现行全栈一体包 tools/toolbox/dsh-web-supervision-2.4.0.tgz 满足 V3 全栈一体包离线规范。"""
    pkg_json = json.loads((REPO_ROOT / "plugin" / "dsh-web-supervision" / "package.json").read_text(encoding="utf-8"))
    ver = pkg_json["version"]
    assert ver == "2.4.0"
    tgz_path = REPO_ROOT / "tools" / "toolbox" / f"dsh-web-supervision-{ver}.tgz"
    assert tgz_path.is_file(), f"缺少一体包产物: {tgz_path}"
    with tarfile.open(tgz_path, "r:gz") as tf:
        names = set(tf.getnames())
        pkg_meta = json.loads(tf.extractfile("package/package.json").read().decode("utf-8"))
        dockerfile_txt = tf.extractfile("package/service/Dockerfile").read().decode("utf-8")

    assert pkg_meta["version"] == ver
    assert pkg_meta["version"] == "2.4.0"
    assert pkg_meta["dsh"]["backend"] == {
        "serviceName": "supervision",
        "port": 8000,
        "healthz": "/healthz",
    }
    assert "FROM dsh-web-platform:local" in dockerfile_txt
    assert "package/lib/client.js" in names
    assert "package/service/start.sh" in names
    assert "package/service/app/main.py" in names


def test_host_js_upstream_priority_fallback_cache_and_security_probe():
    """验证 host.js 同时支持独立容器 (supervision:8000) 与全栈托管 (/apps/supervision) 自动回退及 60s 缓存。"""
    import shutil
    import subprocess

    node_bin = shutil.which("node")
    assert node_bin, "需要 node 运行时测试 host.js"
    host_js = (REPO_ROOT / "plugin" / "dsh-web-supervision" / "host.js").as_uri()
    script = f"""
import assert from 'node:assert/strict';
const mod = await import({json.dumps(host_js)});

// 1. 默认候选顺序：独立容器 http://supervision:8000 优先于 DSH_PLATFORM_URL/apps/supervision
delete process.env.DSH_SUPERVISION_URL;
delete process.env.DSH_SUPERVISION_SERVICE_URL;
delete process.env.DSH_SUPERVISION_OVERLAY_URL;
delete process.env.DSH_SERVICE_URLS;
process.env.DSH_PLATFORM_URL = 'http://platform:8000/';
process.env.JUPYTERHUB_API_TOKEN = 'hub-tok-unit-1';
assert.deepEqual(mod.candidateServiceUrls(), [
  'http://supervision:8000',
  'http://platform:8000/apps/supervision',
]);
// 验证仅保留只读 /todos 代理，不包含测试用 /step 探针路由
assert.deepEqual(mod.ROUTES.map((r) => r[0]), ['/api/dsh-web-supervision/todos']);

// 2. 显式 DSH_SUPERVISION_URL 优先覆盖
process.env.DSH_SUPERVISION_URL = 'http://custom-sup:8080/';
assert.deepEqual(mod.candidateServiceUrls(), ['http://custom-sup:8080']);
delete process.env.DSH_SUPERVISION_URL;

// 3. 模式 B：supervision:8000 存活时直接命中并缓存，不误调 platform:8000/apps/supervision
mod.resetUpstreamCache();
let calls = [];
globalThis.fetch = async (url, init) => {{
  calls.push({{ url, auth: init?.headers?.authorization }});
  if (url.startsWith('http://supervision:8000/')) {{
    return new Response(JSON.stringify({{ todos: [{{ id: 1 }}] }}), {{ status: 200 }});
  }}
  return new Response(JSON.stringify({{ detail: 'Not Found' }}), {{ status: 404 }});
}};
let r1 = await mod.proxy(new Request('http://instance/api/dsh-web-supervision/todos'), '/api/supervision/todos');
assert.equal(r1.status, 200);
assert.equal(calls.length, 1);
assert.equal(calls[0].url, 'http://supervision:8000/api/supervision/todos');
assert.equal(calls[0].auth, 'token hub-tok-unit-1');

// 4. 模式 A：supervision:8000 域名不可达时自动回退至 platform:8000/apps/supervision 并缓存
mod.resetUpstreamCache();
calls = [];
globalThis.fetch = async (url) => {{
  calls.push(url);
  if (url.startsWith('http://supervision:8000/')) {{
    const err = new TypeError('fetch failed');
    err.cause = {{ code: 'ENOTFOUND' }};
    throw err;
  }}
  return new Response(JSON.stringify({{ todos: [{{ id: 2 }}] }}), {{ status: 200 }});
}};
let r2 = await mod.proxy(new Request('http://instance/api/dsh-web-supervision/todos'), '/api/supervision/todos');
assert.equal(r2.status, 200);
assert.deepEqual(calls, [
  'http://supervision:8000/api/supervision/todos',
  'http://platform:8000/apps/supervision/api/supervision/todos',
]);
// 二次请求命中 60s 缓存，直接发往 platform/apps/supervision
calls = [];
let r3 = await mod.proxy(new Request('http://instance/api/dsh-web-supervision/todos'), '/api/supervision/todos');
assert.equal(r3.status, 200);
assert.deepEqual(calls, ['http://platform:8000/apps/supervision/api/supervision/todos']);

// 5. 结构化错误码识别业务 403（不再脆弱匹配中文文案）；无业务码的 403 透明回退下一候选
mod.resetUpstreamCache();
calls = [];
globalThis.fetch = async (url) => {{
  calls.push(url);
  if (url.startsWith('http://supervision:8000/')) {{
    return new Response(
      JSON.stringify({{ error: 'not in scope', code: 'SUPERVISION_SCOPE_DENIED' }}),
      {{ status: 403 }},
    );
  }}
  return new Response('unexpected', {{ status: 500 }});
}};
let rScope = await mod.proxy(
  new Request('http://instance/api/dsh-web-supervision/todos'),
  '/api/supervision/todos',
);
assert.equal(rScope.status, 403);
assert.equal(calls.length, 1);
const scopeBody = await rScope.json();
assert.equal(scopeBody.code, 'SUPERVISION_SCOPE_DENIED');

// 无结构化业务码的网关 403 触发回退
mod.resetUpstreamCache();
calls = [];
globalThis.fetch = async (url) => {{
  calls.push(url);
  if (url.startsWith('http://supervision:8000/')) {{
    return new Response(JSON.stringify({{ error: 'proxy forbidden' }}), {{ status: 403 }});
  }}
  return new Response(JSON.stringify({{ todos: [{{ id: 3 }}] }}), {{ status: 200 }});
}};
let rFallback = await mod.proxy(
  new Request('http://instance/api/dsh-web-supervision/todos'),
  '/api/supervision/todos',
);
assert.equal(rFallback.status, 200);
assert.equal(calls.length, 2);

// 6. 上游返回 HTML 门户页时自动回退；若全部返回 HTML 亦绝不透传 <!DOCTYPE html> 原文
mod.resetUpstreamCache();
calls = [];
const portalHtml = '<!DOCTYPE html><html lang="zh-CN"><head><title>渝电小信 · 访问提示</title></head><body>404</body></html>';
globalThis.fetch = async (url) => {{
  calls.push(url);
  return new Response(portalHtml, {{ status: 404, headers: {{ 'content-type': 'text/html; charset=utf-8' }} }});
}};
let rHtml = await mod.proxy(
  new Request('http://instance/api/dsh-web-supervision/todos'),
  '/api/supervision/todos',
);
assert.equal(rHtml.status, 404);
assert.equal(calls.length, 2);
const safeErrJson = await rHtml.json();
assert.ok(safeErrJson.error && !safeErrJson.error.includes('<!DOCTYPE') && !safeErrJson.error.includes('<html'));
"""
    proc = subprocess.run(
        [node_bin, "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"host.js 测试失败:\n{proc.stdout}\n{proc.stderr}"


def test_browser_api_dual_gateway_fallback_html_sanitization_and_univer_editable():
    """验证浏览器端 api.js 模式 A/B 双前缀自动回退、门户 HTML 错误净化与 DocumentSurface 打开即编辑。"""
    import shutil
    import subprocess

    node_bin = shutil.which("node")
    assert node_bin, "需要 node 运行时测试 api.js"

    att_modal_src = (
        REPO_ROOT / "plugin" / "dsh-web-supervision" / "src" / "features" / "task" / "AttachmentPreviewModal.jsx"
    ).read_text(encoding="utf-8")
    mr_editor_src = (
        REPO_ROOT / "plugin" / "dsh-web-supervision" / "src" / "features" / "mreport" / "MReportEditor.jsx"
    ).read_text(encoding="utf-8")
    panel_src = (
        REPO_ROOT / "plugin" / "dsh-web-supervision" / "src" / "app" / "Panel.jsx"
    ).read_text(encoding="utf-8")
    assert "!subView && roleProfile.canCreateImport" in panel_src
    assert "<DocumentSurface" in att_modal_src and "readOnly" not in att_modal_src
    assert "<DocumentSurface" in mr_editor_src and "testId=\"sup-mr-doc-surface\"" in mr_editor_src
    mr_surface_snippet = mr_editor_src.split("<DocumentSurface", 1)[1].split("/>", 1)[0]
    assert "readOnly={true}" not in mr_surface_snippet
    assert "readOnly={!canEdit}" in mr_surface_snippet
    assert "editorRef={previewEditorRef}" in mr_surface_snippet
    assert "onDirty={setUniverDirty}" in mr_surface_snippet
    assert 'data-testid="sup-mr-save-lib-btn"' in mr_editor_src

    plugin_dir = REPO_ROOT / "plugin" / "dsh-web-supervision"
    script = """
import assert from 'node:assert/strict';
import { build } from 'esbuild';

const built = await build({
  stdin: {
    contents: `export * from './src/app/api.js';`,
    resolveDir: process.cwd(),
    loader: 'js',
  },
  bundle: true,
  write: false,
  format: 'esm',
  plugins: [{
    name: 'stub-ui',
    setup(b) {
      b.onResolve({ filter: /^@dsh-web\\/ui$/ }, () => ({ path: 'ui-stub', namespace: 'stub' }));
      b.onLoad({ filter: /.*/, namespace: 'stub' }, () => ({
        contents: `
          export function warmSession() { return Promise.resolve(true); }
          export function getInspectContext() { return globalThis.__dshInspectContext || { active: false }; }
        `,
        loader: 'js',
      }));
    },
  }],
});

const dataUrl = 'data:text/javascript;base64,' + Buffer.from(built.outputFiles[0].text).toString('base64');
const api = await import(dataUrl);

const hub404Html = '<!DOCTYPE html>\\n<html lang="zh-CN"><head><title>渝电小信 · 访问提示</title><style>body{color:#111}</style></head><body>访问路径不存在</body></html>';

// 1. 模式 A 返回 404 HTML 或模式 B 剥离 Cookie 返回未登录时，自动回退命中模式 B (/services/supervision)
api.resetSupBaseCache();
globalThis.fetch = async (url) => {
  const u = String(url);
  if (u.startsWith('/services/platform/apps/supervision/')) {
    return new Response(JSON.stringify({ username: null, authenticated: false }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    });
  }
  if (u === '/services/supervision/api/whoami?probe=1') {
    return new Response(JSON.stringify({ username: 'tester', authenticated: true }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    });
  }
  if (u === '/services/supervision/api/supervision/me') {
    return new Response(JSON.stringify({ username: 'tester', inspector: true }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    });
  }
  return new Response(hub404Html, { status: 404, headers: { 'content-type': 'text/html' } });
};

const meB = await api.supApi('/me');
assert.equal(meB.username, 'tester');
assert.equal(api.SUP_BASE, '/services/supervision');
assert.equal(
  api.rewriteSupGatewayUrl('/services/platform/apps/supervision/api/supervision/help/assets/a.png'),
  '/services/supervision/api/supervision/help/assets/a.png',
);

// 2. 会话中途从模式 B 切换至模式 A：原缓存 /services/supervision 返回 404 HTML 时单次调用内无感回退至模式 A
globalThis.fetch = async (url) => {
  const u = String(url);
  if (u.startsWith('/services/supervision/')) {
    return new Response(hub404Html, { status: 404, headers: { 'content-type': 'text/html; charset=utf-8' } });
  }
  if (u === '/services/platform/apps/supervision/api/supervision/tasks') {
    return new Response(JSON.stringify({ tasks: [{ id: 9, display_code: 'DB-2026-009' }] }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    });
  }
  if (u === '/services/platform/apps/supervision/api/supervision/mreports/1/export') {
    return new Response(new Uint8Array([0x50, 0x4b, 0x03, 0x04]), {
      status: 200,
      headers: { 'content-type': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' },
    });
  }
  return new Response(JSON.stringify({ ok: true, authenticated: true }), {
    status: 200,
    headers: { 'content-type': 'application/json' },
  });
};

const tasksRes = await api.supApi('/tasks');
assert.equal(tasksRes.tasks.length, 1);
assert.equal(api.SUP_BASE, '/services/platform/apps/supervision');
const docxBytes = await api.supFetchBytes('/mreports/1/export');
assert.equal(docxBytes[0], 0x50);
assert.equal(docxBytes[1], 0x4b);

// 3. 双网关均返回 <!DOCTYPE html> 门户页（404 / 502 / 200 HTML）时，错误文案 100% 净化为可读中文，严禁混入 HTML/CSS 源码
api.resetSupBaseCache();
globalThis.fetch = async () =>
  new Response(hub404Html, { status: 404, headers: { 'content-type': 'text/html; charset=utf-8' } });

await assert.rejects(
  () => api.supApi('/me'),
  (err) => {
    assert.equal(err.status, 404);
    assert.ok(!err.message.includes('<!DOCTYPE'));
    assert.ok(!err.message.includes('<html'));
    assert.ok(!err.message.includes('<style>'));
    assert.ok(err.message.includes('404'));
    return true;
  },
);

assert.ok(!api.sanitizeErrorMessage(hub404Html).includes('<!DOCTYPE'));
"""
    proc = subprocess.run(
        [node_bin, "--input-type=module", "-e", script],
        cwd=str(plugin_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"api.js 测试失败:\n{proc.stdout}\n{proc.stderr}"


def test_responsive_1280_layout_and_nowrap_action_guards():
    """验证 1280x800 / 1440x900 顶栏工具按钮折行、操作列防单字断行与驾驶舱 7 卡 4+3 均衡网格。"""
    sup_css = (REPO_ROOT / "plugin" / "dsh-web-supervision" / "src" / "sup.css").read_text(encoding="utf-8")
    ck_jsx = (
        REPO_ROOT / "plugin" / "dsh-web-supervision" / "src" / "features" / "cockpit" / "CockpitView.jsx"
    ).read_text(encoding="utf-8")
    toolbar_jsx = (
        REPO_ROOT / "plugin" / "dsh-web-supervision" / "src" / "features" / "ledger" / "LedgerToolbar.jsx"
    ).read_text(encoding="utf-8")

    assert ".sup-metrics-cockpit" in sup_css
    assert "repeat(4, minmax(0, 1fr))" in sup_css
    assert ".sup-head__right > *" in sup_css
    assert ".sup-toolbar__actions" in sup_css
    assert ".sup-shell .q-col-actions" in sup_css
    assert "sup-metrics-cockpit" in ck_jsx
    assert "sup-toolbar__actions" in toolbar_jsx


def test_http_pool_env_config_monkeypatch_passthrough_and_gzip(monkeypatch):
    """验证共享 httpx.Client 连接池、环境变量解析、单测 monkeypatch 透传与 GZipMiddleware 挂载。"""
    import httpx
    from starlette.middleware.gzip import GZipMiddleware

    from app import db, main

    monkeypatch.setenv("DSH_SUP_DB_POOL_SIZE", "16")
    assert db._env_int("DSH_SUP_DB_POOL_SIZE", 10, minimum=1) == 16
    monkeypatch.setenv("DSH_SUP_DB_POOL_SIZE", "not-a-number")
    assert db._env_int("DSH_SUP_DB_POOL_SIZE", 10, minimum=1) == 10
    monkeypatch.setenv("DSH_SUP_DB_MAX_OVERFLOW", "-5")
    assert db._env_int("DSH_SUP_DB_MAX_OVERFLOW", 20, minimum=0) == 0

    calls = []

    def _fake_get(url, **kwargs):
        calls.append(("GET", url, kwargs))
        return httpx.Response(200, json={"ok": True})

    def _fake_post(url, **kwargs):
        calls.append(("POST", url, kwargs))
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(httpx, "get", _fake_get)
    monkeypatch.setattr(httpx, "post", _fake_post)
    assert db.http_get("http://example.invalid/ping", timeout=3).status_code == 200
    assert db.http_post("http://example.invalid/ping", json={"a": 1}, timeout=4).status_code == 200
    assert [c[0] for c in calls] == ["GET", "POST"]
    monkeypatch.undo()

    if db._REAL_HTTPX_CLIENT is not None:
        db.close_shared_http_client()
        c1 = db._get_shared_http_client()
        c2 = db._get_shared_http_client()
        assert c1 is c2 and not c1.is_closed
        db.close_shared_http_client()
        assert c1.is_closed
        assert db._SHARED_HTTP_CLIENT is None

    if hasattr(main.app, "user_middleware"):
        assert any(
            m.cls is main._SafeGZipMiddleware and issubclass(m.cls, GZipMiddleware)
            for m in main.app.user_middleware
        )
