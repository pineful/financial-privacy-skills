"""Run the real local CLI with disposable synthetic data only, including on Windows."""
from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'reversible_file.py'
sys.path.insert(0, str(SCRIPT.parent))
import reversible_file

WIN = sys.platform == 'win32'
VALID_MARKERS = ['하늘', '공일공 일이삼사 오육칠팔', '1992.07.23',
                 '김 과장', 'XLSX_HIDDEN_QZ', 'XLSX_NOTE_QZ', 'XLSX_TAB_QZ', 'XLSX_META_QZ',
                 'XLSX_CUSTOM_ID_QZ', 'XLSX_UNKNOWN_PAIR_QZ']


class NativeEngine(unittest.TestCase):
    def test_default_does_not_require_linux_guard(self):
        with patch.object(sys, 'argv', ['tool', 'setup-local-keys']), \
             patch.object(reversible_file, 'setup', return_value={'state':'LOCAL_KEYS_READY'}), \
             patch.object(reversible_file.os, 'umask'), \
             patch.object(reversible_file, 'require_no_egress', side_effect=AssertionError), \
             patch.object(reversible_file, 'print', create=True):
            self.assertEqual(reversible_file.main(), 0)


class NativeCLI(unittest.TestCase):
    def setUp(self):
        if not shutil.which('age') or not shutil.which('age-keygen'):
            if os.environ.get('PRIVACY_NATIVE_REQUIRE_AGE') == '1':
                self.fail('age executables required by the native gate')
            self.skipTest('needs age 1.4.0')
        self.assertEqual(subprocess.check_output(['age','--version'],text=True).strip(), 'v1.4.0')
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.p=Path(temp.name).resolve()
        self.assertFalse(WIN and 'WSL_DISTRO_NAME' in os.environ, 'Windows gate must be native')
        self.cfg=self.p/'local-app'
        self.call('setup-local-keys')
        self.mask_cfg=self.p/'public-only'
        target=self.mask_cfg/'financial-privacy'
        target.mkdir(parents=True,mode=0o700)
        if WIN:
            from windows_local_security import restrict_private
            restrict_private(target)
        shutil.copyfile(self.cfg/'financial-privacy'/'recipient.agepub',target/'recipient.agepub')

    def call(self,*args,ok=True,cfg=None,error=None):
        env={**os.environ, ('LOCALAPPDATA' if WIN else 'XDG_CONFIG_HOME'):str(cfg or self.cfg)}
        runner = ('import runpy,sys; '
                  'sys.path.insert(0,sys.argv[1]); sys.argv=sys.argv[2:]; '
                  'exec("def reject_network(event,args):\\n'
                  ' if event.startswith(\\"socket.\\"): raise RuntimeError(\\"UNEXPECTED_NETWORK\\")"); '
                  'sys.addaudithook(reject_network); runpy.run_path(sys.argv[0], run_name="__main__")')
        p=subprocess.run([sys.executable,'-c',runner,str(SCRIPT.parent),str(SCRIPT),*map(str,args)],
                         env=env,capture_output=True,timeout=30)
        log=p.stdout+p.stderr
        for needle in [*VALID_MARKERS,'AGE-SECRET-KEY-PQ-',str(self.p)]:
            self.assertNotIn(needle.encode(),log)
        self.assertEqual(p.returncode,0 if ok else 2,(p.returncode,p.stdout,p.stderr))
        if ok:
            result=json.loads(p.stdout)
            self.assertEqual(result['network_guard'],'not_forced_local_tools_only')
            return result
        self.assertFalse(p.stdout)
        if error:
            self.assertIn((error + ":").encode(),p.stderr)

    def mapping(self,report,job,cfg=None):
        self.assertEqual(report['mapping_location'],'PRIVATE_VAULT')
        self.assertEqual(set(x.name for x in job.iterdir()),{report['masked']})
        return (cfg or self.cfg)/'financial-privacy'/'mappings'/report['mapping']

    def make_workbook(self, name='합성 문서.xlsx', formula=False, merge=False):
        from openpyxl.comments import Comment
        w=Workbook()
        s=w.active; s.title='XLSX_TAB_QZ'
        s.append(['고객명','계좌번호','비고','상태','보조','검토'])
        s.append(['하늘','XLSX_CUSTOM_ID_QZ','공일공 일이삼사 오육칠팔','검토 대기', '유지', '유지'])
        s.append(['김 과장',470011223344,'1992.07.23','다음 영업일', '유지', '유지'])
        s['F2'].comment=Comment('XLSX_NOTE_QZ','Reviewer')
        s['F2'].hyperlink='https://example.invalid/XLSX_NOTE_QZ'
        s['G1']='XLSX_HIDDEN_QZ';s.column_dimensions['G'].hidden=True
        s['A4']='XLSX_HIDDEN_QZ';s.row_dimensions[4].hidden=True
        z=w.create_sheet('hidden'); z.sheet_state='hidden'; z['A1']='XLSX_HIDDEN_QZ'
        w.properties.creator='XLSX_META_QZ'
        if formula:s['F3']='=1+1'
        if merge:s.merge_cells('H1:I2')
        p=self.p/name
        w.save(p)
        return p

    def test_workbook_projection_and_exact_restore(self):
        source=self.make_workbook()
        job=self.p/'엑셀 마스킹'
        step=self.call('mask',source,'--output-dir',job,cfg=self.mask_cfg)
        self.assertEqual(step['state'],'REVIEW_REQUIRED')
        masked=job/'masked.xlsx'; receipt=self.mapping(step,job,self.mask_cfg)
        self.assertEqual(step['workbook_preview'],'VISIBLE_VALUES_ONLY')
        self.assertTrue(receipt.read_bytes().startswith(b'age-encryption.org/v1\n'))
        with ZipFile(masked) as z:
            joined=b'\n'.join(z.read(n) for n in z.namelist())
            for m in VALID_MARKERS:
                self.assertNotIn(m.encode(),joined)
                self.assertNotIn(m.encode(),receipt.read_bytes())
        w=load_workbook(io.BytesIO(masked.read_bytes()))
        self.assertEqual(w.sheetnames,['Sheet1'])
        self.assertEqual(w.active['D2'].value,'검토 대기')
        self.assertEqual(w.active['F2'].value,'유지')
        self.assertFalse(w.active['F2'].hyperlink)
        self.assertIsNone(w.active['F2'].comment)
        w.close()
        dst=self.p/'복원.xlsx'
        self.call('restore',masked,receipt,'--output',dst,'--confirm-local-restore',cfg=self.mask_cfg,ok=False)
        self.call('restore',masked,receipt,'--output',dst,ok=False,error='E10')
        wrong=self.p/'wrong'
        self.call('setup-local-keys',cfg=wrong)
        self.call('restore',masked,receipt,'--output',dst,'--confirm-local-restore',cfg=wrong,ok=False)
        other=self.p/'변경.xlsx'
        other.write_bytes(masked.read_bytes()+b'change')
        self.call('restore',other,receipt,'--output',dst,'--confirm-local-restore',ok=False)
        second=self.p/'다른 작업'
        second_map=self.mapping(self.call('mask',source,'--output-dir',second,cfg=self.mask_cfg),second,self.mask_cfg)
        self.call('restore',masked,second_map,'--output',dst,'--confirm-local-restore',ok=False)
        self.assertFalse(dst.exists())
        self.call('restore',masked,receipt,'--output',dst,'--confirm-local-restore')
        self.assertEqual(source.read_bytes(),dst.read_bytes())
        self.call('restore',masked,receipt,'--output',dst,'--confirm-local-restore',ok=False,error='E11')
        self.assertEqual(source.read_bytes(),dst.read_bytes())
        self.call('setup-local-keys',ok=False,error='E12')

    @unittest.skipUnless(WIN, 'native NTFS DACL test')
    def test_win_first_use_vault_is_only_visible_with_private_acl(self):
        import windows_local_security as wls

        root = self.mask_cfg/'financial-privacy'
        vault = root/'mappings'
        entering, resume = Event(), Event()
        real_restrict = wls.restrict_private

        def pause_first(path):
            if not entering.is_set():
                entering.set()
                if not resume.wait(10):
                    raise AssertionError('first creator did not resume')
            return real_restrict(path)

        # Deliberately stop the first creator before the DACL is written.
        # With old code, the second process sees an inherited DACL here.
        with patch.object(reversible_file,'config',return_value=root), \
             patch.object(wls,'restrict_private',side_effect=pause_first), \
             ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(reversible_file.default_vault, self.p/'first')
            try:
                self.assertTrue(entering.wait(10))
                self.assertFalse(vault.exists(), 'vault was published before ACL verification')
                self.assertEqual(reversible_file.default_vault(self.p/'second'),vault)
                wls.check_private(vault)
            finally:
                resume.set()
            self.assertEqual(first.result(timeout=10),vault)
        self.assertFalse(list(root.glob('.mappings-stage-*')))

    def test_overlapping_requests_keep_distinct_outputs(self):
        def mask_job(index):
            private = f'SYNTHETIC-ACCOUNT-{index}'
            other = f'SYNTHETIC-ACCOUNT-{1-index}'
            source = self.p / f'source-{index}.txt'
            source.write_text(f'계좌번호: {private}\nSTATUS: RECEIVED\n', encoding='utf-8')
            out = self.p / f'job-{index}'
            report=self.call('mask',source,'--output-dir',out,cfg=self.mask_cfg)
            self.assertEqual(report['state'],'REVIEW_REQUIRED')
            mapping=self.mapping(report,out,self.mask_cfg)
            data = (out/'masked.txt').read_text(encoding='utf-8')
            for marker in (private, other):
                self.assertNotIn(marker,data)
            return source,out,mapping
        with ThreadPoolExecutor(max_workers=2) as pool:
            a,b = list(pool.map(mask_job, (0,1)))
        self.assertNotEqual((a[1]/'masked.txt').read_bytes(),(b[1]/'masked.txt').read_bytes())
        rejected = self.p/'crossed.txt'
        for one,other in [(a,b),(b,a)]:
            self.call('restore',one[1]/'masked.txt',other[2],
                      '--output',rejected,'--confirm-local-restore',ok=False)
        self.assertFalse(rejected.exists())

        def restore_job(pair):
            original, job, mapping = pair
            dest = job/'restored.txt'
            self.assertEqual(self.call('restore',job/'masked.txt', mapping,
                                       '--output',dest,'--confirm-local-restore')['state'], 'RESTORED_LOCAL')
            self.assertEqual(dest.read_bytes(),original.read_bytes())
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(restore_job,(a,b)))

    def test_formula_merge_and_unsafe_formats_hold(self):
        for i, kw in enumerate([{'formula':True},{'merge':True}]):
            src=self.make_workbook(f'case{i}.xlsx',**kw)
            out=self.p/f'hold{i}'
            self.call('mask',src,'--output-dir',out,ok=False,error='E14' if i==0 else None)
            self.assertFalse(out.exists())
        src=self.p/'unsupported.xlsm';src.write_bytes(self.make_workbook().read_bytes())
        self.call('mask',src,'--output-dir',self.p/'unsupported',ok=False)

    def test_korean_note_and_key_value_workbook(self):
        source=self.p/'합성 메모.txt'
        source.write_bytes('하늘이가 직접 왔다. 김 과장\r\n생년월일: 1992.07.23\r\n공일공 일이삼사 오육칠팔'.encode())
        job=self.p/'한글 메모'
        report=self.call('mask',source,'--output-dir',job)
        for m in VALID_MARKERS[:4]:
            self.assertNotIn(m.encode(),(job/'masked.txt').read_bytes())
        dst=self.p/'돌아온 메모.txt'
        self.call('restore',job/'masked.txt',self.mapping(report,job),'--output',dst,'--confirm-local-restore')
        self.assertEqual(source.read_bytes(),dst.read_bytes())

        src=self.p/'pairs.xlsx'
        w=Workbook(); w.active.append(['등록일지','XLSX_UNKNOWN_PAIR_QZ']); w.save(src)
        job2=self.p/'항목 값'
        report=self.call('mask',src,'--output-dir',job2,'--layout','pairs')
        with ZipFile(job2/'masked.xlsx') as z:
            self.assertNotIn(b'XLSX_UNKNOWN_PAIR_QZ',z.read('xl/worksheets/sheet1.xml'))
        dst2=self.p/'pairs-restored.xlsx'
        self.call('restore',job2/'masked.xlsx',self.mapping(report,job2),'--output',dst2,'--confirm-local-restore')
        self.assertEqual(src.read_bytes(),dst2.read_bytes())

    def test_default_vault_and_amount_opt_in_use_real_encryption(self):
        source=self.p/'new-review.txt'
        raw=('신규 고객에게 안내했다. 차량 12가3456. 고객번호 EX-0042. '
             '접속 IP 192.0.2.4. 거주지는 가상군 예시면입니다. 이체금: 3억2천만원.').encode()
        source.write_bytes(raw)
        for opt in (False,True):
            out=self.p/f'amount-{opt}'
            report=self.call('mask-prompt',source,'--output-dir',out,
                             *(['--mask-amounts'] if opt else []),cfg=self.mask_cfg)
            masked=out/'masked.txt'
            receipt=self.mapping(report,out,self.mask_cfg)
            data=masked.read_bytes()
            self.assertIn('신규 고객'.encode(),data)
            self.assertEqual('3억2천만원'.encode() in data,not opt)
            for marker in ('12가3456','EX-0042','192.0.2.4','가상군 예시면'):
                self.assertNotIn(marker.encode(),data)
                self.assertNotIn(marker.encode(),receipt.read_bytes())
            self.call('check-pair',masked,receipt)
            restored=self.p/f'checked-{opt}.txt'
            self.call('restore',masked,receipt,'--output',restored,'--confirm-local-restore')
            self.assertEqual(restored.read_bytes(),raw)

    def test_selective_note_round_trip_after_exact_customer_review(self):
        source=self.p/'consultation.txt'
        raw=('윤호 씨에게 안내했다. 윤호 고객님이 연락했다. 구매 고객님과 자산 고객 문의를 접수했다.\n상품: 정기예금\n'
             '상담메모: 일반 안내 후 010-3333-4444 연락. 시험 번호 000101.3000000 확인.').encode()
        source.write_bytes(raw)
        job=self.p/'selective-note'
        self.call('mask',source,'--output-dir',job,'--review-note-spans',ok=False,error='E20')
        self.assertFalse(job.exists())
        review=self.call('review-customer-labels',source,'--review-note-spans')
        self.assertGreater(len(review['positions']),0)
        report=self.call('mask',source,'--output-dir',job,'--review-note-spans',
                         '--customer-review-digest',review['review_digest'],
                         *(arg for pos in review['positions'] for arg in ('--confirm-business-at',pos)))
        self.assertEqual(report['state'],'REVIEW_REQUIRED')
        self.assertEqual(report['note_policy'],'CANDIDATE_ONLY_MANUAL_REVIEW')
        self.assertEqual(report['customer_name_review_candidates'],0)
        preview=job/'masked.txt'
        self.assertIn('일반 안내'.encode(),preview.read_bytes())
        self.assertIn('구매 고객님'.encode(),preview.read_bytes())
        self.assertIn('자산 고객'.encode(),preview.read_bytes())
        self.assertNotIn(b'010-3333-4444',preview.read_bytes())
        self.assertNotIn(b'000101.3000000',preview.read_bytes())
        self.assertNotIn('윤호'.encode(),preview.read_bytes())
        mapping=self.mapping(report,job)
        exact=self.p/'consultation-restore.txt'
        self.call('restore',preview,mapping,'--output',exact,'--confirm-local-restore')
        self.assertEqual(exact.read_bytes(),raw)

    def test_ambiguous_short_customer_alone_is_held_without_an_output(self):
        source=self.p/'short-customer.txt'
        source.write_text('가온 고객님 연락. 무역 고객 안내.',encoding='utf-8')
        out=self.p/'ambiguous-hold'
        self.call('mask-prompt',source,'--output-dir',out,ok=False,error='E20')
        self.assertFalse(out.exists())

    def test_preview_and_vault_must_not_overlap(self):
        source=self.p/'overlap.txt'
        source.write_text('고객번호: EX-0042',encoding='utf-8')
        vault=self.cfg/'financial-privacy'/'mappings'
        self.call('mask',source,'--output-dir',vault/'private-preview',ok=False,error='E09')
        self.assertFalse(vault.exists())
        outer=self.cfg/'financial-privacy'
        self.call('mask',source,'--output-dir',vault,'--vault-dir',outer,ok=False,error='E09')
        self.call('mask',source,'--output-dir',self.cfg,'--vault-dir',outer,ok=False,error='E09')
        self.assertFalse(vault.exists())

    def test_unissued_token_cli_error_does_not_expose_values(self):
        source=self.p/'unissued-source.txt'
        source.write_text('고객번호: EX-0042\n',encoding='utf-8')
        job=self.p/'unissued'
        report=self.call('mask',source,'--output-dir',job)
        mapping=self.mapping(report,job)
        token='ZPRIV2_'+'1'*32+'_'+'2'*32+'_END'
        edited=self.p/'unissued-edited.txt'
        edited.write_text(token,encoding='utf-8')
        self.call('plan-result',edited,'--pair',job/'masked.txt',mapping,ok=False,error='E13')

    def test_reported_residuals_encrypt_and_restore(self):
        source=self.p/'synthetic-interleaved.txt'
        source.write_bytes(('김하늘이 송금했다. 계좌 000-00-200001로 12,340,000원. '
                            '다른 계좌는 000-0000-200002. 카드번호 0000-1111-2222-3333. '
                            '확인 문장. 주민번호 앞 6자리 880633, 뒷자리 5******.').encode())
        values=('김하늘','000-00-','200001','12,340,000','000-0000-200002',
                '0000-1111-2222-3333','880633','5******')
        for operation in ('mask','mask-prompt'):
            dest=self.p/operation
            report=self.call(operation,source,'--output-dir',dest,'--mask-amounts',cfg=self.mask_cfg)
            preview,mapping=dest/'masked.txt',self.mapping(report,dest,self.mask_cfg)
            for value in values:
                self.assertNotIn(value.encode(),preview.read_bytes())
                self.assertNotIn(value.encode(),mapping.read_bytes())
            self.assertIn('로 '.encode(),preview.read_bytes())
            self.assertIn('원.'.encode(),preview.read_bytes())
            restored=self.p/(operation+'-restored.txt')
            self.call('restore',preview,mapping,'--output',restored,'--confirm-local-restore')
            self.assertEqual(restored.read_bytes(),source.read_bytes())

        source=self.p/'synthetic-short-labels.xlsx'
        w=Workbook()
        w.active.append(('고객명','계좌','전화','금액','상태'))
        w.active.append(('합성고객','PRIVATE-ACCOUNT-ZQ','PRIVATE-TELEPHONE-ZQ',91723981,'대기'))
        w.save(source)
        for layout in ('auto','columns'):
            dest=self.p/('short-headers-'+layout)
            report=self.call('mask',source,'--output-dir',dest,'--layout',layout,'--mask-amounts',cfg=self.mask_cfg)
            preview,mapping=dest/'masked.xlsx',self.mapping(report,dest,self.mask_cfg)
            with ZipFile(preview) as z:
                xml=b'\n'.join(z.read(n) for n in z.namelist())
            for value in (b'PRIVATE-ACCOUNT-ZQ',b'PRIVATE-TELEPHONE-ZQ',b'91723981'):
                self.assertNotIn(value,xml)
                self.assertNotIn(value,mapping.read_bytes())
            self.assertIn('대기',load_workbook(io.BytesIO(preview.read_bytes())).active['E2'].value)
            restored=self.p/('short-headers-'+layout+'-restored.xlsx')
            self.call('restore',preview,mapping,'--output',restored,'--confirm-local-restore')
            self.assertEqual(restored.read_bytes(),source.read_bytes())


if __name__ == '__main__':
    unittest.main()
