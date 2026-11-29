"""Bounded driver for the base full-Agent development experiment: the companion chain runs live, every model
call goes through one ledger + budget + guarded backend session.

Reused unchanged: Ledger (hash chain, resume, gpu_seconds accounting), validate_output, the technical smoke
(smoke_state / evaluate_smoke), typed stops (GlobalStop / ModelStop / RequestSkip / SafetyStop), NAAHFBackend /
PlumbingBackend and the teardown semantics of runtime.runner. What differs from runner.run is only the request
source: positions are produced by the frozen companion program, so

  * a STATIC position (all fixed / rule terminals, every turn-0 control call, persistence turn 0) must
    reproduce the manifest's model-input hash exactly, otherwise GlobalStop (scope integrity);
  * a self-select one-shot terminal must equal one of its manifest candidates (one per legal action);
  * persistence turns 1-2 are DYNAMIC (they contain this arm's own earlier replies): admitted only as an
    approved position id, with the derivation (parent results, reloaded history head) in the ledger.
Each logical position is one physical identity (no cross-arm reuse) with at most `max_attempts_per_request`
attempts; nothing is selected or stopped by output content.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import time
import uuid

from ...rl1v3.generator.limited_run import AdmissionError
from ..data.contracts import digest
from ..runtime import requests as Q
from ..runtime.budget import GlobalStop, ModelStop, NAABatchBudget, RequestSkip, SafetyStop
from ..runtime.runner import TEARDOWN_SECONDS, backend_dead, evaluate_smoke, smoke_state, validate_output, _close
from . import companion as C
from . import user_state as US
from .system_material import STATE_INIT, position_id

SYSTEM_RUN_VERSION = 'naa-system-run-v1'


class CallExhausted(AdmissionError):
    scope = 'request'


class CapacityExceeded(AdmissionError):
    scope = 'request'


def request_identity(pid, model_input_sha256):
    """Ledger identity of one logical position: equal model inputs of two arms stay two physical calls."""
    return 'naasys:' + digest(dict(version=SYSTEM_RUN_VERSION, position=pid, model_input=model_input_sha256))


class SystemBudget(NAABatchBudget):
    def __init__(self, manifest, approval, ledger):          # noqa: super().__init__ needs a static request list
        caps = manifest['caps']
        self.positions = {p['position']: p for p in manifest['positions']}
        if len(self.positions) != manifest['counts']['logical_positions']:
            raise GlobalStop('manifest position count')
        self.max_physical = min(caps['max_physical_calls'], approval['max_physical_calls'])
        self.max_gpu_seconds = min(caps['max_gpu_seconds'], approval['max_gpu_seconds'])
        self.max_attempts = caps['max_attempts_per_request']
        self.max_retries_total = caps['max_retries_total']
        self.max_loads = caps['max_model_loads_per_model']
        self.models = tuple(approval['models'])
        share = caps.get('per_model_gpu_seconds') or self.max_gpu_seconds
        self.per_model_seconds = min(share, approval.get('per_model_gpu_seconds', share))
        self.ledger = ledger

    def admit(self, pid, model_input_sha256):
        p = self.positions.get(pid)
        if p is None:
            raise GlobalStop('position not in approved manifest scope: ' + pid)
        if p['mode'] == 'static' and model_input_sha256 != p['model_input_sha256']:
            raise GlobalStop('scope integrity: static position differs from the approved manifest: ' + pid)
        if p['mode'] == 'candidates' and model_input_sha256 not in p['candidates']:
            raise GlobalStop('scope integrity: self-select terminal outside its approved candidates: ' + pid)
        if p['mode'] not in ('static', 'candidates', 'dynamic'):
            raise GlobalStop('unknown position mode')
        return p

    def claim(self, request_sha256, model_label, *, session_id=None, session_elapsed_s=0.):
        s = self.state()
        if model_label not in self.models:
            raise GlobalStop('model not approved')
        if s['physical'] >= self.max_physical:
            raise GlobalStop('physical call cap')
        g, m = self.seconds_left(model_label, session_id, session_elapsed_s)
        if g <= 0:
            raise GlobalStop('global GPU seconds cap')
        if m <= 0:
            raise ModelStop('per-model GPU seconds share')
        n = s['attempts'][request_sha256]
        if n >= self.max_attempts:
            raise RequestSkip('per-request attempt cap')
        if n >= 1 and s['retries'] >= self.max_retries_total:
            raise RequestSkip('total retry cap')
        return n + 1


class ModelSession:
    """One generator (Qwen35) for the whole run: lazy load, at most max_loads sessions, guarded calls."""

    def __init__(self, label, ledger, budget, backend_factory, caps, *, clock, guard):
        self.label, self.ledger, self.budget, self.factory, self.caps = label, ledger, budget, backend_factory, caps
        self.clock, self.guard = clock, guard
        self.backend, self.session, self.t0, self.consecutive = None, None, None, 0
        self.reserve = caps.get('teardown_seconds', TEARDOWN_SECONDS)

    def elapsed(self):
        return self.clock() - self.t0 if self.t0 is not None else 0.

    def stamp(self):
        return dict(session_id=self.session, session_elapsed_s=self.elapsed()) if self.session else {}

    def _left(self):
        g, m = self.budget.seconds_left(self.label, self.session, self.elapsed())
        if g - self.reserve < 1.:
            raise GlobalStop('global GPU seconds cap (teardown reserve)')
        if m - self.reserve < 1.:
            raise ModelStop('per-model GPU seconds share (teardown reserve)')
        return g, m

    def ensure(self):
        if self.backend is not None:
            return
        self.budget.claim_load(self.label)
        self.session = 'sess-' + uuid.uuid4().hex[:12]
        self.t0 = self.clock()
        g, m = self._left()
        left = min(g, m)
        self.backend = self.factory(self.label, deadline=time.monotonic() + left, guard_bound_s=math.ceil(left))
        load_s = min(self.caps['load_seconds'], left - self.reserve)
        self.ledger.add('LOAD_START', model_label=self.label, max_seconds=load_s, **self.stamp())
        try:
            loaded = self.backend.load(load_s)
        except SafetyStop:
            raise
        except Exception as exc:
            self.ledger.add('LOAD_FAILED', model_label=self.label, error=type(exc).__name__ + ': ' + str(exc),
                            wire_failure=getattr(self.backend, 'last_failure', None), **self.stamp())
            self.close('load failed')
            self.consecutive += 1
            if self.consecutive >= self.caps['consecutive_failure_stop']:
                raise ModelStop(f'{self.consecutive} consecutive failures (load)')
            raise CallExhausted('load failed') from exc
        self.ledger.add('LOAD_OK', model_label=self.label, measurement=loaded, **self.stamp())

    def close(self, reason='run finished'):
        if self.backend is None:
            return
        dead = backend_dead(self.backend)
        self.ledger.add('TEARDOWN_START', model_label=self.label, max_seconds=self.reserve, **self.stamp())
        c0 = self.clock()
        try:
            _close(self.backend)
        finally:
            self.ledger.add('MODEL_SESSION_END', model_label=self.label, teardown_s=self.clock() - c0,
                            worker_dead=dead, reason=reason, **self.stamp())
            self.backend, self.session, self.t0 = None, None, None

    def _smoke_gate(self):
        if smoke_state(self.ledger, self.label, self.caps)[0] == 'complete' and \
                evaluate_smoke(self.ledger, self.label, self.caps) == 'failed':
            raise ModelStop('technical smoke failed')

    def call(self, pid, rs, wire, *, meta):
        """One logical position: <= max_attempts physical attempts. Returns the validated result."""
        done = self.ledger.completed().get(rs)
        if done is not None:                                  # resume: the recorded output, never a new call
            self.ledger.add('REPLAY', logical_id=pid, request_sha256=rs, model_label=self.label,
                            from_event=done['event_sha256'], independent_observation=False, **self.stamp())
            return dict(done, replayed=True)
        while True:
            self.guard()
            self.ensure()
            try:
                attempt = self.budget.claim(rs, self.label, session_id=self.session, session_elapsed_s=self.elapsed())
            except RequestSkip as exc:
                self.ledger.add('EXHAUSTED', logical_id=pid, request_sha256=rs, model_label=self.label,
                                reason=str(exc), **meta, **self.stamp())
                raise CallExhausted(str(exc)) from exc
            g, m = self._left()
            timeout = min(self.caps['request_seconds'], g - self.reserve, m - self.reserve)
            self.ledger.add('ATTEMPT_START', logical_id=pid, model_label=self.label, request_sha256=rs,
                            model_input_sha256=wire['request_sha256'], attempt=attempt,
                            input_tokens=len(wire['input_ids']), max_seconds=timeout, **meta, **self.stamp())
            c0 = self.clock()
            try:
                result = self.backend.generate(wire, timeout)
            except SafetyStop as exc:
                self.ledger.add('ATTEMPT_FAILED', logical_id=pid, model_label=self.label, request_sha256=rs,
                                attempt=attempt, supervisor_seconds=self.clock() - c0, error='SafetyStop: ' + str(exc),
                                wire_failure=getattr(self.backend, 'last_failure', None), **self.stamp())
                raise
            except Exception as exc:
                self.ledger.add('ATTEMPT_FAILED', logical_id=pid, model_label=self.label, request_sha256=rs,
                                attempt=attempt, supervisor_seconds=self.clock() - c0,
                                error=type(exc).__name__ + ': ' + str(exc),
                                wire_failure=getattr(self.backend, 'last_failure', None), **self.stamp())
                self._failed()
                if backend_dead(self.backend):
                    self.close('worker exited after failure; reload')
                continue
            self.ledger.add('ATTEMPT_RETURNED', logical_id=pid, model_label=self.label, request_sha256=rs,
                            attempt=attempt, output=result, **self.stamp())
            try:
                finish = validate_output(wire, result)
            except AdmissionError as exc:
                self.ledger.add('ATTEMPT_INVALID', logical_id=pid, model_label=self.label, request_sha256=rs,
                                attempt=attempt, error=str(exc), **self.stamp())
                self._failed()
                continue
            self.consecutive = 0
            first = result.get('first_output_observation') or {}
            ev = self.ledger.add('ATTEMPT_RESULT', logical_id=pid, model_label=self.label, request_sha256=rs,
                                 model_input_sha256=wire['request_sha256'], attempt=attempt, finish_reason=finish,
                                 text=result['text'], output_tokens=len(result['token_ids']),
                                 input_tokens=result['input_tokens'], generation_ns=result.get('generation_ns'),
                                 first_token_latency_ns=first.get('first_generated_token_latency_ns'),
                                 peak_reserved_bytes=result.get('peak_reserved_bytes'),
                                 supervisor_seconds=self.clock() - c0, plumbing=bool(result.get('plumbing')),
                                 **meta, **self.stamp())
            self._smoke_gate()
            return ev

    def _failed(self):
        self.consecutive += 1
        self._smoke_gate()
        if self.consecutive >= self.caps['consecutive_failure_stop']:
            raise ModelStop(f'{self.consecutive} consecutive failures')


def _safe(unit_id):
    return unit_id.replace('|', '__').replace(':', '_').replace('/', '_')


def run(manifest, approval, ledger, backend_factory, *, units, bundle, out, native, encoder=None,
        clock=time.monotonic, guard=lambda: None, result_kind='model'):
    """Execute the frozen plan. `bundle` gives stores / vectors / query vectors / skills; `native` the Qwen
    tokenizer (chat ids, token counting); `encoder` BGE for live units only."""
    caps, label = manifest['caps'], manifest['model_order'][0]
    binding = manifest['bindings'][label]
    decode_reply, decode_control = manifest['decode']['reply'], manifest['decode']['control']
    budget = SystemBudget(manifest, approval, ledger)
    out = Path(out); (out / 'histories').mkdir(parents=True, exist_ok=True)
    episodes = out / 'episodes.private.jsonl'
    ledger.add('RUN_START', result_kind=result_kind, approval_sha256=approval.get('_sha256'), models=[label],
               units=len(units), resumed_events=len(ledger.events), run_version=SYSTEM_RUN_VERSION)
    sess = ModelSession(label, ledger, budget, backend_factory, caps, clock=clock, guard=guard)
    settled = {e['unit_id'] for e in ledger.events if e['event'] in ('UNIT_DONE', 'UNIT_FAILED')}
    stop, done_units, failed_units = None, 0, 0
    skills = C.SupportSkills(bundle.skills()) if bundle.skills() else None

    def generator(unit, state, kind):
        decode = decode_control if kind == 'control' else decode_reply      # state producer = the reply decode

        def call(messages):
            pid = position_id(unit.unit_id, state['turn'], kind)
            ids = native.chat_ids(messages)
            if len(ids) > caps['input_cap'] or len(ids) + decode['max_new_tokens'] > caps['backend_cap']:
                ledger.add('NOT_EVALUABLE', logical_id=pid, unit_id=unit.unit_id, reason='capacity', input_tokens=len(ids),
                           **sess.stamp())
                raise CapacityExceeded('input over the common cap')
            mi = Q.physical_identity(binding['g_id'], messages, ids, decode)
            budget.admit(pid, mi)
            rs = request_identity(pid, mi)
            wire = dict(request_sha256=mi, g_id=binding['g_id'], messages=messages, input_ids=ids, decode=decode)
            ev = sess.call(pid, rs, wire, meta=dict(unit_id=unit.unit_id, task_id=unit.task_ids[state['turn']],
                                                     arm=unit.policy, kind=kind, turn=state['turn'],
                                                     parent=state.get('parent')))
            state['parent'] = ev['event_sha256']
            return dict(text=ev['text'], g_id=binding['g_id'], request_sha256=rs, model_input_sha256=mi, logical_id=pid,
                        input_tokens=ev['input_tokens'], output_tokens=ev['output_tokens'],
                        generation_ns=ev.get('generation_ns'), first_token_latency_ns=ev.get('first_token_latency_ns'),
                        supervisor_ns=int(ev['supervisor_seconds'] * 1e9) if ev.get('supervisor_seconds') is not None else None,
                        finish_reason=ev['finish_reason'], replayed=bool(ev.get('replayed')))
        return call

    try:
        for unit in units:
            if unit.unit_id in settled:
                continue
            attempt = 1 + sum(e['event'] == 'UNIT_START' and e['unit_id'] == unit.unit_id for e in ledger.events)
            if unit.policy == STATE_INIT:
                ok = _state_init(unit, attempt, bundle, out, ledger, sess, generator)
                done_units += ok; failed_units += not ok
                continue
            if unit.policy in C.STATE_POLICIES:
                ok = _state_unit(unit, attempt, bundle, out, ledger, sess, generator, native, encoder, skills,
                                 episodes, result_kind)
                done_units += ok; failed_units += not ok
                continue
            hdir = out / 'histories' / _safe(unit.unit_id); hdir.mkdir(parents=True, exist_ok=True)
            hpath = hdir / f'attempt-{attempt}.jsonl'
            if hpath.exists():
                raise GlobalStop('history snapshot already exists: ' + str(hpath))
            base = bundle.store(unit.store_ref)
            history = C.History(unit.owner, path=hpath, base=base)
            memory = C.Memory(native.count, C.B1_BUDGET, vectors=bundle.vectors(unit.store_ref), encoder=encoder,
                              query_vectors=bundle.query_vectors())
            state = dict(turn=0)
            agent = C.CompanionAgent(history, generator(unit, state, 'reply'), memory, skills=skills,
                                     available_skill_ids=unit.available_skill_ids, policy=unit.policy,
                                     recent_turns=unit.recent_turns, view='U0',
                                     control=generator(unit, state, 'control'),
                                     cutoff_coordinate=unit.cutoff_coordinate)
            ledger.add('UNIT_START', unit_id=unit.unit_id, attempt=attempt, history=str(hpath),
                       base_store=base.store_id, **sess.stamp())
            status = 'done'
            for k, query in enumerate(unit.turns):
                state['turn'] = k
                try:
                    r = agent.step(query, task_id=unit.task_ids[k])
                except (CallExhausted, CapacityExceeded) as exc:
                    status = 'failed'
                    ledger.add('TURN_FAILED', unit_id=unit.unit_id, turn=k, reason=type(exc).__name__ + ': ' + str(exc),
                               not_executed_turns=list(range(k + 1, len(unit.turns))), **sess.stamp())
                    break
                row = dict(run_id=r['trace']['generator_call']['logical_id'], unit_id=unit.unit_id, family=unit.family,
                           group=unit.group, policy=unit.policy, turn=k, task_id=unit.task_ids[k], owner=unit.owner,
                           constructed=unit.constructed, request_sha256=r['trace']['generator_call']['request_sha256'],
                           model_input_sha256=r['trace']['generator_call']['model_input_sha256'],
                           reply=r['reply'], status='completed', result_kind=result_kind, trace=r['trace'])
                with episodes.open('a') as f:
                    f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n'); f.flush()
                ledger.add('TURN_DONE', unit_id=unit.unit_id, turn=k, request_sha256=row['request_sha256'],
                           history_head=r['trace']['history_head'], arm=r['trace']['decision']['arm'],
                           terminal_ns=r['trace']['timing_ns']['terminal_total'], **sess.stamp())
            if status == 'done':
                done_units += 1
                ledger.add('UNIT_DONE', unit_id=unit.unit_id, history=str(hpath), **sess.stamp())
            else:
                failed_units += 1
                ledger.add('UNIT_FAILED', unit_id=unit.unit_id, history=str(hpath), **sess.stamp())
    except (GlobalStop, ModelStop) as exc:
        stop = dict(scope=exc.scope, reason=str(exc))
        ledger.add('GLOBAL_STOP' if exc.scope.startswith('global') else 'MODEL_STOP', **stop, **sess.stamp())
    finally:
        sess.close('run finished' if stop is None else 'stopped: ' + stop['reason'])
    settled = {e['unit_id'] for e in ledger.events if e['event'] in ('UNIT_DONE', 'UNIT_FAILED')}
    pending = [u.unit_id for u in units if u.unit_id not in settled]
    for uid in pending:
        ledger.add('UNIT_NOT_EXECUTED', unit_id=uid, reason=(stop or {}).get('reason', 'not reached'))
    summary = dict(status='FINISHED' if not pending and stop is None else 'STOPPED', stop=stop,
                   units_done=sum(e['event'] == 'UNIT_DONE' for e in ledger.events),
                   units_failed=sum(e['event'] == 'UNIT_FAILED' for e in ledger.events), units_pending=len(pending),
                   physical_calls=ledger.physical_calls(), gpu_seconds=ledger.gpu_seconds(),
                   loads=dict(ledger.model_loads()), result_kind=result_kind)
    ledger.add('RUN_SUMMARY', **summary)
    return summary


# ------------------------------------------------------------------ state-aware candidate (2026-11-29, on fb7aee61)
def _state_init(unit, attempt, bundle, out, ledger, sess, generator):
    """One producer pass over a base store, chunk by chunk; every chunk is a ledger position and every chunk's
    state is a hash-chained snapshot. The result is shared by the three state arms of this store."""
    base = bundle.store(unit.store_ref)
    sdir = out / 'states' / _safe(unit.unit_id) / f'attempt-{attempt}'
    if sdir.exists():
        raise GlobalStop('state snapshot directory already exists: ' + str(sdir))
    sdir.mkdir(parents=True)
    pos = dict(turn=0)
    call = generator(unit, pos, 'state')
    producer = US.StateProducer(lambda msgs, k: (pos.update(turn=k), call(msgs))[1], chunk_chars=unit.notes['chunk_chars'])
    if [[c[0].order, c[-1].order] for c in producer.plan(base)] != unit.notes['chunk_orders'] or \
            len(unit.notes['chunk_orders']) != len(unit.turns):
        raise GlobalStop('state init chunking differs from the approved plan: ' + unit.unit_id)
    ledger.add('UNIT_START', unit_id=unit.unit_id, attempt=attempt, history=None, base_store=base.store_id, **sess.stamp())
    saved = []

    def after(k, st):
        st.previous_sha256 = saved[-1][1] if saved else None
        sha, n = US.save(st, sdir / f'c{k}.json')
        saved.append((str(sdir / f'c{k}.json'), sha, n))

    t0 = time.perf_counter_ns()
    try:
        st, rows = producer.init(base, after_chunk=after)
    except (CallExhausted, CapacityExceeded) as exc:
        ledger.add('TURN_FAILED', unit_id=unit.unit_id, turn=pos['turn'], reason=type(exc).__name__ + ': ' + str(exc),
                   not_executed_turns=list(range(pos['turn'] + 1, len(unit.turns))), **sess.stamp())
        ledger.add('UNIT_FAILED', unit_id=unit.unit_id, history=None, **sess.stamp())
        return False
    if not saved:                                     # no user message in the base history: an empty, known state
        after(0, st)
    final = US.load(saved[-1][0], store_id=base.store_id)
    if final.sha256() != saved[-1][1]:
        raise GlobalStop('state init snapshot does not reload identically')
    with (out / 'state_inits.private.jsonl').open('a') as f:
        f.write(json.dumps(dict(unit_id=unit.unit_id, store_ref=unit.store_ref, owner=unit.owner, chunks=rows,
                                snapshots=[dict(path=p, sha256=h, bytes=n) for p, h, n in saved],
                                total_ns=time.perf_counter_ns() - t0), sort_keys=True) + '\n')
    ledger.add('STATE_INIT_DONE', unit_id=unit.unit_id, store_ref=unit.store_ref, snapshot=saved[-1][0],
               state_sha256=saved[-1][1], chunks=len(rows), active_notes=len(final.active()),
               unparsed_chunks=sum(r['status'] == 'unparsed' for r in rows), **sess.stamp())
    ledger.add('UNIT_DONE', unit_id=unit.unit_id, history=None, **sess.stamp())
    return True


def _init_snapshot(ledger, store_ref):
    done = [e for e in ledger.events if e['event'] == 'STATE_INIT_DONE' and e['store_ref'] == store_ref]
    return (done[-1]['snapshot'], done[-1]['state_sha256']) if done else (None, None)


def _state_unit(unit, attempt, bundle, out, ledger, sess, generator, native, encoder, skills, episodes, result_kind):
    """A state arm. EVERY turn is executed by objects rebuilt from disk: history (chain re-verified), user state
    (hash + binding to that history re-verified), B1 memory (frozen vectors; live units re-encoded) and the agent.
    The objects of the previous turn are dropped before the rebuild, so nothing carries over in memory."""
    base = bundle.store(unit.store_ref)
    hdir = out / 'histories' / _safe(unit.unit_id); hdir.mkdir(parents=True, exist_ok=True)
    hpath = hdir / f'attempt-{attempt}.jsonl'
    sdir = out / 'states' / _safe(unit.unit_id) / f'attempt-{attempt}'
    if hpath.exists() or sdir.exists():
        raise GlobalStop('history/state snapshot already exists: ' + str(hpath))
    sdir.mkdir(parents=True)
    ledger.add('UNIT_START', unit_id=unit.unit_id, attempt=attempt, history=str(hpath), base_store=base.store_id,
               **sess.stamp())
    init_path, init_sha = _init_snapshot(ledger, unit.store_ref)
    if init_path is None:
        ledger.add('TURN_FAILED', unit_id=unit.unit_id, turn=0, reason='state init not available for this store',
                   not_executed_turns=list(range(1, len(unit.turns))), **sess.stamp())
        ledger.add('UNIT_FAILED', unit_id=unit.unit_id, history=str(hpath), **sess.stamp())
        return False
    pos = dict(turn=0)
    reply, control, state_call = (generator(unit, pos, k) for k in ('reply', 'control', 'state'))
    producer = US.StateProducer(lambda msgs, k: state_call(msgs))
    snapshot, expect_sha = init_path, init_sha
    for k, query in enumerate(unit.turns):
        pos['turn'] = k
        t0 = time.perf_counter_ns()
        try:
            history = C.History(unit.owner, path=hpath, base=base)          # re-reads + verifies the chain
            t1 = time.perf_counter_ns()
            ustate = US.load(snapshot, store_id=base.store_id, history=history)
        except (ValueError, KeyError, json.JSONDecodeError) as exc:
            raise GlobalStop(f'recovery integrity ({unit.unit_id} turn {k}): {exc}') from exc
        if ustate.sha256() != expect_sha:
            raise GlobalStop('user state snapshot differs from the one written: ' + str(snapshot))
        t2 = time.perf_counter_ns()
        memory = C.Memory(native.count, C.B1_BUDGET, vectors=bundle.vectors(unit.store_ref), encoder=encoder,
                          query_vectors=bundle.query_vectors())
        agent = C.CompanionAgent(history, reply, memory, skills=skills, available_skill_ids=unit.available_skill_ids,
                                 policy=unit.policy, recent_turns=unit.recent_turns, view='U0',
                                 control=control if unit.policy == 'state_adaptive' else None,
                                 cutoff_coordinate=unit.cutoff_coordinate, state=ustate, producer=producer)
        t3 = time.perf_counter_ns()
        recovery = dict(executed_by='objects rebuilt from disk for this turn', history_file=str(hpath),
                        history_turns=len(history.turns), history_head=history.head(), state_snapshot=str(snapshot),
                        state_sha256=expect_sha, state_live_turns=ustate.live_turns,
                        timing_ns=dict(history_reload=t1 - t0, state_load=t2 - t1, memory_and_agent_build=t3 - t2,
                                       total=t3 - t0))
        nxt = sdir / f'turn-{k}.json'
        try:
            r = agent.step(query, task_id=unit.task_ids[k], update_state=k < len(unit.turns) - 1, state_path=nxt)
        except (CallExhausted, CapacityExceeded) as exc:
            ledger.add('TURN_FAILED', unit_id=unit.unit_id, turn=k, reason=type(exc).__name__ + ': ' + str(exc),
                       not_executed_turns=list(range(k + 1, len(unit.turns))), **sess.stamp())
            ledger.add('UNIT_FAILED', unit_id=unit.unit_id, history=str(hpath), **sess.stamp())
            return False
        r['trace']['recovery'] = recovery
        r['trace']['state_init'] = dict(snapshot=init_path, state_sha256=init_sha)
        if r['trace']['state_update'] is not None:
            snapshot, expect_sha = nxt, r['trace']['state_update']['state_sha256']
        del agent, history, ustate, memory                               # the next turn starts from disk only
        row = dict(run_id=r['trace']['generator_call']['logical_id'], unit_id=unit.unit_id, family=unit.family,
                   group=unit.group, policy=unit.policy, turn=k, task_id=unit.task_ids[k], owner=unit.owner,
                   constructed=unit.constructed, request_sha256=r['trace']['generator_call']['request_sha256'],
                   model_input_sha256=r['trace']['generator_call']['model_input_sha256'],
                   reply=r['reply'], status='completed', result_kind=result_kind, trace=r['trace'])
        with episodes.open('a') as f:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n'); f.flush()
        ledger.add('TURN_DONE', unit_id=unit.unit_id, turn=k, request_sha256=row['request_sha256'],
                   history_head=r['trace']['history_head'], arm=r['trace']['decision']['arm'],
                   state_sha256=r['trace']['state']['state_sha256'],
                   state_updated_to=(r['trace']['state_update'] or {}).get('state_sha256'),
                   terminal_ns=r['trace']['timing_ns']['terminal_total'], **sess.stamp())
    ledger.add('UNIT_DONE', unit_id=unit.unit_id, history=str(hpath), **sess.stamp())
    return True
