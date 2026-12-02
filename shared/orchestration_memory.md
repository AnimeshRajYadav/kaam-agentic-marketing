# Orchestration Memory Bank — Main

*Lean memory bank for token discipline. The Main orchestrator loads this file first on every run to keep context across sessions without re-reading full run logs. Live state lives in `shared/task_registry.json` and `shared/agent_registry.json`.*

**Last updated:** —

## 🟢 Active Context (what's in flight)
- _No active runs._

## 🗒️ Decision Log (orchestration decisions — newest first, append-only)
- Rule 4 → self-upgrade loop runs after every agent run; Rule 6 → exhaustive analysis.
- Slack delivery: one Canvas per agent, with Notion links for long-form output.
- Findings are dual-audience: pitch-grade summary + a `## DEV HANDOFF` section (Rule 2).

## 📌 Reusable Lessons
- Multi-location clients → per-location intake and per-location keyword sets.
- Greenfield brands (no public footprint) skip recon and flag every claim as an assumption.
