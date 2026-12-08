"""Launcher protocol tests; the synthetic transport is not a real Windows host."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import privacy_windows as host

DIST='Ubuntu-24.04'
REPO='/home/analyst/financial-privacy-skills'
PREFIX=['--distro',DIST,'--wsl-repo',REPO]
def args(*v):
    return host.parser().parse_args([*PREFIX,*v])

class WindowsProtocol(unittest.TestCase):
    def test_absolute_windows_path_passed_without_shell(self):
        commands=[]
        source=r'C:\Users\Analyst\합성 메모 & 샘플.txt'
        def fake(cmd,**kwargs):
            commands.append(cmd)
            self.assertIs(kwargs.get('shell'),False)
            if cmd[4]=='/usr/bin/wslpath':
                self.assertEqual(cmd[-1],source)
                return subprocess.CompletedProcess(cmd,0,'/mnt/c/Users/Analyst/합성 메모 & 샘플.txt\n','')
            j={'state':'REVIEW_REQUIRED','environment':'local_wsl2','network_guard':'linux_no_new_sockets',
               'mapping':'mapping.age','masked':'masked.txt','masked_spans':2,'debug':'should-not-cross'}
            return subprocess.CompletedProcess(cmd,0,json.dumps(j),'backend stderr not returned')
        with patch.object(host.sys,'platform','test_windows_protocol'):
            got=host.run_request(args('mask',source,'--job','case-01'),wsl='verified-wsl.exe',process=fake)
        self.assertEqual(len(commands),2)
        self.assertEqual(commands[1][1:8],['--distribution',DIST,'--exec','/usr/bin/python3','-E',REPO+'/scripts/privacy_wsl_worker.py','mask'])
        self.assertEqual(commands[1][8],'/mnt/c/Users/Analyst/합성 메모 & 샘플.txt')
        self.assertNotIn('debug',got)
        self.assertNotIn('job',got)
    def test_wsl_unc_and_distro_mismatch(self):
        self.assertEqual(host.host_path(r'\\wsl.localhost\Ubuntu-24.04\home\analyst\a.age',DIST,None),'/home/analyst/a.age')
        for p in [r'\\wsl.localhost\Other\home\analyst\a.age',r'\\server\share\a.age',r'C:relative.txt',
                  r'/home/analyst/../secrets',r'C:\bad"name.txt']:
            with self.subTest(p=p),self.assertRaises(host.Blocked):
                host.host_path(p,DIST,None)
    def test_mount_mismatch_and_wrong_linux_worker(self):
        def fake(c,**_):
            return subprocess.CompletedProcess(c,0,'/mnt/incorrect/nonlocal.txt','')
        with patch.object(host.sys,'platform','test_windows_protocol'),self.assertRaisesRegex(host.Blocked,'UNVERIFIED_WINDOWS_MOUNT'):
            host.run_request(args('mask',r'C:\work\x.txt','--job','x'),wsl='test',process=fake)
        def false_worker(c,**_):
            return subprocess.CompletedProcess(c,0,'{"state":"WSL2_LOCAL_READY","environment":"cloud","network_guard":"linux_no_new_sockets"}','')
        with self.assertRaisesRegex(host.Blocked,'UNVERIFIED_WORKER_RESPONSE'):
            host.run_request(args('check'),wsl='test',process=false_worker)
    def test_restore_requires_affirmation_before_call(self):
        def no(*_,**__):raise AssertionError('backend invoked')
        with self.assertRaisesRegex(host.Blocked,'CONFIRMATION'):
            host.run_request(args('restore','/home/a/masked.txt','/home/a/mapping.age','--output-name','restored.txt'),wsl='test',process=no)
    def test_untrusted_error_is_not_exposed(self):
        def bad(c,**_):
            return subprocess.CompletedProcess(c,2,'{"reason":"private source path should not be output"}','do not log')
        with self.assertRaisesRegex(host.Blocked,'WSL_WORKER_BLOCKED'):
            host.run_request(args('check'),wsl='test',process=bad)

@unittest.skipUnless(sys.platform.startswith('linux'),'Linux worker policy tests')
class LinuxSide(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.p=Path(self.t.name)
    def test_actual_linux_host_rejects_when_not_wsl2(self):
        if 'microsoft-standard-wsl2' in Path('/proc/sys/kernel/osrelease').read_text().lower():
            self.skipTest('on real WSL2')
        r=subprocess.run([sys.executable,str(ROOT/'scripts/privacy_wsl_worker.py'),'check'],capture_output=True,text=True)
        self.assertEqual(r.returncode,2)
        self.assertEqual(json.loads(r.stdout)['reason'],'WSL2_REQUIRED')
    def test_no_symlink_or_nonprivate_work_area(self):
        import privacy_wsl_worker as worker
        with patch.object(worker,'filesystem',return_value='ext4'):
            foreign=self.p/'foreign';foreign.mkdir();foreign.chmod(0o755)
            (self.p/'link').symlink_to(foreign,target_is_directory=True)
            for part in ('foreign','link'):
                with self.subTest(part=part), self.assertRaises(worker.Blocked):
                    worker.secure_dir(self.p,[part])
            target=worker.secure_dir(self.p,['real'])
            inside=target/'pair.age';inside.touch()
            self.assertEqual(worker.allowed_file(str(inside),target),inside)
            outside=self.p/'outside.age';outside.touch()
            with self.assertRaises(worker.Blocked):
                worker.allowed_file(str(outside),target)
    def test_real_encrypted_roundtrip_through_worker_logic(self):
        age=shutil.which('age');keygen=shutil.which('age-keygen')
        if not (age and keygen):self.skipTest('requires real age')
        home=self.p/'home';bin_dir=home/'.local'/'bin'
        bin_dir.mkdir(parents=True,mode=0o700)
        for source in (age,keygen):
            target=bin_dir/Path(source).name
            os.symlink(source,target)
        src=self.p/'synth.txt'
        raw='성명: 합성고객 QZWSLCONTROL\r\n업무: 접수 완료\r\n'.encode()
        src.write_bytes(raw)
        # Only WSL-specific kernel/mount identities are simulated. The subprocess,
        # authorizations, permissions, file IO, seccomp guard and age are real.
        script=(
          "import sys; from pathlib import Path; from unittest.mock import patch\n"
          "sys.path.insert(0,sys.argv.pop(1)); home=Path(sys.argv.pop(1)); import privacy_wsl_worker as w\n"
          "with patch.object(w,'ensure_wsl2'), patch.object(w,'home_path',return_value=home), patch.object(w,'filesystem',return_value='ext4'):\n"
          " sys.exit(w.main())\n")
        def call(*v,ok=True):
            result=subprocess.run([sys.executable,'-c',script,str(ROOT/'scripts'),str(home),*map(str,v)],
                                   capture_output=True,timeout=30)
            self.assertEqual(result.returncode,0 if ok else 2)
            self.assertNotIn(b'QZWSLCONTROL',result.stdout+result.stderr)
            return json.loads(result.stdout)
        self.assertEqual(call('check')['state'],'WSL2_LOCAL_READY')
        self.assertEqual(call('self-test')['state'],'WSL2_SYNTHETIC_ROUNDTRIP_OK')
        self.assertFalse((home/'.config'/'financial-privacy'/'identity.agekey').exists())
        self.assertEqual(call('setup-local-keys')['state'],'LOCAL_KEYS_READY')
        self.assertEqual(call('mask',src,'--job','trial')['state'],'REVIEW_REQUIRED')
        work=home/'.local'/'share'/'financial-privacy'/'work'
        a=work/'trial'/'masked.txt';b=work/'trial'/'mapping.age'
        self.assertNotIn(b'QZWSLCONTROL',a.read_bytes())
        self.assertNotIn(b'QZWSLCONTROL',b.read_bytes())
        wrong=self.p/'not-approved.age';wrong.write_bytes(b.read_bytes())
        self.assertEqual(call('restore',a,wrong,'--output-name','blocked.txt','--confirm-local-restore',ok=False)['reason'],
                         'PRIVATE_STORAGE_REQUIRED')
        self.assertEqual(call('restore',a,b,'--output-name','합성 복원.txt','--confirm-local-restore')['state'],'RESTORED_LOCAL')
        self.assertEqual((work/'합성 복원.txt').read_bytes(),raw)

if __name__=='__main__':
    unittest.main()
