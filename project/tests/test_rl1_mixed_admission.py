"""Meaningful admission guards; fixtures are synthetic and never human records."""
import copy
import importlib.util
from pathlib import Path
import sys
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/need_aware'
sys.path.insert(0, str(SCRIPT))
from mixed_admit_human import checked_decisions, packet_digest


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.packet = [dict(review_id='TEST01', view_id='synthetic-fixture', normal_messages_sha256='prompt-hash',
                            chosen=dict(output_sha256='positive-hash'), actual_H0_negative=dict(output_sha256='negative-hash'),
                            current_AI_recheck=dict(status='review_source_consistency'))]
        self.export = dict(schema='naa-mixed-human-review-v1', packet_sha256=packet_digest(self.packet),
                           reviewer='TEST FIXTURE, NOT A REAL HUMAN JUDGEMENT', exported_at='test-time',
                           decisions=[dict(review_id='TEST01', view_id='synthetic-fixture', kind='original',
                                           messages_sha256='prompt-hash', output_sha256='positive-hash',
                                           negative_output_sha256='negative-hash', positive='pending', negative='pending',
                                           notes='', edited_at=None)])

    def test_pending_never_promoted(self):
        with self.assertRaisesRegex(ValueError, 'No human-accepted'):
            checked_decisions(self.packet, self.export)

    def test_hash_mismatch_rejected(self):
        self.export['packet_sha256'] = 'another-release'
        with self.assertRaisesRegex(ValueError, 'identity mismatch'):
            checked_decisions(self.packet, self.export)

    def test_changed_output_rejected(self):
        self.export['decisions'][0]['output_sha256'] = 'edited-output'
        with self.assertRaisesRegex(ValueError, 'bytes'):
            checked_decisions(self.packet, self.export)

    def test_real_negative_needs_reason(self):
        d = self.export['decisions'][0]
        d.update(positive='accept', negative='accept', edited_at='test-time')
        with self.assertRaisesRegex(ValueError, 'concrete error'):
            checked_decisions(self.packet, self.export)
        d['notes'] = 'Synthetic test-only error explanation'
        self.assertEqual(len(checked_decisions(self.packet, self.export)), 1)

    def test_flagged_revision_needs_explicit_notes(self):
        self.packet[0]['current_AI_recheck']['status'] = 'hold_revision_pending'
        self.export['packet_sha256'] = packet_digest(self.packet)
        self.export['decisions'][0].update(positive='accept', edited_at='test-time')
        with self.assertRaisesRegex(ValueError, 'explicit review notes'):
            checked_decisions(self.packet, self.export)

    def test_cannot_double_weight_original_and_revision(self):
        r = copy.deepcopy(self.packet[0]); r['review_id'] = 'TEST02'; r['kind'] = 'minimal_revision'
        self.packet.append(r)
        d = self.export['decisions'][0]; d.update(positive='accept', edited_at='test-time')
        e = copy.deepcopy(d); e.update(review_id='TEST02', kind='minimal_revision')
        self.export['decisions'].append(e)
        self.export['packet_sha256'] = packet_digest(self.packet)
        with self.assertRaisesRegex(ValueError, 'one accepted target version'):
            checked_decisions(self.packet, self.export)


if __name__ == '__main__':
    unittest.main()
