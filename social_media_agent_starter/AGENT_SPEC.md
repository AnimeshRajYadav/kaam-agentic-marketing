# AGENT_SPEC.md — Buzz Build Specification
## Read this to build agent.py, requirements.txt, README.md, .env.example, LEARNINGS.md, and .gitignore

This file tells Claude Code exactly what to create for Buzz (Social Media Content Agent).
Inherit core patterns from prior agents. Override where noted — Buzz has unique requirements
around scheduling tool integration and platform-specific output validation.

---

## Files to create in this folder

```
social_media_agent_starter/
├── agent.py           ← PRIMARY BUILD TARGET (spec below)
├── requirements.txt
├── README.md
├── LEARNINGS.md       ← initialize with inherited lessons
├── .env.example
├── .gitignore
├── examples/          ← {slug}_social_intake.md per startup
├── memory/            ← {slug}.json per startup
└── findings/          ← {slug}_{YYYY-MM-DD}.md per run
```

CLAUDE.md, system_prompt.xml, output_schema.xml already exist — do NOT recreate.

---

## 1. agent.py — Full Specification

### 1.1 Inherit from prior agents (same as always)
- `load_dotenv()`, `sys.stdout.reconfigure(encoding='utf-8')`, `strip_code_fences()`
- `retry_on_429()`, fallback model list, `argparse` CLI, OpenRouter client
- `main()` fallback save — always save last XML even if model forgets `memory_write`

### 1.2 Fallback model list
```python
FALLBACK_MODELS = [
    os.getenv("OPENROUTER_MODEL", "openai/gpt-oss-120b:free"),
    "meta-llama/llama-4-maverick:free",
    "google/gemma-3-27b-it:free",
    "mistralai/mistral-7b-instruct:free",
]
```

### 1.3 Environment variables

```
OPENROUTER_API_KEY      required
OPENROUTER_MODEL        optional, default "openai/gpt-oss-120b:free"
TAVILY_API_KEY          required
FIRECRAWL_API_KEY       optional
AYRSHARE_API_KEY        optional — enables scheduling via Ayrshare MCP
BUFFER_ACCESS_TOKEN     optional — enables scheduling via Buffer MCP
NOTION_API_KEY          optional
```

### 1.4 Tools — 9 tools (standard 6 + 2 scheduling stubs + 1 visual flag)

```python
tools = [
    {
        "type": "function",
        "function": {
            "name": "tavily_search",
            "description": "Research trending content formats, competitor social accounts, and ICP conversations for the startup's category.",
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
            "description": "Extract content from a competitor social post, account bio, or content article. Use to study what's working in the category.",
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
            "name": "firecrawl_extract",
            "description": "Fallback scraper for JS-heavy pages. Returns error string if FIRECRAWL_API_KEY not set.",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "upstream_read",
            "description": "Read output from any prior agent for a given startup slug.",
            "parameters": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string"},
                    "agent": {
                        "type": "string",
                        "enum": ["lumen", "scribe", "signal"],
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
            "description": "Read Buzz's prior social content output for a startup slug.",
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
            "description": "Save Buzz's social_content XML to memory/ folder.",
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
            "name": "ayrshare_schedule",
            "description": "Schedule a post to one or more platforms via Ayrshare API. Returns error if AYRSHARE_API_KEY not set. Claude Code handles Ayrshare via MCP — this tool is a fallback for direct scheduling from agent.py.",
            "parameters": {
                "type": "object",
                "properties": {
                    "post": {"type": "string", "description": "Post copy to publish"},
                    "platforms": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of platform strings: instagram, linkedin, twitter, tiktok, facebook"
                    },
                    "schedule_date": {
                        "type": "string",
                        "description": "ISO 8601 datetime string e.g. 2026-05-28T09:00:00Z. Omit to post immediately."
                    },
                    "media_urls": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional list of image/video URLs to attach"
                    }
                },
                "required": ["post", "platforms"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "buffer_schedule",
            "description": "Schedule a post via Buffer API. Returns error if BUFFER_ACCESS_TOKEN not set.",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "profile_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Buffer profile IDs to post to"
                    },
                    "scheduled_at": {"type": "string", "description": "ISO 8601 datetime string"}
                },
                "required": ["text", "profile_ids"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "flag_visual_request",
            "description": "Flag that a specific post needs a visual generated by Higgsfield (video) or Bloom (image). Claude Code will handle MCP calls — this tool records the request in the output.",
            "parameters": {
                "type": "object",
                "properties": {
                    "post_reference": {"type": "string", "description": "Platform + post number, e.g. 'Instagram post 2'"},
                    "visual_type": {"type": "string", "enum": ["video", "static_image", "carousel_design"]},
                    "generator": {"type": "string", "enum": ["higgsfield", "bloom", "figma"]},
                    "prompt": {"type": "string", "description": "What to generate — be specific about brand colors, style, content"}
                },
                "required": ["post_reference", "visual_type", "generator", "prompt"]
            }
        }
    }
]
```

### 1.5 Tool handler implementations

**`upstream_read(slug, agent)`**
```python
def upstream_read(slug, agent):
    paths = {
        "lumen":  Path("../brand_strategy_agent_starter/memory") / f"{slug}.json",
        "scribe": Path("../website_copy_agent_starter/memory")   / f"{slug}.json",
        "signal": Path("../seo_content_agent_starter/memory")    / f"{slug}.json",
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

**`ayrshare_schedule(post, platforms, schedule_date=None, media_urls=None)`**
```python
def ayrshare_schedule(post, platforms, schedule_date=None, media_urls=None):
    api_key = os.getenv("AYRSHARE_API_KEY")
    if not api_key:
        return json.dumps({"error": "AYRSHARE_API_KEY not set. Use Ayrshare MCP via Claude Code instead."})
    import requests
    payload = {"post": post, "platforms": platforms}
    if schedule_date:
        payload["scheduleDate"] = schedule_date
    if media_urls:
        payload["mediaUrls"] = media_urls
    try:
        response = requests.post(
            "https://app.ayrshare.com/api/post",
            headers={"Authorization": f"Bearer {api_key}"},
            json=payload,
            timeout=30
        )
        response.raise_for_status()
        return json.dumps(response.json())
    except Exception as e:
        return json.dumps({"error": str(e)})
```

**`buffer_schedule(text, profile_ids, scheduled_at=None)`**
```python
def buffer_schedule(text, profile_ids, scheduled_at=None):
    token = os.getenv("BUFFER_ACCESS_TOKEN")
    if not token:
        return json.dumps({"error": "BUFFER_ACCESS_TOKEN not set. Use Buffer MCP via Claude Code instead."})
    import requests
    payload = {"text": text, "profile_ids": profile_ids}
    if scheduled_at:
        payload["scheduled_at"] = scheduled_at
    try:
        response = requests.post(
            "https://api.bufferapp.com/1/updates/create.json",
            headers={"Authorization": f"Bearer {token}"},
            data=payload,
            timeout=30
        )
        response.raise_for_status()
        return json.dumps(response.json())
    except Exception as e:
        return json.dumps({"error": str(e)})
```

**`flag_visual_request(post_reference, visual_type, generator, prompt)`**
```python
def flag_visual_request(post_reference, visual_type, generator, prompt):
    # Records the request — Claude Code reads last_run.xml and handles MCP calls
    record = {
        "visual_request": True,
        "post_reference": post_reference,
        "visual_type": visual_type,
        "generator": generator,
        "prompt": prompt,
        "status": "flagged_for_claude_code"
    }
    return json.dumps({"status": "flagged", "details": record})
```

**`memory_write(slug, xml_content, metadata=None)`** — same pattern as prior agents, saves to `memory/` and `last_run.xml`.

Standard tool handlers: `tavily_search`, `tavily_extract`, `firecrawl_extract`, `memory_read` — copy from Signal/Scribe.

### 1.6 Post-output validation (unique to Buzz — add to main())

```python
def validate_buzz_output(xml_text, selected_platforms):
    """
    Checks specific to social media output that other agents don't need.
    """
    import re
    warnings = []

    # 1. Hook score below 6 in final output
    scores = re.findall(r'<hook_score>(\d+)</hook_score>', xml_text)
    low_scores = [s for s in scores if int(s) < 6]
    if low_scores:
        warnings.append(f"⚠️  {len(low_scores)} hook(s) scored below 6 — output should have been rewritten before saving.")

    # 2. Same copy appearing in multiple platform packages (cross-paste detection)
    # Extract all full_copy blocks and check for near-duplicates
    copies = re.findall(r'<full_copy>(.*?)</full_copy>', xml_text, re.DOTALL)
    copies = [c.strip()[:100] for c in copies if len(c.strip()) > 50]
    seen = set()
    for c in copies:
        if c in seen:
            warnings.append(f"⚠️  Possible copy-paste detected across platforms. Posts should be platform-native.")
            break
        seen.add(c)

    # 3. Trend research ran
    if '<trend_research_ran>false</trend_research_ran>' in xml_text:
        warnings.append("🚨 CRITICAL: trend_research_ran is false. Trend research must happen before content is written.")

    # 4. Missing platform packages
    for platform in selected_platforms:
        if f'platform="{platform}"' not in xml_text:
            warnings.append(f"⚠️  Missing platform package for {platform}.")

    if warnings:
        print("\n--- BUZZ OUTPUT VALIDATION ---")
        for w in warnings:
            print(f"  {w}")
        print("------------------------------\n")
```

Call in `main()` after getting the final XML, before saving. Extract selected_platforms from intake file.

### 1.7 User message scaffolding

```python
user_message = f"""
You are Buzz, the Social Media Content Agent.

Your intake data:
<intake>
{intake_content}
</intake>

════════════════════════════════════════
MANDATORY RESEARCH PHASE — BEFORE WRITING ANYTHING
════════════════════════════════════════

STEP 1 — Load upstream agents (3 calls):
Call upstream_read(slug="{slug}", agent="lumen") — this is required.
Call upstream_read(slug="{slug}", agent="scribe") — use if available for hero hooks.
Call upstream_read(slug="{slug}", agent="signal") — use if available for topic clusters.

From Lumen, extract and hold:
  - icp.language_they_use — THIS IS YOUR COPY AMMUNITION. Use their exact words.
  - icp.pains — the raw pain statements. These become hooks.
  - icp.triggers — what moments make them look for a solution? Those are content angles.
  - tone_of_voice.attributes + dont_words — non-negotiable guardrails.
  - handoff["Social Media Content Agent"] — Lumen's direct brief to you.

STEP 2 — Trend research (minimum 3 tavily_search calls):
Run these searches now. Do not proceed to writing without doing them.
  "[positioning.category] trending content [current month] [current year]"
  "what [icp.persona job title] talk about on LinkedIn [current year]"
  "[positioning.category] viral TikTok [current year]" (if TikTok is selected)
  "competitor [positioning.category] brand social media content"
Extract 2–3 competitor URLs via tavily_extract.
Answer these questions from your research:
  → What formats are dominating the category right now?
  → What is the ICP actively discussing or complaining about publicly?
  → What angle or format has NOT been done to death yet? That's your gap.

STEP 3 — Only now, write the content.

════════════════════════════════════════
WRITING RULES — READ EVERY WORD
════════════════════════════════════════

RULE 1 — FULL COPY ONLY.
No "write a post about X." No "here's the direction." Every post is a complete,
ready-to-publish draft. If it's a carousel: copy for every slide. If it's a reel: full script.

RULE 2 — PLATFORM NATIVE OR NOTHING.
Read the platform rules in your system prompt before writing each platform's posts.
LinkedIn ≠ X ≠ Instagram ≠ TikTok. If you copy-paste the same caption across platforms,
you have failed. Reading the platform rules takes 30 seconds. Skipping them costs trust.

RULE 3 — HOOK SCORE EVERY POST.
Every post gets a score 1–10. Any post scoring 5 or below: rewrite it before including.
Include the score AND a one-line rationale for every post. No exceptions.

RULE 4 — ICP LANGUAGE IS THE SECRET WEAPON.
Take the exact phrases from icp.language_they_use and weave them into post copy.
This is what makes content feel made for someone, not at them.
The ICP saying "we're drowning in spreadsheets" is better than you writing
"teams struggle with data management challenges."

RULE 5 — NO FABRICATED SOCIAL PROOF.
No invented engagement stats. No made-up follower counts. No "posts like this
get 50K views." If proof doesn't exist, the copy stands without it.

RULE 6 — DONT_WORDS ARE CONCEPT-LEVEL.
Check every platform package for dont_words from brand strategy AND semantic synonyms.
If "AI-powered" is banned, "AI-driven" and "AI-first" are also banned.

RULE 7 — SERIES CONCEPTS ARE MANDATORY.
Produce exactly 2–3 content series concepts. These are often the most valuable output.
Make them specific to this brand and ICP — not generic content series templates.

RULE 8 — TREND RESEARCH MUST SHOW UP IN THE CONTENT.
After your trend research, at least one post per platform should use a format or
angle you discovered from research. If your posts look exactly like what you would
have written without researching, the research didn't happen properly.

════════════════════════════════════════
SELF-CHECK — RUN BEFORE OUTPUTTING
════════════════════════════════════════

[ ] Did I complete Steps 1, 2, AND 3 of the research phase? (If no: stop and do them.)
[ ] Does every selected platform have at least 3 full post drafts?
[ ] Does every post have a hook_score (integer) AND hook_score_rationale (one sentence)?
[ ] Is every post scoring 6 or above? (If any score below 6: rewrite before including.)
[ ] Do LinkedIn posts sound like LinkedIn? X posts sound like X? (Read them aloud.)
[ ] Zero fabricated engagement numbers or social proof stats anywhere in the output?
[ ] Zero dont_words or semantic synonyms in any post copy?
[ ] ICP language from brand strategy appears in at least 3 posts across all platforms?
[ ] Hashtag sets are DIFFERENT for each platform?
[ ] Exactly 2–3 content series concepts, each with hook_template + 3 episode examples?
[ ] Publishing calendar reflects the posting cadence from intake?
[ ] trend_research_ran = true in meta?
[ ] assumptions block present and specific?
[ ] Output opens with <social_content>, closes with </social_content>? No fences?

Fix every failure before outputting. Do not send a partial fix.
"""
```

Add these variables before building the message:
```python
import re
selected_platforms_raw = intake_content  # parse from intake
# Extract slug from intake file
slug = re.search(r'slug:\s*(\S+)', intake_content)
slug = slug.group(1) if slug else "unknown"
```

### 1.8 Max turns: 20 (Buzz does more research than any prior agent)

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

# Firecrawl (optional fallback scraper)
FIRECRAWL_API_KEY=

# Ayrshare — best multi-platform scheduling option
# Get API key at ayrshare.com → Dashboard → API Key
# Covers: Instagram, TikTok, X, LinkedIn, YouTube, Pinterest, Facebook, Threads
# Or install via Claude Code: claude mcp add ayrshare-unofficial -- npx -y ayrshare-unofficial-mcp
AYRSHARE_API_KEY=

# Buffer — official MCP server (18 tools, free tier: 3 channels)
# Get access token at buffer.com → Developers
# Or connect via Buffer MCP server in Claude Code
BUFFER_ACCESS_TOKEN=

# Notion (Claude Code handles Notion uploads via MCP)
NOTION_API_KEY=
```

---

## 4. README.md content

```markdown
# Buzz — Social Media Content Agent

Sub-agent #4 in the Marketing Department multi-agent system.
Produces full, platform-native post copy across LinkedIn, X, Instagram, and TikTok —
with hook scoring, content series concepts, and optional direct scheduling.

## What makes Buzz different from the other agents

Buzz is a creative director, not an analyst. Every post is a complete ready-to-publish
draft, not a content direction. Every hook gets scored. Content that doesn't meet the
bar gets rewritten, not included. The trend research phase ensures content is
shaped by what's actually working in the category right now.

## Prerequisites

1. Python 3.9+
2. Lumen must have run: `../brand_strategy_agent_starter/memory/<slug>.json` must exist.
3. Scribe and Signal are optional but recommended — their outputs are stolen for hooks and topics.
4. API keys in `.env`.

## Optional: Scheduling integration

Buzz can push to scheduling tools directly:

| Tool | Coverage | How to connect |
|---|---|---|
| **Ayrshare** (recommended) | Instagram, TikTok, X, LinkedIn, YouTube, Pinterest | Add `AYRSHARE_API_KEY` to .env — OR — run `claude mcp add ayrshare-unofficial -- npx -y ayrshare-unofficial-mcp` |
| **Buffer** | X, LinkedIn, Instagram, Facebook | Add `BUFFER_ACCESS_TOKEN` to .env — OR — connect Buffer MCP in Claude Code |
| **OpenTweet** | X / Twitter only | Run `npx @opentweet/mcp-server` — Claude Code handles natively |

If no scheduling tool is connected, Buzz still produces complete drafts and a calendar.
You copy-paste to your scheduler of choice.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
# Add keys
```

## Running

Trigger from Claude Code: `lets use buzz`

Manual run:
```bash
python -X utf8 agent.py --intake examples/mystartup_social_intake.md
```

## Output files

| File | Description |
|---|---|
| `memory/<slug>.json` | Persistent social content pack (Spark reads this) |
| `last_run.xml` | Most recent XML output |
| `findings/<slug>_<date>.md` | Human-readable content pack ready for the social media manager |

## Trigger phrase

`lets use buzz`
```

---

## 5. LEARNINGS.md initial content

```markdown
# LEARNINGS.md — Buzz (Social Media Content Agent)

> Read at the start of every Claude Code session. Append one entry per run.

## Inherited from Lumen, Scribe, Signal

- User-message checklist > system-prompt rules for free models.
- No fabricated numbers — for Buzz: no invented engagement stats or follower counts.
- Semantic word-avoid is concept-level.
- Real research beats intuition — trend research before writing is non-negotiable.
- OpenRouter 429: retry-with-backoff.
- Windows UTF-8: python -X utf8.
- Models forget memory_write. Fallback save in main() always.
- strip_code_fences() required.
- MCQ intake. Always.

## Buzz-specific (apply from day 1)

- Platform-native voice is the hardest thing to get right. Free models default to
  generic "brand voice" that sounds the same across all platforms. The system prompt's
  platform_rules section must be read before writing each platform package.
- Hook scoring below 6 means the content isn't ready. The self-check enforces this —
  don't let the model include weak hooks and flag them "for human review."
- Trend research must show up IN the content. If the posts look the same as they
  would without research, the research step was skipped mentally even if tool calls ran.
- Series concepts are the highest-value output. Many startups will get more from 2 good
  series concepts than from 10 one-off post drafts.

---

<!-- New run entries: ## Run — {slug} — {YYYY-MM-DD} -->
<!-- Platforms | Scheduling tool | Top hook score | What landed | What felt flat | Modified agent: Y/N -->
```

---

## 6. Findings report template

`findings/{slug}_{date}.md` — format as a content pack a social media manager would open and use:

```markdown
# Social Content Pack — {Startup Name}
**Date:** {date} | **Agent:** Buzz v1.0 | **Platforms:** {platforms} | **Voice:** {voice_mode}

---

## 🎣 Hook Library (Top 5 — Use These First)

| Rank | Hook | Score | Platform | Spark Potential |
|---|---|---|---|---|
*(5 rows from hook_library)*

---

## 📅 2-Week Publishing Calendar

| Date | Platform | Format | Hook (first line) | Scheduled? |
|---|---|---|---|---|
*(rows from publishing_calendar)*

---

## Platform Packages

### LinkedIn
**Strategy:** {platform_notes}
**Posting times:** {posting_window}
**Hashtags:** {hashtag_set}

#### Post 1 — {format}
**Hook:** {hook} *(Score: {hook_score}/10 — {hook_score_rationale})*
{full_copy or carousel_slides}
**CTA:** {cta}

*(repeat for all LinkedIn posts)*

### X (Twitter)
*(same structure)*

### Instagram
*(same structure — include visual_brief for each post)*

### TikTok
*(same structure — scripts formatted as dialogue/beats)*

---

## 🔁 Content Series Concepts

### Series 1: {name}
**Platform:** {platform} | **Format:** {format} | **Frequency:** {frequency}
**Hook template:** {hook_template}
**Why it works:** {concept_pitch}
**Episode examples:**
1. {episode 1}
2. {episode 2}
3. {episode 3}

*(repeat for all series)*

---

## 🎯 Handoff to Spark (Ad Creative)

**Top hooks to test in ads:** {top hooks}
**ICP pain language that landed:** {pain_language}
**CTA language established:** {cta_language}
**Formats to test in paid ads:** {formats}

---

## 🔮 Assumptions
{assumptions — bullet list}
```

---

## 7. Post-build verification checklist

- [ ] `agent.py` runs: `python -X utf8 agent.py --help`
- [ ] `upstream_read()` handles lumen, scribe, and signal (3 agents)
- [ ] `validate_buzz_output()` is present and called in `main()`
- [ ] `ayrshare_schedule()` returns helpful error when key not set (not a crash)
- [ ] `buffer_schedule()` returns helpful error when token not set (not a crash)
- [ ] `flag_visual_request()` logs to stdout without crashing
- [ ] `max_turns` is set to at least 20 in the agent loop
- [ ] `strip_code_fences()` present
- [ ] `memory/`, `examples/`, `findings/` with `.gitkeep`
- [ ] `.env.example` documents all 7 keys
- [ ] README.md includes scheduling tool table and trigger phrase
- [ ] LEARNINGS.md initialized with Buzz-specific lessons
- [ ] `CLAUDE.md`, `system_prompt.xml`, `output_schema.xml` present (not recreated)
