"""Customer Success finances: the billing schedule, the costs and the year's budget
(docs/37 section 6, ADR 0023).

A tool to steer, not a ledger: no VAT (the clients are internal, recharged on a
cost code), no accounting entries, no invoice is produced here. The ERP keeps
doing that; this says what is sold, invoiced, paid, what it costs and where the
year will land.

* **The schedule** (``cs_billing_lines``): a project's instalments. ``build``
  lines share the net price; ``run`` lines are a recurring monthly amount. Each
  one is to invoice, invoiced or paid. The project's ``billing`` follows them.
* **The cost**: days (estimated, spent) at the tribe's internal day rate, plus
  the external expenses (``cs_expenses``). Margin = sold - cost.
* **The year** (``app_settings['csfin:<tribe_id>']``): a revenue target and an
  expense budget per year, the day rate and the margin target. A line counts in
  the month it was invoiced (planned, while it is still to invoice), its payment
  in the month it was paid.

Amounts are read by the CS leaders only (csaccess.runs): the tribe leader, the
designated CS leaders, the administrator.
"""
from __future__ import annotations

import io
import json
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from .models import AppSetting, CsBillingLine, CsExpense, CsProject

KINDS = ("build", "run")
STATUSES = ("todo", "invoiced", "paid")
# A payment waited for longer than this reads late (the "invoiced, not paid" list).
LATE_DAYS = 30
MAX_RUN_MONTHS = 60
ZERO = Decimal("0")


def _d(v) -> Decimal:
    return Decimal(str(v)) if v is not None else ZERO


def _f(v: Decimal | None) -> float | None:
    return None if v is None else float(v)


# --------------------------------------------------------------------------
# The tribe's settings
# --------------------------------------------------------------------------

def _key(tribe_id: int) -> str:
    return f"csfin:{int(tribe_id)}"


def defaults() -> dict:
    return {"day_rate": None, "margin_target": 15.0, "years": {}}


def _num(v, lo: float = 0, hi: float = 9_999_999_999) -> float | None:
    if v in (None, ""):
        return None
    try:
        x = float(str(v).replace(" ", "").replace(",", "."))
    except ValueError:
        return None
    return round(x, 2) if lo <= x <= hi else None


def normalize(raw: dict | None) -> dict:
    cfg = defaults()
    raw = raw if isinstance(raw, dict) else {}
    cfg["day_rate"] = _num(raw.get("day_rate"), 0, 100_000)
    m = _num(raw.get("margin_target"), -100, 100)
    cfg["margin_target"] = 15.0 if m is None else m
    years = {}
    for y, v in (raw.get("years") or {}).items() if isinstance(raw.get("years"), dict) else []:
        try:
            yi = int(y)
        except (TypeError, ValueError):
            continue
        if 2000 <= yi <= 2100 and isinstance(v, dict):
            years[str(yi)] = {"revenue_target": _num(v.get("revenue_target")),
                              "expense_budget": _num(v.get("expense_budget"))}
    cfg["years"] = years
    return cfg


def get_settings(db: Session, tribe_id: int) -> dict:
    row = db.get(AppSetting, _key(tribe_id))
    if row is None:
        return defaults()
    try:
        return normalize(json.loads(row.value))
    except (json.JSONDecodeError, TypeError):
        return defaults()


def save_settings(db: Session, tribe_id: int, patch: dict) -> dict:
    """``{"day_rate", "margin_target", "year", "revenue_target", "expense_budget"}``:
    the year's figures go under ``years[year]``. No commit."""
    cur = get_settings(db, tribe_id)
    for k in ("day_rate", "margin_target"):
        if k in patch:
            cur[k] = patch[k]
    if patch.get("year") is not None:
        y = str(int(patch["year"]))
        row = dict(cur["years"].get(y) or {})
        for k in ("revenue_target", "expense_budget"):
            if k in patch:
                row[k] = patch[k]
        cur["years"][y] = row
    if "years" in patch and isinstance(patch["years"], dict):
        cur["years"] = patch["years"]
    cfg = normalize(cur)
    payload = json.dumps(cfg, ensure_ascii=False)
    row = db.get(AppSetting, _key(tribe_id))
    if row is None:
        db.add(AppSetting(key=_key(tribe_id), value=payload))
    else:
        row.value = payload
    return cfg


def year_targets(cfg: dict, year: int) -> dict:
    v = cfg["years"].get(str(year)) or {}
    return {"revenue_target": v.get("revenue_target"), "expense_budget": v.get("expense_budget")}


# --------------------------------------------------------------------------
# A project
# --------------------------------------------------------------------------

def derived_billing(p: CsProject) -> str | None:
    """Where the billing stands, read from the schedule: to invoice while one
    line is, then invoiced while one waits for its payment, then paid. None
    without a line (the stored value stands)."""
    st = {l.status for l in p.billing_lines}
    if not st:
        return None
    if "todo" in st:
        return "todo"
    return "invoiced" if "invoiced" in st else "paid"


def sync_build(p: CsProject, old_net: Decimal | None, billing: str | None = None,
               today: date | None = None) -> None:
    """Keep the default instalment in step with the price (no commit).

    A price with no build line gets one, for the whole net price. The only build
    line, still to invoice and equal to the old price, follows a new price (or
    goes with it). A schedule split by hand is never touched.
    """
    net = p.net_amount
    build = [l for l in p.billing_lines if l.kind == "build"]
    if net is not None and not build:
        line = CsBillingLine(kind="build", label="Build", amount=net,
                             planned_on=p.actual_delivery or p.planned_delivery, status="todo")
        if billing in STATUSES and billing != "todo":
            set_status(line, billing, today or date.today())
        p.billing_lines.append(line)
        return
    if len(build) == 1 and build[0].status == "todo" and old_net is not None \
            and _d(build[0].amount) == _d(old_net):
        if net is None:
            p.billing_lines.remove(build[0])
        else:
            build[0].amount = net


def set_status(line: CsBillingLine, status: str, today: date) -> None:
    """Change a line's status; the dates follow unless given."""
    if status == "todo":
        line.invoiced_on = None
        line.paid_on = None
    elif status == "invoiced":
        line.invoiced_on = line.invoiced_on or today
        line.paid_on = None
    elif status == "paid":
        line.paid_on = line.paid_on or today
        line.invoiced_on = line.invoiced_on or line.paid_on
    line.status = status


def ref_date(l: CsBillingLine) -> date | None:
    """The day a line counts on: invoiced, else planned."""
    return (l.invoiced_on or l.planned_on) if l.status != "todo" else l.planned_on


def paid_date(l: CsBillingLine) -> date | None:
    return (l.paid_on or l.invoiced_on or l.planned_on) if l.status == "paid" else None


def project_money(p: CsProject, day_rate: float | None, closed: bool) -> dict:
    """Sold, scheduled, invoiced, paid, cost and margin of one project."""
    build = sum((_d(l.amount) for l in p.billing_lines if l.kind == "build"), ZERO)
    run = sum((_d(l.amount) for l in p.billing_lines if l.kind == "run"), ZERO)
    net = p.net_amount
    sold = max(net or ZERO, build) + run
    est, spent = p.days_estimated, p.days_spent
    # A closed project costs what it took; an open one, at least what was planned.
    days = _d(spent) if closed else max(_d(est), _d(spent))
    rate = Decimal(str(day_rate)) if day_rate else None
    labour = (days * rate).quantize(Decimal("0.01")) if rate is not None else None
    expenses = sum((_d(e.amount) for e in p.expenses), ZERO)
    cost = (labour or ZERO) + expenses
    margin = sold - cost
    by = {s: sum((_d(l.amount) for l in p.billing_lines if l.status == s), ZERO) for s in STATUSES}
    return {
        "sold": _f(sold), "build": _f(build), "run": _f(run),
        # What the price still has to be split into (positive) or what the
        # schedule holds beyond it (negative). None without a price.
        "unscheduled": _f(net - build) if net is not None else None,
        "to_invoice": _f(by["todo"]), "invoiced": _f(by["invoiced"] + by["paid"]), "paid": _f(by["paid"]),
        "days": _f(days), "labour": _f(labour), "expense_total": _f(expenses), "cost": _f(cost),
        "margin": _f(margin) if sold or cost else None,
        "margin_pct": round(float(margin / sold * 100), 1) if sold else None,
        "rate_missing": rate is None and bool(days),
    }


def line_out(l: CsBillingLine) -> dict:
    return {"id": l.id, "kind": l.kind, "label": l.label, "amount": float(l.amount),
            "planned_on": _iso(l.planned_on), "status": l.status, "invoiced_on": _iso(l.invoiced_on),
            "paid_on": _iso(l.paid_on), "invoice_ref": l.invoice_ref}


def expense_out(e: CsExpense) -> dict:
    return {"id": e.id, "label": e.label, "amount": float(e.amount), "spent_on": _iso(e.spent_on)}


def _iso(d) -> str | None:
    return d.isoformat() if d else None


def month_add(d: date, n: int) -> date:
    m = d.month - 1 + n
    return date(d.year + m // 12, m % 12 + 1, 1)


# --------------------------------------------------------------------------
# The tribe's year
# --------------------------------------------------------------------------

def overview(db: Session, tribe_id: int, year: int, today: date, closed_keys: set[str]) -> dict:
    """Everything the Finances tab shows for one year."""
    cfg = get_settings(db, tribe_id)
    targets = year_targets(cfg, year)
    projects = (db.query(CsProject).filter(CsProject.tribe_id == tribe_id, CsProject.deleted_at.is_(None))
                .order_by(CsProject.title).all())
    months = [{"month": m, "invoiced": ZERO, "paid": ZERO, "planned": ZERO, "expenses": ZERO} for m in range(1, 13)]
    undated = ZERO
    landing = invoiced = paid = planned_left = expenses = ZERO
    pending = ZERO
    to_invoice, unpaid, rows = [], [], []
    end_of_month = month_add(today.replace(day=1), 1) - timedelta(days=1)
    late_before = today - timedelta(days=LATE_DAYS)
    in_year_ids: set[int] = set()

    def who(p):
        return {"project_id": p.id, "project": p.title, "client": p.client, "cost_code": p.cost_code}

    for p in projects:
        for l in p.billing_lines:
            amt = _d(l.amount)
            r = ref_date(l)
            if l.status == "todo":
                if r is None:
                    undated += amt
                elif r.year == year:
                    months[r.month - 1]["planned"] += amt
                    planned_left += amt
                if r is not None and r.year == year:
                    landing += amt
                    in_year_ids.add(p.id)
                if r is None or r <= end_of_month:
                    to_invoice.append({**who(p), **line_out(l), "late": bool(r and r < today)})
            else:
                if r is not None and r.year == year:
                    months[r.month - 1]["invoiced"] += amt
                    invoiced += amt
                    landing += amt
                    in_year_ids.add(p.id)
                pd = paid_date(l)
                if pd is not None and pd.year == year:
                    months[pd.month - 1]["paid"] += amt
                    paid += amt
                if l.status == "invoiced":
                    pending += amt
                    if l.invoiced_on is None or l.invoiced_on <= late_before:
                        unpaid.append({**who(p), **line_out(l),
                                       "days": (today - l.invoiced_on).days if l.invoiced_on else None})
        for e in p.expenses:
            if e.spent_on and e.spent_on.year == year:
                months[e.spent_on.month - 1]["expenses"] += _d(e.amount)
                expenses += _d(e.amount)
                in_year_ids.add(p.id)
        money = project_money(p, cfg["day_rate"], p.stage in closed_keys)
        if money["sold"] or money["cost"]:
            rows.append({"id": p.id, "title": p.title, "client": p.client, "stage": p.stage,
                         "cost_code": p.cost_code, "in_year": p.id in in_year_ids, **money})

    year_rows = [r for r in rows if r["in_year"]]
    sold_y = sum((_d(r["sold"]) for r in year_rows), ZERO)
    cost_y = sum((_d(r["cost"]) for r in year_rows), ZERO)
    margin_y = sold_y - cost_y
    to_invoice.sort(key=lambda x: (x["planned_on"] or "9999", x["project"].lower()))
    unpaid.sort(key=lambda x: (x["invoiced_on"] or "0000", x["project"].lower()))
    return {
        "tribe_id": tribe_id, "year": year, "today": today.isoformat(),
        "settings": {**cfg, **targets},
        "tiles": {
            "landing": _f(landing), "revenue_target": targets["revenue_target"],
            "invoiced": _f(invoiced), "planned": _f(planned_left), "undated": _f(undated),
            "paid": _f(paid), "pending": _f(pending),
            "margin": _f(margin_y) if sold_y or cost_y else None,
            "margin_pct": round(float(margin_y / sold_y * 100), 1) if sold_y else None,
            "margin_target": cfg["margin_target"],
            "expenses": _f(expenses), "expense_budget": targets["expense_budget"],
            "rate_missing": cfg["day_rate"] is None and any(r["days"] for r in year_rows),
        },
        "months": [{k: (_f(v) if isinstance(v, Decimal) else v) for k, v in m.items()} for m in months],
        "to_invoice": to_invoice,
        "unpaid": unpaid,
        "projects": rows,
        "late_days": LATE_DAYS,
    }


# --------------------------------------------------------------------------
# The workbook
# --------------------------------------------------------------------------

XL = {
    "fr": {
        "s_lines": "Echeancier", "s_exp": "Depenses", "s_proj": "Projets", "s_months": "Mois",
        "project": "Projet", "client": "Client", "cost_code": "Code d'imputation", "kind": "Type",
        "label": "Libelle", "amount": "Montant HT", "planned": "Prevu le", "status": "Statut",
        "invoiced_on": "Facture le", "paid_on": "Paye le", "ref": "Reference facture",
        "spent_on": "Date", "sold": "Vendu HT", "invoiced": "Facture HT", "paid": "Encaisse HT",
        "to_invoice": "A facturer HT", "days": "Jours", "labour": "Cout du temps", "expenses": "Depenses",
        "cost": "Cout total", "margin": "Marge", "margin_pct": "Marge %", "month": "Mois",
        "m_planned": "A facturer (prevu)",
        "st": {"todo": "A facturer", "invoiced": "Facture", "paid": "Paye"},
        "k": {"build": "Build", "run": "Run"},
    },
    "en": {
        "s_lines": "Schedule", "s_exp": "Expenses", "s_proj": "Projects", "s_months": "Months",
        "project": "Project", "client": "Client", "cost_code": "Cost code", "kind": "Type",
        "label": "Label", "amount": "Amount excl. VAT", "planned": "Planned on", "status": "Status",
        "invoiced_on": "Invoiced on", "paid_on": "Paid on", "ref": "Invoice reference",
        "spent_on": "Date", "sold": "Sold", "invoiced": "Invoiced", "paid": "Paid",
        "to_invoice": "To invoice", "days": "Days", "labour": "Time cost", "expenses": "Expenses",
        "cost": "Total cost", "margin": "Margin", "margin_pct": "Margin %", "month": "Month",
        "m_planned": "To invoice (planned)",
        "st": {"todo": "To invoice", "invoiced": "Invoiced", "paid": "Paid"},
        "k": {"build": "Build", "run": "Run"},
    },
}


def workbook(db: Session, tribe_id: int, year: int, today: date, closed_keys: set[str], lang: str) -> bytes:
    """The schedule, the expenses, the projects and the months as an Excel file,
    for the accounting. Every line of the tribe (any year) in the first two sheets."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    L = XL.get(lang, XL["fr"])
    ov = overview(db, tribe_id, year, today, closed_keys)
    projects = (db.query(CsProject).filter(CsProject.tribe_id == tribe_id, CsProject.deleted_at.is_(None))
                .order_by(CsProject.title).all())
    wb = Workbook()

    def sheet(ws, head, rows, money_cols=()):
        ws.append(head)
        for c in ws[1]:
            c.font = Font(bold=True)
        for r in rows:
            ws.append(r)
        for col in money_cols:
            for cell in ws.iter_cols(min_col=col, max_col=col, min_row=2):
                for c in cell:
                    c.number_format = '#,##0.00'
        for i, h in enumerate(head, start=1):
            ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = max(12, len(str(h)) + 4)
        ws.freeze_panes = "A2"

    ws = wb.active
    ws.title = L["s_lines"]
    sheet(ws, [L["project"], L["client"], L["cost_code"], L["kind"], L["label"], L["amount"], L["planned"],
               L["status"], L["invoiced_on"], L["paid_on"], L["ref"]],
          [[p.title, p.client, p.cost_code, L["k"].get(l.kind, l.kind), l.label, float(l.amount), l.planned_on,
            L["st"].get(l.status, l.status), l.invoiced_on, l.paid_on, l.invoice_ref]
           for p in projects for l in p.billing_lines], money_cols=(6,))
    sheet(wb.create_sheet(L["s_exp"]), [L["project"], L["client"], L["cost_code"], L["label"], L["amount"], L["spent_on"]],
          [[p.title, p.client, p.cost_code, e.label, float(e.amount), e.spent_on]
           for p in projects for e in p.expenses], money_cols=(5,))
    sheet(wb.create_sheet(L["s_proj"]),
          [L["project"], L["client"], L["cost_code"], L["sold"], L["invoiced"], L["paid"], L["to_invoice"],
           L["days"], L["labour"], L["expenses"], L["cost"], L["margin"], L["margin_pct"]],
          [[r["title"], r["client"], r["cost_code"], r["sold"], r["invoiced"], r["paid"], r["to_invoice"],
            r["days"], r["labour"], r["expense_total"], r["cost"], r["margin"], r["margin_pct"]] for r in ov["projects"]],
          money_cols=(4, 5, 6, 7, 9, 10, 11, 12))
    sheet(wb.create_sheet(f'{L["s_months"]} {year}'),
          [L["month"], L["invoiced"], L["paid"], L["m_planned"], L["expenses"]],
          [[f"{m['month']:02d}/{year}", m["invoiced"], m["paid"], m["planned"], m["expenses"]] for m in ov["months"]],
          money_cols=(2, 3, 4, 5))
    from .sheetsafe import neutralize_workbook
    neutralize_workbook(wb)   # a project title or label typed as "=..." stays text
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
