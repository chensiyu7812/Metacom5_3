"""The actual renderer must preserve bound L3 support with historical IDs."""
import ast
import collections
import copy
from pathlib import Path
from types import SimpleNamespace
import pytest


def renderer():
    source=Path(__file__).resolve().parents[1]/'scripts/need_aware/resource_learning_run.py'
    node=next(n for n in ast.parse(source.read_text()).body if isinstance(n,ast.FunctionDef) and n.name=='render_fit_rows')
    scope=dict(Counter=collections.Counter,deploy_counter=lambda:None,T=SimpleNamespace(ContractError=ValueError))
    exec(compile(ast.Module(body=[node],type_ignores=[]),str(source),'exec'),scope)
    return scope['render_fit_rows']


def test_bound_support_historical_id_keeps_exact_bytes():
    row=dict(example_id='TEST',task_id='historical-id',mode='support',source_type='L3',messages=[dict(role='user',content='TEST full source')],chosen='TEST target')
    before=copy.deepcopy(row)
    assert renderer()([row],None,None)=={'as_given':1}
    assert row==before


def test_support_still_requires_messages():
    with pytest.raises(ValueError,match='neither'):
        renderer()([dict(example_id='TEST',task_id='historical-id',mode='support',source_type='L3')],None,None)


@pytest.mark.parametrize('mode,source_type',[('natural','L3'),('support','L1')])
def test_other_task_rows_still_require_runtime_source(mode,source_type):
    with pytest.raises(KeyError):
        renderer()([dict(example_id='TEST',task_id='historical-id',mode=mode,source_type=source_type,messages=[])],None,None)
