#!/usr/bin/env python3
"""CPU audit of an RC skill release; does not create approval or model requests."""
import argparse
import json
from pathlib import Path

from metacom_pm.need_aware.requirement_centric.contracts import LegalScope
from metacom_pm.need_aware.requirement_centric.providers import SkillProvider


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release', type=Path, required=True)
    parser.add_argument('--permitted-source', action='append', default=[])
    args = parser.parse_args()
    provider = SkillProvider(json.loads(args.release.read_text()))
    scope = LegalScope('cpu-audit', 0, frozenset(args.permitted_source))
    print(json.dumps(dict(protocol='naa-rc-cpu-audit-v1', authorized=False,
                         release_sha256=provider.release_sha256, legal_procedures=len(provider.catalog(scope)),
                         model_calls=0, training_steps=0, formal_tests_opened=0,
                         status='CPU_ONLY_NOT_A_RUN_REQUEST'), sort_keys=True))


if __name__ == '__main__':
    main()
