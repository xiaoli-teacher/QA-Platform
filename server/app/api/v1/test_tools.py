"""需要登录的文档转换工具。"""
import json
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response

from ...core.exceptions import BizError
from ...services.pdf_conversion import convert_pdf
from ..deps import get_current_user

router = APIRouter(prefix="/test-tools", tags=["测试工具"])
MAX_PDF_BYTES = 8 * 1024 * 1024
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@router.post("/pdf-to-word")
def pdf_to_word(file: UploadFile = File(...), mode: Literal["editable", "layout", "structured"] = Form("editable"),
                _user=Depends(get_current_user)):
    data = file.file.read(MAX_PDF_BYTES + 1)
    if len(data) > MAX_PDF_BYTES:
        raise BizError("PDF 最大支持 8 MB", code=413, http_status=413)
    if not data.startswith(b"%PDF-"):
        raise BizError("请选择有效的 PDF 文件", code=400, http_status=400)
    output, warnings = convert_pdf(data, mode)
    headers = {"Cache-Control": "no-store"}
    if warnings:
        notices = warnings[:5]
        if len(warnings) > 5:
            notices.append(f"另有 {len(warnings) - 5} 页出现少量无法映射的符号，请一并核对。")
        headers["X-QA-Conversion-Warnings"] = quote(json.dumps(notices, ensure_ascii=False))
    return Response(output, media_type=DOCX_TYPE, headers=headers)
