"""督办场景底座模型网关调用封装（原位 AI 推理、相似任务比对、填报质检）。"""

import json
import os
import re

import httpx


def _call_gateway_chat(system_prompt: str, user_prompt: str, timeout: int = 18) -> str | None:
    """统一调底座模型网关（优先快速档 dsh-fast / DSH_PLATFORM_MODEL，保证页面原位响应迅速）。"""
    gw_url = os.environ.get("DSH_LLM_GATEWAY_URL", "").rstrip("/")
    gw_key = os.environ.get("LITELLM_MASTER_KEY", "")
    gw_model = os.environ.get("DSH_PLATFORM_MODEL", "dsh-fast")
    if not gw_url or not gw_key:
        return None
    for model in dict.fromkeys(["dsh-fast", gw_model, "dsh-std"]):
        try:
            r = httpx.post(
                f"{gw_url}/chat/completions",
                headers={"authorization": f"Bearer {gw_key}"},
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": 0.15,
                    "max_tokens": 900,
                },
                timeout=timeout,
            )
            if r.status_code == 200:
                txt = ((r.json().get("choices") or [{}])[0].get("message") or {}).get("content") or ""
                txt = txt.strip()
                low = txt.lower()
                if txt and "mock" not in low and "echo" not in low:
                    return txt
                return None
            if r.status_code not in (400, 404):
                return None
        except Exception:
            return None
    return None


def _llm_similar(new_text: str, candidates: list[dict]) -> list:
    """模型比对相似任务：返回 [{id, reason}]；任何异常回 []。"""
    url = os.environ.get("DSH_LLM_GATEWAY_URL", "").rstrip("/")
    key = os.environ.get("LITELLM_MASTER_KEY", "")
    model = os.environ.get("DSH_PLATFORM_MODEL", "intranet-chat")
    if not url or not key or not candidates:
        return []
    cand = "\n".join(
        f"{c['id']}|{c['title']}|{c.get('deadline') or ''}"
        for c in candidates)
    try:
        r = httpx.post(
            f"{url}/chat/completions",
            headers={"authorization": f"Bearer {key}"},
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content":
                     "你是任务相似比对员。从新任务和候选清单里找出"
                     "实质相同的任务（同一件事换个说法/换个部门）。"
                     "只回 JSON 数组：[{\"id\":候选id,\"reason\":\"理由\"}]，"
                     "没有就回 []"},
                    {"role": "user", "content":
                     f"新任务：{new_text}\n候选（id|标题|时限）：\n{cand}"},
                ],
                "temperature": 0,
            },
            timeout=30,
        )
        if r.status_code != 200:
            return []
        content = (
            r.json().get("choices") or [{}]
        )[0].get("message", {}).get("content") or ""
        hit = re.search(r"\[.*\]", content, re.S)
        if not hit:
            return []
        out = json.loads(hit.group(0))
        if not isinstance(out, list):
            return []
        valid = {c["id"] for c in candidates}
        return [
            {"id": int(o["id"]), "reason": str(o.get("reason") or "")}
            for o in out
            if isinstance(o, dict) and o.get("id") in valid
        ]
    except Exception:
        return []


def _llm_check(payload_text: str) -> dict | None:
    """平台后端经模型网关做质检判断；任何异常返回 None——
    检测失败不影响提交。"""
    url = os.environ.get("DSH_LLM_GATEWAY_URL", "").rstrip("/")
    key = os.environ.get("LITELLM_MASTER_KEY", "")
    model = os.environ.get("DSH_PLATFORM_MODEL", "intranet-chat")
    if not url or not key:
        return None
    try:
        r = httpx.post(
            f"{url}/chat/completions",
            headers={"authorization": f"Bearer {key}"},
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content":
                     "你是督办填报质检员，重点检查三类问题："
                     "1) 空话套话（只有套话无具体数据/动作/产出）；"
                     "2) 进度滞后（结合本次填报周期与完成时限，形象进度明显滞后或未呼应节点里程碑）；"
                     "3) 回避新要求（存在最新要求但填报内容避而不谈）。"
                     "只回 JSON："
                     '{"has_issue":true/false,"category":'
                     '"空话套话|进度滞后|回避新要求|无",'
                     '"opinion":"一段具体诊断意见"}'},
                    {"role": "user", "content": payload_text},
                ],
                "temperature": 0,
            },
            timeout=30,
        )
        if r.status_code != 200:
            return None
        content = (
            r.json().get("choices") or [{}]
        )[0].get("message", {}).get("content") or ""
        hit = re.search(r"\{.*\}", content, re.S)
        if not hit:
            return None
        out = json.loads(hit.group(0))
        return {
            "has_issue": bool(out.get("has_issue")),
            "category": out.get("category"),
            "opinion": str(out.get("opinion") or "")[:2000],
        }
    except Exception:
        return None

