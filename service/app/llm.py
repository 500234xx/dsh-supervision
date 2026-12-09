"""督办场景底座模型网关调用封装（严守 Fail-Loud 零兜底铁律）。

规则：
- 统一通过底座唯一模型网关 `${DSH_LLM_BASE_URL | DSH_LLM_GATEWAY_URL | DSH_OPEN_API_URL/llm/v1}` 调用（标准根路径自动拼接 `/chat/completions`，已是 `/chat/completions` 或自定义精确路径时直连不盲拼）；
- 仅在显式配置 `DSH_LLM_REASONING_EFFORT` 或调用方传参时注入 `reasoning_effort`（默认由平台模型档位自行管理思考模式），若上游返回 400 或 422 则自动去除该参数重试一次；
- 默认启用有界读取超时 `DSH_LLM_READ_TIMEOUT`（默认 180s），杜绝推理卡死导致线程与连接永久挂起；
- 自动剥离 `<think>...</think>` 思考标签并兼容结构化 content 数组、空 content + `reasoning_content` / `finish_reason=length` 等思考模型响应；
- 严禁任何按行正则硬切、默认部门填充、假日期编造或固定模板拼凑式静默兜底；
- 遇超时、网关不可达、HTTP 非 200 或结构化 JSON 解析失败时，直接抛出 `LLMServiceError`
  由路由层返回明确中文错误信息（502/503/504/422）供前端展示错误横幅与「重试」按钮。
"""

import json
import os
import re
import urllib.parse

import httpx

from app.db import http_post

_THINK_BLOCK_RE = re.compile(r"<think\b[^>]*>.*?</think>", flags=re.IGNORECASE | re.DOTALL)
_UNCLOSED_THINK_RE = re.compile(r"<think\b[^>]*>.*", flags=re.IGNORECASE | re.DOTALL)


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
    """只要携带了 reasoning_effort 且上游返回 400 或 422（无论错误文案语言），均允许去除该参数重试一次。"""
    return getattr(resp, "status_code", None) in (400, 422)


def _resolve_chat_completions_url(gw_url: str) -> str:
    """解析模型网关请求地址：
    - 已以 `/chat/completions` 结尾时直接发送；
    - 路径为空或以 `/v1` 结尾（如 `/v1`、`/llm/v1`、`/api/open/v1/llm/v1`）时拼接 `/chat/completions`；
    - 其他非标准自定义精确路径（非空且不以 `/v1` 结尾）直接按原路径发送，避免盲拼 404。
    """
    base = str(gw_url or "").strip().rstrip("/")
    if not base:
        return base
    if base.endswith("/chat/completions"):
        return base
    parsed = urllib.parse.urlsplit(base)
    path = (parsed.path or "").rstrip("/")
    if not path or path == "/v1" or path.endswith("/v1"):
        return f"{base}/chat/completions"
    return base


def _resolve_reasoning_effort(reasoning_effort: str | None) -> str:
    """解析 reasoning_effort：默认不注入（由平台模型档位控制），仅在显式传参或配置 DSH_LLM_REASONING_EFFORT 时启用。"""
    if reasoning_effort is not None:
        return str(reasoning_effort).strip()
    return (os.environ.get("DSH_LLM_REASONING_EFFORT") or "").strip()


def _resolve_llm_read_timeout(default: float = 180.0) -> float:
    raw = (os.environ.get("DSH_LLM_READ_TIMEOUT") or "").strip()
    if raw:
        try:
            val = float(raw)
            if val > 0:
                return val
        except ValueError:
            pass
    return default


def _resolve_llm_timeout(timeout: float | None) -> httpx.Timeout | float:
    """解析大模型请求超时：支持显式传参、DSH_LLM_TIMEOUT 总超时或 DSH_LLM_READ_TIMEOUT（默认 180s 有界读取超时）。"""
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
    return httpx.Timeout(
        connect=30.0,
        read=_resolve_llm_read_timeout(180.0),
        write=60.0,
        pool=30.0,
    )


def _strip_think_blocks(text: str) -> str:
    """剥离思考模型输出的 <think>...</think>（及未闭合尾部 <think>...）块，保留干净最终正文。"""
    if not text:
        return ""
    cleaned = _THINK_BLOCK_RE.sub("", text)
    if "<think" in cleaned.lower():
        cleaned = _UNCLOSED_THINK_RE.sub("", cleaned)
    return cleaned.strip()


def _extract_message_text(raw_content) -> str:
    """兼容字符串与 OpenAI/多模态 list-of-parts 格式的 message.content。"""
    if isinstance(raw_content, str):
        return raw_content
    if isinstance(raw_content, list):
        parts: list[str] = []
        for item in raw_content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                part_type = str(item.get("type") or "").strip().lower()
                if part_type in ("thinking", "reasoning"):
                    continue
                txt = item.get("text")
                if txt is None:
                    txt = item.get("content")
                if isinstance(txt, str) and txt:
                    parts.append(txt)
        return "\n".join(parts)
    return ""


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
    reasoning_effort: str | None = None,
) -> str:
    """调用底座模型网关获取文本回复；异常直接抛 LLMServiceError。"""
    gw_url, gw_key, models = _gateway_candidates()
    endpoint_url = _resolve_chat_completions_url(gw_url)
    eff_timeout = _resolve_llm_timeout(timeout)
    eff_max_tokens = _resolve_llm_max_tokens(max_tokens)
    eff_reasoning = _resolve_reasoning_effort(reasoning_effort)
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
            {**base_json, "reasoning_effort": eff_reasoning}
            if eff_reasoning
            else base_json
        )
        try:
            r = http_post(
                endpoint_url,
                headers={"authorization": f"Bearer {gw_key}"},
                json=req_json,
                timeout=eff_timeout,
            )
            if eff_reasoning and _is_reasoning_effort_unsupported(r):
                r = http_post(
                    endpoint_url,
                    headers={"authorization": f"Bearer {gw_key}"},
                    json=base_json,
                    timeout=eff_timeout,
                )
        except httpx.TimeoutException as exc:
            if isinstance(eff_timeout, (int, float)):
                timeout_hint = f"（>{int(eff_timeout)}s）"
            elif isinstance(eff_timeout, httpx.Timeout) and eff_timeout.read:
                timeout_hint = f"（>{int(eff_timeout.read)}s）"
            else:
                timeout_hint = ""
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
                err_body = r.json()
                err_obj = err_body.get("error") if isinstance(err_body, dict) else None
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

        if not isinstance(payload, dict):
            raise LLMServiceError(
                "大模型网关返回了非法 JSON 结构，请点击「重试」。",
                status_code=502,
            )

        raw_choices = payload.get("choices")
        first_choice = (
            raw_choices[0]
            if isinstance(raw_choices, list) and len(raw_choices) > 0 and isinstance(raw_choices[0], dict)
            else {}
        )
        msg = first_choice.get("message")
        if not isinstance(msg, dict):
            msg = {}
        raw_text = _extract_message_text(msg.get("content"))
        content = _strip_think_blocks(raw_text)
        finish_reason = str(first_choice.get("finish_reason") or "").strip().lower()
        has_reasoning = bool(
            str(msg.get("reasoning_content") or msg.get("reasoning") or "").strip()
        )
        if not content:
            if finish_reason == "length" and has_reasoning:
                raise LLMServiceError(
                    "大模型思考过程过长并达到输出长度上限（finish_reason=length），未生成最终正文，请点击「重试」或联系管理员调大输出上限。",
                    status_code=502,
                )
            if finish_reason == "length":
                raise LLMServiceError(
                    "大模型输出达到长度上限且未返回有效正文（finish_reason=length），请点击「重试」。",
                    status_code=502,
                )
            if has_reasoning:
                raise LLMServiceError(
                    "大模型仅返回了思考过程（reasoning_content）而未生成最终正文，请点击「重试」。",
                    status_code=502,
                )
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
    text = _strip_think_blocks(raw)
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
    reasoning_effort: str | None = None,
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
