# Main - Marketing Orchestrator Agent

The **Team Lead** of the Marketing Department multi-agent system. Orchestrates
all 6 sub-agents (Lumen, Scribe, Signal, Buzz, Spark, Reach), manages the
shared task registry, routes inter-agent messages via the message bus, runs
cross-agent conflict detection, and synthesizes all outputs into a single
master campaign brief.

## Architecture

Main implements the **Agent Teams** pattern:

- Main spawns sub-agents as **subprocesses** (NOT Python imports — each
  agent runs in its own process with its own env)
- Tasks are assigned via `../shared/task_registry.json`
- Inter-agent handoffs route through `../shared/message_bus.json`
- Agent identities + folder paths live in `../shared/agent_registry.json`
- All shared files are created at the parent level (sibling to all agent folders)
  so every agent can read them

```
        ┌──────────────────────────┐
        │   MAIN (Team Lead)       │
        │   - parses user intent   │
        │   - writes task plan     │
        │   - spawns sub-agents    │
        │   - detects conflicts    │
        │   - generates master     │
        │     brief                │
        └────────────┬─────────────┘
                     │
            ┌────────▼────────┐
            │ shared/         │
            │  task_registry  │
            │  message_bus    │
            │  agent_registry │
            └────────┬────────┘
                     │
   ┌────────┬────────┼────────┬────────┬────────┐
   ▼        ▼        ▼        ▼        ▼        ▼
 Lumen   Scribe  Signal   Buzz    Spark    Reach
```

## Shared Infrastructure (auto-created on first run)

```
../shared/
├── task_registry.json   # live task list, all agents read/write status here
├── message_bus.json     # inter-agent messages, Main routes them
└── agent_registry.json  # which agents exist, their folder paths, status
```

These files live at the **parent** level — sibling to all agent folders —
because every agent needs to read them. Main creates them on first run via
`init_shared_infra()`. The orchestrator resolves all paths relative to its
**own folder** (via `Path(__file__).parent`), not the current working
directory, so it can be invoked from anywhere on disk.

## Modes

| Mode | What it does | Runs agents? | LLM call? |
|---|---|---|---|
| `full` | Run all 6 agents in dependency order, detect conflicts, generate master brief | Yes | Yes |
| `status` | Print task registry status for the startup | No | No |
| `audit` | Conflict detection + master brief from existing outputs only | No | Yes |
| `brief` | Generate master brief from existing outputs only | No | Yes |
| `chain` | Run a specific agent subset: `--agents lumen,scribe,signal` | Yes (subset) | Yes |

## Running

**Through Claude Code (recommended):** trigger phrase `lets use main`

**Directly:**

```bash
# Full campaign run
python -X utf8 orchestrator.py --startup embercoffee --mode full

# Status check only - no agent runs, no LLM call
python -X utf8 orchestrator.py --startup embercoffee --mode status

# Conflict detection + master brief from existing outputs
python -X utf8 orchestrator.py --startup embercoffee --mode audit

# Run a specific chain
python -X utf8 orchestrator.py --startup embercoffee --mode chain --agents lumen,scribe,signal

# Force re-run agents that have already produced output
python -X utf8 orchestrator.py --startup embercoffee --mode full --fresh

# Skip the interactive "Launch the team?" prompt (CI / scripted use)
python -X utf8 orchestrator.py --startup embercoffee --mode full --yes
```

## Pre-flight: intake files must exist

Main spawns each sub-agent via subprocess. Each agent's `agent.py` requires
an intake file in its `examples/` folder. These intakes are normally created
by running the agents individually through Claude Code first (`lets use
lumen` → MCQ → intake file written).

If an intake file is missing, Main will mark that agent's task as `failed`
with `error: intake_file_missing` and continue with the rest of the team.

## What Main detects that no sub-agent can

`run_conflict_detection()` checks for three cross-agent failure modes:

1. **Vocabulary conflict** — Lumen's `dont_words` appear in any downstream
   agent's copy
2. **Message mismatch** — Scribe's landing-page hero shares no language with
   Spark's top ad hook (prospects clicking ads bounce on landing)
3. **Proof inconsistency** — Reach references proof that Spark flagged as a
   gap (sales emails citing non-existent customer wins)

Each conflict gets surfaced with an urgency tag (HIGH / MEDIUM) and feeds
into the master brief.

## Trigger phrase

`lets use main`
