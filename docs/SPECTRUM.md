# Design tokens: Spectrum 2

The control room, every generated application and the project site take their colours,
rounding, shadows and focus ring from [Spectrum 2](https://spectrum.adobe.com), Adobe's
open-source design system. Poiesis uses Spectrum's published design data, which is licensed
under Apache 2.0. It is not affiliated with or endorsed by Adobe, and it does not use Adobe's
components, fonts or logos (see "What is not Spectrum" below).

## One source, six generated files

```
design/spectrum/tokens.json     Adobe's data: the palette in both colour schemes, corner radii,
                                drop shadows, the focus indicator. Extracted, never edited.
design/spectrum/roles.json      Ours: which palette step each role takes, the eight chart hues,
                                the few values that are the same in both schemes.
design/spectrum/LICENSE         Adobe's licence for the data (Apache 2.0).
design/brand.json               Ours, and not Spectrum: the product's own colour for the mark.

tools/spectrum/tokens.py build  writes:
  scaffolds/web-app/frontend/tokens.css                    every generated application
  site/tokens.css                                          the project site
  services/ui/app/spectrum-tokens.css                      the control room, as custom properties
  services/ui/lib/spectrum-tokens.ts                       the control room, as literals (Tailwind, Mermaid, SVG)
  services/orchestrator/app/workspace/spectrum_tokens.py   the orchestrator, for the diagrams it draws
  site/favicon.svg                                         the site's icon, in the product's own colour
```

No other file states a Spectrum value or the brand colour. To change a colour, change `roles.json` and run
`python tools/spectrum/tokens.py build`; `python tools/spectrum/tokens.py check` fails when a
generated file is out of date. The generator needs only Python's standard library.

## What is in the token file

| Custom property | What it is |
|---|---|
| `--s2-<hue>-<step>` | The palette: 19 hues, steps 100 to 1600 (grey: 25 to 1000). A dark scheme redefines every one |
| `--s2-<role>` | What a step is for: `--s2-accent`, `--s2-text-subdued`, `--s2-border`, `--s2-positive-wash`, … |
| `--s2-chart-1` … `-8` | Eight hues for charts, in the order a chart takes them |
| `--s2-static-…` | The same in both schemes: the sidebar that stays dark, a band of colour under white text |
| `--s2-radius-sm`, `--s2-radius`, `-lg`, `-xl`, `-full` | 4, 8, 10 and 16 pixels, and a pill |
| `--s2-shadow-emphasized`, `-emphasized-hover`, `-elevated`, `-dragged` | Spectrum 2's elevations, each three layers |
| `--s2-focus-ring-color`, `-thickness`, `-gap` | The focus indicator |

Spectrum 2's palette is calibrated by step, and the roles rely on it: in every hue, **900**
holds 4.5:1 against the page in both schemes, so it is safe as text; **800** holds 3:1, enough
for a shape or a chart mark; **100** and **200** are washes a badge of that hue sits on. A
`-fill` role is a solid background that carries white text (a primary button), which is step
900 in the light scheme and 800 in the dark one, as in Spectrum 2 itself.

Where a role follows one of Spectrum 2's own aliases, `roles.json` names it in `s2`
(`accent-content-color-default`, `background-layer-1-color`, …). Spectrum 2 publishes no
categorical palette for charts, so the eight chart hues are a choice made here.

## How each surface uses it

**Generated applications.** `styles.css` begins with `@import url("tokens.css")` and maps the
names the UI kit and every screen already use (`--accent`, `--ink`, `--ok`, `--chart-1`,
`--r`, `--sh-md`, …) onto roles. Screens, `ui.js`, the enterprise and finance overlays did not
change: they never named a colour. `tokens.css` is platform-owned like the rest of the shell:
a story may not edit it, and an application built before it existed is given it by
`POST /api/runs/{id}/deploy?refresh=true`. Both themes follow, because the dark scheme
redefines the palette underneath the roles.

**The control room.** `tailwind.config.ts` reads the generated TypeScript module, so the
token classes components use (`text-ink`, `bg-signal`, `border-rule`, `text-moss`, …) are
Spectrum 2 roles, with `-hover`, `-wash` and `-subtle` variants (`hover:bg-signal-hover`,
`bg-moss-wash`). The whole palette is available as `bg-s2-indigo-900`. Colours a component
needs as a value (a chart series, a Mermaid theme) are imported from
`@/lib/spectrum-tokens`. The control room has a light theme only; the dark values are in the
module for when it gets one.

**The project site.** `index.html` links `tokens.css` before `styles.css`, which maps its own
names onto roles the same way.

**Diagrams.** The colours of code-map boxes come from `spectrum_tokens.py`
(`workspace/codemap.py`), and the control room's legend uses the same steps.

## Moving to a newer Spectrum release

```
npm pack @adobe/spectrum-design-data@<version>     # in an empty folder; then unpack the .tgz
python tools/spectrum/tokens.py extract <that folder>/package
python tools/spectrum/tokens.py build
```

`extract` reads the package as data and rewrites `tokens.json`; it stops with a message if
the package no longer has something it needs. Then run the checks below and look at the
screenshots: a re-cut palette changes every screen at once.

## Checks

| Check | What it proves |
|---|---|
| `python tools/spectrum/tokens.py check` | The six generated files match the source |
| `python -m app.selftest_core`, section 9 | The scaffold carries `tokens.css` and protects it; `styles.css` imports it first; every `--s2-` name a stylesheet or the kit uses is defined; no stylesheet writes the old accent by hand; the orchestrator's copy agrees |
| `tools/finance/browse.py` and `browse_work.py`, light and dark | A composed application in a real browser: every dashboard and work screen, three widths, no console error |

## What is not Spectrum

- **Components.** The UI kit (`ui.js`), the control room's components and the site are this
  project's own. Adobe's React components (`@react-spectrum/s2`) need React 19 and are a
  later step for the control room; its web components for Spectrum 2 are still in beta and
  need a bundler, which generated applications do not have.
- **The typeface.** Spectrum 2 is drawn in Adobe Clean Spectrum, which is not openly
  licensed. Poiesis bundles Source Sans 3 and Source Code Pro, Adobe's open faces (SIL Open
  Font Licence), which Spectrum names as the fallback.
- **The brand mark.** The square with the product's initial, and the dark pink (`#B01F7B`)
  behind it, are the product's own and not Spectrum tokens. The colour is stated once, in
  `design/brand.json`, with a darker edge and a light tint; the generator writes it into every
  token file as `--brand`, `--brand-deep` and `--brand-tint` (`brand` in the Tailwind theme)
  and into the site's icon. To change it, change that file and build.
- **Other products' colours.** The connector logos (Jira, Slack, Teams, …) and the technology
  chips on the site keep those products' own colours.
- **Icons.** The icons are this project's own line drawings, not Spectrum's icon set.

"Adobe" and "Spectrum" are trademarks of Adobe. Say that an application is *built with
Spectrum 2, Adobe's open-source design system*; do not say it has an Adobe identity or theme.
