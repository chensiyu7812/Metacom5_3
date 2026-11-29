"""Resilient A replay for one agreed normalized B writer interface.

A B-native semantic wire may supply the frozen deterministic decoder and request
builder, but cannot supply an already-correct state. Every state is replayed
from raw call output and lawful sources; gaps never invalidate all later tasks.
"""
from ..data.contracts import digest,text_hash
from ..data.valid_state import empty_state,writer_messages,parse_writer_delta,apply_delta
from ..data.state_failure import failure_snapshot,classify_failure
from .state_seal import jl,index,writer_positions


def replay(material,units,writers,*,messages_builder=writer_messages,decoder=None):
    banks=index(jl(material/'runtime/banks.private.jsonl'),lambda r:r['bank_id'])
    records={k:index(jl(material/'runtime'/b['history_file']),lambda r:r['source_id']) for k,b in banks.items()}
    bank_states={k:empty_state(b['owner'],b['history_family']) for k,b in banks.items()};branches={}
    snapshots={};prior={};checks=[]
    for blueprint in writer_positions(material):
        wid=blueprint['request_blueprint_id'];row=writers[wid]
        if blueprint['phase']=='initial_history_construction':
            key=blueprint['bank_id'];previous=bank_states[key];rr=records[key]
            chunk=[rr[r['source_id']] for r in blueprint['legal_user_records']];cutoff=blueprint['cutoff']
        else:
            uid=blueprint['unit_id'];u=units[uid];key=u['bank_id'];previous=branches.get(uid,bank_states[key]);rr=dict(records[key]);turn=blueprint['turn']
            prior[(uid,turn)]=previous
            for n in range(turn+1):
                q=u['user_turns'][n];r=dict(source_id=f'{uid}:u{n}',owner_id=u['owner'],speaker='user',order=u['cutoff']+2*n,original_text=q,original_text_sha256=text_hash(q));rr[r['source_id']]=r
            chunk=[rr[f'{uid}:u{turn}']];cutoff=blueprint['source_order']+1
        # Verify independent source ownership/bytes even when the worker failed.
        if any(r['owner_id']!=previous['owner'] or r['speaker']!='user' or r['order']>=cutoff or text_hash(r['original_text'])!=r['original_text_sha256'] for r in chunk):raise ValueError('trusted source identity changed')
        expected=messages_builder(previous,chunk)
        if row.get('messages') is not None and (row['messages']!=expected or row['messages_sha256']!=digest(expected)):raise ValueError('actual writer input changed')
        reason=None
        if row['status']=='completed':
            if row.get('messages') is None:raise ValueError('completed writer request is not exported')
            try:
                delta=decoder(row['output'],previous,cutoff,row['request_sha256'],chunk) if decoder else parse_writer_delta(row['output'],previous,cutoff,row['request_sha256'])
                state=apply_delta(previous,delta,rr)
            except (ValueError,KeyError,TypeError,IndexError) as error:reason=classify_failure(error)
        else:
            reason={'failed':'call_failed','timeout':'call_timeout','not_executed':'not_executed_budget'}[row['status']]
            if row.get('failure_reason')=='input_capacity':reason='input_capacity'
        if reason:
            request=row.get('request_sha256') or 'unexecuted:'+wid
            state=failure_snapshot(previous,chunk,cutoff,request,reason)
        if row.get('snapshot')!=state:raise ValueError('writer output/failure cannot replay the exported state')
        snapshots[state['snapshot_sha256']]=state
        checks.append(dict(blueprint_id=wid,technical_state=reason or 'validated_coordinates_only',semantic_fidelity='unknown',
                           previous_snapshot_preserved=True,following_positions_continue=True,coverage_gaps=len(state.get('coverage_gaps',[]))))
        if blueprint['phase']=='initial_history_construction':bank_states[key]=state
        else:branches[blueprint['unit_id']]=state
    return snapshots,prior,checks,records
