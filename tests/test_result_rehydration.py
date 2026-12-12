"""Run the local edited-result flow against real age and disposable synthetic data."""
from io import BytesIO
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
SCRIPT = ROOT / 'scripts' / 'reversible_file.py'
SYNTHETIC = ('MOCK-ID-A-DEF', 'MOCK-ID-B-XYZ', 'MOCK-AS-TEXT')
WINDOWS = sys.platform == 'win32'
sys.path.insert(0, str(SCRIPT.parent))
from ko_text_review import local_candidates
from result_rehydration import UnsafeResultText, check_plain_result
from reversible_file import (CryptoDependencyError, crypto, make_mask, make_xlsx_mask,
                             residual_number_runs, restore_bytes, restore_workbook)



class ResultCLI(unittest.TestCase):
    def setUp(self):
        if not shutil.which('age') or not shutil.which('age-keygen'):
            if os.environ.get('PRIVACY_NATIVE_REQUIRE_AGE') == '1':
                self.fail('age required')
            self.skipTest('needs age 1.4.0')
        self.assertEqual(subprocess.check_output(['age','--version'],text=True).strip(),'v1.4.0')
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name).resolve()
        self.env = dict(os.environ)
        self.env['LOCALAPPDATA' if WINDOWS else 'XDG_CONFIG_HOME'] = str(self.p/'keys')
        self.call('setup-local-keys')

    def call(self, *args, ok=True, blocked=False):
        runner = ('import runpy,sys; sys.path.insert(0,sys.argv[1]); sys.argv=sys.argv[2:]; '
                  'exec("def reject_network(event,args):\\n'
                  ' if event.startswith(\\\"socket.\\\"): raise RuntimeError(\\\"UNEXPECTED_NETWORK\\\")"); '
                  'sys.addaudithook(reject_network); runpy.run_path(sys.argv[0], run_name="__main__")')
        p = subprocess.run([sys.executable,'-c',runner,str(SCRIPT.parent),str(SCRIPT),*map(str,args)],
                           env=self.env,capture_output=True,timeout=45)
        combined = (p.stdout+p.stderr).decode('utf-8',errors='replace')
        for word in (*SYNTHETIC, 'ZPRIV2_', 'AGE-SECRET-KEY-',str(self.p)):
            self.assertNotIn(word,combined)
        self.assertEqual(p.returncode,3 if blocked else (0 if ok else 2),combined)
        if ok or blocked:
            return json.loads(p.stdout)
        self.assertFalse(p.stdout)

    def source(self, stem, data, ext='.txt'):
        file = self.p / (stem+ext)
        file.write_text(data,encoding='utf-8')
        return self.mask(file,stem)

    def mask(self, file, name):
        target = self.p / f'masked-{name}'
        report=self.call('mask',file,'--output-dir',target,'--layout','columns')
        return target/('masked'+file.suffix), self.p/'keys'/'financial-privacy'/'mappings'/report['mapping']

    def txt_pair(self, index):
        return self.source(f'note-{index}',f'계좌번호: {SYNTHETIC[index]}\n')

    def token(self, path):
        return path.read_text(encoding='utf-8').strip().split()[-1]

    def test_text_two_pairs_reordered_with_omission_and_no_overwrite(self):
        a,b = self.txt_pair(0),self.txt_pair(1)
        c = self.source('unused', '계좌번호: SYNTHETIC-C\n')
        pasted = self.p/'edited.txt'
        pasted.write_text('Edited B: '+self.token(b[0])+'\nEdited A: '+self.token(a[0])+'\n',encoding='utf-8')
        plan = self.call('plan-result',pasted,'--pair',*a,'--pair',*c,'--pair',*b,blocked=True)
        self.assertEqual(plan['state'],'BLOCKED_INCOMPLETE_RESULT')
        self.assertEqual((plan['input_pairs'],plan['matched_tokens'],plan['omitted_tokens']),(3,2,1))
        self.assertNotIn('approval_digest',plan)
        incomplete_target = self.p/'incomplete.txt'
        self.call('restore-result',pasted,'--pair',*a,'--pair',*b,'--pair',*c,
                  '--approval-digest','0'*64,'--output',incomplete_target,
                  '--confirm-local-restore',ok=False)
        self.assertFalse(incomplete_target.exists())
        plan = self.call('plan-result',pasted,'--pair',*a,'--pair',*b)
        self.assertEqual(plan['state'],'RESULT_PLAN_REVIEW_REQUIRED')
        target = self.p/'restored.txt'
        options = ('--approval-digest',plan['approval_digest'],'--output',target)
        self.call('restore-result',pasted,'--pair',*b,'--pair',*a,'--pair',*c,*options,ok=False)
        self.assertFalse(target.exists())
        done = self.call('restore-result',pasted,'--pair',*b,'--pair',*a,
                         *options,'--confirm-local-restore')
        self.assertEqual(done['state'],'RESULT_RESTORED_LOCAL')
        expected = f'Edited B: {SYNTHETIC[1]}\nEdited A: {SYNTHETIC[0]}\n'
        self.assertEqual(target.read_text(encoding='utf-8'),expected)
        self.call('restore-result',pasted,'--pair',*b,'--pair',*a,
                  *options,'--confirm-local-restore',ok=False)
        self.assertEqual(target.read_text(encoding='utf-8'),expected)

    def test_explicit_vault_and_edited_text_preflight(self):
        incoming = self.p/'synthetic.txt'
        incoming.write_text('계좌번호: '+SYNTHETIC[0],encoding='utf-8')
        preview = self.p/'preview'
        vault = self.p/'vault'
        vault.mkdir(mode=0o700)
        if WINDOWS:
            sys.path.insert(0,str(SCRIPT.parent))
            from windows_local_security import restrict_private
            restrict_private(vault)
        report = self.call('mask',incoming,'--output-dir',preview,'--vault-dir',vault)
        self.assertEqual(report['mapping_location'],'PRIVATE_VAULT')
        self.assertEqual([p.name for p in preview.iterdir()],['masked.txt'])
        pair = (preview/'masked.txt', vault/report['mapping'])
        self.call('check-pair',*pair)
        clean = self.p/'clean.txt'
        self.call('restore',*pair,'--output',clean,'--confirm-local-restore')
        self.assertEqual(clean.read_bytes(),incoming.read_bytes())
        # A benign link alone is enough to hold an edited result; no token
        # placed in an active destination is needed to test the preflight.
        draft = self.p/'draft.txt'
        draft.write_text('참고 링크: https://example.invalid',encoding='utf-8')
        self.call('plan-result',draft,'--pair',*pair,ok=False)
        final = self.p/'restored-draft.txt'
        self.call('restore-result',draft,'--pair',*pair,'--approval-digest','0'*64,
                  '--output',final,'--confirm-local-restore',ok=False)
        self.assertFalse(final.exists())

    def test_reviewed_omissions_preserve_shape_and_bind_approval_policy(self):
        a,b = self.txt_pair(0),self.txt_pair(1)
        result = self.p/'shortened.txt'
        result.write_text('Retained: '+self.token(b[0]),encoding='utf-8')
        args = ('--pair',*a,'--pair',*b)
        strict = self.call('plan-result',result,*args,blocked=True)
        self.assertEqual(strict['omitted_tokens'],1)
        plan = self.call('plan-result',result,*args,'--allow-omissions')
        self.assertEqual(plan['completion_policy'],'REVIEWED_OMISSIONS')
        self.assertEqual((plan['matched_tokens'],plan['omitted_tokens']),(1,1))
        output = self.p/'restored-shortened.txt'
        approval = ('--approval-digest',plan['approval_digest'],'--confirm-local-restore','--output',output)
        self.call('restore-result',result,*args,*approval,ok=False)
        self.call('restore-result',result,*args,*approval,'--allow-omissions')
        self.assertEqual(output.read_text(encoding='utf-8'),'Retained: '+SYNTHETIC[1])
        for value in ('No remaining tokens', self.token(b[0])+' '+self.token(b[0]),
                      self.token(b[0])+' '+self.token(a[0])[:-3]):
            result.write_text(value,encoding='utf-8')
            self.call('plan-result',result,*args,'--allow-omissions',ok=False)

    def test_xlsx_two_maps_after_filtering_rows_and_dropping_a_column(self):
        def prepare(name, rows):
            p=self.p/(name+'.xlsx')
            w=Workbook()
            w.active.append(['계좌번호','이메일','상태'])
            for row in rows: w.active.append(row)
            w.save(p)
            w.close()
            pair=self.mask(p,name)
            delivery=self.p/(name+'-tagged.xlsx')
            self.call('prepare-result-xlsx',pair[0],'--mapping',pair[1],'--output',delivery)
            w=load_workbook(delivery)
            try: return pair,list(w.active.values)[1:]
            finally: w.close()

        a,ar=prepare('filter-a',[(SYNTHETIC[0],'a@example.invalid','first'),
                                 ('DISCARD-SYNTHETIC','drop@example.invalid','filtered')])
        b,br=prepare('filter-b',[(SYNTHETIC[1],'b@example.invalid','second')])
        result=self.p/'filtered.xlsx'
        def build(rows):
            w=Workbook()
            w.active.title='새 결과'
            w.active.append(['상태','__FP_ROW_ID__','계좌번호'])
            for row in rows: w.active.append(row)
            w.save(result)
            w.close()
        retained=[br[0],ar[0]]
        values=[(r[2],r[3],r[0]) for r in retained]
        build(values)
        args=('--pair',*a,'--pair',*b)
        self.call('plan-result',result,*args,ok=False)
        flag=('--allow-omissions',)
        plan=self.call('plan-result',result,*args,*flag)
        self.assertEqual((plan['matched_rows'],plan['omitted_rows']),(2,1))
        self.assertEqual((plan['matched_tokens'],plan['omitted_tokens']),(2,4))
        output=self.p/'checked.xlsx'
        self.call('restore-result',result,*args,*flag,'--approval-digest',plan['approval_digest'],
                  '--confirm-local-restore','--output',output)
        w=load_workbook(output)
        try:
            self.assertEqual(list(w.active.values),
                [('상태','계좌번호'),('second',SYNTHETIC[1]),('first',SYNTHETIC[0])])
        finally: w.close()
        build([('wrong',values[0][1],values[1][2])])
        self.call('plan-result',result,*args,*flag,ok=False)
        build([('missing binding id',None,values[0][2])])
        self.call('plan-result',result,*args,*flag,ok=False)
        build([values[0],values[0]])
        self.call('plan-result',result,*args,*flag,ok=False)

    def test_reject_unissued_case_changed_duplicated_crossed_and_changed_after_plan(self):
        a,b = self.txt_pair(0),self.txt_pair(1)
        result = self.p/'edited.txt'
        at,bt = self.token(a[0]),self.token(b[0])
        for data in (bt,at+' '+at,at.lower(),at[:-3],at+'X','prefix_'+at,at+' '+bt,at+' z priv2 garbage',
                     at+' '+at.split('_')[1],at+' '+at.replace('ZPRIV2','ＺＰＲＩＶ２'),'No tags'):
            with self.subTest(case_id=len(data)):
                result.write_text(data,encoding='utf-8')
                self.call('plan-result',result,'--pair',*a,ok=False)
        result.write_text(at,encoding='utf-8')
        self.call('plan-result',result,'--pair',a[0],b[1],ok=False)
        self.call('plan-result',result,'--pair',*a,'--pair',*a,ok=False)
        plan = self.call('plan-result',result,'--pair',*a)
        result.write_text(at+' changed',encoding='utf-8')
        dest = self.p/'out.txt'
        self.call('restore-result',result,'--pair',*a,'--approval-digest',plan['approval_digest'],
                  '--confirm-local-restore','--output',dest,ok=False)
        self.assertFalse(dest.exists())
        # Flip authenticated ciphertext while retaining its local permissions.
        body = bytearray(a[1].read_bytes())
        body[-2] ^= 1
        a[1].write_bytes(body)
        self.call('plan-result',result,'--pair',*a,ok=False)

    def workbook_pair(self, name, value):
        source = self.p/(name+'.xlsx')
        w = Workbook()
        w.active.append(['계좌번호', '상태'])
        cell = w.active.cell(2,1,value)
        cell.data_type = 's'
        w.active.cell(2,2,'합성 안내')
        w.save(source)
        a = self.mask(source,name)
        delivery = self.p/f'{name}-delivery.xlsx'
        self.call('prepare-result-xlsx',a[0],'--mapping',a[1],'--output',delivery)
        book = load_workbook(delivery)
        try:
            return a, book.active['A2'].value, book.active['C2'].value
        finally:
            book.close()

    def test_prepare_requires_verified_original_pair(self):
        pair_a,token,_ = self.workbook_pair('auth-a',SYNTHETIC[0])
        pair_b,_,_ = self.workbook_pair('auth-b',SYNTHETIC[1])
        fake=self.p/'not-masked.xlsx'
        w=Workbook()
        w.active.append(['계좌번호','메모'])
        w.active.append([token,SYNTHETIC[1]])
        w.save(fake)
        w.close()
        target=self.p/'must-not-create.xlsx'
        for workbook,mapping in ((fake,pair_a[1]),(pair_a[0],pair_b[1]),(pair_b[0],pair_b[0])):
            self.call('prepare-result-xlsx',workbook,'--mapping',mapping,'--output',target,ok=False)
            self.assertFalse(target.exists())

    def test_pair_checker_verifies_ciphertext_and_slots_without_writing(self):
        a,b = self.txt_pair(0),self.txt_pair(1)
        csv_pair = self.source('synthetic','계좌번호,상태\n'+SYNTHETIC[0]+',접수\n','.csv')
        book_pair,_,_ = self.workbook_pair('verified',SYNTHETIC[1])
        before=set(self.p.rglob('*'))
        fingerprints=[]
        for pair, edited in ((a,'PAIR_ELIGIBLE'),(book_pair,'PAIR_ELIGIBLE'),
                             (csv_pair,'UNSUPPORTED_FORMAT')):
            checked = self.call('check-pair',*pair)
            self.assertEqual(checked['state'],'PAIR_VERIFIED_LOCAL')
            self.assertEqual(checked['edited_result'],edited)
            self.assertTrue(checked['exact_original_verified'])
            self.assertTrue(checked['approval_required_for_restore'])
            self.assertGreater(checked['issued_tokens'],0)
            self.assertRegex(checked['local_pair_fingerprint'],r'^[0-9a-f]{64}$')
            fingerprints.append(checked['local_pair_fingerprint'])
        self.assertEqual(len(set(fingerprints)),3)
        self.assertEqual(self.call('check-pair',*a)['local_pair_fingerprint'],fingerprints[0])
        self.call('check-pair',a[0],b[1],ok=False)
        self.assertEqual(set(self.p.rglob('*')),before)
        a[0].write_text(a[0].read_text(encoding='utf-8')+'changed',encoding='utf-8')
        self.call('check-pair',*a,ok=False)
        damaged=bytearray(b[1].read_bytes())
        damaged[-2] ^= 1
        b[1].write_bytes(damaged)
        self.call('check-pair',*b,ok=False)

    def test_result_only_xlsx_public_cli_omits_original_and_keeps_binding(self):
        def cli(*args, code=0):
            p = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'privacy.py'), *map(str,args)],
                               capture_output=True, env=self.env, timeout=45)
            diagnostic = (p.stdout+p.stderr).decode('utf-8', errors='replace')
            self.assertEqual(p.returncode, code, diagnostic)
            for private in (*SYNTHETIC, 'ORIGINAL-WORKBOOK-METADATA', 'AGE-SECRET-KEY-'):
                self.assertNotIn(private, diagnostic)
            return json.loads(p.stdout) if not code else diagnostic

        source = self.p / 'source.xlsx'
        w = Workbook()
        w.properties.creator = 'ORIGINAL-WORKBOOK-METADATA'
        w.active.append(['계좌번호', '상태'])
        w.active.append([SYNTHETIC[0], '접수'])
        w.save(source)
        w.close()

        def pair(label, *flags):
            target = self.p / label
            report = cli('mask',source,'--output-dir',target,'--layout','columns',*flags)
            return ((target / 'masked.xlsx', self.p / 'keys' / 'financial-privacy' /
                     'mappings' / report['mapping']), report)

        minimal, report = pair('result-only', '--xlsx-result-only')
        legacy, _ = pair('default')
        self.assertEqual(report['workbook_recovery'], 'EDITED_RESULT_ONLY')
        out = subprocess.run(['age','--decrypt','--identity',str(self.p/'keys'/'financial-privacy'/'identity.agekey')],
                             input=minimal[1].read_bytes(), capture_output=True, check=True, env=self.env, timeout=45)
        receipt = json.loads(out.stdout)
        self.assertEqual(set(receipt), {'format','job','suffix','masked_sha256','slots'})
        self.assertNotIn(b'ORIGINAL-WORKBOOK-METADATA', out.stdout)
        del receipt, out
        verified = cli('check-pair', *minimal)
        self.assertFalse(verified['exact_original_verified'])
        self.assertEqual(verified['edited_result'], 'PAIR_ELIGIBLE')
        self.assertTrue(cli('check-pair', *legacy)['exact_original_verified'])
        target = self.p / 'exact.xlsx'
        exact = ('--output', target, '--confirm-local-restore')
        self.assertIn('E19', cli('restore', *minimal, *exact, code=2))
        self.assertFalse(target.exists())
        cli('restore', *legacy, *exact)
        self.assertEqual(target.read_bytes(),source.read_bytes())
        cli('check-pair', minimal[0], legacy[1], code=2)

        tampered = self.p / 'damaged-masked.xlsx'
        tampered.write_bytes(minimal[0].read_bytes()+b'changed')
        cli('check-pair', tampered, minimal[1], code=2)
        damaged = self.p / 'damaged.age'
        ciphertext = bytearray(minimal[1].read_bytes())
        ciphertext[-2] ^= 1
        damaged.write_bytes(ciphertext)
        cli('check-pair', minimal[0], damaged, code=2)

        tagged = self.p / 'delivery.xlsx'
        cli('prepare-result-xlsx',minimal[0],'--mapping',minimal[1],'--output',tagged)
        edited = self.p / 'edited.xlsx'
        result = self.p / 'result.xlsx'
        w = load_workbook(tagged)
        try:
            sheet = w.active
            sheet['B2'] = '검토'
            sheet['A1'] = '잘못된 열'
            w.save(edited)
            paired = ('--pair', *minimal)
            cli('plan-result',edited,*paired,code=2)
            sheet['A1'] = '계좌번호'
            w.save(edited)
        finally:
            w.close()
        plan = cli('plan-result',edited,*paired)
        cli('restore-result',edited,*paired,'--approval-digest',plan['approval_digest'],
            '--output',result,'--confirm-local-restore')
        w = load_workbook(result)
        try:
            self.assertEqual(list(w.active.values),[('계좌번호','상태'),(SYNTHETIC[0],'검토')])
            self.assertNotEqual(w.properties.creator, 'ORIGINAL-WORKBOOK-METADATA')
        finally:
            w.close()

    def test_edited_xlsx_two_maps_new_layout_and_literal_formula_value(self):
        a,at,ar = self.workbook_pair('book-a','='+SYNTHETIC[2]+'()')
        b,bt,br = self.workbook_pair('book-b',SYNTHETIC[1])
        file = self.p/'combined.xlsx'
        w = Workbook()
        s=w.active
        s.title='Combined'
        s.append(['Sequence','계좌번호','__FP_ROW_ID__','Public'])
        s.append([2,bt,br,'keep'])
        s.append([1,at,ar,1234])
        w.create_sheet('Ordinary').append([True,'No placeholders'])
        w.save(file)
        plan = self.call('plan-result',file,'--pair',*a,'--pair',*b)
        self.assertEqual((plan['input_pairs'],plan['matched_tokens'],plan['omitted_tokens']),(2,2,0))
        output = self.p/'reviewed.xlsx'
        self.call('restore-result',file,'--pair',*a,'--pair',*b,'--approval-digest',
                  plan['approval_digest'],'--confirm-local-restore','--output',output)
        book = load_workbook(output, data_only=False)
        try:
            self.assertEqual(book.sheetnames,['Combined','Ordinary'])
            self.assertEqual([c.value for c in book['Combined'][2]],[2,SYNTHETIC[1],'keep'])
            self.assertEqual([c.value for c in book['Combined'][3]],[1,'='+SYNTHETIC[2]+'()',1234])
            self.assertEqual(book['Combined']['B3'].data_type,'s')
            self.assertEqual(book['Ordinary']['A1'].value,True)
        finally:
            book.close()

    def test_refuses_valid_same_map_row_swap_or_move_to_other_field(self):
        source = self.p/'two-rows.xlsx'
        w = Workbook()
        w.active.append(['계좌번호','상태'])
        w.active.append([SYNTHETIC[0],'A'])
        w.active.append([SYNTHETIC[1],'B'])
        w.save(source)
        pair = self.mask(source,'same-map')
        delivery = self.p/'outbound.xlsx'
        self.call('prepare-result-xlsx',pair[0],'--mapping',pair[1],'--output',delivery)
        result = self.p/'candidate.xlsx'
        for change in ('swap','field','no-row-id','duplicate-row-id','rename-field'):
            w=load_workbook(delivery)
            sh=w.active
            if change=='swap':
                sh['A2'].value,sh['A3'].value=sh['A3'].value,sh['A2'].value
            elif change=='field':
                sh['A2'].value,sh['B2'].value=sh['B2'].value,sh['A2'].value
            elif change=='no-row-id':
                sh.delete_cols(3)
            elif change=='duplicate-row-id':
                sh['C3'].value=sh['C2'].value
            elif change=='rename-field':
                sh['A1'].value='고객번호'
            w.save(result)
            w.close()
            self.call('plan-result',result,'--pair',*pair,ok=False)
        self.assertEqual(self.call('plan-result',delivery,'--pair',*pair)['matched_tokens'],2)

    def test_refuses_omitting_a_row_without_private_tokens(self):
        source = self.p/'with-public-row.xlsx'
        w = Workbook()
        w.active.append(['메모','상태'])
        w.active.append(['계좌번호: '+SYNTHETIC[0],'A'])
        w.active.append(['보통의 문장','B'])
        w.save(source)
        a = self.mask(source,'public-row')
        prepared = self.p/'prepared.xlsx'
        self.call('prepare-result-xlsx',a[0],'--mapping',a[1],'--output',prepared)
        w = load_workbook(prepared)
        w.active.delete_rows(3)
        result = self.p/'incomplete-row.xlsx'
        w.save(result)
        w.close()
        self.call('plan-result',result,'--pair',*a,ok=False)

    def test_unsafe_xlsx_result_refused(self):
        pair,token,handle = self.workbook_pair('source',SYNTHETIC[0])
        path = self.p/'potential.xlsx'
        for kind in ('formula','hidden_row','hidden_col','hidden_sheet','link','merge'):
            with self.subTest(kind=kind):
                w = Workbook()
                w.active.append(['상태','계좌번호','__FP_ROW_ID__'])
                w.active.append(['합성',token,handle])
                if kind=='formula':
                    w.active['A2'] = '=1+1'
                elif kind=='hidden_row':
                    w.active.row_dimensions[2].hidden = True
                elif kind=='hidden_col':
                    w.active.column_dimensions['B'].hidden = True
                elif kind=='hidden_sheet':
                    w.create_sheet('Hidden').sheet_state = 'hidden'
                elif kind=='link':
                    w.active['B2'].hyperlink = 'https://example.invalid/'
                else:
                    w.active.merge_cells('B2:B3')
                w.save(path)
                self.call('plan-result',path,'--pair',*pair,ok=False)


class ReviewReportFollowup(unittest.TestCase):
    def test_korean_finance_candidates_and_ordinary_phrases(self):
        samples = [
            ('합성 123456-12-123456', '123456-12-123456'),
            ('합성 123-1234-1234-12', '123-1234-1234-12'),
            ('합성 1234-12-1234567', '1234-12-1234567'),
            ('합성 1234-5678-9012', '1234-5678-9012'),
            ('시험 카드 4111111111111111', '4111111111111111'),
            ('합성 실명번호 850315 1000000', '850315 1000000'),
            ('합성 실명번호 8503151000000', '8503151000000'),
            ('발신 +82 10 0000 0000', '+82 10 0000 0000'),
            ('오늘 김하늘 고객님이 연락했다', '김하늘'),
            ('서류에 박새봄(45세) 기재', '박새봄'),
            ('오늘 이가온 씨가 확인', '이가온'),
            ('가입자 1985년 3월 15일생', '1985년 3월 15일'),
            ('예시동 777-12번지', '예시동 777-12번지'),
            ('시험 여권 M123A0000 발급', 'M123A0000'),
        ]
        for text, target in samples:
            with self.subTest(target=target):
                i=text.index(target)
                self.assertTrue(any(a <= i and i+len(target) <= b for a,b,_ in local_candidates(text)))
        for text in ['상담 고객', '해당 고객', '상품 12개', '회의 2026-12-11',
                     '상담 기록 2026년 12월 11일', '일반 범위 20-30']:
            self.assertFalse(local_candidates(text), text)

    def test_confirmed_text_values_are_masked_in_references(self):
        source = '고객명: 김하늘\n계좌: 123456789012\n김하늘 확인 완료.\n참고 123456789012 기록\n조회 99999999'
        raw=source.encode()
        for prompt in (False, True):
            masked,receipt=make_mask(raw,'.txt','columns',prompt=prompt)
            for needle in ('김하늘','123456789012'):
                self.assertNotIn(needle.encode(),masked)
            self.assertEqual(restore_bytes(masked,receipt),raw)
            self.assertEqual(residual_number_runs(masked.decode()),1)

    def test_xlsx_known_value_does_not_escape_in_unlabeled_cell(self):
        source=Workbook()
        source.active.append(['고객명','계좌','처리내용'])
        source.active.append(['김하늘','123456789012','김하늘 확인 완료. 참고 123456789012 기록'])
        source.create_sheet('상담 후속').append(['김하늘 확인. 참고 123456789012 기록'])
        out=BytesIO()
        source.save(out)
        source.close()
        raw=out.getvalue()
        for layout in ('auto','columns'):
            masked,receipt=make_xlsx_mask(raw,layout)
            book=load_workbook(BytesIO(masked))
            try:
                self.assertEqual(len(book.worksheets),2)
                for sheet in book.worksheets:
                    for row in sheet.values:
                        for value in row:
                            self.assertNotIn('김하늘',str(value))
                            self.assertNotIn('123456789012',str(value))
            finally:
                book.close()
            self.assertEqual(restore_workbook(masked,receipt),raw)

    def test_plain_result_rejects_active_content_but_allows_prose(self):
        for text in ('참고 https://example.invalid', '<a>sample</a>',
                     '연락 mailto:example@example.invalid',
                     '[참조]: 출처', 'www.example.invalid'):
            with self.subTest(text=text),self.assertRaises(UnsafeResultText):
                check_plain_result(text)
        check_plain_result('완료: 확인된 결과 (2건)\n연락처 예시 contact@example.invalid')

    def test_missing_age_has_sanitized_error_type(self):
        with patch('reversible_file.shutil.which',return_value=None):
            with self.assertRaises(CryptoDependencyError):
                crypto('age')


if __name__ == '__main__':
    unittest.main()
