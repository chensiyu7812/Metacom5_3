"""PR55 A-side CPU preparation. Reuses NAA tasks, legal histories and locators.

No inference, fitting, test CSV, automatic semantic labels, or legacy score edits.
Every output directory is append-only at the package level: a rerun needs a new path.
"""
from collections import Counter, defaultdict
from dataclasses import replace
import json
import os
from pathlib import Path
import random
import re

from .contracts import RuntimeTask, EvidenceRecord, digest, text_hash
from .history import HistoryResolver
from .personamem import (REVISION, UPSTREAM_COMMIT, census, load_rows, load_history,
                        match_snippet, parse_literal, sha_file, write_json, write_jsonl)
from .runtime_isolation import VERSION as HISTORY_VERSION, validate as validate_history
from .short_protocol import PROTOCOL
from ..evaluation.mcq import make_options

AUTHORITY = 'a8852ac157f94f619dae5485e7b60eb0d3fbb936'
SEED = 20261202
VERSION = 'naa-resource-learning-data-v1'
SPECIAL = re.compile(r'<\|[^\n]*?\|>|<start_of_turn>|<end_of_turn>')


def jsonl(path):
    with Path(path).open() as f:
        return [json.loads(line) for line in f if line.strip()]


def new_output(path):
    path = Path(path)
    os.umask(0o077)
    path.mkdir(parents=True, exist_ok=False)
    return path


def normalized(text):
    return ' '.join(text.casefold().split())


def stable_order(items, purpose):
    return sorted(items, key=lambda x: digest([SEED, purpose, x]))


def mcq_eligibility(row):
    try:
        alternatives=parse_literal(row['incorrect_answers'])
        query=parse_literal(row['user_query'])
    except (ValueError,SyntaxError,TypeError):
        return 'unparseable_source'
    if not isinstance(alternatives,list) or len(alternatives)!=3:
        return 'not_four_options'
    options=[row['correct_answer'],*alternatives]
    if any(not isinstance(x,str) or not x.strip() for x in options): return 'empty_option'
    if len({normalized(x) for x in options})!=4: return 'duplicate_option'
    if not isinstance(query,dict) or set(query)!={'role','content'} or query['role']!='user' or not query['content'].strip():
        return 'invalid_query'
    return 'eligible'


def exposure_registry(root):
    """Conservatively exclude prepared historical input owners, not only executed ones.

    Reads runtime task lists and input plans only. Never opens predictions/scores.
    Prepared training candidates also count as previously exposed for the new split.
    """
    skip = {'venv', 'site-packages', 'tmp', 'tools', 'plot_deps', 'upstream',
            'resource_learning_20261202', '.git', '__pycache__', 'evaluation'}
    owners, files, task_ids = set(), [], set()
    def visit(obj, found):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in {'owner_id', 'persona_group', 'owner'} and isinstance(v, str) and re.fullmatch(r'pm2:\d+', v):
                    found.add(v)
                if k == 'task_id' and isinstance(v, str):
                    task_ids.add(v)
                if k not in {'messages', 'current_messages', 'options', 'raw_output'}:
                    visit(v, found)
        elif isinstance(obj, list):
            for v in obj:
                visit(v, found)
    for parent, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in skip)
        p = Path(parent)
        for name in sorted(names):
            is_task = name.startswith('tasks') and name.endswith('.jsonl') and ('runtime' in p.parts or 'task_candidates_agent' in p.parts)
            is_plan = name == 'plan.jsonl' and 'sealed' not in p.parts
            if not (is_task or is_plan):
                continue
            path = p/name
            found = set()
            for obj in jsonl(path):
                visit(obj, found)
            owners |= found
            files.append(dict(path=str(path), sha256=sha_file(path), owners=sorted(found)))
    return dict(policy='all historical prepared runtime inputs conservatively excluded',
                owners=sorted(owners), task_ids=sorted(task_ids), files=files,
                limitations='not OS isolation; input manifests can overestimate actual model exposure')


def source_path(root, overlay, ref):
    if not ref.startswith('data/chat_history_32k/') or '..' in ref.split('/'):
        raise ValueError('not an allowed train/val history path')
    return Path(root)/ref if (Path(root)/ref).exists() else Path(overlay)/ref


def history_records(path, owner, family):
    messages = load_history(path, owner)
    return messages, [EvidenceRecord(f'{family}:m{i}', f'pm2:{owner}', family, family,
        i, m['role'], 'synthetic_history_message', None, m['content'], text_hash(m['content']),
        dict(message_index=i, char_start=0, char_end=len(m['content'])))
        for i, m in enumerate(messages) if m['role'] in {'user', 'assistant'}]


def scan(source_root, overlay, historical_root, out):
    """All train/val CSV rows and available histories; no formal-test access."""
    out = new_output(out)
    source_root = Path(source_root)
    rows = {s: load_rows(source_root, s) for s in ('train', 'val')}
    registry = exposure_registry(historical_root)
    # Also resolve old canonical task IDs when historical plans omit owner fields.
    exposed = set(registry['owners'])
    for tid in registry['task_ids']:
        m = re.fullmatch(r'pm2-(train|val)-(\d+)-(mcq|generation)', tid)
        if m and int(m[2]) < len(rows[m[1]]):
            exposed.add('pm2:' + rows[m[1]][int(m[2])]['persona_id'])
    registry['owners'] = sorted(exposed)
    write_json(out/'exposure_registry.private.json', registry)
    histories, lineage = {}, []
    all_rows = [(s, i, r) for s in rows for i, r in enumerate(rows[s])]
    refs = {r['chat_history_32k_link']: r['persona_id'] for _, _, r in all_rows}
    for ref, owner in sorted(refs.items()):
        path = source_path(source_root, overlay, ref)
        family = 'pm2-' + text_hash(ref)[:20]
        if not path.is_file():
            histories[ref] = dict(status='missing', family=family, owner=owner, path=str(path))
            continue
        try:
            msgs, records = history_records(path, owner, family)
        except (ValueError, KeyError, TypeError) as exc:
            histories[ref] = dict(status='invalid_source', family=family, owner=owner,
                path=str(path), sha256=sha_file(path), reason=str(exc))
            continue
        histories[ref] = dict(status='available', family=family, owner=owner, path=str(path),
            sha256=sha_file(path), normalized_hash=digest([(m['role'], normalized(m['content'])) for m in msgs]),
            content_hash=digest(msgs), messages=len(msgs), system_messages=sum(m['role']=='system' for m in msgs),
            records=records)
    for split, index, row in all_rows:
        ref = row['chat_history_32k_link']; hist = histories[ref]
        snippet = parse_literal(row['related_conversation_snippet'])
        status, spans = match_snippet(snippet, hist.get('records', []))
        # Locator uses full roles; removed system messages may not create false adjacency.
        if spans and any(b['coordinates']['message_index'] != a['coordinates']['message_index']+1 for a,b in zip(spans,spans[1:])):
            status, spans = 'missing', []
        lineage.append(dict(task_id=f'rl-{split}-{index:05d}', source_split=split, source_row=index,
            owner_id='pm2:'+row['persona_id'], history_ref=ref, history_id=hist['family'],
            snippet_hash=digest([(m['role'],normalized(m['content'])) for m in snippet]),
            source_status=hist['status'], direct_status=status, source_spans=spans,
            query_hash=text_hash(normalized(parse_literal(row['user_query'])['content'])),
            categories={k:row[k] for k in ('who','updated','pref_type','sensitive_info')},
            prev_pref_present=bool(row['prev_pref'].strip()),mcq_eligibility=mcq_eligibility(row)))
    # Union owners sharing whole normalized histories OR full reference snippets.
    parents = {x['owner_id']:x['owner_id'] for x in lineage}
    def find(a):
        while parents[a] != a:
            parents[a] = parents[parents[a]]; a = parents[a]
        return a
    def union(a,b):
        a,b = find(a),find(b)
        if a != b: parents[max(a,b)] = min(a,b)
    seen = {}
    for x in lineage:
        h = histories[x['history_ref']]
        keys = [('snippet',x['snippet_hash'])]
        if h['status']=='available': keys += [('history',h['normalized_hash'])]
        for key in keys:
            if key in seen: union(x['owner_id'],seen[key])
            seen[key]=x['owner_id']
    exposed_groups={find(o) for o in exposed if o in parents}
    groups = defaultdict(list)
    for x in lineage:
        x['family_id']='rl-family-'+text_hash(find(x['owner_id']))[:20]
        x['historically_exposed']=find(x['owner_id']) in exposed_groups
        groups[find(x['owner_id'])].append(x)
    clean = stable_order([g for g,v in groups.items() if g not in exposed_groups and all(x['source_status']=='available' for x in v)],'split-groups')
    if len(clean)<135:
        raise ValueError(f'only {len(clean)} clean groups; cannot preserve 40 diag/25 select/20 tune and >=50 fit groups')
    assignments={g:('diag' if i<40 else 'select' if i<65 else 'tune' if i<85 else 'fit') for i,g in enumerate(clean)}
    for x in lineage:
        x['partition']=assignments.get(find(x['owner_id']),'excluded')
    selected={}
    # Balance across clusters before selecting additional tasks; outcome-blind.
    for partition,n in [('diag',500),('select',300)]:
        pools={g:stable_order([x['task_id'] for x in groups[g] if x['mcq_eligibility']=='eligible'],partition+'-rows') for g in clean if assignments[g]==partition}
        chosen=[]
        while len(chosen)<n:
            changed=False
            for g in stable_order(list(pools),partition+'-owners'):
                if pools[g] and len(chosen)<n: chosen.append(pools[g].pop(0));changed=True
            if not changed: raise ValueError('insufficient independent task positions')
        selected[partition]=chosen
    splits=dict(schema=VERSION,seed=SEED,policy='40 diag / 25 select / 20 tune source clusters; remaining clean clusters fit; all sibling rows stay reserved; task counts 500/300 unchanged',
        groups={p:sorted({x['family_id'] for x in lineage if x['partition']==p}) for p in ('fit','tune','diag','select','excluded')},
        owners={p:sorted({x['owner_id'] for x in lineage if x['partition']==p}) for p in ('fit','tune','diag','select','excluded')},
        selected_task_ids=selected, formal_test=dict(status='SEALED_NOT_READ',independence='UNVERIFIED',claimed_count=5000))
    write_json(out/'splits.json',splits)
    write_jsonl(out/'row_lineage.private.jsonl',lineage)
    write_json(out/'history_manifest.private.json',{k:{a:b for a,b in v.items() if a!='records'} for k,v in histories.items()})
    result=dict(schema=VERSION,authority_commit=AUTHORITY,revision=REVISION,upstream_commit=UPSTREAM_COMMIT,
        sources={s:dict(path=str(source_root/f'benchmark/text/{s}.csv'),sha256=sha_file(source_root/f'benchmark/text/{s}.csv')) for s in rows},
        train=census(rows['train']),val=census(rows['val']),
        train_val_owner_overlap=len({r['persona_id'] for r in rows['train']}&{r['persona_id'] for r in rows['val']}),
        train_val_history_overlap=len({r['chat_history_32k_link'] for r in rows['train']}&{r['chat_history_32k_link'] for r in rows['val']}),
        train_val_normalized_snippet_overlap=len({x['snippet_hash'] for x in lineage if x['source_split']=='train'}&{x['snippet_hash'] for x in lineage if x['source_split']=='val'}),
        histories_available=sum(h['status']=='available' for h in histories.values()),histories_total=len(histories),
        history_statuses=dict(Counter(h['status'] for h in histories.values())),
        excluded_system_messages=sum(h.get('system_messages',0) for h in histories.values()),
        historical_prepared_owners=len(exposed), exposure_manifest_count=len(registry['files']),
        groups={p:dict(owners=len(splits['owners'][p]),clusters=len(splits['groups'][p]),rows=sum(x['partition']==p for x in lineage)) for p in splits['groups']},
        locator=dict(Counter(x['direct_status'] for x in lineage)),
        mcq_eligibility=dict(Counter(x['mcq_eligibility'] for x in lineage)),
        updated_not_forget=sum(r['updated']=='True' and r['pref_type']!='ask_to_forget' for r in rows['train']),
        formal_test_answers_read=False,formal_independence_verified=False,model_calls=0,training_steps=0,paid_calls=0)
    write_json(out/'data_census.json',result)
    write_json(out/'FREEZE.json',dict(artifacts={p.name:sha_file(p) for p in sorted(out.iterdir()) if p.is_file()}))
    return result


def make_runtime(row, lineage, history, runtime_root):
    """Project only user/assistant text; keep original indices, never hidden persona."""
    msgs = load_history(history['path'],row['persona_id'])
    obj=dict(schema_version=HISTORY_VERSION,owner_id=lineage['owner_id'],source_family=lineage['history_id'],
        source_history_sha256=history['sha256'],original_cutoff=len(msgs),messages=[dict(message_index=i,
        role=m['role'],content=m['content'],original_text_sha256=text_hash(m['content'])) for i,m in enumerate(msgs) if m['role'] in {'user','assistant'}])
    ref='histories/'+digest(obj)+'.json'; path=Path(runtime_root)/ref
    if not path.exists(): write_json(path,obj)
    options,gold=make_options(row['correct_answer'],parse_literal(row['incorrect_answers']),int(digest([SEED,lineage['task_id']])[:12],16))
    task=RuntimeTask(lineage['task_id'],REVISION,lineage['source_split'],lineage['owner_id'],
        lineage['history_id'],ref,sha_file(path),len(msgs),[],parse_literal(row['user_query'])['content'],'mcq',options)
    validate_history(obj,task)
    return task,gold


def evidence_text(records):
    return '\n\n'.join(f'[{r.source_id}] {r.speaker}: {r.original_text}' for r in records)


def build_packets(source_root, census_root, out):
    """Freeze tasks and fully inspectable source-review queues; no automatic labels."""
    out=new_output(out); census_root=Path(census_root)
    rows={s:load_rows(source_root,s) for s in ('train','val')}
    lineage=jsonl(census_root/'row_lineage.private.jsonl')
    histories=json.loads((census_root/'history_manifest.private.json').read_text())
    splits=json.loads((census_root/'splits.json').read_text())
    selected={tid:p for p,ids in splits['selected_task_ids'].items() for tid in ids}
    runtime=[]; evaluation=[]; direct=[]; packets=[]
    for x in lineage:
        if x['task_id'] not in selected and not (x['partition'] in {'fit','tune'} and x['source_split']=='train'): continue
        row=rows[x['source_split']][x['source_row']];h=histories[x['history_ref']]
        if x['task_id'] in selected:
            task,gold=make_runtime(row,x,h,out/'runtime');runtime.append(task.to_dict())
            evaluation.append(dict(task_id=task.task_id, family_id=x['family_id'],owner_id=x['owner_id'],split=selected[task.task_id],
                question=task.user_query,gold_choice_id=gold,gold_text=row['correct_answer'],source_spans=x['source_spans'],
                sufficiency_status='NOT_YET_SEMANTICALLY_VERIFIED',eligible_contrast_type=[],constraint_checks=[],
                provenance=dict(source_row=x['source_row'],source_split=x['source_split'],revision=REVISION),reasons=[x['direct_status']],
                protocol=PROTOCOL,options_sha256=digest(task.options)))
            direct.append(dict(task_id=task.task_id,status=x['direct_status'],spans=x['source_spans'],diagnostic_only=True,
                allowed_arms=['diag:C','diag:Cn'],exp_id='diagnosis',arm_mapping={'diag:C':'Direct','diag:Cn':'Direct+seeded_background'},
                sufficiency='UNVERIFIED; locator is not semantic support',requires_native_cap_check=True))
        else:
            _,records=history_records(h['path'],row['persona_id'],x['history_id']);ids={s['source_id'] for s in x['source_spans']}
            located=[r for r in records if r.source_id in ids]
            packets.append(dict(**x,query=parse_literal(row['user_query'])['content'],official_chosen=row['correct_answer'],
                metadata_pref=row['preference'],metadata_prev_pref=row['prev_pref'],
                direct_records=[r.to_dict() for r in located],legal_history_file=h['path'],legal_history_sha256=h['sha256'],
                training_allowed=False,semantic_status='UNREVIEWED',metadata_is_evidence=False))
    write_jsonl(out/'runtime/runtime_dev.jsonl',runtime)
    write_jsonl(out/'evaluation/eval_dev_private.jsonl',evaluation)
    write_jsonl(out/'diagnostic/direct.jsonl',direct)
    write_jsonl(out/'evaluation/training_candidates.private.jsonl',packets)
    report=dict(runtime_tasks=len(runtime),diag=sum(x['split']=='diag' for x in evaluation),select=sum(x['split']=='select' for x in evaluation),
        direct=dict(Counter(x['status'] for x in direct)),training_candidates=len(packets),
        candidate_partitions=dict(Counter(x['partition'] for x in packets)),formal_test_read=False)
    write_json(out/'PACKET_SUMMARY.json',report)
    write_json(out/'FREEZE.json',dict(authority_commit=AUTHORITY,census_freeze_sha256=sha_file(census_root/'FREEZE.json'),
        artifacts={str(p.relative_to(out)):sha_file(p) for p in sorted(out.rglob('*')) if p.is_file()}))
    return report


def validate_training(rows):
    ids=set(); groups=defaultdict(list); splits=defaultdict(set);families=defaultdict(set)
    for r in rows:
        if r['example_id'] in ids: raise ValueError('duplicate training ID')
        ids.add(r['example_id']); groups[r['group_id']].append(r); splits[r['owner_id']].add(r['split'])
        if r.get('family_id'):families[r['family_id']].add(r['split'])
        if r['split'] not in {'fit','tune'}: raise ValueError('evaluation row in training')
        if not r['chosen'].strip() or SPECIAL.search(json.dumps([r['messages'],r['chosen'],r.get('rejected')])):
            raise ValueError('empty target or special-token injection')
        if r['pair_mask'] != bool(r.get('rejected')): raise ValueError('pair mask mismatch')
        if r.get('rejected')==r['chosen']: raise ValueError('identical chosen/rejected')
        if r['source_type']=='L2' and not r['pair_mask']: raise ValueError('L2 needs both verified targets')
        if not r['verification']['accepted']: raise ValueError('unverified example')
    if any(len(v)>1 for v in splits.values()): raise ValueError('owner crosses fit/tune')
    if any(len(v)>1 for v in families.values()): raise ValueError('source family crosses fit/tune')
    for group in groups.values():
        if any(x['source_type']=='L2' for x in group):
            if len(group)!=2 or {x['anchor'] for x in group}!={'a','b'}: raise ValueError('L2 group missing anchor')
            if group[0]['source_ids']!=group[1]['source_ids']: raise ValueError('L2 evidence differs')
            if len({x['owner_id'] for x in group})!=1: raise ValueError('L2 crosses owner')
    return dict(examples=len(rows),groups=len(groups),source_types=dict(Counter(r['source_type'] for r in rows)))
