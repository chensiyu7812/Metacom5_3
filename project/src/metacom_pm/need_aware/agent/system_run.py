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
from ..data import semantic_state_ops as SO
from ..data import state_ops_v2 as S2
from ..data import state_failure as SF
from ..data import valid_state as VS
from ..data.contracts import text_hash
from .system_material import ARM_POLICY, STATE_BANK, STATE_GROUP, position_id, writer_position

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
    decodes = manifest['decode']
    by_kind = manifest.get('decode_by_kind') is True        # state run: control 8 / reply 384 / writer 1536
    # v2 (2026-11-30): the state codec and the ONE common Generator template are bound by the manifest; an older
    # manifest (no codec / template) replays exactly the v1 path.
    codec = 'v2' if (manifest.get('state_mechanism') or {}).get('codec') == S2.VERSION else 'v1'
    template = manifest.get('generator_template', 'v1')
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
        if kind not in decodes:
            raise GlobalStop('no frozen decode for call kind ' + kind)
        decode = decodes[kind]                    # each call kind has exactly one frozen decode; never another's cap

        def call(messages):
            pid = state['pid'](kind) if 'pid' in state else position_id(unit.unit_id, state['turn'], kind)
            ids = native.chat_ids(messages)
            if len(ids) > caps['input_cap'] or len(ids) + decode['max_new_tokens'] > caps['backend_cap']:
                ledger.add('NOT_EVALUABLE', logical_id=pid, unit_id=unit.unit_id, reason='capacity', input_tokens=len(ids),
                           **sess.stamp())
                raise CapacityExceeded('input over the common cap')
            mi = Q.physical_identity(binding['g_id'], messages, ids, decode)
            budget.admit(pid, mi)
            rs = request_identity(pid, mi)
            wire = dict(request_sha256=mi, g_id=binding['g_id'], messages=messages, input_ids=ids, decode=decode)
            if by_kind:
                wire['kind'] = kind
            ev = sess.call(pid, rs, wire, meta=dict(unit_id=unit.unit_id, task_id=unit.task_ids[state['turn']],
                                                     arm=state.get('arm', unit.policy), kind=kind, turn=state['turn'],
                                                     max_new_tokens=decode['max_new_tokens'], parent=state.get('parent')))
            state['parent'] = ev['event_sha256']
            return dict(text=ev['text'], g_id=binding['g_id'], request_sha256=rs, model_input_sha256=mi, logical_id=pid,
                        messages=messages, input_ids=ids, decode=decode,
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
            if unit.policy == STATE_BANK:
                _state_bank(unit, attempt, bundle, out, ledger, sess, generator, native, codec=codec)
                done_units += 1
                continue
            if unit.policy == STATE_GROUP:
                ok = _state_group(unit, attempt, bundle, out, ledger, sess, generator, native, encoder, skills,
                                  episodes, result_kind, codec=codec, template=template)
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
                                     cutoff_coordinate=unit.cutoff_coordinate, template=template)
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



# ------------------------------------------------------------------ joint state experiment (A material_v4, 2026-11-30)
def _jl_append(path, row):
    with Path(path).open('a') as f:
        f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n'); f.flush()


def _load_snapshot(path, expect_sha256):
    state = json.loads(Path(path).read_text())
    VS.verify_snapshot(state)
    if state['snapshot_sha256'] != expect_sha256:
        raise ValueError('snapshot differs from the one the ledger recorded')
    return state


def _writer(unit, pos, call, ledger, sess, prev, *, delivered, records, cutoff, blueprint, phase, out, snap_path, native,
            codec='v1'):
    """One writer position with the A codec and the frozen A failure policy: request built by
    semantic_writer_messages, actual call, host binding (bounded_decoder -> apply_delta); a malformed / invalid /
    over-capacity delta, a failed call or an over-cap request is the atomic failure transition (failure_snapshot:
    last valid snapshot kept, gap recorded, old usable entries no longer asserted as current). No retry by
    semantics, no reference state; the chain and every later position continue."""
    msgs = S2.writer_messages(prev, delivered) if codec == 'v2' else SO.semantic_writer_messages(prev, delivered)
    pos['pid'] = lambda kind: writer_position(blueprint)
    t0 = time.perf_counter_ns()
    out_row, status, failure, error = None, 'completed', None, None
    try:
        out_row = call(msgs)
    except CapacityExceeded:
        status, failure = 'failed', 'input_capacity'
    except CallExhausted:
        status, failure = 'failed', 'call_failed'
    t1 = time.perf_counter_ns()
    rs = out_row['request_sha256'] if out_row else None
    reason, state, norm = failure, None, None
    if status == 'completed' and codec == 'v2':
        try:          # only ordinary model-output errors are caught; trusted integrity / host errors stop the run
            delta, info = S2.decode(out_row['text'], prev, cutoff, rs, delivered, count_tokens=native.count)
            state, norm = VS.apply_delta(prev, delta, records), info['normalization']
        except (S2.ModelParseError, S2.ModelOperationError) as exc:
            reason, error = S2.classify(exc), type(exc).__name__ + ': ' + str(exc)[:300]
            norm = S2.normalize_envelope(out_row['text'])[1]
    elif status == 'completed':
        try:
            delta = SO.bounded_decoder(native.count)(out_row['text'], prev, cutoff, rs, delivered)
            state = VS.apply_delta(prev, delta, records)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            reason, error = SF.classify_failure(exc), type(exc).__name__ + ': ' + str(exc)[:300]
    if reason:
        state = SF.failure_snapshot(prev, delivered, cutoff, rs or 'unexecuted:' + blueprint, reason)
    t2 = time.perf_counter_ns()
    VS.save_snapshot(snap_path, state)
    row = dict(blueprint_id=blueprint, phase=phase, unit_id=unit.unit_id, status=status, failure_reason=failure,
               transition=reason or 'validated_delta', decode_error=error, codec=codec, envelope_normalization=norm,
               output=out_row['text'] if out_row else None, finish_reason=out_row.get('finish_reason') if out_row else None,
               delivered=[{k: r[k] for k in ('source_id', 'order', 'speaker', 'original_text_sha256')} for r in delivered],
               request_sha256=rs, logical_position=writer_position(blueprint), messages=msgs, messages_sha256=digest(msgs),
               wire=_wire_of(out_row), previous_sha256=prev['snapshot_sha256'], snapshot=state, snapshot_path=str(snap_path),
               call={k: out_row.get(k) for k in C.CALL_KEYS if k in out_row and k != 'input_ids'} if out_row else None,
               timing_ns=dict(call_wall=t1 - t0, transition=t2 - t1, persist=time.perf_counter_ns() - t2))
    _jl_append(out / 'writers.private.jsonl', row)
    ledger.add('STATE_WRITER_DONE', unit_id=unit.unit_id, blueprint_id=blueprint, phase=phase, status=status,
               transition=row['transition'], gaps=len(state.get('coverage_gaps', [])),
               snapshot=str(snap_path), snapshot_sha256=state['snapshot_sha256'], **sess.stamp())
    return state, row


def _wire_of(out_row):
    """The actual physical request of a completed call (A delivery check: messages / ids / g_id / decode / hash)."""
    if not out_row:
        return None
    return {k: out_row.get(k) for k in ('messages', 'input_ids', 'g_id', 'decode', 'model_input_sha256')}


def _state_bank(unit, attempt, bundle, out, ledger, sess, generator, native, codec='v1'):
    """Initial construction of one legal history's state, chunk by chunk (A's writer blueprints)."""
    recs = bundle.a_records(unit.store_ref)
    bank = bundle.a_bank(unit.store_ref)
    bps = bundle.a_writer_initial(unit.store_ref)
    sdir = out / 'states' / _safe(unit.unit_id) / f'attempt-{attempt}'
    if sdir.exists():
        raise GlobalStop('state directory already exists: ' + str(sdir))
    ledger.add('UNIT_START', unit_id=unit.unit_id, attempt=attempt, history=None, base_store=unit.store_ref, **sess.stamp())
    if 'seed' in unit.notes:
        # selection v2: the bank starts from a RECORDED old snapshot (hash-bound in the plan, origin checked at
        # manifest time). Used as recorded: no model call, no entry added, no unknown coverage removed.
        state, seed = unit.notes['seed_snapshot'], unit.notes['seed']
        VS.verify_snapshot(state)
        if unit.turns or state['snapshot_sha256'] != seed['snapshot_sha256'] or state['origin'] != 'model_proposal' or \
                (state['owner'], state['history_family']) != (bank['owner'], bank['history_family']):
            raise GlobalStop('seed differs from the plan: ' + unit.unit_id)
        sdir.mkdir(parents=True)
        VS.save_snapshot(sdir / 'seed.json', state)
        _load_snapshot(sdir / 'seed.json', seed['snapshot_sha256'])
        ledger.add('STATE_SEED_LOADED', unit_id=unit.unit_id, store_ref=unit.store_ref, snapshot=str(sdir / 'seed.json'),
                   snapshot_sha256=state['snapshot_sha256'], entries=len(state['entries']),
                   gaps=len(state.get('coverage_gaps', [])), model_calls=0, **sess.stamp())
        ledger.add('STATE_BANK_DONE', unit_id=unit.unit_id, store_ref=unit.store_ref, snapshot=str(sdir / 'seed.json'),
                   snapshot_sha256=state['snapshot_sha256'], chunks=0, seeded=True,
                   gaps=len(state.get('coverage_gaps', [])), **sess.stamp())
        ledger.add('UNIT_DONE', unit_id=unit.unit_id, history=None, **sess.stamp())
        return
    state = VS.empty_state(bank['owner'], bank['history_family'])
    pos = dict(turn=0)
    call = generator(unit, pos, 'writer')
    for k, bid in enumerate(unit.turns):
        bp = bps[k]
        if bp['request_blueprint_id'] != bid or bp['index'] != k or bp['bank_id'] != unit.store_ref:
            raise GlobalStop('writer blueprint differs from the plan: ' + bid)
        delivered = []
        for r in bp['legal_user_records']:
            rec = recs[r['source_id']]
            if rec['speaker'] != 'user' or rec['original_text_sha256'] != r['source_sha256'] or rec['original_text'] != r['text']:
                raise GlobalStop('writer blueprint record differs from the legal history: ' + r['source_id'])
            delivered.append(rec)
        pos['turn'] = k
        state, _ = _writer(unit, pos, call, ledger, sess, state, delivered=delivered, records=recs, cutoff=bp['cutoff'],
                           blueprint=bid, phase='initial_history_construction', out=out, snap_path=sdir / f'c{k}.json',
                           native=native, codec=codec)
    ledger.add('STATE_BANK_DONE', unit_id=unit.unit_id, store_ref=unit.store_ref, snapshot=str(sdir / f'c{len(unit.turns) - 1}.json'),
               snapshot_sha256=state['snapshot_sha256'], chunks=len(unit.turns),
               gaps=len(state.get('coverage_gaps', [])), **sess.stamp())
    ledger.add('UNIT_DONE', unit_id=unit.unit_id, history=None, **sess.stamp())


def _bank_snapshot(ledger, store_ref):
    done = [e for e in ledger.events if e['event'] == 'STATE_BANK_DONE' and e['store_ref'] == store_ref]
    return (done[-1]['snapshot'], done[-1]['snapshot_sha256']) if done else (None, None)


def _live_ids(uid, arm):
    return lambda i: f'{uid}:u{i // 2}' if i % 2 == 0 else f'{uid}:{arm}:a{i // 2}'      # A's legal live source ids


def _state_group(unit, attempt, bundle, out, ledger, sess, generator, native, encoder, skills, episodes, result_kind,
                 codec='v1', template='v1'):
    """All NEW arms of one A unit, turn by turn. Every arm-turn runs on objects rebuilt from disk (history chain,
    state snapshot by the ledger's hash, B1 memory, agent); after all arms answered turn t, ONE shared update writer
    reads the real user message of turn t. A failed arm stops only that arm's later turns."""
    base = bundle.store(unit.store_ref)
    recs = bundle.a_records(unit.store_ref)
    upd = {w['request_blueprint_id']: w for w in bundle.a_writer_updates(unit.unit_id)}
    sdir = out / 'states' / _safe(unit.unit_id) / f'attempt-{attempt}'
    hpaths = {a: out / 'histories' / _safe(f'{unit.unit_id}__{a}') / f'attempt-{attempt}.jsonl' for a in unit.notes['arms']}
    if sdir.exists() or any(p.exists() for p in hpaths.values()):
        raise GlobalStop('state/history snapshot already exists: ' + unit.unit_id)
    for p in hpaths.values():
        p.parent.mkdir(parents=True, exist_ok=True)
    ledger.add('UNIT_START', unit_id=unit.unit_id, attempt=attempt, history=str(sdir), base_store=unit.store_ref, **sess.stamp())
    snap, snap_sha = _bank_snapshot(ledger, unit.store_ref)
    if snap is None:
        raise GlobalStop('bank state missing before its first use: ' + unit.store_ref)
    pos = dict(turn=0)
    reply, control, writer = (generator(unit, pos, k) for k in ('reply', 'control', 'writer'))
    alive, ok = {a: True for a in unit.notes['arms']}, True
    live_users = {}
    for t, query in enumerate(unit.turns):
        pos['turn'] = t
        for arm in unit.notes['arms']:
            cid = unit.notes['cells'][arm][t]
            if not alive[arm]:
                continue
            policy = ARM_POLICY[arm]
            pos.update(arm=arm, pid=lambda kind, arm=arm: f'{unit.unit_id}|{arm}|t{pos["turn"]}|{kind}')
            t0 = time.perf_counter_ns()
            try:
                history = C.History(unit.owner, path=hpaths[arm], base=base, live_id=_live_ids(unit.unit_id, arm))
                if len(history.turns) != 2 * t:
                    raise ValueError('history length differs from the turn')
                t1 = time.perf_counter_ns()
                state = _load_snapshot(snap, snap_sha) if policy in C.STATE_POLICIES else None
            except (ValueError, KeyError, json.JSONDecodeError) as exc:
                raise GlobalStop(f'recovery integrity ({unit.unit_id} {arm} turn {t}): {exc}') from exc
            t2 = time.perf_counter_ns()
            text, failure = None, None
            if state is not None:
                try:
                    text = (S2.render(state, count_tokens=native.count, budget=SO.VISIBLE_BUDGET) if codec == 'v2' else
                            SF.render_with_gaps(state, count_tokens=native.count, budget=SO.VISIBLE_BUDGET))
                except ValueError as exc:            # cannot happen after advance's capacity rule; recorded if it does
                    failure = 'state render: ' + str(exc)
            if failure:                              # the state cannot be delivered within its budget: recorded cell failure
                alive[arm], ok = False, False
                ledger.add('TURN_FAILED', unit_id=unit.unit_id, arm=arm, cell_id=cid, turn=t, reason=failure,
                           not_executed_turns=list(range(t + 1, len(unit.turns))), **sess.stamp())
                del history, state
                continue
            memory = C.Memory(native.count, C.B1_BUDGET, vectors=bundle.vectors(unit.store_ref), encoder=encoder,
                              query_vectors=bundle.query_vectors())
            agent = C.CompanionAgent(history, reply, memory, skills=skills, available_skill_ids=unit.available_skill_ids,
                                     policy=policy, recent_turns=unit.recent_turns, view='U0', control=control,
                                     cutoff_coordinate=unit.cutoff_coordinate, state_text=text,
                                     state_sha256=snap_sha if state is not None else None, template=template)
            t3 = time.perf_counter_ns()
            recovery = dict(executed_by='objects rebuilt from disk for this turn', history_file=str(hpaths[arm]),
                            history_turns=len(history.turns), history_head=history.head(),
                            state_snapshot=str(snap) if state is not None else None,
                            state_sha256=snap_sha if state is not None else None,
                            timing_ns=dict(history_reload=t1 - t0, state_load=t2 - t1, render_memory_agent_build=t3 - t2,
                                           total=t3 - t0))
            try:
                r = agent.step(query, task_id=cid)
            except (CallExhausted, CapacityExceeded) as exc:
                alive[arm], ok = False, False
                ledger.add('TURN_FAILED', unit_id=unit.unit_id, arm=arm, cell_id=cid, turn=t,
                           reason=type(exc).__name__ + ': ' + str(exc),
                           not_executed_turns=list(range(t + 1, len(unit.turns))), **sess.stamp())
                continue
            finally:
                del agent, history, memory, state                       # the next turn starts from disk only
            r['trace']['recovery'] = recovery
            row = dict(run_id=r['trace']['generator_call']['logical_id'], cell_id=cid, unit_id=unit.unit_id, arm=arm,
                       family=unit.family, group=unit.group, policy=policy, turn=t, task_id=unit.unit_id, owner=unit.owner,
                       constructed=unit.constructed, request_sha256=r['trace']['generator_call']['request_sha256'],
                       model_input_sha256=r['trace']['generator_call']['model_input_sha256'], reply=r['reply'],
                       reply_messages=r['messages'], status='completed', result_kind=result_kind, trace=r['trace'])
            _jl_append(episodes, row)
            ledger.add('TURN_DONE', unit_id=unit.unit_id, arm=arm, cell_id=cid, turn=t, request_sha256=row['request_sha256'],
                       history_head=r['trace']['history_head'], action=r['trace']['decision']['arm'],
                       state_sha256=snap_sha if policy in C.STATE_POLICIES else None,
                       terminal_ns=r['trace']['timing_ns']['terminal_total'], **sess.stamp())
        # the shared post-reply update: the real user message of turn t (never a reply, never the next query)
        if t in unit.notes.get('skip_updates', ()):      # pre-declared in the plan (diagnostic subset), never decided here
            continue
        bid = unit.notes['updates'][t]
        bp = upd[bid]
        order = unit.cutoff_coordinate + 2 * t
        if bp['turn'] != t or bp['source_order'] != order or bp['user_sha256'] != text_hash(query):
            raise GlobalStop('update blueprint differs from the plan: ' + bid)
        rec = dict(source_id=f'{unit.unit_id}:u{t}', owner_id=unit.owner, speaker='user', order=order,
                   original_text=query, original_text_sha256=text_hash(query))
        live_users[rec['source_id']] = rec
        prev = _load_snapshot(snap, snap_sha)
        pos['pid'] = lambda kind: writer_position(bid)
        new, _ = _writer(unit, pos, writer, ledger, sess, prev, delivered=[rec], records={**recs, **live_users},
                         cutoff=order + 1, blueprint=bid, phase='post_reply_user_state_update', out=out,
                         snap_path=sdir / f't{t + 1}.json', native=native, codec=codec)
        snap, snap_sha = sdir / f't{t + 1}.json', new['snapshot_sha256']
    ledger.add('UNIT_DONE' if ok else 'UNIT_FAILED', unit_id=unit.unit_id, history=str(sdir), **sess.stamp())
    return ok
