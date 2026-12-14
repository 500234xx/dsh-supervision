"""开发治理框架契约单测：OpenSpec 活规格、R7 六大链路巡检与 GitHub 协作模板。"""

from __future__ import annotations

import importlib.util
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_governance_assets_present_and_complete():
    required_files = [
        "AGENTS.md",
        "GLOSSARY.md",
        "openspec/config.yaml",
        "openspec/changes/archive/.gitkeep",
        "openspec/specs/auth-roles-org/spec.md",
        "openspec/specs/task-lifecycle-flow/spec.md",
        "openspec/specs/ledger-sync-import/spec.md",
        "openspec/specs/cockpit-calendar-qa/spec.md",
        "openspec/specs/mreport-collab/spec.md",
        "openspec/specs/platform-packaging/spec.md",
        "docs/agents/spec.md",
        "docs/agents/engineering.md",
        "docs/agents/review.md",
        "docs/agents/domain.md",
        "docs/agents/issue-tracker.md",
        "docs/agents/triage-labels.md",
        ".agents/skills/supervision-chain-governance/SKILL.md",
        ".agents/skills/supervision-chain-governance/scripts/audit_chains.py",
        ".agents/skills/openspec-propose/SKILL.md",
        ".agents/skills/openspec-apply-change/SKILL.md",
        ".agents/skills/openspec-archive-change/SKILL.md",
        ".github/pull_request_template.md",
        ".github/ISSUE_TEMPLATE/config.yml",
        ".github/ISSUE_TEMPLATE/bug_report.yml",
        ".github/ISSUE_TEMPLATE/feature_change.yml",
        ".github/workflows/ci.yml",
        ".oxlintrc.json",
        "tools/js-check.mjs",
        "tools/rollout.py",
    ]
    missing = [rel for rel in required_files if not (REPO_ROOT / rel).is_file()]
    assert not missing, f"缺失开发治理必需文件: {missing}"

    agents_txt = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    review_txt = (REPO_ROOT / "docs/agents/review.md").read_text(encoding="utf-8")
    for kw in ("js-check", "rollout.py", "code-review", "0 console/page error"):
        assert kw in agents_txt, f"AGENTS.md 缺少开发后收尾规范关键项: {kw}"
        assert kw in review_txt, f"docs/agents/review.md 缺少开发后收尾规范关键项: {kw}"
    assert "六维代码与产品表面洁净度" in review_txt


def test_r7_chain_governance_passes_on_repo_and_catches_regressions(tmp_path: Path):
    audit = _load_module(
        "test_supervision_audit_chains",
        REPO_ROOT / ".agents/skills/supervision-chain-governance/scripts/audit_chains.py",
    )
    assert audit.audit_chains(REPO_ROOT) == []

    # 回归负测 1：_is_inspector 误混入 _is_admin 必须被拦截
    bad_root = tmp_path / "bad_sep"
    (bad_root / "service" / "app").mkdir(parents=True)
    (bad_root / "service" / "app" / "auth_org.py").write_text(
        "def _is_inspector(username: str) -> bool:\n    return _is_admin(username) or username in _inspectors()\n",
        encoding="utf-8",
    )
    (bad_root / "plugin" / "dsh-web-supervision" / "src" / "app").mkdir(parents=True)
    (bad_root / "plugin" / "dsh-web-supervision" / "src" / "app" / "useRoles.js").write_text(
        "const isInspector = Boolean(me.inspector || me.admin);\n",
        encoding="utf-8",
    )
    sep_errs = audit._check_admin_inspector_separation(bad_root)
    assert any("_is_inspector" in e for e in sep_errs)
    assert any("useRoles.js" in e for e in sep_errs)

    # 回归负测 2：前端源码残留已退役词条必须被拦截
    ui_root = tmp_path / "bad_ui"
    (ui_root / "plugin" / "dsh-web-supervision" / "src" / "features").mkdir(parents=True)
    (ui_root / "plugin" / "dsh-web-supervision" / "src" / "features" / "Demo.jsx").write_text(
        "export const label = '周月报汇总';\n",
        encoding="utf-8",
    )
    ui_errs = audit._check_retired_ui_tokens(ui_root)
    assert any("周月报" in e for e in ui_errs)


def test_repo_check_r1_through_r8_pass_on_repo():
    rc = _load_module("test_supervision_repo_check", REPO_ROOT / "tools" / "repo-check.py")
    assert rc.check_r1_personal_paths(REPO_ROOT) == []
    assert rc.check_r2_relative_links(REPO_ROOT) == []
    assert rc.check_r3_retired_tokens(REPO_ROOT) == []
    assert rc.check_r4_no_plaintext_passwords(REPO_ROOT) == []
    assert rc.check_r5_single_tgz_and_pcheck(REPO_ROOT) == []
    assert rc.check_r7_chain_governance(REPO_ROOT) == []
    assert rc.check_r8_openspec_hygiene(REPO_ROOT) == []


def test_post_dev_js_check_and_rollout_cli_contracts(tmp_path: Path):
    """验证开发后静态门禁（js-check: oxlint no-undef/TDZ/Hooks + Cordis 严格 Proxy）与 rollout 契约。"""
    import shutil
    import subprocess
    import sys

    node_bin = shutil.which("node")
    assert node_bin, "需要 node 运行 js-check.mjs"

    # 1. 正向全仓 js-check 通过
    ok_proc = subprocess.run(
        [node_bin, "--no-warnings", str(REPO_ROOT / "tools/js-check.mjs"), "--strict"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert ok_proc.returncode == 0, f"js-check --strict 失败:\n{ok_proc.stdout}\n{ok_proc.stderr}"

    # 2. 负向验证 js-check 真实拦死 no-undef + rules-of-hooks + React useCallback TDZ + Cordis 漏 inject
    bad_undef_hooks = tmp_path / "BadUndefHooks.jsx"
    bad_undef_hooks.write_text(
        "import React, { useState } from 'react';\n"
        "export function BadUndefHooks({ flag }) {\n"
        "  if (flag) { const [x] = useState(1); return <div>{x}</div>; }\n"
        "  return <UnknownWidget onClick={() => missingFn()} />;\n"
        "}\n",
        encoding="utf-8",
    )
    r_uh = subprocess.run(
        [node_bin, "--no-warnings", str(REPO_ROOT / "tools/js-check.mjs"), "--strict", "--target", str(bad_undef_hooks)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    out_uh = r_uh.stdout + "\n" + r_uh.stderr
    assert r_uh.returncode != 0
    assert "no-undef" in out_uh and "rules-of-hooks" in out_uh

    bad_tdz = tmp_path / "BadTdz.jsx"
    bad_tdz.write_text(
        "import React, { useEffect, useCallback } from 'react';\n"
        "export function BadTdz() {\n"
        "  useEffect(() => { load(); }, [load]);\n"
        "  const load = useCallback(() => 1, []);\n"
        "  return <div>{String(load)}</div>;\n"
        "}\n",
        encoding="utf-8",
    )
    r_tdz = subprocess.run(
        [node_bin, "--no-warnings", str(REPO_ROOT / "tools/js-check.mjs"), "--strict", "--target", str(bad_tdz)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    out_tdz = r_tdz.stdout + "\n" + r_tdz.stderr
    assert r_tdz.returncode != 0
    assert "no-use-before-define" in out_tdz

    bad_host = tmp_path / "bad_host.mjs"
    bad_host.write_text(
        "export const name = 'bad-plugin';\n"
        "export const inject = [];\n"
        "export function apply(ctx) { ctx.connection.fetch.register({ path: '/x', methods: ['GET'], fetch: () => {} }); }\n",
        encoding="utf-8",
    )
    r_host = subprocess.run(
        [node_bin, "--no-warnings", str(REPO_ROOT / "tools/js-check.mjs"), "--strict", "--host", str(bad_host)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_host.returncode != 0 and '未在 export const inject 声明 "connection"' in (r_host.stdout + r_host.stderr)

    # 3. 验证 rollout.py CLI 入口与底座接口解析契约（item 键匹配、仅刷新 running=True 在线实例、HTMLParser 隐藏字段）
    hlp = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools/rollout.py"), "--help"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert hlp.returncode == 0 and "--dry-run" in hlp.stdout

    rollout_mod = _load_module("test_supervision_rollout_mod", REPO_ROOT / "tools/rollout.py")
    cat_entry = rollout_mod._find_catalog_entry(
        {"items": [{"item": "dsh-web-supervision", "version": "2.5.7", "usernames": ["alice", "bob"]}]}
    )
    assert cat_entry is not None and cat_entry["version"] == "2.5.7"
    running_users = rollout_mod._extract_running_instances(
        {
            "instances": [
                {"username": "alice", "running": True},
                {"username": "bob", "running": False},
                {"username": "charlie", "running": True},
            ]
        }
    )
    assert running_users == ["alice", "charlie"]
    hidden_map = rollout_mod._extract_hidden_inputs(
        '<form><input name="_xsrf" value="tok123" type="hidden"><input type="text" name="u"></form>'
    )
    assert hidden_map == {"_xsrf": "tok123"}
