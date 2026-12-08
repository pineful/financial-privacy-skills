"""Synthetic OCR, external rule bridge, and real local ASR entry-point checks."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

repo = Path(__file__).resolve().parents[2]
models = Path(os.environ["PRIVACY_DEPS"]) / "model"

def run(name, args):
    return subprocess.run([sys.executable, str(repo/"scripts"/name), *map(str,args)],
                          capture_output=True, timeout=120)

def need(expr, message):
    if not expr:
        raise SystemExit("FAIL: " + message)

with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp)
    files=[
        ('phone','For verification the phone number is zero one zero zero zero one two nine eight seven six. Please continue the meeting.','slt'),
        ('ordinary','Hello everyone today we review customer support response and the holiday schedule.','kal'),
        ('name','My name is Marigold Zephyr. We will continue with the agenda.','slt')]
    names=p/'names.txt';names.write_text('Marigold Zephyr\n')
    for kind, sentence, voice in files:
        source=p/f'{kind}.wav';dest=p/f'{kind}-masked.wav'
        subprocess.run(['ffmpeg','-nostdin','-loglevel','error','-f','lavfi','-i',
                        f'flite=text={sentence}:voice={voice}','-ar','16000','-ac','1',str(source)],
                       check=True,timeout=90)
        args=[source,dest,'--model-dir',models,'--lang','en','--linux-no-network']
        if kind=='name':args+=['--known-names-file',names]
        q=run('audio_auto.py',args)
        need(bool(q.stdout),f'{kind}: no ASR receipt (exit {q.returncode})')
        j=json.loads(q.stdout)
        if kind=='ordinary':
            need(q.returncode==3 and j["reason"]=="NO_CANDIDATES_DETECTED" and not dest.exists(),"ASR ordinary speech not held")
        else:
            need(q.returncode==0 and kind in j["detected_types"] and dest.is_file()
                 and j["network_guard"]=="linux_no_new_sockets","local ASR did not create the expected reviewed preview")
    raw=p/'rules.txt';out=p/'rules-masked.txt'
    synthetic="4111-1111-1111-1111"
    raw.write_text(f'합성 카드번호 {synthetic}와 상담 고객입니다.\n')
    q=run('ko_text_review.py',[raw,'--preview',out,'--maskingtape-rules'])
    need(q.returncode==0 and out.is_file() and synthetic not in out.read_text()
         and '상담 고객' in out.read_text(),'local masking bridge did not remove the canonical synthetic number')
print('PASS: local ASR 3 cases and MaskingTape synthetic rule bridge')
