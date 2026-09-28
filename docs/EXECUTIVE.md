# The executive board

`http://localhost:3000/executive` is the control room's page for the people who answer for a
department: what Poiesis is building for it, what waits for their decision, what is running and
how delivery is going. It keeps itself up to date. Nobody reloads it; in the browser test a line
is on the board a few milliseconds after the agent says it.

`/executive?department=finance&days=90` opens on a department and a period, so a board can be
bookmarked, sent to someone, or put on a wall.

## What is on it

| Part | What it shows | Read from |
|---|---|---|
| The departments | Every department with an idea of its own, and how many; a dot where something waits for a decision. "Every department" is all of them at once, with a line for each | the runs |
| The figures | Ideas in flight; waiting for a decision, and how long the oldest has waited; released in the period, against the period before; applications running, and how many should be and are not; the Reviewer's score at release, against the score the pack releases at; brief to release (the median, waiting for decisions included); model time, and whether anyone is billed for it. A figure that changes moves to its new value and says by how much and when | runs, gates, release and review artifacts, deployments, model calls |
| On the value stream | The thirteen stages, with how many ideas are at each and which; blue where an agent is working, orange where a person is waited for | the runs' stages |
| Waiting for a decision | What each run waits for (the open questions, the vision, the release), the question as it was asked, how long it has waited, the Reviewer's score where there is one; **Decide** opens the run at its gate, **Try it** the running application | the gate the run is blocked on |
| In flight | Each idea with where it is, what its agent is saying now, and how many of its stories are built and passing | the run, its last line, its sprint and test report |
| Happening now | What the agents do and what people decide, as it happens, in words that mean something to someone who does not follow the build: a brief received, a vision drafted, a story built, a decision asked for or made, a release | the runs' events |
| Needs attention | A run that stopped on an error, one that says it is building and has said nothing for three quarters of an hour, a run somebody held, a released application that is not running, a release under the pack's threshold | runs, last lines, deployments |
| Delivery | Ideas started and released week by week (day by day under a fortnight), with the quality of what was released against the threshold | runs, release artifacts |
| Where the model time went | The ideas that took the most of it | model calls |
| Applications | Every application built: whether it runs, its address, its version, its score, how many stories pass, when it was released | deployments, runs |

Nothing is counted apart. Every figure is read from the runs, gates, artifacts and deployments at
the moment it is asked for, so the board cannot disagree with a run's own page.

It can be paused (it counts what it has not shown, and catches up when resumed) and shown on a
wall screen.

## Whose idea it is

A run belongs to a department because, in this order:

1. **someone said so**: the department's name on a run (In flight, Applications) moves it to
   another, or `PUT /api/runs/{id}/department`;
2. **it was built with that department's library**: an application with the finance library is
   Finance's, whatever its brief says;
3. **its brief reads like that department's work**: the title, the first of the brief and the
   vision's problem statement are read for the department's words. A word in a product's name may
   begin a longer one (ProcureDesk, AssetHub); anywhere else it is a whole word. A brief that says
   too little is left as "Not assigned".

It is decided once, when there is enough to go on, and kept in the run's summary
(`department`, and `department_by`: `person`, `library`, `brief` or `nothing`).

Departments come from three places:

| From | How |
|---|---|
| A department library | `department:` in its `overlay.yaml`: `key`, `title`, and `keywords` with a weight each. Finance is there because the finance library says so; nothing in the orchestrator names it |
| The platform | Customer service, People, IT and operations, Sales and marketing, Product and engineering (`GENERAL` in `app/portfolio.py`), for departments nobody has written a library for yet |
| The pack | `departments:` in the pack, a list of the same shape, adds a department or rewords one |

```yaml
# packs/yours.yaml
departments:
  - key: legal
    title: Legal and compliance
    keywords: { contract review: 3, clause: 2, regulator: 3, policy: 1 }
```

## How it keeps itself up to date

Every agent's line is written to Postgres and published on Redis, one channel per run
(`app/events.py`). `WS /ws/portfolio` listens to all of them and sends each line on with its
run's title, its department and what it means:

```json
{ "id": "…", "at": "2026-09-28T17:54:06+00:00", "run_id": "27f621aac929490e", "title": "ProcureDesk",
  "department": "finance", "agent": "release", "stage": "release", "level": "info",
  "message": "Released 0.1.0 — open it at http://localhost:8118",
  "milestone": { "kind": "released", "tone": "good", "headline": "Released 0.1.0 — open it at http://localhost:8118" } }
```

The page (`services/ui/lib/usePortfolio.ts`):

- puts a line that means something (`milestone`) into what is happening at once, and reads the
  board again six tenths of a second later;
- makes any other line that run's latest word, and reads the board again at most every five
  seconds;
- reads the board every thirty seconds in any case, for what moves with the clock;
- when the connection is lost, says so, reads the board every five seconds, and connects again.

`milestone` is `null` for narration that means nothing to someone who does not follow the build
(a model being asked, a gate the pack approved by policy). The kinds: `brief`, `vision`,
`backlog`, `design`, `built`, `passed`, `live`, `checked`, `accepted`, `reviewed`, `decision`
(asked for), `decided`, `released`, `stopped`, `retry`, `problem`, `failed`.

## The API

| Method | Path | What it does |
|---|---|---|
| GET | `/api/executive?department=all&days=30` | The board: `departments`, `tiles`, `stream`, `decisions`, `in_flight`, `feed`, `attention`, `delivery`, `effort`, `applications`, `engine`. `days` from 1 to 365; a department nobody knows is every department |
| GET | `/api/executive/departments` | The departments known here |
| PUT | `/api/runs/{id}/department` | `{"department": "finance"}`: say whose idea a run is. 422 for a department nobody knows |
| WS | `/ws/portfolio` | Every run's lines as they are said, as above. Send any text now and then to keep it open |

## See it move without building anything

```
docker compose exec -T orchestrator python - < tools/executive/rehearse.py
```

walks an idea down the value stream a few seconds a line: it writes what a real run writes (its
stages, its lines, the release decision it waits for, its release) and takes all of it away at
the end. No model is asked anything. `--department people`, `--pace 5`, `--keep`; the file says
the rest. Its run is called "Rehearsal · …" so that nobody takes it for an idea.

## Checks

```
docker compose exec orchestrator python -m app.selftest_core     # section [8]: 18 checks of the board
sh tools/executive/check.sh                                      # 25 checks in a real browser
```

The self-test composes a board from plain rows and checks who is counted where: another
department's ideas, a brief never started and the platform's own test runs are not; a decision
is the one the run waits at now, once, however many gates a replay left open; an application
that was "starting" when the machine went down is not running. The browser check keeps the board
open as a rehearsal moves down the stream and fails unless the idea appears without a reload, the
figures move and say by how much, a line is on the board within seconds, the decision is asked
for and then made, a paused board waits and catches up, a board without a connection asks
instead, and nothing runs off the side at 430 and 1024 pixels.

## What it does not do

- **No sign-in.** The control room has none, so the board is for whoever can reach port 3000,
  and "waiting for a decision" is everyone's list, not one person's.
- **Decisions are made on the run's page**, where what is being decided can be read. The board
  leads there.
- **The department of a brief is a reading of its words.** It is right for the briefs in
  `docs/samples/`; where it is wrong, say so on the run and it stays said.
- **No money.** On the local profile the cost of a run is the model's time, which is shown. A
  hosted profile is billed by its provider; the board says so and does not estimate the bill.
