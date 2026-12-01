"""Customer Success > Finances: a project's schedule and costs, the tribe's year
(app/csfinance.py, docs/37 section 6, ADR 0023).

Every route is the CS leaders' (csaccess.runs: the tribe leader, the designated
CS leaders, the administrator): the CS contributors and the readers never see
the schedule, the costs, the margin or the budget. Changes are audited.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from .. import csaccess as acc
from .. import csconfig
from .. import csfinance as fin
from ..database import get_db
from ..deps import get_current_user, record_audit, require_module
from ..models import CsBillingLine, CsExpense, CsProject, User
from .cs import _amount, _date, _text, _today, _touch, _tribe

router = APIRouter(prefix="/api/cs", tags=["customer-success"],
                   dependencies=[Depends(require_module("customer_success"))])


def _days(v) -> Decimal | None:
    if v in (None, ""):
        return None
    d = _amount(v)
    if d is not None and d > Decimal("100000"):
        raise HTTPException(status_code=400, detail="Nombre de jours invalide")
    return d


def _project(db: Session, user: User, project_id: int) -> CsProject:
    p = db.get(CsProject, project_id)
    if p is None or p.deleted_at is not None or not acc.can_see(db, user, p):
        raise HTTPException(status_code=404, detail="Projet introuvable")
    acc.ensure_runs(db, user, p.tribe_id)
    return p


def _closed(db: Session, p: CsProject) -> bool:
    return p.stage in csconfig.closed_keys(csconfig.get(db, p.tribe_id))


def project_finance(db: Session, p: CsProject) -> dict:
    cfg = fin.get_settings(db, p.tribe_id)
    return {
        "project_id": p.id, "build_amount": float(p.build_amount) if p.build_amount is not None else None,
        "net_amount": float(p.net_amount) if p.net_amount is not None else None,
        "days_estimated": float(p.days_estimated) if p.days_estimated is not None else None,
        "days_spent": float(p.days_spent) if p.days_spent is not None else None,
        "day_rate": cfg["day_rate"], "margin_target": cfg["margin_target"],
        "lines": [fin.line_out(l) for l in p.billing_lines],
        "expenses": [fin.expense_out(e) for e in p.expenses],
        **fin.project_money(p, cfg["day_rate"], _closed(db, p)),
    }


def _done(db: Session, user: User, p: CsProject, action: str, detail: dict) -> dict:
    """Billing follows the schedule; touch, audit, commit, answer."""
    db.flush()
    db.refresh(p)
    b = fin.derived_billing(p)
    if b:
        p.billing = b
    _touch(p)
    record_audit(db, user.id, action, entity="cs_project", entity_id=p.id, detail={"title": p.title, **detail})
    db.commit()
    db.refresh(p)
    return project_finance(db, p)


# --------------------------------------------------------------------------
# A project
# --------------------------------------------------------------------------

@router.get("/projects/{project_id}/finance")
def get_project_finance(project_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """A project's schedule, expenses, days, cost and margin. CS leaders."""
    return project_finance(db, _project(db, user, project_id))


@router.put("/projects/{project_id}/finance")
def put_project_finance(project_id: int, payload: dict = Body(...), db: Session = Depends(get_db),
                        user: User = Depends(get_current_user)):
    """The days: ``days_estimated``, ``days_spent``. CS leaders. Audited."""
    p = _project(db, user, project_id)
    for k in ("days_estimated", "days_spent"):
        if k in payload:
            setattr(p, k, _days(payload.get(k)))
    return _done(db, user, p, "cs.finance.days", {k: payload.get(k) for k in ("days_estimated", "days_spent")})


def _apply_line(l: CsBillingLine, payload: dict, creating: bool) -> None:
    if "kind" in payload or creating:
        k = payload.get("kind") or "build"
        if k not in fin.KINDS:
            raise HTTPException(status_code=400, detail="Type d'échéance inconnu")
        l.kind = k
    if "label" in payload or creating:
        l.label = _text(payload.get("label"), 255) or ("Run" if l.kind == "run" else "Build")
    if "amount" in payload or creating:
        a = _amount(payload.get("amount"))
        if a is None:
            raise HTTPException(status_code=400, detail="Montant invalide")
        l.amount = a
    if "planned_on" in payload:
        l.planned_on = _date(payload.get("planned_on"), "prévu le")
    if "invoice_ref" in payload:
        l.invoice_ref = _text(payload.get("invoice_ref"), 100)
    # Dates given with the status win over the ones it would set.
    if "invoiced_on" in payload:
        l.invoiced_on = _date(payload.get("invoiced_on"), "facturé le")
    if "paid_on" in payload:
        l.paid_on = _date(payload.get("paid_on"), "payé le")
    if "status" in payload or creating:
        s = payload.get("status") or "todo"
        if s not in fin.STATUSES:
            raise HTTPException(status_code=400, detail="Facturation inconnue")
        fin.set_status(l, s, _today())


@router.post("/projects/{project_id}/lines", status_code=201)
def add_line(project_id: int, payload: dict = Body(...), db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    """Add an instalment (``kind`` build or run, ``label``, ``amount``,
    ``planned_on``, ``status``, ``invoice_ref``). CS leaders. Audited."""
    p = _project(db, user, project_id)
    l = CsBillingLine()
    _apply_line(l, payload, creating=True)
    p.billing_lines.append(l)
    return _done(db, user, p, "cs.finance.line.add", {"amount": float(l.amount), "kind": l.kind})


@router.post("/projects/{project_id}/lines/run", status_code=201)
def add_run(project_id: int, payload: dict = Body(...), db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    """The run: ``amount`` a month from ``start`` (YYYY-MM) for ``months`` months,
    one instalment each, planned on the first of the month. CS leaders. Audited."""
    p = _project(db, user, project_id)
    a = _amount(payload.get("amount"))
    if not a:
        raise HTTPException(status_code=400, detail="Montant invalide")
    try:
        start = date.fromisoformat(f"{str(payload.get('start') or '')[:7]}-01")
        months = int(payload.get("months") or 12)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Période du run invalide")
    if not 1 <= months <= fin.MAX_RUN_MONTHS:
        raise HTTPException(status_code=400, detail="Période du run invalide")
    label = _text(payload.get("label"), 200) or "Run"
    for i in range(months):
        d = fin.month_add(start, i)
        p.billing_lines.append(CsBillingLine(kind="run", label=f"{label} {d.month:02d}/{d.year}", amount=a,
                                             planned_on=d, status="todo"))
    return _done(db, user, p, "cs.finance.run.add", {"amount": float(a), "months": months, "start": start.isoformat()})


def _line(db: Session, user: User, line_id: int) -> tuple[CsBillingLine, CsProject]:
    l = db.get(CsBillingLine, line_id)
    if l is None:
        raise HTTPException(status_code=404, detail="Échéance introuvable")
    return l, _project(db, user, l.project_id)


@router.put("/lines/{line_id}")
def update_line(line_id: int, payload: dict = Body(...), db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    """Change an instalment; only the fields sent change. Moving it to invoiced
    or paid dates it today unless a date is sent. CS leaders. Audited."""
    l, p = _line(db, user, line_id)
    _apply_line(l, payload, creating=False)
    return _done(db, user, p, "cs.finance.line.update", {"line_id": l.id, "fields": sorted(payload)})


@router.delete("/lines/{line_id}")
def delete_line(line_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    l, p = _line(db, user, line_id)
    amount = float(l.amount)
    p.billing_lines.remove(l)
    return _done(db, user, p, "cs.finance.line.delete", {"amount": amount})


def _apply_expense(e: CsExpense, payload: dict, creating: bool) -> None:
    if "label" in payload or creating:
        e.label = _text(payload.get("label"), 255) or ""
        if not e.label:
            raise HTTPException(status_code=400, detail="La dépense doit avoir un libellé")
    if "amount" in payload or creating:
        a = _amount(payload.get("amount"))
        if a is None:
            raise HTTPException(status_code=400, detail="Montant invalide")
        e.amount = a
    if "spent_on" in payload or creating:
        e.spent_on = _date(payload.get("spent_on"), "date") or (e.spent_on or _today())


@router.post("/projects/{project_id}/expenses", status_code=201)
def add_expense(project_id: int, payload: dict = Body(...), db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    """Add an external expense (``label``, ``amount``, ``spent_on``, today by
    default). CS leaders. Audited."""
    p = _project(db, user, project_id)
    e = CsExpense()
    _apply_expense(e, payload, creating=True)
    p.expenses.append(e)
    return _done(db, user, p, "cs.finance.expense.add", {"amount": float(e.amount), "label": e.label})


def _expense(db: Session, user: User, expense_id: int) -> tuple[CsExpense, CsProject]:
    e = db.get(CsExpense, expense_id)
    if e is None:
        raise HTTPException(status_code=404, detail="Dépense introuvable")
    return e, _project(db, user, e.project_id)


@router.put("/expenses/{expense_id}")
def update_expense(expense_id: int, payload: dict = Body(...), db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    e, p = _expense(db, user, expense_id)
    _apply_expense(e, payload, creating=False)
    return _done(db, user, p, "cs.finance.expense.update", {"expense_id": e.id, "fields": sorted(payload)})


@router.delete("/expenses/{expense_id}")
def delete_expense(expense_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    e, p = _expense(db, user, expense_id)
    amount = float(e.amount)
    p.expenses.remove(e)
    return _done(db, user, p, "cs.finance.expense.delete", {"amount": amount})


# --------------------------------------------------------------------------
# The tribe's year
# --------------------------------------------------------------------------

def _year(year: int | None) -> int:
    y = year or _today().year
    if not 2000 <= y <= 2100:
        raise HTTPException(status_code=400, detail="Année invalide")
    return y


@router.get("/finance")
def finance(tribe_id: int | None = Query(None), year: int | None = Query(None),
            db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The Finances tab for one year (this one by default): the four figures
    (landing against the target, invoiced, paid, margin), what to invoice this
    month, what waits for its payment, the twelve months and the projects. CS leaders."""
    tid = _tribe(db, tribe_id, user)
    acc.ensure_runs(db, user, tid)
    return fin.overview(db, tid, _year(year), _today(), csconfig.closed_keys(csconfig.get(db, tid)))


@router.put("/finance/settings")
def put_finance_settings(payload: dict = Body(...), tribe_id: int | None = Query(None),
                         db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The internal day rate, the margin target, and a year's revenue target and
    expense budget (``year``, ``revenue_target``, ``expense_budget``). CS leaders. Audited."""
    tid = _tribe(db, tribe_id, user)
    acc.ensure_runs(db, user, tid)
    patch = {k: payload[k] for k in ("day_rate", "margin_target", "revenue_target", "expense_budget")
             if k in payload}
    for k, v in patch.items():
        lo = -100 if k == "margin_target" else 0
        hi = 100 if k == "margin_target" else 9_999_999_999
        if v not in (None, "") and fin._num(v, lo, hi) is None:
            raise HTTPException(status_code=400, detail="Montant invalide")
    if "revenue_target" in patch or "expense_budget" in patch:
        patch["year"] = _year(payload.get("year"))
    cfg = fin.save_settings(db, tid, patch)
    record_audit(db, user.id, "cs.finance.settings", entity="tribe", entity_id=tid,
                 detail={k: v for k, v in patch.items()})
    db.commit()
    return cfg


@router.get("/finance.xlsx")
def finance_xlsx(tribe_id: int | None = Query(None), year: int | None = Query(None), lang: str = Query("fr"),
                 db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The schedule, the expenses, the projects and the year's months as an Excel
    file, for the accounting. CS leaders. Audited."""
    tid = _tribe(db, tribe_id, user)
    acc.ensure_runs(db, user, tid)
    y = _year(year)
    data = fin.workbook(db, tid, y, _today(), csconfig.closed_keys(csconfig.get(db, tid)),
                        "en" if lang == "en" else "fr")
    record_audit(db, user.id, "cs.finance.export", entity="tribe", entity_id=tid, detail={"year": y})
    db.commit()
    return Response(content=data,
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="customer-success-finances-{y}.xlsx"'})
