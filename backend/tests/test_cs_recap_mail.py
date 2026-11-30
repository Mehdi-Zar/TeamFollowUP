"""The Customer Success recap as a diffusion of Administration > Reports by email
(app/csrecap.py, docs/37): the tribe's CS leaders in "To", the other recipients in
copy, the projects of the stages chosen, the opening text of the diffusion, and
"New" for what came in since the last scheduled send."""
import datetime as dt

from app import report as report_mod
from app.mailplan import plan_for
from app.models import CsJournalEntry
from app.reportconfig import create_diffusion, get_diffusion
from tests.conftest import login

MONDAY = dt.datetime(2026, 9, 21, 9, tzinfo=dt.timezone.utc)


def _enable(client):
    login(client, "admin@test")
    assert client.put("/api/admin/modules-config", json={"customer_success": {"enabled": True}}).status_code == 200


def _mailbox(db, monkeypatch):
    from app.smtpconfig import set_smtp
    set_smtp(db, {"enabled": True, "host": "smtp.local"})
    db.commit()
    sent = []
    monkeypatch.setattr("app.mail.send_email",
                        lambda cfg, to, subject, body, cc=None, attachment=None, **k:
                        sent.append({"to": to, "cc": sorted(cc or []), "subject": subject, "body": body}) or True)
    return sent


def _project(client, tid, **kw):
    r = client.post("/api/cs/projects", json={"tribe_id": tid, "title": "Projet", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def _recap(db, seeded, **cfg):
    d = create_diffusion(db, seeded["t1"], {"enabled": True, "weekdays": [0], "hour": 0, "content": "cs", **cfg})
    db.commit()
    return d


def test_the_recap_goes_to_the_cs_leaders_with_copies(client, db, seeded):
    _enable(client)
    login(client, "tribe@test")
    client.post("/api/cs/leaders", json={"tribe_id": seeded["t1"], "user_id": seeded["sl_a_id"]})
    client.post("/api/cs/leaders", json={"tribe_id": seeded["t1"], "user_id": seeded["member_id"], "kind": "editor"})
    d = _recap(db, seeded, copies=[{"type": "email", "value": "client@x.io", "content": "tribe"}])
    [mail] = plan_for(db, get_diffusion(db, d["id"]))
    assert mail["kind"] == "cs" and mail["docs"] == []
    to = sorted(r["email"] for r in mail["recipients"] if r["role"] == "to")
    assert to == ["sl_a@test", "tribe@test"]  # leaders, not the CS contributors
    assert [r["email"] for r in mail["recipients"] if r["role"] == "cc"] == ["client@x.io"]
    # Without the CS leaders, the copies are the recipients.
    d = _recap(db, seeded, cs_leaders=False, copies=[{"type": "email", "value": "client@x.io", "content": "tribe"}])
    [mail] = plan_for(db, get_diffusion(db, d["id"]))
    assert [(r["email"], r["role"]) for r in mail["recipients"]] == [("client@x.io", "to")]


def test_preview_is_the_recap_with_its_own_intro_and_stages(client, db, seeded):
    _enable(client)
    tid = seeded["t1"]
    p = _project(client, tid, title="Alpha", requesters="Personne A", cost_code="CC-DEMO",
                 build_amount=7000, billing="paid")
    _project(client, tid, title="Beta", stage="closed")
    client.post(f"/api/cs/projects/{p['id']}/journal",
                json={"kind": "proposal", "date": "2026-09-24", "text": "7 000 € HT <b>build</b>"})
    client.post(f"/api/cs/projects/{p['id']}/journal",
                json={"kind": "note", "date": "2026-09-25", "text": "petite relance"})
    client.post(f"/api/cs/projects/{p['id']}/items", json={"kind": "blocker", "label": "Dérogation"})
    cfg = {"tribe_id": tid, "content": "cs", "cs_intro": "Bonjour,\n\nRécap des sujets <IA>."}
    r = client.post("/api/admin/diffusions/preview", json={"cfg": cfg})
    assert r.status_code == 200, r.text
    out = r.json()
    html = out["html"]
    assert out["subject"].startswith("Customer Success, ") and out["docs"] == []
    assert "En résumé" in html and "CC-DEMO" in html and "En attente : Dérogation" in html
    assert "&lt;b&gt;build&lt;/b&gt;" in html and "<b>build</b>" not in html and "&lt;IA&gt;" in html
    assert "petite relance" not in html          # a note is not in the recap by default
    assert "Proposition (24/09)" in html
    assert "Beta" not in html                    # closed: out of the recap by default
    assert "Nouveau" not in html                 # never sent: nothing reads "new"
    assert chr(0x2014) not in html and chr(0xB7) not in html
    # The stages chosen narrow it.
    html = client.post("/api/admin/diffusions/preview",
                       json={"cfg": {**cfg, "cs_stages": ["closed"]}}).json()["html"]
    assert "Beta" in html and "Alpha" not in html
    # The editor's choices hold the stages and the tribe's opening text.
    ch = client.get("/api/admin/diffusions/choices", params={"tribe_id": tid}).json()["cs"]
    assert "closed" in [s["key"] for s in ch["stages"]] and "closed" not in ch["default_stages"]


def test_a_scheduled_send_marks_what_is_new(client, db, seeded, monkeypatch):
    _enable(client)
    sent = _mailbox(db, monkeypatch)
    tid = seeded["t1"]
    p = _project(client, tid, title="Alpha")
    r = client.post(f"/api/cs/projects/{p['id']}/journal", json={"kind": "decision", "text": "Lancement"}).json()
    db.get(CsJournalEntry, r["id"]).created_at = MONDAY - dt.timedelta(days=1)
    db.commit()
    _recap(db, seeded, only_when_changes=True)
    assert report_mod.send_due_weekly_reports(db, MONDAY) == 1
    assert sent[0]["to"] == "tribe@test" and "Lancement" in sent[0]["body"] and "Nouveau" not in sent[0]["body"]
    # Nothing new: "only when there is something new" sends nothing.
    sent.clear()
    assert report_mod.send_due_weekly_reports(db, MONDAY + dt.timedelta(days=7)) == 0
    # An entry after the last send reads "Nouveau".
    r = client.post(f"/api/cs/projects/{p['id']}/journal", json={"kind": "decision", "text": "GO"}).json()
    e = db.get(CsJournalEntry, r["id"])
    e.created_at = MONDAY + dt.timedelta(days=8)
    db.commit()
    assert report_mod.send_due_weekly_reports(db, MONDAY + dt.timedelta(days=14)) == 1
    assert sent[0]["body"].count("Nouveau") == 1


def test_the_recap_needs_the_module_and_a_tribe(client, db, seeded):
    login(client, "admin@test")
    client.put("/api/admin/modules-config", json={"customer_success": {"enabled": False}})
    r = client.post("/api/admin/diffusions", json={"tribe_id": seeded["t1"], "content": "cs"})
    assert r.status_code == 400
    _enable(client)
    r = client.post("/api/admin/diffusions", json={"tribe_id": None, "content": "cs"})
    assert r.status_code == 200 and r.json()["content"] == "report"
    r = client.post("/api/admin/diffusions", json={"tribe_id": seeded["t1"], "content": "cs"})
    assert r.status_code == 200 and r.json()["content"] == "cs"


def test_the_old_recap_window_is_gone(client, seeded):
    _enable(client)
    assert client.get("/api/cs/recap.html", params={"tribe_id": seeded["t1"]}).status_code in (404, 405)
