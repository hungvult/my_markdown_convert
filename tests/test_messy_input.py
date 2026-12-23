"""Các dạng viết 'không chuẩn' nhưng rất phổ biến ở sinh viên và trợ lý AI."""
import pytest
from docx.oxml.ns import qn

BIB = "@book{a1, title={A}, author={X}, year=2020}\n@book{b1, title={B}, author={Y}, year=2021}\n"
FIG = "![Ảnh](assets/a.jpg){#fig:a}\n\n![Hai](assets/a.jpg){#fig:b}\n\n"


def test_unclosed_fence_is_contained_in_its_file_and_reported(build):
    r = build({"chapters/1.md": "# Một\n\n```python\ndef f():\n", "chapters/2.md": "# Hai\n\nnội dung\n"})
    assert "CHƯƠNG 2. HAI" in r.texts and "nội dung" in r.texts
    assert any("1.md" in line and "```" in line and "dòng 3" in line for line in r.log.splitlines())


def test_unclosed_comment_names_file_and_line(build):
    r = build({"1.md": "---\nnam: 1\n---\n\n# Một\n\n<!-- quên\n", "2.md": "# Hai\n"})
    assert "CHƯƠNG 2. HAI" in r.texts
    assert any("1.md" in line and "dòng 7" in line for line in r.log.splitlines())


def test_link_definitions_do_not_leak_between_files(build):
    r = build({"1.md": "# A\n\n[Google][1]\n\n[1]: https://google.com\n", "2.md": "# B\n\nxem [1] và [Bing][1]\n"})
    assert "xem [1] và [Bing][1]" in r.text


@pytest.mark.parametrize("html", [
    '<img src="assets/a.jpg" width="300">',
    '<div align="center"><img src="assets/a.jpg" alt="x"></div>',
    'chữ <img src="assets/a.jpg" width="50%"/> nữa',
    "<table><tr><td><img src='assets/a.jpg'></td></tr></table>",
])
def test_html_images(build, html):
    r = build(f"# C\n\n{html}\n")
    assert r.xml.count("<pic:pic") == 3 and "<img" not in r.text and "KHÔNG" not in r.text


def test_less_than_inside_math_in_html_table(build):
    r = build("# C\n\n<table><tr><td>Nếu $a<b$ thì đúng, còn 5 < 6</td><td>$c &lt; d$ và `x &lt; y`</td></tr></table>\n")
    cells = r.doc.tables[-1].rows[0].cells
    assert len(cells) == 2 and "thì đúng, còn 5 < 6" in cells[0].text and "x < y" in cells[1].text
    assert r.xml.count("<m:oMath>") == 2 and "Không chuyển được" not in r.log


@pytest.mark.parametrize("src,expected", [
    ("[@a1, tr. 15; @b1]", "[1, tr. 15],[2]"),
    ("[@a1; @b1, tr. 5]", "[1],[2, tr. 5]"),
    ("[@a1 tr. 5]", "[1, tr. 5]"),
    ("[@a1, mục 2.1; @b1, tr. 3]", "[1, mục 2.1],[2, tr. 3]"),
])
def test_citation_locators(build, src, expected):
    assert f"xem {expected}." in build(f"# C\n\nxem {src}.\n", bib=BIB).text


@pytest.mark.parametrize("src,expected", [
    ("Hình @fig:a", "Hình 1.1"), ("(@fig:b)", "(Hình 1.2)"), ("Hình [@fig:a]", "Hình 1.1"),
    ("[hình @fig:a]", "hình 1.1"), ("[xem Hình @fig:a]", "xem Hình 1.1"),
    ("[Hình @fig:a và @fig:b]", "Hình 1.1 và Hình 1.2"), ("[@fig:a; @fig:b]", "Hình 1.1, Hình 1.2"),
    ("a@fig.vn", "a@fig.vn"),
])
def test_reference_spellings(build, src, expected):
    r = build(f"# C\n\n{FIG}Theo {src}.\n")
    assert f"Theo {expected}." in r.text and "không giải được" not in r.log


def test_bare_unknown_label_is_reported(build):
    assert "@fig:sai" in build("# C\n\nxem @fig:sai\n").log


@pytest.mark.parametrize("title,expected", [
    ("CHƯƠNG I: MỘT", "MỘT"), ("CHƯƠNG III. BA", "BA"), ("Chương 1 - Giới thiệu", "GIỚI THIỆU"),
    ("Chương 2 – Thiết kế", "THIẾT KẾ"), ("5. NĂM", "NĂM"), ("Chương trình đào tạo", "CHƯƠNG TRÌNH ĐÀO TẠO"),
    ("Chương Một", "CHƯƠNG MỘT"), ("5G và IoT", "5G VÀ IOT"),
])
def test_manual_chapter_prefix(build, title, expected):
    assert f"CHƯƠNG 1. {expected}" in build(f"# {title}\n").texts


def test_manual_section_prefix(build):
    assert "1.1. Tên" in build("# C\n\n## 1.2.3. Tên\n").texts


@pytest.mark.parametrize("src", [
    "\\[ z = 3 \\]", "\\[\nz = 3\n\\]", "\\begin{equation}\nz = 3 \\label{eq:z}\n\\end{equation}",
    "$$\n\\begin{align}\nz &= 3 \\\\\ny &= 4\n\\end{align}\n$$ {#eq:z}",
])
def test_latex_block_delimiters(build, src):
    r = build(f"# C\n\ntrước\n{src}\n\nsau \\( k = 2 \\) và \\[không phải toán\\]\n")
    assert r.xml.count("<m:oMath>") == 2
    math = ["".join(m.itertext()) for m in r.doc.element.body.iter(qn("m:oMath"))]
    assert "(1)" not in math[0] and "label" not in math[0]
    assert "[không phải toán]" in r.text and "(1.1)" in r.text and "trước" in r.texts


def test_unknown_latex_command_is_reported(build):
    assert r"\lenhla" in build("# C\n\n$$\n\\lenhla{1}\n$$\n").log


def test_html_wrappers_do_not_print_tags(build):
    r = build("# C\n\n<details><summary>Xem thêm</summary>\n\nbên trong\n\n</details>\n\n<h2>Tiêu đề</h2>\n\n"
              "<figure><figcaption>chú thích</figcaption></figure>\n")
    assert "<" not in r.text
    for text in ("Xem thêm", "bên trong", "Tiêu đề", "chú thích"):
        assert text in r.text


def test_footnotes_are_reported(build):
    r = build("# C\n\ncâu một.[^a]\n\n[^a]: chú thích\n")
    assert "chú thích" in r.text and "[^a]" in r.log


def test_captions_below_consecutive_tables(build):
    t = "| a |\n|---|\n| {} |\n\n: {} {{#tbl:{}}}\n\n"
    r = build("# C\n\n" + t.format(1, "Một", "x") + t.format(2, "Hai", "y"))
    order = [t for t in r.texts if t in ("1", "2") or t.startswith("Bảng 1.")]
    assert order == ["Bảng 1.1. Một", "1", "Bảng 1.2. Hai", "2"]


@pytest.mark.parametrize("line", ["Bảng 2.1. Kết quả {#tbl:k}", "**Bảng 1.3: Kết quả** {#tbl:k}", "Kết quả {#tbl:k}"])
def test_table_caption_without_colon(build, line):
    r = build(f"# C\n\n{line}\n\n| a |\n|---|\n| 1 |\n")
    assert "Bảng 1.1. Kết quả" in r.texts and "{#tbl" not in r.text
