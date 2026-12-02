#!/usr/bin/env python3
"""Run an isolated source preview against existing local Langfuse and MCP.

No Docker control is needed. Preview chats/runs use their own persistent databases.
"""

import argparse
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live-app', action='store_true', help='Use the saved private app model configuration; engine settings are separate.')
    parser.add_argument('--live-engine', action='store_true', help='Use the engine model configuration from its own .env file.')
    args = parser.parse_args()
    app = Path(__file__).resolve().parents[1]
    root = app.parent
    python = str(app/'backend/.venv/bin/python')
    private = json.loads((app/'backend/.env.observability.json').read_text())
    data = app/'.iac-agent/tracing-preview'
    data.mkdir(parents=True, exist_ok=True, mode=0o700)
    data.chmod(0o700)
    token = secrets.token_hex(24)
    env = {**os.environ,
        'PYTHONPATH': str(app/'backend')+os.pathsep+str(root/'multi-agent-system'),
        'IAC_LANGFUSE': '1', 'LANGFUSE_BASE_URL': 'http://127.0.0.1:3000',
        'LANGFUSE_PUBLIC_KEY': private['LANGFUSE_PUBLIC_KEY'], 'LANGFUSE_SECRET_KEY': private['LANGFUSE_SECRET_KEY'],
        'LANGFUSE_TRACING_ENVIRONMENT': 'local', 'IAC_LLM_PROVIDER': 'fixture',
        'IAC_ENGINE_MODE': 'http', 'IAC_ENGINE_URL': 'http://127.0.0.1:8091', 'IAC_ENGINE_TOKEN': token,
        'IAC_AUTH_PROVIDER': 'disabled', 'IAC_API_TOKEN': '', 'IAC_ADMIN_API_TOKEN': '',
        'IAC_BEDROCK_GUARDRAIL_ID': '', 'IAC_BEDROCK_GUARDRAIL_VERSION': '',
        'IAC_CONVERSATION_DATABASE_URL': '', 'IAC_ALLOWED_HOSTS': '127.0.0.1,localhost', 'IAC_ALLOWED_ORIGIN': '',
        'IAC_COST_PROVIDER': 'aws-public', 'IAC_VALIDATION': 'catalog', 'IAC_WORKFLOW': 'python', 'IAC_MAINTENANCE_MODE': '0',
        'IAC_MCP_TERRAFORM_URL': 'http://127.0.0.1:8765/mcp',
        'IAC_MCP_AWS_KNOWLEDGE_URL': 'https://knowledge-mcp.global.api.aws',
        'IAC_MCP_AWS_API_URL': 'http://127.0.0.1:8766/mcp',
        'IAC_LANGFUSE_DASHBOARD_URL': 'http://localhost:3000/project/magi-local',
        'IAC_LANGFUSE_HEALTH_URL': 'http://127.0.0.1:3000/api/public/health',
        'IAC_VERSION_DIRECTORY': str(data/'code-versions')}
    app_env = dict(env)
    allowed = {'IAC_LLM_PROVIDER', 'IAC_MODEL_ID', 'IAC_MODEL_TIMEOUT', 'IAC_MODEL_MAX_TOKENS',
               'DEEPSEEK_API_KEY', 'GEMINI_API_KEY', 'IAC_LLM_BASE_URL', 'IAC_LLM_API_KEY',
               'IAC_LLM_JSON_MODE', 'AWS_REGION', 'AWS_DEFAULT_REGION'}
    engine_env = dict(env)
    if args.live_engine:
        # dotenv belongs to the backend virtualenv, not necessarily the launcher Python.
        settings = json.loads(subprocess.check_output([python, '-c',
            'import json,sys; from dotenv import dotenv_values; '
            'print(json.dumps(dotenv_values(sys.argv[1], interpolate=False)))',
            str(root/'multi-agent-system/.env')], text=True))
        engine_env.update({key: value for key, value in settings.items() if key in allowed and value is not None})
        if engine_env['IAC_LLM_PROVIDER'] == 'fixture':
            parser.error('Live engine requires a model in its own private .env configuration.')
    if args.live_app:
        settings = json.loads((app/'backend/.env.docker.json').read_text())
        # Match the app-only model allowlist; never load auth/storage/engine overrides.
        if not isinstance(settings, dict) or set(settings)-allowed or any(not isinstance(v, str) for v in settings.values()):
            parser.error('Invalid private app model configuration.')
        app_env.update(settings)
    engine_code = f"""from pathlib import Path
import os,uvicorn
from iac_agent.workflow import configured_workflow
from iac_agent.service import RunService,RunStore
from iac_agent.telemetry import configured_telemetry
from iac_agent.api import create_app
service=RunService(RunStore(Path({str(data/'engine.sqlite')!r})),configured_workflow(),telemetry=configured_telemetry())
uvicorn.run(create_app(service,token=os.environ['IAC_API_TOKEN']),host='127.0.0.1',port=8091,access_log=False)
"""
    app_code = f"""from pathlib import Path
import uvicorn
from iac_studio.web import create_web_app
uvicorn.run(create_web_app(Path({str(data/'app.sqlite')!r}),Path({str(app/'frontend/dist')!r})),host='127.0.0.1',port=8090,access_log=False)
"""
    children, logs = [], []

    def stop(*_):
        for child in children:
            if child.poll() is None: child.terminate()
        for child in children:
            try: child.wait(timeout=10)
            except subprocess.TimeoutExpired: child.kill(); child.wait()
        for log in logs: log.close()
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        for name, code, settings in [('engine', engine_code, {**engine_env, 'IAC_API_TOKEN': token}), ('app', app_code, app_env)]:
            log = open(data/(name+'.log'), 'a')
            logs.append(log)
            children.append(subprocess.Popen([python, '-u', '-c', code], env=settings, cwd=app, stdout=log, stderr=subprocess.STDOUT))
        print('Source preview: http://127.0.0.1:8090 ; engine: http://127.0.0.1:8091', flush=True)
        print(f"Model providers: app={app_env['IAC_LLM_PROVIDER']} ; engine={engine_env['IAC_LLM_PROVIDER']}", flush=True)
        while all(child.poll() is None for child in children): time.sleep(.5)
    finally:
        stop()


if __name__ == '__main__':
    main()
