"""Customer Success designations (docs/37): a CS leader designates other leaders
and CS contributors; a CS contributor creates, updates and deletes every project of
the tribe, without the settings, the designations or the backup."""
from app.models import CsLeader, User
from tests.conftest import login


def _enable(client):
    login(client, "admin@test")
    assert client.put("/api/admin/modules-config", json={"customer_success": {"enabled": True}}).status_code == 200


def _designate(client, tid, uid, kind="leader"):
    r = client.post("/api/cs/leaders", json={"tribe_id": tid, "user_id": uid, "kind": kind})
    assert r.status_code == 201, r.text
    return r.json()


def test_designated_leader_designates_leaders_and_contributors(client, seeded):
    _enable(client)
    t1 = seeded["t1"]
    login(client, "tribe@test")
    _designate(client, t1, seeded["sl_a_id"])
    login(client, "sl_a@test")
    out = _designate(client, t1, seeded["member_id"], "editor")
    kinds = {l["user_id"]: l["kind"] for l in out["leaders"]}
    assert kinds[seeded["member_id"]] == "editor" and kinds[seeded["sl_a_id"]] == "leader"
    assert out["can_designate"] is True
    # The other tribe stays closed to them.
    r = client.post("/api/cs/leaders", json={"tribe_id": seeded["t2"], "user_id": seeded["member_id"]})
    assert r.status_code == 403


def test_contributor_has_full_crud_but_no_settings(client, seeded):
    _enable(client)
    t1 = seeded["t1"]
    login(client, "tribe@test")
    _designate(client, t1, seeded["member_id"], "editor")
    other = client.post("/api/cs/projects", json={"tribe_id": t1, "title": "Du responsable"}).json()
    login(client, "member@test")
    me = client.get("/api/auth/me/permissions").json()["customer_success"]
    assert me["manage"] and me["manage_tribe_ids"] == [t1] and not me["run"]
    # Create, read, update, delete: their own project and anybody else's.
    p = client.post("/api/cs/projects", json={"tribe_id": t1, "title": "Nouveau"})
    assert p.status_code == 201, p.text
    assert p.json()["can_manage"] is True and p.json()["can_run"] is False
    assert len(client.get("/api/cs/projects", params={"tribe_id": t1}).json()) == 2
    assert client.put(f"/api/cs/projects/{other['id']}", json={"title": "Renommé"}).status_code == 200
    assert client.post(f"/api/cs/projects/{other['id']}/journal", json={"text": "Point"}).status_code == 201
    assert client.delete(f"/api/cs/projects/{other['id']}").status_code == 204
    assert [x["id"] for x in client.get("/api/cs/trash", params={"tribe_id": t1}).json()] == [other["id"]]
    assert client.post(f"/api/cs/trash/{other['id']}/restore").status_code == 200
    # Not theirs: settings, designations, erasing for good, the backup.
    assert client.put("/api/cs/settings", params={"tribe_id": t1}, json={"stale_days": 3}).status_code == 403
    assert client.post("/api/cs/leaders", json={"tribe_id": t1, "user_id": seeded["sl_b_id"]}).status_code == 403
    client.delete(f"/api/cs/projects/{other['id']}")
    assert client.delete(f"/api/cs/trash/{other['id']}").status_code == 403
    assert client.get("/api/cs/backup.json.gz", params={"tribe_id": t1}).status_code == 403


def test_kind_changes_and_withdrawal(client, seeded, db):
    _enable(client)
    t1 = seeded["t1"]
    login(client, "tribe@test")
    _designate(client, t1, seeded["member_id"], "editor")
    _designate(client, t1, seeded["member_id"], "leader")
    row = db.query(CsLeader).filter(CsLeader.user_id == seeded["member_id"]).one()
    db.refresh(row)
    assert row.kind == "leader"
    assert client.delete(f"/api/cs/leaders/{seeded['member_id']}", params={"tribe_id": t1}).status_code == 200
    login(client, "member@test")
    assert client.post("/api/cs/projects", json={"tribe_id": t1, "title": "x"}).status_code == 403


def test_tribe_leader_cannot_be_made_a_contributor_and_bad_kind(client, seeded, db):
    _enable(client)
    tl = db.query(User).filter(User.email == "tribe@test").one()
    login(client, "admin@test")
    r = client.post("/api/cs/leaders", json={"tribe_id": seeded["t1"], "user_id": tl.id, "kind": "editor"})
    assert r.status_code == 400
    r = client.post("/api/cs/leaders", json={"tribe_id": seeded["t1"], "user_id": seeded["member_id"], "kind": "boss"})
    assert r.status_code == 400


def test_designated_leader_cannot_withdraw_the_tribe_leader_default(client, seeded, db):
    _enable(client)
    tl = db.query(User).filter(User.email == "tribe@test").one()
    login(client, "tribe@test")
    _designate(client, seeded["t1"], seeded["sl_a_id"])
    login(client, "sl_a@test")
    assert client.delete(f"/api/cs/leaders/{tl.id}", params={"tribe_id": seeded["t1"]}).status_code == 403
