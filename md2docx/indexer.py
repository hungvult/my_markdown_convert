"""
Bộ định chỉ mục và tính toán tĩnh 2-pass (Indexer & Static Resolver)
- Pass 1: Quét AST, gán số thứ tự phân cấp cho Chương, Mục, Tiểu mục, Bảng, Hình, Phương trình.
- Pass 2: Thay thế tham chiếu chéo ([@fig:...], [@tbl:...], [@eq:...]) thành số hiển thị tĩnh.
"""
import re
from typing import Any, Callable, Dict, List, Optional

from .bibtex import parse_bibtex
from .parser import MarkdownDocParser

# Khóa trích dẫn / nhãn: cho phép dấu chấm và gạch chéo ở giữa (doe.2020, DBLP:conf/x) nhưng không ở cuối
_KEY = r'[\w](?:[\w:./+-]*\w)?'
_LABEL_PREFIXES = ("fig:", "tbl:", "eq:", "sec:")
_BARE_KEY = rf'(?<![\w@])@({_KEY})'
# Tiền tố chương do người viết tự gõ: 'Chương 1.', 'CHƯƠNG II:', 'Chương 3 -', '5.'  (không phải 'Chương trình ...')
_CHAPTER_PREFIX = re.compile(
    r'^(?:CHƯƠNG\s+(?:\d+\b|[IVXLC]+(?=\s*(?:[.:–—-]|$)))\s*[.:–—-]?|\d+[.:)](?=\s))\s*', re.IGNORECASE)

# Số mục do người viết tự gõ: '1.2. ', '1.2 ', 'A.1: ', '3. ', '3) '  (không phải '3 giai đoạn', '2026 là ...')
_SECTION_NUMBER = re.compile(r'^(?:(?:[A-Za-z]|\d+)(?:\.\d+)+[.:\s]+|\d{1,2}[.)]\s+)')

class DocIndexer:
    def __init__(self, warn: Callable[[str], None] = print):
        self.warn = warn

        # State counters
        self.chapter_idx = 0
        self.h2_idx = 0
        self.h3_idx = 0
        self.fig_idx = 0
        self.tbl_idx = 0
        self.eq_idx = 0
        
        # Chế độ phụ lục (Appendix Mode)
        self.in_appendix = False
        self.appendix_idx = 0
        self.current_appendix_letter = ""

        # Đang ở phần đầu tài liệu (Lời cảm ơn, ...): đề mục con không đánh số
        self.in_front_matter = False

        # Đã có tiêu đề cấp 1 ở phần nội dung; nếu chưa thì '##' là cấp cao nhất của tài liệu
        self.has_body_h1 = False

        # Symbol table: id -> display_label (ví dụ: 'fig:arch' -> 'Hình 1.1')
        self.symbols: Dict[str, str] = {}
        
        # Danh mục để xuất bảng tra cứu
        self.figures_catalog: List[Dict[str, Any]] = []
        self.tables_catalog: List[Dict[str, Any]] = []
        
        # Cơ sở dữ liệu và bộ theo dõi trích dẫn BibTeX (Vancouver)
        self.bib_entries: Dict[str, dict] = {}
        self.citation_counter = 0
        self.citation_map: Dict[str, int] = {}
        self.cited_entries: List[dict] = []
        
        # Document structural auditing flags
        self.has_toc_heading = False
        self.has_lof_heading = False
        self.has_lot_heading = False
        self.has_references_heading = False

    def _parse_heading_attributes(self, raw_title: str) -> tuple[str, bool, Optional[str], set]:
        """
        Bóc tách các thuộc tính như {-}, {.unnumbered}, {.appendix}, {.frontmatter}, {#id} từ tiêu đề Markdown.
        Trả về: (clean_title, is_unnumbered, heading_id, classes)
        """
        is_unnumbered = False
        heading_id = None
        classes = set()
        
        m = re.search(r'\s*\{([^}]+)\}\s*$', raw_title)
        if m:
            raw_attr = m.group(1).strip()
            tokens = raw_attr.split()
            recognized = False
            for tok in tokens:
                if tok == '-' or tok.lower() in ('.unnumbered', 'unnumbered'):
                    is_unnumbered = True
                    recognized = True
                elif tok.startswith('.'):
                    classes.add(tok[1:].lower())
                    recognized = True
                elif tok.startswith('#'):
                    heading_id = tok[1:].lower()
                    recognized = True
                elif tok.lower() in ('appendix', 'frontmatter', 'toc', 'lof', 'lot', 'references', 'bibliography'):
                    classes.add(tok.lower())
                    recognized = True
            
            if recognized:
                clean = raw_title[:m.start()].strip()
                return clean, is_unnumbered, heading_id, classes

        return raw_title.strip(), is_unnumbered, heading_id, classes

    def lint_heading(self, level: int, clean_title: str, info: dict):
        """Kiểm tra và cảnh báo nếu tiêu đề nghi vấn chức năng nhưng thiếu thuộc tính bắt buộc"""
        if level != 1:
            return
            
        t_upper = clean_title.upper()
        
        if ("MỤC LỤC" in t_upper or "TABLE OF CONTENTS" in t_upper) and not info.get("is_toc"):
            self.warn(f"Tiêu đề '{clean_title}' có khả năng là Mục lục nhưng thiếu '{{#toc .frontmatter}}'. Bảng Mục lục tự động sẽ không được sinh ra!")
            
        elif ("DANH MỤC HÌNH" in t_upper or "DANH MỤC CÁC HÌNH" in t_upper or "LIST OF FIGURES" in t_upper) and not info.get("is_lof"):
            self.warn(f"Tiêu đề '{clean_title}' có khả năng là Danh mục hình ảnh nhưng thiếu '{{#lof .frontmatter}}'. Danh mục hình sẽ không được sinh ra!")
            
        elif ("DANH MỤC BẢNG" in t_upper or "DANH MỤC CÁC BẢNG" in t_upper or "LIST OF TABLES" in t_upper) and not info.get("is_lot"):
            self.warn(f"Tiêu đề '{clean_title}' có khả năng là Danh mục bảng biểu nhưng thiếu '{{#lot .frontmatter}}'. Danh mục bảng sẽ không được sinh ra!")
            
        elif ("TÀI LIỆU THAM KHẢO" in t_upper or "REFERENCES" in t_upper or "BIBLIOGRAPHY" in t_upper) and not info.get("is_references"):
            self.warn(f"Tiêu đề '{clean_title}' có khả năng là Tài liệu tham khảo nhưng thiếu '{{#references -}}'. Danh mục trích dẫn BibTeX sẽ không được kết xuất!")
            
        elif re.match(r'^(?:PHỤ\s+LỤC|APPENDIX)\b', t_upper) and not info.get("is_appendix"):
            self.warn(f"Tiêu đề '{clean_title}' có khả năng là Phụ lục nhưng thiếu '{{.appendix}}'. Các đề mục con và bảng/hình sẽ không chuyển sang đánh số chữ cái (A, B, C...)!")
            
        elif any(fm in t_upper for fm in ["LỜI CẢM ƠN", "LỜI CAM ĐOAN", "TÓM TẮT"]) and not info.get("is_front_matter"):
            self.warn(f"Tiêu đề '{clean_title}' thuộc phần đầu tài liệu nhưng thiếu '{{.frontmatter}}'. Tiêu đề này sẽ bị xử lý như một Chương nội dung!")
            
        elif any(sb in t_upper for sb in ["MỞ ĐẦU", "KẾT LUẬN"]) and not info.get("is_unnumbered"):
            self.warn(f"Tiêu đề '{clean_title}' thường là phần không đánh số nhưng thiếu '{{-}}'. Tiêu đề này sẽ được đánh số như một Chương bình thường!")

    def audit_document(self):
        """Kiểm toán tổng thể tài liệu sau Pass 1 và in cảnh báo nếu thiếu các thành phần cấu trúc"""
        if not self.has_toc_heading:
            self.warn("Tài liệu không chứa tiêu đề Mục lục '{#toc .frontmatter}'. Báo cáo xuất ra sẽ thiếu bảng Mục lục.")
        if self.figures_catalog and not self.has_lof_heading:
            self.warn(f"Tài liệu có chứa {len(self.figures_catalog)} hình ảnh nhưng thiếu tiêu đề Danh mục hình '{{#lof .frontmatter}}'.")
        if self.tables_catalog and not self.has_lot_heading:
            self.warn(f"Tài liệu có chứa {len(self.tables_catalog)} bảng biểu nhưng thiếu tiêu đề Danh mục bảng '{{#lot .frontmatter}}'.")
        if self.cited_entries and not self.has_references_heading:
            self.warn(f"Tài liệu trích dẫn {len(self.cited_entries)} nguồn tài liệu BibTeX nhưng không có tiêu đề '{{#references -}}'. Danh mục trích dẫn sẽ không xuất hiện.")

    def register_heading(self, level: int, raw_title: str) -> dict:
        """
        Đăng ký tiêu đề và phân loại 100% qua thuộc tính tường minh
        """
        raw_title = raw_title.strip()
        clean_title, is_unnumbered, heading_id, classes = self._parse_heading_attributes(raw_title)
        
        # Nhận diện cờ chức năng từ thuộc tính
        is_toc = heading_id == 'toc' or 'toc' in classes
        is_lof = heading_id in ('lof', 'figures') or 'lof' in classes or 'figures' in classes
        is_lot = heading_id in ('lot', 'tables') or 'lot' in classes or 'tables' in classes
        is_references = heading_id in ('references', 'bibliography') or 'references' in classes or 'bib' in classes
        is_appendix = 'appendix' in classes or heading_id == 'appendix'
        is_front_matter = 'frontmatter' in classes or is_toc or is_lof or is_lot

        if is_toc:
            self.has_toc_heading = True
        if is_lof:
            self.has_lof_heading = True
        if is_lot:
            self.has_lot_heading = True
        if is_references:
            self.has_references_heading = True

        if level == 1:
            # Mục lục và các danh mục chỉ chứa nội dung tự sinh, nên '##' phía sau thuộc về phần nội dung
            self.in_front_matter = is_front_matter and not (is_toc or is_lof or is_lot)
            self.has_body_h1 = self.has_body_h1 or not is_front_matter

        # Cấp trong Mục lục: tài liệu không có tiêu đề cấp 1 thì '##' đứng ở cấp đầu tiên
        is_promoted = level in (2, 3) and not self.has_body_h1 and not self.in_front_matter
        outline_level = None if 'notoc' in classes else level - (2 if is_promoted else 1)

        def result(kind: str, display: str, **flags) -> dict:
            base = {
                "outline_level": outline_level, "in_front_matter": self.in_front_matter,
                "level": level, "type": kind, "display": display, "id": heading_id,
                "is_front_matter": False, "is_toc": False, "is_lof": False, "is_lot": False,
                "is_references": False, "is_appendix": False, "is_unnumbered": False,
            }
            return base | flags

        # Heading 1
        if level == 1:
            self.in_appendix = is_appendix and not is_front_matter

            if is_front_matter:
                res = result("front_matter", clean_title.upper(), is_front_matter=True, is_unnumbered=True,
                             is_toc=is_toc, is_lof=is_lof, is_lot=is_lot)

            elif is_appendix:
                # Trích xuất ký hiệu nếu có trong tiêu đề (Phụ lục A, Phụ lục 2), không lấy nhầm
                # chữ cái đầu của từ kế tiếp (PHỤ LỤC CẤU HÌNH)
                m_letter = re.search(r'(?:PHỤ\s+LỤC|APPENDIX)\s+([A-Za-z]|\d{1,2})\b', clean_title, re.IGNORECASE)
                if m_letter:
                    spec = m_letter.group(1)
                    self.appendix_idx = ord(spec.upper()) - ord('A') + 1 if spec.isalpha() else max(1, int(spec))
                else:
                    self.appendix_idx += 1
                letter = self._appendix_letter(self.appendix_idx)

                self.current_appendix_letter = letter
                self._reset_counters()

                # Chuẩn hóa tên hiển thị phụ lục
                display = clean_title.upper()
                if not re.match(r'^(?:PHỤ\s+LỤC|APPENDIX)\b', clean_title, re.IGNORECASE):
                    display = f"PHỤ LỤC {letter}. {display}"
                res = result("special_body", display, is_appendix=True, is_unnumbered=is_unnumbered, appendix_letter=letter)

            elif is_references:
                res = result("special_body", clean_title.upper(), is_references=True, is_unnumbered=True)

            elif is_unnumbered:
                final_title = _CHAPTER_PREFIX.sub('', clean_title)
                res = result("special_body", final_title.upper(), is_unnumbered=True)

            else:
                # Chương thông thường
                self.chapter_idx += 1
                # Hình / bảng / công thức ở phần Mở đầu đã mang số 1.x, nên Chương 1 đếm tiếp để không trùng số
                self._reset_counters(keep_labels=self.chapter_idx == 1)
                c_title = _CHAPTER_PREFIX.sub('', clean_title)
                res = result("chapter", f"CHƯƠNG {self.chapter_idx}. {c_title.upper()}")

        # Heading 2, 3
        elif level in (2, 3):
            kind = "section" if level == 2 else "subsection"
            c_title = _SECTION_NUMBER.sub('', clean_title).strip()
            if is_unnumbered or self.in_front_matter:
                res = result(kind, c_title, is_appendix=self.in_appendix, is_unnumbered=True)
            else:
                if level == 2:
                    self.h2_idx += 1
                    self.h3_idx = 0
                    num = f"{self._section_prefix()}{self.h2_idx}"
                else:
                    self.h3_idx += 1
                    num = f"{self._section_prefix()}{max(1, self.h2_idx)}.{self.h3_idx}"
                res = result(kind, f"{num}. {c_title}", num=num, is_appendix=self.in_appendix)

        else:
            res = result("heading", clean_title, is_unnumbered=True)

        if heading_id:
            self._add_symbol(heading_id, "sec:", res["display"])

        # Chạy bộ linter cảnh báo tiêu đề
        self.lint_heading(level, clean_title, res)

        return res

    def _prefix(self) -> str:
        return self.current_appendix_letter if self.in_appendix else str(max(1, self.chapter_idx))

    def _section_prefix(self) -> str:
        """Phần số đứng trước số mục; mục nằm ngoài mọi chương được đánh số thẳng 1., 1.1."""
        return f"{self._prefix()}." if self.in_appendix or self.chapter_idx else ""

    def _reset_counters(self, keep_labels: bool = False):
        self.h2_idx = 0
        self.h3_idx = 0
        if not keep_labels:
            self.fig_idx = 0
            self.tbl_idx = 0
            self.eq_idx = 0

    @staticmethod
    def _appendix_letter(idx: int) -> str:
        """1 -> A, 26 -> Z, 27 -> AA"""
        letters = ""
        while idx > 0:
            idx, rem = divmod(idx - 1, 26)
            letters = chr(ord('A') + rem) + letters
        return letters

    def _add_symbol(self, symbol_id: str, prefix: str, display: str):
        """Lưu nhãn vào bảng tra cứu (cả dạng có và không có tiền tố)"""
        symbol_id = symbol_id.strip()
        full_id = symbol_id if symbol_id.startswith(prefix) else prefix + symbol_id
        if full_id in self.symbols:
            self.warn(f"Nhãn '{full_id}' bị trùng ({self.symbols[full_id]} và {display}). Tham chiếu sẽ trỏ tới mục sau cùng.")
        self.symbols[symbol_id] = display
        self.symbols[full_id] = display

    def _register_captioned(self, kind: str, idx: int, caption: list, catalog: list) -> dict:
        num = f"{self._prefix()}.{idx}"
        entry = {
            "num": num,
            "label": f"{kind} {num}",
            "caption": caption,
            "bookmark": f"bm_{'fig' if kind == 'Hình' else 'tbl'}_{num.replace('.', '_')}",
        }
        if any(e["bookmark"] == entry["bookmark"] for e in catalog):  # ví dụ hai phụ lục cùng ký hiệu
            entry["bookmark"] += f"_{len(catalog)}"
        catalog.append(entry)
        return entry

    def register_figure(self, caption: list, fig_id: Optional[str] = None) -> dict:
        """Đánh số hình ảnh theo chương / phụ lục: Hình <Chương/Phụ_lục>.<Thứ_tự>"""
        self.fig_idx += 1
        entry = self._register_captioned("Hình", self.fig_idx, caption, self.figures_catalog)
        if fig_id:
            self._add_symbol(fig_id, "fig:", entry["label"])
        return entry

    def register_table(self, caption: list, tbl_id: Optional[str] = None) -> dict:
        """Đánh số bảng biểu theo chương / phụ lục: Bảng <Chương/Phụ_lục>.<Thứ_tự>"""
        self.tbl_idx += 1
        entry = self._register_captioned("Bảng", self.tbl_idx, caption, self.tables_catalog)
        if tbl_id:
            self._add_symbol(tbl_id, "tbl:", entry["label"])
        return entry

    def register_equation(self, eq_id: Optional[str] = None) -> str:
        """Đánh số phương trình: (<Chương/Phụ_lục>.<Thứ_tự>)"""
        self.eq_idx += 1
        label = f"({self._prefix()}.{self.eq_idx})"
        if eq_id:
            self._add_symbol(eq_id, "eq:", label)
        return label

    def load_bibtex(self, bib_path: str):
        """Đọc và phân tích cú pháp tệp BibTeX (.bib)"""
        try:
            with open(bib_path, "r", encoding="utf-8-sig") as f:
                self.bib_entries.update(parse_bibtex(MarkdownDocParser.normalize_source(f.read()), self.warn))
        except (OSError, UnicodeDecodeError) as e:
            self.warn(f"Không đọc được tệp BibTeX {bib_path}: {e}")

    def scan_citations(self, children: list):
        """Pass 1: Quét các khóa trích dẫn trong token văn bản để đánh số thứ tự xuất hiện (Vancouver)"""
        for tok in children:
            if tok.type == "image":
                self.scan_citations(tok.children or [])
            if tok.type != "text":
                continue
            for k in re.findall(_BARE_KEY, tok.content):
                if k in self.bib_entries and k not in self.citation_map:
                    self.citation_counter += 1
                    self.citation_map[k] = self.citation_counter
                    self.cited_entries.append(self.bib_entries[k])

    def format_bibliography_entry(self, entry: dict) -> list[tuple[str, bool]]:
        """Định dạng mục tài liệu tham khảo theo quy chuẩn ĐATN, trả về các đoạn (chữ, in_nghiêng)"""
        for name, label in (("author", "tác giả"), ("year", "năm")):
            if not entry.get(name):
                self.warn(f"Tài liệu tham khảo '{entry['_key']}' thiếu {label} ({name}).")
        head = f"{entry.get('author') or 'Tác giả'} ({entry.get('year') or 'n.d.'}). "
        title = entry.get('title') or 'Tên tài liệu'
        e_type = entry['_type']

        def tail(*names: str) -> str:
            return "".join(f", {entry[n]}" for n in names if entry.get(n))

        if e_type == 'article':
            vol, num = entry.get('volume'), entry.get('number')
            vol_num = (f", {vol}({num})" if num else f", {vol}") if vol else ""
            parts = [(f"{head}{title}. ", False), (entry.get('journal', ''), True), (vol_num + tail('pages'), False)]
        elif e_type in ('inproceedings', 'conference', 'incollection'):
            parts = [(f"{head}{title}. ", False), (entry.get('booktitle', ''), True),
                     (tail('publisher', 'address', 'pages'), False)]
        elif e_type in ('phdthesis', 'mastersthesis', 'thesis'):
            parts = [(head, False), (title, True), (tail('school', 'institution', 'address'), False)]
        else:
            publisher = 'howpublished' if e_type != 'book' and entry.get('howpublished') else 'publisher'
            parts = [(head, False), (title, True), (tail(publisher, 'institution', 'address'), False)]

        link = entry.get('url') or (f"https://doi.org/{entry['doi']}" if entry.get('doi') else "")
        if link and link not in entry.get('howpublished', ''):
            parts.append((f". {link}", False))
        else:
            parts.append((".", False))
        return [(text, italic) for text, italic in parts if text]

    def resolve_citations(self, text: str) -> str:
        """Giải trích dẫn trong tiêu đề ngay ở Pass 1, trước khi tiêu đề bị viết hoa (khóa phân biệt hoa thường)"""
        return self.resolve_cross_references(text) if any(f"@{k}" in text for k in self.citation_map) else text

    def _lookup(self, ref_id: str) -> Optional[str]:
        for key in (ref_id, *(prefix + ref_id for prefix in _LABEL_PREFIXES), ref_id.lower()):
            if key in self.symbols:
                return self.symbols[key]
        if ref_id in self.citation_map:
            return f"[{self.citation_map[ref_id]}]"
        return None

    def _resolve_or_warn(self, ref_id: str) -> Optional[str]:
        display = self._lookup(ref_id)
        if display is None:
            where = "nhãn này trong tài liệu" if ref_id.startswith(_LABEL_PREFIXES) else "khóa này trong tệp BibTeX hay nhãn nào trong tài liệu"
            self.warn(f"Tham chiếu '@{ref_id}' không giải được: không tìm thấy {where}.")
        return display

    def resolve_cross_references(self, text: str) -> str:
        """
        Pass 2: Thay thế nhãn và khóa trích dẫn bằng số hiển thị. Chấp nhận các cách viết:
        [@fig:id], [Hình @fig:id], Hình @fig:id, [@key], [@k1; @k2, tr. 15], @key
        """
        if '@' not in text:
            return text

        def display_at(start: int, source: str, ref_id: str) -> Optional[str]:
            """Số hiển thị, bỏ bớt chữ 'Hình' / 'Bảng' nếu ngay phía trước đã có"""
            display = self._resolve_or_warn(ref_id)
            word = re.search(r'(\w+)\s+\Z', source[max(0, start - 20):start])
            if display and word and display.lower().startswith(word.group(1).lower() + " "):
                display = display.split(" ", 1)[1]
            return display

        def resolve_group(m) -> str:
            inner = m.group(1)
            if not re.search(_BARE_KEY, inner):
                return m.group(0)
            items = re.split(r'\s*;\s*|\s*,\s*(?=@)', inner.strip())
            parsed = [re.fullmatch(rf'@({_KEY})(?:\s*,\s*|\s+)?([^@]*)', item) for item in items]
            citations = [p and (p.group(1) in self.bib_entries or self._lookup(p.group(1)) is None) for p in parsed]
            if all(citations):  # nhóm trích dẫn: [@k1; @k2, tr. 15] -> [1],[2, tr. 15]
                numbers = [(self._resolve_or_warn(p.group(1)), p.group(2).strip()) for p in parsed]
                if any(number is None for number, _ in numbers) and len(numbers) == 1:
                    return m.group(0)
                return ",".join(f"[{item}]" if number is None else number[:-1] + (f", {locator}]" if locator else "]")
                                for (number, locator), item in zip(numbers, items))
            if all(parsed) and not any(p.group(2) for p in parsed):  # [@fig:a; @fig:b] -> Hình 1.1, Hình 1.2
                shown = [display_at(m.start(), text, p.group(1)) if i == 0 else self._resolve_or_warn(p.group(1))
                         for i, p in enumerate(parsed)]
                separator = ", "
            else:  # [Hình @fig:a và @fig:b]: giữ nguyên chữ, chỉ thay nhãn
                shown = [re.sub(_BARE_KEY, lambda k: display_at(k.start(), inner, k.group(1)) or k.group(0), inner)]
                separator = ""
                if any(self._lookup(k) is None for k in re.findall(_BARE_KEY, inner)):
                    return m.group(0)
            return m.group(0) if None in shown else separator.join(shown)

        def resolve_bare(m) -> str:
            ref_id = m.group(2)
            if ref_id.startswith(_LABEL_PREFIXES) and ':' in ref_id:
                return display_at(m.start(), text, ref_id) or m.group(0)
            return f"[{self.citation_map[ref_id]}]" if ref_id in self.citation_map else m.group(0)

        text = re.sub(rf'\[([^\[\]]*@[^\[\]]*)\]|{_BARE_KEY}',
                      lambda m: resolve_group(m) if m.group(1) is not None else resolve_bare(m), text)

        # Sắp xếp tăng dần các trích dẫn liền kề: [2],[1] -> [1],[2] (không khoảng trắng)
        def sort_adjacent_citations(m):
            nums = sorted({int(x) for x in re.findall(r'\[(\d+)\]', m.group(0))})
            return ",".join(f"[{n}]" for n in nums)

        return re.sub(r'\[\d+\](?:\s*,\s*\[\d+\])+', sort_adjacent_citations, text)
