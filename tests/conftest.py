"""dsh-supervision 2.0 场景测试夹具：
- 运行 `pytest tests/unit` 时跳过容器栈，毫秒级执行纯单元与契约测试；
- 运行 `pytest tests/test_*.py` 时拉起底座 compose + 督办场景服务并上架单一业务应用包 `dsh-web-supervision-*.tgz`。
"""
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCENARIO = os.path.dirname(HERE)
DSH_BASE = os.environ.get("DSH_BASE_DIR") or os.path.join(
    os.path.dirname(SCENARIO), "dsh-web-intranet")
BASE_TESTS = os.path.join(DSH_BASE, "tests", "e2e")
BASE_DEPLOY = os.path.join(DSH_BASE, "deploy")
if os.path.isdir(BASE_TESTS) and BASE_TESTS not in sys.path:
    sys.path.insert(0, BASE_TESTS)

ORIGIN = os.environ.get("DSH_TEST_ORIGIN", "http://127.0.0.1:8000")
os.environ.setdefault("SCENARIO_DIR", SCENARIO)
COMPOSE_FILES = [
    os.path.join(BASE_DEPLOY, "docker-compose.yml"),
    os.path.join(BASE_TESTS, "docker-compose.test.yml"),
    os.path.join(SCENARIO, "compose.yml"),
]
SCENARIO_ENV = {
    "DSH_SEED_SERVICES":
        '[{"name":"supervision","url":"http://supervision:8000",'
        '"token":"e2e-supervision-token","title":"重点工作督办"}]',
    "DSH_SUPERVISION_TEST_HOOKS": "1",
    "DSH_SUPERVISION_API_TOKEN": "e2e-supervision-token",
}


def compose(*args, check=True):
    cmd = ["docker", "compose", *[f"-f={f}" for f in COMPOSE_FILES], *args]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"{cmd} 失败: {r.stderr[-400:]}")
    return r


def wait_http(url, timeout=120, expect=200):
    import time
    import requests
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            r = requests.get(url, timeout=5, allow_redirects=False)
            if r.status_code == expect:
                return r
            last = f"HTTP {r.status_code}"
        except Exception as e:  # noqa: BLE001
            last = str(e)
        time.sleep(1)
    raise AssertionError(f"{url} 没就绪: {last}")


@pytest.fixture(scope="session", autouse=True)
def stack(request):
    """会话级场景栈：若仅运行 tests/unit 单元测试则直接跳过 Docker 容器编排。"""
    items = getattr(request.session, "items", [])
    if items and all("/tests/unit/" in str(getattr(it, "path", it.fspath)).replace("\\", "/") for it in items):
        yield None
        return

    if os.environ.get("DSH_EXTERNAL_STACK") == "1":
        yield ORIGIN
        return

    env_path = os.path.join(BASE_DEPLOY, ".env")
    saved_env = open(env_path, "rb").read() if os.path.exists(env_path) else None
    vols_before = set(subprocess.run(
        ["docker", "volume", "ls", "-q", "--filter", "name=dsh-web-"],
        capture_output=True, text=True).stdout.split())
    try:
        from test_a1_stack import ADMIN, ADMIN_PW, login
        env_lines = {
            "DSH_PUBLIC_ORIGIN": ORIGIN,
            "DSH_PUBLIC_PORT": "8000",
            "DSH_ADMIN_USER": ADMIN,
            "DSH_ADMIN_PASSWORD": ADMIN_PW,
            "DSH_INSTANCE_IMAGE": "dsh-web-instance:0.2.2-rc.2",
            "DSH_INSTANCE_CPU_LIMIT": "1.5",
            "DSH_INSTANCE_MEM_LIMIT": "3g",
            "DSH_SPAWN_HTTP_TIMEOUT": "600",
            "DSH_PRODUCT_NAME": os.environ.get("DSH_PRODUCT_NAME", "重点工作督办"),
            "DSH_LLM_GATEWAY_URL": "http://model-gateway:4000/v1",
            "DSH_PLATFORM_API_TOKEN": "e2e-platform-token",
            "DSH_PLATFORM_SECRET": "e2e-platform-secret",
            "DSH_PLATFORM_DB_PASSWORD": "e2e-platform-db",
            "MARKET_BOT_PASSWORD": "e2e-market-bot-pw",
            "LITELLM_MASTER_KEY": "sk-e2e-master",
            "LITELLM_DB_PASSWORD": "e2e-p@ss:w/rd%",
            "LLM_UPSTREAM_BASE_URL": "http://mock-llm:8080/v1",
            "LLM_UPSTREAM_API_KEY": "fake-upstream-key-for-tests",
            "DSH_DEFAULT_MODEL": "dsh-default",
            "LLM_MODELS": '[{"id":"intranet-chat","name":"内网对话模型",'
                          '"upstream":"fake-chat","contextWindow":200000}]',
            "DSH_MODEL_TIERS":
                '[{"id":"dsh-default","name":"渝电小信","default":"intranet-chat",'
                '"contextWindow":200000}]',
            **SCENARIO_ENV,
        }
        with open(env_path, "w") as f:
            for k, v in env_lines.items():
                f.write(f"{k}={v}\n")
        compose("down", "-v", "--remove-orphans", check=False)
        compose("--profile", "dev-mock", "build")
        compose("up", "-d", "hub", "model-gateway", "litellm-db", "mock-llm",
                "platform", "platform-db", "supervision", "verdaccio", "mock-isc")
        wait_http(f"{ORIGIN}/hub/login", timeout=180)
        wait_http(f"{ORIGIN}/services/platform/healthz", timeout=180)
        wait_http(f"{ORIGIN}/services/supervision/healthz", timeout=180)

        import glob
        import time

        sa, _ = login(ADMIN, ADMIN_PW)
        rr = sa.get(f"{ORIGIN}/services/platform/oauth_login", timeout=30, allow_redirects=True)
        assert rr.status_code != 401, f"平台会话没拿到: {rr.status_code}"
        box = os.path.join(SCENARIO, "tools", "toolbox")
        files = sorted(glob.glob(os.path.join(box, "dsh-web-supervision-*.tgz")),
                       key=os.path.getmtime, reverse=True)
        assert files, f"缺业务应用 tgz: {box}/dsh-web-supervision-*.tgz"
        with open(files[0], "rb") as f:
            data = f.read()
        for _ in range(5):
            rr = sa.post(
                f"{ORIGIN}/services/platform/api/admin/catalog",
                data=data,
                headers={"content-type": "application/octet-stream"},
                timeout=120)
            if rr.status_code in (200, 409):
                break
            time.sleep(3)
        assert rr.status_code in (200, 409), f"上架失败: {rr.text[:200]}"
        from sup_browser import declare_supervision
        declare_supervision(sa)
        yield ORIGIN
    finally:
        compose("down", "-v", "--remove-orphans", check=False)
        if saved_env is None:
            try:
                os.unlink(env_path)
            except FileNotFoundError:
                pass
        else:
            with open(env_path, "wb") as f:
                f.write(saved_env)
        new_vols = set(subprocess.run(
            ["docker", "volume", "ls", "-q", "--filter", "name=dsh-web-"],
            capture_output=True, text=True).stdout.split()) - vols_before
        if new_vols:
            subprocess.run(["docker", "volume", "rm", "-f", *sorted(new_vols)],
                           capture_output=True, text=True)
