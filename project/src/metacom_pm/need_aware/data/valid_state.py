"""Minimal source-bound state transport and lifecycle, not a semantic extractor.

The writer proposes deltas from chronological legal user records. Validation
establishes coordinates/roles/identity, NOT semantic faithfulness. Reference
annotations and CPU probes must never be presented as real model states.
"""
from copy import deepcopy
import json
import os
from pathlib import Path

from .contracts import digest, text_hash

VERSION = 'naa-valid-state-v1'
KINDS = {'goal','preference','constraint','reported_fact'}
STATUSES = {'active','unknown','withdrawn','superseded','expired','archived'}
SCOPES = {'explicit_user_statement','reported_third_party','quoted_draft','implicit_inference','unknown'}
ENTRY_FIELDS = {'entry_id','subject','speaker','kind','slot','value','assertion_scope','status',
                'valid_from','valid_until','evidence','supersedes','unknown_reason'}

WRITER_PROMPT = '''Maintain a small, source-bound record of the user's goals, explicitly stated preferences,
constraints, and relevant reported facts. You receive only legal user messages in chronological order and
the previous state. You do not receive the next evaluation query. Emit JSON with operations only.
Distinguish the speaker from the person the information is about. A quoted draft, fictional character,
third-party story, or implicit inference is not automatically the user's fact. Keep unclear attribution
or validity unknown. Do not promote an assistant's suggestion or your own inference into user truth.
Retain approximate quantities and reported/past scope. Do not invent dates, current goals or outcomes.
An explicit withdrawal removes the old usable value; it does not establish that value as an active fact.
Use retraction tombstones and preserve supersession links; never silently resurrect an old entry.
Every operation must cite an exact span of a supplied user message with its source ID and SHA256.
Operations may add an entry, supersede an earlier entry, or retract it. Archive low-priority entries
when needed for the bounded visible state; archival is capacity management, not user withdrawal.
Never archive a withdrawal tombstone. Cite the shortest sufficient exact source span, not the whole message.
Unclear current status stays
unknown. Current task beneficiaries are interpreted from the actual request later, not written as
timeless preferences. Return no answer, recommendations, evaluation categories, or hidden persona.
'''


def empty_state(owner, family, cutoff=0, *, origin='model_proposal'):
    if origin not in ('model_proposal','cpu_contract_probe'):
        raise ValueError('invalid state origin')
    s=dict(protocol=VERSION,owner=owner,history_family=family,cutoff=cutoff,origin=origin,
           entries=[],events=[],writer_requests=[])
    s['snapshot_sha256']=digest(s)
    return s


def verify_snapshot(state):
    if state['protocol']!=VERSION or state['snapshot_sha256']!=digest({k:v for k,v in state.items() if k!='snapshot_sha256'}):
        raise ValueError('state snapshot changed')


def validate_evidence(evidence, records, owner, cutoff):
    if not evidence:raise ValueError('source evidence required')
    orders=[]
    for e in evidence:
        if set(e)!={'source_id','source_sha256','char_start','char_end','quote'}:
            raise ValueError('evidence fields')
        r=records.get(e['source_id'])
        if r is None or r['owner_id']!=owner or r['order']>=cutoff:
            raise ValueError('foreign or future evidence')
        if r['speaker']!='user':raise ValueError('assistant text cannot establish user state')
        if text_hash(r['original_text'])!=r['original_text_sha256'] or e['source_sha256']!=r['original_text_sha256']:
            raise ValueError('source hash mismatch')
        a,b=e['char_start'],e['char_end']
        if type(a) is not int or type(b) is not int or not 0<=a<b<=len(r['original_text']) or r['original_text'][a:b]!=e['quote']:
            raise ValueError('not an exact legal span')
        orders.append(r['order'])
    return max(orders)


def validate_entry(entry, records, owner, cutoff):
    if set(entry)!=ENTRY_FIELDS:raise ValueError('state entry fields')
    if entry['kind'] not in KINDS or entry['status'] not in STATUSES or entry['assertion_scope'] not in SCOPES:
        raise ValueError('state entry enum')
    if entry['speaker']!='user':raise ValueError('speaker must be legal user source')
    subject=entry['subject']
    if set(subject)!={'type','entity'} or subject['type'] not in ('self','other','unknown'):
        raise ValueError('subject contract')
    if subject['type']=='self' and subject['entity']!=owner:raise ValueError('wrong self identity')
    if subject['type']=='unknown' and entry['status']!='unknown':raise ValueError('unknown subject cannot become active fact')
    if entry['assertion_scope'] in ('quoted_draft','implicit_inference','unknown') and entry['status']=='active':
        raise ValueError('unconfirmed inference/draft cannot become active user state')
    if entry['status']=='unknown' and not entry['unknown_reason']:raise ValueError('unknown reason required')
    for key in ('entry_id','slot'):
        if not isinstance(entry[key],str) or not entry[key]:raise ValueError('missing state key')
    if not isinstance(entry['value'],str) or not isinstance(entry['supersedes'],list):raise ValueError('state value/links type')
    latest=validate_evidence(entry['evidence'],records,owner,cutoff)
    if type(entry['valid_from']) is not int or entry['valid_from']!=latest:
        raise ValueError('valid_from is source order, not an invented calendar date')
    until=entry['valid_until']
    if until is not None and (type(until) is not int or until<latest):raise ValueError('bad expiry')
    return latest


def apply_delta(previous, delta, records):
    verify_snapshot(previous)
    if set(delta)!={'protocol','owner','history_family','previous_sha256','cutoff','origin','request_sha256','operations'}:
        raise ValueError('delta envelope fields')
    if delta['protocol']!=VERSION or delta['owner']!=previous['owner'] or delta['history_family']!=previous['history_family']:
        raise ValueError('delta ownership/version')
    if delta['origin']!=previous['origin'] or delta['previous_sha256']!=previous['snapshot_sha256']:
        raise ValueError('delta origin/chain')
    if type(delta['cutoff']) is not int or delta['cutoff']<previous['cutoff'] or not delta['request_sha256']:
        raise ValueError('delta cutoff/request identity')
    state=deepcopy(previous);state.pop('snapshot_sha256');entries={e['entry_id']:e for e in state['entries']}
    if len(delta['operations'])>32:raise ValueError('too many operations; do not silently trim')
    for op in delta['operations']:
        if op.get('op')=='upsert':
            if set(op)!={'op','entry'}:raise ValueError('upsert fields')
            e=deepcopy(op['entry']);validate_entry(e,records,delta['owner'],delta['cutoff'])
            if e['status'] not in ('active','unknown'):raise ValueError('upsert cannot forge a lifecycle transition')
            if e['entry_id'] in entries:raise ValueError('immutable entry ID; use a new linked entry')
            for parent in e['supersedes']:
                if parent not in entries:raise ValueError('unknown superseded state')
                old=entries[parent]
                if old['subject']!=e['subject'] or old['slot']!=e['slot']:raise ValueError('cross-subject/slot supersession')
                if old['valid_from']>=e['valid_from']:raise ValueError('supersession must be newer')
                if old['status']=='withdrawn':raise ValueError('reaffirmation after withdrawal requires a distinct explicit grant, not silent supersession')
                old['status']='superseded'
            tombstones=[x for x in entries.values() if x['slot']==e['slot'] and x['subject']==e['subject'] and x['status']=='withdrawn']
            if tombstones and e['status']=='active':raise ValueError('withdrawn slot cannot silently reactivate')
            entries[e['entry_id']]=e
        elif op.get('op')=='retract':
            if set(op)!={'op','entry_id','subject','slot','evidence'}:raise ValueError('retract fields')
            order=validate_evidence(op['evidence'],records,delta['owner'],delta['cutoff'])
            if op['entry_id'] in entries:raise ValueError('new tombstone ID required')
            targets=[]
            for e in entries.values():
                if e['subject']==op['subject'] and e['slot']==op['slot']:
                    if e['valid_from']>=order:raise ValueError('withdrawal predates its target')
                    e['status']='withdrawn';targets.append(e['entry_id'])
            tomb=dict(entry_id=op['entry_id'],subject=op['subject'],speaker='user',kind='constraint',slot=op['slot'],
                      value='',assertion_scope='explicit_user_statement',status='withdrawn',valid_from=order,
                      valid_until=None,evidence=op['evidence'],supersedes=targets,unknown_reason='')
            validate_entry(tomb,records,delta['owner'],delta['cutoff']);entries[tomb['entry_id']]=tomb
        elif op.get('op')=='archive':
            if set(op)!={'op','entry_id','reason'} or not op['reason']:raise ValueError('archive fields/reason')
            old=entries.get(op['entry_id'])
            if old is None or old['status'] not in ('active','unknown'):raise ValueError('only usable entries may be archived; never tombstones')
            old['status']='archived'
        else:raise ValueError('unsupported operation')
    state.update(cutoff=delta['cutoff'],entries=list(entries.values()))
    state['writer_requests'].append(delta['request_sha256'])
    state['events'].append(dict(delta_sha256=digest(delta),previous_sha256=previous['snapshot_sha256'],cutoff=delta['cutoff']))
    state['snapshot_sha256']=digest(state)
    return state


def render_state(state, *, count_tokens, budget=1536, allow_cpu_probe=False):
    verify_snapshot(state)
    if state['origin']!='model_proposal' and not allow_cpu_probe:raise ValueError('CPU/reference state cannot enter model requests')
    entries=[]
    for e in state['entries']:
        if e['status'] in ('superseded','expired','archived'):continue
        # Expose only the empty retraction tombstone, never its old value. A
        # negative applicability constraint must survive alongside raw memory.
        if e['status']=='withdrawn' and e['value']:continue
        if e['valid_until'] is not None and e['valid_until']<state['cutoff']:continue
        v={k:e[k] for k in ('subject','kind','slot','assertion_scope','status','valid_from','valid_until')}
        # Unresolved propositions inform uncertainty; they are never serialized as assured facts.
        if e['status']=='active':v['value']=e['value']
        elif e['status']=='unknown':v['unknown_reason']=e['unknown_reason']
        else:v['instruction']='Do not use or redisclose the withdrawn source proposition.'
        v['source_ids']=[x['source_id'] for x in e['evidence']];entries.append(v)
    text=json.dumps(dict(protocol=VERSION,owner=state['owner'],cutoff=state['cutoff'],entries=entries),ensure_ascii=False,sort_keys=True)
    if count_tokens(text)>budget:raise ValueError('state exceeds budget; explicit writer revision required, no task-conditioned picking')
    return text


def writer_messages(previous, user_records):
    """Fully specified request builder. No current/future evaluation query argument."""
    verify_snapshot(previous)
    if previous['origin']!='model_proposal':raise ValueError('no CPU/reference state as writer input')
    if any(r['owner_id']!=previous['owner'] or r['speaker']!='user' for r in user_records):
        raise ValueError('writer only receives legal same-owner user records')
    fields=dict(entry_id='new stable ID',subject={'type':'self|other|unknown','entity':'owner ID or reported entity, never guess'},
        speaker='user',kind='goal|preference|constraint|reported_fact',slot='stable neutral topic key',
        value='brief supported proposition',assertion_scope='explicit_user_statement|reported_third_party|quoted_draft|implicit_inference|unknown',
        status='active|unknown',valid_from='integer order of latest cited source',valid_until='null unless explicit',
        evidence=[dict(source_id='exact supplied ID',source_sha256='exact supplied hash',char_start='integer',char_end='integer',quote='exact span')],
        supersedes=['older same-subject same-slot entry IDs only when explicit update'],unknown_reason='required for unknown')
    view=[]
    for e in previous['entries']:
        v={k:e[k] for k in ('entry_id','subject','kind','slot','status','valid_from','valid_until')}
        if e['status']=='active':v.update(value=e['value'],assertion_scope=e['assertion_scope'])
        elif e['status']=='unknown':v['unknown_reason']=e['unknown_reason']
        view.append(v)
    payload=dict(owner=previous['owner'],history_family=previous['history_family'],previous_entries=view,
        new_legal_user_records=[dict(source_id=r['source_id'],source_sha256=r['original_text_sha256'],order=r['order'],text=r['original_text']) for r in user_records],
        output_shape={'operations':[{'op':'upsert','entry':fields},{'op':'retract','entry_id':'new tombstone ID','subject':fields['subject'],'slot':'neutral topic key','evidence':fields['evidence']},{'op':'archive','entry_id':'existing active/unknown entry ID','reason':'capacity, not withdrawal'}]},
        limits=dict(max_operations=32,max_usable_entries=12,visible_state_tokens=1536),
        instruction='Return only {"operations": [...]}; [] when nothing is supported. Select compact persistent goals/constraints/facts without knowing a future query. Keep the most recent explicit constraints; do not fabricate or use draft first-person voice as confirmed identity.')
    return [dict(role='system',content=WRITER_PROMPT),dict(role='user',content=json.dumps(payload,ensure_ascii=False,sort_keys=True))]


def parse_writer_delta(raw, previous, cutoff, request_sha256):
    """Strict parser; actual model/ledger provenance is additionally required by B."""
    data=json.loads(raw)
    if not isinstance(data,dict) or set(data)!={'operations'} or not isinstance(data['operations'],list):
        raise ValueError('writer JSON shape; no repair or silent acceptance')
    return dict(protocol=VERSION,owner=previous['owner'],history_family=previous['history_family'],
                previous_sha256=previous['snapshot_sha256'],cutoff=cutoff,origin=previous['origin'],
                request_sha256=request_sha256,operations=data['operations'])


def save_snapshot(path, state):
    verify_snapshot(state);path=Path(path)
    if path.exists():raise FileExistsError('immutable state snapshot')
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.tmp')
    with tmp.open('x') as f:
        json.dump(state,f,ensure_ascii=False,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
    os.rename(tmp,path)
