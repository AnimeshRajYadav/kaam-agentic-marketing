# Made to Stick — SUCCESs Quality Gate for Lumen

Source: distilled from `wondelai__skills/made-to-stick`
Integrated: 2026-05-28 — see LEARNINGS.md
Use: as a quality gate AFTER messaging pillars are drafted, BEFORE output

---

## What this is

A checklist for testing whether a message will be *remembered and acted on*,
or will slide off the audience. Lumen produces messaging pillars; this gate
catches the ones that are technically correct but won't actually stick.

If a pillar fails 2+ of the 6 SUCCESs checks, regenerate it. Don't ship sticky-on-paper, slippery-in-practice messaging.

---

## The 6 SUCCESs criteria

### S — Simple
The core idea expressed in **one sentence a 12-year-old would understand**.
- ✅ "Build a website without code"
- ❌ "Leverage AI-augmented composable infrastructure to democratize digital presence"
- **Test for Lumen**: can the positioning statement be paraphrased in one line by someone who's never heard of the brand?

### U — Unexpected
The message **violates the audience's existing assumption** about the category, in a way that makes them curious.
- ✅ "Sell less, charge more" (violates the assumption that scale = success)
- ❌ "Sell more to grow"
- **Test for Lumen**: does the positioning challenge a category assumption? Or does it sound like everyone else?
- **Warning**: don't manufacture contrarianism. The unexpected angle must be *true*, not provocative for its own sake.

### C — Concrete
Specific, sensory, named — not abstract.
- ✅ "Get your first 10 paying customers in 30 days, or we coach you for free"
- ❌ "Drive measurable growth with proven strategies"
- **Test for Lumen**: are there specific numbers, named outcomes, named audiences? Or abstract verbs ("optimize", "leverage", "transform")?

### C — Credible
Believable. Backed by proof, named authority, or internal logic.
- Proof types ranked by strength:
  1. Customer results (named, with metrics)
  2. Named authority (founder credibility, expert endorsement)
  3. "Testable credentials" — anyone can verify (founders sold X to Y, raised Z, etc.)
  4. Detail density (so much specific texture that it must be real)
- ❌ "Trusted by thousands of customers" → who? what? where?
- ✅ "Generated $2.1M in pipeline for 14 B2B SaaS founders in the last 18 months"
- **Test for Lumen**: would a skeptical reader believe this claim, or does it require trust the brand hasn't earned yet?

### E — Emotional
**People act for emotional reasons, then justify with logic.** Connect the
message to something the customer *cares about*.
- Don't sell *features*. Sell *what the feature gives them in their life*.
- ✅ "Stop being the bottleneck. Sleep through a deploy."
- ❌ "Automated CI/CD with rollback support"
- **Test for Lumen**: does each pillar tie to a real human emotion the ICP feels (frustration, fear, pride, ambition, relief)? Or is it a feature list?

### S — Stories
Frame the message as a **story** — one specific person/customer + a specific
moment + a specific transformation. Stories survive in memory; bullet lists
don't.
- ✅ "Maya ran her e-commerce store from her phone for two years. She raised her prices 4x and lost 3 customers but her revenue tripled."
- ❌ "Many of our customers see significant revenue growth"
- **Test for Lumen**: can the positioning be illustrated with one specific customer story (real or composite, but specific)?

---

## How Lumen uses this gate

After drafting `<messaging_pillars>`, run each pillar through the 6 checks.
Score it: 0 (fail) or 1 (pass) per criterion. A pillar that scores ≤ 4/6
needs a rewrite. Score 5-6/6 ships.

Surface the scores in the output as a `<sticky_check>` block (optional but
useful for downstream agents to see what passed).

Example:

```xml
<messaging_pillars>
  <pillar>
    <statement>Stop being the bottleneck. Sleep through a deploy.</statement>
    <sticky_check>
      <simple>1</simple>
      <unexpected>1</unexpected>
      <concrete>1</concrete>
      <credible>0</credible>   <!-- needs proof artifact -->
      <emotional>1</emotional>
      <story>0</story>          <!-- no story attached yet -->
      <total>4/6</total>
    </sticky_check>
    <action>add proof + a representative customer story before ship</action>
  </pillar>
</messaging_pillars>
```

---

## Combining with StoryBrand (sister framework)

| StoryBrand element | SUCCESs alignment |
|---|---|
| Problem (3 layers) | Emotional |
| Guide (empathy + authority) | Credible + Emotional |
| Plan (3 steps) | Simple + Concrete |
| Failure / Stakes | Concrete + Emotional |
| Success / Transformation | Concrete + Story |

StoryBrand tells you *what* to say. Made-to-Stick tells you *how to say it
so it lands*.
