"""
Bộ quản lý phân đoạn văn bản OOXML (Section Manager)
Thiết lập 3 Section chuyên biệt:
- Section 1: Trang bìa chính & phụ bìa (Không Header, Không Footer)
- Section 2: Lời cảm ơn, Mục lục, Danh mục hình/bảng (Đánh số trang từ 1 ở Header căn giữa)
- Section 3: Nội dung chính từ Chương 1 đến hết (Tiếp tục dãy số trang của Section 2)
"""
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from .config import (
    PAGE_WIDTH, PAGE_HEIGHT,
    MARGIN_TOP, MARGIN_BOTTOM, MARGIN_LEFT, MARGIN_RIGHT,
    FONT_FAMILY
)

# Các phần tử phải đứng SAU pgNumType / pgBorders trong <w:sectPr> theo schema OOXML
_AFTER_PG_NUM = ('w:cols', 'w:formProt', 'w:vAlign', 'w:noEndnote', 'w:titlePg', 'w:textDirection', 'w:bidi',
                 'w:rtlGutter', 'w:docGrid', 'w:printerSettings', 'w:sectPrChange')

def insert_page_borders(sectPr, borders):
    sectPr.insert_element_before(borders, 'w:lnNumType', 'w:pgNumType', *_AFTER_PG_NUM)

class SectionManager:
    @staticmethod
    def apply_page_margins(section):
        """Thiết lập kích thước khổ giấy A4 và lề chuẩn"""
        section.page_width = PAGE_WIDTH
        section.page_height = PAGE_HEIGHT
        section.top_margin = MARGIN_TOP
        section.bottom_margin = MARGIN_BOTTOM
        section.left_margin = MARGIN_LEFT
        section.right_margin = MARGIN_RIGHT

    @classmethod
    def setup_cover_section(cls, doc: Document):
        """Khởi tạo Section 1: Trang bìa (không header/footer)"""
        s1 = doc.sections[0]
        cls.apply_page_margins(s1)
        s1.header.is_linked_to_previous = False
        s1.footer.is_linked_to_previous = False
        return s1

    @staticmethod
    def _reset_borders(section):
        """Xóa khung viền và cấu hình số trang thừa kế từ Section trước"""
        sectPr = section._sectPr
        for child in list(sectPr):
            if child.tag in (qn('w:pgNumType'), qn('w:pgBorders')):
                sectPr.remove(child)
        borders = parse_xml(
            '<w:pgBorders %s><w:top w:val="none"/><w:left w:val="none"/>'
            '<w:bottom w:val="none"/><w:right w:val="none"/></w:pgBorders>' % nsdecls('w'))
        insert_page_borders(sectPr, borders)

    @staticmethod
    def _start_page_numbers(section):
        """Đánh số trang từ 1, đặt ở GIỮA, ĐỈNH TRANG (Header Center)"""
        section._sectPr.insert_element_before(
            parse_xml('<w:pgNumType %s w:start="1"/>' % nsdecls('w')), *_AFTER_PG_NUM)
        section.header.is_linked_to_previous = False
        p_hdr = section.header.paragraphs[0]
        p_hdr.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_hdr._p.append(parse_xml(
            '<w:fldSimple %s w:instr="PAGE"><w:r><w:rPr><w:rFonts w:ascii="%s" w:hAnsi="%s"/></w:rPr>'
            '<w:t>1</w:t></w:r></w:fldSimple>' % (nsdecls('w'), FONT_FAMILY, FONT_FAMILY)))

    @classmethod
    def add_front_matter_section(cls, doc: Document):
        """
        Tạo Section 2: Lời cảm ơn, Mục lục và danh mục
        - Bắt đầu đánh số trang từ 1 ở GIỮA, ĐỈNH TRANG (Header Center)
        """
        s2 = doc.add_section(WD_SECTION.NEW_PAGE)
        cls.apply_page_margins(s2)
        s2.footer.is_linked_to_previous = False
        cls._reset_borders(s2)
        cls._start_page_numbers(s2)
        return s2

    @classmethod
    def add_body_section(cls, doc: Document, continue_numbering: bool = True):
        """
        Tạo Section 3: Nội dung chính
        - Kế thừa và tiếp tục dãy số trang từ Section 2 đến hết tài liệu
        - Nếu tài liệu không có phần đầu (Section 2) thì bắt đầu đánh số tại đây
        """
        s3 = doc.add_section(WD_SECTION.NEW_PAGE)
        cls.apply_page_margins(s3)
        s3.footer.is_linked_to_previous = False
        cls._reset_borders(s3)
        if continue_numbering:
            s3.header.is_linked_to_previous = True
        else:
            cls._start_page_numbers(s3)
        return s3
