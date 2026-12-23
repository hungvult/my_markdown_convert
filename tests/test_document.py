"""Cấu trúc OOXML, bìa, hiệu năng và CLI."""
import subprocess
import sys
import time

import pytest
from docx.oxml.ns import qn

from conftest import ROOT
from md2docx.cli import main

SAMPLE = ("# MỤC LỤC {#toc .frontmatter}\n\n# BẢNG {#lot .frontmatter}\n\n# C\n\n: B {#tbl:b}\n| a |\n|:-:|\n| 1 |\n\n"
          "$$\nx\n$$\n\n- a\n\n```\ncode\n```\n")

PPR = ("pStyle keepNext keepLines pageBreakBefore widowControl numPr pBdr shd tabs spacing ind contextualSpacing jc "
       "outlineLvl rPr sectPr").split()
SECT = "type pgSz pgMar pgBorders pgNumType cols titlePg docGrid".split()
TBL = "tblStyle tblW jc tblBorders tblLayout tblCellMar tblLook".split()
TC = "tcW gridSpan vMerge tcBorders shd vAlign".split()


@pytest.mark.parametrize("tag,order", [("w:pPr", PPR), ("w:sectPr", SECT), ("w:tblPr", TBL), ("w:tcPr", TC)])
def test_ooxml_children_follow_schema_order(build, tag, order):
    for el in build(SAMPLE).doc.element.body.iter(qn(tag)):
        names = [c.tag.split("}")[1] for c in el if not c.tag.endswith("Reference")]
        assert names == sorted(names, key=order.index), names


def test_field_runs_are_valid(build):
    for r in build(SAMPLE).doc.element.body.iter(qn("w:r")):
        names = [c.tag.split("}")[1] for c in r]
        assert "rPr" not in names[1:]


def test_chapters_start_on_new_page_without_empty_paragraphs(build):
    r = build("# A\n\nx\n\n# B\n\ny\n")
    b = next(p for p in r.doc.paragraphs if p.text.startswith("CHƯƠNG 2"))
    assert b.paragraph_format.page_break_before
    after_cover = r.xml[r.xml.index("CHƯƠNG 1"):]
    assert 'w:type="page"' not in after_cover


def test_long_title_reserves_wrapped_lines():
    from md2docx.cover_generator import CoverGenerator as C
    short = {"de_tai": ["NGẮN"], "thong_tin": [{"nhan": "SV", "gia_tri": list("abcdefghijkl")}]}
    long = {**short, "de_tai": ["XÂY DỰNG HỆ THỐNG QUẢN LÝ " * 6]}
    assert C.calculate_footer_space(long) < C.calculate_footer_space(short)


def test_document_properties_come_from_metadata(build):
    r = build('---\nloai: "ĐỒ ÁN"\nde_tai: ["HỆ THỐNG", "ABC"]\nthong_tin: []\n---\n\n# C\n')
    assert r.doc.core_properties.title == "HỆ THỐNG ABC"
    assert "python-docx" not in (r.doc.core_properties.author or "")


def test_placeholder_metadata_is_reported(build):
    log = build("# C\n").log
    assert "de_tai" in log and "[CẢNH BÁO]" in log


def test_large_tables_are_fast(build):
    rows = "".join("<tr>" + "<td>v</td>" * 5 + "</tr>" for _ in range(300))
    md = "# C\n\n<table>" + rows + "</table>\n\n| a | b |\n|---|---|\n" + "| 1 | 2 |\n" * 300
    start = time.perf_counter()
    build(md)
    assert time.perf_counter() - start < 6  # bản cũ: hơn 30 giây


def run_cli(*args):
    return subprocess.run([sys.executable, "-m", "md2docx.cli", *map(str, args)], cwd=ROOT, capture_output=True, text=True)


@pytest.mark.parametrize("extra", [[], ["-c", "khongco.yaml"], ["-b", "khongco.bib"]])
def test_missing_inputs_give_a_message_not_a_traceback(tmp_path, extra):
    src = tmp_path / "a.md"
    if extra:
        src.write_text("# C\n")
    p = run_cli("build", src, "-o", tmp_path / "o.docx", *extra)
    assert p.returncode == 1 and "[LỖI]" in p.stderr and "Traceback" not in p.stderr


def test_unwritable_output_gives_a_message(tmp_path):
    (tmp_path / "a.md").write_text("# C\n")
    (tmp_path / "o.docx").mkdir()
    p = run_cli("build", tmp_path / "a.md", "-o", tmp_path / "o.docx")
    assert p.returncode == 1 and "[LỖI]" in p.stderr and "Traceback" not in p.stderr


def test_no_command_shows_help(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["md2docx"])
    assert main() != 0
    assert "build" in capsys.readouterr().out


@pytest.mark.parametrize("name", ["single_file", "multi_chapter"])
def test_templates_build_without_warnings(name, tmp_path, capsys):
    from md2docx.cli import run_pipeline
    run_pipeline(str(ROOT / "templates" / name), str(tmp_path / "o.docx"))
    assert "[CẢNH BÁO]" not in capsys.readouterr().out
