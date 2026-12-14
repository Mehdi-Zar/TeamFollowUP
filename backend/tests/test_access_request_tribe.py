"""Whose decision a pending access request is (docs/05): the tribe comes from the
organisation first, else from what the person declares while waiting. A tribe
leader only sees and decides the requests of their tribe; a request whose tribe
nobody knows is the administrators' alone."""
from app.models import Member, User
from app.security import hash_password
from tests.conftest import login


def _pending(db, email="arrivee@test"):
    u = User(email=email, display_name="Arrivee", role="member", status="pending",
             password_hash=hash_password("pw"))
    db.add(u)
    db.commit()
    return u


def _queue(client):
    return [r["email"] for r in client.get("/api/access-requests").json()["requests"]]


def test_unknown_tribe_is_the_administrators_alone(client, seeded, db):
    u = _pending(db)
    login(client, seeded["tribe"])
    assert "arrivee@test" not in _queue(client)
    assert client.post(f"/api/access-requests/{u.id}/approve", json={"role": "member"}).status_code == 403
    assert client.post(f"/api/access-requests/{u.id}/deny", json={}).status_code == 403
    login(client, seeded["admin"])
    row = next(r for r in client.get("/api/access-requests").json()["requests"] if r["email"] == "arrivee@test")
    assert row["request_tribe_id"] is None and row["request_source"] is None


def test_the_person_declares_their_tribe(client, seeded, db):
    u = _pending(db)
    login(client, "arrivee@test")
    mine = client.get("/api/access-requests/mine").json()
    assert mine["request"]["request_tribe_id"] is None and mine["tribes"]
    # A squad of another tribe is refused.
    assert client.put("/api/access-requests/mine",
                      json={"tribe_id": seeded["t1"], "squad_id": seeded["squad_c"]}).status_code == 400
    ok = client.put("/api/access-requests/mine", json={"tribe_id": seeded["t1"], "squad_id": seeded["squad_a"]})
    assert ok.status_code == 200 and ok.json()["request"]["request_source"] == "declared"
    # Tribe 1's leader sees it and decides it; tribe 2's does not.
    login(client, seeded["tribe2"])
    assert "arrivee@test" not in _queue(client)
    assert client.post(f"/api/access-requests/{u.id}/approve", json={"role": "member"}).status_code == 403
    login(client, seeded["tribe"])
    assert "arrivee@test" in _queue(client)
    assert client.post(f"/api/access-requests/{u.id}/approve", json={"role": "member"}).status_code == 200


def test_the_organisation_wins(client, seeded, db):
    """A leader already put the person's e-mail in a squad of tribe 1: the
    request is tribe 1's, whatever the person declares."""
    u = _pending(db)
    db.add(Member(squad_id=seeded["squad_a"], full_name="Arrivee", email="Arrivee@test"))
    db.commit()
    login(client, "arrivee@test")
    mine = client.get("/api/access-requests/mine").json()["request"]
    assert mine["request_source"] == "org" and mine["request_tribe_id"] == seeded["t1"]
    assert mine["request_squad_id"] == seeded["squad_a"]
    client.put("/api/access-requests/mine", json={"tribe_id": seeded["t2"]})
    login(client, seeded["tribe"])
    assert "arrivee@test" in _queue(client)
    login(client, seeded["tribe2"])
    assert "arrivee@test" not in _queue(client)


def test_an_administrator_routes_a_request(client, seeded, db):
    u = _pending(db)
    login(client, seeded["tribe"])
    assert client.post(f"/api/access-requests/{u.id}/route", json={"tribe_id": seeded["t1"]}).status_code == 403
    login(client, seeded["admin"])
    r = client.post(f"/api/access-requests/{u.id}/route", json={"tribe_id": seeded["t1"]})
    assert r.status_code == 200 and r.json()["request_tribe_id"] == seeded["t1"]
    login(client, seeded["tribe"])
    assert "arrivee@test" in _queue(client)
