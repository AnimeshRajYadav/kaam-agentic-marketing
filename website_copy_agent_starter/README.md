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
