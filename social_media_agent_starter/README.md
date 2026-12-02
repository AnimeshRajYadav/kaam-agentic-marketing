# Buzz — Social Media Content Agent

Sub-agent #4 in the Marketing Department multi-agent system.
Produces full, platform-native post copy across LinkedIn, X, Instagram, and TikTok —
with hook scoring, content series concepts, and optional direct scheduling.

## What makes Buzz different from the other agents

Buzz is a creative director, not an analyst. Every post is a complete ready-to-publish
draft, not a content direction. Every hook gets scored. Content that doesn't meet the
bar gets rewritten, not included. The trend research phase ensures content is shaped
by what's actually working in the category right now.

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
