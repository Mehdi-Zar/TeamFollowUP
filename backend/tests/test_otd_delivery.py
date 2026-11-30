"""La livraison d'un OTD, declaree par la personne qui fait le reporting.

Une date de livraison decide du statut, au jour pres : livre si elle tombe au
plus tard a la date promise, livre en retard apres. Les jalons restent
facultatifs : un OTD sans jalon se livre aussi. Pour un engagement management,
le reporting de la squad concernee declare la livraison et choisit ses jalons,
sans toucher au reste de l'engagement ni a la part des autres squads.
"""
from datetime import datetime, timezone
from types import SimpleNamespace as NS

from app import status as st
from tests.conftest import login

YEAR = datetime.now(timezone.utc).year


def _day(m, d):
    return f"{YEAR}-{m:02d}-{d:02d}T00:00:00Z"


def _jalon(client, squad_id):
    r = client.post("/api/roadmap-items", json={"squad_id": squad_id, "year": YEAR, "quarter": 1,
                                                "title": "J", "theme": "LZ"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_the_delivery_date_decides_by_the_day():
    committed = datetime(2026, 3, 10, tzinfo=timezone.utc)
    assert st.delivery_status("delivered", datetime(2026, 3, 10, 18, tzinfo=timezone.utc), committed) == "delivered"
    assert st.delivery_status("delivered", datetime(2026, 3, 11, tzinfo=timezone.utc), committed) == "delivered_late"
    # A late declaration whose date says otherwise follows the date.
    assert st.delivery_status("delivered_late", datetime(2026, 3, 1, tzinfo=timezone.utc), committed) == "delivered"
    # Without a date, what was declared stays.
    assert st.delivery_status("delivered_late", None, committed) == "delivered_late"
    assert st.delivery_status("not_delivered", datetime(2026, 1, 1, tzinfo=timezone.utc), committed) == "not_delivered"
    otd = NS(cancelled_at=None, declared_status="delivered", declared_on=datetime(2026, 4, 1, tzinfo=timezone.utc),
             carried_to=None)
    assert st.otd_state([], committed, otd=otd) == {"status": "delivered_late", "reasons": ["declared"]}


def test_a_squad_otd_without_milestone_is_delivered_by_its_reporter(client, seeded):
    login(client, seeded["sl_a"])
    o = client.post("/api/otds", json={"tribe_id": seeded["t1"], "year": YEAR, "title": "Sans jalon",
                                       "scope": "squad", "squad_id": seeded["squad_a"],
                                       "committed_date": _day(3, 10)}).json()
    r = client.put(f"/api/otds/{o['id']}/delivery", json={"delivered_on": _day(3, 10), "note": "ok"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "delivered" and r.json()["declared_note"] == "ok"
    r = client.put(f"/api/otds/{o['id']}/delivery", json={"delivered_on": _day(3, 12)})
    assert r.json()["status"] == "delivered_late" and r.json()["declared_on"].startswith(f"{YEAR}-03-12")
    # Moving the committed date later turns it on time again.
    r = client.put(f"/api/otds/{o['id']}", json={"committed_date": _day(3, 31)})
    assert r.json()["status"] == "delivered" and r.json()["declared_status"] == "delivered"
    r = client.put(f"/api/otds/{o['id']}/delivery", json={"not_delivered": True, "delivered_on": _day(3, 1)})
    assert r.json()["status"] == "not_delivered" and r.json()["declared_on"] is None
    # Cleared: back to the computed status.
    r = client.put(f"/api/otds/{o['id']}/delivery", json={})
    assert r.json()["declared_status"] is None and r.json()["status"] != "not_delivered"
    # Another squad's leader does not declare it.
    login(client, seeded["sl_b"])
    assert client.put(f"/api/otds/{o['id']}/delivery", json={"delivered_on": _day(3, 1)}).status_code == 403


def test_the_squad_reporter_delivers_a_management_otd_set_on_the_squad(client, seeded):
    login(client, seeded["tribe"])
    o = client.post("/api/otds", json={"tribe_id": seeded["t1"], "year": YEAR, "title": "Mgmt",
                                       "squad_id": seeded["squad_a"], "committed_date": _day(6, 30)}).json()
    login(client, seeded["sl_a"])
    r = client.put(f"/api/otds/{o['id']}/delivery", json={"delivered_on": _day(6, 20)})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "delivered"
    # The rest of the commitment stays with the tribe leader.
    assert client.put(f"/api/otds/{o['id']}", json={"title": "detourne"}).status_code == 403
    assert client.delete(f"/api/otds/{o['id']}").status_code == 403
    # A squad it does not concern declares nothing, nor does a plain member.
    for who in ("sl_b", "member"):
        login(client, seeded[who])
        assert client.put(f"/api/otds/{o['id']}/delivery", json={"delivered_on": _day(6, 1)}).status_code == 403


def test_the_squad_reporter_picks_its_milestones_without_touching_the_others(client, seeded):
    login(client, seeded["sl_a"])
    ja = _jalon(client, seeded["squad_a"])
    login(client, seeded["sl_b"])
    jb = _jalon(client, seeded["squad_b"])
    login(client, seeded["tribe"])
    o = client.post("/api/otds", json={"tribe_id": seeded["t1"], "year": YEAR, "title": "Mgmt",
                                       "squad_id": seeded["squad_a"], "committed_date": _day(6, 30)}).json()
    assert client.put(f"/api/otds/{o['id']}/jalons", json={"jalon_ids": [jb]}).status_code == 200

    login(client, seeded["sl_a"])
    r = client.put(f"/api/otds/{o['id']}/jalons", json={"jalon_ids": [ja], "squad_id": seeded["squad_a"]})
    assert r.status_code == 200, r.text
    assert {j["id"] for j in r.json()["jalons"]} == {ja, jb}
    # Squad B's milestone is not theirs to pick, even through their own squad.
    assert client.put(f"/api/otds/{o['id']}/jalons",
                      json={"jalon_ids": [ja, jb], "squad_id": seeded["squad_a"]}).status_code == 400
    # Without a squad, the whole set stays with the tribe leader.
    assert client.put(f"/api/otds/{o['id']}/jalons", json={"jalon_ids": [ja]}).status_code == 403
    # Emptying their part leaves squad B's.
    r = client.put(f"/api/otds/{o['id']}/jalons", json={"jalon_ids": [], "squad_id": seeded["squad_a"]})
    assert {j["id"] for j in r.json()["jalons"]} == {jb}

    # Squad B's leader may not pick for a commitment set on squad A.
    login(client, seeded["sl_b"])
    assert client.put(f"/api/otds/{o['id']}/jalons",
                      json={"jalon_ids": [jb], "squad_id": seeded["squad_b"]}).status_code == 403
