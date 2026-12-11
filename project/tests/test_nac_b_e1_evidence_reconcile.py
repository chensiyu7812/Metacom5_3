"""E1 delivered-evidence reconciliation: the rendered records block must end at every known section header,
including the a1 assess prompt's 'Current request (label NOW)' (missing it once made 24/24 look different)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts' / 'need_aware' / 'adaptive_v1' / 'b'))
import e1_evidence_reconcile as R  # noqa: E402

REC = 'Records from earlier in your conversation history with this user.\n[H1] (message 3; said by: current user) hi'


def test_records_block_is_cut_at_final_and_assess_headers():
    final = 'Notes x\n\n' + REC + '\n\nBefore answering: ...\n\nCurrent request from the user:\nq'
    assess = 'No recent turns.\n\n' + REC + '\n\nCurrent request (label NOW):\nq\n\nHow to judge: ...'
    assert R.records_block(final) == R.records_block(assess) == REC
    assert R.records_block('no records here') is None
    assert R.request_part(final).startswith('Current request from the user')
