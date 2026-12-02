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
