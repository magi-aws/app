#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
: "${IAC_TEST_POSTGRES_URL:?Use a disposable PostgreSQL database}"
export IAC_TEST_PYTHON="${IAC_TEST_PYTHON:-$PWD/backend/.venv/bin/python}"
export PYTHON_DOTENV_DISABLED=1 IAC_DEPLOYMENT_ENABLED=0 IAC_TRACE_PROVIDER=disabled
export IAC_LLM_PROVIDER=fixture IAC_INTAKE_LLM_PROVIDER=fixture IAC_COST_PROVIDER=disabled
export IAC_TEST_ENGINE_MODE=http IAC_TEST_AWS_DOCS=0 IAC_TEST_VALIDATION=catalog
"$IAC_TEST_PYTHON" -c 'import psycopg, jwt, langfuse, iac_agent, boto3'
"$IAC_TEST_PYTHON" -m unittest discover -s backend/tests
cd frontend
npm run build
"$IAC_TEST_PYTHON" ../scripts/postgres_flow.py
# Run one browser suite at a time on the CI runner.
node --test --test-concurrency=1 tests/*.test.mjs
