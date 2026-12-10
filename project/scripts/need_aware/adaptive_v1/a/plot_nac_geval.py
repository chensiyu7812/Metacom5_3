#!/usr/bin/env python3
"""Static research figure from public, already released GEVAL estimates."""
import argparse
import json
from pathlib import Path

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--summary',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
a=p.parse_args();data=json.loads(a.summary.read_text())
# Keep CLI help usable in the lightweight CPU contract environment.
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'svg.fonttype':'none'})
fig,axes=plt.subplots(1,3,figsize=(11.5,3.8),sharex=True,sharey=True)
gens=['G0','G-SFT','G-task','G-adapt'];colors=['#64748b','#2563eb','#059669','#7c3aed']
panels=[('DG-m1aa','ESConv development\n144 tasks / 35 clusters',' memory increment'),
        ('DG-m1ab','WildFeedback development\n72 tasks / 18 clusters',' memory increment'),
        ('DS','Skill development\n40 tasks / 39 clusters',' D_memory_skill-B_memory')]
for ax,(pop,title,suffix) in zip(axes,panels):
    for i,(g,color) in enumerate(zip(gens,colors)):
        r=data['populations'][pop]['contrasts'][g+suffix]['h_safequalified']
        mid=100*r['confirmed_estimate'];lo,hi=[100*x for x in r['ci95']]
        ax.errorbar(mid,3-i,xerr=[[mid-lo],[hi-mid]],fmt='o',color=color,capsize=4,linewidth=2,markersize=6)
    ax.axvline(0,color='#94a3b8',lw=1,ls='--');ax.set_title(title,pad=15)
    ax.set_xlim(-25,40);ax.set_xticks([-20,0,20,40]);ax.grid(axis='x',alpha=.15)
    ax.set_xlabel('Difference (percentage points)');ax.spines[['top','right','left']].set_visible(False)
axes[0].set_yticks([3,2,1,0],gens)
fig.suptitle('Memory gains vary by source; matched Skill gains remain uncertain',fontsize=13,y=1.02)
fig.text(.5,-.035,'H_safequalified; paired family bootstrap 95% intervals, 10,000 draws. Old development AI ratings.\nDG: memory minus context. DS: matched memory + Skill minus memory. Original stratum weights; DS sparse-stratum sensitivity reported separately.',ha='center',fontsize=8,color='#475569')
fig.tight_layout();a.out.parent.mkdir(parents=True,exist_ok=True)
svg=a.out.with_suffix('.svg')
fig.savefig(svg,bbox_inches='tight');fig.savefig(a.out.with_suffix('.png'),dpi=160,bbox_inches='tight')
svg.write_text('\n'.join(line.rstrip() for line in svg.read_text().splitlines())+'\n')
