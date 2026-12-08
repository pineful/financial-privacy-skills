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


def visible_cells(book):
    if not 0 < len(book.worksheets) <= MAX_SHEETS:
        raise ValueError('unsupported sheet count')
    total = 0
    for sheet in book.worksheets:
        total += sheet.max_row * sheet.max_column
        if total > MAX_GRID or sheet.sheet_state != 'visible' or RESERVED.search(sheet.title):
            raise ValueError('unsupported sheet layout')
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


def pairs_to_slots(pairs, limit, reversible):
    from reversible_file import HEX, MAX_ARTIFACT, MAX_SOURCE, RECEIPT, XLSX_RECEIPT
    if not 0 < len(pairs) <= MAX_PAIRS:
        raise ValueError('pair count')
    slots, jobs, exact_pairs = {}, set(), []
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
        receipt = json.loads(reversible.decrypt_map_bytes(sealed))
        if not isinstance(receipt, dict):
            raise ValueError('invalid map')
        fields = {'format','job','suffix','masked_sha256','original_sha256','slots'}
        if kind == '.xlsx':
            fields |= {'original_workbook'}
        declared = receipt.get('slots')
        job = receipt.get('job')
        if (set(receipt) != fields or not isinstance(job, str) or not HEX_32.fullmatch(job)
                or job in jobs or receipt['suffix'] != kind
                or receipt['format'] != (XLSX_RECEIPT if kind == '.xlsx' else RECEIPT)
                or receipt['masked_sha256'] != digest(masked)
                or not isinstance(receipt['original_sha256'],str) or not HEX.fullmatch(receipt['original_sha256'])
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
            book = inspect_values_book(masked)
            try:
                for _, cell in visible_cells(book):
                    if isinstance(cell.value,str):
                        substitute(cell.value, local, verified)
            finally:
                book.close()
        else:
            substitute(source, local, verified)
        if verified != set(local):
            raise ValueError('artifact slots incomplete')
        slots.update(local)
        exact_pairs.append((digest(masked), digest(sealed)))
    return slots, sorted(exact_pairs)


def render_result(raw, kind, slots, emit):
    seen = set()
    fragments = {piece for token in slots for piece in token.split('_')[1:3]}
    if kind == '.txt':
        source = raw.decode('utf-8')
        if not source.strip() or '\0' in source:
            raise ValueError('invalid UTF-8 note')
        data = substitute(source, slots, seen, fragments).encode('utf-8')
        if len(data) > MAX_RENDERED_TEXT:
            raise ValueError('rendered result bounds')
        return seen, data if emit else None
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    source = inspect_values_book(raw)
    try:
        dest = Workbook()
        dest.remove(dest.active)
        for sheet in source.worksheets:
            # Names are copied, not restored. Reject any placeholder-like name.
            substitute(sheet.title, {}, set(), fragments)
            dest.create_sheet(sheet.title)
        restored_text = 0
        for sheet, cell in visible_cells(source):
            value = cell.value
            if isinstance(value, str):
                value = substitute(value, slots, seen, fragments)
                restored_text += len(value.encode('utf-8'))
                if restored_text > MAX_RENDERED_TEXT or ILLEGAL_CHARACTERS_RE.search(value):
                    raise ValueError('unsafe cell or result size')
            _set_output(dest[sheet.title], cell.row, cell.column, value)
        out = BytesIO()
        if emit:
            dest.save(out)
            if out.tell() > MAX_XLSX_BYTES:
                raise ValueError('rendered workbook bounds')
        return seen, out.getvalue() if emit else None
    finally:
        source.close()


def run(result, pairs, reversible, *, expected=None, output=None, confirmed=False):
    kind = result.suffix.lower()
    if kind not in ALLOWED or (output and output.suffix.lower() != kind):
        raise ValueError('unsupported result format')
    if output is not None and (not confirmed or not isinstance(expected,str) or not HEX_64.fullmatch(expected)):
        raise ValueError('explicit local approval required')
    raw = reversible.read_regular(result, MAX_XLSX_BYTES if kind == '.xlsx' else MAX_TEXT_BYTES)
    slots, exact_pairs = pairs_to_slots(pairs, kind, reversible)
    serialized = json.dumps(['financial-privacy-result-plan-v1', kind, digest(raw), exact_pairs],
                            separators=(',',':')).encode('ascii')
    approval = digest(serialized)
    if output is not None and not hmac.compare_digest(approval, expected):
        raise ValueError('result changed since approval')
    present, rendering = render_result(raw, kind, slots, output is not None)
    if not present:
        raise ValueError('no approved tokens in the result')
    report = {
        'state': 'RESULT_PLAN_REVIEW_REQUIRED' if output is None else 'RESULT_RESTORED_LOCAL',
        'input_pairs': len(exact_pairs), 'matched_tokens': len(present),
        'omitted_tokens': len(slots) - len(present),
    }
    if output is None:
        report['approval_digest'] = approval
    else:
        reversible.write_new(output, rendering)
    return report
