"""Leakage, source conservation and supervision-type regression checks."""
import json
from copy import deepcopy

import pytest

from metacom_pm.need_aware.data.resource_reuse import complete_prefix,memcalib_candidates,official_prefeval_topics
from metacom_pm.need_aware.data.resource_reuse_release import choose_rows


def row(key,origin='source'):
    return dict(example_id=key,split='fit',chosen='Original source reply.',rejected=[],pair_mask=False,
                source_type='L1',target_origin=origin,verification={},messages=[dict(role='user',content='request')])


def test_no_semantic_promotion_from_program_pass():
    original=row('unreviewed');original['verification']['accepted']=True
    fit,hold=choose_rows([], [original], [],dict(prefeval=[],legacy=[]))
    assert fit==[] and hold[0]['example_id']=='unreviewed'


def test_source_reply_conservation_and_explicit_hold():
    legacy=[row('kept'),row('held')];pf=[row('reviewed')];before=deepcopy((legacy,pf))
    fit,hold=choose_rows(legacy,pf,[],dict(prefeval=[dict(example_id='reviewed',status='accept')],
        legacy=[dict(example_id='held',status='hold',reason='source mismatch')]))
    assert [r['example_id'] for r in fit]==['kept','reviewed']
    assert [r['chosen'] for r in fit]==[legacy[0]['chosen'],pf[0]['chosen']]
    assert (legacy,pf)==before and len(hold)==1
    assert all(r['training_eligible'] and not r['pair_mask'] and not r['g0_self_distilled'] for r in fit)


@pytest.mark.parametrize('mutation', ['tune','wrong_source','duplicate','unknown_review'])
def test_admission_rejects_contract_violations(mutation):
    r=row('x');review=dict(prefeval=[],legacy=[]);legacy=[r];es=[]
    if mutation=='tune':r['split']='tune'
    if mutation=='wrong_source':legacy=[];es=[r]
    if mutation=='duplicate':legacy=[r,r]
    if mutation=='unknown_review':review['prefeval']=[dict(example_id='absent',status='accept')]
    with pytest.raises(ValueError):choose_rows(legacy,[],es,review)


def test_exact_prefix_retains_bytes_and_excludes_dangling_number():
    paragraph=' '.join(['source']*21)+'.'
    raw=' '+paragraph+'\n\n2.\n\nUnfinished next'
    text,end=complete_prefix(raw)
    assert text==' '+paragraph and text==raw[:end]
    assert complete_prefix('Unfinished short text') is None


def test_memcalib_atomic_join_and_no_annotation_leak(tmp_path):
    atom=dict(atom_id='a1',parent_memory_id='b1',text='The user prefers quiet settings.',u_star='B',memory_action='apply',
        usage_rubric=dict(correct_use='SOURCE_RUBRIC_SENTINEL',expected_answer_behavior='Keep suggestions quiet.'))
    record=dict(id='source-1',domain='general',source_dataset='fixture',question='Where should I read?',memories=[atom],
        memory_blocks=[dict(parent_memory_id='b1',atom_ids=['a1'],memory_text=atom['text'],atomic_concat_text=atom['text'])])
    invalid=deepcopy(record);invalid['id']='source-bad';invalid['memory_blocks'][0]['atom_ids']=['missing']
    p=tmp_path/'source.jsonl';p.write_text('\n'.join(json.dumps(r) for r in (record,invalid)))
    records,stats=memcalib_candidates(p,tmp_path/'out')
    assert stats['source_records_valid']==1 and stats['invalid_records']==1
    assert records[0]['atom_supervision'][0]['u_star']=='B'
    assert records[0]['atom_supervision'][0]['use_level']=='Bound'
    assert 'SOURCE_RUBRIC_SENTINEL' not in json.dumps(records[0]['messages'])
    assert not records[0]['reader_sft_eligible'] and 'chosen' not in records[0]
    aux=json.loads((tmp_path/'out/memcalib_atom_labels.fit.jsonl').read_text())
    assert not aux['natural_reader_sft_eligible'] and json.loads(aux['chosen'])=={'a1':'Bound'}


def test_official_topic_split_matches_sklearn_42(tmp_path):
    # Frozen expected ShuffleSplit indices, checked against sklearn on the host.
    (tmp_path/'SFT').mkdir();(tmp_path/'SFT/train_sft.py').write_text('topics='+repr(list(range(20))))
    train,heldout=official_prefeval_topics(tmp_path)
    assert heldout==[0,17,15,1]
    assert train==[8,5,11,3,18,16,13,2,9,19,4,12,7,10,14,6]


def test_b_cost_cap_also_applies_when_rendered_tokens_fit():
    from types import SimpleNamespace
    from metacom_pm.need_aware.data.resource_learning_diagnostics import cap_background
    from metacom_pm.need_aware.memory.reader import Packed
    from metacom_pm.need_aware.agent.arms import NotEvaluable
    units=tuple(SimpleNamespace(unit_id=str(i),order=i,speaker='user' if i%2==0 else 'assistant',
        speaker_label='user',original_text='original') for i in range(4))
    packed=Packed(units,tuple(u.unit_id for u in units),(),4)
    fixed,receipt=cap_background(packed,{'0','1'},lambda text:1,budget=3,packing_cost=len)
    assert fixed.units==units[:2] and receipt['removed_background_ids']==['2','3']
    with pytest.raises(NotEvaluable):cap_background(packed,{'0','2'},lambda text:1,budget=3,packing_cost=len)
