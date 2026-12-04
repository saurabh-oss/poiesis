import type { Config } from "tailwindcss";
import { brand, palette, role, s2 } from "./lib/spectrum-tokens";

/**
 * The control room's theme: Spectrum 2, Adobe's open-source design system.
 *
 * No value is written here. lib/spectrum-tokens.ts is generated from design/spectrum/
 * (tools/spectrum/tokens.py), which holds Adobe's published palette and this project's
 * choice of step for each role. The token names the components use are unchanged; each
 * says which role it takes. In Spectrum 2 a hue's 900 step holds 4.5:1 on the page, so a
 * status colour is safe as text, and its wash is the ground a badge of that colour sits on.
 */
export default {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        paper: role["bg-base"],          // page ground
        mist: role["bg-layer-1"],        // subdued surface
        rule: role.border,               // hairlines and field borders
        ink: role.text,                  // primary text
        slate: role["text-subdued"],     // headings on subdued surfaces
        graphite: role["text-muted"],    // secondary text
        // accent, selection, in-progress
        signal: { DEFAULT: role.accent, hover: role["accent-hover"], wash: role["accent-wash"], subtle: role["accent-subtle"] },
        // notice: an open gate
        ochre: { DEFAULT: role.notice, wash: role["notice-wash"], subtle: role["notice-subtle"] },
        // positive: a stage that passed
        moss: { DEFAULT: role.positive, wash: role["positive-wash"], subtle: role["positive-subtle"] },
        // negative: a failure
        rust: { DEFAULT: role.negative, wash: role["negative-wash"], subtle: role["negative-subtle"], line: palette.red[300] },
        brand: brand.color,              // the product's own colour (design/brand.json), for the mark
        // The whole Spectrum 2 palette, for a gradient or a chart: bg-s2-indigo-900.
        s2: palette,
      },
      fontFamily: {
        // Adobe Clean is proprietary; Source Sans and Source Code are Adobe's own
        // open faces (OFL) and the closest honest match. Both are bundled from
        // @fontsource-variable (imported in app/layout.tsx), so the console asks
        // no font CDN for anything and looks the same offline.
        sans: ["'Source Sans 3 Variable'", "'Source Sans 3'", "system-ui", "sans-serif"],
        mono: ["'Source Code Pro Variable'", "'Source Code Pro'", "ui-monospace", "monospace"],
      },
      borderRadius: {
        // Spectrum 2's rounding: a control, a container, a large container, a sheet.
        sm: s2.radius.sm,
        DEFAULT: s2.radius.md,
        spectrum: s2.radius.md,
        lg: s2.radius.lg,
        xl: s2.radius.xl,
      },
      boxShadow: {
        // Spectrum 2's elevations: resting, and floating above the page.
        spectrum: s2.light.shadow.emphasized,
        "spectrum-elevated": s2.light.shadow.elevated,
      },
    },
  },
  plugins: [],
} satisfies Config;
