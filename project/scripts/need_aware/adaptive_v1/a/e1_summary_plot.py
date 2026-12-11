#!/usr/bin/env python3
"""Plot public locked E1 aggregate intervals; no private rows or new estimates."""
import argparse
import json
from pathlib import Path

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--summary',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError as exc:
        p.error('Plotting requires the optional matplotlib package; install it in a plotting environment. '+str(exc))
    plot(json.loads(a.summary.read_text()),a.out,plt)


def plot(s,out,plt):
    """Render existing aggregates without recomputing estimates."""
    _plot(s,out,plt)


def _plot(s,out,plt):
    keys=['D1_assess - D0_direct','D2_verified - D0_direct','D2_verified - D1_assess','D3_selfcheck - D0_direct','D1_assess - D3_selfcheck']
    labels=['D1 - D0 (primary)','D2 - D0','D2 - D1','D3 - D0','D1 - D3']
    fig,ax=plt.subplots(figsize=(8,4.4),layout='constrained')
    for i,k in enumerate(keys):
        r=s['contrasts'][k]['h_help'];x=r['confirmed_estimate']*100;lo,hi=[v*100 for v in r['ci95']]
        ax.errorbar(x,i,xerr=[[x-lo],[hi-x]],fmt='o',capsize=4,color='#146878' if i==0 else '#52627a')
    ax.axvline(0,color='#999999',linewidth=1);ax.set_yticks(range(5),labels);ax.invert_yaxis()
    ax.set_xlabel('H_help difference (percentage points), family-weighted')
    ax.set_title('E1: 24 positions / 15 families / 96 locked AI ratings',loc='left',fontsize=12)
    ax.grid(axis='x',alpha=.18);ax.spines[['top','right']].set_visible(False)
    fig.text(.02,-.02,'Marginal 95% family-bootstrap intervals; not simultaneous. Unknown counted as unconfirmed. No human validation.',fontsize=8)
    fig.savefig(out,dpi=180,bbox_inches='tight')
    plt.close(fig)


if __name__=='__main__':main()
