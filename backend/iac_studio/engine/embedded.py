"""Optional in-process adapter. Only this module knows the engine's Python services."""

from functools import wraps
from contextlib import contextmanager
import os

from ..contracts import RequestError


@contextmanager
def engine_trace(operation):
    """Bridge the app and engine adapters' independent trace contexts."""
    from ..tracing import headers
    from iac_agent.tracing import incoming, span
    parent, session = incoming(headers())
    with span('engine.embedded.request', 'tool', parent=parent, session_id=session,
              metadata={'operation': operation}):
        yield


def translate(operation):
    @wraps(operation)
    def invoke(*args, **kwargs):
        from iac_agent.projects.domain import ProjectError
        from iac_agent.service import RequestError as EngineError
        try:
            return operation(*args, **kwargs)
        except (EngineError, ProjectError) as error:
            raise RequestError(error.status, error.code, str(error)) from None
    return invoke


class EmbeddedEngine:
    mode = 'embedded'

    def __init__(self, runs, projects, costs, deployments=None):
        self.runs, self.projects, self.costs, self.deployments = runs, projects, costs, deployments

    @classmethod
    def configured(cls, database):
        try:
            from iac_agent.costs.service import CostRepository, MonthlyCostService
            from iac_agent.deployment import DeploymentService
            from iac_agent.projects.repository import ProjectRepository
            from iac_agent.projects.service import ProjectService
            from iac_agent.service import RunService, RunStore
            from iac_agent.storage import configured_database
            from iac_agent.telemetry import configured_telemetry
            from iac_agent.workflow import configured_workflow
        except ImportError:
            raise ValueError('Embedded mode needs iac-agent. Install the embedded extra or use http mode.') from None
        database = configured_database(database)
        runs = RunService(RunStore(database), configured_workflow(), telemetry=configured_telemetry())
        deployments = DeploymentService.configured(runs.store, api_token=os.getenv('IAC_API_TOKEN'))
        return cls(runs, ProjectService(ProjectRepository(database)),
                   MonthlyCostService(runs.store, CostRepository(database)), deployments)

    @translate
    def observability(self):
        from iac_agent.telemetry import operational_status
        return operational_status(self.runs)

    def knowledge_status(self):
        from iac_agent.knowledge import configured_knowledge
        return (getattr(self.runs.workflow, 'knowledge', None) or configured_knowledge()).status()

    def aws_page(self, key):
        from iac_agent.knowledge import configured_knowledge
        return (getattr(self.runs.workflow, 'knowledge', None) or configured_knowledge()).source(key)

    def aws_identity(self):
        from iac_agent.knowledge import configured_knowledge
        from iac_agent.knowledge.client import KnowledgeError
        try:
            return (getattr(self.runs.workflow, 'knowledge', None) or configured_knowledge()).aws_identity()
        except KnowledgeError as error:
            raise RequestError(503,error.code,'AWS account verification is unavailable.') from None

    @translate
    def delete_run(self, identifier):
        self.runs.store.delete(identifier)

    @translate
    def prepare_design(self, body):
        with engine_trace('prepare_design'):
            return self.runs.prepare(body)

    @translate
    def create_run(self, body, key=None):
        with engine_trace('create_run'):
            return self.runs.create(body, key)

    @translate
    def create_receipt(self, key):
        return self.runs.store.create_receipt(key)

    @translate
    def get_run(self, identifier):
        return self.runs.store.get(identifier)

    @translate
    def edit_run(self, identifier, body):
        from iac_agent.edits import edit
        return edit(self.runs, identifier, body)

    @translate
    def answer_run(self, identifier, body, key=None):
        with engine_trace('answer_run'):
            return self.runs.answer(identifier, body, key)

    @translate
    def artifact(self, identifier, name):
        from iac_agent.api import _download
        response = _download(self.runs.store.get(identifier), name)
        return response.body, response.media_type

    def deployment_status(self):
        return {'enabled': self.deployments is not None, 'approval_required': True}

    @translate
    def create_deployment(self, identifier, body):
        if self.deployments is None:
            raise RequestError(503, 'DEPLOYMENT_DISABLED', 'AWS deployment is disabled in this engine.')
        return self.deployments.create_plan(identifier, body)

    @translate
    def get_deployment(self, identifier):
        if self.deployments is None:
            raise RequestError(503, 'DEPLOYMENT_DISABLED', 'AWS deployment is disabled in this engine.')
        return self.deployments.get(identifier)

    @translate
    def approve_deployment(self, identifier, body):
        if self.deployments is None:
            raise RequestError(503, 'DEPLOYMENT_DISABLED', 'AWS deployment is disabled in this engine.')
        return self.deployments.approve(identifier, body)

    @translate
    def get_cost(self, identifier):
        return self.costs.get(identifier)

    @translate
    def calculate_cost(self, identifier, body, key=None):
        return self.costs.calculate(identifier, body, key)

    @translate
    def create_project(self, name, files, key=None):
        return self.projects.create(name, files, key=key)

    @translate
    def get_project(self, identifier, revision=None):
        return self.projects.get(identifier, revision)

    @translate
    def project_history(self, identifier):
        return {'revisions': self.projects.history(identifier)}

    @translate
    def revise_project(self, identifier, body, key=None):
        from iac_agent.projects.domain import Replacement
        return self.projects.revise(identifier, body['expected_revision'],
                                    [Replacement(**edit) for edit in body['edits']], key=key)

    @translate
    def import_project_zip(self, name, payload, key=None):
        return self.projects.create_zip(name, payload, key=key)

    @translate
    def project_artifact(self, identifier, revision, name):
        return self.projects.export(identifier, revision, name)

    def close(self):
        if self.deployments:
            self.deployments.close()
        self.runs.close()
