# KAAM — Agentic Marketing Department

A multi-agent AI system that runs the marketing function of a small business end-to-end: brand strategy, website copy, SEO/AEO, social media, ad creative, prospect discovery and sales outreach. Nine specialised agents, one orchestrator, and a shared protocol that keeps a human in control of anything that publishes or spends money.

*KAAM* (काम) means "work" in Nepali.

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![LLM](https://img.shields.io/badge/LLM-OpenRouter-6E56CF)
![Agents](https://img.shields.io/badge/agents-9-informational)
![License](https://img.shields.io/badge/license-MIT-green)

---

## Why I built it

Small businesses in Nepal usually can't afford an agency, and generic "write me a marketing plan" prompts produce generic output. KAAM splits the work the way a real marketing department does: each agent owns one discipline, reads what upstream agents decided, and hands structured output downstream. The orchestrator resolves contradictions between agents before anything reaches the client.

## The agents

| Codename | Role | Reads from | Notable behaviour |
|---|---|---|---|
| **Lumen** | Brand strategy | intake + web recon | StoryBrand / Made-to-Stick frameworks; recon-first for existing brands |
| **Scribe** | Website copy | Lumen | Page-by-page copy with schema-validated XML output |
| **Signal** | SEO & AEO | Lumen | Keyword strategy + Answer-Engine-Optimisation coverage checks across the full site |
| **Buzz** | Social media | Lumen, Signal | Per-business account routing — cannot post to the wrong client's profile |
| **Spark** | Ad creative & performance | Lumen, Scribe | Shows the owner a full cost summary before any push; Meta / Google / TikTok via Pipeboard MCP |
| **Scout** | Prospect discovery | Lumen | Apollo search → Tavily-verified trigger events → HubSpot dedupe → ranked list |
| **Reach** | Sales outreach | Lumen, Scout | Code-enforced per-inbox sending caps and warm-up planning to protect sender reputation |
| **Atelier** | Design system | Lumen | Brand → colour, type and component tokens for designers |
| **Main** | Orchestrator | everything | Dependency scheduling, conflict detection, master campaign brief |

## Architecture

```mermaid
flowchart LR
    I[Client intake] --> L[Lumen<br/>brand strategy]
    L --> S[Scribe<br/>website copy]
    L --> G[Signal<br/>SEO / AEO]
    L --> A[Atelier<br/>design system]
    L --> SC[Scout<br/>prospects]
    G --> B[Buzz<br/>social]
    L --> B
    S --> SP[Spark<br/>ads]
    L --> SP
    SC --> R[Reach<br/>outreach]
    L --> R
    subgraph Main orchestrator
      CD[Conflict detection] --> MB[Master brief]
    end
    S & G & B & SP & R & A --> CD
    MB --> H{Human approval}
    H --> D[Notion + Slack delivery]
```

**Design decisions**

- **Agents are separate processes, not imported modules.** The orchestrator launches each `agent.py` with `subprocess`, so one agent crashing never takes down the run. Agents communicate only through files: a shared task registry, a JSON message bus and per-agent memory.
- **Structured output, enforced in code.** Every agent emits XML against its own `output_schema.xml`, and validators in `agent.py` flag missing sections and unsafe values before the output is saved.
- **Model fallback.** LLM calls go through OpenRouter with an ordered fallback chain, so a rate-limited or unavailable model doesn't stop a run.
- **Conflict detection.** Before writing the master brief, Main checks agent outputs against each other: words Lumen banned showing up in downstream copy, a website hero that shares no language with the ad hooks, or outreach using proof that Spark flagged as unverified. Conflicts are surfaced for review instead of silently passed through.

## The run lifecycle

Every agent follows the same steps, defined in [`PROTOCOL.md`](PROTOCOL.md):

1. **Trigger:** `lets use <agent>`, or the orchestrator schedules it
2. **Intake:** short multiple-choice questions to fill gaps in the brief
3. **Recon:** web research on the brand's existing presence (Tavily / Firecrawl)
4. **Upstream read:** load the decisions of the agents it depends on
5. **Draft:** LLM generation against the agent's system prompt and frameworks
6. **Validate:** schema plus agent-specific checks (cost summary, sending safety, account routing)
7. **Human approval:** nothing is published, posted, sent or spent without sign-off
8. **Persist and learn:** save to memory, write a findings report, and append to `LEARNINGS.md` (the self-upgrade loop)

## Safety rails (enforced in code, not just prompts)

| Risk | Guard |
|---|---|
| Posting to the wrong client's social account | `resolve_profile_key()` maps each business to its own Ayrshare profile. An unknown or unconfigured business stays in draft mode. |
| Surprise ad spend | Spark must output a `cost_summary` block, and `validate_cost_summary()` checks that the headline spend equals the sum of every ad-set budget, so the owner never approves a wrong total. |
| Getting a sending domain banned | `validate_sending_safety()`: Reach's plan is blocked if it starts above 30 emails per inbox per day, exceeds a 50/day ceiling, or skips a required warm-up. |
| Hallucinated SEO data | `validate_no_fabricated_volumes()`: Signal rejects search-volume numbers that are not backed by a real data source. |
| Fabricated claims | Recon-first rule: verified facts are labelled as such, and everything else is flagged as an assumption for the client to confirm. |

## Repository layout

```
PROTOCOL.md                    Operating rules shared by every agent
verify_integrations.py         Static health check across all agents (59 checks)
setup_mac.sh / load_env.sh     Environment bootstrap
shared/                        Agent registry, task registry, message bus, orchestrator memory
<name>_agent_starter/
  agent.py                     The agent: tools, LLM loop, validators
  system_prompt.xml            Role, rules and reasoning steps
  output_schema.xml            Required output structure
  CLAUDE.md                    Operating guide when run inside Claude Code
  frameworks/                  Marketing frameworks the agent applies
  LEARNINGS.md                 Self-upgrade log
  .env.example                 Keys the agent needs (no real values)
marketing_main_agent_starter/
  orchestrator.py              Scheduling, message bus, conflict detection, master brief
```

## Getting started

You need Python 3.11+ and a free [OpenRouter](https://openrouter.ai/keys) API key. Every other integration is optional.

```bash
git clone https://github.com/AnimeshRajYadav/kaam-agentic-marketing.git
cd kaam-agentic-marketing
./setup_mac.sh            # macOS/Linux: builds .venv, installs deps, runs the health check, creates .env
```

Open `.env` and set `OPENROUTER_API_KEY`. That one file at the repo root serves every agent. If you need different settings for one agent, put a `.env` inside that agent's folder and it takes priority.

```bash
source .venv/bin/activate

# run one agent
python brand_strategy_agent_starter/agent.py

# or run the whole department for one business
python marketing_main_agent_starter/orchestrator.py --startup <slug> --mode full
```

Orchestrator modes: `full`, `chain --agents lumen,scribe`, `audit`, `brief`, `status`.

Integrations such as Ayrshare, Apollo, HubSpot and Pipeboard are optional: agents skip any integration whose key isn't set, and social posting stays in draft mode until a business's profile key is configured. For multi-business social posting, copy `social_media_agent_starter/businesses.example.json` to `businesses.json`.

## Security

The repo contains no credentials, and each user supplies their own. `.env` files are git-ignored, GitHub secret scanning and push protection are switched on, and an optional pre-commit hook blocks keys before they're committed:

```bash
pip install pre-commit && pre-commit install
```

Set a credit limit on your OpenRouter key so a leak can't run up a bill. See [SECURITY.md](SECURITY.md).

## Tech

Python · OpenRouter (multi-model fallback) · Tavily · Firecrawl · SerpAPI · Ayrshare · Apollo · HubSpot · Pipeboard MCP (Meta / Google / TikTok Ads) · Notion API · Slack · Claude Code

## A note on data

This is a public showcase version. Real client intakes, outputs, memory and run logs have been removed, and the names that appear in examples and docs (Northwind Studio, Brightsmile Dental, Ironworks Gym and so on) are fictional.

## License

[MIT](LICENSE) © Animesh Raj Yadav
