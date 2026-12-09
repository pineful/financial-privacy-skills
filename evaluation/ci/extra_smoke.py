"""Synthetic OCR, external rule bridge, and real local ASR entry-point checks."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

repo = Path(__file__).resolve().parents[2]
models = Path(os.environ["PRIVACY_DEPS"]) / "model"
fixtures = Path(__file__).resolve().parent / "fixtures" / "asr"
WAVS = {
    'phone': 'ed86ddd2d9992e764a70e8f3487fe33a46eb1374ccbef96218ed68c1b4debd5c',
    'ordinary': '45506b249183915ab436a9909c0c8c9901ee76d5814ebd5052acc846beb867a7',
    'name': '777834c15d9911a82b987b524507b79a0481d0a4cb2b1e80817eac5ce84ce0a5',
}

def run(name, args):
    return subprocess.run([sys.executable, str(repo/"scripts"/name), *map(str,args)],
                          capture_output=True, timeout=120)

def need(expr, message):
    if not expr:
        raise SystemExit("FAIL: " + message)

with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp)
    names=p/'names.txt';names.write_text('Marigold Zephyr\n',encoding='utf-8')
    for kind, checksum in WAVS.items():
        source=p/f'{kind}.wav';dest=p/f'{kind}-masked.wav'
        wav=gzip.decompress((fixtures/f'{kind}.wav.gz').read_bytes())
        need(hashlib.sha256(wav).hexdigest()==checksum,f'{kind}: synthetic WAV mismatch')
        source.write_bytes(wav)
        args=[source,dest,'--model-dir',models,'--lang','en','--linux-no-network']
        if kind=='name':args+=['--known-names-file',names]
        q=run('audio_auto.py',args)
        need(bool(q.stdout),f'{kind}: no ASR receipt (exit {q.returncode})')
        j=json.loads(q.stdout)
        if kind=='ordinary':
            need(q.returncode==3 and j["reason"]=="NO_CANDIDATES_DETECTED" and not dest.exists(),f"{kind}: ASR no-match fixture did not hold (exit {q.returncode})")
        else:
            need(q.returncode==0 and kind in j["detected_types"] and dest.is_file()
                 and j["network_guard"]=="linux_no_new_sockets",f"{kind}: expected reviewed ASR preview not produced (exit {q.returncode})")
    raw=p/'rules.txt';out=p/'rules-masked.txt'
    synthetic="4111-1111-1111-1111"
    raw.write_text(f'합성 카드번호 {synthetic}와 상담 고객입니다.\n',encoding='utf-8')
    q=run('ko_text_review.py',[raw,'--preview',out,'--maskingtape-rules'])
    need(q.returncode==0 and out.is_file() and synthetic not in out.read_text(encoding="utf-8")
         and '상담 고객' in out.read_text(encoding="utf-8"),'local masking bridge did not remove the canonical synthetic number')
print('PASS: local ASR 3 cases and MaskingTape synthetic rule bridge')
