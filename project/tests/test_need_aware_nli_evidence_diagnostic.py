"""Small interface checks; not a semantic benchmark or a model invocation."""
import importlib.util
from pathlib import Path

P = Path(__file__).resolve().parents[1]/'scripts/need_aware/nli_evidence_diagnostic.py'
S = importlib.util.spec_from_file_location('evidence_diagnostic', P)
m = importlib.util.module_from_spec(S)
S.loader.exec_module(m)

def test_automatic_context_uses_only_ids_and_neighbors():
    refs = ['H1', 'H2', 'H3', 'CURRENT_QUERY']
    claim = {'evidence':[{'source_ref':'H2', 'quote':'distorted original'}]}
    assert m.automatic_refs(claim, refs) == ['H1', 'H2', 'H3']
    assert m.automatic_refs({'evidence':[]}, refs) == ['H3', 'CURRENT_QUERY']
    assert claim['evidence'][0]['quote'] == 'distorted original'

def test_scope_prefix_cannot_replace_the_actual_statement_or_bad_fields():
    c = {'statement':'An unchanged assertion.', 'subject':'user', 'time':'past', 'condition':'H1'}
    assert m.hypothesis(c) == c['statement']
    scoped = m.hypothesis(c, True)
    assert scoped.endswith('Statement: ' + c['statement'])
    assert '"past"' in scoped and '"H1"' in scoped

def test_neutral_and_original_unknown_are_not_accepted_as_truth():
    assert not m.accepted('neutral', 'source_determined')
    assert not m.accepted('entailment', 'unknown')
    assert m.accepted('entailment', 'inferred')

def test_cache_is_whitespace_exact_not_semantic():
    assert m.pair_key('A  B', 'C\nD') == m.pair_key('A B', 'C D')
    assert m.pair_key('A B', 'C D') != m.pair_key('A B', 'D C')
