#!/usr/bin/env python3
"""Finite counterexamples to overbroad interpretations; no model/data fitting."""
import argparse
import json
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import put


def checks():
    # Four distinct, nonempty acceptable sets; equal marginal action probabilities.
    sets=[{0},{1,2},{1},{0,2}]
    q1=[.5,.5,0,0]; q2=[0,0,.5,.5]
    marginal=lambda q:[sum(v*int(a in s) for v,s in zip(q,sets)) for a in range(3)]
    m1,m2=marginal(q1),marginal(q2)
    assert q1!=q2 and m1==m2
    # A single question returning no information cannot attain perfect-information value.
    current_accuracy=.5; perfect_accuracy=1.; after_uninformative_question=.5; cost=.1
    evpi=perfect_accuracy-current_accuracy
    evsi=after_uninformative_question-current_accuracy
    assert evpi>cost and evsi<cost
    # Two single-field changes can cancel. Neither a max nor sum is a general lower bound.
    decision=lambda x,y:x^y
    base=decision(0,0)
    single=[int(decision(1,0)!=base),int(decision(0,1)!=base)]
    joint=int(decision(1,1)!=base)
    assert max(single)>joint
    # An arbitrarily small weighted hinge value can have a large parameter gradient.
    epsilon=1e-4; scale=1e8
    hinge_value=epsilon; hinge_gradient=epsilon*scale
    base_value=1.; base_gradient=-2.
    assert hinge_value/base_value<.001 and abs(hinge_gradient)>abs(base_gradient)
    return dict(status='CPU_FINITE_SCOPE_COUNTEREXAMPLES_NOT_NAC_EFFECTS',model_calls=0,
        quotient_marginals=dict(distinct_nonempty_sets=[sorted(s) for s in sets],Q1=q1,Q2=q2,
             marginal1=m1,marginal2=m2,meaning='Same quotient distribution implies same action marginals; converse/quotient identifiability needs extra rank or observation assumptions.'),
        clarification=dict(EVPI=evpi,EVSI_uninformative_question=evsi,cost=cost,
             meaning='EVPI is an upper bound on question value. It does not establish the optimality of a real clarify_one action.'),
        field_interaction=dict(single_changes=single,joint_change=joint,
             meaning='Interactions can amplify or cancel; single-field importance is not a universal lower bound.'),
        loss_vs_gradient=dict(weighted_hinge_loss=hinge_value,base_loss=base_value,
             weighted_hinge_gradient=hinge_gradient,base_gradient=base_gradient,
             local_functions='base=(theta-1)^2; small=epsilon*relu(scale*theta+1), evaluated at theta=0',
             meaning='Small summed loss share does not bound gradient contribution or causal influence on training.'),
        additional_qualifications=['Strict propriety with observation weights needs positive weight at the observation for unique conditional minimizer.',
             'Equal gradients in probability coordinates do not guarantee invariance under arbitrary shared parameterization or learned acceptability.',
             'These counterexamples restrict interpretation; they do not falsify the narrower valid statements in B proofs.'])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();r=checks();put(a.out,r);print(json.dumps(r))
