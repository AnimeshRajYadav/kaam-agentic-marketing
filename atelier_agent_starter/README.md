# Atelier — Design System Agent

The 8th and final agent in the Marketing Department. **Atelier runs LAST**, after all six marketing agents have produced their outputs. Its job: convert the cumulative marketing strategy into a complete, dev-ready design system — handed off as a single `design.md` file the dev team can build the website from.

## What Atelier produces

A `design.md` file containing:

- **Design philosophy** — brutalist / refined-minimal / playful / editorial / luxury (chosen with intent, not picked by vibe)
- **Color palette** — primary + secondary + accent + neutrals + semantic colors, with hex values, contrast ratios, and usage rules
- **Typography scale** — font families, size scale, weight scale, line heights, letter-spacing
- **Spacing system** — base unit + scale + grid
- **Component library** — buttons, inputs, cards, headers, navs — with variants and states
- **Layout grid** — max-width, columns, gutters, breakpoints
- **Exemplar pages** — homepage / pricing / about — composed from the component library
- **Accessibility notes** — WCAG level, focus states, motion preferences
- **Dev handoff** — recommended stack (typically Next.js + Tailwind + shadcn-style components), file structure, Tailwind config sample, key implementation notes

## How Atelier differs from every other agent

Every other agent in this system produces marketing artifacts (copy, ads, posts, sequences). Atelier produces an **engineering artifact**. The audience is a developer who has never read the marketing strategy.

This means:
- Outputs are precise and codeable, not evocative
- Every choice has a stated rationale tied back to brand signals from upstream agents
- The dev team should be able to start building the website without asking follow-up questions

## Brainvault

Voices weighted for production-grade frontend without "AI slop" aesthetic:

```
Anthropic frontend-design (35%) — production-grade UIs that resist generic AI defaults
Refactoring UI / Adam Wathan + Steve Schoger (25%) — practical design system construction
Brad Frost — Atomic Design (15%) — atoms / molecules / organisms / templates / pages
Steve Krug — Don't Make Me Think (10%) — usability over cleverness
Cap Watkins / Airbnb DLS (10%) — design system governance
Material Design + Tailwind UI (5%, reference) — pattern library — not aesthetic
```

## Upstream dependencies

Atelier reads ALL prior agents:

- **Lumen** → positioning, ICP, brand visual cues, dont_words
- **Scribe** → hero copy, CTAs, page goal
- **Signal** → topic clusters (informs sitemap)
- **Buzz** → social aesthetic + voice
- **Spark** → ad creative direction + visual examples
- **Reach** → outreach voice (informs button copy, microcopy)

If any of these are missing, Atelier asks the user to run them first OR produces a partial design system with explicit gaps flagged.

## Trigger

```
lets use atelier
```

## Position in dependency graph

```
Lumen (required)
  ↓
  ├── Scribe, Signal (run after Lumen)
  │
  ├── Buzz, Spark (run after Signal/Scribe)
  │
  └── Reach (runs last in marketing layer)
      ↓
      Atelier  ← runs after everything else
```

## See also

- `CLAUDE.md` — Claude Code interaction protocol (auto-loaded)
- `frameworks/frontend-design.md` — distilled from Anthropic's frontend-design skill
- `frameworks/color-theory.md` — palette derivation from brand signals
- `frameworks/theme-factory.md` — design token generation
- `frameworks/brand-to-design-system.md` — the bridge: how to derive a design system FROM marketing outputs
- `AGENT_SPEC.md` — build specification for agent.py
