#!/usr/bin/env python3
"""Local, metadata-only census of acquired NAC sources; no admission by counts."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import tarfile

from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, file_sha, put, readl, seal


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--naa',type=Path,required=True);p.add_argument('--new',type=Path,required=True)
    p.add_argument('--esconv',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();old=a.naa/'20261207';A=old/'nac_a_v1';B=old/'nac_v1/b';entries=[]
    def add(name,files,revision,units,origin,license,status,uses,overlap,fields):
        entries.append(dict(source=name,revision=revision,files=[dict(local_path=str(f),name=f.name,
            sha256=file_sha(f),bytes=f.stat().st_size) for f in files],units=units,origin=origin,
            terms=license,training_status=status,possible_tasks=uses,overlap=overlap,raw_fields=fields,
            public_raw_redistribution=False))
    r0=json.loads((a.new/'r0/source_inventory.json').read_text())
    for src,repo,units in [('thoughttrace','SCAI-JHU/ThoughtTrace',{'root_conversations':2155,'source_users':1058}),
                           ('prism','HannahRoseKirk/prism-alignment',{'root_conversations':8011,'source_users':1396})]:
        root=a.new/'raw'/src;receipt=json.loads((root/'download_receipt.json').read_text())
        add(src,list(root.glob('*.jsonl'))+[root/'README.md'],receipt[0]['revision'],units,
            'human user with model assistant; private annotations and ratings are external evidence',
            {'human':'CC-BY-4.0','model':'PRISM CC-BY-NC-4.0 plus provider terms; ThoughtTrace provider terms not independently cleared',
             'attribution':repo,'review_basis':'pinned downloaded dataset card; not commercial deployment clearance'},
            '100 first-user current-goal silver rows admitted per source; model replies not newly admitted',
            ['request','feedback_candidate','response_candidate'],
            'Data-R0 joins source users and long exact openings; known exposure excluded; incomplete historic previews prevent certified-unseen claim',
            ['id/messages/type/content/reasons/reactions' if src=='thoughttrace' else 'user_id/conversation_id/conversation_history/turn/role/if_chosen/score'])
    archive=old/'nac_a_m1_sources/msc_v0.1.tar.gz';msc=[]
    exposed={r['original_key'] for r in readl(A/'recovered_sources_m1b_v3/msc_recovered_exposure.private.jsonl')}
    with tarfile.open(archive) as tf:
        for member in tf.getmembers():
            if '/msc_dialogue/session_' not in member.name or not member.name.endswith('/train.txt'):continue
            for line,raw in enumerate(tf.extractfile(member)):
                r=json.loads(raw);key=r['metadata']['initial_data_id']
                msc.append(dict(source_id='msc:'+key,root_key=key,member=member.name,line=line,
                    content_sha256=digest(r),known_historical_exposure=key in exposed,
                    persona_fingerprints=[digest(x) for x in r['init_personas']],
                    previous_sessions=len(r['previous_dialogs']),turns=len(r['dialog'])))
    roots={r['root_key'] for r in msc};root_rows={k:[r for r in msc if r['root_key']==k] for k in roots}
    # All remain held. This is a structure/rights screen, not an invented semantic pilot.
    sample=sorted(roots-exposed,key=lambda k:digest([20261211,'MSC-metadata',k]))[:50]
    msc_pilot=[dict(root_key=k,source_rows=[{x:r[x] for x in ['member','line','content_sha256']} for r in root_rows[k]],
        decision='HOLD',reason='Original data license not located; historic 62-task exposure is not fully recovered; persona cross-root closure pending',
        semantic_review=False,independent_family_verified=False,training_rows=0) for k in sample]
    add('MSC',[archive], 'ParlAI msc_v0.1 archive by SHA256',
        {'train_session_rows':len(msc),'train_root_ids':len(roots),'metadata_screened_roots':len(sample),
         'independent_people':None,'known_exposed_roots_recovered':len(exposed)},
        'human-human role-play, recurring personas; not verified real longitudinal lives',
        {'data_license':'UNRESOLVED in original release; code MIT is not a data grant','url':'https://parl.ai/projects/msc/'},
        'HELD before semantic admission', ['state','time','applicability','ordinary_chat'],
        'Session roots and persona reuse must be joined; Personal Facts is derivative; old MSC62 provenance incomplete',
        ['metadata.initial_data_id','metadata.session_id','personas','init_personas','dialog','previous_dialogs'])
    esca=B/'ext_assets_v1/src_esca/repo/data/annotated_esconv_with_states.json'
    escot=B/'ext_assets_v1/src_escot/repo/data/train.json'
    esconv=json.loads(a.esconv.read_text());esca_rows=json.loads(esca.read_text());escot_rows=json.loads(escot.read_text())
    add('ESConv',[a.esconv,A/'inventory_m0/esconv_train.private.jsonl'],file_sha(a.esconv),
        {'root_dialogues':len(esconv),'original_allowed_train_roots':835},'human support conversation; role-play/coached context',
        {'scope':'academic noncommercial research; upstream attribution; no deployment clearance','url':'https://github.com/thu-coai/Emotional-Support-Conversation'},
        'Previously reviewed fit admissions reused with exact hashes; source ratings are not outcome truth',
        ['request','behavior','response','feedback','controlled_change_keep'],
        'Existing native splits, family graph, ESCA/ESCoT source links and B validation retained',
        ['dialog.speaker/content/annotation.strategy/annotation.feedback','situation (privileged; excluded from runtime)'])
    add('ESCA',[esca],'04984f1df04876182816ddfda7ad5e0cfe612b41',{'annotated_ESConv_roots':len(esca_rows)},
        'ESConv-derived model/state annotations; not new independent humans',
        {'code':'MIT','source_data':'ESConv academic noncommercial conditions'},'Candidate only; retrospective states not prefix gold',
        ['state_candidate','need_candidate'],'Same ESConv roots; ext_assets_v2 links retained',['index','dialog','situation','turn_sum'])
    add('ESCoT',[escot],'97926a05509fe003de832a066af8a268231813b2',{'train_rows':len(escot_rows),'protected_val_test_rows':513},
        'ESConv-derived cognitive annotations',{'data_license':'UNRESOLVED'},'HELD',
        ['state_candidate','behavior_candidate'],'Join ESConv roots; do not count annotation rows as new families',['id','original_data','cot_data'])
    entries.append(dict(source='FADO',revision=None,files=[],training_status='UNAVAILABLE',
        attempts=[dict(url='https://github.com/Thedatababbler/FADO',result='GitHub API 404 and git clone exit 128 repository not found')],
        lawful_fallback='Existing ESConv feedback annotations acquired and source-linked; no separate FADO corpus assumed',
        independent_families_added=0,public_raw_redistribution=False))
    pm=a.naa/'20261127/source/benchmark/text/train.csv'
    with pm.open() as f:
        reader=csv.DictReader(f);fields=reader.fieldnames;personas=Counter(r['persona_id'] for r in reader)
    add('PersonaMem-v2',[pm,a.naa/'20261127/artifacts/source_manifest.json'],'ed956dea41521fc4499acbc63f966e0fd3c053ba',
        {'native_train_rows':sum(personas.values()),'native_train_personas':len(personas)},'LLM synthetic histories/personas and targets',
        {'license':'CC-BY-4.0 per pinned source card'},'No newly admitted rows; prior train/val/persona78 exposure guards required',
        ['preference','revision','applicability'],'Native train personas are not globally disjoint from val/test; 78 overlap previously found',fields)
    wf=old/'nac_a_m1_sources/WildFeedback.wildfeedback.json';w=json.loads(wf.read_text())
    add('WildFeedback',[wf],'8b1a3e530b949d6aacfad6ba8912e209a05bc846',
        {'release_rows':len(w),'historical_prefix_components':14099,'verified_user_ids':None},
        'real user feedback/prefixes; chosen/rejected are released model replies',
        {'license':'ODC-By; retain upstream attributions'},'24 historically quality-reviewed model responses retained across fit/validation',
        ['feedback','request','response_candidate'],'Recovered original-key links required; 3127 preference rows unresolved; no real user isolation claim',list(w[0]))
    en=a.naa/'20261127/upstream/ENPMR-Bench/data/pmr_bench_w_history_final.json';er=json.loads(en.read_text())
    add('ENPMR-Bench',[en],'f46921bc42c14c1cc57d68a364bee7a3a7dcc1d2',
        {'personas':len(er),'dialogues':sum(len(r['dialog']) for r in er),'memories':sum(len(r['memory_bank']) for r in er)},
        'constructed persona/need/memory benchmark',{'license':'No explicit LICENSE located','url':'https://github.com/xingqwq/ENPMR-Bench'},
        'HELD: permission and target as-of time unresolved',['need_memory_relation_candidate'],
        'Benchmark protected; incorrect xingqgw URL in prior plan corrected to actual xingqwq repository',list(er[0]))
    mem=a.naa/'resource_learning_20261203_v21/behavior_learning_revision/a/selection_v1/MEMCALIB_SOURCE_RECORDS.private.jsonl'
    add('MemCalib',[mem],'70050dd3fe824ad66c156a5bf67f87944ef38cd7',{'inherited_fit_families':32,'inherited_native_atoms':519},
        'synthetic memory perturbation/native u_star labels; source person identity not verified',
        {'license':'CC-BY-SA-4.0 plus upstream MIT/Apache-2.0 attribution per inherited record'},
        '519 historical atoms retained; 432 fit and 87 B validation; label integrity, not new semantic audit',
        ['memory_influence','over_under_use'],'All old protected and reserve keys remain excluded',['source_record','query','memory','u_star (via inherited record)'])
    pf=a.new/'raw/personal_facts_msc';meta=json.loads((pf/'hub_metadata.json').read_text())
    schema=json.loads((pf/'schema_receipt.json').read_text())
    add('Personal Facts (MSC)',[pf/'README.md',pf/'data/train-00000-of-00001.parquet'],meta['sha'],
        {'native_train_rows':schema['rows'],'full_annotation_rows_card':2779},'manual fact annotation derived from MSC role-play',
        {'license':'CC-BY-SA-4.0 annotation card; original MSC source rights remain separately unresolved'},
        'HELD pending source-root linkage and MSC exposure closure',['subject','time','validity','scope'],
        'Not new independent families; original MSC roots need linkage',schema['columns'])
    entries.append(dict(source='MemAdapter',training_status='REFERENCE_ONLY',files=[],
        terms={'data_code_permission':'prior B record unresolved; no new training data admitted'},
        evidence='Existing resource_learning_run.py bridge and B_W3_DECISION3; not an additional source corpus',independent_families_added=0))
    a.out.mkdir(parents=True,exist_ok=False)
    put(a.out/'source_inventory.json',dict(stage='Data-R0',sources=entries,new_source_census=r0))
    put(a.out/'msc_metadata.private.jsonl',msc,lines=True);put(a.out/'msc_pilot_screen50.private.jsonl',msc_pilot,lines=True)
    incident=a.naa/'resource_learning_20261203_v21/behavior_learning_revision/a/SOURCE_INVENTORY.private.json'
    put(a.out/'exposure_addendum.json',dict(incident='Old candidate source inventory metadata accidentally displayed in this A session; no original answer/history intentionally opened',
        file_sha256=file_sha(incident),action='Do not certify any listed old reserve candidate as newly unseen; preserve original exclusions. New TT/PRISM reserves unaffected by this old-file incident.',
        newly_disclosed_human_gold=False,formal_reserve_certification='PENDING full historical exposure reconciliation'))
    seal(a.out,metadata=dict(stage='Data-R0',sources=len(entries),training_admission_by_count=False))
    print(json.dumps(dict(sources=len(entries),MSC_train_rows=len(msc),MSC_roots=len(roots),MSC_screened=len(sample))))


if __name__=='__main__':main()
