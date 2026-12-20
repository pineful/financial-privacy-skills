"""Local residual ID guard: separate record evidence, shape and field ownership."""
from bisect import bisect_right
from dataclasses import dataclass
import re
import unicodedata

from birth_column import LIST_MARKER, MARKER_ONLY, birth_cells, birth_scan
from identity_date import birth_shape_for_new_inference, date_shape, LONG_FORM
from outbound_guard import identity_shape_groups


class UnresolvedIdentity(ValueError):
    """Only integer coordinates are retained; never keep the matching text."""

    def __init__(self, line, column, cell=None):
        super().__init__('unresolved identity fragment')
        self.line, self.column, self.cell = line, column, cell


# Width compatibility only for scanning: one code point in, one code point
# out. Never rewrite the source or alter offsets of replacement/restore spans.
WIDTH = {cp: cp - 0xFEE0 for cp in range(0xFF01, 0xFF5F)}
WIDTH[0x3000] = 0x20
H = r'[^\S\r\n]'
# Semantic families, rather than a list of complete label spellings. Abbreviations
# are inherently lexical. Weak mentions (registration certificates, for example)
# do not by themselves establish a numeric identifier record.
ID_ROOT = rf'(?:주민(?:{H}*등록(?:{H}*상)?|{H}*증)?|외국인(?:{H}*등록)?|신분(?:{H}*증)?|(?:실명|신원)(?:{H}*확인)?|개인{H}*식별)'
ID_HEAD = rf'{ID_ROOT}{H}*(?:번{H}*호|[#＃]|(?ai:id|no\.?|number))'
# All consumers derive positional vocabulary from these two families.
# A numeral is a width only for the correct side and before a field noun.
FRONT_WORD = r'(?:앞|첫|전반|(?ai:front)\b)'
BACK_WORD = r'(?:뒤|뒷|끝|마지막|나머지|후반|(?ai:back|last)\b)'
POSITION_FIELD = r'(?:자리|번호|부분)'
POSITION_NOUN = rf'(?:{POSITION_FIELD}|단|쪽)'
POSITION_COUNT_FIELD = rf'(?:{POSITION_FIELD}|(?ai:digits?|numbers?))'
FIELD_PARTICLE = r'(?:에서|으로|은|는|이|가|을|를|의|로)'


def _position(word, width):
    counted = rf'{H}*(?:{width}){H}*{POSITION_COUNT_FIELD}'
    # "뒤쪽 번호" is a position plus a field, not an arbitrary suffix;
    # only one grammatical particle can follow the complete position.
    uncounted = rf'{H}*{POSITION_NOUN}(?:{H}*{POSITION_FIELD})?'
    return rf'(?<!\w){word}(?:(?:{counted}|{uncounted}){FIELD_PARTICLE}?)?(?=\W|$)'


FRONT_POSITION = _position(FRONT_WORD, '6|여섯|(?ai:six)')
BACK_POSITION = _position(BACK_WORD, '7|일곱|(?ai:seven)')
POSITION_DECORATION = rf'''(?:{H}|[\[\]{{}}()“”"'「」【】:：=|｜*_,.;-])*'''
STRONG_PAIR = rf'(?:생년(?:월일)?|생일)(?=[^\r\n]{{0,128}}(?:성별{H}*코드|(?=뒷){BACK_WORD}{H}*(?:번호|자리)))'
RECORD = re.compile(
    rf'(?<!\w)(?:{ID_HEAD}|주민{H}*등록|주번|(?ai:RRN|SSN|resident{H}+(?:id|no\.?|number)|social{H}+security(?:{H}+number)?))'
    rf'(?:[은는이가을를])?(?=\W|$)|(?<!\w)주민(?={H}*[:：=]|{H}+[\d공영일이삼사오육칠팔구])|(?<!\w){STRONG_PAIR}')
# Only explicit field evidence classifies a different owner. Bare "고객" is
# never another numeric field; an actual "고객번호" still is.
OTHER = re.compile(
    rf'(?<!\w)(?:(?:계좌|카드|전화|휴대폰|연락처|사번|송장|사업자|법인|회원|가맹점|쿠폰|문서|접수|문의|대기|거래|주문|여권)'
    rf'(?:{H}*등록)?(?:{H}*(?:번호|식별자))?|고객{H}*(?:식별{H}*)?번호|'
    rf'(?ai:account|card|phone|employee{H}+id|order{H}+id))(?=(?:[은는이가])?(?:\W|$))')
TYPED = re.compile(
    rf'(?<!\w)(?:(?P<money>금액|잔액|수수료|예금|대출금|이체{H}*한도|'
    rf'(?:입금|출금|납부|결제|송금){H}*(?:금|한도))|'
    rf'(?P<time>시각|시간|타임스탬프|(?:상담|업무|수업|회의){H}*(?:시작|종료))|(?P<date>(?:계약|접수|처리|거래|결제|발행|방문|예약|개설){H}*(?:일자|일))|'
    rf'(?P<count>(?:처리|접수|집계|대상|누적|총){H}*건수)|'
    rf'(?P<code>(?:지점|영업점|부서|기관|상품){H}*코드|(?:조회|승인|사원|직원){H}*번호))'
    rf'(?:[은는이가])?{H}*[:：=|｜]?{H}*$')
UNIT = re.compile(
    rf'{H}*(?:(?P<money>원|(?ai:KRW))|(?P<count_unit>건))'
    r'(?=$|[^\w]|(?:으로|부터|까지|이며|이고|입니다|[은는이가을를도만과와에로])(?=$|[^\w]))')
# A continuation can inherit an explicitly labelled field across a single
# physical line break, never across a blank line, heading, or intervening field.
OWNER_CONTINUATION = re.compile(
    rf'[ \t)\]】」,;]*\r?\n{H}*(?:[-*•|]{H}*)?{BACK_POSITION}')
OTHER_START = re.compile(r'''[\s\[({（【"'|｜,，;；/·-]*''')
OWNER_TAIL = re.compile(rf'(?:[은는이가])?{H}*(?:[:：=|｜)）\]】]|(?:앞|뒤|뒷|마지막|끝)|\d|(?ai:front|back|last)\b)')
KOREAN_DIGITS = dict(zip('공일이삼사오육칠팔구영','01234567890'))
IGNORABLE = r'[\u00ad\u200b-\u200d\u2060\ufeff]'
ASCII_CHUNK = rf'(?<![A-Za-z\d*●•])[\d*xX●•](?:{IGNORABLE}*[\d*xX●•])*(?![A-Za-z\d*●•])'
MIXED_DIGIT = r'[공영일이삼사오육칠팔구\d*xX●•]'
MIXED_CHUNK = rf'(?<![가-힣A-Za-z\d*●•]){MIXED_DIGIT}(?:{IGNORABLE}*{MIXED_DIGIT})*(?![가-힣A-Za-z\d*●•])'
CAL_DIGIT = r'[\d공영일이삼사오육칠팔구]'
KOREAN_CALENDAR = (
    rf'(?<!\w)(?P<year>{CAL_DIGIT}{{2,4}}){H}*년{H}*'
    rf'(?P<month>{CAL_DIGIT}{{1,2}}){H}*월{H}*(?P<day>{CAL_DIGIT}{{1,2}}){H}*일(?!\w)'
)
CHUNK = re.compile(rf'(?P<korean_calendar>{KOREAN_CALENDAR})|(?P<calendar>(?<!\d){LONG_FORM}(?!\d))|{MIXED_CHUNK}|{ASCII_CHUNK}')
# Keep ordinary chunks unchanged. Only an immediate rear-position label
# can introduce the extra pair-only numeric token; never read mask tokens.
PAIR_LATIN_TAIL = rf'(?<![A-Za-z\d*●•_])[\d*xX●•](?:{IGNORABLE}*[\d*xX●•])*(?=[A-Za-z])'
PAIR_CHUNK = re.compile(rf'(?P<korean_calendar>{KOREAN_CALENDAR})|(?P<calendar>(?<!\d){LONG_FORM}(?!\d))|{MIXED_CHUNK}|{ASCII_CHUNK}|(?P<rear_glued>{PAIR_LATIN_TAIL})')
LINE_BREAK = re.compile(r'\r\n|\r|\n')
# A declared width after a label ("생년 6 990228", "생년월일(6) 990228").
# The width must match the digits that follow, and a digit joined straight
# to the rest by a hyphen ("뒷부분 6-234561") is part of the value, not a width.
_WIDTH_SEP = r'\)*(?:[^\S\r\n]|[:：=>\-—–~～])*'
WIDTH_DIGIT = re.compile(
    r'(?:(?<=[^\W\d_][^\S\r\n])|(?<=[^\W\d_]\())(?![678][\-—–]\d)'
    rf'(?:6(?={_WIDTH_SEP}\d{{6}}(?!\d))|7(?={_WIDTH_SEP}\d{{7}}(?!\d))|8(?={_WIDTH_SEP}\d{{8}}(?!\d)))')
# A properly typed amount may be ignored only as intervening evidence.
# Never discard a potential endpoint merely because of its numeric formatting.
GROUPED_AMOUNT = re.compile(r'\d{1,3}(?:,\d{3}){2,}')
MONEY_AFTER = re.compile(r'[^\S\r\n]*(?:원|만[^\S\r\n]*원|천[^\S\r\n]*원|(?ai:won|krw))(?=$|[^\w])')
MONEY_BEFORE = re.compile(r'(?:₩|￦|(?ai:krw))[^\S\r\n]*$')
WORDISH = re.compile(r'[^\W\d_]{2,}')
CONTINUATION = re.compile(
    rf'''[\s\[({{（【"'|｜•*+-]*(?:(?:고객{H}+)?(?:앞|뒤|뒷|끝|첫|마지막|나머지|전반|후반)|'''
    rf'(?ai:front|back|last)|\d|[공영일이삼사오육칠팔구]{{2}})')
HEADING = re.compile(r'\s*(?:#{1,6}\s|={3,}\s|---+\s)')
POSITION_START = re.compile(FRONT_POSITION)
POSITION_END = re.compile(BACK_POSITION)
POSITIONAL_TAIL = re.compile(
    rf'''(?:앞|뒤|뒷|전반|후반|끝)(?:단|쪽|자리|번호|부분)?[은는이가]?{H}*[:：=]?{H}*["'(\[]?{H}*$''')


def _joinable(gap, pair_scan=False):
    return bool(gap) and all(
        (c.isspace() and c not in '\r\n') or unicodedata.category(c) in ('Cf','Pd','Pc')
        or c in '…‥⋯' or unicodedata.normalize('NFKC',c) in ('.','·','・','−')
        or (pair_scan and c in ',~()[]{}～/')
        for c in gap)


def _logical(raw):
    return ''.join(str(unicodedata.decimal(c)) if c.isdecimal() else
                   KOREAN_DIGITS.get(c,c) for c in raw
                   if c.isdecimal() or c in KOREAN_DIGITS or c in '*xX●•')


WRAP_GAP = re.compile(r'[^\S\r\n]*(?:\r\n|\r|\n)[^\S\r\n]*')
# A labelled rear may also carry a line-end hyphen where it wraps.
# The hyphen may end the first line or start the next one, but only one.
REAR_WRAP_GAP = re.compile(r'[^\S\r\n]*(?:[-‐‑–—][^\S\r\n]*(?:\r\n|\r|\n)[^\S\r\n]*'
                           r'|(?:\r\n|\r|\n)[^\S\r\n]*(?:[-‐‑–—][^\S\r\n]*)?)')


def _wrapped_rear(text, start, group, nxt, number):
    """A labelled rear or birth value may wrap onto following lines."""
    line = LINE_BREAK.split(text[max(start, group[0][0]-PAIR_CHARS):group[0][0]])[-1]
    have = sum(len(p[2]) for p in group)
    if REAR_ID_POSITION.search(line):
        return (bool(REAR_WRAP_GAP.fullmatch(text, group[-1][1], nxt))
                and have < 7 and have + len(number) <= 7)
    if not WRAP_GAP.fullmatch(text, group[-1][1], nxt):
        return False
    # Only a six-digit birth date is rebuilt; a complete one never absorbs
    # a following line.
    return bool(BIRTH_FIELD.search(line)) and have < 6 and have + len(number) <= 6


def _span(a, b):
    left, right = sorted((a, b), key=lambda c: c[0])
    return right[0] - left[1]


def _list_marker(text, m):
    """A list mark opening a line ("• 760919", "(1) 2123048", "① 760919") is
    layout, not part of the value after it. Shared with the birth column."""
    start = max(text.rfind('\n', 0, m.start()), text.rfind('\r', 0, m.start())) + 1
    mark = LIST_MARKER.match(text, start)
    return bool(mark) and m.end() <= mark.end()


def _number_groups(text, start, end, *, pair_scan=False, cells=None):
    """Collect normalized numeric units, but retain exact raw coordinates."""
    group = []
    # A date the birth column recognises is one birth value, whatever its
    # presentation ("76년05월24일생", "1976. 5. 24.", "1976 05 24").
    # Callers parse the column once per review and pass it in; parsing here
    # for every region would rescan the whole text per region.
    if cells is None:
        cells = birth_cells(text)
    lo = bisect_right(cells, (start,)) if cells else 0
    columns = []
    for i in range(lo, len(cells)):
        c = cells[i]
        if c[0] >= end:
            break
        if c[1] <= end:
            columns.append(c)
    k, emitted = 0, None
    for m in (PAIR_CHUNK if pair_scan else CHUNK).finditer(text,start,end):
        while k < len(columns) and columns[k][1] <= m.start():
            k += 1
        if k < len(columns) and m.start() < columns[k][1] and m.end() > columns[k][0]:
            if emitted != k:
                if group:
                    yield group
                    group = []
                yield [columns[k]]
                emitted = k
            continue
        if _list_marker(text, m):
            continue
        if m.lastgroup == 'rear_glued':
            boundary = m.start()
            if group and _joinable(text[group[-1][1]:boundary], pair_scan=True):
                boundary = group[0][0]
            same_line = LINE_BREAK.split(text[max(start,boundary-PAIR_CHARS):boundary])[-1]
            if not REAR_ID_POSITION.search(same_line):
                continue
        if m.lastgroup == 'korean_calendar':
            year, month, day = (_logical(m[g]) for g in ('year', 'month', 'day'))
            number = f'{year}{int(month):02}{int(day):02}'
        else:
            number = _logical(m[0])
        if m.lastgroup in ('calendar', 'korean_calendar') and date_shape(number):
            if group:
                yield group
                group = []
            if pair_scan or m.lastgroup == 'korean_calendar':
                yield [(m.start(),m.end(),number)]
            continue
        if (pair_scan and m.lastgroup not in ('calendar', 'korean_calendar')
                and len(number) <= 2 and m.start() > start
                and (text[m.start()-1].isalpha()
                     or (WIDTH_DIGIT.match(text, m.start())
                         and IDENTITY_HINT.search(LINE_BREAK.split(
                             text[max(start,m.start()-40):m.start()])[-1])))):
            # Attached widths and nearby birth/identity labels are not part
            # of the value. Preserve all original offsets.
            if group:
                yield group
                group = []
            continue
        if group and not _joinable(text[group[-1][1]:m.start()],pair_scan):
            if not (pair_scan and _wrapped_rear(text, start, group, m.start(), number)):
                yield group
                group = []
        if m.lastgroup == 'calendar':
            # An invalid date presentation does not claim this token.
            group.extend((m.start()+k,m.start()+k+len(t[0]),_logical(t[0]))
                         for t in re.finditer(r'\d+',m[0]) for k in (t.start(),))
        else:
            group.append((m.start(),m.end(),number))
    if group:
        yield group


def _shapes(group, *, pair_scan=False):
    # Prefer complete 6/7/13-unit values, but also recognize grouped values
    # in bounded windows: an adjacent extra number must not hide a fragment.
    # Never take a substring of a larger contiguous digit run.
    i = 0
    while i < len(group):
        if len(group[i][2]) in (6,7,13) or (len(group[i][2]) == 8 and date_shape(group[i][2])):
            yield group[i:i+1]
            i += 1
            continue
        width = 0
        stop = i
        for j in range(i,min(i+13,len(group))):
            width += len(group[j][2])
            if width > 13:
                break
            if width in (6,7,13):
                stop = j+1
        if stop > i:
            yield group[i:stop]
        i = max(i+1,stop)


def _ownership(prefix, number, text, end):
    # An explicit unit provides evidence about this value without extending
    # a money exception to the next value. Positional components still win.
    unit = UNIT.match(text,end)
    if number.isdecimal() and unit and not POSITIONAL_TAIL.search(prefix):
        return (unit.lastgroup,None)
    typed = TYPED.search(prefix)
    if typed and number.isdecimal():
        if typed.lastgroup == 'money':
            return (None,None)
        if typed.lastgroup == 'time':
            return ('time',None) if len(number)==6 and int(number[:2])<24 and int(number[2:4])<60 and int(number[4:])<60 else (None,None)
        if typed.lastgroup == 'date':
            return ('date',None) if date_shape(number) else (None,None)
        return (typed.lastgroup,None) if typed.lastgroup in ('count','code') and len(number) in (6,7) else (None,None)
    owner = None
    for found in OTHER.finditer(prefix):
        owner = found
    if owner is None:
        return (None,None)
    after = prefix[owner.end():]
    before = prefix[max(0,owner.start()-5):owner.start()]
    # A real non-identity owner must be next to this value, not merely
    # mentioned earlier in the record. E.g. "(고객 진술)" isn't a field.
    found = (owner[0].endswith(('번호','식별자')) or bool(OWNER_TAIL.match(after))
            or bool(after and OTHER_START.fullmatch(after))
            or bool(before and not before.isspace() and OTHER_START.fullmatch(before)
                    and OWNER_TAIL.match(after)))
    if not found:
        return (None,None)
    return ('phone' if re.match(r'전화|휴대폰|연락처|(?ai:phone)',owner[0]) else 'other',owner[0])


def _pair_needs_review(left,right):
    front,back=(left,right) if len(left[1])==6 else (right,left)
    if (len(front[1])!=6 or len(back[1])!=7 or not date_shape(front[1])
            or back[1][0] not in '12345678*xX●•'):
        return False
    if any(item[3][0] in ('money','count_unit','other') for item in (front,back)):
        return False
    # The same six digits can be both HHMMSS and YYMMDD. Labels alone
    # (including count/clock/code/date) cannot clear a plausible pair.
    # A value-bound unit or a separate identified field is stronger evidence.
    return True


def _records(text):
    beginnings = [0,*(m.end() for m in LINE_BREAK.finditer(text)),len(text)]
    anchors = list(RECORD.finditer(text))
    for i,m in enumerate(anchors):
        row = bisect_right(beginnings,m.start())-1
        end = beginnings[row+1]
        # Search for structural continuations across intervening notes.
        # An unrelated later heading is a barrier; blank lines aren't proof
        # of a new record. Limits prevent an unqualified whole-document scope.
        ceiling = min(row+13,len(beginnings)-1)
        for j in range(row+1,ceiling):
            line = text[beginnings[j]:beginnings[j+1]]
            if HEADING.match(line):
                break
            if not line.strip():
                continue
            if CONTINUATION.match(line) or j==row+1:
                end = beginnings[j+1]
        if i+1 < len(anchors):
            end = min(end,anchors[i+1].start())
        yield m.end(), end


def _labelled_fragments(scan, *, cells=None):
    """Yield original numeric chunks, not arbitrary text between them."""
    if cells is None:
        cells = birth_cells(scan)
    for start,end in _records(scan):
        cursor = start
        candidates = []
        for group in _number_groups(scan,start,end,cells=cells):
            for shape in _shapes(group):
                a,b = shape[0][0],shape[-1][1]
                number = ''.join(p[2] for p in shape)
                if not any(c.isdecimal() for c in number):
                    continue
                owner_start = max(cursor,a-256)
                prefix = scan[owner_start:a]
                owner = _ownership(prefix,number,scan,b)
                if (owner[0] is None and candidates and len(number)==7 and
                        len(candidates[-1][1])==6 and candidates[-1][3][0]=='other'
                        and POSITION_START.search(candidates[-1][2])
                        and ((not LINE_BREAK.search(prefix) and POSITION_END.search(prefix))
                             or (len(LINE_BREAK.findall(prefix)) == 1 and OWNER_CONTINUATION.match(prefix)))):
                    # Two explicit components belong to the same named,
                    # non-ID field when the second does not introduce an owner.
                    owner = candidates[-1][3]
                candidates.append((shape,number,prefix,owner))
                cursor = b
        contradictory = set()
        for i,(left,right) in enumerate(zip(candidates,candidates[1:])):
            if _pair_needs_review(left,right):
                contradictory.update((i,i+1))
        for i,(shape,_,_,owner) in enumerate(candidates):
            if owner[0] is None or i in contradictory:
                # Gap characters are not secrets. Report original chunks.
                for lo,hi,_ in shape:
                    yield lo,hi




# Shared bounded shape scan. A value needs more than a listed field name to
# be safe: classify the two components first, then ask what actually owns them.
# Cap cross-line distances and never cross a separate section; offsets refer
# to the original text, including non-ASCII numeric glyphs.
PAIR_CHARS = 256
PAIR_LINES = 3
POSITION_PAIR_LINES = 12
# A birth-labelled front and an ID-position-labelled rear may sit farther
# apart only inside a roster: another labelled birth or rear value lies
# between them, e.g. a list of birth dates followed by a list of rears.
LABELLED_PAIR_LINES = 24
ROSTER_VALUE = re.compile(r'\d')
ROSTER_PAIR_CHARS = PAIR_CHARS * 4


COLUMN_SPACER = 2


def _without_spacer_lines(gap):
    # Up to COLUMN_SPACER empty lines between two filled lines are spacing
    # inside a column ("760919", "", "", "820311"). A longer run still counts.
    lines = LINE_BREAK.split(gap)
    last = len(lines) - 1
    kept, run = [], []
    for i, line in enumerate(lines):
        if 0 < i < last and not line.strip():
            run.append(line)
            continue
        if len(run) > COLUMN_SPACER:
            kept.extend(run)
        run = []
        kept.append(line)
    return '\n'.join(kept)


PAIR_SECTIONS = re.compile(r'(?m)^[^\S\r\n]*(?:#{1,6}\s|={3,}\s|---+\s)')
PAIR_HEADINGS = re.compile(r'(?m)^[^\S\r\n]*(?:#{1,6}\s|={3,}\s)')
STRONG_POSITION_START = re.compile(rf'{FRONT_POSITION}{POSITION_DECORATION}$')
STRONG_POSITION_END = re.compile(rf'{BACK_POSITION}{POSITION_DECORATION}$')
# Only an ID-shaped rear word ("뒤", "뒷부분", "뒤 7자리"), not "나머지" or
# "마지막", which also name remaining or final amounts.
REAR_ID_POSITION = re.compile(
    rf'{_position(r"(?:뒤|뒷|(?ai:back)\b)", "7|일곱|(?ai:seven)")}{POSITION_DECORATION}$')
# A complete formatted domestic telephone number is a separate unit, not a
# source of six/seven-digit fragments for the pair scan.
PHONE_SEP = rf'{H}*[-./−‐‑–—]{H}*'
PAIR_PHONE = re.compile(
    rf'(?<!\w)0(?:10|1[16789]|2|[3-6][1-5]|70){PHONE_SEP}\d{{3,4}}{PHONE_SEP}\d{{4}}(?!\w)')
# Units must immediately follow the value. Decimal/count notations are not
# identity evidence by themselves, and cannot clear explicit split positions.
PAIR_UNIT = re.compile(r'[^\S\r\n]*(?:원|건|점|(?ai:KRW))(?=$|\W)')


# Field names inform local review, never approve raw outbound data. The
# final Korean field suffix matters, not a dictionary of workplace activities.
FIELD_LEAD = rf"(?<![\w])"
FIELD_END = rf"""(?:{H}*(?:[:=|｜]|[\[({{"'「【]))*{H}*$"""
KOREAN_FIELD = rf'[가-힣]{{1,14}}(?:{H}+[가-힣]{{1,14}})?{H}*'
DATE_FIELD = re.compile(
    rf'{FIELD_LEAD}(?:{KOREAN_FIELD}(?:일자|일|날짜|만기)|일자|날짜|만기|(?ai:[a-z]{{2,18}}{H}+date)){FIELD_END}')
NAMED_NUMBER = rf'(?:{KOREAN_FIELD}(?:번호|식별자|코드)|계좌|사번|(?ai:(?:customer|account|ticket|document|transaction|approval){H}+(?:id|no\.?|number|code)))'
NUMBER_FIELD = re.compile(rf'{FIELD_LEAD}{NAMED_NUMBER}{FIELD_END}')
REAR_NAMED_FIELD = re.compile(rf'{FIELD_LEAD}{NAMED_NUMBER}{FIELD_PARTICLE}?{FIELD_END}')
# A relative clause can name the business item after its number, e.g.
# "나머지 번호가 ...인 쿠폰". Require a concrete, immediately qualified owner.
REAR_BUSINESS_QUALIFIER = re.compile(
    rf'{H}*인{H}+(?:쿠폰|번호표|주문|송장|영수증)(?:{H}*번호)?{FIELD_PARTICLE}?(?=\W|$)')
QUANTITY_FIELD = re.compile(
    rf'{FIELD_LEAD}(?:{KOREAN_FIELD})?(?:금액|건수|한도|잔액|수수료){FIELD_END}')
# Absence is not a proof of safety; it is only a prerequisite to use the
# two-owner exception or to ask for local, exact human classification.
IDENTITY_HINT = re.compile(
    rf'주{H}*민|외국인|신분|실명|신원|본인|생년|생일|성별{H}*코드|비밀{H}*번호|인증{H}*(?:번호|코드)|(?ai:\botp\b)|'
    rf'{FRONT_POSITION}|{BACK_POSITION}|'
    rf'(?ai:\b(?:rrn|ssn|resident|social{H}+security|front|back|last|korean{H}+id)\b)')
FIELD_DIVIDER = re.compile(r'[;；/,，|｜│]')
BIRTH_FIELD = re.compile(rf'{FIELD_LEAD}(?:생년(?:{H}*월일)?|생일|출생{H}*(?:일자|일|날짜))'
                         rf'(?:[은는이가])?{FIELD_END}')


LOOSE_FRONT = re.compile(rf'생년|생일|출생|(?ai:\b(?:dob|birth(?:day|date)?)\b)|(?<![가-힣])(?:앞|첫|전반)|(?ai:\bfront\b)')
LOOSE_BACK = re.compile(rf'(?<![가-힣A-Za-z]){BACK_WORD}')
# An explicit width other than seven names a different value ("뒤 3자리", "뒤 8자리").
OTHER_WIDTH = re.compile(rf'{BACK_WORD}{H}*(?![7７])[0-9０-９]+{H}*(?:자리|번호|(?ai:digits?))')


def _shape_pairs(scan, *, cells=None):
    def context(left,right):
        start=max(0,left[0]-PAIR_CHARS)
        # Also read qualifiers after the value on the same physical line.
        tail=LINE_BREAK.split(scan[right[1]:right[1]+32],maxsplit=1)[0]
        return PAIR_SECTIONS.split(scan[start:right[1]]+tail)[-1]

    candidates = []
    force_mask = set()
    # Values already taken by an ID pair are not unclaimed neighbours.
    claimed = set()
    cursor = 0
    # Scan each region separately so no synthetic candidate can straddle a phone.
    phones = tuple(PAIR_PHONE.finditer(scan))
    if cells is None:
        cells = birth_cells(scan)
    regions = zip((0, *(m.end() for m in phones)), (*(m.start() for m in phones), len(scan)))
    for group in (group for lo, hi in regions
                  for group in _number_groups(scan, lo, hi, pair_scan=True, cells=cells)):
        for shape in _shapes(group, pair_scan=True):
            a,b = shape[0][0],shape[-1][1]
            number = ''.join(p[2] for p in shape)
            if len(number) not in (6,7,8,13):
                continue
            prefix = scan[max(cursor,a-PAIR_CHARS):a]
            # Remove preceding narrative before assigning a field owner.
            prefix = LINE_BREAK.split(prefix)[-1]
            if MARKER_ONLY.fullmatch(prefix):
                prefix = ''  # a list mark owns nothing
            owner = _ownership(prefix,number,scan,b)
            same = bool(candidates and candidates[-1][4][0] == 'other'
                        and owner[0] is None and STRONG_POSITION_END.search(prefix)
                        and not PAIR_SECTIONS.search(scan[candidates[-1][1]:a]))
            if same and STRONG_POSITION_START.search(candidates[-1][5]):
                owner = candidates[-1][4]
            candidates.append((a,b,number,shape,owner,prefix))
            cursor = b

    def positions(front,back):
        return (STRONG_POSITION_START.search(front[5])
                and STRONG_POSITION_END.search(back[5]))

    def labelled_rear(front, back):
        # A rear value labelled immediately by its ID position ("뒷부분", "뒤 7자리")
        # after a birth- or front-labelled value belongs to the ID. A unit
        # written after it ("원", "KRW") cannot reclassify that labelled rear.
        return bool(REAR_ID_POSITION.search(back[5])
                    and (STRONG_POSITION_START.search(front[5])
                         or BIRTH_FIELD.search(front[5])))

    def intervening_seven_digit(candidate):
        a,b,number,_,owner,prefix = candidate
        if len(number) != 7 or owner[0] in ('other', 'phone'):
            return False
        if candidate[:2] in claimed:
            return False
        # Only an unclaimed value can be the nearer rear of this front. A value
        # with a money unit, or a non-identity label on its own line, is
        # claimed; it can be skipped (it is still judged on its own).
        if MONEY_AFTER.match(scan, b) or MONEY_BEFORE.search(scan, max(0, a-3), a):
            return False
        label = LINE_BREAK.split(prefix)[-1]
        if WORDISH.search(label) and not IDENTITY_HINT.search(label):
            return False
        return True

    def extended_positions(front, back, distant_scan=False):
        rear = STRONG_POSITION_END.search(back[5])
        labelled = rear is not None and bool(
            STRONG_POSITION_START.search(front[5]) or BIRTH_FIELD.search(front[5]))
        if not labelled:
            # Structure, not spelling: a birth-like front and a 7-digit back
            # whose first digit matches that birth century form one record
            # unless an owner, unit or named field claims the back value.
            if not (len(front[2]) in (6, 8)
                    and len(back[2]) == 7
                    and birth_shape_for_new_inference(front[2], back[2][0])):
                return False
            words = list(LOOSE_BACK.finditer(back[5]))
            if OTHER_WIDTH.search(back[5]):
                return False
            # Words are evidence, not a gate: without a front and back word
            # the pair is masked without granting a new raw-send exception.
            if not (words and LOOSE_FRONT.search(front[5])):
                left, right = sorted((front, back), key=lambda c: c[0])
                if (len(LINE_BREAK.findall(scan[left[1]:right[0]])) <= PAIR_LINES
                        and not distant_scan):
                    return False  # near neighbours keep their existing rules
                force_mask.add((front[:2], back[:2]))
            rear = words[-1] if words else None
        # The suffix must belong to this ID, not a named business field.
        lead = back[5][:rear.start()] if rear is not None else back[5]
        if (front[4][0] in ('other', 'phone') or back[4][0] in ('other', 'phone')
                or REAR_NAMED_FIELD.search(lead) or QUANTITY_FIELD.search(lead)
                or REAR_BUSINESS_QUALIFIER.match(scan,back[1])
                or PAIR_UNIT.match(scan, front[1])
                or (PAIR_UNIT.match(scan, back[1]) and not labelled_rear(front, back))):
            return False
        return True

    def roster_chain(gap):
        # Labelled birth/rear lines between the pair must link it in steps of
        # at most POSITION_PAIR_LINES; plain notes alone never stretch it.
        lines = LINE_BREAK.split(gap)
        anchors = [0]
        for i, line in enumerate(lines[1:-1], 1):
            value = ROSTER_VALUE.search(line)
            if value and (BIRTH_FIELD.search(line[:value.start()])
                          or REAR_ID_POSITION.search(line[:value.start()])):
                anchors.append(i)
        anchors.append(len(lines) - 1)
        return len(anchors) > 2 and all(
            b - a <= POSITION_PAIR_LINES for a, b in zip(anchors, anchors[1:]))

    def eligible(front,back):
        if not date_shape(front[2],back[2][0]):
            # Labels on these exact fields are stronger than a malformed
            # number. A mismatched date with explicit ID/birth evidence is
            # still sensitive; don't treat a possible typo as a pass.
            if not (date_shape(front[2])
                    and back[2][0] in '0123456789*xX●•'
                    and (BIRTH_FIELD.search(front[5]) or RECORD.search(front[5]+back[5])
                         or positions(front,back))):
                return False
        left,right=sorted((front,back),key=lambda c:c[0])
        span = right[0] - left[1]
        if span > ROSTER_PAIR_CHARS:
            return False
        gap=scan[left[1]:right[0]]
        extended = extended_positions(front,back)
        # A column spaced with single empty lines is the same column.
        counted = _without_spacer_lines(gap) if extended else gap
        roster = extended and labelled_rear(front, back) and roster_chain(counted)
        # A roster's long lines stretch characters as well as lines.
        if span > PAIR_CHARS and not roster:
            return False
        limit = (LABELLED_PAIR_LINES if roster
                 else POSITION_PAIR_LINES if extended else PAIR_LINES)
        if len(LINE_BREAK.findall(counted)) > limit:
            return False
        first_break = LINE_BREAK.search(gap)
        complete_lines = LINE_BREAK.sub('\n', gap[first_break.start():]) if first_break else ''
        if PAIR_SECTIONS.search(complete_lines):
            # A heading separates records; a bare rule ("---") inside one
            # memo may not. Mask that case without granting a raw-send exception.
            if PAIR_HEADINGS.search(complete_lines):
                return False
            if not extended and not (
                    len(front[2]) in (6, 8) and len(back[2]) == 7
                    and birth_shape_for_new_inference(front[2], back[2][0])
                    and not OTHER_WIDTH.search(back[5])):
                return False
            force_mask.add((front[:2], back[:2]))
        front_owner,back_owner=front[4][1],back[4][1]
        if front_owner and back_owner and front[4][0]=='other' and back[4][0]=='other':
            return False
        # A positively typed unit at either component, without explicit
        # split roles, distinguishes independent amounts/counts from IDs.
        if not positions(front,back):
            unit_checked = (front,) if labelled_rear(front,back) else (front,back)
            if any(PAIR_UNIT.match(scan,c[1]) or c[4][0] in ('money','count_unit')
                   for c in unit_checked):
                return False
        return True

    def fields(front,back):
        return bool(DATE_FIELD.search(front[5])), bool(
            NUMBER_FIELD.search(back[5]) or QUANTITY_FIELD.search(back[5]))

    def explicit_pair(front, back):
        left,right=sorted((front,back),key=lambda c:c[0])
        return bool(IDENTITY_HINT.search(context(left,right)) or positions(front,back))

    def reviewable(front,back):
        left,right=sorted((front,back),key=lambda c:c[0])
        gap=scan[left[1]:right[0]]
        named_date, named_value = fields(front,back)
        # Two adjacent owned fields can be reviewed regardless of ordering or
        # a punctuation delimiter. Weak single-field evidence still needs a
        # visible delimiter in the usual order. Neither can override ID cues.
        return (len(LINE_BREAK.findall(gap)) <= 1
                and not IDENTITY_HINT.search(context(left,right))
                and (named_date and named_value
                     or front is left and FIELD_DIVIDER.search(gap)
                     and (named_date or named_value))
                and len(front[3]) == len(back[3]) == 1
                and re.fullmatch(rf'(?:\d{{6}}|\d{{8}}|{LONG_FORM})',scan[front[0]:front[1]])
                and scan[back[0]:back[1]].isdecimal())

    for a,b,number,shape,owner,prefix in candidates:
        # Grouped components without a word between them can normalize to one
        # 13-digit unit. Do not split a single contiguous run or a different
        # field: require the six-digit boundary to exist in the input.
        if len(number) != 13 or owner[0] == 'other':
            continue
        width = 0
        for i,(_,cut,part) in enumerate(shape[:-1],1):
            width += len(part)
            if width == 6:
                front=(a,cut,number[:6],shape[:i],owner,prefix)
                back=(shape[i][0],b,number[6:],shape[i:],(None,None),'')
                if eligible(front,back):
                    yield tuple((lo,hi) for lo,hi,_ in shape), False, explicit_pair(front,back)
                break
    adjacent = []
    for left,right in zip(candidates,candidates[1:]):
        front,back=(left,right) if len(left[2]) in (6,8) else (right,left)
        if len(front[2]) in (6,8) and len(back[2])==7 and eligible(front,back):
            adjacent.append((left,right,front,back))
    # A date or other number between the halves must not hide a distant
    # pair: pair a lone 7-digit back with the nearest eligible front.
    paired = {c[:2] for left,right,front,back in adjacent for c in (front,back)}
    claimed.update(paired)
    # Repeat: a rear found later can free an earlier rear's path.
    changed = True
    while changed:
        changed = False
        for i,back in enumerate(candidates):
            if len(back[2]) != 7 or back[:2] in paired or back[:2] in claimed:
                continue
            blocked = set()
            # Each side is scanned outward once: what lies between back and a
            # nearer front also lies between back and every further one.
            seen = {True: (i, False), False: (i, False)}
            def between_blocked(j, i=i, seen=seen):
                side = j > i
                edge, hit = seen[side]
                step = 1 if side else -1
                while not hit and edge + step != j:
                    edge += step
                    hit = intervening_seven_digit(candidates[edge])
                seen[side] = (edge, hit)
                return hit
            # eligible() refuses any pair further apart than ROSTER_PAIR_CHARS,
            # so only nearer candidates are searched; a long list of numbers
            # otherwise costs cubic time.
            for j in sorted((j for j in range(len(candidates)) if abs(j-i) > 1
                             and _span(candidates[j], back) <= ROSTER_PAIR_CHARS),
                            key=lambda j: abs(j-i)):
                if (j > i) in blocked:
                    continue
                front = candidates[j]
                if between_blocked(j):
                    # Another 7-digit value is closer on this side; don't skip
                    # over it, but keep looking on the other side.
                    blocked.add(j > i)
                    continue
                if not LINE_BREAK.search(scan[min(front[1],back[1]):max(front[0],back[0])]):
                    continue
                if (len(front[2]) in (6,8) and extended_positions(front,back,True)
                        and eligible(front,back)):
                    left,right = sorted((front,back),key=lambda c:c[0])
                    force_mask.add((front[:2], back[:2]))
                    claimed.add(back[:2])
                    adjacent.append((left,right,front,back))
                    changed = True
                    break
    forward_members = {c[:2] for left,right,front,_ in adjacent if front is left
                       and (not LINE_BREAK.search(scan[left[1]:right[0]])
                            or reviewable(left,right))
                       for c in (left,right)}
    for left,right,front,back in adjacent:
        explicit = explicit_pair(front,back)
        # Don't manufacture a reverse pair across two already paired records.
        # Both numbers remain independently protected by their forward pairs.
        if (front is right and not explicit
                and left[:2] in forward_members and right[:2] in forward_members
                and LINE_BREAK.search(scan[left[1]:right[0]])):
            continue
        yield (tuple((a,b) for group in (left[3],right[3]) for a,b,_ in group),
               bool((front[:2], back[:2]) not in force_mask and reviewable(front,back)), explicit)



# Balanced Markdown formatting is not part of a digit run. Neutralize
# only matching markers wrapped around a numeric unit; preserve offsets,
# and do not reinterpret unbalanced star-masked identifier fragments.
MARKDOWN_NUMBER = re.compile(
    r'(?<![*_])(?P<mark>\*{1,3}|_{1,3})(?P<digits>\d{6,13})(?P=mark)(?![*_])')


@dataclass(frozen=True)
class IdentityFindings:
    explicit: frozenset
    shaped: frozenset
    reviewable: tuple


CIRCLED_MARK = re.compile(r'(?:^|(?<=[\r\n]))[ \t\u00a0\u3000]*([\u2460-\u2473])[ \t\u00a0\u3000]+(?=\d)')


def identity_findings(text):
    """Separate explicit hold evidence, shape-only spans, and local review eligibility."""
    scan = text.translate(WIDTH)
    # Only one-codepoint representation, preserving source coordinates.
    # A circled number opening a list line ("① 760919") stays a list mark.
    marks = {m.start(1) for m in CIRCLED_MARK.finditer(scan)}
    scan = ''.join(str(unicodedata.digit(c)) if unicodedata.category(c)=='No'
                   and unicodedata.digit(c,None) is not None and i not in marks else c
                   for i, c in enumerate(scan))
    scan = MARKDOWN_NUMBER.sub(lambda m: " " * len(m["mark"]) + m["digits"]
                               + " " * len(m["mark"]), scan)
    aligned, protected = birth_scan(scan)
    # An uncertain column may still provide the front of an ID pair. Keep
    # that detection evidence without treating any candidate as confirmed.
    cells = tuple(sorted(set(aligned + protected))) if protected else aligned
    explicit=set(_labelled_fragments(scan, cells=cells))
    shaped_groups=[]
    optional=[]
    for spans, reviewable, explicit_pair in _shape_pairs(scan, cells=cells):
        if reviewable and not explicit_pair:
            optional.append(spans)
        else:
            shaped_groups.append(spans)
    # Mandatory mask, not an explicit hold and not an approval candidate.
    # The same policy blocks unmasked spans in final dispatch.
    shaped = {(a,b) for a,b,_ in protected}
    shaped.update(part for group in shaped_groups for part in group)
    return IdentityFindings(frozenset(explicit), frozenset(shaped), tuple(dict.fromkeys(optional)))


def identity_plan(text):
    """Single policy used by copy, local review and final prompt dispatch."""
    basic = identity_findings(text)
    explicit, shaped, optional = basic.explicit, set(basic.shaped), list(basic.reviewable)
    # A raw value rejected by the independent numeric lexer should also be
    # masked in a newly created copy. A shape alone is never a reason to keep.
    # Suppress only extra cross-line hypotheses across two already classified
    # review records here; dispatch still checks every actual outbound pair.
    known_parts = {part for group in optional for part in group}
    for group in identity_shape_groups(text):
        if group in optional:
            continue
        if (len(group) == 2 and all(part in known_parts for part in group)
                and LINE_BREAK.search(text[group[0][1]:group[1][0]])):
            continue
        shaped.update(group)
    # If either half overlaps stronger evidence, protect the entire pair.
    while True:
        kept=[]
        for group in optional:
            if any(a < q and p < b for a,b in group for p,q in explicit | shaped):
                shaped.update(group)
            else:
                kept.append(group)
        if len(kept) == len(optional):
            break
        optional=kept
    return IdentityFindings(frozenset(explicit), frozenset(shaped), tuple(optional))


def classify_candidates(text):
    """Preserve the local review interface and strict residual-check semantics."""
    findings = identity_findings(text)
    return findings.explicit | findings.shaped, list(findings.reviewable)


def shape_only_masks(text, hits, cell=None):
    """Fail closed on uncovered explicit evidence; tokenize remaining weak pairs."""
    findings = identity_plan(text)
    require_covered(text, hits, cell, required=findings.explicit)
    candidates = findings.shaped.union(p for group in findings.reviewable for p in group)
    return [(a,b,False) for a,b in _coalesce(candidates)]


def _coalesce(spans):
    spans=sorted(set(spans))
    a,b = None,None
    for lo,hi in spans:
        if b is not None and lo < b:
            b=max(b,hi)
        else:
            if b is not None:
                yield a,b
            a,b=lo,hi
    if b is not None:
        yield a,b


def candidate_fragments(text):
    mandatory, optional = classify_candidates(text)
    yield from _coalesce(mandatory.union(p for group in optional for p in group))


def require_covered(text, masks=(), cell=None, *, required=None):

    """Reject a raw fragment lacking complete coverage before writing/sending."""
    spans = iter(masks)
    covering = next(spans,None)
    for a,b in (candidate_fragments(text) if required is None else _coalesce(required)):
        cursor = a
        while covering is not None and covering[0] <= cursor:
            cursor = max(cursor,covering[1])
            if cursor >= b:
                break
            covering = next(spans,None)
        if cursor < b:
            lines = LINE_BREAK.split(text[:a])
            raise UnresolvedIdentity(len(lines),len(lines[-1])+1,cell)
