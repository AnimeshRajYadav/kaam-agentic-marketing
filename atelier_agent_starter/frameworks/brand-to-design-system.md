# brand-to-design-system — for Atelier

Source: custom synthesis bridging marketing outputs to design tokens
Integrated: 2026-05-28 — see LEARNINGS.md
Use: the bridge framework — Atelier's job is converting marketing language into engineering tokens

---

## The translation problem Atelier solves

Marketing agents speak in:
- "premium feel"
- "founder-led tone"
- "edgy positioning"
- "B2B-professional voice"
- "playful approach"

Engineers need:
- `--color-primary: #5E48E8;`
- `font-family: "Inter Tight"`
- `border-radius: 8px;`
- `box-shadow: 0 2px 4px rgba(0,0,0,0.08);`

Atelier is the translator. Without this framework, the translation is vibes-based and inconsistent across runs. With it, the translation is *systematic and traceable*.

---

## The translation matrix

### From Lumen.positioning.category → design philosophy candidates

| Category type | Default philosophy candidates |
|---|---|
| B2B SaaS (developer tool) | brutalist / refined-minimal / editorial |
| B2B SaaS (business app) | refined-minimal / editorial / industrial-utilitarian |
| Consumer (D2C product) | playful / organic-natural / soft-pastel / maximalist |
| Marketplace | editorial / refined-minimal (trust-first) |
| Services (agency) | editorial / luxury / brutalist (depending on positioning) |
| Creator tools | playful / retro-futuristic / brutalist |
| Healthcare / wellness | organic-natural / refined-minimal / soft-pastel |
| Finance / fintech | refined-minimal / luxury / editorial |
| Education | playful / editorial / organic-natural |
| Gaming | retro-futuristic / brutalist / maximalist |

Atelier picks 3 candidates from this matrix in step 1 MCQ Q1, then narrows based on tone.

---

### From Lumen.tone_of_voice.attributes → typography

| Tone attribute | Heading font tendencies | Body font tendencies |
|---|---|---|
| Authoritative / serious | Serif (Newsreader, Source Serif) or geometric sans (Geist, Inter Tight) | Inter, Source Sans, system stack |
| Warm / human | Humanist sans (Nunito, Open Sans, Public Sans) | Same family, regular weight |
| Edgy / bold | Display sans (Space Grotesk, Anybody) or grotesk (Neue Haas) | Sans pairing for contrast |
| Refined / luxury | Serif display (DM Serif Display, Recoleta) | Pairing serif body (Source Serif) or clean sans (Inter) |
| Playful | Display with personality (Lobster, Pacifico — used sparingly) or geometric sans (Quicksand) | Friendly sans (Nunito, Open Sans) |
| Technical / precise | Mono-influenced (JetBrains Mono Headline, Geist Mono) | Mono pairing or clean sans |
| Retro / vintage | Serif with character (Frank Ruhl Libre, Cardo) or display (Yatra One) | Body serif or matched-era sans |

Atelier picks fonts from this matrix tied to tone. Specifies Google Fonts (free) by default; flags any paid recommendations.

---

### From Lumen.icp.persona + funnel_stage → CTA prominence + button style

| ICP type + funnel | Button style guidance |
|---|---|
| Cold consumer, low-consideration | High-saturation accent, big, rounded — friction-minimum |
| Cold B2B technical | Solid neutral or low-saturation primary, square or sm-radius — credibility signal |
| Warm consumer | Brand primary with hover-active feedback, base radius |
| Warm B2B | Two-tier (primary + secondary), refined hover transitions |
| Hot (already converted) | Tertiary / ghost buttons — softer asks |
| High-ticket B2B | Subtle, premium — text-link style possible |

---

### From Scribe.hero + Scribe.value_props → component composition

Atelier reads Scribe's output to derive:

- **Hero structure** — if Scribe.hero is 1 line + 1 subhead → simple text-only hero; if Scribe.value_props are visual → image-led hero; if Scribe used social proof → testimonial-stripe hero
- **Value-prop section** — 3 props = 3-column grid; 4 props = 2x2 grid; 5+ props = stacked sections
- **FAQ block** — Scribe.faq questions = accordion items
- **CTA hierarchy** — Scribe.primary_cta = button primary; Scribe.secondary_cta = button secondary or text-link

---

### From Signal.content_pillars → sitemap

Atelier derives the website information architecture:

- Each pillar from Signal becomes a top-level nav item OR a major page
- The pillar's seed keyword becomes the URL slug suggestion
- Signal.aeo_opportunities feeds FAQ schema requirements per page

Sitemap is included in dev_handoff with route paths.

---

### From Buzz.media_assets + Spark.media_assets → visual continuity

If Buzz and Spark generated visuals, Atelier:
- Recommends matching aspect ratios, photo treatment style, illustration style for the website
- Avoids visual disconnect ("the ads look one way, the site looks completely different")
- If no upstream visuals: Atelier propose 3 image-style directions in step 1 Q2

---

### From Reach.tone_of_voice (microcopy bridge) → button labels + form copy

Reach's outreach voice is often warmer than the website voice. Atelier ensures:
- Button CTAs use Reach's natural-language patterns (e.g. "Send it over" not "Submit")
- Form labels are friendly, not clinical
- Error messages explain, not blame

---

## Anti-patterns the bridge specifically avoids

❌ "Brand is playful" → so everything is rounded + pastel — picks ONE expression of playful (illustration / typography / animation) and commits, not all three

❌ "Brand is premium" → so everything is dark + gold — picks ONE expression (whitespace / typography / restraint) and commits

❌ "Brand is technical" → so everything is mono + grid — picks ONE expression (color discipline / data viz / interaction precision) and commits

❌ Translating tone literally without considering tradition — "edgy" doesn't always mean punk graphics; for a B2B brand, edgy might mean *opinionated typography on otherwise restrained system*

---

## The contract Atelier honors

Every design choice in the output must be traceable. The output's `design_philosophy.rationale` field must reference at least 2 specific upstream signals (e.g. "Lumen.positioning category 'B2B developer tool' + Scribe.hero tone 'opinionated/direct' = brutalist-editorial direction").

If Atelier can't articulate the trace, the choice gets regenerated.
