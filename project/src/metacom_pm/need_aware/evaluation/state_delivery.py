"""CPU verification of actual state-experiment model inputs and handoff bytes.

Pure verification helpers: no model calls, no invented state, no authorization.
The caller must reconstruct expected messages from the frozen legal material,
replayed writer state and own-arm prior turns before invoking these checks.
"""
from collections import defaultdict
from pathlib import Path
import json
from ..data.contracts import digest,text_hash
from ..data.personamem import sha_file
from ..runtime.requests import physical_identity

READY_PROTOCOL='naa-state-joint-ready-v1'
SEAL_PROTOCOL='naa-state-joint-sealed-v1'
READY_NAME='A_STATE_JOINT_READY_FOR_B.json'
SEAL_NAME='B_STATE_JOINT_SEALED_FOR_A.json'


def verify_wire(wire,expected_messages,*,g_id,decode,chat_ids,input_cap=12000,backend_cap=16384):
    if wire['messages']!=expected_messages:raise ValueError('actual messages differ from reconstructed legal request')
    if wire['g_id']!=g_id or wire['decode']!=decode:raise ValueError('model/decode identity changed')
    ids=chat_ids(expected_messages)
    if wire['input_ids']!=ids:raise ValueError('actual token IDs do not encode expected messages')
    if wire['request_sha256']!=physical_identity(g_id,expected_messages,ids,decode):raise ValueError('physical request identity')
    if len(ids)>input_cap or len(ids)+decode['max_new_tokens']>backend_cap:raise ValueError('request capacity')
    return dict(messages_sha256=digest(expected_messages),physical_input_sha256=wire['request_sha256'],input_tokens=len(ids),
                evidence='actual messages, IDs, model and decode checked; not merely a state hash')


def verify_visible_state(messages,state_text,*,kind,state_enhanced):
    if kind not in ('control','terminal'):raise ValueError('not a response/control position')
    if not state_enhanced:
        if state_text is not None:raise ValueError('original agent cannot receive maintained state')
        return dict(state_delivered=False)
    if not isinstance(state_text,str) or not state_text:raise ValueError('missing rendered state/unknown block')
    # Same block must be visibly delivered, including empty/failed-state notices.
    if sum(m['content'].count(state_text) for m in messages)!=1:raise ValueError('state missing, duplicated or changed in actual model input')
    return dict(state_delivered=True,rendered_state_sha256=text_hash(state_text))


def verify_common_state(rows):
    groups=defaultdict(list)
    for r in rows:
        if r['arm'] in ('state_only','state_fixed','state_adaptive'):
            groups[(r['task_id'],r['turn'])].append(r)
    n=0;partial=0
    for group in groups.values():
        if len({r['arm'] for r in group})!=len(group):raise ValueError('duplicate state arm input')
        present=[r for r in group if r['status']=='completed']
        for key in ('state_snapshot_sha256','rendered_state_sha256','state_budget','state_production_policy_sha256','rs_mechanism_sha256','legal_skill_catalog_sha256'):
            values=[r.get(key) for r in present]
            if any(v is None for v in values) or len({json.dumps(v,sort_keys=True) for v in values})>1:
                raise ValueError('state arms have different or missing '+key)
        n+=len(present)==3;partial+=len(present)<3
    return dict(all_three_completed_groups=n,partial_groups=partial,comparison='actual rendered state and policy/catalog identities, paired by task and turn')


def file_ref(path):
    p=Path(path).resolve()
    if not p.is_file():raise ValueError('handoff file absent')
    return dict(path=str(p),sha256=sha_file(p))


def verify_file_ref(ref):
    if set(ref)!={'path','sha256'} or not Path(ref['path']).is_absolute():raise ValueError('handoff file reference schema')
    if sha_file(ref['path'])!=ref['sha256']:raise ValueError('handoff bytes changed')
    return Path(ref['path'])


def validate_seal_event(event,config):
    if event.get('protocol')!=SEAL_PROTOCOL or event.get('final') is not True:raise ValueError('not the final state-joint seal event')
    if event.get('result_kind')!=config['result_kind']:raise ValueError('plumbing/model boundary')
    for key in ('execution_head','manifest_sha256','bundle_sha256','material_freeze_sha256','evaluation_overlay_sha256','policy_sha256','run_id'):
        if not config.get(key) or event.get(key)!=config[key]:raise ValueError('wrong state-joint seal '+key)
    root=Path(config['sealed_root']).resolve();summary=verify_file_ref(event['export_summary'])
    if not summary.is_relative_to(root):raise ValueError('old or foreign export directory')
    return summary
