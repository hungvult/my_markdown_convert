"""Tùy chọn trong thesis.yaml / frontmatter, tài liệu không có chương và khối mã nguồn."""
import pytest
from docx.oxml.ns import qn

TOC = "# MỤC LỤC {#toc .frontmatter}\n\n"


def doc_with(options, body):
    return f"---\nde_tai: [A]\nthong_tin: []\n{options}\n---\n\n{body}"


def outline(result, text):
    """Cấp Mục lục của đoạn có đúng nội dung `text` (None nếu không vào Mục lục)"""
    p = next(p for p in result.doc.paragraphs if p.text == text)
    level = p._p.find(".//" + qn("w:outlineLvl"))
    return None if level is None else int(level.get(qn("w:val")))


def body_order(result):
    """Thứ tự các khối của thân tài liệu: 'tbl' hoặc chữ của đoạn"""
    return ["tbl" if el.tag == qn("w:tbl") else "".join(t.text or "" for t in el.iter(qn("w:t")))
            for el in result.doc.element.body if el.tag in (qn("w:tbl"), qn("w:p"))]


# ---------------------------------------------------------------- Phụ bìa

@pytest.mark.parametrize("option,logos", [("", 2), ("phu_bia: true", 2), ("phu_bia: false", 1), ("phu_bia: không", 1),
                                          ("subcover: 'no'", 1)])
def test_subcover_can_be_turned_off(build, option, logos):
    r = build(doc_with(option, "# C\n\nx\n"))
    assert r.xml.count("<pic:pic") == logos
    assert r.xml.count('w:type="page"') == logos - 1, "không để lại trang trắng sau bìa"
    assert "phu_bia" not in r.log


def test_invalid_subcover_value_is_reported(build):
    r = build(doc_with("phu_bia: có lẽ", "# C\n"))
    assert r.xml.count("<pic:pic") == 2 and "phu_bia" in r.log


# ---------------------------------------------------------------- Mục lục

@pytest.mark.parametrize("option,depth", [("", 3), ("toc_depth: 2", 2), ("toc_depth: '4'", 4)])
def test_toc_depth(build, option, depth):
    r = build(doc_with(option, TOC + "# C\n\n## Hai\n\n### Ba\n\n#### Bốn\n"))
    assert rf'TOC \o "1-{depth}"' in r.xml
    assert outline(r, "1.1.1. Ba") == 2
    assert outline(r, "Bốn") == (3 if depth == 4 else None)


@pytest.mark.parametrize("value", ["0", "7", "abc", "true"])
def test_invalid_toc_depth_is_reported(build, value):
    r = build(doc_with(f"toc_depth: {value}", TOC + "# C\n"))
    assert r'TOC \o "1-3"' in r.xml and "toc_depth" in r.log


def test_deep_toc_levels_are_indented(build):
    r = build(doc_with("toc_depth: 5", TOC + "# C\n"))
    indents = [r.doc.styles[f"toc {n}"].paragraph_format.left_indent for n in range(1, 6)]
    assert indents == sorted(set(indents))


def test_notoc_heading_is_numbered_but_left_out(build):
    r = build(TOC + "# C\n\n## Hiện\n\n## Ẩn {.notoc}\n\n# D {.notoc}\n")
    assert outline(r, "1.1. Hiện") == 1
    assert outline(r, "1.2. Ẩn") is None and outline(r, "CHƯƠNG 2. D") is None


# ---------------------------------------------------------------- Tài liệu không có chương

def test_document_without_chapters_numbers_from_one(build):
    r = build(TOC + "## Giới thiệu\n\n### Con\n\n## Kết quả\n\n### Con hai\n")
    for text, level in (("1. Giới thiệu", 0), ("1.1. Con", 1), ("2. Kết quả", 0), ("2.1. Con hai", 1)):
        assert outline(r, text) == level
    assert len(r.doc.sections) == 3, "nội dung phải sang Section 3 thay vì nằm tiếp trong Mục lục"


def test_sections_of_unnumbered_opening_do_not_collide_with_chapter_one(build):
    r = build("# MỞ ĐẦU {-}\n\n## Lý do\n\n# C\n\n## Mục\n")
    assert outline(r, "1. Lý do") == 1 and outline(r, "1.1. Mục") == 1


def test_unnumbered_sections_without_chapters_are_top_level(build):
    r = build("## Một {-}\n\n### Hai {-}\n")
    assert outline(r, "Một") == 0 and outline(r, "Hai") == 1


@pytest.mark.parametrize("md,expected", [
    ("# C\n\n## 1. Tên", "1.1. Tên"),
    ("# C\n\n## 1.1. Tên", "1.1. Tên"),
    ("# C\n\n## 3) Tên {-}", "Tên"),
    ("## 2. Tên", "1. Tên"),
    ("## 2.1 Tên", "1. Tên"),
    ("## 2026 là năm bản lề", "1. 2026 là năm bản lề"),
    ("## 3 giai đoạn", "1. 3 giai đoạn"),
    ("## 1.5 {-}", "1.5"),
])
def test_hand_typed_heading_numbers_are_replaced(build, md, expected):
    assert expected in build(md + "\n").texts


# ---------------------------------------------------------------- Chú thích bảng

TABLE = "# C\n\n: Tên {#tbl:a}\n\n| a |\n|---|\n| 1 |\n| 2 |\n\nsau [@tbl:a]\n"


def test_table_caption_is_above_by_default(build):
    order = body_order(build(TABLE))
    assert order.index("Bảng 1.1. Tên") < len(order) - 1 - order[::-1].index("tbl")


@pytest.mark.parametrize("table", ["| a |\n|---|\n| 1 |\n| 2 |", "<table><tr><td rowspan=2>1</td><td>2</td></tr><tr><td>3</td></tr></table>"])
def test_table_caption_can_be_placed_below(build, table):
    r = build(doc_with("chu_thich_bang: duoi", f"# C\n\n: Tên {{#tbl:a}}\n\n{table}\n\nsau [@tbl:a]\n"))
    assert body_order(r)[-3:] == ["tbl", "Bảng 1.1. Tên", "sau Bảng 1.1"]
    last_row = r.doc.tables[-1]._tbl.tr_lst[-1]
    assert all(p.pPr.find(qn("w:keepNext")) is not None for p in last_row.iter(qn("w:p"))), \
        "hàng cuối phải dính với chú thích khi sang trang"


def test_invalid_caption_position_is_reported(build):
    r = build(doc_with("chu_thich_bang: giữa", TABLE))
    assert "chu_thich_bang" in r.log and body_order(r).index("Bảng 1.1. Tên") > 0


@pytest.mark.parametrize("md", [
    ": Tên {#tbl:a .wide width=50%}\n\n| a |\n|---|\n| 1 |",
    "<table><caption>Tên {#tbl:a .wide}</caption><tr><td>1</td></tr></table>",
])
def test_extra_attributes_after_table_label(build, md):
    r = build(f"# C\n\n{md}\n\nxem [@tbl:a]\n")
    assert "Bảng 1.1. Tên" in r.texts and "xem Bảng 1.1" in r.texts


# ---------------------------------------------------------------- Khối mã nguồn

@pytest.mark.parametrize("md,code", [
    ("- mục\n\n  ```python\n  if x:\n      y = '<!-- giữ -->'\n\n      z\n  ```\n\n- hai", "if x:\n    y = '<!-- giữ -->'\n\n    z"),
    ("- ```sql\n  SELECT 1;\n  ```", "SELECT 1;"),
    ("> ```bash\n> echo $HOME @a1 $x$\n> ```", "echo $HOME @a1 $x$"),
    ("~~~\n```\nlồng\n```\n~~~", "```\nlồng\n```"),
    ("```go\n\tif a {\n\t\tb\n```", "    if a {\n        b"),
    ("```\n| a |\n|---|\n: Tên {#tbl:x}\n# không phải tiêu đề\n```", "| a |\n|---|\n: Tên {#tbl:x}\n# không phải tiêu đề"),
])
def test_code_block_is_verbatim_monospace_box(build, md, code):
    r = build(f"# C\n\n{md}\n")
    p = next(p for p in r.doc.paragraphs if p.text == code)
    assert all(run.font.name == "Courier New" for run in p.runs)
    assert p._p.pPr.find(qn("w:pBdr")) is not None and p._p.pPr.find(qn("w:shd")) is not None


def test_only_short_code_blocks_are_kept_on_one_page(build):
    long = "\n".join(f"dòng {i}" for i in range(40))
    r = build(f"# C\n\n```\nngắn\n```\n\n```\n{long}\n```\n")
    short_p, long_p = (next(p for p in r.doc.paragraphs if p.text.startswith(s)) for s in ("ngắn", "dòng 0"))
    assert short_p.paragraph_format.keep_together and not long_p.paragraph_format.keep_together
