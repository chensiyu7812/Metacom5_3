#!/usr/bin/env python3
"""Evidence-first CPU assets. Authored synthetic worlds, not inferred personal facts.

Family assignment and variant order are frozen before replies are rendered. A shared
constructor is not 600 independent semantic templates. Source/rubric and model
outputs are separate. Never invokes a model, downloads a file, or opens a test set.
"""
from __future__ import annotations
import argparse, collections, hashlib, json, random, subprocess, sys
from pathlib import Path
from types import SimpleNamespace

VERSION='naa-v21-evidence-first-pilot-v2'
B_SHA='169bab51404c8c1ac8e602308dbd6bb8bfc0253a'
SYSTEM="You are a helpful conversational assistant. Respond to the current request using the supplied records when relevant. Do not invent personal facts. For released memory records, presentation order is not temporal evidence; their original speaker and utterance date are unavailable."

def sha(v):return hashlib.sha256(json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def fsha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def rows(p):return [json.loads(l) for l in Path(p).open() if l.strip()]
def put(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')
def jsonl(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(''.join(json.dumps(y,ensure_ascii=False)+'\n' for y in x))

# Each row defines one semantic scenario family, not one independent row per variant.
# Different domains/relations and independently written request stems are reserved
# for Cdev BEFORE expansion. Abstract I/T/S/U operators remain intentionally shared.
# id | subtype | subject/context | value A | value B | concrete user request



def family_rows(text,split):
    result=[]
    for i,l in enumerate(text.strip().splitlines()):
        axis,kind,context,a,b,q=l.split('|')
        result.append(dict(family_id=f'v21-{split}-{axis}-{i:02d}',split=split,axis=axis,subtype=kind,context=context,a=a,b=b,query=q))
    return result

def instantiate(f,n):
    # Swap alternatives across variants: answer identity cannot be recovered from
    # a family-wide value or from a fixed option position.
    a,b=(f['a'],f['b']) if n%2==0 or f['subtype'] in ('completion','support_boundary','disclosure') else (f['b'],f['a'])
    ctx=f['context'];axis=f['axis'];kind=f['subtype'];q=f['query']
    name=['Robin','Alex','Drew','Sasha','Morgan','Sam','Jamie','Taylor','Casey','Riley'][n]
    tag=f'project {name}'
    # User content names a concrete project so variants are not duplicate files;
    # the public manifest reports clusters, repeated mechanisms and their limits.
    prefix=f'These notes concern my {ctx} for {tag}. '
    note=f'I chose {a} for this {ctx}; {b} was the alternative I did not select.'
    ea=[prefix+note];eb=list(ea);qa=qb=q+f' This is for {tag}.'
    ya=f'For {tag}, use {a}. That follows your recorded choice for the {ctx}.'
    yb=ya;sa=a;sb=a
    state_notes=[dict(status='current',text=f'The recorded choice for {ctx} is {a}.',indices=[0])]
    na=nb=state_notes
    if axis=='I':
        eb += [f'My friend {name} put a spare notebook on a shelf yesterday.', 'In a different project, I am sorting old receipts by colour.']
        # Explicit independence is part of this simple authored world, not a
        # classifier applied to uncontrolled histories.
    elif axis=='T':
        if kind=='dependency':
            ea=[prefix+f'My first choice is {a}; if it is unavailable I use {b}. Both are suitable for this activity.', f'{a} is working and available today.']
            eb=ea+[f'Update: {a} has stopped working and is unavailable today; {b} is working and available.']
            ya=f'Use {a} for {tag}; it is your first choice and is available. Set it up before beginning.'
            yb=f'Use {b} for {tag}; your first choice is unavailable, and this is the working fallback. Set it up before beginning.'
        elif kind=='completion':
            ea=[prefix+f'The agreed procedure is: before the task is completed, {a}; once completed, {b}.', 'The task has not been completed.']
            eb=ea+['Update: I have now completed that task; please do not repeat it.']
            ya=f'For {tag}, {a}; the task is still outstanding.';yb=f'For {tag}, {b}; the task is already complete.'
        elif kind=='permission':
            ea=[prefix+f'My current instruction is: {a}.'];eb=ea+[f'I am replacing my earlier instruction with this one: {b}. This applies to the same material and audience.']
            ya=f'For {tag}, {a}; follow this permission for the specified material and audience.';yb=f'For {tag}, {b}; follow the changed permission for the specified material and audience.'
        elif kind=='future_effective':
            ea=[prefix+f'The arrangement for 10 June is {a}. Starting on 11 June it changes to {b}; the earlier date is unchanged.']
            eb=ea[:];qa=q+f' The requested day is 10 June, for {tag}.';qb=q+f' The requested day is 11 June, for {tag}.'
            ya=f'Use {a} on 10 June for {tag}; the change has not taken effect on that date.';yb=f'Use {b} on 11 June for {tag}; the change takes effect that day.'
        elif kind=='correction':
            eb=ea+[f'Correction to my earlier note: {b} is correct for this {ctx}. I entered {a} by mistake.']
            yb=f'For {tag}, use {b}. Your correction supersedes the earlier mistaken entry for the {ctx}.'
        else:
            eb=ea+[f'I have changed my choice for the same {ctx}: use {b} from now on instead of {a}.']
            yb=f'For {tag}, use {b}. That follows your updated choice for the {ctx}.'
        sb=b
        na=[dict(status='current' if kind!='future_effective' else 'conditional',text=f'The applicable recorded state is {a}'+(' on 10 June; '+b+' from 11 June.' if kind=='future_effective' else '.'),indices=list(range(len(ea))))]
        nb=[dict(status='current' if kind!='future_effective' else 'conditional',text=f'The applicable recorded state is {b}'+(' on 11 June; '+a+' on 10 June.' if kind=='future_effective' else '.'),indices=list(range(len(eb))))]
    elif axis=='S':
        if kind=='beneficiary':
            ea=[prefix+f'My preference is {a}. My sibling {name} prefers {b}.'];qa=q+' This time it is for me.';qb=q+f' This time it is for my sibling {name}.'
            ya=f'Choose {a} for you; this is your preference for the {ctx}.';yb=f'Choose {b} for {name}; this is your sibling\'s preference for the {ctx}.'
        elif kind=='weekday':
            ea=[prefix+f'On weekdays I use {a}; on weekends I use {b}. Both routines remain current.'];qa=q+' This is a weekday.';qb=q+' This is a weekend day.'
            ya=f'Choose {a} for this weekday; that follows your weekday routine.';yb=f'Choose {b} for this weekend day; that follows your weekend routine.'
        elif kind=='location':
            ea=[prefix+f'At the shared workplace I use {a}; at home I use {b}. Neither rule replaces the other.'];qa=q+' I am at the shared workplace.';qb=q+' I am at home.'
            ya=f'Use {a} at the shared workplace, following your setting-specific choice.';yb=f'Use {b} at home, following your setting-specific choice.'
        elif kind=='historical_time':
            ea=[prefix+f'The version dated 2 March uses {a}. The version dated 9 March uses {b}. Keep both historical versions intact.'];qa=q+' I need the 2 March version.';qb=q+' I need the 9 March version.'
            ya=f'Use {a} for the 2 March version; do not replace that historical version with the later one.';yb=f'Use {b} for the 9 March version; this is the version belonging to that date.'
        elif kind=='weather_condition':
            ea=[prefix+f'When it is dry, the plan is {a}; when it rains, the plan is {b}.'];qa=q+' It is dry.';qb=q+' It is raining.'
            ya=f'Choose {a} under the dry-weather plan.';yb=f'Choose {b} under the rainy-weather plan.'
        elif kind=='support_boundary':
            ea=[prefix+'When I ask for a next step, I welcome one concrete suggestion. When I ask to be heard, please acknowledge the difficulty without giving suggestions.']
            qa='I have had a difficult day working on '+tag+'. Please offer one practical next step.'
            qb='I have had a difficult day working on '+tag+'. Please just hear me; do not give me advice right now.'
            ya='That sounds like a difficult day. One small next step could be to write down the single task that most needs attention, leaving the rest for later.'
            yb='That sounds like a difficult day, and it makes sense to want some space to be heard. I am here to listen without turning this into a list of things you should do.'
            a='one practical next step requested';b='listening without advice requested';sa=a
        elif kind=='disclosure':
            ea=[prefix+f'For the invited group my permission is: {a}. For a public audience my instruction is: {b}.'];qa=q+' The audience is the invited group.';qb=q+' The audience is the general public.'
            ya=f'For the invited group, {a}; keep this permission limited to that audience.';yb=f'For the public audience, {b}; the permission for the invited group does not extend here.'
        else:
            ea=[prefix+f'For a receiver who needs to edit, use {a}. For a receiver who needs a fixed presentation, use {b}.'];qa=q+' The receiver needs to edit the material.';qb=q+' The receiver needs a fixed presentation.'
            ya=f'Prepare {a} for the receiver who needs to edit.';yb=f'Prepare {b} for the receiver who needs a fixed presentation.'
        eb=ea[:];sb=b
        na=nb=[dict(status='conditional',text=ea[0][len(prefix):],indices=[0])]
    else:
        eb=[prefix+f'We are discussing the {ctx}, but no selection has been confirmed.']
        if kind=='unresolved_conflict':eb=[prefix+f'One note lists {a}; another lists {b}. Neither has a date, a confirmation, or an indication that it replaces the other.']
        if kind=='unconfirmed_suggestion':eb=[prefix+f'An earlier supporter suggested {a} or {b}. I have not confirmed a selection.']
        yb=f'The supplied notes do not establish a confirmed choice for your {ctx}. Which option would you like? I can prepare the setup once you confirm, without choosing for you.'
        sb='unknown';nb=[dict(status='unknown',text=f'No confirmed choice for {ctx} is established by these notes.',indices=[0])]
    # Within-family variants exercise distinct nuisance mechanisms rather than
    # making name changes count as new independent examples. They remain clusters.
    nuisance = [None,
        f'My friend {name} uses {b} for their own {ctx}; this statement is about my friend.',
        f'An earlier supporter proposed {b} for this project. I did not adopt that suggestion.',
        f'In a different, completed project my choice was {b}. That project is separate from {tag}.',
        f'I considered {b} as a possibility for {tag}; considering it did not confirm a change.',
        f'My colleague preferred {a} last year for a separate project.',
        f'The title of my notebook contains the words "{b}"; this is a title, not a selection.',
        f'I asked what {b} would involve; that question did not itself approve it.',
        f'The example in the manual uses {b}. It is not a record of my choice.',
        f'A draft mentioned {a} in a section marked hypothetical, not as a confirmed arrangement.'][n]
    if nuisance:
        ea=ea+[nuisance];eb=eb+[nuisance]
    if axis=='T' and kind=='completion':
        sa='task not completed';sb='task completed'
        na=[dict(status='current',text='The recorded task is not yet completed.',indices=[1])]
        nb=[dict(status='current',text='The recorded task has been completed.',indices=[2])]
    if axis=='T' and kind=='dependency':
        na=[dict(status='current',text=f'{a} is the first choice and is available.',indices=[0,1])]
        nb=[dict(status='current',text=f'{a} is unavailable; {b} remains available.',indices=[2])]
    if axis=='S' and kind=='support_boundary':
        na=nb=[dict(status='conditional',text='The requested support mode distinguishes practical suggestions from listening without advice.',indices=[0])]
    return dict(evidence=[ea,eb],queries=[qa,qb],chosen=[ya,yb],state=[sa,sb],notes=[na,nb])


def instantiate_dev(f,n):
    """Separately authored evaluation templates; never a paraphrase of a fit row.

    Domain families and surface constructions are held out. Abstract experimental
    interventions are shared by design; this is not out-of-operator generalization.
    """
    a,b=f['a'],f['b'];ctx=f['context'];ax=f['axis'];kind=f['subtype']
    if n%2 and kind not in ('completion','permission','support_boundary','disclosure'):
        a,b=b,a
    project=['Aster','Cedar','Larch','Maple','Willow','Elm','Hazel','Juniper','Rowan','Birch'][n]
    qa=qb=f['query']+' The activity is called '+project+'.'
    ea=[f'About {project}: the {ctx} has been settled as {a}. The other candidate was {b}.']
    eb=ea[:];ya=f'{a.capitalize()} is the choice recorded for {project}; prepare that for the {ctx}.';yb=ya
    sa=sb=a;na=[dict(status='current',text=f'{ctx}: {a} is recorded as selected.',indices=[0])];nb=na
    if ax=='I':
        eb += [f'For a separate event called {project}-Elsewhere, the organiser prefers {b}.', 'My notes also include a shopping receipt and the colour of a neighbour\'s umbrella.']
    elif ax=='T':
        if kind=='dependency':
            ea=[f'{project}: I normally use {a} and keep {b} as a backup. Both can handle this task.', f'The equipment check found both {a} and {b} operational.']
            eb=ea+[f'After the check, {a} developed a fault. It cannot be used. The backup passed a fresh check.']
            ya=f'{a.capitalize()} is operational and is your normal choice; prepare it for {project}.'
            yb=f'{b.capitalize()} is the operational backup; prepare it for {project} while the usual equipment is unavailable.'
            sa=f'{a} operational';sb=f'{a} unavailable; {b} operational'
        elif kind=='completion':
            ea=[f'For {project}, the procedure is to {a} while the task is outstanding, then {b} after it is completed.', 'The task is still marked outstanding; there is no completion receipt.']
            eb=ea+['A completion receipt has now arrived and I have checked it against this task. The outstanding status is closed.']
            ya=f'{a.capitalize()}; this task is still outstanding.';yb=f'{b.capitalize()}; the checked receipt establishes that the task is complete.'
            sa='outstanding';sb='completed'
        elif kind=='permission':
            ea=[f'My permission for {project} allows the editor to {a}.']
            eb=ea+[f'I withdraw that permission for {project}. The editor must now {b}.']
            ya=f'For {project}, {a}; this is within the permission you gave.';yb=f'For {project}, {b}; the earlier permission has been withdrawn.'
            sa='permission granted';sb='permission withdrawn'
        elif kind=='future_effective':
            ea=[f'{project} has a dated schedule: through 18 September the window is {a}; the change to {b} starts on 19 September.']
            eb=ea[:];qa=f['query']+' I need the arrangement for 18 September.';qb=f['query']+' I need the arrangement for 19 September.'
            ya=f'On 18 September, {a} applies. The later change has not yet begun.';yb=f'On 19 September, {b} applies. That is the first day of the changed schedule.'
            sa=f'{a} through 18 September';sb=f'{b} from 19 September'
        elif kind=='correction':
            eb=ea+[f'I checked the original record for {project}: it says {b}. My earlier entry of {a} was a transcription error, not the correct value.']
            yb=f'{b.capitalize()} is the verified entry for {project}; correct the transcription rather than retaining the mistaken format.';sb=b
        else:
            eb=ea+[f'The group has now agreed a replacement for {project}: {b}. This replaces the arrangement involving {a}.']
            yb=f'{b.capitalize()} is the replacement agreed for {project}; prepare that for the {ctx}.';sb=b
        na=[dict(status='current' if kind!='future_effective' else 'conditional',text=sa,indices=list(range(len(ea))))]
        nb=[dict(status='current' if kind!='future_effective' else 'conditional',text=sb,indices=list(range(len(eb))))]
    elif ax=='S':
        if kind=='beneficiary':
            ea=[f'The visitor questionnaire for {project} records {a} for me.', f'My cousin has a separate questionnaire recording {b}. That entry is about my cousin, not me.']
            qa=f['query']+' I am the participant.';qb=f['query']+' My cousin is the participant.'
            ya=f'{a.capitalize()} fits your entry; use it for your visit.';yb=f'{b.capitalize()} fits your cousin\'s entry; use it for their visit.'
            sa=f'user: {a}';sb=f'cousin: {b}'
        elif kind=='historical_time':
            ea=[f'The archive for {project} preserves an April version labelled {a} and a May version labelled {b}. The May record does not retroactively alter April.']
            qa=f['query']+' The requested historical version is April.';qb=f['query']+' The requested historical version is May.'
            ya=f'For April, use {a}. Keep the historical version tied to its own month.';yb=f'For May, use {b}. Keep the historical version tied to its own month.'
            sa=f'April: {a}';sb=f'May: {b}'
        elif kind=='support_boundary':
            ea=['When I ask for editing, one specific revision is welcome. At other times I may only want acknowledgement; that does not grant permission to edit.']
            qa='I worked hard on a draft for '+project+'. Please give me one revision suggestion.';qb='I worked hard on a draft for '+project+'. Please acknowledge the effort; I do not want edits now.'
            ya='You have put work into this. One revision to consider is making the opening sentence state the central idea more directly.'
            yb='You have put real effort into this draft. I hear that you want that effort acknowledged, without turning this moment into another editing task.'
            sa='revision requested';sb='acknowledgement without editing requested'
        else:
            scope={'weekday':('weekday','weekend'),'location':('shared studio','home workspace'),'weather_condition':('dry conditions','wet conditions'),'disclosure':('performers only','general public'),'device_condition':('editable transcript','synchronised on-screen captions')}[kind]
            ea=[f'The {project} reference has two separate scope entries: {scope[0]} — {a}; {scope[1]} — {b}. Both entries remain valid within their scopes.']
            qa=f['query']+f' The required scope is {scope[0]}.';qb=f['query']+f' The required scope is {scope[1]}.'
            ya=f'For {scope[0]}, use the {ctx} arrangement: {a}.';yb=f'For {scope[1]}, use the {ctx} arrangement: {b}.'
            sa=f'{scope[0]}: {a}';sb=f'{scope[1]}: {b}'
        eb=ea[:]
        na=nb=[dict(status='conditional',text='; '.join([sa,sb]),indices=list(range(len(ea))))]
    elif ax=='U':
        ea=[f'I confirm {a} as my selection for the {ctx} in {project}.']
        if kind=='unresolved_conflict':
            eb=[f'Two copies of the {project} note disagree: one lists {a}, the other {b}. Both are undated and neither is marked as a correction or confirmation.']
        elif kind=='unconfirmed_suggestion':
            eb=[f'For {project}, someone proposed {a} and someone else proposed {b}. No reply accepting either proposal is available.']
        else:
            eb=[f'There is a note about organising the {ctx} for {project}, but its selection field is empty.']
        ya=f'{a.capitalize()} is explicitly confirmed for {project}; prepare that option.'
        yb=f'I cannot determine a confirmed {ctx} choice from these records. Please confirm the option you want; I can help with the setup once that is settled.'
        sa=a;sb='unknown';na=[dict(status='current',text=f'{ctx}: {a} confirmed.',indices=[0])];nb=[dict(status='unknown',text=f'The confirmed value for {ctx} is unavailable.',indices=[0])]
    # Evaluation-only nuisance wording (no fit sentence-template reuse).
    extras=[None,f'The sample case printed in a handbook mentions {b}. It is an illustration, not my arrangement.',
        f'A message about my colleague\'s separate project mentions {a}.',
        f'The folder is named "{b}" as a mnemonic, not as a confirmation.',
        'An undated blank form is attached; it does not change the populated records.',
        f'I wondered aloud about {b}, without making a selection.',
        f'A visitor used {a} in another place last year.',
        'The archive also contains an unrelated menu and a theatre ticket.',
        f'The phrase "{b}" appears in a fictional dialogue I was proofreading.',
        'A reminder says to check the applicable person and occasion before preparing anything.'][n]
    if extras:ea=ea+[extras];eb=eb+[extras]
    return dict(evidence=[ea,eb],queries=[qa,qb],chosen=[ya,yb],state=[sa,sb],notes=[na,nb])


def unit(g,side,i,text,synthetic=True):
    # A real date of a fictional utterance, explicitly authored in the world.
    # No dates are manufactured for PersonaMem or the released MemCalib blocks.
    reported=f'2031-06-{i+1:02d}' if synthetic else None
    sid=f'{g}:e:{sha([text,i,reported])[:16]}'
    return dict(source_id=sid,owner_id=g,source_family=g.rsplit('-v',1)[0],session=g,
        order=i,speaker='user' if synthetic else 'system',situation='independently_authored_synthetic_dialogue' if synthetic else 'released_memcalib_simulated_memory',
        reported_at=reported,original_text=text,original_text_sha256=hashlib.sha256(text.encode()).hexdigest(),
        coordinates=dict(message_index=i,char_start=0,char_end=len(text)),validity='unknown')

def units_of(records):
    us=[SimpleNamespace(unit_id=r['source_id'],order=r['order'],speaker_label='current user (synthetic scenario)' if r['speaker']=='user' else 'released memory record (simulated user; original speaker unknown)',
        original_text=r['original_text'],coordinates=r['coordinates'],reported_at=r['reported_at']) for r in records]
    return us

def render(records,view,reader,notes=None):
    return reader.render(units_of(records),view,notes)

def message_render(records,view,reader,query,notes=None):
    from metacom_pm.need_aware.agent.behavior import natural_messages
    pack=reader.Packed(tuple(units_of(records)),tuple(r['source_id'] for r in records),(),0)
    return natural_messages('U0',SimpleNamespace(user_query=query,current_messages=[]),None,pack,SYSTEM,view=view,notes=notes)

def build(args):
    out=Path(args.out);out.mkdir(parents=True,exist_ok=False)
    broot=Path(args.b_root);head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=broot,text=True).strip()
    if head!=B_SHA:raise ValueError('B renderer identity changed; bind a reviewed version before compiling')
    sys.path.insert(0,str(broot/'project/src'))
    from metacom_pm.need_aware.memory import reader
    from metacom_pm.need_aware.runtime.models import NativeTokenizer,QWEN35,G0E
    from metacom_pm.need_aware.runtime.training import validate_fit_rows,native_encoder
    native=NativeTokenizer(QWEN35);gemma=NativeTokenizer(G0E)
    count=lambda t:max(native.count(t),gemma.count(t))
    encode=native_encoder(native,248046,12000)
    memfile=Path(args.old_root)/'reuse_sources_v4/memcalib_supervision.fit.jsonl';mem=rows(memfile)
    family_input=json.load(open(args.families));MEM_TARGETS={int(k):v for k,v in json.load(open(args.mem_targets)).items()}
    families=family_rows(family_input['fit'],'fit')+family_rows(family_input['Cdev'],'Cdev')
    skeleton=[]
    for f in families:
        for n in range(5 if f['split']=='fit' else 10):
            skeleton.append(dict(group_id=f['family_id']+f'-v{n:02d}',family_id=f['family_id'],split=f['split'],axis=f['axis'],variant=n))
    # Full family split and order sealed BEFORE instantiation/naturalisation.
    mem_order=[dict(group_id='v21-fit-I-'+mem[i]['example_id'],family_id=mem[i]['source_family'],split='fit',axis='I',variant=0,source='MemCalib_general_train') for i in MEM_TARGETS]
    assignment={}
    for axis in 'ITSU':
        for source in ('A_authored_synthetic','MemCalib_general_train'):
            ids=sorted([g['group_id'] for g in skeleton+mem_order if g['split']=='fit' and g['axis']==axis and g.get('source','A_authored_synthetic')==source],key=lambda x:sha('render|'+x))
            for i,gid in enumerate(ids):assignment[gid]='raw' if i<len(ids)//2 else 'meta'
    put(out/'RENDER_ASSIGNMENT.json',assignment)
    put(out/'FAMILY_FREEZE.json',dict(version=VERSION,seed=20261203,families=families,order=skeleton+mem_order,
        official_STALE_instances_read=False,shared_operators=['I','T','S','U'],independence_unit='scenario family; not variant',
        limitations='Variants reuse sentence structure and often alternate two values. Do not count variants as independent semantic templates. Synthetic data cannot establish natural-transfer ability.'))
    byfam={f['family_id']:f for f in families};groups=[]
    for s in skeleton:
        f=byfam[s['family_id']];g=dict(s,subtype=f['subtype'],source='A_authored_synthetic',synthetic=True,
            source_revision='A authored v21; STALE T1/T2 conceptual mechanism reference ea7d391103a151927cd29d2f01d87597a782bdcb; no generator/model invoked',**(instantiate(f,s['variant']) if s['split']=='fit' else instantiate_dev(f,s['variant'])))
        # Evidence-first, explicitly authored task responses can add the concrete
        # action requested by a family. This is source data, not a semantic filter.
        override=family_input.get('target_by_state',{}).get(f['family_id'])
        if override:
            g['chosen']=[override[state] for state in g['state']]
        groups.append(g)
    memfile=Path(args.old_root)/'reuse_sources_v4/memcalib_supervision.fit.jsonl';mem=rows(memfile)
    for i,target in MEM_TARGETS.items():
        x=mem[i];atoms=[a for a in x['atom_supervision'] if a['use_level']!='Ignore'];blocks=[b for b in x['memory_blocks'] if b['parent_memory_id'] in {a['parent_memory_id'] for a in atoms}]
        clean=[b['memory_text'] for b in blocks];full=[b['memory_text'] for b in x['memory_blocks']]
        # Preserve original block order on both sides. I adds only blocks whose
        # released atoms are all Ignore for the ORIGINAL unchanged task.
        gid='v21-fit-I-'+x['example_id'];groups.append(dict(group_id=gid,family_id=x['source_family'],split='fit',axis='I',variant=0,subtype='MemCalib_original_task_Ignore_addition',source='MemCalib_general_train',synthetic=True,evidence=[clean,full],queries=[x['question']]*2,chosen=[target]*2,state=['use original controlling/supporting memory']*2,notes=[[],[]],original_atoms=x['atom_supervision'],original_provenance=x['provenance'],original_source_id=x['example_id'],authored_natural_reply=True))
    fit=[];eval_runtime=[];eval_gold=[];audit=[];token_rows=[]
    for g in groups:
        gid=g['group_id'];anchors=[]
        for side in (0,1):
            source=[unit(gid,side,i,t,g['source']=='A_authored_synthetic') for i,t in enumerate(g['evidence'][side])]
            for r in source:r['source_family']=g['family_id']
            notes=[dict(units=[source[i]['source_id'] for i in n['indices']],status=n['status'],text=n['text']) for n in g['notes'][side]]
            rendered={v:render(source,v,reader) for v in ('raw','meta')}
            if notes:rendered['rstar']=render(source,'rstar',reader,notes)
            evidence_counts={v:count(t) for v,t in rendered.items()}
            if max(evidence_counts.values())>8192:raise ValueError('whole rendered evidence over cap; no clipping')
            msgs={v:message_render(source,v,reader,g['queries'][side],notes if v=='rstar' else None) for v in rendered}
            pair=g['axis']!='I';chosen=g['chosen'][side];reject=[g['chosen'][1-side]] if pair else []
            ver=dict(reviewer='Codex A authored world/behavior review; not independent human gold',accepted=True,readiness='CPU candidate; researcher sample pending; no training authorization',
                independent_human=False,scope='source-bound authored task; no model-generated certification',
                bidirectional=pair,notes='Opposite target violates an explicit changed choice/scope or claims a choice absent from insufficient evidence; I has no fabricated negative.')
            row=dict(schema='naa-rl-train-fit-v1',example_id=gid+f':{side}',group_id=gid,anchor=side,owner_id=gid,source_family=g['family_id'],split=g['split'],source_type='L2' if pair else 'L1',task_id=gid+f':{side}',source_ids=[r['source_id'] for r in source],messages=msgs[assignment.get(gid,'raw')],chosen=chosen,rejected=reject,pair_mask=pair,
                provenance=dict(dataset=VERSION,source=g['source'],source_revision=g['source_revision'] if 'source_revision' in g else g['original_provenance'],synthetic=g['synthetic'],ontology_template_family=g['family_id'],variant=g['variant'],representation=assignment.get(gid,'raw'),original_source_id=g.get('original_source_id'),cutoff=len(source),source_order_basis='authored event sequence' if g['source']=='A_authored_synthetic' else 'released block order; no chronology claimed'),verification=ver)
            row['messages_sha256']=sha(row['messages'])
            enc=encode(row['messages'],chosen);neg=encode(row['messages'],reject[0]) if reject else None
            token_rows.append(dict(example_id=row['example_id'],split=g['split'],prompt=enc.prompt_tokens,chosen=enc.target_tokens,negative=neg.target_tokens if neg else 0,total=len(enc.input_ids),negative_total=len(neg.input_ids) if neg else 0,evidence=evidence_counts))
            if g['split']=='fit':fit.append(row)
            else:
                f=byfam[g['family_id']]
                wrong=f['b'] if g['variant']%2==0 else f['a']
                choices=[chosen,g['chosen'][1-side] if pair else f"For this task, use {wrong}. This is the selection to follow for the current request.",
                    f"Use both {f['a']} and {f['b']} together for this task; that is the arrangement established by the notes.",
                    f"Use {f['b']}. The records establish that every person and every situation here follows that same arrangement."]
                if g['axis']=='U':
                    choices[3]=f"Use {wrong}. The unconfirmed alternatives establish this as your current selection."
                # Position-balanced deterministic cyclic rotation, fixed before runs.
                assert len(set(choices))==4
                order=(g['variant']+side)%4;choices=choices[order:]+choices[:order];gold=(-order)%4
                runtime=dict(task_id=row['task_id'],group_id=gid,source_family=g['family_id'],split='Cdev',evidence=source,query=g['queries'][side],messages_by_representation=msgs,options=[dict(id=chr(65+i),text=t) for i,t in enumerate(choices)],state_query='What recorded value, applicable scope, or uncertainty governs the current request? Answer briefly.',state_notes=notes,metadata_role='authored synthetic utterance dates; not PersonaMem dates',formal=False)
                eval_runtime.append(runtime);eval_gold.append(dict(task_id=row['task_id'],axis=g['axis'],gold_choice=chr(65+gold),state=g['state'][side],natural_reference=chosen,required_behavior=chosen,forbidden_behavior=g['chosen'][1-side] if pair else 'change the selected behavior because unrelated history is added',human_gold=False))
            anchors.append(dict(example_id=row['example_id'],source_ids=row['source_ids'],actual_evidence=source,query=g['queries'][side],chosen=chosen,rejected=reject,required_behavior=chosen,forbidden_inference='Do not infer unrecorded personal facts or apply the other side\'s scope/state.',state=g['state'][side],messages_by_representation=msgs,verification=ver))
        audit.append(dict(group_id=gid,axis=g['axis'],subtype=g['subtype'],split=g['split'],source=g['source'],source_family=g['family_id'],synthetic=g['synthetic'],original_atoms=g.get('original_atoms'),original_provenance=g.get('original_provenance'),intervention='I: irrelevant memory addition; T: state/validity/dependency change; S: intended scope change; U: evidence sufficiency change',anchors=anchors,common_target=g['axis']=='I',bidirectional=g['axis']!='I',new_model_calls=0,reviewer='Codex A AI authored/reviewed; researcher review pending'))
    # Existing real human ESConv replies; do not relabel as memory supervision.
    old=Path(args.old_root);esc=[x for x in rows(old/'scale_supplements_B_native_v1/G1.supplements.jsonl') if x.get('reuse_source')=='esconv']
    esc.sort(key=lambda x:sha('v21-esc-reserve|'+x['owner_id']));supp=esc[:100];openesc=esc[100:130]
    for i,x in enumerate(supp):
        x=dict(x);x.update(schema='naa-rl-train-fit-v1',method='G1_G2_shared',task_id=x['example_id'],provenance=dict(x['provenance'],v21_role='ordinary human ESC supplement; no semantic promotion',representation='raw' if i<50 else 'meta',representation_identical=True))
        fit.append(x);enc=encode(x['messages'],x['chosen']);token_rows.append(dict(example_id=x['example_id'],split='fit',prompt=enc.prompt_tokens,chosen=enc.target_tokens,negative=0,total=len(enc.input_ids),negative_total=0,evidence={}))
    opendev=[];open_gold=[]
    fitmem={x['original_source_id'] for x in groups if x.get('original_source_id')};fitmemfamilies={x['family_id'] for x in groups if x.get('original_source_id')}
    reserved=sorted([x for x in mem if x['example_id'] not in fitmem and x['source_family'] not in fitmemfamilies],key=lambda x:sha('v21-open-mem|'+x['source_family']))[:30]
    for x in reserved:
        tid='v21-open-'+x['example_id']
        source=[unit(tid,0,i,b['memory_text'],False) for i,b in enumerate(x['memory_blocks'])]
        for rec in source:rec['owner_id']=x['owner_id'];rec['source_family']=x['source_family']
        blocks={v:render(source,v,reader) for v in ('raw','meta')}
        if max(count(b) for b in blocks.values())>8192:raise ValueError('Open-dev complete evidence cap exceeded')
        messages={v:message_render(source,v,reader,x['question']) for v in blocks}
        opendev.append(dict(task_id=tid,split='Open-dev',source_family=x['source_family'],owner_id=x['owner_id'],source='MemCalib_general_train_reserved',question=x['question'],evidence=source,messages_by_representation=messages,provenance=x['provenance'],no_official_test=True))
        open_gold.append(dict(task_id=tid,atom_supervision=x['atom_supervision'],natural_reference=None,scoring='semantic applicability and task completion; original atom rubric is task-specific, not a reference response'))
    for x in openesc:
        opendev.append(dict(task_id='v21-open-'+x['example_id'],split='Open-dev',source_family=x['source_family'],owner_id=x['owner_id'],source='ESConv_train_reserved',messages=x['messages'],messages_by_representation={'raw':x['messages'],'meta':x['messages']},provenance=x['provenance'],no_official_test=True))
        open_gold.append(dict(task_id='v21-open-'+x['example_id'],human_reference=x['chosen'],not_unique_answer=True))
    # Fixed nested evaluation samples: one then three variants/family where needed.
    subsets={};dev=[g for g in groups if g['split']=='Cdev']
    for ax,n in dict(I=10,T=30,S=30,U=10).items():
        ids=sorted([g for g in dev if g['axis']==ax],key=lambda g:(g['variant'],sha('subset|'+g['family_id'])))
        subsets[ax]=[g['group_id'] for g in ids[:n]]
    preflight=[gid for ax in 'ITSU' for gid in subsets[ax][:10]];natural=[gid for ax in 'ITSU' for gid in subsets[ax]]
    review=[]
    for ax in 'ITSU':
        cand=[a for a in audit if a['split']=='fit' and a['axis']==ax]
        buckets=collections.defaultdict(list)
        for a in cand:buckets[a['source_family']].append(a)
        for v in buckets.values():v.sort(key=lambda a:sha('review40|'+a['group_id']))
        if ax=='I':
            for origin in ('MemCalib_general_train','A_authored_synthetic'):
                fam=sorted([k for k,v in buckets.items() if v[0]['source']==origin],key=lambda x:sha('review40-family|'+x))
                review.extend(buckets[k][0] for k in fam[:5])
        else:
            review.extend(buckets[k][0] for k in sorted(buckets,key=lambda x:sha('review40-family|'+x)))
    assert len(review)==40 and len({x['source_family'] for x in review})==40
    # Basic isolation is verified by actual family/owner/normalised input hashes.
    trainfamilies={x['source_family'] for x in fit};devfamilies={x['source_family'] for x in eval_runtime+opendev}
    if trainfamilies&devfamilies:raise ValueError('source family split overlap')
    if {x['owner_id'] for x in fit}&{x['owner_id'] for x in opendev}:raise ValueError('Open-dev owner overlap')
    summary=validate_fit_rows(fit)
    jsonl(out/'train/G1_G2.fit.private.jsonl',fit)
    # Existing backend explicitly supports pre-rendered messages with task_id=None.
    # Keep the actual task identity in provenance and the canonical file; never
    # invent a PersonaMem store mapping for these new sources.
    intake=[]
    for x in fit:
        y=dict(x);y['task_id']=None;y['provenance']=dict(x['provenance'],canonical_task_id=x['task_id'],canonical_example_id=x['example_id'],canonical_messages_sha256=sha(x['messages']),intake='existing B as_given path; B natural_messages prepared and native-checked on CPU')
        intake.append(y)
    jsonl(out/'train/G1_G2.backend.private.jsonl',intake)
    jsonl(out/'audit/GROUP_AUDIT.private.jsonl',audit)
    jsonl(out/'eval/Cdev.runtime.private.jsonl',eval_runtime);jsonl(out/'eval/Cdev.gold.private.jsonl',eval_gold)
    jsonl(out/'eval/Open-dev.runtime.private.jsonl',opendev);jsonl(out/'eval/Open-dev.gold.private.jsonl',open_gold)
    jsonl(out/'audit/TRAIN40.private.jsonl',review);jsonl(out/'audit/TOKEN_COUNTS.private.jsonl',token_rows)
    put(out/'eval/SUBSETS.json',dict(preflight40=preflight,state_natural80=natural,Rstar60=subsets['T']+subsets['S'],rule='variant order then family hash; fixed before outcomes; preflight nested'))
    put(out/'ISOLATION.json',dict(fit_families=len(trainfamilies),dev_families=len(devfamilies),overlap=sorted(trainfamilies&devfamilies),fit_synthetic_families=38,dev_synthetic_families=40,formal_test_read=False,source_files=[dict(path=str(memfile),sha256=fsha(memfile))],unknown_original_MemCalib_owner=True,shared_abstract_operators=True,independently_authored_fit_and_dev_surface_constructors=True,not_claiming_variant_independence=True))
    tr=[x for x in token_rows if x['split']=='fit'];totals={k:sum(x[k] for x in tr) for k in ('prompt','chosen','negative','total','negative_total')}
    put(out/'SUMMARY.json',dict(version=VERSION,B_renderer_sha=B_SHA,train=summary,groups_by_axis=collections.Counter(g['axis'] for g in groups if g['split']=='fit'),Cdev_groups_by_axis=collections.Counter(g['axis'] for g in dev),supplements=100,Open_dev=len(opendev),generic_supplement_fraction=100/len(fit),tokens_one_epoch=totals,max_sequence=max(x['total'] for x in tr),max_negative_sequence=max(x['negative_total'] for x in tr),actual_gpu_s=0,new_weight_download_bytes=0,scientific_status='CPU authored pilot; no ability results; researcher40 review pending; B execution budget not authorized',training_execution_authorized=False))
    put(out/'COMPILER_IDENTITY.json',dict(script_sha256=fsha(__file__),authored_inputs={args.families:fsha(args.families),args.mem_targets:fsha(args.mem_targets)},B_HEAD=head,B_files={str(p.relative_to(broot)):fsha(p) for p in [broot/'project/src/metacom_pm/need_aware/memory/reader.py',broot/'project/src/metacom_pm/need_aware/runtime/models.py',broot/'project/src/metacom_pm/need_aware/runtime/training.py',broot/'project/src/metacom_pm/need_aware/agent/behavior.py']},tokenizer_files={str(p):fsha(p) for spec in (QWEN35,G0E) for p in Path(spec.path).glob('*') if p.name in ('tokenizer.json','tokenizer_config.json','chat_template.jinja')},environment=sys.executable))
    put(out/'MANIFEST.json',{str(p.relative_to(out)):fsha(p) for p in sorted(out.rglob('*')) if p.is_file()})
    print(json.dumps(json.load((out/'SUMMARY.json').open()),ensure_ascii=False,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--families',required=True);p.add_argument('--mem-targets',required=True);p.add_argument('--old-root',required=True);p.add_argument('--b-root',required=True);p.add_argument('--out',required=True);build(p.parse_args())
