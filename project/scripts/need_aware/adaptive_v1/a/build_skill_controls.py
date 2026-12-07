#!/usr/bin/env python3
"""Check existing local native tokenizers only; no model weights or inference."""
import argparse
import json
from pathlib import Path
from metacom_pm.need_aware.adaptive_v1_data.artifacts import new_dir, file_sha
from metacom_pm.need_aware.adaptive_v1_data.skills import prepare_controls

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--tokenizers',nargs='+',choices=['Qwen35','G0e'],default=['Qwen35','G0e'])
    a=p.parse_args()
    from metacom_pm.need_aware.runtime.models import NativeTokenizer,MODELS
    counters={};identities={}
    for label in a.tokenizers:
        spec=MODELS[label];native=NativeTokenizer(spec);counters[label]=native.count
        root=Path(spec.path)
        files={path.name:file_sha(path) for path in root.iterdir() if path.is_file() and
               (path.name.startswith('tokenizer') or path.name in {'chat_template.jinja','special_tokens_map.json','vocab.json','merges.txt'})}
        identities[label]=dict(model_id=spec.model_id,revision=spec.revision,tokenizer_files=files,
            local_files_only=True,weights_loaded=False,inference_calls=0)
    print(json.dumps(prepare_controls(json.loads(a.config.read_text()),new_dir(a.out),counters,identities),sort_keys=True))
