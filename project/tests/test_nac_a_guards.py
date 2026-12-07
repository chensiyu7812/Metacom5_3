from pathlib import Path
import pytest

from metacom_pm.need_aware.adaptive_v1_data.artifacts import put,readl,seal,verify,file_sha
from metacom_pm.need_aware.adaptive_v1_data.guards import build_training_guard


def fixtures(tmp_path,collision=False):
    data=tmp_path/'data';data.mkdir();old=tmp_path/'old';old.mkdir()
    put(data/'family_split.jsonl',[dict(family_id=f,split=s) for f,s in [('fit-f','fit'),('dev-f','dev'),('locked-f','locked')]],lines=True)
    put(data/'aux_family_split.jsonl',[dict(family_id='aux-f',split='fit')],lines=True)
    put(data/'source_index.private.jsonl',[
        dict(source_id='fit-source',owner_id='fit-owner',family_id='fit-f'),
        dict(source_id='dev-source',owner_id='fit-owner' if collision else 'dev-owner',family_id='dev-f'),
        dict(source_id='locked-source',owner_id='locked-owner',family_id='locked-f'),
        dict(source_id='aux-source',owner_id='aux-owner',family_id='aux-f')],lines=True)
    seal(data);(old/'forbidden_owners.private.txt').write_text('legacy-owner\n');seal(old)
    return data,old


def test_guard_adds_nonfit_owners_without_deleting_prior_keys_or_mutating_seals(tmp_path):
    data,old=fixtures(tmp_path);before=file_sha(old/'manifest.json');out=tmp_path/'new';out.mkdir()
    r=build_training_guard(data,old,out)
    assert r['inherited_keys']==1 and r['added_keys']==2 and r['protected_keys']==3
    assert (out/'forbidden_owners.private.txt').read_text().splitlines()==['dev-owner','legacy-owner','locked-owner']
    assert {x['split'] for x in readl(out/'guard_additions.host.private.jsonl')}=={'dev','locked'}
    assert verify(out)['files']['forbidden_owners.private.txt']['audience']=='B_host_only'
    assert file_sha(old/'manifest.json')==before and verify(old) and verify(data)
    later=tmp_path/'later';later.mkdir();assert build_training_guard(data,out,later)['added_keys']==0
    assert (later/'forbidden_owners.private.txt').read_bytes()==(out/'forbidden_owners.private.txt').read_bytes()


def test_guard_rejects_owner_split_collision_before_publication(tmp_path):
    data,old=fixtures(tmp_path,collision=True);out=tmp_path/'new';out.mkdir()
    with pytest.raises(ValueError,match='fit and non-fit'):build_training_guard(data,old,out)
    assert not list(out.iterdir())
