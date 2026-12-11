#!/usr/bin/env python3
"""Package reviewed case objects for B's sole compiler; never builds runtime prompts."""
import argparse,json
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import readl
from metacom_pm.need_aware.adaptive_v1_data.role_closure import reviewed_cases,carriers,package

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--pool',type=Path,nargs='+',required=True);p.add_argument('--reviews',type=Path,required=True);p.add_argument('--protected',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--inferred-supported',action='store_true');a=p.parse_args()
 cases=reviewed_cases(sum((readl(p) for p in a.pool),[]),readl(a.reviews))
 protected=set(json.loads(a.protected.read_text()));assert not protected&{c['family_id'] for c in cases}
 rows,disp=carriers(cases,inferred_supported=a.inferred_supported)
 print(json.dumps(package(a.out,cases,rows,disp),indent=2))
if __name__=='__main__':main()
