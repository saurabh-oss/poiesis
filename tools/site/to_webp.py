"""Turn the screenshots tools/site/shoot.py took into the pictures the site serves.

    python tools/site/to_webp.py                    tools/site/out/*.png -> site/assets/*.webp
    python tools/site/to_webp.py <folder of PNGs>

A picture replaces the one of the same name in site/assets/ only when it is the same size, so
the page never needs to change; anything else is said and left alone. Needs Pillow.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parents[2]
ASSETS = REPO / "site" / "assets"
QUALITY = 84


def main() -> int:
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "out"
    shots = {p.stem: p for p in sorted(source.glob("*.png"))}
    if not shots:
        print(f"no PNGs in {source}")
        return 1
    replaced = 0
    for old in sorted(ASSETS.glob("*.webp")):
        png = shots.pop(old.stem, None)
        if png is None:
            print(f"  kept as it was   {old.name}")
            continue
        with Image.open(old) as before:
            want = before.size
        picture = Image.open(png).convert("RGB")
        if picture.size != want:
            print(f"  NOT replaced     {old.name}: the screenshot is {picture.size}, the site's picture is {want}")
            continue
        was = old.stat().st_size
        picture.save(old, "WEBP", quality=QUALITY, method=6)
        replaced += 1
        print(f"  replaced         {old.name}  {was // 1024} KB -> {old.stat().st_size // 1024} KB")
    for name in shots:
        print(f"  no such picture on the site: {name}.png")
    print(f"{replaced} replaced")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
