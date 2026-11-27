"""文档转纯净全文模块（Fail-Loud 去噪规则）。

上传的 Word (.docx) / PDF 文件经 MarkItDown 转为文本后：
1. 彻底剥离内嵌 `data:image/...;base64,...`、Markdown data-URI 图片及 HTML base64 `<img>` 噪音；
2. 严禁任何硬编码长度截断（如 `[:5000]`），保留完整干净正文送入底座模型网关；
3. 扫描件或纯图无文字时显式抛出 NoTextExtracted，由调用侧向前端返回可读中文错误。
"""

import io
import re

from markitdown import MarkItDown

_DOC_EXTS = {".docx", ".pdf", ".txt", ".md"}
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


def extract_text(filename: str, data: bytes) -> str:
    """转成去噪纯文本；转不出文字抛 NoTextExtracted。"""
    ext = (
        "." + filename.rsplit(".", 1)[-1].lower()
        if "." in (filename or "")
        else None
    )
    if ext in (".txt", ".md"):
        raw_text = data.decode("utf-8", errors="replace")
    else:
        md = MarkItDown()
        result = md.convert(io.BytesIO(data), file_extension=ext)
        raw_text = result.text_content or ""
    text = clean_extracted_text(raw_text)
    if not text:
        raise NoTextExtracted(filename)
    return text
