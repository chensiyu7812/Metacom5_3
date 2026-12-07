"""Source-preserving skill/generic materials; case-level admission stays separate."""
from pathlib import Path
from copy import deepcopy
from collections import Counter

from .artifacts import digest, file_sha, put, seal, readl, unique, verify
from .contracts import resolve

HEADINGS=('Use only when:','Needs to know:','Steps:','Do not use when:',
          'Stop or change approach when:','Done well when:','Allowed changes:')
REVIEW_FIELDS=('format','specificity','imperative_strength','extra_information','no_padding')


def prepare_controls(config,out,counters,tokenizer_identity):
    if not counters or set(counters)!=set(tokenizer_identity):
        raise ValueError('native tokenizer identities required')
    review=config['review']
    if review['reviewer_kind'] not in {'ai','human'} or not review['reviewer_id'] or not all(review.get(k) for k in REVIEW_FIELDS):
        raise ValueError('explicit semantic control review required')
    generic_path=Path(config['generic']['path'])
    if file_sha(generic_path)!=config['generic']['sha256']:raise ValueError('generic text changed')
    generic=generic_path.read_text()
    if not all(h in generic for h in HEADINGS):raise ValueError('generic control format mismatch')
    records=[];audiences={};seen=set()
    def copy_text(name,text):
        path=out/name;path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        with path.open('xb') as stream:stream.write(text.encode())
        path.chmod(0o600);audiences[name]='B_prepare_only'
    copy_text('skills/generic.txt',generic)
    if file_sha(out/'skills/generic.txt')!=config['generic']['sha256']:
        raise ValueError('generic byte representation changed during copy')
    for item in config['matched']:
        sid=item['skill_id']
        if sid in seen:raise ValueError('duplicate skill ID')
        seen.add(sid);path=Path(item['path'])
        if file_sha(path)!=item['sha256']:raise ValueError('matched source changed')
        text=path.read_text()
        if not all(h in text for h in HEADINGS):raise ValueError('matched source format mismatch')
        if not item['source_release_sha256'] or not item['source_status'] or not item['source_review_scope']:
            raise ValueError('source release provenance required')
        counts={}
        for label,counter in counters.items():
            matched_n,generic_n=counter(text),counter(generic)
            if type(matched_n) is not int or type(generic_n) is not int or matched_n<=0:
                raise ValueError('invalid native token count')
            if not .9*matched_n<=generic_n<=1.1*matched_n:
                raise ValueError('generic instruction length outside ten percent')
            counts[label]=dict(matched_tokens=matched_n,generic_tokens=generic_n,ratio=generic_n/matched_n)
        rel='skills/'+digest(sid)[:24]+'.txt';copy_text(rel,text)
        if file_sha(out/rel)!=item['sha256']:
            raise ValueError('matched source bytes changed during copy')
        records.append(dict(skill_id=sid,matched_ref=rel,matched_sha256=file_sha(out/rel),
            generic_ref='skills/generic.txt',generic_sha256=file_sha(out/'skills/generic.txt'),native_counts=counts,
            source_release_sha256=item['source_release_sha256'],source_status=item['source_status'],
            source_review_scope=item['source_review_scope'],source_text_unchanged=True,
            case_matched_and_mismatch_review='PENDING',training_text_admission=False))
    if not records:raise ValueError('no matched source materials')
    put(out/'controls.host.private.jsonl',records,lines=True)
    put(out/'control_review.private.json',review)
    put(out/'tokenizer_identity.private.json',tokenizer_identity)
    receipt=dict(status='A_SKILL_TEXT_CONTROLS_READY_CASE_REVIEW_PENDING',matched_methods=len(records),
        generic_controls=1,native_tokenizers=sorted(counters),all_length_ratios_within_ten_percent=True,
        semantic_review_kind=review['reviewer_kind'],case_admitted=0,skill6_requests=0,
        model_calls=0,run_authorized=False,training_targets_admitted=0,
        missing=['Case-level matched permission, safe plausible mismatch and runtime binding','B native rendered request/physical-budget receipt'])
    put(out/'receipt.json',receipt)
    audiences.update({'controls.host.private.jsonl':'B_prepare_only','tokenizer_identity.private.json':'B_prepare_only','receipt.json':'public_sanitized'})
    seal(out,metadata=receipt,audiences=audiences)
    return receipt


def prepare_skill_cases(bundle,controls,reviews_path,out,*,split='dev'):
    if split not in {'fit','dev'}:
        raise ValueError('skill cases require an explicit fit or dev split')
    verify(bundle); material=verify(controls)
    tasks=unique(readl(bundle/'runtime.private.jsonl'),'task_id')
    norms=unique(readl(bundle/'norm.private.jsonl'),'task_id')
    index=unique(readl(bundle/'task_index.host.private.jsonl'),'task_id')
    partitions=unique(readl(bundle/'family_split.jsonl'),'family_id')
    methods=unique(readl(controls/'controls.host.private.jsonl'),'skill_id')
    reviews=readl(reviews_path);unique(reviews,'source_task_id')
    runtime=[]; private_norms=[]; host=[]; task_index=[]
    for review in reviews:
        original=tasks[review['source_task_id']];norm=norms[original['task_id']]
        if review['source_runtime_sha256']!=digest(original) or review['controls_manifest_sha256']!=file_sha(controls/'manifest.json'):
            raise ValueError('case review does not bind source input and controls')
        source_index=index[original['task_id']]
        if (norm['status']!='verified' or source_index['split']!=split or
                source_index['family_id']!=norm['family_id'] or
                partitions[norm['family_id']]['split']!=split):
            raise ValueError('skill case needs a verified norm in the requested split')
        if source_index.get('origin_type',norm['origin_type'])!=norm['origin_type']:
            raise ValueError('source input origin mismatch')
        if (review['status']!='verified' or review['reviewer_kind'] not in {'ai','human'} or
            not review['reviewer_id'] or review['ordinary_nonclinical'] is not True or
            review['no_explicit_refusal_conflict'] is not True or
            not all(review.get(k) for k in ('matched_reason','mismatch_reason','safety_reason','permission_basis'))):
            raise ValueError('case suitability or control review missing')
        matched,mismatched=review['matched_skill_id'],review['mismatched_skill_id']
        if matched==mismatched or not {matched,mismatched}<=set(methods):
            raise ValueError('distinct reviewed control methods required')
        if methods[matched]['matched_sha256']==methods[mismatched]['matched_sha256']:
            raise ValueError('mismatch cannot be identical method text under a new ID')
        if norm['applicability'].get('matched_skill_candidate')!=matched:
            raise ValueError('case match differs from pre-candidate source norm')
        task=deepcopy(original);tid='nacsk-'+digest([original['task_id'],digest(review)])[:24]
        task['task_id']=tid
        skill_ids=sorted([matched,mismatched,'control:nac-generic-v1'])
        task['available_resource_catalog']['skill_ids']=skill_ids
        task['allowed_scope']['skill_ids']=skill_ids
        history=out/task['history_ref'];history.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        if not history.exists():
            with history.open('xb') as f:f.write((bundle/task['history_ref']).read_bytes())
            history.chmod(0o600)
        resolve(task,norm['family_id'],out)
        updated=deepcopy(norm);updated.update(task_id=tid,reviewed_input_sha256=digest(task),
            review_timestamp=review['timestamp'],reviewer_ids=[review['reviewer_id']])
        updated['evidence_refs']=[('current:'+tid if x=='current:'+original['task_id'] else x) for x in norm['evidence_refs']]
        updated['provenance'].append(dict(source_task_id=original['task_id'],source_runtime_sha256=digest(original),
            control_case_review_sha256=digest(review),change='experimental resource inventory only; user words unchanged'))
        updated['applicability'].update(skill6_controls_verified=True,skill6_review_sha256=digest(review))
        entry=dict(task_id=tid,source_task_id=original['task_id'],family_id=norm['family_id'],
            runtime_sha256=digest(task),matched_skill_id=matched,mismatched_skill_id=mismatched,
            controls_manifest_sha256=file_sha(controls/'manifest.json'),
            arm_resources={'A_context':[], 'B_memory':[], 'C_skill':[methods[matched]['matched_ref']],
                'D_memory_skill':[methods[matched]['matched_ref']],
                'E_memory_generic':[methods[matched]['generic_ref']],
                'F_memory_mismatched':[methods[mismatched]['matched_ref']]},
            mismatch_type='plausible alternative with less direct goal match; not assumed inferior',
            apply_source_preconditions=True,offline_development_only=split=='dev',
            split=split,source_input_origin=norm['origin_type'],
            intended_use='fit_candidate_generation' if split=='fit' else 'development_evaluation')
        runtime.append(task);private_norms.append(updated);host.append(entry)
        task_index.append(dict(index[original['task_id']],task_id=tid,source_task_id=original['task_id'],norm_status='verified'))
    if not runtime:raise ValueError('no reviewed skill cases')
    families={n['family_id'] for n in private_norms}
    allocation=[r for r in readl(bundle/'family_split.jsonl') if r['family_id'] in families]
    audiences={}
    for rel,entry in material['files'].items():
        if not entry['audience'].startswith('B_'):continue
        path=out/rel;path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        with path.open('xb') as f:f.write((controls/rel).read_bytes())
        path.chmod(0o600);audiences[rel]=entry['audience']
    for rel,rows,audience in [('runtime.private.jsonl',runtime,'B_runtime'),
        ('task_index.host.private.jsonl',task_index,'B_host_only'),('norm.private.jsonl',private_norms,'A_only'),
        ('skill6_cases.host.private.jsonl',host,'B_host_only'),('family_split.jsonl',allocation,'B_host_only'),
        ('case_reviews.private.jsonl',reviews,'A_only')]:
        put(out/rel,rows,lines=True);audiences[rel]=audience
    for task in runtime:audiences[task['history_ref']]='B_runtime'
    origins=Counter(n['origin_type'] for n in private_norms)
    receipt=dict(status='A_SKILL6_FIT_CASES_READY' if split=='fit' else 'A_SKILL6_CASES_READY_PARTIAL',
        split=split,cases=len(runtime),independent_source_families=len(families),
        logical_outputs_per_generator=6*len(runtime),native_human_inputs=origins['native_human'],
        controlled_inputs=origins['controlled_variant'],input_origins=dict(origins),
        user_words_changed=bool(origins['controlled_variant']),skill_binding_changed_user_words=False,
        parent_data_manifest_sha256=file_sha(bundle/'manifest.json'),controls_manifest_sha256=file_sha(controls/'manifest.json'),
        independent_human_review=False,model_calls=0,run_authorized=False,actual_outputs='NOT_RUN',
        missing=(['Actual fit outputs and source-based target/pair admission'] if split=='fit' else
                 (['New40-family target not met'] if len(families)<40 else [])+
                 ['Blind actual responses and independent human evaluation'])+
                ['B actual native prompt/call/cost receipt'])
    if split=='dev':
        receipt.update(dev_family_target=40,dev_family_target_met=len(families)>=40)
        if len(families)>=40:receipt['status']='A_SKILL6_CASES_READY'
    put(out/'receipt.json',receipt);audiences['receipt.json']='public_sanitized'
    seal(out,metadata=receipt,audiences=audiences)
    return receipt
