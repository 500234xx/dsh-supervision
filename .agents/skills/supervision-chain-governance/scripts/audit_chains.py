#!/usr/bin/env python3
"""R7 重点工作督办六大端到端链路不变量巡检脚本（纯 Python 标准库，可独立运行或由 tools/repo-check.py 调用）。

核验六项跨模块硬不变量：
  1. 管运分离与底座边界红线：`_is_inspector` 不含管理员隐式提权、前端 `useRoles.js` 严格按 `me.inspector`
     区分专责权限、后端零越界调 `/hub/api-ext` 与零写底座 `action_log`；
  2. 双模网关、宿主令牌与单模型档位契约：`api.js` 保留双前缀与禁写重放码、`host.js` 保留 `Symbol.for('dsh.hostHubToken')`、
     `llm.py` `_gateway_candidates` 仅返回单档位 `[gw_model]` 并支持 `DSH_OPEN_API_URL` / `DSH_SERVICE_TOKEN`；
  3. 写通道安全防线与纯主办守卫：`auth_org.py` 保留单入口 `authorized_only=1` 及 `BROWSER_SESSION_REQUIRED` / `ORIGIN_FORBIDDEN`，
     `tasks_flow.py` 保留通用简称派生 `derive_unambiguous_dept_aliases` 与配合禁改关联 `_can_manage_links`；
  4. 纯月报收敛与前端退役文案清零：`plugin/dsh-web-supervision/src/` 代码行零残留已退役词条
     （`周月报`、`信通千问`、`渝电光明`、`拟定方案`、`拟定承接方案`、`纳入督办统计`）；
  5. 全仓共享分页组件覆盖：`src/shared/Pagination.jsx` 存在且被 5 大核心长列表视图同源复用；
  6. 业务应用独立封装与自包含帮助：`package.json` 声明正确业务应用元数据，`service/app/help_kb.py` 自包含存在。
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]

RETIRED_UI_TOKENS: tuple[str, ...] = (
    "周月报",
    "信通千问",
    "渝电光明",
    "拟定方案",
    "拟定承接方案",
    "纳入督办统计",
)

CORE_PAGINATED_VIEWS: tuple[str, ...] = (
    "plugin/dsh-web-supervision/src/features/ledger/LedgerView.jsx",
    "plugin/dsh-web-supervision/src/features/admin/OrgAdminView.jsx",
    "plugin/dsh-web-supervision/src/features/dept/DeptHomeView.jsx",
    "plugin/dsh-web-supervision/src/features/todo/TodoView.jsx",
    "plugin/dsh-web-supervision/src/features/mreport/MReportList.jsx",
)

FORBIDDEN_BASE_LEAKS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("/hub/api-ext", re.compile(r"/hub/api-ext")),
    ("write action_log", re.compile(r"\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+action_log\b", re.IGNORECASE)),
)


def _rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _check_admin_inspector_separation(root: Path) -> list[str]:
    errors: list[str] = []

    auth_org = root / "service" / "app" / "auth_org.py"
    if not auth_org.is_file():
        errors.append("service/app/auth_org.py: 文件缺失")
    else:
        src = auth_org.read_text(encoding="utf-8")
        try:
            tree = ast.parse(src)
        except SyntaxError as exc:
            errors.append(f"service/app/auth_org.py: AST 解析失败: {exc}")
        else:
            found_fn = None
            for node in tree.body:
                if isinstance(node, ast.FunctionDef) and node.name == "_is_inspector":
                    found_fn = node
                    break
            if found_fn is None:
                errors.append("service/app/auth_org.py: 缺少 `_is_inspector` 权限判定函数")
            else:
                called = {
                    n.func.id
                    for n in ast.walk(found_fn)
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                }
                leaked = called & {"_is_admin", "_is_sup_admin"}
                if leaked:
                    errors.append(
                        f"service/app/auth_org.py: `_is_inspector` 违反管运分离，不得隐式包含 {sorted(leaked)}"
                    )

    use_roles = root / "plugin" / "dsh-web-supervision" / "src" / "app" / "useRoles.js"
    if not use_roles.is_file():
        errors.append("plugin/dsh-web-supervision/src/app/useRoles.js: 文件缺失")
    else:
        txt = use_roles.read_text(encoding="utf-8")
        if not re.search(r"const\s+isInspector\s*=\s*Boolean\(\s*me\.inspector\s*\)", txt):
            errors.append(
                "plugin/dsh-web-supervision/src/app/useRoles.js: `isInspector` 必须严格等于 `Boolean(me.inspector)`（禁混入管理员角色）"
            )
        if not re.search(r"canCreateImport\s*:\s*Boolean\(\s*isInspector\s*\)", txt):
            errors.append(
                "plugin/dsh-web-supervision/src/app/useRoles.js: `canCreateImport` 必须严格等于 `Boolean(isInspector)`"
            )

    service_app = root / "service" / "app"
    if service_app.is_dir():
        for py_file in sorted(service_app.rglob("*.py")):
            rel = _rel(py_file, root)
            for lineno, line in enumerate(py_file.read_text(encoding="utf-8").splitlines(), 1):
                stripped = line.lstrip()
                if stripped.startswith("#"):
                    continue
                for label, pat in FORBIDDEN_BASE_LEAKS:
                    if pat.search(line):
                        errors.append(f"{rel}:{lineno}: 违反底座边界红线（命中 `{label}`）")
    return errors


def _check_gateway_and_llm_contract(root: Path) -> list[str]:
    errors: list[str] = []

    api_js = root / "plugin" / "dsh-web-supervision" / "src" / "app" / "api.js"
    if not api_js.is_file():
        errors.append("plugin/dsh-web-supervision/src/app/api.js: 文件缺失")
    else:
        txt = api_js.read_text(encoding="utf-8")
        for req_tok in (
            "/services/platform/apps/supervision",
            "/services/supervision",
            "SUPERVISION_BUSINESS_CODES",
            "BROWSER_SESSION_REQUIRED",
        ):
            if req_tok not in txt:
                errors.append(f"plugin/dsh-web-supervision/src/app/api.js: 缺少双模网关/禁写重放关键契约 `{req_tok}`")

    host_js = root / "plugin" / "dsh-web-supervision" / "host.js"
    if not host_js.is_file():
        errors.append("plugin/dsh-web-supervision/host.js: 文件缺失")
    else:
        htxt = host_js.read_text(encoding="utf-8")
        if "Symbol.for('dsh.hostHubToken')" not in htxt and 'Symbol.for("dsh.hostHubToken")' not in htxt:
            errors.append("plugin/dsh-web-supervision/host.js: 缺少宿主代理令牌 `Symbol.for('dsh.hostHubToken')`")

    llm_py = root / "service" / "app" / "llm.py"
    if not llm_py.is_file():
        errors.append("service/app/llm.py: 文件缺失")
    else:
        ltxt = llm_py.read_text(encoding="utf-8")
        for req_tok in ("DSH_OPEN_API_URL", "DSH_SERVICE_TOKEN", "LLMServiceError"):
            if req_tok not in ltxt:
                errors.append(f"service/app/llm.py: 缺少开放网关或 Fail-Loud 关键标识 `{req_tok}`")
        if not re.search(r"return\s+gw_url\s*,\s*gw_key\s*,\s*\[\s*gw_model\s*\]", ltxt):
            errors.append("service/app/llm.py: `_gateway_candidates` 必须仅返回单一模型档位 `[gw_model]`（禁硬编码二次回退）")
    return errors


def _check_security_and_coop_isolation(root: Path) -> list[str]:
    errors: list[str] = []

    auth_org = root / "service" / "app" / "auth_org.py"
    if auth_org.is_file():
        txt = auth_org.read_text(encoding="utf-8")
        for req_tok in ("authorized_only=1", "BROWSER_SESSION_REQUIRED", "ORIGIN_FORBIDDEN"):
            if req_tok not in txt:
                errors.append(f"service/app/auth_org.py: 缺少安全或单入口授权名录契约 `{req_tok}`")

    tasks_flow = root / "service" / "app" / "tasks_flow.py"
    if not tasks_flow.is_file():
        errors.append("service/app/tasks_flow.py: 文件缺失")
    else:
        txt = tasks_flow.read_text(encoding="utf-8")
        for sig in ("def derive_unambiguous_dept_aliases(", "def _can_manage_links("):
            if sig not in txt:
                errors.append(f"service/app/tasks_flow.py: 缺少关键不变量实现 `{sig}`")
    return errors


def _check_retired_ui_tokens(root: Path) -> list[str]:
    errors: list[str] = []
    src_dir = root / "plugin" / "dsh-web-supervision" / "src"
    if not src_dir.is_dir():
        return ["plugin/dsh-web-supervision/src: 前端源码目录缺失"]

    for fpath in sorted(src_dir.rglob("*")):
        if not fpath.is_file() or fpath.suffix not in {".js", ".jsx", ".css"}:
            continue
        rel = _rel(fpath, root)
        for lineno, line in enumerate(fpath.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.lstrip()
            if stripped.startswith("//") or stripped.startswith("*"):
                continue
            for tok in RETIRED_UI_TOKENS:
                if tok in line:
                    errors.append(f"{rel}:{lineno}: 前端源码残留已退役词条 `{tok}`")
    return errors


def _check_shared_pagination_coverage(root: Path) -> list[str]:
    errors: list[str] = []
    pag_path = root / "plugin" / "dsh-web-supervision" / "src" / "shared" / "Pagination.jsx"
    if not pag_path.is_file():
        return ["plugin/dsh-web-supervision/src/shared/Pagination.jsx: 共享分页组件缺失"]
    pag_txt = pag_path.read_text(encoding="utf-8")
    for sym in ("export function usePagination", "export function Pagination"):
        if sym not in pag_txt:
            errors.append(f"plugin/dsh-web-supervision/src/shared/Pagination.jsx: 缺少导出 `{sym}`")

    for rel in CORE_PAGINATED_VIEWS:
        vp = root / rel
        if not vp.is_file():
            errors.append(f"{rel}: 核心分页视图文件缺失")
            continue
        vtxt = vp.read_text(encoding="utf-8")
        if "Pagination.jsx" not in vtxt or "usePagination" not in vtxt:
            errors.append(f"{rel}: 核心长列表未复用共享 `shared/Pagination.jsx`")
    return errors


def _check_package_and_self_contained_help(root: Path) -> list[str]:
    errors: list[str] = []
    pkg_path = root / "plugin" / "dsh-web-supervision" / "package.json"
    if not pkg_path.is_file():
        return ["plugin/dsh-web-supervision/package.json: 文件缺失"]
    try:
        pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"plugin/dsh-web-supervision/package.json: JSON 解析失败: {exc}"]

    dsh = pkg.get("dsh") or {}
    if dsh.get("title") != "重点工作督办":
        errors.append(f"package.json: `dsh.title` 应为 `重点工作督办`（当前 `{dsh.get('title')}`）")
    if dsh.get("requiresHostBoot") is not True:
        errors.append("package.json: `dsh.requiresHostBoot` 必须为 `true`")
    backend = dsh.get("backend") or {}
    if backend.get("serviceName") != "supervision":
        errors.append(
            f"package.json: `dsh.backend.serviceName` 应为 `supervision`（当前 `{backend.get('serviceName')}`）"
        )

    help_kb = root / "service" / "app" / "help_kb.py"
    if not help_kb.is_file():
        errors.append("service/app/help_kb.py: 自包含「督办助手」知识库模块缺失")
    return errors


def audit_chains(root: Path) -> list[str]:
    """执行 R7 重点工作督办六大端到端链路不变量巡检，返回错误列表（空列表表示全部通过）。"""
    resolved = root.resolve()
    errors: list[str] = []
    errors.extend(_check_admin_inspector_separation(resolved))
    errors.extend(_check_gateway_and_llm_contract(resolved))
    errors.extend(_check_security_and_coop_isolation(resolved))
    errors.extend(_check_retired_ui_tokens(resolved))
    errors.extend(_check_shared_pagination_coverage(resolved))
    errors.extend(_check_package_and_self_contained_help(resolved))
    return errors


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="R7 重点工作督办六大链路不变量巡检")
    parser.add_argument(
        "--root",
        type=Path,
        default=REPO_ROOT,
        help="仓库根目录路径（默认自动定位）",
    )
    args = parser.parse_args(argv)
    issues = audit_chains(args.root)
    if issues:
        print(f"[FAIL] R7 重点工作督办六大链路不变量巡检 ({len(issues)} 项)")
        for item in issues:
            print(f"       - {item}")
        return 1
    print("[PASS] R7 重点工作督办六大链路不变量巡检")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
