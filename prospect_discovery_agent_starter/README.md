# Scout — Prospect Discovery & Lead Scoring Agent

**Sub-agent #9 in the KAAM Marketing Department.** Added 2026-05-29.

Scout is the missing piece between "we know our ICP" (Lumen) and "we have a list to email" (Reach). It reads Lumen's brand strategy, pulls candidate prospects from Apollo, enriches each with Tavily-verified trigger events, dedupes against HubSpot, and ships a ranked list of contactable prospects to Reach.

---

## What Scout actually does

1. Reads `../brand_strategy_agent_starter/memory/<slug>.json` for Lumen's ICP
2. Asks 5-7 MCQ questions (geo, company size, funding stage, job titles, trigger priorities, volume cap, HubSpot dedupe Y/N)
3. Builds an Apollo search payload deterministically from ICP + filters
4. Calls Apollo `mixed_people/search` (paginates up to volume cap × 1.5 for scoring buffer)
5. For each candidate, calls Tavily to verify trigger events (funding / hiring / PMF) — only counts triggers within 180-day window with a real source URL + date
6. Optionally calls HubSpot `crm/v3/objects/contacts/search` to dedupe against existing contacts
7. Scores each prospect 0-10 across 4 deterministic criteria:
   - ICP fit (0-3): title + size + industry matches
   - Trigger recency (0-3): ≤30d=3, 31-90d=2, 91-180d=1, else 0
   - Contactability (0-2): email + LinkedIn URL both present?
   - Brand interaction (0-2): v1 ships at 0; wire upstream signal in v2
8. Writes ranked output: `memory/<slug>.json` (full XML), `last_run.xml`, `findings/<slug>_<date>.csv` (Apollo-compatible)
9. Hands off the approved list to Reach via the `<handoff>` block in the XML

## Setup

```powershell
# 1. Install dependencies
pip install -r requirements.txt

# 2. Copy and fill .env
cp .env.example .env
# Edit .env to set APOLLO_API_KEY (required), TAVILY_API_KEY (required for triggers),
# and optionally HUBSPOT_API_KEY (for dedupe).

# 3. Confirm Lumen has run on the target startup
ls ../brand_strategy_agent_starter/memory/   # should show <slug>.json

# 4. Write an intake file (or let Claude Code's MCQ flow generate one)
# Example template: examples/northwindstudio_prospect_intake.md
```

## Run

```powershell
# Standalone, from the agent folder:
python -X utf8 agent.py --intake examples/northwindstudio_prospect_intake.md

# Or via Claude Code's MCQ orchestration:
# "lets use scout"
```

A full run takes 2-4 minutes for ~50 prospects (Apollo paginates, Tavily fires once per company for trigger verification).

## Output artifacts

| File | What's in it |
|---|---|
| `memory/<slug>.json` | Full XML payload + run metadata |
| `last_run.xml` | Most recent XML output, raw |
| `findings/<slug>_<date>.csv` | Apollo-compatible CSV (rank, name, email, LinkedIn, trigger, score, rationale, flags) |
| `findings/<slug>_<date>.md` | Human-readable findings markdown (written by Claude Code orchestrator, NOT by agent.py — generated post-run) |

## Fallback modes (degrade gracefully)

| If missing | Behavior |
|---|---|
| `APOLLO_API_KEY` | Skips prospect search. Use `lets use lumen` to refresh ICP, then provide a manual prospect list instead. |
| `TAVILY_API_KEY` | Trigger events skipped. Every prospect gets `trigger_recency = 0`. ICP fit + contactability still scored. |
| `HUBSPOT_API_KEY` | Dedupe skipped. May surface contacts already in your CRM. |
| `NEVERBOUNCE_API_KEY` | Email deliverability not verified. Format-only check. Findings flag the recommendation. |
| `OPENROUTER_API_KEY` | v1 doesn't use this. v2 will, for LLM-side rationale enrichment. |

## How Scout fits in the Marketing Department dep graph

```
Lumen (ICP, required)
   ↓
Scout (prospect discovery)   ← NEW
   ↓
Reach (sequence personalization + Gmail Draft creation)
```

When you run `lets use main` for a full campaign, Scout fires after Lumen + Reach has its sequence templates ready, and feeds Reach's prospect list before the per-prospect approval gate.

Standalone trigger: `lets use scout`.

## Gotchas

- **Apollo rate limits.** Free tier is 10 requests/minute and 100 credits/month. A 50-prospect run burns ~3-4 credits (one search per page + a few enrichments). If you hit 429s, the script backs off automatically.
- **Tavily quota.** Trigger detection fires once per company. A 50-prospect run = ~50 Tavily searches. Monitor your Tavily plan.
- **HubSpot dedupe needs `crm.objects.contacts.read` scope.** The current KAAM token (portal 246311037) has it.
- **LinkedIn DM automation is out of scope.** Scout finds LinkedIn URLs but cannot send DMs — LinkedIn's API doesn't allow third-party DM automation. Reach drafts LinkedIn DM templates the owner copy-pastes manually.
- **Email deliverability ≠ email format.** Scout's format check (regex) catches `notavalidemail` but not `valid-format@dead-domain.fake`. Enable NeverBounce for real verification.

## Versioning

- **v1.0 (2026-05-29)** — initial build. Apollo + Tavily + HubSpot + deterministic scoring + Python rationale + CSV export.
- **v2 (planned)** — LLM-side rationale enrichment, NeverBounce integration, Apify LinkedIn scraper for richer trigger context, brand-interaction signal wiring from Buzz/Spark upstream.
