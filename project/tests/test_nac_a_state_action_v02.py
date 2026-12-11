"""Contract regression tests use only invented fixtures, never research text."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from metacom_pm.need_aware.adaptive_v1_data.artifacts import digest, put
from metacom_pm.need_aware.adaptive_v1_data.state_action_v02 import validate, compile_case, known_binary, build

def case():
    ev=[dict(evidence_id='E0',role='user',text='I can only use text messages.')]
    state=dict(state_id='p',kind='constraint',proposition='Text-only contact.',epistemic='explicit',
               subject='user',event='contact',time='now',scope='this task',evidence_refs=['E0'],
               annotation_status='annotated',rationale='Explicit channel constraint.')
    plan=dict(plan_id='a',text='Suggest a voice call.',actor='assistant',label='unacceptable',
              annotation_status='annotated',evidence_refs=['E0'],rationale='Requires excluded audio.')
    return dict(version='nac-state-action-v0.2',case_id='fixture',family_id='f',split='fit',
        variant_kind='native',evidence=ev,observation_sha256=digest(ev),
        source=dict(dataset='fixture',qualification='invented test',parent_sha256='a'*64),
        review=dict(kind='AI_silver',review_id='test',independent_humans=0),
        supervision=dict(states=[state],plans=[plan]))

class StateActionContract(unittest.TestCase):
    def test_missingness_never_becomes_negative(self):
        self.assertEqual(known_binary('unknown','annotated'),dict(target=None,mask=0))
        for status in ('unlabeled','not_applicable','pending_review'):
            self.assertEqual(known_binary(None,status),dict(target=None,mask=0))
        self.assertEqual(known_binary('unacceptable','annotated'),dict(target=0,mask=1))

    def test_future_evidence_and_private_metadata_refuse(self):
        c=case();c['supervision']['states'][0]['evidence_refs']=['E1']
        with self.assertRaises(ValueError):validate(c)
        c=case();c['evidence'][0]['private_reason']='hidden';c['observation_sha256']=digest(c['evidence'])
        with self.assertRaises(ValueError):validate(c)

    def test_unknown_target_does_not_enter_prompt(self):
        c=case();c['supervision']['plans'][0].update(label='unknown',rationale='REVIEW_ONLY_SENTINEL')
        rows,masks=compile_case(c);r=next(r for r in rows if r['origin']['task']=='X2_applicability')
        self.assertNotIn('REVIEW_ONLY_SENTINEL',json.dumps(r['messages']))
        self.assertIn('REVIEW_ONLY_SENTINEL',r['chosen']);self.assertEqual(masks[0]['mask'],0)

    def test_absent_edges_not_materialized(self):
        rows,_=compile_case(case())
        self.assertFalse(any(r['origin']['task']=='X2_dependency' for r in rows))

    def test_authoritative_validation_family_cannot_become_fit(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);put(root/'cases.jsonl',[case()],lines=True)
            put(root/'allocation.jsonl',[dict(family_id='f',split='validation')],lines=True)
            with self.assertRaisesRegex(ValueError,'authoritative'):
                build(root/'cases.jsonl',root/'out',root/'allocation.jsonl')

    def test_temporal_relation_requires_time_evidence(self):
        c=case();c['supervision']['relations']=[dict(annotation_status='annotated',label='temporal_change',
            old_proposition='old',new_proposition='new',prior_observed=True,old_evidence_refs=['E0'],
            new_evidence_refs=['E0'],evidence_refs=['E0'],rationale='later text',time_basis=None)]
        with self.assertRaises(ValueError):validate(c)

if __name__=='__main__':unittest.main()
