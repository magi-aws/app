#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
agent=${IAC_AGENT_DIR:-../multi-agent-system}
python_bin=${IAC_TEST_PYTHON:-$PWD/backend/.venv/bin/python}
"$python_bin" -m pip install -e 'backend[postgres,cognito,sagemaker,observability,mcp]' -e "$agent[sagemaker]"
"$python_bin" -m pip check
