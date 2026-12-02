# AGENT_SPEC.md — Spark Build Specification

---

## Files to create

```
ad_creative_agent_starter/
├── agent.py, requirements.txt, README.md, LEARNINGS.md
├── .env.example, .gitignore
├── examples/, memory/, findings/ (each with .gitkeep)
```

CLAUDE.md, system_prompt.xml, output_schema.xml already exist — do NOT recreate.

---

## 1. agent.py

### 1.1 Inherit from prior agents
`load_dotenv()`, `sys.stdout.reconfigure(encoding='utf-8')`, `strip_code_fences()`,
`retry_on_429()`, fallback model list, `argparse` CLI, OpenRouter client,
`main()` fallback save.

### 1.2 Environment variables

```
OPENROUTER_API_KEY        required
OPENROUTER_MODEL          optional, default "openai/gpt-oss-120b:free"
TAVILY_API_KEY            required
FIRECRAWL_API_KEY         optional
META_ACCESS_TOKEN         optional — enables Meta Ads MCP push
GOOGLE_ADS_DEVELOPER_TOKEN optional — enables Google Ads MCP
NOTION_API_KEY            optional
```

Fallback models:
```python
FALLBACK_MODELS = [
    os.getenv("OPENROUTER_MODEL", "openai/gpt-oss-120b:free"),
    "meta-llama/llama-4-maverick:free",
    "google/gemma-3-27b-it:free",
    "mistralai/mistral-7b-instruct:free",
]
```

### 1.3 Tools — 7 tools

```python
tools = [
    {
        "type": "function",
        "function": {
            "name": "tavily_search",
            "description": "Research competitor ads, platform benchmark CTRs, audience targeting options, and industry ad spend data.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "max_results": {"type": "integer", "default": 8}
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "tavily_extract",
            "description": "Extract content from a competitor ad library page, Meta Ad Library URL, or industry benchmark article.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string"},
                    "include_raw_content": {"type": "boolean", "default": False}
                },
                "required": ["url"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "upstream_read",
            "description": "Read output from any prior agent for a startup slug.",
            "parameters": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string"},
                    "agent": {
                        "type": "string",
                        "enum": ["lumen", "scribe", "signal", "buzz"],
                        "description": "Which upstream agent's memory to read."
                    }
                },
                "required": ["slug", "agent"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "memory_read",
            "description": "Read Spark's prior ad campaign output for a startup slug.",
            "parameters": {
                "type": "object",
                "properties": {"slug": {"type": "string"}},
                "required": ["slug"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "memory_write",
            "description": "Save Spark's ad_campaign XML output to memory/ folder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string"},
                    "xml_content": {"type": "string"},
                    "metadata": {"type": "object"}
                },
                "required": ["slug", "xml_content"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "flag_platform_push",
            "description": "Flag that a specific ad set should be pushed to a live ad platform. Claude Code handles the MCP call — this tool records the intent.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ad_set_number": {"type": "integer"},
                    "platform": {"type": "string", "enum": ["meta", "google", "linkedin", "tiktok"]},
                    "action": {"type": "string", "enum": ["create_campaign", "create_ad_set", "upload_creative"]},
                    "notes": {"type": "string"}
                },
                "required": ["ad_set_number", "platform", "action"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "flag_visual_request",
            "description": "Flag that a specific ad variant needs visual generation via Higgsfield (video) or Bloom (static image).",
            "parameters": {
                "type": "object",
                "properties": {
                    "ad_set_number": {"type": "integer"},
                    "variant_label": {"type": "string"},
                    "visual_type": {"type": "string", "enum": ["video", "static_image"]},
                    "generator": {"type": "string", "enum": ["higgsfield", "bloom"]},
                    "prompt": {"type": "string", "description": "Specific generation prompt including brand colors, style, content"}
                },
                "required": ["ad_set_number", "variant_label", "visual_type", "generator", "prompt"]
            }
        }
    }
]
```

### 1.4 Tool handler implementations

**`upstream_read(slug, agent)`**
```python
def upstream_read(slug, agent):
    paths = {
        "lumen":  Path("../brand_strategy_agent_starter/memory")  / f"{slug}.json",
        "scribe": Path("../website_copy_agent_starter/memory")    / f"{slug}.json",
        "signal": Path("../seo_content_agent_starter/memory")     / f"{slug}.json",
        "buzz":   Path("../social_media_agent_starter/memory")    / f"{slug}.json",
    }
    path = paths.get(agent)
    if not path:
        return json.dumps({"error": f"Unknown agent: {agent}"})
    if not path.exists():
        return json.dumps({"status": "not_found", "agent": agent, "slug": slug,
                           "hint": f"Run 'lets use {agent}' first."})
    with open(path, "r", encoding="utf-8") as f:
        return f.read()
```

**`flag_platform_push` and `flag_visual_request`** — same pattern as Buzz: log to stdout, return JSON status. Claude Code reads last_run.xml and handles MCP calls.

Standard handlers: `tavily_search`, `tavily_extract`, `memory_read`, `memory_write` — copy from Buzz.

### 1.5 validate_spark_output() — Spark's unique validation (CRITICAL)

```python
def validate_spark_output(xml_text, platforms, budget_tier):
    """
    Spark has the strictest output validation in the system.
    Runs automatically in main() before saving.
    """
    import re
    warnings = []
    errors = []

    # 1. FABRICATED PERFORMANCE PROJECTIONS
    # Look for numeric CTR/ROAS/CPC claims without source attribution
    projection_patterns = [
        r'expected\s+ctr[:\s]+[\d.]+%',
        r'estimated\s+roas[:\s]+[\d.]+x',
        r'projected\s+cpc[:\s]+\$[\d.]+',
        r'will\s+achieve\s+[\d.]+[x%]',
        r'you\s+can\s+expect\s+[\d.]+',
    ]
    for pattern in projection_patterns:
        if re.search(pattern, xml_text, re.IGNORECASE):
            errors.append("🚨 FABRICATED PROJECTION DETECTED — performance guarantees found without source attribution.")
            break

    # 2. CHARACTER COUNT VIOLATIONS — check Google headlines
    google_headlines = re.findall(r'<headline slot="\d+">(.*?)</headline>', xml_text)
    for i, h in enumerate(google_headlines):
        h_clean = re.sub(r'Count:.*', '', h).strip()
        if len(h_clean) > 30:
            errors.append(f"🚨 Google headline {i+1} exceeds 30 chars: '{h_clean}' ({len(h_clean)} chars)")

    # Check Meta headlines
    meta_headlines = re.findall(r'<headline>(.*?)</headline>', xml_text)
    for i, h in enumerate(meta_headlines):
        h_clean = re.sub(r'Character count:.*', '', h).strip()
        if len(h_clean) > 27:
            errors.append(f"🚨 Meta headline {i+1} exceeds 27 chars: '{h_clean}' ({len(h_clean)} chars)")

    # 3. MISSING TEST STRUCTURE ELEMENTS
    if '<hypothesis>' not in xml_text:
        errors.append("🚨 No hypothesis block found. Every ad set requires a hypothesis.")
    if xml_text.count('<variant ') < 2:
        errors.append("🚨 Fewer than 2 variants found. Each ad set needs min 2 variants.")
    if '<kill_criteria>' not in xml_text:
        errors.append("🚨 No kill criteria found. Kill criteria required for every ad set.")
    if '<success_metrics>' not in xml_text:
        errors.append("🚨 No success metrics found.")

    # 4. MESSAGE MATCH CHECK PRESENT
    if '<message_match_check>' not in xml_text:
        warnings.append("⚠️  No message_match_check block found.")

    # 5. COMPETITOR RESEARCH RAN
    if '<competitor_ads_researched>false</competitor_ads_researched>' in xml_text:
        errors.append("🚨 competitor_ads_researched is false. Competitor research is mandatory.")

    # 6. BENCHMARKS DISCLAIMER PRESENT
    if 'industry reference ranges, not predictions' not in xml_text:
        warnings.append("⚠️  Benchmarks disclaimer not found in output.")

    # 7. BUDGET SANITY — micro-budget not split across multiple platforms
    platform_count = xml_text.count('<platform>') 
    if budget_tier == "micro" and platform_count > 1:
        warnings.append("⚠️  Micro budget ($500) split across multiple platforms — recommend consolidating.")

    if errors or warnings:
        print("\n═══ SPARK VALIDATION REPORT ═══")
        for e in errors:
            print(f"  {e}")
        for w in warnings:
            print(f"  {w}")
        if errors:
            print("\n  ❌ ERRORS FOUND — review output before using. Consider retry.\n")
        else:
            print("\n  ✅ No errors. Warnings noted above.\n")
        print("═══════════════════════════════\n")
    else:
        print("\n✅ Spark validation passed — output clean.\n")
```

Call in `main()` after getting final XML, before saving. Pass `budget_tier` and `platforms` extracted from intake.

### 1.6 User message scaffolding

```python
user_message = f"""
You are Spark, the Ad Creative & Performance Agent.

Your intake data:
<intake>
{intake_content}
</intake>

════════════════════════════════════════
MANDATORY RESEARCH PHASE — BEFORE DESIGNING ANY AD SET
════════════════════════════════════════

STEP 1 — Load all upstream agents (4 calls):
Call upstream_read(slug="{slug}", agent="lumen")  — required
Call upstream_read(slug="{slug}", agent="scribe") — required (message-match check)
Call upstream_read(slug="{slug}", agent="signal") — optional (keyword targeting)
Call upstream_read(slug="{slug}", agent="buzz")   — optional (hook library)

From Lumen, extract and hold:
  - icp.pains and icp.triggers → your hook ammunition
  - icp.buying_intent → what stage of awareness is the ICP at?
  - icp.objections → these become ad copy angles ("Even if...")
  - messaging_pillars → one ad set per pillar is your starting structure
  - handoff["Ad Creative & Performance Agent"] → Lumen's direct brief

From Scribe, extract: hero, subhead, primary_cta, page_goal
  → Every ad you write will be checked for message-match against these.

From Buzz (if available): hook_library → filter for spark_ad_potential: high
  → These are your headline test candidates.

STEP 2 — Competitor ad research (minimum 2 tavily_search calls):
Run these NOW before designing anything:
  "Meta Ad Library [positioning.category] ads"
  "[positioning.category] Google search ads examples 2026"
  "[positioning.category] LinkedIn ads B2B [if relevant]"
Answer: what hooks are competitors using? What's saturated? What angle is OPEN?
That open angle is your differentiated test hypothesis.

STEP 3 — Benchmark research (minimum 1 tavily_search per platform):
Run: "[platform] [objective] [industry/category] CTR benchmark 2026"
These benchmarks become your success_metrics thresholds.
LABEL EVERY BENCHMARK WITH ITS SOURCE. Do not invent numbers.
If you can't find a benchmark: write "No benchmark found — internal threshold set at [X]"

STEP 4 — Design the ad sets. Only after steps 1–3.

════════════════════════════════════════
DESIGN RULES — READ EVERY WORD
════════════════════════════════════════

RULE 1 — EVERY AD LIVES IN A TEST STRUCTURE.
No standalone ad copy. Every piece of copy is a variant in a test.
Every test has: hypothesis → variants → budget allocation → success metrics → kill criteria.
No exceptions. An ad without a hypothesis is decoration, not performance marketing.

RULE 2 — CHARACTER COUNTS ARE HARD LIMITS. COUNT THEM.
Google headline: 30 chars MAX. Count manually. Include count in the field.
Meta headline: 27 chars MAX. Count manually.
Meta primary text hook (visible before "See More"): 125 chars MAX. Count manually.
LinkedIn intro preview: 150 chars MAX. Count manually.
TikTok caption: 100 chars MAX. Count manually.
If a field is over the limit: REWRITE IT before including. Do not note "approximately 30 chars." Count exactly.

RULE 3 — NO FABRICATED PROJECTIONS. EVER.
"Expected CTR: 2.4%" with no source = CRITICAL FAILURE.
"Estimated ROAS: 3x" with no source = CRITICAL FAILURE.
All benchmark numbers must come from your research in Step 3 and be labeled:
"[X]% (Meta [objective] average — source: [what you found in research])"
If no benchmark found: set an internal threshold and label it clearly.

RULE 4 — ONE VARIABLE PER TEST.
Variant A vs. Variant B = ONE thing different.
Hook vs. hook: everything else identical.
Audience vs. audience: same creative.
Never test hook + audience + format simultaneously — you learn nothing.

RULE 5 — MESSAGE-MATCH IS MANDATORY.
After writing each ad set, check: does the hook match Scribe's hero in language and promise?
Assign a score: high | medium | low.
Low match = flag it. Don't run it. Fix the ad or the landing page first.

RULE 6 — NO FABRICATED SOCIAL PROOF IN AD COPY.
If intake has no approved proof, NO numbers in the ad copy.
Write the variant with a PROOF GAP flag instead.
"Join 10,000 users" with no source = Meta policy violation + ethics failure.

RULE 7 — FUNNEL STAGE IS A HARD CONSTRAINT.
Cold audience creative ≠ warm audience creative ≠ retargeting creative.
Each ad set is tagged with funnel_stage. The copy, offer, and CTA must match that stage.
Cold: lead with pain, no brand name in first line, soft CTA.
Warm: can mention brand, include proof if available, medium CTA.
Hot: specific offer, friction-reducing copy, hard CTA.

RULE 8 — BUDGET DOESN'T STRETCH ACROSS EVERYTHING.
If budget_tier is "micro" (under $500): ONE platform. 2 variants. Done.
Spreading $300 across Meta AND Google AND LinkedIn = statistical noise on all three.
Pick the platform with the highest ICP concentration. Focus.

════════════════════════════════════════
SELF-CHECK — RUN BEFORE OUTPUTTING
════════════════════════════════════════

[ ] Steps 1, 2, AND 3 of research phase complete? (If no — do them now.)
[ ] Every ad set has hypothesis (complete sentence format)?
[ ] Every ad set has ≥2 variants, success_metrics, kill_criteria?
[ ] Every character-limited field manually counted and within limit?
[ ] Zero fabricated CTR/ROAS/CPC projections without a named research source?
[ ] Zero invented audience interest categories?
[ ] Zero fabricated social proof or customer numbers in ad copy?
[ ] Message-match score documented for every ad set?
[ ] Buzz's high-potential hooks appear as headline candidates?
[ ] Budget allocation matches budget_tier from intake (no micro-budget multi-platform split)?
[ ] Creative refresh timeline included per platform?
[ ] Benchmarks disclaimer block present verbatim?
[ ] Proof gap report lists all gaps?
[ ] Assumptions block present?
[ ] Output opens <ad_campaign>, closes </ad_campaign>, zero markdown fences?

Fix every failure. Do not output a partial fix.
"""
```

Add before building the message:
```python
import re
slug_match = re.search(r'slug:\s*(\S+)', intake_content)
slug = slug_match.group(1) if slug_match else "unknown"
budget_tier_match = re.search(r'budget_tier:\s*(\S+)', intake_content)
budget_tier = budget_tier_match.group(1) if budget_tier_match else "small"
platforms_match = re.findall(r'platform:\s*(\S+)', intake_content)
```

### 1.7 Max turns: 18

---

## 2. requirements.txt

```
openai>=1.0.0
tavily-python>=0.3.0
python-dotenv>=1.0.0
requests>=2.31.0
```

---

## 3. .env.example

```
# OpenRouter
OPENROUTER_API_KEY=your_key_here
OPENROUTER_MODEL=openai/gpt-oss-120b:free

# Tavily (required)
TAVILY_API_KEY=your_key_here

# Firecrawl (optional fallback)
FIRECRAWL_API_KEY=

# Meta Ads MCP — official 29-tool server, free open beta (launched April 2026)
# Get token at developers.facebook.com → your Meta Ads account → access token
# Install: npm install -g meta-ads-mcp
META_ACCESS_TOKEN=

# Google Ads (official MCP is read-only — Adspirer or Pipeboard for write access)
GOOGLE_ADS_DEVELOPER_TOKEN=

# Notion
NOTION_API_KEY=
```

---

## 4. README.md

```markdown
# Spark — Ad Creative & Performance Agent

Sub-agent #5. Designs test-structured paid advertising experiments across Meta, Google, LinkedIn, and TikTok.
Spark is a performance marketer — every ad exists inside a hypothesis, not a brief.

## What's different about Spark vs other agents

Every other agent makes things. Spark designs experiments.
Output is always: hypothesis → variants → budget → success metrics → kill criteria.
Character counts are enforced automatically. Performance projections require sources.

## Prerequisites

1. Python 3.9+
2. Lumen + Scribe must have run (Scribe's landing page is required for message-match checking).
3. Signal and Buzz are optional but significantly improve output quality.

## Optional: Ad Platform MCP Connections

| Tool | Coverage | Install |
|---|---|---|
| **Meta Ads MCP** (recommended) | Facebook + Instagram, 29 tools, free beta | `npm install -g meta-ads-mcp` + META_ACCESS_TOKEN |
| **Adspirer** (best all-in-one) | Google + Meta + LinkedIn + TikTok, 200+ tools | adspirer.com → Claude Code plugin |
| **Pipeboard** (free option) | Meta + Google + TikTok + Snap + Reddit | pipeboard.co |
| **Google Ads MCP** (official, read-only) | Pull performance data only | github.com/googleads/google-ads-mcp |

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
```

## Trigger phrase

`lets use spark`
```

---

## 5. LEARNINGS.md initial content

```markdown
# LEARNINGS.md — Spark (Ad Creative & Performance Agent)

> Read at start of every Claude Code session. Append one entry per run.

## Inherited from all prior agents

- User-message checklist > system-prompt rules for free models.
- No fabricated numbers — for Spark this is the SYSTEM-WIDE HIGHEST RISK. The brief flagged this twice. Triple-guarded.
- Semantic word-avoid at concept level.
- Tavily research before writing — competitor ad research is mandatory.
- OpenRouter 429: retry-with-backoff.
- Windows UTF-8: python -X utf8.
- Fallback save in main() always.
- strip_code_fences() required.
- MCQ intake. Always.

## Spark-specific (apply from day 1)

- Character count violations are silent failures — the platform truncates the ad and nobody notices until spend is wasted. validate_spark_output() catches these automatically.
- "Expected CTR: X%" without a source is the most tempting fabrication for an ad agent. The research phase (Step 3) exists specifically to find real benchmarks. If none found: say so.
- One variable per test. Models want to test everything simultaneously. The user message rule enforces isolation.
- Micro-budget multi-platform splits are the #1 budget mistake. Flag them in validation.
- Message-match is invisible until the campaign fails. The mandatory check makes it visible before launch.

---

<!-- New entries: ## Run — {slug} — {YYYY-MM-DD} -->
<!-- Platforms | Budget | Ad sets | Variants | Push status | What worked | What was weak | Modified Y/N -->
```

---

## 6. Findings report template

```markdown
# Ad Campaign Brief — {Startup Name}
**Date:** {date} | **Agent:** Spark v1.0 | **Platforms:** {platforms} | **Budget tier:** {budget_tier}

> This document is a performance marketing brief. Every ad set contains a hypothesis and kill criteria.

---

## ⚠️ Benchmark Disclaimer
All performance benchmarks are industry reference ranges, not predictions.
Replace with account-specific baselines after 2–3 weeks of live data.

---

## 🔍 Competitor Ad Intelligence

| Brand | Hook/Angle | Format | What they own | Gap opportunity |
|---|---|---|---|---|
*(rows)*

---

## 🎣 Hook Candidates (Ranked)

| Rank | Hook | Origin | Funnel Stage | Platform fit |
|---|---|---|---|---|
*(rows)*

---

## 📦 Ad Sets

### Ad Set 1 — [Platform] — Testing: [variable]
**Hypothesis:** {hypothesis}
**Audience:** {targeting summary}
**Message-match:** {score} — {rationale}

#### Variant A (Control)
{full copy with character counts per field}
**Proof:** {proof_used}
**Visual brief:** {visual_brief}

#### Variant B (Challenger)
**What differs:** {what_differs_from_A}
{full copy}

**Budget:** ${daily}/day × {variants} variants × {days} days = ${total}
**Success metric:** {primary_metric} above {threshold} ({source})
**Kill criteria:** {kill_criteria}
**Creative refresh:** {timeline}

*(repeat for all ad sets)*

---

## 📐 Campaign Structure

**Launch sequence:** {launch_sequence}
**Total budget:** ${total}
**Platform split:** {platform_split}

| Week | Action |
|---|---|
| Week 1 | {plan} |
| Week 2 | {plan} |
| Week 3 | {plan} |
| Week 4 | {plan} |

---

## 🚧 Proof Gaps

| Ad Set | Proof Needed | Impact | How to collect |
|---|---|---|---|
*(rows)*

---

## 📊 Benchmarks Used

{disclaimer verbatim}

| Metric | Range | Source |
|---|---|---|
*(rows)*

---

## Assumptions
{bullet list}
```

---

## 7. Post-build verification checklist

- [ ] `agent.py` runs: `python -X utf8 agent.py --help`
- [ ] `validate_spark_output()` present and called in `main()`
- [ ] `upstream_read()` handles all 4 agents: lumen, scribe, signal, buzz
- [ ] `flag_platform_push()` returns helpful status, doesn't crash
- [ ] `flag_visual_request()` returns helpful status, doesn't crash
- [ ] `max_turns` set to at least 18
- [ ] `strip_code_fences()` present
- [ ] `memory/`, `examples/`, `findings/` with `.gitkeep`
- [ ] `.env.example` documents all 6 keys with install instructions
- [ ] README.md includes ad platform table and trigger phrase
- [ ] LEARNINGS.md initialized with Spark-specific lessons
- [ ] `CLAUDE.md`, `system_prompt.xml`, `output_schema.xml` present (not recreated)
