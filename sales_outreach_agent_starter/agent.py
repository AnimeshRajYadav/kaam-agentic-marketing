"""
Reach - Sales Outreach Agent (Sub-agent #6)

Reads a per-startup outreach intake file (Lumen ICP + optional Scribe CTA +
optional Buzz hooks + optional Spark proof language + sample prospect data +
compliance regime) and produces an <outreach_sequence> XML block: a complete
sales playbook with multichannel touches, compliance documentation, objection
cheatsheet, trigger templates, and sending recommendations.

Reach is the only agent in the system with compliance obligations. Every email
must include unsubscribe + sender address per CAN-SPAM. GDPR sequences require
a documented legitimate interest basis. CASL requires a documented consent
basis. validate_reach_output() enforces these automatically.

Model layer: OpenRouter (OpenAI-compatible). Free models by default.

Tools (7):
- tavily_search, tavily_extract        - research (competitor inbox saturation,
                                         trigger event sources)
- upstream_read                        - reads Lumen / Scribe / Signal / Buzz /
                                         Spark memory (FIVE agents)
- memory_read, memory_write            - Reach's own memory
- flag_crm_push                        - records CRM push intent (HubSpot,
                                         Salesforge, Apollo, Gmail)
- compliance_check                     - returns the legal requirements list for
                                         CAN-SPAM / GDPR / CASL / mixed regimes.
                                         NOT a stub - real requirement strings.

Usage:
    python -X utf8 agent.py --intake examples/<slug>_outreach_intake.md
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
# Reach output is dense: 5 touches with full bodies + subject variants + objection
# cheatsheet + trigger templates + sending recommendations + compliance docs.
# 16K gives the headroom needed without truncation.
MAX_TOKENS = 16384
# AGENT_SPEC §1.7 sets the floor at 16. Reach needs: 5 upstream reads + 1
# compliance_check + 2 tavily_searches + writing turn + fallback memory_write.
MAX_AGENT_TURNS = 16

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
    (cross-agent lesson). Schema must be in the prompt, not just on disk."""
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
    """examples/<slug>_outreach_intake.md -> <slug>"""
    stem = intake_path.stem
    if stem.endswith("_outreach_intake"):
        return stem[: -len("_outreach_intake")]
    return stem


def extract_startup_name(xml_text: str) -> str | None:
    m = re.search(r"<startup_name>(.*?)</startup_name>", xml_text, flags=re.DOTALL)
    return m.group(1).strip() if m else None


def parse_compliance_regime(intake_content: str) -> str:
    """Best-effort extraction of compliance regime from the intake markdown."""
    m = re.search(r"compliance_regime:\s*(\w+)", intake_content, re.IGNORECASE)
    if m:
        regime = m.group(1).strip().lower()
        if regime in ("can_spam", "gdpr", "casl", "mixed"):
            return regime
    # Fall back to scanning for geography hints
    text_lower = intake_content.lower()
    if re.search(r"\bcanada\b|\bcasl\b", text_lower):
        return "casl"
    if re.search(r"\beu\b|\buk\b|\bgdpr\b|european", text_lower):
        return "gdpr"
    if re.search(r"\bus only\b|united states", text_lower):
        return "can_spam"
    if re.search(r"mixed|global", text_lower):
        return "mixed"
    return "can_spam"


def parse_channels(intake_content: str) -> str:
    """Best-effort extraction of selected outreach channels."""
    text_lower = intake_content.lower()
    has_email = "email" in text_lower
    has_linkedin = "linkedin" in text_lower
    has_phone = re.search(r"phone|voicemail|voice mail", text_lower) is not None
    if has_email and has_linkedin and has_phone:
        return "email_linkedin_phone"
    if has_email and has_linkedin:
        return "email_linkedin"
    if has_linkedin and not has_email:
        return "linkedin"
    return "email"


# Required top-level elements per output_schema.xml. Cross-agent baseline rule:
# always validate schema before save.
SCHEMA_REQUIRED_TOP_LEVEL = [
    "meta",
    "outreach_applicability",  # v1.1 2026-07-06 — is outreach even right for this project?
    "compliance",
    "sequence_angle_map",
    "subject_lines",
    "touch",
    "objection_cheatsheet",
    "trigger_event_templates",
    "proof_gap_report",
    "sending_recommendations",
    "anti_ban_sending_plan",   # v1.1 2026-07-06 — enforced deliverability safety
    "continuous_cadence",      # v1.1 2026-07-06 — always-on rolling engine
    "assumptions",
]


def validate_schema_compliance(xml: str) -> list[str]:
    """Return missing required top-level element names. Empty list = pass."""
    missing: list[str] = []
    for elem in SCHEMA_REQUIRED_TOP_LEVEL:
        if f"<{elem}>" not in xml and f"<{elem} " not in xml:
            missing.append(elem)
    return missing


def _first_int(text: str) -> int | None:
    m = re.search(r"-?\d+", text)
    return int(m.group(0)) if m else None


def validate_sending_safety(xml_text: str) -> list[str]:
    """Enforce the anti-ban guardrails. Returns ERROR strings (unsafe = don't send).

    Added v1.1 2026-07-06 for "scheduled outreaches such that it doesn't get banned or
    flagged." The <anti_ban_sending_plan> can describe anything; this makes the dangerous
    values impossible to ship. Hard caps (industry-safe for cold outbound):
      - per-inbox daily start  > 30  → unsafe
      - per-inbox daily ceiling > 50 → unsafe
      - any domain_auth (SPF/DKIM/DMARC) not "pass" → block cold send
      - warmup required but not planned → block
      - weekend sending → unsafe
      - touch 1 contains a link → deliverability risk
    """
    errors: list[str] = []
    if "<anti_ban_sending_plan>" not in xml_text:
        return errors  # schema_compliance flags the missing block

    plan = re.search(
        r"<anti_ban_sending_plan>(.*?)</anti_ban_sending_plan>", xml_text, flags=re.DOTALL
    )
    block = plan.group(1) if plan else ""

    start_m = re.search(r"<per_inbox_daily_start>\s*(.*?)\s*</per_inbox_daily_start>", block, flags=re.DOTALL)
    if start_m:
        v = _first_int(start_m.group(1))
        if v is not None and v > 30:
            errors.append(
                f"anti-ban: per_inbox_daily_start={v} exceeds the safe cold-start cap of 30/inbox/day. "
                "Cold-starting above 30 gets fresh inboxes flagged. Lower it."
            )
    ceil_m = re.search(r"<per_inbox_daily_ceiling>\s*(.*?)\s*</per_inbox_daily_ceiling>", block, flags=re.DOTALL)
    if ceil_m:
        v = _first_int(ceil_m.group(1))
        if v is not None and v > 50:
            errors.append(
                f"anti-ban: per_inbox_daily_ceiling={v} exceeds the safe ceiling of 50/inbox/day. "
                "Blasting above 50/inbox is a classic ban trigger. Add more inboxes instead of raising volume."
            )

    # Domain auth: every one of SPF/DKIM/DMARC must read "pass".
    auth_m = re.search(r"<domain_auth>\s*(.*?)\s*</domain_auth>", block, flags=re.DOTALL)
    if auth_m:
        auth = auth_m.group(1).lower()
        for proto in ("spf", "dkim", "dmarc"):
            # Flag when a protocol is named as missing/fail, or when it's absent from an otherwise-filled field.
            if re.search(rf"{proto}[^a-z]*(missing|fail|none|no\b)", auth):
                errors.append(
                    f"anti-ban: {proto.upper()} is not passing. Do NOT cold-send until SPF, DKIM, and DMARC all pass — "
                    "unauthenticated mail goes straight to spam and burns the domain."
                )

    # Warmup gate.
    req_m = re.search(r"<required>\s*(.*?)\s*</required>", block, flags=re.DOTALL)
    if req_m and "true" in req_m.group(1).lower() and "<warmup_plan>" not in block:
        errors.append(
            "anti-ban: warmup.required=true but no warmup_plan. A non-established domain must warm up "
            "before cold sends — missing plan = block."
        )

    # Weekend sending.
    days_m = re.search(r"<days>\s*(.*?)\s*</days>", block, flags=re.DOTALL)
    if days_m:
        d = days_m.group(1).lower()
        if "sat" in d or "sun" in d or "weekend" in d or "7 day" in d or "every day" in d:
            errors.append(
                "anti-ban: send_pattern.days includes weekends. Cold-send weekdays only — weekend cold mail "
                "has low reply + high spam signal."
            )

    # Touch 1 link check (deliverability): does the FIRST touch contain a URL?
    touch1 = re.search(r"<touch[^>]*>(.*?)</touch>", xml_text, flags=re.DOTALL)
    if touch1 and re.search(r"https?://|www\.", touch1.group(1)):
        errors.append(
            "anti-ban: touch 1 appears to contain a link. Cold opener emails must have ZERO links "
            "(links tank first-touch deliverability). Move links to touch 3+ / post-reply."
        )

    return errors


# ---------------------------------------------------------------------------
# Compliance requirements - REAL data per regime (AGENT_SPEC §1.4)
# Not a stub. These strings appear verbatim in compliance_check tool output and
# in validate_reach_output's user-message context.
# ---------------------------------------------------------------------------


COMPLIANCE_REQUIREMENTS: dict[str, list[str]] = {
    "can_spam": [
        "Every email must include a clear unsubscribe mechanism: "
        "{{Unsubscribe_Link}} in the footer.",
        "Physical mailing address of the sender required in footer: "
        "{{Sender_Address}}.",
        "Subject line must not be deceptive (no fake 'Re:' or misleading topics).",
        "Sender name in the From field must be identifiable and accurate.",
        "Unsubscribe requests must be honored within 10 business days.",
        "Fines up to USD $50,000 per non-compliant email under CAN-SPAM Act.",
    ],
    "gdpr": [
        "Must have a documented legal basis before sending: legitimate interest "
        "OR explicit consent.",
        "Legitimate interest basis must be written down BEFORE sending - what "
        "is the business reason, why is this prospect relevant, why is the "
        "outreach proportionate.",
        "Right to opt-out clearly stated in every email "
        "({{Unsubscribe_Link}}).",
        "Do not use purchased contact lists without proper consent "
        "documentation per source.",
        "Store prospect data (name, email, company) in a GDPR-compliant CRM "
        "with a defined retention policy.",
        "Honor data subject access requests (DSAR) within 30 days.",
        "Fines up to EUR 20M or 4% of global annual turnover, whichever is "
        "higher, under GDPR.",
    ],
    "casl": [
        "Express OR implied consent required BEFORE sending any commercial "
        "electronic message to Canadian recipients.",
        "Implied consent valid when: existing business relationship (download, "
        "event, customer) OR publicly-available contact info AND message is "
        "relevant to recipient's professional role.",
        "Every message must clearly identify the sender (name + organization).",
        "Include sender contact information (email or mailing address) in every "
        "message.",
        "Include a functional unsubscribe mechanism in every message.",
        "Unsubscribe requests must be honored within 10 business days.",
        "Document the consent basis per prospect or per prospect segment - "
        "label as 'implied' or 'express'.",
        "Fines up to CAD $10M per violation under CASL.",
    ],
    "mixed": [
        "Segment your prospect list by recipient country BEFORE sending.",
        "Apply the strictest applicable regime per prospect geography.",
        "Default to GDPR requirements for any EU or UK prospect (legitimate "
        "interest basis required).",
        "Default to CASL requirements for any Canadian prospect (consent basis "
        "required).",
        "CAN-SPAM applies as baseline for US prospects (unsubscribe + sender "
        "address required).",
        "When in doubt about which regime applies, apply the strictest of CAN-"
        "SPAM, GDPR, and CASL to that prospect.",
        "Maintain separate suppression / unsubscribe lists per regime to satisfy "
        "the differing honor-by-deadline rules.",
    ],
}


# ---------------------------------------------------------------------------
# Reach-specific validation - compliance + personalization (AGENT_SPEC §1.5)
# ---------------------------------------------------------------------------


def validate_reach_output(
    xml_text: str, compliance_regime: str, channels: str
) -> tuple[list[str], list[str]]:
    """
    Reach has compliance-grade validation. Runs automatically in main() before
    saving. Returns (errors, warnings).

    Checks per AGENT_SPEC §1.5:
    1. Unsubscribe link in EVERY email touch
    2. Sender address in every email (CAN-SPAM/mixed)
    3. Subject line length <= 60 chars
    4. LinkedIn connection request <= 300 chars
    5. Fabricated proof detection (regex for invented stats)
    6. Breakup email body word count <= 60 (warning) / strictly <= 75 words
    7. Voicemail script word count <= 80 words (error if over)
    8. Placeholder format consistency ({{First_Name}} not [Name])
    9. GDPR compliance block has legitimate_interest_basis
    """
    errors: list[str] = []
    warnings: list[str] = []

    # Extract email touch blocks. The schema uses attributes, so match
    # channel="email" OR channel='email'.
    email_touches = re.findall(
        r'<touch\b[^>]*channel=["\']email["\'][^>]*>.*?</touch>',
        xml_text,
        re.DOTALL,
    )

    # 1. UNSUBSCRIBE LINK IN EVERY EMAIL TOUCH
    for i, touch in enumerate(email_touches):
        if "{{Unsubscribe_Link}}" not in touch and "Unsubscribe_Link" not in touch:
            errors.append(
                f"Email touch #{i + 1} missing {{{{Unsubscribe_Link}}}} - "
                "CAN-SPAM violation risk (fines up to $50K per email)."
            )

    # 2. SENDER ADDRESS IN EVERY EMAIL (CAN-SPAM / mixed)
    if compliance_regime in ("can_spam", "mixed"):
        for i, touch in enumerate(email_touches):
            if "{{Sender_Address}}" not in touch and "Sender_Address" not in touch:
                errors.append(
                    f"Email touch #{i + 1} missing {{{{Sender_Address}}}} - "
                    "CAN-SPAM requires physical sender address in footer."
                )

    # 3. SUBJECT LINE LENGTH (<= 60 chars)
    subjects = re.findall(r"<subject>(.*?)</subject>", xml_text, re.DOTALL)
    for i, s in enumerate(subjects):
        s_clean = re.sub(
            r"[Cc]har[acter]*\s*count[:\s]*\d+\s*/?\s*\d*", "", s
        ).strip()
        if len(s_clean) > 60:
            errors.append(
                f"Subject line #{i + 1} exceeds 60 chars: "
                f"{s_clean!r} ({len(s_clean)} chars) - will truncate on mobile."
            )

    # 4. LINKEDIN CONNECTION REQUEST LENGTH (<= 300 chars)
    connection_copies = re.findall(
        r"<connection_request_copy>(.*?)</connection_request_copy>",
        xml_text,
        re.DOTALL,
    )
    for i, copy in enumerate(connection_copies):
        copy_clean = re.sub(
            r"[Cc]har\s*count[:\s]*\d+\s*/?\s*\d*", "", copy
        ).strip()
        if len(copy_clean) > 300:
            errors.append(
                f"LinkedIn connection request #{i + 1} exceeds 300 chars: "
                f"{len(copy_clean)} chars - LinkedIn will reject."
            )

    # 5. FABRICATED PROOF CHECK (warn only - manual review needed)
    fake_proof_patterns = [
        r"helped\s+\w+\s+achieve\s+\d+",  # "helped Company achieve 3x"
        r"our\s+customers\s+see\s+\d+",  # "our customers see 40%"
        r"join\s+\d+[,\d]*\s+(?:companies|users|teams)",  # "join 10,000 teams"
        r"rated\s+#\s*1\b",
        r"\d+%\s+of\s+our\s+customers",
        r"used\s+by\s+\d+[,\d]*\+?\s+(?:companies|teams|customers)",
    ]
    for pattern in fake_proof_patterns:
        if re.search(pattern, xml_text, re.IGNORECASE):
            warnings.append(
                "Possible fabricated proof detected - verify all statistics "
                "and customer claims came from intake. Pattern matched: "
                f"/{pattern}/"
            )
            break

    # 6. BREAKUP EMAIL BODY WORD COUNT
    # Match the touch with angle_label "breakup" or touch number 5
    breakup_bodies = re.findall(
        r'<touch\b[^>]*(?:angle_label=["\']breakup["\']|number=["\']?5["\']?)[^>]*>'
        r".*?<body>(.*?)</body>",
        xml_text,
        re.DOTALL,
    )
    for body in breakup_bodies:
        body_clean = re.sub(r"\s+", " ", body).strip()
        word_count = len(body_clean.split())
        if word_count > 75:
            errors.append(
                f"Breakup email body is {word_count} words - must be <= 75. "
                "Shorter = more powerful."
            )
        elif word_count > 60:
            warnings.append(
                f"Breakup email body is {word_count} words - target is <= 60 "
                "for maximum impact."
            )

    # 7. VOICEMAIL SCRIPT WORD COUNT
    voicemail_scripts = re.findall(
        r"<voicemail_script>(.*?)</voicemail_script>", xml_text, re.DOTALL
    )
    for i, script in enumerate(voicemail_scripts):
        script_clean = re.sub(r"\s+", " ", script).strip()
        # Remove any embedded "Word count: N/80" annotation
        script_clean = re.sub(
            r"[Ww]ord\s*count[:\s]*\d+\s*/?\s*\d*", "", script_clean
        ).strip()
        word_count = len(script_clean.split())
        if word_count > 80:
            errors.append(
                f"Voicemail script #{i + 1} is {word_count} words - must be "
                "<= 80 words (~20 seconds). Trim it."
            )

    # 8. PLACEHOLDER FORMAT CONSISTENCY
    # Wrong formats: [First Name] [Name] [Company] [first_name] {first_name}
    bad_placeholder_patterns = [
        r"\[First\s+Name\]",
        r"\[Name\]",
        r"\[Company\]",
        r"\[first_name\]",
        r"\[FIRST_NAME\]",
        r"\{first_name\}",  # single-brace, lowercase
    ]
    found_bad: list[str] = []
    for pattern in bad_placeholder_patterns:
        matches = re.findall(pattern, xml_text)
        found_bad.extend(matches)
    if found_bad:
        unique_bad = list(set(found_bad))[:5]
        errors.append(
            "Inconsistent placeholder format detected: "
            f"{unique_bad}. Use the {{{{First_Name}}}} double-brace title-case "
            "format consistently throughout."
        )

    # 9. GDPR COMPLIANCE BLOCK MUST DOCUMENT LEGITIMATE INTEREST
    if compliance_regime in ("gdpr", "mixed"):
        has_li = (
            "legitimate_interest_basis" in xml_text
            or "legitimate interest" in xml_text.lower()
        )
        has_consent = (
            "consent_basis" in xml_text
            or "express consent" in xml_text.lower()
        )
        if not (has_li or has_consent):
            errors.append(
                "GDPR/mixed regime requires documented legitimate interest "
                "basis OR consent basis in the <compliance> block. Neither "
                "found - cannot send to EU/UK prospects without this."
            )

    # 10. CASL CONSENT BASIS REQUIRED
    if compliance_regime in ("casl", "mixed"):
        has_casl_consent = (
            "consent_basis" in xml_text
            or "implied consent" in xml_text.lower()
            or "express consent" in xml_text.lower()
            or "CASL REVIEW REQUIRED" in xml_text
        )
        if not has_casl_consent:
            errors.append(
                "CASL/mixed regime requires documented consent basis "
                "(implied or express) in the <compliance> block, OR explicit "
                "'CASL REVIEW REQUIRED' flag. Neither found."
            )

    # 11. COMPETITOR INBOX RESEARCH RAN
    if (
        "<competitor_inbox_research_ran>false</competitor_inbox_research_ran>"
        in xml_text
    ):
        warnings.append(
            "competitor_inbox_research_ran is false. Reach should have searched "
            "what's already saturating the prospect's inbox before writing."
        )

    # 12. PHONE CHANNEL CONSISTENCY
    if channels == "email_linkedin_phone" and not voicemail_scripts:
        warnings.append(
            "Phone channel selected but no <voicemail_script> blocks found. "
            "Touch 4 should be voicemail when phone is in scope."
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
                "Research what's already in the prospect's inbox (competitor "
                "outreach saturation), find trigger event sources, and look up "
                "industry outreach benchmarks."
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
                "Extract content from a LinkedIn post, company announcement, "
                "or trigger event page to personalize outreach."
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
                "agent='lumen' is required for context. The other four "
                "(scribe, signal, buzz, spark) are optional - any 'not_found' "
                "response is non-fatal but each one missing reduces sequence "
                "quality."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string"},
                    "agent": {
                        "type": "string",
                        "enum": ["lumen", "scribe", "signal", "buzz", "spark"],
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
            "description": (
                "Read Reach's prior outreach sequence output for a startup slug."
            ),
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
            "description": (
                "Save Reach's outreach_sequence XML output to memory/ folder."
            ),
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
            "name": "flag_crm_push",
            "description": (
                "Flag that a sequence should be pushed to a CRM, sequencing "
                "tool, or email client. Claude Code reads the flag from "
                "last_run.xml after this run completes and calls the relevant "
                "MCP (HubSpot, Salesforge, Apollo, Gmail). This tool only "
                "records the intent - it does NOT touch any external system."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "tool": {
                        "type": "string",
                        "enum": ["hubspot", "salesforge", "apollo", "gmail"],
                    },
                    "action": {
                        "type": "string",
                        "enum": [
                            "create_sequence",
                            "enroll_contact",
                            "draft_email",
                        ],
                    },
                    "notes": {"type": "string"},
                },
                "required": ["tool", "action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compliance_check",
            "description": (
                "Return the full list of legal requirements that apply for a "
                "specific outreach regime: CAN-SPAM (US), GDPR (EU/UK), CASL "
                "(Canada), or mixed (multi-region). Call this BEFORE writing "
                "any copy so the requirements drive the draft, not the other "
                "way around."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "regime": {
                        "type": "string",
                        "enum": ["can_spam", "gdpr", "casl", "mixed"],
                    },
                    "context": {
                        "type": "string",
                        "description": (
                            "Brief description of the outreach scenario "
                            "(prospect type, channels, sender geography)"
                        ),
                    },
                },
                "required": ["regime"],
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
    """Read any upstream agent's memory for a slug. Handles 5 agents:
    lumen, scribe, signal, buzz, spark.
    """
    paths = {
        "lumen": ROOT.parent / "brand_strategy_agent_starter" / "memory" / f"{slug}.json",
        "scribe": ROOT.parent / "website_copy_agent_starter" / "memory" / f"{slug}.json",
        "signal": ROOT.parent / "seo_content_agent_starter" / "memory" / f"{slug}.json",
        "buzz": ROOT.parent / "social_media_agent_starter" / "memory" / f"{slug}.json",
        "spark": ROOT.parent / "ad_creative_agent_starter" / "memory" / f"{slug}.json",
    }
    path = paths.get(agent)
    if path is None:
        return json.dumps(
            {
                "error": f"Unknown agent: {agent!r}. "
                "Use 'lumen', 'scribe', 'signal', 'buzz', or 'spark'."
            }
        )
    if not path.exists():
        return json.dumps(
            {
                "status": "not_found",
                "agent": agent,
                "slug": slug,
                "hint": f"Run 'lets use {agent}' first.",
                "is_optional_for_reach": agent in ("scribe", "signal", "buzz", "spark"),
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
        "agent": "reach",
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


def tool_flag_crm_push(tool: str, action: str, notes: str = "") -> str:
    """Records a CRM/sequencer push request for Claude Code's post-run handling.
    Never crashes - returns a JSON status with the flagged details so the user
    sees Reach's intent in the chat output."""
    record = {
        "crm_push_request": True,
        "tool": tool,
        "action": action,
        "notes": notes,
        "status": "flagged_for_claude_code",
        "next_step": (
            f"Claude Code will read last_run.xml and call the {tool} MCP to "
            f"perform '{action}' - only after the user gives an explicit YES "
            "in chat. Never auto-executes."
        ),
        "flagged_at": datetime.datetime.now().isoformat(),
    }
    return json.dumps({"status": "flagged", "details": record})


def tool_compliance_check(regime: str, context: str = "") -> str:
    """Returns the FULL legal-requirement list for a regime.

    This is NOT a stub. The COMPLIANCE_REQUIREMENTS dict above contains the real
    obligations per regime. The model must consult this output before drafting
    a single email so requirements drive the draft (not the other way around).
    """
    if regime not in COMPLIANCE_REQUIREMENTS:
        return json.dumps(
            {
                "error": f"Unknown regime: {regime!r}",
                "valid_regimes": list(COMPLIANCE_REQUIREMENTS.keys()),
            }
        )
    requirements = COMPLIANCE_REQUIREMENTS[regime]
    return json.dumps(
        {
            "regime": regime,
            "requirements": requirements,
            "requirements_count": len(requirements),
            "context": context,
            "status": "review_requirements_before_drafting",
            "non_negotiable": True,
            "note": (
                "These requirements must be reflected in the <compliance> "
                "block of the output AND respected in every touch's copy. "
                "Missing any element will fail validate_reach_output()."
            ),
        }
    )


TOOL_DISPATCH = {
    "tavily_search": tool_tavily_search,
    "tavily_extract": tool_tavily_extract,
    "upstream_read": tool_upstream_read,
    "memory_read": tool_memory_read,
    "memory_write": tool_memory_write,
    "flag_crm_push": tool_flag_crm_push,
    "compliance_check": tool_compliance_check,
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


REACH_USER_MESSAGE_TEMPLATE = """\
You are Reach, the Sales Outreach Agent.

Your intake data:
<intake>
{intake_content}
</intake>

The startup slug for upstream_read calls is: {slug}
Compliance regime: {compliance_regime}
Channels in scope: {channels}

Your output MUST exactly match this XML schema (same element names, same
nesting, same required fields):

<output_schema_to_match>
{schema_content}
</output_schema_to_match>

============================================================================
MANDATORY RESEARCH PHASE - BEFORE WRITING A SINGLE WORD
============================================================================

STEP 1 - Load all upstream agents (5 calls):
  Call upstream_read(slug="{slug}", agent="lumen")  - REQUIRED. Stop if missing.
  Call upstream_read(slug="{slug}", agent="scribe") - get primary_cta language
  Call upstream_read(slug="{slug}", agent="signal") - keyword intent if available
  Call upstream_read(slug="{slug}", agent="buzz")   - hook_library for subject lines
  Call upstream_read(slug="{slug}", agent="spark")  - pain hooks + proof language
  Call compliance_check(regime="{compliance_regime}") - get the legal
                                                        requirements list NOW,
                                                        BEFORE writing.

From Lumen, extract and HOLD these. They are the foundation of every touch:
  - icp.language_they_use - SACRED. These exact phrases go in the copy verbatim.
  - icp.pains - the pain your opener pivots to
  - icp.triggers - the events that make outreach timely
  - icp.objections - the cheatsheet topics
  - tone_of_voice.dont_words - words that cannot appear anywhere in the sequence
  - handoff for Sales Outreach Agent - Lumen's direct brief

STEP 2 - Competitor inbox research (minimum 2 tavily_search calls):
  "[positioning.category] cold email outreach examples 2026"
  "[ICP persona job title] LinkedIn outreach messages"
Answer: what is ALREADY saturating this prospect's inbox?
Your sequences must do something DIFFERENT from what you find.
Document this in the competitor_inbox_research_ran field (must be true).

STEP 3 - Map the sequence angles BEFORE writing any copy:
Write out the angle for each touch FIRST:
  Touch 1: [specific angle]
  Touch 2: [different angle]
  Touch 3: [different angle]
  Touch 4: [different angle]
  Touch 5: [breakup]
If you cannot make all 5 distinct: you have not thought hard enough about
the angles yet. Do NOT start writing copy until this map is clear.

STEP 4 - Write the sequence following the touch types from your system prompt.

============================================================================
WRITING RULES - READ EVERY WORD
============================================================================

RULE 1 - COMPLIANCE FIRST, ALWAYS.
  compliance_check just returned the requirements for {compliance_regime}.
  Every email must include {{{{Unsubscribe_Link}}}} AND {{{{Sender_Address}}}}.
  GDPR/mixed: legitimate interest basis documented in <compliance> block.
  CASL/mixed: consent basis documented OR explicit 'CASL REVIEW REQUIRED' flag.
  These are not nice-to-haves. They are legal requirements with multi-million-
  dollar fines. The validator will catch missing ones.

RULE 2 - TOUCH 1 DOES NOT PITCH THE PRODUCT.
  Line 1 is ONE specific researched observation about THIS prospect.
  Not: "Hi {{{{First_Name}}}}, I hope this finds you well."
  Not: "I noticed you're the {{{{Role}}}} at {{{{Company}}}}."
  Yes: "[Something specific about their situation or trigger event.]"
  Lines 2-3: pivot to the pain using ICP language. Still no product name.
  Line 4: one soft ask. Question or micro-offer. NOT "schedule a call."

RULE 3 - ICP LANGUAGE IS THE ENTIRE GAME.
  Pull exact phrases from icp.language_they_use - do NOT paraphrase.
  "Drowning in spreadsheets" beats "manual data management challenges."
  "Getting buy-in" beats "stakeholder alignment."
  When the ICP reads their own words back, the email becomes personal.

RULE 4 - EVERY TOUCH HAS A DIFFERENT ANGLE.
  No "just following up" in any form, in any touch, ever.
  Before writing touch 2, look at touch 1 and ask: "What haven't I said yet?"
  Before writing touch 3, look at touches 1-2 and ask: "What new angle or value?"
  Each touch must bring something the previous ones did not.

RULE 5 - CHARACTER AND WORD LIMITS ARE HARD.
  Subject lines <= 60 characters. Count them. Include count in field.
  LinkedIn connection request <= 300 characters. Count.
  LinkedIn followup message <= 1000 characters.
  Voicemail script <= 80 words (~20 seconds). Count. Read aloud test.
  Breakup email body <= 60 words target, MAX 75. Count.

RULE 6 - NO FABRICATED PROOF.
  Zero invented customer names. Zero made-up case study numbers.
  Zero fake testimonials. Zero "Join 10,000 users" without a source.
  If proof does not exist: write the email without it. Flag the gap. Move on.
  Fabricated proof in outreach is an ethics failure AND a deliverability/
  domain-reputation risk.

RULE 7 - THE BREAKUP EMAIL IS YOUR MOST POWERFUL TOUCH.
  3-5 lines. <= 60 words. Honest. Respectful. Specific future trigger.
  "If {{{{Future_Trigger_Event}}}} ever happens, feel free to reach out."
  Genuinely considerate. NOT passive-aggressive. NOT begging.
  Done right, often generates more replies than touch 1.

RULE 8 - PLACEHOLDER CONSISTENCY IS NON-NEGOTIABLE.
  Use {{{{First_Name}}}} - title case, double brace, underscored.
  NOT [Name]. NOT [first_name]. NOT {{name}}. NOT [First Name].
  Pick the format and hold it across every touch, every channel.
  Validator scans for inconsistency.

RULE 9 - DONT_WORDS ARE CONCEPT-LEVEL.
  "AI-powered" banned -> "AI-driven" / "AI-first" / "AI-native" all banned too.

RULE 10 - VOICEMAIL IS A HUMAN MOMENT.
  Write at spoken pace. 60-80 words = ~20 seconds.
  Read it aloud before including. Sound like a human, not a robot.

============================================================================
SELF-CHECK - RUN BEFORE OUTPUTTING
============================================================================

[ ] Completed Steps 1, 2, AND 3 of research phase? If no - do them now.
[ ] competitor_inbox_research_ran = true in <meta>?
[ ] compliance_check called and its requirements reflected in <compliance>?
[ ] Every email touch contains {{{{Unsubscribe_Link}}}} AND {{{{Sender_Address}}}}?
[ ] GDPR/mixed: <legitimate_interest_basis> documented?
[ ] CASL/mixed: <consent_basis> documented or CASL REVIEW REQUIRED flagged?
[ ] Touch 1 does NOT pitch product in lines 1-2?
[ ] Every touch has DIFFERENT angle from all prior touches (mapped first)?
[ ] All subject lines <= 60 chars with char_count field?
[ ] LinkedIn connection request <= 300 chars with char_count field?
[ ] Voicemail <= 80 words and reads aloud as human (if phone in scope)?
[ ] Breakup email body <= 60 words target / 75 max?
[ ] Zero fabricated proof - all stats and customer names from intake only?
[ ] All placeholders in {{{{Title_Case_Underscored}}}} format consistently?
[ ] Objection cheatsheet covers ALL objections from Lumen's icp.objections?
[ ] Trigger event templates present for each trigger type in scope?
[ ] Sending recommendations section complete (warmup, times, batch, replies)?
[ ] <assumptions> block present?
[ ] Output opens <outreach_sequence>, closes </outreach_sequence>, no fences?

Fix every failure. This sequence will be sent to real humans. No guessing.

Begin your output now. Output only the XML. No preamble.
"""


def run_agent(
    intake_content: str,
    slug: str,
    compliance_regime: str,
    channels: str,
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
                "OPENROUTER_APP_TITLE", "Reach - Sales Outreach Agent"
            ),
        },
    )

    system_prompt = load_system_prompt()
    schema_content = load_output_schema()

    user_message = REACH_USER_MESSAGE_TEMPLATE.format(
        intake_content=intake_content,
        slug=slug,
        compliance_regime=compliance_regime,
        channels=channels,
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
            # Reach is analytical + accountable - lower temp for consistency
            # in compliance language and placeholder format.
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
                if total < 7:
                    print(
                        f"[warn] Research depth low ({total} tool calls). Reach "
                        "output may be thin on competitor-inbox awareness and "
                        "compliance grounding.",
                        file=sys.stderr,
                    )
                if "compliance_check" not in tool_call_counts:
                    print(
                        "[warn] compliance_check was NOT called. The output may "
                        "be missing required regime-specific elements.",
                        file=sys.stderr,
                    )
            if choice.finish_reason == "length":
                output_was_truncated = True
                print(
                    "\n[CRITICAL] Model hit output token cap "
                    f"(finish_reason='length'). completion={usage.completion_tokens} "
                    "tokens. The XML output is almost certainly incomplete - "
                    "late sections like <sending_recommendations> and "
                    "<assumptions> may be missing, and the final "
                    "</outreach_sequence> close tag may be absent. Options:\n"
                    "  1. Reduce volume in intake (shorter sequence, fewer channels)\n"
                    "  2. Split into per-channel runs\n"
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
        description="Reach - Sales Outreach Agent (OpenRouter free models)",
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
    compliance_regime = parse_compliance_regime(intake_content)
    channels = parse_channels(intake_content)
    print(
        f"[reach] slug={slug} regime={compliance_regime} channels={channels}",
        file=sys.stderr,
    )

    final_xml, model_used, was_truncated = run_agent(
        intake_content, slug, compliance_regime, channels
    )

    if not final_xml.lstrip().startswith("<outreach_sequence"):
        print(
            "[warn] Final output does not start with <outreach_sequence>. "
            "Saving anyway so you can inspect.",
            file=sys.stderr,
        )

    # Structural schema check (cross-agent baseline)
    schema_issues = validate_schema_compliance(final_xml)
    if schema_issues:
        print(
            f"[warn] Schema validation: {len(schema_issues)} required top-level "
            f"element(s) missing - {', '.join(schema_issues)}. Downstream "
            "tooling may fail to parse this output.",
            file=sys.stderr,
        )
    else:
        print(
            f"[ok] Schema validation passed ({len(SCHEMA_REQUIRED_TOP_LEVEL)}/"
            f"{len(SCHEMA_REQUIRED_TOP_LEVEL)} required top-level elements "
            "present).",
            file=sys.stderr,
        )

    # Reach-specific validation - the compliance-grade strictest check
    errors, warnings = validate_reach_output(
        final_xml, compliance_regime, channels
    )
    # v1.1 (2026-07-06): anti-ban sending safety — unsafe volume/auth/timing = hard error
    # (a banned domain kills all future outreach). Folded into errors so it blocks "clean".
    safety_errors = validate_sending_safety(final_xml)
    errors = list(errors) + safety_errors
    print("\n=== REACH VALIDATION REPORT ===", file=sys.stderr)
    print(
        f"  Regime: {compliance_regime}   Channels: {channels}",
        file=sys.stderr,
    )
    if errors:
        print(f"\n  ERRORS ({len(errors)}):", file=sys.stderr)
        for e in errors:
            print(f"    - {e}", file=sys.stderr)
    if warnings:
        print(f"\n  WARNINGS ({len(warnings)}):", file=sys.stderr)
        for w in warnings:
            print(f"    - {w}", file=sys.stderr)
    if errors:
        print(
            "\n  RESULT: ERRORS - must fix before sending to any prospect. "
            "Compliance violations carry real legal risk.\n",
            file=sys.stderr,
        )
    elif warnings:
        print(
            "\n  RESULT: No critical errors. Warnings noted above - review.\n",
            file=sys.stderr,
        )
    else:
        print(
            "\n  RESULT: Validation passed - sequence clean and compliant.\n",
            file=sys.stderr,
        )
    print("================================\n", file=sys.stderr)

    # Fallback save (models forget memory_write)
    extracted_name = extract_startup_name(final_xml)
    fallback_slug = slugify(extracted_name or slug)
    memory_path = MEMORY_DIR / f"{fallback_slug}.json"
    payload = {
        "slug": fallback_slug,
        "agent": "reach",
        "generated_on": datetime.date.today().isoformat(),
        "xml": final_xml,
        "metadata": {
            "intake_path": str(intake_path),
            "model_used": model_used,
            "compliance_regime": compliance_regime,
            "channels": channels,
            "schema_issues": schema_issues,
            "reach_errors": errors,
            "reach_warnings": warnings,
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
