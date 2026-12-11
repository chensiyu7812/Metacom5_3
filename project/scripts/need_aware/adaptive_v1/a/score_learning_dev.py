#!/usr/bin/env python3
"""Score a separately obtained B prediction file; never read gold in inference."""
import argparse,json
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import readl,put,file_sha
from metacom_pm.need_aware.adaptive_v1_data.learning_evaluation import score

def main():
 p=argparse.ArgumentParser(description=__doc__)
 for k in ['gold','predictions','edges','out']:p.add_argument('--'+k,type=Path,required=True)
 a=p.parse_args();r=score(readl(a.gold),readl(a.predictions),readl(a.edges));r['input_sha256']={k:file_sha(getattr(a,k)) for k in ['gold','predictions','edges']}
 if a.out.exists():raise ValueError('refuse score overwrite')
 put(a.out,r)
if __name__=='__main__':main()
