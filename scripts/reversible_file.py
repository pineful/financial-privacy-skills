"""Offline, reversible masking with one encrypted mapping per output file.

Never send an original, mapping, identity, or restored file to a model.
"""
import argparse
import base64
import csv
from contextlib import contextmanager
from datetime import date, datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace

from customer_label_review import CustomerLabelReview
from identity_pair_review import IdentityPairReview
from identity_residual_review import UnresolvedIdentity, shape_only_masks
from ko_text_review import AMOUNT_FIELD, DOCUMENT_ID, GENERAL_PRODUCTS, count_uncertain_customer_names, local_candidates, imported_candidates
from local_no_egress import SafeArguments, require_no_egress
from structured_review import field, normalize
from result_rehydration import UnsafeResultText

MAX_SOURCE = 500_000
MAX_ARTIFACT = 12_000_000
MAX_SLOTS = 10000
SUFFIXES = {'.txt', '.md', '.markdown', '.csv', '.tsv', '.json', '.jsonl'}
RECEIPT = 'financial-privacy-map-v1'
XLSX_RECEIPT = 'financial-privacy-xlsx-v1'
XLSX_RESULT_RECEIPT = 'financial-privacy-xlsx-result-v1'
MAX_WORKBOOK = 5_000_000
CUSTOMER_REVIEW_FORMATS = {'.txt','.md','.markdown','.xlsx'}
WINDOWS = sys.platform == 'win32'
PLAIN_IDENTITY = 'identity.agekey'
ENCRYPTED_IDENTITY = 'identity.agekey.age'
AGE_HEADER = b'age-encryption.org/v1\n'
RECIPIENT = re.compile(r'age1pq1[023456789acdefghjklmnpqrstuvwxyz]{1800,2400}\Z')
TOKEN = re.compile(r'ZPRIV2_[0-9a-f]{32}_[0-9a-f]{32}_END\Z')
HEX = re.compile(r'[0-9a-f]{64}\Z')
ISSUED_TOKEN = re.compile(r'ZPRIV2_[0-9a-f]{32}_[0-9a-f]{32}_END')
RESIDUAL_NUMBERS = re.compile(r'(?<![0-9])(?:[0-9]{6}[ \t]*[-‐‑‒–−.][ \t]*[0-9]{7}(?![0-9])|[0-9]{8,}(?![0-9]))')

def residual_number_runs(text):
    # Report a count, never the values. Not a clearance signal.
    return sum(1 for _ in RESIDUAL_NUMBERS.finditer(ISSUED_TOKEN.sub(' ',text)))

def digest(value):
    return hashlib.sha256(value).hexdigest()

def config():
    if WINDOWS:
        from windows_local_security import config_root
        return config_root()
    root = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home()/'.config')
    if not root.is_absolute():
        raise ValueError('absolute config directory required')
    return root/'financial-privacy'

def read_regular(p, limit, private=False):
    if WINDOWS:
        from windows_local_security import require_local, check_private
        p = require_local(p)
        if private:
            check_private(p.parent)
            # Distinguish a missing leaf from a bad ACL only after the
            # parent is verified private. Existing leaves still require ACL checks.
            check_private(p, report_missing=True)
    fd = os.open(p, os.O_RDONLY | getattr(os, 'O_BINARY', 0)
                 | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
    with os.fdopen(fd, 'rb') as inp:
        st = os.fstat(inp.fileno())
        if not stat.S_ISREG(st.st_mode) or not 0 < st.st_size <= limit:
            raise ValueError('file bounds')
        if private and not WINDOWS and (st.st_uid != os.getuid() or st.st_mode & 0o077):
            raise ValueError('keys must be owner-only')
        b = inp.read(limit+1)
        if not 0 < len(b) <= limit:
            raise ValueError('file changed or out of bounds')
        return b

def write_new(path, data):
    # Use a private sibling and atomically expose the complete file without overwrite.
    if WINDOWS:
        from windows_local_security import require_local, restrict_private
        path = require_local(path)
    fd, temp = tempfile.mkstemp(prefix='.privacy-stage-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            if WINDOWS:
                restrict_private(Path(temp))
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.link(temp,path,follow_symlinks=False)
    finally:
        os.unlink(temp)

class CryptoDependencyError(ValueError):
    """Missing or incompatible local binary; do not expose paths or stderr."""

class IdentityProtectionError(ValueError):
    """A local interactive identity operation could not be completed safely."""

def crypto(program, args=(), payload=None, *, interactive=False):
    if interactive and not (sys.stdin.isatty() and sys.stderr.isatty()):
        raise IdentityProtectionError('interactive terminal required')
    binary = shutil.which(program)
    if not binary:
        raise CryptoDependencyError('verified age runtime required')
    if WINDOWS:
        from windows_local_security import require_local
        binary = str(require_local(Path(binary)))
    try:
        version = subprocess.run([binary,'--version'],stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=5,check=False)
    except (OSError,subprocess.TimeoutExpired):
        raise CryptoDependencyError('verified age runtime required') from None
    if version.returncode or version.stdout.strip() != b'v1.4.0':
        raise CryptoDependencyError('verified age runtime required')
    p = subprocess.run([binary,*args], input=payload, stdout=subprocess.PIPE,
                       stderr=None if interactive else subprocess.PIPE, timeout=180 if interactive else 25, check=False)
    if p.returncode or not 0 < len(p.stdout) <= MAX_ARTIFACT:
        if interactive:
            raise IdentityProtectionError('interactive age operation failed')
        raise ValueError('age operation failed')
    return p.stdout

def recipient(data):
    p = [s.strip() for s in data.decode('ascii').splitlines() if s.strip() and not s.startswith('#')]
    if len(p) != 1 or not RECIPIENT.fullmatch(p[0]):
        raise ValueError('one native age post-quantum recipient required')
    return p[0]

def setup(*, encrypt_identity=False):
    directory = config()
    if WINDOWS:
        from windows_local_security import require_local, restrict_private, check_private
        directory = require_local(directory)
    try:
        directory.mkdir(mode=0o700,parents=True,exist_ok=False)
    except FileExistsError:
        pass
    else:
        if WINDOWS:
            restrict_private(directory)
    info = directory.lstat()
    if WINDOWS:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError('private configuration directory required')
        check_private(directory)
    elif not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError('private configuration directory required')
    private = directory/(ENCRYPTED_IDENTITY if encrypt_identity else PLAIN_IDENTITY)
    other = directory/(PLAIN_IDENTITY if encrypt_identity else ENCRYPTED_IDENTITY)
    public = directory/'recipient.agepub'
    if any(os.path.lexists(path) for path in (private, other, public)):
        raise ValueError('existing keys; no replacement')
    key = crypto('age-keygen')
    # Derive public half through stdin; private never appears in argv or stdout.
    pub = recipient(crypto('age-keygen',['-y'],key))
    stored = (crypto('age',['--passphrase'],key,interactive=True) if encrypt_identity else key)
    if encrypt_identity and not is_encrypted_identity(stored):
        raise IdentityProtectionError('wrapped identity not verified')
    write_new(private,stored)
    try:
        write_new(public,(pub+'\n').encode('ascii'))
    except Exception:
        private.unlink(missing_ok=True)
        raise
    return {'state':'LOCAL_KEYS_READY','identity_storage':('AGE_PASSPHRASE' if encrypt_identity else 'OWNER_ONLY_PLAINTEXT')}

ADDRESS_POLICIES = ('mask','keep','dong')
PHYSICAL_ADDRESS = {normalize(s) for s in (
    '주소','자택주소','도로명주소','지번주소','고객주소','거주지','배송지','배송주소',
    '사업장주소','우편주소','address','street address','mailing address')}
PROMPT_HEADINGS = {normalize(s) for s in ('요청','작업','지시','task','request','instruction','instructions')}
NOTE_FIELD = re.compile(r'(?m)^(?P<key>[^:\r\n：]{1,80})(?P<sep>[:：])[ \t]*(?P<value>[^\r\n]+)')
DONG_PREFIX = re.compile(
    r'^(?:[가-힣]{2,15}(?:시|도|군|구)[ \t]+){1,4}'
    r'[가-힣][가-힣0-9]{0,19}동(?=$|[ \t,])')


# Propagate only distinctive local values, not arbitrary dates, amounts or
# entire memo cells. The index avoids one document scan per distinct value.
PROPAGATED_KINDS = {'PERSON_CONTEXT', 'PHONE', 'ACCOUNT_CANDIDATE',
                    'CARD_CANDIDATE', 'KOREAN_ID_CANDIDATE', 'GOVERNMENT_ID_CANDIDATE', 'EMAIL',
                    'CUSTOMER_IDENTIFIER','VEHICLE_NUMBER','IP_ADDRESS'}
PROPAGATED_FIELDS = {'NAME', 'ACCOUNT', 'CARD', 'PHONE', 'IDENTIFIER'}
NAME_TAIL = re.compile(r'(?:고객(?:님)?|씨|님|에게|께서|으로|이랑|와|과|을|를|은|는|이|가|도|께|만)(?![가-힣])')
PROBE_WORD = re.compile(r'[가-힣]{2,}|[0-9]+|[A-Za-z0-9_]+')

def index_values(values):
    from ko_text_review import NON_NAME_FIELD_VALUE, NOT_PERSON, SURNAMES
    index = {}
    for value in values:
        value = value.strip()
        if not 2 <= len(value) <= 120:
            continue
        if re.fullmatch(r'[가-힣]{2,6}',value):
            if len(value)==2 and not re.fullmatch(r'(?:'+SURNAMES+r')[가-힣]',value):
                continue
            if value in NOT_PERSON | NON_NAME_FIELD_VALUE:
                continue
        elif len(value) < 8 or not (sum(c.isascii() and c.isdigit() for c in value) >= 8
                  or re.fullmatch(r'[\w.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}',value)
                  or re.fullmatch(r'[A-Za-z][0-9]{3}[A-Za-z][0-9]{4}',value)
                  or re.fullmatch(r'[A-Za-z]{3,20}[-_][0-9]{3,30}',value)):
            continue
        if not PROBE_WORD.match(value):
            # Punctuation-leading values remain covered by their direct rules.
            continue
        key = value[:3] if re.fullmatch(r'[가-힣]+',value) else value[:8]
        index.setdefault(key,set()).add(value)
    if sum(map(len,index.values())) > MAX_SLOTS or any(len(v)>512 for v in index.values()):
        raise ValueError('too many repeated candidate values to review safely')
    return index

def repeated_values(text, index):
    if not index:
        return
    for start in range(len(text)-1):
        widths = (2,3) if re.fullmatch(r'[가-힣]',text[start]) else (8,)
        choices = (v for width in widths for v in index.get(text[start:start+width],()))
        for value in choices:
            if not text.startswith(value,start):
                continue
            end = start+len(value)
            before = text[start-1] if start else ''
            after = text[end] if end < len(text) else ''
            if re.fullmatch(r'[가-힣]+',value):
                if len(value)==2 and not re.match(r'[ \t]+고객(?:님)?(?=$|[^가-힣]|(?:은|는|이|가|과|도|께|를|을|에게)(?=$|[^가-힣]))',text[end:]):
                    continue
                if re.fullmatch(r'[가-힣]',before):
                    continue
                if re.fullmatch(r'[가-힣]',after) and not NAME_TAIL.match(text,end):
                    continue
            elif re.fullmatch(r'[0-9]',value[0]) and re.fullmatch(r'[0-9]',value[-1]):
                if re.fullmatch(r'[0-9]',before) or re.fullmatch(r'[0-9]',after):
                    continue
            elif re.fullmatch(r'[A-Za-z0-9_]',before) or re.fullmatch(r'[A-Za-z0-9_]',after):
                continue
            yield start,end,False

def is_plain_amount(value):
    raw = str(value).strip()
    return bool(AMOUNT_FIELD.fullmatch(raw) and not local_candidates(raw))

def known_note_metadata(key, value):
    """Only narrow, typed generic fields; free-text values remain protected."""
    label = normalize(key)
    v = value.strip()
    if label in ('상품','상품유형','상품종류'):
        if v in GENERAL_PRODUCTS:
            return True
        m = re.fullmatch(r'(정기예금|정기적금)[ \t]+([1-9][0-9]?)[ \t]*개월',v)
        return m is not None and 1 <= int(m[2]) <= 60
    if label in ('금리','적용금리','이율'):
        return re.fullmatch(r'(?:연[ \t]*)?(?:100|[0-9]{1,2})(?:\.[0-9]{1,3})?[ \t]*%',v) is not None
    if label in ('상담일시','상담일자','상담일','상담시간'):
        m = re.fullmatch(r'([0-9]{4})[-.]([0-9]{2})[-.]([0-9]{2})(?:[ T](?:[01][0-9]|2[0-3]):[0-5][0-9](?::[0-5][0-9])?)?',v)
        if m:
            try:
                date(*map(int,m.groups()))
            except ValueError:
                return False
            return True
        return label == '상담시간' and re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]',v) is not None
    return False


def offsets_plain(s, extra, address_policy='mask', *, prompt=False, workbook_index=None, mask_amounts=False, review_note_spans=False):
    if address_policy not in ADDRESS_POLICIES:
        raise ValueError('unsupported address policy')
    fields = list(NOTE_FIELD.finditer(s))
    if address_policy != 'mask':
        # Do not apply an exception to unlabeled prose or multiline fields.
        lines = [line for line in s.splitlines() if line.strip()]
        labels = [normalize(line['key']) for line in fields]
        if (not lines or len(lines) != len(fields) or not all(labels) or len(set(labels)) != len(labels)
                or any(NOTE_FIELD.fullmatch(line) is None or line[:1].isspace() for line in lines)):
            raise ValueError('address exceptions require a one-line-per-field note')
    exceptions = []
    whole = []
    seeds = []
    for line in fields:
        # A raw IPv6 address is prose, not a key/value pair.
        if re.match(r'^[0-9a-f]*:',line[0],re.I) and any(k=='IP_ADDRESS' for _,_,k in local_candidates(line[0])):
            continue
        key, value = line['key'].strip(),line['value']
        a,b = line.span('value')
        if normalize(key) in PHYSICAL_ADDRESS:
            if address_policy == 'keep':
                exceptions.append((a,b))
                continue
            if address_policy == 'dong':
                prefix = DONG_PREFIX.match(value)
                if prefix:
                    cutoff = a+prefix.end()
                    exceptions.append((a,cutoff))
                    if cutoff < b:
                        whole.append((cutoff,b,False))
                    continue
            whole.append((a,b,False))
        elif (key=='STATUS' and value in {'PARTIAL','RECEIVED','PENDING'}) or (
                key=='NEXT' and value in {'1400','1500','1600'}):
            continue
        elif re.search(r'[.!?。！？][ \t]+', key) and field(key)=='UNKNOWN':
            # A colon following a completed sentence inside prose is not a
            # record header. Keep the sentence and apply the independent scan.
            continue
        elif prompt and normalize(key) in PROMPT_HEADINGS:
            # A syntactic heading is not a privacy exception. The independent
            # whole-text scan below still examines every value under it.
            continue
        elif DOCUMENT_ID.fullmatch(line[0]):
            # Preserve a clear document ID as labelled; free text/other sensitive values still win below.
            continue
        elif known_note_metadata(key,value) or (review_note_spans and field(key)=='FREE_TEXT'):
            # All retained text still goes through the independent scan.
            continue
        elif field(key)=='FINANCIAL' and not mask_amounts and is_plain_amount(value):
            continue
        elif field(key)!='UNKNOWN':
            if field(key) in PROPAGATED_FIELDS:
                seeds.append(value)
            whole.append((a,b,False))
        else:
            whole.append((*line.span(),False))
    # Only suppress the ADDRESS rule inside the requested address field.
    # Phone, email, and independently reviewed local spans still win.
    candidates = local_candidates(s,mask_amounts=mask_amounts)
    whole.extend((a,b,False) for a,b,kind in candidates
                 if kind != 'ADDRESS_CANDIDATE' or not any(lo<=a and b<=hi for lo,hi in exceptions))
    if extra:
        imported = imported_candidates(s,extra)
        whole.extend((a,b,False) for a,b,_ in imported)
        candidates.extend(imported)
    seeds.extend(s[a:b] for a,b,kind in candidates if kind in PROPAGATED_KINDS)
    whole.extend(repeated_values(s,index_values(seeds)))
    if workbook_index:
        whole.extend(repeated_values(s,workbook_index))
    return whole

def supplied_terms(text, terms):
    """Exact, local glossary for organization names, aliases, or custom identifiers."""
    if not isinstance(terms,str) or len(terms.encode('utf-8')) > 32_768:
        raise ValueError('term file bounds')
    words=sorted({line.strip() for line in terms.splitlines() if line.strip()})
    if not 0 < len(words) <= 250 or any(not 2 <= len(w) <= 200 or '\0' in w for w in words):
        raise ValueError('term count or length')
    hits=[]
    for word in words:
        # Deliberately allow overlapping terms; existing span merger hides the union.
        off=0
        while (start:=text.find(word,off)) >= 0:
            hits.append((start,start+len(word),False))
            if len(hits)>MAX_SLOTS:
                raise ValueError('too many matched terms')
            off=start+1
    return hits


def offsets_json(s, jsonl, mask_amounts=False):
    decoder=json.JSONDecoder(parse_constant=lambda _:(_ for _ in ()).throw(ValueError('invalid JSON literal')))
    out=[]
    def scan(part, base):
        def ws(i):
            while i<len(part) and part[i] in ' \t\r\n': i+=1
            return i
        def value(i,d,plain_amount=False):
            if d>24:raise ValueError('nesting')
            i=ws(i)
            if i==len(part):raise ValueError('missing JSON value')
            if part[i] in '[{':
                obj=part[i]=='{';end='}' if obj else ']'
                i=ws(i+1);seen=set()
                if i<len(part) and part[i]==end:return i+1
                while True:
                    if obj:
                        start=i
                        key,i=decoder.raw_decode(part,i)
                        if not isinstance(key,str) or key in seen:raise ValueError('bad or duplicate JSON key')
                        seen.add(key)
                        if field(key)=='UNKNOWN':
                            out.append((base+start,base+i,True))
                        i=ws(i)
                        if i>=len(part) or part[i]!=':':raise ValueError('missing JSON colon')
                        i+=1
                    i=ws(value(i,d+1,obj and field(key)=='FINANCIAL' and not mask_amounts))
                    if i>=len(part):raise ValueError('unclosed JSON')
                    if part[i]==end:return i+1
                    if part[i]!=',':raise ValueError('bad JSON separator')
                    i=ws(i+1)
            else:
                decoded,end=decoder.raw_decode(part,i)
                if not (plain_amount and is_plain_amount(decoded)):
                    out.append((base+i,base+end,True))
                if len(out)>MAX_SLOTS:raise ValueError('too many values')
                return end
        start=ws(0)
        if start==len(part) or part[start] not in '[{':raise ValueError('JSON object or array required')
        if ws(value(start,0))!=len(part):raise ValueError('extra JSON data')
    if jsonl:
        n=0
        for line in s.splitlines(keepends=True):
            if line.strip():scan(line,n)
            n+=len(line)
    else:scan(s,0)
    return out

def offsets_table(s, sep, layout, mask_amounts=False):
    # Validate CSV/TSV with the standard parser, then map exact source lexemes.
    rows=list(csv.reader(io.StringIO(s,newline=''),strict=True,delimiter=sep))
    if not rows or not rows[0] or sum(map(len,rows))>MAX_SLOTS:
        raise ValueError('table bounds')
    if layout=='pairs':
        if any(len(r)!=2 or not r[0].strip() for r in rows):raise ValueError('expected two columns')
    elif len(rows)<2 or any(len(r)!=len(rows[0]) for r in rows) or not all(v.strip() for v in rows[0]):
        raise ValueError('rectangular table required')
    if layout=='columns' and len({v.strip() for v in rows[0]})!=len(rows[0]):
        raise ValueError('duplicate headings')
    records=[]
    i=0
    while i<len(s):
        rec=[]
        while True:
            start=i
            if i<len(s) and s[i]=='"':
                i+=1
                while i<len(s):
                    if s[i]=='"':
                        i+=1
                        if i>=len(s) or s[i]!='"':break
                    i+=1
                else:raise ValueError('unclosed quoted field')
                if i<len(s) and s[i] not in sep+'\r\n':raise ValueError('extra characters')
            else:
                while i<len(s) and s[i] not in sep+'\r\n':
                    if s[i]=='"':raise ValueError('ambiguous quoting')
                    i+=1
            rec.append((start,i))
            if i>=len(s) or s[i]!=sep:break
            i+=1
        records.append(rec)
        if i<len(s) and s[i]=='\r':i+=1
        if i<len(s) and s[i]=='\n':i+=1
    if [len(r) for r in rows]!=[len(r) for r in records]:
        raise ValueError('ambiguous field positions')
    out=[]
    for i,(row,rec) in enumerate(zip(rows,records)):
        for j,(v,(a,b)) in enumerate(zip(row,rec)):
            label = (i==0 if layout=='columns' else j==0)
            header=(rows[0][j] if layout=='columns' else row[0])
            if not label and not mask_amounts and field(header)=='FINANCIAL' and is_plain_amount(v):
                continue
            if not label or field(v)=='UNKNOWN':
                if b>a:out.append((a,b,False))
    return out

def merged_hits(hits):
    cooked=[]
    for a,b,quote in sorted(set(hits)):
        if not 0<=a<b:raise ValueError('invalid offsets')
        if cooked and a<cooked[-1][1]:
            if quote or cooked[-1][2]:raise ValueError('overlapping structured values')
            cooked[-1]=(cooked[-1][0],max(b,cooked[-1][1]),False)
        else:cooked.append((a,b,quote))
    return cooked

def make_mask(raw,suffix,layout,extra=None,*,address_policy='mask',prompt=False,terms=None,mask_amounts=False,review_note_spans=False,customer_review=None,identity_review=None):
    if terms is not None and not prompt:
        raise ValueError('term list is supported by prompt mode only')
    if prompt and (suffix != '.txt' or address_policy != 'mask'):
        raise ValueError('prompt requires plain TXT and full address masking')
    if address_policy != 'mask' and suffix != '.txt':
        raise ValueError('address exceptions are TXT-only')
    text=raw.decode('utf-8')
    if '\0' in text or not text.strip():raise ValueError('not UTF-8 text')
    bom=int(text.startswith('\ufeff'));s=text[bom:]
    if suffix in ('.json','.jsonl'):
        if extra:raise ValueError('external spans are text-only')
        hits=offsets_json(s,suffix=='.jsonl',mask_amounts)
    elif suffix in ('.csv','.tsv'):
        if extra:raise ValueError('external spans are text-only')
        hits=offsets_table(s,'\t' if suffix=='.tsv' else ',',layout,mask_amounts)
    elif suffix in ('.txt','.md','.markdown'):
        if suffix in ('.md','.markdown') and re.search(r'(?m)^(?:\s*\||[ :|-]*---[ :|-]*\|)',s):
            raise ValueError('Markdown table is not a reversible plain note')
        if bom and extra:raise ValueError('external spans require UTF-8 without BOM')
        hits=offsets_plain(s,extra,address_policy,prompt=prompt,mask_amounts=mask_amounts,review_note_spans=review_note_spans)
        if terms is not None:
            hits.extend(supplied_terms(s,terms))
    else:raise ValueError('unsupported default reversible format')
    if identity_review is not None and identity_review.preview:
        identity_review.apply(s,merged_hits(hits),offset=bom)
        return identity_review.finish()
    if customer_review is not None:
        hits = merged_hits(hits)
        names = list(customer_review.spans(s, hits, 'text', offset=bom))
        plan = customer_review.finish()
        if customer_review.preview:
            return plan
        hits.extend(names)
    hits=merged_hits(hits)
    if suffix in ('.txt','.md','.markdown'):
        if identity_review is None:
            hits=merged_hits(hits+shape_only_masks(s,hits))
        else:
            hits=merged_hits(hits+identity_review.apply(s,hits,offset=bom))
            identity_review.finish()
    hits=[(a+bom,b+bom,q) for a,b,q in hits]
    if not hits and suffix in {'.txt','.md','.markdown'} and customer_review is None and count_uncertain_customer_names(s):
        raise ValueError('ambiguous short customer labels')
    if not hits or len(hits)>MAX_SLOTS:
        raise ValueError('no verified candidates, or too many')
    for _ in range(8):
        job=secrets.token_hex(16);prefix=f'ZPRIV2_{job}_'
        if prefix not in text:break
    else:raise ValueError('token namespace collision')
    buf=[];m=[];pos=cursor=0;used=set()
    for a,b,quote in hits:
        if b>len(text):raise ValueError('out of bounds')
        unchanged=text[pos:a];buf.append(unchanged);cursor+=len(unchanged)
        for _ in range(8):
            token=f'{prefix}{secrets.token_hex(16)}_END'
            if token not in used:break
        else:raise ValueError('slot collision')
        used.add(token)
        new=json.dumps(token) if quote else token
        m.append({'pos':cursor,'token':token,'replacement':new,'original':text[a:b]})
        buf.append(new);cursor+=len(new);pos=b
    buf.append(text[pos:])
    masked=''.join(buf).encode('utf-8')
    return masked,{'format':RECEIPT,'job':job,'suffix':suffix,'masked_sha256':digest(masked),
                   'original_sha256':digest(raw),'slots':m}

def make_xlsx_mask(raw, layout, *, stats=None, mask_amounts=False, review_note_spans=False, result_only=False, customer_review=None, identity_review=None):
    from reversible_xlsx import project_xlsx
    job = secrets.token_hex(16)
    slots = []
    used = set()

    def token(original):
        if len(slots) >= MAX_SLOTS:
            raise ValueError('too many workbook spans')
        t = f'ZPRIV2_{job}_{secrets.token_hex(16)}_END'
        if t in used:
            raise ValueError('workbook token collision')
        used.add(t)
        slots.append({'token': t, 'original': original})
        return t

    workbook_index = {}

    def collect(values):
        workbook_index.update(index_values(values))

    def cell(text, location=None):
        parts = []
        pos = 0
        hits = merged_hits(offsets_plain(text, None, workbook_index=workbook_index,
                                         mask_amounts=mask_amounts, review_note_spans=review_note_spans))
        if identity_review is not None and identity_review.preview:
            identity_review.apply(text,hits,location)
            return ''
        if customer_review is not None:
            names = list(customer_review.spans(text, hits, 'xlsx:'+':'.join(map(str,location))))
            if names:
                hits = merged_hits(hits+names)
            if customer_review.preview:
                return ""
        if identity_review is None:
            hits=merged_hits(hits+shape_only_masks(text,hits,location))
        else:
            hits=merged_hits(hits+identity_review.apply(text,hits,location))
        for a, b, _ in hits:
            parts.extend((text[pos:a], token(text[a:b])))
            pos = b
        result = ''.join(parts) + text[pos:]
        if stats is not None:
            stats['residual_number_runs'] += residual_number_runs(result)
            if customer_review is None:
                stats['customer_name_review_candidates'] = stats.get('customer_name_review_candidates',0)+count_uncertain_customer_names(result)
        return result

    masked = project_xlsx(raw, cell, layout=layout, redact_value=token, collect_values=collect, keep_amount=None if mask_amounts else is_plain_amount,
                          selective_notes=review_note_spans, with_coordinates=True)
    if identity_review is not None:
        plan=identity_review.finish()
        if identity_review.preview:
            return plan
    if customer_review is not None:
        plan = customer_review.finish()
        if customer_review.preview:
            return plan
    if not slots:
        if stats and stats.get('customer_name_review_candidates'):
            raise ValueError('ambiguous short customer labels')
        raise ValueError('no workbook candidates; human review required')
    receipt = {'format': XLSX_RESULT_RECEIPT if result_only else XLSX_RECEIPT,
               'job': job, 'suffix': '.xlsx', 'masked_sha256': digest(masked), 'slots': slots}
    if not result_only:
        receipt.update(original_sha256=digest(raw), original_workbook=base64.b64encode(raw).decode('ascii'))
    return masked, receipt


def require_private_directory(vault):
    if not vault.is_absolute() or vault.is_symlink():
        raise ValueError('private directory required')
    if WINDOWS:
        from windows_local_security import require_local, check_private
        vault = require_local(vault)
        check_private(vault)
    else:
        info = vault.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('private directory required')
    return vault


def private_vault(vault, directory):
    vault = require_private_directory(vault)
    vault = vault.resolve(strict=True)
    preview = directory.resolve()
    if not vault.is_dir() or preview == vault or preview in vault.parents or vault in preview.parents:
        raise ValueError('separate private vault required')
    return vault


def default_vault(directory):
    root = require_private_directory(config())
    if WINDOWS:
        from windows_local_security import restrict_private
    vault=root/'mappings'
    # Reject overlapping output before creating any subdirectory.
    preview=directory.resolve()
    target=vault.resolve()
    if preview==target or preview in target.parents or target in preview.parents:
        raise ValueError('separate private vault required')
    if WINDOWS:
        # Publishing the final name before setting its protected DACL lets
        # another first-use process see the inherited ACL and fail spuriously.
        # Stage an empty directory on the same volume. Windows rename never
        # replaces an existing target. Validate whichever directory won.
        if not vault.exists():
            stage = Path(tempfile.mkdtemp(prefix='.mappings-stage-', dir=root))
            try:
                restrict_private(stage)
                try:
                    stage.rename(vault)
                except FileExistsError:
                    pass
                else:
                    stage = None
            finally:
                if stage is not None:
                    stage.rmdir()
    else:
        vault.mkdir(mode=0o700, exist_ok=True)
    return private_vault(vault,directory)


def mask(path,directory,layout,context,address_policy='mask',source_sha256=None,*,prompt=False,term_file=None,vault_dir=None,mask_amounts=False,legacy_private_pair=False,review_note_spans=False,xlsx_result_only=False,
         review_labels=False,review_digest=None,business_positions=(),name_positions=(),
         review_pairs=False,pair_digest=None,keep_pairs=(),mask_pairs=()):
    ext=path.suffix.lower()
    if prompt and (ext != '.txt' or address_policy != 'mask'):
        raise ValueError('unsupported prompt format or policy')
    if xlsx_result_only and ext != '.xlsx':
        raise ValueError('result-only workbook mode requires XLSX')
    if review_note_spans and ext not in {'.txt','.xlsx'}:
        raise ValueError('selective note review supports TXT and XLSX only')
    if ext not in SUFFIXES | {'.xlsx'}:raise ValueError('unsupported reversible format')
    if address_policy != 'mask' and ext != '.txt':raise ValueError('address exceptions are TXT-only')
    if ext not in CUSTOMER_REVIEW_FORMATS and (review_labels or review_digest is not None or business_positions or name_positions):
        raise ValueError('unsupported customer label review format')
    identity_enabled=review_pairs or pair_digest is not None or keep_pairs or mask_pairs
    if identity_enabled and (ext not in CUSTOMER_REVIEW_FORMATS or review_labels):
        raise ValueError('unsupported identity pair review format')
    raw=read_regular(path,MAX_WORKBOOK if ext == '.xlsx' else MAX_SOURCE)
    if source_sha256 is not None and (not HEX.fullmatch(source_sha256) or digest(raw)!=source_sha256):
        raise ValueError('changed staged source')
    if ext == '.xlsx' and context:
        raise ValueError('context spans unsupported for workbook')
    context_data=read_regular(context,MAX_SOURCE) if context else None
    term_data=read_regular(term_file,32_768) if term_file else None
    review = CustomerLabelReview(
        raw,ext,[layout,address_policy,prompt,mask_amounts,review_note_spans,xlsx_result_only],
        context_data,term_data,preview=review_labels,approval=review_digest,
        business=business_positions,names=name_positions) if ext in CUSTOMER_REVIEW_FORMATS else None
    identity = IdentityPairReview(raw,[ext,layout,address_policy,prompt,mask_amounts,review_note_spans,xlsx_result_only],
                                  context_data,term_data,preview=review_pairs,approval=pair_digest,
                                  business=keep_pairs,redact=mask_pairs) if identity_enabled else None
    stats = {'residual_number_runs': 0, 'customer_name_review_candidates': 0}
    if ext == '.xlsx':
        result=make_xlsx_mask(raw,layout,stats=stats,mask_amounts=mask_amounts,
                              review_note_spans=review_note_spans,result_only=xlsx_result_only,
                              customer_review=review,identity_review=identity)
    else:
        extra=json.loads(context_data) if context_data is not None else None
        terms=term_data.decode('utf-8-sig') if term_data is not None else None
        result=make_mask(raw,ext,'columns' if layout=='auto' else layout,extra,
                         address_policy=address_policy,prompt=prompt,terms=terms,mask_amounts=mask_amounts,
                         review_note_spans=review_note_spans,customer_review=review,identity_review=identity)
    if review_labels or review_pairs:
        return result
    masked,receipt=result
    if ext != '.xlsx':
        stats['residual_number_runs'] = residual_number_runs(masked.decode('utf-8'))
    if WINDOWS:
        from windows_local_security import require_local, restrict_private
        directory = require_local(directory)
    if legacy_private_pair:
        if vault_dir is not None:
            raise ValueError('conflicting vault options')
        require_private_directory(directory.parent.absolute())
    vault = (None if legacy_private_pair else default_vault(directory) if vault_dir is None
             else private_vault(vault_dir,directory))
    pub=recipient(read_regular(config()/'recipient.agepub',4096))
    payload=json.dumps(receipt,ensure_ascii=False,separators=(',',':')).encode('utf-8')
    if len(payload)>MAX_ARTIFACT-65_536 or len(masked)>MAX_ARTIFACT:raise ValueError('artifact bounds')
    sealed=crypto('age',['--encrypt','--recipient',pub],payload)
    directory.mkdir(mode=0o700,parents=False,exist_ok=False)
    # Expose the complete ciphertext before atomically exposing the complete preview.
    map_name = 'mapping.age' if vault is None else receipt['job']+'.age'
    target = (directory if vault is None else vault)/map_name
    map_created = False
    try:
        if WINDOWS:
            restrict_private(directory)
        write_new(target,sealed)
        map_created = True
        write_new(directory/('masked'+ext),masked)
    except Exception:
        if map_created:
            target.unlink(missing_ok=True)
        directory.rmdir()
        raise
    result = {'state':('LOCAL_ONLY' if address_policy!='mask' else 'REVIEW_REQUIRED'),'mapping':map_name,'mapping_location':('PRIVATE_VAULT' if vault is not None else 'PREVIEW_DIRECTORY'),'masked':'masked'+ext,'masked_spans':len(receipt['slots']), **stats}
    if prompt:
        result['prompt_preview'] = 'MANUAL_REVIEW_ONLY'
    if review_note_spans:
        result['note_policy'] = 'CANDIDATE_ONLY_MANUAL_REVIEW'
    if ext == '.xlsx':
        result['workbook_preview'] = 'VISIBLE_VALUES_ONLY'
        if xlsx_result_only:
            result['workbook_recovery'] = 'EDITED_RESULT_ONLY'
    return result

def restore_workbook(masked, receipt):
    if set(receipt) != {'format', 'job', 'suffix', 'masked_sha256', 'original_sha256', 'slots', 'original_workbook'}:
        raise ValueError('workbook receipt fields')
    job = receipt['job']
    slots = receipt['slots']
    if (receipt['suffix'] != '.xlsx' or not isinstance(job, str) or not re.fullmatch('[0-9a-f]{32}', job)
        or digest(masked) != receipt['masked_sha256']
        or not isinstance(slots, list) or not 0 < len(slots) <= MAX_SLOTS):
        raise ValueError('wrong or edited workbook pair')
    tokens = set()
    for slot in slots:
        if (not isinstance(slot, dict) or set(slot) != {'token', 'original'}
            or not isinstance(slot['token'], str) or not TOKEN.fullmatch(slot['token'])
            or not slot['token'].startswith(f'ZPRIV2_{job}_') or slot['token'] in tokens
            or not isinstance(slot['original'], str) or not slot['original']):
            raise ValueError('invalid workbook slot')
        tokens.add(slot['token'])
    raw = base64.b64decode(receipt['original_workbook'], validate=True)
    if not 0 < len(raw) <= MAX_WORKBOOK or digest(raw) != receipt['original_sha256']:
        raise ValueError('wrong workbook original')
    return raw


def restore_bytes(masked,receipt):
    if isinstance(receipt,dict):
        if receipt.get('format') == XLSX_RESULT_RECEIPT:
            raise ValueError('result-only map cannot restore exact workbook')
        if receipt.get('format') == XLSX_RECEIPT:
            return restore_workbook(masked, receipt)
    if not isinstance(receipt,dict) or set(receipt)!= {'format','job','suffix','masked_sha256','original_sha256','slots'}:
        raise ValueError('receipt fields')
    job=receipt['job'];slots=receipt['slots'];prefix=f'ZPRIV2_{job}_'
    if (receipt['format']!=RECEIPT or not isinstance(job,str) or not re.fullmatch('[0-9a-f]{32}',job)
        or receipt['suffix'] not in SUFFIXES or not isinstance(slots,list) or not 0<len(slots)<=MAX_SLOTS
        or not HEX.fullmatch(receipt['original_sha256']) or digest(masked)!=receipt['masked_sha256']):
        raise ValueError('wrong, edited, or unsupported pair')
    s=masked.decode('utf-8');out=[];i=0;used=set()
    for r in slots:
        if not isinstance(r,dict) or set(r)!= {'pos','token','replacement','original'}:
            raise ValueError('slot fields')
        pos,token,new,orig=r['pos'],r['token'],r['replacement'],r['original']
        if (type(pos) is not int or not i<=pos<=len(s) or not TOKEN.fullmatch(token) or not token.startswith(prefix)
            or token in used or new not in (token,json.dumps(token)) or not isinstance(orig,str) or not orig
            or not s.startswith(new,pos) or prefix in s[i:pos]):
            raise ValueError('invalid token placement')
        used.add(token);out.extend((s[i:pos],orig));i=pos+len(new)
    if prefix in s[i:]:raise ValueError('unrecognized tokens')
    out.append(s[i:]);raw=''.join(out).encode('utf-8')
    if len(raw)>MAX_SOURCE or digest(raw)!=receipt['original_sha256']:
        raise ValueError('original mismatch')
    return raw

def is_encrypted_identity(data):
    # Accept only binary native age password wrapping, not plugin identities.
    return data.startswith(AGE_HEADER+b'-> scrypt ')


def decrypt_map_bytes(sealed):
    if not sealed.startswith(AGE_HEADER):raise ValueError('invalid age envelope')
    root = require_private_directory(config())
    plain, wrapped = root/PLAIN_IDENTITY, root/ENCRYPTED_IDENTITY
    if os.path.lexists(wrapped):
        if os.path.lexists(plain):
            raise IdentityProtectionError('multiple local identities')
        identity = read_regular(wrapped,8192,private=True)
        if not is_encrypted_identity(identity):
            raise IdentityProtectionError('invalid encrypted identity')
        # Pinned age unlocks the identity on its controlling terminal.
        # Never unwrap into a file, Python stdout, argv or an environment variable.
        return crypto('age',['--decrypt','--identity',str(wrapped)],sealed,interactive=True)
    identity=read_regular(plain,4096,private=True)
    if len([s for s in identity.splitlines() if s.startswith(b'AGE-SECRET-KEY-PQ-')])!=1:
        raise ValueError('native PQ identity required')
    return crypto('age',['--decrypt','--identity',str(plain)],sealed)


class AuditRecordError(ValueError):
    def __init__(self, *, wrote_output=False):
        self.wrote_output = wrote_output


class AuditDirectorySetupError(ValueError):
    """Safe, path-free setup diagnostic."""


def setup_audit_directory(directory):
    """Explicitly create a new empty private audit directory; never modify an existing one."""
    if not directory.is_absolute():
        raise AuditDirectorySetupError('Use a new absolute local directory.')
    try:
        if WINDOWS:
            from windows_local_security import require_local, restrict_private
            directory = require_local(directory)
        if not directory.parent.is_dir():
            raise AuditDirectorySetupError('The parent directory must already exist.')
        if os.path.lexists(directory):
            raise AuditDirectorySetupError('That path already exists; choose a new directory.')
        if not WINDOWS:
            directory = directory.parent.resolve(strict=True)/directory.name
        root = config().resolve()
        if directory == root or root in directory.parents or directory in root.parents:
            raise AuditDirectorySetupError('Use a directory separate from the key directory.')
        if WINDOWS:
            # Publish an empty directory only after applying the owner-only DACL.
            stage = Path(tempfile.mkdtemp(prefix='.audit-stage-', dir=directory.parent))
            try:
                restrict_private(stage)
                stage.rename(directory)  # Windows rename never replaces an existing path.
            finally:
                if stage.exists():
                    stage.rmdir()
        else:
            directory.mkdir(mode=0o700)
        require_private_directory(directory)
    except AuditDirectorySetupError:
        raise
    except FileExistsError:
        raise AuditDirectorySetupError('That path already exists; choose a new directory.') from None
    except (OSError,ValueError,RuntimeError):
        raise AuditDirectorySetupError('Could not create or verify an owner-only directory on this local filesystem.') from None
    return {'state':'LOCAL_AUDIT_DIRECTORY_READY'}


@contextmanager
def restore_audit(directory, output, action):
    """Journal the entire confirmed local attempt, not just the final write."""
    if directory is None:
        yield write_new
        return
    try:
        if WINDOWS:
            from windows_local_security import require_local
            output = require_local(output)
        directory = private_vault(directory,output)
        root = config().resolve()
        if output.resolve().parent == directory or directory == root or root in directory.parents:
            raise ValueError('separate audit directory required')
        event = secrets.token_hex(16)
        def record(phase):
            payload = {'schema':1,'event':event,'utc':datetime.now(timezone.utc).isoformat(timespec='seconds'),
                       'operation':action,'phase':phase}
            write_new(directory/(event+'-'+phase+'.json'),
                      (json.dumps(payload,separators=(',',':'))+'\n').encode('ascii'))
        record('started')
    except (OSError,ValueError,RuntimeError):
        raise AuditRecordError() from None
    try:
        yield write_new
    except BaseException:
        try:
            record('failed')
        except (OSError,ValueError,RuntimeError):
            # Leave the start record and preserve the original failure/interrupt.
            pass
        raise
    else:
        try:
            record('completed')
        except (OSError,ValueError,RuntimeError):
            raise AuditRecordError(wrote_output=True) from None


def audited_output(directory, output, content, action):
    """Compatibility helper for journaling a standalone write."""
    with restore_audit(directory, output, action) as writer:
        writer(output, content)


def decode_receipt(plain):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise ValueError('duplicate receipt fields')
            out[key] = value
        return out
    return json.loads(plain,object_pairs_hook=unique)


def restore(masked_path,mapping,output,confirmed,*,audit_dir=None):
    if not confirmed:raise ValueError('explicit local restore required')
    with restore_audit(audit_dir,output,'restore') as writer:
        sealed=read_regular(mapping,MAX_ARTIFACT,private=True)
        want=decode_receipt(decrypt_map_bytes(sealed))
        raw=restore_bytes(read_regular(masked_path,MAX_ARTIFACT),want)
        # Do not give the original a misleading extension. Filename equality is not required.
        if output.suffix.lower()!=want['suffix']:raise ValueError('restore extension differs')
        writer(output,raw)
    return {'state':'RESTORED_LOCAL','restored_spans':len(want['slots'])}

def check_pair(masked_path, mapping):
    """Check the sealed pair locally without showing data or writing an original."""
    kind = masked_path.suffix.lower()
    if kind not in SUFFIXES | {'.xlsx'}:
        raise ValueError('unsupported pair format')
    masked = read_regular(masked_path, MAX_ARTIFACT)
    sealed = read_regular(mapping, MAX_ARTIFACT, private=True)
    plain = decrypt_map_bytes(sealed)
    receipt = decode_receipt(plain)
    if not isinstance(receipt,dict) or receipt.get('suffix') != kind:
        raise ValueError('paired format mismatch')
    result_only = kind == '.xlsx' and receipt.get('format') == XLSX_RESULT_RECEIPT
    if not result_only:
        restore_bytes(masked, receipt)  # Independently checks the original hash in memory.
    if kind == '.xlsx' and not result_only:
        # Verify all issued workbook placeholders, not only the archived original.
        from result_rehydration import inspect_values_book, visible_cells, substitute
        book = inspect_values_book(masked)
        try:
            known = {entry['token']:entry['original'] for entry in receipt['slots']}
            seen = set()
            for _, cell in visible_cells(book):
                if isinstance(cell.value, str):
                    substitute(cell.value, known, seen)
            if seen != known.keys():
                raise ValueError('paired workbook token manifest mismatch')
        finally:
            book.close()
    edited = 'UNSUPPORTED_FORMAT'
    if kind in {'.txt','.xlsx'}:
        import result_rehydration
        def selected(path, limit, private=False):
            data = masked if path == masked_path else sealed if path == mapping else None
            if data is None or len(data)>limit:
                raise ValueError('pair limits')
            return data
        # Assess edited-result support with the same already verified bytes.
        try:
            result_rehydration.pairs_to_slots([(masked_path,mapping)],kind,
                SimpleNamespace(read_regular=selected,decrypt_map_bytes=lambda _:plain))
        except ValueError:
            if result_only:  # The edited-result checks are mandatory for this receipt.
                raise
            edited = 'BLOCKED_FOR_EDITED_RESULT'
        else:
            edited = 'PAIR_ELIGIBLE'
    fingerprint = digest(b'financial-privacy-pair-v1\0' + bytes.fromhex(digest(masked))
                         + bytes.fromhex(digest(sealed)))
    return {'state':'PAIR_VERIFIED_LOCAL','issued_tokens':len(receipt['slots']),
            'local_pair_fingerprint':fingerprint,
            'exact_original_verified':not result_only,'edited_result':edited,
            'approval_required_for_restore':True}

def main():
    p=SafeArguments(description=__doc__)
    p.add_argument('--strict-linux-isolation',action='store_true',
                   help='Optional: require the Linux socket guard before opening inputs')
    modes=p.add_subparsers(dest='cmd',required=True)
    setup_mode=modes.add_parser('setup-local-keys')
    setup_mode.add_argument('--encrypt-identity',action='store_true',
                            help='Require a terminal and save a passphrase-encrypted age identity')
    audit_mode=modes.add_parser('setup-local-audit')
    audit_mode.add_argument('directory',type=Path,help='New absolute local directory outside the key directory')
    m=modes.add_parser('mask');m.add_argument('source',type=Path);m.add_argument('--output-dir',type=Path,required=True)
    m.add_argument('--layout',choices=['auto','columns','pairs'],default='auto')
    m.add_argument('--local-context-spans',type=Path)
    m.add_argument('--vault-dir',type=Path,help='Absolute existing private nonsynced directory for the encrypted mapping')
    m.add_argument('--expected-source-sha256',help=argparse.SUPPRESS)
    m.add_argument('--address-policy',choices=ADDRESS_POLICIES,default='mask')
    mp=modes.add_parser('mask-prompt'); mp.add_argument('source',type=Path)
    mp.add_argument('--output-dir',type=Path,required=True)
    mp.add_argument('--local-context-spans',type=Path)
    mp.add_argument('--vault-dir',type=Path,help='Absolute existing private nonsynced directory for the encrypted mapping')
    mp.add_argument('--local-sensitive-terms',type=Path,help='Exact private aliases, one per line; stays local')
    ml=modes.add_parser('review-customer-labels')
    mi=modes.add_parser('review-identity-pairs')
    for plan in (ml,mi):
        plan.add_argument('source',type=Path)
        plan.add_argument('--prompt',action='store_true',help='Review options for mask-prompt')
        plan.add_argument('--layout',choices=['auto','columns','pairs'],default='auto')
        plan.add_argument('--address-policy',choices=ADDRESS_POLICIES,default='mask')
        plan.add_argument('--local-context-spans',type=Path)
        plan.add_argument('--local-sensitive-terms',type=Path)
        plan.add_argument('--xlsx-result-only',action='store_true')
    for mode in (m,mp):
        mode.add_argument('--customer-review-digest',help='Exact digest from local customer label review')
        mode.add_argument('--confirm-business-at',action='append',default=[],metavar='NUMBER_OR_POSITION')
        mode.add_argument('--mask-name-at',action='append',default=[],metavar='NUMBER_OR_POSITION')
        mode.add_argument('--identity-pair-review-digest')
        mode.add_argument('--confirm-business-pair-at',action='append',default=[],metavar='NUMBER')
        mode.add_argument('--mask-identity-pair-at',action='append',default=[],metavar='NUMBER')
    for mode in (m,mp,ml,mi):
        mode.add_argument('--mask-amounts',action='store_true',help='Also mask financial amounts')
    m.add_argument('--xlsx-result-only',action='store_true',
                   help='XLSX only: omit the original workbook; restore edited results only')
    m.add_argument('--legacy-private-pair',action='store_true',help=argparse.SUPPRESS)
    c=modes.add_parser('check-pair');c.add_argument('masked',type=Path);c.add_argument('mapping',type=Path)
    r=modes.add_parser('restore');r.add_argument('masked',type=Path);r.add_argument('mapping',type=Path)
    r.add_argument('--output',type=Path,required=True);r.add_argument('--confirm-local-restore',action='store_true')
    r.add_argument('--restore-audit-dir',type=Path,help='Existing separate owner-only directory for local audit records')
    entry = modes.add_parser('prepare-result-xlsx')
    entry.add_argument('masked',type=Path)
    entry.add_argument('--mapping',required=True,type=Path)
    entry.add_argument('--output',type=Path,required=True)
    for action in ('plan-result','restore-result'):
        entry = modes.add_parser(action)
        entry.add_argument('result',type=Path)
        entry.add_argument('--pair', type=Path, nargs=2, action='append', required=True,
                           metavar=('MASKED','MAPPING'))
        entry.add_argument('--allow-omissions', action='store_true',
                           help='Review intentional omissions; only remaining verified tokens are restored')
        if action == 'restore-result':
            entry.add_argument('--approval-digest', required=True)
            entry.add_argument('--output',type=Path,required=True)
            entry.add_argument('--confirm-local-restore',action='store_true')
            entry.add_argument('--restore-audit-dir',type=Path,help='Existing separate owner-only directory for local audit records')
    for parser in (m, mp, ml, mi):
        parser.add_argument('--review-note-spans',action='store_true',
                            help='TXT/XLSX only: mask recognized candidates in note fields instead of hiding the full note; manually review all retained text')
    a=p.parse_args()
    if not WINDOWS:
        os.umask(0o077)
    try:
        guard = require_no_egress() if a.strict_linux_isolation else 'not_forced_local_tools_only'
        if a.cmd=='setup-local-keys':ans=setup(encrypt_identity=a.encrypt_identity)
        elif a.cmd=='setup-local-audit':ans=setup_audit_directory(a.directory)
        elif a.cmd in {'review-customer-labels','review-identity-pairs'}:
            if a.prompt and a.layout!='auto':
                raise ValueError('unsupported customer label review format')
            ans=mask(a.source,None,a.layout,a.local_context_spans,a.address_policy,
                     prompt=a.prompt,term_file=a.local_sensitive_terms,mask_amounts=a.mask_amounts,
                     review_note_spans=a.review_note_spans,xlsx_result_only=a.xlsx_result_only,
                     review_labels=a.cmd=='review-customer-labels',review_pairs=a.cmd=='review-identity-pairs')
        elif a.cmd=='mask':ans=mask(a.source,a.output_dir,a.layout,a.local_context_spans,a.address_policy,a.expected_source_sha256,
                                    vault_dir=a.vault_dir,mask_amounts=a.mask_amounts,legacy_private_pair=a.legacy_private_pair,
                                    review_note_spans=a.review_note_spans,xlsx_result_only=a.xlsx_result_only,
                                    review_digest=a.customer_review_digest,business_positions=a.confirm_business_at,
                                    name_positions=a.mask_name_at,pair_digest=a.identity_pair_review_digest,
                                    keep_pairs=a.confirm_business_pair_at,mask_pairs=a.mask_identity_pair_at)
        elif a.cmd=='mask-prompt':ans=mask(a.source,a.output_dir,'auto',a.local_context_spans,prompt=True,
                                                term_file=a.local_sensitive_terms,vault_dir=a.vault_dir,mask_amounts=a.mask_amounts,review_note_spans=a.review_note_spans,
                                                review_digest=a.customer_review_digest,business_positions=a.confirm_business_at,
                                                name_positions=a.mask_name_at,pair_digest=a.identity_pair_review_digest,
                                    keep_pairs=a.confirm_business_pair_at,mask_pairs=a.mask_identity_pair_at)
        elif a.cmd=='check-pair':ans=check_pair(a.masked,a.mapping)
        elif a.cmd=='restore':ans=restore(a.masked,a.mapping,a.output,a.confirm_local_restore,audit_dir=a.restore_audit_dir)
        elif a.cmd=='prepare-result-xlsx':
            import result_rehydration
            ans=result_rehydration.prepare_xlsx(a.masked,a.mapping,a.output,SimpleNamespace(read_regular=read_regular,
                decrypt_map_bytes=decrypt_map_bytes,write_new=write_new))
        else:
            import result_rehydration
            confirmed = getattr(a,'confirm_local_restore',False)
            output = getattr(a,'output',None)
            audit_dir = getattr(a,'restore_audit_dir',None) if confirmed else None
            with restore_audit(audit_dir,output,'restore-result') as writer:
                ans=result_rehydration.run(a.result,a.pair,SimpleNamespace(read_regular=read_regular,
                    decrypt_map_bytes=decrypt_map_bytes,write_new=writer),
                    expected=getattr(a,'approval_digest',None), output=output,
                    confirmed=confirmed, allow_omissions=a.allow_omissions)
    except IdentityProtectionError:
        print('BLOCKED_REVIEW_REQUIRED E15: Check for a local terminal and one usable age identity.',file=sys.stderr)
        return 2
    except AuditDirectorySetupError as exc:
        print('BLOCKED_REVIEW_REQUIRED E17: '+str(exc),file=sys.stderr)
        return 2
    except AuditRecordError as exc:
        detail = ('Output exists; completion audit record could not be written.' if exc.wrote_output
                  else 'Audit record could not be started; no restored output was written.')
        print('BLOCKED_REVIEW_REQUIRED E16: '+detail,file=sys.stderr)
        return 2
    except CryptoDependencyError:
        print('BLOCKED_REVIEW_REQUIRED E01: age and age-keygen v1.4.0 required.',file=sys.stderr)
        return 2
    except UnsafeResultText:
        print('BLOCKED_REVIEW_REQUIRED E08: edited result must not contain links or active markup.',file=sys.stderr)
        return 2
    except FileExistsError:
        print('BLOCKED_REVIEW_REQUIRED E11: the output already exists; choose a new output.',file=sys.stderr)
        return 2
    except UnresolvedIdentity as exc:
        cell = '' if exc.cell is None else 'sheet %d, row %d, column %d; ' % exc.cell
        print('BLOCKED_REVIEW_REQUIRED E22: possible ID fragment at '
              f'{cell}line {exc.line}, column {exc.column}. Run review-identity-pairs locally; no copy or mapping created.',
              file=sys.stderr)
        return 2
    except (FileNotFoundError,UnicodeDecodeError,ValueError) as exc:
        if isinstance(exc,FileNotFoundError):
            detail = 'E02: a required local input or key file was not found.'
        elif isinstance(exc,UnicodeDecodeError):
            detail = 'E04: this input is not valid UTF-8; check the format and protection.'
        else:
            detail = {
                'selective note review supports TXT and XLSX only':'E03: selective note review requires TXT or XLSX.',
                'unsupported reversible format':'E03: this file format is not supported.',
                'result-only workbook mode requires XLSX':'E03: --xlsx-result-only requires XLSX.',
                'result-only map cannot restore exact workbook':'E19: this mapping supports edited-result restore only; retain the original separately.',
                'no verified candidates, or too many':'E06: no masked copy created (no verified candidates or candidate limit reached); do not send the original on this basis.',
                'ambiguous short customer labels':'E20: unresolved short customer labels; run review-customer-labels locally. No copy or mapping created.',
                'invalid identity pair review':'E23: digest or decisions do not match the current identity-pair review. No copy or mapping created.',
                'unsupported identity pair review format':'E03: identity pair review requires TXT, Markdown, or XLSX.',
                'invalid customer label review':'E21: review digest or decisions do not match every current position. No copy or mapping created.',
                'unsupported customer label review format':'E03: customer label review requires TXT, Markdown, or XLSX.',
                'no workbook candidates; human review required':'E06: no masked copy created (no verified spreadsheet candidates); do not send the original on this basis.',
                'result changed since approval':'E07: the result or selected pairs changed since approval.',
                'wrong or edited workbook pair':'E07: original masking and map do not match.',
                'wrong, edited, or unsupported pair':'E07: original masking and map do not match.',
                'paired format mismatch':'E07: the selected file and map formats do not match.',
                'separate private vault required':'E09: use an existing separate owner-only directory.',
                'private directory required':'E09: use an existing separate owner-only directory.',
                'Windows local path or private ACL verification failed':'E09: check the local Windows path and owner-only permissions.',
                'explicit local restore required':'E10: explicit local restore confirmation is required.',
                'explicit local approval required':'E10: explicit local restore confirmation is required.',
                'existing keys; no replacement':'E12: local keys already exist and were not replaced.',
                'unissued, modified or repeated token':'E13: result contains an unissued, changed, or repeated token.',
                'visible formulas require a values-only source':'E14: workbook contains visible formulas; use a local values-only copy.',
            }.get(exc.args[0] if len(exc.args)==1 and isinstance(exc.args[0],str) else None,
                  'verify local key setup, supported source, and exact file pair.')
        print('BLOCKED_REVIEW_REQUIRED '+detail,file=sys.stderr)
        return 2
    except Exception:
        print('BLOCKED_REVIEW_REQUIRED: verify local key setup, supported source, and exact file pair.',file=sys.stderr)
        return 2
    if ans.get('residual_number_runs') or ans.get('note_policy'):
        print('REVIEW_REQUIRED: Confirm candidate masks and review all retained text before sharing.',file=sys.stderr)
    print(json.dumps({**ans,'network_guard':guard}))
    return 3 if ans['state'] == 'BLOCKED_INCOMPLETE_RESULT' else 0

if __name__=='__main__':
    sys.exit(main())
