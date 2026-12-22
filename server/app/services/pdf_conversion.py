"""在独立进程中转换 PDF，限制转换时间并保留逐页结果。"""
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION_START
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from pypdf import PdfReader

from ..core.exceptions import BizError
from .service_limits import PDF_SLOTS, limited
from .execution_process import execution_environment, temporary_root

_UNMAPPED = re.compile(r"\ufffd|[\ue000-\uf8ff]|\(cid:\d+\)")
_INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
_WORK_DIR = temporary_root()


def _original_page_images(source, page):
    if (page.rotation or page.first_annot or page.first_widget or page.get_drawings(extended=True)
            or any(kind != "fill-image" for kind, *_ in page.get_bboxlog())):
        return None
    images = page.get_image_info(xrefs=True)
    if not images:
        return None
    masks = {entry[0]: entry[1] for entry in page.get_images(full=True)}
    result = []
    for image in images:
        xref = image["xref"]
        a, b, c, d, _, _ = image["transform"]
        x0, y0, x1, y1 = image["bbox"]
        if (not xref or masks.get(xref) or abs(b) > 0.001 or abs(c) > 0.001 or a <= 0 or d <= 0
                or x0 < 0 or y0 < 0 or x1 > page.rect.width + 0.01 or y1 > page.rect.height + 0.01):
            return None
        extracted = source.extract_image(xref)
        if not extracted or extracted["ext"] not in ("png", "jpeg", "jpg", "bmp", "tiff"):
            return None
        result.append((extracted["image"], (x0, y0, x1, y1)))
    return result


def _add_positioned_image(paragraph, data, rectangle):
    x0, y0, x1, y1 = rectangle
    shape = paragraph.add_run().add_picture(BytesIO(data), width=Pt(x1 - x0), height=Pt(y1 - y0))
    inline = shape._inline
    anchor = OxmlElement("wp:anchor")
    for name, value in {
        "distT": "0", "distB": "0", "distL": "0", "distR": "0", "simplePos": "0",
        "relativeHeight": str(inline.docPr.id), "behindDoc": "0", "locked": "0",
        "layoutInCell": "1", "allowOverlap": "1",
    }.items():
        anchor.set(name, value)
    simple = OxmlElement("wp:simplePos")
    simple.set("x", "0")
    simple.set("y", "0")
    anchor.append(simple)
    for axis, offset in (("H", x0), ("V", y0)):
        position = OxmlElement("wp:position" + axis)
        position.set("relativeFrom", "page")
        position_offset = OxmlElement("wp:posOffset")
        position_offset.text = str(int(Pt(offset)))
        position.append(position_offset)
        anchor.append(position)
    anchor.append(inline.extent)
    anchor.append(OxmlElement("wp:wrapNone"))
    for tag in ("wp:docPr", "wp:cNvGraphicFramePr", "a:graphic"):
        element = inline.find(qn(tag))
        if element is not None:
            anchor.append(element)
    inline.getparent().replace(inline, anchor)


def _crop_image_margins(data, rectangle):
    from PIL import Image, ImageChops

    with Image.open(BytesIO(data)) as image:
        if "A" in image.getbands() or "transparency" in image.info:
            rgba = image.convert("RGBA")
            rgb = Image.new("RGB", image.size, "white")
            rgb.paste(rgba, mask=rgba.getchannel("A"))
        else:
            rgb = image.convert("RGB")
        visible = ([0] * 6 + [255] * 250) * 3
        bounds = ImageChops.invert(rgb).point(visible).getbbox()
        if bounds is None:
            return data, rectangle

        x0, y0, x1, y1 = rectangle
        width, height = image.size
        points_per_x = (x1 - x0) / width
        points_per_y = (y1 - y0) / height
        pad_x = round(5 / points_per_x)
        pad_y = round(5 / points_per_y)
        left, top, right, bottom = bounds
        crop = (max(0, left - pad_x), max(0, top - pad_y),
                min(width, right + pad_x), min(height, bottom + pad_y))
        if crop == (0, 0, width, height):
            return data, rectangle
        output = BytesIO()
        cropped = image.crop(crop)
        if image.mode in ("CMYK", "YCbCr"):
            cropped = cropped.convert("RGB")
        cropped.save(output, format="PNG")
        left, top, right, bottom = crop
        position = (x0 + left * points_per_x, y0 + top * points_per_y,
                    x0 + right * points_per_x, y0 + bottom * points_per_y)
        return output.getvalue(), position


def _add_page_images(document, data):
    try:
        import pypdfium2 as pdfium
        import pymupdf
        from PIL import Image  # noqa: F401  图片适配器需要 Pillow
    except ImportError as exc:
        raise BizError("PDF 渲染依赖未安装，请用后端虚拟环境安装 server/requirements.txt", code=503, http_status=503) from exc
    document.settings.element.append(OxmlElement("w:doNotAutoCompressPictures"))
    with pdfium.PdfDocument(data) as rendered, pymupdf.open(stream=data, filetype="pdf") as original:
        for index in range(len(rendered)):
            page = rendered[index]
            try:
                width, height = page.get_size()
                if width <= 0 or height <= 0:
                    raise BizError(f"第 {index + 1} 页的页面尺寸无效")
                images = _original_page_images(original, original[index])
                if images is None:
                    bitmap = page.render(scale=min(300 / 72, 6000 / max(width, height)))
                    buffer = BytesIO()
                    try:
                        with bitmap.to_pil() as image:
                            image.save(buffer, format="PNG")
                    finally:
                        bitmap.close()
                    images = [(buffer.getvalue(), (0, 0, width, height))]
            finally:
                page.close()
            if index:
                section = document.add_section(WD_SECTION_START.NEW_PAGE)
                break_paragraph = document.paragraphs[-1]
                break_paragraph.paragraph_format.space_before = Pt(0)
                break_paragraph.paragraph_format.space_after = Pt(0)
                break_paragraph.paragraph_format.line_spacing = Pt(1)
            else:
                section = document.sections[0]
            section.page_width, section.page_height = Pt(width), Pt(height)
            section.orientation = WD_ORIENT.LANDSCAPE if width > height else WD_ORIENT.PORTRAIT
            section.top_margin = section.bottom_margin = Pt(0)
            section.left_margin = section.right_margin = Pt(0)
            section.header_distance = section.footer_distance = Pt(0)
            paragraph = document.add_paragraph()
            paragraph.paragraph_format.space_before = Pt(0)
            paragraph.paragraph_format.space_after = Pt(0)
            paragraph.paragraph_format.line_spacing = Pt(1)
            for image_data, rectangle in images:
                image_data, rectangle = _crop_image_margins(image_data, rectangle)
                _add_positioned_image(paragraph, image_data, rectangle)


def _add_editable_text(document, reader):
    warnings = []
    has_text = False
    for index, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        unmapped = list(_UNMAPPED.finditer(text))
        clean = _INVALID_XML.sub("", _UNMAPPED.sub(" ", text))
        character_count = len(re.sub(r"\s", "", text))
        if unmapped:
            lost_count = sum(match.end() - match.start() for match in unmapped)
            if lost_count > max(4, character_count * 0.1) or not clean.strip():
                raise BizError(f"第 {index} 页有较多无法映射的文字，请选择页面图片，编辑扫描文字需先做 OCR")
            warnings.append(f"第 {index} 页略去了 {len(unmapped)} 个无法映射的符号，请核对转换结果。")
        if not clean.strip() and page.get_contents() is not None:
            raise BizError(f"第 {index} 页没有可提取文字，请选择页面图片，编辑扫描文字需先做 OCR")
        if index > 1:
            document.add_page_break()
        for line in clean.splitlines():
            if line.strip():
                document.add_paragraph(line.strip())
                has_text = True
    if not has_text:
        raise BizError("PDF 没有可提取文字，请选择页面图片，编辑扫描文字需先做 OCR")
    return warnings


def _read_pdf(data, mode):
    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted:
        raise BizError("暂不支持加密 PDF，请先解除文件密码")
    page_count = len(reader.pages)
    limit = 100 if mode == "editable" else 40
    if not page_count or page_count > limit:
        raise BizError(f"当前模式需要 1 到 {limit} 页的 PDF，请拆分后转换")
    return reader


def _new_text_document():
    document = Document()
    normal = document.styles["Normal"]
    normal.font.name = "Arial"
    normal.font.size = Pt(11)
    normal.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "Microsoft YaHei")
    return document


def _build_document(data, mode):
    reader = _read_pdf(data, mode)
    document = _new_text_document()
    warnings = []
    if mode == "layout":
        _add_page_images(document, data)
    else:
        warnings = _add_editable_text(document, reader)
    return document, warnings


def _page_lines(page, pymupdf):
    flags = pymupdf.TEXTFLAGS_DICT & ~(pymupdf.TEXT_PRESERVE_IMAGES | pymupdf.TEXT_CID_FOR_UNKNOWN_UNICODE)
    blocks = page.get_text("dict", flags=flags)["blocks"]
    return [line for block in blocks for line in block.get("lines", [])]


def _has_decorated_text(page, pymupdf):
    min_width = page.rect.width * 0.27
    backgrounds = [
        drawing["rect"] for drawing in page.get_drawings()
        if drawing["type"] == "f" and drawing.get("fill_opacity", 1) > 0
        and min(drawing["fill"]) < 0.96
    ]
    backgrounds.extend(pymupdf.Rect(image["bbox"]) for image in page.get_image_info())
    backgrounds = [rect for rect in backgrounds if rect.width >= min_width and rect.height >= 24]
    if not backgrounds:
        return False
    boxes = [pymupdf.Rect(line["bbox"]) for line in _page_lines(page, pymupdf)]
    for background in backgrounds:
        rows = []
        for box in boxes:
            overlap = box & background
            if box.width > 0 and box.height > 0 and overlap.width >= box.width / 2 and overlap.height >= box.height / 2:
                rows.append(box.y0)
        if rows and max(rows) - min(rows) >= 10:
            return True
    return False


def _reading_order(lines, page_width):
    choices = []
    for split in range(round(page_width * .25), round(page_width * .75), 4):
        left = [line for line in lines if line["bbox"][2] <= split - 4]
        right = [line for line in lines if line["bbox"][0] >= split + 4]
        if min(len(left), len(right)) < 2:
            continue
        left_end = max(line["bbox"][3] for line in left)
        right_end = max(line["bbox"][3] for line in right)
        overlap = min(left_end, right_end) - max(left[0]["bbox"][1], right[0]["bbox"][1])
        if overlap >= 12:
            choices.append((len(lines) - len(left) - len(right), abs(split - page_width / 2), split))
    if not choices:
        return lines
    crossings, _, split = min(choices)
    if crossings > max(2, len(lines) // 4):
        return lines

    ordered, left, right = [], [], []
    for line in lines:
        x0, _, x1, _ = line["bbox"]
        if x1 <= split - 4:
            left.append(line)
        elif x0 >= split + 4:
            right.append(line)
        else:
            ordered.extend(left)
            ordered.extend(right)
            ordered.append(line)
            left, right = [], []
    return ordered + left + right


def _write_readable_layout(source, destination, pymupdf):
    document = _new_text_document()
    notices = ["检测到大面积背景与文字叠放，已移除装饰并按阅读顺序重排可编辑正文。"]
    for page_number, page in enumerate(source, start=1):
        lines = sorted(_page_lines(page, pymupdf), key=lambda line: (line["bbox"][1], line["bbox"][0]))
        lines = _reading_order(lines, page.rect.width)
        first_line = True
        removed = 0
        lost_characters = 0
        total_characters = 0
        for line in lines:
            runs = []
            for span in line["spans"]:
                text = _INVALID_XML.sub("", span["text"])
                unmapped = list(_UNMAPPED.finditer(text))
                removed += len(unmapped)
                lost_characters += sum(len(match[0]) for match in unmapped)
                total_characters += len(re.sub(r"\s", "", text))
                text = _UNMAPPED.sub(" ", text)
                if text:
                    runs.append((text, span))
            if not "".join(text for text, _ in runs).strip():
                continue
            paragraph = document.add_paragraph()
            paragraph.paragraph_format.space_after = Pt(3)
            paragraph.paragraph_format.line_spacing = 1.15
            if first_line and page_number > 1:
                paragraph.paragraph_format.page_break_before = True
            first_line = False
            for text, span in runs:
                run = paragraph.add_run(text)
                run.font.size = Pt(min(24, max(9, span["size"])))
                run.bold = bool(span["flags"] & pymupdf.TEXT_FONT_BOLD)
                run.italic = bool(span["flags"] & pymupdf.TEXT_FONT_ITALIC)
        if lost_characters > max(4, total_characters * 0.1):
            raise BizError(f"第 {page_number} 页的文字编码映射异常，请先做 OCR 再转换为可编辑版式")
        if first_line:
            raise BizError(f"第 {page_number} 页没有可还原的文字，扫描 PDF 需要先做 OCR")
        if removed:
            notices.append(f"第 {page_number} 页略去了 {removed} 个无法映射的符号，请核对正文。")
    document.save(destination)
    return notices


def _convert_editable_layout(data, destination):
    _read_pdf(data, "structured")
    try:
        import pymupdf
        from pdf2docx import Converter
    except ImportError as exc:
        raise BizError("可编辑版式依赖未安装，请用后端虚拟环境安装 server/requirements.txt", code=503, http_status=503) from exc
    with pymupdf.open(stream=data, filetype="pdf") as source:
        if any(_has_decorated_text(page, pymupdf) for page in source):
            return _write_readable_layout(source, destination, pymupdf)
    converter = Converter(stream=data)
    try:
        converter.convert(str(destination), multi_processing=False, ignore_page_error=False)
    finally:
        converter.close()
    document = Document(destination)
    text_nodes = document.element.xpath(".//w:t")
    text = "".join(node.text or "" for node in text_nodes)
    if not text.strip():
        raise BizError("没有可还原的文字层，扫描 PDF 需要先做 OCR，再转换为可编辑版式")
    unmapped = list(_UNMAPPED.finditer(text))
    if len(unmapped) > max(4, len(re.sub(r"\s", "", text)) * 0.1):
        raise BizError("PDF 的文字编码映射异常，请先做 OCR 再转换为可编辑版式")
    if unmapped:
        for node in text_nodes:
            node.text = _UNMAPPED.sub(" ", node.text or "")
        document.save(destination)
        return [f"略去了 {len(unmapped)} 个无法映射的符号，请核对正文及排版。"]
    return []


@limited(PDF_SLOTS)
def convert_pdf(data: bytes, mode: str) -> tuple[bytes, list[str]]:
    _WORK_DIR.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="qa-pdf-", dir=_WORK_DIR) as directory:
        root = Path(directory)
        source, destination, metadata = root / "input.pdf", root / "output.docx", root / "result.json"
        source.write_bytes(data)
        try:
            result = subprocess.run(
                [sys.executable, "-m", "app.services.pdf_conversion", str(source), str(destination), str(metadata), mode],
                cwd=Path(__file__).resolve().parents[2], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=60, check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                env=execution_environment(),
            )
        except subprocess.TimeoutExpired as exc:
            raise BizError("转换超过 60 秒，请减少 PDF 页数后重试", code=408, http_status=408) from exc
        except OSError as exc:
            raise BizError("转换进程无法启动，请检查后端运行环境", code=503, http_status=503) from exc
        if result.returncode != 0 or not metadata.exists():
            raise BizError("PDF 转换中断，请检查文件或拆分后重试")
        report = json.loads(metadata.read_text(encoding="utf-8"))
        if not report["ok"]:
            raise BizError(report["message"], code=report["status"], http_status=report["status"])
        return destination.read_bytes(), report["warnings"]


def _main():
    source, destination, metadata, mode = sys.argv[1:]
    try:
        data = Path(source).read_bytes()
        if mode == "structured":
            warnings = _convert_editable_layout(data, destination)
        else:
            document, warnings = _build_document(data, mode)
            document.save(destination)
        report = {"ok": True, "warnings": warnings}
    except BizError as exc:
        report = {"ok": False, "message": exc.message, "status": exc.http_status}
    except Exception:
        report = {"ok": False, "message": "PDF 无法转换，请检查文件是否损坏", "status": 400}
    Path(metadata).write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    _main()
