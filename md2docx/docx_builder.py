"""
Trình dựng tài liệu DOCX chuẩn hóa (DOCX Document Builder)
Triển khai toàn bộ quy chuẩn định dạng ĐATN:
- Quản lý Section 1 (Bìa/Phụ bìa), Section 2 (Front Matter), Section 3 (Body)
- Format chuẩn: Times New Roman, 13pt, 1.2 line spacing, thụt đầu dòng 1cm, căn đều (Justified)
- Đánh số và căn vị trí bảng (trên, hoặc dưới nếu chọn chu_thich_bang: duoi), hình ảnh (dưới), công thức toán
- Chèn Mục lục tự động, Danh mục Bảng, Danh mục Hình
"""
import copy
import os
import re
import unicodedata
from typing import NamedTuple, Optional

import math2docx
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.image.image import Image
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Emu, Inches, Length, Mm, Pt, RGBColor
from docx.text.paragraph import Paragraph as DocxParagraph

from . import blocks as B
from .config import (
    BODY_ALIGNMENT, BODY_FIRST_LINE_INDENT, BODY_FONT_SIZE, BODY_LINE_SPACING, BODY_SPACE_AFTER, BODY_SPACE_BEFORE,
    CAPTION_ALIGNMENT, CAPTION_FONT_SIZE,
    CODE_BG, CODE_FONT_FAMILY, CODE_FONT_SIZE, CODE_INLINE_FONT_SIZE, CODE_KEEP_TOGETHER_LINES,
    COLOR_BLACK, FIGURE_MAX_HEIGHT_CM, FIGURE_WIDTH_CM, FONT_FAMILY,
    H1_ALIGNMENT, H1_BOLD, H1_FONT_SIZE, H1_SPACE_AFTER, H1_SPACE_BEFORE,
    H2_ALIGNMENT, H2_BOLD, H2_FONT_SIZE, H2_SPACE_AFTER, H2_SPACE_BEFORE,
    H3_ALIGNMENT, H3_BOLD, H3_FONT_SIZE, H3_SPACE_AFTER, H3_SPACE_BEFORE,
    LINK_COLOR, LIST_BULLETS, LIST_HANGING, LIST_INDENT, LIST_NUMBER_FORMATS,
    TABLE_BORDER_COLOR, TABLE_HEADER_BG, TEXT_WIDTH_CM, TOC_DEPTH,
)
from .cover_generator import CoverGenerator
from .indexer import DocIndexer
from .parser import BLOCK_TAGS, FORMAT_TAGS, html_tag_name
from .section_manager import SectionManager

_HEADING_STYLES = {
    1: (H1_ALIGNMENT, H1_SPACE_BEFORE, H1_SPACE_AFTER, H1_FONT_SIZE, H1_BOLD),
    2: (H2_ALIGNMENT, H2_SPACE_BEFORE, H2_SPACE_AFTER, H2_FONT_SIZE, H2_BOLD),
    3: (H3_ALIGNMENT, H3_SPACE_BEFORE, H3_SPACE_AFTER, H3_FONT_SIZE, H3_BOLD),
}
_CELL_ALIGN = {"center": "center", "right": "right", "justify": "both"}
_LENGTH_UNITS = {"cm": Cm, "mm": Mm, "in": Inches, "pt": Pt, "px": lambda px: Inches(px / 96)}
_EXTERNAL_LINK = re.compile(r'(?:https?|ftp|mailto):', re.IGNORECASE)
_LEADING_RELATION = re.compile(
    r'(?:^|&)\s*(?:\{\}\s*)?(?==|<|>|\\(?:leq?|geq?|neq?|approx|equiv|sim|simeq|cong|propto|in|to|Rightarrow|Leftrightarrow|iff)(?![a-zA-Z]))')
_TOKEN_FORMATS = {"strong": "bold", "em": "italic", "s": "strike", "link": "link"}


class Format(NamedTuple):
    """Định dạng của một run"""
    size: Length = BODY_FONT_SIZE
    bold: bool = False
    italic: bool = False
    strike: bool = False
    underline: bool = False
    color: Optional[RGBColor] = None
    vert: Optional[str] = None
    font: str = FONT_FAMILY


class DocxReportBuilder:
    def __init__(self, metadata: dict, indexer: DocIndexer, base_dir: str = "."):
        self.metadata = metadata
        self.indexer = indexer
        self.warn = indexer.warn
        self.base_dir = base_dir
        self.toc_depth = metadata.get("toc_depth", TOC_DEPTH)
        self.caption_below_table = metadata.get("chu_thich_bang") == "duoi"
        self.doc = Document()

        # State tracking
        self.body_started = False
        self.front_matter_started = False
        self.section_is_empty = True  # chưa có tiêu đề cấp 1 nào trong Section hiện tại
        self.in_bibliography = False
        self._bookmark_id = 100
        self._rpr_cache: dict = {}
        self._list_templates: dict[bool, int] = {}

    # ------------------------------------------------------------------ Khởi tạo

    def initialize_document(self):
        """Khởi tạo tài liệu và tạo trang bìa, phụ bìa (bỏ phụ bìa bằng 'phu_bia: false')"""
        self._setup_styles()
        self._setup_properties()
        # Kích hoạt tự động cập nhật trường khi mở trên Microsoft Word
        self.doc.settings.element.insert_element_before(
            parse_xml('<w:updateFields %s w:val="true"/>' % nsdecls('w')),
            'w:hdrShapeDefaults', 'w:footnotePr', 'w:endnotePr', 'w:compat', 'w:docVars', 'w:rsids', 'm:mathPr')

        # Section 1: Trang bìa
        s1 = SectionManager.setup_cover_section(self.doc)
        CoverGenerator.apply_cover_border(s1)
        CoverGenerator.render_cover_page(self.doc, self.metadata, is_subcover=False)
        if self.metadata.get("phu_bia", True):
            self.doc.add_page_break()
            CoverGenerator.render_cover_page(self.doc, self.metadata, is_subcover=True)

    def _setup_styles(self):
        """Phông chữ mặc định, ngôn ngữ kiểm tra chính tả tiếng Việt và kiểu chữ của Mục lục"""
        styles = self.doc.styles
        normal = styles["Normal"]
        normal.font.size = BODY_FONT_SIZE
        normal.element.get_or_add_rPr().insert(0, parse_xml(self._fonts_xml(FONT_FAMILY)))
        lang = styles.element.find('.//' + qn('w:rPrDefault')).find('.//' + qn('w:lang'))
        lang.set(qn('w:val'), 'vi-VN')

        for level in range(1, max(3, self.toc_depth) + 1):
            toc = styles.add_style(f"toc {level}", WD_STYLE_TYPE.PARAGRAPH, builtin=True)
            toc.base_style = normal
            fmt = toc.paragraph_format
            fmt.left_indent = Cm(0.6 * (level - 1))
            fmt.space_before, fmt.space_after = Pt(0), Pt(3)
            fmt.line_spacing = BODY_LINE_SPACING
            fmt.tab_stops.add_tab_stop(Cm(TEXT_WIDTH_CM), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)

    def _setup_properties(self):
        """Thuộc tính tệp (File > Info) lấy từ metadata thay cho giá trị mẫu của python-docx"""
        props = self.doc.core_properties
        props.title = " ".join(self.metadata.get("de_tai", []))[:255]
        props.subject = str(self.metadata.get("loai", ""))[:255]
        students = [v for item in self.metadata.get("thong_tin", []) if "sinh viên" in item["nhan"].lower()
                    for v in item["gia_tri"]]
        props.author = "; ".join(re.split(r'\s+[-–—]\s+', s)[0] for s in students)[:255]
        props.comments = ""
        props.language = "vi-VN"

    # ------------------------------------------------------------------ Section

    def ensure_front_matter_section(self):
        """Chuyển sang Section 2: Lời cảm ơn, Mục lục, Danh mục"""
        if not self.front_matter_started and not self.body_started:
            SectionManager.add_front_matter_section(self.doc)
            self.front_matter_started = True
            self.section_is_empty = True

    def ensure_body_section(self):
        """Chuyển sang Section 3: Nội dung chính (Chương 1 trở đi)"""
        if not self.body_started:
            SectionManager.add_body_section(self.doc, continue_numbering=self.front_matter_started)
            self.body_started = True
            self.section_is_empty = True

    def ensure_content_section(self):
        """Nội dung không bao giờ được nằm trong Section bìa"""
        if not self.front_matter_started:
            self.ensure_body_section()

    # ------------------------------------------------------------------ Khối nội dung

    def render_blocks(self, blocks: list, indent: Length = Cm(0), list_depth: int = 0):
        """Dựng lần lượt các khối; indent > 0 khi nằm trong danh sách hoặc trích dẫn"""
        for block in blocks:
            if isinstance(block, B.Heading):
                self.render_heading(block.level, block.info)
                continue
            self.ensure_content_section()
            if self.in_bibliography and self._is_manual_reference(block):
                self.warn("Bỏ qua danh sách tài liệu tham khảo viết tay vì danh mục đã được sinh tự động từ BibTeX.")
                continue
            if isinstance(block, B.Paragraph):
                self.render_paragraph(block.children, indent)
            elif isinstance(block, B.ListBlock):
                self.render_list(block, indent, list_depth)
            elif isinstance(block, B.Quote):
                self.render_blocks(block.blocks, Cm(1) + indent, list_depth)
            elif isinstance(block, B.Code):
                self.render_code(block.text, indent)
            elif isinstance(block, B.Figure):
                self.render_figure(block)
            elif isinstance(block, B.Table):
                self.render_table(block)
            elif isinstance(block, B.Equation):
                self.render_equation(block.tex, block.label)
            elif isinstance(block, B.PageBreak):
                self.doc.add_page_break()
            else:
                raise TypeError(f"Khối chưa được hỗ trợ: {type(block).__name__}")

    @staticmethod
    def _is_manual_reference(block) -> bool:
        if isinstance(block, B.ListBlock):
            return True
        first = block.children[0] if isinstance(block, B.Paragraph) else None
        return first is not None and first.type == "text" and re.match(r'\d+\.\s|\[\d+\]', first.content) is not None

    def render_heading(self, level: int, info: dict):
        """Render tiêu đề chuẩn theo level và outlineLvl"""
        if level == 1:
            # Quản lý chuyển đổi Section dựa 100% trên thuộc tính
            if info.get("is_front_matter"):
                self.ensure_front_matter_section()
            else:
                self.ensure_body_section()
            self.in_bibliography = False
        elif info.get("in_front_matter"):
            self.ensure_content_section()
        else:
            self.ensure_body_section()

        p = self.doc.add_paragraph()
        fmt = p.paragraph_format
        align, before, after, size, bold = _HEADING_STYLES.get(level, (*_HEADING_STYLES[3][:3], BODY_FONT_SIZE, True))
        p.alignment = align
        fmt.space_before, fmt.space_after = before, after
        fmt.keep_with_next = True
        if level == 1:
            if not self.section_is_empty:
                fmt.page_break_before = True
            self.section_is_empty = False
        outline_level = info.get("outline_level")
        if outline_level is not None and outline_level < max(3, self.toc_depth):
            p._p.get_or_add_pPr().insert_element_before(
                parse_xml('<w:outlineLvl %s w:val="%d"/>' % (nsdecls('w'), outline_level)),
                'w:divId', 'w:cnfStyle', 'w:rPr', 'w:sectPr', 'w:pPrChange')
        self._add_run(p._p, info.get("display", ""), Format(size, bold, italic=level > 3, color=COLOR_BLACK))

        # Tự động sinh danh mục hình / bảng / mục lục dựa 100% trên cờ thuộc tính
        if level == 1:
            if info.get("is_toc"):
                self.render_toc()
            elif info.get("is_lof"):
                self.render_catalog(self.indexer.figures_catalog)
            elif info.get("is_lot"):
                self.render_catalog(self.indexer.tables_catalog)
            elif info.get("is_references") and self.indexer.cited_entries:
                self.render_bibliography()
        return p

    def _body_paragraph(self, indent: Length = Cm(0)) -> DocxParagraph:
        """Đoạn văn chuẩn: căn đều, dãn dòng 1.2, thụt đầu dòng 1cm (trừ khi nằm trong danh sách / trích dẫn)"""
        p = self.doc.add_paragraph()
        p.alignment = BODY_ALIGNMENT
        fmt = p.paragraph_format
        fmt.line_spacing = BODY_LINE_SPACING
        fmt.space_before, fmt.space_after = BODY_SPACE_BEFORE, BODY_SPACE_AFTER
        if indent:
            fmt.left_indent = indent
        else:
            fmt.first_line_indent = BODY_FIRST_LINE_INDENT
        return p

    def render_paragraph(self, children: list, indent: Length = Cm(0)):
        self._render_inline(self._body_paragraph(indent), children, Format())

    def render_bibliography(self):
        """Kết xuất danh mục tài liệu tham khảo theo thứ tự trích dẫn"""
        self.in_bibliography = True
        for number, entry in enumerate(self.indexer.cited_entries, start=1):
            p = self._body_paragraph()
            self._add_run(p._p, f"[{number}] ", Format())
            for text, italic in self.indexer.format_bibliography_entry(entry):
                self._add_run(p._p, text, Format(italic=italic))

    def render_code(self, code: str, indent: Length = Cm(0)):
        """Khối mã nguồn: phông đơn cách, giữ nguyên thụt dòng, nền xám nhạt có viền"""
        if not code.strip():
            return
        p = self.doc.add_paragraph()
        pPr = p._p.get_or_add_pPr()
        edges = "".join(f'<w:{side} w:val="single" w:sz="4" w:space="4" w:color="{TABLE_BORDER_COLOR}"/>'
                        for side in ("top", "left", "bottom", "right"))
        pPr.append(parse_xml(f'<w:pBdr {nsdecls("w")}>{edges}</w:pBdr>'))
        pPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{CODE_BG}"/>'))
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        fmt = p.paragraph_format
        fmt.left_indent, fmt.right_indent = Cm(0.2) + indent, Cm(0.2)
        fmt.space_before, fmt.space_after = Pt(6), Pt(8)
        fmt.line_spacing = 1.0
        if code.count("\n") < CODE_KEEP_TOGETHER_LINES:
            fmt.keep_together = True
        self._add_run(p._p, code.expandtabs(4), Format(CODE_FONT_SIZE, font=CODE_FONT_FAMILY))

    # ------------------------------------------------------------------ Danh sách

    def render_list(self, block: B.ListBlock, indent: Length, depth: int):
        """Danh sách dùng numbering thật của Word; mỗi danh sách có số bắt đầu riêng"""
        level = min(depth, 8)
        num_id = self._new_list(block.ordered, level, block.start)
        text_indent = LIST_INDENT + LIST_HANGING * (level + 1) + indent
        for item in block.items:
            rest = item
            p = self._body_paragraph(text_indent)
            p.paragraph_format.first_line_indent = -LIST_HANGING
            p._p.get_or_add_pPr()._insert_numPr(parse_xml(
                '<w:numPr %s><w:ilvl w:val="%d"/><w:numId w:val="%d"/></w:numPr>' % (nsdecls('w'), level, num_id)))
            if item and isinstance(item[0], B.Paragraph):
                self._render_inline(p, item[0].children, Format())
                rest = item[1:]
            for child in rest:
                if isinstance(child, B.ListBlock):
                    self.render_list(child, indent, depth + 1)
                else:
                    self.render_blocks([child], text_indent, depth + 1)

    def _new_list(self, ordered: bool, level: int, start: int) -> int:
        numbering = self.doc.part.numbering_part.element
        if ordered not in self._list_templates:
            self._list_templates[ordered] = self._add_list_template(numbering, ordered)
        num = numbering.add_num(self._list_templates[ordered])
        if ordered:
            num.add_lvlOverride(level).add_startOverride(start)
        return num.numId

    @staticmethod
    def _add_list_template(numbering, ordered: bool) -> int:
        existing = numbering.findall(qn('w:abstractNum'))
        abstract_id = max((int(a.get(qn('w:abstractNumId'))) for a in existing), default=-1) + 1
        levels = []
        for i in range(9):
            if ordered:
                num_fmt, text = LIST_NUMBER_FORMATS[i % len(LIST_NUMBER_FORMATS)], f"%{i + 1}."
            else:
                num_fmt, text = "bullet", LIST_BULLETS[i % len(LIST_BULLETS)]
            left = LIST_INDENT + LIST_HANGING * (i + 1)
            levels.append(
                f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="{num_fmt}"/><w:lvlText w:val="{text}"/>'
                f'<w:lvlJc w:val="left"/><w:pPr><w:ind w:left="{Emu(left).twips}" w:hanging="{LIST_HANGING.twips}"/></w:pPr>'
                f'<w:rPr><w:rFonts w:ascii="{FONT_FAMILY}" w:hAnsi="{FONT_FAMILY}" w:cs="{FONT_FAMILY}"/></w:rPr></w:lvl>')
        abstract = parse_xml(f'<w:abstractNum {nsdecls("w")} w:abstractNumId="{abstract_id}">'
                             f'<w:multiLevelType w:val="multilevel"/>{"".join(levels)}</w:abstractNum>')
        # Schema yêu cầu mọi abstractNum đứng trước các phần tử num
        numbering.insert(len(existing), abstract)
        return abstract_id

    # ------------------------------------------------------------------ Hình ảnh

    def render_figure(self, figure: B.Figure):
        """
        Render ảnh và Caption:
        - Ảnh căn giữa, rộng 14.5cm hoặc theo {width=...}, không cao quá một trang
        - Caption nằm PHÍA DƯỚI ảnh: 'Hình X.Y. <Tên hình>'
        """
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        fmt = p.paragraph_format
        fmt.space_before, fmt.space_after = Pt(8), Pt(4)
        fmt.keep_with_next = True
        self._add_picture(p, figure.src, self._figure_width(figure))
        self._render_caption(figure.entry, space_before=Pt(2), space_after=Pt(10))

    def _figure_width(self, figure: B.Figure) -> Length:
        if not figure.width:
            return Cm(FIGURE_WIDTH_CM)
        m = re.fullmatch(r'(\d+(?:\.\d+)?)(%|cm|mm|in|pt|px)', figure.width)
        if not m or not float(m.group(1)):
            self.warn(f"Độ rộng ảnh '{figure.width}' ({figure.src}) không hợp lệ, hãy dùng dạng width=10cm hoặc width=60%.")
            return Cm(FIGURE_WIDTH_CM)
        value, unit = float(m.group(1)), m.group(2)
        width = Cm(TEXT_WIDTH_CM * value / 100) if unit == "%" else _LENGTH_UNITS[unit](value)
        return min(width, Cm(TEXT_WIDTH_CM))

    def _add_picture(self, paragraph: DocxParagraph, src: str, width: Length):
        """Chèn ảnh; nếu không dùng được thì in dòng báo đỏ tại chỗ và cảnh báo, không làm hỏng cả lần biên dịch"""
        path = self._find_image(src)
        if path is None:
            reason, message = "KHÔNG TÌM THẤY ẢNH", f"Không tìm thấy ảnh '{src}'."
        else:
            try:
                image = Image.from_file(path)
                height = int(width * image.px_height / image.px_width)
                if height > Cm(FIGURE_MAX_HEIGHT_CM):
                    width, height = int(width * Cm(FIGURE_MAX_HEIGHT_CM) / height), Cm(FIGURE_MAX_HEIGHT_CM)
                paragraph.add_run().add_picture(path, width=Emu(width), height=Emu(height))
                return
            except Exception as e:  # python-docx ném nhiều loại lỗi khác nhau tùy định dạng ảnh hỏng
                reason = "KHÔNG ĐỌC ĐƯỢC ẢNH"
                message = f"Không đọc được ảnh '{src}' ({type(e).__name__}). Word chỉ nhận PNG, JPG, GIF, BMP, TIFF; hãy chuyển đổi ảnh."
        self.warn(message)
        self._add_run(paragraph._p, f"[{reason}: {src}]", Format(bold=True, color=RGBColor(255, 0, 0)))

    def _find_image(self, src: str) -> Optional[str]:
        if not src or re.match(r'https?:', src):
            return None
        name = os.path.basename(src)
        candidates = [
            os.path.join(self.base_dir, src),  # giữ nguyên src nếu là đường dẫn tuyệt đối
            os.path.join(self.base_dir, "assets", name),
            os.path.join(self.base_dir, "..", src),
            os.path.join(self.base_dir, "..", "assets", name),
        ]
        # Tên tệp chép từ macOS thường ở dạng Unicode tổ hợp (NFD), khác từng byte với tên gõ trong Markdown
        spellings = (unicodedata.normalize(form, c) for c in candidates for form in ("NFC", "NFD"))
        return next((c for c in spellings if os.path.isfile(c)), None)

    def _render_caption(self, entry: Optional[dict], space_before: Length, space_after: Length, keep_with_next: bool = False):
        """Chú thích hình / bảng: nhãn số in đậm, tên in nghiêng, bọc trong bookmark để danh mục tham chiếu số trang"""
        if not entry:
            return
        p = self.doc.add_paragraph()
        p.alignment = CAPTION_ALIGNMENT
        fmt = p.paragraph_format
        fmt.space_before, fmt.space_after = space_before, space_after
        if keep_with_next:
            fmt.keep_with_next = True

        self._bookmark_id += 1
        p._p.append(parse_xml('<w:bookmarkStart %s w:id="%d" w:name="%s"/>' % (nsdecls('w'), self._bookmark_id, entry["bookmark"])))
        has_text = bool(entry["caption"])
        self._add_run(p._p, entry["label"] + (". " if has_text else ""), Format(CAPTION_FONT_SIZE, bold=True))
        self._render_inline(p, entry["caption"], Format(CAPTION_FONT_SIZE, italic=True))
        p._p.append(parse_xml('<w:bookmarkEnd %s w:id="%d"/>' % (nsdecls('w'), self._bookmark_id)))

    # ------------------------------------------------------------------ Bảng

    def render_table(self, table: B.Table):
        """
        Render bảng (Markdown và HTML dùng chung), hỗ trợ colspan / rowspan:
        - Caption nằm PHÍA TRÊN bảng: 'Bảng X.Y. <Tên bảng>', hoặc phía dưới nếu chọn 'chu_thich_bang: duoi'
        - Header có nền màu nhạt, viền xám, lặp lại khi bảng sang trang
        XML được tạo trực tiếp vì table.cell() / merge() của python-docx tính lại toàn bộ lưới ở mỗi lần gọi (O(n²)).
        """
        caption_below = self.caption_below_table and bool(table.entry)
        if not caption_below:
            self._render_caption(table.entry, space_before=Pt(8), space_after=Pt(3), keep_with_next=True)

        origins, num_cols = self._layout_grid(table.rows)
        width = Cm(TEXT_WIDTH_CM).twips // num_cols
        border = "".join(f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="{TABLE_BORDER_COLOR}"/>'
                         for side in ("top", "left", "bottom", "right", "insideH", "insideV"))
        tbl = parse_xml(
            f'<w:tbl {nsdecls("w")}><w:tblPr><w:tblW w:type="auto" w:w="0"/><w:jc w:val="center"/>'
            f'<w:tblBorders>{border}</w:tblBorders><w:tblLayout w:type="autofit"/>'
            f'<w:tblLook w:firstColumn="1" w:firstRow="1" w:lastColumn="0" w:lastRow="0" w:noHBand="0" w:noVBand="1" w:val="04A0"/>'
            f'</w:tblPr><w:tblGrid>{f"""<w:gridCol w:w="{width}"/>""" * num_cols}</w:tblGrid></w:tbl>')

        in_header = True
        for r, row in enumerate(table.rows):
            in_header = in_header and bool(row) and all(cell.is_header for cell in row)
            tr = OxmlElement('w:tr')
            trPr = OxmlElement('w:trPr')
            trPr.append(OxmlElement('w:cantSplit'))  # Tránh ngắt giữa hàng khi sang trang
            if in_header:
                trPr.append(OxmlElement('w:tblHeader'))
            tr.append(trPr)
            c = 0
            while c < num_cols:
                r0, c0, cell, rowspan, colspan = origins.get((r, c)) or (r, c, None, 1, 1)
                tr.append(self._table_cell(cell, width, rowspan, colspan, is_continuation=r != r0, num_cols=num_cols))
                c += colspan
            tbl.append(tr)
        if caption_below:  # hàng cuối dính với chú thích để không bị tách sang hai trang
            for pPr in tbl[-1].iter(qn('w:pPr')):
                pPr.insert(0, OxmlElement('w:keepNext'))
        self.doc.element.body._insert_tbl(tbl)
        if caption_below:
            self._render_caption(table.entry, space_before=Pt(4), space_after=Pt(10))
            return

        # Khoảng cách sau bảng
        self.doc.add_paragraph().paragraph_format.space_after = Pt(6)

    @staticmethod
    def _layout_grid(rows: list[list[B.Cell]]) -> tuple[dict, int]:
        """Xếp ô vào lưới. Trả về {(hàng, cột): (hàng gốc, cột gốc, ô, rowspan, colspan)} và số cột"""
        grid: dict = {}
        for r, row in enumerate(rows):
            c = 0
            for cell in row:
                while (r, c) in grid:
                    c += 1
                rowspan = min(cell.rowspan, len(rows) - r)
                colspan = 1
                while colspan < cell.colspan and (r, c + colspan) not in grid:
                    colspan += 1
                for dr in range(rowspan):
                    for dc in range(colspan):
                        grid[(r + dr, c + dc)] = (r, c, cell, rowspan, colspan)
                c += colspan
        return grid, max(c for _, c in grid) + 1

    def _table_cell(self, cell: Optional[B.Cell], width: int, rowspan: int, colspan: int, is_continuation: bool, num_cols: int):
        is_header = cell is not None and cell.is_header
        props = [f'<w:tcW w:type="dxa" w:w="{width * colspan}"/>']
        if colspan > 1:
            props.append(f'<w:gridSpan w:val="{colspan}"/>')
        if rowspan > 1:
            props.append('<w:vMerge/>' if is_continuation else '<w:vMerge w:val="restart"/>')
        if is_header:
            props.append(f'<w:shd w:val="clear" w:color="auto" w:fill="{TABLE_HEADER_BG}"/>')
        props.append('<w:vAlign w:val="center"/>')
        align = "center" if is_header else _CELL_ALIGN.get(cell.align if cell else None, "left")
        tc = parse_xml(f'<w:tc {nsdecls("w")}><w:tcPr>{"".join(props)}</w:tcPr><w:p><w:pPr>'
                       f'<w:spacing w:before="60" w:after="60" w:line="276" w:lineRule="auto"/><w:jc w:val="{align}"/>'
                       f'</w:pPr></w:p></w:tc>')
        if cell is not None and not is_continuation:
            p = DocxParagraph(tc[-1], self.doc._body)
            base = Format(Pt(12), bold=True) if is_header else Format()
            self._render_inline(p, cell.children, base, image_width=Cm(TEXT_WIDTH_CM * colspan / num_cols - 0.5))
        return tc

    # ------------------------------------------------------------------ Công thức

    def render_equation(self, tex: str, label: str):
        """
        Render phương trình căn giữa kèm nhãn số (Chương.STT) ở lề phải.
        Sử dụng Tab Stops (không dùng bảng): Center Tab tại 8cm, Right Tab tại 16cm
        """
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        fmt = p.paragraph_format
        fmt.space_before, fmt.space_after = Pt(6), Pt(6)
        fmt.tab_stops.add_tab_stop(Cm(TEXT_WIDTH_CM / 2), WD_TAB_ALIGNMENT.CENTER)
        fmt.tab_stops.add_tab_stop(Cm(TEXT_WIDTH_CM), WD_TAB_ALIGNMENT.RIGHT)
        self._add_run(p._p, "\t", Format())
        self._add_math(p, tex, Format())
        self._add_run(p._p, f"\t{label}", Format(Pt(12), bold=True))

    def _add_math(self, paragraph: DocxParagraph, tex: str, fmt: Format):
        """Chuyển LaTeX sang công thức Word (OMML); nếu không được thì giữ nguyên mã LaTeX và cảnh báo"""
        # align* cho kết quả tương đương mà không tự chèn thêm số (1), (2) ở cuối dòng
        source = re.sub(r'\\(begin|end)\{(?:align|aligned|gather|gathered|multline|eqnarray|split)\*?\}', r'\\\1{align*}', tex)
        source = re.sub(r'\\(?:begin|end)\{equation\*?\}|\\(?:nonumber|notag)\b', '', source).strip()
        # LibreOffice hiện '¿' khi một ô bắt đầu bằng dấu quan hệ; ký tự rộng 0 làm toán hạng trái giúp hiện đúng
        source = _LEADING_RELATION.sub('\\g<0>\\\\text{\u200b}', source)
        try:
            math2docx.add_math(paragraph, source)
        except Exception as e:  # thư viện ném nhiều loại lỗi khác nhau khi gặp LaTeX sai cú pháp
            self.warn(f"Không chuyển được công thức '{' '.join(tex.split())[:80]}' ({type(e).__name__}), giữ nguyên mã LaTeX.")
            self._add_run(paragraph._p, tex, fmt._replace(font="Cambria Math", italic=True))
            return
        unknown = re.search(r'\\[a-zA-Z]+', "".join(paragraph._p[-1].itertext()))
        if unknown:
            self.warn(f"Lệnh LaTeX '{unknown.group()}' trong công thức '{' '.join(tex.split())[:80]}' không được hỗ trợ và bị in nguyên văn.")

    # ------------------------------------------------------------------ Mục lục & Danh mục

    def render_toc(self):
        """
        Nhúng trường TOC chuẩn OpenXML. Dòng nhắc bên trong trường giúp người dùng biết cách cập nhật,
        đồng thời để LibreOffice nhận ra đây là một Mục lục thực sự.
        """
        p = self.doc.add_paragraph()
        self._add_field(p, rf'TOC \o "1-{self.toc_depth}" \h \z \u',
                        "Mục lục chưa được cập nhật. Nhấn chuột phải vào dòng này và chọn Update Field (hoặc nhấn F9).", Format())

    def render_catalog(self, catalog: list):
        """Tự động sinh danh mục hình / bảng dạng dòng mục lục (Dot leader + PAGEREF)"""
        for entry in catalog:
            p = self.doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            fmt = p.paragraph_format
            fmt.space_before, fmt.space_after = Pt(3), Pt(3)
            fmt.line_spacing = BODY_LINE_SPACING
            # Tab stop tại lề phải (16cm = lề phải khổ A4 lề 3-2cm)
            fmt.tab_stops.add_tab_stop(Cm(TEXT_WIDTH_CM), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
            self._add_run(p._p, entry["label"] + ". ", Format(bold=True, color=COLOR_BLACK))
            self._render_inline(p, entry["caption"], Format(color=COLOR_BLACK))
            self._add_run(p._p, "\t", Format())
            self._add_field(p, f'PAGEREF {entry["bookmark"]} \\h', "--", Format())

    def _add_field(self, paragraph: DocxParagraph, instruction: str, placeholder: str, fmt: Format):
        """Trường động của Word, mỗi phần nằm trong một run riêng"""
        def run(inner: str):
            paragraph._p.append(parse_xml(f'<w:r {nsdecls("w")}>{inner}</w:r>'))

        run('<w:fldChar w:fldCharType="begin"/>')
        run(f'<w:instrText xml:space="preserve"> {instruction} </w:instrText>')
        run('<w:fldChar w:fldCharType="separate"/>')
        self._add_run(paragraph._p, placeholder, fmt)
        run('<w:fldChar w:fldCharType="end"/>')

    # ------------------------------------------------------------------ Nội dung nội dòng

    @staticmethod
    def _fonts_xml(font: str) -> str:
        return f'<w:rFonts {nsdecls("w")} w:ascii="{font}" w:hAnsi="{font}" w:eastAsia="{font}" w:cs="{font}"/>'

    def _add_run(self, parent, text: str, fmt: Format):
        """Thêm một run vào parent (w:p hoặc w:hyperlink); '\\n' và '\\t' thành ngắt dòng và tab của Word"""
        if not text:
            return
        if fmt not in self._rpr_cache:
            props = [self._fonts_xml(fmt.font)]
            props += [f'<w:{tag}/>' for tag, on in (("b", fmt.bold), ("i", fmt.italic), ("strike", fmt.strike)) if on]
            if fmt.font != FONT_FAMILY:
                props.append('<w:noProof/>')
            if fmt.color is not None:
                props.append(f'<w:color w:val="{fmt.color}"/>')
            half_points = int(fmt.size.pt * 2)
            props.append(f'<w:sz w:val="{half_points}"/><w:szCs w:val="{half_points}"/>')
            if fmt.underline:
                props.append('<w:u w:val="single"/>')
            if fmt.vert:
                props.append(f'<w:vertAlign w:val="{fmt.vert}"/>')
            self._rpr_cache[fmt] = parse_xml(f'<w:rPr {nsdecls("w")}>{"".join(props)}</w:rPr>')
        run = OxmlElement('w:r')
        run.append(copy.deepcopy(self._rpr_cache[fmt]))
        if "\n" in text or "\t" in text:
            run.text = text
        else:  # đường tắt: setter .text của python-docx chậm vì luôn quét lại run bằng XPath
            t = OxmlElement('w:t')
            t.text = text
            if text != text.strip():
                t.set(qn('xml:space'), 'preserve')
            run.append(t)
        parent.append(run)

    def _render_inline(self, paragraph: DocxParagraph, children: list, base: Format, image_width: Length = Cm(FIGURE_WIDTH_CM)):
        """Dựng các token nội dòng của markdown-it thành run, công thức, liên kết và ảnh nhỏ"""
        active = dict.fromkeys(("bold", "italic", "strike", "underline", "sub", "sup", "code", "link"), 0)
        parent = paragraph._p
        has_content = False

        def current() -> Format:
            fmt = base._replace(
                bold=base.bold or active["bold"] > 0,
                italic=base.italic != (active["italic"] > 0),  # nhấn mạnh trong chữ nghiêng thì in đứng
                strike=active["strike"] > 0,
                underline=active["underline"] > 0,
                vert="subscript" if active["sub"] > 0 else "superscript" if active["sup"] > 0 else None,
            )
            if active["code"] > 0:
                fmt = fmt._replace(font=CODE_FONT_FAMILY, size=min(CODE_INLINE_FONT_SIZE, base.size))
            if active["link"] > 0:
                fmt = fmt._replace(color=LINK_COLOR, underline=True)
            return fmt

        for tok in children:
            kind = tok.type
            if kind == "text":
                self._add_run(parent, self.indexer.resolve_cross_references(tok.content), current())
            elif kind == "code_inline":
                active["code"] += 1
                self._add_run(parent, tok.content, current())
                active["code"] -= 1
            elif kind in ("math_inline", "math_display"):
                self._add_math(paragraph, tok.content, current())
            elif kind == "hardbreak":
                self._add_run(parent, "\n", current())
            elif kind == "image":
                self._add_picture(paragraph, B.image_src(tok), image_width)
            elif kind == "html_inline":
                self._render_html_tag(parent, tok.content, active, current, has_content)
            elif kind.endswith(("_open", "_close")) and kind.rsplit("_", 1)[0] in _TOKEN_FORMATS:
                name, edge = kind.rsplit("_", 1)
                active[_TOKEN_FORMATS[name]] += 1 if edge == "open" else -1
                if kind == "link_open" and _EXTERNAL_LINK.match(str(tok.attrs.get("href", ""))):
                    parent = OxmlElement('w:hyperlink')
                    parent.set(qn('r:id'), self.doc.part.relate_to(str(tok.attrs["href"]), RT.HYPERLINK, is_external=True))
                    paragraph._p.append(parent)
                elif kind == "link_close":
                    parent = paragraph._p
            else:
                self._add_run(parent, tok.content, current())
            has_content = True

    def _render_html_tag(self, parent, html: str, active: dict, current, has_content: bool):
        name = html_tag_name(html)
        is_closing = html.startswith("</")
        if name == "br":
            self._add_run(parent, "\n", current())
        elif name in FORMAT_TAGS:
            key = FORMAT_TAGS[name]
            active[key] = max(0, active[key] + (-1 if is_closing else 1))
        elif name in BLOCK_TAGS:
            if not is_closing:
                self._add_run(parent, ("\n" if has_content else "") + ("- " if name == "li" else ""), current())
        elif not name:  # không phải thẻ HTML, ví dụ List<String>
            self._add_run(parent, html, current())

    def save(self, output_path: str):
        """Lưu tài liệu DOCX kết quả"""
        out_dir = os.path.dirname(output_path)
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        self.doc.save(output_path)
