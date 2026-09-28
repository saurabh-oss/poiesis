"""The live board in a real browser: it stays open while other people work, and is never reloaded.

Runs in a Playwright image on the application's network (tools/finance/README.md):
    python browse_live.py http://frontend /out [light|dark]
The CFO has the board open. A requester raises and submits a request through the API, as her own
screen would; the board must show it within seconds. The CFO then decides what waits for her, on
the board. It changes records: run it against a fresh deployment.
"""
import json
import time
import urllib.error
import urllib.request

from browse import BASE, Session, expect, passed, problems, token_for
from playwright.sync_api import sync_playwright

SCREEN = "finance_live"
WITHIN = 9000          # a change is on the board within this many milliseconds


def call(user: str, path: str, body: dict | None = None, method: str | None = None) -> dict:
    req = urllib.request.Request(BASE + "/api" + path, method=method or ("POST" if body is not None else "GET"),
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + token_for(user), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode() or "null")
    except urllib.error.HTTPError as exc:
        raise AssertionError(f"{method or 'POST'} {path} -> {exc.code} {exc.read().decode()[:300]}") from None


def board(s: Session) -> dict:
    return s.page.evaluate("""() => {
        const text = (el) => (el ? el.innerText.split(String.fromCharCode(10)).join(' ').trim() : '');
        const b = document.querySelector('.fin-live-board');
        return { state: b ? b.dataset.state : null, word: text(document.querySelector('.fin-live-state')),
            tiles: Object.fromEntries([...document.querySelectorAll('.fin-live-tile')].map((t) => [t.dataset.key,
                { value: text(t.querySelector('.fin-live-value')), sub: text(t.querySelector('.fin-live-sub')), moved: text(t.querySelector('.fin-live-moved.on')),
                  changed: t.classList.contains('changed') }])),
            stages: Object.fromEntries([...document.querySelectorAll('.fin-stage')].map((c) => [c.dataset.stage, Number(text(c.querySelector('b')).replace(/,/g, ''))])),
            alerts: [...document.querySelectorAll('.fin-alert')].map((a) => a.dataset.alert),
            feed: [...document.querySelectorAll('.fin-feed-line')].map((l) => text(l)),
            fresh: document.querySelectorAll('.fin-feed-line.new').length,
            decisions: [...document.querySelectorAll('.fin-decision')].map((d) => text(d.querySelector('.fin-decision-text'))),
            today: Object.fromEntries([...document.querySelectorAll('.fin-day-cell')].map((c) => [text(c.querySelector('span')), Number(text(c.querySelector('b')))])),
            widgets: document.querySelectorAll('.fin-live-board .fin-widget svg, .fin-live-board .fin-budget-row').length,
            nav: [...document.querySelectorAll('.sidebar .nav-label')].map((l) => l.innerText.trim().toUpperCase()),
            wide: document.documentElement.scrollWidth > window.innerWidth + 2 };
    }""")


def open_board(s: Session, state: str = "live") -> None:
    s.where = SCREEN
    s.page.goto("about:blank")
    s.page.goto(f"{BASE}/#/{SCREEN}")
    s.page.wait_for_selector(".fin-live-board .fin-live-tile", timeout=25000)
    s.page.wait_for_function(f"() => document.querySelector('.fin-live-board').dataset.state === '{state}'", timeout=20000)
    s.page.wait_for_function("() => !document.querySelector('.fin-live-board .skeleton')", timeout=20000)
    s.page.wait_for_timeout(1200)


def raise_and_submit(title: str, amount: float, reason: str = "") -> dict:
    made = call("nadia", "/finance/requisitions", {"title": title, "amount": amount, "cost_center_id": 4})
    call("nadia", f"/platform/workflows/requisition/{made['id']}/submit", {"reason": reason})
    return made


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        cfo = Session(browser, "sofia")
        open_board(cfo)
        first = board(cfo)
        expect("the people who oversee the function have the live board, and it says it is live",
               first["state"] == "live" and first["word"].upper().startswith("LIVE") and "INSIGHT" in first["nav"], json.dumps(first)[:400])
        expect("it shows the position of this moment, the work in flight, what needs attention and what waits for her",
               list(first["tiles"]) == ["awaiting", "commitments", "payables", "overdue", "held", "due_week", "budget"]
               and all(t["value"] not in ("", "—") for t in first["tiles"].values()) and len(first["stages"]) == 10
               and "over_budget" in first["alerts"] and len(first["decisions"]) >= 1 and first["widgets"] >= 2 and not first["wide"],
               json.dumps(first)[:900])
        cfo.text_ok()
        cfo.shot("live")

        # ---- someone else works; the board is not touched
        made = raise_and_submit("Dock levellers, bay 3", 3200, "The hydraulics have failed")
        t0 = time.time()
        cfo.page.wait_for_function(
            "(ref) => [...document.querySelectorAll('.fin-feed-line')].some((l) => l.innerText.includes(ref))", arg=made["reference"], timeout=WITHIN)
        took = round(time.time() - t0, 1)
        cfo.page.wait_for_function("(n) => Number(document.querySelector('.fin-stage[data-stage=awaiting] b').innerText) === n",
                                   arg=first["stages"]["awaiting"] + 1, timeout=WITHIN)
        cfo.page.wait_for_selector(".fin-live-tile[data-key=awaiting] .fin-live-moved.on", timeout=WITHIN)
        cfo.page.wait_for_timeout(1200)          # a figure moves to its new value; it is read once it is there
        now = board(cfo)
        line = next(l for l in now["feed"] if made["reference"] in l)
        print(f"         on the board {took}s after it happened")
        expect("a request raised by someone else is on the board within seconds, without the board being reloaded",
               took < WITHIN / 1000 and "Nadia Rahman" in line and "submit for approval" in line.lower() and "Awaiting approval" in line
               and "£3.2k" in line and "The hydraulics have failed" in line, line)
        expect("the figures move with it, and say by how much and when",
               now["stages"]["awaiting"] == first["stages"]["awaiting"] + 1 and now["tiles"]["awaiting"]["value"] != first["tiles"]["awaiting"]["value"]
               and now["tiles"]["awaiting"]["moved"].startswith("▲ £3.2k at ") and now["tiles"]["awaiting"]["sub"] != first["tiles"]["awaiting"]["sub"]
               and now["today"]["Raised"] == first["today"]["Raised"] + 1 and now["tiles"]["payables"]["moved"] == "",
               json.dumps({k: now[k] for k in ("stages", "today")}) + json.dumps(now["tiles"]["awaiting"]))
        cfo.text_ok()
        cfo.shot("live-changed")

        # ---- she decides what waits for her, where she is
        waiting = len(now["decisions"])
        cfo.page.locator(".fin-decision button[data-action=approve]").first.click()
        cfo.page.wait_for_selector(".modal textarea[name=note]", timeout=10000)
        cfo.page.locator(".modal textarea[name=note]").fill("Approved: the line is down without them")
        cfo.page.locator(".modal button[type=submit]").click()
        cfo.page.wait_for_function("(n) => document.querySelectorAll('.fin-decision').length === n", arg=waiting - 1, timeout=WITHIN)
        cfo.page.wait_for_function("() => [...document.querySelectorAll('.fin-feed-line')].some((l) => /Sofia Lindgren/.test(l.innerText))", timeout=WITHIN)
        decided = board(cfo)
        expect("a decision made on the board leaves her list and joins what is happening",
               len(decided["decisions"]) == waiting - 1 and any("Sofia Lindgren" in l and "approved" in l.lower() for l in decided["feed"])
               and decided["today"]["Approved"] == now["today"]["Approved"] + 1, json.dumps(decided["feed"][:3]))

        # ---- a figure opens the records behind it; a line opens its record
        cfo.page.locator(".fin-live-tile[data-key=held]").click()
        cfo.page.wait_for_selector(".drawer table tbody tr", timeout=15000)
        expect("a figure opens the records behind it", cfo.page.locator(".drawer table tbody tr").count() >= 1
               and "£" in cfo.page.locator(".drawer .fin-drill-head").inner_text())
        cfo.close_overlay()
        cfo.page.locator(".fin-feed-line", has_text=made["reference"]).first.click()
        cfo.page.wait_for_selector(".drawer .kv", timeout=15000)
        expect("a line of what is happening opens its record", made["reference"] in cfo.page.locator(".drawer-head").inner_text())
        cfo.close_overlay()

        # ---- paused, it waits; resumed, it catches up
        cfo.page.locator(".fin-live-head .icon-btn[aria-label='Pause the updates']").click()
        held = raise_and_submit("Racking inspection", 650)
        cfo.page.wait_for_timeout(5000)
        still = board(cfo)
        expect("paused, it says so and stays as it was", still["state"] == "paused" and not any(held["reference"] in l for l in still["feed"]), still["word"])
        cfo.page.locator(".fin-live-head .icon-btn[aria-label='Resume the updates']").click()
        cfo.page.wait_for_function("(ref) => [...document.querySelectorAll('.fin-feed-line')].some((l) => l.innerText.includes(ref))",
                                   arg=held["reference"], timeout=WITHIN)
        expect("resumed, it catches up", board(cfo)["state"] == "live")

        # ---- where a connection cannot be kept, it asks instead
        patient = Session(browser, "rachel")
        patient.allowed = {"/platform/stream"}
        patient.page.route("**/api/platform/stream**", lambda route: route.abort())
        open_board(patient, "polling")
        asked = raise_and_submit("Forklift battery", 4100)
        patient.page.wait_for_function("(ref) => [...document.querySelectorAll('.fin-feed-line')].some((l) => l.innerText.includes(ref))",
                                       arg=asked["reference"], timeout=12000)
        expect("without a connection that stays open it asks every few seconds, and says so",
               board(patient)["state"] == "polling" and "few seconds" in board(patient)["word"].lower())
        patient.ctx.close()

        # ---- leaving the board ends its connection; nobody without oversight is offered it
        cfo.page.goto(f"{BASE}/#/guide")
        cfo.page.wait_for_selector(".guide-flow .guide-step", timeout=20000)
        cfo.where = "guide, after the live board"
        raise_and_submit("Safety signage", 300)
        cfo.page.wait_for_timeout(4000)
        expect("leaving the board leaves nothing behind", cfo.page.locator(".fin-live-board").count() == 0)
        nadia = Session(browser, "nadia")
        nadia.open("work_requisitions")
        offered = nadia.page.evaluate("() => [...document.querySelectorAll('.sidebar a')].map((a) => a.getAttribute('href'))")
        expect("someone who does not oversee the function is not offered the board", f"#/{SCREEN}" not in offered and "#/guide" in offered, str(offered))

        for width, name in ((430, "narrow"), (1024, "medium")):
            small = Session(browser, "sofia", width, 900)
            open_board(small)
            small.where = f"{SCREEN} at {width}px"
            seen = board(small)
            expect(f"{small.where}: everything is there and the page does not scroll sideways",
                   seen["state"] == "live" and len(seen["tiles"]) == 7 and len(seen["stages"]) == 10 and not seen["wide"], json.dumps(seen)[:300])
            small.shot(f"live-{name}")
            small.ctx.close()
        browser.close()

    print(f"\n{len(passed)} passed, {len(problems)} problems")
    for line in problems:
        print("  PROBLEM:", line)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
