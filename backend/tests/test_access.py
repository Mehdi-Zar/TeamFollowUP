"""SSO access-approval workflow: provisioning is pending until a manager validates,
and validation scope follows the approver's role."""
from app.models import User
from app.security import hash_password
from tests.conftest import login


def _pending(db, email="newbie@test", role="member"):
    u = User(email=email, display_name="Newbie", role=role, status="pending",
             password_hash=hash_password("pw"))
    db.add(u)
    db.commit()
    return u


def test_pending_user_is_authenticated_but_denied(client, seeded, db):
    _pending(db)
    login(client, "newbie@test")
    # /me works (so the SPA can show the pending screen)...
    me = client.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["status"] == "pending"
    # ...but every protected endpoint is denied with a machine-readable code.
    r = client.get("/api/dashboard")
    assert r.status_code == 403 and r.json()["detail"] == "access_pending"


def test_admin_sees_and_approves_request(client, seeded, db):
    u = _pending(db)
    login(client, seeded["admin"])
    reqs = client.get("/api/access-requests").json()
    assert any(x["email"] == "newbie@test" for x in reqs["requests"])
    assert set(reqs["roles"]) == {"admin", "tribe_leader", "squad_leader", "contributor", "member"}

    ok = client.post(f"/api/access-requests/{u.id}/approve",
                     json={"role": "member", "tribe_id": seeded["t1"]})
    assert ok.status_code == 200 and ok.json()["status"] == "active"

    # The now-active user can reach the app.
    login(client, "newbie@test")
    assert client.get("/api/dashboard").status_code == 200


def test_tribe_leader_scope(client, seeded, db):
    u = _pending(db)
    u.requested_tribe_id = seeded["t1"]   # the person said tribe 1 (docs/05)
    db.commit()
    login(client, seeded["tribe"])
    opts = client.get("/api/access-requests").json()
    assert set(opts["roles"]) == {"squad_leader", "contributor", "member"}
    assert opts["tribe_locked"] is True
    # Cannot grant admin.
    assert client.post(f"/api/access-requests/{u.id}/approve", json={"role": "admin"}).status_code == 403
    # Can grant member into their own tribe (tribe forced to theirs).
    ok = client.post(f"/api/access-requests/{u.id}/approve", json={"role": "member"})
    assert ok.status_code == 200
    assert ok.json()["status"] == "active" and ok.json()["tribe_id"] == seeded["t1"]


def test_a_squad_leader_does_not_review_access(client, seeded, db):
    """Accorder l'entree dans l'application n'est pas composer une equipe.

    Un squad leader validait autrefois un compte dans une de ses squads, sans
    pouvoir ni le revoquer ni le retablir: une file ou l'on ne peut qu'ajouter.
    Les gardiens sont ceux qui peuvent aussi reprendre, admin et tribe leader.
    """
    u = _pending(db)
    login(client, seeded["sl_a"])
    assert client.get("/api/access-requests").status_code == 403
    assert client.post(f"/api/access-requests/{u.id}/approve",
                       json={"role": "member", "squad_id": seeded["squad_a"]}).status_code == 403


def test_a_tribe_leader_places_into_one_of_their_squads(client, seeded, db):
    """Ce que le squad leader faisait remonte d'un cran, avec le meme resultat."""
    u = _pending(db)
    u.requested_tribe_id = seeded["t1"]   # declared while waiting (docs/05)
    db.commit()
    login(client, seeded["tribe"])
    opts = client.get("/api/access-requests").json()
    assert opts["roles"] == ["squad_leader", "contributor", "member"] and opts["can_deny"] is True

    ok = client.post(f"/api/access-requests/{u.id}/approve",
                     json={"role": "member", "squad_id": seeded["squad_a"]})
    assert ok.status_code == 200 and ok.json()["tribe_id"] == seeded["t1"]


def test_member_cannot_review(client, seeded, db):
    _pending(db)
    login(client, seeded["member"])
    assert client.get("/api/access-requests").status_code == 403


def test_deny_disables_and_blocks_login(client, seeded, db):
    u = _pending(db)
    login(client, seeded["admin"])
    assert client.post(f"/api/access-requests/{u.id}/deny").status_code == 200
    db.refresh(u)
    assert u.status == "disabled"
    # A disabled account can no longer log in.
    r = client.post("/api/auth/login", json={"email": "newbie@test", "password": "pw"})
    assert r.status_code == 403

    # Squad leaders cannot deny (gatekeeping reserved to admin / tribe leader).
    u2 = _pending(db, email="n2@test")
    login(client, seeded["sl_a"])
    assert client.post(f"/api/access-requests/{u2.id}/deny").status_code == 403


def test_approving_into_a_home_squad_puts_the_person_in_its_team(client, seeded, db):
    """Choisir la squad d'accueil sans rien ecrire dans son equipe laissait la
    personne absente de l'organigramme."""
    from app.models import Member
    u = _pending(db, email="oidc.user@test")
    login(client, seeded["admin"])
    ok = client.post(f"/api/access-requests/{u.id}/approve",
                     json={"role": "member", "squad_id": seeded["squad_a"]})
    assert ok.status_code == 200
    team = client.get(f"/api/squads/{seeded['squad_a']}").json()["members"]
    mine = [m for m in team if m["full_name"] == "Newbie"]
    assert len(mine) == 1
    line = db.get(Member, mine[0]["id"])
    assert line.user_id == u.id and line.email == "oidc.user@test"


def test_a_line_added_by_email_beforehand_is_reused_not_doubled(client, seeded, db):
    from app.models import Member
    u = _pending(db, email="early@test")
    db.add(Member(squad_id=seeded["squad_a"], full_name="Early Bird", email="early@test"))
    db.commit()
    login(client, seeded["admin"])
    assert client.post(f"/api/access-requests/{u.id}/approve",
                       json={"role": "member", "squad_id": seeded["squad_a"]}).status_code == 200
    lines = db.query(Member).filter(Member.squad_id == seeded["squad_a"],
                                    Member.email == "early@test").all()
    assert len(lines) == 1 and lines[0].user_id == u.id and lines[0].full_name == "Early Bird"


def test_a_contributor_is_named_contributor_of_their_squad(client, seeded, db):
    """Validated as contributor, the person is named contributor of the squad
    chosen: the role alone opened no reporting, so they landed contributor of
    nothing. Without a squad the validation is refused."""
    from app.models import Squad
    u = _pending(db)
    login(client, seeded["admin"])
    no_squad = client.post(f"/api/access-requests/{u.id}/approve",
                           json={"role": "contributor", "tribe_id": seeded["t1"]})
    assert no_squad.status_code == 400
    ok = client.post(f"/api/access-requests/{u.id}/approve",
                     json={"role": "contributor", "tribe_id": seeded["t1"], "squad_id": seeded["squad_a"]})
    assert ok.status_code == 200 and ok.json()["role"] == "contributor"
    db.expire_all()
    assert u.id in [x.id for x in db.get(Squad, seeded["squad_a"]).contributors]
    # And they can open that squad's reporting.
    login(client, "newbie@test")
    assert client.get(f"/api/squads/{seeded['squad_a']}").status_code == 200
