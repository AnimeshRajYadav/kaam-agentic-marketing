# Spark - Ad Creative & Performance Agent

Sub-agent #5 in the Marketing Department multi-agent system. Designs
test-structured paid advertising experiments across Meta, Google, LinkedIn, and
TikTok. Spark is a performance marketer - every ad exists inside a hypothesis,
not a brief.

## What's different about Spark vs other agents

Every other agent makes things. Spark designs experiments.

Output is always: **hypothesis -> variants -> budget -> success metrics -> kill
criteria.** Character counts are enforced automatically. Performance
projections require sources. Message-match against Scribe's landing page is
mandatory for every ad set.

`validate_spark_output()` is the strictest validator in the system - it catches
fabricated CTR/ROAS guarantees, over-the-limit Google/Meta headlines,
incomplete test structures, and micro-budget multi-platform splits.

## Prerequisites

1. Python 3.9+
2. **Lumen + Scribe must have run.** Scribe's landing page is required for
   message-match checking. Without it Spark cannot score how well an ad set
   aligns with the destination.
3. **Signal and Buzz are optional but significantly improve output quality.**
   Signal anchors search-ad keyword targeting. Buzz pre-filters organic hooks
   with `spark_ad_potential` ratings.

## Optional: Ad Platform MCP Connections

Spark itself never touches a live ad account. It flags pushes via
`flag_platform_push()` and Claude Code executes the actual MCP calls after
explicit user approval in chat.

| Tool | Coverage | Install |
|---|---|---|
| **Pipeboard MCP** (recommended, free) | Meta + Google + TikTok + Snap + Reddit | https://pipeboard.co - single token, three MCP URLs in `.env` |
| **Meta Ads MCP** (official) | Facebook + Instagram, 29 tools, free beta | `npm install -g meta-ads-mcp` + `META_ACCESS_TOKEN` |
| **Adspirer** (best all-in-one) | Google + Meta + LinkedIn + TikTok, 200+ tools | https://adspirer.com -> Claude Code plugin |
| **Google Ads MCP** (official, read-only) | Pull performance data only | https://github.com/googleads/google-ads-mcp |

This repo's `.env.example` includes Pipeboard URL placeholders ready to wire
up - one API key, three platforms.

## Optional: Visual Generation MCPs

Spark flags visual requests via `flag_visual_request()`. Claude Code handles
the generation after explicit user approval.

| Tool | Output | Status |
|---|---|---|
| **Higgsfield MCP** | Video ads (hooks, reels, UGC clips) | Connected |
| **Bloom MCP** | Static image ads with brand colors | Connected |

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
# Fill in OPENROUTER_API_KEY and TAVILY_API_KEY at minimum.
```

## Run

Spark expects an intake markdown file with `slug:`, `platform:`, and
`budget_tier:` fields plus campaign goals (see CLAUDE.md's MCQ flow for the
shape).

```bash
python -X utf8 agent.py --intake examples/<slug>_ads_intake.md
```

Output:
- `memory/<slug>.json` - full XML + metadata for downstream agents
- `last_run.xml` - the raw `<ad_campaign>` block for inspection
- A SPARK VALIDATION REPORT printed to stderr listing any errors / warnings

## Trigger phrase

`lets use spark`

Claude Code reads `CLAUDE.md` in this folder on session start and follows the
MCQ intake flow described there. You do not invoke `agent.py` directly during
normal use - Claude Code does that for you.
