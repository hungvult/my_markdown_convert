"""Xuất PDF qua LibreOffice (bỏ qua nếu máy không có)."""
import zipfile

import pytest
from docx import Document
from docx.oxml.ns import qn

from md2docx import pdf_converter as pdf

needs_uno = pytest.mark.skipif(not pdf.find_soffice() or not pdf.find_uno_python(), reason="cần LibreOffice và python3-uno")


def equations(path):
    return pdf._count_equations(path)


def paragraph_texts(path):
    return ["".join(t.text or "" for t in p.iter(qn("w:t"))) for p in Document(str(path)).element.body.iter(qn("w:p"))]


@needs_uno
def test_toc_is_filled_in_place_and_equations_survive(build, tmp_path, capsys):
    r = build("# LỜI CẢM ƠN {.frontmatter}\n\nXem mục lục ở trang sau.\n\n# MỤC LỤC {#toc .frontmatter}\n\n"
              "# Đầu\n\n$$\nx = 1\n$$\n\n## Con\n")
    assert equations(r.path) == 1
    assert pdf.export_pdf(str(r.path)) == 0
    out = capsys.readouterr().out
    assert r.path.with_suffix(".pdf").read_bytes().startswith(b"%PDF")
    # Dù LibreOffice có thành phần Math hay không, DOCX của người dùng không được mất công thức
    assert equations(r.path) == 1
    if "thiếu thành phần Math" not in out:
        xml = zipfile.ZipFile(r.path).read("word/document.xml").decode()
        assert "Xem mục lục ở trang sau." in xml
        assert "chưa được cập nhật" not in xml


@needs_uno
def test_toc_without_equations(build):
    r = build("# LỜI CẢM ƠN {.frontmatter}\n\nXem mục lục ở trang sau.\n\n# MỤC LỤC {#toc .frontmatter}\n\n# Đầu\n\n## Con\n")
    assert pdf.export_pdf(str(r.path)) == 0
    xml = zipfile.ZipFile(r.path).read("word/document.xml").decode()
    assert "Xem mục lục ở trang sau." in xml and "chưa được cập nhật" not in xml
    # Trong Mục lục và tại tiêu đề. Không đếm trên XML vì LibreOffice mới còn ghi tên mục vào w:tooltip của liên kết
    assert sum("1.1. Con" in p for p in paragraph_texts(r.path)) == 2


@needs_uno
def test_toc_follows_depth_and_notoc(build):
    """Kiểm tra bằng Mục lục mà LibreOffice thực sự sinh ra, không chỉ bằng mã trường"""
    r = build("---\ntoc_depth: 2\n---\n\n# MỤC LỤC {#toc .frontmatter}\n\n# Đầu\n\n## Hai\n\n### Ba\n\n## Ẩn {.notoc}\n")
    assert pdf.export_pdf(str(r.path)) == 0
    texts = paragraph_texts(r.path)
    shown = {name: sum(name in p for p in texts) for name in ("1.1. Hai", "1.1.1. Ba", "1.2. Ẩn")}
    assert shown == {"1.1. Hai": 2, "1.1.1. Ba": 1, "1.2. Ẩn": 1}


def test_missing_libreoffice_points_to_word(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(pdf, "find_soffice", lambda: None)
    assert pdf.export_pdf(str(tmp_path / "a.docx")) == 1
    assert "Save As > PDF" in capsys.readouterr().err


@pytest.mark.skipif(not pdf.find_soffice(), reason="cần LibreOffice")
def test_corrupt_docx_reports_error_and_keeps_file(tmp_path, capsys):
    bad = tmp_path / "a.docx"
    bad.write_bytes(b"not a zip")
    assert pdf.export_pdf(str(bad)) == 1
    assert "[LỖI]" in capsys.readouterr().err
    assert bad.read_bytes() == b"not a zip"
