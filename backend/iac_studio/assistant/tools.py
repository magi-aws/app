"""Application-owned tool boundary; selected actions call existing domain services."""

import json
import re

from ..contracts import RequestError, conversation
from ..engine.ports import Engine
from ..tracing import observe
from ..budget import limited


RUNNING = {'RECEIVED', 'REQUIREMENTS', 'DESIGN', 'GENERATING', 'WAITING_TERRAFORM', 'VALIDATING', 'REPAIRING', 'FINALIZING'}


class AssistantTools:
    def __init__(self, engine: Engine):
        self.engine = engine

    def active_run(self, state):
        try:
            return self.engine.get_run(state['active_run_id']) if state.get('active_run_id') else None
        except RequestError as error:
            if error.status != 404:
                raise
            return None

    @observe('tool.engine.generate', 'tool')
    @limited('tool')
    def delegate(self, state, task_request, key):
        previous = self.active_run(state)
        if previous and previous['status'] in RUNNING:
            raise RequestError(409, 'RUN_IN_PROGRESS', 'Wait for the current generation before starting another task.')
        body = {'text': task_request, 'reply_language': state['brief']['language']}
        if (state.get('draft') or {}).get('design'):
            body['design'] = state['draft']['design']
        if state.get('default_topic'):
            body['default_topic'] = state['default_topic']
        accepted = self.engine.create_run(body, key)
        return {'active_run_id': accepted['run_id'], 'run_cursor': 1,
                'runs': [*state['runs'], accepted['run_id']]}

    @observe('tool.engine.answer', 'tool')
    @limited('tool')
    def answer(self, state, text, key):
        run = self.active_run(state)
        if not run or run['status'] != 'WAITING_FOR_INPUT':
            raise RequestError(409, 'NO_PENDING_QUESTION', 'There is no pending generation question to answer.')
        question = run['question_set']['questions'][0]
        old_count = len(conversation(run))
        self.engine.answer_run(run['run_id'], {'question_set_id': run['question_set']['id'],
            'expected_run_version': run['run_version'], 'reply_language': state['brief']['language'],
            'answers': [{'question_id': question['id'], 'value': text}]}, key)
        return {'run_cursor': old_count + 1}

    @observe('tool.engine.cost', 'tool')
    @limited('tool')
    def cost(self, state, text, key):
        vi = state['brief']['language'] == 'vi'
        run = self.active_run(state)
        if not run or run['status'] != 'SUCCEEDED':
            if not vi:
                return 'I need a completed Terraform package to estimate its cost. What infrastructure would you like to create?', None
            return 'Cần có Terraform hoàn thành trước để tính chi phí từ đúng tài nguyên. Bạn muốn tạo hạ tầng nào?', None
        value = self.engine.get_cost(run['run_id'])
        if re.search(r'\b(estimate|calculate|recalculate|tính|tinh)\b', text, re.IGNORECASE):
            value = self.engine.calculate_cost(run['run_id'], {'usage': value['usage']}, key)
        amount = value.get('monthly_subtotal')
        if not vi:
            if amount is None:
                return 'No AWS estimate is available. Open Monthly cost to review usage and connect AWS Pricing Calculator.', value
            return (f'The saved scenario has an estimated partial subtotal of USD {amount}/month at On-Demand rates. '
                    'See Monthly cost for usage, calculation time and exclusions.'), value
        if amount is None:
            reply = 'Chưa có số tiền ước tính từ AWS. Mở Monthly cost để xem kịch bản sử dụng và cấu hình kết nối AWS Pricing Calculator; mình chưa có giá để kết luận.'
        else:
            reply = f"Subtotal ước tính là USD {amount}/tháng cho kịch bản đã lưu. Đây là chi phí một phần theo giá On-Demand; xem Monthly cost để biết mức sử dụng, thời điểm tính và các khoản chưa bao gồm."
        return reply, value

    @observe('tool.engine.inspect', 'tool')
    @limited('tool')
    def inspect(self, state, text, key):
        vi = state['brief']['language'] == 'vi'
        blocks = re.findall(r'```(?:hcl|terraform|tf|json)?\s*\n(.*?)```', text, re.DOTALL | re.IGNORECASE)
        source = '\n'.join(blocks) if blocks else text.strip()
        if re.search(r'\b(resource|module|provider|terraform)\s+["{]', source) or source.startswith('{"resource"'):
            extension = '.tf.json' if source.lstrip().startswith('{') else '.tf'
            project = self.engine.create_project('Terraform from conversation', {'main' + extension: source}, key=key)
        elif state.get('project'):
            project = self.engine.get_project(state['project']['project_id'])
        else:
            run = self.active_run(state)
            if run and 'graph.json' in run.get('files', {}):
                graph = json.loads(run['files']['graph.json'])
                addresses = [node['id'] for node in graph['nodes']]
                if not vi:
                    return ('The current topology contains ' + ', '.join(addresses) + '. Terraform does not prove connectivity or deployment on AWS.'), None
                return ('Topology hiện tại có: ' + ', '.join(addresses) + '. Đây là cấu hình Terraform, chưa chứng minh kết nối hoặc tài nguyên đang chạy trên AWS.'), None
            if not vi:
                return 'Send Terraform in a code block or select a run with source code so I can inspect the topology.', None
            return 'Bạn gửi Terraform trong một code block, hoặc chọn một run đã có source, mình sẽ đọc cấu trúc và topology.', None
        revision = project['revision']
        inspection = revision['inspection']
        nodes = [node['id'] for node in inspection['nodes']]
        diagnostics = inspection.get('diagnostics', [])
        references = len(inspection['edges'])
        if vi:
            reply = f"Đã đọc Terraform: {len(nodes)} nút, {references} tham chiếu. "
        else:
            reply = (f"Inspected Terraform: {len(nodes)} {'node' if len(nodes) == 1 else 'nodes'}, "
                     f"{references} {'reference' if references == 1 else 'references'}. ")
        reply += ', '.join(nodes[:20]) + '. '
        reply += (f"Có {len(diagnostics)} diagnostics. Inspection chưa phải Terraform validate hoặc bằng chứng deploy."
                  if vi else f"{len(diagnostics)} diagnostics. Inspection does not establish validation or deployment.")
        return reply, {'project_id': project['project_id'], 'revision': revision['number'],
                       'nodes': nodes, 'content_hash': revision['content_hash'], 'parsed': inspection['evidence_level'] == 'PARSED',
                       'artifacts': {name: f"/api/v1/projects/{project['project_id']}/revisions/{revision['number']}/artifacts/{name}"
                                     for name in ('architecture.drawio', 'graph.json', 'draft.zip')}}
