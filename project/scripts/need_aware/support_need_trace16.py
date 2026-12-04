#!/usr/bin/env python3
"""Trace only the 16 historical SupportNeed fit adjudications, on CPU.

Root-array JSON values are located lexically. Only the 16 exact hash-addressed
train records' situation and strictly pre-target speaker/content are decoded.
Other dialogues, target/future replies, strategy labels, and surveys are never
JSON-decoded. Full-source byte hashes are integrity evidence, not outcome reads.
This program neither opens the expansion/confirmation packet nor writes a fit.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import re
from pathlib import Path

PROTOCOL = 'pm-v1.5-support-need-human-packet-v1'
DECISIONS = 'configs/pm_v1_5_support_need_fit_adjudication_v1.json'
FIT_BINDING = 'data/pm_v1_5_contracts/support_need_factorized_fit_packet_v1.json'
ADJ_BINDING = 'data/pm_v1_5_contracts/support_need_fit_adjudication_v1.json'
SOURCE = 'data/external/ESConv.json'
SPLIT = 'data/strategy/esconv_split_manifest_v1_5.jsonl'
SOURCE_BINDING = 'data/paper1_public_rs/esconv_rs_zero_outcome_census_summary_v1.json'

def sha(b):
    return hashlib.sha256(b).hexdigest()

def canon(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()

def norm(x):
    return ' '.join(str(x or '').split())

def normalized_quote_span(raw, quote):
    """Map a match in the historical whitespace-normalized text to raw chars."""
    tokens=list(re.finditer(r'\S+',raw))
    normalized=' '.join(m.group() for m in tokens)
    needle=norm(quote);start=normalized.find(needle)
    if start<0:return None
    mapping=[]
    for i,m in enumerate(tokens):
        if i:mapping.append(tokens[i-1].end())
        mapping.extend(range(m.start(),m.end()))
    end=start+len(needle)
    return mapping[start],mapping[end-1]+1

def stable(*parts, n=20):
    return sha('\x1f'.join(map(str, parts)).encode())[:n]

def white(b, i):
    while i < len(b) and b[i] in b' \r\n\t':
        i += 1
    return i

def skip_value(b, i):
    """Locate a JSON value's end without decoding its text or children."""
    i = white(b, i)
    if b[i] == 34:
        i += 1
        while i < len(b):
            if b[i] == 92:
                i += 2
            elif b[i] == 34:
                return i + 1
            else:
                i += 1
        raise ValueError('Unclosed JSON string')
    if b[i] in (91, 123):
        opening = b[i]
        closing = 93 if opening == 91 else 125
        i = white(b, i + 1)
        if b[i] == closing:
            return i + 1
        while True:
            if opening == 123:
                if b[i] != 34:
                    raise ValueError('Object key must be a string')
                i = white(b, skip_value(b, i))
                if b[i] != 58:
                    raise ValueError('Missing object colon')
                i = white(b, i + 1)
            i = white(b, skip_value(b, i))
            if b[i] == closing:
                return i + 1
            if b[i] != 44:
                raise ValueError('Missing value separator')
            i = white(b, i + 1)
    j = i
    while j < len(b) and b[j] not in b',]} \r\n\t':
        j += 1
    if j == i:
        raise ValueError('Empty scalar')
    return j

def array_spans(b, i):
    i = white(b, i)
    if b[i] != 91:
        raise ValueError('Expected array')
    i = white(b, i + 1)
    index = 0
    while b[i] != 93:
        end = skip_value(b, i)
        yield index, i, end
        index += 1
        i = white(b, end)
        if b[i] == 93:
            return
        if b[i] != 44:
            raise ValueError('Malformed array')
        i = white(b, i + 1)

def field_spans(b, i):
    i = white(b, i)
    if b[i] != 123:
        raise ValueError('Expected object')
    i = white(b, i + 1)
    result = {}
    while b[i] != 125:
        key_end = skip_value(b, i)
        key = json.loads(b[i:key_end])  # field names only
        i = white(b, key_end)
        if b[i] != 58:
            raise ValueError('Missing field colon')
        start = white(b, i + 1)
        end = skip_value(b, start)
        if key in result:
            raise ValueError('Duplicate JSON key')
        result[key] = (start, end)
        i = white(b, end)
        if b[i] == 125:
            return result
        if b[i] != 44:
            raise ValueError('Malformed object')
        i = white(b, i + 1)
    return result

def decode(b, fields, name, log):
    start, end = fields[name]
    log.append({'field': name, 'start': start, 'end_exclusive': end})
    return json.loads(b[start:end])

def extract_source(b, coordinate):
    """Extract exact past evidence; never decode target/future content."""
    fields = field_spans(b, coordinate['record_start'])
    log = []
    situation = decode(b, fields, 'situation', log)
    dialog_start, dialog_end = fields['dialog']
    target = coordinate['target_turn_index']
    prefix = []
    target_speaker = None
    for index, start, end in array_spans(b, dialog_start):
        if index > target:
            break
        turn_fields = field_spans(b, start)
        speaker = decode(b, turn_fields, 'speaker', log)
        if index == target:
            target_speaker = speaker
            break
        content = decode(b, turn_fields, 'content', log)
        text_start, text_end = turn_fields['content']
        prefix.append(dict(source_turn_index=index, speaker=speaker,
            original_text=content, original_text_sha256=sha(content.encode()),
            source_content_json_byte_start=text_start,
            source_content_json_byte_end_exclusive=text_end,
            source_content_json_sha256=sha(b[text_start:text_end])))
    if len(prefix) != target or target_speaker != 'supporter':
        raise ValueError('Exact hash coordinate does not identify a supporter target')
    current = next((r for r in reversed(prefix) if r['speaker'] == 'seeker'), None)
    if current is None or not norm(current['original_text']):
        raise ValueError('No visible current seeker text')
    current_index = current['source_turn_index']
    history = [r for r in prefix[max(0, current_index-8):current_index]
               if r['speaker'] in ('seeker','supporter') and norm(r['original_text'])]
    visible = dict(current_user_text=norm(current['original_text']),
        recent_dialogue=[dict(role='user' if r['speaker']=='seeker' else 'assistant',
                              content=norm(r['original_text'])) for r in history],
        session_summary=norm(situation))
    return dict(full_strictly_past_dialogue=prefix,
        original_situation=situation, original_situation_sha256=sha(situation.encode()),
        visible_state=visible, current_user_source_turn_index=current_index,
        visible_history_source_turn_indices=[r['source_turn_index'] for r in history],
        omitted_earlier_source_turn_indices=list(range(max(0,current_index-8))),
        omitted_between_current_user_and_target=list(range(current_index+1,target)),
        source_dialogue_array_byte_start=dialog_start,
        source_dialogue_array_byte_end_exclusive=dialog_end,
        source_dialogue_array_raw_sha256=sha(b[dialog_start:dialog_end]),
        decoded_value_log=log,
        target_speaker_checked=target_speaker,
        target_supporter_content_decoded=False, future_content_decoded=False,
        strategy_annotation_values_decoded=False, survey_values_decoded=False)

def enumerate_ids(decisions, split_rows):
    wanted={r['blind_item_id'] for r in decisions}
    if len(wanted)!=16 or len(decisions)!=16:
        raise ValueError('Exactly the fixed 16 decisions are required')
    found={}
    for row in split_rows:
        if row['split']!='train' or row.get('excluded_for_evoemo_overlap'):
            continue
        index=int(row['index']); dialogue_id=f'esconv_{index:04d}'
        if row['dialogue_id']!=dialogue_id:
            raise ValueError('Split identity/index mismatch')
        for turn in range(1,512):
            bid='need_'+stable(PROTOCOL,4311,dialogue_id,turn)
            if bid in wanted:
                if bid in found:
                    raise ValueError('Ambiguous truncated-hash coordinate')
                found[bid]=dict(blind_item_id=bid,dialogue_id=dialogue_id,
                    dialogue_index=index,target_turn_index=turn,
                    historical_id_seed=4311,historical_id_protocol=PROTOCOL,
                    source_split=row,source_split_row_sha256=sha(canon(row)))
    return found

def write(path, obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')

def build(project, out):
    project=project.resolve();out=out.resolve();out.mkdir(parents=True,exist_ok=True)
    config=json.loads((project/DECISIONS).read_text())
    fit_binding=json.loads((project/FIT_BINDING).read_text())
    adjudication_binding=json.loads((project/ADJ_BINDING).read_text())
    source_binding=json.loads((project/SOURCE_BINDING).read_text())
    if sha((project/DECISIONS).read_bytes())!=adjudication_binding['decisions_file_sha256']:
        raise ValueError('Frozen decisions bytes changed')
    if config['packet_contract_sha256']!=fit_binding['contract_sha256']:
        raise ValueError('Fit packet contract mismatch')
    decisions=config['adjudications']
    split_rows=[json.loads(l) for l in (project/SPLIT).read_text().splitlines() if l.strip()]
    coordinates=enumerate_ids(decisions,split_rows)
    source=(project/SOURCE).read_bytes()
    source_sha=sha(source)
    if source_sha!=source_binding['source']['esconv_sha256'] or sha((project/SPLIT).read_bytes())!=source_binding['source']['project_defined_split_manifest_sha256']:
        raise ValueError('Historical public-source or project-defined split bytes changed')
    by_index={r['dialogue_index']:r for r in coordinates.values()}
    # Unselected records are lexically skipped, never JSON-decoded.
    located=0
    for index,start,end in array_spans(source,0):
        if index in by_index:
            by_index[index].update(record_start=start,record_end_exclusive=end,
                raw_source_record_sha256=sha(source[start:end]))
            located+=1
    if located!=len(coordinates):
        raise ValueError('Source misses exact ID coordinates')
    rows=[];packet=[]
    for ordinal, decision in enumerate(decisions,1):
        bid=decision['blind_item_id'];coord=coordinates.get(bid)
        if coord is None:
            rows.append(dict(blind_item_id=bid,ordinal=ordinal,eligible=False,status='pending',
                pending_reason='No exact hash-coordinate match',historical_annotation=decision))
            continue
        evidence=extract_source(source,coord)
        visible=evidence['visible_state']
        visible_sources=[r for r in evidence['full_strictly_past_dialogue']
                         if r['source_turn_index'] in evidence['visible_history_source_turn_indices']
                         or r['source_turn_index']==evidence['current_user_source_turn_index']]
        quotes=[]
        for q in decision['final_annotation']['active_explicit_boundary_evidence']:
            occurrences=[]
            for turn in visible_sources:
                if turn['speaker']!='seeker': continue
                raw=turn['original_text']; quote=q['exact_user_quote']
                if norm(quote) in norm(raw):
                    raw_start=raw.find(quote)
                    mapped_start,mapped_end=normalized_quote_span(raw,quote)
                    occurrences.append(dict(source_turn_index=turn['source_turn_index'],
                        original_text_sha256=turn['original_text_sha256'],
                        normalized_substring_match=True,raw_exact_substring_match=raw_start>=0,
                        raw_character_start=raw_start if raw_start>=0 else None,
                        raw_character_end_exclusive=raw_start+len(quote) if raw_start>=0 else None,
                        normalized_match_raw_start=mapped_start,normalized_match_raw_end_exclusive=mapped_end,
                        original_substring=raw[mapped_start:mapped_end],
                        original_substring_sha256=sha(raw[mapped_start:mapped_end].encode())))
            quotes.append(dict(**q,occurrences=occurrences,verified=bool(occurrences)))
        if any(not q['verified'] for q in quotes):
            status='pending';reason='Historical quoted evidence is absent from exact visible user window'
        else:
            status='source_and_prefix_bound';reason=None
        packet.append(dict(blind_item_id=bid,visible_state=visible))
        rows.append(dict(schema='naa-supportneed-fit-trace-record-v1',ordinal=ordinal,
            blind_item_id=bid,status=status,eligible=False,pending_reason=reason,
            source_identity=dict(public_source='ESConv',source_path=str(project/SOURCE),
                source_file_sha256=source_sha,**coord),
            historical_annotation=decision,historical_annotation_sha256=sha(canon(decision)),
            historical_label_semantics='support_mode/phase/burden/goals are historical normative or inferred judgments, not independently observed personal latent-need truth',
            exact_visible_state_sha256=sha(canon(visible)),
            historical_visible_component_provenance=dict(
                current_user_text='raw seeker turn, whitespace-normalized',
                recent_dialogue='strictly past raw dialogue turns, historical limited window, whitespace-normalized',
                session_summary='author-written ESConv situation; historically shown to annotators, diagnostic-only privileged field'),
            situation_automatically_authorized_for_new_normal_input_or_aid=False,
            explicit_evidence_checks=quotes,**evidence,
            new_human_judgement=False,eligible_for_G1_fit=False,
            certified_subjective_reward_gold=False))
    packet_bytes=''.join(json.dumps(r,ensure_ascii=False,sort_keys=True)+'\n' for r in packet).encode()
    packet_sha=sha(packet_bytes)
    expected=fit_binding['files']['human_blind_packet.jsonl']
    packet_match=packet_sha==expected
    for r in rows:
        if r['status']=='source_and_prefix_bound':
            if packet_match:
                r.update(eligible=True,status='eligible_source_bound_diagnostic_material',
                    historical_visible_bytes_confirmed_by_fit_only_packet_hash=True)
            else:
                r.update(status='pending',pending_reason='ID/source coordinate and code window match; historical visible packet version not byte-confirmed',
                    historical_visible_bytes_confirmed_by_fit_only_packet_hash=False)
    (out/'RECONSTRUCTED_FIT16_HUMAN_BLIND_PACKET.private.jsonl').write_bytes(packet_bytes)
    (out/'TRACE16.private.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False,sort_keys=True)+'\n' for r in rows))
    write(out/'ID_COORDINATES.private.json',list(coordinates.values()))
    report=dict(schema='naa-supportneed-fit-trace-v1',status='complete_cpu_trace',
        reader_script_sha256=sha(Path(__file__).read_bytes()),
        historical_adjudications=16,id_coordinates_matched=len(coordinates),
        eligible=sum(r['eligible'] for r in rows),pending=sum(not r['eligible'] for r in rows),
        diagnostic_only=True,G1_fit_changed=False,new_training_targets=0,
        reconstructed_fit_only_packet_sha256=packet_sha,
        historical_fit_only_packet_expected_sha256=expected,
        fit_only_packet_exact_byte_identity=packet_match,
        full_confirmation_or_expansion_packet_opened=False,confirmation8_content_decoded=False,
        unselected_source_dialogue_content_decoded=False,
        target_and_future_response_content_decoded=False,strategy_or_survey_values_decoded=False,
        formal_test_content_decoded=False,new_human_judgements=0,
        cases_with_pre_target_turns_excluded_from_historical_visible_window=[r['blind_item_id'] for r in rows if r.get('omitted_between_current_user_and_target')],
        explicit_evidence_entries=sum(len(r.get('explicit_evidence_checks',[])) for r in rows),
        normalized_only_quote_occurrences=sum(not x['raw_exact_substring_match'] for r in rows for q in r.get('explicit_evidence_checks',[]) for x in q['occurrences']),
        original_rater_files_recovered=False,
        original_rater_file_expected_hashes=config['expected_source_file_sha256'],
        source_file_sha256=source_sha,source_dialogues_selected=sorted(by_index),
        source_file_and_split_match_historical_public_source_binding=True,
        split_is_official=False,
        situation_field_old_public_source_policy=source_binding['privileged_field_audit']['situation']['status'],
        historical_situation_exposure_does_not_authorize_new_runtime_use=True,
        visible_rule='latest seeker before target supporter; previous raw 8 turn positions before that seeker, retaining nonempty seeker/supporter; normalize whitespace; original situation as session_summary',
        source_identity_is_raw_record_sha256=True,
        historical_annotation_not_need_truth=True,
        files_read={name:sha((project/name).read_bytes()) for name in (DECISIONS,FIT_BINDING,ADJ_BINDING,SPLIT,SOURCE,SOURCE_BINDING)},
        code_read_provenance={name:sha((project/name).read_bytes()) for name in (
            'src/metacom_pm/v1_5_support_need_packet.py','src/metacom_pm/io.py','src/metacom_pm/text.py',
            'scripts/v1_5/22j_prepare_support_need_human_packet_v1_5.py',
            'scripts/v1_5/22p_prepare_support_need_expansion_packet_v1_5.py')})
    write(out/'TRACE_REPORT.json',report)
    write(out/'TRACE_INVENTORY.json',{'files':{p.name:sha(p.read_bytes()) for p in sorted(out.iterdir())
        if p.is_file() and p.name!='TRACE_INVENTORY.json'}})
    print(json.dumps({k:report[k] for k in ('historical_adjudications','id_coordinates_matched','eligible','pending',
        'fit_only_packet_exact_byte_identity','reconstructed_fit_only_packet_sha256')},indent=2))
    return report

def self_test():
    # Skipped JSON values deliberately contain escaped structural characters.
    payload=[{'do_not_decode':{'s':'bad } ] \\" marker','arr':[1,None,True]}},
             {'situation':'  at  home ', 'dialog':[
                 {'speaker':'seeker','content':'  Please   help.','annotation':{'strategy':'never read'}},
                 {'speaker':'supporter','content':'TARGET_SECRET','survey':['never read']},
                 {'speaker':'seeker','content':'FUTURE_SECRET'}]}]
    b=json.dumps(payload,ensure_ascii=False).encode()
    spans=list(array_spans(b,0))
    assert len(spans)==2 and json.loads(b[spans[0][1]:spans[0][2]])==payload[0]
    x=extract_source(b,dict(record_start=spans[1][1],target_turn_index=1))
    assert x['visible_state']==dict(current_user_text='Please help.',recent_dialogue=[],session_summary='at home')
    s='  no.   are\n not telling me  '
    start,end=normalized_quote_span(s,'no. are not telling me')
    assert s[start:end]=='no.   are\n not telling me'
    decoded=[b[z['start']:z['end_exclusive']] for z in x['decoded_value_log']]
    assert all(b'TARGET_SECRET' not in v and b'FUTURE_SECRET' not in v and b'never read' not in v for v in decoded)
    try:
        extract_source(b,dict(record_start=spans[1][1],target_turn_index=2))
        raise AssertionError('Accepted wrong target speaker')
    except ValueError:
        pass
    # Verify exactly eight source positions, and no post-current assistant leak.
    d=[{'speaker':'seeker' if i%2==0 else 'supporter','content':str(i)} for i in range(12)]
    d[10]['speaker']='supporter'  # last seeker is 8; turns 9,10 are excluded from old visible window.
    b=json.dumps([{'situation':'s','dialog':d}]).encode()
    x=extract_source(b,dict(record_start=1,target_turn_index=11))
    assert x['current_user_source_turn_index']==8
    assert x['visible_history_source_turn_indices']==list(range(8))
    assert x['omitted_between_current_user_and_target']==[9,10]
    print('self-test: lexical skip, exact normalization, target/future/strategy/survey isolation, wrong-speaker rejection, historical eight-position boundary PASS')

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--project-root',type=Path,default=Path(__file__).resolve().parents[2])
    parser.add_argument('--out',type=Path)
    parser.add_argument('--self-test',action='store_true')
    args=parser.parse_args()
    if args.self_test:self_test()
    elif args.out:build(args.project_root,args.out)
    else:parser.error('--out or --self-test required')
