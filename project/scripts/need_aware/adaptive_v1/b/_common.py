"""Shared helpers for the B CLIs (verify / prepare_run / run / train / replay). CPU-only unless a CLI admits an
approval; importing this module never touches a GPU, model bytes or the network."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[5]
for p in (ROOT / 'project/src', ROOT / 'project/scripts/need_aware'):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
os.environ.setdefault('HF_HUB_OFFLINE', '1')
os.environ.setdefault('TRANSFORMERS_OFFLINE', '1')

from metacom_pm.need_aware.adaptive_v1 import agent as AG  # noqa: E402
from metacom_pm.need_aware.adaptive_v1 import contracts as C  # noqa: E402
from metacom_pm.need_aware.adaptive_v1 import evidence as EV  # noqa: E402
from metacom_pm.need_aware.adaptive_v1 import skills as K  # noqa: E402

INV = '/opt/tokkio-data0/naa/20261127/logs/native/model_inventory.json'
CONFIG = ROOT / 'project/configs/adaptive_v1/model_runtime_v1.json'
A_ONLY_ROLES = ('norm', 'rating', 'eval_private', 'blind_map_a', 'gold')
B_ROLES = ('runtime', 'history_root', 'fit', 'group', 'skills', 'arms', 'family_split', 'state', 'plan', 'sidecar_b')


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, text=True).strip()


def jdump(path, obj):
    return C.write_json(path, obj)


def bundle(bundle_dir):
    """A's sealed bundle manifest -> {name: entry (absolute path)} for roles B may open. A-only roles are listed but
    never opened; a file whose bytes/sha/rows differ refuses the whole bundle."""
    root = Path(bundle_dir)
    man = json.loads((root / 'manifest.json').read_text())
    files, refused = {}, []
    for name, e in man['files'].items():
        role = e.get('role')
        if role in A_ONLY_ROLES:
            refused.append(name); continue
        if role not in B_ROLES:
            raise C.ContractError(f'unknown bundle role {role!r} for {name}')
        p = Path(e['path']) if Path(e['path']).is_absolute() else root / e['path']
        ent = dict(e, path=str(p))
        if role != 'history_root':
            ok = C.verify_files({name: ent})[name]
            if not ok:
                raise C.ContractError('bundle file differs from its manifest entry: ' + name)
        files[name] = ent
    return man, files, refused


def by_role(files, role):
    return {n: e for n, e in files.items() if e['role'] == role}


def counter(kind):
    if kind == 'whitespace':
        return lambda t: len(t.split()), None
    from metacom_pm.need_aware.runtime import models as M
    b = M.bind_inventory(M.MODELS['Qwen35'], INV)
    nt = M.NativeTokenizer(b)
    return nt.count, nt


def library(files):
    sk = by_role(files, 'skills')
    if not sk:
        return None
    cards = []
    for e in sk.values():
        cards += C.read_jsonl(e['path'], key='skill_id')
    return K.CardLibrary(cards)


def contexts(tasks, runtime_root, lib, count, cfg, *, retrieval='bm25', encoder=None, cache=None, identity=None):
    out = {}
    for t in tasks:
        records, meta = EV.resolve(t, runtime_root)
        EV.bind_identity(meta, (identity or {}).get(t.task_id))
        if not meta.get('situation') and not meta.get('dataset'):
            raise C.ContractError('history declares no dataset and no host source identity is bound: ' + t.task_id)
        store = EV.build_store(records, t, meta)
        vectors = None
        if retrieval == 'dense':
            vectors, _ = cache.get_or_build(store, store.units, encoder)
        pool = EV.EvidencePool(store, count, budget=cfg.memory_budget, vectors=vectors,
                               encoder=encoder if retrieval == 'dense' else None, meta=meta)
        # host identity of the visible turns (F01/F02): the verified visible tail records carry their real source id
        # and native order; without that verification the turns stay unidentified (order unknown, never invented)
        rec_of = {r.source_id: r for r in records}
        recent_ids = ([dict(source_id=i, order=rec_of[i].order) for i in meta['visible_ids']]
                      if meta.get('visible_ids') and all(i in rec_of for i in meta['visible_ids']) else None)
        out[t.task_id] = AG.Context(task_id=t.task_id, owner_id=t.owner_id, query=t.user_query, recent=t.recent(),
                                    recent_ids=recent_ids, max_pre_calls=t.budget.get('max_pre_calls', 2),
                                    situation=store.situation, count_tokens=count, store=store, pool=pool, meta=meta,
                                    library=lib, scope=t.scope, available_skill_ids=t.catalog.get('skill_ids'),
                                    max_level=t.max_level, observation_sha=t.observation_sha,
                                    max_expansions=t.budget['max_evidence_expansions'])
    return out


def mock_binding():
    dec = dict(do_sample=False, num_beams=1, seed=0, enable_thinking=False, max_new_tokens=1024, eos_token_id=[0],
               pad_token_id=0, repetition_penalty=1.0, suppress_tokens=[])
    return dict(label='MOCK', model_id='mock', g_id='mock-g', decode=dec)


def real_binding(label='Qwen35', adapter_identity=None):
    from dataclasses import asdict
    from metacom_pm.need_aware.runtime import models as M
    spec = M.bind_inventory(M.MODELS[label], INV)
    dec = spec.decode()
    if adapter_identity:
        ident = json.loads(Path(adapter_identity).read_text())
        return M.adapted_binding(spec, ident, dec), spec
    return dict(asdict(spec), g_id=spec.g_id, decode=dec), spec


def decode_for(binding):
    def f(kind, n):
        d = dict(binding['decode'])
        d['max_new_tokens'] = min(int(n), binding['decode']['max_new_tokens'])
        return d
    return f
