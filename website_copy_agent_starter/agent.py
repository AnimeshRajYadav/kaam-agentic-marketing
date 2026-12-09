"""
Scribe — Website Copywriting Agent (Sub-agent #2)

Reads a per-startup intake file (containing Lumen's brand strategy + user intake)
and produces a `<website_copy>` XML block matching output_schema.xml.

Model layer: OpenRouter (OpenAI-compatible HTTP API). Free models by default,
with automatic retry-and-fallback across multiple models on 429s.

Research: Tavily search + extract. Firecrawl as fallback scraper (env-gated).
Upstream: reads Lumen's brand_strategy JSON from ../brand_strategy_agent_starter/memory/

Usage:
    python -X utf8 agent.py --intake examples/<slug>_copy_intake.md
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI, RateLimitError, APIStatusError

# Force UTF-8 on stdout so the XML (which may contain en-dashes, smart quotes,
# non-breaking hyphens) prints on Windows cp1252 consoles without crashing.
try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:
    pass

ROOT = Path(__file__).parent
MEMORY_DIR = ROOT / "memory"
EXAMPLES_DIR = ROOT / "examples"
FINDINGS_DIR = ROOT / "findings"
MEMORY_DIR.mkdir(exist_ok=True)
EXAMPLES_DIR.mkdir(exist_ok=True)
FINDINGS_DIR.mkdir(exist_ok=True)

# Auto-load .env from project root. python-dotenv handles quoting,
# comments, and existing-env-var precedence (override=False by default).
load_dotenv(ROOT / ".env", override=False)
# Shared fallback: one .env at the repo root serves every agent (per-agent .env wins).
load_dotenv(ROOT.parent / ".env", override=False)

BASE_URL = os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
MAX_TOKENS = 8192
MAX_AGENT_TURNS = 8

# Fallback model list — tried in order. Each model gets up to 3 retries on 429
# before we move on to the next. Default at index 0 can be overridden via
# OPENROUTER_MODEL env var.
FALLBACK_MODELS = [
    os.getenv("OPENROUTER_MODEL", "openai/gpt-oss-120b:free"),
    "meta-llama/llama-4-maverick:free",
    "google/gemma-3-27b-it:free",
    "mistralai/mistral-7b-instruct:free",
]
# De-duplicate while preserving order (in case the env var matches one of the others).
_seen: set[str] = set()
FALLBACK_MODELS = [m for m in FALLBACK_MODELS if not (m in _seen or _seen.add(m))]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def load_system_prompt() -> str:
    return (ROOT / "system_prompt.xml").read_text(encoding="utf-8")


def slugify(name: str) -> str:
    return "".join(c.lower() if c.isalnum() else "-" for c in name).strip("-")


def strip_code_fences(text: str) -> str:
    """Strip optional ```xml / ``` markdown fences so downstream parsers see raw XML."""
    t = text.strip()
    if t.startswith("```"):
        first_nl = t.find("\n")
        if first_nl != -1:
            t = t[first_nl + 1 :]
    if t.endswith("```"):
        t = t[: t.rfind("```")].rstrip()
    return t.strip()


def slug_from_intake_path(intake_path: Path) -> str:
    """Derive the startup slug from the intake filename.

    Convention: examples/<slug>_copy_intake.md → <slug>
    Fallback: just the stem if the suffix doesn't match.
    """
    stem = intake_path.stem
    if stem.endswith("_copy_intake"):
        return stem[: -len("_copy_intake")]
    return stem


def extract_startup_name(xml_text: str) -> str | None:
    """Best-effort parse of <startup_name> from the XML output for fallback save."""
    m = re.search(r"<startup_name>(.*?)</startup_name>", xml_text, flags=re.DOTALL)
    if m:
        return m.group(1).strip()
    return None


# Required top-level elements per output_schema.xml. If you change the schema,
# update this list too. The validator below checks all are present in the
# model's output before save — schema-broken output is the #1 critical failure
# mode (root-caused on Scribe's first run, 2026-05-25).
SCHEMA_REQUIRED_TOP_LEVEL = [
    "meta",
    "above_fold",
    "value_props",
    "social_proof",
    "faq",
    "seo_meta",
    "copy_audit",
    "handoff",
    "assumptions",
]


def validate_schema_compliance(xml: str) -> list[str]:
    """Return a list of missing required top-level element names. Empty list = pass.

    Checks for `<elem>` or `<elem ` (open tag with attributes). Does NOT validate
    nested fields — that's the model's job, scoped by the must_pass checklist.
    This is the structural floor: every downstream agent depends on these blocks.
    """
    missing: list[str] = []
    for elem in SCHEMA_REQUIRED_TOP_LEVEL:
        if f"<{elem}>" not in xml and f"<{elem} " not in xml:
            missing.append(elem)
    return missing


# ---------------------------------------------------------------------------
# Tool definitions (OpenAI function-calling shape)
# ---------------------------------------------------------------------------

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "tavily_search",
            "description": (
                "Search the web for landing page best practices, category research, "
                "or competitor copy patterns."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query"},
                    "max_results": {"type": "integer", "default": 5},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "tavily_extract",
            "description": (
                "Extract full text content from a URL. Use for competitor landing "
                "pages or reference sites."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string"},
                    "include_raw_content": {"type": "boolean", "default": False},
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "firecrawl_extract",
            "description": (
                "Fallback scraper for JS-heavy sites where tavily_extract returns "
                "thin content. Returns error string if FIRECRAWL_API_KEY not set."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string"},
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "upstream_strategy_read",
            "description": (
                "Read the brand strategy JSON produced by Lumen for a given startup "
                "slug. Returns the full JSON including the raw XML."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "slug": {
                        "type": "string",
                        "description": "Startup slug, e.g. 'embercoffee'",
                    },
                },
                "required": ["slug"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "memory_read",
            "description": "Read Scribe's prior website copy output for a given startup slug, if it exists.",
            "parameters": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string"},
                },
                "required": ["slug"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "memory_write",
            "description": "Save Scribe's website copy XML output for a startup slug to the memory/ folder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string"},
                    "xml_content": {
                        "type": "string",
                        "description": "The full <website_copy> XML block.",
                    },
                    "metadata": {
                        "type": "object",
                        "description": "Optional: model used, run date, page_goal.",
                    },
                },
                "required": ["slug", "xml_content"],
            },
        },
    },
]


# ---------------------------------------------------------------------------
# Tool implementations (each returns a JSON string per AGENT_SPEC section 1.5)
# ---------------------------------------------------------------------------


def tool_tavily_search(query: str, max_results: int = 5) -> str:
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        return json.dumps({"error": "TAVILY_API_KEY not set. Skipping research."})
    try:
        from tavily import TavilyClient
    except ImportError:
        return json.dumps({"error": "tavily-python not installed."})
    try:
        client = TavilyClient(api_key=api_key)
        results = client.search(query, max_results=max_results)
        return json.dumps(results.get("results", []))
    except Exception as e:  # noqa: BLE001 — surface to model
        return json.dumps({"error": f"{type(e).__name__}: {e}"})


def tool_tavily_extract(url: str, include_raw_content: bool = False) -> str:
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        return json.dumps({"error": "TAVILY_API_KEY not set."})
    try:
        from tavily import TavilyClient
    except ImportError:
        return json.dumps({"error": "tavily-python not installed."})
    try:
        client = TavilyClient(api_key=api_key)
        result = client.extract(urls=[url])
        # Truncate raw_content to keep prompt size sane.
        for item in result.get("results", []):
            content = item.get("raw_content", "")
            if len(content) > 6000:
                item["raw_content"] = content[:6000] + "\n...[truncated]"
        return json.dumps(result)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": f"{type(e).__name__}: {e}", "url": url})


def tool_firecrawl_extract(url: str) -> str:
    api_key = os.getenv("FIRECRAWL_API_KEY")
    if not api_key:
        return json.dumps(
            {
                "error": (
                    "FIRECRAWL_API_KEY not set. Skipping firecrawl_extract. "
                    "Use tavily_extract for this URL instead."
                ),
                "url": url,
            }
        )
    try:
        import requests
    except ImportError:
        return json.dumps({"error": "requests not installed.", "url": url})
    try:
        resp = requests.post(
            "https://api.firecrawl.dev/v1/scrape",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={"url": url, "formats": ["markdown"]},
            timeout=30,
        )
        resp.raise_for_status()
        payload = resp.json()
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": f"{type(e).__name__}: {e}", "url": url})

    content = (payload.get("data") or {}).get("markdown", "")
    if len(content) > 6000:
        content = content[:6000] + "\n...[truncated]"
    return json.dumps({"url": url, "content": content, "source": "firecrawl"})


def tool_upstream_strategy_read(slug: str) -> str:
    """Read Lumen's brand_strategy JSON for a given startup slug.

    Path is resolved relative to THIS agent's folder, then up one level
    into brand_strategy_agent_starter/memory/.
    """
    upstream = ROOT.parent / "brand_strategy_agent_starter" / "memory" / f"{slug}.json"
    if not upstream.exists():
        return json.dumps(
            {
                "error": (
                    f"No Lumen strategy found for slug '{slug}'. "
                    "Run 'lets use lumen' first to generate the upstream strategy."
                ),
                "expected_path": str(upstream),
            }
        )
    try:
        return upstream.read_text(encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": f"{type(e).__name__}: {e}", "path": str(upstream)})


def tool_memory_read(slug: str) -> str:
    path = MEMORY_DIR / f"{slug}.json"
    if not path.exists():
        return json.dumps({"status": "no_prior_run", "slug": slug})
    try:
        return path.read_text(encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": f"{type(e).__name__}: {e}", "path": str(path)})


def tool_memory_write(slug: str, xml_content: str, metadata: dict | None = None) -> str:
    path = MEMORY_DIR / f"{slug}.json"
    payload = {
        "slug": slug,
        "agent": "scribe",
        "generated_on": datetime.date.today().isoformat(),
        "xml": xml_content,
        "metadata": metadata or {},
    }
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        # Also overwrite last_run.xml so the latest output is always at a known location.
        last_run_path = ROOT / "last_run.xml"
        last_run_path.write_text(xml_content, encoding="utf-8")
        return json.dumps({"status": "saved", "path": str(path.relative_to(ROOT))})
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": f"{type(e).__name__}: {e}", "path": str(path)})


TOOL_DISPATCH = {
    "tavily_search": tool_tavily_search,
    "tavily_extract": tool_tavily_extract,
    "firecrawl_extract": tool_firecrawl_extract,
    "upstream_strategy_read": tool_upstream_strategy_read,
    "memory_read": tool_memory_read,
    "memory_write": tool_memory_write,
}


# ---------------------------------------------------------------------------
# Retry-and-fallback wrapper
# ---------------------------------------------------------------------------


def call_with_retry_and_fallback(client: OpenAI, **kwargs: Any) -> Any:
    """Call client.chat.completions.create with multi-model fallback.

    Each model in FALLBACK_MODELS gets up to 3 retries on 429 with exponential
    backoff (2s, 4s, 8s). If all retries fail for a model, move to the next.
    If all models exhaust, raise the last 429.
    """
    last_error: Exception | None = None
    for model in FALLBACK_MODELS:
        for attempt in range(3):
            try:
                kwargs["model"] = model
                return client.chat.completions.create(**kwargs)
            except (RateLimitError, APIStatusError) as e:
                status = getattr(e, "status_code", None)
                if status != 429:
                    # Non-429 errors bubble immediately — no retry.
                    raise
                wait = 2 ** (attempt + 1)  # 2, 4, 8
                print(
                    f"[429] model={model} attempt {attempt + 1}/3, retrying in {wait}s...",
                    file=sys.stderr,
                )
                time.sleep(wait)
                last_error = e
        print(
            f"[429] model={model} exhausted retries, falling back to next model",
            file=sys.stderr,
        )
    raise RuntimeError(
        f"All fallback models exhausted on 429. Last error: {last_error}"
    )


# ---------------------------------------------------------------------------
# Agent loop
# ---------------------------------------------------------------------------


SCRIBE_USER_MESSAGE_TEMPLATE = """\
You are Scribe, the Website Copywriting Agent.

Your input (brand strategy + intake) is below:
<intake>
{intake_content}
</intake>

Your output MUST exactly match this XML schema (same element names, same nesting,
same required fields). Do not rename, omit, or restructure. Fill in the values:

<output_schema_to_match>
{schema_content}
</output_schema_to_match>

Your task: Produce a complete <website_copy> XML block exactly matching that schema.
Read the system prompt rules carefully. Then follow this checklist before outputting:

<must_pass_before_output>
1. Hero ≤ 10 words — count them manually.
2. Subhead ≤ 25 words — count them manually.
3. Primary CTA ≤ 5 words — count them manually.
4. Meta description ≤ 160 characters — COUNT THE EXACT CHARACTERS (not words). 160 is the hard ceiling.
5. Every number in the output: does it come from intake proof or cited strategy? If not → remove or qualify it.
6. Are any customer names or quotes invented? If yes → replace with PROOF GAP block.
7. Check each word in dont_words (and synonyms): are any present in the copy? If yes → fix before output.
8. Does every value_props section have a strategic_anchor? If not → add it.
9. Does output begin with <website_copy> and end with </website_copy> with no markdown fences? If not → fix.
10. Is <assumptions> block present and populated? If not → add it.
11. Top-level elements in output must include EVERY required block from the schema above:
    <meta>, <above_fold>, <value_props>, <social_proof>, <faq>, <seo_meta>, <copy_audit>,
    <handoff>, <assumptions>. Missing any of these = schema violation = downstream agents break.
12. Element names are not negotiable. Use <above_fold> not <hero>. Use <value_props> not
    <sections>. Use <seo_meta> not <seo>. Match the schema exactly.
All 12 must pass. Fix failures before outputting.
</must_pass_before_output>

Begin your output now. Output only the XML. No preamble.
"""


def load_output_schema() -> str:
    return (ROOT / "output_schema.xml").read_text(encoding="utf-8")


def run_agent(intake_content: str) -> tuple[str, str]:
    """Run the agentic loop. Returns (final_xml, model_used)."""
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        sys.exit(
            "OPENROUTER_API_KEY is not set. Create a free key at https://openrouter.ai/keys "
            "and add it to .env (copy .env.example to .env)."
        )

    client = OpenAI(
        api_key=api_key,
        base_url=BASE_URL,
        default_headers={
            "HTTP-Referer": os.getenv("OPENROUTER_SITE_URL", "https://github.com/local"),
            # ASCII-only — httpx rejects non-ASCII header values.
            "X-Title": os.getenv("OPENROUTER_APP_TITLE", "Scribe - Website Copy Agent"),
        },
    )

    system_prompt = load_system_prompt()
    schema_content = load_output_schema()
    user_message = SCRIBE_USER_MESSAGE_TEMPLATE.format(
        intake_content=intake_content,
        schema_content=schema_content,
    )

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]

    last_model_used = FALLBACK_MODELS[0]

    for turn in range(MAX_AGENT_TURNS):
        response = call_with_retry_and_fallback(
            client,
            messages=messages,
            tools=TOOLS,
            max_tokens=MAX_TOKENS,
            temperature=0.4,
        )

        choice = response.choices[0]
        msg = choice.message
        usage = response.usage
        last_model_used = response.model
        print(
            f"[turn {turn + 1}] finish={choice.finish_reason} "
            f"prompt={usage.prompt_tokens} completion={usage.completion_tokens} "
            f"model={response.model}",
            file=sys.stderr,
        )

        # Persist the assistant turn (text + any tool calls) so the next request has full context.
        assistant_entry: dict[str, Any] = {"role": "assistant", "content": msg.content or ""}
        if msg.tool_calls:
            assistant_entry["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                }
                for tc in msg.tool_calls
            ]
        messages.append(assistant_entry)

        if not msg.tool_calls:
            # Model returned a final text answer — that's our website_copy XML.
            return strip_code_fences(msg.content or ""), last_model_used

        # Execute every requested tool call. Each handler returns a JSON string already.
        for tc in msg.tool_calls:
            fn = TOOL_DISPATCH.get(tc.function.name)
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError as e:
                tool_result: str = json.dumps(
                    {"error": f"Bad JSON arguments from model: {e}"}
                )
            else:
                if fn is None:
                    tool_result = json.dumps({"error": f"Unknown tool: {tc.function.name}"})
                else:
                    try:
                        tool_result = fn(**args)
                    except Exception as e:  # noqa: BLE001 — surface to model
                        tool_result = json.dumps({"error": f"{type(e).__name__}: {e}"})

            # Tool results are already JSON strings (per AGENT_SPEC convention).
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": tool_result,
                }
            )

    raise RuntimeError(f"Agent did not terminate within {MAX_AGENT_TURNS} turns.")


# ---------------------------------------------------------------------------
# Main entrypoint
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Scribe — Website Copywriting Agent (OpenRouter free models)",
    )
    parser.add_argument(
        "--intake",
        required=True,
        help="Path to a filled-in intake .md file under examples/.",
    )
    args = parser.parse_args()

    intake_path = Path(args.intake)
    if not intake_path.exists():
        sys.exit(f"Intake file not found: {intake_path}")

    intake_content = intake_path.read_text(encoding="utf-8")
    final_xml, model_used = run_agent(intake_content)

    # Warn but don't fail if the model didn't produce a well-shaped XML response.
    if not final_xml.lstrip().startswith("<website_copy"):
        print(
            "[warn] Final output does not start with <website_copy>. "
            "Saving anyway so you can inspect it.",
            file=sys.stderr,
        )

    # Structural schema check — required top-level elements only. Catches the
    # failure mode where the model invents its own structure (e.g., <hero>
    # instead of <above_fold>). Downstream agents depend on these blocks.
    schema_issues = validate_schema_compliance(final_xml)
    if schema_issues:
        print(
            f"[warn] Schema validation: {len(schema_issues)} required top-level "
            f"element(s) missing — {', '.join(schema_issues)}. Downstream agents "
            "may fail to parse this output. Saving so you can inspect; consider "
            "re-running.",
            file=sys.stderr,
        )
    else:
        print(
            f"[ok] Schema validation passed ({len(SCHEMA_REQUIRED_TOP_LEVEL)}/9 "
            "required top-level elements present).",
            file=sys.stderr,
        )

    # Fallback save: the model is told to call memory_write, but free models
    # sometimes skip it. Always re-save here so the XML is never lost, and so
    # downstream agents can rely on memory/<slug>.json existing.
    slug = extract_startup_name(final_xml) or slug_from_intake_path(intake_path)
    slug = slugify(slug)

    memory_path = MEMORY_DIR / f"{slug}.json"
    payload = {
        "slug": slug,
        "agent": "scribe",
        "generated_on": datetime.date.today().isoformat(),
        "xml": final_xml,
        "metadata": {
            "intake_path": str(intake_path),
            "model_used": model_used,
        },
    }
    memory_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    last_run_path = ROOT / "last_run.xml"
    last_run_path.write_text(final_xml, encoding="utf-8")

    print(f"[saved] {memory_path.relative_to(ROOT)}", file=sys.stderr)
    print(f"[saved] {last_run_path.relative_to(ROOT)}", file=sys.stderr)
    print(final_xml)


if __name__ == "__main__":
    main()
