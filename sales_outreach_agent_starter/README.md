# Reach - Sales Outreach Agent

Sub-agent #6 and the last specialized agent before the orchestrator. Reach is
different from every other agent in this system: it writes to **one person**,
not an audience.

Output is a complete sales playbook: 5-touch multichannel sequence (email +
LinkedIn + voicemail), objection-handling cheatsheet, trigger-event templates,
compliance documentation, and sending recommendations.

## What's different about Reach

- Every other agent creates content for groups. Reach creates messages for
  individuals.
- Every touch has a unique angle - **no "just following up"** anywhere in the
  sequence.
- **Compliance is baked in before the first word is written**, not added at
  the end. CAN-SPAM, GDPR, CASL, and LinkedIn policies are all handled.
- The breakup email (touch 5) is often the highest-performing touch — by
  design.

`validate_reach_output()` is compliance-grade: it catches missing unsubscribe
links, over-limit subject lines, over-limit LinkedIn copy, missing GDPR
legitimate-interest basis, missing CASL consent basis, inconsistent
placeholder formats, and bad voicemail word counts.

## Prerequisites

1. Python 3.9+
2. **Lumen must have run.** Reach reads `icp.language_they_use`, triggers, and
   objections from Lumen's memory.
3. Scribe, Buzz, and Spark are optional but significantly improve subject
   lines and proof hooks.

## Optional: Outreach Tool MCP Connections

Reach itself never sends an email or pushes to a CRM. It flags intent via
`flag_crm_push()` and Claude Code executes through these MCPs **only after
explicit user approval in chat.**

| Tool | Coverage | Install |
|---|---|---|
| **Gmail MCP** (already connected via claude.ai) | Draft personalized emails | Already live |
| **HubSpot MCP** (user-scope, already wired) | Read contacts/deals, log activity, enroll sequences | `claude mcp add hubspot --scope user --env PRIVATE_APP_ACCESS_TOKEN=pat-na2-... -- npx -y @hubspot/mcp-server` |
| **Apollo MCP** | 300M+ prospect database, enrichment, sequence sending | Add via claude.ai connector directory (OAuth, free plan supported) |
| **Salesforge MCP** | Email + LinkedIn multichannel sequences, deliverability built-in | salesforge.ai -> Claude Code |
| **Amplemarket MCP** | ICP search, contact enrichment, buying signals | `claude mcp add amplemarket --scope user --transport http https://mcp.amplemarket.com/mcp` |

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
# Fill in OPENROUTER_API_KEY and TAVILY_API_KEY at minimum.
```

## Run

Reach expects an intake markdown file with `slug:`, prospect type,
`compliance_regime:`, channels, and primary ask (see CLAUDE.md's MCQ flow for
the exact shape).

```bash
python -X utf8 agent.py --intake examples/<slug>_outreach_intake.md
```

Output:
- `memory/<slug>.json` - full XML + metadata for downstream agents
- `last_run.xml` - the raw `<outreach_sequence>` block
- A REACH VALIDATION REPORT printed to stderr listing any compliance errors

## Trigger phrase

`lets use reach`

Claude Code reads `CLAUDE.md` in this folder on session start and follows the
MCQ intake flow described there. You do not invoke `agent.py` directly during
normal use.

## Compliance note

Reach generates sequences for CAN-SPAM (US), GDPR (EU/UK), CASL (Canada), and
mixed multi-region setups. The `compliance_check()` tool returns the full
requirements list per regime - these are real legal obligations, not
guidelines. Always verify the compliance documentation with a legal advisor
before running large outbound campaigns, especially in EU/UK or Canada
(maximum fines: EUR 20M / CAD 10M / USD 50K per email respectively).
