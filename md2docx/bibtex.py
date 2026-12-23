"""
Trình đọc BibTeX tối giản: theo dấu ngoặc cân bằng nên chấp nhận {A {B} C}, "chuỗi", số không ngoặc, nối chuỗi bằng #
"""
import re

_ENTRY = re.compile(r'@(\w+)\s*([{(])')
_ENTRY_LINE = re.compile(r'^[ \t]*@\w+\s*[{(]', re.MULTILINE)
_FIELD = re.compile(r'\s*,?\s*([\w-]+)\s*=\s*')


def _balanced_end(text: str, pos: int, close: str) -> int:
    """Vị trí ngay sau ký tự đóng; pos trỏ vào ký tự đầu tiên sau dấu mở"""
    depth = 0
    while pos < len(text):
        ch = text[pos]
        if ch == "\\":
            pos += 1
        elif depth == 0 and ch == close:
            return pos + 1
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        pos += 1
    raise ValueError("thiếu dấu đóng ngoặc")


def _read_value(text: str, pos: int, strings: dict) -> tuple[str, int]:
    pieces = []
    while True:
        if pos < len(text) and text[pos] in '{"':
            end = _balanced_end(text, pos + 1, "}" if text[pos] == "{" else '"')
            pieces.append(text[pos + 1:end - 1])
            pos = end
        else:
            m = re.compile(r'[^\s,#{}"]+').match(text, pos)
            if not m:
                break
            pieces.append(strings.get(m.group().lower(), m.group()))
            pos = m.end()
        joiner = re.compile(r'\s*#\s*').match(text, pos)
        if not joiner:
            break
        pos = joiner.end()
    return "".join(pieces), pos


def _clean(name: str, value: str) -> str:
    value = re.sub(r'\\([&%$#_])', r'\1', value)
    value = re.sub(r'[{}]', '', value)
    if name not in ("url", "doi"):
        value = value.replace("~", " ").replace("--", "–")
    return re.sub(r'\s+', ' ', value).strip()


def parse_bibtex(text: str, warn=print) -> dict[str, dict]:
    """Trả về {khóa: {trường: giá trị, '_type': loại, '_key': khóa}}"""
    entries: dict[str, dict] = {}
    strings: dict[str, str] = {}
    pos = 0
    while m := _ENTRY.search(text, pos):
        kind = m.group(1).lower()
        line = text.count("\n", 0, m.start()) + 1
        try:
            # Mục thiếu ngoặc đóng không được nuốt các mục phía sau
            following = _ENTRY_LINE.search(text, m.end())
            limit = following.start() if following else len(text)
            end = m.end() + _balanced_end(text[m.end():limit], 0, "}" if m.group(2) == "{" else ")")
        except ValueError as e:
            warn(f"Mục BibTeX ở dòng {line} bị lỗi ({e}), đã bỏ qua.")
            pos = m.end()
            continue
        body, pos = text[m.end():end - 1], end
        if kind in ("comment", "preamble"):
            continue
        fields: dict[str, str] = {}
        key, cursor = "", 0
        if kind != "string":
            key, comma, _ = body.partition(",")
            cursor, key = len(key) + len(comma), key.strip()
        while f := _FIELD.match(body, cursor):
            value, cursor = _read_value(body, f.end(), strings)
            fields[f.group(1).lower()] = value
        if kind == "string":
            strings.update(fields)
            continue
        if body[cursor:].strip(" \t\n,"):
            warn(f"Mục BibTeX '{key}' (dòng {line}) có phần không đọc được: '{body[cursor:].strip()[:40]}'")
        if key in entries:
            warn(f"Khóa BibTeX '{key}' bị khai báo trùng (dòng {line}), bản sau sẽ được dùng.")
        entries[key] = {name: _clean(name, value) for name, value in fields.items()} | {"_type": kind, "_key": key}
    return entries
