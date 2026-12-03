#!/usr/bin/env python3
"""A-only CPU census and materialization. Does not import a model backend."""
import argparse
import json
from metacom_pm.need_aware.data.resource_learning import scan, build_packets

if __name__ == '__main__':
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='command',required=True)
    s=sub.add_parser('census');s.add_argument('--source-root',required=True);s.add_argument('--overlay',required=True)
    s.add_argument('--historical-root',required=True);s.add_argument('--out',required=True)
    s=sub.add_parser('packets');s.add_argument('--source-root',required=True);s.add_argument('--census-root',required=True);s.add_argument('--out',required=True)
    s=sub.add_parser('training');s.add_argument('--packet-root',required=True);s.add_argument('--census-root',required=True)
    s.add_argument('--reviews-path',required=True);s.add_argument('--esconv',required=True);s.add_argument('--esconv-splits',required=True)
    s.add_argument('--tokenizer-path',required=True);s.add_argument('--out',required=True)
    s=sub.add_parser('diagnostics');s.add_argument('--packet-root',required=True);s.add_argument('--tokenizer-path',required=True);s.add_argument('--out',required=True)
    s=sub.add_parser('handoff');s.add_argument('--training-root',required=True);s.add_argument('--packet-root',required=True)
    s.add_argument('--census-root',required=True);s.add_argument('--tokenizer-path',required=True);s.add_argument('--out',required=True)
    a=vars(p.parse_args());command=a.pop('command')
    if command in {'training','diagnostics','handoff'}:
        from transformers import AutoTokenizer
        from metacom_pm.need_aware.data.resource_learning_materialize import materialize
        a['tokenizer']=AutoTokenizer.from_pretrained(a.pop('tokenizer_path'),local_files_only=True)
        if command=='handoff':
            from metacom_pm.need_aware.data.resource_learning_handoff import prepare_handoff
            result=prepare_handoff(**a)
        elif command=='diagnostics':
            from metacom_pm.need_aware.data.resource_learning_diagnostics import prepare_diagnostics
            result=prepare_diagnostics(**a)
        else:result=materialize(**a)
    else:
        result=(scan if command=='census' else build_packets)(**a)
    print(json.dumps({k:v for k,v in result.items() if k not in {'train','val','sources'}},indent=2))
