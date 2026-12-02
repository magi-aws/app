#!/usr/bin/env python3
"""Compare configured models and Python/LangGraph on isolated synthetic conversations.

Requires --live to call a provider. Never loads workspace conversations or applies
Terraform. Each variant writes its own report, evidence and measured metrics.
"""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

from iac_agent.llm.http import post_json
from iac_agent.providers import DeepSeek
from iac_agent.workflow import Workflow
from iac_studio.assistant.evaluation import evaluate, load_cases
from iac_studio.llm.openai_compatible import DeepSeek as AppDeepSeek
from iac_studio.llm.http import post_json as app_post_json


def metrics(report):
    steps = [step for case in report['cases'] for step in case['steps']]
    times = sorted(step['elapsed_ms'] for step in steps)
    return {
        'passed_cases': report['passed'], 'total_cases': report['total'],
        'passed_steps': sum(step['passed'] for step in steps), 'executed_steps': len(steps),
        'model_calls': len(report['model_calls']),
        'median_step_ms': round(median(times), 2) if times else None,
        'max_step_ms': max(times) if times else None,
        'failed_cases': [case['id'] for case in report['cases'] if not case['passed']],
    }


class MeasuredWorkflow(Workflow):
    def __init__(self, *args, **kwargs):
        self.node_calls = Counter()
        self.graph_invocations = 0
        super().__init__(*args, **kwargs)
        if self.graph:
            graph = self.graph
            class Probe:
                def invoke(_probe, *args, **kwargs):
                    self.graph_invocations += 1
                    return graph.invoke(*args, **kwargs)
            self.graph = Probe()

    def _plan(self, state):
        self.node_calls['plan'] += 1
        return super()._plan(state)

    def _write_and_check(self, state):
        self.node_calls['write_and_check'] += 1
        return super()._write_and_check(state)

    def _review(self, state):
        self.node_calls['review'] += 1
        return super()._review(state)

    def _publish(self, state):
        self.node_calls['publish'] += 1
        return super()._publish(state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', required=True)
    parser.add_argument('--config', type=Path, required=True, help='Private DeepSeek app JSON configuration; never copied to reports.')
    parser.add_argument('--model', action='append', required=True)
    parser.add_argument('--workflow', choices=['python', 'langgraph'], action='append', required=True)
    parser.add_argument('--thinking', choices=['api-default', 'enabled', 'disabled'], default='api-default',
                        help='Explicit DeepSeek mode for this benchmark; never changes live app configuration.')
    parser.add_argument('--cases', type=Path, default=Path(__file__).resolve().parents[1]/'backend/iac_studio/assistant/comparison-cases.json')
    parser.add_argument('--out', type=Path, required=True, help='New output directory; existing evidence is never overwritten.')
    args = parser.parse_args()
    cases = load_cases(args.cases)
    config = json.loads(args.config.read_text())
    if config.get('IAC_LLM_PROVIDER') != 'deepseek' or not config.get('DEEPSEEK_API_KEY'):
        parser.error('This comparison requires existing DeepSeek credentials.')
    if 'langgraph' in args.workflow:
        from langgraph.graph import StateGraph  # fail before spending on any model
    args.out.mkdir(parents=True, exist_ok=False)
    args.out.chmod(0o700)
    timeout = int(config.get('IAC_MODEL_TIMEOUT', '45'))
    max_tokens = int(config.get('IAC_MODEL_MAX_TOKENS', '4096'))
    summary = {'protocol': 'magi.model-workflow-comparison.v1',
        'started_at': datetime.now(timezone.utc).isoformat(), 'synthetic_cases_only': True,
        'aws_resources_created': False, 'aws_pricing_calls_enabled': False,
        'settings': {'timeout_seconds': timeout, 'max_tokens': max_tokens,
                     'validation': 'catalog', 'same_model_for_chat_and_engine': True,
                     'thinking': args.thinking},
        'limitations': ['One run per variant; stochastic outputs are not a statistical ranking.',
            'Passing a scope/advice assertion does not prove deployment or quality of every claim.',
            'The website path bypasses the engine StateGraph; generic S3 generation exercises it.',
            'No terraform init/validate, scanners, live AWS deployment or price comparison is measured.'],
        'variants': []}
    # Do not export test prompts or telemetry into the user's normal chat traces.
    with patch.dict(os.environ, {'IAC_LANGFUSE': '0', 'LANGCHAIN_TRACING_V2': 'false', 'LANGSMITH_TRACING': 'false'}):
        for engine in dict.fromkeys(args.workflow):
            for model_id in dict.fromkeys(args.model):
                label = f'{model_id}-{engine}'
                if not label.replace('-', '').replace('.', '').isalnum():
                    parser.error('Model IDs must be safe path components.')
                directory = args.out/label
                directory.mkdir(mode=0o700)
                workflow = MeasuredWorkflow(model=DeepSeek(config['DEEPSEEK_API_KEY'], model_id,
                    timeout=timeout, max_tokens=max_tokens), validation='catalog', engine=engine)
                responses = []
                def measured_post(request, *, timeout, transport=post_json):
                    if args.thinking != 'api-default':
                        body = json.loads(request.data)
                        body['thinking'] = {'type': args.thinking}
                        request.data = json.dumps(body, ensure_ascii=False).encode()
                    value = transport(request, timeout=timeout)
                    usage = value.get('usage', {})
                    responses.append({'usage': {key: value for key, value in usage.items()
                        if isinstance(value, int) and not isinstance(value, bool)},
                        'finish_reason': (value.get('choices') or [{}])[0].get('finish_reason')})
                    return value
                def measured_app_post(request, *, timeout):
                    return measured_post(request, timeout=timeout, transport=app_post_json)
                print(json.dumps({'variant': label, 'status': 'STARTED'}), flush=True)
                started = perf_counter()
                with patch('iac_agent.llm.openai_compatible.post_json', side_effect=measured_post), \
                        patch('iac_studio.llm.openai_compatible.post_json', side_effect=measured_app_post):
                    report = evaluate(cases, workflow, evidence_directory=directory/'evidence',
                        conversation_model=AppDeepSeek(config['DEEPSEEK_API_KEY'], model_id,
                            timeout=timeout, max_tokens=max_tokens))
                report.update(workflow=engine, elapsed_seconds=round(perf_counter()-started, 3),
                    graph_invocations=workflow.graph_invocations, node_calls=dict(workflow.node_calls),
                    response_metrics=responses)
                (directory/'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
                item = {'variant': label, **metrics(report), 'graph_invocations': workflow.graph_invocations,
                    'node_calls': dict(workflow.node_calls), 'elapsed_seconds': report['elapsed_seconds'],
                    'token_usage': dict(sum((Counter(row['usage']) for row in responses), Counter())),
                    'finish_reasons': dict(Counter(row['finish_reason'] for row in responses))}
                summary['variants'].append(item)
                (args.out/'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2))
                print(json.dumps(item), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
