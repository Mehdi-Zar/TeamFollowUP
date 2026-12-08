"""The Alembic migrations, run for real on PostgreSQL.

The rest of the suite builds its schema with ``Base.metadata.create_all`` on
SQLite, so it never runs a migration: a data migration (docs/41 moves every
milestone theme into an initiative, freezes the OTDs) would ship untested. These
tests run the migrations on a throwaway PostgreSQL named by ``TEST_PG_URL``
(CI provides one, see .github/workflows/ci.yml; locally:
``docker run -d -p 55432:5432 -e POSTGRES_PASSWORD=pg -e POSTGRES_USER=pg
-e POSTGRES_DB=pg postgres:16-alpine`` then
``TEST_PG_URL=postgresql+psycopg2://pg:pg@localhost:55432/pg``). Without it they
are skipped.

Each test gets its own fresh database, so they can stop at any revision, insert
rows shaped like that revision, and carry on to ``head``.
"""
import os
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

PG_URL = os.environ.get("TEST_PG_URL")
pytestmark = pytest.mark.skipif(not PG_URL, reason="TEST_PG_URL not set (no PostgreSQL)")

BACKEND = Path(__file__).resolve().parent.parent


def _alembic_config(url: str):
    from alembic.config import Config
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.cmd_opts = type("Opts", (), {"x": [f"url={url}"]})()
    return cfg


@pytest.fixture
def pg():
    """A brand-new empty database on the test server, dropped afterwards."""
    name = "mig_" + uuid.uuid4().hex[:10]
    admin = create_engine(PG_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = PG_URL.rsplit("/", 1)[0] + "/" + name
    engine = create_engine(url)
    try:
        yield url, engine
    finally:
        engine.dispose()
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def migrate(url: str, revision: str = "head") -> None:
    from alembic import command
    command.upgrade(_alembic_config(url), revision)


def test_the_migrations_build_the_schema_the_models_describe(pg):
    """``alembic upgrade head`` from nothing gives the tables, columns and
    nullability the models declare. A model changed without its migration (or the
    other way round) fails here instead of in production."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from app import models  # noqa: F401  (register the tables)
    from app.database import Base

    url, engine = pg
    migrate(url)
    with engine.connect() as c:
        diff = compare_metadata(MigrationContext.configure(c), Base.metadata)
    # Only what changes the data: missing or extra tables and columns, and
    # nullability. Index names, server defaults and type spellings differ between
    # hand-written migrations and the models without changing any row.
    def kept(d):
        op = d[0] if isinstance(d, tuple) else d[0][0]
        return op in ("add_table", "remove_table", "add_column", "remove_column",
                      "modify_nullable")
    flat = [d for d in diff if kept(d)]
    drift = {(d[0][2], d[0][3]) for d in flat if not isinstance(d, tuple)
             and d[0][0] == "modify_nullable"}
    others = [d for d in flat if isinstance(d, tuple) or d[0][0] != "modify_nullable"]
    assert others == [], others
    # Known drift, older than this test: these columns are NOT NULL in the models
    # and nullable in the database. Harmless (the models always fill them), and
    # listed so that a NEW one fails.
    assert drift <= KNOWN_NULLABLE_DRIFT, drift - KNOWN_NULLABLE_DRIFT


KNOWN_NULLABLE_DRIFT = {
    ("cs_billing_lines", "created_at"), ("cs_expenses", "created_at"),
    ("remote_days", "created_at"), ("remote_patterns", "updated_at"),
    ("steerco_contributors", "created_at"), ("steerco_leaders", "created_at"),
}
