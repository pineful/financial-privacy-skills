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

SPACE = r'[ \t\u00a0\u3000]'
# Invisible format characters a copy-paste can leave in or around a value.
IGNORABLE = '\u00ad\u200b\u200c\u200d\u2060\ufeff'
IGN = rf'[{IGNORABLE}]'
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
DOB_TOKEN = (rf"(?P<tok>{IGN}*['’]?(?:(?P<date>\d(?:{IGN}*\d){{5}}(?:(?:{IGN}*\d){{2}})?)"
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


_DROP_IGNORABLE = dict.fromkeys(map(ord, IGNORABLE))


def _number(m):
    if m['date']:
        date = m['date'].translate(_DROP_IGNORABLE)
        return date if date_shape(date) else None
    y = m['y']
    years = [y] if len(y) == 4 else ['19' + y, '20' + y]
    if not any(valid_date(v, m['m'], m['d']) for v in years):
        return None
    return f"{y}{int(m['m']):02}{int(m['d']):02}"


def _cells(body, offset, bare=False):
    """Date cells in one line: one decorated cell, or several bare dates.
    Under a header that held its own first value, a cell is the bare date."""
    cell = DOB_CELL.fullmatch(body)
    if cell and bare and body.strip(' \t\u00a0\u3000' + IGNORABLE) != cell['tok'].strip(IGNORABLE):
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


# Parse one pasted CSV row without losing raw coordinates. A quoted field
# can contain commas and escaped quotes. Multiline fields are not inferred.
_CSV_FIELD = re.compile(r'[ \t\u00a0\u3000]*(?:"(?P<quoted>(?:[^"]|"")*)"[ \t\u00a0\u3000]*|(?P<plain>[^",]*))(?P<sep>,|$)')


def _csv_cells(body):
    cells, pos = [], 0
    while True:
        match = _CSV_FIELD.match(body, pos)
        if match is None:
            return None
        field = 'quoted' if match['quoted'] is not None else 'plain'
        cells.append((match.start(field), match[field]))
        if not match['sep']:
            return cells
        pos = match.end()


def _table_cells(body, delim='|'):
    if delim not in body:
        return None
    if delim == ',':
        cells = _csv_cells(body)
        if cells is not None:
            return cells
        # A hand-typed row may hold a stray quote. Keep the column by falling
        # back to a plain split rather than ending the table at that row.
    if delim != '|':
        out, pos = [], 0
        for part in body.split(delim):
            # A pasted cell may wrap the value in quotes.
            q = part.strip(' \t\u00a0\u3000')
            if len(q) > 1 and q[0] == q[-1] == '"':
                lead = part.index('"') + 1
                out.append((pos + lead, q[1:-1]))
            else:
                out.append((pos, part))
            pos += len(part) + 1
        return out
    inner = body.strip(' \t\u00a0\u3000')
    inner = inner[1:] if inner.startswith('|') else inner
    inner = inner[:-1] if inner.endswith('|') else inner
    out, pos, base = [], 0, body.index(inner) if inner else 0
    for part in inner.split('|'):
        out.append((base + pos, part))
        pos += len(part) + 1
    return out


# A header row names the birth field as one of its delimited fields: a pipe
# table, an Excel paste (tab) or a CSV line. Rows below split the same way.
TABLE_DELIMS = ('|', '\t', ',')
# A value this tool already masked. At final dispatch the birth cell holds
# its token, which retains the same layout treatment as an undecorated date.
MASKED_CELL = re.compile(r'ZPRIV2_[0-9a-f]{32}_[0-9a-f]{32}_END')


def _header_column(body):
    for delim in TABLE_DELIMS:
        row = _table_cells(body, delim)
        # A pipe row may hold one cell; a CSV or tab row needs two fields.
        if row is None or (delim != '|' and len(row) < 2):
            continue
        columns = tuple(i for i, (_, part) in enumerate(row) if DOB_HEADER.fullmatch(part))
        if columns:
            return delim, columns, len(row)
    return None


# A page separator or a date-free data row is not evidence of a new table.
# Exit only at a new, explicit business schema with a named business-date
# column. Unknown schemas stay protected instead of guessing row ownership.
_BUSINESS_DATE_HEADER = re.compile(
    r'(?:접수|처리|신청|가입|계약|등록|거래|승인|입금|납부|납기|만기|결제|정산|업무|'
    r'발급|고지|기준|출고|입고|배송|완료|검수|상담|시작|종료|예정|작성|수정|생성)(?:일|일자|날짜)'
    r'|(?:receipt|received|processing|application|registration|transaction|payment|settlement|'
    r'maturity|due|business|start|end|created|updated)date', re.I)
_BUSINESS_FIELDS = frozenset((
    '업무', '업무명', '담당', '담당자', '지점', '지점명', '부서', '부서명', '번호',
    '순번', '구분', '항목', '항목명', '내용', '업무내용', '상태', '성명', '이름', '고객명',
    '메모', '비고', '상품', '상품명', '건수', '수량', '금액', '거래번호', '계약번호', '접수번호',
    'task', 'owner', 'branch', 'department', 'item', 'status', 'name', 'note', 'memo',
    'description', 'product', 'amount', 'count', 'reference', 'row', 'id',
))


def _business_header(body):
    for sep in TABLE_DELIMS:
        row = _table_cells(body, sep)
        if not row or len(row) < 2:
            continue
        labels = [''.join(part.translate(_DROP_IGNORABLE).split()).casefold()
                  for _, part in row]
        dates = [_BUSINESS_DATE_HEADER.fullmatch(label) is not None for label in labels]
        if any(dates) and all(date or label in _BUSINESS_FIELDS
                              for label, date in zip(labels, dates)):
            return True
    return False


def _csv_quote_continues(body, quoted):
    """Track physical lines in a quoted field; don't accept inner headers."""
    if not quoted and '"' not in body:
        return False
    field_start, pos = not quoted, 0
    while pos < len(body):
        char = body[pos]
        if quoted:
            if char == '"':
                if body[pos + 1:pos + 2] == '"':
                    pos += 2
                    continue
                quoted = False
        elif char == ',':
            field_start = True
        elif field_start and char not in ' \t\u00a0\u3000' + IGNORABLE:
            quoted, field_start = char == '"', False
        pos += 1
    return quoted


_DATE_IN_CELL = re.compile(r'(?<!\d)' + DOB_TOKEN + r'(?!' + IGN + r'*\d)')


def _protected_dates(row, at):
    """Dates can be embedded in non-date text in a damaged field."""
    for offset, part in row:
        # Ignore real mask-token syntax without altering source offsets.
        visible = MASKED_CELL.sub(lambda m: ' ' * len(m[0]), part)
        for match in _DATE_IN_CELL.finditer(visible):
            number = _number(match)
            if number:
                yield at + offset + match.start('tok'), at + offset + match.end('tok'), number


def _column_cells(row, tables, width, at):
    """Keep positional hints for pairing, never as permission to send a date.

    Pasted text cannot distinguish a genuine business date from a shifted
    birth date, even when the field count, quoting and dates all look valid.
    Mask each candidate without resolving two-digit years or guessing order.
    """
    while len(row) > width and not row[-1][1].strip(' \t\u00a0\u3000' + IGNORABLE):
        row = row[:-1]
    aligned = []
    if len(row) == width:
        for table in tables:
            offset, part = row[table]
            if not MASKED_CELL.fullmatch(part.strip(' \t\u00a0\u3000' + IGNORABLE)):
                aligned.extend(_cells(part, at + offset))
    protected = sorted(set(aligned) | set(_protected_dates(row, at)))
    return aligned, protected


def birth_cells(text):
    """(start, end, digits) of every date cell in a birth column, in one pass.

    Do not cache source text across calls: it may contain unmasked private data.
    """
    return birth_scan(text)[0]


def birth_scan(text):
    spans, review = [], []
    header = False
    run = 0
    allowed = 1
    cells = 0
    bare = False
    table = None
    delim = '|'
    quoted = False
    width = 0
    for line in re.finditer(r'[^\r\n]*(?:\r\n|\r|\n|$)', text):
        if not line.group():
            break
        body = re.sub(r'(?:\r\n|\r|\n)$', '', line.group())
        at = line.start()
        found_header = _header_column(body) if not quoted else None
        if found_header:
            delim, table, width = found_header
            quoted = False
            header, run, allowed, cells, bare = False, 0, 1, 0, False
            continue
        if table is not None:
            if not quoted and _business_header(body):
                table = None
                continue
            if not quoted and DOB_HEADER.fullmatch(body):
                table = None
            else:
                if delim == ',':
                    quoted = _csv_quote_continues(body, quoted)
                row = _table_cells(body, delim)
                if row is None and _cells(body, at):
                    # A collapsed one-field row can still carry a birth date.
                    row = [(0, body)]
                if row is not None and not (delim == '|' and TABLE_RULE.fullmatch(body)):
                    found, protected = _column_cells(row, table, width, at)
                    spans.extend(found)
                    review.extend(protected)
                elif row is None and (quoted or any(sep in body for sep in TABLE_DELIMS)):
                    # Changed delimiter or quoted continuation: scan the text
                    # for dates without relying on a column position.
                    review.extend(_protected_dates([(0, body)], at))
                # Blank lines, page labels and date-free rows never authorize
                # a later raw date. Only positive evidence changes scope.
                continue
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
    return tuple(spans), tuple(review)


def dob_columns(text):
    return [(a, b) for a, b, _ in birth_cells(text)]
