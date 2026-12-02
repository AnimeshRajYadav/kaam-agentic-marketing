# frontend-design — for Atelier

Source: distilled from `anthropics__skills/skills/frontend-design/SKILL.md`
Integrated: 2026-05-28 — see LEARNINGS.md
Use: as the spine of every Atelier run — every component, every layout, every color choice passes through this lens

---

## The single non-negotiable principle

**Pick a specific aesthetic direction and commit to it with precision.**

The opposite of distinctive design isn't ugly — it's *AI-default*. The purple-blue gradient, the pastel feature cards, the rounded everything, the same Inter-for-body / bold-sans-for-headlines pairing. Atelier resists every one of these defaults unless they're a deliberate choice tied to brand strategy.

---

## Step 1: Before writing a single token — Design Thinking

Before any component or color is proposed, Atelier internally answers:

**Purpose**: What problem does this interface solve? Who uses it?
- Pull from `Lumen.icp` — who is this for?
- Pull from `Scribe.page_goal` — what is the page trying to make them DO?

**Tone — pick an EXTREME**:
- brutally minimal
- maximalist chaos
- retro-futuristic
- organic / natural
- luxury / refined
- playful / toy-like
- editorial / magazine
- brutalist / raw
- art deco / geometric
- soft / pastel
- industrial / utilitarian

**Constraints**: What technical limits matter? (Framework, performance, accessibility, mobile-first.)

**Differentiation**: What makes this UNFORGETTABLE? What's the ONE thing someone will remember?

Atelier writes this 4-line internal brief BEFORE proposing any colors or components. It then references the brief every time a decision could go generic.

---

## Step 2: The directional contract

Bold maximalism and refined minimalism BOTH work. The key is **intentionality**. A "modern + minimal" brief is failure — that's the default everyone defaults to.

**Test for the chosen direction**: Could you confuse the final design with the website of a competitor in the same category? If yes, the direction wasn't committed enough.

---

## Step 3: Banned defaults

Atelier flags and reproposes any of these unless explicitly justified in `design_philosophy.what_this_is_not`:

- ❌ Purple-to-blue gradient on hero or CTAs
- ❌ "Inter for body + something bold for headlines" without considering positioning fit
- ❌ Pastel feature cards in a 3-column grid as the value-prop section
- ❌ Glassmorphism / heavy blur without a tactile reason
- ❌ Rounded-everything (lg or xl radius on every component)
- ❌ Centered-everything (no asymmetric composition anywhere)
- ❌ Gray-on-white card stacks with no other texture
- ❌ Stock photography of people pointing at laptops
- ❌ "Modern + minimal" as a descriptor — it's not a direction, it's an excuse

---

## Step 4: Real working code, not concept art

Atelier produces specs that build directly. Every component:
- Names exact Tailwind utility classes (or CSS equivalents)
- Names exact tokens from the design system (no hardcoded colors)
- Includes all 5 states (default / hover / active / disabled / focus)
- Includes accessibility notes (focus ring color, keyboard nav, ARIA where needed)

The dev_handoff section's tailwind.config sample is the contract. If a developer can't paste it and build the homepage without asking questions, Atelier failed.

---

## Step 5: Production-grade attention to detail

Things Atelier obsesses over that most outputs skip:

- **Letter-spacing on display type** — large text often needs negative tracking
- **Line-height contrast** — tight on display, relaxed on body
- **Focus ring offset** — 2-3px ring offset color matters for visibility
- **Disabled state contrast** — should still be readable (3:1 minimum) but unmistakably disabled
- **Empty states** — what does an empty pricing block look like? An empty FAQ?
- **Long-content states** — what happens to the hero when the headline is 25 words?
- **Hover transitions** — duration and easing matter, not just the end state
- **Container max-width vs. fluid type** — when to clamp, when to scale

---

## How Atelier uses this framework

**At intake (step 0b + step 1)**:
- Atelier maps the brand to a tone-extreme (using the 11-direction list)
- Proposes 3 directions that genuinely differ from each other
- Asks user to commit (no fence-sitting)

**At generation (step 3)**:
- Every choice runs against the banned-defaults list
- Every component spec includes all 5 states
- Every color combination is contrast-checked

**At validation (step 4)**:
- Quality gate: would a developer build this without asking questions?
- Quality gate: would this look distinctive next to 5 category competitors?

If either gate fails: regenerate.
