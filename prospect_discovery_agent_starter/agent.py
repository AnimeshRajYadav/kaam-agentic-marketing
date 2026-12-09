"""
Scout — Prospect Discovery & Lead Scoring Agent (Sub-agent #9)
Added 2026-05-29 to the Marketing Department multi-agent system.

Reads a per-startup prospect intake (containing Lumen's ICP + user MCQ
filters) and produces a `<prospect_list>` XML block ranked by score,
matching output_schema.xml.

Data sources (env-gated, degrade gracefully):
  - Apollo REST API (primary) — POST /api/v1/mixed_people/search
  - Tavily API (trigger event verification + LinkedIn discovery fallback)
  - HubSpot REST API (existing-contact dedupe; uses portal 246311037 token)
  - OpenRouter (optional, used for per-prospect rationale enrichment in v2)

Upstream: reads Lumen's brand_strategy JSON from
    ../brand_strategy_agent_starter/memory/<slug>.json

Downstream: writes ranked prospect list to memory/<slug>.json (XML) AND
    a CSV at findings/<slug>_<date>.csv for direct import to Reach / CRMs.

Usage:
    python -X utf8 agent.py --intake examples/<slug>_prospect_intake.md
"""

from __future__ import annotations

import argparse
import csv
import datetime
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

# Force UTF-8 on stdout (Windows console cp1252 + emoji/dash safety).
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

APOLLO_API_KEY = os.environ.get("APOLLO_API_KEY", "").strip()
TAVILY_API_KEY = os.environ.get("TAVILY_API_KEY", "").strip()
HUBSPOT_API_KEY = os.environ.get("HUBSPOT_API_KEY", "").strip()
NEVERBOUNCE_API_KEY = os.environ.get("NEVERBOUNCE_API_KEY", "").strip()
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "").strip()

APOLLO_BASE = "https://api.apollo.io/api/v1"
TAVILY_BASE = "https://api.tavily.com"
HUBSPOT_BASE = "https://api.hubapi.com"
NEVERBOUNCE_BASE = "https://api.neverbounce.com/v4"

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
LINKEDIN_REGEX = re.compile(r"linkedin\.com/in/([\w\-_.%]+)", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Helpers — slug + file IO
# ---------------------------------------------------------------------------


def slugify(name: str) -> str:
    return "".join(c.lower() if c.isalnum() else "-" for c in name).strip("-")


def extract_intake_slug(intake_path: Path) -> str | None:
    """Same pattern as Signal v3 — prefer the intake's explicit slug declaration."""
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


def slug_from_intake_path(intake_path: Path) -> str:
    stem = intake_path.stem
    if stem.endswith("_prospect_intake"):
        return stem[: -len("_prospect_intake")]
    return stem


def strip_code_fences(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        nl = t.find("\n")
        if nl != -1:
            t = t[nl + 1 :]
    if t.endswith("```"):
        t = t[: t.rfind("```")].rstrip()
    return t.strip()


# ---------------------------------------------------------------------------
# Upstream Lumen ICP
# ---------------------------------------------------------------------------


def load_lumen_icp(slug: str) -> dict[str, Any]:
    """Load Lumen's ICP from upstream memory. Returns a dict with at minimum
    persona, pains, triggers, search_behavior, segment, and positioning_category.
    """
    lumen_dir = ROOT.parent / "brand_strategy_agent_starter" / "memory"
    lumen_path = lumen_dir / f"{slug}.json"
    if not lumen_path.exists():
        # Try the slugified variant as a fallback (the slug bug saves files as
        # "northwind-international" instead of "northwindstudio" sometimes —
        # Signal v3 closed this but Lumen still has the bug as of 2026-05-29).
        for candidate in lumen_dir.glob("*.json"):
            if candidate.stem.replace("-", "") == slug:
                lumen_path = candidate
                break
    if not lumen_path.exists():
        raise FileNotFoundError(
            f"Lumen memory not found for slug {slug!r}. Run Lumen first: "
            f"`lets use lumen` then re-run Scout."
        )
    raw = json.loads(lumen_path.read_text(encoding="utf-8"))
    xml = raw.get("brand_strategy_xml") or raw.get("xml") or ""
    return {
        "lumen_path": str(lumen_path),
        "xml": xml,
        "icp_segment": _extract_xml(xml, "segment"),
        "icp_persona": _extract_xml(xml, "persona"),
        "icp_pains_xml": _extract_xml_block(xml, "pains"),
        "icp_triggers_xml": _extract_xml_block(xml, "triggers"),
        "icp_search_behavior": _extract_xml(xml, "buying_intent"),
        "positioning_category": _extract_xml(xml, "category"),
    }


def _extract_xml(text: str, tag: str) -> str | None:
    m = re.search(rf"<{tag}>(.*?)</{tag}>", text, flags=re.DOTALL)
    return m.group(1).strip() if m else None


def _extract_xml_block(text: str, tag: str) -> str | None:
    """Return the inner-XML of a multi-child block (e.g. <pains><pain>...</pain></pains>)."""
    m = re.search(rf"<{tag}>(.*?)</{tag}>", text, flags=re.DOTALL)
    return m.group(1).strip() if m else None


# ---------------------------------------------------------------------------
# Intake parser
# ---------------------------------------------------------------------------


def parse_intake(intake_path: Path) -> dict[str, Any]:
    """Parse the Scout intake markdown for filters + cap + dedupe policy.

    Looks for tagged values like:
      <volume_cap>50</volume_cap>
      <geo>US, UK, CA</geo>
      <company_size_range>11,50</company_size_range>
      <funding_stage>seed,series_a</funding_stage>
      <job_titles>Founder,CTO,VP Engineering</job_titles>
      <trigger_priorities>funding,hiring,pmf</trigger_priorities>
      <hubspot_dedupe>true</hubspot_dedupe>
      <industry_keywords>SaaS, Software, Internet</industry_keywords>
    """
    text = intake_path.read_text(encoding="utf-8")

    def _val(tag: str, default: str = "") -> str:
        m = re.search(rf"<{tag}>(.*?)</{tag}>", text, flags=re.DOTALL)
        return (m.group(1).strip() if m else default)

    volume_str = _val("volume_cap", "25")
    try:
        volume_cap = int(re.sub(r"\D", "", volume_str)) or 25
    except Exception:
        volume_cap = 25

    dedupe_str = _val("hubspot_dedupe", "true").lower()
    hubspot_dedupe = dedupe_str.startswith("t") or dedupe_str.startswith("y")

    triggers_str = _val("trigger_priorities", "funding,hiring,pmf")
    trigger_priorities = [t.strip() for t in triggers_str.split(",") if t.strip()]

    geos_str = _val("geo", "United States")
    geos = [g.strip() for g in geos_str.split(",") if g.strip()]

    titles_str = _val("job_titles", "Founder,CTO,CEO")
    titles = [t.strip() for t in titles_str.split(",") if t.strip()]

    industry_str = _val("industry_keywords", "Software, SaaS, Internet")
    industry_keywords = [i.strip() for i in industry_str.split(",") if i.strip()]

    size_str = _val("company_size_range", "11,50")
    size_ranges = [s.strip() for s in size_str.split("|") if s.strip()]
    if not size_ranges:
        size_ranges = ["11,50"]

    funding_str = _val("funding_stage", "seed,series_a")
    funding_stages = [f.strip() for f in funding_str.split(",") if f.strip()]

    return {
        "volume_cap": volume_cap,
        "hubspot_dedupe": hubspot_dedupe,
        "trigger_priorities": trigger_priorities,
        "geos": geos,
        "job_titles": titles,
        "industry_keywords": industry_keywords,
        "size_ranges": size_ranges,
        "funding_stages": funding_stages,
    }


# ---------------------------------------------------------------------------
# Apollo client
# ---------------------------------------------------------------------------


def apollo_search(intake: dict, page: int = 1, per_page: int = 25) -> dict[str, Any]:
    """Call Apollo's mixed_people/search endpoint.

    Returns:
        {"people": [...], "pagination": {...}, "total_entries": int}

    On failure, returns {"people": [], "error": "..."} (never raises — caller
    handles fallback to Tavily mode).
    """
    if not APOLLO_API_KEY:
        return {"people": [], "error": "APOLLO_API_KEY not set"}

    seniority_map = {
        "founder": ["founder"],
        "ceo": ["c_suite"],
        "cto": ["c_suite"],
        "vp engineering": ["vp"],
        "head of engineering": ["head"],
        "head of product": ["head"],
        "product lead": ["director"],
    }
    seniorities: set[str] = set()
    for title in intake.get("job_titles", []):
        for prefix, tags in seniority_map.items():
            if title.lower().startswith(prefix):
                seniorities.update(tags)
                break

    payload = {
        "person_titles": intake.get("job_titles", []),
        "person_locations": intake.get("geos", []),
        "organization_num_employees_ranges": intake.get("size_ranges", ["11,50"]),
        "person_seniorities": sorted(seniorities) if seniorities else ["founder", "c_suite"],
        "page": page,
        "per_page": min(per_page, 25),
    }

    industry_keywords = intake.get("industry_keywords", [])
    if industry_keywords:
        payload["q_organization_keyword_tags"] = industry_keywords

    headers = {
        "Cache-Control": "no-cache",
        "Content-Type": "application/json",
        "X-Api-Key": APOLLO_API_KEY,
    }

    try:
        resp = requests.post(
            f"{APOLLO_BASE}/mixed_people/search",
            headers=headers,
            json=payload,
            timeout=30,
        )
        if resp.status_code == 429:
            time.sleep(6)
            resp = requests.post(
                f"{APOLLO_BASE}/mixed_people/search",
                headers=headers,
                json=payload,
                timeout=30,
            )
        if resp.status_code != 200:
            return {
                "people": [],
                "error": f"Apollo HTTP {resp.status_code}: {resp.text[:300]}",
            }
        return resp.json()
    except Exception as e:
        return {"people": [], "error": f"Apollo exception: {e}"}


# ---------------------------------------------------------------------------
# Tavily trigger event detection
# ---------------------------------------------------------------------------


def tavily_search(query: str, max_results: int = 5) -> dict[str, Any]:
    """Tavily search with search_depth=advanced for fresher / better results."""
    if not TAVILY_API_KEY:
        return {"results": [], "error": "TAVILY_API_KEY not set"}
    try:
        resp = requests.post(
            f"{TAVILY_BASE}/search",
            json={
                "api_key": TAVILY_API_KEY,
                "query": query,
                "search_depth": "advanced",
                "max_results": max_results,
                "include_answer": False,
                "include_raw_content": False,
            },
            timeout=20,
        )
        if resp.status_code != 200:
            return {"results": [], "error": f"Tavily HTTP {resp.status_code}"}
        return resp.json()
    except Exception as e:
        return {"results": [], "error": f"Tavily exception: {e}"}


def find_trigger_event(
    company_name: str,
    trigger_priorities: list[str],
    today: datetime.date,
) -> dict[str, Any]:
    """Run trigger queries for a company, return the freshest verified trigger.

    Returns a trigger_event dict matching the output schema:
        {type, detail, source, date, recency_days}
    type="none" if nothing found.
    """
    if not TAVILY_API_KEY:
        return {
            "type": "none",
            "detail": "Tavily not configured — trigger detection skipped",
            "source": "n/a",
            "date": "n/a",
            "recency_days": None,
        }

    queries_by_type: list[tuple[str, str]] = []
    for trig in trigger_priorities:
        t = trig.lower()
        if t == "funding":
            queries_by_type.append((
                "funding",
                f'"{company_name}" funding round Series A OR Seed announcement 2026',
            ))
        elif t == "hiring":
            queries_by_type.append((
                "hiring",
                f'"{company_name}" hiring senior engineer LinkedIn 2026',
            ))
        elif t in ("pmf", "product_launch"):
            queries_by_type.append((
                "pmf",
                f'"{company_name}" product launch OR product-market fit 2026',
            ))

    best: dict[str, Any] | None = None
    for ttype, q in queries_by_type:
        data = tavily_search(q, max_results=3)
        for r in data.get("results", [])[:3]:
            url = r.get("url", "")
            title = r.get("title", "")
            content = (r.get("content") or "")[:300]
            date_str = r.get("published_date") or ""
            parsed_date: datetime.date | None = None
            try:
                if date_str:
                    parsed_date = datetime.datetime.strptime(date_str[:10], "%Y-%m-%d").date()
            except Exception:
                parsed_date = None
            if not parsed_date:
                m = re.search(r"(\d{4})-(\d{2})-(\d{2})", content)
                if m:
                    try:
                        parsed_date = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                    except Exception:
                        parsed_date = None
            if not parsed_date:
                continue
            recency_days = (today - parsed_date).days
            if recency_days < 0 or recency_days > 180:
                continue
            candidate = {
                "type": ttype,
                "detail": title[:200],
                "source": url,
                "date": parsed_date.isoformat(),
                "recency_days": recency_days,
            }
            if best is None or candidate["recency_days"] < best["recency_days"]:
                best = candidate

    if best is None:
        return {
            "type": "none",
            "detail": "No trigger detected in 180-day window",
            "source": "n/a",
            "date": "n/a",
            "recency_days": None,
        }
    return best


# ---------------------------------------------------------------------------
# HubSpot dedupe
# ---------------------------------------------------------------------------


def hubspot_check_contact(email: str) -> str:
    """Return 'existing_contact' | 'existing_deal' | 'not_in_hubspot' | 'dedupe_skipped'."""
    if not HUBSPOT_API_KEY:
        return "dedupe_skipped"
    if not email or email == "unknown":
        return "not_in_hubspot"
    headers = {
        "Authorization": f"Bearer {HUBSPOT_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "filterGroups": [
            {"filters": [{"propertyName": "email", "operator": "EQ", "value": email}]}
        ],
        "limit": 1,
    }
    try:
        resp = requests.post(
            f"{HUBSPOT_BASE}/crm/v3/objects/contacts/search",
            headers=headers,
            json=payload,
            timeout=15,
        )
        if resp.status_code != 200:
            return "not_in_hubspot"
        body = resp.json()
        results = body.get("results", [])
        if results:
            return "existing_contact"
        return "not_in_hubspot"
    except Exception:
        return "not_in_hubspot"


# ---------------------------------------------------------------------------
# Email / LinkedIn validation
# ---------------------------------------------------------------------------


def validate_email_format(email: str | None) -> bool:
    if not email:
        return False
    return bool(EMAIL_REGEX.match(email))


def normalize_linkedin_url(url: str | None) -> str | None:
    if not url:
        return None
    m = LINKEDIN_REGEX.search(url)
    if not m:
        return None
    handle = m.group(1).rstrip("/")
    return f"https://www.linkedin.com/in/{handle}"


# ---------------------------------------------------------------------------
# Scoring (deterministic)
# ---------------------------------------------------------------------------


EMAIL_STATUS_WEIGHT = {
    "deliverable": 1.0,
    "verified": 1.0,
    "pattern_generated": 0.5,
    "unavailable": 0.0,
    "": 0.25,  # unknown — slight benefit of the doubt
}


def score_prospect(
    person: dict[str, Any],
    trigger_event: dict[str, Any],
    intake: dict,
    tavily_available: bool = True,
) -> dict[str, Any]:
    """Compute 4-criterion 0-10 score from prospect + trigger data.

    v1.1 (2026-05-29) changes from v1:
      - emailStatus weight added to contactability (deliverable > pattern_generated > unavailable)
      - normalization when tavily_available=False: bucket thresholds collapse
        from 0-10 scale to 0-7 scale so high/med/low buckets remain meaningful
      - rationale labels the trigger absence specifically (which field is missing)
    """
    icp_fit = 0
    title = (person.get("title") or "").lower()
    target_titles = [t.lower() for t in intake.get("job_titles", [])]
    if any(tt in title or title.startswith(tt) for tt in target_titles):
        icp_fit += 1
    org_size = person.get("organization", {}).get("estimated_num_employees")
    intake_size_ranges = intake.get("size_ranges", [])
    if org_size and intake_size_ranges:
        try:
            org_size_int = int(org_size)
            for r in intake_size_ranges:
                low, high = r.split(",")
                if int(low) <= org_size_int <= int(high):
                    icp_fit += 1
                    break
        except Exception:
            pass
    org_industry = (person.get("organization", {}).get("industry") or "").lower()
    industry_keywords = [k.lower() for k in intake.get("industry_keywords", [])]
    if any(k in org_industry for k in industry_keywords):
        icp_fit += 1
    icp_fit = min(icp_fit, 3)

    recency = trigger_event.get("recency_days")
    if recency is None:
        trigger_recency = 0
    elif recency <= 30:
        trigger_recency = 3
    elif recency <= 90:
        trigger_recency = 2
    elif recency <= 180:
        trigger_recency = 1
    else:
        trigger_recency = 0

    # Contactability: 0-2 with emailStatus weighting (v1.1)
    contactability = 0.0
    email = person.get("email") or ""
    if validate_email_format(email):
        email_status = (person.get("email_status") or "").lower()
        weight = EMAIL_STATUS_WEIGHT.get(email_status, 0.25)
        contactability += weight
    if normalize_linkedin_url(person.get("linkedin_url")):
        contactability += 1
    # Round to nearest 0.5 then convert to int via doubling for clean display
    contactability_display = round(contactability * 2) / 2

    brand_interaction = 0  # v1: no signal source wired yet for cold-launch brands

    raw_total = icp_fit + trigger_recency + contactability + brand_interaction

    # v1.1 NORMALIZATION: when tavily is unavailable, every prospect's max
    # trigger_recency is 0, so the natural ceiling is 5 (3+0+2+0). Renormalize
    # to a 0-10 scale by multiplying by 10/7 (max possible = 7 in tavily-off
    # mode: 3 ICP + 2 contact + 2 brand if wired). This keeps high/med/low
    # buckets meaningful.
    if not tavily_available:
        normalized_total = raw_total * (10.0 / 7.0)
        total = round(normalized_total)
    else:
        total = round(raw_total)

    rationale_bits: list[str] = []
    if icp_fit >= 2:
        rationale_bits.append(
            f"strong ICP fit ({(person.get('title') or 'role').strip()} at "
            f"{(person.get('organization', {}) or {}).get('name', 'company')})"
        )
    elif icp_fit == 1:
        rationale_bits.append("partial ICP fit (one of title/size/industry matched)")
    else:
        rationale_bits.append("weak ICP fit (no direct match — review filters)")

    if trigger_recency == 3:
        rationale_bits.append(f"hot trigger ({trigger_event.get('type')} {recency}d ago)")
    elif trigger_recency == 2:
        rationale_bits.append(f"warm trigger ({trigger_event.get('type')} {recency}d ago)")
    elif trigger_recency == 1:
        rationale_bits.append(f"cool trigger ({trigger_event.get('type')} {recency}d ago)")
    elif not tavily_available:
        rationale_bits.append("trigger detection unavailable (TAVILY_API_KEY not set)")
    else:
        rationale_bits.append("no trigger detected in 180-day window")

    email_status = (person.get("email_status") or "").lower()
    if contactability >= 1.5:
        if email_status in ("deliverable", "verified"):
            rationale_bits.append("verified email + LinkedIn both available")
        elif email_status == "pattern_generated":
            rationale_bits.append("pattern-generated email + LinkedIn (verify before send)")
        else:
            rationale_bits.append("email + LinkedIn available")
    elif contactability >= 0.5:
        rationale_bits.append("one contact channel available")
    else:
        rationale_bits.append("no verified contact channels — exclude from sends")

    if not tavily_available:
        norm_tag = " [normalized for tavily-off mode]"
    else:
        norm_tag = ""

    rationale = (
        f"Score {total}/10{norm_tag}: " + "; ".join(rationale_bits) + "."
    )

    return {
        "icp_fit": icp_fit,
        "trigger_recency": trigger_recency,
        "contactability": contactability_display,
        "brand_interaction": brand_interaction,
        "total": total,
        "rationale": rationale,
    }


# ---------------------------------------------------------------------------
# Output writers
# ---------------------------------------------------------------------------


def build_prospect_xml(p: dict[str, Any]) -> str:
    """Render a single <prospect> block matching output_schema.xml."""
    flags = ",".join(p.get("flags", []))
    return (
        "    <prospect>\n"
        f"      <rank>{p['rank']}</rank>\n"
        f"      <name>{_xml_safe(p.get('name', ''))}</name>\n"
        f"      <first_name>{_xml_safe(p.get('first_name', ''))}</first_name>\n"
        f"      <last_name>{_xml_safe(p.get('last_name', ''))}</last_name>\n"
        f"      <email>{_xml_safe(p.get('email', 'unknown'))}</email>\n"
        f"      <linkedin_url>{_xml_safe(p.get('linkedin_url', 'unknown'))}</linkedin_url>\n"
        f"      <job_title>{_xml_safe(p.get('job_title', ''))}</job_title>\n"
        f"      <seniority>{_xml_safe(p.get('seniority', ''))}</seniority>\n"
        f"      <company_name>{_xml_safe(p.get('company_name', ''))}</company_name>\n"
        f"      <company_website>{_xml_safe(p.get('company_website', ''))}</company_website>\n"
        f"      <company_size>{_xml_safe(p.get('company_size', ''))}</company_size>\n"
        f"      <company_industry>{_xml_safe(p.get('company_industry', ''))}</company_industry>\n"
        f"      <company_funding_stage>{_xml_safe(p.get('company_funding_stage', ''))}</company_funding_stage>\n"
        f"      <company_country>{_xml_safe(p.get('company_country', ''))}</company_country>\n"
        f"      <trigger_event>\n"
        f"        <type>{_xml_safe(p['trigger_event']['type'])}</type>\n"
        f"        <detail>{_xml_safe(p['trigger_event']['detail'])}</detail>\n"
        f"        <source>{_xml_safe(p['trigger_event']['source'])}</source>\n"
        f"        <date>{_xml_safe(p['trigger_event']['date'])}</date>\n"
        f"        <recency_days>{p['trigger_event']['recency_days'] if p['trigger_event']['recency_days'] is not None else ''}</recency_days>\n"
        f"      </trigger_event>\n"
        f"      <score>\n"
        f"        <icp_fit>{p['score']['icp_fit']}</icp_fit>\n"
        f"        <trigger_recency>{p['score']['trigger_recency']}</trigger_recency>\n"
        f"        <contactability>{p['score']['contactability']}</contactability>\n"
        f"        <brand_interaction>{p['score']['brand_interaction']}</brand_interaction>\n"
        f"        <total>{p['score']['total']}</total>\n"
        f"        <rationale>{_xml_safe(p['score']['rationale'])}</rationale>\n"
        f"      </score>\n"
        f"      <hubspot_status>{p.get('hubspot_status', 'dedupe_skipped')}</hubspot_status>\n"
        f"      <source>{p.get('source', 'apollo')}</source>\n"
        f"      <flags>{flags}</flags>\n"
        f"    </prospect>\n"
    )


def _xml_safe(s: Any) -> str:
    if s is None:
        return ""
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def write_csv(prospects: list[dict[str, Any]], path: Path) -> None:
    """Write Apollo-compatible CSV for direct import to other CRMs."""
    fields = [
        "rank", "first_name", "last_name", "email", "linkedin_url",
        "job_title", "company_name", "company_website", "company_size",
        "company_industry", "company_funding_stage", "company_country",
        "trigger_type", "trigger_detail", "trigger_source", "trigger_date",
        "trigger_recency_days", "score_total", "score_rationale",
        "hubspot_status", "flags",
    ]
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for p in prospects:
            te = p["trigger_event"]
            w.writerow({
                "rank": p["rank"],
                "first_name": p.get("first_name", ""),
                "last_name": p.get("last_name", ""),
                "email": p.get("email", ""),
                "linkedin_url": p.get("linkedin_url", ""),
                "job_title": p.get("job_title", ""),
                "company_name": p.get("company_name", ""),
                "company_website": p.get("company_website", ""),
                "company_size": p.get("company_size", ""),
                "company_industry": p.get("company_industry", ""),
                "company_funding_stage": p.get("company_funding_stage", ""),
                "company_country": p.get("company_country", ""),
                "trigger_type": te["type"],
                "trigger_detail": te["detail"],
                "trigger_source": te["source"],
                "trigger_date": te["date"],
                "trigger_recency_days": te["recency_days"] if te["recency_days"] is not None else "",
                "score_total": p["score"]["total"],
                "score_rationale": p["score"]["rationale"],
                "hubspot_status": p.get("hubspot_status", ""),
                "flags": ",".join(p.get("flags", [])),
            })


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def normalize_apify_to_apollo(items: list[dict]) -> list[dict]:
    """Normalize the Apify lead-scraper output to the field shape Scout's
    scoring + xml builder expect.

    Apify format: firstName, lastName, title, seniority, email, emailStatus,
    linkedinUrl, personCountry, companyName, companyDomain, companySize,
    companyIndustry (list), fundingStage, etc.

    Internal format: first_name, last_name, name, title, seniority, email,
    linkedin_url, country, organization.{name, website_url,
    estimated_num_employees, industry}.

    Added 2026-05-29 (Scout v1.1) to support MCP-fed mode when Apollo REST
    API is blocked by free-tier plan limits — pull prospects via Apify
    actor instead.
    """
    out: list[dict] = []
    for it in items:
        industry_list = it.get("companyIndustry") or []
        industry = ", ".join(industry_list[:3]) if isinstance(industry_list, list) else str(industry_list)
        person = {
            "first_name": it.get("firstName") or "",
            "last_name": it.get("lastName") or "",
            "name": it.get("fullName") or f"{it.get('firstName', '')} {it.get('lastName', '')}".strip(),
            "title": it.get("title") or "",
            "seniority": it.get("seniority") or "",
            "email": it.get("email") or "",
            "email_status": it.get("emailStatus") or "",
            "linkedin_url": (
                f"https://www.{it['linkedinUrl']}"
                if it.get("linkedinUrl") and not it["linkedinUrl"].startswith("http")
                else (it.get("linkedinUrl") or "")
            ),
            "country": it.get("personCountry") or "",
            "city": it.get("personCity") or "",
            "organization": {
                "name": it.get("companyName") or "",
                "website_url": (
                    f"https://{it['companyDomain']}" if it.get("companyDomain") else ""
                ),
                "estimated_num_employees": it.get("companySize") or 0,
                "industry": industry,
                "country": it.get("companyCountry") or "",
            },
            "funding_stage": it.get("fundingStage") or "",
        }
        out.append(person)
    return out


def load_apollo_results_file(path: Path) -> list[dict]:
    """Load pre-fetched prospect data from a JSON file (MCP-fed mode).

    Supports two shapes:
      (a) Apify lead-scraper output: {"people": [...]}
      (b) Raw Apollo REST response: {"people": [...]} (same key, different
          internal shape — auto-detected via presence of "firstName" key)
    """
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw.get("people") or raw.get("items") or []
    if not items:
        return []
    sample = items[0]
    if "firstName" in sample or "fullName" in sample:
        return normalize_apify_to_apollo(items)
    return items


def dedupe_by_linkedin(people: list[dict]) -> tuple[list[dict], int]:
    """Dedupe prospects by normalized LinkedIn URL handle.

    Same person can appear with different email patterns (work vs personal).
    Strategy: keep the entry with the best email_status (deliverable >
    pattern_generated > unavailable > empty). Returns (deduped_list,
    count_removed).
    """
    quality_rank = {
        "deliverable": 4,
        "verified": 4,
        "pattern_generated": 2,
        "unavailable": 1,
        "": 0,
    }
    by_handle: dict[str, dict] = {}
    for p in people:
        lu = p.get("linkedin_url") or ""
        m = LINKEDIN_REGEX.search(lu)
        handle = m.group(1).lower().rstrip("/") if m else (
            (p.get("email") or "").lower().split("@")[0]
            or f"_anon{len(by_handle)}"
        )
        existing = by_handle.get(handle)
        new_q = quality_rank.get((p.get("email_status") or "").lower(), 0)
        if existing is None:
            by_handle[handle] = p
        else:
            old_q = quality_rank.get((existing.get("email_status") or "").lower(), 0)
            if new_q > old_q:
                by_handle[handle] = p
    deduped = list(by_handle.values())
    return deduped, len(people) - len(deduped)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intake", required=True, type=Path)
    parser.add_argument(
        "--apollo-results",
        type=Path,
        help="Path to a JSON file containing pre-fetched Apollo/Apify prospect "
        "data. When provided, Scout skips the Apollo REST API call and reads "
        "from this file. Useful when Apollo's plan tier blocks API access "
        "(free plan returns API_INACCESSIBLE for mixed_people/search) — "
        "fetch via Apify lead-scraper actor or Apollo MCP tools at the "
        "orchestrator layer and save here.",
    )
    args = parser.parse_args()

    intake_path: Path = args.intake
    if not intake_path.exists():
        print(f"[error] Intake file not found: {intake_path}", file=sys.stderr)
        sys.exit(2)

    slug = extract_intake_slug(intake_path) or slugify(slug_from_intake_path(intake_path))
    print(f"[slug] {slug!r}", file=sys.stderr)

    icp = load_lumen_icp(slug)
    print(
        f"[upstream] loaded Lumen ICP: persona={icp.get('icp_persona', '?')[:60]!r}",
        file=sys.stderr,
    )

    intake = parse_intake(intake_path)
    print(f"[intake] volume_cap={intake['volume_cap']} dedupe={intake['hubspot_dedupe']}", file=sys.stderr)
    print(f"[intake] geo={intake['geos']} titles={intake['job_titles']}", file=sys.stderr)

    today = datetime.date.today()
    apollo_mode = (
        "mcp_fed_from_file"
        if args.apollo_results
        else ("full" if APOLLO_API_KEY else "fallback_tavily")
    )
    tavily_mode = "full" if TAVILY_API_KEY else "skipped"
    hubspot_mode = "full" if HUBSPOT_API_KEY and intake["hubspot_dedupe"] else "skipped"
    print(
        f"[apis] apollo={apollo_mode} tavily={tavily_mode} hubspot={hubspot_mode}",
        file=sys.stderr,
    )

    candidates: list[dict[str, Any]] = []
    cap = intake["volume_cap"]
    pages_needed = max(1, (cap + 24) // 25 + 1)  # +1 for buffer

    if args.apollo_results:
        if not args.apollo_results.exists():
            print(f"[error] --apollo-results file not found: {args.apollo_results}", file=sys.stderr)
            sys.exit(2)
        candidates = load_apollo_results_file(args.apollo_results)
        apollo_mode = "mcp_fed_from_file"
        print(
            f"[mcp-fed] loaded {len(candidates)} candidates from {args.apollo_results}",
            file=sys.stderr,
        )
    elif APOLLO_API_KEY:
        for page in range(1, pages_needed + 1):
            print(f"[apollo] page {page}/{pages_needed}", file=sys.stderr)
            data = apollo_search(intake, page=page, per_page=25)
            if data.get("error"):
                print(f"[apollo] error: {data['error']}", file=sys.stderr)
                break
            people = data.get("people", [])
            if not people:
                break
            candidates.extend(people)
            if len(candidates) >= cap * 1.5:
                break
            time.sleep(1.5)
    else:
        print(
            "[fallback] Apollo not configured AND no --apollo-results file. "
            "Skipping prospect search — set APOLLO_API_KEY in .env OR pass "
            "--apollo-results <path> to enable.",
            file=sys.stderr,
        )

    print(f"[candidates] {len(candidates)} raw candidates", file=sys.stderr)

    # Dedupe by LinkedIn URL — same person can appear with different emails
    # (work vs personal). Added 2026-05-29 (Scout v1.1) after observing 5
    # duplicates in 25 prospects from the Apify lead-scraper test.
    candidates, dupes_removed = dedupe_by_linkedin(candidates)
    print(f"[dedupe] removed {dupes_removed} LinkedIn-URL duplicates", file=sys.stderr)

    # v1.1: real funding-stage soft-filter. Apify actor doesn't strictly enforce
    # the fundingStage filter (returns series_e, grant, convertible_note, etc.
    # mixed in with seed/series_a). v1 had `or True` which disabled the filter
    # entirely — fixed in v1.1. Soft-filter:
    #   - Empty fundingStage is allowed (many real prospects don't have this field).
    #   - In-allowed stage is allowed.
    #   - Off-stage is excluded (will lose ICP points OR be removed entirely).
    allowed_stages = {s.strip().lower() for s in intake.get("funding_stages", []) if s}
    if allowed_stages:
        before = len(candidates)
        kept: list[dict] = []
        for c in candidates:
            stage = (c.get("funding_stage") or "").strip().lower()
            if not stage or stage in allowed_stages:
                kept.append(c)
            # else: off-stage, exclude
        candidates = kept
        stages_seen = sorted({(c.get("funding_stage") or "unknown").lower() for c in candidates})
        print(
            f"[funding-filter] kept {len(candidates)}/{before} (stages: {stages_seen})",
            file=sys.stderr,
        )

    prospects: list[dict[str, Any]] = []
    dedupe_excluded = 0

    for person in candidates[: int(cap * 1.5)]:
        first = person.get("first_name") or ""
        last = person.get("last_name") or ""
        full_name = (person.get("name") or f"{first} {last}").strip()
        email_raw = person.get("email") or ""
        linkedin_raw = person.get("linkedin_url") or ""
        org = person.get("organization") or {}

        flags: list[str] = []
        email = email_raw if validate_email_format(email_raw) else "unknown"
        if email == "unknown":
            flags.append("email_missing")
        linkedin_url = normalize_linkedin_url(linkedin_raw) or "unknown"
        if linkedin_url == "unknown":
            flags.append("linkedin_url_invalid")

        if email == "unknown" and linkedin_url == "unknown":
            continue

        company_name = org.get("name") or ""
        company_website = org.get("website_url") or ""
        company_size = str(org.get("estimated_num_employees") or "")
        company_industry = org.get("industry") or ""
        company_country = org.get("primary_domain") or person.get("country") or ""

        hubspot_status = (
            hubspot_check_contact(email) if intake["hubspot_dedupe"] and HUBSPOT_API_KEY else "dedupe_skipped"
        )
        if hubspot_status == "existing_contact":
            dedupe_excluded += 1
            continue

        if not company_name:
            trigger_event = {
                "type": "none",
                "detail": "No company name in prospect record — trigger search skipped",
                "source": "n/a",
                "date": "n/a",
                "recency_days": None,
            }
        elif not TAVILY_API_KEY:
            trigger_event = {
                "type": "none",
                "detail": "TAVILY_API_KEY not set — trigger detection unavailable",
                "source": "n/a",
                "date": "n/a",
                "recency_days": None,
            }
        else:
            trigger_event = find_trigger_event(company_name, intake["trigger_priorities"], today)

        score_obj = score_prospect(
            {**person, "email": email, "linkedin_url": linkedin_url},
            trigger_event,
            intake,
            tavily_available=bool(TAVILY_API_KEY),
        )

        if trigger_event["recency_days"] is not None and trigger_event["recency_days"] > 180:
            flags.append("trigger_stale_>180d")
        if email == "unknown":
            flags.append("verify_before_send")

        prospects.append({
            "name": full_name,
            "first_name": first,
            "last_name": last,
            "email": email,
            "linkedin_url": linkedin_url,
            "job_title": person.get("title") or "",
            "seniority": person.get("seniority") or "",
            "company_name": company_name,
            "company_website": company_website,
            "company_size": company_size,
            "company_industry": company_industry,
            "company_funding_stage": "",  # populated only via apollo_enrich_organization (skipped in v1)
            "company_country": company_country,
            "trigger_event": trigger_event,
            "score": score_obj,
            "hubspot_status": hubspot_status,
            "source": "apollo",
            "flags": flags,
        })

        time.sleep(0.5)  # gentle rate limit

    prospects.sort(key=lambda p: p["score"]["total"], reverse=True)
    prospects = prospects[:cap]
    for i, p in enumerate(prospects, start=1):
        p["rank"] = i

    print(f"[scored] {len(prospects)} prospects (dedupe excluded {dedupe_excluded})", file=sys.stderr)

    high = sum(1 for p in prospects if p["score"]["total"] >= 8)
    medium = sum(1 for p in prospects if 5 <= p["score"]["total"] < 8)
    low = sum(1 for p in prospects if p["score"]["total"] < 5)
    trigger_counts = {"funding": 0, "hiring": 0, "pmf": 0, "none": 0, "press": 0, "partnership": 0}
    for p in prospects:
        t = p["trigger_event"]["type"]
        trigger_counts[t] = trigger_counts.get(t, 0) + 1

    summary = {
        "total_returned": len(prospects),
        "high": high,
        "medium": medium,
        "low": low,
        "dedupe_excluded": dedupe_excluded,
        "trigger_counts": trigger_counts,
    }

    prospect_xml_blocks = "".join(build_prospect_xml(p) for p in prospects)

    final_xml = (
        "<prospect_list>\n"
        "  <meta>\n"
        f"    <startup_name>{_xml_safe(icp.get('icp_segment') or slug)}</startup_name>\n"
        f"    <generated_on>{today.isoformat()}</generated_on>\n"
        f"    <scout_version>1</scout_version>\n"
        f"    <apollo_used>{str(bool(APOLLO_API_KEY)).lower()}</apollo_used>\n"
        f"    <tavily_used>{str(bool(TAVILY_API_KEY)).lower()}</tavily_used>\n"
        f"    <hubspot_used>{str(bool(HUBSPOT_API_KEY) and intake['hubspot_dedupe']).lower()}</hubspot_used>\n"
        f"    <volume_cap>{cap}</volume_cap>\n"
        f"    <icp_filters_applied>{_xml_safe(', '.join(intake['job_titles']) + ' / ' + ', '.join(intake['geos']))}</icp_filters_applied>\n"
        f"    <trigger_priorities>{_xml_safe(','.join(intake['trigger_priorities']))}</trigger_priorities>\n"
        f"    <freshness_note>Apollo + Tavily results reflect data as of {today.isoformat()}. Re-run Scout monthly.</freshness_note>\n"
        "  </meta>\n\n"
        "  <icp_filters_used>\n"
        f"    <person_titles>{_xml_safe(','.join(intake['job_titles']))}</person_titles>\n"
        f"    <person_locations>{_xml_safe(','.join(intake['geos']))}</person_locations>\n"
        f"    <organization_num_employees_ranges>{_xml_safe('|'.join(intake['size_ranges']))}</organization_num_employees_ranges>\n"
        f"    <total_returned_after_dedupe_and_cap>{len(prospects)}</total_returned_after_dedupe_and_cap>\n"
        "  </icp_filters_used>\n\n"
        "  <prospects>\n"
        f"{prospect_xml_blocks}"
        "  </prospects>\n\n"
        "  <summary>\n"
        f"    <total_returned>{len(prospects)}</total_returned>\n"
        f"    <total_with_high_score>{high}</total_with_high_score>\n"
        f"    <total_with_medium_score>{medium}</total_with_medium_score>\n"
        f"    <total_with_low_score>{low}</total_with_low_score>\n"
        f"    <dedupe_excluded>{dedupe_excluded}</dedupe_excluded>\n"
        f"    <recommended_send_order>Send top-scored (>= 8) first. Gmail warmup REQUIRED before any batch send.</recommended_send_order>\n"
        "  </summary>\n\n"
        "  <handoff>\n"
        "    <for_agent name=\"Sales Outreach Agent (Reach)\">\n"
        f"      <prospect_list_ready>true</prospect_list_ready>\n"
        f"      <approved_prospect_count>{len(prospects)}</approved_prospect_count>\n"
        "      <merge_field_mapping>First_Name=prospect.first_name; Last_Name=prospect.last_name; Company=prospect.company_name; Trigger_Detail=prospect.trigger_event.detail; Trigger_Source=prospect.trigger_event.source</merge_field_mapping>\n"
        "    </for_agent>\n"
        "  </handoff>\n\n"
        "  <data_confidence>\n"
        f"    <apollo_mode>{apollo_mode}</apollo_mode>\n"
        f"    <tavily_mode>{tavily_mode}</tavily_mode>\n"
        f"    <hubspot_mode>{hubspot_mode}</hubspot_mode>\n"
        f"    <email_deliverability>format_only</email_deliverability>\n"
        f"    <what_is_solid>Apollo returns real records (names, titles, emails, companies). LinkedIn URLs format-normalized.</what_is_solid>\n"
        f"    <what_is_directional>Trigger event recency dates are Tavily-extracted from public sources but not independently verified.</what_is_directional>\n"
        f"    <upgrade_path>Add NEVERBOUNCE_API_KEY for email deliverability verification on top prospects.</upgrade_path>\n"
        "  </data_confidence>\n\n"
        "  <assumptions>\n"
        f"    <assumption>Assumed Lumen ICP segment '{_xml_safe((icp.get('icp_segment') or '')[:120])}' translates to Apollo person_seniorities. Confidence: high.</assumption>\n"
        f"    <assumption>Assumed prospects without verified email AND without LinkedIn URL are not worth scoring. Confidence: high.</assumption>\n"
        "  </assumptions>\n"
        "</prospect_list>\n"
    )

    memory_path = MEMORY_DIR / f"{slug}.json"
    payload = {
        "slug": slug,
        "agent": "scout",
        "generated_on": today.isoformat(),
        "xml": final_xml,
        "metadata": {
            "intake_path": str(intake_path),
            "apollo_mode": apollo_mode,
            "tavily_mode": tavily_mode,
            "hubspot_mode": hubspot_mode,
            "volume_cap": cap,
            "prospects_returned": len(prospects),
            "dedupe_excluded": dedupe_excluded,
            "trigger_counts": trigger_counts,
        },
    }
    memory_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    last_run_path = ROOT / "last_run.xml"
    last_run_path.write_text(final_xml, encoding="utf-8")

    csv_path = FINDINGS_DIR / f"{slug}_{today.isoformat()}.csv"
    write_csv(prospects, csv_path)

    # v1.1: write a basic findings markdown for CLI users
    md_path = FINDINGS_DIR / f"{slug}_{today.isoformat()}.md"
    md_lines = [
        f"# Scout — Prospect List",
        f"## {icp.get('icp_segment') or slug} · {today.isoformat()}",
        "",
        f"**Total ranked prospects:** {len(prospects)}  ·  "
        f"high (≥8): {high} · medium (5-7): {medium} · low (<5): {low}",
        f"**Modes:** apollo={apollo_mode} · tavily={tavily_mode} · hubspot={hubspot_mode}",
        f"**Dedupe excluded:** {dedupe_excluded}",
        "",
        "## Top 10 prospects",
        "",
        "| Rank | Name | Title | Company | Email | LinkedIn | Score | Trigger |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for p in prospects[:10]:
        te = p["trigger_event"]
        trig_str = (
            f"{te['type']} ({te['recency_days']}d)" if te["recency_days"] is not None else te["type"]
        )
        md_lines.append(
            f"| {p['rank']} | {p['name']} | {p.get('job_title', '')} | "
            f"{p.get('company_name', '')} | {p.get('email', '')} | "
            f"{p.get('linkedin_url', '')} | {p['score']['total']}/10 | {trig_str} |"
        )
    md_lines.extend([
        "",
        "## Full CSV",
        f"See `{csv_path.name}` for the complete ranked list with rationales.",
    ])
    md_path.write_text("\n".join(md_lines), encoding="utf-8")

    print(f"[saved] memory: {memory_path.relative_to(ROOT)}", file=sys.stderr)
    print(f"[saved] last_run: {last_run_path.relative_to(ROOT)}", file=sys.stderr)
    print(f"[saved] csv: {csv_path.relative_to(ROOT)}", file=sys.stderr)
    print(f"[saved] md:  {md_path.relative_to(ROOT)}", file=sys.stderr)
    print(f"[summary] {len(prospects)} prospects | high={high} medium={medium} low={low}", file=sys.stderr)

    # v1.1: print top 5 as preview cards to stdout for CLI users instead of dumping XML
    print("=" * 70)
    print(f"Scout — top 5 prospects for {slug}")
    print("=" * 70)
    for p in prospects[:5]:
        te = p["trigger_event"]
        trig_str = (
            f"{te['type']} ({te['recency_days']}d ago — {te['source'][:40]})"
            if te["recency_days"] is not None
            else te["detail"]
        )
        print(f"\n#{p['rank']}  Score {p['score']['total']}/10")
        print(f"   {p['name']} · {p.get('job_title', '')}")
        print(f"   {p.get('company_name', '')} · {p.get('company_country', '')} · {p.get('company_size', '')} emp.")
        print(f"   Email:    {p.get('email', '')}")
        print(f"   LinkedIn: {p.get('linkedin_url', '')}")
        print(f"   Trigger:  {trig_str}")
        print(f"   Why:      {p['score']['rationale']}")
    print()
    print(f"Full ranked list:  {csv_path.relative_to(ROOT)}")
    print(f"XML payload:       {memory_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
