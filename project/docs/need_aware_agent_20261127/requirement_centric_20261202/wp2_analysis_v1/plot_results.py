"""Publication-style descriptive figure; no scoring, model calls, or result filtering."""
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
P=Path(__file__).resolve().parent;d=json.loads((P/'tables/summary.json').read_text())
fig,axs=plt.subplots(1,2,figsize=(10,3.7),layout='constrained')
colors={'pass':'#267b83','fail':'#be5c50','unknown':'#c7c1ac'}
rows=[r for r in d['counts'] if r['axis']=='H'];left=np.zeros(3)
for state in colors:
 vals=np.array([r[state] for r in rows]);axs[0].barh(range(3),vals,left=left,color=colors[state],label=state.capitalize())
 for i,(a,n) in enumerate(zip(left,vals)):
  if n:axs[0].text(a+n/2,i,str(n),ha='center',va='center',fontsize=10,color='white' if state!='unknown' else '#222')
 left+=vals
axs[0].set(yticks=range(3),yticklabels=['S','P','SA'],xlim=(0,48),xlabel='Positions (all 48 retained)',title='Frozen primary endpoint H')
axs[0].invert_yaxis();axs[0].legend(loc='upper left',bbox_to_anchor=(0,-.18),ncol=3,frameon=False)
for i,e in enumerate(d['effects']):
 x=100*e['delta_confirmed_pass'];lo=100*e['cluster_ci_low'];hi=100*e['cluster_ci_high']
 axs[1].errorbar(x,i,xerr=[[x-lo],[hi-x]],fmt='o',color='#267b83',capsize=4)
 axs[1].annotate(f'{x:+.1f} pp',xy=(x,i),xytext=(4,10),textcoords='offset points',fontsize=9)
axs[1].axvline(0,color='#777',lw=1,ls='--');axs[1].set(yticks=range(3),yticklabels=[r['contrast'] for r in d['effects']],xlim=(-19,20),ylim=(-.6,2.6),xlabel='Difference in confirmed H passes (percentage points)',title='Paired differences; 24-family bootstrap 95% CI')
axs[1].invert_yaxis()
for ax in axs:
 ax.spines[['top','right']].set_visible(False)
fig.suptitle('RC-WP2 exploratory development result — Qwen3.5-9B',fontsize=13)
(P/'figures').mkdir(exist_ok=True)
for ext in ['png','svg']:fig.savefig(P/f'figures/primary_results.{ext}',dpi=180)
# Matplotlib uses trailing spaces inside multiline SVG path attributes; normalize for repository hygiene.
svg=P/'figures/primary_results.svg'
svg.write_text('\n'.join(line.rstrip() for line in svg.read_text().splitlines())+'\n')
