# Brand Strategy Agent

The first agent in a multi-agent marketing system for startup websites. Turns rough product ideas into ICP, positioning, messaging pillars, tone rules, and competitor gaps that downstream agents (website copy, social, SEO, ads, outreach) consume directly.

## Files

| File | Purpose |
| --- | --- |
| `CLAUDE.md` | Agent definition — identity, scope, principles, rules. |
| `WORKFLOW.md` | The six-phase workflow. |
| `AGENT_CONTRACT.md` | Inputs, outputs, handoff targets, non-goals. |
| `system_prompt.xml` | The exact system prompt loaded at runtime. |
| `intake_template.md` | Per-startup intake form. |
| `output_schema.xml` | Canonical output shape downstream agents parse. |
| `agent.py` | Runnable entrypoint. |
| `examples/lumen_ai_intake.md` | A test startup to run on day one. |
| `memory/` | Per-startup persisted strategy, keyed by slugified `startup_name`. |

## Setup

This agent runs on **OpenRouter** with free models — no paid API needed. OpenRouter is an OpenAI-compatible gateway, so the code uses the standard `openai` SDK pointed at OpenRouter's base URL.

```bash
pip install -r requirements.txt

# Required — get a free key at https://openrouter.ai/keys
export OPENROUTER_API_KEY=sk-or-v1-...

# Recommended — get a free key at https://app.tavily.com (1000 free searches / month)
# Without it the agent skips research and labels more assumptions.
export TAVILY_API_KEY=tvly-...

# Optional — pick any free OpenRouter model. Default is llama-3.3-70b-instruct:free.
# Other free models that support tool calling:
#   deepseek/deepseek-v4-flash:free
#   qwen/qwen3-next-80b-a3b-instruct:free
#   openai/gpt-oss-120b:free
#   z-ai/glm-4.5-air:free
export OPENROUTER_MODEL=meta-llama/llama-3.3-70b-instruct:free

# Optional — stronger scraper for JS-heavy competitor sites. Free tier 500 pages/month.
# Sign up at https://firecrawl.dev/ to get a key. Without it, the agent uses tavily_extract only.
export FIRECRAWL_API_KEY=fc-...
```

PowerShell equivalent:

```powershell
$env:OPENROUTER_API_KEY = "sk-or-v1-..."
$env:TAVILY_API_KEY     = "tvly-..."
$env:OPENROUTER_MODEL   = "deepseek/deepseek-chat-v3.1:free"
```

## Run

```bash
python agent.py --intake examples/lumen_ai_intake.md --startup-name "Lumen AI"
```

The agent will:

1. `memory_read` for prior strategy under that name.
2. `tavily_search` the category and each named competitor.
3. Draft the full `<brand_strategy>` per `output_schema.xml`.
4. `memory_write` the final XML to `memory/lumen-ai.json`.
5. Print the final XML to stdout.

Per-turn token usage prints to stderr so you can see what the run is costing in tokens (the free models cost $0, but tracking still helps you stay under per-minute / per-day rate limits).

### Free-tier notes

- OpenRouter free models typically allow ~20 requests/minute and have a daily quota. A single brand-strategy run is 3–6 model turns, so you can comfortably do dozens of runs per day.
- Some free models throttle harder than others. If you hit a 429, switch `OPENROUTER_MODEL` to another free model from the list above and re-run.
- Free models generally don't support prompt caching, so each run pays the full system-prompt tokens. The system prompt is small (~2KB), so this is fine.

## Run it on your own startup

1. Copy `intake_template.md` to `my_startup_intake.md` and fill it in.
2. `python agent.py --intake my_startup_intake.md --startup-name "My Startup"`.
3. Re-run later to refine — `memory_read` will pull the prior version and the agent will explain what changed.

## Wiring the other recommended connectors

`agent.py` ships with stubs for Firecrawl, Notion, Google Sheets, and Supabase. To wire any of them:

1. Implement the stub function at the bottom of `agent.py`.
2. Add a tool entry to `TOOLS` describing it.
3. Register the function in `TOOL_DISPATCH`.

No other changes needed — the agent loop will pick the tool up automatically.

Suggested order:

- **Firecrawl** — when you want the agent to actually read competitor sites instead of relying on Tavily snippets.
- **Notion** — when you want strategies visible to the team, not just on disk.
- **Sheets** — when you want a side-by-side competitor comparison table.
- **Supabase / Postgres** — when you outgrow local JSON and want one shared memory across machines and agents.

## Handoff to other agents

The `<handoff>` section of the output is the contract. Each downstream agent reads only what is addressed to it:

- Website Copywriting Agent → hero, subhead, section themes, CTAs.
- Social Media Content Agent → angles, voice, hashtag direction.
- SEO & Content Strategy Agent → topic clusters, primary keywords.
- Ad Creative & Performance Agent → three hook variants.
- Sales Outreach Agent → trigger events, opener, value line, soft CTA.

Keep that section stable across runs — downstream agents depend on its shape.
