"""Independent local guard: a labelled ID must not leave a plausible fragment."""
from bisect import bisect_right
import re


class UnresolvedIdentity(ValueError):
    """Only integer coordinates are retained; never keep the matching text."""

    def __init__(self, line, column, cell=None):
        super().__init__('unresolved identity fragment')
        self.line, self.column, self.cell = line, column, cell


# Identify the *record*, not its front/back vocabulary or formatting. Do not
# match words such as 주민등록증; they do not establish a numeric field.
H = r'[^\S\r\n]'
RECORD = re.compile(
    rf'(?<!\w)(?:(?:주민{H}*등록(?:{H}*번호)?|주민{H}*번호|'
    rf'외국인{H}*(?:등록{H}*)?번호|실명{H}*번호)|(?ai:RRN))'
    rf'(?:[은는이가을를])?(?=\W|$)|(?<!\w)주민(?={H}*[:：=])')
# A new owner must be evidenced by a field delimiter or by another identifier
# label. There is no list of acceptable notes, brackets or positional phrases.
FOREIGN = re.compile(
    rf'(?<!\w)(?:(?:계좌|카드|전화|휴대폰|연락처|사번|송장|금액|금리|잔액|'
    rf'사업자|법인|회원|가맹점|고객|쿠폰|문서|접수|문의|대기|거래|주문|여권)'
    rf'(?:{H}*등록)?(?:{H}*(?:번호|식별자))?|'
    rf'(?ai:account|card|phone|employee{H}+id|order{H}+id))'
    rf'(?=(?:[은는이가])?(?:\W|$))')
FRAGMENT = re.compile(
    r'(?<![A-Za-z_\d*●•])(?:[\d*xX●•]{13}|[\d*xX●•]{6,7})(?![A-Za-z_\d*●•])')
FIELD_START = re.compile(r'''[\s\[({（【"'|｜,，;；/·-]*''')
FIELD_END = re.compile(rf'(?:[은는이가])?{H}*[:：=|｜)）\]】]')
DIRECTIONAL_FIELD = re.compile(rf'(?:[은는이가])?{H}+(?:앞|뒤|뒷|마지막|끝|\d|(?ai:front|back|last)\b)')


def _external_field(text, start, end):
    for m in FOREIGN.finditer(text, start, end):
        # Only positively recognized other field types close the scope.
        # Unknown titles must not become a way to allow an uncovered value.
        label = m[0]
        before = text[max(start,m.start()-5):m.start()]
        if (label.endswith(('번호','식별자')) or FIELD_END.match(text,m.end(),end)
                or DIRECTIONAL_FIELD.match(text,m.end(),end)
                or (before and not before.isspace() and FIELD_START.fullmatch(before))):
            return m.start()
    return end


def candidate_fragments(text):
    """Yield codepoint spans in the same record and one adjacent nonempty line."""
    starts = [0, *(m.end() for m in re.finditer(r'\r\n|\n|\r',text)), len(text)]
    active = list(RECORD.finditer(text))
    for i,m in enumerate(active):
        row = bisect_right(starts, m.start()) - 1
        end = starts[row+1]
        if row+2 < len(starts) and text[end:starts[row+2]].strip():
            end = starts[row+2]
        if i+1 < len(active):
            end = min(end,active[i+1].start())
        end = _external_field(text,m.end(),end)
        for f in FRAGMENT.finditer(text,m.end(),end):
            if any(c.isdecimal() for c in f[0]):
                yield f.span()


def require_covered(text, masks=(), cell=None):
    """Reject a raw fragment lacking complete coverage before writing/sending."""
    spans = iter(masks)
    covering = next(spans,None)
    for a,b in candidate_fragments(text):
        cursor = a
        while covering is not None and covering[0] <= cursor:
            cursor = max(cursor,covering[1])
            if cursor >= b:
                break
            covering = next(spans,None)
        if cursor < b:
            lines = re.split(r'\r\n|\r|\n', text[:a])
            raise UnresolvedIdentity(len(lines),len(lines[-1])+1,cell)
