"""Small finite-world GCU mechanism experiments, NOT an NLP model or benchmark.

Actor/event bindings, dependency rules and utilities are explicitly synthetic.
Tests ask what information a mechanism must preserve; no model call or training.
Truth maintenance, minimum-change revision and minimax regret are prior methods.
"""
from itertools import product
import json


def closure(facts, rules):
    """OR over independent proofs, AND within a proof. Recompute least fixed point."""
    result = set(facts)
    while True:
        new = result | {head for body, head in rules if set(body) <= result}
        if new == result:
            return result
        result = new


def revise(old, forced, depends):
    """Exact finite min-Hamming repair with hard implications and frame constraints.

    depends contains (body literals, head literal); literals are (key, bool).
    Affected closure is recomputed until stable. Equal-cost solutions remain plural.
    """
    keys = list(old)
    if not set(forced) <= set(keys):
        raise ValueError('Unknown variable requires an explicit expanded world')
    affected = set(forced)
    while True:
        enlarged = affected | {head[0] for body, head in depends if any(k in affected for k, _ in body)}
        if enlarged == affected:
            break
        affected = enlarged
    feasible = []
    for values in product([False, True], repeat=len(affected)):
        new = dict(old); new.update(zip(sorted(affected), values))
        if any(new[k] != v for k, v in forced.items()):
            continue
        if any(all(new[k] == v for k, v in body) and new[head[0]] != head[1] for body, head in depends):
            continue
        cost = sum(new[k] != old[k] for k in keys if k not in forced)
        feasible.append((cost, new))
    if not feasible:
        return dict(status='conflict_or_incomplete_impact_graph', solutions=[], affected=sorted(affected))
    best = min(cost for cost, _ in feasible)
    return dict(status='resolved' if sum(c == best for c, _ in feasible) == 1 else 'ambiguous',
                cost=best, affected=sorted(affected), solutions=[s for c, s in feasible if c == best])


def robust_regret(worlds, actions, legal, utility):
    feasible = [a for a in actions if all(legal(w, a) for w in worlds)]
    regret = {a: max(max(utility(w, b) for b in actions if legal(w, b)) - utility(w, a)
                     for w in worlds) for a in feasible}
    if not regret:
        return dict(status='no_common_action', actions=[], regrets={})
    value = min(regret.values())
    return dict(status='action_available', worst_regret=value,
                actions=[a for a in feasible if regret[a] == value], regrets=regret)


def experiment():
    # Compound keys keep other actors and historical events out of current writes.
    old = {'user.member.now': True, 'other.member.now': True,
           'user.member.past': True, 'user.access.now': True, 'user.wants_quiet': True}
    rules = [([('user.member.now', False)], ('user.access.now', False))]
    unrelated = revise(old, {'other.member.now': False}, rules)
    assert unrelated['solutions'][0]['user.access.now'] is True
    current = revise(old, {'user.member.now': False}, rules)
    assert current['solutions'][0]['user.access.now'] is False
    assert current['solutions'][0]['user.member.past'] is True
    assert current['solutions'][0]['user.wants_quiet'] is True
    # Historical corrections can change historical state without editing now.
    historical = revise(old, {'user.member.past': False}, rules)
    assert historical['solutions'][0]['user.access.now'] is True
    # Naive descendant deletion fails with alternative justifications.
    proofs = [({'member'}, 'access'), ({'visitor_approved', 'identity_matched'}, 'access')]
    alternate = closure({'visitor_approved', 'identity_matched'}, proofs)
    assert 'access' in alternate
    assert 'access' not in closure({'visitor_approved'}, proofs)
    # Missing edges are an explicit limitation: no proof of preservation correctness.
    missing_graph = revise(old, {'user.member.now': False}, [])
    assert missing_graph['solutions'][0]['user.access.now'] is True
    # Explicitly hard condition independent of inferred preference.
    worlds = [{'released': f, 'goal': g} for f in [False, True] for g in ['impact', 'save']]
    actions = ['small', 'large']
    legal = lambda w, a: a == 'small' or w['released']
    utility = lambda w, a: {'impact': {'small': 4, 'large': 8}, 'save': {'small': 8, 'large': 3}}[w['goal']][a]
    both_unknown = robust_regret(worlds, actions, legal, utility)
    assert both_unknown['actions'] == ['small']  # safe does not establish the user's goal
    granted = robust_regret([w for w in worlds if w['released']], actions, legal, utility)
    known_goal = robust_regret([w for w in worlds if w['released'] and w['goal']=='impact'], actions, legal, utility)
    assert granted['worst_regret'] == 4 and known_goal['actions'] == ['large']
    same_action = robust_regret([w for w in worlds if not w['released']], actions, legal, utility)
    assert same_action['worst_regret'] == 0  # need not settle a latent preference before helping
    # Unknown is not false: no proposal can grant the missing authorization.
    return dict(kind='synthetic_finite_world_mechanism_checks_not_empirical_accuracy',
                selective_actor_update=unrelated, selective_current_update=current,
                historical_only=historical, alternative_proof_preserved=sorted(alternate),
                missing_dependency_counterexample=missing_graph,
                ambiguous_goal_and_permission=both_unknown,
                granted_permission_unknown_goal=granted, granted_permission_known_goal=known_goal,
                unknown_goal_same_feasible_action=same_action,
                nlp_binding_or_calibration_tested=False, new_model_calls=0)


if __name__ == '__main__':
    print(json.dumps(experiment(), ensure_ascii=False, indent=2))
