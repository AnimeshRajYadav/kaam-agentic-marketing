# AGENT_SPEC.md — Signal Build Specification
## Read this to build agent.py, requirements.txt, README.md, .env.example, LEARNINGS.md, and .gitignore

This file tells Claude Code exactly what to create for Signal (SEO & Content Strategy Agent).
Inherit every pattern from Lumen's `brand_strategy_agent_starter/agent.py` and Scribe's
`website_copy_agent_starter/agent.py` unless explicitly overridden here.

---

## Files to create in this folder

```
seo_content_agent_starter/
├── agent.py           ← PRIMARY BUILD TARGET (spec below)
├── requirements.txt   ← spec below
├── README.md          ← spec below
├── LEARNINGS.md       ← initialize as empty log (spec below)
├── .env.example       ← spec below
├── .gitignore         ← same as Lumen's and Scribe's
├── examples/          ← create empty folder with .gitkeep
├── memory/            ← create empty folder with .gitkeep
└── findings/          ← create empty folder with .gitkeep
```

CLAUDE.md, system_prompt.xml, and output_schema.xml are already provided — do NOT recreate them.

---

## 1. agent.py — Full Specification

### 1.1 Purpose
Reads a per-startup SEO intake file, calls an OpenRouter LLM with Signal's tools,
and produces an `<seo_strategy>` XML block matching output_schema.xml.
Signal is more research-intensive than Lumen or Scribe — it will make 5–15 Tavily calls
per run. Expect longer runtimes.

### 1.2 Inherit exactly from Lumen/Scribe (do not reinvent)

- `load_dotenv()` at the top of `main()`.
- `sys.stdout.reconfigure(encoding='utf-8')` — Windows UTF-8 fix.
- `strip_code_fences(text)` helper.
- `retry_on_429(client, **kwargs)` — exponential backoff (2s, 4s, 8s), max 3 retries per model, then next fallback model.
- `main()` fallback save — always save the last XML seen even if model forgot `memory_write`.
- `argparse` CLI: `python agent.py --intake <path>`.
- OpenRouter client: `openai.OpenAI(api_key=os.getenv("OPENROUTER_API_KEY"), base_url="https://openrouter.ai/api/v1")`.

### 1.3 Environment variables

```
OPENROUTER_API_KEY      required
OPENROUTER_MODEL        optional, default "openai/gpt-oss-120b:free"
TAVILY_API_KEY          required
FIRECRAWL_API_KEY       optional (stub if missing)
DATAFORSEO_LOGIN        optional — DataForSEO HTTP API login email
DATAFORSEO_PASSWORD     optional — DataForSEO HTTP API password
SERPAPI_KEY             optional — SerpAPI key
NOTION_API_KEY          optional (Claude Code handles Notion via MCP)
```

Fallback model list (same as Lumen/Scribe):
```python
FALLBACK_MODELS = [
    os.getenv("OPENROUTER_MODEL", "openai/gpt-oss-120b:free"),
    "meta-llama/llama-4-maverick:free",
    "google/gemma-3-27b-it:free",
    "mistralai/mistral-7b-instruct:free",
]
```

### 1.4 Tools — 8 tools (standard 6 + 2 optional volume tools)

```python
tools = [
    {
        "type": "function",
        "function": {
            "name": "tavily_search",
            "description": "Search the web to research keyword demand, SERP competition, competitor content, and trending topics in the startup's category.",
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
            "description": "Extract full content from a competitor article or SERP result URL. Use to understand what winning content looks like for a keyword.",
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
            "description": "Fallback scraper for JS-heavy competitor blog pages where tavily_extract returns thin content.",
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
            "name": "upstream_strategy_read",
            "description": "Read Lumen's brand strategy JSON for a startup slug. Also optionally reads Scribe's copy output.",
            "parameters": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string"},
                    "agent": {
                        "type": "string",
                        "enum": ["lumen", "scribe"],
                        "description": "Which upstream agent's memory to read. Default: lumen."
                    }
                },
                "required": ["slug"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "memory_read",
            "description": "Read Signal's prior SEO strategy output for a startup slug, if it exists.",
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
            "description": "Save Signal's seo_strategy XML output for a startup slug to memory/ folder.",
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
            "name": "dataseo_volume",
            "description": "Get real keyword search volume, CPC, and competition data from DataForSEO. Returns error if DATAFORSEO_LOGIN/PASSWORD not set.",
            "parameters": {
                "type": "object",
                "properties": {
                    "keywords": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of keywords to look up. Max 50 per call."
                    },
                    "location_code": {
                        "type": "integer",
                        "description": "DataForSEO location code. Default: 2840 (United States).",
                        "default": 2840
                    },
                    "language_code": {
                        "type": "string",
                        "default": "en"
                    }
                },
                "required": ["keywords"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "serpapi_volume",
            "description": "Get keyword data from SerpAPI. Returns error if SERPAPI_KEY not set.",
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {"type": "string"},
                    "location": {"type": "string", "default": "United States"},
                    "language": {"type": "string", "default": "en"}
                },
                "required": ["keyword"]
            }
        }
    }
]
```

### 1.5 Tool handler implementations

**`tavily_search(query, max_results=8)`** — same as Lumen/Scribe.

**`tavily_extract(url, include_raw_content=False)`** — same as Lumen/Scribe.

**`firecrawl_extract(url)`** — same as Lumen/Scribe.

**`upstream_strategy_read(slug, agent="lumen")`**
```python
def upstream_strategy_read(slug, agent="lumen"):
    if agent == "lumen":
        path = Path("../brand_strategy_agent_starter/memory") / f"{slug}.json"
    elif agent == "scribe":
        path = Path("../website_copy_agent_starter/memory") / f"{slug}.json"
    else:
        return json.dumps({"error": f"Unknown agent: {agent}"})
    
    if not path.exists():
        agent_label = "Lumen" if agent == "lumen" else "Scribe"
        return json.dumps({
            "error": f"No {agent_label} output found for slug '{slug}'.",
            "hint": f"Run {'lets use lumen' if agent == 'lumen' else 'lets use scribe'} first."
        })
    with open(path, "r", encoding="utf-8") as f:
        return f.read()
```

**`memory_read(slug)`** — same pattern as Scribe.

**`memory_write(slug, xml_content, metadata=None)`**
```python
def memory_write(slug, xml_content, metadata=None):
    path = Path("memory") / f"{slug}.json"
    payload = {
        "slug": slug,
        "agent": "signal",
        "generated_on": datetime.date.today().isoformat(),
        "xml": xml_content,
        "metadata": metadata or {}
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    with open("last_run.xml", "w", encoding="utf-8") as f:
        f.write(xml_content)
    return json.dumps({"status": "saved", "path": str(path)})
```

**`dataseo_volume(keywords, location_code=2840, language_code="en")`**
```python
def dataseo_volume(keywords, location_code=2840, language_code="en"):
    login = os.getenv("DATAFORSEO_LOGIN")
    password = os.getenv("DATAFORSEO_PASSWORD")
    if not login or not password:
        return json.dumps({
            "error": "DATAFORSEO_LOGIN or DATAFORSEO_PASSWORD not set in .env.",
            "hint": "Add credentials to .env or use tavily-inferred demand signals instead."
        })
    
    import requests
    from requests.auth import HTTPBasicAuth
    
    payload = [{
        "keywords": keywords,
        "location_code": location_code,
        "language_code": language_code
    }]
    
    try:
        response = requests.post(
            "https://api.dataforseo.com/v3/keywords_data/google_ads/search_volume/live",
            auth=HTTPBasicAuth(login, password),
            json=payload,
            timeout=30
        )
        response.raise_for_status()
        return json.dumps(response.json())
    except Exception as e:
        return json.dumps({"error": str(e)})
```

**`serpapi_volume(keyword, location="United States", language="en")`**
```python
def serpapi_volume(keyword, location, language):
    api_key = os.getenv("SERPAPI_KEY")
    if not api_key:
        return json.dumps({
            "error": "SERPAPI_KEY not set in .env.",
            "hint": "Add key to .env or use tavily-inferred signals instead."
        })
    
    import requests
    try:
        response = requests.get(
            "https://serpapi.com/search",
            params={
                "engine": "google_keyword_overview",
                "q": keyword,
                "location": location,
                "hl": language,
                "api_key": api_key
            },
            timeout=30
        )
        response.raise_for_status()
        return json.dumps(response.json())
    except Exception as e:
        return json.dumps({"error": str(e)})
```

### 1.6 User message scaffolding

```python
# Determine keyword_volume_mode from intake
keyword_volume_mode = "tavily-inferred"
if os.getenv("DATAFORSEO_LOGIN") and os.getenv("DATAFORSEO_PASSWORD"):
    keyword_volume_mode = "api"
    volume_api = "DataForSEO"
elif os.getenv("SERPAPI_KEY"):
    keyword_volume_mode = "api"
    volume_api = "SerpAPI"

user_message = f"""
You are Signal, the SEO & Content Strategy Agent.

Your input (brand strategy + SEO intake) is below:
<intake>
{intake_content}
</intake>

Keyword volume mode: {keyword_volume_mode}
{"Volume API available: " + volume_api if keyword_volume_mode == "api" else "No volume API configured — use tavily_search for demand signals only."}

IMPORTANT — your research process:
1. First call upstream_strategy_read (agent=lumen) to load the full brand strategy.
2. Call upstream_strategy_read (agent=scribe) to check for existing copy keywords (may return not_found, that's OK).
3. For each proposed topic cluster, run AT LEAST ONE tavily_search on a SERP research query
   (e.g. "best [category] tools 2026", "[ICP pain] solution", "[keyword] how to").
4. Extract 2–3 competitor content pages per pillar using tavily_extract to understand
   what winning content looks like.
5. If keyword_volume_mode is "api", call the appropriate volume tool for your keyword list.
6. Then produce the output XML.

Do not skip steps 3 and 4. Research first. Output second.

<must_pass_before_output>
1. Every keyword has an intent label (informational/navigational/commercial/transactional). ✓?
2. Every keyword has demand_signal (high/medium/low) with demand_basis — OR a volume figure labeled with API source and date. ✓?
3. If keyword_volume_mode is "tavily-inferred": are there ANY raw volume numbers in the output? If yes → remove them, replace with demand_signal + demand_basis.
4. Competition level for each cluster is based on actual SERP research, not guessed. ✓?
5. 30-day calendar post count matches the publishing cadence in intake. ✓?
6. Every calendar entry has: week, day_of_week, title, target_keyword, intent, format, word_count_target, content_pillar, primary_cta, brief_hook. ✓?
7. Avoid topics list was checked — none appear in output. ✓?
8. If Scribe has run: its primary/secondary keywords appear in the architecture. ✓?
9. freshness_note is present in meta. ✓?
10. assumptions block is present and populated. ✓?
11. Output begins with <seo_strategy> and ends with </seo_strategy>. No markdown fences. ✓?
Fix all failures before outputting. Do not output a partial fix.
</must_pass_before_output>

Begin your output now. Output only the XML. No preamble.
"""
```

### 1.7 System prompt loading — same as Lumen/Scribe

### 1.8 Main agentic loop — same pattern as Lumen/Scribe

Note: Signal will likely need more turns than Lumen/Scribe (more tool calls).
Set a higher max_turns if implementing one: at least 15.

### 1.9 Post-loop validation (add this to main(), unique to Signal)

After stripping code fences from the final response, run a quick sanity check:

```python
def validate_no_fabricated_volumes(xml_text, keyword_volume_mode):
    """
    If mode is tavily-inferred, check that no patterns like
    "12,000 searches" or "volume: 5400" or "CPC: $" appear in the output.
    These would be fabricated. Log a warning if found.
    """
    import re
    if keyword_volume_mode != "tavily-inferred":
        return  # API mode — real numbers are OK
    
    patterns = [
        r'\d{1,3},\d{3}\s*(searches|search volume)',
        r'volume:\s*\d+',
        r'CPC:\s*\$\d',
        r'monthly volume',
        r'search volume.*\d{3,}',
    ]
    warnings = []
    for pattern in patterns:
        matches = re.findall(pattern, xml_text, re.IGNORECASE)
        if matches:
            warnings.append(f"Possible fabricated volume data: {matches[:3]}")
    
    if warnings:
        print("\n⚠️  VOLUME FABRICATION WARNING:")
        for w in warnings:
            print(f"   {w}")
        print("   Review output carefully before using. Consider a retry.\n")
```

Call this in `main()` after getting the final XML, before saving.

---

## 2. requirements.txt

```
openai>=1.0.0
tavily-python>=0.3.0
python-dotenv>=1.0.0
requests>=2.31.0
```

(DataForSEO and SerpAPI use `requests` — no extra SDK needed.)

---

## 3. .env.example

```
# OpenRouter — get key at openrouter.ai
OPENROUTER_API_KEY=your_key_here
OPENROUTER_MODEL=openai/gpt-oss-120b:free
# Fallbacks: meta-llama/llama-4-maverick:free | google/gemma-3-27b-it:free | mistralai/mistral-7b-instruct:free

# Tavily — required (free: 1000/month at tavily.com)
TAVILY_API_KEY=your_key_here

# Firecrawl — optional fallback scraper (free: 500/month)
FIRECRAWL_API_KEY=

# DataForSEO — optional keyword volume API (trial available at dataforseo.com)
# If set, agent switches from "tavily-inferred" to "api" mode automatically.
DATAFORSEO_LOGIN=
DATAFORSEO_PASSWORD=

# SerpAPI — optional alternative volume source (free: 100/month at serpapi.com)
# Only used if DataForSEO is not configured.
SERPAPI_KEY=

# Notion — optional; Claude Code handles Notion uploads via MCP
NOTION_API_KEY=
```

---

## 4. README.md content

```markdown
# Signal — SEO & Content Strategy Agent

Sub-agent #3 in the Marketing Department multi-agent system.
Turns Lumen's brand strategy into a keyword architecture, content pillars, and a 30-day content calendar.

## Prerequisites

1. Python 3.9+
2. Lumen must have already run: `../brand_strategy_agent_starter/memory/<slug>.json` must exist.
3. Scribe is optional but recommended: Signal aligns its keyword architecture with Scribe's copy.
4. API keys in `.env` (copy from `.env.example`).

## Keyword Volume Modes

| Mode | What you get | How to activate |
|---|---|---|
| **tavily-inferred** (default) | Demand signals (high/medium/low) with research basis | Default — no extra key needed |
| **api (DataForSEO)** | Real monthly volumes, CPC, competition scores | Add DATAFORSEO_LOGIN + DATAFORSEO_PASSWORD to .env |
| **api (SerpAPI)** | Real SERP data + estimated volumes | Add SERPAPI_KEY to .env |

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
# Add your keys to .env
```

## Running

Trigger from Claude Code with: `lets use signal`
Claude Code handles intake, writes the intake file, and runs the agent.

Manual run (advanced):
```bash
python -X utf8 agent.py --intake examples/mystartup_seo_intake.md
```

## Output files

| File | Description |
|---|---|
| `memory/<slug>.json` | Persistent SEO strategy (downstream agents read this) |
| `last_run.xml` | Most recent XML output |
| `findings/<slug>_<date>.md` | Human-readable SEO report with calendar |

## Trigger phrase

`lets use signal`
```

---

## 5. LEARNINGS.md initial content

```markdown
# LEARNINGS.md — Signal (SEO & Content Strategy Agent)

> Read this at the start of every Claude Code session in this folder.
> Append one entry per run. Modify agent only per the 3-criteria rule in CLAUDE.md.

## Inherited learnings from Lumen + Scribe (apply from day 1)

- Free models follow user-message checklists better than system-prompt rules.
- Fabricated numbers are the #1 risk. For Signal: NEVER invent search volumes. This is the most tempting failure mode for an SEO agent.
- Semantic word-avoid: concept-level, not string-match.
- Real scraping beats snippets — extract competitor content pages, not just search snippets.
- OpenRouter 429s: retry-with-backoff. Multiple model fallbacks.
- Windows UTF-8: python -X utf8.
- Models forget memory_write. Fallback save in main() always.
- Models wrap output in markdown fences. strip_code_fences() required.
- MCQ intake only. No template-fill.
- Signal-specific: run the validate_no_fabricated_volumes() check after every run.
- Signal-specific: more research tool calls = better output. Don't let the model skip SERP research.

---

<!-- New run entries go below this line. -->
<!-- ## Run — {slug} — {YYYY-MM-DD}         -->
<!-- Model: | Volume mode: | Worked well: | Was weak: | Modified agent: Y/N (what) -->
```

---

## 6. Findings report template

When Claude Code generates `findings/{slug}_{date}.md`, use this structure:

```markdown
# SEO & Content Strategy — {Startup Name}
**Generated:** {date} | **Agent:** Signal v1.0 | **Volume mode:** {tavily-inferred | api}

---

## Content Pillars

### Pillar 1: {name}
{description}
**Pillar page:** "{pillar_page_title}" targeting `{pillar_page_keyword}`

*(repeat for all pillars)*

---

## Topic Clusters & Keywords

### Cluster 1: {seed_keyword}
**Competition:** {competition} — {competition_basis}

| Keyword | Intent | Demand | Content Type | Quick Win? |
|---|---|---|---|---|
| {phrase} | {intent} | {demand_signal} | {content_type_match} | {quick_win} |
*(rows per keyword)*

*(repeat for all clusters)*

---

## Quick Wins (Start Here)

| Rank | Keyword | Intent | Demand | Competition | Recommended Format | Why First |
|---|---|---|---|---|---|---|
*(5 rows)*

---

## 30-Day Content Calendar

**Cadence:** {cadence} | **Total pieces:** {total_pieces}

| Week | Day | Title | Target Keyword | Format | Pillar | CTA |
|---|---|---|---|---|---|---|
*(rows per entry)*

---

## Internal Linking Strategy

{overview}

| From | To | Reason | Anchor Text |
|---|---|---|---|
*(rows per link_rule)*

---

## Data Confidence

**Mode:** {mode}
**What's solid:** {what_is_solid}
**What's directional:** {what_is_directional}
**To improve:** {upgrade_path}

---

## Assumptions
{assumptions — bullet list}
```

---

## 7. Post-build verification checklist for Claude Code

After creating all files, verify:
- [ ] `agent.py` runs without import errors: `python -X utf8 agent.py --help`
- [ ] `strip_code_fences()` is present
- [ ] `validate_no_fabricated_volumes()` is present and called in `main()`
- [ ] `upstream_strategy_read()` handles both `agent="lumen"` and `agent="scribe"`
- [ ] `dataseo_volume()` returns a helpful error when credentials not set (not a crash)
- [ ] `serpapi_volume()` returns a helpful error when key not set (not a crash)
- [ ] `memory/`, `examples/`, `findings/` exist with `.gitkeep`
- [ ] `.env.example` has all 8 variables documented
- [ ] README.md includes the keyword volume mode table and trigger phrase
- [ ] LEARNINGS.md is initialized with inherited lessons
- [ ] `system_prompt.xml` and `output_schema.xml` are present (provided — not recreated)
- [ ] `CLAUDE.md` is present (provided — not recreated)
