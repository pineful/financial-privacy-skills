"""Static checks for project adapters; not live CLI execution tests."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


def metadata(path):
    text = path.read_text(encoding="utf-8")
    front = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not front:
        raise AssertionError(f"missing frontmatter: {path.name}")
    return front.group(1), text[front.end():]


class TestLocalVendorAdapters(unittest.TestCase):
    def test_mapping_and_minimal_local_tool_list(self):
        for vendor in ("claude", "gemini"):
            for operation in ("mask", "restore"):
                with self.subTest(vendor=vendor, operation=operation):
                    base = ROOT / f".{vendor}"
                    prefix = "" if vendor == "claude" else "gemini-"
                    agent = f"{prefix}financial-privacy-{operation}"
                    skill = f"{prefix}{operation}-financial-pii"
                    af, ab = metadata(base / "agents" / f"{agent}.md")
                    sf, sb = metadata(base / "skills" / skill / "SKILL.md")
                    self.assertIn(f"name: {agent}\n", af)
                    self.assertIn(f"name: {skill}\n", sf)
                    self.assertNotRegex(sf, r"(?m)^(allowed-tools|hooks):")
                    if vendor == "claude":
                        self.assertIn(f"agent: {agent}\n", sf)
                        self.assertIn("context: fork\n", sf)
                        self.assertIn("background: true", sf)
                        self.assertIn("omitClaudeMd: true", af)
                        self.assertEqual(re.search(r"^tools: (.*)$", af, re.M)[1],"Bash")
                        self.assertIn("permissionMode: default",af)
                        self.assertNotRegex(af,r"(?m)^(mcpServers|disallowedTools):")
                        self.assertIn('    - matcher: "Bash"',af)
                        self.assertIn(f'claude_local_job.py" gate {operation}',af)
                        self.assertEqual(af.count("type: command"),1)
                        self.assertNotIn("mcp__",af+ab)
                    else:
                        self.assertNotRegex(af, r"(?m)^(mcpServers|hooks|permissionMode):")
                        self.assertIn(f"`{agent}`", sb)
                        self.assertIn("kind: local\n", af)
                        self.assertEqual(re.findall(r"^  - (.*)$", af, re.M),
                                         [f"mcp_financial-privacy-local_{operation}_job"])
                        self.assertNotIn("context:", sf)
                    for m in (ab, sb):
                        self.assertIn("BLOCKED", m)
                        self.assertIn("32자리", m)
                        self.assertNotIn("!`", m)
                    wrong_operation = "restore" if operation == "mask" else "mask"
                    self.assertNotIn(f"{wrong_operation}_job", af + ab)
                    if operation == "restore":
                        self.assertIn("별도의 로컬 승인", ab)
