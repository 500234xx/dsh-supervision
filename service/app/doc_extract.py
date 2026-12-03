"""文档转纯净全文模块（Fail-Loud 去噪规则，复用底座开放文档服务 + 本地离线双模）。

上传的 Word (.doc / .docx) / PDF 文件解析规则：
1. 配置 `DSH_OPEN_API_URL` 时优先调用底座 `POST /api/open/v1/doc/extract`（支持 `.doc` 旧版二进制公文无损转换提取）；
2. 未配置 `DSH_OPEN_API_URL` 时（离线单测/独立服务），`.docx / .pdf` 使用本地 MarkItDown 或 `python-docx` + `pypdf` 提取；
3. 彻底剥离内嵌 `data:image/...;base64,...`、Markdown data-URI 图片及 HTML base64 `<img>` 噪音，保留 100% 干净正文；
4. 扫描件或纯图无文字时显式抛出 NoTextExtracted，由调用侧向前端返回可读中文错误。
"""

import base64
import io
import os
import re

import httpx

try:
    from markitdown import MarkItDown
except ImportError:  # pragma: no cover - dsh-web-platform:local 离线底座镜像无 markitdown
    MarkItDown = None  # type: ignore[assignment]

_DOC_EXTS = {".doc", ".docx", ".pdf", ".txt", ".md"}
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


def _extract_via_open_gateway(filename: str, data: bytes) -> str | None:
    open_url = (os.environ.get("DSH_OPEN_API_URL") or "").strip().rstrip("/")
    if not open_url:
        return None
    token = (
        os.environ.get("DSH_OPEN_API_KEY")
        or os.environ.get("DSH_SUPERVISION_API_TOKEN")
        or os.environ.get("DSH_SERVICE_TOKEN")
        or ""
    ).strip()
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    safe_name = sanitize_filename(filename, fallback="document.docx")
    payload = {
        "filename": safe_name,
        "content_base64": base64.b64encode(data).decode("ascii"),
        "include_chunks": False,
    }
    resp = httpx.post(
        f"{open_url}/doc/extract",
        headers=headers,
        json=payload,
        timeout=90,
    )
    if resp.status_code != 200:
        err_msg = ""
        try:
            err_msg = str(resp.json().get("error") or "")
        except Exception:
            err_msg = (resp.text or "").strip()[:160]
        raise RuntimeError(err_msg or f"开放文档解析服务返回 HTTP {resp.status_code}")
    body = resp.json()
    return str(body.get("markdown") or body.get("text") or "")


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
    """转成去噪纯文本；转不出文字抛 NoTextExtracted。"""
    ext = (
        "." + filename.rsplit(".", 1)[-1].lower()
        if "." in (filename or "")
        else None
    )
    if ext in (".txt", ".md"):
        raw_text = data.decode("utf-8", errors="replace")
    elif ext == ".doc":
        open_url = (os.environ.get("DSH_OPEN_API_URL") or "").strip()
        if not open_url:
            raise RuntimeError(
                "解析旧版 .doc 公文需连接平台开放文档服务（DSH_OPEN_API_URL），请另存为 .docx 后重试或检查平台公共能力状态。"
            )
        try:
            raw_text = _extract_via_open_gateway(filename, data) or ""
        except httpx.HTTPError as exc:
            raise RuntimeError(f"无法连接平台开放文档解析服务：{exc}") from exc
    else:
        raw_text = ""
        if (os.environ.get("DSH_OPEN_API_URL") or "").strip():
            try:
                via_gw = _extract_via_open_gateway(filename, data)
                if via_gw is not None:
                    raw_text = via_gw
            except httpx.HTTPError:
                raw_text = ""
        if not raw_text:
            raw_text = _extract_local_office_or_pdf(ext, data)
    text = clean_extracted_text(raw_text)
    if not text:
        raise NoTextExtracted(filename)
    return text
