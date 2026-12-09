#!/usr/bin/env python3
"""
agent.py — Atelier (Design System Agent) Python entrypoint.

Per AGENT_SPEC.md. Same pattern as sibling agents:
  - Load .env (OPENROUTER_API_KEY, TAVILY_API_KEY, OPENROUTER_MODEL)
  - Read --intake markdown
  - Read system_prompt.xml + concatenate frameworks/*.md
  - Load upstream agents' memory/*.json (Lumen, Scribe, Signal required; Buzz, Spark, Reach optional)
  - Call OpenRouter with retry-with-backoff
  - strip_code_fences() the response
  - validate_atelier_output() per AGENT_SPEC quality gates
  - Save last_run.xml + memory/{slug}.json

USAGE:
    python agent.py --intake examples/{slug}_design_intake.md
"""

import argparse
import json
import os
import random
import re
import sys
import time
from pathlib import Path
from xml.etree import ElementTree as ET

try:
    from dotenv import load_dotenv
except ImportError:
    sys.exit("Run: pip install -r requirements.txt")

try:
    from openai import OpenAI
except ImportError:
    sys.exit("Run: pip install -r requirements.txt")


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

HERE = Path(__file__).parent.resolve()
KAAM = HERE.parent

# Upstream agent memory paths
UPSTREAM = {
    "lumen":  KAAM / "brand_strategy_agent_starter" / "memory",
    "scribe": KAAM / "website_copy_agent_starter"   / "memory",
    "signal": KAAM / "seo_content_agent_starter"    / "memory",
    "buzz":   KAAM / "social_media_agent_starter"   / "memory",
    "spark":  KAAM / "ad_creative_agent_starter"    / "memory",
    "reach":  KAAM / "sales_outreach_agent_starter" / "memory",
}
REQUIRED_UPSTREAM = ["lumen", "scribe", "signal"]
OPTIONAL_UPSTREAM = ["buzz", "spark", "reach"]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def strip_code_fences(text):
    """Remove ```xml ... ``` wrappers if the model added them despite instructions."""
    text = re.sub(r"^\s*```(?:xml)?\s*\n?", "", text)
    text = re.sub(r"\n?```\s*$", "", text)
    return text.strip()


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def load_frameworks():
    """Concatenate all framework .md files for the LLM context."""
    fwd = HERE / "frameworks"
    if not fwd.exists():
        return ""
    parts = []
    for f in sorted(fwd.glob("*.md")):
        parts.append(f"\n\n=== FRAMEWORK: {f.stem} ===\n\n")
        parts.append(f.read_text(encoding="utf-8"))
    return "".join(parts)


def load_upstream(slug):
    """Load upstream agent JSON memories. Returns dict + missing list."""
    data = {}
    missing = []
    for agent, path in UPSTREAM.items():
        candidate = path / f"{slug}.json"
        if candidate.exists():
            try:
                data[agent] = json.loads(candidate.read_text(encoding="utf-8"))
            except json.JSONDecodeError as e:
                print(f"  WARN: {agent} memory exists but is invalid JSON: {e}")
                missing.append(agent)
        else:
            missing.append(agent)
    missing_required = [m for m in missing if m in REQUIRED_UPSTREAM]
    return data, missing, missing_required


def load_intake(intake_path):
    return Path(intake_path).read_text(encoding="utf-8")


def load_system_prompt():
    return (HERE / "system_prompt.xml").read_text(encoding="utf-8")


def load_output_schema():
    return (HERE / "output_schema.xml").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# OpenRouter call with retry-with-backoff
# ---------------------------------------------------------------------------

def call_openrouter(client, model, system, user, max_retries=3):
    base_delay = 10.0
    last_err = None
    for attempt in range(max_retries):
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                max_tokens=8000,
                temperature=0.5,
            )
            text = resp.choices[0].message.content or ""
            usage = resp.usage
            return text, usage
        except Exception as e:
            last_err = e
            kind = type(e).__name__
            # 429 / rate limit / overload → backoff
            if "429" in str(e) or "rate" in str(e).lower() or "overload" in str(e).lower():
                delay = base_delay * (2 ** attempt) * random.uniform(0.8, 1.2)
                print(f"  Retry {attempt+1}/{max_retries} after {delay:.1f}s ({kind}): {str(e)[:120]}")
                time.sleep(delay)
                continue
            # Other errors: bail immediately
            raise
    raise RuntimeError(f"OpenRouter exhausted {max_retries} retries. Last error: {last_err}")


# ---------------------------------------------------------------------------
# Output validation
# ---------------------------------------------------------------------------

REQUIRED_SECTIONS = [
    "meta", "design_philosophy", "color_palette", "typography_scale",
    "spacing_system", "component_library", "layout_grid", "exemplar_pages",
    "accessibility_notes", "dev_handoff", "assumptions",
]

COMPONENT_STATES = ["default", "hover", "active", "disabled", "focus"]


def validate_atelier_output(xml_text):
    """Return list of issues found. Empty = pass."""
    issues = []

    # 1. XML well-formed
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        issues.append(f"XML parse error: {e}")
        return issues  # Can't continue validation without parseable tree

    # 2. All required top-level sections present
    for sec in REQUIRED_SECTIONS:
        if root.find(sec) is None:
            issues.append(f"Missing required section: <{sec}>")

    # 3. Every component has all 5 states
    comp_lib = root.find("component_library")
    if comp_lib is not None:
        for comp in comp_lib.findall("component"):
            name = comp.get("name", "<unnamed>")
            states_el = comp.find("states")
            if states_el is None:
                issues.append(f"Component <{name}> missing <states> block")
                continue
            for state in COMPONENT_STATES:
                if states_el.find(state) is None or not (states_el.find(state).text or "").strip():
                    issues.append(f"Component <{name}> missing state: {state}")

    # 4. Tailwind config sample non-empty
    handoff = root.find("dev_handoff")
    if handoff is not None:
        tw = handoff.find("tailwind_config_sample")
        if tw is None or not (tw.text or "").strip() or len(tw.text) < 200:
            issues.append("dev_handoff.tailwind_config_sample is missing or too short")
        elif "theme.extend" not in (tw.text or ""):
            issues.append("dev_handoff.tailwind_config_sample missing 'theme.extend' — likely incomplete")

    # 5. Banned AI-slop check (purple-to-blue without justification)
    palette = root.find("color_palette")
    if palette is not None:
        primary = palette.find("primary")
        accent = palette.find("accent")
        if primary is not None and accent is not None:
            phex = (primary.find("hex").text or "").lower() if primary.find("hex") is not None else ""
            ahex = (accent.find("hex").text or "").lower() if accent.find("hex") is not None else ""
            # Crude purple-blue detection
            def is_purpleblue(hex_str):
                if not hex_str.startswith("#") or len(hex_str) != 7:
                    return False
                try:
                    r, g, b = int(hex_str[1:3], 16), int(hex_str[3:5], 16), int(hex_str[5:7], 16)
                    # Purple/blue: B > R and B > G with R+G ratio low
                    return b > 150 and r < 120 and g < 120
                except ValueError:
                    return False
            philosophy = root.find("design_philosophy")
            wtin = (philosophy.find("what_this_is_not").text or "") if philosophy is not None and philosophy.find("what_this_is_not") is not None else ""
            if is_purpleblue(phex) and is_purpleblue(ahex) and "gradient" not in wtin.lower():
                issues.append("Both primary and accent are purple/blue without addressing AI-default gradient in what_this_is_not")

    return issues


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    p = argparse.ArgumentParser(description="Atelier — Design System Agent")
    p.add_argument("--intake", required=True, help="Path to intake markdown file")
    p.add_argument("--model", default=None, help="OpenRouter model override")
    p.add_argument("--no-tavily", action="store_true", help="Skip tavily reference site analysis")
    p.add_argument("--debug", action="store_true")
    args = p.parse_args()

    load_dotenv(HERE / ".env")
    load_dotenv(HERE.parent / ".env")  # shared repo-root fallback; per-agent .env wins
    openrouter_key = os.environ.get("OPENROUTER_API_KEY")
    if not openrouter_key:
        sys.exit("ERROR: OPENROUTER_API_KEY not set. Copy .env.example to .env and fill in.")

    model = args.model or os.environ.get("OPENROUTER_MODEL", "openai/gpt-oss-120b:free")
    print(f"\n=== Atelier — Design System Agent ===")
    print(f"Model: {model}")
    print(f"Intake: {args.intake}")

    intake = load_intake(args.intake)

    # Extract slug from intake filename: examples/{slug}_design_intake.md
    intake_name = Path(args.intake).stem
    slug = intake_name.replace("_design_intake", "").replace("-intake", "")
    print(f"Slug: {slug}")

    # Load upstream
    upstream, missing, missing_required = load_upstream(slug)
    if missing_required:
        sys.exit(f"ERROR: Required upstream agents missing: {missing_required}. Run Lumen + Scribe + Signal first.")
    if missing:
        print(f"  Optional upstream missing (proceeding): {missing}")

    upstream_summary = "\n\n".join([
        f"=== UPSTREAM: {a.upper()} ===\n{json.dumps(d, indent=2, ensure_ascii=False)[:8000]}"
        for a, d in upstream.items()
    ])

    # Compose LLM call
    system = load_system_prompt()
    schema = load_output_schema()
    frameworks = load_frameworks()

    user_msg = (
        "Below is the context for this Atelier run. Produce well-formed XML matching the schema. "
        "No markdown fences. No prose before or after. JUST the XML.\n\n"
        f"{frameworks}\n\n"
        f"=== INTAKE ===\n{intake}\n\n"
        f"{upstream_summary}\n\n"
        f"=== OUTPUT SCHEMA (produce XML matching this exactly) ===\n{schema}\n"
    )

    if args.debug:
        print(f"\n[debug] system prompt: {len(system)} chars")
        print(f"[debug] user msg: {len(user_msg)} chars")
        print(f"[debug] upstream agents loaded: {list(upstream.keys())}")

    client = OpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=openrouter_key,
    )

    print(f"\nCalling OpenRouter ({model})...")
    start = time.time()
    try:
        raw, usage = call_openrouter(client, model, system, user_msg)
    except Exception as e:
        sys.exit(f"ERROR: LLM call failed: {e}")
    elapsed = time.time() - start
    print(f"  Done in {elapsed:.1f}s. tokens in/out: {getattr(usage, 'prompt_tokens', '?')}/{getattr(usage, 'completion_tokens', '?')}")

    xml_text = strip_code_fences(raw)

    # Validate
    issues = validate_atelier_output(xml_text)
    if issues:
        print("\n⚠️  Validation issues:")
        for i in issues:
            print(f"  - {i}")
        print("\nWriting partial output to memory/{slug}_partial.json for inspection.")
        partial_path = HERE / "memory" / f"{slug}_partial.json"
        partial_path.parent.mkdir(exist_ok=True)
        partial_path.write_text(json.dumps({
            "slug": slug, "model": model, "issues": issues,
            "xml_raw": xml_text[:50000],
        }, indent=2), encoding="utf-8")
        # Still write last_run.xml so Claude Code can inspect
        (HERE / "last_run.xml").write_text(xml_text, encoding="utf-8")
        sys.exit(1)

    # Save outputs
    (HERE / "last_run.xml").write_text(xml_text, encoding="utf-8")

    memory_path = HERE / "memory" / f"{slug}.json"
    memory_path.parent.mkdir(exist_ok=True)
    memory_path.write_text(json.dumps({
        "slug": slug,
        "model": model,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "elapsed_seconds": round(elapsed, 1),
        "tokens_in": getattr(usage, "prompt_tokens", 0),
        "tokens_out": getattr(usage, "completion_tokens", 0),
        "intake_path": str(args.intake),
        "upstream_used": list(upstream.keys()),
        "upstream_missing": missing,
        "xml": xml_text,
    }, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"\n✓ Saved last_run.xml ({len(xml_text)} chars)")
    print(f"✓ Saved memory/{slug}.json")
    print(f"\nNext: Claude Code will render the XML into findings/{slug}_{time.strftime('%Y-%m-%d')}.md "
          f"and upload to Notion + Slack per PROTOCOL.md Rules 2/3/5.")


if __name__ == "__main__":
    main()
