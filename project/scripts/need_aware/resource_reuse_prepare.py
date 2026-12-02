#!/usr/bin/env python3
"""Source-backed CPU preparation; never runs a model or installs dependencies."""
import argparse,json
from metacom_pm.need_aware.data.resource_reuse import prepare
p=argparse.ArgumentParser()
for key in ('old-root','source-root','memcalib','prefeval','prefeval-audit','tokenizer-path','legacy-replies-path','out'):p.add_argument('--'+key,required=True)
a=vars(p.parse_args());summary=prepare(**{k.replace('-','_'):v for k,v in a.items()})
print(json.dumps(summary,ensure_ascii=False,indent=2))
