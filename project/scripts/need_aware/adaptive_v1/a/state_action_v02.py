#!/usr/bin/env python3
"""Compile reviewed private cases and export a fit-only B capability; no inference."""
import argparse
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.state_action_v02 import build, export_b

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('cases','allocation','edges','out','b-out'):
        p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args()
    print(build(a.cases,a.out,a.allocation))
    print(export_b(a.out,a.edges,a.b_out))

if __name__=='__main__': main()
