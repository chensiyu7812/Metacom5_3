#!/usr/bin/env python3
import argparse,json
from metacom_pm.need_aware.data.resource_scale_screen import receive,compile_pairs
if __name__=='__main__':
    p=argparse.ArgumentParser();s=p.add_subparsers(dest='command',required=True)
    a=s.add_parser('receive');a.add_argument('--prepared',required=True);a.add_argument('--ledgers',nargs='*',default=[]);a.add_argument('--out',required=True)
    b=s.add_parser('compile')
    for name in ('prepared','retrieval','scores','audit','out'):b.add_argument('--'+name,required=True)
    b.add_argument('--supplements')
    b.add_argument('--pre-screen-audit',required=True)
    b.add_argument('--scope',choices=['all','first500'],default='all')
    args=vars(p.parse_args());cmd=args.pop('command')
    print(json.dumps((receive if cmd=='receive' else compile_pairs)(**args),indent=2))
