"""Conversation persistence with optimistic versions, idempotency and bounded turn leases."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import uuid

from . import forms
from ..contracts import RequestError
from ..identity import current_actor


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


PLAN_TABLE = """CREATE TABLE IF NOT EXISTS assistant_plan_calls (
    day TEXT NOT NULL, person TEXT NOT NULL, calls INTEGER NOT NULL, PRIMARY KEY(day,person)
)"""


class ConversationRepository:
    storage_label = 'SQLite'

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS assistant_conversations (
                    id TEXT PRIMARY KEY, version INTEGER NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS assistant_commands (
                    scope TEXT NOT NULL, key TEXT NOT NULL, request_hash TEXT NOT NULL,
                    conversation_id TEXT NOT NULL, response TEXT,
                    PRIMARY KEY(scope,key)
                );
            ''')
            db.execute(PLAN_TABLE)
            columns = {row[1] for row in db.execute('PRAGMA table_info(assistant_conversations)')}
            if 'owner_id' not in columns:
                db.execute('ALTER TABLE assistant_conversations ADD COLUMN owner_id TEXT')
            db.execute('CREATE INDEX IF NOT EXISTS assistant_owner ON assistant_conversations(owner_id)')

    def connect(self, lock_key=None):
        return sqlite3.connect(self.path, timeout=15)

    def reserve_plan_call(self, personal, total):
        day = datetime.now(timezone.utc).date().isoformat()
        person = digest(current_actor.get().id)
        with closing(self.connect('daily-plan-calls')) as db, db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM assistant_plan_calls WHERE day < ?', (day,))
            used, mine = db.execute('SELECT SUM(calls), SUM(CASE WHEN person=? THEN calls ELSE 0 END) '
                                    'FROM assistant_plan_calls WHERE day=?', (person, day)).fetchone()
            if (used or 0) >= total or (mine or 0) >= personal:
                return False
            db.execute('INSERT INTO assistant_plan_calls(day,person,calls) VALUES(?,?,1) '
                       'ON CONFLICT(day,person) DO UPDATE SET calls=assistant_plan_calls.calls+1', (day, person))
            return True

    def check_health(self):
        # A missing database must be reported, never recreated by a status probe.
        with closing(sqlite3.connect(self.path.resolve().as_uri() + '?mode=ro', uri=True, timeout=1)) as db:
            db.execute('SELECT version FROM assistant_conversations LIMIT 1').fetchone()

    def _read(self, db, identifier):
        actor = current_actor.get()
        query, args = 'SELECT payload FROM assistant_conversations WHERE id=?', [identifier]
        if actor.id:
            query += ' AND owner_id=?'
            args.append(actor.id)
        row = db.execute(query, args).fetchone()
        if not row:
            raise RequestError(404, 'CONVERSATION_NOT_FOUND', 'Conversation is unavailable.')
        return json.loads(row[0])

    def _save(self, db, state, *, touch=False):
        # Only new messages count as activity. Opening or syncing a chat must not move it up the list.
        actor = current_actor.get()
        if touch:
            state['updated_at'] = datetime.now(timezone.utc).isoformat()
        query = 'UPDATE assistant_conversations SET version=?,payload=? WHERE id=?'
        args = [state['version'], json.dumps(state, ensure_ascii=False), state['conversation_id']]
        if actor.id:
            query += ' AND owner_id=?'
            args.append(actor.id)
        if db.execute(query, args).rowcount != 1:
            raise RequestError(404, 'CONVERSATION_NOT_FOUND', 'Conversation is unavailable.')

    def get(self, identifier):
        with closing(self.connect()) as db:
            return self._read(db, identifier)

    def record_version(self, identifier, commit):
        with closing(self.connect('conversation:' + identifier)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            state = self._read(db, identifier)
            state['code_head'] = commit
            self._save(db, state)

    def rename(self, identifier, title):
        with closing(self.connect('conversation:' + identifier)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            state = self._read(db, identifier)
            state['title'] = title
            self._save(db, state)

    def active_candidates(self):
        with closing(self.connect()) as db:
            rows = db.execute('SELECT payload FROM assistant_conversations WHERE owner_id=?',
                              (current_actor.get().id,)).fetchall()
        for row in rows:
            state = json.loads(row[0])
            run_id = state.get('active_run_id')
            cached = state.get('last_run') or {}
            if run_id and (cached.get('run_id') != run_id or cached.get('status') not in {'SUCCEEDED', 'FAILED'}):
                yield run_id

    def other_runs(self, identifier):
        actor = current_actor.get()
        with closing(self.connect()) as db:
            rows = db.execute("SELECT payload FROM assistant_conversations WHERE id<>? "
                              "AND (owner_id=? OR (owner_id IS NULL AND CAST(? AS TEXT) IS NULL))",
                              (identifier, actor.id, actor.id)).fetchall()
        return {run for row in rows for run in json.loads(row[0])['runs']}

    def delete(self, identifier):
        with closing(self.connect('conversation:' + identifier)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            self._read(db, identifier)
            db.execute('DELETE FROM assistant_commands WHERE conversation_id=?', (identifier,))
            db.execute('DELETE FROM assistant_conversations WHERE id=?', (identifier,))

    activity = "coalesce(json_extract(payload,'$.updated_at'),json_extract(payload,'$.created_at'),'')"

    def list_owned(self, cursor=None, *, paged=False):
        page = self.history_page(cursor)
        return page if paged else page["conversations"]

    def history_page(self, cursor=None):
        owner = current_actor.get().id
        args = [owner, owner]
        where = '(owner_id=? OR (owner_id IS NULL AND CAST(? AS TEXT) IS NULL))'
        if cursor:
            stamp, _, identifier = cursor.partition('|')
            where += f' AND ({self.activity}, id) < (?, ?)'
            args.extend([stamp, identifier])
        with closing(self.connect()) as db:
            rows = db.execute(f'SELECT id,payload,{self.activity} FROM assistant_conversations '
                              f'WHERE {where} ORDER BY 3 DESC, id DESC LIMIT 21', args).fetchall()
        page = {'conversations': self._history_entries(rows[:20])}
        if len(rows) > 20:
            page['cursor'] = f'{rows[19][2]}|{rows[19][0]}'
        return page

    @staticmethod
    def _history_entries(rows):
        result = []
        for identifier, payload, updated in rows:
            state = json.loads(payload)
            prompt = next((message['text'] for message in state['messages'] if message['role'] == 'user'), 'Conversation')
            status = (state.get('last_run') or {}).get('status', 'READY')
            result.append({'id': identifier, 'prompt': prompt, 'status': status, 'kind': 'conversation',
                           **({'updated_at': updated} if updated else {}),
                           **({'title': state['title']} if state.get('title') else {})})
        return result

    def authorize_engine(self, kind, identifier):
        actor = current_actor.get()
        if not actor.id:
            return
        with closing(self.connect()) as db:
            if kind == 'runs':
                row = db.execute("""
                    SELECT 1 FROM assistant_conversations AS conversation
                    WHERE owner_id=? AND EXISTS (
                        SELECT 1 FROM json_each(conversation.payload, '$.runs') WHERE value=?
                    ) LIMIT 1
                """, (actor.id, identifier)).fetchone()
            elif kind == 'projects':
                row = db.execute("""
                    SELECT 1 FROM assistant_conversations WHERE owner_id=?
                    AND json_extract(payload, '$.project.project_id')=? LIMIT 1
                """, (actor.id, identifier)).fetchone()
            else:
                row = None
        if row:
            return
        raise RequestError(404, 'RESOURCE_NOT_FOUND', 'Resource is unavailable.')

    def activity_overview(self, limit=40):
        """Return diagnostic metadata only; never prompts, source or credential settings."""
        with closing(self.connect()) as db:
            db.execute('BEGIN')
            conversations = db.execute('SELECT count(*) FROM assistant_conversations').fetchone()[0]
            totals = db.execute('''
                SELECT count(*),
                    coalesce(sum(json_extract(event.value, '$.error_code') IS NOT NULL), 0),
                    avg(json_extract(event.value, '$.elapsed_ms'))
                FROM assistant_conversations, json_each(payload, '$.routes') AS event
            ''').fetchone()
            rows = db.execute('''
                SELECT saved.id, event.value FROM assistant_conversations AS saved,
                    json_each(saved.payload, '$.routes') AS event
                ORDER BY json_extract(event.value, '$.at') DESC, event.key DESC LIMIT ?
            ''', (limit,)).fetchall()
        allowed = ('at', 'action', 'source', 'elapsed_ms', 'run_id', 'error_code', 'warning_code', 'trace_id')
        events = []
        for identifier, value in rows:
            route = json.loads(value)
            events.append({'conversation_id': identifier, **{key: route[key] for key in allowed if key in route}})
        return {'summary': {'conversations': conversations, 'decisions': totals[0], 'errors': totals[1],
                            'average_route_ms': round(totals[2], 2) if totals[2] is not None else None},
                'events': events}

    def replay(self, identifier, key, body):
        if not key:
            return None
        with closing(self.connect()) as db:
            self._read(db, identifier)
            row = db.execute('SELECT request_hash,response FROM assistant_commands WHERE scope=? AND key=?',
                             ('message:' + identifier, key)).fetchone()
        if row and row[0] != digest(body):
            raise RequestError(409, 'IDEMPOTENCY_CONFLICT', 'This key was used for another message.')
        return json.loads(row[1]) if row and row[1] else None

    def create(self, payload, key, seed=None):
        request_hash = digest(payload)
        actor = current_actor.get()
        scope = 'create:' + actor.id if actor.id else 'create'
        with closing(self.connect('create:' + scope + ':' + (key or uuid.uuid4().hex))) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if key:
                row = db.execute("SELECT request_hash,conversation_id FROM assistant_commands WHERE scope=? AND key=?", (scope, key)).fetchone()
                if row:
                    if row[0] != request_hash:
                        raise RequestError(409, 'IDEMPOTENCY_CONFLICT', 'This key was used for another conversation.')
                    return self._read(db, row[1]), False
            identifier = uuid.uuid4().hex
            state = {'conversation_id': identifier, 'version': 1, 'messages': [], 'runs': [], 'code_head': None,
                     'active_run_id': None, 'run_cursor': 0, 'routes': [], 'project': None, 'pending': None,
                     'created_at': datetime.now(timezone.utc).isoformat()}
            state.update(seed or {})
            db.execute('INSERT INTO assistant_conversations(id,version,payload,owner_id) VALUES(?,?,?,?)',
                       (identifier, 1, json.dumps(state), actor.id))
            if key:
                db.execute('INSERT INTO assistant_commands VALUES(?,?,?,?,NULL)', (scope, key, request_hash, identifier))
            return state, True

    def claim(self, identifier, expected_version, body, key):
        scope, request_hash = 'message:' + identifier, digest(body)
        key = key or uuid.uuid4().hex
        with closing(self.connect('conversation:' + identifier)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            self._read(db, identifier)
            row = db.execute('SELECT request_hash,response FROM assistant_commands WHERE scope=? AND key=?', (scope, key)).fetchone()
            if row:
                if row[0] != request_hash:
                    raise RequestError(409, 'IDEMPOTENCY_CONFLICT', 'This key was used for another message.')
                if row[1]:
                    return json.loads(row[1]), None
                raise RequestError(409, 'TURN_IN_PROGRESS', 'This message is still being processed.')
            state = self._read(db, identifier)
            if state['version'] != expected_version:
                raise RequestError(409, 'STALE_CONVERSATION', 'The conversation changed; reload before sending.')
            pending = state.get('pending')
            if pending and pending['expires_at'] > datetime.now(timezone.utc).isoformat():
                raise RequestError(409, 'TURN_IN_PROGRESS', 'Wait for the current message to finish.')
            if pending:
                # Do not silently retry an external call whose outcome may be unknown.
                raise RequestError(409, 'TURN_INTERRUPTED', 'The previous message was interrupted; start a new conversation.')
            token = uuid.uuid4().hex
            state['pending'] = {'token': token, 'key': key, 'expires_at': (datetime.now(timezone.utc) + timedelta(minutes=3)).isoformat()}
            state['messages'].append({'role': 'user', 'text': body['text'], 'context': body.get('context', []),
                                      **forms.answered(body.get('answers'), state.get('draft') or {})})
            state['version'] += 1
            self._save(db, state, touch=True)
            db.execute('INSERT INTO assistant_commands VALUES(?,?,?,?,NULL)', (scope, key, request_hash, identifier))
            return state, token

    def finish(self, identifier, token, changes, messages, route):
        with closing(self.connect('conversation:' + identifier)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            state = self._read(db, identifier)
            if not state.get('pending') or state['pending']['token'] != token:
                raise RequestError(409, 'STALE_CONVERSATION', 'Message ownership changed.')
            key = state['pending']['key']
            state.update(changes)
            state['pending'] = None
            state['messages'].extend(messages)
            state['routes'].append(route)
            state['version'] += 1
            self._save(db, state, touch=True)
            db.execute('UPDATE assistant_commands SET response=? WHERE scope=? AND key=?',
                       (json.dumps(state, ensure_ascii=False), 'message:' + identifier, key))
            return state

    def prepare_generation(self, identifier, token, text, command_key):
        """Commit intent before crossing the process boundary; never persist credentials."""
        with closing(self.connect('conversation:' + identifier)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            state = self._read(db, identifier)
            if not state.get('pending') or state['pending']['token'] != token:
                raise RequestError(409, 'STALE_CONVERSATION', 'Message ownership changed.')
            receipt = {'action': 'generate', 'status': 'prepared', 'key': command_key,
                       'request_sha256': digest(text), 'turn_token': token,
                       'message_key': state['pending']['key']}
            state['action_receipt'] = receipt
            self._save(db, state)
            return receipt

    def save_turn_budget(self, identifier, token, budget):
        with closing(self.connect('conversation:' + identifier)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            state = self._read(db, identifier)
            if not state.get('pending') or state['pending']['token'] != token:
                raise RequestError(409, 'STALE_CONVERSATION', 'Message ownership changed.')
            state['execution_budget'] = budget
            self._save(db, state)

    def recover_generation(self, identifier, expected, accepted):
        """Attach an independently read receipt, fenced by its original command identity."""
        with closing(self.connect('conversation:' + identifier)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            state = self._read(db, identifier)
            receipt = state.get('action_receipt') or {}
            if receipt.get('key') != expected['key'] or receipt.get('status') not in {'prepared', 'unverified'}:
                return state
            pending = state.get('pending')
            if pending and pending['token'] != receipt['turn_token']:
                return state
            if accepted['request_sha256'] != receipt['request_sha256']:
                raise RequestError(502, 'ENGINE_RESPONSE_INVALID', 'Generation receipt does not match this request.')
            run_id = accepted['run_id']
            state.update(active_run_id=run_id, run_cursor=1, pending=None, draft=None)
            if run_id not in state['runs']:
                state['runs'].append(run_id)
            state['action_receipt'] = {**receipt, 'status': 'accepted', 'run_id': run_id, 'recovered': True}
            state['routes'].append({'at': datetime.now(timezone.utc).isoformat(), 'action': 'generate',
                                    'source': 'receipt-recovery', 'elapsed_ms': 0, 'run_id': run_id})
            state['version'] += 1
            self._save(db, state)
            db.execute('UPDATE assistant_commands SET response=? WHERE scope=? AND key=?',
                       (json.dumps(state, ensure_ascii=False), 'message:' + identifier, receipt['message_key']))
            return state

    def sync(self, identifier, run_id, cursor, messages, run=None):
        with closing(self.connect('conversation:' + identifier)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            state = self._read(db, identifier)
            if state.get('pending') or state['active_run_id'] != run_id or state['run_cursor'] > cursor:
                return state
            changed = state['run_cursor'] < cursor
            cached = state.get('last_run')
            cache_changed = run is not None and (not cached or cached.get('run_id') != run_id
                                                 or cached.get('run_version', 0) < run.get('run_version', 0))
            if changed:
                appended = messages[state['run_cursor']:cursor]
                record = state.get('brief', {}).get('intake', {}).get('steps')
                if record and appended and appended[-1]['role'] == 'assistant':
                    from .steps import engine_reply
                    appended[-1] = engine_reply(record, appended[-1], state['messages'], state['brief']['language'] == 'vi')
                state['messages'].extend(appended)
                state['run_cursor'] = cursor
                state['version'] += 1
            if cache_changed:
                state['last_run'] = run
            if (changed or cache_changed) and run and run['status'] == 'SUCCEEDED' and state['routes']:
                # An asynchronous run finishes after the generation route was saved.
                from .topics import suggest
                picks = suggest(state, run, state.get('brief', {}).get('language') == 'vi')
                state['routes'][-1].setdefault('scores', {})['chips'] = {
                    row['group'] + '.' + row['id']: row['parts'] for row in picks}
            if changed or cache_changed:
                self._save(db, state, touch=changed and bool(appended))
            return state
