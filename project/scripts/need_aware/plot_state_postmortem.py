#!/usr/bin/env python3
"""Static scientific figures from the public deterministic aggregate."""
import argparse,json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

def main(root):
 root=Path(root);s=json.loads((root/'SUMMARY.json').read_text());fig,ax=plt.subplots(1,2,figsize=(12,4.4),layout='constrained')
 labels=['Frozen','Null/absent reason','Fence only','Combined','Neutral defaults','Exact field alias'];values=[s['counterfactual'][k]['accepted'] for k in ['frozen','active_null','fence','combined','neutral_defaults']]+[s['representation_alias']['accepted']]
 bars=ax[0].barh(labels,values,color=['#59636b']+['#357d92']*5);ax[0].invert_yaxis();ax[0].set_xlim(0,88);ax[0].set_xlabel('Host-accepted calls / 88 (includes 13 no-ops)');ax[0].set_title('CPU per-call counterfactual — not model success')
 for b,n in zip(bars,values):ax[0].text(n+1,b.get_y()+b.get_height()/2,str(n),va='center')
 x=s['writer_cost_by_outcome'];rows=[('Rejected writer',x['model_parse_error']['generation_s']+x['model_operation_invalid']['generation_s']),('Accepted writer',x['validated_delta']['generation_s']),('Control',s['runtime']['physical_cost_by_kind']['control']['generation_s']['total']),('Final reply',s['runtime']['physical_cost_by_kind']['terminal']['generation_s']['total'])];bars=ax[1].barh([r[0] for r in rows],[r[1] for r in rows],color=['#b64f43','#598c64','#999999','#357d92']);ax[1].invert_yaxis();ax[1].set_xlim(0,3650);ax[1].set_xlabel('Measured generation seconds (320 physical calls)');ax[1].set_title('Cost of the actual run')
 for b,(_,n) in zip(bars,rows):ax[1].text(n+30,b.get_y()+b.get_height()/2,f'{n:,.1f}',va='center')
 fig.savefig(root/'postmortem.png',dpi=180);plt.close(fig)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('root');main(p.parse_args().root)
