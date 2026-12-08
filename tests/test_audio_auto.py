import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from audio_auto import find_ranges
def timed(seq):
    return [{'text':s,'start_ms':i*310,'end_ms':i*310+220} for i,s in enumerate(seq)]
class Auto(unittest.TestCase):
    def test_split_multilingual_code(self):
        for seq in [
            ['the','verification','code','is','one','two','three','four.'],
            ['인증','번호는','하나','둘','삼','사.'],
            ['認証コード','は','いち','に','さん','よん。'],
        ]:
            with self.subTest(seq=seq):
                self.assertIn('code',{k for k,_,_ in find_ranges(timed(seq))})
    def test_name_and_synthetic_email(self):
        seq=['customer','name','is','Alex','River.','email','address','is','case@example.invalid.']
        self.assertEqual({k for k,_,_ in find_ranges(timed(seq))},{'name','email'})
    def test_phone_and_opt_in_name(self):
        seq=['Kai','Sky.','010-0000-1234.']
        self.assertEqual({k for k,_,_ in find_ranges(timed(seq),{'kaisky'})},{'name','phone'})
    def test_asr_hyphenated_and_ambiguous_digits(self):
        seq=['verification','code','is','1','-2','-3','-4.']
        self.assertEqual(find_ranges(timed(seq)),[('code',930,2080)])
        self.assertEqual(find_ranges(timed(seq[:4])),[('ambiguous_code',930,1150)])
    def test_cue_followed_by_unrecognized_digits_does_not_disappear(self):
        seq=['전화번호는','동일곤,','곤곤곤곤곤,','일이쌈사,','다음']
        self.assertIn(('ambiguous_phone',0,220),find_ranges(timed(seq)))
    def test_no_trigger_no_match(self):
        self.assertEqual(find_ranges(timed(['meeting','at','one','two','three.'])),[])
