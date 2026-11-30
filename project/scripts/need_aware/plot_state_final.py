#!/usr/bin/env python3
"""Publication figures from the published state-run aggregates, no private inputs."""
import argparse,json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

def main(root):
 root=Path(root);s=json.loads((root/'RESULTS.json').read_text())
 arms=['original_adaptive','state_only','state_fixed','state_adaptive'];short=['Original\nAdaptive','State\nOnly','State +\nFixed','State +\nAdaptive']
 colors={'pass':'#286c56','fail':'#b84e49','unknown':'#aaaeb3'}
 plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,'svg.fonttype':'none'})
 fig,axs=plt.subplots(2,2,figsize=(10,7),layout='constrained')
 kinds=['original_PM','existing_constructed_J06','new_controlled','regression_final'];titles=['Original PM (8 tasks)','Existing J06 (8 tasks)','New controlled (8 tasks)','Exposed regression final turns (4 cases)']
 for ax,kind,title in zip(axs.flat,kinds,titles):
  table=s['quality']['regression_final'] if kind=='regression_final' else s['quality']['construction_counts'][kind]
  prefix='state_regression/' if kind=='regression_final' else 'state_main/'
  bottom=np.zeros(4)
  for status,color in colors.items():
   values=np.array([table[prefix+a]['semantic'].get(status,0) for a in arms]);ax.bar(range(4),values,bottom=bottom,color=color,label=status)
   for x,v,y in zip(range(4),values,bottom):
    if v:ax.text(x,y+v/2,str(v),ha='center',va='center',color='white' if status!='unknown' else 'black',weight='bold')
   bottom+=values
  ax.set_xticks(range(4),short);ax.set_ylim(0,8.6);ax.set_yticks(range(0,9,2));ax.set_title(title);ax.set_ylabel('Reviewed reply count')
 fig.legend(*axs[0,0].get_legend_handles_labels(),loc='outside lower center',ncol=3,frameon=False)
 fig.suptitle('Single AI-assisted review; independent human review pending',fontsize=12)
 fig.savefig(root/'quality.png',dpi=180);fig.savefig(root/'quality.svg');plt.close(fig)
 fig,axs=plt.subplots(1,2,figsize=(11,4.5),layout='constrained')
 methods=s['method_costs'];initial=s['writers']['maintenance_cost']['initial_history_construction']['generation_s']['total'];update=s['writers']['maintenance_cost']['post_reply_user_state_update']['generation_s']['total']
 for ax,full,title in zip(axs,[False,True],['Online calls only (36 replies / method)','Full per-method generation accounting']):
  comp=[('Initial state',[0,initial,initial,initial],'#d8a23c'),('State updates',[0,update,update,update],'#ad7826')] if full else []
  comp += [('Control',[methods[a]['calls_by_kind']['control']['generation_s']['total'] for a in arms],'#6486aa'),('Reply',[methods[a]['calls_by_kind']['terminal']['generation_s']['total'] for a in arms],'#286c56')]
  bottom=np.zeros(4)
  for name,values,color in comp:ax.bar(range(4),values,bottom=bottom,label=name,color=color);bottom+=values
  ax.set_xticks(range(4),short);ax.set_ylabel('Measured generation seconds (sum)');ax.set_title(title)
  for i,v in enumerate(bottom):ax.text(i,v+max(bottom)*.02,f'{v:,.1f}',ha='center',fontsize=9)
  ax.set_ylim(0,max(bottom)*1.15)
 axs[1].legend(loc='upper left',fontsize=8,frameon=False)
 fig.suptitle('Writer charged in full to EACH state method; no shared-cost division',fontsize=12)
 fig.savefig(root/'cost.png',dpi=180);fig.savefig(root/'cost.svg');plt.close(fig)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('root');main(p.parse_args().root)
