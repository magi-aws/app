"""Source-linked requirements. Quoted evidence is not proof of implementation."""
from copy import deepcopy
import hashlib


def _id(*parts):
    return hashlib.sha256('\0'.join(map(str, parts)).encode()).hexdigest()[:24]


def build(brief, messages, previous=None):
    turns = {index: message.get('text', '') for index, message in enumerate(
        (item for item in messages if item.get('role') == 'user'), 1)}
    goal = brief.get('objective', '')
    source = brief.get('objective_turn')
    goal_id = _id(goal, source)
    old = {item['id']: item for item in (previous or {}).get('items', [])}
    items = []
    for name, fact in brief.get('decisions', {}).items():
        quote, turn = fact.get('value'), fact.get('source_turn')
        if not isinstance(quote, str) or not quote:
            continue
        identifier = _id(goal_id, name)
        prior = old.get(identifier)
        changed = prior and (prior['quote'], prior['source_turn']) != (quote, turn)
        items.append({'id': identifier, 'name': name, 'quote': quote, 'source_turn': turn,
                      'source_verified': type(turn) is int and quote in turns.get(turn, ''),
                      'version': (prior['version'] + int(bool(changed))) if prior else 1,
                      'verification': 'NOT_EVALUATED'})
    intake_spec = brief.get('intake', {}).get('spec', {})
    return {'schema': 'magi.requirement-ledger.v1', 'goal_id': goal_id,
            'spec_revision': intake_spec.get('revision'), 'spec_sha256': intake_spec.get('sha256'),
            'goal': {'text': goal, 'source_turn': source,
                     'source_verified': type(source) is int and goal == turns.get(source)},
            'items': items, 'missing_information': list(brief.get('missing_information', [])),
            'mode': brief.get('mode'), 'verification': 'NOT_EVALUATED'}


def with_evidence(ledger, run):
    result = deepcopy(ledger)
    if run:
        report = run.get('report') or {}
        result['run_evidence'] = {'run_id': run['run_id'], 'status': run['status'],
            'candidate_sha256': report.get('candidate_sha256'), 'profile': report.get('profile'),
            'checks': [{'id': check['id'], 'status': check['status'], 'required': check.get('required', False)}
                       for check in report.get('checks', [])]}
    # A passing catalog profile does not independently prove every natural-language requirement.
    return result
