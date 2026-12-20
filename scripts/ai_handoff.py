"""Local, transport-neutral handoff for an explicitly selected AI workbook task.

Only the approved bytes reach the caller's receiver. This module never calls a
provider, opens an original/mapping, or substitutes a local workbook operation.
The prototype supports full, value-preserving header alignment only.
"""
from dataclasses import dataclass
from hashlib import sha256
from hmac import compare_digest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import re

from result_rehydration import (
    HANDLE_HEADER, HANDLE_RE, TOKEN_RE, check_grid, headers,
    pairs_to_slots, prepare_xlsx,
    inspect_values_book, visible_cells,
)
from reversible_xlsx import _set_output
from ko_text_review import uncertain_customer_name_spans
from identity_residual_review import identity_plan, require_covered
from outbound_guard import require_outbound_clear


MAX_BYTES = 1024 * 1024
MAX_ROWS = 5000
PROVIDER_ID = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,99}\Z')


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True,
                      allow_nan=False).encode('utf-8')


def _unique(items):
    obj = {}
    for k, v in items:
        if k in obj:
            raise ValueError('duplicate JSON field')
        obj[k] = v
    return obj


@dataclass(frozen=True)
class Handoff:
    outbound: bytes
    approval_digest: str


def prepare_pairs(prompt, destination, pairs, approved_fields):
    """Verify real encrypted pairs first; expose only the new reviewed bundle."""
    import reversible_file as local
    _, _, positions, row_ids = pairs_to_slots(pairs, ".xlsx", local)
    with TemporaryDirectory(prefix="privacy-local-review-") as tmp:
        prepared = []
        for idx, (masked, mapping) in enumerate(pairs):
            target = Path(tmp) / f"{idx}.xlsx"
            prepare_xlsx(masked, mapping, target, local)
            prepared.append(local.read_regular(target, 5 * MAX_BYTES))
        return _prepare(prompt, destination, prepared, approved_fields, positions, row_ids)


def _prepare(prompt, destination, masked_books, approved_fields, positions, row_ids):
    """Stage data after masking, not raw XLSX. Nothing is sent by this call.

    'approved_fields' is a local schema, column label -> literal allowed values.
    Every other nonblank cell must be a complete token; partial redact previews
    fail closed. The prompt must already be masked and is part of exact review.
    """
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt.encode('utf-8')) > 8192:
        raise ValueError('invalid reviewed prompt')
    if not isinstance(destination, str) or not PROVIDER_ID.fullmatch(destination):
        raise ValueError('invalid chosen AI destination')
    if not 1 <= len(masked_books) <= 16:
        raise ValueError('unsupported input count')
    if (not approved_fields or len(approved_fields) > 24
            or any(not isinstance(k, str) or not k or len(k) > 64 or k == HANDLE_HEADER
                   for k in approved_fields)
            or any(not isinstance(v, (tuple, frozenset)) or len(v) > 100
                   or any(type(z) not in (str, int, bool) for z in v)
                   for v in approved_fields.values())):
        raise ValueError('invalid local field policy')

    books, row_seen, token_seen = [], set(), set()
    for raw in masked_books:
        wb = inspect_values_book(raw)
        try:
            check_grid(wb)
            if len(wb.worksheets) != 1:
                raise ValueError('requires one visible sheet')
            # Fully inspect first so formula/hidden structures never reach the receiver.
            for _ in visible_cells(wb):
                pass
            ws = wb.active
            fields = headers(ws)
            if set(fields) != {HANDLE_HEADER, *approved_fields}:
                raise ValueError('unapproved workbook columns')
            table = []
            for vals in ws.iter_rows(min_row=2, values_only=True):
                if all(v is None for v in vals):
                    continue
                row = dict(zip(fields, vals, strict=True))
                ref = row[HANDLE_HEADER]
                if not isinstance(ref, str) or not HANDLE_RE.fullmatch(ref) or ref not in row_ids or ref in row_seen:
                    raise ValueError('invalid or duplicate row identity')
                row_seen.add(ref)
                if len(row_seen) > MAX_ROWS:
                    raise ValueError('row limit exceeded')
                for column, allowed in approved_fields.items():
                    val = row[column]
                    if isinstance(val, str) and TOKEN_RE.fullmatch(val):
                        if positions.get(val) != (ref, column) or val in token_seen:
                            raise ValueError('unknown, misplaced or duplicate token')
                        token_seen.add(val)
                    elif val is not None and not any(type(val) is type(x) and val == x for x in allowed):
                        raise ValueError('data not covered by approved field policy')
                table.append(row)
            if not table:
                raise ValueError('empty workbook')
            books.append({'columns': fields, 'rows': table})
        finally:
            wb.close()
    if not token_seen or token_seen != positions.keys() or row_seen != row_ids:
        raise ValueError('masked workbook changed during staging')
    outbound = _json({'profile': 'xlsx-header-alignment-v1', 'destination': destination,
                      'prompt': prompt, 'books': books})
    if len(outbound) > MAX_BYTES:
        raise ValueError('request exceeds inline size; not sent')
    return Handoff(outbound, sha256(outbound).hexdigest())


def review_customer_spans(handoff):
    """Local-only coordinates in the exact staged prompt (code points)."""
    return uncertain_customer_name_spans(json.loads(handoff.outbound)['prompt'])


@dataclass(frozen=True)
class IdentityPromptReview:
    """Exact staged-byte binding, not consent to send or a workbook waiver."""
    digest: str
    groups: tuple


def review_identity_spans(handoff):
    """Expose coordinates only; a trusted local caller must confirm them."""
    if type(handoff.outbound) is not bytes:
        raise ValueError('outbound request must be immutable bytes')
    prompt = json.loads(handoff.outbound, object_pairs_hook=_unique)['prompt']
    return IdentityPromptReview(sha256(handoff.outbound).hexdigest(),
                                identity_plan(prompt).reviewable)


def dispatch(handoff, approved_digest, active_destination, send, *, full_input_byte_limit,
             reviewed_business_spans=(), reviewed_identity=None):
    """Call the configured receiver once, after exact-destination/byte review.

    Receiver contract: a single message path receiving these bytes; no file ID
    upload, source filesystem reference, or automatic retry. Provider limits
    must also be enforced by that adapter before it makes an external request.
    """
    if (type(handoff.outbound) is not bytes
            or type(full_input_byte_limit) is not int or not 0 < full_input_byte_limit <= MAX_BYTES
            or len(handoff.outbound) > full_input_byte_limit):
        raise ValueError('AI adapter cannot accept the whole request')
    actual = sha256(handoff.outbound).hexdigest()
    if (not isinstance(approved_digest, str) or
            not compare_digest(actual, handoff.approval_digest) or
            not compare_digest(actual, approved_digest)):
        raise ValueError('outbound bytes not approved')
    request = json.loads(handoff.outbound, object_pairs_hook=_unique)
    if request['destination'] != active_destination:
        raise ValueError('AI destination changed')
    prompt = request['prompt']
    findings = identity_plan(prompt)
    require_covered(prompt, required=findings.explicit | findings.shaped)
    expected = IdentityPromptReview(actual, findings.reviewable)
    if (findings.reviewable or reviewed_identity is not None) and (
            type(reviewed_identity) is not IdentityPromptReview or reviewed_identity != expected):
        require_covered(prompt, required=(span for pair in findings.reviewable for span in pair))
        raise ValueError('identity review does not match outbound request')
    require_outbound_clear(request, reviewed_prompt_groups=findings.reviewable)
    # Review is independent from byte approval. Derive it again from what
    # will actually be sent, never from an exit code or a stale mask receipt.
    # The trusted local reviewer can attest exact positions as business terms.
    pending = review_customer_spans(handoff)
    if (type(reviewed_business_spans) is not tuple
            or any(type(s) is not tuple or len(s) != 2 or any(type(i) is not int for i in s)
                   for s in reviewed_business_spans)
            or pending != reviewed_business_spans):
        raise ValueError('unresolved customer label in outbound prompt')
    return send(handoff.outbound)


def verify_response(handoff, raw):
    """Verify the receiver's row/column values without computing its result.

    A missing, modified or duplicated row is a hold, not partial success.
    Produce a local token-only XLSX from the verified AI output, suitable for the
    repository's existing plan-result / restore-result pair.
    """
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        raise ValueError('invalid result bytes')
    inbound = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(inbound, dict) or set(inbound) != {'columns', 'rows'}:
        raise ValueError('unexpected result structure')
    columns, rows = inbound['columns'], inbound['rows']
    request = json.loads(handoff.outbound)
    expected_fields = set(request['books'][0]['columns'])
    if (not isinstance(columns, list) or not all(isinstance(x, str) for x in columns)
            or set(columns) != expected_fields or len(columns) != len(expected_fields)
            or not isinstance(rows, list)):
        raise ValueError('result columns or rows invalid')
    source = {row[HANDLE_HEADER]: _json(row) for book in request['books'] for row in book['rows']}
    if len(rows) != len(source):
        raise ValueError('result does not contain every original row')
    for row in rows:
        if not isinstance(row, dict) or set(row) != expected_fields:
            raise ValueError('unexpected fields in result row')
        ref = row[HANDLE_HEADER]
        if not isinstance(ref, str) or source.pop(ref, None) != _json(row):
            raise ValueError('missing, duplicate or changed result row')
    if source:
        raise ValueError('result does not contain every original row')
    from openpyxl import Workbook
    book = Workbook()
    try:
        sheet = book.active
        for index, column in enumerate(columns, 1):
            _set_output(sheet, 1, index, column)
        for number, row in enumerate(rows, 2):
            for index, column in enumerate(columns, 1):
                _set_output(sheet, number, index, row[column])
        stream = BytesIO()
        book.save(stream)
        return stream.getvalue()
    finally:
        book.close()
