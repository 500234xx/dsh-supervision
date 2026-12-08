"""督办场景底座模型网关调用封装（严守 Fail-Loud 零兜底铁律）。

规则：
- 统一通过底座唯一模型网关 `${DSH_LLM_BASE_URL | DSH_LLM_GATEWAY_URL | DSH_OPEN_API_URL/llm/v1}/chat/completions` 调用；
- 默认注入 `"reasoning_effort": "minimal"` 消除推理模型冗余长思维链耗时（若上游模型返回 400 不支持该参数则自动无该参数重试一次）；
- 严禁任何按行正则硬切、默认部门填充、假日期编造或固定模板拼凑式静默兜底；
- 遇超时、网关不可达、HTTP 非 200 或结构化 JSON 解析失败时，直接抛出 `LLMServiceError`
  由路由层返回明确中文错误信息（502/503/504/422）供前端展示错误横幅与「重试」按钮。
"""

import json
import os
import re

import httpx

from app.db import http_post


class LLMServiceError(Exception):
    """大模型调用或结构化输出解析异常（Fail-Loud）。"""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _gateway_candidates() -> tuple[str, str, list[str]]:
    open_api = (os.environ.get("DSH_OPEN_API_URL") or "").strip().rstrip("/")
    plat_url = (
        os.environ.get("DSH_PLATFORM_URL")
        or os.environ.get("DSH_PLATFORM_INTERNAL_URL")
        or ""
    ).strip().rstrip("/")
    fallback_open_llm = (
        f"{open_api}/llm/v1"
        if open_api
        else (f"{plat_url}/api/open/v1/llm/v1" if plat_url else "")
    )
    gw_url = (
        os.environ.get("DSH_LLM_BASE_URL")
        or os.environ.get("DSH_LLM_GATEWAY_URL")
        or fallback_open_llm
    ).strip().rstrip("/")
    gw_key = (
        os.environ.get("DSH_LLM_API_KEY")
        or os.environ.get("DSH_SERVICE_TOKEN")
        or os.environ.get("LITELLM_MASTER_KEY")
        or ""
    ).strip()
    gw_model = (
        os.environ.get("DSH_PLATFORM_MODEL")
        or os.environ.get("DSH_DEFAULT_MODEL")
        or os.environ.get("DSH_LLM_MODEL")
        or "dsh-default"
    ).strip() or "dsh-default"
    if not gw_url or not gw_key:
        raise LLMServiceError(
            "平台模型网关未配置（缺少 DSH_OPEN_API_URL / DSH_LLM_BASE_URL 或 DSH_SERVICE_TOKEN 访问密钥），请联系管理员检查模型池配置。",
            status_code=503,
        )
    return gw_url, gw_key, [gw_model]


def _is_reasoning_effort_unsupported(resp: httpx.Response) -> bool:
    if resp.status_code != 400:
        return False
    low = (resp.text or "").lower()
    return "reasoning_effort" in low or (
        "reasoning" in low
        and any(k in low for k in ("unsupported", "unknown", "unrecognized", "extra_forbidden", "invalid"))
    )


def _resolve_llm_timeout(timeout: float | None) -> httpx.Timeout | float:
    """解析大模型请求超时：默认不设读取超时上限，仅在显式传参或配置 DSH_LLM_TIMEOUT (>0) 时启用。"""
    if timeout is not None and timeout > 0:
        return float(timeout)
    raw = (os.environ.get("DSH_LLM_TIMEOUT") or "").strip()
    if raw:
        try:
            val = float(raw)
            if val > 0:
                return val
        except ValueError:
            pass
    return httpx.Timeout(connect=30.0, read=None, write=60.0, pool=30.0)


def _resolve_llm_max_tokens(max_tokens: int | None) -> int | None:
    """解析大模型输出上限：默认不人工截断（不传 max_tokens），仅在显式传参或配置 DSH_LLM_MAX_TOKENS (>0) 时传递。"""
    if max_tokens is not None and max_tokens > 0:
        return int(max_tokens)
    raw = (os.environ.get("DSH_LLM_MAX_TOKENS") or "").strip()
    if raw:
        try:
            val = int(raw)
            if val > 0:
                return val
        except ValueError:
            pass
    return None


def call_gateway_text(
    system_prompt: str,
    user_prompt: str,
    *,
    timeout: float | None = None,
    max_tokens: int | None = None,
    temperature: float = 0.1,
    reasoning_effort: str | None = "minimal",
) -> str:
    """调用底座模型网关获取文本回复；异常直接抛 LLMServiceError。"""
    gw_url, gw_key, models = _gateway_candidates()
    eff_timeout = _resolve_llm_timeout(timeout)
    eff_max_tokens = _resolve_llm_max_tokens(max_tokens)
    last_err: LLMServiceError | None = None

    for model in models:
        base_json: dict = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
        }
        if eff_max_tokens is not None:
            base_json["max_tokens"] = eff_max_tokens
        req_json = (
            {**base_json, "reasoning_effort": reasoning_effort}
            if reasoning_effort
            else base_json
        )
        try:
            r = http_post(
                f"{gw_url}/chat/completions",
                headers={"authorization": f"Bearer {gw_key}"},
                json=req_json,
                timeout=eff_timeout,
            )
            if reasoning_effort and _is_reasoning_effort_unsupported(r):
                r = http_post(
                    f"{gw_url}/chat/completions",
                    headers={"authorization": f"Bearer {gw_key}"},
                    json=base_json,
                    timeout=eff_timeout,
                )
        except httpx.TimeoutException as exc:
            timeout_hint = f"（>{int(eff_timeout)}s）" if isinstance(eff_timeout, (int, float)) else ""
            raise LLMServiceError(
                f"大模型推理响应超时{timeout_hint}，请点击「重试」再次发起。",
                status_code=504,
            ) from exc
        except httpx.HTTPError as exc:
            raise LLMServiceError(
                f"无法连接平台模型网关（{exc.__class__.__name__}），请检查模型网关状态后点击「重试」。",
                status_code=502,
            ) from exc

        if r.status_code in (400, 404) and model != models[-1]:
            last_err = LLMServiceError(
                f"模型网关未找到模型 {model}（HTTP {r.status_code}）",
                status_code=502,
            )
            continue

        if r.status_code != 200:
            detail = ""
            try:
                err_obj = r.json().get("error")
                if isinstance(err_obj, dict):
                    detail = str(err_obj.get("message") or "")[:160]
                elif err_obj:
                    detail = str(err_obj)[:160]
            except Exception:
                detail = (r.text or "").strip()[:160]
            suffix = f"：{detail}" if detail else ""
            raise LLMServiceError(
                f"大模型服务返回异常（HTTP {r.status_code}{suffix}），请点击「重试」。",
                status_code=502,
            )

        try:
            payload = r.json()
        except Exception as exc:
            raise LLMServiceError(
                "大模型网关返回了非 JSON 响应体，请点击「重试」。",
                status_code=502,
            ) from exc

        content = (
            ((payload.get("choices") or [{}])[0].get("message") or {}).get("content")
            or ""
        ).strip()
        if not content:
            raise LLMServiceError(
                "大模型未返回有效文本内容，请点击「重试」。",
                status_code=502,
            )
        return content

    raise last_err or LLMServiceError("大模型服务不可用，请点击「重试」。", status_code=502)


def _next_non_ws(text: str, start: int) -> tuple[str, int]:
    n = len(text)
    i = start
    while i < n and text[i] in " \t\r\n":
        i += 1
    return (text[i], i) if i < n else ("", n)


def _repair_json_syntax(text: str) -> str:
    """无损修复大模型 JSON 输出中的常见纯语法瑕疵（绝不编造或删改业务内容）：
    1) 字符串值内部未转义的英文半角双引号（如 "1388"、"235"）自动转义为 \"；
    2) 字符串值内部的原始换行/回车/制表符转义为 \\n / \\r / \\t；
    3) 对象/数组末尾多余逗号（如 ,} / ,]）清理。
    """
    out: list[str] = []
    n = len(text)
    in_str = False
    escaped = False
    i = 0
    while i < n:
        ch = text[i]
        if in_str:
            if escaped:
                out.append(ch)
                escaped = False
            elif ch == "\\":
                out.append(ch)
                escaped = True
            elif ch == "\n":
                out.append("\\n")
            elif ch == "\r":
                out.append("\\r")
            elif ch == "\t":
                out.append("\\t")
            elif ch == '"':
                nxt, nxt_idx = _next_non_ws(text, i + 1)
                is_closing = False
                if nxt in ("", ":", "}", "]"):
                    is_closing = True
                elif nxt == ",":
                    after_comma, _ = _next_non_ws(text, nxt_idx + 1)
                    if after_comma in ('"', "{", "[", "}", "]", "-", "t", "f", "n") or (
                        after_comma and after_comma.isdigit()
                    ):
                        is_closing = True
                if is_closing:
                    out.append('"')
                    in_str = False
                else:
                    out.append('\\"')
            else:
                out.append(ch)
        else:
            if ch == '"':
                in_str = True
                out.append(ch)
            elif ch == ",":
                nxt, _ = _next_non_ws(text, i + 1)
                if nxt in ("}", "]"):
                    i += 1
                    continue
                out.append(ch)
            else:
                out.append(ch)
        i += 1
    return "".join(out)


def _extract_json_value(raw: str, expect_type: type):
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
    candidates = []
    if fence:
        candidates.append(fence.group(1).strip())
    candidates.append(text)
    if expect_type is list:
        m = re.search(r"\[.*\]", text, flags=re.DOTALL)
        if m:
            candidates.append(m.group(0))
    elif expect_type is dict:
        m = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if m:
            candidates.append(m.group(0))

    for cand in candidates:
        try:
            val = json.loads(cand)
            if isinstance(val, expect_type):
                return val
        except Exception:
            pass
        try:
            repaired = _repair_json_syntax(cand)
            val = json.loads(repaired)
            if isinstance(val, expect_type):
                return val
        except Exception:
            continue
    return None


def call_gateway_json(
    system_prompt: str,
    user_prompt: str,
    *,
    expect_type: type = dict,
    timeout: float | None = None,
    max_tokens: int | None = None,
    temperature: float = 0.05,
    reasoning_effort: str | None = "minimal",
):
    """调用底座模型网关并解析结构化 JSON 输出；非结构化或不可解析时直接抛 LLMServiceError。"""
    raw = call_gateway_text(
        system_prompt,
        user_prompt,
        timeout=timeout,
        max_tokens=max_tokens,
        temperature=temperature,
        reasoning_effort=reasoning_effort,
    )
    parsed = _extract_json_value(raw, expect_type)
    if parsed is None:
        preview = raw.replace("\n", " ")[:120]
        raise LLMServiceError(
            f"大模型返回内容未通过结构化格式校验（返回摘要：{preview}），请点击「重试」。",
            status_code=422,
        )
    return parsed


def llm_check_report(payload_text: str) -> dict:
    """填报三类问题质量检测（Fail-Loud）：
    1) 空话套话  2) 进度滞后或里程碑未呼应  3) 回避最新要求。
    """
    out = call_gateway_json(
        "你是督办填报质检员，重点检查三类问题："
        "1) 空话套话（只有套话无具体数据/动作/产出）；"
        "2) 进度滞后（结合本次填报周期、完成标准与完成时限，形象进度明显滞后或当月里程碑未呼应）；"
        "3) 回避新要求（存在领导最新要求但填报内容避而不谈）。"
        "严格只返回合法 JSON 对象："
        '{"has_issue":true/false,"category":"空话套话|进度滞后|回避新要求|无","opinion":"具体诊断意见"}',
        payload_text,
        expect_type=dict,
        temperature=0.0,
    )
    return {
        "has_issue": bool(out.get("has_issue")),
        "category": str(out.get("category") or "无"),
        "opinion": str(out.get("opinion") or "")[:2000],
    }


LINK_RELATION_LABELS: dict[str, str] = {
    "equal": "等于",
    "contains": "包含",
    "contained_by": "被包含",
}


def llm_similar_tasks(new_text: str, candidates: list[dict]) -> list[dict]:
    """相似任务智能比对推荐（Fail-Loud）：返回 [{id, code, title, relation, relation_label, reason}]。"""
    if not candidates:
        return []
    cand_lines = "\n".join(
        f"{c['id']}|{c.get('code') or ''}|{c['title']}|{c.get('deadline') or ''}"
        for c in candidates
    )
    out = call_gateway_json(
        "你是任务关联关系比对员。请从候选清单中找出与当前任务实质相同、包含或被包含的关联任务，并明确两者关系：\n"
        "- equal：实质为同一项任务（等价/同源）；\n"
        "- contains：当前任务范围更大，包含该候选任务（当前任务是上位总任务，候选是子任务）；\n"
        "- contained_by：当前任务是该候选任务的细化子任务（当前任务被候选任务包含）。\n"
        '严格只返回合法 JSON 数组：[{"id":候选id,"relation":"equal|contains|contained_by","reason":"关联理由"}]，无关联项返回 []。',
        f"当前任务：{new_text}\n候选（id|任务编号|标题|时限）：\n{cand_lines}",
        expect_type=list,
        temperature=0.0,
    )
    by_id = {int(c["id"]): c for c in candidates}
    results = []
    for item in out:
        if not isinstance(item, dict):
            continue
        try:
            cid = int(item.get("id"))
        except (TypeError, ValueError):
            continue
        if cid in by_id:
            c = by_id[cid]
            raw_rel = str(item.get("relation") or "equal").strip().lower()
            rel = raw_rel if raw_rel in LINK_RELATION_LABELS else "equal"
            results.append(
                {
                    "id": cid,
                    "code": c.get("code") or "",
                    "title": c.get("title") or "",
                    "category_name": c.get("category_name") or "",
                    "relation": rel,
                    "relation_label": LINK_RELATION_LABELS[rel],
                    "reason": str(item.get("reason") or "内容高度相关").strip(),
                }
            )
    return results
