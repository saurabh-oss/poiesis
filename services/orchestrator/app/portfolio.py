"""The portfolio, for the people who answer for a department.

What was asked for, where each idea is on the value stream, what waits for a decision, what is
running, and how delivery is going: read from what the platform already records (runs, gates,
events, artifacts, deployments, model calls). Nothing is counted apart, so this cannot disagree
with a run's own page.

A run belongs to a department because someone said so, because it was built with that
department's library, or because its brief reads like that department's work; in that order.

    view(department, days)      the whole board, read from the database
    compose(data, ...)          the same from plain rows, which is what the self-test calls
    milestone(level, agent, message)   what a line of a run's narration means to someone who
                                       does not follow the build, or None when it means nothing
"""
from __future__ import annotations

import datetime as dt
import math
import re
import statistics
import threading
from typing import Any

from .config import pack, scaffold_root, settings

# ---- departments -------------------------------------------------------------------------------

# Departments nobody has written a library for yet. A library names its own department in its
# manifest (overlay.yaml, `department:`), and a pack can add or reword any (`departments:`).
GENERAL: list[dict[str, Any]] = [
    {"key": "service", "title": "Customer service",
     "keywords": {"ticket": 3, "triage": 3, "helpdesk": 3, "help desk": 3, "service desk": 3, "support agent": 3,
                  "customer service": 3, "complaint": 2, "known issue": 2, "deflection": 2, "support": 1, "sla": 1}},
    {"key": "people", "title": "People",
     "keywords": {"leave": 3, "resume": 2, "candidate": 3, "recruit": 3, "hiring": 3, "applicant": 3, "employee": 2,
                  "onboarding": 2, "payroll": 3, "timesheet": 2, "team directory": 3, "human resources": 3, "hr": 3,
                  "absence": 2, "holiday": 1}},
    {"key": "it", "title": "IT and operations",
     "keywords": {"asset": 3, "device": 2, "laptop": 2, "licence": 2, "license": 2, "incident": 2, "outage": 2,
                  "infrastructure": 2, "inventory": 2, "warehouse": 2, "fleet": 2, "maintenance": 2, "it team": 3}},
    {"key": "sales", "title": "Sales and marketing",
     "keywords": {"campaign": 3, "crm": 3, "lead": 2, "prospect": 3, "marketing": 3, "sales": 3, "quote": 1,
                  "opportunity": 2, "conversion": 2, "drop-off": 2}},
    {"key": "engineering", "title": "Product and engineering",
     "keywords": {"llm": 3, "developer": 2, "engineer": 2, "codebase": 3, "repository": 2, "pull request": 3,
                  "model": 1, "explain": 1, "api": 1}},
]
OTHER = {"key": "other", "title": "Not assigned", "keywords": {}}
ALL = {"key": "all", "title": "All departments"}
ENOUGH = 3                       # a brief has to say this much before it is taken for a department's

IN_FLIGHT = ("running", "scheduled", "waiting", "held")
DONE = ("complete", "released")
ABANDONED_AFTER = dt.timedelta(hours=24)      # a brief written down and never started
QUIET_AFTER = dt.timedelta(minutes=45)        # a run that says it is working and says nothing
LATE_AFTER = dt.timedelta(hours=24)           # a decision somebody has not made
VERY_LATE_AFTER = dt.timedelta(hours=72)
NOT_UP_AFTER = dt.timedelta(minutes=20)       # an application still "starting"
IGNORED = ("Poiesis self-test", "selftest ")  # the platform's own checks make runs, and leave some behind


def _library_departments() -> list[dict[str, Any]]:
    from .workspace import overlays
    out = []
    root = scaffold_root() / overlays.ROOT
    for folder in sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []:
        said = overlays.manifest(folder.name).get("department")
        if isinstance(said, dict) and said.get("key"):
            out.append({"key": str(said["key"]), "title": str(said.get("title") or said["key"]).strip(),
                        "keywords": dict(said.get("keywords") or {}), "library": folder.name})
    return out


def departments() -> list[dict[str, Any]]:
    """Every department known here, the ones with a library first, "not assigned" last."""
    found: dict[str, dict[str, Any]] = {}
    try:
        named = pack().get("departments") or []
    except Exception:  # noqa: BLE001 — a pack that cannot be read names no department
        named = []
    for d in [*_library_departments(), *GENERAL, *[d for d in named if isinstance(d, dict) and d.get("key")]]:
        key = str(d["key"])
        before = found.get(key, {})
        found[key] = {"key": key, "title": str(d.get("title") or before.get("title") or key),
                      "keywords": {**(before.get("keywords") or {}), **{str(k).lower(): int(v) for k, v in (d.get("keywords") or {}).items()}},
                      "library": d.get("library") or before.get("library")}
    found.pop("all", None)
    found.pop("other", None)
    return [*found.values(), {**OTHER, "library": None}]


def _count(word: str, text: str, whole: bool = True) -> int:
    """How often a word is said. In a product's name it may begin a longer word: AssetHub, ProcureDesk."""
    return len(re.findall(r"(?<![a-z0-9])" + re.escape(word) + (r"(?:s|es)?(?![a-z0-9])" if whole else ""), text))


def classify(title: str, text: str = "", libraries: list[str] | tuple[str, ...] = (),
             known: list[dict[str, Any]] | None = None) -> tuple[str, str]:
    """(department, how it is known): "library" when the application was built with that
    department's library, "brief" when the brief reads like its work, "" when nothing says."""
    known = known if known is not None else departments()
    for d in known:
        if d.get("library") and d["library"] in libraries:
            return d["key"], "library"
    title, text = (title or "").lower(), (text or "").lower()
    best, score = OTHER["key"], 0
    for d in known:
        s = sum(w * (3 * min(_count(k, title, whole=len(k) < 4), 1) + min(_count(k, text), 3))
                for k, w in (d.get("keywords") or {}).items())
        if s > score:
            best, score = d["key"], s
    return (best, "brief") if score >= ENOUGH else (OTHER["key"], "")


# ---- what a line of narration means ------------------------------------------------------------

GATE_WORDS = {"clarify": "the open questions", "approve_vision": "the vision", "approve_backlog": "the backlog",
              "approve_architecture": "the design", "approve_sprint": "the sprint", "failed_story": "a story that fails",
              "approve_release": "the release"}
DECISION_WORDS = {"approve": "approved", "approved": "approved", "reject": "sent back", "rework": "sent back",
                  "rebuild": "sent back for another round", "hold": "held", "continue": "carried on", "drop": "dropped",
                  "stop": "stopped", "accept": "accepted"}

# (kind, tone, agent or None, what the message starts with)
MILESTONES: list[tuple[str, str, str | None, re.Pattern[str]]] = [
    ("brief", "info", "intake", re.compile(r"^Captured \d+ evidence")),
    ("vision", "info", "product_owner", re.compile(r"^Vision drafted")),
    ("backlog", "info", "product_owner", re.compile(r"^\d+ epics?, \d+ stor")),
    ("design", "info", "architect", re.compile(r"^Reuse plan")),
    ("built", "info", "developer", re.compile(r"^S\d+ implemented")),
    ("passed", "good", "tester", re.compile(r"^S\d+ is green")),
    ("live", "info", "release", re.compile(r"^Running at ")),
    ("checked", "good", "release", re.compile(r"^Checked in a browser")),
    ("accepted", "info", "tester", re.compile(r"^Acceptance checks: ")),
    ("reviewed", "info", "reviewer", re.compile(r"^Release verdict: ")),
    ("released", "good", "release", re.compile(r"^Released ")),
    ("stopped", "notice", "release", re.compile(r"^Application stopped")),
    ("retry", "info", None, re.compile(r"^Retrying from the last checkpoint")),
]
_RESOLVED = re.compile(r"^Gate '(\w+)' resolved: (\w+)")
_SILENT = re.compile(r"^(Gate '\w+' auto-approved|Waiting on a human decision)")


def _first_line(message: str, limit: int = 200) -> str:
    line = (message or "").strip().split("\n", 1)[0].strip()
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"


def milestone(level: str, agent: str, message: str) -> dict[str, str] | None:
    message = message or ""
    if level == "gate":
        if _SILENT.match(message):
            return None
        hit = _RESOLVED.match(message)
        if hit:
            said = hit.group(2).lower()
            return {"kind": "decided", "tone": "good" if said.startswith(("approv", "accept", "continue")) else "notice",
                    "headline": f"{GATE_WORDS.get(hit.group(1), hit.group(1)).capitalize()}: {DECISION_WORDS.get(said, said)}"}
        return {"kind": "decision", "tone": "notice", "headline": _first_line(message)}
    for kind, tone, who, pattern in MILESTONES:
        if (who is None or who == agent) and pattern.match(message):
            if level == "error":
                tone = "bad"
            elif kind == "reviewed" and "verdict: ship" not in message:
                tone = "notice"
            return {"kind": kind, "tone": tone, "headline": _first_line(message)}
    if level == "error":
        failed = message.startswith("Run failed")
        return {"kind": "failed" if failed else "problem", "tone": "bad",
                "headline": "The run stopped on an error" if failed else _first_line(message)}
    return None


# ---- the board, from plain rows ----------------------------------------------------------------

def _hours(delta: dt.timedelta) -> float:
    return round(delta.total_seconds() / 3600, 1)


def _waited(delta: dt.timedelta) -> str:
    minutes = int(delta.total_seconds() // 60)
    if minutes < 60:
        return f"{max(minutes, 1)} min"
    if minutes < 48 * 60:
        return f"{minutes // 60} h"
    return f"{minutes // 1440} days"


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 1) if values else None


def _change(now_: float | None, before: float | None) -> float | None:
    return None if now_ is None or before is None else round(now_ - before, 1)


def compose(data: dict[str, Any], department: str = "all", days: int = 30, now: dt.datetime | None = None,
            stages: list[tuple[str, str]] | None = None, known: list[dict[str, Any]] | None = None,
            profile: str = "local", threshold: float | None = None) -> dict[str, Any]:
    """The board for one department (or all of them) over the last `days`.

    `data` holds plain rows: runs (each with its `department`), gates (the open ones), deployments,
    releases, reviews, stories, lines (a run's last line), events (newest first) and usage."""
    now = now or dt.datetime.now(dt.timezone.utc)
    stages = stages or []
    known = known if known is not None else departments()
    titles = {d["key"]: d["title"] for d in known}
    since, before = now - dt.timedelta(days=days), now - dt.timedelta(days=2 * days)
    stage_label = dict(stages)
    stage_index = {k: i for i, (k, _) in enumerate(stages)}

    everything = [r for r in data.get("runs") or [] if not str(r.get("title") or "").startswith(IGNORED)
                  and not (r["status"] == "queued" and now - r["created_at"] > ABANDONED_AFTER)]
    chosen = department if department in titles else "all"
    runs = [r for r in everything if chosen == "all" or r.get("department") == chosen]
    by_id = {r["id"]: r for r in runs}
    deployments = {d["run_id"]: d for d in data.get("deployments") or []}
    released_at: dict[str, dt.datetime] = {}
    for rel in data.get("releases") or []:
        if rel["run_id"] not in released_at or rel["at"] > released_at[rel["run_id"]]:
            released_at[rel["run_id"]] = rel["at"]
    reviewed = {v["run_id"]: v for v in sorted(data.get("reviews") or [], key=lambda v: v["at"])}
    stories = data.get("stories") or {}
    lines = data.get("lines") or {}

    def score_of(r: dict[str, Any]) -> float | None:
        s = (r.get("summary") or {}).get("score")
        if s is None and r["id"] in reviewed:
            s = reviewed[r["id"]].get("score")
        try:
            return None if s is None else round(float(s), 1)
        except (TypeError, ValueError):
            return None

    # ---- what waits for a decision
    open_gates: dict[str, dict[str, Any]] = {}
    for g in sorted(data.get("gates") or [], key=lambda g: g["opened_at"], reverse=True):
        r = by_id.get(g["run_id"])
        if r is None or r["status"] != "waiting":
            continue
        held = open_gates.get(g["run_id"])
        if held is None or (held["stage"] != r["stage"] and g["stage"] == r["stage"]):
            open_gates[g["run_id"]] = g
    decisions = []
    for rid, g in open_gates.items():
        r, waited = by_id[rid], now - g["opened_at"]
        decisions.append({
            "run_id": rid, "title": r["title"], "department": r.get("department"), "kind": g["kind"], "stage": g["stage"],
            "stage_label": stage_label.get(g["stage"], g["stage"]), "about": GATE_WORDS.get(g["kind"], g["kind"]),
            "question": _first_line(g.get("question") or "", 320), "opened_at": g["opened_at"], "hours": _hours(waited),
            "waited": _waited(waited), "score": score_of(r), "url": (deployments.get(rid) or {}).get("url") or (r.get("summary") or {}).get("url"),
            "tone": "bad" if waited > VERY_LATE_AFTER else "notice" if waited > LATE_AFTER else "info"})
    decisions.sort(key=lambda d: d["opened_at"])

    # ---- what is in flight, and where
    flying = [r for r in runs if r["status"] in IN_FLIGHT or r["status"] == "queued"]
    in_flight = []
    for r in sorted(flying, key=lambda r: (r["status"] != "running", r["status"] == "queued", -r["updated_at"].timestamp())):
        i = stage_index.get(r["stage"], 0)
        line = lines.get(r["id"])
        gate = open_gates.get(r["id"])
        in_flight.append({
            "id": r["id"], "title": r["title"], "department": r.get("department"), "status": r["status"], "stage": r["stage"],
            "stage_label": stage_label.get(r["stage"], r["stage"]), "stage_index": i, "stages": len(stages),
            "percent": round(100 * (i + 0.5) / len(stages)) if stages else 0, "since": r["created_at"], "updated_at": r["updated_at"],
            "waiting_since": gate["opened_at"] if gate else None, "line": line, "stories": stories.get(r["id"]),
            "score": score_of(r), "url": (deployments.get(r["id"]) or {}).get("url")
            if (deployments.get(r["id"]) or {}).get("status") == "running" else None})
    stream = [{"key": k, "label": label, "runs": [{"id": r["id"], "title": r["title"], "status": r["status"]}
                                                  for r in flying if r["stage"] == k]} for k, label in stages]

    # ---- what was delivered
    def released_in(start: dt.datetime, end: dt.datetime) -> list[dict[str, Any]]:
        return [r for r in runs if r["id"] in released_at and start <= released_at[r["id"]] < end]

    done_now, done_before = released_in(since, now + dt.timedelta(seconds=1)), released_in(before, since)
    scores_now = [s for s in (score_of(r) for r in done_now) if s is not None]
    scores_before = [s for s in (score_of(r) for r in done_before) if s is not None]
    leads = [_hours(released_at[r["id"]] - r["created_at"]) for r in done_now]
    width = 1 if days <= 14 else 7
    buckets = max(1, math.ceil(days / width))
    weeks = []
    for b in range(buckets):
        start = now - dt.timedelta(days=width * (buckets - b))
        end = start + dt.timedelta(days=width) + (dt.timedelta(seconds=1) if b == buckets - 1 else dt.timedelta(0))
        out = released_in(start, end)
        weeks.append({"start": start, "label": start.strftime("%d %b") if width > 1 else start.strftime("%a %d"),
                      "started": sum(1 for r in runs if start <= r["created_at"] < end and r["status"] != "queued"),
                      "released": len(out), "score": _mean([s for s in (score_of(r) for r in out) if s is not None])})
    delivery = {"weeks": weeks, "bucket_days": width, "released": len(done_now), "previous_released": len(done_before),
                "score": _mean(scores_now), "previous_score": _mean(scores_before), "threshold": threshold,
                "lead_time_hours": round(statistics.median(leads), 1) if leads else None,
                "started": sum(1 for r in runs if r["created_at"] >= since and r["status"] != "queued"),
                "failed": sum(1 for r in runs if r["status"] == "failed" and r["updated_at"] >= since)}

    # ---- what is running
    applications = []
    for rid, d in deployments.items():
        r = by_id.get(rid)
        if r is None:
            continue
        summary = r.get("summary") or {}
        applications.append({
            "run_id": rid, "title": r["title"], "department": r.get("department"), "url": d.get("url") or "",
            # "starting" is what the table says of one that was coming up when the machine went down
            "status": "down" if d["status"] == "starting" and now - (d.get("updated_at") or now) > NOT_UP_AFTER else d["status"],
            "version": summary.get("version") if isinstance(summary.get("version"), str) and len(summary.get("version")) < 16 else None,
            "score": score_of(r), "partial": bool(summary.get("partial")), "released_at": released_at.get(rid),
            "released": rid in released_at, "run_status": r["status"], "stories": stories.get(rid),
            "started_at": d.get("started_at"), "updated_at": d.get("updated_at")})
    order = {"running": 0, "starting": 1, "failed": 2, "down": 3, "stopped": 4}
    applications.sort(key=lambda a: (order.get(a["status"], 9), not a["released"], -(a["updated_at"] or now).timestamp()))
    live = [a for a in applications if a["status"] == "running"]

    # ---- what the models were asked to do
    usage = [u for u in data.get("usage") or [] if u["run_id"] in by_id]
    effort = {"model_seconds": round(sum(u["seconds"] for u in usage), 1), "calls": sum(u["calls"] for u in usage),
              "tokens": sum(u["tokens"] for u in usage), "profile": profile, "billed": profile != "local",
              "by_run": [{"run_id": u["run_id"], "title": by_id[u["run_id"]]["title"], "seconds": round(u["seconds"], 1), "calls": u["calls"]}
                         for u in sorted(usage, key=lambda u: -u["seconds"])[:6]]}

    # ---- what needs somebody
    # (a decision somebody has not made is said where the decisions are, with how long it has waited)
    attention: list[dict[str, Any]] = []
    for r in runs:
        if r["status"] == "failed" and r["updated_at"] >= since:
            attention.append({"key": f"failed:{r['id']}", "tone": "bad", "run_id": r["id"], "title": r["title"],
                              "what": "Stopped on an error" + (f" in {stage_label[r['stage']].lower()}" if r["stage"] in stage_label else ""),
                              "detail": "It can be continued from where it stopped; everything already built is kept.", "at": r["updated_at"]})
        elif r["status"] == "held":
            attention.append({"key": f"held:{r['id']}", "tone": "notice", "run_id": r["id"], "title": r["title"],
                              "what": "Held at the release decision", "detail": "Somebody chose to hold it; it waits until it is released or sent back.",
                              "at": r["updated_at"]})
        elif r["status"] == "running":
            last = (lines.get(r["id"]) or {}).get("at") or r["updated_at"]
            if now - last > QUIET_AFTER:
                attention.append({"key": f"quiet:{r['id']}", "tone": "notice", "run_id": r["id"], "title": r["title"],
                                  "what": f"Says it is building and has said nothing for {_waited(now - last)}",
                                  "detail": "The model may have stopped answering.", "at": last})
    down = [a for a in applications if a["released"] and a["run_status"] in DONE
            and a["status"] in ("failed", "down")]
    for a in down:
        attention.append({"key": f"down:{a['run_id']}", "tone": "bad" if a["status"] == "failed" else "notice", "run_id": a["run_id"],
                          "title": a["title"], "what": "Released, and not running" if a["status"] == "failed" else "Released, and did not come back up",
                          "detail": "It can be started from Apps.", "at": a["updated_at"] or now})
    for r in done_now:
        s = score_of(r)
        if (r.get("summary") or {}).get("partial") or (threshold is not None and s is not None and s < threshold):
            attention.append({"key": f"weak:{r['id']}", "tone": "notice", "run_id": r["id"], "title": r["title"],
                              "what": f"Released at {s:g} of 100" + (f", under the {threshold:g} the pack asks for" if threshold and s is not None and s < threshold else "")
                              if s is not None else "Released in part",
                              "detail": "Some of what was asked for is not in it." if (r.get("summary") or {}).get("partial") else "",
                              "at": released_at[r["id"]]})
    rank = {"bad": 0, "notice": 1, "info": 2}
    attention.sort(key=lambda a: (rank.get(a["tone"], 3), a["at"]))

    # ---- what happened
    feed, said = [], set()
    for e in data.get("events") or []:
        r = by_id.get(e["run_id"])
        if r is None:
            continue
        m = milestone(e["level"], e["agent"], e["message"])
        if m is None or (e["run_id"], m["headline"]) in said:
            continue
        said.add((e["run_id"], m["headline"]))
        feed.append({"id": e["id"], "at": e["at"], "run_id": e["run_id"], "title": r["title"], "department": r.get("department"),
                     "agent": e["agent"], "stage": e["stage"], **m})
        if len(feed) >= 40:
            break

    # ---- the figures
    building = sum(1 for r in flying if r["status"] in ("running", "scheduled"))
    oldest = decisions[0] if decisions else None
    started = [w["started"] for w in weeks]
    tiles = [
        {"key": "in_flight", "label": "Ideas in flight", "value": len([r for r in flying if r["status"] != "queued"]), "unit": "count",
         "hint": f"{building} building · {len(decisions)} waiting for a decision" if flying else "nothing is being built", "spark": started, "tone": "info"},
        {"key": "decisions", "label": "Waiting for a decision", "value": len(decisions), "unit": "count",
         "hint": f"the oldest for {oldest['waited']}" if oldest else "nothing waits for anyone", "tone": max((d["tone"] for d in decisions), key=lambda t: -rank[t], default="good")
         if decisions else "good"},
        {"key": "released", "label": f"Released in {days} days", "value": len(done_now), "unit": "count", "change": len(done_now) - len(done_before),
         "hint": f"{len(done_before)} in the {days} days before", "spark": [w["released"] for w in weeks], "tone": "good"},
        {"key": "live", "label": "Applications running", "value": len(live), "unit": "count",
         "hint": f"of {len(applications)} built" + (f" · {len(down)} should be up" if down else ""), "tone": "notice" if down else "good"},
        {"key": "quality", "label": "Quality at release", "value": delivery["score"], "unit": "score", "change": _change(delivery["score"], delivery["previous_score"]),
         "hint": (f"the pack releases at {threshold:g}" if threshold is not None else "the Reviewer's weighted score") if scores_now else "nothing released in this period",
         "spark": [w["score"] or 0 for w in weeks], "tone": "good" if delivery["score"] is None or threshold is None or delivery["score"] >= threshold else "notice"},
        {"key": "lead_time", "label": "Brief to release", "value": delivery["lead_time_hours"], "unit": "hours",
         "hint": "the median, waiting for decisions included" if leads else "nothing released in this period", "tone": "info"},
        {"key": "effort", "label": "Model time", "value": round(effort["model_seconds"] / 3600, 1), "unit": "hours",
         "hint": f"{effort['calls']:,} calls · " + ("billed by the provider" if effort["billed"] else "local models, no token bill"), "tone": "info"},
    ]

    # ---- every department, to choose from
    board = []
    for d in [ALL, *known]:
        mine = [r for r in everything if d["key"] == "all" or r.get("department") == d["key"]]
        if d["key"] not in ("all", chosen) and not mine and not d.get("library"):
            continue
        ids = {r["id"] for r in mine}
        board.append({"key": d["key"], "title": d["title"], "library": d.get("library"), "ideas": len(mine),
                      "in_flight": sum(1 for r in mine if r["status"] in IN_FLIGHT),
                      "waiting": sum(1 for r in mine if r["status"] == "waiting"),
                      "released": sum(1 for r in mine if r["id"] in released_at and released_at[r["id"]] >= since),
                      "live": sum(1 for rid, dep in deployments.items() if rid in ids and dep["status"] == "running")})

    return {"as_of": now, "department": chosen, "title": ALL["title"] if chosen == "all" else titles[chosen], "days": days,
            "departments": board, "tiles": tiles, "stream": stream, "in_flight": in_flight, "decisions": decisions,
            "attention": attention, "applications": applications, "delivery": delivery, "effort": effort, "feed": feed}


# ---- the board, from the database --------------------------------------------------------------

_stories: dict[str, dict[str, int]] = {}          # by artifact id: an artifact never changes
_lock = threading.Lock()
_who: dict[str, tuple[str, str | None]] = {}      # by run: its title and its department
_who_at = 0.0


def _forget() -> None:
    global _who_at
    with _lock:
        _who_at = 0.0


def _brief(s: Any, run_id: str) -> str:
    from .db import Artifact, Evidence
    parts = [e.content[:1200] for e in s.query(Evidence).filter(Evidence.run_id == run_id).order_by(Evidence.created_at).limit(2)]
    vision = s.query(Artifact).filter_by(run_id=run_id, kind="vision").order_by(Artifact.version.desc()).first()
    if vision is not None and isinstance(vision.body, dict):
        parts.append(str(vision.body.get("problem_statement") or "")[:1200])
    return "\n".join(parts)


def _libraries_of(run_id: str, known: list[dict[str, Any]]) -> list[str]:
    from .workspace import overlays, repo
    root = repo.workspace_path(run_id)
    if not root.is_dir():
        return []
    return [d["library"] for d in known if d.get("library") and overlays.present(d["library"], root)]


def assign(s: Any, run: Any, known: list[dict[str, Any]]) -> str:
    """The run's department: what is recorded, or what its library and its brief say, recorded
    once there is enough to go on. What a person said is never overwritten."""
    summary = run.summary or {}
    keys = {d["key"] for d in known}
    if summary.get("department") in keys:
        return summary["department"]
    key, by = classify(run.title, _brief(s, run.id), _libraries_of(run.id, known), known)
    if by or run.stage not in ("intake", "discovery", "vision"):
        _record(s, run.id, key, by or "nothing")
    return key


def _record(s: Any, run_id: str, department: str, by: str) -> bool:
    """Written beside whatever else the run's summary holds, and without saying the run changed:
    whose idea it is says nothing about how far it has got."""
    from sqlalchemy import update

    from .db import Run
    row = s.query(Run).filter(Run.id == run_id).populate_existing().with_for_update().one_or_none()
    if row is None:
        return False
    s.execute(update(Run).where(Run.id == run_id)
              .values(summary={**(row.summary or {}), "department": department, "department_by": by}, updated_at=Run.updated_at))
    s.commit()
    _forget()
    return True


def set_department(run_id: str, department: str) -> dict[str, Any] | None:
    from .db import session
    known = departments()
    if department not in {d["key"] for d in known}:
        raise ValueError(f"no such department: {department}")
    with session() as s:
        if not _record(s, run_id, department, "person"):
            return None
        return {"id": run_id, "department": department, "department_by": "person"}


def _story_counts(s: Any, run_ids: list[str]) -> dict[str, dict[str, int]]:
    from .db import Artifact
    if not run_ids:
        return {}
    latest: dict[tuple[str, str], tuple[int, str]] = {}
    for aid, rid, kind, version in (s.query(Artifact.id, Artifact.run_id, Artifact.kind, Artifact.version)
                                    .filter(Artifact.run_id.in_(run_ids), Artifact.kind.in_(("sprint", "test_report")))):
        if (rid, kind) not in latest or version > latest[(rid, kind)][0]:
            latest[(rid, kind)] = (version, aid)
    out: dict[str, dict[str, int]] = {}
    for (rid, kind), (_, aid) in latest.items():
        with _lock:
            known = _stories.get(aid)
        if known is None:
            body = (s.get(Artifact, aid).body or {})
            rows = [x for x in body.get("stories") or [] if isinstance(x, dict)]
            known = ({"planned": len(rows)} if kind == "sprint"
                     else {"built": len(rows), "green": sum(1 for x in rows if x.get("status") == "green")})
            with _lock:
                if len(_stories) > 4000:
                    _stories.clear()
                _stories[aid] = known
        out.setdefault(rid, {}).update(known)
    return out


def gather(days: int = 30, now: dt.datetime | None = None) -> dict[str, Any]:
    """Plain rows for compose(), read once."""
    from sqlalchemy import func

    from .db import Artifact, Deployment, Event, Gate, LLMCall, Run, session
    now = now or dt.datetime.now(dt.timezone.utc)
    since = now - dt.timedelta(days=days)
    known = departments()
    with session() as s:
        rows = s.query(Run).order_by(Run.created_at.desc()).limit(1000).all()
        runs = [{"id": r.id, "title": r.title, "status": r.status, "stage": r.stage, "created_at": r.created_at,
                 "updated_at": r.updated_at or r.created_at, "summary": dict(r.summary or {}),
                 "department": None if r.title.startswith(IGNORED) else assign(s, r, known)} for r in rows]
        ids = [r["id"] for r in runs]
        waiting = [r["id"] for r in runs if r["status"] == "waiting"]
        gates = [{"run_id": g.run_id, "kind": g.kind, "stage": g.stage, "opened_at": g.opened_at,
                  "question": (g.payload or {}).get("question") or ""}
                 for g in (s.query(Gate).filter(Gate.status == "open", Gate.run_id.in_(waiting)).all() if waiting else [])]
        deployments = [{"run_id": d.run_id, "status": d.status, "url": d.url, "started_at": d.started_at,
                        "updated_at": d.updated_at, "detail": (d.detail or "")[:300]} for d in s.query(Deployment).all()]
        releases = [{"run_id": rid, "at": at} for rid, at in
                    s.query(Artifact.run_id, Artifact.created_at).filter(Artifact.kind == "release")]
        reviews = [{"run_id": rid, "at": at, "score": score} for rid, at, score in
                   s.query(Artifact.run_id, Artifact.created_at, Artifact.body["weighted_score"].as_float())
                   .filter(Artifact.kind == "review")]
        shown = [r["id"] for r in runs if r["status"] in IN_FLIGHT] + [d["run_id"] for d in deployments]
        stories = _story_counts(s, sorted(set(shown)))
        lines = {}
        for rid in [r["id"] for r in runs if r["status"] in IN_FLIGHT]:
            e = (s.query(Event.at, Event.agent, Event.stage, Event.level, func.substr(Event.message, 1, 300))
                 .filter(Event.run_id == rid, Event.level != "gate", Event.agent.notin_(("tracker", "system")))
                 .order_by(Event.at.desc()).first())
            if e is not None:
                lines[rid] = {"at": e[0], "agent": e[1], "stage": e[2], "level": e[3], "message": _first_line(e[4], 220)}
        events = [{"id": i, "run_id": rid, "at": at, "level": level, "agent": agent, "stage": stage, "message": message}
                  for i, rid, at, level, agent, stage, message in
                  (s.query(Event.id, Event.run_id, Event.at, Event.level, Event.agent, Event.stage, func.substr(Event.message, 1, 300))
                   .filter(Event.at >= since).order_by(Event.at.desc()).limit(1500))] if ids else []
        usage = [{"run_id": rid, "calls": int(n or 0), "tokens": int(tok or 0), "seconds": float(ms or 0) / 1000}
                 for rid, n, tok, ms in
                 (s.query(LLMCall.run_id, func.count(LLMCall.id), func.sum(LLMCall.completion_tokens), func.sum(LLMCall.duration_ms))
                  .filter(LLMCall.started_at >= since, LLMCall.run_id.isnot(None)).group_by(LLMCall.run_id))]
    return {"runs": runs, "gates": gates, "deployments": deployments, "releases": releases, "reviews": reviews,
            "stories": stories, "lines": lines, "events": events, "usage": usage}


def _threshold() -> float | None:
    try:
        return float((pack().get("review") or {}).get("ship_threshold", 70))
    except Exception:  # noqa: BLE001
        return None


def view(department: str = "all", days: int = 30) -> dict[str, Any]:
    from .graph.graph import STAGES
    now = dt.datetime.now(dt.timezone.utc)
    return compose(gather(days, now), department, days, now, stages=[(k, label) for k, label, _ in STAGES],
                   profile=settings().poiesis_llm_profile, threshold=_threshold())


# ---- a line of narration, as it is said --------------------------------------------------------

def told(event: dict[str, Any]) -> dict[str, Any]:
    """A run's line as the board wants it: whose run, which department, and what it means."""
    import time

    from .db import Run, session
    global _who_at
    rid = event.get("run_id") or ""
    with _lock:
        stale = time.monotonic() - _who_at > 60
        known = None if stale else _who.get(rid)
    if known is None:
        with session() as s:
            rows = s.query(Run.id, Run.title, Run.summary).order_by(Run.created_at.desc()).limit(1000).all()
        with _lock:
            _who.clear()
            _who.update({i: (t, (summary or {}).get("department")) for i, t, summary in rows})
            _who_at = time.monotonic()
            known = _who.get(rid, ("", None))
    message = str(event.get("message") or "")
    return {"id": event.get("id"), "at": event.get("at"), "run_id": rid, "title": known[0], "department": known[1],
            "agent": event.get("agent") or "system", "stage": event.get("stage") or "", "level": event.get("level") or "info",
            "message": _first_line(message, 220), "milestone": milestone(event.get("level") or "info", event.get("agent") or "", message)}
