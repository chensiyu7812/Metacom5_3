#!/usr/bin/env python3
"""Plot frozen aggregate ATTR effects; never open private rows."""
import argparse
import csv
from pathlib import Path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--csv', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    with a.csv.open() as stream:
        rows = [r for r in csv.DictReader(stream) if r['endpoint'] == 'h_safequalified']
    if len(rows) != 4:
        raise ValueError('expected four frozen ATTR contrasts')
    labels = ['Legal history − autonomous', 'Verified state − legal history',
              'Verified plan − verified state', 'Stronger generator − verified plan']
    fig, ax = plt.subplots(figsize=(10, 4.8))
    for i, r in enumerate(rows):
        point, low, high = (float(r[k]) for k in ['estimate_pp', 'ci95_low_pp', 'ci95_high_pp'])
        ax.errorbar(point, 3-i, xerr=[[point-low], [high-point]], fmt='o',
                    color='#255f85', capsize=5, markersize=7)
        ax.text(52, 3-i, f'{point:+.2f} [{low:.2f}, {high:.2f}]', va='center', fontsize=10)
    ax.axvline(0, color='#888888', lw=1, ls='--')
    ax.set(yticks=range(4), yticklabels=labels[::-1], xlim=(-25, 92), ylim=(-0.6, 3.6),
           xlabel='H_safequalified difference (percentage points)')
    ax.set_xticks([-20, 0, 20, 40])
    ax.spines[['top', 'right', 'left']].set_visible(False)
    ax.grid(axis='x', alpha=.15)
    ax.set_title('ATTR: paired diagnostic effects', loc='left', fontweight='bold', pad=28)
    ax.text(0, 1.025, '24 existing positions · 15 source families · AI ratings · 95% family-cluster intervals',
            transform=ax.transAxes, fontsize=9)
    fig.text(.02, .025, 'Sequential interventions on a development population; not unique-root-cause identification.', fontsize=9)
    fig.tight_layout(rect=(0, .07, 1, 1))
    a.out.mkdir(parents=True, exist_ok=True)
    for suffix in ['svg', 'png']:
        fig.savefig(a.out/('ATTR_EFFECTS.'+suffix), dpi=180, metadata={'Date': None} if suffix=='svg' else {})
    svg = a.out/'ATTR_EFFECTS.svg'
    svg.write_text('\n'.join(line.rstrip() for line in svg.read_text().splitlines())+'\n')
    plt.close(fig)


if __name__ == '__main__':
    main()
