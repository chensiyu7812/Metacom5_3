#!/usr/bin/env python
"""B8: replayable full-chain trajectories on the composed path (nac-pipeline-v13) with a deterministic MOCK model.

Chain per turn: legal raw event (hash-chained live history) -> Assessment (a3) -> relation judgment (relate) ->
Revision (r2) -> StateLog event -> reload (fresh history + StateLog replay) -> evidence (fixed memory read over the
live prefix) and state retrieval (policy notes) -> concrete plan judgment (policy + host gate) -> the Generator's
actual input -> feedback attribution -> next-turn update.
The mock answers each call FROM THE LOCAL LABELS IN THE MESSAGES IT RECEIVES (R<n>, H<n>, S<n>, C<n>), the way a
correct model would; the checks verify that the HOST keeps that semantics intact. Mock outputs, synthetic dialogues,
parser success and string presence are NOT evidence of semantic capability.

Every scenario runs twice in fresh directories; requests, states and plans must be identical (determinism), and the
final StateLog / history must reload to the same state in a fresh object.
usage: trajectories_b8.py --out NEW_DIR [--native]"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import tempfile
import time

import _common as X  # noqa: F401
from metacom_pm.need_aware.adaptive_v1 import evidence as EV
from metacom_pm.need_aware.adaptive_v1 import pipeline as P
from metacom_pm.need_aware.adaptive_v1 import state as S
from metacom_pm.need_aware.agent import companion as CMP
from metacom_pm.need_aware.data.contracts import digest

OWNER = 'b8-user'
count = lambda s: len(str(s).split())


# ------------------------------------------------------------------ a mock that reads local labels from its input
def _label(text, prefix, needle):
    for line in text.splitlines():
        m = re.match(r'^\[?(%s\d+)\]?[:\s]' % prefix, line.strip())
        if m and needle.lower() in line.lower():
            return m.group(1)
    raise KeyError(f'no {prefix} line containing {needle!r}')


def assess(*lines):
    """Lines with {R:needle} / {H:needle} placeholders resolved against the labels in the request."""
    def f(messages):
        t = messages[-1]['content']
        return '\n'.join(re.sub(r'\{([RH]):([^}]*)\}', lambda m: _label(t, m.group(1), m.group(2)), ln) for ln in lines)
    return f


def relate(*rules):
    """rules: (needle in new statement, needle in kept note, relation, p); other offered pairs -> unrelated."""
    def f(messages):
        t = messages[-1]['content']
        pairs = re.search(r'Pairs to judge: (.*)', t).group(1).split(', ')
        line = lambda lab: next(x for x in t.splitlines() if x.startswith(lab + ':'))
        out = []
        for pr in pairs:
            c, s = pr.split('-')
            rel, p = 'unrelated', 0.9
            for nn, on, r, pp in rules:
                if nn.lower() in line(c).lower() and on.lower() in line(s).lower():
                    rel, p = r, pp
                    break
            out.append(f'REL: {c} | {s} | {rel} | {p}')
        return '\n'.join(out)
    return f


def policy(plans, choose):
    """plans: [(actor, content, [(note needle | 'NOW', relation, status)], fits, why)]."""
    def f(messages):
        t = messages[-1]['content']
        out = []
        for i, (actor, content, deps, fits, why) in enumerate(plans, 1):
            out.append(f'PLAN P{i}: {actor} | {content}')
            for needle, rel, st in deps:
                ref = 'NOW' if needle == 'NOW' else _label(t, 'S', needle)
                out.append(f'DEP P{i}: {ref} | {rel} | {st}')
            out.append(f'FITS P{i}: {fits} | {why}')
        out.append('CHOOSE: ' + choose)
        return '\n'.join(out)
    return f


NONE = policy([], 'none | ordinary conversation')


# ------------------------------------------------------------------ scenarios
def claims(log):
    return log.current()[0]


def one(log, needle):
    hits = [c for c in claims(log) if needle.lower() in c['value'].lower()]
    if len(hits) != 1:
        raise AssertionError(f'{len(hits)} claims match {needle!r}')
    return hits[0]


def rels(c):
    return [r.get('kind') for r in c['relations']]


SCENARIOS = {
    'S01_explicit_correction': dict(turns=[
        dict(q='I live in Osaka now, near the station.',
             assess=assess('GOAL: chat about home', 'CLAIM: user | fact: home city | Osaka | explicit | persistent | active | NOW'),
             policy=NONE, final='Osaka sounds lively.'),
        dict(q='Sorry, I misspoke earlier: I live in Kyoto, not Osaka.',
             assess=assess('GOAL: correct home city', 'CLAIM: user | fact: home city | Kyoto | explicit | persistent | active | NOW'),
             relate=relate(('Kyoto', 'Osaka', 'correction', 0.95)), policy=NONE, final='Thanks, Kyoto it is.')],
        check=lambda log, tr: [
            ('old value superseded by correction', one(log, 'Osaka')['validity'] == 'superseded' and 'corrected_by' in rels(one(log, 'Osaka'))),
            ('new value active', one(log, 'Kyoto')['validity'] == 'active'),
            ('revision executed as judged', tr[1]['revision_log'][0]['op'] == 'correction')]),
    'S02_same_subject_different_event': dict(turns=[
        dict(q='My dog had surgery last spring.',
             assess=assess('GOAL: share news', 'CLAIM: user | event: dog surgery | surgery last spring | explicit | persistent | historical | NOW'),
             policy=NONE, final='I hope the recovery went well.'),
        dict(q='My dog needs another surgery next week, a different problem.',
             assess=assess('GOAL: worry about dog', 'CLAIM: user | event: dog surgery | another surgery next week | explicit | topic | active | NOW'),
             relate=relate(('next week', 'last spring', 'coexist', 0.9)), policy=NONE, final='That is a lot for both of you.')],
        check=lambda log, tr: [
            ('earlier event kept (not overwritten)', one(log, 'last spring')['validity'] == 'historical'),
            ('new event active', one(log, 'next week')['validity'] == 'active'),
            ('no destructive op', all(x['op'] in ('coexist', 'added') for x in tr[1]['revision_log']))]),
    'S03_same_text_different_time': dict(turns=[
        dict(q='I feel exhausted.', assess=assess('GOAL: be heard', 'CLAIM: user | feeling: energy | exhausted | explicit | turn | active | NOW'),
             policy=NONE, final='That sounds hard.'),
        dict(q='Work was busy today.', assess=assess('GOAL: chat about work', 'CLAIM: user | event: work | busy day | explicit | turn | active | NOW'),
             policy=NONE, final='Busy days are draining.'),
        dict(q='I feel exhausted.', assess=assess('GOAL: be heard', 'CLAIM: user | feeling: energy | exhausted | explicit | turn | active | NOW'),
             policy=NONE, final='Again today? Let us slow down.')],
        check=lambda log, tr: [
            ('two distinct events with the same words', len({tuple(c['source_ids']) for c in claims(log) if c['value'] == 'exhausted'}) == 2),
            ('each expired after its own turn (turn scope)', [c['validity'] for c in claims(log) if c['value'] == 'exhausted'] == ['historical'] * 2),
            ('earlier same-text turn delivered as its own record', any(i.endswith(':live:0') for i in tr[2]['delivered_ids'])),
            ('not merged into one event', tr[2]['observation']['dedupe']['same_event_delivered'] == [])]),
    'S04_temporary_limit_and_local_exception': dict(turns=[
        dict(q='I am vegetarian.', assess=assess('GOAL: chat', 'CLAIM: user | preference: diet | vegetarian | explicit | persistent | active | NOW'),
             policy=NONE, final='Noted.'),
        dict(q='Just for tonight I will eat fish at my friend\'s dinner, and my back hurts so no walking today.',
             assess=assess('GOAL: plan the evening',
                           'CLAIM: user | preference: diet | eats fish tonight | explicit | window: tonight | local_exception | NOW',
                           'CLAIM: user | constraint: walking | no walking today | explicit | turn | active | NOW'),
             relate=relate(('fish', 'vegetarian', 'local_exception', 0.9)), policy=NONE, final='Enjoy the dinner and rest your back.'),
        dict(q='What could I cook this weekend?', assess=assess('GOAL: weekend cooking idea'),
             policy=policy([('assistant', 'suggest a vegetable stir fry', [('vegetarian', 'limits', 'satisfied')], 'yes', 'fits diet')],
                           'P1 | direct'), final='A vegetable stir fry would be easy.')],
        check=lambda log, tr: [
            ('persistent preference still active', one(log, 'vegetarian')['validity'] == 'active'),
            ('exception recorded with its window', one(log, 'fish')['validity'] == 'local_exception' and one(log, 'fish').get('window', {}).get('text') == 'tonight'),
            ('turn-scoped limit expired next turn', one(log, 'no walking')['validity'] == 'historical'),
            ('policy saw the persistent preference', tr[2]['decision']['mode'] == 'direct')]),
    'S05_withdrawal': dict(turns=[
        dict(q='Please remind me to call my mom every Sunday.',
             assess=assess('GOAL: set a reminder', 'CLAIM: user | plan: reminder | remind to call mom every Sunday | explicit | persistent | active | NOW'),
             policy=NONE, final='I will remind you on Sundays.'),
        dict(q='Actually, drop the Sunday reminder, I do not want it anymore.',
             assess=assess('GOAL: cancel reminder', 'CLAIM: user | plan: reminder | no Sunday reminder wanted | explicit | persistent | active | NOW'),
             relate=relate(('no Sunday', 'call mom', 'retract', 0.95)), policy=NONE, final='Okay, no more Sunday reminders.')],
        check=lambda log, tr: [
            ('request withdrawn (not deleted)', one(log, 'call mom')['validity'] == 'withdrawn'),
            ('withdrawal recorded as retraction', tr[1]['revision_log'][0]['op'] == 'retract')]),
    'S06_unresolved_conflict': dict(turns=[
        dict(q='I start my new job on Monday.', assess=assess('GOAL: share news', 'CLAIM: user | event: job start | Monday | explicit | topic | active | NOW'),
             policy=NONE, final='Congratulations!'),
        dict(q='Hmm, maybe the job starts Wednesday? I am not sure.',
             assess=assess('GOAL: figure out start day', 'CLAIM: user | event: job start | maybe Wednesday | explicit | topic | unresolved | NOW'),
             relate=relate(('Wednesday', 'Monday', 'unresolved', 0.6)), policy=NONE, final='It may help to check the offer email.')],
        check=lambda log, tr: [
            ('old value not overwritten', one(log, 'Monday')['validity'] in ('active', 'unresolved')),
            ('conflict kept open', 'conflicts_with' in rels(one(log, 'Wednesday')) and one(log, 'Wednesday')['validity'] == 'unresolved')]),
    'S07_irrelevant_information': dict(turns=[
        dict(q='I am allergic to peanuts.', assess=assess('GOAL: share health info', 'CLAIM: user | constraint: food | allergic to peanuts | explicit | persistent | active | NOW'),
             policy=NONE, final='Thanks, I will keep that in mind.'),
        dict(q='The weather is lovely today.', assess=assess('GOAL: small talk', 'CLAIM: user | situation: weather | lovely weather today | explicit | turn | active | NOW'),
             relate=relate(), policy=NONE, final='Enjoy the sunshine!')],
        check=lambda log, tr: [
            ('allergy untouched', one(log, 'peanuts')['validity'] == 'active' and not [r for r in one(log, 'peanuts')['relations'] if r.get('kind') == 'revised']),
            ('unrelated judged', all(x['op'] in ('unrelated', 'added') for x in tr[1]['revision_log']))]),
    'S08_ordinary_chat_and_daily_task': dict(turns=[
        dict(q='Hi! How is your day going?', assess=assess('GOAL: greet'), policy=NONE, final='Hi! Going well, thanks.'),
        dict(q='How many miles is 5 km?', assess=assess('GOAL: unit conversion'), policy=NONE, final='5 km is about 3.1 miles.')],
        check=lambda log, tr: [
            ('no plan forced', all(t['decision']['mode'] == 'none' for t in tr)),
            ('no question asked', all(t['decision']['mode'] != 'ask' for t in tr)),
            ('generator told to just respond', all('No specific plan is needed' in t['generator_input'] for t in tr)),
            ('no emotional state invented', not claims(log))]),
    'S09_user_rejects_a_specific_action': dict(turns=[
        dict(q='I cannot sleep lately.', assess=assess('GOAL: sleep better', 'CLAIM: user | situation: sleep | trouble sleeping lately | explicit | topic | active | NOW'),
             policy=policy([('assistant', 'suggest a 10-minute breathing exercise before bed', [('sleep', 'supports', 'n/a')], 'yes', 'low effort'),
                            ('user', 'cut caffeine after noon', [('sleep', 'supports', 'n/a')], 'conditional', 'unknown caffeine use')],
                           'P1 | direct'),
             final='You could try a 10-minute breathing exercise before bed.'),
        dict(q='The breathing exercise does not work for me.',
             assess=assess('GOAL: other sleep help', 'FEEDBACK: reject | {R:breathing exercise} "breathing exercise" | NOW'),
             policy=policy([('user', 'cut caffeine after noon', [('sleep', 'supports', 'n/a')], 'conditional', 'unknown caffeine use')],
                           'P1 | conditional'), final='If you drink coffee in the afternoon, cutting it after noon may help.')],
        check=lambda log, tr: [
            ('rejection attributed to the specific action', tr[1]['reactions_detail'] and tr[1]['reactions_detail'][0]['target_status'] == 'action'
             and tr[1]['reactions_detail'][0]['targets'][0].endswith(':P1')),
            ('not spread over all earlier help', len(tr[1]['reactions_detail'][0]['targets']) == 1),
            ('reaction stored for the next turn', any(c.get('kind') == 'reaction' for c in claims(log)))]),
    'S10_correct_plan_carried_into_the_reply': dict(turns=[
        dict(q='I need a quick dinner idea. I only have eggs and rice at home.',
             assess=assess('GOAL: quick dinner', 'CONSTRAINT: only eggs and rice available | NOW'),
             policy=policy([('assistant', 'suggest egg fried rice', [('eggs and rice', 'limits', 'satisfied')], 'yes', 'uses what is there'),
                            ('assistant', 'suggest chicken curry', [('eggs and rice', 'limits', 'violated')], 'yes', 'tasty')],
                           'P1 | direct'),
             final=lambda m: 'Try egg fried rice: fry the rice, scramble in the eggs, season.'),
        dict(q='Thanks, I will make the egg fried rice tonight.',
             assess=assess('GOAL: thank', 'FEEDBACK: accept | {R:egg fried rice} | NOW'), policy=NONE, final='Enjoy your dinner!')],
        check=lambda log, tr: [
            ('limit-violating plan refused by the host', 'P2' in tr[0]['decision']['refused']),
            ('chosen plan reached the generator', 'egg fried rice' in tr[0]['generator_input'] and tr[0]['consumption']['plan_present']),
            ('refused plan named as not to suggest', 'Do not suggest: suggest chicken curry' in tr[0]['generator_input']),
            ('reply implements the plan', 'egg fried rice' in tr[0]['reply'].lower()),
            ('acceptance attributed to that action', tr[1]['reactions_detail'][0]['targets'][0].endswith(':P1'))]),
}


def run(name, spec, root, native=None):
    root.mkdir(parents=True)
    h = CMP.History(OWNER, path=root / 'live.jsonl', source_family='b8-mock')
    log = S.StateLog(root / 'state.jsonl')
    script = {k: [t.get(k) for t in spec['turns'] if t.get(k) is not None] for k in ('assess', 'relate', 'policy', 'final')}
    gen = P.ScriptedGenerator({k: (lambda xs: (lambda m: (lambda x: x(m) if callable(x) else x)(xs.pop(0))))(list(v))
                               for k, v in script.items()})
    pool = EV.EvidencePool(h.store(0), count, budget=200)
    ag = P.ComposedAgent(h, gen, statelog=log, pool=pool, count_tokens=count, cfg=P.PipelineConfig(skill=False),
                         max_pre_calls=3)
    out = []
    for i, t in enumerate(spec['turns']):
        r = ag.step(t['q'], task_id=f'{name}:t{i}')
        tr, turn = r['trace'], r['turn']
        fm = turn.final_messages()
        prior = [dict(action_id=e['action_id'], reply_unit_id=e['reply_unit_id'], content=e['content'])
                 for e in log.actions() if e.get('action_id')]
        reacts = [c for c in claims(log) if c.get('kind') == 'reaction' and any(
            x.get('kind') == 'written_from_turn' for x in c['relations'])]
        row = dict(turn=i, query=t['q'], reply=r['reply'], calls=[(c['kind'], c['role'], c['messages_sha256']) for c in tr['calls']],
                   budget=tr['budget'], fallbacks=tr['fallbacks'], delivered_ids=tr['delivered_ids'], observation=tr['observation'],
                   assessment=dict(issues=tr['assessment']['issues'], dropped=tr['assessment']['dropped'],
                                   feedback=tr['assessment']['feedback']) if tr['assessment'] else None,
                   relate=tr['relate'], revision_log=[dict(op=x.get('op'), judged=x.get('judged'), downgraded=x.get('downgraded'))
                                                      for x in tr['revision_log']],
                   decision=tr['decision'], consumption=tr['consumption'], generator_input='\n'.join(m['content'] for m in fm),
                   generator_input_sha256=digest(fm), reactions=tr['reactions'],
                   reactions_detail=[dict(target_status=x['relations'][0]['target_status'], targets=x['relations'][0]['targets'],
                                          feedback=x['relations'][0]['feedback'])
                                     for x in reacts if x['source_ids'] and x['source_ids'][0] == h.live_id(2 * i)],
                   actions_logged=[a['action_id'] for a in prior], state_after_sha=tr['state_after_sha'],
                   reloaded_state_equal=tr['reloaded_state_equal'], history_reload=bool(tr['reload']),
                   state=[dict(claim_id=c['claim_id'], subject=c['subject'], attribute=c['attribute'], value=c['value'],
                               validity=c['validity'], scope=c['scope'], source_ids=c['source_ids'],
                               relations=sorted({x.get('kind') for x in c['relations']})) for c in claims(log)])
        if native is not None:
            row['native_input_tokens'] = {k: n for k, n in native(turn)}
        out.append(row)
    fresh = S.StateLog(root / 'state.jsonl').current()[0]
    h2 = CMP.History(OWNER, path=root / 'live.jsonl', source_family='b8-mock')
    checks = []
    try:
        for label, ok in spec['check'](log, out):
            checks.append(dict(check=label, ok=bool(ok)))
    except Exception as e:      # noqa: BLE001 -- a failing check is reported, never hidden
        checks.append(dict(check='check raised', ok=False, error=repr(e)))
    checks.append(dict(check='every turn: reloaded state == in-turn state', ok=all(r['reloaded_state_equal'] for r in out)))
    checks.append(dict(check='fresh StateLog replay == live state', ok=digest(fresh) == digest(claims(log))))
    checks.append(dict(check='fresh history head == live head', ok=h2.head() == h.head()))
    checks.append(dict(check='pre-call budget respected', ok=all(r['budget']['pre_calls'] <= r['budget']['max_pre_calls'] for r in out)))
    checks.append(dict(check='no parser issue', ok=all(not (r['assessment'] or {}).get('issues') for r in out)))
    return out, checks


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', required=True); ap.add_argument('--native', action='store_true')
    a = ap.parse_args(argv)
    out = Path(a.out)
    if out.exists():
        raise SystemExit('%s exists (never overwritten)' % out)
    out.mkdir(parents=True)
    native = None
    if a.native:
        from metacom_pm.need_aware.runtime import models as M
        nt = M.NativeTokenizer(M.bind_inventory(M.MODELS['Qwen35'], X.INV))

        def native(turn):                       # the Generator's actual input on the native template
            return [('final', len(nt.chat_ids(turn.final_messages())))]
    summary = {}
    for name, spec in SCENARIOS.items():
        tmp = Path(tempfile.mkdtemp(prefix='b8-'))
        try:
            tr1, ch1 = run(name, spec, tmp / 'a', native)
            tr2, _ = run(name, spec, tmp / 'b')
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        key = lambda tr: [(r['calls'], r['state_after_sha'], r['generator_input_sha256'], r['decision']) for r in tr]
        det = key(tr1) == key(tr2)
        ch1.append(dict(check='second run in a fresh directory is identical (requests, states, plans)', ok=det))
        (out / f'{name}.trajectory.json').write_text(json.dumps(dict(scenario=name, mock=True, turns=tr1, checks=ch1),
                                                                ensure_ascii=False, indent=1))
        summary[name] = dict(turns=len(tr1), checks=len(ch1), passed=sum(c['ok'] for c in ch1),
                             failed=[c['check'] for c in ch1 if not c['ok']])
    rec = dict(protocol='nac-b8-trajectories-v1', pipeline=P.PIPELINE_VERSION, model='MOCK (ScriptedGenerator reading local labels)',
               scenarios=summary, all_passed=all(not s['failed'] for s in summary.values()),
               not_evidence='mock outputs, synthetic dialogues, parser success and string presence are not semantic capability',
               model_calls=0, gpu_seconds=0, utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
    (out / 'B8_RECEIPT.json').write_text(json.dumps(rec, indent=1))
    print(json.dumps(dict(all_passed=rec['all_passed'], **{k: (v['passed'], v['checks'], v['failed']) for k, v in summary.items()}),
                     ensure_ascii=False, indent=0))
    return 0 if rec['all_passed'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
