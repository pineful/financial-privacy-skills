import contextlib
import io
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import reversible_file as tool


@unittest.skipUnless(sys.platform.startswith('linux'),'Linux local socket controls')
class NoEgressGate(unittest.TestCase):
    def cli(self,*args,**run_args):
        return subprocess.run([sys.executable,str(ROOT/'scripts/reversible_file.py'),*args],
                              capture_output=True,timeout=20,**run_args)
    def test_guard_failure_precedes_dispatch_or_read(self):
        # Mock network enforcement failure and prohibit even a read attempt.
        cases=(
           ('mask',['SYNTHETIC_FILENAME','--output-dir','new-dir']),
           ('restore',['a.txt','b.age','--output','c.txt','--confirm-local-restore']),
           ('setup-local-keys',[]),
        )
        for name,args in cases:
            with self.subTest(name=name),patch.object(sys,'argv',['tool','--strict-linux-isolation',name,*args]), \
                    patch.object(tool.os,'umask'),patch.object(tool,'require_no_egress',side_effect=RuntimeError), \
                    patch.object(tool,'read_regular') as read,patch.object(tool,'mask') as m, \
                    patch.object(tool,'restore') as r,patch.object(tool,'setup') as s, \
                    contextlib.redirect_stdout(io.StringIO()) as out,contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(tool.main(),2)
                for forbidden in (read,m,r,s):forbidden.assert_not_called()
                self.assertEqual(out.getvalue(),'')
                self.assertIn('BLOCKED_REVIEW_REQUIRED',err.getvalue())
    def test_live_inherited_socket_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'must-not-start'
            with socket.socket() as inherited:
                p=self.cli('--strict-linux-isolation','mask','SYNTHETIC_NOT_A_FILE.txt','--output-dir',str(out),pass_fds=(inherited.fileno(),))
        self.assertEqual(p.returncode,2)
        self.assertNotIn(b'SYNTHETIC_NOT_A_FILE',p.stdout+p.stderr)
        self.assertFalse(out.exists())
        # Prove the outcome is the inherited-fd guard, not just the missing input.
        probe=("import sys; sys.path.insert(0,sys.argv[1]); "
               "from local_no_egress import require_no_egress; require_no_egress()")
        with socket.socket() as inherited:
            t=subprocess.run([sys.executable,'-c',probe,str(ROOT/'scripts')],
                             pass_fds=(inherited.fileno(),),capture_output=True,timeout=15)
        self.assertNotEqual(t.returncode,0)
        self.assertIn(b'inherited socket not allowed',t.stderr)
    def test_new_transports_blocked_without_inherited_socket(self):
        p=subprocess.run([sys.executable,'-c',
             "import sys;sys.path.insert(0,sys.argv[1]);from local_no_egress import require_no_egress; print(require_no_egress())",
             str(ROOT/'scripts')],capture_output=True,timeout=15)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(p.stdout,b'linux_no_new_sockets\n')
    def test_invalid_arguments_never_echo_pasted_source(self):
        mark='SYNTHETIC_RAW_PASTED_IN_ERROR_QZ'
        q=self.cli('mask','source.txt','--output-dir','out',mark)
        self.assertEqual(q.returncode,2)
        self.assertNotIn(mark.encode(),q.stdout+q.stderr)
        self.assertIn(b'BLOCKED_REVIEW_REQUIRED',q.stderr)

if __name__=='__main__':
    unittest.main()
