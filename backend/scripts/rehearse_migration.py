"""Rehearse a migration on a copy of real data, before production does it.

Production runs ``alembic upgrade head`` alone at boot, with nobody to watch it
(no shell, no database access: docs/41). This script plays the same upgrade on a
THROWAWAY copy and says what it changed, so the first run on real data is not the
production one.

Usage, from backend/:

    # 1. a throwaway PostgreSQL, loaded with a copy (never point at the real base)
    docker run -d --name tfu-rehearsal-pg -p 55432:5432 -e POSTGRES_USER=pg \
        -e POSTGRES_PASSWORD=pg -e POSTGRES_DB=pg postgres:16-alpine
    docker exec teamfollowup-db-1 pg_dump -U tribe -d tribe --no-owner --no-acl \
        | docker exec -i tfu-rehearsal-pg psql -q -U pg -d pg
    # 2. the rehearsal
    python scripts/rehearse_migration.py postgresql+psycopg2://pg:pg@localhost:55432/pg

It prints the row counts before and after, then re-opens every submitted report
"as of" its own instant in HTML and PPTX, which is where an old JSON shape meets
the new code. Exit status 1 on any failure.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("DISABLE_SCHEDULER", "1")

from sqlalchemy import create_engine, inspect, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

TABLES = ("tribes", "squads", "users", "initiatives", "roadmap_items", "otds",
          "quarter_progress", "objectives", "report_snapshots", "export_templates",
          "report_baselines")


def counts(engine) -> dict[str, int | None]:
    names = set(inspect(engine).get_table_names())
    out = {}
    with engine.connect() as c:
        for t in TABLES:
            out[t] = c.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar() if t in names else None
        out["revision"] = c.execute(text("SELECT version_num FROM alembic_version")).scalar()
    return out


def upgrade(url: str) -> None:
    from alembic import command
    from alembic.config import Config
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.cmd_opts = type("Opts", (), {"x": [f"url={url}"]})()
    command.upgrade(cfg, "head")


def reopen_submissions(engine) -> list[str]:
    """Every submitted report, as a document of its own instant."""
    from app import report as report_mod
    from app.models import ReportSnapshot, Squad, User
    from app.reportasof import freeze_report_data
    from app.reportpptx import render_pptx

    failures = []
    with Session(engine) as db:
        admin = db.query(User).filter(User.role == "admin").first()
        for snap in db.query(ReportSnapshot).order_by(ReportSnapshot.id):
            squad = db.get(Squad, snap.squad_id)
            year = (snap.payload or {}).get("year") or snap.submitted_at.year
            try:
                data = report_mod.build_report_data(db, squad.tribe_id, year, 7, viewer=admin,
                                                    lang="fr")
                data = freeze_report_data(db, data, snap.submitted_at)
                report_mod.render_html(data)
                render_pptx(data)
                print(f"  ok   submission {snap.id} ({squad.name}, {snap.submitted_at:%Y-%m-%d})")
            except Exception as exc:  # noqa: BLE001 - report every one, then fail
                failures.append(f"submission {snap.id}: {type(exc).__name__}: {exc}")
                print(f"  FAIL submission {snap.id}: {type(exc).__name__}: {exc}")
    return failures


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    url = sys.argv[1]
    engine = create_engine(url)
    before = counts(engine)
    upgrade(url)
    engine.dispose()
    engine = create_engine(url)
    after = counts(engine)
    print(f"{'table':<20}{'before':>10}{'after':>10}")
    for k in before:
        print(f"{k:<20}{str(before[k]):>10}{str(after[k]):>10}")
    print("submitted reports, re-opened as of their date:")
    failures = reopen_submissions(engine)
    if failures:
        print(f"{len(failures)} failure(s)")
        return 1
    print("rehearsal ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
