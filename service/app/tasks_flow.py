"""督办 2.0 任务全周期流转引擎（1.1 立项发布 → 1.2 主配同构落实与后置合并审批 → 2.2 变更/专责直改/双推最新要求 → 2.3 任务考核）。"""

import asyncio
import base64
import binascii
import datetime
import json
import mimetypes
import os
import re
import urllib.parse

import sqlalchemy as sa
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import bindparam, text

from app.auth_org import (
    PRODUCT_NAME,
    UNASSIGNED_DEPT_LABEL,
    _has_company_readonly_view,
    _has_explicit_executor_role,
    _has_leader_role,
    _inspectors,
    _is_admin,
    _is_in_supervision_scope,
    _is_inspector,
    _load_sup_members_map,
    _my_admin_depts,
    _my_dept_roles,
    _my_head_depts,
    _my_leader_depts,
    _my_supervisor_depts,
    _org_map,
    _real_names_map,
    _require_browser,
    _require_inspector,
    _require_user,
    _user_member_depts,
    _users_directory,
    can_user_view_qc,
    get_org_name,
)
from app.categories import get_category_row, get_l1_l2_dict_rows
from app.db import (
    _jload_dict,
    _jload_list,
    _now_iso,
    _safe_date,
    check_b64_size_limit,
    check_bytes_limit,
    check_content_length_limit,
    date_str_cn,
    engine,
    format_display_code,
    generate_task_code,
    read_upload_bounded,
    today_cn,
)
from app.doc_extract import (
    NoTextExtracted,
    VisionOCRUnavailableError,
    clean_extracted_text,
    extract_text,
    is_doc_name,
    sanitize_filename,
)
from app.ledger_sync import (
    ensure_v25_schema,
    extract_substandard_milestones,
    is_annual_direct_active_category,
    is_task_soft_deleted,
    normalize_flex_date,
    pair_leaders_with_depts,
)
from app.llm import LLMServiceError, call_gateway_json, llm_similar_tasks
from app.task_actions import (
    ROLE_LABELS,
    _ensure_v32_ledger_cols,
    build_my_actions,
    compute_flow_stage,
    compute_held_detail,
    compute_no_progress_fuse_state,
    current_natural_period,
    ensure_rectification_report,
    evaluate_branch_state,
    evaluate_task_state,
    normalize_milestones,
    parse_milestones_col,
    parse_optional_json_dict,
    period_bounds_for_date,
    restore_saved_draft_to_open_report,
    summarize_milestones,
)
from app.xlsx_norm import _STATUS_PCT, normalize_xlsx

VALID_FREQS = ("weekly", "monthly", "quarterly")
VALID_STATUSES = ("推进中", "已完成", "延期", "滞后")
SCORE_TIERS = ("优秀", "良好", "合格", "未完成")

# 通用机构简称规则：默认空字典，禁止在源码中绑定任何特定单位或部门词条；
# 运行时按「数据库 sup_settings > 环境变量 > 基于当前部门列表的无歧义构词派生」三层合并。
_DEFAULT_DEPT_ABBREV_MAP: dict[str, str] = {}
_DEFAULT_DEPT_SHORT_MAP: dict[str, str] = {}

_INST_SUFFIXES = (
    "办公室",
    "委员会",
    "分公司",
    "中心",
    "专班",
    "公司",
    "部",
    "处",
    "室",
    "科",
    "组",
    "站",
    "所",
    "院",
    "局",
)


def derive_unambiguous_dept_aliases(
    org_depts: list[dict] | None,
) -> tuple[dict[str, str], dict[str, str]]:
    """按汉语机构构词规则从当前部门列表自动派生唯一无歧义简称与报表短名（零硬编码）。"""
    rows = [d for d in (org_depts or []) if isinstance(d, dict) and str(d.get("name") or "").strip()]
    enabled = [d for d in rows if d.get("enabled", True)]
    target_rows = enabled or rows
    if not target_rows:
        return {}, {}

    full_names = {str(d["name"]).strip() for d in target_rows}
    candidates_by_dept: dict[str, list[tuple[int, str, bool]]] = {}
    alias_owners: dict[str, set[str]] = {}

    for d in target_rows:
        full_nm = str(d["name"]).strip()
        cand_list: list[tuple[int, str, bool]] = []
        seen_cands: set[str] = set()

        def _add_cand(
            alias: str,
            prio: int,
            with_suffix: bool,
            *,
            _full: str = full_nm,
            _seen: set[str] = seen_cands,
            _cands: list[tuple[int, str, bool]] = cand_list,
        ) -> None:
            al = str(alias or "").strip()
            if not al or len(al) < 2 or al == _full or al in _seen:
                return
            if al in full_names:
                return
            _seen.add(al)
            _cands.append((prio, al, with_suffix))
            alias_owners.setdefault(al, set()).add(_full)

        base_nm = re.sub(r"[（(][^）)]*[）)]", "", full_nm).strip()
        if base_nm and base_nm != full_nm:
            _add_cand(base_nm, 1, True)

        work_nm = base_nm or full_nm
        matched_sfx = ""
        for sfx in _INST_SUFFIXES:
            if work_nm.endswith(sfx) and len(work_nm) > len(sfx):
                matched_sfx = sfx
                break

        if matched_sfx:
            stem = work_nm[: -len(matched_sfx)].strip()
            if matched_sfx == "公司" and len(stem) >= 2:
                _add_cand(stem + "分公司", 2, True)
            elif matched_sfx == "分公司" and len(stem) >= 2:
                _add_cand(stem + "公司", 2, True)
            if len(stem) == 4:
                _add_cand(stem[0] + stem[2] + matched_sfx, 1, True)
                _add_cand(stem[:2] + matched_sfx, 2, True)
                _add_cand(stem[2:] + matched_sfx, 3, True)
                _add_cand(stem, 5, False)
            elif len(stem) >= 5:
                chunks = [stem[i : i + 2] for i in range(0, len(stem) - 1, 2)]
                if len(stem) % 2 == 1 and len(stem) >= 3:
                    tail = stem[-2:]
                    if tail not in chunks:
                        chunks.append(tail)
                if chunks:
                    _add_cand(chunks[0] + matched_sfx, 1, True)
                for i in range(len(chunks)):
                    for j in range(i + 1, len(chunks)):
                        prio = 1 if (i == 0 or j == len(chunks) - 1) else 2
                        _add_cand(chunks[i][0] + chunks[j][0] + matched_sfx, prio, True)
                for ck in chunks[1:]:
                    _add_cand(ck + matched_sfx, 2, True)
                if len(stem) <= 6:
                    _add_cand(stem, 5, False)
            elif len(stem) >= 2:
                _add_cand(stem, 4, False)

        candidates_by_dept[full_nm] = cand_list

    derived_abbrev: dict[str, str] = {}
    derived_short: dict[str, str] = {}

    for full_nm, cand_list in candidates_by_dept.items():
        unique_cands: list[tuple[int, str, bool]] = []
        for prio, al, with_sfx in cand_list:
            if len(alias_owners.get(al, ())) == 1:
                derived_abbrev[al] = full_nm
                unique_cands.append((prio, al, with_sfx))

        base_nm = re.sub(r"[（(][^）)]*[）)]", "", full_nm).strip() or full_nm
        if len(base_nm) <= 4:
            derived_short[full_nm] = base_nm
            continue
        sfx_cands = [x for x in unique_cands if x[2]]
        if sfx_cands:
            sfx_cands.sort(key=lambda x: (x[0], len(x[1])))
            derived_short[full_nm] = sfx_cands[0][1]
        else:
            derived_short[full_nm] = base_nm

    return derived_abbrev, derived_short


def _load_dept_rows_for_alias(conn=None, org_depts: list[dict] | None = None) -> list[dict]:
    if org_depts is not None:
        return list(org_depts)

    def _query(c) -> list[dict]:
        insp = sa.inspect(c)
        if not insp.has_table("departments"):
            return []
        rows = c.execute(
            text("SELECT id, name, enabled FROM departments ORDER BY id")
        ).mappings().all()
        return [dict(r) for r in rows]

    try:
        if conn is not None:
            return _query(conn)
        with engine.connect() as c_new:
            return _query(c_new)
    except Exception:
        return []


def _load_configured_mapping(
    defaults: dict[str, str],
    *,
    env_key: str,
    setting_key: str,
    conn=None,
) -> dict[str, str]:
    """合并派生规则词典、环境变量 JSON 覆盖与后台 sup_settings 运行时覆盖。"""
    merged = dict(defaults)

    def _apply_json(raw_val: str | None) -> None:
        if not raw_val or not str(raw_val).strip():
            return
        try:
            parsed = json.loads(str(raw_val))
        except Exception:
            return
        if not isinstance(parsed, dict):
            return
        for k, v in parsed.items():
            ck = str(k or "").strip()
            if not ck:
                continue
            cv = str(v or "").strip()
            if cv:
                merged[ck] = cv
            else:
                merged.pop(ck, None)

    _apply_json(os.environ.get(env_key))

    def _read_db(c) -> str | None:
        insp = sa.inspect(c)
        if not insp.has_table("sup_settings"):
            return None
        return c.execute(
            text("SELECT value FROM sup_settings WHERE key = :k LIMIT 1"),
            {"k": setting_key},
        ).scalar()

    try:
        if conn is not None:
            _apply_json(_read_db(conn))
        else:
            with engine.connect() as c_new:
                _apply_json(_read_db(c_new))
    except Exception:
        pass
    return merged


def get_dept_abbrev_map(*, conn=None, org_depts: list[dict] | None = None) -> dict[str, str]:
    depts = _load_dept_rows_for_alias(conn=conn, org_depts=org_depts)
    derived_abbrev, _ = derive_unambiguous_dept_aliases(depts)
    base = {**derived_abbrev, **_DEFAULT_DEPT_ABBREV_MAP}
    return _load_configured_mapping(
        base,
        env_key="DSH_SUP_DEPT_ABBREV_MAP",
        setting_key="dept_abbrev_map",
        conn=conn,
    )


def get_dept_short_map(*, conn=None, org_depts: list[dict] | None = None) -> dict[str, str]:
    depts = _load_dept_rows_for_alias(conn=conn, org_depts=org_depts)
    _, derived_short = derive_unambiguous_dept_aliases(depts)
    base = {**derived_short, **_DEFAULT_DEPT_SHORT_MAP}
    return _load_configured_mapping(
        base,
        env_key="DSH_SUP_DEPT_SHORT_MAP",
        setting_key="dept_short_map",
        conn=conn,
    )


def shorten_dept_name(name: str, *, short_map: dict[str, str] | None = None) -> str:
    nm = str(name or "").strip()
    smap = short_map if short_map is not None else get_dept_short_map()
    return smap.get(nm, nm)


def _find_task_by_code_or_display(conn, raw_ref: str):
    """按固定 12 位 code 或易读展示编号 DB-YYYY-NNN（均不区分大小写）定位唯一任务行。"""
    ref = str(raw_ref or "").strip()
    if not ref:
        return None
    exact = conn.execute(
        text("SELECT * FROM sup_tasks WHERE UPPER(code) = :uc LIMIT 1"),
        {"uc": ref.upper()},
    ).mappings().first()
    if exact:
        return exact
    if re.fullmatch(r"DB-\d{4}-\d+", ref, flags=re.IGNORECASE):
        target_upper = ref.upper()
        for row in conn.execute(text("SELECT * FROM sup_tasks ORDER BY id")).mappings().all():
            if format_display_code(row).upper() == target_upper:
                return row
    return None


def build_dept_alias_lookup(org_depts: list[dict], *, abbrev_map: dict[str, str] | None = None) -> dict[str, int]:
    """构建「全称 + 可配置简称词典 → dept_id」精确解析字典（零依赖底座 orgs 组织树）。"""
    enabled = [d for d in org_depts if d.get("enabled", True)]
    all_d = enabled + [d for d in org_depts if not d.get("enabled", True)]
    by_name: dict[str, int] = {}
    for d in all_d:
        nm = (d.get("name") or "").strip()
        if nm and nm not in by_name:
            by_name[nm] = d["id"]

    amap = abbrev_map if abbrev_map is not None else get_dept_abbrev_map(org_depts=org_depts)
    for abbr, full_nm in amap.items():
        if full_nm in by_name and abbr not in by_name:
            by_name[abbr] = by_name[full_nm]
    return by_name


_COMPOUND_ALL_DEPTS_RE = re.compile(
    r"(?:公司)?(?:各部门\s*[、,，/；;&和与及]?\s*各?中心|各中心\s*[、,，/；;&和与及]?\s*各?部门)"
    r"|(?:公司)?(?:全体部门(?:[、,，/；;&和与及]?各?中心)?|全部部门(?:[、,，/；;&和与及]?各?中心)?|所有部门(?:[、,，/；;&和与及]?各?中心)?)"
    r"|公司各部门"
)
_WILDCARD_ALL_SENTINEL = "__WILDCARD_ALL_DEPTS__"


def expand_wildcard_dept_tokens(raw_items: list, org_depts: list[dict]) -> list[str]:
    """零硬编码展开「各部门、各中心 / 各部门、中心 / 各部门 / 各中心 / 全体部门 / 所有部门」等通配词为去重保序的启用部门列表。"""
    valid_rows = [
        d for d in (org_depts or []) if isinstance(d, dict) and str(d.get("name") or "").strip()
    ]
    enabled_rows = [d for d in valid_rows if d.get("enabled", True)] or valid_rows
    all_names = [str(d["name"]).strip() for d in enabled_rows]
    bu_names = [nm for nm in all_names if nm.endswith("部")] or list(all_names)
    zx_names = [nm for nm in all_names if nm.endswith("中心")] or list(all_names)

    stage1_tokens: list[str] = []
    for item in raw_items or []:
        s = str(item or "").strip()
        if not s:
            continue
        pos = 0
        for m in _COMPOUND_ALL_DEPTS_RE.finditer(s):
            before = s[pos : m.start()]
            for sub in re.split(r"[/,，、；;\s]+", before):
                tok = sub.strip()
                if tok:
                    stage1_tokens.append(tok)
            stage1_tokens.append(_WILDCARD_ALL_SENTINEL)
            pos = m.end()
        tail = s[pos:]
        for sub in re.split(r"[/,，、；;\s]+", tail):
            tok = sub.strip()
            if tok:
                stage1_tokens.append(tok)

    expanded: list[str] = []
    idx = 0
    while idx < len(stage1_tokens):
        tok = stage1_tokens[idx]
        nxt = stage1_tokens[idx + 1] if idx + 1 < len(stage1_tokens) else ""
        if tok == _WILDCARD_ALL_SENTINEL:
            expanded.extend(all_names)
            idx += 1
            continue
        if (tok == "各部门" and nxt in ("中心", "各中心")) or (
            tok == "各中心" and nxt in ("部门", "各部门")
        ):
            expanded.extend(all_names)
            idx += 2
            continue
        if tok == "各部门":
            expanded.extend(bu_names)
            idx += 1
            continue
        if tok == "各中心":
            expanded.extend(zx_names)
            idx += 1
            continue
        expanded.append(tok)
        idx += 1

    deduped: list[str] = []
    seen: set[str] = set()
    for t in expanded:
        if t and t not in seen:
            seen.add(t)
            deduped.append(t)
    return deduped


def _match_shared_suffix_dept(
    tok: str, later_tokens: list[str], lookup: dict[str, int]
) -> int | None:
    """支持汉语并列机构共享后缀省略（如「调控、业务、平台、数运中心」→ 依次补全后缀「中心」精确匹配已知部门）。"""
    for later in later_tokens:
        clean_later = re.sub(r"[（(][^）)]*[)）]$", "", later).strip() or later
        if lookup.get(later) is None and lookup.get(clean_later) is None:
            continue
        target = later if lookup.get(later) is not None else clean_later
        for sfx in _INST_SUFFIXES:
            if target.endswith(sfx) and len(target) > len(sfx):
                cand = tok + sfx
                if cand in lookup:
                    return lookup[cand]
                break
    return None


def resolve_dept_names(raw_names: list, org_depts: list[dict]) -> tuple[list[int], list[str]]:
    """将部门名称/简称/通配词数组解析为去重保序的 (dept_ids, unresolved_names)。严禁无中生有塞默认部门。"""
    lookup = build_dept_alias_lookup(org_depts)
    tokens = expand_wildcard_dept_tokens(raw_names, org_depts)
    ids: list[int] = []
    bad: list[str] = []
    for idx, tok in enumerate(tokens):
        if not tok:
            continue
        did = lookup.get(tok)
        if did is None:
            stripped = re.sub(r"[（(][^）)]*[)）]$", "", tok).strip()
            if stripped and stripped != tok:
                if stripped in ("各部门", "各中心") or _COMPOUND_ALL_DEPTS_RE.fullmatch(stripped):
                    sub_ids, sub_bad = resolve_dept_names([stripped], org_depts)
                    for sid in sub_ids:
                        if sid not in ids:
                            ids.append(sid)
                    for sb in sub_bad:
                        if sb not in bad:
                            bad.append(sb)
                    continue
                did = lookup.get(stripped)
        if did is None:
            base_tok = re.sub(r"[（(][^）)]*[)）]$", "", tok).strip() or tok
            did = _match_shared_suffix_dept(base_tok, tokens[idx + 1 :], lookup)
        if did is None:
            if tok not in bad:
                bad.append(tok)
        elif did not in ids:
            ids.append(did)
    return ids, bad


def _clean_user_list(val) -> list[str]:
    """规整有序人员列表（去空、保序；同列表重复保留最后一次出现以符合后置合并）。"""
    if isinstance(val, str):
        raw = [x.strip() for x in re.split(r"[,，、/\s]+", val) if x.strip()]
    elif isinstance(val, list):
        raw = [str(x or "").strip() for x in val if str(x or "").strip()]
    else:
        raw = []
    dedup_rev: list[str] = []
    for u in reversed(raw):
        if u not in dedup_rev:
            dedup_rev.append(u)
    return list(reversed(dedup_rev))


def _task_lines(conn, task_id: int) -> list:
    return (
        conn.execute(
            text(
                "SELECT * FROM sup_task_depts WHERE task_id = :i"
                " ORDER BY CASE WHEN kind = 'resp' THEN 0 ELSE 1 END, id"
            ),
            {"i": task_id},
        )
        .mappings()
        .all()
    )


def line_leaders(line) -> list[str]:
    """统一提取支线有序牵头领导列表（兼容 JSON 字符串、数组与单列字段）。"""
    raw = line.get("lead_leaders")
    parsed = raw if isinstance(raw, list) else _jload_list(raw)
    cleaned = _clean_user_list(parsed)
    if not cleaned and line.get("lead_leader"):
        cleaned = _clean_user_list([line.get("lead_leader")])
    return cleaned


def line_dept_heads(line, *, include_org_heads: bool = False, conn=None) -> list[str]:
    """统一提取支线部门负责人列表（支持多选或签；未单独覆写 dept_heads 时可按需并入本部门配置的多位负责人）。"""
    raw = line.get("dept_heads")
    parsed = raw if isinstance(raw, list) else _jload_list(raw)
    cleaned = _clean_user_list(parsed)
    single = str(line.get("dept_head") or "").strip()
    if single and single not in cleaned:
        cleaned.insert(0, single)
    if include_org_heads and not parsed and line.get("dept_id") is not None:
        try:
            did = int(line["dept_id"])
            if conn is not None:
                from app.auth_org import _get_dept_heads_in_tx

                for u in _get_dept_heads_in_tx(conn, did):
                    cu = str(u or "").strip()
                    if cu and cu not in cleaned:
                        cleaned.append(cu)
            else:
                org = _org_map()
                d_obj = next(
                    (d for d in (org.get("departments") or []) if int(d["id"]) == did),
                    None,
                )
                for u in ((d_obj or {}).get("roles") or {}).get("heads") or []:
                    cu = str(u or "").strip()
                    if cu and cu not in cleaned:
                        cleaned.append(cu)
        except Exception:
            pass
    return cleaned


def _unapproved_report_depts(conn, task_id: int) -> set[int]:
    return set(
        conn.execute(
            text(
                "SELECT DISTINCT dept_id FROM sup_reports"
                " WHERE task_id = :t AND status IN ('open', 'flow') AND dept_id IS NOT NULL"
            ),
            {"t": task_id},
        )
        .scalars()
        .all()
    )


def _is_branch_score_locked(line, unapproved_depts: set[int]) -> bool:
    """判定支线是否已在前轮四档评定中达标锁定（优秀/良好/合格且无新未审填报）。"""
    return (
        line["line_status"] == "line_completed"
        and str(line.get("score") or "").strip() in ("优秀", "良好", "合格")
        and line["dept_id"] not in unapproved_depts
    )


def _void_open_reports(conn, task_id: int, dept_id: int | None = None) -> None:
    """当支线结项或整单归档时，作废历史未提交的 open 周期单，杜绝分母虚增与归档后越权补交。"""
    if dept_id is not None:
        conn.execute(
            text(
                "UPDATE sup_reports SET status = 'voided', report_status = '已作废'"
                " WHERE task_id = :t AND dept_id = :d AND status = 'open' AND submitted_at IS NULL"
            ),
            {"t": task_id, "d": dept_id},
        )
    else:
        conn.execute(
            text(
                "UPDATE sup_reports SET status = 'voided', report_status = '已作废'"
                " WHERE task_id = :t AND status = 'open' AND submitted_at IS NULL"
            ),
            {"t": task_id},
        )


def _withdraw_branch_inflight_orders(conn, task_id: int, dept_id: int) -> None:
    """支线标准/时限/频率/执行人变更时，先无损暂存原在途填报草稿与佐证附件，再撤回在途未结周期填报与销项审批工单。"""
    insp = sa.inspect(conn)
    td_cols = _ensure_v32_ledger_cols(conn)
    if "saved_draft" in td_cols and insp.has_table("sup_reports"):
        inflight_reps = conn.execute(
            text(
                "SELECT * FROM sup_reports"
                " WHERE task_id = :t AND dept_id = :d AND status IN ('open', 'flow')"
                " ORDER BY CASE WHEN status = 'flow' THEN 1 ELSE 0 END DESC, id DESC"
            ),
            {"t": task_id, "d": dept_id},
        ).mappings().all()
        if inflight_reps:
            rids = [int(rp["id"]) for rp in inflight_reps]
            att_ids: list[int] = []
            if rids and insp.has_table("sup_attachments"):
                att_ids = [
                    int(aid)
                    for aid in conn.execute(
                        text(
                            "SELECT id FROM sup_attachments"
                            " WHERE task_id = :t AND entity_type = 'report' AND entity_id IN :rids"
                            " ORDER BY id ASC"
                        ).bindparams(bindparam("rids", expanding=True)),
                        {"t": task_id, "rids": rids},
                    ).scalars().all()
                ]
            src_rp = next(
                (
                    rp
                    for rp in inflight_reps
                    if str(rp.get("progress_note") or "").strip()
                    or rp.get("progress_pct") is not None
                    or str(rp.get("delay_note") or "").strip()
                    or str(rp.get("completed_date") or "").strip()
                ),
                inflight_reps[0] if att_ids else None,
            )
            if src_rp is not None:
                prev_sd = parse_optional_json_dict(
                    conn.execute(
                        text(
                            "SELECT saved_draft FROM sup_task_depts"
                            " WHERE task_id = :t AND dept_id = :d LIMIT 1"
                        ),
                        {"t": task_id, "d": dept_id},
                    ).scalar()
                )
                prev_att_ids = [
                    int(x)
                    for x in ((prev_sd or {}).get("attachment_ids") or [])
                    if str(x).isdigit()
                ]
                merged_att_ids = list(dict.fromkeys(prev_att_ids + att_ids))
                draft_payload = {
                    "report_status": str(
                        src_rp.get("report_status")
                        or (prev_sd or {}).get("report_status")
                        or "推进中"
                    ),
                    "progress_note": str(
                        src_rp.get("progress_note")
                        or (prev_sd or {}).get("progress_note")
                        or ""
                    ),
                    "progress_pct": (
                        src_rp.get("progress_pct")
                        if src_rp.get("progress_pct") is not None
                        else (prev_sd or {}).get("progress_pct")
                    ),
                    "delay_note": str(
                        src_rp.get("delay_note")
                        or (prev_sd or {}).get("delay_note")
                        or ""
                    ),
                    "completed_date": str(
                        src_rp.get("completed_date")
                        or (prev_sd or {}).get("completed_date")
                        or ""
                    ),
                    "attachment_ids": merged_att_ids,
                    "from_report_id": int(src_rp["id"]),
                    "restored_report_id": None,
                    "saved_at": _now_iso(),
                }
                conn.execute(
                    text(
                        "UPDATE sup_task_depts SET saved_draft = :sd"
                        " WHERE task_id = :t AND dept_id = :d"
                    ),
                    {
                        "sd": json.dumps(draft_payload, ensure_ascii=False),
                        "t": task_id,
                        "d": dept_id,
                    },
                )

    conn.execute(
        text(
            "UPDATE sup_reports SET status = 'voided', report_status = '已作废'"
            " WHERE task_id = :t AND dept_id = :d AND status IN ('open', 'flow')"
        ),
        {"t": task_id, "d": dept_id},
    )
    conn.execute(
        text(
            "UPDATE sup_steps SET status = 'voided'"
            " WHERE task_id = :t AND status IN ('active', 'pending')"
            " AND ((stage = 'report' AND dept_id = :d) OR stage = 'completion')"
        ),
        {"t": task_id, "d": dept_id},
    )


def _line_people(line) -> set[str]:
    ppl = {
        p
        for p in (
            line.get("executor"),
            line.get("supervisor_head"),
            line.get("dept_admin"),
            line.get("dept_head"),
            line.get("lead_leader"),
        )
        if p
    }
    ppl.update(line_leaders(line))
    ppl.update(line_dept_heads(line, include_org_heads=False))
    return ppl


def _task_people(task, lines=None) -> set[str]:
    ppl = {
        p
        for p in (
            task["executor"],
            task["lead_leader"],
            task["issue_leader"],
        )
        if p
    }
    ppl.update(_jload_list(task.get("issue_leaders")))
    for l in lines or []:
        ppl.update(_line_people(l))
    return ppl


def _task_visible(
    task,
    username: str,
    inspectors: set[str],
    dept_roles_of: set[int],
    involved: set[int] | None = None,
    people: set[str] | None = None,
    *,
    member_depts: set[int] | None = None,
    is_leader_user: bool | None = None,
) -> bool:
    """可见范围唯一口径（v2.5.3 严格管运分离）：
    - 督办专责见全公司全部任务（督办/平台管理员不自动附带全公司任务视野）；
    - 部门负责人/部门管理员见本部门涉办任务；
    - 领导（不区分大领导/分管领导）严格仅见本人作为任务下达领导或牵头领导的任务（分管部门配置不越权开放视野）；
    - 普通经办人见本人参办及所属非领导部门任务。
    """
    if username in inspectors:
        return True
    depts = involved if involved is not None else ({task["dept_id"]} if task["dept_id"] else set())
    if depts & set(dept_roles_of):
        return True
    if people is not None:
        if username in people:
            return True
    elif username in _task_people(task):
        return True
    ldr_flag = _has_leader_role(username) if is_leader_user is None else is_leader_user
    if not ldr_flag:
        my_mem_depts = member_depts if member_depts is not None else _user_member_depts(username)
        if depts & set(my_mem_depts):
            return True
    return False


def _compute_lead_eq_issue(cat_fields: dict, issue_leaders: list[str], branch_rows: list[dict]) -> bool:
    """自动标识同一人是否跨级重复出现在支线节点与任务下达领导（触发同人后置合并）。"""
    issue_set = set(issue_leaders) if cat_fields.get("issue_leader", True) else set()
    for br in branch_rows:
        sup = (br.get("supervisor_head") or "") if cat_fields.get("supervisor_head", True) else ""
        dh = (br.get("dept_head") or "") if cat_fields.get("dept_head", True) else ""
        lls = line_leaders(br) if cat_fields.get("lead_leader", True) else []
        chain = [u for u in ([sup, dh] + lls) if u]
        if len(chain) != len(set(chain)):
            return True
        if issue_set and (set(chain) & issue_set):
            return True
    return False


def recompute_task_aggregates(
    conn,
    task_id: int,
    today: datetime.date | None = None,
    *,
    sync_deadline: bool = False,
    preserve_task_deadline: bool = False,
) -> dict:
    """零歧义整单状态与进度合并公式：
    - 整单主进度 = 主办（resp）支线进度均值；配合（coop）进度独立存 coop_progress_pct，绝不混算；
    - 整单主完成时限：专责直改/立项指定时保留任务级 deadline；支线承接/变更审结（sync_deadline=True）或原时限为空时取主办最晚时限；
    - 任一主办支线超期 -> 整单标滞后并记录 overdue_resp_depts（红标点名超期主办部门）；
    - 主办均正常、仅配合支线超期 -> 整单主状态保持推进中，记录 coop_lag_depts（独立黄标 [配合滞后：××]）。
    """
    today_d = today or today_cn()
    today_iso = today_d.isoformat()
    task = conn.execute(
        text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
    ).mappings().first()
    if not task:
        return {}
    lines = _task_lines(conn, task_id)
    dept_names = {
        r.id: r.name
        for r in conn.execute(text("SELECT id, name FROM departments")).all()
    }
    resp_lines = [l for l in lines if l["kind"] == "resp"]

    def _avg_pct(subset) -> float | None:
        if not subset:
            return None
        vals = []
        any_reported = False
        for l in subset:
            if l["line_status"] in ("line_completed", "archived"):
                vals.append(100.0 if l["progress_pct"] is None else float(l["progress_pct"]))
                any_reported = True
            elif l["progress_pct"] is not None:
                vals.append(float(l["progress_pct"]))
                any_reported = True
            else:
                vals.append(0.0)
        return round(sum(vals) / len(vals), 1) if any_reported else None

    resp_pct = _avg_pct(resp_lines)
    coop_pct = None

    resp_deadlines = [
        str(l["deadline"]).strip()
        for l in resp_lines
        if l["deadline"] and _safe_date(l["deadline"])
    ]
    cur_task_dl = str(task["deadline"] or "").strip()
    if preserve_task_deadline:
        main_deadline = cur_task_dl
    elif sync_deadline and resp_deadlines:
        main_deadline = max(resp_deadlines)
    elif cur_task_dl:
        main_deadline = cur_task_dl
    else:
        main_deadline = max(resp_deadlines) if resp_deadlines else ""

    task_state = evaluate_task_state(
        {**dict(task), "deadline": main_deadline},
        lines,
        dept_names=dept_names,
        today_iso=today_iso,
    )
    overdue_resp = task_state["overdue_resp_depts"]
    coop_lag = task_state["coop_lag_depts"]

    if task["stage"] == "archived":
        main_status = "已完成"
    elif overdue_resp:
        main_status = "滞后"
    elif task["stage"] == "pending_accept":
        main_status = "待承接"
    elif any(l["report_status"] == "延期" for l in resp_lines):
        main_status = "延期"
    elif any(l["report_status"] == "滞后" for l in resp_lines):
        main_status = "滞后"
    elif resp_lines and all(l["line_status"] in ("line_completed", "archived") for l in resp_lines):
        main_status = "已完成"
    else:
        main_status = "推进中"

    notes = []
    distinct_notes = {
        str(l["progress_note"]).strip()
        for l in resp_lines
        if str(l.get("progress_note") or "").strip()
    }
    if len(resp_lines) > 1 and len(distinct_notes) == 1:
        notes.append(next(iter(distinct_notes)))
    else:
        for l in resp_lines:
            if l["progress_note"]:
                dnm = dept_names.get(l["dept_id"], "")
                notes.append(
                    f"{dnm}：{l['progress_note']}"
                    if len(resp_lines) > 1 and dnm
                    else l["progress_note"]
                )
    main_progress = "；".join(notes) if notes else (task["progress"] or "")

    conn.execute(
        text(
            "UPDATE sup_tasks SET"
            " deadline = :dl,"
            " progress_pct = :rp,"
            " coop_progress_pct = :cp,"
            " overdue_resp_depts = :ord,"
            " coop_lag_depts = :cld,"
            " status = :st,"
            " progress = :pg"
            " WHERE id = :i"
        ),
        {
            "dl": main_deadline,
            "rp": resp_pct,
            "cp": coop_pct,
            "ord": json.dumps(overdue_resp, ensure_ascii=False),
            "cld": json.dumps(coop_lag, ensure_ascii=False),
            "st": main_status,
            "pg": main_progress,
            "i": task_id,
        },
    )
    return {
        "deadline": main_deadline,
        "progress_pct": resp_pct,
        "coop_progress_pct": coop_pct,
        "overdue_resp_depts": overdue_resp,
        "coop_lag_depts": coop_lag,
        "status": main_status,
    }


def build_deduped_steps(
    raw_pairs: list[tuple[str, str]],
    later_users: set[str] | None = None,
    later_label: str = "上级汇总节点",
) -> list[dict]:
    """同人后置合并 + 同层多领导并行会签引擎：
    - 同一层级（相同 role）内对重复用户去重，多位不同领导并列激活、实行并行会签（须全部审过才进入下一层级）；
    - 若同一人在后续不同层级（或 later_users）再次出现，前序节点标 merged 自动跳过，留至最高节点统一签批一次；
    - 首个可执行层级的所有非合并节点同步标 active，后续层级标 pending。
    """
    later = set(later_users or set())
    valid: list[tuple[str, str]] = []
    seen_same_role: set[tuple[str, str]] = set()
    for role, u in raw_pairs:
        u_clean = str(u or "").strip()
        if not u_clean:
            continue
        if (role, u_clean) in seen_same_role:
            continue
        seen_same_role.add((role, u_clean))
        valid.append((role, u_clean))

    built: list[dict] = []
    first_active_role: str | None = None
    first_layer_closed = False
    for idx, (role, user) in enumerate(valid):
        appears_later_in_chain = any(u2 == user and r2 != role for r2, u2 in valid[idx + 1 :])
        appears_in_summary = user in later
        if appears_later_in_chain or appears_in_summary:
            target_desc = later_label if appears_in_summary and not appears_later_in_chain else "后续更高节点"
            built.append(
                {
                    "step_no": idx + 1,
                    "role": role,
                    "approver": user,
                    "status": "merged",
                    "comment": f"同人后置合并（留至{target_desc}统一签批一次）",
                }
            )
        else:
            if first_active_role is None:
                first_active_role = role
                st = "active"
            elif not first_layer_closed and role == first_active_role:
                st = "active"
            else:
                first_layer_closed = True
                st = "pending"
            built.append(
                {
                    "step_no": idx + 1,
                    "role": role,
                    "approver": user,
                    "status": st,
                    "comment": "",
                }
            )
    return built


def insert_step_rows(
    conn,
    *,
    task_id: int,
    stage: str,
    round_no: int,
    step_defs: list[dict],
    report_id: int | None = None,
    dept_id: int | None = None,
    step_group: str = "branch",
) -> int:
    """将步骤写入 sup_steps，返回需要人工审批（active/pending）的步骤数；同步记录 active 步骤的 activated_at。"""
    actionable = 0
    now_iso = _now_iso()
    has_act_col = "activated_at" in {
        c["name"] for c in sa.inspect(conn).get_columns("sup_steps")
    }
    act_col_sql = ", activated_at" if has_act_col else ""
    act_val_sql = ", :act_at" if has_act_col else ""
    for sd in step_defs:
        if sd["status"] in ("active", "pending"):
            actionable += 1
        params = {
            "t": task_id,
            "st": stage,
            "rid": report_id,
            "d": dept_id,
            "sg": step_group,
            "r": round_no,
            "n": sd["step_no"],
            "ro": sd["role"],
            "ap": sd["approver"],
            "s": sd["status"],
            "cm": sd.get("comment") or "",
            "acted": now_iso if sd["status"] == "merged" else None,
            "now": now_iso,
        }
        if has_act_col:
            params["act_at"] = now_iso if sd["status"] in ("active", "merged") else None
        conn.execute(
            text(
                "INSERT INTO sup_steps"
                " (task_id, stage, report_id, dept_id, step_group, round, step_no,"
                f"  role, approver, kind, status, comment, acted_at, created_at{act_col_sql})"
                f" VALUES (:t, :st, :rid, :d, :sg, :r, :n, :ro, :ap, 'approve', :s, :cm, :acted, :now{act_val_sql})"
            ),
            params,
        )
    return actionable


def _ensure_branch_events_table(conn) -> None:
    """确保部门错派退回/跨部门转发事件表存在（兼容未跑 0026 的内存单元测试库）。"""
    insp = sa.inspect(conn)
    if insp.has_table("sup_branch_events"):
        return
    conn.execute(
        text(
            "CREATE TABLE IF NOT EXISTS sup_branch_events ("
            " id INTEGER PRIMARY KEY,"
            " task_id INTEGER NOT NULL,"
            " from_dept_id INTEGER NOT NULL,"
            " to_dept_id INTEGER,"
            " branch_kind TEXT NOT NULL DEFAULT 'resp',"
            " action TEXT NOT NULL,"
            " actor TEXT NOT NULL,"
            " comment TEXT NOT NULL DEFAULT '',"
            " resolved_at TEXT,"
            " created_at TEXT NOT NULL"
            ")"
        )
    )


def _ensure_leader_reports_table(conn) -> None:
    """确保牵头领导向任务下达领导阶段汇报表存在（兼容内存单元测试库）。"""
    insp = sa.inspect(conn)
    if insp.has_table("sup_leader_reports"):
        return
    conn.execute(
        text(
            "CREATE TABLE IF NOT EXISTS sup_leader_reports ("
            " id INTEGER PRIMARY KEY,"
            " task_id INTEGER NOT NULL,"
            " author TEXT NOT NULL,"
            " target_leaders TEXT NOT NULL DEFAULT '[]',"
            " summary TEXT NOT NULL,"
            " status TEXT NOT NULL DEFAULT 'pending',"
            " reply_comment TEXT NOT NULL DEFAULT '',"
            " replied_by TEXT,"
            " replied_at TEXT,"
            " created_at TEXT NOT NULL"
            ")"
        )
    )


RETURN_STAGE_LABELS: dict[str, str] = {
    "accept": "完成标准退回",
    "report": "进展填报退回",
    "completion": "销项评定退回",
    "change": "任务变更退回",
    "return_inspector": "错派退回专责",
}


def _ensure_task_notices_table(conn) -> None:
    """兼容仅跑 Base.metadata.create_all() 的 SQLite 内存单元测试库；PostgreSQL 生产库严格由 Alembic 0031 保障。"""
    if conn.dialect.name != "sqlite":
        return
    if sa.inspect(conn).has_table("sup_task_notices"):
        return
    conn.execute(
        text(
            "CREATE TABLE IF NOT EXISTS sup_task_notices ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " task_id INTEGER NOT NULL,"
            " dept_id INTEGER,"
            " notice_kind TEXT NOT NULL DEFAULT 'return_notice',"
            " ref_stage TEXT NOT NULL DEFAULT '',"
            " ref_id INTEGER,"
            " actor TEXT NOT NULL DEFAULT '',"
            " comment TEXT NOT NULL DEFAULT '',"
            " target_username TEXT NOT NULL,"
            " target_role TEXT NOT NULL DEFAULT '',"
            " acked_at TEXT,"
            " created_at TEXT NOT NULL"
            ")"
        )
    )


def _has_task_links_relation_col(conn) -> bool:
    """只读检测 sup_task_links 是否已含 relation_type 列（绝不在只读查询中执行 DDL 或吞异常）。"""
    insp = sa.inspect(conn)
    if not insp.has_table("sup_task_links"):
        return False
    return "relation_type" in {c["name"] for c in insp.get_columns("sup_task_links")}


def _ensure_task_links_relation_col(conn) -> bool:
    """写路径兼容仅跑 Base.metadata.create_all() 的 SQLite 内存单元测试库；PostgreSQL 严格由 Alembic 0031 保障。"""
    if _has_task_links_relation_col(conn):
        return True
    if conn.dialect.name != "sqlite":
        return False
    conn.execute(
        text("ALTER TABLE sup_task_links ADD COLUMN relation_type TEXT NOT NULL DEFAULT 'related'")
    )
    return True


def _emit_return_notices(
    conn,
    *,
    task_id: int,
    dept_ids: list[int] | None,
    ref_stage: str,
    ref_id: int | None,
    actor: str,
    comment: str,
    exclude_users: set[str] | None = None,
    extra_targets: list[tuple[str, str, int | None]] | None = None,
    inspectors_set: set[str] | None = None,
    now_iso: str,
) -> int:
    """任务退回后向对应部门中心负责人/管理员、牵头领导、督办专责写入「退回知晓」进入【待我处理】（操作人本人与已获重提待办者不重复推）。"""
    _ensure_task_notices_table(conn)
    task = conn.execute(
        text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
    ).mappings().first()
    if not task:
        return 0
    lines = _task_lines(conn, task_id)
    target_dids = [int(d) for d in (dept_ids or []) if d]
    matched_lines = (
        [l for l in lines if int(l["dept_id"]) in target_dids]
        if target_dids
        else [l for l in lines if l.get("kind") == "resp"]
    )
    if not matched_lines:
        matched_lines = lines

    excluded = {str(actor or "").strip()} | {str(u or "").strip() for u in (exclude_users or set())}
    excluded.discard("")

    dept_role_rows: dict[int, list[tuple[str, str]]] = {}
    eff_dids = sorted({int(l["dept_id"]) for l in matched_lines if l.get("dept_id")})
    if eff_dids:
        for dr in conn.execute(
            text(
                "SELECT dept_id, username, role FROM dept_roles"
                " WHERE dept_id IN :ds AND role IN ('head', 'admin')"
            ).bindparams(bindparam("ds", expanding=True)),
            {"ds": eff_dids},
        ).mappings().all():
            dept_role_rows.setdefault(int(dr["dept_id"]), []).append(
                (str(dr["username"] or "").strip(), "dept_head" if dr["role"] == "head" else "dept_admin")
            )

    # 每个接收人记录 (dept_id, target_role)，按职责优先级去重
    targets: dict[str, tuple[int | None, str]] = {}

    def _add_target(username: str, role_code: str, did: int | None) -> None:
        u = str(username or "").strip()
        if not u or u in excluded:
            return
        if u not in targets:
            targets[u] = (did, role_code)

    for u, rc, did in extra_targets or []:
        _add_target(u, rc, did)

    matched_resp_lines = [ln for ln in matched_lines if ln.get("kind") == "resp"]
    has_explicit_resp_ll = False
    for ln in matched_lines:
        did = int(ln["dept_id"])
        if ln.get("dept_head"):
            _add_target(ln["dept_head"], "dept_head", did)
        if ln.get("dept_admin"):
            _add_target(ln["dept_admin"], "dept_admin", did)
        for u, rc in dept_role_rows.get(did, []):
            _add_target(u, rc, did)
        lls = line_leaders(ln)
        if ln.get("kind") == "resp" and lls:
            has_explicit_resp_ll = True
        for ll in lls:
            _add_target(ll, "lead_leader", did)

    # 仅在受影响主办支线均未显式配置分管牵头领导时，才回退整单旧列 task.lead_leader（绝不误推他线或配合支线）
    if matched_resp_lines and not has_explicit_resp_ll and task.get("lead_leader"):
        _add_target(task["lead_leader"], "lead_leader", eff_dids[0] if len(eff_dids) == 1 else None)

    primary_did = eff_dids[0] if len(eff_dids) == 1 else None
    eff_inspectors = set(inspectors_set) if inspectors_set is not None else set()
    for insp_u in sorted(eff_inspectors):
        _add_target(insp_u, "inspector", primary_did)

    inserted = 0
    for u, (did, rc) in targets.items():
        conn.execute(
            text(
                "INSERT INTO sup_task_notices"
                " (task_id, dept_id, notice_kind, ref_stage, ref_id, actor, comment,"
                "  target_username, target_role, acked_at, created_at)"
                " VALUES (:t, :d, 'return_notice', :rs, :rid, :a, :cm, :tu, :tr, NULL, :now)"
            ),
            {
                "t": task_id,
                "d": did,
                "rs": ref_stage,
                "rid": ref_id,
                "a": actor,
                "cm": str(comment or "").strip(),
                "tu": u,
                "tr": rc,
                "now": now_iso,
            },
        )
        inserted += 1
    return inserted


def _ack_notice_in_tx(conn, notice_id: int, *, actor: str, now_iso: str) -> tuple[bool, JSONResponse | None]:
    if not sa.inspect(conn).has_table("sup_task_notices"):
        return False, JSONResponse({"error": "知晓记录不存在"}, status_code=404)
    row = conn.execute(
        text("SELECT * FROM sup_task_notices WHERE id = :i"), {"i": notice_id}
    ).mappings().first()
    if not row:
        return False, JSONResponse({"error": "知晓记录不存在"}, status_code=404)
    if row["target_username"] != actor:
        return False, JSONResponse({"error": "仅接收人本人可确认该知晓提醒"}, status_code=403)
    if row["acked_at"]:
        return False, None
    conn.execute(
        text("UPDATE sup_task_notices SET acked_at = :now WHERE id = :i AND acked_at IS NULL"),
        {"now": now_iso, "i": notice_id},
    )
    return True, None


async def sup_notice_ack(notice_id: int, request: Request):
    """确认知晓任务退回等变动提醒（清除该条「待我处理」知晓项）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    now_iso = _now_iso()
    with engine.begin() as conn:
        changed, ack_err = _ack_notice_in_tx(conn, notice_id, actor=actor, now_iso=now_iso)
        if ack_err:
            return ack_err
    return {"ok": True, "changed": changed}


def _load_leader_reports(
    conn,
    task_id: int,
    *,
    caller: str,
    att_map: dict,
    real_names: dict[str, str],
) -> list[dict]:
    if not sa.inspect(conn).has_table("sup_leader_reports"):
        return []
    rows = conn.execute(
        text("SELECT * FROM sup_leader_reports WHERE task_id = :t ORDER BY id DESC"),
        {"t": task_id},
    ).mappings().all()
    out: list[dict] = []
    for r in rows:
        targets = _jload_list(r.get("target_leaders"))
        au = str(r["author"] or "")
        rb = str(r.get("replied_by") or "")
        can_rev = bool(r["status"] == "pending" and caller and caller in targets)
        out.append(
            {
                "id": r["id"],
                "task_id": r["task_id"],
                "author": au,
                "author_name": real_names.get(au, au) if au else "",
                "target_leaders": targets,
                "target_leader_names": [real_names.get(u, u) for u in targets if u],
                "summary": r["summary"] or "",
                "status": r["status"] or "pending",
                "reply_comment": r.get("reply_comment") or "",
                "replied_by": rb,
                "replied_by_name": real_names.get(rb, rb) if rb else "",
                "replied_at": str(r.get("replied_at") or ""),
                "created_at": str(r.get("created_at") or ""),
                "attachments": att_map.get(("leader_report", r["id"]), []),
                "can_review": can_rev,
            }
        )
    return out


def _load_branch_events(conn, task_id: int, dept_names: dict[int, str]) -> list[dict]:
    insp = sa.inspect(conn)
    if not insp.has_table("sup_branch_events"):
        return []
    rows = conn.execute(
        text("SELECT * FROM sup_branch_events WHERE task_id = :t ORDER BY id ASC"),
        {"t": task_id},
    ).mappings().all()
    return [
        {
            "id": r["id"],
            "task_id": r["task_id"],
            "from_dept_id": r["from_dept_id"],
            "from_dept_name": dept_names.get(r["from_dept_id"], f"#{r['from_dept_id']}"),
            "to_dept_id": r["to_dept_id"],
            "to_dept_name": dept_names.get(r["to_dept_id"], "") if r.get("to_dept_id") else "",
            "branch_kind": r.get("branch_kind") or "resp",
            "action": r["action"],
            "actor": r["actor"],
            "comment": r.get("comment") or "",
            "resolved_at": str(r.get("resolved_at") or ""),
            "created_at": str(r.get("created_at") or ""),
        }
        for r in rows
    ]


def _branch_role_pairs(cat_fields: dict, branch, conn=None) -> list[tuple[str, str]]:
    """按任务类别启用的角色字段构建单支线审批层级：部门负责人（多选或签）→ 本线牵头领导（同层多人并行会签）。"""
    pairs: list[tuple[str, str]] = []
    if cat_fields.get("supervisor_head", False) and branch.get("supervisor_head"):
        pairs.append(("supervisor_head", branch["supervisor_head"]))
    if cat_fields.get("dept_head", True):
        for hu in line_dept_heads(branch, include_org_heads=True, conn=conn):
            pairs.append(("dept_head", hu))
    if cat_fields.get("lead_leader", True):
        for u in line_leaders(branch):
            pairs.append(("lead_leader", u))
    return pairs


def should_escalate_report_to_issue_leader(
    cat_fields: dict,
    task_row,
    line_row,
    report_status: str,
    today_d: datetime.date | None = None,
) -> bool:
    """判定本次周期进展填报是否须升级推送任务下达领导把关（填报提交与专责直改链路重建同源共用）：
    - 延期/滞后异常及「已完成」办结填报必推任务下达领导审批（常规任务终审通过即直接归档，无需二次四档打分）；
    - 无牵头领导单级支线直推；
    - 进入最后周期（完成时限落在本周或已超期）自动升级推送下达领导。
    """
    st = str(report_status or "").strip()
    if st in ("延期", "滞后", "已完成"):
        return True
    branch_leaders = line_leaders(line_row) if cat_fields.get("lead_leader", True) else []
    if not branch_leaders:
        return True
    _, cur_week_end = current_natural_period("weekly", today_d or today_cn())
    eff_dl = str(line_row.get("deadline") or task_row.get("deadline") or "").strip()[:10]
    dl_d = _safe_date(eff_dl)
    we_d = _safe_date(cur_week_end)
    return bool(dl_d and we_d and dl_d <= we_d)


def _task_issue_leaders(cat_fields: dict, task) -> list[str]:
    if not cat_fields.get("issue_leader", True):
        return []
    ils = _clean_user_list(_jload_list(task.get("issue_leaders")))
    if not ils and task.get("issue_leader"):
        ils = [task["issue_leader"]]
    return ils


def _task_primary_lead_leaders(cat_fields: dict, lines: list, task=None) -> list[str]:
    """提取整单任务牵头领导（由主办支线的分管/牵头领导担任，向任务下达领导总负责）。"""
    if not cat_fields.get("lead_leader", True):
        return []
    out: list[str] = []
    for l in lines or []:
        if l.get("kind") == "resp":
            for u in line_leaders(l):
                if u and u not in out:
                    out.append(u)
    if not out and task and task.get("lead_leader"):
        out = _clean_user_list([task["lead_leader"]])
    return out


def _accept_summary_pairs(cat_fields: dict, task, lines: list) -> list[tuple[str, str]]:
    """构建 1.2 全单确认完成标准汇总阶段的签批序列：
    各中心/部门支线已在支线环节经「本部门负责人 → 本部门分管领导」审过，
    全部支线审过之后统一汇总呈送「任务下达领导（大领导）」终审生效。
    """
    ils = _task_issue_leaders(cat_fields, task)
    return [("issue_leader", u) for u in ils]


def _advance_accept_convergence(conn, task_id: int) -> None:
    """检查 1.2 所有主办支线是否均已完成本线审批（配合支线仅指派与已知晓，零阻塞主流程）：
    - 若全部主办支线均达 branch_approved：
      * 若存在全单汇总签批序列（任务下达领导终审）：生成 summary 步；
      * 否则：整单直接转为 active 生效，所有主办支线进入 active 在办态！
    """
    task = conn.execute(
        text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
    ).mappings().first()
    if not task or task["stage"] != "pending_accept":
        return
    lines = _task_lines(conn, task_id)
    resp_lines = [l for l in lines if l["kind"] == "resp"]
    if not resp_lines or any(l["line_status"] != "branch_approved" for l in resp_lines):
        return

    # 检查是否已有在途 summary 步
    existing_summary = conn.execute(
        text(
            "SELECT 1 FROM sup_steps"
            " WHERE task_id = :t AND stage = 'accept' AND step_group = 'summary'"
            " AND status IN ('active', 'pending') LIMIT 1"
        ),
        {"t": task_id},
    ).first()
    if existing_summary:
        return

    cat = get_category_row(conn, task["category_id"])
    cat_fields = (cat or {}).get("config", {}).get("fields", {})
    summary_pairs = _accept_summary_pairs(cat_fields, task, lines)
    if summary_pairs:
        next_round = (
            conn.execute(
                text(
                    "SELECT COALESCE(MAX(round), 0) + 1 FROM sup_steps"
                    " WHERE task_id = :t AND stage = 'accept' AND step_group = 'summary'"
                ),
                {"t": task_id},
            ).scalar()
            or 1
        )
        step_defs = build_deduped_steps(summary_pairs)
        actionable = insert_step_rows(
            conn,
            task_id=task_id,
            stage="accept",
            round_no=int(next_round),
            step_defs=step_defs,
            dept_id=None,
            step_group="summary",
        )
        if actionable > 0:
            return

    # 无需后续汇总终审：整单正式生效（active）
    _activate_task(conn, task_id)


def _ensure_active_task_period_reports(conn, task_id: int) -> None:
    """任务进入 active 当刻，立即为尚无本周期填报单的在办支线补齐本周期 open 待填单，并自动恢复变更前暂存草稿与附件。"""
    insp = sa.inspect(conn)
    if not insp.has_table("sup_reports"):
        return
    td_cols = _ensure_v32_ledger_cols(conn)
    rep_cols = {c["name"] for c in insp.get_columns("sup_reports")}
    today_d = today_cn()
    now_iso = _now_iso()
    sd_sel = ", saved_draft" if "saved_draft" in td_cols else ""
    active_lines = conn.execute(
        text(
            f"SELECT dept_id, freq{sd_sel} FROM sup_task_depts"
            " WHERE task_id = :t AND kind = 'resp' AND line_status = 'active'"
        ),
        {"t": task_id},
    ).mappings().all()
    for ln in active_lines:
        freq = ln["freq"] if ln.get("freq") in VALID_FREQS else "weekly"
        p_start, p_end = period_bounds_for_date(freq, today_d)
        raw_sd = ln.get("saved_draft")
        draft_obj = parse_optional_json_dict(raw_sd)
        has_unrestored_draft = bool(draft_obj and not draft_obj.get("restored_report_id"))

        if has_unrestored_draft:
            existing_open = conn.execute(
                text(
                    "SELECT id, status FROM sup_reports"
                    " WHERE task_id = :t AND dept_id = :d AND status IN ('open', 'flow')"
                    " ORDER BY id DESC LIMIT 1"
                ),
                {"t": task_id, "d": ln["dept_id"]},
            ).mappings().first()
            if existing_open:
                if existing_open["status"] == "open":
                    restore_saved_draft_to_open_report(
                        conn,
                        task_id=task_id,
                        dept_id=ln["dept_id"],
                        report_id=int(existing_open["id"]),
                        raw_saved_draft=raw_sd,
                    )
                continue
        else:
            covered = conn.execute(
                text(
                    "SELECT 1 FROM sup_reports"
                    " WHERE task_id = :t AND dept_id = :d AND status != 'voided'"
                    " AND ("
                    "   status = 'flow'"
                    "   OR (status = 'open' AND period_start <= :e AND period_end >= :s)"
                    "   OR ("
                    "     submitted_at IS NOT NULL"
                    "     AND ("
                    "       (period_start >= :s AND period_start <= :e)"
                    "       OR (SUBSTR(submitted_at, 1, 10) >= :s AND SUBSTR(submitted_at, 1, 10) <= :e)"
                    "     )"
                    "   )"
                    " )"
                    " LIMIT 1"
                ),
                {"t": task_id, "d": ln["dept_id"], "s": p_start, "e": p_end},
            ).first()
            if covered:
                continue

        cols = ["task_id", "period_start", "period_end", "status"]
        params: dict = {
            "task_id": task_id,
            "period_start": p_start,
            "period_end": p_end,
            "status": "open",
        }
        if "dept_id" in rep_cols:
            cols.append("dept_id")
            params["dept_id"] = ln["dept_id"]
        if "period_kind" in rep_cols:
            cols.append("period_kind")
            params["period_kind"] = freq
        if "late" in rep_cols:
            cols.append("late")
            params["late"] = False
        if "created_at" in rep_cols:
            cols.append("created_at")
            params["created_at"] = now_iso
        col_sql = ", ".join(cols)
        val_sql = ", ".join(f":{c}" for c in cols)
        new_rid = conn.execute(
            text(f"INSERT INTO sup_reports ({col_sql}) VALUES ({val_sql}) RETURNING id"),
            params,
        ).scalar()
        if has_unrestored_draft and new_rid is not None:
            restore_saved_draft_to_open_report(
                conn,
                task_id=task_id,
                dept_id=ln["dept_id"],
                report_id=int(new_rid),
                raw_saved_draft=raw_sd,
            )


def _activate_task(conn, task_id: int) -> None:
    lines = _task_lines(conn, task_id)
    resp_lines = [l for l in lines if l["kind"] == "resp"]
    if not resp_lines or any(
        l["line_status"] not in ("branch_approved", "active", "line_completed", "archived")
        for l in resp_lines
    ):
        return
    now_iso = _now_iso()
    conn.execute(
        text(
            "UPDATE sup_tasks SET stage = 'active', activated_at = COALESCE(activated_at, :at)"
            " WHERE id = :i"
        ),
        {"at": now_iso, "i": task_id},
    )
    conn.execute(
        text(
            "UPDATE sup_task_depts SET line_status = 'active'"
            " WHERE task_id = :t AND kind = 'resp' AND line_status NOT IN ('line_completed', 'archived')"
        ),
        {"t": task_id},
    )
    # 若周月会首次下达合并提交了首期进展（sup_reports.is_first_report = TRUE 且 status = 'flow'），随立项终审一并办结首期填报
    insp_act = sa.inspect(conn)
    completed_first_depts: list[int] = []
    if insp_act.has_table("sup_reports"):
        rep_cols_act = {c["name"] for c in insp_act.get_columns("sup_reports")}
        if "is_first_report" in rep_cols_act:
            first_reps = conn.execute(
                text(
                    "SELECT id, dept_id, report_status FROM sup_reports"
                    " WHERE task_id = :t AND is_first_report = TRUE AND status = 'flow'"
                ),
                {"t": task_id},
            ).mappings().all()
            for fr in first_reps:
                conn.execute(
                    text("UPDATE sup_reports SET status = 'done' WHERE id = :id"),
                    {"id": fr["id"]},
                )
                if str(fr.get("report_status") or "").strip() == "已完成" and fr.get("dept_id") is not None:
                    completed_first_depts.append(int(fr["dept_id"]))
    for cdid in completed_first_depts:
        conn.execute(
            text(
                "UPDATE sup_task_depts SET line_status = 'line_completed'"
                " WHERE task_id = :t AND dept_id = :d AND kind = 'resp'"
            ),
            {"t": task_id, "d": cdid},
        )
    if completed_first_depts:
        refreshed_resp = [l for l in _task_lines(conn, task_id) if l["kind"] == "resp"]
        if refreshed_resp and all(l["line_status"] in ("line_completed", "archived") for l in refreshed_resp):
            trigger_completion_convergence(conn, task_id)
            return
    _ensure_active_task_period_reports(conn, task_id)
    recompute_task_aggregates(conn, task_id)


def _highest_completion_approvers(cat_fields: dict, task, lines: list) -> list[tuple[str, str]]:
    """2.1 全部主办支线经各自中心负责人与分管领导审过结项后，汇总呈送任务下达领导四档销项评定。"""
    resp_lines = [l for l in (lines or []) if l["kind"] == "resp"] or list(lines or [])
    ils = _task_issue_leaders(cat_fields, task)
    task_lls = _task_primary_lead_leaders(cat_fields, resp_lines, task)
    if ils:
        return [("issue_leader", u) for u in ils]
    if cat_fields.get("lead_leader", True):
        if task_lls:
            return [("lead_leader", u) for u in task_lls]
        leaders: list[str] = []
        for l in resp_lines:
            for u in line_leaders(l):
                leaders.append(u)
        if leaders:
            return [("lead_leader", u) for u in _clean_user_list(leaders)]
    heads = [
        l["dept_head"]
        for l in resp_lines
        if l.get("dept_head")
    ]
    return [("dept_head", u) for u in _clean_user_list(heads)]


def trigger_completion_convergence(conn, task_id: int, report_id: int | None = None) -> None:
    """v2.5.0：所有主办支线提交「已完成」并经最终审批链通过后直接办结归档（取消常规任务四档打分弹窗；年度目标终评统一走离线 14 列大表回导归档）。"""
    task = conn.execute(
        text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
    ).mappings().first()
    if not task or task["stage"] != "active":
        return
    lines = _task_lines(conn, task_id)
    resp_lines = [l for l in lines if l["kind"] == "resp"]
    if not resp_lines or any(l["line_status"] != "line_completed" for l in resp_lines):
        return
    now_iso = _now_iso()
    conn.execute(
        text(
            "UPDATE sup_tasks SET stage = 'archived', status = '已完成',"
            " archived_at = :at WHERE id = :i"
        ),
        {"at": now_iso, "i": task_id},
    )
    conn.execute(
        text("UPDATE sup_task_depts SET line_status = 'archived' WHERE task_id = :t"),
        {"t": task_id},
    )
    _void_open_reports(conn, task_id)
    recompute_task_aggregates(conn, task_id)


def _attachment_limits() -> tuple[int, int]:
    """动态读取单次附件数量与单文件字节上限（支持环境变量配置，默认 10 个 / 10MB）。"""
    def _pos_int(env_key: str, default: int) -> int:
        raw = (os.environ.get(env_key) or "").strip()
        if not raw:
            return default
        try:
            val = int(raw)
            return val if val > 0 else default
        except ValueError:
            return default

    max_files = _pos_int("DSH_SUP_ATTACHMENT_MAX_FILES", 10)
    max_bytes = _pos_int("DSH_SUP_ATTACHMENT_MAX_BYTES", 10 * 1024 * 1024)
    return max_files, max_bytes


def _save_attachments(
    conn,
    *,
    task_id: int,
    task_code: str,
    entity_type: str,
    entity_id: int,
    attachments: list | None,
    uploaded_by: str,
) -> list[dict]:
    max_files, max_bytes = _attachment_limits()
    valid_items = [
        att
        for att in (attachments or [])
        if isinstance(att, dict)
        and str(att.get("file_name") or "").strip()
        and str(att.get("file_data") or "").strip()
    ]
    if len(valid_items) > max_files:
        raise HTTPException(
            status_code=400,
            detail=f"单次最多上传 {max_files} 个附件（当前提交 {len(valid_items)} 个）",
        )

    saved = []
    for att in valid_items:
        raw_fn = str(att.get("file_name") or "").strip()
        fdata = str(att.get("file_data") or "").strip()
        fname = sanitize_filename(raw_fn, "attachment")
        if "," in fdata and fdata.startswith("data:"):
            fdata = fdata.split(",", 1)[1].strip()
        mime = str(att.get("mime_type") or "").strip()
        if not mime:
            mime = mimetypes.guess_type(fname)[0] or "application/octet-stream"
        clean_b64 = re.sub(r"\s+", "", fdata)
        try:
            raw_bytes = base64.b64decode(clean_b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(
                status_code=400,
                detail=f"附件「{fname}」内容不是合法的 Base64 编码",
            ) from exc
        fsize = len(raw_bytes)
        if fsize > max_bytes:
            limit_mb = round(max_bytes / (1024 * 1024), 2)
            raise HTTPException(
                status_code=413,
                detail=f"附件「{fname}」体积超限（单文件上限 {limit_mb:g} MB）",
            )
        aid = conn.execute(
            text(
                "INSERT INTO sup_attachments"
                " (task_id, task_code, entity_type, entity_id, file_name, mime_type, file_size, file_data, uploaded_by)"
                " VALUES (:tid, :tc, :et, :eid, :fn, :mt, :fs, :fd, :u) RETURNING id"
            ),
            {
                "tid": task_id,
                "tc": task_code,
                "et": entity_type,
                "eid": entity_id,
                "fn": fname,
                "mt": mime,
                "fs": fsize,
                "fd": clean_b64,
                "u": uploaded_by,
            },
        ).scalar()
        saved.append({"id": aid, "file_name": fname, "mime_type": mime, "file_size": fsize})
    return saved


def _attachments_by_entity(conn, task_id: int) -> dict[tuple[str, int], list[dict]]:
    rows = conn.execute(
        text(
            "SELECT id, entity_type, entity_id, file_name, mime_type, file_size,"
            " uploaded_by, created_at FROM sup_attachments WHERE task_id = :t ORDER BY id"
        ),
        {"t": task_id},
    ).mappings().all()
    out: dict[tuple[str, int], list[dict]] = {}
    for r in rows:
        out.setdefault((r["entity_type"], r["entity_id"]), []).append(
            {
                "id": r["id"],
                "file_name": r["file_name"],
                "mime_type": r["mime_type"],
                "url": f"/api/supervision/attachments/{r['id']}",
                "file_size": r["file_size"],
                "uploaded_by": r["uploaded_by"],
                "created_at": str(r["created_at"] or ""),
            }
        )
    return out


# ==================== 面板身份与任务主干接口 ====================


def _has_task_leadership(username: str) -> bool:
    """检查用户是否在任意任务上被指定为任务下达领导或支线牵头领导。"""
    if not username:
        return False
    with engine.connect() as conn:
        t_rows = conn.execute(
            text(
                "SELECT issue_leader, issue_leaders FROM sup_tasks"
                " WHERE issue_leader IS NOT NULL OR issue_leaders IS NOT NULL"
            )
        ).mappings().all()
        for r in t_rows:
            if r.get("issue_leader") == username or username in _jload_list(r.get("issue_leaders")):
                return True
        d_rows = conn.execute(
            text(
                "SELECT lead_leader, lead_leaders FROM sup_task_depts"
                " WHERE lead_leader IS NOT NULL OR lead_leaders IS NOT NULL"
            )
        ).mappings().all()
        for r in d_rows:
            if r.get("lead_leader") == username or username in _jload_list(r.get("lead_leaders")):
                return True
    return False


def _has_task_execution(username: str) -> bool:
    """检查用户是否在任意任务或支线上被指定为具体执行人。"""
    if not username:
        return False
    with engine.connect() as conn:
        hit = conn.execute(
            text(
                "SELECT 1 FROM sup_task_depts WHERE executor = :u"
                " UNION ALL"
                " SELECT 1 FROM sup_tasks WHERE executor = :u"
                " LIMIT 1"
            ),
            {"u": username},
        ).first()
        return bool(hit)


def sup_me(request: Request):
    """返回当前登录人全量督办业务身份快照（4 大标准角色无冲突叠加：督办专责 / 领导 / 部门负责人 / 执行人）。"""
    name, err = _require_user(request)
    if err:
        return err
    is_insp = _is_inspector(name)
    is_plat = _is_admin(name)
    is_ldr = bool(_has_leader_role(name) or _has_task_leadership(name))
    dept_admin_of = sorted(_my_admin_depts(name))
    dept_head_of = sorted(_my_head_depts(name))
    dept_leader_of = sorted(_my_leader_depts(name))
    supervisor_depts = sorted(_my_supervisor_depts(name))
    member_dept_ids = sorted(_user_member_depts(name))
    explicit_exec, has_exec_tasks = _has_explicit_executor_role(name)
    has_dept_mgmt = bool(dept_head_of or dept_admin_of or supervisor_depts)
    is_exec = bool(
        explicit_exec
        or has_exec_tasks
        or (bool(member_dept_ids) and not is_insp and not is_ldr and not has_dept_mgmt and not is_plat)
    )
    rnames = _real_names_map()
    real_name = rnames.get(name, name)
    # v2.5.5 4 大角色无冲突叠加：督办管理员已统一并入督办专责；
    # 月报面向督办专责、部门负责人及具备执行人身份的部门成员（含叠加了领导或平台管理员的执行人）；纯领导与纯平台管理员严格隐藏
    can_mreport = bool(
        is_insp
        or has_dept_mgmt
        or (is_exec and bool(member_dept_ids))
    )
    has_calendar = bool(is_insp or is_ldr or has_dept_mgmt or is_exec)
    from app.auth_org import _load_sup_members_map, resolve_user_dashboard_views

    sm_me = _load_sup_members_map().get(name) or {}
    crv_flag = _has_company_readonly_view(name)
    eff_views, custom_views, def_views = resolve_user_dashboard_views(
        custom_views=sm_me.get("dashboard_views"),
        is_inspector=is_insp,
        is_leader=is_ldr,
        is_dept_manager=has_dept_mgmt,
        is_executor=is_exec,
        is_platform_admin=is_plat,
        company_readonly_view=crv_flag,
    )
    return {
        "username": name,
        "real_name": real_name,
        "display_name": real_name,
        "product_name": PRODUCT_NAME,
        "inspector": is_insp,
        "platform_admin": is_plat,
        "sup_admin": is_insp,
        "company_view": bool(is_insp),
        "company_readonly_view": bool(crv_flag or (not is_insp and "company_cockpit" in eff_views)),
        "has_company_cockpit": bool("company_cockpit" in eff_views),
        "dashboard_views": eff_views,
        "dashboard_views_custom": custom_views,
        "default_dashboard_views": def_views,
        "is_leader": is_ldr,
        "task_leader": _has_task_leadership(name),
        "is_executor": is_exec,
        "has_executor_tasks": bool(has_exec_tasks),
        "can_mreport": can_mreport,
        "has_calendar": has_calendar,
        "dept_admin_of": dept_admin_of,
        "dept_head_of": dept_head_of,
        "dept_leader_of": dept_leader_of,
        "supervisor_head_of": supervisor_depts,
        "supervisor_dept_ids": supervisor_depts,
        "member_dept_ids": member_dept_ids,
    }


def sup_depts(request: Request):
    """部门中心及三角色快照（已登录用户可读，供立项多选、分管领导自动建议与人员回显）。"""
    _, err = _require_user(request)
    if err:
        return err
    org = _org_map()
    return {
        "departments": [
            {
                "id": d["id"],
                "name": d["name"],
                "dept_tag": d.get("dept_tag") or d["name"],
                "sort_no": int(d.get("sort_no") if d.get("sort_no") is not None else 1000),
                "enabled": d["enabled"],
                "roles": d["roles"],
                "members": d.get("members") or [],
            }
            for d in org["departments"]
        ],
        "inspectors": org["inspectors"],
        "unassigned_dept_label": UNASSIGNED_DEPT_LABEL,
        "product_name": PRODUCT_NAME,
    }


def _serialize_task_row(
    r,
    cat_map: dict,
    lines: list,
    held_by: str | None = None,
    held_label: str | None = None,
    held_info: dict | None = None,
    *,
    dept_names: dict[int, str] | None = None,
    today_iso: str | None = None,
    has_pending_change: bool = False,
    has_active_completion: bool = False,
) -> dict:
    cat = cat_map.get(r["category_id"]) or {}
    cat_cfg = cat.get("config") if isinstance(cat.get("config"), dict) else _jload_dict(cat.get("config"))
    cat_fields = (cat_cfg or {}).get("fields") or {}
    allow_lead = cat_fields.get("lead_leader", True) is not False
    allow_issue = cat_fields.get("issue_leader", True) is not False
    allow_pct = cat_fields.get("progress_pct", True) is not False
    dmap = dept_names or {}
    today_s = today_iso or today_cn().isoformat()
    task_state = evaluate_task_state(r, lines, dept_names=dmap, today_iso=today_s)

    resp_lines = [l for l in lines if l["kind"] == "resp"]
    coop_lines = [l for l in lines if l["kind"] == "coop"]
    resp_ids = [l["dept_id"] for l in resp_lines]
    coop_ids = [l["dept_id"] for l in coop_lines]
    execs = [l["executor"] for l in lines if l.get("executor")]
    leaders = []
    resp_leaders = []
    heads = []
    sup_heads = []
    for l in lines:
        if allow_lead:
            for u in line_leaders(l):
                if u not in leaders:
                    leaders.append(u)
                if l["kind"] == "resp" and u not in resp_leaders:
                    resp_leaders.append(u)
        if l.get("dept_head") and l["dept_head"] not in heads:
            heads.append(l["dept_head"])
        if l.get("supervisor_head") and l["supervisor_head"] not in sup_heads:
            sup_heads.append(l["supervisor_head"])

    if allow_lead and not resp_leaders and r.get("lead_leader"):
        resp_leaders = [r["lead_leader"]]
    primary_lead_list = resp_leaders if resp_leaders else leaders

    issue_leaders = []
    if allow_issue:
        issue_leaders = _jload_list(r.get("issue_leaders"))
        if not issue_leaders and r.get("issue_leader"):
            issue_leaders = [r["issue_leader"]]

    branches_summary = []
    for l in lines:
        b_st = evaluate_branch_state(l, task_stage=r["stage"], today_iso=today_s)
        is_coop = str(l.get("kind") or "resp") == "coop"
        ms_info = (
            {
                "milestones": [],
                "milestone_total_count": 0,
                "milestone_done_count": 0,
                "milestone_overdue": False,
                "next_milestone": None,
            }
            if is_coop
            else summarize_milestones(l.get("milestones"), today_s, branch_done=b_st["done"])
        )
        coop_note_val = str(l.get("coop_note") or "") if is_coop else ""
        branches_summary.append(
            {
                "dept_id": l["dept_id"],
                "dept_name": dmap.get(l["dept_id"], f"#{l['dept_id']}"),
                "kind": l["kind"],
                "line_status": b_st["line_status"],
                "done": b_st["done"],
                "overdue": b_st["overdue"],
                "executor": l["executor"],
                "dept_head": l.get("dept_head") or "",
                "dept_admin": l.get("dept_admin") or "",
                "lead_leaders": [] if is_coop else (line_leaders(l) if allow_lead else []),
                "standard": "" if is_coop else (l.get("standard") or l.get("accept_criteria") or ""),
                "progress_note": (coop_note_val or str(l.get("progress_note") or "")) if is_coop else (l.get("progress_note") or ""),
                "coop_note": coop_note_val,
                "coop_note_by": str(l.get("coop_note_by") or "") if is_coop else "",
                "coop_note_at": str(l.get("coop_note_at") or "") if is_coop else "",
                "mreport_sync_hint": None if is_coop else parse_optional_json_dict(l.get("mreport_sync_hint")),
                "milestones": ms_info["milestones"],
                "milestone_total_count": ms_info["milestone_total_count"],
                "milestone_done_count": ms_info["milestone_done_count"],
                "milestone_overdue": ms_info["milestone_overdue"],
                "next_milestone": ms_info["next_milestone"],
                "deadline": "" if is_coop else (l["deadline"] or ""),
                "freq": "" if is_coop else (l["freq"] or "weekly"),
                "progress_pct": None if is_coop else (l["progress_pct"] if allow_pct else None),
                "report_status": "" if is_coop else (l["report_status"] or "推进中"),
                "completed_date": "" if is_coop else str(l.get("completed_date") or ""),
                "score": None if is_coop else l["score"],
                "acked_at": str(l.get("acked_at") or ""),
                "acked_by": l.get("acked_by") or "",
            }
        )

    resp_br_summaries = [b for b in branches_summary if b["kind"] == "resp"]
    t_ms_total = sum(int(b.get("milestone_total_count") or 0) for b in resp_br_summaries)
    t_ms_done = sum(int(b.get("milestone_done_count") or 0) for b in resp_br_summaries)
    t_ms_overdue = bool(
        (not task_state["done"])
        and any(b.get("milestone_overdue") for b in resp_br_summaries)
    )
    t_next_cands = [b["next_milestone"] for b in resp_br_summaries if b.get("next_milestone")]
    t_next_ms = (
        sorted(t_next_cands, key=lambda x: (x.get("due_date") or "9999-99-99"))[0]
        if t_next_cands
        else None
    )

    resp_comp_dates = [
        str(l.get("completed_date") or "").strip()
        for l in resp_lines
        if str(l.get("completed_date") or "").strip()
    ]
    task_comp_date = (
        max(resp_comp_dates)
        if resp_comp_dates
        else (date_str_cn(r.get("archived_at")) if task_state["done"] else "")
    )
    flow_stage = compute_flow_stage(
        r,
        has_pending_change=has_pending_change,
        has_active_completion=has_active_completion,
    )
    return {
        "id": r["id"],
        "code": r["code"],
        "display_code": format_display_code(r),
        "seq": r["seq"],
        "seq_no": r.get("seq_no") or r["seq"],
        "item_seq": str(r.get("item_seq") or ""),
        "final_score": str(r.get("final_score") or r.get("score") or ""),
        "final_score_note": str(r.get("final_score_note") or ""),
        "category_id": r["category_id"],
        "category_name": cat.get("name") or "",
        "category_code": cat.get("code") or "",
        "assign_date": r["assign_date"] or "",
        "title": r["title"],
        "l1_name": r.get("l1_name") or "",
        "l2_name": r.get("l2_name") or "",
        "l3_name": r.get("l3_name") or "",
        "l1_cat": r.get("l1_name") or "",
        "l2_cat": r.get("l2_name") or "",
        "l3_cat": r.get("l3_name") or "",
        "classify": [r.get("l1_name") or "", r.get("l2_name") or "", r.get("l3_name") or ""],
        "extra": _jload_dict(r.get("extra")),
        "dept_id": r["dept_id"],
        "dept_ids": resp_ids,
        "coop_ids": coop_ids,
        "assist_ids": coop_ids,
        "lead_leader": (primary_lead_list[0] if primary_lead_list else (r["lead_leader"] or "")) if allow_lead else "",
        "lead_leaders": primary_lead_list if allow_lead else [],
        "issue_leader": (issue_leaders[0] if issue_leaders else (r["issue_leader"] or "")) if allow_issue else "",
        "issue_leaders": issue_leaders if allow_issue else [],
        "lead_eq_issue": bool(r.get("lead_eq_issue")) if (allow_lead or allow_issue) else False,
        "principal": r["principal"] or "",
        "dept_admin": r["dept_admin"] or "",
        "dept_head": r["dept_head"] or "",
        "executor": r["executor"] or (execs[0] if execs else ""),
        "accept_criteria": r["accept_criteria"] or "",
        "feedback_freq": r["feedback_freq"] or "",
        "deadline": r["deadline"] or "",
        "progress": r["progress"] or "",
        "progress_pct": r.get("progress_pct") if allow_pct else None,
        "resp_progress_pct": r.get("progress_pct") if allow_pct else None,
        "coop_progress_pct": r.get("coop_progress_pct") if allow_pct else None,
        "done": task_state["done"],
        "overdue": task_state["overdue"],
        "coop_lag": task_state["coop_lag"],
        "overdue_resp_depts": task_state["overdue_resp_depts"],
        "coop_lag_depts": task_state["coop_lag_depts"],
        "lagging_coop_depts": task_state["coop_lag_depts"],
        "milestone_total_count": t_ms_total,
        "milestone_done_count": t_ms_done,
        "milestone_overdue": t_ms_overdue,
        "next_milestone": t_next_ms,
        "status": r["status"] or "推进中",
        "stage": r["stage"],
        "flow_stage": flow_stage,
        "score": r["score"],
        "included": bool(r["included"]),
        "remark": r["remark"] or "",
        "created_by": r["created_by"],
        "created_at": str(r["created_at"] or ""),
        "activated_at": str(r.get("activated_at") or ""),
        "archived_at": str(r.get("archived_at") or ""),
        "archived_date": date_str_cn(r.get("archived_at")),
        "completed_date": task_comp_date,
        "line_executors": execs,
        "line_lead_leaders": leaders if allow_lead else [],
        "line_dept_heads": heads,
        "line_supervisor_heads": sup_heads,
        "held_by": held_by,
        "held_label": held_label or "",
        "held_info": held_info or {
            "username": held_by.split("、")[0] if held_by else "",
            "usernames": held_by.split("、") if held_by else [],
            "display_name": held_by or "",
            "role": "",
            "role_label": "",
            "action": held_label or "",
            "is_me": False,
        },
        "branches_summary": branches_summary,
    }


def sup_tasks(request: Request):
    """查询当前用户可见范围内的督办任务列表（预计算权限上下文消除 N+1，返回唯一状态口径与统计口径汇总）。"""
    name, err = _require_user(request)
    if err:
        return err
    inspectors = _inspectors()
    dept_roles_of = _my_dept_roles(name)
    has_comp_view = bool(name in inspectors)
    is_ldr_user = _has_leader_role(name)
    my_member_depts = set() if (has_comp_view or is_ldr_user) else _user_member_depts(name)
    real_names = _real_names_map()
    today_iso = today_cn().isoformat()
    cat_id = request.query_params.get("category_id")
    inc = request.query_params.get("included")
    stage_filter = (request.query_params.get("stage") or "").strip()
    kw_filter = (request.query_params.get("q") or "").strip().lower()
    req_scope = (request.query_params.get("scope") or "").strip().lower()
    view_mode = (request.query_params.get("view_mode") or "").strip().lower()
    readonly_company_mode = bool(
        not has_comp_view
        and (req_scope == "company" or view_mode == "company")
        and _has_company_readonly_view(name)
    )

    where, params = [], {}
    if cat_id:
        if not str(cat_id).isdigit():
            return JSONResponse({"error": "category_id 参数格式非法"}, status_code=400)
        where.append("category_id = :c")
        params["c"] = int(cat_id)
    if inc in ("0", "1"):
        where.append("included = :inc")
        params["inc"] = inc == "1"
    if stage_filter:
        where.append("stage = :stg")
        params["stg"] = stage_filter
    sql = "SELECT * FROM sup_tasks"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC"

    with engine.connect() as conn:
        rows = conn.execute(text(sql), params).mappings().all()
        cats = conn.execute(text("SELECT id, name, code, config FROM sup_categories")).mappings().all()
        dept_rows = (
            conn.execute(text("SELECT id, name FROM departments")).all()
            if sa.inspect(conn).has_table("departments")
            else []
        )
        line_rows = conn.execute(
            text(
                "SELECT * FROM sup_task_depts"
                " ORDER BY CASE WHEN kind = 'resp' THEN 0 ELSE 1 END, id"
            )
        ).mappings().all()
        active_steps = conn.execute(
            text(
                "SELECT task_id, approver, stage, step_group, role FROM sup_steps"
                " WHERE status = 'active' AND kind = 'approve' ORDER BY id"
            )
        ).mappings().all()
        open_reps = conn.execute(
            text("SELECT task_id, dept_id FROM sup_reports WHERE status = 'open'")
        ).mappings().all()
        pending_change_ids = (
            {
                int(ch_tid)
                for ch_tid in conn.execute(
                    text("SELECT DISTINCT task_id FROM sup_changes WHERE status = 'flow'")
                ).scalars().all()
            }
            if sa.inspect(conn).has_table("sup_changes")
            else set()
        )
        active_comp_ids = {
            int(comp_tid)
            for comp_tid in conn.execute(
                text(
                    "SELECT DISTINCT task_id FROM sup_steps"
                    " WHERE stage = 'completion' AND status IN ('active', 'pending')"
                )
            ).scalars().all()
        }

    cat_map = {c["id"]: dict(c) for c in cats}
    dept_names = {r.id: r.name for r in dept_rows}
    lines_by_task: dict[int, list] = {}
    for lr in line_rows:
        lines_by_task.setdefault(lr["task_id"], []).append(lr)
    steps_by_task: dict[int, list] = {}
    for st in active_steps:
        steps_by_task.setdefault(st["task_id"], []).append(st)
    reps_by_task: dict[int, list] = {}
    for rp in open_reps:
        reps_by_task.setdefault(rp["task_id"], []).append(rp)

    out = []
    for r in rows:
        if is_task_soft_deleted(r):
            continue
        t_lines = lines_by_task.get(r["id"], [])
        involved = {l["dept_id"] for l in t_lines}
        ppl = _task_people(r, t_lines)
        normally_vis = _task_visible(
            r,
            name,
            inspectors,
            dept_roles_of,
            involved,
            ppl,
            member_depts=my_member_depts,
            is_leader_user=is_ldr_user,
        )
        if not normally_vis and not readonly_company_mode:
            continue
        held, held_lbl, held_info = compute_held_detail(
            r,
            t_lines,
            steps_by_task.get(r["id"], []),
            reps_by_task.get(r["id"], []),
            caller=name,
            real_names=real_names,
            inspectors=inspectors,
        )
        serialized = _serialize_task_row(
            r,
            cat_map,
            t_lines,
            held_by=held,
            held_label=held_lbl,
            held_info=held_info,
            dept_names=dept_names,
            today_iso=today_iso,
            has_pending_change=(r["id"] in pending_change_ids),
            has_active_completion=(r["id"] in active_comp_ids),
        )
        if not normally_vis:
            serialized["readonly_supervision"] = True
        if kw_filter:
            hay = " ".join(
                str(x or "")
                for x in (
                    serialized["display_code"],
                    serialized["code"],
                    serialized["title"],
                    serialized["l1_name"],
                    serialized["l2_name"],
                    serialized["l3_name"],
                    serialized["category_name"],
                    serialized["remark"],
                )
            ).lower()
            if kw_filter not in hay:
                continue
        out.append(serialized)
    included_cnt = sum(1 for t in out if t["included"])
    resp_payload = {
        "tasks": out,
        "summary": {
            "total": len(out),
            "included": included_cnt,
            "excluded": len(out) - included_cnt,
        },
    }
    if readonly_company_mode:
        resp_payload["readonly_supervision"] = True
        resp_payload["scope"] = "company"
    return resp_payload


def _linked_tasks_for_code(
    conn,
    code: str,
    *,
    viewer: str | None = None,
    inspectors_set: set[str] | None = None,
    dept_roles_viewer: dict | None = None,
    allow_all: bool = False,
) -> list[dict]:
    """按唯一固定任务编号双向查询已绑定的关联任务（纯无向关联；传入 viewer 时按可见性过滤防跨部门信息泄露）。"""
    if not code or not sa.inspect(conn).has_table("sup_task_links"):
        return []
    pairs = conn.execute(
        text(
            "SELECT code_a, code_b, reason, created_by, created_at"
            " FROM sup_task_links WHERE code_a = :c OR code_b = :c ORDER BY id"
        ),
        {"c": code},
    ).mappings().all()
    if not pairs:
        return []
    other_codes: list[str] = []
    reason_map: dict[str, str] = {}
    seen_other: set[str] = set()
    for p in pairs:
        other = p["code_b"] if p["code_a"] == code else p["code_a"]
        if other and other not in seen_other:
            seen_other.add(other)
            other_codes.append(other)
            reason_map[other] = p["reason"] or ""
    if not other_codes:
        return []
    sd_lnk = (
        " AND COALESCE(soft_deleted, FALSE) = FALSE"
        if "soft_deleted" in {c["name"] for c in sa.inspect(conn).get_columns("sup_tasks")}
        else ""
    )
    tasks = conn.execute(
        text(
            f"SELECT * FROM sup_tasks WHERE code IN :cs{sd_lnk}"
        ).bindparams(bindparam("cs", expanding=True)),
        {"cs": other_codes},
    ).mappings().all()
    rep_cols_lnk = (
        {c["name"] for c in sa.inspect(conn).get_columns("sup_reports")}
        if sa.inspect(conn).has_table("sup_reports")
        else set()
    )
    cd_lnk_sql = ", completed_date" if "completed_date" in rep_cols_lnk else ""
    by_code = {ot["code"]: ot for ot in tasks}
    out = []
    for oc in other_codes:
        ot = by_code.get(oc)
        if not ot:
            continue
        if viewer and not allow_all:
            o_lines = _task_lines(conn, ot["id"])
            if not _task_visible(
                ot,
                viewer,
                inspectors_set or set(),
                dept_roles_viewer or {},
                {ol["dept_id"] for ol in o_lines},
                _task_people(ot, o_lines),
            ):
                continue
        last_rep = conn.execute(
            text(
                "SELECT id, dept_id, report_status, progress_note, progress_pct, delay_note,"
                f" period_end, submitted_at{cd_lnk_sql} FROM sup_reports"
                " WHERE task_id = :t AND submitted_at IS NOT NULL"
                " ORDER BY id DESC LIMIT 1"
            ),
            {"t": ot["id"]},
        ).mappings().first()
        out.append(
            {
                "task_id": ot["id"],
                "code": ot["code"],
                "display_code": format_display_code(ot),
                "title": ot["title"],
                "status": ot["status"],
                "stage": ot["stage"],
                "deadline": ot["deadline"] or "",
                "relation": "related",
                "relation_label": "关联",
                "reason": reason_map.get(ot["code"], ""),
                "latest": (
                    {
                        "report_status": last_rep["report_status"],
                        "progress_note": last_rep["progress_note"] or "",
                        "progress_pct": last_rep["progress_pct"],
                        "delay_note": last_rep["delay_note"] or "",
                        "completed_date": str(last_rep.get("completed_date") or ""),
                        "period_end": last_rep["period_end"] or "",
                        "submitted_at": str(last_rep["submitted_at"] or ""),
                    }
                    if last_rep
                    else (
                        {
                            "report_status": ot["status"] or "推进中",
                            "progress_note": ot["progress"] or "",
                            "progress_pct": ot["progress_pct"],
                            "delay_note": "",
                            "completed_date": "",
                            "period_end": "",
                            "submitted_at": "",
                        }
                        if ot["progress"]
                        else None
                    )
                ),
            }
        )
        out[-1]["latest_report"] = out[-1]["latest"]
    return out


def sup_task_detail(task_id: int, request: Request):
    """查询任务全生命周期详情（主配上下分区支线、审批链、历次填报与附件、变更、批示、考核、相似关联）。"""
    name, err = _require_user(request)
    if err:
        return err
    org = _org_map()
    dept_names = {d["id"]: d["name"] for d in org["departments"]}
    dept_roles_me = _my_dept_roles(name)
    member_depts = _user_member_depts(name)
    inspectors_set = _inspectors()
    is_insp = name in inspectors_set
    real_names = _real_names_map()

    with engine.connect() as conn:
        r = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not r or is_task_soft_deleted(r):
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        lines = _task_lines(conn, task_id)
        normally_visible = _task_visible(
            r,
            name,
            inspectors_set,
            dept_roles_me,
            {l["dept_id"] for l in lines},
            _task_people(r, lines),
        )
        readonly_detail = False
        if not normally_visible:
            if _has_company_readonly_view(name, conn=conn):
                readonly_detail = True
            else:
                return JSONResponse({"error": "无权查看该任务"}, status_code=404)

        cat = get_category_row(conn, r["category_id"])
        steps = conn.execute(
            text(
                "SELECT * FROM sup_steps WHERE task_id = :i"
                " ORDER BY stage, step_group,"
                " CASE WHEN dept_id IS NULL THEN 1 ELSE 0 END, dept_id,"
                " CASE WHEN report_id IS NULL THEN 0 ELSE 1 END, report_id,"
                " round, step_no"
            ),
            {"i": task_id},
        ).mappings().all()
        reps = conn.execute(
            text("SELECT * FROM sup_reports WHERE task_id = :i ORDER BY id"),
            {"i": task_id},
        ).mappings().all()
        att_map = _attachments_by_entity(conn, task_id)
        changes = conn.execute(
            text("SELECT * FROM sup_changes WHERE task_id = :i ORDER BY id DESC"),
            {"i": task_id},
        ).mappings().all()
        directives = conn.execute(
            text("SELECT * FROM sup_directives WHERE task_id = :i ORDER BY id DESC"),
            {"i": task_id},
        ).mappings().all()
        dir_targets = conn.execute(
            text(
                "SELECT directive_id, username, target_role, acked_at"
                " FROM sup_directive_targets WHERE task_id = :i"
            ),
            {"i": task_id},
        ).mappings().all()
        checks = conn.execute(
            text("SELECT * FROM sup_report_checks WHERE task_id = :i ORDER BY id DESC"),
            {"i": task_id},
        ).mappings().all()
        assessments = conn.execute(
            text("SELECT * FROM sup_assessments WHERE task_id = :i ORDER BY id DESC"),
            {"i": task_id},
        ).mappings().all()
        branch_events = _load_branch_events(conn, task_id, dept_names)
        leader_reports_out = _load_leader_reports(
            conn,
            task_id,
            caller=name,
            att_map=att_map,
            real_names=real_names,
        )
        links = _linked_tasks_for_code(
            conn,
            r["code"],
            viewer=name,
            inspectors_set=inspectors_set,
            dept_roles_viewer=dept_roles_me,
            allow_all=readonly_detail,
        )
        fuse_state_by_dept: dict[int, tuple[int, bool, str]] = {}
        today_d_fuse = today_cn()
        for ln_f in lines:
            if str(ln_f.get("kind") or "resp") == "resp":
                fuse_state_by_dept[ln_f["dept_id"]] = compute_no_progress_fuse_state(
                    conn, r, ln_f, today_d_fuse
                )
        nt_rows = (
            conn.execute(
                text(
                    "SELECT * FROM sup_task_notices"
                    " WHERE task_id = :t AND target_username = :u AND acked_at IS NULL"
                    " ORDER BY id DESC"
                ),
                {"t": task_id, "u": name},
            ).mappings().all()
            if sa.inspect(conn).has_table("sup_task_notices")
            else []
        )

    targets_by_dir: dict[int, list[dict]] = {}
    for dt in dir_targets:
        targets_by_dir.setdefault(dt["directive_id"], []).append(
            {
                "username": dt["username"],
                "target_role": dt["target_role"],
                "acked_at": str(dt["acked_at"] or ""),
            }
        )

    can_view_qc = can_user_view_qc(name, task=r, lines=lines)
    check_by_rep = (
        {
            ck["report_id"]: {
                "passed": not bool(ck["has_issue"]),
                "has_issue": bool(ck["has_issue"]),
                "category": ck.get("category") or "",
                "opinion": ck.get("opinion") or "",
                "note": (
                    f"[{ck['category']}] {ck['opinion']}"
                    if ck.get("category")
                    else (ck.get("opinion") or "")
                ),
            }
            for ck in checks
        }
        if can_view_qc
        else {}
    )

    def _find_branch_bounce_info(line_obj, rep_id: int | None = None) -> tuple[str, str, str]:
        """定位支线被退回的原因、退回人与退回时间（兼顾承接方案退回、周期填报退回与 2.1 四档销项「未完成」局部退回）。"""
        if rep_id is not None:
            last_rej = next(
                (
                    s
                    for s in reversed(steps)
                    if s["stage"] == "report"
                    and s["report_id"] == rep_id
                    and s["status"] == "rejected"
                ),
                None,
            )
            if last_rej:
                return (
                    str(last_rej.get("comment") or "审核退回修改"),
                    str(last_rej.get("approver") or ""),
                    str(last_rej.get("acted_at") or ""),
                )
        if line_obj and r["stage"] == "pending_accept" and line_obj.get("line_status") == "returned_inspector":
            ret_ev = next(
                (
                    ev
                    for ev in reversed(branch_events)
                    if ev["action"] == "return_inspector" and ev["from_dept_id"] == line_obj["dept_id"]
                ),
                None,
            )
            if ret_ev:
                return (
                    str(ret_ev.get("comment") or "部门主任退回督办专责重派"),
                    str(ret_ev.get("actor") or ""),
                    str(ret_ev.get("created_at") or ""),
                )
            return ("部门主任退回督办专责重派", "", "")
        if line_obj and r["stage"] == "pending_accept" and line_obj.get("line_status") == "rejected":
            acc_rej = next(
                (
                    s
                    for s in reversed(steps)
                    if s["stage"] == "accept"
                    and s["dept_id"] == line_obj["dept_id"]
                    and s["status"] == "rejected"
                ),
                None,
            ) or next(
                (
                    s
                    for s in reversed(steps)
                    if s["stage"] == "accept"
                    and s["dept_id"] is None
                    and s["status"] == "rejected"
                ),
                None,
            )
            if acc_rej:
                return (
                    str(acc_rej.get("comment") or "完成标准退回修改"),
                    str(acc_rej.get("approver") or ""),
                    str(acc_rej.get("acted_at") or ""),
                )
        if line_obj and r["stage"] == "active" and line_obj.get("line_status") == "active":
            is_unfin_score = str(line_obj.get("score") or "") == "未完成"
            last_sub_at = max(
                (
                    str(rp.get("submitted_at") or "")
                    for rp in reps
                    if rp.get("dept_id") == line_obj["dept_id"]
                    and rp.get("submitted_at")
                    and rp.get("status") != "voided"
                ),
                default="",
            )
            latest_comp_rej = next(
                (
                    s
                    for s in reversed(steps)
                    if s["stage"] == "completion" and s["status"] == "rejected"
                ),
                None,
            )
            has_fresh_comp_rej = bool(
                latest_comp_rej
                and str(line_obj.get("score") or "") not in ("优秀", "良好", "合格")
                and (not last_sub_at or str(latest_comp_rej.get("acted_at") or "") >= last_sub_at)
            )
            if is_unfin_score or has_fresh_comp_rej:
                comp_bounced = next(
                    (
                        s
                        for s in reversed(steps)
                        if s["stage"] == "completion"
                        and s["status"] in ("approved", "rejected")
                        and (s.get("comment") or s.get("score") == "未完成" or s["status"] == "rejected")
                    ),
                    None,
                )
                if comp_bounced:
                    return (
                        str(comp_bounced.get("comment") or "销项评定为「未完成」，退回本支线继续整改"),
                        str(comp_bounced.get("approver") or ""),
                        str(comp_bounced.get("acted_at") or ""),
                    )
                return ("销项评定为「未完成」，退回本支线继续整改", "", "")
        return ("", "", "")

    reps_by_dept: dict[int, list] = {}
    for rp in reps:
        if rp["status"] == "voided" or rp.get("report_status") == "已作废":
            continue
        reps_by_dept.setdefault(rp["dept_id"], []).append(rp)

    def _serialize_rep(rp, line_obj):
        active_s = next(
            (
                s
                for s in steps
                if s["stage"] == "report"
                and s["report_id"] == rp["id"]
                and s["status"] == "active"
            ),
            None,
        )
        held = (
            (line_obj["executor"] if line_obj else r["executor"])
            if rp["status"] == "open"
            else (active_s["approver"] if active_s else None)
        )
        bounced_cm, bounced_by, bounced_at = (
            _find_branch_bounce_info(line_obj, rp["id"]) if rp["status"] == "open" else ("", "", "")
        )
        dept_reps = reps_by_dept.get(rp["dept_id"], [])
        last_sub = next(
            (pr for pr in reversed(dept_reps) if pr["id"] != rp["id"] and pr["submitted_at"] is not None),
            None,
        )
        prefill_note = (
            rp["progress_note"]
            or (last_sub["progress_note"] if (bounced_cm and last_sub) else "")
            or (line_obj.get("progress_note") if (bounced_cm and line_obj) else "")
            or ""
        )
        prefill_status = (
            rp["report_status"]
            or (last_sub["report_status"] if (bounced_cm and last_sub) else "")
            or (line_obj.get("report_status") if (bounced_cm and line_obj) else "")
            or ("推进中" if rp["status"] == "open" else "")
        )
        prefill_pct = (
            rp["progress_pct"]
            if rp["progress_pct"] is not None
            else (
                last_sub["progress_pct"]
                if (last_sub and last_sub["progress_pct"] is not None)
                else (line_obj.get("progress_pct") if line_obj else None)
            )
        )
        prefill_completed_date = str(
            rp.get("completed_date")
            or ((last_sub.get("completed_date") or "") if (bounced_cm and last_sub) else "")
            or ((line_obj.get("completed_date") or "") if (bounced_cm and line_obj) else "")
            or ""
        )
        approver_label = ""
        if active_s:
            ap_u = str(active_s["approver"] or "")
            ap_nm = real_names.get(ap_u, ap_u)
            ro_nm = ROLE_LABELS.get(str(active_s.get("role") or ""), "")
            approver_label = f"{ro_nm} · {ap_nm}" if (ro_nm and ap_nm) else (ap_nm or ro_nm)
        return {
            "id": rp["id"],
            "task_id": rp["task_id"],
            "dept_id": rp["dept_id"],
            "dept_name": dept_names.get(rp["dept_id"], ""),
            "period_kind": rp["period_kind"],
            "period_start": rp["period_start"],
            "period_end": rp["period_end"],
            "status": rp["status"],
            "state": rp["status"],
            "late": bool(rp["late"]),
            "held_by": held,
            "approver_label": approver_label,
            "report_status": rp["report_status"] or "",
            "progress_note": rp["progress_note"] or "",
            "progress_pct": rp["progress_pct"],
            "delay_note": rp["delay_note"] or "",
            "completed_date": str(rp.get("completed_date") or ""),
            "bounced_comment": bounced_cm,
            "bounced_by": bounced_by,
            "bounced_at": bounced_at,
            "prefill_note": prefill_note,
            "prefill_status": prefill_status,
            "prefill_pct": prefill_pct,
            "prefill_completed_date": prefill_completed_date,
            "submitted_by": rp["submitted_by"] or "",
            "submitted_at": str(rp["submitted_at"] or ""),
            "offline_reported": bool(rp.get("offline_reported")),
            "no_progress": bool(rp.get("no_progress")),
            "is_first_report": bool(rp.get("is_first_report")),
            "attachments": att_map.get(("report", rp["id"]), []),
            "check": check_by_rep.get(rp["id"]),
        }

    unapproved_depts_set = {
        rp["dept_id"]
        for rp in reps
        if rp["status"] in ("open", "flow") and rp["dept_id"] is not None
    }
    today_d = today_cn()
    today_iso = today_d.isoformat()
    dept_lines = []
    for l in lines:
        b_st = evaluate_branch_state(l, task_stage=r["stage"], today_iso=today_iso)
        is_coop = str(l.get("kind") or "resp") == "coop"
        l_reps = [] if is_coop else reps_by_dept.get(l["dept_id"], [])
        cur_rep = _serialize_rep(l_reps[-1], l) if l_reps else None
        flow_rp_raw = next((rp for rp in reversed(l_reps) if rp["status"] == "flow"), None)
        flow_rep = _serialize_rep(flow_rp_raw, l) if flow_rp_raw else None
        submitted_reps = [rp for rp in l_reps if rp["submitted_at"] is not None]
        prior_rep = _serialize_rep(submitted_reps[-1], l) if submitted_reps else None
        br_freq = l.get("freq") if l.get("freq") in VALID_FREQS else "weekly"
        nat_start, nat_end = period_bounds_for_date(br_freq, today_d)
        period_satisfied = True if is_coop else any(
            (nat_start <= str(rp.get("period_start") or "")[:10] <= nat_end)
            or (nat_start <= date_str_cn(rp.get("submitted_at")) <= nat_end)
            for rp in submitted_reps
        )
        score_locked = False if is_coop else _is_branch_score_locked(l, unapproved_depts_set)
        lls = [] if is_coop else line_leaders(l)
        br_bounce_cm, br_bounce_by, br_bounce_at = _find_branch_bounce_info(
            l, cur_rep["id"] if cur_rep and cur_rep["status"] == "open" else None
        )
        has_mgr_perm = (
            name in (l.get("dept_head"), l.get("dept_admin"))
            or l["dept_id"] in dept_roles_me
            or is_insp
        )
        if readonly_detail:
            can_assign = False
            can_plan = False
            can_report = False
            can_coop_ack = False
            can_edit_coop_note = False
        elif is_coop:
            # v2.5.0：会办/配合部门（中心）全量降级为纯只读元数据，零配合线上流转
            can_assign = False
            can_plan = False
            can_report = False
            can_coop_ack = False
            can_edit_coop_note = False
        else:
            can_assign = bool(
                (
                    (r["stage"] == "pending_accept" and l["line_status"] in ("pending_assign", "pending_plan", "rejected"))
                    or (r["stage"] == "active" and l["line_status"] == "active")
                )
                and has_mgr_perm
            )
            can_plan = bool(
                r["stage"] == "pending_accept"
                and l["line_status"] in ("pending_plan", "rejected")
                and (l.get("executor") == name or has_mgr_perm)
            )
            can_report = bool(
                r["stage"] == "active"
                and l["line_status"] == "active"
                and flow_rep is None
                and (
                    l.get("executor") == name
                    or name in (l.get("dept_head"), l.get("dept_admin"))
                    or l["dept_id"] in dept_roles_me
                    or (not l.get("executor") and l["dept_id"] in member_depts)
                )
            )
            can_coop_ack = False
            can_edit_coop_note = False

        ms_info = (
            {
                "milestones": [],
                "milestone_total_count": 0,
                "milestone_done_count": 0,
                "milestone_overdue": False,
                "next_milestone": None,
            }
            if is_coop
            else summarize_milestones(l.get("milestones"), today_iso, branch_done=b_st["done"])
        )
        saved_draft_obj = None if is_coop else parse_optional_json_dict(l.get("saved_draft"))
        draft_restored = bool(saved_draft_obj)
        consec_np, fuse_act, fuse_hint = fuse_state_by_dept.get(l["dept_id"], (0, False, ""))
        coop_note_val = str(l.get("coop_note") or "") if is_coop else ""
        if cur_rep and cur_rep["status"] == "open" and draft_restored:
            cur_rep["draft_restored"] = True

        dhs = line_dept_heads(l, include_org_heads=True, conn=conn)
        dept_lines.append(
            {
                "id": l["id"],
                "dept_id": l["dept_id"],
                "dept_name": dept_names.get(l["dept_id"], f"#{l['dept_id']}"),
                "kind": l["kind"],
                "line_status": b_st["line_status"],
                "status": b_st["line_status"],
                "done": b_st["done"],
                "overdue": b_st["overdue"],
                "dept_admin": l["dept_admin"] or "",
                "supervisor_head": l.get("supervisor_head") or "",
                "dept_head": dhs[0] if dhs else (l["dept_head"] or ""),
                "dept_heads": dhs,
                "lead_leaders": lls,
                "lead_leader": lls[0] if lls else "",
                "executor": l["executor"] or "",
                "acked_at": str(l.get("acked_at") or ""),
                "acked_by": l.get("acked_by") or "",
                "coop_note": coop_note_val,
                "coop_note_by": str(l.get("coop_note_by") or "") if is_coop else "",
                "coop_note_at": str(l.get("coop_note_at") or "") if is_coop else "",
                "mreport_sync_hint": None if is_coop else parse_optional_json_dict(l.get("mreport_sync_hint")),
                "milestones": ms_info["milestones"],
                "milestone_total_count": ms_info["milestone_total_count"],
                "milestone_done_count": ms_info["milestone_done_count"],
                "milestone_overdue": ms_info["milestone_overdue"],
                "next_milestone": ms_info["next_milestone"],
                "saved_draft": saved_draft_obj,
                "draft_restored": draft_restored,
                "consecutive_no_progress": consec_np,
                "no_progress_fuse_active": fuse_act,
                "no_progress_fuse_hint": fuse_hint,
                "standard": "" if is_coop else (l.get("standard") or l.get("accept_criteria") or ""),
                "accept_criteria": "" if is_coop else (l.get("standard") or l.get("accept_criteria") or ""),
                "deadline": "" if is_coop else (l["deadline"] or ""),
                "freq": "" if is_coop else (l.get("freq") or "weekly"),
                "feedback_freq": "" if is_coop else (l.get("freq") or "weekly"),
                "progress_pct": None if is_coop else l.get("progress_pct"),
                "progress_note": (coop_note_val or str(l.get("progress_note") or "")) if is_coop else (l.get("progress_note") or ""),
                "report_status": "" if is_coop else (l.get("report_status") or "推进中"),
                "completed_date": "" if is_coop else str(l.get("completed_date") or ""),
                "score": "" if is_coop else (l.get("score") or ""),
                "score_locked": score_locked,
                "period_satisfied": period_satisfied,
                "bounced_comment": br_bounce_cm,
                "bounced_by": br_bounce_by,
                "bounced_at": br_bounce_at,
                "can_assign": can_assign,
                "can_plan": can_plan,
                "can_report": can_report,
                "can_coop_ack": can_coop_ack,
                "can_edit_coop_note": can_edit_coop_note,
                "current_report": cur_rep,
                "flow_report": flow_rep,
                "prior": prior_rep,
                "open_reports": [
                    _serialize_rep(rp, l) for rp in l_reps if rp["status"] in ("open", "flow")
                ],
                "history_reports": [_serialize_rep(rp, l) for rp in reversed(submitted_reps)],
            }
        )

    line_by_dept = {l["dept_id"]: l for l in lines}
    valid_reps = [
        rp for rp in reps if rp["status"] != "voided" and rp.get("report_status") != "已作废"
    ]
    open_reports = [
        _serialize_rep(rp, line_by_dept.get(rp["dept_id"]))
        for rp in valid_reps
        if rp["status"] in ("open", "flow")
    ]
    current_report = (
        _serialize_rep(valid_reps[-1], line_by_dept.get(valid_reps[-1]["dept_id"])) if valid_reps else None
    )
    active_approve_steps = [
        s for s in steps if s["status"] == "active" and s["kind"] == "approve"
    ]
    pending_lrs = [lr for lr in leader_reports_out if lr.get("status") == "pending"]
    held_by, held_label, held_info = compute_held_detail(
        r,
        lines,
        active_approve_steps,
        [rp for rp in valid_reps if rp["status"] == "open"],
        pending_leader_reports=pending_lrs,
        caller=name,
        real_names=real_names,
        inspectors=inspectors_set,
    )
    has_pending_change = any(c["status"] == "flow" for c in changes)
    has_active_completion = any(
        s["stage"] == "completion" and s["status"] in ("active", "pending") for s in steps
    )
    base_task = _serialize_task_row(
        r,
        {cat["id"]: cat} if cat else {},
        lines,
        held_by=held_by,
        held_label=held_label,
        held_info=held_info,
        dept_names=dept_names,
        today_iso=today_iso,
        has_pending_change=has_pending_change,
        has_active_completion=has_active_completion,
    )

    steps_out = [
        {
            **dict(s),
            "dept_name": dept_names.get(s["dept_id"], "") if s.get("dept_id") else "",
            "acted_at": str(s["acted_at"] or ""),
            "created_at": str(s["created_at"] or ""),
            "activated_at": str(s.get("activated_at") or s["created_at"] or ""),
        }
        for s in steps
    ]
    all_reports_out = [
        _serialize_rep(rp, line_by_dept.get(rp["dept_id"]))
        for rp in reversed(reps)
    ]
    changes_out = [
        {
            **dict(c),
            "state": c["status"],
            "proposer": c["submitted_by"],
            "dept_name": dept_names.get(c["dept_id"], ""),
            "attachments": att_map.get(("change", c["id"]), []),
            "steps": [s for s in steps_out if s["stage"] == "change" and s["report_id"] == c["id"]],
        }
        for c in changes
    ]
    directives_out = [
        {
            **dict(d),
            "note": d["text"],
            "targets": targets_by_dir.get(d["id"], []),
            "my_unacked": any(
                t["username"] == name and not t["acked_at"]
                for t in targets_by_dir.get(d["id"], [])
            ),
        }
        for d in directives
    ]
    assessments_out = [
        {
            "id": a["id"],
            "note": a["note"],
            "file_name": a["file_name"],
            "filename": a["file_name"],
            "status": a["status"],
            "state": a["status"],
            "created_by": a["created_by"],
            "proposer": a["created_by"],
            "created_at": str(a["created_at"] or ""),
            "decided_at": str(a["decided_at"] or ""),
            "attachments": att_map.get(("assessment", a["id"]), []),
            "steps": [s for s in steps_out if s["stage"] == "assess" and s["report_id"] == a["id"]],
        }
        for a in assessments
    ]
    my_notices_out: list[dict] = []
    if not readonly_detail:
        for nt in nt_rows:
            act_u = str(nt.get("actor") or "")
            rs = str(nt.get("ref_stage") or "")
            my_notices_out.append(
                {
                    "id": nt["id"],
                    "task_id": nt["task_id"],
                    "dept_id": nt.get("dept_id"),
                    "dept_name": dept_names.get(nt["dept_id"], "") if nt.get("dept_id") else "",
                    "notice_kind": nt.get("notice_kind") or "return_notice",
                    "ref_stage": rs,
                    "ref_stage_label": RETURN_STAGE_LABELS.get(rs, "任务退回"),
                    "actor": act_u,
                    "actor_name": real_names.get(act_u, act_u),
                    "comment": nt.get("comment") or "",
                    "target_role": nt.get("target_role") or "",
                    "acked_at": nt.get("acked_at"),
                    "created_at": str(nt.get("created_at") or ""),
                }
            )

    my_actions = (
        []
        if readonly_detail
        else build_my_actions(
            r,
            dept_lines,
            steps_out,
            changes_out,
            assessments_out,
            directives_out,
            leader_reports_out=leader_reports_out,
            notices_out=my_notices_out,
            caller=name,
            dept_roles_me=dept_roles_me,
            member_depts=member_depts,
            real_names=real_names,
            is_inspector=is_insp,
        )
    )
    dl_by_dept = {dl["dept_id"]: dl for dl in dept_lines}
    ser_rep_by_id: dict[int, dict] = {}
    for dl_item in dept_lines:
        if dl_item.get("flow_report"):
            ser_rep_by_id[dl_item["flow_report"]["id"]] = dl_item["flow_report"]
        for rp_item in (dl_item.get("open_reports") or []) + (dl_item.get("history_reports") or []):
            ser_rep_by_id[rp_item["id"]] = rp_item
    for act in my_actions:
        act_kind = act.get("kind")
        if act_kind == "withdraw_report":
            dl_hit = dl_by_dept.get(act.get("dept_id"))
            f_rep = (
                ser_rep_by_id.get(act.get("report_id"))
                or (dl_hit.get("flow_report") if dl_hit else None)
                or {}
            )
            cd_w = str(
                f_rep.get("completed_date")
                or (dl_hit.get("completed_date") if dl_hit else "")
                or ""
            )
            act["completed_date"] = cd_w
            act["prefill_completed_date"] = cd_w
        elif act_kind == "report":
            dl_hit = dl_by_dept.get(act.get("dept_id"))
            open_sorted = sorted(
                [
                    rp_o
                    for rp_o in ((dl_hit.get("open_reports") or []) if dl_hit else [])
                    if rp_o.get("status") == "open"
                ],
                key=lambda x: x["id"],
            )
            prim_rep = (
                ser_rep_by_id.get(act.get("report_id"))
                or (open_sorted[0] if open_sorted else {})
            )
            lat_open = open_sorted[-1] if open_sorted else {}
            prior_r = (
                (dl_hit.get("prior") or ((dl_hit.get("history_reports") or [None])[0]) or {})
                if dl_hit
                else {}
            )
            has_bnc = bool(
                act.get("bounced_comment")
                or (dl_hit and dl_hit.get("bounced_comment"))
                or lat_open.get("bounced_comment")
            )
            cd_open = str(
                lat_open.get("completed_date")
                or prim_rep.get("completed_date")
                or ""
            )
            cd_pf = cd_open or (
                str(
                    prior_r.get("completed_date")
                    or (dl_hit.get("completed_date") if dl_hit else "")
                    or ""
                )
                if has_bnc
                else str((dl_hit.get("completed_date") if dl_hit else "") or "")
            )
            act["completed_date"] = cd_open or str(
                (dl_hit.get("completed_date") if dl_hit else "") or ""
            )
            act["prefill_completed_date"] = cd_pf
            sd_hit = (dl_hit.get("saved_draft") if dl_hit else None) or None
            if sd_hit and not open_sorted:
                if not act.get("prefill_note") and sd_hit.get("progress_note"):
                    act["prefill_note"] = sd_hit["progress_note"]
                if sd_hit.get("report_status"):
                    act["prefill_status"] = sd_hit["report_status"]
                if sd_hit.get("progress_pct") is not None:
                    act["prefill_pct"] = sd_hit["progress_pct"]
                if sd_hit.get("delay_note"):
                    act["prefill_delay_note"] = sd_hit["delay_note"]
                if sd_hit.get("completed_date"):
                    act["completed_date"] = sd_hit["completed_date"]
                    act["prefill_completed_date"] = sd_hit["completed_date"]
                from_rid = sd_hit.get("from_report_id")
                if from_rid and not act.get("attachments"):
                    act["attachments"] = att_map.get(("report", int(from_rid)), [])

    eff_targets = list(base_task.get("issue_leaders") or [])
    is_task_lead_caller = bool(
        name in (base_task.get("lead_leaders") or [])
        or name in (base_task.get("line_lead_leaders") or [])
    )
    # v2.5.1：保持删除「向任务下达领导汇报」；恢复督办专责独有「发起考核」（正向/负向+必填佐证→牵头/下达领导审结）；
    # 「下达要求」严格收窄为仅任务下达领导或本任务牵头领导
    can_leader_report = False
    can_assess = bool(not readonly_detail and _is_inspector(name))
    can_direct = bool(
        not readonly_detail
        and r["stage"] != "archived"
        and (name in eff_targets or is_task_lead_caller)
    )
    linked_references = list(links)

    # 督办专责静默代推进在途领导审批步（不进待办、不做红点提醒，仅在任务详情页低干扰按需操作）
    leader_proxy_actions: list[dict] = []
    if not readonly_detail and _is_inspector(name) and r["stage"] != "archived":
        active_ldr_users: list[str] = []
        for st_p in steps_out:
            if (
                st_p.get("status") == "active"
                and st_p.get("kind") == "approve"
                and st_p.get("role") in ("lead_leader", "issue_leader")
                and st_p.get("approver")
                and st_p.get("approver") != name
                and st_p["approver"] not in active_ldr_users
            ):
                active_ldr_users.append(st_p["approver"])
        seen_proxy_sids: set[int] = set()
        for ldr_u in active_ldr_users:
            ldr_acts = build_my_actions(
                base_task,
                dept_lines,
                steps_out,
                changes_out,
                assessments_out,
                directives_out,
                leader_reports_out=[],
                notices_out=[],
                caller=ldr_u,
                dept_roles_me=set(),
                member_depts=set(),
                is_inspector=False,
                real_names=real_names,
            )
            for la in ldr_acts:
                sid_la = la.get("step_id")
                if (
                    sid_la
                    and la.get("role") in ("lead_leader", "issue_leader")
                    and int(sid_la) not in seen_proxy_sids
                ):
                    seen_proxy_sids.add(int(sid_la))
                    leader_proxy_actions.append(
                        {
                            **la,
                            "proxy_as_leader": True,
                            "target_approver": ldr_u,
                            "target_approver_name": real_names.get(ldr_u, ldr_u),
                        }
                    )

    return {
        **base_task,
        "readonly_supervision": readonly_detail,
        "my_actions": my_actions,
        "leader_proxy_actions": leader_proxy_actions,
        "my_notices": my_notices_out,
        "can_view_qc": can_view_qc,
        "can_leader_report": can_leader_report,
        "can_assess": can_assess,
        "can_direct": can_direct,
        "leader_reports": leader_reports_out,
        "category": cat,
        "category_config": cat["config"] if cat else {},
        "steps": steps_out,
        "accept_steps": [s for s in steps_out if s["stage"] == "accept"],
        "report_steps": [s for s in steps_out if s["stage"] == "report"],
        "completion_steps": [s for s in steps_out if s["stage"] == "completion"],
        "lines": dept_lines,
        "dept_lines": dept_lines,
        "resp_lines": [dl for dl in dept_lines if dl["kind"] == "resp"],
        "coop_lines": [dl for dl in dept_lines if dl["kind"] == "coop"],
        "reports": all_reports_out,
        "current_report": current_report,
        "open_reports": open_reports,
        "changes": changes_out,
        "directives": directives_out,
        "assessments": assessments_out,
        "branch_events": branch_events,
        "links": links,
        "linked_tasks": links,
        "linked_references": linked_references,
        **({"checks": [dict(c) for c in checks]} if can_view_qc else {}),
    }


# ==================== 1.1 任务初始化与发布 ====================


def _normalize_branch_specs(
    raw_specs,
    raw_ids,
    depts_by_id: dict,
    default_freq: str,
    *,
    issue_leaders_set: set[str] | None = None,
) -> tuple[list[dict], str | None]:
    specs: list[dict] = []
    seen: set[int] = set()
    il_set = issue_leaders_set or set()
    if isinstance(raw_specs, list) and raw_specs:
        for item in raw_specs:
            if isinstance(item, int):
                did = item
                obj = {}
            elif isinstance(item, dict):
                try:
                    did = int(item.get("dept_id"))
                except (TypeError, ValueError):
                    return [], "部门 ID 格式非法"
                obj = item
            else:
                return [], "部门列表格式非法"
            if did not in depts_by_id:
                return [], f"部门不存在: #{did}"
            if did in seen:
                continue
            seen.add(did)
            roles = depts_by_id[did].get("roles") or {}
            has_ll_key = (
                "lead_leaders" in obj
                or "lead_leader" in obj
                or bool(obj.get("_lead_leaders_explicit"))
            )
            if has_ll_key:
                lls = _clean_user_list(
                    obj.get("lead_leaders") if "lead_leaders" in obj else obj.get("lead_leader")
                )
            else:
                dept_ldr = str(roles.get("leader") or "").strip()
                lls = [dept_ldr] if (dept_ldr and dept_ldr not in il_set) else []
            fq = str(obj.get("freq") or default_freq).strip()
            if fq not in VALID_FREQS:
                fq = default_freq
            raw_sh = obj.get("supervisor_head") if "supervisor_head" in obj else None
            raw_ex = obj.get("executor") if "executor" in obj else None
            has_dh_key = "dept_heads" in obj or "dept_head" in obj
            if "dept_heads" in obj:
                dhs = _clean_user_list(obj.get("dept_heads"))
                dh_first = dhs[0] if dhs else None
            elif "dept_head" in obj:
                dh_single = str(obj.get("dept_head") or "").strip() or None
                dhs = [dh_single] if dh_single else []
                dh_first = dh_single
            else:
                org_heads = _clean_user_list(
                    roles.get("heads") or ([roles.get("head")] if roles.get("head") else [])
                )
                dhs = org_heads
                dh_first = org_heads[0] if org_heads else None
            has_std = "standard" in obj
            has_dl = "deadline" in obj
            has_cd = "completed_date" in obj and obj.get("completed_date") is not None
            cd_val = str(obj.get("completed_date") or "").strip() if has_cd else None
            if cd_val and not (re.fullmatch(r"\d{4}-\d{2}-\d{2}", cd_val) and _safe_date(cd_val)):
                return [], f"实际完成时间日期格式须为 YYYY-MM-DD：{cd_val}"
            has_ms = "milestones" in obj and obj.get("milestones") is not None
            ms_val: list[dict] = []
            if has_ms:
                ms_val, ms_err = normalize_milestones(obj.get("milestones"))
                if ms_err:
                    return [], ms_err
            specs.append(
                {
                    "dept_id": did,
                    "dept_admin": str(obj.get("dept_admin") or roles.get("admin") or "").strip() or None,
                    "supervisor_head": None if raw_sh is None else str(raw_sh).strip(),
                    "dept_head": dh_first,
                    "dept_heads": dhs,
                    "_has_dept_heads": has_dh_key,
                    "lead_leaders": lls,
                    "executor": None if raw_ex is None else str(raw_ex).strip(),
                    "standard": str(obj.get("standard") or "").strip(),
                    "_has_standard": has_std,
                    "deadline": str(obj.get("deadline") or "").strip(),
                    "_has_deadline": has_dl,
                    "freq": fq,
                    **({"completed_date": cd_val, "_has_completed_date": True} if has_cd else {}),
                    **({"milestones": ms_val, "_has_milestones": True} if has_ms else {}),
                }
            )
    elif raw_ids:
        for raw_d in raw_ids:
            try:
                did = int(raw_d)
            except (TypeError, ValueError):
                return [], "部门 ID 格式非法"
            if did not in depts_by_id:
                return [], f"部门不存在: #{did}"
            if did in seen:
                continue
            seen.add(did)
            roles = depts_by_id[did].get("roles") or {}
            dept_ldr = str(roles.get("leader") or "").strip()
            org_heads = _clean_user_list(
                roles.get("heads") or ([roles.get("head")] if roles.get("head") else [])
            )
            specs.append(
                {
                    "dept_id": did,
                    "dept_admin": roles.get("admin") or None,
                    "supervisor_head": None,
                    "dept_head": org_heads[0] if org_heads else None,
                    "dept_heads": org_heads,
                    "_has_dept_heads": False,
                    "lead_leaders": [dept_ldr] if (dept_ldr and dept_ldr not in il_set) else [],
                    "executor": None,
                    "standard": "",
                    "_has_standard": False,
                    "deadline": "",
                    "_has_deadline": False,
                    "freq": default_freq,
                }
            )
    return specs, None


def _apply_branch_configs(
    specs: list[dict],
    branch_configs: dict | None,
    branch_leaders: dict | None,
) -> str | None:
    """将立项/维护请求中的 branch_configs 与兼容 branch_leaders 合并到各部门支线规格。"""
    b_cfgs = branch_configs if isinstance(branch_configs, dict) else {}
    b_ldrs = branch_leaders if isinstance(branch_leaders, dict) else {}
    if not b_cfgs and not b_ldrs:
        return None
    for sp in specs:
        did = sp["dept_id"]
        ldr_raw = b_ldrs.get(str(did)) if str(did) in b_ldrs else b_ldrs.get(did)
        if ldr_raw is not None:
            sp["lead_leaders"] = _clean_user_list(ldr_raw)
        cfg = b_cfgs.get(str(did)) if str(did) in b_cfgs else b_cfgs.get(did)
        if not isinstance(cfg, dict):
            continue
        if "lead_leaders" in cfg or "lead_leader" in cfg:
            sp["lead_leaders"] = _clean_user_list(
                cfg.get("lead_leaders") if "lead_leaders" in cfg else cfg.get("lead_leader")
            )
        if "executor" in cfg:
            raw_ex = cfg.get("executor")
            sp["executor"] = "" if raw_ex == "" else (str(raw_ex).strip() if raw_ex else None)
        if "supervisor_head" in cfg:
            raw_sh = cfg.get("supervisor_head")
            sp["supervisor_head"] = "" if raw_sh == "" else (str(raw_sh).strip() if raw_sh else None)
        if "dept_head" in cfg and str(cfg.get("dept_head") or "").strip():
            sp["dept_head"] = str(cfg["dept_head"]).strip()
        if "dept_admin" in cfg and str(cfg.get("dept_admin") or "").strip():
            sp["dept_admin"] = str(cfg["dept_admin"]).strip()
        if "deadline" in cfg:
            dl_v = str(cfg.get("deadline") or "").strip()
            if dl_v and not _safe_date(dl_v):
                return f"支线完成时限日期格式须为 YYYY-MM-DD：{dl_v}"
            sp["deadline"] = dl_v
        if "standard" in cfg or "accept_criteria" in cfg:
            sp["standard"] = str(
                cfg.get("standard") if "standard" in cfg else cfg.get("accept_criteria") or ""
            ).strip()
        if "freq" in cfg or "feedback_freq" in cfg:
            fq_v = str(cfg.get("freq") or cfg.get("feedback_freq") or "").strip()
            if fq_v in VALID_FREQS:
                sp["freq"] = fq_v
        if "completed_date" in cfg and cfg.get("completed_date") is not None:
            cd_v = str(cfg.get("completed_date") or "").strip()
            if cd_v and not (re.fullmatch(r"\d{4}-\d{2}-\d{2}", cd_v) and _safe_date(cd_v)):
                return f"实际完成时间日期格式须为 YYYY-MM-DD：{cd_v}"
            sp["completed_date"] = cd_v
            sp["_has_completed_date"] = True
        if "milestones" in cfg and cfg.get("milestones") is not None:
            ms_v, ms_err = normalize_milestones(cfg.get("milestones"))
            if ms_err:
                return ms_err
            sp["milestones"] = ms_v
            sp["_has_milestones"] = True
    return None


def _approver_chain_signature(cat_id: int, issue_leaders: list[str], lines: list) -> tuple:
    """构建影响在途审批链的签名快照：仅当类别、下达领导或支线审核节点人员变动时才重建未审步骤。"""
    return (
        int(cat_id),
        tuple(issue_leaders),
        tuple(
            (
                int(l["dept_id"]),
                str(l["kind"]),
                str(l.get("supervisor_head") or ""),
                str(l.get("dept_head") or ""),
                tuple(line_dept_heads(l, include_org_heads=False)),
                tuple(line_leaders(l)),
            )
            for l in lines
        ),
    )


def create_or_update_task_record(
    conn,
    *,
    actor: str,
    cat: dict,
    depts_by_id: dict,
    payload: dict,
    existing_code: str | None = None,
) -> tuple[dict | None, str | None]:
    """统一立项/幂等回导落库核心：
    - 若 existing_code 命中既有任务：仅原地幂等更新本次实际提供的字段与主配支线，保留原类别、领导、扩展字段与未变在途审批步；
    - 否则生成全新不可变 12 位任务编号 code + 递增流水号 seq_no，进入 1.2 pending_accept。
    """
    title = str(payload.get("title") or "").strip()
    if not title:
        return None, "任务内容不能为空"

    existing = None
    if existing_code:
        existing = _find_task_by_code_or_display(conn, existing_code.strip())

    # 幂等回导命中既有任务时：除非显式指定 category_explicit，否则保留任务原属类别，杜绝回导覆盖原类别
    effective_cat = cat
    if existing and not payload.get("category_explicit"):
        orig_cat = get_category_row(conn, existing["category_id"])
        if orig_cat:
            effective_cat = orig_cat

    cat_cfg = effective_cat["config"]
    cat_fields = cat_cfg["fields"]
    is_annual_direct = bool(
        is_annual_direct_active_category(effective_cat) or payload.get("direct_active")
    )
    raw_req_freq = str(payload.get("feedback_freq") or payload.get("freq") or "").strip()
    if raw_req_freq in VALID_FREQS:
        default_freq = raw_req_freq
    elif is_annual_direct:
        default_freq = "quarterly"
    else:
        default_freq = cat_cfg.get("default_freq", "weekly")
    present_fields = set(payload.get("_present_fields") or [])
    is_partial_import = bool(payload.get("_import_partial"))

    raw_ad = str(payload.get("assign_date") or "").strip()
    raw_dl = str(payload.get("deadline") or "").strip()
    assign_date = normalize_flex_date(raw_ad, default_today=bool(payload.get("_from_sheet") and not existing))
    deadline = normalize_flex_date(raw_dl, default_today=False)
    if raw_ad and not assign_date:
        return None, "任务下达时间日期格式须为 YYYY-MM-DD"
    if raw_dl and not deadline:
        return None, "完成时限日期格式须为 YYYY-MM-DD 或 YYYY年M月"
    item_seq_val = str(payload.get("item_seq") or "").strip()
    top_accept_std = str(payload.get("accept_criteria") or payload.get("standard") or "").strip()

    if not cat_fields.get("issue_leader", True):
        issue_leaders: list[str] = []
    elif existing:
        has_explicit_il = (
            ("issue_leaders" in payload and bool(_clean_user_list(payload.get("issue_leaders"))))
            or ("issue_leader" in payload and bool(_clean_user_list(payload.get("issue_leader"))))
            or bool(payload.get("_issue_leaders_explicit"))
            or ("issue_leaders" in present_fields)
        )
        if has_explicit_il:
            issue_leaders = _clean_user_list(payload.get("issue_leaders") or payload.get("issue_leader"))
        else:
            issue_leaders = _task_issue_leaders(cat_fields, existing)
        if not issue_leaders:
            return None, "请选择任务下达领导"
    else:
        issue_leaders = _clean_user_list(payload.get("issue_leaders") or payload.get("issue_leader"))
        if not issue_leaders:
            return None, "请选择任务下达领导"
    issue_leaders_set = set(issue_leaders)

    l1_name = str(payload.get("l1_name") or payload.get("l1_cat") or "").strip()
    l2_name = str(payload.get("l2_name") or payload.get("l2_cat") or "").strip()
    l3_name = str(payload.get("l3_name") or payload.get("l3_cat") or "").strip()
    raw_cls = payload.get("classify")
    if isinstance(raw_cls, list) and not (l1_name or l2_name or l3_name):
        l1_name = str(raw_cls[0] or "").strip() if len(raw_cls) > 0 else ""
        l2_name = str(raw_cls[1] or "").strip() if len(raw_cls) > 1 else ""
        l3_name = str(raw_cls[2] or "").strip() if len(raw_cls) > 2 else ""

    has_explicit_resp_objs = bool(
        payload.get("resp_depts")
        or payload.get("resp_branches")
        or payload.get("branch_configs")
        or payload.get("branch_leaders")
    )
    has_explicit_coop_objs = bool(
        payload.get("coop_depts")
        or payload.get("coop_branches")
        or payload.get("branch_configs")
        or payload.get("branch_leaders")
    )

    if payload.get("all_depts"):
        raw_resp_ids = [d["id"] for d in depts_by_id.values() if d.get("enabled", True)]
    else:
        raw_resp_ids = payload.get("resp_dept_ids") or payload.get("dept_ids") or (
            [payload["dept_id"]] if payload.get("dept_id") else []
        )

    old_lines = [dict(l) for l in _task_lines(conn, existing["id"])] if existing else []
    if existing and is_partial_import and "resp_depts" not in present_fields and not raw_resp_ids and not has_explicit_resp_objs:
        raw_resp_ids = [l["dept_id"] for l in old_lines if l["kind"] == "resp"]

    resp_specs, err = _normalize_branch_specs(
        payload.get("resp_depts") or payload.get("resp_branches"),
        raw_resp_ids,
        depts_by_id,
        default_freq,
        issue_leaders_set=issue_leaders_set,
    )
    if err:
        return None, err
    if not resp_specs:
        return None, "请至少选择一个责任部门（主办）"

    # 单责任部门时兼容顶层角色覆盖参数；顶层牵头领导参数适用于所有未显式独立配置的主办支线
    if len(resp_specs) == 1 and not (payload.get("resp_depts") or payload.get("resp_branches")):
        s0 = resp_specs[0]
        if payload.get("dept_admin"):
            s0["dept_admin"] = str(payload["dept_admin"]).strip()
        if payload.get("dept_head"):
            s0["dept_head"] = str(payload["dept_head"]).strip()
        if payload.get("executor"):
            s0["executor"] = str(payload["executor"]).strip()
    raw_bcfg = payload.get("branch_configs") if isinstance(payload.get("branch_configs"), dict) else {}
    raw_bldrs = payload.get("branch_leaders") if isinstance(payload.get("branch_leaders"), dict) else {}
    def _branch_has_explicit_ll(did: int) -> bool:
        b = raw_bcfg.get(str(did)) if isinstance(raw_bcfg.get(str(did)), dict) else (raw_bcfg.get(did) if isinstance(raw_bcfg.get(did), dict) else {})
        return (str(did) in raw_bldrs or did in raw_bldrs) or any(
            k in b for k in ("lead_leaders", "lead_leader", "_lead_leaders_explicit")
        )
    if (
        not (payload.get("resp_depts") or payload.get("resp_branches"))
        and (
            "lead_leaders" in payload
            or "lead_leader" in payload
            or payload.get("_lead_leaders_explicit")
        )
    ):
        top_lls = _clean_user_list(payload.get("lead_leaders") or payload.get("lead_leader"))
        target_specs = [sp for sp in resp_specs if not _branch_has_explicit_ll(sp["dept_id"])]
        auto_union: list[str] = []
        for sp in target_specs:
            for u in sp.get("lead_leaders") or []:
                if u not in auto_union:
                    auto_union.append(u)
        if target_specs and (
            len(resp_specs) == 1
            or (bool(payload.get("_lead_leaders_explicit")) and top_lls != auto_union)
        ):
            for sp in target_specs:
                sp["lead_leaders"] = list(top_lls)

    raw_coop_ids = (
        payload.get("coop_dept_ids")
        or payload.get("coop_ids")
        or payload.get("assist_dept_ids")
        or []
    )
    if existing and is_partial_import and "coop_depts" not in present_fields and not raw_coop_ids and not has_explicit_coop_objs:
        raw_coop_ids = [l["dept_id"] for l in old_lines if l["kind"] == "coop"]

    coop_specs, err = _normalize_branch_specs(
        payload.get("coop_depts") or payload.get("coop_branches"),
        raw_coop_ids,
        depts_by_id,
        default_freq,
        issue_leaders_set=issue_leaders_set,
    )
    if err:
        return None, err
    resp_set = {s["dept_id"] for s in resp_specs}
    coop_specs = [s for s in coop_specs if s["dept_id"] not in resp_set]
    if not cat_fields.get("coop_depts", True):
        coop_specs = []

    bcfg_err = _apply_branch_configs(
        resp_specs + coop_specs,
        payload.get("branch_configs"),
        payload.get("branch_leaders"),
    )
    if bcfg_err:
        return None, bcfg_err

    # 按任务类别字段矩阵裁剪已关闭字段；配合支线仅保留只读元数据；主办支线自动静默提取完成标准子时间节点
    for sp in resp_specs:
        if not cat_fields.get("lead_leader", True):
            sp["lead_leaders"] = []
        if not cat_fields.get("supervisor_head", False):
            sp["supervisor_head"] = None
        if not cat_fields.get("standard", True):
            sp["standard"] = ""
        elif not sp.get("standard") and top_accept_std:
            sp["standard"] = top_accept_std
        if sp.get("standard") and not sp.get("_has_milestones"):
            auto_ms = extract_substandard_milestones(
                sp["standard"],
                deadline=sp.get("deadline") or deadline,
            )
            if auto_ms:
                sp["milestones"] = auto_ms
                sp["_has_milestones"] = True
    for sp in coop_specs:
        sp["lead_leaders"] = []
        sp["supervisor_head"] = None
        sp["standard"] = ""
        sp["deadline"] = ""

    cf_defs = {f["key"]: f for f in (cat_cfg.get("custom_fields") or [])}
    _internal_extra_keys = ("_source_row", "_source_sheet", "_import_id")
    extra_in = payload.get("extra") or {}
    merged_extra = _jload_dict(existing.get("extra")) if existing else {}
    if isinstance(extra_in, dict):
        for k, v in extra_in.items():
            if (k in cf_defs or k in _internal_extra_keys) and v not in (None, ""):
                merged_extra[k] = v
    extra = {
        k: v
        for k, v in merged_extra.items()
        if (k in cf_defs or k in _internal_extra_keys) and v not in (None, "")
    }
    for k, fd in cf_defs.items():
        if fd.get("required") and k not in extra:
            return None, f"必填扩展字段缺失: {fd.get('label') or k}"

    raw_imp_note = str(
        payload.get("progress_note")
        if payload.get("progress_note") is not None
        else (payload.get("progress") or "")
    ).strip()
    if raw_imp_note in ("不填", "无需填写"):
        raw_imp_note = ""
    raw_imp_pct = payload.get("progress_pct")
    imp_pct: float | None = None
    if raw_imp_pct not in (None, "") and cat_fields.get("progress_pct", True):
        pct_s = str(raw_imp_pct).strip().rstrip("%").strip()
        try:
            pv = float(pct_s)
            if 0 <= pv <= 100:
                imp_pct = round(pv, 1)
            elif not payload.get("_from_sheet"):
                return None, "形象进度须在 0~100 之间"
        except (TypeError, ValueError):
            if not payload.get("_from_sheet"):
                return None, "形象进度须为 0~100 数字"

    raw_imp_rs = str(payload.get("report_status") or "").strip()
    if raw_imp_rs == "已销项":
        raw_imp_rs = "已完成"
    imp_rs = raw_imp_rs if raw_imp_rs in VALID_STATUSES else ""

    has_top_cd = "completed_date" in payload and payload.get("completed_date") is not None
    raw_imp_cd = str(payload.get("completed_date") or "").strip() if has_top_cd else ""
    if raw_imp_cd:
        cd_head = raw_imp_cd[:10]
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", cd_head) and _safe_date(cd_head):
            raw_imp_cd = cd_head
        elif payload.get("_from_sheet"):
            raw_imp_cd = ""
            has_top_cd = False
        else:
            return None, "实际完成时间日期格式须为 YYYY-MM-DD"

    has_top_ms = "milestones" in payload and payload.get("milestones") is not None
    top_ms_list: list[dict] = []
    if has_top_ms:
        top_ms_list, top_ms_err = normalize_milestones(payload.get("milestones"))
        if top_ms_err:
            return None, top_ms_err
        for sp in resp_specs:
            if not sp.get("_has_milestones"):
                sp["milestones"] = list(top_ms_list)
                sp["_has_milestones"] = True
    for sp in coop_specs:
        sp.pop("milestones", None)
        sp.pop("_has_milestones", None)

    td_cols = _ensure_v32_ledger_cols(conn)

    if existing:
        task_id = existing["id"]
        code = existing["code"]
        seq_no = existing["seq_no"] or existing["seq"]

        eff_ad = assign_date if (assign_date or "assign_date" in present_fields) else (existing["assign_date"] or "")
        eff_l1 = l1_name if (l1_name or "l1_name" in present_fields or not is_partial_import) else (existing["l1_name"] or "")
        eff_l2 = l2_name if (l2_name or "l2_name" in present_fields or not is_partial_import) else (existing["l2_name"] or "")
        eff_l3 = l3_name if (l3_name or "l3_name" in present_fields or not is_partial_import) else (existing["l3_name"] or "")
        eff_inc = True
        eff_rm = ""

        old_sig = _approver_chain_signature(
            existing["category_id"],
            _task_issue_leaders(cat_fields, existing),
            old_lines,
        )
        explicit_ll_in_sheet = "lead_leaders" in present_fields and bool(payload.get("_lead_leaders_explicit"))
        if explicit_ll_in_sheet:
            sheet_lls = _clean_user_list(payload.get("lead_leaders") or payload.get("lead_leader"))
            existing_resp_lls: list[str] = []
            for ol in old_lines:
                if ol["kind"] == "resp":
                    for u in line_leaders(ol):
                        if u not in existing_resp_lls:
                            existing_resp_lls.append(u)
            if sheet_lls != existing_resp_lls and cat_fields.get("lead_leader", True):
                for sp in resp_specs:
                    sp["lead_leaders"] = list(sheet_lls)
            else:
                explicit_ll_in_sheet = False

        preserve_roles = not (
            has_explicit_resp_objs
            or has_explicit_coop_objs
            or explicit_ll_in_sheet
            or (
                not is_partial_import
                and any(
                    payload.get(k)
                    for k in ("dept_admin", "dept_head", "supervisor_head", "executor", "lead_leaders", "lead_leader")
                )
            )
        )
        old_resp_snap = {
            l["dept_id"]: (
                str(l.get("standard") or ""),
                str(l.get("deadline") or ""),
                str(l.get("freq") or ""),
                str(l.get("executor") or ""),
            )
            for l in old_lines
            if l["kind"] == "resp"
        }
        _sync_task_branches_on_edit(
            conn,
            existing,
            resp_specs,
            coop_specs,
            deadline,
            preserve_roles_when_omitted=preserve_roles,
        )
        updated_lines_ex = [dict(l) for l in _task_lines(conn, task_id)]
        if existing["stage"] == "active":
            changed_resp_depts = [
                l["dept_id"]
                for l in updated_lines_ex
                if l["kind"] == "resp"
                and (
                    str(l.get("standard") or ""),
                    str(l.get("deadline") or ""),
                    str(l.get("freq") or ""),
                    str(l.get("executor") or ""),
                ) != old_resp_snap.get(l["dept_id"])
            ]
            for c_did in changed_resp_depts:
                _withdraw_branch_inflight_orders(conn, task_id, c_did)
            if changed_resp_depts:
                _ensure_active_task_period_reports(conn, task_id)
        lead_eq_issue = _compute_lead_eq_issue(cat_fields, issue_leaders, updated_lines_ex)
        p0_line = next((l for l in updated_lines_ex if l["kind"] == "resp"), updated_lines_ex[0])
        p0_lls = line_leaders(p0_line) if cat_fields.get("lead_leader", True) else []

        conn.execute(
            text(
                "UPDATE sup_tasks SET"
                " category_id = :cid, assign_date = :ad, title = :ti,"
                " l1_name = :l1, l2_name = :l2, l3_name = :l3,"
                " classify = :cls, extra = :ex,"
                " dept_id = :did, dept_admin = :da, dept_head = :dh,"
                " lead_leader = :ll, issue_leader = :il, issue_leaders = :ils,"
                " lead_eq_issue = :lei, deadline = COALESCE(NULLIF(:dl, ''), deadline),"
                " included = :inc, remark = :rm WHERE id = :id"
            ),
            {
                "cid": effective_cat["id"],
                "ad": eff_ad,
                "ti": title,
                "l1": eff_l1,
                "l2": eff_l2,
                "l3": eff_l3,
                "cls": json.dumps([eff_l1, eff_l2, eff_l3], ensure_ascii=False),
                "ex": json.dumps(extra, ensure_ascii=False),
                "did": p0_line["dept_id"],
                "da": p0_line["dept_admin"],
                "dh": p0_line["dept_head"],
                "ll": p0_lls[0] if p0_lls else None,
                "il": issue_leaders[0] if issue_leaders else None,
                "ils": json.dumps(issue_leaders, ensure_ascii=False),
                "lei": lead_eq_issue,
                "dl": deadline,
                "inc": eff_inc,
                "rm": eff_rm,
                "id": task_id,
            },
        )
        new_sig = _approver_chain_signature(effective_cat["id"], issue_leaders, updated_lines_ex)
        if new_sig != old_sig:
            refreshed_existing = conn.execute(
                text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
            ).mappings().first()
            _rebuild_unapproved_chain_steps(conn, refreshed_existing, cat_fields, updated_lines_ex, issue_leaders)
        if raw_imp_note or imp_pct is not None or raw_imp_cd or (imp_rs and (raw_imp_note or imp_pct is not None)):
            upd_br_sets = []
            upd_br_params: dict = {"t": task_id}
            if raw_imp_note:
                upd_br_sets.append("progress_note = :imp_pn")
                upd_br_params["imp_pn"] = raw_imp_note
            if imp_pct is not None:
                upd_br_sets.append("progress_pct = :imp_pp")
                upd_br_params["imp_pp"] = imp_pct
            if imp_rs and (raw_imp_note or imp_pct is not None or imp_rs in ("延期", "滞后", "已完成")):
                upd_br_sets.append("report_status = :imp_rs")
                upd_br_params["imp_rs"] = imp_rs
            if "completed_date" in td_cols and raw_imp_cd:
                upd_br_sets.append("completed_date = :imp_cd")
                upd_br_params["imp_cd"] = raw_imp_cd
            if upd_br_sets:
                conn.execute(
                    text(
                        f"UPDATE sup_task_depts SET {', '.join(upd_br_sets)}"
                        " WHERE task_id = :t AND kind = 'resp'"
                    ),
                    upd_br_params,
                )
        recompute_task_aggregates(conn, task_id, preserve_task_deadline=bool(deadline))
        _advance_accept_convergence(conn, task_id)
        disp_ex = format_display_code(
            {"id": task_id, "seq_no": seq_no, "assign_date": eff_ad, "created_at": existing.get("created_at")}
        )
        return {"id": task_id, "code": code, "display_code": disp_ex, "seq_no": seq_no, "updated": True}, None

    if not cat_fields.get("assign_date", True):
        assign_date = ""
    if not cat_fields.get("l1_l2_l3", True):
        l1_name = l2_name = l3_name = ""
    remark = ""

    included = True
    lead_eq_issue = _compute_lead_eq_issue(cat_fields, issue_leaders, resp_specs + coop_specs)
    primary_resp = resp_specs[0]

    seq_no = (
        conn.execute(text("SELECT COALESCE(MAX(seq_no), 0) + 1 FROM sup_tasks")).scalar()
        or 1
    )
    code = generate_task_code(conn)
    created_now = _now_iso()
    v25_schema = ensure_v25_schema(conn)
    t_cols_new = v25_schema.get("sup_tasks") or set()
    init_stage = "active" if is_annual_direct else "pending_accept"
    init_status = (imp_rs or "推进中") if is_annual_direct else "待承接"
    extra_t_cols = ""
    extra_t_vals = ""
    extra_t_params: dict = {}
    if "item_seq" in t_cols_new:
        extra_t_cols += ", item_seq"
        extra_t_vals += ", :item_seq"
        extra_t_params["item_seq"] = item_seq_val
    if "final_score" in t_cols_new and payload.get("final_score"):
        extra_t_cols += ", final_score"
        extra_t_vals += ", :final_score"
        extra_t_params["final_score"] = str(payload.get("final_score") or "").strip()
    if "final_score_note" in t_cols_new and payload.get("final_score_note"):
        extra_t_cols += ", final_score_note"
        extra_t_vals += ", :final_score_note"
        extra_t_params["final_score_note"] = str(payload.get("final_score_note") or "").strip()

    task_id = conn.execute(
        text(
            "INSERT INTO sup_tasks ("
            " category_id, seq, seq_no, code, assign_date, title,"
            " l1_name, l2_name, l3_name, classify, extra,"
            " dept_id, dept_admin, dept_head, lead_leader,"
            " issue_leader, issue_leaders, lead_eq_issue, principal, executor,"
            " accept_criteria, feedback_freq, deadline, progress, status,"
            f" stage, included, remark, created_by, created_at{extra_t_cols}"
            ") VALUES ("
            " :cid, :seq, :seq_no, :code, :ad, :ti,"
            " :l1, :l2, :l3, :cls, :ex,"
            " :did, :da, :dh, :ll,"
            " :il, :ils, :lei, :prin, :exec,"
            " :ac, :fq, :dl, :prog, :st,"
            f" :stg, :inc, :rm, :cb, :now{extra_t_vals}"
            ") RETURNING id"
        ),
        {
            "cid": effective_cat["id"],
            "seq": int(seq_no),
            "seq_no": int(seq_no),
            "code": code,
            "ad": assign_date,
            "ti": title,
            "l1": l1_name,
            "l2": l2_name,
            "l3": l3_name,
            "cls": json.dumps([l1_name, l2_name, l3_name], ensure_ascii=False),
            "ex": json.dumps(extra, ensure_ascii=False),
            "did": primary_resp["dept_id"],
            "da": primary_resp["dept_admin"],
            "dh": primary_resp["dept_head"],
            "ll": primary_resp["lead_leaders"][0] if primary_resp["lead_leaders"] else None,
            "il": issue_leaders[0] if issue_leaders else None,
            "ils": json.dumps(issue_leaders, ensure_ascii=False),
            "lei": lead_eq_issue,
            "prin": None,
            "exec": str(primary_resp.get("executor") or "").strip() or None,
            "ac": primary_resp.get("standard") or top_accept_std or "",
            "fq": default_freq,
            "dl": deadline,
            "prog": raw_imp_note if is_annual_direct else "",
            "st": init_status,
            "stg": init_stage,
            "inc": included,
            "rm": remark,
            "cb": actor,
            "now": created_now,
            **extra_t_params,
        },
    ).scalar()

    for kind, spec_list in (("resp", resp_specs), ("coop", coop_specs)):
        for sp in spec_list:
            ex_clean = str(sp.get("executor") or "").strip() or None
            if kind == "coop":
                # v2.5.0：全量取消配合部门线上流转，仅作只读信息留存
                init_line_status = "readonly"
                br_dl = ""
                br_pn = ""
                br_pp = None
                br_rs = ""
                br_cd = None
            else:
                init_line_status = (
                    "active"
                    if is_annual_direct
                    else ("pending_plan" if ex_clean else "pending_assign")
                )
                br_dl = sp.get("deadline") or deadline or ""
                br_pn = raw_imp_note
                br_pp = imp_pct
                br_rs = imp_rs or "推进中"
                br_cd = (
                    (sp.get("completed_date") or None)
                    if sp.get("_has_completed_date")
                    else (raw_imp_cd or None)
                )
            ins_td_cols = [
                "task_id",
                "dept_id",
                "kind",
                "dept_admin",
                "supervisor_head",
                "dept_head",
                "lead_leader",
                "lead_leaders",
                "executor",
                "standard",
                "accept_criteria",
                "deadline",
                "freq",
                "feedback_freq",
                "progress_note",
                "progress_pct",
                "report_status",
                "status",
                "line_status",
            ]
            ins_td_params: dict = {
                "task_id": task_id,
                "dept_id": sp["dept_id"],
                "kind": kind,
                "dept_admin": sp["dept_admin"],
                "supervisor_head": str(sp.get("supervisor_head") or "").strip() or None,
                "dept_head": sp["dept_head"],
                "lead_leader": sp["lead_leaders"][0] if sp["lead_leaders"] else None,
                "lead_leaders": json.dumps(sp["lead_leaders"], ensure_ascii=False),
                "executor": ex_clean,
                "standard": sp["standard"],
                "accept_criteria": sp["standard"],
                "deadline": br_dl,
                "freq": sp["freq"],
                "feedback_freq": sp["freq"],
                "progress_note": br_pn,
                "progress_pct": br_pp,
                "report_status": br_rs,
                "status": "active",
                "line_status": init_line_status,
            }
            if "dept_heads" in td_cols:
                ins_td_cols.append("dept_heads")
                if kind == "resp":
                    ins_dhs = _clean_user_list(
                        sp.get("dept_heads") if "dept_heads" in sp else ([sp["dept_head"]] if sp.get("dept_head") else [])
                    )
                    ins_td_params["dept_heads"] = json.dumps(ins_dhs, ensure_ascii=False)
                else:
                    ins_td_params["dept_heads"] = "[]"
            if "completed_date" in td_cols:
                ins_td_cols.append("completed_date")
                ins_td_params["completed_date"] = br_cd
            if "milestones" in td_cols and kind == "resp" and sp.get("_has_milestones"):
                ins_td_cols.append("milestones")
                ins_td_params["milestones"] = json.dumps(sp.get("milestones") or [], ensure_ascii=False)
            conn.execute(
                text(
                    f"INSERT INTO sup_task_depts ({', '.join(ins_td_cols)})"
                    f" VALUES ({', '.join(':' + c for c in ins_td_cols)})"
                ),
                ins_td_params,
            )
    recompute_task_aggregates(conn, task_id)
    disp_new = format_display_code(
        {"id": task_id, "seq_no": int(seq_no), "assign_date": assign_date, "created_at": created_now}
    )
    return {"id": task_id, "code": code, "display_code": disp_new, "seq_no": int(seq_no), "updated": False}, None


async def sup_create_task(request: Request):
    """1.1 督办专责手工立项发布（进入 1.2 pending_accept 同构落实环节）。"""
    actor, err = _require_inspector(request)
    if err:
        return err
    body = await request.json()
    try:
        cat_id = int(body.get("category_id"))
    except (TypeError, ValueError):
        return JSONResponse({"error": "请选择有效的任务类别"}, status_code=400)

    org = _org_map()
    depts_by_id = {d["id"]: d for d in org["departments"]}
    with engine.begin() as conn:
        cat = get_category_row(conn, cat_id)
        if not cat or not cat["enabled"]:
            return JSONResponse({"error": "任务类别不存在或已停用"}, status_code=400)
        res, err_msg = create_or_update_task_record(
            conn,
            actor=actor,
            cat=cat,
            depts_by_id=depts_by_id,
            payload=body,
        )
        if err_msg:
            return JSONResponse({"error": err_msg}, status_code=400)
    return {
        "ok": True,
        "id": res["id"],
        "code": res["code"],
        "display_code": res["display_code"],
        "seq": res["seq_no"],
        "seq_no": res["seq_no"],
    }


# ==================== 1.2 主配同构落实与逐级后置合并审批 ====================


def _validate_in_scope_user(username: str | None, label: str) -> JSONResponse | None:
    if not username:
        return None
    directory = _users_directory()
    if directory is not None:
        if username not in directory or not directory[username]:
            return JSONResponse({"error": f"所选{label}账号不存在或已停用：{username}"}, status_code=400)
        if not _is_in_supervision_scope(username):
            return JSONResponse({"error": f"所选{label}不在当前督办接入组织范围内：{username}"}, status_code=400)
    return None


async def sup_branch_assign(task_id: int, dept_id: int, request: Request):
    """1.2 第 1 步 · 各主办/配合支线部门负责人或部门管理员指派具体执行人。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    executor = str(body.get("executor") or "").strip()
    if not executor:
        return JSONResponse({"error": "请指派具体执行人（任务处理人）"}, status_code=400)
    raw_dept_heads = body.get("dept_heads")
    parsed_dept_heads: list[str] = []
    if isinstance(raw_dept_heads, list):
        parsed_dept_heads = _clean_user_list(raw_dept_heads)
    single_dh = str(body.get("dept_head") or "").strip()
    if single_dh and single_dh not in parsed_dept_heads:
        parsed_dept_heads.insert(0, single_dh)
    for u_val, u_lbl in (
        [(executor, "具体执行人")] + [(h, "部门负责人") for h in parsed_dept_heads]
    ):
        u_err = _validate_in_scope_user(u_val, u_lbl)
        if u_err:
            return u_err

    dept_roles_me = _my_dept_roles(actor)
    is_insp = _is_inspector(actor)
    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        if task["stage"] not in ("pending_accept", "active"):
            return JSONResponse(
                {"error": "已归档任务不可改派执行人"},
                status_code=409,
            )
        line = conn.execute(
            text("SELECT * FROM sup_task_depts WHERE task_id = :t AND dept_id = :d"),
            {"t": task_id, "d": dept_id},
        ).mappings().first()
        if not line:
            return JSONResponse({"error": "部门办理支线不存在"}, status_code=404)
        is_coop = line["kind"] == "coop"
        if not is_coop:
            if task["stage"] == "pending_accept" and line["line_status"] not in (
                "pending_assign",
                "pending_plan",
                "rejected",
                "returned_inspector",
            ):
                return JSONResponse(
                    {"error": "本支线完成标准已在审核或已审毕，如需改派请待生效后操作或由督办专责维护"},
                    status_code=409,
                )
            if task["stage"] == "active" and line["line_status"] != "active":
                return JSONResponse(
                    {"error": "本部门支线已结项，无需再改派执行人"},
                    status_code=409,
                )
        else:
            if line["line_status"] == "archived":
                return JSONResponse({"error": "已归档配合支线不可改派执行人"}, status_code=409)
        allowed = (
            is_insp
            or actor in line_dept_heads(line, include_org_heads=True, conn=conn)
            or actor == line.get("dept_admin")
            or dept_id in dept_roles_me
        )
        if not allowed:
            return JSONResponse({"error": "仅本部门负责人、部门管理员或督办专责可指派人选"}, status_code=403)
        from app.auth_org import _get_dept_heads_in_tx

        eff_heads = list(parsed_dept_heads)
        if not eff_heads:
            eff_heads = line_dept_heads(line, include_org_heads=True, conn=conn)
        if not eff_heads:
            eff_heads = _get_dept_heads_in_tx(conn, dept_id)
        if not eff_heads and dept_id in _my_head_depts(actor, conn=conn):
            eff_heads = [actor]
        dept_head = eff_heads[0] if eff_heads else None
        td_cols_asg = {c["name"] for c in sa.inspect(conn).get_columns("sup_task_depts")}
        dh_json_sql = ", dept_heads = :dhs" if "dept_heads" in td_cols_asg else ""
        dh_json_params = {"dhs": json.dumps(eff_heads, ensure_ascii=False)} if "dept_heads" in td_cols_asg else {}
        cat = get_category_row(conn, task["category_id"])
        cat_fields = (cat or {}).get("config", {}).get("fields", {})

        if is_coop:
            next_status = "pending_ack"
            conn.execute(
                text(
                    "UPDATE sup_task_depts SET executor = :ex, supervisor_head = NULL,"
                    f" dept_head = :dh{dh_json_sql}, line_status = :ls, acked_at = NULL, acked_by = NULL"
                    " WHERE id = :id"
                ),
                {
                    "ex": executor,
                    "dh": dept_head,
                    "ls": next_status,
                    "id": line["id"],
                    **dh_json_params,
                },
            )
        else:
            next_status = "active" if task["stage"] == "active" else "pending_plan"
            conn.execute(
                text(
                    "UPDATE sup_task_depts SET executor = :ex, supervisor_head = NULL,"
                    f" dept_head = :dh{dh_json_sql}, line_status = :ls WHERE id = :id"
                ),
                {
                    "ex": executor,
                    "dh": dept_head,
                    "ls": next_status,
                    "id": line["id"],
                    **dh_json_params,
                },
            )
        if sa.inspect(conn).has_table("sup_branch_events"):
            conn.execute(
                text(
                    "UPDATE sup_branch_events SET resolved_at = :now"
                    " WHERE task_id = :t AND from_dept_id = :d AND action = 'return_inspector' AND resolved_at IS NULL"
                ),
                {"now": _now_iso(), "t": task_id, "d": dept_id},
            )
        if task["dept_id"] == dept_id:
            conn.execute(
                text("UPDATE sup_tasks SET executor = :ex, dept_head = COALESCE(:dh, dept_head) WHERE id = :t"),
                {"ex": executor, "dh": dept_head, "t": task_id},
            )
        all_lines = [dict(l) for l in _task_lines(conn, task_id)]
        lei = _compute_lead_eq_issue(
            cat_fields, _task_issue_leaders(cat_fields, task), all_lines
        )
        conn.execute(
            text("UPDATE sup_tasks SET lead_eq_issue = :lei WHERE id = :t"),
            {"lei": lei, "t": task_id},
        )
        recompute_task_aggregates(conn, task_id)
    return {"ok": True, "line_status": next_status}


def _ack_coop_in_tx(
    conn,
    task_id: int,
    dept_id: int,
    *,
    actor: str,
    now_iso: str,
    dept_roles_me: set[int],
    is_insp: bool,
) -> tuple[dict | None, JSONResponse | None]:
    """在事务内确认配合支线「已知晓」（供单条与批量待办处理共用）。"""
    task = conn.execute(
        text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
    ).mappings().first()
    if not task:
        return None, JSONResponse({"error": "任务不存在"}, status_code=404)
    if task["stage"] == "archived":
        return None, JSONResponse({"error": "已归档任务无需再次确认知晓"}, status_code=409)
    line = conn.execute(
        text("SELECT * FROM sup_task_depts WHERE task_id = :t AND dept_id = :d"),
        {"t": task_id, "d": dept_id},
    ).mappings().first()
    if not line:
        return None, JSONResponse({"error": "部门办理支线不存在"}, status_code=404)
    if line["kind"] != "coop":
        return None, JSONResponse({"error": "仅配合支线适用「已知晓」操作"}, status_code=400)
    allowed = (
        is_insp
        or line.get("executor") == actor
        or actor in (line.get("dept_head"), line.get("dept_admin"))
        or dept_id in dept_roles_me
    )
    if not allowed:
        return None, JSONResponse({"error": "仅本配合支线执行人、部门负责人或管理员可点击已知晓"}, status_code=403)
    if line.get("line_status") == "coop_acked":
        return {"ok": True, "already": True, "line_status": "coop_acked", "acked_at": str(line.get("acked_at") or now_iso), "acked_by": line.get("acked_by") or actor}, None
    conn.execute(
        text(
            "UPDATE sup_task_depts"
            " SET line_status = 'coop_acked', acked_at = :now, acked_by = :u"
            " WHERE id = :id"
        ),
        {"now": now_iso, "u": actor, "id": line["id"]},
    )
    return {"ok": True, "already": False, "line_status": "coop_acked", "acked_at": now_iso, "acked_by": actor}, None


async def sup_branch_coop_ack(task_id: int, dept_id: int, request: Request):
    """配合部门极简知晓：点击「已知晓」即刻标为 coop_acked，从待办移入只读工作台账，零阻塞主流程。"""
    actor, err = _require_browser(request)
    if err:
        return err
    dept_roles_me = _my_dept_roles(actor)
    is_insp = _is_inspector(actor)
    now_iso = _now_iso()
    with engine.begin() as conn:
        res, ack_err = _ack_coop_in_tx(
            conn,
            task_id,
            dept_id,
            actor=actor,
            now_iso=now_iso,
            dept_roles_me=dept_roles_me,
            is_insp=is_insp,
        )
        if ack_err:
            return ack_err
    return {
        "ok": True,
        "line_status": res["line_status"],
        "acked_at": res["acked_at"],
        "acked_by": res["acked_by"],
    }


async def sup_branch_coop_note(task_id: int, dept_id: int, request: Request):
    """P0-2 配合支线免审协同进展随手记：免审批 0 步骤写入，若尚处 pending_ack 则自动推进为 active，直通本部门周月报。"""
    actor, err = _require_browser(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        return JSONResponse({"error": "请求体须为 JSON 对象"}, status_code=400)

    coop_note = str(
        body.get("coop_note") if "coop_note" in body else (body.get("note") or "")
    ).strip()
    ack_if_pending = bool(body.get("ack_if_pending", True))

    dept_roles_me = _my_dept_roles(actor)
    is_global = bool(_is_inspector(actor))
    now_iso = _now_iso()
    with engine.begin() as conn:
        td_cols_cn = _ensure_v32_ledger_cols(conn)
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        if task["stage"] == "archived":
            return JSONResponse({"error": "已归档任务不可编辑配合协同记录"}, status_code=409)
        line = conn.execute(
            text("SELECT * FROM sup_task_depts WHERE task_id = :t AND dept_id = :d"),
            {"t": task_id, "d": dept_id},
        ).mappings().first()
        if not line:
            return JSONResponse({"error": "部门办理支线不存在"}, status_code=404)
        if line["kind"] != "coop":
            return JSONResponse({"error": "仅配合支线支持免审协同随手记"}, status_code=400)
        allowed = (
            is_global
            or line.get("executor") == actor
            or actor in (line.get("dept_head"), line.get("dept_admin"))
            or dept_id in dept_roles_me
        )
        if not allowed:
            return JSONResponse(
                {"error": "仅本配合支线执行人、部门负责人、部门管理员或督办专责可保存协同随手记"},
                status_code=403,
            )

        cur_ls = str(line.get("line_status") or "pending_ack")
        do_ack = bool(ack_if_pending and cur_ls == "pending_ack")
        new_ls = "active" if do_ack else cur_ls
        ack_extra_sql = ""
        if "acked_at" in td_cols_cn:
            ack_extra_sql += (
                ", acked_at = CASE WHEN :do_ack = 1 THEN COALESCE(acked_at, :now) ELSE acked_at END"
            )
        if "acked_by" in td_cols_cn:
            ack_extra_sql += (
                ", acked_by = CASE WHEN :do_ack = 1 THEN COALESCE(acked_by, :u) ELSE acked_by END"
            )
        conn.execute(
            text(
                "UPDATE sup_task_depts SET"
                " coop_note = :cn,"
                " coop_note_by = :u,"
                " coop_note_at = :now,"
                " progress_note = :cn,"
                f" line_status = :ls{ack_extra_sql}"
                " WHERE id = :id"
            ),
            {
                "cn": coop_note,
                "u": actor,
                "now": now_iso,
                "ls": new_ls,
                "do_ack": 1 if do_ack else 0,
                "id": line["id"],
            },
        )
        _ensure_branch_events_table(conn)
        conn.execute(
            text(
                "INSERT INTO sup_branch_events"
                " (task_id, from_dept_id, to_dept_id, branch_kind, action, actor, comment, resolved_at, created_at)"
                " VALUES (:t, :fd, NULL, 'coop', 'coop_note', :u, :cm, :now, :now)"
            ),
            {
                "t": task_id,
                "fd": dept_id,
                "u": actor,
                "cm": coop_note[:300] if coop_note else "更新配合协同记录",
                "now": now_iso,
            },
        )
    return {
        "ok": True,
        "task_id": task_id,
        "dept_id": dept_id,
        "coop_note": coop_note,
        "coop_note_by": actor,
        "coop_note_at": now_iso,
        "line_status": new_ls,
    }


async def sup_dept_batch_reassign(dept_id: int, request: Request):
    """P1-4 部门内执行人批量移交 / AB 角代办：无缝转移本部门未归档支线执行人，保留标准与在途填报单不作废。"""
    actor, err = _require_browser(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        return JSONResponse({"error": "请求体须为 JSON 对象"}, status_code=400)

    from_user = str(body.get("from_user") or "").strip()
    to_user = str(body.get("to_user") or "").strip()
    reason = str(body.get("reason") or body.get("comment") or "").strip()
    if not from_user or not to_user:
        return JSONResponse({"error": "请选择原执行人与接收执行人"}, status_code=400)
    if from_user == to_user:
        return JSONResponse({"error": "接收执行人不能与原执行人相同"}, status_code=400)

    wanted_tids: set[int] = set()
    raw_tids = body.get("task_ids")
    if raw_tids is not None:
        if not isinstance(raw_tids, list):
            return JSONResponse({"error": "task_ids 须为任务 ID 数组"}, status_code=400)
        for raw_tid in raw_tids:
            try:
                tid_int = int(raw_tid)
            except (TypeError, ValueError):
                return JSONResponse({"error": "task_ids 包含非法任务 ID"}, status_code=400)
            if tid_int > 0:
                wanted_tids.add(tid_int)

    dept_roles_me = _my_dept_roles(actor)
    is_global = bool(_is_inspector(actor))
    if not (is_global or dept_id in dept_roles_me):
        return JSONResponse(
            {"error": "仅本部门负责人、部门管理员、督办专责或督办管理员可执行批量移交"},
            status_code=403,
        )

    directory = _users_directory()
    known_internal = set(_load_sup_members_map().keys())
    with engine.connect() as conn_chk:
        if sa.inspect(conn_chk).has_table("user_departments"):
            known_internal.update(
                r.username
                for r in conn_chk.execute(text("SELECT username FROM user_departments")).all()
                if r.username
            )
        if sa.inspect(conn_chk).has_table("dept_roles"):
            known_internal.update(
                r.username
                for r in conn_chk.execute(text("SELECT username FROM dept_roles")).all()
                if r.username
            )
    if directory is not None:
        if to_user in directory and not directory[to_user]:
            return JSONResponse({"error": f"所选接收执行人账号已停用：{to_user}"}, status_code=400)
        if to_user not in directory and to_user not in known_internal:
            return JSONResponse({"error": f"所选接收执行人账号不存在：{to_user}"}, status_code=400)
        if to_user in directory and not _is_in_supervision_scope(to_user) and to_user not in known_internal:
            return JSONResponse({"error": f"所选接收执行人不在督办接入范围内：{to_user}"}, status_code=400)

    now_iso = _now_iso()
    moved_tids: list[int] = []
    with engine.begin() as conn:
        dept_row = conn.execute(
            text("SELECT id, name FROM departments WHERE id = :d"),
            {"d": dept_id},
        ).mappings().first()
        if not dept_row:
            return JSONResponse({"error": "部门不存在"}, status_code=404)

        rows = conn.execute(
            text(
                "SELECT d.id, d.task_id, d.kind, d.line_status,"
                " t.stage, t.dept_id AS main_dept_id, t.executor AS main_executor"
                " FROM sup_task_depts d"
                " JOIN sup_tasks t ON t.id = d.task_id"
                " WHERE d.dept_id = :did AND d.executor = :fu"
                " AND t.stage != 'archived' AND d.line_status != 'archived'"
                " ORDER BY d.task_id ASC, d.id ASC"
            ),
            {"did": dept_id, "fu": from_user},
        ).mappings().all()

        if wanted_tids:
            rows = [r for r in rows if int(r["task_id"]) in wanted_tids]

        _ensure_branch_events_table(conn)
        has_rep_tbl = sa.inspect(conn).has_table("sup_reports")
        cm_base = f"批量移交执行人：{from_user} → {to_user}" + (f"（{reason}）" if reason else "")
        for br in rows:
            tid = int(br["task_id"])
            conn.execute(
                text("UPDATE sup_task_depts SET executor = :tu WHERE id = :lid"),
                {"tu": to_user, "lid": br["id"]},
            )
            if br["main_dept_id"] == dept_id and br["main_executor"] == from_user:
                conn.execute(
                    text("UPDATE sup_tasks SET executor = :tu WHERE id = :tid"),
                    {"tu": to_user, "tid": tid},
                )
            if has_rep_tbl:
                conn.execute(
                    text(
                        "UPDATE sup_reports SET submitted_by = :tu"
                        " WHERE task_id = :tid AND dept_id = :did"
                        " AND status = 'open' AND submitted_by = :fu"
                    ),
                    {"tu": to_user, "tid": tid, "did": dept_id, "fu": from_user},
                )
            conn.execute(
                text(
                    "INSERT INTO sup_branch_events"
                    " (task_id, from_dept_id, to_dept_id, branch_kind, action, actor, comment, resolved_at, created_at)"
                    " VALUES (:t, :fd, :td, :bk, 'batch_reassign', :u, :cm, :now, :now)"
                ),
                {
                    "t": tid,
                    "fd": dept_id,
                    "td": dept_id,
                    "bk": br["kind"],
                    "u": actor,
                    "cm": cm_base[:300],
                    "now": now_iso,
                },
            )
            if tid not in moved_tids:
                moved_tids.append(tid)

    return {
        "ok": True,
        "dept_id": dept_id,
        "from_user": from_user,
        "to_user": to_user,
        "reassigned_count": len(moved_tids),
        "task_ids": moved_tids,
    }


async def sup_branch_return_inspector(task_id: int, dept_id: int, request: Request):
    """1.2 派单错派处理① · 部门负责人/管理员将非本部门职责支线退回督办专责核实重派。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    reason = str(body.get("reason") or body.get("comment") or "").strip()
    if not reason:
        return JSONResponse({"error": "请填写退回督办专责的原因说明"}, status_code=400)

    dept_roles_me = _my_dept_roles(actor)
    is_insp = _is_inspector(actor)
    inspectors_set = set(_inspectors())
    now_iso = _now_iso()
    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        line = conn.execute(
            text("SELECT * FROM sup_task_depts WHERE task_id = :t AND dept_id = :d"),
            {"t": task_id, "d": dept_id},
        ).mappings().first()
        if not line:
            return JSONResponse({"error": "部门办理支线不存在"}, status_code=404)
        if line["kind"] == "coop":
            if task["stage"] == "archived" or line["line_status"] not in ("pending_assign", "pending_ack"):
                return JSONResponse({"error": "配合支线当前状态不支持退回"}, status_code=409)
        else:
            if task["stage"] != "pending_accept":
                return JSONResponse({"error": "当前任务不在落实承接阶段，无法退回派单"}, status_code=409)
            if line["line_status"] not in ("pending_assign", "pending_plan", "rejected"):
                return JSONResponse({"error": "本支线已在审核或已审毕，无法直接退回"}, status_code=409)
        allowed = (
            is_insp
            or actor in (line.get("dept_head"), line.get("dept_admin"))
            or dept_id in dept_roles_me
        )
        if not allowed:
            return JSONResponse({"error": "仅本部门负责人、部门管理员或督办专责可退回派单"}, status_code=403)

        conn.execute(
            text(
                "UPDATE sup_task_depts SET line_status = 'returned_inspector', executor = NULL"
                " WHERE id = :id"
            ),
            {"id": line["id"]},
        )
        if task["dept_id"] == dept_id:
            conn.execute(
                text("UPDATE sup_tasks SET executor = NULL WHERE id = :t"),
                {"t": task_id},
            )
        _ensure_branch_events_table(conn)
        conn.execute(
            text(
                "INSERT INTO sup_branch_events"
                " (task_id, from_dept_id, to_dept_id, branch_kind, action, actor, comment, resolved_at, created_at)"
                " VALUES (:t, :fd, NULL, :bk, 'return_inspector', :u, :cm, NULL, :now)"
            ),
            {
                "t": task_id,
                "fd": dept_id,
                "bk": line["kind"],
                "u": actor,
                "cm": reason,
                "now": now_iso,
            },
        )
        _emit_return_notices(
            conn,
            task_id=task_id,
            dept_ids=[dept_id],
            ref_stage="return_inspector",
            ref_id=line["id"],
            actor=actor,
            comment=reason,
            exclude_users=inspectors_set,
            inspectors_set=inspectors_set,
            now_iso=now_iso,
        )
        recompute_task_aggregates(conn, task_id)
    return {"ok": True, "line_status": "returned_inspector"}


async def sup_branch_transfer_dept(task_id: int, dept_id: int, request: Request):
    """1.2 派单错派处理② · 部门负责人/管理员明确归口后一键转发至目标部门并同步留痕通知督办专责。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    try:
        target_dept_id = int(body.get("target_dept_id"))
    except (TypeError, ValueError):
        return JSONResponse({"error": "请选择要转发的目标部门"}, status_code=400)
    if target_dept_id == dept_id:
        return JSONResponse({"error": "目标部门不能与当前部门相同"}, status_code=400)
    comment = str(body.get("comment") or body.get("reason") or "").strip()

    org = _org_map()
    depts_by_id = {d["id"]: d for d in org["departments"] if d.get("enabled", True)}
    target_dept = depts_by_id.get(target_dept_id)
    if not target_dept:
        return JSONResponse({"error": "目标部门不存在或已停用"}, status_code=400)

    dept_roles_me = _my_dept_roles(actor)
    is_insp = _is_inspector(actor)
    now_iso = _now_iso()
    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        line = conn.execute(
            text("SELECT * FROM sup_task_depts WHERE task_id = :t AND dept_id = :d"),
            {"t": task_id, "d": dept_id},
        ).mappings().first()
        if not line:
            return JSONResponse({"error": "部门办理支线不存在"}, status_code=404)
        if line["kind"] == "coop":
            if task["stage"] == "archived" or line["line_status"] not in ("pending_assign", "pending_ack", "returned_inspector"):
                return JSONResponse({"error": "配合支线当前状态不支持转发其他部门"}, status_code=409)
        else:
            if task["stage"] != "pending_accept":
                return JSONResponse({"error": "当前任务不在落实承接阶段，无法转发部门"}, status_code=409)
            if line["line_status"] not in ("pending_assign", "pending_plan", "rejected", "returned_inspector"):
                return JSONResponse({"error": "本支线已在审核或已审毕，无法转发其他部门"}, status_code=409)
        allowed = (
            is_insp
            or actor in (line.get("dept_head"), line.get("dept_admin"))
            or actor in line_dept_heads(line, include_org_heads=True, conn=conn)
            or dept_id in dept_roles_me
        )
        if not allowed:
            return JSONResponse({"error": "仅本部门负责人、部门管理员或督办专责可转发派单"}, status_code=403)

        cat = get_category_row(conn, task["category_id"])
        cat_fields = (cat or {}).get("config", {}).get("fields", {})
        t_roles = target_dept.get("roles") or {}
        t_admin = t_roles.get("admin") or None
        t_heads = _clean_user_list(
            t_roles.get("heads") or ([t_roles.get("head")] if t_roles.get("head") else [])
        )
        t_head = t_heads[0] if t_heads else None
        t_lls = (
            []
            if line["kind"] == "coop"
            else (
                [t_roles["leader"]]
                if (t_roles.get("leader") and cat_fields.get("lead_leader", True))
                else (line_leaders(line) if cat_fields.get("lead_leader", True) else [])
            )
        )

        existing_target = conn.execute(
            text("SELECT * FROM sup_task_depts WHERE task_id = :t AND dept_id = :d"),
            {"t": task_id, "d": target_dept_id},
        ).mappings().first()
        if existing_target:
            if line["kind"] == "resp" and existing_target["kind"] != "resp":
                conn.execute(
                    text("UPDATE sup_task_depts SET kind = 'resp' WHERE id = :id"),
                    {"id": existing_target["id"]},
                )
            conn.execute(
                text("DELETE FROM sup_task_depts WHERE id = :id"),
                {"id": line["id"]},
            )
        else:
            td_cols_tr = _ensure_v32_ledger_cols(conn)
            dhs_sql = ", dept_heads = :dhs" if "dept_heads" in td_cols_tr else ""
            tr_params = {
                "td": target_dept_id,
                "da": t_admin,
                "dh": t_head,
                "ll": t_lls[0] if t_lls else None,
                "lls": json.dumps(t_lls, ensure_ascii=False),
                "id": line["id"],
            }
            if "dept_heads" in td_cols_tr:
                tr_params["dhs"] = json.dumps(t_heads, ensure_ascii=False)
            conn.execute(
                text(
                    "UPDATE sup_task_depts SET"
                    " dept_id = :td, dept_admin = :da, supervisor_head = NULL,"
                    f" dept_head = :dh{dhs_sql}, lead_leader = :ll, lead_leaders = :lls,"
                    " executor = NULL, standard = '', accept_criteria = '',"
                    " acked_at = NULL, acked_by = NULL,"
                    " line_status = 'pending_assign'"
                    " WHERE id = :id"
                ),
                tr_params,
            )

        _ensure_branch_events_table(conn)
        conn.execute(
            text(
                "UPDATE sup_branch_events SET resolved_at = :now"
                " WHERE task_id = :t AND from_dept_id = :fd AND action = 'return_inspector' AND resolved_at IS NULL"
            ),
            {"now": now_iso, "t": task_id, "fd": dept_id},
        )
        conn.execute(
            text(
                "INSERT INTO sup_branch_events"
                " (task_id, from_dept_id, to_dept_id, branch_kind, action, actor, comment, resolved_at, created_at)"
                " VALUES (:t, :fd, :td, :bk, 'transfer_dept', :u, :cm, :now, :now)"
            ),
            {
                "t": task_id,
                "fd": dept_id,
                "td": target_dept_id,
                "bk": line["kind"],
                "u": actor,
                "cm": comment,
                "now": now_iso,
            },
        )

        updated_lines = [dict(l) for l in _task_lines(conn, task_id)]
        if updated_lines:
            p0 = next((l for l in updated_lines if l["kind"] == "resp"), updated_lines[0])
            p0_lls = line_leaders(p0) if cat_fields.get("lead_leader", True) else []
            lei = _compute_lead_eq_issue(
                cat_fields, _task_issue_leaders(cat_fields, task), updated_lines
            )
            conn.execute(
                text(
                    "UPDATE sup_tasks SET dept_id = :did, dept_admin = :da, dept_head = :dh,"
                    " lead_leader = :ll, executor = :ex, lead_eq_issue = :lei WHERE id = :t"
                ),
                {
                    "did": p0["dept_id"],
                    "da": p0["dept_admin"],
                    "dh": p0["dept_head"],
                    "ll": p0_lls[0] if p0_lls else None,
                    "ex": p0.get("executor") or None,
                    "lei": lei,
                    "t": task_id,
                },
            )
        recompute_task_aggregates(conn, task_id)
        _advance_accept_convergence(conn, task_id)
    return {
        "ok": True,
        "target_dept_id": target_dept_id,
        "target_dept_name": target_dept["name"],
    }


def _sync_plan_similar_links(
    conn,
    task,
    actor: str,
    similar_codes,
    *,
    inspectors_set: set[str],
    dept_roles_actor: dict,
    is_ldr_actor: bool = False,
    actor_mem_depts: set[int] | None = None,
    replace_existing: bool = False,
) -> None:
    if not isinstance(similar_codes, list):
        return
    if not similar_codes and not replace_existing:
        return
    eff_mem_depts = actor_mem_depts or set()
    _ensure_task_links_relation_col(conn)
    wanted_rows: dict[tuple[str, str], tuple[str, str, str]] = {}
    for oc in similar_codes:
        if isinstance(oc, dict):
            oc_str = str(oc.get("code") or oc.get("other_code") or "").strip()
        else:
            oc_str = str(oc or "").strip()
        if not oc_str:
            continue
        other_t = _find_task_by_code_or_display(conn, oc_str)
        if other_t and other_t["code"] != task["code"]:
            o_lines = _task_lines(conn, other_t["id"])
            if _task_visible(
                other_t,
                actor,
                inspectors_set,
                dept_roles_actor,
                {ol["dept_id"] for ol in o_lines},
                _task_people(other_t, o_lines),
                member_depts=eff_mem_depts,
                is_leader_user=is_ldr_actor,
            ):
                ca, cb = sorted((task["code"], other_t["code"]))
                wanted_rows[(ca, cb)] = (ca, cb, "related")

    all_cur_rows = conn.execute(
        text("SELECT code_a, code_b, reason, created_by FROM sup_task_links WHERE code_a = :c OR code_b = :c"),
        {"c": task["code"]},
    ).mappings().all()
    existing_by_pair: dict[tuple[str, str], dict] = {}
    for er in all_cur_rows:
        kp = tuple(sorted((er["code_a"], er["code_b"])))
        existing_by_pair[kp] = dict(er)

    if replace_existing:
        for kp, er in existing_by_pair.items():
            if kp not in wanted_rows and er.get("reason") == "落实环节关联" and er.get("created_by") == actor:
                conn.execute(
                    text("DELETE FROM sup_task_links WHERE code_a = :a AND code_b = :b"),
                    {"a": er["code_a"], "b": er["code_b"]},
                )
    for kp, (ca, cb, rel_db) in wanted_rows.items():
        cur_er = existing_by_pair.get(kp)
        if cur_er:
            # 该对任务已存在关联：保留原有 reason 与 created_by，不篡改他人手工关联归属
            continue
        conn.execute(
            text(
                "DELETE FROM sup_task_links"
                " WHERE (code_a = :a AND code_b = :b) OR (code_a = :b AND code_b = :a)"
            ),
            {"a": ca, "b": cb},
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_links (code_a, code_b, relation_type, reason, created_by)"
                " VALUES (:a, :b, :rt, '落实环节关联', :u)"
            ),
            {"a": ca, "b": cb, "rt": rel_db, "u": actor},
        )


async def sup_branch_plan(task_id: int, dept_id: int, request: Request):
    """1.2 第 2 步 · 具体执行人确认完成标准（支持 draft=true 暂存草稿，或正式提交触发第 3 步顺延审批）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    is_draft = bool(body.get("draft", False))
    standard = str(body.get("standard") if "standard" in body else body.get("accept_criteria") or "").strip()
    deadline = str(body.get("deadline") or "").strip()
    freq = str(body.get("freq") or body.get("feedback_freq") or "").strip()
    has_similar_key = "similar_codes" in body
    similar_codes = body.get("similar_codes") or []

    # 周月会任务首次下达合并「指派执行人 + 确定完成标准 + 首次工作进展」
    inline_executor = str(body.get("executor") or "").strip()
    inline_dept_heads = _clean_user_list(body.get("dept_heads")) if isinstance(body.get("dept_heads"), list) else []
    if str(body.get("dept_head") or "").strip() and str(body.get("dept_head") or "").strip() not in inline_dept_heads:
        inline_dept_heads.insert(0, str(body.get("dept_head") or "").strip())
    has_first_report_payload = any(
        k in body for k in ("progress_note", "report_status", "progress_pct", "has_first_report")
    )
    first_report_status = str(body.get("report_status") or "").strip() or "推进中"
    first_progress_note = str(body.get("progress_note") or "").strip()
    first_delay_note = str(body.get("delay_note") or "").strip()
    first_offline = bool(body.get("offline_reported", False))
    first_attachments = body.get("attachments") if isinstance(body.get("attachments"), list) else []
    first_progress_pct: float | None = None
    raw_fpct = body.get("progress_pct")
    if raw_fpct is not None and str(raw_fpct).strip() != "":
        try:
            first_progress_pct = max(0.0, min(100.0, float(raw_fpct)))
        except (TypeError, ValueError):
            return JSONResponse({"error": "形象进度须为 0–100 的数字"}, status_code=400)
    if not is_draft and has_first_report_payload and first_report_status == "延期" and not first_delay_note:
        return JSONResponse({"error": "状态选为「延期」时必须填写延期情况说明"}, status_code=400)
    if not is_draft and has_first_report_payload:
        from app.reports import validate_status_pct_pair

        first_progress_pct, sp_err = validate_status_pct_pair(first_report_status, first_progress_pct)
        if sp_err is not None:
            return sp_err
    if inline_executor:
        u_err_ex = _validate_in_scope_user(inline_executor, "具体执行人")
        if u_err_ex:
            return u_err_ex
    for h_u in inline_dept_heads:
        u_err_dh = _validate_in_scope_user(h_u, "部门负责人")
        if u_err_dh:
            return u_err_dh

    has_milestones_key = "milestones" in body and body.get("milestones") is not None
    plan_milestones: list[dict] = []
    if has_milestones_key:
        plan_milestones, ms_err = normalize_milestones(body.get("milestones"))
        if ms_err:
            return JSONResponse({"error": ms_err}, status_code=400)

    if is_draft:
        if deadline and not _safe_date(deadline):
            return JSONResponse({"error": "请填写合法的完成时限（YYYY-MM-DD）"}, status_code=400)
        if freq and freq not in VALID_FREQS:
            return JSONResponse({"error": "反馈频率须为 按周(weekly) / 按月(monthly) / 按季(quarterly)"}, status_code=400)
    else:
        if not deadline or not _safe_date(deadline):
            return JSONResponse({"error": "请填写合法的完成时限（YYYY-MM-DD）"}, status_code=400)
        if freq not in VALID_FREQS:
            return JSONResponse({"error": "反馈频率须为 按周(weekly) / 按月(monthly) / 按季(quarterly)"}, status_code=400)

    is_insp = _is_inspector(actor)
    need_link_sync = bool(has_similar_key or (isinstance(similar_codes, list) and similar_codes))
    inspectors_set = _inspectors() if need_link_sync else ({actor} if is_insp else set())
    dept_roles_actor = set() if (is_insp and not need_link_sync) else set(_my_dept_roles(actor))
    is_ldr_actor = _has_leader_role(actor) if need_link_sync else False
    actor_mem_depts = (
        set()
        if (not need_link_sync or is_insp or is_ldr_actor)
        else _user_member_depts(actor)
    )
    with engine.begin() as conn:
        td_cols_plan = _ensure_v32_ledger_cols(conn)
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        if task["stage"] != "pending_accept":
            return JSONResponse({"error": "当前任务不在落实立项环节"}, status_code=409)
        line = conn.execute(
            text("SELECT * FROM sup_task_depts WHERE task_id = :t AND dept_id = :d"),
            {"t": task_id, "d": dept_id},
        ).mappings().first()
        if not line:
            return JSONResponse({"error": "部门办理支线不存在"}, status_code=404)
        if line["kind"] == "coop":
            return JSONResponse({"error": "配合部门无需确认完成标准，仅需点击「已知晓」"}, status_code=400)
        can_proxy_plan = (
            actor in line_dept_heads(line, include_org_heads=True, conn=conn)
            or actor == line.get("dept_admin")
            or dept_id in dept_roles_actor
        )
        # 部门负责人代办允许在 pending_assign 状态直接传入 executor 一步完成「指派 + 标准 + 首次进展」
        if line["line_status"] == "pending_assign" and inline_executor and (can_proxy_plan or is_insp):
            from app.auth_org import _get_dept_heads_in_tx

            eff_dhs = inline_dept_heads or line_dept_heads(line, include_org_heads=True, conn=conn) or _get_dept_heads_in_tx(conn, dept_id)
            if not eff_dhs and dept_id in _my_head_depts(actor, conn=conn):
                eff_dhs = [actor]
            eff_dh0 = eff_dhs[0] if eff_dhs else line.get("dept_head")
            dh_sql = ", dept_heads = :dhs" if "dept_heads" in td_cols_plan else ""
            dh_p = {"dhs": json.dumps(eff_dhs, ensure_ascii=False)} if "dept_heads" in td_cols_plan else {}
            conn.execute(
                text(
                    f"UPDATE sup_task_depts SET executor = :ex, dept_head = :dh{dh_sql},"
                    " line_status = 'pending_plan' WHERE id = :id"
                ),
                {"ex": inline_executor, "dh": eff_dh0, "id": line["id"], **dh_p},
            )
            if task["dept_id"] == dept_id:
                conn.execute(
                    text("UPDATE sup_tasks SET executor = :ex, dept_head = COALESCE(:dh, dept_head) WHERE id = :t"),
                    {"ex": inline_executor, "dh": eff_dh0, "t": task_id},
                )
            line = dict(
                conn.execute(
                    text("SELECT * FROM sup_task_depts WHERE id = :id"), {"id": line["id"]}
                ).mappings().first()
            )
        if line["line_status"] in ("pending_assign", "returned_inspector") or not line.get("executor"):
            return JSONResponse({"error": "请先由部门负责人指派具体执行人后再确认完成标准"}, status_code=409)
        if line["executor"] != actor and not can_proxy_plan and not is_insp:
            return JSONResponse({"error": "仅本支线具体执行人、部门管理员或部门负责人可保存或提交完成标准"}, status_code=403)
        if line["line_status"] not in ("pending_plan", "rejected"):
            return JSONResponse({"error": "本支线完成标准已提交审核，请勿重复提交"}, status_code=409)

        cat = get_category_row(conn, task["category_id"])
        cat_fields = (cat or {}).get("config", {}).get("fields", {})
        if not cat_fields.get("standard", True):
            standard = ""

        if not has_milestones_key and standard and "milestones" in td_cols_plan:
            auto_plan_ms = extract_substandard_milestones(
                standard,
                deadline=deadline or str(line.get("deadline") or task.get("deadline") or ""),
                existing=parse_milestones_col(line.get("milestones")),
            )
            ms_plan_sql = ", milestones = :ms_json"
            ms_plan_params = {"ms_json": json.dumps(auto_plan_ms, ensure_ascii=False)}
        else:
            ms_plan_sql = (
                ", milestones = :ms_json"
                if (has_milestones_key and "milestones" in td_cols_plan)
                else ""
            )
            ms_plan_params = (
                {"ms_json": json.dumps(plan_milestones, ensure_ascii=False)}
                if ms_plan_sql
                else {}
            )

        first_prog_sql = ""
        first_prog_params: dict = {}
        if has_first_report_payload:
            first_prog_sql += ", progress_note = :fpn, report_status = :frs"
            first_prog_params["fpn"] = first_progress_note
            first_prog_params["frs"] = first_report_status
            if first_progress_pct is not None:
                first_prog_sql += ", progress_pct = :fpp"
                first_prog_params["fpp"] = first_progress_pct
            elif first_report_status != "已完成" and float(line.get("progress_pct") or 0.0) >= 100.0:
                first_prog_sql += ", progress_pct = :fpp"
                first_prog_params["fpp"] = 0.0

        if is_draft:
            eff_dl = deadline if "deadline" in body else (line["deadline"] or "")
            eff_fq = freq if freq in VALID_FREQS else (line["freq"] if line.get("freq") in VALID_FREQS else "weekly")
            conn.execute(
                text(
                    "UPDATE sup_task_depts SET"
                    " standard = :std, accept_criteria = :std, deadline = :dl,"
                    f" freq = :fq, feedback_freq = :fq{ms_plan_sql}{first_prog_sql}"
                    " WHERE id = :id"
                ),
                {
                    "std": standard,
                    "dl": eff_dl,
                    "fq": eff_fq,
                    "id": line["id"],
                    **ms_plan_params,
                    **first_prog_params,
                },
            )
            if has_first_report_payload and (
                first_progress_note
                or first_progress_pct is not None
                or first_delay_note
                or first_offline
                or first_attachments
            ):
                from app.ledger_sync import ensure_v25_schema

                ensure_v25_schema(conn)
                rep_cols_dr = {c["name"] for c in sa.inspect(conn).get_columns("sup_reports")}
                p_start_dr, p_end_dr = period_bounds_for_date(eff_fq, today_cn())
                now_dr_iso = _now_iso()
                eff_dr_pct = (
                    int(round(first_progress_pct))
                    if first_progress_pct is not None
                    else (100 if first_report_status == "已完成" else 0)
                )
                existing_dr = (
                    conn.execute(
                        text(
                            "SELECT id FROM sup_reports"
                            " WHERE task_id = :t AND dept_id = :d AND is_first_report = TRUE"
                            " AND status IN ('open', 'flow') ORDER BY id DESC LIMIT 1"
                        ),
                        {"t": task_id, "d": dept_id},
                    ).scalar()
                    if "is_first_report" in rep_cols_dr
                    else None
                )
                if existing_dr is not None:
                    upd_dr_cols = [
                        "period_kind = :pk",
                        "period_start = :ps",
                        "period_end = :pe",
                        "report_status = :rs",
                        "progress_note = :pn",
                        "progress_pct = :pp",
                        "delay_note = :dn",
                    ]
                    upd_dr_p: dict = {
                        "pk": eff_fq,
                        "ps": p_start_dr,
                        "pe": p_end_dr,
                        "rs": first_report_status,
                        "pn": first_progress_note,
                        "pp": eff_dr_pct,
                        "dn": first_delay_note,
                        "id": int(existing_dr),
                    }
                    if "offline_reported" in rep_cols_dr:
                        upd_dr_cols.append("offline_reported = :off")
                        upd_dr_p["off"] = bool(first_offline)
                    conn.execute(
                        text(f"UPDATE sup_reports SET {', '.join(upd_dr_cols)} WHERE id = :id"),
                        upd_dr_p,
                    )
                    draft_rep_id = int(existing_dr)
                else:
                    ins_dr_cols = [
                        "task_id",
                        "dept_id",
                        "period_kind",
                        "period_start",
                        "period_end",
                        "status",
                        "report_status",
                        "progress_note",
                        "progress_pct",
                        "delay_note",
                    ]
                    ins_dr_p: dict = {
                        "task_id": task_id,
                        "dept_id": dept_id,
                        "period_kind": eff_fq,
                        "period_start": p_start_dr,
                        "period_end": p_end_dr,
                        "status": "open",
                        "report_status": first_report_status,
                        "progress_note": first_progress_note,
                        "progress_pct": eff_dr_pct,
                        "delay_note": first_delay_note,
                    }
                    if "is_first_report" in rep_cols_dr:
                        ins_dr_cols.append("is_first_report")
                        ins_dr_p["is_first_report"] = True
                    if "offline_reported" in rep_cols_dr:
                        ins_dr_cols.append("offline_reported")
                        ins_dr_p["offline_reported"] = bool(first_offline)
                    if "late" in rep_cols_dr:
                        ins_dr_cols.append("late")
                        ins_dr_p["late"] = False
                    if "created_at" in rep_cols_dr:
                        ins_dr_cols.append("created_at")
                        ins_dr_p["created_at"] = now_dr_iso
                    ins_dr_cols = [c for c in ins_dr_cols if c in rep_cols_dr]
                    draft_rep_id = int(
                        conn.execute(
                            text(
                                f"INSERT INTO sup_reports ({', '.join(ins_dr_cols)})"
                                f" VALUES ({', '.join(':' + c for c in ins_dr_cols)}) RETURNING id"
                            ),
                            {k: ins_dr_p[k] for k in ins_dr_cols},
                        ).scalar()
                    )
                if first_attachments:
                    _save_attachments(
                        conn,
                        task_id=task_id,
                        task_code=task["code"],
                        entity_type="report",
                        entity_id=draft_rep_id,
                        attachments=first_attachments,
                        uploaded_by=actor,
                    )
            if has_similar_key:
                _sync_plan_similar_links(
                    conn,
                    task,
                    actor,
                    similar_codes,
                    inspectors_set=inspectors_set,
                    dept_roles_actor=dept_roles_actor,
                    is_ldr_actor=is_ldr_actor,
                    actor_mem_depts=actor_mem_depts,
                    replace_existing=True,
                )
            if task["dept_id"] == dept_id:
                conn.execute(
                    text(
                        "UPDATE sup_tasks SET accept_criteria = :std, feedback_freq = :fq"
                        " WHERE id = :t"
                    ),
                    {"std": standard, "fq": eff_fq, "t": task_id},
                )
            recompute_task_aggregates(conn, task_id, sync_deadline=bool(eff_dl))
            return {
                "ok": True,
                "draft": True,
                "line_status": line["line_status"],
                "task_stage": task["stage"],
            }

        if cat_fields.get("standard", True) and not standard:
            return JSONResponse({"error": "请填写量化可核验的「完成标准」"}, status_code=400)

        eff_line = dict(line)
        if cat_fields.get("dept_head", True) and not line_dept_heads(eff_line, include_org_heads=False):
            from app.auth_org import _get_dept_heads_in_tx

            auto_dhs = _get_dept_heads_in_tx(conn, dept_id)
            if auto_dhs:
                eff_line["dept_head"] = auto_dhs[0]
                eff_line["dept_heads"] = json.dumps(auto_dhs, ensure_ascii=False)
                dh_extra_sql = ", dept_heads = :dhs" if "dept_heads" in td_cols_plan else ""
                dh_extra_p = {"dhs": eff_line["dept_heads"]} if "dept_heads" in td_cols_plan else {}
                conn.execute(
                    text(f"UPDATE sup_task_depts SET dept_head = :dh{dh_extra_sql} WHERE id = :id"),
                    {"dh": auto_dhs[0], "id": line["id"], **dh_extra_p},
                )
                if task["dept_id"] == dept_id:
                    conn.execute(
                        text("UPDATE sup_tasks SET dept_head = COALESCE(dept_head, :dh) WHERE id = :t"),
                        {"dh": auto_dhs[0], "t": task_id},
                    )

        now_plan_iso = _now_iso()
        claimed = conn.execute(
            text(
                "UPDATE sup_task_depts SET"
                " standard = :std, accept_criteria = :std, deadline = :dl,"
                " freq = :fq, feedback_freq = :fq, line_status = 'pending_accept',"
                f" plan_submitted_at = :now{ms_plan_sql}{first_prog_sql}"
                " WHERE id = :id AND line_status IN ('pending_plan', 'rejected')"
            ),
            {
                "std": standard,
                "dl": deadline,
                "fq": freq,
                "now": now_plan_iso,
                "id": line["id"],
                **ms_plan_params,
                **first_prog_params,
            },
        )
        if claimed.rowcount != 1:
            return JSONResponse({"error": "本支线完成标准已提交审核，请勿重复提交"}, status_code=409)

        # 若合并提交了首次工作进展：幂等写入/更新 sup_reports(is_first_report=TRUE, status='flow') 及佐证附件
        if has_first_report_payload and (first_progress_note or first_progress_pct is not None):
            from app.ledger_sync import ensure_v25_schema

            ensure_v25_schema(conn)
            rep_cols_fr = {c["name"] for c in sa.inspect(conn).get_columns("sup_reports")}
            p_start_fr, p_end_fr = period_bounds_for_date(freq, today_cn())
            eff_fpct = (
                int(round(first_progress_pct))
                if first_progress_pct is not None
                else (100 if first_report_status == "已完成" else 0)
            )
            existing_fr = (
                conn.execute(
                    text(
                        "SELECT id FROM sup_reports"
                        " WHERE task_id = :t AND dept_id = :d AND is_first_report = TRUE"
                        " AND status IN ('open', 'flow') ORDER BY id DESC LIMIT 1"
                    ),
                    {"t": task_id, "d": dept_id},
                ).scalar()
                if "is_first_report" in rep_cols_fr
                else None
            )
            if existing_fr is not None:
                upd_fr_cols = [
                    "period_kind = :pk",
                    "period_start = :ps",
                    "period_end = :pe",
                    "report_status = :rs",
                    "progress_note = :pn",
                    "progress_pct = :pp",
                    "delay_note = :dn",
                    "status = 'flow'",
                    "submitted_by = :u",
                    "submitted_at = :now",
                ]
                upd_fr_p: dict = {
                    "pk": freq,
                    "ps": p_start_fr,
                    "pe": p_end_fr,
                    "rs": first_report_status,
                    "pn": first_progress_note,
                    "pp": eff_fpct,
                    "dn": first_delay_note,
                    "u": actor,
                    "now": now_plan_iso,
                    "id": int(existing_fr),
                }
                if "offline_reported" in rep_cols_fr:
                    upd_fr_cols.append("offline_reported = :off")
                    upd_fr_p["off"] = bool(first_offline)
                conn.execute(
                    text(f"UPDATE sup_reports SET {', '.join(upd_fr_cols)} WHERE id = :id"),
                    upd_fr_p,
                )
                first_rep_id = int(existing_fr)
            else:
                ins_fr_cols = [
                    "task_id",
                    "dept_id",
                    "period_kind",
                    "period_start",
                    "period_end",
                    "status",
                    "report_status",
                    "progress_note",
                    "progress_pct",
                    "delay_note",
                    "submitted_by",
                    "submitted_at",
                ]
                ins_fr_p: dict = {
                    "task_id": task_id,
                    "dept_id": dept_id,
                    "period_kind": freq,
                    "period_start": p_start_fr,
                    "period_end": p_end_fr,
                    "status": "flow",
                    "report_status": first_report_status,
                    "progress_note": first_progress_note,
                    "progress_pct": eff_fpct,
                    "delay_note": first_delay_note,
                    "submitted_by": actor,
                    "submitted_at": now_plan_iso,
                }
                if "is_first_report" in rep_cols_fr:
                    ins_fr_cols.append("is_first_report")
                    ins_fr_p["is_first_report"] = True
                if "offline_reported" in rep_cols_fr:
                    ins_fr_cols.append("offline_reported")
                    ins_fr_p["offline_reported"] = bool(first_offline)
                if "late" in rep_cols_fr:
                    ins_fr_cols.append("late")
                    ins_fr_p["late"] = False
                if "created_at" in rep_cols_fr:
                    ins_fr_cols.append("created_at")
                    ins_fr_p["created_at"] = now_plan_iso
                ins_fr_cols = [c for c in ins_fr_cols if c in rep_cols_fr]
                first_rep_id = int(
                    conn.execute(
                        text(
                            f"INSERT INTO sup_reports ({', '.join(ins_fr_cols)})"
                            f" VALUES ({', '.join(':' + c for c in ins_fr_cols)}) RETURNING id"
                        ),
                        {k: ins_fr_p[k] for k in ins_fr_cols},
                    ).scalar()
                )
            if first_attachments:
                _save_attachments(
                    conn,
                    task_id=task_id,
                    task_code=task["code"],
                    entity_type="report",
                    entity_id=first_rep_id,
                    attachments=first_attachments,
                    uploaded_by=actor,
                )

        _sync_plan_similar_links(
            conn,
            task,
            actor,
            similar_codes,
            inspectors_set=inspectors_set,
            dept_roles_actor=dept_roles_actor,
            is_ldr_actor=is_ldr_actor,
            actor_mem_depts=actor_mem_depts,
            replace_existing=has_similar_key,
        )

        # 生成本支线第 3 步审批链（同人后置合并：若审批人亦在全单汇总把关/终审序列中，留至汇总阶段签一次）
        all_lines = _task_lines(conn, task_id)
        summary_pairs = _accept_summary_pairs(cat_fields, task, all_lines)
        raw_pairs = _branch_role_pairs(cat_fields, eff_line, conn=conn)

        step_defs = build_deduped_steps(
            raw_pairs,
            later_users={u for _, u in summary_pairs},
            later_label="全单汇总把关/终审",
        )
        next_round = (
            conn.execute(
                text(
                    "SELECT COALESCE(MAX(round), 0) + 1 FROM sup_steps"
                    " WHERE task_id = :t AND stage = 'accept' AND dept_id = :d"
                ),
                {"t": task_id, "d": dept_id},
            ).scalar()
            or 1
        )
        actionable = insert_step_rows(
            conn,
            task_id=task_id,
            stage="accept",
            round_no=int(next_round),
            step_defs=step_defs,
            dept_id=dept_id,
            step_group="branch",
        )
        new_line_status = "pending_accept" if actionable > 0 else "branch_approved"
        if new_line_status != "pending_accept":
            conn.execute(
                text("UPDATE sup_task_depts SET line_status = :ls WHERE id = :id"),
                {"ls": new_line_status, "id": line["id"]},
            )
        if task["dept_id"] == dept_id:
            conn.execute(
                text(
                    "UPDATE sup_tasks SET accept_criteria = :std, feedback_freq = :fq"
                    " WHERE id = :t"
                ),
                {"std": standard, "fq": freq, "t": task_id},
            )
        recompute_task_aggregates(conn, task_id, sync_deadline=True)
        _advance_accept_convergence(conn, task_id)
        final_stage = conn.execute(
            text("SELECT stage FROM sup_tasks WHERE id = :t"), {"t": task_id}
        ).scalar()
    return {"ok": True, "line_status": new_line_status, "task_stage": final_stage}


async def sup_branch_milestones_ai(task_id: int, dept_id: int, request: Request):
    """P1-2 长周期重点任务阶段里程碑 AI 拆解（严格 Fail-Loud，禁止传 max_tokens / reasoning_effort）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}

    dept_roles_me = _my_dept_roles(actor)
    member_depts = _user_member_depts(actor)
    is_global = bool(_is_inspector(actor))
    with engine.connect() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        line = conn.execute(
            text("SELECT * FROM sup_task_depts WHERE task_id = :t AND dept_id = :d"),
            {"t": task_id, "d": dept_id},
        ).mappings().first()
        if not line:
            return JSONResponse({"error": "部门办理支线不存在"}, status_code=404)
        if line["kind"] == "coop":
            return JSONResponse({"error": "配合支线无需拆解阶段里程碑节点"}, status_code=400)
        allowed = (
            is_global
            or line.get("executor") == actor
            or actor in (line.get("dept_head"), line.get("dept_admin"))
            or dept_id in dept_roles_me
            or (not line.get("executor") and dept_id in member_depts)
        )
        if not allowed:
            return JSONResponse(
                {"error": "仅本支线执行人、部门负责人、部门管理员或督办专责可生成阶段里程碑"},
                status_code=403,
            )

    eff_title = str(body.get("title") or task["title"] or "").strip()
    eff_std = str(
        body.get("standard")
        if "standard" in body
        else (line.get("standard") or task.get("accept_criteria") or "")
    ).strip()
    eff_dl = str(
        body.get("deadline")
        if "deadline" in body
        else (line.get("deadline") or task.get("deadline") or "")
    ).strip()
    ref_today = today_cn().isoformat()
    org_title = get_org_name()

    prompt_ctx = {
        "reference_today": ref_today,
        "task_title": eff_title,
        "completion_standard": eff_std,
        "final_deadline": eff_dl,
    }
    sys_prompt = (
        f"你是{org_title}重点工作督办阶段里程碑拆解助手。"
        "请严格依据给定的任务内容（task_title）、完成标准（completion_standard）、当前日期（reference_today）与最终完成时限（final_deadline），"
        "将任务拆解为 2 至 5 个先后有序、可核验的阶段里程碑节点（每个节点的 due_date 须为 YYYY-MM-DD 格式，且不晚于 final_deadline）。"
        '严格只返回合法 JSON 对象：{"milestones":[{"id":"m1","title":"阶段节点可核验目标","due_date":"YYYY-MM-DD","done":false}]}。'
    )
    try:
        parsed = await asyncio.to_thread(
            call_gateway_json,
            sys_prompt,
            json.dumps(prompt_ctx, ensure_ascii=False),
            expect_type=dict,
        )
    except LLMServiceError as exc:
        return JSONResponse(
            {"error": exc.message, "retryable": True}, status_code=exc.status_code
        )

    raw_ms = parsed.get("milestones") if isinstance(parsed, dict) else parsed
    cleaned, ms_err = normalize_milestones(raw_ms)
    if ms_err or not cleaned:
        return JSONResponse(
            {
                "error": ms_err or "大模型未返回有效的阶段里程碑节点，请点击「重试」。",
                "retryable": True,
            },
            status_code=422,
        )
    return {"ok": True, "milestones": cleaned[:5]}


# ==================== 相似任务候选检索与绑定（以固定 code 双向关联） ====================


def _has_global_task_view(username: str) -> bool:
    return bool(username in _inspectors())


def _allowed_link_depts(username: str) -> set[int]:
    depts = set(_my_dept_roles(username))
    if not _has_leader_role(username):
        depts |= set(_user_member_depts(username))
    try:
        depts |= set(_my_supervisor_depts(username))
    except Exception as exc:
        if "no such table" not in str(exc).lower():
            raise
    # 兼容成员归口简称/全称切换：若用户已被指派为某主办支线的执行人/负责人/管理员，亦允许在该支线部门内检索关联任务
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT DISTINCT dept_id FROM sup_task_depts"
                    " WHERE kind = 'resp'"
                    " AND (executor = :u OR dept_head = :u OR dept_admin = :u)"
                ),
                {"u": username},
            ).all()
            for r in rows:
                if r.dept_id is not None:
                    depts.add(int(r.dept_id))
    except Exception as exc:
        if "no such table" not in str(exc).lower():
            raise
    return depts


def sup_link_candidates(task_id: int, request: Request):
    """「更多」相似任务检索列表：严格仅返回当前用户所属/所辖部门或全盘权限范围内的任务（严禁越权传他部门 dept_id）。"""
    name, err = _require_user(request)
    if err:
        return err
    kw = (request.query_params.get("q") or "").strip().lower()
    dept_id_q = (request.query_params.get("dept_id") or "").strip()
    allowed_depts = _allowed_link_depts(name)
    is_global = _has_global_task_view(name)

    if dept_id_q:
        if not dept_id_q.isdigit():
            return JSONResponse({"error": "dept_id 参数格式非法"}, status_code=400)
        req_did = int(dept_id_q)
        if not is_global and req_did not in allowed_depts:
            return JSONResponse({"error": "无权检索其他部门任务"}, status_code=403)
        target_depts = {req_did}
    else:
        if not is_global and not allowed_depts:
            return {"items": []}
        target_depts = allowed_depts

    with engine.connect() as conn:
        cur = conn.execute(
            text("SELECT id, code FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not cur:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        sd_cand = (
            " AND COALESCE(t.soft_deleted, FALSE) = FALSE"
            if "soft_deleted" in {c["name"] for c in sa.inspect(conn).get_columns("sup_tasks")}
            else ""
        )
        rows = conn.execute(
            text(
                "SELECT t.*, c.name AS category_name"
                " FROM sup_tasks t"
                " JOIN sup_categories c ON c.id = t.category_id"
                f" WHERE t.id != :tid{sd_cand} ORDER BY t.id DESC LIMIT 200"
            ),
            {"tid": task_id},
        ).mappings().all()
        line_depts: dict[int, set[int]] = {}
        line_details: dict[int, list[dict]] = {}
        for lr in conn.execute(
            text("SELECT task_id, dept_id, kind, progress_note FROM sup_task_depts ORDER BY id")
        ).mappings().all():
            line_depts.setdefault(lr["task_id"], set()).add(lr["dept_id"])
            line_details.setdefault(lr["task_id"], []).append(dict(lr))

    out = []
    for r in rows:
        dset = line_depts.get(r["id"], set())
        if target_depts and not (dset & target_depts):
            if not (is_global and not dept_id_q):
                continue
        elif not is_global and not target_depts:
            continue
        disp_code = format_display_code(r)
        if kw:
            hay = (
                f"{disp_code} {r['code']} {r['title']} {r.get('l1_name') or ''}"
                f" {r.get('l2_name') or ''} {r.get('l3_name') or ''} {r['category_name']}"
            ).lower()
            if kw not in hay:
                continue
        all_brs = line_details.get(r["id"], [])
        matched_brs = [b for b in all_brs if b["dept_id"] in target_depts] if target_depts else all_brs
        if not matched_brs:
            matched_brs = all_brs
        branch_kind = "resp" if any(b.get("kind") == "resp" for b in matched_brs) else "coop"
        latest_note = next(
            (str(b.get("progress_note") or "").strip() for b in matched_brs if str(b.get("progress_note") or "").strip()),
            str(r.get("progress") or "").strip(),
        )
        out.append(
            {
                "id": r["id"],
                "code": r["code"],
                "display_code": disp_code,
                "title": r["title"],
                "category_name": r["category_name"],
                "l1_name": r.get("l1_name") or "",
                "l2_name": r.get("l2_name") or "",
                "deadline": r.get("deadline") or "",
                "status": r.get("status") or "推进中",
                "stage": r["stage"],
                "branch_kind": branch_kind,
                "latest_note": latest_note,
            }
        )
    return {"items": out}


async def sup_similar_recommend(task_id: int, request: Request):
    """1.2 相似任务 AI 智能初选推荐（严格限制本人可见部门范围，零全库回退，Fail-Loud）。"""
    name, err = _require_browser(request)
    if err:
        return err
    dept_id_q = (request.query_params.get("dept_id") or "").strip()
    allowed_depts = _allowed_link_depts(name)
    is_global = _has_global_task_view(name)

    if dept_id_q:
        if not dept_id_q.isdigit():
            return JSONResponse({"error": "dept_id 参数格式非法"}, status_code=400)
        req_did = int(dept_id_q)
        if not is_global and req_did not in allowed_depts:
            return JSONResponse({"error": "无权检索其他部门相似任务"}, status_code=403)
        filter_depts = {req_did}
    else:
        if not is_global and not allowed_depts:
            return {"items": []}
        filter_depts = allowed_depts

    with engine.connect() as conn:
        task = conn.execute(
            text("SELECT id, code, title, l1_name, l2_name FROM sup_tasks WHERE id = :i"),
            {"i": task_id},
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        rows = conn.execute(
            text(
                "SELECT t.*, c.name AS category_name"
                " FROM sup_tasks t JOIN sup_categories c ON c.id = t.category_id"
                " WHERE t.id != :tid AND t.stage != 'archived'"
                " ORDER BY t.id DESC LIMIT 80"
            ),
            {"tid": task_id},
        ).mappings().all()
        line_depts: dict[int, set[int]] = {}
        for lr in conn.execute(text("SELECT task_id, dept_id FROM sup_task_depts")).all():
            line_depts.setdefault(lr.task_id, set()).add(lr.dept_id)

    cands = [
        {
            "id": r["id"],
            "code": r["code"],
            "display_code": format_display_code(r),
            "title": r["title"],
            "deadline": r.get("deadline") or "",
            "category_name": r["category_name"],
        }
        for r in rows
        if (is_global and not dept_id_q) or (line_depts.get(r["id"], set()) & filter_depts)
    ]
    if not cands:
        return {"items": []}

    try:
        hits = await asyncio.to_thread(llm_similar_tasks, task["title"], cands)
    except LLMServiceError as exc:
        return JSONResponse(
            {"error": exc.message, "retryable": True}, status_code=exc.status_code
        )
    disp_by_code = {c["code"]: c["display_code"] for c in cands}
    enriched_hits = [
        {
            **h,
            "display_code": h.get("display_code") or disp_by_code.get(h.get("code") or "", ""),
        }
        if isinstance(h, dict)
        else h
        for h in (hits or [])
    ]
    return {"items": enriched_hits}


def _can_manage_links(
    conn,
    task_id: int,
    username: str,
    *,
    is_privileged: bool = False,
    member_depts: set[int] | None = None,
) -> bool:
    if is_privileged:
        return True
    lines = _task_lines(conn, task_id)
    eff_depts = member_depts or set()
    # v2.5.2：会办/配合部门仅只读展示，严禁通过关联写接口修改任务关系
    return any(
        l["kind"] == "resp" and (l["executor"] == username or l["dept_id"] in eff_depts)
        for l in lines
    )


def _link_manage_depts(actor: str, is_priv: bool) -> set[int]:
    """返回可维护关联任务的部门集合：纯公司领导排除名义归属部门，仅保留其显式兼任的部门管理角色。"""
    if is_priv:
        return set()
    actor_mem_depts = set() if _has_leader_role(actor) else set(_user_member_depts(actor))
    return actor_mem_depts | set(_my_dept_roles(actor))


async def sup_link_create(task_id: int, request: Request):
    """绑定相似关联任务（校验当前用户对双方任务均具备可见权限，支持传 display_code 或 code，按唯一固定 code 双向去重绑定）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    other_code = str(body.get("other_code") or body.get("peer_code") or "").strip()
    other_id = body.get("other_id")

    inspectors_set = _inspectors()
    dept_roles_actor = set(_my_dept_roles(actor))
    is_priv_actor = bool(actor in inspectors_set)
    is_ldr_actor = _has_leader_role(actor)
    actor_mem_depts = set() if (is_priv_actor or is_ldr_actor) else set(_user_member_depts(actor))
    manage_depts = _link_manage_depts(actor, is_priv_actor)

    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        if not _can_manage_links(
            conn, task_id, actor, is_privileged=is_priv_actor, member_depts=manage_depts
        ):
            return JSONResponse({"error": "仅任务执行人或督办专责可维护相似关联"}, status_code=403)

        if other_code:
            other_row = _find_task_by_code_or_display(conn, other_code)
        elif isinstance(other_id, int) and other_id > 0:
            other_row = conn.execute(
                text("SELECT * FROM sup_tasks WHERE id = :i"),
                {"i": other_id},
            ).mappings().first()
        else:
            return JSONResponse({"error": "请提供关联任务编号"}, status_code=400)

        if not other_row:
            return JSONResponse({"error": "未找到目标任务编号"}, status_code=404)
        if other_row["code"] == task["code"]:
            return JSONResponse({"error": "不能关联任务自身"}, status_code=400)

        other_lines = _task_lines(conn, other_row["id"])
        if not _task_visible(
            other_row,
            actor,
            inspectors_set,
            dept_roles_actor,
            {ol["dept_id"] for ol in other_lines},
            _task_people(other_row, other_lines),
            member_depts=actor_mem_depts,
            is_leader_user=is_ldr_actor,
        ):
            return JSONResponse({"error": "无权关联不可见的其他部门任务"}, status_code=403)

        _ensure_task_links_relation_col(conn)
        ca, cb = sorted((task["code"], other_row["code"]))
        conn.execute(
            text(
                "DELETE FROM sup_task_links"
                " WHERE (code_a = :a AND code_b = :b) OR (code_a = :b AND code_b = :a)"
            ),
            {"a": ca, "b": cb},
        )
        conn.execute(
            text(
                "INSERT INTO sup_task_links (code_a, code_b, relation_type, reason, created_by)"
                " VALUES (:a, :b, 'related', :r, :u)"
            ),
            {
                "a": ca,
                "b": cb,
                "r": str(body.get("reason") or "手工关联").strip(),
                "u": actor,
            },
        )
    return {
        "ok": True,
        "linked_code": other_row["code"],
        "linked_display_code": format_display_code(other_row),
        "relation": "related",
        "relation_label": "关联",
    }


async def sup_link_delete(task_id: int, other_ref: str, request: Request):
    """解除相似关联任务（支持传入对方 task_id、display_code 或固定任务编号 code，自动双向清理）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    is_priv_actor = bool(_is_inspector(actor))
    manage_depts = _link_manage_depts(actor, is_priv_actor)
    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT id, code FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        if not _can_manage_links(
            conn, task_id, actor, is_privileged=is_priv_actor, member_depts=manage_depts
        ):
            return JSONResponse({"error": "仅任务执行人或督办专责可解除关联"}, status_code=403)
        ref = str(other_ref or "").strip()
        if ref.isdigit():
            other_code = conn.execute(
                text("SELECT code FROM sup_tasks WHERE id = :i"), {"i": int(ref)}
            ).scalar()
        else:
            hit = _find_task_by_code_or_display(conn, ref)
            other_code = hit["code"] if hit else ref
        if not other_code:
            return JSONResponse({"error": "目标任务不存在"}, status_code=404)
        conn.execute(
            text(
                "DELETE FROM sup_task_links"
                " WHERE (code_a = :a AND code_b = :b) OR (code_a = :b AND code_b = :a)"
            ),
            {"a": task["code"], "b": other_code},
        )
    return {"ok": True}


# ==================== 督办专责免审批全字段与节点人员直改 ====================


def _rebuild_unapproved_chain_steps(
    conn,
    task_row,
    cat_fields: dict,
    all_lines: list[dict],
    issue_leaders: list[str],
) -> None:
    """当督办专责修改支线审核人员或多人并排牵头领导 / 下达领导时，按最新同层并行会签与同人后置合并规则
    重建在途审批链中尚未人工签批（active / pending / merged）的节点，完整保留已签批（approved）历史。
    """
    task_id = task_row["id"]
    step_rows = conn.execute(
        text("SELECT * FROM sup_steps WHERE task_id = :t ORDER BY step_no, id"),
        {"t": task_id},
    ).mappings().all()
    if not step_rows:
        return

    chains: dict[tuple, list[dict]] = {}
    for sr in step_rows:
        key = (sr["stage"], sr["step_group"], sr["dept_id"], sr["report_id"], sr["round"])
        chains.setdefault(key, []).append(dict(sr))

    line_by_dept = {l["dept_id"]: l for l in all_lines}
    role_rank = {"supervisor_head": 1, "dept_head": 2, "lead_leader": 3, "issue_leader": 4, "principal": 5}

    for (stage, step_group, dept_id, report_id, round_no), c_rows in chains.items():
        if not any(r["status"] in ("active", "pending") for r in c_rows):
            continue

        later_u: set[str] = set()
        if stage == "accept" and step_group == "branch":
            ln = line_by_dept.get(dept_id)
            if not ln:
                continue
            full_pairs = _branch_role_pairs(cat_fields, ln, conn=conn)
            later_u = {u for _, u in _accept_summary_pairs(cat_fields, task_row, all_lines)}
        elif stage == "accept" and step_group == "summary":
            full_pairs = _accept_summary_pairs(cat_fields, task_row, all_lines)
        elif stage == "report":
            ln = line_by_dept.get(dept_id)
            if not ln:
                continue
            full_pairs = _branch_role_pairs(cat_fields, ln, conn=conn)
            if report_id:
                rep_st = conn.execute(
                    text("SELECT report_status FROM sup_reports WHERE id = :i"),
                    {"i": report_id},
                ).scalar()
                if should_escalate_report_to_issue_leader(cat_fields, task_row, ln, str(rep_st or "")):
                    full_pairs = full_pairs + [("issue_leader", u) for u in issue_leaders]
                if rep_st == "已完成":
                    comp_pairs = _highest_completion_approvers(cat_fields, task_row, all_lines)
                    comp_roles = {ro for ro, _ in comp_pairs}
                    comp_users = {u for _, u in comp_pairs}
                    all_other_done = all(
                        ol["line_status"] in ("line_completed", "archived")
                        for ol in all_lines
                        if ol["id"] != ln["id"]
                    )
                    if comp_roles != {"dept_head"} or all_other_done:
                        later_u = comp_users
        elif stage == "completion":
            full_pairs = _highest_completion_approvers(cat_fields, task_row, all_lines)
        elif stage == "change":
            ln = line_by_dept.get(dept_id)
            if not ln:
                continue
            full_pairs = _branch_role_pairs(cat_fields, ln, conn=conn) + [("issue_leader", u) for u in issue_leaders]
        elif stage == "assess":
            lead_all: list[str] = []
            if cat_fields.get("lead_leader", True):
                for l in all_lines:
                    for u in line_leaders(l):
                        if u not in lead_all:
                            lead_all.append(u)
            full_pairs = [("lead_leader", u) for u in lead_all] + [("issue_leader", u) for u in issue_leaders]
        else:
            continue

        approved_rows = [r for r in c_rows if r["status"] == "approved"]
        approved_pairs = {(r["role"], r["approver"]) for r in approved_rows}
        has_approved_dept_head = any(r["role"] == "dept_head" for r in approved_rows)
        max_approved_rank = max((role_rank.get(r["role"], 0) for r in approved_rows), default=0)

        remaining_pairs = [
            (ro, ap)
            for ro, ap in full_pairs
            if (ro, ap) not in approved_pairs
            and role_rank.get(ro, 0) >= max_approved_rank
            and not (has_approved_dept_head and ro == "dept_head")
        ]

        unapproved_ids = [
            int(r["id"])
            for r in c_rows
            if r["status"] in ("active", "pending")
            or (r["status"] == "merged" and not (has_approved_dept_head and r["role"] == "dept_head"))
        ]
        if unapproved_ids:
            conn.execute(
                text("DELETE FROM sup_steps WHERE id IN :ids").bindparams(
                    bindparam("ids", expanding=True)
                ),
                {"ids": unapproved_ids},
            )

        rem_defs = build_deduped_steps(
            remaining_pairs,
            later_users=later_u,
            later_label="任务下达领导" if later_u else "上级汇总节点",
        )
        base_no = max((int(r["step_no"] or 0) for r in approved_rows), default=0)
        for idx, sd in enumerate(rem_defs, start=1):
            sd["step_no"] = base_no + idx

        actionable = insert_step_rows(
            conn,
            task_id=task_id,
            stage=stage,
            round_no=round_no,
            step_defs=rem_defs,
            report_id=report_id,
            dept_id=dept_id,
            step_group=step_group,
        )
        if actionable == 0:
            if stage == "accept" and step_group == "branch" and dept_id:
                conn.execute(
                    text(
                        "UPDATE sup_task_depts SET line_status = 'branch_approved'"
                        " WHERE task_id = :t AND dept_id = :d AND line_status = 'pending_accept'"
                    ),
                    {"t": task_id, "d": dept_id},
                )
            elif stage == "accept" and step_group == "summary":
                _activate_task(conn, task_id)
            elif stage == "report" and report_id:
                _finish_report_approval(conn, report_id)
            elif stage == "completion":
                _finish_completion_scoring(conn, task_id, "合格", {})
            elif stage == "change" and report_id:
                _apply_approved_change(conn, report_id)
            elif stage == "assess" and report_id:
                conn.execute(
                    text("UPDATE sup_assessments SET status = 'archived', decided_at = :now WHERE id = :i"),
                    {"now": _now_iso(), "i": report_id},
                )


def _sync_task_branches_on_edit(
    conn,
    task,
    resp_specs: list[dict],
    coop_specs: list[dict],
    task_deadline: str,
    *,
    preserve_roles_when_omitted: bool = False,
) -> None:
    """专责修改责任/配合部门或节点人员时同步更新支线表及在途待批步骤负责人，绝不断链。"""
    existing_lines = {l["dept_id"]: dict(l) for l in _task_lines(conn, task["id"])}
    desired: list[tuple[str, dict]] = (
        [("resp", s) for s in resp_specs] + [("coop", s) for s in coop_specs]
    )
    desired_ids = {s["dept_id"] for _, s in desired}

    has_events_tbl = sa.inspect(conn).has_table("sup_branch_events")
    # 移除已被取消勾选的支线（作废未交 open 填报与未审步骤，保留历史已交记录）
    for old_did in set(existing_lines.keys()) - desired_ids:
        _void_open_reports(conn, task["id"], old_did)
        conn.execute(
            text(
                "UPDATE sup_steps SET status = 'voided'"
                " WHERE task_id = :t AND dept_id = :d AND status IN ('active', 'pending')"
            ),
            {"t": task["id"], "d": old_did},
        )
        if has_events_tbl:
            conn.execute(
                text(
                    "UPDATE sup_branch_events SET resolved_at = :now"
                    " WHERE task_id = :t AND from_dept_id = :d AND resolved_at IS NULL"
                ),
                {"now": _now_iso(), "t": task["id"], "d": old_did},
            )
        conn.execute(
            text("DELETE FROM sup_task_depts WHERE task_id = :t AND dept_id = :d"),
            {"t": task["id"], "d": old_did},
        )

    for kind, sp in desired:
        did = sp["dept_id"]
        if did in existing_lines:
            cur = existing_lines[did]
            eff_lls = line_leaders(cur) if preserve_roles_when_omitted else sp["lead_leaders"]
            lls_json = json.dumps(eff_lls, ensure_ascii=False)
            ll_first = eff_lls[0] if eff_lls else None
            eff_da = cur["dept_admin"] if preserve_roles_when_omitted else sp.get("dept_admin")
            dh_explicit = bool(not preserve_roles_when_omitted and sp.get("_has_dept_heads"))
            if dh_explicit:
                eff_dhs = _clean_user_list(
                    sp.get("dept_heads") if "dept_heads" in sp else ([sp["dept_head"]] if sp.get("dept_head") else [])
                )
                eff_dh = eff_dhs[0] if eff_dhs else None
            else:
                eff_dhs = line_dept_heads(cur, include_org_heads=False)
                eff_dh = cur["dept_head"] if preserve_roles_when_omitted else sp.get("dept_head")
            raw_ex = None if preserve_roles_when_omitted else sp.get("executor")
            if raw_ex is None:
                new_exec = cur["executor"]
            elif raw_ex == "":
                new_exec = None
            else:
                new_exec = raw_ex
            if kind == "coop":
                # v2.5.0：配合支线仅保留只读信息，不触发指派/知晓流转
                new_ls = "archived" if task["stage"] == "archived" else "readonly"
                td_cols_coop = _ensure_v32_ledger_cols(conn)
                coop_dhs_sql = ", dept_heads = '[]'" if "dept_heads" in td_cols_coop else ""
                conn.execute(
                    text(
                        "UPDATE sup_task_depts SET"
                        " kind = 'coop',"
                        " dept_admin = COALESCE(:da, dept_admin),"
                        " supervisor_head = NULL,"
                        f" dept_head = COALESCE(:dh, dept_head){coop_dhs_sql},"
                        " lead_leader = NULL,"
                        " lead_leaders = '[]',"
                        " executor = :ex,"
                        " standard = '', accept_criteria = '',"
                        " deadline = '',"
                        " line_status = :ls"
                        " WHERE id = :id"
                    ),
                    {
                        "da": eff_da,
                        "dh": eff_dh,
                        "ex": new_exec,
                        "ls": new_ls,
                        "id": cur["id"],
                    },
                )
            else:
                new_ls = cur["line_status"]
                if new_ls == "returned_inspector" and not preserve_roles_when_omitted:
                    new_ls = "pending_plan" if new_exec else "pending_assign"
                    if has_events_tbl:
                        conn.execute(
                            text(
                                "UPDATE sup_branch_events SET resolved_at = :now"
                                " WHERE task_id = :t AND from_dept_id = :d AND resolved_at IS NULL"
                            ),
                            {"now": _now_iso(), "t": task["id"], "d": did},
                        )
                elif new_ls == "pending_assign" and new_exec:
                    new_ls = "pending_plan"
                elif new_ls in ("pending_plan", "rejected") and not new_exec:
                    new_ls = "pending_assign"
                raw_sh = None if preserve_roles_when_omitted else sp.get("supervisor_head")
                sh_clear = 1 if raw_sh == "" else 0
                sh_val = raw_sh if raw_sh else None
                td_cols_edit = _ensure_v32_ledger_cols(conn)
                cd_sql = ""
                cd_params: dict = {}
                if "dept_heads" in td_cols_edit and dh_explicit:
                    cd_sql += ", dept_heads = :dhs"
                    cd_params["dhs"] = json.dumps(eff_dhs, ensure_ascii=False)
                if "completed_date" in td_cols_edit and sp.get("_has_completed_date"):
                    cd_sql += ", completed_date = :comp_d"
                    cd_params["comp_d"] = sp.get("completed_date") or None
                if "milestones" in td_cols_edit and sp.get("_has_milestones"):
                    cd_sql += ", milestones = :ms_json"
                    cd_params["ms_json"] = json.dumps(sp.get("milestones") or [], ensure_ascii=False)
                dh_sql = "dept_head = :dh" if dh_explicit else "dept_head = COALESCE(:dh, dept_head)"
                std_exp = 1 if (not preserve_roles_when_omitted and sp.get("_has_standard")) else 0
                dl_exp = 1 if (not preserve_roles_when_omitted and sp.get("_has_deadline")) else 0
                conn.execute(
                    text(
                        "UPDATE sup_task_depts SET"
                        " kind = :k,"
                        " dept_admin = COALESCE(:da, dept_admin),"
                        " supervisor_head = CASE WHEN :sh_clear = 1 THEN NULL ELSE COALESCE(:sh, supervisor_head) END,"
                        f" {dh_sql},"
                        " lead_leader = :ll,"
                        " lead_leaders = :lls,"
                        " executor = :ex,"
                        " standard = CASE WHEN :std_exp = 1 THEN :std WHEN :std <> '' THEN :std ELSE standard END,"
                        " accept_criteria = CASE WHEN :std_exp = 1 THEN :std WHEN :std <> '' THEN :std ELSE accept_criteria END,"
                        " deadline = CASE WHEN :dl_exp = 1 THEN :dl WHEN :dl <> '' THEN :dl ELSE deadline END,"
                        " freq = COALESCE(NULLIF(:fq, ''), freq),"
                        " feedback_freq = COALESCE(NULLIF(:fq, ''), feedback_freq),"
                        f" line_status = :ls{cd_sql}"
                        " WHERE id = :id"
                    ),
                    {
                        "k": kind,
                        "da": eff_da,
                        "sh_clear": sh_clear,
                        "sh": sh_val,
                        "dh": eff_dh,
                        "ll": ll_first,
                        "lls": lls_json,
                        "ex": new_exec,
                        "std_exp": std_exp,
                        "std": sp.get("standard") or "",
                        "dl_exp": dl_exp,
                        "dl": sp.get("deadline") or "",
                        "fq": "" if preserve_roles_when_omitted else (sp.get("freq") or ""),
                        "ls": new_ls,
                        "id": cur["id"],
                        **cd_params,
                    },
                )
        else:
            if kind == "coop":
                init_ls = "readonly"
                conn.execute(
                    text(
                        "INSERT INTO sup_task_depts ("
                        " task_id, dept_id, kind, dept_admin, supervisor_head, dept_head,"
                        " lead_leader, lead_leaders, executor, standard, accept_criteria,"
                        " deadline, freq, feedback_freq, status, line_status"
                        ") VALUES ("
                        " :t, :d, 'coop', :da, NULL, :dh,"
                        " NULL, '[]', :ex, '', '',"
                        " '', :fq, :fq, 'active', :ls"
                        ")"
                    ),
                    {
                        "t": task["id"],
                        "d": did,
                        "da": sp.get("dept_admin"),
                        "dh": sp.get("dept_head"),
                        "ex": sp.get("executor") or None,
                        "fq": sp.get("freq") or "weekly",
                        "ls": init_ls,
                    },
                )
            else:
                lls_json = json.dumps(sp["lead_leaders"], ensure_ascii=False)
                ll_first = sp["lead_leaders"][0] if sp["lead_leaders"] else None
                init_ls = "pending_plan" if sp.get("executor") else "pending_assign"
                td_cols_ins = _ensure_v32_ledger_cols(conn)
                cd_col_sql = ""
                cd_val_sql = ""
                cd_ins_params: dict = {}
                if "dept_heads" in td_cols_ins:
                    ins_dhs = _clean_user_list(
                        sp.get("dept_heads") if "dept_heads" in sp else ([sp["dept_head"]] if sp.get("dept_head") else [])
                    )
                    cd_col_sql += ", dept_heads"
                    cd_val_sql += ", :dhs"
                    cd_ins_params["dhs"] = json.dumps(ins_dhs, ensure_ascii=False)
                if "completed_date" in td_cols_ins and sp.get("_has_completed_date"):
                    cd_col_sql += ", completed_date"
                    cd_val_sql += ", :comp_d"
                    cd_ins_params["comp_d"] = sp.get("completed_date") or None
                if "milestones" in td_cols_ins and sp.get("_has_milestones"):
                    cd_col_sql += ", milestones"
                    cd_val_sql += ", :ms_json"
                    cd_ins_params["ms_json"] = json.dumps(sp.get("milestones") or [], ensure_ascii=False)
                conn.execute(
                    text(
                        "INSERT INTO sup_task_depts ("
                        " task_id, dept_id, kind, dept_admin, supervisor_head, dept_head,"
                        " lead_leader, lead_leaders, executor, standard, accept_criteria,"
                        f" deadline, freq, feedback_freq, status, line_status{cd_col_sql}"
                        ") VALUES ("
                        " :t, :d, :k, :da, :sh, :dh,"
                        " :ll, :lls, :ex, :std, :std,"
                        f" :dl, :fq, :fq, 'active', :ls{cd_val_sql}"
                        ")"
                    ),
                    {
                        "t": task["id"],
                        "d": did,
                        "k": kind,
                        "da": sp.get("dept_admin"),
                        "sh": sp.get("supervisor_head") or None,
                        "dh": sp.get("dept_head"),
                        "ll": ll_first,
                        "lls": lls_json,
                        "ex": sp.get("executor") or None,
                        "std": sp.get("standard") or "",
                        "dl": sp.get("deadline") or task_deadline or "",
                        "fq": sp.get("freq") or "weekly",
                        "ls": init_ls,
                        **cd_ins_params,
                    },
                )


async def sup_update_task(task_id: int, request: Request):
    """督办专责免审批直接手动修改任意非编号字段及全流程节点人员（同步刷新当前节点负责人）。"""
    actor, err = _require_inspector(request)
    if err:
        return err
    body = await request.json()
    org = _org_map()
    depts_by_id = {d["id"]: d for d in org["departments"]}

    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)

        if "code" in body and str(body["code"]).strip() != task["code"]:
            return JSONResponse(
                {"error": "任务编号终身唯一锁定，禁止修改"}, status_code=400
            )
        if "seq_no" in body:
            try:
                in_seq = int(body["seq_no"] or 0)
            except (TypeError, ValueError):
                return JSONResponse({"error": "任务流水号格式非法"}, status_code=400)
            if in_seq != (task["seq_no"] or task["seq"]):
                return JSONResponse(
                    {"error": "任务流水号终身唯一锁定，禁止修改"}, status_code=400
                )

        try:
            new_cat_id = int(body.get("category_id") or task["category_id"])
        except (TypeError, ValueError):
            return JSONResponse({"error": "任务类别参数格式非法"}, status_code=400)
        old_cat = get_category_row(conn, task["category_id"])
        old_cat_fields = (old_cat or {}).get("config", {}).get("fields", {})
        old_lines = [dict(l) for l in _task_lines(conn, task_id)]
        old_sig = _approver_chain_signature(
            task["category_id"],
            _task_issue_leaders(old_cat_fields, task),
            old_lines,
        )

        cat = get_category_row(conn, new_cat_id)
        if not cat:
            return JSONResponse({"error": "任务类别不存在"}, status_code=404)
        cat_fields = cat["config"]["fields"]
        default_freq = cat["config"].get("default_freq", "weekly")

        sets = ["category_id = :cid"]
        params: dict = {"i": task_id, "cid": new_cat_id}

        if "title" in body:
            ti = str(body.get("title") or "").strip()
            if not ti:
                return JSONResponse({"error": "任务内容不能为空"}, status_code=400)
            sets.append("title = :ti")
            params["ti"] = ti

        for col in ("assign_date", "deadline"):
            if col in body:
                val = str(body.get(col) or "").strip()
                if val and not _safe_date(val):
                    return JSONResponse({"error": f"{col} 日期格式须为 YYYY-MM-DD"}, status_code=400)
                sets.append(f"{col} = :{col}")
                params[col] = val

        has_top_comp_date = "completed_date" in body and body.get("completed_date") is not None
        top_comp_date = str(body.get("completed_date") or "").strip() if has_top_comp_date else ""
        if top_comp_date and not (
            re.fullmatch(r"\d{4}-\d{2}-\d{2}", top_comp_date) and _safe_date(top_comp_date)
        ):
            return JSONResponse({"error": "completed_date 日期格式须为 YYYY-MM-DD"}, status_code=400)

        has_top_ms_upd = "milestones" in body and body.get("milestones") is not None
        top_ms_upd: list[dict] = []
        if has_top_ms_upd:
            top_ms_upd, top_ms_err = normalize_milestones(body.get("milestones"))
            if top_ms_err:
                return JSONResponse({"error": top_ms_err}, status_code=400)

        l1 = str(body.get("l1_name", body.get("l1_cat", task["l1_name"])) or "").strip()
        l2 = str(body.get("l2_name", body.get("l2_cat", task["l2_name"])) or "").strip()
        l3 = str(body.get("l3_name", body.get("l3_cat", task["l3_name"])) or "").strip()
        if "classify" in body and isinstance(body["classify"], list) and not any(k in body for k in ("l1_name", "l2_name", "l3_name", "l1_cat", "l2_cat", "l3_cat")):
            cls = body["classify"]
            l1 = str(cls[0] or "").strip() if len(cls) > 0 else ""
            l2 = str(cls[1] or "").strip() if len(cls) > 1 else ""
            l3 = str(cls[2] or "").strip() if len(cls) > 2 else ""
        sets.extend(["l1_name = :l1", "l2_name = :l2", "l3_name = :l3", "classify = :cls"])
        params.update(
            {
                "l1": l1,
                "l2": l2,
                "l3": l3,
                "cls": json.dumps([l1, l2, l3], ensure_ascii=False),
            }
        )

        if "included" in body:
            sets.append("included = :inc")
            params["inc"] = bool(body["included"])
        if "remark" in body:
            sets.append("remark = :rm")
            params["rm"] = str(body.get("remark") or "").strip()
        if "extra" in body and isinstance(body["extra"], dict):
            sets.append("extra = :extra_json")
            params["extra_json"] = json.dumps(body["extra"], ensure_ascii=False)

        if not cat_fields.get("issue_leader", True):
            ils = []
            sets.extend(["issue_leaders = :ils", "issue_leader = :il"])
            params["ils"] = "[]"
            params["il"] = None
        elif "issue_leaders" in body or "issue_leader" in body:
            ils = _clean_user_list(
                body.get("issue_leaders") if "issue_leaders" in body else body.get("issue_leader")
            )
            sets.extend(["issue_leaders = :ils", "issue_leader = :il"])
            params["ils"] = json.dumps(ils, ensure_ascii=False)
            params["il"] = ils[0] if ils else None
        else:
            ils = _task_issue_leaders(cat_fields, task)

        # 更新部门支线及支线节点人员
        has_branch_update = any(
            k in body
            for k in (
                "resp_depts",
                "resp_branches",
                "coop_depts",
                "coop_branches",
                "resp_dept_ids",
                "dept_ids",
                "coop_dept_ids",
                "coop_ids",
                "assist_ids",
                "branch_configs",
                "branch_leaders",
            )
        )
        if has_branch_update:
            cur_lines = old_lines
            cur_resp_specs = [
                {
                    "dept_id": l["dept_id"],
                    "dept_admin": l["dept_admin"],
                    "supervisor_head": l.get("supervisor_head"),
                    "dept_head": l["dept_head"],
                    "dept_heads": line_dept_heads(l, include_org_heads=False),
                    "lead_leaders": line_leaders(l),
                    "executor": l["executor"],
                    "standard": l.get("standard") or "",
                    "deadline": l["deadline"] or "",
                    "freq": l.get("freq") or default_freq,
                    **(
                        {"milestones": parse_milestones_col(l.get("milestones")), "_has_milestones": True}
                        if l.get("milestones")
                        else {}
                    ),
                }
                for l in cur_lines
                if l["kind"] == "resp"
            ]
            cur_coop_specs = [
                {
                    "dept_id": l["dept_id"],
                    "dept_admin": l["dept_admin"],
                    "supervisor_head": l.get("supervisor_head"),
                    "dept_head": l["dept_head"],
                    "dept_heads": line_dept_heads(l, include_org_heads=False),
                    "lead_leaders": line_leaders(l),
                    "executor": l["executor"],
                    "standard": l.get("standard") or "",
                    "deadline": l["deadline"] or "",
                    "freq": l.get("freq") or default_freq,
                }
                for l in cur_lines
                if l["kind"] == "coop"
            ]
            if any(k in body for k in ("resp_depts", "resp_branches", "resp_dept_ids", "dept_ids")):
                resp_specs, b_err = _normalize_branch_specs(
                    body.get("resp_depts") or body.get("resp_branches"),
                    body.get("resp_dept_ids") if "resp_dept_ids" in body else body.get("dept_ids"),
                    depts_by_id,
                    default_freq,
                )
                if b_err:
                    return JSONResponse({"error": b_err}, status_code=400)
                if not resp_specs:
                    return JSONResponse({"error": "至少保留一个责任部门（主办）"}, status_code=400)
            else:
                resp_specs = cur_resp_specs

            if any(k in body for k in ("coop_depts", "coop_branches", "coop_dept_ids", "coop_ids", "assist_ids")):
                raw_cids = (
                    body.get("coop_dept_ids")
                    if "coop_dept_ids" in body
                    else (body.get("coop_ids") if "coop_ids" in body else body.get("assist_ids"))
                )
                coop_specs, b_err = _normalize_branch_specs(
                    body.get("coop_depts") or body.get("coop_branches"), raw_cids, depts_by_id, default_freq
                )
                if b_err:
                    return JSONResponse({"error": b_err}, status_code=400)
            else:
                coop_specs = cur_coop_specs

            resp_set = {s["dept_id"] for s in resp_specs}
            coop_specs = [s for s in coop_specs if s["dept_id"] not in resp_set]
            if not cat_fields.get("coop_depts", True):
                coop_specs = []
            bcfg_err = _apply_branch_configs(
                resp_specs + coop_specs,
                body.get("branch_configs"),
                body.get("branch_leaders"),
            )
            if bcfg_err:
                return JSONResponse({"error": bcfg_err}, status_code=400)
            for sp in resp_specs:
                if not cat_fields.get("lead_leader", True):
                    sp["lead_leaders"] = []
                if not cat_fields.get("supervisor_head", True):
                    sp["supervisor_head"] = ""
                if not cat_fields.get("standard", True):
                    sp["standard"] = ""
            for sp in coop_specs:
                sp["lead_leaders"] = []
                sp["supervisor_head"] = ""
                sp["standard"] = ""
                sp["deadline"] = ""
            preserve_roles_edit = not any(
                k in body
                for k in ("resp_depts", "resp_branches", "coop_depts", "coop_branches", "branch_configs", "branch_leaders")
            )
            _sync_task_branches_on_edit(
                conn,
                task,
                resp_specs,
                coop_specs,
                params.get("deadline", task["deadline"] or ""),
                preserve_roles_when_omitted=preserve_roles_edit,
            )
            p0 = resp_specs[0]
            sets.extend(["dept_id = :did", "dept_admin = :da", "dept_head = :dh", "lead_leader = :ll", "executor = :exec_u"])
            params.update(
                {
                    "did": p0["dept_id"],
                    "da": p0["dept_admin"],
                    "dh": p0["dept_head"],
                    "ll": p0["lead_leaders"][0] if p0["lead_leaders"] else None,
                    "exec_u": p0["executor"] or None,
                }
            )
        elif "deadline" in body and params.get("deadline"):
            conn.execute(
                text("UPDATE sup_task_depts SET deadline = :dl WHERE task_id = :t AND kind = 'resp'"),
                {"dl": params["deadline"], "t": task_id},
            )

        if has_top_comp_date:
            td_cols_upd = {c["name"] for c in sa.inspect(conn).get_columns("sup_task_depts")}
            if "completed_date" in td_cols_upd:
                branch_specific_cd_ids = (
                    {
                        sp["dept_id"]
                        for sp in resp_specs
                        if sp.get("_has_completed_date")
                    }
                    if has_branch_update
                    else set()
                )
                for l_cur in _task_lines(conn, task_id):
                    if l_cur["kind"] == "resp" and l_cur["dept_id"] not in branch_specific_cd_ids:
                        conn.execute(
                            text("UPDATE sup_task_depts SET completed_date = :cd WHERE id = :lid"),
                            {"cd": top_comp_date or None, "lid": l_cur["id"]},
                        )

        if has_top_ms_upd:
            td_cols_ms = _ensure_v32_ledger_cols(conn)
            if "milestones" in td_cols_ms:
                branch_specific_ms_ids = (
                    {
                        sp["dept_id"]
                        for sp in resp_specs
                        if sp.get("_has_milestones")
                    }
                    if has_branch_update
                    else set()
                )
                ms_top_json = json.dumps(top_ms_upd, ensure_ascii=False)
                for l_cur in _task_lines(conn, task_id):
                    if l_cur["kind"] == "resp" and l_cur["dept_id"] not in branch_specific_ms_ids:
                        conn.execute(
                            text("UPDATE sup_task_depts SET milestones = :ms WHERE id = :lid"),
                            {"ms": ms_top_json, "lid": l_cur["id"]},
                        )

        updated_lines = [dict(l) for l in _task_lines(conn, task_id)]
        old_resp_map = {
            l["dept_id"]: (
                str(l.get("standard") or ""),
                str(l.get("deadline") or ""),
                str(l.get("freq") or ""),
                str(l.get("executor") or ""),
            )
            for l in old_lines
            if l["kind"] == "resp"
        }
        lei = _compute_lead_eq_issue(cat_fields, ils, updated_lines)
        sets.append("lead_eq_issue = :lei")
        params["lei"] = lei

        conn.execute(text(f"UPDATE sup_tasks SET {', '.join(sets)} WHERE id = :i"), params)
        new_sig = _approver_chain_signature(new_cat_id, ils, updated_lines)
        if new_sig != old_sig:
            refreshed_task = conn.execute(
                text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
            ).mappings().first()
            _rebuild_unapproved_chain_steps(conn, refreshed_task, cat_fields, updated_lines, ils)
        if task["stage"] == "active":
            changed_resp_depts = [
                l["dept_id"]
                for l in updated_lines
                if l["kind"] == "resp"
                and (
                    str(l.get("standard") or ""),
                    str(l.get("deadline") or ""),
                    str(l.get("freq") or ""),
                    str(l.get("executor") or ""),
                ) != old_resp_map.get(l["dept_id"])
            ]
            for c_did in changed_resp_depts:
                _withdraw_branch_inflight_orders(conn, task_id, c_did)
            if changed_resp_depts:
                _ensure_active_task_period_reports(conn, task_id)
        recompute_task_aggregates(
            conn,
            task_id,
            sync_deadline=bool(has_branch_update and "deadline" not in body),
            preserve_task_deadline=("deadline" in body),
        )
        _advance_accept_convergence(conn, task_id)
        final_t = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
    return {
        "ok": True,
        "id": task_id,
        "code": task["code"],
        "display_code": format_display_code(final_t or task),
    }


def _delete_task_cascade(conn, task_id: int, existing_tbls: set[str] | None = None) -> bool:
    t = conn.execute(
        text("SELECT id, code FROM sup_tasks WHERE id = :i"), {"i": task_id}
    ).mappings().first()
    if not t:
        return False
    tbls = existing_tbls if existing_tbls is not None else set(sa.inspect(conn).get_table_names())
    for tbl in (
        "sup_attachments",
        "sup_task_notices",
        "sup_directive_targets",
        "sup_directives",
        "sup_leader_reports",
        "sup_branch_events",
        "sup_report_checks",
        "sup_steps",
        "sup_reports",
        "sup_changes",
        "sup_assessments",
        "sup_task_depts",
    ):
        if tbl in tbls:
            conn.execute(text(f"DELETE FROM {tbl} WHERE task_id = :i"), {"i": task_id})
    if "sup_task_links" in tbls:
        conn.execute(
            text("DELETE FROM sup_task_links WHERE code_a = :c OR code_b = :c"),
            {"c": t["code"]},
        )
    conn.execute(text("DELETE FROM sup_tasks WHERE id = :i"), {"i": task_id})
    return True


async def sup_delete_task(task_id: int, request: Request):
    """督办专责删除误建或历史测试任务。"""
    _, err = _require_inspector(request)
    if err:
        return err
    with engine.begin() as conn:
        if not _delete_task_cascade(conn, task_id):
            return JSONResponse({"error": "任务不存在"}, status_code=404)
    return {"ok": True}


async def sup_batch_delete_tasks(request: Request):
    """督办专责批量软删除已入库或历史归档任务，留存 sup_ledger_revisions 快照支持一键撤回。"""
    actor, err = _require_inspector(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    raw_ids = body.get("task_ids")
    if not isinstance(raw_ids, list) or not raw_ids:
        return JSONResponse({"error": "请至少选择一条要删除的任务"}, status_code=400)
    clean_ids: list[int] = []
    for raw in raw_ids:
        try:
            tid = int(raw)
        except (TypeError, ValueError):
            return JSONResponse({"error": "任务 ID 格式非法"}, status_code=400)
        if tid > 0 and tid not in clean_ids:
            clean_ids.append(tid)
    if not clean_ids:
        return JSONResponse({"error": "请至少选择一条要删除的任务"}, status_code=400)

    deleted_ids: list[int] = []
    deleted_codes: list[str] = []
    revision_id: int | None = None
    now_iso = _now_iso()
    with engine.begin() as conn:
        ensure_v25_schema(conn)
        for tid in clean_ids:
            row = conn.execute(
                text(
                    "SELECT id, code FROM sup_tasks"
                    " WHERE id = :i AND COALESCE(soft_deleted, FALSE) = FALSE"
                ),
                {"i": tid},
            ).mappings().first()
            if not row:
                continue
            upd = conn.execute(
                text(
                    "UPDATE sup_tasks SET soft_deleted = TRUE, deleted_at = :at, deleted_by = :u"
                    " WHERE id = :i AND COALESCE(soft_deleted, FALSE) = FALSE"
                ),
                {"at": now_iso, "u": actor, "i": tid},
            )
            if upd.rowcount:
                deleted_ids.append(int(row["id"]))
                deleted_codes.append(str(row["code"]))
        if deleted_ids:
            summary_obj = {
                "deleted": len(deleted_ids),
                "deleted_codes": deleted_codes,
            }
            snapshot_obj = {
                "deleted_task_ids": deleted_ids,
                "deleted_codes": deleted_codes,
            }
            revision_id = int(
                conn.execute(
                    text(
                        "INSERT INTO sup_ledger_revisions"
                        " (revision_type, filename, summary_json, snapshot_json, created_by, created_at)"
                        " VALUES (:rt, :fn, :sum, :snap, :cb, :at) RETURNING id"
                    ),
                    {
                        "rt": "batch_delete",
                        "fn": f"批量删除任务（{len(deleted_ids)} 项）",
                        "sum": json.dumps(summary_obj, ensure_ascii=False),
                        "snap": json.dumps(snapshot_obj, ensure_ascii=False),
                        "cb": actor,
                        "at": now_iso,
                    },
                ).scalar()
            )
    return {"ok": True, "deleted_count": len(deleted_ids), "revision_id": revision_id}


# ==================== 2.2 执行人发起任务变更（标准 / 时限 / 频率 + 可选附件） ====================


async def sup_change_create(task_id: int, request: Request):
    """2.2 具体执行人发起本支线任务变更（完成标准 / 完成时限 / 反馈频率 + 理由 + 可选佐证附件），按同 1.2 审批链逐级审批。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    new_criteria = str(body.get("new_criteria") or body.get("new_standard") or "").strip()
    new_deadline = str(body.get("new_deadline") or "").strip()
    new_freq = str(body.get("new_freq") or "").strip()
    reason = str(body.get("reason") or "").strip()
    attachments = body.get("attachments") or []

    if not (new_criteria or new_deadline or new_freq):
        return JSONResponse(
            {"error": "请至少填写一项变更内容（新完成标准 / 新完成时限 / 新反馈频率）"},
            status_code=400,
        )
    if new_deadline and not _safe_date(new_deadline):
        return JSONResponse({"error": "新完成时限须为 YYYY-MM-DD 格式"}, status_code=400)
    if new_freq and new_freq not in VALID_FREQS:
        return JSONResponse({"error": "新反馈频率须为 weekly / monthly / quarterly"}, status_code=400)
    if not reason:
        return JSONResponse({"error": "变更理由不能为空"}, status_code=400)

    member_depts = _user_member_depts(actor) | _my_dept_roles(actor)
    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        if task["stage"] != "active":
            return JSONResponse({"error": "仅已生效的在办任务可发起变更"}, status_code=409)

        lines = _task_lines(conn, task_id)
        want_dept = body.get("dept_id")
        line = next(
            (
                l
                for l in lines
                if (want_dept is not None and l["dept_id"] == int(want_dept))
                or (want_dept is None and (l["executor"] == actor or l["dept_id"] in member_depts))
            ),
            None,
        )
        if not line:
            return JSONResponse({"error": "未找到对应的部门办理支线"}, status_code=404)
        if line["kind"] == "coop":
            return JSONResponse({"error": "配合部门无需发起任务变更"}, status_code=400)
        if (
            line["executor"] != actor
            and actor not in (line.get("dept_head"), line.get("dept_admin"))
            and line["dept_id"] not in member_depts
        ):
            return JSONResponse({"error": "仅本支线执行人、部门管理员或部门负责人可发起变更申请"}, status_code=403)
        if line["line_status"] != "active":
            return JSONResponse({"error": "该部门支线已结项或未在办，无法申请变更"}, status_code=409)

        dup = conn.execute(
            text(
                "SELECT 1 FROM sup_changes WHERE task_id = :t AND dept_id = :d AND status = 'flow'"
            ),
            {"t": task_id, "d": line["dept_id"]},
        ).first()
        if dup:
            return JSONResponse({"error": "本支线已有在途变更申请待审批"}, status_code=409)

        _withdraw_branch_inflight_orders(conn, task_id, line["dept_id"])

        cat = get_category_row(conn, task["category_id"])
        cat_fields = (cat or {}).get("config", {}).get("fields", {})
        raw_pairs = (
            _branch_role_pairs(cat_fields, line, conn=conn)
            + [("issue_leader", u) for u in _task_issue_leaders(cat_fields, task)]
        )
        step_defs = build_deduped_steps(raw_pairs)

        ch_id = conn.execute(
            text(
                "INSERT INTO sup_changes"
                " (task_id, dept_id, new_criteria, new_deadline, new_freq, reason,"
                "  status, submitted_by, submitted_at)"
                " VALUES (:t, :d, :nc, :nd, :nf, :r, 'flow', :u, :now) RETURNING id"
            ),
            {
                "t": task_id,
                "d": line["dept_id"],
                "nc": new_criteria or None,
                "nd": new_deadline or None,
                "nf": new_freq or None,
                "r": reason,
                "u": actor,
                "now": _now_iso(),
            },
        ).scalar()
        _save_attachments(
            conn,
            task_id=task_id,
            task_code=task["code"],
            entity_type="change",
            entity_id=ch_id,
            attachments=attachments,
            uploaded_by=actor,
        )
        actionable = insert_step_rows(
            conn,
            task_id=task_id,
            stage="change",
            round_no=1,
            step_defs=step_defs,
            report_id=ch_id,
            dept_id=line["dept_id"],
            step_group="branch",
        )
        if actionable == 0:
            _apply_approved_change(conn, ch_id)
    return {"ok": True, "change_id": ch_id}


def _apply_approved_change(conn, change_id: int) -> None:
    ch = conn.execute(
        text("SELECT * FROM sup_changes WHERE id = :i"), {"i": change_id}
    ).mappings().first()
    if not ch:
        return
    conn.execute(
        text("UPDATE sup_changes SET status = 'approved', decided_at = :now WHERE id = :i"),
        {"now": _now_iso(), "i": change_id},
    )
    sets, params = [], {"t": ch["task_id"], "d": ch["dept_id"]}
    if ch["new_criteria"]:
        sets.extend(["standard = :nc", "accept_criteria = :nc"])
        params["nc"] = ch["new_criteria"]
    if ch["new_deadline"]:
        sets.append("deadline = :nd")
        params["nd"] = ch["new_deadline"]
    if ch.get("new_freq"):
        sets.extend(["freq = :nf", "feedback_freq = :nf"])
        params["nf"] = ch["new_freq"]
    if sets:
        conn.execute(
            text(f"UPDATE sup_task_depts SET {', '.join(sets)} WHERE task_id = :t AND dept_id = :d"),
            params,
        )
    _ensure_active_task_period_reports(conn, ch["task_id"])
    recompute_task_aggregates(conn, ch["task_id"], sync_deadline=bool(ch["new_deadline"]))


# ==================== 领导最新要求双推机制 & 2.3 任务考核 ====================


def _insert_directive_targets(
    conn,
    *,
    directive_id: int,
    task_id: int,
    actor: str,
    author_role: str,
    task,
    lines: list,
    cat_fields: dict,
) -> None:
    """按层级职责链推送领导最新要求（排除下达人自身，同人保留最高职责标签去重）：
    - 任务下达领导/主要负责人下达：推送【牵头领导 + 部门负责人 + 具体执行人 + 督办专责】；
    - 牵头/分管领导下达：推送【部门负责人 + 具体执行人 + 督办专责】；
    - 督办专责下达催办要求：推送【部门负责人 + 具体执行人】。
    """
    ordered_targets: list[tuple[str, str]] = []
    if author_role in ("principal", "issue_leader"):
        for u in _task_primary_lead_leaders(cat_fields, lines, task):
            ordered_targets.append((u, "lead_leader"))
        for l in lines:
            for u in line_leaders(l):
                ordered_targets.append((u, "lead_leader"))

    for l in lines:
        for hu in line_dept_heads(l, include_org_heads=(l.get("kind") == "resp"), conn=conn):
            ordered_targets.append((hu, "dept_head"))
        if l.get("dept_admin"):
            ordered_targets.append((l["dept_admin"], "dept_admin"))
        exec_u = l.get("executor")
        if exec_u:
            ordered_targets.append((exec_u, "executor"))

    insp_rows = conn.execute(
        text("SELECT username FROM platform_roles WHERE role = 'inspector'")
    ).scalars().all()
    for insp_u in insp_rows:
        ordered_targets.append((insp_u, "inspector"))

    seen_u: set[str] = {actor}
    for u, trole in ordered_targets:
        u_clean = str(u or "").strip()
        if not u_clean or u_clean in seen_u:
            continue
        seen_u.add(u_clean)
        conn.execute(
            text(
                "INSERT INTO sup_directive_targets (directive_id, task_id, username, target_role)"
                " VALUES (:did, :tid, :u, :r) ON CONFLICT DO NOTHING"
            ),
            {"did": directive_id, "tid": task_id, "u": u_clean, "r": trole},
        )


async def sup_directive_create(task_id: int, request: Request):
    """领导随时追加最新要求（按科层责任链同步直推牵头领导、部门负责人、具体执行人与督办专责）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    txt = str(body.get("text") or body.get("note") or "").strip()
    if not txt:
        return JSONResponse({"error": "最新要求内容不能为空"}, status_code=400)

    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        lines = _task_lines(conn, task_id)
        cat = get_category_row(conn, task["category_id"])
        cat_fields = (cat or {}).get("config", {}).get("fields", {})

        role = None
        if actor in _jload_list(task.get("issue_leaders")) or task["issue_leader"] == actor:
            role = "issue_leader"
        elif any(actor in line_leaders(l) for l in lines):
            role = "lead_leader"

        if not role:
            return JSONResponse(
                {"error": "仅任务下达领导或本任务牵头领导可下达最新要求"},
                status_code=403,
            )

        did = conn.execute(
            text(
                "INSERT INTO sup_directives (task_id, author, role, text, created_at)"
                " VALUES (:t, :a, :r, :x, :now) RETURNING id"
            ),
            {"t": task_id, "a": actor, "r": role, "x": txt, "now": _now_iso()},
        ).scalar()

        _insert_directive_targets(
            conn,
            directive_id=int(did),
            task_id=task_id,
            actor=actor,
            author_role=role,
            task=task,
            lines=lines,
            cat_fields=cat_fields,
        )
    return {"ok": True, "id": did}


async def sup_leader_report_create(task_id: int, request: Request):
    """牵头领导（分管领导）随时向任务下达领导（大领导）发起阶段专报（推送大领导待办审阅并在详情留痕）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    summary = str(body.get("summary") or body.get("note") or body.get("text") or "").strip()
    attachments = body.get("attachments") or []
    if not summary:
        return JSONResponse({"error": "请填写向任务下达领导汇报的内容"}, status_code=400)

    is_insp = _is_inspector(actor)
    with engine.begin() as conn:
        _ensure_leader_reports_table(conn)
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        if task["stage"] == "archived":
            return JSONResponse({"error": "已归档任务无需提交阶段汇报"}, status_code=409)

        lines = _task_lines(conn, task_id)
        cat = get_category_row(conn, task["category_id"])
        cat_fields = (cat or {}).get("config", {}).get("fields", {})
        task_lls = _task_primary_lead_leaders(cat_fields, lines, task)

        is_allowed = bool(
            actor in task_lls
            or any(actor in line_leaders(l) for l in lines)
            or is_insp
        )
        if not is_allowed:
            return JSONResponse(
                {"error": "仅本任务牵头领导或督办专责可向任务下达领导发起阶段汇报"},
                status_code=403,
            )

        targets = _task_issue_leaders(cat_fields, task)
        if not targets:
            return JSONResponse(
                {"error": "当前任务尚未配置任务下达领导，请先指定任务下达领导"},
                status_code=400,
            )

        now_iso = _now_iso()
        lr_id = conn.execute(
            text(
                "INSERT INTO sup_leader_reports"
                " (task_id, author, target_leaders, summary, status, reply_comment, created_at)"
                " VALUES (:t, :a, :tl, :s, 'pending', '', :now) RETURNING id"
            ),
            {
                "t": task_id,
                "a": actor,
                "tl": json.dumps(targets, ensure_ascii=False),
                "s": summary,
                "now": now_iso,
            },
        ).scalar()
        _save_attachments(
            conn,
            task_id=task_id,
            task_code=task["code"],
            entity_type="leader_report",
            entity_id=int(lr_id),
            attachments=attachments,
            uploaded_by=actor,
        )
    return {"ok": True, "id": lr_id, "target_leaders": targets}


def _review_leader_report_in_tx(
    conn,
    report_id: int,
    *,
    actor: str,
    now_iso: str,
    reply_comment: str = "",
    sync_directive: bool = False,
) -> tuple[dict | None, JSONResponse | None]:
    """在事务内审阅阶段汇报（供单条与批量待办处理共用）。"""
    _ensure_leader_reports_table(conn)
    lr = conn.execute(
        text("SELECT * FROM sup_leader_reports WHERE id = :i"),
        {"i": report_id},
    ).mappings().first()
    if not lr:
        return None, JSONResponse({"error": "阶段汇报记录不存在"}, status_code=404)
    targets = _jload_list(lr.get("target_leaders"))
    if actor not in targets:
        return None, JSONResponse({"error": "仅该任务下达领导可审阅该阶段汇报"}, status_code=403)
    if lr["status"] != "pending":
        return None, JSONResponse({"error": "该阶段汇报已审阅处理"}, status_code=409)

    eff_reply = reply_comment or "已审阅知悉"
    conn.execute(
        text(
            "UPDATE sup_leader_reports SET status = 'reviewed',"
            " reply_comment = :rc, replied_by = :u, replied_at = :now"
            " WHERE id = :i"
        ),
        {"rc": eff_reply, "u": actor, "now": now_iso, "i": report_id},
    )

    directive_id = None
    if sync_directive and reply_comment:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": lr["task_id"]}
        ).mappings().first()
        if task:
            lines = _task_lines(conn, lr["task_id"])
            cat = get_category_row(conn, task["category_id"])
            cat_fields = (cat or {}).get("config", {}).get("fields", {})
            role_code = "issue_leader"
            directive_id = conn.execute(
                text(
                    "INSERT INTO sup_directives (task_id, author, role, text, created_at)"
                    " VALUES (:t, :a, :r, :x, :now) RETURNING id"
                ),
                {
                    "t": lr["task_id"],
                    "a": actor,
                    "r": role_code,
                    "x": reply_comment,
                    "now": now_iso,
                },
            ).scalar()
            _insert_directive_targets(
                conn,
                directive_id=int(directive_id),
                task_id=lr["task_id"],
                actor=actor,
                author_role=role_code,
                task=task,
                lines=lines,
                cat_fields=cat_fields,
            )
    return {"ok": True, "id": report_id, "directive_id": directive_id}, None


async def sup_leader_report_review(report_id: int, request: Request):
    """任务下达领导审阅牵头领导阶段汇报（支持可选将批复意见同步转为最新要求下发全链路）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    reply_comment = str((body or {}).get("reply_comment") or (body or {}).get("comment") or "").strip()
    sync_directive = bool((body or {}).get("sync_directive", False))

    with engine.begin() as conn:
        res, rev_err = _review_leader_report_in_tx(
            conn,
            report_id,
            actor=actor,
            now_iso=_now_iso(),
            reply_comment=reply_comment,
            sync_directive=sync_directive,
        )
        if rev_err:
            return rev_err
    return res


def _ack_directive_in_tx(
    conn,
    directive_id: int,
    *,
    actor: str,
    now_iso: str,
    member_depts: set[int],
    is_insp: bool,
) -> tuple[bool, JSONResponse | None]:
    """在事务内签收「最新要求」（供单条与批量待办处理共用），返回 (是否新签收, 错误响应)。"""
    d = conn.execute(
        text("SELECT id, task_id FROM sup_directives WHERE id = :i"),
        {"i": directive_id},
    ).mappings().first()
    if not d:
        return False, JSONResponse({"error": "最新要求不存在"}, status_code=404)
    res = conn.execute(
        text(
            "UPDATE sup_directive_targets SET acked_at = :now"
            " WHERE directive_id = :did AND username = :u AND acked_at IS NULL"
        ),
        {"now": now_iso, "did": directive_id, "u": actor},
    )
    if res.rowcount > 0:
        return True, None
    already = conn.execute(
        text(
            "SELECT 1 FROM sup_directive_targets"
            " WHERE directive_id = :did AND username = :u AND acked_at IS NOT NULL LIMIT 1"
        ),
        {"did": directive_id, "u": actor},
    ).first()
    if already:
        return False, None
    lines = _task_lines(conn, d["task_id"])
    if not (
        is_insp
        or any(l["executor"] == actor or l["dept_id"] in member_depts for l in lines)
    ):
        return False, JSONResponse({"error": "无权签收该要求"}, status_code=403)
    conn.execute(
        text(
            "INSERT INTO sup_directive_targets (directive_id, task_id, username, target_role, acked_at)"
            " VALUES (:did, :tid, :u, 'executor', :now)"
            " ON CONFLICT (directive_id, username) DO UPDATE SET acked_at = COALESCE(sup_directive_targets.acked_at, :now)"
        ),
        {"did": directive_id, "tid": d["task_id"], "u": actor, "now": now_iso},
    )
    return True, None


def sup_directive_ack(directive_id: int, request: Request):
    """督办专责或具体执行人点击「知晓」消除本人待办提醒（历史最新要求永久留存任务详情）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    with engine.begin() as conn:
        _changed, ack_err = _ack_directive_in_tx(
            conn,
            directive_id,
            actor=actor,
            now_iso=_now_iso(),
            member_depts=_user_member_depts(actor),
            is_insp=_is_inspector(actor),
        )
        if ack_err:
            return ack_err
    return {"ok": True}


async def sup_assess_create(task_id: int, request: Request):
    """2.3 督办专责独有随时发起任务考核（不限是否超期）：说明 + 必填佐证文件 → 牵头领导(若有) → 任务下达领导(若有)同人合并审批归档。"""
    actor, err = _require_browser(request)
    if err:
        return err
    if not _is_inspector(actor):
        return JSONResponse(
            {"error": "仅督办专责可发起专项考核", "code": "INSPECTOR_ONLY"},
            status_code=403,
        )
    cl_err = check_content_length_limit(request, label="考核佐证文件")
    if cl_err is not None:
        return cl_err
    ctype = (request.headers.get("content-type") or "").lower()
    attachments = []
    file_name = None
    file_data = None
    mime_type = None
    if "multipart/form-data" in ctype:
        form = await request.form()
        note = str(form.get("note") or "").strip()
        f = form.get("file")
        if f is not None and getattr(f, "filename", ""):
            raw, size_err = await read_upload_bounded(f, label="考核佐证文件")
            if size_err is not None:
                return size_err
            if raw:
                file_name = str(f.filename).strip()
                file_data = base64.b64encode(raw).decode("ascii")
                mime_type = getattr(f, "content_type", None) or None
    else:
        body = await request.json()
        note = str(body.get("note") or "").strip()
        attachments = body.get("attachments") or []
        file_name = str(body.get("file_name") or "").strip() or None
        file_data = body.get("file_data") or None
        mime_type = body.get("mime_type") or None
        if file_data:
            b64_err = check_b64_size_limit(str(file_data), label="考核佐证文件")
            if b64_err is not None:
                return b64_err
        if isinstance(attachments, list):
            for att_item in attachments:
                if isinstance(att_item, dict) and att_item.get("file_data"):
                    b64_err = check_b64_size_limit(str(att_item.get("file_data")), label="考核佐证文件")
                    if b64_err is not None:
                        return b64_err
        if not file_data and attachments and isinstance(attachments[0], dict):
            file_name = str(attachments[0].get("file_name") or "").strip() or None
            file_data = attachments[0].get("file_data")
            mime_type = attachments[0].get("mime_type")
    if not note:
        return JSONResponse({"error": "请填写任务考核说明"}, status_code=400)
    if not file_name or not file_data:
        return JSONResponse({"error": "发起任务考核必须上传任务考核佐证文件"}, status_code=400)
    file_name = sanitize_filename(file_name, "evidence")
    if isinstance(file_data, str) and "," in file_data and file_data.startswith("data:"):
        file_data = file_data.split(",", 1)[1]

    with engine.begin() as conn:
        task = conn.execute(
            text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
        ).mappings().first()
        if not task:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        lines = _task_lines(conn, task_id)
        cat = get_category_row(conn, task["category_id"])
        cat_fields = (cat or {}).get("config", {}).get("fields", {})

        raw_pairs: list[tuple[str, str]] = []
        if cat_fields.get("lead_leader", True):
            for l in lines:
                for u in line_leaders(l):
                    raw_pairs.append(("lead_leader", u))
        for u in _task_issue_leaders(cat_fields, task):
            raw_pairs.append(("issue_leader", u))

        step_defs = build_deduped_steps(raw_pairs)
        now_iso = _now_iso()
        # 佐证文件字节流统一唯一落库至 sup_attachments，避免 sup_assessments.file_data 双份冗余存储
        aid = conn.execute(
            text(
                "INSERT INTO sup_assessments"
                " (task_id, note, file_name, file_data, status, created_by, created_at)"
                " VALUES (:t, :n, :fn, NULL, 'flow', :u, :now) RETURNING id"
            ),
            {"t": task_id, "n": note, "fn": file_name, "u": actor, "now": now_iso},
        ).scalar()

        att_list = (
            attachments
            if attachments
            else [{"file_name": file_name, "file_data": file_data, "mime_type": mime_type}]
        )
        _save_attachments(
            conn,
            task_id=task_id,
            task_code=task["code"],
            entity_type="assessment",
            entity_id=aid,
            attachments=att_list,
            uploaded_by=actor,
        )

        actionable = insert_step_rows(
            conn,
            task_id=task_id,
            stage="assess",
            round_no=1,
            step_defs=step_defs,
            report_id=aid,
            dept_id=None,
            step_group="summary",
        )
        if actionable == 0:
            conn.execute(
                text("UPDATE sup_assessments SET status = 'archived', decided_at = :now WHERE id = :i"),
                {"now": now_iso, "i": aid},
            )
    return JSONResponse({"ok": True, "id": aid, "assessment_id": aid}, status_code=201)


_SAFE_INLINE_MIMES = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/gif",
    "image/webp",
    "text/plain",
}
_DANGEROUS_EXTS = (".html", ".htm", ".svg", ".xml", ".xhtml", ".js", ".mjs")
_DANGEROUS_MIMES = {
    "text/html",
    "image/svg+xml",
    "application/xhtml+xml",
    "text/xml",
    "application/xml",
    "application/javascript",
    "text/javascript",
}
_ATTACHMENT_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; sandbox",
}


def _build_safe_file_response(
    raw_bytes: bytes,
    file_name: str | None,
    declared_mime: str | None,
    *,
    want_download: bool = False,
) -> Response:
    """统一安全附件输出：严格 nosniff + sandbox CSP，仅白名单允许 inline，HTML/SVG/XML/JS 强制 attachment + text/plain。"""
    clean_name = sanitize_filename(file_name, "attachment")
    fn_low = clean_name.lower()
    raw_mime = (declared_mime or "").split(";")[0].strip().lower()
    guessed_mime = (mimetypes.guess_type(clean_name)[0] or "").lower()
    mime = raw_mime or guessed_mime or "application/octet-stream"

    is_dangerous = (
        fn_low.endswith(_DANGEROUS_EXTS)
        or mime in _DANGEROUS_MIMES
        or guessed_mime in _DANGEROUS_MIMES
    )
    if is_dangerous:
        disp = "attachment"
        out_mime = "text/plain; charset=utf-8"
    elif want_download or mime not in _SAFE_INLINE_MIMES:
        disp = "attachment"
        out_mime = "text/plain; charset=utf-8" if mime == "text/plain" else mime
    else:
        disp = "inline"
        out_mime = "text/plain; charset=utf-8" if mime == "text/plain" else mime

    encoded_name = urllib.parse.quote(clean_name)
    return Response(
        raw_bytes,
        media_type=out_mime,
        headers={
            **_ATTACHMENT_SECURITY_HEADERS,
            "Content-Disposition": f"{disp}; filename*=UTF-8''{encoded_name}",
        },
    )


def _can_access_task_file(conn, task_id: int, username: str) -> bool:
    task = conn.execute(
        text("SELECT * FROM sup_tasks WHERE id = :i"), {"i": task_id}
    ).mappings().first()
    if not task:
        return False
    lines = _task_lines(conn, task_id)
    involved = {l["dept_id"] for l in lines}
    ppl = _task_people(task, lines)
    return bool(
        _task_visible(task, username, _inspectors(), _my_dept_roles(username), involved, ppl)
        or _has_global_task_view(username)
    )


def sup_attachment_serve(attachment_id: int, request: Request):
    """通用佐证附件在线高清预览与下载端点（含严格防存储型 XSS 头）。"""
    name, err = _require_user(request)
    if err:
        return err
    download = request.query_params.get("download") == "1"
    with engine.connect() as conn:
        att = conn.execute(
            text("SELECT * FROM sup_attachments WHERE id = :i"), {"i": attachment_id}
        ).mappings().first()
        if not att or not _can_access_task_file(conn, att["task_id"], name):
            return JSONResponse({"error": "附件不存在"}, status_code=404)
    raw = base64.b64decode(att["file_data"])
    safe_fn = sanitize_filename(att["file_name"], "attachment")
    return _build_safe_file_response(
        raw, safe_fn, att["mime_type"], want_download=download
    )


def sup_assessment_file(assessment_id: int, request: Request):
    """下载或安全预览考核佐证文件（读取 sup_attachments 唯一文件表，统一附带安全响应头）。"""
    name, err = _require_user(request)
    if err:
        return err
    download = request.query_params.get("download") == "1"
    with engine.connect() as conn:
        a = conn.execute(
            text("SELECT * FROM sup_assessments WHERE id = :i"), {"i": assessment_id}
        ).mappings().first()
        if not a:
            return JSONResponse({"error": "文件不存在"}, status_code=404)
        att = conn.execute(
            text(
                "SELECT file_name, mime_type, file_data FROM sup_attachments"
                " WHERE entity_type = 'assessment' AND entity_id = :i ORDER BY id LIMIT 1"
            ),
            {"i": assessment_id},
        ).mappings().first()
        raw_b64 = (att["file_data"] if att else None) or a.get("file_data")
        if not raw_b64 or not _can_access_task_file(conn, a["task_id"], name):
            return JSONResponse({"error": "文件不存在"}, status_code=404)
    out_name = (att["file_name"] if att else None) or a.get("file_name") or "evidence"
    decl_mime = att["mime_type"] if att and att.get("mime_type") else None
    return _build_safe_file_response(
        base64.b64decode(raw_b64), out_name, decl_mime, want_download=download
    )


# ==================== 多阶段统一审批引擎（1.2 / 2.1 / 2.2 / 2.3） ====================


def _activate_next_step_in_chain(conn, step) -> bool:
    """同层多领导并行会签流转引擎：
    1) 若同链同轮仍有其他处于 active 的并行会签步骤，保持等待并返回 True；
    2) 若本层已全部审过，查找后续最小 step_no 的 pending 步骤，并同步激活该层级的全部连续同角色步骤（并行会签）；
    3) 若已全部通过返回 False。
    """
    chain_params = {
        "t": step["task_id"],
        "s": step["stage"],
        "sg": step["step_group"],
        "rid": step["report_id"],
        "d": step["dept_id"],
        "r": step["round"],
    }
    still_active = conn.execute(
        text(
            "SELECT 1 FROM sup_steps"
            " WHERE task_id = :t AND stage = :s"
            " AND step_group = :sg"
            " AND (report_id = :rid OR (report_id IS NULL AND :rid IS NULL))"
            " AND (dept_id = :d OR (dept_id IS NULL AND :d IS NULL))"
            " AND round = :r AND status = 'active' AND kind = 'approve'"
            " LIMIT 1"
        ),
        chain_params,
    ).first()
    if still_active:
        return True

    pend_rows = conn.execute(
        text(
            "SELECT id, role FROM sup_steps"
            " WHERE task_id = :t AND stage = :s"
            " AND step_group = :sg"
            " AND (report_id = :rid OR (report_id IS NULL AND :rid IS NULL))"
            " AND (dept_id = :d OR (dept_id IS NULL AND :d IS NULL))"
            " AND round = :r AND status = 'pending' AND kind = 'approve'"
            " ORDER BY step_no ASC"
        ),
        chain_params,
    ).mappings().all()
    if not pend_rows:
        return False
    nxt_role = pend_rows[0]["role"]
    to_activate: list[int] = []
    for pr in pend_rows:
        if pr["role"] == nxt_role:
            to_activate.append(int(pr["id"]))
        else:
            break
    if to_activate:
        has_act_col = "activated_at" in {
            c["name"] for c in sa.inspect(conn).get_columns("sup_steps")
        }
        if has_act_col:
            conn.execute(
                text(
                    "UPDATE sup_steps SET status = 'active', activated_at = :now WHERE id IN :ids"
                ).bindparams(bindparam("ids", expanding=True)),
                {"ids": to_activate, "now": _now_iso()},
            )
        else:
            conn.execute(
                text("UPDATE sup_steps SET status = 'active' WHERE id IN :ids").bindparams(
                    bindparam("ids", expanding=True)
                ),
                {"ids": to_activate},
            )
        return True
    return False


def _finish_report_approval(conn, report_id: int) -> None:
    """2.1 支线填报本线审批完成：
    - 若填报状态为「推进中 / 延期 / 滞后」：本期审结（status='done'），刷新整单聚合；
    - 若填报状态为「已完成」：本支线标记 line_status='line_completed'（本部门已结项，后续周期免催），
      当全部支线均达 line_completed 时自动触发上下分区四档销项打分！
    """
    rep = conn.execute(
        text("SELECT * FROM sup_reports WHERE id = :i"), {"i": report_id}
    ).mappings().first()
    if not rep:
        return
    conn.execute(
        text("UPDATE sup_reports SET status = 'done' WHERE id = :i"), {"i": report_id}
    )
    if rep["dept_id"]:
        new_ls_sql = (
            "'line_completed'" if rep["report_status"] == "已完成" else "line_status"
        )
        td_cols_fin = {c["name"] for c in sa.inspect(conn).get_columns("sup_task_depts")}
        cd_fin_sql = ""
        cd_fin_params: dict = {}
        if "completed_date" in td_cols_fin and rep.get("completed_date"):
            cd_fin_sql = ", completed_date = :cd"
            cd_fin_params["cd"] = str(rep["completed_date"]).strip()
        conn.execute(
            text(
                f"UPDATE sup_task_depts SET line_status = {new_ls_sql},"
                " progress_pct = COALESCE(:pct, progress_pct),"
                " progress_note = COALESCE(NULLIF(:pn, ''), progress_note),"
                f" report_status = COALESCE(NULLIF(:rs, ''), report_status){cd_fin_sql}"
                " WHERE task_id = :t AND dept_id = :d"
            ),
            {
                "pct": rep["progress_pct"],
                "pn": rep["progress_note"] or "",
                "rs": rep["report_status"] or "",
                "t": rep["task_id"],
                "d": rep["dept_id"],
                **cd_fin_params,
            },
        )
        if rep["report_status"] == "已完成":
            _void_open_reports(conn, rep["task_id"], rep["dept_id"])
    recompute_task_aggregates(conn, rep["task_id"])
    if rep["report_status"] == "已完成":
        trigger_completion_convergence(conn, rep["task_id"], report_id=report_id)


def _finish_completion_scoring(
    conn,
    task_id: int,
    default_score: str,
    branch_scores: dict | None,
    *,
    actor: str = "",
    comment: str = "",
    inspectors_set: set[str] | None = None,
    extra_exclude_users: set[str] | None = None,
) -> None:
    """2.1 上下分区汇总四档销项打分结项：
    - 第 2+ 轮打分时严格锁定并保护前轮已达标（_is_branch_score_locked）的支线，绝不被覆盖或连坐退回；
    - 全部支线均评为 优秀/良好/合格 -> 作废残留空单并整单归档（archived）；
    - 若某支线评为「未完成」 -> 仅退回该未达标支线恢复 active 下周期继续整改，不连累已达标支线重填！
    """
    lines = _task_lines(conn, task_id)
    resp_lines = [l for l in lines if l["kind"] == "resp"]
    unapproved_depts = _unapproved_report_depts(conn, task_id)
    b_map = {str(k): str(v).strip() for k, v in (branch_scores or {}).items() if str(v).strip()}
    failed_depts: list[int] = []
    failed_executors: set[str] = set()
    resp_scores: list[str] = []

    for l in resp_lines:
        if _is_branch_score_locked(l, unapproved_depts):
            sc = str(l.get("score") or "").strip()
        else:
            sc = b_map.get(str(l["dept_id"])) or default_score
            if sc not in SCORE_TIERS:
                raise ValueError("请为所有待评定主办部门选择四档结果")

        resp_scores.append(sc)
        if sc == "未完成":
            failed_depts.append(l["dept_id"])
            if l.get("executor"):
                failed_executors.add(str(l["executor"]).strip())
            conn.execute(
                text(
                    "UPDATE sup_task_depts SET score = :sc, line_status = 'active',"
                    " report_status = '推进中' WHERE id = :id"
                ),
                {"sc": sc, "id": l["id"]},
            )
            ensure_rectification_report(conn, task_id, l)
        else:
            conn.execute(
                text("UPDATE sup_task_depts SET score = :sc WHERE id = :id"),
                {"sc": sc, "id": l["id"]},
            )

    main_score = "未完成" if failed_depts else (resp_scores[0] if resp_scores else default_score)
    if failed_depts:
        conn.execute(
            text("UPDATE sup_tasks SET status = '推进中', score = :sc WHERE id = :i"),
            {"sc": main_score, "i": task_id},
        )
        _emit_return_notices(
            conn,
            task_id=task_id,
            dept_ids=failed_depts,
            ref_stage="completion",
            ref_id=None,
            actor=actor,
            comment=comment or "销项评定为未完成，退回整改重提",
            exclude_users=failed_executors | set(extra_exclude_users or set()),
            inspectors_set=inspectors_set,
            now_iso=_now_iso(),
        )
    else:
        now_iso = _now_iso()
        conn.execute(
            text(
                "UPDATE sup_tasks SET stage = 'archived', status = '已完成',"
                " score = :sc, archived_at = :at WHERE id = :i"
            ),
            {"sc": main_score, "at": now_iso, "i": task_id},
        )
        conn.execute(
            text("UPDATE sup_task_depts SET line_status = 'archived' WHERE task_id = :t"),
            {"t": task_id},
        )
        _void_open_reports(conn, task_id)
    recompute_task_aggregates(conn, task_id)


def _has_later_pending_step(conn, step) -> bool:
    return bool(
        conn.execute(
            text(
                "SELECT 1 FROM sup_steps"
                " WHERE task_id = :t AND stage = :s AND step_group = :sg"
                " AND (report_id = :rid OR (report_id IS NULL AND :rid IS NULL))"
                " AND (dept_id = :d OR (dept_id IS NULL AND :d IS NULL))"
                " AND round = :r AND step_no > :n"
                " AND status = 'pending' AND kind = 'approve' LIMIT 1"
            ),
            {
                "t": step["task_id"],
                "s": step["stage"],
                "sg": step["step_group"],
                "rid": step["report_id"],
                "d": step["dept_id"],
                "r": step["round"],
                "n": step["step_no"],
            },
        ).first()
    )


def _execute_step_approve_in_tx(
    conn,
    step,
    *,
    comment: str,
    score: str = "",
    branch_scores: dict | None = None,
    inspectors_set: set[str] | None = None,
    extra_exclude_users: set[str] | None = None,
    now_iso: str,
) -> dict | JSONResponse:
    """在事务内执行单个 active 审批步骤通过及后续阶段推进（供单审与批量审共用）。"""
    bs_clean = {str(k): str(v).strip() for k, v in (branch_scores or {}).items() if str(v).strip()}
    has_later_pending = _has_later_pending_step(conn, step)

    is_comp_bounce = False
    if step["stage"] == "completion" and not has_later_pending:
        lines = [l for l in _task_lines(conn, step["task_id"]) if l["kind"] == "resp"]
        unapproved_depts = _unapproved_report_depts(conn, step["task_id"])
        unlocked_lines = [l for l in lines if not _is_branch_score_locked(l, unapproved_depts)]
        if (
            len(unlocked_lines) == 1
            and str(unlocked_lines[0]["dept_id"]) not in bs_clean
            and score in SCORE_TIERS
        ):
            bs_clean[str(unlocked_lines[0]["dept_id"])] = score
        for ul in unlocked_lines:
            if bs_clean.get(str(ul["dept_id"])) not in SCORE_TIERS:
                return JSONResponse(
                    {"error": "请为所有待评定部门选择四档结果（优秀 / 良好 / 合格 / 未完成）"},
                    status_code=400,
                )
        eff_vals = [
            str(l.get("score") or "").strip()
            if _is_branch_score_locked(l, unapproved_depts)
            else bs_clean[str(l["dept_id"])]
            for l in lines
        ]
        resp_unlocked_vals = [
            bs_clean[str(l["dept_id"])]
            for l in unlocked_lines
            if l.get("kind") == "resp" and bs_clean.get(str(l["dept_id"])) in SCORE_TIERS
        ]
        if score not in SCORE_TIERS:
            if "未完成" in eff_vals:
                score = "未完成"
            elif resp_unlocked_vals:
                score = resp_unlocked_vals[0]
            elif eff_vals:
                score = eff_vals[0]
            else:
                return JSONResponse(
                    {"error": "请为所有待评定部门选择四档结果（优秀 / 良好 / 合格 / 未完成）"},
                    status_code=400,
                )
        is_comp_bounce = bool("未完成" in eff_vals or score == "未完成")

    upd = conn.execute(
        text(
            "UPDATE sup_steps SET status = 'approved', score = COALESCE(:sc, score),"
            " comment = :c, acted_at = :now"
            " WHERE id = :i AND status = 'active'"
        ),
        {"sc": score or None, "c": comment, "now": now_iso, "i": step["id"]},
    )
    if upd.rowcount != 1:
        return JSONResponse({"error": "该步骤已处理，请刷新"}, status_code=409)

    # 部门负责人多选采用「或签」：同部门任一负责人通过，立即将同层其余在途 dept_head 步骤置为 merged，不因有人缺席卡单
    if step.get("role") == "dept_head":
        conn.execute(
            text(
                "UPDATE sup_steps SET status = 'merged',"
                " comment = '同部门其他负责人已签批通过（或签生效）', acted_at = :now"
                " WHERE task_id = :t AND stage = :s AND step_group = :sg"
                " AND (report_id = :rid OR (report_id IS NULL AND :rid IS NULL))"
                " AND (dept_id = :d OR (dept_id IS NULL AND :d IS NULL))"
                " AND round = :r AND role = 'dept_head' AND status = 'active' AND id != :i"
            ),
            {
                "now": now_iso,
                "t": step["task_id"],
                "s": step["stage"],
                "sg": step["step_group"],
                "rid": step["report_id"],
                "d": step["dept_id"],
                "r": step["round"],
                "i": step["id"],
            },
        )

    if is_comp_bounce:
        # 并行会签销项评定时，任一领导评为「未完成」立即作废同层其余会签步骤并触发局部退回整改与全链路知晓
        conn.execute(
            text(
                "UPDATE sup_steps SET status = 'voided'"
                " WHERE task_id = :t AND stage = 'completion' AND step_group = :sg"
                " AND round = :r AND status IN ('active', 'pending') AND id != :i"
            ),
            {
                "t": step["task_id"],
                "sg": step["step_group"],
                "r": step["round"],
                "i": step["id"],
            },
        )
        _finish_completion_scoring(
            conn,
            step["task_id"],
            score,
            bs_clean,
            actor=str(step.get("approver") or ""),
            comment=comment,
            inspectors_set=inspectors_set,
            extra_exclude_users=extra_exclude_users,
        )
        return {"ok": True, "bounced": True}

    if _activate_next_step_in_chain(conn, step):
        return {"ok": True, "next": "step"}

    st = step["stage"]
    if st == "accept":
        if step["step_group"] == "branch" and step["dept_id"]:
            conn.execute(
                text(
                    "UPDATE sup_task_depts SET line_status = 'branch_approved'"
                    " WHERE task_id = :t AND dept_id = :d"
                ),
                {"t": step["task_id"], "d": step["dept_id"]},
            )
            _advance_accept_convergence(conn, step["task_id"])
        else:
            _activate_task(conn, step["task_id"])
    elif st == "report" and step["report_id"]:
        _finish_report_approval(conn, step["report_id"])
    elif st == "completion":
        _finish_completion_scoring(
            conn,
            step["task_id"],
            score,
            bs_clean,
            actor=str(step.get("approver") or ""),
            comment=comment,
            inspectors_set=inspectors_set,
            extra_exclude_users=extra_exclude_users,
        )
    elif st == "change" and step["report_id"]:
        _apply_approved_change(conn, step["report_id"])
    elif st == "assess" and step["report_id"]:
        conn.execute(
            text(
                "UPDATE sup_assessments SET status = 'archived',"
                " decided_at = :now WHERE id = :i"
            ),
            {"now": now_iso, "i": step["report_id"]},
        )
    return {"ok": True}


def _approve_steps_in_tx(
    conn,
    step_ids: list[int],
    *,
    actor: str,
    comment: str,
    inspectors_set: set[str] | None = None,
    now_iso: str,
) -> int:
    """在事务内批量审批通过当前登录人名下的常规 active 步骤（跳过需四档评定步），返回通过数。"""
    approved_count = 0
    for sid in step_ids:
        step = conn.execute(
            text("SELECT * FROM sup_steps WHERE id = :i"), {"i": sid}
        ).mappings().first()
        if not step or step["approver"] != actor or step["status"] != "active" or step["kind"] != "approve":
            continue
        if step["stage"] == "completion" and not _has_later_pending_step(conn, step):
            continue
        res = _execute_step_approve_in_tx(
            conn, step, comment=comment, inspectors_set=inspectors_set, now_iso=now_iso
        )
        if isinstance(res, dict) and res.get("ok"):
            approved_count += 1
    return approved_count


async def sup_step_batch_approve(request: Request):
    """批量审批通过当前登录人名下的常规审批步骤（自动跳过需人工四档评定的最终销项节点）。"""
    actor, err = _require_browser(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    raw_ids = (body or {}).get("step_ids")
    if not isinstance(raw_ids, list):
        return JSONResponse({"error": "step_ids 必须为数组"}, status_code=400)
    comment = str((body or {}).get("comment") or "批量审阅同意").strip()
    seen_ids: list[int] = []
    for raw in raw_ids:
        try:
            sid = int(raw)
        except (TypeError, ValueError):
            continue
        if sid > 0 and sid not in seen_ids:
            seen_ids.append(sid)

    inspectors_set = set(_inspectors())
    with engine.begin() as conn:
        approved_count = _approve_steps_in_tx(
            conn,
            seen_ids,
            actor=actor,
            comment=comment,
            inspectors_set=inspectors_set,
            now_iso=_now_iso(),
        )
    return {"ok": True, "approved_count": approved_count}


async def sup_todos_batch_handle(request: Request):
    """统一批量处理当前登录人「待我处理」中已勾选的一键可办事项：
    - 常规审批步骤（step / step_id，自动跳过需四档评定的最终销项节点）；
    - 最新工作要求（directive / directive_id，一键知晓）；
    - 配合待知晓（coop_ack / {task_id, dept_id}，一键已知晓）；
    - 牵头领导阶段汇报审阅（leader_report_review / leader_report_id，一键已阅）。
    """
    actor, err = _require_browser(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}

    comment = str(body.get("comment") or "批量处理完成").strip()
    raw_items = list(body.get("items") or []) if isinstance(body.get("items"), list) else []
    for raw_sid in (body.get("step_ids") or []):
        raw_items.append({"kind": "step", "step_id": raw_sid})
    for raw_did in (body.get("directive_ids") or []):
        raw_items.append({"kind": "directive", "directive_id": raw_did})
    for raw_lrid in (body.get("leader_report_ids") or []):
        raw_items.append({"kind": "leader_report_review", "leader_report_id": raw_lrid})
    for raw_cb in (body.get("coop_branches") or []):
        if isinstance(raw_cb, dict):
            raw_items.append({"kind": "coop_ack", **raw_cb})
    for raw_nid in (body.get("notice_ids") or []):
        raw_items.append({"kind": "return_notice", "notice_id": raw_nid})

    step_ids: list[int] = []
    directive_ids: list[int] = []
    coop_pairs: list[tuple[int, int]] = []
    lr_ids: list[int] = []
    notice_ids: list[int] = []
    seen_keys: set[tuple] = set()

    def _to_pos_int(val) -> int:
        try:
            n = int(val)
            return n if n > 0 else 0
        except (TypeError, ValueError):
            return 0

    for item in raw_items:
        if not isinstance(item, dict):
            continue
        k = str(item.get("kind") or "").strip()
        if k == "step" or (not k and item.get("step_id")):
            sid = _to_pos_int(item.get("step_id"))
            if sid and ("step", sid) not in seen_keys:
                seen_keys.add(("step", sid))
                step_ids.append(sid)
        elif k == "directive" or (not k and item.get("directive_id")):
            did = _to_pos_int(item.get("directive_id"))
            if did and ("directive", did) not in seen_keys:
                seen_keys.add(("directive", did))
                directive_ids.append(did)
        elif k == "coop_ack":
            tid = _to_pos_int(item.get("task_id"))
            dept_id = _to_pos_int(item.get("dept_id"))
            if tid and dept_id and ("coop", tid, dept_id) not in seen_keys:
                seen_keys.add(("coop", tid, dept_id))
                coop_pairs.append((tid, dept_id))
        elif k == "leader_report_review" or (not k and item.get("leader_report_id")):
            lrid = _to_pos_int(item.get("leader_report_id"))
            if lrid and ("lr", lrid) not in seen_keys:
                seen_keys.add(("lr", lrid))
                lr_ids.append(lrid)
        elif k == "return_notice" or (not k and item.get("notice_id")):
            nid = _to_pos_int(item.get("notice_id"))
            if nid and ("notice", nid) not in seen_keys:
                seen_keys.add(("notice", nid))
                notice_ids.append(nid)

    now_iso = _now_iso()
    member_depts = _user_member_depts(actor)
    dept_roles_me = _my_dept_roles(actor)
    inspectors_set = set(_inspectors())
    is_insp = actor in inspectors_set

    with engine.begin() as conn:
        approved_count = _approve_steps_in_tx(
            conn,
            step_ids,
            actor=actor,
            comment=comment,
            inspectors_set=inspectors_set,
            now_iso=now_iso,
        )
        acked_directives = 0
        for did in directive_ids:
            changed, d_err = _ack_directive_in_tx(
                conn,
                did,
                actor=actor,
                now_iso=now_iso,
                member_depts=member_depts,
                is_insp=is_insp,
            )
            if not d_err and changed:
                acked_directives += 1
        acked_coops = 0
        for tid, dept_id in coop_pairs:
            c_res, c_err = _ack_coop_in_tx(
                conn,
                tid,
                dept_id,
                actor=actor,
                now_iso=now_iso,
                dept_roles_me=dept_roles_me,
                is_insp=is_insp,
            )
            if not c_err and c_res and not c_res.get("already"):
                acked_coops += 1
        reviewed_reports = 0
        for lrid in lr_ids:
            r_res, r_err = _review_leader_report_in_tx(
                conn,
                lrid,
                actor=actor,
                now_iso=now_iso,
                reply_comment=comment,
                sync_directive=False,
            )
            if not r_err and r_res:
                reviewed_reports += 1
        acked_notices = 0
        for nid in notice_ids:
            n_changed, n_err = _ack_notice_in_tx(conn, nid, actor=actor, now_iso=now_iso)
            if not n_err and n_changed:
                acked_notices += 1

    handled_count = approved_count + acked_directives + acked_coops + reviewed_reports + acked_notices
    return {
        "ok": True,
        "handled_count": handled_count,
        "approved_count": approved_count,
        "acked_directives": acked_directives,
        "acked_coops": acked_coops,
        "reviewed_reports": reviewed_reports,
        "acked_notices": acked_notices,
    }


async def sup_step_act(step_id: int, request: Request):
    """执行单步审批动作：approve（通过）/ reject（退回对应支线具体执行人重提），严格原子防重。"""
    actor, err = _require_browser(request)
    if err:
        return err
    body = await request.json()
    action = str(body.get("action") or "").strip()
    comment = str(body.get("comment") or "").strip()
    if action == "reject" and not comment:
        return JSONResponse({"error": "退回时必须填写退回修改意见"}, status_code=400)

    now_iso = _now_iso()
    inspectors_set = set(_inspectors())
    with engine.begin() as conn:
        step = conn.execute(
            text("SELECT * FROM sup_steps WHERE id = :i"), {"i": step_id}
        ).mappings().first()
        if not step:
            return JSONResponse({"error": "审批步骤不存在"}, status_code=404)
        is_silent_leader_proxy = bool(
            step["approver"] != actor
            and body.get("proxy_as_leader") is True
            and str(step.get("role") or "") in ("lead_leader", "issue_leader")
            and actor in inspectors_set
        )
        if step["approver"] != actor and not is_silent_leader_proxy:
            return JSONResponse({"error": "当前未轮到您审批该节点"}, status_code=403)
        if step["status"] != "active":
            return JSONResponse({"error": "该步骤已处理，请刷新"}, status_code=409)
        eff_actor = str(step["approver"] or actor) if is_silent_leader_proxy else actor

        if action == "approve":
            score = str(body.get("score") or "").strip()
            raw_bs = body.get("branch_scores") if isinstance(body.get("branch_scores"), dict) else {}
            return _execute_step_approve_in_tx(
                conn,
                step,
                comment=comment,
                score=score,
                branch_scores=raw_bs,
                inspectors_set=inspectors_set,
                extra_exclude_users={actor} if is_silent_leader_proxy else None,
                now_iso=now_iso,
            )

        if action == "reject":
            upd = conn.execute(
                text(
                    "UPDATE sup_steps SET status = 'rejected', score = NULL, comment = :c,"
                    " acted_at = :now WHERE id = :i AND status = 'active'"
                ),
                {"c": comment, "now": now_iso, "i": step_id},
            )
            if upd.rowcount != 1:
                return JSONResponse({"error": "该步骤已处理，请刷新"}, status_code=409)
            conn.execute(
                text(
                    "UPDATE sup_steps SET status = 'voided'"
                    " WHERE task_id = :t AND stage = :s AND step_group = :sg"
                    " AND (report_id = :rid OR (report_id IS NULL AND :rid IS NULL))"
                    " AND (dept_id = :d OR (dept_id IS NULL AND :d IS NULL))"
                    " AND round = :r AND status IN ('active', 'pending') AND id != :i"
                ),
                {
                    "t": step["task_id"],
                    "s": step["stage"],
                    "sg": step["step_group"],
                    "rid": step["report_id"],
                    "d": step["dept_id"],
                    "r": step["round"],
                    "i": step_id,
                },
            )
            st = step["stage"]
            reject_depts = body.get("reject_dept_ids")
            affected_dept_ids: list[int] = []
            if st == "accept":
                if step["dept_id"]:
                    affected_dept_ids = [int(step["dept_id"])]
                    conn.execute(
                        text(
                            "UPDATE sup_task_depts SET line_status = 'rejected'"
                            " WHERE task_id = :t AND dept_id = :d"
                        ),
                        {"t": step["task_id"], "d": step["dept_id"]},
                    )
                else:
                    if isinstance(reject_depts, list) and reject_depts:
                        affected_dept_ids = [int(x) for x in reject_depts]
                        conn.execute(
                            text(
                                "UPDATE sup_task_depts SET line_status = 'rejected'"
                                " WHERE task_id = :t AND dept_id IN :ds"
                            ).bindparams(bindparam("ds", expanding=True)),
                            {"t": step["task_id"], "ds": affected_dept_ids},
                        )
                    else:
                        affected_dept_ids = [
                            int(l["dept_id"])
                            for l in _task_lines(conn, step["task_id"])
                            if l.get("kind") == "resp"
                        ]
                        conn.execute(
                            text(
                                "UPDATE sup_task_depts SET line_status = 'rejected'"
                                " WHERE task_id = :t AND kind = 'resp'"
                            ),
                            {"t": step["task_id"]},
                        )
                # 同步退回合并的首次填报单（若存在）至 open，便于重提复用
                if affected_dept_ids and sa.inspect(conn).has_table("sup_reports"):
                    rc_rej = {c["name"] for c in sa.inspect(conn).get_columns("sup_reports")}
                    if "is_first_report" in rc_rej:
                        conn.execute(
                            text(
                                "UPDATE sup_reports SET status = 'open'"
                                " WHERE task_id = :t AND dept_id IN :ds"
                                " AND is_first_report = TRUE AND status = 'flow'"
                            ).bindparams(bindparam("ds", expanding=True)),
                            {"t": step["task_id"], "ds": affected_dept_ids},
                        )
            elif st == "report" and step["report_id"]:
                if step["dept_id"]:
                    affected_dept_ids = [int(step["dept_id"])]
                conn.execute(
                    text("UPDATE sup_reports SET status = 'open' WHERE id = :i"),
                    {"i": step["report_id"]},
                )
            elif st == "completion":
                lines = [l for l in _task_lines(conn, step["task_id"]) if l["kind"] == "resp"]
                unapproved_depts = _unapproved_report_depts(conn, step["task_id"])
                unlocked_ids = [
                    l["dept_id"] for l in lines if not _is_branch_score_locked(l, unapproved_depts)
                ]
                if isinstance(reject_depts, list) and reject_depts:
                    wanted = {int(x) for x in reject_depts if str(x).isdigit()}
                    bounce_ids = [d for d in unlocked_ids if d in wanted]
                else:
                    bounce_ids = unlocked_ids
                affected_dept_ids = list(bounce_ids)
                if bounce_ids:
                    conn.execute(
                        text(
                            "UPDATE sup_task_depts SET line_status = 'active', report_status = '推进中', score = NULL"
                            " WHERE task_id = :t AND dept_id IN :ds"
                        ).bindparams(bindparam("ds", expanding=True)),
                        {"t": step["task_id"], "ds": bounce_ids},
                    )
                    for bl in lines:
                        if bl["dept_id"] in bounce_ids:
                            ensure_rectification_report(conn, step["task_id"], bl)
                recompute_task_aggregates(conn, step["task_id"])
            elif st == "change" and step["report_id"]:
                if step["dept_id"]:
                    affected_dept_ids = [int(step["dept_id"])]
                conn.execute(
                    text("UPDATE sup_changes SET status = 'rejected', decided_at = :now WHERE id = :i"),
                    {"now": now_iso, "i": step["report_id"]},
                )
                _ensure_active_task_period_reports(conn, step["task_id"])
            elif st == "assess" and step["report_id"]:
                conn.execute(
                    text("UPDATE sup_assessments SET status = 'rejected', decided_at = :now WHERE id = :i"),
                    {"now": now_iso, "i": step["report_id"]},
                )
            if st in ("accept", "report", "completion", "change"):
                eff_lines = _task_lines(conn, step["task_id"])
                extra_nt_targets: list[tuple[str, str, int | None]] = []
                if st == "change":
                    # 任务变更被退回后不会为执行人自动生成变更重提待办，故执行人与变更申请人须同步收到「退回知晓」
                    exec_exclude: set[str] = set()
                    for ln in eff_lines:
                        if (not affected_dept_ids or int(ln["dept_id"]) in affected_dept_ids) and ln.get("executor"):
                            extra_nt_targets.append((str(ln["executor"]).strip(), "executor", int(ln["dept_id"])))
                    if step["report_id"]:
                        ch_sub = conn.execute(
                            text("SELECT submitted_by, dept_id FROM sup_changes WHERE id = :i"),
                            {"i": step["report_id"]},
                        ).mappings().first()
                        if ch_sub and ch_sub.get("submitted_by"):
                            extra_nt_targets.append(
                                (str(ch_sub["submitted_by"]).strip(), "executor", ch_sub.get("dept_id"))
                            )
                else:
                    exec_exclude = {
                        str(l.get("executor") or "").strip()
                        for l in eff_lines
                        if (not affected_dept_ids or int(l["dept_id"]) in affected_dept_ids)
                        and l.get("executor")
                    }
                if is_silent_leader_proxy:
                    exec_exclude = set(exec_exclude) | {actor}
                _emit_return_notices(
                    conn,
                    task_id=step["task_id"],
                    dept_ids=affected_dept_ids,
                    ref_stage=st,
                    ref_id=step["report_id"],
                    actor=eff_actor,
                    comment=comment,
                    exclude_users=exec_exclude,
                    extra_targets=extra_nt_targets,
                    inspectors_set=inspectors_set,
                    now_iso=now_iso,
                )
            return {"ok": True}

    return JSONResponse({"error": "未知审批操作，仅支持 approve / reject"}, status_code=400)


# ==================== 我的待办（全流程汇聚 + 明确标识 [主办] / [配合]） ====================


def _has_pending_mreport_input(username: str) -> bool:
    if not username:
        return False
    with engine.connect() as conn:
        if not sa.inspect(conn).has_table("sup_mreport_inputs"):
            return False
        hit = conn.execute(
            text(
                "SELECT 1 FROM sup_mreport_inputs"
                " WHERE assignee = :u AND status = 'pending' LIMIT 1"
            ),
            {"u": username},
        ).first()
        return bool(hit)


def _my_todos(name: str, *, time_scope: str = "all") -> list[dict]:
    """统一汇聚当前用户的全部任务待办事项（月报不进待办，由顶栏「月报」直达）：
    1. 1.2 首次下达派单指派（branch_assign，标 is_first_report=True）与首次填报含完成标准（branch_plan，标 is_first_report=True）；
    2. 2.1 周期填报与专责定向发起填报（report_fill）：
       - time_scope='all'：全部已发起/待填 open 填报单立即可见；
       - time_scope='week'：仅当截止时间 period_end <= 本周日（或被退回重提）时推入本周待办，未来截止单不提前催办；
    3. 各环节待我审批（accept_approve 标 is_first_report=True 提醒领导重点核定标准）；
    4. 领导最新要求双推知晓（directive）与退回知晓（return_notice）。
    """
    eff_scope = "week" if str(time_scope or "all").strip().lower() == "week" else "all"
    today_for_todo = today_cn()
    today_iso_todo = today_for_todo.isoformat()
    cur_week_start_iso, cur_week_end_iso = current_natural_period("weekly", today_for_todo)

    def _calc_prev_week_expired(ref_raw, *, prefix: str) -> tuple[bool, int, str]:
        ref_d_str = date_str_cn(ref_raw)
        if not ref_d_str or ref_d_str >= cur_week_start_iso:
            return False, 0, ""
        ref_d = _safe_date(ref_d_str)
        days = max(1, (today_for_todo - ref_d).days) if ref_d else 1
        return True, days, f"{prefix} · 已停留 {days} 天"
    dept_roles_me = _my_dept_roles(name)
    explicit_exec_me, has_exec_branch_me = _has_explicit_executor_role(name)
    is_pure_sys_admin = _is_admin(name) and not (
        _is_inspector(name)
        or _has_leader_role(name)
        or dept_roles_me
        or _my_leader_depts(name)
        or _my_supervisor_depts(name)
        or _has_task_leadership(name)
        or _has_task_execution(name)
        or explicit_exec_me
        or has_exec_branch_me
        or _has_pending_mreport_input(name)
    )
    if is_pure_sys_admin:
        return []

    member_depts = _user_member_depts(name)
    todos: list[dict] = []

    with engine.connect() as conn:
        dept_names = {
            r.id: r.name
            for r in conn.execute(text("SELECT id, name FROM departments")).all()
        }
        cat_info_map = {
            int(c.id): {"code": str(c.code or ""), "name": str(c.name or "")}
            for c in conn.execute(text("SELECT id, code, name FROM sup_categories")).all()
        }
        sd_clause = (
            " AND COALESCE(t.soft_deleted, FALSE) = FALSE"
            if "soft_deleted" in {c["name"] for c in sa.inspect(conn).get_columns("sup_tasks")}
            else ""
        )

        # 1. 1.2 主办派单指派/确认完成标准 + 错派退回重派（v2.5.0 全量取消配合部门线上流转）
        is_insp_me = _is_inspector(name)
        has_ev_tbl = sa.inspect(conn).has_table("sup_branch_events")
        pending_lines = conn.execute(
            text(
                "SELECT d.*, t.code, t.title, t.category_id, t.stage,"
                " t.assign_date AS task_assign_date, t.created_at AS task_created_at,"
                " t.seq_no AS task_seq_no, t.seq AS task_seq"
                " FROM sup_task_depts d"
                " JOIN sup_tasks t ON t.id = d.task_id"
                f" WHERE t.stage != 'archived'{sd_clause}"
                " AND d.kind = 'resp'"
                " AND t.stage = 'pending_accept'"
                " AND d.line_status IN ('pending_assign', 'pending_plan', 'rejected', 'returned_inspector')"
                " ORDER BY d.id DESC"
            )
        ).mappings().all()
        for l in pending_lines:
            dnm = dept_names.get(l["dept_id"], "")
            t_disp = format_display_code(
                {
                    "id": l["task_id"],
                    "seq_no": l["task_seq_no"] or l["task_seq"],
                    "assign_date": l["task_assign_date"],
                    "created_at": l["task_created_at"],
                }
            )
            if l["line_status"] == "pending_assign":
                if (
                    name in line_dept_heads(l, include_org_heads=True, conn=conn)
                    or name == l.get("dept_admin")
                    or l["dept_id"] in dept_roles_me
                ):
                    asg_exp, asg_days, asg_lbl = _calc_prev_week_expired(
                        l["task_created_at"] or l["task_assign_date"], prefix="上周未办"
                    )
                    todos.append(
                        {
                            "kind": "branch_assign",
                            "task_id": l["task_id"],
                            "code": l["code"],
                            "display_code": t_disp,
                            "title": l["title"],
                            "category_id": l["category_id"],
                            "dept_id": l["dept_id"],
                            "dept_name": dnm,
                            "branch_kind": l["kind"],
                            "is_first_report": True,
                            "is_expired": asg_exp,
                            "expired_days": asg_days,
                            "expired_label": asg_lbl,
                        }
                    )
            elif l["kind"] == "resp" and l["line_status"] in ("pending_plan", "rejected"):
                if l.get("executor") == name:
                    is_plan_bounced = bool(l["line_status"] == "rejected")
                    rej_step = None
                    if is_plan_bounced:
                        rej_step = conn.execute(
                            text(
                                "SELECT approver, comment, acted_at FROM sup_steps"
                                " WHERE task_id = :t AND stage = 'accept' AND status = 'rejected'"
                                " AND dept_id = :d ORDER BY id DESC LIMIT 1"
                            ),
                            {"t": l["task_id"], "d": l["dept_id"]},
                        ).mappings().first() or conn.execute(
                            text(
                                "SELECT approver, comment, acted_at FROM sup_steps"
                                " WHERE task_id = :t AND stage = 'accept' AND status = 'rejected'"
                                " AND dept_id IS NULL ORDER BY id DESC LIMIT 1"
                            ),
                            {"t": l["task_id"]},
                        ).mappings().first()
                    plan_ref_ts = (
                        (rej_step["acted_at"] if rej_step and rej_step.get("acted_at") else None)
                        or l["task_created_at"]
                        or l["task_assign_date"]
                    )
                    pl_exp, pl_days, pl_lbl = _calc_prev_week_expired(plan_ref_ts, prefix="上周未办")
                    todos.append(
                        {
                            "kind": "branch_plan",
                            "task_id": l["task_id"],
                            "code": l["code"],
                            "display_code": t_disp,
                            "title": l["title"],
                            "category_id": l["category_id"],
                            "dept_id": l["dept_id"],
                            "dept_name": dnm,
                            "branch_kind": l["kind"],
                            "deadline": l["deadline"] or "",
                            "is_first_report": True,
                            "is_returned": is_plan_bounced,
                            "bounced_comment": (rej_step["comment"] or "") if rej_step else "",
                            "bounced_by": (rej_step["approver"] or "") if rej_step else "",
                            "is_expired": pl_exp,
                            "expired_days": pl_days,
                            "expired_label": pl_lbl,
                        }
                    )
            elif l["line_status"] == "returned_inspector" and is_insp_me:
                ret_cm = ""
                ret_by = ""
                ret_at = None
                if has_ev_tbl:
                    ev_row = conn.execute(
                        text(
                            "SELECT actor, comment, created_at FROM sup_branch_events"
                            " WHERE task_id = :t AND from_dept_id = :d AND action = 'return_inspector'"
                            " ORDER BY id DESC LIMIT 1"
                        ),
                        {"t": l["task_id"], "d": l["dept_id"]},
                    ).mappings().first()
                    if ev_row:
                        ret_cm = ev_row["comment"] or ""
                        ret_by = ev_row["actor"] or ""
                        ret_at = ev_row.get("created_at")
                rt_exp, rt_days, rt_lbl = _calc_prev_week_expired(
                    ret_at or l["task_created_at"], prefix="上周未办"
                )
                todos.append(
                    {
                        "kind": "branch_returned",
                        "task_id": l["task_id"],
                        "code": l["code"],
                        "display_code": t_disp,
                        "title": l["title"],
                        "category_id": l["category_id"],
                        "dept_id": l["dept_id"],
                        "dept_name": dnm,
                        "branch_kind": l["kind"],
                        "bounced_comment": ret_cm,
                        "bounced_by": ret_by,
                        "is_expired": rt_exp,
                        "expired_days": rt_days,
                        "expired_label": rt_lbl,
                    }
                )

        # 2. 2.1 定时周期填报（仅限 active 主办支线的 open 填报单；同支线多期未交合并为单条待办）
        open_reps = conn.execute(
            text(
                "SELECT r.*, t.code, t.title, t.category_id,"
                " t.assign_date AS task_assign_date, t.created_at AS task_created_at,"
                " t.seq_no AS task_seq_no, t.seq AS task_seq,"
                " d.kind AS branch_kind, d.executor, d.score AS branch_score"
                " FROM sup_reports r"
                " JOIN sup_tasks t ON t.id = r.task_id"
                " JOIN sup_task_depts d ON d.task_id = r.task_id AND d.dept_id = r.dept_id"
                f" WHERE r.status = 'open' AND t.stage = 'active'{sd_clause}"
                " AND d.kind = 'resp' AND d.line_status = 'active'"
                " ORDER BY r.id ASC"
            )
        ).mappings().all()
        grouped_open: dict[tuple[int, int], list] = {}
        for rp in open_reps:
            if rp["executor"] == name or (not rp["executor"] and rp["dept_id"] in member_depts):
                grouped_open.setdefault((rp["task_id"], rp["dept_id"]), []).append(rp)
        for (_, _), grp in sorted(grouped_open.items(), key=lambda kv: -kv[1][-1]["id"]):
            primary_rp = grp[0]
            late_cnt = sum(1 for x in grp if x["late"])
            rp_disp = format_display_code(
                {
                    "id": primary_rp["task_id"],
                    "seq_no": primary_rp["task_seq_no"] or primary_rp["task_seq"],
                    "assign_date": primary_rp["task_assign_date"],
                    "created_at": primary_rp["task_created_at"],
                }
            )
            latest_rep_step = conn.execute(
                text(
                    "SELECT status, approver, comment FROM sup_steps"
                    " WHERE task_id = :t AND stage = 'report' AND report_id = :rid"
                    " ORDER BY id DESC LIMIT 1"
                ),
                {"t": primary_rp["task_id"], "rid": primary_rp["id"]},
            ).mappings().first()
            is_rep_bounced = bool(latest_rep_step and latest_rep_step["status"] == "rejected")
            bounced_comment = (latest_rep_step["comment"] or "") if is_rep_bounced else ""
            bounced_by = (latest_rep_step["approver"] or "") if is_rep_bounced else ""
            if not is_rep_bounced and str(primary_rp.get("branch_score") or "") == "未完成":
                is_rep_bounced = True
                comp_step = conn.execute(
                    text(
                        "SELECT approver, comment FROM sup_steps"
                        " WHERE task_id = :t AND stage = 'completion'"
                        " AND status IN ('approved', 'rejected')"
                        " ORDER BY id DESC LIMIT 1"
                    ),
                    {"t": primary_rp["task_id"]},
                ).mappings().first()
                if comp_step:
                    bounced_comment = comp_step["comment"] or "销项评定为「未完成」，请继续整改重提"
                    bounced_by = comp_step["approver"] or ""
                else:
                    bounced_comment = "销项评定为「未完成」，请继续整改重提"
            elif not is_rep_bounced and str(primary_rp.get("branch_score") or "") not in ("优秀", "良好", "合格"):
                comp_rej = conn.execute(
                    text(
                        "SELECT approver, comment, acted_at FROM sup_steps"
                        " WHERE task_id = :t AND stage = 'completion' AND status = 'rejected'"
                        " ORDER BY id DESC LIMIT 1"
                    ),
                    {"t": primary_rp["task_id"]},
                ).mappings().first()
                if comp_rej:
                    last_sub = conn.execute(
                        text(
                            "SELECT MAX(submitted_at) FROM sup_reports"
                            " WHERE task_id = :t AND dept_id = :d AND status != 'voided' AND submitted_at IS NOT NULL"
                        ),
                        {"t": primary_rp["task_id"], "d": primary_rp["dept_id"]},
                    ).scalar()
                    if not last_sub or str(comp_rej.get("acted_at") or "") >= str(last_sub):
                        is_rep_bounced = True
                        bounced_comment = comp_rej["comment"] or "销项环节退回整改重提"
                        bounced_by = comp_rej["approver"] or ""
            pe_iso_str = str(primary_rp.get("period_end") or "").strip()[:10]
            in_week_due = bool(is_rep_bounced or not pe_iso_str or pe_iso_str <= cur_week_end_iso)
            if eff_scope == "week" and not in_week_due:
                continue
            expired_pes = sorted(
                str(x.get("period_end") or "").strip()[:10]
                for x in grp
                if (
                    bool(str(x.get("period_end") or "").strip())
                    and str(x.get("period_end") or "").strip()[:10] < today_iso_todo
                )
                or bool(x.get("late"))
            )
            rep_is_expired = bool(expired_pes)
            rep_exp_days = 0
            rep_exp_label = ""
            if rep_is_expired:
                oldest_pe = next((p for p in expired_pes if p), pe_iso_str)
                pe_d = _safe_date(oldest_pe) if oldest_pe else None
                rep_exp_days = max(1, (today_for_todo - pe_d).days) if pe_d else 1
                if oldest_pe and oldest_pe < cur_week_start_iso:
                    rep_exp_label = f"上周未办 · 原截止 {oldest_pe[5:]}"
                elif oldest_pe:
                    rep_exp_label = f"已过期 · 截止 {oldest_pe[5:]}"
                else:
                    rep_exp_label = f"已过期 · 逾期 {rep_exp_days} 天"
            todos.append(
                {
                    "kind": "report_fill",
                    "task_id": primary_rp["task_id"],
                    "code": primary_rp["code"],
                    "display_code": rp_disp,
                    "title": primary_rp["title"],
                    "category_id": primary_rp["category_id"],
                    "report_id": primary_rp["id"],
                    "period_end": primary_rp["period_end"],
                    "in_week_due": in_week_due,
                    "late": bool(late_cnt > 0 or rep_is_expired),
                    "late_count": max(late_cnt, 1 if rep_is_expired else 0),
                    "periods_count": len(grp),
                    "is_expired": rep_is_expired,
                    "expired_days": rep_exp_days,
                    "expired_label": rep_exp_label,
                    "is_returned": is_rep_bounced,
                    "bounced_comment": bounced_comment,
                    "bounced_by": bounced_by,
                    "open_reports": [
                        {
                            "id": x["id"],
                            "period_kind": x["period_kind"],
                            "period_start": x["period_start"],
                            "period_end": x["period_end"],
                            "late": bool(x["late"]),
                        }
                        for x in grp
                    ],
                    "dept_id": primary_rp["dept_id"],
                    "dept_name": dept_names.get(primary_rp["dept_id"], ""),
                    "branch_kind": primary_rp["branch_kind"],
                }
            )

        # 补充检测：常规周期任务（非年度目标 NDMB）在当前自然周期内尚无记录时推入「待我办理」；
        # 年度目标任务（NDMB）默认按季不强催，由专责按需勾选「发起填报」生成 open 单触发待办。
        today_d = today_cn()
        my_active_lines = conn.execute(
            text(
                "SELECT d.task_id, d.dept_id, d.kind AS branch_kind, d.freq, d.executor,"
                " t.code, t.title, t.category_id,"
                " t.assign_date AS task_assign_date, t.created_at AS task_created_at,"
                " t.seq_no AS task_seq_no, t.seq AS task_seq"
                " FROM sup_task_depts d"
                " JOIN sup_tasks t ON t.id = d.task_id"
                f" WHERE t.stage = 'active'{sd_clause} AND d.kind = 'resp' AND d.line_status = 'active'"
                " AND NOT EXISTS ("
                "   SELECT 1 FROM sup_steps s"
                "   WHERE s.task_id = t.id AND s.stage = 'completion'"
                "   AND s.status IN ('active', 'pending')"
                " )"
                " ORDER BY d.id DESC"
            )
        ).mappings().all()
        for al in my_active_lines:
            c_meta = cat_info_map.get(int(al["category_id"] or 0)) or {}
            if c_meta.get("code") == "NDMB":
                continue
            key = (al["task_id"], al["dept_id"])
            if key in grouped_open:
                continue
            if not (al["executor"] == name or (not al["executor"] and al["dept_id"] in member_depts)):
                continue
            freq = al["freq"] if al["freq"] in VALID_FREQS else "weekly"
            p_start, p_end = period_bounds_for_date(freq, today_d)
            has_covered = conn.execute(
                text(
                    "SELECT 1 FROM sup_reports"
                    " WHERE task_id = :t AND dept_id = :d AND status != 'voided'"
                    " AND ("
                    "   status = 'flow'"
                    "   OR (status = 'open' AND period_start <= :e AND period_end >= :s)"
                    "   OR ("
                    "     submitted_at IS NOT NULL"
                    "     AND ("
                    "       (period_start >= :s AND period_start <= :e)"
                    "       OR (SUBSTR(submitted_at, 1, 10) >= :s AND SUBSTR(submitted_at, 1, 10) <= :e)"
                    "     )"
                    "   )"
                    " )"
                    " LIMIT 1"
                ),
                {"t": al["task_id"], "d": al["dept_id"], "s": p_start, "e": p_end},
            ).first()
            if has_covered:
                continue
            al_disp = format_display_code(
                {
                    "id": al["task_id"],
                    "seq_no": al["task_seq_no"] or al["task_seq"],
                    "assign_date": al["task_assign_date"],
                    "created_at": al["task_created_at"],
                }
            )
            todos.append(
                {
                    "kind": "report_fill",
                    "task_id": al["task_id"],
                    "code": al["code"],
                    "display_code": al_disp,
                    "title": al["title"],
                    "category_id": al["category_id"],
                    "report_id": None,
                    "period_kind": freq,
                    "period_start": p_start,
                    "period_end": p_end,
                    "late": False,
                    "late_count": 0,
                    "periods_count": 1,
                    "open_reports": [],
                    "dept_id": al["dept_id"],
                    "dept_name": dept_names.get(al["dept_id"], ""),
                    "branch_kind": al["branch_kind"],
                }
            )

        # 3. 各阶段轮到本人审批的节点（排除已归档与已软删除任务；联查待批填报单以展示最新待审进度与摘要）
        active_steps = conn.execute(
            text(
                "SELECT s.*, t.code, t.title, t.category_id,"
                " t.assign_date AS task_assign_date, t.created_at AS task_created_at,"
                " t.seq_no AS task_seq_no, t.seq AS task_seq,"
                " d.kind AS branch_kind,"
                " COALESCE(r.progress_pct, d.progress_pct) AS progress_pct,"
                " COALESCE(NULLIF(r.progress_note, ''), d.progress_note) AS progress_note,"
                " COALESCE(NULLIF(r.report_status, ''), d.report_status) AS report_status,"
                " COALESCE(NULLIF(d.standard, ''), NULLIF(d.accept_criteria, ''), t.accept_criteria, '') AS branch_standard"
                " FROM sup_steps s"
                " JOIN sup_tasks t ON t.id = s.task_id"
                " LEFT JOIN sup_task_depts d ON d.task_id = s.task_id AND d.dept_id = s.dept_id"
                " LEFT JOIN sup_reports r ON s.stage = 'report' AND r.id = s.report_id"
                f" WHERE s.approver = :u AND s.status = 'active' AND s.kind = 'approve' AND t.stage != 'archived'{sd_clause}"
                " ORDER BY s.id DESC"
            ),
            {"u": name},
        ).mappings().all()
        stage_to_kind = {
            "accept": "accept_approve",
            "report": "report_approve",
            "completion": "completion_approve",
            "change": "change_approve",
            "assess": "assess_approve",
        }
        for s in active_steps:
            has_later = False
            if s["stage"] == "completion":
                has_later = bool(
                    conn.execute(
                        text(
                            "SELECT 1 FROM sup_steps"
                            " WHERE task_id = :t AND stage = 'completion'"
                            " AND round = :r AND step_no > :n"
                            " AND status = 'pending' LIMIT 1"
                        ),
                        {"t": s["task_id"], "r": s["round"], "n": s["step_no"]},
                    ).first()
                )
            st_disp = format_display_code(
                {
                    "id": s["task_id"],
                    "seq_no": s["task_seq_no"] or s["task_seq"],
                    "assign_date": s["task_assign_date"],
                    "created_at": s["task_created_at"],
                }
            )
            todos.append(
                {
                    "kind": stage_to_kind.get(s["stage"], "report_approve"),
                    "task_id": s["task_id"],
                    "code": s["code"],
                    "display_code": st_disp,
                    "title": s["title"],
                    "category_id": s["category_id"],
                    "step_id": s["id"],
                    "stage": s["stage"],
                    "step_group": s["step_group"],
                    "role": s["role"],
                    "dept_id": s["dept_id"],
                    "dept_name": dept_names.get(s["dept_id"], "") if s["dept_id"] else "全单汇总",
                    "branch_kind": s["branch_kind"] if s["dept_id"] else None,
                    "progress_pct": s.get("progress_pct"),
                    "progress_note": str(s.get("progress_note") or ""),
                    "report_status": str(s.get("report_status") or ""),
                    "branch_standard": str(s.get("branch_standard") or ""),
                    "is_first_report": bool(s["stage"] == "accept"),
                    "score_required": bool(s["stage"] == "completion" and not has_later),
                    **(
                        lambda _res: {
                            "is_expired": _res[0],
                            "expired_days": _res[1],
                            "expired_label": _res[2],
                        }
                    )(
                        _calc_prev_week_expired(
                            s.get("activated_at") or s.get("created_at"),
                            prefix="上周遗留待审",
                        )
                    ),
                }
            )

        # 4. 领导最新要求双推待知晓
        unacked_dirs = conn.execute(
            text(
                "SELECT d.id AS directive_id, d.task_id, d.author, d.role AS author_role,"
                " d.text, d.created_at, dt.target_role, t.code, t.title, t.category_id,"
                " t.assign_date AS task_assign_date, t.created_at AS task_created_at,"
                " t.seq_no AS task_seq_no, t.seq AS task_seq"
                " FROM sup_directive_targets dt"
                " JOIN sup_directives d ON d.id = dt.directive_id"
                " JOIN sup_tasks t ON t.id = d.task_id"
                f" WHERE dt.username = :u AND dt.acked_at IS NULL{sd_clause}"
                " ORDER BY d.id DESC"
            ),
            {"u": name},
        ).mappings().all()
        for ud in unacked_dirs:
            b_kind = conn.execute(
                text(
                    "SELECT kind FROM sup_task_depts"
                    " WHERE task_id = :t AND executor = :u LIMIT 1"
                ),
                {"t": ud["task_id"], "u": name},
            ).scalar()
            ud_disp = format_display_code(
                {
                    "id": ud["task_id"],
                    "seq_no": ud["task_seq_no"] or ud["task_seq"],
                    "assign_date": ud["task_assign_date"],
                    "created_at": ud["task_created_at"],
                }
            )
            todos.append(
                {
                    "kind": "directive",
                    "task_id": ud["task_id"],
                    "code": ud["code"],
                    "display_code": ud_disp,
                    "title": ud["title"],
                    "category_id": ud["category_id"],
                    "directive_id": ud["directive_id"],
                    "author": ud["author"],
                    "text": ud["text"],
                    "note": ud["text"],
                    "target_role": ud["target_role"],
                    "branch_kind": b_kind or None,
                }
            )

        # 4b. 任务退回全链路知晓提醒（部门工作台负责人与管理员、牵头领导、督办专责）
        if sa.inspect(conn).has_table("sup_task_notices"):
            unacked_nts = conn.execute(
                text(
                    "SELECT n.*, t.code, t.title, t.category_id,"
                    " t.assign_date AS task_assign_date, t.created_at AS task_created_at,"
                    " t.seq_no AS task_seq_no, t.seq AS task_seq"
                    " FROM sup_task_notices n"
                    " JOIN sup_tasks t ON t.id = n.task_id"
                    f" WHERE n.target_username = :u AND n.acked_at IS NULL{sd_clause}"
                    " ORDER BY n.id DESC"
                ),
                {"u": name},
            ).mappings().all()
            for nt in unacked_nts:
                nt_disp = format_display_code(
                    {
                        "id": nt["task_id"],
                        "seq_no": nt["task_seq_no"] or nt["task_seq"],
                        "assign_date": nt["task_assign_date"],
                        "created_at": nt["task_created_at"],
                    }
                )
                act_u = str(nt.get("actor") or "")
                rs = str(nt.get("ref_stage") or "")
                todos.append(
                    {
                        "kind": "return_notice",
                        "notice_id": nt["id"],
                        "task_id": nt["task_id"],
                        "code": nt["code"],
                        "display_code": nt_disp,
                        "title": nt["title"],
                        "category_id": nt["category_id"],
                        "dept_id": nt.get("dept_id"),
                        "dept_name": dept_names.get(nt["dept_id"], "") if nt.get("dept_id") else "",
                        "ref_stage": rs,
                        "ref_stage_label": RETURN_STAGE_LABELS.get(rs, "任务退回"),
                        "actor": act_u,
                        "actor_name": act_u,
                        "comment": nt.get("comment") or "",
                        "bounced_comment": nt.get("comment") or "",
                        "bounced_by": act_u,
                        "target_role": nt.get("target_role") or "",
                        "created_at": str(nt.get("created_at") or ""),
                        "branch_kind": None,
                    }
                )

        # 5. v2.5.8：月报发起填写彻底不进入待办（由顶栏「月报」直达协同填报）
        # 统一补齐类别元数据与可批量处理标记（供三层树抽屉使用）
        batch_ok_kinds = frozenset(
            {"accept_approve", "report_approve", "change_approve", "assess_approve", "directive", "return_notice"}
        )
        for td in todos:
            c_info = cat_info_map.get(int(td.get("category_id") or 0)) or {}
            td.setdefault("category_code", c_info.get("code") or "")
            td.setdefault("category_name", c_info.get("name") or "未分类")
            td.setdefault("is_expired", False)
            td.setdefault("expired_days", 0)
            td.setdefault("expired_label", "")
            td["batch_handleable"] = bool(
                td.get("kind") in batch_ok_kinds and not td.get("score_required")
            )
            if "branch_label" not in td:
                if td.get("branch_kind") == "resp":
                    td["branch_label"] = "主办"
                else:
                    td["branch_label"] = "通用"

    if any(td.get("kind") == "return_notice" for td in todos):
        rnames_nt = _real_names_map()
        for td in todos:
            if td.get("kind") == "return_notice":
                act_u = str(td.get("actor") or "")
                td["actor_name"] = rnames_nt.get(act_u, act_u)

    # 已过期（上周及更早遗留未办）任务自动置顶，按逾期/停留天数降序，同级保持原有顺序
    todos.sort(
        key=lambda td: (0 if td.get("is_expired") else 1, -int(td.get("expired_days") or 0))
    )
    return todos


def sup_todos(request: Request):
    name, err = _require_user(request)
    if err:
        return err
    raw_ts = (request.query_params.get("time_scope") or "week").strip().lower()
    ts = "all" if raw_ts == "all" else "week"
    all_items = _my_todos(name, time_scope="all")
    week_items = [
        td for td in all_items if td.get("kind") != "report_fill" or td.get("in_week_due", True)
    ]
    items = all_items if ts == "all" else week_items

    def _uniq_cnt(lst: list[dict], *, expired_only: bool = False) -> int:
        filt = [td for td in lst if (not expired_only or td.get("is_expired"))]
        u_tids = {int(td["task_id"]) for td in filt if td.get("task_id") is not None}
        non_t = sum(1 for td in filt if td.get("task_id") is None)
        return len(u_tids) + non_t

    return {
        "todos": items,
        "week_todos": week_items,
        "all_todos": all_items,
        "time_scope": ts,
        "todo_task_count": _uniq_cnt(items),
        "todo_item_count": len(items),
        "week_todo_task_count": _uniq_cnt(week_items),
        "all_todo_task_count": _uniq_cnt(all_items),
        "expired_todo_task_count": _uniq_cnt(items, expired_only=True),
        "week_expired_todo_task_count": _uniq_cnt(week_items, expired_only=True),
        "all_expired_todo_task_count": _uniq_cnt(all_items, expired_only=True),
    }


# ==================== 1.1 文档/Excel 台账上传解析与幂等回导确认 ====================


def _build_user_alias_lookup() -> dict[str, str]:
    """构建「真实姓名 / 账号 → username」映射（融合底座实名名录与督办成员表 display_name），支持台账 Excel 回导解析。"""
    lookup: dict[str, str] = {}
    for un, rn in _real_names_map().items():
        clean_u = str(un or "").strip()
        clean_rn = str(rn or "").strip()
        if clean_u:
            lookup[clean_u] = clean_u
        if clean_rn and clean_u and clean_rn not in lookup:
            lookup[clean_rn] = clean_u
    return lookup


def _resolve_sheet_users(raw_text: str, user_lookup: dict[str, str]) -> list[str]:
    tokens = [
        re.sub(r"[（(].*?[)）]$", "", t).strip()
        for t in re.split(r"[/,，、；;\s]+", str(raw_text or "").strip())
        if t.strip()
    ]
    out: list[str] = []
    for tok in tokens:
        if not tok:
            continue
        mapped = user_lookup.get(tok, tok)
        if mapped and mapped not in out:
            out.append(mapped)
    return out


def _extract_structured_sheet_candidates(
    sheets: list[dict],
    org_depts: list[dict],
    custom_fields: list[dict] | None = None,
) -> list[dict]:
    """当上传的是标准督办台账 Excel（如平台导出的台账回导）时，按精确列名提取行数据（绝不编造默认部门或默认日期）。"""
    cands: list[dict] = []
    user_lookup = _build_user_alias_lookup()
    cf_list = [cf for cf in (custom_fields or []) if isinstance(cf, dict) and cf.get("key")]
    for sh in sheets or []:
        headers = [str(h or "").strip() for h in (sh.get("headers") or [])]
        if not headers:
            continue

        def _col(*keys, _hdrs=headers) -> int:
            exact = next((i for i, h in enumerate(_hdrs) if h in keys), -1)
            if exact >= 0:
                return exact
            return next(
                (i for i, h in enumerate(_hdrs) if any(k and k in h for k in keys)),
                -1,
            )

        idx_code = _col("任务编号")
        idx_cat = _col("任务类别")
        idx_item_seq = _col("任务序号")
        idx_decomp = _col("重点工作任务分解（完成标准）", "重点工作任务分解", "完成标准")
        idx_req = _col("工作要求（任务名称）", "工作要求")
        idx_task_name = _col("任务名称（一级分类）", "任务名称")
        idx_sub_metric = _col("分项指标（二级分类）", "分项指标")
        idx_exec = _col("执行人", "经办人", "具体执行人")
        idx_freq = _col("反馈频率", "汇报频率")

        idx_primary_title = _col("任务内容", "工作事项", "重点任务", "督办事项", "落地举措", "具体事项")
        if idx_primary_title < 0:
            idx_work_task = next(
                (
                    i
                    for i, h in enumerate(headers)
                    if h == "工作任务" or ("工作任务" in h and i != idx_decomp)
                ),
                -1,
            )
        else:
            idx_work_task = -1

        has_body_title_col = (
            idx_primary_title >= 0
            or idx_decomp >= 0
            or idx_req >= 0
            or idx_work_task >= 0
        )
        if not has_body_title_col and idx_task_name < 0:
            continue

        idx_l1 = _col("Ⅰ级分类", "一级分类", "I级分类")
        if idx_l1 < 0 and idx_task_name >= 0 and has_body_title_col:
            idx_l1 = idx_task_name
        idx_l2 = _col("Ⅱ级分类", "二级分类", "II级分类")
        if idx_l2 < 0 and idx_sub_metric >= 0:
            idx_l2 = idx_sub_metric
        idx_l3 = _col("Ⅲ级分类", "三级分类", "III级分类")
        idx_issue = _col("任务下达领导", "下达领导")
        idx_lead = _col("牵头领导", "分管/牵头领导", "分管领导")
        idx_resp = _col(
            "责任部门",
            "主办/牵头部门（中心）",
            "责任部门（中心）",
            "主办部门",
            "牵头部门",
            "主办单位",
            "责任单位",
            "牵头单位",
            "主办处室",
        )
        idx_coop = _col(
            "配合部门",
            "会办/配合部门（中心）",
            "协办部门",
            "会办部门",
            "协办单位",
            "配合单位",
            "会办单位",
            "协办处室",
            "配合处室",
        )
        idx_assign = _col("交办时间", "下达时间", "印发日期")
        idx_dl = _col("完成时限", "截止日期", "计划完成时间", "要求时限", "办理时限")
        idx_prog = _col("执行情况", "完成情况", "工作进展", "进展情况")
        idx_status = _col("完成状态")
        idx_pct = _col("形象进度(%)", "形象进度")
        idx_comp_date = next(
            (i for i, h in enumerate(headers) if h in ("实际完成时间", "完成时间", "销项时间", "办结时间")),
            -1,
        )
        if idx_comp_date < 0:
            idx_comp_date = next(
                (
                    i
                    for i, h in enumerate(headers)
                    if ("实际完成时间" in h or "完成时间" in h)
                    and not any(ex in h for ex in ("计划", "要求", "填写", "办理"))
                ),
                -1,
            )
        idx_rm = _col("备注")
        idx_inc = _col("是否纳入督办", "纳入督办")

        cf_col_map: list[tuple[str, int]] = []
        for cf in cf_list:
            cf_key = str(cf["key"]).strip()
            cf_lbl = str(cf.get("label") or "").strip()
            c_idx = _col(*(x for x in (cf_lbl, cf_key) if x))
            if c_idx >= 0:
                cf_col_map.append((cf_key, c_idx))

        present_cols: list[str] = []
        if idx_l1 >= 0:
            present_cols.append("l1_name")
        if idx_l2 >= 0:
            present_cols.append("l2_name")
        if idx_l3 >= 0:
            present_cols.append("l3_name")
        if idx_issue >= 0:
            present_cols.append("issue_leaders")
        if idx_lead >= 0:
            present_cols.append("lead_leaders")
        if idx_resp >= 0:
            present_cols.append("resp_depts")
        if idx_coop >= 0:
            present_cols.append("coop_depts")
        if idx_assign >= 0:
            present_cols.append("assign_date")
        if idx_dl >= 0:
            present_cols.append("deadline")
        if idx_prog >= 0:
            present_cols.append("progress_note")
        if idx_status >= 0:
            present_cols.append("report_status")
        if idx_pct >= 0:
            present_cols.append("progress_pct")
        if idx_comp_date >= 0:
            present_cols.append("completed_date")
        if idx_rm >= 0:
            present_cols.append("remark")
        if idx_inc >= 0:
            present_cols.append("included")

        row_nums = sh.get("row_numbers") or []
        if cf_col_map or row_nums:
            present_cols.append("extra")

        for row_pos, row in enumerate(sh.get("rows") or []):
            def _val(idx: int, _row=row) -> str:
                return str(_row[idx] if 0 <= idx < len(_row) and _row[idx] is not None else "").strip()

            if idx_req >= 0 and idx_decomp >= 0:
                # 标准 14 列映射：「工作要求（任务名称）」-> title，「重点工作任务分解（完成标准）」-> standard
                title = _val(idx_req) or _val(idx_decomp)
                std_cell = _val(idx_decomp)
            elif idx_primary_title >= 0:
                title = _val(idx_primary_title)
                std_cell = _val(idx_decomp) if idx_decomp >= 0 else ""
            elif idx_decomp >= 0:
                title = _val(idx_decomp)
                std_cell = ""
            elif idx_req >= 0:
                title = _val(idx_req)
                std_cell = ""
            elif idx_work_task >= 0:
                title = _val(idx_work_task)
                std_cell = ""
            else:
                title = _val(idx_task_name)
                std_cell = ""
            if not title:
                continue
            code_val = _val(idx_code)
            cat_name_val = _val(idx_cat)
            item_seq_val = _val(idx_item_seq) if idx_item_seq >= 0 else ""

            raw_resp_cell = _val(idx_resp)
            resp_ids, bad_resp = resolve_dept_names([raw_resp_cell] if raw_resp_cell else [], org_depts)

            raw_coop_cell = _val(idx_coop)
            coop_ids, bad_coop = resolve_dept_names([raw_coop_cell] if raw_coop_cell else [], org_depts)

            issue_leaders = _resolve_sheet_users(_val(idx_issue), user_lookup) if idx_issue >= 0 else []
            lead_leaders = _resolve_sheet_users(_val(idx_lead), user_lookup) if idx_lead >= 0 else []
            exec_users = _resolve_sheet_users(_val(idx_exec), user_lookup) if idx_exec >= 0 else []
            paired_branch_leaders, pair_warn = pair_leaders_with_depts(lead_leaders, resp_ids)
            if not lead_leaders and resp_ids and idx_lead < 0:
                dept_ldr_map = {
                    d["id"]: d.get("roles", {}).get("leader")
                    for d in org_depts
                    if d.get("roles", {}).get("leader")
                }
                for r_did in resp_ids:
                    ldr = dept_ldr_map.get(r_did)
                    if ldr and ldr not in lead_leaders:
                        lead_leaders.append(ldr)

            ad_norm = normalize_flex_date(_val(idx_assign), default_today=not bool(code_val))
            dl_norm = normalize_flex_date(_val(idx_dl), default_today=False)
            raw_fq_cell = _val(idx_freq) if idx_freq >= 0 else ""
            freq_map = {"按周": "weekly", "周": "weekly", "weekly": "weekly", "按月": "monthly", "月": "monthly", "monthly": "monthly", "按季": "quarterly", "季": "quarterly", "按季度": "quarterly", "quarterly": "quarterly"}
            cand_freq = freq_map.get(raw_fq_cell.lower(), freq_map.get(raw_fq_cell, ""))
            branch_cfgs_sheet: dict[str, dict] = {}
            for di, r_did in enumerate(resp_ids):
                bc_item: dict = {}
                if std_cell:
                    bc_item["standard"] = std_cell
                if dl_norm:
                    bc_item["deadline"] = dl_norm
                if cand_freq:
                    bc_item["freq"] = cand_freq
                if r_did in paired_branch_leaders:
                    bc_item["lead_leaders"] = paired_branch_leaders[r_did]
                if exec_users:
                    ex_pick = exec_users[di] if di < len(exec_users) else (exec_users[0] if len(exec_users) == 1 else "")
                    if ex_pick:
                        bc_item["executor"] = ex_pick
                if bc_item:
                    branch_cfgs_sheet[str(r_did)] = bc_item
            inc_raw = _val(idx_inc)
            included = False if inc_raw in ("否", "0", "false", "False", "未纳入") else True

            prog_note = _val(idx_prog) if idx_prog >= 0 else ""
            if prog_note in ("不填", "无需填写"):
                prog_note = ""

            rep_status = _val(idx_status) if idx_status >= 0 else ""
            pct_val: float | None = None
            if rep_status:
                m_sp = _STATUS_PCT.match(rep_status)
                if m_sp:
                    rep_status = m_sp.group(1)
                    if m_sp.group(2):
                        try:
                            pct_val = round(float(m_sp.group(2)), 1)
                        except ValueError:
                            pct_val = None
            if rep_status == "已销项":
                rep_status = "已完成"

            if idx_pct >= 0:
                pct_raw = _val(idx_pct).rstrip("%").strip()
                if pct_raw:
                    try:
                        pv = float(pct_raw)
                        if 0 <= pv <= 100:
                            pct_val = round(pv, 1)
                    except ValueError:
                        pass

            cd_raw = _val(idx_comp_date)[:10] if idx_comp_date >= 0 else ""
            comp_date = cd_raw if (cd_raw and _safe_date(cd_raw)) else ""

            extra_vals: dict = {}
            for cf_key, c_idx in cf_col_map:
                cv = _val(c_idx)
                if cv != "":
                    extra_vals[cf_key] = cv
            if row_pos < len(row_nums) and row_nums[row_pos] is not None:
                extra_vals["_source_row"] = int(row_nums[row_pos])

            id_to_name = {d["id"]: d["name"] for d in org_depts}
            clean_coop_ids = [d for d in coop_ids if d not in resp_ids]
            l1_v, l2_v, l3_v = _val(idx_l1), _val(idx_l2), _val(idx_l3)
            cands.append(
                {
                    "code": code_val,
                    "category_name": cat_name_val,
                    "item_seq": item_seq_val,
                    "title": title,
                    "standard": std_cell,
                    "accept_criteria": std_cell,
                    "l1_name": l1_v,
                    "l2_name": l2_v,
                    "l3_name": l3_v,
                    "l1_cat": l1_v,
                    "l2_cat": l2_v,
                    "l3_cat": l3_v,
                    "issue_leaders": issue_leaders,
                    "lead_leaders": lead_leaders,
                    "branch_leaders": {str(k): v for k, v in paired_branch_leaders.items()},
                    "branch_configs": branch_cfgs_sheet,
                    "leader_pair_warning": pair_warn or "",
                    "executor": exec_users[0] if exec_users else "",
                    "executors": exec_users,
                    "feedback_freq": cand_freq,
                    "resp_dept_ids": resp_ids,
                    "coop_dept_ids": clean_coop_ids,
                    "dept_names": [id_to_name[d] for d in resp_ids if d in id_to_name],
                    "assist_names": [id_to_name[d] for d in clean_coop_ids if d in id_to_name],
                    "unresolved_resp_depts": bad_resp,
                    "unresolved_coop_depts": bad_coop,
                    "assign_date": ad_norm,
                    "deadline": dl_norm,
                    "progress_note": prog_note,
                    "report_status": rep_status,
                    "progress_pct": pct_val,
                    "completed_date": comp_date,
                    "included": included,
                    "remark": _val(idx_rm),
                    "extra": extra_vals,
                    "_present_fields": list(present_cols),
                }
            )
    return cands


async def sup_import_create(request: Request):
    """上传周月会纪要（Word/PDF/OFD/扫描件）、领导批示件、重点任务台账（Excel），或接收跨场景智能会议纪要定稿正文。"""
    actor, err = _require_inspector(request)
    if err:
        return err
    cl_err = check_content_length_limit(request, label="导入文件")
    if cl_err is not None:
        return cl_err

    ctype = (request.headers.get("content-type") or "").lower()
    raw_text_override: str | None = None
    f = None
    fname = "import_file"
    raw_cat_id = None

    if "application/json" in ctype:
        try:
            body = await request.json()
        except Exception:
            body = {}
        if not isinstance(body, dict):
            return JSONResponse({"error": "请求体须为 JSON 对象"}, status_code=400)
        raw_cat_id = body.get("category_id")
        raw_text_override = str(body.get("text") or body.get("content") or body.get("minutes") or "").strip()
        fname = sanitize_filename(body.get("filename") or body.get("title") or "智能会议纪要定稿.md", "minutes_intent.md")
        if not fname.lower().endswith((".md", ".txt", ".docx", ".pdf", ".ofd")):
            fname = f"{fname}.md"
        if not raw_text_override:
            return JSONResponse({"error": "纪要文本内容不能为空"}, status_code=400)
    else:
        form = await request.form()
        raw_cat_id = form.get("category_id")
        f = form.get("file")
        form_text = str(form.get("text") or "").strip()
        if f is None or not getattr(f, "filename", ""):
            if form_text:
                raw_text_override = form_text
                fname = sanitize_filename(form.get("filename") or "智能会议纪要定稿.md", "minutes_intent.md")
            else:
                return JSONResponse({"error": "请上传文件或填入纪要正文"}, status_code=400)
        else:
            fname = sanitize_filename(f.filename, "import_file")

    try:
        cat_id = int(raw_cat_id)
    except (TypeError, ValueError):
        return JSONResponse({"error": "请选择导入目标任务类别"}, status_code=400)

    if raw_text_override is not None:
        size_err = check_bytes_limit(raw_text_override.encode("utf-8"), label="纪要正文")
        if size_err is not None:
            return size_err
        kind, source = "doc", "upload"
        data = b""
    elif is_doc_name(fname):
        kind, source = "doc", "upload"
        data, size_err = await read_upload_bounded(f, label="导入文件")
        if size_err is not None:
            return size_err
    elif fname.lower().endswith((".xlsx", ".xlsm")):
        kind, source = "sheet", "sheet"
        data, size_err = await read_upload_bounded(f, label="导入台账 Excel")
        if size_err is not None:
            return size_err
    else:
        return JSONResponse(
            {"error": "不支持的文件格式，请上传 .doc / .docx / .pdf / .ofd 纪要批示件或 .xlsx 台账"},
            status_code=400,
        )

    org = _org_map()
    with engine.connect() as conn:
        cat = get_category_row(conn, cat_id)
    if not cat or not cat["enabled"]:
        return JSONResponse({"error": "任务类别不存在或已停用"}, status_code=400)
    if source not in (cat["config"].get("sources") or ["upload", "sheet", "manual"]):
        return JSONResponse({"error": f"当前任务类别未开启 {source} 导入通道"}, status_code=403)

    auto_cands: list[dict] = []
    if kind == "doc":
        if raw_text_override is not None:
            text_body = clean_extracted_text(raw_text_override)
            if not text_body:
                return JSONResponse({"error": "纪要正文去噪后无有效文字，请补充内容后重试"}, status_code=422)
        else:
            try:
                text_body = await asyncio.to_thread(extract_text, fname, data)
            except VisionOCRUnavailableError as exc:
                return JSONResponse({"error": str(exc)}, status_code=503)
            except NoTextExtracted:
                return JSONResponse(
                    {
                        "error": (
                            "未能从文件中提取出有效文本内容（可能为纯图片/扫描件且平台外部视觉 OCR 未启用），"
                            "请检查平台视觉识别服务或上传含文字层的文档"
                        )
                    },
                    status_code=422,
                )
            except Exception as exc:
                return JSONResponse(
                    {"error": f"文档解析失败：{exc}"},
                    status_code=400,
                )
        normalized = {"kind": "doc", "text": text_body}
    else:
        try:
            sheets = await asyncio.to_thread(normalize_xlsx, data)
        except Exception as exc:
            return JSONResponse({"error": f"Excel 表格读取失败：{exc}"}, status_code=400)
        if not sheets:
            return JSONResponse({"error": "Excel 文件中未发现有效数据表"}, status_code=400)
        normalized = sheets
        all_cf: list[dict] = list(cat["config"].get("custom_fields") or [])
        with engine.connect() as conn:
            for cr in conn.execute(text("SELECT config, in_cockpit_chart FROM sup_categories")).mappings().all():
                cfg_other = _jload_dict(cr["config"])
                for cf_item in (cfg_other.get("custom_fields") or []):
                    if isinstance(cf_item, dict) and cf_item.get("key") and not any(x.get("key") == cf_item["key"] for x in all_cf):
                        all_cf.append(cf_item)
        auto_cands = _extract_structured_sheet_candidates(sheets, org["departments"], all_cf)
        sheet_default_fq = (
            "quarterly"
            if is_annual_direct_active_category(cat)
            else str((cat or {}).get("config", {}).get("default_freq") or "weekly")
        )
        for ac in auto_cands:
            if not ac.get("feedback_freq"):
                ac["feedback_freq"] = sheet_default_fq

    init_status = "candidates" if auto_cands else "pending"
    raw_xlsx_b64 = (
        base64.b64encode(data).decode("ascii")
        if kind == "sheet" and data and len(data) <= 5 * 1024 * 1024
        else None
    )
    with engine.begin() as conn:
        imp_cols = {c["name"] for c in sa.inspect(conn).get_columns("sup_imports")}
        ins_cols = [
            "category_id",
            "created_by",
            "filename",
            "normalized",
            "candidates",
            "status",
            "created_at",
        ]
        ins_params: dict = {
            "category_id": cat_id,
            "created_by": actor,
            "filename": fname,
            "normalized": json.dumps(normalized, ensure_ascii=False),
            "candidates": json.dumps(auto_cands, ensure_ascii=False) if auto_cands else None,
            "status": init_status,
            "created_at": _now_iso(),
        }
        if "raw_xlsx_b64" in imp_cols and raw_xlsx_b64 is not None:
            ins_cols.append("raw_xlsx_b64")
            ins_params["raw_xlsx_b64"] = raw_xlsx_b64
        iid = conn.execute(
            text(
                f"INSERT INTO sup_imports ({', '.join(ins_cols)})"
                f" VALUES ({', '.join(':' + c for c in ins_cols)}) RETURNING id"
            ),
            ins_params,
        ).scalar()

    out = {
        "id": iid,
        "kind": kind,
        "status": init_status,
        "candidates": auto_cands,
    }
    if kind == "doc":
        out["text"] = normalized["text"]
    else:
        out["sheets"] = normalized
    return JSONResponse(out, status_code=201)


def _get_import(conn, import_id: int, actor: str):
    if _is_inspector(actor):
        return conn.execute(
            text("SELECT * FROM sup_imports WHERE id = :i"),
            {"i": import_id},
        ).mappings().first()
    return conn.execute(
        text("SELECT * FROM sup_imports WHERE id = :i AND created_by = :u"),
        {"i": import_id, "u": actor},
    ).mappings().first()


def sup_import_list(request: Request):
    actor, err = _require_inspector(request)
    if err:
        return err
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, category_id, created_by, filename, candidates, status, created_at"
                " FROM sup_imports ORDER BY id DESC"
            ),
        ).mappings().all()
        cats = {
            r["id"]: r["name"]
            for r in conn.execute(text("SELECT id, name FROM sup_categories")).mappings().all()
        }
    out = []
    for r in rows:
        cands = _jload_list(r["candidates"]) if r["status"] in ("pending", "candidates") else []
        out.append(
            {
                "id": r["id"],
                "category_id": r["category_id"],
                "category_name": cats.get(r["category_id"], ""),
                "created_by": r["created_by"] or "",
                "filename": r["filename"],
                "status": r["status"],
                "created_at": r["created_at"],
                "candidate_count": len(cands),
                "candidates": [
                    {
                        "title": str(c.get("title") or "").strip(),
                        "l1_name": c.get("l1_name") or "",
                        "l2_name": c.get("l2_name") or "",
                        "deadline": c.get("deadline") or "",
                    }
                    for c in cands
                ],
            }
        )
    return {"imports": out}


def sup_import_detail(import_id: int, request: Request):
    actor, err = _require_inspector(request)
    if err:
        return err
    with engine.connect() as conn:
        r = _get_import(conn, import_id, actor)
        if not r:
            return JSONResponse({"error": "导入记录不存在"}, status_code=404)
        cat = get_category_row(conn, r["category_id"])
        dict_rows = get_l1_l2_dict_rows(conn)
    norm = json.loads(r["normalized"])
    return {
        "id": r["id"],
        "category_id": r["category_id"],
        "filename": r["filename"],
        "status": r["status"],
        "kind": "doc" if isinstance(norm, dict) else "sheet",
        "text": norm.get("text") if isinstance(norm, dict) else None,
        "normalized": norm,
        "candidates": _jload_list(r["candidates"]),
        "custom_fields": (cat or {}).get("config", {}).get("custom_fields", []),
        "dict_items": dict_rows,
        "created_at": r["created_at"],
    }


async def sup_import_candidates(import_id: int, request: Request):
    """专责在页面核对/编辑候选条目后保存候选清单。"""
    actor, err = _require_inspector(request)
    if err:
        return err
    body = await request.json()
    cands = body.get("candidates")
    if not isinstance(cands, list) or not all(isinstance(c, dict) for c in cands):
        return JSONResponse({"error": "candidates 必须为对象数组"}, status_code=400)
    with engine.begin() as conn:
        r = _get_import(conn, import_id, actor)
        if not r:
            return JSONResponse({"error": "导入记录不存在"}, status_code=404)
        if r["status"] not in ("pending", "candidates"):
            return JSONResponse({"error": f"当前导入批次已 {r['status']}"}, status_code=409)
        conn.execute(
            text("UPDATE sup_imports SET candidates = :c, status = 'candidates' WHERE id = :i"),
            {"c": json.dumps(cands, ensure_ascii=False), "i": import_id},
        )
    return {"ok": True, "count": len(cands)}


async def sup_import_confirm(import_id: int, request: Request):
    """1.1 专责核对确认发布候选表（支持带固定 code 幂等原地更新，无 code 自动分配新固定编号并进入 1.2）。"""
    actor, err = _require_inspector(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}

    org = _org_map()
    depts_by_id = {d["id"]: d for d in org["departments"]}

    with engine.begin() as conn:
        r = _get_import(conn, import_id, actor)
        if not r:
            return JSONResponse({"error": "导入记录不存在"}, status_code=404)
        if r["status"] == "confirmed":
            return JSONResponse({"error": "该导入批次已确认入库，请勿重复操作"}, status_code=409)
        if r["status"] == "discarded":
            return JSONResponse({"error": "该导入批次已放弃"}, status_code=409)

        cands = body.get("candidates") if isinstance(body.get("candidates"), list) else _jload_list(r["candidates"])
        if not cands:
            return JSONResponse({"error": "候选清单为空，无法发布"}, status_code=400)

        cat = get_category_row(conn, r["category_id"])
        if not cat:
            return JSONResponse({"error": "目标任务类别不存在"}, status_code=404)

        for idx, cand in enumerate(cands, start=1):
            bad_resp = [str(x).strip() for x in (cand.get("unresolved_resp_depts") or []) if str(x).strip()]
            bad_coop = [str(x).strip() for x in (cand.get("unresolved_coop_depts") or []) if str(x).strip()]
            bad_all = bad_resp + [x for x in bad_coop if x not in bad_resp]
            if bad_all:
                return JSONResponse(
                    {
                        "error": (
                            f"第 {idx} 条候选存在未识别的外部或未知单位（{'、'.join(bad_all)}），"
                            "请先在行内修正为合法部门或移除未知单位后再确认发布"
                        )
                    },
                    status_code=400,
                )

        claimed = conn.execute(
            text(
                "UPDATE sup_imports SET candidates = :c, status = 'confirmed'"
                " WHERE id = :i AND status IN ('pending', 'candidates')"
            ),
            {"c": json.dumps(cands, ensure_ascii=False), "i": import_id},
        )
        if claimed.rowcount != 1:
            return JSONResponse({"error": "该导入批次已确认入库或已作废，请勿重复操作"}, status_code=409)

        results = []
        for idx, cand in enumerate(cands, start=1):
            resp_ids = list(cand.get("resp_dept_ids") or [])
            if not resp_ids and cand.get("dept_names"):
                r_ids, bad = resolve_dept_names(cand.get("dept_names") or [], org["departments"])
                if bad:
                    conn.rollback()
                    return JSONResponse(
                        {"error": f"第 {idx} 条候选存在未识别部门：{'、'.join(bad)}"},
                        status_code=400,
                    )
                resp_ids = r_ids

            coop_ids = list(cand.get("coop_dept_ids") or [])
            if not coop_ids and cand.get("assist_names"):
                c_ids, bad = resolve_dept_names(cand.get("assist_names") or [], org["departments"])
                if bad:
                    conn.rollback()
                    return JSONResponse(
                        {"error": f"第 {idx} 条候选存在未识别配合部门：{'、'.join(bad)}"},
                        status_code=400,
                    )
                coop_ids = c_ids

            existing_code_str = str(cand.get("code") or "").strip() or None
            present_f = list(cand.get("_present_fields") or [])
            cand_has_il = (
                "issue_leaders" in cand
                and (
                    "issue_leaders" in present_f
                    or bool(cand.get("_issue_custom"))
                    or bool(cand.get("issue_leaders"))
                )
            )
            explicit_ils = (
                cand.get("issue_leaders")
                if cand_has_il
                else (body.get("issue_leaders") or [])
            )
            cand_has_ll = (
                "lead_leaders" in cand
                and (
                    "lead_leaders" in present_f
                    or bool(cand.get("_lead_custom"))
                    or bool(cand.get("lead_leaders"))
                )
            )
            explicit_lls = (
                cand.get("lead_leaders")
                if cand_has_ll
                else (body.get("lead_leaders") or [])
            )
            if not explicit_ils and explicit_lls and "issue_leaders" not in present_f:
                explicit_ils = list(explicit_lls)
            row_cat = cat
            cand_cat_name = str(cand.get("category_name") or "").strip()
            if cand_cat_name and not existing_code_str:
                matched_cid = conn.execute(
                    text("SELECT id FROM sup_categories WHERE name = :n AND enabled = true LIMIT 1"),
                    {"n": cand_cat_name},
                ).scalar()
                if matched_cid:
                    row_cat = get_category_row(conn, int(matched_cid)) or cat
            cand_extra = dict(cand.get("extra") or {}) if isinstance(cand.get("extra"), dict) else {}
            if "_source_row" in cand_extra and "_import_id" not in cand_extra:
                cand_extra["_import_id"] = int(import_id)
            payload = {
                "title": cand.get("title"),
                "item_seq": cand.get("item_seq") or "",
                "accept_criteria": cand.get("accept_criteria") or cand.get("standard") or "",
                "feedback_freq": cand.get("feedback_freq") or cand.get("freq") or "",
                "executor": cand.get("executor") or "",
                "l1_name": cand.get("l1_name") or cand.get("l1_cat") or "",
                "l2_name": cand.get("l2_name") or cand.get("l2_cat") or "",
                "l3_name": cand.get("l3_name") or cand.get("l3_cat") or "",
                "classify": cand.get("classify"),
                "assign_date": cand.get("assign_date", ""),
                "deadline": cand.get("deadline", ""),
                "dept_ids": resp_ids,
                "resp_depts": cand.get("resp_depts") or cand.get("resp_branches"),
                "coop_dept_ids": coop_ids,
                "coop_depts": cand.get("coop_depts") or cand.get("coop_branches"),
                "branch_configs": cand.get("branch_configs"),
                "branch_leaders": cand.get("branch_leaders"),
                "issue_leaders": explicit_ils,
                "_issue_leaders_explicit": bool(
                    explicit_ils
                    or "issue_leaders" in present_f
                    or cand.get("_issue_custom")
                    or body.get("_issue_leaders_explicit")
                ),
                "lead_leaders": explicit_lls,
                "_lead_leaders_explicit": bool(
                    explicit_lls
                    or "lead_leaders" in present_f
                    or cand.get("_lead_custom")
                    or body.get("_lead_leaders_explicit")
                ),
                "progress_note": cand.get("progress_note"),
                "progress_pct": cand.get("progress_pct"),
                "report_status": cand.get("report_status"),
                "completed_date": cand.get("completed_date"),
                "included": True,
                "remark": "",
                "extra": cand_extra,
                "_from_sheet": True,
                "_import_partial": bool(existing_code_str),
                "_present_fields": present_f,
            }
            rec, err_msg = create_or_update_task_record(
                conn,
                actor=actor,
                cat=row_cat,
                depts_by_id=depts_by_id,
                payload=payload,
                existing_code=existing_code_str,
            )
            if err_msg:
                conn.rollback()
                return JSONResponse(
                    {"error": f"第 {idx} 条（{str(cand.get('title') or '')[:24]}）：{err_msg}"},
                    status_code=400,
                )
            results.append(
                {
                    "id": rec["id"],
                    "code": rec["code"],
                    "display_code": rec["display_code"],
                    "seq_no": rec["seq_no"],
                    "title": str(cand.get("title") or "").strip(),
                    "updated": rec["updated"],
                }
            )
    return {
        "ok": True,
        "created": [x for x in results if not x["updated"]],
        "updated": [x for x in results if x["updated"]],
        "items": results,
    }


def sup_import_discard(import_id: int, request: Request):
    actor, err = _require_inspector(request)
    if err:
        return err
    with engine.begin() as conn:
        r = _get_import(conn, import_id, actor)
        if not r:
            return JSONResponse({"error": "导入记录不存在"}, status_code=404)
        if r["status"] == "confirmed":
            return JSONResponse({"error": "已确认入库的批次不可放弃"}, status_code=409)
        conn.execute(
            text("UPDATE sup_imports SET status = 'discarded' WHERE id = :i"),
            {"i": import_id},
        )
    return {"ok": True}
