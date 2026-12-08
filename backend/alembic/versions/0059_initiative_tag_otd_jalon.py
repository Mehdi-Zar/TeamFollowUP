"""Initiatives with a tag, every jalon in one, one OTD per jalon (docs/41, ADR 0026).

The model before: a jalon carried a free-text theme and up to three links
(initiative, management OTD, squad OTD); an OTD grouped several jalons; an
initiative belonged to one squad. The model after:

    Initiative (tribe, year, unique tag) 1-n Jalon (one squad) 0..1 OTD

What this migration does to the data, in order:

1. Every existing initiative gets a provisional tag (first words of its title,
   unique in its tribe and year) and is marked ``needs_review``.
2. Every (tribe, year, theme) of the jalons becomes an initiative whose tag and
   title are the theme, unless that tribe and year already has the tag; a jalon
   keeps the initiative it already had, else goes to its theme's; a jalon with
   neither goes to an "A classer" initiative. All marked ``needs_review``: the
   tribe leader renames and merges them from the Initiatives page.
3. Every existing OTD is FROZEN: its status is computed one last time with the
   former rules (frozen below, they must not follow the application code), and
   ``frozen_snapshot`` keeps its scope, jalons, squads and status. It is given to
   the squad that held it; an OTD spread over several squads is copied once per
   squad, so each squad leader sees it. Only a delivery can still be declared.
4. The former columns and the objectives table go; the confirmed shape gets its
   constraints (tag unique and mandatory, initiative mandatory on a jalon).
5. The OTD part of the mail baselines is emptied: the first mail after the
   upgrade would otherwise announce every OTD as gone, and name it.
6. The quarter comment goes; the quarter's "not concerned" flag stays.

PostgreSQL only (production and the migration tests, tests/test_migrations.py).

Revision ID: 0059_initiative_tag_otd_jalon
Revises: 0058_cs_finance
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import date, datetime, timezone

from alembic import op
import sqlalchemy as sa

revision = "0059_initiative_tag_otd_jalon"
down_revision = "0058_cs_finance"
branch_labels = None
depends_on = None

TAG_MAX = 40
UNSORTED = "A classer"


# ---- helpers (frozen copies: they must not follow the application code) -------

def _norm(text: str) -> str:
    """Case and accents folded, spaces collapsed: "Sécurité " and "securite" match."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text).strip().lower()


def _provisional_tag(title: str) -> str:
    """The first words of a title, cut on a word boundary at TAG_MAX characters."""
    words, out = (title or "").split(), ""
    for w in words:
        nxt = (out + " " + w).strip()
        if len(nxt) > TAG_MAX:
            break
        out = nxt
    return out or (title or "Initiative")[:TAG_MAX].strip() or "Initiative"


def _unique(tag: str, taken: set[str]) -> str:
    """``tag``, or ``tag 2``, ``tag 3``... the first one not taken (folded)."""
    base, n, cand = tag[:TAG_MAX].strip(), 1, tag[:TAG_MAX].strip()
    while _norm(cand) in taken:
        n += 1
        suffix = f" {n}"
        cand = base[:TAG_MAX - len(suffix)].rstrip() + suffix
    taken.add(_norm(cand))
    return cand


def _day(value) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).date()
    if isinstance(value, date):
        return value
    return datetime.fromisoformat(str(value)).date()


def _quarter_end(year: int, quarter: int) -> date:
    return date(year, 3 * quarter, 31 if quarter in (1, 4) else 30)


def _quarter_of(d: date) -> tuple[int, int]:
    return d.year, (d.month - 1) // 3 + 1


def _former_state(jalons: list[dict], otd: dict, today: date) -> dict:
    """The OTD status under the rules of 4.x (status.otd_state before docs/41)."""
    if otd["cancelled_at"] is not None:
        return {"status": "cancelled", "reasons": ["cancelled"]}
    if otd["declared_status"]:
        declared, done, committed = otd["declared_status"], _day(otd["declared_on"]), _day(otd["committed_date"])
        if declared in ("delivered", "delivered_late") and done and committed:
            declared = "delivered" if done <= committed else "delivered_late"
        return {"status": declared, "reasons": ["declared"]}
    if otd["carried_to"]:
        return {"status": "not_delivered", "reasons": ["carried_over"]}
    committed = _day(otd["committed_date"])
    passed = committed is not None and today > committed
    if not jalons:
        return {"status": "late" if passed else "unscoped",
                "reasons": ["date_passed", "no_milestone"] if passed else ["no_milestone"]}
    if all(j["status"] == "done" for j in jalons):
        ends = [_day(j["done_at"]) for j in jalons if j["done_at"] is not None]
        last = max(ends, default=None)
        if committed is not None and last is not None and _quarter_of(last) > _quarter_of(committed):
            return {"status": "delivered_late", "reasons": ["done_after_date"]}
        return {"status": "delivered", "reasons": ["all_done"]}
    if passed:
        return {"status": "late", "reasons": ["date_passed"]}
    reasons = []
    if any(j["status"] == "blocked" for j in jalons):
        reasons.append("milestone_blocked")
    if any(j["status"] == "at_risk" for j in jalons):
        reasons.append("milestone_at_risk")
    if committed is not None and (committed - today).days <= 15:
        reasons.append("due_soon")
    if committed is not None and any(j["status"] != "done" and _quarter_end(j["year"], j["quarter"]) > committed
                                     for j in jalons):
        reasons.append("milestone_beyond_date")
    return {"status": "at_risk" if reasons else "on_track", "reasons": reasons}


# ---- the migration ----------------------------------------------------------------

def upgrade() -> None:
    bind = op.get_bind()
    q = lambda sql, **kw: bind.execute(sa.text(sql), kw)  # noqa: E731

    # 1. New columns, nullable while the data is moved.
    op.add_column("initiatives", sa.Column("tag", sa.String(TAG_MAX), nullable=True))
    op.add_column("initiatives", sa.Column("needs_review", sa.Boolean(), nullable=False,
                                           server_default=sa.false()))
    op.add_column("initiatives", sa.Column("carried_from_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_initiatives_carried_from", "initiatives", "initiatives",
                          ["carried_from_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_initiatives_carried_from_id", "initiatives", ["carried_from_id"])
    op.add_column("roadmap_items", sa.Column("month", sa.Integer(), nullable=True))
    op.add_column("otds", sa.Column("roadmap_item_id", sa.Integer(), nullable=True))
    op.add_column("otds", sa.Column("frozen", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("otds", sa.Column("frozen_snapshot", sa.JSON(), nullable=True))

    # 2. Tags for the existing initiatives.
    taken: dict[tuple[int, int], set[str]] = {}
    for row in q("SELECT id, tribe_id, year, title FROM initiatives ORDER BY id").mappings():
        bucket = taken.setdefault((row["tribe_id"], row["year"]), set())
        q("UPDATE initiatives SET tag = :t, needs_review = true WHERE id = :i",
          t=_unique(_provisional_tag(row["title"]), bucket), i=row["id"])

    def initiative_for(tribe_id: int, year: int, name: str) -> int:
        """The initiative of that tribe and year whose tag is ``name``, created if none."""
        bucket = taken.setdefault((tribe_id, year), set())
        for r in q("SELECT id, tag FROM initiatives WHERE tribe_id = :t AND year = :y",
                   t=tribe_id, y=year).mappings():
            if _norm(r["tag"]) == _norm(name):
                return r["id"]
        tag = _unique(name, bucket)
        return q("INSERT INTO initiatives (tribe_id, year, tag, title, display_order, is_active, "
                 "needs_review) VALUES (:t, :y, :tag, :title, 0, true, true) RETURNING id",
                 t=tribe_id, y=year, tag=tag, title=name.strip()[:300] or tag).scalar()

    # 3. Every jalon in an initiative: its own, else its theme's, else "A classer".
    rows = q("SELECT r.id, r.year, r.theme, r.initiative_id, s.tribe_id FROM roadmap_items r "
             "JOIN squads s ON s.id = r.squad_id ORDER BY r.id").mappings().all()
    for r in rows:
        if r["initiative_id"] is not None:
            continue
        name = (r["theme"] or "").strip() or UNSORTED
        q("UPDATE roadmap_items SET initiative_id = :i WHERE id = :r",
          i=initiative_for(r["tribe_id"], r["year"], name), r=r["id"])
    # A jalon whose initiative sits in another tribe or year (moved squad, changed
    # year) joins the same tag in its own tribe and year.
    for r in q("SELECT r.id, r.year, s.tribe_id, i.tag FROM roadmap_items r "
               "JOIN squads s ON s.id = r.squad_id JOIN initiatives i ON i.id = r.initiative_id "
               "WHERE i.tribe_id <> s.tribe_id OR i.year <> r.year").mappings().all():
        q("UPDATE roadmap_items SET initiative_id = :i WHERE id = :r",
          i=initiative_for(r["tribe_id"], r["year"], r["tag"]), r=r["id"])

    # 4. Freeze every OTD with its former status, give it to its squad(s).
    today = datetime.now(timezone.utc).date()
    squads = {r["id"]: dict(r) for r in q("SELECT id, name, leader_user_id FROM squads").mappings()}
    users = {r["id"]: r["display_name"] for r in q("SELECT id, display_name FROM users").mappings()}
    otds = q("SELECT * FROM otds ORDER BY id").mappings().all()
    carried_to = {r["carried_from_id"] for r in otds if r["carried_from_id"] is not None}
    for o in otds:
        o = dict(o)
        o["carried_to"] = o["id"] in carried_to
        link = "squad_otd_id" if o.get("scope") == "squad" else "otd_id"
        jalons = [dict(j) for j in q(
            f"SELECT id, title, year, quarter, status, done_at, squad_id FROM roadmap_items "
            f"WHERE {link} = :o ORDER BY year, quarter, id", o=o["id"]).mappings()]
        state = _former_state(jalons, o, today)
        held = sorted({j["squad_id"] for j in jalons})
        if not held and o.get("squad_id"):
            held = [o["squad_id"]]
        if not held and o.get("owner_user_id"):
            held = sorted(sid for sid, s in squads.items() if s["leader_user_id"] == o["owner_user_id"])[:1]
        snapshot = {
            "scope": o.get("scope") or "management",
            "status": state["status"], "reasons": state["reasons"],
            "frozen_on": today.isoformat(),
            "owner": users.get(o.get("owner_user_id")),
            "carried_over": o["carried_to"],
            "squads": [squads[s]["name"] for s in held if s in squads],
            "jalons": [{"id": j["id"], "title": j["title"], "year": j["year"], "quarter": j["quarter"],
                        "status": j["status"], "squad": squads.get(j["squad_id"], {}).get("name")}
                       for j in jalons],
        }
        first, *others = held or [None]
        q("UPDATE otds SET frozen = true, frozen_snapshot = CAST(:s AS JSON), squad_id = :sq "
          "WHERE id = :i", s=json.dumps(snapshot, ensure_ascii=False), sq=first, i=o["id"])
        for sq in others:
            q("INSERT INTO otds (tribe_id, year, title, description, budget_ref, committed_date, "
              "initial_committed_date, display_order, declared_status, declared_on, declared_note, "
              "cancelled_at, cancel_reason, created_at, squad_id, frozen, frozen_snapshot, scope) "
              "SELECT tribe_id, year, title, description, budget_ref, committed_date, "
              "initial_committed_date, display_order, declared_status, declared_on, declared_note, "
              "cancelled_at, cancel_reason, created_at, :sq, true, CAST(:s AS JSON), scope "
              "FROM otds WHERE id = :i", sq=sq, s=json.dumps(snapshot, ensure_ascii=False), i=o["id"])

    # 5. The former shape goes.
    op.drop_column("roadmap_items", "theme")
    op.drop_column("roadmap_items", "objective_id")
    op.drop_column("roadmap_items", "otd_id")
    op.drop_column("roadmap_items", "squad_otd_id")
    op.drop_table("objectives")
    op.drop_column("otds", "scope")
    op.drop_column("otds", "carried_from_id")
    op.drop_column("otds", "owner_user_id")
    op.drop_column("initiatives", "squad_id")
    op.drop_column("initiatives", "owner")
    op.drop_column("initiatives", "deadline")
    op.drop_column("initiatives", "owner_user_id")
    op.drop_column("squads", "squad_type")
    op.drop_column("quarter_progress", "comment")
    op.alter_column("otds", "title", existing_type=sa.String(300), nullable=True)

    # 6. The confirmed shape gets its constraints.
    op.alter_column("initiatives", "tag", existing_type=sa.String(TAG_MAX), nullable=False)
    op.create_unique_constraint("uq_initiative_tag", "initiatives", ["tribe_id", "year", "tag"])
    op.drop_constraint("fk_roadmap_items_initiative", "roadmap_items", type_="foreignkey")
    op.alter_column("roadmap_items", "initiative_id", existing_type=sa.Integer(), nullable=False)
    op.create_foreign_key("fk_roadmap_items_initiative", "roadmap_items", "initiatives",
                          ["initiative_id"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_otds_roadmap_item", "otds", "roadmap_items",
                          ["roadmap_item_id"], ["id"], ondelete="CASCADE")
    op.create_index("ix_otds_roadmap_item_id", "otds", ["roadmap_item_id"], unique=True)

    # 7. Mail baselines forget the OTDs (see the docstring).
    for r in q("SELECT scope_key, signature FROM report_baselines").mappings().all():
        sig = r["signature"]
        if isinstance(sig, str):
            sig = json.loads(sig)
        if not isinstance(sig, dict):
            continue
        changed = False
        for value in sig.values():
            if isinstance(value, dict) and "otds" in value:
                value.pop("otds")
                changed = True
        if changed:
            q("UPDATE report_baselines SET signature = CAST(:s AS JSON) WHERE scope_key = :k",
              s=json.dumps(sig, ensure_ascii=False), k=r["scope_key"])

    # 8. The Studio templates follow (see _upgrade_spec).
    for table, col in (("export_templates", "draft"), ("export_template_versions", "spec")):
        for r in q(f"SELECT id, {col} AS spec FROM {table}").mappings().all():
            spec = r["spec"]
            if isinstance(spec, str):
                spec = json.loads(spec)
            new = _upgrade_spec(spec)
            if new != spec:
                q(f"UPDATE {table} SET {col} = CAST(:s AS JSON) WHERE id = :i",
                  s=json.dumps(new, ensure_ascii=False), i=r["id"])


_SPEC_DROPPED_KEYS = {"show_otds", "tribe_otds"}
_INIT_COLUMNS = {"squad": ["squads"], "deadline": ["jalons", "progress"], "owner": []}


def _upgrade_spec(spec):
    """Studio specs written for the former model, rewritten for the new one.

    The OTD leaves every document (docs/41 section 7): the ``show_otds`` switch of
    the timeline, the ``tribe_otds`` block and widget and the ``otd_late`` tile go.
    The initiatives table loses owner and deadline: a former "squad" column becomes
    the squads of its jalons, a former "deadline" the jalons and their progress.
    The application's normalizer would drop the unknown keys on its own; writing
    them away here keeps the stored templates honest. Works on full specs and on
    the inheritance diffs alike, so it walks the whole structure."""
    def walk(node, in_initiatives=False):
        if isinstance(node, list):
            out = []
            for x in node:
                if x == "otd_late" or (isinstance(x, dict) and x.get("widget") == "tribe_otds"):
                    continue
                out.append(walk(x, in_initiatives))
            return out
        if not isinstance(node, dict):
            return node
        inits = in_initiatives or node.get("type") == "initiatives"
        out = {}
        for k, v in node.items():
            if k in _SPEC_DROPPED_KEYS:
                continue
            if k == "columns" and inits and isinstance(v, list) and any(c in _INIT_COLUMNS for c in v):
                cols = []
                for c in v:
                    for n in _INIT_COLUMNS.get(c, [c]):
                        if n not in cols:
                            cols.append(n)
                out[k] = cols
                continue
            out[k] = walk(v, inits)
        return out
    return walk(spec)


def downgrade() -> None:
    raise NotImplementedError("docs/41: the rollback is the pg_dump taken before the upgrade")
