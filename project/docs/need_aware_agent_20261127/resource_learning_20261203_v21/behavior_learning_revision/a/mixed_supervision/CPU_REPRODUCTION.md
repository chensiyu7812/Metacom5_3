# CPU reproduction and subsequent human admission

This package has no generation/training command. Keep PR69, the PR72 results and
all frozen B files unchanged. The prepared release is sealed; reproduce into a
new sibling directory, never overwrite it.

Use the existing local Python environment
`/home/tokkio/miniconda3/envs/distress_build/bin/python`, with
`PYTHONNOUSERSITE=1`, `PYTHONDONTWRITEBYTECODE=1`, `CUDA_VISIBLE_DEVICES=''`,
`HF_HUB_OFFLINE=1`, and `TRANSFORMERS_OFFLINE=1`. No installation or download is
needed. Tokenizer files are checked in `NATIVE_TOKENIZER_IDENTITY.json`; weights
are not loaded.

Export `project/src` from commit
`5e4d0b38ae4eba346eb0b291203687c277ca2799` to an isolated CPU snapshot directory
using `git archive`. The compiler checks its five relevant renderer/encoder
files against that exact git object before import. It does not import from or
write caches into the live frozen B worktree.

The new output directory needs the following **private authored inputs**, copied
from the sealed release: `PR72_CANDIDATE_RECHECK25.private.jsonl`,
`BASELINE_PRESERVATION.json`, `RESTORED_ATOM_DECISIONS.private.jsonl`,
`LABEL_DISPUTES.private.jsonl`, `SOURCE_STATE_BEHAVIOR32.private.jsonl`,
`MINIMAL_REVISIONS8.private.jsonl`, `NEW_MEMCALIB_ANNOTATIONS28.private.json`,
`NEW_ESCONV_ANNOTATIONS16.private.json`, `MEMCALIB_DESIGN_POOL.private.jsonl`,
`ESCONV_DESIGN_POOL.private.jsonl`, `NEW_IMPLICIT_FIT_WORLDS12.private.json`, and
`NEW_IMPLICIT_DEV_WORLDS12.private.json`. These are explicit source reviews and
bounded scenario designs; the compiler does not infer their semantics from
keywords or call a judge.

Run `project/scripts/need_aware/mixed_supervision_prepare.py` with:

- `--inputs` pointing to the existing `behavior_learning_revision/a` directory;
- `--out` pointing to the new sibling output directory;
- `--runtime-root` pointing to the isolated snapshot root containing `project/src`.

Then run `mixed_supervision_validate.py --root <new-output>`. The recorded
reproduction compared 13 core outputs, including actual fit, requests, runtime,
reference, source delta, both current review pages and summary, byte for byte.
`SOURCE_COPY_VALIDATION.json` separately binds the selected existing records to
their original train-pool files. The dataset includes no official-test content.

The current review pages deliberately distinguish AI pre-review, actual human
judgment and pending. `.initial` files preserve the first presented page before
the additional county/country issue was noticed. They are not silently treated
as the current review packet.

Only after the researcher supplies actual judgments, use
`mixed_admit_human.py --preparation <sealed-release> --human-review <actual-export>
--out <new-version>`. It rejects a wrong packet or output hash, missing edit time,
an accepted negative without a concrete error reason, and duplicate accepted
versions of one view. No pending target is admitted. This writes a new fit and
review receipt; it does not modify the seal or authorize execution. B must
revalidate native lengths, source isolation, actual mixture and frozen step
configuration for the newly admitted fit before submitting a concrete joint run
application. The identity checks bind content; they are not cryptographic proof
that a person performed the review.

Local guard tests:

```bash
PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s project/tests -p test_rl1_mixed_admission.py -v
```

Six tests passed. Their synthetic test judgments are not researcher judgments
and were never written into the actual fit. The offline Chromium checks also
clear all test-only browser decisions and leave actual human admissions at zero.
