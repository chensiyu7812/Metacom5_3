"""Source-bound WildFeedback fit candidates; released rankings are not gold."""
from collections import Counter
from copy import deepcopy
import json

from .artifacts import digest, file_sha, put, readl, seal, unique, verify
from .build import SYSTEM
from .families import allocate, components, normalized
from .near_duplicates import near_links
from .public_sources import WF_REVISION, WF_SHA, WF_CARD_SHA, wildfeedback_index


def messages_of(row):
    return [dict(role='user' if m['from']=='human' else 'assistant',content=m['value'])
            for m in row['conversations']]


def input_key(messages):
    return digest([[m['role'],normalized(m['content'])] for m in messages])


def validate_release(metadata, row_count):
    repo=metadata['pinned_repository']['response']
    splits=metadata['splits']['response']
    info=metadata['preference_info']['response']
    if repo['sha']!=WF_REVISION or repo['id']!='microsoft/WildFeedback':
        raise ValueError('wrong pinned WildFeedback repository')
    if splits.get('pending') or splits.get('failed') or info.get('partial'):
        raise ValueError('incomplete official split metadata')
    actual={(r['dataset'],r['config'],r['split']) for r in splits['splits']}
    if ('microsoft/WildFeedback','wildfeedback','train') not in actual:
        raise ValueError('released preference train split not verified')
    if set(info['dataset_info']['splits'])!={'train'} or (
            info['dataset_info']['splits']['train']['num_examples']!=row_count):
        raise ValueError('official train row count mismatch')


def reconcile_rows(index, links, originals, duplicate_edges, *, check):
    """Close every exclusion across original IDs, prefixes and duplicate links."""
    rows=deepcopy(index);by=unique(rows,'source_id')
    links=unique(links,'preference_row_index');originals=unique(originals,'original_idx')
    if set(links)!=set(range(len(rows))):raise ValueError('incomplete preference linkage')
    for r in rows:
        link=links[r['original_locator']['json_array_index']]
        keys=link['matched_original_idx'];reasons=[]
        if not keys:reasons.append('unresolved original conversation coordinates')
        if link['component_exposure_overlap']:reasons.append('recovered screening exposure component')
        if any(k not in originals for k in keys):raise ValueError('unknown original key in recovered link')
        if any(originals[k]['incomplete_history_observed'] for k in keys):
            reasons.append('incomplete source history observed')
        if any(originals[k]['exposure']!='not_in_recovered_screening_keys' for k in keys):
            reasons.append('original conversation previously exposed')
        r.update(derived_from=['wildfeedback-original:'+k for k in keys],
                 excluded_reasons=reasons,source_split='train',
                 exposure='verified_unexposed',exposure_check=check,matched_original_idx=keys)
    for edge in duplicate_edges:
        for a,b in [(edge['a'],edge['b']),(edge['b'],edge['a'])]:
            if a in by:
                by[a].setdefault('reviewed_near_duplicate_ids',[]).append(b)
                if b not in by:by[a]['excluded_reasons'].append('overlap with existing ESConv source')
    for family,members in components(rows).items():
        blocked=sorted({s for r in members for s in r['excluded_reasons']})
        for r in members:
            r['family_id']=family
            r['excluded_reasons']=blocked
            r['exposure']='quarantined_component' if blocked else 'verified_unexposed'
            keys=r['matched_original_idx']
            r['owner_id']='wildfeedback-original:'+keys[0] if len(keys)==1 else 'wildfeedback-component:'+family
            r['owner_basis']='released conversation key or conservative component; not a verified person'
            r['train_eligible']=False
    return rows


def candidate_rows(rows, sources, allocation):
    splits={r['family_id']:r['split'] for r in allocation};out=[]
    for source in sources:
        if splits[source['family_id']]!='fit':continue
        if source['excluded_reasons'] or source['exposure']!='verified_unexposed':
            raise ValueError('unresolved or exposed source assigned to fit')
        offset=source['original_locator']['json_array_index'];raw=rows[offset]
        messages=messages_of(raw);tid='nac-wf-'+digest([source['family_id'],messages])[:24]
        out.append(dict(candidate_id=tid+'-preferred-'+str(offset),task_id=tid,
            family_id=source['family_id'],split='fit',source_id=source['source_id'],
            owner_id=source['owner_id'],messages=[dict(role='system',content=SYSTEM),*messages],
            response=raw['chosen']['value'],source_turn=len(messages),prompt_source_turn=len(messages)-1,
            origin_type='released_model_response_origin_unspecified',source_only=True,
            source_revision=source['revision'],source_content_sha256=source['content_sha256'],
            exposure=source['exposure'],exposure_check=source['exposure_check'],
            target_sha256=digest(raw['chosen']['value']),semantic_admission='pending',
            source_ranking='preferred in release, not quality truth or a same-input model negative',
            user_feedback_scope='source contains real user interactions; not verified longitudinal support or independent human quality ratings'))
    unique(out,'candidate_id')
    return out


def prepare_wildfeedback(bundle,recovered,inventory,source_root,metadata_path,out,*,fit_count=120,dev_count=20):
    if fit_count < 1 or dev_count < 0:raise ValueError('invalid family allocation counts')
    original=verify(bundle);verify(recovered);verify(inventory)
    path=source_root/'WildFeedback.wildfeedback.json';card=source_root/'WildFeedback.README.md'
    if file_sha(path)!=WF_SHA or file_sha(card)!=WF_CARD_SHA:raise ValueError('wrong pinned release/card')
    raw=json.loads(path.read_text());metadata=json.loads(metadata_path.read_text())
    validate_release(metadata,len(raw))
    index=wildfeedback_index(raw,revision=WF_REVISION)
    links=readl(recovered/'wildfeedback_preference_links.private.jsonl')
    link_by=unique(links,'preference_row_index')
    # One representative per exact normalized input; aliases already share a component.
    representatives={}
    for source,row in zip(index,raw):
        msgs=messages_of(row);key=input_key(msgs)
        representatives.setdefault(key,dict(source_id=source['source_id'],messages=msgs,
            known_component=link_by[source['original_locator']['json_array_index']]['family_id']))
    esconv=readl(inventory/'esconv_train.private.jsonl');exact_cross=[]
    for row in esconv:
        for i,m in enumerate(row['messages']):
            if m['role']=='user':
                hit=representatives.get(input_key(row['messages'][:i+1]))
                if hit:exact_cross.append(dict(a=hit['source_id'],b=row['source_id'],
                    purpose='exact normalized cross-source prefix exclusion'))
    inputs=list(representatives.values())+[dict(r,known_component='esconv:'+r['source_id']) for r in esconv]
    near,near_receipt=near_links(inputs)
    check=dict(recovered_manifest_sha256=file_sha(recovered/'manifest.json'),
        scope='Not in recovered WildFeedback30 or720 contact windows, unresolved/incomplete components, linked preference components or conservative duplicate closure; cross-source check limited to available835 ESConv train records; unknown cross-conversation user identity remains unknown.',
        source_train_metadata_sha256=file_sha(metadata_path))
    sources=reconcile_rows(index,links,readl(recovered/'wildfeedback_original_source_index.private.jsonl'),near+exact_cross,check=check)
    allocation=allocate(sources,fit_count=fit_count,dev_count=dev_count)
    partitions={r['family_id']:r['split'] for r in allocation}
    for r in sources:r['train_eligible']=partitions[r['family_id']]=='fit'
    candidates=candidate_rows(raw,sources,allocation)
    existing_sources=readl(bundle/'source_index.private.jsonl');existing_candidates=readl(bundle/'native_candidates.private.jsonl')
    unique(existing_sources+sources,'source_id');unique(existing_candidates+candidates,'candidate_id')
    existing_alloc=readl(bundle/'family_split.jsonl');unique(existing_alloc+allocation,'family_id')
    replacements={'source_index.private.jsonl':existing_sources+sources,
        'native_candidates.private.jsonl':existing_candidates+candidates,
        'family_split.jsonl':existing_alloc+allocation}
    audiences={}
    for rel,entry in original['files'].items():
        if rel=='receipt.json':continue
        audiences[rel]=entry['audience']
        if rel in replacements:put(out/rel,replacements[rel],lines=True)
        else:
            target=out/rel;target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            with target.open('xb') as stream:stream.write((bundle/rel).read_bytes())
            target.chmod(0o600)
    put(out/'wildfeedback_candidates.private.jsonl',candidates,lines=True)
    put(out/'wildfeedback_duplicate_links.private.jsonl',near+exact_cross,lines=True)
    put(out/'wildfeedback_release_metadata.private.json',metadata)
    receipt=dict(status='A_WILDFEEDBACK_FIT_CANDIDATES_READY_FOR_REVIEW',
        parent_manifest_sha256=file_sha(bundle/'manifest.json'),recovered_manifest_sha256=file_sha(recovered/'manifest.json'),
        revision=WF_REVISION,source_sha256=WF_SHA,card_sha256=WF_CARD_SHA,
        source_rows=len(sources),new_family_splits=dict(Counter(r['split'] for r in allocation)),
        eligible_source_components=len({r['family_id'] for r in sources if not r['excluded_reasons']}),
        quarantined_source_rows=sum(bool(r['excluded_reasons']) for r in sources),
        fit_candidates=len(candidates),fit_candidate_families=len({r['family_id'] for r in candidates}),
        near_duplicate_audit=near_receipt,exact_cross_source_links=len(exact_cross),
        source_original_key_linkage='required for every component member; incomplete/exposed/unresolved components locked',
        target_origin='released preference responses may be model-generated; not human-authored targets',
        source_ranking_is_quality_gold=False,targets_admitted=0,pairs_admitted=0,
        existing_family_split_changed=False,runtime_changed=False,formal_test_opened=False,model_calls=0)
    put(out/'receipt.json',receipt);audiences['receipt.json']='public_sanitized';seal(out,metadata=receipt,audiences=audiences)
    return receipt
