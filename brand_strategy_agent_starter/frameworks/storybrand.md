# StoryBrand Framework — for Lumen

Source: distilled from `wondelai__skills/storybrand-messaging`
Integrated: 2026-05-28 — see LEARNINGS.md
Use: positioning + messaging step, before writing pillars

---

## Core principle

**The customer is the hero. The brand is the guide.**

Brands that position themselves as the hero confuse the customer. Brands that
position themselves as the guide who helps the customer win get chosen.

Every Lumen output should pass this test: **does this brand reduce the
customer's confusion and show them the path forward, or does it spotlight
itself?** If the latter, rewrite.

---

## The 7-element StoryBrand framework (BrandScript)

When Lumen drafts positioning, fill these 7 fields explicitly. Surface them
in the `<positioning>` block of the output.

1. **Character (the hero)** — the customer. Specifically: their *job-to-be-done*
   and the *life they want* (not just demographics).
2. **Problem** — three layers:
   - *External*: the visible problem (e.g. "I can't find good developers")
   - *Internal*: how the external problem makes them feel (e.g. "I feel like a bad CTO")
   - *Philosophical*: why the problem is *wrong* / *unfair* (e.g. "good engineers shouldn't be this hard to find")
   Most marketing only addresses external. The strongest addresses all three.
3. **Guide (the brand)** — show two things:
   - *Empathy*: "we understand what you're going through"
   - *Authority*: proof the brand can actually help (results, credentials, scale)
4. **Plan** — 3 clear steps the customer takes to win. Removes the fear of
   "what do I do next?"
5. **Call to Action** — two layers:
   - *Direct CTA*: the primary ask (Buy now / Book a demo / Sign up)
   - *Transitional CTA*: the lower-commitment alternative (Download guide / Watch tutorial)
6. **Failure (stakes)** — what the customer loses if they don't act.
   Concrete, named, time-bound. Not "you'll fall behind" but "you'll keep
   spending $40k/month on a problem you could fix this quarter."
7. **Success (transformation)** — what the customer's life looks like after
   the brand helps them. Painted as a specific picture, not generic benefits.

---

## How Lumen integrates this

### During positioning generation:

For every `<positioning>` block Lumen produces, also internally derive the
7 StoryBrand elements. Surface them in the output as a `<storybrand>` sub-block
inside positioning OR weave them into the existing fields:
- `<icp.pains>` should explicitly cover **external + internal + philosophical** layers
- `<positioning.statement>` should position the brand as the **guide** (empathy + authority), never as the hero
- `<messaging_pillars>` should each map to one of: Plan, Stakes, Transformation
- `<handoff for_agent="Website Copywriting Agent">` should include the StoryBrand 7 fields so Scribe can use them directly

### Quality check before output:

- ✅ Is the customer the hero in every messaging pillar?
- ✅ Do pains cover all 3 problem layers (external/internal/philosophical)?
- ✅ Does positioning frame the brand as a guide (not a hero)?
- ✅ Is there a clear 3-step plan implied or stated?
- ✅ Are stakes concrete and named (not "you'll fall behind")?
- ✅ Is the success state specific (not "grow your business")?

If any check fails, regenerate the relevant block.

---

## Anti-patterns to flag

- **Hero positioning**: "We're the #1 platform for X" → reframe as guide
- **Generic stakes**: "You'll lose competitive edge" → name the specific loss
- **Vague transformation**: "Grow your business" → paint the picture
- **Missing plan**: positioning that doesn't tell the customer what to *do next*
- **Only external pain**: ignoring how the problem makes the customer *feel*

---

## When NOT to apply

- B2B *technical* tools where the buyer wants spec sheets, not narrative
  (e.g. infrastructure APIs) — use StoryBrand for the marketing layer only,
  not the docs/product surface
- Internal positioning docs aimed at investors (different audience, different frame)

---

Related frameworks:
- See also `frameworks/made-to-stick.md` — SUCCESs checklist for validating
  whether the StoryBrand-derived pillars will actually *land* with the audience
