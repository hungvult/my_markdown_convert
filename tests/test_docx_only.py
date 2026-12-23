"""Mặc định chỉ tạo DOCX (chỉ cần Python); PDF chỉ được tạo khi yêu cầu bằng --pdf."""
import os
import shutil
import subprocess
import sys

import pytest

from conftest import ROOT


def cli(tmp_path, *args, **env):
    (tmp_path / "a.md").write_text("# Chương đầu\n\nNội dung\n", encoding="utf-8")
    return subprocess.run([sys.executable, "-m", "md2docx.cli", "build", str(tmp_path / "a.md"), "-o", str(tmp_path / "a.docx"), *args],
                          cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace", env={**os.environ, **env})


def test_docx_only_tells_how_to_fill_page_numbers(tmp_path):
    p = cli(tmp_path)
    assert p.returncode == 0 and (tmp_path / "a.docx").exists() and not (tmp_path / "a.pdf").exists()
    assert "Yes" in p.stdout and "F9" in p.stdout and "bản cũ" not in p.stdout


def test_leftover_pdf_is_reported_as_outdated(tmp_path):
    (tmp_path / "a.pdf").write_bytes(b"%PDF cu")
    assert "bản cũ" in cli(tmp_path).stdout
    assert (tmp_path / "a.pdf").read_bytes() == b"%PDF cu"


def test_pdf_request_without_libreoffice_fails_but_keeps_docx(tmp_path):
    p = cli(tmp_path, "--pdf", PATH=str(tmp_path))
    if os.path.exists("/Applications/LibreOffice.app"):
        pytest.skip("LibreOffice trên macOS không phụ thuộc PATH")
    assert p.returncode == 1 and "[LỖI]" in p.stderr and "Word" in p.stderr
    assert (tmp_path / "a.docx").exists()


def test_console_without_vietnamese_support(tmp_path):
    """Windows ghi ra tệp / đường ống bằng cp1252, không có chữ Việt."""
    p = cli(tmp_path, PYTHONIOENCODING="cp1252", PYTHONUTF8="0")
    assert p.returncode == 0, p.stderr


@pytest.fixture
def build_sh(tmp_path):
    """build.sh với Python giả chỉ ghi lại tham số, không cần cài thư viện"""
    if os.name == "nt":
        pytest.skip("build.sh chỉ dùng trên Linux / macOS")
    home = tmp_path / "dự án"
    (home / ".venv" / "bin").mkdir(parents=True)
    for name in ("build.sh", "requirements.txt"):
        shutil.copy(ROOT / name, home / name)
    shutil.copy(ROOT / "requirements.txt", home / ".venv" / ".requirements")
    fake = home / ".venv" / "bin" / "python"
    fake.write_text('#!/bin/bash\nprintf "<%s>" "$@" >> "$FAKE_LOG"\necho >> "$FAKE_LOG"\n')
    fake.chmod(0o755)
    (home / "bài.md").write_text("# C\n")

    def run(*args):
        log = tmp_path / "log"
        log.write_text("")
        p = subprocess.run(["bash", str(home / "build.sh"), *args], cwd=home, capture_output=True, text=True,
                           env={**os.environ, "FAKE_LOG": str(log)})
        return p, log.read_text().splitlines()

    return run


@pytest.mark.parametrize("args, count", [([], 2), (["all"], 2), (["single"], 1), (["multi"], 1), (["bài.md"], 1)])
def test_build_sh_makes_pdf_only_on_request(build_sh, args, count):
    p, calls = build_sh(*args)
    assert p.returncode == 0 and len(calls) == count and not any("--pdf" in c for c in calls)
    for with_pdf in ([*args, "--pdf"], ["--pdf", *args]):
        p, calls = build_sh(*with_pdf)
        assert p.returncode == 0 and len(calls) == count and all("<--pdf>" in c for c in calls)


def test_build_sh_custom_paths(build_sh):
    p, [call] = build_sh("bài.md", "--pdf", "ra ngoài.docx", "cấu hình.yaml")
    assert "<bài.md><-o><ra ngoài.docx>" in call and "<-c><cấu hình.yaml>" in call and "<--pdf>" in call


def test_build_sh_rejects_unknown_option(build_sh):
    p, calls = build_sh("single", "--pfd")
    assert p.returncode == 1 and "--pfd" in p.stderr and not calls
