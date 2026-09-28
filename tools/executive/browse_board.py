"""The executive board in a real browser: it stays open while an idea moves down the value stream,
and is never reloaded.

    python browse_board.py /out [host]

Runs in the Playwright image the platform's browser check uses. The control room and the
orchestrator answer on the machine's own ports (3000 and 8080), and the control room tells the
browser to call http://localhost:8080; so this listens on both ports inside its container and
passes every connection on to the machine (`host`, host.docker.internal by default).

It expects a rehearsal to begin a little after it starts (tools/executive/README.md):

    docker compose exec -T orchestrator python - --wait 45 --pace 3 --decide 30 --linger 40 < tools/executive/rehearse.py
"""
import json
import socket
import sys
import threading
import time

from playwright.sync_api import sync_playwright

OUT = sys.argv[1] if len(sys.argv) > 1 else "/out"
HOST = sys.argv[2] if len(sys.argv) > 2 else "host.docker.internal"
UI = "http://localhost:3000"
REHEARSAL = "Rehearsal · Supplier onboarding"
WITHIN = 8000            # what happened is on the board within this many milliseconds
PATIENCE = 240000        # how long the whole rehearsal may take to get somewhere

passed, problems = [], []


def expect(what: str, ok: bool, detail: str = "") -> None:
    (passed if ok else problems).append(what)
    print(("  ok   " if ok else "  PROBLEM  ") + what + ("" if ok else f": {detail[:700]}"), flush=True)


def _pass(a: socket.socket, b: socket.socket) -> None:
    try:
        while True:
            data = a.recv(65536)
            if not data:
                break
            b.sendall(data)
    except OSError:
        pass
    finally:
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            s.close()


def forward(port: int) -> None:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", port))
    server.listen(64)

    def serve() -> None:
        while True:
            client, _ = server.accept()
            try:
                there = socket.create_connection((HOST, port), timeout=10)
                there.settimeout(None)
            except OSError:
                client.close()
                continue
            threading.Thread(target=_pass, args=(client, there), daemon=True).start()
            threading.Thread(target=_pass, args=(there, client), daemon=True).start()

    threading.Thread(target=serve, daemon=True).start()


WATCH = """
window.__loaded = Date.now();
window.__seen = {};
new MutationObserver(() => {
  for (const li of document.querySelectorAll('[data-event]')) {
    if (!window.__seen[li.dataset.event]) window.__seen[li.dataset.event] = { at: li.dataset.at, seen: Date.now(), text: li.innerText };
  }
}).observe(document, { childList: true, subtree: true });
"""
DEAF = """
window.WebSocket = class { constructor() { setTimeout(() => this.onclose && this.onclose({}), 50); } send() {} close() {} };
window.WebSocket.OPEN = 1;
"""

READ = """() => {
  const text = (el) => (el ? el.innerText.split(String.fromCharCode(10)).join(' ').trim() : '');
  const b = document.querySelector('.exec-board');
  return {
    state: b ? b.dataset.state : null, department: b ? b.dataset.department : null, title: text(document.querySelector('h1')),
    word: text(document.querySelector('.exec-state')),
    tiles: Object.fromEntries([...document.querySelectorAll('[data-tile]')].map((t) => [t.dataset.tile,
      { value: t.dataset.value === '' ? null : Number(t.dataset.value), shown: text(t.querySelector('.exec-figure')),
        moved: text(t.querySelector('.exec-moved-note')), hint: text(t.querySelector('p:nth-of-type(2)')) }])),
    stages: Object.fromEntries([...document.querySelectorAll('[data-stage]')].map((s) => [s.dataset.stage, Number(s.dataset.count)])),
    flying: [...document.querySelectorAll('[data-run]')].map((r) => ({ id: r.dataset.run, status: r.dataset.status, text: text(r), line: text(r.querySelector('.exec-line')) })),
    decisions: [...document.querySelectorAll('[data-decision]')].map((d) => text(d)),
    attention: document.querySelectorAll('[data-attention]').length,
    apps: document.querySelectorAll('[data-app]').length,
    feed: [...document.querySelectorAll('[data-event]')].map((l) => ({ id: l.dataset.event, kind: l.dataset.kind, text: text(l), fresh: l.classList.contains('exec-new') })),
    departments: [...document.querySelectorAll('nav [data-department]')].map((d) => ({ key: d.dataset.department, text: text(d), on: d.getAttribute('aria-pressed') === 'true' })),
    cards: [...document.querySelectorAll('.exec-board section[id]')].map((c) => c.id),
    loaded: window.__loaded, all: document.body.innerText,
    wide: document.documentElement.scrollWidth > window.innerWidth + 2,
  };
}"""


class Board:
    def __init__(self, browser, width: int = 1480, height: int = 1000, deaf: bool = False, theme: str = "light"):
        self.ctx = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1, color_scheme=theme)
        self.ctx.add_init_script(WATCH + (DEAF if deaf else ""))
        self.page = self.ctx.new_page()
        self.errors: list[str] = []
        self.page.on("console", lambda m: m.type == "error" and self.errors.append(m.text[:300]))
        self.page.on("pageerror", lambda e: self.errors.append(str(e)[:300]))

    def open(self, query: str = "?department=finance", state: str = "live") -> dict:
        self.page.goto(f"{UI}/executive{query}")
        self.page.wait_for_selector("[data-tile]", timeout=40000)
        self.page.wait_for_function(f"() => document.querySelector('.exec-board').dataset.state === '{state}'", timeout=30000)
        self.page.wait_for_timeout(1500)
        return self.read()

    def read(self) -> dict:
        return self.page.evaluate(READ)

    def until(self, js: str, arg=None, timeout: int = PATIENCE) -> float:
        t0 = time.monotonic()
        self.page.wait_for_function(js, arg=arg, timeout=timeout, polling=200)
        return time.monotonic() - t0

    def shot(self, name: str, full: bool = False) -> None:
        self.page.screenshot(path=f"{OUT}/executive-{name}.png", full_page=full)


HAS_RUN = "(t) => [...document.querySelectorAll('[data-run]')].some((r) => r.innerText.includes(t))"
RUN_SAYS = "([t, said]) => [...document.querySelectorAll('[data-run]')].some((r) => r.innerText.includes(t) && r.innerText.includes(said))"
FEED_SAYS = "([t, said]) => [...document.querySelectorAll('[data-event]')].some((r) => r.innerText.includes(t) && r.innerText.includes(said))"
DECISION = "(t) => [...document.querySelectorAll('[data-decision]')].some((r) => r.innerText.includes(t))"
NO_DECISION = "(t) => ![...document.querySelectorAll('[data-decision]')].some((r) => r.innerText.includes(t))"
NO_RUN = "(t) => ![...document.querySelectorAll('[data-run]')].some((r) => r.innerText.includes(t))"


def main() -> int:
    forward(3000)
    forward(8080)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        cfo = Board(browser)
        first = cfo.open()
        expect("the board opens on the department the address names, and says it is live",
               first["state"] == "live" and first["title"] == "Finance, right now" and first["word"].startswith("Live")
               and first["department"] == "finance", json.dumps({k: first[k] for k in ("state", "title", "word", "department")}))
        expect("it has the figures, the value stream, what waits for a decision, what is in flight, what is happening, delivery, what needs attention and the applications",
               list(first["tiles"]) == ["in_flight", "decisions", "released", "live", "quality", "lead_time", "effort"]
               and len(first["stages"]) == 13
               and first["cards"] == ["stream", "decisions", "flight", "feed", "attention", "delivery", "effort", "applications"],
               json.dumps({"tiles": list(first["tiles"]), "stages": len(first["stages"]), "cards": first["cards"]}))
        expect("every figure is a figure", all(t["shown"] and "NaN" not in t["shown"] and "undefined" not in t["shown"] for t in first["tiles"].values())
               and not any(w in first["all"] for w in ("undefined", "NaN", "[object", "Invalid Date")), json.dumps(first["tiles"])[:600])
        expect("the departments are there to choose from, each with how many ideas it has, Finance chosen",
               [d["key"] for d in first["departments"]][0] == "all" and any(d["key"] == "finance" and d["on"] for d in first["departments"])
               and len(first["departments"]) >= 3, json.dumps(first["departments"]))
        expect("the rehearsal has not begun", not any(REHEARSAL in r["text"] for r in first["flying"]), json.dumps(first["flying"])[:300])
        cfo.shot("finance")
        loaded = first["loaded"]

        # ---- an idea arrives and moves down the stream; the board is never reloaded
        print("       waiting for the rehearsal to begin", flush=True)
        cfo.until(HAS_RUN, REHEARSAL)
        cfo.page.wait_for_timeout(1500)
        began = cfo.read()
        mine = next(r for r in began["flying"] if REHEARSAL in r["text"])
        expect("an idea somebody gave Poiesis is on the board without the board being reloaded",
               began["loaded"] == loaded and mine["status"] == "running" and "building" in mine["text"], json.dumps(mine))
        expect("the figure moved with it, and says by how much and when",
               began["tiles"]["in_flight"]["value"] == first["tiles"]["in_flight"]["value"] + 1
               and began["tiles"]["in_flight"]["moved"].startswith("+1 at "), json.dumps(began["tiles"]["in_flight"]))

        cfo.until(RUN_SAYS, [REHEARSAL, "Build"])
        cfo.until(FEED_SAYS, [REHEARSAL, "S1 implemented"])
        cfo.page.wait_for_timeout(800)
        building = cfo.read()
        mine = next(r for r in building["flying"] if REHEARSAL in r["text"])
        said = [f for f in building["feed"] if REHEARSAL in f["text"]]
        expect("it is where it is on the value stream, with what it is doing in its own words",
               building["stages"]["build"] == first["stages"]["build"] + 1 and "Build" in mine["text"] and ("S1" in mine["line"] or "S2" in mine["line"]),
               json.dumps({"stages": building["stages"], "mine": mine}))
        expect("what happens is told as it happens, the newest first, marked as new",
               len(said) >= 5 and said[0]["fresh"] and any("Vision drafted" in f["text"] for f in said)
               and building["loaded"] == loaded, json.dumps(said[:6])[:700])
        seen = cfo.page.evaluate("() => Object.values(window.__seen)")
        late = sorted(s["seen"] - time_of(s["at"]) for s in seen if REHEARSAL in s["text"] and "implemented" in s["text"])
        print(f"       on the board {late[0]:.0f} ms after it was said" if late else "       no line was timed", flush=True)
        expect("a line is on the board within seconds of being said", bool(late) and late[0] < WITHIN, json.dumps(late))
        cfo.until(RUN_SAYS, [REHEARSAL, "of 4 built"])
        expect("it says how many of its stories are built and passing", True)
        cfo.shot("building")

        # ---- it stops for a decision
        cfo.until(DECISION, REHEARSAL)
        cfo.page.wait_for_timeout(1200)
        asked = cfo.read()
        mine = next(r for r in asked["flying"] if REHEARSAL in r["text"])
        ask = next(d for d in asked["decisions"] if REHEARSAL in d)
        expect("when it needs a person it says so: whose decision, about what, the question, and how long it has waited",
               mine["status"] == "waiting" and "needs a decision" in mine["text"] and "the release" in ask and "91.5" in ask
               and "Decide" in ask and asked["tiles"]["decisions"]["value"] == first["tiles"]["decisions"]["value"] + 1
               and asked["stages"]["release"] == first["stages"]["release"] + 1, json.dumps({"mine": mine, "ask": ask, "tile": asked["tiles"]["decisions"]}))
        href = cfo.page.locator("[data-decision]", has_text=REHEARSAL).locator("a", has_text="Decide").get_attribute("href")
        expect("and the way to decide leads to the run", bool(href) and href.startswith("/runs/"), str(href))
        cfo.shot("decision")

        # ---- paused, it waits; resumed, it catches up
        cfo.page.get_by_role("button", name="Pause the updates").click()
        cfo.until("() => /since/.test(document.querySelector('.exec-state').innerText)", timeout=120000)
        held = cfo.read()
        expect("paused, it keeps what it showed and counts what it has not shown",
               held["state"] == "paused" and any(REHEARSAL in d for d in held["decisions"]) and "since" in held["word"], held["word"])
        cfo.page.wait_for_timeout(4000)
        cfo.page.get_by_role("button", name="Resume the updates").click()
        cfo.until(NO_DECISION, REHEARSAL, timeout=30000)
        cfo.until(FEED_SAYS, [REHEARSAL, "Released 0.1.0"])
        cfo.page.wait_for_timeout(1500)
        done = cfo.read()
        told = [f for f in done["feed"] if REHEARSAL in f["text"]]
        expect("resumed, it catches up: the decision is made and the release is told",
               done["state"] == "live" and any(f["kind"] == "decided" and "The release: approved" in f["text"] for f in told)
               and any(f["kind"] == "released" for f in told), json.dumps(told[:5])[:600])
        expect("what was released is counted", done["tiles"]["released"]["value"] == first["tiles"]["released"]["value"] + 1
               and done["tiles"]["decisions"]["value"] == first["tiles"]["decisions"]["value"], json.dumps(done["tiles"]["released"]))
        cfo.shot("released")

        # ---- the rehearsal is taken away: the board is as it was
        cfo.until(NO_RUN, REHEARSAL)
        cfo.until("(n) => Number(document.querySelector('[data-tile=released]')?.dataset.value) === n", first["tiles"]["released"]["value"], timeout=60000)
        after = cfo.read()
        expect("and when the idea is gone the figures are what they were", after["tiles"]["in_flight"]["value"] == first["tiles"]["in_flight"]["value"]
               and after["stages"] == first["stages"] and after["loaded"] == loaded, json.dumps(after["tiles"])[:400])
        expect("nothing went wrong in the browser's console", not cfo.errors, json.dumps(cfo.errors)[:600])

        # ---- every department, another period, and the address that says so
        cfo.page.locator("nav [data-department=all]").click()
        cfo.until("() => document.querySelector('h1').innerText.startsWith('Every department') && document.querySelector('#departments')", timeout=30000)
        cfo.page.wait_for_timeout(1200)
        everyone = cfo.read()
        expect("every department at once: more ideas than one department has, and a line for each department",
               everyone["tiles"]["released"]["value"] >= first["tiles"]["released"]["value"] and "departments" in everyone["cards"]
               and "department=" not in cfo.page.url, cfo.page.url)
        cfo.shot("everyone", full=True)
        cfo.page.get_by_role("button", name="7 days").click()
        cfo.until("() => /Released in 7 days/.test(document.querySelector('[data-tile=released]')?.innerText || '')", timeout=30000)
        expect("another period is another question, and the address says which", "days=7" in cfo.page.url, cfo.page.url)
        cfo.page.locator("#departments button", has_text="Finance").click()
        cfo.until("() => document.querySelector('h1').innerText.startsWith('Finance') && document.querySelector('[data-tile]')", timeout=30000)
        expect("a department is chosen from its line", "department=finance" in cfo.page.url and "days=7" in cfo.page.url, cfo.page.url)
        cfo.page.get_by_role("button", name="Show on a wall screen").click()
        cfo.page.wait_for_timeout(800)
        on_wall = cfo.page.evaluate("() => document.fullscreenElement !== null || document.querySelector('.exec-board').classList.contains('exec-wall')")
        expect("it can be put on a wall", on_wall)
        cfo.ctx.close()

        # ---- a browser that cannot keep a connection open asks instead
        deaf = Board(browser, deaf=True)
        asking = deaf.open(state="reconnecting")
        expect("without a connection it says so, and still has the board",
               asking["word"].startswith("Reconnecting") and len(asking["tiles"]) == 7, asking["word"])
        deaf.ctx.close()

        # ---- on a telephone, and in the dark
        small = Board(browser, width=430, height=900)
        narrow = small.open()
        expect("at 430px nothing runs off the side", not narrow["wide"] and len(narrow["tiles"]) == 7)
        small.shot("narrow", full=True)
        small.ctx.close()
        middle = Board(browser, width=1024, height=900)
        expect("nor at 1024px", not middle.open("")["wide"])
        middle.ctx.close()
        browser.close()

    print(f"\n{len(passed)} passed, {len(problems)} problems")
    for line in problems:
        print("  PROBLEM:", line)
    return 1 if problems else 0


def time_of(iso: str) -> float:
    import datetime as dt
    return dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000


if __name__ == "__main__":
    raise SystemExit(main())
