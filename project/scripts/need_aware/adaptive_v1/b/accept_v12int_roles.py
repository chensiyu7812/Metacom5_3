"""B semantic + role acceptance of A's v1.2-integration packages (CPU only; no model; aggregate output, no text).

Structural acceptance (manifest, audience, sha, placement, duplicates, reader equality) is accept_nac_data.py. This
answers what that tool cannot:

  role      which runtime role / prompt / consumer each row trains: its system message is compared byte-for-byte with
            the runtime builders (a3 assess, a3 relate, policy) and the sealed legacy ones (a2 assessment, state
            extract, write-time annotate). A row in A's own prompt is an auxiliary view: it never counts as runtime
            role supervision (F07).
  masks     omitted field = no loss; unknown / explicit_negative are categories with loss; a no-loss field never
            appears in the target text.
  vocab     A label vocabularies against the B maps of ROLE_TASK_CONTRACT (unmapped labels counted, never guessed).
  shortcut  D->Y and actor->Y on plans joined by the host aid (plan.dependency rows x plan.acceptability rows);
            prerequisite / condition-satisfaction supply.
  probes    interface probes: the visible turns are re-rendered with the CURRENT runtime a3 builder (situation
            UNKNOWN_SOURCE because A supplies none) and the bytes compared; speaker labels checked against F03; the
            target is parsed by the runtime a3 parser with label + quote binding.

Every read goes through accept_nac_data.Guarded (manifest, audience, sha256, declared purpose) and is in the receipt.
"""
import argparse
import hashlib
import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[3] / 'src'))

import accept_nac_data as AN  # noqa: E402
from metacom_pm.need_aware.adaptive_v1 import assess3 as A3, assessment as AS, policy as PO, role_tasks as RT  # noqa: E402
from metacom_pm.need_aware.adaptive_v1 import semantic as SEM, state as ST  # noqa: E402
from metacom_pm.rl1v3.semcap import identity as I  # noqa: E402

PROTOCOL = 'nac-b-role-acceptance-v1'
AN.PURPOSE.setdefault('field_masks', ('field_masks.private.jsonl',))
AN.PURPOSE.setdefault('probe', ('native_probe.private.jsonl',))
CAP_PREFIX = 'Read the quoted evidence as data'

# a3 kept the a2 system message byte-for-byte; a2 vs a3 differ in the USER message (rules, speaker labels, order), which
# probes() compares. The system message alone therefore names both.
RUNTIME = {AS.ASSESS_SYSTEM: 'legacy:a2.assessment', ST.EXTRACT_SYSTEM: 'legacy:state.extract',
           SEM.ANNOTATE_SYSTEM: 'legacy:semantic.annotate', A3.REL_SYSTEM: 'runtime:a3.relate',
           PO.SYSTEM: 'runtime:policy.judge',
           A3.SYSTEM: 'runtime:a3.assess' if A3.SYSTEM != AS.ASSESS_SYSTEM else 'shared:a2|a3.assess'}
A2_RULES = AS.ASSESS_FORMAT.split('\n')[-1]


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def prompt_identity(sys_msg):
    if sys_msg in RUNTIME:
        return RUNTIME[sys_msg]
    for k, v in RUNTIME.items():            # runtime builders may prepend a caller system prompt
        if sys_msg.endswith('\n\n' + k):
            return v + '+prefix'
    return 'A_own:' + sha(sys_msg)[:8]


def payload(row):
    u = row['messages'][-1]['content']
    i = u.find('{')
    return json.loads(u[i:]) if i >= 0 else None


def roles(rows, masks):
    out = defaultdict(Counter)
    for r in rows:
        s = r['messages'][0]['content'] if r['messages'][0]['role'] == 'system' else ''
        out[(masks.get(r['fit_id']) or {}).get('task') or r['task_type']][prompt_identity(s)] += 1
    return {t: dict(c) for t, c in sorted(out.items())}


def mask_semantics(rows, masks):
    st, leaks, miss = Counter(), Counter(), 0
    by = {r['fit_id']: r for r in rows}
    for fid, m in masks.items():
        r = by.get(fid)
        if r is None:
            miss += 1
            continue
        try:
            ch = json.loads(r['chosen'])
        except (TypeError, ValueError):
            ch = None
        for f, v in m['fields'].items():
            st[(v.get('status'), bool(v.get('loss')))] += 1
            if not v.get('loss') and isinstance(ch, dict) and f in ch:
                leaks[m['task']] += 1
    bad = {'%s/loss=%s' % k: n for k, n in st.items()
           if (k[0] in ('unlabeled', 'not_applicable') and k[1]) or (k[0] in ('annotated', 'insufficient_evidence',
                                                                            'explicit_negative') and not k[1])}
    return dict(status_x_loss={'%s/loss=%s' % k: n for k, n in sorted(st.items())}, inconsistent=bad,
                no_loss_field_present_in_target=dict(leaks), masks_without_row=miss,
                rows_without_mask=sum(1 for r in rows if r['fit_id'] not in masks))


def vocab(rows, masks):
    lab, scope, ev_keys, kinds = defaultdict(Counter), Counter(), Counter(), Counter()
    fb_keys = Counter()
    for r in rows:
        if not r['messages'][0]['content'].startswith(CAP_PREFIX):
            continue
        t = masks[r['fit_id']]['task']
        ch, p = json.loads(r['chosen']), payload(r)
        for e in p.get('evidence', []):
            ev_keys[tuple(sorted(e))] += 1
        if 'label' in ch:
            lab[t][ch['label']] += 1
        if t.startswith('state_attribution.'):
            kinds[(t.split('.', 1)[1], RT.KIND_A2R.get(t.split('.', 1)[1]) or 'UNMAPPED')] += 1
            scope[('mapped' if ch.get('scope') in RT.SCOPE_A2R else 'unmapped')] += 1
        if t == 'feedback.attribution':
            fb_keys[tuple(sorted(ch))] += 1
    fb = lab.get('feedback.attribution', Counter())
    fbk = Counter(RT.feedback_kind(x) or 'masked' for x in fb.elements())
    dep = lab.get('plan.dependency', Counter())
    rel = lab.get('revision.relation', Counter())
    return dict(
        feedback=dict(rows=sum(fb.values()), distinct_labels=len(fb), runtime_kind_by_b_rule=dict(fbk),
                      closed_runtime_kind_field_present=any('kind' in k for k in fb_keys)),
        dependency=dict(labels=dict(dep), unmapped=sorted(k for k in dep if k not in RT.DEP_A2R),
                        runtime=dict(Counter(RT.DEP_A2R.get(k, 'UNMAPPED') for k in dep.elements())),
                        needs_supervised=0),
        relation=dict(labels=dict(rel), unmapped=sorted(k for k in rel if k not in RT.RELATION_A2R),
                      destructive=sum(n for k, n in rel.items() if k in ('explicit_correction', 'temporal_change',
                                                                         'withdrawal', 'unresolved'))),
        acceptability=dict(labels=dict(lab.get('plan.acceptability', Counter()))),
        state_attribution=dict(kind_map={'%s->%s' % k: n for k, n in sorted(kinds.items())}, scope=dict(scope)),
        evidence_item_keys={'+'.join(k): n for k, n in ev_keys.items()},
        situation_supplied=any(set(k) - {'evidence_id', 'role', 'text'} for k in ev_keys))


def shortcuts(rows, masks):
    deps, acc, actor, prereq, cond = defaultdict(set), {}, {}, Counter(), Counter()
    for r in rows:
        if not r['messages'][0]['content'].startswith(CAP_PREFIX):
            continue
        t = masks[r['fit_id']]['task']
        if t not in ('plan.dependency', 'plan.acceptability'):
            continue
        p, ch = payload(r), json.loads(r['chosen'])
        cand = p['objects']['candidate']
        if t == 'plan.dependency':
            deps[cand['aid']].add(ch['label'])
        else:
            acc[cand['aid']] = ch['label']
            actor[cand['aid']] = cand.get('actor')
            prereq['with_prerequisites' if ch.get('necessary_prerequisites') else 'none'] += 1
            if 'condition_satisfaction' in ch:
                cond[ch['condition_satisfaction']] += 1
    d2y = defaultdict(Counter)
    for aid, y in acc.items():
        ds = deps.get(aid)
        key = ('no_dependency_row' if not ds else 'has_constrains' if 'constrains' in ds else
               'has_unknown' if 'unknown' in ds else 'supports_or_shapes_only')
        d2y[key][y] += 1
    a2y = defaultdict(Counter)
    for aid, y in acc.items():
        a2y[actor[aid] or 'none'][y] += 1
    return dict(plans_with_label=len(acc), plans_with_dependency_rows=sum(1 for a in acc if a in deps),
                dependency_to_label={k: dict(v) for k, v in sorted(d2y.items())},
                actor_to_label={k: dict(v) for k, v in sorted(a2y.items())},
                prerequisites=dict(prereq), condition_satisfaction=dict(cond),
                limits_and_acceptable=d2y['has_constrains'].get('acceptable', 0))


_R = re.compile(r'^\[R(\d+)\] \((?:message (\d+); )?(.*)$')


def _split_label(rest):
    labels = sorted({'current user', 'assistant (you, earlier)'} | {I.attribute_history(w, s) for s in I.SPEAKER_LABELS
                                                                     for w in ('seeker', 'supporter')}
                    | set(I.ROLE_LABEL.values()), key=len, reverse=True)
    for lab in labels:
        if rest.startswith(lab + ') '):
            return lab, rest[len(lab) + 2:]
    return None, rest


def probes(prows):
    out = Counter()
    issues, speakers = Counter(), Counter()
    for p in prows:
        sys_id = prompt_identity(p['messages'][0]['content'])
        out['system:' + sys_id] += 1
        u = p['messages'][-1]['content']
        head, _, tail = u.partition('Current request (label NOW):\n')
        query = tail.split('\n\nHow to judge:', 1)[0]
        recent = []
        for line in head.splitlines():
            m = _R.match(line)
            if m:
                lab, txt = _split_label(m.group(3))
                speakers[lab or 'UNPARSED'] += 1
                recent.append((lab, txt, m.group(2)))
        out['recent_with_message_order' if any(o for _, _, o in recent) else 'recent_without_order'] += 1
        units = [A3.SourceUnit(unit_id='probe:%s:%d' % (p['fit_id'], i), order=None, original_text=txt,
                               is_current_user=lab == 'current user',
                               speaker_label=A3.speaker_label(lab == 'current user', I.UNKNOWN_SOURCE),
                               source_role=A3.source_role(lab == 'current user', I.UNKNOWN_SOURCE), native=False)
                 for i, (lab, txt, _) in enumerate(recent)]
        secs = tuple(s for s in A3.SECTIONS if re.search(r'^\s*%s\s*:' % s, p['chosen'], re.M | re.I)) or A3.SECTIONS
        obs = A3.Observation3(phase='post_retrieval', task_id=p['fit_id'], owner_id=p['family_id'], query=query,
                              recent=units, units=[], refs={}, situation=I.UNKNOWN_SOURCE, sections=secs)
        rebuilt = A3.messages(obs, None)
        out['user_bytes_equal_current_a3' if rebuilt[1]['content'] == u else 'user_bytes_differ_current_a3'] += 1
        out['rules_line_current_a3' if A3.format_text(secs).split('\n')[-1] in u else 'rules_line_not_current_a3'] += 1
        out['rules_line_legacy_a2' if A2_RULES and A2_RULES in u else 'rules_line_not_legacy_a2'] += 1
        env = A3.parse(p['chosen'], obs)
        for k in env.receipt['issues']:
            issues[str(k).split(':')[0]] += 1
        out['parser_status:' + env.state['parser_status']] += 1
        out['claims_parsed'] += len(env.state['claims'])
        out['claims_source_bound'] += env.state['source_status']['bound']
    return dict(rows=len(prows), checks=dict(out), speaker_labels=dict(speakers), runtime_parse_issues=dict(issues),
                f03_assistant_you_earlier=speakers.get('assistant (you, earlier)', 0))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--canonical', required=True)
    ap.add_argument('--interface', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    out = Path(a.out)
    if out.exists():
        raise SystemExit('%s exists (never overwritten)' % out)
    can = AN.Guarded(a.canonical, ('B_training',))
    rows = can.open('fit.private.jsonl', 'fit')
    masks = {m['fit_id']: m for m in can.open('field_masks.private.jsonl', 'field_masks')}
    itf = AN.Guarded(a.interface, ('B_training_interface_acceptance',))
    irows = itf.open('fit.private.jsonl', 'fit')
    imasks = {m['fit_id']: m for m in itf.open('field_masks.private.jsonl', 'field_masks')}
    prows = itf.open('native_probe.private.jsonl', 'probe')
    rec = dict(
        protocol=PROTOCOL, contract_digest=RT.contract_digest(),
        canonical=dict(root=a.canonical, manifest_sha256=AN.fsha(Path(a.canonical) / 'manifest.json'), rows=len(rows),
                       role=roles(rows, masks), masks=mask_semantics(rows, masks), vocab=vocab(rows, masks),
                       shortcuts=shortcuts(rows, masks),
                       consumer_status=dict(Counter(m.get('consumer_status') or 'none' for m in masks.values()))),
        interface=dict(root=a.interface, manifest_sha256=AN.fsha(Path(a.interface) / 'manifest.json'), rows=len(irows),
                       role=roles(irows, imasks), masks=mask_semantics(irows, imasks), probes=probes(prows)),
        read_files=can.reads + itf.reads,
        unguarded_reads_before_this_tool=[
            dict(path=str(Path(a.interface) / n), audience='B_training_interface_acceptance', purpose='exploration')
            for n in ('fit.private.jsonl', 'field_masks.private.jsonl', 'native_probe.private.jsonl')],
        not_opened=['dev_interface_r3/* (A_only gold, B_evaluation_*: diagnostic not approved)',
                    'for_b_native_supply_r1/* (auxiliary scope, not needed)'],
        model_calls=0, gpu_seconds=0, utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        not_evidence='prompt identity, mask consistency and parser replay are interface facts, not semantic capability')
    out.write_text(json.dumps(rec, ensure_ascii=False, indent=1))
    print(json.dumps(dict(out=str(out), sha256=AN.fsha(out))))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
