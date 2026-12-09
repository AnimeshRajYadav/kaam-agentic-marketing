"""
Main - Marketing Orchestrator Agent (Sub-agent #7, the Team Lead)

Different from every prior agent in this system. orchestrator.py is a meta-agent
that does three jobs:
  (A) Manages the shared task registry + message bus (../shared/*.json)
  (B) Spawns and monitors sub-agent runs (subprocess.run on agent.py scripts)
  (C) Runs its own LLM loop to generate the master campaign brief

CRITICAL: it does NOT import sub-agents as Python modules. Every sub-agent runs
as a separate subprocess with its own cwd, env, and Python process. This keeps
the agents loosely coupled and survives a crash in one agent without taking the
whole team down.

PATH RESOLUTION: all paths resolve relative to this file's own folder
(`ROOT = Path(__file__).parent.resolve()`), NOT the cwd at invocation time.
That makes the orchestrator runnable from anywhere on disk.

Modes (--mode flag):
  full   - run all 6 agents in dependency order, then conflict detection + brief
  status - print task registry status for the startup. No agent runs.
  audit  - conflict detection + master brief from existing outputs only. No runs.
  brief  - generate the master brief from existing outputs only. No conflict
           detection, no runs.
  chain  - run a specific subset of agents: --agents lumen,scribe,signal

Usage:
    python -X utf8 orchestrator.py --startup <slug> --mode <mode> [--agents a,b,c]
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:
    pass

# ---------------------------------------------------------------------------
# Path resolution - relative to THIS file, never cwd. Tested carefully.
# ---------------------------------------------------------------------------

ROOT = Path(__file__).parent.resolve()
SHARED_DIR = (ROOT.parent / "shared").resolve()
TASK_REGISTRY_PATH = SHARED_DIR / "task_registry.json"
MESSAGE_BUS_PATH = SHARED_DIR / "message_bus.json"
AGENT_REGISTRY_PATH = SHARED_DIR / "agent_registry.json"
FINDINGS_DIR = ROOT / "findings"
LAST_RUN_PATH = ROOT / "last_run_registry.json"

load_dotenv(ROOT / ".env", override=False)
# Shared fallback: one .env at the repo root serves every agent (per-agent .env wins).
load_dotenv(ROOT.parent / ".env", override=False)


# ---------------------------------------------------------------------------
# Static registry + dependency graph
# ---------------------------------------------------------------------------

AGENT_REGISTRY: dict[str, Any] = {
    "agents": {
        "lumen": {
            "folder": "../brand_strategy_agent_starter",
            "script": "agent.py",
            "trigger": "lets use lumen",
            "intake_suffix": "intake",
            "status": "active",
        },
        "scribe": {
            "folder": "../website_copy_agent_starter",
            "script": "agent.py",
            "trigger": "lets use scribe",
            "intake_suffix": "copy_intake",
            "status": "active",
        },
        "signal": {
            "folder": "../seo_content_agent_starter",
            "script": "agent.py",
            "trigger": "lets use signal",
            "intake_suffix": "seo_intake",
            "status": "active",
        },
        "buzz": {
            "folder": "../social_media_agent_starter",
            "script": "agent.py",
            "trigger": "lets use buzz",
            "intake_suffix": "social_intake",
            "status": "active",
        },
        "spark": {
            "folder": "../ad_creative_agent_starter",
            "script": "agent.py",
            "trigger": "lets use spark",
            "intake_suffix": "ads_intake",
            "status": "active",
        },
        "reach": {
            "folder": "../sales_outreach_agent_starter",
            "script": "agent.py",
            "trigger": "lets use reach",
            "intake_suffix": "outreach_intake",
            "status": "active",
        },
    }
}

DEPENDENCY_GRAPH: dict[str, list[str]] = {
    "lumen": [],
    "scribe": ["lumen"],
    "signal": ["lumen"],
    "buzz": ["lumen", "signal"],
    "spark": ["lumen", "scribe"],
    "reach": ["lumen"],
}

EXECUTION_ORDER: list[str] = ["lumen", "scribe", "signal", "buzz", "spark", "reach"]

# Maps the human-readable agent names in upstream <handoff for_agent="..."> XML
# blocks back to codenames so the message bus uses consistent identifiers.
HANDOFF_NAME_TO_CODENAME: dict[str, str] = {
    "SEO & Content Strategy Agent": "signal",
    "Social Media Content Agent": "buzz",
    "Ad Creative & Performance Agent": "spark",
    "Website Copy Agent (Scribe)": "scribe",
    "Website Copy Agent": "scribe",
    "Sales Outreach Agent": "reach",
}

FALLBACK_MODELS = [
    os.getenv("OPENROUTER_MODEL", "openai/gpt-oss-120b:free"),
    "meta-llama/llama-4-maverick:free",
    "google/gemma-3-27b-it:free",
    "mistralai/mistral-7b-instruct:free",
]
_seen: set[str] = set()
FALLBACK_MODELS = [m for m in FALLBACK_MODELS if not (m in _seen or _seen.add(m))]


# ---------------------------------------------------------------------------
# Path helpers - ALL paths derived from ROOT, NEVER from cwd
# ---------------------------------------------------------------------------


def _agent_folder(agent: str) -> Path:
    """Resolve an agent's folder to an absolute path.

    AGENT_REGISTRY stores relative paths (so the JSON snapshot is portable)
    but every actual filesystem op goes through here to get an absolute path.
    """
    rel = AGENT_REGISTRY["agents"][agent]["folder"]
    return (ROOT / rel).resolve()


def _agent_memory_path(slug: str, agent: str) -> Path:
    return _agent_folder(agent) / "memory" / f"{slug}.json"


def _agent_intake_path(slug: str, agent: str) -> Path:
    suffix = AGENT_REGISTRY["agents"][agent]["intake_suffix"]
    return _agent_folder(agent) / "examples" / f"{slug}_{suffix}.md"


# ---------------------------------------------------------------------------
# strip_code_fences (inherited pattern)
# ---------------------------------------------------------------------------


def strip_code_fences(text: str) -> str:
    """Strip optional ```xml / ``` markdown fences before save."""
    t = (text or "").strip()
    if t.startswith("```"):
        first_nl = t.find("\n")
        if first_nl != -1:
            t = t[first_nl + 1 :]
    if t.endswith("```"):
        t = t[: t.rfind("```")].rstrip()
    return t.strip()


# ---------------------------------------------------------------------------
# Shared infrastructure initialization
# ---------------------------------------------------------------------------


def init_shared_infra() -> None:
    """Create ../shared/ and initialize all 3 JSON files if they don't exist.

    Safe to call multiple times - never overwrites existing files.
    """
    SHARED_DIR.mkdir(parents=True, exist_ok=True)

    if not TASK_REGISTRY_PATH.exists():
        with open(TASK_REGISTRY_PATH, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "registry_version": "1.0",
                    "last_updated": datetime.datetime.now().isoformat(),
                    "startups": {},
                },
                f,
                indent=2,
            )

    if not MESSAGE_BUS_PATH.exists():
        with open(MESSAGE_BUS_PATH, "w", encoding="utf-8") as f:
            json.dump({"bus_version": "1.0", "messages": []}, f, indent=2)

    if not AGENT_REGISTRY_PATH.exists():
        with open(AGENT_REGISTRY_PATH, "w", encoding="utf-8") as f:
            json.dump(AGENT_REGISTRY, f, indent=2)

    print(f"[ok] Shared infrastructure initialized at {SHARED_DIR}")


# ---------------------------------------------------------------------------
# Task registry management - all reads/writes go through these helpers
# ---------------------------------------------------------------------------


def load_registry() -> dict[str, Any]:
    with open(TASK_REGISTRY_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_registry(registry: dict[str, Any]) -> None:
    registry["last_updated"] = datetime.datetime.now().isoformat()
    with open(TASK_REGISTRY_PATH, "w", encoding="utf-8") as f:
        json.dump(registry, f, indent=2, ensure_ascii=False)


def create_task_plan(slug: str, agents_to_run: list[str]) -> list[dict[str, Any]]:
    """Append queued tasks to the registry for this startup + agent list."""
    registry = load_registry()
    if slug not in registry["startups"]:
        registry["startups"][slug] = {
            "tasks": [],
            "last_run": None,
            "master_brief_path": None,
        }

    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    tasks: list[dict[str, Any]] = []
    for agent in agents_to_run:
        task = {
            "task_id": f"{slug}_{agent}_{timestamp}",
            "agent": agent,
            "status": "queued",
            "depends_on": [
                f"{slug}_{dep}_{timestamp}"
                for dep in DEPENDENCY_GRAPH.get(agent, [])
            ],
            "assigned_at": datetime.datetime.now().isoformat(),
            "started_at": None,
            "completed_at": None,
            "output_path": f"../{AGENT_REGISTRY['agents'][agent]['folder'].lstrip('./')}/memory/{slug}.json",
            "error": None,
            "summary": None,
        }
        tasks.append(task)
        registry["startups"][slug]["tasks"].append(task)

    save_registry(registry)
    return tasks


def update_task_status(
    slug: str,
    agent: str,
    status: str,
    summary: str | None = None,
    error: str | None = None,
) -> None:
    """Find the most recent queued/in_progress task for this agent and update it."""
    registry = load_registry()
    startup_data = registry["startups"].get(slug)
    if not startup_data:
        return  # No such startup - silently no-op
    for task in reversed(startup_data["tasks"]):
        if task["agent"] == agent and task["status"] in ("queued", "in_progress"):
            task["status"] = status
            if status == "in_progress":
                task["started_at"] = datetime.datetime.now().isoformat()
            elif status in ("completed", "failed", "skipped", "blocked"):
                task["completed_at"] = datetime.datetime.now().isoformat()
            if summary is not None:
                task["summary"] = summary
            if error is not None:
                task["error"] = error
            break
    save_registry(registry)


def check_agent_output_exists(slug: str, agent: str) -> bool:
    """Whether an agent has produced a memory output for this startup.

    Resolves the memory path via ROOT, not cwd. This is the single most
    important place to get path handling right - test it.
    """
    return _agent_memory_path(slug, agent).exists()


def get_agent_output_age_days(slug: str, agent: str) -> int | None:
    """How many days ago the agent's memory file was last modified."""
    path = _agent_memory_path(slug, agent)
    if not path.exists():
        return None
    try:
        mtime = path.stat().st_mtime
        age_seconds = datetime.datetime.now().timestamp() - mtime
        return int(age_seconds / 86400)
    except OSError:
        return None


# ---------------------------------------------------------------------------
# Message bus management
# ---------------------------------------------------------------------------


def post_message(
    from_agent: str,
    to_agent: str,
    msg_type: str,
    content: str,
    payload: dict[str, Any] | None = None,
) -> None:
    if not MESSAGE_BUS_PATH.exists():
        # Defensive - shouldn't happen since init_shared_infra creates it
        init_shared_infra()
    with open(MESSAGE_BUS_PATH, "r", encoding="utf-8") as f:
        bus = json.load(f)
    bus["messages"].append(
        {
            "message_id": str(uuid.uuid4()),
            "from": from_agent,
            "to": to_agent,
            "type": msg_type,
            "content": content,
            "payload": payload or {},
            "timestamp": datetime.datetime.now().isoformat(),
            "read": False,
        }
    )
    with open(MESSAGE_BUS_PATH, "w", encoding="utf-8") as f:
        json.dump(bus, f, indent=2, ensure_ascii=False)


def read_messages_for(agent: str) -> list[dict[str, Any]]:
    if not MESSAGE_BUS_PATH.exists():
        return []
    with open(MESSAGE_BUS_PATH, "r", encoding="utf-8") as f:
        bus = json.load(f)
    return [
        m for m in bus.get("messages", [])
        if m["to"] in (agent, "all") and not m.get("read", False)
    ]


def mark_messages_read(agent: str) -> None:
    if not MESSAGE_BUS_PATH.exists():
        return
    with open(MESSAGE_BUS_PATH, "r", encoding="utf-8") as f:
        bus = json.load(f)
    for m in bus.get("messages", []):
        if m["to"] in (agent, "all"):
            m["read"] = True
    with open(MESSAGE_BUS_PATH, "w", encoding="utf-8") as f:
        json.dump(bus, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Agent runner - subprocess only, never import sub-agents as Python modules
# ---------------------------------------------------------------------------


def _post_handoff_message(slug: str, agent: str) -> None:
    """Parse the completed agent's XML for <for_agent name="..."> handoff blocks
    and post each to the message bus addressed to the next agent's codename.
    """
    memory_path = _agent_memory_path(slug, agent)
    if not memory_path.exists():
        return
    try:
        with open(memory_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return
    xml = (
        data.get("xml")
        or data.get("brand_strategy_xml")
        or ""
    )
    if not xml:
        return
    handoff_blocks = re.findall(
        r'<for_agent\s+name="([^"]+)">(.*?)</for_agent>',
        xml,
        re.DOTALL,
    )
    for raw_name, handoff_content in handoff_blocks:
        next_codename = HANDOFF_NAME_TO_CODENAME.get(
            raw_name.strip(),
            raw_name.strip().lower(),
        )
        post_message(
            from_agent=agent,
            to_agent=next_codename,
            msg_type="handoff",
            content=f"Handoff from {agent}: {handoff_content.strip()[:500]}",
            payload={"slug": slug, "full_handoff": handoff_content.strip()},
        )


def run_agent(slug: str, agent: str) -> bool:
    """Spawn a sub-agent as a subprocess. Returns True on success.

    Pre-conditions checked:
    - Agent script exists at the expected path
    - Intake file exists in the agent's examples/ folder

    Post-conditions on success:
    - Task status flipped to 'completed' in registry
    - Handoff messages posted to bus
    """
    agent_folder = _agent_folder(agent)
    script_path = agent_folder / AGENT_REGISTRY["agents"][agent]["script"]
    intake_path = _agent_intake_path(slug, agent)

    if not script_path.exists():
        print(f"  [!] {agent}: script not found at {script_path}")
        update_task_status(slug, agent, "failed", error="script_not_found")
        return False

    if not intake_path.exists():
        print(f"  [!] {agent}: intake file not found at {intake_path}")
        print(f"      Run 'lets use {agent}' in Claude Code to create the intake.")
        update_task_status(slug, agent, "failed", error="intake_file_missing")
        return False

    update_task_status(slug, agent, "in_progress")
    post_message(
        "main",
        agent,
        "task_assignment",
        f"Activated for startup: {slug}. Read your unread messages in the bus "
        "for context from upstream agents.",
        {"slug": slug, "intake_path": str(intake_path)},
    )

    print(f"\n[>>] Starting {agent.capitalize()}...")

    try:
        result = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(script_path),
                "--intake",
                str(intake_path),
            ],
            cwd=str(agent_folder),
            capture_output=False,
            timeout=300,
            check=False,
        )
        if result.returncode == 0:
            memory_path = _agent_memory_path(slug, agent)
            summary = (
                f"Output saved to {memory_path.name}"
                if memory_path.exists()
                else "Completed (output path not confirmed)"
            )
            update_task_status(slug, agent, "completed", summary=summary)
            _post_handoff_message(slug, agent)
            print(f"[ok] {agent.capitalize()} complete.")
            return True
        else:
            update_task_status(
                slug, agent, "failed", error=f"returncode_{result.returncode}"
            )
            print(f"[!!] {agent.capitalize()} failed (exit code {result.returncode}).")
            return False

    except subprocess.TimeoutExpired:
        update_task_status(slug, agent, "failed", error="timeout_5min")
        print(f"[!!] {agent.capitalize()} timed out after 5 minutes.")
        return False
    except Exception as e:  # noqa: BLE001
        update_task_status(slug, agent, "failed", error=f"{type(e).__name__}: {e}")
        print(f"[!!] {agent.capitalize()} error: {e}")
        return False


# ---------------------------------------------------------------------------
# Conflict detection - the unique value Main adds. MUST handle missing outputs
# gracefully without crashing (per AGENT_SPEC §7 verification requirement).
# ---------------------------------------------------------------------------


def _load_agent_output(slug: str, agent: str) -> str | None:
    """Read an agent's XML output. Returns None if not present or unparseable."""
    path = _agent_memory_path(slug, agent)
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    return data.get("xml") or data.get("brand_strategy_xml") or None


def run_conflict_detection(slug: str) -> list[dict[str, Any]]:
    """Cross-agent conflict checker.

    Reads whatever agent outputs exist for this startup, gracefully skips any
    that are missing or unparseable, and returns a list of conflict dicts.
    Never crashes on missing data.

    Conflict types:
    1. Vocabulary - Lumen's dont_words appear in downstream agents' copy
    2. Message mismatch - Scribe's hero shares no language with Spark's hooks
    3. Proof inconsistency - Reach uses proof that Spark flagged as a gap
    """
    conflicts: list[dict[str, Any]] = []

    outputs: dict[str, str] = {}
    for agent in AGENT_REGISTRY["agents"]:
        xml = _load_agent_output(slug, agent)
        if xml is not None:
            outputs[agent] = xml

    if not outputs:
        return conflicts  # Nothing to compare; never crash on empty

    # CONFLICT 1: Vocabulary - Lumen dont_words in downstream agents
    lumen_xml = outputs.get("lumen", "")
    dont_words: list[str] = []
    if lumen_xml:
        dont_words = re.findall(r"<word>(.*?)</word>", lumen_xml)
        if not dont_words:
            dont_block = re.search(
                r"<dont_words>(.*?)</dont_words>", lumen_xml, re.DOTALL
            )
            if dont_block:
                dont_words = [
                    w
                    for w in re.findall(r"\b[A-Za-z][A-Za-z\-]+\b", dont_block.group(1))
                    if len(w) > 2
                ]
    for downstream in ("scribe", "signal", "buzz", "spark", "reach"):
        agent_xml = outputs.get(downstream)
        if not agent_xml:
            continue
        for word in dont_words:
            if not word.strip():
                continue
            # Match whole-word, case-insensitive, allowing internal hyphens
            pattern = r"\b" + re.escape(word.strip()) + r"\b"
            if re.search(pattern, agent_xml, re.IGNORECASE):
                conflicts.append(
                    {
                        "type": "vocabulary",
                        "agent_a": "lumen",
                        "agent_b": downstream,
                        "description": (
                            f"Banned word '{word}' from Lumen's dont_words "
                            f"appears in {downstream}'s output."
                        ),
                        "urgency": "HIGH",
                    }
                )
                break  # One flag per agent pair

    # CONFLICT 2: Message mismatch - Scribe hero vs Spark top hook
    if "scribe" in outputs and "spark" in outputs:
        hero_match = re.search(
            r"<hero>(.*?)</hero>", outputs["scribe"], re.DOTALL
        )
        hook_match = re.search(r"<line>(.*?)</line>", outputs["spark"], re.DOTALL)
        if hero_match and hook_match:
            scribe_hero = hero_match.group(1).strip()
            spark_hook = hook_match.group(1).strip()
            hero_words = {
                w.lower() for w in re.findall(r"\w+", scribe_hero) if len(w) > 4
            }
            hook_words = {
                w.lower() for w in re.findall(r"\w+", spark_hook) if len(w) > 4
            }
            if hero_words and hook_words and len(hero_words & hook_words) == 0:
                conflicts.append(
                    {
                        "type": "message_mismatch",
                        "agent_a": "scribe",
                        "agent_b": "spark",
                        "description": (
                            "Scribe's landing-page hero and Spark's top ad hook "
                            "share no common language - prospects clicking the ad "
                            "may bounce when the landing page promises something "
                            "different."
                        ),
                        "evidence": {
                            "scribe_hero": scribe_hero[:100],
                            "spark_hook": spark_hook[:100],
                        },
                        "urgency": "HIGH",
                    }
                )

    # CONFLICT 3: Proof inconsistency - Reach uses proof Spark flagged as a gap
    if "reach" in outputs and "spark" in outputs:
        spark_gaps = re.findall(
            r"<proof_type_needed>(.*?)</proof_type_needed>",
            outputs["spark"],
            re.DOTALL,
        )
        reach_proof = re.findall(
            r"<proof_used>(.*?)</proof_used>", outputs["reach"], re.DOTALL
        )
        # Heuristic: if Reach has any non-gap, non-empty proof_used AND Spark
        # has flagged gaps, surface a warning to manually verify alignment.
        reach_real_proof = [
            p for p in reach_proof if "PROOF GAP" not in p and "none" not in p.lower()
        ]
        if spark_gaps and reach_real_proof:
            conflicts.append(
                {
                    "type": "proof_inconsistency",
                    "agent_a": "spark",
                    "agent_b": "reach",
                    "description": (
                        "Reach references proof in its sequences while Spark "
                        "still flags proof gaps. Verify Reach's proof is real "
                        "and approved before sending to any prospect."
                    ),
                    "urgency": "MEDIUM",
                }
            )

    return conflicts


# ---------------------------------------------------------------------------
# Master brief generation (LLM call)
# ---------------------------------------------------------------------------


def _load_system_prompt() -> str:
    path = ROOT / "system_prompt.xml"
    if not path.exists():
        return "You are Main, the Marketing Orchestrator Agent."
    return path.read_text(encoding="utf-8")


def _load_output_schema() -> str:
    path = ROOT / "output_schema.xml"
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def _call_llm_with_fallback(messages: list[dict[str, str]], max_tokens: int = 8000):
    """Try each model in FALLBACK_MODELS. Returns the first successful response."""
    try:
        from openai import OpenAI, RateLimitError, APIStatusError
    except ImportError:
        print("[!] openai package not installed - master brief generation skipped.")
        return None

    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        print("[!] OPENROUTER_API_KEY not set - master brief generation skipped.")
        return None

    client = OpenAI(
        api_key=api_key,
        base_url=os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
        default_headers={
            "HTTP-Referer": os.getenv(
                "OPENROUTER_SITE_URL", "https://github.com/local"
            ),
            # ASCII-only header (em-dash crash bug from Scribe build)
            "X-Title": os.getenv(
                "OPENROUTER_APP_TITLE", "Main - Marketing Orchestrator"
            ),
        },
    )

    last_error: Exception | None = None
    for model in FALLBACK_MODELS:
        for attempt in range(3):
            try:
                return client.chat.completions.create(
                    model=model,
                    max_tokens=max_tokens,
                    temperature=0.3,
                    messages=messages,
                )
            except (RateLimitError, APIStatusError) as e:
                status = getattr(e, "status_code", None)
                if status != 429:
                    last_error = e
                    break  # Non-429: try next model
                wait = 2 ** (attempt + 1)
                print(
                    f"  [429] {model} attempt {attempt + 1}/3, retrying in {wait}s...",
                    file=sys.stderr,
                )
                time.sleep(wait)
                last_error = e
            except Exception as e:  # noqa: BLE001
                last_error = e
                break
        print(f"  [fallback] {model} exhausted, trying next...", file=sys.stderr)

    print(f"[!] All models failed: {last_error}", file=sys.stderr)
    return None


def generate_master_brief(slug: str, conflicts: list[dict[str, Any]]) -> str | None:
    """Synthesize all agent outputs into one master_campaign_brief markdown file.

    Truncates each agent's XML to ~3000 chars to keep the prompt within budget.
    Falls back across the 4-model list on 429s.
    """
    all_outputs: dict[str, str] = {}
    for agent in AGENT_REGISTRY["agents"]:
        xml = _load_agent_output(slug, agent)
        if xml:
            all_outputs[agent] = xml[:3000]

    if not all_outputs:
        print(f"[!] No agent outputs found for {slug} - cannot generate brief.")
        return None

    system_prompt = _load_system_prompt()
    schema = _load_output_schema()

    user_message = f"""\
You are Main, the Marketing Orchestrator Agent.

Startup: {slug}

Available agent outputs (each truncated to ~1500 chars for context):
{json.dumps({k: v[:1500] for k, v in all_outputs.items()}, indent=2)}

Conflicts detected during this run:
{json.dumps(conflicts, indent=2) if conflicts else "None detected"}

Your output MUST match this XML schema:

<output_schema_to_match>
{schema}
</output_schema_to_match>

<must_pass_before_output>
[ ] campaign_one_liner is 2-3 sentences answering what/who/action?
[ ] All available agent summary blocks present (status = not_run if missing)?
[ ] All detected conflicts documented with recommended fixes?
[ ] Proof gaps aggregated from all agents into one registry?
[ ] Top 3 insights are CROSS-AGENT observations, not single-agent summaries?
[ ] first_action is ONE specific thing, not a list?
[ ] Output starts <master_campaign_brief>, ends </master_campaign_brief>, zero markdown fences?
</must_pass_before_output>

Output only the XML. No preamble.
"""

    response = _call_llm_with_fallback(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
        max_tokens=8000,
    )
    if response is None:
        return None

    xml = strip_code_fences(response.choices[0].message.content or "")

    FINDINGS_DIR.mkdir(exist_ok=True)
    date_str = datetime.date.today().isoformat()
    brief_path = FINDINGS_DIR / f"master_{slug}_{date_str}.md"
    with open(brief_path, "w", encoding="utf-8") as f:
        f.write(f"# Master Campaign Brief - {slug}\n")
        f.write(f"Generated: {date_str} | Agent: Main v1.0\n\n")
        f.write(xml)

    with open(LAST_RUN_PATH, "w", encoding="utf-8") as f:
        json.dump(
            {
                "slug": slug,
                "brief_path": str(brief_path.relative_to(ROOT)),
                "generated_on": date_str,
                "conflicts": conflicts,
            },
            f,
            indent=2,
            ensure_ascii=False,
        )

    # Update the registry's master_brief_path for this startup
    registry = load_registry()
    if slug in registry["startups"]:
        registry["startups"][slug]["master_brief_path"] = str(
            brief_path.relative_to(ROOT)
        )
        registry["startups"][slug]["last_run"] = datetime.datetime.now().isoformat()
        save_registry(registry)

    print(f"[ok] Master brief saved: {brief_path.relative_to(ROOT)}")
    return xml


# ---------------------------------------------------------------------------
# Main orchestration loop
# ---------------------------------------------------------------------------


def _print_status(slug: str) -> None:
    """Print the task registry status for one startup. Used by --mode status."""
    registry = load_registry()
    startup_data = registry["startups"].get(slug, {})
    if not startup_data or not startup_data.get("tasks"):
        print(f"No tasks found for startup: {slug}")
        return
    print(f"\nTask Registry - {slug}:")
    print(f"{'Agent':10} | {'Status':12} | Output age | Summary")
    print("-" * 80)
    for task in startup_data["tasks"]:
        age = get_agent_output_age_days(slug, task["agent"])
        age_str = f"{age}d ago" if age is not None else "—"
        summary = (task.get("summary") or "")[:50]
        print(
            f"  {task['agent']:10} | {task['status']:12} | {age_str:10} | {summary}"
        )


def _resolve_agents_to_run(
    slug: str, mode: str, agents_arg: str | None
) -> tuple[list[str], list[str], list[tuple[str, int]]]:
    """Compute (agents_to_run, agents_to_skip, agents_stale) lists."""
    if mode == "chain" and agents_arg:
        requested = [a.strip() for a in agents_arg.split(",") if a.strip()]
        # Validate against registry
        unknown = [a for a in requested if a not in AGENT_REGISTRY["agents"]]
        if unknown:
            print(f"[!] Unknown agents in --agents: {unknown}")
            sys.exit(2)
        agents_to_run = requested
    elif mode in ("full", "brief", "audit"):
        agents_to_run = list(EXECUTION_ORDER)
    else:
        agents_to_run = []

    agents_to_skip: list[str] = []
    agents_stale: list[tuple[str, int]] = []
    for agent in agents_to_run:
        if check_agent_output_exists(slug, agent):
            age = get_agent_output_age_days(slug, agent)
            if age is not None and age > 30:
                agents_stale.append((agent, age))
            else:
                agents_to_skip.append(agent)

    return agents_to_run, agents_to_skip, agents_stale


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Main - Marketing Orchestrator Agent (Team Lead)",
    )
    parser.add_argument(
        "--startup",
        required=True,
        help="Startup slug (e.g. embercoffee)",
    )
    parser.add_argument(
        "--mode",
        default="full",
        choices=["full", "status", "audit", "brief", "chain"],
        help="Orchestration mode",
    )
    parser.add_argument(
        "--agents",
        default=None,
        help="Comma-separated agent codenames for --mode chain (e.g. lumen,scribe,signal)",
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Re-run agents even if their outputs already exist",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Skip the 'Launch the team?' confirmation prompt (non-interactive runs)",
    )
    args = parser.parse_args()

    slug = args.startup
    mode = args.mode

    print(f"\n{'=' * 60}")
    print(f"  MAIN MARKETING AGENT - {slug.upper()}")
    print(f"  Mode: {mode}")
    print(f"{'=' * 60}\n")

    # Always initialize shared infra (idempotent)
    init_shared_infra()

    # Status-only mode - print and exit BEFORE any prompts or agent runs
    if mode == "status":
        _print_status(slug)
        return

    agents_to_run, agents_to_skip, agents_stale = _resolve_agents_to_run(
        slug, mode, args.agents
    )

    if agents_to_skip and not args.fresh:
        print(
            f"[ok] Already completed for {slug}: {', '.join(agents_to_skip)}"
        )
        print("    (Outputs will be reused. Pass --fresh to re-run all.)\n")
    if agents_stale:
        print("[warn] Stale outputs (over 30 days old):")
        for agent, age in agents_stale:
            print(f"   {agent}: {age} days old - consider refreshing")

    # brief / audit modes skip running agents
    if mode in ("brief", "audit"):
        agents_to_run_now: list[str] = []
    elif args.fresh:
        agents_to_run_now = agents_to_run
    else:
        agents_to_run_now = [a for a in agents_to_run if a not in agents_to_skip]

    if agents_to_run_now:
        tasks = create_task_plan(slug, agents_to_run_now)
        print("\nTask Plan:")
        print(f"{'Agent':10} | {'Status':8} | Depends On")
        print("-" * 50)
        for t in tasks:
            deps = (
                ", ".join(d.split("_")[1] for d in t["depends_on"]) or "-"
            )
            print(f"  {t['agent']:10} | queued   | {deps}")

        print(f"\nReady to run {len(tasks)} agent(s) for {slug}.")
        if not args.yes:
            try:
                confirm = input("Launch the team? (yes/no): ").strip().lower()
            except EOFError:
                confirm = ""
            if confirm not in ("yes", "y"):
                print("Aborted.")
                return

        for agent in EXECUTION_ORDER:
            if agent not in agents_to_run_now:
                continue
            deps_met = all(
                check_agent_output_exists(slug, dep)
                for dep in DEPENDENCY_GRAPH.get(agent, [])
            )
            if not deps_met:
                missing = [
                    dep
                    for dep in DEPENDENCY_GRAPH.get(agent, [])
                    if not check_agent_output_exists(slug, dep)
                ]
                print(
                    f"  [skip] {agent}: dependencies not met (missing: {missing})"
                )
                update_task_status(
                    slug, agent, "blocked", error=f"missing_deps={missing}"
                )
                continue
            success = run_agent(slug, agent)
            if not success and agent == "lumen":
                print(
                    "\n[!!] Critical agent 'lumen' failed. Stopping run "
                    "(everything else depends on it)."
                )
                break

    # Conflict detection across whatever outputs exist
    print(f"\n[research] Running conflict detection across all completed agents...")
    conflicts = run_conflict_detection(slug)
    if conflicts:
        print(f"  [warn] {len(conflicts)} conflict(s) detected:")
        for c in conflicts:
            print(f"     [{c['urgency']}] {c['type']}: {c['description']}")
    else:
        print(f"  [ok] No conflicts detected.")

    # Generate master brief
    if mode != "status":
        print(f"\n[brief] Generating master campaign brief for {slug}...")
        generate_master_brief(slug, conflicts)

    print(f"\n{'=' * 60}")
    print(f"  MAIN AGENT COMPLETE - {slug.upper()}")
    print(f"{'=' * 60}\n")


if __name__ == "__main__":
    main()
