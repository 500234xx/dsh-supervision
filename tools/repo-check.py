#!/usr/bin/env python3
"""仓内文档防漂移、安全合规红线与制品一致性巡检门禁（纯 Python 标准库，对齐 dsh-web-intranet）。

检查规则：
  R1  无个人本机绝对路径残留（/Users/、~/.codex/、C:\\Users\\、D:\\）
  R2  Markdown 仓内相对链接与图片目标存在
  R3  活文档禁用已退役/漂移旧口径（信通千问、拟定方案、拟定承接方案、纳入督办统计）
  R4  业务代码、初始化脚本与文档零明文口令留存（底座红线 02）
  R5  tools/toolbox/ 唯一最新 .tgz 包版本一致且满足 P-CHECK 客户端注入与离线纯度约束
  R6  手册 .md 与配套 .docx 同步校验（默认 Warning，--strict 升级为 Error）
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote

REPO_ROOT = Path(__file__).resolve().parents[1]

PERSONAL_PATH_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("/Users/", re.compile(r"/Users/")),
    ("~/.codex/", re.compile(r"~/\.codex/")),
    (r"C:\Users\\", re.compile(r"(?<![A-Za-z0-9_])[Cc]:[\\/]Users[\\/]")),
    (r"D:\\", re.compile(r"(?<![A-Za-z0-9_])[Dd]:[\\/]")),
)

FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
INLINE_CODE_RE = re.compile(r"(`+)(?:(?!\1).)*?\1")
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")

LIVE_DOCS: tuple[str, ...] = (
    "AGENTS.md",
    "README.md",
    "docs/specs/supervision.md",
    "docs/architecture.md",
    "docs/manual.md",
    "docs/督办分角色快速上手指南.md",
)

RETIRED_TOKENS: tuple[str, ...] = (
    "信通千问",
    "拟定方案",
    "拟定承接方案",
    "纳入督办统计",
)

RETIREMENT_EXEMPT_WORDS: tuple[str, ...] = (
    "取消",
    "清退",
    "清零",
    "取代",
    "替代",
    "移除",
    "废止",
    "退役",
    "不再",
)

FORBIDDEN_SECRET_LITERALS: tuple[str, ...] = (
    "Cqep" + ".1234",
)

FORBIDDEN_INJECT_MODULES: frozenset[str] = frozenset(
    {
        "@deepseek-ai/dsh-client-ui-plugin-manager",
        "@deepseek-ai/dsh-client-ui-settings-plugins",
        "ui-plugin-manager",
        "ui-settings-plugins",
    }
)

DOCX_PAIRS: tuple[tuple[str, str, str], ...] = (
    (
        "docs/manual.md",
        "docs/督办操作手册.docx",
        "python3 tools/build_manual.py",
    ),
    (
        "docs/督办分角色快速上手指南.md",
        "docs/督办分角色快速上手指南.docx",
        "python3 tools/build_quickstart.py",
    ),
)


def _rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def iter_markdown_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for name in ("AGENTS.md", "README.md", "CHANGELOG.md"):
        cand = root / name
        if cand.is_file():
            files.append(cand)
    docs_dir = root / "docs"
    if docs_dir.is_dir():
        files.extend(sorted(p for p in docs_dir.rglob("*.md") if p.is_file()))
    return files


def check_r1_personal_paths(root: Path) -> list[str]:
    errors: list[str] = []
    for md_path in iter_markdown_files(root):
        rel = _rel(md_path, root)
        for lineno, line in enumerate(md_path.read_text(encoding="utf-8").splitlines(), 1):
            for label, pattern in PERSONAL_PATH_PATTERNS:
                if pattern.search(line):
                    errors.append(f"{rel}:{lineno}: 禁止包含个人本机路径（命中 {label}）")
    return errors


def _extract_link_target(raw_inside: str) -> str:
    text = raw_inside.strip()
    if not text:
        return ""
    if text.startswith("<"):
        end = text.find(">")
        if end != -1:
            return text[1:end].strip()
    return text.split()[0]


def check_r2_relative_links(root: Path) -> list[str]:
    errors: list[str] = []
    skip_prefixes = ("http://", "https://", "file://", "mailto:", "#", "data:", "javascript:")
    for md_path in iter_markdown_files(root):
        rel = _rel(md_path, root)
        fence_char = ""
        fence_len = 0
        for lineno, line in enumerate(md_path.read_text(encoding="utf-8").splitlines(), 1):
            fence_match = FENCE_RE.match(line)
            if fence_match:
                marker = fence_match.group(1)
                if not fence_char:
                    fence_char = marker[0]
                    fence_len = len(marker)
                elif marker[0] == fence_char and len(marker) >= fence_len and not line[fence_match.end():].strip():
                    fence_char = ""
                    fence_len = 0
                continue
            if fence_char:
                continue
            cleaned = INLINE_CODE_RE.sub("CODE", line)
            for match in MD_LINK_RE.finditer(cleaned):
                raw_target = _extract_link_target(match.group(1))
                if not raw_target or raw_target.startswith(skip_prefixes):
                    continue
                target_no_anchor = unquote(raw_target.split("#", 1)[0].split("?", 1)[0]).strip()
                if not target_no_anchor:
                    continue
                resolved = (md_path.parent / target_no_anchor).resolve()
                if not resolved.exists():
                    errors.append(f"{rel}:{lineno}: 相对链接目标不存在 -> {raw_target}")
    return errors


def _line_clause_is_retirement_statement(line: str, token: str) -> bool:
    for cell in line.split("|"):
        if token not in cell:
            continue
        for clause in re.split(r"[。；;！？]", cell):
            if token in clause and not any(w in clause for w in RETIREMENT_EXEMPT_WORDS):
                return False
    return True


def check_r3_retired_tokens(root: Path) -> list[str]:
    errors: list[str] = []
    for rel in LIVE_DOCS:
        doc_path = root / rel
        if not doc_path.is_file():
            errors.append(f"{rel}: 活文档缺失")
            continue
        skip_revision = False
        for lineno, line in enumerate(doc_path.read_text(encoding="utf-8").splitlines(), 1):
            if rel == "docs/specs/supervision.md":
                if re.match(r"^##\s+.*修订记录", line):
                    skip_revision = True
                    continue
                if skip_revision and re.match(r"^##\s+", line):
                    skip_revision = False
            if skip_revision:
                continue
            for token in RETIRED_TOKENS:
                if token in line and not _line_clause_is_retirement_statement(line, token):
                    errors.append(f"{rel}:{lineno}: 活文档残留已退役/漂移旧口径 `{token}`")
    return errors


def check_r4_no_plaintext_passwords(root: Path) -> list[str]:
    errors: list[str] = []
    targets: list[Path] = []
    targets.extend(iter_markdown_files(root))
    for sub in ("service", "plugin/dsh-web-supervision/src"):
        base = root / sub
        if base.is_dir():
            targets.extend(sorted(p for p in base.rglob("*") if p.is_file() and p.suffix in {".py", ".js", ".jsx", ".mjs"}))
    tools_dir = root / "tools"
    if tools_dir.is_dir():
        for p in sorted(tools_dir.glob("*.py")):
            if p.name not in {"build_quickstart.py", "repo-check.py"}:
                targets.append(p)
    for path in targets:
        rel = _rel(path, root)
        txt = path.read_text(encoding="utf-8", errors="ignore")
        for lineno, line in enumerate(txt.splitlines(), 1):
            for secret_lit in FORBIDDEN_SECRET_LITERALS:
                if secret_lit in line:
                    errors.append(f"{rel}:{lineno}: 命中红线 02 明文口令残留")
    return errors


def check_r5_single_tgz_and_pcheck(root: Path) -> list[str]:
    errors: list[str] = []
    pkg_json_path = root / "plugin" / "dsh-web-supervision" / "package.json"
    if not pkg_json_path.is_file():
        return ["plugin/dsh-web-supervision/package.json: 文件缺失"]
    pkg = json.loads(pkg_json_path.read_text(encoding="utf-8"))
    ver = pkg.get("version", "")
    dsh_cfg = pkg.get("dsh") or {}
    if dsh_cfg.get("kind") != "plugin" or dsh_cfg.get("appKind") != "business-app":
        errors.append("package.json: 必须声明 dsh.kind='plugin' 且 dsh.appKind='business-app'")
    injects = set((dsh_cfg.get("client") or {}).get("inject") or [])
    bad_inj = injects & FORBIDDEN_INJECT_MODULES
    if bad_inj:
        errors.append(f"package.json: P-CHECK-2 禁止注入已停用模块 {sorted(bad_inj)}")

    toolbox = root / "tools" / "toolbox"
    tgz_files = sorted(toolbox.glob("*.tgz")) if toolbox.is_dir() else []
    expected_name = f"dsh-web-supervision-{ver}.tgz"
    if len(tgz_files) != 1 or tgz_files[0].name != expected_name:
        have = [p.name for p in tgz_files]
        errors.append(f"tools/toolbox/: 必须且仅保留唯一最新包 {expected_name}（当前: {have}）")
    else:
        import tarfile

        with tarfile.open(tgz_files[0], "r:gz") as tf:
            names = set(tf.getnames())
        for req_entry in ("package/package.json", "package/lib/client.js", "package/service/Dockerfile", "package/service/start.sh", "package/service/app/main.py"):
            if req_entry not in names:
                errors.append(f"{expected_name}: 缺少 V3 全栈一体包必需条目 {req_entry}")

    src_dir = root / "plugin" / "dsh-web-supervision" / "src"
    if src_dir.is_dir():
        for p in sorted(src_dir.rglob("*")):
            if p.is_file() and p.suffix in {".js", ".jsx", ".css"}:
                content = p.read_text(encoding="utf-8")
                if re.search(r"https?://(?!localhost|127\.0\.0\.1)", content):
                    errors.append(f"{_rel(p, root)}: P-CHECK-5 前端源码禁止硬编码公网 URL")

    changelog_path = root / "CHANGELOG.md"
    if not changelog_path.is_file():
        errors.append("CHANGELOG.md: 根目录缺少版本更新日志文件")
    elif ver:
        ch_text = changelog_path.read_text(encoding="utf-8")
        if not re.search(rf"^##\s+\[{re.escape(ver)}\]", ch_text, re.MULTILINE):
            errors.append(f"CHANGELOG.md: 缺少当前版本 `## [{ver}]` 更新说明章节")
    return errors


def check_r6_docx_sync(root: Path) -> list[str]:
    warnings: list[str] = []
    for md_rel, docx_rel, build_cmd in DOCX_PAIRS:
        md_p = root / md_rel
        docx_p = root / docx_rel
        if not docx_p.is_file():
            warnings.append(f"{docx_rel}: 配套 Word 手册缺失（请运行 `{build_cmd}`）")
            continue
        if md_p.is_file() and md_p.stat().st_mtime > docx_p.stat().st_mtime + 2.0:
            warnings.append(f"{docx_rel}: 早于 {md_rel} 修改时间（请运行 `{build_cmd}` 重新生成）")
    return warnings


def main() -> int:
    parser = argparse.ArgumentParser(description="dsh-supervision 仓内文档与安全红线巡检")
    parser.add_argument("--strict", action="store_true", help="将 R6 警告升级为失败")
    args = parser.parse_args()

    checks = [
        ("R1 无个人绝对路径残留", check_r1_personal_paths),
        ("R2 Markdown 相对链接有效", check_r2_relative_links),
        ("R3 活文档零退役/漂移旧口径", check_r3_retired_tokens),
        ("R4 零明文口令留存（红线 02）", check_r4_no_plaintext_passwords),
        ("R5 唯一最新 tgz 与 P-CHECK 合规", check_r5_single_tgz_and_pcheck),
    ]
    total_errors = 0
    for title, fn in checks:
        errs = fn(REPO_ROOT)
        if errs:
            print(f"[FAIL] {title} ({len(errs)})")
            for e in errs:
                print(f"  - {e}")
            total_errors += len(errs)
        else:
            print(f"[PASS] {title}")

    r6_warns = check_r6_docx_sync(REPO_ROOT)
    if r6_warns:
        tag = "FAIL" if args.strict else "WARN"
        print(f"[{tag}] R6 .docx 手册同步提示 ({len(r6_warns)})")
        for w in r6_warns:
            print(f"  - {w}")
        if args.strict:
            total_errors += len(r6_warns)
    else:
        print("[PASS] R6 .docx 手册同步提示")

    warn_cnt = 0 if args.strict else len(r6_warns)
    print(f"\nSummary: {total_errors} error(s), {warn_cnt} warning(s)")
    return 1 if total_errors > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
