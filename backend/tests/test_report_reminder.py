"""The reporting reminder (app/reportreminder.py, docs/40).

A tribe's weekly report can remind, on a chosen morning, the leaders of the
squads not updated since the report was last sent. One mail per person, the
tribe leader is not reminded, and the evening report names the squads still
not updated.
"""
import datetime as dt

from app import report as report_mod
from app import reportreminder as rr
from app.models import ReportSend, ReportSnapshot, Squad, User
from app.reportconfig import create_diffusion, get_diffusion
from tests.conftest import login

# Thursday 24 September 2026. Paris is UTC+2: 06:00 UTC is 8h00, 16:00 UTC is 18h00.
THU_8 = dt.datetime(2026, 9, 24, 6, 0, tzinfo=dt.timezone.utc)
THU_18 = dt.datetime(2026, 9, 24, 16, 0, tzinfo=dt.timezone.utc)
LAST_THU = THU_18 - dt.timedelta(days=7)


def _mailbox(db, monkeypatch):
    from app.smtpconfig import set_smtp
    set_smtp(db, {"enabled": True, "host": "smtp.local"})
    db.commit()
    sent = []
    monkeypatch.setattr(report_mod._Sender, "deck", lambda self, kind, mail, data: b"x")
    monkeypatch.setattr("app.mail.send_email",
                        lambda cfg, to, subject, body, cc=None, attachment=None, **k:
                        sent.append({"to": to, "subject": subject, "body": body}) or True)
    return sent


def _diffusion(db, seeded, **cfg):
    """Thursday 18h00, reminder Thursday 8h00, already sent last Thursday."""
    d = create_diffusion(db, seeded["t1"], {"enabled": True, "weekdays": [3], "hour": 18,
                                            "reminder_enabled": True, **cfg})
    db.add(ReportSend(diffusion_id=d["id"], at=LAST_THU, trigger="schedule", sent=1, attempted=1))
    db.commit()
    return d


def _submit(db, squad_id, at):
    db.add(ReportSnapshot(squad_id=squad_id, payload={}, cycle_label="S", submitted_at=at))
    db.commit()


def _to(sent):
    return sorted(m["to"] for m in sent)


def test_defaults_thursday_8h_off(db, seeded):
    d = create_diffusion(db, seeded["t1"], {})
    assert (d["reminder_enabled"], d["reminder_weekday"], d["reminder_hour"], d["reminder_minute"]) == \
        (False, 3, 8, 0)


def test_the_leaders_of_squads_not_updated_are_reminded_once(db, seeded, monkeypatch):
    sent = _mailbox(db, monkeypatch)
    _diffusion(db, seeded)
    _submit(db, seeded["squad_a"], LAST_THU + dt.timedelta(days=2))   # A updated this week
    assert rr.send_due_reminders(db, THU_8 - dt.timedelta(minutes=5)) == 0   # not yet 8h00
    assert rr.send_due_reminders(db, THU_8) == 1
    assert _to(sent) == ["sl_b@test"]                                 # not A, not the tribe leader
    body = sent[0]["body"]
    assert "Squad B" in body and "Squad A" not in body
    assert "18h00" in sent[0]["subject"]
    # Once a day, whatever the ticks.
    assert rr.send_due_reminders(db, THU_8 + dt.timedelta(hours=1)) == 0
    assert db.query(ReportSend).filter_by(trigger="reminder").count() == 1


def test_one_mail_per_person_for_all_their_squads(db, seeded, monkeypatch):
    sent = _mailbox(db, monkeypatch)
    sl_a = db.query(User).filter_by(email="sl_a@test").one()
    db.get(Squad, seeded["squad_b"]).leader_user_id = sl_a.id
    db.commit()
    _diffusion(db, seeded)
    assert rr.send_due_reminders(db, THU_8) == 1
    assert _to(sent) == ["sl_a@test"]
    assert "Squad A" in sent[0]["body"] and "Squad B" in sent[0]["body"]


def test_contributors_only_when_asked(db, seeded, monkeypatch):
    sent = _mailbox(db, monkeypatch)
    member = db.query(User).filter_by(email="member@test").one()
    squad = db.get(Squad, seeded["squad_a"])
    squad.contributors.append(member)
    db.commit()
    d = _diffusion(db, seeded)
    rr.send_due_reminders(db, THU_8)
    assert "member@test" not in _to(sent)
    sent.clear()
    cfg = get_diffusion(db, d["id"])
    from app.reportconfig import save_diffusion
    save_diffusion(db, {**cfg, "reminder_contributors": True, "last_reminder_day": ""})
    db.commit()
    rr.send_due_reminders(db, THU_8 + dt.timedelta(hours=1))
    assert "member@test" in _to(sent)


def test_nothing_when_off_paused_or_already_sent(db, seeded, monkeypatch):
    sent = _mailbox(db, monkeypatch)
    _diffusion(db, seeded, reminder_enabled=False)
    assert rr.send_due_reminders(db, THU_8) == 0
    d = _diffusion(db, seeded, enabled=False)
    assert rr.send_due_reminders(db, THU_8) == 0
    assert sent == [] and get_diffusion(db, d["id"])["last_reminder_day"] == ""


def test_the_evening_report_names_the_squads_still_not_updated(db, seeded, monkeypatch):
    sent = _mailbox(db, monkeypatch)
    _diffusion(db, seeded)
    rr.send_due_reminders(db, THU_8)
    _submit(db, seeded["squad_a"], THU_8 + dt.timedelta(hours=2))     # A follows the reminder
    sent.clear()
    assert report_mod.send_due_weekly_reports(db, THU_18) == 1
    body = sent[0]["body"]
    assert "Non mises à jour malgré la relance : Squad B." in body
    # Next cycle: no reminder sent yet, no line.
    sent.clear()
    report_mod.send_due_weekly_reports(db, THU_18 + dt.timedelta(days=7))
    assert "malgré la relance" not in sent[0]["body"]


def test_preview_and_remind_now(client, db, seeded, monkeypatch):
    sent = _mailbox(db, monkeypatch)
    d = _diffusion(db, seeded)
    login(client, seeded["tribe"])
    r = client.get(f"/api/admin/diffusions/{d['id']}/reminder")
    assert r.status_code == 200, r.text
    assert sorted(p["email"] for p in r.json()["people"]) == ["sl_a@test", "sl_b@test"]
    r = client.post(f"/api/admin/diffusions/{d['id']}/reminder/send-now")
    assert r.status_code == 200 and r.json()["sent"] == 2
    assert _to(sent) == ["sl_a@test", "sl_b@test"]
