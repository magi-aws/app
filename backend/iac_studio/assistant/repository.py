"""Conversation persistence with optimistic versions, idempotency and bounded turn leases."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import uuid

from ..contracts import RequestError


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class ConversationRepository:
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

    def connect(self):
        return sqlite3.connect(self.path, timeout=15)

    def _read(self, db, identifier):
        row = db.execute('SELECT payload FROM assistant_conversations WHERE id=?', (identifier,)).fetchone()
        if not row:
            raise RequestError(404, 'CONVERSATION_NOT_FOUND', 'Conversation is unavailable.')
        return json.loads(row[0])

    def _save(self, db, state):
        db.execute('UPDATE assistant_conversations SET version=?,payload=? WHERE id=?',
                   (state['version'], json.dumps(state, ensure_ascii=False), state['conversation_id']))

    def get(self, identifier):
        with closing(self.connect()) as db:
            return self._read(db, identifier)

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
        allowed = ('at', 'action', 'source', 'elapsed_ms', 'run_id', 'error_code', 'warning_code')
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
            row = db.execute('SELECT request_hash,response FROM assistant_commands WHERE scope=? AND key=?',
                             ('message:' + identifier, key)).fetchone()
        if row and row[0] != digest(body):
            raise RequestError(409, 'IDEMPOTENCY_CONFLICT', 'This key was used for another message.')
        return json.loads(row[1]) if row and row[1] else None

    def create(self, payload, key, seed=None):
        request_hash = digest(payload)
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if key:
                row = db.execute("SELECT request_hash,conversation_id FROM assistant_commands WHERE scope='create' AND key=?", (key,)).fetchone()
                if row:
                    if row[0] != request_hash:
                        raise RequestError(409, 'IDEMPOTENCY_CONFLICT', 'This key was used for another conversation.')
                    return self._read(db, row[1]), False
            identifier = uuid.uuid4().hex
            state = {'conversation_id': identifier, 'version': 1, 'messages': [], 'runs': [],
                     'active_run_id': None, 'run_cursor': 0, 'routes': [], 'project': None, 'pending': None,
                     'created_at': datetime.now(timezone.utc).isoformat()}
            state.update(seed or {})
            db.execute('INSERT INTO assistant_conversations VALUES(?,?,?)', (identifier, 1, json.dumps(state)))
            if key:
                db.execute('INSERT INTO assistant_commands VALUES(?,?,?,?,NULL)', ('create', key, request_hash, identifier))
            return state, True

    def claim(self, identifier, expected_version, body, key):
        scope, request_hash = 'message:' + identifier, digest(body)
        key = key or uuid.uuid4().hex
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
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
            state['messages'].append({'role': 'user', 'text': body['text'], 'context': body.get('context', [])})
            state['version'] += 1
            self._save(db, state)
            db.execute('INSERT INTO assistant_commands VALUES(?,?,?,?,NULL)', (scope, key, request_hash, identifier))
            return state, token

    def finish(self, identifier, token, changes, messages, route):
        with closing(self.connect()) as db, db:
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
            self._save(db, state)
            db.execute('UPDATE assistant_commands SET response=? WHERE scope=? AND key=?',
                       (json.dumps(state, ensure_ascii=False), 'message:' + identifier, key))
            return state

    def sync(self, identifier, run_id, cursor, messages, run=None):
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            state = self._read(db, identifier)
            if state.get('pending') or state['active_run_id'] != run_id or state['run_cursor'] > cursor:
                return state
            changed = state['run_cursor'] < cursor
            cached = state.get('last_run')
            cache_changed = run is not None and (not cached or cached.get('run_id') != run_id
                                                 or cached.get('run_version', 0) < run.get('run_version', 0))
            if changed:
                state['messages'].extend(messages[state['run_cursor']:cursor])
                state['run_cursor'] = cursor
                state['version'] += 1
            if cache_changed:
                state['last_run'] = run
            if changed or cache_changed:
                self._save(db, state)
            return state
