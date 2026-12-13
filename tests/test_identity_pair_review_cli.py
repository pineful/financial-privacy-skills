"""Synthetic local review: decisions are exact, never outgoing waivers."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from openpyxl import Workbook, load_workbook

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from identity_residual_review import candidate_fragments, UnresolvedIdentity
from reversible_file import restore_bytes, make_mask

CLI=Path(__file__).resolve().parents[1]/'scripts'/'privacy.py'
AMBIGUOUS='협의 251128 / 일련 번호 7340286'
SECOND='예비 240320 / 서류 코드 6319205'
PHONE='010-3333-4444'


class IdentityPairReviewCLI(unittest.TestCase):
    def setUp(self):
        scratch=tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root=Path(scratch.name).resolve()
        appdata='LOCALAPPDATA' if sys.platform=='win32' else 'XDG_CONFIG_HOME'
        self.cfg=self.root/'cfg'
        self.maps=self.cfg/'financial-privacy'/'mappings'
        self.env={**os.environ,appdata:str(self.cfg)}

    def cli(self,*cmd,error=None):
        r=subprocess.run([sys.executable,str(CLI),*map(str,cmd)],env=self.env,
                         capture_output=True,timeout=30)
        for v in ('251128','7340286','240320','6319205',PHONE,'SHEET-CANARY',str(self.root)):
            self.assertNotIn(v.encode(),r.stdout+r.stderr)
        self.assertEqual(r.returncode,2 if error else 0,r.stderr.decode())
        if error:
            self.assertFalse(r.stdout)
            self.assertIn((error+':').encode(),r.stderr)
            return None
        return json.loads(r.stdout)

    def test_explicit_business_fields_do_not_trigger_e22(self):
        for date,code in [('결제 일자','대사번호'),('개설일','지급 식별자'),
                          ('정산일','보증 관리코드'),('방문 날짜','ticket ID')]:
            text=f'{date} [251128] / {code}: 7340286'
            self.assertEqual(list(candidate_fragments(text)),[],text)
            for enclosing in ('신분 번호 '+text,text+' (본인 확인)', 'RRN 확인\n'+text):
                self.assertTrue(list(candidate_fragments(enclosing)),enclosing)

    def test_punctuation_groups_do_not_bypass_required_fragments(self):
        for sep in ('…','‥','⋯'):
            text=f'수기 메모 25{sep}1128 / 7340{sep}286'
            with self.assertRaises(UnresolvedIdentity):
                make_mask(text.encode(),'.txt','auto',prompt=True)
            explicit=f'주민등록번호 앞부분 89{sep}1301 / 뒷부분 7130{sep}042'
            self.assertTrue(list(candidate_fragments(explicit)))

    def test_metadata_only_and_stale_or_unselected_fail_closed(self):
        src=self.root/'source.txt'
        src.write_text(AMBIGUOUS+'\n'+SECOND+'\n전화 '+PHONE,encoding='utf-8')
        out=self.root/'review'
        self.cli('mask-prompt',src,'--output-dir',out,error='E22')
        plan=self.cli('review-identity-pairs',src,'--prompt')
        self.assertEqual([a['number'] for a in plan['locations']],[1,2])
        self.assertEqual(plan['locations'][0]['parts'][0]['line'],1)
        d=plan['review_digest']
        base=['mask-prompt',src,'--output-dir',out,'--identity-pair-review-digest',d]
        self.cli(*base,'--confirm-business-pair-at','1',error='E22')
        self.cli(*base,'--confirm-business-pair-at','1','--mask-identity-pair-at','1',error='E23')
        opt=['--confirm-business-pair-at','1','--mask-identity-pair-at','2']
        self.cli(*base,*opt,'--mask-amounts',error='E23')
        src.write_bytes(src.read_bytes()+b'\nchanged')
        self.cli(*base,*opt,error='E23')
        self.assertFalse(out.exists() or self.maps.exists())

    def test_txt_and_xlsx_keep_one_pair_mask_another_and_restore(self):
        if not (shutil.which('age') and shutil.which('age-keygen')):
            if os.environ.get('PRIVACY_NATIVE_REQUIRE_AGE') == '1':
                self.fail('needs age 1.4.0')
            self.skipTest('needs age 1.4.0')
        self.cli('setup-local-keys')
        for ext,mode in (('txt','mask-prompt'),('xlsx','mask')):
            with self.subTest(ext=ext):
                src=self.root/('source.'+ext)
                out=self.root/('preview-'+ext)
                strings=[AMBIGUOUS,SECOND,'전화 '+PHONE]
                if ext=='xlsx':
                    b=Workbook()
                    ws=b.active
                    ws.title='SHEET-CANARY'
                    ws.append(['상담메모'])
                    for t in strings:
                        ws.append([t])
                    b.save(src)
                    b.close()
                    opt=['--review-note-spans']
                    review_opt=opt
                else:
                    src.write_text('\n'.join(strings),encoding='utf-8')
                    opt=[]
                    review_opt=['--prompt']
                plan=self.cli('review-identity-pairs',src,*review_opt)
                self.assertEqual([x['number'] for x in plan['locations']],[1,2])
                if ext=='xlsx':
                    self.assertEqual(plan['locations'][0]['parts'][0]['row'],2)
                report=self.cli(mode,src,'--output-dir',out,*opt,'--identity-pair-review-digest',plan['review_digest'],
                                '--confirm-business-pair-at','1','--mask-identity-pair-at','2')
                p=out/report['masked']
                if ext=='xlsx':
                    b=load_workbook(p)
                    masked='\n'.join(str(x[0]) for x in b.active.values)
                    b.close()
                else:
                    masked=p.read_text(encoding='utf-8')
                self.assertIn(AMBIGUOUS,masked)
                for raw in ('240320','6319205',PHONE):
                    self.assertNotIn(raw,masked)
                restored=self.root/('restored.'+ext)
                self.cli('restore',p,self.maps/report['mapping'],'--output',restored,'--confirm-local-restore')
                self.assertEqual(src.read_bytes(),restored.read_bytes())

    def test_clear_identity_signals_never_get_a_keep_selector(self):
        text='실명 확인 251128 / 고객번호 7340286'
        src=self.root/'source.txt'
        src.write_text(text,encoding='utf-8')
        plan=self.cli('review-identity-pairs',src,'--prompt')
        self.assertFalse(plan['locations'])
        self.assertTrue(plan['cannot_keep'])
        self.cli('mask-prompt',src,'--output-dir',self.root/'out','--identity-pair-review-digest',
                 plan['review_digest'],'--confirm-business-pair-at','1',error='E22')
