"""
Cây khối tài liệu (Document Blocks)
Chuyển dãy token phẳng của markdown-it thành danh sách khối có kiểu rõ ràng.
Mọi loại token đều phải có đích đến: không khối nào được phép biến mất âm thầm.
"""
import html
import re
from dataclasses import dataclass, field
from typing import Any, Iterator, Optional
from urllib.parse import unquote

from bs4 import BeautifulSoup

from .parser import TABLE_LABEL, MarkdownDocParser, merge_text, split_html_tables


@dataclass
class Heading:
    level: int
    raw: str
    info: dict = field(default_factory=dict)


@dataclass
class Paragraph:
    children: list


@dataclass
class Figure:
    src: str
    caption: list
    fig_id: Optional[str] = None
    width: Optional[str] = None
    entry: Any = None  # mục trong danh mục hình, gán ở Pass 1


@dataclass
class Equation:
    tex: str
    eq_id: Optional[str] = None
    label: str = ""


@dataclass
class Cell:
    children: list
    is_header: bool = False
    align: Optional[str] = None
    rowspan: int = 1
    colspan: int = 1


@dataclass
class Table:
    rows: list[list[Cell]]
    caption: list = field(default_factory=list)
    tbl_id: Optional[str] = None
    entry: Any = None  # mục trong danh mục bảng, gán ở Pass 1


@dataclass
class Code:
    text: str


@dataclass
class ListBlock:
    ordered: bool
    start: int
    items: list[list]


@dataclass
class Quote:
    blocks: list


@dataclass
class PageBreak:
    pass


_ATTRS = re.compile(r'\s*\{([^{}\n]*)\}')
# Không chứa '>' nên không bao giờ vắt qua một thẻ HTML thật
_HTML_MATH = re.compile(r'\$[^$>\n]+\$')
_HTML_CODE = re.compile(r'`(?:(?!</?(?:t[dhr]|table)\b)[^`\n])+`', re.IGNORECASE)
_PAGE_BREAK_HTML = re.compile(r'page-break-(?:before|after)|break-(?:before|after):\s*page', re.IGNORECASE)
_PAGE_BREAK_TEXT = re.compile(r'\\(?:newpage|pagebreak|clearpage)')


def _split_paragraph(children: list) -> list:
    """Tách ảnh và công thức $$ nằm lẫn trong đoạn văn thành các khối riêng, giữ phần chữ xung quanh"""
    blocks, text = [], []
    children = list(children)

    def flush():
        while text and _is_blank(text[0]):
            text.pop(0)
        while text and _is_blank(text[-1]):
            text.pop()
        if text:
            blocks.append(Paragraph(list(text)))
        text.clear()

    for i, tok in enumerate(children):
        if tok.type == "image":
            flush()
            fig = Figure(src=image_src(tok), caption=merge_text(tok.children or []),
                         width=(tok.meta or {}).get("width") or None)
            following = children[i + 1] if i + 1 < len(children) else None
            m = _ATTRS.match(following.content) if following is not None and following.type == "text" else None
            if m:
                children[i + 1] = following.copy(content=following.content[m.end():])
                for attr in m.group(1).split():
                    if attr.startswith("#"):
                        fig.fig_id = attr[1:]
                    elif attr.startswith("width="):
                        fig.width = attr[6:].strip("\"'")
            blocks.append(fig)
        elif tok.type == "math_display":
            flush()
            blocks.append(Equation(tok.content, tok.meta.get("id")))
        else:
            text.append(tok)
    flush()
    return blocks


def image_src(tok) -> str:
    """Đường dẫn ảnh như người dùng viết (markdown-it đã mã hóa %20, %5C...)"""
    return unquote(str(tok.attrs.get("src", ""))).replace("\\", "/")


def _is_blank(tok) -> bool:
    return tok.type == "hardbreak" or (tok.type == "text" and not tok.content.strip())


class BlockBuilder:
    def __init__(self, parser: MarkdownDocParser):
        self.parser = parser
        self.warn = parser.warn

    def build(self, tokens: list) -> list:
        blocks, _ = self._collect(tokens, 0, None)
        return self._attach_captions(blocks)

    def _collect(self, tokens: list, i: int, closing: Optional[str]) -> tuple[list, int]:
        """Gom các khối cho tới token đóng `closing`; trả về vị trí ngay sau token đó"""
        blocks: list = []
        while i < len(tokens):
            t = tokens[i]
            if t.type == closing:
                return blocks, i + 1
            if t.type == "heading_open":
                blocks.append(Heading(int(t.tag[1]), tokens[i + 1].content))
                i += 3
            elif t.type == "paragraph_open":
                inline = tokens[i + 1]
                if _PAGE_BREAK_TEXT.fullmatch(inline.content.strip()):
                    blocks.append(PageBreak())
                else:
                    blocks += _split_paragraph(merge_text(inline.children or []))
                i += 3
            elif t.type in ("fence", "code_block"):
                blocks.append(Code(t.content.rstrip("\n")))
                i += 1
            elif t.type == "math_block":
                blocks.append(Equation(t.content, t.meta["id"]))
                i += 1
            elif t.type == "table_caption":
                blocks.append(_Caption(self.parser.parse_inline(t.content), t.meta["id"], t.content))
                i += 1
            elif t.type == "table_open":
                table, i = self._markdown_table(tokens, i + 1)
                blocks.append(table)
            elif t.type == "html_block":
                blocks += self._html_blocks(t.content)
                i += 1
            elif t.type == "blockquote_open":
                inner, i = self._collect(tokens, i + 1, "blockquote_close")
                blocks.append(Quote(self._attach_captions(inner)))
            elif t.type in ("bullet_list_open", "ordered_list_open"):
                ordered = t.type == "ordered_list_open"
                block = ListBlock(ordered, int(t.attrs.get("start", 1)), [])
                i += 1
                while tokens[i].type == "list_item_open":
                    item, i = self._collect(tokens, i + 1, "list_item_close")
                    block.items.append(self._attach_captions(item))
                i += 1
                blocks.append(block)
            elif t.type == "hr":  # đường kẻ ngang chỉ để phân tách mã nguồn, không in ra
                i += 1
            else:
                self.warn(f"Chưa hỗ trợ cú pháp '{t.type}', nội dung được giữ dạng chữ thường.")
                if t.content:
                    blocks.append(Paragraph(self.parser.parse_inline(t.content)))
                i += 1
        return blocks, i

    @staticmethod
    def _markdown_table(tokens: list, i: int) -> tuple[Table, int]:
        rows: list[list[Cell]] = []
        while tokens[i].type != "table_close":
            t = tokens[i]
            if t.type == "tr_open":
                rows.append([])
            elif t.type in ("th_open", "td_open"):
                align = re.search(r'text-align:\s*(\w+)', str(t.attrs.get("style", "")))
                rows[-1].append(Cell(merge_text(tokens[i + 1].children or []), t.type == "th_open", align and align.group(1)))
            i += 1
        return Table(rows), i + 1

    def _html_blocks(self, source: str) -> list:
        """Bảng HTML thành Table; phần chữ còn lại trong khối HTML vẫn được giữ thành đoạn văn"""
        # Dấu < bên trong $a<b$ không phải là thẻ HTML
        source = re.sub(r'<!--.*?-->', '', source, flags=re.DOTALL)
        source = _HTML_MATH.sub(lambda m: m.group().replace("<", "&lt;"), source)
        source = _HTML_CODE.sub(lambda m: m.group().replace("<", "&lt;").replace(">", "&gt;"), source)
        if _PAGE_BREAK_HTML.search(source) and not BeautifulSoup(source, "html.parser").get_text(strip=True):
            return [PageBreak()]
        blocks: list = []
        for is_table, part in split_html_tables(source, allow_unclosed=True):
            if is_table:
                table = self._html_table(part)
                if table:
                    blocks.append(table)
            elif part.strip():
                blocks += _split_paragraph(self._html_inline(BeautifulSoup(part, "html.parser")))
        return blocks

    def _html_inline(self, tag) -> list:
        """Nội dung bên trong thẻ HTML vẫn được hiểu như Markdown nội dòng"""
        children = self.parser.parse_inline(re.sub(r'\s+', ' ', tag.decode_contents()).strip())
        # Công thức và code được lấy nguyên văn nên phải tự giải mã &lt; &amp;
        return [t.copy(content=html.unescape(t.content)) if t.type in ("math_inline", "math_display", "code_inline") else t
                for t in children]

    def _html_table(self, source: str) -> Optional[Table]:
        tag = BeautifulSoup(source, "html.parser").find("table")
        table = Table([])
        caption = tag.find("caption")
        if caption:
            label = re.search(TABLE_LABEL, caption.get_text())
            table.tbl_id = label and label.group(1)
            for text in caption.find_all(string=re.compile(r'\{#tbl:')):
                text.replace_with(re.sub(r'\s*' + TABLE_LABEL, '', text))
            table.caption = self._html_inline(caption)
        for tr in tag.find_all("tr"):
            if tr.find_parent("table") is not tag:
                continue
            row = []
            for td in tr.find_all(["td", "th"], recursive=False):
                align = re.search(r'text-align:\s*(\w+)', str(td.get("style", "")))
                row.append(Cell(
                    children=self._html_inline(td),
                    is_header=td.name == "th" or td.find_parent("thead") is not None,
                    align=str(td.get("align") or (align and align.group(1)) or "").lower() or None,
                    rowspan=_span(td.get("rowspan")),
                    colspan=_span(td.get("colspan")),
                ))
            table.rows.append(row)
        return table if any(table.rows) else None

    @staticmethod
    def _captions_are_below(blocks: list, i: int) -> bool:
        """Dãy bảng, chú thích, bảng, chú thích liền nhau: kết thúc bằng chú thích nghĩa là chú thích đặt dưới bảng"""
        while i + 1 < len(blocks) and isinstance(blocks[i + 1], Table):
            if i + 2 >= len(blocks) or not isinstance(blocks[i + 2], _Caption):
                return False
            i += 2
        return True

    def _attach_captions(self, blocks: list) -> list:
        """Gắn chú thích vào bảng ngay sau nó, hoặc bảng chưa có chú thích ngay trước nó"""
        result: list = []
        for i, block in enumerate(blocks):
            if not isinstance(block, _Caption):
                result.append(block)
                continue
            following = blocks[i + 1] if i + 1 < len(blocks) else None
            previous = result[-1] if result else None
            candidates = (previous, following) if self._captions_are_below(blocks, i) else (following, previous)
            target = next((b for b in candidates if isinstance(b, Table) and not b.caption), None)
            if target:
                target.caption, target.tbl_id = block.children, block.tbl_id or target.tbl_id
            elif block.tbl_id:
                self.warn(f"Chú thích bảng '{block.raw}' ({block.tbl_id}) không nằm cạnh bảng nào nên không được đánh số.")
                result.append(Paragraph(block.children))
            else:
                result.append(Paragraph(self.parser.parse_inline(": " + block.raw)))
        return result


@dataclass
class _Caption:
    children: list
    tbl_id: Optional[str]
    raw: str


def _span(value) -> int:
    try:
        return max(1, min(int(value), 200))
    except (TypeError, ValueError):
        return 1


def walk(blocks: list) -> Iterator:
    """Duyệt mọi khối theo đúng thứ tự xuất hiện trong tài liệu"""
    for block in blocks:
        yield block
        if isinstance(block, Quote):
            yield from walk(block.blocks)
        elif isinstance(block, ListBlock):
            for item in block.items:
                yield from walk(item)
