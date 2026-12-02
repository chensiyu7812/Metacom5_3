#!/usr/bin/env python3
"""Account for measured shared calls vs standalone-method call attribution.

Standalone rows are not independently measured wall time and do not predict a rerun.
"""
import csv,json,sys
from pathlib import Path
R=Path(__file__).resolve().parent;O=Path(sys.argv[1]) if len(sys.argv)>1 else R/'tables';O.mkdir(parents=True,exist_ok=True)
read=lambda n:list(csv.DictReader((R/'data'/n).open()))
physical=read('physical_calls.csv');logical=read('logical_calls.csv')
assert len(physical)==220 and len(logical)==240
by={r['logical_id']:r for r in physical};assert len(by)==220
def aggregate(label,rs,scope):
 return dict(label=label,scope=scope,calls=len(rs),input_tokens=sum(int(r['input_tokens']) for r in rs),output_tokens=sum(int(r['output_tokens']) for r in rs),generation_s=sum(int(r['generation_ns']) for r in rs)/1e9,length_stops=sum(r['finish_reason']=='length' for r in rs))
shared=[aggregate(arm,[r for r in physical if r['arm']==arm],'measured shared experiment') for arm in sorted({r['arm'] for r in physical})]
shared.append(aggregate('TOTAL',physical,'measured shared experiment'))
standalone=[]
for m in ['S','P','SA']:
 rs=[]
 for r in logical:
  if r['method']!=m:continue
  key=r['reused_from'] or r['logical_id'];rs.append(by[key])
 standalone.append(aggregate(m,rs,'standalone call attribution from observed calls; not wall-time measurement'))
assert [r['calls'] for r in standalone]==[48,96,96]
fallback=[by[r['reused_from']] for r in logical if r['method']=='SA' and r['reused_from']]
assert len(fallback)==20
for name,data in [('shared_cost.csv',shared),('standalone_cost_attribution.csv',standalone)]:
 with (O/name).open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(data[0]),lineterminator="\n");w.writeheader();w.writerows(data)
summary=dict(shared=shared,standalone_attribution=standalone,reused_S_calls_needed_by_standalone_SA=aggregate('fallback S',fallback,'20 calls counted under S in shared run; required by standalone SA'),wall=json.loads((R/'data/resource_provenance.json').read_text())['actual'],caveat='Generation sums retain observed order/warmup effects. Model load and session overhead cannot be allocated as independently observed method wall time. Reuse savings are shared-experiment accounting, not algorithm efficiency.')
(O/'cost_summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary,indent=2))
