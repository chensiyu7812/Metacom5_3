"""Admission boundary tests. Synthetic fixtures are not training or review data."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/need_aware'))
from mixed_ai_admission import reviewed_record, validate_review
from mixed_ai_final import natural_row, verify_natural_fit, recovery_actuals
from mixed_supervision_prepare import textsha


class AIAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.view=dict(view_id='TEST-view',owner_id='TEST-owner',source_family='TEST-family',
                       source_kind='implicit_state',records=[dict(source_id='TEST-source',original_text='TEST evidence')])
        self.normal=dict(R1_messages=[dict(role='user',content='TEST normal evidence and request')])
        self.actual=dict(view_id='TEST-view',arm='guide:H2',request_sha256='TEST-request',
            output='TEST complete answer.',output_sha256=textsha('TEST complete answer.'),finish_reason='eos',
            output_tokens=5,max_new_tokens=384,source_seal=dict(path='TEST seal',sha256='TEST-hash'))
        self.r=reviewed_record('TEST-review',self.view,self.normal,self.actual,
                              dict(decision='accept',reason='Synthetic fixture grounds, not a real review.'))

    def validate(self,r):
        validate_review(r,{'TEST-view':self.view},{'TEST-view':self.normal},{'TEST-request':self.actual},{})

    def test_ai_keeps_actual_owner_without_human_signature(self):
        self.validate(self.r)
        fit=natural_row(self.r)
        self.assertEqual(fit['owner_id'],'TEST-owner')
        self.assertFalse(fit['verification']['human_judgement'])
        self.assertNotIn('human_export_sha256',fit['provenance'])

    def test_family_cannot_replace_owner(self):
        self.r['owner_id']='TEST-family'
        with self.assertRaisesRegex(ValueError,'Owner'):self.validate(self.r)

    def test_ai_cannot_become_human_gold(self):
        self.r['verification']['human_judgement']=True
        with self.assertRaisesRegex(ValueError,'impersonate'):self.validate(self.r)

    def test_changed_prompt_or_output_rejected(self):
        for key in ('normal_messages_sha256',):
            r=copy.deepcopy(self.r);r[key]='changed'
            with self.assertRaises(ValueError):self.validate(r)
        r=copy.deepcopy(self.r);r['chosen']['output']+=' changed'
        with self.assertRaises(ValueError):self.validate(r)

    def test_unknown_facts_not_accepted(self):
        self.r['checks']['facts']['status']='unknown'
        with self.assertRaisesRegex(ValueError,'unresolved'):self.validate(self.r)

    def test_truncated_original_not_promoted(self):
        self.actual['finish_reason']='length'
        with self.assertRaisesRegex(ValueError,'truncated'):
            reviewed_record('TEST',self.view,self.normal,self.actual,dict(decision='accept',reason='TEST'))

    def test_one_natural_target_per_view(self):
        r=natural_row(self.r)
        with self.assertRaisesRegex(ValueError,'one natural target'):
            verify_natural_fit([r,r],{'TEST-review':self.r})

    def test_hold_does_not_enter_fit(self):
        self.r['decision']='hold';self.r['verification']['accepted']=False
        with self.assertRaisesRegex(ValueError,'accepted AI review'):
            verify_natural_fit([natural_row(self.r)],{'TEST-review':self.r})

    def test_new_length_success_does_not_rewrite_384(self):
        self.actual.update(max_new_tokens=1024,recovery_id='TEST-LR',old_request_sha256='TEST-old')
        p=natural_row(self.r)['provenance']
        self.assertFalse(p['counts_as_original_model_success'])
        self.assertFalse(p['counts_as_original_384_success'])
        self.assertTrue(p['counts_as_1024_recovery_model_success'])


if __name__=='__main__':unittest.main()
