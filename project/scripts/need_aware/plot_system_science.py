#!/usr/bin/env python3
"""Static, shareable figures from aggregate reviewed statistics; no raw replies."""
import argparse
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


def run(a):
    s=json.loads(Path(a.summary).read_text());out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    colors={'passed':'#29806C','failed':'#C34A45','unknown':'#B3B7BE'}
    fig,axes=plt.subplots(1,2,figsize=(10,3.1),layout='constrained')
    for ax,src,title,arms in zip(axes,['PM60','J06_24'],['PersonaMem: 18 frozen pairs','J06: 12 frozen pairs'],
                               [('fixed_B1','base_self_select'),('fixed_MS_RS','base_self_select')]):
        left=[0,0]
        for key,label in [('passed','Pass'),('failed','Fail'),('unknown','Unknown')]:
            vals=[s['primary_quality'][src+'/'+arm][key] for arm in arms]
            ax.barh([1,0],vals,left=left,color=colors[key],label=label,height=.55)
            for y,v,l in zip([1,0],vals,left):
                if v:ax.text(l+v/2,y,str(v),ha='center',va='center',color='white' if key!='unknown' else '#1b1f23')
            left=[x+y for x,y in zip(left,vals)]
        ax.set(yticks=[1,0],yticklabels=['Strong fixed','Self-select'],xlim=(0,left[0]),xlabel='Actual replies (counts)',title=title)
        ax.spines[['top','right','left']].set_visible(False)
        ax.set_xticks(range(0,left[0]+1,3))
    axes[0].legend(loc='upper center',bbox_to_anchor=(1.12,-.23),ncol=3,frameon=False)
    fig.suptitle('Single AI-assisted review; unknown is not success',fontsize=12)
    fig.savefig(out/'quality.png',dpi=180,bbox_inches='tight');plt.close(fig)
    fig,ax=plt.subplots(figsize=(9.4,3.4),layout='constrained')
    keys=['PM60/STOP','PM60/fixed_B1','PM60/visible_rule','PM60/base_self_select',
          'J06_24/STOP','J06_24/fixed_MS','J06_24/fixed_RS','J06_24/fixed_MS_RS','J06_24/visible_rule','J06_24/base_self_select',
          'constructed_writeback/fixed_B1_support','constructed_writeback/base_self_select']
    labels=['PM\nSTOP','PM\nMemory','PM\nRule','PM\nSelf','J06\nSTOP','J06\nMemory','J06\nRS','J06\nM+RS','J06\nRule','J06\nSelf','P4\nFixed','P4\nSelf']
    vals=[s['all_method_cost_and_coverage'][k] for k in keys]
    ratios=[100*v['length_stops']/v['quality']['n'] for v in vals]
    ax.bar(range(len(keys)),ratios,color='#4778AB')
    for i,v in enumerate(vals):ax.text(i,ratios[i]+2,f"{v['length_stops']}/{v['quality']['n']}",ha='center',fontsize=9)
    ax.set(xticks=list(range(len(keys))),xticklabels=labels,ylim=(0,105),ylabel='Reached 384-token limit (%)',
           title='202 / 408 reached the cap; this is not a semantic error rate')
    ax.spines[['top','right']].set_visible(False)
    fig.savefig(out/'length.png',dpi=180,bbox_inches='tight');plt.close(fig)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--summary',required=True);p.add_argument('--out',required=True);run(p.parse_args())
