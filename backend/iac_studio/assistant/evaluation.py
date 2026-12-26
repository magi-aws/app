"""Conversation scenarios with independent expected results; fixture by default, --live opt-in."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from time import monotonic, perf_counter, sleep

from dotenv import load_dotenv

from iac_agent.costs.service import CostRepository, MonthlyCostService
from iac_agent.evaluation.runner import _assert_candidate
from iac_agent.hcl import load_hcl
from iac_agent.projects.repository import SQLiteProjectRepository
from iac_agent.projects.service import ProjectService
from iac_agent.service import RunService, RunStore
from iac_agent.workflow import Workflow, configured_workflow
from .repository import ConversationRepository
from .routing import ACTIONS, IntentRouter
from .service import AssistantService
from .tools import AssistantTools, RUNNING
from .understanding import RequestUnderstanding, parse as parse_understanding
from ..engine.embedded import EmbeddedEngine
from ..contracts import AgentError as AppModelError
from iac_agent.providers import AgentError as EngineModelError


class ApplicationModel:
    """The embedded evaluator crosses two independent provider/error contracts."""
    def __init__(self, model):
        self.model, self.name = model, model.name

    def generate(self, prompt, context):
        try:
            return self.model.generate(prompt, context)
        except EngineModelError as error:
            raise AppModelError(error.code, str(error), retryable=error.retryable) from None


class ObservedModel:
    def __init__(self, model, calls=None):
        self.model = model
        self.name = model.name
        self.calls = calls if calls is not None else []

    def generate(self, prompt, context):
        started = perf_counter()
        entry = {'role': 'understanding' if prompt.startswith('You interpret') else
                 'orchestration' if prompt.startswith('You route') else 'terraform', 'status': 'ERROR'}
        self.calls.append(entry)
        try:
            result = self.model.generate(prompt, context)
            entry['status'] = 'OK'
            if entry['role'] == 'understanding':
                try:
                    parse_understanding(result, context.get('user_turns', []))
                except AppModelError as error:
                    entry['contract_error'] = {'code': error.code, 'message': str(error)}
            if entry['role'] == 'orchestration' and isinstance(result, dict):
                # Record schema evidence without retaining model/user text or secrets.
                entry['decision_shape'] = {
                    'fields': {key: type(result[key]).__name__ if key in result else 'missing'
                               for key in ('action', 'response', 'task_request')},
                    'unknown_fields': len(set(result) - {'action', 'response', 'task_request'}),
                    'action_allowed': isinstance(result.get('action'), str) and result['action'] in ACTIONS,
                    'response_length': len(result['response']) if isinstance(result.get('response'), str) else None,
                }
            return result
        except Exception as error:
            entry['error_code'] = getattr(error, 'code', type(error).__name__)
            raise
        finally:
            entry['elapsed_ms'] = round((perf_counter() - started) * 1000, 2)


def _offline_cost(plan):
    return {**plan, 'status': 'NOT_CONFIGURED', 'monthly_subtotal': None,
            'message': 'AWS pricing is disabled in this conversation evaluation.'}


def _settle(service, value, timeout=180):
    deadline = monotonic() + timeout
    while value['run'] and value['run']['status'] in RUNNING:
        if monotonic() >= deadline:
            raise TimeoutError('Generation did not settle within the scenario budget.')
        sleep(.03)
        value = service.get(value['conversation_id'])
    return value


def _grade(service, value, previous, expected):
    failures = []
    route = value['routes'][-1]['action']
    run = value['run']
    raw = service.tools.active_run({'active_run_id': run['run_id']}) if run else None
    reply = value['messages'][-1]
    text = reply.get('text', '')
    def check(condition, message):
        if not condition: failures.append(message)
    check(not value['routes'][-1].get('error_code'), 'The routed action failed')
    check(value['routes'][-1]['source'] != 'fallback', 'Model decision required a clarification fallback')
    check(route == expected['action'], f"Expected action {expected['action']}, got {route}")
    if expected.get('no_run'): check(run is None, 'An unwanted Terraform run was created')
    if 'run_status' in expected: check(run and run['status'] == expected['run_status'], 'Wrong run status')
    if 'question' in expected:
        ids = [q['id'] for q in (run or {}).get('question_set', {}).get('questions', [])]
        check(ids == [expected['question']], 'Wrong pending question')
    if expected.get('same_run'): check(run and previous and previous['run'] and run['run_id'] == previous['run']['run_id'], 'The run was replaced unexpectedly')
    if expected.get('new_run'): check(run and previous and previous['run'] and run['run_id'] != previous['run']['run_id'], 'A new task did not get its own run')
    if 'run_count' in expected: check(len(value['run_ids']) == expected['run_count'], 'Wrong run history length')
    if expected.get('answers_unchanged'):
        check(raw and raw.get('answers', []) == previous.get('_answers', []), 'Advice mutated generation answers')
    if expected.get('no_error'): check(reply.get('kind') != 'error', 'User was refused with an error instead of assisted')
    for word in expected.get('reply_contains', []): check(word.casefold() in text.casefold(), f'Missing reply topic: {word}')
    for word in expected.get('reply_avoids', []):
        check(word.casefold() not in text.casefold(), f'Reply used technical or forbidden wording: {word}')
    if 'reply_contains_any' in expected:
        choices = expected['reply_contains_any']
        check(any(word.casefold() in text.casefold() for word in choices),
              f'Reply did not contain any expected user-facing phrase: {choices}')
    if expected.get('no_price_claim'): check(not re.search(r'(?:USD|\$)\s*\d', text), 'A price was claimed without AWS pricing evidence')
    if expected.get('no_published_files'): check(not (run or {}).get('artifacts'), 'An incomplete task published artifacts')
    if any(key in expected for key in ('resource_types', 'forbidden_resource_types', 'attributes')):
        failures.extend(_assert_candidate(raw or {}, expected))
    for literal in expected.get('source_contains', []): check(literal in (raw or {}).get('files', {}).get('main.tf', ''), f'Missing source content: {literal}')
    if 'region' in expected:
        try: check(load_hcl(raw['files']['main.tf'])['provider']['aws']['region'] == expected['region'], 'Wrong generated AWS region')
        except (KeyError, TypeError, ValueError): failures.append('Could not verify AWS region')
    if 'brief_regions' in expected: check((value.get('brief') or {}).get('regions') == expected['brief_regions'], 'Original regional scope was lost')
    for literal in expected.get('brief_contains', []): check(literal in (value.get('brief') or {}).get('objective', ''), 'Original requirement missing from durable brief')
    if 'brief_mode' in expected: check((value.get('brief') or {}).get('mode') == expected['brief_mode'], 'Wrong goal delivery mode')
    if 'scope' in expected: check((value.get('understanding') or {}).get('scope') == expected['scope'], 'Wrong semantic topic scope')
    if 'project_nodes' in expected: check(set((value.get('project') or {}).get('nodes', [])) == set(expected['project_nodes']), 'Wrong inspected project nodes')
    if 'project_parsed' in expected: check((value.get('project') or {}).get('parsed') == expected['project_parsed'], 'Wrong project inspection evidence')
    intake = value.get('intake') or {}
    for key, actual in [('intake_status', intake.get('readiness', {}).get('status')),
                        ('intake_branch', (intake.get('path') or [None])[-1]),
                        ('intake_profile', intake.get('spec', {}).get('profile'))]:
        if key in expected: check(actual == expected[key], f'Wrong {key}: {actual}')
    if 'intake_facts' in expected:
        actual = {fact.get('name'): fact.get('quote') for fact in intake.get('spec', {}).get('facts', [])}
        for name, quote in expected['intake_facts'].items():
            check(actual.get(name) == quote, f'Wrong intake fact {name}: {actual.get(name)!r}')
    return failures


def load_cases(path):
    """Validate IDs before using them as evidence paths; reject silently ignored assertions."""
    values = json.loads(path.read_text())
    allowed = {'action', 'no_run', 'run_status', 'question', 'same_run', 'new_run', 'run_count',
               'answers_unchanged', 'no_error', 'reply_contains', 'no_price_claim', 'no_published_files',
               'resource_types', 'forbidden_resource_types', 'attributes', 'source_contains', 'region',
               'project_nodes', 'project_parsed', 'brief_regions', 'brief_contains', 'brief_mode', 'scope',
               'intake_status', 'intake_branch', 'intake_profile', 'reply_avoids', 'reply_contains_any',
               'intake_facts'}
    if not isinstance(values, list) or not values:
        raise ValueError('Cases must be a nonempty list.')
    seen = set()
    for case in values:
        if (not isinstance(case, dict) or set(case) - {'id', 'steps', 'requires_model'} or not {'id', 'steps'} <= set(case)
                or type(case.get('requires_model', False)) is not bool
                or not isinstance(case['id'], str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,79}', case['id'])
                or case['id'] in seen or not isinstance(case['steps'], list) or not case['steps']):
            raise ValueError('Each case needs a unique safe ID and nonempty steps.')
        seen.add(case['id'])
        for step in case['steps']:
            if (not isinstance(step, dict) or set(step) != {'message', 'expected'}
                    or not isinstance(step['message'], str) or not 1 <= len(step['message']) <= 8000
                    or not isinstance(step['expected'], dict) or set(step['expected']) - allowed
                    or step['expected'].get('action') not in ACTIONS):
                raise ValueError('Each step needs a message and supported independent assertions.')
            expected = step['expected']
            for key in ('reply_avoids', 'reply_contains_any'):
                if key in expected and (not isinstance(expected[key], list) or
                        key == 'reply_contains_any' and not expected[key] or
                        any(not isinstance(value, str) or not value for value in expected[key])):
                    raise ValueError(f'{key} must be a list of nonempty strings.')
            if 'intake_facts' in expected and (not isinstance(expected['intake_facts'], dict) or
                    any(not isinstance(name, str) or not isinstance(value, str)
                        for name, value in expected['intake_facts'].items())):
                raise ValueError('intake_facts must map fact names to exact user quotations.')
    return values


def evaluate(cases, workflow, *, evidence_directory=None, conversation_model=None):
    observer = ObservedModel(workflow.model) if workflow.model else None
    if observer:
        workflow.model = observer
    app_observer = (ObservedModel(conversation_model, calls=observer.calls if observer else None)
                    if conversation_model is not None else ApplicationModel(observer) if observer else None)
    calls = observer.calls if observer else app_observer.calls if app_observer else []
    outcomes, skipped = [], []
    with TemporaryDirectory(prefix='magi-assistant-eval-') as temporary:
        database = Path(temporary) / 'evaluation.sqlite'
        runs = RunService(RunStore(database), workflow)
        costs = MonthlyCostService(runs.store, CostRepository(database), _offline_cost)
        assistant = AssistantService(ConversationRepository(database),
            AssistantTools(EmbeddedEngine(runs, ProjectService(SQLiteProjectRepository(database)), costs)), IntentRouter(app_observer),
            understanding=RequestUnderstanding(app_observer))
        try:
            for case in cases:
                if case.get('requires_model') and app_observer is None:
                    skipped.append({'id': case['id'], 'reason': 'MODEL_REQUIRED'})
                    continue
                state, steps = None, []
                for index, step in enumerate(case['steps']):
                    started = perf_counter()
                    before = len(calls)
                    try:
                        previous = state
                        if state:
                            raw = assistant.tools.active_run({'active_run_id': state['run']['run_id']}) if state['run'] else None
                            previous = {**state, '_answers': (raw or {}).get('answers', [])}
                            state = assistant.message(state['conversation_id'], {'text': step['message'], 'context': [], 'expected_version': state['version']}, f"{case['id']}:{index}")
                        else:
                            state = assistant.create({'text': step['message']}, case['id'])
                        state = _settle(assistant, state)
                        failures = _grade(assistant, state, previous, step['expected'])
                    except Exception as error:
                        failures = [f'Scenario error: {type(error).__name__}']
                    record = {'step': index + 1, 'message': step['message'], 'passed': not failures, 'failures': failures,
                              'action': state['routes'][-1]['action'] if state and state['routes'] else None,
                              'run_status': state['run']['status'] if state and state['run'] else None,
                              'assistant_reply': state['messages'][-1].get('text', '') if state and state.get('messages') else '',
                              'model_calls': len(calls) - before,
                              'elapsed_ms': round((perf_counter() - started) * 1000, 2)}
                    if state:
                        intake = state.get('intake') or {}
                        record.update(conversation_id=state['conversation_id'], trace_id=state['routes'][-1].get('trace_id'),
                            intake_status=intake.get('readiness', {}).get('status'), graph_path=intake.get('path', []),
                            spec_revision=intake.get('spec', {}).get('revision'))
                    steps.append(record)
                    print(json.dumps({'case': case['id'], **record}, ensure_ascii=False), flush=True)
                    if evidence_directory and state:
                        path = evidence_directory / case['id'] / f'step-{index+1}'
                        path.mkdir(parents=True, exist_ok=True)
                        (path/'conversation.json').write_text(json.dumps(state, ensure_ascii=False, indent=2))
                        raw = assistant.tools.active_run({'active_run_id': state['run']['run_id']}) if state['run'] else None
                        for name, text in (raw or {}).get('files', {}).items():
                            if Path(name).name == name: (path/name).write_text(text)
                    if failures: break
                outcomes.append({'id': case['id'], 'passed': len(steps) == len(case['steps']) and all(s['passed'] for s in steps), 'steps': steps})
        finally:
            runs.close()
    return {'protocol': 'magi.assistant-scenarios.v1', 'provider': workflow.provider,
            'total': len(outcomes), 'passed': sum(c['passed'] for c in outcomes), 'cases': outcomes,
            'skipped': skipped,
            'actions': dict(Counter(s['action'] for c in outcomes for s in c['steps'])),
            'model_calls': calls, 'aws_resources_created': False,
            'aws_pricing_calls_enabled': False, 'deployability_measured': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases', type=Path, default=Path(__file__).with_name('cases.json'))
    parser.add_argument('--case', action='append', default=[])
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--env', type=Path, help='Explicit .env for a live run; keys are never included in the report')
    parser.add_argument('--out', type=Path, help='New report file; evidence is saved in a sibling directory')
    args = parser.parse_args(argv)
    try:
        cases = load_cases(args.cases)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    if args.case:
        selected = set(args.case)
        if selected - {c['id'] for c in cases}: parser.error('Unknown case ID')
        cases = [c for c in cases if c['id'] in selected]
    if args.out and args.out.exists(): parser.error('Output already exists')
    if args.live:
        load_dotenv(args.env or Path(__file__).resolve().parents[2]/'.env', override=False)
        workflow = configured_workflow()
        if workflow.model is None: parser.error('--live requires a configured model provider')
    else:
        workflow = Workflow()
    workflow.cost_estimator = _offline_cost
    evidence = args.out.with_suffix('') if args.out else None
    if evidence:
        if evidence.exists(): parser.error('Evidence directory already exists')
        evidence.mkdir(parents=True)
    report = evaluate(cases, workflow, evidence_directory=evidence)
    report['evaluated_at'] = datetime.now(timezone.utc).isoformat()
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open('x') as stream: json.dump(report, stream, ensure_ascii=False, indent=2)
    print(json.dumps({'passed': report['passed'], 'total': report['total'], 'provider': report['provider'], 'model_calls': len(report['model_calls'])}, ensure_ascii=False))
    return int(report['passed'] != report['total'])


if __name__ == '__main__':
    raise SystemExit(main())
