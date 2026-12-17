"""Import a real organisation (tribe, squads, leaders, initiatives, platforms) from
an Excel (or YAML) definition into the database.

Idempotent by natural key: an existing tribe (by name), user (by email), squad
(by name within the tribe) or initiative (by tag within the tribe+year) is
UPDATED rather than duplicated, so it is safe to re-run and can push updates to an
already-populated environment. Nothing outside the described org is touched.

Primary path is the admin **upload API** (``POST /api/admin/import-org``, see
``routers/admin.py``): a filled Excel file is uploaded to the running app, parsed
in memory, and imported. No image rebuild and no redeploy are needed, and the same
flow works locally and in production. ``download_org_template`` / the CLI
``--template`` produce the blank workbook to fill.

The importer core is reusable: ``read_upload(filename, bytes)`` parses an uploaded
Excel/YAML payload, and ``import_org(db, data)`` performs the idempotent import and
returns a summary. A CLI entry point (``main``) remains for offline imports from a
file already present in the container.

Leader accounts are created active and SSO-friendly: a later IdP login is matched
by email and inherits this account (its role and squad assignments), so pre-seeding
leaders here and wiring SSO afterwards compose cleanly. They get no local password
unless IMPORT_DEFAULT_PASSWORD is set: a password everybody can guess on an active
account was a door left open.
"""
from __future__ import annotations

import logging
import os
import sys
from datetime import date, datetime, timezone

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import SessionLocal
from .deps import ADMIN, SQUAD, TRIBE
from . import platforms as plat
from .memberlink import person_name
from .models import Platform, Initiative, Squad, Tribe, User
from .schemas import INITIATIVE_TAG_MAX
from .security import hash_password

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("trt.import")

# Data files live in backend/data (copied to /app/data in the image). The input
# may be an Excel workbook (org.xlsx) or a YAML file (org.yaml); the default picks
# whichever exists, preferring Excel.
DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")


def _default_path() -> str:
    """First existing default input (org.xlsx, then org.yaml/.yml); else org.xlsx."""
    for name in ("org.xlsx", "org.yaml", "org.yml"):
        p = os.path.join(DATA_DIR, name)
        if os.path.isfile(p):
            return p
    return os.path.join(DATA_DIR, "org.xlsx")

# Password set on leader accounts we create, only when IMPORT_DEFAULT_PASSWORD is
# set. Unset (the default), they get no local password: on an SSO environment the
# person is matched by email at first IdP login, otherwise an administrator sets
# one. The old built-in default ("changeme") let anyone log in as any imported leader.
DEFAULT_PASSWORD = os.environ.get("IMPORT_DEFAULT_PASSWORD") or None


def _to_datetime(value) -> datetime | None:
    """Normalize a YAML date/datetime (or ISO string) to a tz-aware UTC datetime.

    PyYAML parses ``2026-12-31`` as a ``date`` and ``2026-12-31 09:00`` as a
    ``datetime``; strings are also accepted. Returns None for empty values.
    """
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
    dt = datetime.fromisoformat(str(value))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _get_or_create_user(db: Session, email: str | None, name: str | None,
                        role: str, tribe_id: int, actor: User | None = None,
                        warnings: list[str] | None = None) -> tuple[User | None, bool]:
    """Return ``(user, created)`` for ``email``: create it (active, given
    role/tribe) if absent, otherwise sync its name/role/tribe. ``user`` is None
    when no email is provided (a leader is optional on a squad); ``created`` is
    True only when a new account was inserted.

    ``actor`` is who runs the import (None: an administrator or the CLI). A
    delegate of the Import tab acts as the tribe leader of their own tribe: an
    existing account they could not manage in Accounts is linked but left as is.
    What was not done as written goes to ``warnings``."""
    warnings = warnings if warnings is not None else []
    email = (email or "").strip().lower()
    if not email:
        return None, False
    u = db.scalar(select(User).where(User.email == email))
    if u is None:
        u = User(email=email, display_name=person_name(email, name), role=role,
                 status="active", tribe_id=tribe_id,
                 password_hash=hash_password(DEFAULT_PASSWORD) if DEFAULT_PASSWORD else None)
        db.add(u)
        db.flush()
        log.info("User created: %s (%s)", email, role)
        return u, True
    # Keep the existing account but align it with the file. An administrator is
    # the exception: naming one as a squad leader in the file used to demote them
    # to squad_leader on the spot, and since the importer is reached from the
    # admin section, the person running the import could lock themselves out of
    # it with their own file. Leading a squad and administering the app are not
    # exclusive, so the higher role wins.
    if actor is not None and actor.role != ADMIN:
        from .rbac import can_manage_user
        if not can_manage_user(actor, u):
            warnings.append(f"Compte {email} : hors de ce que vous pouvez gerer, "
                            f"il n'a pas ete modifie.")
            return u, False
    if name and "@" not in name:
        u.display_name = person_name(email, name)
    elif "@" in (u.display_name or "") or not u.display_name:
        u.display_name = person_name(email, u.display_name)
    # The higher role wins: the file never demotes (a tribe leader also listed as
    # a squad's leader stays tribe leader).
    rank = {"member": 0, "contributor": 1, "squad_leader": 2, "tribe_leader": 3, ADMIN: 4}
    if rank.get(role, 0) > rank.get(u.role, 0):
        u.role = role
    # A tribe leader or an administrator already attached to a tribe keeps it:
    # naming them in another tribe's file used to move them there, taking the
    # whole tribe they lead out of their reach.
    if u.role in (TRIBE, ADMIN) and u.tribe_id is not None and u.tribe_id != tribe_id:
        warnings.append(f"Compte {email} : deja rattache a une autre tribe comme "
                        f"{'administrateur' if u.role == ADMIN else 'tribe leader'}, "
                        f"sa tribe n'a pas ete changee.")
    else:
        u.tribe_id = tribe_id
    return u, False


def import_org(db: Session, data: dict, actor: User | None = None) -> dict:
    """Create/update the whole organisation described by ``data`` (parsed from the
    Excel or YAML input). Runs in one transaction, commits at the end, and returns
    a summary of what was processed (for the API response / CLI log).

    ``actor`` is who runs the import; None (the CLI) or an administrator may
    import any tribe. Anyone else (a delegate of the Import tab, passed in as the
    tribe leader of their own tribe, see tabaccess.acting_manager) imports their
    own tribe only and never names a tribe leader."""
    from .generalconfig import reference_year
    year = int(data.get("year") or reference_year(db))
    created = {"users": 0, "squads": 0, "initiatives": 0, "platforms": 0}
    # Everything the file asked for that the import could not do as written. A
    # summary that only counts successes reads as a success: an OTD naming a
    # squad that does not exist is imported with no owner, which makes it
    # invisible in every screen, and the administrator is told "49 OTD" with no
    # hint that one of them landed nowhere.
    warnings: list[str] = []

    # --- Tribe (matched by name) + its tribe leader ---
    # Fail with a sentence somebody can act on. Without this the missing name
    # reaches the database and comes back as an IntegrityError on tribes.name,
    # which tells the administrator nothing about the file they just uploaded.
    tribe_def = data.get("tribe") or {}
    if not (tribe_def.get("name") or "").strip():
        raise ValueError("La tribe n'a pas de nom : renseignez la colonne "
                         "\"Nom de la tribe\" de l'onglet Tribe.")
    # Checked before anything is written: a tag the screens refuse would otherwise
    # enter through the file and be impossible to edit afterwards.
    too_long = [_tag_of(it) for it in data.get("initiatives") or []
                if len(_tag_of(it)) > INITIATIVE_TAG_MAX]
    if too_long:
        raise ValueError(f"Tag d'initiative trop long ({INITIATIVE_TAG_MAX} caracteres maximum) : "
                         + ", ".join(f"« {t} »" for t in too_long) + ".")
    if data.get("otds"):
        # An OTD sits on a jalon and is posed by the tribe leader in the OTD menu
        # (docs/41): a file has no jalon to put it on.
        warnings.append("L'onglet OTD n'est plus importe : un OTD se pose sur un jalon, "
                        "dans le menu OTD, par le tribe leader.")
    tribe = db.scalar(select(Tribe).where(Tribe.name == tribe_def["name"]))
    restricted = actor is not None and actor.role != ADMIN
    if restricted and (tribe is None or actor.tribe_id is None or tribe.id != actor.tribe_id):
        raise ValueError("Vous ne pouvez importer que votre propre tribe : le nom de "
                         "la tribe du fichier doit etre celui de votre tribe.")
    if tribe is None:
        tribe = Tribe(name=tribe_def["name"], description=tribe_def.get("description"), display_order=1)
        db.add(tribe)
        db.flush()
        log.info("Tribe created: %s", tribe.name)
    else:
        tribe.description = tribe_def.get("description", tribe.description)
    # Declaring the tribe is free; filling it takes its licence (licensing.py).
    from . import licensing
    if licensing.ENFORCED and tribe.id not in licensing.open_tribe_ids(db) \
            and any(data.get(k) for k in ("squads", "initiatives")):
        raise ValueError(licensing.closed_message(tribe.name))
    if tribe_def.get("leader") and restricted:
        if (tribe_def["leader"].get("email") or "").strip():
            warnings.append("Le tribe leader du fichier n'a pas ete pris en compte : "
                            "seul un administrateur nomme un tribe leader.")
    elif tribe_def.get("leader"):
        _, c = _get_or_create_user(db, tribe_def["leader"].get("email"),
                                   tribe_def["leader"].get("name"), TRIBE, tribe.id,
                                   actor, warnings)
        created["users"] += c

    # --- Squads (matched by name within the tribe) + their squad leaders ---
    squads_by_name: dict[str, Squad] = {}
    for i, sq in enumerate(data.get("squads", []) or [], start=1):
        leader, c = _get_or_create_user(db, (sq.get("leader") or {}).get("email"),
                                        (sq.get("leader") or {}).get("name"), SQUAD, tribe.id,
                                        actor, warnings)
        created["users"] += c
        squad = db.scalar(select(Squad).where(Squad.tribe_id == tribe.id, Squad.name == sq["name"]))
        if squad is None:
            squad = Squad(
                name=sq["name"], tribe_id=tribe.id, description=sq.get("description"),
                leader_user_id=leader.id if leader else None,
                display_order=sq.get("display_order") or i,
                kpis_enabled=bool(sq["kpis_enabled"]) if sq.get("kpis_enabled") is not None else True,
                budget_enabled=bool(sq.get("budget_enabled") or False),
                products=list(sq.get("products") or []),
                hardware=list(sq.get("hardware") or []),
            )
            db.add(squad)
            db.flush()
            created["squads"] += 1
            log.info("Squad created: %s", squad.name)
        else:
            # A re-import only changes what the file states. The Squads sheet has
            # no description nor order column, and a blank leader or budget cell
            # is "not said", not "remove it": overwriting them wiped what had been
            # set in the app since the first import.
            squad.products = list(sq.get("products") or [])
            squad.hardware = list(sq.get("hardware") or [])
            if leader is not None:
                squad.leader_user_id = leader.id
            if sq.get("description") is not None:
                squad.description = sq["description"]
            if sq.get("display_order") is not None:
                squad.display_order = sq["display_order"]
            if sq.get("kpis_enabled") is not None:
                squad.kpis_enabled = bool(sq["kpis_enabled"])
            if sq.get("budget_enabled") is not None:
                squad.budget_enabled = bool(sq["budget_enabled"])
        squads_by_name[squad.name] = squad

    def _referenced_squad(name: str | None) -> Squad | None:
        """The squad a row points at, whether or not the file restates it.

        The Squads sheet is where a squad is created or updated, not a condition
        for referring to one. Resolving a reference only against that sheet meant
        a file naming a squad that already exists in the app attached the row
        to nobody, and the whole import looked like it had done nothing at all.

        An unknown name stays tolerated but is logged, because silence is what
        made the case above so hard to read.
        """
        name = (name or "").strip()
        if not name:
            return None
        sq = squads_by_name.get(name)
        if sq is None:
            sq = db.scalar(select(Squad).where(Squad.tribe_id == tribe.id, Squad.name == name))
        if sq is None:
            msg = (f"Squad « {name} » introuvable dans la tribe {tribe.name} : "
                   f"la ligne a ete importee sans squad, donc sans proprietaire.")
            log.warning(msg)
            if msg not in warnings:
                warnings.append(msg)
        return sq

    # --- Initiatives (matched by tag within the tribe and the year) ---
    # Two rows of the same tag are one initiative: the second updates the first.
    seen: set[str] = set()
    for i, it in enumerate(data.get("initiatives", []) or [], start=1):
        tag = _tag_of(it)
        if not tag:
            continue
        key = tag.lower()
        if key in seen:
            warnings.append(f"Initiative « {tag} » apparait plusieurs fois dans le fichier : "
                            f"seule la derniere ligne a ete conservee.")
        seen.add(key)
        title = (it.get("title") or "").strip() or tag
        init = next((x for x in db.scalars(select(Initiative).where(
            Initiative.tribe_id == tribe.id, Initiative.year == year)).all()
            if x.tag.strip().lower() == key), None)
        if init is None:
            db.add(Initiative(tribe_id=tribe.id, year=year, tag=tag, title=title,
                              description=it.get("description"), display_order=it.get("display_order", i)))
            # Flushed, not just staged: the session does not autoflush, so a
            # second row with the same tag would not see this one.
            db.flush()
            created["initiatives"] += 1
            log.info("Initiative created: %s", tag)
        else:
            init.title, init.description = title, it.get("description")
            init.display_order = it.get("display_order", i)

    # --- Plateformes: le niveau auquel le comite lit, alimente par n squads ---
    for i, p in enumerate(data.get("platforms", []) or [], start=1):
        name = (p.get("name") or "").strip()
        if not name:
            continue
        contributors = []
        for ref in p.get("squads") or []:
            sq = _referenced_squad(ref)
            if sq is None:
                warnings.append(f"Plateforme « {name} » : squad « {ref} » introuvable, "
                                f"elle n'a pas ete rattachee.")
                continue
            contributors.append(sq)
        plat_row = db.scalar(select(Platform).where(
            Platform.tribe_id == tribe.id, Platform.name == name))
        if plat_row is None:
            plat_row = Platform(tribe_id=tribe.id, name=name)
            db.add(plat_row)
            created["platforms"] += 1
            log.info("Platform created: %s", name)
        plat_row.description = p.get("description") or None
        plat_row.display_order = p.get("display_order", i)
        plat_row.contributors = contributors
        # Une plateforme neuve part du modele de la tribu (ce que ses Steerco
        # leaders imposent), une plateforme existante garde son gabarit.
        plat_row.template = plat.normalize_template(
            plat_row.template or plat.template_from_model(plat.get_tribe_model(db, tribe.id), None))
        db.flush()

    db.commit()
    summary = {
        "tribe": tribe.name,
        "year": year,
        "squads": len(squads_by_name),
        "initiatives": len(data.get("initiatives") or []),
        "platforms": len(data.get("platforms") or []),
        "created": created,
        "warnings": warnings,
    }
    log.info("Import terminé: %s", summary)
    return summary


# --------------------------------------------------------------------------- #
# Input reading (Excel or YAML) and Excel template generation
# --------------------------------------------------------------------------- #
def _tag_of(it: dict) -> str:
    """An initiative row's tag: its own, else its title (a 4.x file had no tag)."""
    return str(it.get("tag") or it.get("title") or "").strip()


def _yesno(v) -> bool:
    """Interpret an Excel cell as a boolean (oui/yes/true/1/x/vrai -> True)."""
    return str(v).strip().lower() in ("oui", "yes", "true", "1", "x", "vrai")


def _split(v) -> list[str]:
    """Split a comma-separated Excel cell into a clean list (empty -> [])."""
    if not v:
        return []
    return [p.strip() for p in str(v).split(",") if p.strip()]


def _read_xlsx(path: str) -> dict:
    """Parse the org workbook (sheets Tribe / Squads / Initiatives / Plateformes)
    into the same dict shape as the YAML input. Columns are read by POSITION, so
    the header text may be translated freely as long as the column order matches
    the template.

    Files made from the 4.x template are still read: their Squads sheet has a
    "Type" second column, their Initiatives sheet starts with the title (no tag)
    and their OTD sheet is reported as no longer imported (docs/41)."""
    from openpyxl import load_workbook

    wb = load_workbook(path, data_only=True)

    def rows(sheet: str, key_col: int = 0):
        """Data rows of a sheet, minus the header and the empty ones.

        ``key_col`` is the column that identifies a row. It is the first one on
        every sheet except Tribu, where the first column is the YEAR and the
        identity is the tribe name. Keying Tribu on column 0 silently dropped the
        whole tribe row whenever the year cell was left blank, and the import then
        failed with "no tribe" on a file that plainly had one.
        """
        if sheet not in wb.sheetnames:
            return []
        return [r for r in wb[sheet].iter_rows(min_row=2, values_only=True)
                if r and len(r) > key_col and r[key_col] not in (None, "")]

    # The sheet is "Tribe"; files made from the older template call it "Tribu".
    tribe_rows = rows("Tribe", key_col=1) or rows("Tribu", key_col=1)
    r = (list(tribe_rows[0]) + [None] * 5)[:5] if tribe_rows else [None] * 5
    data: dict = {
        "year": r[0],
        "tribe": {"name": r[1], "description": r[2], "leader": {"name": r[3], "email": r[4]}},
        "squads": [], "initiatives": [], "otds": [], "platforms": [],
    }
    def header(sheet: str) -> list[str]:
        if sheet not in wb.sheetnames:
            return []
        first = next(wb[sheet].iter_rows(min_row=1, max_row=1, values_only=True), ())
        return [str(c or "").strip().lower() for c in first]

    typed = len(header("Squads")) > 1 and header("Squads")[1].startswith("type")
    for row in rows("Squads"):
        row = list(row)
        if typed:
            row = row[:1] + row[2:]
        name, ln, le, products, hardware, kpis, budget = (row + [None] * 7)[:7]
        data["squads"].append({
            "name": name,
            "leader": {"name": ln, "email": le},
            "products": _split(products), "hardware": _split(hardware),
            "kpis_enabled": _yesno(kpis) if kpis is not None else True,
            # Blank: not said. A new squad starts without budget, an existing one
            # keeps its setting (import_org).
            "budget_enabled": _yesno(budget) if budget not in (None, "") else None,
        })
    tagged = bool(header("Initiatives")) and header("Initiatives")[0].startswith("tag")
    for row in rows("Initiatives"):
        if tagged:
            tag, title, desc = (list(row) + [None] * 3)[:3]
        else:
            title, _squad, _owner, _deadline, desc = (list(row) + [None] * 5)[:5]
            tag = None
        data["initiatives"].append({"tag": tag, "title": title, "description": desc})
    data["otds"] = [r for r in rows("OTD")]
    for row in rows("Plateformes"):
        name, squads, desc = (list(row) + [None] * 3)[:3]
        data["platforms"].append({"name": name, "squads": _split(squads), "description": desc})
    return data


def load_data(path: str) -> dict:
    """Read the org definition from an Excel (.xlsx) or YAML (.yaml/.yml) file."""
    if os.path.splitext(path)[1].lower() in (".xlsx", ".xlsm"):
        return _read_xlsx(path)
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def read_upload(filename: str, content: bytes) -> dict:
    """Parse an uploaded file (in memory, no disk) into the org dict. Accepts an
    Excel (.xlsx/.xlsm) or YAML (.yaml/.yml) payload. Used by the admin import API
    so a filled file can be imported without rebuilding the image."""
    import io

    ext = os.path.splitext(filename or "")[1].lower()
    if ext in (".xlsx", ".xlsm"):
        return _read_xlsx(io.BytesIO(content))
    if ext in (".yaml", ".yml"):
        return yaml.safe_load(content)
    raise ValueError("Format non supporte: fournissez un fichier .xlsx ou .yaml")


def build_template_workbook():
    """Build the empty-but-illustrated org workbook (4 sheets). Returned as an
    openpyxl ``Workbook`` so callers can save it to disk or stream it over HTTP."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="1E2761")

    def build(ws, title, headers, examples):
        ws.title = title
        for c, h in enumerate(headers, 1):
            cell = ws.cell(row=1, column=c, value=h)
            cell.font, cell.fill = head_font, head_fill
            ws.column_dimensions[cell.column_letter].width = max(16, len(h) + 4)
        for ri, ex in enumerate(examples, 2):
            for ci, v in enumerate(ex, 1):
                ws.cell(row=ri, column=ci, value=v)
        ws.freeze_panes = "A2"

    build(wb.active, "Tribe",
          ["Annee", "Nom de la tribe", "Description", "Tribe leader (nom)", "Tribe leader (email)"],
          [[2026, "Cloud Platform", "Socle cloud souverain", "Nadia Khaldi", "nadia@exemple.com"]])
    build(wb.create_sheet(), "Squads",
          ["Nom", "Squad leader (nom)", "Squad leader (email)",
           "Produits (separes par virgule)", "Materiel (separes par virgule)", "KPIs (oui/non)", "Budget (oui/non)"],
          [["Portal", "Leo Martin", "leo@exemple.com", "Portal self-service", "", "oui", "non"],
           ["GCP / Sovereign", "Sara Dubois", "sara@exemple.com", "", "", "oui", "non"],
           ["Run & Operation", "Paul Lemoine", "paul@exemple.com", "", "", "non", "non"]])
    build(wb.create_sheet(), "Initiatives",
          ["Tag (40 caracteres max)", "Titre", "Description"],
          [["FinOps", "Souverainete cloud et FinOps", "Reduire le cout du socle cloud."]])
    build(wb.create_sheet(), "Plateformes",
          ["Nom", "Squads contributrices (separees par virgule)", "Description"],
          [["Socle GCP", "GCP / Sovereign, Run & Operation", "Une plateforme alimentee par plusieurs squads."],
           ["Portail", "Portal", "Une plateforme alimentee par une seule squad."]])
    return wb


def template_bytes() -> bytes:
    """Return the Excel template as raw bytes (for the download API)."""
    import io

    buf = io.BytesIO()
    from .sheetsafe import neutralize_workbook
    neutralize_workbook(build_template_workbook()).save(buf)
    return buf.getvalue()


def write_template(path: str) -> None:
    """Write the Excel template (5 sheets) to ``path`` for the user to fill."""
    from .sheetsafe import neutralize_workbook
    neutralize_workbook(build_template_workbook()).save(path)


def main(argv: list[str] | None = None) -> None:
    """CLI entry point.

    Usage:
        python -m app.import_org                 # import data/org.xlsx (or org.yaml)
        python -m app.import_org data/org.xlsx   # import a specific file
        python -m app.import_org --template      # (re)generate the Excel template
    """
    argv = sys.argv[1:] if argv is None else argv

    if argv and argv[0] == "--template":
        out = argv[1] if len(argv) > 1 else os.path.join(DATA_DIR, "org.template.xlsx")
        write_template(out)
        log.info("Modele Excel ecrit: %s", out)
        return

    path = argv[0] if argv else _default_path()
    if not os.path.isfile(path):
        log.error("Fichier introuvable: %s. Remplissez data/org.template.xlsx, "
                  "enregistrez-le sous data/org.xlsx, puis relancez.", path)
        sys.exit(1)
    data = load_data(path)
    if not data or "tribe" not in data or not (data.get("tribe") or {}).get("name"):
        log.error("Le fichier doit définir au moins une tribe (onglet 'Tribe' rempli).")
        sys.exit(1)
    db = SessionLocal()
    try:
        import_org(db, data)
    finally:
        db.close()


if __name__ == "__main__":
    main()
