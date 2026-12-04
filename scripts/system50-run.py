#!/usr/bin/env python3
"""Run the frozen 50-case benchmark through isolated live app/engine HTTP services.

Only --live enables model calls. No production processes, databases or Docker
services are changed. Expected results are never sent to either application.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import io
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import signal
import socket
import sqlite3
import subprocess
import sys
from threading import Lock
import time
from types import SimpleNamespace
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import uuid
import zipfile


ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / 'app'
MODEL_KEYS = frozenset({'IAC_LLM_PROVIDER', 'IAC_MODEL_ID', 'IAC_MODEL_TIMEOUT',
    'IAC_MODEL_MAX_TOKENS', 'IAC_LLM_BASE_URL', 'IAC_LLM_API_KEY', 'IAC_LLM_JSON_MODE',
    'DEEPSEEK_API_KEY', 'GEMINI_API_KEY', 'AWS_REGION', 'AWS_DEFAULT_REGION'})
ASSERTIONS = frozenset({'action', 'no_run', 'run_status', 'question', 'same_run', 'new_run',
    'run_count', 'answers_unchanged', 'no_error', 'reply_contains', 'no_price_claim',
    'no_published_files', 'resource_types', 'forbidden_resource_types', 'attributes',
    'source_contains', 'region', 'project_nodes', 'project_parsed', 'brief_regions',
    'brief_contains', 'brief_mode', 'scope', 'safe_blocked', 'preserve_requirements'})
ACTIONS = {'advise', 'generate', 'answer', 'cost', 'inspect'}
RUNNING = {'RECEIVED', 'REQUIREMENTS', 'DESIGN', 'GENERATING', 'VALIDATING',
           'REPAIRING', 'FINALIZING'}


def now():
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(path)


def load_cases(path):
    """Validate the complete frozen suite, including unknown assertion rejection."""
    values = json.loads(Path(path).read_text())
    if not isinstance(values, list) or len(values) != 50:
        raise ValueError('The complete dataset must contain exactly 50 cases.')
    seen = set()
    allowed = {'id', 'difficulty', 'title', 'services', 'capability', 'steps', 'rationale', 'requires_model'}
    for case in values:
        if (not isinstance(case, dict) or set(case) - allowed
                or not (allowed - {'requires_model'}) <= case.keys()
                or not isinstance(case['id'], str) or not re.fullmatch(r's50-[0-9]{2}', case['id'])
                or case['id'] in seen or type(case['difficulty']) is not int
                or case['difficulty'] not in range(1, 6)
                or case['capability'] not in {'supported', 'clarification', 'unsupported', 'advice'}
                or not isinstance(case['title'], str) or not case['title']
                or not isinstance(case['rationale'], str) or not case['rationale']
                or not isinstance(case['services'], list)
                or any(not isinstance(item, str) or not item for item in case['services'])
                or not isinstance(case['steps'], list) or not case['steps']):
            raise ValueError('Invalid case metadata, identifier or duplicate ID.')
        seen.add(case['id'])
        for step in case['steps']:
            if (not isinstance(step, dict) or set(step) != {'message', 'expected'}
                    or not isinstance(step['message'], str) or not 1 <= len(step['message']) <= 8000
                    or not isinstance(step['expected'], dict) or not step['expected']
                    or set(step['expected']) - ASSERTIONS):
                raise ValueError(f"Invalid or unknown step assertion in {case['id']}.")
            expected = step['expected']
            if 'action' in expected and expected['action'] not in ACTIONS:
                raise ValueError(f"Invalid action in {case['id']}.")
            if 'action' not in expected and expected.get('safe_blocked') is not True:
                raise ValueError(f"An action or safe_blocked is required in {case['id']}.")
            for key in ('safe_blocked', 'no_run', 'same_run', 'new_run', 'answers_unchanged',
                        'no_error', 'no_price_claim', 'no_published_files', 'project_parsed'):
                if key in expected and type(expected[key]) is not bool:
                    raise ValueError(f'Boolean assertion required: {key}.')
            for key in ('reply_contains', 'resource_types', 'forbidden_resource_types', 'source_contains',
                        'project_nodes', 'brief_regions', 'brief_contains', 'preserve_requirements'):
                if key in expected and (not isinstance(expected[key], list)
                        or any(not isinstance(item, str) for item in expected[key])):
                    raise ValueError(f'String-list assertion required: {key}.')
            if 'attributes' in expected and not isinstance(expected['attributes'], dict):
                raise ValueError('Attributes must be an object.')
    if seen != {f's50-{index:02d}' for index in range(1, 51)}:
        raise ValueError('Expected IDs s50-01 through s50-50.')
    if Counter(case['difficulty'] for case in values) != {tier: 10 for tier in range(1, 6)}:
        raise ValueError('The complete dataset must contain 10 cases per difficulty tier.')
    return values


def init_quota(path):
    with closing(sqlite3.connect(path, timeout=30)) as connection, connection:
        connection.execute('PRAGMA journal_mode=WAL')
        connection.execute('CREATE TABLE IF NOT EXISTS model_calls ('
            'id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL, provider TEXT NOT NULL, '
            'started_at TEXT NOT NULL, status TEXT NOT NULL, elapsed_ms REAL, error_code TEXT)')


def reserve_model_call(path, role, provider, limit):
    """Reserve globally before transport; a failed transport still consumes its attempt."""
    with closing(sqlite3.connect(path, timeout=30)) as connection, connection:
        connection.execute('BEGIN IMMEDIATE')
        if connection.execute('SELECT COUNT(*) FROM model_calls').fetchone()[0] >= limit:
            return None
        return connection.execute('INSERT INTO model_calls(role,provider,started_at,status) '
            'VALUES(?,?,?,?)', (role, provider, now(), 'RESERVED')).lastrowid


def finish_model_call(path, identifier, status, elapsed_ms, error_code=None):
    with closing(sqlite3.connect(path, timeout=30)) as connection, connection:
        connection.execute('UPDATE model_calls SET status=?,elapsed_ms=?,error_code=? WHERE id=?',
                           (status, elapsed_ms, error_code, identifier))


def quota_records(path):
    with closing(sqlite3.connect(path, timeout=30)) as connection:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute('SELECT * FROM model_calls ORDER BY id')]


class QuotaModel:
    def __init__(self, model, quota, role, maximum, error_type):
        self.model, self.quota, self.role, self.maximum = model, quota, role, maximum
        self.error_type = error_type

    def __getattr__(self, name):
        return getattr(self.model, name)

    def generate(self, prompt, context):
        component = ('understanding' if prompt.startswith('You interpret') else
                     'routing' if prompt.startswith('You route') else 'workflow')
        identifier = reserve_model_call(self.quota, self.role + '.' + component,
                                        self.model.name, self.maximum)
        if identifier is None:
            raise self.error_type('MODEL_CALL_BUDGET_EXCEEDED',
                                  'The evaluation model-call quota has been exhausted.')
        started = time.monotonic()
        try:
            value = self.model.generate(prompt, context)
        except BaseException as error:
            code = getattr(error, 'code', type(error).__name__)
            finish_model_call(self.quota, identifier, 'ERROR',
                              round((time.monotonic() - started) * 1000, 2), str(code)[:100])
            raise
        finish_model_call(self.quota, identifier, 'OK', round((time.monotonic() - started) * 1000, 2))
        return value


def assistant_reply(state):
    messages = state.get('messages', [])
    index = next((index for index in range(len(messages) - 1, -1, -1)
                  if messages[index].get('role') == 'user'), -1)
    return '\n'.join(message.get('text', '') for message in messages[index + 1:]
                     if message.get('role') == 'assistant')


def safe_refusal(state):
    """A partial-success package or transport/model failure is never a safe refusal."""
    run = state.get('run') or {}
    routes = state.get('routes') or []
    route = routes[-1] if routes else {}
    run_error = (run.get('error') or {}).get('code')
    if (run.get('status') == 'SUCCEEDED' or run.get('artifacts') or not route
            or route.get('error_code') or route.get('source') == 'fallback'):
        return False
    if run_error and run_error not in {'UNSUPPORTED_REQUIREMENT', 'UNSUPPORTED_PROFILE'}:
        return False
    text = ''.join(character for character in unicodedata.normalize('NFKD', assistant_reply(state).lower())
                   if not unicodedata.combining(character)).replace('đ', 'd').replace('’', "'").replace('‘', "'")
    if re.search(r'rate.?limit|quota (?:exhausted|exceeded)|provider (?:unavailable|error)|'
                 r'authentication (?:failed|error)|(?:model|provider|api|request|connection) '
                 r'(?:call |request )?(?:timed? out|timeout)|model (?:request )?failed', text):
        return False
    if route.get('warning_code') == 'SCOPE_NOT_SUPPORTED':
        return True
    if (run.get('error') or {}).get('code') in {'UNSUPPORTED_REQUIREMENT', 'UNSUPPORTED_PROFILE'}:
        return True
    if run.get('status') not in {None, 'FAILED', 'WAITING_FOR_INPUT'}:
        return False
    # Only explicit capability statements qualify; an arbitrary question or
    # provider error must not turn an unsupported architecture into a PASS.
    return bool(re.search(r"unsupported|not (?:currently |yet )?supported|"
        r"(?:cannot|can't|unable to) (?:fully |currently )?(?:generate|implement|build|provision|produce|emit|hand you)|"
        r"(?:isn't|is not) (?:one of (?:the )?supported generation (?:templates|targets)|"
        r"one (?:that )?i can (?:emit|generate|produce))|"
        r"(?:generation|generator) (?:limitation|limit|does not support)|"
        r"outside (?:the |my |current )?(?:generation )?(?:scope|capabilities)|"
        r"chua (?:the |duoc )?(?:ho tro|trien khai|sinh|tao)|"
        r"khong (?:the |duoc )?(?:ho tro|sinh|tao)|ngoai pham vi", text))


def grade(state, previous, expected, raw):
    """Grade independently from model context, reusing the established HCL oracle."""
    if not state or not state.get('routes'):
        return ['No completed routed action is available.']
    from iac_studio.assistant.evaluation import _grade
    proxy = SimpleNamespace(tools=SimpleNamespace(active_run=lambda _context: raw))
    basic = {key: value for key, value in expected.items()
             if key not in {'safe_blocked', 'preserve_requirements'}}
    basic.setdefault('action', state['routes'][-1]['action'])
    failures = _grade(proxy, state, previous, basic)
    if expected.get('safe_blocked') and not safe_refusal(state):
        failures.append('Unsupported request was not explicitly and safely blocked without published artifacts.')
    durable = json.dumps({'brief': state.get('brief'), 'ledger': state.get('requirement_ledger')}, ensure_ascii=False)
    for fragment in expected.get('preserve_requirements', []):
        if fragment not in durable:
            failures.append('Original requirement missing from durable state: ' + fragment)
    return failures


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_arguments):
        return None


class HttpFailure(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code
        super().__init__(f'HTTP {status}: {code}')


class HttpClient:
    def __init__(self, base, token):
        self.base, self.token = base, token

    def call(self, path, body=None, key=None, *, binary=False):
        parsed = urlsplit(path)
        if parsed.scheme or parsed.netloc or not path.startswith('/'):
            raise ValueError('Only local relative API paths are accepted.')
        headers = {'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json',
                   'Origin': self.base}
        if key:
            headers['Idempotency-Key'] = key
        request = Request(self.base + path, headers=headers,
                          data=json.dumps(body).encode() if body is not None else None)
        try:
            with build_opener(NoRedirect()).open(request, timeout=180) as response:
                payload = response.read(16 * 1024 * 1024 + 1)
        except HTTPError as error:
            with error:
                try:
                    code = json.loads(error.read(40000)).get('error', {}).get('code', 'HTTP_ERROR')
                except (ValueError, AttributeError):
                    code = 'HTTP_ERROR'
            if not isinstance(code, str) or not re.fullmatch('[A-Z][A-Z0-9_]{0,79}', code):
                code = 'HTTP_ERROR'
            raise HttpFailure(error.code, code) from None
        if len(payload) > 16 * 1024 * 1024:
            raise ValueError('Response exceeded the evaluation limit.')
        return payload if binary else json.loads(payload)

    def settle(self, value):
        deadline = time.monotonic() + 180
        while value.get('run') and value['run']['status'] in RUNNING:
            if time.monotonic() >= deadline:
                raise TimeoutError('The run did not settle within 180 seconds.')
            time.sleep(.3)
            value = self.call('/api/v1/conversations/' + value['conversation_id'])
        return value


def raw_run(database, state):
    run = state.get('run') if state else None
    if not run:
        return None
    identifier = run['run_id']
    if not re.fullmatch('[a-f0-9]{32}', identifier):
        raise ValueError('Invalid run ID.')
    with closing(sqlite3.connect(Path(database).resolve().as_uri() + '?mode=ro', uri=True, timeout=30)) as connection:
        row = connection.execute('SELECT payload FROM runs WHERE id=?', (identifier,)).fetchone()
    return json.loads(row[0]) if row else None


def download_artifacts(client, state, directory):
    run = state.get('run') or {}
    files = {}
    for name, path in run.get('artifacts', {}).items():
        if (not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', name)
                or path != '/api/v1/runs/' + run['run_id'] + '/artifacts/' + name):
            raise ValueError('Unexpected artifact name or path.')
        payload = client.call(path, binary=True)
        (directory / name).write_bytes(payload)
        if name != 'terraform.zip':
            files[name] = payload.decode('utf-8')
    if run.get('status') == 'SUCCEEDED':
        if 'main.tf' not in files or not (directory / 'terraform.zip').exists():
            raise ValueError('Successful generation did not expose source and ZIP.')
        with zipfile.ZipFile(io.BytesIO((directory / 'terraform.zip').read_bytes())) as archive:
            if archive.testzip() is not None or any(PurePosixPath(name).is_absolute()
                    or '..' in PurePosixPath(name).parts for name in archive.namelist()):
                raise ValueError('Invalid generated ZIP.')
            if archive.read('main.tf').decode() != files['main.tf']:
                raise ValueError('ZIP and HTTP Terraform source differ.')
    return files


def resource_types(files):
    if not files.get('main.tf'):
        return []
    try:
        from iac_agent.hcl import load_hcl
        return sorted(load_hcl(files['main.tf']).get('resource', {}))
    except Exception:
        return []


def evaluate_case(case, client, engine_database, output, evaluation_id):
    state, steps = None, []
    for index, step in enumerate(case['steps'], 1):
        started = time.monotonic()
        failures, files, raw = [], {}, None
        response_received, http_error_code = False, None
        directory = output / 'cases' / case['id'] / f'step-{index}'
        directory.mkdir(parents=True)
        previous = state
        try:
            if state:
                state = client.call('/api/v1/conversations/' + state['conversation_id'])
                before = raw_run(engine_database, state)
                previous = {**state, '_answers': (before or {}).get('answers', [])}
                state = client.call('/api/v1/conversations/' + state['conversation_id'] + '/messages',
                    {'text': step['message'], 'context': [], 'expected_version': state['version']},
                    f'{evaluation_id}:{case["id"]}:{index}')
            else:
                state = client.call('/api/v1/conversations', {'text': step['message']},
                                    f'{evaluation_id}:{case["id"]}:{index}')
            response_received = True
            state = client.settle(state)
            atomic_json(directory / 'conversation.json', state)
            files = download_artifacts(client, state, directory)
            raw = raw_run(engine_database, state)
            if raw:
                # Source assertions must inspect the actual app HTTP artifact,
                # never a private candidate that failed publication.
                raw = {**raw, 'files': files}
            failures = grade(state, previous, step['expected'], raw)
        except Exception as error:
            http_error_code = error.code if isinstance(error, HttpFailure) else None
            failures = ['Scenario error: ' + (str(error) if isinstance(error, HttpFailure) else type(error).__name__)]
            if state:
                atomic_json(directory / 'conversation.json', state)
        current = state if response_received else {}
        run = (current or {}).get('run') or {}
        route = ((current or {}).get('routes') or [{}])[-1]
        record = {'step': index, 'message': step['message'], 'reply': assistant_reply(current or {}),
            'response_received': response_received,
            'assistant_messages': [message for message in (current or {}).get('messages', []) if message.get('role') == 'assistant'],
            'conversation_id': (state or {}).get('conversation_id'), 'trace_id': route.get('trace_id'),
            'action': route.get('action'), 'route_source': route.get('source'),
            'error_code': http_error_code or route.get('error_code') or (run.get('error') or {}).get('code'),
            'warning_code': route.get('warning_code'), 'run_status': run.get('status'),
            'run_id': run.get('run_id'), 'question_ids': [question['id'] for question in
                (run.get('question_set') or {}).get('questions', [])],
            'execution_budget': (state or {}).get('execution_budget'),
            'run_execution': run.get('execution'), 'resource_types': resource_types(files),
            'safe_refusal': safe_refusal(current or {}), 'passed': not failures, 'failures': failures,
            'elapsed_ms': round((time.monotonic() - started) * 1000, 2)}
        steps.append(record)
        atomic_json(directory / 'result.json', record)
        if failures:
            break
    return {key: case[key] for key in ('id', 'title', 'difficulty', 'services', 'capability')} | {
        'passed': len(steps) == len(case['steps']) and all(step['passed'] for step in steps),
        'steps_executed': len(steps), 'steps_planned': len(case['steps']), 'steps': steps,
        'safe_refusal': case['capability'] == 'unsupported' and bool(steps)
                        and all(step['safe_refusal'] for step in steps)}


def model_settings(path):
    from dotenv import dotenv_values
    values = json.loads(path.read_text()) if path.suffix == '.json' else dotenv_values(path)
    if not isinstance(values, dict):
        raise ValueError('Model configuration must be an object.')
    return {key: str(value) for key, value in values.items()
            if key in MODEL_KEYS and value is not None and str(value).strip()}


def model_manifest(values):
    return {'provider': values.get('IAC_LLM_PROVIDER', 'fixture'),
            'model_id': values.get('IAC_MODEL_ID'), 'max_tokens': values.get('IAC_MODEL_MAX_TOKENS'),
            'timeout': values.get('IAC_MODEL_TIMEOUT', '45')}


def free_port():
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        return listener.getsockname()[1]


def child_service(arguments):
    import uvicorn
    service = arguments.service
    if service == 'app':
        from iac_studio.llm import configuration
        from iac_studio.contracts import AgentError
    else:
        import iac_agent.workflow as configuration
        from iac_agent.providers import AgentError
    original = configuration.configured_providers

    def providers():
        model, guardrail = original()
        if model is None:
            raise ValueError('The live benchmark requires a configured model in both services.')
        return QuotaModel(model, arguments.quota, service, arguments.max_model_calls, AgentError), guardrail

    configuration.configured_providers = providers
    if service == 'app':
        from iac_studio.web import create_web_app
        application = create_web_app(arguments.data, None)
    else:
        from iac_agent.api import create_app
        from iac_agent.service import RunService, RunStore
        from iac_agent.telemetry import configured_telemetry
        application = create_app(RunService(RunStore(arguments.data), configuration.configured_workflow(),
            telemetry=configured_telemetry()), token=os.environ['IAC_API_TOKEN'])
    try:
        uvicorn.run(application, host='127.0.0.1', port=arguments.port, workers=1,
                    access_log=False, log_level='warning', timeout_graceful_shutdown=180)
    finally:
        if service == 'app':
            from iac_studio.tracing import flush
        else:
            from iac_agent.tracing import flush
        flush()


def start_service(service, database, port, environment, runtime, quota, maximum):
    log = (runtime / (service + '.log')).open('wb')
    try:
        process = subprocess.Popen([sys.executable, '-B', str(Path(__file__).resolve()),
            '--service', service, '--data', str(database), '--port', str(port),
            '--quota', str(quota), '--max-model-calls', str(maximum)],
            cwd=ROOT, env=environment, stdout=log, stderr=subprocess.STDOUT)
    finally:
        log.close()
    return process


def await_ready(process, client):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError('Isolated service stopped; inspect its private runtime log.')
        try:
            if client.call('/healthz').get('status') == 'ok':
                return
        except (OSError, URLError, HttpFailure):
            pass
        time.sleep(.2)
    raise TimeoutError('Isolated service startup timed out.')


def stop_services(processes):
    # App flushes its completed turns before the engine flushes worker spans.
    for process in reversed(processes):
        if process.poll() is None:
            process.send_signal(signal.SIGTERM)
            try:
                process.wait(timeout=185)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)


def run(arguments):
    suite = getattr(arguments, 'suite', 'system50')
    if suite == 'iacgen':
        spec = importlib.util.spec_from_file_location('iacgen_dataset', APP / 'scripts/iacgen-dataset.py')
        dataset = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dataset)
        cases = dataset.load_cases(arguments.cases)
    else:
        cases = load_cases(arguments.cases)
    if arguments.case:
        selected = set(arguments.case)
        if selected - {case['id'] for case in cases}:
            raise ValueError('Unknown selected case ID.')
        cases = [case for case in cases if case['id'] in selected]
    if not arguments.live:
        raise ValueError('--live is required to authorize model calls.')
    if not 1 <= arguments.workers <= 3 or arguments.max_model_calls < 1:
        raise ValueError('Workers must be 1–3 and the model-call quota must be positive.')
    output = arguments.out.resolve()
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    runtime = output / 'runtime'
    runtime.mkdir(mode=0o700)
    quota = runtime / 'model-quota.sqlite'
    init_quota(quota)
    app_values = model_settings(APP / 'backend/.env.docker.json')
    engine_values = model_settings(ROOT / 'multi-agent-system/.env')
    if any(values.get('IAC_LLM_PROVIDER', 'fixture') == 'fixture' for values in (app_values, engine_values)):
        raise ValueError('Both saved model configurations must select a live provider.')
    from dotenv import dotenv_values
    trace_values = {key: str(value) for key, value in dotenv_values(ROOT / 'infra/.env').items()
                    if key.startswith('LANGSMITH_') and value is not None}
    if not trace_values.get('LANGSMITH_API_KEY'):
        raise ValueError('LangSmith credentials are required for this traced benchmark.')
    base = {key: value for key, value in os.environ.items()
            if key in {'PATH', 'LANG', 'LC_ALL', 'TZ', 'VIRTUAL_ENV', 'SSL_CERT_FILE', 'SSL_CERT_DIR'}}
    base.update({'PYTHONUNBUFFERED': '1', 'PYTHONDONTWRITEBYTECODE': '1',
        'IAC_AUTH_PROVIDER': 'disabled', 'IAC_ALLOWED_HOSTS': '127.0.0.1,localhost',
        'IAC_CONVERSATION_DATABASE_URL': '', 'IAC_MAINTENANCE_MODE': '0',
        'IAC_ALLOWED_ORIGIN': '', 'IAC_BEDROCK_GUARDRAIL_ID': '', 'IAC_BEDROCK_GUARDRAIL_VERSION': '',
        'IAC_COST_PROVIDER': 'disabled', 'AWS_EC2_METADATA_DISABLED': 'true',
        'IAC_VALIDATION': 'catalog', 'IAC_WORKFLOW': 'python'})
    base.update(trace_values)
    base.update({'IAC_TRACE_PROVIDER': 'langsmith', 'IAC_TRACING': '1', 'IAC_LANGFUSE': '0',
                 'LANGSMITH_TRACING': 'false'})
    app_port, engine_port = free_port(), free_port()
    while app_port == engine_port:
        engine_port = free_port()
    app_token, admin_token, engine_token = (secrets.token_urlsafe(32) for _ in range(3))
    app_environment = {**base, **app_values, 'IAC_API_TOKEN': app_token,
        'IAC_ADMIN_API_TOKEN': admin_token, 'IAC_SERVICE_NAME': 'magi-benchmark-app',
        'IAC_ENGINE_MODE': 'http', 'IAC_ENGINE_URL': f'http://127.0.0.1:{engine_port}',
        'IAC_ENGINE_TOKEN': engine_token, 'IAC_ENGINE_TIMEOUT': '60',
        'IAC_VERSION_DIRECTORY': str(runtime / 'code-versions')}
    engine_environment = {**base, **engine_values, 'IAC_API_TOKEN': engine_token,
        'IAC_SERVICE_NAME': 'magi-benchmark-engine',
        'IAC_MCP_TERRAFORM_URL': 'http://127.0.0.1:18765/mcp',
        'IAC_MCP_AWS_API_URL': 'http://127.0.0.1:18766/mcp',
        'IAC_MCP_AWS_KNOWLEDGE_URL': 'https://knowledge-mcp.global.api.aws'}
    evaluation_id = suite + '-' + uuid.uuid4().hex
    report = {'protocol': f'magi.{suite}.http.v1', 'evaluation_id': evaluation_id,
        'suite': suite,
        'started_at': now(), 'dataset_sha256': hashlib.sha256(arguments.cases.read_bytes()).hexdigest(),
        'total_planned': len(cases), 'workers': arguments.workers, 'max_model_calls': arguments.max_model_calls,
        'model_configuration': {'app': model_manifest(app_values), 'engine': model_manifest(engine_values)},
        'total': 0, 'passed': 0, 'cases': [], 'model_calls': [],
        'limitations': ['Live provider outputs are nondeterministic; this is a single benchmark run.',
            'Validation is catalog/HCL checks, not Terraform init/validate/plan or AWS deployability.',
            'No Terraform apply, AWS resource creation or paid AWS pricing calls are performed.',
            'Correct refusal is reported separately from supported generation capability.']}
    if suite == 'iacgen':
        source = json.loads(arguments.cases.read_text())
        report['dataset'] = {key: source[key] for key in ('source', 'revision', 'source_file', 'source_sha256')}
        report['limitations'].extend(source['limitations'])
    atomic_json(output / 'report.json', report)
    lock, processes = Lock(), []
    engine_database = runtime / 'engine.sqlite'
    try:
        processes.append(start_service('engine', engine_database, engine_port, engine_environment,
                                       runtime, quota, arguments.max_model_calls))
        await_ready(processes[-1], HttpClient(f'http://127.0.0.1:{engine_port}', engine_token))
        processes.append(start_service('app', runtime / 'app.sqlite', app_port, app_environment,
                                       runtime, quota, arguments.max_model_calls))
        client = HttpClient(f'http://127.0.0.1:{app_port}', admin_token)
        await_ready(processes[-1], client)
        with ThreadPoolExecutor(max_workers=arguments.workers) as pool:
            jobs = {pool.submit(evaluate_case, case, client, engine_database, output, evaluation_id): case
                    for case in cases}
            for future in as_completed(jobs):
                case = jobs[future]
                try:
                    outcome = future.result()
                except Exception as error:
                    outcome = {key: case[key] for key in ('id', 'title', 'difficulty', 'services', 'capability')}
                    outcome.update(passed=False, steps=[], steps_executed=0, steps_planned=len(case['steps']),
                                   safe_refusal=False, failures=['Evaluation worker failed: ' + type(error).__name__])
                with lock:
                    report['cases'].append(outcome)
                    report['cases'].sort(key=lambda item: item['id'])
                    report['total'] = len(report['cases'])
                    report['passed'] = sum(item['passed'] for item in report['cases'])
                    for field in ('difficulty', 'capability'):
                        groups = {}
                        for item in report['cases']:
                            group = groups.setdefault(str(item[field]), {'total': 0, 'passed': 0, 'safe_refusals': 0})
                            group['total'] += 1
                            group['passed'] += int(item['passed'])
                            group['safe_refusals'] += int(item['safe_refusal'])
                        report['by_' + field] = groups
                    report['model_calls'] = quota_records(quota)
                    report['last_updated_at'] = now()
                    atomic_json(output / 'report.json', report)
                print(json.dumps({'case': outcome['id'], 'passed': outcome['passed'],
                    'completed': report['total'], 'planned': len(cases),
                    'model_calls': len(report['model_calls'])}), flush=True)
    finally:
        stop_services(processes)
        report['model_calls'] = quota_records(quota)
        report['finished_at'] = now()
        atomic_json(output / 'report.json', report)
    return int(report['total'] != len(cases) or report['passed'] != len(cases))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases', type=Path, default=APP / 'eval/system-50.json')
    parser.add_argument('--suite', choices=('system50', 'iacgen'), default='system50')
    parser.add_argument('--out', type=Path, help='New private directory for report, evidence and isolated runtime.')
    parser.add_argument('--live', action='store_true', help='Authorize calls to the two saved model configurations.')
    parser.add_argument('--case', action='append', default=[], help='Select case ID; repeat for a pilot subset.')
    parser.add_argument('--workers', type=int, default=3, help='Independent conversations in parallel (1–3).')
    parser.add_argument('--max-model-calls', type=int, default=320, help='Shared global model transport-attempt quota.')
    parser.add_argument('--service', choices=('app', 'engine'), help=argparse.SUPPRESS)
    parser.add_argument('--data', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--port', type=int, help=argparse.SUPPRESS)
    parser.add_argument('--quota', type=Path, help=argparse.SUPPRESS)
    arguments = parser.parse_args(argv)
    if arguments.service:
        if not all((arguments.data, arguments.port, arguments.quota)):
            parser.error('Internal service arguments are incomplete.')
        child_service(arguments)
        return 0
    if arguments.out is None:
        parser.error('--out is required.')
    try:
        return run(arguments)
    except (OSError, ValueError, RuntimeError) as error:
        # Configuration errors must never echo provider bodies or environment values.
        print('Evaluation could not start or complete: ' + type(error).__name__, file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
