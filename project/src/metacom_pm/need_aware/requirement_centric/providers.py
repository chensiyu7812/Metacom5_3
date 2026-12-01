"""Versioned multi-candidate skills using NAA's existing CPU BM25 implementation.

Only reviewed procedures may be delivered. Discovery ranking is NOT applicability.
S1/S2/S3 retain the whole method, including entry/exclusion/stop conditions.
The caller supplies a fresh LegalScope on every operation (including render).
"""
from copy import deepcopy
import json

from ..agent.retrieval import _BM25, _GE2Config
from ..data.contracts import digest, text_hash
from .contracts import Evidence, exact

PROTOCOL = 'naa-rc-skill-release-v1'
RIGHTS = ('research', 'inference', 'training', 'adaptation', 'redistribution')
SKILL_FIELDS = ('skill_id', 'version', 'family_id', 'status', 'content_type', 'purpose',
                'entry_conditions', 'required_inputs', 'exclusions', 'stop_conditions',
                'steps', 'execution_checks', 'allowed_adaptations', 'risk_class', 'source_spans',
                'reviews', 'method_sha256')
SOURCE_FIELDS = ('span_id', 'source_id', 'document_sha256', 'locator', 'text', 'span_sha256', 'rights')


def method_digest(skill):
    return digest({k: v for k, v in skill.items() if k != 'method_sha256'})


def _strings(value, *, nonempty=True):
    return (isinstance(value, list) and (bool(value) or not nonempty)
            and all(isinstance(x, str) and bool(x.strip()) for x in value))


class SkillProvider:
    def __init__(self, release):
        exact(release, ('protocol', 'release_id', 'status', 'skills', 'sources'))
        if release['protocol'] != PROTOCOL or release['status'] not in ('draft', 'released'):
            raise ValueError('skill release protocol/status')
        self._release = deepcopy(release)
        self.release_id = release['release_id']
        self.release_sha256 = digest(release)
        self._sources, self._skills = {}, {}
        for s in self._release['sources']:
            exact(s, SOURCE_FIELDS)
            if s['span_id'] in self._sources or text_hash(s['text']) != s['span_sha256']:
                raise ValueError('source span duplicate/hash mismatch')
            if (len(s['document_sha256']) != 64 or any(c not in '0123456789abcdef' for c in s['document_sha256'])
                    or not s['locator'] or not s['source_id']):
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
            if s['status'] not in ('draft', 'rejected', 'qualified', 'retired'):
                raise ValueError('skill status')
            if s['content_type'] != 'procedure' or s['risk_class'] != 'low_risk_text_support':
                raise ValueError('runtime accepts low-risk procedures only')
            for field in ('entry_conditions', 'required_inputs', 'exclusions', 'stop_conditions',
                          'execution_checks', 'allowed_adaptations', 'source_spans'):
                if not _strings(s[field], nonempty=field != 'required_inputs'):
                    raise ValueError('method field: ' + field)
            if any(ref not in self._sources for ref in s['source_spans']):
                raise ValueError('unknown source span')
            ids = set()
            if not s['steps']:
                raise ValueError('no method steps')
            for step in s['steps']:
                exact(step, ('step_id', 'text', 'source_span', 'kind'))
                if (not step['step_id'] or step['step_id'] in ids or not step['text']
                        or step['source_span'] not in s['source_spans']
                        or step['kind'] not in ('quotation', 'adaptation')):
                    raise ValueError('unbound or duplicate step')
                if step['kind'] == 'quotation' and step['text'] not in self._sources[step['source_span']]['text']:
                    raise ValueError('quotation absent from source span')
                ids.add(step['step_id'])
            for review in s['reviews']:
                exact(review, ('reviewer_id', 'kind', 'role', 'decision', 'evidence_ref'))
            if s['status'] == 'qualified':
                reviews = [r for r in s['reviews'] if r['kind'] == 'human'
                           and r['decision'] == 'accept' and r['evidence_ref'] and r['reviewer_id']]
                primary = {r['reviewer_id'] for r in reviews if r['role'] == 'source_reviewer'}
                independent = {r['reviewer_id'] for r in reviews if r['role'] == 'independent_reviewer'}
                if not any(a != b for a in primary for b in independent):
                    raise ValueError('qualified requires distinct human source/independent reviews')
            self._skills[key] = s

    def _legal(self, skill, scope, mode='S2'):
        if (self._release['status'] != 'released' or skill['status'] != 'qualified'
                or skill['skill_id'] in scope.revoked_ids):
            return False
        for ref in skill['source_spans']:
            s = self._sources[ref]
            if s['source_id'] not in scope.permitted_sources or s['source_id'] in scope.revoked_ids or ref in scope.revoked_ids:
                return False
            needed = ('research', 'inference') if mode == 'S1' else ('research', 'inference', 'adaptation')
            if any(s['rights'][right]['status'] != 'allowed' for right in needed):
                return False
        return True

    def catalog(self, scope):
        return [dict(skill_id=s['skill_id'], version=s['version'], family_id=s['family_id'], purpose=s['purpose'],
                     entry_conditions=s['entry_conditions'], exclusions=s['exclusions'],
                     required_inputs=s['required_inputs'], risk_class=s['risk_class'],
                     availability='legal_not_semantically_qualified_for_task')
                for _, s in sorted(self._skills.items()) if self._legal(s, scope)]

    def shortlist(self, task, scope, *, top_k=3):
        if task.owner != scope.owner or task.cutoff != scope.cutoff or not 1 <= top_k <= 8:
            raise ValueError('task/scope or candidate budget')
        cat = self.catalog(scope)
        docs = {(s['skill_id'], s['version']): json.dumps(s, ensure_ascii=False, sort_keys=True) for s in cat}
        bm25 = _BM25(docs, _GE2Config())
        ranked = sorted(docs, key=lambda key: (-bm25.score(key, task.query), key))[:top_k]
        return dict(candidates=[dict(skill_id=k[0], version=k[1], score=bm25.score(k, task.query)) for k in ranked],
                    none_allowed=True, ranking='existing_naa_bm25', applicability='unknown',
                    release_sha256=self.release_sha256)

    def load(self, skill_id, version, scope, *, mode='S2'):
        if mode not in ('S1', 'S2', 'S3'):
            raise ValueError('view mode')
        try:
            s = self._skills[(skill_id, version)]
        except KeyError as exc:
            raise ValueError('unknown skill/version') from exc
        if not self._legal(s, scope, mode):
            raise ValueError('unqualified, unauthorized or revoked skill/source')
        return deepcopy(s)

    def render(self, skill_id, version, scope, *, mode='S2', bound_inputs=None,
               count_tokens, budget, selected_step_ids=None, user_declined=False):
        if skill_id is None or user_declined:
            return None, dict(delivered=False, reason='user_declined' if user_declined else 'NONE',
                              release_sha256=self.release_sha256)
        skill = self.load(skill_id, version, scope, mode=mode)
        if selected_step_ids is not None and list(selected_step_ids) != [s['step_id'] for s in skill['steps']]:
            raise ValueError('WP0 does not prune method steps')
        bound_inputs = bound_inputs or {}
        if mode != 'S3' and bound_inputs:
            raise ValueError('bindings belong only to S3')
        if set(bound_inputs) - set(skill['required_inputs']):
            raise ValueError('unknown input slot')
        for e in bound_inputs.values():
            if not isinstance(e, Evidence):
                raise ValueError('inputs must bind legal evidence, not invented facts')
            e.validate(scope)
        common = {k: skill[k] for k in ('purpose', 'entry_conditions', 'required_inputs', 'exclusions',
                                       'stop_conditions', 'execution_checks', 'allowed_adaptations')}
        if mode == 'S1':
            body = '\n\n'.join(self._sources[r]['text'] for r in skill['source_spans'])
        else:
            body = '\n'.join(f"[{s['step_id']}; source {s['source_span']}] {s['text']}" for s in skill['steps'])
        base = json.dumps(common, ensure_ascii=False, sort_keys=True) + '\n\n' + body
        unresolved = [s for s in skill['required_inputs'] if s not in bound_inputs] if mode == 'S3' else []
        binding = {slot: dict(evidence_id=e.evidence_id, speaker=e.speaker, text=e.text,
                              evidence_sha256=e.identity) for slot, e in sorted(bound_inputs.items())}
        text = base
        if mode == 'S3':
            text += '\n\nTask input bindings (reported evidence, not inferred facts):\n' + json.dumps(
                dict(bound=binding, unresolved=unresolved), ensure_ascii=False, sort_keys=True)
        tokens = count_tokens(text)
        trace = dict(delivered=tokens <= budget, mode=mode, skill_id=skill_id, version=version,
                     release_sha256=self.release_sha256, method_sha256=skill['method_sha256'],
                     source_spans={r: self._sources[r]['span_sha256'] for r in skill['source_spans']},
                     base_content_sha256=text_hash(base), rendered_sha256=text_hash(text),
                     tokens=tokens, budget=budget, unresolved=unresolved, applicability='unknown',
                     equivalence_S1_S2='requires_content_review', binding_evidence=[e.identity for e in bound_inputs.values()])
        if tokens > budget:
            return None, dict(trace, reason='whole_method_over_budget')
        return dict(skill_id=skill_id, reading_text=text), trace
