#!/usr/bin/env python3
"""Verify live assistant intake with isolated storage and an offline control engine."""
import argparse
import importlib.util
import json
import hashlib
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / 'app'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--cases', type=Path, default=APP / 'eval/intake.json')
    parser.add_argument('--max-model-calls', type=int, default=24)
    parser.add_argument('--case', action='append', default=[])
    args = parser.parse_args()
    if not args.live or not 1 <= args.max_model_calls <= 100:
        parser.error('--live and a model-call limit of 1–100 are required.')
    output = args.out.resolve()
    output.mkdir(parents=True, mode=0o700, exist_ok=False)
    spec = importlib.util.spec_from_file_location('intake_quota', APP / 'scripts/system50-run.py')
    quota_tools = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(quota_tools)
    values = quota_tools.model_settings(APP / 'backend/.env.docker.json')
    if values.get('IAC_LLM_PROVIDER') == 'fixture':
        raise ValueError('Saved app configuration must select a live provider.')
    os.environ.update(values)
    from dotenv import dotenv_values
    os.environ.update({key: str(value) for key, value in dotenv_values(ROOT / 'infra/.env').items()
                       if key.startswith('LANGSMITH_') and value is not None})
    os.environ.update(IAC_TRACE_PROVIDER='langsmith', IAC_TRACING='1', LANGSMITH_TRACING='false',
                      IAC_COST_PROVIDER='disabled', AWS_EC2_METADATA_DISABLED='true')
    from iac_studio.assistant.evaluation import evaluate, load_cases
    from iac_studio.llm.configuration import configured_providers
    from iac_studio.contracts import AgentError
    from iac_studio.tracing import flush
    from iac_agent.workflow import Workflow
    from iac_agent.tracing import flush as flush_engine
    quota = output / 'model-quota.sqlite'
    quota_tools.init_quota(quota)
    model, _ = configured_providers()
    wrapped = quota_tools.QuotaModel(model, quota, 'app', args.max_model_calls, AgentError)
    try:
        cases = load_cases(args.cases)
        if args.case:
            if set(args.case) - {case['id'] for case in cases}:
                raise ValueError('Unknown selected intake case.')
            cases = [case for case in cases if case['id'] in args.case]
        report = evaluate(cases, Workflow(), conversation_model=wrapped,
                          evidence_directory=output / 'cases')
        report.update(suite='intake-graph', runtime='langgraph', engine_provider='fixture',
                      dataset_sha256=hashlib.sha256(args.cases.read_bytes()).hexdigest(),
                      model_configuration=quota_tools.model_manifest(values),
                      limitations=['Only assistant interpretation uses the live model; generation uses an offline control engine.',
                          'Temporary databases do not change user conversations; no AWS deployment or pricing calls.',
                          'Graph branches are exercised; native LangGraph checkpoint/interrupt recovery is not implemented.'])
        quota_tools.atomic_json(output / 'report.json', report)
    finally:
        flush_engine()
        flush()
    print(json.dumps({'passed': report['passed'], 'total': report['total'], 'model_calls': len(report['model_calls'])}))
    return int(report['passed'] != report['total'])


if __name__ == '__main__':
    raise SystemExit(main())
