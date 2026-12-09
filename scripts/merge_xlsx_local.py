"""Deterministically append simple tables by header name on the user's PC."""
import argparse
from io import BytesIO
import json
from pathlib import Path
import sys
import zipfile

from reversible_file import MAX_WORKBOOK, read_regular, write_new
from reversible_xlsx import MAX_GRID, _inspect_package, _set_output

MAX_FILES = 50


def visible_single_grid(raw):
    from openpyxl import load_workbook
    _inspect_package(raw)
    with zipfile.ZipFile(BytesIO(raw)) as zf:
        if any(n.casefold().startswith('xl/externallinks/') for n in zf.namelist()):
            raise ValueError('external workbook links')
    book = load_workbook(BytesIO(raw), data_only=False, keep_links=False)
    try:
        if len(book.worksheets) != 1 or len(book.sheetnames) != 1:
            raise ValueError('one worksheet required')
        sheet = book.worksheets[0]
        if (sheet.sheet_state != 'visible' or sheet.merged_cells.ranges
                or any(d.hidden for d in sheet.row_dimensions.values())
                or any(d.hidden for d in sheet.column_dimensions.values())
                or sheet.max_row * sheet.max_column > MAX_GRID):
            raise ValueError('unsupported sheet structure')
        rows = []
        for row in sheet.iter_rows():
            if any(c.data_type in ('f', 'e') for c in row):
                raise ValueError('formulas and errors must be resolved locally first')
            rows.append([c.value for c in row])
        if not rows:
            raise ValueError('header is missing')
        header = rows.pop(0)
        while header and header[-1] is None:
            header.pop()
        if (not header or any(type(x) is not str or not x.strip() for x in header)
                or len(set(header)) != len(header)
                or any(any(x is not None for x in row[len(header):]) for row in rows)):
            raise ValueError('ambiguous headers')
        return header,[row[:len(header)] for row in rows if any(v is not None for v in row)]
    finally:
        book.close()


def merge(folder, output):
    from openpyxl import Workbook
    if sys.platform == 'win32':
        from windows_local_security import require_local
        folder,output = require_local(folder),require_local(output)
    if (not folder.is_absolute() or not output.is_absolute() or folder.is_symlink()
            or output.suffix.casefold() != '.xlsx' or output.exists() or output.is_symlink()):
        raise ValueError('invalid local paths or existing output')
    files = []
    for p in folder.iterdir():
        if p.suffix.casefold() == '.xlsx' and not p.name.startswith('~$'):
            files.append(p)
            if len(files) > MAX_FILES:
                raise ValueError('too many input files')
    if not files:
        raise ValueError('no input files')
    files.sort(key=lambda p: (p.name.casefold(),p.name))
    workbook = Workbook()
    dest = workbook.active
    order = None
    rownum = 1
    for path in files:
        if path.is_symlink():
            raise ValueError('symlink input')
        header,rows = visible_single_grid(read_regular(path,MAX_WORKBOOK))
        if order is None:
            order = header
            for c,name in enumerate(order,1):
                _set_output(dest,1,c,name)
        if set(header) != set(order):
            raise ValueError('header sets differ')
        if (rownum + len(rows)) * len(order) > MAX_GRID:
            raise ValueError('result grid limit')
        col = [header.index(name) for name in order]
        for row in rows:
            rownum += 1
            for i,c in enumerate(col,1):
                if row[c] is not None:
                    _set_output(dest,rownum,i,row[c])
    result = BytesIO()
    workbook.save(result)
    write_new(output,result.getvalue())
    return {'state':'MERGED_LOCAL','files':len(files),'rows':rownum-1,'columns':len(order)}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    try:
        result=merge(a.folder,a.output)
    except Exception:
        print('BLOCKED: verify local paths, single-sheet values, and matching headers.',file=sys.stderr)
        return 2
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    sys.exit(main())
