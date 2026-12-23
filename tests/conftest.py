import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from docx import Document
from docx.oxml.ns import qn

from md2docx.cli import run_pipeline

ROOT = Path(__file__).resolve().parent.parent
LOGO = ROOT / "md2docx" / "assets" / "logo.jpg"


@pytest.fixture
def build(tmp_path, capsys):
    """Biên dịch một chuỗi Markdown (hoặc dict {tên tệp: nội dung}) và trả về kết quả để kiểm tra."""

    def _build(md, bib=None, **kwargs):
        src = tmp_path / "doc"
        (src / "assets").mkdir(parents=True, exist_ok=True)
        (src / "assets" / "a.jpg").write_bytes(LOGO.read_bytes())
        files = md if isinstance(md, dict) else {"content.md": md}
        for name, text in files.items():
            path = src / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
        if bib:
            (src / "references.bib").write_text(bib, encoding="utf-8")
        out = tmp_path / "out.docx"
        run_pipeline(str(src), str(out), **kwargs)
        doc = Document(str(out))
        paras = list(doc.element.body.iter(qn("w:p")))
        texts = ["".join(t.text or "" for t in p.iter(qn("w:t"))) for p in paras]
        return SimpleNamespace(
            doc=doc,
            path=out,
            texts=texts,
            text="\n".join(texts),
            xml=zipfile.ZipFile(out).read("word/document.xml").decode("utf-8"),
            log=capsys.readouterr().out,
        )

    return _build


def runs_with(doc, text):
    """Các run chứa đúng đoạn chữ cần tìm (kể cả trong bảng)."""
    from docx.text.run import Run

    return [Run(r, None) for r in doc.element.body.iter(qn("w:r"))
            if text in "".join(t.text or "" for t in r.iter(qn("w:t")))]
