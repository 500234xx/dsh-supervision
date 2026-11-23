"""dsh-supervision 场景 e2e：跑在 DSH 底座（dsh-web-intranet）之上。

依赖一个底座 checkout（默认平级目录，或 DSH_BASE_DIR 指定）：
helpers（login/wait_spawned/DshPage 等）全部从底座 tests/e2e 导入，
本文件只做两件场景专属的事——
1. 把场景插件放进底座镜像构建上下文（部署文档的等价动作）
2. 会话级 stack 夹具：底座 compose + 场景片段（supervision 服务 +
   通用播种/插件名单/头插入配置）一起拉起

底座自身的 e2e（a/f/g/i/p 系列）不依赖本目录。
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
# s 系列全部 import 自底座 tests/e2e
sys.path.insert(0, BASE_TESTS)

ORIGIN = "http://127.0.0.1:8000"
# compose 相对路径按首个 -f 的目录解析：场景构建上下文用绝对路径注入
os.environ.setdefault("SCENARIO_DIR", SCENARIO)
COMPOSE_FILES = [
    os.path.join(BASE_DEPLOY, "docker-compose.yml"),
    os.path.join(BASE_TESTS, "docker-compose.test.yml"),
    os.path.join(SCENARIO, "compose.yml"),
]
SCENARIO_ENV = {
    # 底座通用播种：底座不认识场景名，场景在这里登记自己
    # （title = 场景自报中文名，运营台健康墙/侧栏直达显示「督办 · 组织管理」）
    "DSH_SEED_SERVICES":
        '[{"name":"supervision","url":"http://supervision:8000",'
        '"token":"e2e-supervision-token","title":"督办"}]',
    # DSH_PLUGINS 不设：测试 overlay 的字面量（sample + 5 系统件）生效。
    # 场景插件走 ADR 0001 正路——三件套上架进目录（见 stack 夹具）+
    # 各模块 org 夹具替面板用户声明（sup_browser.declare_trio）。
    # 旧姿态（.env 塞 DSH_PLUGINS 预装 supervision）在底座 a9008b0 给
    # 测试 overlay 上了 DSH_PLUGINS 字面量后即失效，就此清零。
    # headless 会话的场景 MCP 补位（只依赖 mcpManager 的模块，
    # 按本人声明门控，与 web 同口径）
    "DSH_HEADLESS_INSERTS":
        '[{"id":"dsh-web-supervision-mcp",'
        '"name":"/opt/dsh-plugins/dsh-web-supervision/mcp.mjs"}]',
    # 拨期/补种钩子（S3+ 用例；正式部署置空）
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
def stack():
    """会话级场景栈：保存/覆盖底座 .env → 场景插件进构建上下文 →
    build+up（底座全服务 + supervision）→ 等就绪 → 收尾还原。"""
    env_path = os.path.join(BASE_DEPLOY, ".env")
    saved_env = open(env_path, "rb").read() if os.path.exists(env_path) else None
    vols_before = set(subprocess.run(
        ["docker", "volume", "ls", "-q", "--filter", "name=dsh-web-"],
        capture_output=True, text=True).stdout.split())
    # 场景插件进底座镜像构建上下文（部署文档「放进去再 build」的等价）
    # 永远全新同步：底座上下文可能有 git rm 后残留的未跟踪空壳目录，
    # 「已存在就跳过」会把空壳烤进镜像（实测栽过）
    ctx = os.path.join(BASE_DEPLOY, "instance", "plugins",
                       "dsh-web-supervision")
    import shutil
    shutil.rmtree(ctx, ignore_errors=True)
    shutil.copytree(os.path.join(SCENARIO, "plugin", "dsh-web-supervision"),
                    ctx, ignore=shutil.ignore_patterns("node_modules"))
    try:
        env_lines = {}
        # 复刻底座测试 .env（与底座 test_a1_stack 同源；两处同步改）
        from test_a1_stack import ADMIN, ADMIN_PW  # noqa: F401
        env_lines.update({
            "DSH_PUBLIC_ORIGIN": ORIGIN,
            "DSH_PUBLIC_PORT": "8000",
            "DSH_ADMIN_USER": ADMIN, "DSH_ADMIN_PASSWORD": ADMIN_PW,
            "DSH_INSTANCE_IMAGE": "dsh-web-instance:0.2.2-rc.2",
            "DSH_INSTANCE_CPU_LIMIT": "1.5", "DSH_INSTANCE_MEM_LIMIT": "3g",
            "DSH_SPAWN_HTTP_TIMEOUT": "600",
            "DSH_PRODUCT_NAME": "测试品牌",
            "DSH_LLM_GATEWAY_URL": "http://model-gateway:4000/v1",
            "DSH_PLATFORM_API_TOKEN": "e2e-platform-token",
            "DSH_PLATFORM_SECRET": "e2e-platform-secret",
            "DSH_PLATFORM_DB_PASSWORD": "e2e-platform-db",
            "LITELLM_MASTER_KEY": "sk-e2e-master",
            "LITELLM_DB_PASSWORD": "e2e-p@ss:w/rd%",
            "LLM_UPSTREAM_BASE_URL": "http://mock-llm:8080/v1",
            "LLM_UPSTREAM_API_KEY": "fake-upstream-key-for-tests",
            "LLM_MODELS": '[{"id":"intranet-chat","name":"内网对话模型",'
                          '"upstream":"fake-chat","contextWindow":200000}]',
            "DSH_MODEL_TIERS":
                '[{"id":"dsh-deep","name":"深思","default":"intranet-chat",'
                '"contextWindow":200000},{"id":"dsh-std","name":"标准",'
                '"default":"intranet-chat","contextWindow":200000},'
                '{"id":"dsh-fast","name":"疾速","default":"intranet-chat",'
                '"contextWindow":200000}]',
        })
        env_lines.update(SCENARIO_ENV)
        with open(env_path, "w") as f:
            for k, v in env_lines.items():
                f.write(f"{k}={v}\n")
        # --profile dev-mock：底座 mock-llm 挂 dev-mock profile，build
        # 不带名不构建 profile 服务——必须显式开（同底座 test_a1_stack）
        compose("--profile", "dev-mock", "build")
        compose("up", "-d", "hub", "model-gateway", "litellm-db", "mock-llm",
                "platform", "platform-db", "supervision", "verdaccio",
                "mock-isc")
        wait_http(f"{ORIGIN}/hub/login", timeout=180)
        wait_http(f"{ORIGIN}/services/platform/healthz", timeout=180)
        wait_http(f"{ORIGIN}/services/supervision/healthz", timeout=180)
        # ADR 0001 正路（替代旧 DSH_PLUGINS 预装姿态）：三件套 tgz 上架
        # 进目录——verdaccio 初启可能慢半拍，重试几轮（同版本同内容重传
        # 是 200 幂等跳过，重试无副作用）；随后替 ADMIN 声明三件套
        # （各模块用户的声明在各自 org 夹具里做）。
        import glob
        import time

        from test_a1_stack import login

        sa, _ = login(ADMIN, ADMIN_PW)
        rr = sa.get(f"{ORIGIN}/services/platform/oauth_login",
                    timeout=30, allow_redirects=True)
        assert rr.status_code != 401, f"平台会话没拿到: {rr.status_code}"
        box = os.path.join(SCENARIO, "tools", "toolbox")
        for pattern in ("dsh-web-supervision-*.tgz",
                        "sup-doc-import-*.tgz", "sup-mcp-*.tgz"):
            files = sorted(glob.glob(os.path.join(box, pattern)),
                           key=os.path.getmtime, reverse=True)
            assert files, f"缺 tgz: {box}/{pattern}"
            with open(files[0], "rb") as f:
                data = f.read()
            for _ in range(5):
                rr = sa.post(
                    f"{ORIGIN}/services/platform/api/admin/toolbox",
                    data=data,
                    headers={"content-type": "application/octet-stream"},
                    timeout=120)
                if rr.status_code == 200:
                    break
                time.sleep(3)
            assert rr.status_code == 200, \
                f"上架失败 {os.path.basename(files[0])}: {rr.text[:200]}"
        from sup_browser import declare_trio

        declare_trio(sa)
        yield
    finally:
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
