import pytest

from app import status as st
from app.report import build_report_data, render_html, render_pptx, send_due_weekly_reports
from tests.conftest import diffusion, jalon_initiative, login


def _init(db, tribe_id, year, tag="Socle"):
    """The initiative ``tag`` of a tribe and a year, in this session (every jalon
    belongs to one, docs/41)."""
    from app.models import Initiative
    found = db.query(Initiative).filter_by(tribe_id=tribe_id, year=year, tag=tag).first()
    if found is None:
        found = Initiative(tribe_id=tribe_id, year=year, tag=tag, title=tag)
        db.add(found)
        db.flush()
    return found.id


# ---- data + rendering ----------------------------------------------------------

def test_build_report_data_combines_scope(db, seeded):
    year = st.current_year_quarter()[0]
    data = build_report_data(db, None, year, 7)
    assert data["summary"]["squads_total"] == 3  # A, B (t1) + C (t2)
    names = {r["name"] for blk in data["tribes"] for r in blk["squads"]}
    assert {"Squad A", "Squad B", "Squad C"} <= names

    scoped = build_report_data(db, seeded["t1"], year, 7)
    assert scoped["summary"]["squads_total"] == 2
    scoped_names = {r["name"] for blk in scoped["tribes"] for r in blk["squads"]}
    assert "Squad C" not in scoped_names


def test_build_report_data_squad_ids_subset(db, seeded):
    year = st.current_year_quarter()[0]
    # Restrict a global report to a chosen subset of squads.
    data = build_report_data(db, None, year, 7, squad_ids=[seeded["squad_a"], seeded["squad_c"]])
    names = {r["name"] for blk in data["tribes"] for r in blk["squads"]}
    assert names == {"Squad A", "Squad C"}
    assert data["summary"]["squads_total"] == 2


def test_roadmap_pptx_endpoint_squad_ids(client, seeded):
    import pytest
    pytest.importorskip("pptx")
    login(client, seeded["admin"])
    r = client.get(f"/api/reports/roadmap.html?squad_ids={seeded['squad_a']}")
    assert r.status_code == 200
    assert "Squad A" in r.text and "Squad B" not in r.text


def test_dashboard_export_html_squad_selection(client, seeded):
    login(client, seeded["admin"])
    # Dashboard export honours the squad selection (same granularity as the roadmap).
    r = client.get(f"/api/reports/dashboard.html?squad_ids={seeded['squad_a']}")
    assert r.status_code == 200
    assert "Squad A" in r.text and "Squad B" not in r.text
    # Single-squad export (the squad-detail case).
    r2 = client.get(f"/api/reports/dashboard.html?squad_id={seeded['squad_b']}")
    assert r2.status_code == 200 and "Squad B" in r2.text


def test_dashboard_export_pptx(client, seeded):
    import pytest
    pytest.importorskip("pptx")
    login(client, seeded["admin"])
    r = client.get("/api/reports/dashboard.pptx")
    assert r.status_code == 200
    assert "presentationml" in r.headers["content-type"]
    assert r.content[:2] == b"PK"
    # Reliability: the deck is fully buffered, so it must ship with a
    # Content-Length (not chunked). Without it a mid-transfer TLS blip yields a
    # truncated, un-detectable download ("check your connection" in the browser).
    assert r.headers.get("content-length") == str(len(r.content))
    assert "chunked" not in r.headers.get("transfer-encoding", "").lower()


def test_dashboard_export_gated_by_dashboard_module(client, seeded):
    login(client, seeded["admin"])
    client.put("/api/admin/modules-config", json={"dashboard": {"enabled": False}})
    assert client.get("/api/reports/dashboard.html").status_code == 404
    client.put("/api/admin/modules-config", json={"dashboard": {"enabled": True}})


def test_render_html_contains_squads(db, seeded):
    year = st.current_year_quarter()[0]
    html = render_html(build_report_data(db, None, year, 7))
    assert "<table" in html
    assert "Squad A" in html
    assert "Rapport hebdomadaire" in html


def test_render_html_follows_lang(db, seeded):
    year = st.current_year_quarter()[0]
    fr = render_html(build_report_data(db, None, year, 7, lang="fr"))
    en = render_html(build_report_data(db, None, year, 7, lang="en"))
    assert "Rapport hebdomadaire" in fr and "Squad leader" in fr
    assert "Weekly report" in en and "Squad leader" in en
    assert "Rapport hebdomadaire" not in en


def test_weekly_html_endpoint_lang_query(client, seeded):
    login(client, seeded["admin"])
    r = client.get("/api/reports/weekly.html?lang=en")
    assert r.status_code == 200
    assert "Weekly report" in r.text and "Rapport hebdomadaire" not in r.text


def test_render_pptx_produces_valid_deck(db, seeded):
    pptx = pytest.importorskip("pptx")
    year = st.current_year_quarter()[0]
    data = build_report_data(db, None, year, 7)
    blob = render_pptx(data)
    assert blob[:2] == b"PK"  # zip/OOXML magic
    import io
    prs = pptx.Presentation(io.BytesIO(blob))
    n_squads = sum(len(blk["squads"]) for blk in data["tribes"])
    # Summary one-pager + one full detail slide per squad + the closing
    # "attention points" slide of the weekly report.
    assert len(prs.slides) == 1 + n_squads + 1


def _slide_texts(prs):
    return [sh.text_frame.text for sl in prs.slides for sh in sl.shapes if sh.has_text_frame]


def test_dashboard_pptx_never_silently_drops_squads(db, seeded):
    """Regression for the 40-slide cap: a large selection must yield one detail
    slide per squad - no squad the user picked may vanish from the deck."""
    pptx = pytest.importorskip("pptx")
    import io
    from app.models import Squad
    # Well past the historical cap of 40.
    for i in range(60):
        db.add(Squad(name=f"Extra {i:02d}", tribe_id=seeded["t1"], display_order=100 + i))
    db.commit()
    year = st.current_year_quarter()[0]
    data = build_report_data(db, None, year, 7)
    n = sum(len(blk["squads"]) for blk in data["tribes"])
    assert n >= 63
    prs = pptx.Presentation(io.BytesIO(render_pptx(data)))
    # The summary table continues over as many slides as it needs (14 squads on
    # the first, 20 on each next one), then exactly one detail slide per squad.
    summary = 1 + max(0, -(-(n - 14) // 20))
    # + the attention points, which continue over more slides when the list is long.
    assert len(prs.slides) >= summary + n + 1
    # Every squad appears somewhere in the deck (its own detail slide header).
    all_text = "\n".join(_slide_texts(prs))
    names = {r["name"] for blk in data["tribes"] for r in blk["squads"]}
    missing = {nm for nm in names if nm not in all_text}
    assert not missing, f"squads missing from deck: {missing}"


def test_dashboard_pptx_marks_omitted_squads_when_cap_hit(db, seeded, monkeypatch):
    """If the runaway guard is ever exceeded, the omitted squads are announced on
    a visible notice slide - never dropped without a trace."""
    pptx = pytest.importorskip("pptx")
    import io
    # The cap lives with the renderer that enforces it (app/reportpptx.py), so it
    # has to be patched there: patching app.report would rebind a re-exported
    # name the renderer never reads.
    import app.reportpptx as pptx_mod
    from app.models import Squad
    monkeypatch.setattr(pptx_mod, "_MAX_DETAIL_SLIDES", 4)
    for i in range(10):
        db.add(Squad(name=f"Over {i:02d}", tribe_id=seeded["t1"], display_order=200 + i))
    db.commit()
    year = st.current_year_quarter()[0]
    data = build_report_data(db, None, year, 7)
    n = sum(len(blk["squads"]) for blk in data["tribes"])
    prs = pptx.Presentation(io.BytesIO(render_pptx(data)))
    # 1 summary + 4 detail + the attention points (one slide or more) + 1 notice slide.
    assert len(prs.slides) >= 1 + 4 + 1 + 1
    notice = " ".join(sh.text_frame.text for sh in prs.slides[-1].shapes if sh.has_text_frame)
    assert str(n - 4) in notice and "autres squads" in notice


def test_render_roadmap_swimlane_pptx(db, seeded):
    pptx = pytest.importorskip("pptx")
    from app.report import render_roadmap_pptx
    import io
    year = st.current_year_quarter()[0]
    data = build_report_data(db, None, year, 7)
    prs = pptx.Presentation(io.BytesIO(render_roadmap_pptx(data)))
    # A light roadmap still fits on a single page.
    assert len(prs.slides) == 1
    texts = [sh.text_frame.text for sh in prs.slides[0].shapes if sh.has_text_frame]
    # Quarter headers (Q1..Q4 with the year) and the swimlane labels (squad names) are present.
    assert any(t == f"Q1 {year}" for t in texts) and any(t == f"Q4 {year}" for t in texts)
    names = {sq["name"] for blk in data["tribes"] for sq in blk["squads"]}
    assert names & set(texts)


def test_roadmap_pptx_many_squads_paginate_readably(db, seeded):
    """Past what one slide shows at a readable size, the roadmap continues on
    more slides: every squad and every milestone is there, nothing is counted
    away in "+N", and no text is smaller than 9 points."""
    pptx = pytest.importorskip("pptx")
    from app.report import render_roadmap_pptx
    from app.models import RoadmapItem, Squad
    import io
    year = st.current_year_quarter()[0]
    for i in range(20):
        s = Squad(name=f"Extra {i}", tribe_id=seeded["t1"], display_order=10 + i)
        db.add(s)
        db.flush()
        for k in range(12):
            db.add(RoadmapItem(squad_id=s.id, year=year, quarter=1 + k % 4, title=f"Jalon {i}-{k} de la squad",
                               initiative_id=_init(db, seeded["t1"], year, f"Theme {k % 3}"),
                               status="on_track"))
    db.commit()
    data = build_report_data(db, None, year, 7)
    prs = pptx.Presentation(io.BytesIO(render_roadmap_pptx(data)))
    assert len(prs.slides) > 1
    texts = " ".join(sh.text_frame.text for sl in prs.slides for sh in sl.shapes if sh.has_text_frame)
    for i in range(20):
        assert f"Extra {i}" in texts
        for k in range(12):
            assert f"Jalon {i}-{k} de la squad" in texts
    assert "autres" not in texts
    sizes = [r.font.size.pt for sl in prs.slides for sh in sl.shapes if sh.has_text_frame
             for p in sh.text_frame.paragraphs for r in p.runs if r.font.size is not None]
    assert min(sizes) >= 9, min(sizes)


def test_attention_points_continue_instead_of_counting_away(db, seeded):
    """Every squad in the attention list is named, on the slide or its sequels."""
    pptx = pytest.importorskip("pptx")
    from app.report import render_pptx
    from app.models import RoadmapItem, Squad
    import io
    year = st.current_year_quarter()[0]
    for i in range(30):
        s = Squad(name=f"Attention {i}", tribe_id=seeded["t1"], display_order=10 + i)
        db.add(s)
        db.flush()
        db.add(RoadmapItem(squad_id=s.id, year=year, quarter=1, title="Bloque", status="blocked",
                           initiative_id=_init(db, seeded["t1"], year)))
    db.commit()
    data = build_report_data(db, None, year, 7)
    prs = pptx.Presentation(io.BytesIO(render_pptx({**data, "doc": "weekly"})))
    texts = " ".join(sh.text_frame.text for sl in prs.slides for sh in sl.shapes if sh.has_text_frame)
    for i in range(30):
        assert f"Attention {i}" in texts, i


def test_dependencies_cross_tribe_only_and_no_drop(db, seeded):
    """The dependency deck keeps only cross-tribe dependencies and paginates so no
    milestone is dropped."""
    pptx = pytest.importorskip("pptx")
    import io
    from app.models import RoadmapItem
    from app.report import build_dependencies_data, render_dependencies_pptx
    year = st.current_year_quarter()[0]
    init = _init(db, seeded["t1"], year)
    # cross-tribe dep (squad A / t1 → tribe t2): kept
    db.add(RoadmapItem(squad_id=seeded["squad_a"], year=year, quarter=2, title="Dep vers T2",
                       owner="Alice", status="at_risk", release_stage="EA", initiative_id=init,
                       dependency_kind="tribe", dependency_tribe_id=seeded["t2"]))
    # same-tribe dep (A → B, both t1): excluded in cross_tribe mode
    db.add(RoadmapItem(squad_id=seeded["squad_a"], year=year, quarter=1, title="Interne",
                       status="on_track", release_stage="EA", initiative_id=init,
                       dependency_kind="squad", dependency_squad_id=seeded["squad_b"]))
    for i in range(45):  # force pagination across slides
        db.add(RoadmapItem(squad_id=seeded["squad_b"], year=year, quarter=(i % 4) + 1,
                           title=f"Besoin T2 #{i:02d}", owner=f"O{i}", status="on_track",
                           release_stage="EA", dependency_kind="tribe", dependency_tribe_id=seeded["t2"],
                           initiative_id=init))
    db.commit()

    data = build_dependencies_data(db, None, year, mode="cross_tribe")
    titles = {it["jalon"] for g in data["groups"] for it in g["items"]}
    assert "Dep vers T2" in titles and "Interne" not in titles  # same-tribe excluded
    assert data["total"] == 1 + 45
    # 'all' mode brings the internal dependency back.
    assert build_dependencies_data(db, None, year, mode="all")["total"] == data["total"] + 1

    prs = pptx.Presentation(io.BytesIO(render_dependencies_pptx(data)))
    all_text = "\n".join(_slide_texts(prs))
    missing = [t for t in titles if t[:40] not in all_text]
    assert not missing, f"dependencies dropped from deck: {missing}"


def test_dependencies_export_endpoints(client, seeded):
    pytest.importorskip("pptx")
    login(client, seeded["admin"])
    p = client.get("/api/reports/dependencies.pptx")
    assert p.status_code == 200 and "presentationml" in p.headers["content-type"] and p.content[:2] == b"PK"
    h = client.get("/api/reports/dependencies.html")
    assert h.status_code == 200
    assert ("Dépendances des jalons" in h.text) or ("Milestone dependencies" in h.text)


def test_the_dependencies_export_shows_dependencies_inside_a_tribe(client, seeded):
    """Le menu d'export ne demande pas de mode, donc c'est le defaut qui decide.

    Il valait « hors tribe uniquement », et une installation d'une seule tribu n'a
    par construction aucune dependance inter-tribu: le document s'ouvrait sur
    « Aucune dependance » alors que les jalons en portaient. Un document qui dit
    « aucune » est pire qu'un document vide, il repond a la question."""
    from app.models import RoadmapItem
    year = st.current_year_quarter()[0]
    login(client, seeded["admin"])
    r = client.post("/api/roadmap-items", json={"nature": "func", 
        "squad_id": seeded["squad_a"], "year": year, "quarter": 1,
        "initiative_id": jalon_initiative(seeded["squad_a"], year),
        "title": "Attend le socle de B", "release_stage": "GA", "status": "at_risk",
        "dependency_kind": "squad", "dependency_squad_id": seeded["squad_b"]})
    assert r.status_code == 201, r.text

    h = client.get("/api/reports/dependencies.html")
    assert h.status_code == 200
    assert "Attend le socle de B" in h.text
    assert "Aucune dépendance" not in h.text

    # Le mode reste disponible, et un document filtre doit dire qu'il l'est.
    f = client.get("/api/reports/dependencies.html?mode=cross_tribe")
    assert f.status_code == 200
    assert "Attend le socle de B" not in f.text
    assert "hors tribe uniquement" in f.text


# ---- config sanitization -------------------------------------------------------

def test_report_config_sanitizes(db, seeded):
    cfg = diffusion(db, None, **{
        "enabled": True,
        "copies": [{"type": "email", "value": "a@x.com"}, {"type": "email", "value": "bad"},
                   {"type": "email", "value": "b@y.com"}, {"type": "email", "value": "A@x.com"}],
        "weekdays": [99, 2, "x", 2], "hour": -3, "since_days": 999,
    })
    db.commit()
    assert [c["value"] for c in cfg["copies"]] == ["a@x.com", "b@y.com"]   # dedup + drop invalid
    assert cfg["weekdays"] == [2] and cfg["hour"] == 0 and cfg["since_days"] == 120
    assert diffusion(db, None)["enabled"] is True


# ---- automatic send gating -----------------------------------------------------

def test_send_due_skips_when_disabled(db, seeded):
    diffusion(db, None, enabled=False, recipients=["x@y.com"])
    db.commit()
    assert send_due_weekly_reports(db) == 0


def test_send_due_skips_without_smtp(db, seeded):
    # Enabled report but SMTP off → nothing sent.
    diffusion(db, None, enabled=True, weekdays=[0], hour=0, recipients=["x@y.com"])
    db.commit()
    assert send_due_weekly_reports(db) == 0


# ---- API endpoints -------------------------------------------------------------

def test_weekly_html_endpoint_admin(client, seeded):
    login(client, seeded["admin"])
    r = client.get("/api/reports/weekly.html")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "Squad A" in r.text


def test_weekly_pptx_endpoint_admin(client, seeded):
    pytest.importorskip("pptx")
    login(client, seeded["admin"])
    r = client.get("/api/reports/weekly.pptx")
    assert r.status_code == 200
    assert "presentationml" in r.headers["content-type"]
    assert r.content[:2] == b"PK"


def test_weekly_report_available_to_member_scoped(client, seeded):
    # Report export is available to any authenticated user, scoped to their tribe.
    login(client, seeded["member"])  # tribe 1
    r = client.get("/api/reports/weekly.html")
    assert r.status_code == 200
    assert "Squad C" not in r.text  # tribe 2 squad excluded


def test_weekly_report_squad_scope(client, seeded):
    login(client, seeded["sl_a"])  # leads squad A (tribe 1)
    r = client.get(f"/api/reports/weekly.html?squad_id={seeded['squad_a']}")
    assert r.status_code == 200
    assert "Squad A" in r.text and "Squad B" not in r.text
    # A squad outside the user's visibility is 404.
    assert client.get(f"/api/reports/weekly.html?squad_id={seeded['squad_c']}").status_code == 404


def test_tribe_leader_scoped_to_own_tribe(client, seeded):
    login(client, seeded["tribe"])  # tribe 1 leader
    r = client.get("/api/reports/weekly.html")
    assert r.status_code == 200
    assert "Squad C" not in r.text  # tribe 2 squad excluded


def test_report_config_admin_roundtrip(client, seeded):
    login(client, seeded["admin"])
    assert client.get("/api/admin/diffusions").json()["diffusions"] == []
    d = client.post("/api/admin/diffusions", json={"tribe_id": None, "name": "Direction"}).json()
    assert d["enabled"] is False
    out = client.put(f"/api/admin/diffusions/{d['id']}", json={
        "enabled": True, "copies": [{"type": "email", "value": "dir@x.com"}], "weekdays": [2], "hour": 9,
    }).json()
    assert out["enabled"] is True and out["weekdays"] == [2] and out["copies"][0]["value"] == "dir@x.com"


def test_report_config_forbidden_for_member(client, seeded):
    login(client, seeded["member"])
    assert client.get("/api/admin/diffusions").status_code == 403


def test_report_test_requires_smtp(client, seeded):
    login(client, seeded["admin"])
    d = client.post("/api/admin/diffusions", json={"tribe_id": None}).json()
    assert client.post(f"/api/admin/diffusions/{d['id']}/test", json={}).status_code == 400


def test_whats_new_since_last_report(db, seeded, monkeypatch):
    """First report establishes a baseline; the next one flags what changed, with
    a subject prefix; and 'only_when_changes' skips an unchanged send."""
    import datetime as dt
    from app import report as report_mod, status as st
    from app.smtpconfig import set_smtp
    from app.models import RoadmapItem
    from sqlalchemy import select

    set_smtp(db, {"enabled": True, "host": "smtp.local"})
    now = dt.datetime(2026, 1, 5, 9, 0, tzinfo=dt.timezone.utc)  # Monday
    year = st.current_year_quarter(now)[0]
    diffusion(db, None, enabled=True, recipients=["copil@test"], weekdays=[now.weekday()], hour=0)
    db.add(RoadmapItem(squad_id=seeded["squad_a"], year=year, quarter=1,
                       title="API v2", status="at_risk", release_stage="EA",
                       initiative_id=_init(db, seeded["t1"], year)))
    db.commit()

    caps: list[dict] = []
    monkeypatch.setattr(report_mod, "render_pptx", lambda d: b"")
    monkeypatch.setattr(
        "app.mail.send_email",
        lambda cfg, to, subject, body, attachment=None, html=False, cc=None, **k:
            (caps.append({"subject": subject, "body": body}) or True))

    # 1) First send → baseline, no "changes" prefix (first report).
    assert report_mod.send_due_weekly_reports(db, now=now) == 1
    assert "nouveauté" not in caps[-1]["subject"] and "[à jour]" not in caps[-1]["subject"]

    # 2) A milestone is delivered; a week later the report flags it.
    item = db.scalar(select(RoadmapItem).where(RoadmapItem.title == "API v2"))
    item.status = "done"
    db.commit()
    caps.clear()
    now2 = now + dt.timedelta(days=7)
    assert report_mod.send_due_weekly_reports(db, now=now2) == 1
    assert caps[-1]["subject"].startswith("[")           # e.g. "[2 nouveauté(s)] …"
    assert "API v2" in caps[-1]["body"] and "Livré" in caps[-1]["body"]

    # 3) Nothing changes; with only_when_changes the next send is skipped.
    diffusion(db, None, only_when_changes=True)
    caps.clear()
    now3 = now2 + dt.timedelta(days=7)
    assert report_mod.send_due_weekly_reports(db, now=now3) == 0
    assert caps == []


def _mailbox(db, monkeypatch):
    from app import report as report_mod
    from app.smtpconfig import set_smtp
    set_smtp(db, {"enabled": True, "host": "smtp.local"})
    db.commit()
    sent = []
    monkeypatch.setattr(report_mod, "render_pptx", lambda data: b"")
    monkeypatch.setattr("app.mail.send_email",
                        lambda cfg, to, subject, body, **k: sent.append((to, subject, body)) or True)
    return report_mod, sent


def test_send_now_to_squad_leaders(client, db, seeded, monkeypatch):
    report_mod, sent = _mailbox(db, monkeypatch)
    login(client, seeded["tribe"])
    assert client.post("/api/admin/report-config/send-squad-leaders", json={}).status_code == 403
    login(client, seeded["admin"])
    r = client.post(f"/api/admin/report-config/send-squad-leaders?tribe_id={seeded['t1']}", json={"squad_ids": []})
    assert r.status_code == 200, r.text
    assert r.json()["sent"] == 2                       # Squad A and B, tribe 1 only
    assert sorted(s[0] for s in sent) == ["sl_a@test", "sl_b@test"]


def test_no_otd_reaches_the_report(db, seeded):
    """The OTD is confidential (docs/41): it lives in the OTD menu only. A jalon
    carrying one is reported like any other, and nothing of the OTD follows it."""
    import datetime as dt
    import json
    from app.models import Otd, RoadmapItem
    year = st.current_year_quarter()[0]
    item = RoadmapItem(squad_id=seeded["squad_a"], year=year, quarter=1, title="Jalon engage",
                       status="on_track", initiative_id=_init(db, seeded["t1"], year))
    db.add(item)
    db.flush()
    db.add(Otd(tribe_id=seeded["t1"], year=year, squad_id=seeded["squad_a"], roadmap_item_id=item.id,
               description="Engagement confidentiel", budget_ref="BUD-SECRET",
               committed_date=dt.datetime(year, 1, 15, tzinfo=dt.timezone.utc)))
    db.commit()

    data = build_report_data(db, seeded["t1"], year, 7)
    assert "otd_late" not in data and "tribe_otds" not in data
    row = next(r for blk in data["tribes"] for r in blk["squads"] if r["name"] == "Squad A")
    assert "otds" not in row["detail"]
    dumped = json.dumps(data, default=str)
    assert "Engagement confidentiel" not in dumped and "BUD-SECRET" not in dumped
    html = render_html(data)
    assert "Jalon engage" in html
    assert "Engagement confidentiel" not in html and "BUD-SECRET" not in html and "OTD" not in html
