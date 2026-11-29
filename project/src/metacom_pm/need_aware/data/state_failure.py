"""Deterministic, auditable writer-failure transitions; no semantic oracle.

The last validated snapshot is retained on disk. A failed user-message update
cannot prove earlier entries remain current, so their *visible* status becomes
unknown instead of leaking an old value as current fact. Later scheduled calls
still run. This is a failure policy, not a state produced by a model.
"""
from copy import deepcopy
from .contracts import digest,text_hash
from .valid_state import verify_snapshot

FAILURES={'model_parse_error','model_operation_invalid','call_failed','call_timeout','input_capacity','not_executed_budget'}
CURRENCY_NOTE='Currency not established after unprocessed user messages; do not assert the old value. '


def compact_gaps(gaps):
    """Visible/writer view of unknown coverage: each gap as its message range and count (full source ids and hashes
    stay in the snapshot for audit). Joint integration fix: listing every id overflowed budgets after a few failures."""
    return [dict({k:g[k] for k in ('reason','first_order','last_order','semantic_coverage')},messages=len(g['source_ids'])) for g in gaps]


def failure_snapshot(previous, delivered, cutoff, request_sha256, reason):
    verify_snapshot(previous)
    if reason not in FAILURES or not request_sha256:raise ValueError('unknown failure transition')
    if type(cutoff) is not int or cutoff<previous['cutoff']:raise ValueError('failure cutoff')
    for r in delivered:
        if r['owner_id']!=previous['owner'] or r['speaker']!='user' or r['order']>=cutoff or text_hash(r['original_text'])!=r['original_text_sha256']:
            raise ValueError('source integrity failure cannot become ordinary writer failure')
    state=deepcopy(previous);state.pop('snapshot_sha256')
    for e in state['entries']:
        if e['status'] in ('active','unknown'):
            e['status']='unknown'
            old=e.get('unknown_reason','')                 # stated once, not re-prepended on every later failure
            e['unknown_reason']=old if old.startswith(CURRENCY_NOTE) else CURRENCY_NOTE+old
    gap=dict(request_sha256=request_sha256,reason=reason,
             source_ids=[r['source_id'] for r in delivered],source_hashes=[r['original_text_sha256'] for r in delivered],
             first_order=min((r['order'] for r in delivered),default=None),last_order=max((r['order'] for r in delivered),default=None),
             semantic_coverage='unknown',host_transition_not_model_state=True)
    state.setdefault('coverage_gaps',[]).append(gap)
    previous_was_failure=bool(previous['events'] and previous['events'][-1].get('transition')=='writer_failure')
    last_valid=previous.get('last_valid_snapshot_sha256',previous['snapshot_sha256']) if previous_was_failure else previous['snapshot_sha256']
    state.update(cutoff=cutoff,last_valid_snapshot_sha256=last_valid)
    state['events'].append(dict(transition='writer_failure',gap_sha256=digest(gap),previous_sha256=previous['snapshot_sha256']))
    state['writer_requests'].append(request_sha256);state['snapshot_sha256']=digest(state)
    return state


def classify_failure(error):
    """Only use after trusted request/source/previous-state identity checks."""
    from json import JSONDecodeError
    if isinstance(error,JSONDecodeError):return 'model_parse_error'
    if isinstance(error,(ValueError,KeyError,TypeError,IndexError)):return 'model_operation_invalid'
    raise error


def render_with_gaps(state,*,count_tokens,budget=1536):
    """Visible unknown coverage, including when no usable entry ever existed."""
    import json
    from .valid_state import render_state
    obj=json.loads(render_state(state,count_tokens=lambda _:0,budget=budget))
    # Joint integration (B, 2026-11-30): render each gap as its message range and count. Listing every source ID
    # of a long history chunk made the visible block overflow after a few failed writers (CPU plumbing finding);
    # the full source IDs/hashes stay in the snapshot for audit.
    obj['unknown_coverage']=compact_gaps(state.get('coverage_gaps',[]))
    text=json.dumps(obj,ensure_ascii=False,sort_keys=True)
    if count_tokens(text)>budget:raise ValueError('visible state plus unknown coverage exceeds budget')
    return text
