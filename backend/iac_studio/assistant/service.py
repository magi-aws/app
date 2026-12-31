"""Application orchestration owns conversation; generation stays in the Terraform subsystem."""

from datetime import datetime, timezone
import re
import json
from time import perf_counter

from ..contracts import (
    MAX_REQUEST_LENGTH,
    RequestError,
    AgentError,
    normalize_input,
    snapshot,
    conversation,
)

from ..chat import _normalize, _resolve
from . import app_plan, design, forms, kinds, topics, plan_model, request_plan, thinking
from .routing import IntentRouter, component_proposal
from .choices import default_command
from .text import normal
from .steps import previous_reply, summary as decision_summary
from .brief import NEW_SCOPE, from_messages, capabilities, planning_reply, regions_in, REGIONS
from ..tracing import span, current_update, trace_id
from ..budget import Budget, Limits
from .requirements import build as build_requirements, with_evidence


def _error_message(error, language):
    # Upstream diagnostics can be in either language. Keep chat copy local.
    messages = {
        "ENGINE_NOT_CONFIGURED": ("Connect a generation engine to create or inspect Terraform.",
                                  "Phần viết code chưa được kết nối nên mình chưa tạo hay đọc Terraform được."),
        "ENGINE_UNAVAILABLE": ("The generation engine is unavailable. Your conversation is saved.",
                               "Phần viết code đang tạm nghỉ. Đoạn chat của bạn đã được lưu, lát nữa bạn thử lại nhé."),
        "ENGINE_RESPONSE_INVALID": ("The generation engine returned an incomplete response.",
                                    "Phần viết code trả lời chưa trọn vẹn. Bạn thử lại giúp mình nhé."),
        "MODEL_UNAVAILABLE": ("The model provider is unavailable. Please try again.",
                              "Mô hình AI đang bận. Bạn thử lại sau ít phút nhé."),
        "RUN_IN_PROGRESS": ("Wait for the current generation to finish.", "Mình đang viết code dở, bạn chờ xíu nhé."),
        "NO_PENDING_QUESTION": ("There is no pending question.", "Hiện mình không hỏi gì cả, bạn cứ nhắn tiếp nhé."),
        "COST_UNAVAILABLE": ("Price lookup is temporarily unavailable.", "Mình chưa tra được giá lúc này. Bạn thử lại sau nhé."),
        "ANSWER_LIMIT": ("Answer limit reached. Start a new chat with the full request.",
                         "Đoạn chat này đã dài quá mức cho phép. Bạn mở đoạn mới và ghi đủ yêu cầu giúp mình nhé."),
    }
    en, vi = messages.get(error.code, ("I could not complete this request.", "Có trục trặc nên mình chưa làm xong được. Bạn thử lại giúp mình nhé."))
    return vi if language == "vi" else en


def _review_change(fields, text, vi):
    """Propose a diff against accepted values, never an earlier draft."""
    locations = regions_in(text)
    if len(locations) == 1 and locations[0] in fields.get('region', {}).get('options', []):
        scope = next(f['node'] for f in fields.values() if f['node'] != '*' and not f.get('component'))
        proposal = {'region': locations[0]}
    elif 'versioning' in fields and 'versioning' in text.lower():
        scope = fields['versioning']['node']
        proposal = component_proposal(None, text, {'attachments': [{'id': scope}]}, fields)
    else:
        for scope in ('aws_instance.app', 'aws_security_group.app'):
            proposal = component_proposal(None, text, {'attachments': [{'id': scope}]}, fields)
            if proposal:
                break
    if not proposal:
        return None, None, ('Mình chưa đổi được chỗ này. Bạn thử sửa trực tiếp ở khung bên phải nhé.' if vi else
                            'This component cannot preview that change.')

    def display(value):
        if type(value) is bool:
            return ('bật' if value else 'tắt') if vi else ('on' if value else 'off')
        return REGIONS.get(value, value)

    field, target = next(iter(proposal.items()))
    old = fields[field]['value']
    label = {'versioning': ('Giữ bản cũ của file:', 'Versioning'), 'region': ('Region', 'Region'),
             'instance_type': ('Cỡ máy', 'Server size'), 'disk_size': ('Ổ đĩa (GiB)', 'Disk (GiB)'),
             'http_source': ('Ai vào được web', 'Who can open the site')}[field][int(not vi)]
    if old == target:
        return None, None, f'{label} — {display(old)}.' + (' Đang đúng như vậy rồi, không cần đổi.' if vi else ' No change.')
    diff = f'{label} {display(old)} → {display(target)}.'
    return scope, proposal, diff + (' Bạn xem lại trên sơ đồ rồi bấm Lưu nhé.' if vi else
                                   ' Review on the diagram before applying.')


class AssistantService:
    def __init__(self, repository, tools, router: IntentRouter, *, memory=None, understanding=None, planner=None):
        self.planner = planner
        self.repository, self.tools, self.router = repository, tools, router
        self.on_completed = None
        self.memory = memory
        self.intake_graph = None
        self.understanding = understanding
        self.budget_limits = Limits.configured('TURN', Limits(4, 12, 150))

    def _synchronized(self, identifier):
        for _ in range(3):
            state = self.repository.get(identifier)
            receipt = state.get('action_receipt')
            pending = state.get('pending')
            expired = pending and pending['expires_at'] <= datetime.now(timezone.utc).isoformat()
            if receipt and ((receipt['status'] == 'prepared' and expired)
                            or (receipt['status'] == 'unverified' and not pending)):
                try:
                    accepted = self.tools.engine.create_receipt(receipt['key'])
                    state = self.repository.recover_generation(identifier, receipt, accepted)
                except RequestError as error:
                    if error.code not in {'COMMAND_NOT_FOUND', 'ROUTE_NOT_FOUND', 'ENGINE_UNAVAILABLE',
                                          'ENGINE_NOT_CONFIGURED', 'ENGINE_RESPONSE_INVALID'}:
                        raise
            try:
                run = self.tools.active_run(state)
            except RequestError as error:
                if error.code not in {
                    "ENGINE_UNAVAILABLE",
                    "ENGINE_NOT_CONFIGURED",
                    "ENGINE_RESPONSE_INVALID",
                }:
                    raise
                cached = state.get("last_run")
                if cached and cached["run_id"] != state["active_run_id"]:
                    cached = None
                return {
                    **state,
                    "engine_error": {"code": error.code, "message": _error_message(error, state.get("brief", {}).get("language"))},
                }, cached
            if run and not state.get("pending"):
                messages = conversation(run)
                state = self.repository.sync(
                    identifier, run["run_id"], len(messages), messages, run
                )
            if (run["run_id"] if run else None) == state["active_run_id"]:
                # The run status and its appended turns must come from the same read.
                # Re-reading here can report SUCCEEDED before its result is in chat.
                if run and run["status"] == "SUCCEEDED" and self.on_completed:
                    try:
                        self.on_completed(identifier, run)
                    except RequestError as error:
                        # Code history may be unavailable without hiding completed output.
                        state = {**state, "code_version_error": {"code": error.code}}
                return state, run
        raise RequestError(
            409,
            "STALE_CONVERSATION",
            "The active task changed; reload the conversation.",
        )

    def _snapshot(self, state, run):
        if (
            state.get("pending")
            and state["pending"]["expires_at"] <= datetime.now(timezone.utc).isoformat()
        ):
            raise RequestError(
                409,
                "TURN_INTERRUPTED",
                "The previous message was interrupted; start a new conversation. No action was retried.",
            )
        brief = from_messages(state["messages"], state.get("brief"))
        return {
            "suggestions": topics.suggest(state, run, brief['language'] == 'vi') if not state.get('pending') else [],
            "conversation_id": state["conversation_id"],
            "version": state["version"],
            "messages": state["messages"],
            "busy": bool(state.get("pending")),
            "card": (design.card(state['draft'], state['version'], brief['language'] == 'vi')
                     if design.ready(state.get('draft'), brief) and not state.get('pending') else None),
            "run": snapshot(run) if run else None,
            "run_ids": state["runs"],
            "project": state.get("project"),
            "routes": state["routes"][-20:],
            "brief": brief,
            "understanding": state.get("understanding"),
            "intake": state.get('brief', {}).get('intake'),
            "requirement_ledger": with_evidence(state.get('requirement_ledger') or build_requirements(
                brief, state['messages']), run),
            "execution_budget": state.get('execution_budget'),
            "action_receipt": ({key: value for key, value in state['action_receipt'].items()
                                if key in {'action', 'status', 'run_id', 'recovered'}}
                               if state.get('action_receipt') else None),
            "output_scope_mismatch": bool(run and brief.get("mode") == "design_only"),
            "engine_error": state.get("engine_error"),
            "code_version_error": state.get("code_version_error"),
        }

    def get(self, identifier):
        state, run = self._synchronized(identifier)
        return self._snapshot(state, run)

    def create(self, body, key=None, *, ui_language=None):
        if (
            not isinstance(body, dict)
            or set(body) - {"text", "run_id", "context", "answers"}
            or "text" not in body
        ):
            raise RequestError(
                400, "INVALID_CHAT", "Provide text and optional existing run/context."
            )
        text = normalize_input(body["text"], MAX_REQUEST_LENGTH)
        context = body.get("context", [])
        normalized = _normalize(
            {"text": text, "context": context, "expected_run_version": 1}
        )
        if "answers" in body:
            forms.validate(body["answers"], {})
        seed = None
        run_id = body.get("run_id")
        if run_id:
            self.repository.authorize_engine("runs", run_id)
            if not isinstance(run_id, str) or not re.fullmatch("[0-9a-f]{32}", run_id):
                raise RequestError(400, "INVALID_CHAT", "Invalid existing run ID.")
            run = self.tools.engine.get_run(run_id)
            _resolve(run, context)
            seed = {
                "messages": conversation(run),
                "runs": [run_id],
                "active_run_id": run_id,
                "run_cursor": len(conversation(run)),
            }
        elif context:
            raise RequestError(
                400,
                "CONTEXT_NOT_FOUND",
                "New conversations have no generated artifacts to attach.",
            )
        state, created = self.repository.create(body, key, seed)
        if not created:
            return self.get(state["conversation_id"])
        return self.message(
            state["conversation_id"],
            {
                "text": text,
                "context": normalized["context"],
                **({"answers": body["answers"]} if "answers" in body else {}),
                "expected_version": state["version"],
            },
            "initial", ui_language=ui_language,
        )

    def message(self, identifier, body, key=None, *, ui_language=None):
        budget = Budget(self.budget_limits)
        # Record decisions and usage without exporting the request or chat transcript.
        with budget.activate(), span('assistant.turn', 'agent', session_id=identifier, root=True):
            return self._message(identifier, body, key, budget, ui_language)

    def _message(self, identifier, body, key, budget, ui_language):
        if not isinstance(body, dict) or set(body) - {"answers"} != {
            "text",
            "context",
            "expected_version",
        }:
            raise RequestError(
                400, "INVALID_CHAT", "Provide text, context and expected_version."
            )
        normalized = _normalize(
            {
                "text": body["text"],
                "context": body["context"],
                "expected_run_version": body["expected_version"],
            }
        )
        body = {**body, "text": normalized["text"]}
        if self.repository.replay(identifier, key, body) is not None:
            return self.get(identifier)
        state, run = self._synchronized(identifier)
        draft = state.get('draft') or {}
        form = forms.validate(body['answers'], draft) if 'answers' in body else {}
        confirming = not form and bool(design.ready(draft, state.get('brief', {})) and not body['context'] and design.confirms(body['text']))
        if confirming and body['expected_version'] != state['version']:
            raise RequestError(409, 'STALE_CONVERSATION', 'The design changed. Review the latest card.')
        attachments = _resolve(run, body["context"]) if run else []
        if body["context"] and not run:
            raise RequestError(
                400,
                "CONTEXT_NOT_FOUND",
                "This conversation has no generated artifacts.",
            )
        state, token = self.repository.claim(
            identifier, body["expected_version"], body, key
        )
        if token is None:
            return self.get(identifier)
        budget.persist = lambda value: self.repository.save_turn_budget(identifier, token, value)
        started = perf_counter()
        route = {
            "at": datetime.now(timezone.utc).isoformat(),
            "action": "error",
            "source": "policy",
        }
        profile = (
            self.memory.for_context()
            if self.memory
            else {"available": False, "preferences": {}}
        )
        previous_brief = state.get("brief", {})
        if body['text'] == previous_brief.get('suggested_part'):
            # Accepting an explicitly separate part starts a new scope at this turn.
            previous_brief = dict(last_user_turn=previous_brief.get('last_user_turn', 0),
                                  language=previous_brief['language'])
        brief = from_messages(
            state["messages"], previous_brief, profile.get("preferences"), ui_language
        )
        if confirming:
            # A confirmation is an action, not a new objective or language selection.
            brief = {**previous_brief, 'last_user_turn': brief['last_user_turn']}
        state = {**state, "brief": brief}
        changes, replies = {"brief": brief}, []
        proposal = None
        reasons = {}
        scope = None
        summary = None
        prepared_receipt = None
        vi = brief['language'] == 'vi'
        try:
            brief.pop('suggested_part', None)
            pending_model = draft.get('question', {}).get('id') == 'model_source'
            plan, usage = plan_model.make(state['messages'], brief['language'], state.get('plan'), pending_model,
                                          None if confirming or form else self.planner, self.repository,
                                          next(iter(profile.get('preferences', {}).get('preferred_regions', [])), None))
            changes['plan'] = plan
            route['plan'] = usage
            first_question = not previous_brief and (
                plan['reason'] == 'regions' and plan['family'] in ('isolated_network', 'private_s3', 'isolated_ec2') or
                plan['reason'] == 'purpose' and not brief.get('unsupported') and '?' not in body['text'] or
                plan['family'] == 'isolated_network' and plan['question'] == 'region' and
                any(f['name'] == 'subnets' for f in plan['facts']))
            special = not (form or attachments or confirming or run) and (
                plan['family'] in {*request_plan.ADVICE, 'llmops'} or
                plan['reason'] in ('two', 'personal', 'mining', 'refuse', 'outside', 'greeting', 'public') or
                first_question and not topics.identify(body['text']))
            packaged = (((run or {}).get('requirements') or {}).get('spec') or {}).get('llmops')
            packaged = packaged if packaged and run['status'] == 'SUCCEEDED' and not (form or attachments or confirming) else None
            # A finished package can still change to the other one.
            special = special or bool(packaged and plan['family'] == 'llmops' and plan['chosen'] not in (None, packaged))
            # Resolve known questions before intake or component edit proposals.
            topic = topics.identify(body['text']) if not form else None
            if topic and not previous_brief and app_plan.describes(body['text']) and not app_plan.technical(body['text']):
                topic = None  # A first message about someone's work is not a glossary question.
            previous = previous_brief.get('intake', {})
            response = None
            if topic and (draft or run or topic in topics.GLOSSARY or previous.get('steps', {}).get('survey')):
                response = topics.answers({**state, 'brief': previous_brief}, run, vi).get(topic)
            spec = ((run or {}).get('requirements') or {}).get('spec') or {}
            last_topic = (state.get('routes') or [{}])[-1].get('topic')
            if (run and run['status'] == 'SUCCEEDED' and not draft and not form and not spec.get('default_page')
                    and (spec.get('s3') or spec.get('instance_type')) and topics.cost_asked(body['text'], last_topic)):
                topic = 'cost'
                try:
                    priced = topics.price_reply(self.tools.price(run, topics.amounts(body['text']),
                                                f"assistant:{identifier}:{token}"), spec, vi)
                except (AgentError, RequestError) as error:
                    priced, route['price_error'] = None, error.code
                response = priced or topics.answers({**state, 'brief': previous_brief}, run, vi).get('cost')
            if not (form or attachments or self.understanding) and (outside := topics.outside(body['text'], vi)):
                response, topic = outside, 'outside'
            llmops = pending_model or draft.get('spec', {}).get('llmops') or spec.get('llmops')
            if llmops and not (confirming or form) and (topic == 'cost' or re.search(
                    r'\b(?:costs?|pricing|price|chi phi|bao nhieu)\b', normal(body['text']))):
                topic = 'cost'
                response = ('Chi phí gọi model và huấn luyện phụ thuộc mức sử dụng. Bảng chi phí chỉ tính S3 và CloudWatch Logs.'
                            if vi else 'Model inference and training cost depends on usage. The estimate covers only S3 and CloudWatch Logs.')
            if draft.get('spec', {}).get('llmops') and re.fullmatch(
                    r'(?:ok(?:ay|e|ê|i)?|yes|ừ|có|được|tiếp đi)[.! ]*', body['text'], re.I):
                response = ('Bấm Tạo code để nhận gói Terraform.' if vi else
                            'Press Create the code to get the Terraform package.')
            elif packaged and not (draft or response or special) and re.fullmatch(
                    r'(?:ok(?:ay|e|ê|i)?|yes|ừ|có|được|tiếp đi)[.! ]*', body['text'], re.I):
                response = request_plan.packaged_reply(packaged, vi)
            # After the code is written, a short change still refers to the same design.
            finished = bool(run and run['status'] == 'SUCCEEDED' and not draft and previous.get('steps') and not (form or attachments))
            base = draft.get('text') if draft.get('design') else run.get('text') if finished else None
            adjusted = design.adjust(base, body['text']) if base and not (form or attachments or confirming) else None
            if adjusted:
                brief.update(intake=previous, language=previous_brief['language'])
                changes['draft'], replies = app_plan.adjust(self.tools.engine, *adjusted, draft, brief, state['messages'], body['text'])
                route.update(action='prepare')
            elif finished and design.confirms(body['text']):
                brief.update(intake=previous, language=previous_brief['language'])
                replies = [self._reply('Code của thiết kế này đã có sẵn. Muốn đổi gì thì bạn cứ nhắn, ví dụ “1 server”.' if vi else
                                       'The code for this design is ready. Tell me what to change, for example “1 server”.')]
                route.update(action='advise')
            elif special and not (llmops and response and topic != 'outside'):
                changes['draft'], replies = request_plan.respond(self.tools.engine, plan, brief)
                route.update(action='prepare' if plan['family'] == 'llmops' else 'advise', planned=True)
            elif response:
                if previous:
                    brief['intake'] = previous
                    if topic == 'loss':
                        previous['steps']['topic'] = 'version'
                if topic == 'cancel' and draft:
                    changes['draft'] = None
                    brief.pop('intake', None)
                replies = [self._reply(response)]
                route.update(action='advise', topic=topic)
            elif app_plan.continues(draft, body['text'], form):
                draft = draft.get('planner', draft)
                brief['intake'] = previous
                brief['language'] = previous_brief['language']
                changes['draft'], replies = app_plan.prepare(self.tools.engine, body['text'], form, draft, brief, state['messages'], plan)
                route.update(action='prepare')
            elif confirming:
                if (state.get('action_receipt') or {}).get('status') in {'prepared', 'unverified'}:
                    raise RequestError(409, 'ACTION_UNVERIFIED', 'Reconcile the previous generation first.')
                command_key = f"assistant:{identifier}:{body['expected_version']}"
                prepared_receipt = self.repository.prepare_generation(identifier, token, draft['text'], command_key)
                changes.update(draft=None)
                brief['intake']['steps'].pop('survey', None)
                changes.update(self.tools.delegate(state, draft['text'], command_key))
                route.update(action='generate', run_id=changes['active_run_id'])
            else:
                from .intake import IntakeGraph
                if (self.intake_graph is None or self.intake_graph.understanding is not self.understanding
                        or self.intake_graph.router is not self.router):
                    self.intake_graph = IntakeGraph(self.understanding, self.router)
                context = {**self._context({**state, 'brief': previous_brief}, run, attachments), 'user_memory': profile, 'form': form}
                if draft:
                    context.update(run=None, pending_question=draft.get('question'))
                evaluated = self.intake_graph.run(body['text'], state['messages'], previous_brief, brief, context)
                brief, understanding, decision = evaluated['brief'], evaluated['analysis'], evaluated['decision']
                record = brief['intake']['steps']
                vi = brief['language'] == 'vi'
                summary = decision_summary(record)
                state = {**state, 'brief': brief}
                changes.update(brief=brief, draft=None)
                if draft and (record['turn']['kind'] in ('asks_question', 'confirms', 'small_talk')
                              or decision.diagnostic in ('CONTEXT', 'OUT_OF_SCOPE', 'INTENT_UNCLEAR')):
                    if draft.get('question'):
                        brief['intake']['readiness'].update(status='NEEDS_INPUT', question=draft['question'])
                        record['missing'] = design.pending_fields(draft['question'])
                    changes['draft'] = draft
                if run and run['status'] == 'WAITING_FOR_INPUT' and decision.diagnostic in ('VISITOR_NEED', 'DESIGN_ONLY'):
                    # Keep the earlier run in history without offering its obsolete answer card.
                    changes.update(active_run_id=None, run_cursor=0)
                if understanding:
                    changes['understanding'] = understanding
                    route.update(understanding_source=understanding['source'], scope=understanding['scope'])
                route.update(intake_status=evaluated['readiness']['status'], graph_path=evaluated['path'],
                             spec_revision=evaluated['spec']['revision'], spec_sha256=evaluated['spec']['sha256'])
                with span('state.update', input=previous_brief) as state_span:
                    state_span.update(output=brief, metadata={
                        'changed_fields': [name for name in set(previous_brief) | set(brief) if previous_brief.get(name) != brief.get(name)],
                        'pending_question': self._context(state, run, attachments).get('pending_question'),
                        'goal_change': understanding['goal_change'] if understanding else None})
                route['proposed_action'] = evaluated['readiness']['proposed_action']
                if brief.get("mode") == "design_only" and decision.action in {
                    "generate",
                    "answer",
                    "cost",
                }:
                    from .routing import Decision

                    if packaged and plan['family'] == 'llmops':
                        reply = request_plan.packaged_reply(packaged, vi, changing=True)
                    elif any(label in brief.get('unsupported', []) for label in ('CloudFormation output', 'Static website hosting')):
                        reply = planning_reply(brief, body['text'])
                    elif understanding:
                        reply = (
                            "Mình đã ghi lại yêu cầu của bạn. Mình chưa viết được Terraform cho phần này, nhưng có thể giúp bạn hoàn thiện thiết kế."
                            if brief.get("language") == "vi" else
                            "I’ve saved your requirements. I can help you work out the design, but I can’t generate Terraform for it yet."
                        )
                    else:
                        reply = planning_reply(brief, body["text"])
                    decision = Decision(
                        "advise",
                        reply,
                        diagnostic="SCOPE_NOT_SUPPORTED",
                    )
                route.update(action=decision.action, source=decision.source)
                if decision.diagnostic:
                    route["warning_code"] = decision.diagnostic
                command_key = f"assistant:{identifier}:{token}"
                if run and run["status"] == "SUCCEEDED" and len(attachments) == 1 and attachments[0]["kind"] == "resource":
                    scope = attachments[0]["id"]
                    schema = self.tools.engine.edit_run(run["run_id"], {"action": "schema"})
                    proposal = component_proposal(getattr(self.router, "model", None), body["text"],
                        {**context, "conversation": state["messages"]}, schema["fields"], reasons)
                network = None
                if not (run or attachments or design.confirms(body['text'])) and (
                        not draft and not previous_brief.get('unsupported') or draft.get('offer')
                        or draft.get('network')):
                    network = design.prepare_network(self.tools.engine, body['text'], draft, brief, state['messages'])
                view_only = (plan['reason'] == 'view' and any(f['name'] == 'guest' for f in plan['facts'])
                             and not app_plan.technical(body['text']) and not previous)
                if not (draft or run or attachments) and (view_only or app_plan.starts(
                        body['text'], form, previous.get('readiness', {}).get('question'),
                        opening=not previous, first=not previous and not understanding and plan["family"] == "app" and decision.diagnostic in (None, 'CONTEXT'),
                        unknown=not previous and not understanding and plan['family'] == 'unknown')):
                    changes['draft'], replies = app_plan.prepare(self.tools.engine, body['text'], form, draft, brief, state['messages'], plan)
                    route.update(action='prepare', planned=True)
                    summary = None
                elif network:
                    changes['draft'], replies = network
                    route.update(action='prepare')
                    summary = None
                elif draft.get('design') and re.fullmatch(r'(?:ok(?:ay|e|ê|i)?|yes|ừ|có|được|tiếp đi)[.! ]*', body['text'], re.I):
                    changes['draft'] = draft
                    record['missing'] = []
                    replies = [self._reply('Chọn định dạng rồi bấm Tạo code nhé.' if brief['language'] == 'vi'
                                           else 'Choose a format and press Create the code.')]
                    summary = None
                elif not form and not regions_in(body['text']) and (draft or run or record.get('survey')) and decision.action == 'advise' and (
                        decision.diagnostic == 'INTENT_UNCLEAR' or (decision.response or '').startswith((
                            'Mình chưa rõ', 'Mình chưa hiểu ý', 'Bạn muốn thay đổi phần nào',
                            'Bạn muốn xây dựng hoặc', 'Mình có thể giúp giải thích các lựa chọn AWS',
                            'I can explain AWS options and review', 'I’m unsure which', 'Which part', 'What would you like to build or change'))):
                    changes['draft'] = draft or None
                    name = previous_brief.get('intake', {}).get('steps', {}).get('choice', {}).get('label')
                    name = name or record['choice']['label']
                    replies = [self._reply(f'Mình đang cùng bạn làm thiết kế {name}. Bạn muốn hỏi hay đổi chỗ nào?' if vi else f'You’re working on a {name} design.')]
                    summary = None
                elif draft.get('question') and design.confirms(body['text']):
                    changes['draft'] = draft
                    record.update(gap=draft['question']['id'], missing=design.pending_fields(draft['question']))
                    brief['intake']['readiness'].update(status='NEEDS_INPUT', question=draft['question'])
                    replies = [dict(role='assistant', kind='question', question=draft['question'])]
                elif record.get('survey', {}).get('missing'):
                    changes['draft'] = None
                    if decision.diagnostic == 'SURVEY' and previous_brief.get('intake', {}).get('steps', {}).get('survey') != record['survey']:
                        replies = []
                    else:
                        replies = [self._reply(decision.response or ('Bạn chọn tiếp bên dưới nhé.' if vi else 'Continue with the form below.'))]
                elif decision.diagnostic == 'REVIEW_EDIT':
                    fields = self.tools.engine.edit_run(run['run_id'], {'action': 'schema'})['fields']
                    scope, proposal, reply = _review_change(fields, record['edit'] or body['text'], brief['language'] == 'vi')
                    replies = [self._reply(reply)]
                elif proposal:
                    route.update(action="advise")
                    replies = [self._reply("Mình đã chuẩn bị thay đổi. Bạn xem lại trên sơ đồ rồi bấm Lưu nhé." if brief["language"] == "vi"
                                           else "Review the proposed changes on the diagram.")]
                elif attachments and decision.action == "generate" and attachments[0]["kind"] == "resource":
                    route.update(action="advise")
                    replies = [self._reply("Bạn muốn đổi thành gì? Nhắn mình giá trị mới nhé." if brief["language"] == "vi"
                                           else "Please specify the new setting for this component.")]
                elif (not attachments and not record['blocked'] and not brief.get('unsupported')
                      and (inputs := design.form_inputs(draft, body['text'], form))):
                    changes['draft'], replies = design.prepare(self.tools.engine, inputs, brief, state['messages'])
                    route['action'] = 'prepare'
                elif (draft and decision.diagnostic != 'SURVEY_READY' and record['turn']['kind'] not in ('asks_question', 'rejects')
                      and not attachments and not brief.get('unsupported') and not record.get('blocked')
                      and decision.diagnostic not in ('DESIGN_ONLY', 'VISITOR_NEED', 'SCOPE_NOT_SUPPORTED')
                      and (revised := design.revise(draft, body['text']))
                      and not re.search(r'\b(?:create|tao|new|moi|build)\b', body['text'], re.I)):
                    changes['draft'], replies = design.prepare(self.tools.engine, revised, brief, state['messages'])
                    route['action'] = 'prepare'
                elif decision.action == "generate":
                    if decision.diagnostic in ('EXPLICIT_SERVER', 'DIRECT_SERVICE', 'SURVEY_READY'):
                        task = decision.task_request
                    elif decision.diagnostic == 'DEFAULT_INTAKE':
                        task = decision.task_request
                        card = previous_brief['intake']['readiness']['question']
                        state['default_topic'] = 'rest' if default_command(body['text']) == 'rest' else card['id']
                    elif evaluated['readiness']['status'] == 'READY':
                        # The current versioned spec resolves changes/alternatives.
                        # Keep original user evidence in the audited handoff snapshot,
                        # rather than reintroducing superseded choices as engine input.
                        task = (decision.task_request + '\n\nExplicit user facts:\n'
                                + '\n'.join(fact['quote'] for fact in evaluated['spec']['facts']))
                    elif understanding:
                        task = (decision.task_request + "\n\nOriginal user goal:\n" + brief.get("objective", body["text"])
                                + "\n\nExplicit user facts:\n" + "\n".join(item["value"] for item in brief.get("decisions", {}).values())
                                + "\n\nLatest user message:\n" + body["text"])
                    elif len(state["messages"]) == 1:
                        task = body["text"]
                    else:
                        task = body["text"] + "\n\nConversation-resolved requirement:\n" + decision.task_request
                    # Keep the durable goal alongside model-resolved text, and refuse any
                    # unsupported narrowing even if a custom router returned generate.
                    if brief.get("mode") == "design_only" or capabilities(task):
                        from .routing import Decision

                        decision = Decision(
                            "advise",
                            planning_reply(brief, body["text"]),
                            diagnostic="SCOPE_NOT_SUPPORTED",
                        )
                        route.update(action="advise", warning_code="SCOPE_NOT_SUPPORTED")
                        replies = [self._reply(decision.response)]
                    else:
                        inputs = dict(text=task)
                        if evaluated['readiness']['status'] == 'READY' and evaluated['spec']['profile'] == 'web_server':
                            inputs['answers'] = [dict(question_id='website_' + fact['name'], value=fact['quote'])
                                                 for fact in evaluated['spec']['facts']
                                                 if fact['name'] in ('application', 'region', 'size', 'delivery', 'image', 'port')]
                        if decision.diagnostic == 'SURVEY_READY' and record['choice']['id'] == 'web_server' and record['survey'].get('reach') == 'public':
                            inputs['answers'] = [dict(question_id='website_delivery', value='Prepare server')]
                        changes['draft'], replies = design.prepare(self.tools.engine, inputs, brief, state['messages'],
                                                                  state.get('default_topic'))
                        route['action'] = 'prepare'
                elif decision.action == 'answer' and draft.get('question'):
                    topic = draft['question']['id']
                    command = default_command(body['text'])
                    inputs = dict(text=draft['text'], answers=draft['answers'])
                    if not command:
                        inputs['answers'] = [a for a in draft['answers'] if a['question_id'] != topic]
                        inputs['answers'].append(dict(question_id=topic, value=body['text']))
                    changes['draft'], replies = design.prepare(self.tools.engine, inputs, brief, state['messages'],
                                                              'rest' if command == 'rest' else topic if command else None)
                elif decision.action == "answer":
                    changes.update(self.tools.answer(state, body["text"], command_key))
                    route["run_id"] = state["active_run_id"]
                elif decision.action == "cost":
                    reply, _cost = self.tools.cost(state, body["text"], command_key)
                    replies = [self._reply(reply)]
                elif decision.action == "inspect":
                    reply, project = self.tools.inspect(state, body["text"], command_key)
                    if project:
                        changes["project"] = project
                    replies = [self._reply(reply)]
                else:
                    replies = [self._reply(decision.response)]
                    if decision.diagnostic in ('VISITOR_NEED', 'CONTEXT') and (card := evaluated['readiness'].get('question')):
                        prompt = decision.response
                        if decision.diagnostic == 'CONTEXT' and not prompt.endswith('?'):
                            prompt += ' Chọn tiếp bên dưới.' if brief['language']=='vi' else ' Continue below.'
                        replies[0].update(kind='question', question={**card, 'prompt': prompt, 'reason': ''})
                    if decision.diagnostic == 'INTAKE_NEEDS_INPUT':
                        readiness = evaluated['readiness']
                        card = readiness.get('question')
                        if card:
                            replies[0].update(kind='question', question=card)
                new = changes.get('draft') or {}
                unclear = decision.action == 'advise' and not brief.get('unsupported') and (
                    decision.diagnostic == 'INTENT_UNCLEAR' or (decision.response or '').startswith((
                        'What would you like to build', 'Bạn muốn xây dựng hoặc', 'Bạn muốn tạo mạng riêng', 'I did not understand',
                        'Mình chưa hiểu', 'Mình chưa rõ', 'I’m unsure which')))
                if (not previous_brief and plan['family'] == 'unknown' and not (run or form or network or attachments)
                        and (new.get('question', {}).get('id') == 'workload' or (unclear and not understanding))):
                    replies = [self._reply('Bạn kể thêm một chút nhé: ứng dụng này dùng để làm gì và ai sẽ dùng nó?' if vi else
                                           'Tell me a little more: what does the app do, and who will use it?')]
                    brief.pop('intake', None)
                    changes['draft'] = summary = None
                    route.update(action='advise')
                if (finished and design.APP.fullmatch(base or '') and not kinds.matches(body['text'])
                        and not NEW_SCOPE.search(normal(body['text'])) and '?' not in body['text']
                        and (new or record.get('ambiguous') or any(r.get('kind') == 'question' for r in replies) or unclear)):
                    # An unclear change never throws away the design that is already there.
                    brief['intake'] = previous
                    changes['draft'], new, summary = None, {}, None
                    route.update(action='advise')
                    if app_plan.wants_to_build(body['text']):
                        replies = [self._reply('Đây có vẻ là một ứng dụng khác. Bạn mở hội thoại mới để thiết kế này không bị đổi nhé.' if vi else
                                               'That sounds like a different app. Start a new chat so this design stays as it is.')]
                    else:
                        replies = [self._reply('Mình vẫn giữ thiết kế đang có. Bạn muốn đổi số server, cỡ server, database, nơi lưu file hay Region?' if vi else
                                               'I kept your current design. Do you want to change the number of servers, server size, database, file storage or Region?')]
                if not replies and draft.get('design') and new.get('spec') == draft.get('spec') and not form:
                    # The person must never be left without an answer.
                    replies = [self._reply('Mình vẫn giữ nguyên thiết kế này nhé. Muốn đổi gì bạn cứ nói cụ thể, còn ưng rồi thì bấm Tạo code.'
                                           if brief['language'] == 'vi' else
                                           'I kept this design. Tell me what to change, or press Create the code.')]
        except (RequestError, AgentError) as error:
            route["error_code"] = error.code
            replies = [
                {
                    "role": "assistant",
                    "kind": "error",
                    "error": {"code": error.code, "message": _error_message(error, brief["language"])},
                }
            ]
        except Exception:
            route["error_code"] = "ORCHESTRATION_ERROR"
            replies = [
                {
                    "role": "assistant",
                    "kind": "error",
                    "error": {
                        "code": "ORCHESTRATION_ERROR",
                        "message": ("Mình chưa chắc thao tác này đã xong. Bạn tải lại trang để kiểm tra nhé."
                                    if brief["language"] == "vi" else "Assistant could not complete this action. No success was assumed."),
                    },
                }
            ]
        if replies and route.pop('planned', False) and replies[0].get('kind') != 'error':
            if shown := thinking.view(changes['plan'], brief['language'] == 'vi'):
                replies[0]['thinking'] = shown
        for reply in replies:
            reply["language"] = brief["language"]
            if summary:
                reply["why"] = summary
                # Cost and edit results arrive after the intake checks.
                if reply.get('text') and reply['text'] == previous_reply(state['messages']):
                    record.setdefault('repair', []).append('distinct_reply')
                    if proposal:
                        reply['text'] = ('Thay đổi này vẫn đang chờ bạn bấm Lưu.' if brief['language'] == 'vi'
                                         else 'This change is still waiting for your review.')
                    else:
                        reply['text'] = (f'Về “{body["text"][:90]}”, mình chưa có gì mới hơn câu trả lời trước.' if brief['language'] == 'vi'
                                         else f'I have no new information about “{body["text"][:90]}”.')
        self._cite(replies, route, attachments, run, vi)
        if brief.get('intake'):
            steps = brief['intake'].get('steps', {})
            scores = steps.get('parts') or steps.get('survey', {}).get('scores', {})
            route['scores'] = {'questions': scores, 'chips': {
                row['group'] + '.' + row['id']: row['parts']
                for row in topics.suggest({**state, **changes, 'messages': state['messages'] + replies}, run, vi)}}
            steps['scores'] = route['scores']
            if route.get('topic') and body['text'] in topics.TOPICS.get(topic, ())[:2]:
                route['clicked'] = topic
            if form:
                route['unknown'] = [key for key, (ids, _, chosen) in form.items() if chosen or ids == ['unknown']]
            if body['text'] in ('Bỏ qua, để mình gõ', "Skip, I'll type"):
                route['skipped'] = previous_brief.get('intake', {}).get('steps', {}).get('missing', [])
        route["elapsed_ms"] = round((perf_counter() - started) * 1000, 2)
        if prepared_receipt:
            accepted_id = changes.get('active_run_id')
            unverified = route.get('error_code') in {'ENGINE_UNAVAILABLE', 'ENGINE_RESPONSE_INVALID', 'ORCHESTRATION_ERROR'}
            changes['action_receipt'] = {**prepared_receipt,
                'status': 'accepted' if accepted_id else 'unverified' if unverified else 'rejected',
                **({'run_id': accepted_id} if accepted_id else {})}
        changes['execution_budget'] = budget.snapshot()
        changes['requirement_ledger'] = build_requirements(brief, state['messages'], state.get('requirement_ledger'))
        if identifier_trace := trace_id():
            route['trace_id'] = identifier_trace
        current_update(metadata={'conversation_id': identifier, 'decision': route,
                                 'run_id': changes.get('active_run_id') or state.get('active_run_id')},
                       **({'level': 'ERROR', 'status_message': route['error_code']} if route.get('error_code') else {}))
        self.repository.finish(identifier, token, changes, replies, route)
        result = self.get(identifier)
        if proposal and not route.get("error_code"):
            result["proposal"] = {"scope": scope, "changes": proposal, "reasons": reasons, "version": run["run_version"]}
        return result

    def _context(self, state, run, attachments):
        question = (
            next(iter(run.get("question_set", {}).get("questions", [])), None)
            if run
            else None
        )
        history = state["messages"][
            -9:-1
        ]  # Current user message is supplied separately.
        return {
            "conversation": history,
            "brief": state.get("brief", {}),
            "requirement_ledger": build_requirements(state.get('brief', {}), state['messages'],
                                                     state.get('requirement_ledger')),
            "pending_question": question,
            "attachments": attachments,
            "engine_error": state.get("engine_error"),
            "project": state.get("project"),
            "run": (
                {
                    "run_id": run["run_id"],
                    "status": run["status"],
                    "request": run["text"],
                    "answers": run.get("answers", []),
                    "requirements": run.get("requirements"),
                    "error": run.get("error"),
                    "access": json.loads(run.get("files", {}).get("graph.json", "{}")).get("access"),
                    "terraform": run.get("files", {}).get("main.tf"),
                    "checks": run.get("report", {}).get("checks", []),
                }
                if run
                else None
            ),
        }

    def _cite(self, replies, route, attachments, run, vi):
        """Name the AWS page behind an explanation, once it has been read and still supports it."""
        if route.get('action') != 'advise' or len(replies) != 1 or not replies[0].get('text'):
            return
        topic = route.get('topic')
        if not topic and not replies[0]['text'].startswith('**'):
            return
        page = topics.page_for(topic, attachments, run)
        look_up = getattr(self.tools.engine, 'aws_page', None)
        if not page or look_up is None:
            return
        try:
            source = look_up(page)
        except RequestError:
            return
        if source:
            label = 'Theo tài liệu AWS' if vi else 'AWS documentation'
            replies[0]['text'] += f"\n\n{label}: [{source['title']}]({source['url']})"

    @staticmethod
    def _reply(text):
        return {"role": "assistant", "kind": "text", "text": text}
