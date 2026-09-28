# The executive board, rehearsed and checked

The board itself is `http://localhost:3000/executive` ([docs/EXECUTIVE.md](../../docs/EXECUTIVE.md)).

## See it move

```
docker compose exec -T orchestrator python - < tools/executive/rehearse.py
docker compose exec -T orchestrator python - --department people --pace 5 --title "Leave desk" < tools/executive/rehearse.py
```

An idea walks down the value stream a few seconds a line, waits for its release decision, is
released, and is taken away again. It writes what a real run writes and asks no model anything.
`--keep` leaves it where it ends; `--remove <id>` takes a kept one away. Its run is called
"Rehearsal · …".

## Check it in a browser

```
sh tools/executive/check.sh
```

Starts a rehearsal that begins in three quarters of a minute, and keeps the board open in the
Playwright image the platform's browser check uses (`poiesis-browser:1`, built by the first run)
while it moves: 25 checks, screenshots in `tools/executive/out/`. It takes about four minutes.
On Git Bash for Windows it needs nothing else; the script sets `MSYS_NO_PATHCONV`.

The control room tells the browser to call `http://localhost:8080`, which inside a container is
the container. `browse_board.py` therefore listens on ports 3000 and 8080 itself and passes every
connection on to the machine.
