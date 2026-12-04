"""The project site's screenshots, taken from what is running: the control room, DupeGuard, ProcureDesk.

Runs in the Playwright image the platform's browser check uses (tools/site/README.md):

    python shoot.py /out                      every picture
    python shoot.py /out console              the control room's eight
    python shoot.py /out dupeguard procure    the two applications
    python shoot.py /out procure-live         one of them again (also: portfolio, dupeguard-intake)

One PNG per picture, named as the site names it (site/assets/<name>.webp) and at the size the
site shows it. tools/site/to_webp.py turns them into the files the site serves.

The control room tells the browser to call http://localhost:8080 and the API answers only the
control room's own origin, so this listens on ports 3000 and 8080 inside its container and passes
every connection on to the machine. The applications are opened on the machine's ports directly.
"""
import json
import os
import socket
import sys
import threading
import urllib.request

from playwright.sync_api import sync_playwright

OUT = sys.argv[1] if len(sys.argv) > 1 else "/out"
EVERYTHING = ("console", "dupeguard", "procure", "procure-live")
WHAT = set(sys.argv[2:]) or set(EVERYTHING)
HOST = os.getenv("SHOOT_HOST", "host.docker.internal")
UI = "http://localhost:3000"
# The run whose board and code map are shown, and where the two applications answer.
TRIAGEDESK = os.getenv("SHOOT_TRIAGEDESK", "7fdad83a77e0490b")
DUPEGUARD = os.getenv("SHOOT_DUPEGUARD", f"http://{HOST}:8114")
PROCUREDESK = os.getenv("SHOOT_PROCUREDESK", f"http://{HOST}:8118")
problems: list[str] = []


# ---- reaching the machine ---------------------------------------------------------------------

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
                s.close()
            except OSError:
                pass


_forwarded: set[int] = set()


def forward(port: int) -> None:
    """localhost:<port> in this container is the machine's."""
    if port in _forwarded:
        return
    _forwarded.add(port)
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", port))
    srv.listen(64)

    def loop() -> None:
        while True:
            client, _ = srv.accept()
            try:
                upstream = socket.create_connection((HOST, port), timeout=10)
            except OSError:
                client.close()
                continue
            threading.Thread(target=_pass, args=(client, upstream), daemon=True).start()
            threading.Thread(target=_pass, args=(upstream, client), daemon=True).start()
    threading.Thread(target=loop, daemon=True).start()


def watch(page, name: str) -> None:
    page.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text
            and problems.append(f"{name}: console {m.text[:200]}"))
    page.on("pageerror", lambda e: problems.append(f"{name}: page error {str(e)[:200]}"))


def shot(page, name: str) -> None:
    page.wait_for_timeout(900)
    page.screenshot(path=f"{OUT}/{name}.png")
    print("shot", name, flush=True)


# ---- the control room ------------------------------------------------------------------------

def console_page(b, height: int):
    forward(3000)
    forward(8080)
    page = b.new_context(viewport={"width": 1480, "height": height}).new_page()
    watch(page, "console")
    return page


def console(b) -> None:
    p = console_page(b, 740)
    p.goto(UI + "/", wait_until="networkidle")
    p.wait_for_timeout(2500)
    shot(p, "console-home")

    p = console_page(b, 980)
    p.goto(f"{UI}/runs/{TRIAGEDESK}/board", wait_until="networkidle")
    p.wait_for_timeout(2000)
    shot(p, "board")

    p = console_page(b, 980)
    p.goto(UI + "/codebases", wait_until="networkidle")
    p.wait_for_timeout(5000)
    shot(p, "codebases")

    p = console_page(b, 980)
    p.goto(f"{UI}/runs/{TRIAGEDESK}/codebase", wait_until="networkidle")
    p.wait_for_timeout(3500)
    p.get_by_role("button", name="Modules & stories").first.click()
    p.wait_for_timeout(4500)
    box = p.locator("g.node.mmd-clickable", has_text="Triage Queue").first
    if box.count():
        box.click()
        p.wait_for_timeout(1500)
    else:
        problems.append("codemap-modules: no Triage Queue box to open")
    shot(p, "codemap-modules")
    p.get_by_role("button", name="Request flows").first.click()
    p.wait_for_timeout(2500)
    flow = p.get_by_role("button").filter(has_text="Triage Queue and Duplicate Detection").first
    if flow.count():
        flow.click()
        p.wait_for_timeout(4500)
    else:
        problems.append("codemap-flow: the flow is not listed")
    shot(p, "codemap-flow")

    # The widest window: a platform that has not built for a week still has something to show.
    p = console_page(b, 1000)
    p.goto(UI + "/observability", wait_until="networkidle")
    p.wait_for_timeout(1500)
    p.get_by_role("button", name="90d", exact=True).click()
    p.wait_for_timeout(5000)
    shot(p, "observability")

    p = console_page(b, 960)
    p.goto(UI + "/executive?department=finance&days=90", wait_until="networkidle")
    p.wait_for_timeout(4000)
    shot(p, "executive")

    portfolio(b)


def portfolio(b) -> None:
    """Recall by word and by meaning: the first call loads the embedding model, which takes a while."""
    p = console_page(b, 1000)
    p.goto(UI + "/knowledge", wait_until="networkidle")
    p.wait_for_timeout(2500)
    ask = p.locator("input[type=text]").first
    ask.click()
    ask.type("duplicate detection", delay=30)
    p.wait_for_timeout(300)
    p.get_by_role("button", name="Recall").first.click()
    try:
        p.wait_for_selector("text=/recalls for/", timeout=120000)
    except Exception as exc:  # noqa: BLE001
        problems.append(f"portfolio: recall did not answer (is Ollama running?): {str(exc)[:100]}")
    p.wait_for_timeout(2000)
    shot(p, "portfolio")


# ---- an application ---------------------------------------------------------------------------

def app_page(b, width: int, height: int, token: str | None = None):
    ctx = b.new_context(viewport={"width": width, "height": height})
    init = "try { localStorage.setItem('theme', 'light');"
    if token:
        init += f" localStorage.setItem('poiesis-token', {json.dumps(token)});"
    ctx.add_init_script(init + " } catch (e) {}")
    page = ctx.new_page()
    watch(page, "app")
    return page


def open_screen(p, base: str, screen: str, wait: int = 2600) -> None:
    p.goto("about:blank")              # one whole load of the screen: a hash change alone does not reload
    p.goto(f"{base}/#/{screen}")
    p.wait_for_selector(".sidebar", timeout=30000)
    try:
        p.wait_for_function("() => !document.querySelector('#app .skeleton, .fin-widget .skeleton')", timeout=30000)
    except Exception:  # noqa: BLE001
        problems.append(f"{screen}: still loading")
    p.wait_for_timeout(wait)


def dupeguard(b) -> None:
    """Needs a fresh database: "Scan now" has its 22 tickets to scan only once."""
    p = app_page(b, 1440, 950)
    open_screen(p, DUPEGUARD, "duplicate_scan")
    p.get_by_role("button", name="Scan now").first.click()
    try:
        p.wait_for_selector("text=This scan", timeout=60000)
    except Exception:  # noqa: BLE001
        problems.append("dupeguard-scan: no scan result (was the application deployed fresh?)")
    p.wait_for_timeout(2500)
    p.evaluate("window.scrollTo(0, 0)")
    shot(p, "dupeguard-scan")
    dupeguard_intake(b, p)
    open_screen(p, DUPEGUARD, "duplicate_command")
    shot(p, "dupeguard-dashboard")
    open_screen(p, DUPEGUARD, "audit_log")
    shot(p, "dupeguard-audit")


def dupeguard_intake(b, p=None) -> None:
    """The known issue is looked for once there is a subject and a product area."""
    p = p or app_page(b, 1440, 950)
    open_screen(p, DUPEGUARD, "ticket_intake")
    area = p.locator("#app select").first
    options = area.locator("option").evaluate_all("os => os.map(o => [o.value, o.textContent])")
    tv = next((value for value, label in options if label.strip() == "TV"), None)
    if tv:
        area.select_option(tv)
    p.wait_for_timeout(600)
    p.locator("#app input[type=text], #app input:not([type])").first.fill("TV app keeps spinning on my Android phone")
    try:
        p.wait_for_selector("text=/Known Issue Detected/i", timeout=20000)
    except Exception:  # noqa: BLE001
        problems.append("dupeguard-intake: no known issue shown")
    p.wait_for_timeout(1500)
    shot(p, "dupeguard-intake")


def token_for(user: str) -> str:
    req = urllib.request.Request(PROCUREDESK + "/api/auth/sign-in", method="POST",
                                 data=json.dumps({"username": user}).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())["token"]


def procure(b) -> None:
    """Each screen as the person whose screen it is. Best on a fresh database, where every queue is full."""
    p = app_page(b, 1480, 960, token_for("sofia"))
    open_screen(p, PROCUREDESK, "executive_summary", 3500)
    shot(p, "procure-executive")

    p = app_page(b, 1480, 960, token_for("nadia"))
    open_screen(p, PROCUREDESK, "guide", 3500)
    shot(p, "procure-guide")
    open_screen(p, PROCUREDESK, "goods_receipts")
    shot(p, "procure-goods")
    # A requisition being written, and what the rules already say of it. It is not saved.
    open_screen(p, PROCUREDESK, "requisition_validation")
    p.get_by_role("button").filter(has_text="requisition").first.click()
    p.wait_for_timeout(1200)
    form = p.locator(".modal, dialog, [role=dialog]").first
    form.locator("input[type=text], input:not([type])").first.fill("Barcode scanners for goods in")
    form.locator("input[type=number]").first.fill("6200")
    centre = form.locator("select").first
    options = centre.locator("option").evaluate_all("os => os.map(o => [o.value, o.textContent])")
    people = next((value for value, label in options if "People" in label), None)
    if people:
        centre.select_option(people)
    form.locator("textarea").first.fill("The hand scanners at the loading bay fail at peak.")
    p.wait_for_timeout(2500)
    shot(p, "procure-requisition")

    p = app_page(b, 1480, 960, token_for("daniel"))
    open_screen(p, PROCUREDESK, "purchase_orders")
    shot(p, "procure-ordering")

    p = app_page(b, 1480, 960, token_for("tom"))
    open_screen(p, PROCUREDESK, "budget_dashboard", 3500)
    shot(p, "procure-budget")
    # A request waiting for a decision, opened by whoever it waits for.
    for who in ("tom", "helen", "arjun", "sofia"):
        p = app_page(b, 1480, 960, token_for(who))
        open_screen(p, PROCUREDESK, "approval_queue")
        row = p.locator("tbody tr").first
        if row.count():
            row.click()
            p.wait_for_timeout(2500)
            print("approval, as", who, flush=True)
            break
    else:
        problems.append("procure-approval: nothing waits for anyone")
    shot(p, "procure-approval")


def procure_live(b) -> None:
    """The live board, as the CFO. Run tools/finance/activity.py for a minute first, so that
    "Happening now" has people at work in it."""
    p = app_page(b, 1480, 960, token_for("sofia"))
    open_screen(p, PROCUREDESK, "finance_live", 4000)
    shot(p, "procure-live")


TARGETS = {"console": console, "portfolio": portfolio, "dupeguard": dupeguard, "dupeguard-intake": dupeguard_intake,
           "procure": procure, "procure-live": procure_live}

if __name__ == "__main__":
    unknown = WHAT - set(TARGETS)
    if unknown:
        sys.exit(f"unknown: {', '.join(sorted(unknown))}. One or more of: {', '.join(TARGETS)}")
    os.makedirs(OUT, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for name, take in TARGETS.items():
            if name in WHAT:
                try:
                    take(browser)
                except Exception as exc:  # noqa: BLE001 — one picture that fails must not lose the rest
                    problems.append(f"{name}: stopped: {str(exc)[:300]}")
        browser.close()
    print("PROBLEMS" if problems else "ALL OK")
    for problem in problems:
        print("  ", problem)
    sys.exit(1 if problems else 0)
