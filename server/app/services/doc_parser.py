"""文档解析：docx / pdf / md / txt -> 纯文本（供 LLM 生成测试点）。"""
import io
import re

from ..core.config import settings
from ..core.exceptions import BizError

MAX_CHARS = settings.LLM_MAX_CHARS  # 超长截断，保护 token 消耗（.env 可调）
SUPPORTED = "docx / pdf / md / txt"


def parse_upload(filename: str, data: bytes) -> str:
    filename = (filename or "").lower()
    suffix = filename.rsplit(".", 1)[-1] if "." in filename else ""
    text = ""
    try:
        if suffix in ("txt", "md", "markdown"):
            text = data.decode("utf-8", errors="replace")
        elif suffix == "docx":
            from docx import Document

            doc = Document(io.BytesIO(data))
            lines = [p.text for p in doc.paragraphs if p.text.strip()]
            for table in doc.tables:  # 策划案常见表格数据也抽出来
                for row in table.rows:
                    cells = [c.text.strip() for c in row.cells]
                    if any(cells):
                        lines.append(" | ".join(cells))
            text = "\n".join(lines)
        elif suffix == "pdf":
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data))
            text = "\n".join((page.extract_text() or "") for page in reader.pages)
        else:
            raise BizError(f"暂只支持 {SUPPORTED} 文件", code=1, http_status=400)
    except BizError:
        raise
    except Exception as exc:
        raise BizError(f"文档解析失败：{exc.__class__.__name__}: {exc}", code=1, http_status=400)

    text = re.sub(r"\n{3,}", "\n\n", text or "").strip()
    if not text:
        raise BizError("文档解析结果为空，请确认文件内容", code=1, http_status=400)
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS] + "\n\n[文档过长已截断，建议拆分后分批导入]"
    return text
