"""Offline replay. Run from app with the same Python and fixture settings as backend tests."""
from pathlib import Path
import sys

backend = Path(__file__).resolve().parents[1] / 'backend'
sys.path[:0] = [str(backend), str(backend / 'tests')]

from q1c_openings import OPENINGS
from test_q1c import CopyTests
from test_assistant import AssistantTests


def replay(case):
    fixed = ranked = useless = repeats = 0
    for text, _ in OPENINGS:
        state = case.chat(text)
        steps = state['intake']['steps']
        data = steps['survey']
        fields = data['missing']
        # Prior grouped forms also asked about server recovery.
        baseline = [field for field in data['fields'] if field not in data]
        if steps['choice']['id'] in ('dynamic', 'web_server') and 'recovery' not in data:
            baseline.insert(0, 'recovery')
        unchanged = [field for field in fields if field == 'recovery' and data['goal'] != 'files']
        print(text, '→', fields, '| cố định', baseline, '| không đổi code', unchanged)
        fixed += len(baseline)
        ranked += len(fields)
        useless += len(unchanged)
    for text in ('Create a VPC in Tokyo', 'Create isolated EC2 in Tokyo', 'Create private S3 in Tokyo',
                 'Create a server for my website'):
        state = case.service.create({'text': text})
        if not state['card']:
            state = case.message(state, 'WordPress · Tokyo · t3.small · Prepare server')
        state = AssistantTests.settle(case, state)
        pressed = set()
        while chips := [row for row in state['suggestions'] if row['group'] == 'chat']:
            if any(row['id'] in pressed for row in chips):
                repeats += 1
                break
            pressed.add(chips[0]['id'])
            state = case.message(state, chips[0]['label'])
    print(f'{len(OPENINGS)} người, {ranked} câu so với {fixed} câu cố định, {useless} câu khôi phục chỉ đổi cảnh báo.')
    print(f'{repeats} lượt gợi ý lại câu đã bấm. Không giảm số câu.' if ranked == fixed else f'{repeats} lượt lặp.')


if __name__ == '__main__':
    case = CopyTests()
    case.setUp()
    try:
        replay(case)
    finally:
        case.tearDown()
