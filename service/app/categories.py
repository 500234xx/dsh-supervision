"""一、二、三级标准分类词库维护（Excel 模板下载/导入/CRUD）与 5 大预置及可扩展任务类别矩阵。"""

import asyncio
import io
import json
import re
import secrets

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
import sqlalchemy as sa
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.auth_org import (
    _require_inspector_or_admin,
    _require_user,
)
from app.db import (
    _jload_dict,
    _now_iso,
    check_content_length_limit,
    engine,
    read_upload_bounded,
)
from app.xlsx_norm import iter_sheet_rows_bounded


# 《公司背景材料及重点工作成效亮点》八大类一、二、三级标准分类词库
SEED_L1_L2_L3_DICT = [
    # 一、公司整体情况
    ("公司整体情况", "公司简介", "", 10),
    ("公司整体情况", "运行情况", "生产运行指标", 20),
    ("公司整体情况", "资产情况", "信息通信资产", 30),
    ("公司整体情况", "资产情况", "信息资产", 40),
    ("公司整体情况", "资产情况", "通信资产", 50),
    ("公司整体情况", "资产情况", "综合资产", 60),
    ("公司整体情况", "人员情况", "干部队伍", 70),
    ("公司整体情况", "人员情况", "公司员工", 80),
    ("公司整体情况", "人员情况", "专业", 90),
    ("公司整体情况", "人员情况", "用工", 100),
    ("公司整体情况", "经营情况", "规划计划", 110),
    ("公司整体情况", "经营情况", "财务状况", 120),
    # 二、国网试点任务
    ("国网试点任务", "信息", "健全系统深化应用", 130),
    ("国网试点任务", "信息", "打造统一数据底座", 140),
    ("国网试点任务", "信息", "打造统一业务底座", 150),
    ("国网试点任务", "信息", "强化电网全要素透明", 160),
    ("国网试点任务", "信息", "深化电网核心业务系统建设应用", 170),
    ("国网试点任务", "信息", "强化业务贯通协同", 180),
    ("国网试点任务", "信息", "赋能穿透式监管", 190),
    ("国网试点任务", "信息", "构建基层一系统", 200),
    ("国网试点任务", "信息", "加强企业级数据刚性管理", 210),
    ("国网试点任务", "信息", "夯实运行安全管理基础", 220),
    ("国网试点任务", "信息", "强化检修规范性管理", 230),
    ("国网试点任务", "信息", "加快运维精益化智能化提升", 240),
    ("国网试点任务", "信息", "违规分包智能审核", 250),
    ("国网试点任务", "信息", "变电运检作业智能校核决策", 260),
    ("国网试点任务", "信息", "网络安全AI实战应用", 270),
    ("国网试点任务", "信息", "智慧办公", 280),
    ("国网试点任务", "通信", "提升自动化、通信、网安支撑智能化水平", 290),
    # 三、大安全生产
    ("大安全生产", "安全管理基础", "精准落实“四个管住”", 300),
    ("大安全生产", "安全管理基础", "督查检查", 310),
    ("大安全生产", "安全管理基础", "安全管理提升", 320),
    ("大安全生产", "安全管理基础", "隐患排查", 330),
    ("大安全生产", "安全管理基础", "安全学习", 340),
    ("大安全生产", "信息通信安全运行管理", "调运检体系", 350),
    ("大安全生产", "信息通信安全运行管理", "日常运行管理", 360),
    ("大安全生产", "信息通信安全运行管理", "检修管理", 370),
    ("大安全生产", "信息通信安全运行管理", "应急演练", 380),
    ("大安全生产", "信息通信安全运行管理", "专业技防水平", 390),
    ("大安全生产", "强化网络安全防护能力", "全域网络安全防护", 400),
    ("大安全生产", "强化网络安全防护能力", "监测处置", 410),
    ("大安全生产", "强化网络安全防护能力", "组织保障", 420),
    # 四、电力保供
    ("电力保供", "特保期间重点举措", "调管组织保障", 430),
    ("电力保供", "特保期间重点举措", "信息组织保障", 440),
    ("电力保供", "特保期间重点举措", "通信组织保障", 450),
    ("电力保供", "电力保供数智赋能", "业务应用类", 460),
    ("电力保供", "电力保供数智赋能", "平台支撑类", 470),
    ("电力保供", "支撑电网应急水平提升", "数字赋能电网应急", 480),
    ("电力保供", "支撑电网应急水平提升", "通信保障电网应急", 490),
    ("电力保供", "支撑电网应急水平提升", "电网应急基础设施", 500),
    # 五、通信
    ("通信", "通信建设", "特高压配套工程", 510),
    ("通信", "通信建设", "重点工程、度夏工程", 520),
    ("通信", "通信建设", "通信系统性能优化", 530),
    ("通信", "通信建设", "老旧设备替换", 540),
    ("通信", "通信运行", "基础设施运维", 550),
    ("通信", "通信运行", "通信运行监视", 560),
    ("通信", "通信运行", "通信系统设施运行优化", 570),
    ("通信", "通信运行", "会议服务支撑保障", 580),
    ("通信", "通信运行", "自主运维、自主实施", 590),
    ("通信", "通信管理", "技术管理体系", 600),
    ("通信", "通信管理", "规划管理", 610),
    # 六、信息
    ("信息", "赋能电网发展", "输电", 620),
    ("信息", "赋能电网发展", "变电", 630),
    ("信息", "赋能电网发展", "配电", 640),
    ("信息", "赋能电网发展", "设备管理", 650),
    ("信息", "赋能企业经营", "自主运营", 660),
    ("信息", "赋能企业经营", "赋能各专业转型升级", 670),
    ("信息", "赋能企业经营", "基层减负", 680),
    ("信息", "赋能企业经营", "客户服务", 690),
    ("信息", "数字基础设施", "云平台", 700),
    ("信息", "数字基础设施", "技术中台", 710),
    ("信息", "数字基础设施", "自主可控", 720),
    ("信息", "数据管理", "能源大数据中心", 730),
    ("信息", "数据管理", "数据质量", 740),
    ("信息", "数据管理", "数据服务", 750),
    ("信息", "数据管理", "公共服务能力", 760),
    ("信息", "人工智能", "人工智能基础", 770),
    ("信息", "人工智能", "人工智能应用牵头", 780),
    ("信息", "人工智能", "各单位场景支撑", 790),
    ("信息", "人工智能", "人工智能运营", 800),
    ("信息", "信息运行提升", "信息系统运行优化", 810),
    ("信息", "信息运行提升", "自主运维", 820),
    ("信息", "信息运行提升", "智能运维", 830),
    ("信息", "信息管理", "技术管理体系", 840),
    ("信息", "信息管理", "规划管理", 850),
    ("信息", "数智信通建设", "数智工作台建设", 860),
    ("信息", "数智信通建设", "人工智能场景", 870),
    ("信息", "数智信通建设", "夯实数据底座", 880),
    ("信息", "数字化项目建设管理", "项目管理中心运转", 890),
    ("信息", "数字化项目建设管理", "项目全过程管理", 900),
    ("信息", "数字化项目建设管理", "厂商人员管理", 910),
    ("信息", "数字化项目建设管理", "数字化应用", 920),
    ("信息", "科技创新", "创新生态建设", 930),
    ("信息", "科技创新", "数智实验室", 940),
    ("信息", "科技创新", "科技", 950),
    ("信息", "专业服务支撑", "支撑数字化部", 960),
    ("信息", "专业服务支撑", "支撑市公司", 970),
    ("信息", "专业服务支撑", "服务基层单位", 980),
    # 七、企业生产经营管理
    ("企业生产经营管理", "企业经营管理", "经营效益", 990),
    ("企业生产经营管理", "企业经营管理", "工程管理", 1000),
    ("企业生产经营管理", "企业经营管理", "资产管理", 1010),
    ("企业生产经营管理", "企业经营管理", "资金支付", 1020),
    ("企业生产经营管理", "企业专业管理", "法律合规", 1030),
    ("企业生产经营管理", "企业专业管理", "后勤管理", 1040),
    ("企业生产经营管理", "企业专业管理", "物资采购", 1050),
    ("企业生产经营管理", "干部人才队伍建设", "干部管理", 1060),
    ("企业生产经营管理", "干部人才队伍建设", "专业人才培养", 1070),
    ("企业生产经营管理", "干部人才队伍建设", "绩效考评", 1080),
    # 八、党建
    ("党建", "党的建设", "组织建设", 1090),
    ("党建", "党的建设", "党员教育", 1100),
    ("党建", "党的建设", "团青工作", 1110),
    ("党建", "党的建设", "学习教育", 1120),
    ("党建", "党的建设", "宣传", 1130),
    ("党建", "巡视", "巡视问题整改整体情况", 1140),
    ("党建", "巡视", "问题整改机制", 1150),
    ("党建", "巡视", "过程跟踪管控", 1160),
    ("党建", "巡视", "强化整改举一反三", 1170),
    ("党建", "巡察", "巡察问题整改整体情况", 1180),
    ("党建", "巡察", "问题整改机制", 1190),
    ("党建", "巡察", "过程跟踪管控", 1200),
    ("党建", "巡察", "强化整改举一反三", 1210),
    ("党建", "纪检监督", "抓好政治监督", 1220),
    ("党建", "纪检监督", "纠治“四风”", 1230),
    ("党建", "纪检监督", "“四种形态”", 1240),
    ("党建", "审计", "外部审计", 1250),
    ("党建", "审计", "内部审计", 1260),
    ("党建", "工会", "", 1270),
]

CUSTOM_FIELD_TYPES = ("text", "number", "date", "select", "user", "dept")
VALID_FREQS = ("weekly", "monthly", "quarterly")
VALID_SOURCES = ("upload", "doc", "sheet", "manual")


def _clean_dict_heading(raw: str) -> str:
    """清洗多行公文标题中的括号批注与换行空白，保留规范主标题。"""
    s = str(raw or "").strip()
    if not s or s == "/":
        return ""
    first_line = s.splitlines()[0].strip()
    cleaned = re.sub(r"[（(][^）)]*[）)]\s*$", "", first_line).strip()
    return cleaned or first_line


def _dict_has_l3_col(conn) -> bool:
    insp = sa.inspect(conn)
    if not insp.has_table("sup_l1_l2_dict"):
        return False
    return "l3_name" in {c["name"] for c in insp.get_columns("sup_l1_l2_dict")}


def _make_preset_cfg(
    *,
    standard: bool,
    progress_pct: bool,
    dept_head: bool,
    lead_leader: bool,
    issue_leader: bool,
    default_freq: str,
    cockpit_collapse: bool,
    mreport_group: str = "",
    keywords: list[str] | None = None,
) -> dict:
    return {
        "fields": {
            "assign_date": True,
            "l1_l2_l3": True,
            "standard": standard,
            "progress_pct": progress_pct,
            "supervisor_head": False,
            "dept_head": dept_head,
            "lead_leader": lead_leader,
            "issue_leader": issue_leader,
            "coop_depts": True,
            "remark": False,
        },
        "in_cockpit_chart": True,
        "cockpit_collapse": cockpit_collapse,
        "default_freq": default_freq,
        "mreport_group": mreport_group,
        "keywords": list(keywords or []),
        "sources": ["upload", "sheet", "manual"],
        "custom_fields": [],
    }


PRESET_CATEGORIES = [
    {
        "sort_no": 1,
        "name": "周月会部署任务",
        "code": "ZYH",
        "default_enabled": True,
        "config": _make_preset_cfg(
            standard=True,
            progress_pct=True,
            dept_head=True,
            lead_leader=True,
            issue_leader=True,
            default_freq="weekly",
            cockpit_collapse=False,
            mreport_group="meeting",
        ),
    },
    {
        "sort_no": 2,
        "name": "年度目标任务",
        "code": "NDMB",
        "default_enabled": True,
        "config": _make_preset_cfg(
            standard=True,
            progress_pct=True,
            dept_head=True,
            lead_leader=True,
            issue_leader=True,
            default_freq="quarterly",
            cockpit_collapse=True,
            mreport_group="annual",
        ),
    },
    {
        "sort_no": 3,
        "name": "“1388”“235”落地举措",
        "code": "L1388_235",
        "default_enabled": False,
        "config": _make_preset_cfg(
            standard=True,
            progress_pct=True,
            dept_head=True,
            lead_leader=True,
            issue_leader=True,
            default_freq="quarterly",
            cockpit_collapse=True,
            mreport_group="annual",
            keywords=["1388", "235"],
        ),
    },
    {
        "sort_no": 4,
        "name": "月度目标任务",
        "code": "YDMB",
        "default_enabled": False,
        "config": _make_preset_cfg(
            standard=True,
            progress_pct=True,
            dept_head=True,
            lead_leader=True,
            issue_leader=True,
            default_freq="monthly",
            cockpit_collapse=True,
            mreport_group="annual",
        ),
    },
    {
        "sort_no": 5,
        "name": "领导指示批示任务",
        "code": "LDZS",
        "default_enabled": False,
        "config": _make_preset_cfg(
            standard=True,
            progress_pct=False,
            dept_head=True,
            lead_leader=True,
            issue_leader=True,
            default_freq="weekly",
            cockpit_collapse=False,
            mreport_group="meeting",
        ),
    },
]


def normalize_category_config(raw_cfg: dict | None, in_chart_col: bool = True) -> dict:
    """将类别配置标准化为统一字段矩阵结构（暂时取消任务监管主任与备注说明）。"""
    cfg = dict(raw_cfg or {})
    raw_fields = cfg.get("fields") if isinstance(cfg.get("fields"), dict) else {}
    fields = {
        "assign_date": bool(raw_fields.get("assign_date", True)),
        "l1_l2_l3": bool(raw_fields.get("l1_l2_l3", True)),
        "standard": bool(raw_fields.get("standard", True)),
        "progress_pct": bool(raw_fields.get("progress_pct", True)),
        "supervisor_head": False,
        "dept_head": bool(raw_fields.get("dept_head", True)),
        "lead_leader": bool(raw_fields.get("lead_leader", True)),
        "issue_leader": bool(raw_fields.get("issue_leader", True)),
        "coop_depts": bool(raw_fields.get("coop_depts", True)),
        "remark": False,
    }
    in_chart = bool(cfg.get("in_cockpit_chart", in_chart_col))
    default_freq = cfg.get("default_freq")
    if default_freq not in VALID_FREQS:
        default_freq = "weekly"
    cockpit_collapse = bool(
        cfg.get("cockpit_collapse", default_freq in ("monthly", "quarterly"))
    )
    sources = [s for s in (cfg.get("sources") or ["upload", "sheet", "manual"]) if s in VALID_SOURCES]
    if not sources:
        sources = ["upload", "sheet", "manual"]
    custom_fields = cfg.get("custom_fields") if isinstance(cfg.get("custom_fields"), list) else []
    raw_mgroup = str(cfg.get("mreport_group") or "").strip().lower()
    mreport_group = raw_mgroup if raw_mgroup in ("annual", "meeting") else ""
    raw_kws = cfg.get("keywords") if isinstance(cfg.get("keywords"), list) else []
    keywords = [str(k).strip() for k in raw_kws if str(k or "").strip()]
    return {
        "fields": fields,
        "in_cockpit_chart": in_chart,
        "cockpit_collapse": cockpit_collapse,
        "default_freq": default_freq,
        "mreport_group": mreport_group,
        "keywords": keywords,
        "sources": sources,
        "custom_fields": custom_fields,
    }


def validate_category_config(cfg: dict) -> str | None:
    if not isinstance(cfg, dict):
        return "config 必须为对象"
    fields = cfg.get("fields")
    if fields is not None and not isinstance(fields, dict):
        return "config.fields 必须为对象"
    if isinstance(fields, dict):
        if not any(bool(fields.get(r, True)) for r in ("dept_head", "lead_leader", "issue_leader")):
            return "至少须启用一个审批角色字段（部门负责人 / 牵头领导 / 任务下达领导）"
    freq = cfg.get("default_freq", "weekly")
    if freq not in VALID_FREQS:
        return f"default_freq 仅支持 {VALID_FREQS}"
    sources = cfg.get("sources") or ["manual"]
    if not isinstance(sources, list) or any(s not in VALID_SOURCES for s in sources):
        return f"sources 仅支持 {VALID_SOURCES}"
    cfields = cfg.get("custom_fields") or []
    if not isinstance(cfields, list):
        return "custom_fields 必须为数组"
    seen_keys = set()
    for f in cfields:
        if not isinstance(f, dict):
            return "custom_fields 元素必须为对象"
        key = str(f.get("key") or "").strip()
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", key):
            return f"自定义字段 key 非法: {key!r}"
        if key in seen_keys:
            return f"自定义字段 key 重复: {key}"
        seen_keys.add(key)
        if f.get("type") not in CUSTOM_FIELD_TYPES:
            return f"自定义字段类型非法: {f.get('type')}"
        if not str(f.get("label") or "").strip():
            return f"自定义字段 {key} 缺少显示名称"
        if f["type"] == "select":
            opts = f.get("options")
            if not isinstance(opts, list) or not [o for o in opts if str(o).strip()]:
                return f"单选字段 {key} 须提供选项列表"
    return None


def _seed_presets(*, force_vocab: bool = False) -> int:
    """启动幂等补齐：5 大标准任务类别 + 首次初始化一、二、三级分类标准词库（记录 vocab_seeded=1 后清空词库不再复活）。"""
    created = 0
    now_iso = _now_iso()
    with engine.begin() as conn:
        insp = sa.inspect(conn)
        has_settings = insp.has_table("sup_settings")
        settings_cols = {c["name"] for c in insp.get_columns("sup_settings")} if has_settings else set()
        has_l3 = _dict_has_l3_col(conn)

        for p in PRESET_CATEGORIES:
            res = conn.execute(
                text(
                    "INSERT INTO sup_categories"
                    " (name, code, enabled, config, sort_no, in_cockpit_chart, created_at)"
                    " SELECT :n, :c, :en, :cfg, :s, true, :now"
                    " WHERE NOT EXISTS ("
                    "   SELECT 1 FROM sup_categories WHERE code = :c OR name = :n"
                    " )"
                ),
                {
                    "n": p["name"],
                    "c": p["code"],
                    "en": bool(p.get("default_enabled", True)),
                    "s": p["sort_no"],
                    "cfg": json.dumps(p["config"], ensure_ascii=False),
                    "now": now_iso,
                },
            )
            created += res.rowcount or 0

        # v2.5.8 一次性幂等收敛：默认仅启用「周月会部署任务」「年度目标任务」，其余 3 个未开放测试的预置类别默认停用（管理员可按需重开）
        if has_settings:
            scope_flag = conn.execute(
                text("SELECT value FROM sup_settings WHERE key = 'v258_category_scope_applied' LIMIT 1")
            ).scalar()
            if str(scope_flag or "") != "1":
                conn.execute(
                    text(
                        "UPDATE sup_categories SET enabled = false"
                        " WHERE code IN ('L1388_235', 'YDMB', 'LDZS')"
                    )
                )
                if {"key", "value", "updated_by", "updated_at"} <= settings_cols:
                    conn.execute(
                        text(
                            "INSERT INTO sup_settings (key, value, updated_by, updated_at)"
                            " VALUES ('v258_category_scope_applied', '1', 'system', :now)"
                            " ON CONFLICT (key) DO UPDATE SET value = '1'"
                        ),
                        {"now": now_iso},
                    )
                elif {"key", "value"} <= settings_cols:
                    conn.execute(
                        text(
                            "INSERT INTO sup_settings (key, value)"
                            " VALUES ('v258_category_scope_applied', '1')"
                            " ON CONFLICT (key) DO UPDATE SET value = '1'"
                        )
                    )

        vocab_already_seeded = False
        if has_settings and not force_vocab:
            flag = conn.execute(
                text("SELECT value FROM sup_settings WHERE key = 'vocab_seeded' LIMIT 1")
            ).scalar()
            vocab_already_seeded = str(flag or "") == "1"

        dict_cnt = conn.execute(text("SELECT COUNT(*) FROM sup_l1_l2_dict")).scalar() or 0
        if dict_cnt == 0 and not vocab_already_seeded:
            if has_l3:
                for l1, l2, l3, sno in SEED_L1_L2_L3_DICT:
                    conn.execute(
                        text(
                            "INSERT INTO sup_l1_l2_dict (l1_name, l2_name, l3_name, sort_no, created_by)"
                            " VALUES (:l1, :l2, :l3, :s, 'system')"
                            " ON CONFLICT (l1_name, l2_name, l3_name) DO NOTHING"
                        ),
                        {"l1": l1, "l2": l2, "l3": l3, "s": sno},
                    )
                dict_cnt = len(SEED_L1_L2_L3_DICT)
            else:
                seen_2col: set[tuple[str, str]] = set()
                for l1, l2, _l3, sno in SEED_L1_L2_L3_DICT:
                    if (l1, l2) in seen_2col:
                        continue
                    seen_2col.add((l1, l2))
                    conn.execute(
                        text(
                            "INSERT INTO sup_l1_l2_dict (l1_name, l2_name, sort_no, created_by)"
                            " VALUES (:l1, :l2, :s, 'system')"
                            " ON CONFLICT (l1_name, l2_name) DO NOTHING"
                        ),
                        {"l1": l1, "l2": l2, "s": sno},
                    )
                dict_cnt = len(seen_2col)

        if has_settings and (dict_cnt > 0 or vocab_already_seeded):
            if {"key", "value", "updated_by", "updated_at"} <= settings_cols:
                conn.execute(
                    text(
                        "INSERT INTO sup_settings (key, value, updated_by, updated_at)"
                        " VALUES ('vocab_seeded', '1', 'system', :now)"
                        " ON CONFLICT (key) DO UPDATE SET value = '1'"
                    ),
                    {"now": now_iso},
                )
            elif {"key", "value"} <= settings_cols:
                conn.execute(
                    text(
                        "INSERT INTO sup_settings (key, value)"
                        " VALUES ('vocab_seeded', '1')"
                        " ON CONFLICT (key) DO UPDATE SET value = '1'"
                    )
                )
    return created


def get_category_row(conn, category_id: int) -> dict | None:
    r = conn.execute(
        text(
            "SELECT id, name, code, enabled, sort_no, in_cockpit_chart, config"
            " FROM sup_categories WHERE id = :i"
        ),
        {"i": category_id},
    ).mappings().first()
    if not r:
        return None
    cfg = normalize_category_config(_jload_dict(r["config"]), bool(r["in_cockpit_chart"]))
    return {
        "id": r["id"],
        "name": r["name"],
        "code": r["code"],
        "enabled": bool(r["enabled"]),
        "sort_no": int(r["sort_no"] or 100),
        "in_cockpit_chart": bool(cfg["in_cockpit_chart"]),
        "config": cfg,
    }


def sup_categories(request: Request):
    """获取任务类别列表及字段显隐配置矩阵。"""
    _, err = _require_user(request)
    if err:
        return err
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, name, code, enabled, sort_no, in_cockpit_chart, config"
                " FROM sup_categories ORDER BY sort_no, id"
            )
        ).mappings().all()
    out = []
    for r in rows:
        cfg = normalize_category_config(_jload_dict(r["config"]), bool(r["in_cockpit_chart"]))
        out.append(
            {
                "id": r["id"],
                "name": r["name"],
                "code": r["code"],
                "enabled": bool(r["enabled"]),
                "sort_no": int(r["sort_no"] or 100),
                "in_cockpit_chart": bool(cfg["in_cockpit_chart"]),
                "config": cfg,
            }
        )
    return {"categories": out}


async def sup_create_category(request: Request):
    """督办专责或督办管理员新建自定义任务类别。"""
    _, err = _require_inspector_or_admin(request)
    if err:
        return err
    body = await request.json()
    cat_name = str(body.get("name") or "").strip()
    code = str(body.get("code") or "").strip().upper()
    if not cat_name:
        return JSONResponse({"error": "类别名称为必填"}, status_code=400)
    if not code:
        code = f"CAT_{secrets.token_hex(3).upper()}"
    if not re.fullmatch(r"[A-Z0-9_-]{1,20}", code):
        return JSONResponse(
            {"error": "类别编码须为 1~20 位大写字母/数字/下划线"}, status_code=400
        )
    raw_cfg = body.get("config") or {}
    if "in_cockpit_chart" in body and isinstance(raw_cfg, dict):
        raw_cfg = {**raw_cfg, "in_cockpit_chart": bool(body["in_cockpit_chart"])}
    bad = validate_category_config(raw_cfg)
    if bad:
        return JSONResponse({"error": bad}, status_code=400)
    cfg = normalize_category_config(raw_cfg, bool(raw_cfg.get("in_cockpit_chart", True)))
    with engine.begin() as conn:
        dup = conn.execute(
            text("SELECT 1 FROM sup_categories WHERE name = :n OR code = :c"),
            {"n": cat_name, "c": code},
        ).first()
        if dup:
            return JSONResponse({"error": "类别名称或编码已存在"}, status_code=409)
        max_sort = (
            conn.execute(text("SELECT COALESCE(MAX(sort_no), 10) FROM sup_categories")).scalar()
            or 10
        )
        row = conn.execute(
            text(
                "INSERT INTO sup_categories"
                " (name, code, enabled, config, sort_no, in_cockpit_chart, created_at)"
                " VALUES (:n, :c, true, :cfg, :s, :ic, :now) RETURNING id, sort_no"
            ),
            {
                "n": cat_name,
                "c": code,
                "cfg": json.dumps(cfg, ensure_ascii=False),
                "s": int(max_sort) + 1,
                "ic": bool(cfg["in_cockpit_chart"]),
                "now": _now_iso(),
            },
        ).first()
    return JSONResponse(
        {
            "id": row.id,
            "name": cat_name,
            "code": code,
            "enabled": True,
            "sort_no": row.sort_no,
            "in_cockpit_chart": bool(cfg["in_cockpit_chart"]),
            "config": cfg,
        },
        status_code=201,
    )


async def sup_update_category(category_id: int, request: Request):
    """督办专责或督办管理员修改任务类别配置（字段显隐、自定义字段、统计环图开关等）。"""
    _, err = _require_inspector_or_admin(request)
    if err:
        return err
    body = await request.json()
    with engine.begin() as conn:
        cur = get_category_row(conn, category_id)
        if not cur:
            return JSONResponse({"error": "类别不存在"}, status_code=404)
        new_name = cur["name"]
        if "name" in body:
            nm = str(body.get("name") or "").strip()
            if not nm:
                return JSONResponse({"error": "类别名称不能为空"}, status_code=400)
            dup = conn.execute(
                text("SELECT 1 FROM sup_categories WHERE name = :n AND id != :i"),
                {"n": nm, "i": category_id},
            ).first()
            if dup:
                return JSONResponse({"error": "类别名称已存在"}, status_code=409)
            new_name = nm
        new_enabled = bool(body["enabled"]) if "enabled" in body else cur["enabled"]
        merged_cfg = dict(cur["config"])
        if "config" in body:
            if not isinstance(body["config"], dict):
                return JSONResponse({"error": "config 必须为对象"}, status_code=400)
            merged_cfg.update(body["config"])
        if "in_cockpit_chart" in body:
            merged_cfg["in_cockpit_chart"] = bool(body["in_cockpit_chart"])
        bad = validate_category_config(merged_cfg)
        if bad:
            return JSONResponse({"error": bad}, status_code=400)
        norm_cfg = normalize_category_config(
            merged_cfg, bool(merged_cfg.get("in_cockpit_chart", cur["in_cockpit_chart"]))
        )
        conn.execute(
            text(
                "UPDATE sup_categories SET name = :n, enabled = :e,"
                " in_cockpit_chart = :ic, config = :cfg WHERE id = :i"
            ),
            {
                "n": new_name,
                "e": new_enabled,
                "ic": bool(norm_cfg["in_cockpit_chart"]),
                "cfg": json.dumps(norm_cfg, ensure_ascii=False),
                "i": category_id,
            },
        )
    return {"ok": True, "config": norm_cfg}


async def sup_delete_category(category_id: int, request: Request):
    """督办专责或平台管理员安全删除未被引用的任务类别（已有任务或草稿引用时返回 409 引导停用）。"""
    _, err = _require_inspector_or_admin(request)
    if err:
        return err
    with engine.begin() as conn:
        cur = get_category_row(conn, category_id)
        if not cur:
            return JSONResponse({"error": "任务类别不存在"}, status_code=404)
        insp = sa.inspect(conn)
        task_cnt = int(
            conn.execute(
                text("SELECT COUNT(1) FROM sup_tasks WHERE category_id = :i"),
                {"i": category_id},
            ).scalar()
            or 0
        )
        if task_cnt > 0:
            return JSONResponse(
                {
                    "error": f"任务类别「{cur['name']}」下仍有 {task_cnt} 项督办任务（含历史归档/软删记录），不可直接删除；请改为关闭启用开关停用。"
                },
                status_code=409,
            )
        if insp.has_table("sup_imports"):
            imp_cols = {c["name"] for c in insp.get_columns("sup_imports")}
            if "category_id" in imp_cols:
                imp_cnt = int(
                    conn.execute(
                        text("SELECT COUNT(1) FROM sup_imports WHERE category_id = :i"),
                        {"i": category_id},
                    ).scalar()
                    or 0
                )
                if imp_cnt > 0:
                    return JSONResponse(
                        {
                            "error": f"任务类别「{cur['name']}」仍有 {imp_cnt} 批导入草稿记录引用，请先作废相关草稿或改为停用。"
                        },
                        status_code=409,
                    )
        conn.execute(text("DELETE FROM sup_categories WHERE id = :i"), {"i": category_id})
    return {"ok": True, "deleted_id": category_id}


# ==================== 一、二、三级分类标准词库接口 ====================


def get_l1_l2_dict_rows(conn) -> list[dict]:
    has_l3 = _dict_has_l3_col(conn)
    l3_sel = ", l3_name" if has_l3 else ""
    l3_ord = ", l3_name" if has_l3 else ""
    rows = conn.execute(
        text(
            f"SELECT id, l1_name, l2_name{l3_sel}, sort_no, created_by, updated_at"
            f" FROM sup_l1_l2_dict ORDER BY sort_no, l1_name, l2_name{l3_ord}, id"
        )
    ).mappings().all()
    return [
        {
            "id": r["id"],
            "l1_name": r["l1_name"],
            "l2_name": r["l2_name"],
            "l3_name": str(r["l3_name"] or "") if has_l3 else "",
            "sort_no": int(r["sort_no"] or 0),
            "created_by": r["created_by"],
            "updated_at": str(r["updated_at"] or ""),
        }
        for r in rows
    ]


def build_dict_hierarchy(items: list[dict]) -> dict[str, dict[str, list[str]]]:
    """构建 {l1_name: {l2_name: [l3_name, ...]}} 三级分类树。"""
    tree3: dict[str, dict[str, list[str]]] = {}
    for it in items:
        l1 = str(it.get("l1_name") or "").strip()
        l2 = str(it.get("l2_name") or "").strip()
        l3 = str(it.get("l3_name") or "").strip()
        if not l1 or not l2:
            continue
        l2_map = tree3.setdefault(l1, {})
        l3_list = l2_map.setdefault(l2, [])
        if l3 and l3 not in l3_list:
            l3_list.append(l3)
    return tree3


def sup_dict_list(request: Request):
    """查询一、二、三级标准分类词库。"""
    _, err = _require_user(request)
    if err:
        return err
    with engine.connect() as conn:
        items = get_l1_l2_dict_rows(conn)
    grouped: dict[str, list[str]] = {}
    for it in items:
        grouped.setdefault(it["l1_name"], [])
        if it["l2_name"] not in grouped[it["l1_name"]]:
            grouped[it["l1_name"]].append(it["l2_name"])
    return {
        "items": items,
        "tree": grouped,
        "hierarchy": build_dict_hierarchy(items),
    }


async def sup_dict_create(request: Request):
    """新增单条一、二、三级分类词条（督办专责或督办管理员）。"""
    actor, err = _require_inspector_or_admin(request)
    if err:
        return err
    body = await request.json()
    l1 = str(body.get("l1_name") or "").strip()
    l2 = str(body.get("l2_name") or "").strip()
    l3 = str(body.get("l3_name") or "").strip()
    sort_no = int(body.get("sort_no") or 100)
    if not l1 or not l2:
        return JSONResponse({"error": "Ⅰ级分类与Ⅱ级分类均不能为空"}, status_code=400)
    with engine.begin() as conn:
        has_l3 = _dict_has_l3_col(conn)
        try:
            if has_l3:
                row = conn.execute(
                    text(
                        "INSERT INTO sup_l1_l2_dict (l1_name, l2_name, l3_name, sort_no, created_by, updated_at)"
                        " VALUES (:l1, :l2, :l3, :s, :u, CURRENT_TIMESTAMP) RETURNING id"
                    ),
                    {"l1": l1, "l2": l2, "l3": l3, "s": sort_no, "u": actor},
                ).first()
            else:
                row = conn.execute(
                    text(
                        "INSERT INTO sup_l1_l2_dict (l1_name, l2_name, sort_no, created_by, updated_at)"
                        " VALUES (:l1, :l2, :s, :u, CURRENT_TIMESTAMP) RETURNING id"
                    ),
                    {"l1": l1, "l2": l2, "s": sort_no, "u": actor},
                ).first()
        except IntegrityError:
            label = " / ".join(x for x in (l1, l2, l3) if x)
            return JSONResponse({"error": f"分类词条「{label}」已存在"}, status_code=409)
    return JSONResponse(
        {"ok": True, "id": row.id, "l1_name": l1, "l2_name": l2, "l3_name": l3, "sort_no": sort_no},
        status_code=201,
    )


async def sup_dict_update(item_id: int, request: Request):
    """编辑一、二、三级分类词条。"""
    actor, err = _require_inspector_or_admin(request)
    if err:
        return err
    body = await request.json()
    with engine.begin() as conn:
        has_l3 = _dict_has_l3_col(conn)
        cur = conn.execute(
            text("SELECT * FROM sup_l1_l2_dict WHERE id = :i"), {"i": item_id}
        ).mappings().first()
        if not cur:
            return JSONResponse({"error": "词条不存在"}, status_code=404)
        l1 = str(body.get("l1_name", cur["l1_name"]) or "").strip()
        l2 = str(body.get("l2_name", cur["l2_name"]) or "").strip()
        l3 = str(body.get("l3_name", cur.get("l3_name") if has_l3 else "") or "").strip()
        sno = int(body.get("sort_no", cur["sort_no"]) or 0)
        if not l1 or not l2:
            return JSONResponse({"error": "Ⅰ级分类与Ⅱ级分类均不能为空"}, status_code=400)
        try:
            if has_l3:
                conn.execute(
                    text(
                        "UPDATE sup_l1_l2_dict SET l1_name = :l1, l2_name = :l2, l3_name = :l3,"
                        " sort_no = :s, created_by = :u, updated_at = CURRENT_TIMESTAMP WHERE id = :i"
                    ),
                    {"l1": l1, "l2": l2, "l3": l3, "s": sno, "u": actor, "i": item_id},
                )
            else:
                conn.execute(
                    text(
                        "UPDATE sup_l1_l2_dict SET l1_name = :l1, l2_name = :l2,"
                        " sort_no = :s, created_by = :u, updated_at = CURRENT_TIMESTAMP WHERE id = :i"
                    ),
                    {"l1": l1, "l2": l2, "s": sno, "u": actor, "i": item_id},
                )
        except IntegrityError:
            label = " / ".join(x for x in (l1, l2, l3) if x)
            return JSONResponse({"error": f"分类词条「{label}」已存在"}, status_code=409)
    return {"ok": True}


async def sup_dict_delete(item_id: int, request: Request):
    """删除分类词条。"""
    _, err = _require_inspector_or_admin(request)
    if err:
        return err
    with engine.begin() as conn:
        res = conn.execute(
            text("DELETE FROM sup_l1_l2_dict WHERE id = :i"), {"i": item_id}
        )
        if not res.rowcount:
            return JSONResponse({"error": "词条不存在"}, status_code=404)
    return {"ok": True}


async def sup_dict_node_update(request: Request):
    """按层级整节点重命名一级或二级业务分类（事务内同步更新全部子词条）。"""
    actor, err = _require_inspector_or_admin(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "请求体须为合法 JSON 对象"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "请求体须为 JSON 对象"}, status_code=400)
    level = str(body.get("level") or "").strip().lower()
    if level == "l1":
        old_l1 = str(body.get("old_l1") or "").strip()
        new_l1 = str(body.get("new_l1") or "").strip()
        if not old_l1 or not new_l1:
            return JSONResponse({"error": "原一级分类与新一级分类名称均不能为空"}, status_code=400)
        if old_l1 == new_l1:
            return {"ok": True, "updated_count": 0}
        with engine.begin() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM sup_l1_l2_dict WHERE l1_name = :o LIMIT 1"),
                {"o": old_l1},
            ).first()
            if not exists:
                return JSONResponse({"error": f"一级分类「{old_l1}」不存在"}, status_code=404)
            try:
                res = conn.execute(
                    text(
                        "UPDATE sup_l1_l2_dict SET l1_name = :n, created_by = :u,"
                        " updated_at = CURRENT_TIMESTAMP WHERE l1_name = :o"
                    ),
                    {"n": new_l1, "u": actor, "o": old_l1},
                )
            except IntegrityError:
                return JSONResponse(
                    {"error": f"目标一级分类「{new_l1}」下已存在同名子分类，无法直接合并重命名"},
                    status_code=409,
                )
            return {"ok": True, "updated_count": int(res.rowcount or 0)}

    if level == "l2":
        l1_name = str(body.get("l1_name") or "").strip()
        old_l2 = str(body.get("old_l2") or "").strip()
        new_l2 = str(body.get("new_l2") or "").strip()
        if not l1_name or not old_l2 or not new_l2:
            return JSONResponse({"error": "一级分类、原二级分类与新二级分类名称均不能为空"}, status_code=400)
        if old_l2 == new_l2:
            return {"ok": True, "updated_count": 0}
        with engine.begin() as conn:
            cur = conn.execute(
                text("SELECT 1 FROM sup_l1_l2_dict WHERE l1_name = :l1 AND l2_name = :o LIMIT 1"),
                {"l1": l1_name, "o": old_l2},
            ).first()
            if not cur:
                return JSONResponse({"error": f"二级分类「{l1_name} / {old_l2}」不存在"}, status_code=404)
            try:
                res = conn.execute(
                    text(
                        "UPDATE sup_l1_l2_dict SET l2_name = :n, created_by = :u,"
                        " updated_at = CURRENT_TIMESTAMP WHERE l1_name = :l1 AND l2_name = :o"
                    ),
                    {"n": new_l2, "u": actor, "l1": l1_name, "o": old_l2},
                )
            except IntegrityError:
                return JSONResponse(
                    {"error": f"一级分类「{l1_name}」下已存在冲突的二级分类「{new_l2}」"},
                    status_code=409,
                )
            return {"ok": True, "updated_count": int(res.rowcount or 0)}

    return JSONResponse({"error": "level 须为 l1 或 l2"}, status_code=400)


async def sup_dict_node_delete(request: Request):
    """按层级整节点删除一级或二级业务分类及其下属子词条（兼容 JSON body 与 query params）。"""
    _, err = _require_inspector_or_admin(request)
    if err:
        return err
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    qp = request.query_params
    level = str(body.get("level") or qp.get("level") or "").strip().lower()
    l1_name = str(body.get("l1_name") or qp.get("l1_name") or "").strip()
    l2_name = str(body.get("l2_name") or qp.get("l2_name") or "").strip()
    with engine.begin() as conn:
        if level == "l1" and l1_name:
            res = conn.execute(
                text("DELETE FROM sup_l1_l2_dict WHERE l1_name = :l1"),
                {"l1": l1_name},
            )
        elif level == "l2" and l1_name and l2_name:
            res = conn.execute(
                text("DELETE FROM sup_l1_l2_dict WHERE l1_name = :l1 AND l2_name = :l2"),
                {"l1": l1_name, "l2": l2_name},
            )
        else:
            return JSONResponse({"error": "请指定有效的层级（l1/l2）及分类名称"}, status_code=400)
        if not res.rowcount:
            return JSONResponse({"error": "目标分类节点不存在"}, status_code=404)
    return {"ok": True, "deleted_count": int(res.rowcount or 0)}


def sup_dict_template(request: Request):
    """下载标准「一二三级分类词库导入模板.xlsx」（含当前词库词条以便增量维护）。"""
    _, err = _require_inspector_or_admin(request)
    if err:
        return err
    wb = Workbook()
    ws = wb.active
    ws.title = "一二三级分类词库"
    head_fill = PatternFill(start_color="EEF6F4", end_color="EEF6F4", fill_type="solid")
    head_font = Font(bold=True, color="006B5B", size=11)
    headers = ["Ⅰ级分类", "Ⅱ级分类", "Ⅲ级分类（可选）", "排序号（可选）"]
    ws.row_dimensions[1].height = 26
    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=h)
        cell.font = head_font
        cell.fill = head_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 30
    ws.column_dimensions["C"].width = 32
    ws.column_dimensions["D"].width = 18

    with engine.connect() as conn:
        items = get_l1_l2_dict_rows(conn)
    sample = items if items else [
        {"l1_name": l1, "l2_name": l2, "l3_name": l3, "sort_no": sno}
        for l1, l2, l3, sno in SEED_L1_L2_L3_DICT[:10]
    ]
    text_align = Alignment(horizontal="left", vertical="center", wrap_text=True)
    num_align = Alignment(horizontal="right", vertical="center")
    for row_idx, it in enumerate(sample, start=2):
        c1 = ws.cell(row=row_idx, column=1, value=it["l1_name"])
        c2 = ws.cell(row=row_idx, column=2, value=it["l2_name"])
        c3 = ws.cell(row=row_idx, column=3, value=it.get("l3_name") or "")
        c4 = ws.cell(row=row_idx, column=4, value=it["sort_no"])
        c1.alignment = text_align
        c2.alignment = text_align
        c3.alignment = text_align
        c4.alignment = num_align

    buf = io.BytesIO()
    wb.save(buf)
    return Response(
        buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "content-disposition": "attachment; filename*=UTF-8''%E4%B8%80%E4%BA%8C%E4%B8%89%E7%BA%A7%E5%88%86%E7%B1%BB%E8%AF%8D%E5%BA%93%E6%A8%A1%E6%9D%BF.xlsx"
        },
    )


def _read_dict_excel_rows(data: bytes) -> list[tuple]:
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        ws = wb.active
        return iter_sheet_rows_bounded(ws)
    finally:
        wb.close()


async def sup_dict_import(request: Request):
    """上传 Excel 批量导入/更新一、二、三级分类标准词库（兼容公文成效亮点表纵向留空延续）。"""
    actor, err = _require_inspector_or_admin(request)
    if err:
        return err
    cl_err = check_content_length_limit(request, label="分类词库 Excel")
    if cl_err is not None:
        return cl_err
    form = await request.form()
    f = form.get("file")
    if f is None or not getattr(f, "filename", ""):
        return JSONResponse({"error": "请选择要导入的 Excel (.xlsx) 文件"}, status_code=400)
    data, size_err = await read_upload_bounded(f, label="分类词库 Excel")
    if size_err is not None:
        return size_err
    try:
        rows = await asyncio.to_thread(_read_dict_excel_rows, data)
    except Exception:
        return JSONResponse({"error": "无法解析 Excel 文件，请使用标准 .xlsx 模板"}, status_code=400)

    if not rows:
        return JSONResponse({"error": "Excel 表格为空"}, status_code=400)

    # 自动识别表头行（支持「Ⅰ级分类 | Ⅱ级分类 | Ⅲ级分类」及「一级标题 | 二级标题 | 三级标题」）
    start_idx = 0
    col_l1, col_l2, col_l3, col_sort = 0, 1, -1, 2
    for idx, r in enumerate(rows[:8]):
        cells = [str(c or "").strip() for c in (r or [])]
        l1_hit = next(
            (i for i, c in enumerate(cells) if any(k in c for k in ("Ⅰ级", "一级", "I级", "l1", "L1"))),
            None,
        )
        l2_hit = next(
            (i for i, c in enumerate(cells) if any(k in c for k in ("Ⅱ级", "二级", "II级", "l2", "L2"))),
            None,
        )
        if l1_hit is not None and l2_hit is not None:
            col_l1, col_l2 = l1_hit, l2_hit
            col_l3 = next(
                (i for i, c in enumerate(cells) if any(k in c for k in ("Ⅲ级", "三级", "III级", "l3", "L3"))),
                -1,
            )
            col_sort = next(
                (i for i, c in enumerate(cells) if "排序" in c or "sort" in c.lower()),
                -1,
            )
            start_idx = idx + 1
            break

    parsed_rows: list[tuple[str, str, str, int]] = []
    seen_keys: dict[tuple[str, str, str], int] = {}
    last_l1 = ""
    last_l2 = ""
    for offset, r in enumerate(rows[start_idx:], start=1):
        if not r:
            continue
        raw_l1 = _clean_dict_heading(r[col_l1] if col_l1 < len(r) and r[col_l1] is not None else "")
        raw_l2 = _clean_dict_heading(r[col_l2] if col_l2 < len(r) and r[col_l2] is not None else "")
        raw_l3 = _clean_dict_heading(r[col_l3] if 0 <= col_l3 < len(r) and r[col_l3] is not None else "")

        if raw_l1:
            if raw_l1 != last_l1:
                last_l2 = ""
            last_l1 = raw_l1
        elif last_l1 and (raw_l2 or raw_l3):
            raw_l1 = last_l1

        if raw_l2:
            last_l2 = raw_l2
        elif last_l2 and raw_l3:
            raw_l2 = last_l2

        if not raw_l1 or not raw_l2:
            continue
        sno = offset * 10
        if 0 <= col_sort < len(r) and r[col_sort] not in (None, ""):
            try:
                sno = int(float(r[col_sort]))
            except (TypeError, ValueError):
                pass
        key = (raw_l1, raw_l2, raw_l3)
        if key in seen_keys:
            parsed_rows[seen_keys[key]] = (raw_l1, raw_l2, raw_l3, sno)
        else:
            seen_keys[key] = len(parsed_rows)
            parsed_rows.append((raw_l1, raw_l2, raw_l3, sno))

    if not parsed_rows:
        return JSONResponse(
            {"error": "未在表格中识别到有效的「Ⅰ级分类 / Ⅱ级分类」数据行"},
            status_code=400,
        )

    added = updated = 0
    with engine.begin() as conn:
        has_l3 = _dict_has_l3_col(conn)
        for l1, l2, l3, sno in parsed_rows:
            if has_l3:
                exists = conn.execute(
                    text(
                        "SELECT id FROM sup_l1_l2_dict"
                        " WHERE l1_name = :l1 AND l2_name = :l2 AND l3_name = :l3"
                    ),
                    {"l1": l1, "l2": l2, "l3": l3},
                ).first()
                if exists:
                    conn.execute(
                        text(
                            "UPDATE sup_l1_l2_dict SET sort_no = :s, created_by = :u,"
                            " updated_at = CURRENT_TIMESTAMP WHERE id = :i"
                        ),
                        {"s": sno, "u": actor, "i": exists.id},
                    )
                    updated += 1
                else:
                    conn.execute(
                        text(
                            "INSERT INTO sup_l1_l2_dict (l1_name, l2_name, l3_name, sort_no, created_by, updated_at)"
                            " VALUES (:l1, :l2, :l3, :s, :u, CURRENT_TIMESTAMP)"
                        ),
                        {"l1": l1, "l2": l2, "l3": l3, "s": sno, "u": actor},
                    )
                    added += 1
            else:
                exists = conn.execute(
                    text(
                        "SELECT id FROM sup_l1_l2_dict WHERE l1_name = :l1 AND l2_name = :l2"
                    ),
                    {"l1": l1, "l2": l2},
                ).first()
                if exists:
                    conn.execute(
                        text(
                            "UPDATE sup_l1_l2_dict SET sort_no = :s, created_by = :u,"
                            " updated_at = CURRENT_TIMESTAMP WHERE id = :i"
                        ),
                        {"s": sno, "u": actor, "i": exists.id},
                    )
                    updated += 1
                else:
                    conn.execute(
                        text(
                            "INSERT INTO sup_l1_l2_dict (l1_name, l2_name, sort_no, created_by, updated_at)"
                            " VALUES (:l1, :l2, :s, :u, CURRENT_TIMESTAMP)"
                        ),
                        {"l1": l1, "l2": l2, "s": sno, "u": actor},
                    )
                    added += 1
        items = get_l1_l2_dict_rows(conn)
    return {
        "ok": True,
        "added": added,
        "updated": updated,
        "imported": added + updated,
        "total": len(items),
        "items": items,
    }
