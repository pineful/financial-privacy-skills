"""Prepare only fixed-schema facts or opaque XLSX row handles, with no network calls.

The optional remote step is manual; these commands never send or accept commands.
"""
import hashlib
import io
import json
from pathlib import Path
import re
import secrets
import sys

from document_preview import inspect, STATUS, TIMES
from local_no_egress import SafeArguments
from merge_xlsx_local import visible_single_grid
from result_rehydration import inspect_values_book, visible_cells
from reversible_file import MAX_WORKBOOK, read_regular, write_new
from reversible_xlsx import MAX_GRID, _set_output

MAX_JSON = 4_000_000
ROW = re.compile(r'R[0-9a-f]{24}\Z')
HEX = re.compile(r'[0-9a-f]{64}\Z')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(',', ':'))+'\n').encode('ascii')


def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError('duplicate JSON key')
        result[k] = v
    return result


def read_json(path, *, private=False):
    raw = read_regular(path, MAX_JSON, private=private)
    return raw, json.loads(raw.decode('utf-8'), object_pairs_hook=unique)


def normalized_path(path, suffix=None):
    if not path.is_absolute() or path.is_symlink() or (suffix and path.suffix.lower() != suffix):
        raise ValueError('explicit local path required')
    if sys.platform == 'win32':
        from windows_local_security import require_local
        path = require_local(path)
    return path


def load_grid(source):
    raw = read_regular(normalized_path(source, '.xlsx'), MAX_WORKBOOK)
    # Unlike the ordinary preview, do not silently drop unsupported OOXML parts.
    book = inspect_values_book(raw)
    try:
        sum(1 for _ in visible_cells(book))
    finally:
        book.close()
    header, rows = visible_single_grid(raw)
    if not rows or len(rows) * len(header) > MAX_GRID or len({v.casefold() for v in header}) != len(header):
        raise ValueError('ambiguous table')
    return raw, header, rows


def row_request(source, public, receipt):
    public, receipt = (normalized_path(p, '.json') for p in (public, receipt))
    if (public == receipt or receipt.exists() or public.exists()
            or not receipt.parent.is_dir() or not public.parent.is_dir()):
        raise ValueError('new, separate local files required')
    raw, _, rows = load_grid(source)
    ids = [f'R{secrets.token_hex(12)}' for _ in rows]
    if len(set(ids)) != len(ids):
        raise ValueError('row collision')
    request = encode({'schema':'financial-privacy-row-order-v1','row_ids':ids})
    # No cells, file names, source fingerprint, timestamps or key in public bytes.
    mapping = encode({'schema':'financial-privacy-local-order-v1','source_sha256':sha(raw),
                      'request_sha256':sha(request),'row_ids':ids})
    if max(len(mapping),len(request)) > MAX_JSON:
        raise ValueError('row plan size')
    write_new(receipt,mapping)
    # If publishing the request locally fails, leave the receipt private for diagnosis.
    write_new(public,request)
    return {'state':'OUTBOUND_REVIEW_REQUIRED','rows':len(ids),'sha256':sha(request),
            'payload_bytes':len(request)}


def order(source, receipt, result, output=None, approval=None):
    raw, header, rows = load_grid(source)
    record, meta = read_json(normalized_path(receipt,'.json'),private=True)
    response, answer = read_json(normalized_path(result,'.json'))
    if (not isinstance(meta, dict) or set(meta) != {'schema','source_sha256','request_sha256','row_ids'}
            or meta['schema'] != 'financial-privacy-local-order-v1' or meta['source_sha256'] != sha(raw)
            or not isinstance(meta['row_ids'],list) or len(meta['row_ids']) != len(rows)
            or any(not isinstance(v,str) or not ROW.fullmatch(v) for v in meta['row_ids'])):
        raise ValueError('wrong or modified source / receipts')
    ids = meta['row_ids']
    if (len(ids) != len(set(ids)) or meta['request_sha256'] !=
            sha(encode({'schema':'financial-privacy-row-order-v1','row_ids':ids}))):
        raise ValueError('receipt invalid')
    if (not isinstance(answer,dict) or set(answer) != {'row_ids'} or not isinstance(answer['row_ids'],list)
            or len(answer['row_ids']) != len(ids) or any(not isinstance(v,str) or not ROW.fullmatch(v)
                                                     for v in answer['row_ids'])
            or set(answer['row_ids']) != set(ids)):
        raise ValueError('invalid, repeated, missing or foreign row handles')
    digest = sha(encode(['financial-privacy-apply-order-v1',sha(raw), sha(record), sha(response)]))
    if output is None:
        return {'state':'LOCAL_ORDER_REVIEW_REQUIRED','rows':len(ids),'approval_digest':digest}
    if not isinstance(approval,str) or not HEX.fullmatch(approval) or approval != digest:
        raise ValueError('exact plan approval required')
    output = normalized_path(output,'.xlsx')
    from openpyxl import Workbook
    dest = Workbook()
    lookup = dict(zip(ids,rows))
    for r, row in enumerate([header]+[lookup[i] for i in answer['row_ids']],1):
        for c,v in enumerate(row,1):
            if v is not None:
                _set_output(dest.active,r,c,v)
    stream = io.BytesIO()
    dest.save(stream)
    data = stream.getvalue()
    if len(data) > MAX_WORKBOOK:
        raise ValueError('output size')
    write_new(output,data)
    return {'state':'ORDER_APPLIED_LOCALLY','rows':len(ids)}


def form(source, output):
    source = normalized_path(source)
    if source.suffix.lower() not in {'.txt','.md','.json','.xml'}:
        raise ValueError('unsupported fixed form format')
    facts = inspect(source)
    if (not isinstance(facts,dict) or set(facts) != {'status','next_business_day_time'}
            or facts['status'] not in STATUS.values() or facts['next_business_day_time'] not in TIMES.values()):
        raise ValueError('unexpected facts')
    raw = encode({'schema':'financial-privacy-fixed-form-v1',**facts})
    write_new(normalized_path(output,'.json'),raw)
    return {'state':'OUTBOUND_REVIEW_REQUIRED','payload_bytes':len(raw),'sha256':sha(raw)}


def main():
    p = SafeArguments(description=__doc__)
    modes = p.add_subparsers(dest='cmd',required=True)
    for action in ('prepare-form','prepare-order','plan-order','apply-order'):
        m = modes.add_parser(action)
        m.add_argument('source',type=Path)
        if action in ('prepare-form','prepare-order','apply-order'):
            m.add_argument('--output',type=Path,required=True)
        if action != 'prepare-form':
            m.add_argument('--local-receipt',type=Path,required=True)
        if action in ('plan-order','apply-order'):
            m.add_argument('--result',type=Path,required=True)
        if action == 'apply-order':
            m.add_argument('--approval-digest',required=True)
    a = p.parse_args()
    try:
        if a.cmd == 'prepare-form':
            value = form(a.source,a.output)
        elif a.cmd == 'prepare-order':
            value = row_request(a.source,a.output,a.local_receipt)
        else:
            value = order(a.source,a.local_receipt,a.result,getattr(a,'output',None),
                          getattr(a,'approval_digest',None))
    except Exception:
        print('BLOCKED: unsupported input, invalid projection or incomplete data.',file=sys.stderr)
        return 2
    print(json.dumps(value))
    return 0


if __name__ == '__main__':
    sys.exit(main())
