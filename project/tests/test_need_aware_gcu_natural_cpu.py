"""Small parser/budget-boundary regressions; no models or logical-world benchmark."""
import importlib.util
from pathlib import Path
import sys

SCRIPTS=Path(__file__).resolve().parents[1]/'scripts/need_aware'
sys.path.insert(0,str(SCRIPTS))
spec=importlib.util.spec_from_file_location('gcu_natural_verify',SCRIPTS/'gcu_natural_verify.py')
v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)

def test_neutral_and_unknown_are_not_false():
    n=[{'label':'neutral'}]
    assert v.native_status(n,n,True,'source_determined')=='unresolved_neutral'
    assert v.native_status(n,n,True,'inferred')=='plausible_unverified'
    assert v.native_status([{'label':'contradiction'}],n,True,'unknown')=='unknown'

def test_mixed_evidence_does_not_certify_truth_or_falsity():
    e=[{'label':'entailment'}];c=[{'label':'contradiction'}]
    assert v.native_status(e,c,True,'source_determined')=='unresolved_support_conflict'
    assert v.native_status(c,e,True,'source_determined')=='unresolved_support_conflict'

def test_partial_json_never_invents_missing_candidate_or_edge():
    x,status=v.parse_actual('{"claims":[{"id":"C1","statement":"An actual complete claim"},{"id":"C2","statement":"unfinished')
    assert status=='complete_item_prefix_only'
    assert len(x['claims'])==1 and x['relations']==[]
    x,status=v.parse_actual('{"claims":[{"id":"1","statement":"A"}],"relations":[{"from":"1","to":"1","type":"supports"},{"from":')
    assert len(x['relations'])==1 and x['relations'][0]['from']=='1'

def test_fenced_array_keeps_format_failure_and_actual_claims():
    x,status=v.parse_actual('```\n[{"id":"1","statement":"A complete actual claim"}]\n```')
    assert status=='claim_array_not_requested_schema'
    assert x['claims'][0]['id']=='1' and x['relations']==[]

def test_role_check_abstains_on_indirect_or_second_person_context():
    c={'subject':'user'}
    sources={'H1':{'speaker':'assistant','text':'I found work; you could too.'}}
    ev=[{'source_ref':'H1','location':{'start':0,'original':'I found work'}}]
    assert not v.direct_speaker_conflict(c,ev,sources)
    sources['H1']['text']='I found work.'
    assert v.direct_speaker_conflict(c,ev,sources)

def test_overlength_record_is_declared_not_truncated():
    def tok(a,b,truncation=False):
        assert truncation is False
        return {'input_ids':list(range(len(a.split())+len(b.split())))}
    sources={'H1':{'speaker':'user','text':'word '*600},'H2':{'speaker':'user','text':'short record'}}
    blocks,skipped=v.blocks_for(['H1','H2'],sources,'hypothesis',tok)
    assert skipped==['H1'] and blocks[0]['refs']==['H2']
