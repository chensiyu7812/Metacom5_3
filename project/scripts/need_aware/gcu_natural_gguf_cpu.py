"""Existing GGUF CPU fallback for unattempted fixed inputs only; no extra pilots."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request

def dump(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')

def file_sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(8*1024*1024),b''):h.update(b)
    return h.hexdigest()

def run(root,binary,model):
    prior=json.loads((root/'generation/GENERATION_SUMMARY.json').read_text())
    if prior['attempted']!=2 or prior['completed']!=2:raise ValueError('Exactly two completed pilot attempts required')
    seconds=int(7200-prior['wall_seconds']-300)
    if seconds<600:raise RuntimeError('Insufficient remaining CPU budget')
    out=root/'generation'; started=time.monotonic();deadline=started+seconds
    if (out/'Q4_RUNTIME.json').exists():raise ValueError('No reruns')
    def timeout(*args):raise TimeoutError('Cumulative CPU wall cap')
    signal.signal(signal.SIGALRM,timeout);signal.alarm(seconds)
    rows=[json.loads(x) for x in (root/'INPUTS12.private.jsonl').read_text().splitlines()]
    freeze=json.loads((root/'INPUT_FREEZE.json').read_text())
    if file_sha(root/'INPUTS12.private.jsonl')!=freeze['input_sha256']:raise ValueError('Changed fixed inputs')
    weights_sha=file_sha(model);binary_sha=file_sha(binary)
    with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    url=f'http://127.0.0.1:{port}'
    env=dict(os.environ,CUDA_VISIBLE_DEVICES='',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
    cmd=[str(binary),'-m',str(model),'--device','none','--gpu-layers','0',
         '--host','127.0.0.1','--port',str(port),'--threads','6','--threads-batch','6',
         '--ctx-size','4096','--parallel','1','--batch-size','512','--ubatch-size','128',
         '--no-warmup','--no-context-shift','--poll','0','--reasoning-budget','0',
         '--chat-template-kwargs','{"enable_thinking":false}']
    log=(root/'llama_cpu.log').open('x');proc=subprocess.Popen(cmd,env=env,stdout=log,stderr=log,start_new_session=True)
    def kill():
        try:os.killpg(proc.pid,signal.SIGKILL)
        except ProcessLookupError:pass
    watchdog=threading.Timer(max(1,deadline-time.monotonic()),kill);watchdog.daemon=True;watchdog.start()
    completed=[];error=None
    def post(endpoint,data):
        req=urllib.request.Request(url+endpoint,data=json.dumps(data).encode(),headers={'Content-Type':'application/json'})
        return urllib.request.urlopen(req,timeout=max(1,deadline-time.monotonic()))
    try:
        while True:
            if proc.poll() is not None:raise RuntimeError('Local llama-server exited during load')
            try:
                with urllib.request.urlopen(url+'/health',timeout=2) as r:
                    if r.status==200:break
            except (urllib.error.URLError,TimeoutError):pass
            if time.monotonic()-started>300:raise TimeoutError('Local model load exceeded 300 s')
            time.sleep(1)
        dump(out/'Q4_RUNTIME.json',dict(model_path=str(model),model_sha256=weights_sha,
            binary_sha256=binary_sha,command=cmd,device='CPU',threads=6,gpu_layers=0,
            warmup=False,external_model_api=False,remaining_wall_cap_seconds=seconds,
            load_and_hash_seconds=time.monotonic()-started,model_switch_after_two_counted_pilot_inputs=True))
        print(json.dumps({'event':'Q4_CPU_READY','seconds':time.monotonic()-started}),flush=True)
        for i,row in enumerate(rows[2:],3):
            if time.monotonic()>deadline-90:break
            if (out/f'{i:02d}.STARTED.json').exists():raise ValueError('Refusing duplicate attempt')
            with post('/apply-template',{'messages':row['messages']}) as r:prompt=json.load(r)['prompt']
            with post('/tokenize',{'content':prompt,'add_special':True}) as r:prompt_tokens=len(json.load(r)['tokens'])
            if prompt_tokens+1024>4096:raise ValueError('No silent prompt truncation')
            payload=dict(prompt=prompt,n_predict=1024,temperature=0,top_k=1,top_p=1,min_p=0,
                         seed=20261206,repeat_penalty=1.0,stream=True,return_tokens=True,cache_prompt=False)
            dump(out/f'{i:02d}.REQUEST.private.json',payload)
            dump(out/f'{i:02d}.STARTED.json',dict(ordinal=i,task_id=row['task_id'],prompt_tokens=prompt_tokens,model='Qwen3.5-27B-Q4_K_M'))
            t=time.monotonic();parts=[];tokens=[];final={}
            with (out/f'{i:02d}.SSE.private.jsonl').open('x') as raw,post('/completion',payload) as response:
                for line in response:
                    if not line.startswith(b'data: '):continue
                    data=json.loads(line[6:]);raw.write(json.dumps(data,ensure_ascii=False)+'\n');raw.flush()
                    parts.append(data.get('content',''));tokens.extend(data.get('tokens',[]))
                    if len(parts)%32==0:dump(out/f'{i:02d}.PROGRESS.private.json',dict(new_tokens=len(tokens),seconds=time.monotonic()-t,text=''.join(parts)))
                    if data.get('stop'):final=data
            if not final:raise RuntimeError('Incomplete local stream; no retry')
            text=''.join(parts);n=final.get('tokens_predicted',final.get('timings',{}).get('predicted_n',len(tokens)))
            if n>1024:raise RuntimeError('New-token cap exceeded')
            try:
                parsed=json.loads(text);valid=isinstance(parsed,dict) and set(parsed)=={'claims','relations'}
            except ValueError:parsed=None;valid=False
            result=dict(ordinal=i,task_id=row['task_id'],model='Qwen3.5-27B-Q4_K_M',
                        prompt_tokens=prompt_tokens,new_tokens=n,seconds=time.monotonic()-t,
                        finish=final.get('stop_type','unknown'),format_valid=valid,text=text,
                        token_ids=tokens,parsed=parsed,timings=final.get('timings',{}))
            dump(out/f'{i:02d}.OUTPUT.private.json',result);completed.append(result)
            print(json.dumps({k:result[k] for k in ['ordinal','new_tokens','seconds','finish','format_valid']}),flush=True)
    except Exception as e:
        error=type(e).__name__+': '+str(e);print(error,flush=True)
    finally:
        signal.alarm(0);watchdog.cancel()
        try:os.killpg(proc.pid,signal.SIGTERM);proc.wait(timeout=5)
        except (ProcessLookupError,subprocess.TimeoutExpired):kill();proc.wait()
        log.close()
        dump(out/'Q4_SUMMARY.json',dict(planned=10,completed=len(completed),
            attempted=sum((out/f'{i:02d}.STARTED.json').exists() for i in range(3,13)),
            wall_seconds=time.monotonic()-started,generation_seconds=sum(x['seconds'] for x in completed),
            new_tokens=sum(x['new_tokens'] for x in completed),error=error,retries=0,
            prior_cpu_wall_seconds=prior['wall_seconds'],total_cpu_model_wall_seconds=prior['wall_seconds']+time.monotonic()-started))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True)
    p.add_argument('--binary',type=Path,required=True);p.add_argument('--model',type=Path,required=True)
    a=p.parse_args();run(a.root,a.binary,a.model)
