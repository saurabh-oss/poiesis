#!/bin/sh
# The site's screenshots, from what is running. From the repository root, with the platform up:
#     sh tools/site/shoot.sh                    every picture
#     sh tools/site/shoot.sh console            only the control room's (see shoot.py for the names)
# Needs the image the platform's browser check uses (poiesis-browser:1; a run builds it).
# The PNGs land in tools/site/out/, which git ignores. Then: python tools/site/to_webp.py
cd "$(dirname "$0")/../.." || exit 1
mkdir -p tools/site/out
here="$(pwd -W 2>/dev/null || pwd)"
MSYS_NO_PATHCONV=1 docker run --rm --add-host host.docker.internal:host-gateway \
  -v "$here/tools/site:/t" -v "$here/tools/site/out:/out" -w /t poiesis-browser:1 \
  python /t/shoot.py /out "$@"
