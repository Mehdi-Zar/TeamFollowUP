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


def test_0059_moves_the_former_model_without_losing_anything(pg):
    """docs/41: a database at 0058 holding every shape the former model allowed
    (themes, an initiative of its own, a jalon with neither, a management OTD over
    two squads, a squad OTD, an OTD with no jalon, a quarter comment, a frozen
    submission, a Studio template, a change baseline) comes out at head with each
    piece where the plan says."""
    import json

    url, engine = pg
    migrate(url, "0058_cs_finance")

    def one(c, sql, **kw):
        return c.execute(text(sql), kw).scalar()

    with engine.begin() as c:
        t = one(c, "INSERT INTO tribes (name, created_at) VALUES ('T', now()) RETURNING id")
        a = one(c, "INSERT INTO squads (name, tribe_id, squad_type) VALUES ('A', :t, 'transverse') RETURNING id", t=t)
        b = one(c, "INSERT INTO squads (name, tribe_id) VALUES ('B', :t) RETURNING id", t=t)
        own = one(c, "INSERT INTO initiatives (tribe_id, year, title, squad_id, owner) "
                     "VALUES (:t, 2026, 'Portail self-service unifie pour les equipes produit', :a, 'X') "
                     "RETURNING id", t=t, a=a)

        def jalon(squad, q, title, theme=None, init=None):
            return one(c, "INSERT INTO roadmap_items (squad_id, year, quarter, title, theme, initiative_id) "
                          "VALUES (:s, 2026, :q, :ti, :th, :i) RETURNING id",
                       s=squad, q=q, ti=title, th=theme, i=init)
        j1 = jalon(a, 1, "Coeur reseau", theme="Réseau")
        j2 = jalon(b, 2, "Bord reseau", theme=" reseau ")
        j3 = jalon(a, 3, "Portail", init=own)
        j4 = jalon(b, 4, "Sans rien")
        o1 = one(c, "INSERT INTO otds (tribe_id, year, title, committed_date) "
                    "VALUES (:t, 2026, 'Reseau ouvert', '2026-06-30') RETURNING id", t=t)
        o2 = one(c, "INSERT INTO otds (tribe_id, year, title, scope, squad_id, committed_date) "
                    "VALUES (:t, 2026, 'Portail livre', 'squad', :a, '2026-09-30') RETURNING id", t=t, a=a)
        one(c, "INSERT INTO otds (tribe_id, year, title, squad_id, committed_date) "
               "VALUES (:t, 2026, 'Sans jalon', :b, '2026-12-31') RETURNING id", t=t, b=b)
        c.execute(text("UPDATE roadmap_items SET otd_id = :o WHERE id IN (:j1, :j2)"), {"o": o1, "j1": j1, "j2": j2})
        c.execute(text("UPDATE roadmap_items SET squad_otd_id = :o WHERE id = :j"), {"o": o2, "j": j3})
        c.execute(text("INSERT INTO quarter_progress (squad_id, year, quarter, progress_pct, comment, not_applicable) "
                       "VALUES (:a, 2026, 1, 40, 'Un commentaire', false)"), {"a": a})
        payload = {"year": 2026, "roadmap_items": [{"id": j1, "title": "Coeur reseau", "quarter": 1,
                                                    "theme": "Réseau", "otd_id": o1}],
                   "otds": [{"id": o1, "title": "Reseau ouvert", "status": "late"}]}
        c.execute(text("INSERT INTO report_snapshots (squad_id, submitted_at, payload, cycle_label) "
                       "VALUES (:a, now(), CAST(:p AS JSON), '2026-W10')"), {"a": a, "p": json.dumps(payload)})
        draft = {"sections": [{"type": "squad", "blocks": {"timeline": {"params": {"show_otds": False}}}},
                              {"type": "initiatives", "params": {"columns": ["owner", "deadline"]}}]}
        c.execute(text("INSERT INTO export_templates (name, doc_kind, draft, draft_locks, created_at, updated_at) "
                       "VALUES ('M', 'dashboard', CAST(:d AS JSON), CAST('{}' AS JSON), now(), now())"),
                  {"d": json.dumps(draft)})
        c.execute(text("INSERT INTO report_baselines (scope_key, signature) VALUES ('k', CAST(:s AS JSON))"),
                  {"s": json.dumps({str(a): {"name": "A", "otds": {"Reseau ouvert": "late"}, "km": 1}})})

    migrate(url)

    with engine.connect() as c:
        inits = {r.id: r for r in c.execute(text("SELECT * FROM initiatives")).all()}
        tag_of = {r.id: inits[r.initiative_id].tag
                  for r in c.execute(text("SELECT id, initiative_id FROM roadmap_items")).all()}
        # Every jalon in an initiative: the theme (folded) makes one, its own stays.
        assert tag_of[j1] == tag_of[j2] == "Réseau"
        assert tag_of[j3] == inits[own].tag and inits[own].tag.startswith("Portail")
        assert len(inits[own].tag) <= 40
        assert tag_of[j4] == "A classer"
        assert all(i.needs_review for i in inits.values())
        assert len({i.tag.lower() for i in inits.values()}) == len(inits)
        # The OTDs, frozen: the one over two squads is now one per squad.
        otds = c.execute(text("SELECT * FROM otds ORDER BY id")).mappings().all()
        assert len(otds) == 4 and all(o["frozen"] for o in otds)
        by_title: dict = {}
        for o in otds:
            by_title.setdefault(o["title"], []).append(o)
        assert sorted(o["squad_id"] for o in by_title["Reseau ouvert"]) == sorted([a, b])
        assert by_title["Portail livre"][0]["frozen_snapshot"]["scope"] == "squad"
        assert by_title["Sans jalon"][0]["squad_id"] == b
        snap = by_title["Reseau ouvert"][0]["frozen_snapshot"]
        assert {j["title"] for j in snap["jalons"]} == {"Coeur reseau", "Bord reseau"}
        # The former columns and table are gone.
        cols = {(r.table_name, r.column_name) for r in c.execute(text(
            "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'public'")).all()}
        for gone in [("roadmap_items", "theme"), ("roadmap_items", "otd_id"), ("roadmap_items", "squad_otd_id"),
                     ("squads", "squad_type"), ("quarter_progress", "comment"), ("otds", "scope"),
                     ("initiatives", "owner"), ("initiatives", "squad_id")]:
            assert gone not in cols, gone
        assert not any(t == "objectives" for t, _ in cols)
        # A frozen submission is never rewritten; the app reads it through frozen.py.
        kept = c.execute(text("SELECT payload FROM report_snapshots")).scalar()
        assert kept == payload
        from app.frozen import public_payload
        pub = public_payload(kept)
        assert "otds" not in pub and pub["roadmap_items"][0]["initiative_tag"] == "Réseau"
        assert "otd_id" not in pub["roadmap_items"][0]
        # Studio templates and change baselines lose the OTD.
        d = c.execute(text("SELECT draft FROM export_templates")).scalar()
        assert "show_otds" not in json.dumps(d)
        assert d["sections"][1]["params"]["columns"] == ["jalons", "progress"]
        sig = c.execute(text("SELECT signature FROM report_baselines")).scalar()
        assert "otds" not in sig[str(a)] and sig[str(a)]["km"] == 1
