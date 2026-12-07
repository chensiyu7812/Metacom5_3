"""Recover public source keys and conservative exposure; never infer gold labels."""
from collections import defaultdict
import json
import tarfile

from .artifacts import digest, file_sha, put, readl, seal
from .families import normalized, components
from .public_sources import WF_REVISION, MSC_SHA, wildfeedback_index

USER_PREFERENCE_SHA="bbfce4bb706ae67c5b46abe4f853d0c5511686a50f051be0b445d4464b243079"
WINDOWS=[(i,20) for i in (900,2700,4800,8800,13800,19800)]+[(i,50) for i in (150,1450,3450,5450,7450,9450,11450,13450,15450,17450,19450,21450)]


def recover_wildfeedback(rows,registry):
    known=[r for r in registry if r['source']=='WildFeedback']
    keys={str(r['original_idx']) for r in rows}
    if not {r['original_key'] for r in known}<=keys:
        raise ValueError('recovered original_idx missing from pinned source')
    coordinate_match=all(str(rows[int(r['source_row_index'])]['original_idx'])==r['original_key'] for r in known)
    contact_rows=[i for start,n in WINDOWS for i in range(start,start+n)]
    if not coordinate_match:
        raise ValueError('source row order does not match recovered anchors; do not guess windows')
    contacts={str(rows[i]['original_idx']) for i in contact_rows}
    detailed={r['original_key'] for r in known}
    longest={}; prefixes=defaultdict(set); invalid_rows=[];invalid_keys=set();invalid_by=defaultdict(list)
    for offset,row in enumerate(rows):
        original=str(row['original_idx']); messages=[]; normalized_messages=[]
        invalid=[dict(turn_index=i,field=k,value_type=type(turn.get(k)).__name__)
                 for i,turn in enumerate(row['history']) for k in ('User','Agent') if not isinstance(turn.get(k),str)]
        if invalid:
            invalid_rows.append(dict(source_row_index=offset,original_idx=original,invalid_fields=invalid))
            invalid_by[original].append(invalid_rows[-1])
            invalid_keys.add(original)
            continue
        for turn in row['history']:
            if set(turn)!={'turn id','User','Agent'}:
                raise ValueError('history schema drift')
            for key,role in [('User','user'),('Agent','assistant')]:
                value=turn[key]
                if not isinstance(value,str):raise ValueError('non-text history value')
                messages.append(dict(role=role,content=value))
                normalized_messages.append([role,normalized(value)])
                if role=='user':prefixes[digest(normalized_messages)].add(original)
        candidate=dict(original_idx=original,source_row_index=offset,messages=messages)
        previous=longest.get(original)
        size=lambda ms:(len(ms),sum(len(m['content']) for m in ms))
        if previous is None or size(messages)>size(previous['messages']):longest[original]=candidate
    sources=[]
    for original in sorted(keys):
        native=longest.get(original)
        exposure='previously_exposed_development' if original in detailed else 'prior_screening_contact' if original in contacts else 'not_in_recovered_screening_keys'
        sources.append(dict(source_id='wildfeedback-original:'+original,original_idx=original,
            revision=WF_REVISION,config='user_preference',source_split='train',
            original_locator=dict(source_row_index=native['source_row_index'] if native else None,key=original),
            exposure=exposure,content_sha256=digest(native['messages']) if native else None,
            incomplete_history_observed=original in invalid_keys,
            invalid_history_records=invalid_by[original],
            family_basis='original_idx conversation; not a verified cross-conversation person',
            chosen_rejected_admitted=False))
    return sources,list(longest.values()),prefixes,dict(rows=len(rows),original_keys=len(keys),
        original_keys_recovered=len(detailed),coordinate_anchors_matched=len(known),
        screening_window_rows=len(contact_rows),screening_unique_original_keys=len(contacts),
        screen_window_validation='all30 recovered anchors match pinned file order; archived full720 server response unavailable; conservative contact registration',
        known_exposure_original_keys=len(contacts|detailed),invalid_history_rows=len(invalid_rows),
        keys_with_incomplete_history=len(invalid_keys),keys_without_complete_history=len(keys-set(longest)))


def recover_sources(source_root,registry_path,out):
    registry=readl(registry_path)
    path=source_root/'WildFeedback.user_preference.json'
    if file_sha(path)!=USER_PREFERENCE_SHA:raise ValueError('wrong user_preference release')
    sources,natives,prefixes,wf_receipt=recover_wildfeedback(json.loads(path.read_text()),registry)
    known={s['original_idx'] for s in sources if s['exposure'] in {'previously_exposed_development','prior_screening_contact'}}
    # Link the already inventoried preference configuration by actual input text.
    pairs_path=source_root/'WildFeedback.wildfeedback.json'
    from .public_sources import WF_SHA
    if file_sha(pairs_path)!=WF_SHA:raise ValueError('wrong preference-pair release')
    links=[]; pair_rows=json.loads(pairs_path.read_text())
    for offset,row in enumerate(pair_rows):
        key=digest([['user' if m['from']=='human' else 'assistant',normalized(m['value'])] for m in row['conversations']])
        originals=sorted(prefixes.get(key,()))
        links.append(dict(preference_row_index=offset,matched_original_idx=originals,
            direct_exposure_overlap=bool(set(originals)&known),linkage='exact_normalized_input' if originals else 'unresolved'))
    pair_index=wildfeedback_index(pair_rows,revision=WF_REVISION)
    for row,link in zip(pair_index,links):
        row['derived_from']=['wildfeedback-original:'+k for k in link['matched_original_idx']]
    linked_components=components(pair_index)
    for family,members in linked_components.items():
        offsets=[r['original_locator']['json_array_index'] for r in members]
        blocked=any(links[i]['direct_exposure_overlap'] for i in offsets)
        for i in offsets:links[i].update(family_id=family,component_exposure_overlap=blocked)
    msc=source_root/'msc_v0.1.tar.gz'
    if file_sha(msc)!=MSC_SHA:raise ValueError('wrong MSC release')
    msc_known={r['original_key']:r for r in registry if r['source']=='MSC'}
    msc_hits=[]; parsed={};anchor_match={}
    with tarfile.open(msc) as archive:
        for session in (2,3,4):
            member=f'msc/msc_dialogue/session_{session}/train.txt';n=0
            with archive.extractfile(member) as stream:
                for n,line in enumerate(stream,1):
                    row=json.loads(line);identity=row['metadata']['initial_data_id']
                    if identity in msc_known:
                        msc_hits.append(dict(original_key=identity,session=session,line=n,member=member))
                        if session==3 and n==int(msc_known[identity]['source_row_index']):anchor_match[identity]=True
            parsed[member]=n
    if set(anchor_match)!=set(msc_known):raise ValueError('MSC original-key/coordinate mismatch')
    put(out/'wildfeedback_original_source_index.private.jsonl',sources,lines=True)
    put(out/'wildfeedback_longest_history.private.jsonl',natives,lines=True)
    put(out/'wildfeedback_preference_links.private.jsonl',links,lines=True)
    put(out/'msc_recovered_exposure.private.jsonl',msc_hits,lines=True)
    receipt=dict(status='RECOVERED_SOURCE_KEYS_VERIFIED',registry_sha256=file_sha(registry_path),
        WildFeedback=dict(wf_receipt,user_preference_sha256=USER_PREFERENCE_SHA,
            preference_rows=len(links),preference_rows_linked=sum(bool(r['matched_original_idx']) for r in links),
            preference_rows_direct_exposure_overlap=sum(r['direct_exposure_overlap'] for r in links),
            preference_rows_component_exposure_overlap=sum(r['component_exposure_overlap'] for r in links),
            linked_preference_components=len(linked_components),
            linkage_unresolved=sum(not r['matched_original_idx'] for r in links)),
        MSC=dict(known_keys=len(msc_known),session3_anchors_matched=len(anchor_match),
            metadata_parsed_train_rows=parsed,cross_session_exposure_rows=len(msc_hits),
            prior62='unresolved; keep MSC training/development admission pending',test_valid_opened=False),
        train_targets_admitted=0,model_calls=0,formal_test_opened=False)
    put(out/'receipt.json',receipt);seal(out,metadata=receipt,audiences={'receipt.json':'public_sanitized'})
    return receipt
