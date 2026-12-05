"""One attempt per frozen input, offline CPU generation, retained raw output.

The first two are the actual pilot. Pause before the other ten. No benchmarks,
warm-up generations, retries, oracle input or automatic prompt repair.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import time

def write(p, obj):
    p.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')

def run(root, model_path, threads):
    os.environ.update(CUDA_VISIBLE_DEVICES='', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                     HF_DATASETS_OFFLINE='1', TOKENIZERS_PARALLELISM='false',
                     OMP_NUM_THREADS=str(threads), MKL_NUM_THREADS=str(threads))
    started=time.monotonic()
    # Conservatively count loading and pilot waiting, reserve >= 600 s for NLI.
    signal.alarm(6600)
    deadline=started+6590
    out=root/'generation'; out.mkdir(exist_ok=False)
    inputs=root/'INPUTS12.private.jsonl'
    freeze=json.loads((root/'INPUT_FREEZE.json').read_text())
    if hashlib.sha256(inputs.read_bytes()).hexdigest()!=freeze['input_sha256']:
        raise ValueError('Input freeze changed')
    rows=[json.loads(x) for x in inputs.read_text().splitlines()]
    if len(rows)!=12: raise ValueError('Exactly twelve fixed inputs')
    import torch
    import transformers
    from transformers import AutoTokenizer, AutoModelForCausalLM, StoppingCriteria, StoppingCriteriaList
    torch.set_num_threads(threads); torch.set_num_interop_threads(1); torch.manual_seed(20261206)
    if hasattr(os,'sched_getaffinity'):
        cores=sorted(os.sched_getaffinity(0))[:threads]; os.sched_setaffinity(0,cores)
    else: cores=[]
    tokenizer=AutoTokenizer.from_pretrained(model_path,local_files_only=True,trust_remote_code=False)
    model=AutoModelForCausalLM.from_pretrained(model_path,local_files_only=True,trust_remote_code=False,
                                            dtype=torch.float32,attn_implementation='sdpa')
    model.to('cpu'); model.eval()
    if any(p.device.type!='cpu' for p in model.parameters()): raise RuntimeError('Non-CPU tensor')
    write(out/'RUNTIME.json',dict(model_path=str(model_path),device='cpu',dtype='float32',threads=threads,
        affinity=cores,torch=torch.__version__,transformers=transformers.__version__,
        load_seconds=time.monotonic()-started,max_new_tokens=1024,do_sample=False,seed=20261206,
        total_generator_wall_seconds_cap=6600))
    print(json.dumps({'event':'MODEL_LOADED','seconds':time.monotonic()-started}),flush=True)
    results=[]
    for i,row in enumerate(rows):
        if i==2:
            write(out/'PILOT_COMPLETE.json',dict(completed=2,wall_seconds=time.monotonic()-started,
                calls=[{k:r[k] for k in ['ordinal','seconds','new_tokens','finish','format_valid']} for r in results]))
            print(json.dumps({'event':'PILOT_COMPLETE','counted_calls':2}),flush=True)
            while not (root/'CONTINUE_AFTER_PILOT').exists() and not (root/'STOP_AFTER_PILOT').exists():
                if time.monotonic()>deadline: break
                time.sleep(1)
            if (root/'STOP_AFTER_PILOT').exists() or time.monotonic()>deadline: break
        if time.monotonic()>deadline-60: break
        encoded=tokenizer.apply_chat_template(row['messages'],add_generation_prompt=True,return_tensors='pt',return_dict=True)
        prompt_tokens=encoded['input_ids'].shape[-1]
        if prompt_tokens+1024>4096: raise ValueError('Would exceed fixed context; no truncation permitted')
        # Reserve identity before inference; a failure still consumes its attempt.
        write(out/f'{i+1:02d}.STARTED.json',dict(ordinal=i+1,task_id=row['task_id'],prompt_tokens=prompt_tokens))
        call_start=time.monotonic()
        class Limit(StoppingCriteria):
            def __call__(self,input_ids,scores,**kwargs):
                n=input_ids.shape[-1]-prompt_tokens
                if n%64==0:
                    partial=input_ids[0,prompt_tokens:].tolist()
                    write(out/f'{i+1:02d}.PROGRESS.private.json',dict(new_tokens=n,
                        seconds=time.monotonic()-call_start,token_ids=partial,
                        text=tokenizer.decode(partial,skip_special_tokens=True)))
                return time.monotonic()>=deadline
        with torch.inference_mode():
            ids=model.generate(**encoded,max_new_tokens=1024,do_sample=False,use_cache=True,
                pad_token_id=tokenizer.eos_token_id,stopping_criteria=StoppingCriteriaList([Limit()]))
        new=ids[0,prompt_tokens:].tolist(); text=tokenizer.decode(new,skip_special_tokens=True)
        elapsed=time.monotonic()-call_start
        try:
            parsed=json.loads(text); valid=isinstance(parsed,dict) and set(parsed)=={'claims','relations'}
        except json.JSONDecodeError:
            parsed=None; valid=False
        finish='deadline' if time.monotonic()>=deadline else ('length' if len(new)>=1024 else 'eos')
        result=dict(ordinal=i+1,task_id=row['task_id'],prompt_tokens=prompt_tokens,new_tokens=len(new),
                    seconds=elapsed,finish=finish,format_valid=valid,text=text,token_ids=new,parsed=parsed)
        write(out/f'{i+1:02d}.OUTPUT.private.json',result); results.append(result)
        print(json.dumps({k:result[k] for k in ['ordinal','seconds','prompt_tokens','new_tokens','finish','format_valid']}),flush=True)
    write(out/'GENERATION_SUMMARY.json',dict(planned=12,attempted=len(list(out.glob('*.STARTED.json'))),
        completed=len(results),wall_seconds=time.monotonic()-started,
        generation_seconds=sum(r['seconds'] for r in results),new_tokens=sum(r['new_tokens'] for r in results),
        model_calls=len(results),retries=0,uncompleted=12-len(results)))
    signal.alarm(0)

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--root',type=Path,required=True)
    p.add_argument('--model',type=Path,required=True); p.add_argument('--threads',type=int,default=6)
    a=p.parse_args(); run(a.root,a.model,a.threads)
