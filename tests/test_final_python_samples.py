"""Final synthetic pre-send/return test. No model/API call or real data."""

from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook

CLI = Path(__file__).resolve().parents[1] / "scripts" / "privacy.py"
ENGINE = CLI.with_name("reversible_file.py")
TOKEN = re.compile(r"ZPRIV2_[a-f0-9]{32}_[a-f0-9]{32}_END")
ROW_HEADER = "__FP_ROW_ID__"
COUNT = 500
TEXT_FORMS = (
    ("이메일 ", lambda i: f"test-case-{i:04d}@example.invalid"),
    ("휴대전화 ", lambda i: "공일공 공공공공 공공공공"),
    ("계좌 예시 ", lambda i: "991-000-000000"),
    ("계좌 예시 ", lambda i: "1234-000-000000"),
    ("도로명 주소 ", lambda i: "합성테스트로 42"),
    ("고객명: ", lambda i: "가상이나"),
    ("주민번호 ", lambda i: "990231-1******"),  # Not a possible civil identifier.
    ("로컬 별칭 ", lambda i: "테스트전용별숲지점"),
    ("생년월일 ", lambda i: "1900년 1월 1일"),
)


def make_book(path, header, rows):
    book = Workbook()
    try:
        book.active.append(header)
        for row in rows:
            book.active.append(row)
        book.save(path)
    finally:
        book.close()


class FinalPythonSamples(unittest.TestCase):
    def setUp(self):
        if not shutil.which("age") or not shutil.which("age-keygen"):
            if os.getenv("PRIVACY_NATIVE_REQUIRE_AGE") == "1":
                self.fail("age and age-keygen required in final CI")
            self.skipTest("requires verified age")
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name).resolve()
        self.env={
            k:v for k,v in os.environ.items()
            if not k.startswith(("ANTHROPIC_","OPENAI_","GEMINI_","CLAUDE_CODE_"))
        }
        self.env.update(PYTHONUTF8="1",XDG_CONFIG_HOME=str(self.root/"keys"),
                        LOCALAPPDATA=str(self.root/"keys"))
        self.cli("setup-local-keys")

    def cli(self,*args,entry=CLI,expected=0):
        p=subprocess.run([sys.executable,str(entry),*map(str,args)],cwd=self.root,
                         env=self.env,capture_output=True,encoding="utf-8",timeout=65)
        self.assertEqual(p.returncode,expected,p.stderr)
        self.assertNotIn("AGE-SECRET-KEY-",p.stdout+p.stderr)
        self.assertNotIn("ZPRIV2_",p.stdout+p.stderr)
        return json.loads(p.stdout) if p.stdout.strip() else None

    def test_1000_synthetic_records_before_send_and_after_return(self):
        # 500 prompt records in one UTF-8 file. Every private value is synthetic.
        samples=[]
        for i in range(COUNT):
            prefix,value_fn=TEXT_FORMS[i%len(TEXT_FORMS)]
            samples.append((i,prefix,value_fn(i)))
        public="각 항목을 확인하고 필요한 행만 반환해줘."
        prompt=self.root/"입력 프롬프트.txt"
        raw=(public+"\n"+"".join(f"요청: 사례 {i:04d} | {prefix}{value}\n" for i,prefix,value in samples))
        prompt.write_bytes(raw.encode("utf-8"))
        terms=self.root/"검토용 별칭.txt"
        terms.write_bytes("테스트전용별숲지점\n".encode("utf-8"))
        review=self.root/"프롬프트 검토본"
        report=self.cli("mask-prompt",prompt,"--output-dir",review,"--local-sensitive-terms",terms)
        vault=self.root/"keys"/"financial-privacy"/"mappings"
        # This receiver has no original/map/key and never opens a socket.
        outbound=(review/"masked.txt").read_bytes()
        for marker in {x[2] for x in samples}:
            self.assertNotIn(marker.encode(),outbound)
        received=BytesIO(outbound).read().decode("utf-8").splitlines()
        self.assertEqual(received[0],public)
        self.assertEqual(len(received),COUNT+1)
        chosen=[i for i in reversed(range(COUNT)) if i%5]
        result=self.root/"텍스트 응답.txt"
        result.write_bytes("".join(f"Returned {i:04d}: {TOKEN.findall(received[i+1])[0]}\n"
                                  for i in chosen).encode())
        pair=("--pair",review/"masked.txt",vault/report["mapping"])
        plan=self.cli("plan-result",result,*pair,"--allow-omissions")
        self.assertEqual((plan["matched_tokens"],plan["omitted_tokens"]),(400,100))
        out=self.root/"텍스트 결과.txt"
        self.cli("restore-result",result,*pair,"--allow-omissions","--approval-digest",
                 plan["approval_digest"],"--confirm-local-restore","--output",out)
        expected="".join(f"Returned {i:04d}: {samples[i][2]}\n" for i in chosen)
        self.assertEqual(out.read_bytes(),expected.encode())

        # 500 unique synthetic identifiers in two XLSX workbooks. The mock
        # caller changes sheet, column and row order and drops a row subset.
        expected_by_public={}
        input_pairs=[]
        previews=[]
        for source_id in range(2):
            start=source_id*250
            records=[(f"SYNTHETIC-ACCOUNT-{i:04d}",f"row-{i:04d}") for i in range(start,start+250)]
            expected_by_public.update((public_id,private) for private,public_id in records)
            source=self.root/f"원본 {source_id}.xlsx"
            make_book(source,("계좌번호","상태"),records)
            review=self.root/f"검토 {source_id}"
            report=self.cli("mask",source,"--output-dir",review,"--layout","columns")
            masked,mapping=review/"masked.xlsx",vault/report["mapping"]
            input_pairs.extend(("--pair",masked,mapping))
            part=self.root/f"행 ID 검토 {source_id}.xlsx"
            self.cli("prepare-result-xlsx",masked,"--mapping",mapping,"--output",part,entry=ENGINE)
            copied=part.read_bytes()
            with ZipFile(BytesIO(copied)) as z:
                transfer=b"\n".join(z.read(n) for n in z.namelist())
                self.assertNotIn(b"SYNTHETIC-ACCOUNT-",transfer)
                self.assertNotIn(b"AGE-SECRET-KEY-",transfer)
            book=load_workbook(BytesIO(copied),read_only=True)
            try: previews.extend(list(book.active.values)[1:])
            finally: book.close()
        self.assertEqual(len(previews),COUNT)
        self.assertEqual(len({x[0] for x in previews}),COUNT)
        workbook_result=self.root/"필터 결합 응답.xlsx"
        retained=[(public_id, handle, token) for token,public_id,handle in reversed(previews)
                  if int(public_id.split("-")[1])%5]
        make_book(workbook_result,("상태",ROW_HEADER,"계좌번호"),retained)
        plan=self.cli("plan-result",workbook_result,*input_pairs,"--allow-omissions")
        self.assertEqual((plan["matched_rows"],plan["omitted_rows"]),(400,100))
        self.assertEqual((plan["matched_tokens"],plan["omitted_tokens"]),(400,100))
        restored=self.root/"필터 결합 복원.xlsx"
        self.cli("restore-result",workbook_result,*input_pairs,"--allow-omissions",
                 "--approval-digest",plan["approval_digest"],"--confirm-local-restore","--output",restored)
        book=load_workbook(restored,read_only=True)
        try:
            self.assertEqual(list(book.active.values),[("상태","계좌번호")]+
                             [(p,expected_by_public[p]) for p,_,_ in retained])
        finally: book.close()
        wrong=self.root/"토큰 행 혼합.xlsx"
        make_book(wrong,("상태",ROW_HEADER,"계좌번호"),[(retained[0][0],retained[0][1],retained[1][2])])
        self.cli("plan-result",wrong,*input_pairs,"--allow-omissions",expected=2)
        print(json.dumps({"synthetic_records":1000,"prompt_records":500,"xlsx_rows":500,
                          "restored_surviving_tokens":800,"intentional_omissions":200,
                          "wrong_row_token":"blocked","external_transmissions":0}))
