"""What is happening in finance right now, for the people who answer for it.
Written by Poiesis, and read-only.

A dashboard answers "how did the quarter go". These answer "what needs me today": what is
waiting and for how long, what is committed and owed at this moment, what the rules flagged,
and what people are doing as they do it. They are what the live board (frontend/finance.js,
`fin.blueprints.live`) is drawn from, and it asks again whenever something happens
(/api/platform/stream).

    GET /api/finance/pulse                    the position now: figures, work in flight, what needs attention,
                                              what waits for my decision, what happened today
    GET /api/finance/activity?since=&limit=   what people did, in the words of the business, newest first

Nothing here is kept or counted apart from the records: every figure is read from the documents
and the audit trail at the moment it is asked for, so the board cannot disagree with the screens.
"""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from ..kernel.api import changes_since, latest_change
from ..kernel.context import current
from ..kernel.models import AuditEvent
from ..kernel.policy import can, policy
from . import operations as ops
from . import rules as fin
from . import standard
from .api import (AMOUNT_OF, OPEN_INVOICE, Book, Scope, ZERO, _budget_rows, _budget_totals, _money, _words, document,
                  get_controls, get_renewals)
from .money import D
from .operations import model
from .periods import as_date
from .rules import get

# The work in flight, in the order it flows: (key, what it is called, the record, its states).
STAGES = (
    ("drafted", "Being written", "requisition", ("draft",)),
    ("awaiting", "Awaiting approval", "requisition", ("submitted",)),
    ("to_order", "To order", "requisition", ("approved",)),
    ("to_send", "Orders to send", "purchase_order", ("approved",)),
    ("with_suppliers", "With suppliers", "purchase_order", ("sent", "partially_received")),
    ("to_match", "Invoices to match", "invoice", ("received",)),
    ("held", "Invoices held", "invoice", ("exception",)),
    ("to_approve", "To approve for payment", "invoice", ("matched",)),
    ("to_pay", "To pay", "invoice", ("approved", "scheduled")),
    ("runs", "Payment runs in progress", "payment_run", ("proposed", "approved")),
)
LEVELS = {"down": 0, "warn": 1, "info": 2, "ok": 3}
GOOD = {"approved", "matched", "paid", "received", "completed", "released", "active", "signed", "applied", "ordered", "sent",
        "scheduled"}
BAD = {"rejected", "exception", "cancelled", "failed", "suspended", "terminated", "expired"}


def _value(book: Book, table: str, rows: list[Any]) -> Decimal:
    column = AMOUNT_OF.get(table)
    if not column or column not in book.columns(table):
        return ZERO
    return sum((book.in_base(r, get(r, column, 0)) for r in rows), ZERO)


def _age(then: Any, now: dt.datetime) -> float | None:
    """Days since, to one decimal."""
    if then is None:
        return None
    if isinstance(then, dt.datetime):
        moment = then if then.tzinfo else then.replace(tzinfo=dt.timezone.utc)
    else:
        day = as_date(then)
        if day is None:
            return None
        moment = dt.datetime.combine(day, dt.time(), tzinfo=dt.timezone.utc)
    return round(max(0.0, (now - moment).total_seconds() / 86400), 1)


def _days(value: float | None) -> str:
    if value is None:
        return ""
    if value < 1:
        hours = max(1, round(value * 24))
        return f"{hours} hour{'s' if hours != 1 else ''}"
    whole = round(value)
    return f"{whole} day{'s' if whole != 1 else ''}"


def _plural(count: int, one: str, many: str | None = None) -> str:
    return f"{count:,} {one if count == 1 else (many or one + 's')}"


def pulse(db: Session) -> dict[str, Any]:
    scope = Scope(compare="none")
    book = Book(db, scope)
    day = scope.today
    now = dt.datetime.now(dt.timezone.utc)
    currency = book.base
    roles = policy().roles

    def cash(value: Any) -> str:
        from . import money
        return money.fmt(value, currency, compact=True)

    # ---- what waits for a decision
    waiting = [w for w in ops.waiting(db) if can(f"{w['entity']}:read")]
    for w in waiting:
        w["amount"] = book.in_base(w["record"], get(w["record"], AMOUNT_OF.get(w["entity"], "amount"), 0))
        w["age"] = _age(get(w["record"], "submitted_at") or w["requested_at"], now)
    late = [w for w in waiting if w["overdue"]]
    mine = [w for w in waiting if w["can_decide"]]
    oldest = max((w["age"] or 0 for w in waiting), default=None)

    # ---- the position now
    invoices = book.all("invoice")
    open_invoices = [i for i in invoices if get(i, "status", "") in OPEN_INVOICE]
    overdue = [i for i in open_invoices if get(i, "due_date") and as_date(i.due_date) < day]
    very_late = [i for i in overdue if (day - as_date(i.due_date)).days > 60]
    held = [i for i in invoices if get(i, "status", "") == "exception"]
    week = day + dt.timedelta(days=7)
    due_soon = [i for i in invoices if get(i, "status", "") in ("approved", "scheduled") and get(i, "due_date")
                and as_date(i.due_date) <= week]
    orders = [o for o in book.all("purchase_order") if get(o, "status", "") in ("approved", "sent", "partially_received", "received")]
    committed = sum((max(ZERO, book.in_base(o, get(o, "amount", 0)) - book.in_base(o, get(o, "invoiced_amount", 0)))
                     for o in orders), ZERO)
    rows = _budget_rows(book, "cost_center", scope) if book.has("budget_line") else []
    year = _budget_totals(rows, scope) if rows else {}

    tiles: list[dict[str, Any]] = []

    def tile(key: str, label: str, value: Any, unit: str, sub: str = "", *, tone: str = "", good: str = "down",
             drill: dict[str, Any] | None = None, count: int | None = None, about: str = "") -> None:
        tiles.append({"key": key, "label": label, "value": value, "unit": unit, "sub": sub, "tone": tone, "good": good,
                      "drill": drill, "count": count, "about": about})

    if any(book.has(t) for t in ("requisition", "purchase_order", "invoice", "payment_run")):
        tile("awaiting", "Waiting for a decision", _money(sum((w["amount"] for w in waiting), ZERO)), "money",
             (_plural(len(waiting), "request") + (f" · oldest {_days(oldest)}" if oldest else "")) if waiting else "Nothing waits",
             tone="down" if late else ("warn" if waiting else "ok"), count=len(waiting),
             about="Requisitions, orders, invoices and payment runs waiting for someone's approval")
    if book.has("purchase_order"):
        tile("commitments", "Committed, not yet invoiced", _money(committed), "money", _plural(len(orders), "open order"),
             drill={"entity": "purchase_order", "status": "approved,sent,partially_received,received", "dated": False},
             count=len(orders), about="Orders placed whose invoices have not arrived: what the organisation already owes in effect")
    if book.has("invoice"):
        tile("payables", "Owed to suppliers", _money(_value(book, "invoice", open_invoices)), "money",
             _plural(len(open_invoices), "open invoice"), count=len(open_invoices),
             drill={"entity": "invoice", "status": ",".join(OPEN_INVOICE), "dated": False, "sort": "due_date"})
        tile("overdue", "Overdue", _money(_value(book, "invoice", overdue)), "money",
             (_plural(len(overdue), "invoice") + (f" · {len(very_late)} over 60 days" if very_late else "")) if overdue
             else "Nothing is overdue", tone="down" if very_late else ("warn" if overdue else "ok"), count=len(overdue),
             drill={"entity": "invoice", "overdue": True, "dated": False, "sort": "due_date"})
        tile("held", "Invoices held", _money(_value(book, "invoice", held)), "money",
             _plural(len(held), "exception") if held else "Nothing is held", tone="warn" if held else "ok", count=len(held),
             drill={"entity": "invoice", "status": "exception", "dated": False, "sort": "-amount"})
        tile("due_week", "To pay this week", _money(_value(book, "invoice", due_soon)), "money",
             _plural(len(due_soon), "approved invoice"), count=len(due_soon), good="",
             drill={"entity": "invoice", "status": "approved,scheduled", "dated": False, "sort": "due_date"})
    if year:
        tile("budget", "Budget used, this year", year.get("utilisation_pct"), "pct",
             f"forecast {year.get('forecast_pct')}% at this rate" if year.get("forecast_pct") is not None else "",
             tone={"exceeded": "down", "warning": "warn"}.get(str(year.get("position")), "ok"),
             about="Spend and commitments against the fiscal year's budget")

    # ---- the work in flight
    pipeline = []
    for key, label, table, states in STAGES:
        if not book.has(table):
            continue
        found = [r for r in book.all(table) if get(r, "status", "") in states]
        pipeline.append({"key": key, "label": label, "entity": table, "status": ",".join(states), "count": len(found),
                         "value": _money(_value(book, table, found))})

    # ---- what needs attention
    attention: list[dict[str, Any]] = []

    def flag(key: str, level: str, title: str, detail: str = "", *, value: Any = None, count: int | None = None,
             rule: str = "", drill: dict[str, Any] | None = None) -> None:
        attention.append({"key": key, "level": level, "title": title, "detail": detail, "value": value, "count": count,
                          "rule": rule, "drill": drill})

    exceeded = [r for r in rows if r.get("position") == "exceeded"]
    nearly = [r for r in rows if r.get("position") == "warning"]
    if exceeded:
        worst = sorted(exceeded, key=lambda r: r.get("available") or 0)[:3]
        flag("over_budget", "down", f"{_plural(len(exceeded), 'cost centre')} above the year's budget",
             "; ".join(f"{r['label']} by {cash(-(r.get('available') or 0))}" for r in worst), count=len(exceeded), rule="FIN-02",
             value=_money(sum((D(-(r.get("available") or 0)) for r in exceeded), ZERO)))
    if nearly:
        flag("near_budget", "warn", f"{_plural(len(nearly), 'cost centre')} close to the year's budget",
             ", ".join(r["label"] for r in nearly[:4]), count=len(nearly), rule="FIN-02")
    if late:
        flag("late_approvals", "down", f"{_plural(len(late), 'approval')} waiting longer than allowed",
             "; ".join(f"{get(w['record'], 'reference', '')} with the {str(w['approver']).lower()}"
                       for w in sorted(late, key=lambda w: -(w["age"] or 0))[:3]),
             count=len(late), value=_money(sum((w["amount"] for w in late), ZERO)), rule="PROC-02")
    if waiting:
        big = max(waiting, key=lambda w: w["amount"])
        if big["amount"] >= D(fin.first_limit() or 0) * 5:
            flag("large_request", "info", f"{cash(big['amount'])} is waiting for the {str(big['approver']).lower()}",
                 f"{get(big['record'], 'reference', '')} · {get(big['record'], 'title', '') or ''} · asked by {big['requested_by']}".strip(" ·"),
                 value=_money(big["amount"]), rule="PROC-02",
                 drill={"entity": big["entity"], "where": f"reference:{get(big['record'], 'reference', '')}", "dated": False})
    if very_late:
        flag("very_overdue", "down", f"{cash(_value(book, 'invoice', very_late))} is more than 60 days overdue",
             _plural(len(very_late), "invoice"), count=len(very_late), value=_money(_value(book, "invoice", very_late)),
             rule="FIN-03", drill={"entity": "invoice", "bucket": "61-90", "dated": False})
    stale_after = float(fin.POLICY.exception_hours or 72) / 24
    stale = [i for i in held if (_age(get(i, "received_at") or get(i, "invoice_date"), dt.datetime.combine(
        day, dt.time(23, 59), tzinfo=dt.timezone.utc)) or 0) > stale_after]
    if stale:
        flag("stale_exceptions", "warn", f"{_plural(len(stale), 'invoice')} held longer than {_days(stale_after)}",
             f"{cash(_value(book, 'invoice', stale))} waiting for someone to explain the difference", count=len(stale),
             value=_money(_value(book, "invoice", stale)), rule="PROC-01",
             drill={"entity": "invoice", "status": "exception", "dated": False, "sort": "invoice_date"})
    try:
        controls = {c["key"]: c for c in get_controls(days=90, db=db, scope=scope)["controls"]}
    except Exception:  # noqa: BLE001 — a control this person may not read is not theirs to be told of
        controls = {}
    for key, one, many in (("duplicates", "possible duplicate invoice", "possible duplicate invoices"),
                           ("splits", "request that looks like one purchase split in two", "requests that look like one purchase split"),
                           ("unapproved_supplier", "order with a supplier that is not approved",
                            "orders with a supplier that is not approved")):
        found = controls.get(key) or {}
        if found.get("count"):
            flag(key, "warn", _plural(found["count"], one, many), found.get("about", ""), count=found["count"],
                 value=found.get("amount"), rule=found.get("rule", ""))
    if book.has("contract"):
        try:
            soon = get_renewals(within=30, db=db, scope=scope)
        except Exception:  # noqa: BLE001
            soon = {"count": 0}
        if soon.get("count"):
            flag("renewals", "info", f"{_plural(soon['count'], 'contract')} to decide on within 30 days",
                 "; ".join(f"{r.get('title') or r.get('reference')} by {r.get('decide_by')}" for r in soon["rows"][:3]),
                 count=soon["count"], value=soon.get("annual_value"), rule="PROC-07")
    attention.sort(key=lambda a: (LEVELS.get(a["level"], 9), -float(a.get("value") or 0)))

    # ---- what waits for me
    labels = dict(roles)
    decisions = []
    for w in sorted(mine, key=lambda w: -(w["age"] or 0))[:8]:
        rec = document(book, w["entity"], w["record"])
        decisions.append({**{k: rec.get(k) for k in ("reference", "title", "supplier_name", "cost_center_name", "status", "currency")},
                          "id": w["record"].id, "entity": w["entity"], "approval_id": w["approval_id"], "amount": _money(w["amount"]),
                          "requested_by": w["requested_by"], "requested_at": w["requested_at"], "reason": w["reason"],
                          "approver": labels.get(w["approver_role"], w["approver"]), "overdue": w["overdue"], "can_decide": True,
                          "waiting": _days(w["age"])})

    # ---- what happened today
    start = dt.datetime.combine(now.date(), dt.time(), tzinfo=dt.timezone.utc)
    tables = [t for t in standard.ORDER if book.has(t)]
    moves = db.query(AuditEvent).filter(AuditEvent.at >= start, AuditEvent.entity.in_(tables)).all() if tables else []

    def to(event: AuditEvent) -> str:
        changed = (event.changes or {}).get("status") if isinstance(event.changes, dict) else None
        return str(changed[-1]) if isinstance(changed, list) and changed else ""
    today = {
        "events": len(moves),
        "raised": sum(1 for e in moves if e.action == "create" and e.entity in ("requisition", "purchase_order")),
        "approved": sum(1 for e in moves if e.action == "transition" and to(e) == "approved"),
        "rejected": sum(1 for e in moves if to(e) == "rejected"),
        "received": sum(1 for e in moves if e.entity == "purchase_order" and to(e) in ("received", "partially_received")),
        "matched": sum(1 for e in moves if e.entity == "invoice" and to(e) == "matched"),
        "held": sum(1 for e in moves if e.entity == "invoice" and to(e) == "exception"),
        "paid": sum(1 for e in moves if to(e) in ("paid", "released", "completed")),
        "people": len({e.actor_name for e in moves if e.actor_kind == "user"}),
    }
    return {"as_of": now, "today": day, "currency": currency, "fiscal_year": scope.calendar.label("year", day),
            "cursor": latest_change(db), "tiles": tiles, "pipeline": pipeline, "attention": attention,
            "decisions": decisions, "waiting_for_me": len(mine), "day": today,
            "who": {"name": current().name, "roles": [labels.get(r, _words(r)) for r in current().roles]}}


# ------------------------------------------------------------------------------ what people did

_STATES = re.compile(r"(?P<from>[A-Z][^→:“”]*?) → (?P<to>[^—(]+)")
_BY = re.compile(r"\((approved by [^)]+)\)")


def _told(book: Book, event: dict[str, Any]) -> dict[str, Any] | None:
    """An audit event as a line of the feed: who, what they did, to what, and what it left.
    A request for approval is not a line of its own: it is where the move before it left the record."""
    entity = event.get("entity") or ""
    if entity not in standard.ENTITIES or not book.has(entity):
        return None
    action = str(event.get("action") or "")
    raw = str(event.get("summary") or "")
    if action == "approval" and raw.lower().startswith("approval requested"):
        return None
    record = book.by_id(entity).get(event.get("entity_id"))
    reference = str(get(record, "reference", "") or get(record, "code", "") or "")
    text = raw
    if reference and event.get("entity_id") is not None:
        for name in (entity, entity.replace("_", " ")):
            text = re.sub(rf"\b{re.escape(name)} {event['entity_id']}\b", reference, text, flags=re.I)
    text = text.strip()
    note = text.rsplit(" — ", 1)[1].strip() if " — " in text else ""
    body = text.rsplit(" — ", 1)[0] if note else text
    states = _STATES.search(body.split(": ", 1)[1] if ": " in body else body)
    by = _BY.search(body)
    to = str(event.get("to") or "")
    low = body.lower()
    if action == "create":
        headline = "Raised"
    elif action == "approval":
        headline = "Rejected" if low.startswith("rejected") else "Approved" if low.startswith("approved") else "Decided"
    elif action == "transition":
        headline = body.split(": ", 1)[0] if ": " in body else _words(to) or "Moved"
    elif action == "connector":
        headline = "Sent to the ERP" if "erp" in low else "Sent to another system"
    elif action == "rule":
        headline = "Refused by a rule"
    elif action == "sla":
        headline = "Waiting too long"
    else:
        headline = _words(action)
    tone = ("down" if action == "sla" or to in ("rejected", "failed") or headline == "Rejected"
            else "warn" if action == "rule" or to in BAD else "ok" if to in GOOD or headline == "Approved" else "info")
    out = {"id": event["id"], "at": event["at"], "actor": event.get("actor") or "", "action": action, "entity": entity,
           "entity_id": event.get("entity_id"), "headline": headline, "text": text, "reference": reference, "to": to,
           "from_label": states.group("from").replace(reference, "").strip() if states else "",
           "to_label": (states.group("to").strip() if states else "") or (_words(to) if to else ""),
           "by": by.group(1) if by else "", "note": note, "tone": tone, "rule": event.get("rule"),
           "what": standard.ENTITIES[entity]["title"]}
    if record is not None:
        column = AMOUNT_OF.get(entity)
        if column and column in book.columns(entity):
            out["amount"] = _money(book.in_base(record, get(record, column, 0)))
        out["title"] = get(record, "title", None) or get(record, "name", None)
        if get(record, "supplier_id") and book.has("supplier"):
            out["supplier"] = book.names("supplier").get(get(record, "supplier_id"))
        if get(record, "cost_center_id") and book.has("cost_center"):
            out["cost_center"] = book.names("cost_center").get(get(record, "cost_center_id"))
    return out


def activity(db: Session, since: int | None = None, limit: int = 40) -> dict[str, Any]:
    """What people did to the records of the function, in its words, newest first."""
    limit = max(1, min(int(limit), 200))
    found = changes_since(db, current(), since, limit=500 if since is not None else limit * 3)
    book = Book(db, Scope(compare="none"))
    seen = [t for t in (_told(book, e) for e in found["events"] if e.get("action") != "update") if t]
    return {"cursor": found["cursor"], "count": len(seen), "events": seen[::-1][:limit]}

