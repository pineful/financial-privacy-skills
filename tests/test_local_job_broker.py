"""Exercise the real stdio gate with disposable local masking jobs only."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
SCRIPTS=ROOT/'scripts'
WIN=sys.platform=='win32'


class LocalJobBroker(unittest.TestCase):
    def setUp(self):
        if not all(shutil.which(p) for p in ('age','age-keygen')):
            if os.getenv('PRIVACY_NATIVE_REQUIRE_AGE')=='1':
                self.fail('age required')
            self.skipTest('needs age 1.4.0')
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.p=Path(directory.name).resolve()
        self.env={**os.environ,('LOCALAPPDATA' if WIN else 'XDG_CONFIG_HOME'):str(self.p)}
        self.priv=self.p/'financial-privacy'/'jobs'
        r=subprocess.run([sys.executable,str(SCRIPTS/'reversible_file.py'),'setup-local-keys'],
                         capture_output=True, env=self.env, timeout=20)
        self.assertEqual(r.returncode,0)

    def call(self,*args,stdin=None):
        return subprocess.run([sys.executable,str(SCRIPTS/'local_job_broker.py'),*args],
                              input=stdin,capture_output=True,text=True,env=self.env,timeout=30)

    def rpc(self, calls):
        request=[{'jsonrpc':'2.0','id':i,'method':m,'params':p}
                 for i,(m,p) in enumerate(calls,1)]
        r=self.call('serve',stdin=''.join(json.dumps(d)+'\n' for d in request))
        self.assertEqual(r.returncode,0)
        self.assertNotIn(str(self.p),r.stdout+r.stderr)
        if self.env.get('PRIVACY_CI_SYNTHETIC_TRACE')=='1':
            for line in r.stderr.splitlines():
                if line.startswith('privacy-ci-trace: '):
                    obj=json.loads(line.removeprefix('privacy-ci-trace: '))
                    self.assertEqual(set(obj),{'phase','category','errno','winerror'})
                    self.assertRegex(obj['phase'],r'^[a-z-]+$')
                    self.assertRegex(obj['category'],r'^[A-Za-z]+$')
                    self.assertTrue(all(x is None or type(x) is int and 0<=x<=65535
                                        for x in (obj['errno'],obj['winerror'])))
                    print('privacy-ci-trace:', self.id().rsplit('.',1)[-1], json.dumps(obj))
        self.assertNotIn('SYNTHETIC-PRIVATE',r.stdout+r.stderr)
        return {x['id']:x['result'] for x in map(json.loads,r.stdout.splitlines())}

    @staticmethod
    def mask(id):
        return 'tools/call',{'name':'mask_job','arguments':{'job_id':id}}

    @staticmethod
    def state(response):
        return json.loads(response['content'][0]['text'])['state']

    def stage(self,index):
        source=self.p/f'private-source-{index}.txt'
        source.write_text(f'계좌번호: SYNTHETIC-PRIVATE-{index}\n',encoding='utf-8')
        r=self.call('stage-mask',str(source))
        self.assertEqual(r.returncode,0)
        obj=json.loads(r.stdout)
        self.assertEqual(set(obj),{'state','job_id'})
        return obj['job_id']

    def test_batches_dispatch_separate_jobs_with_safe_receipts(self):
        a,b=(self.stage(i) for i in (0,1))
        self.assertNotEqual(a,b)
        responses=self.rpc([('initialize',{'protocolVersion':'2025-11-25'}),('tools/list',{}),
                            self.mask(a),self.mask(b)])
        self.assertEqual(responses[1]['capabilities'],{'tools':{}})
        self.assertEqual({tool['name'] for tool in responses[2]['tools']},{'mask_job','restore_job'})
        self.assertEqual(self.state(responses[3]),'REVIEW_REQUIRED')
        self.assertEqual(self.state(responses[4]),'REVIEW_REQUIRED')
        for job in (a,b):
            self.assertTrue((self.priv/job/'result'/'mapping.age').is_file())
            self.assertNotIn('SYNTHETIC-PRIVATE',(self.priv/job/'result'/'masked.txt').read_text())
        self.assertEqual(self.state(self.rpc([self.mask(a)])[1]),'BLOCKED')

    @unittest.skipUnless(WIN,'regression for initial Windows ACL publication')
    def test_windows_two_requests_share_first_use_private_slots(self):
        jobs=[self.stage(i) for i in range(4)]
        self.assertFalse((self.priv/'.execution-slots').exists())
        responses=self.rpc([self.mask(job) for job in jobs])
        self.assertEqual([self.state(v) for v in responses.values()],['REVIEW_REQUIRED']*4)
        slots=self.priv/'.execution-slots'
        self.assertEqual({p.name for p in slots.iterdir()},{f'{i}.lock' for i in range(4)})
        self.assertFalse(list(self.priv.glob('.slot-init-*')))

    def test_bound_restore_roundtrip_returns_only_safe_status(self):
        job=self.stage(0)
        self.assertEqual(self.state(self.rpc([self.mask(job)])[1]),'REVIEW_REQUIRED')
        a=self.priv/job/'result'
        result=self.p/'downloaded-result.txt'
        result.write_text('검토된 결과\n'+(a/'masked.txt').read_text(encoding='utf-8'),encoding='utf-8')
        pair=['--pair',str(a/'masked.txt'),str(a/'mapping.age')]
        r=subprocess.run([sys.executable,str(SCRIPTS/'reversible_file.py'),'plan-result',str(result),*pair],
                         env=self.env,capture_output=True,timeout=25)
        self.assertEqual(r.returncode,0)
        digest=json.loads(r.stdout)['approval_digest']
        flags=['stage-restore-result',str(result),*pair,'--approval-digest',digest]
        self.assertNotEqual(self.call(*flags).returncode,0)
        staged=self.call(*flags,'--confirm-local-restore')
        self.assertEqual(staged.returncode,0)
        rid=json.loads(staged.stdout)['job_id']
        call=('tools/call',{'name':'restore_job','arguments':{'job_id':rid}})
        self.assertEqual(self.state(self.rpc([call])[1]),'RESTORED_LOCAL')
        self.assertEqual((self.priv/rid/'restored.txt').read_text(encoding='utf-8'),
                         '검토된 결과\n계좌번호: SYNTHETIC-PRIVATE-0\n')
        self.assertEqual(self.state(self.rpc([call])[1]),'BLOCKED')

    def test_address_policy_is_staged_locally_and_roundtrips(self):
        src=self.p/'local-note.txt'
        src.write_text('배송지: 가상시 모형구 예시동 모형로 12 101동 202호\n'
                       '계좌번호: SYNTHETIC-PRIVATE-ADDR\n',encoding='utf-8')
        jobs=[]
        for mode in ('dong','mask'):
            staged=self.call('stage-mask',str(src),'--address-policy',mode)
            self.assertEqual(staged.returncode,0,staged.stderr)
            jobs.append(json.loads(staged.stdout)['job_id'])
        r=self.rpc([self.mask(job) for job in jobs])
        self.assertEqual(self.state(r[1]),'LOCAL_ONLY')
        self.assertEqual(self.state(r[2]),'REVIEW_REQUIRED')
        local=self.priv/jobs[0]/'result'
        partial=(local/'masked.txt').read_text(encoding='utf-8')
        self.assertIn('가상시 모형구 예시동',partial)
        self.assertNotIn('모형로 12',partial)
        self.assertNotIn('202호',partial)
        self.assertNotIn('예시동',(self.priv/jobs[1]/'result'/'masked.txt').read_text(encoding='utf-8'))
        output=self.p/'copy.txt'
        q=subprocess.run([sys.executable,str(SCRIPTS/'reversible_file.py'),'restore',
                          str(local/'masked.txt'),str(local/'mapping.age'),'--output',str(output),
                          '--confirm-local-restore'],capture_output=True,env=self.env,timeout=20)
        self.assertEqual(q.returncode,0,q.stderr)
        self.assertEqual(output.read_bytes(),src.read_bytes())

    def test_changed_source_after_staging_is_blocked_without_output(self):
        job=self.stage(0)
        src=self.p/'private-source-0.txt'
        raw=src.read_bytes()
        src.write_bytes(raw.replace(b'-0',b'-1'))
        response=self.rpc([self.mask(job)])[1]
        self.assertEqual(self.state(response),'BLOCKED')
        self.assertTrue(response['isError'])
        self.assertFalse((self.priv/job/'result').exists())
        src.write_bytes(raw)
        self.assertEqual(self.state(self.rpc([self.mask(job)])[1]),'BLOCKED')
        self.assertFalse((self.priv/job/'result').exists())

    def test_damaged_source_blocks_without_producing_artifacts(self):
        src=self.p/'damaged.txt'
        src.write_bytes(b'\xffSYNTHETIC-PRIVATE')
        staged=self.call('stage-mask',str(src))
        self.assertEqual(staged.returncode,0,staged.stderr)
        job=json.loads(staged.stdout)['job_id']
        result=self.rpc([self.mask(job)])[1]
        self.assertEqual(self.state(result),'BLOCKED')
        self.assertTrue(result['isError'])
        self.assertFalse((self.priv/job/'result').exists())

    def test_api_cannot_supply_paths_or_change_job_operation(self):
        job=self.stage(0)
        r=self.rpc([('tools/call',{'name':'mask_job','arguments':{'job_id':job,'source':'ignored'}}),
                    ('tools/call',{'name':'restore_job','arguments':{'job_id':job}}),
                    self.mask('../outside')])
        self.assertEqual([self.state(x) for x in r.values()],['BLOCKED']*3)
        self.assertFalse((self.priv/job/'claimed').exists())
