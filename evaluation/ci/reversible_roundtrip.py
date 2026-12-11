"""Deterministic corpus, random tokens: 100 new end-to-end encrypted file pairs."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

SCRIPT=Path(__file__).resolve().parents[2]/'scripts'/'reversible_file.py'

def main():
    with tempfile.TemporaryDirectory(prefix='synthetic-privacy-') as tmp:
        root=Path(tmp)
        restore_cfg=root/'restore-only'
        mask_cfg=root/'mask-only'
        def run(config,*args,expected=0):
            p=subprocess.run([sys.executable,str(SCRIPT),*map(str,args)],capture_output=True,
                             env={**os.environ,'XDG_CONFIG_HOME':str(config)},timeout=30)
            assert p.returncode==expected,p.returncode
            return p.stdout+p.stderr
        run(restore_cfg,'setup-local-keys')
        public=mask_cfg/'financial-privacy'
        public.mkdir(mode=0o700,parents=True)
        shutil.copyfile(restore_cfg/'financial-privacy'/'recipient.agepub',public/'recipient.agepub')
        assert list(public.iterdir())==[public/'recipient.agepub']

        def scenario(i):
            suffix=('.txt','.md','.csv','.tsv','.json','.jsonl')[i%6]
            mark=f'QZROUNDTRIP{i:04d}ZTQ'
            value={
              '.txt':f'계좌번호: {mark}\r\n하늘이가 직접 왔다.\r\n',
              '.md':f'# 합성 기록\n\n고객명: {mark}\n',
              '.csv':f'성명,계좌번호,비고\r\n합성고객,{mark},"메모, 내부\n{mark}"\r\n',
              '.tsv':f'성명\t계좌번호\n합성고객\t{mark}\n',
              '.json':json.dumps({'계좌번호':mark,'unknown-'+mark:{'a':[12,False,mark]}},ensure_ascii=False,indent=2),
              '.jsonl':json.dumps({'계좌번호':mark},ensure_ascii=False)+'\n'+json.dumps({'비고':mark},ensure_ascii=False)+'\n',
            }[suffix].encode('utf-8')
            source=(root/f'case-{i}')/('same-name'+suffix)
            source.parent.mkdir();source.write_bytes(value)
            output=source.parent/'job'
            trace=run(mask_cfg,'mask',source,'--output-dir',output)
            report=json.loads(trace)
            assert report['mapping_location']=='PRIVATE_VAULT'
            enc=public/'mappings'/report['mapping']
            assert {f.name for f in output.iterdir()}=={'masked'+suffix}
            masked=output/('masked'+suffix)
            incoming=masked.read_bytes()
            assert mark.encode() not in trace+incoming+enc.read_bytes()
            dest=source.parent/('restored'+suffix)
            denied=run(mask_cfg,'restore',masked,enc,'--output',dest,'--confirm-local-restore',expected=2)
            assert not dest.exists()
            receipt=run(restore_cfg,'restore',masked,enc,'--output',dest,'--confirm-local-restore')
            assert mark.encode() not in receipt+denied and dest.read_bytes()==value
            return hashlib.sha256(value).hexdigest(),hashlib.sha256(enc.read_bytes()).hexdigest()

        with ThreadPoolExecutor(max_workers=8) as pool:
            pairs=list(pool.map(scenario,range(100)))
        assert len({a for a,_ in pairs})==len({b for _,b in pairs})==100
        print(json.dumps({'synthetic_file_pairs':100,'exact_byte_roundtrips':100,
                          'mask_only_restore_blocked':100,'raw_value_matches_in_mask_mapping_or_receipts':0,
                          'network_provider_used':False}))

if __name__ == '__main__':
    main()
