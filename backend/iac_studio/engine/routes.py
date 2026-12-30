"""Stable app endpoints delegate explicit capabilities; the browser never calls an engine URL."""

from typing import Annotated, Literal
import re

from fastapi import FastAPI, Path, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..contracts import RequestError, normalize_input, snapshot
from ..http import ArtifactName, RunID, read_submission
from .ports import Engine


MAX_PROJECT_BODY = 4 * 1024 * 1024 * 2 + 65_536
RevisionNumber = Annotated[int, Path(ge=1)]


class ImportBody(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    name: str = Field(min_length=1, max_length=160)
    files: dict[str, str]


class EditBody(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    file: str
    before: str = Field(min_length=1)
    after: str


class RevisionBody(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    expected_revision: int = Field(ge=1)
    edits: list[EditBody] = Field(min_length=1, max_length=100)


class DeploymentPlanBody(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    expected_run_version: int = Field(ge=1)
    expected_account_id: str = Field(min_length=12, max_length=12, pattern=r'^\d{12}$')
    variables: dict[str, str] = Field(default_factory=dict, max_length=20)


class DeploymentApprovalBody(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    expected_version: int = Field(ge=1)
    plan_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    confirmation: Literal['APPLY']


def body_schema(schema):
    if isinstance(schema, type) and issubclass(schema, BaseModel):
        schema = schema.model_json_schema()
        definitions = schema.pop('$defs', {})
        def expand(value):
            if isinstance(value, dict):
                if '$ref' in value:
                    return expand(definitions[value['$ref'].split('/')[-1]])
                return {key: expand(item) for key, item in value.items()}
            return [expand(item) for item in value] if isinstance(value, list) else value
        schema = expand(schema)
    return {'requestBody': {'required': True, 'content': {'application/json': {'schema': schema}}}}


async def project_body(request, model):
    value, key = await read_submission(request, maximum=MAX_PROJECT_BODY)
    try:
        return model.model_validate(value), key
    except ValidationError:
        raise RequestError(400, 'INVALID_PROJECT_INPUT', 'Request does not match the project schema.') from None


async def deployment_body(request, model):
    value, _key = await read_submission(request)
    try:
        return model.model_validate(value)
    except ValidationError:
        raise RequestError(400, 'INVALID_DEPLOYMENT_INPUT', 'Request does not match the deployment schema.') from None


def authorize_deployment_run(request: Request, deployment: dict):
    run_id = deployment.get('run_id') if isinstance(deployment, dict) else None
    if not isinstance(run_id, str) or not re.fullmatch(r'[0-9a-f]{32}', run_id):
        raise RequestError(502, 'ENGINE_RESPONSE_INVALID', 'The engine returned an invalid deployment reference.')
    actor_id = getattr(request.state, 'user_id', None)
    if actor_id:
        request.app.state.assistant.repository.authorize_engine('runs', run_id)


def download(value, name):
    payload, media_type = value
    return Response(payload, media_type=media_type, headers={'Content-Disposition': f'attachment; filename="{name}"'})


def add_engine_routes(app: FastAPI, engine: Engine):
    @app.get('/api/v1/integrations/engine', tags=['Integrations'])
    def engine_configuration():
        return {'mode': engine.mode, 'configured': engine.mode != 'disabled'}

    @app.get('/api/v1/integrations/deployments', tags=['Integrations'])
    def deployment_configuration():
        return engine.deployment_status()

    @app.post('/api/v1/runs', status_code=202, tags=['Generation'], openapi_extra=body_schema({
        'type': 'object', 'required': ['text'], 'additionalProperties': False,
        'properties': {'text': {'type': 'string', 'minLength': 1, 'maxLength': 8000}},
    }))
    async def create_run(request: Request):
        body, key = await read_submission(request)
        if set(body) != {'text'}:
            raise RequestError(400, 'INVALID_INPUT', 'Provide the request text.')
        body['text'] = normalize_input(body['text'])
        return await run_in_threadpool(engine.create_run, body, key)

    @app.get('/api/v1/runs/{run_id}', tags=['Generation'])
    def get_run(run_id: RunID):
        return snapshot(engine.get_run(run_id))

    @app.get("/api/v1/runs/{run_id}/edits", tags=["Generation"])
    def edit_schema(run_id: RunID):
        return engine.edit_run(run_id, {"action": "schema"})

    @app.post("/api/v1/runs/{run_id}/edits", tags=["Generation"])
    async def edit_run(run_id: RunID, request: Request):
        body, _ = await read_submission(request, maximum=4096)
        from ..resources import edit_preview
        body.pop("evidence", None)
        identifier = body.pop("conversation", None)
        expected = body.pop("conversationVersion", None)
        if identifier is not None:
            if not isinstance(identifier, str) or not re.fullmatch("[a-f0-9]{32}", identifier):
                raise RequestError(400, "INVALID_EDIT", "Invalid conversation.")
            assistant = request.app.state.assistant
            state = await run_in_threadpool(assistant.repository.get, identifier)
            if (state["active_run_id"] != run_id or state.get("pending")
                    or body.get("action") == "apply" and state["version"] != expected):
                raise RequestError(409, "STALE_CONVERSATION", "Reload the conversation.")
            # The saved summary follows the language of the conversation, not of the screen.
            if body.get("action") == "apply" and state.get("brief", {}).get("language") in ("vi", "en"):
                body["language"] = state["brief"]["language"]
            # Use actual user turns, never the model-generated handoff as a quote.
            body["evidence"] = "\n".join(turn["text"] for turn in state["messages"]
                                         if turn["role"] == "user" and "text" in turn)
        result = await run_in_threadpool(edit_preview, engine, run_id, body)
        if identifier and body.get("action") == "preview":
            result["conversationVersion"] = state["version"]
        if identifier and result.get("status") == "SUCCEEDED":
            await run_in_threadpool(assistant.get, identifier)
        return result

    @app.post('/api/v1/runs/{run_id}/answers', status_code=202, tags=['Generation'])
    async def answer_run(run_id: RunID, request: Request):
        body, key = await read_submission(request)
        if isinstance(body.get('answers'), list):
            for answer in body['answers']:
                if isinstance(answer, dict) and 'value' in answer:
                    normalize_input(answer['value'], 1000)
        return await run_in_threadpool(engine.answer_run, run_id, body, key)

    @app.post('/api/v1/runs/{run_id}/deployments', status_code=202, tags=['Deployments'],
              openapi_extra=body_schema(DeploymentPlanBody))
    async def create_deployment(run_id: RunID, request: Request):
        body = await deployment_body(request, DeploymentPlanBody)
        return await run_in_threadpool(engine.create_deployment, run_id, body.model_dump())

    @app.get('/api/v1/deployments/{deployment_id}', tags=['Deployments'])
    def get_deployment(deployment_id: RunID, request: Request):
        deployment = engine.get_deployment(deployment_id)
        authorize_deployment_run(request, deployment)
        return deployment

    @app.post('/api/v1/deployments/{deployment_id}/apply', status_code=202, tags=['Deployments'],
              openapi_extra=body_schema(DeploymentApprovalBody))
    async def approve_deployment(deployment_id: RunID, request: Request):
        body = await deployment_body(request, DeploymentApprovalBody)
        deployment = await run_in_threadpool(engine.get_deployment, deployment_id)
        authorize_deployment_run(request, deployment)
        return await run_in_threadpool(engine.approve_deployment, deployment_id, body.model_dump())

    @app.get('/api/v1/runs/{run_id}/artifacts/{filename}', tags=['Generation'])
    def get_artifact(run_id: RunID, filename: ArtifactName):
        return download(engine.artifact(run_id, filename), filename)

    @app.get('/api/v1/runs/{run_id}/cost', tags=['Monthly cost'])
    def get_cost(run_id: RunID):
        return engine.get_cost(run_id)

    @app.post('/api/v1/runs/{run_id}/cost', tags=['Monthly cost'], openapi_extra=body_schema({
        'type': 'object', 'required': ['usage'], 'additionalProperties': False,
        'properties': {'usage': {'type': 'object'}},
    }))
    async def calculate_cost(run_id: RunID, request: Request):
        body, key = await read_submission(request)
        return await run_in_threadpool(engine.calculate_cost, run_id, body, key)

    @app.post('/api/v1/projects', status_code=201, tags=['Projects'], openapi_extra=body_schema(ImportBody))
    async def import_sources(request: Request):
        body, key = await project_body(request, ImportBody)
        return await run_in_threadpool(engine.create_project, body.name, body.files, key)

    @app.post('/api/v1/projects/import-zip', status_code=201, tags=['Projects'])
    async def import_zip(request: Request, name: Annotated[str, Query(min_length=1, max_length=160)]):
        if request.headers.get('Content-Type', '').split(';', 1)[0] != 'application/zip':
            raise RequestError(415, 'INVALID_CONTENT_TYPE', 'Send application/zip.')
        key = request.headers.get('Idempotency-Key')
        if key is not None and not 1 <= len(key.strip()) <= 128:
            raise RequestError(400, 'INVALID_IDEMPOTENCY_KEY', 'Use a nonempty key up to 128 characters.')
        payload = bytearray()
        async for chunk in request.stream():
            payload.extend(chunk)
            if len(payload) > 5 * 1024 * 1024:
                raise RequestError(413, 'SOURCE_LIMIT', 'ZIP exceeds the upload limit.')
        return await run_in_threadpool(engine.import_project_zip, name, bytes(payload), key)

    @app.get('/api/v1/projects/{project_id}', tags=['Projects'])
    def get_project(project_id: RunID):
        return engine.get_project(project_id)

    @app.get('/api/v1/projects/{project_id}/revisions', tags=['Projects'])
    def history(project_id: RunID):
        return engine.project_history(project_id)

    @app.get('/api/v1/projects/{project_id}/revisions/{revision}', tags=['Projects'])
    def revision(project_id: RunID, revision: RevisionNumber):
        return engine.get_project(project_id, revision)

    @app.post('/api/v1/projects/{project_id}/revisions', status_code=201, tags=['Projects'],
              openapi_extra=body_schema(RevisionBody))
    async def revise(project_id: RunID, request: Request):
        body, key = await project_body(request, RevisionBody)
        return await run_in_threadpool(engine.revise_project, project_id, body.model_dump(), key)

    @app.get('/api/v1/projects/{project_id}/revisions/{revision}/artifacts/{artifact}', tags=['Projects'])
    def project_artifact(project_id: RunID, revision: RevisionNumber, artifact: ArtifactName):
        return download(engine.project_artifact(project_id, revision, artifact), artifact)
