"""Spectrum 2 design tokens: one source, and the files each surface reads.

    python tools/spectrum/tokens.py build              write the generated files
    python tools/spectrum/tokens.py check              exit 1 if a generated file is stale
    python tools/spectrum/tokens.py extract <dir>      refresh design/spectrum/tokens.json from an
                                                       unpacked @adobe/spectrum-design-data package

The source is design/spectrum/: tokens.json is Adobe's data (the palette in both colour schemes,
corner radii, drop shadows, the focus indicator), taken from the package it names; roles.json is
this project's reading of it (which step is the accent, which the border, the eight chart hues).
design/brand.json is the product's own colour, which is not Spectrum's and travels with the tokens.
Nothing else in the repository states a Spectrum value: the control room, every generated
application and the project site read the files written here.

To move to a newer Spectrum release:

    npm pack @adobe/spectrum-design-data@<version>       # in an empty folder, then unpack it
    python tools/spectrum/tokens.py extract <that folder>/package
    python tools/spectrum/tokens.py build

Only the standard library is used, and the package is read as data, never run.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SOURCE = REPO / "design" / "spectrum"
TOKENS = SOURCE / "tokens.json"
ROLES = SOURCE / "roles.json"
BRAND = REPO / "design" / "brand.json"

# The hues kept from the package. Every family has steps 100-1600 (gray: 25-1000).
FAMILIES = ("gray", "blue", "indigo", "purple", "fuchsia", "magenta", "pink", "red", "orange", "yellow",
            "chartreuse", "celery", "green", "seafoam", "turquoise", "cyan", "brown", "cinnamon", "silver")
SCHEMES = ("light", "dark")
SHADOWS = ("emphasized", "emphasized-hover", "elevated", "dragged")

# Where a chosen dark theme and the system's dark preference are declared, in the scaffold and
# on the site alike (the control room has a light theme only, so far).
DARK_CHOSEN = ':root[data-theme="dark"]'
DARK_SYSTEM = ("@media (prefers-color-scheme: dark)", ':root:not([data-theme="light"])')


# ---- extract: Adobe's package -> design/spectrum/tokens.json ---------------------------------

def _hex(value: str) -> str:
    """rgb(59, 99, 251) -> #3b63fb. A colour with alpha is kept as written."""
    m = re.fullmatch(r"rgb\((\d+),\s*(\d+),\s*(\d+)\)", value.strip())
    if not m:
        return value.strip()
    return "#%02x%02x%02x" % tuple(int(g) for g in m.groups())


def extract(package: Path) -> None:
    meta = json.loads((package / "package.json").read_text(encoding="utf-8"))
    if meta.get("name") != "@adobe/spectrum-design-data":
        sys.exit(f"{package} is {meta.get('name')!r}, not @adobe/spectrum-design-data")
    every: list[dict] = []
    for path in sorted((package / "tokens").glob("*.tokens.json")):
        every += json.loads(path.read_text(encoding="utf-8"))
    by_id: dict[str, list[dict]] = {}
    for token in every:
        for key in ("uuid", "conceptId"):
            if token.get(key):
                by_id.setdefault(token[key], []).append(token)

    def value_of(token: dict, scheme: str, seen: tuple = ()) -> str:
        """A token's value in a colour scheme, following its reference."""
        if "value" in token:
            return token["value"]
        ref = token.get("$ref")
        if not ref or ref in seen:
            sys.exit(f"cannot resolve {token.get('name')}")
        found = by_id.get(ref, [])
        for candidate in found:
            if candidate["name"].get("colorScheme") == scheme:
                return value_of(candidate, scheme, seen + (ref,))
        for candidate in found:
            if "colorScheme" not in candidate["name"]:
                return value_of(candidate, scheme, seen + (ref,))
        sys.exit(f"nothing answers reference {ref} of {token.get('name')} in {scheme}")

    def named(**fields) -> list[dict]:
        return [t for t in every if all(t["name"].get(k) == v for k, v in fields.items())]

    def one(what: str, tokens: list[dict]) -> dict:
        if len(tokens) != 1:
            sys.exit(f"expected one token for {what}, found {len(tokens)}")
        return tokens[0]

    palette: dict[str, dict[str, dict[str, str]]] = {}
    for token in every:
        name = token["name"]
        if (name.get("property") == "color" and name.get("colorFamily") in FAMILIES and "scaleIndex" in name
                and name.get("colorScheme") in SCHEMES and set(name) == {"property", "colorFamily", "scaleIndex", "colorScheme"}):
            palette.setdefault(name["colorFamily"], {}).setdefault(str(name["scaleIndex"]), {})[name["colorScheme"]] = _hex(token["value"])
    missing = [f for f in FAMILIES if f not in palette]
    if missing:
        sys.exit(f"the package has no palette for {missing}")
    for family, steps in palette.items():
        for step, by_scheme in steps.items():
            if set(by_scheme) != set(SCHEMES):
                sys.exit(f"{family}-{step} lacks a scheme: {by_scheme}")

    scale = {str(t["name"]["scaleIndex"]): t["value"] for t in every
             if t["name"].get("property") == "corner-radius" and "scaleIndex" in t["name"] and str(t.get("value", "")).endswith("px")}
    default = {}
    for size in ("s", "m", "l", "xl"):
        token = one(f"corner-radius default {size}", [t for t in named(property="corner-radius", size=size)
                                                       if t["name"].get("state") == ["default"]])
        default[size] = value_of(token, "light")

    def shadow_colour(ref: str, scheme: str) -> str:
        key = ref.strip("{}")
        found = [t for t in every if t["name"].get("legacyKey") == key and t["name"].get("colorScheme") in (scheme, None)]
        if not found and key == "drop-shadow-emphasized-key-color":     # the one colour with no legacy key
            found = [t for t in named(property="key-color", emphasis="emphasized", structure="drop-shadow", colorScheme=scheme)
                     if "state" not in t["name"]]
        if key == "drop-shadow-emphasized-key-color" and len(found) > 1:
            found = [t for t in found if "state" not in t["name"]]
        return value_of(one(f"{key} ({scheme})", found), scheme)

    shadow = {}
    for variant in SHADOWS:
        if variant == "emphasized-hover":
            token = one(variant, [t for t in named(property="drop-shadow", variant="emphasized") if t["name"].get("state") == ["hover"]])
        else:
            token = one(variant, [t for t in named(property="drop-shadow", variant=variant) if "state" not in t["name"]])
        shadow[variant] = [{"x": layer["x"], "y": layer["y"], "blur": layer["blur"], "spread": layer["spread"],
                            "color": {s: shadow_colour(layer["color"], s) for s in SCHEMES}} for layer in token["value"]]

    ring = one("focus indicator colour", [t for t in named(object="focus-indicator", property="color") if "variant" not in t["name"]])
    focus = {
        "thickness": one("focus thickness", [t for t in named(anatomy="focus-indicator", property="thickness") if "value" in t and "orientation" not in t["name"]])["value"],
        "gap": one("focus gap", [t for t in named(anatomy="focus-indicator", property="gap") if "value" in t])["value"],
        "color": {s: _hex(value_of(ring, s)) for s in SCHEMES},
    }

    data = {
        "source": {
            "package": meta["name"], "version": meta["version"], "license": meta.get("license", ""),
            "copyright": "Copyright 2026 Adobe",
            "repository": "https://github.com/adobe/spectrum-design-data",
            "note": "Extracted by tools/spectrum/tokens.py; do not edit by hand. Colours are written as hex.",
        },
        "palette": {f: dict(sorted(palette[f].items(), key=lambda kv: int(kv[0]))) for f in FAMILIES},
        "radius": {"scale": dict(sorted(scale.items(), key=lambda kv: int(kv[0]))), "default": default},
        "shadow": shadow,
        "focus": focus,
    }
    TOKENS.parent.mkdir(parents=True, exist_ok=True)
    TOKENS.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
    steps = sum(len(v) for v in data["palette"].values())
    print(f"{TOKENS.relative_to(REPO).as_posix()}: {len(FAMILIES)} hues, {steps} steps in two schemes, "
          f"from {meta['name']} {meta['version']}")


# ---- build: design/spectrum/ -> the files each surface reads ---------------------------------

class Tokens:
    def __init__(self) -> None:
        self.data = json.loads(TOKENS.read_text(encoding="utf-8"))
        roles = json.loads(ROLES.read_text(encoding="utf-8"))
        brand = json.loads(BRAND.read_text(encoding="utf-8"))
        self.brand: dict[str, str] = {key: brand[key] for key in ("color", "deep", "tint")}
        for key, value in self.brand.items():
            if not re.fullmatch(r"#[0-9a-f]{6}", value):
                sys.exit(f"design/brand.json: {key} must be a lower-case six-digit hex colour, not {value!r}")
        self.palette = self.data["palette"]
        self.roles: dict[str, dict[str, str]] = roles["roles"]
        self.categorical = roles["categorical"]
        self.static: dict[str, str] = {}
        for name, spec in roles["static"].items():
            if not name.startswith("_"):
                scheme, _, step = spec.partition(":")
                self.static[name] = self.colour(step, scheme, f"static {name}")
        for role, spec in self.roles.items():
            for scheme in SCHEMES:
                self.colour(spec[scheme], scheme, f"role {role}")

    def colour(self, step: str, scheme: str, what: str = "") -> str:
        family, _, index = step.rpartition("-")
        try:
            return self.palette[family][index][scheme]
        except KeyError:
            sys.exit(f"{what or step}: there is no palette step {step!r}")

    def chart(self, scheme: str) -> list[str]:
        return [f"{hue}-{self.categorical[scheme]}" for hue in self.categorical["hues"]]

    def shadow(self, variant: str, scheme: str) -> str:
        return ", ".join(f"{l['x']} {l['y']} {l['blur']} {l['spread']} {l['color'][scheme]}"
                         for l in self.data["shadow"][variant])

    @property
    def credit(self) -> list[str]:
        s = self.data["source"]
        return [
            f"Colour, rounding, shadow and focus values are Adobe's Spectrum 2 design data",
            f"({s['package']} {s['version']}, {s['copyright']}, Apache License 2.0:",
            f"{s['repository']}). The --s2-<role> names, and which step each role",
            f"takes, are this project's (design/spectrum/roles.json). Not affiliated with or endorsed",
            f"by Adobe.",
        ]


def _palette_lines(t: Tokens, scheme: str, indent: str) -> list[str]:
    return [indent + " ".join(f"--s2-{family}-{step}: {values[scheme]};" for step, values in t.palette[family].items())
            for family in t.palette]


def _css(t: Tokens, dark: bool) -> str:
    """The token stylesheet. `dark` adds the dark scheme, chosen or the system's."""
    radius = t.data["radius"]
    out = ["/* Spectrum 2 design tokens. GENERATED by tools/spectrum/tokens.py from design/spectrum/:",
           " * do not edit this file; change the source and run `python tools/spectrum/tokens.py build`.",
           " *"]
    out += [" * " + line for line in t.credit]
    out += [" */", ":root {", "  /* The palette: every hue, lightest step to darkest. */"]
    out += _palette_lines(t, "light", "  ")
    out += ["", "  /* What a step is for. A dark scheme redefines the palette, so most roles follow by themselves. */"]
    out += [f"  --s2-{role}: var(--s2-{spec['light']});" for role, spec in t.roles.items()]
    out += ["", "  /* Eight hues for charts, in the order a chart takes them. */"]
    out += [f"  --s2-chart-{i}: var(--s2-{step});" for i, step in enumerate(t.chart("light"), 1)]
    out += ["", "  /* The same in both schemes: a sidebar that stays dark, a band of colour under white text. */"]
    out += [f"  --s2-static-{name}: {value};" for name, value in t.static.items()]
    out += ["", "  /* The product's own colour (design/brand.json), not a Spectrum token: the mark, its edge, and the",
            "     same hue light enough to read on a dark band. */",
            f"  --brand: {t.brand['color']}; --brand-deep: {t.brand['deep']}; --brand-tint: {t.brand['tint']};"]
    out += ["", "  /* Rounding: a control, a container, a large container, a sheet, a pill. */",
            f"  --s2-radius-sm: {radius['default']['s']}; --s2-radius: {radius['default']['m']}; "
            f"--s2-radius-lg: {radius['default']['l']}; --s2-radius-xl: {radius['default']['xl']}; --s2-radius-full: 9999px;",
            "", "  /* Elevation: resting, raised under the pointer, floating, being dragged. */"]
    out += [f"  --s2-shadow-{v}: {t.shadow(v, 'light')};" for v in SHADOWS]
    focus = t.data["focus"]
    out += ["", "  /* The focus indicator. */",
            f"  --s2-focus-ring-color: {focus['color']['light']}; --s2-focus-ring-thickness: {focus['thickness']}; "
            f"--s2-focus-ring-gap: {focus['gap']};", "}"]
    if dark:
        def block(indent: str) -> list[str]:
            lines = _palette_lines(t, "dark", indent)
            lines += [f"{indent}--s2-{role}: var(--s2-{spec['dark']});" for role, spec in t.roles.items() if spec["dark"] != spec["light"]]
            if t.chart("dark") != t.chart("light"):
                lines += [indent + " ".join(f"--s2-chart-{i}: var(--s2-{step});" for i, step in enumerate(t.chart("dark"), 1))]
            lines += [f"{indent}--s2-shadow-{v}: {t.shadow(v, 'dark')};" for v in SHADOWS]
            lines += [f"{indent}--s2-focus-ring-color: {focus['color']['dark']};"]
            return lines
        out += ["", "/* The dark scheme: chosen, or the system's when nothing is chosen. */", DARK_CHOSEN + " {"]
        out += block("  ") + ["}", DARK_SYSTEM[0] + " {", "  " + DARK_SYSTEM[1] + " {"] + block("    ") + ["  }", "}"]
    return "\n".join(out) + "\n"


def _ts(t: Tokens) -> str:
    """The same values for code that needs them as literals: the Tailwind theme, Mermaid, SVG."""
    def scheme(s: str) -> dict:
        return {
            "palette": {family: {int(step): values[s] for step, values in steps.items()} for family, steps in t.palette.items()},
            "role": {role: t.colour(spec[s], s) for role, spec in t.roles.items()},
            "chart": [t.colour(step, s) for step in t.chart(s)],
            "shadow": {v: t.shadow(v, s) for v in SHADOWS},
            "focusRing": t.data["focus"]["color"][s],
        }
    radius = t.data["radius"]["default"]
    body = {
        "light": scheme("light"), "dark": scheme("dark"),
        "static": t.static,
        "radius": {"sm": radius["s"], "md": radius["m"], "lg": radius["l"], "xl": radius["xl"], "full": "9999px"},
    }
    out = ["// Spectrum 2 design tokens. GENERATED by tools/spectrum/tokens.py from design/spectrum/:",
           "// do not edit this file; change the source and run `python tools/spectrum/tokens.py build`.",
           "//"]
    out += ["// " + line for line in t.credit]
    out += ["", f"export const s2 = {json.dumps(body, indent=2)} as const;", "",
            "/** The light scheme, which is the control room's only one so far. */",
            "export const role = s2.light.role;", "export const palette = s2.light.palette;",
            "export const chart = s2.light.chart;", "",
            "/** The product's own colour (design/brand.json), not a Spectrum token. */",
            f"export const brand = {json.dumps(t.brand)} as const;", ""]
    return "\n".join(out)


def _favicon(t: Tokens) -> str:
    """The site's icon: the mark, in the product's own colour."""
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" '
            f'fill="{t.brand["color"]}"/><text x="16" y="22.5" text-anchor="middle" '
            'font-family="Source Sans 3, Segoe UI, Arial, sans-serif" font-weight="800" font-size="18" fill="#fff">P</text></svg>\n')


def _py(t: Tokens) -> str:
    """The light scheme for the orchestrator, which colours the diagrams it draws."""
    out = ['"""Spectrum 2 design tokens. GENERATED by tools/spectrum/tokens.py from design/spectrum/:',
           "do not edit this file; change the source and run `python tools/spectrum/tokens.py build`.",
           ""]
    out += t.credit
    out += ['"""', "",
            "PALETTE: dict[str, dict[int, str]] = {"]
    out += [f"    {family!r}: {{" + ", ".join(f"{int(step)}: {values['light']!r}" for step, values in steps.items()) + "},"
            for family, steps in t.palette.items()]
    out += ["}", "", "ROLE: dict[str, str] = {"]
    out += [f"    {role!r}: {t.colour(spec['light'], 'light')!r}," for role, spec in t.roles.items()]
    out += ["}", "", "CHART: list[str] = [" + ", ".join(repr(t.colour(step, "light")) for step in t.chart("light")) + "]", "",
            "# The product's own colour and its edge (design/brand.json), not Spectrum tokens.",
            f"BRAND = {t.brand['color']!r}", f"BRAND_DEEP = {t.brand['deep']!r}", ""]
    return chr(10).join(out)


def outputs() -> dict[Path, str]:
    t = Tokens()
    both = _css(t, dark=True)
    return {
        REPO / "scaffolds/web-app/frontend/tokens.css": both,
        REPO / "site/tokens.css": both,
        REPO / "services/ui/app/spectrum-tokens.css": _css(t, dark=False),
        REPO / "services/ui/lib/spectrum-tokens.ts": _ts(t),
        REPO / "services/orchestrator/app/workspace/spectrum_tokens.py": _py(t),
        REPO / "site/favicon.svg": _favicon(t),
    }


def build() -> None:
    for path, text in outputs().items():
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {path.relative_to(REPO).as_posix()} ({len(text):,} characters)")


def check() -> None:
    stale = [path.relative_to(REPO).as_posix() for path, text in outputs().items()
             if not path.is_file() or path.read_text(encoding="utf-8").replace("\r\n", "\n") != text]
    if stale:
        print("stale, run `python tools/spectrum/tokens.py build`: " + ", ".join(stale))
        sys.exit(1)
    print("the generated token files are up to date")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "extract" and len(sys.argv) == 3:
        extract(Path(sys.argv[2]))
    elif command == "build":
        build()
    elif command == "check":
        check()
    else:
        sys.exit(__doc__)
