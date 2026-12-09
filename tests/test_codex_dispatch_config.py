"""Check checked-in wiring, not model behavior or availability of the spawn tool."""
from pathlib import Path
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / ".agents" / "skills"
AGENTS = ROOT / ".codex" / "agents"


class DispatchConfig(unittest.TestCase):
    def test_entry_and_worker_have_distinct_files_and_exact_roles(self):
        roles = {"mask": "mask-financial-pii", "restore": "restore-financial-pii"}
        for kind, skill in roles.items():
            with self.subTest(kind=kind):
                entry = (SKILLS / skill / "SKILL.md").read_text(encoding="utf-8")
                target = f"financial_privacy_{kind}"
                other = next(f"financial_privacy_{k}" for k in roles if k != kind)
                self.assertIn(f"name: {skill}\n", entry)
                self.assertIn(f"`{target}`", entry)
                self.assertNotIn(other, entry)
                self.assertNotIn("scripts/reversible_file.py", entry)
                agent = tomllib.loads((AGENTS / f"{target}.toml").read_text(encoding="utf-8"))
                self.assertEqual(agent["name"], target)
                proc = f".agents/skills/{skill}/WORKER.md"
                self.assertIn(proc, agent["developer_instructions"])
                self.assertNotIn("SKILL.md", agent["developer_instructions"])
                self.assertTrue((ROOT / proc).is_file())
                self.assertIn("Never invoke an entry skill", agent["developer_instructions"])
