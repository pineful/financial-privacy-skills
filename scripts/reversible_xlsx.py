"""Build a fresh, values-only local review workbook; never forward an input OOXML part."""

from datetime import date, datetime, time, timedelta
from io import BytesIO
import re
from xml.etree import ElementTree
from zipfile import ZipFile

from structured_review import field

MAX_ARCHIVE = 20 * 1024 * 1024
MAX_UNPACKED = 64 * 1024 * 1024
MAX_MEMBERS = 1024
MAX_GRID = 100_000
MAX_SHEETS = 40
# Excel may put generated XML in a .vml part (for example, legacy comments).
XML_EXTENSIONS = (".xml", ".rels", ".vml")
WORKBOOK_MIME = b"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
UNSAFE_XML = re.compile(rb"<!\s*(DOCTYPE|ENTITY)\b", re.IGNORECASE)
MERGED_XML = re.compile(rb"<(?:[^\s:<>/]+:)?mergeCell(?=[\s/>])")


def _inspect_package(raw):
    if len(raw) > MAX_ARCHIVE:
        raise ValueError("workbook archive limit")
    with ZipFile(BytesIO(raw)) as archive:
        info = archive.infolist()
        names = [x.filename for x in info]
        if (
            len(info) > MAX_MEMBERS
            or len({name.casefold() for name in names}) != len(names)
            or sum(x.file_size for x in info) > MAX_UNPACKED
            or any(x.flag_bits & 1 for x in info)
            or any(
                name.startswith("/") or "\\" in name or ".." in name.split("/") for name in names
            )
        ):
            raise ValueError("unsupported workbook package")
        if "[Content_Types].xml" not in names or "xl/workbook.xml" not in names:
            raise ValueError("workbook manifest missing")
        # Scan all members for XML declarations, not just .xml paths:
        # package relationships can point readers at a nonstandard suffix.
        for name in names:
            part = archive.read(name)
            if UNSAFE_XML.search(part.replace(b"\0", b"")):
                raise ValueError("unsupported workbook XML")
            if name.lower().endswith(XML_EXTENSIONS):
                part.decode("utf-8-sig")
                if b"\0" in part:
                    raise ValueError("unsupported workbook XML")
            # Reject before deserialization: a huge merge can cause an
            # unintended large allocation in an Excel reader.
            if MERGED_XML.search(part.replace(b"\0", b"")):
                raise ValueError("merged cells require a simple workbook")
        manifest = ElementTree.fromstring(archive.read("[Content_Types].xml"))
        if not any(
            node.get("PartName") == "/xl/workbook.xml"
            and node.get("ContentType") == WORKBOOK_MIME.decode("ascii")
            for node in manifest
        ) or any("vbaproject" in name.casefold() or "macrosheet" in name.casefold() for name in names):
            raise ValueError("unsupported workbook type")


def _label(value):
    return isinstance(value, str) and field(value) != "UNKNOWN"


def _sensitive(grid, layout, keep_amount=None, selective_notes=False):
    """Return compact-grid coordinates whose complete values should be masked."""
    selected = set()
    financial = lambda v: isinstance(v,str) and field(v) == 'FINANCIAL'
    def keep(key, value):
        if selective_notes and isinstance(key,str) and key.strip() and field(key)=='FREE_TEXT':
            return True  # Keep only for the independent cell-level scan.
        return keep_amount is not None and financial(key) and keep_amount(value)

    if layout == "pairs":
        return {
            (r, 1) for r, row in enumerate(grid)
            if len(row) == 2 and row[0] is not None and row[1] is not None and not keep(row[0],row[1])
        }
    if layout == "columns":
        # Explicit columns treats the first nonempty row as the header.
        first = next((r for r, row in enumerate(grid) if any(v is not None for v in row)), None)
        if first is not None:
            cols = [c for c, value in enumerate(grid[first]) if _label(value)]
            for r in range(first + 1, len(grid)):
                selected.update((r, c) for c in cols if not keep(grid[first][c],grid[r][c]))
        return selected

    # Automatic recognizes both roles when the layout is ambiguous: a
    # recognized label can designate a value on its right or the column
    # below it. Do not let a blank spacer row stop column protection.
    protected_columns = set()
    column_keys = {}
    first_columns = None
    for r, row in enumerate(grid):
        cols = [c for c, value in enumerate(row)
                if _label(value) and (first_columns is None or c not in first_columns)]
        selected.update((r, c) for c in protected_columns
                        if (c not in cols or (first_columns is not None and c in first_columns))
                        and not keep(column_keys.get(c),row[c]))
        repeated_pairs = len(cols) > 1 and all(
            c + 1 < len(row) and row[c + 1] is not None and not _label(row[c + 1])
            for c in cols
        )
        if first_columns is None and any(v is not None for v in row):
            # A header row with contiguous recognised labels can only describe
            # columns, not alternating key/value cells. A data cell spelling
            # '전화' or '금액' must not then escape by looking like a new label.
            first_columns = (set(cols) if any(c + 1 in cols for c in cols) else set())
        if len(cols) == 1 or repeated_pairs:
            for c in cols:
                if (c + 1 < len(row) and row[c + 1] is not None and not _label(row[c + 1])
                        and not keep(row[c],row[c+1])):
                    selected.add((r, c + 1))
        for c in cols:
            if c not in protected_columns or not financial(row[c]):
                column_keys[c]=row[c]
        protected_columns.update(cols)
    return selected


def _text(v):
    if isinstance(v, (datetime, date, time)):
        return v.isoformat()
    if isinstance(v, (str, int, float, bool, timedelta)):
        return str(v)
    raise ValueError("unsupported workbook cell type")


def _set_output(sheet, row, col, val):
    cell = sheet.cell(row=row, column=col, value=val)
    if isinstance(val, str):
        if len(val) > 32767:
            raise ValueError("review cell length limit")
        # openpyxl otherwise treats '=' and Excel error literals as active
        # types. All emitted strings, regardless of source, must remain text.
        cell.data_type = "s"


def project_xlsx(raw, mask_cell, *, layout="auto", redact_value=None, collect_values=None, keep_amount=None, selective_notes=False, with_coordinates=False):
    """Return new review workbook bytes. No formula, link, comment or styles are copied.

    Visible formula or merged cells, malformed packages and oversize input are
    held by raising ValueError. Hidden rows/columns/sheets are omitted. Output
    sheet names are generic. Caller must keep output local until human review.
    """
    if layout not in ("auto", "pairs", "columns"):
        raise ValueError("unsupported workbook layout")
    if redact_value is None:
        redact_value = lambda _: "[가림]"
    try:
        from openpyxl import Workbook, load_workbook
    except ImportError:
        raise ValueError("local Excel dependency unavailable") from None
    try:
        _inspect_package(raw)
        source = load_workbook(BytesIO(raw), read_only=False, data_only=False, keep_links=False, keep_vba=False, rich_text=False)
    except Exception as exc:
        if type(exc) is ValueError and exc.args == ("merged cells require a simple workbook",):
            raise ValueError("merged cells require a simple workbook") from None
        raise ValueError("unsupported workbook package") from None
    try:
        dest = Workbook()
        dest.remove(dest.active)
        total = 0
        prepared = []
        for sheet_no, sheet in enumerate(source.worksheets, 1):
            if sheet.sheet_state != "visible":
                continue
            if len(prepared) >= MAX_SHEETS or sheet.merged_cells.ranges:
                raise ValueError("unsupported visible workbook structure")
            total += sheet.max_row * sheet.max_column
            if total > MAX_GRID:
                raise ValueError("workbook grid limit")
            hidden_ranges = [(d.min, d.max) for d in sheet.column_dimensions.values() if d.hidden]
            cols = [
                c for c in range(1, sheet.max_column + 1)
                if not any(lo <= c <= hi for lo, hi in hidden_ranges)
            ]
            rows = [r for r in range(1, sheet.max_row + 1) if not (
                r in sheet.row_dimensions and sheet.row_dimensions[r].hidden
            )]
            grid = []
            for r in rows:
                row = []
                for c in cols:
                    cell = sheet.cell(r, c)
                    if cell.data_type == "f":
                        raise ValueError("visible formulas require a values-only source")
                    row.append(cell.value)
                grid.append(row)
            if layout == "pairs" and (len(cols) != 2 or any(row[0] is None and row[1] is not None for row in grid)):
                raise ValueError("ambiguous key-value layout")
            selected = _sensitive(grid, layout, keep_amount, selective_notes)
            prepared.append((grid,selected,sheet_no,rows,cols))
        if collect_values:
            # A repeated value outside its recognized field must still be masked.
            # Conservative: do not use arbitrary other sources such as hidden cells.
            collect_values(_text(grid[r][c]) for grid, selected, *_ in prepared
                           for r,c in selected if grid[r][c] is not None)
        for grid,selected,sheet_no,rows,cols in prepared:
            out = dest.create_sheet(f"Sheet{len(dest.worksheets)+1}")
            for r, row in enumerate(grid):
                for c, val in enumerate(row):
                    if val is None:
                        continue
                    original = _text(val)
                    if (r,c) in selected:
                        transformed = redact_value(original)
                    elif with_coordinates:
                        transformed = mask_cell(original,(sheet_no,rows[r],cols[c]))
                    else:
                        transformed = mask_cell(original)
                    if not isinstance(transformed, str):
                        raise ValueError("invalid masking callback result")
                    if (r, c) in selected or isinstance(val, str) or transformed != original:
                        val = transformed
                    _set_output(out, r + 1, c + 1, val)
        if not dest.worksheets:
            raise ValueError("no visible worksheets")
        result = BytesIO()
        dest.save(result)
        return result.getvalue()
    finally:
        source.close()
