"""Exact per-source label decisions through the public CLI; synthetic files only."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from openpyxl import Workbook, load_workbook

CLI = Path(__file__).resolve().parents[1] / 'scripts' / 'privacy.py'
WIN = sys.platform == 'win32'
NAME, BUSINESS = '가온', '공무'
SECRET = '010-3333-4444'
SOURCE_TEXT = f'{NAME} 고객님 연락. {BUSINESS} 고객에게 안내. 전화 {SECRET}.'
TEXT_POS = ['text:0:2', f'text:{SOURCE_TEXT.index(BUSINESS)}:{SOURCE_TEXT.index(BUSINESS)+2}']


class CustomerLabelCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.cfg = self.root / 'settings'
        self.vault = self.cfg / 'financial-privacy' / 'mappings'
        self.env = {**os.environ, ('LOCALAPPDATA' if WIN else 'XDG_CONFIG_HOME'):str(self.cfg)}
        self.dest = self.root / 'preview'

    def call(self, *args, error=None):
        p = subprocess.run([sys.executable,str(CLI),*map(str,args)],env=self.env,
                           capture_output=True,timeout=30)
        for marker in (NAME, BUSINESS, SECRET, str(self.root), 'SHEET_CANARY', 'SOURCE_CANARY'):
            self.assertNotIn(marker.encode(),p.stdout+p.stderr)
        self.assertEqual(p.returncode,2 if error else 0,(p.returncode,p.stdout,p.stderr))
        if error:
            self.assertFalse(p.stdout)
            self.assertIn((error+':').encode(),p.stderr)
            self.assertFalse(self.dest.exists())
            self.assertFalse(self.vault.exists() and list(self.vault.iterdir()))
            self.assertFalse(list(self.root.rglob('.privacy-stage-*')))
        else:
            return json.loads(p.stdout)

    def setup_keys(self):
        if not shutil.which('age') or not shutil.which('age-keygen'):
            if os.environ.get('PRIVACY_NATIVE_REQUIRE_AGE') == '1':
                self.fail('needs age 1.4.0')
            self.skipTest('needs age 1.4.0')
        self.call('setup-local-keys')

    def workbook(self, mixed):
        src = self.root / 'SOURCE_CANARY.xlsx'
        wb = Workbook()
        hidden=wb.active; hidden.sheet_state='hidden'
        ws=wb.create_sheet('SHEET_CANARY')
        ws['B3']=SOURCE_TEXT if mixed else f'{NAME} 고객님 연락.'
        ws.row_dimensions[2].hidden = True
        ws.column_dimensions['A'].hidden = True
        wb.save(src)
        wb.close()
        return src

    def test_block_plain_markdown_prompt_and_workbook_before_creating_artifacts(self):
        for mixed in (False,True):
            for cmd,suffix in (('mask','.txt'),('mask','.md'),('mask-prompt','.txt'),('mask','.xlsx')):
                with self.subTest(cmd=cmd,suffix=suffix,mixed=mixed):
                    if suffix == '.xlsx':
                        src=self.workbook(mixed)
                    else:
                        src=self.root / ('SOURCE_CANARY'+suffix)
                        src.write_bytes((SOURCE_TEXT if mixed else f'{NAME} 고객님 연락.').encode())
                    self.call(cmd,src,'--output-dir',self.dest,error='E20')

    def test_partial_wrong_duplicate_tampered_and_stale_prompt_review(self):
        src=self.root / 'SOURCE_CANARY.txt'
        src.write_bytes(SOURCE_TEXT.encode())
        manifest=self.call('review-customer-labels',src,'--prompt')
        a,b=manifest['positions']
        self.assertEqual([a,b],TEXT_POS)
        proof=manifest['review_digest']
        opts=['--customer-review-digest',proof,'--mask-name-at',a,'--confirm-business-at',b]
        for approval in (opts[:-2], opts[:-1]+['text:0:3'],
                         opts+['--confirm-business-at',a],
                         opts[:1]+['0'*64]+opts[2:],
                         opts[2:]):
            self.call('mask-prompt',src,'--output-dir',self.dest,*approval,error='E21')
        self.call('mask',src,'--output-dir',self.dest,*opts,error='E21')
        src.write_bytes((SOURCE_TEXT+' 변경').encode())  # same candidate positions, different bytes
        self.call('mask-prompt',src,'--output-dir',self.dest,*opts,error='E21')

    def test_numbered_locations_are_source_bound_without_printing_words(self):
        self.setup_keys()
        src=self.root/'SOURCE_CANARY.txt'
        raw=(f'안내 기록\r\n  {NAME} 고객님 연락.\r\n {BUSINESS} 고객에게 안내. 전화 {SECRET}.').encode()
        src.write_bytes(raw)
        manifest=self.call('review-customer-labels',src,'--prompt')
        self.assertEqual(manifest['locations'],[
            {'number':1,'line':2,'column':3,'length':2},
            {'number':2,'line':3,'column':2,'length':2},
        ])
        args=('mask-prompt',src,'--output-dir',self.dest,'--customer-review-digest',
              manifest['review_digest'],'--mask-name-at','1','--confirm-business-at','2')
        self.call(*args,'--confirm-business-at',manifest['positions'][0],error='E21')
        self.call(*args[:-1],'3',error='E21')
        src.write_bytes(raw.replace('안내 기록'.encode(),'내부 기록'.encode()))
        self.call(*args,error='E21')
        src.write_bytes(raw)
        self.call(*args)
        masked=(self.dest/'masked.txt').read_text(encoding='utf-8')
        self.assertNotIn(NAME,masked)
        self.assertIn(BUSINESS,masked)

    def test_local_context_adds_a_mask_and_is_bound_to_the_review(self):
        self.setup_keys()
        src=self.root / 'SOURCE_CANARY.txt'
        raw=SOURCE_TEXT.encode()
        src.write_bytes(raw)
        context=self.root / 'local-spans.json'
        details={'source_sha256':hashlib.sha256(raw).hexdigest(),
                 'spans':[{'start':0,'end':2,'kind':'PERSON_CONTEXT'}]}
        context.write_text(json.dumps(details),encoding='utf-8')
        side=['--local-context-spans',context]
        manifest=self.call('review-customer-labels',src,'--prompt',*side)
        self.assertEqual(manifest['positions'],TEXT_POS[1:])
        args=['mask-prompt',src,'--output-dir',self.dest,*side,
              '--customer-review-digest',manifest['review_digest'],
              '--confirm-business-at',TEXT_POS[1]]
        context.write_text(json.dumps(details,indent=2),encoding='utf-8')
        self.call(*args,error='E21')
        context.write_text(json.dumps(details),encoding='utf-8')
        self.call(*args)
        masked=(self.dest/'masked.txt').read_text(encoding='utf-8')
        self.assertNotIn(NAME,masked)
        self.assertIn(BUSINESS,masked)

    def test_exact_approval_masks_only_the_selected_name_and_restores_txt(self):
        self.setup_keys()
        src=self.root / 'SOURCE_CANARY.txt'
        # Same string, different meaning at different positions. No global exemption.
        specimen=f'{BUSINESS} 고객님 연락. {BUSINESS} 고객 대상 안내. 전화 {SECRET}.'
        src.write_bytes(specimen.encode())
        manifest=self.call('review-customer-labels',src,'--prompt')
        a,b=manifest['positions']
        report=self.call('mask-prompt',src,'--output-dir',self.dest,
                         '--customer-review-digest',manifest['review_digest'],
                         '--mask-name-at',a,'--confirm-business-at',b)
        self.assertEqual(report['state'],'REVIEW_REQUIRED')
        view=self.dest/'masked.txt'
        body=view.read_text(encoding='utf-8')
        self.assertNotIn(BUSINESS+' 고객님',body)
        self.assertIn(BUSINESS+' 고객 대상',body)
        self.assertNotIn(SECRET,body)
        recovered=self.root/'restored.txt'
        self.call('restore',view,self.vault/report['mapping'],'--confirm-local-restore','--output',recovered)
        self.assertEqual(recovered.read_bytes(),src.read_bytes())

    def test_workbook_review_uses_original_sheet_row_column(self):
        self.setup_keys()
        src=self.workbook(True)
        manifest=self.call('review-customer-labels',src,'--layout','columns','--xlsx-result-only')
        a,b=manifest['positions']
        self.assertEqual(a,'xlsx:2:3:2:0:2')
        self.assertEqual(manifest['locations'][0],
                         {'number':1,'line':1,'column':1,'length':2,'sheet':2,'row':3,'cell_column':2})
        self.assertEqual(b,'xlsx:2:3:2:'+TEXT_POS[1].removeprefix('text:'))
        opts=['--customer-review-digest',manifest['review_digest'],
              '--mask-name-at',a,'--confirm-business-at',b]
        base=['mask',src,'--output-dir',self.dest,'--layout','columns','--xlsx-result-only']
        self.call(*base,*opts[:-1]+[b.replace('xlsx:2:','xlsx:1:')],error='E21')
        report=self.call(*base,*opts)
        self.assertEqual(report['state'],'REVIEW_REQUIRED')
        self.assertEqual(report['workbook_recovery'],'EDITED_RESULT_ONLY')
        view=load_workbook(self.dest/'masked.xlsx',read_only=True)
        self.addCleanup(view.close)
        body=view.active['A2'].value
        self.assertIn(BUSINESS+' 고객',body)
        self.assertNotIn(NAME,body)
        self.assertNotIn(SECRET,body)


if __name__ == '__main__':
    unittest.main()
