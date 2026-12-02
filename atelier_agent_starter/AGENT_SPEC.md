# Atelier — AGENT_SPEC.md

Build specification for `agent.py`. Frozen after build. Future modifications go through the
LEARNINGS-driven protocol (PROTOCOL.md Rule 4).

## Python entrypoint contract

`agent.py` is a CLI script invoked by Claude Code orchestration:

```bash
python agent.py --intake examples/{slug}_design_intake.md
```

Optional flags:
- `--model openai/gpt-oss-120b:free` (default — overrides OPENROUTER_MODEL env)
- `--no-tavily` (skip reference site analysis if intake has none)
- `--debug` (verbose logging)

## What agent.py does

1. **Load env**: `.env` via python-dotenv. Required: `OPENROUTER_API_KEY`, `TAVILY_API_KEY`. Optional: `OPENROUTER_MODEL`.

2. **Read intake**: parse `--intake` path as markdown + extracted MCQ answers.

3. **Read system_prompt.xml**: full content as the LLM system message.

4. **Read frameworks**: concatenate frameworks/*.md into a single "frameworks_context" block prepended to the user message.

5. **Read upstream agents' memory**: load Lumen + Scribe + Signal JSON (required) + Buzz + Spark + Reach (optional) and extract the fields documented in CLAUDE.md step 0.

6. **Read output_schema.xml**: include the schema verbatim in the user message so the model knows the exact shape required.

7. **Compose LLM call**:
   - System: contents of system_prompt.xml
   - User: frameworks_context + upstream_data + intake + output_schema + instruction "Produce XML matching the schema. No markdown fences. No prose."

8. **Call OpenRouter** with retry-with-backoff:
   - 3 retries per model
   - 10s base delay, exponential backoff
   - On all-models-fail: save partial state + raise to stdout for Claude Code to handle

9. **Process response**:
   - `strip_code_fences()` to remove any ```xml or ``` wrappers the model added despite instructions
   - Validate basic XML well-formedness (balance check; not strict schema validation)
   - Run `validate_atelier_output()` quality checks per CLAUDE.md step 4

10. **Save outputs**:
    - `last_run.xml` — most recent XML
    - `memory/{slug}.json` — JSON-serialized payload with metadata (intake path, model used, timestamp, token usage)
    - Print summary to stdout

11. **Fallback save**: in `main()`, wrap the whole flow in try/except. If anything fails after the LLM call succeeded, still attempt to save what we have to `memory/{slug}_partial.json`.

## Quality gates (validate_atelier_output)

The function MUST check and report:

| Check | Pass criterion |
|---|---|
| XML well-formed | `xml.etree.ElementTree.fromstring()` succeeds |
| Has all required top-level sections | meta, design_philosophy, color_palette, typography_scale, spacing_system, component_library, layout_grid, exemplar_pages, accessibility_notes, dev_handoff, assumptions |
| Every <component> has all 5 states | default + hover + active + disabled + focus all present and non-empty |
| All color contrasts ≥ WCAG AA | every text/bg combination ≥ 4.5:1 (3:1 for "large" text — flagged in usage field) |
| All spacing references trace to a token | grep for `px` and `rem` in component specs; warn if unused token detected |
| No purple-to-blue gradient | unless `design_philosophy.what_this_is_not` explicitly addresses gradients |
| Fonts have a source | every font_family has `source` populated |
| tailwind_config_sample is non-empty | minimum 200 chars; contains `theme.extend` |

On any fail: print clear error message naming the failing check and don't write to memory yet. Caller (Claude Code) decides retry.

## Conventions inherited from sibling agents

These are the same patterns Lumen / Scribe / Signal / Buzz / Spark / Reach use:

- **Windows UTF-8**: `sys.stdout.reconfigure(encoding='utf-8')` at the top of main.
- **strip_code_fences()**: regex strip of ` ```(?:xml)?\n?` and trailing ` ```` even if model adds them.
- **Retry-with-backoff**: 3 retries, 10s base, 2x exponential, jitter ±20%.
- **Fallback save**: write partial state to `memory/{slug}_partial.json` if the main save fails.
- **Token usage logging**: print `tokens in/out` to stdout after the LLM call so Claude Code can include in LEARNINGS entry.

## Dependencies

```
openai>=1.0.0       # OpenRouter has OpenAI-compatible API
tavily-python>=0.3.0
python-dotenv>=1.0.0
```

No additional libs needed. The XML parsing uses the stdlib `xml.etree.ElementTree`.

## When this spec should be modified

Per PROTOCOL.md Rule 4 — only when:
- (A) A pattern appears in 2+ runs across different startups
- (B) A critical error (fabricated data, broken XML, security leak) requires immediate fix
- (C) The user explicitly requests a change

Cosmetic preferences should NOT trigger agent.py edits. They go in intake constraints.
