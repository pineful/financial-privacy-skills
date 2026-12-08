"""Synthetic-first, local-only WAV redaction demo. No transcription or network calls."""
import argparse
import array
import json
import math
import re
import sys
import wave
from pathlib import Path

DIGITS = dict(zip('공일이삼사오육칠팔구','0123456789'))
DIGITS.update({'영':'0','하나':'1','둘':'2','셋':'3','넷':'4','다섯':'5','여섯':'6','일곱':'7','여덟':'8','아홉':'9'})
DIGITS.update({k:str(i) for i,k in enumerate('zero one two three four five six seven eight nine'.split())})
DIGITS.update(dict(zip(('ゼロ','いち','に','さん','よん','ご','ろく','なな','はち','きゅう'),'0123456789')))
CUES={
 'phone':(['전화번호','연락처','phone','電話番号'],9,12,False),
 'account':(['계좌번호','계좌','account number','口座番号'],8,18,False),
 'code':(['인증번호','인증 코드','verification code','認証コード'],4,8,False),
 'secret':(['비밀번호','접근 코드','password','パスワード'],4,24,True),
}

def item(t):
    if type(t.get('start_ms')) is not int or type(t.get('end_ms')) is not int or not 0<=t['start_ms']<t['end_ms']:
        raise ValueError('invalid timed transcript')
    if not isinstance(t.get('text'),str): raise ValueError('invalid transcript text')
    return t['start_ms'],t['end_ms'],t['text'].strip().casefold()

def candidates(tokens, max_gap_ms=1500):
    """Candidate times only. A cue is required; none is authorization to redact."""
    ts=sorted(map(item,tokens),key=lambda v:v[0]);out=[]
    for i,(a,b,v) in enumerate(ts):
        selected=next(((k,x) for k,x in CUES.items() if v.rstrip(':：') in x[0]),None)
        if not selected:continue
        label,(_,minimum,maximum,letters)=selected
        spans=[];size=0;end=b
        for s,e,t in ts[i+1:]:
            if s-end>max_gap_ms or e-b>18000:break
            if t in ('음','어','um','ええ'):continue
            if t in DIGITS:n=1
            elif re.fullmatch(r'[0-9]+',t):n=len(t)
            elif letters and re.fullmatch(r'[a-z가-힣ぁ-んァ-ン]',t):n=1
            else:break
            spans.append([s,e]);size+=n;end=max(e,end)
        if spans:
            # Over/under-length cue matches are still flagged for manual listening.
            out.append({'label':label,'spans_ms':spans,'pieces':len(spans),'symbols':size,
                        'state':'REVIEW_REQUIRED' if minimum<=size<=maximum else 'AMBIGUOUS_REVIEW_REQUIRED'})
    return out

def name_span(entry, keep_surname=False):
    start,end=entry['start_ms'],entry['end_ms']
    boundary=entry.get('given_start_ms')
    if (keep_surname and entry.get('surname_boundary_verified') is True
        and type(boundary) is int and start<boundary<end
        and entry.get('given_name_follows_surname') is True):
        # Only a verified boundary can prevent leading padding from clipping the approved surname.
        return {'start_ms':boundary,'end_ms':end,'pad_before_ms':0}
    return {'start_ms':start,'end_ms':end}
def merged(ranges):
    out=[]
    for a,b in sorted(ranges):
        if out and a<=out[-1][1]:out[-1][1]=max(out[-1][1],b)
        else:out.append([a,b])
    return out
def apply_wav(src,dest,plan,*,require_review=True):
    if (require_review and plan.get('reviewed_synthetic_demo') is not True) or not plan.get('ranges'):
        raise ValueError('an explicit reviewed synthetic demo plan is required')
    if Path(src).resolve()==Path(dest).resolve() or Path(dest).exists():
        raise ValueError('must write a new file')
    with wave.open(str(src),'rb') as inp:
        c,w,rate,n,comp,_=inp.getparams()
        if w!=2 or c not in (1,2) or comp!='NONE' or not 8000<=rate<=96000:
            raise ValueError('demo supports 16-bit PCM mono or stereo WAV only')
        data=array.array('h',inp.readframes(n))
    if sys.byteorder=='big':data.byteswap()
    if len(data)!=n*c:raise ValueError('truncated WAV')
    spans=[]
    for e in plan['ranges']:
        a,b=e['start_ms'],e['end_ms']; pre=e.get('pad_before_ms',80);post=e.get('pad_after_ms',100)
        if not(all(type(x) is int for x in (a,b,pre,post)) and 0<=a<b and b*rate<=n*1000 and 0<=pre<=500 and 0<=post<=500):
            raise ValueError('invalid time range')
        spans.append([max(0,(a-pre)*rate//1000),min(n,((b+post)*rate+999)//1000)])
    spans=merged(spans)
    for a,b in spans:
        edge=max(1,rate//200)
        for f in range(a,b):
            gain=min(1.0,(f-a)/edge,(b-1-f)/edge)
            value=int(7500*gain*math.sin(2*math.pi*1000*(f-a)/rate))
            for k in range(c):data[f*c+k]=value
    if sys.byteorder=='big':data.byteswap()
    with Path(dest).open('xb') as raw:
        with wave.open(raw,'wb') as out:
            out.setparams((c,w,rate,n,'NONE','not compressed'));out.writeframes(data.tobytes())
    return {'state':'REVIEW_REQUIRED','intervals':len(spans),'channels':c}

def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='cmd',required=True)
    c=s.add_parser('candidates');c.add_argument('transcript')
    b=s.add_parser('apply');b.add_argument('source');b.add_argument('output');b.add_argument('plan')
    a=p.parse_args()
    try:
        if a.cmd=='candidates':
            r={'candidates':candidates(json.loads(Path(a.transcript).read_text(encoding='utf-8')))}
        else:r=apply_wav(a.source,a.output,json.loads(Path(a.plan).read_text(encoding='utf-8')))
    except (ValueError,OSError,KeyError,TypeError,wave.Error):
        p.exit(2,'BLOCKED: verify local synthetic inputs and the reviewed plan.\n')
    print(json.dumps(r,ensure_ascii=False))
if __name__=='__main__':main()
