"""
Buzz — Social Media Content Agent (Sub-agent #4)

Reads a per-startup social intake file (Lumen brand strategy + optional Scribe/Signal
+ user intake + trend research) and produces a `<social_content>` XML block with
full platform-native post drafts, hook scoring, content series concepts, and a
2-week publishing calendar.

Model layer: OpenRouter (OpenAI-compatible). Free models by default.

Tools (9):
- tavily_search, tavily_extract, firecrawl_extract — research
- upstream_read — reads Lumen OR Scribe OR Signal memory
- memory_read, memory_write — Buzz's own memory
- ayrshare_schedule, buffer_schedule — gracefully degrade when keys missing
- flag_visual_request — records a request; Claude Code handles MCP calls

Usage:
    python -X utf8 agent.py --intake examples/<slug>_social_intake.md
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

# Force UTF-8 on stdout so XML with smart quotes / em-dashes / emoji prints cleanly
# on Windows cp1252 consoles.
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

load_dotenv(ROOT / ".env", override=False)
# Shared fallback: one .env at the repo root serves every agent (per-agent .env wins).
load_dotenv(ROOT.parent / ".env", override=False)

BASE_URL = os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
# Buzz can need more output room than other agents when producing full-volume
# content packs (14+ posts × full copy + 28-entry calendar). 16K gives headroom
# without overrunning most free-model output caps.
MAX_TOKENS = 16384
# Buzz needs MORE research than any prior agent: 4 platforms × (trend search +
# competitor extract) + upstream reads + writing turn + memory_write. 20 is the
# floor per AGENT_SPEC §1.8.
MAX_AGENT_TURNS = 20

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
    """Loaded and injected into the user message — per the cross-agent baseline
    rule (MARKETING_DEPARTMENT_BRIEF.md §4.3b): schema must be in the prompt,
    never referenced by filename only."""
    return (ROOT / "output_schema.xml").read_text(encoding="utf-8")


def slugify(name: str) -> str:
    return "".join(c.lower() if c.isalnum() else "-" for c in name).strip("-")


# ---------------------------------------------------------------------------
# Multi-business registry (Ayrshare User Profiles)
# ---------------------------------------------------------------------------

BUSINESSES_PATH = ROOT / "businesses.json"


def load_business_registry() -> dict[str, Any]:
    """Load businesses.json. Returns {} if missing/unparseable (never crashes)."""
    if not BUSINESSES_PATH.exists():
        return {}
    try:
        data = json.loads(BUSINESSES_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def resolve_business(business_id: str) -> dict[str, Any] | None:
    """Look up a single business entry by its registry id (e.g. 'brightsmile')."""
    reg = load_business_registry()
    return (reg.get("businesses") or {}).get(business_id)


def resolve_profile_key(business_id: str) -> tuple[str | None, str]:
    """Resolve a business's Ayrshare Profile-Key from the registry + .env.

    Returns (profile_key_or_None, status_message). A None key with an explanatory
    message means multi-business posting is not yet live for that business — the
    caller should stay in draft mode rather than post to the wrong account.
    """
    biz = resolve_business(business_id)
    if biz is None:
        known = ", ".join((load_business_registry().get("businesses") or {}).keys()) or "(none configured)"
        return None, f"Unknown business '{business_id}'. Known: {known}."
    env_var = biz.get("profile_key_env")
    if not env_var:
        return None, f"Business '{business_id}' has no profile_key_env set in businesses.json."
    key = os.getenv(env_var, "").strip()
    if not key:
        return None, (
            f"Profile-Key for '{biz.get('display_name', business_id)}' is blank "
            f"({env_var} unset in .env). Requires Ayrshare Launch/Business plan + a created "
            "User Profile. Staying in draft mode."
        )
    return key, f"Resolved Profile-Key for {biz.get('display_name', business_id)}."


def strip_code_fences(text: str) -> str:
    """Strip optional ```xml / ``` markdown fences before save."""
    t = text.strip()
    if t.startswith("```"):
        first_nl = t.find("\n")
        if first_nl != -1:
            t = t[first_nl + 1 :]
    if t.endswith("```"):
        t = t[: t.rfind("```")].rstrip()
    return t.strip()


def slug_from_intake_path(intake_path: Path) -> str:
    """examples/<slug>_social_intake.md → <slug>"""
    stem = intake_path.stem
    if stem.endswith("_social_intake"):
        return stem[: -len("_social_intake")]
    return stem


def extract_startup_name(xml_text: str) -> str | None:
    m = re.search(r"<startup_name>(.*?)</startup_name>", xml_text, flags=re.DOTALL)
    return m.group(1).strip() if m else None


def parse_selected_platforms(intake_content: str) -> list[str]:
    """Best-effort extraction of selected platforms from the intake markdown.

    Looks for canonical platform names mentioned in a "platforms" / "selected"
    context. Falls back to all 4 platforms if nothing detected.
    """
    found: list[str] = []
    canonical = ["LinkedIn", "Instagram", "X", "TikTok"]
    # If the intake has a "Platforms:" or similar list, use the names mentioned.
    for p in canonical:
        # Word-boundary check for X (avoids matching every X in the intake)
        if p == "X":
            if re.search(r"\bX\s*\(Twitter\)|\bX\b\s*(post|content|feed)|Twitter", intake_content):
                found.append("X")
        else:
            if re.search(rf"\b{re.escape(p)}\b", intake_content):
                found.append(p)
    # Fallback if nothing parseable
    return found or canonical


# Required top-level elements per output_schema.xml. Cross-agent baseline rule:
# always validate schema before save (MARKETING_DEPARTMENT_BRIEF §4.3b).
# Note: <platform_package> uses an attribute (platform="X"), so the validator's
# "<elem " match form catches it. We only need to verify AT LEAST ONE exists.
SCHEMA_REQUIRED_TOP_LEVEL = [
    "meta",
    "hook_library",
    "platform_package",
    "content_series",
    "publishing_calendar",
    "handoff",
    "assumptions",
]


def validate_schema_compliance(xml: str) -> list[str]:
    """Return missing required top-level element names. Empty list = pass."""
    missing: list[str] = []
    for elem in SCHEMA_REQUIRED_TOP_LEVEL:
        if f"<{elem}>" not in xml and f"<{elem} " not in xml:
            missing.append(elem)
    return missing


def validate_buzz_output(xml_text: str, selected_platforms: list[str]) -> list[str]:
    """Buzz-specific output checks. Returns list of warning strings."""
    warnings: list[str] = []

    # 1. Any hook scoring below 6 in the final output? Should have been rewritten.
    scores = re.findall(r"<hook_score>\s*(\d+)\s*</hook_score>", xml_text)
    low_scores = [s for s in scores if int(s) < 6]
    if low_scores:
        warnings.append(
            f"{len(low_scores)} hook(s) scored below 6 — rule violated, "
            "output should have been rewritten before saving."
        )

    # 2. Cross-platform copy-paste detection. Extract <full_copy> blocks and
    #    look for substantial duplicates (first 100 chars of each).
    copies = re.findall(r"<full_copy>(.*?)</full_copy>", xml_text, re.DOTALL)
    fingerprints = [c.strip()[:100] for c in copies if len(c.strip()) > 50]
    seen: set[str] = set()
    duplicate_found = False
    for fp in fingerprints:
        if fp in seen:
            duplicate_found = True
            break
        seen.add(fp)
    if duplicate_found:
        warnings.append(
            "Possible copy-paste detected across platforms. Posts should be platform-native."
        )

    # 3. trend_research_ran must be true (critical).
    if "<trend_research_ran>false</trend_research_ran>" in xml_text:
        warnings.append(
            "CRITICAL: trend_research_ran is false. Trend research must happen "
            "before content is written. Output is invalid until rerun."
        )

    # 4. Every selected platform must have a platform_package.
    for platform in selected_platforms:
        # platform_package uses an attribute form: <platform_package platform="X">
        if f'platform="{platform}"' not in xml_text and f"platform='{platform}'" not in xml_text:
            warnings.append(f"Missing platform package for {platform}.")

    # 5. Audience-fit coverage (v1.1): every post (proxied by <hook_score>) should
    #    carry an <audience_fit> block. Warn if materially fewer than posts.
    post_count = len(re.findall(r"<hook_score>", xml_text))
    audience_fit_count = len(re.findall(r"<audience_fit>", xml_text))
    if post_count and audience_fit_count < post_count:
        warnings.append(
            f"audience_fit coverage low: {audience_fit_count}/{post_count} posts have "
            "an <audience_fit> block. Every post needs target_segment + fit_score + rationale."
        )

    # 6. Multi-business meta context (v1.1): the <business> block must be present so the
    #    output records which business this content is for.
    if "<business>" not in xml_text and "<business_id>" not in xml_text:
        warnings.append(
            "Missing <meta><business> block — output should record which business "
            "(business_id) this content is for."
        )

    return warnings


# ---------------------------------------------------------------------------
# Tool definitions (9 tools per AGENT_SPEC §1.4)
# ---------------------------------------------------------------------------

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "tavily_search",
            "description": (
                "Research trending content formats, competitor social accounts, "
                "and ICP conversations for the startup's category."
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
                "Extract content from a competitor social post, account bio, or "
                "content article. Use to study what's working in the category."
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
                "Fallback scraper for JS-heavy pages. Returns error string if "
                "FIRECRAWL_API_KEY not set."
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
            "name": "upstream_read",
            "description": (
                "Read output from any prior agent for a given startup slug. "
                "agent='lumen' is required for context. agent='scribe' and "
                "agent='signal' are optional — may return not_found, non-fatal."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string"},
                    "agent": {
                        "type": "string",
                        "enum": ["lumen", "scribe", "signal"],
                        "description": "Which upstream agent's memory to read.",
                    },
                },
                "required": ["slug", "agent"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "memory_read",
            "description": "Read Buzz's prior social content output for a startup slug.",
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
            "description": "Save Buzz's social_content XML to memory/ folder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string"},
                    "xml_content": {"type": "string"},
                    "metadata": {"type": "object"},
                },
                "required": ["slug", "xml_content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_businesses",
            "description": (
                "List the businesses/brands configured in businesses.json and whether "
                "each is live for multi-business posting (has an Ayrshare Profile-Key). "
                "Call this to know which businesses can be targeted before scheduling."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ayrshare_schedule",
            "description": (
                "Schedule a post to one or more platforms via Ayrshare API. "
                "Returns helpful error string (never crashes) if AYRSHARE_API_KEY "
                "is not set. Claude Code handles Ayrshare via MCP normally; this "
                "tool is a direct-API fallback. For multi-business accounts, pass "
                "business_id (e.g. 'brightsmile') to route the post to that business's "
                "connected accounts via its Ayrshare Profile-Key; if the key is "
                "blank (plan not upgraded), the call is refused rather than posting "
                "to the wrong account."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "post": {"type": "string", "description": "Post copy to publish"},
                    "platforms": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Platforms: instagram, linkedin, twitter, tiktok, facebook",
                    },
                    "schedule_date": {
                        "type": "string",
                        "description": "ISO 8601 datetime (omit to post immediately)",
                    },
                    "media_urls": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional image/video URLs to attach",
                    },
                    "business_id": {
                        "type": "string",
                        "description": "Registry id of the target business (e.g. 'northwind', 'brightsmile', 'ironworks', 'rewind'). Routes via that business's Ayrshare Profile-Key. Omit for default single-account posting.",
                    },
                },
                "required": ["post", "platforms"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "buffer_schedule",
            "description": (
                "Schedule a post via Buffer API. Returns helpful error string "
                "(never crashes) if BUFFER_ACCESS_TOKEN is not set."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "profile_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Buffer profile IDs to post to",
                    },
                    "scheduled_at": {
                        "type": "string",
                        "description": "ISO 8601 datetime",
                    },
                },
                "required": ["text", "profile_ids"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "flag_visual_request",
            "description": (
                "Flag that a specific post needs a visual generated by Higgsfield "
                "(video) or Bloom (image) or Figma (mockup). Claude Code reads the "
                "flagged request and handles the MCP call after this run — this "
                "tool just records the request."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "post_reference": {
                        "type": "string",
                        "description": "Platform + post number, e.g. 'Instagram post 2'",
                    },
                    "visual_type": {
                        "type": "string",
                        "enum": ["video", "static_image", "carousel_design"],
                    },
                    "generator": {
                        "type": "string",
                        "enum": ["higgsfield", "bloom", "figma"],
                    },
                    "prompt": {
                        "type": "string",
                        "description": "Specific prompt for the generator (brand colors, style, content)",
                    },
                },
                "required": ["post_reference", "visual_type", "generator", "prompt"],
            },
        },
    },
]


# ---------------------------------------------------------------------------
# Tool implementations (each returns a JSON string)
# ---------------------------------------------------------------------------


def tool_tavily_search(query: str, max_results: int = 8) -> str:
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        return json.dumps({"error": "TAVILY_API_KEY not set."})
    try:
        from tavily import TavilyClient
    except ImportError:
        return json.dumps({"error": "tavily-python not installed."})
    try:
        client = TavilyClient(api_key=api_key)
        results = client.search(query, max_results=max_results)
        return json.dumps(results.get("results", []))
    except Exception as e:  # noqa: BLE001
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
                "error": "FIRECRAWL_API_KEY not set. Use tavily_extract instead.",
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


def tool_upstream_read(slug: str, agent: str) -> str:
    """Read any upstream agent's memory for a slug. Handles lumen / scribe / signal."""
    paths = {
        "lumen": ROOT.parent / "brand_strategy_agent_starter" / "memory" / f"{slug}.json",
        "scribe": ROOT.parent / "website_copy_agent_starter" / "memory" / f"{slug}.json",
        "signal": ROOT.parent / "seo_content_agent_starter" / "memory" / f"{slug}.json",
    }
    path = paths.get(agent)
    if path is None:
        return json.dumps(
            {"error": f"Unknown agent: {agent!r}. Use 'lumen', 'scribe', or 'signal'."}
        )
    if not path.exists():
        return json.dumps(
            {
                "status": "not_found",
                "agent": agent,
                "slug": slug,
                "hint": f"Run 'lets use {agent}' first.",
                "is_optional_for_buzz": agent in ("scribe", "signal"),
                "expected_path": str(path),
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
        "agent": "buzz",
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


def tool_ayrshare_schedule(
    post: str,
    platforms: list[str],
    schedule_date: str | None = None,
    media_urls: list[str] | None = None,
    business_id: str | None = None,
    profile_key: str | None = None,
) -> str:
    """Schedule via Ayrshare API. Returns helpful error JSON (no crash) if not configured.

    Multi-business routing: pass business_id (e.g. 'brightsmile') to target that business's
    connected accounts — the Profile-Key is resolved from businesses.json + .env and
    sent as the 'Profile-Key' header. An explicit profile_key overrides the lookup.
    If a business_id is given but its Profile-Key is blank (plan not upgraded), the
    call is REFUSED with an explanation rather than posting to the wrong account.
    """
    api_key = os.getenv("AYRSHARE_API_KEY")
    if not api_key:
        return json.dumps(
            {
                "error": "AYRSHARE_API_KEY not set in .env.",
                "hint": (
                    "Add AYRSHARE_API_KEY to .env to enable direct scheduling, "
                    "or use the Ayrshare MCP via Claude Code orchestration."
                ),
            }
        )

    # Resolve the target business's Profile-Key when a business is specified.
    resolved_key = profile_key
    routing_note = "default profile (no business_id — single-account mode)"
    if business_id and not resolved_key:
        resolved_key, msg = resolve_profile_key(business_id)
        if resolved_key is None:
            # Refuse rather than silently post to the default/wrong account.
            return json.dumps(
                {
                    "error": "profile_key_unavailable",
                    "business_id": business_id,
                    "detail": msg,
                    "action": "refused_to_post",
                    "hint": "Fill the business's AYRSHARE_PROFILE_KEY_* in .env (needs Launch/Business plan), or omit business_id to use the default single account.",
                }
            )
        routing_note = msg

    try:
        import requests
    except ImportError:
        return json.dumps({"error": "requests not installed."})

    payload: dict[str, Any] = {"post": post, "platforms": platforms}
    if schedule_date:
        payload["scheduleDate"] = schedule_date
    if media_urls:
        payload["mediaUrls"] = media_urls

    headers = {"Authorization": f"Bearer {api_key}"}
    if resolved_key:
        headers["Profile-Key"] = resolved_key

    try:
        response = requests.post(
            "https://app.ayrshare.com/api/post",
            headers=headers,
            json=payload,
            timeout=30,
        )
        response.raise_for_status()
        result = response.json()
        if isinstance(result, dict):
            result["_routing"] = routing_note
        return json.dumps(result)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": f"{type(e).__name__}: {e}", "routing": routing_note})


def tool_buffer_schedule(
    text: str, profile_ids: list[str], scheduled_at: str | None = None
) -> str:
    """Schedule via Buffer API. Returns helpful error JSON (no crash) if not configured."""
    token = os.getenv("BUFFER_ACCESS_TOKEN")
    if not token:
        return json.dumps(
            {
                "error": "BUFFER_ACCESS_TOKEN not set in .env.",
                "hint": (
                    "Add BUFFER_ACCESS_TOKEN to .env to enable direct scheduling, "
                    "or use the Buffer MCP via Claude Code orchestration."
                ),
            }
        )
    try:
        import requests
    except ImportError:
        return json.dumps({"error": "requests not installed."})

    payload: dict[str, Any] = {"text": text, "profile_ids": profile_ids}
    if scheduled_at:
        payload["scheduled_at"] = scheduled_at

    try:
        response = requests.post(
            "https://api.bufferapp.com/1/updates/create.json",
            headers={"Authorization": f"Bearer {token}"},
            data=payload,
            timeout=30,
        )
        response.raise_for_status()
        return json.dumps(response.json())
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": f"{type(e).__name__}: {e}"})


def tool_list_businesses() -> str:
    """List configured businesses and whether each is live for multi-business posting.

    'live' means an Ayrshare Profile-Key is present in .env for that business.
    """
    reg = load_business_registry()
    businesses = reg.get("businesses") or {}
    if not businesses:
        return json.dumps(
            {
                "status": "no_registry",
                "hint": "businesses.json missing or empty. Single-account mode only.",
            }
        )
    out = []
    for bid, biz in businesses.items():
        key, _ = resolve_profile_key(bid)
        out.append(
            {
                "business_id": bid,
                "display_name": biz.get("display_name"),
                "slug": biz.get("slug"),
                "connected_platforms": biz.get("connected_platforms", []),
                "monthly_post_target": biz.get("monthly_post_target"),
                "posting_live": key is not None,
            }
        )
    any_live = any(b["posting_live"] for b in out)
    return json.dumps(
        {
            "status": "ok",
            "multi_business_live": any_live,
            "note": (
                "All businesses in draft-only mode — Ayrshare plan not yet upgraded "
                "(no Profile-Keys set)." if not any_live else
                "At least one business has a live Profile-Key."
            ),
            "businesses": out,
        }
    )


def tool_flag_visual_request(
    post_reference: str, visual_type: str, generator: str, prompt: str
) -> str:
    """Records a visual request for Claude Code's post-run MCP handling. Never crashes."""
    record = {
        "visual_request": True,
        "post_reference": post_reference,
        "visual_type": visual_type,
        "generator": generator,
        "prompt": prompt,
        "status": "flagged_for_claude_code",
        "flagged_at": datetime.datetime.now().isoformat(),
    }
    return json.dumps({"status": "flagged", "details": record})


TOOL_DISPATCH = {
    "tavily_search": tool_tavily_search,
    "tavily_extract": tool_tavily_extract,
    "firecrawl_extract": tool_firecrawl_extract,
    "upstream_read": tool_upstream_read,
    "memory_read": tool_memory_read,
    "memory_write": tool_memory_write,
    "ayrshare_schedule": tool_ayrshare_schedule,
    "buffer_schedule": tool_buffer_schedule,
    "flag_visual_request": tool_flag_visual_request,
    "list_businesses": tool_list_businesses,
}


# ---------------------------------------------------------------------------
# Retry-and-fallback wrapper
# ---------------------------------------------------------------------------


def call_with_retry_and_fallback(client: OpenAI, **kwargs: Any) -> Any:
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
    raise RuntimeError(f"All fallback models exhausted on 429. Last error: {last_error}")


# ---------------------------------------------------------------------------
# Agent loop
# ---------------------------------------------------------------------------


BUZZ_USER_MESSAGE_TEMPLATE = """\
You are Buzz, the Social Media Content Agent.

Your intake data:
<intake>
{intake_content}
</intake>

The startup slug for upstream_read calls is: {slug}
Selected platforms: {selected_platforms_csv}

Your output MUST exactly match this XML schema (same element names, same nesting,
same required fields):

<output_schema_to_match>
{schema_content}
</output_schema_to_match>

════════════════════════════════════════════════════════════════════════════
MANDATORY RESEARCH PHASE — BEFORE WRITING ANYTHING
════════════════════════════════════════════════════════════════════════════

STEP 1 — Load upstream agents (3 calls):
  Call upstream_read(slug="{slug}", agent="lumen")   — REQUIRED.
  Call upstream_read(slug="{slug}", agent="scribe")  — use if available for hero hooks.
  Call upstream_read(slug="{slug}", agent="signal")  — use if available for topic clusters.

From Lumen, extract and hold:
  - icp.language_they_use — THIS IS YOUR COPY AMMUNITION. Use their exact words.
  - icp.pains — raw pain statements. These become hooks.
  - icp.triggers — what moments make them look for a solution? Content angles.
  - tone_of_voice.attributes + dont_words — non-negotiable guardrails.
  - handoff["Social Media Content Agent"] — Lumen's direct brief to you.

STEP 2 — Trend research (minimum 3 tavily_search calls):
  Do not proceed to writing without doing these. Run searches like:
    "[positioning.category] trending content [current month] [current year]"
    "what [icp.persona job title] talk about on LinkedIn [current year]"
    "[positioning.category] viral TikTok [current year]"     (if TikTok selected)
    "competitor [positioning.category] brand social media content"
  Extract 2-3 competitor URLs via tavily_extract.
  Answer these from your research:
    -> What formats are dominating the category right now?
    -> What is the ICP actively discussing or complaining about publicly?
    -> What angle or format has NOT been done to death yet? That's your gap.

STEP 3 — Only now, write the content.

════════════════════════════════════════════════════════════════════════════
WRITING RULES — READ EVERY WORD
════════════════════════════════════════════════════════════════════════════

RULE 1 — FULL COPY ONLY.
  No "write a post about X." No "here's the direction." Every post is a complete,
  ready-to-publish draft. Carousel: every slide. Reel: full script.

RULE 2 — PLATFORM NATIVE OR NOTHING.
  Read the platform_rules section in your system prompt before writing each
  platform's posts. LinkedIn != X != Instagram != TikTok. Copy-pasting captions
  across platforms is a failure. Reading platform rules takes 30 seconds.

RULE 3 — HOOK SCORE EVERY POST.
  Score 1-10. Any score 5 or below: rewrite before including. Include score AND
  a one-line rationale. No exceptions.

RULE 4 — ICP LANGUAGE IS THE SECRET WEAPON.
  Take exact phrases from icp.language_they_use, weave them into post copy.
  "we're drowning in spreadsheets" >> "teams struggle with data management challenges".

RULE 5 — NO FABRICATED SOCIAL PROOF.
  No invented engagement stats. No "posts like this get 50K views." No made-up
  follower counts. If proof doesn't exist, the copy stands without it.

RULE 6 — DONT_WORDS ARE CONCEPT-LEVEL.
  "AI-powered" banned -> "AI-driven", "AI-first", "AI-native" all banned too.
  Check every post against the dont_words list AND synonyms.

RULE 7 — SERIES CONCEPTS ARE MANDATORY.
  Produce exactly 2-3 content series concepts. Often the most valuable output.
  Make them specific to this brand and ICP.

RULE 8 — TREND RESEARCH MUST SHOW UP IN THE CONTENT.
  After research, at least one post per platform should use a format or angle
  you discovered. If your posts look exactly like what you would have written
  without researching, the research didn't happen properly.

RULE 9 — AUDIENCE FIT ON EVERY POST.
  Organic posts cannot be age/gender/geo targeted — that's paid ads, not you.
  So every post carries an <audience_fit> block: which ICP segment it targets, a
  1-10 fit_score (content-to-ICP fit = the real organic-reach lever), and a
  one-line rationale. If past_performance_signals or a business best-time exists,
  anchor posting_window/recommended_time to THIS business's data, not generic
  defaults. Also fill <meta><business> with the business_id, display_name, and
  posting_live flag from the intake.

════════════════════════════════════════════════════════════════════════════
SELF-CHECK — RUN BEFORE OUTPUTTING
════════════════════════════════════════════════════════════════════════════

[ ] Completed Steps 1, 2, AND 3 of the research phase?
[ ] Every selected platform has at least 3 full post drafts?
[ ] Every post has a hook_score (integer) AND hook_score_rationale (one sentence)?
[ ] Every post scoring 6 or above? Any below 6 -> rewrite before including.
[ ] Every post has an <audience_fit> block (target_segment + fit_score 1-10 + fit_rationale)?
[ ] <meta><business> filled (business_id, display_name, posting_live) from the intake?
[ ] LinkedIn posts sound like LinkedIn. X posts sound like X. (Read them aloud.)
[ ] Zero fabricated engagement numbers or social proof stats?
[ ] Zero dont_words or semantic synonyms in any post copy?
[ ] ICP language from brand strategy appears in at least 3 posts?
[ ] Hashtag sets DIFFERENT for each platform?
[ ] Exactly 2-3 content series concepts with all required fields (name, format,
    frequency, hook_template, 3 episode_examples, strategic_anchor)?
[ ] Publishing calendar reflects intake's posting cadence?
[ ] trend_research_ran = true in <meta>?
[ ] <assumptions> block present and specific?
[ ] Output opens with <social_content>, closes with </social_content>? No markdown fences?
[ ] Required top-level blocks present: <meta>, <hook_library>, <platform_package>
    (one per selected platform), <content_series>, <publishing_calendar>,
    <handoff>, <assumptions>?

Fix every failure before outputting. Do not send a partial fix.

Begin your output now. Output only the XML. No preamble.
"""


def run_agent(intake_content: str, slug: str, selected_platforms: list[str]) -> tuple[str, str, bool]:
    """Returns (final_xml, model_used, output_was_truncated)."""
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        sys.exit(
            "OPENROUTER_API_KEY is not set. Create a free key at https://openrouter.ai/keys "
            "and add it to .env."
        )

    client = OpenAI(
        api_key=api_key,
        base_url=BASE_URL,
        default_headers={
            "HTTP-Referer": os.getenv("OPENROUTER_SITE_URL", "https://github.com/local"),
            # ASCII-only — httpx rejects non-ASCII header values (Scribe lesson).
            "X-Title": os.getenv("OPENROUTER_APP_TITLE", "Buzz - Social Media Content Agent"),
        },
    )

    system_prompt = load_system_prompt()
    schema_content = load_output_schema()

    user_message = BUZZ_USER_MESSAGE_TEMPLATE.format(
        intake_content=intake_content,
        slug=slug,
        selected_platforms_csv=", ".join(selected_platforms),
        schema_content=schema_content,
    )

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]

    last_model_used = FALLBACK_MODELS[0]
    tool_call_counts: dict[str, int] = {}
    output_was_truncated = False  # set True if any final-text turn hits finish=length

    for turn in range(MAX_AGENT_TURNS):
        response = call_with_retry_and_fallback(
            client,
            messages=messages,
            tools=TOOLS,
            max_tokens=MAX_TOKENS,
            temperature=0.5,  # Buzz is creative — slightly higher temp than Signal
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
            if tool_call_counts:
                summary = ", ".join(f"{k}×{v}" for k, v in sorted(tool_call_counts.items()))
                total = sum(tool_call_counts.values())
                print(f"[research] {total} total tool calls — {summary}", file=sys.stderr)
                if total < 10:
                    print(
                        f"[warn] Research depth low ({total} tool calls). "
                        "Buzz output may be thin. Stricter must_pass may help.",
                        file=sys.stderr,
                    )
            # Critical: detect output truncation by model's token cap. This
            # silently breaks the XML structure (missing close tags, missing
            # late sections like handoff/assumptions). Surface it loudly so
            # the user knows the output is structurally incomplete.
            if choice.finish_reason == "length":
                output_was_truncated = True
                print(
                    "\n[CRITICAL] Model hit output token cap (finish_reason='length'). "
                    f"completion={usage.completion_tokens} tokens. The XML output is "
                    "almost certainly incomplete — late sections like <handoff> and "
                    "<assumptions> may be missing, and the final close tag may be absent. "
                    "Options to address:\n"
                    "  1. Reduce the volume requested in the intake (fewer posts / shorter "
                    "calendar / fewer series)\n"
                    "  2. Split into per-platform runs (one platform per agent invocation)\n"
                    "  3. Try a model with higher output cap (e.g. claude-sonnet via paid API)\n"
                    "  4. Manually patch the missing tail (synthesize handoff + assumptions "
                    "from existing data)\n",
                    file=sys.stderr,
                )
            return strip_code_fences(msg.content or ""), last_model_used, output_was_truncated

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
                    except Exception as e:  # noqa: BLE001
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
        description="Buzz - Social Media Content Agent (OpenRouter free models)",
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
    slug = slug_from_intake_path(intake_path)
    selected_platforms = parse_selected_platforms(intake_content)
    print(
        f"[buzz] slug={slug} platforms={selected_platforms}",
        file=sys.stderr,
    )

    final_xml, model_used, was_truncated = run_agent(intake_content, slug, selected_platforms)

    if not final_xml.lstrip().startswith("<social_content"):
        print(
            "[warn] Final output does not start with <social_content>. "
            "Saving anyway so you can inspect.",
            file=sys.stderr,
        )

    # Structural schema check
    schema_issues = validate_schema_compliance(final_xml)
    if schema_issues:
        print(
            f"[warn] Schema validation: {len(schema_issues)} required top-level "
            f"element(s) missing — {', '.join(schema_issues)}. Downstream agents "
            "may fail to parse this output.",
            file=sys.stderr,
        )
    else:
        print(
            f"[ok] Schema validation passed ({len(SCHEMA_REQUIRED_TOP_LEVEL)}/"
            f"{len(SCHEMA_REQUIRED_TOP_LEVEL)} required top-level elements present).",
            file=sys.stderr,
        )

    # Buzz-specific content validation
    buzz_warnings = validate_buzz_output(final_xml, selected_platforms)
    if buzz_warnings:
        print("\n[warn] BUZZ OUTPUT VALIDATION:", file=sys.stderr)
        for w in buzz_warnings:
            print(f"   {w}", file=sys.stderr)
        print("", file=sys.stderr)
    else:
        print(
            "[ok] Buzz output validation passed (hook scores, no copy-paste, "
            "trend research ran, all platforms present).",
            file=sys.stderr,
        )

    # Fallback save (models forget memory_write)
    extracted_name = extract_startup_name(final_xml)
    fallback_slug = slugify(extracted_name or slug)
    memory_path = MEMORY_DIR / f"{fallback_slug}.json"
    payload = {
        "slug": fallback_slug,
        "agent": "buzz",
        "generated_on": datetime.date.today().isoformat(),
        "xml": final_xml,
        "metadata": {
            "intake_path": str(intake_path),
            "model_used": model_used,
            "selected_platforms": selected_platforms,
            "schema_issues": schema_issues,
            "buzz_warnings": buzz_warnings,
            "output_was_truncated": was_truncated,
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
