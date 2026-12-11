#!/usr/bin/env python3
"""Scan all qualified visible prefixes for review candidates; keywords never assign gold."""
import argparse,json,re
from pathlib import Path
from collections import Counter,defaultdict
from metacom_pm.need_aware.adaptive_v1_data.artifacts import readl,put,digest,file_sha

PATTERNS={
'emotion':r"\b(?:i(?:'m| am| feel| felt| have been)|feeling)\b.{0,65}\b(?:sad|angry|anxious|afraid|scared|lonely|overwhelmed|frustrated|worried|happy|guilty|ashamed|upset|nervous)\b",
'appraisal':r"\b(?:i (?:think|believe|blame|feel like)|makes? me feel|i'm a failure|not good enough|unfair|worthless)\b",
'need':r"\b(?:just (?:listen|vent|talk)|need (?:someone|somebody|support)|don't (?:want|need) advice|help me understand|rather than (?:advice|solutions)|feel understood)\b",
'correction':r"\b(?:i (?:meant|mean)|that's not|that is not|you misunderstood|not what i|actually|incorrect|correction)\b",
'change':r"\b(?:used to|no longer|now i|changed my|previously|last (?:week|month|year)|not anymore|any more)\b",
'withdrawal':r"\b(?:forget (?:that|what|my)|don't remember|do not remember|don't want (?:to|you)|stop (?:asking|suggesting|using)|never mind|nevermind|cancel)\b",
'conflict':r"\b(?:conflicting|contradict|not sure|confused|can't decide|cannot decide|on the other hand)\b",
'condition':r"\b(?:only have|can't afford|cannot afford|budget|no time|minutes|allergic|can't drive|cannot drive|not allowed|instead of|rather than)\b",
'feedback':r"\b(?:that (?:helps|helped|doesn't help|does not help)|i (?:tried|did) (?:that|it|what)|i (?:agree|disagree)|your (?:advice|suggestion|answer)|thank you but|thanks but)\b"}


def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--naa',type=Path,required=True);p.add_argument('--protected',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();n=a.naa;old=n/'20261211/nac_integration_learning_a';A=n/'20261207/nac_a_v1'
 forbidden=set(json.loads(a.protected.read_text()));allocated=readl(A/'data_m1ab_dev_support/family_split.jsonl');by_sid={sid:r for r in allocated for sid in r['connected_ids']};forbidden|={r['family_id'] for r in allocated if r['split']!='fit'}
 idx=readl(A/'data_m1ab_dev_support/source_index.private.jsonl');wfidx={r['original_locator']['json_array_index']:r for r in idx if r['dataset']=='WildFeedback'};links=readl(old/'source_scan_r1/wildfeedback_links.private.jsonl');groups=defaultdict(set)
 originals=readl(A/'recovered_sources_m1b_v3/wildfeedback_original_source_index.private.jsonl');exposed={str(r['original_idx']) for r in originals if r['exposure'] in {'previously_exposed_development','prior_screening_contact'}}
 for l in links:
  fam=wfidx[l['preference_row_index']]['family_id']
  for oid in l['original_idx']:groups[oid].add(fam)
  if set(l['original_idx'])&exposed:forbidden.add(fam)
 while True:
  before=len(forbidden)
  for fs in groups.values():
   if fs&forbidden:forbidden|=fs
  if len(forbidden)==before:break
 records=[];counts=Counter();candidates=[];seen=set()
 def add(source,sid,family,cutoff,messages,origin,situation):
  if family in forbidden:return
  counts[source+':visible_prefixes']+=1
  if not messages or messages[-1]['role']!='user':return
  sig=digest([family,messages]);
  if sig in seen:return
  seen.add(sig);last=messages[-1]['content'];tags=[k for k,rx in PATTERNS.items() if re.search(rx,last,re.I|re.S)]
  for tag in tags:counts[source+':'+tag]+=1
  if not tags:return
  r=dict(source=source,source_id=sid,family_id=family,cutoff=cutoff,messages=messages,origin_identity=origin,situation=situation,observation_sha256=sig,tags=tags,chars=sum(len(m['content']) for m in messages),review_status='candidate_only_not_gold')
  records.append(r);candidates.append({k:v for k,v in r.items() if k!='messages'})
 for r in readl(old/'for_b_native_supply_r1/visible_prefixes.private.jsonl'):
  add(r['source'],r['source_id'],r['family_id'],r['cutoff'],r['messages'],'natural_user_with_external_model','external')
 for r in readl(A/'inventory_m0/esconv_train.private.jsonl'):
  alloc=by_sid.get(r['source_id'])
  if not alloc or alloc['split']!='fit':continue
  prefix=[]
  for i,m in enumerate(r['dialog']):
   prefix.append(dict(role='user' if m['speaker']=='seeker' else 'assistant',content=m['content']))
   if m['speaker']=='seeker':add('ESConv',r['source_id'],alloc['family_id'],i+1,list(prefix),'human_roleplay','imported_human')
 # Full preallocated WF fit-prefix inventory; chosen/rejected rewrites are never read into messages.
 pairs=json.loads((n/'20261207/nac_a_m1_sources/WildFeedback.wildfeedback.json').read_text())
 for i,r in enumerate(pairs):
  sr=wfidx[i];alloc=next((z for z in [by_sid.get(sr['source_id'])] if z),None)
  if not alloc or alloc['split']!='fit':continue
  prefix=[]
  for j,m in enumerate(r['conversations']):
   role='user' if m['from']=='human' else 'assistant';prefix.append(dict(role=role,content=m['value']))
   if role=='user':add('WildFeedback',sr['source_id'],sr['family_id'],j+1,list(prefix),'natural_dialogue_author_unknown','unknown')
 # Fixed targeted review budget, one root per tag, with source diversity. Full scan is retained separately.
 selected={};bytag=defaultdict(list)
 for r in records:
  if 90<=len(r['messages'][-1]['content'])<=2200 and r['chars']<=6500:
   for tag in r['tags']:bytag[tag].append(r)
 for tag in PATTERNS:
  roots=set()
  for source in ['thoughttrace','prism','ESConv','WildFeedback']:
   pool=sorted([r for r in bytag[tag] if r['source']==source],key=lambda r:(-len(r['tags']),digest([tag,r['observation_sha256']])))
   take=0
   for r in pool:
    if r['source_id'] in roots:continue
    roots.add(r['source_id']);selected[r['observation_sha256']]=r;take+=1
    if take==4:break
 pool=[]
 for i,r in enumerate(selected.values(),1):pool.append(dict(r,review_id=f'RC{i:03d}'))
 a.out.mkdir(exist_ok=False);put(a.out/'candidate_index.private.jsonl',candidates,lines=True);put(a.out/'review_pool.private.jsonl',pool,lines=True)
 # A second targeted queue retains short corrections/withdrawals that the first
 # queue's minimum length excluded. Keywords still only nominate, never label.
 strong=re.compile(r"\b(?:i meant|you misunderstood|changed my mind|forget that|never ?mind|no longer|not anymore|i was wrong|not what i|actually i|but now i|i used to)\b",re.I)
 extra=[];roots=set();used=set(selected)
 for source in ['thoughttrace','prism','ESConv','WildFeedback']:
  choices=[r for r in records if r['source']==source and r['cutoff']>=3 and r['chars']<=6500 and r['observation_sha256'] not in used and strong.search(r['messages'][-1]['content'])]
  choices.sort(key=lambda r:(len(r['messages'][-1]['content']),digest(r['observation_sha256'])))
  take=0
  for r in choices:
   if r['source_id'] in roots:continue
   roots.add(r['source_id']);extra.append(dict(r,review_id=f'RX{len(extra)+1:03d}'));take+=1
   if take==6:break
 put(a.out/'revision_review_pool.private.jsonl',extra,lines=True)
 report=dict(all_scan_counts=dict(counts),candidate_prefixes=len(candidates),candidate_families=len({r['family_id'] for r in candidates}),review_pool=len(pool),review_families=len({r['family_id'] for r in pool}),gold_created=0,selection='4 distinct roots per source/tag when available; <=6500chars, current90..2200; lexical screening only',new_B_holdout_excluded=True,private_reason_reaction_used=False,retrospective_ESCA_labels_used=False,input_sha256={str(p):file_sha(p) for p in [a.protected,old/'for_b_native_supply_r1/manifest.json',old/'source_scan_r1/wildfeedback_links.private.jsonl']})
 put(a.out/'SCAN.json',report);print(json.dumps(report,indent=2))
if __name__=='__main__':main()
