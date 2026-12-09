"""Exercise the CLI with private, invented fixtures. No model credentials required."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from openpyxl import Workbook, load_workbook

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT/'scripts'/'safe_projection.py'
CANARY = 'QZ-SYNTHETIC-CONFIDENTIAL-ONLY-617'


class ProjectionCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name).resolve()
        if sys.platform == 'win32':
            sys.path.insert(0,str(CLI.parent))
            from windows_local_security import restrict_private
            restrict_private(self.p)

    def call(self,*args,success=True):
        result = subprocess.run([sys.executable,str(CLI),*map(str,args)],capture_output=True,timeout=30)
        self.assertNotIn(CANARY.encode(),result.stdout+result.stderr)
        self.assertEqual(result.returncode,0 if success else 2,result.stderr)
        if success:
            return json.loads(result.stdout)
        self.assertEqual(result.stdout,b'')

    def book(self, kind=None):
        path = self.p/'source-개인.xlsx'
        book = Workbook()
        book.active.title = 'SYNTHETIC-PRIVATE'
        book.active.append(['Name','Memo','Int','Literal'])
        book.active.append([CANARY,'금융 테스트',7,None])
        book.active.append(['Another',None,42,None])
        book.active['D3'] = '=SYNTHETIC()'
        book.active['D3'].data_type = 's'
        if kind == 'formula':
            book.active['D3'].data_type = 'f'
        if kind == 'hidden':
            book.active.row_dimensions[3].hidden = True
        if kind == 'comment':
            from openpyxl.comments import Comment
            book.active['B2'].comment = Comment(CANARY,'synthetic')
        book.save(path)
        book.close()
        return path

    def test_fixed_form_projection_without_raw_content_and_hold_damaged(self):
        source = self.p/'note.txt'
        output = self.p/'request.json'
        for raw in (b'\xffSTATUS: PARTIAL\nNEXT: 1500',
                    'STATUS: PARTIAL\nNEXT: 1500\n\ufffd'.encode(),
                    'STATUS: PARTIAL\nNEXT: 1500\nSTATUS: RECEIVED'.encode(),
                    'STATUS: PARTIAL\nNEXT: 150Q'.encode(),b'KEN:\x00'):
            source.write_bytes(raw)
            self.call('prepare-form',source,'--output',output,success=False)
            self.assertFalse(output.exists())
        source.write_text(f'STATUS: PARTIAL\nNEXT: 1500\nName: {CANARY}',encoding='utf-8')
        req = self.call('prepare-form',source,'--output',output)
        self.assertEqual(req['sha256'],hashlib.sha256(output.read_bytes()).hexdigest())
        self.assertEqual(json.loads(output.read_bytes()),
                         {'schema':'financial-privacy-fixed-form-v1','status':'서류 일부 접수',
                          'next_business_day_time':'15:00'})
        self.assertNotIn(CANARY.encode(),output.read_bytes())

    def test_order_exact_permutation_and_local_values(self):
        source = self.book()
        pub,receipt,reply,dest = (self.p/n for n in ('request.json','local.json','reply.json','finish.xlsx'))
        args = ('--local-receipt',receipt)
        prepared = self.call('prepare-order',source,'--output',pub,*args)
        self.assertEqual(prepared['sha256'],hashlib.sha256(pub.read_bytes()).hexdigest())
        request = json.loads(pub.read_bytes())
        self.assertEqual(set(request),{'schema','row_ids'})
        self.assertNotIn(b'SYNTHETIC',pub.read_bytes())
        self.assertNotIn(hashlib.sha256(source.read_bytes()).hexdigest().encode(),pub.read_bytes())
        a,b = request['row_ids']
        for bad in ([],[a],[a,a],[a,'R'+'a'*24],[a.lower(),b],[[a],b]):
            reply.write_text(json.dumps({'row_ids':bad}))
            self.call('plan-order',source,*args,'--result',reply,success=False)
        reply.write_text('{"row_ids":[],"row_ids":'+json.dumps([a,b])+'}')
        self.call('plan-order',source,*args,'--result',reply,success=False)
        reply.write_text(json.dumps({'row_ids':[b,a]}))
        plan = self.call('plan-order',source,*args,'--result',reply)
        self.assertFalse(dest.exists())
        apply = ('apply-order',source,*args,'--result',reply,'--output',dest,
                 '--approval-digest',plan['approval_digest'])
        reply.write_text(json.dumps({'row_ids':[a,b]}))
        self.call(*apply,success=False)
        self.assertFalse(dest.exists())
        reply.write_text(json.dumps({'row_ids':[b,a]}))
        self.assertEqual(self.call(*apply)['state'],'ORDER_APPLIED_LOCALLY')
        self.call(*apply,success=False)
        after = load_workbook(dest)
        try:
            self.assertEqual(list(after.active.values),[('Name','Memo','Int','Literal'),
                 ('Another',None,42,'=SYNTHETIC()'),(CANARY,'금융 테스트',7,None)])
            self.assertEqual(after.active['D2'].data_type,'s')
        finally:
            after.close()

    def test_reject_hidden_embedded_formula_and_damaged_workbooks(self):
        pub,receipt = (self.p/n for n in ('request.json','local.json'))
        for kind in ('hidden','formula','comment','truncated','encrypted'):
            source = self.book(kind)
            if kind == 'truncated':
                source.write_bytes(source.read_bytes()[:200])
            if kind == 'encrypted':
                source.write_bytes(bytes.fromhex('D0CF11E0A1B11AE1')+b'invalid stub')
            self.call('prepare-order',source,'--output',pub,'--local-receipt',receipt,success=False)
            self.assertFalse(pub.exists())
            self.assertFalse(receipt.exists())
