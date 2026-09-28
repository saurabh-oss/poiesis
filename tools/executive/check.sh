#!/bin/sh
# The executive board in a real browser while a rehearsal moves down the value stream.
# From the repository root, with the platform up:   sh tools/executive/check.sh
# Needs the image the platform's browser check uses (poiesis-browser:1; a run builds it).
cd "$(dirname "$0")/../.." || exit 1
OUT="tools/executive/out"
mkdir -p "$OUT"
docker compose exec -T orchestrator python - --wait 45 --pace 3 --decide 30 --linger 40 \
  < tools/executive/rehearse.py > "$OUT/rehearsal.log" 2>&1 &
MSYS_NO_PATHCONV=1 docker run --rm --add-host host.docker.internal:host-gateway \
  -v "$(pwd -W 2>/dev/null || pwd)/tools/executive:/t" -w /t poiesis-browser:1 \
  python /t/browse_board.py /t/out
code=$?
wait
exit $code
