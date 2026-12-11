#!/usr/bin/env python3
"""Native same-user/same-input ranking groups; no generated labels or reply NLL."""
import argparse,json,itertools,math
from pathlib import Path
from collections import Counter
from metacom_pm.need_aware.adaptive_v1_data.artifacts import readl,put,verify,seal,file_sha,digest

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True);p.add_argument('--protected',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
 verify(a.source);blocked=set(json.loads(a.protected.read_text()));groups=[];skip=Counter();ties=0
 for r in readl(a.source/'native_preferences.private.jsonl'):
  if r['family_id'] in blocked:skip['new_B_heldout']+=1;continue
  candidates={c['candidate_id']:c['text'] for c in r['candidates']}
  if len(candidates)!=len(r['candidates']):raise ValueError('duplicate candidate')
  selected=r['supervision']['selected_candidate']
  if selected not in candidates or not candidates.get(selected):skip['ambiguous_or_empty_selected_branch']+=1;continue
  ratings=r['supervision']['native_ratings'];scores={x['candidate_id']:x['score'] for x in ratings}
  if len(scores)!=len(ratings) or not set(scores)<=set(candidates):raise ValueError('rating identity mismatch')
  if any(type(v) not in (int,float) or not math.isfinite(v) for v in scores.values()):raise ValueError('invalid score')
  pairs=[]
  for l,rid in itertools.combinations(sorted(scores),2):
   if not candidates[l] or not candidates[rid]:skip['empty_candidate_pair']+=1;continue
   if candidates[l]==candidates[rid]:skip['identical_text_pair']+=1;continue
   if scores[l]==scores[rid]:ties+=1;continue
   hi,lo=(l,rid) if scores[l]>scores[rid] else (rid,l)
   pairs.append(dict(preferred=hi,dispreferred=lo,score_margin=scores[hi]-scores[lo]))
  if not pairs:skip['no_distinct_rank_pair']+=1;continue
  groups.append(dict(group_id=r['object_id'],family_id=r['family_id'],owner_id=r['owner_id'],source_id=r['source_id'],
   split='fit',messages=r['messages'],observation_sha256=r['observation_sha256'],candidates=r['candidates'],
   ratings=ratings,selected_candidate=selected,pairs=pairs,selected_is_score_max=scores[selected]==max(scores.values()),
   targets='native ordinal preference only; content versus expression is unannotated',
   reply_nll_allowed=False,quality_or_safety_gold=False,source_row_sha256=digest(r)))
 families=Counter(g['family_id'] for g in groups)
 for g in groups:
  g['prefix_weight']=1/families[g['family_id']]
  for pair in g['pairs']:pair['loss_weight']=g['prefix_weight']/len(g['pairs'])
 a.out.mkdir(exist_ok=False);put(a.out/'preference_groups.private.jsonl',groups,lines=True)
 report=dict(status='QUALIFIED_RANKING_SOURCE_AWAITING_B_CONSUMER_ACCEPTANCE',groups=len(groups),families=len(families),
  owners=len({g['owner_id'] for g in groups}),candidates=sum(len(g['candidates']) for g in groups),
  ratings=sum(len(g['ratings']) for g in groups),pairs=sum(len(g['pairs']) for g in groups),ties_skipped=ties,skip=dict(skip),
  selected_not_score_max=sum(not g['selected_is_score_max'] for g in groups),weighting='Each family total1; equal prefix then equal pair weights',
  same_input_same_user=True,selected_branch_preserved=True,high_score_positive_nll_rows=0,
  source_manifest_sha256=file_sha(a.source/'manifest.json'),protected_sha256=file_sha(a.protected),
  model_calls=0,actual_training=False,consumer='B sole ranking consumer required; no A runtime prompt',
  scope='Native preference is not factual accuracy, safety, need understanding or causal helpfulness certification.')
 put(a.out/'PREFERENCE_RECEIPT.json',report);seal(a.out,metadata=report,audiences={p.name:'B_training' for p in a.out.iterdir()});print(json.dumps(report,indent=2))
if __name__=='__main__':main()
