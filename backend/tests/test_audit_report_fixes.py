"""Fixes found by the backend audit: each test names the defect it guards.

Spreadsheet formulas in two exports, the dated documents (KPIs, nature, average),
the scheduled mails (partial refusals, retries, stale settings written back), a
bad address stopping every later mail, the copies by address of a tribe's
diffusion, the absences of a report without squads, the "what's new" of two
jalons with the same title, and the feed notices to closed accounts.
"""
from __future__ import annotations

import datetime as dt
import io

from sqlalchemy import select

from app import report as report_mod
from app import reportreminder as rr
from app.models import (Initiative, Kpi, ReportBaseline, ReportSend, ReportSnapshot, RoadmapItem, User)
from app.reportconfig import (create_diffusion, delete_diffusion, get_diffusion, mark_diffusion,
                              normalize, save_diffusion)
from tests.conftest import login

# Thursday 24 September 2026, Paris UTC+2: 16:00 UTC is 18h00, 06:00 UTC is 8h00.
THU_18 = dt.datetime(2026, 9, 24, 16, 0, tzinfo=dt.timezone.utc)
THU_8 = dt.datetime(2026, 9, 24, 6, 0, tzinfo=dt.timezone.utc)


# ----- 1. formulas in the exports ----------------------------------------------

def test_the_otd_export_title_is_never_a_formula():
    from openpyxl import load_workbook

    from app.otdexport import _xlsx
    blob = _xlsx('=HYPERLINK("http://x")', ["A"], [["=1+1"]], "rate")
    ws = load_workbook(io.BytesIO(blob)).active
    assert ws["A1"].data_type != "f" and ws["A1"].value == '=HYPERLINK("http://x")'


def test_the_finance_workbook_is_never_a_formula(client, seeded, monkeypatch):
    from openpyxl import load_workbook
    monkeypatch.setattr("app.routers.cs._today", lambda: dt.date(2026, 6, 15))
    monkeypatch.setattr("app.routers.csfinance._today", lambda: dt.date(2026, 6, 15))
    login(client, "admin@test")
    assert client.put("/api/admin/modules-config", json={"customer_success": {"enabled": True}}).status_code == 200
    login(client, "tribe@test")
    r = client.post("/api/cs/projects", json={"tribe_id": seeded["t1"], "title": "=1+1", "build_amount": 100})
    assert r.status_code == 201, r.text
    r = client.get("/api/cs/finance.xlsx", params={"tribe_id": seeded["t1"], "year": 2026})
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    cells = [c for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value == "=1+1"]
    assert cells and all(c.data_type != "f" for c in cells)


# ----- 2 and 3. a dated document ----------------------------------------------

def _seed_two_squads(client, db, seeded):
    """Squad A: a tech jalon and a KPI, submitted. Squad B: nothing planned, submitted."""
    from app.modulesconfig import set_modules
    set_modules(db, {"squad_content": {"enabled": True, "roadmap": True, "kpis": True}})
    login(client, seeded["admin"])
    init = Initiative(tribe_id=seeded["t1"], year=2026, tag="Socle", title="Socle")
    db.add(init)
    db.flush()
    db.add(RoadmapItem(squad_id=seeded["squad_a"], year=2026, quarter=1, title="Tech", status="done",
                       nature="tech", initiative_id=init.id))
    db.add(Kpi(squad_id=seeded["squad_a"], name="Dispo", unit="%", current_value=99, target_value=99.9))
    db.commit()
    for sid in (seeded["squad_a"], seeded["squad_b"]):
        r = client.post(f"/api/squads/{sid}/snapshots", json={"year": 2026})
        assert r.status_code == 201, r.text
    return r.json()["submitted_at"][:10]


def test_a_dated_document_keeps_kpis_nature_and_the_live_average(client, db, seeded):
    from app.reportasof import freeze_report_data
    day = _seed_two_squads(client, db, seeded)
    viewer = db.scalar(select(User).where(User.email == seeded["admin"]))
    live = report_mod.build_report_data(db, seeded["t1"], 2026, 7, viewer=viewer, lang="fr")
    past = freeze_report_data(db, report_mod.build_report_data(db, seeded["t1"], 2026, 7, viewer=viewer,
                                                               lang="fr"), day)
    row = next(r for b in past["tribes"] for r in b["squads"] if r["name"] == "Squad A")
    det = row["detail"]
    assert [k["name"] for k in det["kpis"]] == ["Dispo"]
    assert set(det["kpis"][0]) == {"name", "unit", "current", "target", "trend"}
    items = [it for qd in det["quarters"] for it in qd["items"]]
    assert items[0]["nature"] == "tech" and items[0]["waits"] == []
    assert "budget_enabled" in det
    # Squad B planned nothing: out of the average, as in the live report.
    assert past["summary"]["avg_progress"] == live["summary"]["avg_progress"]


def test_an_older_submission_takes_the_nature_of_today(client, db, seeded):
    from app.reportasof import _detail_from_payload
    payload = {"year": 2026, "roadmap_items": [{"id": 7, "title": "T", "quarter": 1, "status": "done"}]}
    live = {"quarters": [{"q": 1, "items": [{"id": 7, "nature": "func"}]}]}
    det = _detail_from_payload(payload, 2026, live)
    assert det["quarters"][0]["items"][0]["nature"] == "func"


def test_the_nature_frozen_late_is_not_a_pending_change(client, db, seeded):
    """A submission made before the nature was frozen: no change to submit."""
    _seed_two_squads(client, db, seeded)
    snap = db.scalars(select(ReportSnapshot).where(ReportSnapshot.squad_id == seeded["squad_a"])).first()
    payload = dict(snap.payload)
    payload["roadmap_items"] = [{k: v for k, v in it.items() if k != "nature"} for it in payload["roadmap_items"]]
    snap.payload = payload
    db.commit()
    r = client.get(f"/api/squads/{seeded['squad_a']}/snapshots/pending", params={"year": 2026})
    assert r.status_code == 200 and r.json()["changed"]["roadmap"] is False


# ----- 4, 5, 6 and 13. the scheduled mails ------------------------------------

def _smtp(db):
    from app.smtpconfig import set_smtp
    set_smtp(db, {"enabled": True, "host": "smtp.local"})
    db.commit()


def _mailbox(db, monkeypatch, refuse=lambda to, subject: False):
    _smtp(db)
    sent = []
    monkeypatch.setattr(report_mod._Sender, "deck", lambda self, kind, mail, data: b"x")

    def fake(cfg, to, subject, body, cc=None, attachment=None, **k):
        if refuse(to, subject):
            return False
        sent.append({"to": to, "subject": subject})
        return True
    monkeypatch.setattr("app.mail.send_email", fake)
    return sent


def _squad_mails(db, seeded):
    return create_diffusion(db, seeded["t1"], {"enabled": True, "weekdays": [3], "hour": 18,
                                               "leader_tribe": False, "leader_squads": True})


def test_a_partial_refusal_retries_only_the_refused_mail(db, seeded, monkeypatch):
    state = {"refuse": True}
    sent = _mailbox(db, monkeypatch, lambda to, s: state["refuse"] and "Squad B" in s)
    d = _squad_mails(db, seeded)
    db.commit()
    assert report_mod.send_due_weekly_reports(db, THU_18) == 1
    assert [m["subject"] for m in sent if "Squad A" in m["subject"]]
    cfg = get_diffusion(db, d["id"])
    assert cfg["last_sent_day"] == "" and cfg["retry_day"] == "2026-09-24"
    keys = {b.scope_key for b in db.query(ReportBaseline).all()}
    assert len(keys) == 1  # only the delivered mail moved its baseline
    # Not at every tick: the next try waits for the hour.
    assert report_mod.send_due_weekly_reports(db, THU_18 + dt.timedelta(minutes=10)) == 0
    state["refuse"] = False
    assert report_mod.send_due_weekly_reports(db, THU_18 + dt.timedelta(hours=1)) == 1
    assert sum("Squad A" in m["subject"] for m in sent) == 1   # never sent twice
    assert sum("Squad B" in m["subject"] for m in sent) == 1
    cfg = get_diffusion(db, d["id"])
    assert cfg["last_sent_day"] == "2026-09-24" and cfg["retry_day"] == ""


def test_the_scheduler_does_not_undo_an_edit_or_bring_back_a_deleted_diffusion(db, seeded, monkeypatch):
    d = create_diffusion(db, seeded["t1"], {"enabled": True, "name": "Old"})
    db.commit()
    stale = dict(d)
    save_diffusion(db, normalize(get_diffusion(db, d["id"]), {"name": "New"}))
    db.commit()
    assert mark_diffusion(db, stale["id"], last_sent_day="2026-09-24")
    cfg = get_diffusion(db, d["id"])
    assert cfg["name"] == "New" and cfg["last_sent_day"] == "2026-09-24"
    delete_diffusion(db, d["id"])
    db.commit()
    assert mark_diffusion(db, stale["id"], last_sent_day="2026-09-25") is False
    assert get_diffusion(db, d["id"]) is None


def _reminder(db, seeded):
    d = create_diffusion(db, seeded["t1"], {"enabled": True, "weekdays": [3], "hour": 18,
                                            "reminder_enabled": True})
    db.add(ReportSend(diffusion_id=d["id"], at=THU_18 - dt.timedelta(days=7), trigger="schedule",
                      sent=1, attempted=1))
    db.commit()
    return d


def test_a_refused_reminder_retries_hourly_and_is_noted_once(db, seeded, monkeypatch):
    _mailbox(db, monkeypatch, lambda to, s: True)
    d = _reminder(db, seeded)
    for minutes in range(0, 60 * 3, 5):
        rr.send_due_reminders(db, THU_8 + dt.timedelta(minutes=minutes))
    rows = db.query(ReportSend).filter_by(diffusion_id=d["id"], trigger="reminder").all()
    assert len(rows) == 1 and rows[0].sent == 0


def test_a_partial_reminder_reaches_the_others_later_without_repeating(db, seeded, monkeypatch):
    state = {"refuse": True}
    sent = _mailbox(db, monkeypatch, lambda to, s: state["refuse"] and to == "sl_b@test")
    d = _reminder(db, seeded)
    assert rr.send_due_reminders(db, THU_8) == 1
    assert [m["to"] for m in sent] == ["sl_a@test"]
    cfg = get_diffusion(db, d["id"])
    assert cfg["last_reminder_day"] == "" and cfg["reminder_retry_day"] == "2026-09-24"
    state["refuse"] = False
    assert rr.send_due_reminders(db, THU_8 + dt.timedelta(hours=1)) == 1
    assert sorted(m["to"] for m in sent) == ["sl_a@test", "sl_b@test"]
    assert get_diffusion(db, d["id"])["last_reminder_day"] == "2026-09-24"


# ----- 8. a bad address -------------------------------------------------------

def test_a_header_injection_fails_one_mail_only():
    from app.mail import last_error, send_email
    assert send_email({"enabled": True, "host": "127.0.0.1", "port": 1}, "a@b\nBcc: x@y", "s", "b") is False
    assert last_error()


def test_a_copy_address_with_a_newline_is_dropped(db, seeded):
    d = create_diffusion(db, None, {"copies": [{"type": "email", "value": "a@b.c\nBcc: evil@x.y"},
                                               {"type": "email", "value": "ok@b.c"}]})
    assert [c["value"] for c in d["copies"]] == ["ok@b.c"]


def test_one_failing_diffusion_does_not_stop_the_next(db, seeded, monkeypatch):
    _mailbox(db, monkeypatch)
    first = _squad_mails(db, seeded)
    second = _squad_mails(db, seeded)
    db.commit()
    real = report_mod._send_schedule

    def boom(db_, smtp, cfg, now):
        if cfg["id"] == first["id"]:
            raise RuntimeError("render failed")
        return real(db_, smtp, cfg, now)
    monkeypatch.setattr(report_mod, "_send_schedule", boom)
    assert report_mod.send_due_weekly_reports(db, THU_18) == 2
    assert get_diffusion(db, second["id"])["last_sent_day"] == "2026-09-24"


# ----- 9. copies by address of a tribe's diffusion ------------------------------

def test_a_tribe_leader_cannot_add_an_outside_address(client, db, seeded):
    d = create_diffusion(db, seeded["t1"], {})
    db.commit()
    login(client, "tribe@test")
    r = client.put(f"/api/admin/diffusions/{d['id']}",
                   json={"copies": [{"type": "email", "value": "someone@outside.example"}]})
    assert r.status_code == 403
    r = client.put(f"/api/admin/diffusions/{d['id']}",
                   json={"copies": [{"type": "email", "value": "sl_a@test"}]})
    assert r.status_code == 200, r.text
    r = client.post("/api/admin/diffusions",
                    json={"tribe_id": seeded["t1"], "copies": [{"type": "email", "value": "x@outside.example"}]})
    assert r.status_code == 403


def test_an_address_already_held_still_saves(client, db, seeded):
    d = create_diffusion(db, seeded["t1"], {"copies": [{"type": "email", "value": "list@outside.example"}]})
    db.commit()
    login(client, "tribe@test")
    r = client.put(f"/api/admin/diffusions/{d['id']}",
                   json={"name": "Lundi", "copies": [{"type": "email", "value": "list@outside.example"}]})
    assert r.status_code == 200, r.text


# ----- 10. absences of a report without squads ----------------------------------

def test_no_squad_no_absence(db, seeded):
    from app.leavesconfig import ACTIVE_STATUSES
    from app.models import Leave, LeaveType
    lt = LeaveType(label="Conges")
    db.add(lt)
    db.flush()
    uid = db.scalar(select(User.id).where(User.email == "sl_a@test"))
    today = dt.date.today()
    db.add(Leave(user_id=uid, tribe_id=seeded["t1"], type_id=lt.id, start_date=today, end_date=today,
                 status=list(ACTIVE_STATUSES)[0]))
    db.commit()
    now = dt.datetime.now(dt.timezone.utc)
    assert report_mod._upcoming_leaves(db, None, None, [], now) == []
    assert report_mod._upcoming_leaves(db, seeded["t1"], None, [], now) == []
    assert len(report_mod._upcoming_leaves(db, seeded["t1"], None, [seeded["squad_a"]], now)) == 1


# ----- 11. "what's new" with two jalons of the same title ---------------------

def _data(items):
    return {"tribes": [{"squads": [{"squad_id": 1, "name": "S", "status": "green", "annual_pct": 0,
                                    "detail": {"quarters": [{"items": items}]}}]}]}


def test_two_jalons_with_the_same_title_are_both_followed():
    prev = report_mod.report_signature(_data([{"id": 1, "title": "Go", "status": "on_track"},
                                              {"id": 2, "title": "Go", "status": "on_track"}]))
    cur = report_mod.report_signature(_data([{"id": 1, "title": "Go", "status": "on_track"},
                                             {"id": 2, "title": "Go", "status": "done"}]))
    assert len(prev["1"]["jalons"]) == 2
    changes = report_mod.diff_report(prev, cur, "fr")
    assert changes["count"] == 1


def test_a_baseline_keyed_by_title_shows_no_spurious_change():
    old = {"1": {"name": "S", "status": "green", "annual_pct": 0, "is_stale": False,
                 "milestones": {"Go": "on_track"}, "budget": None, "km": 0}}
    cur = report_mod.report_signature(_data([{"id": 5, "title": "Go", "status": "on_track"}]))
    assert report_mod.diff_report(old, cur, "fr")["count"] == 0


# ----- 12. feed notices -----------------------------------------------------------

def test_a_closed_account_gets_no_feed_notice(db, seeded):
    from app.models import FeedPost, Notification
    from app.notify import notify_new_post
    author = db.scalar(select(User).where(User.email == "sl_a@test"))
    gone = db.scalar(select(User).where(User.email == "sl_b@test"))
    live = db.scalar(select(User).where(User.email == "member@test"))
    for u in (gone, live):
        u.notify_tweets = True
    gone.status = "disabled"
    post = FeedPost(author_user_id=author.id, content="hello")
    db.add(post)
    db.commit()
    notify_new_post(db, post)
    db.commit()
    to = {n.user_id for n in db.query(Notification).all()}
    assert live.id in to and gone.id not in to
