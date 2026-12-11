"""Synthetic tests: ID reconciliation must preserve the blinded evidence chain."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from metacom_pm.need_aware.adaptive_v1_data.artifacts import put,seal,file_sha
from metacom_pm.need_aware.adaptive_v1_data.b_exchange import import_packet

SCRIPT=Path(__file__).parents[1]/'scripts/need_aware/adaptive_v1/a/e1_reconcile_ids.py'
spec=importlib.util.spec_from_file_location('e1_reconcile_ids',SCRIPT)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


def fixture(p, generator='G'):
    put(p/'arms.jsonl',[dict(task_id='t',arm='D0',generator=generator)],lines=True)
    put(p/'packet.jsonl',[dict(blind_id='b',task_id='t',response='Invented test reply',status='completed')],lines=True)
    put(p/'stage.json',dict(status='FINAL_EXPORTED',result_kind='model',
        blind_packet_sha256=file_sha(p/'packet.jsonl'),blind_commitment='1'*64,candidates=1,
        provenance=dict(b_arms=[dict(b_arms=str(p/'arms.jsonl'),rows=1,sha256=file_sha(p/'arms.jsonl'))])))
    put(p/'requests/logical_requests.private.jsonl',[dict(task_id='t',arm='D0',logical_id='t|D0|G|c0:final',stage0_kind='final')],lines=True)
    seal(p/'requests');import_packet(p/'packet.jsonl',p/'stage.json',[p/'requests'],p/'exchange')
    put(p/'lock/receipt.json',dict(status='BLIND_RATINGS_LOCKED',map_accessed=False,
        anonymous_sha256=file_sha(p/'exchange/anonymous.private.jsonl'),ratings_sha256='2'*64))
    seal(p/'lock')


class IDReconciliation(unittest.TestCase):
    def test_identical_anonymous_without_any_map_file(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);fixture(p)
            r=module.reconcile(p/'exchange',p/'lock',p/'packet.jsonl',p/'stage.json',p/'out')
            self.assertTrue(r['anonymous_bytes_identical']);self.assertFalse(r['map_read'])
            self.assertEqual(file_sha(p/'exchange/anonymous.private.jsonl'),file_sha(p/'out/exchange/anonymous.private.jsonl'))

    def test_changed_bound_arm_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);fixture(p);(p/'arms.jsonl').write_text('{}\n')
            with self.assertRaisesRegex(ValueError,'prior stage'):
                module.reconcile(p/'exchange',p/'lock',p/'packet.jsonl',p/'stage.json',p/'out')

    def test_generator_mismatch_is_not_silently_normalized(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);fixture(p,generator='different')
            with self.assertRaisesRegex(ValueError,'alias'):
                module.reconcile(p/'exchange',p/'lock',p/'packet.jsonl',p/'stage.json',p/'out')


if __name__=='__main__':unittest.main()
