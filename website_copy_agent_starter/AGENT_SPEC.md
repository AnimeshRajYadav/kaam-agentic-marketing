# AGENT_SPEC.md — Scribe Build Specification
## Read this to build agent.py, requirements.txt, README.md, .env.example, LEARNINGS.md, and .gitignore

This file tells Claude Code exactly what to create for the Scribe (Website Copywriting Agent).
Follow every detail. Inherit every pattern from Lumen's `brand_strategy_agent_starter/agent.py`
unless explicitly overridden here.

---

## Files to create in this folder

```
website_copy_agent_starter/
├── agent.py           ← PRIMARY BUILD TARGET (spec below)
├── requirements.txt   ← spec below
├── README.md          ← spec below
├── LEARNINGS.md       ← initialize as empty log (spec below)
├── .env.example       ← spec below
├── .gitignore         ← same as Lumen's
├── examples/          ← create empty folder (with .gitkeep)
├── memory/            ← create empty folder (with .gitkeep)
└── findings/          ← create empty folder (with .gitkeep)
```

CLAUDE.md, system_prompt.xml, and output_schema.xml are already provided — do NOT recreate them.

---

## 1. agent.py — Full Specification

### 1.1 Purpose
Reads a per-startup intake file, calls an OpenRouter LLM with Scribe's tools,
and produces a `<website_copy>` XML block matching output_schema.xml.

### 1.2 Inherit exactly from Lumen's agent.py (do not reinvent)

- `load_dotenv()` call at the top of `main()` — auto-loads `.env`, no shell prep needed.
- `sys.stdout.reconfigure(encoding='utf-8')` — Windows UTF-8 fix. Keep it.
- `strip_code_fences(text)` helper — strips ```xml ... ``` and ``` ... ``` wrappers.
- `retry_on_429(client, **kwargs)` or equivalent — exponential backoff (2s, 4s, 8s), max 3 retries per model, then switches to next model in `FALLBACK_MODELS` list.
- `main()` fallback save: after the agent loop, always save the last XML seen even if the model forgot to call `memory_write`. Never trust the model to save its own output.
- `argparse` CLI: `python agent.py --intake <path_to_intake_file>`.
- OpenRouter client: `openai.OpenAI(api_key=os.getenv("OPENROUTER_API_KEY"), base_url="https://openrouter.ai/api/v1")`.

### 1.3 Environment variables (read from .env via load_dotenv)

```
OPENROUTER_API_KEY    required
OPENROUTER_MODEL      optional, default "openai/gpt-oss-120b:free"
TAVILY_API_KEY        required
FIRECRAWL_API_KEY     optional (stub if missing)
NOTION_API_KEY        optional (stub if missing — Claude Code handles Notion via MCP)
```

Fallback model list (try in order on 429 or empty response):
```python
FALLBACK_MODELS = [
    os.getenv("OPENROUTER_MODEL", "openai/gpt-oss-120b:free"),
    "meta-llama/llama-4-maverick:free",
    "google/gemma-3-27b-it:free",
    "mistralai/mistral-7b-instruct:free",
]
```

### 1.4 Tools — exactly these 6, same signatures as Lumen

```python
tools = [
    {
        "type": "function",
        "function": {
            "name": "tavily_search",
            "description": "Search the web for landing page best practices, category research, or competitor copy patterns.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query"},
                    "max_results": {"type": "integer", "default": 5}
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "tavily_extract",
            "description": "Extract full text content from a URL. Use for competitor landing pages or reference sites.",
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
            "description": "Fallback scraper for JS-heavy sites where tavily_extract returns thin content. Returns error string if FIRECRAWL_API_KEY not set.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string"}
                },
                "required": ["url"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "upstream_strategy_read",
            "description": "Read the brand strategy JSON produced by Lumen for a given startup slug. Returns the full JSON including the raw XML.",
            "parameters": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string", "description": "Startup slug, e.g. 'embercoffee'"}
                },
                "required": ["slug"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "memory_read",
            "description": "Read Scribe's prior website copy output for a given startup slug, if it exists.",
            "parameters": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string"}
                },
                "required": ["slug"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "memory_write",
            "description": "Save Scribe's website copy XML output for a startup slug to the memory/ folder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string"},
                    "xml_content": {"type": "string", "description": "The full <website_copy> XML block."},
                    "metadata": {"type": "object", "description": "Optional: model used, run date, page_goal."}
                },
                "required": ["slug", "xml_content"]
            }
        }
    }
]
```

### 1.5 Tool handler implementations

**`tavily_search(query, max_results=5)`**
```python
from tavily import TavilyClient
client = TavilyClient(api_key=os.getenv("TAVILY_API_KEY"))
results = client.search(query, max_results=max_results)
return json.dumps(results.get("results", []))
```

**`tavily_extract(url, include_raw_content=False)`**
```python
client = TavilyClient(api_key=os.getenv("TAVILY_API_KEY"))
result = client.extract(urls=[url])
return json.dumps(result)
```

**`firecrawl_extract(url)`**
```python
api_key = os.getenv("FIRECRAWL_API_KEY")
if not api_key:
    return json.dumps({"error": "FIRECRAWL_API_KEY not set. Skipping firecrawl_extract."})
# Use requests to call Firecrawl API (same as Lumen — copy the implementation)
```

**`upstream_strategy_read(slug)`**
```python
path = Path("../brand_strategy_agent_starter/memory") / f"{slug}.json"
if not path.exists():
    return json.dumps({"error": f"No Lumen strategy found for slug '{slug}'. Run Lumen first."})
with open(path, "r", encoding="utf-8") as f:
    return f.read()
```

**`memory_read(slug)`**
```python
path = Path("memory") / f"{slug}.json"
if not path.exists():
    return json.dumps({"status": "no_prior_run", "slug": slug})
with open(path, "r", encoding="utf-8") as f:
    return f.read()
```

**`memory_write(slug, xml_content, metadata=None)`**
```python
path = Path("memory") / f"{slug}.json"
payload = {
    "slug": slug,
    "agent": "scribe",
    "generated_on": datetime.date.today().isoformat(),
    "xml": xml_content,
    "metadata": metadata or {}
}
with open(path, "w", encoding="utf-8") as f:
    json.dump(payload, f, indent=2, ensure_ascii=False)
# Also overwrite last_run.xml
with open("last_run.xml", "w", encoding="utf-8") as f:
    f.write(xml_content)
return json.dumps({"status": "saved", "path": str(path)})
```

### 1.6 User message scaffolding

The user message passed to the LLM must include:

```python
user_message = f"""
You are Scribe, the Website Copywriting Agent.

Your input (brand strategy + intake) is below:
<intake>
{intake_content}
</intake>

Your task: Produce a complete <website_copy> XML block matching the output schema.
Read the system prompt rules carefully. Then follow this checklist before outputting:

<must_pass_before_output>
1. Hero ≤ 10 words — count them manually.
2. Subhead ≤ 25 words — count them manually.
3. Primary CTA ≤ 5 words — count them manually.
4. Meta description ≤ 160 characters — count them manually.
5. Every number in the output: does it come from intake proof or cited strategy? If not → remove or qualify it.
6. Are any customer names or quotes invented? If yes → replace with PROOF GAP block.
7. Check each word in dont_words (and synonyms): are any present in the copy? If yes → fix before output.
8. Does every value_props section have a strategic_anchor? If not → add it.
9. Does output begin with <website_copy> and end with </website_copy> with no markdown fences? If not → fix.
10. Is <assumptions> block present and populated? If not → add it.
All 10 must pass. Fix failures before outputting.
</must_pass_before_output>

Begin your output now. Output only the XML. No preamble.
"""
```

### 1.7 System prompt loading

```python
with open("system_prompt.xml", "r", encoding="utf-8") as f:
    system_prompt = f.read()
```

### 1.8 Intake file loading

```python
parser = argparse.ArgumentParser()
parser.add_argument("--intake", required=True, help="Path to intake .md file")
args = parser.parse_args()

with open(args.intake, "r", encoding="utf-8") as f:
    intake_content = f.read()
```

### 1.9 Main loop

Use the same agentic loop pattern as Lumen:
1. Call LLM with system prompt + user message + tools.
2. If response has tool_calls: dispatch each, append results, call LLM again.
3. Repeat until no tool_calls (final text response).
4. Strip code fences from final response.
5. If final response doesn't start with `<website_copy>`: log a warning, but still save what was returned.
6. Fallback save in `main()` regardless of whether `memory_write` was called by the model.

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
# OpenRouter — get key at openrouter.ai
OPENROUTER_API_KEY=your_key_here

# Model — override if default rate-limits too aggressively
# Default: openai/gpt-oss-120b:free
# Fallbacks: meta-llama/llama-4-maverick:free | google/gemma-3-27b-it:free | mistralai/mistral-7b-instruct:free
OPENROUTER_MODEL=openai/gpt-oss-120b:free

# Tavily — get key at tavily.com (free: 1000 searches/month)
TAVILY_API_KEY=your_key_here

# Firecrawl — optional fallback scraper (free: 500 pages/month)
# Leave blank to disable — agent will skip firecrawl_extract calls
FIRECRAWL_API_KEY=

# Notion — optional; Claude Code uploads findings via MCP, not agent.py
# Only needed if you want agent.py to post to Notion directly
NOTION_API_KEY=
```

---

## 4. README.md content

```markdown
# Scribe — Website Copywriting Agent

Sub-agent #2 in the Marketing Department multi-agent system.
Turns Lumen's brand strategy into a complete landing-page copy package.

## Prerequisites

1. Python 3.9+
2. Lumen has already run on the startup: `../brand_strategy_agent_starter/memory/<slug>.json` must exist.
3. API keys in `.env` (copy from `.env.example`).

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
# Add your keys to .env
```

## Running

Trigger from Claude Code with: `lets use scribe`
Claude Code will handle intake, write the intake file, and run the agent.

Manual run (advanced):
```bash
python -X utf8 agent.py --intake examples/mystartup_copy_intake.md
```

## Output files

| File | Description |
|---|---|
| `memory/<slug>.json` | Persistent copy output (downstream agents read this) |
| `last_run.xml` | Most recent XML output |
| `findings/<slug>_<date>.md` | Human-readable copy report |

## Trigger phrase

`lets use scribe` — Claude Code detects this and runs the full intake + agent flow.
```

---

## 5. LEARNINGS.md initial content

```markdown
# LEARNINGS.md — Scribe (Website Copywriting Agent)

> Read this at the start of every Claude Code session in this folder.
> Append one entry per run. Modify agent only per the 3-criteria rule in CLAUDE.md.

## Inherited learnings from Lumen (apply from day 1)

- Free models follow user-message checklists better than system-prompt rules. Keep must_pass_before_output in user message.
- Fabricated numbers are the #1 failure mode. Hero copy and social proof are highest risk for Scribe.
- Semantic word-avoid: models route around literal bans. Check synonyms too.
- Models forget memory_write. Fallback save in main() is non-negotiable.
- Models wrap output in markdown fences. strip_code_fences() must run before save.
- MCQ intake only. No template-fill.

---

<!-- New run entries go below this line. Format: -->
<!-- ## Run — {slug} — {YYYY-MM-DD}              -->
<!-- Model: | Worked well: | Was weak: | Modified agent: Y/N (what) -->
```

---

## 6. Findings report template

When Claude Code generates `findings/{slug}_{date}.md`, use this structure:

```markdown
# Website Copy — {Startup Name}
**Generated:** {date} | **Agent:** Scribe v1.0 | **Page goal:** {goal}

---

## Hero Section
**Headline:** {hero}
**Subheadline:** {subhead}
**Primary CTA:** {primary_cta}
**Secondary CTA:** {secondary_cta} *(if present)*

---

## Value Proposition Sections

### {section_heading_1}
{body}
**Proof:** {proof}

### {section_heading_2}
{body}
**Proof:** {proof}

*(repeat for all sections)*

---

## Social Proof
{section_heading}
{testimonials or proof_gap_block}

---

## FAQ
**{question 1}**
{answer}

*(repeat for all 5+)*

---

## SEO Meta
- **Meta description** ({char_count} chars): {meta_description}
- **OG title:** {og_title}
- **Primary keyword:** {primary_keyword}

---

## Proof Gaps (action checklist)
{proof_gaps_summary — formatted as checkbox list}

---

## Copy Audit
**Tone check:** {tone_check}
**Word-avoid:** {word_avoid_check}

---

## Assumptions
{assumptions — formatted as bullet list}
```

---

## 7. .gitignore

Same as Lumen's — ensure these are excluded:
```
.env
memory/
last_run.xml
__pycache__/
*.pyc
.DS_Store
```

---

## Post-build verification checklist for Claude Code

After creating all files, verify:
- [ ] `agent.py` runs without import errors: `python -X utf8 agent.py --help`
- [ ] `strip_code_fences()` function is present in agent.py
- [ ] `upstream_strategy_read` correctly resolves path relative to this folder
- [ ] `memory/`, `examples/`, `findings/` directories exist (with .gitkeep)
- [ ] `.env.example` has all 5 keys documented
- [ ] README.md includes the trigger phrase
- [ ] LEARNINGS.md is initialized with inherited lessons
- [ ] `system_prompt.xml` and `output_schema.xml` are present (provided, not recreated)
- [ ] `CLAUDE.md` is present (provided, not recreated)
