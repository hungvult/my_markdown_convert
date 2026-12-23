"""
Trình chuyển đổi DOCX sang PDF kết hợp cập nhật tự động Mục lục qua LibreOffice UNO API

Thư viện 'uno' chỉ có trong Python của hệ thống hoặc Python đi kèm LibreOffice, không có trong venv.
Vì vậy export_pdf() tự tìm một Python phù hợp và chạy lại module này bằng Python đó.
Module này chỉ dùng thư viện chuẩn để chạy được ở cả hai nơi.
"""
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

_MAC_APP = Path("/Applications/LibreOffice.app/Contents")
_STARTUP_TIMEOUT = 60  # giây; lần khởi động đầu tiên trên máy chậm có thể khá lâu
_CONVERT_TIMEOUT = 600

class ConversionError(Exception):
    """Lỗi hiển thị cho người dùng dưới dạng một dòng thông báo"""

def find_soffice() -> str | None:
    for name in ("soffice", "libreoffice"):
        if found := shutil.which(name):
            return found
    mac = _MAC_APP / "MacOS" / "soffice"
    return str(mac) if mac.exists() else None

def find_uno_python() -> str | None:
    """Tìm trình thông dịch Python có thể import uno"""
    if importlib.util.find_spec("uno"):
        return sys.executable
    for candidate in (_MAC_APP / "Resources" / "python", "/usr/bin/python3", shutil.which("python3")):
        if not candidate or not os.path.exists(candidate):
            continue
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
        if subprocess.run([str(candidate), "-c", "import uno"], env=env, capture_output=True).returncode == 0:
            return str(candidate)
    return None

def _connect(uno, proc, pipe_name: str):
    from com.sun.star.connection import NoConnectException

    local_ctx = uno.getComponentContext()
    resolver = local_ctx.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", local_ctx)
    deadline = time.monotonic() + _STARTUP_TIMEOUT
    while time.monotonic() < deadline:
        try:
            return resolver.resolve(f"uno:pipe,name={pipe_name};urp;StarOffice.ComponentContext")
        except NoConnectException:
            if proc.poll() is not None:
                raise ConversionError(f"LibreOffice dừng đột ngột khi khởi động (mã {proc.returncode}).")
            time.sleep(0.05)
    raise ConversionError(f"LibreOffice không phản hồi sau {_STARTUP_TIMEOUT} giây.")

def convert_with_uno(docx_path: str, pdf_path: str):
    """Cập nhật Mục lục và số trang, lưu lại DOCX rồi xuất PDF"""
    import uno
    from com.sun.star.beans import PropertyValue

    in_url = uno.systemPathToFileUrl(str(Path(docx_path).resolve()))
    out_url = uno.systemPathToFileUrl(str(Path(pdf_path).resolve()))

    # Hồ sơ người dùng riêng: không đụng tới LibreOffice đang mở, không dính tùy chỉnh của người dùng
    with tempfile.TemporaryDirectory(prefix="md2docx_lo_", ignore_cleanup_errors=True) as profile:
        pipe_name = f"md2docx_{os.getpid()}_{time.time_ns() % 10**6}"
        proc = subprocess.Popen(
            [find_soffice(), "--headless", "--invisible", "--nocrashreport", "--nodefault", "--nologo",
             "--nofirststartwizard", "--norestore", f"-env:UserInstallation={uno.systemPathToFileUrl(profile)}",
             f"--accept=pipe,name={pipe_name};urp;StarOffice.ComponentContext"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        desktop = None
        try:
            ctx = _connect(uno, proc, pipe_name)
            desktop = ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)
            doc = desktop.loadComponentFromURL(in_url, "_blank", 0, (PropertyValue("Hidden", 0, True, 0),))
            if doc is None:
                raise ConversionError(f"LibreOffice không mở được {docx_path}.")

            # Trường TOC trong DOCX được LibreOffice nạp thành một Document Index thực sự.
            # Cập nhật 2 lần: Mục lục dài thêm có thể đẩy số trang của các chương phía sau.
            indexes = doc.getDocumentIndexes()
            for _ in range(2):
                for i in range(indexes.getCount()):
                    indexes.getByIndex(i).update()
            doc.getTextFields().refresh()

            doc.store()  # DOCX giao cho người dùng cũng có sẵn Mục lục
            doc.storeToURL(out_url, (PropertyValue("FilterName", 0, "writer_pdf_Export", 0),))
            doc.close(True)
        finally:
            _shutdown(desktop, proc)

def _shutdown(desktop, proc):
    """Yêu cầu LibreOffice tự thoát; chỉ dừng cưỡng bức khi nó không phản hồi"""
    try:
        if desktop is not None:
            desktop.terminate()
        else:
            proc.terminate()
    except Exception:  # cầu nối UNO đóng ngay khi LibreOffice thoát
        pass
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()

def convert_with_command_line(docx_path: str, pdf_path: str):
    """Phương án dự phòng khi không có UNO: chỉ xuất PDF, không cập nhật được Mục lục"""
    with tempfile.TemporaryDirectory(prefix="md2docx_lo_", ignore_cleanup_errors=True) as tmp:
        result = subprocess.run(
            [find_soffice(), "--headless", f"-env:UserInstallation={Path(tmp, 'profile').as_uri()}",
             "--convert-to", "pdf", "--outdir", tmp, docx_path],
            capture_output=True, text=True, timeout=_CONVERT_TIMEOUT)
        produced = Path(tmp) / (Path(docx_path).stem + ".pdf")
        if not produced.exists():
            raise ConversionError(f"LibreOffice không xuất được PDF. {result.stderr.strip()[-300:]}")
        shutil.move(str(produced), pdf_path)

def _count_equations(docx_path) -> int:
    with zipfile.ZipFile(docx_path) as z:
        return len(re.findall(rb"<m:oMath[ >]", z.read("word/document.xml")))

def _convert(python: str, docx_path: str, pdf_path: str):
    """
    Cập nhật Mục lục trên một BẢN SAO của DOCX. LibreOffice thiếu thành phần Math sẽ xóa sạch công thức khi lưu,
    nên DOCX gốc chỉ được thay thế khi bản sao còn đủ công thức.
    """
    with tempfile.TemporaryDirectory(prefix="md2docx_") as tmp:
        work = str(Path(tmp, "work.docx"))
        shutil.copyfile(docx_path, work)
        if python == sys.executable:
            convert_with_uno(work, pdf_path)
        else:
            result = subprocess.run([python, os.path.abspath(__file__), "--worker", work, pdf_path],
                                    capture_output=True, text=True, timeout=_CONVERT_TIMEOUT)
            if result.returncode != 0:
                raise ConversionError((result.stderr.strip().splitlines() or ["không rõ nguyên nhân"])[-1])
        if _count_equations(work) < _count_equations(docx_path):
            print("[CẢNH BÁO] LibreOffice trên máy này thiếu thành phần Math nên CÔNG THỨC BỊ TRỐNG trong PDF. "
                  "Cài đặt rồi chạy lại: sudo apt install libreoffice-math\n"
                  "           File DOCX được giữ nguyên với đầy đủ công thức; Mục lục sẽ cập nhật khi mở bằng Word.")
        else:
            shutil.copyfile(work, docx_path)

def export_pdf(docx_path: str, pdf_path: str | None = None) -> int:
    """
    Xuất PDF từ DOCX. Trả về mã thoát: 0 nếu thành công hoặc máy không có LibreOffice (PDF là phần tùy chọn),
    1 nếu có LibreOffice nhưng chuyển đổi thất bại.
    """
    pdf_path = pdf_path or str(Path(docx_path).with_suffix(".pdf"))
    if not find_soffice():
        print("[CẢNH BÁO] Không tìm thấy LibreOffice nên bỏ qua bước xuất PDF. File DOCX vẫn dùng được: "
              "mở bằng Word và chọn 'Yes' khi được hỏi cập nhật trường để tạo Mục lục.")
        return 0

    print(f"[*] Đang cập nhật Mục lục và chuyển đổi sang PDF: {pdf_path}...", flush=True)
    try:
        python = find_uno_python()
        if python is None:
            convert_with_command_line(docx_path, pdf_path)
            print("[CẢNH BÁO] Không có thư viện UNO nên Mục lục và số trang trong PDF chưa được cập nhật, "
                  "công thức (nếu có) cần được kiểm tra lại. "
                  "Cài đặt: sudo apt install python3-uno")
        else:
            _convert(python, docx_path, pdf_path)
    except subprocess.TimeoutExpired:
        print(f"[LỖI] Xuất PDF quá {_CONVERT_TIMEOUT} giây, đã dừng.", file=sys.stderr)
        return 1
    except Exception as e:  # UNO ném lỗi riêng của LibreOffice; file DOCX đã có sẵn nên chỉ cần báo rõ
        print(f"[LỖI] Không xuất được PDF: {e}. File DOCX đã tạo trước đó vẫn dùng được.", file=sys.stderr)
        return 1
    print(f"[THÀNH CÔNG] Đã tạo file PDF: {pdf_path}")
    return 0

if __name__ == "__main__":
    # Khi chạy trực tiếp theo đường dẫn, thư mục md2docx/ đứng đầu sys.path và parser.py, config.py có thể che thư viện khác
    sys.path[:] = [p for p in sys.path if os.path.abspath(p or ".") != os.path.dirname(os.path.abspath(__file__))]
    args = sys.argv[1:]
    if args[:1] == ["--worker"]:
        convert_with_uno(args[1], args[2])
        sys.exit(0)
    if not args:
        print("Sử dụng: python3 -m md2docx.pdf_converter <input.docx> [output.pdf]")
        sys.exit(2)
    sys.exit(export_pdf(args[0], args[1] if len(args) > 1 else None))
