# The site's screenshots

The pictures on the project site (`site/assets/*.webp`) are screenshots of what is running: the
control room, DupeGuard and ProcureDesk. When the look changes, take them again; nothing is drawn
by hand. Nothing here calls a model, except that portfolio recall embeds its question, so Ollama
has to be running for that one picture.

## What has to be running

- The platform (`docker compose up -d`) and Ollama (`scripts\restart-ollama.ps1`).
- The TriageDesk run whose board and code map are shown (`7fdad83a…`; it only has to exist).
- DupeGuard on port 8114 and ProcureDesk on port 8118, on the platform's files as they stand now
  and on a fresh database:

  ```
  curl -X POST "localhost:8080/api/runs/b6c296c04f9d4b02/deploy?refresh=true&fresh=true"
  curl -X POST "localhost:8080/api/runs/27f621aac929490e/deploy?refresh=true&fresh=true"
  ```

  `refresh=true` is how an application built earlier gets a new shell or new design tokens.
  `fresh=true` matters twice: DupeGuard's "Scan now" has its 22 tickets to scan only once, and
  ProcureDesk's queues are full only until someone works through them. Wait until each run's
  page says "Checked in a browser: every screen works".

Another run or port: `SHOOT_TRIAGEDESK`, `SHOOT_DUPEGUARD`, `SHOOT_PROCUREDESK` (see `shoot.py`),
passed to the container with `-e`.

## Take them

```
sh tools/site/shoot.sh console dupeguard procure      # nineteen pictures, a few minutes
python tools/finance/activity.py http://localhost:8118 --minutes 1.3 --every 4 &
sleep 70
sh tools/site/shoot.sh procure-live                   # the live board, with people at work on it
python tools/site/to_webp.py                          # tools/site/out/*.png -> site/assets/*.webp
```

`shoot.sh` ends with `ALL OK`, or with what went wrong for which picture; one picture can be taken
again by name (`sh tools/site/shoot.sh portfolio`). `to_webp.py` replaces a picture only with one
of the same size, so `site/index.html` does not change. `plane.webp` is Plane's own interface and
is not taken here.

Look at the PNGs before converting them: a pass count does not see a chart that is empty.

## Afterwards

`activity.py` and "Scan now" changed the two applications' records. Put them back:

```
curl -X POST "localhost:8080/api/runs/b6c296c04f9d4b02/deploy?fresh=true"
curl -X POST "localhost:8080/api/runs/27f621aac929490e/deploy?fresh=true"
```

## What each picture is

| Picture | Where | As |
|---|---|---|
| `console-home`, `board`, `codebases`, `codemap-modules`, `codemap-flow` | the control room, 1480 wide | - |
| `observability` | the control room, its 90-day window | - |
| `executive` | `/executive?department=finance&days=90` | - |
| `portfolio` | `/knowledge`, having asked for "duplicate detection" | - |
| `dupeguard-scan`, `-intake`, `-dashboard`, `-audit` | DupeGuard, 1440 by 950 | no sign-in |
| `procure-executive`, `procure-live` | ProcureDesk, 1480 by 960 | the CFO (sofia) |
| `procure-guide`, `procure-goods`, `procure-requisition` | ProcureDesk | a requester (nadia) |
| `procure-ordering` | ProcureDesk | the buyer (daniel) |
| `procure-budget`, `procure-approval` | ProcureDesk | the budget holder (tom) |
