"""Bounded in-turn acquisition MDP (METHOD s6) over SEALED terminal outcomes -- an offline bandit/MDP, not long-term RL.

state  = (visible features x, acquired {M, K, X}, steps, remaining budget)
action = STOP | GET_M | GET_K | EXPAND (needs M, once) | CLARIFY (terminal); at most 3 acquisitions
reward = terminal only: Q(terminal) - lam * C(terminal), from real, sealed, blind-scored candidates of THAT terminal
         configuration (same G/state/prompt identity). A terminal without a sealed outcome is UNREACHABLE (masked):
         unknown is never scored 0 and never invented.
Policies compared on the same terminal table: fixed terminal, greedy, DP oracle (upper bound, sees the table),
behaviour cloning of the DP action from visible features, small PPO (rl1v3 gae/update reused), seeds 17/23/42.
If the DP oracle has no material headroom over the best fixed terminal, the report says so and the simple policy is
kept; RL success is never claimed from this environment.

Two mask regimes (12-10):
  sealed    (terminals=None, legacy) actions are masked by which terminals of THIS instance happen to have a sealed
            outcome -- hindsight information a deployed policy does not have; kept only to reproduce earlier results.
  declared  (terminals=<one fixed set>) the action space is a design decision shared by every instance; masks use
            only that set + visible resource availability (has_memory / has_skill). An instance missing a sealed
            outcome for a declared, visibly reachable terminal is INCOMPLETE and excluded (counted), never scored 0.
DP and greedy read the sealed outcome table: hindsight ceilings, never deployable policies. Observations carry what an
acquisition actually returned only if the instance provides `evidence` (visible at acquisition time, e.g. records
delivered / top retrieval score / skill vs NONE); without it the MDP is open-loop in the acquired content and the
report says so (evidence_features=False).
"""
from __future__ import annotations

from dataclasses import dataclass
import itertools

ACTIONS = ('STOP', 'GET_M', 'GET_K', 'EXPAND', 'CLARIFY')
MAX_ACQ = 3
SEEDS = (17, 23, 42)


def terminal_key(acq):
    return '+'.join(x for x in ('M', 'K', 'X') if x in acq) or 'NONE'


@dataclass(frozen=True)
class Instance:
    task_id: str
    family_id: str
    x: tuple                    # visible features (router.features)
    outcomes: dict              # terminal key ('NONE','M','K','M+K','M+X','M+K+X','CLARIFY') -> dict(Q, C)
    has_memory: bool = True
    has_skill: bool = True
    evidence: dict = None       # optional {'M'|'K'|'X': tuple of EVIDENCE_DIM floats visible right after that GET}


EVIDENCE_DIM = 3


def complete(inst, terminals):
    """Every declared terminal this instance can visibly reach has a sealed outcome."""
    need = [k for k in terminals if (('M' not in k or inst.has_memory) and ('K' not in k or inst.has_skill))]
    return all(k in inst.outcomes for k in need)


class AcqEnv:
    def __init__(self, inst, *, lam=0.0, terminals=None):
        self.i, self.lam = inst, lam
        self.terminals = None if terminals is None else frozenset(terminals)
        if self.terminals is not None and not complete(inst, self.terminals):
            raise ValueError('instance has no sealed outcome for a declared reachable terminal: ' + inst.task_id)

    def _avail(self):
        return self.i.outcomes if self.terminals is None else self.terminals

    def reset(self):
        return (frozenset(), 0)

    def mask(self, s):
        acq, steps = s
        o = self._avail()
        can_more = len(acq) < MAX_ACQ
        reach = lambda nxt: any(k in o for k in self._reachable_terminals(nxt))
        m = [terminal_key(acq) in o]
        m.append(can_more and 'M' not in acq and self.i.has_memory and reach(acq | {'M'}))
        m.append(can_more and 'K' not in acq and self.i.has_skill and reach(acq | {'K'}))
        m.append(can_more and 'M' in acq and 'X' not in acq and reach(acq | {'X'}))
        m.append(not acq and 'CLARIFY' in o)
        return tuple(m)

    def _reachable_terminals(self, acq):
        out = {terminal_key(acq)}
        rest = [x for x in ('M', 'K', 'X') if x not in acq]
        for r in range(1, len(rest) + 1):
            for extra in itertools.combinations(rest, r):
                full = set(acq) | set(extra)
                if 'X' in full and 'M' not in full or len(full) > MAX_ACQ:
                    continue
                out.add(terminal_key(full))
        return out

    def reward(self, key):
        o = self.i.outcomes[key]
        return o['Q'] - self.lam * o['C']

    def step(self, s, action):
        acq, steps = s
        a = ACTIONS.index(action) if isinstance(action, str) else action
        if not self.mask(s)[a]:
            raise ValueError('illegal action ' + ACTIONS[a])
        if a == 0:
            return s, self.reward(terminal_key(acq)), True, dict(terminal=terminal_key(acq))
        if a == 4:
            return s, self.reward('CLARIFY'), True, dict(terminal='CLARIFY')
        nxt = (acq | {('M', 'K', 'X')[a - 1]}, steps + 1)
        return nxt, 0.0, False, {}

    def observe(self, s):
        acq, steps = s
        obs = list(self.i.x) + [float('M' in acq), float('K' in acq), float('X' in acq), float(steps) / MAX_ACQ]
        if self.i.evidence is not None:            # what the GET returned, only once it was acquired
            for k in ('M', 'K', 'X'):
                v = tuple(self.i.evidence.get(k, ())) if k in acq else ()
                obs += list(v) + [0.0] * (EVIDENCE_DIM - len(v))
        return obs


def dp(env):
    """Exact backward induction over the (tiny) reachable state graph -> (value, policy dict state->action)."""
    memo, pol = {}, {}

    def v(s):
        if s in memo:
            return memo[s]
        best, arg = None, None
        for a, ok in enumerate(env.mask(s)):
            if not ok:
                continue
            nxt, r, done, _ = env.step(s, a)
            val = r if done else v(nxt)
            if best is None or val > best + 1e-12:
                best, arg = val, a
        memo[s], pol[s] = best, arg
        return best
    return v(env.reset()), pol


def rollout(env, choose):
    s, total, path = env.reset(), 0.0, []
    for _ in range(MAX_ACQ + 2):
        a = choose(env, s)
        path.append(ACTIONS[a])
        s, r, done, info = env.step(s, a)
        total += r
        if done:
            return dict(ret=total, actions=path, terminal=info['terminal'])
    raise RuntimeError('episode did not terminate')


def fixed_policy(key):
    """Go straight to one terminal configuration if it is reachable, else STOP at the first legal point."""
    want = set() if key == 'NONE' else set(key.split('+')) if key != 'CLARIFY' else None

    def choose(env, s):
        m = env.mask(s)
        if want is None:
            return 4 if m[4] else 0
        acq = s[0]
        for x, a in (('M', 1), ('K', 2), ('X', 3)):
            if x in want and x not in acq and m[a]:
                return a
        return 0 if m[0] else next(i for i, ok in enumerate(m) if ok)
    return choose


def greedy_policy(env, s):
    """One-step lookahead on the sealed table: STOP now vs the best immediately reachable terminal."""
    m = env.mask(s)
    best, arg = None, None
    for a, ok in enumerate(m):
        if not ok:
            continue
        nxt, r, done, _ = env.step(s, a)
        val = r if done else (env.reward(terminal_key(nxt[0])) if terminal_key(nxt[0]) in env.i.outcomes else -1e9)
        if best is None or val > best:
            best, arg = val, a
    return arg


def oracle_headroom(instances, *, lam=0.0, terminals=None):
    """Mean DP value (hindsight ceiling) vs the best single fixed terminal (over instances where it is reachable)."""
    dps = [dp(AcqEnv(i, lam=lam, terminals=terminals))[0] for i in instances]
    keys = sorted(terminals) if terminals is not None else sorted({k for i in instances for k in i.outcomes})
    fixed = {}
    for k in keys:
        vals = [rollout(AcqEnv(i, lam=lam, terminals=terminals), fixed_policy(k))['ret'] for i in instances]
        fixed[k] = sum(vals) / len(vals)
    best_fixed = max(fixed.items(), key=lambda kv: kv[1])
    return dict(dp_mean=sum(dps) / len(dps), fixed_means=fixed, best_fixed=best_fixed[0],
                headroom=sum(dps) / len(dps) - best_fixed[1], instances=len(instances))


# ------------------------------------------------------------------ behaviour cloning of the DP action
def bc_dataset(instances, *, lam=0.0, terminals=None):
    X, Y, M, fams = [], [], [], []
    for inst in instances:
        env = AcqEnv(inst, lam=lam, terminals=terminals)
        _, pol = dp(env)
        s = env.reset()
        while True:
            a = pol[s]
            X.append(env.observe(s)); Y.append(a); M.append(env.mask(s)); fams.append(inst.family_id)
            s, _, done, _ = env.step(s, a)
            if done:
                break
    return X, Y, M, fams


def train_bc(instances, *, seed=17, lam=0.0, epochs=300, lr=0.05, terminals=None):
    import torch
    from ...rl1v3.policies.mlp import masked_logits
    X, Y, M, _ = bc_dataset(instances, lam=lam, terminals=terminals)
    torch.manual_seed(seed)
    Xt, Yt, Mt = torch.tensor(X, dtype=torch.float32), torch.tensor(Y), torch.tensor(M)
    net = torch.nn.Sequential(torch.nn.Linear(Xt.shape[1], 32), torch.nn.Tanh(), torch.nn.Linear(32, len(ACTIONS)))
    opt = torch.optim.Adam(net.parameters(), lr=lr)
    for _ in range(epochs):
        opt.zero_grad()
        loss = torch.nn.functional.cross_entropy(masked_logits(net(Xt), Mt), Yt)
        loss.backward(); opt.step()

    def choose(env, s):
        with torch.no_grad():
            lg = masked_logits(net(torch.tensor([env.observe(s)], dtype=torch.float32)), torch.tensor([env.mask(s)]))
        return int(lg.argmax(-1))
    return choose, dict(rows=len(X), final_loss=float(loss), seed=seed)


# ------------------------------------------------------------------ small PPO (rl1v3 gae / update reused)
class _AC:
    def __init__(self, obs_dim, seed):
        import torch
        from ...rl1v3.policies.mlp import masked_logits
        torch.manual_seed(seed)
        self.masked = masked_logits
        self.actor = torch.nn.Sequential(torch.nn.Linear(obs_dim, 64), torch.nn.Tanh(), torch.nn.Linear(64, len(ACTIONS)))
        self.critic = torch.nn.Sequential(torch.nn.Linear(obs_dim, 64), torch.nn.Tanh(), torch.nn.Linear(64, 1))

    def parameters(self):
        return list(self.actor.parameters()) + list(self.critic.parameters())

    def dist(self, x, mask):
        import torch
        return torch.distributions.Categorical(logits=self.masked(self.actor(x), mask))

    def value(self, x):
        return self.critic(x).squeeze(-1)


def train_ppo(instances, *, seed=17, lam=0.0, rounds=60, episodes_per_round=64, lr=3e-3, terminals=None):
    import numpy as np
    import torch
    from ...rl1v3.train.ppo import PPOConfig, update
    rng = np.random.default_rng(seed)
    gen = torch.Generator().manual_seed(seed)
    probe = AcqEnv(instances[0], lam=lam, terminals=terminals)
    ac = _AC(len(probe.observe(probe.reset())), seed)
    cfg = PPOConfig(rounds=rounds, epochs=4, minibatch=64, lr=lr, gamma=1.0, gae_lambda=0.95, ent_coef=0.01)
    opt = torch.optim.Adam(ac.parameters(), lr=lr)
    log = []
    for rnd in range(rounds):
        episodes = []
        for _ in range(episodes_per_round):
            env = AcqEnv(instances[int(rng.integers(len(instances)))], lam=lam, terminals=terminals)
            s, traj = env.reset(), []
            while True:
                x = torch.tensor([env.observe(s)], dtype=torch.float32)
                m = torch.tensor([env.mask(s)])
                with torch.no_grad():
                    d = ac.dist(x, m)
                    a = torch.multinomial(d.probs, 1, generator=gen).squeeze(-1)
                    lp, v = d.log_prob(a), ac.value(x)
                s2, r, done, _ = env.step(s, int(a))
                traj.append((x[0], m[0], int(a), float(lp), float(v), r))
                s = s2
                if done:
                    break
            episodes.append(traj)
        st = update(ac, opt, episodes, cfg, gen)
        log.append(dict(round=rnd + 1, mean_return=float(np.mean([sum(t[5] for t in ep) for ep in episodes])), **st))

    def choose(env, s):
        with torch.no_grad():
            d = ac.dist(torch.tensor([env.observe(s)], dtype=torch.float32), torch.tensor([env.mask(s)]))
        return int(d.probs.argmax(-1))
    return choose, dict(rounds=rounds, seed=seed, final=log[-1], log=log)


def common_terminals(instances):
    """One declared action space: terminals sealed for every instance that can visibly reach them."""
    keys = sorted({k for i in instances for k in i.outcomes})
    return [k for k in keys if all(k in i.outcomes for i in instances
                                   if ('M' not in k or i.has_memory) and ('K' not in k or i.has_skill))]


def compare(train, test, *, lam=0.0, seeds=SEEDS, ppo_rounds=60, terminals='common'):
    """Same terminal table for every policy. Returns mean test return per policy (seeded ones per seed).
    terminals='common' (default): declared action space = common_terminals(train + test); incomplete instances are
    excluded and counted. terminals=None: legacy sealed masks (hindsight availability; reproduction only)."""
    if terminals == 'common':
        terminals = common_terminals(train + test)
    excluded = {}
    if terminals is not None:
        for name, xs in (('train', train), ('test', test)):
            keep = [i for i in xs if complete(i, terminals)]
            excluded[name] = len(xs) - len(keep)
        train = [i for i in train if complete(i, terminals)]
        test = [i for i in test if complete(i, terminals)]
    if not train or not test:
        raise ValueError('no complete instances under the declared terminals')
    mk = lambda i: AcqEnv(i, lam=lam, terminals=terminals)
    ev = lambda choose: sum(rollout(mk(i), choose)['ret'] for i in test) / len(test)
    keys = sorted(terminals) if terminals is not None else sorted({k for i in train + test for k in i.outcomes})
    evid = {i.evidence is not None for i in train + test}
    if len(evid) > 1:
        raise ValueError('evidence features on some instances only')
    out = dict(fixed={k: ev(fixed_policy(k)) for k in keys}, greedy=ev(greedy_policy),
               dp_oracle=sum(dp(mk(i))[0] for i in test) / len(test), bc={}, ppo={},
               masks='sealed (hindsight availability)' if terminals is None else 'declared',
               terminals=keys, excluded_incomplete=excluded, evidence_features=evid.pop(),
               n=dict(train=len(train), test=len(test)),
               hindsight=dict(dp_oracle='ceiling: reads the sealed outcome table', greedy='reads the sealed table'),
               deployable=['fixed', 'bc', 'ppo'])
    for sd in seeds:
        bc, _ = train_bc(train, seed=sd, lam=lam, terminals=terminals)
        out['bc'][sd] = ev(bc)
        pp, _ = train_ppo(train, seed=sd, lam=lam, rounds=ppo_rounds, terminals=terminals)
        out['ppo'][sd] = ev(pp)
    out['headroom_train'] = oracle_headroom(train, lam=lam, terminals=terminals)
    return out
