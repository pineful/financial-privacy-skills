"""Birth-date columns: one definition shared by the text review and the
identity pair review, so a layout the one recognises the other can pair.

A column is structural. A header names the birth field (with at most a role
word in front, other column names, or a width hint) and holds no value. A
cell holds exactly one date (or two or more dates and nothing else), with at
most a list mark, a name and a short note around it. Empty lines may space the
column evenly. A markdown/pipe table cell under a birth header is a cell.
"""
import re

from identity_date import date_shape, valid_date

SPACE = r'[ \t 　]'
# List layout opening a line: bullets, circled numbers, (1) [1] #1 1. 1) 1-
# 가. a) ... A mark is layout, never part of the value after it.
MARK = (r'(?:[-•·*●○■□▪▫◆◇▶►▷▸→⇒※☞✓✔]|[①-⑳]|\(\d{1,2}\)|\[\d{1,2}\]|#\d{1,2}'
        r'|\d{1,2}[.)]|\d{1,2}-(?=' + SPACE + r')|[가-하][.)]|[A-Za-z][.)])')
LIST_MARKER = re.compile(rf'{SPACE}*{MARK}{SPACE}+(?=[\d*xX●•])')
MARKER_ONLY = re.compile(rf'{SPACE}*{MARK}{SPACE}+$')

DOB_LABEL = (r'(?:생년{SP}*월일|출생(?:년월일|일자|일)?|생일'
             r'|(?:date{SP}+of{SP}+birth|birth{SP}*date|birthday|birth|d\.?{SP}?o\.?{SP}?b\.?)(?![a-z]))'
             ).replace('{SP}', SPACE)
ROLE = r'(?:[가-힣]{1,6}' + SPACE + r'*(?:[/|,:\t]' + SPACE + r'*)?){0,2}'
HEADER_BODY = (rf'{SPACE}*[\[(<]?{SPACE}*{ROLE}' + DOB_LABEL +
               rf'{SPACE}*(?:[(\[]{SPACE}*(?:[68]자리|YYMMDD|YYYYMMDD){SPACE}*[)\]]|목록|[\])>])?{SPACE}*[:：]?{SPACE}*')
DOB_HEADER = re.compile(HEADER_BODY, re.I)
DOB_TOKEN = (rf"(?P<tok>['’]?(?:(?P<date>\d{{6}}(?:\d{{2}})?)"
             rf"|(?P<y>(?:19|20)?\d{{2}})(?:년{SPACE}*|{SPACE}*[-./]{SPACE}*|{SPACE}+)"
             rf"(?P<m>\d{{1,2}})(?:월{SPACE}*|{SPACE}*[-./]{SPACE}*|{SPACE}+)(?P<d>\d{{1,2}})일?)"
             rf"(?:{SPACE}*-{SPACE}*[1-8](?:[*xX●•]{{1,6}})?)?)")
CELL_BODY = (rf'{SPACE}*(?:{MARK}{SPACE}+)?(?P<who>[가-힣]{{2,4}}(?:{SPACE}*(?:고객님|고객|님))?{SPACE}+)?'
             + DOB_TOKEN + rf'(?:{SPACE}*[^\d\r\n]{{0,12}})?')
DOB_CELL = re.compile(CELL_BODY)
INLINE_HEAD = re.compile(HEADER_BODY + CELL_BODY.replace(MARK, '(?!)'), re.I)
ROW_SPLIT = re.compile(rf'{SPACE}*[,;/]{SPACE}*|\t|{SPACE}{{2,}}')
TABLE_RULE = re.compile(r'[\s|:\-]+')
COLUMN_SPACER = 2


def _number(m):
    if m['date']:
        return m['date'] if date_shape(m['date']) else None
    y = m['y']
    years = [y] if len(y) == 4 else ['19' + y, '20' + y]
    if not any(valid_date(v, m['m'], m['d']) for v in years):
        return None
    return f"{y}{int(m['m']):02}{int(m['d']):02}"


def _cells(body, offset, bare=False):
    """Date cells in one line: one decorated cell, or several bare dates.
    Under a header that held its own first value, a cell is the bare date."""
    cell = DOB_CELL.fullmatch(body)
    if cell and bare and body.strip(' \t\u00a0\u3000') != cell['tok']:
        return []
    if cell:
        number = _number(cell)
        return [(offset + cell.start('tok'), offset + cell.end('tok'), number)] if number else []
    found, pos = [], 0
    for sep in [*ROW_SPLIT.finditer(body), None]:
        end = sep.start() if sep else len(body)
        piece = DOB_CELL.fullmatch(body, pos, end)
        number = piece and _number(piece)
        if not number or (bare and piece['who']):
            return []
        found.append((offset + piece.start('tok'), offset + piece.end('tok'), number))
        pos = sep.end() if sep else end
    return found if len(found) > 1 else []


def _table_cells(body):
    if '|' not in body:
        return None
    inner = body.strip(' \t 　')
    inner = inner[1:] if inner.startswith('|') else inner
    inner = inner[:-1] if inner.endswith('|') else inner
    out, pos, base = [], 0, body.index(inner) if inner else 0
    for part in inner.split('|'):
        out.append((base + pos, part))
        pos += len(part) + 1
    return out


def birth_cells(text):
    """(start, end, digits) of every date cell in a birth column, in one pass.

    Do not cache source text across calls: it may contain unmasked private data.
    """
    spans = []
    header = False
    run = 0
    allowed = 1
    cells = 0
    bare = False
    table = None
    for line in re.finditer(r'[^\r\n]*(?:\r\n|\r|\n|$)', text):
        if not line.group():
            break
        body = re.sub(r'(?:\r\n|\r|\n)$', '', line.group())
        at = line.start()
        row = _table_cells(body)
        if row is not None:
            if table is not None and not TABLE_RULE.fullmatch(body):
                if len(row) > table:
                    a, part = row[table]
                    found = _cells(part, at + a)
                    spans.extend(found)
                continue
            if table is not None:
                continue
            for i, (a, part) in enumerate(row):
                if DOB_HEADER.fullmatch(part):
                    table = i
                    break
            if table is not None:
                header, run, allowed, cells, bare = True, 0, 1, 0, False
                continue
        else:
            table = None
        if DOB_HEADER.fullmatch(body):
            header, run, allowed, cells, bare = True, 0, 1, 0, False
            continue
        inline = INLINE_HEAD.fullmatch(body)
        if inline and _number(inline):
            spans.append((at + inline.start('tok'), at + inline.end('tok'), _number(inline)))
            header, run, allowed, cells, bare = True, 0, 1, 1, True
            continue
        if not header:
            continue
        if not body.strip():
            run += 1
            if run > (allowed if cells else COLUMN_SPACER):
                header = False
            continue
        found = _cells(body, at, bare)
        if found:
            if not cells:
                allowed = max(1, run)
            cells += 1
            run = 0
            spans.extend(found)
            continue
        header = False
    return tuple(spans)


def dob_columns(text):
    return [(a, b) for a, b, _ in birth_cells(text)]
