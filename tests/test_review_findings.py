"""Lỗi do người đánh giá độc lập tìm ra trong quá trình viết lại."""
import subprocess
import sys
import time
import unicodedata

import pytest
from docx.oxml.ns import qn

from conftest import LOGO, ROOT
from md2docx.bibtex import parse_bibtex
from md2docx.blocks import BlockBuilder
from md2docx.parser import MarkdownDocParser


@pytest.mark.parametrize("src", [
    "Nhấn phím ` (dấu huyền). <!-- BÍMẬT --> Nhấn lại ` để đóng.",
    "Gõ \\` rồi <!-- BÍMẬT --> gõ \\` lần nữa.",
    "> ```\n> code\n\nđoạn <!-- BÍMẬT --> khác\n\n```\nx\n```",
    "- mục\n\n      ```\n\nđoạn <!-- BÍMẬT --> khác\n\n<!-- BÍMẬT -->\n",
    "<div>\n<!-- BÍMẬT -->chữ</div>",
])
def test_private_comments_never_reach_the_document(build, src):
    assert "BÍMẬT" not in build(f"# C\n\n{src}\n").text


def test_comment_inside_real_inline_code_is_kept(build):
    assert "dùng <!-- ghi chú --> để" in build("# C\n\ndùng `<!-- ghi chú -->` để ẩn\n").text


@pytest.mark.parametrize("src", [
    "Ta có: $$\nL = \\sum_i y_i\n+ \\lambda \\|w\\|^2\n$$ {#eq:a}",
    "$$\nL = a\n\n+ b\n$$ {#eq:a}, trong đó",
    "- Ta có: $$\nL = a\n+ b\n$$ {#eq:a}",
    "1. mục\n\n   $$\n   L = a\n   + b\n   $$ {#eq:a}",
])
def test_multiline_equation_starting_or_ending_mid_line(build, src):
    r = build(f"# C\n\n{src}\n\nTheo [@eq:a].\n")
    assert r.xml.count("<m:oMath>") == 1 and "$$" not in r.text and "Theo (1.1)." in r.text


def test_code_with_angle_brackets_in_html_cell(build):
    r = build("# C\n\n<table><caption>So `a && b`</caption><tr><td>`List<int>`</td><td>`a && b`</td></tr></table>\n")
    assert [c.text for c in r.doc.tables[-1].rows[0].cells] == ["List<int>", "a && b"]
    assert "Bảng 1.1. So a && b" in r.texts


def test_generic_type_in_heading(build):
    assert "1.1. Lớp List<String> trong Java" in build("# C\n\n## Lớp List<String> trong Java\n").texts


@pytest.mark.parametrize("inner", [
    "<tr><td>Ngoài<table><tr><td>trong</td></tr></table></td><td>ô 2</td></tr><tr><td>hàng 2</td><td>x</td></tr>",
    "\n<tr><td>`get()`</td><td>ô 2</td></tr>\n\n<tr><td>hàng 2</td><td>`set()`</td></tr>\n",
    "\n<!-- đầu -->\n<tr><td>a</td><td>ô 2</td></tr>\n<!-- giữa -->\n<tr><td>hàng 2</td><td>x</td></tr>\n",
])
def test_html_table_stays_whole(build, inner):
    r = build(f"# C\n\n<table>{inner}</table>\n\nsau\n")
    rows = r.doc.tables[-1].rows
    assert len(rows) == 2 and rows[0].cells[1].text == "ô 2" and rows[1].cells[0].text == "hàng 2"


@pytest.mark.parametrize("broken", ["<table", "<table>", "<table><tr><td>dang dở"])
def test_broken_html_table_does_not_crash(build, broken):
    assert "sau" in build(f"# C\n\n{broken}\n\nsau\n").text


def test_output_must_be_docx(tmp_path):
    (tmp_path / "a.md").write_text("# C\n")
    out = tmp_path / "new.pdf"
    p = subprocess.run([sys.executable, "-m", "md2docx.cli", "build", str(tmp_path / "a.md"), "-o", str(out), "--pdf"],
                       cwd=ROOT, capture_output=True, text=True)
    assert p.returncode == 1 and ".docx" in p.stderr and not out.exists()


def test_decomposed_filenames(build, tmp_path):
    name = unicodedata.normalize("NFD", "sơ_đồ.jpg")
    (tmp_path / "doc" / "assets").mkdir(parents=True)
    (tmp_path / "doc" / "assets" / name).write_bytes(LOGO.read_bytes())
    assert build(f"# C\n\n![A](assets/{name})\n").xml.count("<pic:pic") == 3


def test_control_characters_in_bibtex(build):
    r = build("# C\n\n[@k]\n\n# TÀI LIỆU THAM KHẢO {#references -}\n", bib="@book{k, title={Deep\x02 learn}, author={X}, year=2020}")
    assert "Deep learn" in r.text


@pytest.mark.parametrize("src", ["$17 mod 5$", "$ x $", "$1, 2, 3$", "$0 < x$"])
def test_unusual_but_valid_inline_math(build, src):
    assert build(f"# C\n\nxét {src} nhé\n").xml.count("<m:oMath>") == 1


@pytest.mark.parametrize("text", [
    ": a" + " " * 4000 + "b", "x" + " " * 4000 + "{#tbl:", "$a " * 5000, "<table " * 4000, "<!-- " * 5000, "[@a " * 5000,
    "` a `` b " * 5000, "$$\n" * 5000, "\\begin{align}\n" * 2000,
])
def test_no_pathological_slowdown(text):
    start = time.perf_counter()
    parser = MarkdownDocParser(lambda m: None)
    BlockBuilder(parser).build(parser.parse_to_tokens(parser.clean_source(text)))
    assert time.perf_counter() - start < 3


def test_many_broken_bibtex_entries_are_fast():
    start = time.perf_counter()
    entries = parse_bibtex("@book{k, title={thiếu ngoặc\n\n" * 3000 + "@book{ok, title={Đủ}}", lambda m: None)
    assert "ok" in entries and time.perf_counter() - start < 3
