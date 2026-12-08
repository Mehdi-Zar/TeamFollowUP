"""The rendered documents themselves must be clean, not just the source.

``test_typography.py`` guards string literals; it cannot see what an f-string
assembles at runtime, and coverage said most of the separator sites in
``report.py`` and ``reportpptx.py`` were never executed: the shared fixtures carry
no budget, no deadlines, no dependencies and no key messages, so exactly the
branches that used to hold a middot went unrendered. The single-squad deck
(``squad_page_slide``, 130 lines) was reached by nothing at all.

So this fills a squad with all of it, renders every document **for a viewer**
(without one the budget is withheld, which is how those figures stayed
unrendered), and reads the result. It asserts two things on purpose: that the
banned characters are absent from the real output, and that what replaced them
still says what it used to say, so a future "cleanup" cannot satisfy the ban by
dropping the information instead of rewording it.
"""
from __future__ import annotations

import datetime as dt
import io
import re
import zipfile

import pytest
from sqlalchemy import select

from app import report as report_mod
from app.models import (Initiative, KeyMessage, Otd, RoadmapItem, Squad, SquadBudget,
                        User)

YEAR = 2026
BANNED = {"\u2014": "em dash", "\u00b7": "middot"}  # escaped, so this file is clean too


@pytest.fixture()
def rich(db, seeded):
    """A squad carrying every optional field the report can render, plus the
    viewer allowed to see all of it (the budget is viewer-gated)."""
    squad_id, tribe_id = seeded["squad_a"], seeded["t1"]
    db.get(Squad, squad_id).budget_enabled = True

    # La frise fait une boite par initiative et par trimestre: sans jalon, elle
    # n'a rien a dessiner, et ce test ne verrait plus les lignes qu'il doit relire.
    init = Initiative(tribe_id=tribe_id, year=YEAR, tag="Build", title="Cut the build time",
                      description="Faster feedback for every squad of the tribe")
    db.add(init)
    db.flush()
    item = RoadmapItem(squad_id=squad_id, year=YEAR, quarter=2, month=5,
                       title="Ship the new agent", release_stage="GA", status="at_risk",
                       owner="Bob Chen", dependencies="Platform team",
                       dependency_kind="tribe", dependency_tribe_id=seeded["t2"],
                       initiative_id=init.id)
    db.add(item)
    db.add(RoadmapItem(squad_id=squad_id, year=YEAR, quarter=3, title="Harden the agent",
                       release_stage="EA", status="on_track", initiative_id=init.id))
    db.flush()
    # Un OTD sur le jalon: confidentiel, il ne doit sortir dans aucun document.
    db.add(Otd(tribe_id=tribe_id, year=YEAR, squad_id=squad_id, roadmap_item_id=item.id,
               title="Agent in production",
               committed_date=dt.datetime(YEAR, 6, 30, tzinfo=dt.timezone.utc)))
    db.add(KeyMessage(squad_id=squad_id, year=YEAR, kind="risk", text="Vendor slipped a week"))
    # Over budget on purpose: that is the branch rendering the "+amount, percent" pair.
    db.add(SquadBudget(squad_id=squad_id, year=YEAR, total=100000, spent=80000, forecast=125000))
    db.commit()
    return squad_id, db.scalar(select(User).where(User.email == seeded["admin"]))


def _deck_text(blob: bytes) -> str:
    """Every text run in the deck, read from the raw slide XML so table cells and
    grouped shapes are included as they actually ship."""
    runs: list[str] = []
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for name in z.namelist():
            if name.startswith("ppt/slides/slide") and name.endswith(".xml"):
                runs += re.findall(r"<a:t>(.*?)</a:t>", z.read(name).decode("utf-8"), re.S)
    return "\n".join(runs)


def _assert_clean(text: str, what: str) -> None:
    for char, label in BANNED.items():
        if char in text:
            i = text.index(char)
            raise AssertionError(f"{what} contains a {label}: ...{text[max(0, i - 90):i + 60]}...")


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_the_rendered_weekly_report_carries_neither_character(db, rich, lang):
    _, viewer = rich
    data = report_mod.build_report_data(db, None, YEAR, 7, lang=lang, viewer=viewer)
    _assert_clean(report_mod.render_html(data), f"the {lang} weekly HTML report")
    _assert_clean(_deck_text(report_mod.render_pptx(data)), f"the {lang} weekly PPTX")


def test_the_single_squad_export_too(db, rich):
    """A squad-scoped export drops the summary page and keeps the squad slides,
    with their own budget, initiative and milestone lines."""
    squad_id, viewer = rich
    data = report_mod.build_report_data(db, None, YEAR, 7, squad_id=squad_id, viewer=viewer)
    assert data["squad_scoped"] is True
    _assert_clean(report_mod.render_html(data), "the single-squad HTML")

    deck = _deck_text(report_mod.render_pptx(data))
    _assert_clean(deck, "the single-squad PPTX")
    # La boite de la frise porte le tag de l'initiative; son titre et sa
    # description vivent sur le document des initiatives, teste plus bas. L'OTD,
    # confidentiel, n'y est pas.
    assert "Build" in deck and "Ship the new agent" in deck
    assert "Agent in production" not in deck
    # percentage after its amount, written the French way (narrow no-break space)
    assert "(80 %)" in deck and "(125 %)" in deck


def test_every_other_document_too(db, rich):
    """The roadmap, initiative and dependency documents share the same helpers."""
    _, viewer = rich
    data = report_mod.build_report_data(db, None, YEAR, 7, viewer=viewer)
    roadmap_html = report_mod.render_roadmap_html(data)
    _assert_clean(roadmap_html, "the roadmap HTML")
    assert "Ship the new agent" in roadmap_html and "Agent in production" not in roadmap_html
    _assert_clean(_deck_text(report_mod.render_roadmap_pptx(data)), "the roadmap PPTX")

    inits = report_mod.build_initiative_list(db, None, YEAR)
    inits_html = report_mod.render_initiatives_html(inits)
    _assert_clean(inits_html, "the initiatives HTML")
    # Le titre et la description d'une initiative se lisent ici, avec la squad
    # qui y pose des jalons.
    assert "Cut the build time" in inits_html
    assert "Faster feedback for every squad of the tribe" in inits_html
    assert "Squad A" in inits_html
    _assert_clean(_deck_text(report_mod.render_initiatives_pptx(inits)), "the initiatives PPTX")

    dep = report_mod.build_dependencies_data(db, None, YEAR)
    assert dep["total"] > 0, "the fixture must produce a cross-tribe dependency to render"
    _assert_clean(report_mod.render_dependencies_html(dep), "the dependencies HTML")
    _assert_clean(_deck_text(report_mod.render_dependencies_pptx(dep)), "the dependencies PPTX")


def test_the_separators_were_replaced_and_not_simply_dropped(db, rich):
    """Removing the character must not remove the information with it."""
    _, viewer = rich
    html = report_mod.render_html(
        report_mod.build_report_data(db, None, YEAR, 7, lang="fr", viewer=viewer))

    # La dependance a sa propre ligne sous le titre du jalon, donc elle n'a plus
    # besoin de parentheses: ce qui compte est qu'elle soit toujours ecrite.
    assert "Dép. Tribe Two" in html
    assert "Vendor slipped a week" in html                 # key message survived
    assert ", 25%)" in html                                # budget overrun keeps both figures
    assert "(80%)" in html and "(125%)" in html            # consumed and forecast percentages
    assert "Année 2026, généré le" in html                 # header breadcrumb
