"""Local audio transcription and conservative redaction preview. Always verify before sharing."""
import argparse
import ctypes
import errno
import json
import math
import os
import re
import socket
import sys
import unicodedata
import wave
from pathlib import Path
from audio_bleep import apply_wav, candidates

CUE_MAP = {
    'verification code is':'인증번호','verification code':'인증번호','security code is':'인증번호',
    'security code':'인증번호','인증번호는':'인증번호','인증번호':'인증번호','인증코드':'인증번호',
    '認証コードは':'인증번호','認証コード':'인증번호',
    'phone number is':'전화번호','phone number':'전화번호','전화번호는':'전화번호','전화번호':'전화번호',
    '전화 번호는':'전화번호','연락처는':'전화번호','電話番号は':'전화번호','電話番号':'전화번호',
    'account number is':'계좌번호','account number':'계좌번호','계좌번호는':'계좌번호','계좌번호':'계좌번호',
    '口座番号は':'계좌번호','口座番号':'계좌번호',
    'password is':'비밀번호','password':'비밀번호','비밀번호는':'비밀번호','비밀번호':'비밀번호',
    'パスワードは':'비밀번호','パスワード':'비밀번호',
    'customer name is':'@name','customer name':'@name','my name is':'@name','name is':'@name',
    '고객이름은':'@name','고객이름':'@name','성함은':'@name','성함':'@name',
    '名前は':'@name','氏名は':'@name','氏名':'@name',
    'email address is':'@email','email address':'@email','email is':'@email',
    '이메일주소는':'@email','이메일은':'@email','이메일주소':'@email','メールアドレスは':'@email',
}
EMAIL=re.compile(r'[\w.+-]+@[a-z0-9.-]+\.[a-z]{2,}',re.I)
PHONE=re.compile(r'(?<!\d)(?:\+?\d{1,3}[ .-])?\(?\d{2,3}\)?[ .-]\d{3,4}[ .-]\d{4}(?!\d)')
SPOKEN_PUNCT='.,!?;。！？,:：'
def compact(s):
    return ''.join(c for c in unicodedata.normalize('NFKC',s).casefold() if c.isalnum())
REPL={compact(k):v for k,v in CUE_MAP.items()}
def coalesce_cues(words):
    result=[];i=0
    while i<len(words):
        for n in range(min(5,len(words)-i),0,-1):
            ws=words[i:i+n]
            if any(v['start_ms']-u['end_ms']>600 for u,v in zip(ws,ws[1:])):
                continue
            cue=REPL.get(compact(' '.join(x['text'] for x in ws)))
            if cue:
                result.append({'start_ms':ws[0]['start_ms'],'end_ms':ws[-1]['end_ms'],'text':cue})
                i+=n
                break
        else:
            v=words[i]
            result.append({**v,'text':v['text'].strip()})
            i+=1
    return result
def find_ranges(words,known_names=()):
    ws=coalesce_cues(words)
    mapped=[]
    for w in ws:
        t=unicodedata.normalize('NFKC',w['text']).strip(SPOKEN_PUNCT+' ')
        # Whisper may render spoken digits as "1,2,3,4".
        if re.fullmatch(r'[-–—]*\d+(?:[ ,.–—-]+\d+)*',t):
            t=re.sub(r'\D','',t)
        mapped.append({**w,'text':t})
    found=[]
    numeric = candidates(mapped)
    for c in numeric:
        found.append((c['label'] if c['state']=='REVIEW_REQUIRED' else 'ambiguous_'+c['label'], c['spans_ms'][0][0],c['spans_ms'][-1][1]))
    sensitive_labels={'인증번호':'code','전화번호':'phone','계좌번호':'account','비밀번호':'secret'}
    for i,w in enumerate(ws):
        cue=sensitive_labels.get(w['text'])
        if not cue:continue
        next_cue=min((v['start_ms'] for v in ws[i+1:] if v['text'] in REPL.values()),default=10**10)
        if not any(c['label']==cue and w['end_ms']-80<=c['spans_ms'][0][0]<=w['end_ms']+1500
                   and c['spans_ms'][0][0]<next_cue for c in numeric):
            found.append(('ambiguous_'+cue,w['start_ms'],w['end_ms']))
    for i,w in enumerate(ws):
        if w['text'] not in ('@name','@email'):continue
        n=3 if w['text']=='@name' else 12
        span=[]
        end=w['end_ms']
        for v in ws[i+1:i+1+n]:
            if v['start_ms']-end>900 or v['text'] in REPL.values():break
            span.append(v)
            end=v['end_ms']
            if v['text'].rstrip().endswith(('.','!','?','。','！','？')):break
        if span:found.append(('name' if w['text']=='@name' else 'email',span[0]['start_ms'],span[-1]['end_ms']))
    for i,w in enumerate(words):
        for n in range(1,min(7,len(words)-i)+1):
            items=words[i:i+n]
            if any(b['start_ms']-a['end_ms']>700 for a,b in zip(items,items[1:])):break
            joined=' '.join(x['text'].strip() for x in items)
            name=compact(joined) if known_names else ''
            typ='email' if EMAIL.fullmatch(joined.strip('.,;!?')) else (
                'phone' if PHONE.fullmatch(joined.strip('.,;!?')) else (
                'name' if name and name in known_names else None))
            if typ:found.append((typ,w['start_ms'],items[-1]['end_ms']))
    return sorted(set(found),key=lambda x:(x[1],x[2],x[0]))

def linux_no_network():
    """Block new sockets and connect before loading third-party ASR code (Linux only)."""
    sc=ctypes.CDLL('libseccomp.so.2')
    sc.seccomp_init.argtypes=[ctypes.c_uint32];sc.seccomp_init.restype=ctypes.c_void_p
    sc.seccomp_rule_add.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_int,ctypes.c_uint]
    sc.seccomp_syscall_resolve_name.argtypes=[ctypes.c_char_p]
    sc.seccomp_load.argtypes=[ctypes.c_void_p]
    sc.seccomp_release.argtypes=[ctypes.c_void_p]
    ctx=sc.seccomp_init(0x7fff0000)
    if not ctx:raise RuntimeError('cannot initialize network guard')
    for call in (b'socket',b'socketpair',b'connect',b'bind',b'listen',b'accept',b'accept4',b'io_uring_setup'):
        nr=sc.seccomp_syscall_resolve_name(call)
        if nr<0 or sc.seccomp_rule_add(ctx,0x00050000|errno.EPERM,nr,0)!=0:
            raise RuntimeError('cannot enforce network guard')
    if sc.seccomp_load(ctx)!=0:raise RuntimeError('cannot load network guard')
    sc.seccomp_release(ctx)

def wav_duration(path):
    with wave.open(str(path),'rb') as f:
        if f.getsampwidth()!=2 or f.getnchannels() not in (1,2) or f.getcomptype()!='NONE':
            raise ValueError('requires mono/stereo PCM WAV')
        return f.getnframes()*1000//f.getframerate()
def transcribe(input_file,model_dir,lang):
    os.environ['HF_HUB_OFFLINE']='1'
    os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
    model_dir=Path(model_dir).resolve(strict=True)
    if any(not (model_dir/x).is_file() for x in ('model.bin','config.json','tokenizer.json','vocabulary.txt')):
        raise ValueError('local model incomplete')
    os.environ.setdefault('UCX_VFS_ENABLE','n')
    import numpy as np
    from faster_whisper import WhisperModel
    # Use local PCM data directly rather than any multimedia network protocol or PyAV decoder.
    with wave.open(str(input_file),'rb') as f:
        frames,rate,channels=f.getnframes(),f.getframerate(),f.getnchannels()
        if rate!=16000 or frames>rate*3600:
            raise ValueError('use a 16 kHz PCM WAV; one file at most 60 minutes')
        raw=f.readframes(frames)
    data=np.frombuffer(raw,dtype='<i2').reshape(-1,channels)
    # Match the OpenMP team size to CTranslate2's thread count. The oneDNN
    # backend can return zero words with a two-thread model and a one-thread
    # process ceiling (e.g. a constrained runner); MKL can mask that bug.
    # Keep INT8 and use a single worker across CPU backends.
    model=WhisperModel(str(model_dir),device='cpu',compute_type='int8',local_files_only=True,cpu_threads=1)
    grouped=[]
    for c in range(channels):
        samples=data[:,c].astype(np.float32)/32768.0
        segments,_=model.transcribe(samples,language=lang,word_timestamps=True,beam_size=4,
                                   vad_filter=False,condition_on_previous_text=False)
        words=[]
        for s in segments:
            for w in s.words or []:
                if w.start is not None and w.end is not None and w.end>w.start and w.word.strip():
                    a=max(0,math.floor(w.start*1000));b=math.ceil(w.end*1000)
                    if b>a:words.append({'start_ms':a,'end_ms':b,'text':w.word.strip()})
        grouped.append(words)
    return grouped

def collect_ranges(groups,names):
    all_hits=[h for words in groups for h in find_ranges(words,names)]
    if len(groups)>1:
        ordered=sorted([w for group in groups for w in group],key=lambda x:(x['start_ms'],x['end_ms']))
        merged_words=[]
        for w in ordered:
            if any(compact(w['text'])==compact(v['text']) and w['start_ms']<v['end_ms'] and v['start_ms']<w['end_ms']
                   for v in merged_words[-5:]):
                continue
            merged_words.append(w)
        all_hits+=find_ranges(merged_words,names)
    return sorted(set(all_hits),key=lambda x:(x[1],x[2],x[0]))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source');parser.add_argument('output');parser.add_argument('--model-dir',required=True)
    parser.add_argument('--lang',choices=('ko','en','ja'),required=True)
    parser.add_argument('--linux-no-network',action='store_true')
    parser.add_argument('--known-names-file',help='optional authorized local UTF-8 name dictionary; never print')
    parser.add_argument('--review-times',help='optional new local JSON containing categories and intervals only')
    a=parser.parse_args()
    try:
        src=Path(a.source).resolve(strict=True); dest=Path(a.output)
        if not src.is_file() or src.suffix.lower()!='.wav' or dest.suffix.lower()!='.wav' or dest.exists():
            raise ValueError('requires local input and new WAV output')
        duration=wav_duration(src)
        times=Path(a.review_times) if a.review_times else None
        if times and (times.exists() or times.resolve()==dest.resolve()):
            raise ValueError('review file not a new separate path')
        linux_guard = sys.platform.startswith('linux')
        if a.linux_no_network and not linux_guard:
            raise ValueError('Linux network guard is unavailable on this OS')
        if linux_guard:
            linux_no_network()
            try:
                forbidden=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
            except PermissionError:
                pass
            else:
                forbidden.close()
                raise RuntimeError('network guard verification failed')
        names=set()
        if a.known_names_file:
            names={compact(s) for s in Path(a.known_names_file).read_text(encoding='utf-8').splitlines() if s.strip()}
        groups=transcribe(src,a.model_dir,a.lang)
        hits=[(k,max(0,s),min(duration,e)) for k,s,e in collect_ranges(groups,names) if s<duration and min(duration,e)>max(0,s)]
        if not any(groups) or not hits:
            print(json.dumps({'state':'BLOCKED_REVIEW_REQUIRED','reason':'NO_CANDIDATES_DETECTED','word_count':sum(map(len,groups))}))
            return 3
        if any(k.startswith('ambiguous_') for k,_,_ in hits):
            print(json.dumps({'state':'BLOCKED_REVIEW_REQUIRED','reason':'INCOMPLETE_SENSITIVE_SEQUENCE','word_count':sum(map(len,groups))}))
            return 4
        specs=[{'label':k,'start_ms':s,'end_ms':e,'pad_before_ms':160,'pad_after_ms':200} for k,s,e in hits]
        result=apply_wav(src,dest,{'ranges':specs},require_review=False)
        if times:
            with times.open('x',encoding='utf-8') as f:json.dump({'state':'REVIEW_REQUIRED','ranges':specs},f)
        print(json.dumps({**result,'detected_types':sorted({k for k,_,_ in hits}),
                          'network_guard':'linux_no_new_sockets' if linux_guard else 'local_model_only_os_isolation_unverified'}))
        return 0
    except (ValueError,OSError,KeyError,TypeError,RuntimeError,ImportError,wave.Error):
        # Error text from external libraries can contain user filenames or recognized material.
        print('BLOCKED: local audio preview prerequisites failed.',file=sys.stderr)
        return 2
if __name__=='__main__':
    sys.exit(main())
