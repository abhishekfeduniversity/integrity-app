"""Start a local PostgreSQL 16 + pgvector server for development (no Docker required).

Uses the `pgserver` package, which bundles PostgreSQL and pgvector binaries. The server listens on a
Unix socket inside backend/.pgdata and keeps running after this script exits.

    python scripts/dev_db.py          # start (idempotent) and print DATABASE_URL
    python scripts/dev_db.py --stop   # stop the server
"""

import sys
from pathlib import Path

import pgserver

DATA_DIR = Path(__file__).resolve().parent.parent / ".pgdata"
DATABASES = ("feduni_integrity", "feduni_integrity_test")


def main() -> None:
    server = pgserver.get_server(DATA_DIR, cleanup_mode=None)
    if "--stop" in sys.argv:
        server.cleanup()
        print("Stopped local PostgreSQL.")
        return
    existing = server.psql("SELECT datname FROM pg_database;")
    for name in DATABASES:
        if name not in existing:
            server.psql(f"CREATE DATABASE {name};")
    for name in DATABASES:
        server.psql(f"\\c {name}\nCREATE EXTENSION IF NOT EXISTS vector;")
    print(f"DATABASE_URL=postgresql+psycopg://postgres@/{DATABASES[0]}?host={DATA_DIR}")
    print(f"TEST_DATABASE_URL=postgresql+psycopg://postgres@/{DATABASES[1]}?host={DATA_DIR}")


if __name__ == "__main__":
    main()
