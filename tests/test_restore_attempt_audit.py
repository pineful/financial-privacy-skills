"""The opt-in restore audit tracks attempts locally without recording inputs."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import reversible_file as rf


class RestoreAttemptAudit(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT/'scripts/privacy.py'), *map(str,args)],
                              capture_output=True, text=True, timeout=30)

    def assert_records(self, directory, operation, final):
        files = tuple(directory.glob('*.json'))
        self.assertEqual(len(files), 2)
        records = [json.loads(f.read_text(encoding='ascii')) for f in files]
        self.assertEqual({x['phase'] for x in records}, {'started',final})
        self.assertEqual({x['operation'] for x in records}, {operation})
        self.assertEqual(len({x['event'] for x in records}), 1)
        for f, record in zip(files, records):
            self.assertEqual(set(record), {'schema','event','utc','operation','phase'})
            self.assertRegex(record['event'], r'^[0-9a-f]{32}$')
            self.assertTrue(record['utc'].endswith('+00:00'))
            self.assertEqual(f.stem, record['event']+'-'+record['phase'])

    def test_cli_records_validation_failures_without_revealing_paths(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            output = root/'private-output.txt'
            m = root/'private-masked.txt'
            unprotected = root/'private-receipt.age'
            vault = root/'fixture-vault'
            setup = self.run_cli('setup-local-audit', vault)
            self.assertEqual(setup.returncode, 0, setup.stderr)
            receipt = vault/unprotected.name
            edited = root/'private-edited.txt'
            if sys.platform == 'win32':
                audit = root/'acl-hold'
                self.assertEqual(self.run_cli('setup-local-audit', audit).returncode, 0)
                p = self.run_cli('restore', m, unprotected, '--output', output,
                                 '--restore-audit-dir', audit, '--confirm-local-restore')
                self.assertEqual(p.returncode, 2)
                self.assertIn('E09', p.stderr)
                self.assertNotIn('private-', p.stderr)
                self.assertFalse(output.exists())
                self.assert_records(audit, 'restore', 'failed')
            for operation, args in (
                ('restore', [m, receipt]),
                ('restore-result', [edited, '--pair', m, receipt, '--approval-digest', '0'*64]),
            ):
                with self.subTest(operation=operation):
                    audit = root/operation
                    p = self.run_cli('setup-local-audit', audit)
                    self.assertEqual(p.returncode, 0, p.stderr)
                    common = [operation, *args, '--output', output, '--restore-audit-dir', audit]
                    p = self.run_cli(*common)
                    self.assertIn('E10', p.stderr)
                    self.assertEqual(list(audit.iterdir()), [])
                    p = self.run_cli(*common, '--confirm-local-restore')
                    self.assertEqual(p.returncode, 2)
                    self.assertIn('E02', p.stderr)
                    self.assertNotIn('private-', p.stderr)
                    self.assertFalse(output.exists())
                    self.assert_records(audit, operation, 'failed')

    def test_key_failure_before_final_write_and_stop_if_audit_cannot_start(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            audit = root/'audit'
            self.assertEqual(self.run_cli('setup-local-audit', audit).returncode, 0)
            output = root/'new-copy.txt'
            with patch.object(rf, 'read_regular', return_value=b'fixture') as read, \
                    patch.object(rf, 'decrypt_map_bytes',
                                 side_effect=rf.IdentityProtectionError('local failure')) as decrypt:
                with self.assertRaises(rf.AuditRecordError):
                    rf.restore(root/'source.txt',root/'pair.age',output,True,audit_dir=root/'absent')
                read.assert_not_called()
                decrypt.assert_not_called()
                with self.assertRaises(rf.IdentityProtectionError):
                    rf.restore(root/'source.txt',root/'pair.age',output,True,audit_dir=audit)
            self.assert_records(audit,'restore','failed')
            self.assertFalse(output.exists())

    def test_setup_cli_error_distinguishes_absolute_parent_existing_and_keys(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            cases = [
                ('relative', 'absolute local directory'),
                (root/'missing-parent'/'journal', 'parent directory'),
                (root, 'already exists'),
            ]
            for path, hint in cases:
                with self.subTest(hint=hint):
                    p = self.run_cli('setup-local-audit', path)
                    self.assertEqual(p.returncode, 2)
                    self.assertIn('E17', p.stderr)
                    self.assertIn(hint, p.stderr)
                    self.assertNotIn(str(root), p.stderr)
            cfg = root/'isolated'
            key_name = 'financial-privacy'
            env=os.environ.copy()
            env['LOCALAPPDATA' if os.name == 'nt' else 'XDG_CONFIG_HOME']=str(cfg)
            cfg.mkdir()
            p = subprocess.run([sys.executable,str(ROOT/'scripts/privacy.py'),'setup-local-audit',
                               str(cfg/key_name)],env=env,capture_output=True,text=True,timeout=30)
            self.assertEqual(p.returncode, 2)
            self.assertIn('E17', p.stderr)
            self.assertIn('separate from the key directory', p.stderr)


if __name__ == '__main__':
    unittest.main()
