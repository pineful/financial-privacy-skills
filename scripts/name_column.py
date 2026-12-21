"""Person-name cells in pasted tables (comma, tab or pipe) under a name header.

An Excel range copied into a TXT file or a prompt keeps its header row but
loses the cell structure the XLSX path relies on. A value under "성명" or
"고객명" carries no honorific or "성명:" label, so the free-text rules do not
see it. This module finds those cells with the same table reader as the
birth-date columns and returns their exact source spans.

Masking only: it never decides that a value is safe to send.
"""
import re

from birth_column import (IGNORABLE, MASKED_CELL, TABLE_DELIMS, TABLE_RULE,
                          _BUSINESS_FIELDS, _business_header, _csv_cells, _csv_quote_continues,
                          _table_cells)

_STRIP = ' \t\u00a0\u3000' + IGNORABLE
_DROP = dict.fromkeys(map(ord, IGNORABLE))

# Header fields that name a person. Role words before 성명/이름/성함 are
# allowed ("본인 성명", "가족 이름"). Words that only end in 명 (상품명,
# 지점명, 업무명) are not names and are not listed.
_ROLE_NAME = re.compile(r'(?:[가-힣]{1,6})?(?:성명|이름|성함)')
_NAME_FIELDS = frozenset((
    '고객명', '고객', '예금주', '예금주명', '수취인', '수취인명', '받는분', '받는사람',
    '계약자', '계약자명', '피보험자', '피보험자명', '수익자', '수익자명', '신청인',
    '신청인명', '대리인', '대리인명', '보호자', '보호자명', '담당자', '담당자명',
    '수신인', '수신인명', '차주', '차주명', '보증인', '보증인명', '명의자',
    'name', 'fullname', 'customername', 'customer', 'accountholder', 'holder',
    'payee', 'recipient', '氏名', '顧客名', '姓名', '名前', 'お名前',
))
# A cell that holds no name.
_EMPTY = re.compile(r'[-.·/_–—*]*|미상|미기재|미입력|미확인|없음|해당없음|모름|비공개|n/?a|unknown', re.I)
# Open-ended fields can contain an unquoted comma when a CSV is typed by
# hand. An omitted field at the end can hide the resulting width change.
_FREE_TEXT = frozenset((
    '메모', '비고', '참고', '특이사항', '내용', '상세내용', '업무내용', '상담내용',
    '주소', '상세주소', 'note', 'notes', 'memo', 'remark', 'remarks',
    'comment', 'comments', 'description', 'address', '備考', 'メモ', '住所',
))
_TABLE_FIELDS = _FREE_TEXT | _BUSINESS_FIELDS | frozenset((
    '연락처', '전화번호', '휴대전화', '휴대폰', '이메일', '생년월일', '주민등록번호',
    'phone', 'contact', 'email', 'date', 'dob', 'dateofbirth', '商品', '連絡先', '受付日',
))
# Only a complete, explicitly labelled KRW amount can be distinguished
# from a name in a broken record. No partial span exemption for mixed text.
_KRW_AMOUNT = re.compile(r'(?:금액|합계|총액|수수료)\s*[:：]?\s*[0-9]+\s*원')
_PROSE_MARKER = frozenset(('참고로', '참고사항으로', '안내드립니다'))
_PROCEDURAL = re.compile(
    r'(?:다음 |이후 |별도 )?(?:접수|신청|정산|검수|처리|제출|입금|등록|배송|일정)'
    r'(?:은|는|을|를)\s+[^,\r\n]{1,160}(?:합니다|됩니다|주세요|바랍니다|예정입니다|입니다)[.!。]?'
)


def _label(part):
    return ''.join(part.translate(_DROP).split()).casefold().strip('[]()<>*')


def _name_header(body):
    """(delimiter, name column indexes, labels) for a delimited person header."""
    for delim in TABLE_DELIMS:
        row = _table_cells(body, delim)
        if row is None or (delim != '|' and len(row) < 2):
            continue
        labels = [_label(part) for _, part in row]
        columns = tuple(i for i, label in enumerate(labels)
                        if label in _NAME_FIELDS or _ROLE_NAME.fullmatch(label))
        # A header row is labels, not data: no field may hold digits.
        if columns and not any(re.search(r'\d', part) for _, part in row):
            return delim, columns, tuple(labels)
    return None


def _cell_span(offset, part, at):
    value = part.strip(_STRIP)
    if not value or MASKED_CELL.fullmatch(value) or _EMPTY.fullmatch(_label(value)):
        return None
    if not any(c.isalpha() for c in MASKED_CELL.sub('', value)):
        return None
    start = at + offset + part.index(value)
    return start, start + len(value)


def _first_unquoted_memo(body, row, labels):
    """Find the first field that can hide an inserted comma."""
    for index, (label, (start, field)) in enumerate(zip(labels, row)):
        if label in _FREE_TEXT and field.strip(_STRIP) and body[start - 1:start] != '"':
            return index
    return None


def _is_procedural_note(row):
    # A blank line by itself is not an end of table. Exclude only this
    # narrow form of free prose and keep scanning for continued data rows.
    return (len(row) == 2
            and row[0][1].strip(_STRIP) in _PROSE_MARKER
            and _PROCEDURAL.fullmatch(row[1][1].strip(_STRIP)) is not None)


def _malformed_name_span(offset, part, at, mask_amounts):
    if not mask_amounts and _KRW_AMOUNT.fullmatch(part.strip(_STRIP + '"')):
        return None
    return _cell_span(offset, part, at)


def name_columns(text, *, mask_amounts=False):
    """Sorted (start, end) spans of name cells in pasted tables.

    Rows whose width differs from the header, or whose CSV quotes do not
    parse, do not prove column positions. An unquoted memo before a name
    makes rightward shifts possible even if the apparent width matches.
    Keep the schema over blank lines/page markers, but do not mistake a
    narrowly recognised standalone procedural note for a name row.
    """
    spans = []
    table = None
    delim, labels = '|', ()
    after_blank = False
    record = None  # start offset of a CSV record whose quoted field spans lines
    for line in re.finditer(r'[^\r\n]*(?:\r\n|\r|\n|$)', text):
        if not line.group():
            break
        body = re.sub(r'(?:\r\n|\r|\n)$', '', line.group())
        at = line.start()
        if record is not None:
            # Inside a quoted field: join the physical lines into one record.
            if _csv_quote_continues(body, True):
                continue
            at, body = record, text[record:at + len(body)]
            record = None
        else:
            found = _name_header(body)
            if found and (table is None or found == (delim, table, labels)
                          or all(i in found[1] or label in _TABLE_FIELDS
                                 for i, label in enumerate(found[2]))):
                delim, table, labels = found
                after_blank = False
                continue
            if table is None:
                continue
            if not body.strip(_STRIP):
                after_blank = True
                continue
            if not found and _business_header(body):
                table = None
                continue
            if delim == ',' and _csv_quote_continues(body, False):
                record = at
                continue
        if table is None:
            continue
        malformed = delim == ',' and '"' in body and _csv_cells(body) is None
        row = _table_cells(body, delim)
        if row is None or (delim == '|' and TABLE_RULE.fullmatch(body)):
            continue
        if after_blank and delim == ',' and not malformed and _is_procedural_note(row):
            after_blank = False
            continue
        after_blank = False
        width = len(labels)
        while len(row) > width and not row[-1][1].strip(_STRIP):
            row = row[:-1]
        if malformed:
            # Quotes that do not parse leave no column positions at all.
            window = [(0, len(row) - 1)]
        else:
            lost, extra = max(0, width - len(row)), max(0, len(row) - width)
            window = []
            memo = _first_unquoted_memo(body, row, labels) if delim == ',' else None
            for i in table:
                lo, hi = max(0, i - lost), i + extra
                if memo is not None and memo < i:
                    hi = len(row) - 1
                window.append((lo, hi))
        # The name indices (and hence lower bounds) are ordered. Visit each
        # cell at most once even if several protection windows overlap.
        visited = -1
        for lo, hi in window:
            for offset, part in row[max(lo, visited + 1):hi + 1]:
                span = (_malformed_name_span(offset, part, at, mask_amounts)
                        if malformed else _cell_span(offset, part, at))
                if span:
                    spans.append(span)
            visited = max(visited, hi)
    if record is not None and table is not None:
        # A quote that never closes: nothing after it has a column position.
        for m in re.finditer(r'[^\s,"]+(?:[ \t]+[^\s,"]+)*', text[record:]):
            span = _malformed_name_span(m.start(), m.group(), record, mask_amounts)
            if span:
                spans.append(span)
    return sorted(set(spans))
