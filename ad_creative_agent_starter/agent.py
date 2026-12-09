"""
Spark - Ad Creative & Performance Agent (Sub-agent #5)

Reads a per-startup ad intake file (Lumen brand strategy + Scribe landing copy +
optional Signal keyword intent + optional Buzz hook library + campaign intake)
and produces a <ad_campaign> XML block with platform-format-enforced ad variants,
test hypotheses, success metrics, kill criteria, and a campaign launch plan.

Spark is the most validation-strict agent in the system. Every variant is checked
for character-count compliance, fabricated performance projections, missing test
structure elements, missing message-match references, and missing competitor
research. validate_spark_output() is mandatory and runs in main().

Model layer: OpenRouter (OpenAI-compatible). Free models by default.

Tools (7):
- tavily_search, tavily_extract        - research (competitors, benchmarks, targeting)
- upstream_read                        - reads Lumen / Scribe / Signal / Buzz memory
- memory_read, memory_write            - Spark's own memory
- flag_platform_push                   - records ad-platform push intent (Claude Code
                                         executes the actual MCP call after this run)
- flag_visual_request                  - records visual generation intent (Higgsfield
                                         video or Bloom static)

Usage:
    python -X utf8 agent.py --intake examples/<slug>_ads_intake.md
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
# Spark output is dense (multi-platform variants, RSA headlines, full TikTok scripts).
# 16K gives headroom for proper-tier and full-tier campaigns without truncation.
MAX_TOKENS = 16384
# AGENT_SPEC §1.7 sets the floor at 18. Spark needs: 4 upstream reads + 2+
# competitor searches + 1 benchmark search per platform + final writing turn +
# fallback memory_write. 18 is enough.
MAX_AGENT_TURNS = 18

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
    """Embedded into the user message - schema-by-reference fails on free models
    (Scribe lesson #3 in HANDOFF). Schema must be in the prompt, not just on disk."""
    return (ROOT / "output_schema.xml").read_text(encoding="utf-8")


def slugify(name: str) -> str:
    return "".join(c.lower() if c.isalnum() else "-" for c in name).strip("-")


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
    """examples/<slug>_ads_intake.md -> <slug>"""
    stem = intake_path.stem
    if stem.endswith("_ads_intake"):
        return stem[: -len("_ads_intake")]
    return stem


def extract_startup_name(xml_text: str) -> str | None:
    m = re.search(r"<startup_name>(.*?)</startup_name>", xml_text, flags=re.DOTALL)
    return m.group(1).strip() if m else None


def parse_budget_tier(intake_content: str) -> str:
    """Best-effort extraction of budget tier from the intake markdown."""
    m = re.search(r"budget_tier:\s*([a-zA-Z]+)", intake_content)
    if m:
        tier = m.group(1).strip().lower()
        if tier in ("micro", "small", "proper", "full"):
            return tier
    # Fall back to scanning for budget dollar amounts.
    if re.search(r"under\s*\$?500|<\s*\$?500|micro", intake_content, re.IGNORECASE):
        return "micro"
    if re.search(r"\$?10[,]?000\+|full\s+campaign", intake_content, re.IGNORECASE):
        return "full"
    if re.search(r"\$?2[,]?000.*\$?10[,]?000|proper", intake_content, re.IGNORECASE):
        return "proper"
    return "small"


def parse_platforms(intake_content: str) -> list[str]:
    """Best-effort extraction of selected ad platforms from the intake markdown."""
    found: list[str] = []
    canonical = ["Meta", "Google", "LinkedIn", "TikTok"]
    for p in canonical:
        if re.search(rf"\b{re.escape(p)}\b", intake_content, re.IGNORECASE):
            found.append(p)
    return found or ["Meta"]


# Required top-level elements per output_schema.xml. Cross-agent baseline rule:
# always validate schema before save.
SCHEMA_REQUIRED_TOP_LEVEL = [
    "meta",
    "competitor_ad_intelligence",
    "hook_candidates",
    "ad_set",
    "campaign_structure_overview",
    "cost_summary",  # v1.1 2026-07-06 — "what you'll pay" before any push
    "proof_gap_report",
    "benchmarks_used",
    "assumptions",
]


def _money_to_float(text: str) -> float | None:
    """Parse a $-amount like '$1,250' / '1250.00' / '$2,000/mo' to a float. None if no number."""
    m = re.search(r"[-+]?\d[\d,]*\.?\d*", text.replace(",", ""))
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


def validate_cost_summary(xml_text: str) -> list[str]:
    """Ensure the cost_summary's ad-spend total matches the sum of ad-set budgets.

    Added v1.1 2026-07-06. The owner asked to see exactly what they'll pay before a push.
    This guards the number: cost_summary.ad_spend_total must equal the sum of each
    <budget_allocation><total_test_budget>, so the headline figure can't drift from the plan.
    Warns (not fatal) — the summary is advisory, but a mismatch means the owner would see
    a wrong total.
    """
    warnings: list[str] = []
    if "<cost_summary>" not in xml_text:
        return warnings  # schema_compliance already flags the missing block

    # Sum the per-ad-set planned budgets.
    per_set = re.findall(
        r"<total_test_budget>\s*(.*?)\s*</total_test_budget>", xml_text, flags=re.DOTALL
    )
    set_values = [v for v in (_money_to_float(x) for x in per_set) if v is not None]
    if not set_values:
        return warnings  # nothing to compare against (template/placeholder run)
    planned_sum = sum(set_values)

    m = re.search(r"<ad_spend_total>\s*(.*?)\s*</ad_spend_total>", xml_text, flags=re.DOTALL)
    if not m:
        warnings.append(
            "cost_summary present but <ad_spend_total> missing — the owner needs a single "
            "headline ad-spend figure before approving a push."
        )
        return warnings
    stated = _money_to_float(m.group(1))
    if stated is None:
        warnings.append("cost_summary.ad_spend_total has no parseable amount.")
        return warnings
    # Allow small rounding slack.
    if abs(stated - planned_sum) > max(1.0, 0.02 * planned_sum):
        warnings.append(
            f"cost_summary.ad_spend_total ({stated:g}) != sum of ad-set budgets ({planned_sum:g}). "
            "The 'what you'll pay' figure must match the plan — reconcile before showing the owner."
        )
    return warnings


def validate_schema_compliance(xml: str) -> list[str]:
    """Return missing required top-level element names. Empty list = pass."""
    missing: list[str] = []
    for elem in SCHEMA_REQUIRED_TOP_LEVEL:
        if f"<{elem}>" not in xml and f"<{elem} " not in xml:
            missing.append(elem)
    return missing


# ---------------------------------------------------------------------------
# Spark-specific validation - the strictest in the system
# ---------------------------------------------------------------------------


def validate_spark_output(
    xml_text: str, platforms: list[str], budget_tier: str
) -> tuple[list[str], list[str]]:
    """
    Spark has the strictest validation in the system. Runs automatically in main()
    before saving. Returns (errors, warnings).

    Checks (per AGENT_SPEC §1.5):
    1. Fabricated performance projections (CTR/ROAS/CPC guarantees without source)
    2. Character-count violations (Google headline >30, Meta headline >27)
    3. Test structure completeness (hypothesis, variants, metrics, kill criteria)
    4. Message-match check present
    5. Competitor research actually ran
    6. Benchmarks disclaimer present verbatim
    7. Micro-budget multi-platform sanity check
    """
    warnings: list[str] = []
    errors: list[str] = []

    # 1. FABRICATED PERFORMANCE PROJECTIONS
    projection_patterns = [
        r"expected\s+ctr[:\s]+[\d.]+\s*%",
        r"estimated\s+roas[:\s]+[\d.]+\s*x",
        r"projected\s+cpc[:\s]+\$[\d.]+",
        r"will\s+achieve\s+[\d.]+\s*[x%]",
        r"you\s+can\s+expect\s+[\d.]+\s*[%x]",
        r"guaranteed\s+[\d.]+\s*%",
    ]
    for pattern in projection_patterns:
        if re.search(pattern, xml_text, re.IGNORECASE):
            errors.append(
                "FABRICATED PROJECTION DETECTED - performance guarantees found "
                f"matching pattern /{pattern}/. Strip these or attribute to a "
                "real benchmark source."
            )
            break

    # 2. CHARACTER COUNT VIOLATIONS
    # Google RSA headlines: 30 char max
    google_headlines = re.findall(
        r'<headline\s+slot="\d+"\s*>(.*?)</headline>', xml_text, re.DOTALL
    )
    for i, h in enumerate(google_headlines):
        # Strip out the "Count: N/30" annotation if model added it inline.
        h_clean = re.sub(r"Count[:\s]*\d+\s*/\s*\d+", "", h, flags=re.IGNORECASE).strip()
        # Also strip trailing "Character count: N" patterns.
        h_clean = re.sub(
            r"Character count[:\s]*\d+\s*/?\s*\d*", "", h_clean, flags=re.IGNORECASE
        ).strip()
        if len(h_clean) > 30:
            errors.append(
                f"Google RSA headline slot {i + 1} exceeds 30 chars: "
                f"{h_clean!r} ({len(h_clean)} chars)"
            )

    # Meta headlines (the bare <headline> tag inside <meta_copy>): 27 char max
    # Scope this to meta_copy blocks to avoid false positives on Google RSA headlines.
    meta_copy_blocks = re.findall(
        r"<meta_copy>(.*?)</meta_copy>", xml_text, re.DOTALL
    )
    for block_idx, block in enumerate(meta_copy_blocks):
        bare_headlines = re.findall(r"<headline>(.*?)</headline>", block, re.DOTALL)
        for h in bare_headlines:
            h_clean = re.sub(
                r"Character count[:\s]*\d+\s*/?\s*\d*", "", h, flags=re.IGNORECASE
            ).strip()
            h_clean = re.sub(
                r"Count[:\s]*\d+\s*/\s*\d+", "", h_clean, flags=re.IGNORECASE
            ).strip()
            if len(h_clean) > 27:
                errors.append(
                    f"Meta headline in meta_copy block {block_idx + 1} exceeds "
                    f"27 chars: {h_clean!r} ({len(h_clean)} chars)"
                )

    # LinkedIn intro preview: 150 char max (just the hook portion)
    li_intro_hooks = re.findall(
        r"<intro_text_hook>(.*?)</intro_text_hook>", xml_text, re.DOTALL
    )
    for i, h in enumerate(li_intro_hooks):
        h_clean = re.sub(
            r"Character count[:\s]*\d+\s*/?\s*\d*", "", h, flags=re.IGNORECASE
        ).strip()
        if len(h_clean) > 150:
            errors.append(
                f"LinkedIn intro_text_hook {i + 1} exceeds 150 chars: "
                f"{len(h_clean)} chars (visible preview will be truncated)"
            )

    # Meta primary_text_hook: 125 char max for the visible-before-See-More portion
    meta_hooks = re.findall(
        r"<primary_text_hook>(.*?)</primary_text_hook>", xml_text, re.DOTALL
    )
    for i, h in enumerate(meta_hooks):
        h_clean = re.sub(
            r"Character count[:\s]*\d+\s*/?\s*\d*", "", h, flags=re.IGNORECASE
        ).strip()
        if len(h_clean) > 125:
            errors.append(
                f"Meta primary_text_hook {i + 1} exceeds 125 chars: "
                f"{len(h_clean)} chars (value prop will be buried under 'See More')"
            )

    # TikTok caption: 100 char max
    tiktok_captions = re.findall(
        r"<caption>(.*?)</caption>", xml_text, re.DOTALL
    )
    for i, c in enumerate(tiktok_captions):
        c_clean = re.sub(
            r"Count[:\s]*\d+\s*/?\s*\d*", "", c, flags=re.IGNORECASE
        ).strip()
        if len(c_clean) > 100:
            warnings.append(
                f"TikTok caption {i + 1} exceeds 100 chars: {len(c_clean)} chars"
            )

    # 3. MISSING TEST STRUCTURE ELEMENTS
    if "<hypothesis>" not in xml_text:
        errors.append(
            "No <hypothesis> block found. Every ad set requires a written hypothesis."
        )
    variant_count = len(re.findall(r"<variant\s+label=", xml_text))
    if variant_count < 2:
        errors.append(
            f"Only {variant_count} <variant> blocks found. Each ad set needs min 2 "
            "variants (A control + B challenger)."
        )
    if "<kill_criteria>" not in xml_text:
        errors.append(
            "No <kill_criteria> block found. Every ad set requires kill criteria "
            "defined before launch."
        )
    if "<success_metrics>" not in xml_text:
        errors.append("No <success_metrics> block found. Required for every ad set.")
    if "<budget_allocation>" not in xml_text:
        errors.append(
            "No <budget_allocation> block found. Required for every ad set."
        )

    # 4. MESSAGE-MATCH CHECK PRESENT
    if "<message_match_check>" not in xml_text:
        warnings.append(
            "No <message_match_check> block found. Required if Scribe is upstream "
            "for landing-page alignment scoring."
        )

    # 5. COMPETITOR RESEARCH RAN
    if "<competitor_ads_researched>false</competitor_ads_researched>" in xml_text:
        errors.append(
            "competitor_ads_researched is false. Competitor research is mandatory "
            "before designing any ad set (system_prompt rule 4)."
        )

    # 6. BENCHMARKS DISCLAIMER PRESENT (the verbatim phrase from output_schema.xml)
    if "industry reference ranges, not predictions" not in xml_text:
        warnings.append(
            "Benchmarks disclaimer phrase 'industry reference ranges, not "
            "predictions' not found. Output should include the verbatim disclaimer "
            "in <benchmarks_used><disclaimer>."
        )

    # 7. BUDGET SANITY - micro budget should not be split across multiple platforms
    platform_blocks = re.findall(r"<platform>(.*?)</platform>", xml_text)
    distinct_platforms = {p.strip() for p in platform_blocks if p.strip()}
    if budget_tier == "micro" and len(distinct_platforms) > 1:
        warnings.append(
            f"Micro budget split across {len(distinct_platforms)} platforms "
            f"({sorted(distinct_platforms)}). Spreading <$500 across multiple "
            "platforms produces statistical noise on all. Recommend consolidating."
        )

    return errors, warnings


# ---------------------------------------------------------------------------
# Tool definitions (7 tools per AGENT_SPEC §1.3)
# ---------------------------------------------------------------------------

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "tavily_search",
            "description": (
                "Research competitor ads (Meta Ad Library, Google Ads Transparency), "
                "platform CTR/ROAS benchmarks, audience targeting categories, and "
                "industry ad spend data."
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
                "Extract content from a competitor ad library page, Meta Ad Library "
                "URL, Google Ads Transparency entry, or industry benchmark article."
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
            "name": "upstream_read",
            "description": (
                "Read output from any prior agent for a given startup slug. "
                "agent='lumen' is required for context. agent='scribe' is required "
                "for message-match check. agent='signal' and agent='buzz' are "
                "optional - they sharpen targeting and hook selection but a not_found "
                "response is non-fatal."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string"},
                    "agent": {
                        "type": "string",
                        "enum": ["lumen", "scribe", "signal", "buzz"],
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
            "description": "Read Spark's prior ad campaign output for a startup slug.",
            "parameters": {
                "type": "object",
                "properties": {"slug": {"type": "string"}},
                "required": ["slug"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "memory_write",
            "description": "Save Spark's ad_campaign XML output to memory/ folder.",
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
            "name": "flag_platform_push",
            "description": (
                "Flag that a specific ad set should be pushed to a live ad platform "
                "(Meta / Google / LinkedIn / TikTok). Claude Code reads the flag "
                "from last_run.xml after this run completes and calls the relevant "
                "MCP (Pipeboard, Meta Ads MCP, Adspirer, etc.). This tool only "
                "records the intent - it does NOT touch any ad account."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "ad_set_number": {"type": "integer"},
                    "platform": {
                        "type": "string",
                        "enum": ["meta", "google", "linkedin", "tiktok"],
                    },
                    "action": {
                        "type": "string",
                        "enum": [
                            "create_campaign",
                            "create_ad_set",
                            "upload_creative",
                        ],
                    },
                    "notes": {"type": "string"},
                },
                "required": ["ad_set_number", "platform", "action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "flag_visual_request",
            "description": (
                "Flag that a specific ad variant needs visual generation via "
                "Higgsfield (video) or Bloom (static image). Claude Code reads "
                "the flag after this run and calls the relevant MCP."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "ad_set_number": {"type": "integer"},
                    "variant_label": {"type": "string"},
                    "visual_type": {
                        "type": "string",
                        "enum": ["video", "static_image"],
                    },
                    "generator": {
                        "type": "string",
                        "enum": ["higgsfield", "bloom"],
                    },
                    "prompt": {
                        "type": "string",
                        "description": (
                            "Specific generation prompt including brand colors, "
                            "style, composition, and content"
                        ),
                    },
                },
                "required": [
                    "ad_set_number",
                    "variant_label",
                    "visual_type",
                    "generator",
                    "prompt",
                ],
            },
        },
    },
]


# ---------------------------------------------------------------------------
# Tool implementations (each returns a JSON string, never raises)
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


def tool_upstream_read(slug: str, agent: str) -> str:
    """Read any upstream agent's memory for a slug. Handles 4 agents:
    lumen, scribe, signal, buzz.
    """
    paths = {
        "lumen": ROOT.parent / "brand_strategy_agent_starter" / "memory" / f"{slug}.json",
        "scribe": ROOT.parent / "website_copy_agent_starter" / "memory" / f"{slug}.json",
        "signal": ROOT.parent / "seo_content_agent_starter" / "memory" / f"{slug}.json",
        "buzz": ROOT.parent / "social_media_agent_starter" / "memory" / f"{slug}.json",
    }
    path = paths.get(agent)
    if path is None:
        return json.dumps(
            {
                "error": f"Unknown agent: {agent!r}. "
                "Use 'lumen', 'scribe', 'signal', or 'buzz'."
            }
        )
    if not path.exists():
        return json.dumps(
            {
                "status": "not_found",
                "agent": agent,
                "slug": slug,
                "hint": f"Run 'lets use {agent}' first.",
                "is_optional_for_spark": agent in ("signal", "buzz"),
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


def tool_memory_write(
    slug: str, xml_content: str, metadata: dict | None = None
) -> str:
    path = MEMORY_DIR / f"{slug}.json"
    payload = {
        "slug": slug,
        "agent": "spark",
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


def tool_flag_platform_push(
    ad_set_number: int,
    platform: str,
    action: str,
    notes: str = "",
) -> str:
    """Records a platform push request for Claude Code's post-run MCP handling.
    Never crashes - returns a JSON status string with the flagged details so the
    user sees Spark's intent in the chat output."""
    record = {
        "platform_push_request": True,
        "ad_set_number": ad_set_number,
        "platform": platform,
        "action": action,
        "notes": notes,
        "status": "flagged_for_claude_code",
        "next_step": (
            f"Claude Code will read last_run.xml and call the appropriate ad "
            f"platform MCP ({platform}) to perform '{action}' for ad set "
            f"#{ad_set_number} - only after the user gives an explicit YES in chat."
        ),
        "flagged_at": datetime.datetime.now().isoformat(),
    }
    return json.dumps({"status": "flagged", "details": record})


def tool_flag_visual_request(
    ad_set_number: int,
    variant_label: str,
    visual_type: str,
    generator: str,
    prompt: str,
) -> str:
    """Records a visual generation request for Claude Code's post-run MCP
    handling. Never crashes."""
    record = {
        "visual_request": True,
        "ad_set_number": ad_set_number,
        "variant_label": variant_label,
        "visual_type": visual_type,
        "generator": generator,
        "prompt": prompt,
        "status": "flagged_for_claude_code",
        "next_step": (
            f"Claude Code will call {generator}'s MCP to generate the "
            f"{visual_type} for ad set #{ad_set_number} variant "
            f"{variant_label!r} - only after the user gives an explicit YES."
        ),
        "flagged_at": datetime.datetime.now().isoformat(),
    }
    return json.dumps({"status": "flagged", "details": record})


TOOL_DISPATCH = {
    "tavily_search": tool_tavily_search,
    "tavily_extract": tool_tavily_extract,
    "upstream_read": tool_upstream_read,
    "memory_read": tool_memory_read,
    "memory_write": tool_memory_write,
    "flag_platform_push": tool_flag_platform_push,
    "flag_visual_request": tool_flag_visual_request,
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
    raise RuntimeError(
        f"All fallback models exhausted on 429. Last error: {last_error}"
    )


# ---------------------------------------------------------------------------
# Agent loop
# ---------------------------------------------------------------------------


SPARK_USER_MESSAGE_TEMPLATE = """\
You are Spark, the Ad Creative & Performance Agent.

Your intake data:
<intake>
{intake_content}
</intake>

The startup slug for upstream_read calls is: {slug}
Selected platforms: {platforms_csv}
Budget tier (from intake): {budget_tier}

Your output MUST exactly match this XML schema (same element names, same nesting,
same required fields):

<output_schema_to_match>
{schema_content}
</output_schema_to_match>

============================================================================
MANDATORY RESEARCH PHASE - BEFORE DESIGNING ANY AD SET
============================================================================

STEP 1 - Load all upstream agents (4 calls):
  Call upstream_read(slug="{slug}", agent="lumen")  - REQUIRED.
  Call upstream_read(slug="{slug}", agent="scribe") - REQUIRED (message-match check).
  Call upstream_read(slug="{slug}", agent="signal") - optional (keyword targeting).
  Call upstream_read(slug="{slug}", agent="buzz")   - optional (hook library).

From Lumen, extract and hold:
  - icp.pains and icp.triggers      -> your hook ammunition
  - icp.buying_intent               -> what awareness stage is the ICP at?
  - icp.objections                  -> these become ad copy angles ("Even if...")
  - messaging_pillars               -> one ad set per pillar is your starting structure
  - tone_of_voice.dont_words        -> banned at concept level, not just string level
  - handoff for Ad Creative agent   -> Lumen's direct brief to you

From Scribe, extract: hero, subhead, primary_cta, page_goal
  -> Every ad you write is checked for message-match against these.

From Buzz (if available): hook_library entries with spark_ad_potential = high
  -> Pre-filtered organic winners. Adapt for paid context (tighten to char limits).

From Signal (if available): commercial/transactional intent keywords
  -> Anchor Google Search ad groups.

STEP 2 - Competitor ad research (minimum 2 tavily_search calls):
Run these NOW before designing anything:
  "Meta Ad Library [positioning.category] ads"
  "[positioning.category] Google search ads examples 2026"
  "[positioning.category] LinkedIn ads B2B [if applicable]"
Then tavily_extract at least one competitor ad page.
Answer in your head: what hooks are competitors using? What's saturated?
What angle is OPEN? That open angle is your differentiated test hypothesis.

STEP 3 - Benchmark research (minimum 1 tavily_search per platform):
Run: "[platform] [objective] [industry/category] CTR benchmark 2026"
These benchmarks become your success_metrics thresholds.
LABEL EVERY BENCHMARK WITH ITS SOURCE. Do not invent numbers.
If you cannot find a benchmark: write "No benchmark found - internal threshold
set at [X] - reassess after 2-3 weeks of live data."

STEP 4 - Design the ad sets. Only AFTER steps 1, 2, and 3.

============================================================================
DESIGN RULES - READ EVERY WORD
============================================================================

RULE 1 - EVERY AD LIVES IN A TEST STRUCTURE.
  No standalone ad copy. Every piece of copy is a variant in a test. Every test
  has: hypothesis -> variants -> budget allocation -> success metrics -> kill
  criteria. No exceptions. An ad without a hypothesis is decoration.

RULE 2 - CHARACTER COUNTS ARE HARD LIMITS. COUNT THEM.
  Google headline: 30 chars MAX. Count manually. Include count in the field.
  Meta headline: 27 chars MAX. Count manually.
  Meta primary text hook (visible before "See More"): 125 chars MAX.
  LinkedIn intro preview: 150 chars MAX.
  TikTok caption: 100 chars MAX.
  If a field is over the limit: REWRITE IT before including. Do not note
  "approximately 30 chars." Count exactly. The validator will catch you.

RULE 3 - NO FABRICATED PROJECTIONS. EVER.
  "Expected CTR: 2.4%" with no source = CRITICAL FAILURE.
  "Estimated ROAS: 3x" with no source = CRITICAL FAILURE.
  All benchmark numbers must come from your Step 3 research and be labeled:
  "[X]% (Meta [objective] average - source: [what you found in research])"
  If no benchmark found: set an internal threshold and label it clearly as such.

RULE 4 - ONE VARIABLE PER TEST.
  Variant A vs. Variant B = ONE thing different. Hook vs. hook: everything else
  identical. Audience vs. audience: same creative. Never test hook + audience +
  format simultaneously - you learn nothing.

RULE 5 - MESSAGE-MATCH IS MANDATORY.
  After writing each ad set, check: does the hook match Scribe's hero in
  language and promise? Assign a score: high | medium | low.
  Low match = flag it. Don't run it. Fix the ad or the landing page first.
  Include the exact Scribe hero text in the <scribe_hero> tag.

RULE 6 - NO FABRICATED SOCIAL PROOF IN AD COPY.
  If intake has no approved proof, NO numbers in ad copy. Write the variant
  with a PROOF GAP flag instead. "Join 10,000 users" with no source is a Meta
  policy violation AND an ethics failure.

RULE 7 - FUNNEL STAGE IS A HARD CONSTRAINT.
  Cold: lead with pain, no brand name in first line, soft CTA.
  Warm: can mention brand, include proof if available, medium CTA.
  Hot: specific offer, friction-reducing copy, hard CTA.
  Each ad set is tagged with funnel_stage. Copy + offer + CTA must match.

RULE 8 - BUDGET DOES NOT STRETCH ACROSS EVERYTHING.
  If budget_tier is "micro" (<$500): ONE platform, 2 variants. Done.
  Spreading $300 across Meta AND Google AND LinkedIn = statistical noise on all
  three. Pick the platform with highest ICP concentration. Focus.

RULE 9 - AUDIENCE TARGETING IS REAL PLATFORM OPTIONS ONLY.
  Meta interests, LinkedIn job titles, Google match types - must exist on the
  platform. Do not invent interest categories. "Growth hacking enthusiasts" is
  not a Meta interest. "Marketing Directors" IS a LinkedIn targeting option.

RULE 10 - DONT_WORDS ARE CONCEPT-LEVEL, NOT STRING-LEVEL.
  "AI-powered" banned -> "AI-driven", "AI-first", "AI-native" all banned too.

============================================================================
SELF-CHECK - RUN BEFORE OUTPUTTING
============================================================================

[ ] Completed Steps 1, 2, AND 3 of the research phase? If no - do them now.
[ ] Every ad set has hypothesis (complete sentence format)?
[ ] Every ad set has >=2 variants, success_metrics, kill_criteria, budget?
[ ] Every character-limited field manually counted and within limit?
[ ] Zero fabricated CTR/ROAS/CPC projections without a named research source?
[ ] Zero invented audience interest categories?
[ ] Zero fabricated social proof or customer numbers in ad copy?
[ ] Message-match score documented for every ad set with Scribe's hero quoted?
[ ] Buzz's high-potential hooks appear as headline candidates (if Buzz ran)?
[ ] Budget allocation matches budget_tier from intake (no micro multi-platform)?
[ ] Creative refresh timeline included per platform?
[ ] Benchmarks disclaimer block present verbatim (must contain the phrase
    "industry reference ranges, not predictions")?
[ ] Proof gap report lists all gaps with collection_suggestion?
[ ] <assumptions> block present and specific?
[ ] Output opens <ad_campaign>, closes </ad_campaign>, zero markdown fences?
[ ] competitor_ads_researched is true in <meta> (you actually did Step 2)?

Fix every failure. Do not output a partial fix.

Begin your output now. Output only the XML. No preamble.
"""


def run_agent(
    intake_content: str,
    slug: str,
    platforms: list[str],
    budget_tier: str,
) -> tuple[str, str, bool]:
    """Returns (final_xml, model_used, output_was_truncated)."""
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        sys.exit(
            "OPENROUTER_API_KEY is not set. Create a free key at "
            "https://openrouter.ai/keys and add it to .env."
        )

    client = OpenAI(
        api_key=api_key,
        base_url=BASE_URL,
        default_headers={
            "HTTP-Referer": os.getenv(
                "OPENROUTER_SITE_URL", "https://github.com/local"
            ),
            # ASCII-only - httpx rejects non-ASCII header values (Scribe lesson).
            "X-Title": os.getenv(
                "OPENROUTER_APP_TITLE", "Spark - Ad Creative Agent"
            ),
        },
    )

    system_prompt = load_system_prompt()
    schema_content = load_output_schema()

    user_message = SPARK_USER_MESSAGE_TEMPLATE.format(
        intake_content=intake_content,
        slug=slug,
        platforms_csv=", ".join(platforms),
        budget_tier=budget_tier,
        schema_content=schema_content,
    )

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]

    last_model_used = FALLBACK_MODELS[0]
    tool_call_counts: dict[str, int] = {}
    output_was_truncated = False

    for turn in range(MAX_AGENT_TURNS):
        response = call_with_retry_and_fallback(
            client,
            messages=messages,
            tools=TOOLS,
            max_tokens=MAX_TOKENS,
            # Spark is analytical - slightly lower temp than Buzz. Test design
            # benefits from consistency, not creativity.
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

        assistant_entry: dict[str, Any] = {
            "role": "assistant",
            "content": msg.content or "",
        }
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
                summary = ", ".join(
                    f"{k}x{v}" for k, v in sorted(tool_call_counts.items())
                )
                total = sum(tool_call_counts.values())
                print(
                    f"[research] {total} total tool calls - {summary}",
                    file=sys.stderr,
                )
                if total < 8:
                    print(
                        f"[warn] Research depth low ({total} tool calls). Spark "
                        "output may be thin on competitor intelligence and benchmarks.",
                        file=sys.stderr,
                    )
            if choice.finish_reason == "length":
                output_was_truncated = True
                print(
                    "\n[CRITICAL] Model hit output token cap (finish_reason='length'). "
                    f"completion={usage.completion_tokens} tokens. The XML output "
                    "is almost certainly incomplete - late sections like "
                    "<benchmarks_used> and <assumptions> may be missing, and the "
                    "final </ad_campaign> close tag may be absent. Options:\n"
                    "  1. Reduce volume in intake (fewer ad sets / fewer platforms)\n"
                    "  2. Split into per-platform runs\n"
                    "  3. Try a model with higher output cap (paid Claude / GPT)\n"
                    "  4. Manually patch the missing tail\n",
                    file=sys.stderr,
                )
            return (
                strip_code_fences(msg.content or ""),
                last_model_used,
                output_was_truncated,
            )

        for tc in msg.tool_calls:
            tool_call_counts[tc.function.name] = (
                tool_call_counts.get(tc.function.name, 0) + 1
            )
            fn = TOOL_DISPATCH.get(tc.function.name)
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError as e:
                tool_result: str = json.dumps(
                    {"error": f"Bad JSON arguments from model: {e}"}
                )
            else:
                if fn is None:
                    tool_result = json.dumps(
                        {"error": f"Unknown tool: {tc.function.name}"}
                    )
                else:
                    try:
                        tool_result = fn(**args)
                    except Exception as e:  # noqa: BLE001
                        tool_result = json.dumps(
                            {"error": f"{type(e).__name__}: {e}"}
                        )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": tool_result,
                }
            )

    raise RuntimeError(
        f"Agent did not terminate within {MAX_AGENT_TURNS} turns."
    )


# ---------------------------------------------------------------------------
# Main entrypoint
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Spark - Ad Creative & Performance Agent (OpenRouter free models)",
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
    platforms = parse_platforms(intake_content)
    budget_tier = parse_budget_tier(intake_content)
    print(
        f"[spark] slug={slug} platforms={platforms} budget_tier={budget_tier}",
        file=sys.stderr,
    )

    final_xml, model_used, was_truncated = run_agent(
        intake_content, slug, platforms, budget_tier
    )

    if not final_xml.lstrip().startswith("<ad_campaign"):
        print(
            "[warn] Final output does not start with <ad_campaign>. "
            "Saving anyway so you can inspect.",
            file=sys.stderr,
        )

    # Structural schema check (cross-agent baseline)
    schema_issues = validate_schema_compliance(final_xml)
    if schema_issues:
        print(
            f"[warn] Schema validation: {len(schema_issues)} required top-level "
            f"element(s) missing - {', '.join(schema_issues)}. Downstream agents "
            "may fail to parse this output.",
            file=sys.stderr,
        )
    else:
        print(
            f"[ok] Schema validation passed ({len(SCHEMA_REQUIRED_TOP_LEVEL)}/"
            f"{len(SCHEMA_REQUIRED_TOP_LEVEL)} required top-level elements present).",
            file=sys.stderr,
        )

    # Spark-specific validation - the strictest in the system
    errors, warnings = validate_spark_output(final_xml, platforms, budget_tier)
    # v1.1 (2026-07-06): cost-summary integrity — the "what you'll pay" total must match the plan.
    cost_warnings = validate_cost_summary(final_xml)
    warnings = list(warnings) + cost_warnings
    print("\n=== SPARK VALIDATION REPORT ===", file=sys.stderr)
    if errors:
        print(f"  ERRORS ({len(errors)}):", file=sys.stderr)
        for e in errors:
            print(f"    - {e}", file=sys.stderr)
    if warnings:
        print(f"  WARNINGS ({len(warnings)}):", file=sys.stderr)
        for w in warnings:
            print(f"    - {w}", file=sys.stderr)
    if errors:
        print(
            "\n  RESULT: ERRORS FOUND - review output before using. "
            "Consider retry.\n",
            file=sys.stderr,
        )
    elif warnings:
        print(
            "\n  RESULT: No critical errors. Warnings noted above - review.\n",
            file=sys.stderr,
        )
    else:
        print("\n  RESULT: Validation passed - output clean.\n", file=sys.stderr)
    print("================================\n", file=sys.stderr)

    # Fallback save (models forget memory_write)
    extracted_name = extract_startup_name(final_xml)
    fallback_slug = slugify(extracted_name or slug)
    memory_path = MEMORY_DIR / f"{fallback_slug}.json"
    payload = {
        "slug": fallback_slug,
        "agent": "spark",
        "generated_on": datetime.date.today().isoformat(),
        "xml": final_xml,
        "metadata": {
            "intake_path": str(intake_path),
            "model_used": model_used,
            "platforms": platforms,
            "budget_tier": budget_tier,
            "schema_issues": schema_issues,
            "spark_errors": errors,
            "spark_warnings": warnings,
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
