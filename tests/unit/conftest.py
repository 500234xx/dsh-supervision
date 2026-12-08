"""单元测试夹具：当宿主机轻量 Python 环境（如底座 .venv）未预装容器内 Web 框架依赖
（fastapi / httpx / itsdangerous）时，按需注入最小纯 Python 协议桩，保证单元测试在
宿主机 .venv 与云端服务 .venv 下均可 100% 原生执行。
"""
import base64
import hashlib
import hmac
import json
import os
import sys
import types
import urllib.error
import urllib.parse
import urllib.request

os.environ.setdefault("DSH_PLATFORM_INTERNAL_URL", "http://127.0.0.1:59998")
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost,mock-gw")
os.environ.setdefault("no_proxy", "127.0.0.1,localhost,mock-gw")


def _ensure_itsdangerous():
    try:
        import itsdangerous  # noqa: F401
        return
    except ModuleNotFoundError:
        pass

    mod = types.ModuleType("itsdangerous")

    class BadSignature(Exception):
        pass

    class URLSafeTimedSerializer:
        def __init__(self, secret_key: str, salt: str = ""):
            self._key = f"{secret_key}:{salt}".encode("utf-8")

        def dumps(self, obj) -> str:
            raw = base64.urlsafe_b64encode(json.dumps(obj).encode("utf-8")).decode("ascii")
            sig = hmac.new(self._key, raw.encode("ascii"), hashlib.sha256).hexdigest()
            return f"{raw}.{sig}"

        def loads(self, token: str, max_age: int | None = None):
            if "." not in str(token):
                raise BadSignature("invalid token")
            raw, sig = str(token).rsplit(".", 1)
            expect = hmac.new(self._key, raw.encode("ascii"), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(sig, expect):
                raise BadSignature("bad signature")
            return json.loads(base64.urlsafe_b64decode(raw.encode("ascii")).decode("utf-8"))

    mod.BadSignature = BadSignature
    mod.URLSafeTimedSerializer = URLSafeTimedSerializer
    sys.modules["itsdangerous"] = mod


def _ensure_httpx():
    try:
        import httpx  # noqa: F401
        return
    except ModuleNotFoundError:
        pass

    mod = types.ModuleType("httpx")

    class HTTPError(Exception):
        pass

    class TimeoutException(HTTPError):
        pass

    class Response:
        def __init__(self, status_code: int = 200, text: str = "", json_data=None):
            self.status_code = status_code
            if json_data is not None and not text:
                self.text = json.dumps(json_data, ensure_ascii=False)
                self._json = json_data
            else:
                self.text = text
                self._json = json_data

        def json(self):
            if self._json is not None:
                return self._json
            return json.loads(self.text)

    def post(url: str, *, headers=None, json=None, timeout=30, **_kw):
        import json as _json
        data = _json.dumps(json).encode("utf-8") if json is not None else b""
        hdrs = {"content-type": "application/json", **(headers or {})}
        req = urllib.request.Request(url, data=data, headers=hdrs, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8", errors="replace")
                return Response(status_code=resp.status, text=body)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            return Response(status_code=e.code, text=body)
        except TimeoutError as e:
            raise TimeoutException(str(e)) from e
        except urllib.error.URLError as e:
            if isinstance(getattr(e, "reason", None), TimeoutError):
                raise TimeoutException(str(e)) from e
            raise HTTPError(str(e)) from e

    def get(url: str, *, headers=None, timeout=30, **_kw):
        req = urllib.request.Request(url, headers=headers or {}, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8", errors="replace")
                return Response(status_code=resp.status, text=body)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            return Response(status_code=e.code, text=body)
        except TimeoutError as e:
            raise TimeoutException(str(e)) from e
        except urllib.error.URLError as e:
            if isinstance(getattr(e, "reason", None), TimeoutError):
                raise TimeoutException(str(e)) from e
            raise HTTPError(str(e)) from e

    mod.HTTPError = HTTPError
    mod.TimeoutException = TimeoutException
    mod.Response = Response
    mod.get = get
    mod.post = post
    sys.modules["httpx"] = mod


def _ensure_fastapi():
    try:
        import fastapi  # noqa: F401
        return
    except ModuleNotFoundError:
        pass

    mod = types.ModuleType("fastapi")
    resp_mod = types.ModuleType("fastapi.responses")

    class Request:
        def __init__(self, *, json_body=None, query_params=None, headers=None, cookies=None):
            self._json = json_body
            self.query_params = query_params or {}
            self.headers = headers or {}
            self.cookies = cookies or {}

        async def json(self):
            if self._json is None:
                raise ValueError("empty body")
            return self._json

    class Response:
        def __init__(self, content=b"", status_code: int = 200, media_type: str | None = None, headers=None):
            self.status_code = status_code
            self.media_type = media_type
            self.headers = headers or {}
            self.body = content if isinstance(content, bytes) else str(content).encode("utf-8")

    class JSONResponse(Response):
        def __init__(self, content, status_code: int = 200, headers=None):
            self._data = content
            super().__init__(
                json.dumps(content, ensure_ascii=False).encode("utf-8"),
                status_code=status_code,
                media_type="application/json",
                headers=headers,
            )

    class RedirectResponse(Response):
        def __init__(self, url: str, status_code: int = 307):
            super().__init__(b"", status_code=status_code, headers={"location": url})

    class _Route:
        def __init__(self, path: str, endpoint, methods):
            self.path = path
            self.endpoint = endpoint
            self.methods = set(methods or ["GET"])

    class FastAPI:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.routes = []

        def add_api_route(self, path: str, endpoint, methods=None, **_kw):
            self.routes.append(_Route(path, endpoint, methods))

        def on_event(self, _ev: str):
            def _dec(fn):
                return fn
            return _dec

        def exception_handler(self, _exc_cls):
            def _dec(fn):
                return fn
            return _dec

        def middleware(self, _kind: str):
            def _dec(fn):
                return fn
            return _dec

        def add_middleware(self, _middleware_cls, **_kw):
            return None

    class HTTPException(Exception):
        def __init__(self, status_code: int = 500, detail=None):
            self.status_code = status_code
            self.detail = detail
            super().__init__(str(detail))

    starlette_mod = types.ModuleType("starlette")
    starlette_mw = types.ModuleType("starlette.middleware")
    starlette_gzip = types.ModuleType("starlette.middleware.gzip")

    class GZipMiddleware:
        def __init__(self, app, minimum_size: int = 1024, **_kw):
            self.app = app
            self.minimum_size = minimum_size

    starlette_gzip.GZipMiddleware = GZipMiddleware
    mod.FastAPI = FastAPI
    mod.HTTPException = HTTPException
    mod.Request = Request
    mod.Response = Response
    resp_mod.Response = Response
    resp_mod.JSONResponse = JSONResponse
    resp_mod.RedirectResponse = RedirectResponse
    sys.modules["fastapi"] = mod
    sys.modules["fastapi.responses"] = resp_mod
    sys.modules.setdefault("starlette", starlette_mod)
    sys.modules.setdefault("starlette.middleware", starlette_mw)
    sys.modules.setdefault("starlette.middleware.gzip", starlette_gzip)


_DEAD_TEST_URL_PREFIXES = (
    "http://hub:8081/",
    "http://127.0.0.1:59997/",
    "http://127.0.0.1:59998/",
    "http://127.0.0.1:59999/",
)


def _fast_fail_dead_test_sentinels() -> None:
    """拦截离线单测中刻意不可达的哨兵地址（hub:8081 / 127.0.0.1:59997..59999），
    避免 Windows Winsock SYN 重传与 NetBIOS 单标签域名广播每次耗时 2~5 秒导致套件超时。
    """
    import httpx

    orig_get = httpx.get
    orig_post = httpx.post
    exc_cls = getattr(httpx, "ConnectError", httpx.HTTPError)

    def _wrapped_get(url, *args, **kwargs):
        u = str(url)
        if any(u.startswith(p) or u == p.rstrip("/") for p in _DEAD_TEST_URL_PREFIXES):
            raise exc_cls(f"offline unit-test dead sentinel: {u}")
        return orig_get(url, *args, **kwargs)

    def _wrapped_post(url, *args, **kwargs):
        u = str(url)
        if any(u.startswith(p) or u == p.rstrip("/") for p in _DEAD_TEST_URL_PREFIXES):
            raise exc_cls(f"offline unit-test dead sentinel: {u}")
        return orig_post(url, *args, **kwargs)

    httpx.get = _wrapped_get
    httpx.post = _wrapped_post

    client_cls = getattr(httpx, "Client", None)
    if client_cls is not None and hasattr(client_cls, "request"):
        orig_client_request = client_cls.request

        def _wrapped_client_request(self, method, url, *args, **kwargs):
            u = str(url)
            if any(u.startswith(p) or u == p.rstrip("/") for p in _DEAD_TEST_URL_PREFIXES):
                raise exc_cls(f"offline unit-test dead sentinel: {u}")
            return orig_client_request(self, method, url, *args, **kwargs)

        client_cls.request = _wrapped_client_request


_ensure_itsdangerous()
_ensure_httpx()
_fast_fail_dead_test_sentinels()
_ensure_fastapi()
