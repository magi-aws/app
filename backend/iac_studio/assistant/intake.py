"""LangGraph intake: interpret, update a sourced spec, and gate engine handoff.

Graph nodes have no external write tools. The conversation repository persists
the completed turn atomically; generation receipts continue to own side effects.
This graph deliberately has no native checkpointer/interrupt and does not claim
mid-node resume. A later user message starts a turn with the persisted spec.
"""
from copy import deepcopy
import hashlib
import json
import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from ..tracing import observe
from .brief import REGIONS, planning_reply, regions_in
from .routing import Decision
from .understanding import reconcile
from .text import normal
from .choices import default_command, visitor_question, intake_question
from . import steps


PROFILES = {
    'static': (),
    'private_s3': ('region',),
    'isolated_network': ('region',),
    'isolated_ec2': ('region',),
    'web_server': ('application', 'region', 'size', 'delivery'),
}
SUPPORTED_REGIONS = {'ap-southeast-1', 'ap-southeast-2', 'ap-northeast-1', 'eu-central-1'}

NOVICE_SIGNALS = (
    "i don't know aws", 'i dont know aws', "i don't know infrastructure", 'i dont know infrastructure',
    'i am new to aws', "i'm new to aws", 'i only know how to run', 'i only run it locally',
    'i do not know these terms', "i don't know these terms", "i don't know those terms",
    'i dont know those terms', "i don't understand those terms",
    'khong biet gi ve aws', 'khong biet aws', 'khong biet ha tang', 'khong biet cong nghe',
    'khong biet app thuoc loai gi', 'khong biet may khai niem', 'khong hieu may khai niem',
    'khong ranh cloud', 'chi biet chay', 'chi chay local', 'chi biet run',
)
QUESTION_TERMS = {
    'region': ('region', 'khu vuc'),
    'size': ('instance type', 'instance size', 'server size', 'cau hinh server', 'cau hinh may chu', 't3.'),
    'delivery': ('docker', 'container image', 'public image', 'port', 'cach cai ung dung'),
    'workload': ('serverless', 'container', 'backend', 'api', 'database', 'static', 'frontend',
                 'runtime', 'workload', 'hosting profile', 'loai app'),
}


def novice_signal(text):
    clean = normal(text).replace('’', "'")
    return any(signal in clean for signal in NOVICE_SIGNALS)


def plain_question(question, language, user_text=''):
    """Translate infrastructure blockers into one question a first-time user can answer."""
    clean = normal(question)
    user = normal(user_text)
    has_interactive_features = any(term in user for term in ('sign in', 'login', 'dang nhap', 'form',
        'bieu mau', 'order', 'don hang', 'submit', 'gui thong tin'))
    wants_prepared_server = any(term in user for term in ('prepare a server', 'prepare server',
        'server is prepared', 'chuan bi may chu', 'chuan bi server', 'doi ky thuat cai', 'developer to install'))
    if (any(term in clean for term in QUESTION_TERMS['workload']) and has_interactive_features
            and wants_prepared_server):
        return ('Bạn chạy thử với ít người trước, hay sẽ có đông khách ngay từ đầu?'
                if language == 'vi' else
                'Is this a small trial with a few users, or do you expect many visitors from the start?')
    if any(term in clean for term in QUESTION_TERMS['region']):
        return ('Khách của bạn chủ yếu ở đâu? Ví dụ Singapore, Nhật, châu Âu hoặc Mỹ.'
                if language == 'vi' else
                'Where are most of your customers? You can answer with a country or area, such as Singapore, Japan, Europe or the US.')
    if any(term in clean for term in QUESTION_TERMS['size']):
        return ('Bạn chạy thử với ít người trước, hay sẽ có đông khách ngay từ đầu?'
                if language == 'vi' else
                'Is this a small trial with a few users, or do you expect many visitors from the start?')
    if any(term in clean for term in ('serverless', 'backend', 'api', 'database', 'static', 'frontend',
                                       'runtime', 'workload', 'hosting profile', 'loai app')):
        return ('Khách vào để làm gì: chỉ xem thông tin, hay còn đăng nhập, điền form, đặt hàng hoặc lưu dữ liệu?'
                if language == 'vi' else
                'What should visitors do in the app: only read information, or also sign in, submit a form, place an order or save data?')
    if any(term in clean for term in QUESTION_TERMS['delivery']):
        return ('Bạn muốn mình chuẩn bị server rồi cài ứng dụng sau, hay đã có sẵn gói ứng dụng để chạy luôn?'
                if language == 'vi' else
                'Should I prepare a server for your developer to install the app later, or do you already have a packaged app ready to install?')
    return ('Khách vào để làm gì: chỉ xem thông tin, hay còn đăng nhập, điền form, đặt hàng hoặc lưu dữ liệu?'
            if language == 'vi' else
            'What should visitors do in the app: only read information, or also sign in, submit a form, place an order or save data?')


def _recover_novice_question(state, questions):
    if not questions:
        return None
    previous = state['previous_brief'].get('intake', {}).get('readiness', {}).get('blocking_questions', [])
    combined = [*previous, *questions]
    novice_history = novice_signal(state['text']) or any(
        message.get('role') == 'user' and novice_signal(message.get('text', ''))
        for message in state.get('messages', [])
    )
    has_technical_question = any(
        any(term in normal(question) for terms in QUESTION_TERMS.values() for term in terms)
        for question in combined
    )
    repeats_question = any(normal(current).strip() == normal(old).strip()
                           for current in questions for old in previous)
    if (novice_history and has_technical_question) or repeats_question:
        question = questions[0] if has_technical_question else previous[0]
        return plain_question(question, state['brief'].get('language', 'en'), state['text'])
    return None


def _explicit_deployment_goal(text):
    clean = normal(text)
    return bool(re.search(
        r'\b(?:deploy|host|publish|launch|trien khai|xuat ban|'
        r'dua .{1,100} len mang|dua .{1,100} len internet|'
        r'put .{1,100} online|make .{1,80} public)\b', clean))


def _source_deployment_request(text):
    clean = normal(text)
    has_local_command = any(command in clean for command in
                            ('npm run', 'npm start', 'yarn dev', 'pnpm dev', 'python app.py', 'flask run'))
    asks_to_deploy_source = bool(re.search(r'\b(?:code|source|ma nguon|source code)\b', clean) and
                                 re.search(r'\b(?:deploy|upload|push|dua|trien khai|cai dat)\b', clean))
    return has_local_command and asks_to_deploy_source


def _source_deployment_reply(language):
    return ('Mình viết Terraform để dựng hạ tầng, chứ chưa cài source code hay đọc thư mục trên máy bạn được. '
            'Mình có thể chuẩn bị sẵn server để bạn hoặc đội kỹ thuật cài app sau, '
            'còn tự lấy code từ repository rồi chạy thì chưa làm được.'
            if language == 'vi' else
            'This workspace creates Terraform for infrastructure; it cannot install your source code or read a folder on your device. '
            'Your local run command only shows how you test the app. I can prepare a server for your developer to install it later; '
            'building and deploying from a repository is not supported here yet.')


class IntakeState(TypedDict, total=False):
    text: str
    messages: list
    previous_brief: dict
    brief: dict
    context: dict
    analysis: dict | None
    decision: Decision
    steps: dict
    spec: dict
    readiness: dict
    path: list[str]


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


class IntakeGraph:
    def __init__(self, understanding, router):
        self.understanding, self.router = understanding, router
        builder = StateGraph(IntakeState)
        for name in ('interpret', 'update_spec', 'select_action', 'assess', 'clarify', 'design', 'handoff', 'respond'):
            builder.add_node(name, getattr(self, '_' + name))
        builder.add_edge(START, 'interpret')
        builder.add_edge('interpret', 'update_spec')
        builder.add_edge('update_spec', 'select_action')
        builder.add_edge('select_action', 'assess')
        builder.add_conditional_edges('assess', lambda state: state['readiness']['branch'],
                                      {name: name for name in ('clarify', 'design', 'handoff', 'respond')})
        for name in ('clarify', 'design', 'handoff', 'respond'):
            builder.add_edge(name, END)
        self.graph = builder.compile()

    def run(self, text, messages, previous_brief, brief, context):
        command = default_command(text)
        pending = context.get('pending_question')
        previous = previous_brief.get('intake', {})
        card = previous.get('readiness', {}).get('question')
        if command and (pending or card):
            context = {**context, 'default_command': command}
            brief = {**previous_brief, 'language': brief['language']}
        state = self.graph.invoke({'text': text, 'messages': messages, 'previous_brief': previous_brief,
            'brief': brief, 'context': context, 'path': []}, config={'recursion_limit': 12})
        record = state['steps']
        readiness = state['readiness']
        if state['decision'].diagnostic == 'INTAKE_NEEDS_INPUT':
            card = intake_question(readiness, state['decision'].response, state['brief']['language'] == 'vi')
            if card:
                readiness['question'] = card
        card = readiness.get('question')
        record['gap'] = card['id'] if card else ('clarification' if readiness['blocking_questions'] else None)
        steps.check(state)
        unchecked = [item['field'] for item in readiness['checks'] if item['status'] != 'VALID']
        missing = record.setdefault('missing', unchecked or ([record['gap']] if record['gap'] else []))
        if missing and record.get('survey'):
            record['gap'] = missing[0]
            readiness.update(status='NEEDS_INPUT', blocking_questions=missing)
        steps.trace(record)
        intake = {'steps': record, 'schema': 'magi.assistant-intake.v1', 'runtime': 'langgraph',
            'persistence': 'conversation-repository', 'native_checkpointer': False,
            'spec': state['spec'], 'readiness': state['readiness'], 'path': state['path']}
        if state['readiness']['branch'] == 'handoff':
            intake['handoff'] = {'spec_revision': state['spec']['revision'],
                'spec_sha256': state['spec']['sha256'], 'profile': state['spec']['profile'],
                'goal': state['spec']['goal'], 'request': state['decision'].task_request,
                'facts': state['spec']['facts']}
        state['brief']['intake'] = intake
        return state

    @observe('intake.interpret', 'agent')
    def _interpret(self, state):
        if state['context'].get('default_command'):
            return {'analysis': None, 'path': [*state['path'], 'interpret']}
        if _source_deployment_request(state['text']):
            language = state['brief'].get('language', 'en')
            previous_goal = state['previous_brief'].get('objective')
            user_turn = sum(message.get('role') == 'user' for message in state.get('messages', [])) or 1
            gap = ('Mình chưa tự đưa source code của bạn lên server được.' if language == 'vi'
                   else 'Deploying application source code is not supported.')
            analysis = {'scope': 'in_scope', 'intent': 'advise',
                'goal_change': 'none' if previous_goal else 'new',
                'goal_source_turn': None if previous_goal else user_turn,
                'normalized_request': previous_goal or state['text'], 'language': language,
                'facts': [], 'missing_information': [], 'source': 'policy',
                'response': _source_deployment_reply(language),
                'assessment': {'workload': 'Application source deployment', 'profile': None,
                    'blocking_questions': [], 'capability_gaps': [gap], 'assumptions': []}}
            return {'analysis': analysis, 'path': [*state['path'], 'interpret']}
        analysis = self.understanding.analyze(state['text'], state['messages'], state['previous_brief'],
            {**state['context'], 'reply_language': state['brief']['language']}) if self.understanding else None
        if analysis:
            analysis['language'] = state['brief']['language']
        return {'analysis': analysis, 'path': [*state['path'], 'interpret']}

    @observe('intake.update_spec', 'agent')
    def _update_spec(self, state):
        analysis = state['analysis']
        brief = reconcile(state['previous_brief'], analysis, state['messages']) if analysis else deepcopy(state['brief'])
        if analysis and analysis['scope'] == 'in_scope' and not brief.get('objective') and state['brief'].get('objective'):
            brief = reconcile(state['brief'], analysis, state['messages'])
        previous = state['previous_brief'].get('intake', {}).get('spec', {})
        assessment = (analysis or {}).get('assessment') or {}
        current_goal = brief.get('objective', '')
        # Knowledge questions do not overwrite the active project's specification.
        unchanged = analysis and analysis['goal_change'] == 'none'
        request = previous.get('request', current_goal) if unchanged else brief.get('interpreted_request', current_goal)
        values = {'goal': current_goal, 'goal_source_turn': brief.get('objective_turn'), 'request': request,
            'workload': assessment.get('workload') or previous.get('workload', ''),
            'profile': assessment.get('profile') if assessment else previous.get('profile'),
            'generation_requested': bool(previous.get('generation_requested') or
                (analysis and analysis['intent'] == 'generate') or _explicit_deployment_goal(current_goal)),
            'facts': [{'name': name, 'quote': fact['value'], 'source_turn': fact['source_turn']}
                      for name, fact in brief.get('decisions', {}).items()],
            'assumptions': assessment.get('assumptions', []),
            'capability_gaps': list(dict.fromkeys([*brief.get('unsupported', []), *assessment.get('capability_gaps', [])]))}
        if unchanged and previous:
            values = {key: deepcopy(previous.get(key, value)) for key, value in values.items()}
        record = steps.decide(state, brief)
        if not analysis and not state['context'].get('default_command'):
            current = [f for f in record['facts'] if 'replaced_by' not in f and f['name'] != 'goal']
            values['facts'] = [dict(name=f['name'], quote=f['quote'], source_turn=f['turn']) for f in current]
            choice = record['choice']['id']
            if choice:
                values['profile'] = steps.CATALOG[choice][0]
            if choice == 'web_server' and brief.get('unsupported') == ['Static website hosting']:
                brief.update(unsupported=[], mode='supported_generation')
                values['capability_gaps'] = []
        if record['site'] and not analysis and not brief.get('objective'):
            brief.update(objective=state['text'], objective_turn=len([m for m in state['messages'] if m['role']=='user']))
            values.update(goal=brief['objective'], goal_source_turn=brief['objective_turn'])
        fingerprint = digest(values)
        revision = previous.get('revision', 0) + int(previous.get('sha256') != fingerprint)
        spec = {**values, 'revision': revision, 'sha256': fingerprint,
                'changed_fields': [key for key in values if previous.get(key) != values[key]]}
        return {'steps': record, 'brief': brief, 'spec': spec, 'path': [*state['path'], 'update_spec']}

    @observe('intake.select_action', 'agent')
    def _select_action(self, state):
        context = state['context']
        if not _source_deployment_request(state['text']) and (selected := steps.respond(state)):
            return {'decision': selected, 'path': [*state['path'], 'select_action']}
        if context.get('default_command') and context.get('pending_question'):
            decision = Decision('answer', source='policy')
        elif context.get('default_command'):
            card = state['previous_brief']['intake']['readiness']['question']
            if any((o.get('recommended') or o.get('fallback')) for o in card['options']):
                spec = state['spec']
                request = '\n'.join([spec['goal'], *(f['quote'] for f in spec['facts'])])
                decision = Decision('generate', task_request=request, source='policy', diagnostic='DEFAULT_INTAKE')
            else:
                decision = Decision('advise', card['prompt'], source='policy', diagnostic='KEEP_QUESTION')
        elif _source_deployment_request(state['text']):
            decision = Decision('advise', _source_deployment_reply(state['brief'].get('language', 'en')),
                                source='policy', diagnostic='SOURCE_DEPLOYMENT_UNSUPPORTED')
        else:
            decision = self.router.decide(state['text'], {**state['context'], 'brief': state['brief'],
                'understanding': state['analysis'], 'intake_spec': state['spec']})
        previous_readiness = state['previous_brief'].get('intake', {}).get('readiness', {})
        user_turn = sum(message.get('role') == 'user' for message in state.get('messages', []))
        new_fact = any(fact['source_turn'] == user_turn for fact in (state['analysis'] or {}).get('facts', []))
        if (state['spec'].get('generation_requested') and previous_readiness.get('status') == 'NEEDS_INPUT'
                and new_fact and state['analysis'] and state['analysis']['scope'] == 'in_scope'
                and decision.action in {'advise', 'answer'}):
            request = state['brief'].get('interpreted_request') or state['spec'].get('request') or state['spec']['goal']
            decision = Decision('generate', task_request=request, source='policy', diagnostic='INTAKE_COMPLETED')
        return {'decision': decision, 'path': [*state['path'], 'select_action']}

    @observe('intake.assess', 'agent')
    def _assess(self, state):
        action, spec = state['decision'].action, state['spec']
        analysis = state['analysis'] or {}
        assessment = analysis.get('assessment')
        questions = list((assessment or {}).get('blocking_questions', []))[:1]
        gaps = spec['capability_gaps']
        readiness = {'status': 'RESPOND', 'branch': 'respond', 'proposed_action': action,
            'blocking_questions': questions, 'capability_gaps': gaps,
            'checked_profile': spec['profile'], 'checks': []}
        source_gap = _source_deployment_request(state['text'])
        code = state['decision'].diagnostic
        if code in ('VISITOR_NEED', 'CONTEXT', 'DESIGN_ONLY', 'REVIEW_EDIT'):
            if code == 'VISITOR_NEED':
                card = visitor_question(state['brief']['language'] == 'vi')
                card['prompt'] = state['decision'].response
                readiness.update(status='NEEDS_INPUT', question=card, blocking_questions=[card['prompt']])
            elif code == 'DESIGN_ONLY':
                readiness.update(status='CAPABILITY_GAP', design_questions=questions, blocking_questions=[],
                                 capability_gaps=gaps or [state['steps']['choice']['label']])
            elif code == 'CONTEXT':
                card = state['context'].get('pending_question') or state['previous_brief'].get('intake', {}).get('readiness', {}).get('question')
                if card:
                    readiness.update(status='NEEDS_INPUT', question=card, blocking_questions=[card['prompt']])
            return {'readiness': readiness, 'path': [*state['path'], 'assess']}
        if code == 'KEEP_QUESTION':
            return {'readiness': deepcopy(state['previous_brief']['intake']['readiness']),
                    'path': [*state['path'], 'assess']}
        if source_gap:
            message = ('Mình chưa tự đưa source code của bạn lên server được.' if state['brief'].get('language') == 'vi'
                       else 'Deploying application source code is not supported.')
            readiness.update(status='CAPABILITY_GAP', branch='design',
                             capability_gaps=list(dict.fromkeys([*gaps, message])))
        elif analysis.get('scope', 'in_scope') != 'in_scope':
            readiness.update(status='SCOPE_UNRESOLVED')
        elif action in {'generate', 'answer', 'cost'} and gaps:
            readiness.update(status='CAPABILITY_GAP', branch='design')
        elif action == 'generate' and assessment is not None:
            profile = spec['profile']
            if profile not in PROFILES and not questions:
                questions.append('Khách vào để làm gì: chỉ xem thông tin, hay còn đăng nhập, điền form hoặc lưu dữ liệu?'
                                 if state['brief'].get('language') == 'vi' else
                                 'What should visitors do in the app: only read information, or also sign in, submit a form or save data?')
            facts = {fact['name']: fact['quote'] for fact in spec['facts']}
            # Domain-specific tool preconditions supplement the model's dynamic questions.
            if len(regions_in(spec['goal'])) == 1:
                facts.setdefault('region', regions_in(spec['goal'])[0])
            required = list(PROFILES.get(profile, ()))
            if profile == 'web_server' and any(word in facts.get('delivery', '').lower() for word in ('container', 'docker')):
                required.extend(('image', 'port'))
            vi = state['brief'].get('language') == 'vi'
            prompts = {
                'region': ('Khách hàng của bạn chủ yếu ở quốc gia hoặc khu vực nào?', 'Which country or area are most of your customers in?'),
                'application': ('Bạn dùng lệnh nào để chạy ứng dụng trên máy mình?', 'What command do you use to run the app locally?'),
                'size': ('Bạn định chạy thử với ít người hay sẽ có nhiều khách truy cập ngay từ đầu?', 'Will you start with a small trial or expect many visitors right away?'),
                'delivery': ('Bạn có muốn mình chuẩn bị server để đội kỹ thuật cài ứng dụng sau không?', 'Should I prepare a server so your developer can install the app later?'),
                'image': ('Đội kỹ thuật đã chuẩn bị Docker image nào?', 'Which Docker image has your developer prepared?'),
                'port': ('Bạn mở ứng dụng trên máy mình ở địa chỉ nào, ví dụ localhost:3000?', 'What address do you use to open the app locally, for example localhost:3000?'),
            }
            for field in required:
                present = bool(facts.get(field))
                valid = present
                if field == 'region' and present:
                    locations = regions_in(facts[field])
                    valid = len(locations) == 1 and locations[0] in SUPPORTED_REGIONS
                    if len(locations) == 1 and locations[0] not in SUPPORTED_REGIONS:
                        code = locations[0]
                        place = f'{REGIONS[code]} ({code})' if code in REGIONS else code
                        readiness['capability_gaps'] = [*gaps, f'tạo code cho Region {place}' if vi else f'generating code for {place}']
                elif field == 'size' and present:
                    valid = any(value in normal(facts[field]) for value in ('t3.micro', 't3.small', 't3.medium', 'small', 'balanced', 'larger', 'can bang', 'nho', 'lon'))
                elif field == 'delivery' and present:
                    valid = any(value in normal(facts[field]) for value in ('prepare', 'chuan bi', 'docker', 'container'))
                elif field == 'port' and present:
                    valid = facts[field].isdigit() and 1 <= int(facts[field]) <= 65535
                readiness['checks'].append({'field': field, 'status': 'VALID' if valid else 'INVALID' if present else 'MISSING'})
                if not valid and not questions:
                    questions.append(prompts[field][0 if vi else 1])
            readiness.update(status='NEEDS_INPUT' if questions else 'READY', branch='clarify' if questions else 'handoff')
            if readiness['capability_gaps']:
                readiness.update(status='CAPABILITY_GAP', branch='design')
        elif action == 'generate':
            # Compatibility for offline fixtures/older model schemas. The engine
            # must collect and validate its own inputs; this is not a READY claim.
            readiness.update(status='ENGINE_INTAKE', branch='handoff')
        elif action == 'answer' and assessment is not None and not state['context'].get('pending_question'):
            questions.append('Which pending request are you answering?' if state['brief'].get('language') != 'vi'
                             else 'Bạn đang nói thêm về phần nào vậy?')
            readiness.update(status='NEEDS_INPUT', branch='clarify')
        elif action == 'cost' and assessment is not None and (state['context'].get('run') or {}).get('status') != 'SUCCEEDED':
            questions.append('Do you want design cost guidance, or an estimate for existing Terraform?' if state['brief'].get('language') != 'vi'
                             else 'Bạn muốn mình ước tính cho thiết kế đang bàn, hay cho file Terraform bạn đã có?')
            readiness.update(status='NEEDS_INPUT', branch='clarify')
        elif action == 'answer':
            readiness.update(status='ENGINE_INPUT', branch='handoff')
        elif gaps and state['brief'].get('unsupported'):
            # A known selected requirement is unsupported; deployment details do
            # not make that generator available. Unselected alternatives remain
            # eligible for clarification instead of becoming permanent blockers.
            readiness.update(status='CAPABILITY_GAP')
        elif action == 'advise' and questions:
            readiness.update(status='NEEDS_INPUT', branch='clarify')
        elif gaps:
            readiness.update(status='CAPABILITY_GAP')
        if readiness['status'] == 'CAPABILITY_GAP':
            readiness['design_questions'] = list(questions)
            readiness['blocking_questions'] = []
        if readiness['status'] == 'NEEDS_INPUT' and questions:
            replacement = _recover_novice_question(state, questions)
            if replacement:
                questions = [replacement]
                readiness['blocking_questions'] = questions
                readiness['question_recovery'] = 'plain_language_or_repeat'
        return {'readiness': readiness, 'path': [*state['path'], 'assess']}

    @observe('intake.clarify', 'agent')
    def _clarify(self, state):
        questions = state['readiness']['blocking_questions']
        decision = Decision('advise', questions[0], source='policy', diagnostic='INTAKE_NEEDS_INPUT')
        return {'decision': decision, 'path': [*state['path'], 'clarify']}

    @observe('intake.design', 'agent')
    def _design(self, state):
        if _source_deployment_request(state['text']):
            reply = _source_deployment_reply(state['brief'].get('language', 'en'))
        elif state['brief'].get('unsupported'):
            reply = planning_reply(state['brief'], state['text'])
        else:
            gaps = '; '.join(state['readiness']['capability_gaps'])
            reply = (f'Mình chưa viết code được cho phần: {gaps}. Mình vẫn giữ nguyên yêu cầu của bạn để bàn tiếp thiết kế, không tự thay bằng bản nhỏ hơn.'
                     if state['brief'].get('language') == 'vi' else
                     f'I can’t generate code for the entire request yet. I can still help you plan the full design, including {gaps}.')
        return {'decision': Decision('advise', reply, diagnostic='SCOPE_NOT_SUPPORTED'),
                'path': [*state['path'], 'design']}

    @observe('intake.handoff', 'agent')
    def _handoff(self, state):
        return {'path': [*state['path'], 'handoff']}

    @observe('intake.respond', 'agent')
    def _respond(self, state):
        return {'path': [*state['path'], 'respond']}
