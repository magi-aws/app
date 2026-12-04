"""LangGraph intake: interpret, update a sourced spec, and gate engine handoff.

Graph nodes have no external write tools. The conversation repository persists
the completed turn atomically; generation receipts continue to own side effects.
This graph deliberately has no native checkpointer/interrupt and does not claim
mid-node resume. A later user message starts a turn with the persisted spec.
"""
from copy import deepcopy
import hashlib
import json
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from ..tracing import observe
from .brief import planning_reply, regions_in
from .routing import Decision
from .understanding import reconcile
from .text import normal


PROFILES = {
    'private_s3': ('region',),
    'isolated_network': ('region',),
    'isolated_ec2': ('region',),
    'web_server': ('application', 'region', 'size', 'delivery'),
}
SUPPORTED_REGIONS = {'ap-southeast-1', 'ap-northeast-1', 'eu-central-1'}


class IntakeState(TypedDict, total=False):
    text: str
    messages: list
    previous_brief: dict
    brief: dict
    context: dict
    analysis: dict | None
    decision: Decision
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
        state = self.graph.invoke({'text': text, 'messages': messages, 'previous_brief': previous_brief,
            'brief': brief, 'context': context, 'path': []}, config={'recursion_limit': 12})
        intake = {'schema': 'magi.assistant-intake.v1', 'runtime': 'langgraph',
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
        analysis = self.understanding.analyze(state['text'], state['messages'], state['previous_brief'],
            state['context']) if self.understanding else None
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
            'facts': [{'name': name, 'quote': fact['value'], 'source_turn': fact['source_turn']}
                      for name, fact in brief.get('decisions', {}).items()],
            'assumptions': assessment.get('assumptions', []),
            'capability_gaps': list(dict.fromkeys([*brief.get('unsupported', []), *assessment.get('capability_gaps', [])]))}
        if unchanged and previous:
            values = {key: deepcopy(previous[key]) for key in values}
        fingerprint = digest(values)
        revision = previous.get('revision', 0) + int(previous.get('sha256') != fingerprint)
        spec = {**values, 'revision': revision, 'sha256': fingerprint,
                'changed_fields': [key for key in values if previous.get(key) != values[key]]}
        return {'brief': brief, 'spec': spec, 'path': [*state['path'], 'update_spec']}

    @observe('intake.select_action', 'agent')
    def _select_action(self, state):
        decision = self.router.decide(state['text'], {**state['context'], 'brief': state['brief'],
            'understanding': state['analysis'], 'intake_spec': state['spec']})
        return {'decision': decision, 'path': [*state['path'], 'select_action']}

    @observe('intake.assess', 'agent')
    def _assess(self, state):
        action, spec = state['decision'].action, state['spec']
        analysis = state['analysis'] or {}
        assessment = analysis.get('assessment')
        questions = list((assessment or {}).get('blocking_questions', []))
        gaps = spec['capability_gaps']
        readiness = {'status': 'RESPOND', 'branch': 'respond', 'proposed_action': action,
            'blocking_questions': questions, 'capability_gaps': gaps,
            'checked_profile': spec['profile'], 'checks': []}
        if analysis.get('scope', 'in_scope') != 'in_scope':
            readiness.update(status='SCOPE_UNRESOLVED')
        elif action in {'generate', 'answer', 'cost'} and gaps:
            readiness.update(status='CAPABILITY_GAP', branch='design')
        elif action == 'generate' and assessment is not None:
            profile = spec['profile']
            if profile not in PROFILES and not questions:
                questions.append('Bạn cần host file tĩnh hay cần ứng dụng chạy trên server?' if state['brief'].get('language') == 'vi'
                                 else 'Does this workload serve static files, or need a running application server?')
            facts = {fact['name']: fact['quote'] for fact in spec['facts']}
            # Domain-specific tool preconditions supplement the model's dynamic questions.
            if len(regions_in(spec['goal'])) == 1:
                facts.setdefault('region', regions_in(spec['goal'])[0])
            required = list(PROFILES.get(profile, ()))
            if profile == 'web_server' and any(word in facts.get('delivery', '').lower() for word in ('container', 'docker')):
                required.extend(('image', 'port'))
            vi = state['brief'].get('language') == 'vi'
            labels = {'region': ('khu vực AWS', 'AWS region'), 'application': ('ứng dụng hoặc runtime', 'application/runtime'),
                'size': ('cấu hình server', 'server size'), 'delivery': ('cách cài ứng dụng', 'application delivery'),
                'image': ('Docker image công khai', 'public Docker image'), 'port': ('cổng container', 'container port')}
            for field in required:
                present = bool(facts.get(field))
                valid = present
                if field == 'region' and present:
                    locations = regions_in(facts[field])
                    valid = len(locations) == 1 and locations[0] in SUPPORTED_REGIONS
                    if len(locations) == 1 and locations[0] not in SUPPORTED_REGIONS:
                        readiness['capability_gaps'] = [*gaps, f'Generation region is not supported: {locations[0]}']
                elif field == 'size' and present:
                    valid = any(value in normal(facts[field]) for value in ('t3.micro', 't3.small', 't3.medium', 'small', 'balanced', 'larger', 'can bang', 'nho', 'lon'))
                elif field == 'delivery' and present:
                    valid = any(value in normal(facts[field]) for value in ('prepare', 'chuan bi', 'docker', 'container'))
                elif field == 'port' and present:
                    valid = facts[field].isdigit() and 1 <= int(facts[field]) <= 65535
                readiness['checks'].append({'field': field, 'status': 'VALID' if valid else 'INVALID' if present else 'MISSING'})
                if not valid and not questions:
                    label = labels[field][0 if vi else 1]
                    questions.append(f'Bạn chọn {label} nào?' if vi else f'Which {label} should be used?')
            readiness.update(status='NEEDS_INPUT' if questions else 'READY', branch='clarify' if questions else 'handoff')
            if readiness['capability_gaps']:
                readiness.update(status='CAPABILITY_GAP', branch='design')
        elif action == 'generate':
            # Compatibility for offline fixtures/older model schemas. The engine
            # must collect and validate its own inputs; this is not a READY claim.
            readiness.update(status='ENGINE_INTAKE', branch='handoff')
        elif action == 'answer' and assessment is not None and not state['context'].get('pending_question'):
            questions.append('Which pending request are you answering?' if state['brief'].get('language') != 'vi'
                             else 'Bạn đang bổ sung thông tin cho yêu cầu nào?')
            readiness.update(status='NEEDS_INPUT', branch='clarify')
        elif action == 'cost' and assessment is not None and (state['context'].get('run') or {}).get('status') != 'SUCCEEDED':
            questions.append('Do you want design cost guidance, or an estimate for existing Terraform?' if state['brief'].get('language') != 'vi'
                             else 'Bạn cần tư vấn chi phí thiết kế hay ước tính từ Terraform đã có?')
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
        return {'readiness': readiness, 'path': [*state['path'], 'assess']}

    @observe('intake.clarify', 'agent')
    def _clarify(self, state):
        questions = state['readiness']['blocking_questions']
        decision = Decision('advise', questions[0], source='policy', diagnostic='INTAKE_NEEDS_INPUT')
        return {'decision': decision, 'path': [*state['path'], 'clarify']}

    @observe('intake.design', 'agent')
    def _design(self, state):
        if state['brief'].get('unsupported'):
            reply = planning_reply(state['brief'], state['text'])
        else:
            gaps = '; '.join(state['readiness']['capability_gaps'])
            reply = (f'Bộ sinh hiện chưa hỗ trợ đầy đủ: {gaps}. Mình giữ yêu cầu để tiếp tục thiết kế, không thay bằng một mẫu nhỏ hơn.'
                     if state['brief'].get('language') == 'vi' else
                     f'The generator does not support the full requirement: {gaps}. Your requirement is retained for design guidance; no smaller template is substituted.')
        return {'decision': Decision('advise', reply, diagnostic='SCOPE_NOT_SUPPORTED'),
                'path': [*state['path'], 'design']}

    @observe('intake.handoff', 'agent')
    def _handoff(self, state):
        return {'path': [*state['path'], 'handoff']}

    @observe('intake.respond', 'agent')
    def _respond(self, state):
        return {'path': [*state['path'], 'respond']}
