"""Critical source-admission and optional-dependency regression checks."""
import json
from pathlib import Path
import subprocess
import sys
from metacom_pm.need_aware.adaptive_v1_data.role_closure import carriers


def case():
    return dict(case_id='test',family_id='fit-family',situation='external',variant_kind='native',
        review={'review_id':'review'},evidence=[
            dict(evidence_id='E0',role='user',text='I am unsure.'),
            dict(evidence_id='E1',role='assistant',text='Try one step.'),
            dict(evidence_id='E2',role='user',text='That helps.'),
            dict(evidence_id='E3',role='assistant',text='Later reply, unseen at reaction time.'),
            dict(evidence_id='E4',role='user',text='A later request.')],supervision={})


def test_inferred_state_is_withheld_without_preserving_compiler():
    c=case();c['supervision']['states']=[dict(kind='need_hypothesis',epistemic='inferred',
        proposition='May need a slower pace.',subject='current user',scope='session',evidence_refs=['E0'])]
    rows,admission=carriers([c])
    assert rows==[]
    assert admission[0]['reason']=='B_inferred_assertion_not_preserved'
    assert c['supervision']['states'][0]['epistemic']=='inferred'


def test_feedback_transport_never_includes_after_reaction_evidence():
    c=case();c['supervision']['feedback']=[dict(runtime_kind='accept',reaction_ref='E2',target_refs=['E1'])]
    rows,_=carriers([c]);payload=json.loads(rows[0]['messages'][0]['content'])
    assert [e['evidence_id'] for e in payload['evidence']]==['E0','E1','E2']
    assert payload['situation']=='external'
    assert len(c['evidence'])==5
    assert rows[0]['origin']['payload_kind']=='source_objects_only'


def test_multi_citation_state_not_silently_reduced():
    c=case();c['supervision']['states']=[dict(kind='self_report',epistemic='explicit',
        proposition='A joint claim requiring two turns.',subject='current user',scope='session',evidence_refs=['E0','E2'])]
    rows,admission=carriers([c]);assert not rows
    assert admission[0]['reason']=='single_citation_not_independently_sufficient'


def test_v02_help_does_not_import_optional_analysis_libraries():
    script=Path(__file__).resolve().parents[1]/'scripts/need_aware/adaptive_v1/a/v02_dev_baselines.py'
    bootstrap='''import importlib.abc,runpy,sys
class Block(importlib.abc.MetaPathFinder):
 def find_spec(self,fullname,path=None,target=None):
  if fullname.split('.')[0] in ('numpy','torch','sklearn'):
   raise ModuleNotFoundError('blocked optional analysis dependency: '+fullname)
sys.meta_path.insert(0,Block())
sys.argv=[sys.argv[1],'--help']
runpy.run_path(sys.argv[0],run_name='__main__')
'''
    result=subprocess.run([sys.executable,'-c',bootstrap,str(script)],capture_output=True,text=True)
    assert result.returncode==0,result.stderr
    assert 'usage:' in result.stdout
