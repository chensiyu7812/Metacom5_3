"""Synthetic fixtures only: protect runtime parity and positive-only admission."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts/need_aware'))
from mixed_final_interface import adapt_dev, assert_isolated
from mixed_final_fit import positive_decisions, unique_views, validate_candidate
from mixed_admit_human import packet_digest
from mixed_supervision_prepare import digest, textsha


class FinalInterfaceTests(unittest.TestCase):
    def setUp(self):
        self.r=dict(review_id='TEST',view_id='test-view',normal_messages_sha256='prompt',
                    chosen=dict(output_sha256='reply'),actual_H0_negative=dict(output_sha256='negative'),
                    current_AI_recheck=dict(status='review_source_consistency'))
        self.packet=[self.r]
        self.export=dict(schema='naa-mixed-human-review-v1',packet_sha256=packet_digest(self.packet),
                         reviewer='SYNTHETIC TEST ONLY',exported_at='test-time',
                         decisions=[dict(review_id='TEST',view_id='test-view',kind='original',
                         messages_sha256='prompt',output_sha256='reply',negative_output_sha256='negative',
                         positive='accept',negative='pending',notes='',edited_at='test-time')])

    def test_negative_pending_does_not_block_positive(self):
        self.assertEqual(len(positive_decisions(self.packet,self.export)),1)

    def test_invalid_negative_judgement_does_not_gate_g1(self):
        self.export['decisions'][0]['negative']='accept'  # no negative explanation: invalid for G2
        before=copy.deepcopy(self.export)
        self.assertEqual(len(positive_decisions(self.packet,self.export)),1)
        self.assertEqual(before,self.export)  # actual export is never rewritten

    def test_pending_natural_never_promoted(self):
        self.export['decisions'][0]['positive']='pending'
        with self.assertRaisesRegex(ValueError,'No human-accepted'):
            positive_decisions(self.packet,self.export)

    def test_review_output_identity_still_required(self):
        self.export['decisions'][0]['output_sha256']='changed'
        with self.assertRaisesRegex(ValueError,'bytes'):
            positive_decisions(self.packet,self.export)

    def test_revision_needs_real_notes(self):
        self.r.update(kind='minimal_revision',current_AI_recheck=dict(status='hold_revision_pending'))
        self.export['packet_sha256']=packet_digest(self.packet)
        self.export['decisions'][0]['kind']='minimal_revision'
        with self.assertRaisesRegex(ValueError,'explicit review notes'):
            positive_decisions(self.packet,self.export)

    def test_cross_packet_double_version_refused(self):
        with self.assertRaisesRegex(ValueError,'One target version'):
            unique_views([(self.r,{},'original-export'),(dict(self.r,kind='minimal_revision'),{},'revision-export')])

    def test_adapter_preserves_messages_omits_reference(self):
        raw=[dict(role='user',content='Unchanged evidence\n  and request.')]
        r=dict(view_id='dev',group_id='world',owner_id='owner',split='complex-natural-dev',
               source_family='source',scenario_family='scenario',source_category='implicit',
               R0_messages=raw,R1_messages=raw,provenance={},reference='NEVER EXPORT',chosen='NEVER EXPORT')
        a=adapt_dev(r)
        self.assertEqual(a['messages_by_representation'],dict(raw=raw,meta=raw))
        self.assertNotIn('reference',a);self.assertNotIn('chosen',a)

    def test_joint_dev_collision_refused(self):
        with self.assertRaisesRegex(ValueError,'collision'):
            assert_isolated([dict(owner_id='other',source_family='same')],[dict(owner_id='dev',source_family='same')])

    def test_unregistered_revision_refused(self):
        r=dict(self.r,kind='minimal_revision',normal_messages=[],normal_messages_sha256=digest([]),
               chosen=dict(output='test',output_sha256=textsha('test')))
        with self.assertRaisesRegex(ValueError,'sealed eight revisions'):
            validate_candidate(r,{}, {},{}, {})


if __name__=='__main__':unittest.main()
