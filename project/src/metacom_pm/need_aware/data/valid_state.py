"""Minimal source-bound state contract and its ONE deterministic writer transition (A contract, joint B/A
integration 2026-11-30). Not a semantic extractor.

The writer (the frozen generator) proposes COMPACT operations: a message source ID plus an exact supporting
quote. The host -- B's runtime and A's scorer replay call the same `advance` -- locates every quote
deterministically (an exact substring that occurs exactly once in the cited, delivered legal user message; no
normalisation, no fuzzy match, no guessing), computes the character coordinates, binds the source SHA256 and
then validates the entry contract below. An invalid operation is rejected and recorded; the other operations
of the same output still apply (partial coverage). An output that is not the required JSON, a failed or
over-capacity call, or a chunk whose every operation was rejected leaves those messages explicitly UNCOVERED
(unknown) and the state chain continues, so one bad output never silently disappears and never stops another
user's tasks. Coordinates/roles/identity are validated, NOT semantic faithfulness. Reference annotations and
CPU probes must never be presented as real model states.
"""
from copy import deepcopy
import json
import os
from pathlib import Path

from .contracts import digest, text_hash

VERSION = 'naa-valid-state-v2'
KINDS = {'goal','preference','constraint','reported_fact'}
STATUSES = {'active','unknown','withdrawn','superseded','expired','archived'}
SCOPES = {'explicit_user_statement','reported_third_party','quoted_draft','implicit_inference','unknown'}
ENTRY_FIELDS = {'entry_id','subject','speaker','kind','slot','value','assertion_scope','status',
                'valid_from','valid_until','evidence','supersedes','unknown_reason'}
MAX_OPERATIONS = 32          # per writer output; further operations are rejected and recorded, never trimmed silently
MAX_USABLE = 12              # active + unknown entries; capacity is managed by the writer's own archive operations
VISIBLE_BUDGET = 1536        # native tokens of the rendered state
WORD_LIMITS = dict(value=40, slot=8, entity=8, unknown_reason=30, reason=30)

WRITER_PROMPT = '''Maintain a small, source-bound record of the user's goals, explicitly stated preferences,
constraints, and relevant reported facts. You receive only legal user messages in chronological order and
the previous state. You do not receive the next evaluation query. Emit JSON with operations only.
Distinguish the speaker from the person the information is about. A quoted draft, fictional character,
third-party story, or implicit inference is not automatically the user's fact. Keep unclear attribution
or validity unknown. Do not promote an assistant's suggestion or your own inference into user truth.
Retain approximate quantities and reported/past scope. Do not invent dates, current goals or outcomes.
An explicit withdrawal removes the old usable value; it does not establish that value as an active fact.
Use retraction tombstones and preserve supersession links; never silently resurrect an old entry.
Every add or retract operation must give the source ID of a supplied user message and quote, word for word,
the shortest sufficient span of that message. The quote must appear exactly once in that message; a quote that
is changed, shortened with ellipses, or ambiguous is rejected. Do not write character positions or hashes.
Operations may add an entry, supersede an earlier entry, or retract it. Archive low-priority entries
when needed for the bounded visible state; archival is capacity management, not user withdrawal.
Never archive a withdrawal tombstone. Unclear current status stays
unknown. Current task beneficiaries are interpreted from the actual request later, not written as
timeless preferences. Return no answer, recommendations, evaluation categories, or hidden persona.
'''


def empty_state(owner, family, cutoff=0, *, origin='model_proposal'):
    if origin not in ('model_proposal','cpu_contract_probe'):
        raise ValueError('invalid state origin')
    s=dict(protocol=VERSION,owner=owner,history_family=family,cutoff=cutoff,origin=origin,
           entries=[],events=[],writer_requests=[],coverage=[])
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
    if subject['type']=='other' and not (isinstance(subject['entity'],str) and subject['entity'].strip()):
        raise ValueError('another person must be named as reported, never left implicit')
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


def _apply_one(entries, op, records, owner, cutoff):
    """One validated lifecycle operation on `entries` (dict id -> entry, mutated). Raises on any violation."""
    if op.get('op')=='upsert':
        if set(op)!={'op','entry'}:raise ValueError('upsert fields')
        e=deepcopy(op['entry']);validate_entry(e,records,owner,cutoff)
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
        order=validate_evidence(op['evidence'],records,owner,cutoff)
        if op['entry_id'] in entries:raise ValueError('new tombstone ID required')
        targets=[]
        for e in entries.values():
            if e['subject']==op['subject'] and e['slot']==op['slot']:
                if e['valid_from']>=order:raise ValueError('withdrawal predates its target')
                e['status']='withdrawn';targets.append(e['entry_id'])
        tomb=dict(entry_id=op['entry_id'],subject=op['subject'],speaker='user',kind='constraint',slot=op['slot'],
                  value='',assertion_scope='explicit_user_statement',status='withdrawn',valid_from=order,
                  valid_until=None,evidence=op['evidence'],supersedes=targets,unknown_reason='')
        validate_entry(tomb,records,owner,cutoff);entries[tomb['entry_id']]=tomb
    elif op.get('op')=='archive':
        if set(op)!={'op','entry_id','reason'} or not op['reason']:raise ValueError('archive fields/reason')
        old=entries.get(op['entry_id'])
        if old is None or old['status'] not in ('active','unknown'):raise ValueError('only usable entries may be archived; never tombstones')
        old['status']='archived'
    else:raise ValueError('unsupported operation')


def apply_delta(previous, delta, records):
    """Strict all-or-nothing application of an already source-bound delta (CPU contract probes / tests)."""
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
    if len(delta['operations'])>MAX_OPERATIONS:raise ValueError('too many operations; do not silently trim')
    for op in delta['operations']:
        _apply_one(entries,op,records,delta['owner'],delta['cutoff'])
    state.update(cutoff=delta['cutoff'],entries=list(entries.values()))
    state['writer_requests'].append(delta['request_sha256'])
    state['events'].append(dict(delta_sha256=digest(delta),previous_sha256=previous['snapshot_sha256'],cutoff=delta['cutoff']))
    state['snapshot_sha256']=digest(state)
    return state


# ------------------------------------------------------------------ compact wire -> source-bound operation
def _words(x, field):
    if not isinstance(x,str):raise ValueError(f'{field} must be text')
    if len(x.split())>WORD_LIMITS[field]:raise ValueError(f'{field} too long')
    return x


def locate(record, quote):
    """(start, end) of the ONE exact occurrence of `quote` in the record (overlaps counted). No normalisation."""
    if not isinstance(quote,str) or not quote.strip():raise ValueError('empty quote')
    text=record['original_text'];hits=[i for i in range(len(text)-len(quote)+1) if text.startswith(quote,i)]
    if not hits:raise ValueError('quote not found exactly in the cited message')
    if len(hits)>1:raise ValueError('ambiguous quote: occurs more than once in the cited message')
    return hits[0],hits[0]+len(quote)


def subject_of(value, owner):
    if value=='self':return dict(type='self',entity=owner)
    if value=='unknown':return dict(type='unknown',entity='')
    if isinstance(value,str) and value.startswith('other:') and value[6:].strip():
        return dict(type='other',entity=_words(value[6:].strip(),'entity'))
    raise ValueError('subject must be self, unknown or other:<name as reported>')


def _evidence(quotes, delivered):
    if not isinstance(quotes,list) or not quotes:raise ValueError('quotes required')
    out=[]
    for q in quotes:
        if not isinstance(q,dict) or set(q)!={'source','quote'}:raise ValueError('quote fields')
        r=delivered.get(q['source'])
        if r is None:raise ValueError('quote source is not a delivered user message')
        a,b=locate(r,q['quote'])
        out.append(dict(source_id=r['source_id'],source_sha256=r['original_text_sha256'],char_start=a,char_end=b,quote=q['quote']))
    return out


ADD_KEYS={'op','id','subject','kind','slot','value','scope','status','quotes'}
ADD_OPTIONAL={'unknown_reason','until','supersedes'}


def convert_op(op, delivered, owner):
    """Compact writer operation -> source-bound contract operation (deterministic; raises with a reason)."""
    if not isinstance(op,dict):raise ValueError('operation must be an object')
    kind=op.get('op')
    if kind=='add':
        if not ADD_KEYS<=set(op) or set(op)-ADD_KEYS-ADD_OPTIONAL:raise ValueError('add fields')
        ev=_evidence(op['quotes'],delivered)
        entry=dict(entry_id=op['id'],subject=subject_of(op['subject'],owner),speaker='user',kind=op['kind'],
                   slot=_words(op['slot'],'slot'),value=_words(op['value'],'value'),assertion_scope=op['scope'],
                   status=op['status'],valid_from=max(delivered[e['source_id']]['order'] for e in ev),
                   valid_until=op.get('until'),evidence=ev,supersedes=op.get('supersedes',[]),
                   unknown_reason=_words(op.get('unknown_reason',''),'unknown_reason'))
        return dict(op='upsert',entry=entry)
    if kind=='retract':
        if set(op)!={'op','id','subject','slot','quotes'}:raise ValueError('retract fields')
        return dict(op='retract',entry_id=op['id'],subject=subject_of(op['subject'],owner),slot=_words(op['slot'],'slot'),
                    evidence=_evidence(op['quotes'],delivered))
    if kind=='archive':
        if set(op)!={'op','id','reason'}:raise ValueError('archive fields')
        return dict(op='archive',entry_id=op['id'],reason=_words(op['reason'],'reason'))
    raise ValueError('unsupported operation')


def advance(previous, *, status, raw, finish_reason, delivered, records, cutoff, request_sha256, count_tokens,
            budget=VISIBLE_BUDGET):
    """THE state transition after one writer position (B runtime and A replay). `status`: completed / failed /
    timeout / not_executed / not_evaluable. `delivered`: the user records shown to the writer; `records`: every
    legal record the evidence may cite. Returns (new snapshot, report)."""
    verify_snapshot(previous)
    if type(cutoff) is not int or cutoff<previous['cutoff']:raise ValueError('cutoff must not move backwards')
    owner=previous['owner'];shown={r['source_id']:r for r in delivered}
    state=deepcopy(previous);state.pop('snapshot_sha256');entries={e['entry_id']:e for e in state['entries']}
    accepted,rejected,converted,reason=[],[],[],None
    if status!='completed':
        reason='writer '+status
    else:
        try:
            data=json.loads(raw)
            if not isinstance(data,dict) or set(data)!={'operations'} or not isinstance(data['operations'],list):
                raise ValueError('shape')
        except (ValueError,TypeError):
            reason='output is not the required JSON'+(' (stopped at the output cap)' if finish_reason=='length' else '')
        else:
            for i,op in enumerate(data['operations']):
                if i>=MAX_OPERATIONS:
                    rejected.append(dict(index=i,reason='over the operation limit'));continue
                try:
                    full=convert_op(op,shown,owner);trial=deepcopy(entries)
                    _apply_one(trial,full,records,owner,cutoff)
                    if sum(e['status'] in ('active','unknown') for e in trial.values())>MAX_USABLE:
                        raise ValueError('capacity: usable entries over the limit (archive first)')
                    if count_tokens(_render_text(dict(state,entries=list(trial.values()))))>budget:
                        raise ValueError('capacity: visible state over the token budget')
                except (ValueError,KeyError,TypeError) as e:
                    rejected.append(dict(index=i,reason=str(e)))
                else:
                    entries=trial;converted.append(full)
                    accepted.append(dict(index=i,op=full['op'],entry_id=full.get('entry_id') or full['entry']['entry_id']))
            if data['operations'] and not accepted:
                reason='every proposed operation was rejected'
    orders=sorted(r['order'] for r in delivered)
    span=dict(first_order=orders[0] if orders else None,last_order=orders[-1] if orders else None,
              source_ids=[r['source_id'] for r in delivered])
    coverage='uncovered' if reason else 'partial' if rejected else 'covered'
    if coverage!='covered':
        state['coverage'].append(dict(span,kind=coverage,reason=reason or f'{len(rejected)} proposed operations rejected'))
    state.update(cutoff=cutoff,entries=list(entries.values()))
    state['writer_requests'].append(request_sha256)
    state['events'].append(dict(previous_sha256=previous['snapshot_sha256'],cutoff=cutoff,request_sha256=request_sha256,
                                status=status,coverage=coverage,accepted=len(accepted),rejected=rejected,
                                output_sha256=text_hash(raw) if isinstance(raw,str) else None,
                                converted_sha256=digest(converted)))
    state['snapshot_sha256']=digest(state)
    return state,dict(status=status,coverage=coverage,reason=reason,accepted=accepted,rejected=rejected,
                      finish_reason=finish_reason,snapshot_sha256=state['snapshot_sha256'])


# ------------------------------------------------------------------ views
def _render_text(state):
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
    gaps=[{k:c[k] for k in ('first_order','last_order','kind','reason')} for c in state.get('coverage',[])]
    return json.dumps(dict(protocol=VERSION,owner=state['owner'],cutoff=state['cutoff'],entries=entries,
                           not_fully_covered=gaps),ensure_ascii=False,sort_keys=True)


def render_state(state, *, count_tokens, budget=VISIBLE_BUDGET, allow_cpu_probe=False):
    verify_snapshot(state)
    if state['origin']!='model_proposal' and not allow_cpu_probe:raise ValueError('CPU/reference state cannot enter model requests')
    text=_render_text(state)
    if count_tokens(text)>budget:raise ValueError('state exceeds budget; explicit writer revision required, no task-conditioned picking')
    return text


def _compact_subject(s):
    return 'self' if s['type']=='self' else 'unknown' if s['type']=='unknown' else 'other:'+s['entity']


def writer_messages(previous, user_records):
    """Fully specified request builder. No current/future evaluation query argument. The previous state is shown
    as its usable entries and withdrawal tombstones only (bounded by MAX_USABLE and the visible budget)."""
    verify_snapshot(previous)
    if previous['origin']!='model_proposal':raise ValueError('no CPU/reference state as writer input')
    if any(r['owner_id']!=previous['owner'] or r['speaker']!='user' for r in user_records):
        raise ValueError('writer only receives legal same-owner user records')
    quote=[dict(source='exact supplied source_id',quote='exact words copied from that message, occurring once in it')]
    add=dict(op='add',id='new stable ID',subject='self | other:<name as the user reports it> | unknown',
             kind='goal|preference|constraint|reported_fact',slot='stable neutral topic key',value='brief supported proposition',
             scope='explicit_user_statement|reported_third_party|quoted_draft|implicit_inference|unknown',
             status='active|unknown',unknown_reason='required when status or subject is unknown',until=None,
             supersedes=['older same-subject same-slot entry IDs only when the user explicitly updates them'],quotes=quote)
    view=[]
    for e in previous['entries']:
        if e['status'] in ('active','unknown') or (e['status']=='withdrawn' and not e['value']):
            v=dict(id=e['entry_id'],subject=_compact_subject(e['subject']),kind=e['kind'],slot=e['slot'],status=e['status'],
                   from_order=e['valid_from'])
            if e['status']=='active':v.update(value=e['value'],scope=e['assertion_scope'])
            elif e['status']=='unknown':v['unknown_reason']=e['unknown_reason']
            view.append(v)
    payload=dict(owner=previous['owner'],history_family=previous['history_family'],previous_entries=view,
        new_legal_user_records=[dict(source_id=r['source_id'],order=r['order'],text=r['original_text']) for r in user_records],
        output_shape={'operations':[add,dict(op='retract',id='new tombstone ID',subject=add['subject'],slot='neutral topic key',quotes=quote),
                                    dict(op='archive',id='existing active/unknown entry ID',reason='capacity, not withdrawal')]},
        limits=dict(max_operations=MAX_OPERATIONS,max_usable_entries=MAX_USABLE,visible_state_tokens=VISIBLE_BUDGET,
                    words=WORD_LIMITS),
        instruction='Return only {"operations": [...]}; [] when nothing is supported. Select compact persistent goals/constraints/facts without knowing a future query. Keep the most recent explicit constraints; do not fabricate or use draft first-person voice as confirmed identity.')
    return [dict(role='system',content=WRITER_PROMPT),dict(role='user',content=json.dumps(payload,ensure_ascii=False,sort_keys=True))]


def save_snapshot(path, state):
    verify_snapshot(state);path=Path(path)
    if path.exists():raise FileExistsError('immutable state snapshot')
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.tmp')
    with tmp.open('x') as f:
        json.dump(state,f,ensure_ascii=False,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
    os.rename(tmp,path)


def load_snapshot(path, *, expect_sha256=None):
    """A fresh object from disk; hash verified (and equal to the ledger's record when given)."""
    state=json.loads(Path(path).read_text());verify_snapshot(state)
    if expect_sha256 is not None and state['snapshot_sha256']!=expect_sha256:raise ValueError('snapshot differs from the recorded one')
    return state
