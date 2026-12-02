# LEARNINGS — prospect discovery agent

Append-only log written by the **self-upgrade loop** (PROTOCOL.md, Rule 4). After every run the agent records what worked, what failed validation, and the rule or prompt change it made in response. The agent reads this file at the start of each run, so lessons carry forward without retraining.

> Client-specific entries from real runs have been removed from this public repository.

## Entry format

```
### YYYY-MM-DD — <run label>
- **What happened:** …
- **Root cause:** …
- **Change made:** (prompt / validator / schema) …
- **Reusable rule:** …
```
