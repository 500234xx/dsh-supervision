"""文档转纯净全文模块（Fail-Loud 去噪规则，复用底座开放文档与视觉网关 + 本地离线双模）。

上传的 Word (.doc / .docx) / PDF / OFD 文件解析规则：
1. 开放网关寻址：优先读取 `DSH_OPEN_API_URL`，未显式配置时默认回退 `${PLATFORM_INTERNAL_URL}/api/open/v1`；
2. `.doc` 与 `.ofd` 优先调用开放网关 `POST /doc/extract`；
3. 当 `.ofd` 或扫描版无文本层 `.pdf` 未能直接提取到文字时，自动调用开放网关 `POST /doc/convert`（`png_pages`）与 `POST /vision/ocr` 逐页识别文字；
   若外部 `vision` 未配置返回 `503`，显式抛出 `VisionOCRUnavailableError`，向前端返回清晰可读中文提示，严禁伪造文本；
4. 离线环境或未开启开放网关时，`.docx / .pdf` 支持使用本地 `MarkItDown` 或 `python-docx` + `pypdf` 提取原生文字层；
5. 彻底剥离内嵌 `data:image/...;base64,...`、Markdown data-URI 图片及 HTML base64 `<img>` 噪音，保留 100% 干净正文；
6. 无有效可提取文字时显式抛出 `NoTextExtracted`，由调用侧向前端返回可读中文错误。
"""

from __future__ import annotations

import base64
import io
import os
import re

import httpx

from app.db import PLATFORM_INTERNAL_URL

try:
    from markitdown import MarkItDown
except ImportError:  # pragma: no cover - dsh-web-platform:local 离线底座镜像无 markitdown
    MarkItDown = None  # type: ignore[assignment]

_DOC_EXTS = {".doc", ".docx", ".pdf", ".ofd", ".txt", ".md"}
_CTRL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")
_UNSAFE_FS_RE = re.compile(r'[<>:"|?*]+')


def sanitize_filename(raw_name: str | None, fallback: str = "attachment") -> str:
    """安全清洗上传/下载文件名：剥离控制字符、目录路径分隔符与 '..' 段，防路径穿越与响应头注入。"""
    cleaned = _CTRL_CHARS_RE.sub("", str(raw_name or "")).replace("\\", "/")
    base = cleaned.split("/")[-1].strip()
    base = base.strip(". ")
    base = _UNSAFE_FS_RE.sub("_", base)
    base = re.sub(r"\s+", " ", base).strip()
    if not base or base in {".", ".."}:
        return fallback
    if len(base) > 180:
        if "." in base:
            stem, ext = base.rsplit(".", 1)
            ext_part = "." + ext[:20]
            base = stem[: max(1, 180 - len(ext_part))] + ext_part
        else:
            base = base[:180]
    return base


_MD_DATA_IMAGE_RE = re.compile(
    r"!\[[^\]]*\]\(\s*data:[^)]+\)", flags=re.IGNORECASE | re.DOTALL
)
_HTML_DATA_IMG_RE = re.compile(
    r"<img\b[^>]*\bsrc\s*=\s*['\"]data:[^'\"]+['\"][^>]*>",
    flags=re.IGNORECASE | re.DOTALL,
)
_RAW_DATA_URI_RE = re.compile(
    r"data:[a-zA-Z0-9/+.-]+;base64,[A-Za-z0-9+/=\s]{24,}",
    flags=re.IGNORECASE,
)
_MULTI_BLANK_RE = re.compile(r"\n{3,}")


class NoTextExtracted(Exception):
    """文件读得出但无有效可提取文字（扫描件、纯图片等）。"""


class VisionOCRUnavailableError(RuntimeError):
    """平台外部视觉 OCR 服务未配置或返回 503 不可用。"""


def is_doc_name(filename: str) -> bool:
    return any(str(filename or "").lower().endswith(e) for e in _DOC_EXTS)


def clean_extracted_text(raw: str) -> str:
    """剥离内嵌 Base64 图像与冗余空白，保留 100% 业务正文。"""
    if not raw:
        return ""
    cleaned = _MD_DATA_IMAGE_RE.sub("", raw)
    cleaned = _HTML_DATA_IMG_RE.sub("", cleaned)
    cleaned = _RAW_DATA_URI_RE.sub("", cleaned)
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = _MULTI_BLANK_RE.sub("\n\n", cleaned)
    return cleaned.strip()


def _resolve_open_api_url() -> tuple[str, bool]:
    """返回 (open_api_url, is_explicit)。未显式设置 DSH_OPEN_API_URL 时回退 ${PLATFORM_INTERNAL_URL}/api/open/v1。"""
    explicit = (os.environ.get("DSH_OPEN_API_URL") or "").strip().rstrip("/")
    if explicit:
        return explicit, True
    plat = (
        os.environ.get("DSH_PLATFORM_INTERNAL_URL")
        or os.environ.get("DSH_PLATFORM_URL")
        or PLATFORM_INTERNAL_URL
        or "http://platform:8000"
    ).strip().rstrip("/")
    return f"{plat}/api/open/v1", False


def _open_gateway_headers() -> dict[str, str]:
    token = (
        os.environ.get("DSH_OPEN_API_KEY")
        or os.environ.get("DSH_SUPERVISION_API_TOKEN")
        or os.environ.get("DSH_SERVICE_TOKEN")
        or ""
    ).strip()
    return {"Authorization": f"Bearer {token}"} if token else {}


def _extract_error_detail(resp) -> str:
    try:
        body = resp.json()
        if isinstance(body, dict):
            msg = body.get("error") or body.get("detail") or body.get("message")
            if msg:
                return str(msg).strip()
    except Exception:
        pass
    return (getattr(resp, "text", "") or "").strip()[:200]


def _env_timeout(env_name: str, default: float) -> float:
    raw = (os.environ.get(env_name) or "").strip()
    if not raw:
        return default
    try:
        val = float(raw)
        return val if val >= 1.0 else default
    except ValueError:
        return default


def _extract_via_open_gateway(filename: str, data: bytes, *, open_url: str | None = None) -> str:
    target_url = open_url or _resolve_open_api_url()[0]
    headers = _open_gateway_headers()
    safe_name = sanitize_filename(filename, fallback="document.docx")
    extract_timeout = _env_timeout("DSH_DOC_EXTRACT_TIMEOUT", 90.0)
    payload = {
        "filename": safe_name,
        "content_base64": base64.b64encode(data).decode("ascii"),
        "include_chunks": False,
    }
    resp = httpx.post(
        f"{target_url}/doc/extract",
        headers=headers,
        json=payload,
        timeout=extract_timeout,
    )
    if resp.status_code == 503:
        detail = _extract_error_detail(resp)
        raise VisionOCRUnavailableError(
            detail or "平台开放文档解析服务暂不可用（503），请检查平台公共能力配置后重试。"
        )
    if resp.status_code != 200:
        err_msg = _extract_error_detail(resp)
        raise RuntimeError(err_msg or f"开放文档解析服务返回 HTTP {resp.status_code}")
    body = resp.json()
    return str(body.get("markdown") or body.get("text") or "")


def _parse_png_pages(body: dict) -> list[str]:
    """兼容从 /doc/convert (png_pages) 响应体提取有序页图 Base64 数组。"""
    pages_raw = (
        body.get("pages")
        or body.get("png_pages")
        or body.get("images")
        or []
    )
    out: list[str] = []
    if isinstance(pages_raw, list):
        for item in pages_raw:
            if isinstance(item, str) and item.strip():
                b64 = item.split(",", 1)[1] if item.startswith("data:") and "," in item else item
                out.append(b64.strip())
            elif isinstance(item, dict):
                raw_b64 = (
                    item.get("content_base64")
                    or item.get("image_base64")
                    or item.get("png_base64")
                    or item.get("base64")
                    or item.get("data")
                    or ""
                )
                if isinstance(raw_b64, str) and raw_b64.strip():
                    b64 = (
                        raw_b64.split(",", 1)[1]
                        if raw_b64.startswith("data:") and "," in raw_b64
                        else raw_b64
                    )
                    out.append(b64.strip())
    elif isinstance(body.get("content_base64"), str) and body["content_base64"].strip():
        out.append(body["content_base64"].strip())
    return out


def _ocr_via_open_gateway(filename: str, data: bytes, *, open_url: str | None = None) -> str:
    """对 .ofd 或无文本层扫描件 PDF 调用 /doc/convert (png_pages) + /vision/ocr 逐页提取文字。"""
    target_url = open_url or _resolve_open_api_url()[0]
    headers = _open_gateway_headers()
    safe_name = sanitize_filename(filename, fallback="document.pdf")
    b64_doc = base64.b64encode(data).decode("ascii")
    convert_timeout = _env_timeout("DSH_DOC_CONVERT_TIMEOUT", 120.0)
    ocr_timeout = _env_timeout("DSH_VISION_OCR_TIMEOUT", 90.0)

    conv_resp = httpx.post(
        f"{target_url}/doc/convert",
        headers=headers,
        json={
            "filename": safe_name,
            "content_base64": b64_doc,
            "target_format": "png_pages",
        },
        timeout=convert_timeout,
    )
    if conv_resp.status_code == 422:
        conv_resp = httpx.post(
            f"{target_url}/doc/convert",
            headers=headers,
            json={
                "filename": safe_name,
                "content_base64": b64_doc,
                "format": "png_pages",
            },
            timeout=convert_timeout,
        )
    if conv_resp.status_code == 503:
        detail = _extract_error_detail(conv_resp)
        raise VisionOCRUnavailableError(
            detail
            or "平台文档版式转图服务（doc/convert）暂未就绪（503），请联系平台管理员检查公共文档转换服务。"
        )
    if conv_resp.status_code != 200:
        detail = _extract_error_detail(conv_resp)
        raise RuntimeError(detail or f"平台文档转页图服务返回 HTTP {conv_resp.status_code}")

    png_pages = _parse_png_pages(conv_resp.json() or {})
    if not png_pages:
        raise NoTextExtracted(filename)

    page_texts: list[str] = []
    for idx, page_b64 in enumerate(png_pages, start=1):
        ocr_resp = httpx.post(
            f"{target_url}/vision/ocr",
            headers=headers,
            json={
                "filename": f"page_{idx}.png",
                "image_base64": page_b64,
                "content_base64": page_b64,
            },
            timeout=ocr_timeout,
        )
        if ocr_resp.status_code == 422:
            ocr_resp = httpx.post(
                f"{target_url}/vision/ocr",
                headers=headers,
                json={"image_base64": page_b64},
                timeout=ocr_timeout,
            )
        if ocr_resp.status_code == 503:
            detail = _extract_error_detail(ocr_resp)
            raise VisionOCRUnavailableError(
                "平台视觉识别服务（vision/ocr）暂未配置或不可用（503），无法识别扫描件 PDF 或影印版 OFD 文字。"
                + (f"（详情：{detail}）" if detail else "请联系平台管理员在后台配置视觉识别节点，或上传含可提取文字层的电子公文。")
            )
        if ocr_resp.status_code != 200:
            detail = _extract_error_detail(ocr_resp)
            raise RuntimeError(detail or f"平台视觉 OCR 服务返回 HTTP {ocr_resp.status_code}")

        ocr_body = ocr_resp.json() or {}
        txt = str(
            ocr_body.get("text")
            or ocr_body.get("markdown")
            or ocr_body.get("content")
            or ""
        ).strip()
        if not txt and isinstance(ocr_body.get("lines"), list):
            txt = "\n".join(str(x).strip() for x in ocr_body["lines"] if str(x).strip())
        if txt:
            page_texts.append(txt)

    return "\n\n".join(page_texts)


def _extract_local_office_or_pdf(ext: str | None, data: bytes) -> str:
    if MarkItDown is not None:
        md = MarkItDown()
        result = md.convert(io.BytesIO(data), file_extension=ext)
        return result.text_content or ""
    if ext == ".docx":
        from docx import Document

        doc = Document(io.BytesIO(data))
        parts: list[str] = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
        for tbl in doc.tables:
            for row in tbl.rows:
                cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                if any(cells):
                    parts.append(" | ".join(cells))
        return "\n\n".join(parts)
    if ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        pages = [(pg.extract_text() or "").strip() for pg in reader.pages]
        return "\n\n".join(p for p in pages if p)
    raise RuntimeError(f"不支持离线本地解析的文件类型：{ext or '未知'}")


def extract_text(filename: str, data: bytes) -> str:
    """转成去噪纯文本；外部视觉未配置抛 VisionOCRUnavailableError；转不出文字抛 NoTextExtracted。"""
    ext = (
        "." + filename.rsplit(".", 1)[-1].lower()
        if "." in (filename or "")
        else None
    )
    open_url, open_explicit = _resolve_open_api_url()

    if ext in (".txt", ".md"):
        raw_text = data.decode("utf-8", errors="replace")
    elif ext == ".doc":
        try:
            raw_text = _extract_via_open_gateway(filename, data, open_url=open_url)
        except httpx.HTTPError as exc:
            raise RuntimeError(
                f"解析旧版 .doc 公文需连接平台开放文档服务（DSH_OPEN_API_URL，当前 {open_url}），请另存为 .docx 后重试或检查平台公共能力状态：{exc}"
            ) from exc
    elif ext == ".ofd":
        raw_text = ""
        try:
            raw_text = clean_extracted_text(
                _extract_via_open_gateway(filename, data, open_url=open_url)
            )
        except VisionOCRUnavailableError:
            raw_text = ""
        except RuntimeError:
            raw_text = ""
        except httpx.HTTPError as exc:
            raise RuntimeError(
                f"解析 .ofd 电子公文需连接平台开放文档与视觉服务（DSH_OPEN_API_URL，当前 {open_url}）：{exc}"
            ) from exc
        if not raw_text:
            try:
                raw_text = _ocr_via_open_gateway(filename, data, open_url=open_url)
            except VisionOCRUnavailableError:
                raise
            except httpx.HTTPError as exc:
                raise RuntimeError(
                    f"连接平台开放网关执行 OFD 版面转图与 OCR 失败（{open_url}）：{exc}"
                ) from exc
    else:
        raw_text = ""
        if open_explicit:
            try:
                raw_text = clean_extracted_text(
                    _extract_via_open_gateway(filename, data, open_url=open_url)
                )
            except VisionOCRUnavailableError:
                raise
            except (httpx.HTTPError, RuntimeError):
                raw_text = ""
        if not raw_text:
            raw_text = clean_extracted_text(_extract_local_office_or_pdf(ext, data))
        if not raw_text and ext == ".pdf":
            # 扫描版无文本层 PDF：自动回退调用底座 /doc/convert (png_pages) + /vision/ocr
            if not open_explicit:
                try:
                    raw_text = clean_extracted_text(
                        _extract_via_open_gateway(filename, data, open_url=open_url)
                    )
                except (httpx.HTTPError, RuntimeError):
                    raw_text = ""
            if not raw_text:
                try:
                    raw_text = _ocr_via_open_gateway(filename, data, open_url=open_url)
                except VisionOCRUnavailableError:
                    raise
                except httpx.HTTPError:
                    raw_text = ""

    text = clean_extracted_text(raw_text)
    if not text:
        raise NoTextExtracted(filename)
    return text
