"""
Bộ phân tích cú pháp Markdown (Parser)
- Loại bỏ comment HTML (<!-- ... -->), không đụng tới nội dung trong khối code
- Trích xuất Frontmatter YAML
- Bổ sung cho markdown-it các luật: $công thức$, $$khối công thức$$ {#eq:id}, ': Chú thích bảng {#tbl:id}'
"""
import re
import unicodedata
from typing import Callable

import yaml
from bs4 import BeautifulSoup
from markdown_it import MarkdownIt
from markdown_it.token import Token

# Mở đầu khối code (``` hoặc ~~~, có thể nằm trong danh sách / trích dẫn), code nội dòng, hoặc comment
_CODE_OR_COMMENT = re.compile(
    r'^[ \t>]*(?:(?:[-*+]|\d+[.)])[ \t]+)*(?P<fence>`{3,}|~{3,})(?P<info>[^\n]*)(?:\n|\Z)'
    r'|(?<![`\\])(?P<ticks>`+)(?!`)'
    r'|(?P<comment><!--)',
    re.MULTILINE,
)
_COMMENT_EDGE = re.compile(r'<!--|-->')
_TABLE_MARKER = re.compile(r'\s*TABLE_CAPTION:\s*(.*?)\s*(?:\|\s*(tbl:[\w-]+)?\s*)?\Z', re.DOTALL)
_MATH_MARKER = re.compile(r'\s*MATH_BLOCK:\s*(.*?)\s*(?:\|\s*(eq:[\w-]+)?\s*)?\Z', re.DOTALL)

# Nhãn bảng, có thể kèm thuộc tính khác phía sau: {#tbl:id .wide}
TABLE_LABEL = r'\{#(tbl:[\w-]+)(?:\s[^{}]*)?\}'
_TABLE_LABEL = re.compile(TABLE_LABEL + r'\Z')
_CAPTION_START = re.compile(r'(?::|Table:)[ \t]*(?=\S)')
# Số bảng tự gõ ('Bảng 2.1.') sẽ được thay bằng số tự động
_MANUAL_TABLE_NUMBER = re.compile(r'Bảng\s+[\w.]*\d[.:]?\s*', re.IGNORECASE)
_EQ_LABEL = r'[ \t]*(?:\{#(eq:[\w-]+)\})?'
_MATH_TAG = re.compile(r'\\(?:tag|label)\{([^}]+)\}')
_MATH_ENV = re.compile(r'\\begin\{((?:equation|align|gather|multline|eqnarray)\*?)\}')
_TEX_HINT = re.compile(r'[\\^_={}+<>]')
# '$10, tức 100$': bắt đầu bằng số và có chữ viết thường xen giữa, là số tiền chứ không phải công thức
_MONEY = re.compile(r'\d.*?\s(?!(?:mod|div|gcd|max|min|log|ln)\s)[^\W\d_]{2,}\s', re.DOTALL)
_SINGLE_SYMBOL = re.compile(r'\s*[^\W\d_]\w?\'?\s*\Z')
_FRONTMATTER = re.compile(r'\A\s*---[ \t]*\n(.*?)^(?:---|\.\.\.)[ \t]*(?:\n|\Z)', re.DOTALL | re.MULTILINE)
# Ký tự điều khiển không được phép xuất hiện trong XML
_XML_ILLEGAL = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]')


def _split_math_tag(tex: str, eq_id: str | None) -> tuple[str, str | None]:
    """Hỗ trợ \\tag{eq:id} và \\label{eq:id} bên trong khối toán"""
    tag = _MATH_TAG.search(tex)
    if tag:
        raw = tag.group(1).strip()
        eq_id = eq_id or (raw if raw.startswith("eq:") else f"eq:{raw}")
        tex = _MATH_TAG.sub('', tex)
    return tex.strip(), eq_id


def _math_block_rule(state, start_line: int, end_line: int, silent: bool) -> bool:
    """Luật khối: $$ ... $$ {#eq:id}, \\[ ... \\] và \\begin{equation} ... \\end{equation} đứng riêng"""
    pos = state.bMarks[start_line] + state.tShift[start_line]
    if state.is_code_block(start_line):
        return False
    env = _MATH_ENV.match(state.src, pos)
    if state.src.startswith("$$", pos):
        opening, closing = "$$", r"\$\$"
    elif state.src.startswith("\\[", pos):
        opening, closing = "\\[", r"\\\]"
    elif env:
        opening, closing = "", r"(?<=\\end\{%s\})" % re.escape(env.group(1))
    else:
        return False
    # Đã dò tới cuối vùng mà không thấy dấu đóng thì các dòng mở phía sau cũng vậy, không cần dò lại (tránh O(n²))
    unclosed = state.env.setdefault("unclosed_math", set())
    if (closing, end_line) in unclosed:
        return False
    end_pattern = re.compile(closing + _EQ_LABEL)
    lines = [state.src[pos + len(opening):state.eMarks[start_line]]]
    line = start_line
    while True:
        end = end_pattern.search(lines[-1])
        if end:
            if lines[-1][end.end():].strip():
                return False  # còn chữ phía sau: để luật nội dòng xử lý
            break
        line += 1
        if line >= end_line:
            unclosed.add((closing, end_line))
            return False
        if state.sCount[line] < state.blkIndent and not state.isEmpty(line):
            return False
        lines.append(state.src[state.bMarks[line] + state.tShift[line]:state.eMarks[line]])
    lines[-1] = lines[-1][:end.start()]
    tex = "\n".join(lines)
    if opening == "\\[" and not _TEX_HINT.search(tex):
        return False  # '\\[chữ\\]' là dấu ngoặc vuông được thoát, không phải công thức
    if silent:
        return True
    tex, eq_id = _split_math_tag(tex, end.group(1))
    state.line = line + 1
    token = state.push("math_block", "", 0)
    token.content = tex
    token.meta = {"id": eq_id}
    token.map = [start_line, state.line]
    return True


def _table_caption_rule(state, start_line: int, end_line: int, silent: bool) -> bool:
    """
    Luật khối: ': Tên bảng {#tbl:id}' hoặc 'Table: Tên bảng'.
    Dòng không có nhãn chỉ được coi là chú thích khi nằm ngay cạnh một bảng.
    """
    if state.is_code_block(start_line):
        return False
    text = state.src[state.bMarks[start_line] + state.tShift[start_line]:state.eMarks[start_line]]
    text = text.rstrip()
    label = _TABLE_LABEL.search(text)
    caption = text[:label.start()].rstrip() if label else text
    if colon := _CAPTION_START.match(caption):
        caption = caption[colon.end():]
    elif label and caption and caption[0] not in "|#<!":
        # Chú thích không có dấu hai chấm nhưng mang nhãn bảng: '**Bảng 2.1. Kết quả** {#tbl:id}'
        if caption.startswith("**") and caption.endswith("**"):
            caption = caption[2:-2]
        caption = _MANUAL_TABLE_NUMBER.sub("", caption, count=1) if _MANUAL_TABLE_NUMBER.match(caption) else caption
    else:
        return False
    if not caption:
        return False
    if not label:
        following = start_line + 1
        while following < end_line and state.isEmpty(following):
            following += 1
        next_text = state.src[state.bMarks[following]:state.eMarks[following]].lstrip() if following < end_line else ""
        before_table = next_text.lower().startswith("<table") or "|" in next_text
        previous = state.tokens[-1] if state.tokens else None
        after_table = previous is not None and (
            previous.type == "table_close" or (previous.type == "html_block" and "</table" in previous.content.lower()))
        if not (before_table or after_table):
            return False
    if silent:
        return True
    state.line = start_line + 1
    token = state.push("table_caption", "", 0)
    token.content = caption
    token.meta = {"id": label and label.group(1)}
    token.map = [start_line, state.line]
    return True


def _math_inline_rule(state, silent: bool) -> bool:
    """
    Luật nội dòng: $...$ và $$...$$.
    Tránh nhầm với tiền tệ ('giá $5 và $10'): dấu $ mở không đứng trước khoảng trắng, dấu $ đóng không
    đứng sau khoảng trắng hay ngay trước chữ số. '$ x_1 $' vẫn được chấp nhận nếu trông giống LaTeX.
    """
    src, pos = state.src, state.pos
    if src[pos] != "$":
        return False
    display = src.startswith("$$", pos)
    fence = "$$" if display else "$"
    start = pos + len(fence)
    end = start
    while True:
        end = src.find(fence, end)
        if end < 0 or end >= state.posMax:
            return False
        if src[end - 1] != "\\":
            break
        end += 1
    content = src[start:end]
    if not content.strip():
        return False
    after = end + len(fence)
    if not display:
        spaces = content[0].isspace() + content[-1].isspace()
        if spaces == 1 or (spaces == 2 and not (_TEX_HINT.search(content) or _SINGLE_SYMBOL.match(content))):
            return False
        if after < len(src) and src[after].isdigit():
            return False
        if _MONEY.match(content) and not _TEX_HINT.search(content):
            return False
    eq_id = None
    if display:
        label = re.compile(r'\s*\{#(eq:[\w-]+)\}').match(src, after)
        if label:
            eq_id, after = label.group(1), label.end()
        content, eq_id = _split_math_tag(content, eq_id)
    if not silent:
        token = state.push("math_display" if display else "math_inline", "", 0)
        token.content = content.strip()
        token.meta = {"id": eq_id}
    state.pos = after
    return True


def _math_paren_rule(state, silent: bool) -> bool:
    """Luật nội dòng: \\( ... \\) và \\[ ... \\], chỉ khi bên trong trông giống LaTeX"""
    src, pos = state.src, state.pos
    closing = {"\\(": "\\)", "\\[": "\\]"}.get(src[pos:pos + 2])
    if closing is None:
        return False
    end = src.find(closing, pos + 2)
    if end < 0 or end >= state.posMax or not _TEX_HINT.search(src, pos + 2, end):
        return False
    if not silent:
        display = closing == "\\]"
        tex, eq_id = _split_math_tag(src[pos + 2:end], None)
        token = state.push("math_display" if display else "math_inline", "", 0)
        token.content = tex
        token.meta = {"id": eq_id}
    state.pos = end + 2
    return True


class MarkdownDocParser:
    def __init__(self, warn: Callable[[str], None] = print):
        self.warn = warn
        self.md = MarkdownIt("commonmark", {"breaks": False, "html": True})
        self.md.enable("table")
        self.md.enable("strikethrough")
        interrupts = {"alt": ["paragraph", "reference", "blockquote", "list"]}
        self.md.block.ruler.before("fence", "math_block", _math_block_rule, interrupts)
        self.md.block.ruler.before("table", "table_caption", _table_caption_rule, interrupts)
        self.md.inline.ruler.before("escape", "math_inline", _math_inline_rule)
        self.md.inline.ruler.before("escape", "math_paren", _math_paren_rule)

    @staticmethod
    def normalize_source(text: str) -> str:
        """Chuẩn hóa BOM, xuống dòng, Unicode tổ hợp (tiếng Việt gõ trên macOS) và ký tự điều khiển"""
        text = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
        return _XML_ILLEGAL.sub("", unicodedata.normalize("NFC", text))

    def _split_code(self, text: str, source: str = "") -> list[tuple[bool, str]]:
        """Loại bỏ comment (kể cả lồng nhau) và tách văn bản thành các đoạn (là_code, nội_dung)"""
        def where(index: int) -> str:
            return f"dòng {text.count(chr(10), 0, index) + 1}" + (f" của {source}" if source else "")

        parts: list[tuple[bool, str]] = []
        pos = 0
        plain_from = 0
        while m := _CODE_OR_COMMENT.search(text, pos):
            if m.group("fence"):
                fence = m.group("fence")
                if fence[0] == "`" and "`" in m.group("info"):  # code nội dòng dạng ```x```
                    pos = m.start("fence") + len(fence)
                    continue
                close = re.compile(r'^[ \t>]*%s{%d,}[ \t]*$' % (re.escape(fence[0]), len(fence)), re.MULTILINE)
                limit = len(text)
                if ">" in text[m.start():m.start("fence")]:  # khối code trong trích dẫn kết thúc cùng trích dẫn
                    outside = re.compile(r'^(?![ \t]*>)', re.MULTILINE).search(text, m.end())
                    limit = outside.start() if outside else limit
                end = close.search(text, m.end(), limit)
                stop = end.end() if end else limit
                if not end and limit == len(text):
                    self.warn(f"Khối code mở bằng {fence} ở {where(m.start('fence'))} chưa được đóng. "
                              "Toàn bộ phần còn lại của tệp này bị in thành mã nguồn!")
                parts += [(False, text[plain_from:m.start()]), (True, text[m.start():stop])]
            elif m.group("ticks"):
                ticks = m.group("ticks")
                end = re.compile(r'(?<!`)%s(?!`)' % ticks).search(text, m.end())
                # Dấu ` lẻ trong câu văn: '` (dấu huyền)' không mở đầu một đoạn code, comment phía sau vẫn phải được lọc
                stray = ticks == "`" and text[m.end():m.end() + 1].isspace()
                if not end or stray or "\n\n" in text[m.end():end.start()]:
                    pos = m.end()
                    continue
                stop = end.end()
                parts += [(False, text[plain_from:m.start()]), (True, text[m.start():stop])]
            else:
                depth, stop = 1, m.end()
                while depth:
                    edge = _COMMENT_EDGE.search(text, stop)
                    if not edge:
                        opening = text[m.start():m.start() + 50].splitlines()[0]
                        self.warn(f"Comment HTML mở ở {where(m.start())} ('{opening}') thiếu dấu đóng '-->'. "
                                  "Toàn bộ nội dung phía sau trong tệp này đã bị bỏ qua!")
                        stop = len(text)
                        break
                    depth += 1 if edge.group() == "<!--" else -1
                    stop = edge.end()
                parts.append((False, text[plain_from:m.start()] + self._expand_marker(text[m.end():max(m.end(), stop - 3)])))
            pos = plain_from = stop
        parts.append((False, text[plain_from:]))
        return parts

    @staticmethod
    def _expand_marker(comment: str) -> str:
        """Chuyển marker <!--TABLE_CAPTION: ... | tbl:id--> và <!--MATH_BLOCK: ... | eq:id--> về cú pháp chuẩn"""
        if m := _TABLE_MARKER.match(comment):
            label = f" {{#{m.group(2)}}}" if m.group(2) else ""
            return f": {' '.join(m.group(1).split())}{label}"
        if m := _MATH_MARKER.match(comment):
            label = f" {{#{m.group(2)}}}" if m.group(2) else ""
            return f"$$\n{m.group(1)}\n$${label}"
        return ""

    def clean_source(self, text: str, source: str = "") -> str:
        """Bỏ comment và chuẩn hóa vài dạng viết phổ biến mà CommonMark không chấp nhận (chỉ ngoài khối code)"""
        # Che khối code bằng ký hiệu giữ chỗ (ký tự NUL đã bị loại khỏi mã nguồn) để các bước dưới nhìn thấy toàn văn bản
        codes: list[str] = []
        masked = []
        for is_code, part in self._split_code(text, source):
            if is_code:
                masked.append(f"\x00{len(codes)}\x00")
                codes.append(part)
            else:
                masked.append(part)
        text = "".join(masked)

        if note := re.search(r'^\[\^[^\]\s]+\]:', text, re.MULTILINE):
            self.warn(f"Chưa hỗ trợ chú thích chân trang (footnote) '{note.group()}', nội dung được in nguyên văn tại chỗ.")
        # Đường dẫn ảnh có khoảng trắng: ![x](a b.png) -> ![x](<a b.png>)
        text = re.sub(r'(!\[[^\]\n]*\])\(([^()<>\n"]*[^()<>\n"\s][ \t]+[^()<>\n"\s][^()<>\n"]*)\)', r'\1(<\2>)', text)
        text = re.sub(r'\$\$(.+?)\$\$([ \t]*\{#eq:[\w-]+\})?', _isolate_equation, text, flags=re.DOTALL)
        # Bảng HTML: dòng trống bên trong làm CommonMark cắt đôi bảng; chữ dính ngay sau bảng bị nuốt mất
        pieces = []
        for is_table, part in split_html_tables(text):
            if is_table:
                part = re.sub(r'\n[ \t]*(?=\n)', '', part)
            elif pieces and re.match(r'[ \t]*\n[ \t]*\S', part):
                part = "\n" + part
            pieces.append(part)
        return re.sub(r'\x00(\d+)\x00', lambda m: codes[int(m.group(1))], "".join(pieces))

    def extract_frontmatter(self, text: str) -> tuple[dict, str]:
        """Trích xuất YAML Frontmatter ở đầu file nếu có"""
        m = _FRONTMATTER.match(text)
        if not m:
            return {}, text
        rest = "\n" * text.count("\n", 0, m.end()) + text[m.end():]  # giữ nguyên số dòng để cảnh báo chỉ đúng chỗ
        try:
            data = yaml.safe_load(m.group(1))
        except yaml.YAMLError as e:
            self.warn(f"Lỗi cú pháp trong Frontmatter YAML, metadata bị bỏ qua: {e}")
            return {}, rest
        if data is None:
            return {}, rest
        if not isinstance(data, dict):  # '---' chỉ là đường kẻ ngang, không phải frontmatter
            return {}, text
        return data, rest

    def parse_to_tokens(self, text: str) -> list:
        """Sinh danh sách tokens của markdown-it từ văn bản đã qua clean_source()"""
        return self.md.parse(text)

    def parse_inline(self, text: str) -> list:
        """Phân tích một chuỗi nội dòng (tiêu đề, chú thích, ô bảng) thành các token con"""
        tokens = self.md.parseInline(text)
        return merge_text(tokens[0].children or []) if tokens else []


def _isolate_equation(m: re.Match) -> str:
    """Khối $$...$$ nhiều dòng nằm chung dòng với chữ được đưa ra dòng riêng, giữ nguyên cấp danh sách / trích dẫn"""
    text, body = m.string, m.group(1)
    if "\n" not in body:
        return m.group()
    line_start = text.rfind("\n", 0, m.start()) + 1
    before = text[line_start:m.start()]
    container = re.match(r'[ \t>]*(?:(?:[-*+]|\d+[.)])[ \t]+)*', before).group()
    indent = re.sub(r'[^>\s]', ' ', container)
    line_end = text.find("\n", m.end())
    after = text[m.end():line_end if line_end >= 0 else len(text)]
    lines = [indent + re.sub(r'^[ \t>]+', '', line) for line in body.strip("\n").split("\n") if line.strip(" \t>")]
    opening = f"\n{indent}\n{indent}" if before[len(container):].strip() else ""
    closing = f"\n{indent}\n{indent}" if after.strip() else ""
    return f"{opening}$$\n" + "\n".join(lines) + f"\n{indent}$${m.group(2) or ''}{closing}"


def split_html_tables(source: str, allow_unclosed: bool = False) -> list[tuple[bool, str]]:
    """Tách văn bản thành các đoạn (là_bảng, nội_dung), đếm độ sâu để bảng lồng nhau không bị cắt đôi"""
    parts, depth, start, pos = [], 0, 0, 0
    for m in re.finditer(r'<(/?)table\b[^<>]*>', source, re.IGNORECASE):
        if not m.group(1):
            if depth == 0:
                start = m.start()
            depth += 1
        elif depth:
            depth -= 1
            if depth == 0:
                parts += [(False, source[pos:start]), (True, source[start:m.end()])]
                pos = m.end()
    if depth and allow_unclosed:
        parts += [(False, source[pos:start]), (True, source[start:])]
        pos = len(source)
    return [part for part in [*parts, (False, source[pos:])] if part[1]]


def _html_image(tok: Token) -> Token:
    """Thẻ <img> trong HTML được xử lý như cú pháp ảnh ![]()"""
    img = BeautifulSoup(tok.content, "html.parser").find("img")
    alt = str(img.get("alt") or "")
    width = str(img.get("width") or "").strip()
    return tok.copy(type="image", tag="img", content=alt, attrs={"src": str(img.get("src") or "")},
                    children=[Token("text", "", 0, content=alt)] if alt else [],
                    meta={"width": width + "px" if width.isdigit() else width})


_TAG_NAME = re.compile(r'</?([a-zA-Z][\w-]*)')
FORMAT_TAGS = {
    "b": "bold", "strong": "bold", "i": "italic", "em": "italic", "u": "underline", "ins": "underline",
    "s": "strike", "del": "strike", "strike": "strike", "sub": "sub", "sup": "sup",
    "code": "code", "kbd": "code", "tt": "code",
}
BLOCK_TAGS = {
    "address", "article", "aside", "blockquote", "center", "dd", "details", "div", "dl", "dt", "figcaption", "figure",
    "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header", "li", "main", "nav", "p", "pre", "section", "summary", "tr",
}
_OTHER_TAGS = {
    "a", "abbr", "big", "br", "button", "caption", "cite", "col", "colgroup", "dfn", "font", "hr", "img", "input",
    "label", "mark", "ol", "picture", "q", "samp", "small", "source", "span", "table", "tbody", "td", "tfoot", "th",
    "thead", "time", "ul", "var", "wbr",
}


def html_tag_name(source: str) -> str:
    """Tên thẻ HTML viết thường, hoặc chuỗi rỗng nếu chỉ là chữ trông giống thẻ, ví dụ List<String>"""
    m = _TAG_NAME.match(source)
    name = m.group(1).lower() if m else ""
    return name if name in FORMAT_TAGS or name in BLOCK_TAGS or name in _OTHER_TAGS else ""


def merge_text(children: list) -> list:
    """Đổi soft break thành khoảng trắng, <img> thành ảnh và gộp các token văn bản liền nhau"""
    merged = []
    for tok in children:
        if tok.type == "html_inline":
            if tok.content.startswith("<!--"):  # chốt chặn cuối: ghi chú riêng của người viết không bao giờ được in ra
                continue
            if html_tag_name(tok.content) == "img":
                tok = _html_image(tok)
        if tok.type == "softbreak":
            tok = tok.copy(type="text", tag="", content=" ")
        if tok.type == "text" and merged and merged[-1].type == "text":
            merged[-1] = merged[-1].copy(content=merged[-1].content + tok.content)
        else:
            merged.append(tok)
    return merged


def plain_text(children: list) -> str:
    """Lấy phần chữ thuần của các token nội dòng (dùng cho tiêu đề)"""
    out = []
    for tok in children:
        if tok.type in ("text", "code_inline", "math_inline", "math_display"):
            out.append(tok.content)
        elif tok.type == "hardbreak":
            out.append(" ")
        elif tok.type == "html_inline":
            name = html_tag_name(tok.content)
            out.append(" " if name == "br" else "" if name else tok.content)
        elif tok.type == "image":
            out.append(plain_text(tok.children or []))
    return "".join(out).strip()
