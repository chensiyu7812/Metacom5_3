#!/usr/bin/env python
"""Materialise ONE stage of an experiment (CPU; never runs a model).

Inputs: either A's sealed packages (--a-requests + --a-runtime [--skill6]) -- the production path -- or a B-format
bundle (--bundle + --experiment; synthetic engineering fixtures). Stage k replays every arm's Turn with the sealed
outputs of earlier stages (--prev) and writes the pending calls as an ordinary naa-wp2 manifest (requests.private.jsonl
+ MANIFEST.json, authorized=false) for run.py. When no arm has a pending call it writes the FINAL export instead:
candidate_run rows (A's logical ids), traces, a blind packet for A, and the B-held map + commitment. Budget fields are
proposals for the researcher, never approvals."""
import argparse
from collections import Counter
from dataclasses import asdict
import json
import secrets
import statistics
import sys
import time
from pathlib import Path

import _common as X
from _common import AG, C
from metacom_pm.need_aware.adaptive_v1 import apkg as AP
from metacom_pm.need_aware.adaptive_v1 import run as RUN
from metacom_pm.need_aware.adaptive_v1 import slowstate as SL

# Measured on this server (HF worker, A6000, greedy, Qwen3.5-9B bf16): D1K 104 calls 1,406.9 s (13.5 s/call, ~8k inputs,
# max_new 1024); GUIDANCE H0-H2 143 calls 1,877.7 s (13.1 s/call); open-reply decode ~21 tok/s.
DECODE_TOK_S, PREFILL_TOK_S, EXPECTED_CALL_S = 21.0, 5000.0, 13.5


def load_prev(paths):
    out = {}
    for p in paths or []:
        for r in C.read_jsonl(p, key='call_id'):
            if r['call_id'] in out:
                raise C.ContractError('call id sealed twice: ' + r['call_id'])
            out[r['call_id']] = r
    return out


def inherited_config(prev, state_version=None, overrides=None):
    """Continuation (--prev) replays the FROZEN agent config of the run it continues, never today's defaults.

    Each sealed outputs file must sit next to its STAGE_RUN.json (run.py) whose manifest_dir holds the STAGE.json that
    materialised those calls. The full NACConfig is rebuilt from that STAGE.json (legacy stages without state_version
    are v1) and must reproduce its recorded agent_config_sha256. Refused: missing provenance, outputs changed after the
    run record, previous stages with different configs, an incomplete chain (a previous stage's own --prev missing), an
    explicit --state-version that conflicts with the frozen one. No prev -> a fresh run (explicit or default v2).
    Returns (cfg, record or None)."""
    from dataclasses import fields
    overrides = {k: v for k, v in (overrides or {}).items() if v is not None}
    if not prev:
        return AG.NACConfig(**({'state_version': state_version} if state_version else {}), **overrides), None
    known = {f.name for f in fields(AG.NACConfig)}
    stages, prev_set = [], {str(Path(p)) for p in prev}
    for p in prev:
        p = Path(p)
        sr = p.with_name('STAGE_RUN.json')
        if not sr.exists():
            raise SystemExit('continuation without provenance: no STAGE_RUN.json next to ' + str(p))
        run = json.loads(sr.read_text())
        if run.get('outputs_sha256') != C.file_sha(p):
            raise SystemExit('sealed outputs differ from their STAGE_RUN record: ' + str(p))
        sd = Path(run.get('manifest_dir') or '')
        if not (sd / 'STAGE.json').exists():
            raise SystemExit('continuation without provenance: STAGE.json of %s not found' % p)
        st = json.loads((sd / 'STAGE.json').read_text())
        if 'agent_config' not in st or 'agent_config_sha256' not in st:
            raise SystemExit('previous stage records no agent config: ' + str(sd))
        d = dict(st['agent_config'])
        legacy = 'state_version' not in d
        d.setdefault('state_version', 'v1')              # every stage sealed before state v2 existed is v1
        extra = set(d) - known
        if extra:
            raise SystemExit('frozen agent config has fields this code does not know: ' + ','.join(sorted(extra)))
        cfg = AG.NACConfig(**d)
        if cfg.identity() != st['agent_config_sha256']:
            raise SystemExit('frozen agent config does not reproduce its identity: ' + str(sd))
        missing = [q['path'] for q in st.get('prev') or [] if str(Path(q['path'])) not in prev_set]
        if missing:
            raise SystemExit('incomplete continuation chain: %s needs %s' % (sd, missing[0]))
        stages.append(dict(stage_dir=str(sd), stage_sha256=C.file_sha(sd / 'STAGE.json'), outputs=str(p),
                           agent_config_sha256=st['agent_config_sha256'], legacy_v1=legacy, g_id=st.get('g_id'),
                           generator=st.get('generator'), cfg=cfg))
    if len({s['agent_config_sha256'] for s in stages}) > 1:
        raise SystemExit('previous stages mix agent configs: ' + ','.join(sorted({s['agent_config_sha256'][:12]
                                                                                    for s in stages})))
    cfg = stages[0]['cfg']
    if state_version and state_version != cfg.state_version:
        raise SystemExit('--state-version %s conflicts with the frozen run (%s)' % (state_version, cfg.state_version))
    for k, v in overrides.items():
        if getattr(cfg, k) != v:
            raise SystemExit('--%s %s conflicts with the frozen run (%s)' % (k.replace('_', '-'), v, getattr(cfg, k)))
    rec = dict(inherited_from=[{k: v for k, v in s.items() if k != 'cfg'} for s in stages],
               agent_config_sha256=cfg.identity(), state_version=cfg.state_version)
    return cfg, rec


def load_status(paths):
    out = {}
    for p in paths or []:
        sp = Path(p).with_name('stage_status.private.jsonl')
        if sp.exists():
            for r in C.read_jsonl(sp, key='call_id'):
                out[r['call_id']] = r
    return out


def write_request_stage(out, rows, stage, *, binding, spec, cfg, gpu_seconds, mock, adapter_identity,
                        extra_kinds=(), scope='NAC v1 stage: pending calls of replayed turns', role_bindings=None,
                        caps_update=None):
    """Pending calls -> requests.private.jsonl + MANIFEST.json (authorized=false) + budget fields in `stage`.
    caps_update: stricter caps for one package (e.g. B9-D1: one attempt per request, no retry headroom, no smoke)."""
    from metacom_pm.need_aware.runtime import models as M
    from metacom_pm.need_aware.runtime import requests as Q
    from metacom_pm.need_aware.runtime.authorization import MANIFEST_PROTOCOL, manifest_sha256
    from metacom_pm.need_aware.runtime.budget import default_caps
    dedupe = Q.deduplicate(rows)
    C.write_jsonl(out / 'requests.private.jsonl', rows)
    index = [{k: r.get(k) for k in ('logical_id', 'task_id', 'arm', 'model_label', 'request_sha256', 'status')}
             | ({'duplicate_of': r['duplicate_of']} if 'duplicate_of' in r else {}) for r in rows]
    caps = default_caps(dedupe['physical_unique'], gpu_seconds=gpu_seconds)
    caps.update(input_cap=M.COMMON_INPUT_CAP, backend_cap=M.BACKEND_CONTEXT_CAP)
    if caps_update:
        caps.update(caps_update)
    variants = {k: X.decode_for(binding)(k, n) for k, n in (('final', cfg.final_max_new_tokens),
                ('plan', cfg.plan_max_new_tokens), ('review', cfg.review_max_new_tokens),
                ('route', cfg.route_max_new_tokens), *extra_kinds)}
    # F08: one manifest binding per DISTINCT label actually used by a request (base and adapters of one base model
    # are separate labels with separate g_id / checkpoint+adapter headers; the worker loads them one at a time)
    used = {r['model_label'] for r in rows}
    labelled = {b['label']: (b, sp, ai) for b, sp, ai in ((role_bindings or {}).values() if role_bindings else
                                                          [(binding, spec, adapter_identity)])}
    if not used <= set(labelled):
        raise SystemExit('a request names a model label without a binding')
    labelled = {k: v for k, v in labelled.items() if k in used}
    if mock:
        checkpoints, runtime = {}, {}
    else:
        import naa_agent as NA
        checkpoints = {}
        for lab, (b, sp, ai) in labelled.items():
            ck = NA.checkpoint_headers(sp)
            if b.get('adapter'):
                ident = json.loads(Path(ai).read_text())
                ck = dict(ck, adapter=dict(path=ident['adapter_path'], sha256=ident['adapter_sha256'],
                                           config_sha256=ident['adapter_config_sha256']))
            checkpoints[lab] = ck
        runtime = NA.runtime_pins()
    manifest = dict(protocol=MANIFEST_PROTOCOL, authorized=False, research_qualified=False,
                    scope=scope, nac_stage=stage,
                    model_order=sorted(labelled), bindings={k: v[0] for k, v in labelled.items()}, checkpoints=checkpoints,
                    runtime=runtime, caps=caps, counts=dedupe, decode=variants,
                    requests_file='requests.private.jsonl', requests_sha256=C.file_sha(out / 'requests.private.jsonl'),
                    requests=index)
    manifest['scope_sha256'] = C.sha({k: manifest[k] for k in ('requests_sha256', 'model_order', 'caps')})
    X.jdump(out / 'MANIFEST.json', manifest)
    ready = [r for r in rows if r['status'] == 'ready' and 'duplicate_of' not in r]
    ins = [len(r['input_ids']) for r in ready]
    worst = sum(len(r['input_ids']) / PREFILL_TOK_S + r['decode']['max_new_tokens'] / DECODE_TOK_S for r in ready)
    stage.update(manifest_sha256=manifest_sha256(manifest), counts=dedupe,
                 by_arm_kind=dict(Counter(r['arm'] for r in rows)),
                 native_input_tokens=dict(total=sum(ins), p50=statistics.median(ins) if ins else None,
                                          p95=sorted(ins)[int(.95 * (len(ins) - 1))] if ins else None,
                                          max=max(ins) if ins else None),
                 capacity_exceeded=sum(r['status'] != 'ready' for r in rows),
                 budget=dict(physical_calls=len(ready), expected_s=round(EXPECTED_CALL_S * len(ready)),
                             worst_s=round(worst), proposed_cap_s=gpu_seconds,
                             basis='expected = 13.5 s/call measured (D1K/GUIDANCE G0, HF worker A6000); worst = '
                                   'prefill/5000 + max_new/21 tok/s per call; one load ~60 s; proposal only'),
                 status='READY_NOT_APPROVED')


def materialize(arms, tasks, runtime_root, lib_of, out, *, prev=(), generator='Qwen35', adapter_identity=None,
                retrieval='dense', embed_cache=None, gpu_seconds=3600., blind_seed=20261207, provenance=None,
                identity=None, final=False, state_version=None, slow_dir=None, skill_scope_override=None,
                config_overrides=None, role_bindings=None):
    t0 = time.monotonic()
    out = Path(out)
    if out.exists():
        raise SystemExit('stage directory exists; stages are immutable')
    # continuing a multi-stage run replays the frozen config of that run (state semantics included); a fresh run uses
    # the explicit --state-version or the current default (v2)
    cfg, inherited = inherited_config(prev, state_version, config_overrides)
    mock = generator == 'MOCK'
    count, native = X.counter('whitespace' if mock else 'native')
    if mock:
        binding, spec = X.mock_binding(), None
        chat_ids = lambda msgs: [len(m['content'].split()) for m in msgs]
    else:
        binding, spec = X.real_binding(generator, adapter_identity)
    if inherited:
        other = sorted({s['g_id'] for s in inherited['inherited_from'] if s['g_id'] and s['g_id'] != binding['g_id']})
        if other:
            raise SystemExit('continuation binds a different generator (%s) than the frozen run (%s)'
                             % (binding['g_id'], other[0]))
    if not mock:
        # native ids MUST come from the target generator's own tokenizer (the worker re-tokenises and refuses a
        # mismatch); budget counting stays on the shared Qwen counter so selected evidence / skill text and therefore
        # the frozen messages stay identical across generators
        from metacom_pm.need_aware.runtime import models as M
        chat_ids = native.chat_ids if spec.label == 'Qwen35' else M.NativeTokenizer(spec).chat_ids
    # F08 role binding: assessment / policy / generator may each use base or an adapter; default = one binding for all
    roles = {r: (binding, spec, adapter_identity, chat_ids) for r in RUN.ROLES}
    for role, (label, adapter) in (role_bindings or {}).items():
        if role not in RUN.ROLES:
            raise SystemExit('unknown role ' + role)
        if mock:
            b, sp, ids = dict(X.mock_binding(), label=f'MOCK-{role}', g_id=f'mock-g-{role}'), None, chat_ids
        else:
            b, sp = X.real_binding(label, adapter)
            ids = native.chat_ids if sp.label == 'Qwen35' else M.NativeTokenizer(sp).chat_ids
        roles[role] = (b, sp, adapter, ids)
    encoder = cache = None
    if retrieval == 'dense':
        from metacom_pm.need_aware.agent.retrieval import BGEEncoder, EmbeddingCache
        import naa_agent as NA
        encoder = BGEEncoder(NA.BGE_PATH)
        cache = EmbeddingCache(embed_cache or (out.parent / 'embed_cache'), 'bge-small-en-v1.5@5c38ec7c')
    need = sorted({r['task_id'] for r in arms})
    ctxs = {}
    for tid in need:
        ctxs.update(X.contexts([tasks[tid]], runtime_root, lib_of(tid), count, cfg, retrieval=retrieval,
                               encoder=encoder, cache=cache, identity=identity))
    gbind = roles['generator'][0]          # the reply is produced by the generator role (candidate rows name it)
    if any(r.get('pipeline') for r in arms):
        from metacom_pm.need_aware.adaptive_v1 import pipeline as PL
        pipe = dict(version=PL.PIPELINE_VERSION, config=asdict(PL.PipelineConfig()),
                    config_sha256=PL.PipelineConfig().identity(), arms=sum(bool(r.get('pipeline')) for r in arms))
    else:
        pipe = None
    if skill_scope_override:      # B-side training generation only (fit tasks): recorded in STAGE.json, never evaluation
        for c in ctxs.values():
            c.scope = dict(c.scope or {}, skill_ids=list(skill_scope_override))
            c.available_skill_ids = list(skill_scope_override)
    prev_out = load_prev(prev)
    prev_status = load_status(prev)
    from metacom_pm.need_aware.runtime import models as M
    rows, finished, unfinished = [], [], []
    slows = {}
    for spec_row in arms:
        ctx = ctxs[spec_row['task_id']]
        ctx.forced = RUN.forced_for(spec_row)
        mode = spec_row.get('slow')
        if mode in ('teacher', 'model'):        # write-time notes of this owner's stored records (built offline)
            if slow_dir is None:
                raise SystemExit('an arm reads slow state but no --slow-cache was given')
            if (ctx.owner_id, mode) not in slows:
                slows[(ctx.owner_id, mode)] = SL.SlowState.open(SL.cache_path(slow_dir, ctx.owner_id, mode),
                                                               ctx.owner_id, mode)
            ctx.cached_claims = SL.slow_claims(slows[(ctx.owner_id, mode)], [], list(ctx.store.units),
                                               version=cfg.state_version)[0]
        else:
            ctx.cached_claims = []
        turn, req, cid = RUN.replay(ctx, spec_row, prev_out, cfg)
        if req is None:
            finished.append((spec_row, turn)); continue
        if final:            # fixed denominator: the slot is exported with the status of its unproduced call
            unfinished.append((spec_row, turn, prev_status.get(cid) or dict(status='missing', call_id=cid))); continue
        rb, _, _, rids = roles[RUN.role_of(req)]
        rows.append(RUN.request_row(cid, dict(spec_row, _owner=ctx.owner_id), req, binding=rb, chat_ids=rids,
                                    decode_for=X.decode_for(rb), capacity=M.capacity))
    out.mkdir(parents=True)
    stage = dict(run_version=RUN.RUN_VERSION, provenance=provenance or {}, prev=[dict(path=str(p), sha256=C.file_sha(p))
                 for p in prev], generator=binding['label'], g_id=binding['g_id'], agent_config=asdict(cfg),
                 agent_config_sha256=cfg.identity(), config_inherited=inherited, retrieval=retrieval, arms=len(arms), pending=len(rows),
                 finished=len(finished), code_head=X.git('rev-parse', 'HEAD'), result_kind='mock' if mock else 'model',
                 situations=dict(Counter(f"{c.situation}|{c.meta.get('situation_basis')}" for c in ctxs.values())),
                 identity_bound=sum(bool(c.meta.get('identity_bound')) for c in ctxs.values()),
                 visible_tail_excluded=dict(Counter(c.meta.get('visible_check') for c in ctxs.values())),
                 role_bindings={r: dict(label=b['label'], g_id=b['g_id'], base_g_id=b.get('base_g_id') or b['g_id'],
                                        adapter_sha256=(b.get('adapter') or {}).get('adapter_sha256'))
                                for r, (b, *_rest) in roles.items()},
                 **({'pipeline': pipe} if pipe else {}))
    if skill_scope_override:
        stage['skill_scope_override'] = dict(skill_ids=list(skill_scope_override),
                                             why='B-side fit-split training generation; A runtime declares no skills')
    if slows:
        stage['slow_caches'] = {f'{o}|{m}': dict(sha=v.sha(), annotator_id=v.cache.annotator_id,
                                                 offline=v.offline_cost()) for (o, m), v in sorted(slows.items())}
        stage['arms_by_slow'] = dict(Counter(r.get('slow') or 'none' for r in arms))
    if rows and not final:
        write_request_stage(out, rows, stage, binding=binding, spec=spec, cfg=cfg, gpu_seconds=gpu_seconds, mock=mock,
                            adapter_identity=adapter_identity,
                            role_bindings={r: v[:3] for r, v in roles.items()} if role_bindings else None,
                            extra_kinds=(('assess', cfg.assess_max_new_tokens), ('draft', cfg.final_max_new_tokens))
                            if (cfg.assessment != 'none' or cfg.self_check) else ())
    else:
        kinds = {r.get('result_kind') for r in prev_out.values()}
        if len(kinds) > 1:
            raise SystemExit('stage outputs mix result kinds: ' + ','.join(sorted(map(str, kinds))))
        rk = kinds.pop() if kinds else ('mock' if mock else 'model')       # plumbing/mock is never labelled model
        cands = [RUN.candidate_row(ctxs[s['task_id']], s, t, binding=gbind, result_kind=rk) for s, t in finished]
        cands += [RUN.candidate_row(ctxs[s['task_id']], s, t, binding=gbind, result_kind=rk, pending=p)
                  for s, t, p in unfinished]
        order = {(s.get('logical_id') or RUN.logical(s['task_id'], s['arm'], s['generator'])): i for i, s in enumerate(arms)}
        cands.sort(key=lambda c: order[c['logical_id']])
        if len(cands) != len(arms):
            raise SystemExit('final export lost a slot')
        C.write_jsonl(out / 'candidate_run.private.jsonl', cands)
        C.write_jsonl(out / 'traces.private.jsonl',
                      [dict(logical_id=s.get('logical_id') or RUN.logical(s['task_id'], s['arm'], s['generator']),
                            task_id=s['task_id'], arm=s['arm'], trace=t.trace(), plan=t.plan_row(),
                            final_messages=t.final_messages()) for s, t in finished]
                      + [dict(logical_id=s.get('logical_id'), task_id=s['task_id'], arm=s['arm'], trace=t.trace(),
                              pending=p) for s, t, p in unfinished])
        salt = secrets.token_hex(16)
        packet, mapping, commit = RUN.blind_packet(cands, seed=blind_seed, salt=salt)
        C.write_jsonl(out / 'blind_packet.for_A.jsonl', packet)
        held = out / 'B_HELD'
        held.mkdir()
        C.write_jsonl(held / 'blind_map.private.jsonl', mapping)
        X.jdump(held / 'SALT.private.json', dict(salt=salt))
        stage.update(status='FINAL_EXPORTED', result_kind=rk, candidates=len(cands), by_arm=RUN.summarise(cands),
                     statuses=dict(Counter(c['status'] for c in cands)),
                     blind_commitment=commit, blind_packet_sha256=C.file_sha(out / 'blind_packet.for_A.jsonl'))
    stage['cpu_seconds'] = round(time.monotonic() - t0, 2)
    X.jdump(out / 'STAGE.json', stage)
    print(json.dumps({k: stage.get(k) for k in ('status', 'pending', 'finished', 'manifest_sha256', 'budget',
                                               'blind_commitment')}, indent=1))
    return stage


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--a-requests', nargs='+', help="A logical request package(s) (for_b_*_requests_*), one runtime")
    ap.add_argument('--a-runtime', help="A runtime package (for_b_runtime_* or for_b_*skill6_cases_*)")
    ap.add_argument('--skill6', action='store_true', help='the runtime package is a skill6 cases package')
    ap.add_argument('--attribution', action='store_true', help='the runtime package is an attribution cases package')
    ap.add_argument('--exclude-arms', nargs='*', default=[], help='request arms NOT materialized (recorded), e.g. E_strong_G')
    ap.add_argument('--strong-generator', action='store_true', help='this stage binds the separately approved strong G (E arm)')
    ap.add_argument('--bundle', help='B-format bundle (synthetic fixtures)')
    ap.add_argument('--experiment', help='B-format: arms file name inside the bundle')
    ap.add_argument('--out', required=True, help='new directory for this stage')
    ap.add_argument('--prev', nargs='*', default=[], help='sealed stage_outputs.private.jsonl of earlier stages')
    ap.add_argument('--generator', default='Qwen35', help='Qwen35 | G0e | MOCK (engineering only)')
    ap.add_argument('--adapter-identity', help='ADAPTER_IDENTITY.json of a trained G (adapted binding)')
    ap.add_argument('--retrieval', choices=['bm25', 'dense'], default='dense')
    ap.add_argument('--embed-cache', help='private embedding cache dir (dense)')
    ap.add_argument('--gpu-seconds', type=float, default=3600., help='PROPOSED stage cap (not an approval)')
    ap.add_argument('--blind-seed', type=int, default=20261207)
    ap.add_argument('--a-identity', help="A host source identity package (for_b_source_identity_*); required for A runtime")
    ap.add_argument('--final', action='store_true', help='export every slot now (pending calls keep their run status)')
    ap.add_argument('--b-arms', help="B arms jsonl (task_id/arm/level/generator[/slow]) over --a-runtime: B-side "
                                     "engineering replay arms, never A's evaluation arms")
    ap.add_argument('--slow-cache', help='directory of per-owner slow-state files (slow_replay.py ingest)')
    ap.add_argument('--skills-dir', help="A's sealed card texts (fit_skill6 skills/) as the library of B-side arms; with "
                                         "--b-arms only; the runtime skill scope is overridden (recorded)")
    ap.add_argument('--state-version', choices=('v1', 'v2'), default=None,
                    help='state update/render semantics of a FRESH run (default v2); with --prev the frozen config of '
                         'the continued run is inherited and a conflicting value is refused')
    ap.add_argument('--assessment', choices=('none', 'post', 'post_expand'), default=None,
                    help='Assessment mode of a FRESH run (journal E1); inherited and checked with --prev')
    ap.add_argument('--self-check', action='store_true', default=None,
                    help='D3 compute control: draft -> check-and-revise final (fresh run; inherited with --prev)')
    ap.add_argument('--role-binding', action='append', default=[],
                    help='ROLE=LABEL[@ADAPTER_IDENTITY.json] for ROLE in assessment|policy|generator (F08); roles not '
                         'named use --generator/--adapter-identity')
    a = ap.parse_args(argv)
    rb = {}
    for x in a.role_binding:
        role, _, spec_ = x.partition('=')
        label, _, adapter = spec_.partition('@')
        rb[role] = (label, adapter or None)
    kw = dict(prev=a.prev, generator=a.generator, adapter_identity=a.adapter_identity, retrieval=a.retrieval,
              role_bindings=rb or None,
              embed_cache=a.embed_cache, gpu_seconds=a.gpu_seconds, blind_seed=a.blind_seed, final=a.final,
              state_version=a.state_version, slow_dir=a.slow_cache,
              config_overrides=dict(assessment=a.assessment, self_check=a.self_check))
    if a.a_requests and a.b_arms:
        raise SystemExit('--a-requests and --b-arms are separate experiments')
    if a.a_requests or a.b_arms:
        if not a.a_identity:
            raise SystemExit('A runtime histories declare no dataset: --a-identity (host source identity) is required')
        ident = AP.source_identity(a.a_identity)
        rt = (AP.skill6_cases(a.a_runtime, ident) if a.skill6 else AP.attribution_cases(a.a_runtime, ident)
              if a.attribution else AP.runtime(a.a_runtime, ident))
        kw['identity'] = rt['identity']
        arms, reqs = [], []
        if a.b_arms:
            arms = [RUN.parse_arm(r) for r in C.read_jsonl(a.b_arms)]
            unknown = {r['task_id'] for r in arms} - set(rt['tasks'])
            if unknown:
                raise SystemExit('B arms name tasks outside the runtime package: ' + ','.join(sorted(unknown)[:3]))
            for r in arms:
                r.setdefault('logical_id', RUN.logical(r['task_id'], r['arm'], r['generator']))
            reqs.append(dict(b_arms=str(a.b_arms), sha256=C.file_sha(a.b_arms), rows=len(arms)))
        for path in a.a_requests or []:
            req = AP.requests(path)
            kept = [r for r in req['rows'] if r['arm'] not in a.exclude_arms]
            reqs.append(dict(path=str(path), manifest_sha256=req['manifest_sha256'], rows=len(req['rows']),
                             excluded_not_materialized=len(req['rows']) - len(kept)))
            req = dict(req, rows=kept)
            arms += AP.arm_specs(req, rt, generator='G', strong_generator=a.strong_generator)
        if len({r['logical_id'] for r in arms}) != len(arms):
            raise SystemExit('logical ids repeat across request packages')
        lib = rt.get('library')
        if a.skills_dir:
            if not a.b_arms:
                raise SystemExit('--skills-dir only with --b-arms (never on A evaluation arms)')
            import hashlib
            from semantic_rows import CARD_FILES, CARD_IDS
            from metacom_pm.need_aware.adaptive_v1 import skills as K
            txt = {k: (Path(a.skills_dir) / v).read_text() for k, v in CARD_FILES.items() if k != 'G'}
            lib = K.TextLibrary({CARD_IDS[k]: dict(text=t, file_sha256=hashlib.sha256(t.encode()).hexdigest(),
                                                   ref=CARD_FILES[k]) for k, t in txt.items()})
            kw['skill_scope_override'] = sorted(lib.entries)
            reqs.append(dict(skills_dir=str(a.skills_dir), library_release_sha256=lib.release_sha256))
        prov = dict(**({'b_arms': reqs} if a.b_arms else {'a_requests': reqs}), a_runtime=str(a.a_runtime), a_runtime_manifest_sha256=rt['manifest_sha256'],
                    a_identity=str(a.a_identity), a_identity_manifest_sha256=rt['identity_manifest_sha256'],
                    arms=dict(Counter(r['arm'] for r in arms)), tasks=len({r['task_id'] for r in arms}))
        materialize(arms, rt['tasks'], rt['root'], lambda tid: lib, a.out, provenance=prov, **kw)
        return 0
    man, files, _ = X.bundle(a.bundle)
    if a.experiment not in files or files[a.experiment]['role'] != 'arms':
        raise SystemExit('unknown experiment arms file')
    arms = [RUN.parse_arm(r) for r in C.read_jsonl(files[a.experiment]['path'])]
    tasks = {t.task_id: t for e in X.by_role(files, 'runtime').values() for t in C.load_runtime(e['path'])}
    root = next(e['path'] for e in files.values() if e['role'] == 'history_root')
    lib = X.library(files)
    materialize(arms, tasks, root, lambda tid: lib, a.out,
                provenance=dict(bundle=str(a.bundle), experiment=a.experiment,
                                bundle_manifest_sha256=C.file_sha(Path(a.bundle) / 'manifest.json')), **kw)
    return 0


if __name__ == '__main__':
    sys.exit(main())
