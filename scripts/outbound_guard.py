"""Final, direction-independent numeric check on decoded workbook requests.

This is additive to the existing local privacy checks and approval digest.
It never reads the original, returns raw findings, or accepts review waivers.
"""
import re
import unicodedata

from identity_date import date_shape


_DIGITS = str.maketrans("공영일이삼사오육칠팔구", "00123456789")
_TOKEN = re.compile(r"ZPRIV2_[0-9a-f]{32}_[0-9a-f]{32}_END")
_SECTION = re.compile(r"(?m)^[^\S\r\n]*(?:#{1,6}\s|={3,}\s|---+\s)|(?:\r?\n)[^\S\r\n]*(?:\r?\n)")
_N = r"[0-9공영일이삼사오육칠팔구]"
_H = r"[^\S\r\n]"
_LONG_SEP = rf"{_H}*[-./−‐‑–—]{_H}*"
# Match complete formatted units before a compact run. Avoid manufacturing a
# candidate from the area code/subscriber pieces of a complete domestic phone.
_TERM = re.compile(
    rf"(?<![\w])(?:(?P<phone>0(?:10|1[16789]|2|[3-6][1-5]|70)"
    rf"{_LONG_SEP}[0-9]{{3,4}}{_LONG_SEP}[0-9]{{4}})"
    rf"|(?P<ko>(?:{_N}{{2}}|{_N}{{4}}){_H}*년{_H}*{_N}{{1,2}}{_H}*월{_H}*{_N}{{1,2}}{_H}*일)"
    rf"|(?P<date>(?:{_N}{{2}}|{_N}{{4}}){_LONG_SEP}{_N}{{2}}{_LONG_SEP}{_N}{{2}})"
    rf"|(?P<number>{_N}+))(?!(?:[\w]))"
)
# A suffix beginning with a digit that encodes a century is needed for the
# shape check. The explicit-label scan remains responsible for partial IDs.
_CHUNK_GAP = re.compile(r"[^\S\r\n]*(?:[\-_·…‥⋯−‐‑–—]|\.{1,3})?[^\S\r\n]*")
_KO = re.compile(rf"((?:{_N}{{2}}|{_N}{{4}})){_H}*년{_H}*({_N}{{1,2}}){_H}*월{_H}*({_N}{{1,2}}){_H}*일")


def _normalized(text):
    text = unicodedata.normalize("NFKC", text)
    text = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c
                   for c in text if unicodedata.category(c) != "Cf")
    # Keep a barrier so a token cannot join two originally separated pieces.
    return _TOKEN.sub(" OMITTED ", text)


def _numeric_units(text):
    matches = list(_TERM.finditer(text))
    for i, match in enumerate(matches):
        if match.lastgroup == "phone":
            continue
        normalized = match[0].translate(_DIGITS)
        if match.lastgroup == "ko":
            parts = _KO.fullmatch(match[0])
            if parts:
                year, month, day = (x.translate(_DIGITS) for x in parts.groups())
                yield match.start(), match.end(), f"{year}{int(month):02}{int(day):02}"
            continue
        digits = "".join(re.findall(r"[0-9]", normalized))
        yield match.start(), match.end(), digits
        if match.lastgroup != "number" or len(digits) >= 6:
            continue
        # Small groups used to space a number out. Never slice a compact run.
        previous = match
        for following in matches[i+1:i+13]:
            gap = text[previous.end():following.start()]
            if (following.lastgroup != "number" or not gap
                    or not _CHUNK_GAP.fullmatch(gap) or len(following[0]) >= 6):
                break
            digits += following[0].translate(_DIGITS)
            if len(digits) > 13:
                break
            if len(digits) in (6, 7, 8, 13):
                yield match.start(), following.end(), digits
            previous = following


def _pair(left, right):
    if len(left) == 7 and len(right) in (6, 8):
        left, right = right, left
    return len(left) in (6, 8) and len(right) == 7 and date_shape(left, right[0])


def _shape_scan(text, *, prefix_dates=(), prefix_numbers=()):
    for section in _SECTION.split(_normalized(text).replace("\r\n", "\n").replace("\r", "\n")):
        window = []
        for a, b, digits in _numeric_units(section):
            if len(digits) == 13 and _pair(digits[:6], digits[6:]):
                return True
            if len(digits) not in (6, 7, 8):
                continue
            window = [(end, value) for end, value in window if a-end <= 256]
            if any(end <= a and section.count("\n", end, a) <= 3 and _pair(other, digits)
                   for end, other in window):
                return True
            if any(_pair(other, digits) for other in (prefix_dates if len(digits) == 7 else prefix_numbers)):
                return True
            window.append((b, digits))
    return False


def _field(value):
    return str(value) if type(value) in (str, int) else ""


def require_outbound_clear(request):
    """Scan individual prompt, header and row fields; pair only within a row."""
    if _shape_scan(request["prompt"]):
        raise ValueError("unresolved identity shape in outbound prompt")
    for book in request.get("books", ()):
        if any(_shape_scan(column) for column in book["columns"]):
            raise ValueError("unresolved identity shape in outbound header")
        for row in book["rows"]:
            dates, numbers = set(), set()
            for value in row.values():
                cell = _field(value)
                if _shape_scan(cell, prefix_dates=dates, prefix_numbers=numbers):
                    raise ValueError("unresolved identity shape in outbound row")
                for _, _, digits in _numeric_units(_normalized(cell)):
                    if len(digits) == 7:
                        numbers.add(digits)
                    elif len(digits) in (6, 8) and date_shape(digits):
                        dates.add(digits)
