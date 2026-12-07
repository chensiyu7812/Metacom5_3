"""Versioned host-only training protection for newly allocated dev/locked owners."""
import os
import tempfile

from .artifacts import file_sha, put, readl, seal, unique, verify


def build_training_guard(bundle, inherited, out):
    verify(bundle); verify(inherited)
    allocation = unique(readl(bundle/'family_split.jsonl')+readl(bundle/'aux_family_split.jsonl'), 'family_id')
    sources = readl(bundle/'source_index.private.jsonl'); unique(sources, 'source_id')
    previous = (inherited/'forbidden_owners.private.txt').read_text().splitlines()
    if len(previous) != len(set(previous)) or any(not v or v.strip() != v for v in previous):
        raise ValueError('inherited owner guard has blank/duplicate/ambiguous keys')
    old = set(previous); nonfit = set(); fit = set(); additions = []
    for source in sources:
        owner = source.get('owner_id', source['source_id'])
        if not isinstance(owner, str) or not owner or any(c.isspace() for c in owner):
            raise ValueError('invalid source owner key')
        split = allocation[source['family_id']]['split']
        if split not in {'fit', 'dev', 'locked'}:
            raise ValueError('invalid source allocation')
        if split == 'fit':
            fit.add(owner)
        else:
            nonfit.add(owner)
            if owner not in old:
                additions.append(dict(owner_id=owner, source_id=source['source_id'], family_id=source['family_id'],
                                      split=split, reason='current allocated non-fit source owner'))
    if nonfit & fit:
        raise ValueError('one owner assigned to fit and non-fit families')
    owners = sorted(old | nonfit)
    data = ('\n'.join(owners)+'\n').encode('utf-8')
    path = out/'forbidden_owners.private.txt'
    fd, temporary = tempfile.mkstemp(prefix='.nac-guard-', dir=out)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data); stream.flush(); os.fsync(stream.fileno())
        os.link(temporary, path)
    finally:
        os.unlink(temporary)
    put(out/'guard_additions.host.private.jsonl', additions, lines=True)
    receipt = dict(status='A_TRAIN_GUARD_READY', parent_data_manifest_sha256=file_sha(bundle/'manifest.json'),
        inherited_guard_manifest_sha256=file_sha(inherited/'manifest.json'),
        source_index_sha256=file_sha(bundle/'source_index.private.jsonl'),
        family_split_sha256=file_sha(bundle/'family_split.jsonl'), aux_family_split_sha256=file_sha(bundle/'aux_family_split.jsonl'),
        inherited_keys=len(old), current_nonfit_owners=len(nonfit), added_keys=len(nonfit-old), protected_keys=len(owners),
        forbidden_owners_sha256=file_sha(path), inherited_keys_removed=0,
        source_scope='Only known source-index owner bindings; missing historical exposure remains unresolved.',
        host_only=True, model_calls=0, training_steps=0, formal_test_opened=False, B_acceptance='PENDING')
    put(out/'receipt.json', receipt)
    seal(out, metadata=receipt, audiences={'forbidden_owners.private.txt':'B_host_only',
        'guard_additions.host.private.jsonl':'B_host_only', 'receipt.json':'public_sanitized'})
    return receipt
