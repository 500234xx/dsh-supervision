"""V3 2.0.0 全栈一体包双模挂载、受管网关身份头防伪、虚拟密钥模型池与开放文档 .doc 提取契约测试。"""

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
    """验证 tools/toolbox/dsh-web-supervision-2.0.0.tgz 满足 V3 全栈一体包离线规范。"""
    tgz_path = REPO_ROOT / "tools" / "toolbox" / "dsh-web-supervision-2.0.0.tgz"
    assert tgz_path.is_file(), f"缺少一体包产物: {tgz_path}"
    with tarfile.open(tgz_path, "r:gz") as tf:
        names = set(tf.getnames())
        pkg_meta = json.loads(tf.extractfile("package/package.json").read().decode("utf-8"))
        dockerfile_txt = tf.extractfile("package/service/Dockerfile").read().decode("utf-8")

    assert pkg_meta["version"] == "2.0.0"
    assert pkg_meta["dsh"]["backend"] == {
        "serviceName": "supervision",
        "port": 8000,
        "healthz": "/healthz",
    }
    assert "FROM dsh-web-platform:local" in dockerfile_txt
    assert "package/lib/client.js" in names
    assert "package/service/start.sh" in names
    assert "package/service/app/main.py" in names
