#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
command -v uv >/dev/null 2>&1 || {
    echo 'Can cai uv truoc: https://docs.astral.sh/uv/getting-started/installation/' >&2
    exit 1
}
if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
    echo 'Can cai Node.js (kem npm): 22.12+ (Supabase SDK).' >&2
    exit 1
fi
node -e 'const [major, minor] = process.versions.node.split(".").map(Number); process.exit((major === 22 && minor >= 12) || major > 22 ? 0 : 1)' || {
    echo 'Node.js can phien ban 22.12+ (Supabase SDK).' >&2
    exit 1
}

cd -- "$ROOT_DIR/backend"
if [[ ! -d .venv ]]; then
    uv venv --python 3.12 .venv
fi
case "${IAC_ENGINE_MODE:-disabled}" in
    disabled|http)
        uv pip install --python .venv/bin/python --editable '.[cognito,sagemaker]'
        ;;
    embedded)
        AGENT_DIR="${IAC_AGENT_DIR:-$ROOT_DIR/../multi-agent-system}"
        if [[ -d "$AGENT_DIR/iac_agent" && -f "$AGENT_DIR/pyproject.toml" ]]; then
            uv pip install --python .venv/bin/python --editable "$AGENT_DIR" --editable '.[cognito,sagemaker]'
        elif [[ -n "${IAC_AGENT_DIR:-}" ]]; then
            echo "Invalid IAC_AGENT_DIR: $IAC_AGENT_DIR" >&2
            exit 1
        else
            uv pip install --python .venv/bin/python -r requirements-embedded.txt --editable '.[cognito,sagemaker]'
        fi
        ;;
    *) echo 'IAC_ENGINE_MODE must be disabled, http, or embedded.' >&2; exit 1 ;;
esac

echo 'Active virtual enviroment source backend/.venv/bin/activate'

cd -- "$ROOT_DIR/frontend"
npm ci

echo 'Setup done!'
