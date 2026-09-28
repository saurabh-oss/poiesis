"""An idea walked down the value stream without a model, for a board to show.

It writes what a real run writes (its stages, its lines, the release decision it waits for, its
release), a few seconds apart, and takes all of it away again at the end. Nothing is built and no
model is asked anything. Run it inside the orchestrator, where the database and the event bus are:

    docker compose exec -T orchestrator python - < tools/executive/rehearse.py
    docker compose exec -T orchestrator python - --pace 5 --department people --keep < tools/executive/rehearse.py

    --pace N          seconds between one line and the next (3)
    --wait N          seconds before it begins (0)
    --decide N        seconds the release waits for its decision (four paces)
    --linger N        seconds it stays once it is finished, before it is taken away (two paces)
    --department KEY  whose idea it is (finance)
    --title TEXT      what it is called (Supplier onboarding)
    --keep            leave the run where it ends, to look at; remove it later with --remove ID
    --remove ID       take a rehearsal away and do nothing else
"""
import argparse
import asyncio
import sys

sys.path.insert(0, "/app")

from app import portfolio  # noqa: E402
from app.db import Gate, Run, now, session  # noqa: E402
from app.events import emit  # noqa: E402
from app.graph.store import save_artifact, set_stage  # noqa: E402

MARK = "Rehearsal · "
STORIES = [("S1", "Invite a supplier to register"), ("S2", "Check a supplier's bank details"),
           ("S3", "Approve a new supplier"), ("S4", "Onboarding at a glance")]


def remove(run_id: str) -> bool:
    with session() as s:
        run = s.get(Run, run_id)
        if run is None or not run.title.startswith(MARK):
            return False
        s.delete(run)
        s.commit()
    portfolio._forget()
    return True


async def rehearse(args: argparse.Namespace) -> int:
    pace = max(0.2, args.pace)
    title = MARK + args.title
    if args.wait:
        await asyncio.sleep(args.wait)
    with session() as s:
        run = Run(title=title, status="running", stage="intake",
                  summary={"department": args.department, "department_by": "person", "rehearsal": True})
        s.add(run)
        s.commit()
        rid = run.id
    portfolio._forget()
    print("rehearsal", rid, title, flush=True)

    async def say(stage: str, agent: str, message: str, level: str = "info", status: str | None = None, **summary) -> None:
        await set_stage(rid, stage, status=status, summary=summary or None)
        await emit(rid, message, agent=agent, stage=stage, level=level)
        print(f"  {stage:<13}{agent:<15}{message[:90]}", flush=True)
        await asyncio.sleep(pace)

    try:
        await say("intake", "intake", "Captured 5 evidence fragments from 2 sources")
        await say("discovery", "analyst", "Reading the brief for gaps and contradictions")
        await say("discovery", "analyst", "4 open questions; 1 contradictions found")
        await say("vision", "product_owner", f"Vision drafted: {args.title}")
        await say("backlog", "product_owner", "1 epics, 6 stories, 31 points")
        await say("architecture", "architect", "Reuse plan: 4 reused or extended, 1 built new")
        await save_artifact(rid, "sprint", "sprint", {"sprint_goal": "A supplier registered, checked and approved",
                                                      "stories": [{"id": i, "rank": n + 1} for n, (i, _) in enumerate(STORIES)]})
        await say("sprint", "planner", f"Sprint 1: {len(STORIES)} stories, 21 points")
        await say("scaffold", "scaffold", "A working application laid down: frontend, API and database")
        await say("foundation", "developer", "12 tables in the data model, 2,400 rows of demonstration data")
        built = []
        for n, (sid, name) in enumerate(STORIES):
            await say("build", "developer", f"{sid} implemented in {n % 2 + 1} files ({'%010x' % (0x91de76f2bd + n)})")
            built.append({"story_id": sid, "title": name, "status": "green"})
            await save_artifact(rid, "test_report", "build", {"stories": list(built)})
            await say("build", "tester", f"{sid} is green after {n % 2} repair attempt(s)")
        await say("deploy", "release", "Starting the application: building its images and waiting for every service to report healthy")
        await say("deploy", "release", f"Checked in a browser: {len(STORIES)} screen(s), all working")
        await save_artifact(rid, "review", "review", {"weighted_score": 91.5, "computed_verdict": "ship"})
        await say("review", "reviewer", "Release verdict: ship — weighted score 91.5/100 (threshold 65), 0 blockers, 0 red stories, app working in the browser")

        question = "The Reviewer scored this 91.5/100 and recommends 'ship'. Every screen opened cleanly — try it before you decide."
        with session() as s:
            gate = Gate(run_id=rid, kind="approve_release", stage="release", status="open", payload={"question": question})
            s.add(gate)
            s.commit()
            gid = gate.id
        await set_stage(rid, "release", status="waiting")
        await emit(rid, question, agent="governance", stage="release", level="gate", data={"gate_id": gid, "question": question})
        print("  release      waiting for a decision", flush=True)
        await asyncio.sleep(args.decide if args.decide is not None else pace * 4)
        with session() as s:
            gate = s.get(Gate, gid)
            gate.status, gate.resolved_at, gate.resolved_by = "resolved", now(), "rehearsal"
            gate.response = {"decision": "approve"}
            s.commit()
        await say("release", "governance", "Gate 'approve_release' resolved: approve", level="gate", status="running")
        await save_artifact(rid, "release", "release", {"version": "0.1.0", "release_notes_markdown": "A rehearsal: nothing was built."})
        await say("release", "release", "Released 0.1.0", status="released", version="0.1.0", score=91.5)
        await say("harvest", "governance", "Knowledge graph updated: this run is now reusable context")
        await set_stage(rid, "done", status="complete")
        await emit(rid, "Finished", agent="system", stage="harvest")
        await asyncio.sleep(args.linger if args.linger is not None else pace * 2)
    finally:
        if args.keep:
            print(f"kept: take it away with  --remove {rid}", flush=True)
        else:
            remove(rid)
            await emit_gone(rid)
            print("removed", rid, flush=True)
    return 0


async def emit_gone(rid: str) -> None:
    """The run is gone, so nothing can be written for it; a board is told to look again."""
    import json

    from app.events import channel, redis
    await redis().publish(channel(rid), json.dumps({"id": None, "at": now().isoformat(), "run_id": rid, "agent": "system", "stage": "",
                                                    "level": "info", "message": "The rehearsal was taken away", "data": {}}))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--pace", type=float, default=3)
    p.add_argument("--wait", type=float, default=0)
    p.add_argument("--decide", type=float, default=None)
    p.add_argument("--linger", type=float, default=None)
    p.add_argument("--department", default="finance")
    p.add_argument("--title", default="Supplier onboarding")
    p.add_argument("--keep", action="store_true")
    p.add_argument("--remove", default="")
    args = p.parse_args()
    if args.remove:
        print("removed" if remove(args.remove) else "no such rehearsal", args.remove)
        return 0
    known = {d["key"] for d in portfolio.departments()}
    if args.department not in known:
        print(f"no such department: {args.department}; known: {', '.join(sorted(known))}")
        return 2
    return asyncio.run(rehearse(args))


if __name__ == "__main__":
    raise SystemExit(main())
