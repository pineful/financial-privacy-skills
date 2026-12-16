"""Local Korean text redaction draft; results are never a transfer approval."""
import argparse
import hashlib
import ipaddress
from bisect import bisect_right
import json
import re
import sys
from collections import Counter
from identity_date import date_shape, valid_date
from pathlib import Path
from ocr_ja import offline

MAX_BYTES=500_000
PHONE_PREFIX=r'(?:010|011|016|017|018|019)'
K_DIGITS='공영일이삼사오육칠팔구'
KD={**dict(zip('공일이삼사오육칠팔구','0123456789')),'영':'0'}
# Match a complete attached grammatical suffix, not the start of a lexical
# compound (e.g. 호로그램). The lookahead keeps particles out of the mask.
TOKEN_END=r'(?=\Z|[^\w])'
TOKEN_END_RE=re.compile(TOKEN_END)
PARTICLE_BASE=r'(?:으로부터|에게서|한테서|으로서|으로써|로부터|에게|한테|께서|에서|으로|로서|로써|보다|처럼|하고|이랑|랑|에게로|한테로|께|에|로|와|과|의)'
PARTICLE_FOCUS=r'(?:부터|까지|조차|마저|이야|밖에|은|는|이|가|을|를|도|만|요)'
# Copula stem plus common endings, matched only through a complete boundary.
COPULA=r'(?:이(?:다|고|며|면|니|므로|라서|라는|라고|어서|었다|었고|었으며|었다면)|인(?:데|지)|입(?:니다|니까))'
ATTACHED_END=rf'(?={TOKEN_END}|(?:{PARTICLE_BASE}{PARTICLE_FOCUS}{{0,2}}|{PARTICLE_FOCUS}{{1,2}}|{COPULA}){TOKEN_END})'
HONORIFICS='과장|차장|부장|팀장|실장|지점장|대리|사원|본부장|대표|이사|회장|상무|전무'
SURNAMES='남궁|황보|제갈|선우|독고|서문|사공|[김이박최정강조윤장임한오서신권황안송유홍전고문양손배백허남심노하곽성차주우구민진나지엄채원천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹제모탁국어은편용봉]'
NOT_PERSON={'공지가','신한은행','우리은행','한국은행','자료','은행','서류','고객','해당','상담','상담고객','직원','팀원','사업자','담당자','관리자',
            '참석자','신청자','팀장','과장','대리','대상자','신청인','본인','문서','자료',
            '파일','시스템','업체','당사','우리','신한','은행','그분','손님','모두','다리','신규','연체','기존','우수','일반','휴면','잠재','법인','개인','중요','주요',
            '해외','국내','방문','가망','불만','해지','미납','정상','장기','등록','미등록','신청','가입','첫','전체','신용',
            '관련','보유','실명','명의','거래처','민원','관심','내부','외부','VIP','리스크','결제','거래','상환','승인','자동','변경','재등록','재방문','재가입','해당자','계약','보험','신규가입'}
# '고객' is a role, not a reliable name indicator. These generic categories
# are negative evidence only in that context, not a global exclusion of names.
# Reuse the product taxonomy in labelled metadata instead of maintaining a
# second independent list of product names.
GENERAL_PRODUCTS=frozenset({
    '예금','적금','대출','카드','펀드','외화','신탁','청약','연금','연금저축','외화예금',
    '정기예금','정기적금','보통예금','자유적금','주택담보대출','신용대출','전세자금대출',
    '체크카드','연금펀드','직장인대출','주택청약','보험','외화적금',
})
CUSTOMER_CATEGORIES=GENERAL_PRODUCTS | frozenset({
    # Product/channel, lifecycle, population and purpose descriptors.
    '한도','구매','주택','편의','소액','모바일','박람회','우대','기업','김장',
    '주부','신혼','고령','노인','청년','학생','외국','가족','상속','직장','은퇴',
    '당첨','요청','문의','접수','상담','예약','만기','환불','대기','만족','재상담',
})
PERSON_ACTION=r'(?:왔(?:다|습니다|어요)|방문했(?:다|습니다|어요)|전화했(?:다|습니다|어요)|참석했(?:다|습니다|어요)|신청했(?:다|습니다|어요)|서명했(?:다|습니다|어요)|내방했(?:다|습니다|어요))'
CONTEXT_NAME=re.compile(r'(?<![가-힣])(?P<name>[가-힣]{2,4}?)(?:이가|이는|이도|가|는|도)\s+(?:(?:직접|오늘|어제|먼저)\s+){0,2}'+PERSON_ACTION+r'(?![가-힣])')
TITLE=re.compile(r'(?<![가-힣])(?:'+SURNAMES+r')[ \t]+(?:'+HONORIFICS+r')(?:님)?(?=$|[^가-힣]|(?:이|가|은|는|과|도|에게|을|를)(?:\b|[^가-힣]))')
PHONE=re.compile(r'(?<![0-9])'+PHONE_PREFIX+r'[- .]?\d{4}[- .]?\d{4}(?!\d)')
SPOKEN=re.compile(r'(?<![가-힣0-9])['+K_DIGITS+r'](?:[ \t\-]*['+K_DIGITS+r']){10}(?![ \t\-]*['+K_DIGITS+r']|[가-힣0-9])')
# Horizontal separators only: do not join numbers from separate form rows.
DASH=r'[-‐‑‒–−]'
GAP=r'[ \t]*'
ACCOUNT=re.compile(r'(?<![0-9])(?:[0-9]{3,4})'+GAP+DASH+GAP+
                   r'[0-9]{3,4}'+GAP+DASH+GAP+r'[0-9]{6}(?![0-9])')
ACCOUNT_LABELED=re.compile(
    r'(?<![가-힣A-Za-z0-9])(?:은행[ \t]*)?계좌(?:[ \t]*번호)?(?:는|은|가|를|에)?[ \t]*[:：=]?[ \t]*'
    r'(?P<value>[0-9]{2,6}(?:[ \t]*[-‐‑‒–−][ \t]*[0-9]{2,8}){1,5}|[0-9]{8,18})(?![0-9])')
CARD_GROUPED=re.compile(r'(?<![0-9])[0-9]{4}(?:[ \t]*[-‐‑‒–− ][ \t]*[0-9]{4}){3}(?![0-9])')
CARD_LABELED=re.compile(
    r'(?<![가-힣A-Za-z0-9])(?:신용[ \t]*|체크[ \t]*)?카드(?:[ \t]*번호)?(?:는|은|가|를)?'
    r'[ \t]*[:：=]?[ \t]*(?P<value>[0-9]{13,19}|[0-9]{4}(?:[ \t]*[-‐‑‒–− ][ \t]*[0-9]{3,6}){2,3})(?![0-9])')
AMOUNT_NUMBER=r'(?:[0-9]{1,3}(?:,[0-9]{3}){1,5}|[0-9]{1,18})(?:\.[0-9]{1,2})?'
MONEY = (r'[+-]?(?:(?:'+AMOUNT_NUMBER+r')[ \t]*억[ \t]*)?'
         r'(?:(?:(?:[0-9]{1,4})[ \t]*천[ \t]*)?(?:'+AMOUNT_NUMBER+r'[ \t]*)?만[ \t]*)?'
         r'(?:'+AMOUNT_NUMBER+r'[ \t]*(?:천[ \t]*)?)?')
# Both value-only offsets (won remains readable) and whole-field policy use this grammar.
MONEY_UNIT=r'(?:원|KRW)'
AMOUNT=re.compile(
    r'(?<![0-9,가-힣])(?=[+-]?[0-9])(?P<value>'+MONEY+r')(?='+MONEY_UNIT+
    r'(?=$|[^가-힣A-Za-z0-9]|(?:을|은|이|에|도|만|과|부터|까지|으로)(?=$|[^가-힣A-Za-z0-9])))',re.I)
AMOUNT_FIELD=re.compile(r'(?=[+-]?[0-9])'+MONEY+r'[ \t]*(?:'+MONEY_UNIT+r')?',re.I)
# Named subjects with a recognized two/three-syllable surname form and a
# person-specific action. Arbitrary unlabeled names are not reliably identified.
PERSON_SUBJECT=re.compile(
    r'(?<![가-힣])(?P<name>(?:'+SURNAMES+r')[가-힣]{1,3}?)(?:씨|님)?(?:이가|이는|이도|이|가|은|는|도)'
    r'[ \t]+(?:(?:직접|오늘|어제|먼저)[ \t]+){0,2}'
    r'(?:'+PERSON_ACTION+r'|(?:입금|송금|결제|연락|예약|수령|제출|요청)했(?:다|습니다|어요))(?![가-힣])')
DOB=re.compile(r'(?<!\d)(?P<y>(?:19|20)\d{2})(?:년\s*|\s*[./-]\s*)(?P<m>\d{1,2})(?:월\s*|\s*[./-]\s*)(?P<d>\d{1,2})(?:일)?(?!\d)')
# Korean resident/foreigner number candidates: calendar shape, not identity validation.
ID_SEPARATOR=r'[-‐‑‒–−.]'
KOREAN_ID=re.compile(r'(?<![0-9])(?P<dob>[0-9]{6})(?:[ \t]*'+ID_SEPARATOR+r'[ \t]*|[ \t]+)?(?P<code>[0-9])[0-9]{6}(?![0-9])')
# Conventional long/short labels, allowing horizontal spacing only.
ID_LABEL=r'(?:주민|외국인)(?:[ \t]*등록)?[ \t]*번호'
KOREAN_ID_LABELED=re.compile(
    r'(?<![\w])'+ID_LABEL+r'[ \t]*[:：=]?[ \t]*'
    r'(?P<value>[0-9]{6}(?:[ \t]*'+ID_SEPARATOR+r'[ \t]*)?[0-9*xX●•]{7})(?![0-9*xX●•])')
# Split identifiers are small labelled records, not a proximity search for
# numbers. Recognize the field, validate its width, then consume only a bounded
# grammar of formatting/connectors before a complementary, explicit field.
ID_TOPIC=r'(?:은|는|이|가)?'
# Consume each horizontal whitespace run only once (also on Python 3.10).
ID_HSPACE=r'[ \t\u00a0\u2000-\u200a\u202f\u205f\u3000]'
ID_GAP=rf'{ID_HSPACE}*(?!{ID_HSPACE})'
ID_FIELD_PUNCT=r'[:：=|｜]'
ID_FIELD_SEP=rf'(?:{ID_GAP}{ID_FIELD_PUNCT}{ID_GAP}|{ID_HSPACE}+)'
ID_REDACTION=r'[*xX●•]'


def _id_component(direction, ordinal, width, word, digits, part):
    count = rf'(?:{width}|{word}){ID_GAP}'
    field = (rf'(?:{direction}(?:{ID_GAP}(?:(?:{count})?자리|부분|번호))?'
             rf'|{ordinal}{ID_GAP}{count}자리)')
    value = rf'{digits}{{{width}}}'
    # Parentheses may surround the value, but an opening mark must have
    # its matching closing mark at the exact width.
    wrapped = (rf'{ID_GAP}(?:\({ID_GAP}(?={value}{ID_GAP}\))'
               rf'|（{ID_GAP}(?={value}{ID_GAP}）))')
    return (rf'{field}{ID_TOPIC}(?:{wrapped}|{ID_FIELD_SEP})(?P<{part}>{value})'
            rf'(?![0-9]|{ID_REDACTION}|(?:{ID_SEPARATOR}|,)[0-9])'+ATTACHED_END)


ID_COMPONENT_VALUE=(
    '(?:'+_id_component('앞','첫',6,'여섯','[0-9]','front')
    +'|'+_id_component('(?:뒤|뒷)','(?:끝|마지막)',7,'일곱','[0-9*xX●•]','back')+')')
# A short label is only meaningful immediately before a component (optionally
# after a list/header separator). Do not change the full-number detection rule.
ID_RECORD_LABEL=rf'(?:주민|외국인)(?:{ID_GAP}등록)?{ID_GAP}번호|실명{ID_GAP}번호'
ID_SPLIT_LABEL=rf'(?:{ID_RECORD_LABEL}|(?P<short>주민)(?={ID_HSPACE}|[:：=(（/|｜]))'
ID_BULLET=r'(?:(?:[-*+•▪◦]|[0-9]{1,2}[.)])[ \t]+)'
ID_HEADER_END=(
    # A bare heading cannot claim an unrelated line; require punctuation
    # marking an open record, or an actual list item on that next line.
    rf'{ID_GAP}(?:(?:{ID_FIELD_PUNCT}|/){ID_GAP}(?:\r?\n{ID_GAP})?'
    rf'|\r?\n{ID_GAP}(?={ID_BULLET}))?'
    rf'{ID_BULLET}?[(（\[【]?{ID_GAP}')
KOREAN_ID_COMPONENT=re.compile(
    r'(?<![\w])'+ID_SPLIT_LABEL+ID_TOPIC+ID_HEADER_END+ID_COMPONENT_VALUE)
ID_COMPONENT_NEXT=re.compile(ID_COMPONENT_VALUE)
ID_RECORD_PUNCT=r'[-‐‑‒–—−,，、/|｜·.。;；]'
# These parenthetical status markers and connectors do not introduce a new
# field. Arbitrary parenthetical text is not skipped (e.g., "(카드)").
ID_STATUS=r'(?:확인|검증)(?:[ \t]*완료)?|미확인|본인(?:[ \t]*확인)?'
ID_STATUS_NOTE=rf'(?:\([ \t]*(?:{ID_STATUS})[ \t]*\)|（[ \t]*(?:{ID_STATUS})[ \t]*）)'
ID_COMPONENT_JOIN=re.compile(
    rf'(?:{COPULA}{TOKEN_END})?{ID_GAP}[)）\]】]?{ID_GAP}(?:{ID_STATUS_NOTE}{ID_GAP})?'
    rf'(?:{ID_RECORD_PUNCT}{ID_GAP}){{0,3}}'
    rf'(?:\r?\n{ID_GAP}{ID_BULLET}?)?'
    r'(?:(?:및|그리고|그[ \t]*다음|이어서|이후)[ \t]+)?'
    rf'[(（\[【]?{ID_GAP}')


def id_component_spans(text):
    for first in KOREAN_ID_COMPONENT.finditer(text):
        part = first.lastgroup
        # 0/9 remain candidates under the conventional label (the full-ID
        # detector also recognizes historical codes); shorthand needs more
        # evidence. Reject neither masked prefixes nor clearly labelled data.
        short_label = first['short'] is not None
        if short_label and part == 'back' and first[part][0] in '09':
            continue
        yield first.span(part)
        join = ID_COMPONENT_JOIN.match(text, first.end())
        if join.end() == first.end():
            continue
        second = ID_COMPONENT_NEXT.match(text, join.end())
        if second and second.lastgroup != part:
            if short_label and second.lastgroup == 'back' and second['back'][0] in '09':
                continue
            yield second.span(second.lastgroup)

LABELED_PERSON=re.compile(
    r'(?:고객명|성명|담당자명|수신인|예금주|계약자명)[ \t]*[:：=][ \t]*'
    r'(?P<name>[가-힣]{2,6})(?![가-힣])')
NON_NAME_FIELD_VALUE={'미정','없음','미기재','비공개','미입력','확인필요'}
DOB_SHORT=re.compile(r'(?<!\d)(\d{6}|\d{8})(?!\d)')
DOB_HINT=re.compile(r'생년월일|출생(?:일|일자)?|생일|태어[난났]|DOB|date of birth',re.I)
DOB_LABEL=r'(?:생년월일|출생(?:일|일자)?|생일|(?:DOB|date of birth)(?![a-z]))'
# A birth column header names the birth field and at most other column names
# or a width hint; it holds no value. A cell holds exactly one date, with at
# most a list mark, a name and a short note around it, and no other digit.
DOB_HEADER=re.compile(r'[ \t\[(<]*(?:(?:성명|이름|고객명|고객)[ \t]*[/|,:\t]?[ \t]*)?'+DOB_LABEL+
                      r'[ \t]*(?:[(\[][ \t]*(?:[68]자리|YYMMDD|YYYYMMDD)[ \t]*[)\]]|목록|[\])>])?[ \t]*[:：]?[ \t]*',re.I)
DOB_TOKEN=(r'(?P<tok>(?P<date>\d{6}(?:\d{2})?)|(?P<y>(?:19|20)?\d{2})(?:년[ \t]*|[ \t]*[-./][ \t]*)'
           r'(?P<m>\d{1,2})(?:월[ \t]*|[ \t]*[-./][ \t]*)(?P<d>\d{1,2})일?)')
DOB_CELL=re.compile(r'[ \t]*(?:(?:[-•·*]|\d{1,2}[.)])[ \t]+)?(?:[가-힣]{2,4}(?:[ \t]*(?:고객님|고객|님))?[ \t]+)?'
                    +DOB_TOKEN+r'(?:[ \t]*[^\d\r\n]{0,12})?')
COLUMN_SPACER=2

def _cell_date(m):
    if m['date']:return date_shape(m['date'])
    y=m['y'];years=[y] if len(y)==4 else ['19'+y,'20'+y]
    return any(valid_date(v,m['m'],m['d']) for v in years)

def dob_columns(text):
    # Date cells under a birth header belong to it however long the column is.
    # Empty lines may space the column evenly: the spacing set before the first
    # cell (at least one, at most COLUMN_SPACER lines) may not grow later.
    # Returns the spans of the dates themselves. One linear pass.
    spans=[];header=False;run=0;allowed=1;cells=0
    for line in re.finditer(r'[^\r\n]*(?:\r\n|\r|\n|$)',text):
        if not line.group():break
        body=re.sub(r'(?:\r\n|\r|\n)$','',line.group())
        if DOB_HEADER.fullmatch(body):header=True;run=0;allowed=1;cells=0;continue
        if not header:continue
        if not body.strip():
            run+=1
            if run>(allowed if cells else COLUMN_SPACER):header=False
            continue
        cell=DOB_CELL.fullmatch(body)
        if cell and _cell_date(cell):
            if not cells:allowed=max(1,run)
            cells+=1;run=0
            spans.append((line.start()+cell.start('tok'),line.start()+cell.end('tok')))
            continue
        header=False
    return spans
MAIL=re.compile(r'(?<![\w.+-])[\w.+-]+@[a-z0-9.-]+\.[a-z]{2,}(?![a-z0-9])',re.I)
# Candidate-only rules. Do not validate an identity or infer a bank from punctuation.
GROUPED_ID = re.compile(r'(?<![0-9])[0-9]{2,6}(?:[ \t]*'+DASH+r'[ \t]*[0-9]{2,8}){2,4}(?![0-9]|[ \t]*'+DASH+r'[ \t]*[0-9])')
CARD_DIGITS = re.compile(r'(?<![0-9])[0-9]{13,19}(?![0-9])')
INTL_MOBILE = re.compile(r'(?<![0-9])\+82[ \t.\-]*(?:\(0\)[ \t.\-]*)?1[016789][ \t.\-]*[0-9]{3,4}[ \t.\-]*[0-9]{4}(?![0-9])')
# Full names retain the surname-based rule. A separated personal honorific
# can identify a two-syllable name without a recognized surname. A customer
# role alone is weaker evidence and is reported without automatic masking.
PERSON_HONOR = re.compile(
    r'(?<![\w])(?P<name>(?:'+SURNAMES+r')[가-힣]{1,3}?|[가-힣]{2}(?=[ \t]+(?:고객|씨|님)))'
    r'(?P<gap>[ \t]*)(?P<honor>고객(?:님)?|씨|님|\([0-9]{1,3}세\))'+ATTACHED_END)
def customer_category(match):
    return match['honor'].startswith('고객') and match['name'] in CUSTOMER_CATEGORIES


def uncertain_customer_name(match):
    return (len(match['name']) == 2 and match['honor'].startswith('고객')
            and match['name'] not in NOT_PERSON and not customer_category(match))


def uncertain_customer_name_spans(text):
    return tuple(m.span('name') for m in PERSON_HONOR.finditer(text)
                 if uncertain_customer_name(m))


def count_uncertain_customer_names(text):
    return len(uncertain_customer_name_spans(text))


FULL_TITLE = re.compile(
    r'(?<![가-힣])(?P<name>(?:'+SURNAMES+r')[가-힣]{2,3})[ \t]+(?:'+HONORIFICS+r')'
    r'(?:님)?'+ATTACHED_END)
NAME_WORD=r"[A-Z](?:[a-z]{1,29}(?:[-'’][A-Z]?[a-z]{1,29})?|['’][A-Z]?[a-z]{1,29})"
ENGLISH_NAME=rf'(?P<name>{NAME_WORD}[ \t]+{NAME_WORD})'
TITLED_ENGLISH_NAME=rf'(?P<name>{NAME_WORD}(?:[ \t]+{NAME_WORD}){{1,2}})'
ENGLISH_HONOR=r'(?:고객(?:님)?|님|씨)'
ENGLISH_PERSON = re.compile(
    r'(?<![\w])(?:[Cc]ustomer[ \t]+|고객[ \t]+)'
    + ENGLISH_NAME + rf'(?:[ \t]*{ENGLISH_HONOR})?' + ATTACHED_END)
ENGLISH_PERSON_EXPLICIT = re.compile(
    r'(?<![\w])(?:(?i:Mr|Mrs|Ms|Dr)\.[ \t]+|(?i:Miss)[ \t]+|'
    r'(?i:Full[ \t]+Name|Customer[ \t]+Name)[ \t]*[:：=][ \t]*)'
    + TITLED_ENGLISH_NAME + rf'(?:[ \t]*{ENGLISH_HONOR})?' + ATTACHED_END)
ENGLISH_PERSON_HONOR = re.compile(
    r'(?<![\w])'+ENGLISH_NAME+rf'[ \t]*{ENGLISH_HONOR}'+ATTACHED_END)
ENGLISH_PERSON_ACTION = re.compile(
    r'(?<![\w])'+ENGLISH_NAME+r'[ \t]+(?:called|visited|signed|replied|phoned|emailed|asked|requested a callback)\b')
ENGLISH_ORG_HEADS=frozenset({
    'center','centre','team','desk','group','division','department','office','services','bank','committee','corporation','company','university','institute','foundation',
})
def english_org_name(name):
    return name.rsplit(None, 1)[-1].casefold() in ENGLISH_ORG_HEADS

BARE_PASSPORT = re.compile(r'(?<![A-Za-z0-9_])[A-Z](?:[0-9]{3}[A-Z][0-9]{4}|[0-9]{8})(?![A-Za-z0-9_])')
BUSINESS_LABELED = re.compile(
    r'(?<![가-힣])사업자(?:[ \t]*등록)?[ \t]*번호(?:는|은|가)?[ \t]*[:：=]?[ \t]*'
    r'(?P<value>[0-9]{3}(?:[ \t]*'+DASH+r'[ \t]*)?[0-9]{2}(?:[ \t]*'+DASH+r'[ \t]*)?[0-9]{5})(?![0-9])')
TEN_DIGITS = re.compile(r'(?<![0-9A-Za-z_])[0-9]{10}(?![0-9A-Za-z_])')
COMPACT_ACCOUNT = re.compile(r'(?<![0-9A-Za-z_.,])(?:[0-9]{12}|[0-9]{14})(?![0-9A-Za-z_]|[.,][0-9])')
LOG_TIME_HINT = re.compile(
    r'(?<![\w])(?:로그|시각|일시|타임스탬프|처리|처리[ \t]*시각|timestamp|log time)[ \t]*[:：=]?[ \t]*$',re.I)
def compact_log_time(text, match):
    v = match[0]
    return (len(v) == 14 and
            LOG_TIME_HINT.search(text[max(0,match.start()-24):match.start()]) and
            valid_date(v[:4],v[4:6],v[6:8]) and
            int(v[8:10]) < 24 and int(v[10:12]) < 60 and int(v[12:]) < 60)

PASSPORT = re.compile(
    r'(?<![\w])(?:여권(?:[ \t]*번호)?|passport[ \t]+(?:number|no\.))[ \t]*[:：=]?[ \t]*'
    r'(?P<value>(?ai:[A-Z][0-9]{8}|[A-Z][0-9]{3}[A-Z][0-9]{4}))'+ATTACHED_END,re.I)
LOT = re.compile(r'(?<![가-힣0-9])[가-힣][가-힣0-9]{0,14}(?:동|리|가)[ \t]+(?:산[ \t]*)?[0-9]{1,5}(?:'+DASH+r'[0-9]{1,5})?[ \t]*번지(?![0-9])')

def luhn(value):
    return sum((d if i % 2 == 0 else d * 2 - (9 if d > 4 else 0))
               for i, d in enumerate(map(int, reversed(value)))) % 10 == 0

# Broader review candidates for leftovers observed in practical tests.
LANDLINE=re.compile(r'(?<!\d)(?:0(?:2|[3-6][1-5]|70|80)[ \.\-‐–]?)\d{3,4}[ \.\-‐–]?\d{4}(?!\d)')
LOCAL_PHONE=re.compile(r'(?:전화(?:번호)?|연락처|휴대전화|팩스|TEL|FAX|PHONE)[ \t]*[:：]?[ \t]*(?P<number>\d{3,4}[-‐– ]\d{4})(?![\d-])',re.I)
ROAD=re.compile(r'(?<![가-힣0-9])(?:[가-힣0-9·]{1,28}(?:대로|번길|로|길))[ \t]+\d{1,5}(?:[ \t]*[-‐–][ \t]*\d{1,5})?(?:[ \t]*(?:번지|번길))?(?!\d|,[0-9])')
UNIT_START=r'(?<![\w])'
UNIT_NUMBER=r'[0-9]{1,5}[ \t]*호'
UNIT=re.compile(UNIT_START+UNIT_NUMBER+ATTACHED_END)
UNIT_DASH=re.compile(UNIT_START+r'[0-9]{1,5}'+GAP+DASH+GAP+UNIT_NUMBER+ATTACHED_END)
ADDRESS_HINT=re.compile(r'(?<![\w])(?:(?:도로명|지번)?주소|소재지|거주지|배송지|자택|사업장|동[ \t·-]*호수|ADDRESS)[ \t]*[:：=]',re.I)
OFFICE_UNIT_HINT=re.compile(r'(?<![\w])(?:본점|본사|지점|영업점|출장소)[ \t]+$')
# Unlabeled locality-only strings require a district plus a neighborhood; a
# lone “샘플동” is too ambiguous. Labeled fields in text use the same rule
# family and explicit key/value fields receive additional structural handling.
LOCALITY = re.compile(
    r'(?<![가-힣0-9])(?:[가-힣]{2,14}(?:특별시|광역시|특별자치시|특별자치도|도|시)[ \t]+)?'
    r'[가-힣]{1,14}(?:시|군|구)[ \t]+[가-힣][가-힣0-9]{0,14}(?:동|읍|면|리)'
    r'(?:[ \t]+[가-힣][가-힣0-9]{0,14}리)?'
    r'(?=$|[^가-힣0-9]|(?:으로|에서|입니다|이다|에|은|는)(?=$|[^가-힣0-9]))')
BRANCH_AFTER = re.compile(r'[ \t]+(?:지점|영업점|출장소)(?=$|[^가-힣]|(?:에서|으로|에는|은|는|에|을|를|의|과|와)(?=$|[^가-힣]))')
PERSONAL_ADDRESS_BEFORE = re.compile(r'(?:주소|거주지|배송지|자택|소재지)(?:는|은|가)?[ \t]*[:：=]?[ \t]*$')
LABELED_ROAD_NO_NUMBER = re.compile(
    r'(?:배송지|거주지|도로명주소|지번주소|주소)(?:는|은|가|로는)?[ \t]*[:：=]?[ \t]+'
    r'(?P<value>(?:[가-힣]{2,16}(?:시|도|군|구)[ \t]+){0,4}'
    r'[가-힣][가-힣0-9·]{0,27}(?:대로|번길|로|길))(?=$|[ \t.,;!?])')
UNIT_PAIR = re.compile(UNIT_START+r'(?:[가-힣][가-힣0-9·]{1,29}[ \t]+)?'
                       r'(?P<unit>[0-9]{1,5}[ \t]*동[ \t,/-]*'+UNIT_NUMBER+r')'+ATTACHED_END)
VEHICLE_REGION = r'서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주'
VEHICLE=re.compile(r'(?<![0-9A-Za-z가-힣])(?:(?:'+VEHICLE_REGION+r')[ \t]*[0-9]{2}|[0-9]{2,3})[ \t]*[가나다라마거너더러머버서어저고노도로모보소오조구누두루무부수우주아바사자배허하호][ \t]*[0-9]{4}(?![0-9A-Za-z])')
CUSTOMER_ID=re.compile(
    r'(?<![가-힣A-Za-z0-9])(?:고객[ \t]*(?:식별[ \t]*번호|번호|ID)|customer[ \t]+(?:id|number))'
    r'(?:는|은|가)?[ \t]*[:：=]?[ \t]*(?P<value>[A-Z0-9][A-Z0-9_-]{2,63})(?![A-Z0-9_-])',re.I)
DOCUMENT_ID=re.compile(
    r'(?<![가-힣A-Za-z0-9])(?:문서|공문|문의|접수|전표|주문|송장|청구서|티켓|상품)[ \t]*(?:번호|ID|코드)'
    r'(?:는|은|가)?[ \t]*[:：=]?[ \t]*(?P<value>[A-Z0-9][A-Z0-9_-]{2,63})(?![A-Z0-9_-])',re.I)
IPV4=re.compile(r'(?<![\w.])(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?![\w]|\.[0-9])')
IPV6=re.compile(r'(?<![\w:.])(?=[0-9A-F:.]*:)[0-9A-F:.]{2,45}(?![\w]|:[0-9A-F:]|\.[0-9])',re.I)
VERSION_HINT=re.compile(r'(?:버전|version|release|v)[ \t]*[:：=]?[ \t]*$',re.I)
KIND={'AMBIGUOUS_PERSON_CANDIDATE','BUSINESS_ID_CANDIDATE','CARD_CANDIDATE','FINANCIAL_AMOUNT','PERSON_CONTEXT','PERSON_TITLE','PHONE','ACCOUNT_CANDIDATE','BIRTH_DATE','DATE_CANDIDATE','EMAIL','ADDRESS_CANDIDATE','KOREAN_ID_CANDIDATE','GOVERNMENT_ID_CANDIDATE','UPSTREAM_PII','VEHICLE_NUMBER','CUSTOMER_IDENTIFIER','IP_ADDRESS'}

def local_candidates(text, *, mask_amounts=False):
    hits=[]
    def add(m,kind,span=0):
        a,b=m.span(span);hits.append((a,b,kind))
    for m in TITLE.finditer(text):add(m,'PERSON_TITLE')
    for m in FULL_TITLE.finditer(text):
        if m['name'] not in NOT_PERSON:add(m,'PERSON_CONTEXT','name')
    for rule in (ENGLISH_PERSON_EXPLICIT, ENGLISH_PERSON, ENGLISH_PERSON_HONOR, ENGLISH_PERSON_ACTION):
        for m in rule.finditer(text):
            if rule is ENGLISH_PERSON_EXPLICIT or not english_org_name(m['name']):
                add(m,'PERSON_CONTEXT','name')
    for m in LABELED_PERSON.finditer(text):
        if m['name'] not in NOT_PERSON | NON_NAME_FIELD_VALUE:add(m,'PERSON_CONTEXT','name')
    for m in KOREAN_ID_LABELED.finditer(text):add(m,'KOREAN_ID_CANDIDATE','value')
    for a,b in id_component_spans(text):
        hits.append((a,b,'KOREAN_ID_CANDIDATE'))
    for m in KOREAN_ID.finditer(text):
        if date_shape(m['dob'],m['code']):add(m,'KOREAN_ID_CANDIDATE')

    for m in CONTEXT_NAME.finditer(text):
        n=m['name']
        if n not in NOT_PERSON:add(m,'PERSON_CONTEXT','name')
    for m in PERSON_SUBJECT.finditer(text):
        if m['name'] not in NOT_PERSON:add(m,'PERSON_CONTEXT','name')
    for m in PERSON_HONOR.finditer(text):
        if m['name'] not in NOT_PERSON and not customer_category(m) and not uncertain_customer_name(m):
            add(m,'PERSON_CONTEXT','name')
    for m in INTL_MOBILE.finditer(text):add(m,'PHONE')
    for m in PASSPORT.finditer(text):add(m,'GOVERNMENT_ID_CANDIDATE','value')
    for m in PHONE.finditer(text):add(m,'PHONE')
    for m in LANDLINE.finditer(text):add(m,'PHONE')
    for m in LOCAL_PHONE.finditer(text):add(m,'PHONE','number')
    documents=[m.span('value') for m in DOCUMENT_ID.finditer(text)]
    starts=[lo for lo,_ in documents]
    def document_value(m):
        i=bisect_right(starts,m.start())-1
        return i>=0 and m.start()<documents[i][1]
    for m in BARE_PASSPORT.finditer(text):
        if not document_value(m):add(m,'GOVERNMENT_ID_CANDIDATE')
    for m in BUSINESS_LABELED.finditer(text):add(m,'BUSINESS_ID_CANDIDATE','value')
    for m in TEN_DIGITS.finditer(text):
        # Korean business registration checksum is a candidate signal, not verification.
        d=list(map(int,m[0]))
        if not document_value(m) and len(set(d))>1 and (
            sum(a*b for a,b in zip(d[:9],(1,3,7,1,3,7,1,3,5))) + d[8]*5//10 + d[9]
        ) % 10 == 0 and not re.match(r'[ 	]*(?:원|KRW)',text[m.end():],re.I):
            add(m,'BUSINESS_ID_CANDIDATE')
    for m in COMPACT_ACCOUNT.finditer(text):
        if not document_value(m) and not compact_log_time(text,m) and not re.match(r'[ 	]*(?:원|KRW)',text[m.end():],re.I):
            add(m,'ACCOUNT_CANDIDATE')
    for m in ACCOUNT.finditer(text):
        if not document_value(m):add(m,'ACCOUNT_CANDIDATE')
    for m in GROUPED_ID.finditer(text):
        digits = re.findall(r'[0-9]+', m[0])
        if not document_value(m) and 10 <= sum(map(len,digits)) <= 16 and len(set(digits)) > 1:
            add(m,'ACCOUNT_CANDIDATE')
    for m in CARD_DIGITS.finditer(text):
        if len(set(m[0])) > 1 and luhn(m[0]) and not compact_log_time(text,m):add(m,'CARD_CANDIDATE')
    for m in ACCOUNT_LABELED.finditer(text):add(m,'ACCOUNT_CANDIDATE','value')
    for m in CARD_LABELED.finditer(text):
        if 13 <= sum('0' <= ch <= '9' for ch in m['value']) <= 19:
            add(m,'CARD_CANDIDATE','value')
    # Grouped payment-card candidates are masked even when mistyped: a
    # checksum would turn a typing error into an unredacted value.
    for m in CARD_GROUPED.finditer(text):add(m,'CARD_CANDIDATE')
    if mask_amounts:
        for m in AMOUNT.finditer(text):add(m,'FINANCIAL_AMOUNT','value')
    for m in VEHICLE.finditer(text):add(m,'VEHICLE_NUMBER')
    for m in CUSTOMER_ID.finditer(text):
        if any(ch.isdigit() for ch in m['value']):add(m,'CUSTOMER_IDENTIFIER','value')
    for rule, version in ((IPV4,4),(IPV6,6)):
        for m in rule.finditer(text):
            candidate=m[0].rstrip('.')
            if version == 6 and not any(ch.isdigit() or ch.lower() in 'abcdef' for ch in candidate):continue
            if version == 4 and VERSION_HINT.search(text[max(0,m.start()-20):m.start()]):continue
            try:
                if ipaddress.ip_address(candidate).version==version:
                    hits.append((m.start(), m.start()+len(candidate),'IP_ADDRESS'))
            except ValueError:
                pass
    # A bare number-number호 could be a document/article number, so require
    # address context for that form. Explicit 동…호 is strong on its own.
    unit_pairs = list(UNIT_PAIR.finditer(text))
    for m in unit_pairs:
        # Preserve legacy masking of a preceding complex label for a plain
        # token boundary. Do not swallow a prose word before particle forms.
        start=m.start('unit')
        before=text[max(text.rfind('\n',0,start)+1,start-120):start]
        if OFFICE_UNIT_HINT.search(before) and not ADDRESS_HINT.search(before):
            continue
        span = 0 if TOKEN_END_RE.match(text,m.end()) else 'unit'
        add(m,'ADDRESS_CANDIDATE',span)
    unit_shapes = sorted([m.span('unit') for m in unit_pairs]
                         + [m.span() for rule in (UNIT_DASH, UNIT) for m in rule.finditer(text)])
    # A number followed by the particle 로 is not a road. Potential unit
    # shapes suppress this overlap even if insufficiently contextual to mask.
    protected=sorted(documents+unit_shapes+[(a,b) for a,b,k in hits
                     if k in {'ACCOUNT_CANDIDATE','CARD_CANDIDATE','KOREAN_ID_CANDIDATE','PHONE'}])
    cursor=0
    roads=[]
    for m in ROAD.finditer(text):
        while cursor<len(protected) and protected[cursor][1]<=m.start():cursor+=1
        if cursor<len(protected) and protected[cursor][0]<m.end():continue
        roads.append(m)
        add(m,'ADDRESS_CANDIDATE')
    for m in LOT.finditer(text):add(m,'ADDRESS_CANDIDATE')
    for m in LOCALITY.finditer(text):
        # Only locality candidates directly modifying a branch; neither
        # street/lot patterns nor explicitly labelled addresses are exempted.
        before = text[max(0,m.start()-36):m.start()]
        if not (BRANCH_AFTER.match(text,m.end()) and not PERSONAL_ADDRESS_BEFORE.search(before)):
            add(m,'ADDRESS_CANDIDATE')
    unit_starts = [a for a,_ in unit_shapes]
    for m in LABELED_ROAD_NO_NUMBER.finditer(text):
        i = bisect_right(unit_starts,m.end('value')-1)-1
        if i<0 or unit_shapes[i][1] <= m.start('value'):
            add(m,'ADDRESS_CANDIDATE','value')
    unit_ends = {m.end('unit') for m in unit_pairs}
    for rule in (UNIT_DASH, UNIT):
        for m in rule.finditer(text):
            if document_value(m) or m.end() in unit_ends:
                continue
            line_start = text.rfind('\n', 0, m.start())+1
            before = text[max(line_start,m.start()-120):m.start()]
            if ADDRESS_HINT.search(before) or any(line_start <= r.end() <= m.start()
                     and m.start()-r.end() <= 120 for r in roads):
                add(m,'ADDRESS_CANDIDATE')
                if rule is UNIT_DASH:
                    unit_ends.add(m.end())
    for m in SPOKEN.finditer(text):
        digits=''.join(KD[c] for c in m[0] if c in KD)
        if re.fullmatch(PHONE_PREFIX+r'\d{8}',digits):add(m,'PHONE')
    for m in MAIL.finditer(text):add(m,'EMAIL')
    columns=dob_columns(text);column_starts=[a for a,_ in columns]
    def in_column(m):
        i=bisect_right(column_starts,m.start())-1
        return i>=0 and m.start()<columns[i][1]
    for a,b in columns:hits.append((a,b,'BIRTH_DATE'))
    for m in DOB.finditer(text):
        y,mo,d=m['y'],m['m'],m['d']
        # An unlabeled ordinary date is not masked. A context-person in the same
        # short sentence and a calendar-valid date gets a higher-recall candidate.
        nearby=text[max(0,m.start()-36):min(len(text),m.end()+16)]
        if not valid_date(y,mo,d):continue
        if DOB_HINT.search(nearby) or in_column(m) or re.match(r'[ \t]*생(?![가-힣])',text[m.end():]):add(m,'BIRTH_DATE')
        elif any(k.startswith('PERSON_') and 0<=m.start()-b<=16 and not re.search(r'[\n.!?]',text[b:m.start()]) for a,b,k in hits):
            add(m,'DATE_CANDIDATE')
    for m in DOB_SHORT.finditer(text):
        if not (DOB_HINT.search(text[max(0,m.start()-24):m.start()]) or in_column(m)):continue
        if date_shape(m[0]):add(m,'BIRTH_DATE')
    return sorted(set(hits))

def imported_candidates(text,data):
    # Output from an independently configured local detector. Exact byte-level
    # source hash plus Unicode code-point offsets. Input is never sent to a detector.
    if not isinstance(data,dict) or set(data)!={'source_sha256','spans'} or data['source_sha256']!=hashlib.sha256(text.encode('utf-8')).hexdigest():
        raise ValueError('context evidence mismatch')
    if not isinstance(data['spans'],list) or len(data['spans'])>10000:raise ValueError('context evidence limit')
    out=[]
    for s in data['spans']:
        if not isinstance(s,dict) or set(s)!={'start','end','kind'}:raise ValueError('context evidence keys')
        a,b,k=s['start'],s['end'],s['kind']
        if type(a) is not int or type(b) is not int or not 0<=a<b<=len(text) or not isinstance(k,str) or k not in KIND:
            raise ValueError('context evidence span')
        out.append((a,b,k))
    return out

def masking_tape_rules(text,guard):
    # The supported adapter is pinned to the default no-model detector set and
    # gets no access to any sockets (Linux guard was installed before importing).
    if guard!='linux_no_new_sockets':raise ValueError('optional detector needs network isolation')
    from maskingtape import Pipeline, __version__
    if __version__!='0.4.1':raise ValueError('unverified detector release')
    rules=Pipeline()
    if any(getattr(d,'calls_model',True) for d in rules.detectors):
        raise ValueError('unexpected model-based detector')
    mapping={'phone':'PHONE','account':'ACCOUNT_CANDIDATE','name':'PERSON_CONTEXT',
             'birthdate':'BIRTH_DATE','birth_date':'BIRTH_DATE','email':'EMAIL'}
    hits=[]
    for r in rules.scan(text):
        if type(r.start) is not int or type(r.end) is not int or not 0<=r.start<r.end<=len(text) or text[r.start:r.end]!=r.text:
            raise ValueError('unverified upstream offsets')
        hits.append((r.start,r.end,mapping.get(r.kind,'UPSTREAM_PII')))
    return hits

def redact(text,hits):
    merged=[]
    for a,b,k in sorted(set(hits)):
        if merged and a<merged[-1][1]:
            merged[-1][1]=max(merged[-1][1],b);merged[-1][2].add(k)
        else:merged.append([a,b,{k}])
    out=[]; pos=0
    for a,b,k in merged:
        out.extend([text[pos:a],'[가림:'+','.join(sorted(k))+']']);pos=b
    out.append(text[pos:])
    return ''.join(out),dict(sorted(Counter(k for _,_,k in set(hits)).items()))

def bounded_bytes(path):
    if not path.is_file():raise ValueError('local source required')
    with path.open('rb') as h:
        b=h.read(MAX_BYTES+1)
    if len(b)>MAX_BYTES:raise ValueError('file too large')
    return b

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    p.add_argument('--preview',type=Path,help='optional NEW local UTF-8 text file; never uploaded')
    p.add_argument('--local-context-spans',type=Path,help='optional vetted offline detector offsets; never self-executes a detector')
    p.add_argument('--maskingtape-rules',action='store_true',help='optional vetted MaskingTape 0.4.1, local no-model rules on Linux')
    p.add_argument('--mask-amounts',action='store_true',help='Include financial amounts in masking')
    a=p.parse_args()
    try:
        guard=offline()
        if a.source.suffix.lower()!='.txt':raise ValueError('explicit UTF-8 text only')
        source=bounded_bytes(a.source); text=source.decode('utf-8')
        if not text.strip() or '\x00' in text:raise ValueError('invalid UTF-8 text')
        hits=local_candidates(text,mask_amounts=a.mask_amounts)
        if a.maskingtape_rules: hits+=masking_tape_rules(text,guard)
        if a.local_context_spans: hits+=imported_candidates(text,json.loads(bounded_bytes(a.local_context_spans)))
        rendered,counts=redact(text,hits)
        # Zero hits still require manual review: make no share-looking copy.
        uncertain=count_uncertain_customer_names(rendered)
        if a.preview and counts:
            if a.preview.suffix.lower()!='.txt' or a.preview.resolve()==a.source.resolve():raise ValueError('new local text file required')
            with a.preview.open('xb') as z:z.write(rendered.encode('utf-8'))
        print(json.dumps({'state':'LOCAL_ONLY' if uncertain else 'REVIEW_REQUIRED' if counts else 'NO_CANDIDATES_REVIEW_REQUIRED',
                          'counts':counts,'customer_name_review_candidates':uncertain,'network_guard':guard}))
    except Exception:
        print('BLOCKED_REVIEW_REQUIRED: verify the local source or candidate file.',file=sys.stderr)
        return 2
    return 0
if __name__=='__main__':sys.exit(main())
