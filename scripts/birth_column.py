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


def _column_cells(row, tables, width, at, malformed=False):
    """Retain non-birth dates only on rows with strong column evidence.

    A placeholder establishes no alignment, even when the width matches.
    Treat all date candidates on such a row as mandatory masks. The local
    reviewer and final dispatch must not promote them based on shape alone.
    A bare date is a sanity check rather than proof of the original layout.
    """
    while len(row) > width and not row[-1][1].strip(' \t\u00a0\u3000' + IGNORABLE):
        row = row[:-1]
    if malformed or len(row) != width:
        return [], list(_protected_dates(row, at))

    aligned, regular = [], True
    for table in tables:
        offset, part = row[table]
        field = part.strip(' \t\u00a0\u3000' + IGNORABLE)
        if MASKED_CELL.fullmatch(field):
            continue
        dates = _cells(part, at + offset)
        aligned.extend(dates)
        # An exactly covered span excludes a name, marker, or note. This
        # also keeps a masked span with a surrounding note conservative.
        regular &= (len(dates) == 1
                    and part[dates[0][0] - at - offset:dates[0][1] - at - offset]
                    .strip(' \t\u00a0\u3000' + IGNORABLE) == field)
    if not regular:
        # Keep the birth spans for pairing, and never lose a known birth
        # span if its form is broader than the embedded-date matcher.
        protected = sorted(set(aligned) | set(_protected_dates(row, at)))
        return aligned, protected
    return aligned, aligned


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
    gap = 0
    width = 0
    for line in re.finditer(r'[^\r\n]*(?:\r\n|\r|\n|$)', text):
        if not line.group():
            break
        body = re.sub(r'(?:\r\n|\r|\n)$', '', line.group())
        at = line.start()
        if table is not None and delim != '|' and not body.strip():
            # One empty line inside a pasted CSV or tab table keeps the column.
            gap += 1
            if gap <= 1:
                continue
            table = None
        if table is not None:
            row = _table_cells(body, delim)
            if row is None and delim != '|' and _cells(body, at):
                # A collapsed one-field row can still carry the birth date.
                row = [(0, body)]
            if row is not None:
                if delim == '|' and TABLE_RULE.fullmatch(body):
                    continue
                found, unclear = _column_cells(
                    row, table, width, at,
                    malformed=delim == ',' and '"' in body and _csv_cells(body) is None)
                if not (gap and not found and not unclear):
                    gap = 0
                    spans.extend(found)
                    review.extend(unclear)
                    continue
                # After an empty line, a row without a date in the column
                # starts something else, such as the next table's header.
            table = None
        found_header = _header_column(body)
        if found_header:
            delim, table, width = found_header
            gap = 0
            header, run, allowed, cells, bare = True, 0, 1, 0, False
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
