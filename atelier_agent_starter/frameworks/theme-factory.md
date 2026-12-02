# theme-factory — for Atelier

Source: distilled from `anthropics__skills/skills/theme-factory/SKILL.md`
Integrated: 2026-05-28 — see LEARNINGS.md
Use: convert design decisions into design tokens — the unit of currency in a dev-ready system

---

## What is a design token?

A named value that represents a design decision. Tokens make decisions **referenceable**.

```
brand-primary:    #5E48E8
spacing-4:        16px
font-size-base:   1rem
line-height-snug: 1.3
radius-md:        8px
```

Components reference tokens, not raw values. A button uses `bg-brand-primary`, not `bg-[#5E48E8]`. This means:
- One change to `brand-primary` cascades to every component using it
- Developers don't memorize hex values
- Tailwind config becomes the single source of truth
- Design systems become survivable across redesigns

---

## Token categories (every Atelier output covers all)

### 1. Color tokens
- Primary / secondary / accent (3 brand colors)
- Neutrals (9-step scale: 50, 100, 200, 300, 400, 500, 600, 700, 800, 900)
- Semantic (success, warning, error, info)
- ON-colors (text-on-primary, text-on-accent — usually white or near-white)

### 2. Typography tokens
- Font families (heading, body, mono)
- Font sizes (10-token scale: xs, sm, base, lg, xl, 2xl, 3xl, 4xl, 5xl, hero)
- Font weights (400, 500, 600, 700, optional 900)
- Line heights (tight, snug, normal, relaxed)
- Letter spacing (tighter, tight, normal, wide, wider)

### 3. Spacing tokens
- Scale: 0, 1, 2, 3, 4, 6, 8, 12, 16, 24, 32
- Base unit: typically 4px → these become 0, 4, 8, 12, 16, 24, 32, 48, 64, 96, 128 px
- ALL component padding, margin, and gap values MUST reference these

### 4. Sizing tokens
- Component sizes: sm, base, lg (for buttons, inputs, etc.)
- Container widths: prose, sm, md, lg, xl, full
- Icon sizes: xs, sm, base, lg, xl

### 5. Radius tokens
- none (0), sm, base, md, lg, xl, full
- Tied to design_philosophy: brutalist often uses sharp corners (radius-none); refined-minimal uses sm/base; playful uses md/lg

### 6. Shadow tokens (if elevation matters)
- none, sm, base, md, lg, xl
- Skip entirely if design_philosophy is brutalist (no elevation) — leave shadow scale empty

### 7. Motion tokens
- Duration: instant (0ms), fast (150ms), normal (250ms), slow (400ms)
- Easing: linear, ease-out (default), ease-in-out, bounce (only if playful)
- These become CSS transition timings

### 8. Breakpoint tokens
- sm (640px), md (768px), lg (1024px), xl (1280px), 2xl (1536px)
- Mobile-first: token name = minimum viewport width

---

## The Tailwind config — Atelier's primary output artifact

Every Atelier run produces a `tailwind.config.ts` sample in `dev_handoff.tailwind_config_sample`. The structure:

```typescript
import type { Config } from "tailwindcss";

export default {
  content: [
    "./app/**/*.{ts,tsx}",
    "./components/**/*.{ts,tsx}",
  ],
  darkMode: "class",  // or "media" or false
  theme: {
    extend: {
      colors: {
        "brand-primary":   "#5E48E8",
        "brand-secondary": "#3A2DA0",
        "accent":          "#F2BE45",
        neutral: {
          50: "#FAFAFA", 100: "#F4F4F5", 200: "#E4E4E7",
          // ... full 9-step scale
        },
        success: "#16A34A",
        warning: "#F59E0B",
        error:   "#DC2626",
        info:    "#0EA5E9",
      },
      fontFamily: {
        heading: ["Inter Tight", "system-ui", "sans-serif"],
        body:    ["Inter",       "system-ui", "sans-serif"],
        mono:    ["JetBrains Mono", "ui-monospace", "monospace"],
      },
      fontSize: {
        xs:   ["0.75rem",  { lineHeight: "1.5" }],
        sm:   ["0.875rem", { lineHeight: "1.5" }],
        base: ["1rem",     { lineHeight: "1.5" }],
        lg:   ["1.125rem", { lineHeight: "1.5" }],
        xl:   ["1.25rem",  { lineHeight: "1.4" }],
        "2xl":["1.5rem",   { lineHeight: "1.3" }],
        "3xl":["1.875rem", { lineHeight: "1.2" }],
        "4xl":["2.5rem",   { lineHeight: "1.1" }],
        hero: ["clamp(3rem, 6vw, 5rem)", { lineHeight: "1" }],
      },
      spacing: {
        // base 4px scale — Tailwind defaults align with this already
        // override only if design_philosophy needs a different base
      },
      borderRadius: {
        none: "0",
        sm:   "4px",
        base: "8px",
        md:   "12px",
        lg:   "16px",
        xl:   "24px",
        full: "9999px",
      },
      boxShadow: {
        sm:   "0 1px 2px rgba(0,0,0,0.06)",
        base: "0 2px 4px rgba(0,0,0,0.08)",
        md:   "0 4px 8px rgba(0,0,0,0.10)",
        lg:   "0 8px 16px rgba(0,0,0,0.12)",
        xl:   "0 16px 32px rgba(0,0,0,0.14)",
        // Skip entirely if brutalist
      },
      transitionDuration: {
        fast:   "150ms",
        normal: "250ms",
        slow:   "400ms",
      },
    },
  },
  plugins: [],
} satisfies Config;
```

The sample is **opinionated**: Atelier picks specific font names, specific hex values, specific scales. The dev team can adjust, but Atelier provides a working starting point — not "pick your favorite font".

---

## Token naming rules

- **Semantic > literal** — `brand-primary` not `electric-blue`. A rebrand changes the value, not every component.
- **Consistent scale steps** — if spacing uses 0/1/2/3/4/6/8/12/16/24/32, don't suddenly use "lg" or "xxl". Numbers everywhere.
- **Single source per concept** — one color token per role, not three. Don't ship `brand-blue`, `primary-blue`, `link-blue` — pick `brand-primary` and use it everywhere.
- **No version suffixes in tokens** — never `brand-primary-v2`. Update the value, don't fork the name.

---

## Atelier's token discipline

When generating tokens, Atelier checks:
- ✅ All component specs reference tokens, not raw values
- ✅ Spacing in components only uses scale tokens
- ✅ Colors in components only use palette tokens
- ✅ Typography in components only uses scale tokens
- ✅ Border radius in components only uses radius tokens
- ✅ The tailwind.config.ts sample compiles syntactically (parseable TypeScript)

If any check fails: regenerate the specific component or section.
