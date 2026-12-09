"""Synthetic OCR, external rule bridge, and real local ASR entry-point checks."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import wave

repo = Path(__file__).resolve().parents[2]
models = Path(os.environ["PRIVACY_DEPS"]) / "model"
fixtures = Path(__file__).resolve().parent / "fixtures" / "asr"
WAVS = {
    'phone': 'ed86ddd2d9992e764a70e8f3487fe33a46eb1374ccbef96218ed68c1b4debd5c',
    'ordinary': '45506b249183915ab436a9909c0c8c9901ee76d5814ebd5052acc846beb867a7',
    'name': '777834c15d9911a82b987b524507b79a0481d0a4cb2b1e80817eac5ce84ce0a5',
}

def run(name, args, env=None):
    return subprocess.run([sys.executable, str(repo/"scripts"/name), *map(str,args)],
                          capture_output=True, timeout=120, env=env)

def need(expr, message):
    if not expr:
        raise SystemExit("FAIL: " + message)

with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp)
    names=p/'names.txt';names.write_text('Marigold Zephyr\n',encoding='utf-8')
    # Default selects the runner's normal backend. Force oneDNN as well so
    # an Intel/MKL runner cannot hide the original thread-ceiling regression.
    for backend in ('default', 'onednn'):
        asr_env={**os.environ, 'OMP_THREAD_LIMIT':'1'}
        asr_env.pop('CT2_USE_MKL',None)
        if backend=='onednn':
            asr_env['CT2_USE_MKL']='0'
        for kind, checksum in WAVS.items():
            source=p/f'{kind}.wav';dest=p/f'{kind}-{backend}-masked.wav'
            wav=gzip.decompress((fixtures/f'{kind}.wav.gz').read_bytes())
            need(hashlib.sha256(wav).hexdigest()==checksum,f'{kind}: synthetic WAV mismatch')
            source.write_bytes(wav)
            args=[source,dest,'--model-dir',models,'--lang','en','--linux-no-network']
            if kind=='name':args+=['--known-names-file',names]
            times=p/f'{kind}-{backend}.json'
            args+=['--review-times',times]
            q=run('audio_auto.py',args,env=asr_env)
            need(bool(q.stdout),f'{kind}: no ASR receipt (exit {q.returncode})')
            try:
                j=json.loads(q.stdout)
            except (ValueError, UnicodeError):
                raise SystemExit(f'FAIL: {kind}: invalid ASR receipt (exit {q.returncode})') from None
            if not isinstance(j,dict):
                raise SystemExit(f'FAIL: {kind}: unexpected ASR receipt shape')
            safe_reasons={'NO_CANDIDATES_DETECTED','INCOMPLETE_SENSITIVE_SEQUENCE'}
            reason=j.get('reason')
            safe_reason=reason if isinstance(reason,str) and reason in safe_reasons else 'unavailable'
            count=j.get('word_count')
            safe_count=count if type(count) is int and 0<=count<=10000 else 'unavailable'
            detail=f'backend={backend}, exit {q.returncode}, reason={safe_reason}, words={safe_count}'
            if kind=='ordinary':
                need(q.returncode==3 and j.get("reason")=="NO_CANDIDATES_DETECTED" and not dest.exists() and not times.exists(),f"{kind}: ASR no-match fixture did not hold ({detail})")
            else:
                need(q.returncode==0 and kind in (j.get("detected_types") or []) and dest.is_file() and j.get("state")=="REVIEW_REQUIRED"
                     and j.get("network_guard")=="linux_no_new_sockets",f"{kind}: expected reviewed ASR preview not produced ({detail})")
                spans=json.loads(times.read_text(encoding='utf-8'))['ranges']
                # Verify at least the interior of the spoken synthetic secret was
                # actually overwritten; a correct label alone is not enough.
                anchors={'phone':(2600,4650),'name':(1100,1680)}
                lo,hi=anchors[kind]
                need(any(r.get('label')==kind and
                         r['start_ms']-r['pad_before_ms']<=lo<=hi<=r['end_ms']+r['pad_after_ms']
                         for r in spans),f'{kind}: protected speech interval not covered ({backend})')
                with wave.open(str(source),'rb') as original, wave.open(str(dest),'rb') as masked:
                    need(original.getparams()==masked.getparams(),f'{kind}: preview changed WAV layout')
                    before=original.readframes(original.getnframes())
                    after=masked.readframes(masked.getnframes())
                    width=original.getnchannels()*original.getsampwidth()
                    rate=original.getframerate()
                    left,right=(n*rate//1000*width for n in (lo,hi))
                need(before[:width*rate//4]==after[:width*rate//4] and
                     before[left:right]!=after[left:right],f'{kind}: incorrect PCM preview ({backend})')
    raw=p/'rules.txt';out=p/'rules-masked.txt'
    synthetic="4111-1111-1111-1111"
    raw.write_text(f'합성 카드번호 {synthetic}와 상담 고객입니다.\n',encoding='utf-8')
    q=run('ko_text_review.py',[raw,'--preview',out,'--maskingtape-rules'])
    need(q.returncode==0 and out.is_file() and synthetic not in out.read_text(encoding="utf-8")
         and '상담 고객' in out.read_text(encoding="utf-8"),'local masking bridge did not remove the canonical synthetic number')
print('PASS: local ASR 3 cases on default and forced oneDNN and MaskingTape synthetic rule bridge')
