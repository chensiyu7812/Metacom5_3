"""Source-preserving skill/generic materials; case-level admission stays separate."""
from pathlib import Path

from .artifacts import digest, file_sha, put, seal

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
