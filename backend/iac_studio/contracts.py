"""Application errors and input rules, independent of any generation engine."""

import re


MAX_REQUEST_LENGTH = 8000
CREDENTIAL_PATTERN = re.compile(
    r"\b(?:postgres(?:ql)?|mysql)://|\bBearer\s+\S{8,}|"
    r"\b(?:password|access_token|api_token|api_key|client_secret)\s*[:=]\s*[^\s,]{6,}|"
    r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|"
    r"\b(?:aws_secret_access_key|deepseek_api_key|gemini_api_key|iac_llm_api_key)\s*[:=]\s*[^\s,]{8,}",
    re.IGNORECASE,
)


class RequestError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code = status, code


class AgentError(Exception):
    def __init__(self, code: str, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.code, self.retryable = code, retryable


def normalize_input(text, maximum=MAX_REQUEST_LENGTH):
    if type(text) is not str or not 1 <= len(text.strip()) <= maximum or '\0' in text:
        raise RequestError(400, 'INVALID_INPUT', f'Use between 1 and {maximum} characters.')
    if CREDENTIAL_PATTERN.search(text):
        raise RequestError(400, 'INPUT_BLOCKED', 'Remove credentials from the message before sending it.')
    return text.strip()


def conversation(run: dict) -> list[dict]:
    return run.get('messages', [{'role': 'user', 'text': run['text']}])


def snapshot(run: dict) -> dict:
    """Expose engine results through app URLs; never leak engine internals or tokens."""
    fields = ('run_id', 'run_version', 'status', 'stage', 'requirements', 'question_set',
              'assumptions', 'report', 'error', 'execution', 'activity')
    result = {key: run[key] for key in fields if key in run}
    if run.get('draft_source'):
        result['draft_source'] = run['draft_source']
    result['messages'] = conversation(run)
    if run['status'] == 'SUCCEEDED':
        base = f"/api/v1/runs/{run['run_id']}/artifacts/"
        names = set(run.get('artifacts', {})) | set(run.get('files', {})) | {'terraform.zip'}
        if 'template.yaml' in names:
            names.add('cloudformation.zip')
        result['artifacts'] = {name: base + name for name in sorted(names)}
    return result
