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
    ]
    missing = [rel for rel in required_files if not (REPO_ROOT / rel).is_file()]
    assert not missing, f"缺失开发治理必需文件: {missing}"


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
