"""Run once with a separate schema owner, never with the application task role."""
import os

from .assistant.postgres import PostgresConversationRepository
from .memory import UserMemory


def main():
    dsn = os.environ["IAC_MIGRATION_DATABASE_URL"]
    UserMemory(PostgresConversationRepository(dsn, initialize_schema=True, require_tls=True))


if __name__ == "__main__":
    main()
