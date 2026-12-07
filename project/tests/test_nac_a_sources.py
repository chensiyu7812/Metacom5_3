from metacom_pm.need_aware.adaptive_v1_data.artifacts import put, file_sha, readl
from metacom_pm.need_aware.adaptive_v1_data.sources import inventory


def test_new_train_does_not_override_inherited_test(tmp_path):
    paths={k:tmp_path/(k+'.jsonl') for k in ('esconv','esconv_split','esconv_split_legacy','forbidden_owners','esconv_old_fit','memcalib_fit32')}
    put(paths['esconv'],[dict(dialog=[dict(speaker='seeker',content='Synthetic legal train input')]),
                          dict(dialog='Excluded legacy test; attempting to parse its turns must fail')])
    current=[dict(dialogue_id='fixture-'+str(i),index=i,split='train',excluded_for_evoemo_overlap=False) for i in range(2)]
    put(paths['esconv_split'],current,lines=True)
    put(paths['esconv_split_legacy'],[current[0],dict(current[1],split='test')],lines=True)
    paths['forbidden_owners'].write_text('');put(paths['esconv_old_fit'],[],lines=True)
    put(paths['memcalib_fit32'],[dict(split='fit',provenance={'source_split':'train'},source_family='fixture-'+str(i),atom_supervision=[]) for i in range(32)],lines=True)
    config=dict(inputs={k:dict(path=str(p),sha256=file_sha(p)) for k,p in paths.items()},missing=[])
    out=tmp_path/'out';out.mkdir();result=inventory(config,out)
    assert result['esconv_readable_train']==1
    assert [r['source_id'] for r in readl(out/'source_index.private.jsonl')]==['fixture-0']
