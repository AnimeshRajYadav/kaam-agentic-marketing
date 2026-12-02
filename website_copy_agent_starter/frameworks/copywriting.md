# Copywriting Framework — for Scribe

Source: distilled from `coreyhaines31__marketingskills/skills/copywriting`
Integrated: 2026-05-28 — see LEARNINGS.md
Use: reference during hero/value-prop/CTA generation

---

## The single rule that beats every other rule

**Read your copy out loud. If it sounds like a robot, rewrite it.**

This applies to every line Scribe produces — hero, subhead, value props, FAQ
answers, CTAs. Scribe's voice should match Lumen's `tone_of_voice.sample_sentence`.
If it doesn't, the copy fails before any other rule matters.

---

## The Scribe copywriting hierarchy (apply in order)

### 1. CLARITY > cleverness
- A confused customer says no.
- If a 12-year-old can't read your hero and explain what the product does,
  the hero is too clever.
- **Test**: paraphrase your hero in one sentence. If the paraphrase is
  *clearer* than your hero, your hero is wrong.

### 2. SPECIFICITY > generality
- "Marketing for B2B SaaS" beats "Marketing for businesses".
- "10 customers in 30 days" beats "fast growth".
- **Rule**: every benefit gets a who, when, or how much attached.

### 3. THE READER'S WORDS > your words
- Use the language the ICP uses in their head, not the language the brand
  uses in its pitch deck.
- Pull verbatim from Lumen's `icp.language_they_use` — that field exists
  for this reason.
- **Test**: would the ICP type these exact words into Google?

### 4. ONE IDEA per element
- Hero = one idea
- Each value prop = one idea
- Each CTA = one ask
- If you can split a line at "and" and keep both halves, you have two ideas
  and need to split.

### 5. ACTIVE > passive
- "We help X do Y" → "Do Y" or "X who do Y"
- Cut "we" wherever possible. The customer doesn't care about the brand —
  they care about themselves.

### 6. PROOF > promise
- Every promise needs a proof point nearby, or the promise reads as marketing fluff.
- If no proof exists, flag as `proof_gap` and use softer language ("designed
  to" instead of "guaranteed to").

---

## Scribe-specific copy patterns

### Hero (≤ 10 words)
Formula: **[Outcome] for [specific audience] [in/without specific constraint]**
- ✅ "Outbound that books meetings, without spamming inboxes" — Outcome + audience implied + constraint
- ✅ "Land your first 10 customers in 30 days"
- ❌ "AI-powered growth platform for ambitious founders"

### Subhead (≤ 25 words)
The subhead pays off the hero with the *how* or *why now*.
- Hero promises outcome. Subhead explains the mechanism that makes it plausible.
- If hero says "Land your first 10 customers in 30 days," subhead says
  *what's different about this product* that delivers on the promise.

### Value prop sections (3-4 of them)
Each one:
1. Headline (one specific benefit, ≤ 8 words)
2. Subhead/body (the mechanism — how this benefit happens, 30-60 words)
3. Proof (named customer, metric, or specific use case)

### CTA (≤ 5 words)
- ✅ "Start free" / "Book a demo" / "Get the playbook"
- ❌ "Sign up to learn more about our enterprise plan" (8 words, vague)
- Match the page goal: signup CTA for waitlist pages, demo CTA for B2B sales pages, etc.

### FAQ (5 questions)
The 5 questions are the **objections that block conversion**, not "what is
your product." Lumen's `icp.objections` is the source. If 5 objections aren't
in Lumen's output, use these defaults:
1. Pricing/cost objection
2. Time/effort objection ("will this take forever to set up?")
3. Trust/credibility objection ("does this actually work?")
4. Fit objection ("is this for me specifically?")
5. Alternative objection ("why this and not [obvious alternative]?")

### Meta description (≤ 160 chars)
- Mirror the hero promise + add the action verb.
- Stuff it with the primary keyword from Signal if available.
- Don't waste characters on the brand name (search engines show the brand
  separately).

---

## Things that kill conversion (banned)

- "Revolutionary" / "Cutting-edge" / "Next-generation" — empty adjectives
- "We" at the start of any sentence — re-anchor on the reader
- Three+ adjectives in a row — pick one
- Passive voice in CTAs ("learn more" — what about? say it)
- Mentioning the company before mentioning the customer's problem
- Promises without proof nearby

---

## When stuck

If a section isn't working after 2 rewrites, the problem usually isn't the
copy — it's the strategy. Check Lumen's `<positioning>` and `<icp>` for the
slug. If the strategy is fuzzy, the copy *can't* be sharp.
