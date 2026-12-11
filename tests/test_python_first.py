"""Test the supported entry point without model credentials or vendor tools."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "scripts" / "privacy.py"
MARKER = "PERSON-SYNTHETIC@example.invalid"


class PythonFirst(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.env = {
            key: value for key, value in os.environ.items()
            if not key.startswith(("ANTHROPIC_", "OPENAI_", "GEMINI_", "CLAUDE_CODE_"))
        }
        self.env.update(
            PYTHONUTF8="1",
            XDG_CONFIG_HOME=str(self.root / "config"),
            LOCALAPPDATA=str(self.root / "config"),
        )

    def call(self, *args, success=True):
        run = subprocess.run(
            [sys.executable, str(CLI), *map(str, args)],
            cwd=self.root, env=self.env, capture_output=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(run.returncode, 0 if success else 2, run.stderr)
        self.assertNotIn(MARKER, run.stdout + run.stderr)
        self.assertNotIn("AGE-SECRET-KEY-", run.stdout + run.stderr)
        return run.stdout

    def mapping(self, report, folder):
        self.assertEqual(report["mapping_location"],"PRIVATE_VAULT")
        self.assertEqual(list(folder.iterdir()),[folder/report["masked"]])
        return self.root/"config"/"financial-privacy"/"mappings"/report["mapping"]

    def test_unknown_or_experimental_command_never_dispatches(self):
        self.assertIn("No model", self.call("--help"))
        self.call("cloud-stage-mask", success=False)
        self.call("claude", success=False)
        self.call("merge-xlsx", success=False)
        self.call("summarize", success=False)

    def test_mask_pair_and_explicit_restore(self):
        if not shutil.which("age") or not shutil.which("age-keygen"):
            if os.getenv("PRIVACY_NATIVE_REQUIRE_AGE") == "1":
                self.fail("age is required by CI")
            self.skipTest("age not installed")
        self.call("setup-local-keys")
        source = self.root / "가상 문서.txt"
        source.write_bytes(f"이메일: {MARKER}\n상태: 완료\n".encode())
        work = self.root / "새 검토"
        report=json.loads(self.call("mask", source, "--output-dir", work))
        self.assertEqual(report["state"],"REVIEW_REQUIRED")
        masked, mapping = work / "masked.txt", self.mapping(report,work)
        self.assertNotIn(MARKER.encode(), masked.read_bytes())
        self.assertTrue(mapping.read_bytes().startswith(b"age-encryption.org/v1\n"))
        self.call("check-pair", masked, mapping)
        output = self.root / "복원.txt"
        self.call("restore", masked, mapping, "--output", output, success=False)
        self.assertFalse(output.exists())
        self.call("restore", masked, mapping, "--output", output, "--confirm-local-restore")
        self.assertEqual(output.read_bytes(), source.read_bytes())
        self.call("mask", source, "--output-dir", work, success=False)



    def test_prompt_before_model_and_after_result_replay(self):
        if not shutil.which("age") or not shutil.which("age-keygen"):
            if os.getenv("PRIVACY_NATIVE_REQUIRE_AGE") == "1":
                self.fail("age is required by CI")
            self.skipTest("age not installed")
        self.call("setup-local-keys")
        second="OMIT-SECOND@example.invalid"
        source=self.root/"prompt.txt"
        source.write_text(f"이메일: {MARKER}\n요청: 출력 형식을 바꿔줘. {second}\n",encoding="utf-8")
        out=self.root/"review"
        report=json.loads(self.call("mask-prompt",source,"--output-dir",out))
        self.assertEqual(report["prompt_preview"],"MANUAL_REVIEW_ONLY")
        masked,mapping=out/"masked.txt",self.mapping(report,out)
        outgoing=masked.read_text(encoding="utf-8")
        self.assertNotIn(MARKER,outgoing)
        self.assertNotIn(second,outgoing)
        self.assertIn("출력 형식을 바꿔줘",outgoing)
        # Deterministic stand-in for an approved caller that drops one field.
        token=outgoing.splitlines()[0].split()[-1]
        result=self.root/"returned.txt"
        result.write_text("Summary: "+token,encoding="utf-8")
        pair=("--pair",masked,mapping,"--allow-omissions")
        plan=json.loads(self.call("plan-result",result,*pair))
        self.assertEqual((plan["matched_tokens"],plan["omitted_tokens"]),(1,1))
        dest=self.root/"rehydrated.txt"
        self.call("restore-result",result,*pair,"--approval-digest",plan["approval_digest"],
                  "--output",dest,"--confirm-local-restore")
        self.assertEqual(dest.read_text(encoding="utf-8"),"Summary: "+MARKER)


    def test_prompt_without_verified_candidates_does_not_export(self):
        if not shutil.which("age") or not shutil.which("age-keygen"):
            self.skipTest("age not installed")
        self.call("setup-local-keys")
        source=self.root/"ambiguous.txt"
        source.write_text("요청: 출력 형식을 바꿔줘.\n",encoding="utf-8")
        dest=self.root/"must-not-export"
        self.call("mask-prompt",source,"--output-dir",dest,success=False)
        self.assertFalse(dest.exists())

    def test_korean_inline_prompt_and_private_aliases(self):
        if not shutil.which("age") or not shutil.which("age-keygen"):
            self.skipTest("age not installed")
        self.call("setup-local-keys")
        # Non-real registration: invalid February 31 and already partially masked.
        examples=("가상배", "990231-1******", "공일공 일이삼사 오육칠팔", "991-000-000000",
                  "1234-000-000000", "테스트로 42", "별숲가상지점", "TEST-PROJ-X42")
        text=("요청: 아래 사항을 표로 정리해줘. 고객명: "+examples[0]+
              ", 주민번호 "+examples[1]+", 휴대전화는 "+examples[2]+
              ", 예시 계좌 "+examples[3]+" 및 "+examples[4]+", 주소는 "+examples[5]+
              ", "+examples[6]+" "+examples[7]+"\n")
        raw=self.root/"한국어 프롬프트.txt"
        raw.write_bytes(text.encode("utf-8"))
        glossary=self.root/"비공개 용어.txt"
        glossary.write_bytes(("\n".join(examples[-2:])+"\n").encode("utf-8"))
        folder=self.root/"검토"
        report=json.loads(self.call("mask-prompt",raw,"--output-dir",folder,"--local-sensitive-terms",glossary))
        preview=(folder/"masked.txt").read_text(encoding="utf-8")
        for value in examples:
            self.assertNotIn(value,preview)
        self.assertIn("아래 사항을 표로 정리해줘.",preview)
        restored=self.root/"확인 복원.txt"
        self.call("restore",folder/"masked.txt",self.mapping(report,folder),"--output",restored,
                  "--confirm-local-restore")
        self.assertEqual(restored.read_bytes(),raw.read_bytes())
