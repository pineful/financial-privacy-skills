"""Final, direction-independent numeric check on decoded workbook requests.

This is additive to the existing local privacy checks and approval digest.
It scans actual outbound fields and never reads original documents. Only an
exact pair attested by the prompt policy can be accepted in the prompt.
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


def _shape_groups(text, *, prefix_dates=(), prefix_numbers=()):
    window = []
    for a, b, digits in _numeric_units(text):
        if len(digits) == 13 and _pair(digits[:6], digits[6:]):
            yield ((a, b),)
        if len(digits) not in (6, 7, 8):
            continue
        window = [(start, end, value) for start, end, value in window if a-end <= 256]
        for start, end, other in window:
            if end <= a and text.count("\n", end, a) <= 3 and _pair(other, digits):
                yield ((start, end), (a, b))
        if any(_pair(other, digits) for other in (prefix_dates if len(digits) == 7 else prefix_numbers)):
            yield ((a, b),)
        window.append((a, b, digits))


def _shape_scan(text, *, prefix_dates=(), prefix_numbers=()):
    return any(next(_shape_groups(section, prefix_dates=prefix_dates, prefix_numbers=prefix_numbers), None) is not None
               for section in _SECTION.split(_normalized(text).replace("\r\n", "\n").replace("\r", "\n")))


def _normalized_with_offsets(text):
    parts, offsets = [], []
    for i, char in enumerate(text):
        for c in unicodedata.normalize("NFKC", char):
            if unicodedata.category(c) != "Cf":
                parts.append(str(unicodedata.decimal(c)) if c.isdecimal() else c)
                offsets.append(i)
    return "".join(parts), offsets


def identity_shape_groups(text):
    """Independent lexer candidates in original code-point coordinates."""
    normalized, offsets = _normalized_with_offsets(text)
    # Reproduce the independent final scan while retaining source offsets.
    parts, mapped = [], []
    cursor = 0
    for match in re.finditer(rf"{_TOKEN.pattern}|\r\n|\r", normalized):
        parts.append(normalized[cursor:match.start()])
        mapped.extend(offsets[cursor:match.start()])
        replacement = "\n" if match[0].startswith("\r") else " OMITTED "
        parts.append(replacement)
        mapped.extend([offsets[match.start()]] * len(replacement))
        cursor = match.end()
    parts.append(normalized[cursor:])
    mapped.extend(offsets[cursor:])
    scan = "".join(parts)
    start = 0
    for end, following in [*(m.span() for m in _SECTION.finditer(scan)), (len(scan), len(scan))]:
        for group in _shape_groups(scan[start:end]):
            yield tuple((mapped[start + a], mapped[start + b - 1] + 1) for a, b in group)
        start = following


def _field(value):
    return str(value) if type(value) in (str, int) else ""


def require_outbound_clear(request, *, reviewed_prompt_groups=()):
    """Scan individual prompt, header and row fields; pair only within a row."""
    prompt = request["prompt"]
    candidates = set(identity_shape_groups(prompt))
    # The original normalized scan is a backstop when a candidate cannot be
    # represented in source coordinates. Never approve a non-exact group.
    observed = _shape_scan(prompt)
    alignment_ok = _TOKEN.sub(" OMITTED ", _normalized_with_offsets(prompt)[0]) == _normalized(prompt)
    if (candidates.difference(reviewed_prompt_groups)
            or observed and (not alignment_ok or not candidates)):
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
