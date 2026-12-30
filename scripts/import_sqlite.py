"""Offline copy to two pre-migrated schemas in one PostgreSQL transaction."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3

import psycopg

# The order includes all primary keys. Keep conversation ordering and cost IDs.
TABLES = {
    "magi_app.assistant_conversations": "sequence,id,version,payload,owner_id",
    "magi_app.assistant_commands": "scope,key,request_hash,conversation_id,response",
    "magi_app.assistant_plan_calls": "day,person,calls",
    "magi_app.user_memory": "owner_id,version,payload",
    "magi_engine.runs": "id,payload",
    "magi_engine.idempotency": "scope,key,body_sha,response",
    "magi_engine.run_execution": "run_id,job,owner,lease_until,payload",
    "magi_engine.run_trace_links": "run_id,job,payload",
    "magi_engine.projects": "id,owner,name,latest_revision,created_at",
    "magi_engine.project_revisions": "project_id,number,content_hash,created_at,payload",
    "magi_engine.project_commands": "scope,key,digest,response",
    "magi_engine.monthly_cost_estimates": "id,run_id,source_sha256,request_key,request_hash,result",
    "magi_engine.deployments": "id,run_id,payload",
}
IDENTITIES = {"magi_app.assistant_conversations": "sequence", "magi_engine.monthly_cost_estimates": "id"}


def fingerprint(rows):
    digest = hashlib.sha256()
    count = 0
    for row in rows:
        digest.update((json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode())
        count += 1
    return count, digest.hexdigest()


def transfer(path, dsn, apply=None):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as source, psycopg.connect(dsn) as db:
        source.execute("PRAGMA query_only=ON")
        source.execute("BEGIN")
        tables = {row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"assistant_conversations", "runs"} <= tables:
            raise ValueError("Expected a combined MAGI SQLite snapshot.")
        if apply:
            db.execute("LOCK TABLE " + ", ".join(TABLES) + " IN ACCESS EXCLUSIVE MODE NOWAIT")
        else:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        plan = {}
        for table, columns in TABLES.items():
            name = table.split(".")[1]
            if name not in tables and name not in ("deployments", "assistant_plan_calls"):
                raise ValueError("Incomplete SQLite snapshot.")
            order = "1,2" if name in ("assistant_commands", "assistant_plan_calls", "idempotency", "run_trace_links",
                                     "project_revisions", "project_commands") else "1"
            source_query = f"SELECT {columns.replace('sequence,', 'rowid,')} FROM {name} ORDER BY {order}"
            keys = columns.split(",")[:len(order.split(","))]
            # Match SQLite's binary text order independently of the RDS locale.
            target_order = ",".join(key if key in ("sequence", "number", "job") or
                                    (key == "id" and table in IDENTITIES) else f'{key} COLLATE "C"' for key in keys)
            target_query = f"SELECT {columns} FROM {table} ORDER BY {target_order}"
            expected = fingerprint(source.execute(source_query) if name in tables else [])
            current = fingerprint(db.execute(target_query))
            plan[table] = expected
            if current != expected:
                if current[0]:
                    raise ValueError("Target differs. Refusing to merge or overwrite.")
                if apply:
                    with db.cursor().copy(f"COPY {table} ({columns}) FROM STDIN") as copy:
                        for row in source.execute(source_query):
                            copy.write_row(row)
                    if table in IDENTITIES:
                        key = IDENTITIES[table]
                        start = db.execute(f"SELECT max({key}) + 1 FROM {table}").fetchone()[0]
                        db.execute(f"ALTER SEQUENCE {table}_{key}_seq RESTART WITH {int(start)}")
                    current = fingerprint(db.execute(target_query))
                    if current != expected:
                        raise ValueError("Copy verification failed.")
            print(table, "source", *expected, "target", *current)
        token = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
        if apply and token != apply:
            raise ValueError("Source changed since dry run.")
    print("Verified" if apply else "Dry run. To copy, repeat with --apply", token)
    return token


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--apply", metavar="DRY_RUN_SHA256")
    args = parser.parse_args()
    try:
        transfer(args.source, os.environ["IAC_MIGRATION_DATABASE_URL"], args.apply)
    except (psycopg.Error, sqlite3.Error, KeyError, OSError, ValueError):
        parser.error("Check snapshot, dry-run hash, database access and empty or identical target. No changes committed.")
