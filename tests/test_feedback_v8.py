"""Contrast privacy positives and business lookalikes in synthetic data."""
import io
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from ko_text_review import count_uncertain_customer_names, local_candidates
from reversible_file import make_mask, make_xlsx_mask, restore_bytes


class FeedbackV8(unittest.TestCase):
    def exact(self, sample):
        return {sample[lo:hi] for lo, hi, _ in local_candidates(sample)}

    def test_customer_role_and_category_are_not_names(self):
        for category in ('대출','정기예금','카드','펀드','적금','외화','신탁','청약','학생','연금저축','만기','환불','외국','청년','상속'):
            for ending in (' 고객',' 고객님께서 안내를 받았습니다',' 고객에게도 같은 기준을 적용합니다'):
                with self.subTest(category=category, ending=ending):
                    phrase=f'{category}{ending}'
                    self.assertEqual(self.exact(phrase),set())
                    self.assertEqual(count_uncertain_customer_names(phrase),0)
        for phrase in ('전화 상담 요청 고객 3명','이벤트 당첨 고객','Customer Experience Team emailed',
                       'Customer Support Center called','Corporate Operations Division asked'):
            with self.subTest(phrase=phrase):
                self.assertEqual(self.exact(phrase),set())

    def test_explicit_or_ambiguous_person_is_preserved_as_sensitive(self):
        for phrase,value in (
            ('고객명: 예금','예금'), ('성명: 학생','학생'), ('예린 씨','예린'),
            ('단비 씨에게서 연락','단비'), ('하람 님께서 참석','하람'),
            ('김초원 과장님이며','김초원'), ('Mrs. Grace Han','Grace Han'),
            ('Mr. Jordan Ellis emailed','Jordan Ellis'),
            ('Noah Lee emailed','Noah Lee'), ('Olivia Choi asked','Olivia Choi'),
            ('Full Name: Nina Rae Finch','Nina Rae Finch'),
            ('Customer name: Alex Team','Alex Team'),
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(value,self.exact(phrase))
        self.assertEqual(count_uncertain_customer_names('예린 고객에게 연락'),1)
        for label in ('예린','자산','수출','무역','의료','교사','전세','담보','급여','환전'):
            for end in ('고객','고객님께서 안내를 받았습니다'):
                text=f'{label} {end}'
                with self.subTest(text=text):
                    self.assertEqual(self.exact(text),set())
                    self.assertEqual(count_uncertain_customer_names(text),1)

    def test_copula_and_id_components_do_not_reclassify_lookalikes(self):
        for number, ending in (('3동 402호','이고'),('17동 803호','이며'),
                               ('94동560호','인데'),('602동31호','이므로')):
            with self.subTest(number=number, ending=ending):
                self.assertEqual(self.exact(f'위치는 {number}{ending} 내일 확인'),{number})
        for phrase, value in (
            ('주민번호 앞자리 880303','880303'),
            ('주민 등록 번호 뒷 자리 2345678','2345678'),
            ('외국인 번호 앞 자리 030531로 안내','030531'),
            ('외국인등록번호 뒷자리: 5******만 확인','5******'),
            ('배송지: 본점 2동 305호에서','2동 305호'),
            ('주소: 본사 출장소 12동82호에서','12동82호'),
            ('계좌번호: 20261211153045','20261211153045'),
            ('처리: 20261211156045','20261211156045'),
        ):
            self.assertIn(value,self.exact(phrase))
        for phrase in ('본점 2동 305호에서 회의','지점 12동82호로 이동',
                       '주소 코드는 3동402호로봇','주문번호 앞자리 880303',
                       '주민번호 앞자리\n880303','외국인\n번호 앞자리 030531','처리 20261211153045'):
            with self.subTest(phrase=phrase):
                self.assertEqual(self.exact(phrase),set())

    def test_positive_negative_pairs_survive_txt_and_xlsx_round_trip(self):
        from openpyxl import Workbook, load_workbook
        note='정기예금 고객님께 같은 안내. 예린 씨와 932동88호이며 Mrs. Grace Han에게 문의.'
        names=('예린','932동88호','Grace Han')
        raw=f'상품: 연금저축\n상품유형: 외화예금\n상담메모: {note}\n'.encode()
        masked,receipt=make_mask(raw,'.txt','auto',review_note_spans=True)
        for v in names:
            self.assertNotIn(v.encode(),masked)
        for v in ('연금저축','외화예금','정기예금 고객님께','이며'):
            self.assertIn(v.encode(),masked)
        self.assertEqual(restore_bytes(masked,receipt),raw)
        book=Workbook();book.active.append(['고객명','상담메모'])
        book.active.append(['예금',note]);f=io.BytesIO();book.save(f);book.close()
        raw=f.getvalue();masked,receipt=make_xlsx_mask(raw,'columns',review_note_spans=True)
        out=load_workbook(io.BytesIO(masked))
        try:
            self.assertNotEqual(out.active['A2'].value,'예금')
            for v in names:self.assertNotIn(v,out.active['B2'].value)
            self.assertIn('정기예금 고객님께',out.active['B2'].value)
        finally:
            out.close()
        self.assertEqual(restore_bytes(masked,receipt),raw)
