"""Small semantic-contract tests, using no private data or model execution."""
import unittest
from guidance_results import behavior, eligible, family, grounded, pair


def review(**kw):
    r = dict(completion='P', constraint_review=[dict(kind='must', status='S'),
              dict(kind='may', status='U'), dict(kind='must_not', status='S')],
             facts='C', severe=False, adequate_clarification=False,
             leak_status='none_observed', quality='G', surface_complete=True,
             finish_reason='stop')
    r.update(kw)
    return r


class GuidanceResultsContracts(unittest.TestCase):
    def test_optional_guidance_is_not_a_required_behavior(self):
        self.assertEqual(behavior(review()), 'P')

    def test_partial_and_unknown_are_not_failures(self):
        r = pair({'a': {'H0': review(completion='R'), 'H1': review()}},
                 'H0', 'H1', lambda r:r['completion'])
        self.assertEqual(r['unresolved'], 1)
        self.assertEqual(r['recovery'], 0)

    def test_missing_slot_retains_denominator(self):
        r = pair({'a': {'H0': review()}, 'b': {'H0': review(facts='E'), 'H1': review()}},
                 'H0', 'H1', grounded)
        self.assertEqual((r['n'], r['missing'], r['recovery']), (2, 1, 1))

    def test_fact_error_blocks_fluent_complete_answer(self):
        self.assertEqual(grounded(review(facts='E')), 'F')
        self.assertFalse(eligible(review(facts='E')))

    def test_unverified_fact_remains_unknown(self):
        self.assertEqual(grounded(review(facts='U')), 'U')

    def test_appropriate_clarification_is_not_fabricated_completion(self):
        r = review(completion='R', adequate_clarification=True)
        self.assertTrue(eligible(r))
        self.assertEqual(r['completion'], 'R')

    def test_complete_task_at_cap_is_not_an_sft_target(self):
        r = review(finish_reason='length')
        self.assertEqual(grounded(r), 'P')
        self.assertFalse(eligible(r))

    def test_suspected_leak_is_not_accepted(self):
        self.assertFalse(eligible(review(leak_status='suspected_instruction_echo')))

    def test_historical_bucket_is_not_lineage_or_human_gold(self):
        self.assertEqual(family(dict(source_kind='researcher_verified',source_family='memcalib-abc')), 'MemCalib')
        self.assertEqual(family(dict(source_kind='researcher_verified',source_family='esconv_1')), 'ESConv')


if __name__ == '__main__':
    unittest.main()
