"""End-to-end CLI tests with actual age encryption using synthetic inputs only."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=ROOT/'scripts/reversible_file.py'
AGE=shutil.which('age')
AGE_KEYGEN=shutil.which('age-keygen')
READY=(sys.platform.startswith('linux') and AGE and AGE_KEYGEN
       and subprocess.run([AGE,'--version'],capture_output=True,text=True).stdout.strip()=='v1.4.0')
MARK='SYNTHETIC_INTERNAL_ID_QZCN48'
USER='하늘'
ACCT='1001-123-111222'
DOB='1992.07.23'
TEXT=f'하늘이가 직접 왔다.\r\n생년월일: {DOB}\r\n계좌번호: {ACCT}\r\n고객 내부번호: {MARK}\r\n다음 영업일 15시.\r\n'
MUST_HIDE=[USER,ACCT,DOB,MARK]

@unittest.skipUnless(READY,'need verified Linux age 1.4.0 runtime')
class ReversibleCLI(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.p=Path(self.t.name)
        self.restore_config=self.p/'restore'
        self.mask_config=self.p/'mask'
        self.call('setup-local-keys',config=self.restore_config,ok=True)
        src=self.restore_config/'financial-privacy'
        dst=self.mask_config/'financial-privacy'
        dst.mkdir(parents=True,mode=0o700)
        shutil.copyfile(src/'recipient.agepub',dst/'recipient.agepub')
        self.assertFalse((dst/'identity.agekey').exists())
        self.assertEqual((src/'identity.agekey').stat().st_mode & 0o777,0o600)
    def call(self,*args,config,ok):
        r=subprocess.run([sys.executable,str(SCRIPT),*map(str,args)],capture_output=True,
                         env={**os.environ,'XDG_CONFIG_HOME':str(config)},timeout=15)
        self.assertEqual(r.returncode,0 if ok else 2,(r.returncode,r.stderr))
        for v in MUST_HIDE+[str(self.p),'AGE-SECRET-KEY-PQ-']:
            self.assertNotIn(v.encode(),r.stdout+r.stderr)
        if ok:
            j=json.loads(r.stdout)
            self.assertEqual(j['network_guard'],'not_forced_local_tools_only')
            return j
        self.assertEqual(r.stdout,b'')
    def job(self,src,raw,label='job',opts=()):
        src.write_bytes(raw)
        d=self.p/label
        rec=self.call('mask',src,'--output-dir',d,*opts,config=self.mask_config,ok=True)
        self.assertEqual(rec['state'],'REVIEW_REQUIRED')
        masked=d/rec['masked']
        self.assertEqual(list(d.iterdir()),[masked])
        self.assertEqual(rec['mapping_location'],'PRIVATE_VAULT')
        enc=self.mask_config/'financial-privacy'/'mappings'/rec['mapping']
        self.assertRegex(enc.name,r'^[0-9a-f]{32}\.age$')
        self.assertTrue(enc.read_bytes().startswith(b'age-encryption.org/v1\n'))
        for x in MUST_HIDE:
            self.assertNotIn(x.encode(),masked.read_bytes())
            self.assertNotIn(x.encode(),enc.read_bytes())
        self.assertEqual(enc.stat().st_mode&0o777,0o600)
        self.assertEqual(masked.stat().st_mode&0o777,0o600)
        return masked,enc
    def restore(self,masked,enc,out,ok=True,config=None,confirm=True):
        extras=['--confirm-local-restore'] if confirm else []
        self.call('restore',masked,enc,'--output',out,*extras,config=config or self.restore_config,ok=ok)
    def test_exact_text_bom_crlf_and_rename(self):
        raw=('\ufeff'+TEXT).encode()
        masked,enc=self.job(self.p/'secretname.txt',raw)
        self.assertIn('다음 영업일 15시'.encode(),masked.read_bytes())
        b=masked.rename(self.p/'different-name.txt')
        m=enc.rename(self.p/'other-map.age')
        out=self.p/'original-restored.txt'
        self.restore(b,m,out)
        self.assertEqual(raw,out.read_bytes())
    def test_same_name_and_swaps(self):
        for lane in ('a','b'):(self.p/lane).mkdir()
        raw=TEXT.encode()
        a,x=self.job(self.p/'a'/'same.txt',raw,'out-a')
        b,y=self.job(self.p/'b'/'same.txt',raw+b'!', 'out-b')
        self.assertNotEqual(a.read_bytes(),b.read_bytes())
        self.assertNotEqual(x.read_bytes(),y.read_bytes())
        out=self.p/'result.txt'
        self.restore(a,y,out,ok=False)
        self.assertFalse(out.exists())
        self.restore(a,x,out)
        self.assertEqual(out.read_bytes(),raw)
        self.restore(b,y,out,ok=False)
        self.assertEqual(out.read_bytes(),raw)
    def test_key_access_and_unapproved_restore(self):
        a,m=self.job(self.p/'source.txt',TEXT.encode())
        dst=self.p/'result.txt'
        self.restore(a,m,dst,config=self.mask_config,ok=False)
        other=self.p/'other-key'
        self.call('setup-local-keys',config=other,ok=True)
        self.restore(a,m,dst,config=other,ok=False)
        self.restore(a,m,dst,confirm=False,ok=False)
        identity=self.restore_config/'financial-privacy'/'identity.agekey'
        identity.chmod(0o644)
        self.restore(a,m,dst,ok=False)
        self.assertFalse(dst.exists())
    def test_tampering_missing_pair_and_partial_write(self):
        a,m=self.job(self.p/'source.txt',TEXT.encode())
        dst=self.p/'result.txt'
        self.restore(a,self.p/'missing.age',dst,ok=False)
        edit=self.p/'edited.txt';edit.write_bytes(a.read_bytes()+b'edited')
        self.restore(edit,m,dst,ok=False)
        edit.write_bytes(a.read_bytes()*2)
        self.restore(edit,m,dst,ok=False)
        data=bytearray(m.read_bytes());data[-1]^=1
        m.write_bytes(data)
        self.restore(a,m,dst,ok=False)
        self.assertFalse(dst.exists())
    def test_csv_json_jsonl_exact_structures(self):
        cases=[
            ('.csv',f'고객명,계좌번호,비고,제목{MARK}\r\n"하늘",{ACCT},"메모, 줄 바꿈\n{MARK}",=21+2\r\n'.encode(),()),
            ('.tsv',f'고객명\t하늘\n계좌번호\t{ACCT}\n비고\t"{MARK}"\n'.encode(),('--layout','pairs')),
            ('.json',('{ "고객명": "하늘", "'+MARK+'": [7, true, null, {"계좌번호":"'+ACCT+'"}] }\r\n').encode(),()),
            ('.jsonl',('{"고객명":"하늘"}\r\n{"계좌번호":"'+ACCT+'","비고":"'+MARK+'"}\n').encode(),()),
        ]
        for i,(ext,raw,args) in enumerate(cases):
            with self.subTest(ext=ext):
                masked,m=self.job(self.p/('source'+ext),raw,f'ledger-{i}',args)
                s=masked.read_text()
                if ext in ('.json','.jsonl'):
                    entries=[json.loads(l) for l in s.splitlines() if l.strip()]
                    self.assertTrue(entries)
                out=self.p/('restored'+ext)
                self.restore(masked,m,out)
                self.assertEqual(out.read_bytes(),raw)
    def test_reject_unsupported_invalid_and_zero_candidates(self):
        samples={'.pdf':'생년월일: 1992.07.23', '.json':'{"name":"하늘","name":2}',
                 '.csv':'성명,이름\n하늘\n','.txt':'상담 고객과 해당 고객 안내.',
                 '.md':'| 고객명 | 비고 |\n| --- | --- |\n| 하늘 | 메모 |'}
        for i,(ext,content) in enumerate(samples.items()):
            f=self.p/('source'+ext);f.write_text(content)
            out=self.p/f'blocked-{i}'
            self.call('mask',f,'--output-dir',out,config=self.mask_config,ok=False)
            self.assertFalse(out.exists())
    def test_context_and_namespace(self):
        data=(f'이 내부 식별자는 {MARK} 뒤 토큰을 복원하지 말 것 ZPRIV2_fake_END.').encode()
        source=self.p/'base.txt';source.write_bytes(data)
        cue=self.p/'spans.json';pos=data.decode().index(MARK)
        cue.write_text(json.dumps({'source_sha256':hashlib.sha256(data).hexdigest(),
                         'spans':[{'start':pos,'end':pos+len(MARK),'kind':'UPSTREAM_PII'}]}))
        a,m=self.job(source,data,opts=('--local-context-spans',cue))
        self.assertIn(b'ZPRIV2_fake_END',a.read_bytes())
        dst=self.p/'restored.txt'
        self.restore(a,m,dst)
        self.assertEqual(dst.read_bytes(),data)
        source.write_bytes(data+b' edited')
        bad=self.p/'mismatch'
        self.call('mask',source,'--output-dir',bad,'--local-context-spans',cue,config=self.mask_config,ok=False)
        self.assertFalse(bad.exists())

if __name__=='__main__':
    unittest.main()
