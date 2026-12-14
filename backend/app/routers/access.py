"""Access-request queue: validate SSO-provisioned accounts.

Available to managers (admin / tribe leader / squad leader). The queue is the set
of pending accounts; each approver can only grant within their delegation scope
(enforced in app.access). See docs/05-security.md.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import access as acc
from ..database import get_db
from ..deps import get_current_user, get_current_user_any_status
from ..models import Squad, Tribe, User
from ..rbac import ADMIN, TRIBE
from ..schemas import AccessApproveIn, AccessDeclareIn, AccessRequestOut, AccessRouteIn, UserOut

router = APIRouter(prefix="/api/access-requests", tags=["access"])


def _require_reviewer(user: User = Depends(get_current_user)) -> User:
    """Router-wide guard: only managers (admin/tribe/squad leader) reach the queue.

    Coarse gate for *viewing* the queue; the finer per-request delegation limits
    live in ``app.access`` (approve/deny), so scope is always re-checked on the
    mutating action, never trusted from this guard alone.
    """
    if not acc.can_review_access(user):
        raise HTTPException(status_code=403, detail="Réservé aux administrateurs et aux tribe leaders.")
    return user


def _names(db: Session) -> tuple[dict, dict]:
    return ({t.id: t.name for t in db.scalars(select(Tribe))},
            {s.id: s.name for s in db.scalars(select(Squad))})


def _request_out(db: Session, u: User, names: tuple[dict, dict] | None = None) -> dict:
    """A pending request with the tribe it belongs to and where that comes from
    (account, org, declared), so the reviewer knows whose decision it is."""
    tribes, squads = names or _names(db)
    sc = acc.request_scope(db, u)
    return {**AccessRequestOut.model_validate(u).model_dump(),
            "request_tribe_id": sc["tribe_id"], "request_tribe": tribes.get(sc["tribe_id"]),
            "request_squad_id": sc["squad_id"], "request_squad": squads.get(sc["squad_id"]),
            "request_source": sc["source"]}


@router.get("/mine")
def my_request(db: Session = Depends(get_db), user: User = Depends(get_current_user_any_status)):
    """For the person waiting: the tribe their request goes to (when the
    organisation or a previous choice tells), and the tribes and squads to
    choose from when it does not. Pending accounts only."""
    if user.status != "pending":
        raise HTTPException(status_code=409, detail="Cette demande a déjà été traitée.")
    tribes = list(db.scalars(select(Tribe).order_by(Tribe.display_order, Tribe.name)).all())
    squads = list(db.scalars(select(Squad).order_by(Squad.name)).all())
    return {
        "request": _request_out(db, user, ({t.id: t.name for t in tribes}, {s.id: s.name for s in squads})),
        "tribes": [{"id": t.id, "name": t.name} for t in tribes],
        "squads": [{"id": s.id, "name": s.name, "tribe_id": s.tribe_id} for s in squads],
    }


@router.put("/mine")
def declare_my_tribe(payload: AccessDeclareIn, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user_any_status)):
    """The person waiting says which tribe (and squad) they belong to: the
    request goes to that tribe's leaders. Ignored where the organisation already
    tells (it wins)."""
    acc.declare_scope(db, user, payload.tribe_id, payload.squad_id)
    db.commit()
    return {"request": _request_out(db, user)}


@router.post("/{user_id}/route")
def route_request(user_id: int, payload: AccessRouteIn, db: Session = Depends(get_db),
                  user: User = Depends(_require_reviewer)):
    """Administrators: send a pending request to a tribe (its leaders decide it),
    or back to the administrators alone (tribe_id null)."""
    target = acc.route_request(db, user, _target(db, user_id), payload.tribe_id)
    db.commit()
    return _request_out(db, target)


@router.get("")
def list_requests(db: Session = Depends(get_db), user: User = Depends(_require_reviewer)):
    """Pending requests + the options THIS reviewer may assign (roles, squads,
    tribes), so the SPA can render a correctly-scoped validation form."""
    squads = acc.led_squads(db, user)
    if user.role == ADMIN:
        tribes = list(db.scalars(select(Tribe).order_by(Tribe.display_order, Tribe.id)).all())
    elif user.role == TRIBE and user.tribe_id is not None:
        tribes = [t for t in [db.get(Tribe, user.tribe_id)] if t]
    else:
        tribes = []
    return {
        "requests": [_request_out(db, u) for u in acc.pending_for(db, user)],
        "roles": acc.approval_roles(user),
        "can_deny": user.role in (ADMIN, TRIBE),
        "tribe_locked": user.role != ADMIN,
        "squads": [{"id": s.id, "name": s.name, "tribe_id": s.tribe_id} for s in squads],
        "tribes": [{"id": t.id, "name": t.name} for t in tribes],
    }


@router.get("/history")
def list_history(limit: int = 60, db: Session = Depends(get_db), user: User = Depends(_require_reviewer)):
    """Decisions already taken (and the SSO arrivals that led to them), newest first.

    Scope is applied in ``acc.decision_history``: gatekeepers see everything, a
    squad leader sees their own decisions.
    """
    return {"entries": acc.decision_history(db, user, limit=min(max(limit, 1), 200))}


@router.get("/accounts")
def list_accounts(db: Session = Depends(get_db), user: User = Depends(_require_reviewer)):
    """Les comptes deja decides que ce relecteur peut reprendre: revoquer un acces
    accorde, ou retablir un acces revoque. Vide pour un squad leader, qui ne
    revoque pas."""
    return {"accounts": acc.managed_accounts(db, user)}


def _target(db: Session, user_id: int) -> User:
    """Load the pending account being acted on, or 404 if it does not exist."""
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Demande introuvable")
    return target


@router.post("/{user_id}/approve", response_model=UserOut)
def approve_request(user_id: int, payload: AccessApproveIn, db: Session = Depends(get_db),
                    user: User = Depends(_require_reviewer)):
    """Validate a pending account, or reinstate a revoked one, with the requested
    role/tribe/squad.

    Delegation limits (which roles/tribes/squads this reviewer may grant) are
    enforced inside ``acc.approve`` and surface as 4xx errors.
    """
    target = acc.approve(db, user, _target(db, user_id), role=payload.role,
                         tribe_id=payload.tribe_id, squad_id=payload.squad_id)
    db.commit()
    db.refresh(target)
    return target


@router.post("/{user_id}/deny", response_model=UserOut)
def deny_request(user_id: int, db: Session = Depends(get_db), user: User = Depends(_require_reviewer)):
    """Reject a request, or revoke an access already granted (disables the account).
    Restricted to admin & tribe leaders inside ``acc.deny``; the break-glass
    account, one's own account, and the last active administrator cannot be
    denied."""
    target = acc.deny(db, user, _target(db, user_id))
    db.commit()
    db.refresh(target)
    return target
