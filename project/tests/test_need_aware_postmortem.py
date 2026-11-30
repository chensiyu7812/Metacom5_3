"""Diagnostic invariants only; synthetic tests are not model results."""
import importlib.util,json,sys
from pathlib import Path
import pytest
S=Path(__file__).resolve().parents[1]/'scripts/need_aware'
sys.path.insert(0,str(S))
from diagnose_state_postmortem import normalize,recognizable_ops,strip_one_complete_fence
from diagnose_state_representation import alias

def test_reason_normalization_never_changes_unknown_or_facts():
 obj={'operations':[{'op':'upsert','entry':{'status':'active','unknown_reason':None,'value':'original','subject':{'type':'other','entity':'sister'},'evidence':[{'source_order':2}]}},{'op':'upsert','entry':{'status':'unknown','unknown_reason':None,'value':'uncertain'}}]}
 raw,ch=normalize(json.dumps(obj),'active_null',empty_previous=True);got=json.loads(raw)
 assert got['operations'][0]['entry']['unknown_reason']==''
 expected=json.loads(json.dumps(obj));expected['operations'][0]['entry']['unknown_reason']=''
 assert got==expected and got['operations'][1]['entry']['unknown_reason'] is None

def test_missing_semantic_slot_and_links_are_not_invented():
 raw=json.dumps({'operations':[{'op':'upsert','entry':{'status':'active','value':'x'}}]})
 got,_=normalize(raw,'neutral_defaults',empty_previous=False);e=json.loads(got)['operations'][0]['entry']
 assert 'slot' not in e and 'subject' not in e and 'evidence' not in e and 'supersedes' not in e
 assert e['valid_until'] is None

def test_fence_must_be_single_complete_wrapper():
 assert strip_one_complete_fence('```json\n{"operations":[]}\n```')==('{"operations":[]}',True)
 for raw in ['```json\n{"operations":[]}', 'text\n```json\n{}\n```','```json\n{}\n```\nextra']:
  assert strip_one_complete_fence(raw)==(raw,False)

def test_truncated_object_is_not_completed_or_counted():
 raw='{"operations":[{"op":"upsert","entry":{"value":"x"}},{"op":"upsert","entry":{"value":"y'
 ops,frags,whole=recognizable_ops(raw)
 assert len(ops)==1 and len(frags)==1 and not whole
 assert frags[0]['raw'].endswith('"y')

def test_exact_alias_preserves_bad_quote_for_host_rejection():
 raw=json.dumps({'operations':[{'op':'upsert','entry':{'evidence':[{'source_order':4,'text':'wrong exact text'}]}}]})
 got,n=alias(raw);assert n==1 and json.loads(got)['operations'][0]['entry']['evidence']==[{'source_order':4,'quote':'wrong exact text'}]

def test_public_counts_and_no_chaining():
 root=Path(__file__).resolve().parents[1]/'docs/need_aware_agent_20261127/state_postmortem_20261130'
 ws=[json.loads(x) for x in (root/'WRITERS88.jsonl').read_text().splitlines()]
 cf=[json.loads(x) for x in (root/'COUNTERFACTUAL88.jsonl').read_text().splitlines()]
 assert len(ws)==len(cf)==88
 assert all(w['previous_sha256']==c['original_previous_sha256'] and w['input_sha256']==c['actual_input_sha256'] for w,c in zip(ws,cf))
 assert sum(c['scenarios']['frozen']['accepted'] for c in cf)==14
 assert sum(c['scenarios']['neutral_defaults']['accepted'] for c in cf)==46
 assert len((root/'CHAINS144.jsonl').read_text().splitlines())==144

def test_public_aggregate_survives_json_roundtrip():
 from summarize_state_postmortem import aggregate
 root=Path(__file__).resolve().parents[1]/'docs/need_aware_agent_20261127/state_postmortem_20261130'
 actual=aggregate(root)
 assert actual==json.loads(json.dumps(actual))
 assert actual==json.loads((root/'SUMMARY.json').read_text())
