"""Resource learning (PR #55, MASTER_PLAN 2026-12-02 sections 4.3, 6, 7): B's runtime layer, CPU only.

One source-bundle contract for every arm of Experiment 1 (diagnosis) and Experiment 2 (method matrix). Nothing here
is a new retrieval method: arms reuse WP3 / W4 proposals and layouts, followed by
the versioned full-render native budget guard. Historical WP3 identities stay intact.

  provide(...) -> SourceBundle      which legal source units reach the generator (and why)
  render(...)  -> native messages   the WP3 layout; protocol 'naa-short-mcq-v1' (64-token letter answer) or
                                    'naa-natural-reply-v1' (the same prompt without the MCQ instruction = training input)

Namespaces (plan section 7.3: Direct "C" and method-matrix "C" never mix): every arm id is '<exp>:<arm>'.
  diag:N   no records (W4 NoMem)                diag:O   options only (W4 OptOnly)
  diag:B1  dense all roles @8192 (WP3 B1)       diag:E0  Raw-RAG-style windows + Qwen3-Reranker @8192 (WP3 E0)
  diag:C   A's Direct coordinates (diagnostic)  diag:Cn  C + seeded same-owner background @8192 (WP3 Cn)
  diag:X:<name>  an explicit A material (matched neutral / competitor controls), legal same-owner units only
  method:A..F,R,N,O  selector x reader from METHOD_ARMS; S0/S1/S2 rescore the SAME E0 candidate windows
Direct coordinates and explicit materials are diagnosis inputs: no method arm can accept them.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from ..data import short_protocol as SP
from ..data.contracts import digest
from ..memory import reader as R
from . import arms_wp3 as W3
from . import behavior as B
from . import evidence as EV
from . import native_budget as NB

RL_VERSION = 'naa-rl-supply-v2-full-render'
MCQ, NATURAL = SP.PROTOCOL, 'naa-natural-reply-v1'
PROTOCOLS = (MCQ, NATURAL)
DIAG_ARMS = ('N', 'O', 'B1', 'E0', 'C', 'Cn')
METHOD_ARMS = {'A': ('S0', 'G0'), 'B': ('S0', 'G2'), 'C': ('S2', 'G0'), 'D': ('S2', 'G2'), 'E': ('S0', 'G1'),
               'F': ('S1', 'G0'), 'R': ('B1', 'G0'), 'N': ('none', 'G0'), 'O': ('options_only', 'G0')}
SELECTORS = ('S0', 'S1', 'S2')
READERS = ('G0', 'G1', 'G2', 'Gclean')
BUDGET = EV.NATIVE_BUDGET                       # 8,192 evidence tokens for every evidence arm
DEPLOYABLE_DIAG = {'N', 'O', 'B1', 'E0'}


class NotEvaluable(ValueError):
    """Structural: the arm cannot be built for this task (never a model error)."""


@dataclass(frozen=True)
class SourceBundle:
    exp: str                     # 'diag' | 'method'
    arm: str                     # arm inside the namespace
    selector_id: str             # none | options_only | B1 | E0 | S0 | S1:<adapter> | S2:<adapter> | direct | explicit
    packed: object               # memory.reader.Packed (units in render order)
    candidate_digest: str = None  # identity of the shared E0 candidate list (selector arms)
    extra: dict = field(default_factory=dict)

    @property
    def arm_id(self):
        return f'{self.exp}:{self.arm}'

    def delivered_ids(self):
        return [u.unit_id for u in self.packed.units] if self.packed is not None else []

    def identity(self):
        return 'rlb:' + digest(dict(version=RL_VERSION, arm=self.arm_id, selector=self.selector_id,
                                    candidates=self.candidate_digest, ids=self.delivered_ids()))


def arm_id(exp, arm):
    if exp == 'diag' and (arm in DIAG_ARMS or arm.startswith('X:')):
        return f'diag:{arm}'
    if exp == 'method' and arm in METHOD_ARMS:
        return f'method:{arm}'
    raise ValueError(f'unknown arm {exp}:{arm}')


# ------------------------------------------------------------------ shared E0 candidates (S0 / S1 / S2)
def candidate_digest(supply_record):
    """Identity of the dense top-128 window list (dense order), independent of any selector score."""
    c = sorted(supply_record['candidates'], key=lambda x: x['dense_rank'])
    return 'rlc:' + digest(dict(task=supply_record['task_id'], store=supply_record['store_id'],
                                window_spec=supply_record['window_spec'],
                                windows=[(x['window_id'], x['lo'], x['hi'], x['dense_rank']) for x in c]))


def selector_scores(supply_record, selector_id, score_record=None):
    """window_id -> score. S0 = the frozen E0 rerank scores stored with the candidates; S1/S2 come from a score
    record for the SAME candidate list (checked by digest), produced by runtime.selector_training.score_candidates."""
    if selector_id == 'S0':
        return {c['window_id']: c['rerank_score'] for c in supply_record['candidates']}
    if score_record is None:
        raise NotEvaluable(selector_id + ' scores missing for this task')
    if score_record['candidate_digest'] != candidate_digest(supply_record):
        raise ValueError('selector scores were computed on a different candidate list')
    if score_record['selector_id'] != selector_id:
        raise ValueError('score record belongs to another selector')
    scores = dict(score_record['scores'])
    if set(scores) != {c['window_id'] for c in supply_record['candidates']}:
        raise ValueError('selector must score every shared candidate window')
    return scores


def rank_windows(supply_record, scores, keep=EV.RERANK_KEEP, *, selector_id):
    """S0 = the stored candidate order itself (WP3 supply sorted it on UNROUNDED scores; the stored 6-decimal scores
    tie where the originals did not, so re-sorting them would change 6/140 WP3 confirm packs). S1/S2 = the WP3 supply
    rule on their own unrounded scores: score desc, then source order, then window id."""
    ws = [EV.Window(c['window_id'], c['lo'], c['hi'], '') for c in supply_record['candidates']]
    if selector_id == 'S0':
        return ws[:keep]
    order = sorted(ws, key=lambda w: (-scores[w.window_id], w.lo, w.window_id))
    return order[:keep]


# ------------------------------------------------------------------ provide
def provide(exp, arm, task, store, *, count_tokens, supply_record=None, score_record=None, dense_all=None,
            query_vector=None, direct_ids=None, explicit=None):
    """All new arms use one complete-render native budget guard; WP3 artifacts stay frozen."""
    b=_propose(exp,arm,task,store,count_tokens=count_tokens,supply_record=supply_record,
        score_record=score_record,dense_all=dense_all,query_vector=query_vector,
        direct_ids=direct_ids,explicit=explicit)
    if b.packed is None:return b
    protected=(direct_ids or ()) if exp=='diag' and arm in ('C','Cn') else ()
    try:
        packed,receipt=NB.enforce(b.packed,count_tokens,BUDGET,protected=protected,
            trim=not arm.startswith('X:') and arm!='C')
    except ValueError as exc:raise NotEvaluable(str(exc)) from exc
    return replace(b,packed=packed,extra=dict(b.extra,native_budget=receipt))


def _propose(exp, arm, task, store, *, count_tokens, supply_record=None, score_record=None, dense_all=None,
             query_vector=None, direct_ids=None, explicit=None):
    """Return a SourceBundle. Inputs are legal-store objects only; A's Direct ids / explicit materials are accepted
    for diagnosis arms and refused for method arms."""
    arm_id(exp, arm)
    if exp == 'method':
        if direct_ids is not None or explicit is not None:
            raise ValueError('method arms never receive Direct coordinates or explicit materials')
        sel = METHOD_ARMS[arm][0]
        if sel == 'none':
            return SourceBundle(exp, arm, 'none', R.Packed((), (), (), 0))
        if sel == 'options_only':
            return SourceBundle(exp, arm, 'options_only', None)
        if sel == 'B1':
            packed, _ = W3.select('B1', task, store, dense_all=dense_all, query_vector=query_vector,
                                  count_tokens=count_tokens)
            return SourceBundle(exp, arm, 'B1', packed)
        if supply_record is None:
            raise NotEvaluable('E0 candidates not computed for this task')
        if supply_record['task_id'] != task.task_id or supply_record['store_id'] != store.store_id:
            raise ValueError('candidate record belongs to another task/store')
        scores = selector_scores(supply_record, sel, score_record)
        ranked = rank_windows(supply_record, scores, selector_id=sel)
        packed, intervals = EV.pack_windows(ranked, store, count_tokens, BUDGET)
        sid = sel if sel == 'S0' else sel + ':' + score_record['adapter_sha256'][:16]
        return SourceBundle(exp, arm, sid, packed, candidate_digest(supply_record),
                            dict(intervals=intervals, windows_kept=len(ranked) - len(packed.skipped_over_budget)))
    # ---- diagnosis
    if arm == 'N':
        return SourceBundle(exp, arm, 'none', R.Packed((), (), (), 0))
    if arm == 'O':
        return SourceBundle(exp, arm, 'options_only', None)
    if arm == 'B1':
        packed, _ = W3.select('B1', task, store, dense_all=dense_all, query_vector=query_vector, count_tokens=count_tokens)
        return SourceBundle(exp, arm, 'B1', packed)
    if arm == 'E0':
        if supply_record is None:
            raise NotEvaluable('E0 candidates not computed for this task')
        ranked = rank_windows(supply_record, selector_scores(supply_record, 'S0'), selector_id='S0')
        packed, intervals = EV.pack_windows(ranked, store, count_tokens, BUDGET)
        return SourceBundle(exp, arm, 'E0', packed, candidate_digest(supply_record),
                            dict(intervals=intervals, windows_kept=len(ranked) - len(packed.skipped_over_budget)))
    if arm in ('C', 'Cn'):
        try:
            if not direct_ids:raise ValueError('Direct reference not located')
            packed=explicit_pack(dict(task_id=task.task_id,source_ids=direct_ids),task,store,count_tokens)
            extra={}
            if arm=='Cn':packed,extra=EV.with_background(packed,store,count_tokens,BUDGET,task.task_id)
        except ValueError as exc:
            raise NotEvaluable(str(exc)) from exc
        return SourceBundle(exp, arm, 'direct', packed, extra=extra)
    if arm.startswith('X:'):
        return SourceBundle(exp, arm, 'explicit', explicit_pack(explicit, task, store, count_tokens),
                            extra=dict(material_id=explicit['material_id'], order=explicit.get('order', 'chronological')))
    raise ValueError('unknown arm')


def explicit_pack(material, task, store, count_tokens, budget=BUDGET):
    """A's matched control material: legal units of this owner's store at this task's cutoff, nothing else.
    order 'chronological' (WP3 rendering discipline, default) or 'given' (A states the presentation order)."""
    if material is None or material.get('task_id') != task.task_id:
        raise ValueError('explicit material missing or for another task')
    ids = material['source_ids']
    if len(set(ids)) != len(ids):
        raise ValueError('explicit material repeats a source unit')
    by = store.by_id()
    missing = [x for x in ids if x not in by]
    if missing:
        raise ValueError('explicit material names units outside the legal store: ' + ','.join(missing[:3]))
    units = [by[x] for x in ids]
    if material.get('order', 'chronological') == 'chronological':
        units.sort(key=lambda u: u.order)
    elif material['order'] != 'given':
        raise ValueError('order must be chronological|given')
    used = count_tokens(R.render(units,'raw'))
    if used > budget:
        raise NotEvaluable('explicit material exceeds the evidence cap')
    return R.Packed(units=tuple(units), priority_ids=tuple(ids), skipped_over_budget=(), tokens=used)


# ------------------------------------------------------------------ render
def render(task, store, bundle, protocol):
    """Native messages. MCQ = the frozen WP3 / W4 layout (byte-identical to W3.build / B.mcq_messages);
    NATURAL = behavior.build('U0', recall_suffix=True): the same prompt without the MCQ instruction."""
    if protocol not in PROTOCOLS:
        raise ValueError('unknown protocol')
    sel = bundle.selector_id
    if protocol == MCQ:
        if sel == 'options_only':
            return B.mcq_messages('OptOnly', task, store, None)[0]
        if sel == 'none':
            return B.mcq_messages('NoMem', task, store, None)[0]
        return W3.messages(task, store, R.render(list(bundle.packed.units), 'raw'))
    if sel == 'options_only':
        raise ValueError('options-only has no natural-reply form')
    if sel == 'none':
        return B.build('NoMem', task, store, R.Packed((), (), (), 0), recall_suffix=True)[0]
    return B.build('U0', task, store, bundle.packed, recall_suffix=True)[0]


def trace(bundle, *, reader_id, protocol):
    """Section 4.3 trace keys known before generation (the runner adds tokens/time/termination/attempt)."""
    p = bundle.packed
    base = dict(version=RL_VERSION, arm_id=bundle.arm_id, selector_id=bundle.selector_id, reader_id=reader_id,
                protocol=protocol, candidate_digest=bundle.candidate_digest, bundle_id=bundle.identity(),
                delivered_source_ids=bundle.delivered_ids(), deployable=deployable(bundle))
    if p is not None:
        base.update(R.trace(p, 'raw'))
    base.update({k: v for k, v in bundle.extra.items() if k != 'reference_positions'})
    return base


def deployable(bundle):
    return bundle.exp == 'method' or bundle.arm in DEPLOYABLE_DIAG


def reference_positions(bundle, reference_ids):
    """Diagnostic only (A's reference ids): index of each reference unit in the rendered order and its relative
    position (0 = first record, 1 = last)."""
    order = bundle.delivered_ids()
    if not order:
        return None
    pos = [i for i, x in enumerate(order) if x in set(reference_ids)]
    n = max(1, len(order) - 1)
    return dict(indices=pos, relative=[round(i / n, 4) for i in pos], records=len(order))
