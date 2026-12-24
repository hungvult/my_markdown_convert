"""
Giao diện dòng lệnh CLI cho md2docx
Hỗ trợ:
- Chuyển đổi 1 file Markdown: python -m md2docx.cli build templates/single_file -o out/single_file/output.docx
- Chuyển đổi 1 thư mục chứa các chương: python -m md2docx.cli build templates/multi_chapter -o out/multi_chapter/output.docx
"""
import os
import sys
import argparse
import re
import yaml
from pathlib import Path
from typing import Callable

from .config import TOC_DEPTH
from .blocks import BlockBuilder, Equation, Figure, Heading, Paragraph, Table, walk
from .parser import MarkdownDocParser, plain_text
from .indexer import DocIndexer
from .docx_builder import DocxReportBuilder

class BuildError(Exception):
    """Lỗi do dữ liệu đầu vào, hiển thị cho người dùng dưới dạng một dòng thông báo"""

def create_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Chuyển đổi Markdown sang DOCX chuẩn Đồ án tốt nghiệp")
    subparsers = parser.add_subparsers(dest="command", help="Lệnh thực thi")

    build_cmd = subparsers.add_parser("build", help="Biên dịch tài liệu Markdown sang DOCX")
    build_cmd.add_argument("input_path", help="Đường dẫn file .md hoặc thư mục chứa tài liệu/các chương")
    build_cmd.add_argument("-o", "--output", default="out/Bao_Cao_Tot_Nghiep.docx", help="Tên file DOCX đầu ra")
    build_cmd.add_argument("-c", "--config", default="", help="Đường dẫn file cấu hình metadata YAML (tự nhận diện nếu để trống)")
    build_cmd.add_argument("-b", "--bib", default="", help="Đường dẫn file BibTeX references.bib (tự nhận diện nếu để trống)")
    build_cmd.add_argument("--pdf", action="store_true", help="Cập nhật Mục lục và xuất thêm file PDF (cần LibreOffice)")

    return parser

def find_project_root(input_path: str) -> Path:
    """Xác định thư mục gốc của bộ tài liệu (nơi chứa thesis.yaml, references.bib, assets/)"""
    path = Path(input_path).resolve()
    p = path.parent if path.is_file() else path

    # Nếu đang trỏ trực tiếp vào thư mục con 'chapters'
    if p.name == "chapters" and (p.parent / "thesis.yaml").exists():
        return p.parent
    if (p / "thesis.yaml").exists() or (p / "references.bib").exists():
        return p
    if (p / "chapters").is_dir():
        return p
    return p

def natural_key(path: Path) -> list:
    """Sắp xếp tự nhiên: 2_b.md đứng trước 10_c.md"""
    return [(0, int(part), "") if part.isdigit() else (1, 0, part) for part in re.split(r'(\d+)', path.name) if part]

def collect_markdown_files(input_path: str) -> list[str]:
    """Thu thập danh sách các file Markdown theo thứ tự tên"""
    path = Path(input_path).resolve()
    if path.is_file():
        return [str(path)]
    if not path.is_dir():
        raise BuildError(f"Không tìm thấy đường dẫn: {input_path}")
    # Ưu tiên thư mục con 'chapters', sau đó đến các file .md ngay tại thư mục chỉ định
    for folder in (path / "chapters", path):
        files = sorted((f for f in folder.glob("*.md") if not f.name.startswith(".")), key=natural_key)
        # README chỉ là ghi chú của thư mục, trừ khi nó là tệp duy nhất
        files = [f for f in files if f.stem.lower() != "readme"] or files
        if files:
            return [str(f) for f in files]
    return []

def _choice(raw_cfg: dict, keys: tuple, choices: dict, default, warn: Callable[[str], None]):
    """Đọc một tùy chọn có tập giá trị cố định; choices = {giá trị: các cách viết được chấp nhận}"""
    key = next((k for k in keys if k in raw_cfg), None)
    if key is None:
        return default
    text = str(raw_cfg[key]).strip().lower()
    for value, spellings in choices.items():
        if text in spellings:
            return value
    allowed = ", ".join(spellings[0] for spellings in choices.values())
    warn(f"Giá trị '{raw_cfg[key]}' của '{key}' không hợp lệ (chấp nhận: {allowed}), dùng mặc định.")
    return default

def load_metadata(config_path: str, frontmatter_meta: dict, warn: Callable[[str], None] = print) -> dict:
    """Hợp nhất và chuẩn hóa metadata từ file config và frontmatter"""
    meta = {
        "don_vi": [
            "TRƯỜNG ĐẠI HỌC GIAO THÔNG VẬN TẢI",
            "KHOA CÔNG NGHỆ THÔNG TIN"
        ],
        "loai": "ĐỒ ÁN TỐT NGHIỆP",
        "nhan_de_tai": "ĐỀ TÀI:",
        "de_tai": ["XÂY DỰNG HỆ THỐNG QUẢN LÝ DOANH NGHIỆP TRỰC TUYẾN"],
        "logo_path": "assets/logo.jpg",
        "thong_tin": [],
        "dia_diem": "Hà Nội",
        "nam": "2026"
    }

    raw_cfg = {}
    if config_path and os.path.exists(config_path):
        try:
            text = Path(config_path).read_text(encoding="utf-8")
            raw_cfg = yaml.safe_load(MarkdownDocParser.normalize_source(text)) or {}
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
            raise BuildError(f"Không đọc được file cấu hình {config_path}: {e}")
        if not isinstance(raw_cfg, dict):
            raise BuildError(f"File cấu hình {config_path} phải ở dạng 'khóa: giá trị'.")

    # Frontmatter có độ ưu tiên cao hơn
    if frontmatter_meta:
        raw_cfg.update(frontmatter_meta)
    # Khóa để trống trong YAML (giá trị null) coi như không khai báo
    raw_cfg = {k: v for k, v in raw_cfg.items() if v is not None}

    # Bìa sẽ dùng dữ liệu mẫu nếu thiếu các trường này, người dùng cần được biết trước khi nộp bài
    if not raw_cfg.get("de_tai"):
        warn("Chưa khai báo 'de_tai' trong thesis.yaml hoặc frontmatter, trang bìa đang dùng tên đề tài mẫu.")
    if not any(k in raw_cfg for k in ("thong_tin", "gvhd", "sinh_vien", "svth", "mssv")):
        warn("Chưa khai báo 'thong_tin' (giảng viên, sinh viên), trang bìa đang dùng thông tin mẫu.")

    # 1. Chuẩn hóa don_vi
    if "don_vi" in raw_cfg:
        dv = raw_cfg["don_vi"]
        if isinstance(dv, list):
            meta["don_vi"] = [str(x).strip() for x in dv if str(x or "").strip()]
        elif isinstance(dv, str) and dv.strip():
            meta["don_vi"] = [dv.strip()]
    elif "truong" in raw_cfg or "khoa" in raw_cfg:
        dv_list = []
        if raw_cfg.get("truong"):
            dv_list.append(str(raw_cfg["truong"]).strip())
        if raw_cfg.get("khoa"):
            dv_list.append(str(raw_cfg["khoa"]).strip())
        if dv_list:
            meta["don_vi"] = dv_list

    # 2. Chuẩn hóa loai / loai_tai_lieu
    if "loai" in raw_cfg:
        meta["loai"] = str(raw_cfg["loai"]).strip()
    elif "loai_tai_lieu" in raw_cfg:
        meta["loai"] = str(raw_cfg["loai_tai_lieu"]).strip()

    # 3. Chuẩn hóa nhan_de_tai
    if "nhan_de_tai" in raw_cfg:
        meta["nhan_de_tai"] = str(raw_cfg["nhan_de_tai"]).strip()

    # 4. Chuẩn hóa de_tai (hỗ trợ list hoặc chuỗi có \n)
    if "de_tai" in raw_cfg:
        dt = raw_cfg["de_tai"]
        if isinstance(dt, list):
            meta["de_tai"] = [str(x).strip() for x in dt if str(x or "").strip()]
        elif isinstance(dt, str):
            lines = [line.strip() for line in dt.splitlines() if line.strip()]
            meta["de_tai"] = lines if lines else [dt.strip()]

    # 5. Chuẩn hóa logo_path
    if "logo_path" in raw_cfg:
        meta["logo_path"] = str(raw_cfg["logo_path"]).strip()

    # 6. Chuẩn hóa thong_tin
    if "thong_tin" in raw_cfg and isinstance(raw_cfg["thong_tin"], list):
        norm_info = []
        for item in raw_cfg["thong_tin"]:
            if isinstance(item, dict):
                nhan = str(item.get("nhan", "")).strip()
                val = item.get("gia_tri", [])
                if isinstance(val, (list, tuple)):
                    vals = [str(v).strip() for v in val if str(v).strip()]
                elif val is not None and str(val).strip():
                    vals = [str(val).strip()]
                else:
                    vals = []
                if nhan or vals:
                    norm_info.append({"nhan": nhan, "gia_tri": vals})
        meta["thong_tin"] = norm_info
    else:
        # Fallback từ các trường cũ: gvhd, nhom, lop, svth / mssv / sinh_vien
        norm_info = []
        # GVHD
        if "gvhd" in raw_cfg:
            g = raw_cfg["gvhd"]
            gv_list = [str(x).strip() for x in g] if isinstance(g, list) else [str(g).strip()]
            norm_info.append({"nhan": "Giảng viên hướng dẫn:", "gia_tri": gv_list})
        else:
            norm_info.append({"nhan": "Giảng viên hướng dẫn:", "gia_tri": ["TS. Nguyễn Văn A"]})

        # Nhóm (nếu có)
        if "nhom" in raw_cfg and str(raw_cfg["nhom"]).strip():
            norm_info.append({"nhan": "Nhóm:", "gia_tri": [str(raw_cfg["nhom"]).strip()]})

        # Sinh viên
        if "sinh_vien" in raw_cfg and isinstance(raw_cfg["sinh_vien"], list):
            sv_list = []
            for s in raw_cfg["sinh_vien"]:
                if isinstance(s, dict):
                    ten = s.get("ten", "")
                    ms = s.get("mssv", "")
                    lp = s.get("lop", "")
                    line = f"{ten} - {ms}" if ms else ten
                    if lp:
                        line += f" ({lp})"
                    sv_list.append(line.strip())
                elif isinstance(s, str) and s.strip():
                    sv_list.append(s.strip())
            if sv_list:
                norm_info.append({"nhan": "Sinh viên thực hiện:", "gia_tri": sv_list})
        elif "svth" in raw_cfg or "mssv" in raw_cfg:
            sv = str(raw_cfg.get("svth", "Trần Văn B")).strip()
            ms = str(raw_cfg.get("mssv", "")).strip()
            line = f"{sv} - {ms}" if ms else sv
            norm_info.append({"nhan": "Sinh viên thực hiện:", "gia_tri": [line]})
        else:
            norm_info.append({"nhan": "Sinh viên thực hiện:", "gia_tri": ["Trần Văn B - 20123456"]})

        # Lớp (nếu có)
        if "lop" in raw_cfg and str(raw_cfg["lop"]).strip():
            norm_info.append({"nhan": "Lớp:", "gia_tri": [str(raw_cfg["lop"]).strip()]})

        meta["thong_tin"] = norm_info

    # 7. Chuẩn hóa dia_diem & nam
    if "dia_diem" in raw_cfg and str(raw_cfg["dia_diem"]).strip():
        meta["dia_diem"] = str(raw_cfg["dia_diem"]).strip()
    if "nam" in raw_cfg and str(raw_cfg["nam"]).strip():
        meta["nam"] = str(raw_cfg["nam"]).strip()

    # 8. Tùy chọn trình bày
    meta["phu_bia"] = _choice(raw_cfg, ("phu_bia", "subcover"), {
        True: ("true", "có", "co", "yes", "on", "1"), False: ("false", "không", "khong", "no", "off", "0")}, True, warn)
    meta["toc_depth"] = _choice(raw_cfg, ("toc_depth",), {n: (str(n),) for n in range(1, 7)}, TOC_DEPTH, warn)
    meta["chu_thich_bang"] = _choice(raw_cfg, ("chu_thich_bang",), {
        "tren": ("tren", "trên", "above"), "duoi": ("duoi", "dưới", "below")}, "tren", warn)

    # Lưu lại các trường thô để tương thích
    for k, v in raw_cfg.items():
        if k not in meta:
            meta[k] = v

    return meta

def find_first(*candidates: Path) -> str:
    """Đường dẫn tồn tại đầu tiên trong danh sách, hoặc chuỗi rỗng"""
    return next((str(c) for c in candidates if c.is_file()), "")

def read_sources(md_files: list[str], parser: MarkdownDocParser) -> tuple[dict, list]:
    """
    Đọc các tệp Markdown, trả về (frontmatter của tệp đầu tiên, cây khối của toàn tài liệu).
    Mỗi tệp được phân tích độc lập để lỗi quên đóng code / comment không lan sang chương sau.
    """
    frontmatter: dict = {}
    blocks: list = []
    for idx, fpath in enumerate(md_files):
        try:
            text = Path(fpath).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            raise BuildError(f"Tệp {fpath} không phải mã hóa UTF-8. Hãy lưu lại tệp với mã hóa UTF-8.")
        meta, content = parser.extract_frontmatter(parser.normalize_source(text))
        if idx == 0:
            frontmatter = meta
        tokens = parser.parse_to_tokens(parser.clean_source(content, Path(fpath).name))
        blocks += BlockBuilder(parser).build(tokens)
    return frontmatter, blocks

def resolve_logo(metadata: dict, project_root: Path, input_path: str, warn: Callable[[str], None]):
    """Tìm logo theo cấu hình, dùng logo mặc định của engine nếu không có"""
    logo = metadata.get("logo_path", "assets/logo.jpg")
    default = Path(__file__).parent / "assets" / "logo.jpg"
    found = find_first(project_root / logo, project_root / "assets" / Path(logo).name, Path(input_path).parent / logo)
    if not found and logo != "assets/logo.jpg":
        warn(f"Không tìm thấy logo '{logo}', dùng logo mặc định.")
    metadata["logo_path"] = found or str(default)

def index_blocks(blocks: list, indexer: DocIndexer, parser: MarkdownDocParser):
    """Pass 1: đánh số Chương, Mục, Hình, Bảng, Công thức và trích dẫn theo thứ tự xuất hiện"""
    for block in walk(blocks):
        if isinstance(block, Heading):
            attrs = re.search(r'\s*\{[^{}]+\}\s*$', block.raw)
            title = block.raw[:attrs.start()] if attrs else block.raw
            children = parser.parse_inline(title)
            indexer.scan_citations(children)
            plain = indexer.resolve_citations(plain_text(children))
            block.info = indexer.register_heading(block.level, plain + (attrs.group() if attrs else ""))
        elif isinstance(block, Paragraph):
            indexer.scan_citations(block.children)
        elif isinstance(block, Figure):
            indexer.scan_citations(block.caption)
            block.entry = indexer.register_figure(block.caption, block.fig_id)
        elif isinstance(block, Table):
            indexer.scan_citations(block.caption)
            if block.caption:
                block.entry = indexer.register_table(block.caption, block.tbl_id)
            for row in block.rows:
                for cell in row:
                    indexer.scan_citations(cell.children)
        elif isinstance(block, Equation):
            block.label = indexer.register_equation(block.eq_id)

def run_pipeline(input_path: str, output_docx: str, config_path: str = "", bib_path: str = "") -> int:
    """
    Quy trình biên dịch 2-pass, trả về số cảnh báo:
    1. Parse Markdown thành cây khối.
    2. Pass 1: Indexer đăng ký Heading, Bảng, Hình, Phương trình, Trích dẫn BibTeX.
    3. Pass 2: DocxReportBuilder sinh tài liệu và resolve tham chiếu chéo / trích dẫn.
    """
    warnings: list[str] = []

    def warn(message: str):
        if message not in warnings:
            warnings.append(message)
            print(f"[CẢNH BÁO] {message}")

    for path, name in ((config_path, "cấu hình"), (bib_path, "BibTeX")):
        if path and not os.path.isfile(path):
            raise BuildError(f"Không tìm thấy tệp {name}: {path}")

    if Path(output_docx).suffix.lower() != ".docx":
        raise BuildError(f"Tệp đầu ra phải có đuôi .docx: {output_docx} (thêm --pdf để xuất kèm PDF cùng tên)")

    md_files = collect_markdown_files(input_path)
    if not md_files:
        raise BuildError(f"Không có file Markdown nào tại: {input_path}")

    project_root = find_project_root(input_path)
    print(f"[*] Gốc dự án tài liệu: {project_root}")
    print(f"[*] Đang thu thập nội dung từ {len(md_files)} tệp Markdown...")
    parser = MarkdownDocParser(warn)
    frontmatter, blocks = read_sources(md_files, parser)

    # Metadata, logo và cơ sở dữ liệu BibTeX (tự động dò nếu không truyền)
    input_dir = Path(input_path).parent
    config_path = config_path or find_first(project_root / "thesis.yaml", input_dir / "thesis.yaml", Path("thesis.yaml"))
    metadata = load_metadata(config_path, frontmatter, warn)
    resolve_logo(metadata, project_root, input_path, warn)
    indexer = DocIndexer(warn)
    bib_path = bib_path or find_first(project_root / "references.bib", input_dir / "references.bib", Path("references.bib"))
    if bib_path:
        print(f"[*] Đang nạp cơ sở dữ liệu trích dẫn BibTeX: {bib_path}")
        indexer.load_bibtex(bib_path)

    print("[*] Thực hiện Pass 1: Định chỉ mục, đánh số phân cấp cho Chương, Bảng, Hình, Công thức, Trích dẫn...")
    index_blocks(blocks, indexer, parser)
    indexer.audit_document()

    print("[*] Thực hiện Pass 2: Dựng tài liệu DOCX và resolve tham chiếu chéo / trích dẫn...")
    builder = DocxReportBuilder(metadata=metadata, indexer=indexer, base_dir=str(project_root))
    builder.initialize_document()
    builder.render_blocks(blocks)

    try:
        builder.save(output_docx)
    except OSError as e:
        raise BuildError(f"Không ghi được tệp {output_docx} ({e.strerror}). Hãy đóng tệp nếu đang mở trong Word rồi thử lại.")
    summary = f" (có {len(warnings)} cảnh báo, xem phía trên)" if warnings else ""
    print(f"[THÀNH CÔNG] Đã tạo file: {output_docx}{summary}")
    return len(warnings)

def print_word_steps(output_docx: str):
    """Chỉ chương trình dàn trang mới biết số trang, nên bước này do Word thực hiện"""
    print("[*] Mở file bằng Word và chọn 'Yes' khi được hỏi cập nhật trường để điền số trang cho Mục lục và các danh mục. "
          "Nếu Word không hỏi, nhấn Ctrl+A rồi F9.")
    pdf_path = Path(output_docx).with_suffix(".pdf")
    if pdf_path.exists():
        print(f"[CẢNH BÁO] {pdf_path} là bản cũ, không khớp với DOCX vừa tạo. Thêm --pdf để xuất lại.")

def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        # Windows ghi ra tệp / đường ống bằng bảng mã không có chữ Việt: thay ký tự thiếu thay vì dừng giữa chừng
        stream.reconfigure(errors="replace")
    parser = create_arg_parser()
    args = parser.parse_args()
    if args.command != "build":
        parser.print_help()
        return 2
    try:
        run_pipeline(args.input_path, args.output, args.config, args.bib)
    except BuildError as e:
        print(f"[LỖI] {e}", file=sys.stderr)
        return 1
    if args.pdf:
        from .pdf_converter import export_pdf
        return export_pdf(args.output)
    print_word_steps(args.output)
    return 0

if __name__ == "__main__":
    sys.exit(main())
