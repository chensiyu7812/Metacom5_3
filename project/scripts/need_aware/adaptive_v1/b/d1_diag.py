#!/usr/bin/env python
"""NAC B9-D1 strong-prompt capability diagnostic (researcher approval 12-11 of APPLICATION_B9_D1_DIAGNOSTIC.json):
G0 Qwen3.5-9B, no adapter; <= 186 generation calls; 0 training; 0 extra forward; GPU <= 1800 s shared by every stage;
GPU wait <= 12 h; 0 paid calls; no retry, no added control, no budget growth. CPU only here -- this file never loads a
model; run.py executes one prepared stage under a researcher-bound approval.

  plan    --out DIR                    every item (138 static + 48 dynamic = 186). Static messages_sha256 frozen.
  stage   --plan DIR --out DIR [--prev RUN ...] [--generator Qwen35|MOCK] [--gpu-seconds N] [--a-confirmation F]
          one stage of pending requests (prepare_run manifest, authorized=false) + STAGE.json
  settle  --plan DIR --prev RUN ... --out DIR
          B scoring of the held-out role tasks (decision fields only) + per-module aggregates + A handoff files

Items (fixed order; 'first 20' = the first 20 items of a task in this order):
  H.state 12 / H.feedback 44 / H.relation 6 / H.policy 12   B family-held-out role tasks (SPLIT 60517fa5), compiled by
        the B compiler (contract v2 7c12f38e; v1 7d1d904d differs only in the 6 relation requests' endpoint text);
        order = sorted row_id. Requests = the compiled messages, re-derived from the A package and checked byte-equal.
  X1.assess 8 / X1.relate 8 / X2G.policy 24 / X2P.assess 24   A dev_interface_r3 inputs (B_evaluation_* audience only);
        order = A file order. X1.relate judges A's supplied old/new propositions (endpoint-given, not chained to X1.assess;
        subject / kind / scope unknown -- A supplies none -> revision G12 keeps a non-destructive outcome).
  X2P.policy 24  dynamic: bound to the actual X2P.assess output of the same case (a3 parse -> r2.1 -> state_notes).
  D6.reply   24  dynamic: bound to the actual X2G.policy output (parse -> gate 'record' -> render_decision -> final).
  X2G and X2P use the SAME evidence, candidates, observation and builders; only the state source differs (gold_state
  -> runtime claims by a recorded deterministic map, vs the parsed a3 output).

Preregistered stop rules (application): format failure > 50% in the first 20 calls of a task -> that task stops;
generation error rate > 10% -> stop all; GPU cap 1800 s / wait 12 h (queue + runner); a static request whose
messages_sha256 differs from the plan, or a sealed output whose request identity differs -> stop all. No item is
ever issued twice (an issued item that failed or was not run stays missing). Runner caps: one attempt per request,
physical cap = unique requests, no smoke stop (it is not preregistered); consecutive_failure_stop 3 stays (it only
stops earlier). 'Format failure' is a parser-level fact, never semantic evidence:
  assess: a3 parser_status fallback_raw / relate: no offered pair judged / policy: no candidate has a FITS label /
  reply: empty text.

Legality: dev items are issued only with A's dev confirmation (pre-run check 1: source isolation, purpose, real
identity), validated against the dev manifest sha. Never opened: dev gold / existing_human_review / plan_edges
(A_only); no A_only label, formal Gold or unlocked score is read anywhere in this file."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys
import time

import _common as X
from _common import C
from accept_nac_data import B_EVAL_AUDIENCES, Guarded
import compile_role_tasks as CR
from metacom_pm.need_aware.adaptive_v1 import assess3 as A3
from metacom_pm.need_aware.adaptive_v1 import pipeline as PL
from metacom_pm.need_aware.adaptive_v1 import policy as PO
from metacom_pm.need_aware.adaptive_v1 import render as RD
from metacom_pm.need_aware.adaptive_v1 import revision as REV
from metacom_pm.need_aware.adaptive_v1 import role_tasks as RT
from metacom_pm.need_aware.adaptive_v1 import state as S
from metacom_pm.need_aware.data.contracts import digest
from metacom_pm.rl1v3.semcap import identity as I

D1_VERSION = 'nac-b9-d1-v1'
A_PKG = Path('/opt/tokkio-data0/naa/20261211/nac_v12_a/for_b_v02_r2')
V12 = Path('/opt/tokkio-data0/naa/20261207/nac_v1/b/v12int')
ROLE_DIR = V12 / 'role_tasks_v02r2_v2'
SPLIT = V12 / 'learn_plans_r1/spec_cap/SPLIT.private.json'
SPLIT_SHA = '60517fa5d1c7523f93bda15a106784cf97ed635e36d2786e7be9515c74837585'
DEV = Path('/opt/tokkio-data0/naa/20261211/nac_integration_learning_a/dev_interface_r3')
A_CONFIRMATION = Path('/opt/tokkio-data0/naa/20261211/nac_integration_learning_a/D1_DEV_CONFIRMATION.json')
CONTRACT_V1 = '7d1d904d23fc9a4b8b6c7c601223fab6f2f4e74d0247506e2f822e73fc3a1e5a'

H_TASKS = (('H.state', 'assess.state'), ('H.feedback', 'assess.feedback'), ('H.relation', 'assess.relation'),
           ('H.policy', 'policy.judge'))
DEV_TASKS = ('X1.assess', 'X1.relate', 'X2G.policy', 'X2P.assess', 'X2P.policy', 'D6.reply')
TASKS = tuple(t for t, _ in H_TASKS) + DEV_TASKS
DYNAMIC = {'X2P.policy': 'X2P.assess', 'D6.reply': 'X2G.policy'}
EXPECTED = {'H.state': 12, 'H.feedback': 44, 'H.relation': 6, 'H.policy': 12, 'X1.assess': 8, 'X1.relate': 8,
            'X2G.policy': 24, 'X2P.assess': 24, 'X2P.policy': 24, 'D6.reply': 24}
UPPER_BOUND = ('X1.relate',)              # application: x1_relate_upper_bound 8 (a case without a relation has no call)
TOTAL_CALLS = 186
PROBE, FORMAT_STOP, ERROR_STOP = 20, 0.5, 0.10
_CFG = PL.PipelineConfig()
MAX_NEW = dict(assess=_CFG.assess_max_new_tokens, relate=_CFG.relate_max_new_tokens, policy=_CFG.policy_max_new_tokens,
               final=_CFG.final_max_new_tokens)
CAPS_UPDATE = dict(max_attempts_per_request=1, max_retries_total=0, smoke_calls=0)
# gold_state kind -> where the a3 parser would put the same content (GOAL -> fast goal, UNKNOWN -> fast gaps, the rest
# -> claims); the runtime Policy sees claims + constraints only, so goal / gaps are invisible in BOTH arms (5.2 finding)
GOLD_TO_FAST = dict(goal='goal', unknown='gaps')


def fsha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def text_sha(t):
    return hashlib.sha256((t or '').encode()).hexdigest()


class Refused(SystemExit):
    pass


def runtime_versions():
    return dict(assessment=A3.ASSESS3_VERSION, relate=A3.RELATE_VERSION, policy=PO.POLICY_VERSION,
                revision=REV.REVISION_VERSION_R2, pipeline=PL.PIPELINE_VERSION, contract=RT.CONTRACT_VERSION,
                contract_digest=RT.contract_digest(), row_schema=RT.ROLE_TASK_VERSION, d1=D1_VERSION)


# ------------------------------------------------------------------ sources (guarded; identities checked)
class Sources:
    def __init__(self, *, a_pkg=A_PKG, role_dir=ROLE_DIR, split=SPLIT, dev=DEV, split_sha=SPLIT_SHA):
        self.reads, self.checks = [], {}
        self._held(Path(a_pkg), Path(role_dir), Path(split), split_sha)
        self._dev(Path(dev))

    def _held(self, a_pkg, role_dir, split, split_sha):
        sp = json.loads(split.read_text())
        doc = dict(heldout_families=sp['heldout_families'], fit_row_ids=sp['fit_row_ids'],
                   heldout_row_ids=sp['heldout_row_ids'])
        if C.sha(doc) != split_sha:
            raise Refused('held-out split identity differs from the approved split')
        rec = json.loads((role_dir / 'COMPILE_RECEIPT.json').read_text())
        if rec['contract_digest'] != RT.contract_digest():
            raise Refused('compiled role tasks were not built by the current contract')
        want = {Path(w['path']).name: w['sha256'] for w in rec['written']}
        rows_path = role_dir / 'role_tasks.private.jsonl'
        if want.get(rows_path.name) != fsha(rows_path):
            raise Refused('role_tasks file differs from its compile receipt')
        stored = {r['row_id']: r for r in C.read_jsonl(rows_path)}
        res, err = CR.compile_package(a_pkg)
        if err:
            raise Refused('A package refused: %s' % err)
        live = {r['row_id']: r for r in res['rows']}
        self.held, self.held_obs = [], {}
        for rid in sp['heldout_row_ids']:
            r, s = live.get(rid), stored.get(rid)
            if r is None or s is None or digest(r['messages']) != digest(s['messages']) or r['expect'] != s['expect']:
                raise Refused('held-out row %s differs between the receipt file and a fresh compile' % rid)
            self.held.append(r)
            self.held_obs[rid] = res['obs_of'][rid]
        self.reads += res['pkg'].reads + [dict(path=str(split), sha256=fsha(split), purpose='heldout_split'),
                                          dict(path=str(rows_path), sha256=fsha(rows_path), purpose='compiled_rows')]
        self.checks['heldout'] = dict(rows=len(self.held), split_sha256=split_sha, contract_digest=RT.contract_digest(),
                                      by_task=dict(Counter(r['task_key'] for r in self.held)),
                                      families=len({r['family_id'] for r in self.held}))
        # B-side exposure check (hash only): which dev texts also occur in the A B_training package
        self._fit_texts = set()
        for r in res['fit']:
            try:
                ev = json.loads(r['messages'][-1]['content']).get('evidence') or []
            except (ValueError, KeyError, TypeError, AttributeError):
                ev = []
            self._fit_texts |= {text_sha(RT._ws(e.get('text', ''))) for e in ev if isinstance(e, dict)}
        for c in res['cf']:
            self._fit_texts |= {text_sha(RT._ws(e.get('text', ''))) for e in c.get('evidence') or []}

    def _dev(self, dev):
        g = Guarded(dev, audiences=B_EVAL_AUDIENCES)
        self.dev_manifest_sha256 = fsha(dev / 'manifest.json')
        self.x1 = g.open('x1_inputs.private.jsonl', 'dev_x1')
        self.x2g = g.open('x2_gold_state_inputs.private.jsonl', 'dev_x2_gold')
        self.x2p = g.open('x2_predicted_state_inputs.private.jsonl', 'dev_x2_pred')
        self.reads += g.reads
        never = sorted(n for n, m in g.manifest['files'].items() if m.get('audience') not in B_EVAL_AUDIENCES)
        if [r['case_id'] for r in self.x2g] != [r['case_id'] for r in self.x2p]:
            raise Refused('gold / predicted arms differ in cases or order')
        for a, b in zip(self.x2g, self.x2p):
            if a['evidence'] != b['evidence'] or a['candidate_plans'] != b['candidate_plans']:
                raise Refused('gold / predicted arms differ in evidence or candidates: ' + a['case_id'])
            if 'gold_state' in b:
                raise Refused('predicted-state input carries a gold state: ' + b['case_id'])
        dev_texts = [text_sha(RT._ws(e['text'])) for r in self.x1 + self.x2g for e in r['evidence']]
        now_texts = [text_sha(RT._ws(r['evidence'][-1]['text'])) for r in self.x1 + self.x2g]
        self.checks['dev'] = dict(manifest_sha256=self.dev_manifest_sha256, never_opened=never,
                                  x1=len(self.x1), x2=len(self.x2g),
                                  arms_same_evidence_and_candidates=True, predicted_arm_has_no_gold_state=True,
                                  status=g.manifest.get('metadata', {}).get('status'),
                                  b_exposure_check=dict(
                                      basis='sha256 of whitespace-normalised evidence text vs every evidence text of the '
                                            'A B_training package for_b_v02_r2 (fit + concrete_fit)',
                                      dev_evidence_texts=len(dev_texts),
                                      also_in_b_training=sum(t in self._fit_texts for t in dev_texts),
                                      dev_current_requests=len(now_texts),
                                      current_request_in_b_training=sum(t in self._fit_texts for t in now_texts)))


def a_confirmation(path, dev_manifest_sha256):
    """Pre-run check 1. -> (ok, detail). A's own written confirmation, bound to the dev manifest bytes."""
    p = Path(path)
    if not p.is_file():
        return False, 'no A confirmation file (%s)' % p
    d = json.loads(p.read_text())
    need = ('source_isolation_confirmed', 'purpose_confirmed', 'real_identity_confirmed')
    missing = [k for k in need if d.get(k) is not True]
    if d.get('dev_manifest_sha256') != dev_manifest_sha256:
        return False, 'A confirmation names another dev manifest'
    if missing:
        return False, 'A confirmation lacks: ' + ', '.join(missing)
    return True, dict(path=str(p), sha256=fsha(p), producer=d.get('producer'), utc=d.get('utc'))


# ------------------------------------------------------------------ builders (deterministic; runtime functions only)
def _case_ctx(case, tag):
    sit, supplied = RT.situation_of(case)
    ctx, obs, label, unit = RT.context(f'd1:{tag}:{case["case_id"]}', case['case_id'], case['evidence'], sit,
                                       sections=A3.SECTIONS)
    ev = case['evidence']
    return dict(ctx=ctx, obs=obs, label=label, unit=unit, roles=RT._roles(ev), last=ev[-1]['evidence_id'],
                order_of={e['evidence_id']: i for i, e in enumerate(ev)}, situation=sit, situation_supplied=supplied)


def x1_relate_inputs(case, k):
    olds, news, pairs = [], [], []
    for j, r in enumerate(case.get('relations') or []):
        o, _ = RT._claim(f's{j}', r['old_proposition'], [], k['roles'], k['last'], k['unit'], k['order_of'])
        n, _ = RT._claim(f'c{j}', r['new_proposition'], [], k['roles'], k['last'], k['unit'], k['order_of'])
        olds.append(o); news.append(n); pairs.append((j, o['claim_id']))
    return olds, news, pairs[:6]


def gold_state(case, k):
    """A gold_state -> the structures the a3 parser produces (claims + fast). Dropped fields are counted."""
    fast = dict(goal='unknown', situation='unknown', affect='unknown', need=[], readiness='unknown', constraints=[],
                gaps=[], unknowns=[])
    claims, goals, dropped = [], [], Counter()
    for j, s in enumerate(case['gold_state']):
        kind = s.get('kind')
        if kind == 'goal':
            goals.append(RT._clean(s['proposition'], 200)); dropped['goal->fast.goal (not shown to Policy)'] += 1
            continue
        if kind == 'unknown':
            fast['gaps'].append(RT._clean(s['proposition'], 200)); dropped['unknown->fast.gaps (not shown to Policy)'] += 1
            continue
        rk = RT.KIND_A2R.get(kind, kind)
        refs = [r for r in s.get('evidence_refs') or [] if r in k['roles']]
        now = k['last'] in refs
        src = [k['unit'][r] for r in refs if r != k['last']]
        who, ok = RT._who(s.get('subject', ''))
        users = any(k['roles'][r] == 'user' for r in refs)
        claims.append(dict(claim_id=f'g{j}', subject=who if ok else 'unknown', attribute=rk, kind=rk,
                           value=RT._clean(s['proposition'], 200),
                           assertion_kind={'explicit': 'explicit', 'report': 'report', 'unknown': 'unknown'}.get(
                               s.get('epistemic'), 'inferred'),
                           source_ids=src, report_order=max((k['order_of'][r] for r in refs if r != k['last']), default=None),
                           scope=RT.SCOPE_A2R.get(RT._ws(s.get('scope') or '')) or 'unknown', validity='active',
                           relations=[dict(kind='current_request')] if now else [], order_basis='native',
                           source_role='current_user' if (users or now) else 'unknown_supporter'))
        for f in ('event', 'time'):
            if s.get(f):
                dropped[f'{f} (no runtime field)'] += 1
    if goals:
        fast['goal'] = '; '.join(goals)
    claims, _ = REV.revise_r2([], claims, [])
    return claims, fast, dict(dropped)


def predicted_state(text, k, out=None):
    env = A3.parse(text, k['obs'], finish_reason=(out or {}).get('finish_reason'),
                   model_id=(out or {}).get('g_id') or 'unknown')
    if env.state['parser_status'] == 'fallback_raw':
        return [], {}, env
    claims, _ = REV.revise_r2([], list(env.state['claims']), [])
    return claims, env.state['fast'], env


def policy_request(k, claims, fast, cands):
    notes = PO.state_notes(claims, fast, k['obs'].all_refs)
    msgs = PO.messages(PO.situation_note(k['situation']), A3.recent_block(k['obs']), notes[0], None, k['ctx'].query,
                       cands)
    return msgs, notes


def d6_request(k, claims, fast, notes, cands, text):
    plans, choice, receipt = PO.parse(text, notes[1], cands)
    dec = PO.gate(plans, choice, notes[2], scorer=None, scorer_mode='record')
    row = dict(schema_version=C.STATE_SCHEMA_V13, task_id=k['ctx'].task_id, observation_sha=k['obs'].sha(), fast=fast,
               slow_refs=[], claims=claims, source_status={}, parser_status='ok', model_id='gold_state',
               version=PL.PIPELINE_VERSION)
    msgs = RD.final_messages(k['ctx'].situation, k['ctx'].recent, k['ctx'].query,
                             state_text=S.render_state(row, k['obs'].all_refs), records_text=None, skill=None,
                             plan_text=PO.render_decision(dec, plans), guidance=None,
                             dialogue_situation=k['ctx'].dialogue_situation)
    return msgs, dict(plans=plans, choice=choice, receipt=receipt, decision=dec)


# ------------------------------------------------------------------ items
class Items:
    """Every D1 item with its static request (or its dynamic binding rule) and its format check."""

    def __init__(self, src: Sources):
        self.src, self.items, self.k = src, [], {}
        self.refused = Counter()
        for task, key in H_TASKS:
            rows = sorted((r for r in src.held if r['task_key'] == key), key=lambda r: r['row_id'])
            for i, r in enumerate(rows):
                self._add(task, r['row_id'], i, r['request_kind'], r['messages'], row=r)
        for i, c in enumerate(src.x1):
            k = self._ctx(c, 'x1')
            if k is None:
                continue
            self._add('X1.assess', c['case_id'], i, 'assess', A3.messages(k['obs'], None), k=k)
            olds, news, pairs = x1_relate_inputs(c, k)
            if pairs:
                msgs, labs = A3.relate_messages(k['obs'], None, pairs, news, olds, k['obs'].all_refs)
                self._add('X1.relate', c['case_id'], i, 'relate', msgs, k=k, pairs=pairs, labels=labs,
                          relations=len(c.get('relations') or []))
        self.gold = {}
        for i, (g, p) in enumerate(zip(src.x2g, src.x2p)):
            k = self._ctx(g, 'x2')
            if k is None:
                continue
            cands = [(c['actor'], c['text']) for c in g['candidate_plans']]
            claims, fast, dropped = gold_state(g, k)
            msgs, notes = policy_request(k, claims, fast, cands)
            self.gold[g['case_id']] = dict(claims=claims, fast=fast, notes=notes, dropped=dropped)
            self._add('X2G.policy', g['case_id'], i, 'policy', msgs, k=k, cands=cands, notes=notes,
                      aids=[c['aid'] for c in g['candidate_plans']])
            self._add('X2P.assess', p['case_id'], i, 'assess', A3.messages(k['obs'], None), k=k)
            self._add('X2P.policy', p['case_id'], i, 'policy', None, k=k, cands=cands,
                      aids=[c['aid'] for c in p['candidate_plans']])
            self._add('D6.reply', g['case_id'], i, 'final', None, k=k, cands=cands)
        self.by_id = {it['id']: it for it in self.items}
        self.by_task = defaultdict(list)
        for it in self.items:
            self.by_task[it['task']].append(it)

    def _ctx(self, case, tag):
        try:
            return _case_ctx(case, tag)
        except RT.Refused as e:
            self.refused['%s: %s' % (tag, e)] += 1
            return None

    def _add(self, task, ref, order, kind, messages, **meta):
        it = dict(id=f'{task}|{ref}', task=task, ref=ref, order=order, kind=kind, max_new_tokens=MAX_NEW[kind],
                  dynamic=task in DYNAMIC, upstream=f'{DYNAMIC[task]}|{ref}' if task in DYNAMIC else None,
                  messages=messages, messages_sha256=digest(messages) if messages is not None else None, meta=meta)
        self.items.append(it)

    # dynamic request from the actual upstream output (never pre-forged)
    def build_dynamic(self, it, up_out):
        m = it['meta']
        if it['task'] == 'X2P.policy':
            claims, fast, env = predicted_state(up_out.get('text'), m['k'], up_out)
            msgs, notes = policy_request(m['k'], claims, fast, m['cands'])
            return msgs, dict(notes=notes, parser_status=env.state['parser_status'])
        if it['task'] == 'D6.reply':
            g = self.gold[it['ref']]
            msgs, dd = d6_request(m['k'], g['claims'], g['fast'], g['notes'], m['cands'], up_out.get('text'))
            return msgs, dict(decision=dd['decision'])
        raise ValueError(it['task'])

    def format_ok(self, it, out, dyn=None):
        """Parser-level only (never semantic)."""
        text = (out or {}).get('text') or ''
        m = it['meta']
        if it['kind'] == 'assess':
            obs = self.src.held_obs[it['ref']] if it['task'].startswith('H.') else m['k']['obs']
            return A3.parse(text, obs).state['parser_status'] != 'fallback_raw'
        if it['kind'] == 'relate':
            if it['task'] == 'H.relation':
                e = m['row']['expect']
                pairs = [tuple(p) for p in e['pairs']]
                labels = dict(C={int(a): b for a, b in e['rel_labels']['C'].items()}, S=dict(e['rel_labels']['S']))
            else:
                pairs, labels = m['pairs'], m['labels']
            return A3.parse_relate(text, pairs, labels)[1]['judged'] > 0
        if it['kind'] == 'policy':
            if it['task'] == 'H.policy':
                row = m['row']
                labels, cands = row['notes_labels'], [tuple(c) for c in row['candidates']]
            elif it['task'] == 'X2G.policy':
                labels, cands = m['notes'][1], m['cands']
            else:
                labels, cands = dyn['notes'][1], m['cands']
            plans = PO.parse(text, labels, cands)[0]
            return any(p['fits'] is not None for p in plans.values())
        return bool(text.strip())

    def plan_doc(self):
        rows = [dict(id=it['id'], task=it['task'], order=it['order'], kind=it['kind'], max_new_tokens=it['max_new_tokens'],
                     dynamic=it['dynamic'], upstream=it['upstream'], messages_sha256=it['messages_sha256'])
                for it in self.items]
        return rows


# ------------------------------------------------------------------ previous stages
def load_prev(runs):
    """Sealed stage runs -> (issued {id: request row}, status {id: status}, outputs {id: out}, bindings {id: binding})."""
    issued, status, outs, bindings, ledgers = {}, {}, {}, {}, []
    for r in runs:
        r = Path(r)
        run = json.loads((r / 'STAGE_RUN.json').read_text())
        mdir = Path(run['manifest_dir'])
        st = json.loads((mdir / 'STAGE.json').read_text())
        if st.get('d1_version') != D1_VERSION:
            raise Refused('previous stage is not a D1 stage: %s' % mdir)
        bindings.update(st.get('dynamic_bindings') or {})
        req = {q['logical_id']: q for q in C.read_jsonl(mdir / 'requests.private.jsonl')}
        for lid, q in req.items():
            if lid in issued:
                raise Refused('an item was issued twice: ' + lid)
            issued[lid] = q
        for s in C.read_jsonl(r / 'stage_status.private.jsonl'):
            status[s['call_id']] = s['status']
        for o in C.read_jsonl(r / 'stage_outputs.private.jsonl'):
            q = req.get(o['call_id'])
            if q is None or o['messages_sha256'] != q['messages_sha256'] or o['request_sha256'] != q['request_sha256']:
                raise Refused('STOP_ALL: a sealed output does not match its issued request: ' + o['call_id'])
            outs[o['call_id']] = o
        led = r / 'model/LEDGER.001.jsonl'
        ledgers.append(dict(run=str(r), outputs_sha256=run.get('outputs_sha256'), statuses=run.get('statuses')))
    return issued, status, outs, bindings, ledgers


def lid(item_id):
    return 'd1:' + item_id


def task_states(items: Items, issued, status, outs, dev_ok):
    """Preregistered first-20 rule per task -> {task: state} and the eligible items."""
    states, eligible = {}, []
    for task in TASKS:
        its = items.by_task.get(task, [])
        if task in DEV_TASKS and not dev_ok:
            states[task] = dict(state='awaiting_A_confirmation', items=len(its)); continue
        blocked, ready = [], []
        for it in its:
            if lid(it['id']) in issued:
                continue
            if it['dynamic']:
                up = lid(it['upstream'])
                if up in outs:
                    ready.append(it)
                elif (up in issued or items.by_id.get(it['upstream']) is None
                      or states.get(DYNAMIC[task], {}).get('state') == 'stopped_format'):
                    blocked.append(it['id'])          # upstream failed / stopped -> never issued (missing)
                # else: upstream not yet issued -> wait
            else:
                ready.append(it)
        probe = [it for it in its if it['id'] not in blocked][:PROBE]
        probe_done = all(lid(it['id']) in issued for it in probe)
        returned = [it for it in probe if lid(it['id']) in outs]
        fails = None
        if probe_done and probe:
            fails = sum(not items.format_ok(it, outs[lid(it['id'])], items_dyn(items, it, outs)) for it in returned)
            rate = fails / len(returned) if returned else 1.0
            if rate > FORMAT_STOP:
                states[task] = dict(state='stopped_format', probe=len(probe), returned=len(returned),
                                    format_failures=fails, rate=round(rate, 3), blocked_upstream=len(blocked)); continue
            take = ready
        else:
            pid = {it['id'] for it in probe}
            take = [it for it in ready if it['id'] in pid]
        eligible += take
        states[task] = dict(state='probe' if not probe_done else 'passed_probe', items=len(its),
                            issued=sum(lid(it['id']) in issued for it in its), pending_now=len(take),
                            blocked_upstream=len(blocked),
                            probe_format_failures=fails, probe_returned=len(returned) if probe_done else None)
    return states, eligible


def items_dyn(items, it, outs):
    if not it['dynamic']:
        return None
    return items.build_dynamic(it, outs[lid(it['upstream'])])[1]


def error_rate(issued, status):
    att = [s for k, s in status.items() if k in issued and s in ('completed', 'length', 'failed')]
    return (sum(s == 'failed' for s in att) / len(att)) if att else 0.0, len(att)


# ------------------------------------------------------------------ commands
def cmd_plan(a):
    out = Path(a.out)
    if out.exists():
        raise SystemExit('plan directory exists; plans are immutable')
    src = Sources()
    items = Items(src)
    counts = dict(Counter(it['task'] for it in items.items))
    exact = all(counts.get(t, 0) == n for t, n in EXPECTED.items() if t not in UPPER_BOUND)
    bound = all(counts.get(t, 0) <= EXPECTED[t] for t in UPPER_BOUND)
    if not (exact and bound) or len(items.items) > TOTAL_CALLS or items.refused:
        raise Refused('item population differs from the application: %s refused=%s' % (counts, dict(items.refused)))
    rows = items.plan_doc()
    out.mkdir(parents=True)
    C.write_jsonl(out / 'PLAN_ITEMS.jsonl', rows)
    plan = dict(protocol=D1_VERSION, status='PLAN_ONLY_NO_CALL', application='APPLICATION_B9_D1_DIAGNOSTIC.json @ 0db48c39',
                approval='researcher 12-11 (B9-D1: G0 no adapter, <=186 calls, GPU <=1800 s, wait <=12 h)',
                code_head=X.git('rev-parse', 'HEAD'), code_clean=not X.git('status', '--porcelain'),
                runtime=runtime_versions(), contract_binding=dict(
                    application=CONTRACT_V1, used=RT.contract_digest(),
                    delta='v2 changes only the 6 H.relation requests (endpoint subject/attribute/scope unknown '
                          'instead of invented user/statement/session) and their scoring (plain addition masked, '
                          'host outcome only); population, tasks, controls and call count unchanged'),
                items=len(rows), approved_max=TOTAL_CALLS, by_task=counts, static=sum(not r['dynamic'] for r in rows),
                dynamic=sum(r['dynamic'] for r in rows), items_sha256=C.file_sha(out / 'PLAN_ITEMS.jsonl'),
                max_new_tokens=MAX_NEW, caps_update=CAPS_UPDATE,
                rules=dict(probe=PROBE, format_stop=FORMAT_STOP, error_stop=ERROR_STOP, no_reissue=True,
                           format_definition='assess: a3 fallback_raw; relate: no offered pair judged; policy: no '
                                             'candidate with FITS; reply: empty'),
                sources=dict(reads=src.reads, checks=src.checks),
                x2_gold_map=dict(rule='gold goal -> fast.goal, unknown -> fast.gaps (both invisible to the runtime '
                                      'Policy, as for a3 output); other kinds -> claims via role_tasks.KIND_A2R; event / '
                                      'time have no runtime field (dropped, counted)',
                                 dropped=dict(sum((Counter(g['dropped']) for g in items.gold.values()), Counter()))),
                never_opened=src.checks['dev']['never_opened'], model_calls=0, gpu_seconds=0,
                utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
    X.jdump(out / 'PLAN.json', plan)
    print(json.dumps({k: plan[k] for k in ('items', 'by_task', 'static', 'dynamic', 'items_sha256', 'code_head')}, indent=1))


def cmd_stage(a):
    out = Path(a.out)
    if out.exists():
        raise SystemExit('stage directory exists; stages are immutable')
    t0 = time.monotonic()
    plan_dir = Path(a.plan)
    plan = json.loads((plan_dir / 'PLAN.json').read_text())
    if C.file_sha(plan_dir / 'PLAN_ITEMS.jsonl') != plan['items_sha256']:
        raise Refused('STOP_ALL: plan items differ from the plan record')
    frozen = {r['id']: r for r in C.read_jsonl(plan_dir / 'PLAN_ITEMS.jsonl')}
    src = Sources()
    items = Items(src)
    for it in items.items:                       # pre-run check 3: every static request equals the frozen plan
        f = frozen.get(it['id'])
        if f is None or f['messages_sha256'] != it['messages_sha256'] or f['max_new_tokens'] != it['max_new_tokens']:
            raise Refused('STOP_ALL: request differs from the frozen plan: ' + it['id'])
    if set(frozen) != set(items.by_id):
        raise Refused('STOP_ALL: item set differs from the frozen plan')
    issued, status, outs, bindings, ledgers = load_prev(a.prev or [])
    for i, b in bindings.items():                # dynamic identities: upstream output + deterministic rebuild
        it = items.by_id[i[len('d1:'):]]
        up = outs.get(b['upstream_logical_id'])
        if up is None or text_sha(up.get('text')) != b['upstream_output_sha256']:
            raise Refused('STOP_ALL: dynamic binding lost its upstream output: ' + i)
        if digest(items.build_dynamic(it, up)[0]) != b['messages_sha256'] or issued[i]['messages_sha256'] != b['messages_sha256']:
            raise Refused('STOP_ALL: dynamic request does not rebuild from its upstream output: ' + i)
    er, att = error_rate(issued, status)
    if er > ERROR_STOP:
        raise Refused('STOP_ALL: generation error rate %.3f > %.2f over %d attempted calls' % (er, ERROR_STOP, att))
    dev_ok, dev_detail = a_confirmation(a.a_confirmation, src.dev_manifest_sha256)
    states, eligible = task_states(items, issued, status, outs, dev_ok)
    if len(issued) + len(eligible) > TOTAL_CALLS:
        raise Refused('STOP_ALL: call count would exceed the approved 186')
    mock = a.generator == 'MOCK'
    from metacom_pm.need_aware.runtime import models as M
    from metacom_pm.need_aware.adaptive_v1 import run as RUN
    import prepare_run as PR
    if mock:
        binding, spec = X.mock_binding(), None
        chat_ids = lambda msgs: [len(m['content'].split()) for m in msgs]
    else:
        binding, spec = X.real_binding(a.generator, None)
        _, native = X.counter('native')
        chat_ids = native.chat_ids
    rows, dyn = [], {}
    for it in eligible:
        if it['dynamic']:
            up = outs[lid(it['upstream'])]
            msgs, _ = items.build_dynamic(it, up)
            dyn[lid(it['id'])] = dict(upstream_logical_id=lid(it['upstream']), upstream_request_sha256=up['request_sha256'],
                                      upstream_output_sha256=text_sha(up.get('text')), builder=D1_VERSION,
                                      runtime=digest(runtime_versions()), messages_sha256=digest(msgs))
        else:
            msgs = it['messages']
        rows.append(RUN.request_row(lid(it['id']), dict(task_id=it['ref'], arm='D1.' + it['task']),
                                    dict(kind=it['kind'], messages=msgs, max_new_tokens=it['max_new_tokens']),
                                    binding=binding, chat_ids=chat_ids, decode_for=X.decode_for(binding),
                                    capacity=M.capacity))
    out.mkdir(parents=True)
    stage = dict(d1_version=D1_VERSION, plan=str(plan_dir), plan_items_sha256=plan['items_sha256'],
                 code_head=X.git('rev-parse', 'HEAD'), code_clean=not X.git('status', '--porcelain'),
                 runtime=runtime_versions(), prev=[str(p) for p in a.prev or []], prev_ledgers=ledgers,
                 issued_before=len(issued), outputs_before=len(outs), error_rate_before=round(er, 4),
                 attempted_before=att, task_states=states, dev_confirmation=dev_detail if dev_ok else dict(missing=dev_detail),
                 dynamic_bindings=dyn, pending=len(rows), by_task=dict(Counter(r['arm'] for r in rows)),
                 generator=binding['label'], g_id=binding['g_id'], result_kind='mock' if mock else 'model')
    if rows:
        PR.write_request_stage(out, rows, stage, binding=binding, spec=spec, cfg=X.AG.NACConfig(),
                               gpu_seconds=a.gpu_seconds, mock=mock, adapter_identity=None,
                               extra_kinds=tuple((k, n) for k, n in MAX_NEW.items() if k != 'final'),
                               scope='NAC B9-D1 strong-prompt diagnostic (approved 12-11): one stage',
                               caps_update=dict(CAPS_UPDATE, max_physical_calls=len(rows)))
    else:
        stage['status'] = 'NOTHING_PENDING'
    stage['cpu_seconds'] = round(time.monotonic() - t0, 2)
    X.jdump(out / 'STAGE.json', stage)
    print(json.dumps(dict(pending=len(rows), by_task=stage['by_task'], dev_ok=dev_ok,
                          states={k: v['state'] for k, v in states.items()}), indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('plan'); p.add_argument('--out', required=True)
    p = sub.add_parser('stage'); p.add_argument('--plan', required=True); p.add_argument('--out', required=True)
    p.add_argument('--prev', nargs='*', default=[]); p.add_argument('--generator', default='Qwen35')
    p.add_argument('--gpu-seconds', type=float, default=1800.0)
    p.add_argument('--a-confirmation', default=str(A_CONFIRMATION))
    a = ap.parse_args(argv)
    return dict(plan=cmd_plan, stage=cmd_stage)[a.cmd](a)


if __name__ == '__main__':
    sys.exit(main())
