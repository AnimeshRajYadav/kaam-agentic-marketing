"""
Signal — SEO & Content Strategy Agent (Sub-agent #3)

Reads a per-startup SEO intake file (containing Lumen's brand strategy + optional
Scribe copy + user intake) and produces an `<seo_strategy>` XML block matching
output_schema.xml.

Model layer: OpenRouter (OpenAI-compatible HTTP API). Free models by default,
with automatic retry-and-fallback across multiple models on 429s.

Research: Tavily search + extract (required). Firecrawl as fallback scraper
(env-gated). DataForSEO and SerpAPI optionally provide real volume data; both
return helpful error strings (never crash) when their keys aren't configured.

Upstream: reads Lumen's brand_strategy JSON from ../brand_strategy_agent_starter/memory/
          optionally also Scribe's website_copy JSON from ../website_copy_agent_starter/memory/

Usage:
    python -X utf8 agent.py --intake examples/<slug>_seo_intake.md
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

# Auto-load .env from project root. python-dotenv respects existing env vars
# (override=False) so shell-set values win over .env values.
load_dotenv(ROOT / ".env", override=False)
# Shared fallback: one .env at the repo root serves every agent (per-agent .env wins).
load_dotenv(ROOT.parent / ".env", override=False)

BASE_URL = os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
MAX_TOKENS = 8192
# Signal makes more tool calls than Lumen/Scribe — research-heavy by design.
# After the 2026-05-26 thin-output lesson, the floor was raised: minimum research
# is now ~15 tool calls per run (3 pillars × 4 calls each + must-rank lookups).
# 20 turns gives headroom for retries and the final drafting turn.
MAX_AGENT_TURNS = 20

# Fallback model list — tried in order. Each model gets up to 3 retries on 429.
FALLBACK_MODELS = [
    os.getenv("OPENROUTER_MODEL", "openai/gpt-oss-120b:free"),
    "meta-llama/llama-4-maverick:free",
    "google/gemma-3-27b-it:free",
    "mistralai/mistral-7b-instruct:free",
]
_seen: set[str] = set()
FALLBACK_MODELS = [m for m in FALLBACK_MODELS if not (m in _seen or _seen.add(m))]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def load_system_prompt() -> str:
    return (ROOT / "system_prompt.xml").read_text(encoding="utf-8")


def load_output_schema() -> str:
    """Loaded and injected into the user message.

    Cross-agent learning (LEARNINGS.md, Scribe first run): models cannot read
    files. The schema must be in the prompt or the model improvises its own
    structure. Lumen embeds the schema in system_prompt.xml; Scribe and Signal
    load output_schema.xml and inject it into the user message. Either pattern
    works — but a file *reference* without inclusion always fails.
    """
    return (ROOT / "output_schema.xml").read_text(encoding="utf-8")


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

    Convention: examples/<slug>_seo_intake.md → <slug>
    """
    stem = intake_path.stem
    if stem.endswith("_seo_intake"):
        return stem[: -len("_seo_intake")]
    return stem


def extract_intake_slug(intake_path: Path) -> str | None:
    """Read the intake file for an explicit slug declaration.

    Looks for `<slug>...</slug>` (XML embedded in markdown) or `slug: ...`
    (YAML-ish header). Owner-specified slug ALWAYS wins over slugify(startup_name),
    which has historically produced wrong forms (e.g. "northwind-international"
    instead of intake-specified "northwindstudio").

    Added 2026-05-29 to fix PROTOCOL.md code-fix backlog #1 (slug normalization
    recurred 6+ times in a single session — finally shipping the fix).
    """
    try:
        text = intake_path.read_text(encoding="utf-8")
    except Exception:
        return None
    m = re.search(r"<slug>\s*([a-z0-9_\-]+)\s*</slug>", text, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip().lower()
    m = re.search(r"(?m)^\s*slug\s*:\s*`?([a-z0-9_\-]+)`?\s*$", text, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip().lower()
    return None


def extract_startup_name(xml_text: str) -> str | None:
    """Best-effort parse of <startup_name> from the XML for fallback save."""
    m = re.search(r"<startup_name>(.*?)</startup_name>", xml_text, flags=re.DOTALL)
    if m:
        return m.group(1).strip()
    return None


# Required top-level elements per output_schema.xml. If the schema changes,
# update this list. Cross-agent baseline rule (per MARKETING_DEPARTMENT_BRIEF
# §4.3b): every agent must validate schema compliance before save.
SCHEMA_REQUIRED_TOP_LEVEL = [
    "meta",
    "content_pillars",
    "topic_clusters",
    "quick_wins",
    "content_calendar",
    "linking_strategy",
    "serp_audit",  # added 2026-05-26 — competitor URL audit per cluster (substantive output upgrade)
    "aeo_opportunities",   # v1.1 2026-07-06 — AEO was structurally optional; now required to ship
    "site_map",            # v1.1 2026-07-06 — enumerate every route (denominator for AEO coverage)
    "aeo_route_coverage",  # v1.1 2026-07-06 — every route must have an explicit AEO decision
    "handoff",
    "data_confidence",
    "assumptions",
]


def validate_schema_compliance(xml: str) -> list[str]:
    """Return missing required top-level element names. Empty list = pass."""
    missing: list[str] = []
    for elem in SCHEMA_REQUIRED_TOP_LEVEL:
        if f"<{elem}>" not in xml and f"<{elem} " not in xml:
            missing.append(elem)
    return missing


def validate_no_fabricated_volumes(xml_text: str, keyword_volume_mode: str) -> list[str]:
    """Catch fabricated volume numbers in BOTH modes.

    Tavily-inferred mode: scan for any volume-shaped patterns. Inferred mode is
    supposed to use demand_signal + demand_basis only — any raw number is suspect.

    Api mode: still scan for suspicious patterns. The 2026-05-26 first run showed
    the model labeling fabricated volumes with "SerpAPI YYYY-MM-DD" even though
    SerpAPI never returned volume data. This catches the post-hoc forensic case:
    if api_source is SerpAPI and there are absolute volume claims, that's a red
    flag (SerpAPI doesn't expose absolute volumes with a standard key).
    """
    warnings: list[str] = []

    # Common volume-shape patterns. We catch these in BOTH modes — if they exist,
    # they need a verified source. Validation against actual API responses is
    # too brittle to do here; we flag and let the human review.
    # Each pattern requires a NUMBER nearby — generic mentions of "monthly volume"
    # in upgrade_path text are not fabrications.
    suspicious_patterns = [
        r"\d{1,3},\d{3}\s*(?:searches|search volume)",
        r"<volume>\s*\d+\s*</volume>",
        r"monthly volume[^<]*\d{3,}",  # "monthly volume" followed by a 3+ digit number
        r"\b\d{3,}\s*(?:monthly|per month)\b",  # "5000 monthly", "1200 per month"
        r"search volume[^<]*\d{3,}",
    ]
    for pattern in suspicious_patterns:
        matches = re.findall(pattern, xml_text, flags=re.IGNORECASE)
        if matches:
            sample = matches[:3] if isinstance(matches, list) else [matches]
            label = "Volume-shaped data present"
            if keyword_volume_mode == "tavily-inferred":
                label = "Possible FABRICATED volume (mode=tavily-inferred — should have demand_signal only)"
            warnings.append(f"{label} via pattern {pattern!r}: {sample}")

    # SerpAPI-specific: if the output cites SerpAPI as a volume source, that's
    # always suspicious because SerpAPI doesn't natively give absolute volumes.
    serpapi_source_matches = re.findall(r"<volume_source>\s*SerpAPI[^<]*</volume_source>", xml_text)
    if serpapi_source_matches:
        warnings.append(
            f"CRITICAL: <volume_source>SerpAPI</volume_source> cited in {len(serpapi_source_matches)} "
            "keyword(s), but SerpAPI does NOT provide absolute volumes with a standard API key. "
            "These volumes are almost certainly fabricated."
        )

    return warnings


def validate_no_placeholder_urls(xml_text: str) -> list[str]:
    """Catch fabricated / placeholder URLs in SERP-audit and AEO blocks.

    Added 2026-05-29 (v3 strengthening) after both v1 and v2 Signal runs on
    Northwind Studio shipped SERP-audit URLs using `example.com`,
    `@startup`, `@example`, `xyz` placeholders, and obviously-fake 7-digit
    numeric IDs (`1234567`). The validator was in the v1 LEARNINGS backlog
    but only landed in v3.

    Flags any URL containing:
      - example.com (reserved placeholder domain per RFC 2606)
      - @example / @startup / @user (placeholder handles)
      - /xyz/ or /1234567/ (placeholder paths/IDs)
      - obvious numeric placeholders like comments/1234567/
    """
    warnings: list[str] = []

    url_pattern = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
    urls = url_pattern.findall(xml_text)

    placeholder_signals = [
        (r"example\.com", "reserved placeholder domain (RFC 2606)"),
        (r"@example\b", "placeholder Medium handle '@example'"),
        (r"@startup\b", "placeholder Medium handle '@startup'"),
        (r"@user\b", "placeholder handle '@user'"),
        (r"/xyz(/|$)", "placeholder path segment '/xyz'"),
        (r"/comments/[a-z]{2,4}(/|$)", "placeholder Reddit comment ID (too short)"),
        (r"/articles/[a-z\-]+$", "generic dev.to URL pattern — verify (dev.to URLs end in -<id>)"),
        (r"/posts/[a-z\-]+$", "generic Product Hunt pattern — verify"),
    ]

    for url in urls:
        for pat, why in placeholder_signals:
            if re.search(pat, url, flags=re.IGNORECASE):
                warnings.append(f"PLACEHOLDER URL '{url}' — {why}. Reject or replace before shipping.")
                break

    return warnings


def validate_citation_worthiness_honest(xml_text: str) -> list[str]:
    """Catch inflated 10/10 citation_worthiness_score values.

    Added 2026-05-29 (v3 strengthening). In the v2 Northwind run, every
    <citation_worthiness_score> scored 10/10 with rationales like "all rubric
    items met". That's self-flattery, not honest evaluation. The rubric
    designed total ≥6 to ship — a 10 should be exceedingly rare and require
    specific per-criterion evidence in the rationale.

    Flags any citation_target with:
      - total = 10
      - AND rationale shorter than 30 words
      - OR rationale doesn't mention specific evidence per sub-score
    """
    warnings: list[str] = []

    target_blocks = re.findall(
        r"<citation_target>.*?</citation_target>", xml_text, flags=re.DOTALL
    )
    for i, block in enumerate(target_blocks, 1):
        total_m = re.search(r"<total>\s*(\d+)\s*</total>", block)
        if not total_m:
            continue
        total = int(total_m.group(1))
        rationale_m = re.search(
            r"<rationale>(.*?)</rationale>", block, flags=re.DOTALL
        )
        rationale = (rationale_m.group(1) if rationale_m else "").strip()
        words = len(rationale.split())
        if total == 10 and words < 30:
            warnings.append(
                f"citation_target #{i}: total=10 with thin rationale ({words} words). "
                "10/10 should be exceedingly rare and require per-criterion evidence. "
                f"Rationale: {rationale!r}"
            )
        if total == 10 and not any(
            keyword in rationale.lower()
            for keyword in [
                "first_sentence",
                "first sentence",
                "named",
                "source",
                "schema",
                "recency",
                "differentiated",
            ]
        ):
            warnings.append(
                f"citation_target #{i}: total=10 but rationale doesn't reference any "
                "of the 6 sub-criteria by name. Honest rationale must explain each."
            )

    return warnings


def validate_aeo_route_coverage(xml_text: str) -> list[str]:
    """Enforce that EVERY route in <site_map> has an AEO decision in <aeo_route_coverage>.

    Added v1.1 2026-07-06 to fix "AEO not actually applied per-site" — the flaw where
    AEO existed for the top 3-5 query targets but whole routes of the site got no AEO
    treatment and nothing caught it. This is the per-site enforcement layer.

    Flags:
      - site_map present but aeo_route_coverage missing (or vice versa)
      - any site_map route <path> with no matching <coverage><path>
      - routes_covered count != number of site_map routes
      - a <coverage> whose coverage_level requires fields it doesn't have
    """
    warnings: list[str] = []
    has_sitemap = "<site_map>" in xml_text
    has_coverage = "<aeo_route_coverage>" in xml_text
    if not has_sitemap and not has_coverage:
        # Both missing is caught by schema_compliance; nothing extra to say here.
        return warnings
    if has_sitemap != has_coverage:
        warnings.append(
            "AEO per-site coverage broken: one of <site_map> / <aeo_route_coverage> is "
            "present without the other. Both are required so every route maps to an AEO decision."
        )
        return warnings

    sitemap_block = re.search(r"<site_map>(.*?)</site_map>", xml_text, flags=re.DOTALL)
    coverage_block = re.search(
        r"<aeo_route_coverage>(.*?)</aeo_route_coverage>", xml_text, flags=re.DOTALL
    )
    if not sitemap_block or not coverage_block:
        return warnings  # malformed; schema check will flag structure

    site_paths = re.findall(r"<path>\s*(.*?)\s*</path>", sitemap_block.group(1), flags=re.DOTALL)
    site_paths = [p.strip() for p in site_paths if p.strip() and "REQUIRED" not in p]

    cov_segments = re.findall(
        r"<coverage>(.*?)</coverage>", coverage_block.group(1), flags=re.DOTALL
    )
    covered_paths: set[str] = set()
    for seg in cov_segments:
        p = re.search(r"<path>\s*(.*?)\s*</path>", seg, flags=re.DOTALL)
        level = re.search(r"<coverage_level>\s*(.*?)\s*</coverage_level>", seg, flags=re.DOTALL)
        path = p.group(1).strip() if p else ""
        lvl = (level.group(1).strip() if level else "").lower()
        if path:
            covered_paths.add(path)
        # Per-level required-field checks.
        if lvl == "answer_block" and "<answer_first_sentence>" not in seg:
            warnings.append(
                f"AEO coverage for route '{path}': level=answer_block but no "
                "<answer_first_sentence>. Every answer_block route needs its lead answer."
            )
        if lvl == "full_treatment" and "<citation_target_rank>" not in seg:
            warnings.append(
                f"AEO coverage for route '{path}': level=full_treatment but no "
                "<citation_target_rank> pointing to the deep citation_target."
            )
        if lvl == "not_applicable" and "<not_applicable_reason>" not in seg:
            warnings.append(
                f"AEO coverage for route '{path}': level=not_applicable but no reason given. "
                "Skipping AEO on a route must be justified."
            )

    # Every enumerated route must be covered.
    uncovered = [p for p in site_paths if p not in covered_paths]
    if uncovered:
        warnings.append(
            f"AEO NOT applied to {len(uncovered)} route(s): {', '.join(uncovered[:8])}"
            f"{' …' if len(uncovered) > 8 else ''}. Every site_map route MUST have an "
            "<aeo_route_coverage> entry (full_treatment / answer_block / not_applicable)."
        )

    # routes_covered self-report should match the site_map count.
    rc = re.search(r"<routes_covered>\s*(\d+)\s*</routes_covered>", coverage_block.group(1))
    if rc and site_paths and int(rc.group(1)) != len(site_paths):
        warnings.append(
            f"routes_covered={rc.group(1)} but site_map lists {len(site_paths)} routes. "
            "These must match — AEO coverage is incomplete or miscounted."
        )

    return warnings


def determine_keyword_volume_mode() -> tuple[str, str | None]:
    """Inspect env vars to decide which volume mode to run in.

    Returns (mode, api_source) where:
      mode is "api" or "tavily-inferred"
      api_source is "DataForSEO" / None

    CRITICAL LESSON from 2026-05-26 first Signal run: SerpAPI alone CANNOT
    provide absolute search volumes with just an API key (the `google_keyword_overview`
    endpoint cited in the original spec does NOT exist — returns HTTP 400). SerpAPI's
    `google_trends` only returns RELATIVE interest scores (0-100), not absolute volume.

    Only DataForSEO promotes mode to "api". SerpAPI by itself stays in tavily-inferred
    mode — the agent can still call serpapi_volume for relative trend signals but must
    NOT produce absolute volume numbers.
    """
    if os.getenv("DATAFORSEO_LOGIN") and os.getenv("DATAFORSEO_PASSWORD"):
        return "api", "DataForSEO"
    # SerpAPI is research-only (trends + SERP), not a volume source.
    return "tavily-inferred", None


# ---------------------------------------------------------------------------
# Tool definitions (OpenAI function-calling shape) — 8 tools
# ---------------------------------------------------------------------------

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "tavily_search",
            "description": (
                "Search the web to research keyword demand, SERP competition, competitor "
                "content, and trending topics in the startup's category."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "max_results": {"type": "integer", "default": 8},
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
                "Extract full content from a competitor article or SERP result URL. "
                "Use to understand what winning content looks like for a keyword."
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
                "Fallback scraper for JS-heavy competitor blog pages where tavily_extract "
                "returns thin content."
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
                "Read upstream agent output for a startup slug. agent='lumen' (default) "
                "reads brand_strategy from Lumen. agent='scribe' reads website_copy from "
                "Scribe (returns no_prior_run JSON if Scribe hasn't run yet — non-fatal)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string"},
                    "agent": {
                        "type": "string",
                        "enum": ["lumen", "scribe"],
                        "description": "Which upstream agent's memory to read. Default: lumen.",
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
            "description": "Read Signal's prior SEO strategy output for a startup slug, if it exists.",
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
            "description": "Save Signal's seo_strategy XML output for a startup slug to the memory/ folder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string"},
                    "xml_content": {
                        "type": "string",
                        "description": "The full <seo_strategy> XML block.",
                    },
                    "metadata": {
                        "type": "object",
                        "description": "Optional: model used, run date, keyword_volume_mode, etc.",
                    },
                },
                "required": ["slug", "xml_content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "dataseo_volume",
            "description": (
                "Get real keyword search volume, CPC, and competition data from DataForSEO. "
                "Returns a helpful error string (never crashes) if DATAFORSEO_LOGIN/PASSWORD "
                "are not set."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "keywords": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of keywords to look up. Max 50 per call.",
                    },
                    "location_code": {
                        "type": "integer",
                        "description": "DataForSEO location code. Default: 2840 (United States).",
                        "default": 2840,
                    },
                    "language_code": {"type": "string", "default": "en"},
                },
                "required": ["keywords"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "serpapi_volume",
            "description": (
                "Get RELATIVE Google Trends interest (0-100 score, NOT absolute volume) "
                "for a keyword. Use to gauge directional demand. Returns helpful error "
                "if SERPAPI_KEY not set."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {"type": "string"},
                    "location": {"type": "string", "default": "United States"},
                    "language": {"type": "string", "default": "en"},
                },
                "required": ["keyword"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "serpapi_related_searches",
            "description": (
                "Get RELATED queries that people search alongside the keyword (Google "
                "Trends data via SerpAPI). Returns 'top' (consistent over time) + "
                "'rising' (gaining momentum). Critical for keyword expansion — these "
                "are real user behaviors, not guesses."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {"type": "string"},
                },
                "required": ["keyword"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "serpapi_people_also_ask",
            "description": (
                "Get 'People Also Ask' questions + top 5 organic ranking URLs from a "
                "real Google SERP. Gold for FAQ sections, informational content seeds, "
                "and competitor URL discovery. Pass geo='np' to bias the SERP to Nepal."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {"type": "string"},
                    "geo": {
                        "type": "string",
                        "description": "Country code: 'np' for Nepal, 'in' for India, '' for default (US)",
                        "default": "",
                    },
                },
                "required": ["keyword"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "serpapi_trends_geo",
            "description": (
                "Get GEO breakdown of Google Trends interest — shows WHERE the demand is "
                "concentrated. Essential for local businesses to verify their market exists."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {"type": "string"},
                },
                "required": ["keyword"],
            },
        },
    },
]


# ---------------------------------------------------------------------------
# Tool implementations — each returns a JSON string (per agent convention)
# ---------------------------------------------------------------------------


def tool_tavily_search(query: str, max_results: int = 8) -> str:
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


def tool_upstream_strategy_read(slug: str, agent: str = "lumen") -> str:
    """Read upstream agent JSON for a slug.

    agent='lumen'  → ../brand_strategy_agent_starter/memory/<slug>.json (REQUIRED for Signal)
    agent='scribe' → ../website_copy_agent_starter/memory/<slug>.json (OPTIONAL — non-fatal if missing)
    """
    if agent == "lumen":
        path = ROOT.parent / "brand_strategy_agent_starter" / "memory" / f"{slug}.json"
        agent_label = "Lumen"
        next_trigger = "lets use lumen"
    elif agent == "scribe":
        path = ROOT.parent / "website_copy_agent_starter" / "memory" / f"{slug}.json"
        agent_label = "Scribe"
        next_trigger = "lets use scribe"
    else:
        return json.dumps({"error": f"Unknown agent: {agent!r}. Use 'lumen' or 'scribe'."})

    if not path.exists():
        return json.dumps(
            {
                "error": f"No {agent_label} output found for slug '{slug}'.",
                "hint": f"Run '{next_trigger}' first to generate the upstream output.",
                "expected_path": str(path),
                # Scribe is optional for Signal; flag it explicitly so the model knows.
                "is_optional_for_signal": agent == "scribe",
            }
        )
    try:
        return path.read_text(encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": f"{type(e).__name__}: {e}", "path": str(path)})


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
        "agent": "signal",
        "generated_on": datetime.date.today().isoformat(),
        "xml": xml_content,
        "metadata": metadata or {},
    }
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        last_run_path = ROOT / "last_run.xml"
        last_run_path.write_text(xml_content, encoding="utf-8")
        return json.dumps({"status": "saved", "path": str(path.relative_to(ROOT))})
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": f"{type(e).__name__}: {e}", "path": str(path)})


def tool_dataseo_volume(
    keywords: list[str], location_code: int = 2840, language_code: str = "en"
) -> str:
    """Real keyword volume from DataForSEO. Returns error JSON (no crash) if not configured."""
    login = os.getenv("DATAFORSEO_LOGIN")
    password = os.getenv("DATAFORSEO_PASSWORD")
    if not login or not password:
        return json.dumps(
            {
                "error": "DATAFORSEO_LOGIN or DATAFORSEO_PASSWORD not set in .env.",
                "hint": (
                    "Add credentials to .env to enable real volume data, or fall back to "
                    "tavily-inferred demand signals (research via tavily_search instead)."
                ),
            }
        )

    try:
        import requests
        from requests.auth import HTTPBasicAuth
    except ImportError:
        return json.dumps({"error": "requests not installed."})

    payload = [
        {
            "keywords": keywords,
            "location_code": location_code,
            "language_code": language_code,
        }
    ]

    try:
        response = requests.post(
            "https://api.dataforseo.com/v3/keywords_data/google_ads/search_volume/live",
            auth=HTTPBasicAuth(login, password),
            json=payload,
            timeout=30,
        )
        response.raise_for_status()
        return json.dumps(response.json())
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": f"{type(e).__name__}: {e}"})


def tool_serpapi_related_searches(keyword: str) -> str:
    """Get RELATED queries from Google Trends via SerpAPI. Gold for keyword expansion.

    Returns the queries people search alongside `keyword`. These are far more useful
    than guessing — they show actual search behavior and surface adjacent intents.
    """
    api_key = os.getenv("SERPAPI_KEY")
    if not api_key:
        return json.dumps({"error": "SERPAPI_KEY not set."})
    try:
        import requests
    except ImportError:
        return json.dumps({"error": "requests not installed."})
    try:
        r = requests.get(
            "https://serpapi.com/search",
            params={
                "engine": "google_trends",
                "q": keyword,
                "data_type": "RELATED_QUERIES",
                "api_key": api_key,
            },
            timeout=30,
        )
        r.raise_for_status()
        data = r.json()
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": f"{type(e).__name__}: {e}"})

    rq = data.get("related_queries", {})
    top = rq.get("top", [])[:10] if isinstance(rq, dict) else []
    rising = rq.get("rising", [])[:10] if isinstance(rq, dict) else []
    return json.dumps(
        {
            "source": "SerpAPI Google Trends Related Queries",
            "keyword": keyword,
            "top_related": [
                {"query": q.get("query"), "extracted_value": q.get("extracted_value")}
                for q in top
            ],
            "rising_related": [
                {"query": q.get("query"), "extracted_value": q.get("extracted_value")}
                for q in rising
            ],
            "note": "extracted_value is relative trend score. NOT absolute search volume.",
        }
    )


def tool_serpapi_people_also_ask(keyword: str, geo: str = "") -> str:
    """Get 'People Also Ask' questions from a real Google SERP via SerpAPI.

    These are the literal questions users ask. Pure gold for FAQ sections,
    informational content seeds, and understanding query intent.
    """
    api_key = os.getenv("SERPAPI_KEY")
    if not api_key:
        return json.dumps({"error": "SERPAPI_KEY not set."})
    try:
        import requests
    except ImportError:
        return json.dumps({"error": "requests not installed."})
    try:
        params = {
            "engine": "google",
            "q": keyword,
            "api_key": api_key,
            "num": 10,
        }
        if geo:
            params["gl"] = geo  # country code, e.g. "np" for Nepal
        r = requests.get("https://serpapi.com/search", params=params, timeout=30)
        r.raise_for_status()
        data = r.json()
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": f"{type(e).__name__}: {e}"})

    paa = data.get("related_questions", []) or []
    related = data.get("related_searches", []) or []
    organic = data.get("organic_results", []) or []
    return json.dumps(
        {
            "source": "SerpAPI Google Search",
            "keyword": keyword,
            "geo": geo or "default",
            "people_also_ask": [
                {"question": q.get("question"), "snippet": (q.get("snippet") or "")[:300]}
                for q in paa[:8]
            ],
            "related_searches": [r.get("query") for r in related[:10]],
            "top_organic_urls": [
                {"position": r.get("position"), "title": r.get("title"), "url": r.get("link")}
                for r in organic[:5]
            ],
        }
    )


def tool_serpapi_trends_geo(keyword: str) -> str:
    """Get geo breakdown of Google Trends interest for a keyword.

    Shows WHERE the demand is concentrated — critical for local businesses.
    """
    api_key = os.getenv("SERPAPI_KEY")
    if not api_key:
        return json.dumps({"error": "SERPAPI_KEY not set."})
    try:
        import requests
    except ImportError:
        return json.dumps({"error": "requests not installed."})
    try:
        r = requests.get(
            "https://serpapi.com/search",
            params={
                "engine": "google_trends",
                "q": keyword,
                "data_type": "GEO_MAP_0",
                "api_key": api_key,
            },
            timeout=30,
        )
        r.raise_for_status()
        data = r.json()
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": f"{type(e).__name__}: {e}"})

    geo = data.get("interest_by_region", []) or []
    top = sorted(
        [g for g in geo if g.get("extracted_value", 0) > 0],
        key=lambda g: g.get("extracted_value", 0),
        reverse=True,
    )[:10]
    return json.dumps(
        {
            "source": "SerpAPI Google Trends Geo",
            "keyword": keyword,
            "top_regions": [
                {"location": g.get("location"), "interest_0_to_100": g.get("extracted_value")}
                for g in top
            ],
            "note": "interest_0_to_100 is relative. NOT absolute volume.",
        }
    )


def tool_serpapi_volume(
    keyword: str, location: str = "United States", language: str = "en"
) -> str:
    """Get RELATIVE interest data from SerpAPI Google Trends.

    IMPORTANT: SerpAPI does NOT provide absolute search volume with a standard API
    key. This function uses the `google_trends` engine which returns INTEREST OVER
    TIME (a 0-100 relative score), NOT absolute monthly search counts. The agent
    must NOT translate these scores into fabricated absolute volumes.

    Returns relative interest data + SERP snapshot. Use it to gauge directional
    demand, not for absolute volume claims.
    """
    api_key = os.getenv("SERPAPI_KEY")
    if not api_key:
        return json.dumps(
            {
                "error": "SERPAPI_KEY not set in .env.",
                "hint": (
                    "Add key to .env to enable Google Trends relative interest data, "
                    "or fall back to tavily-inferred demand signals."
                ),
            }
        )

    try:
        import requests
    except ImportError:
        return json.dumps({"error": "requests not installed."})

    # Use google_trends for relative interest. SerpAPI does NOT expose absolute
    # search volume with an API key alone (volume APIs require Google Ads OAuth
    # or paid keyword databases like DataForSEO).
    try:
        response = requests.get(
            "https://serpapi.com/search",
            params={
                "engine": "google_trends",
                "q": keyword,
                "data_type": "TIMESERIES",
                "geo": "",  # global; can be set via location interpretation
                "api_key": api_key,
            },
            timeout=30,
        )
        response.raise_for_status()
        data = response.json()
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": f"{type(e).__name__}: {e}"})

    # Extract the average interest score (0-100 relative) so the model has a
    # compact signal to work with, plus the raw timeseries for richer analysis.
    iot = data.get("interest_over_time", {}).get("timeline_data", [])
    if iot:
        values = []
        for point in iot:
            for v in point.get("values", []):
                ev = v.get("extracted_value")
                if isinstance(ev, (int, float)):
                    values.append(ev)
        avg_interest = sum(values) / len(values) if values else None
    else:
        avg_interest = None

    return json.dumps(
        {
            "source": "SerpAPI Google Trends",
            "warning": (
                "Returns RELATIVE interest (0-100 Google Trends score), NOT absolute "
                "search volume. Do NOT report a monthly volume number based on this. "
                "Use it to assess directional demand only."
            ),
            "keyword": keyword,
            "average_interest_0_to_100": avg_interest,
            "data_points": len(iot),
            "raw_timeseries_head": iot[:3] if iot else [],
        }
    )


TOOL_DISPATCH = {
    "tavily_search": tool_tavily_search,
    "tavily_extract": tool_tavily_extract,
    "firecrawl_extract": tool_firecrawl_extract,
    "upstream_strategy_read": tool_upstream_strategy_read,
    "memory_read": tool_memory_read,
    "memory_write": tool_memory_write,
    "dataseo_volume": tool_dataseo_volume,
    "serpapi_volume": tool_serpapi_volume,
    "serpapi_related_searches": tool_serpapi_related_searches,
    "serpapi_people_also_ask": tool_serpapi_people_also_ask,
    "serpapi_trends_geo": tool_serpapi_trends_geo,
}


# ---------------------------------------------------------------------------
# Retry-and-fallback wrapper (same pattern as Scribe)
# ---------------------------------------------------------------------------


def call_with_retry_and_fallback(client: OpenAI, **kwargs: Any) -> Any:
    """Call client.chat.completions.create with multi-model fallback.

    Each model in FALLBACK_MODELS gets up to 3 retries on 429 with exponential
    backoff (2s, 4s, 8s). If all retries fail for a model, move to the next.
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
                    raise
                wait = 2 ** (attempt + 1)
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


SIGNAL_USER_MESSAGE_TEMPLATE = """\
You are Signal, the SEO & Content Strategy Agent.

Your input (brand strategy + SEO intake) is below:
<intake>
{intake_content}
</intake>

Keyword volume mode: {keyword_volume_mode}
{volume_api_note}

Your output MUST exactly match this XML schema (same element names, same nesting,
same required fields). Do not rename, omit, or restructure:

<output_schema_to_match>
{schema_content}
</output_schema_to_match>

═══════════════════════════════════════════════════════════════════════════════
MANDATORY RESEARCH PHASE — DO NOT SKIP. Thin output happens when this is skipped.
═══════════════════════════════════════════════════════════════════════════════

You MUST make AT LEAST these tool calls before drafting the output. The bar for
this run is 15+ tool calls minimum. Anything less = thin output = unusable.

1. **upstream_strategy_read** ×2 — once with agent="lumen" (required), once with
   agent="scribe" (optional, may return no_prior_run).

2. **memory_read** — check if Signal has run before on this slug.

3. **serpapi_related_searches** on EACH of the must-rank keywords from the intake.
   The user's must-rank list is the seed. Use these tools to EXPAND it. The "top"
   and "rising" queries returned are your keyword universe — most of your cluster
   keywords should come from this real data, not from your guesses.

4. **serpapi_people_also_ask** on the 3-4 most important keywords, with geo set
   to the startup's country (e.g. geo="np" for Nepal). The PAA questions become
   FAQ items and informational content seeds. The top_organic_urls returned are
   your competitor list — use them in step 6.

5. **serpapi_trends_geo** on the seed keyword for each cluster. Confirm the demand
   actually exists in the startup's geo. If a keyword has zero interest in the
   startup's region, demote it or drop it.

6. **tavily_extract** on AT LEAST 2 top-ranking competitor URLs per cluster (use
   the URLs returned by serpapi_people_also_ask). Quote a phrase from each in
   competition_basis or in the new serp_audit section. "Niche blogs rank" is
   NOT sufficient — name the URLs.

7. **tavily_search** on 1-2 forum queries to gather user voice
   (e.g. "kulhad coffee reddit", "matka coffee quora", "<startup category> review nepal").
   These surface real customer language for content briefs.

8. **ROUTE ENUMERATION for <site_map>** — build the full route list of the website:
   - EXISTING site: the intake carries the crawled route list (Claude Code ran tavily_map /
     read sitemap.xml before calling you). Use every route it lists. If the intake also gives
     a domain, you may tavily_extract key routes to confirm purpose/intent.
   - GREENFIELD (no site yet): the intake carries the PLANNED route list from Scribe/Lumen
     (home, services, about, contact, per-service pages, blog, etc.). Use that.
   Enumerate EVERY route — this is the denominator for AEO coverage. A route you don't list is
   a page that ships with no answer-engine optimization.

═══════════════════════════════════════════════════════════════════════════════
QUALITY BAR — every claim must be specific
═══════════════════════════════════════════════════════════════════════════════

- "Multiple Reddit threads" is FORBIDDEN as a demand_basis. Required format:
  "Top related query: '<query>' (trend score ~XX). PAA includes '<question>'."
  OR
  "Top ranking URL: <url> — title: '<title>'. SERP composition: <observation>."
  EVERY demand_basis must cite a specific URL, query, or quoted snippet from
  your tool results. NO vague summaries.

- The four user must-rank keywords MUST each appear as a named keyword in the
  topic_clusters block, NOT just in passing mentions. If demand is low for one,
  still include it but explain the low signal.

- Each <cluster> MUST have a UNIQUE seed_keyword. Two clusters cannot share
  the same seed. If you find yourself reusing a seed, restructure: split into
  finer-grained pillars or merge those clusters.

- Add 2-3 keywords per cluster that came from serpapi_related_searches results.
  These are gold — they're what real users search.

- Each cluster must have a <serp_audit> block listing the top 3 ranking URLs
  + a one-line angle observation per URL + a "content_gap" sentence describing
  what those URLs DON'T cover that our content should.

<must_pass_before_output>
1. Every keyword has an intent label (informational/navigational/commercial/transactional).
2. Every keyword has demand_signal AND demand_basis. demand_basis cites a specific URL, related query, or PAA question — NOT vague summary.
3. If mode is "tavily-inferred": ZERO raw volume numbers anywhere. No "12,000 searches". No "CPC: $4".
4. competition_basis cites specific top-ranking URLs by name (from serpapi_people_also_ask.top_organic_urls).
5. Calendar entry count = AT LEAST the cadence floor. If intake says "4+/week" → minimum 16 entries. Less = fail.
6. Every calendar entry has: week, day_of_week, title, target_keyword, intent, format, word_count_target, content_pillar, primary_cta, brief_hook.
7. Avoid topics list checked — none in output.
8. If Scribe has run: ALL of its primary + secondary keywords appear in keyword architecture.
9. freshness_note in <meta> with today's date.
10. <assumptions> populated.
11. Output begins with <seo_strategy>, ends with </seo_strategy>. No markdown fences.
12. ALL required top-level blocks present: <meta>, <content_pillars>, <topic_clusters>, <quick_wins>, <content_calendar>, <linking_strategy>, <serp_audit>, <aeo_opportunities>, <site_map>, <aeo_route_coverage>, <handoff>, <data_confidence>, <assumptions>. That's 13 blocks now.
13. AEO PER-SITE COVERAGE (v1.1) — the site's AEO is only complete when EVERY route is covered:
    a. <site_map> enumerates EVERY route of the website. Existing site: use the crawled/sitemap
       route list from the intake. Greenfield: use the planned route list from Scribe/intake.
       Set total_routes = the exact number of <route> entries. Omitting routes = failure.
    b. <aeo_route_coverage> has ONE <coverage> per site_map route, path matching EXACTLY.
       routes_covered MUST equal site_map.total_routes.
    c. Each route's coverage_level is full_treatment (points to a citation_target rank),
       answer_block (has an <answer_first_sentence> + schema_type), or not_applicable (has a
       <not_applicable_reason>). NO route is left without a decision.
    d. Full-treatment routes (deep page_skeletons in <aeo_opportunities>) are capped at 5 for
       token safety — pick the highest-intent routes. All remaining routes get answer_block.
14. <aeo_opportunities> is REQUIRED, not optional. entity_disambiguation filled; every
    citation_target has an answer_engine_check.currently_cited_sources sourced from real SERP
    data (serpapi_people_also_ask.top_organic_urls) — not guessed.
13. Each <cluster> has a UNIQUE seed_keyword.
14. <serp_audit> contains one <cluster_serp> per cluster, each with 3 top URLs.
15. User's 4 must-rank keywords ALL appear as named <keyword><phrase>.
16. At least 2 keywords per cluster come from serpapi_related_searches results.
All 16 must pass. Fix failures before outputting.
</must_pass_before_output>

Begin your output now. Output only the XML. No preamble.
"""


def run_agent(intake_content: str, keyword_volume_mode: str, api_source: str | None) -> tuple[str, str]:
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
            "X-Title": os.getenv("OPENROUTER_APP_TITLE", "Signal - SEO and Content Strategy Agent"),
        },
    )

    system_prompt = load_system_prompt()
    schema_content = load_output_schema()

    if keyword_volume_mode == "api":
        volume_api_note = f"Volume API available: {api_source}. Use the matching tool when you need real volumes."
    else:
        volume_api_note = (
            "No volume API configured — use tavily_search for demand signals only. "
            "DO NOT INVENT VOLUME NUMBERS. Use demand_signal + demand_basis fields instead."
        )

    user_message = SIGNAL_USER_MESSAGE_TEMPLATE.format(
        intake_content=intake_content,
        keyword_volume_mode=keyword_volume_mode,
        volume_api_note=volume_api_note,
        schema_content=schema_content,
    )

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]

    last_model_used = FALLBACK_MODELS[0]
    # Track how many times each tool was called — surfaced after the run so we
    # can verify research depth. Thin output correlates with low tool-call counts.
    tool_call_counts: dict[str, int] = {}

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
            # Print tool-call summary so user / future Claude Code sees research depth.
            if tool_call_counts:
                summary = ", ".join(f"{k}×{v}" for k, v in sorted(tool_call_counts.items()))
                total = sum(tool_call_counts.values())
                print(f"[research] {total} total tool calls — {summary}", file=sys.stderr)
                if total < 10:
                    print(
                        f"[warn] Research depth low ({total} tool calls). "
                        "Signal output may be thin. Consider rerun with stricter must_pass.",
                        file=sys.stderr,
                    )
            return strip_code_fences(msg.content or ""), last_model_used

        for tc in msg.tool_calls:
            tool_call_counts[tc.function.name] = tool_call_counts.get(tc.function.name, 0) + 1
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
        description="Signal — SEO & Content Strategy Agent (OpenRouter free models)",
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

    # Decide volume mode at runtime based on env vars.
    keyword_volume_mode, api_source = determine_keyword_volume_mode()
    print(
        f"[mode] keyword_volume_mode={keyword_volume_mode}"
        + (f" (api_source={api_source})" if api_source else ""),
        file=sys.stderr,
    )

    final_xml, model_used = run_agent(intake_content, keyword_volume_mode, api_source)

    # Warn but don't fail if the model didn't produce a well-shaped XML response.
    if not final_xml.lstrip().startswith("<seo_strategy"):
        print(
            "[warn] Final output does not start with <seo_strategy>. "
            "Saving anyway so you can inspect it.",
            file=sys.stderr,
        )

    # Structural schema check — catches the failure mode where the model invents
    # its own structure or omits required blocks. Downstream agents depend on these.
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
            f"[ok] Schema validation passed ({len(SCHEMA_REQUIRED_TOP_LEVEL)}/"
            f"{len(SCHEMA_REQUIRED_TOP_LEVEL)} required top-level elements present).",
            file=sys.stderr,
        )

    # Signal-specific: catch fabricated volume numbers in tavily-inferred mode.
    # Models love inventing search volumes; this regex sweep catches the common patterns.
    volume_warnings = validate_no_fabricated_volumes(final_xml, keyword_volume_mode)
    if volume_warnings:
        print("\n[warn] VOLUME FABRICATION CHECK:", file=sys.stderr)
        for w in volume_warnings:
            print(f"   {w}", file=sys.stderr)
        print(
            "   Review output carefully before using. Consider a retry — "
            "inferred mode should use demand_signal + demand_basis, not raw numbers.\n",
            file=sys.stderr,
        )
    else:
        print(
            f"[ok] Volume fabrication check passed (mode={keyword_volume_mode}).",
            file=sys.stderr,
        )

    # v3 STRENGTHENING (2026-05-29): URL placeholder validator + worthiness honesty.
    # Both were in the v1 LEARNINGS backlog and only shipped in v3 after the v2
    # Northwind Studio run exposed them recurring.
    placeholder_url_warnings = validate_no_placeholder_urls(final_xml)
    if placeholder_url_warnings:
        print("\n[warn] PLACEHOLDER URL CHECK:", file=sys.stderr)
        for w in placeholder_url_warnings:
            print(f"   {w}", file=sys.stderr)
        print(
            "   These URLs appear fabricated. Replace with real URLs from "
            "Tavily research before shipping.\n",
            file=sys.stderr,
        )
    else:
        print("[ok] Placeholder URL check passed.", file=sys.stderr)

    worthiness_warnings = validate_citation_worthiness_honest(final_xml)
    if worthiness_warnings:
        print("\n[warn] CITATION-WORTHINESS HONESTY CHECK:", file=sys.stderr)
        for w in worthiness_warnings:
            print(f"   {w}", file=sys.stderr)
        print(
            "   Inflated 10/10 scores reduce trust in the rubric. "
            "Real scores require per-criterion evidence.\n",
            file=sys.stderr,
        )
    else:
        print("[ok] Citation-worthiness honesty check passed.", file=sys.stderr)

    # v1.1 (2026-07-06): per-site AEO coverage enforcement. Fixes "AEO not applied
    # per-site" — every route in <site_map> must have an <aeo_route_coverage> decision.
    aeo_coverage_warnings = validate_aeo_route_coverage(final_xml)
    if aeo_coverage_warnings:
        print("\n[warn] AEO PER-SITE COVERAGE CHECK:", file=sys.stderr)
        for w in aeo_coverage_warnings:
            print(f"   {w}", file=sys.stderr)
        print(
            "   AEO must cover EVERY route (full_treatment / answer_block / not_applicable). "
            "Uncovered routes ship pages with no answer-engine optimization.\n",
            file=sys.stderr,
        )
    else:
        print("[ok] AEO per-site coverage check passed (every route has a decision).", file=sys.stderr)

    # Fallback save: the model is told to call memory_write, but free models
    # sometimes skip it. Always re-save here so the XML is never lost.
    #
    # SLUG RESOLUTION ORDER (fixed 2026-05-29 per PROTOCOL.md code-fix backlog #1):
    #   1. Intake file's explicit <slug>...</slug> or `slug: ...` field — wins
    #   2. Filename stem (examples/<slug>_seo_intake.md → <slug>) — fallback
    #   3. slugify(startup_name) — last resort, can produce wrong forms
    #
    # Slugifying startup_name produced 6+ wrong slugs in the 2026-05-29 Northwind run
    # ("northwind-international" instead of intake's "northwindstudio").
    intake_slug = extract_intake_slug(intake_path)
    if intake_slug:
        slug = intake_slug
        print(f"[slug] using intake-declared slug: {slug!r}", file=sys.stderr)
    else:
        fallback_slug = slugify(extract_startup_name(final_xml) or slug_from_intake_path(intake_path))
        slug = fallback_slug
        print(
            f"[slug] WARNING: intake has no <slug> field — falling back to slugify "
            f"= {slug!r}. To pin the slug, add `<slug>...</slug>` to the intake file.",
            file=sys.stderr,
        )

    memory_path = MEMORY_DIR / f"{slug}.json"
    payload = {
        "slug": slug,
        "agent": "signal",
        "generated_on": datetime.date.today().isoformat(),
        "xml": final_xml,
        "metadata": {
            "intake_path": str(intake_path),
            "model_used": model_used,
            "keyword_volume_mode": keyword_volume_mode,
            "volume_api_source": api_source,
            "schema_issues": schema_issues,
            "volume_warnings": volume_warnings,
            "placeholder_url_warnings": placeholder_url_warnings,
            "worthiness_warnings": worthiness_warnings,
            "aeo_coverage_warnings": aeo_coverage_warnings,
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
