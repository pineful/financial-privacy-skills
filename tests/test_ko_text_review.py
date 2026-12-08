import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from ko_text_review import local_candidates, imported_candidates, redact
CLI=ROOT/'scripts/ko_text_review.py'

class KoreanFeedback(unittest.TestCase):
    def test_five_user_regressions(self):
        cases=[
            ('하늘이가 직접 왔다','하늘','PERSON_CONTEXT'),
            ('공일공 일이삼사 오육칠팔','공일공 일이삼사 오육칠팔','PHONE'),
            ('생년월일 1990년 3월 7일, 김 과장','1990년 3월 7일','BIRTH_DATE'),
            ('김 과장이 전화했습니다','김 과장','PERSON_TITLE'),
            ('신한 000-000-000000, 우리 0000-000-000000','000-000-000000','ACCOUNT_CANDIDATE'),
        ]
        for s,deleted,kind in cases:
            with self.subTest(category=kind,example=s):
                out,counts=redact(s,local_candidates(s))
                self.assertNotIn(deleted,out)
                self.assertIn(kind,counts)
                if s.startswith('신한'):
                    self.assertEqual(counts[kind],2)
                    self.assertNotIn('0000-000-000000',out)
                if s.startswith('생년월일'):
                    self.assertNotIn('김 과장',out)
                    self.assertEqual(counts.get('PERSON_TITLE'),1)
    def test_negative_samples(self):
        for s in ('상담 고객, 해당 고객','해당 고객이 직접 왔다','상담 고객은 어제 전화했다','이 과장된 표현은 수정한다','2026-12-08은 팀 회의일이다','하늘이 맑다','처리번호 00123456789','2026년 12월 8일에 회의를 했다'):
            self.assertEqual(redact(s,local_candidates(s)),(s,{}))
    def test_unlabeled_date_near_person_and_calendar_validation(self):
        s='김 과장 (1990-03-07)과 의견을 나눴다'
        self.assertEqual(redact(s,local_candidates(s))[1],{'DATE_CANDIDATE':1,'PERSON_TITLE':1})
        self.assertEqual(redact('생년월일 1990-02-30',local_candidates('생년월일 1990-02-30'))[1],{})
    def test_external_offsets_can_only_add_candidates(self):
        t='새봄을 만난 기록'
        s={'source_sha256':hashlib.sha256(t.encode()).hexdigest(),'spans':[{'kind':'PERSON_CONTEXT','start':0,'end':2}]}
        self.assertNotIn('새봄',redact(t,imported_candidates(t,s))[0])
        with self.assertRaises(ValueError):imported_candidates(t+' ',s)
        s['spans'][0]['end']=999
        with self.assertRaises(ValueError):imported_candidates(t,s)
    def test_zero_hits_create_no_preview_and_do_not_allow_transfer(self):
        with tempfile.TemporaryDirectory() as q:
            p=Path(q); f=p/'fake.txt';o=p/'output.txt'
            f.write_text('상담 고객, 해당 고객',encoding='utf-8')
            q=subprocess.run([sys.executable,str(CLI),str(f),'--preview',str(o)],capture_output=True,text=True)
            self.assertEqual(q.returncode,0)
            self.assertEqual(json.loads(q.stdout)['state'],'NO_CANDIDATES_REVIEW_REQUIRED')
            self.assertIn(json.loads(q.stdout)['network_guard'],('linux_no_new_sockets','local_processing_os_network_isolation_unverified'))
            self.assertFalse(o.exists())
            self.assertNotIn('상담 고객',q.stdout)
    def test_positive_previews_local_only(self):
        with tempfile.TemporaryDirectory() as q:
            p=Path(q); f=p/'fake.txt';o=p/'output.txt'
            f.write_text('하늘이가 직접 왔다',encoding='utf-8')
            q=subprocess.run([sys.executable,str(CLI),str(f),'--preview',str(o)],capture_output=True,text=True)
            self.assertEqual(q.returncode,0)
            self.assertEqual(json.loads(q.stdout)['state'],'REVIEW_REQUIRED')
            self.assertNotIn('하늘',q.stdout)
            self.assertNotIn('하늘',o.read_text(encoding='utf8'))
            self.assertIn('직접 왔다',o.read_text(encoding='utf8'))
            self.assertEqual(f.read_text(encoding='utf8'),'하늘이가 직접 왔다')

if __name__=='__main__':unittest.main()
