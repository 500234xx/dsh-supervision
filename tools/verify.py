#!/usr/bin/env python3
"""dsh-supervision 统一验证入口（对齐底座 dsh-web-intranet/tools/verify.py）。

用法：
    python3 tools/verify.py fast [--strict]
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BASE_REPO = Path(os.environ.get("DSH_BASE_DIR") or (REPO_ROOT.parent / "dsh-web-intranet"))


@dataclass
class StepResult:
    name: str
    status: str  # PASS | FAIL | SKIP
    elapsed: float
    detail: str = ""


def _run_cmd(
    cmd: list[str],
    *,
    cwd: Path = REPO_ROOT,
    env: dict[str, str] | None = None,
    timeout: int | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )


def _last_nonempty_line(text: str) -> str:
    for line in reversed(text.splitlines()):
        s = line.strip()
        if s:
            return s
    return ""


def _tail(proc: subprocess.CompletedProcess[str], n: int = 30) -> str:
    combined = "\n".join(p for p in (proc.stdout.strip(), proc.stderr.strip()) if p)
    lines = combined.splitlines()
    return "\n".join(lines[-n:]) if lines else ""


def _find_python_with_mod(mod: str) -> str | None:
    if importlib.util.find_spec(mod):
        return sys.executable
    candidates = [
        REPO_ROOT / ".venv" / "bin" / "python",
        BASE_REPO / ".venv" / "bin" / "python",
    ]
    for cand in candidates:
        if cand.is_file():
            chk = _run_cmd([str(cand), "-c", f"import {mod}"], env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            if chk.returncode == 0:
                return str(cand)
    return None


def _step_ruff(strict: bool) -> StepResult:
    t0 = time.monotonic()
    ruff_bin = shutil.which("ruff")
    py_ruff = None if ruff_bin else _find_python_with_mod("ruff")
    cmd = [ruff_bin] if ruff_bin else ([py_ruff, "-m", "ruff"] if py_ruff else None)
    if not cmd:
        return StepResult("ruff", "FAIL" if strict else "SKIP", time.monotonic() - t0, "ruff not installed (pip install ruff)")
    proc = _run_cmd(
        [*cmd, "check", "service", "tests", "tools", ".agents/skills/supervision-chain-governance/scripts"],
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )
    elapsed = time.monotonic() - t0
    if proc.returncode == 0:
        return StepResult("ruff", "PASS", elapsed, _last_nonempty_line(proc.stdout) or "0 errors")
    print(_tail(proc))
    return StepResult("ruff", "FAIL", elapsed, f"exit {proc.returncode}")


def _step_ui_lint(strict: bool) -> StepResult:
    t0 = time.monotonic()
    node_bin = shutil.which("node")
    if not node_bin:
        return StepResult("ui-lint", "FAIL" if strict else "SKIP", time.monotonic() - t0, "node not installed")
    proc = _run_cmd([
        node_bin,
        "tools/ui-lint.mjs",
        "plugin/dsh-web-supervision/src",
    ])
    elapsed = time.monotonic() - t0
    if proc.returncode == 0:
        return StepResult("ui-lint", "PASS", elapsed, _last_nonempty_line(proc.stdout) or "clean")
    print(_tail(proc))
    return StepResult("ui-lint", "FAIL", elapsed, f"exit {proc.returncode}")


def _step_js_check(strict: bool) -> StepResult:
    t0 = time.monotonic()
    node_bin = shutil.which("node")
    if not node_bin:
        return StepResult("js-check", "FAIL" if strict else "SKIP", time.monotonic() - t0, "node not installed")
    cmd = [node_bin, "--no-warnings", "tools/js-check.mjs"]
    if strict:
        cmd.append("--strict")
    proc = _run_cmd(cmd, timeout=60)
    elapsed = time.monotonic() - t0
    if proc.returncode == 0:
        return StepResult("js-check", "PASS", elapsed, _last_nonempty_line(proc.stdout) or "clean")
    print(_tail(proc))
    return StepResult("js-check", "FAIL", elapsed, f"exit {proc.returncode}")


def _step_repo_check(strict: bool) -> StepResult:
    t0 = time.monotonic()
    cmd = [sys.executable, str(REPO_ROOT / "tools" / "repo-check.py")]
    if strict:
        cmd.append("--strict")
    proc = _run_cmd(cmd)
    elapsed = time.monotonic() - t0
    if proc.returncode == 0:
        return StepResult("repo-check", "PASS", elapsed, _last_nonempty_line(proc.stdout) or "0 errors")
    print(_tail(proc))
    return StepResult("repo-check", "FAIL", elapsed, f"exit {proc.returncode}")


def _step_compose_config(strict: bool) -> StepResult:
    t0 = time.monotonic()
    base_compose = BASE_REPO / "deploy" / "docker-compose.yml"
    base_env = BASE_REPO / "deploy" / ".env.example"
    if not shutil.which("docker") or not base_compose.is_file() or not base_env.is_file():
        return StepResult("compose-config", "FAIL" if strict else "SKIP", time.monotonic() - t0, "docker or base compose unavailable")
    env = {
        **os.environ,
        "SCENARIO_DIR": str(REPO_ROOT),
        "DSH_SUPERVISION_API_TOKEN": os.environ.get("DSH_SUPERVISION_API_TOKEN", "verify-token"),
    }
    proc = _run_cmd(
        [
            "docker", "compose",
            "-f", str(base_compose),
            "--env-file", str(base_env),
            "-f", str(REPO_ROOT / "compose.yml"),
            "config", "--quiet",
        ],
        env=env,
        timeout=30,
    )
    elapsed = time.monotonic() - t0
    if proc.returncode == 0:
        return StepResult("compose-config", "PASS", elapsed, "5-stack + supervision overlay ok")
    print(_tail(proc))
    return StepResult("compose-config", "FAIL", elapsed, f"exit {proc.returncode}")


def _step_unit_tests(_strict: bool) -> StepResult:
    t0 = time.monotonic()
    py_bin = _find_python_with_mod("pytest") or sys.executable
    proc = _run_cmd(
        [py_bin, "-m", "pytest", "tests/unit", "-q"],
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        timeout=180,
    )
    elapsed = time.monotonic() - t0
    if proc.returncode == 0:
        return StepResult("unit-tests", "PASS", elapsed, _last_nonempty_line(proc.stdout))
    print(_tail(proc, 50))
    return StepResult("unit-tests", "FAIL", elapsed, f"exit {proc.returncode}")


def _step_shell_syntax(strict: bool) -> StepResult:
    """bash -n 校验仓库内全部 shell 启动与运维脚本语法。"""
    t0 = time.monotonic()
    bash_bin = shutil.which("bash")
    if not bash_bin:
        return StepResult("shell-syntax", "FAIL" if strict else "SKIP", time.monotonic() - t0, "bash not installed")
    scripts = sorted(
        p.relative_to(REPO_ROOT).as_posix()
        for p in REPO_ROOT.rglob("*.sh")
        if not any(part in {"node_modules", ".git", ".venv", "__pycache__"} for part in p.parts)
    )
    if not scripts:
        return StepResult("shell-syntax", "PASS", time.monotonic() - t0, "0 scripts")
    failures: list[str] = []
    for rel in scripts:
        proc = _run_cmd([bash_bin, "-n", rel], timeout=15)
        if proc.returncode != 0:
            failures.append(f"{rel}: {_tail(proc, 5) or f'exit {proc.returncode}'}")
    elapsed = time.monotonic() - t0
    if not failures:
        return StepResult("shell-syntax", "PASS", elapsed, f"{len(scripts)} script(s) ok")
    for msg in failures:
        print(f"  [shell-syntax] {msg}")
    return StepResult("shell-syntax", "FAIL", elapsed, f"{len(failures)}/{len(scripts)} failed")


def _step_ui_kit_sync(strict: bool) -> StepResult:
    """校验已编译 lib/client.js 与底座共享 @dsh-web/ui 版本及源码构建产物完全一致，防止发布陈旧前端。"""
    t0 = time.monotonic()
    base_utils = BASE_REPO / "deploy/instance/ui-kit/src/utils.js"
    built_client = REPO_ROOT / "plugin/dsh-web-supervision/lib/client.js"
    if not base_utils.is_file() or not built_client.is_file():
        return StepResult(
            "ui-kit-sync", "FAIL" if strict else "SKIP", time.monotonic() - t0, "base ui-kit or lib/client.js unavailable"
        )
    pat = re.compile(r"QINGHENG_STYLE_VERSION\s*=\s*['\"](\d+)['\"]")
    base_m = pat.search(base_utils.read_text("utf-8"))
    built_m = pat.search(built_client.read_text("utf-8"))
    if not base_m or not built_m:
        return StepResult("ui-kit-sync", "FAIL", time.monotonic() - t0, "QINGHENG_STYLE_VERSION not found")
    if base_m.group(1) != built_m.group(1):
        return StepResult(
            "ui-kit-sync",
            "FAIL",
            time.monotonic() - t0,
            f"lib/client.js bundles @dsh-web/ui v{built_m.group(1)} but base is v{base_m.group(1)}; run python3 tools/pack_all_in_one.py",
        )
    node_bin = shutil.which("node")
    if node_bin:
        fresh = _run_cmd([node_bin, "plugin/dsh-web-supervision/build.mjs", "--check"])
        if fresh.returncode != 0:
            print(_tail(fresh, 10))
            return StepResult(
                "ui-kit-sync",
                "FAIL",
                time.monotonic() - t0,
                "lib/client.js stale vs src/ or @dsh-web/ui; run python3 tools/pack_all_in_one.py",
            )
    return StepResult(
        "ui-kit-sync",
        "PASS",
        time.monotonic() - t0,
        f"@dsh-web/ui v{base_m.group(1)} in sync + lib/client.js byte-fresh",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="dsh-supervision unified verifier")
    parser.add_argument("mode", nargs="?", default="fast", choices=["fast"])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument(
        "--only",
        default="",
        help="Comma-separated step names (e.g. ruff,ui-lint,js-check,shell-syntax,ui-kit-sync,repo-check,compose-config,unit-tests)",
    )
    args = parser.parse_args()

    all_steps = [
        ("ruff", _step_ruff),
        ("ui-lint", _step_ui_lint),
        ("js-check", _step_js_check),
        ("shell-syntax", _step_shell_syntax),
        ("ui-kit-sync", _step_ui_kit_sync),
        ("repo-check", _step_repo_check),
        ("compose-config", _step_compose_config),
        ("unit-tests", _step_unit_tests),
    ]
    if args.only.strip():
        wanted = {s.strip() for s in args.only.split(",") if s.strip()}
        steps = [(n, fn) for n, fn in all_steps if n in wanted]
        if not steps:
            raise SystemExit(f"Unknown --only steps: {args.only}")
    else:
        steps = all_steps
    results: list[StepResult] = []
    t_start = time.monotonic()
    for idx, (name, fn) in enumerate(steps, 1):
        print(f"==> [{idx}/{len(steps)}] {name}")
        res = fn(args.strict)
        results.append(res)
        print(f"    [{res.status}] {res.name} ({res.elapsed:.2f}s) {res.detail}")

    total_elapsed = time.monotonic() - t_start
    print("\n=== verify fast summary ===")
    for r in results:
        print(f"  [{r.status}] {r.name:<26} {r.elapsed:>5.2f}s - {r.detail}")
    n_pass = sum(1 for r in results if r.status == "PASS")
    n_fail = sum(1 for r in results if r.status == "FAIL")
    n_skip = sum(1 for r in results if r.status == "SKIP")
    print(f"Total: {n_pass} PASS, {n_fail} FAIL, {n_skip} SKIP ({total_elapsed:.2f}s)")
    return 1 if n_fail > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
