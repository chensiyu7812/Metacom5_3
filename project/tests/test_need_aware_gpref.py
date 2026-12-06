"""Portable contamination/identity tests. Fixtures are synthetic, never research data."""
import json
from pathlib import Path
import pytest
from metacom_pm.need_aware.data import gpref as G
from metacom_pm.need_aware.runtime import training as T


def row(i, pref, question, exclusions=()):
    return dict(topic='topic',source_row=i,source_id=str(i),preference=pref,question=question,
                response_to_pref='ack',response_to_q=' Full source target, unfinished',exclusions=list(exclusions))


def test_transitive_preference_question_protection():
    rows=[row(0,'ＰＲＥＦ','Q1'),row(1,'pref','Q2'),row(2,'different',' q2 ',['reserved']),row(3,'safe','safeq')]
    groups=G.family_components(rows)
    allocation=G.allocate(groups)
    assert len(groups)==2 and len(allocation)==1
    assert all(members[0]['source_id']=='3' for f,members in groups.items() if f in allocation)


def test_split_independent_of_row_order_and_target_quality():
    rows=[row(i,f'p{i}',f'q{i}') for i in range(25)]
    a=G.allocate(G.family_components(rows))
    rows.reverse()
    for r in rows:r['response_to_q']='Changed target quality must never reassign a source family.'
    assert G.allocate(G.family_components(rows))==a
    assert list(a.values()).count('dev')==5


def test_source_text_not_trimmed_and_reader_is_standard_sft():
    r=row(0,'raw preference','raw question')
    bg=[dict(role=role,content='background') for _ in range(10) for role in ('user','assistant')]
    msgs=G.messages(r,bg)
    fit=G.fit_row(r,'fam',msgs,{'source':'synthetic-test'})
    assert fit['chosen']==r['response_to_q']
    assert msgs[1]['content']==r['preference'] and msgs[2]['content']==r['response_to_pref']
    assert msgs[-1]['content']==r['question'] and len(msgs)==24
    assert T.validate_fit_rows([fit])['valid_pairs']==0
    assert 'Gpref' in T.READER_METHODS
    with pytest.raises(T.ContractError):T.validate_fit_rows([fit],forbidden_families=['fam'])


def test_skip_unselected_json_objects_without_deserializing():
    # Invalid unselected JSON proves the selector does not decode protected records.
    data=b'[{"secret": INVALID}, {"question":"braces } [ and \\\" quote", "nested":[1,2]}]'
    chosen=G.selected_array_rows(data,{1})
    assert chosen[1]['nested']==[1,2]
    with pytest.raises(ValueError):G.selected_array_rows(data,{4})


def test_mcq_gold_is_separate_from_natural_prompt():
    r={'classification_task_options':['right','wrong1','wrong2','wrong3']}
    natural=[dict(role='user',content='question')]
    msgs,gold,order=G.mcq_messages(r,natural,42,lambda opts:'\n'.join(opts))
    assert order['ABCD'.index(gold)]==0 and natural==[dict(role='user',content='question')]
    assert msgs!=natural
    assert G.parse_mcq('<choice>'+gold+'</choice>')==gold
    assert G.parse_mcq('ordinary natural answer') is None
    assert G.parse_mcq('<choice>A</choice> and <choice>B</choice>') is None


def test_official_helpers_do_not_execute_top_level_code(tmp_path):
    p=tmp_path/'upstream.py'
    p.write_text('raise RuntimeError("API or model import must not execute")\n'
                 'def format_options(options): return "|".join(options)\n'
                 'def get_mcq_question_format(options): return format_options(options)\n')
    assert G.native_mcq_helpers(p)['get_mcq_question_format'](['a','b'])=='a|b'


def test_gpref_sft_loss_has_no_pair_term():
    import torch
    nll=torch.tensor(12.,requires_grad=True)
    lp=torch.tensor(-3.,requires_grad=True)
    result=T.reader_step_loss(nll,4,lp,None,method='Gpref',weight=.1,margin=.5,n_valid=0)
    result.backward()
    assert result.item()==3 and nll.grad.item()==.25 and lp.grad is None
