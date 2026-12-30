"""Stable wire values for the survey and engine question catalog."""
from ..contracts import RequestError, normalize_input, MAX_REQUEST_LENGTH

OPTIONS = {
    'start': ('site', 'app', 'files', 'server', 'idea'),
    'access': ('private', 'shared', 'link'),
    'recovery': ('prefer', 'optional'),
    'region': ('ap-southeast-1', 'ap-northeast-1', 'eu-central-1', 'us-east-1'),
    'reach': ('internal', 'public', 'unknown'),
    'traffic': ('t3.micro', 't3.small', 't3.medium', 'unknown'),
    'visitors': ('read_only', 'contact_form', 'registration', 'orders', 'uploads'),
    'idea': (),
}


def validate(rows, draft):
    error = RequestError(400, 'INVALID_CHAT', 'Invalid form answer.')
    if not isinstance(rows, list) or not 1 <= len(rows) <= 12:
        raise error
    catalog = {f['id']: f['options'] for f in draft.get('editor') or draft.get('question', {}).get('fields', [])}
    result = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'field', 'ids', 'custom', 'chosen_by_magi'}:
            raise error
        key, ids, custom, default = (row[k] for k in ('field', 'ids', 'custom', 'chosen_by_magi'))
        if not isinstance(key, str) or key in result or key not in (catalog or OPTIONS):
            raise error
        allowed = [o['value'] for o in catalog[key]] if catalog else OPTIONS[key]
        if (not isinstance(ids, list) or not isinstance(custom, str) or type(default) is not bool
                or bool(ids) == bool(custom.strip()) or len(ids) > {'priorities': 9, 'visitors': 5, 'needs': 5}.get(key, 1)
                or any(not isinstance(i, str) or i not in allowed for i in ids) or len(set(ids)) != len(ids)):
            raise error
        if ('app' in draft or 'planner' in draft) and (custom or default or len(ids) > 1 and set(ids) & {'pages','unknown'}):
            raise error
        if custom and key == 'start':
            raise error
        if default and (key == 'start' or not ids or (catalog and not any((o.get('recommended') or o.get('fallback')) and o['value'] == ids[0] for o in catalog[key]))
                        or (not catalog and ids != [allowed[0]])):
            raise error
        result[key] = (ids, normalize_input(custom, MAX_REQUEST_LENGTH) if custom else '', default)
    return result


def answered(rows, draft):
    """Keep each form question beside its answer, so a saved chat reads on its own."""
    if not isinstance(rows, list):
        return {}
    fields = {f['id']: f for f in draft.get('editor') or (draft.get('question') or {}).get('fields', [])}
    result = []
    for row in rows:
        field = fields.get(row['field'], {})
        labels = {o['value']: o['label'] for o in field.get('options', [])}
        result.append({'field': row['field'], 'question': field.get('prompt', ''), 'ids': row['ids'],
                       'labels': [labels.get(i, i) for i in row['ids']], 'custom': row['custom']})
    return {'answers': result}
