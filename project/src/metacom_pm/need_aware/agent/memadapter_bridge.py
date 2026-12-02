"""Same-evidence comparison with the official MemAdapter (arXiv 2610.05162; DEEP-JLU/MemAdapter @ 6b517dc9).

MemAdapter is a training-free, post-retrieval, three-call prompting method: (1) counterfactual boundary induction over
the retrieved memories, (2) context-aware reflection -> per-memory use instructions, (3) memory-use-guided generation.
Its own protocol freezes ONE retrieval record per cell and gives every compared method the same memories (README).

Reuse, not re-implementation: prompts, prompt splitting/rendering, memory normalisation, JSON parsing and the stage
validators are imported from a pinned private checkout (the repository declares no licence, so it is never vendored
into this repository). Only the model call differs: our G0 (Qwen35 bf16, greedy, thinking off) through the unchanged
NAA runner instead of their 4-bit NF4 Qwen3-8B client (bitsandbytes is not installed here). Greedy decoding is
deterministic, so their 3-attempt JSON retry would repeat the same output: one attempt per stage; a stage-1/2 parse or
validation failure is a method failure, recorded and counted, never repaired.

Memories = complete original turns of the frozen bundle, rendered exactly like reader.record_line minus the H-ref.
The final answer stays on the 64-token short-MCQ protocol: options + A's short instruction are part of CURRENT_QUERY.
The official 'stage3-only' ablation cannot run: its prompt file stage3_only_direct_generation.txt is absent at 6b517dc9.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

from ..data import short_protocol as SP
from ..data.prompts import RECALL_SUFFIX
from ..memory import reader as R

PINNED_COMMIT = '6b517dc90d4c7e0ebc4d2305684d45051f792cc9'
PINNED_FILES = {   # sha256 of the files this bridge imports (checked before import)
    'methods/memadapter/memadapter.py':
        '0496afc01e4e28f8d2c3934839f6db6b28fa784018b5505a4ac6024fb5668d27',
    'methods/memadapter/prompts/01_counterfactual_induction_method_aligned.txt':
        '294e4d7ce560ad1380f094e5da0229e9dd167872c7b9647f56881c9bd513c6fc',
    'methods/memadapter/prompts/02_context_aware_reflection_method_aligned.txt':
        'e1c73ac18b83b613a01f6ab9ceae397b7668e32f3d264f31aae0e79aa3f251ab',
    'methods/memadapter/prompts/03_memory_use_guided_generation.txt':
        'd8600943f8c03190e01beb3d8230f349eed67a2413713823a073e3fafa2da96b',
}
STAGE1_PROMPT = '01_counterfactual_induction_method_aligned.txt'
STAGE2_PROMPT = '02_context_aware_reflection_method_aligned.txt'
STAGE3_PROMPT = '03_memory_use_guided_generation.txt'
JSON_STAGE_MAX_NEW_TOKENS = 4096          # the official setting (README: maximum output length 4,096)
BRIDGE_VERSION = 'naa-memadapter-bridge-v1'


class StageFailure(ValueError):
    """A stage output that the official parser/validator rejects: a method failure, never repaired."""


def file_digests(root):
    root = Path(root)
    return {k: hashlib.sha256((root / k).read_bytes()).hexdigest() for k in PINNED_FILES}


def load(root, expected=PINNED_FILES):
    """Import the pinned memadapter.py (stdlib-only module) after checking every imported file's sha256."""
    root = Path(root)
    got = file_digests(root)
    if got != expected:
        raise ValueError('MemAdapter checkout differs from the pinned file digests')
    spec = importlib.util.spec_from_file_location('memadapter_pinned', root / 'methods/memadapter/memadapter.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod._naa_digests = got
    return mod


def memories(units):
    """Frozen bundle units -> official memory records (chronological; ids H1..Hn as in our rendering)."""
    out = []
    for i, u in enumerate(units):
        line = R.record_line(f'H{i + 1}', u)
        out.append(dict(memory_id=f'H{i + 1}', memory_text=line.split('] ', 1)[1]))
    return out


def current_query(task):
    """Request + recall suffix + the short-MCQ instruction (same words as the WP3 final user turn, no evidence)."""
    return 'Current request from the user:\n' + task.user_query + RECALL_SUFFIX + '\n\n' + SP.instruction(task.options)


def topk_units(supply_record, store, k):
    """The first k distinct units reached through the stored S0 window order (E0's own ranking), then chronological.
    Same frozen record for every compared arm."""
    by = {u.order: u for u in store.units}
    seen, picked = set(), []
    for c in supply_record['candidates']:
        for o in range(c['lo'], c['hi'] + 1):
            if o in by and o not in seen:
                seen.add(o); picked.append(by[o])
                if len(picked) == k:
                    return sorted(picked, key=lambda u: u.order)
    return sorted(picked, key=lambda u: u.order)


def _messages(system, user):
    return [dict(role='system', content=system), dict(role='user', content=user)]


def stage1(ma, mems):
    system, template = ma.load_prompt_parts(STAGE1_PROMPT)
    return _messages(system, ma.render_prompt(template, {'RETRIEVED_MEMORIES': ma.build_stage1_input(mems)}))


def parse_stage(ma, raw, mems, stage):
    try:
        parsed = ma.parse_json_response(raw, stage=stage)
        (ma.validate_stage1 if stage == 'Stage 1' else ma.validate_stage2)(parsed, mems)
    except (ValueError, TypeError) as exc:
        raise StageFailure(f'{stage}: {exc}') from exc
    return parsed


def stage2(ma, query, mems, stage1_raw):
    cards = parse_stage(ma, stage1_raw, mems, 'Stage 1')
    system, template = ma.load_prompt_parts(STAGE2_PROMPT)
    return _messages(system, ma.render_prompt(template, ma.build_stage2_input(
        current_query=query, memories=mems, boundary_cards=cards)))


def stage3(ma, query, mems, stage2_raw):
    instructions = parse_stage(ma, stage2_raw, mems, 'Stage 2')
    system, template = ma.load_prompt_parts(STAGE3_PROMPT)
    return _messages(system, ma.render_prompt(template, ma.build_stage3_input(
        current_query=query, memories=mems, use_instructions=instructions)))


def identity(ma):
    return dict(version=BRIDGE_VERSION, commit=PINNED_COMMIT, files=getattr(ma, '_naa_digests', None),
                stage_json_max_new_tokens=JSON_STAGE_MAX_NEW_TOKENS, attempts_per_stage=1,
                backbone='NAA G0 (Qwen35 bf16 greedy, thinking off); official setting was 4-bit NF4 Qwen3-8B')


def dumps(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True)
