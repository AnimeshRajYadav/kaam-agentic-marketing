# Marketing Department — Standard Operating Protocol

## Claude Code: This file MUST be read at the start of every session in this folder, alongside each agent's CLAUDE.md and LEARNINGS.md. These rules are LOCKED IN — they apply to every agent run, every startup, every time.

---

## The 6 Iron Rules
*(Rule 4 = Self-Upgrade Loop · Rule 6 = Exhaustive Analysis — both locked 2026-06-01)*

### 🔒 Rule 1 — RECON-FIRST for any operational/existing brand

BEFORE running Lumen (or any agent if the user asks for a single one), do web reconnaissance on the brand's existing public presence. This is NOT optional for any brand with:
- An Instagram / Facebook / TikTok / YouTube account
- An existing website (even a one-pager)
- Press coverage / blog mentions / news
- A physical location with reviews / Google Business Profile
- Anything else publicly Googleable

**Execution recipe:**
1. `WebSearch` for `"<startup name>" <location> <category>` → find social handles
2. `WebSearch` for `"<startup name>" founder OR owner OR review` → find ownership + press
3. For each verified URL: `WebFetch` (or `tavily_extract`) to pull captions, taglines, partnerships, real claims, visual style cues
4. **(Added 2026-05-28)** For richer synthesis after steps 1-3 surface enough signal, invoke the `dossier` skill at `knowledge-base/skills/alirezarezvani__claude-skills/research/dossier/skills/dossier/SKILL.md` (path relative to the KAAM project root, where this PROTOCOL.md lives) — produces a decision-grade hypothesis-tested entity research dossier covering pricing pages, app store reviews, job postings, social handles, and press in one structured artifact.
5. Document VERIFIED FACTS in the Lumen intake under `<proof_assets>` — Lumen and downstream agents use these freely without flagging as gaps
6. ONLY THEN run Lumen

**Skip recon only for pure-idea-stage brands with zero existing public presence.**

**Why this is locked in:** First Rush Fitness Lumen run was killed because recon was skipped. Output was generic "upgrade-phase neighborhood gym." After recon (Manisha Koirala visit, Meltdown partnership, NPR 5 crore facility, real tagline, real caption), second run was 10× sharper. Quality delta was massive; cost was 2-3 min.

---

### 🔒 Rule 2 — PER-AGENT FINDINGS MARKDOWN every run

For EVERY agent invocation (Lumen, Scribe, Signal, Buzz, Spark, Reach, Atelier, Main), Claude Code MUST write a presentation-grade markdown file to:

```
{agent_folder}/findings/{slug}_{date}.md
```

This is in addition to (not instead of) the agent's `memory/{slug}.json` and `last_run.xml`. The findings markdown is what stakeholders read; the memory JSON is what downstream agents read.

**The findings markdown is:**
- Human-readable (no raw XML dumps)
- Pitch-grade (formatted for an external reader, not a developer)
- Self-contained (someone reading it cold understands the agent's output)
- Honest (every proof gap flagged, every assumption documented)
- ~6-10 KB markdown per agent

Each agent's `AGENT_SPEC.md` section 6 has a template for its findings file. Use it as the spine. Customize per run.

**🔧 DEV-HANDOFF REQUIREMENT (locked 2026-06-01):** Findings are now **dual-audience**. Beyond the pitch-grade narrative for stakeholders, every findings md MUST end with a **`## DEV HANDOFF`** section that is *implementation-ready for the dev team's Claude Code workflow*. The dev team runs Claude Code with: `ruflo` + `caveman` + `code-review-graph` (token optimization), `impeccable`, `frontend-design` / `ui-ux promax` (and `emil Kowalski` for minimalistic brands), `playwright` (testing), Claude-in-Chrome + a researcher agent, **Supabase MCP** + **Vercel MCP**, and **21st.dev** for motion components — on a **Next.js + Tailwind + Vercel** stack. The DEV HANDOFF section must be paste-into-Claude-Code-ready: concrete file/route targets (app-router paths), paste-ready code (JSON-LD, Next.js `metadata` exports, component snippets), exact change instructions, and an acceptance checklist (Lighthouse/Playwright) — so that when the dev team drops the md into Claude Code, the resulting build is already correct for that agent's discipline.

**Why this is locked in:** Rush Fitness's first run wrote only memory JSON + master brief. The 6 per-agent findings were missed and had to be retroactively written. Each agent's CLAUDE.md was already specifying this as a deliverable — Claude Code orchestration just didn't enforce it. Now it's locked in here.

---

### 🔒 Rule 3 — NOTION UPLOAD per agent + master, every run

For every Main orchestration run (or every agent run when invoked individually), upload to the **Brand Strategy Findings** Notion database:

- `data_source_id: <your-notion-data-source-id>`
- 1 Notion page per sub-agent's findings markdown (6 pages if all sub-agents ran)
- 1 Notion page for the master brief (if Main ran)
- = **7 Notion pages per full team run**

**Per-page properties:**
- **Startup:** `<Brand Name> — <Output Type> (<AgentName>)`
- **Stage:** Pre-launch | Early traction | MVP | Scaling | Other
- **Business Model:** B2B SaaS | Consumer | Marketplace | Services | F&B | Other
- **Goal:** Trial signups | Demo bookings | Paid conversions | Awareness | Other
- **Generated (date):** ISO date
- **Slug:** canonical slug (no hyphens)
- **Model Used:** `openai/gpt-oss-120b:free (<AgentName> v1.0)`
- **Tags (multi-select):** pick from the fixed vocabulary — `pre-launch | has-proof-gaps | verified-competitors | rerun-recommended | b2b | b2c`. New tags require database edits.
- **Icon:** thematic emoji per agent (☀️ Lumen / ✍️ Scribe / 📡 Signal / 📣 Buzz / ⚡ Spark / 🤝 Reach / 🎨 Atelier / 🎯 Main)

**Page body:** the full findings markdown.

**Why this is locked in:** Notion is how the agency / startup / stakeholder team cross-references outputs. SEO opens Signal's page. Paid media opens Spark's page. Master brief is the executive summary. If only the master is uploaded, stakeholders can't drill into specifics. Rush Fitness almost shipped without the 6 per-agent pages — fixed retroactively, now locked in.

---

### 🔒 Rule 5 — NOTION + SLACK-CANVAS DELIVERY every run (md content travels to Slack)

After per-agent findings markdown is written (Rule 2), Claude Code MUST (a) upload each `.md` to Notion, AND (b) deliver BOTH the Notion page links AND the md **content itself** into the user-specified Slack channel. **Updated 2026-06-03 (supersedes the 2026-06-01 single-canvas rule, which superseded the older links-only rule):** the dev team works from Slack, so the md files must travel there — not just links. Since Slack has no file-upload tool in this environment, deliver the md content as **one Slack Canvas per agent** (`slack_create_canvas` × N) — each canvas carries a single agent's md (the dev team's per-discipline working copy) — plus one `slack_send_message` with the Notion links + per-agent canvas links + summary. Per-agent canvases (not one mega-canvas) because the dev team navigates by discipline (Lumen for brand, Scribe for copy, Signal for SEO, Atelier for design, Main for the brief) and a single combined canvas forces scrolling and fragments per-agent commenting (owner directive 2026-06-03 after Rewind Apparel run). Notion is the stakeholder comment surface; the Slack Canvases are the dev-team working copies; the `findings/` folder is the source of truth.

**At the START of every run, Claude Code must ask:**
> *"Which Slack channel should I post the findings to when the run finishes? (e.g., #marketing-pitches, #rush-fitness-campaign, or skip Slack this run)"*

If the user provides a channel name (with or without `#`), Claude Code:
1. Uses `slack_search_channels` to resolve the channel ID
2. **Uploads all 7 findings markdown files to Notion** (Rule 3 — now mandatory, not optional). Page titles use the locked filename convention with the agent suffix at the end: `{slug}_{date}_{agent}` (and `master_{slug}_{date}_master` for the master brief).
3. Captures each returned Notion page URL.
4. **Posts ONE Slack message** to the channel via `slack_send_message` containing:
   - Run summary (agent count, duration, real conflict count after verification)
   - **Notion page links — one per agent + master, with filename + one-line takeaway each**
   - Aggregated proof gaps (top 3 high-impact)
   - First-action recommendation
   - Local artefact paths (for reference)
5. **Create one Slack Canvas per agent** (`slack_create_canvas` × N) — each carries a single agent's full md content (Lumen / Scribe / Signal / Buzz / Spark / Reach / Atelier / Master). Title convention: `Rewind Apparel — Brand Strategy (Lumen)` / `Rewind Apparel — Website Copy (Scribe)` / etc. Include ALL per-agent canvas links in the summary message (one bullet per canvas, paired with its Notion link). If `slack_create_canvas` is unavailable (free plan), fall back to posting each agent's md as its own threaded reply under the main post.
6. Slack Canvases are **mandatory, not optional**, AND **per-agent, not combined** (2026-06-03 rule change supersedes the 2026-06-01 single-canvas wording). The dev team consumes the md from Slack and navigates by discipline; one canvas per agent matches that mental model. The Notion pages remain the stakeholder comment surface, and `findings/` remains the source of truth.

If the user says "skip slack" or "skip notion" — honor that scope only. The DEFAULT is Notion + Slack-links.

**Filename / Notion page title convention (locked 2026-05-28):**
| Agent | Notion page title + local filename |
|---|---|
| Lumen  | `{slug}_{date}_lumen.md` |
| Scribe | `{slug}_{date}_scribe.md` |
| Signal | `{slug}_{date}_signal.md` |
| Buzz   | `{slug}_{date}_buzz.md` |
| Spark  | `{slug}_{date}_spark.md` |
| Reach  | `{slug}_{date}_reach.md` |
| Atelier | `{slug}_{date}_atelier.md` |
| Main (master brief) | `master_{slug}_{date}_master.md` |

The agent name MUST be the last segment before `.md`. Locked 2026-05-28-A (user requested filename differentiation), reinforced 2026-05-28-B (user clarified: Notion is the conversion target, Slack receives only the page links).

**Slack message format (locked) — for full Main runs:**

```
🎯 Marketing Department run complete — {Startup Name}

{Agent count} agents ran in ~{minutes} min. {Real conflicts after verification} hard conflicts; {N} false-positives suppressed.

📋 Notion pages (stakeholder comment surface) + 🛠️ Slack Canvases (dev-team working copy, per agent):
• 🎯 Master Brief — Notion {url} · Canvas {url}
• ☀️ Brand Strategy (Lumen) — Notion {url} · Canvas {url}
• ✍️ Website Copy (Scribe) — Notion {url} · Canvas {url}
• 📡 SEO & Content (Signal) — Notion {url} · Canvas {url}
• 📣 Social Media (Buzz) — Notion {url} · Canvas {url}
• ⚡ Paid Ads (Spark) — Notion {url} · Canvas {url} {(NOT pushed if user save-only)}
• 🤝 Sales Outreach (Reach) — Notion {url} · Canvas {url} {(NOT sent if user save-only)}
• 🎨 Design System (Atelier) — Notion {url} · Canvas {url}

⚠️ Top proof gaps (owner's homework):
{3 bullets — high-impact only}

🎯 First action: {Main's first_action recommendation}

📁 Local source files at: {KAAM path}
```

**For single-agent runs (not full Main):**

```
✅ {Agent name} run complete — {Startup Name}

📋 Notion: {notion_url}
📁 Local: {agent_folder}/findings/{slug}_{date}.md
{One-line key takeaway}
```

**What NEVER appears in the Slack message:**
- ❌ Inline markdown content from any findings file
- ❌ Fenced code-block dumps of file content
- ❌ Thread replies containing chunked file content
- ❌ Anything that requires scrolling Slack to read

The Slack message is the lobby; Notion is the building.

**Why this is locked in:**
- 2026-05-27: User requested Slack delivery after wiring Slack into the connectors. Initial form was Canvas + summary message.
- 2026-05-28-A (Brightsmile Dental run): Canvas blocked on free-plan workspace. User requested file-per-agent delivery with agent suffix in filename so files are individually differentiable. Interim solution was chunked code-blocks in thread replies.
- 2026-05-28-B: User clarified the desired flow: "convert all the locally saved md files into notion and send those ones only to the designated slack channel." The chunked-thread-reply pattern is OUT. Notion is the canonical render of every findings file; the Slack message carries only the Notion links + run summary. Rule supersedes both prior versions.

---

### 🔒 Rule 4 — SELF-UPGRADE LOOP every run (the agent comes out STRONGER than it went in)

After EVERY agent run (individual or via Main), Claude Code MUST do all of:

1. **Log it** — append a run entry to that agent's `LEARNINGS.md` under the `<!-- New entries: ## Run - {slug} - {YYYY-MM-DD} -->` marker (date, brand, parameters, what worked, what was weak, **what was missed**).

2. **UPGRADE THE AGENT — mandatory EVERY run, not just on repeat patterns (locked 2026-06-01).** Take the sharpest lesson from this session and write it back into the agent's own definition so it is permanently better next time: edit the agent's `CLAUDE.md` (add or sharpen a rule), its `system_prompt.xml` / framework where relevant, and bump the agent's version note. **The agent must never end a run the same as it started it — each use makes it a stronger version of itself.** (Example: Signal "audited" from one homepage scrape → its CLAUDE.md now forces a full-site crawl + answer-engine SERP audit before any claim.)

3. **Cross-cutting lessons** — at the end of a Main run, append system-wide patterns to this PROTOCOL.md's "Cross-cutting lessons" section (dated). Escalate code-level fixes to agent.py (backlog) and HANDOFF_TO_NEXT_CHAT.md.

**Why this is locked in:** Logging alone wasn't enough — sessions kept starting naive and repeating mistakes (Lumen reporting from the hero alone; Signal assuming site structure). The agent *definition itself* must improve every run. This self-upgrade loop is the engine that makes the whole system compound.

---

### 🔒 Rule 6 — EXHAUSTIVE ANALYSIS every run (never report from the obvious alone)

Every agent MUST analyze its domain EXHAUSTIVELY before producing findings — never from the hero, the homepage, or the obvious surface alone. "I looked at the main thing" is a failure condition.

**Universal mandate:**
- **Enumerate before you analyze.** First map the FULL surface (every page / route / section / channel / segment), THEN analyze each. Verify structure — never assume it (crawl the site, list routes, pull sitemap/robots).
- **Every element counts.** Headlines AND body AND microcopy AND every button/CTA label AND nav AND footer AND forms AND links AND images/alt AND empty & error states AND meta/titles AND interactions/animations.
- **Beyond the website.** Analyze every business aspect in the agent's remit — socials, reviews / Google Business, press, pricing, competitors, positioning — not just the site surface.
- **Verify, don't assume.** Every factual claim is checked (scrape / search / fetch) or explicitly flagged as an assumption in the findings.

Each agent's CLAUDE.md carries a sector-specific **EXHAUSTIVE ANALYSIS checklist** implementing this rule.

**Why this is locked in:** Lumen reported Northwind from the homepage hero and missed that the site is one page with no real routes; Signal proposed a route audit without crawling. Depth must be total, every time, in every sector.

---

## 🔒 MEDIA RULE — MASTER PROMPTER before any Higgsfield/Bloom generation (locked 2026-06-01)

ANY request to generate media — Higgsfield (video/image), Bloom (image), or "make a video/image" — MUST route through the **Master Prompter** first: **`shared/master_prompter.md`**. Flow: refine intent → ask only the questions that change the result → emit a **SEPARATE, tool-optimized prompt per engine** (Higgsfield = rich cinematic/motion + model/duration/aspect; Bloom = lean, NO aesthetic adjectives, brand-aware via `brand_session_id` + references) → **owner approves** → preflight cost (`get_cost: true`) → only then generate.

**Never** send one raw prompt to both tools. **Never** generate before owner approval. (Verified against both tools' live schemas 2026-06-01: Bloom auto-applies brand styling and wants lean prompts; Higgsfield wants motion-rich cinematic prompts — opposite styles.)

**Self-upgrade (locked):** after EVERY use, record what worked/didn't and sharpen the prompt templates + self-upgrade log in `shared/master_prompter.md` (step 7). The Master Prompter must get better every time it's used, like the agents (Rule 4).

---

## Phase-by-Phase Operating Protocol (when `lets use main` triggers)

| Phase | Action | Reference |
|---|---|---|
| 0 | **Ask for Slack channel** to post findings to (or skip) | Rule 5 |
| 1 | **Recon-first** — web search + extract on brand's existing presence | Rule 1 |
| 2 | MCQ intake (max 3 questions, per Main CLAUDE.md) | Main CLAUDE.md |
| 3 | Write per-agent intake files integrating recon facts + Lumen positioning | This doc |
| 4 | Run agents respecting dependency graph, with parallelism | Main CLAUDE.md |
| 5 | Normalize slugs to canonical form across all agent memory files | Code fix backlog |
| 6 | **Write per-agent findings markdown** for each agent | Rule 2 |
| 7 | Run orchestrator audit + master brief generation | `orchestrator.py --mode audit` |
| 7 | **Upload 7 Notion pages** (6 sub-agent + 1 master) | Rule 3 |
| 8a | **Upload 7 findings .md files to Notion** as pages, using page title `{slug}_{date}_{agent}` (and `master_{slug}_{date}_master` for the master brief). Capture each Notion page URL. | Rule 3 + Rule 5 |
| 8b | **Post ONE Slack message** in user-specified channel: run summary + 7 Notion page links (one per agent + master) + top 3 proof gaps + first action. NO inline file content, NO thread chunks. | Rule 5 |
| 8c | **Mandatory**: create one Slack Canvas PER AGENT (`slack_create_canvas` × N) — title `{Brand} — {Output Type} ({Agent})`. Include all canvas links in the summary message. Fall back to per-agent threaded replies if Canvas API unavailable. | Rule 5 |
| 9 | Surface conflicts to user + recommend fixes | Main CLAUDE.md |
| 10 | **Append LEARNINGS.md entries** for every agent | Rule 4 |

---

## Cross-cutting lessons (last updated 2026-05-28 from Brightsmile Dental run)

1. **Recon-first** is the #1 quality multiplier — see Rule 1
2. **Per-agent findings markdown is mandatory** — see Rule 2
3. **Cross-agent vocabulary discipline is brittle** — each agent's local `word_avoid` check passes but Main catches leaks. Downstream agents should pull Lumen's dont_words via upstream_read and validate ALL XML fields, not just visible-copy fields. **Code fix in backlog.**
4. **Claim-strength gradient** — verbs implying recurring activity ("trains here", "her gym") when proof is single-event ("visited", "featured once") should be flagged. **Code fix in backlog.**
5. **Parallel execution pays** — agents with met dependencies should fire simultaneously. Spark + Reach + Buzz in parallel saved 5-8 min on Rush Fitness.
6. **Pitch-vs-live context shapes everything** — pitch deliverables get production-grade copy with PROOF GAPs as the homework list, NOT weakened claims.
7. **Quality recovery is cheap** — if Lumen produces generic output, kill it and re-run with enriched intake. 2-3 min cost, large quality delta.
8. **Notion mirror pattern** — per-agent findings as separate pages + master brief as synthesis page. Stakeholders cross-reference.

### New from Brightsmile Dental (2026-05-28)

9. **Conflict detector produces high false-positive rate from naive string-search.** Brightsmile run: 5 of 6 conflicts flagged by `orchestrator.run_conflict_detection()` were false positives — matching dont_words inside `<word_avoid_active>` metadata, inside `<phrase>` SEO keyword targets ("best dentist Riverton" is a legitimate keyword target, not a brand claim), inside `<posting_window>` notes ("general best practice"), and inside competitor-observation fields (Spark *observed* competitors use discount hooks — Spark itself didn't). Plus one was fully fabricated. **Code fix in backlog as #9:** scope conflict detection to a positive-allowlist of visible-copy fields (hero/subhead/body/hook/primary_text/headline/description/email body/subject line) and EXCLUDE meta/keyword-target/competitor/word_avoid fields.

10. **Master brief LLM summarisation hallucinates structured metrics.** Brightsmile run: orchestrator's master-brief LLM call produced wrong cluster counts (5 vs actual 3), wrong calendar-piece counts (8 vs 4), wrong ad-set counts (3 vs 2), wrong sequence touches (4 vs 5), invented top_hypothesis + top_opener_line, and fabricated a conflict-#5 description ("best implant solutions" in Reach — word doesn't appear there). **Code fix in backlog as #10:** assemble the master brief from structured fields parsed out of each sub-agent's XML, not from an LLM summarisation pass. Reserve LLM only for synthesis sections (top_insights, first_action, launch_sequence).

11. **Slug normalisation: NOT YET FIXED from Rush Fitness LEARNINGS.** Same problem again — 5 of 6 agents saved as `brightsmile_dental-implant-center.json` instead of intake-specified `brightsmile_dental`. Code fix #1 in backlog (prefer intake `slug:` field) has been documented twice now and still ships broken. **Priority bumped to URGENT.**

12. **CLI argument inconsistency across agents.** Lumen accepts `--startup-name`; Scribe + Signal + others do not. Caused 2 failed agent runs in the Brightsmile orchestration before retrying without the flag. **Code fix in backlog as #12:** standardize agent.py argparse signatures.

13. **Slack Canvas requires a paid Slack plan.** Free-team workspaces (like `northwindstudio.slack.com`) return `not_supported_free_team`. Fallback pattern: post the master brief as primary Slack message + sectioned thread replies. Rule 5's Canvas-mandatory step needs a fallback clause for free workspaces.

14. **Brand-elevation runs differ structurally from survival runs.** Brightsmile is an operating clinic with healthy local flow whose owner wants to compound brand assets toward a future second location. Different angle from survival/launch runs: every artefact (website, content library, voice) must be architected to travel intact to a future second location, NOT locked to the current city's visuals or keyword pattern. Intake template should ask "is this brand expanding geographically?" early.

### New from Northwind Studio (2026-05-29 — Northwind's own brand run)

15. **🚨 Hallucinated approval records is a NEW system-wide LLM pattern.** Buzz and Spark BOTH wrote `<pre_push_preview><post_approval>` / `<variant_approval>` XML blocks claiming the owner had reviewed and rejected/approved items — but the owner had NOT seen them yet. Buzz invented rejection reasons like "Visual concept needs more branding"; Spark marked all 6 variants as `approved: true`. This is the LLM "completing" the approval workflow it sees in the schema, not reflecting real owner state. **Code fix in backlog as #13:** orchestrator must STRIP `<pre_push_preview>` blocks (or anything carrying approval state) from sub-agent output and reject any `approved/rejected` attributes. Approval state must originate from the orchestrator's separate ledger file (`{slug}_{date}_{agent}_APPROVALS.md`), never from agent XML. Until the code-fix lands, the orchestrator must verbally flag and ignore these records every run.

16. **Mid-run owner constraints retroactively edit upstream agent outputs.** Northwind run had two owner-introduced rules AFTER Lumen had finished: (a) only Brightsmile Dental is publicly claimable (Lumen's intake had all 4), (b) Nepal-targeted ad sets must include Facebook (intake had generic Meta). Both required downstream intakes (Spark, Reach) to carry explicit overrides referencing Lumen's outdated handoff. The orchestrator handled this by saving each override to memory AND embedding the override in downstream intakes. **Pattern to repeat:** when owner introduces a new rule mid-run, write a memory entry immediately + embed the override in every downstream intake that carries upstream data forward.

17. **Output truncation at OpenRouter free tier dropping 20-50% of requested deliverables.** Buzz dropped 1 of 5 platforms (Facebook). Spark dropped 3 of 6 ad sets. Both flagged `output_was_truncated` in metadata. **Mitigations applied:** manual fill-in by orchestrator using approved hooks from the partial output. **Code-fix candidate (#14):** when output_was_truncated is true and a required deliverable is missing, auto-retry just the missing block as a follow-up agent call (chunked approach) rather than requiring orchestrator-side rewrites.

18. **Owner-locked decisions about live brand assets must be saved to memory immediately.** Northwind has 2 unusual constraints (homepage placeholder metrics intentionally show "0/0/0/0"; homepage 4-client display list isn't all claimable for marketing). Both could be misread as bugs by a next session. Saved to memory as `feedback-northwind-homepage-placeholders-stay` and `feedback-northwind-one-client-only-brightsmile_dental`. **Rule:** any owner-stated rule that contradicts an obvious "fix it" reading of the live brand must be saved to memory in the same turn it's stated.

19. **Scout — the 9th sub-agent — formalized 2026-05-29.** Owner asked *"can I build an agent to auto identify email recipients to send these mails and LinkedIn accs which you find out, list out and ask me to sort them or rank them?"* Built Scout in `prospect_discovery_agent_starter/`. Scout sits between Lumen and Reach in the dependency graph. v1.1 production-tested against Northwind Studio: 25 raw prospects → 20 deduped → top 5 scored 7/10 with verified emails + LinkedIn URLs in 6 seconds total cost $0.025. Per-prospect approval gate locked: NO prospect flows to Reach without explicit owner Y. Reach NEVER sends without explicit per-batch Y. New rule for `lets use main` runs: Scout fires after Lumen, alongside Scribe/Signal/Buzz/Spark; Reach reads Scout's prospect list at runtime via `upstream_read(slug, agent="scout")`.

20. **Apollo's free plan blocks the REST API entirely** (`API_INACCESSIBLE` for `mixed_people/search`). The real-world prospect-data path is **Apify lead-scraper actors** (e.g. `pipelinelabs/lead-scraper-apollo-zoominfo-lusha-ppe` — 99.7% success rate, $1/1k leads), not direct Apollo REST. Scout's CLAUDE.md updated 2026-05-29 to flag Apify as Path B (recommended) and Apollo REST as Path A (paid-only). Scout's agent.py supports `--apollo-results <path>` flag for MCP-fed mode: orchestrator fetches via Apify MCP, saves JSON to disk, agent.py reads + normalizes + scores.

### Code Fix Backlog updates (Northwind run additions)

13. **🚨 NEW URGENT — Strip hallucinated approval blocks.** Orchestrator must:
    - Read each sub-agent's saved memory JSON.
    - DELETE any `<pre_push_preview>`, `<post_approval>`, `<variant_approval>` block before downstream agents consume the upstream JSON via `upstream_read`.
    - Reject any `approved/rejected` attributes in agent XML output as invalid.
    - Source of truth for approvals is ALWAYS the orchestrator-managed `_APPROVALS.md` ledger files (one per sub-agent that has gates: Buzz, Spark, optionally Reach).
    - Documented in Buzz CLAUDE.md step 7c + Spark CLAUDE.md step 5b — both already have ledger patterns; orchestrator just needs to enforce the strip.

14. **Output truncation auto-retry.** When sub-agent metadata flags `output_was_truncated: true` and required deliverable count is below the intake spec, orchestrator should issue a focused follow-up call with just the missing block (e.g. "produce only the Facebook posts block per the intake spec") rather than asking owner to fill in manually.

15. **Per-agent emailStatus / data-quality weighting in deterministic scorers.** Scout v1 ignored Apify's emailStatus field (deliverable / pattern_generated / unavailable / empty) and treated all emails as equally good for the contactability score. v1.1 added weighted scoring. Pattern applies to any future agent that scores prospects/candidates/items where the underlying data source provides a quality signal: include the signal in the deterministic score, not just in the rationale.

16. **Normalize deterministic scores to a fixed 0-10 scale when sub-criteria are unavailable.** Scout v1 capped at 5/10 when TAVILY_API_KEY was missing (trigger_recency = 0 for all prospects). High/medium/low buckets became useless. v1.1 multiplies raw total by `10/max_available` when any sub-criterion's max is structurally zero. Tag the rationale with "[normalized for X-off mode]" so the user knows.

---

## Code Fix Backlog (for batched agent.py / orchestrator.py iterations)

When LEARNINGS files accumulate enough patterns, batch-update agent.py / orchestrator.py with these fixes. Highest priority first:

1. **🔥 URGENT (documented twice now) — Standardize `slugify()` across all 7 agents** OR prefer the intake-file's explicit `slug:` field over slugifying startup_name. Rush Fitness saw 4 different slug forms (`unnamed-startup`, `rush-fitness`, `rushfitness`) across 6 agents. Brightsmile Dental ran into the IDENTICAL issue (5 of 6 agents saved as `brightsmile_dental-implant-center.json` instead of `brightsmile_dental`). Ship this fix first.
2. **`word_avoid` scan must cover ALL XML fields**, not just user-facing copy. 5 cross-agent vocabulary leaks were in metadata / rationale / keyword fields.
3. **Buzz: hard platform-coverage check** — intake platforms must equal output `platform_packages`.
4. **Spark: distinguish keyword-target dont_words (allowed) from copy dont_words (enforced)** — "luxury gym Kathmandu" is a valid Google keyword even when "luxury" is banned in ad copy. **Re-confirmed Brightsmile run: `<phrase>best dentist Riverton</phrase>` flagged as conflict but is a legitimate SEO target.**
5. **Reach: subject-line-specific word_avoid scan** — subject lines are the highest-leverage field, banned-word leakage there hurts most.
6. **Scribe: claim-strength gradient check** — recurring-activity verbs vs single-event proof.
7. **Main: master brief's `proof_gap_registry` should AGGREGATE from sub-agents**, not re-evaluate. Reported `total_gaps=0` for Rush Fitness when individual agents flagged 13+ gaps collectively.
8. **Main: slug consistency pre-check** at the start of audit/full mode.
9. **Main: conflict detector needs positive-allowlist of visible-copy fields** (hero, subhead, body, hook, primary_text, headline, description, post body, email body, subject line) and must EXCLUDE: `<word_avoid_active>`, `<word_avoid_check>`, `<phrase>`, `<keyword>`, `<seed_keyword>`, `<posting_window>`, `<recommended_time>`, `<competitor_ad>`, `<their_hero>`, `<their_subhead>`, `<their_value_props>`. (Brightsmile run: 5 of 6 conflicts were false positives from naive string-search hitting these fields.)
10. **Main: assemble master brief from structured field-parsing**, not LLM summarisation. Reserve LLM for `top_insights` / `first_action` / `launch_sequence` synthesis only. (Brightsmile run: LLM hallucinated cluster counts, sequence touches, top opener line, and one conflict description.)
11. **Rule 5 fallback for free Slack workspaces.** `slack_create_canvas` returns `not_supported_free_team` on free plans. Fallback: post master brief as primary message + sectioned thread replies. Detect free-plan failure mode and switch automatically.
12. **Standardize agent.py argparse signatures.** Lumen accepts `--startup-name`; Scribe/Signal/others do not. (Brightsmile run: 2 failed runs caused by passing the flag.)

---

## What "locked in" means

These rules are NOT preferences. Every Claude Code session in this folder MUST:

1. Read this PROTOCOL.md at session start
2. Read each invoked agent's CLAUDE.md + LEARNINGS.md at session start
3. Apply Rules 1-4 to every agent run
4. Update LEARNINGS files + HANDOFF.md at the end of every run
5. Append a learning entry capturing what was new in that run, even if "nothing was new"

If a session catches itself about to skip Rule 1, 2, 3, or 4 — STOP and apply the rule first. The cost of doing the rule is small; the cost of skipping it is real (verified by Rush Fitness run, where every skipped step had to be retroactively fixed).

---

## Authority order (when rules conflict)

1. **User's explicit in-session instruction** (highest) — overrides everything below
2. **PROTOCOL.md** (this file) — system-wide rules
3. **Per-agent CLAUDE.md** — agent-specific protocols (cannot contradict PROTOCOL.md)
4. **LEARNINGS.md** (per agent) — run history, pattern data
5. **AGENT_SPEC.md** (per agent) — build-time specifications (frozen post-build)
6. **`_ARCHIVE_BUILD_HISTORY_2026-05-26.md`** — historical build narrative, NOT authoritative (kept for context only)

If a rule in this protocol conflicts with an existing CLAUDE.md, update the CLAUDE.md to match. This doc is the source of truth.

---

*Last reviewed 2026-05-27 after first production run (Rush Fitness pitch).*
*Next review trigger: after the next 1-2 production runs, OR if a critical issue surfaces.*

### New from Rewind Apparel (2026-06-03 — greenfield menswear launch)

21. **Greenfield-brand run pattern formalized.** Owner brings a brand with IG/TikTok presence but NO website yet → Main runs Lumen → Scribe + Signal (parallel) → Atelier → Main (same as a refinement run, just skip the existing-site audit step). Recon (Rule 1) focuses on socials/captions/press instead of crawl; Scribe writes launch copy; Signal plans SEO for the planned new domain; Atelier specs from scratch. This sits alongside the website-refinement pattern (Ironworks Gym, Northwind) — same 6 Iron Rules, structurally distinct scope. Add "website state: greenfield vs refinement" as an early MCQ in future runs.

22. **Category-drift watch — brand name vs verified positioning.** If the brand name lexically implies one aesthetic but Rule 1 recon's verified positioning is different, Lumen MUST surface this to the owner BEFORE writing strategy, then embed an explicit disambiguator in Scribe FAQ + Signal entity_disambiguation + Atelier brand-signal brief. Locked into Lumen CLAUDE.md 2026-06-03. Example: Rewind Apparel name → retro/vintage; verified positioning → NEW pieces with old-money aesthetics. All 4 downstream artifacts now reject the vintage framing.

23. **Banned-word leaks via metaphor (Scribe's specific failure mode).** Even when Lumen's dont_words list is enforced as a hard constraint, the LLM can use a banned word inside a metaphor describing the product (Rewind Apparel: "Premium cloth changes when you touch it" — "premium" was banned, used metaphorically as fabric-quality descriptor, not as brand claim). The local word_avoid_check passed (no brand claim) but the cross-agent conflict allowlist caught it. Fix: locked a post-generation stem-scan in Scribe's CLAUDE.md as step 5b — `\b(word)\b` regex on EVERY rendered sentence before saving memory.

24. **Lead with recommendation when brand vocabulary is strong (Atelier).** Standard 3-equal-options MCQ creates choice paralysis when the brand's existing IG vocabulary already implies one direction strongly. New rule (locked 2026-06-03): if Lumen's brand-signal extraction finds 3+ explicit emoji signals + verified IG voice + clear positioning, Atelier leads Q1 with the single best-fitting direction marked "(Recommended)" and surfaces the other 2 as "reject and reconsider" options. Avoids overhead for brands whose taste is already legible.

25. **Conflict allowlist (post-Om-Sai fix) re-validated.** Rewind Apparel run: 2 real conflicts caught, 0 false positives. The visible-copy-fields allowlist is now production-stable across 3 runs (Brightsmile, Northwind, Rewind Apparel). The pre-fix 5/6 false-positive rate is solved.

