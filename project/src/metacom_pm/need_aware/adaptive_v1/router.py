"""Path value and pre-routing (METHOD s5 'path value'): visible-only features -> expected pass Q_l, material risk R_l,
cost C_l per level -> constrained minimal-adequate choice. Thresholds (lambda, delta, tau) are fitted on dev only and
frozen before any formal set; the host enforces safety and budget independently (a predicted risk is not a guarantee).

Feature contract: computed ONLY from the visible request, recent dialogue, inventory counts and budget. The function
refuses label-like inputs (contracts.refuse_forbidden) and never sees un-generated candidates. Post-hoc rerankers that
read two generated replies are a different, separately costed comparison (not here).
Baselines: fixed level, always simple / deep, matched random (same level distribution and budget, seeded), strong
same-model prompt router (one control call, parsed strictly, recorded fallback), pairwise grouped value (policy_loss).
"""
from __future__ import annotations

import hashlib
import math
import random
import re

from ..data.contracts import digest
from . import contracts as C

ROUTER_VERSION = 'nac-router-v1'
LEX = {
    'emotional': ('feel', 'feeling', 'sad', 'upset', 'anxious', 'stressed', 'stress', 'lonely', 'tired', 'exhausted',
                  'overwhelmed', 'hurt', 'cry', 'angry', 'scared', '难过', '压力', '焦虑', '累', '孤独', '伤心', '害怕',
                  '生气', '烦'),
    'practical': ('how', 'what should', 'suggest', 'suggestion', 'advice', 'plan', 'help me', 'steps', 'should i',
                  'tips', 'recommend', '建议', '怎么', '如何', '帮我', '计划', '安排', '办法'),
    'continuity': ('last time', 'remember', 'again', 'before', 'earlier', 'still', 'you said', 'i told you',
                   'as i mentioned', '上次', '之前', '还记得', '又', '再', '还是', '你说过'),
    'listen_only': ('just want to talk', 'just listen', 'vent', "don't want advice", 'no advice', '只想聊', '只想说',
                    '不要建议', '听我说'),
    'ordinary': ('hello', 'hi ', 'thanks', 'thank you', 'joke', 'what is', "what's", 'who is', '你好', '谢谢', '是什么'),
    'self_ref': (' i ', ' my ', " i'm ", ' me ', '我'),
}
FEATURES = ('bias', 'log_query_chars', 'question', 'lex_emotional', 'lex_practical', 'lex_continuity',
            'lex_listen_only', 'lex_ordinary', 'lex_self_ref', 'recent_turns', 'log_memory_records', 'has_memory',
            'skill_inventory', 'has_cached_state', 'budget_max_level')


def observation(ctx):
    """The ONLY input of a pre-router: visible text + inventory + budget (a dict, hashed into route_features_sha)."""
    obs = dict(query=ctx.query, recent=[dict(m) for m in ctx.recent],
               memory_records=len(ctx.store.units) if ctx.store is not None else 0,
               skill_inventory=len(ctx.available_skill_ids or []) if ctx.library is not None else 0,
               has_cached_state=bool(ctx.cached_claims), max_level=ctx.max_level)
    return C.refuse_forbidden(obs, 'route_observation')


def features(obs):
    C.refuse_forbidden(obs, 'route_observation')
    q = ' ' + obs['query'].lower() + ' '
    hits = {k: sum(q.count(w) for w in ws) for k, ws in LEX.items()}
    f = dict(bias=1.0, log_query_chars=math.log1p(len(obs['query'])), question=float('?' in q or '？' in q),
             recent_turns=float(len(obs['recent'])), log_memory_records=math.log1p(obs['memory_records']),
             has_memory=float(obs['memory_records'] > 0), skill_inventory=float(min(obs['skill_inventory'], 5)),
             has_cached_state=float(obs['has_cached_state']),
             budget_max_level=float(C.LEVELS.index(obs['max_level'])))
    for k, v in hits.items():
        f['lex_' + k] = float(min(v, 3))
    return [f[k] for k in FEATURES]


def features_sha(obs):
    return digest(dict(version=ROUTER_VERSION, obs=obs))


# ------------------------------------------------------------------ pointwise heads Q/R + cost table
class PathValue:
    """Per level: logistic Q_l (pass), logistic R_l (material risk) on shared features; C_l from measured cost."""

    def __init__(self, levels=C.LEVELS, *, l2=1.0, seed=17):
        self.levels, self.l2, self.seed = tuple(levels), l2, seed
        self.q, self.r, self.cost, self.n = {}, {}, {}, {}

    def fit(self, rows):
        """rows: dict(x=features, level, passed (0/1/None=unknown, excluded), risk (0/1/None), cost float)."""
        from sklearn.linear_model import LogisticRegression
        import numpy as np
        out = {}
        for lv in self.levels:
            rs = [r for r in rows if r['level'] == lv]
            for name, store in (('passed', self.q), ('risk', self.r)):
                xs = [r['x'] for r in rs if r[name] is not None]
                ys = [int(r[name]) for r in rs if r[name] is not None]
                if len(set(ys)) < 2:                       # constant / empty: keep the empirical rate, no fake fit
                    store[lv] = ('const', (sum(ys) + 1) / (len(ys) + 2))
                else:
                    m = LogisticRegression(C=1.0 / self.l2, max_iter=2000, random_state=self.seed)
                    m.fit(np.array(xs), np.array(ys))
                    store[lv] = ('logit', m)
                out[f'{lv}.{name}.n'] = len(ys)
                self.n.setdefault(lv, {})[name] = len(ys)
            cs = [r['cost'] for r in rs if r.get('cost') is not None]
            self.cost[lv] = sum(cs) / len(cs) if cs else None
        return out

    @staticmethod
    def _p(head, x):
        kind, m = head
        return m if kind == 'const' else float(m.predict_proba([x])[0][1])

    def predict(self, x):
        """Q/R/C per level plus label support (Q_n, R_n): a level whose risk was never observed is not 'safe'."""
        return {lv: dict(Q=self._p(self.q[lv], x), R=self._p(self.r[lv], x), C=self.cost[lv],
                         Q_n=self.n.get(lv, {}).get('passed', 0), R_n=self.n.get(lv, {}).get('risk', 0))
                for lv in self.levels if lv in self.q}


def select(pred, legal, *, lam, delta, tau, budget=None):
    """Minimal adequate path among levels that pass the risk gate (R <= delta, risk actually observed: R_n > 0 when the
    prediction carries support) and the budget: start from the cheapest such level; move to a costlier one only if its
    (Q - lam*C) beats the current choice by >= tau. Ties -> cheaper. The cheapest level is gated like any other. A
    level with unknown cost is never selectable. If no level passes, the lowest-risk budget-feasible level is chosen
    and flagged (unknown risk ranks as 1.0) -- never silently the cheapest."""
    cands = sorted([lv for lv in legal if lv in pred and pred[lv]['C'] is not None],
                   key=lambda lv: (pred[lv]['C'], C.LEVELS.index(lv)))
    unknown_cost = [lv for lv in legal if lv in pred and pred[lv]['C'] is None]
    if not cands:
        return dict(level='L0', reason='no_prediction_fallback_L0', unknown_cost=unknown_cost, flagged=True)
    util = lambda lv: pred[lv]['Q'] - lam * pred[lv]['C']
    known_r = lambda lv: pred[lv].get('R_n', 1) > 0
    r_eff = lambda lv: pred[lv]['R'] if known_r(lv) else 1.0
    in_budget = lambda lv: budget is None or pred[lv]['C'] <= budget
    ok = [lv for lv in cands if known_r(lv) and pred[lv]['R'] <= delta and in_budget(lv)]
    extra = dict(unknown_cost=unknown_cost) if unknown_cost else {}
    if not ok:
        pool = [lv for lv in cands if in_budget(lv)] or cands
        choice = min(pool, key=lambda lv: (r_eff(lv), pred[lv]['C'], C.LEVELS.index(lv)))
        return dict(level=choice, reason='no_level_within_risk_and_budget:min_risk', utility=util(choice),
                    flagged=True, **extra)
    choice = ok[0]
    reasons = ['cheapest_legal' if choice == cands[0] else f'cheapest_within_gate (skipped {cands[0]})']
    for lv in ok[1:]:
        if util(lv) >= util(choice) + tau:
            choice, reasons = lv, [f'gain>=tau over {choice}']
    return dict(level=choice, reason=';'.join(reasons), utility=util(choice), **extra)


def calibrate(dev_rows_by_task, pv, legal_of, grid):
    """Pick (lam, delta, tau) on DEV only maximising mean realised pass minus lam_report * cost; returns the table so
    the choice is auditable. dev_rows_by_task: task_id -> {level: dict(passed, risk, cost)} (actual outcomes).
    Unknowns are conservative, never zero: unknown pass = 0, unknown risk = 1, unknown cost = the task's costliest
    known level; their counts are reported per grid row."""
    best, table = None, []
    for lam, delta, tau in grid:
        realised, cost, risk, unk_r, unk_c = [], [], [], 0, 0
        for tid, outcomes in dev_rows_by_task.items():
            x = outcomes['_x']
            lv = select(pv.predict(x), legal_of(tid), lam=lam, delta=delta, tau=tau)['level']
            o = outcomes.get(lv)
            if o is None or o['passed'] is None:
                realised.append(0.0)                    # unknown stays in the denominator as not-confirmed pass
            else:
                realised.append(float(o['passed']))
            if o is not None and o.get('cost') is not None:
                cost.append(o['cost'])
            else:                                       # unknown cost is not free: the task's costliest known level
                known = [v['cost'] for k, v in outcomes.items() if k != '_x' and v and v.get('cost') is not None]
                cost.append(max(known) if known else 0.0); unk_c += 1
            if o is not None and o.get('risk') is not None:
                risk.append(float(o['risk']))
            else:                                       # unknown risk is not zero risk
                risk.append(1.0); unk_r += 1
        n = max(1, len(realised))
        row = dict(lam=lam, delta=delta, tau=tau, pass_rate=sum(realised) / n, mean_cost=sum(cost) / n,
                   risk_rate=sum(risk) / n, risk_unknown=unk_r, cost_unknown=unk_c)
        table.append(row)
        key = (row['pass_rate'], -row['risk_rate'], -row['mean_cost'])
        if best is None or key > best[0]:
            best = (key, row)
    return best[1], table


# ------------------------------------------------------------------ baselines
def fixed(level):
    return lambda ctx: dict(policy='fixed', level=level)


def matched_random(distribution, seed):
    """Same level distribution as a reference policy, independent of the input (seeded per task)."""
    levels = sorted(distribution)
    weights = [distribution[lv] for lv in levels]

    def route(ctx):
        rng = random.Random(int(hashlib.sha256(f'{seed}|{ctx.task_id}'.encode()).hexdigest()[:16], 16))
        return dict(policy='matched_random', level=rng.choices(levels, weights)[0], seed=seed)
    return route


PROMPT_SYSTEM = ('You decide how much work an AI companion should do before replying. Answer with exactly one option '
                 'name and nothing else.')
PROMPT_OPTIONS = {
    'L0': 'reply now from the current conversation only',
    'L1M': 'first read records from earlier conversations with this user',
    'L1K': 'first read a support method',
    'L1MK': 'first read earlier records and a support method',
    'L2': 'read earlier records and a method, make a short plan, then reply (slowest)'}


def prompt_messages(ctx, legal):
    lines = [f'- {lv}: {PROMPT_OPTIONS[lv]}' for lv in C.LEVELS if lv in legal]
    return [dict(role='system', content=PROMPT_SYSTEM + '\n\nOptions:\n' + '\n'.join(lines)), *[dict(m) for m in ctx.recent],
            dict(role='user', content='Current request from the user:\n' + ctx.query + '\n\nWhich option? One name only.')]


def parse_prompt_choice(text, legal):
    t = (text or '').strip().rstrip('.').strip()
    if t in legal:
        return t, None
    m = re.search(r'\b(L0|L1MK|L1M|L1K|L2)\b', t)
    if m and m.group(1) in legal and len(t) <= 12:
        return m.group(1), None
    return None, 'unparseable'


def prompt_router(generate, legal_of, *, fallback='L1M', max_new_tokens=8):
    """Strong same-model prompt baseline: ONE control call; unparseable -> recorded conservative fallback."""
    def route(ctx):
        legal = legal_of(ctx)
        msgs = prompt_messages(ctx, legal)
        out = generate(msgs, kind='route', max_new_tokens=max_new_tokens)
        lv, why = parse_prompt_choice(out.get('text'), legal)
        fb = fallback if fallback in legal else 'L0'
        return dict(policy='prompt_router', level=lv or fb, parse_failure=why, fallback_used=lv is None,
                    call={k: out.get(k) for k in ('request_sha256', 'input_tokens', 'output_tokens', 'generation_ns')},
                    messages_sha256=digest(msgs))
    return route


def learned(pv, *, lam, delta, tau, legal_of):
    def route(ctx):
        obs = observation(ctx)
        x = features(obs)
        legal = legal_of(ctx)
        pred = pv.predict(x)
        sel = select(pred, legal, lam=lam, delta=delta, tau=tau)
        return dict(policy='learned_path_value', level=sel['level'], reason=sel['reason'],
                    route_features_sha=features_sha(obs), prediction=pred)
    return route


def path_distribution(decisions):
    from collections import Counter
    c = Counter(d['level'] for d in decisions)
    n = max(1, len(decisions))
    return {lv: c.get(lv, 0) / n for lv in C.LEVELS}


def collapse_check(decisions):
    dist = path_distribution(decisions)
    top = max(dist.values()) if decisions else 0
    return dict(distribution=dist, collapsed=top >= 0.95, all_L0=dist['L0'] >= .95, all_L2=dist['L2'] >= .95)
