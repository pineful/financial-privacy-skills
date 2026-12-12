"""Restore issued placeholders in an explicitly approved, edited local result.

The result is untrusted. The operator selects exact locally kept masked/ciphertext
pairs; age authenticates ciphertext integrity, not the identity of its creator.
No original file, restored value, path, or token is printed.
"""
import hashlib
import hmac
from io import BytesIO
import json
import re
import unicodedata
from zipfile import ZipFile
from xml.etree import ElementTree

from reversible_xlsx import MAX_GRID, MAX_SHEETS, _inspect_package, _set_output

ALLOWED = {'.txt', '.xlsx'}
MAX_PAIRS = 16
MAX_TOTAL_PAIR_BYTES = 64 * 1024 * 1024
MAX_SLOTS = 10_000
MAX_TEXT_BYTES = 5 * 1024 * 1024
MAX_XLSX_BYTES = 5 * 1024 * 1024
MAX_RENDERED_TEXT = 12 * 1024 * 1024
TOKEN_RE = re.compile(r'ZPRIV2_([0-9a-f]{32})_[0-9a-f]{32}_END')
# A recognizable reserved prefix that is not an exact issued token is a hold,
# even if its casing, separators or part of its body have been changed.
RESERVED = re.compile(r'z[\s_\-]*p[\s_\-]*r[\s_\-]*i[\s_\-]*v', re.I)
HEX_FRAGMENT = re.compile(r'[0-9a-f]{32,}', re.I)
HEX_32 = re.compile(r'[0-9a-f]{32}\Z')
HEX_64 = re.compile(r'[0-9a-f]{64}\Z')
PART = re.compile(
    r'(?:\[Content_Types\]\.xml|_rels/\.rels|docProps/(?:app|core|custom)\.xml|'
    r'xl/(?:workbook|styles|sharedStrings|calcChain)\.xml|xl/_rels/workbook\.xml\.rels|'
    r'xl/theme/theme[0-9]+\.xml|xl/worksheets/sheet[0-9]+\.xml)\Z'
)
WORKSHEET_NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL_NS = 'http://schemas.openxmlformats.org/package/2006/relationships'
HANDLE_HEADER = '__FP_ROW_ID__'
HANDLE_RE = re.compile(r'FPROW_[0-9a-f]{32}\Z')
BLOCKED_TAGS = {'f', 'definedName', 'externalReference', 'hyperlink', 'drawing', 'legacyDrawing',
                'oleObject', 'control', 'dataValidation', 'conditionalFormatting',
                'webPublishItem', 'extLst', 'mergeCell'}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inspect_values_book(raw):
    """Read a simple visible values workbook; never copy source OOXML or styles."""
    if len(raw) > MAX_XLSX_BYTES:
        raise ValueError('workbook size')
    _inspect_package(raw)
    with ZipFile(BytesIO(raw)) as archive:
        for name in archive.namelist():
            if not PART.fullmatch(name):
                raise ValueError('unsupported workbook part')
            if not (name.startswith('xl/worksheets/') or name in (
                    'xl/workbook.xml', 'xl/_rels/workbook.xml.rels', '_rels/.rels')):
                continue
            for node in ElementTree.fromstring(archive.read(name)).iter():
                if node.tag.startswith('{'+WORKSHEET_NS+'}'):
                    kind = node.tag.rsplit('}', 1)[-1]
                    if kind in BLOCKED_TAGS:
                        raise ValueError('workbook embedded features')
                    if kind == 'sheet' and node.get('state', 'visible') != 'visible':
                        raise ValueError('hidden sheet')
                    if kind in ('row', 'col') and node.get('hidden', '0') not in ('0','false'):
                        raise ValueError('hidden rows or columns')
                if node.tag == '{'+REL_NS+'}Relationship':
                    if node.get('TargetMode', 'Internal') != 'Internal':
                        raise ValueError('external relationship')
    from openpyxl import load_workbook
    return load_workbook(BytesIO(raw), read_only=False, keep_links=False,
                         data_only=False, rich_text=False)


def check_grid(book):
    if not 0 < len(book.worksheets) <= MAX_SHEETS:
        raise ValueError('unsupported sheet count')
    total = 0
    for sheet in book.worksheets:
        total += sheet.max_row * sheet.max_column
        if total > MAX_GRID or sheet.sheet_state != 'visible' or RESERVED.search(sheet.title):
            raise ValueError('unsupported sheet layout')


def visible_cells(book):
    check_grid(book)
    for sheet in book.worksheets:
        for row in sheet:
            for cell in row:
                if cell.value is not None:
                    if cell.data_type in ('f','e') or cell.comment or cell.hyperlink:
                        raise ValueError('non-value cell')
                    yield sheet, cell


def substitute(text, slots, seen, fragments=None):
    chunks, offset = [], 0

    def unchanged(part):
        if fragments is not None:
            # Detect recognizable compatibility variants or a surviving job
            # or slot ID when a model clipped or rewrote the visible prefix.
            normalized = unicodedata.normalize('NFKC', part)
            if RESERVED.search(normalized) or any(
                digest_or_id.lower() in fragments for digest_or_id in HEX_FRAGMENT.findall(normalized)
            ):
                raise ValueError('modified token fragment')
        return part

    for match in RESERVED.finditer(text):
        if match.start() < offset:
            continue
        token = TOKEN_RE.match(text, match.start())
        if token is None or token.group() not in slots or token.group() in seen:
            raise ValueError('unissued, modified or repeated token')
        if fragments is not None and (
            (token.start() and re.match(r'[0-9A-Za-z_]',text[token.start()-1]))
            or (token.end() < len(text) and re.match(r'[0-9A-Za-z_]',text[token.end()]))
        ):
            raise ValueError('ambiguous token boundary')
        chunks.extend((unchanged(text[offset:match.start()]), slots[token.group()]))
        seen.add(token.group())
        offset = token.end()
    chunks.append(unchanged(text[offset:]))
    return ''.join(chunks)


def field_name(value):
    if not isinstance(value,str) or not value.strip() or value != value.strip() or RESERVED.search(value):
        raise ValueError('unique stable worksheet headers required')
    return value


def headers(sheet):
    labels = [field_name(cell.value) for cell in sheet[1]]
    if len({x.casefold() for x in labels}) != len(labels):
        raise ValueError('duplicate field labels')
    return labels


def mask_rows(raw):
    """Inspect the original masked artifact; do not open a key or map."""
    book = inspect_values_book(raw)
    try:
        check_grid(book)
        rows, row_ids = {}, set()
        has_token = False
        source_digest = digest(raw)
        sheet_fields = {sheet.title:headers(sheet) for sheet in book.worksheets}
        for sheet, cell in visible_cells(book):
            labels = sheet_fields[sheet.title]
            if HANDLE_HEADER.casefold() in (x.casefold() for x in labels):
                raise ValueError('reserved row handle header already exists')
            if cell.row == 1:
                continue
            if isinstance(cell.value,str) and TOKEN_RE.search(cell.value):
                has_token = True
            ref = (sheet.title,cell.row)
            if ref not in rows:
                material = json.dumps(['financial-privacy-xlsx-row-v1',source_digest,*ref],
                                      ensure_ascii=True,separators=(',',':')).encode('ascii')
                rows[ref] = 'FPROW_'+digest(material)[:32]
                row_ids.add(rows[ref])
        if not has_token or not rows or len(row_ids) != len(rows):
            raise ValueError('ambiguous or missing masked rows')
        return book, sheet_fields, rows, row_ids
    except Exception:
        book.close()
        raise


def prepare_xlsx(masked, mapping, output, reversible):
    if masked.suffix.lower() != '.xlsx' or output.suffix.lower() != '.xlsx':
        raise ValueError('only XLSX uses row handles')
    if output.exists() or output.is_symlink():
        raise ValueError('existing output')
    raw = reversible.read_regular(masked,MAX_XLSX_BYTES)
    def read_pair(path, limit, private=False):
        if path == masked and not private:
            if len(raw)>limit:
                raise ValueError('prepared workbook size')
            return raw
        if path == mapping and private:
            return reversible.read_regular(path,limit,private=True)
        raise ValueError('unexpected or conflicting pair paths')

    from types import SimpleNamespace
    pairs_to_slots([(masked,mapping)],'.xlsx',SimpleNamespace(
        read_regular=read_pair,decrypt_map_bytes=reversible.decrypt_map_bytes))
    source,fields,rows,_ = mask_rows(raw)
    try:
        from openpyxl import Workbook
        dest = Workbook()
        dest.remove(dest.active)
        for sheet in source.worksheets:
            out = dest.create_sheet(sheet.title)
            _set_output(out,1,len(fields[sheet.title])+1,HANDLE_HEADER)
        for sheet,cell in visible_cells(source):
            _set_output(dest[sheet.title],cell.row,cell.column,cell.value)
        for (name,row),token in rows.items():
            _set_output(dest[name],row,len(fields[name])+1,token)
        stream=BytesIO()
        dest.save(stream)
        if stream.tell()>MAX_XLSX_BYTES:
            raise ValueError('prepared workbook size')
        reversible.write_new(output,stream.getvalue())
        return {'state':'XLSX_REVIEW_REQUIRED','bound_rows':len(rows)}
    finally:
        source.close()


def pairs_to_slots(pairs, limit, reversible):
    from reversible_file import HEX, MAX_ARTIFACT, MAX_SOURCE, RECEIPT, XLSX_RECEIPT, XLSX_RESULT_RECEIPT, decode_receipt
    if not 0 < len(pairs) <= MAX_PAIRS:
        raise ValueError('pair count')
    slots, jobs, exact_pairs = {}, set(), []
    positions, row_ids = {}, set()
    total = 0
    for masked_path, sealed_path in pairs:
        kind = masked_path.suffix.lower()
        if kind != limit:
            raise ValueError('source/result format mismatch')
        masked = reversible.read_regular(masked_path, MAX_XLSX_BYTES if kind == '.xlsx' else MAX_TEXT_BYTES)
        sealed = reversible.read_regular(sealed_path, MAX_ARTIFACT, private=True)
        total += len(masked) + len(sealed)
        if total > MAX_TOTAL_PAIR_BYTES or not sealed.startswith(b'age-encryption.org/v1\n'):
            raise ValueError('encrypted pair bounds')
        receipt = decode_receipt(reversible.decrypt_map_bytes(sealed))
        if not isinstance(receipt, dict):
            raise ValueError('invalid map')
        fields = {'format','job','suffix','masked_sha256','slots'}
        result_only = kind == '.xlsx' and receipt.get('format') == XLSX_RESULT_RECEIPT
        expected_format = RECEIPT
        if result_only:
            expected_format = XLSX_RESULT_RECEIPT
        else:
            fields.add('original_sha256')
            if kind == '.xlsx':
                fields.add('original_workbook')
                expected_format = XLSX_RECEIPT
        declared = receipt.get('slots')
        job = receipt.get('job')
        if (set(receipt) != fields or not isinstance(job, str) or not HEX_32.fullmatch(job)
                or job in jobs or receipt['suffix'] != kind
                or receipt['format'] != expected_format
                or receipt['masked_sha256'] != digest(masked)
                or (not result_only and (not isinstance(receipt['original_sha256'],str)
                                         or not HEX.fullmatch(receipt['original_sha256'])))
                or not isinstance(declared,list) or not 0 < len(declared) <= MAX_SLOTS
                or len(slots) + len(declared) > MAX_SLOTS):
            raise ValueError('invalid or mismatched paired artifacts')
        jobs.add(job)
        local = {}
        source = masked.decode('utf-8') if kind == '.txt' else None
        previous_end = 0
        for item in declared:
            keys = {'token','original'} | ({'pos','replacement'} if kind == '.txt' else set())
            if not isinstance(item,dict) or set(item) != keys:
                raise ValueError('invalid slot fields')
            token, original = item['token'], item['original']
            match = TOKEN_RE.fullmatch(token) if isinstance(token,str) else None
            if (match is None or match[1] != job or token in local or token in slots
                    or not isinstance(original,str) or not original or '\0' in original
                    or len(original.encode('utf-8')) > MAX_SOURCE):
                raise ValueError('invalid slot values')
            if kind == '.txt':
                pos = item['pos']
                if (type(pos) is not int or pos < previous_end or item['replacement'] != token
                        or not source.startswith(token,pos)):
                    raise ValueError('invalid source token placement')
                previous_end = pos + len(token)
            local[token] = original
        # Check the selected original masked artifact contains exactly its
        # declared issued placeholders. A foreign or malformed token is a hold.
        verified = set()
        if kind == '.xlsx':
            book,fields,rows,issued_rows = mask_rows(masked)
            try:
                if row_ids.intersection(issued_rows):
                    raise ValueError('overlapping row handles')
                row_ids.update(issued_rows)
                for sheet,cell in visible_cells(book):
                    if isinstance(cell.value,str):
                        substitute(cell.value, local, verified)
                        for token in TOKEN_RE.finditer(cell.value):
                            if cell.row == 1:
                                raise ValueError('masked field labels unsupported')
                            positions[token.group()] = (rows[(sheet.title,cell.row)],fields[sheet.title][cell.column-1])
            finally:
                book.close()
        else:
            substitute(source, local, verified)
        if verified != set(local):
            raise ValueError('artifact slots incomplete')
        slots.update(local)
        exact_pairs.append((digest(masked), digest(sealed)))
    return slots, sorted(exact_pairs), positions, row_ids


# Edited results may be rendered by another application. The supported text
# format is plain UTF-8, not a document containing active destinations.
ACTIVE_CONTENT = re.compile(
    r'(?:\b[a-z][a-z0-9+.-]{1,20}://|\b(?:mailto|tel|javascript|data|file)\s*:'
    r'|\bwww\.|][ \t]*(?:\(|\[)|(?m:^\s*\[[^]\r\n]+\]:)'
    r'|</?[a-z!][^<>\r\n]*>|[a-z0-9-]+(?:\.[a-z0-9-]+)+[/?#])',
    re.IGNORECASE,
)

# A standalone versioned relative work path without URI delimiters; it
# cannot carry a restoration token, an encoded path, or link markup.
VERSIONED_PATH = re.compile(r'(?<!\S)[a-z][a-z0-9-]{0,63}\.v[0-9]{1,6}/[a-z0-9-]{1,64}(?:/[a-z0-9-]{1,64}){0,7}(?!\S)', re.ASCII)

class UnsafeResultText(ValueError):
    """Diagnose blocked content without reporting any URL, token or value."""

def check_plain_result(text):
    from html import unescape
    from urllib.parse import unquote
    normal = unicodedata.normalize('NFKC', unescape(text))
    normal = unquote(normal)
    # Whitelist raw ASCII only. Normalized/encoded forms still face the guard.
    normal = VERSIONED_PATH.sub(' ',normal) if text==normal else normal
    if ACTIVE_CONTENT.search(normal):
        raise UnsafeResultText('restricted edited result text')

def render_result(raw, kind, slots, emit, positions, row_ids, *, allow_omissions=False):
    seen = set()
    fragments = {piece for token in slots for piece in token.split('_')[1:3]}
    if kind == '.txt':
        source = raw.decode('utf-8')
        if not source.strip() or '\0' in source:
            raise ValueError('invalid UTF-8 note')
        check_plain_result(source)
        rendered = substitute(source, slots, seen, fragments)
        check_plain_result(rendered)
        data = rendered.encode('utf-8')
        if len(data) > MAX_RENDERED_TEXT:
            raise ValueError('rendered result bounds')
        return seen, data if emit else None, set()
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    source = inspect_values_book(raw)
    try:
        check_grid(source)
        dest = Workbook()
        dest.remove(dest.active)
        for sheet in source.worksheets:
            # Names are copied, not restored. Reject any placeholder-like name.
            substitute(sheet.title, {}, set(), fragments)
            dest.create_sheet(sheet.title)
        trackers, used_rows = {}, set()
        for sheet in source.worksheets:
            row_one = [cell.value for cell in sheet[1]]
            has_marker = any(isinstance(x,str) and x.casefold()==HANDLE_HEADER.casefold() for x in row_one)
            if not has_marker:
                trackers[sheet.title] = None
                continue
            labels = headers(sheet)
            marker = labels.index(HANDLE_HEADER)+1
            trackers[sheet.title] = (marker,labels)
            for r in range(2,sheet.max_row+1):
                ref = sheet.cell(r,marker).value
                if ref is None and not any(c.value is not None for c in sheet[r]):
                    continue
                if not isinstance(ref,str) or not HANDLE_RE.fullmatch(ref) or ref not in row_ids or ref in used_rows:
                    raise ValueError('unknown, missing or repeated row handle')
                used_rows.add(ref)
        if not allow_omissions and used_rows != row_ids:
            raise ValueError('the result does not contain every original row')
        restored_text = 0
        for sheet, cell in visible_cells(source):
            tracker = trackers[sheet.title]
            marker,labels = tracker if tracker else (None,None)
            if cell.column == marker:
                continue
            value = cell.value
            if isinstance(value, str):
                for token in TOKEN_RE.finditer(value):
                    if (tracker is None or cell.row == 1
                            or positions.get(token.group()) != (sheet.cell(cell.row,marker).value,labels[cell.column-1])):
                        raise ValueError('token row or field differs from original masked source')
                if HANDLE_RE.fullmatch(value):
                    raise ValueError('row handle outside its intended field')
                had_token = TOKEN_RE.search(value) is not None
                if had_token:
                    check_plain_result(value)
                value = substitute(value, slots, seen, fragments)
                if had_token:
                    check_plain_result(value)
                restored_text += len(value.encode('utf-8'))
                if restored_text > MAX_RENDERED_TEXT or ILLEGAL_CHARACTERS_RE.search(value):
                    raise ValueError('unsafe cell or result size')
            _set_output(dest[sheet.title], cell.row, cell.column - int(marker is not None and cell.column > marker), value)
        out = BytesIO()
        if emit:
            dest.save(out)
            if out.tell() > MAX_XLSX_BYTES:
                raise ValueError('rendered workbook bounds')
        return seen, out.getvalue() if emit else None, used_rows
    finally:
        source.close()


def run(result, pairs, reversible, *, expected=None, output=None, confirmed=False,
        allow_omissions=False):
    kind = result.suffix.lower()
    if kind not in ALLOWED or (output and output.suffix.lower() != kind):
        raise ValueError('unsupported result format')
    if output is not None and (not confirmed or not isinstance(expected,str) or not HEX_64.fullmatch(expected)):
        raise ValueError('explicit local approval required')
    raw = reversible.read_regular(result, MAX_XLSX_BYTES if kind == '.xlsx' else MAX_TEXT_BYTES)
    if kind == '.txt':
        check_plain_result(raw.decode('utf-8'))
    slots, exact_pairs, positions, row_ids = pairs_to_slots(pairs, kind, reversible)
    # The strict-v2 digest remains backward compatible. A strict plan cannot
    # be replayed with omissions allowed, nor the reverse.
    policy = 'financial-privacy-result-plan-v3-reviewed-omissions' if allow_omissions \
        else 'financial-privacy-result-plan-v2'
    serialized = json.dumps([policy, kind, digest(raw), exact_pairs],
                            separators=(',',':')).encode('ascii')
    approval = digest(serialized)
    if output is not None and not hmac.compare_digest(approval, expected):
        raise ValueError('result changed since approval')
    present, rendering, used_rows = render_result(
        raw, kind, slots, output is not None, positions, row_ids, allow_omissions=allow_omissions)
    if not present:
        raise ValueError('no issued tokens to restore')
    if not allow_omissions and present != slots.keys():
        # Omission is a failed plan, not consent to create an incomplete result.
        missing = len(slots) - len(present)
        if output is None and present:
            return {'state': 'BLOCKED_INCOMPLETE_RESULT', 'input_pairs': len(exact_pairs),
                    'matched_tokens': len(present), 'omitted_tokens': missing}
        raise ValueError('incomplete result')
    report = {
        'state': 'RESULT_PLAN_REVIEW_REQUIRED' if output is None else 'RESULT_RESTORED_LOCAL',
        'input_pairs': len(exact_pairs), 'matched_tokens': len(present),
        'omitted_tokens': len(slots) - len(present),
    }
    if allow_omissions:
        report['completion_policy'] = 'REVIEWED_OMISSIONS'
        if kind == '.xlsx':
            report['matched_rows'] = len(used_rows)
            report['omitted_rows'] = len(row_ids - used_rows)
    if output is None:
        report['approval_digest'] = approval
    else:
        reversible.write_new(output, rendering)
    return report
