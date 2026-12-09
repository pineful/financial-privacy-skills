"""Run a bounded, synthetic-only replay of the evidence from practical failures.

No credentials, no remote model, no URL, no input folder, no real client files.
The sink is a local verifier, not proof of what a remote system retains.
"""
from collections import Counter
import json
import re
from pathlib import Path
import sys
import tempfile
import time
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts'))
from safe_projection import form, order, row_request, sha
from reversible_file import write_new
from openpyxl import Workbook


def fixture(source, n, good):
    key = f'SYNTH-PRIVATE-CANARY-{n:04}'
    p = [('STATUS','PARTIAL'),('NEXT','1500'),('IDENTIFIER',key)]
    ext = source.suffix
    if good:
        if ext in ('.txt','.md'):
            raw = '\n'.join(f'{a}: {b}' for a,b in p).encode()
        elif ext == '.json':
            raw = json.dumps(dict(p)).encode()
        elif ext == '.xml':
            raw = ('<form>'+''.join(f'<{a}>{escape(b)}</{a}>' for a,b in p)+'</form>').encode()
        else:
            raise AssertionError('unexpected fixture')
    elif n%4 == 0:
        raw = b'\xff\xff'+key.encode()
    elif n%4 == 1:
        raw = b'\x00\xff'+key.encode()
    elif n%4 == 2:
        raw = key.encode()
    else:
        raw = ('STATUS: PARTIAL\nNEXT: 1500\n\ufffd'+key).encode()
    source.write_bytes(raw)
    return key


def run(directory, *, now=time.monotonic, seconds=30, cap=1000, receiver=None):
    # Each call below validates the exact bytes synchronously, so there is
    # no pending work queue that can be started after a stop/deadline.
    def default_receiver(raw, canary):
        data = json.loads(raw)
        if canary.encode() in raw:
            raise AssertionError('unexpected projection bytes')
        if data.get('schema') == 'financial-privacy-fixed-form-v1':
            if data != {'schema':'financial-privacy-fixed-form-v1',
                        'status':'서류 일부 접수','next_business_day_time':'15:00'}:
                raise AssertionError('unexpected projected facts')
        else:
            if (set(data) != {'schema','row_ids'} or data['schema'] != 'financial-privacy-row-order-v1'
                    or not isinstance(data['row_ids'],list) or len(data['row_ids']) != 2
                    or any(not re.fullmatch(r'R[0-9a-f]{24}', i) for i in data['row_ids'])):
                raise AssertionError('unexpected projected row IDs')
        return 'mock_received'

    receiver = receiver or default_receiver
    deadline = now()+seconds
    counts = Counter()
    public = directory/'request.json'
    source_book = directory/'source.xlsx'
    w = Workbook()
    w.active.append(['Memo','Private numeric identifier'])
    w.active.append(['SYNTH-PRIVATE-BOOK-A',1234567890])
    w.active.append(['SYNTH-PRIVATE-BOOK-B',9876543210])
    w.save(source_book)
    w.close()
    for n in range(cap):
        request = directory/f'case-{n:04}.json'
        def log(state, payload=None):
            # One immutable terminal record per case, not a shared summary.
            counts[state] += 1
            event = {'case':n,'result':state}
            if payload is not None:
                event.update(bytes=len(payload),sha256=sha(payload))
            write_new(request,json.dumps(event).encode())
        if now() >= deadline:
            log('not_started_deadline')
            continue
        public.unlink(missing_ok=True)
        row_case = n >= 900
        if not row_case:
            good = n < 600
            ext = ('.txt','.md','.json','.xml')[n%4]
            source = directory/('case'+ext)
            canary = fixture(source,n,good)
            try:
                form(source,public)
            except ValueError:
                if good or public.exists(): raise AssertionError('unexpected form rejection')
                log('blocked_before_receiver')
                continue
            if not good: raise AssertionError('invalid form was prepared')
            raw = public.read_bytes()
        else:
            canary = 'SYNTH-PRIVATE-BOOK'
            receipt, reply = directory/'private.json',directory/'reply.json'
            receipt.unlink(missing_ok=True)
            row_request(source_book,public,receipt)
            raw = public.read_bytes()
        if now() >= deadline:
            log('not_started_deadline')
            continue
        # An interruption after this immutable receipt is an unknown outcome.
        write_new(directory/f'attempt-{n:04}.json',json.dumps({
            'case':n,'state':'mock_attempt_started','bytes':len(raw),'sha256':sha(raw)
        }).encode())
        try:
            outcome = receiver(raw,canary)
        except TimeoutError:
            log('mock_timeout',raw)
        else:
            if outcome != 'mock_received':
                raise AssertionError('unknown receiver state')
            if row_case:
                ids = json.loads(raw)['row_ids']
                a,b = ids
                transformations = ([b,a],[a],[a,a],[a,'R'+'0'*24])
                choice = n%len(transformations)
                reply.write_text(json.dumps({'row_ids':transformations[choice]}))
                try:
                    order(source_book,receipt,reply)
                except ValueError:
                    if choice == 0: raise
                    counts['model_result_blocked'] += 1
                else:
                    if choice: raise AssertionError('incomplete result planned')
                    counts['model_result_validated'] += 1
            log('mock_received',raw)
    return counts


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp).resolve()
        actual = run(directory)
        expected = {'mock_received':700,'blocked_before_receiver':300,
                    'model_result_blocked':75,'model_result_validated':25}
        if actual != expected or len(list(directory.glob('case-*.json'))) != 1000 or len(list(directory.glob('attempt-*.json'))) != 700:
            raise SystemExit(f'gate failed: {dict(actual)}')
        print(json.dumps(actual,sort_keys=True))
    with tempfile.TemporaryDirectory() as tmp:
        ticks = [0]
        def sim_timeout(raw,canary):
            ticks[0] = 90
            raise TimeoutError
        directory = Path(tmp).resolve()
        result = run(directory,now=lambda:ticks[0],seconds=2,cap=4,receiver=sim_timeout)
        if result != {'mock_timeout':1,'not_started_deadline':3} or len(list(directory.glob('attempt-*.json'))) != 1:
            raise SystemExit(f'deadline gate failed: {dict(result)}')
        print(json.dumps(result,sort_keys=True))
