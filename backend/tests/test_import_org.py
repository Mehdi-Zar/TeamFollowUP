"""Importing an organisation from an administrator-supplied file.

This module had no tests at all, and it is the one that parses a file somebody
uploads: an Excel workbook whose columns are read BY POSITION, whose booleans are
words in two languages, and whose import is meant to be safe to re-run against a
populated environment. Every one of those properties is a promise the code makes
and nothing was checking.

The round-trip test is the important one: the template the app hands out must be
readable by the parser that receives it back. Those two functions live a hundred
lines apart and nothing tied them together.
"""
import io
from datetime import datetime

import pytest
from sqlalchemy import select

from app import import_org as mod
from app.models import Initiative, Squad, Tribe, User


def _wb_bytes(rows: dict) -> bytes:
    """Build an org workbook the way a filled template looks, from plain rows."""
    from openpyxl import Workbook
    wb = Workbook()
    wb.remove(wb.active)
    for sheet, content in rows.items():
        ws = wb.create_sheet(sheet)
        for row in content:
            ws.append(list(row))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


HEADERS = {
    "Tribu": ["Annee", "Tribu", "Description", "Leader", "Email"],
    "Squads": ["Nom", "Leader", "Email", "Produits", "Hardware", "KPIs", "Budget"],
    "Initiatives": ["Tag", "Titre", "Description"],
}
# The 4.x template: a Type column on Squads, initiatives keyed by title, an OTD sheet.
LEGACY_HEADERS = {
    "Squads": ["Nom", "Type", "Leader", "Email", "Produits", "Hardware", "KPIs", "Budget"],
    "Initiatives": ["Titre", "Squad", "Owner", "Echeance", "Description"],
    "OTD": ["Titre", "Squad", "Date engagee", "Description"],
}


def _minimal_workbook(**over) -> bytes:
    rows = {
        "Tribu": [HEADERS["Tribu"], [2026, "Cloud Platform", "La tribu", "Ada L", "ada@example.com"]],
        "Squads": [HEADERS["Squads"],
                   ["Landing Zone", "Bob S", "bob@example.com",
                    "LZ, Guardrails", "Rack A, Rack B", "oui", "non"],
                   ["Run", None, None, None, None, None, None]],
        "Initiatives": [HEADERS["Initiatives"], ["Socle", "Migrer le socle", "desc"]],
    }
    rows.update(over)
    return _wb_bytes(rows)


# ---- parsing -------------------------------------------------------------------

def test_columns_are_read_by_position_not_by_header_text():
    """The docstring promises headers can be translated freely. Hold it to that."""
    english = {
        "Tribu": [["Year", "Tribe", "Description", "Leader", "Email"],
                  [2026, "Cloud Platform", "The tribe", "Ada L", "ada@example.com"]],
    }
    data = mod.read_upload("org.xlsx", _minimal_workbook(**english))
    assert data["tribe"]["name"] == "Cloud Platform"
    assert data["tribe"]["leader"]["email"] == "ada@example.com"
    assert data["year"] == 2026


def test_comma_separated_cells_become_clean_lists():
    data = mod.read_upload("org.xlsx", _minimal_workbook())
    lz = data["squads"][0]
    assert lz["products"] == ["LZ", "Guardrails"]
    assert lz["hardware"] == ["Rack A", "Rack B"]
    # An empty cell is an empty list, never [""].
    assert data["squads"][1]["products"] == []


@pytest.mark.parametrize("cell,expected", [
    ("oui", True), ("OUI", True), ("yes", True), ("true", True), ("1", True),
    ("x", True), ("vrai", True), (" Oui ", True),
    ("non", False), ("no", False), ("", False), ("0", False), ("peut-etre", False),
])
def test_booleans_are_read_in_both_languages(cell, expected):
    assert mod._yesno(cell) is expected


def test_rows_with_an_empty_first_cell_are_dropped():
    """Excel hands back trailing empty rows for free; they must not become squads."""
    rows = {"Squads": [HEADERS["Squads"],
                       ["Landing Zone", None, None, None, None, None, None],
                       [None, None, None, None, None, None, None],
                       ["", None, None, None, None, None, None]]}
    data = mod.read_upload("org.xlsx", _minimal_workbook(**rows))
    assert [s["name"] for s in data["squads"]] == ["Landing Zone"]


def test_a_short_row_does_not_raise():
    """A file saved by hand can have fewer columns than the template."""
    rows = {"Squads": [HEADERS["Squads"], ["Landing Zone"]]}
    data = mod.read_upload("org.xlsx", _minimal_workbook(**rows))
    assert data["squads"][0]["name"] == "Landing Zone"
    assert data["squads"][0]["kpis_enabled"] is True


def test_a_missing_sheet_is_not_fatal():
    data = mod.read_upload("org.xlsx", _wb_bytes({
        "Tribu": [HEADERS["Tribu"], [2026, "Cloud Platform", None, None, None]]}))
    assert data["squads"] == [] and data["initiatives"] == [] and data["otds"] == []


def test_yaml_is_accepted_too():
    data = mod.read_upload("org.yaml", b"year: 2026\ntribe:\n  name: Cloud Platform\n")
    assert data["tribe"]["name"] == "Cloud Platform"


def test_an_unsupported_extension_is_refused_by_name():
    with pytest.raises(ValueError):
        mod.read_upload("org.csv", b"whatever")
    with pytest.raises(ValueError):
        mod.read_upload("", b"whatever")


def test_the_template_the_app_hands_out_can_be_read_back():
    """The two ends of the same round trip, a hundred lines apart in the module."""
    data = mod.read_upload("template.xlsx", mod.template_bytes())
    assert set(data) >= {"year", "tribe", "squads", "initiatives", "platforms"}
    assert data["initiatives"] and data["initiatives"][0]["tag"] == "FinOps"
    assert data["squads"][0]["name"] == "Portal"
    assert data["squads"][0]["leader"]["email"] == "leo@exemple.com"


# ---- importing -----------------------------------------------------------------

def test_import_creates_the_whole_organisation(db):
    data = mod.read_upload("org.xlsx", _minimal_workbook())
    summary = mod.import_org(db, data)

    assert summary["tribe"] == "Cloud Platform"
    assert summary["year"] == 2026
    assert summary["squads"] == 2
    assert summary["created"]["squads"] == 2
    assert summary["created"]["initiatives"] == 1
    assert "otds" not in summary and "otds" not in summary["created"]

    tribe = db.scalar(select(Tribe).where(Tribe.name == "Cloud Platform"))
    assert tribe is not None
    squads = db.scalars(select(Squad).where(Squad.tribe_id == tribe.id)).all()
    assert {s.name for s in squads} == {"Landing Zone", "Run"}
    lz = next(s for s in squads if s.name == "Landing Zone")
    assert lz.products == ["LZ", "Guardrails"]
    assert lz.kpis_enabled is True and lz.budget_enabled is False

    init = db.scalar(select(Initiative).where(Initiative.tag == "Socle"))
    assert init is not None
    assert (init.tribe_id, init.year, init.title, init.description) == \
        (tribe.id, 2026, "Migrer le socle", "desc")


def test_leaders_are_created_with_the_right_roles(db):
    mod.import_org(db, mod.read_upload("org.xlsx", _minimal_workbook()))
    ada = db.scalar(select(User).where(User.email == "ada@example.com"))
    bob = db.scalar(select(User).where(User.email == "bob@example.com"))
    assert ada.role == "tribe_leader"
    assert bob.role == "squad_leader"
    # Created active, so a later IdP login inherits the account instead of queuing.
    assert ada.status == "active"


def test_reimporting_the_same_file_changes_nothing(db):
    """Idempotent by natural key is the promise that makes this safe to re-run."""
    data = mod.read_upload("org.xlsx", _minimal_workbook())
    first = mod.import_org(db, data)
    second = mod.import_org(db, mod.read_upload("org.xlsx", _minimal_workbook()))

    assert first["created"]["squads"] == 2
    assert second["created"] == {"users": 0, "squads": 0, "initiatives": 0, "platforms": 0}
    tribe = db.scalar(select(Tribe).where(Tribe.name == "Cloud Platform"))
    assert len(db.scalars(select(Squad).where(Squad.tribe_id == tribe.id)).all()) == 2
    assert len(db.scalars(select(User)).all()) == 2
    assert len(db.scalars(select(Initiative)).all()) == 1


def test_reimporting_an_edited_file_updates_in_place(db):
    mod.import_org(db, mod.read_upload("org.xlsx", _minimal_workbook()))
    edited = {"Squads": [HEADERS["Squads"],
                         ["Landing Zone", "Bob S", "bob@example.com",
                          "LZ v2", "Rack C", "non", "oui"],
                         ["Run", None, None, None, None, None, None]]}
    mod.import_org(db, mod.read_upload("org.xlsx", _minimal_workbook(**edited)))

    lz = db.scalar(select(Squad).where(Squad.name == "Landing Zone"))
    assert lz.products == ["LZ v2"]
    assert lz.hardware == ["Rack C"]
    assert lz.kpis_enabled is False and lz.budget_enabled is True
    # Still one squad, not a duplicate.
    assert len(db.scalars(select(Squad).where(Squad.name == "Landing Zone")).all()) == 1


def test_an_initiative_is_matched_by_its_tag_whatever_the_case(db):
    """A re-import retitles the initiative of that tag instead of adding a second one."""
    mod.import_org(db, mod.read_upload("org.xlsx", _minimal_workbook()))
    rows = {"Initiatives": [HEADERS["Initiatives"], ["SOCLE", "Le socle, deuxieme version", None]]}
    summary = mod.import_org(db, mod.read_upload("org.xlsx", _minimal_workbook(**rows)))

    assert summary["created"]["initiatives"] == 0
    inits = db.scalars(select(Initiative)).all()
    assert len(inits) == 1
    assert inits[0].tag == "Socle" and inits[0].title == "Le socle, deuxieme version"


def test_an_initiative_without_a_title_takes_its_tag(db):
    rows = {"Initiatives": [HEADERS["Initiatives"], ["FinOps", None, None]]}
    mod.import_org(db, mod.read_upload("org.xlsx", _minimal_workbook(**rows)))
    assert db.scalar(select(Initiative).where(Initiative.tag == "FinOps")).title == "FinOps"


def test_a_file_made_from_the_older_template_is_still_read(db):
    """4.x files: a Type column on Squads, initiatives keyed by title, an OTD sheet.

    The columns after Type keep their meaning, the title becomes the tag, and the
    OTD sheet is not imported (an OTD sits on a jalon, docs/41) but said so.
    """
    rows = {
        "Squads": [LEGACY_HEADERS["Squads"],
                   ["Landing Zone", "product", "Bob S", "bob@example.com",
                    "LZ, Guardrails", "Rack A", "oui", "non"]],
        "Initiatives": [LEGACY_HEADERS["Initiatives"],
                        ["Migrer le socle", "Landing Zone", "Ada L", datetime(2026, 6, 30), "desc"]],
        "OTD": [LEGACY_HEADERS["OTD"], ["Livrer la LZ v2", "Landing Zone", datetime(2026, 9, 30), None]],
    }
    data = mod.read_upload("org.xlsx", _minimal_workbook(**rows))
    assert data["squads"][0]["leader"]["email"] == "bob@example.com"
    assert data["squads"][0]["products"] == ["LZ", "Guardrails"]
    summary = mod.import_org(db, data)

    lz = db.scalar(select(Squad).where(Squad.name == "Landing Zone"))
    assert lz.products == ["LZ", "Guardrails"] and lz.hardware == ["Rack A"]
    assert lz.leader_user_id == db.scalar(select(User).where(User.email == "bob@example.com")).id
    init = db.scalar(select(Initiative).where(Initiative.tag == "Migrer le socle"))
    assert init is not None and init.title == "Migrer le socle" and init.description == "desc"
    assert any("OTD" in w for w in summary["warnings"])


def test_an_unknown_squad_name_is_reported_not_swallowed(db):
    """The counts alone told the administrator nothing had gone wrong.

    A platform naming a squad that does not exist is created without it; the
    import still looks like a success unless it says which name it did not find.
    """
    rows = {"Plateformes": [["Nom", "Squads", "Description"],
                            ["Socle", "Landing Zone, Camille Durant", None]]}
    summary = mod.import_org(db, mod.read_upload("org.xlsx", _minimal_workbook(**rows)))
    assert any("Camille Durant" in w for w in summary["warnings"])


def test_a_tag_repeated_in_the_file_is_reported(db):
    """Same tribe, same year, same tag is one initiative: the second updates the first."""
    rows = {"Initiatives": [HEADERS["Initiatives"],
                            ["Socle", "Migrer le socle", None],
                            ["socle", "Migrer le socle encore", None]]}
    summary = mod.import_org(db, mod.read_upload("org.xlsx", _minimal_workbook(**rows)))

    assert any("socle" in w.lower() and "plusieurs fois" in w for w in summary["warnings"])
    inits = db.scalars(select(Initiative)).all()
    assert len(inits) == 1 and inits[0].title == "Migrer le socle encore"


def test_a_clean_file_reports_no_warning(db):
    assert mod.import_org(db, mod.read_upload("org.xlsx", _minimal_workbook()))["warnings"] == []


def test_an_administrator_named_as_a_squad_leader_stays_an_administrator(db, seeded):
    """The import is reached from the admin section; it must not close the door.

    Naming an account as a squad leader used to set its role to squad_leader,
    admin included. The person running the import could lose the admin section
    with their own file, on the row describing their own squad.
    """
    rows = {"Squads": [HEADERS["Squads"],
                       ["Landing Zone", "Admin", "admin@test", None, None, "oui", "non"]]}
    mod.import_org(db, mod.read_upload("org.xlsx", _minimal_workbook(**rows)))

    admin = db.scalar(select(User).where(User.email == "admin@test"))
    assert admin.role == "admin"
    # The squad still points at them: leading a squad and administering coexist.
    lz = db.scalar(select(Squad).where(Squad.name == "Landing Zone"))
    assert lz.leader_user_id == admin.id


def test_a_squad_leader_named_in_the_file_is_still_promoted(db, seeded):
    """The guard above is about admins only, not about every existing account."""
    rows = {"Squads": [HEADERS["Squads"],
                       ["Landing Zone", "Member", "member@test", None, None, "oui", "non"]]}
    mod.import_org(db, mod.read_upload("org.xlsx", _minimal_workbook(**rows)))
    assert db.scalar(select(User).where(User.email == "member@test")).role == "squad_leader"


def test_nothing_outside_the_described_org_is_touched(db, seeded):
    """The docstring says so; a wipe disguised as an import would be a very bad day."""
    before = {t.name for t in db.scalars(select(Tribe)).all()}
    mod.import_org(db, mod.read_upload("org.xlsx", _minimal_workbook()))
    after = {t.name for t in db.scalars(select(Tribe)).all()}
    assert before <= after
    assert "Cloud Platform" in after


def test_the_year_defaults_to_the_current_one_when_absent(db):
    rows = {"Tribu": [HEADERS["Tribu"], [None, "Cloud Platform", None, None, None]]}
    summary = mod.import_org(db, mod.read_upload("org.xlsx", _minimal_workbook(**rows)))
    assert summary["year"] == datetime.now().year


def test_a_file_without_a_tribe_name_says_so_instead_of_crashing(db):
    """The administrator uploaded a file; the message must be about that file."""
    rows = {"Tribu": [HEADERS["Tribu"], [2026, None, "desc", None, None]]}
    with pytest.raises(ValueError, match="nom"):
        mod.import_org(db, mod.read_upload("org.xlsx", _minimal_workbook(**rows)))


def test_a_tag_over_the_limit_rejects_the_file_before_writing(db):
    """The screens refuse a tag over INITIATIVE_TAG_MAX; the file must not let one in."""
    too_long = "x" * 41
    rows = {"Initiatives": [HEADERS["Initiatives"], [too_long, "Titre", None]]}
    with pytest.raises(ValueError, match="trop long"):
        mod.import_org(db, mod.read_upload("org.xlsx", _minimal_workbook(**rows)))
    assert db.scalar(select(Tribe).where(Tribe.name == "Cloud Platform")) is None
    assert db.scalar(select(Initiative).where(Initiative.tag == too_long)) is None
