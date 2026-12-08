from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from reversible_file import make_mask,restore_bytes


class AddressPolicies(unittest.TestCase):
    def run_case(self,address,mode):
        raw=f'성명: SYNTHETIC-FULL-NAME\n배송지: {address}\n이메일: demo@example.invalid\n'.encode()
        view, receipt = make_mask(raw,'.txt','columns',address_policy=mode)
        self.assertEqual(restore_bytes(view,receipt),raw)
        text=view.decode()
        self.assertNotIn('SYNTHETIC',text)
        self.assertNotIn('example.invalid',text)
        return text

    def test_policy_matrix(self):
        area='가상시 모형구 예시동'
        detailed=area+' 모형로 12 101동 202호'
        self.assertNotIn(area,self.run_case(detailed,'mask'))
        self.assertIn(detailed,self.run_case(detailed,'keep'))
        self.assertNotIn('010-0000-0000',self.run_case(detailed+' 010-0000-0000','keep'))
        partial=self.run_case(detailed,'dong')
        self.assertIn(area,partial)
        self.assertNotIn('모형로',partial)
        self.assertNotIn('101동',partial)
        self.assertNotIn('202호',partial)

    def test_ambiguous_address_never_retains_an_apartment_as_district(self):
        for address in ('가상시 모형구 예시로 1 101동 202호','101동 202호','가상시 가상면 가상리'):
            with self.subTest(address=address):
                self.assertNotIn(address,self.run_case(address,'dong'))
        self.assertNotIn('예시동',self.run_case('가상시 모형구 예시동으로 이동','dong'))

    def test_multiline_and_other_formats_are_held(self):
        for raw,suffix in ((b'ADDRESS: foo\nother line\n','.txt'),
                           (b'a,b\nx,y\n','.csv'),(b'ADDRESS: foo\n','.md'),
                           (b'ADDRESS: foo\naddress: bar\n','.txt')):
            with self.subTest(suffix=suffix):
                with self.assertRaises(ValueError):
                    make_mask(raw,suffix,'columns',address_policy='keep')
