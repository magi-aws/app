"""Provision the two local schemas. Run as the database owner, never in a web process."""
import os
from pathlib import Path
import secrets

import psycopg
from psycopg import sql

from iac_agent.migrate import migrate
from iac_studio.assistant.postgres import PostgresConversationRepository
from iac_studio.memory import UserMemory
from iac_studio.support import Support

APP = "magi_app"
ENGINE = "magi_engine"


def setup(dsn, passwords, prefix="magi"):
    with psycopg.connect(dsn) as db:
        for schema in (APP, ENGINE):
            db.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
    repository = PostgresConversationRepository(psycopg.conninfo.make_conninfo(dsn, options="-csearch_path=" + APP))
    UserMemory(repository)
    Support(repository)
    migrate(psycopg.conninfo.make_conninfo(dsn, options="-csearch_path=" + ENGINE), require_tls=False)
    settings = {}
    with psycopg.connect(dsn) as db:
        for schema, name, grants in [
            (APP, "IAC_CONVERSATION_DATABASE_URL", [
                "GRANT DELETE ON assistant_conversations, assistant_commands, assistant_plan_calls TO {}",
                "GRANT SELECT, INSERT, UPDATE ON assistant_conversations, assistant_commands, assistant_plan_calls, user_memory TO {}",
                "GRANT SELECT, INSERT, UPDATE ON support_feedback, support_notifications TO {}",
                "GRANT SELECT, INSERT ON support_reads, support_commands TO {}",
            ]),
            (ENGINE, "IAC_ENGINE_DATABASE_URL", [
                "GRANT DELETE ON runs, idempotency, run_trace_links, run_execution, monthly_cost_estimates TO {}",
                "GRANT SELECT ON engine_schema TO {}",
                "GRANT SELECT, INSERT ON idempotency, project_commands, project_revisions, monthly_cost_estimates TO {}",
                "GRANT SELECT, INSERT, UPDATE ON runs, run_trace_links, run_execution, projects, deployments TO {}",
            ]),
        ]:
            user = prefix + "_" + schema.removeprefix("magi_")
            role = sql.Identifier(user)
            namespace = sql.Identifier(schema)
            password = passwords[schema]
            if not db.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (user,)).fetchone():
                verifier = db.pgconn.encrypt_password(password.encode(), user.encode(), b"scram-sha-256")
                db.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(role, sql.Literal(verifier.decode())))
            db.execute(sql.SQL("ALTER ROLE {} IN DATABASE {} SET search_path TO {}").format(
                role, sql.Identifier(db.info.dbname), namespace))
            db.execute(sql.SQL("SET LOCAL search_path TO {}").format(namespace))
            db.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(namespace, role))
            for grant in grants:
                db.execute(sql.SQL(grant).format(role))
            settings[name] = psycopg.conninfo.make_conninfo(dsn, user=user, password=password)
    return settings


def private(path, value):
    if not path.exists():
        with open(path, "x", opener=lambda p, flags: os.open(p, flags, 0o600)) as file:
            file.write(value + "\n")
    if path.is_symlink() or path.stat().st_mode & 0o777 != 0o600:
        raise ValueError("Database credentials require mode 600.")
    return path.read_text().strip()


def main():
    if os.getenv("IAC_ENVIRONMENT", "local") != "local":
        raise ValueError("Local setup only.")
    if os.getenv("IAC_MIGRATION_DATABASE_URL"):
        setup(os.environ["IAC_MIGRATION_DATABASE_URL"], {APP: os.environ["APP_PASSWORD"], ENGINE: os.environ["ENGINE_PASSWORD"]})
        return
    infra = Path(__file__).resolve().parents[2] / "infra"
    password = (infra / ".env.pg-password").read_text().strip()
    dsn = psycopg.conninfo.make_conninfo(host="127.0.0.1", port=os.getenv("POSTGRES_PORT", "55433"),
                                        dbname="magi", user="magi", password=password)
    passwords = {key: private(infra / (".env." + key), secrets.token_hex(32)) for key in (APP, ENGINE)}
    setup(dsn, passwords)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit("Local database setup failed. Check credentials, file permissions and database.") from None
