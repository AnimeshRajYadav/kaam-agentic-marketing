# Marketing Department Multi-Agent System — Brief for Claude Chat

> **How to use this doc:** Paste the entire thing into a new Claude Chat conversation. Claude Chat reads it, understands what's already built, what's planned, and what rules every new agent must follow. Then asks Claude Chat for an opinion on which agent to build next and any architectural decisions to lock down before starting. Claude Chat advises; the actual implementation happens back in Claude Code.

---

## 1. The vision in one paragraph

I'm building a **Marketing Department as a multi-agent system**. The architecture is one **Main Agent** (orchestrator) at the top, and underneath it a team of **specialized sub-agents**, each owning one slice of marketing work. The first sub-agent — the **Brand Strategy Agent (codename: Lumen)** — is built, tested on three real startups, and producing usable strategy reports. Five more sub-agents are planned. I want help deciding **which one to build next**, in what order, and what architectural decisions to lock down before I start.

---

## 2. The full target architecture

```
                    ┌──────────────────────────┐
                    │   Main Marketing Agent   │
                    │      (orchestrator)      │
                    └────────────┬─────────────┘
                                 │
        ┌────────────┬───────────┼───────────┬────────────┬────────────┐
        ▼            ▼           ▼           ▼            ▼            ▼
   ┌─────────┐  ┌─────────┐  ┌────────┐  ┌────────┐  ┌────────┐  ┌─────────┐
   │  Lumen  │  │ Website │  │ Social │  │  SEO   │  │   Ad   │  │  Sales  │
   │  Brand  │  │  Copy   │  │  Media │  │   &    │  │Creative│  │Outreach │
   │Strategy │  │  Agent  │  │ Agent  │  │Content │  │ Agent  │  │  Agent  │
   │  Agent  │  │         │  │        │  │ Agent  │  │        │  │         │
   └────┬────┘  └────┬────┘  └───┬────┘  └───┬────┘  └───┬────┘  └────┬────┘
        │            │           │           │           │            │
        └────────────┴───────────┴───────────┴───────────┴────────────┘
                                 │
                          Shared memory store
                       (per-startup brand strategy
                        XML, downstream agents read it)
```

**Built so far:** Lumen (Brand Strategy Agent) ✅

**To build (in some order TBD):**
1. **Website Copywriting Agent** — turns positioning into hero, subhead, sections, CTAs.
2. **Social Media Content Agent** — turns voice + pillars into posts, captions, hashtags.
3. **SEO & Content Strategy Agent** — turns ICP + category into keyword clusters and content briefs.
4. **Ad Creative & Performance Agent** — turns pillars + proof into ad hooks and copy variants.
5. **Sales Outreach Agent** — turns ICP + triggers into outbound openers and value lines.
6. **Main Marketing Agent** — orchestrator that routes user intent across all sub-agents.

---

## 3. What's already built (the Brand Strategy Agent / Lumen)

Lumen is the foundation. Every other agent inherits its patterns.

### What it does

Takes a rough startup idea + competitor list + intake constraints, and outputs structured XML containing: positioning, ICP, messaging pillars, tone of voice, competitor deep-dive (with real scraped quotes), untapped market gaps, and a `<handoff>` section addressed to each downstream agent.

### How it works (end-to-end)

1. User invokes the agent in Claude Code by saying **`lets use lumen`**.
2. Claude Code asks ~3 rounds of multiple-choice questions (MCQs with "Other" for free text) to gather intake: startup name, stage, business model, primary goal, audience, competitors, tone, proof, words-to-avoid.
3. If competitors are vague/unknown, Claude Code does a **competitor discovery sub-flow**: uses Tavily MCP to search for candidates given the location/segment/reference brand, scrapes them, shows them back to the user via MCQ for confirmation.
4. Claude Code writes the intake to `examples/<slug>_intake.md`.
5. Claude Code runs `python agent.py --intake ...` which:
   - Auto-loads `.env` (no shell prep needed)
   - Calls Claude (via **OpenRouter free models** — currently `openai/gpt-oss-120b:free`)
   - The agent uses 5 tools: `tavily_search`, `tavily_extract`, `firecrawl_extract` (env-gated fallback), `memory_read`, `memory_write`
   - Produces a single `<brand_strategy>` XML payload per the canonical schema (see §5)
6. Output is saved to:
   - `memory/<slug>.json` (the persistent record, downstream agents read this)
   - `last_run.xml` (most recent run)
7. Claude Code generates a **human-readable findings report** at `findings/<slug>_<date>.md`.
8. Claude Code also **uploads the findings to a Notion database** ("Brand Strategy Findings") for browsable, organized viewing.
9. Claude Code appends a takeaway entry to `LEARNINGS.md` describing what worked, what was weak, and whether the agent itself was modified.

### Files in the project

```
brand_strategy_agent_starter/
├── CLAUDE.md                 ← auto-loaded by Claude Code; contains the
│                                interaction_protocol (trigger phrase + flow)
│                                and the agent identity definition
├── system_prompt.xml         ← the agent's runtime system prompt
├── output_schema.xml         ← canonical XML shape downstream agents parse
├── intake_template.md        ← reference for manual intakes
├── agent.py                  ← Python entrypoint, OpenRouter via OpenAI SDK
├── requirements.txt          ← openai + tavily-python
├── README.md                 ← setup + run instructions
├── LEARNINGS.md              ← running log of takeaways across all runs
├── .env                      ← gitignored; keys
├── .env.example              ← template
├── .gitignore
├── load_env.ps1              ← optional PS loader (agent.py auto-loads now)
├── examples/                 ← intake files per startup
│   ├── lumen_ai_intake.md
│   ├── chaalak_intake.md
│   └── embercoffee_intake.md
├── memory/                   ← persisted strategies (JSON, contains the XML)
│   ├── lumen-ai.json
│   ├── chaalak.json
│   └── embercoffee.json
├── findings/                 ← human-readable reports (markdown)
│   ├── chaalak_2026-05-25.md
│   └── embercoffee_2026-05-25.md
└── last_run.xml              ← most recent run, always overwritten
```

### Stack choices already locked in

| Layer | Choice | Why |
|---|---|---|
| **Model provider** | OpenRouter, free models | Anthropic billing was blocking. OpenRouter gives one key + many free models. |
| **Default model** | `openai/gpt-oss-120b:free` | Best tool-calling among free models tried. Free tier rate-limits but workable. Fallbacks listed in .env.example. |
| **SDK** | `openai` Python lib | OpenRouter is OpenAI-compatible, so the standard SDK works. |
| **Research** | Tavily Dev (free 1000/mo) | Search + extract + crawl + map all in one key. Used for both intake discovery and per-competitor scraping. |
| **Fallback scraper** | Firecrawl (free 500/mo) | Env-gated; only used if Tavily extract returns thin content. Stub returns helpful error if not configured. |
| **Memory** | Local JSON per startup, slugified filenames | Simple, version-controllable, swap to Supabase later if needed. |
| **Findings UI** | Notion database mirror | User wanted browsable organized view. Local .md still source of truth. |
| **Persistence of rules** | `CLAUDE.md` + `LEARNINGS.md` | Both auto-loaded by Claude Code every session in this folder. |

### The output contract — what every downstream agent reads

```xml
<brand_strategy>
  <meta>
    <startup_name>...</startup_name>
    <generated_on>YYYY-MM-DD</generated_on>
    <strategy_version>1</strategy_version>
  </meta>

  <summary>One paragraph. Who it's for, what it does, why different, why now.</summary>

  <icp>
    <segment>...</segment>
    <persona>...</persona>
    <job_to_be_done>...</job_to_be_done>
    <pains><pain>...</pain></pains>
    <triggers><trigger>...</trigger></triggers>
    <objections><objection>...</objection></objections>
    <buying_intent>...</buying_intent>
  </icp>

  <positioning>
    <category>...</category>
    <statement>...</statement>
    <what_it_is_not>...</what_it_is_not>
    <differentiators><differentiator>...</differentiator></differentiators>
  </positioning>

  <messaging_pillars>
    <pillar>
      <name>...</name>
      <message>...</message>
      <proof>...</proof>     <!-- external artifact OR "proof gap - need X" -->
    </pillar>
  </messaging_pillars>

  <tone_of_voice>
    <attributes>...</attributes>
    <do_words>...</do_words>
    <dont_words>...</dont_words>
    <sample_sentence>...</sample_sentence>   <!-- max 12 words -->
  </tone_of_voice>

  <competitor_deep_dive>
    <competitor>
      <name>...</name>
      <url>...</url>
      <source>intake|discovered</source>
      <their_hero>...</their_hero>           <!-- quoted from tavily_extract -->
      <their_subhead>...</their_subhead>
      <their_category>...</their_category>
      <their_pricing>...</their_pricing>
      <their_value_props>...</their_value_props>
      <their_proof>...</their_proof>
      <weakness_or_gap>...(hypothesis)</weakness_or_gap>  <!-- cite or label -->
      <our_opening>...</our_opening>
    </competitor>
  </competitor_deep_dive>

  <market_gaps>
    <gap>
      <opportunity>Concrete — not "better UX"</opportunity>
      <evidence>Which competitors were checked</evidence>
      <why_it_matters>How it connects to ICP pain</why_it_matters>
      <how_to_claim_it>One concrete action</how_to_claim_it>
    </gap>
  </market_gaps>

  <handoff>
    <for_agent name="Website Copywriting Agent">
      Hero, subhead, 3 section themes, primary + secondary CTA.
    </for_agent>
    <for_agent name="Social Media Content Agent">
      Top 3 angles, voice rules, hashtag direction.
    </for_agent>
    <for_agent name="SEO & Content Strategy Agent">
      Topic clusters, primary keywords, content pillars.
    </for_agent>
    <for_agent name="Ad Creative & Performance Agent">
      Pain-led hook, outcome-led hook, social-proof hook.
    </for_agent>
    <for_agent name="Sales Outreach Agent">
      Trigger events, opener, value line, soft CTA.
    </for_agent>
  </handoff>

  <assumptions>
    <assumption>Each guess made because intake was thin or research returned partial.</assumption>
  </assumptions>
</brand_strategy>
```

**Critical insight: the `<handoff>` section IS the contract.** Each downstream agent reads ONLY the block addressed to it, plus shared sections it needs (ICP, tone). This means each new agent has a small, well-defined input.

---

## 4. Baseline rules every new agent must follow

These are the patterns we keep across all six future agents. **Do not invent new conventions — inherit these.**

### 4.1 Project layout

Each agent lives in its own folder, sibling to `brand_strategy_agent_starter/`. Same internal layout:

```
<agent_name>_starter/
├── CLAUDE.md              ← interaction protocol + agent identity
├── system_prompt.xml      ← runtime prompt
├── output_schema.xml      ← XML output shape
├── agent.py               ← Python entrypoint, same skeleton as Lumen
├── requirements.txt
├── README.md
├── LEARNINGS.md
├── .env, .env.example, .gitignore
├── examples/              ← per-startup inputs (often pulled from memory/)
├── memory/                ← per-startup outputs
├── findings/              ← human-readable reports
└── last_run.xml
```

> **Open question for Claude Chat:** Should these be **separate sibling folders** (loose coupling, each agent self-contained) or a **monorepo** with a shared `core/` library (DRY, easier updates)? Each has trade-offs. Lean toward separate sibling folders for now — but advise.

### 4.2 Model layer (don't change)

- Provider: **OpenRouter**, free tier.
- SDK: **`openai`** library pointed at `https://openrouter.ai/api/v1`.
- Default model env var: **`OPENROUTER_MODEL=openai/gpt-oss-120b:free`** (configurable per agent).
- Same retry-on-429 logic, same UTF-8 stdout fix, same code-fence stripping helper from `agent.py`.

### 4.3 Required tools per agent

Every agent has at minimum:

| Tool | Purpose |
|---|---|
| `tavily_search` | Research the category, audience, trends. |
| `tavily_extract` | Read competitor or reference URLs. |
| `firecrawl_extract` | Fallback for JS-heavy sites. Env-gated. |
| `memory_read` | Read THIS agent's prior runs for the startup. |
| `memory_write` | Persist THIS agent's output. |
| **`upstream_strategy_read`** | **NEW — read the brand_strategy.json from the upstream Lumen agent's memory.** This is the shared contract. Each new agent needs read access to `../brand_strategy_agent_starter/memory/<slug>.json`. |

Beyond those, each agent may add domain-specific tools (e.g., the Ad agent might need a "preview ad" tool eventually, the SEO agent might want a keyword volume API).

### 4.3b Schema must be embedded in the prompt, never referenced

**Rule discovered the hard way on Scribe's first run:** if `output_schema.xml` is a separate file and the system prompt only *refers* to it ("matching the schema in output_schema.xml"), free open-weight models will ignore the schema entirely and improvise their own structure. Scribe's first run was missing 7 of 9 required top-level elements.

**The fix is one of two patterns — pick one, use it consistently across all agents:**

- **Pattern A (Lumen):** Inline the full output shape inside `system_prompt.xml`'s `<output_contract>` block. The schema is part of the prompt the model already reads.
- **Pattern B (Scribe, post-patch):** Keep `output_schema.xml` as a separate file, but `agent.py` loads it at runtime and injects it into the user message under an `<output_schema_to_match>` tag.

Both patterns work. **What does NOT work: referring to the file without loading it.** The model can't read files. If it can't see the schema, it won't follow it.

**Also required: a runtime schema validator in `agent.py`.** After the agent loop returns the final XML, check that every required top-level element from the schema is present. Print warnings if any are missing. Save anyway so the user can inspect — but never let a schema-broken output reach downstream agents silently.

### 4.4 Output discipline (the universal quality bar)

- **XML output, structured.** Every agent's final output must be a well-formed XML block parseable by the next agent.
- **Sample sentence ≤ 12 words** (where the agent produces example copy).
- **Proof must be external artifact** — customer quote, metric, screenshot, named logo, third-party review, public benchmark. Internal product logic ≠ proof. If no proof exists, write `"proof gap — need [specific artifact]"`.
- **No fabricated metrics.** Every number (dollar, %, duration, count, multiplier) must come from upstream sources or intake. If unknown, use qualitative language ("longer", "faster") or omit. **This is the rule that's slipped twice already** — enforce hardest.
- **Semantic word-avoid.** If a word is banned (e.g., "AI-powered"), avoid its synonyms too (AI-driven, AI-guided, AI-led, AI-native). Treat avoid lists semantically, not as string matches.
- **Competitor claims sourced OR labeled `(hypothesis)`.** Never both unsourced and uncaveated.
- **`<assumptions>` block.** Every output ends with named assumptions if anything was guessed.

### 4.5 Universal user-message scaffolding

The `agent.py` user message always includes a `<must_pass_before_output>` checklist that the model verifies before finalizing. This is in addition to the system prompt. Free models follow user-message checks better than nested system-prompt rules — keep doing both.

### 4.6 Persistence layer

- **Local file as source of truth** for everything.
- **Notion mirror** of all human-readable reports (findings .md) in the same database: `Brand Strategy Findings` at `<your-notion-parent-page-url>`. Either expand this database to hold all agents' findings, or create one Notion database per agent. **Open question for Claude Chat.**
- **LEARNINGS.md** per agent. After every run, append takeaways. Modify the agent only when the same flaw appears in 2+ runs across different inputs, OR when critical, OR when user explicitly requests.

### 4.7 Interaction protocol (the trigger phrase)

Each agent has a unique trigger phrase, documented in its own `CLAUDE.md`:

| Agent | Proposed trigger | Note |
|---|---|---|
| Brand Strategy | `lets use lumen` | ✅ built |
| Website Copy | `lets use scribe` or `lets use copy` | TBD — name TBD |
| Social Media | `lets use buzz` or `lets use social` | TBD |
| SEO & Content | `lets use signal` or `lets use seo` | TBD |
| Ad Creative | `lets use spark` or `lets use ads` | TBD |
| Sales Outreach | `lets use reach` or `lets use outreach` | TBD |
| Main Orchestrator | `lets use marketing` or `lets run a campaign` | TBD |

When the trigger fires, Claude Code: (1) checks the upstream agent's memory for prior strategy on the startup, (2) does MCQ intake for anything missing, (3) runs the agent, (4) saves local files + Notion, (5) logs to LEARNINGS.md.

### 4.8 The "lets use lumen" interaction protocol structure (template)

Each agent's CLAUDE.md has an `<interaction_protocol>` block with this shape:

```xml
<interaction_protocol>
  <trigger phrase="lets use <name>" case_insensitive="true">
    <description>...</description>

    <flow>
      <step n="0">Read upstream agent's memory file for the startup.
                  If missing, instruct user to run Lumen first.</step>
      <step n="1">MCQ intake for anything not derivable from upstream.</step>
      <step n="2">[Agent-specific] Research / scraping / drafting steps.</step>
      <step n="3">Build the agent's input file.</step>
      <step n="4">Run agent.py.</step>
      <step n="5">Parse output XML.</step>
      <step n="6">Generate findings/<slug>_<date>.md.</step>
      <step n="6b">Upload findings to Notion (same database or per-agent).</step>
      <step n="7">Report file paths + Notion URL + what's next.</step>
    </flow>

    <constraints>
      <constraint>MCQ flow, never "fill this template".</constraint>
      <constraint>Max 4 questions per AskUserQuestion call, max 4 options each.</constraint>
      <constraint>"Other" is always implicit for free-text answers.</constraint>
      <constraint>Save findings in findings/ folder.</constraint>
    </constraints>
  </trigger>

  <post_session_learning_protocol>
    <!-- Same as Lumen's: read LEARNINGS.md at session start, log at end,
         modify agent only per the 3 criteria. -->
  </post_session_learning_protocol>
</interaction_protocol>
```

### 4.9 The continuous-improvement loop

Same protocol as Lumen:

- **At session start:** read `LEARNINGS.md` to avoid re-discovering known patterns.
- **At run end:** append new entry with what worked / what was weak / action taken.
- **Modify the agent ONLY when:**
  - (A) The same flaw appeared in 2+ runs (pattern), OR
  - (B) Critical (fabricated data, broken output, security leak), OR
  - (C) User explicitly flagged it.
- **Never silently modify.** Always tell the user what changed, where, why.

---

## 5. Per-agent notes (what each future agent does and needs)

### 5.1 Website Copywriting Agent

**Input:** `<brand_strategy>` → focus on `<positioning>`, `<tone_of_voice>`, `<handoff for_agent="Website Copywriting Agent">`.

**Output:** Full landing-page copy — hero, subhead, value props section, social proof section, FAQ, CTA copy, meta description, OG tags. Probably 5–10 sections of structured copy, each with rationale.

**Tools needed:** Standard 6 + maybe `screenshot_competitor_landing(url)` for visual reference. Could also benefit from `analyze_existing_site(url)` if the startup already has a draft.

**Hard parts:**
- Copy quality is subjective — needs strong tone alignment with brand strategy's tone block.
- Conversion-focused vs. brand-focused trade-off.
- The 12-word sample sentence rule needs careful handling — most hero lines are 6–10 words, fine.

**Why it's the natural next agent:** It directly consumes Lumen's output. Closest downstream. Highest immediate user value (working website copy).

---

### 5.2 SEO & Content Strategy Agent

**Input:** `<brand_strategy>` → focus on `<icp>`, `<positioning>.category`, `<handoff for_agent="SEO & Content Strategy Agent">`.

**Output:** Topic clusters, primary keywords with intent classification, content pillar definitions, 30-day content calendar, internal linking suggestions.

**Tools needed:** Standard 6 + likely a **keyword volume API** (Google Keyword Planner via OAuth is gnarly; alternatives: DataForSEO, SerpAPI, free tools like Keyword Surfer). Could start with Tavily-only (no real volume data) and add keyword API later.

**Hard parts:**
- Real keyword volume data is paid territory.
- SEO advice ages fast — needs fresh Tavily research per run.

**Why it might be early:** Outputs feed Website Copy (which keywords to lean on), Social (which hashtags + topics), and Ads (which terms to bid on).

---

### 5.3 Social Media Content Agent

**Input:** `<brand_strategy>` → `<icp>`, `<tone_of_voice>`, `<handoff for_agent="Social Media Content Agent">`. Also consumes SEO output if available.

**Output:** Per-platform content calendar (Instagram, X/Twitter, LinkedIn, TikTok), draft posts, hashtag sets, posting time recommendations, content series ideas.

**Tools needed:** Standard 6 + maybe platform-specific research (Twitter API for trending topics — paid; or just Tavily on "trending in <category> 2026"). Could integrate Canva MCP later for visual mockups.

**Hard parts:**
- Per-platform tone differences (LinkedIn ≠ TikTok).
- Trend timing — what's hot today is dead in 2 weeks.

---

### 5.4 Ad Creative & Performance Agent

**Input:** `<brand_strategy>` → `<messaging_pillars>`, `<handoff for_agent="Ad Creative & Performance Agent">`, `<positioning>`.

**Output:** Ad copy variants per platform (Meta, Google, LinkedIn), 3–5 headline/body combinations per pillar, audience targeting parameters, A/B test plan.

**Tools needed:** Standard 6. Could plug in a "preview generator" later (using image-generation MCPs visible in the workspace).

**Hard parts:**
- **This is the agent most likely to fabricate metrics** (we've seen this pattern twice with Lumen). Triple-down on the no-fabricated-numbers rule.
- Platform-specific format constraints (Meta hooks ≠ Google search ads).

---

### 5.5 Sales Outreach Agent

**Input:** `<brand_strategy>` → `<icp>.triggers`, `<icp>.persona`, `<handoff for_agent="Sales Outreach Agent">`.

**Output:** Cold email sequences (3–5 touchpoints), LinkedIn message templates, voicemail scripts, objection-handling cheatsheets, trigger-event monitoring suggestions.

**Tools needed:** Standard 6. Eventually could integrate a CRM (HubSpot MCP available — but only matters when the startup HAS deals/leads, so this is later-stage).

**Hard parts:**
- Personalization at scale: templates need to feel personal, not generic.
- Compliance: CAN-SPAM, GDPR, opt-out requirements.

---

### 5.6 Main Marketing Agent (orchestrator)

**Input:** Free-form user intent ("launch a campaign for X", "write me a tweet about Y", "audit my marketing").

**Output:** Routes to the right sub-agent(s), aggregates their outputs, may chain them (Lumen → Website → Ads in one shot).

**Tools needed:** A routing layer (could be prompt-engineered, could use function-calling to pick which sub-agent to invoke). Access to all sub-agents' memory.

**Hard parts:**
- **This MUST be built last** — it depends on all sub-agents existing.
- The routing logic is the whole product. Get this wrong and the orchestrator becomes friction.

---

## 6. Open architectural decisions before building any more agents

These need answers before Claude Chat recommends a build order:

1. **Folder structure — monorepo vs. siblings?**
   - Sibling folders: each agent self-contained, easy to share independently, more duplication.
   - Monorepo with `core/` shared lib: DRY (one place to fix retry logic, .env loader, etc.), but coupling.
   - Lean: sibling folders for now, lift shared code into a `marketing_agents_core/` package only after the second agent is built and patterns crystallize.

2. **Cross-agent memory access — how does the Website agent read Lumen's output?**
   - Option A: Each agent reads files directly from `../brand_strategy_agent_starter/memory/<slug>.json`. Simple, brittle if paths change.
   - Option B: A small shared registry file (e.g., `marketing_agents_registry.json` at the parent folder level) that maps slug → which agents have run on it → where their outputs live.
   - Option C: Move all memory to a shared SQLite or Supabase DB. Overkill for now, but inevitable at scale.

3. **Notion structure — one database for all agents, or one per agent?**
   - One database `Marketing Findings` with a column "Agent" (Lumen / Website / Social / etc.). Easy cross-startup browsing.
   - One database per agent. Cleaner schemas (Website findings have different fields than Social), more clicks to navigate.

4. **Trigger phrases — single namespace ("lets use lumen", "lets use scribe") or hierarchical ("lets use marketing > scribe")?**
   - Flat namespace is simpler.
   - Hierarchical maps cleanly to the org-chart architecture.

5. **Build order — what should come next?**
   - Naïve "follow the funnel" order: Brand → Website → SEO → Social → Ads → Outreach → Orchestrator.
   - "Maximum reuse" order: build SEO right after Brand because SEO output feeds Website, Social, and Ads.
   - "User value" order: build whatever the user most often needs daily.
   - "Easy-to-test" order: build the agents whose outputs are easiest to validate first (probably Website Copy — you can read it and know if it's good).

6. **Should the Main Agent be built as an orchestrator from day one (even with only Lumen wired) or only after 3+ sub-agents exist?**

---

## 7. What I'm asking Claude Chat to do

Read sections 1–6 carefully. Then answer:

**A. Recommended build order.** Given the dependencies, expected user value, and effort, what's the right sequence for the next 5 agents + the orchestrator? Why?

**B. The 6 open architectural decisions in section 6.** For each, recommend an answer with a short rationale. Don't hedge — pick one.

**C. Naming.** Suggest codenames for the 5 remaining sub-agents in the same spirit as "Lumen" (short, memorable, vaguely thematic). Currently leaning toward Scribe / Buzz / Signal / Spark / Reach but open.

**D. The biggest risk you see.** Across the whole plan, what's the one thing most likely to go sideways?

**E. Anything I haven't thought of.** What's missing from this brief that an experienced multi-agent architect would flag?

---

## 8. Reference — the rules I've already learned the hard way

These are condensed from `LEARNINGS.md`. Carry forward into every new agent:

1. **Free open-weight models follow output examples better than nested rules.** Put critical constraints in the user message as a `must_pass_before_output` checklist, not buried in `<operating_rules>`.

2. **Fabricated numbers are the #1 failure mode.** It happened with Lumen ("$5k more MRR" invented) AND Ember CoffeeFilterCoffee ("stays cool for 30 minutes" invented). The Ad Creative Agent is at highest risk — guard fiercely.

3. **Semantic word-avoid is hard.** Models route around literal banned words by using close synonyms ("AI-powered" → "AI-driven"). A deterministic post-processor (regex) is more reliable than another prompt rule once we have 2+ failures.

4. **Real scraping beats search snippets.** Models hallucinate competitor weaknesses from snippets. `tavily_extract` per competitor URL is required, not optional.

5. **OpenRouter free models rate-limit upstream (429s).** Retry-with-backoff in the agent code is required. Multiple model fallbacks documented in .env.example.

6. **Windows console can't print Unicode by default.** Use `python -X utf8` mode or `sys.stdout.reconfigure(encoding='utf-8')`. The agent already does this; new agents must too.

7. **Models forget to call `memory_write`.** Fallback save in `main()` after the agent loop — never trust the model to save its own output.

8. **Models wrap output in markdown fences (```xml ... ```).** Use a `strip_code_fences()` helper before saving.

9. **MCQ flow > template fill.** The user explicitly hated being asked to fill a markdown template. AskUserQuestion with MCQs (and implicit "Other") is the path.

10. **Continuous improvement requires LEARNINGS.md being persistent and read at session start.** Otherwise we re-learn the same lessons.

---

## 8b. The build-time + post-run ritual (persistent across every agent)

Every time we build a new sub-agent (Buzz, Spark, Reach, Main, or any future agent), Claude Code must walk through this ritual. Every time we *run* an agent, the post-run loop runs too. Both are non-optional — this is what keeps the multi-agent system from drifting.

### Phase 1 — Build-time ritual (when a new agent is being scaffolded)

**Step 1: Read first, write second.** Before writing a single line of code, read in this order:
1. `<new_agent>/CLAUDE.md` — interaction protocol + identity
2. `<new_agent>/AGENT_SPEC.md` — the build spec
3. `<new_agent>/system_prompt.xml` — the runtime prompt
4. `<new_agent>/output_schema.xml` — required output shape
5. **Every prior agent's `agent.py`** — inherit proven patterns (Lumen → Scribe → Signal → ...)
6. **Every prior agent's `LEARNINGS.md`** — never re-discover known failures

**Step 2: Apply baseline rules from this brief.** Before writing code, confirm the plan respects:
- §4.2 stack (OpenRouter + `openai` SDK + `python-dotenv`)
- §4.3 required tools (the universal 6, plus any agent-specific additions)
- §4.3b schema embedding (load `output_schema.xml` and inject inline; never reference by filename only)
- §4.4 output discipline (no fabricated numbers, semantic word-avoid, proof = external artifact, etc.)
- §4.5 user-message must-pass checklist (free models follow this better than nested system-prompt rules)
- §4.6 persistence (local files = source of truth, Notion = mirror, LEARNINGS.md per agent)
- §4.7 unique trigger phrase documented in CLAUDE.md
- §4.9 continuous-improvement loop in CLAUDE.md `<post_session_learning_protocol>`

**Also carry forward these specific cross-agent bug fixes:**
- ASCII-only HTTP header values (em-dash crash, Scribe 2026-05-25)
- UTF-8 stdout reconfigure (Windows cp1252)
- `strip_code_fences()` before save (models wrap output in ```xml fences)
- Multi-model fallback with exponential backoff on 429s
- Fallback save in `main()` (models forget `memory_write`)

**Step 3: Build.** Write the files specified in AGENT_SPEC §1-6 (agent.py, requirements.txt, .env.example, README.md, LEARNINGS.md, .gitignore + .gitkeep folders). Do not invent structure absent from the spec. Inherit, don't reinvent.

**Step 4: Verify.** Run the AGENT_SPEC §7 post-build checklist programmatically. Then run a holistic cross-agent check confirming:
- All required files + folders present
- `agent.py --help` works cold
- Every tool dispatches correctly
- Upstream paths resolve to prior agents' memory folders
- ASCII-only HTTP headers at the actual transmission point (not banned in docstrings/comments)
- Schema validator (`validate_schema_compliance`) and any agent-specific validators (e.g., `validate_no_fabricated_volumes` for Signal) are wired into `main()`
- No stray scratch files

All must pass. If a "FAIL" is actually a verification-script false positive, prove it via direct introspection (`python -c "import agent; print(...)"`) and document.

**Step 5: Document the build.** Append a "Build complete — {date}" entry to the new agent's `LEARNINGS.md` listing:
- Baseline rules applied (with explicit reference to the brief sections)
- Cross-agent fixes carried forward
- Any deviation from AGENT_SPEC and the reason
- Verification results

This is the agent's FIRST `LEARNINGS.md` entry. Run-time entries come later via the post-run ritual.

---

### Phase 2 — Post-run ritual (every time the agent runs on a startup)

After every run (yours, mine, anyone's), apply the protocol that's already wired into each agent's `CLAUDE.md` under `<post_session_learning_protocol>`. The summary:

**Step 1: Append a run entry to the agent's `LEARNINGS.md`** with:
- Date, startup slug, model used, any agent-specific mode flag (e.g. `keyword_volume_mode` for Signal)
- What worked well
- What was weak or needed retry
- Whether the agent was modified (Y/N + what + why)

**Step 2: Modify the agent ONLY if** one of these criteria is met:
- **A — Pattern:** The same flaw appeared in 2+ runs across different startups.
- **B — Critical:** The flaw is severe enough that the user might act on bad info, the XML is structurally broken, or there's a security/data-loss issue. Fix immediately.
- **C — Explicit:** The user flagged it directly.

**Step 3: Never silently modify.** Always tell the user:
- What changed
- Where (file + section)
- Why (which criterion above, with evidence)

**Step 4: If the lesson is cross-agent** (would benefit Buzz, Spark, Reach too), escalate it to this brief — add to §4 baseline rules or a relevant subsection. This is how Scribe's first-run schema-embedding bug became §4.3b.

**Step 5: Skip the modification if:**
- The issue is cosmetic (em-dash vs hyphen in copy, not in HTTP headers)
- One model produced a weaker output that a different model wouldn't
- The flaw is user-preference, not agent-quality — belongs in the user's intake constraints, not the agent's rules
- The "fix" is speculative — agents drift if you over-tune on instinct

---

### Phase 3 — When to update this brief itself

The brief is the source of truth for **cross-agent** rules. Update it when:
- A lesson from one agent's LEARNINGS.md applies to all agents (like the schema-embedding rule).
- A new sub-agent's existence changes the org chart (§2).
- A new baseline tool, plugin, or persistence layer becomes standard.
- A trigger-phrase namespace conflict appears.

Don't update the brief for one-agent-specific rules. Those stay in that agent's CLAUDE.md and LEARNINGS.md.

---

## 9. End — over to Claude Chat

Read all of the above. Give me your answers to section 7 (A through E). Be opinionated. I'd rather have a confident wrong answer to argue with than a hedged correct one.

When you're done, I'll bring your recommendations back to Claude Code and we'll build whatever you recommend next.
