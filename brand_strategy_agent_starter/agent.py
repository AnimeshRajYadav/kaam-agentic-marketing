"""
Brand Strategy Agent — runnable entrypoint.

Model layer: OpenRouter (OpenAI-compatible HTTP API). Defaults to a free model
that supports tool calling. Set OPENROUTER_MODEL to switch.
Research connector: Tavily (web search).
Memory: local JSON file per startup_name, under ./memory/.

Stubs are present for Firecrawl, Notion, Google Sheets, and Supabase so they
can be wired without touching the agent loop.

Usage:
    python agent.py --intake examples/lumen_ai_intake.md
    python agent.py --intake path/to/your_intake.md --startup-name lumen-ai
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

from openai import OpenAI, RateLimitError, APIStatusError

# Force UTF-8 on stdout so the XML (which may contain en-dashes, smart quotes,
# non-breaking hyphens) prints on Windows cp1252 consoles without crashing.
try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:
    pass

ROOT = Path(__file__).parent
MEMORY_DIR = ROOT / "memory"
MEMORY_DIR.mkdir(exist_ok=True)


def _load_dotenv() -> None:
    """Auto-load .env from project root into os.environ.

    Idempotent. Silent if .env is missing. Existing environment variables WIN —
    we only fill in keys that aren't already set. This means you can override
    .env values by setting them in the shell, e.g.:
        OPENROUTER_MODEL=meta-llama/llama-3.3-70b-instruct:free python agent.py ...
    """
    # Per-agent .env first, then the shared repo-root .env as a fallback.
    for env_path in (ROOT / ".env", ROOT.parent / ".env"):
        if env_path.exists():
            _apply_env_file(env_path)


def _apply_env_file(env_path: Path) -> None:
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv()

# Free OpenRouter models that support tool calling (verified live):
#   meta-llama/llama-3.3-70b-instruct:free    (default — proven tool use, 131K ctx)
#   deepseek/deepseek-v4-flash:free           (fast, 1M ctx)
#   qwen/qwen3-next-80b-a3b-instruct:free     (strong general)
#   openai/gpt-oss-120b:free                  (strong reasoning)
#   z-ai/glm-4.5-air:free                     (efficient)
MODEL = os.environ.get("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free")
BASE_URL = os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
MAX_TOKENS = 8192
MAX_AGENT_TURNS = 8


def load_system_prompt() -> str:
    return (ROOT / "system_prompt.xml").read_text(encoding="utf-8")


def slugify(name: str) -> str:
    return "".join(c.lower() if c.isalnum() else "-" for c in name).strip("-")


def strip_code_fences(text: str) -> str:
    """Strip optional ```xml / ``` markdown fences so downstream parsers see raw XML."""
    t = text.strip()
    if t.startswith("```"):
        # Drop the opening fence line (```xml or just ```)
        first_nl = t.find("\n")
        if first_nl != -1:
            t = t[first_nl + 1 :]
    if t.endswith("```"):
        t = t[: t.rfind("```")].rstrip()
    return t.strip()


# ---------- Tools in OpenAI-compatible shape ----------

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "tavily_search",
            "description": (
                "Fresh web search for category research, competitor positioning, "
                "or buyer behavior. Returns a list of {title, url, snippet}."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query."},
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
                "Scrape the actual page content from a competitor URL. Returns the page's "
                "main text content. Use this on every competitor URL BEFORE writing a "
                "competitor_deep_dive block so your claims are grounded in their real copy, "
                "not in search snippets."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "Single URL to extract."},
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
                "Stronger fallback scraper for JS-heavy SPA competitor sites. "
                "Try this when tavily_extract returns thin content (<200 chars) or fails. "
                "Returns the page's main text content in markdown. Requires FIRECRAWL_API_KEY."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "Single URL to scrape."},
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "memory_read",
            "description": "Read prior brand_strategy for this startup, if any. Returns null if none.",
            "parameters": {
                "type": "object",
                "properties": {
                    "startup_name": {"type": "string"},
                },
                "required": ["startup_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "memory_write",
            "description": "Persist the final brand_strategy XML for this startup.",
            "parameters": {
                "type": "object",
                "properties": {
                    "startup_name": {"type": "string"},
                    "brand_strategy_xml": {"type": "string"},
                },
                "required": ["startup_name", "brand_strategy_xml"],
            },
        },
    },
]


# ---------- Tool implementations ----------


def tool_tavily_search(query: str, max_results: int = 5) -> dict[str, Any]:
    api_key = os.environ.get("TAVILY_API_KEY")
    if not api_key:
        return {
            "error": "TAVILY_API_KEY not set. Skipping research; treat results as unavailable.",
            "results": [],
        }
    try:
        from tavily import TavilyClient
    except ImportError:
        return {"error": "tavily-python not installed. `pip install tavily-python`.", "results": []}

    client = TavilyClient(api_key=api_key)
    raw = client.search(query=query, max_results=max_results)
    results = [
        {"title": r.get("title"), "url": r.get("url"), "snippet": r.get("content")}
        for r in raw.get("results", [])
    ]
    return {"query": query, "results": results}


def tool_tavily_extract(url: str) -> dict[str, Any]:
    """Scrape a single URL via Tavily's extract endpoint. Truncates to ~6KB to keep prompt size sane."""
    api_key = os.environ.get("TAVILY_API_KEY")
    if not api_key:
        return {"error": "TAVILY_API_KEY not set.", "url": url, "content": None}
    try:
        from tavily import TavilyClient
    except ImportError:
        return {"error": "tavily-python not installed.", "url": url, "content": None}

    client = TavilyClient(api_key=api_key)
    try:
        raw = client.extract(urls=[url], extract_depth="basic")
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}", "url": url, "content": None}

    results = raw.get("results", [])
    if not results:
        failed = raw.get("failed_results", [])
        return {"error": "extract_failed", "url": url, "content": None, "failed": failed}

    content = results[0].get("raw_content", "")
    # Truncate to keep prompt manageable. 6KB is plenty for hero/pricing/value props.
    if len(content) > 6000:
        content = content[:6000] + "\n...[truncated]"
    return {"url": url, "content": content}


def tool_firecrawl_extract(url: str) -> dict[str, Any]:
    """Stronger scraper for JS-heavy sites. Falls back to a helpful error if no key."""
    api_key = os.environ.get("FIRECRAWL_API_KEY")
    if not api_key:
        return {
            "error": (
                "FIRECRAWL_API_KEY not set. Use tavily_extract for this URL instead. "
                "(To enable Firecrawl: sign up at https://firecrawl.dev, free 500 pages/month, "
                "export FIRECRAWL_API_KEY=fc-... in the shell.)"
            ),
            "url": url,
            "content": None,
        }

    try:
        import requests
    except ImportError:
        return {"error": "requests not installed. `pip install requests`.", "url": url, "content": None}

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
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}", "url": url, "content": None}

    content = (payload.get("data") or {}).get("markdown", "")
    if len(content) > 6000:
        content = content[:6000] + "\n...[truncated]"
    return {"url": url, "content": content, "source": "firecrawl"}


def tool_memory_read(startup_name: str) -> dict[str, Any]:
    path = MEMORY_DIR / f"{slugify(startup_name)}.json"
    if not path.exists():
        return {"found": False, "prior_strategy": None}
    return {"found": True, "prior_strategy": json.loads(path.read_text(encoding="utf-8"))}


def tool_memory_write(startup_name: str, brand_strategy_xml: str) -> dict[str, Any]:
    path = MEMORY_DIR / f"{slugify(startup_name)}.json"
    record = {
        "startup_name": startup_name,
        "generated_on": date.today().isoformat(),
        "brand_strategy_xml": brand_strategy_xml,
    }
    path.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return {"saved": True, "path": str(path.relative_to(ROOT))}


TOOL_DISPATCH = {
    "tavily_search": tool_tavily_search,
    "tavily_extract": tool_tavily_extract,
    "firecrawl_extract": tool_firecrawl_extract,
    "memory_read": tool_memory_read,
    "memory_write": tool_memory_write,
}


# ---------- Stubs for future connectors ----------
# Keep these as functions so wiring them later is a one-line change in TOOLS + TOOL_DISPATCH.

def stub_notion_save(page_title: str, content: str) -> dict[str, Any]:
    raise NotImplementedError("Notion not wired yet. Add NOTION_TOKEN, database id, and notion-client.")


def stub_sheets_append(sheet_id: str, row: list[str]) -> dict[str, Any]:
    raise NotImplementedError("Sheets not wired yet. Add Google service account + gspread.")


def stub_supabase_upsert(table: str, record: dict) -> dict[str, Any]:
    raise NotImplementedError("Supabase not wired yet. Add SUPABASE_URL, SUPABASE_KEY, and supabase-py.")


# ---------- Agent loop ----------


def run_agent(intake_text: str, startup_name: str | None) -> str:
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        sys.exit(
            "OPENROUTER_API_KEY is not set. "
            "Create a free key at https://openrouter.ai/keys and export it before running."
        )

    client = OpenAI(
        api_key=api_key,
        base_url=BASE_URL,
        # Optional headers OpenRouter uses for usage tracking on free models.
        default_headers={
            "HTTP-Referer": os.environ.get("OPENROUTER_SITE_URL", "https://github.com/local"),
            "X-Title": os.environ.get("OPENROUTER_APP_TITLE", "Brand Strategy Agent"),
        },
    )

    system_prompt = load_system_prompt()

    user_message = (
        "<task>Produce the brand_strategy for the startup described below.</task>\n"
        f"<startup_name_hint>{startup_name or 'not provided'}</startup_name_hint>\n"
        "<intake>\n"
        f"{intake_text}\n"
        "</intake>\n"
        "\n"
        "<process>\n"
        "1. Run memory_read first if a startup name is available.\n"
        "2. Run tavily_search on the category and each named competitor before drafting positioning.\n"
        "3. Draft the brand_strategy.\n"
        "4. Before returning, run the MUST_PASS checks below. If ANY fail, rewrite that section.\n"
        "5. Return the final <brand_strategy> XML as your text response.\n"
        "</process>\n"
        "\n"
        "<must_pass_before_output>\n"
        "  <check id=\"semantic-word-avoid\">\n"
        "    Open the intake's words_to_avoid list. For EACH word, scan the full output for\n"
        "    that word AND its close synonyms. Example: if 'AI-powered' is banned, then\n"
        "    'AI-driven', 'AI-guided', 'AI-native', 'AI-first', 'AI-led' are ALSO banned.\n"
        "    If 'platform' is banned, 'ecosystem', 'suite', 'stack' are also banned.\n"
        "    If you find a hit, rewrite the sentence using a concrete verb instead.\n"
        "    DO NOT just rename the banned word with a hyphenated variant.\n"
        "  </check>\n"
        "  <check id=\"sample-sentence-length\">\n"
        "    Count the words in <sample_sentence>. If &gt; 12, rewrite it shorter.\n"
        "  </check>\n"
        "  <check id=\"proof-is-external\">\n"
        "    For each pillar's <proof>, ask: is this a customer quote, metric, screenshot,\n"
        "    named logo, or third-party review? If it describes internal product logic\n"
        "    ('algorithm weights X'), replace with 'proof gap - need [specific artifact]'.\n"
        "  </check>\n"
        "  <check id=\"no-fabricated-metrics\">\n"
        "    Scan the <handoff> section AND every <pillar><message> for numeric claims.\n"
        "    Every number — dollar amount, percentage, count, duration (minutes/hours/days),\n"
        "    multiplier (3x, 10x) — must appear verbatim in the intake's proof_assets.\n"
        "    Examples of FORBIDDEN inventions: '$5k more MRR', 'stays cool for 30 minutes',\n"
        "    'saves 10 hours/week', '3x faster', '95% of users', 'in under 2 minutes'.\n"
        "    If the intake does not contain a number, DO NOT INSERT ONE. Use qualitative\n"
        "    language ('faster', 'longer', 'simpler') or omit the claim entirely.\n"
        "    This applies to: messaging_pillars.message, all handoff hooks, all\n"
        "    differentiators, and the summary. No exceptions.\n"
        "  </check>\n"
        "  <check id=\"competitor-source-or-hypothesis\">\n"
        "    Every <weakness_or_gap> must EITHER quote a phrase from your tavily_extract\n"
        "    or tavily_search results OR end with the literal token '(hypothesis)'.\n"
        "    Both is fine. Neither is forbidden.\n"
        "  </check>\n"
        "  <check id=\"competitor-deep-dive-scraped\">\n"
        "    Every competitor block with a real URL must contain a quoted <their_hero>\n"
        "    that you obtained from tavily_extract. If tavily_extract failed for that URL,\n"
        "    write 'extract failed - falling back to search snippets' inside their_hero so\n"
        "    the user knows. Do NOT invent a hero you didn't read.\n"
        "  </check>\n"
        "  <check id=\"market-gaps-specific\">\n"
        "    <market_gaps> must contain 3-5 entries. Each <opportunity> must be concrete\n"
        "    and observable (e.g., 'none display insurance certificates'), NOT vague\n"
        "    ('better user experience', 'more modern interface'). If you cannot name a\n"
        "    concrete gap, leave market_gaps empty rather than fill it with fluff.\n"
        "  </check>\n"
        "</must_pass_before_output>"
    )

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]

    for turn in range(MAX_AGENT_TURNS):
        # Retry transient upstream 429s — common on free OpenRouter providers.
        attempt = 0
        while True:
            try:
                response = client.chat.completions.create(
                    model=MODEL,
                    messages=messages,
                    tools=TOOLS,
                    max_tokens=MAX_TOKENS,
                    temperature=0.4,
                )
                break
            except (RateLimitError, APIStatusError) as e:
                status = getattr(e, "status_code", None)
                if status != 429 or attempt >= 3:
                    raise
                wait = min(30, 5 * (2 ** attempt))
                print(f"[turn {turn + 1}] 429 from upstream, retrying in {wait}s...", file=sys.stderr)
                time.sleep(wait)
                attempt += 1

        choice = response.choices[0]
        msg = choice.message
        usage = response.usage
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
            # Model returned a final text answer — that's our brand_strategy XML.
            return strip_code_fences(msg.content or "")

        # Execute every requested tool call and append a tool-role message for each.
        for tc in msg.tool_calls:
            fn = TOOL_DISPATCH.get(tc.function.name)
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError as e:
                result: Any = {"error": f"Bad JSON arguments from model: {e}"}
            else:
                if fn is None:
                    result = {"error": f"Unknown tool: {tc.function.name}"}
                else:
                    try:
                        result = fn(**args)
                    except Exception as e:  # noqa: BLE001 — surface to model
                        result = {"error": f"{type(e).__name__}: {e}"}
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(result, ensure_ascii=False),
                }
            )

    raise RuntimeError(f"Agent did not terminate within {MAX_AGENT_TURNS} turns.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Brand Strategy Agent (OpenRouter free models)")
    parser.add_argument("--intake", required=True, help="Path to a filled-in intake file (md or xml).")
    parser.add_argument(
        "--startup-name",
        default=None,
        help="Used as the memory key. If omitted, the model picks one from the intake.",
    )
    args = parser.parse_args()

    intake_path = Path(args.intake)
    if not intake_path.exists():
        sys.exit(f"Intake file not found: {intake_path}")

    final = run_agent(intake_path.read_text(encoding="utf-8"), args.startup_name)

    # Safety net: always persist the final output. The model is told to call
    # memory_write, but free models sometimes skip it. We re-save here so the
    # XML is never lost, and so downstream agents can rely on the file existing.
    slug = slugify(args.startup_name or "unnamed-startup")
    memory_path = MEMORY_DIR / f"{slug}.json"
    memory_path.write_text(
        json.dumps(
            {
                "startup_name": args.startup_name or "unnamed-startup",
                "generated_on": date.today().isoformat(),
                "brand_strategy_xml": final,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    last_run_path = ROOT / "last_run.xml"
    last_run_path.write_text(final, encoding="utf-8")

    print(f"[saved] {memory_path.relative_to(ROOT)}", file=sys.stderr)
    print(f"[saved] {last_run_path.relative_to(ROOT)}", file=sys.stderr)
    print(final)


if __name__ == "__main__":
    main()
