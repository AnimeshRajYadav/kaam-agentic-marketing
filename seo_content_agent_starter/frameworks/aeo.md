# AEO — Answer Engine Optimization — for Signal

Source: distilled from `coreyhaines31__marketingskills/skills/ai-seo` +
`alirezarezvani__claude-skills/marketing-skill/skills/aeo`
Integrated: 2026-05-28 — see LEARNINGS.md
**v2 strengthened: 2026-05-29** after the Northwind Studio run revealed
the v1 implementation produced strategy without the implementation artefacts
needed to actually ship AEO pages.

---

## The shift

Traditional SEO ranks pages in Google's blue-link results. **AEO optimizes
content to be cited by AI answer engines** — ChatGPT, Perplexity, Google
AI Overviews, Claude, Gemini, Microsoft Copilot.

In 2026, ~40% of high-intent queries are answered by AI without a click to
the source page. The brand only "wins" if the AI cites it. Signal must
produce content that gets cited, not just content that ranks.

---

## How AI answer engines pick citations

They prefer content that is:

1. **Direct and answer-first.** AI summaries copy the first declarative sentence under a heading. If the first sentence buries the answer, the engine cites someone else.
2. **Cited / sourced internally.** Content with named sources, dates, named experts, and named data points wins. AI engines weight source-density highly.
3. **Schema-marked.** FAQPage, HowTo, Article, Author schema all help the engine understand the content's structure and choose it confidently.
4. **Recent.** Pages updated within the last 90 days get cited more for time-sensitive topics. Cite the dates in the content itself ("As of 2026..."), not just in metadata.
5. **Comprehensive but scannable.** Long enough to be the definitive source (1500-3000 words for pillar pages), but structured with H2/H3 headings every 100-200 words so the engine can pick the right chunk.
6. **Entity-clear.** The content names the brand explicitly with its category and key relationships. AI engines build entity graphs — vague content = invisible.

---

## Per-engine tuning (NEW in v2)

Different answer engines weight different signals. Tune the same answer for multiple targets:

| Engine | Weighting bias | What to do |
|---|---|---|
| **Google AI Overviews** | Domain authority + traditional SEO signals + FAQPage schema | Lead with FAQPage schema. Build inbound links to the answer page. Use Knowledge Graph entity references (sameAs links). |
| **Perplexity** | Recency + source diversity + Wikipedia-style depth | Add visible "Updated: YYYY-MM-DD" date in body. Cite 3+ external sources by name. Structure as encyclopedic, neutral-tone explainer. |
| **ChatGPT (web search)** | Publisher reputation + structured answers + Quora/Reddit-pattern Q&A | Mimic Quora answer-card format: opening claim → 3 supporting points → caveat → closing. Avoid marketing-speak. |
| **Claude (with search)** | Calibration + uncertainty acknowledgment + author expertise | Acknowledge edges of the answer ("This applies when X; less true for Y"). Cite the author + their qualifications. |
| **Microsoft Copilot** | Microsoft-property cross-references + LinkedIn presence | Cross-reference Microsoft docs / LinkedIn posts where the entity has presence. Add Article schema with `author.sameAs` linking to a LinkedIn profile. |

Signal's output should NOT tune one answer for all 5 engines. Instead, identify 1-2 primary target engines per query (based on where the ICP actually asks the question) and tune accordingly.

---

## JSON-LD schema templates (NEW in v2 — paste-ready code)

Every AEO citation_target gets actual JSON-LD code that the implementer pastes into the page `<head>`. No more "schema_recommended: FAQPage" without the code.

### FAQPage template (most common for AEO)
```html
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "FAQPage",
  "mainEntity": [
    {
      "@type": "Question",
      "name": "{{ THE_TARGET_QUERY }}",
      "acceptedAnswer": {
        "@type": "Answer",
        "text": "{{ THE_ANSWER_FIRST_PARAGRAPH — 60-120 WORDS, ESCAPE QUOTES }}"
      }
    }
    /* Add 2-4 more Question/Answer pairs from the cluster's People Also Ask */
  ]
}
</script>
```

### Article template (for pillar pages + long-form guides)
```html
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "Article",
  "headline": "{{ PAGE_TITLE }}",
  "description": "{{ META_DESCRIPTION }}",
  "image": "{{ ABSOLUTE_URL_TO_HERO_IMAGE }}",
  "datePublished": "{{ YYYY-MM-DD }}",
  "dateModified": "{{ YYYY-MM-DD }}",
  "author": {
    "@type": "Person",
    "name": "{{ AUTHOR_NAME }}",
    "sameAs": "{{ LINKEDIN_OR_TWITTER_URL }}"
  },
  "publisher": {
    "@type": "Organization",
    "name": "{{ BRAND_NAME }}",
    "logo": {
      "@type": "ImageObject",
      "url": "{{ ABSOLUTE_URL_TO_LOGO }}"
    }
  },
  "mainEntityOfPage": "{{ THIS_PAGE_URL }}"
}
</script>
```

### HowTo template (for step-by-step guides)
```html
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "HowTo",
  "name": "{{ HOW_TO_TITLE }}",
  "description": "{{ ONE_LINE_DESCRIPTION }}",
  "totalTime": "{{ ISO_8601_DURATION e.g. PT15M }}",
  "step": [
    { "@type": "HowToStep", "name": "{{ STEP_1_NAME }}", "text": "{{ STEP_1_DETAIL — 1-3 sentences describing exactly what to do }}" },
    { "@type": "HowToStep", "name": "{{ STEP_2_NAME }}", "text": "{{ STEP_2_DETAIL }}" }
  ]
}
</script>
```

**CRITICAL — `text` per step is REQUIRED.** schema.org's HowToStep spec marks `text` as
the substantive content; without it the schema validates but provides no useful content to
engines. The v2 Northwind run produced `{"@type":"HowToStep","name":"Measure performance
degradation","url":"#step1"}` with no `text` — engines can't extract anything meaningful
from that. Every step must have a `text` field with 1-3 sentences describing the step.

### Glossary entry template (high citation rate for definitional queries)
```html
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "DefinedTerm",
  "name": "{{ TERM }}",
  "description": "{{ ONE_SENTENCE_DEFINITION }}",
  "inDefinedTermSet": {
    "@type": "DefinedTermSet",
    "name": "{{ BRAND_NAME }} Glossary",
    "url": "{{ BRAND_GLOSSARY_INDEX_URL }}"
  }
}
</script>
```

### Organization schema (sitewide — declares brand entity to all engines)
```html
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "Organization",
  "name": "{{ BRAND_NAME }}",
  "url": "{{ HOMEPAGE_URL }}",
  "logo": "{{ LOGO_URL }}",
  "sameAs": [
    "{{ LINKEDIN_URL }}",
    "{{ TWITTER_URL }}",
    "{{ INSTAGRAM_URL }}",
    "{{ CRUNCHBASE_URL }}"
  ],
  "description": "{{ ONE_LINE_BRAND_DESCRIPTION }}"
}
</script>
```

Signal must emit one of these templates per `<citation_target>` with the placeholders filled in.

---

## Page skeleton (NEW in v2 — section-by-section structure)

Every AEO target page follows this 5-section pattern:

```
SECTION 1 — Answer (above the fold)
  H1: The target query rephrased as a statement OR the query itself
  Answer-first paragraph: 60-120 words. First sentence = the answer. Subsequent sentences = the 3 most important supporting facts.
  Place the FAQPage / Article JSON-LD here in the <head> via inline script

SECTION 2 — Context (why it matters)
  H2: A clarifying sub-question (e.g. "Why an engineering-led studio matters now")
  200-400 words. Establish the stakes. Cite 2-3 named sources or data points.

SECTION 3 — Comparison / differentiation (where the brand earns the citation)
  H2: How [our category] differs from [adjacent category]
  Table or bulleted comparison. Includes the brand's entity name explicitly.
  This is where the engine learns "X is associated with Y, not Z."

SECTION 4 — FAQ (the citation surface)
  H2: Common questions about [topic]
  4-6 Question/Answer pairs from People Also Ask data
  Each Q&A: question as H3, answer as 40-80 word paragraph (engines extract these verbatim)

SECTION 5 — Take action / CTA
  H2: "Want to talk about your [topic]?"
  One-sentence ask + the brand's primary CTA
  Final paragraph: brand entity name + key relationships restated for entity reinforcement
```

Signal emits this skeleton per citation_target so the writer can drop body content into named sections.

---

## Citation-worthiness rubric (v2 + v3 anti-inflation guard)

Score each citation_target 1-10 BEFORE shipping. **Total ≥ 6 to ship.**

| Criterion | Max points | What earns it |
|---|---|---|
| **First-sentence answer** | 2 | Sentence 1 is the literal answer. No setup, no buildup. |
| **Named-entity richness** | 2 | Brand + ≥3 connected entities (people, products, categories) named in the answer paragraph |
| **Source-density** | 2 | ≥2 named external sources cited within the page body (not just the answer paragraph) |
| **Schema match** | 2 | Schema type matches content structure (FAQPage for Q&A, HowTo for step-by-step, Article for guide) |
| **Recency signal** | 1 | "Updated YYYY-MM-DD" visible in body + dateModified in schema |
| **Differentiated angle** | 1 | A specific angle competing citations don't cover, called out in the page itself |

### Anti-inflation guard (v3, added 2026-05-29)

The v2 Northwind Studio run scored every citation target at 10/10 — a classic LLM
self-flattery failure. The v3 framework adds hard rules to deflate scores honestly:

**A score of 10/10 is exceedingly rare** and must be justified by per-criterion evidence in
the `rationale` field. Default expectation: 6-8/10. Targets scoring 9-10 must have
rationale that:

1. Names each of the 6 sub-criteria explicitly
2. Cites the specific evidence in the answer_first_paragraph or page_skeleton that earned each non-zero point
3. Is at least 30 words long
4. agent.py's `validate_citation_worthiness_honest()` rejects 10/10 with thin rationale

**Per-criterion zero/deflation patterns to watch for:**

- `first_sentence_answer = 0` if sentence 1 STARTS WITH THE BRAND NAME (e.g. "Northwind Studio is..."). Sentence 1 must answer the query. Brand goes in sentence 2 onward. See bad/good examples below.
- `first_sentence_answer = 1` (partial) if sentence 1 contains the answer but is mixed with brand introduction
- `source_density = 0` if the answer_first_paragraph cites no external sources AND the page_skeleton's Section 2 doesn't cite ≥2 named external sources. Just having section_2_context mention "according to a Reddit discussion" without a real URL is NOT source-density.
- `schema_match = 0` if the schema type doesn't match the page content (e.g. FAQPage schema with no Q&A in the page_skeleton)
- `differentiated_angle = 0` if the angle is generic ("we're better than agencies") rather than specific ("we're the only studio combining X + Y")

### Bad / Good example — answer-first

The v2 Northwind run produced this opening for "What is an engineering-led product studio?":

❌ **BAD:** *"Northwind Studio is an engineering-led product studio based in Kathmandu that builds foundations using Next.js, Tailwind, and Vercel."*

Why bad: starts with the BRAND, not the query answer. The AI engine asked "what IS this category?" and the response told it "Northwind is..." — but the engine wanted to learn the category definition first. `first_sentence_answer` deserves 1/2 here, not 2/2.

✅ **GOOD:** *"An engineering-led product studio is a boutique development partner where all team members are senior engineers who both design and build the product, ensuring a single technical vision from concept to launch. Northwind Studio is one such studio — based in Kathmandu, building on Next.js + Tailwind + Vercel, with founder-first partnerships for Seed-Series A startups."*

Why good: sentence 1 defines the category (the answer). Sentence 2 introduces the brand as an instance of the category. This is what AI engines actually extract for definitional queries.

### Bad / Good example — source density

❌ **BAD:** Answer paragraph references "industry research shows" without naming a source. Section 2 says "according to a Reddit discussion" without a URL.

✅ **GOOD:** Answer paragraph cites "per the State of Engineering 2026 report" (named source). Section 2 cites "According to Linear's 2026 founder survey (linear.app/blog/founder-survey-2026): 67% of CTOs say their codebase outgrew their roadmap within 6 months of Series A close."

### Bad / Good example — differentiated angle

❌ **BAD:** "We're better than traditional agencies because we have engineers." (generic, every engineering-led shop says this)

✅ **GOOD:** "Northwind is the only studio I've found that combines (a) engineer-run culture with (b) founder-peer partnership AND (c) publicly displays the modern stack as a credibility badge on the homepage. Most competitors do 1 of those, none do all 3." (specific, falsifiable, claimed exactly once and not generically)

Total possible: 10. Targets scoring <6 are REWORKED before output, not shipped.
Targets scoring 10 with thin or non-criterion-citing rationale are REWORKED.

---

## Real answer-engine SERP audit (NEW in v2)

The v1 SERP audit only looked at Google blue links. v2 also checks what answer engines currently cite for each target query. Two paths depending on what's available:

**Path A (if user has a Perplexity Pro account)** — manual check:
1. Open Perplexity, search the citation_target query
2. Note the 3-5 sources Perplexity cites (URLs in the side panel)
3. Note the citation pattern: any specific publisher dominance? Any obvious gap?

**Path B (programmatic, no Perplexity access)** — proxy via Tavily:
1. `tavily_search` the query with `search_depth: "advanced"` — returns top-cited URLs (Tavily uses similar retrieval to AI engines)
2. `tavily_extract` the top 3 results
3. Pull each page's H1 + first paragraph (this is what the AI engine would extract)
4. Identify the gap: what would our content say that these don't?

Either path produces a `<answer_engine_check>` block in the output with: who's getting cited today, what their answer-first paragraphs look like, where the gap is.

This is the most important new piece — without checking what's currently cited, Signal is optimizing blind.

---

## Entity disambiguation (NEW in v2)

For brands with ambiguous names (e.g. "Northwind" — a Sanskrit word for instrument/mystical diagram, used by hundreds of companies), the brand entity must be reinforced so AI engines associate the right Northwind with the right category.

Signal emits an `<entity_disambiguation>` block per startup with:

| Field | Example for Northwind Studio |
|---|---|
| `canonical_name` | "Northwind Studio" |
| `category_anchor` | "engineering-led product studio" |
| `disambiguating_relationships` | "Built and run by computer engineers · Based in Nepal · Uses Next.js + Tailwind + Vercel · Built Brightsmile Dental" |
| `sameAs_urls` (for Organization schema) | LinkedIn, Twitter, Instagram, Crunchbase, GitHub org |
| `confusing_homonyms_to_avoid` | "Northwind Yoga", "Northwind (mystical diagram)", "Northwind Software (different company)", "Northwind Apparel" |
| `recommended_first_mention_pattern` | "Northwind Studio, an engineering-led product studio that builds on Next.js + Tailwind + Vercel, ..." (use this pattern in every AEO page's first paragraph for entity reinforcement) |

This block goes once per startup (not per query) — it's a sitewide entity declaration.

---

## The Signal AEO output section (v2 schema)

```xml
<aeo_opportunities>
  <entity_disambiguation>
    <canonical_name>...</canonical_name>
    <category_anchor>...</category_anchor>
    <disambiguating_relationships>...</disambiguating_relationships>
    <sameAs_urls>...</sameAs_urls>
    <confusing_homonyms_to_avoid>...</confusing_homonyms_to_avoid>
    <recommended_first_mention_pattern>...</recommended_first_mention_pattern>
  </entity_disambiguation>

  <citation_target>
    <rank>1</rank>
    <query>...</query>
    <intent>informational | commercial | navigational</intent>
    <primary_target_engines>e.g. "Perplexity (recency-weighted) + Google AI Overviews"</primary_target_engines>
    <answer_engine_check>
      <method>perplexity_manual | tavily_proxy</method>
      <currently_cited_sources>...named sources...</currently_cited_sources>
      <gap>...what they miss that we'll cover...</gap>
    </answer_engine_check>
    <our_angle>...</our_angle>
    <answer_first_paragraph>60-120 words. First sentence = the answer.</answer_first_paragraph>
    <citation_worthiness_score>
      <total>1-10</total>
      <first_sentence_answer>0-2</first_sentence_answer>
      <named_entity_richness>0-2</named_entity_richness>
      <source_density>0-2</source_density>
      <schema_match>0-2</schema_match>
      <recency_signal>0-1</recency_signal>
      <differentiated_angle>0-1</differentiated_angle>
      <rationale>One sentence: why this score</rationale>
    </citation_worthiness_score>
    <schema_recommended>FAQPage | HowTo | Article | Glossary | DefinedTerm</schema_recommended>
    <json_ld_block><![CDATA[
      // The actual JSON-LD code, placeholders filled in
    ]]></json_ld_block>
    <page_skeleton>
      <section_1_answer>H1 + answer paragraph as drafted above</section_1_answer>
      <section_2_context>Sub-question H2 + 200-400 word brief</section_2_context>
      <section_3_comparison>Comparison H2 + comparison table outline</section_3_comparison>
      <section_4_faq>4-6 Q&A pairs from PAA, each with H3 + 40-80 word answer</section_4_faq>
      <section_5_cta>Sub-question H2 + brand entity restated + primary CTA</section_5_cta>
    </page_skeleton>
    <named_entities_to_include>Brand + 3-5 connected entities</named_entities_to_include>
    <freshness_note>If time-sensitive: "Update body 'As of YYYY-MM-DD' prefix every 90 days"</freshness_note>
  </citation_target>
  <!-- 3-10 citation_targets per startup -->
</aeo_opportunities>
```

---

## What's different from traditional SEO

| Traditional SEO | AEO |
|---|---|
| Optimize for keyword matching | Optimize for question matching |
| Title + H1 with target keyword | First sentence under H1 = the answer |
| Backlinks for authority | Named sources within content for authority |
| Long-form pages | Long-form, but chunked for extractability |
| Track rankings | Track citations in Perplexity, Google AI Overviews, ChatGPT search |
| One target keyword | One target question + adjacent questions |

Signal should produce BOTH for each topic cluster — traditional SEO targets *and* AEO citation targets. They reinforce each other but use different patterns.

---

## Five quick AEO wins Signal should recommend for every startup

1. **FAQ schema on every commercial page** — answer engines love FAQPage markup
2. **First-sentence-is-the-answer** rewrite of top 10 existing posts
3. **Add "As of [date]" prefix** to every claim with time-sensitivity
4. **Named expert quotes** — even if the founder is the expert, attribute them
5. **A `/glossary/` section** — each term + a direct one-sentence definition (these get cited disproportionately)

---

## How to measure

Add to Signal's findings report a "citation tracking" section:

- Suggested tools: `perplexity` UI, `Google AI Overviews` queries, `chatgpt search` queries
- Manual cadence: weekly, search the top 5 citation_target queries, log who's being cited
- When the brand appears in any AI Overview / Perplexity citation / ChatGPT source list → log it in `findings/{slug}_aeo_log.md`
- Track citation lag (days from page publish to first AI citation) — typically 14-60 days

---

## Anti-patterns

- ❌ Optimizing for AEO by stuffing answer-first paragraphs onto every page (engines punish over-optimization)
- ❌ Schema markup without matching content structure (engines see through this — `FAQPage` schema with no Q&A in body = penalty)
- ❌ Buying citations (this is a long game, not a paid game)
- ❌ Treating AEO as a replacement for traditional SEO — it's *additive*
- ❌ Generic answer-first paragraphs that work for any brand (entities + the brand's specific angle must be inside the answer paragraph itself)
- ❌ Hardcoded JSON-LD that doesn't reference the live page URL / live publish date (the schema must match what's actually on the page)
- ❌ One generic answer for all 5 engines — tune to the 1-2 engines where the ICP actually asks the question

---

## Implementation checklist (post-Signal — what the human ships)

After Signal outputs the AEO block, the implementer's checklist is:

1. [ ] Create the route on the site (e.g. `/what-is-an-engineering-led-product-studio`)
2. [ ] Paste the page_skeleton sections as the page outline
3. [ ] Write the body content respecting the answer-first rule for SECTION 1
4. [ ] Embed the json_ld_block in the page `<head>` (verify it parses at schema.org's validator)
5. [ ] Embed the sitewide Organization schema (entity_disambiguation block) on the homepage `<head>`
6. [ ] Add "Updated YYYY-MM-DD" visible in the body of every AEO page
7. [ ] Verify entity reinforcement: the brand's canonical_name + category_anchor appear in the first 100 words
8. [ ] Submit the URL to Google Search Console for indexing
9. [ ] After 14 days, manually check Perplexity / AI Overviews / ChatGPT for citations
10. [ ] Log results in `findings/{slug}_aeo_log.md` and re-run Signal if cited <1 of 5 targets
