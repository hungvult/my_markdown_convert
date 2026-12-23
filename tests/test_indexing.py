"""Đánh số, tham chiếu chéo và trích dẫn."""
import pytest

from md2docx.cli import collect_markdown_files

BIB = """
@comment{bỏ qua}
@article{a1, title={Học {Sâu} nâng cao}, author={Nguyễn, A}, year=2020, journal={Tạp chí X}}
@online{web1,
  title = "Trang {"}web{"} hay",
  author = {MDN},
  year = 2024,
  url = {https://example.com/a_b_c}
}
@book{doe.2020, title = {Sách * sao}, author = {Doe}, year = {2020}}
"""
REF = "\n\n# TÀI LIỆU THAM KHẢO {#references -}\n"


def test_bibtex_real_world_syntax(build):
    r = build("# C\n\n[@a1], [@web1] và [@doe.2020]." + REF, bib=BIB)
    assert "[1],[2] và [3]." in r.text
    assert "[1] Nguyễn, A (2020). Học Sâu nâng cao. Tạp chí X." in r.text
    assert '[2] MDN (2024). Trang "web" hay' in r.text and "https://example.com/a_b_c" in r.text
    assert "Sách * sao" in r.text


def test_citations_everywhere_are_numbered(build):
    r = build("# Chương trích [@a1]\n\n: Bảng [@web1] {#tbl:t}\n<table><tr><td>[@doe.2020]</td></tr></table>\n" + REF, bib=BIB)
    assert "CHƯƠNG 1. CHƯƠNG TRÍCH [1]" in r.text
    assert "Bảng 1.1. Bảng [2]" in r.text
    assert r.doc.tables[-1].cell(0, 0).text == "[3]"


def test_multi_citation_across_soft_break(build):
    assert "xem [1],[2] nhé" in build("# C\n\n[@a1]\n\nxem [@web1;\n@a1] nhé\n" + REF, bib=BIB).text


def test_references_inside_code_are_untouched(build):
    r = build("# C\n\n`[@a1]` và mail a@a1.vn, [@a1]\n" + REF, bib=BIB)
    assert "[@a1] và mail a@a1.vn, [1]" in r.text


@pytest.mark.parametrize("ref", ["[@fig:khongco]", "[@saikhoa]", "[@tbl:saibang]"])
def test_unresolved_reference_is_reported(build, ref):
    r = build(f"# C\n\nxem {ref}\n", bib=BIB)
    assert ref in r.text and "[CẢNH BÁO]" in r.log and ref.strip("[]") in r.log


def test_duplicate_label_is_reported(build):
    r = build("# C\n\n![A](assets/a.jpg){#fig:x}\n\n![B](assets/a.jpg){#fig:x}\n")
    assert any("fig:x" in line and "trùng" in line for line in r.log.splitlines())


def test_appendix_letter_not_taken_from_word(build):
    r = build("# PHỤ LỤC CẤU HÌNH {.appendix}\n\n## Mục\n\n# PHỤ LỤC B: X {.appendix}\n\n## Mục hai\n")
    assert "A.1. Mục" in r.text and "B.1. Mục hai" in r.text


def test_heading_markup_is_plain_text(build):
    r = build("# Dùng **Docker** và `git`\n\n## Mục _một_\n")
    assert "CHƯƠNG 1. DÙNG DOCKER VÀ GIT" in r.text and "1.1. Mục một" in r.text


def test_figures_before_chapter_one_do_not_collide(build):
    r = build("# MỞ ĐẦU {-}\n\n![A](assets/a.jpg){#fig:a}\n\n# C\n\n![B](assets/a.jpg){#fig:b}\n")
    names = __import__("re").findall(r'w:name="(bm_fig[^"]*)"', r.xml)
    assert len(names) == len(set(names)) == 2
    assert "Hình 1.1. A" in r.text and "Hình 1.2. B" in r.text


def test_subheading_in_front_matter_stays_there(build):
    r = build("# LỜI CẢM ƠN {.frontmatter}\n\n## Mục nhỏ\n\n# MỤC LỤC {#toc .frontmatter}\n\n# C\n\n## Đầu\n")
    assert "Mục nhỏ" in r.texts and "1.1. Đầu" in r.texts
    assert len(r.doc.sections) == 3


def test_caption_does_not_leak_to_later_table(build):
    r = build("# C\n\n: Chú thích lạc {#tbl:x}\n\nđoạn\n\n| a |\n|---|\n| 1 |\n")
    assert "Bảng 1.1" not in r.text and "tbl:x" in r.log


def test_caption_below_table(build):
    r = build("# C\n\n| a |\n|---|\n| 1 |\n\n: Dưới bảng {#tbl:x}\n\nxem [@tbl:x]\n")
    assert "Bảng 1.1. Dưới bảng" in r.text and "xem Bảng 1.1" in r.text


def test_line_starting_with_colon_is_text(build):
    assert ": chỉ là chữ" in build("# C\n\n: chỉ là chữ\n").text


def test_marker_syntax_from_readme(build):
    r = build("# C\n\n<!--TABLE_CAPTION: Người dùng | tbl:users-->\n| a |\n|---|\n| 1 |\n\n"
              "<!--MATH_BLOCK: x^2 | eq:e-->\n\n[@tbl:users] [@eq:e]\n")
    assert "Bảng 1.1. Người dùng" in r.text and "Bảng 1.1 (1.1)" in r.text


def test_chapter_files_in_natural_order(tmp_path):
    for n in ("10_c.md", "2_b.md", "1_a.md", "README.md"):
        (tmp_path / n).write_text("x")
    assert [p.rsplit("/", 1)[1] for p in collect_markdown_files(str(tmp_path))] == ["1_a.md", "2_b.md", "10_c.md"]


def test_bom_frontmatter_and_decomposed_unicode(build):
    import unicodedata
    md = unicodedata.normalize("NFD", "---\nnam: 2031\n---\n\n# MỤC LỤC {#toc .frontmatter}\n\n# Đề xuất\n")
    r = build({"content.md": b"\xef\xbb\xbf" + md.encode("utf-8")})
    assert "2031" in r.text and "CHƯƠNG 1. ĐỀ XUẤT" in r.text


def test_reference_with_explicit_prefix_is_not_doubled(build):
    r = build("# C\n\n![A](assets/a.jpg){#fig:a}\n\nxem [Hình @fig:a] và [Công thức @eq:e]\n\n$$\nx\n$$ {#eq:e}\n")
    assert "xem Hình 1.1 và Công thức (1.1)" in r.text
