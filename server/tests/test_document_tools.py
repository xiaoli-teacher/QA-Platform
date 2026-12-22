from .conftest import register_and_login
from io import BytesIO
import subprocess
from urllib.parse import unquote
import json
from zipfile import ZipFile

from docx import Document
from PIL import Image, ImageDraw
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


def login(client, username):
    credentials = {"username": username, "password": "safe_test_password"}
    assert register_and_login(client, json=credentials).status_code == 200
    data = client.post("/api/v1/auth/login", json=credentials).json()["data"]
    return {"Authorization": f"Bearer {data['access_token']}"}


def test_pdf_to_word_returns_editable_text(client):
    headers = login(client, "pdf_reader")
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({
            NameObject("/F1"): DictionaryObject({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }),
        }),
    })
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 50 700 Td (Editable PDF text) Tj ET")
    page[NameObject("/Contents")] = content
    buffer = BytesIO()
    writer.write(buffer)
    path = "/api/v1/test-tools/pdf-to-word"
    files = {"file": ("sample.pdf", buffer.getvalue(), "application/pdf")}
    assert client.post(path, files=files).status_code == 401
    response = client.post(path, headers=headers, files=files)
    assert response.status_code == 200
    assert [p.text for p in Document(BytesIO(response.content)).paragraphs] == ["Editable PDF text"]
    assert client.post(path, headers=headers, files={"file": ("bad.pdf", b"invalid")}).status_code == 400


def test_pdf_layout_embeds_one_image_per_page(client, monkeypatch):
    monkeypatch.setenv("PATH", "")
    headers = login(client, "layout_reader")
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.add_blank_page(width=792, height=612)
    buffer = BytesIO()
    writer.write(buffer)
    response = client.post("/api/v1/test-tools/pdf-to-word", headers=headers, data={"mode": "layout"},
                           files={"file": ("layout.pdf", buffer.getvalue(), "application/pdf")})
    assert response.status_code == 200
    doc = Document(BytesIO(response.content))
    assert len(doc.element.xpath(".//wp:anchor")) == 2
    assert len(doc.sections) == 2
    assert doc.sections[0].page_width.pt == 612
    assert doc.sections[0].page_height.pt == 792
    assert doc.sections[1].page_width.pt == 792
    assert doc.sections[1].page_height.pt == 612


def test_image_page_preserves_both_original_images_and_pixel_dimensions(client):
    import pymupdf
    headers = login(client, "pdf_original_images")
    source_images = []
    for color in ("#17365d", "#b65c23"):
        image = Image.new("RGB", (2400, 1400), color)
        buffer = BytesIO()
        image.save(buffer, format="JPEG", quality=95)
        source_images.append(buffer.getvalue())
    source = pymupdf.open()
    page = source.new_page(width=612, height=792)
    rectangles = [(36, 40, 576, 355), (36, 420, 576, 735)]
    for rectangle, data in zip(rectangles, source_images):
        page.insert_image(rectangle, stream=data)
    data = source.tobytes()
    source.close()
    response = client.post("/api/v1/test-tools/pdf-to-word", headers=headers, data={"mode": "layout"},
                           files={"file": ("two-images.pdf", data, "application/pdf")})
    assert response.status_code == 200
    document = Document(BytesIO(response.content))
    assert len(document.sections) == 1
    anchors = document.element.xpath(".//wp:anchor")
    assert len(anchors) == 2
    assert document.sections[0].page_width.pt == 612 and document.sections[0].page_height.pt == 792
    for anchor, rectangle in zip(anchors, rectangles):
        offsets = anchor.xpath("./wp:positionV/wp:posOffset")
        assert int(offsets[0].text) == int(rectangle[1] * 12700)
        assert int(anchor.xpath("./wp:extent")[0].get("cx")) == int(540 * 12700)
    with ZipFile(BytesIO(response.content)) as archive:
        images = [archive.read(name) for name in archive.namelist() if name.startswith("word/media/")]
        assert set(images) == set(source_images)
        assert all(Image.open(BytesIO(image)).size == (2400, 1400) for image in images)


def test_white_margins_inside_original_scan_are_removed_from_picture(client):
    import pymupdf

    headers = login(client, "pdf_scan_margins")
    image = Image.new("RGB", (1200, 1600), "white")
    ImageDraw.Draw(image).rectangle((200, 160, 1000, 559), fill="#17365d")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    with pymupdf.open() as source:
        page = source.new_page(width=600, height=800)
        page.insert_image(page.rect, stream=buffer.getvalue())
        data = source.tobytes()

    response = client.post("/api/v1/test-tools/pdf-to-word", headers=headers, data={"mode": "layout"},
                           files={"file": ("scan.pdf", data, "application/pdf")})

    assert response.status_code == 200, response.text[:300]
    document = Document(BytesIO(response.content))
    anchor, = document.element.xpath(".//wp:anchor")
    assert int(anchor.xpath("./wp:positionH/wp:posOffset")[0].text) == 95 * 12700
    assert int(anchor.xpath("./wp:positionV/wp:posOffset")[0].text) == 75 * 12700
    assert document.sections[0].page_height.pt == 800
    with ZipFile(BytesIO(response.content)) as archive:
        name = next(name for name in archive.namelist() if name.startswith("word/media/"))
        with Image.open(BytesIO(archive.read(name))) as picture:
            assert picture.size == (821, 420)
            assert picture.getpixel((10, 10)) == (23, 54, 93)


def test_mixed_page_crops_whitespace_at_print_resolution(client):
    import pymupdf

    headers = login(client, "pdf_resolution")
    with pymupdf.open() as source:
        page = source.new_page(width=612, height=792)
        page.insert_text((94, 70), "Sample print record", fontsize=12)
        page.draw_rect((92, 82, 510, 142))
        page.insert_text((98, 102), "Small text must remain readable", fontsize=8)
        page.draw_circle((478, 246), 19, color=(0.8, 0, 0), width=2)
        data = source.tobytes()

    response = client.post("/api/v1/test-tools/pdf-to-word", headers=headers, data={"mode": "layout"},
                           files={"file": ("mixed.pdf", data, "application/pdf")})

    assert response.status_code == 200, response.text[:300]
    document = Document(BytesIO(response.content))
    anchor, = document.element.xpath(".//wp:anchor")
    extent, = anchor.xpath("./wp:extent")
    assert int(anchor.xpath("./wp:positionV/wp:posOffset")[0].text) > 50 * 12700
    assert document.sections[0].page_height.pt == 792
    with ZipFile(BytesIO(response.content)) as archive:
        image = next(name for name in archive.namelist() if name.startswith("word/media/"))
        with Image.open(BytesIO(archive.read(image))) as picture:
            width, height = picture.size
            assert 1700 < width < 1900 and 800 < height < 1000
            assert (204, 0, 0) in picture.getdata()
    assert abs(width * 12700 / int(extent.get("cx")) - 300 / 72) < 0.01
    assert abs(height * 12700 / int(extent.get("cy")) - 300 / 72) < 0.01


def test_editable_conversion_keeps_valid_text_and_reports_unmapped_symbols(client):
    headers = login(client, "pdf_symbols")
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    mapping = DecodedStreamObject()
    mapping.set_data(b"""begincmap
1 begincodespacerange
<00> <FF>
endcodespacerange
1 beginbfchar
<80> <E001>
endbfchar
endcmap""")
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({
            NameObject("/F1"): DictionaryObject({
                NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"), NameObject("/ToUnicode"): mapping,
            }),
        }),
    })
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 50 700 Td (Resume profile\200 and work experience) Tj ET")
    page[NameObject("/Contents")] = content
    buffer = BytesIO()
    writer.write(buffer)
    response = client.post("/api/v1/test-tools/pdf-to-word", headers=headers, data={"mode": "editable"},
                           files={"file": ("resume.pdf", buffer.getvalue(), "application/pdf")})
    assert response.status_code == 200
    notices = json.loads(unquote(response.headers["X-QA-Conversion-Warnings"]))
    assert "第 1 页" in notices[0] and "1 个" in notices[0]
    text = "\n".join(p.text for p in Document(BytesIO(response.content)).paragraphs)
    assert "Resume profile" in text and "and work experience" in text and "\ue001" not in text


def test_conversion_timeout_is_reported_and_work_files_are_cleaned(client, monkeypatch, tmp_path):
    from app.services import pdf_conversion
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("conversion", 60)
    monkeypatch.setattr(pdf_conversion, "_WORK_DIR", tmp_path)
    monkeypatch.setattr(pdf_conversion.subprocess, "run", timeout)
    headers = login(client, "pdf_timeout")
    response = client.post("/api/v1/test-tools/pdf-to-word", headers=headers, data={"mode": "layout"},
                           files={"file": ("sample.pdf", b"%PDF-placeholder", "application/pdf")})
    assert response.status_code == 408
    assert "60 秒" in response.json()["message"]
    assert list(tmp_path.iterdir()) == []


def test_editable_conversion_reports_an_unreadable_page_in_a_mixed_pdf(client):
    headers = login(client, "pdf_mixed")
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    content = DecodedStreamObject()
    content.set_data(b"0 0 0 rg 20 20 400 600 re f")
    page[NameObject("/Contents")] = content
    buffer = BytesIO()
    writer.write(buffer)
    response = client.post("/api/v1/test-tools/pdf-to-word", headers=headers, data={"mode": "editable"},
                           files={"file": ("image-only.pdf", buffer.getvalue(), "application/pdf")})
    assert response.status_code == 400 and "第 1 页没有可提取文字" in response.json()["message"]


def test_editable_layout_rebuilds_word_text_and_tables(client):
    import pymupdf
    headers = login(client, "pdf_editable_layout")
    source = pymupdf.open()
    page = source.new_page(width=612, height=792)
    page.insert_text((40, 50), "Editable resume sample", fontsize=20)
    page.insert_text((40, 80), "QA", fontsize=12)
    page.insert_text((80, 80), "测试经历", fontsize=12, fontname="china-s")
    page.draw_rect((40, 120, 550, 150), color=None, fill=(0.92, 0.92, 0.92))
    for x in (40, 250, 550):
        page.draw_line((x, 120), (x, 180))
    for y in (120, 150, 180):
        page.draw_line((40, y), (550, y))
    for position, text in [((50, 140), "Skill"), ((260, 140), "Level"),
                           ((50, 170), "API testing"), ((260, 170), "Experienced")]:
        page.insert_text(position, text, fontsize=11)
    data = source.tobytes()
    source.close()
    response = client.post("/api/v1/test-tools/pdf-to-word", headers=headers, data={"mode": "structured"},
                           files={"file": ("resume.pdf", data, "application/pdf")})
    assert response.status_code == 200, response.text
    document = Document(BytesIO(response.content))
    text = "".join(node.text or "" for node in document.element.xpath(".//w:t"))
    assert "Editable resume sample" in text and "测试经历" in text
    assert document.tables and any("API testing" in cell.text for table in document.tables for row in table.rows for cell in row.cells)
    assert len(document.inline_shapes) == 0


def test_editable_layout_reflows_decorated_two_column_resume(client):
    import pymupdf

    headers = login(client, "pdf_decorated_resume")
    with pymupdf.open() as source:
        page = source.new_page(width=612, height=792)
        page.draw_rect((22, 94, 240, 410), color=None, fill=(0.94, 0.87, 0.74))
        page.draw_rect((260, 100, 585, 150), color=None, fill=(0.80, 0.60, 0.41))
        page.insert_text((44, 60), "Quality assurance resume and test experience", fontsize=18)
        page.insert_text((42, 122), "测试技能", fontsize=14, fontname="china-s")
        page.insert_text((42, 150), "API testing and regression", fontsize=11)
        page.insert_text((42, 174), "Defect triage", fontsize=11)
        page.insert_text((275, 122), "工作经历", fontsize=14, fontname="china-s")
        page.insert_text((275, 151), "Release validation", fontsize=11)
        page.insert_text((275, 174), "Test design", fontsize=11)
        data = source.tobytes()

    response = client.post("/api/v1/test-tools/pdf-to-word", headers=headers, data={"mode": "structured"},
                           files={"file": ("decorated-resume.pdf", data, "application/pdf")})

    assert response.status_code == 200, response.text[:300]
    notices = json.loads(unquote(response.headers["X-QA-Conversion-Warnings"]))
    assert "按阅读顺序重排" in notices[0]
    document = Document(BytesIO(response.content))
    assert [paragraph.text for paragraph in document.paragraphs] == [
        "Quality assurance resume and test experience", "测试技能", "API testing and regression",
        "Defect triage", "工作经历", "Release validation", "Test design",
    ]
    assert not document.element.xpath(".//w:drawing | .//w:tbl | .//w:pPr/w:spacing[@w:lineRule='exact']")


def test_editable_layout_rejects_a_pdf_without_a_text_layer(client):
    headers = login(client, "pdf_layout_no_text")
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    buffer = BytesIO()
    writer.write(buffer)
    response = client.post("/api/v1/test-tools/pdf-to-word", headers=headers, data={"mode": "structured"},
                           files={"file": ("scan.pdf", buffer.getvalue(), "application/pdf")})
    assert response.status_code == 400 and "OCR" in response.json()["message"]
