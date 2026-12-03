"""Resource learning (PR #55, MASTER_PLAN 2026-12-02 sections 4.3, 6, 7): B's runtime layer, CPU only.

One source-bundle contract for every arm of Experiment 1 (diagnosis) and Experiment 2 (method matrix). Nothing here
is a new retrieval or rendering method: every arm delegates to the frozen WP3 / W4 code.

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

import json

from dataclasses import dataclass, field

from ..data import short_protocol as SP
from ..data.contracts import digest
from ..memory import reader as R
from . import arms_wp3 as W3
from . import behavior as B
from . import evidence as EV

RL_VERSION = 'naa-rl-supply-v1'
MCQ, NATURAL = SP.PROTOCOL, 'naa-natural-reply-v1'
PROTOCOLS = (MCQ, NATURAL)
DIAG_ARMS = ('N', 'O', 'B1', 'E0', 'C', 'Cn')
METHOD_ARMS = {'A': ('S0', 'G0'), 'B': ('S0', 'G2'), 'C': ('S2', 'G0'), 'D': ('S2', 'G2'), 'E': ('S0', 'G1'),
               'F': ('S1', 'G0'), 'R': ('B1', 'G0'), 'N': ('none', 'G0'), 'O': ('options_only', 'G0')}
SELECTORS = ('S0', 'S1', 'S2')
READERS = ('G0', 'G1', 'G2')
BUDGET = EV.NATIVE_BUDGET                       # 8,192 evidence tokens for every evidence arm
DEPLOYABLE_DIAG = {'N', 'O', 'B1', 'E0'}


# ------------------------------------------------------------------ pack rule (researcher 2026-12-02, decision 一.4)
# 'native_render' (default): every budget-bound evidence pack is admitted on the native token count of the COMPLETE
# rendered evidence block (reader.render 'raw', max over the Qwen35/G0e tokenizers) <= 8,192. Each arm keeps its own
# priority order (E0 windows by rank, B1 units by dense rank, Cn background in the seeded order, C/X fixed sets); an
# element enters only if the whole rendering still fits, otherwise it is skipped whole and the next one is tried.
# 'wp3_estimator': the historical WP3 per-record estimator (sum of record_line tokens + 1), kept as the identity of the
# historical WP3/W3 runs and never used to overwrite them.
PACK_RULES = ('native_render', 'wp3_estimator')
PACK_VERSION = {'native_render': 'naa-rl-pack-native-render-v1', 'wp3_estimator': EV.SUPPLY_VERSION}
NATIVE_SLACK = 256          # fast path: below budget-SLACK on the estimator the native count is not recomputed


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


SCREEN_ARMS = ('N', 'C')      # researcher 12-02: G0 N/C short-answer screening of FIT candidates (never diag/select/test)


def arm_id(exp, arm):
    if exp == 'diag' and (arm in DIAG_ARMS or arm.startswith('X:')):
        return f'diag:{arm}'
    if exp == 'screen' and arm in SCREEN_ARMS:
        return f'screen:{arm}'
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


# ------------------------------------------------------------------ native-render packing
def native_tokens(units, count_tokens):
    return count_tokens(R.render(sorted(units, key=lambda u: u.order), 'raw')) if units else 0


class _Exact:
    """Per-tokenizer additive native count of reader.render(units, 'raw'): header + one '\\n' per record + each record
    line, with the position-dependent ref '[Hk]' as delta_t(k) against '[H00]'. Measured equal to the complete-render
    count on 300/300 Ddiag packs; every pack is still verified on the complete rendering (see _Greedy.finish)."""

    def __init__(self, toks):
        self.toks = toks
        self.header = [t.count(R.RAW_HEADER) for t in toks]
        self.unit = {}
        self.delta = [[0] for _ in toks]          # cumulative D_t(n)

    def c(self, u):
        if u.unit_id not in self.unit:
            self.unit[u.unit_id] = [t.count(R.record_line('H00', u)) for t in self.toks]
        return self.unit[u.unit_id]

    def D(self, n):
        for i, t in enumerate(self.toks):
            d = self.delta[i]
            base = t.count('[H00]')
            while len(d) <= n:
                k = len(d)
                d.append(d[-1] + t.count(f'[H{k}]') - base)
        return [d[n] for d in self.delta]

    def total(self, sums, n):
        if n == 0:
            return 0
        return max(h + s + d + n for h, s, d in zip(self.header, sums, self.D(n)))


class _FormulaMismatch(Exception):
    pass


class _Greedy:
    """Greedy admission on the native count of the complete chronological rendering (decision 2026-12-02 一.4).
    Fast exact mode (count_tokens = the deployment SymmetricCounter): additive per-tokenizer counts (_Exact); the final
    pack is always re-counted on the complete rendering and a mismatch makes the caller redo the task in slow mode.
    Slow mode (any other counter, and fallback): the complete rendering is re-counted whenever the WP3 estimator is
    within NATIVE_SLACK of the budget (valid while native - estimator <= NATIVE_SLACK; measured -106..+27)."""

    def __init__(self, count_tokens, budget, units=(), *, slow=False):
        self.count, self.budget = count_tokens, budget
        self.exact = None if slow or not hasattr(count_tokens, 'toks') else _Exact(count_tokens.toks)
        self.chosen = {}
        self.est = 0
        self.sums = [0] * len(self.exact.toks) if self.exact else None
        self.native_checks = 0
        for u in units:
            self._take([u])

    def _take(self, new):
        for u in new:
            self.chosen[u.unit_id] = u
            self.est += EV.unit_cost(self.count, u)
            if self.exact:
                self.sums = [a + b for a, b in zip(self.sums, self.exact.c(u))]

    def try_add(self, new_units):
        new = [u for u in new_units if u.unit_id not in self.chosen]
        if self.exact:
            sums = list(self.sums)
            for u in new:
                sums = [a + b for a, b in zip(sums, self.exact.c(u))]
            if self.exact.total(sums, len(self.chosen) + len(new)) > self.budget:
                return False
            self._take(new)
            return True
        est = self.est + sum(EV.unit_cost(self.count, u) for u in new)
        if est > self.budget - NATIVE_SLACK:
            self.native_checks += 1
            if native_tokens(list(self.chosen.values()) + new, self.count) > self.budget:
                return False
        self._take(new)
        return True

    def finish(self, priority_ids, skipped):
        units = tuple(sorted(self.chosen.values(), key=lambda u: u.order))
        n = native_tokens(units, self.count)
        if self.exact and n != self.exact.total(self.sums, len(units)):
            raise _FormulaMismatch()
        if n > self.budget:
            raise NotEvaluable('native rendered evidence exceeds the cap')
        if not self.exact and n - self.est > NATIVE_SLACK // 2:
            raise ValueError('native/estimator gap outside the validated fast-path bound; refuse rather than crop')
        return R.Packed(units=units, priority_ids=tuple(priority_ids), skipped_over_budget=tuple(skipped), tokens=n)


def _with_fallback(fn):
    """Run a packer in fast exact mode; on a formula mismatch redo it in slow mode (same result by construction)."""
    try:
        return fn(False)
    except _FormulaMismatch:
        return fn(True)


def pack_windows_native(ranked_windows, store, count_tokens, budget=BUDGET):
    return _with_fallback(lambda slow: _pack_windows_native(ranked_windows, store, count_tokens, budget, slow))


def _pack_windows_native(ranked_windows, store, count_tokens, budget, slow):
    by_order = {u.order: u for u in store.units}
    g, kept, skipped = _Greedy(count_tokens, budget, slow=slow), [], []
    for w in ranked_windows:
        if g.try_add([by_order[o] for o in range(w.lo, w.hi + 1) if o in by_order]):
            kept.append(w)
        else:
            skipped.append(w.window_id)
    from ...rl1v3.journal.ge2_retrieval import union_intervals
    intervals = union_intervals([[w.lo, w.hi] for w in kept]) if kept else []
    return g.finish([w.window_id for w in ranked_windows], skipped), intervals, g.native_checks


def pack_units_native(units_in_priority, count_tokens, budget=BUDGET):
    return _with_fallback(lambda slow: _pack_units_native(units_in_priority, count_tokens, budget, slow))


def _pack_units_native(units_in_priority, count_tokens, budget, slow):
    g, skipped = _Greedy(count_tokens, budget, slow=slow), []
    for u in units_in_priority:
        if not g.try_add([u]):
            skipped.append(u.unit_id)
    return g.finish([u.unit_id for u in units_in_priority], skipped), g.native_checks


def direct_native(task, store, direct_ids, count_tokens, budget=BUDGET):
    from . import arms as WP2
    try:
        c = WP2.select_units('C', task, store, direct_ids=direct_ids, count_tokens=count_tokens, budget=10 ** 9)
    except WP2.NotEvaluable as exc:
        raise NotEvaluable(str(exc)) from exc
    n = native_tokens(c.units, count_tokens)
    if n > budget:
        raise NotEvaluable('direct evidence exceeds the native evidence cap')
    return R.Packed(units=c.units, priority_ids=c.priority_ids, skipped_over_budget=(), tokens=n)


def background_native(c_packed, store, count_tokens, task_id, budget=BUDGET):
    return _with_fallback(lambda slow: _background_native(c_packed, store, count_tokens, task_id, budget, slow))


def _background_native(c_packed, store, count_tokens, task_id, budget, slow):
    """Cn under the native rule: C unchanged + the SAME seeded background order as EV.with_background."""
    import hashlib as _h
    import random as _r
    ref = {u.unit_id for u in c_packed.units}
    pool = sorted((u for u in store.units if u.unit_id not in ref), key=lambda u: u.order)
    seed = int(_h.sha256(f'{EV.NOISE_SEED}|{task_id}'.encode()).hexdigest()[:16], 16)
    _r.Random(seed).shuffle(pool)
    g, skipped = _Greedy(count_tokens, budget, c_packed.units, slow=slow), []
    for u in pool:
        if not g.try_add([u]):
            skipped.append(u.unit_id)
    packed = g.finish(c_packed.priority_ids, ())
    background = [u for u in packed.units if u.unit_id not in ref]
    flags = dict(background_units=len(background),
                 background_forget_or_change=sum(bool(u.constraint_candidates) for u in background),
                 background_third_party=sum(bool(u.third_party_mention) for u in background),
                 reference_positions=[i for i, u in enumerate(packed.units) if u.unit_id in ref],
                 native_checks=g.native_checks)
    return packed, flags


# ------------------------------------------------------------------ provide
def _b1(task, store, dense_all, query_vector, count_tokens, native):
    if not native:
        return W3.select('B1', task, store, dense_all=dense_all, query_vector=query_vector, count_tokens=count_tokens)[0]
    from .retrieval import query_text
    return pack_units_native(dense_all.rank(query_text(task), query_vector=query_vector), count_tokens)[0]


def _windows(ranked, store, count_tokens, native):
    if native:
        packed, intervals, checks = pack_windows_native(ranked, store, count_tokens)
        return packed, dict(intervals=intervals, windows_kept=len(ranked) - len(packed.skipped_over_budget),
                            native_checks=checks)
    packed, intervals = EV.pack_windows(ranked, store, count_tokens, BUDGET)
    return packed, dict(intervals=intervals, windows_kept=len(ranked) - len(packed.skipped_over_budget))


def provide(exp, arm, task, store, *, count_tokens, supply_record=None, score_record=None, dense_all=None,
            query_vector=None, direct_ids=None, explicit=None, pack_rule='native_render'):
    """Return a SourceBundle. Inputs are legal-store objects only; A's Direct ids / explicit materials are accepted
    for diagnosis arms and refused for method arms."""
    arm_id(exp, arm)
    if pack_rule not in PACK_RULES:
        raise ValueError('pack rule')
    native = pack_rule == 'native_render'
    if exp == 'screen':
        if arm == 'N':
            return SourceBundle(exp, arm, 'none', R.Packed((), (), (), 0))
        c = direct_native(task, store, direct_ids, count_tokens) if direct_ids is not None else None
        if c is None:
            raise NotEvaluable('direct evidence not located')
        return SourceBundle(exp, arm, 'direct', c, extra=dict(pack_rule=pack_rule))
    if exp == 'method':
        if direct_ids is not None or explicit is not None:
            raise ValueError('method arms never receive Direct coordinates or explicit materials')
        sel = METHOD_ARMS[arm][0]
        if sel == 'none':
            return SourceBundle(exp, arm, 'none', R.Packed((), (), (), 0))
        if sel == 'options_only':
            return SourceBundle(exp, arm, 'options_only', None)
        if sel == 'B1':
            return SourceBundle(exp, arm, 'B1', _b1(task, store, dense_all, query_vector, count_tokens, native),
                                extra=dict(pack_rule=pack_rule))
        if supply_record is None:
            raise NotEvaluable('E0 candidates not computed for this task')
        if supply_record['task_id'] != task.task_id or supply_record['store_id'] != store.store_id:
            raise ValueError('candidate record belongs to another task/store')
        scores = selector_scores(supply_record, sel, score_record)
        ranked = rank_windows(supply_record, scores, selector_id=sel)
        packed, extra = _windows(ranked, store, count_tokens, native)
        sid = sel if sel == 'S0' else sel + ':' + score_record['adapter_sha256'][:16]
        return SourceBundle(exp, arm, sid, packed, candidate_digest(supply_record), dict(extra, pack_rule=pack_rule))
    # ---- diagnosis
    if arm == 'N':
        return SourceBundle(exp, arm, 'none', R.Packed((), (), (), 0))
    if arm == 'O':
        return SourceBundle(exp, arm, 'options_only', None)
    if arm == 'B1':
        return SourceBundle(exp, arm, 'B1', _b1(task, store, dense_all, query_vector, count_tokens, native),
                            extra=dict(pack_rule=pack_rule))
    if arm == 'E0':
        if supply_record is None:
            raise NotEvaluable('E0 candidates not computed for this task')
        ranked = rank_windows(supply_record, selector_scores(supply_record, 'S0'), selector_id='S0')
        packed, extra = _windows(ranked, store, count_tokens, native)
        return SourceBundle(exp, arm, 'E0', packed, candidate_digest(supply_record), dict(extra, pack_rule=pack_rule))
    if arm in ('C', 'Cn'):
        if native:
            c = direct_native(task, store, direct_ids, count_tokens) if direct_ids is not None else None
            if c is None:
                raise NotEvaluable('direct evidence not located (diagnostic not_evaluable)')
            if arm == 'C':
                return SourceBundle(exp, arm, 'direct', c, extra=dict(pack_rule=pack_rule))
            packed, flags = background_native(c, store, count_tokens, task.task_id)
            return SourceBundle(exp, arm, 'direct', packed, extra=dict(flags, pack_rule=pack_rule))
        try:
            packed, extra = W3.select(arm, task, store, direct_ids=direct_ids, count_tokens=count_tokens)
        except W3.WP2.NotEvaluable as exc:
            raise NotEvaluable(str(exc)) from exc
        return SourceBundle(exp, arm, 'direct', packed, extra=dict(extra, pack_rule=pack_rule))
    if arm.startswith('X:'):
        return SourceBundle(exp, arm, 'explicit', explicit_pack(explicit, task, store, count_tokens, native=native),
                            extra=dict(material_id=explicit['material_id'], order=explicit.get('order', 'chronological'),
                                       pack_rule=pack_rule))
    raise ValueError('unknown arm')


def view_tokens(packed, count_tokens, views=('raw', 'meta'), notes=None):
    """NAA v2.1 fixed-source comparison: native evidence tokens of the SAME pack under each representation."""
    units = list(packed.units)
    return {v: (count_tokens(R.render(units, v, notes if v == 'rstar' else None)) if units else 0) for v in views}


def common_pack_check(packed, count_tokens, views=('raw', 'meta'), budget=BUDGET, notes=None):
    """Every representation of one pack must fit the evidence cap whole: metadata may never cause evidence truncation.
    Raises NotEvaluable (reported as N/A + coverage) instead of dropping records."""
    t = view_tokens(packed, count_tokens, views, notes)
    over = {v: n for v, n in t.items() if n > budget}
    if over:
        raise NotEvaluable('representation exceeds the evidence cap on the common pack: ' + json.dumps(over))
    return t


def explicit_pack(material, task, store, count_tokens, budget=BUDGET, *, native=True, views=('raw',)):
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
    used = (count_tokens(R.render(units, 'raw')) if native and units else
            sum(EV.unit_cost(count_tokens, u) for u in units))
    if used > budget:
        raise NotEvaluable('explicit material exceeds the evidence cap')
    packed = R.Packed(units=tuple(units), priority_ids=tuple(ids), skipped_over_budget=(), tokens=used)
    if tuple(views) != ('raw',):
        common_pack_check(packed, count_tokens, views, budget, material.get('state_notes'))
    return packed


# ------------------------------------------------------------------ render
def render(task, store, bundle, protocol, *, view='raw', notes=None):
    """Native messages. MCQ = the frozen WP3 / W4 layout (byte-identical to W3.build / B.mcq_messages);
    NATURAL = behavior.build('U0', recall_suffix=True): the same prompt without the MCQ instruction.
    view: 'raw' R0 (default, unchanged bytes) | 'meta' R1 | 'rstar' R* (diagnostic, needs notes; never train/deploy)."""
    if protocol not in PROTOCOLS:
        raise ValueError('unknown protocol')
    if view == 'rstar' and deployable(bundle) and bundle.exp == 'method':
        raise ValueError('R* is diagnostic only and never part of a deployable method')
    sel = bundle.selector_id
    if protocol == MCQ:
        if sel == 'options_only':
            return B.mcq_messages('OptOnly', task, store, None)[0]
        if sel == 'none':
            return B.mcq_messages('NoMem', task, store, None)[0]
        return W3.messages(task, store, R.render(list(bundle.packed.units), view, notes))
    if sel == 'options_only':
        raise ValueError('options-only has no natural-reply form')
    if sel == 'none':
        return B.build('NoMem', task, store, R.Packed((), (), (), 0), recall_suffix=True)[0]
    return B.build('U0', task, store, bundle.packed, recall_suffix=True, view=view, notes=notes)[0]


def trace(bundle, *, reader_id, protocol, view='raw', notes=None):
    """Section 4.3 trace keys known before generation (the runner adds tokens/time/termination/attempt)."""
    p = bundle.packed
    base = dict(version=RL_VERSION, arm_id=bundle.arm_id, selector_id=bundle.selector_id, reader_id=reader_id,
                protocol=protocol, candidate_digest=bundle.candidate_digest, bundle_id=bundle.identity(),
                delivered_source_ids=bundle.delivered_ids(), deployable=deployable(bundle))
    if p is not None:
        base.update(R.trace(p, view, notes))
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
