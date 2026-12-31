"""Run once with a separate schema owner, never with the application task role."""
import os

from .assistant.postgres import PostgresConversationRepository
from .memory import UserMemory
from .support import Support


def main():
    dsn = os.environ["IAC_MIGRATION_DATABASE_URL"]
    repository = PostgresConversationRepository(dsn, initialize_schema=True, require_tls=True)
    UserMemory(repository)
    Support(repository)


if __name__ == "__main__":
    main()
