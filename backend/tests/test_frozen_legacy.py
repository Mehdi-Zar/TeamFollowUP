"""Submissions frozen in an older shape keep opening, as they were.

A submitted report is JSON in ``report_snapshots.payload`` and nothing ever
rewrites it. Reading one, though, goes through today's code: the squad's history,
the comparison between two submissions, and above all the documents "as of" a
date (dashboard, roadmap, weekly report, HTML and PPTX), which rebuild each squad
from the frozen JSON and draw it with the current renderers.

So every data-model change must keep reading the shapes already on file. The
payload below is the exact shape written by versions up to 4.10 (milestone
themes, OTDs linked through ``otd_id`` / ``squad_otd_id`` with a scope,
initiatives with an owner and a deadline, a comment per quarter). It is a literal
on purpose: it must never follow the code, it is what production holds.
"""
from __future__ import annotations

import datetime as dt

from app.models import ReportSnapshot
from tests.conftest import login

YEAR = 2026
SUBMITTED = dt.datetime(YEAR, 6, 12, 9, 30, tzinfo=dt.timezone.utc)

LEGACY_PAYLOAD_4_10 = {
    "year": YEAR,
    "roadmap_items": [
        {"id": 9001, "title": "Socle reseau pose", "quarter": 1, "status": "done",
         "release_stage": "GA", "release_stage_other": None, "owner": "Alice",
         "theme": "Landing zones", "initiative_id": None, "otd_id": 7001,
         "squad_otd_id": None, "dependency": None},
        {"id": 9002, "title": "Bascule des projets", "quarter": 2, "status": "at_risk",
         "release_stage": "EA", "release_stage_other": None, "owner": None,
         "theme": "Landing zones", "initiative_id": 8001, "otd_id": 7001,
         "squad_otd_id": 7002, "dependency": "Squad B"},
        {"id": 9003, "title": "Audit annuel", "quarter": 3, "status": "on_track",
         "release_stage": "NP", "release_stage_other": None, "owner": None,
         "theme": "Securite", "initiative_id": None, "otd_id": None,
         "squad_otd_id": None, "dependency": None},
    ],
    "squad": {"name": "Squad A", "leader": "SL A", "status": "at_risk", "annual_pct": 33,
              "mood": "mixed", "mood_at": "2026-06-01T00:00:00+00:00",
              "mood_comment": "Charge forte"},
    "otds": [
        {"id": 7001, "title": "Plateforme ouverte", "scope": "management",
         "date": "2026-06-30", "month": 5, "status": "at_risk", "owner": "SL A"},
        {"id": 7002, "title": "Bascule finie", "scope": "squad",
         "date": "2026-05-15", "month": 4, "status": "late", "owner": "SL A"},
    ],
    "initiatives": [{"id": 8001, "title": "Moderniser le socle", "owner": "Tribe",
                     "deadline": "2026-12-31"}],
    "key_messages": [{"kind": "alert", "text": "Retard fournisseur",
                      "created_at": "2026-06-10T08:00:00+00:00"}],
    "quarter_progress": {
        "1": {"progress_pct": 100, "comment": "Fini", "not_applicable": False},
        "2": {"progress_pct": 0, "comment": None, "not_applicable": False},
        "3": {"progress_pct": 0, "comment": None, "not_applicable": False},
        "4": {"progress_pct": 0, "comment": None, "not_applicable": True},
    },
    "kpis": [],
}


def _store(db, seeded, payload=None, when=SUBMITTED):
    snap = ReportSnapshot(squad_id=seeded["squad_a"], payload=payload or LEGACY_PAYLOAD_4_10,
                          submitted_at=when, cycle_label="Juin")
    db.add(snap)
    db.commit()
    return snap


def test_a_legacy_submission_opens_in_the_squad_history(client, db, seeded):
    snap = _store(db, seeded)
    login(client, seeded["admin"])
    r = client.get(f"/api/squads/{seeded['squad_a']}/snapshots/{snap.id}")
    assert r.status_code == 200, r.text
    titles = [i["title"] for i in r.json()["payload"]["roadmap_items"]]
    assert "Bascule des projets" in titles


def test_two_legacy_submissions_compare(client, db, seeded):
    older = dict(LEGACY_PAYLOAD_4_10, roadmap_items=LEGACY_PAYLOAD_4_10["roadmap_items"][:2])
    _store(db, seeded, older, SUBMITTED - dt.timedelta(days=7))
    snap = _store(db, seeded)
    login(client, seeded["admin"])
    r = client.get(f"/api/squads/{seeded['squad_a']}/snapshots/{snap.id}/compare")
    assert r.status_code == 200, r.text


def test_the_documents_of_a_legacy_date_still_render(client, db, seeded):
    """Dashboard, roadmap and weekly report, HTML and PPTX, as of the legacy date."""
    snap = _store(db, seeded)
    login(client, seeded["admin"])
    day = SUBMITTED.date().isoformat()
    stamp = snap.submitted_at.isoformat()
    sq = seeded["squad_a"]
    for url in (f"/api/reports/dashboard.html?year={YEAR}&as_of={day}",
                f"/api/reports/dashboard.pptx?year={YEAR}&as_of={day}",
                f"/api/reports/roadmap.html?year={YEAR}&as_of={day}",
                f"/api/reports/weekly.html?squad_id={sq}&year={YEAR}&as_of={stamp}",
                f"/api/reports/weekly.pptx?squad_id={sq}&year={YEAR}&as_of={stamp}"):
        r = client.get(url)
        assert r.status_code == 200, (url, r.text[:300])
    html = client.get(f"/api/reports/weekly.html?squad_id={sq}&year={YEAR}&as_of={stamp}").text
    assert "Bascule des projets" in html


def test_a_legacy_submission_shows_no_otd_and_keeps_its_themes_as_tags(client, db, seeded):
    """Since 5.0 (docs/41) the OTD is confidential: a submission frozen before it
    still holds OTDs, objectives and quarter comments, and none of them leaves the
    API or the documents. Its themes read as initiative tags."""
    snap = _store(db, seeded)
    login(client, seeded["admin"])
    sq = seeded["squad_a"]
    payload = client.get(f"/api/squads/{sq}/snapshots/{snap.id}").json()["payload"]
    assert "otds" not in payload
    for it in payload["roadmap_items"]:
        assert not any(k.startswith("otd") or k.endswith("otd_id") for k in it)
    assert {it.get("initiative_tag") for it in payload["roadmap_items"]} >= {"Landing zones", "Securite"}
    assert all("comment" not in q for q in payload["quarter_progress"].values())
    assert payload["initiatives"] == [{"id": 8001, "tag": "Moderniser le socle", "title": "Moderniser le socle"}] \
        or all(set(i) == {"id", "tag", "title"} for i in payload["initiatives"])
    stamp = snap.submitted_at.isoformat()
    html = client.get(f"/api/reports/weekly.html?squad_id={sq}&year={YEAR}&as_of={stamp}").text
    for secret in ("Plateforme ouverte", "Bascule finie", "OTD"):
        assert secret not in html, secret
