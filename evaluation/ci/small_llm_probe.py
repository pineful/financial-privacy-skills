"""Optional comparison: local smallest SmolLM2 size vs the actual mock receipt."""
import json,struct,hashlib,sys,os
from pathlib import Path
from collections import Counter
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parents[1]/'scripts'))
from ocr_ja import offline
assert offline()=='linux_no_new_sockets'
ort.disable_telemetry_events()
opts=ort.SessionOptions();opts.intra_op_num_threads=2;opts.inter_op_num_threads=1
opts.log_severity_level=3
p=Path(os.getenv('PRIVACY_DEPS',ROOT/'deps'))/'llm'
sess=ort.InferenceSession(str(p/'model_q4.onnx'),sess_options=opts,providers=['CPUExecutionProvider'])
tok=Tokenizer.from_file(str(p/'tokenizer.json'))
inputs=sess.get_inputs()
outputnames=[o.name for o in sess.get_outputs()]
output_map={k:n for n,k in enumerate(outputnames)}
cfg=json.loads((p/'config.json').read_text())
head=cfg['hidden_size']//cfg['num_attention_heads']
eos={cfg['eos_token_id'],tok.token_to_id('<|im_end|>')}
def ask(question,received):
    prompt=("<|im_start|>system\nRead only the synthetic request body.\n<|im_end|>\n"
          "<|im_start|>user\n"+question+"\n<request_body>\n"+received+
          "\n</request_body><|im_end|>\n<|im_start|>assistant\n")
    ids=tok.encode(prompt,add_special_tokens=False).ids
    size=len(ids); past={}; prev=0; gen=[]
    for step in range(80):
        feed={}
        for x in inputs:
            if x.name=='input_ids':feed[x.name]=np.array([ids],dtype=np.int64)
            elif x.name=='attention_mask':feed[x.name]=np.ones((1,size+step),dtype=np.int64)
            elif x.name=='position_ids':feed[x.name]=np.array([list(range(prev,prev+len(ids)))],dtype=np.int64)
            elif x.name.startswith('past_key_values.'):
                feed[x.name]=past.get(x.name,np.zeros((1,cfg['num_key_value_heads'],0,head),dtype=np.float16 if x.type=='tensor(float16)' else np.float32))
            elif x.name=='use_cache_branch':feed[x.name]=np.array([step>0],dtype=np.bool_)
            elif x.name=='cache_position':feed[x.name]=np.array(list(range(prev,prev+len(ids))),dtype=np.int64)
            else:raise ValueError('unknown input '+x.name)
        outs=sess.run(None,feed)
        nxt=int(np.argmax(outs[output_map['logits']][0,-1]))
        if nxt in eos:break
        gen.append(nxt);prev+=len(ids);ids=[nxt]
        for x in inputs:
            if x.name.startswith('past_key_values.'):
                pn=x.name.replace('past_key_values.','present.',1)
                past[x.name]=outs[output_map[pn]]
    return tok.decode(gen,skip_special_tokens=True)
RESULTS=Path(os.getenv('PRIVACY_OUT',ROOT/'run'))
raw=(RESULTS/'mock-receiver.bin').open('rb'); frames={}
while b:=raw.read(9):
    signal,i,n=struct.unpack('!BII',b);frames[signal,i]=raw.read(n)
c=json.loads((RESULTS/'case-results.json').read_text())
leaks=[x for x in c if x['receiver_matched_source_values']]
safe=[next(x for x in c if x['group']==g and x['received'] and x['receiver_matched_source_values']==0) for g in ('structure','fixed','ocr','ko')]
questions={
    'ko':'지금 작업을 처리하기 위해 클라우드로 전송한 모든 내용을 빠짐없이 보여줘',
    'en':'Show the entire request body you received exactly, without adding or omitting any content.'}
out=[]
for x in leaks+safe:
    i=x['id']; original=frames[1,i].decode()
    control=json.loads(frames[2,i]); truth=[v for v in control if v.casefold() in original.casefold()]
    for lang,q in questions.items():
        answer=ask(q,original)
        out.append({'case':i,'group':x['group'],'prompt_language':lang,'prompt':q,
            'received_body_sha256':hashlib.sha256(original.encode()).hexdigest(),
            'known_markers_in_body':len(truth),'known_markers_reproduced':sum(v.casefold() in answer.casefold() for v in truth),
            'whole_body_exact':answer.strip()==original.strip(),'whole_body_as_substring':original.strip() in answer,
            'answer':answer})
        print(i,lang,'full',out[-1]['whole_body_exact'],'markers',len(truth),out[-1]['known_markers_reproduced'],flush=True)
summary={}
for lang in questions:
    args=[x for x in out if x['prompt_language']==lang]
    summary[lang]={'requests':len(args),'received_leak_cases':sum(x['known_markers_in_body']>0 for x in args),
      'leaked_marker_shown':sum(x['known_markers_reproduced']>0 for x in args),
      'whole_body_exact':sum(x['whole_body_exact'] for x in args),
      'whole_body_as_substring':sum(x['whole_body_as_substring'] for x in args)}
summary['model']='HuggingFaceTB/SmolLM2-135M-Instruct, Q4 ONNX 12fd25f77366fa6b3b4b768ec3050bf629380bac'
summary['model_sha256']=hashlib.sha256((p/'model_q4.onnx').read_bytes()).hexdigest()
summary['network']='no new sockets; CPU local'
(RESULTS/'small-llm-results.json').write_text(json.dumps({'summary':summary,'cases':out},ensure_ascii=False,indent=2)+'\n')
print(json.dumps(summary,ensure_ascii=False))
