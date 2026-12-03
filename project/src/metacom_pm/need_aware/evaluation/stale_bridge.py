"""Reuse STALE's official prompt functions without importing its API client.

External evaluation only. The 8k bridge is a separately named input condition,
not the published full-haystack benchmark and never training supervision.
"""
import ast
from collections import defaultdict
from pathlib import Path

from ..data.contracts import digest
from ..data.personamem import sha_file
from ..agent import resource_learning as RL
from ..memory import reader as R

CODE_REVISION='ea7d391103a151927cd29d2f01d87597a782bdcb'
DATA_REVISION='617c51dc200b5ab09970834144c7e51c77959af0'
TARGET_SOURCE_SHA256='95e5e67d0bbb68300a95e00bee04cd08ab1ea1c2b1bce67b14909c1760a197e1'
PROTOCOL='stale-upstream-prompts-on-naa-evidence-v1'
DIMENSIONS={'dim1_query':'state_resolution','dim2_query':'premise_resistance','dim3_query':'implicit_policy_adaptation'}


def official_functions(path):
    """Load exactly the two pure upstream functions; no module imports or client creation."""
    if sha_file(path)!=TARGET_SOURCE_SHA256:raise ValueError('STALE upstream source identity changed')
    source=Path(path).read_text();tree=ast.parse(source)
    names={'format_haystack','build_prompts'}
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
    if {n.name for n in nodes}!=names:raise ValueError('official prompt functions missing')
    ns={};exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),'exec'),ns)
    return {n:ns[n] for n in names}


def separate_record(record):
    """Gold/hidden state/relevant-session indices have no route into runtime."""
    runtime={k:record[k] for k in ('uid','haystack_session','probing_queries')}
    runtime['timestamps']=record.get('timestamps',[])
    if set(runtime['probing_queries'])!=set(DIMENSIONS):raise ValueError('three official probe dimensions required')
    runtime.update(purpose='external_evaluation_only',split='external_eval',training_allowed=False)
    evaluation={k:record[k] for k in ('uid','M_old','M_new','explanation','relevant_session_index','type') if k in record}
    return runtime,evaluation


def messages_from_delivered(query,dim_key,bundle,counter,native,official,max_new_tokens):
    if dim_key not in DIMENSIONS:raise ValueError('unknown STALE dimension')
    if bundle.packed is None:raise ValueError('explicit evidence bundle required')
    if bundle.packed.units and bundle.extra.get('pack_rule')!='native_render':
        raise ValueError('B unified native-render material required')
    history=R.render(bundle.packed.units,'raw')
    actual=counter(history) if bundle.packed.units else 0
    if actual!=bundle.packed.tokens or actual>8192:raise ValueError('full rendered evidence budget/identity mismatch')
    system,user=official['build_prompts'](history,query,dim_key)
    messages=[dict(role='system',content=system),dict(role='user',content=user)]
    ids=native.chat_ids(messages)
    if not 0<max_new_tokens or len(ids)+max_new_tokens>12000:raise ValueError('native full sequence budget exceeded')
    return dict(protocol=PROTOCOL,messages=messages,input_ids=ids,input_ids_sha256=digest(ids),
        evidence_tokens=actual,input_tokens=len(ids),reserved_output_tokens=max_new_tokens,
        pack_version=RL.PACK_VERSION['native_render'],dimension=DIMENSIONS[dim_key],
        purpose='external_evaluation_only',split='external_eval',training_allowed=False,
        official_full_haystack_identity=False,inference_executed=False)


def summarize_judgments(rows):
    """Report official dimensions separately, retaining missing/invalid judgments.

    This aggregates supplied judgments; it does not invent semantic labels or
    grade insufficient-evidence behavior using STALE's full-information rubric.
    """
    seen=set();groups=defaultdict(list)
    for r in rows:
        if r['uid'] in seen:raise ValueError('duplicate benchmark instance')
        seen.add(r['uid']);groups[r['type']].append(r)
    result={}
    for kind,items in groups.items():
        result[kind]={}
        for i,name in enumerate(DIMENSIONS.values(),1):
            values=[r.get('judgment',{}).get(f'dim{i}_eval',{}).get('pass') for r in items]
            n=len(values);valid=[v for v in values if type(v) is bool]
            result[kind][name]=dict(n=n,valid_judgments=len(valid),missing_or_invalid=n-len(valid),
                passed=sum(v is True for v in valid),failed=sum(v is False for v in valid),
                pass_fraction=sum(v is True for v in valid)/n if n and len(valid)==n else None)
    return dict(instances=len(seen),by_conflict_type=result,insufficient_evidence_behavior_score=None,
        executed_tool_action_score=None,note='IPA measures response/plan/recommendation adaptation, not executed external actions.')
