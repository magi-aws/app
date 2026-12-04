#!/usr/bin/env python3
"""Read back system-50 traces and actual responses from LangSmith, without model calls.

The benchmark's grades remain unchanged. Cloud presence, parent-tree integrity and
response evidence are reported separately; they do not establish answer quality.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import Counter
from datetime import datetime, timezone
import argparse
import json
import os
from pathlib import Path
import re
import socket
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from dotenv import dotenv_values


SELECTS = ['ID', 'NAME', 'PARENT_RUN_IDS', 'TRACE_ID', 'THREAD_ID', 'METADATA',
           'RUN_TYPE', 'STATUS', 'INPUTS', 'OUTPUTS', 'ERROR', 'TOTAL_TOKENS',
           'PROMPT_TOKENS', 'COMPLETION_TOKENS', 'APP_PATH']
PRIVATE = re.compile(r'authorization|cookie|password|secret|api.?key|access.?token|'
                     r'refresh.?token|session.?token|private.?key|credential|'
                     r'(?:^|[_-])token$|reasoning|chain.?of.?thought|thinking', re.I)
SAFE_ID = re.compile(r'[a-z0-9][a-z0-9-]{0,79}')
TRACE_ID = re.compile(r'[a-f0-9]{32}')
THREAD_ID = re.compile(r'(?:[a-f0-9]{32}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})')
USAGE_FIELDS = ('prompt_tokens', 'completion_tokens', 'total_tokens')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args):
        return None


class CloudError(Exception):
    """A safe error code only: never a response body, header or credential."""


class Sanitizer:
    def __init__(self, values):
        self.secrets = sorted({value for key, value in {**os.environ, **values}.items()
                               if value and PRIVATE.search(key) and len(value) >= 8}, key=len, reverse=True)

    def __call__(self, value, depth=0):
        if depth > 16:
            return '[depth limit]'
        if isinstance(value, dict):
            sensitive_value = any(PRIVATE.search(str(value.get(key, ''))) for key in ('name', 'field'))
            return {str(key): '[REDACTED]' if PRIVATE.search(str(key)) or key == 'value' and sensitive_value
                    else self(item, depth + 1) for key, item in list(value.items())[:1000]}
        if isinstance(value, (list, tuple)):
            return [self(item, depth + 1) for item in value[:2000]]
        if isinstance(value, str):
            for secret in self.secrets:
                value = value.replace(secret, '[REDACTED]')
            value = re.sub(r'-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----',
                           '[REDACTED]', value, flags=re.S)
            value = re.sub(r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+',
                           '[REDACTED]', value)
            value = re.sub(r'''(?ix)((?:authorization|password|secret|api[_-]?key|access[_-]?token|refresh[_-]?token|session[_-]?token)["']?\s*[=:]\s*)(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|(?:Bearer\s+)?[^\s,;]+)''',
                           r'\1[REDACTED]', value)
            return value[:64000] + ('…[truncated]' if len(value) > 64000 else '')
        return value if value is None or isinstance(value, (int, float, bool)) else {'type': type(value).__name__}


class Cloud:
    def __init__(self, values, deadline):
        endpoint = (values.get('LANGSMITH_ENDPOINT') or '').strip().rstrip('/')
        parsed = urlsplit(endpoint)
        if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
                or parsed.query or parsed.fragment or parsed.path not in ('', '/api/v1')):
            raise ValueError('Set an explicit HTTPS LANGSMITH_ENDPOINT without credentials or query parameters.')
        try:
            parsed.port
        except ValueError:
            raise ValueError('LANGSMITH_ENDPOINT has an invalid port.') from None
        self.origin = f'{parsed.scheme}://{parsed.netloc}'
        self.deadline = deadline
        key = (values.get('LANGSMITH_API_KEY') or '').strip()
        workspace = (values.get('LANGSMITH_WORKSPACE_ID') or '').strip()
        if not key or any(ord(char) < 32 or ord(char) == 127 for char in key + workspace):
            raise ValueError('A valid LANGSMITH_API_KEY is required; header controls are forbidden.')
        self.headers = {'x-api-key': key, 'Content-Type': 'application/json', 'Accept': 'application/json'}
        if workspace:
            self.headers['X-Tenant-Id'] = workspace
        self.values = values

    def read(self, path, body=None):
        # The POST route is LangSmith's read-only runs query, not a write/replay.
        request = Request(self.origin + path, headers=self.headers,
                          data=json.dumps(body).encode() if body is not None else None)
        if time.monotonic() >= self.deadline:
            raise CloudError('READBACK_DEADLINE')
        try:
            with build_opener(NoRedirect()).open(request, timeout=min(12, max(.1, self.deadline - time.monotonic()))) as response:
                data = response.read(32 * 1024 * 1024 + 1)
            if len(data) > 32 * 1024 * 1024:
                raise CloudError('RESPONSE_TOO_LARGE')
            return json.loads(data)
        except HTTPError as error:
            code = error.code
            error.close()
            raise CloudError(f'HTTP_{code}') from None
        except (URLError, OSError, socket.timeout, TimeoutError):
            raise CloudError('NETWORK_UNAVAILABLE') from None
        except (ValueError, UnicodeError):
            raise CloudError('INVALID_JSON_RESPONSE') from None

    def resolve(self):
        values = self.values
        agent = (values.get('LANGSMITH_AGENT_ID') or '').strip()
        environment = (values.get('LANGSMITH_AGENT_ENVIRONMENT') or '').strip().upper()
        project_name = (values.get('LANGSMITH_PROJECT') or '').strip()
        if agent or environment:
            if (not agent or environment not in {'LOCAL', 'DEVELOPMENT', 'STAGING', 'PRODUCTION'} or project_name):
                raise ValueError('Use either a registered agent/environment pair or LANGSMITH_PROJECT, not both.')
            result = self.read('/api/v1/sessions/resolutions?' + urlencode(
                {'kind': 'AGENT', 'id': agent, 'environment': environment}))
            project = result.get('session_id') if isinstance(result, dict) else None
        else:
            if not project_name:
                raise ValueError('LANGSMITH_PROJECT or an agent/environment pair is required.')
            result = self.read('/api/v1/sessions?' + urlencode({'name': project_name}))
            project = next((item.get('id') for item in result if isinstance(item, dict)
                            and item.get('name') == project_name), None) if isinstance(result, list) else None
        if not isinstance(project, str) or not THREAD_ID.fullmatch(project):
            raise CloudError('DESTINATION_NOT_RESOLVED')
        return project

    def thread(self, project, identifier):
        items, cursor = [], None
        for _page in range(5):
            query = {'project_ids': [project], 'filter': 'eq(thread_id, ' + json.dumps(identifier) + ')',
                     'page_size': 1000, 'selects': SELECTS}
            if cursor:
                query['cursor'] = cursor
            result = self.read('/api/v2/runs/query', query)
            if not isinstance(result, dict) or not isinstance(result.get('items'), list):
                raise CloudError('INVALID_QUERY_RESPONSE')
            if any(not isinstance(item, dict) for item in result['items']):
                raise CloudError('INVALID_QUERY_ITEM')
            items.extend(result['items'])
            next_cursor = result.get('next_cursor')
            if not next_cursor:
                return {'items': items, 'pagination_complete': True}
            if not isinstance(next_cursor, str) or next_cursor == cursor:
                raise CloudError('INVALID_QUERY_CURSOR')
            cursor = next_cursor
        return {'items': items, 'pagination_complete': False}


def trace_items(items, trace_id):
    return [item for item in items if isinstance(item.get('metadata'), dict)
            and item['metadata'].get('OTEL_TRACE_ID') == trace_id]


def tree_check(spans, identifier):
    failures = []
    if not spans:
        return ['TRACE_NOT_FOUND']
    ids = {item.get('id') for item in spans if isinstance(item.get('id'), str)}
    if len(ids) != len(spans):
        failures.append('MISSING_OR_DUPLICATE_SPAN_ID')
    roots = [item for item in spans if item.get('parent_run_ids') == []]
    if len(roots) != 1 or roots[0].get('name') != 'assistant.turn':
        failures.append('EXPECTED_SINGLE_ASSISTANT_ROOT')
    cloud_traces = {item.get('trace_id') for item in spans}
    if len(cloud_traces) != 1 or None in cloud_traces:
        failures.append('CLOUD_TRACE_MISMATCH')
    by_id = {item.get('id'): item for item in spans if isinstance(item.get('id'), str)}
    root_id = roots[0].get('id') if len(roots) == 1 else None
    for item in spans:
        if item.get('thread_id') != identifier:
            failures.append('THREAD_MISMATCH')
        parents = item.get('parent_run_ids')
        if (not isinstance(parents, list) or any(not isinstance(parent, str) for parent in parents)
                or len(set(parents)) != len(parents)):
            failures.append('INVALID_PARENT_LIST')
            continue
        if item.get('id') in parents:
            failures.append('PARENT_CYCLE')
        if not set(parents) <= ids:
            failures.append('MISSING_ANCESTOR')
            continue
        if parents and root_id not in parents:
            failures.append('DISCONNECTED_FROM_ROOT')
        ancestor_depths = set()
        for parent in parents:
            ancestor_parents = by_id[parent].get('parent_run_ids')
            if not isinstance(ancestor_parents, list) or not set(ancestor_parents) <= set(parents):
                failures.append('INCONSISTENT_ANCESTRY')
            else:
                ancestor_depths.add(len(ancestor_parents))
        if ancestor_depths != set(range(len(parents))):
            failures.append('INCOMPLETE_ANCESTOR_CHAIN')
    return sorted(set(failures))


def kind(item):
    return str(item.get('run_type') or '').lower()


def usage(spans):
    llms = [item for item in spans if kind(item) == 'llm']
    result = {'llm_spans': len(llms), 'basis': 'LLM spans only; parent rollups excluded'}
    for field in USAGE_FIELDS:
        counts = [item[field] for item in llms if type(item.get(field)) is int and item[field] >= 0]
        result[field] = sum(counts) if counts else None
        result['llm_spans_missing_' + field] = len(llms) - len(counts)
    return result


def decoded(value):
    # OTLP input.value/output.value may arrive as JSON strings or native objects.
    for _ in range(3):
        if not isinstance(value, str):
            break
        try:
            value = json.loads(value)
        except (ValueError, TypeError):
            break
    return value


def responses(spans):
    return {group: [{'span_id': item.get('id'), 'run_type': item.get('run_type'),
                     'status': item.get('status'), 'outputs': decoded(item.get('outputs'))}
                    for item in spans if item.get('name') == name]
            for group, name in [('model_outputs', 'model.generate'), ('router_outputs', 'router.decision')]}


def app_reply(step):
    for key in ('reply', 'reply_text', 'assistant_reply', 'response_text'):
        if key in step:
            return step[key]
    return None


def load_report(path):
    report = json.loads(path.read_text())
    if not isinstance(report, dict) or not isinstance(report.get('cases'), list) or not report['cases']:
        raise ValueError('Report requires a nonempty cases array.')
    seen = set()
    for case in report['cases']:
        if (not isinstance(case, dict) or not isinstance(case.get('id'), str)
                or not SAFE_ID.fullmatch(case['id']) or case['id'] in seen
                or not isinstance(case.get('steps'), list)):
            raise ValueError('Each report case requires a unique safe ID and steps array.')
        seen.add(case['id'])
        if any(not isinstance(step, dict) for step in case['steps']):
            raise ValueError('Report steps must be objects.')
    return report


def write_private(path, value):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--env', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True, help='New or empty private evidence directory')
    args = parser.parse_args(argv)
    try:
        report = load_report(args.report)
        if not args.env.is_file():
            raise ValueError('The explicit env file does not exist.')
        values = dict(dotenv_values(args.env))
        sanitize = Sanitizer(values)
        deadline = time.monotonic() + 120
        cloud = Cloud(values, deadline)
        if args.out.exists() and (not args.out.is_dir() or any(args.out.iterdir())):
            raise ValueError('The output directory must be new or empty; existing evidence is not overwritten.')
        args.out.mkdir(parents=True, exist_ok=True, mode=0o700)
        args.out.chmod(0o700)
        case_directory = args.out / 'cases'
        case_directory.mkdir(mode=0o700)
    except (OSError, ValueError) as error:
        parser.error(str(error) if isinstance(error, ValueError) else 'Cannot read report/env or create the output directory.')

    targets = {}
    for case in report['cases']:
        for step in case['steps']:
            identifier = step.get('conversation_id') or case.get('conversation_id')
            trace = step.get('trace_id')
            if isinstance(identifier, str) and THREAD_ID.fullmatch(identifier) and isinstance(trace, str) and TRACE_ID.fullmatch(trace):
                targets.setdefault(identifier, set()).add(trace)
    project, resolution_error = None, None
    try:
        project = cloud.resolve()
    except (CloudError, ValueError) as error:
        resolution_error = str(error) if isinstance(error, CloudError) else 'INVALID_DESTINATION_CONFIGURATION'
    threads = {identifier: {'items': [], 'error': resolution_error, 'attempts': 0,
                            'pagination_complete': False} for identifier in targets}
    # One shared read per thread per attempt, never a separate query for each turn.
    pending = set(targets) if project else set()
    for attempt in range(3):
        if not pending or time.monotonic() >= deadline:
            break
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = {pool.submit(cloud.thread, project, identifier): identifier for identifier in pending}
            retry = set()
            for future in as_completed(futures):
                identifier = futures[future]
                threads[identifier]['attempts'] += 1
                try:
                    result = future.result()
                    threads[identifier].update(result, error=None)
                    incomplete = not result['pagination_complete'] or any(
                        tree_check(trace_items(result['items'], trace), identifier) for trace in targets[identifier])
                    if incomplete:
                        retry.add(identifier)
                except CloudError as error:
                    threads[identifier]['error'] = str(error)
                    if str(error) in {'NETWORK_UNAVAILABLE', 'HTTP_429', 'HTTP_500', 'HTTP_502', 'HTTP_503', 'HTTP_504'}:
                        retry.add(identifier)
                except Exception:
                    threads[identifier]['error'] = 'UNEXPECTED_READBACK_ERROR'
        pending = retry
        if pending and attempt < 2 and time.monotonic() < deadline:
            time.sleep(min(2 ** (attempt + 1), max(0, deadline - time.monotonic())))

    case_summaries, unique_spans = [], {}
    for case in report['cases']:
        steps, case_spans = [], {}
        for index, original in enumerate(case['steps'], 1):
            identifier = original.get('conversation_id') or case.get('conversation_id')
            trace = original.get('trace_id')
            thread = threads.get(identifier, {}) if isinstance(identifier, str) else {}
            spans = trace_items(thread.get('items', []), trace) if isinstance(trace, str) and TRACE_ID.fullmatch(trace) else []
            failures = tree_check(spans, identifier)
            if not isinstance(trace, str) or not TRACE_ID.fullmatch(trace):
                failures.append('MISSING_OR_INVALID_OTEL_TRACE_ID')
            if not isinstance(identifier, str) or not THREAD_ID.fullmatch(identifier):
                failures.append('MISSING_OR_INVALID_CONVERSATION_ID')
            if thread.get('error'):
                failures.append(thread['error'])
            if spans and not thread.get('pagination_complete'):
                failures.append('THREAD_PAGINATION_INCOMPLETE')
            if resolution_error:
                failures.append(resolution_error)
            kinds = Counter(kind(item) or 'unknown' for item in spans)
            response = responses(spans)
            entry = {key: original.get(key) for key in ('step', 'action', 'run_status', 'passed', 'failures')}
            entry.update(step=original.get('step', index), conversation_id=identifier, otel_trace_id=trace,
                cloud_readback_status='verified' if not failures else 'not_verified',
                cloud_failures=sorted(set(failures)), cloud_trace_ids=sorted({item.get('trace_id') for item in spans if item.get('trace_id')}),
                span_count=len(spans), span_kinds=dict(kinds), llm_usage=usage(spans), app_visible_reply=app_reply(original),
                app_reply_source='benchmark report' if app_reply(original) is not None else 'not_available',
                response_evidence=response,
                error_spans=[{'span_id': item.get('id'), 'name': item.get('name'), 'status': item.get('status'),
                              'error': item.get('error')} for item in spans if item.get('error') or str(item.get('status')).lower() == 'error'],
                read_attempts=thread.get('attempts', 0))
            steps.append(entry)
            for item in spans:
                key = (item.get('trace_id'), item.get('id'))
                case_spans[key] = item
                unique_spans[key] = item
        case_summary = {key: case.get(key) for key in ('id', 'title', 'difficulty', 'capability', 'services', 'passed')}
        case_summary.update(cloud_readback_status='verified' if steps and all(step['cloud_readback_status'] == 'verified' for step in steps) else 'not_verified',
                            steps=steps, llm_usage=usage(list(case_spans.values())))
        write_private(case_directory / (case['id'] + '.json'), sanitize({**case_summary, 'cloud_spans': list(case_spans.values())}))
        case_summaries.append(case_summary)

    all_steps = [step for case in case_summaries for step in case['steps']]
    verified_cases = sum(case['cloud_readback_status'] == 'verified' for case in case_summaries)
    summary = {'protocol': 'magi.system50.cloud-readback.v1', 'provider': 'langsmith',
        'read_at': datetime.now(timezone.utc).isoformat(), 'source_report': str(args.report),
        'cloud_readback_status': 'verified' if verified_cases == len(case_summaries) else 'not_verified',
        'project_id': project, 'resolution_error': resolution_error, 'total_cases': len(case_summaries),
        'verified_cases': verified_cases, 'not_verified_cases': len(case_summaries) - verified_cases,
        'total_steps': len(all_steps), 'verified_steps': sum(step['cloud_readback_status'] == 'verified' for step in all_steps),
        'threads_requested': len(targets), 'read_concurrency': 3, 'deadline_seconds': 120,
        'unique_span_count': len(unique_spans), 'span_kinds': dict(Counter(kind(item) or 'unknown' for item in unique_spans.values())),
        'llm_usage': usage(list(unique_spans.values())),
        'limitations': ['Cloud presence and parent links do not evaluate semantic answer quality.',
            'Original benchmark grades are preserved; no new score is inferred from response text.',
            'Usage sums only provider-reported LLM span fields, deduplicated across reused traces; parent rollups are excluded.',
            'Missing traces, outputs and usage remain explicit; no model or AWS workload operation is invoked.'],
        'cases': case_summaries}
    write_private(args.out / 'summary.json', sanitize(summary))
    print(json.dumps({key: summary[key] for key in ('cloud_readback_status', 'total_cases', 'verified_cases',
        'not_verified_cases', 'total_steps', 'verified_steps', 'unique_span_count')}))
    return 0 if summary['cloud_readback_status'] == 'verified' else 1


if __name__ == '__main__':
    raise SystemExit(main())
