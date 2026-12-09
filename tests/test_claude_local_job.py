"""Synthetic launcher, real single-use staging, and cloud workspace tests (no account)."""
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
LAUNCHER=SCRIPTS/'claude_local_job.py'
WIN=sys.platform=='win32'


class ClaudeLauncher(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home=Path(d.name).resolve()
        self.env={**os.environ,"HOME":str(self.home),("LOCALAPPDATA" if WIN else "XDG_CONFIG_HOME"):str(self.home)}
        self.env.pop("CLAUDE_CODE_REMOTE",None)

    def py(self,script,*args,data=None,env=None):
        return subprocess.run([sys.executable,str(script),*map(str,args)],cwd=ROOT,input=data,
                              env=self.env if env is None else env,text=True,capture_output=True,timeout=40)

    def use(self,*args,**kwargs):
        return self.py(LAUNCHER,*args,**kwargs)

    def call_hook(self,role,command,**other):
        return self.use('gate',role,data=json.dumps({
            'hook_event_name':'PreToolUse','tool_name':'Bash','cwd':str(ROOT),
            'tool_input':{'command':command,**other}}))

    def dispatch(self,role,scope,job):
        command=f'python scripts/claude_local_job.py run {role} {scope} {job}'
        before=self.call_hook(role,command)
        self.assertEqual(before.returncode,0,before.stderr)
        self.assertEqual(before.stdout,'')
        return self.use('run',role,scope,job)

    def need_age(self):
        if not all(shutil.which(x) for x in ('age','age-keygen')):
            if os.getenv('PRIVACY_NATIVE_REQUIRE_AGE')=='1':
                self.fail('age 1.4 required')
            self.skipTest('requires age 1.4')

    def test_project_dispatch_config_keeps_roles_and_transport_separate(self):
        for role in ('mask','restore'):
            agent=(ROOT/'.claude'/'agents'/f'financial-privacy-{role}.md').read_text(encoding='utf8')
            skill=(ROOT/'.claude'/'skills'/f'{role}-financial-pii'/'SKILL.md').read_text(encoding='utf8')
            front=agent.split('---',2)[1]
            self.assertIn('tools: Bash',front)
            self.assertIn('PreToolUse:',front)
            self.assertIn(r'${CLAUDE_PROJECT_DIR:-.}/scripts/',front)
            self.assertIn(f'claude_local_job.py" gate {role}',front)
            self.assertNotIn('mcp__',agent+skill)
            self.assertIn('context: fork',skill)
            self.assertIn(f'agent: financial-privacy-{role}',skill)
            self.assertIn(f'claude_local_job.py run {role} local JOB_ID',agent)

    def test_hook_denies_everything_outside_exact_operation(self):
        good='python scripts/claude_local_job.py run mask local '+'a'*32
        for command,fields in [(good+' extra',{}),(good,{'run_in_background':True}),
                    (good,{'dangerouslyDisableSandbox':True}),
                    (good.replace(' mask ',' restore '),{}),
                    ('python scripts/claude_local_job.py cloud-setup --accept-cloud-storage',{}),
                    (good.replace('a'*32,'INVALID_PRIVATE_FIXTURE'),{})]:
            with self.subTest(command=command):
                r=self.call_hook('mask',command,**fields)
                self.assertEqual(r.returncode,2)
                self.assertNotIn('INVALID_PRIVATE_FIXTURE',r.stdout+r.stderr)
        r=self.use('run','mask','local','INVALID_PRIVATE_FIXTURE')
        self.assertEqual(json.loads(r.stdout),{'state':'BLOCKED'})
        self.assertNotIn('INVALID_PRIVATE_FIXTURE',r.stdout+r.stderr)

    def test_pc_task_needs_hook_and_keeps_exact_operation(self):
        self.need_age()
        a=self.py(SCRIPTS/'reversible_file.py','setup-local-keys')
        self.assertEqual(a.returncode,0,a.stderr)
        src=self.home/'source.txt'
        src.write_text('계좌번호: MOCK-LOCAL-5522\n',encoding='utf8')
        stage=self.py(SCRIPTS/'local_job_broker.py','stage-mask',src)
        self.assertEqual(stage.returncode,0,stage.stderr)
        job=json.loads(stage.stdout)['job_id']
        private=self.home/'financial-privacy'/'jobs'/job
        self.assertEqual(self.use('run','mask','local',job).returncode,2)
        self.assertFalse((private/'claimed').exists())
        # A Claude-hosted shell cannot silently reuse a PC-local job.
        r=self.use('run','mask','local',job,env={**self.env,'CLAUDE_CODE_REMOTE':'true'})
        self.assertEqual(r.returncode,2)
        self.assertFalse((private/'claimed').exists())
        self.assertEqual(self.dispatch('restore','local',job).returncode,2)
        self.assertFalse((private/'claimed').exists())
        r=self.dispatch('mask','local',job)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(json.loads(r.stdout),{'state':'REVIEW_REQUIRED','job_id':job})
        self.assertNotIn('MOCK-LOCAL-5522',(private/'result'/'masked.txt').read_text(encoding='utf8'))
        self.assertEqual(self.dispatch('mask','local',job).returncode,2)

    @unittest.skipIf(WIN,'the simulated hosted VM uses POSIX owner permissions')
    def test_cloud_requires_consent_keeps_separate_keys_and_roundtrips_without_pii_in_receipts(self):
        self.need_age()
        flag='--accept-cloud-storage'
        base=self.home/'.financial-privacy-claude-cloud'
        r=self.use('cloud-setup')
        self.assertEqual(r.returncode,2)
        self.assertIn('WARNING',r.stderr)
        self.assertFalse(base.exists())
        self.assertEqual(self.use('cloud-setup',flag).returncode,0)
        self.assertFalse((self.home/'financial-privacy').exists())
        outside=self.home/'outside.txt'
        raw='계좌번호: MOCK-CLOUD-5019\n'
        outside.write_text(raw,encoding='utf8')
        self.assertEqual(self.use('cloud-stage-mask',outside,flag).returncode,2)
        inside=base/'inputs'/'inside.txt'
        inside.symlink_to(outside)
        self.assertEqual(self.use('cloud-stage-mask',inside,flag).returncode,2)
        inside.unlink()
        inside.write_text(raw,encoding='utf8')
        self.assertEqual(self.use('cloud-stage-mask',inside).returncode,2)
        r=self.use('cloud-stage-mask',inside,flag)
        self.assertEqual(r.returncode,0,r.stderr)
        job=json.loads(r.stdout)['job_id']
        jobs=base/'financial-privacy'/'jobs'
        self.assertEqual(self.call_hook('mask','python scripts/claude_local_job.py run mask local '+job).returncode,2)
        self.assertEqual(self.use('cloud-hook-probe','arm',flag).returncode,0)
        no_hook=self.use('run','mask','cloud',job)
        self.assertEqual(no_hook.returncode,2)
        self.assertEqual(json.loads(no_hook.stdout)['reason'],'dispatch-ticket')
        self.assertFalse((jobs/job/'claimed').exists())
        r=self.dispatch('mask','cloud',job)
        self.assertEqual(r.returncode,0)
        self.assertEqual(json.loads(r.stdout)['storage'],'CLOUD_VM')
        trace=self.use('cloud-hook-probe','status',flag)
        self.assertEqual(json.loads(trace.stdout)['phases'],[
            'entered','payload-decoded','command-allowed','workspace-opened',
            'approval-checked','ticket-issued'])
        self.assertNotIn(job,trace.stdout)
        self.assertNotIn(str(base),trace.stdout)

        self.assertNotIn('MOCK-CLOUD',r.stdout+r.stderr)
        self.assertNotIn(str(base),r.stdout+r.stderr)
        pair=['--pair',jobs/job/'result'/'masked.txt',jobs/job/'result'/'mapping.age']
        result=base/'inputs'/'result.txt'
        result.write_bytes(pair[1].read_bytes())
        view=self.use('cloud-plan-result',result,*pair,flag)
        self.assertEqual(view.returncode,0,view.stderr)
        d=json.loads(view.stdout)['approval_digest']
        args=['cloud-stage-restore',result,*pair,flag,'--approval-digest',d]
        self.assertEqual(self.use(*args).returncode,2)
        r=self.use(*args,'--confirm-cloud-restore')
        self.assertEqual(r.returncode,0,r.stderr)
        rid=json.loads(r.stdout)['job_id']
        r=self.dispatch('restore','cloud',rid)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(json.loads(r.stdout)['state'],'RESTORED_IN_CLOUD_WORKSPACE')
        self.assertEqual((jobs/rid/'restored.txt').read_text(encoding='utf8'),raw)
        self.assertNotIn('MOCK-CLOUD',r.stdout+r.stderr)
        self.assertNotIn(str(base),r.stdout+r.stderr)

    @unittest.skipIf(WIN,'the simulated hosted VM uses POSIX owner permissions')
    def test_cloud_approval_cannot_be_inherited_copied_or_reused_after_request_edit(self):
        self.need_age()
        flag='--accept-cloud-storage'
        self.assertEqual(self.use('cloud-setup',flag).returncode,0)
        base=self.home/'.financial-privacy-claude-cloud'
        src=base/'inputs'/'a.txt'
        src.write_text('계좌번호: MOCK-APPROVAL-02\n',encoding='utf8')
        # An otherwise valid job from the bare broker has no Cloud approval.
        legacy=self.py(SCRIPTS/'local_job_broker.py','stage-mask',src,
                       env={**self.env,'XDG_CONFIG_HOME':str(base)})
        unapproved=json.loads(legacy.stdout)['job_id']
        staged=self.use('cloud-stage-mask',src,flag)
        approved=json.loads(staged.stdout)['job_id']
        root=base/'financial-privacy'/'jobs'
        def gate(role,job):
            return self.call_hook(role,f'python scripts/claude_local_job.py run {role} cloud {job}')
        self.assertEqual(gate('mask',unapproved).returncode,2)
        self.assertEqual(gate('restore',approved).returncode,2)
        marker='claude-cloud-approval.json'
        shutil.copy2(root/approved/marker,root/unapproved/marker)
        self.assertEqual(gate('mask',unapproved).returncode,2)
        self.assertEqual(gate('mask',approved).returncode,0)
        request=root/approved/'request.json'
        request.write_bytes(request.read_bytes()+b' ')
        self.assertEqual(self.use('run','mask','cloud',approved).returncode,2)
        self.assertEqual(gate('mask',approved).returncode,2)
        for job in (approved,unapproved):
            self.assertFalse((root/job/'claimed').exists())
            self.assertFalse((root/job/'result').exists())

    @unittest.skipIf(WIN,'the diagnostic targets a disposable POSIX Cloud VM')
    def test_opt_in_hook_trace_distinguishes_no_callback_from_rejected_callback(self):
        flag='--accept-cloud-storage'
        base=self.home/'.financial-privacy-claude-cloud'
        base.mkdir(mode=0o700)
        command='python scripts/claude_local_job.py run mask cloud '+'a'*32
        def probe(action):
            return self.use('cloud-hook-probe',action,flag)
        self.assertEqual(self.call_hook('mask',command).returncode,2)
        self.assertFalse((base/'hook-probe').exists())
        self.assertEqual(self.use('cloud-hook-probe','arm').returncode,2)
        self.assertEqual(probe('arm').returncode,0)
        self.assertEqual(json.loads(probe('status').stdout)['phases'],[])
        invalid=self.call_hook('mask','echo NEVER_LOG_THIS')
        self.assertEqual(invalid.returncode,2)
        self.assertEqual(json.loads(probe('status').stdout)['phases'],
                         ['entered','payload-decoded'])
        self.assertEqual(self.call_hook('mask',command).returncode,2)
        out=probe('status').stdout
        self.assertEqual(json.loads(out)['phases'],['entered','payload-decoded','command-allowed'])
        self.assertNotIn('NEVER_LOG_THIS',out)
        self.assertNotIn('a'*32,out)
        self.assertEqual(probe('arm').returncode,0)
        self.assertEqual(json.loads(probe('status').stdout)['phases'],[])
        (base/'hook-probe'/'armed-until').write_text('0',encoding='ascii')
        self.assertEqual(probe('status').returncode,2)

    def test_four_process_slots_not_per_broker(self):
        self.need_age()
        setup=self.py(SCRIPTS/'reversible_file.py','setup-local-keys')
        self.assertEqual(setup.returncode,0)
        src=self.home/'queued.txt'
        src.write_text('계좌번호: MOCK-QUEUED-777\n',encoding='utf8')
        stage=self.py(SCRIPTS/'local_job_broker.py','stage-mask',src)
        job=json.loads(stage.stdout)['job_id']
        code='''from contextlib import ExitStack
from local_job_broker import job_root,execution_slot
from pathlib import Path
import time,sys
with ExitStack() as s:
 for _ in range(4): assert s.enter_context(execution_slot(job_root()))
 Path(sys.argv[1]).touch()
 until=time.monotonic()+15
 while not Path(sys.argv[2]).exists() and time.monotonic()<until: time.sleep(.03)
'''
        ready=self.home/'ready'; release=self.home/'release'
        p=subprocess.Popen([sys.executable,'-c',code,str(ready),str(release)],env={
            **self.env,'PYTHONPATH':str(SCRIPTS)},cwd=ROOT,stdout=subprocess.DEVNULL)
        try:
            import time
            stop=time.monotonic()+10
            while not ready.exists() and time.monotonic()<stop and p.poll() is None:
                time.sleep(.03)
            self.assertTrue(ready.exists())
            r=self.dispatch('mask','local',job)
            self.assertEqual(r.returncode,3)
            self.assertEqual(json.loads(r.stdout)['state'],'BUSY')
            self.assertFalse((self.home/'financial-privacy'/'jobs'/job/'claimed').exists())
            release.touch()
            self.assertEqual(p.wait(timeout=5),0)
            self.assertEqual(self.dispatch('mask','local',job).returncode,0)
        finally:
            if p.poll() is None:
                p.kill()
            p.wait()
