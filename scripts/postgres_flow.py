"""Run the offline browser flow with separate logins, then restore and compare every table."""
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import subprocess
import uuid

import psycopg
from psycopg import sql

from import_sqlite import TABLES, fingerprint
from postgres_setup import APP, ENGINE, setup


@contextmanager
def disposable(server):
    name = "flow_" + uuid.uuid4().hex
    with psycopg.connect(server, autocommit=True) as db:
        assert db.info.server_version // 10000 == 17
        db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            yield psycopg.conninfo.make_conninfo(server, dbname=name), name
        finally:
            db.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
            for suffix in ("_app", "_engine"):
                db.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(name + suffix)))


def pg_env(dsn):
    options = psycopg.conninfo.conninfo_to_dict(dsn)
    database = options.pop("dbname")
    return {**os.environ, "PGDATABASE": database, **{"PG" + key.upper(): value for key, value in options.items()}}


def hashes(dsn):
    with psycopg.connect(dsn) as db:
        return {table: fingerprint(db.execute(f"SELECT {columns} FROM {table} ORDER BY 1,2"))
                for table, columns in TABLES.items()}


def main():
    server = os.environ["IAC_TEST_POSTGRES_URL"]
    with disposable(server) as (source, prefix):
        settings = setup(source, {key: secrets.token_hex(32) for key in (APP, ENGINE)}, prefix)
        for key, dsn in settings.items():
            other = ENGINE if key == "IAC_CONVERSATION_DATABASE_URL" else APP
            with psycopg.connect(dsn) as db:
                assert db.execute("SELECT has_schema_privilege(current_schema,'create'), "
                                  "has_schema_privilege(%s,'usage')", (other,)).fetchone() == (False, False)
        environment = {**os.environ, **{"TEST_" + key: value for key, value in settings.items()}}
        command = ["node", "--test", "--test-concurrency=1", "tests/support/postgres-flow.mjs"]
        subprocess.run(command, cwd=Path(__file__).resolve().parents[1] / "frontend", env=environment, check=True)
        original = hashes(source)
        assert original["magi_engine.monthly_cost_estimates"][0] and original["magi_app.assistant_conversations"][0]
        backup = subprocess.check_output(["pg_dump", "-Fc", "--no-acl", "--no-owner"], env=pg_env(source))
        with disposable(os.getenv("IAC_TEST_RESTORE_URL", server)) as (destination, _):
            subprocess.run(["pg_restore", "--exit-on-error", "--no-owner", "--no-acl", "-d",
                            psycopg.conninfo.conninfo_to_dict(destination)["dbname"]],
                           input=backup, env=pg_env(destination), check=True)
            assert hashes(destination) == original
            print("PostgreSQL 17 pg_dump/pg_restore verified counts and SHA-256 for", len(original), "tables")


if __name__ == "__main__":
    main()
