#!/usr/bin/env python
"""Slow-state replay package over an A runtime package (B2/B6, prepared 12-10; CPU, never runs a model).

  plan    write-time annotation stage: for every owner, stored records of its checkpoints in cutoff order, annotated
          INCREMENTALLY (a later checkpoint only adds windows for records the earlier one did not have) -- the same
          slowstate.SlowState.consolidate the live agent runs offline. Output: an ordinary request stage
          (requests.private.jsonl + MANIFEST.json, authorized=false, kind 'annotate') for run.py.
  ingest  run.py outputs of that stage -> per-owner slow-state files (slowstate.cache_path), replayed through the same
          consolidate with a lookup annotator (messages hash must match); offline cost from the run's receipts.
  arms    B-side arms for prepare_run.py --b-arms: per task L1M without notes (slow none) and L1M with the model's
          write-time notes (slow model); both keep ONE final generation. Never A's evaluation arms.
Teacher notes (diagnostic ceiling) need teacher annotations of these histories, which do not exist: not prepared."""
import argparse
from collections import Counter, defaultdict
import json
import sys
import time
from pathlib import Path

import _common as X
from _common import AG, C
import prepare_run as PR
from metacom_pm.need_aware.adaptive_v1 import apkg as AP
from metacom_pm.need_aware.adaptive_v1 import run as RUN
from metacom_pm.need_aware.adaptive_v1 import slowstate as SL
from metacom_pm.need_aware.data.contracts import digest

ARM = 'slow_annotate'


def contexts(a):
    ident = AP.source_identity(a.a_identity)
    rt = AP.runtime(a.a_runtime, ident)
    cfg = AG.NACConfig()
    count, _ = X.counter('whitespace')          # store building only; token budgets of the final stage are not used here
    ctxs = X.contexts(list(rt['tasks'].values()), rt['root'], rt.get('library'), count, cfg, retrieval='bm25',
                      identity=rt['identity'])
    return rt, ctxs


class Recorder:
    """Planning annotator: records each request; its empty output leaves the windows' records annotated-empty, which
    is all the plan depends on (windows are fixed by which records are missing, never by the outputs)."""

    def __init__(self):
        self.calls = []

    def __call__(self, messages, *, kind, max_new_tokens):
        self.calls.append(dict(kind=kind, messages=messages, max_new_tokens=max_new_tokens))
        return dict(text='', finish_reason='eos', input_tokens=None, output_tokens=None, generation_ns=None)


class Lookup:
    def __init__(self, outs, ids):
        self.outs, self.ids, self.i = outs, ids, 0

    def __call__(self, messages, *, kind, max_new_tokens):
        cid = self.ids[self.i]
        self.i += 1
        o = self.outs.get(cid)
        if o is None:
            raise C.ContractError('no sealed output for ' + cid)
        if o.get('messages_sha256') and o['messages_sha256'] != digest(messages):
            raise C.ContractError('annotation request differs from the planned one: ' + cid)
        return dict(o, host_wall_ns=None)


def walk(ctxs, make_annotator):
    """Owners in id order, their checkpoints in cutoff order -> yields (owner, task_id, SlowState, rows of this task)."""
    by_owner = defaultdict(list)
    for tid, c in ctxs.items():
        by_owner[c.owner_id].append(c)
    for owner in sorted(by_owner):
        cs = sorted(by_owner[owner], key=lambda c: (len(c.store.units), c.task_id))
        ann = make_annotator(owner)
        sl = SL.SlowState(owner, 'model', annotator=ann, annotator_id=getattr(ann, 'g_id', None) or 'planned')
        for c in cs:
            rows = sl.consolidate(list(c.store.units))
            yield owner, c.task_id, sl, rows


def call_ids(owner, n):
    return [f'{ARM}|{owner}|w{k}' for k in range(n)]


def cmd_plan(a):
    t0 = time.monotonic()
    out = Path(a.out)
    if out.exists():
        raise SystemExit('stage directory exists; stages are immutable')
    rt, ctxs = contexts(a)
    mock = a.generator == 'MOCK'
    from metacom_pm.need_aware.runtime import models as M
    count, native = X.counter('whitespace' if mock else 'native')
    if mock:
        binding, spec = X.mock_binding(), None
        chat_ids = lambda msgs: [len(m['content'].split()) for m in msgs]
    else:
        binding, spec = X.real_binding(a.generator, a.adapter_identity)
        chat_ids = native.chat_ids if spec.label == 'Qwen35' else M.NativeTokenizer(spec).chat_ids
    recs, rows, per_task, task_of = {}, [], {}, defaultdict(list)
    for owner, tid, sl, crows in walk(ctxs, lambda o: recs.setdefault(o, Recorder())):
        per_task[tid] = dict(owner=owner, windows=len(crows), units=sum(r['units'] for r in crows),
                             stored=len(ctxs[tid].store.units))
        task_of[owner] += [tid] * len(crows)        # a window belongs to the checkpoint that first stored its records
    for owner, rec in sorted(recs.items()):
        for cid, call, tid in zip(call_ids(owner, len(rec.calls)), rec.calls, task_of[owner]):
            rows.append(RUN.request_row(cid, dict(task_id=tid, arm=ARM, _owner=owner),
                                        dict(kind='annotate', messages=call['messages'],
                                             max_new_tokens=call['max_new_tokens']),
                                        binding=binding, chat_ids=chat_ids, decode_for=X.decode_for(binding),
                                        capacity=M.capacity))
    out.mkdir(parents=True)
    cfg = AG.NACConfig()
    stage = dict(run_version=RUN.RUN_VERSION, slow_version=SL.SLOW_VERSION, kind='slow_write_time_annotation',
                 provenance=dict(a_runtime=str(a.a_runtime), a_runtime_manifest_sha256=rt['manifest_sha256'],
                                 a_identity=str(a.a_identity), a_identity_manifest_sha256=rt['identity_manifest_sha256'],
                                 tasks=len(ctxs), owners=len(recs)),
                 generator=binding['label'], g_id=binding['g_id'], window=SL.WINDOW,
                 annotate_max_new_tokens=SL.ANNOTATE_MAX_NEW_TOKENS, per_task=per_task,
                 windows=dict(total=len(rows), per_owner=dict(Counter(len(r.calls) for r in recs.values()))),
                 pending=len(rows), code_head=X.git('rev-parse', 'HEAD'), result_kind='mock' if mock else 'model',
                 note='offline: never inside a turn; the binding must be the Generator chosen after B5 (a trained G '
                      'with write-time rows), re-planned with --adapter-identity')
    PR.write_request_stage(out, rows, stage, binding=binding, spec=spec, cfg=cfg, gpu_seconds=a.gpu_seconds, mock=mock,
                           adapter_identity=a.adapter_identity,
                           extra_kinds=(('annotate', SL.ANNOTATE_MAX_NEW_TOKENS),),
                           scope='NAC v1 slow-state write-time annotation (offline, stored records only)')
    stage['cpu_seconds'] = round(time.monotonic() - t0, 2)
    X.jdump(out / 'STAGE.json', stage)
    print(json.dumps({k: stage.get(k) for k in ('pending', 'windows', 'budget', 'native_input_tokens', 'manifest_sha256')},
                     indent=1))
    return 0


def cmd_ingest(a):
    out = Path(a.out)
    if out.exists():
        raise SystemExit('slow-state directory exists')
    rt, ctxs = contexts(a)
    outs = PR.load_prev([a.outputs])
    planned = {r['logical_id']: r for r in C.read_jsonl(Path(a.stage) / 'requests.private.jsonl')}
    n_owner = Counter(cid.split('|')[1] for cid in planned)
    final = {}
    for owner, tid, sl, crows in walk(ctxs, lambda o: Lookup(outs, call_ids(o, n_owner[o]))):
        final[owner] = sl
    out.mkdir(parents=True)
    summary = {}
    for owner, sl in sorted(final.items()):
        if sl.annotator.i != n_owner[owner]:
            raise C.ContractError('ingest used a different number of windows than planned: ' + owner)
        sl.path = SL.cache_path(out, owner, 'model')
        g = {o.get('g_id') for o in outs.values()}
        sl.cache.annotator_id = g.pop() if len(g) == 1 else 'mixed'
        sl.save()
        summary[owner] = dict(sha=sl.sha(), claims=sum(len(e['claims']) for e in sl.cache.by_unit.values()),
                              units=len(sl.cache.by_unit), offline=sl.offline_cost(),
                              parser=dict(Counter(r['parser_status'] for r in sl.offline)))
    X.jdump(out / 'SLOW_SUMMARY.json', dict(stage=str(a.stage), outputs=str(a.outputs), outputs_sha256=C.file_sha(a.outputs),
                                            owners=summary, result_kinds=sorted({str(o.get('result_kind')) for o in outs.values()})))
    tot = Counter()
    for v in summary.values():
        tot.update(dict(claims=v['claims'], units=v['units'], calls=v['offline']['calls']))
    print(json.dumps(dict(owners=len(summary), **tot), indent=1))
    return 0


def cmd_arms(a):
    rt = AP.runtime(a.a_runtime, AP.source_identity(a.a_identity))
    rows = []
    for tid in sorted(rt['tasks']):
        rows.append(dict(task_id=tid, arm='L1M_raw', level='L1M', generator='G', slow='none'))
        rows.append(dict(task_id=tid, arm='L1M_notes', level='L1M', generator='G', slow='model'))
    C.write_jsonl(a.out, rows)
    print(json.dumps(dict(arms=len(rows), tasks=len(rt['tasks']), sha256=C.file_sha(a.out))))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in ('plan', 'ingest', 'arms'):
        s = sub.add_parser(name)
        s.add_argument('--a-runtime', required=True)
        s.add_argument('--a-identity', required=True)
        s.add_argument('--out', required=True)
        if name == 'plan':
            s.add_argument('--generator', default='Qwen35')
            s.add_argument('--adapter-identity')
            s.add_argument('--gpu-seconds', type=float, default=1800.)
        if name == 'ingest':
            s.add_argument('--stage', required=True)
            s.add_argument('--outputs', required=True)
    a = ap.parse_args(argv)
    return dict(plan=cmd_plan, ingest=cmd_ingest, arms=cmd_arms)[a.cmd](a)


if __name__ == '__main__':
    sys.exit(main())
