"""People at work, for a live board to show: a requester asks, approvers decide, a buyer orders,
goods arrive, accounts payable matches. Every step goes through the application's own API as the
person whose job it is, exactly as their screens would, so every rule and approval applies.

    python tools/finance/activity.py http://localhost:8118                 five minutes of work
    python tools/finance/activity.py http://localhost:8130 --minutes 2 --every 4

Open the application as the CFO (Sofia) on "Finance live" and watch. It changes the application's
records: use it on a demonstration, never on an application people rely on.
"""
import json
import random
import sys
import time
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else "http://localhost:8130").rstrip("/")


def option(name: str, default: float) -> float:
    return float(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default


MINUTES, EVERY = option("--minutes", 5), option("--every", 6)
NEEDS = [("Pallet wrap, 40 rolls", 640), ("Forklift service", 1850), ("Safety boots, 25 pairs", 1375), ("Label printer", 890),
         ("Racking inspection", 2400), ("Hand scanners, 6", 4300), ("Conveyor belt section", 7800), ("Dock leveller repair", 3200),
         ("Temporary staff, two weeks", 9600), ("Cold store sensors", 5150), ("Office chairs, 12", 2880), ("Penetration test", 14500)]
WHY = ["The old ones fail at peak", "Due under the maintenance plan", "Requested by the site manager", "Replacement at end of life",
       "Needed before the audit", "Two have failed this month"]
_tokens: dict[str, str] = {}


def call(user: str, path: str, body: dict | None = None, method: str | None = None) -> tuple[int, dict | list | None]:
    if user not in _tokens:
        req = urllib.request.Request(BASE + "/api/auth/sign-in", method="POST", data=json.dumps({"username": user}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            _tokens[user] = json.loads(r.read().decode())["token"]
    req = urllib.request.Request(BASE + "/api" + path, method=method or ("POST" if body is not None else "GET"),
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + _tokens[user], "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode() or "null")
    except urllib.error.HTTPError as exc:
        text = exc.read().decode()
        try:
            return exc.code, json.loads(text)
        except ValueError:
            return exc.code, {"detail": text[:200]}


def people() -> dict[str, list[str]]:
    """Who holds each role, from the application's own sign-in page."""
    req = urllib.request.Request(BASE + "/api/auth/personas")
    with urllib.request.urlopen(req, timeout=30) as r:
        found = json.loads(r.read().decode())["personas"]
    out: dict[str, list[str]] = {}
    for p in found:
        for role in p.get("roles", []):
            out.setdefault(role["key"] if isinstance(role, dict) else role, []).append(p["username"])
    return out


def say(who: str, what: str) -> None:
    print(f"  {time.strftime('%H:%M:%S')}  {who:<10} {what}", flush=True)


def ask_for_something(who: dict[str, list[str]]) -> None:
    user = random.choice(who.get("requester") or who.get("admin"))
    title, amount = random.choice(NEEDS)
    amount = round(amount * random.uniform(0.8, 1.25), 2)
    _, centres = call(user, "/finance/dimensions")
    centre = random.choice(centres["dimensions"]["cost_center_id"]["options"])["value"]
    code, made = call(user, "/finance/requisitions", {"title": title, "amount": amount, "cost_center_id": centre})
    if code != 201:
        say(user, f"could not raise a requisition: {made}")
        return
    code, out = call(user, f"/platform/workflows/requisition/{made['id']}/submit", {"reason": random.choice(WHY)})
    say(user, f"raised {made['reference']} ({title}, {amount:,.2f})" + (" and submitted it" if code == 200 else f"; submitting it was refused: {out.get('detail')}"))


def decide(who: dict[str, list[str]]) -> None:
    _, waiting = call((who.get("admin") or ["alex"])[0], "/finance/approvals?mine=false")
    rows = (waiting or {}).get("rows") or []
    random.shuffle(rows)
    for row in rows:
        for user in who.get(row["approver_role"], []):
            yes = random.random() < 0.85
            code, out = call(user, f"/platform/approvals/{row['approval_id']}/{'approve' if yes else 'reject'}",
                             {"note": "Approved" if yes else "Not in this quarter's plan"})
            if code == 200:
                say(user, f"{'approved' if yes else 'rejected'} {row.get('reference')} ({row.get('amount'):,.2f})")
                return
    say("-", "nothing could be decided just now")


def order(who: dict[str, list[str]]) -> None:
    user = random.choice(who.get("buyer") or who.get("admin"))
    _, approved = call(user, "/finance/documents?entity=requisition&status=approved&dated=false&limit=40")
    _, suppliers = call(user, "/finance/documents?entity=supplier&status=active&dated=false&limit=60")
    rows = (approved or {}).get("rows") or []
    if not rows or not (suppliers or {}).get("rows"):
        say(user, "has nothing to order")
        return
    row = random.choice(rows)
    code, out = call(user, f"/finance/requisitions/{row['id']}/order", {"supplier_id": row.get("supplier_id") or random.choice(suppliers["rows"])["id"]})
    if code != 200:
        code, out = call(user, f"/finance/requisitions/{row['id']}/order", {"supplier_id": random.choice(suppliers["rows"])["id"]})
    if code != 200:
        say(user, f"could not raise the order of {row['reference']}: {out.get('detail')}")
        return
    sent, _ = call(user, f"/finance/purchase-orders/{out['purchase_order_id']}/send", {})
    say(user, f"raised {out['reference']} from {row['reference']}" + (" and sent it" if sent == 200 else ""))


def receive(who: dict[str, list[str]]) -> None:
    user = random.choice(who.get("requester") or who.get("admin"))
    _, due = call(user, "/finance/documents?entity=purchase_order&status=sent,partially_received&dated=false&limit=60")
    rows = (due or {}).get("rows") or []
    if not rows:
        say(user, "has nothing to receive")
        return
    row = random.choice(rows)
    left = round(float(row["amount"]) - float(row.get("received_amount") or 0), 2)
    part = left if random.random() < 0.7 else round(left / 2, 2)
    code, out = call(user, f"/finance/purchase-orders/{row['id']}/receive", {"amount": part})
    say(user, f"received {row['reference']} {'in full' if code == 200 and out.get('in_full') else 'in part'}" if code == 200
        else f"could not receive {row['reference']}: {out.get('detail')}")


def match(who: dict[str, list[str]]) -> None:
    user = random.choice(who.get("ap_clerk") or who.get("admin"))
    _, arrived = call(user, "/finance/documents?entity=invoice&status=received&dated=false&limit=40")
    rows = (arrived or {}).get("rows") or []
    if not rows:
        say(user, "has no invoice to match")
        return
    row = random.choice(rows)
    code, out = call(user, f"/finance/invoices/{row['id']}/match", {})
    say(user, f"matched {row['reference']}: {str(out.get('status', '')).replace('_', ' ')}" if code == 200
        else f"could not match {row['reference']}: {out.get('detail')}")


def main() -> int:
    who = people()
    steps = [ask_for_something, ask_for_something, decide, decide, order, receive, match]
    until = time.time() + MINUTES * 60
    print(f"People at work in {BASE} for {MINUTES:g} minutes, something every {EVERY:g} seconds or so. Ctrl+C stops it.")
    try:
        while time.time() < until:
            try:
                random.choice(steps)(who)
            except Exception as exc:  # noqa: BLE001 — one step that fails is said, and the work goes on
                say("-", f"a step failed: {exc}")
            time.sleep(max(0.5, random.uniform(EVERY * 0.5, EVERY * 1.5)))
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
