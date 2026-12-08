import array,sys,tempfile,unittest,wave
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from audio_bleep import apply_wav,candidates,name_span
def token(a,b,t,s='A'):return dict(start_ms=a,end_ms=b,text=t,speaker=s)
class Audio(unittest.TestCase):
    def test_split_digits_across_two_speakers(self):
        tokens=[token(0,300,'인증번호'), token(400,500,'하나'),token(900,1000,'둘','B'),token(1300,1400,'삼'),token(1900,2000,'사','B')]
        c=candidates(tokens)
        self.assertEqual(c,[dict(label='code',spans_ms=[[400,500],[900,1000],[1300,1400],[1900,2000]],pieces=4,symbols=4,state='REVIEW_REQUIRED')])
    def test_split_letters_and_no_cue(self):
        t=[token(500,600,'A'),token(900,990,'B'),token(1100,1199,'다'),token(1250,1300,'E')]
        self.assertEqual(candidates(t),[])
        p=candidates([token(0,200,'비밀번호')]+t)
        self.assertEqual(p[0]['symbols'],4)
        self.assertEqual(p[0]['state'],'REVIEW_REQUIRED')
    def test_large_pause_not_combined(self):
        t=[token(0,200,'인증번호'),token(300,500,'하나'),token(2500,2700,'둘')]
        self.assertEqual(candidates(t)[0]['state'],'AMBIGUOUS_REVIEW_REQUIRED')
        self.assertEqual(candidates(t)[0]['spans_ms'],[[300,500]])
    def test_surname_only_on_verified_boundary(self):
        n={'start_ms':500,'end_ms':1200,'given_start_ms':770,'given_name_follows_surname':True}
        self.assertEqual(name_span(n,True),{'start_ms':500,'end_ms':1200})
        n['surname_boundary_verified']=True
        self.assertEqual(name_span(n,True),{'start_ms':770,'end_ms':1200,'pad_before_ms':0})
    def test_beep_replaces_both_channels_and_preserves_opening(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'input.wav';out=Path(d)/'masked.wav';unreviewed=Path(d)/'blocked.wav'
            rate=8000;n=rate*2
            original=array.array('h',[12345,-12345]*n)
            with wave.open(str(src),'wb') as w:
                w.setparams((2,2,rate,n,'NONE','not compressed'));w.writeframes(original.tobytes())
            plan={'ranges':[{'start_ms':500,'end_ms':1000,'pad_before_ms':0,'pad_after_ms':0}]}
            with self.assertRaises(ValueError):apply_wav(src,unreviewed,plan)
            self.assertFalse(unreviewed.exists())
            plan['reviewed_synthetic_demo']=True
            summary=apply_wav(src,out,plan)
            self.assertEqual(summary,{'state':'REVIEW_REQUIRED','intervals':1,'channels':2})
            with wave.open(str(out),'rb') as w:
                actual=array.array('h',w.readframes(w.getnframes()))
            self.assertEqual(len(actual),len(original))
            self.assertEqual(actual[:8000],original[:8000])
            self.assertEqual(actual[16000:],original[16000:])
            self.assertEqual(actual[8000:16000:2],actual[8001:16000:2])
            self.assertTrue(any(actual[8000:16000]))
            self.assertFalse(any(abs(x)>=12345 for x in actual[8000:16000]))
