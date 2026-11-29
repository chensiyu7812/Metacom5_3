"""One compact model-operation wire with deterministic lawful source binding.

Models select source message order and (optionally) an exact quote. They never
compute source hashes, owner identities, offsets or snapshot hashes. Binding a
message is not a semantic entailment judgment. No references/gold are accepted.
"""
import json
from copy import deepcopy
from .contracts import text_hash
from .valid_state import WRITER_PROMPT,parse_writer_delta,verify_snapshot
from .state_failure import compact_coverage_gaps

VERSION='naa-semantic-state-operations-v1'


def verify_writer_sources(previous, delivered, cutoff=None):
    """Trusted data errors must escape the model-operation failure handler."""
    try:
        verify_snapshot(previous)
        orders=[r['order'] for r in delivered]
        if len(set(orders))!=len(orders):raise ValueError('ambiguous source order')
        for r in delivered:
            if (type(r['order']) is not int or r['owner_id']!=previous['owner'] or r['speaker']!='user'
                or (cutoff is not None and r['order']>=cutoff)
                or text_hash(r['original_text'])!=r['original_text_sha256']):
                raise ValueError('trusted source binding integrity')
    except (ValueError,KeyError,TypeError) as exc:
        raise RuntimeError('trusted writer source/snapshot integrity') from exc


def semantic_writer_messages(previous,delivered):
    verify_writer_sources(previous,delivered)
    if previous['origin']!='model_proposal':raise ValueError('CPU reference cannot enter a model writer')
    if any(r['owner_id']!=previous['owner'] or r['speaker']!='user' for r in delivered):raise ValueError('foreign/non-user writer input')
    view=[]
    for e in previous['entries']:
        x={k:e[k] for k in ('entry_id','subject','kind','slot','status','assertion_scope','valid_from','valid_until')}
        if e['status']=='active':x['value']=e['value']
        if e['status']=='unknown':x['unknown_reason']=e['unknown_reason']
        view.append(x)
    schema=dict(entry_id='new short stable ID, e.g. S1',subject={'type':'self|other|unknown','entity':'self, actual reported entity, or unknown'},
        kind='goal|preference|constraint|reported_fact',slot='neutral topic key',value='brief supported content',
        assertion_scope='explicit_user_statement|reported_third_party|quoted_draft|implicit_inference|unknown',status='active|unknown',
        valid_until=None,evidence=[{'source_order':'integer message order; optional exact quote'}],supersedes=[],unknown_reason='reason if unknown')
    payload=dict(protocol=VERSION,previous_entries=view,unknown_coverage=compact_coverage_gaps(previous),
        new_legal_user_messages=[dict(source_order=r['order'],text=r['original_text']) for r in delivered],
        output_shape={'operations':[{'op':'upsert','entry':schema},{'op':'retract','entry_id':'new tombstone ID','subject':schema['subject'],'slot':'topic','evidence':schema['evidence']},{'op':'archive','entry_id':'existing usable ID','reason':'capacity, not withdrawal'}]},
        instructions='Return JSON operations only. Cite a delivered source_order. Do not emit source SHA, character offsets, speaker, owner, valid_from or request hashes; the host computes them. Self entity may be "self". At most12 usable entries and1536 visible tokens; archive explicitly when needed, never archive withdrawal tombstones. No future query is supplied. Do not reactivate uncertain old entries merely because a later unrelated message parses successfully.')
    system=WRITER_PROMPT.replace('Every operation must cite an exact span of a supplied user message with its source ID and SHA256.',
        'Every semantic operation must cite a supplied user message order. An exact quote is optional; the host binds its source hash and coordinates deterministically.')
    return [dict(role='system',content=system),dict(role='user',content=json.dumps(payload,ensure_ascii=False,sort_keys=True))]


def bind_semantic_delta(raw,previous,cutoff,request_sha256,delivered):
    verify_writer_sources(previous,delivered,cutoff)
    body=json.loads(raw)
    if not isinstance(body,dict) or set(body)!={'operations'} or not isinstance(body['operations'],list):raise ValueError('semantic operation envelope')
    records={r['order']:r for r in delivered}
    def subject(x):
        if (not isinstance(x,dict) or set(x)!={'type','entity'} or
            not isinstance(x['type'],str) or x['type'] not in ('self','other','unknown') or
            not isinstance(x['entity'],str) or not x['entity']):raise ValueError('semantic subject shape')
        x=deepcopy(x)
        if x.get('type')=='self':
            if x.get('entity') not in ('self',previous['owner']):raise ValueError('wrong self attribution')
            x['entity']=previous['owner']
        return x
    def evidence(items):
        bound=[];orders=[]
        if not isinstance(items,list) or not items:raise ValueError('semantic sources required')
        for e in items:
            if not isinstance(e,dict) or not set(e)<= {'source_order','quote'} or type(e.get('source_order')) is not int:raise ValueError('semantic source shape')
            if e['source_order'] not in records:raise ValueError('model cited an undelivered message')
            r=records[e['source_order']];text=r['original_text'];quote=e.get('quote',text)
            if not isinstance(quote,str) or not quote or text.count(quote)!=1:raise ValueError('exact quote absent or ambiguous')
            start=text.index(quote);bound.append(dict(source_id=r['source_id'],source_sha256=r['original_text_sha256'],char_start=start,char_end=start+len(quote),quote=quote));orders.append(r['order'])
        return bound,max(orders)
    ops=[]
    for op in body['operations']:
        if not isinstance(op,dict) or not isinstance(op.get('op'),str):raise ValueError('semantic operation object required')
        x=deepcopy(op)
        if x.get('op')=='upsert':
            if set(x)!={'op','entry'}:raise ValueError('semantic upsert')
            e=x['entry']
            if not isinstance(e,dict):raise ValueError('semantic entry object required')
            for key in ('entry_id','kind','slot','value','assertion_scope','status','unknown_reason'):
                if not isinstance(e[key],str):raise ValueError('semantic entry string required: '+key)
            if not isinstance(e['supersedes'],list) or any(not isinstance(p,str) for p in e['supersedes']):raise ValueError('semantic supersedes string list required')
            if any(k in e for k in ('speaker','valid_from','owner','source_sha256')):raise ValueError('host-only source fields')
            e['evidence'],e['valid_from']=evidence(e['evidence']);e['speaker']='user';e['subject']=subject(e['subject'])
        elif x.get('op')=='retract':
            if not all(isinstance(x[k],str) and x[k] for k in ('entry_id','slot')):raise ValueError('semantic retract keys')
            x['evidence'],_=evidence(x['evidence']);x['subject']=subject(x['subject'])
        elif x.get('op')=='archive':
            if not all(isinstance(x[k],str) and x[k] for k in ('entry_id','reason')):raise ValueError('semantic archive keys')
        else:raise ValueError('unsupported semantic operation')
        ops.append(x)
    return parse_writer_delta(json.dumps(dict(operations=ops),ensure_ascii=False),previous,cutoff,request_sha256)


# ------------------------------------------------------------------ joint integration (B, 2026-11-30): capacity
MAX_USABLE=12;VISIBLE_BUDGET=1536


def bounded_decoder(count_tokens,*,budget=VISIBLE_BUDGET,max_usable=MAX_USABLE):
    """bind_semantic_delta plus the limits stated to the writer (12 usable entries; 1536 visible tokens including
    unknown coverage). A delta that would exceed them is an invalid model operation -> the frozen atomic failure
    transition. B's runtime and A's replay pass this SAME decoder; nothing is trimmed or picked by the host."""
    from .valid_state import apply_delta
    from .state_failure import render_with_gaps
    def decode(raw,previous,cutoff,request_sha256,delivered):
        delta=bind_semantic_delta(raw,previous,cutoff,request_sha256,delivered)
        trial=apply_delta(previous,delta,{r['source_id']:r for r in delivered})
        if sum(e['status'] in ('active','unknown') for e in trial['entries'])>max_usable:raise ValueError('capacity: usable entries over the stated limit')
        render_with_gaps(trial,count_tokens=count_tokens,budget=budget)
        return delta
    return decode
