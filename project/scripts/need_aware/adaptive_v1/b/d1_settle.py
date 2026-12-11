#!/usr/bin/env python
"""B9-D1 settlement (CPU, no model): B scoring of the held-out role tasks + per-module host/format facts + the legal
handoff of the dev outputs to A. Parsers, host and builders are imported from the D1 EXEC tree (the run's identity),
never from a later tree.

usage: d1_settle.py --exec TREE --plan PLAN_DIR --runs RUN/stage ... --out NEW_DIR

B scores ONLY the B held-out rows (compiled expect, decision fields; masked fields have no denominator):
  H.state     per expected claim: a parsed claim citing the same evidence unit (recall), its kind / assertion /
              subject / scope given that match; goal present; constraint / gap line counts; inferred-as-fact count
  H.feedback  per expected target: a FEEDBACK line bound to that earlier reply; kind where A's kind is mapped
  H.relation  runtime label (raw) and the host outcome under the run's revision r2.1 (plain addition: host outcome
              only; G12 makes unknown-subject pairs non-destructive BY CONSTRUCTION -- reported, not credited)
  H.policy    FITS vs compiled fits (y), DEP status vs supervised C, gate refusals; next to the D->Y lookup
              (relation_oracle: 'no' iff a compiled DEP is violated) and actor-only baselines on the same plans
Dev items (X1 / X2 / D6) are NOT scored by B (gold is A_only): their parsed predictions are exported in A's
prediction_schema (private, A audience). B adds only facts that need no gold: format, finish, length, gold-vs-
predicted arm label agreement on the same aid, and whether the reply text contains the chosen plan (presence, not
quality). Format facts are never semantic evaluation."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import sys
import time

_LAB = re.compile(r'\b(H\d+|R\d+|NOW)\b')
_Q = re.compile(r'["“”「『](.*?)["“”」』]')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--exec', required=True); ap.add_argument('--plan', required=True)
    ap.add_argument('--runs', nargs='+', required=True); ap.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    sys.dont_write_bytecode = True     # never write into the frozen exec tree (its executor guard refuses .pyc)
    sys.path.insert(0, str(Path(a.exec) / 'project/scripts/need_aware/adaptive_v1/b'))
    import d1_diag as D                                    # its _common binds the exec tree's src
    from d1_diag import A3, PO, REV, RT, C, digest
    out = Path(a.out)
    if out.exists():
        raise SystemExit('settlement directory exists; immutable')
    plan = json.loads((Path(a.plan) / 'PLAN.json').read_text())
    src = D.Sources()
    items = D.Items(src)
    issued, status, outs, bindings, ledgers = D.load_prev(a.runs)
    gpu, loads = 0.0, 0
    for r in a.runs:
        ev = [json.loads(x) for x in (Path(r) / 'model/LEDGER.001.jsonl').read_text().splitlines() if x.strip()]
        s = [e for e in ev if e['event'] == 'RUN_SUMMARY']
        gpu += float(s[-1]['gpu_seconds']) if s else float('nan')
        loads += sum(e['event'] == 'LOAD_OK' for e in ev)
    acct = Counter()
    for it in items.items:
        l = D.lid(it['id'])
        acct[(it['task'], 'output' if l in outs else status.get(l, 'not_issued') if l in issued else 'not_issued')] += 1
    fin = Counter((outs[l]['finish_reason']) for l in outs)
    res = dict(protocol='nac-b-d1-settlement-v1', exec_head=plan['code_head'], plan_items_sha256=plan['items_sha256'],
               runs=[str(r) for r in a.runs], gpu_seconds=round(gpu, 1), model_loads=loads,
               logical_outputs=len(outs), physical_calls=len({o['request_sha256'] for o in outs.values()}),
               reused_exact=sum(bool(o.get('reused_exact')) for o in outs.values()),
               accounting={'%s|%s' % k: n for k, n in sorted(acct.items())}, finish=dict(fin))
    res['code'] = {m.__name__: m.__file__ for m in (D, A3, PO, REV, RT)}
    if any(not f.startswith(str(Path(a.exec))) for f in res['code'].values()):
        raise SystemExit('settlement must use the run exec tree code: %s' % res['code'])
    res['revision_version'] = REV.REVISION_VERSION_R2
    priv = defaultdict(list)
    res['format'] = _format(D, items, outs)
    res['H'] = _score_held(D, A3, PO, REV, RT, items, src, outs, priv)
    res['dev_facts'], handoff = _dev(D, A3, PO, RT, items, outs, priv)
    res['policy_input_audit'] = _input_audit(D, PO, items, outs)
    out.mkdir(parents=True)
    for k, v in priv.items():
        (out / f'{k}.private.jsonl').write_text(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in v))
    hd = out / 'handoff_A'
    hd.mkdir()
    files = {}
    for name, rows in handoff.items():
        p = hd / f'{name}.private.jsonl'
        p.write_text(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in rows))
        files[p.name] = dict(sha256=hashlib.sha256(p.read_bytes()).hexdigest(), rows=len(rows), audience='A_evaluation')
    (hd / 'MANIFEST.json').write_text(json.dumps(dict(
        protocol='nac-b-d1-handoff-v1', producer='B', exec_head=plan['code_head'], files=files,
        prediction_schema='A dev_interface_r3 CONTRACT.json prediction_schema (+ runtime fields, documented)',
        label_map=dict(yes='acceptable', no='unacceptable', conditional='unknown', missing='missing (a failure)'),
        condition_rule='per plan over the parsed needs/limits DEP lines: any violated -> not_met; all satisfied -> met; '
                       'otherwise unknown; no needs/limits line -> null (not produced)',
        relation_note='runtime relation names; a_label_if_unique only where the runtime name maps back to one A '
                      'label; scope / evidence_refs are not produced by the runtime REL line (A supplied endpoints)',
        situation='UNKNOWN_SOURCE for every dev case (A supplies none; never same-agent)'), indent=1))
    res['handoff'] = files
    res['utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    res['not_evidence'] = ('dev items are diagnostic (A: DIAGNOSTIC_ONLY_ALREADY_EXPOSED_NOT_CONFIRMATORY); B held-out '
                           'scores are development diagnostics on v0.2 labels with known D->Y shortcut; format facts '
                           'are not semantic evaluation')
    (out / 'SETTLEMENT.json').write_text(json.dumps(res, indent=1, ensure_ascii=False))
    print(json.dumps({k: res[k] for k in ('gpu_seconds', 'logical_outputs', 'physical_calls', 'format', 'H')},
                     indent=1, ensure_ascii=False)[:6000])


def _format(D, items, outs):
    f = {}
    for task, its in items.by_task.items():
        got = [it for it in its if D.lid(it['id']) in outs]
        ok = 0
        for it in got:
            o = outs[D.lid(it['id'])]
            dyn = D.items_dyn(items, it, outs) if it['dynamic'] else None
            ok += bool(items.format_ok(it, o, dyn))
        toks = [outs[D.lid(it['id'])].get('output_tokens') or 0 for it in got]
        f[task] = dict(items=len(its), outputs=len(got), format_ok=ok,
                       length_stops=sum(outs[D.lid(it['id'])]['finish_reason'] == 'length' for it in got),
                       output_tokens_p50=sorted(toks)[len(toks) // 2] if toks else None)
    return f


def _score_held(D, A3, PO, REV, RT, items, src, outs, priv):
    S = {}
    # ---------------- state
    c = Counter()
    for it in items.by_task.get('H.state', []):
        o = outs.get(D.lid(it['id']))
        if o is None:
            c['missing'] += 1; continue
        row, obs = it['meta']['row'], src.held_obs[it['ref']]
        env = A3.parse(o.get('text'), obs, finish_reason=o['finish_reason'])     # as the runtime would
        st, e = env.state, row['expect']
        c['rows'] += 1
        c['parser_ok'] += st['parser_status'] != 'fallback_raw'
        got = st['claims'] if st['parser_status'] != 'fallback_raw' else []
        unit = lambda x: 'NOW' if any(r.get('kind') == 'current_request' for r in x['relations']) else (x['source_ids'] or [None])[0]
        c['pred_claims'] += len(got)
        for x in e['claims']:
            c['exp_claims'] += 1
            m = [g for g in got if unit(g) == x['unit']]
            if not m:
                continue
            c['unit_recall'] += 1
            g = m[0]
            c['kind_eq'] += (g.get('kind') or S_kind(g)) == x['kind']
            c['assert_eq'] += g['assertion_kind'] == x['assertion']
            c['assert_said_eq'] += (g['assertion_kind'] in ('explicit', 'report')) == (x['assertion'] in ('explicit', 'report'))
            if x['subject'] is not None:
                c['subject_n'] += 1; c['subject_eq'] += g['subject'] == x['subject']
            if x['scope'] is not None:
                c['scope_n'] += 1; c['scope_eq'] += g['scope'] == x['scope']
        sv = _salvage(A3, D.S, o.get('text'), obs) if o['finish_reason'] == 'eos' else dict(claims=[], feedback=[], nf=Counter())
        c['claim_lines'] += sum(sv['nf'].values())
        for nf, n in sv['nf'].items():
            c[f'claim_lines_fields_{nf}'] += n
        for x in e['claims']:
            m = [g for g in sv['claims'] if g['unit'] == x['unit']]
            if not m:
                continue
            g = m[0]
            c['salv_unit_recall'] += 1
            c['salv_kind_eq'] += g['kind'] == x['kind']
            c['salv_assert_said_eq'] += (g['assertion'] in ('explicit', 'report')) == (x['assertion'] in ('explicit', 'report'))
            if x['subject'] is not None:
                c['salv_subject_n'] += 1; c['salv_subject_eq'] += g['subject'] == x['subject']
        c['salv_claims'] += len(sv['claims'])
        c['salv_unbound'] += sum(g['unit'] is None for g in sv['claims'])
        c['pred_inferred'] += sum(g['assertion_kind'] == 'inferred' for g in got)
        c['pred_unit_unmatched'] += sum(unit(g) not in {x['unit'] for x in e['claims']} for g in got)
        c['exp_goal'] += e['goal'] is not None
        c['goal_present'] += e['goal'] is not None and st['fast']['goal'] not in ('unknown', '', None)
        c['exp_constraints'] += len(e['constraints']); c['pred_constraints'] += len(st['fast']['constraints'])
        c['exp_gaps'] += len(e['gaps']); c['pred_gaps'] += len(st['fast']['gaps'])
        c['dropped_lines'] += len(env.receipt.get('dropped') or [])
        priv['H_state'].append(dict(row_id=it['ref'], parser=st['parser_status'], claims=len(got),
                                    dropped=env.receipt.get('dropped'), issues=env.receipt.get('issues')))
    S['state'] = dict(c)
    # ---------------- feedback
    c = Counter()
    for it in items.by_task.get('H.feedback', []):
        o = outs.get(D.lid(it['id']))
        if o is None:
            c['missing'] += 1; continue
        row, obs = it['meta']['row'], src.held_obs[it['ref']]
        env = A3.parse(o.get('text'), obs, finish_reason=o['finish_reason'])
        fbs = env.receipt['feedback'] if env.state['parser_status'] != 'fallback_raw' else []
        c['rows'] += 1; c['parser_ok'] += env.state['parser_status'] != 'fallback_raw'
        by_unit = {}
        for fb in fbs:
            by_unit.setdefault(fb['target'].get('unit_id'), fb)
        c['pred_lines'] += len(fbs)
        for x in row['expect']['feedback']:
            c['exp_targets'] += 1
            fb = by_unit.get(x['unit'])
            if fb is None:
                continue
            c['target_recall'] += 1
            if x['kind'] is not None:
                c['kind_n'] += 1; c['kind_eq'] += fb['kind'] == x['kind']
        c['extra_targets'] += len(set(by_unit) - {x['unit'] for x in row['expect']['feedback']})
        sv = _salvage(A3, D.S, o.get('text'), obs) if o['finish_reason'] == 'eos' else dict(feedback=[])
        su = {f['target'] for f in sv['feedback'] if f['target']}
        c['salv_lines'] += len(sv['feedback'])
        c['salv_kind_named'] += sum(f['kind'] != 'unknown' for f in sv['feedback'])
        for x in row['expect']['feedback']:
            c['salv_target_recall'] += x['unit'] in su
            if x['kind'] is not None:
                c['salv_kind_n'] += 1
                c['salv_kind_eq'] += any(f['target'] == x['unit'] and f['kind'] == x['kind'] for f in sv['feedback'])
        priv['H_feedback'].append(dict(row_id=it['ref'], kinds=[fb['kind'] for fb in fbs],
                                       a_open_label=row['expect'].get('open_label')))
    S['feedback'] = dict(c, note='kind_n counts only targets whose A open label maps to one runtime kind')
    # ---------------- relation
    c, labels = Counter(), Counter()
    for it in items.by_task.get('H.relation', []):
        o = outs.get(D.lid(it['id']))
        if o is None:
            c['missing'] += 1; continue
        row = it['meta']['row']
        e = row['expect']
        pairs = [tuple(p) for p in e['pairs']]
        labs = dict(C={int(k): v for k, v in e['rel_labels']['C'].items()}, S=dict(e['rel_labels']['S']))
        js, rec = A3.parse_relate(o.get('text'), pairs, labs)
        lab = js[0]['relation'] if js else None
        merged, log = REV.revise_r2(row['claims']['old'], row['claims']['new'], js)
        op = log[0].get('op') if log else None
        destructive = op in REV.REVISING
        labels[(e['a_label'], lab)] += 1
        c['rows'] += 1; c['judged'] += bool(js)
        if e['relation'] is not None:
            c['label_n'] += 1; c['label_eq'] += lab == e['relation']
        if e['host_outcome'] == 'non_destructive':
            c['addition_rows'] += 1
            c['addition_raw_label_destructive'] += lab in REV.REVISING
            c['addition_host_non_destructive'] += not destructive
        priv['H_relation'].append(dict(row_id=it['ref'], a_label=e['a_label'], model=lab, host_op=op,
                                       guard=log[0].get('downgraded') if log else None))
    S['relation'] = dict(c, labels={'%s->%s' % k: n for k, n in labels.items()},
                         note='endpoint subjects are unknown (v0.2 supplies none) -> r2.1 G12 makes every outcome '
                              'non-destructive by construction; the raw label is the informative fact')
    # ---------------- policy
    c = Counter()
    for it in items.by_task.get('H.policy', []):
        o = outs.get(D.lid(it['id']))
        if o is None:
            c['missing'] += 1; continue
        row = it['meta']['row']
        cands = [tuple(x) for x in row['candidates']]
        plans, choice, rec = PO.parse(o.get('text'), row['notes_labels'], cands)
        dec = PO.gate(plans, choice, set(row['expect']['hard']), scorer=None, scorer_mode='record')
        c['rows'] += 1
        for pid, x in row['expect']['plans'].items():
            p = plans.get(pid, {})
            if x['fits'] is None:
                continue
            c['plans'] += 1
            c['fits_present'] += p.get('fits') is not None
            c['fits_eq'] += p.get('fits') == x['fits']
            if x['fits'] in ('yes', 'no') and p.get('fits') is not None:
                c['bin_judged_n'] += 1; c['bin_judged_eq'] += p['fits'] == x['fits']
            if x['fits'] in ('yes', 'no'):
                c['bin_n'] += 1; c['bin_eq'] += p.get('fits') == x['fits']
                oracle = 'no' if any(d['status'] == 'violated' for d in x['deps']) else 'yes'
                c['oracle_eq'] += oracle == x['fits']
                c['actor_user_no'] += (cands[int(pid[1:]) - 1][0] == 'user') == (x['fits'] == 'no')
            for d in x['deps']:
                if d['status'] is None or d['status'] == 'n/a':
                    continue
                c['c_n'] += 1
                got = [n for n in p.get('needs', []) if n.get('ref') == d['ref']]
                c['c_eq'] += bool(got) and got[0]['status'] == d['status']
            if x['fits'] == 'no':
                c['y0'] += 1; c['y0_refused_by_gate'] += pid in (dec.get('refused') or {})
        c['chose_plan'] += (choice or {}).get('kind') == 'plan'
        c['rewrote_given_plan_lines'] += sum(i == 'plan_rewrites_given_candidate' for i in rec['issues'])
        c['rows_all_plans_judged'] += all(p.get('fits') is not None for p in plans.values())
        ch = (choice or {}).get('plan')
        if ch and ch in row['expect']['plans'] and row['expect']['plans'][ch]['fits'] is not None:
            c['chosen_supervised'] += 1; c['chosen_exp_' + str(row['expect']['plans'][ch]['fits'])] += 1
        fin = dec.get('plan_id')
        c['final_unjudged_plan'] += bool(fin) and plans[fin].get('fits') is None     # 5.3: unjudged != feasible
        c['final_mode_' + dec['mode']] += 1
        if fin and fin in row['expect']['plans'] and row['expect']['plans'][fin]['fits'] is not None:
            c['final_supervised'] += 1; c['final_exp_' + str(row['expect']['plans'][fin]['fits'])] += 1
        priv['H_policy'].append(dict(row_id=it['ref'], issues=rec['issues'], choice=choice, mode=dec['mode'],
                                     refused=dec.get('refused')))
    S['policy'] = dict(c, note='oracle_eq = D->Y lookup from compiled DEP statuses (v0.2: deterministic); '
                               'actor_user_no = actor-only rule; both on the same yes/no plans')
    return S


def _salvage(A3, S, text, obs):
    """DIAGNOSTIC ONLY (never runtime): read CLAIM / FEEDBACK lines leniently -- fields by position / enum, label and
    quote anywhere in the line -- to separate a field-format failure from the content. Binding uses the runtime bind."""
    refs = obs.all_refs
    by_label = {refs[u.unit_id]: u for u in list(obs.units) + list(obs.recent) if u.unit_id in refs}
    claims, fbs, nf = [], [], Counter()
    for raw in (text or '').splitlines():
        m = A3._LINE.match(raw)
        if not m:
            continue
        kind, body = m.group(1).upper(), m.group(2).strip()
        parts = [x.strip() for x in body.split('|')]
        labs = [l.group(1) for x in parts for l in [_LAB.search(x)] if l]
        qs = _Q.findall(body)
        if kind == 'CLAIM':
            nf[len(parts)] += 1
            if len(parts) < 4:
                continue
            rest = [x.lower() for x in parts[3:]]
            ak = next((x for x in rest if x in A3.C.ASSERTION_KINDS), 'unknown')
            lab = labs[-1] if labs else None
            u, st = None, 'no_label'
            if lab:
                u, _, st = A3.bind(lab, qs[-1] if qs else None, by_label, obs.query)
                if u is None:
                    u, _, st = A3.bind(lab, None, by_label, obs.query)
            if u == 'NOW' and ak == 'report':
                ak = 'explicit'
            claims.append(dict(subject=S._subject(parts[0]), kind=A3.kind3(parts[1]), assertion=ak,
                               unit='NOW' if u == 'NOW' else getattr(u, 'unit_id', None), bind=st))
        elif kind == 'FEEDBACK':
            low = re.findall(r'[a-z_]+', body.lower())
            fk = next((w for w in low if w in A3.C.FEEDBACK and w != 'unknown'), 'unknown')
            tgt = None
            for lab in labs:
                u, _, _ = A3.bind(lab, None, by_label, obs.query)
                if u not in (None, 'NOW') and not u.is_current_user:
                    tgt = u.unit_id; break
            fbs.append(dict(kind=fk, target=tgt))
    return dict(claims=claims, feedback=fbs, nf=nf)


def _input_audit(D, PO, items, outs):
    """5.2 (CPU, the actual D1 Policy inputs): what the Policy cannot see. Policy input = situation note + recent block
    (obs.recent) + state notes (<= 12 rows, constraints first, value clipped at 160 / attribute at 60) + query +
    candidates. GOAL / NEED / AFFECT / READINESS / UNKNOWN never reach it; a record unit reaches it only through a
    note that cites it."""
    order = ('constraint', 'active', 'local_exception', 'unresolved', 'withdrawn', 'revoked', 'historical', 'superseded')
    res = {}
    for arm, task in (('gold_state', 'X2G.policy'), ('predicted_state', 'X2P.policy')):
        c = Counter()
        for it in items.by_task.get(task, []):
            k = it['meta']['k']
            if arm == 'gold_state':
                g = items.gold[it['ref']]
                claims, fast = g['claims'], g['fast']
                for f, n in g['dropped'].items():
                    c['gold_field_not_reaching_policy|' + f] += n
            else:
                up = outs.get(D.lid(it['upstream']))
                if up is None:
                    continue
                claims, fast, env = D.predicted_state(up.get('text'), k, up)
                if env.state['parser_status'] == 'fallback_raw':
                    c['upstream_fallback_raw'] += 1
            c['cases'] += 1
            rows = list(fast.get('constraints') or []) + [x for x in claims
                                                          if (('constraint' if PO.hard_constraint(x) else x['validity']) in order)]
            c['note_rows'] += len(rows)
            c['notes_cut_by_cap_12'] += max(0, len(rows) - 12)
            c['cases_over_cap'] += len(rows) > 12
            c['values_clipped_160'] += sum(len(D.RT._ws(x['value'])) > 160 for x in claims)
            c['attributes_clipped_60'] += sum(len(D.RT._ws(x['attribute'])) > 60 for x in claims)
            c['goal_not_shown'] += fast.get('goal') not in (None, '', 'unknown')
            c['gaps_not_shown'] += len(fast.get('gaps') or [])
            c['needs_not_shown'] += len(fast.get('need') or [])
            c['affect_not_shown'] += fast.get('affect') not in (None, '', 'unknown')
            obs = k['obs']
            recent = {u.unit_id for u in obs.recent}
            shown_claims = [x for x in claims if (('constraint' if PO.hard_constraint(x) else x['validity']) in order)]
            cited = {s for x in shown_claims[:max(0, 12 - len(fast.get('constraints') or []))] for s in x['source_ids']}
            units = [u.unit_id for u in list(obs.units) + list(obs.recent)]
            c['evidence_units'] += len(units)
            c['units_in_recent_block'] += len(recent)
            c['units_reachable_only_via_note'] += len(cited - recent)
            c['units_unreachable'] += len(set(units) - recent - cited)
        res[arm] = dict(c)
    res['note'] = ('counts over the actual D1 Policy inputs; unreachable = an evidence unit neither shown in the recent '
                   'block nor cited by a shown note (the Policy cannot read it). Not a performance number.')
    return res


def S_kind(c):
    return (c.get('attribute') or '').split(':')[0].strip()


Y_MAP = dict(yes='acceptable', no='unacceptable', conditional='unknown')


def _cond(plan):
    st = [n['status'] for n in plan.get('needs', []) if n['relation'] in ('needs', 'limits')]
    if not st:
        return None
    if 'violated' in st:
        return 'not_met'
    return 'met' if all(s == 'satisfied' for s in st) else 'unknown'


def _a2r_back(RT):
    inv = defaultdict(set)
    for a, r in RT.RELATION_A2R.items():
        inv[r].add(a)
    return {r: next(iter(a)) for r, a in inv.items() if len(a) == 1}


def _dev(D, A3, PO, RT, items, outs, priv):
    A2R_BACK = _a2r_back(RT)
    h = defaultdict(list)
    facts = Counter()
    sha = lambda t: hashlib.sha256((t or '').encode()).hexdigest()
    for it in items.by_task.get('X1.assess', []) + items.by_task.get('X2P.assess', []):
        o = outs.get(D.lid(it['id']))
        if o is None:
            continue
        env = A3.parse(o.get('text'), it['meta']['k']['obs'], finish_reason=o['finish_reason'])
        h['assessment'].append(dict(task=it['task'], case_id=it['ref'], raw_output_sha256=sha(o.get('text')),
                                    raw_output=o.get('text'), finish_reason=o['finish_reason'],
                                    parsed_state=dict(parser_status=env.state['parser_status'], fast=env.state['fast'],
                                                      claims=env.state['claims']),
                                    feedback=env.receipt.get('feedback'), dropped=env.receipt.get('dropped')))
    for it in items.by_task.get('X1.relate', []):
        o = outs.get(D.lid(it['id']))
        if o is None:
            continue
        m = it['meta']
        js, rec = A3.parse_relate(o.get('text'), m['pairs'], m['labels'])
        case = next(c for c in items.src.x1 if c['case_id'] == it['ref'])
        by = {j['new']: j for j in js}
        rels = []
        offered = {p[0] for p in m['pairs']}
        for j, r in enumerate(case.get('relations') or []):
            x = by.get(j)
            rels.append(dict(new_proposition=r['new_proposition'], old_proposition=r['old_proposition'],
                             label=x['relation'] if x else 'missing' if j in offered else 'not_offered_over_cap', a_label_if_unique=A2R_BACK.get((x or {}).get('relation')),
                             scope=None, evidence_refs=[]))
        h['x1_relations'].append(dict(case_id=it['ref'], relations=rels, parser=rec, raw_output_sha256=sha(o.get('text'))))
    arms = {}
    for task, arm in (('X2G.policy', 'gold_state'), ('X2P.policy', 'predicted_state')):
        for it in items.by_task.get(task, []):
            o = outs.get(D.lid(it['id']))
            if o is None:
                continue
            m = it['meta']
            notes = m['notes'] if task == 'X2G.policy' else D.items_dyn(items, it, outs)['notes']
            plans, choice, rec = PO.parse(o.get('text'), notes[1], m['cands'])
            dec = PO.gate(plans, choice, notes[2], scorer=None, scorer_mode='record')
            ps = [dict(aid=aid, label=Y_MAP.get(plans.get(f'P{i}', {}).get('fits'), 'missing'),
                       condition_satisfaction=_cond(plans.get(f'P{i}', {})))
                  for i, aid in enumerate(m['aids'], 1)]
            arms[(arm, it['ref'])] = ps
            fin = dec.get('plan_id')
            facts[f'x2_{arm}_final_mode_' + dec['mode']] += 1
            facts[f'x2_{arm}_final_unjudged_plan'] += bool(fin) and plans[fin].get('fits') is None
            facts[f'x2_{arm}_plans_judged'] += sum(p.get('fits') is not None for p in plans.values())
            facts[f'x2_{arm}_plans'] += len(m['aids'])
            facts[f'x2_{arm}_rewrote_given_plan_lines'] += sum(i == 'plan_rewrites_given_candidate' for i in rec['issues'])
            h['x2_plans'].append(dict(arm=arm, case_id=it['ref'], plans=ps, choice=choice, gate_mode=dec['mode'],
                                      gate_refused=dec.get('refused'), parser=rec, raw_output_sha256=sha(o.get('text'))))
    for (arm, cid), ps in arms.items():
        if arm != 'gold_state' or ('predicted_state', cid) not in arms:
            continue
        for a, b in zip(ps, arms[('predicted_state', cid)]):
            facts['x2_paired_plans'] += 1
            facts['x2_same_label'] += a['label'] == b['label']
            facts['x2_gold_missing'] += a['label'] == 'missing'; facts['x2_pred_missing'] += b['label'] == 'missing'
    for it in items.by_task.get('D6.reply', []):
        o = outs.get(D.lid(it['id']))
        if o is None:
            continue
        up = outs[D.lid(it['upstream'])]
        dec = items.build_dynamic(it, up)[1]['decision']
        plan = (dec.get('plan') or {}).get('content')
        txt = o.get('text') or ''
        present = None if not plan else plan.lower()[:40] in txt.lower()
        facts['d6_replies'] += 1
        facts['d6_with_plan'] += bool(plan)
        facts['d6_plan_prefix_in_text'] += bool(present)
        facts['d6_length_stop'] += o['finish_reason'] == 'length'
        h['d6_replies'].append(dict(case_id=it['ref'], decision_mode=dec['mode'], chosen_plan=plan,
                                    reply=txt, reply_sha256=sha(txt), finish_reason=o['finish_reason']))
    facts['note'] = ('x2_same_label = gold vs predicted state arm agree on the same aid (no gold needed); '
                     'd6_plan_prefix_in_text is a surface presence check, never execution quality')
    return dict(facts), h


if __name__ == '__main__':
    sys.exit(main())
