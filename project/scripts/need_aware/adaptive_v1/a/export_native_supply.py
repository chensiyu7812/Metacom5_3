#!/usr/bin/env python3
"""Materialize every allocated fit prefix and all native PRISM candidate ratings.

No model response becomes a positive SFT target. PRISM scores remain preferences,
not need/fact/plan labels. ThoughtTrace private Reason/Reaction never enters inputs.
"""
import argparse,json
from pathlib import Path
from collections import Counter
from metacom_pm.need_aware.adaptive_v1_data.artifacts import readl,put,digest,file_sha,seal
from metacom_pm.need_aware.adaptive_v1_data.nac_sources import thoughttrace_views,prism_views


def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--data',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
 splits=readl(a.data/'r0/split_manifest.private.jsonl');byid={sid:r for r in splits for sid in r['connected_ids']};prefixes=[];preferences=[];issues=[]
 for src,fn in [('thoughttrace','ThoughtTrace.jsonl'),('prism','conversations.jsonl')]:
  path=a.data/'raw'/src/fn
  for r in readl(path):
   sid=src+':'+(r['id'] if src=='thoughttrace' else r['conversation_id']);allocation=byid[sid]
   if allocation['split']!='fit':continue
   if src=='thoughttrace':views=thoughttrace_views(r)
   else:
    views,ii=prism_views(r);issues.extend(dict(source_id=sid,**x) for x in ii)
   for v in views:
    common=dict(object_id='native-prefix-'+digest([sid,v['cutoff']])[:24],family_id=allocation['family_id'],owner_id=v['owner_id'],source=src,source_id=sid,cutoff=v['cutoff'],split='fit',observation_sha256=v['observation_sha256'])
    prefixes.append(dict(common,messages=v['messages'],supervision_status='VISIBLE_PREFIX_ONLY_NO_STATE_LABEL',private_thoughts_in_input=False))
    if src=='prism':
     cc=[dict(candidate_id='C'+str(i),text=c['content']) for i,c in enumerate(v['candidates'])]
     rated=[dict(candidate_id='C'+str(i),score=c['score']) for i,c in enumerate(v['candidates']) if isinstance(c.get('score'),(int,float))]
     selected=['C'+str(i) for i,c in enumerate(v['candidates']) if c['if_chosen']]
     preferences.append(dict(common,messages=v['messages'],candidates=cc,supervision=dict(native_ratings=rated,selected_candidate=selected[0] if len(selected)==1 else None),status='NATIVE_PREFERENCE_AUXILIARY_REQUIRES_B_RANKING_ONLY_CONSUMER',target_scope='human candidate preference only; no positive-response NLL, factual/need/plan gold, or safety certification',author_origin='native_human_ratings_of_model_candidates'))
 a.out.mkdir(parents=True,exist_ok=False)
 for name,rows in [('visible_prefixes',prefixes),('native_preferences',preferences),('branch_issues',issues)]:put(a.out/(name+'.private.jsonl'),rows,lines=True)
 summary=dict(fit_visible_prefixes=dict(Counter(r['source'] for r in prefixes)),prefix_families={s:len({r['family_id'] for r in prefixes if r['source']==s}) for s in ['thoughttrace','prism']},native_preference_sets=len(preferences),native_ratings=sum(len(r['supervision']['native_ratings']) for r in preferences),unique_selected_branches=sum(r['supervision']['selected_candidate'] is not None for r in preferences),branch_issues=len(issues),native_pairwise_distinct_score_pairs=sum(sum(x['score']!=y['score'] for i,x in enumerate(r['supervision']['native_ratings']) for y in r['supervision']['native_ratings'][i+1:]) for r in preferences),added_to_main_sft=0,model_calls=0,ai_state_labels_added=0,source_sha256={s:file_sha(a.data/'raw'/s/fn) for s,fn in [('thoughttrace','ThoughtTrace.jsonl'),('prism','conversations.jsonl')]})
 put(a.out/'SUMMARY.json',summary);seal(a.out,metadata=summary,audiences={f.name:'B_training_auxiliary_scope_only' for f in a.out.iterdir()});print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
