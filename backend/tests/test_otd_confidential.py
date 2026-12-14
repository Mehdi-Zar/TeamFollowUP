"""The OTD after docs/41: one commitment on the date of one jalon, set by the tribe
leader, and confidential (it weighs on the squad leader's bonus).

Only /api/otds says anything about an OTD, and only to the admin, the tribe leader
of its tribe, and the leader and co-leaders of its squad. Everything else (the
jalon, the squad page, the reports, the exports, the submissions) says nothing,
to anyone: that is the leak test at the end.
"""
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app import status as st
from app.main import app
from app.models import Otd, RoadmapItem, Squad, User, squad_contributors
from app.security import hash_password
from tests.conftest import jalon_initiative, login

YEAR = datetime.now(timezone.utc).year
SECRET_DESC = "Engagement confidentiel de la direction"


def _as(email: str) -> TestClient:
    return login(TestClient(app), email)


def _jalon(client, squad_id, title="Bascule du socle", quarter=2, month=None):
    r = client.post("/api/roadmap-items", json={"nature": "func", 
        "squad_id": squad_id, "year": YEAR, "quarter": quarter, "month": month, "title": title,
        "initiative_id": jalon_initiative(squad_id, YEAR)})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _people(db, seeded):
    """A co-leader and a contributor on Squad A."""
    co = User(email="co_a@test", display_name="Co A", role="squad_leader", tribe_id=seeded["t1"],
              password_hash=hash_password("pw"))
    contrib = User(email="contrib_a@test", display_name="Contrib A", role="member", tribe_id=seeded["t1"],
                   password_hash=hash_password("pw"))
    db.add_all([co, contrib])
    db.flush()
    squad = db.get(Squad, seeded["squad_a"])
    squad.co_leaders.append(co)
    db.execute(squad_contributors.insert().values(squad_id=squad.id, user_id=contrib.id))
    db.commit()
    return co.email, contrib.email


def _commit(seeded, jalon_id, when=None):
    tl = _as(seeded["tribe"])
    r = tl.post("/api/otds", json={"roadmap_item_id": jalon_id,
                                   "committed_date": when or f"{YEAR}-06-30T00:00:00Z",
                                   "description": SECRET_DESC})
    assert r.status_code == 201, r.text
    return r.json()


def test_the_tribe_leader_commits_on_one_jalon_once(db, seeded):
    j = _jalon(_as(seeded["sl_a"]), seeded["squad_a"])
    otd = _commit(seeded, j)
    assert otd["squad_id"] == seeded["squad_a"] and otd["jalon"]["id"] == j
    assert otd["label"] == "Bascule du socle" and otd["can_edit"] is True
    # A jalon carries one OTD at most.
    again = _as(seeded["tribe"]).post("/api/otds", json={"roadmap_item_id": j,
                                                         "committed_date": f"{YEAR}-07-31T00:00:00Z"})
    assert again.status_code == 409
    # It is no longer a candidate.
    cands = _as(seeded["tribe"]).get(f"/api/otds/candidate-jalons?year={YEAR}").json()
    assert j not in [c["id"] for c in cands]


def test_only_the_tribe_leader_and_the_admin_set_an_otd(db, seeded):
    j = _jalon(_as(seeded["sl_a"]), seeded["squad_a"])
    body = {"roadmap_item_id": j, "committed_date": f"{YEAR}-06-30T00:00:00Z"}
    assert _as(seeded["sl_a"]).post("/api/otds", json=body).status_code == 403
    assert _as(seeded["tribe2"]).post("/api/otds", json=body).status_code == 403   # another tribe
    assert _as(seeded["admin"]).post("/api/otds", json=body).status_code == 201


def test_who_sees_an_otd(db, seeded):
    co, contrib = _people(db, seeded)
    otd = _commit(seeded, _jalon(_as(seeded["sl_a"]), seeded["squad_a"]))
    path = f"/api/otds?year={YEAR}"
    seen = {who: [o["id"] for o in _as(who).get(path).json()["items"]]
            for who in (seeded["admin"], seeded["tribe"], seeded["sl_a"], co,
                        seeded["sl_b"], contrib, seeded["member"], seeded["tribe2"])}
    for who in (seeded["admin"], seeded["tribe"], seeded["sl_a"], co):
        assert seen[who] == [otd["id"]], who
    for who in (seeded["sl_b"], contrib, seeded["member"], seeded["tribe2"]):
        assert seen[who] == [], who
        # Not even its existence: a 404, not a 403.
        assert _as(who).get(f"/api/otds/{otd['id']}").status_code == 404
    access = {who: _as(who).get("/api/otds/access").json()["visible"]
              for who in (seeded["sl_a"], co, contrib, seeded["member"])}
    assert access == {seeded["sl_a"]: True, co: True, contrib: False, seeded["member"]: False}


def test_the_squad_leadership_declares_the_delivery_and_nothing_else(db, seeded):
    co, contrib = _people(db, seeded)
    otd = _commit(seeded, _jalon(_as(seeded["sl_a"]), seeded["squad_a"]))
    url = f"/api/otds/{otd['id']}"
    # The co-leader declares the delivery, on time.
    r = _as(co).put(url + "/delivery", json={"delivered_on": f"{YEAR}-06-20T00:00:00Z"})
    assert r.status_code == 200 and r.json()["status"] == "delivered"
    # Late by the day.
    r = _as(seeded["sl_a"]).put(url + "/delivery", json={"delivered_on": f"{YEAR}-07-01T00:00:00Z"})
    assert r.json()["status"] == "delivered_late"
    # The squad does not move the date or cancel; a contributor does nothing.
    assert _as(seeded["sl_a"]).put(url, json={"committed_date": f"{YEAR}-12-31T00:00:00Z"}).status_code == 403
    assert _as(contrib).put(url + "/delivery", json={"not_delivered": True}).status_code == 404
    assert _as(seeded["sl_b"]).put(url + "/delivery", json={"not_delivered": True}).status_code == 404


def test_moving_the_date_keeps_the_first_one(db, seeded):
    otd = _commit(seeded, _jalon(_as(seeded["sl_a"]), seeded["squad_a"]))
    r = _as(seeded["tribe"]).put(f"/api/otds/{otd['id']}", json={"committed_date": f"{YEAR}-09-30T00:00:00Z"})
    assert r.status_code == 200
    assert r.json()["initial_committed_date"].startswith(f"{YEAR}-06-30")
    assert r.json()["shift_days"] == 92


def test_cancelling_needs_a_reason_and_leaves_the_rate(db, seeded):
    otd = _commit(seeded, _jalon(_as(seeded["sl_a"]), seeded["squad_a"]))
    url = f"/api/otds/{otd['id']}"
    assert _as(seeded["tribe"]).put(url, json={"cancelled": True}).status_code == 400
    r = _as(seeded["tribe"]).put(url, json={"cancelled": True, "cancel_reason": "Abandon du projet"})
    assert r.json()["status"] == "cancelled"
    assert st.otd_rate(["cancelled", "delivered", "late"]) == {"due": 2, "on_time": 1, "pct": 50}


def test_the_status_follows_the_jalon_and_the_date():
    def otd(committed, quarter=2, month=None, status="on_track", done_at=None):
        jalon = RoadmapItem(year=YEAR, quarter=quarter, month=month, status=status, done_at=done_at, title="J")
        return Otd(committed_date=committed, jalon=jalon, frozen=False)
    now = datetime(YEAR, 3, 1, tzinfo=timezone.utc)
    end_june = datetime(YEAR, 6, 30, tzinfo=timezone.utc)
    assert st.otd_status(otd(end_june), now) == "on_track"
    # The jalon is planned after the date: at risk from now on.
    assert st.otd_state(otd(datetime(YEAR, 5, 31, tzinfo=timezone.utc), month=6), now)["reasons"] \
        == ["planned_after_date"]
    # Blocked jalon: at risk.
    assert st.otd_status(otd(end_june, status="blocked"), now) == "at_risk"
    # Date passed, jalon not done: late.
    assert st.otd_status(otd(end_june), datetime(YEAR, 7, 2, tzinfo=timezone.utc)) == "late"


def test_a_jalon_with_an_otd_cannot_be_deleted(db, seeded):
    j = _jalon(_as(seeded["sl_a"]), seeded["squad_a"])
    otd = _commit(seeded, j)
    sl = _as(seeded["sl_a"])
    r = sl.delete(f"/api/roadmap-items/{j}")
    assert r.status_code == 409
    # The refusal names no OTD: the squad's contributors may get it too.
    assert SECRET_DESC not in r.text
    assert _as(seeded["tribe"]).delete(f"/api/otds/{otd['id']}").status_code == 204
    assert sl.delete(f"/api/roadmap-items/{j}").status_code == 204


def test_a_frozen_otd_keeps_its_date_but_takes_a_delivery(db, seeded):
    o = Otd(tribe_id=seeded["t1"], year=YEAR, squad_id=seeded["squad_a"], title="Ancien engagement",
            committed_date=datetime(YEAR, 3, 31, tzinfo=timezone.utc), frozen=True,
            frozen_snapshot={"status": "late", "reasons": ["past_due"], "jalons": []})
    db.add(o)
    db.commit()
    url = f"/api/otds/{o.id}"
    tl = _as(seeded["tribe"])
    assert tl.get(url).json()["status"] == "late"
    assert tl.put(url, json={"committed_date": f"{YEAR}-12-31T00:00:00Z"}).status_code == 409
    r = _as(seeded["sl_a"]).put(url + "/delivery", json={"delivered_on": f"{YEAR}-03-30T00:00:00Z"})
    assert r.status_code == 200 and r.json()["status"] == "delivered"


def test_the_otd_exports_hold_only_what_the_list_shows(db, seeded):
    _commit(seeded, _jalon(_as(seeded["sl_a"]), seeded["squad_a"], title="Jalon de A"))
    _commit(seeded, _jalon(_as(seeded["sl_b"]), seeded["squad_b"], title="Jalon de B"))
    for fmt in ("xlsx", "pptx"):
        r = _as(seeded["sl_a"]).get(f"/api/otds/export.{fmt}?year={YEAR}")
        assert r.status_code == 200 and len(r.content) > 1000
    html = _as(seeded["sl_a"]).get(f"/api/otds/export.html?year={YEAR}").text
    assert "Jalon de A" in html and "Jalon de B" not in html
    tl_html = _as(seeded["tribe"]).get(f"/api/otds/export.html?year={YEAR}").text
    assert "Jalon de A" in tl_html and "Jalon de B" in tl_html
    assert "Jalon de A" not in _as(seeded["member"]).get(f"/api/otds/export.html?year={YEAR}").text


def test_nothing_outside_the_otd_menu_tells_an_otd(db, seeded):
    """The leak test: with an OTD on one of its jalons, a contributor of the squad
    reads the squad page, its jalons, its history, the reports and the exports,
    and finds no trace of it. Neither does the squad leader outside /api/otds."""
    co, contrib = _people(db, seeded)
    sl = _as(seeded["sl_a"])
    j = _jalon(sl, seeded["squad_a"], title="Jalon tenu")
    otd = _commit(seeded, j)
    sl.post(f"/api/squads/{seeded['squad_a']}/snapshots", json={"year": YEAR})
    snaps = sl.get(f"/api/squads/{seeded['squad_a']}/snapshots").json()
    paths = [
        f"/api/squads/{seeded['squad_a']}",
        f"/api/squads/{seeded['squad_a']}/snapshots",
        f"/api/squads/{seeded['squad_a']}/snapshots/{snaps[0]['id']}",
        f"/api/initiatives?year={YEAR}",
        f"/api/dashboard?year={YEAR}",
        f"/api/reports/weekly.html?year={YEAR}",
        f"/api/reports/dashboard.html?year={YEAR}",
        f"/api/reports/dashboard.html?year={YEAR}&squad_id={seeded['squad_a']}",
        f"/api/reports/roadmap.html?year={YEAR}",
        f"/api/initiatives/report.html?year={YEAR}",
    ]
    for who in (contrib, seeded["sl_a"], seeded["tribe"]):
        c = _as(who)
        for path in paths:
            r = c.get(path)
            if r.status_code != 200:
                continue
            text = r.text
            assert SECRET_DESC not in text, (who, path)
            assert f"{YEAR}-06-30" not in text, (who, path)
            assert '"otd' not in text.lower() and "otd_id" not in text, (who, path)
    item = sl.get(f"/api/squads/{seeded['squad_a']}").json()
    assert all("otd" not in k for r in item.get("roadmap_items", []) for k in r)
    assert otd["id"]


def test_the_delivery_date_decides_by_the_day():
    committed = datetime(2026, 3, 10, tzinfo=timezone.utc)
    assert st.delivery_status("delivered", datetime(2026, 3, 10, 18, tzinfo=timezone.utc), committed) == "delivered"
    assert st.delivery_status("delivered", datetime(2026, 3, 11, tzinfo=timezone.utc), committed) == "delivered_late"
    # A late declaration whose date says otherwise follows the date.
    assert st.delivery_status("delivered_late", datetime(2026, 3, 1, tzinfo=timezone.utc), committed) == "delivered"
    # Without a date, what was declared stays.
    assert st.delivery_status("delivered_late", None, committed) == "delivered_late"
    assert st.delivery_status("not_delivered", datetime(2026, 1, 1, tzinfo=timezone.utc), committed) == "not_delivered"


def test_the_otd_follows_its_jalon_to_another_year(db, seeded):
    sl = _as(seeded["sl_a"])
    j = _jalon(sl, seeded["squad_a"])
    otd = _commit(seeded, j)
    nxt = jalon_initiative(seeded["squad_a"], YEAR + 1)
    r = sl.put(f"/api/roadmap-items/{j}", json={"year": YEAR + 1, "initiative_id": nxt})
    assert r.status_code == 200, r.text
    tl = _as(seeded["tribe"])
    assert [o["id"] for o in tl.get(f"/api/otds?year={YEAR + 1}").json()["items"]] == [otd["id"]]
    assert tl.get(f"/api/otds?year={YEAR}").json()["items"] == []
