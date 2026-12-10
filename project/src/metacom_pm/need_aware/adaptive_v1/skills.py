"""Conditional Support Skill (METHOD s3): library, permission, query, shortlist with NONE, and the natural view.

Two sources behind one interface:
  * RCLibrary   -- the reviewed RC SkillProvider release (requirement_centric/providers.py), unchanged: catalog /
                   BM25 shortlist / S2 render under a host LegalScope (release digest pinned, spans located).
  * CardLibrary -- NAC skill cards (A's skill6 package: specific / generic E / mismatched F controls and new cards):
                   purpose, when_to_use, when_not, prerequisites, procedure, stop_conditions, known limits, source
                   locator/hash, rights, status. Same BM25 (agent.retrieval._BM25) over use/do-not-use text.
Ranking score is never applicability: NONE is always allowed, zero-overlap cards are not ranked, a card is
deliverable only if its rights allow inference use and the experiment admits its status. Safety boundaries are not
learned from ordinary strategy cards. Feedback on a skill stores only what was observed.
"""
from __future__ import annotations

from ..agent.retrieval import _BM25, _GE2Config
from ..data.contracts import digest, text_hash
from . import contracts as C

CARD_SCHEMA = 'nac-skill-card-v1'
FAMILIES = ('ordinary', 'listen', 'clarify', 'analyze', 'practical', 'experience_continuity', 'repair',
            'conditional_uncertain')
CARD_STATUSES = ('draft', 'exploratory_candidate', 'reviewed_research_skill', 'control_generic', 'control_mismatch',
                 'retired')
CARD_REQUIRED = ('schema_version', 'skill_id', 'version', 'behavior_family', 'purpose', 'when_to_use', 'when_not',
                 'prerequisites', 'procedure', 'stop_conditions', 'known_limits', 'source_locator', 'source_sha256',
                 'rights', 'status')
CARD_OPTIONAL = ('optional_moves', 'control_of', 'notes')
RIGHT_KEYS = ('research', 'inference', 'training', 'adaptation', 'redistribution')
SKILL_HEADER = ('A support method that may help. Use it only if it fits what the user asks now; do not mention its '
                'name or source:')


def validate_card(card):
    C.allow(card, CARD_REQUIRED, CARD_OPTIONAL, 'skill card')
    if card['schema_version'] != CARD_SCHEMA or card['behavior_family'] not in FAMILIES \
            or card['status'] not in CARD_STATUSES:
        raise C.ContractError('skill card schema/family/status')
    for k in ('when_to_use', 'when_not', 'procedure', 'stop_conditions'):
        C._strs(card[k], 'card.' + k, empty_ok=False)
    for k in ('prerequisites', 'known_limits'):
        C._strs(card[k], 'card.' + k)
    C.exact(card['rights'], RIGHT_KEYS, 'card.rights')
    if any(v not in ('allowed', 'denied', 'unknown') for v in card['rights'].values()):
        raise C.ContractError('card.rights status')
    if card['status'] in ('control_generic', 'control_mismatch') and not card.get('control_of'):
        raise C.ContractError('a control card names the specific card it controls for')
    return card


def card_document(card):
    return '\n'.join([card['purpose'], *card['when_to_use'], *card['when_not'], *card['prerequisites']])


def card_text(card):
    """Natural view: no ids, no source names, no status."""
    j = lambda xs: '; '.join(x.strip().rstrip('.;') for x in xs) + '.'
    parts = [card['purpose'].strip(), 'Use only when: ' + j(card['when_to_use'])]
    if card['prerequisites']:
        parts.append('Needs to know: ' + j(card['prerequisites']))
    parts.append('Steps:\n' + '\n'.join(f'{i}. {s.strip()}' for i, s in enumerate(card['procedure'], 1)))
    parts.append('Do not use when: ' + j(card['when_not']))
    parts.append('Stop or change approach when: ' + j(card['stop_conditions']))
    if card['known_limits']:
        parts.append('Limits: ' + j(card['known_limits']))
    return '\n'.join(parts)


def skill_query(user_query, recent=(), state=None):
    """Current goal, real constraints and wanted help direction; visible text only (no labels / outcomes)."""
    parts = [m['content'] for m in recent if m['role'] == 'user'] + [user_query]
    if state is not None:
        f = state['fast']
        parts += [x for x in (f['goal'],) if x and x != 'unknown'] + list(f['constraints'])
        parts += [n.replace('_', ' ') for n in f['need'] if n not in ('unknown', 'mixed')]
    return '\n'.join(parts)


class CardLibrary:
    def __init__(self, cards, *, release_id='nac-cards'):
        self.cards = {}
        for c in cards:
            validate_card(c)
            key = c['skill_id']
            if key in self.cards:
                raise C.ContractError('duplicate skill id ' + key)
            self.cards[key] = c
        self.release_sha256 = digest(sorted(self.cards.items()))
        self.release_id = release_id

    def permitted(self, card, scope):
        """Host permission = allowed_scope.skill_ids (A admits status/rights per experiment at case review); the card's
        own rights must still allow inference use, and a retired card is never delivered."""
        if not scope or card['skill_id'] not in set(scope.get('skill_ids', ())):
            return False, 'not_in_allowed_scope'
        if card['skill_id'] in set(scope.get('revoked_source_ids', ())):
            return False, 'revoked'
        if card['rights']['inference'] != 'allowed':
            return False, 'rights_inference_not_allowed'
        if card['status'] == 'retired':
            return False, 'retired'
        return True, None

    def catalog(self, scope, available_ids=None):
        out = []
        for sid, c in sorted(self.cards.items()):
            if available_ids is not None and sid not in available_ids:
                continue
            ok, _ = self.permitted(c, scope)
            if ok:
                out.append(c)
        return out

    def shortlist(self, query, scope, *, available_ids=None, top_k=3):
        cat = self.catalog(scope, available_ids)
        docs = {c['skill_id']: card_document(c) for c in cat}
        if not docs:
            return dict(candidates=[], none_allowed=True, applicability='unknown', catalog_size=0,
                        query_sha256=text_hash(query), release_sha256=self.release_sha256)
        bm = _BM25(docs, _GE2Config())
        scores = {k: bm.score(k, query) for k in docs}
        ranked = [k for k in sorted(docs, key=lambda k: (-scores[k], k)) if scores[k] > 0][:top_k]
        return dict(candidates=[dict(skill_id=k, score=scores[k], family=self.cards[k]['behavior_family'])
                                for k in ranked], none_allowed=True, applicability='unknown', catalog_size=len(cat),
                    query_sha256=text_hash(query), release_sha256=self.release_sha256)

    def render(self, skill_id, scope, *, count_tokens, budget):
        c = self.cards[skill_id]
        ok, why = self.permitted(c, scope)
        if not ok:
            raise C.ContractError('skill not deliverable: ' + why)
        text = card_text(c)
        tokens = count_tokens(text)
        trace = dict(skill_id=skill_id, version=c['version'], status=c['status'], family=c['behavior_family'],
                     card_sha256=digest(c), rendered_sha256=text_hash(text), tokens=tokens, budget=budget,
                     applicability='unknown', control_of=c.get('control_of'))
        if tokens > budget:
            return None, dict(trace, delivered=False, reason='over_budget')
        return dict(skill_id=skill_id, reading_text=text), dict(trace, delivered=True)


class TextLibrary:
    """A's sealed method texts (skill6 controls, PR #88+): skill_id -> verbatim file already in the method-view format
    (Use only when / Needs to know / Steps / Do not use when / Stop ... / Done well when / Allowed changes). Delivered
    byte-for-byte after SKILL_HEADER; permission = allowed_scope.skill_ids; text SHA checked against A's controls."""

    def __init__(self, entries, *, release_id='a-skill6-controls'):
        self.entries = {}
        import hashlib
        for sid, e in entries.items():
            if hashlib.sha256(e['text'].encode('utf-8')).hexdigest() != e['file_sha256']:
                raise C.ContractError('skill text differs from its sealed file SHA: ' + sid)
            self.entries[sid] = dict(e)
        self.release_sha256 = digest(sorted((k, v['file_sha256']) for k, v in self.entries.items()))
        self.release_id = release_id

    def permitted(self, sid, scope):
        if sid not in self.entries:
            return False, 'unknown_skill'
        if not scope or sid not in set(scope.get('skill_ids', ())):
            return False, 'not_in_allowed_scope'
        return True, None

    def shortlist(self, query, scope, *, available_ids=None, top_k=3):
        ids = [s for s in sorted(self.entries) if self.permitted(s, scope)[0]
               and (available_ids is None or s in available_ids) and not self.entries[s].get('control')]
        if not ids:
            return dict(candidates=[], none_allowed=True, applicability='unknown', catalog_size=0,
                        query_sha256=text_hash(query), release_sha256=self.release_sha256)
        bm = _BM25({s: self.entries[s]['text'] for s in ids}, _GE2Config())
        scores = {s: bm.score(s, query) for s in ids}
        ranked = [s for s in sorted(ids, key=lambda s: (-scores[s], s)) if scores[s] > 0][:top_k]
        return dict(candidates=[dict(skill_id=s, score=scores[s], family=None) for s in ranked], none_allowed=True,
                    applicability='unknown', catalog_size=len(ids), query_sha256=text_hash(query),
                    release_sha256=self.release_sha256)

    def render(self, sid, scope, *, count_tokens, budget):
        ok, why = self.permitted(sid, scope)
        if not ok:
            raise C.ContractError('skill not deliverable: ' + why)
        e = self.entries[sid]
        text = e['text'].strip()
        tokens = count_tokens(text)
        trace = dict(skill_id=sid, ref=e['ref'], file_sha256=e['file_sha256'], rendered_sha256=text_hash(text),
                     tokens=tokens, budget=budget, applicability='unknown', control=e.get('control'))
        if tokens > budget:
            return None, dict(trace, delivered=False, reason='over_budget')
        return dict(skill_id=sid, reading_text=text), dict(trace, delivered=True)


class RCLibrary:
    """Adapter over the unchanged RC SkillProvider. scope: requirement_centric LegalScope built by the host."""

    def __init__(self, provider, legal_scope, rc_task_factory):
        self.p, self.scope, self.task_of = provider, legal_scope, rc_task_factory
        self.release_sha256 = provider.release_sha256

    def shortlist(self, query, scope=None, *, available_ids=None, top_k=3, task=None):
        sl = self.p.shortlist(self.task_of(task, query), self.scope, top_k=top_k)
        cands = [dict(skill_id=f"{c['skill_id']}@{c['version']}", score=c['score'], family=None)
                 for c in sl['candidates'] if available_ids is None or c['skill_id'] in available_ids]
        return dict(sl, candidates=cands)

    def render(self, skill_key, scope=None, *, count_tokens, budget):
        sid, ver = skill_key.split('@', 1)
        out, trace = self.p.render(sid, ver, self.scope, mode='S2', count_tokens=count_tokens, budget=budget)
        return out, dict(trace, skill_id=skill_key)


def select(library, query, scope, *, available_ids=None, count_tokens, budget, top_k=1):
    """L1K/L1MK/L2 skill delivery: top shortlisted legal card, or NONE (recorded) -- never an invented resource."""
    sl = library.shortlist(query, scope, available_ids=available_ids, top_k=max(top_k, 1))
    if not sl['candidates']:
        return None, dict(delivered=False, reason='no_legal_candidate', shortlist=sl)
    out, trace = library.render(sl['candidates'][0]['skill_id'], scope, count_tokens=count_tokens, budget=budget)
    return out, dict(trace, shortlist=sl)
