"""Imported accounts lose the built-in import password.

Until now the organisation import created every leader account active with the
password "changeme" (unless IMPORT_DEFAULT_PASSWORD said otherwise), and the
local login accepted it: anybody knowing a leader's e-mail could log in as them.
The import no longer sets a password by default; this migration removes the one
already given to existing accounts.

Data only: every non-administrator account whose stored hash verifies "changeme"
gets no local password (``password_hash`` NULL). They log in through SSO, or an
administrator sets them a password. Administrators are left alone, so the
person running the upgrade cannot lose their own access.

Revision ID: 0062_import_default_password
Revises: 0061_access_request_tribe
"""
from __future__ import annotations

import logging

from alembic import op
import sqlalchemy as sa

revision = "0062_import_default_password"
down_revision = "0061_access_request_tribe"
branch_labels = None
depends_on = None

OLD_DEFAULT = "changeme"
log = logging.getLogger("alembic.0062")


def clear_default_passwords(bind) -> int:
    """Null the password of non-admin accounts still on the old import default.
    Returns how many accounts were changed. Does nothing (and says so) when the
    password hasher cannot be loaded, rather than failing the upgrade."""
    try:
        from app.security import verify_password
    except Exception:  # argon2 missing: nothing can be checked, nothing is changed
        log.warning("0062: password hasher unavailable, imported passwords not checked")
        return 0
    rows = bind.execute(sa.text(
        "SELECT id, password_hash FROM users "
        "WHERE password_hash IS NOT NULL AND role <> 'admin'")).fetchall()
    ids = [r[0] for r in rows if r[1] and verify_password(OLD_DEFAULT, r[1])]
    for uid in ids:
        bind.execute(sa.text("UPDATE users SET password_hash = NULL, "
                                "session_version = session_version + 1 WHERE id = :id"), {"id": uid})
    if ids:
        log.warning("0062: %d account(s) lost the import default password", len(ids))
    return len(ids)


def upgrade() -> None:
    clear_default_passwords(op.get_bind())


def downgrade() -> None:
    # A password removed for safety is not put back.
    pass
