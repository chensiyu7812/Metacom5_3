"""Versioned multi-candidate skills using NAA's existing CPU BM25 implementation.

Only reviewed procedures may be delivered. Discovery ranking is NOT applicability.
S1/S2/S3 retain the whole method, including entry/exclusion/stop conditions.
The caller supplies a fresh LegalScope on every operation (including render).

B revision (2026-12-01) of A's draft; the release fields are unchanged except `steps[].kind`:
  * step provenance follows MASTER_PLAN 4.2.3 (quotation / adaptation / safety_guardrail / research_assumption);
    only quotation and adaptation are bound to a source span, the other two must not claim one;
  * the Generator sees natural-language views without internal skill / step / span IDs (4.2.4); IDs stay in trace;
  * S3 = S2 + a binding block that POINTS to records already delivered in the same packet (no copied text), so
    S2 vs S3 differs only by the binding, never by extra personal content (4.2.5);
  * shortlist query = visible user turns + current request (the B1 query policy); zero-overlap candidates are not
    ranked (NONE instead of an arbitrary ID order);
  * verify_documents(): every span must be found in its registered source document under one declared
    normalisation (legacy spans: 5/23 were not verbatim).
A review RC-A1..A4 (16:10 JST) applied: the host passes the frozen release digest and the source documents; nothing is
legal unless that digest matches AND every span is located; a source row keeps the original file-byte SHA
(document_sha256) apart from the extracted-text SHA (extracted_text_sha256); an S3 binding must match id + identity of a
record delivered in the same packet with one-to-one labels; the binding text never relabels who said a record.
"""
from copy import deepcopy
import hashlib
import html
import re

from ..agent.retrieval import _BM25, _GE2Config
from ..data.contracts import digest, text_hash
from .contracts import Evidence, exact

PROTOCOL_V1 = 'naa-rc-skill-release-v1'      # historical / audit only: never runtime-legal
PROTOCOL = 'naa-rc-skill-release-v2'         # researcher adjustment 2026-12-01 evening (three statuses)
STATUSES_V1 = ('draft', 'rejected', 'qualified', 'retired')
EXPLORATORY, REVIEWED = 'exploratory_candidate', 'reviewed_research_skill'
STATUSES = ('draft', 'rejected', EXPLORATORY, REVIEWED, 'retired')
REVIEW_FIELDS_V1 = ('reviewer_id', 'kind', 'role', 'decision', 'evidence_ref')
REVIEW_FIELDS = REVIEW_FIELDS_V1 + ('scope',)
REVIEW_KINDS = ('human', 'ai')
DECISIONS = ('accept', 'revise', 'reject')
ROLES = ('source_fidelity', 'researcher_use_confirmation', 'source_reviewer', 'independent_reviewer')
HUMAN_ROLES = ('researcher_use_confirmation', 'source_reviewer', 'independent_reviewer')
RENDER_VERSION = 'naa-rc-skill-render-v1'
RIGHTS = ('research', 'inference', 'training', 'adaptation', 'redistribution')
SKILL_FIELDS = ('skill_id', 'version', 'family_id', 'status', 'content_type', 'purpose',
                'entry_conditions', 'required_inputs', 'exclusions', 'stop_conditions',
                'steps', 'execution_checks', 'allowed_adaptations', 'risk_class', 'source_spans',
                'reviews', 'method_sha256')
SOURCE_FIELDS = ('span_id', 'source_id', 'document_sha256', 'extracted_text_sha256', 'locator', 'text', 'span_sha256',
                 'rights')
SOURCED_KINDS = ('quotation', 'adaptation')
UNSOURCED_KINDS = ('safety_guardrail', 'research_assumption')
STEP_KINDS = SOURCED_KINDS + UNSOURCED_KINDS
MODES = ('S1', 'S2', 'S3')
NORMALISATION = ('html-tags-stripped+entities+typographic-quotes-dashes+fi-fl-ligatures+whitespace'
                 '+no-space-inside-brackets-or-before-closing-punctuation-v2')


def method_digest(skill):
    return digest({k: v for k, v in skill.items() if k != 'method_sha256'})


CONTENT_EXCLUDED = ('status', 'reviews', 'method_sha256')


def content_digest(skill):
    """Content-only identity: everything the method says and binds, without its status / review records. A genuine
    use confirmation changes status + reviews only, so a proposal and its confirmed release share this digest."""
    return digest({k: v for k, v in skill.items() if k not in CONTENT_EXCLUDED})


def _strings(value, *, nonempty=True):
    return (isinstance(value, list) and (bool(value) or not nonempty)
            and all(isinstance(x, str) and bool(x.strip()) for x in value))


def normalise(text):
    """The ONE declared normalisation used to locate a span in its source document."""
    text = html.unescape(re.sub(r'<[^>]+>', ' ', text))
    for a, b in (('’', "'"), ('‘', "'"), ('“', '"'), ('”', '"'), ('–', '-'),
                 ('—', '-'), ('ﬁ', 'fi'), ('ﬂ', 'fl'), (' ', ' ')):
        text = text.replace(a, b)
    text = re.sub(r'\s+', ' ', text)
    # v2 (RC-D1): a tag boundary can leave "Chapter 3 )." -- spacing next to punctuation only; no word is touched.
    text = re.sub(r'\s+([)\]},.;:!?])', r'\1', text)
    text = re.sub(r'([(\[{])\s+', r'\1', text)
    return text.strip()


def _join(items):
    return '; '.join(x.strip().rstrip('.;') for x in items) + '.'


def _sha(x):
    return len(x) == 64 and all(c in '0123456789abcdef' for c in x) if isinstance(x, str) else False


class SkillProvider:
    def __init__(self, release, *, expected_sha256=None, documents=None):
        """expected_sha256: release digest pinned by the host freeze. documents: {document_sha256: {'raw': bytes,
        'text': extracted text}}. Without both (or if any span is not located) the structure is still checked but no
        skill is legal, so catalog() is empty and load()/render() refuse."""
        exact(release, ('protocol', 'release_id', 'status', 'skills', 'sources'))
        if release['protocol'] not in (PROTOCOL, PROTOCOL_V1) or release['status'] not in ('draft', 'released'):
            raise ValueError('skill release protocol/status')
        self.protocol = release['protocol']
        self._release = deepcopy(release)
        self.release_id = release['release_id']
        self.release_sha256 = digest(release)
        if expected_sha256 is not None and expected_sha256 != self.release_sha256:
            raise ValueError('release differs from the digest pinned by the host freeze')
        self._sources, self._skills = {}, {}
        for s in self._release['sources']:
            exact(s, SOURCE_FIELDS)
            if s['span_id'] in self._sources or text_hash(s['text']) != s['span_sha256']:
                raise ValueError('source span duplicate/hash mismatch')
            if not _sha(s['document_sha256']) or not _sha(s['extracted_text_sha256']) or not s['locator'] or not s['source_id']:
                raise ValueError('document identity/locator required')
            exact(s['rights'], RIGHTS)
            for right in s['rights'].values():
                exact(right, ('status', 'evidence'))
                if right['status'] not in ('allowed', 'denied', 'unknown'):
                    raise ValueError('rights status')
                if right['status'] != 'unknown' and not right['evidence']:
                    raise ValueError('rights evidence missing')
            self._sources[s['span_id']] = s
        for s in self._release['skills']:
            exact(s, SKILL_FIELDS)
            key = (s['skill_id'], s['version'])
            if key in self._skills or s['method_sha256'] != method_digest(s):
                raise ValueError('method duplicate/hash mismatch')
            if s['status'] not in (STATUSES if self.protocol == PROTOCOL else STATUSES_V1):
                raise ValueError('skill status')
            if s['content_type'] != 'procedure' or s['risk_class'] != 'low_risk_text_support':
                raise ValueError('runtime accepts low-risk procedures only')
            for field in ('entry_conditions', 'required_inputs', 'exclusions', 'stop_conditions',
                          'execution_checks', 'allowed_adaptations', 'source_spans'):
                if not _strings(s[field], nonempty=field != 'required_inputs'):
                    raise ValueError('method field: ' + field)
            if len(set(s['required_inputs'])) != len(s['required_inputs']):
                raise ValueError('duplicate input slot')
            if any(ref not in self._sources for ref in s['source_spans']):
                raise ValueError('unknown source span')
            ids = set()
            if not s['steps']:
                raise ValueError('no method steps')
            for step in s['steps']:
                exact(step, ('step_id', 'text', 'source_span', 'kind'))
                if (not step['step_id'] or step['step_id'] in ids or not isinstance(step['text'], str)
                        or not step['text'].strip() or step['kind'] not in STEP_KINDS):
                    raise ValueError('unbound or duplicate step')
                if step['kind'] in SOURCED_KINDS and step['source_span'] not in s['source_spans']:
                    raise ValueError('quotation/adaptation step must name one of the skill source spans')
                if step['kind'] in UNSOURCED_KINDS and step['source_span'] is not None:
                    raise ValueError('guardrail/assumption steps must not claim a source span')
                if step['kind'] == 'quotation' and step['text'] not in self._sources[step['source_span']]['text']:
                    raise ValueError('quotation absent from source span')
                ids.add(step['step_id'])
            if not any(step['kind'] in SOURCED_KINDS for step in s['steps']):
                raise ValueError('a procedure needs at least one source-bound step')
            for review in s['reviews']:
                exact(review, REVIEW_FIELDS if self.protocol == PROTOCOL else REVIEW_FIELDS_V1)
                if self.protocol == PROTOCOL:
                    if (review['kind'] not in REVIEW_KINDS or review['role'] not in ROLES
                            or review['decision'] not in DECISIONS or not review['reviewer_id'] or not review['evidence_ref']):
                        raise ValueError('review kind/role/decision/identity')
                    if review['role'] in HUMAN_ROLES and review['kind'] != 'human':
                        raise ValueError('an AI review can never hold a human role')
            if self.protocol == PROTOCOL:
                self._check_status(s)
            elif s['status'] == 'qualified':
                reviews = [r for r in s['reviews'] if r['kind'] == 'human'
                           and r['decision'] == 'accept' and r['evidence_ref'] and r['reviewer_id']]
                primary = {r['reviewer_id'] for r in reviews if r['role'] == 'source_reviewer'}
                independent = {r['reviewer_id'] for r in reviews if r['role'] == 'independent_reviewer'}
                if not any(a != b for a in primary for b in independent):
                    raise ValueError('qualified requires distinct human source/independent reviews')
            self._skills[key] = s
        self.document_check = self.verify_documents(documents) if documents is not None else None
        self.admitted = (expected_sha256 is not None and self.document_check is not None
                         and self.document_check['all_located'])

    @staticmethod
    def _accepted(skill, role, kind=None):
        return [r for r in skill['reviews'] if r['role'] == role and r['decision'] == 'accept'
                and (kind is None or r['kind'] == kind)]

    def _check_status(self, s):
        """v2 status requirements (researcher 2026-12-01): structure, rights and span location are checked elsewhere;
        here only the recorded reviews. Records are taken as written -- the code cannot make a review real."""
        if s['status'] not in (EXPLORATORY, REVIEWED):
            return
        if any(r['decision'] == 'reject' for r in s['reviews']):
            raise ValueError('a rejected review blocks exploratory/reviewed status')
        if not self._accepted(s, 'source_fidelity'):
            raise ValueError('exploratory/reviewed status needs an accepted source-fidelity cross-check (human or AI)')
        if not any(r['scope'] for r in self._accepted(s, 'researcher_use_confirmation', 'human')):
            raise ValueError('exploratory/reviewed status needs the researcher confirmation for a named experiment')
        if s['status'] == REVIEWED:
            primary = {r['reviewer_id'] for r in self._accepted(s, 'source_reviewer', 'human')}
            independent = {r['reviewer_id'] for r in self._accepted(s, 'independent_reviewer', 'human')}
            if not any(a != b for a in primary for b in independent):
                raise ValueError('reviewed_research_skill requires distinct human source/independent reviews')

    # ------------------------------------------------------------------ host checks
    def verify_documents(self, documents):
        """documents: {document_sha256: {'raw': original file bytes, 'text': extracted text}}. Per-span status; never
        edits the release. verbatim = exact substring of the extracted text; normalised = found only after
        NORMALISATION; absent / document_missing / document_hash_mismatch (bytes) / extracted_text_mismatch.
        Mechanical location only: it says nothing about whether the span is the right method boundary."""
        out = {}
        for sid, s in sorted(self._sources.items()):
            d = documents.get(s['document_sha256'])
            doc = d.get('text') if isinstance(d, dict) else None
            if d is None:
                out[sid] = 'document_missing'
            elif not isinstance(d.get('raw'), bytes) or hashlib.sha256(d['raw']).hexdigest() != s['document_sha256']:
                out[sid] = 'document_hash_mismatch'
            elif not isinstance(doc, str) or text_hash(doc) != s['extracted_text_sha256']:
                out[sid] = 'extracted_text_mismatch'
            elif s['text'] in doc:
                out[sid] = 'verbatim'
            elif normalise(s['text']) in normalise(doc):
                out[sid] = 'normalised'
            else:
                out[sid] = 'absent'
        return dict(normalisation=NORMALISATION, spans=out,
                    all_located=all(v in ('verbatim', 'normalised') for v in out.values()))

    def _legal(self, skill, scope, mode='S2'):
        """v2 only. The experiment (scope.experiment) admits a declared set of statuses; the researcher confirmation must
        name that experiment."""
        if self._release['status'] != 'released' or skill['status'] not in scope.admit_statuses:
            return False
        if not any(r['scope'] == scope.experiment
                   for r in self._accepted(skill, 'researcher_use_confirmation', 'human')):
            return False
        return self._legal_sources(skill, scope, mode)

    def proposal_missing(self, skill, scope, mode='S2'):
        """RC-A10: what still separates this skill from runtime legality for scope.experiment. Every source, rights,
        location, structure and fidelity check must already hold; only the genuine researcher use confirmation (and the
        resulting status / release state) may be missing. Raises if anything else is missing."""
        if skill['status'] not in ('draft', EXPLORATORY, REVIEWED):
            raise ValueError('a rejected / retired skill is never proposed')
        if not self._legal_sources(skill, scope, mode):
            raise ValueError('proposal refused: release digest, located documents, permitted source or rights')
        if any(r['decision'] == 'reject' for r in skill['reviews']) or not self._accepted(skill, 'source_fidelity'):
            raise ValueError('proposal refused: no accepted source-fidelity cross-check')
        missing = []
        if not any(r['scope'] == scope.experiment for r in self._accepted(skill, 'researcher_use_confirmation', 'human')):
            missing.append('researcher_use_confirmation:' + scope.experiment)
        if skill['status'] not in scope.admit_statuses:
            missing.append('status_admitted_by_experiment')
        if self._release['status'] != 'released':
            missing.append('release_status_released')
        return missing

    def _legal_sources(self, skill, scope, mode):
        if not self.admitted or self.protocol != PROTOCOL or skill['skill_id'] in scope.revoked_ids:
            return False
        for ref in skill['source_spans']:
            s = self._sources[ref]
            if s['source_id'] not in scope.permitted_skill_sources or s['source_id'] in scope.revoked_ids or ref in scope.revoked_ids:
                return False
            needed = ('research', 'inference') if mode == 'S1' else ('research', 'inference', 'adaptation')
            if any(s['rights'][right]['status'] != 'allowed' for right in needed):
                return False
        return True

    # ------------------------------------------------------------------ discovery
    def catalog(self, scope):
        return [dict(skill_id=s['skill_id'], version=s['version'], family_id=s['family_id'], purpose=s['purpose'],
                     entry_conditions=s['entry_conditions'], exclusions=s['exclusions'],
                     required_inputs=s['required_inputs'], risk_class=s['risk_class'], status=s['status'],
                     availability='legal_not_semantically_qualified_for_task')
                for _, s in sorted(self._skills.items()) if self._legal(s, scope)]

    @staticmethod
    def catalog_document(entry):
        """What discovery indexes: purpose, use / do-not-use conditions and input slots (no IDs, no JSON keys)."""
        return '\n'.join([entry['purpose'], *entry['entry_conditions'], *entry['exclusions'], *entry['required_inputs']])

    @staticmethod
    def catalog_text(entries):
        """CatalogView for a selector prompt. Labels K1.. are local to one prompt; the map is returned for parsing."""
        labels, lines = {}, []
        for i, e in enumerate(entries, 1):
            labels[f'K{i}'] = (e['skill_id'], e['version'])
            lines.append(f'- K{i}: {e["purpose"].strip()} Use only when: {_join(e["entry_conditions"])} '
                         f'Do not use when: {_join(e["exclusions"])}')
        return '\n'.join(lines), labels

    def shortlist(self, task, scope, *, top_k=3, keep_zero=False):
        if task.owner != scope.owner or task.cutoff != scope.cutoff or not 1 <= top_k <= 8:
            raise ValueError('task/scope or candidate budget')
        cat = self.catalog(scope)
        docs = {(s['skill_id'], s['version']): self.catalog_document(s) for s in cat}
        query = '\n'.join([c for r, c in task.recent if r == 'user'] + [task.query])
        bm25 = _BM25(docs, _GE2Config()) if docs else None
        scores = {k: bm25.score(k, query) for k in docs}
        ranked = [k for k in sorted(docs, key=lambda key: (-scores[key], key)) if keep_zero or scores[k] > 0][:top_k]
        return dict(candidates=[dict(skill_id=k[0], version=k[1], score=scores[k]) for k in ranked],
                    none_allowed=True, ranking='existing_naa_bm25', applicability='unknown',
                    query_sha256=text_hash(query), catalog_size=len(cat), zero_overlap_excluded=not keep_zero,
                    release_sha256=self.release_sha256)

    def load(self, skill_id, version, scope, *, mode='S2'):
        if mode not in MODES:
            raise ValueError('view mode')
        try:
            s = self._skills[(skill_id, version)]
        except KeyError as exc:
            raise ValueError('unknown skill/version') from exc
        if not self._legal(s, scope, mode):
            raise ValueError('unqualified, unauthorized or revoked skill/source')
        return deepcopy(s)

    # ------------------------------------------------------------------ MethodView / S1 / S3
    def _views(self, skill, mode):
        head = [skill['purpose'].strip(), 'Use only when: ' + _join(skill['entry_conditions'])]
        if skill['required_inputs']:
            head.append('Needs to know: ' + _join(skill['required_inputs']))
        if mode == 'S1':
            body = 'Method as written in the source:\n' + '\n\n'.join(
                self._sources[r]['text'].strip() for r in skill['source_spans'])
        else:
            body = 'Steps:\n' + '\n'.join(f'{i}. {s["text"].strip()}' for i, s in enumerate(skill['steps'], 1))
        tail = ['Do not use when: ' + _join(skill['exclusions']),
                'Stop or change approach when: ' + _join(skill['stop_conditions']),
                'Done well when: ' + _join(skill['execution_checks']),
                'Allowed changes: ' + _join(skill['allowed_adaptations'])]
        return '\n'.join(head), body, '\n'.join(tail)

    def preview(self, skill_id, version, *, mode='S2', count_tokens=None):
        """Review-pack only: the exact S1/S2 text a Generator WOULD see, for any status (draft included). Never called
        by the compiler or runner; the result is marked preview_only and carries no delivery trace."""
        if mode not in ('S1', 'S2'):
            raise ValueError('preview covers S1/S2 (S3 needs a real packet)')
        try:
            skill = self._skills[(skill_id, version)]
        except KeyError as exc:
            raise ValueError('unknown skill/version') from exc
        head, body, tail = self._views(skill, mode)
        text = head + '\n' + body + '\n' + tail
        return dict(preview_only=True, runtime_legal=False, skill_id=skill_id, version=version, status=skill['status'],
                    mode=mode, text=text, tokens=count_tokens(text) if count_tokens else None,
                    step_provenance={k: sum(x['kind'] == k for x in skill['steps']) for k in STEP_KINDS})

    def render(self, skill_id, version, scope, *, mode='S2', bound_inputs=None, delivered=None,
               count_tokens, budget, selected_step_ids=None, user_declined=False):
        """bound_inputs (S3 only): {slot: Evidence}. delivered: {evidence_id: {'label': 'H3', 'identity': ...}} for
        EVERY record of the same packet; each binding must match id + identity there. The binding never copies text."""
        if skill_id is None or user_declined:
            return None, dict(delivered=False, reason='user_declined' if user_declined else 'NONE',
                              release_sha256=self.release_sha256)
        skill = self.load(skill_id, version, scope, mode=mode)
        return self._render(skill, scope, mode=mode, bound_inputs=bound_inputs, delivered=delivered,
                            count_tokens=count_tokens, budget=budget, selected_step_ids=selected_step_ids)

    def proposal_render(self, skill_id, version, scope, *, mode='S2', bound_inputs=None, delivered=None,
                        count_tokens, budget, selected_step_ids=None, user_declined=False):
        """RC-A10 (non-executable proposal only): the SAME render core as render(), for a skill whose only missing
        items are the genuine use confirmation / status. The trace says proposal_only and lists what is missing. No
        record is created. A run manifest never uses this path (rc_wp1_b refuses proposal manifests)."""
        if skill_id is None or user_declined:
            return None, dict(delivered=False, reason='user_declined' if user_declined else 'NONE',
                              release_sha256=self.release_sha256, proposal_only=True)
        if mode not in MODES:
            raise ValueError('view mode')
        try:
            skill = deepcopy(self._skills[(skill_id, version)])
        except KeyError as exc:
            raise ValueError('unknown skill/version') from exc
        missing = self.proposal_missing(skill, scope, mode)
        out, trace = self._render(skill, scope, mode=mode, bound_inputs=bound_inputs, delivered=delivered,
                                  count_tokens=count_tokens, budget=budget, selected_step_ids=selected_step_ids)
        return out, dict(trace, proposal_only=True, missing_before_runtime=missing)

    def _render(self, skill, scope, *, mode, bound_inputs, delivered, count_tokens, budget, selected_step_ids):
        skill_id, version = skill['skill_id'], skill['version']
        if selected_step_ids is not None and list(selected_step_ids) != [s['step_id'] for s in skill['steps']]:
            raise ValueError('WP0 does not prune method steps')
        bound_inputs = bound_inputs or {}
        if mode != 'S3' and bound_inputs:
            raise ValueError('bindings belong only to S3')
        if set(bound_inputs) - set(skill['required_inputs']):
            raise ValueError('unknown input slot')
        delivered = dict(delivered or {})
        if len({v['label'] for v in delivered.values()}) != len(delivered):
            raise ValueError('packet record labels must be one-to-one')
        for e in bound_inputs.values():
            if not isinstance(e, Evidence):
                raise ValueError('inputs must bind legal evidence, not invented facts')
            e.validate(scope)
            if e.evidence_id not in delivered or delivered[e.evidence_id]['identity'] != e.identity:
                raise ValueError('a binding may point only to a record delivered unchanged in the same packet')
        head, body, tail = self._views(skill, mode)
        base = head + '\n' + body + '\n' + tail
        unresolved = [s for s in skill['required_inputs'] if s not in bound_inputs] if mode == 'S3' else []
        text = base
        if mode == 'S3':
            lines = [f'- {slot}: see record {delivered[bound_inputs[slot].evidence_id]["label"]}'
                     if slot in bound_inputs else f'- {slot}: not known yet; ask only if the reply cannot help without it'
                     for slot in skill['required_inputs']]
            text += ('\n\nFor this request (pointers to the quoted records above; who said each record is shown there; '
                     'they are not verified facts):\n' + '\n'.join(lines))
        tokens = count_tokens(text)
        kinds = {k: sum(s['kind'] == k for s in skill['steps']) for k in STEP_KINDS}
        trace = dict(delivered=tokens <= budget, mode=mode, render_version=RENDER_VERSION, skill_id=skill_id,
                     skill_status=skill['status'], experiment=scope.experiment,
                     version=version, family_id=skill['family_id'], release_sha256=self.release_sha256,
                     method_sha256=skill['method_sha256'], content_sha256=content_digest(skill),
                     source_spans={r: self._sources[r]['span_sha256'] for r in skill['source_spans']},
                     step_ids=[s['step_id'] for s in skill['steps']], step_provenance=kinds,
                     body_sha256=text_hash(body), base_content_sha256=text_hash(base), rendered_sha256=text_hash(text),
                     tokens=tokens, budget=budget, unresolved=unresolved, applicability='unknown',
                     equivalence_S1_S2='requires_content_review',
                     binding={slot: e.identity for slot, e in sorted(bound_inputs.items())})
        if tokens > budget:
            return None, dict(trace, reason='whole_method_over_budget')
        return dict(skill_id=skill_id, reading_text=text), trace
