import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from openpyxl import Workbook, load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from identity_residual_review import UnresolvedIdentity
from ai_handoff import MAX_BYTES, Handoff, prepare_pairs, dispatch, review_customer_spans, verify_response

MARKER = '__FP_ROW_ID__'
DEST = 'selected-ai:synthetic-capture'
PROMPT = '두 엑셀의 같은 열을 맞춰 결합해줘.'
POLICY = {'고객명': (), '확인값': tuple(range(17))}
SECRET = 'SYNTHETIC-DO-NOT-SEND'
PRIVATE_FILE = 'LOCAL-PATH-CANARY'


class AITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which('age') or not shutil.which('age-keygen'):
            if os.getenv('PRIVACY_NATIVE_REQUIRE_AGE') == '1':
                raise RuntimeError('real age is required')
            raise unittest.SkipTest('needs age 1.4.0')
        cls.work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.work.cleanup)
        cls.root = Path(cls.work.name).resolve()
        cls.env = {('LOCALAPPDATA' if sys.platform == 'win32' else 'XDG_CONFIG_HOME'):
                   str(cls.root / 'cfg')}
        cls.run_cli('setup-local-keys')
        cls.oracle = {}
        pairs = []
        for book_index, n in enumerate([1002, 4]):
            wb = Workbook()
            ws = wb.active
            ws.title = 'RAW-SHEET-CANARY'
            ws.append(['고객명', '확인값'] if not book_index else ['확인값', '고객명'])
            for i in range(n):
                secret = f'{SECRET}-{book_index}-{i}'
                val = (i + book_index + (i // 17)) % 17
                cls.oracle[secret] = val
                ws.append([secret, val] if not book_index else [val, secret])
            src = cls.root / f'{PRIVATE_FILE}-{book_index}.xlsx'
            wb.properties.creator = 'RAW-METADATA-CANARY'
            wb.save(src)
            wb.close()
            out = cls.root / f'masked-{book_index}'
            obj = cls.run_cli('mask',src,'--output-dir',out,'--layout','columns','--xlsx-result-only')
            pairs.append((out/'masked.xlsx',cls.root/'cfg'/'financial-privacy'/'mappings'/obj['mapping']))
        cls.pairs = pairs
        with patch.dict(os.environ,cls.env):
            cls.ticket = prepare_pairs(PROMPT, DEST, pairs, POLICY)

    @classmethod
    def run_cli(cls,*args):
        p = subprocess.run([sys.executable,str(ROOT/'scripts'/'privacy.py'),*map(str,args)],
                           env={**os.environ,**cls.env},capture_output=True,timeout=60,check=True)
        return json.loads(p.stdout)

    def result(self, outbound):
        # Stand-in for the external AI, NOT product logic or proof of provider execution.
        payload = json.loads(outbound)
        self.assertEqual(payload['prompt'], PROMPT)
        self.assertNotEqual(payload['books'][0]['columns'], payload['books'][1]['columns'])
        self.assertEqual(len(payload['books'][0]['rows']), 1002)
        return {'columns': ['확인값', MARKER, '고객명'],
                'rows': [r for t in reversed(payload['books']) for r in reversed(t['rows'])]}

    @staticmethod
    def bytes(obj):
        return json.dumps(obj,ensure_ascii=False).encode('utf-8')

    def test_approved_bytes_to_receiver_and_encrypted_local_round_trip(self):
        def capture(raw):
            self.assertEqual(raw, self.ticket.outbound)
            self.assertNotIn(SECRET.encode(),raw)
            self.assertNotIn(PRIVATE_FILE.encode(),raw)
            self.assertNotIn(b'RAW-SHEET-CANARY',raw)
            self.assertNotIn(b'RAW-METADATA-CANARY',raw)
            self.assertNotIn(b'age-encryption.org',raw)
            self.assertNotIn(b'AGE-SECRET-KEY',raw)
            return self.bytes(self.result(raw))
        response = dispatch(self.ticket,self.ticket.approval_digest,DEST,capture,full_input_byte_limit=MAX_BYTES)
        result = self.root/'receiver.xlsx'
        result.write_bytes(verify_response(self.ticket,response))
        args = [arg for pair in self.pairs for arg in ('--pair', *pair)]
        plan = self.run_cli('plan-result',result,*args)
        restored = self.root/'restored.xlsx'
        self.run_cli('restore-result',result,*args,'--approval-digest',plan['approval_digest'],
                     '--output',restored,'--confirm-local-restore')
        wb = load_workbook(restored,data_only=True)
        self.addCleanup(wb.close)
        values = list(wb.active.values)
        self.assertEqual(values[0],('확인값','고객명'))
        self.assertEqual(len(values)-1,len(self.oracle))
        self.assertEqual({name: value for value,name in values[1:]},self.oracle)

    def test_on_hold_never_calls_receiver(self):
        def forbidden(_):
            self.fail('no call may escape')
        for ticket,digest,provider in [
            (self.ticket,'0'*64,DEST), (self.ticket,self.ticket.approval_digest,'other'),
            (Handoff(self.ticket.outbound+b' ', self.ticket.approval_digest),self.ticket.approval_digest,DEST)
        ]:
            with self.subTest(provider=provider),self.assertRaises(ValueError):
                dispatch(ticket,digest,provider,forbidden,full_input_byte_limit=MAX_BYTES)

    def test_incomplete_modified_duplicate_or_swapped_cells_are_held(self):
        for mutate in [
            lambda r:r.pop(0), # final input row omitted
            lambda r:r.__setitem__(0,r[1]),
            lambda r:r[0].__setitem__('확인값',900),
            lambda r:r[0].__setitem__('고객명',r[1]['고객명']),
            lambda r:r[0].__setitem__('고객명',r[0]['고객명'][:-1]),
        ]:
            obj=self.result(self.ticket.outbound)
            mutate(obj['rows'])
            with self.assertRaises(ValueError):
                verify_response(self.ticket,self.bytes(obj))

    def test_unreviewed_field_value_cannot_be_staged(self):
        with patch.dict(os.environ,self.env),self.assertRaisesRegex(ValueError,'approved field policy'):
            prepare_pairs(PROMPT,DEST,self.pairs,{'고객명':(), '확인값':(0,)})

    def test_full_input_limit_and_no_automatic_retry(self):
        calls = []
        def fail_after_first_call(raw):
            calls.append(raw)
            raise TimeoutError('test receiver unknown outcome')
        with self.assertRaisesRegex(ValueError,'whole request'):
            dispatch(self.ticket,self.ticket.approval_digest,DEST,fail_after_first_call,
                     full_input_byte_limit=len(self.ticket.outbound)-1)
        self.assertEqual(calls,[])
        with self.assertRaises(TimeoutError):
            dispatch(self.ticket,self.ticket.approval_digest,DEST,fail_after_first_call,
                     full_input_byte_limit=MAX_BYTES)
        self.assertEqual(calls,[self.ticket.outbound])

    def test_unresolved_prompt_does_not_reach_receiver_without_separate_review(self):
        src=self.root/'ambiguous-local-prompt.txt'
        src.write_text('가온 고객님 연락. 고객번호: SYN-PLACEHOLDER-03\n같은 열을 결합해줘.',encoding='utf-8')
        out=self.root/'ambiguous-local-mask'
        with self.assertRaises(subprocess.CalledProcessError) as blocked_cli:
            self.run_cli('mask-prompt',src,'--output-dir',out)
        self.assertEqual(blocked_cli.exception.returncode,2)
        self.assertIn(b'E20:',blocked_cli.exception.stderr)
        self.assertFalse(out.exists())
        with patch.dict(os.environ,self.env):
            # Legacy or manually supplied prompt still faces the independent dispatch gate.
            blocked=prepare_pairs('가온 고객님 연락. 같은 열을 결합해줘.',DEST,self.pairs,POLICY)
            benign=prepare_pairs('무역 고객 대상 엑셀의 열을 맞춰줘.',DEST,self.pairs,POLICY)
            edited=prepare_pairs('송금 고객 대상 엑셀의 열을 맞춰줘.',DEST,self.pairs,POLICY)
        calls=[]
        for item in (blocked,benign):
            with self.assertRaisesRegex(ValueError,'unresolved customer label'):
                dispatch(item,item.approval_digest,DEST,calls.append,full_input_byte_limit=MAX_BYTES)
        self.assertEqual(calls,[])
        reviewed=review_customer_spans(benign)
        self.assertEqual(reviewed,((0,2),))
        dispatch(benign,benign.approval_digest,DEST,calls.append,
                 full_input_byte_limit=MAX_BYTES,reviewed_business_spans=reviewed)
        self.assertIn('무역 고객',json.loads(calls[0])['prompt'])
        with self.assertRaisesRegex(ValueError,'bytes not approved'):
            dispatch(edited,benign.approval_digest,DEST,calls.append,
                     full_input_byte_limit=MAX_BYTES,reviewed_business_spans=reviewed)
        self.assertEqual(len(calls),1)

    def test_wrong_encrypted_map_is_held(self):
        bad_pairs=[(self.pairs[0][0],self.pairs[1][1])]
        with patch.dict(os.environ,self.env),self.assertRaisesRegex(ValueError,'mismatched'):
            prepare_pairs(PROMPT,DEST,bad_pairs,POLICY)

    def test_business_pair_must_be_explicit_or_stays_local(self):
        reports=[]
        for prompt in (
            '유선 협의 251128 / 일련 번호 7340286',
            '유선 협의 25…1128 / 7340…286',
            '실명 확인 후 갱신일 251128 / 일련 번호 7340286',
            '갱신일 251128 / 일련 번호 7340286',
            '가입일 820707 / 고객번호 1456789',
            '고객번호 1456789 / 가입일 820707',
            '**820707**-**1456789**',
            '정리일자 2008-09-23 / 지급번호 3400015',
            '검토 자료 1974.04.23 / 2401983',
            '종결 번호 2100482, 출생일자 800315',
        ):
            with patch.dict(os.environ,self.env):
                ticket=prepare_pairs(prompt,DEST,self.pairs,POLICY)
            with self.assertRaises(UnresolvedIdentity):
                dispatch(ticket,ticket.approval_digest,DEST,reports.append,full_input_byte_limit=MAX_BYTES)
        self.assertEqual(reports,[])
        with patch.dict(os.environ,self.env):
            ticket=prepare_pairs('갱신일 2025-11-28 / 일련 번호 1340286',DEST,self.pairs,POLICY)
        dispatch(ticket,ticket.approval_digest,DEST,reports.append,full_input_byte_limit=MAX_BYTES)
        self.assertEqual(reports,[ticket.outbound])

    def test_approved_bytes_with_uncovered_id_never_reach_receiver(self):
        calls=[]
        for prompt in (
                'RRN sample left [991357] and residual 「7000049」. 표의 열을 맞춰줘.',
                '주번\n\n앞 991 357 / 고객 뒷자리 7000 049',
                '개인 식별 번호: 구구일삼오칠 / 칠공공공공사구',
                '주민번호 계약일 240229, 조회번호 7000049',
                'SSN front 240.229 back 7000－049',
                '주민 ID 앞 이4공2이9 뒤 7공0공0사9',
                'Resident ID: 99\u200b1357 / 700\u20600049',
                'Ｒｅｓｉｄｅｎｔ ＩＤ 는 991357 / 7000049',
                '외국인등록번호 시각 111212, 직원번호 7000102',
                '주민 ID 총건수 081123, 상품코드 7000018',
                '신청서 대조값 앞쪽 02,0228, 계좌 뒷부분 8,391,457',
                '교차검증: ⓪③⓪⑨①④ / ⑦②③④⑤⑥⑦'):
            with patch.dict(os.environ,self.env):
                ticket=prepare_pairs(prompt,DEST,self.pairs,POLICY)
            with self.assertRaisesRegex(ValueError,'unresolved identity fragment'):
                dispatch(ticket,ticket.approval_digest,DEST,calls.append,full_input_byte_limit=MAX_BYTES)
        self.assertEqual(calls,[])
        with patch.dict(os.environ,self.env):
            benign=prepare_pairs('주민번호 확인 후 상담 시각 143000 기록을 요약해줘.',DEST,self.pairs,POLICY)
        dispatch(benign,benign.approval_digest,DEST,calls.append,full_input_byte_limit=MAX_BYTES)
        self.assertEqual(calls,[benign.outbound])
