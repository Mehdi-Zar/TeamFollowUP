"""Customer Success backups (ADR 0022, docs/38): the bin, the portable file and
its project-by-project restore, and the copy sent to Google Cloud Storage."""
import gzip
import io
import json
from datetime import datetime, timedelta, timezone

from app import csbackup, csbackupgcs
from app.models import CsProject, DataSnapshot
from tests.conftest import login


def _enable(client):
    login(client, "admin@test")
    r = client.put("/api/admin/modules-config", json={"customer_success": {"enabled": True}})
    assert r.status_code == 200, r.text


def _project(client, tid, title="Gemini", **kw):
    r = client.post("/api/cs/projects", json={"tribe_id": tid, "title": title, "client": "Entité A",
                                              "build_amount": "1234.5", **kw})
    assert r.status_code == 201, r.text
    p = r.json()
    assert client.post(f"/api/cs/projects/{p['id']}/journal",
                       json={"date": "2026-10-01", "kind": "decision", "text": "Go"}).status_code == 201
    assert client.post(f"/api/cs/projects/{p['id']}/items",
                       json={"kind": "action", "label": "Envoyer le devis", "due": "2026-12-01"}).status_code == 201
    return p


def _file(client, tid) -> bytes:
    r = client.get("/api/cs/backup.json.gz", params={"tribe_id": tid})
    assert r.status_code == 200, r.text
    return r.content


def _upload(client, path, raw, tid, **data):
    return client.post(path, params={"tribe_id": tid}, data=data,
                       files={"file": ("cs.json.gz", raw, "application/gzip")})


# ---- the bin ---------------------------------------------------------------------

def test_delete_goes_to_the_bin_and_comes_back(client, seeded):
    _enable(client)
    login(client, "tribe@test")
    t1 = seeded["t1"]
    p = _project(client, t1)
    assert client.delete(f"/api/cs/projects/{p['id']}").status_code == 204
    assert client.get("/api/cs/projects", params={"tribe_id": t1}).json() == []
    assert client.get(f"/api/cs/projects/{p['id']}").status_code == 404
    assert client.post(f"/api/cs/projects/{p['id']}/journal", json={"text": "x"}).status_code == 404
    trash = client.get("/api/cs/trash", params={"tribe_id": t1}).json()
    assert [x["title"] for x in trash] == ["Gemini"] and trash[0]["journal"] == 1 and trash[0]["purge_on"]
    r = client.post(f"/api/cs/trash/{p['id']}/restore")
    assert r.status_code == 200, r.text
    back = client.get(f"/api/cs/projects/{p['id']}").json()
    assert len(back["journal"]) == 1 and len(back["items"]) == 1
    assert client.get("/api/cs/trash", params={"tribe_id": t1}).json() == []


def test_bin_is_for_cs_leaders_and_purges_after_30_days(client, seeded, db):
    _enable(client)
    login(client, "tribe@test")
    p = _project(client, seeded["t1"])
    client.delete(f"/api/cs/projects/{p['id']}")
    login(client, "member@test")
    assert client.get("/api/cs/trash", params={"tribe_id": seeded["t1"]}).status_code == 403
    assert client.post(f"/api/cs/trash/{p['id']}/restore").status_code == 403
    row = db.get(CsProject, p["id"])
    db.refresh(row)
    assert csbackup.purge_trash(db, now=row.deleted_at.replace(tzinfo=timezone.utc) + timedelta(days=29)) == 0
    assert csbackup.purge_trash(db, now=row.deleted_at.replace(tzinfo=timezone.utc) + timedelta(days=31)) == 1
    db.commit()
    assert db.get(CsProject, p["id"]) is None


def test_purge_now_erases_for_good(client, seeded, db):
    _enable(client)
    login(client, "tribe@test")
    p = _project(client, seeded["t1"])
    client.delete(f"/api/cs/projects/{p['id']}")
    assert client.delete(f"/api/cs/trash/{p['id']}").status_code == 204
    db.expire_all()
    assert db.get(CsProject, p["id"]) is None
    # A live project cannot be purged through the bin.
    q = _project(client, seeded["t1"], title="Vivant")
    assert client.delete(f"/api/cs/trash/{q['id']}").status_code == 404


def test_contributor_loses_a_project_in_the_bin(client, seeded):
    _enable(client)
    login(client, "tribe@test")
    p = _project(client, seeded["t1"], contributor_user_ids=[seeded["member_id"]])
    login(client, "member@test")
    assert client.get(f"/api/cs/projects/{p['id']}").status_code == 200
    login(client, "tribe@test")
    client.delete(f"/api/cs/projects/{p['id']}")
    login(client, "member@test")
    assert client.get(f"/api/cs/projects/{p['id']}").status_code == 404
    assert client.get("/api/auth/me/permissions").json()["customer_success"]["contribute"] is False


# ---- the file --------------------------------------------------------------------

def test_file_is_self_describing_and_stable(client, seeded):
    _enable(client)
    login(client, "tribe@test")
    _project(client, seeded["t1"], contributor_user_ids=[seeded["member_id"]])
    doc = json.loads(gzip.decompress(_file(client, seeded["t1"])))
    assert doc["format"] == csbackup.FORMAT and doc["schema_version"] == csbackup.SCHEMA_VERSION
    assert doc["counts"] == {"tribes": 1, "projects": 1, "in_bin": 0, "journal": 1, "items": 1}
    p = doc["tribes"][0]["projects"][0]
    assert p["build_amount"] == "1234.50" and p["contributors"] == ["member@test"]
    assert p["journal"][0]["created_by"] == "tribe@test" and p["uid"]
    assert csbackup.integrity(doc) == "ok"
    doc2 = json.loads(gzip.decompress(_file(client, seeded["t1"])))
    assert doc2["sha256"] == doc["sha256"]


def test_file_download_is_for_cs_leaders(client, seeded):
    _enable(client)
    login(client, "member@test")
    assert client.get("/api/cs/backup.json.gz", params={"tribe_id": seeded["t1"]}).status_code == 403


def test_restore_a_deleted_and_purged_project(client, seeded, db):
    _enable(client)
    login(client, "tribe@test")
    t1 = seeded["t1"]
    p = _project(client, t1, contributor_user_ids=[seeded["member_id"]])
    raw = _file(client, t1)
    client.delete(f"/api/cs/projects/{p['id']}")
    client.delete(f"/api/cs/trash/{p['id']}")
    plan = _upload(client, "/api/cs/backup/preview", raw, t1).json()
    row = plan["projects"][0]
    assert row["action"] == "create" and row["default"] is True and plan["source"]["integrity"] == "ok"
    r = _upload(client, "/api/cs/backup/restore", raw, t1, uids=row["uid"], confirm="true")
    assert r.status_code == 200, r.text
    assert r.json()["created"] == ["Gemini"] and r.json()["safety_snapshot_id"] is None
    projects = client.get("/api/cs/projects", params={"tribe_id": t1}).json()
    assert len(projects) == 1 and projects[0]["uid"] == row["uid"]
    full = client.get(f"/api/cs/projects/{projects[0]['id']}").json()
    assert full["build_amount"] == 1234.5 and full["journal"][0]["text"] == "Go"
    assert full["items"][0]["due"] == "2026-12-01"
    assert [c["email"] for c in full["contributors"]] == ["member@test"]
    # Read again, the same file now says "identical".
    again = _upload(client, "/api/cs/backup/preview", raw, t1).json()["projects"][0]
    assert again["action"] == "same" and again["default"] is False


def test_replace_overwrites_and_takes_a_safety_snapshot(client, seeded, db):
    _enable(client)
    login(client, "tribe@test")
    t1 = seeded["t1"]
    p = _project(client, t1)
    other = _project(client, t1, title="Autre")
    raw = _file(client, t1)
    client.put(f"/api/cs/projects/{p['id']}", json={"title": "Renommé", "health": "red"})
    client.post(f"/api/cs/projects/{p['id']}/journal", json={"text": "Ajout après la sauvegarde"})
    client.put(f"/api/cs/projects/{other['id']}", json={"title": "Autre modifié"})
    plan = _upload(client, "/api/cs/backup/preview", raw, t1).json()
    mine = next(r for r in plan["projects"] if r["uid"] == p["uid"])
    assert mine["action"] == "replace" and not mine["default"]
    assert "title" in mine["changes"] and "journal" in mine["changes"]
    assert mine["current"]["journal"] == 2
    r = _upload(client, "/api/cs/backup/restore", raw, t1, uids=p["uid"], confirm="true")
    assert r.status_code == 200, r.text
    assert r.json()["replaced"] == ["Gemini"] and r.json()["safety_snapshot_id"]
    assert db.get(DataSnapshot, r.json()["safety_snapshot_id"]) is not None
    full = client.get(f"/api/cs/projects/{p['id']}").json()
    assert full["title"] == "Gemini" and full["health"] is None and len(full["journal"]) == 1
    # The project that was not picked is left alone.
    assert client.get(f"/api/cs/projects/{other['id']}").json()["title"] == "Autre modifié"


def test_restore_needs_confirmation_and_a_cs_leader(client, seeded):
    _enable(client)
    login(client, "tribe@test")
    t1 = seeded["t1"]
    p = _project(client, t1)
    raw = _file(client, t1)
    assert _upload(client, "/api/cs/backup/restore", raw, t1, uids=p["uid"]).status_code == 400
    login(client, "member@test")
    assert _upload(client, "/api/cs/backup/preview", raw, t1).status_code == 403
    assert _upload(client, "/api/cs/backup/restore", raw, t1, uids=p["uid"], confirm="true").status_code == 403


def test_foreign_or_broken_files_are_refused(client, seeded):
    _enable(client)
    login(client, "tribe@test")
    t1 = seeded["t1"]
    for raw in (b"not json", gzip.compress(b'{"format": "other"}'), b"\x1f\x8b\x08truncated"):
        r = _upload(client, "/api/cs/backup/preview", raw, t1)
        assert r.status_code == 400, r.text


def test_an_edited_file_reads_altered_and_a_bad_project_is_skipped(client, seeded):
    _enable(client)
    login(client, "tribe@test")
    t1 = seeded["t1"]
    p = _project(client, t1)
    q = _project(client, t1, title="Second")
    doc = json.loads(gzip.decompress(_file(client, t1)))
    client.delete(f"/api/cs/projects/{p['id']}")
    client.delete(f"/api/cs/trash/{p['id']}")
    client.delete(f"/api/cs/projects/{q['id']}")
    client.delete(f"/api/cs/trash/{q['id']}")
    bad = next(x for x in doc["tribes"][0]["projects"] if x["uid"] == q["uid"])
    bad["health"] = "purple"
    raw = json.dumps(doc).encode()
    plan = _upload(client, "/api/cs/backup/preview", raw, t1).json()
    assert plan["source"]["integrity"] == "altered"
    r = _upload(client, "/api/cs/backup/restore", raw, t1, uids=f"{p['uid']},{q['uid']}", confirm="true").json()
    assert r["created"] == ["Gemini"]
    assert r["skipped"] == [{"title": "Second", "reason": "Statut inconnu"}]


def test_missing_stage_comes_back_from_the_file(client, seeded):
    _enable(client)
    login(client, "tribe@test")
    t1 = seeded["t1"]
    cfg = client.get("/api/cs/settings", params={"tribe_id": t1}).json()
    stages = cfg["stages"] + [{"key": "pilot", "label": "Pilote", "color": "#123456", "closed": False}]
    assert client.put("/api/cs/settings", params={"tribe_id": t1}, json={"stages": stages}).status_code == 200
    p = _project(client, t1, stage="pilot")
    raw = _file(client, t1)
    client.delete(f"/api/cs/projects/{p['id']}")
    client.delete(f"/api/cs/trash/{p['id']}")
    assert client.put("/api/cs/settings", params={"tribe_id": t1}, json={"stages": cfg["stages"]}).status_code == 200
    plan = _upload(client, "/api/cs/backup/preview", raw, t1).json()
    assert plan["stages_missing"] == ["Pilote"]
    r = _upload(client, "/api/cs/backup/restore", raw, t1, uids=p["uid"], confirm="true").json()
    assert r["stages_added"] == ["Pilote"]
    assert client.get("/api/cs/projects", params={"tribe_id": t1}).json()[0]["stage"] == "pilot"


def test_project_of_another_tribe_is_never_touched(client, seeded):
    _enable(client)
    login(client, "tribe@test")
    p = _project(client, seeded["t1"])
    doc = json.loads(gzip.decompress(_file(client, seeded["t1"])))
    login(client, "admin@test")
    plan = _upload(client, "/api/cs/backup/preview", json.dumps(doc).encode(), seeded["t2"]).json()
    assert plan["projects"][0]["action"] == "conflict"
    r = _upload(client, "/api/cs/backup/restore", json.dumps(doc).encode(), seeded["t2"],
                uids=p["uid"], confirm="true").json()
    assert r["skipped"][0]["reason"] == "appartient à une autre tribe"


# ---- the copy in GCS ---------------------------------------------------------------

def _gcs(client, **kw):
    login(client, "admin@test")
    r = client.put("/api/admin/cs-backup/config",
                   json={"enabled": True, "gcs_bucket": "gs://mon-bucket/", "auth_method": "adc", **kw})
    assert r.status_code == 200, r.text
    return r.json()


def _fake_upload(monkeypatch, sent: list, md5_ok: bool = True):
    import base64
    import hashlib
    from app import logexport

    def fake(cfg, bucket, name, data, content_type, *, if_absent=False, timeout=30):
        sent.append({"bucket": bucket, "name": name, "data": data, "if_absent": if_absent})
        md5 = base64.b64encode(hashlib.md5(data if md5_ok else b"x").digest()).decode()
        return {"md5Hash": md5, "size": str(len(data))}, "googleapis.com"
    monkeypatch.setattr(logexport, "upload_gcs_object", fake)


def test_config_masks_the_key_and_needs_a_bucket(client, seeded):
    _enable(client)
    r = client.put("/api/admin/cs-backup/config", json={"enabled": True})
    assert r.status_code == 400
    cfg = _gcs(client, auth_method="key", gcp_credentials_json='{"type": "service_account"}')
    assert cfg["gcs_bucket"] == "mon-bucket" and cfg["gcp_credentials_json"] == ""
    assert cfg["gcp_credentials_json_set"] is True
    # Saving again without the key keeps it.
    again = client.put("/api/admin/cs-backup/config", json={"interval_hours": 12}).json()
    assert again["gcp_credentials_json_set"] is True and again["interval_hours"] == 12


def test_run_uploads_a_checked_file_then_skips_unchanged_data(client, seeded, db, monkeypatch):
    _enable(client)
    login(client, "tribe@test")
    _project(client, seeded["t1"])
    _gcs(client)
    sent: list = []
    _fake_upload(monkeypatch, sent)
    r = client.post("/api/admin/cs-backup/run")
    assert r.status_code == 200, r.text
    st = r.json()
    assert st["last_result"] == "uploaded" and st["last_object"].startswith("gs://mon-bucket/teamfollowup/customer-success/")
    assert st["last_counts"]["projects"] == 1 and st["late"] is False
    assert sent[0]["if_absent"] is True
    doc = csbackup.unpack(sent[0]["data"])
    assert csbackup.integrity(doc) == "ok"
    # The scheduler finds nothing new: no second object.
    state = csbackupgcs.run(db)
    assert state["last_result"] == "unchanged" and len(sent) == 1


def test_a_mismatched_checksum_is_a_failure(client, seeded, db, monkeypatch):
    _enable(client)
    _gcs(client)
    sent: list = []
    _fake_upload(monkeypatch, sent, md5_ok=False)
    state = csbackupgcs.run(db, force=True)
    assert state["last_result"] == "error" and "contrôle" in state["last_error"]
    assert state["failures"] == 1 and state["last_success_at"] is None


def test_late_backup_mails_the_admins_once_a_day(client, seeded, db, monkeypatch):
    _enable(client)
    _gcs(client)
    from app import logexport, mail

    def broken(*a, **kw):
        raise logexport.LogExportError("403 Forbidden")
    monkeypatch.setattr(logexport, "upload_gcs_object", broken)
    mails: list = []
    monkeypatch.setattr(mail, "send_email", lambda cfg, to, subject, body, **kw: mails.append(to) or True)
    # Switched on three days ago, never succeeded.
    state = csbackupgcs.get_state(db)
    state["enabled_at"] = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
    csbackupgcs._write(db, csbackupgcs.STATE_KEY, state)
    db.commit()
    out = csbackupgcs.run_scheduled(db)
    assert out["backup"] == "error" and out["alerted"] is True and "admin@test" in mails
    n = len(mails)
    csbackupgcs.run_scheduled(db)
    assert len(mails) == n  # not again within 24 hours
    st = client.get("/api/admin/cs-backup/status").json()
    assert st["late"] is True and st["last_error"] == "403 Forbidden"


def test_admin_download_and_rights(client, seeded):
    _enable(client)
    login(client, "tribe@test")
    _project(client, seeded["t1"])
    assert client.get("/api/admin/cs-backup/status").status_code == 403
    login(client, "admin@test")
    r = client.get("/api/admin/cs-backup/download")
    assert r.status_code == 200
    doc = csbackup.unpack(r.content)
    assert doc["counts"]["projects"] == 1
    assert io.BytesIO(r.content).read(2) == b"\x1f\x8b"
