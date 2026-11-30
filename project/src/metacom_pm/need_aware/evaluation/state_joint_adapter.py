"""Joint seal adapter: replay raw writers and reconstruct actual legal inputs.

No model execution and no semantic judgment. Retrieval's recorded selection is
checked against legal source bytes and the shared packing budget, not declared
semantically sufficient. The frozen state_seal scorer and policies are unchanged.
"""
import json
from pathlib import Path
from ..agent import companion as C, system_material as SM
from ..agent.system_run import request_identity
from ..data.contracts import digest, text_hash
from ..data.personamem import sha_file
from ..data.semantic_state_ops import semantic_writer_messages, bounded_decoder
from ..data.state_failure import render_with_gaps
from ..memory import reader as R
from ..runtime import models as M
from . import state_delivery as SD
from .state_joint_replay import replay
from .state_seal import jl, checked_files
from .state_v1 import route_contract


class JointAdapter:
    def __init__(self, bundle, seal, binding):
        self.seal=Path(seal); self.header=json.loads((self.seal/'EXPORT_SUMMARY.json').read_text())
        checked_files(self.seal,{v['path']:v['sha256'] for v in self.header['files'].values()})
        self.manifest=json.loads((self.seal/self.header['files']['manifest']['path']).read_text())
        if sha_file(self.seal/self.header['files']['manifest']['path'])!=binding['manifest_sha256']:
            raise ValueError('joint adapter manifest binding')
        self.bundle=SM.Bundle(bundle)
        if sha_file(Path(bundle)/'BUNDLE.json')!=self.manifest['bundle']['sha256']:raise ValueError('joint bundle identity')
        b=self.manifest['bindings']['Qwen35']
        spec=M.ModelSpec(**{k:v for k,v in b.items() if k in M.ModelSpec.__dataclass_fields__})
        spec=M.ModelSpec(**{**spec.__dict__,'eos_token_id':tuple(spec.eos_token_id),'suppress_tokens':tuple(spec.suppress_tokens)})
        if spec.g_id!=b['g_id']:raise ValueError('generator binding')
        for name,h in self.manifest['tokenizer_files_sha256'].items():
            if sha_file(Path(spec.path)/name)!=h:raise ValueError('native tokenizer bytes changed')
        self.native=M.NativeTokenizer(spec); self.g_id=b['g_id']
        self.results={r['cell_id']:r for r in jl(self.seal/self.header['files']['results']['path'])}
        self.attempts={r['attempt_id']:r for r in jl(self.seal/self.header['files']['attempts']['path'])}
        self.positions={r['position']:r for r in self.manifest['positions']}
        self.units={u.unit_id:u for u in self.bundle.plan if u.policy==SM.STATE_GROUP}
        self.skills=C.SupportSkills(self.bundle.skills());self.wire_checks=[];self.reply_checks=[]

    def wire(self, wire, messages, kind, position, attempts):
        check=SD.verify_wire(dict(wire,request_sha256=wire['model_input_sha256']),messages,g_id=self.g_id,
             decode=self.manifest['decode'][kind],chat_ids=self.native.chat_ids,
             input_cap=self.manifest['caps']['input_cap'],backend_cap=self.manifest['caps']['backend_cap'])
        p=self.positions[position];physical=wire['model_input_sha256']
        if p['mode']=='static' and physical!=p['model_input_sha256']:raise ValueError('static request changed')
        if p['mode']=='candidates' and physical not in p['candidates']:raise ValueError('candidate request changed')
        if any(a['request_sha256']!=request_identity(position,physical) for a in attempts):raise ValueError('wire differs from attempt identity')
        self.wire_checks.append(dict(position=position,kind=kind,**check))

    def replay(self, material, units, writers):
        result=replay(material,units,writers,messages_builder=semantic_writer_messages,
                      decoder=bounded_decoder(self.native.count))
        for w in writers.values():
            if w['status']=='completed':
                aa=[self.attempts[i] for i in w['attempt_ids'] if self.attempts[i]['status']=='completed']
                self.wire(w['wire'],w['messages'],'writer',SM.writer_position(w['blueprint_id']),aa)
        return result

    def delivery(self, unit, cell, row, expected, legal, attempts):
        u=self.units[unit['unit_id']];tr=row['trace'];route=route_contract(cell['arm'],tr['controller_action'])
        state=render_with_gaps(expected,count_tokens=self.native.count) if expected is not None else None
        if row.get('state_text')!=state or tr.get('state_rendered')!=state:raise ValueError('visible state differs from replay')
        if state is not None:
            if row['state_snapshot_sha256']!=expected['snapshot_sha256'] or row['rendered_state_sha256']!=text_hash(state):raise ValueError('rendered state identity')
        base=self.bundle.store(u.store_ref)
        history=C.History(u.owner,base=base,live_id=lambda i: f'{u.unit_id}:u{i//2}' if i%2==0 else f'{u.unit_id}:{cell["arm"]}:a{i//2}')
        for t in range(cell['turn']):
            prior=self.results[digest([u.unit_id,cell['arm'],t])]
            history.add('user',unit['user_turns'][t]);history.add('assistant',prior['output'])
        recent=history.recent(u.recent_turns);visible=max(len(history.turns)-u.recent_turns,0)
        catalog,_=C.catalog_text(len(base.units)+visible,self.skills.catalog(u.available_skill_ids))
        control=C.control_messages(unit['user_turns'][cell['turn']],recent,catalog,state)
        if row['wire']['control']['messages']!=control or tr['control_messages']!=control:raise ValueError('controller request reconstruction')
        control_attempts=[attempts[i] for i in row['attempt_ids'] if attempts[i]['kind']=='control' and attempts[i]['status']=='completed']
        if control_attempts:
            self.wire(row['wire']['control'],control,'control',SM.arm_position(u.unit_id,cell['arm'],cell['turn'],'control'),control_attempts)
        selected=tr['history_read'];packed=None
        if route['memory']:
            store=history.store(visible);records={x.unit_id:x for x in store.units}
            chosen=[records[x['source_id']] for x in selected]
            if len({x.unit_id for x in chosen})!=len(chosen):raise ValueError('duplicate memory input')
            packed=R.pack(chosen,self.native.count,C.B1_BUDGET)
            if [x.unit_id for x in packed.units]!=[x['source_id'] for x in selected]:raise ValueError('memory packing/order/budget')
        skill,_=self.skills.for_action(route['support'],u.available_skill_ids)
        if tr['skill_read']!=([dict(skill_id=skill['skill_id'])] if skill else []):raise ValueError('skill delivery')
        terminal=C.compose(unit['user_turns'][cell['turn']],packed,skill,situation=history.situation,recent=recent,view='U0',state_text=state)
        if tr['reply_messages']!=terminal:raise ValueError('terminal request reconstruction')
        terminal_attempts=[attempts[i] for i in row['attempt_ids'] if attempts[i]['kind']=='terminal' and attempts[i]['status']=='completed']
        self.wire(row['wire']['terminal'],terminal,'reply',SM.arm_position(u.unit_id,cell['arm'],cell['turn'],'reply'),terminal_attempts)
        for kind,msg in [('control',control),('terminal',terminal)]:SD.verify_visible_state(msg,state,kind=kind,state_enhanced=route['state_visible'])
        rec=tr['recovery']
        if rec['executed_by']!='objects rebuilt from disk for this turn' or rec['history_turns']!=2*cell['turn']:raise ValueError('recovery receipt mismatch')
        self.reply_checks.append(dict(cell_id=cell['cell_id'],actual_legal_input_reconstructed=True,
            control_actual_ids_verified=bool(control_attempts),state_delivered=state is not None,
            semantic_state_correctness='unknown',cross_process_recovery_proven=False))

    def summary(self):
        return dict(actual_wires_checked=len(self.wire_checks),completed_replies_reconstructed=len(self.reply_checks),
            shared_state=SD.verify_common_state(list(self.results.values())),
            evidence='Raw writer outputs replayed; actual messages/native token IDs/decode/physical and ledger identities verified. Terminal text reconstructed from lawful selected records, own-arm prior dialogue and shared skill; no sufficiency or quality inference.',
            wires=self.wire_checks,replies=self.reply_checks)
