#!/usr/bin/env python3
"""표준 라이브러리만으로 PDF 의 글자를 읽는다. Windows 처럼 pdftotext · PDFKit 이 없는 컴퓨터에서 쓴다.

크롬 · Word · 한글(HWP)이 만든 PDF 의 글은 글꼴마다의 번호로 적혀 있어, 글꼴의 ToUnicode 표를 읽어야 글자가 된다.
읽는 것: 압축한 객체 묶음(ObjStm), 여러 글꼴, bfchar · bfrange, Tj · TJ · ' · ", 16진 글, Form XObject, ActualText.
읽지 않는 것: 암호가 걸린 파일, 그림으로 된 글, ToUnicode 가 없는 CID 글꼴. 이때는 빈 값을 돌려준다.
깨진 파일이나 압축 폭탄에 멈추지 않게 크기 · 수 · 시간에 한도를 둔다.
"""
import base64
import binascii
import re
import time
import unicodedata
import zlib

MAX_STREAM = 16 * 1024 * 1024       # 흐름 하나를 푼 크기
MAX_TOTAL = 96 * 1024 * 1024        # 모두 합쳐 푼 크기
MAX_OBJECTS = 200000
MAX_GLYPHS = 400000
MAX_PAGES = 500
MAX_FORMS = 2000
MAX_CMAP = 200000
MAX_DEPTH = 40
MAX_SECONDS = 15.0
OVERPRINT = 0.1                     # 글자 크기에 견준 이 거리 안에 같은 글자를 또 그리면 겹쳐 그린 것
SPACE_GAP = 0.10                    # 글자 크기에 견준 이 틈이 넘으면 빈칸을 넣는다


class _Stop(Exception):
    """한도를 넘었다. 그때까지 읽은 것만 쓴다."""


class Name(str):
    pass


class Ref(int):
    pass


class Op(str):
    pass


_SKIP = re.compile(rb"(?:[\x00\t\n\f\r ]+|%[^\r\n]*)*")
_TOKEN = re.compile(rb"<<|>>|\[|\]|\{|\}|/[^\x00\t\n\f\r ()<>\[\]{}/%]*|<|\(|[^\x00\t\n\f\r ()<>\[\]{}/%]+|.", re.S)
_NUMBER = re.compile(rb"[+-]?(?:\d+\.?\d*|\.\d+)$")
_STRING_STOP = re.compile(rb"[()\\]")
_ESCAPES = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f", b"(": b"(", b")": b")", b"\\": b"\\"}


def _literal(data, pos):
    """'(' 다음 자리부터 괄호 글을 읽는다. (내용, 끝 자리)."""
    out, depth = bytearray(), 1
    while True:
        m = _STRING_STOP.search(data, pos)
        if not m:
            out += data[pos:]
            return bytes(out), len(data)
        out += data[pos:m.start()]
        c, pos = m.group(), m.end()
        if c == b"(":
            depth += 1
            out += c
        elif c == b")":
            depth -= 1
            if not depth:
                return bytes(out), pos
            out += c
        else:
            e = data[pos:pos + 1]
            if e in _ESCAPES:
                out += _ESCAPES[e]
                pos += 1
            elif e.isdigit() and e < b"8":
                digits = re.match(rb"[0-7]{1,3}", data[pos:pos + 3]).group()
                out.append(int(digits, 8) & 0xFF)
                pos += len(digits)
            elif e == b"\r":
                pos += 2 if data[pos + 1:pos + 2] == b"\n" else 1
            elif e == b"\n":
                pos += 1
            else:
                out += e
                pos += 1


def _hex(data):
    digits = re.sub(rb"[^0-9A-Fa-f]", b"", data)
    return binascii.unhexlify(digits + b"0" * (len(digits) % 2))


def _parse(data, pos, depth=0, refs=True):
    """값 하나를 읽는다. (값, 끝 자리). 더 없으면 (None, len)."""
    pos = _SKIP.match(data, pos).end()
    m = _TOKEN.match(data, pos)
    if not m:
        return None, len(data)
    tok, pos = m.group(), m.end()
    if tok == b"(":
        return _literal(data, pos)
    if tok == b"<":
        end = data.find(b">", pos)
        end = len(data) if end < 0 else end
        return _hex(data[pos:end]), end + 1
    if tok[:1] == b"/":
        name = re.sub(rb"#([0-9A-Fa-f]{2})", lambda x: bytes([int(x.group(1), 16)]), tok[1:])
        return Name(name.decode("utf-8", "replace")), pos
    if tok in (b"<<", b"["):
        if depth > MAX_DEPTH:
            raise _Stop()
        close, items = (b">>" if tok == b"<<" else b"]"), []
        while True:
            pos = _SKIP.match(data, pos).end()
            if pos >= len(data):
                break
            if data.startswith(close, pos):
                pos += len(close)
                break
            value, pos = _parse(data, pos, depth + 1, refs)
            items.append(value)
        if tok == b"[":
            return items, pos
        return {k: v for k, v in zip(items[::2], items[1::2]) if isinstance(k, Name)}, pos
    if _NUMBER.match(tok):
        if refs and tok.isdigit():
            r = re.compile(rb"[\x00\t\n\f\r ]+\d{1,5}[\x00\t\n\f\r ]+R(?![A-Za-z])").match(data, pos)
            if r:
                return Ref(int(tok)), r.end()
        return (float(tok) if b"." in tok else int(tok[:18])), pos
    if tok in (b"true", b"false"):
        return tok == b"true", pos
    if tok == b"null":
        return None, pos
    return Op(tok.decode("latin-1")), pos


class _Document:
    def __init__(self, raw, deadline):
        self.objects = {}           # 번호 → (값, 흐름의 원래 바이트 또는 None)
        self.deadline = deadline
        self.spent = 0
        self.encrypted = False
        self._scan(raw)
        self._unpack_object_streams()

    def tick(self):
        if time.monotonic() > self.deadline:
            raise _Stop()

    def _scan(self, raw):
        """xref 를 믿지 않고 'N G obj' 를 차례로 찾는다(깨진 파일도 읽고, 나중에 적은 것이 앞의 것을 덮는다)."""
        end_of_last = 0
        for m in re.finditer(rb"(?<![0-9])([0-9]{1,8})[\x00\t\n\f\r ]+[0-9]{1,5}[\x00\t\n\f\r ]+obj(?![A-Za-z])", raw):
            if m.start() < end_of_last:
                continue
            if len(self.objects) >= MAX_OBJECTS:
                raise _Stop()
            self.tick()
            value, pos = _parse(raw, m.end())
            pos = _SKIP.match(raw, pos).end()
            stream = None
            if isinstance(value, dict) and raw.startswith(b"stream", pos):
                pos += 6
                pos += 2 if raw.startswith(b"\r\n", pos) else (1 if raw[pos:pos + 1] in (b"\n", b"\r") else 0)
                length = value.get("Length")
                if isinstance(length, int) and not isinstance(length, Ref) and 0 <= length <= len(raw) - pos \
                        and re.compile(rb"[\r\n ]*endstream").match(raw, pos + length):
                    end = pos + length
                else:
                    end = raw.find(b"endstream", pos)
                    end = len(raw) if end < 0 else end
                stream, pos = raw[pos:end], end
                if value.get("Type") == "XRef" and "Encrypt" in value:
                    self.encrypted = True
            end_of_last = pos
            self.objects[int(m.group(1))] = (value, stream)
        if re.search(rb"trailer\s*<<[^>]{0,2000}/Encrypt\b", raw, re.S):
            self.encrypted = True

    def _unpack_object_streams(self):
        for value, stream in list(self.objects.values()):
            if stream is None or value.get("Type") != "ObjStm":
                continue
            data = self.decode(value, stream)
            count, first = self.get(value.get("N")), self.get(value.get("First"))
            if not data or not isinstance(count, int) or not isinstance(first, int) or not 0 < count <= 100000:
                continue
            head = data[:first].split()
            for i in range(min(count, len(head) // 2)):
                self.tick()
                try:
                    num, offset = int(head[2 * i]), int(head[2 * i + 1])
                except ValueError:
                    break
                if num not in self.objects and len(self.objects) < MAX_OBJECTS:
                    self.objects[num] = (_parse(data, first + offset)[0], None)

    def get(self, value):
        for _ in range(8):
            if not isinstance(value, Ref):
                return value
            value = self.objects.get(int(value), (None, None))[0]
        return None

    def dict(self, value):
        value = self.get(value)
        return value if isinstance(value, dict) else {}

    def stream(self, value):
        """참조가 가리키는 흐름을 푼 것."""
        if not isinstance(value, Ref):
            return b""
        head, data = self.objects.get(int(value), (None, None))
        return self.decode(head, data) if data is not None else b""

    def decode(self, head, data):
        filters = self.get(head.get("Filter")) or []
        for name in filters if isinstance(filters, list) else [filters]:
            self.tick()
            name = self.get(name)
            try:
                if name in ("FlateDecode", "Fl"):
                    d = zlib.decompressobj()
                    data = d.decompress(data, MAX_STREAM)
                elif name in ("ASCII85Decode", "A85"):
                    data = data.strip()
                    data = base64.a85decode(data[2 if data.startswith(b"<~") else 0:data.rfind(b"~>") if b"~>" in data else None])
                elif name in ("ASCIIHexDecode", "AHx"):
                    data = _hex(data.split(b">")[0])
                else:
                    return b""
            except (zlib.error, ValueError):
                return b""
        self.spent += len(data)
        if self.spent > MAX_TOTAL:
            raise _Stop()
        return data[:MAX_STREAM]

    def pages(self):
        """(쪽 사전, 물려받은 Resources) 를 쪽 순서대로."""
        root = next((v for v, _ in self.objects.values() if isinstance(v, dict) and v.get("Type") == "Catalog"), None)
        out, seen = [], set()

        def walk(node, resources, depth):
            if isinstance(node, Ref):
                if int(node) in seen:
                    return
                seen.add(int(node))
            node = self.dict(node)
            resources = node.get("Resources", resources)
            kids = self.get(node.get("Kids"))
            if isinstance(kids, list):
                for kid in kids:
                    if depth < MAX_DEPTH and len(out) < MAX_PAGES:
                        walk(kid, resources, depth + 1)
            elif "Contents" in node:
                out.append((node, self.dict(resources)))

        if root:
            walk(root.get("Pages"), {}, 0)
        if not out:
            out = [(v, self.dict(v.get("Resources"))) for v, _ in self.objects.values()
                   if isinstance(v, dict) and v.get("Type") == "Page"][:MAX_PAGES]
        return out


_GLYPH_NAMES = {
    "space": " ", "period": ".", "comma": ",", "colon": ":", "semicolon": ";", "hyphen": "-", "minus": "-",
    "parenleft": "(", "parenright": ")", "bracketleft": "[", "bracketright": "]", "slash": "/", "percent": "%",
    "plus": "+", "equal": "=", "ampersand": "&", "at": "@", "underscore": "_", "quotesingle": "'", "quotedbl": '"',
    "quoteleft": "‘", "quoteright": "’", "quotedblleft": "“", "quotedblright": "”", "bullet": "•", "endash": "–",
    "emdash": "—", "exclam": "!", "question": "?", "numbersign": "#", "asterisk": "*", "less": "<", "greater": ">",
    "asciitilde": "~", "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
    "seven": "7", "eight": "8", "nine": "9", "fi": "fi", "fl": "fl", "ff": "ff",
}


def _utf16(data):
    return data.decode("utf-16-be", "replace") if len(data) > 1 else data.decode("latin-1")


def _cmap(data):
    """ToUnicode 표를 {번호 바이트: 글자} 로 읽는다. (표, 번호의 바이트 수들)."""
    table, widths = {}, set()
    for block in re.findall(rb"begincodespacerange(.*?)endcodespacerange", data, re.S):
        widths.update(len(_hex(h)) for h in re.findall(rb"<([0-9A-Fa-f\s]*)>", block)[::2])
    for block in re.findall(rb"beginbfchar(.*?)endbfchar", data, re.S):
        codes = re.findall(rb"<([0-9A-Fa-f\s]*)>", block)
        for src, dst in zip(codes[::2], codes[1::2]):
            if len(table) < MAX_CMAP:
                table[_hex(src)] = _utf16(_hex(dst))
    for block in re.findall(rb"beginbfrange(.*?)endbfrange", data, re.S):
        for m in re.finditer(rb"<([0-9A-Fa-f\s]*)>\s*<([0-9A-Fa-f\s]*)>\s*(?:<([0-9A-Fa-f\s]*)>|\[([^\]]*)\])", block):
            low, high = _hex(m.group(1)), _hex(m.group(2))
            if not low or len(low) > 4 or len(low) != len(high):
                continue
            start = int.from_bytes(low, "big")
            count = min(int.from_bytes(high, "big") - start + 1, 65536, MAX_CMAP - len(table))
            if m.group(3) is not None:
                first = _hex(m.group(3))
                base, last = first[:-2], int.from_bytes(first[-2:], "big")
                values = (_utf16(base + ((last + i) & 0xFFFF).to_bytes(2, "big")) if len(first) > 1
                          else chr((last + i) & 0xFFFF) for i in range(max(count, 0)))
            else:
                values = (_utf16(_hex(h)) for h in re.findall(rb"<([0-9A-Fa-f\s]*)>", m.group(4)))
            for i, value in zip(range(max(count, 0)), values):
                table[(start + i).to_bytes(len(low), "big")] = value
    widths.update(len(k) for k in table)
    return table, widths


class _Font:
    def __init__(self, doc, font):
        self.table, self.codec, self.two_byte = {}, None, False
        self.widths, self.default, self.scale = {}, 500, 0.001
        self.encoding = {}
        cmap_widths = set()
        if isinstance(font.get("ToUnicode"), Ref):
            self.table, cmap_widths = _cmap(doc.stream(font["ToUnicode"]))
        encoding = doc.get(font.get("Encoding"))
        if font.get("Subtype") == "Type0":
            self.two_byte = True
            if isinstance(encoding, str):
                if "UCS2" in encoding or "UTF16" in encoding:
                    self.codec = "utf-16-be"
                elif "KSC" in encoding or "UHC" in encoding:
                    self.codec, self.two_byte = "cp949", False
                elif not encoding.startswith("Identity") and cmap_widths == {1}:
                    self.two_byte = False
            kids = doc.get(font.get("DescendantFonts"))
            child = doc.dict(kids[0]) if isinstance(kids, list) and kids else {}
            dw = doc.get(child.get("DW"))
            self.default = dw if isinstance(dw, (int, float)) else 1000
            w = doc.get(child.get("W"))
            w, i = w if isinstance(w, list) else [], 0
            while i + 1 < len(w) and len(self.widths) < 70000:
                first, second = doc.get(w[i]), doc.get(w[i + 1])
                if isinstance(second, list):
                    for n, value in enumerate(second):
                        self.widths[first + n] = doc.get(value)
                    i += 2
                elif i + 2 < len(w) and isinstance(first, int) and isinstance(second, int):
                    value = doc.get(w[i + 2])
                    for code in range(first, min(second + 1, first + 65536)):
                        self.widths[code] = value
                    i += 3
                else:
                    break
            return
        base = encoding
        if isinstance(encoding, dict):
            base = encoding.get("BaseEncoding")
            code = 0
            for item in doc.get(encoding.get("Differences")) or []:
                if isinstance(item, int):
                    code = item
                    continue
                name = str(item)
                if len(name) == 1:
                    self.encoding[code] = name
                elif name in _GLYPH_NAMES:
                    self.encoding[code] = _GLYPH_NAMES[name]
                elif re.match(r"uni[0-9A-F]{4}$", name):
                    self.encoding[code] = chr(int(name[3:], 16))
                else:
                    self.encoding[code] = ""
                code += 1
        self.base = {"MacRomanEncoding": "mac_roman"}.get(base, "cp1252")
        first = doc.get(font.get("FirstChar"))
        widths = doc.get(font.get("Widths"))
        if isinstance(first, int) and isinstance(widths, list):
            for n, value in enumerate(widths[:256]):
                self.widths[first + n] = doc.get(value)
        matrix = doc.get(font.get("FontMatrix"))
        if font.get("Subtype") == "Type3" and isinstance(matrix, list) and matrix:
            self.scale = abs(float(doc.get(matrix[0]) or 0.001))

    def glyphs(self, data):
        """글 하나를 (글자 또는 None, 폭, 공백 번호인가) 로. 폭은 글자 크기 1 에 대한 값."""
        if self.codec == "utf-16-be":
            for ch in data.decode("utf-16-be", "replace"):
                yield ch, 1.0, False
            return
        if self.codec == "cp949":
            for ch in data.decode("cp949", "replace"):
                yield ch, 0.5 if ord(ch) < 128 else 1.0, ch == " "
            return
        step = 2 if self.two_byte else 1
        for i in range(0, len(data) - step + 1, step):
            raw = data[i:i + step]
            code = int.from_bytes(raw, "big")
            text = self.table.get(raw)
            if text is None and not self.two_byte:
                text = self.table.get(b"\0" + raw)
                if text is None and not self.table:
                    text = self.encoding.get(code)
                    if text is None and code >= 32:
                        text = raw.decode(self.base, "replace")
                    elif text == "":
                        text = None
            width = self.widths.get(code, self.default)
            width = width if isinstance(width, (int, float)) else self.default
            yield text, width * self.scale, step == 1 and code == 32


def _multiply(a, b):
    return (a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2],
            a[2] * b[1] + a[3] * b[3], a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5])


IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
_CONTROL = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\ue000-\uf8ff\ufffd]")
_COMPAT = re.compile("[\u2e80-\u2fdf\uf900-\ufaff\ufb00-\ufb06]")


class _Reader:
    def __init__(self, doc):
        self.doc = doc
        self.out = []
        self.last = None            # (끝 자리, 글자 크기, 방향)
        self.drawn = {}             # 이 쪽에 이미 그린 (글, 칸) → 시작 자리들
        self.glyphs = 0
        self.unknown = 0
        self.forms = 0
        self.fonts = {}

    def font(self, resources, name):
        ref = self.doc.dict(resources.get("Font")).get(name)
        key = int(ref) if isinstance(ref, Ref) else id(ref)
        if key not in self.fonts:
            self.fonts[key] = _Font(self.doc, self.doc.dict(ref))
        return self.fonts[key]

    def put(self, text, start, end, size, direction):
        """자리를 보고 앞 글과의 사이에 빈칸이나 줄 바꿈을 넣는다."""
        # 굵게 · 그림자로 보이려고 같은 글을 살짝 비켜 다시 그린 것은 버린다(한 줄을 통째로 두 번 그리기도 한다)
        # 거리는 그 글자 폭의 절반을 넘지 않게 본다. l · i · . 처럼 좁은 글자는 바로 다음 글자가 가깝다
        width = ((end[0] - start[0]) ** 2 + (end[1] - start[1]) ** 2) ** 0.5
        near = size * OVERPRINT
        if width > 0:
            near = min(near, width * 0.5)
        cell = max(size * 0.2, 0.01)
        x, y = int(start[0] // cell), int(start[1] // cell)
        if any(abs(start[0] - px) <= near and abs(start[1] - py) <= near
               for i in (-1, 0, 1) for j in (-1, 0, 1) for px, py in self.drawn.get((text, x + i, y + j), ())):
            return
        self.drawn.setdefault((text, x, y), []).append(start)
        if self.last:
            (px, py), psize, (dx, dy) = self.last
            scale = max(size, psize, 0.01)
            along = (start[0] - px) * dx + (start[1] - py) * dy
            across = abs((start[0] - px) * -dy + (start[1] - py) * dx)
            if across > scale * 0.55 or along < -scale * 1.5:
                self.out.append("\n")
            elif along > scale * SPACE_GAP and not text.isspace():
                self.out.append(" ")
        self.out.append(text)
        self.last = (end, size, direction)

    def run(self, content, resources, ctm, depth):
        doc = self.doc
        stack, operands, saved = [], [], []
        tm = line = IDENTITY
        font, size, char_space, word_space, stretch, leading = None, 0.0, 0.0, 0.0, 1.0, 0.0
        actual = []                 # ActualText 를 가진 표시 구간
        pos = 0

        def number(i, default=0.0):
            v = operands[i] if -len(operands) <= i < len(operands) else default
            return float(v) if isinstance(v, (int, float)) else default

        def next_line(tx, ty):
            nonlocal tm, line
            line = tm = _multiply((1, 0, 0, 1, tx, ty), line)

        def show(data):
            nonlocal tm
            if font is None or not isinstance(data, bytes):
                return
            for text, width, is_space in font.glyphs(data):
                self.glyphs += 1
                if self.glyphs > MAX_GLYPHS:
                    raise _Stop()
                advance = (width * size + char_space + (word_space if is_space else 0)) * stretch
                m = _multiply(tm, ctm)
                tm = _multiply((1, 0, 0, 1, advance, 0), tm)
                if text is None:
                    self.unknown += 1
                    continue
                if actual and any(actual):
                    continue
                norm = (m[0] * m[0] + m[1] * m[1]) ** 0.5 or 1.0
                height = abs(size) * ((m[2] * m[2] + m[3] * m[3]) ** 0.5)
                ink = width * size * stretch
                self.put(text, (m[4], m[5]), (m[4] + m[0] * ink, m[5] + m[1] * ink), height, (m[0] / norm, m[1] / norm))

        while pos < len(content):
            value, pos = _parse(content, pos, refs=False)
            if not isinstance(value, Op):
                if len(operands) < 4096:
                    operands.append(value)
                continue
            op = str(value)
            if len(operands) % 64 == 0:
                doc.tick()
            if op == "Tj":
                show(operands[-1] if operands else b"")
            elif op == "TJ" and operands and isinstance(operands[-1], list):
                for item in operands[-1]:
                    if isinstance(item, bytes):
                        show(item)
                    elif isinstance(item, (int, float)):
                        tm = _multiply((1, 0, 0, 1, -item / 1000.0 * size * stretch, 0), tm)
            elif op == "Tf" and len(operands) >= 2:
                font, size = self.font(resources, operands[-2]), number(-1)
            elif op == "Tm" and len(operands) >= 6:
                tm = line = tuple(number(i) for i in range(-6, 0))
            elif op in ("Td", "TD"):
                if op == "TD":
                    leading = -number(-1)
                next_line(number(-2), number(-1))
            elif op == "T*":
                next_line(0, -leading)
            elif op in ("'", '"'):
                if op == '"' and len(operands) >= 3:
                    word_space, char_space = number(-3), number(-2)
                next_line(0, -leading)
                show(operands[-1] if operands else b"")
            elif op == "BT":
                tm = line = IDENTITY
            elif op == "Tc":
                char_space = number(-1)
            elif op == "Tw":
                word_space = number(-1)
            elif op == "Tz":
                stretch = number(-1, 100.0) / 100.0
            elif op == "TL":
                leading = number(-1)
            elif op == "cm" and len(operands) >= 6:
                ctm = _multiply(tuple(number(i) for i in range(-6, 0)), ctm)
            elif op == "q" and len(saved) < 200:
                saved.append((ctm, font, size, char_space, word_space, stretch, leading))
            elif op == "Q" and saved:
                ctm, font, size, char_space, word_space, stretch, leading = saved.pop()
            elif op in ("BDC", "BMC"):
                props = operands[-1] if operands else None
                if isinstance(props, Name):
                    props = doc.dict(doc.dict(resources.get("Properties")).get(props))
                text = doc.get(props.get("ActualText")) if isinstance(props, dict) else None
                if isinstance(text, bytes) and op == "BDC":
                    text = text[2:].decode("utf-16-be", "replace") if text.startswith(b"\xfe\xff") else text.decode("latin-1")
                    if text and not any(actual):
                        m = _multiply(tm, ctm)
                        height = abs(size) * ((m[2] * m[2] + m[3] * m[3]) ** 0.5) or 10.0
                        self.put(text, (m[4], m[5]), (m[4], m[5]), height, (1.0, 0.0))
                        self.last = None
                    actual.append(True)
                else:
                    actual.append(False)
            elif op == "EMC" and actual:
                actual.pop()
            elif op == "Do" and operands:
                ref = doc.dict(resources.get("XObject")).get(operands[-1])
                head = doc.dict(ref)
                if head.get("Subtype") == "Form" and depth < 8 and self.forms < MAX_FORMS:
                    self.forms += 1
                    matrix = doc.get(head.get("Matrix"))
                    matrix = tuple(float(x) for x in matrix) if isinstance(matrix, list) and len(matrix) == 6 else IDENTITY
                    inner = doc.dict(head.get("Resources")) or resources
                    self.run(doc.stream(ref), inner, _multiply(matrix, ctm), depth + 1)
            elif op == "ID":
                m = re.compile(rb"[\x00\t\n\f\r ]EI(?![A-Za-z0-9])").search(content, pos)
                pos = m.end() if m else len(content)
            operands = []

    def text(self):
        text = _CONTROL.sub("", "".join(self.out))
        text = _COMPAT.sub(lambda m: unicodedata.normalize("NFKC", m.group()), text)
        text = unicodedata.normalize("NFC", text)
        lines = (re.sub(r"[ \t\u00a0]+", " ", line).strip() for line in text.split("\n"))
        return "\n".join(line for line in lines if line)


def extract(raw: bytes, seconds: float = MAX_SECONDS) -> str:
    """PDF 의 글. 읽지 못하면(암호 · 그림 · 글자 표 없음 · 깨짐) 빈 값."""
    reader = None
    try:
        doc = _Document(raw, time.monotonic() + seconds)
        if doc.encrypted:
            return ""
        reader = _Reader(doc)
        for page, resources in doc.pages():
            contents = page.get("Contents")
            if isinstance(doc.get(contents), list):
                contents = doc.get(contents)
            parts = contents if isinstance(contents, list) else [contents]
            reader.run(b"\n".join(doc.stream(p) for p in parts[:2000]), resources, IDENTITY, 0)
            reader.out.append("\n")
            reader.last = None
            reader.drawn = {}
    except _Stop:
        pass
    except (ValueError, TypeError, KeyError, IndexError, OverflowError, AttributeError, RecursionError,
            ZeroDivisionError, MemoryError):
        pass                        # 깨진 파일. 그때까지 읽은 것만 쓴다
    if reader is None or reader.unknown > max(20, reader.glyphs * 0.3):
        return ""                   # 글자를 알 수 없는 글꼴이 많으면 읽은 것으로 치지 않는다
    return reader.text()
