"""Select an optional engine adapter without importing the engine into the app."""

import os
from pathlib import Path

from ..contracts import RequestError


class DisabledEngine:
    mode = 'disabled'

    def close(self):
        pass

    def _unavailable(self, *args, **kwargs):
        raise RequestError(503, 'ENGINE_NOT_CONFIGURED', 'Connect a generation engine to use this capability.')

    delete_run = prepare_design = create_run = create_receipt = get_run = answer_run = artifact = _unavailable
    observability = knowledge_status = aws_identity = _unavailable
    create_deployment = get_deployment = approve_deployment = _unavailable

    def deployment_status(self):
        return {'enabled': False, 'approval_required': True}
    get_cost = calculate_cost = _unavailable
    create_project = get_project = project_history = revise_project = _unavailable
    import_project_zip = project_artifact = _unavailable


def configured_engine(database: Path):
    mode = os.getenv('IAC_ENGINE_MODE', 'disabled').strip().lower()
    if mode == 'disabled':
        return DisabledEngine()
    if mode == 'http':
        from .remote import HttpEngine
        return HttpEngine(os.getenv('IAC_ENGINE_URL', ''), token=os.getenv('IAC_ENGINE_TOKEN'),
                          timeout=int(os.getenv('IAC_ENGINE_TIMEOUT', '15')))
    if mode == 'embedded':
        from .embedded import EmbeddedEngine
        return EmbeddedEngine.configured(database)
    raise ValueError('IAC_ENGINE_MODE must be disabled, http, or embedded.')
