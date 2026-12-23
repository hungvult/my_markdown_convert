"""Không nội dung nào của người viết được phép biến mất."""
from docx.oxml.ns import qn

from conftest import runs_with


def para(result, text):
    from docx.text.paragraph import Paragraph
    for p in result.doc.element.body.iter(qn("w:p")):
        if text in "".join(t.text or "" for t in p.iter(qn("w:t"))):
            return Paragraph(p, result.doc)
    raise AssertionError(f"Không thấy đoạn: {text}")


def num_id(p):
    pr = p._p.pPr.numPr if p._p.pPr is not None else None
    return None if pr is None else (pr.numId.val, pr.ilvl.val)


def test_fenced_code_kept_verbatim(build):
    r = build('# C\n\n```python\ndef f(x):  # <!-- giữ -->\n    return "$$x$$"\n: không phải chú thích\n```\n')
    assert "def f(x):  # <!-- giữ -->" in r.text
    assert '    return "$$x$$"' in r.text
    assert ": không phải chú thích" in r.text
    assert runs_with(r.doc, "def f(x)")[0].font.name == "Courier New"


def test_indented_code_kept(build):
    assert "make all" in build("# C\n\nđoạn\n\n    make all\n").text


def test_heading_level_4_kept(build):
    assert "Tiêu đề bốn" in build("# C\n\n#### Tiêu đề bốn\n").text


def test_bullets_and_numbers_are_real_lists(build):
    r = build("# C\n\n- một\n  - lồng\n- hai\n\n1. ba\n2. bốn\n\nxen giữa\n\n1. năm\n\n5. sáu\n")
    top, nested = num_id(para(r, "một")), num_id(para(r, "lồng"))
    assert top[1] == 0 and nested[1] == 1
    ordered, restarted = num_id(para(r, "ba")), num_id(para(r, "năm"))
    assert ordered[0] != top[0]
    assert restarted[0] != ordered[0], "danh sách mới phải đánh số lại từ đầu"
    assert num_id(para(r, "xen giữa")) is None


def test_ordered_list_keeps_start_number(build):
    r = build("# C\n\n3. ba\n4. bốn\n")
    numbering = r.doc.part.numbering_part.element
    nid = num_id(para(r, "ba"))[0]
    num = next(n for n in numbering.findall(qn("w:num")) if n.numId == nid)
    assert num.find(qn("w:lvlOverride")).find(qn("w:startOverride")).get(qn("w:val")) == "3"


def test_several_images_and_surrounding_text(build):
    r = build("# C\n\ntrước ![A](assets/a.jpg){#fig:a} sau.\n\n"
              "![B](assets/a.jpg){#fig:b}\n![C](assets/a.jpg){#fig:c}\n\nXem [@fig:b] và [@fig:c].\n")
    assert "trước" in r.text and "sau." in r.text
    for cap in ("Hình 1.1. A", "Hình 1.2. B", "Hình 1.3. C"):
        assert cap in r.text
    assert r.xml.count("<pic:pic") == 5  # 2 logo bìa + 3 hình
    assert "Xem Hình 1.2 và Hình 1.3." in r.text


def test_image_path_with_spaces(build, tmp_path):
    from conftest import LOGO
    d = tmp_path / "doc" / "assets"
    d.mkdir(parents=True)
    (d / "ảnh của tôi.jpg").write_bytes(LOGO.read_bytes())
    r = build("# C\n\n![A](assets/ảnh của tôi.jpg){#fig:a}\n")
    assert "KHÔNG TÌM THẤY" not in r.text and "Hình 1.1. A" in r.text


def test_unsupported_image_does_not_crash(build):
    r = build({"content.md": "# C\n\n![A](assets/x.svg){#fig:a}\n\nhết\n", "assets/x.svg": "<svg/>"})
    assert "hết" in r.text and "x.svg" in r.log


def test_image_width_attribute_and_page_height_cap(build):
    r = build("# C\n\n![A](assets/a.jpg){#fig:a width=5cm}\n\n![B](assets/a.jpg){#fig:b width=50%}\n")
    widths = [int(e.get("cx")) / 360000 for e in r.doc.element.body.iter(qn("wp:extent"))][2:]
    assert abs(widths[0] - 5) < 0.01 and abs(widths[1] - 8) < 0.01


def test_image_in_table_cell_is_not_a_numbered_figure(build):
    r = build("# DANH MỤC HÌNH {#lof .frontmatter}\n\n# C\n\n| a |\n|---|\n| ![x](assets/a.jpg) |\n")
    assert "PAGEREF" not in r.xml
    assert r.xml.count("<pic:pic") == 3


def test_inline_formatting(build):
    r = build("# C\n\n_nghiêng_ __đậm__ ***cảhai*** ~~gạch~~ `mã` H<sub>2</sub>O \\*sao\\* A&amp;B List<String>\n")
    assert runs_with(r.doc, "nghiêng")[0].italic
    assert runs_with(r.doc, "đậm")[0].bold
    both = runs_with(r.doc, "cảhai")[0]
    assert both.bold and both.italic
    assert runs_with(r.doc, "gạch")[0].font.strike
    assert runs_with(r.doc, "mã")[0].font.name == "Courier New"
    assert runs_with(r.doc, "2")[-1].font.subscript
    assert "*sao*" in r.text and "A&B" in r.text and "List<String>" in r.text
    assert "_nghiêng_" not in r.text


def test_links_are_clickable(build):
    r = build("# C\n\n[trang](https://example.com/x) và [hỏng](!)\n")
    targets = [rel.target_ref for rel in r.doc.part.rels.values() if rel.is_external]
    assert targets == ["https://example.com/x"]
    assert "trang" in r.text and "hỏng" in r.text


def test_currency_is_not_math(build):
    r = build("# C\n\ngiá $5 và $10, tức 100$ và 200$. Còn $x^2$ và $ y_1 $ là công thức.\n")
    assert "giá $5 và $10, tức 100$ và 200$." in r.text
    assert r.xml.count("<m:oMath>") == 2


def test_aligned_equation_becomes_native_math(build):
    r = build("# C\n\n$$\n\\begin{aligned} a &= b \\\\ c &= d \\end{aligned}\n$$ {#eq:x}\n\nTheo [@eq:x].\n")
    assert "<m:oMath>" in r.xml and "aligned" not in r.text
    assert "Theo (1.1)." in r.text


def test_bad_equation_is_kept_and_reported(build):
    r = build("# C\n\n$$\n\\frac{a\n$$\n")
    assert r"\frac{a" in r.text and "[CẢNH BÁO]" in r.log and r"\frac{a" in r.log


def test_html_table_cells(build):
    r = build("# C\n\n: B {#tbl:h}\n<table>\n<tr><th>A</th><th>C</th></tr>\n\n"
              "<tr><td>x<br>y <b>đậm</b></td><td>a &lt; b</td></tr>\n</table>\ntiếp theo\n")
    row = r.doc.tables[-1].rows[1]
    assert row.cells[0].text == "x\ny đậm" and row.cells[1].text == "a < b"
    assert "tiếp theo" in r.text


def test_html_table_spans(build):
    r = build('# C\n\n<table><tr><th rowspan="2">A</th><th colspan="2">B</th></tr>'
              "<tr><th>C</th><th>D</th></tr><tr><td>1</td><td>2</td><td>3</td></tr></table>\n")
    t = r.doc.tables[-1]
    assert t.cell(0, 0)._tc is t.cell(1, 0)._tc and t.cell(0, 1)._tc is t.cell(0, 2)._tc
    assert [t.cell(1, 1).text, t.cell(1, 2).text, t.cell(2, 2).text] == ["C", "D", "3"]


def test_markdown_table_alignment(build):
    r = build("# C\n\n| a | b | c |\n| :-- | :-: | --: |\n| 1 | 2 | 3 |\n")
    aligns = [c.paragraphs[0].alignment for c in r.doc.tables[-1].rows[1].cells]
    assert [int(a) for a in aligns] == [0, 1, 2]


def test_other_html_blocks_keep_text(build):
    assert "trong div" in build('# C\n\n<div align="center">trong div</div>\n\nx\n').text


def test_content_before_first_heading_leaves_cover_section(build):
    r = build("Mở bài không có tiêu đề.\n")
    assert len(r.doc.sections) == 2
    assert "PAGE" in r.doc.sections[1].header._element.xml


def test_blockquote_text_kept(build):
    r = build("# C\n\n> câu trích\n>\n> - ý một\n")
    assert "câu trích" in r.text and "ý một" in r.text


def test_control_characters_do_not_crash(build):
    assert "ab" in build("# C\n\na\x0bb\n").text


def test_unclosed_comment_is_reported(build):
    r = build("# C\n\ntrước\n\n<!-- quên đóng\n\nsau\n")
    assert "trước" in r.text and "-->" in r.log
