"""Initiatives after docs/41: the subjects of the year of a tribe, named by a tag,
across squads. Every jalon belongs to one."""
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.main import app
from app.models import Initiative, RoadmapItem, User, squad_contributors
from app.security import hash_password
from tests.conftest import initiative, login

YEAR = datetime.now(timezone.utc).year


def _as(email: str) -> TestClient:
    return login(TestClient(app), email)


def _create(client, seeded, tag, title=None, tribe="t1", year=YEAR):
    return client.post("/api/initiatives", json={"tribe_id": seeded[tribe], "year": year,
                                                 "tag": tag, "title": title or tag})


def _jalon(client, squad_id, init_id, quarter=1, title="J", status="on_track", month=None, year=YEAR):
    return client.post("/api/roadmap-items", json={"nature": "func", 
        "squad_id": squad_id, "year": year, "quarter": quarter, "month": month, "title": title,
        "status": status, "initiative_id": init_id})


def test_whoever_reports_creates_one_on_the_fly(db, seeded):
    contrib = User(email="contrib@test", display_name="C", role="member", tribe_id=seeded["t1"],
                   password_hash=hash_password("pw"))
    db.add(contrib)
    db.flush()
    db.execute(squad_contributors.insert().values(squad_id=seeded["squad_a"], user_id=contrib.id))
    db.commit()
    assert _create(_as(seeded["sl_a"]), seeded, "FinOps").status_code == 201
    assert _create(_as("contrib@test"), seeded, "Réseau").status_code == 201
    # A member who reports for no squad, or someone of another tribe: no.
    assert _create(_as(seeded["member"]), seeded, "Data").status_code == 403
    assert _create(_as(seeded["sl_a"]), seeded, "Data", tribe="t2").status_code == 403


def test_a_tag_is_unique_in_the_tribe_and_the_year_without_case_or_accents(db, seeded):
    tl = _as(seeded["tribe"])
    assert _create(tl, seeded, "Réseau").status_code == 201
    assert _create(tl, seeded, "  reseau ").status_code == 409
    assert _create(tl, seeded, "Réseau", year=YEAR + 1).status_code == 201
    assert _create(_as(seeded["tribe2"]), seeded, "Réseau", tribe="t2").status_code == 201


def test_only_the_tribe_leader_renames_and_saving_marks_it_reviewed(db, seeded):
    i = Initiative(tribe_id=seeded["t1"], year=YEAR, tag="Ancienne", title="Ancienne", needs_review=True)
    db.add(i)
    db.commit()
    assert _as(seeded["sl_a"]).put(f"/api/initiatives/{i.id}", json={"tag": "X"}).status_code == 403
    r = _as(seeded["tribe"]).put(f"/api/initiatives/{i.id}", json={"tag": "Socle", "title": "Le socle"})
    assert r.status_code == 200 and r.json()["tag"] == "Socle" and r.json()["needs_review"] is False


def test_a_jalon_needs_an_initiative_of_its_tribe_and_year(db, seeded):
    sl = _as(seeded["sl_a"])
    mine = initiative(seeded["t1"], YEAR)
    assert _jalon(sl, seeded["squad_a"], None).status_code == 422
    assert _jalon(sl, seeded["squad_a"], initiative(seeded["t2"], YEAR)).status_code == 400
    assert _jalon(sl, seeded["squad_a"], initiative(seeded["t1"], YEAR + 1)).status_code == 400
    # The month falls inside the quarter.
    assert _jalon(sl, seeded["squad_a"], mine, quarter=2, month=3).status_code == 422
    r = _jalon(sl, seeded["squad_a"], mine, quarter=2, month=5)
    assert r.status_code == 201 and r.json()["month"] == 5 and r.json()["initiative_tag"] == "Socle"
    # Moved to another quarter, the month that no longer holds goes.
    moved = sl.put(f"/api/roadmap-items/{r.json()['id']}", json={"quarter": 3})
    assert moved.status_code == 200 and moved.json()["month"] is None


def test_the_list_shows_the_jalons_of_every_squad(db, seeded):
    init = initiative(seeded["t1"], YEAR, "Bascule")
    _jalon(_as(seeded["sl_a"]), seeded["squad_a"], init, status="done")
    _jalon(_as(seeded["sl_b"]), seeded["squad_b"], init, quarter=3)
    rows = _as(seeded["member"]).get(f"/api/initiatives?year={YEAR}").json()
    row = next(r for r in rows if r["tag"] == "Bascule")
    assert row["jalon_count"] == 2 and row["squads"] == ["Squad A", "Squad B"]
    assert row["progress"] == 50


def test_merging_moves_the_jalons_and_deleting_needs_an_empty_one(db, seeded):
    a, b = initiative(seeded["t1"], YEAR, "Data"), initiative(seeded["t1"], YEAR, "Donnees")
    j = _jalon(_as(seeded["sl_a"]), seeded["squad_a"], b).json()["id"]
    tl = _as(seeded["tribe"])
    assert tl.delete(f"/api/initiatives/{b}").status_code == 409
    assert _as(seeded["sl_a"]).post(f"/api/initiatives/{b}/merge", json={"into_id": a}).status_code == 403
    r = tl.post(f"/api/initiatives/{b}/merge", json={"into_id": a})
    assert r.status_code == 200 and r.json()["jalon_count"] == 1
    db.expire_all()
    assert db.get(RoadmapItem, j).initiative_id == a and db.get(Initiative, b) is None
    assert tl.delete(f"/api/initiatives/{initiative(seeded['t1'], YEAR, 'Vide')}").status_code == 204


def test_the_tribe_leader_moves_one_jalon_to_the_right_initiative(db, seeded):
    a, b = initiative(seeded["t1"], YEAR, "Data"), initiative(seeded["t1"], YEAR, "Reseau")
    sl = _as(seeded["sl_a"])
    j1 = _jalon(sl, seeded["squad_a"], a, title="Lac").json()["id"]
    j2 = _jalon(sl, seeded["squad_a"], a, title="Firewall").json()["id"]
    tl = _as(seeded["tribe"])
    # Only the tribe leader (or the admin); the squad leader reassigns from the jalon window.
    assert sl.post(f"/api/initiatives/{b}/jalons", json={"jalon_ids": [j2]}).status_code == 403
    r = tl.post(f"/api/initiatives/{b}/jalons", json={"jalon_ids": [j2]})
    assert r.status_code == 200 and [j["id"] for j in r.json()["jalons"]] == [j2]
    db.expire_all()
    assert db.get(RoadmapItem, j1).initiative_id == a and db.get(RoadmapItem, j2).initiative_id == b
    # Never to another tribe or another year, never an unknown jalon.
    other_tribe = initiative(seeded["t2"], YEAR, "Data")
    other_year = initiative(seeded["t1"], YEAR + 1, "Data")
    assert _as(seeded["tribe2"]).post(f"/api/initiatives/{other_tribe}/jalons",
                                      json={"jalon_ids": [j1]}).status_code == 400
    assert tl.post(f"/api/initiatives/{other_year}/jalons", json={"jalon_ids": [j1]}).status_code == 400
    assert tl.post(f"/api/initiatives/{b}/jalons", json={"jalon_ids": [999999]}).status_code == 404
    db.expire_all()
    assert db.get(RoadmapItem, j1).initiative_id == a


def test_carrying_over_copies_the_open_jalons_into_the_first_quarter(db, seeded):
    init = initiative(seeded["t1"], YEAR, "Socle")
    sl = _as(seeded["sl_a"])
    _jalon(sl, seeded["squad_a"], init, title="Fait", status="done")
    _jalon(sl, seeded["squad_a"], init, quarter=4, title="Ouvert", status="at_risk")
    tl = _as(seeded["tribe"])
    r = tl.post(f"/api/initiatives/{init}/carry", json={"copy_open_jalons": True})
    assert r.status_code == 201
    nxt = r.json()
    assert nxt["year"] == YEAR + 1 and nxt["tag"] == "Socle" and nxt["carried_from_id"] == init
    assert [(j["title"], j["quarter"], j["status"]) for j in nxt["jalons"]] == [("Ouvert", 1, "at_risk")]
    # Once is enough.
    assert tl.post(f"/api/initiatives/{init}/carry", json={}).status_code == 409
    # The original keeps its year and both jalons.
    old = next(i for i in tl.get(f"/api/initiatives?year={YEAR}").json() if i["id"] == init)
    assert old["jalon_count"] == 2 and old["carried_to_id"] == nxt["id"]


def test_a_squad_moving_tribe_takes_its_jalons_to_the_same_tag(db, seeded):
    init = initiative(seeded["t1"], YEAR, "Reseau")
    j = _jalon(_as(seeded["sl_a"]), seeded["squad_a"], init).json()["id"]
    r = _as(seeded["admin"]).put(f"/api/squads/{seeded['squad_a']}", json={"tribe_id": seeded["t2"]})
    assert r.status_code == 200, r.text
    db.expire_all()
    target = db.get(Initiative, db.get(RoadmapItem, j).initiative_id)
    assert (target.tribe_id, target.year, target.tag, target.needs_review) == (seeded["t2"], YEAR, "Reseau", True)
