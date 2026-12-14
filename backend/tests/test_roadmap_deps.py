"""Structured milestone dependencies (squad | tribe | free text) + cross-reference,
and the initiative every milestone belongs to."""
from datetime import datetime, timezone

from tests.conftest import initiative, jalon_initiative, login

YEAR = datetime.now(timezone.utc).year


def _mk_item(client, squad_id, **extra):
    body = {"nature": "func", "squad_id": squad_id, "year": YEAR, "quarter": 1, "title": "J",
            "initiative_id": jalon_initiative(squad_id, YEAR, "Landing Zones"), **extra}
    r = client.post("/api/roadmap-items", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_every_milestone_belongs_to_an_initiative(client, seeded):
    login(client, seeded["admin"])
    sa = seeded["squad_a"]
    base = {"squad_id": sa, "year": YEAR, "quarter": 2, "title": "J"}
    # No initiative: rejected.
    assert client.post("/api/roadmap-items", json=base).status_code == 422
    # An initiative of another tribe, or of another year: rejected.
    other_tribe = initiative(seeded["t2"], YEAR, "Ailleurs")
    assert client.post("/api/roadmap-items", json={"nature": "func", **base, "initiative_id": other_tribe}).status_code == 400
    other_year = jalon_initiative(sa, YEAR + 1, "Plus tard")
    assert client.post("/api/roadmap-items", json={"nature": "func", **base, "initiative_id": other_year}).status_code == 400
    # The squad's tribe and the jalon's year: accepted, with its tag and title.
    mine = jalon_initiative(sa, YEAR, "Managed Services")
    out = _mk_item(client, sa, quarter=2, initiative_id=mine, month=5)
    assert out["initiative_id"] == mine
    assert out["initiative_tag"] == "Managed Services"
    assert out["month"] == 5
    assert "theme" not in out and "otd_id" not in out


def test_the_month_falls_inside_the_quarter(client, seeded):
    login(client, seeded["admin"])
    sa = seeded["squad_a"]
    r = client.post("/api/roadmap-items", json={"nature": "func", 
        "squad_id": sa, "year": YEAR, "quarter": 1, "title": "J", "month": 4,
        "initiative_id": jalon_initiative(sa, YEAR)})
    assert r.status_code == 422
    out = _mk_item(client, sa, quarter=1, month=3)
    assert out["month"] == 3
    # Left out, the month stays empty: the jalon is dated by its quarter only.
    assert _mk_item(client, sa, quarter=1)["month"] is None


def test_release_stage_roundtrip_and_default(client, seeded):
    login(client, seeded["admin"])
    # Default is EA when not provided.
    out = _mk_item(client, seeded["squad_a"], title="J1")
    assert out["release_stage"] == "EA"
    # GA is accepted and round-trips.
    ga = _mk_item(client, seeded["squad_a"], title="J2", release_stage="GA")
    assert ga["release_stage"] == "GA"
    # Editable via PUT.
    upd = client.put(f"/api/roadmap-items/{out['id']}", json={"release_stage": "GA"})
    assert upd.status_code == 200 and upd.json()["release_stage"] == "GA"


def test_release_stage_in_roadmap_export(client, seeded):
    login(client, seeded["admin"])
    _mk_item(client, seeded["squad_a"], title="Catalog GKE", release_stage="GA")
    r = client.get(f"/api/squads/{seeded['squad_a']}/roadmap.html")
    assert r.status_code == 200
    # The stage is rendered as a colour-coded GA label (gold EA / green GA).
    assert "Catalog GKE" in r.text and 'class="rm-ga">GA</span>' in r.text


def test_text_dependency_roundtrip(client, seeded):
    login(client, seeded["admin"])
    out = _mk_item(client, seeded["squad_a"], dependencies="some external thing", dependency_kind="text")
    assert out["dependency_kind"] == "text"
    assert out["dependency_label"] == "some external thing"
    assert out["dependency_squad_id"] is None and out["dependency_tribe_id"] is None


def test_squad_dependency_resolves_label_and_clears_others(client, seeded):
    login(client, seeded["admin"])
    out = _mk_item(client, seeded["squad_a"], dependency_kind="squad",
                   dependency_squad_id=seeded["squad_b"], dependency_tribe_id=seeded["t2"],
                   dependencies="ignored")
    assert out["dependency_kind"] == "squad"
    assert out["dependency_squad_id"] == seeded["squad_b"]
    assert out["dependency_label"] == "Squad B"
    # the non-matching reference is cleared by normalization
    assert out["dependency_tribe_id"] is None


def test_tribe_dependency_resolves_tribe_name(client, seeded):
    login(client, seeded["admin"])
    out = _mk_item(client, seeded["squad_a"], dependency_kind="tribe", dependency_tribe_id=seeded["t2"])
    assert out["dependency_label"] == "Tribe Two"
    assert out["dependency_squad_id"] is None


def test_incoming_dependents_endpoint(client, seeded):
    login(client, seeded["admin"])
    # Squad A's milestone depends on Squad B → Squad B should see it as incoming.
    _mk_item(client, seeded["squad_a"], title="A→B", dependency_kind="squad",
             dependency_squad_id=seeded["squad_b"], status="blocked")
    # Squad C (tribe 2) depends on tribe 1 → Squad A (tribe 1) sees it via tribe.
    _mk_item(client, seeded["squad_c"], title="C→T1", dependency_kind="tribe",
             dependency_tribe_id=seeded["t1"])

    # Squad B (tribe 1): the direct A→B dependency, plus the tribe-1 dependency C→T1.
    dep_b = {d["title"]: d for d in client.get(f"/api/squads/{seeded['squad_b']}/dependents?year={YEAR}").json()}
    assert dep_b["A→B"]["via"] == "squad" and dep_b["A→B"]["squad_name"] == "Squad A"
    assert dep_b["C→T1"]["via"] == "tribe"

    # Squad A (tribe 1): sees the tribe-1 dependency, but NOT A→B (which targets B).
    dep_a = {d["title"]: d for d in client.get(f"/api/squads/{seeded['squad_a']}/dependents?year={YEAR}").json()}
    assert dep_a.get("C→T1", {}).get("via") == "tribe"
    assert "A→B" not in dep_a


def test_squad_roadmap_pptx_export(client, seeded):
    import pytest
    pytest.importorskip("pptx")
    login(client, seeded["sl_a"])  # squad leader can export their squad's roadmap
    r = client.get(f"/api/squads/{seeded['squad_a']}/roadmap.pptx")
    assert r.status_code == 200
    assert "presentationml" in r.headers["content-type"]
    assert r.content[:2] == b"PK"
    # Out-of-scope squad (other tribe) is forbidden.
    assert client.get(f"/api/squads/{seeded['squad_c']}/roadmap.pptx").status_code == 403


def test_squad_roadmap_html_export(client, seeded):
    login(client, seeded["sl_a"])
    r = client.get(f"/api/squads/{seeded['squad_a']}/roadmap.html")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "Squad A" in r.text
    assert client.get(f"/api/squads/{seeded['squad_c']}/roadmap.html").status_code == 403


def test_jalons_are_squad_leader_only(client, seeded):
    """Milestones (jalons) are stewarded by the squad's OWN leader (or admin) -
    the tribe leader is deliberately excluded (assert_leads_squad)."""
    sa = seeded["squad_a"]
    body = {"nature": "func", "squad_id": sa, "year": YEAR, "quarter": 1, "title": "J",
            "initiative_id": jalon_initiative(sa, YEAR, "LZ")}

    # Squad leader of squad A: allowed.
    login(client, seeded["sl_a"])
    r = client.post("/api/roadmap-items", json=body)
    assert r.status_code == 201, r.text
    item_id = r.json()["id"]

    # Tribe leader (same tribe): denied create / update / delete.
    login(client, seeded["tribe"])
    assert client.post("/api/roadmap-items", json=body).status_code == 403
    assert client.put(f"/api/roadmap-items/{item_id}", json={"title": "x"}).status_code == 403
    assert client.delete(f"/api/roadmap-items/{item_id}").status_code == 403

    # Another squad's leader: denied (not their squad).
    login(client, seeded["sl_b"])
    assert client.post("/api/roadmap-items", json=body).status_code == 403

    # Admin: allowed.
    login(client, seeded["admin"])
    assert client.put(f"/api/roadmap-items/{item_id}", json={"title": "ok"}).status_code == 200


