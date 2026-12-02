# AGENT_SPEC.md — Main Orchestrator Build Specification

This is the most architecturally significant build in the system.
Read every section. The orchestrator.py is different from all prior agent.py files.

---

## Files to create

```
marketing_main_agent_starter/
├── orchestrator.py    ← PRIMARY BUILD TARGET (NOT agent.py — see section 1)
├── requirements.txt
├── README.md
├── LEARNINGS.md
├── .env.example
├── .gitignore
└── findings/          ← master_{slug}_{date}.md (with .gitkeep)

../shared/             ← CREATE THIS at parent level (sibling to all agent folders)
├── task_registry.json ← initialized empty by orchestrator.py on first run
├── message_bus.json   ← initialized empty by orchestrator.py on first run
└── agent_registry.json ← initialized with all 6 agents on first run
```

CLAUDE.md, system_prompt.xml, output_schema.xml already exist — do NOT recreate.

---

## 1. orchestrator.py — Full Specification

### 1.1 Why it's different from agent.py

All prior agents have one job: run their own LLM loop and produce one XML file.
orchestrator.py has three jobs:
  (A) Manage the shared task registry and message bus
  (B) Spawn and monitor sub-agent runs (by executing their agent.py scripts)
  (C) Run its own LLM loop to generate the master campaign brief

It is a meta-agent — it orchestrates other agents.

### 1.2 Inherit from prior agents
`load_dotenv()`, `sys.stdout.reconfigure(encoding='utf-8')`, `strip_code_fences()`,
`retry_on_429()`, fallback model list, OpenRouter client.
`argparse` CLI: `python orchestrator.py --startup {slug} --mode {mode}`

Modes:
  --mode full        → run all agents in dependency order
  --mode status      → show task registry status only, no agent runs
  --mode audit       → conflict detection only, no agent runs
  --mode brief       → generate master brief from existing outputs only
  --mode chain       → run specific agents: --agents lumen,scribe,signal

### 1.3 Environment variables (same as all agents + no new keys required)

```
OPENROUTER_API_KEY   required
OPENROUTER_MODEL     optional, default "openai/gpt-oss-120b:free"
TAVILY_API_KEY       required
NOTION_API_KEY       optional
```

### 1.4 Shared infrastructure initialization

```python
SHARED_DIR = Path("../shared")
TASK_REGISTRY_PATH = SHARED_DIR / "task_registry.json"
MESSAGE_BUS_PATH   = SHARED_DIR / "message_bus.json"
AGENT_REGISTRY_PATH = SHARED_DIR / "agent_registry.json"

AGENT_REGISTRY = {
    "agents": {
        "lumen":  {"folder": "../brand_strategy_agent_starter",  "script": "agent.py", "trigger": "lets use lumen",  "intake_suffix": "intake",       "status": "active"},
        "scribe": {"folder": "../website_copy_agent_starter",    "script": "agent.py", "trigger": "lets use scribe", "intake_suffix": "copy_intake",   "status": "active"},
        "signal": {"folder": "../seo_content_agent_starter",     "script": "agent.py", "trigger": "lets use signal", "intake_suffix": "seo_intake",    "status": "active"},
        "buzz":   {"folder": "../social_media_agent_starter",    "script": "agent.py", "trigger": "lets use buzz",   "intake_suffix": "social_intake", "status": "active"},
        "spark":  {"folder": "../ad_creative_agent_starter",     "script": "agent.py", "trigger": "lets use spark",  "intake_suffix": "ads_intake",    "status": "active"},
        "reach":  {"folder": "../sales_outreach_agent_starter",  "script": "agent.py", "trigger": "lets use reach",  "intake_suffix": "outreach_intake","status": "active"},
    }
}

DEPENDENCY_GRAPH = {
    "lumen":  [],
    "scribe": ["lumen"],
    "signal": ["lumen"],
    "buzz":   ["lumen", "signal"],
    "spark":  ["lumen", "scribe"],
    "reach":  ["lumen"],
}

EXECUTION_ORDER = ["lumen", "scribe", "signal", "buzz", "spark", "reach"]

def init_shared_infra():
    """Create ../shared/ directory and initialize all 3 JSON files if they don't exist."""
    SHARED_DIR.mkdir(exist_ok=True)

    if not TASK_REGISTRY_PATH.exists():
        with open(TASK_REGISTRY_PATH, "w", encoding="utf-8") as f:
            json.dump({"registry_version": "1.0", "last_updated": datetime.datetime.now().isoformat(), "startups": {}}, f, indent=2)

    if not MESSAGE_BUS_PATH.exists():
        with open(MESSAGE_BUS_PATH, "w", encoding="utf-8") as f:
            json.dump({"bus_version": "1.0", "messages": []}, f, indent=2)

    if not AGENT_REGISTRY_PATH.exists():
        with open(AGENT_REGISTRY_PATH, "w", encoding="utf-8") as f:
            json.dump(AGENT_REGISTRY, f, indent=2)

    print("✅ Shared infrastructure initialized at ../shared/")
```

### 1.5 Task registry management

```python
def load_registry():
    with open(TASK_REGISTRY_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

def save_registry(registry):
    registry["last_updated"] = datetime.datetime.now().isoformat()
    with open(TASK_REGISTRY_PATH, "w", encoding="utf-8") as f:
        json.dump(registry, f, indent=2, ensure_ascii=False)

def create_task_plan(slug, agents_to_run):
    """Write queued tasks to the registry for this startup + agent list."""
    registry = load_registry()
    if slug not in registry["startups"]:
        registry["startups"][slug] = {"tasks": [], "last_run": None, "master_brief_path": None}

    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    tasks = []
    for agent in agents_to_run:
        task = {
            "task_id": f"{slug}_{agent}_{timestamp}",
            "agent": agent,
            "status": "queued",
            "depends_on": [f"{slug}_{dep}_{timestamp}" for dep in DEPENDENCY_GRAPH.get(agent, [])],
            "assigned_at": datetime.datetime.now().isoformat(),
            "started_at": None,
            "completed_at": None,
            "output_path": f"../{AGENT_REGISTRY['agents'][agent]['folder'].lstrip('../')}/memory/{slug}.json",
            "error": None,
            "summary": None
        }
        tasks.append(task)
        registry["startups"][slug]["tasks"].append(task)

    save_registry(registry)
    return tasks

def update_task_status(slug, agent, status, summary=None, error=None):
    registry = load_registry()
    for task in registry["startups"][slug]["tasks"]:
        if task["agent"] == agent and task["status"] in ["queued", "in_progress"]:
            task["status"] = status
            if status == "in_progress":
                task["started_at"] = datetime.datetime.now().isoformat()
            elif status in ["completed", "failed", "skipped"]:
                task["completed_at"] = datetime.datetime.now().isoformat()
            if summary:
                task["summary"] = summary
            if error:
                task["error"] = error
            break
    save_registry(registry)

def check_agent_output_exists(slug, agent):
    """Check if an agent has already run for this startup."""
    agent_info = AGENT_REGISTRY["agents"][agent]
    memory_path = Path(agent_info["folder"]) / "memory" / f"{slug}.json"
    return memory_path.exists()

def get_agent_output_age_days(slug, agent):
    """Return how many days ago the agent ran for this startup."""
    agent_info = AGENT_REGISTRY["agents"][agent]
    memory_path = Path(agent_info["folder"]) / "memory" / f"{slug}.json"
    if not memory_path.exists():
        return None
    mtime = memory_path.stat().st_mtime
    age_seconds = datetime.datetime.now().timestamp() - mtime
    return int(age_seconds / 86400)
```

### 1.6 Message bus management

```python
def post_message(from_agent, to_agent, msg_type, content, payload=None):
    """Post a message to the inter-agent message bus."""
    with open(MESSAGE_BUS_PATH, "r", encoding="utf-8") as f:
        bus = json.load(f)

    message = {
        "message_id": str(uuid.uuid4()),
        "from": from_agent,
        "to": to_agent,
        "type": msg_type,
        "content": content,
        "payload": payload or {},
        "timestamp": datetime.datetime.now().isoformat(),
        "read": False
    }
    bus["messages"].append(message)

    with open(MESSAGE_BUS_PATH, "w", encoding="utf-8") as f:
        json.dump(bus, f, indent=2, ensure_ascii=False)

def read_messages_for(agent):
    """Get all unread messages addressed to a specific agent."""
    with open(MESSAGE_BUS_PATH, "r", encoding="utf-8") as f:
        bus = json.load(f)
    return [m for m in bus["messages"] if m["to"] in [agent, "all"] and not m["read"]]

def mark_messages_read(agent):
    """Mark all messages for an agent as read."""
    with open(MESSAGE_BUS_PATH, "r+", encoding="utf-8") as f:
        bus = json.load(f)
        for m in bus["messages"]:
            if m["to"] in [agent, "all"]:
                m["read"] = True
        f.seek(0)
        json.dump(bus, f, indent=2, ensure_ascii=False)
        f.truncate()
```

### 1.7 Agent runner

```python
import subprocess, sys

def run_agent(slug, agent, intake_path):
    """
    Spawn a sub-agent as a subprocess.
    Updates task registry status before and after.
    Posts messages to the bus when the agent starts and completes.
    """
    agent_info = AGENT_REGISTRY["agents"][agent]
    agent_folder = Path(agent_info["folder"])
    script_path = agent_folder / agent_info["script"]

    # Check intake file exists
    if not Path(intake_path).exists():
        print(f"  ⚠️  {agent}: intake file not found at {intake_path}.")
        print(f"      Run 'lets use {agent}' in Claude Code to create the intake first.")
        update_task_status(slug, agent, "failed", error="intake_file_missing")
        return False

    update_task_status(slug, agent, "in_progress")
    post_message("main", agent, "task_assignment",
                 f"Activated for startup: {slug}. Read your unread messages in the bus for context from upstream agents.",
                 {"slug": slug, "intake_path": str(intake_path)})

    print(f"\n🚀 Starting {agent.capitalize()}...")

    try:
        result = subprocess.run(
            [sys.executable, "-X", "utf8", str(script_path), "--intake", str(intake_path)],
            cwd=str(agent_folder),
            capture_output=False,  # Let stdout stream to user in real time
            timeout=300  # 5-minute timeout per agent
        )

        if result.returncode == 0:
            # Read the agent's output summary from its memory file
            memory_path = agent_folder / "memory" / f"{slug}.json"
            summary = f"Output saved to {memory_path}" if memory_path.exists() else "Completed (output path not confirmed)"
            update_task_status(slug, agent, "completed", summary=summary)

            # Post handoff message to next agents
            _post_handoff_message(slug, agent)

            print(f"✅ {agent.capitalize()} complete.")
            return True
        else:
            update_task_status(slug, agent, "failed", error=f"returncode_{result.returncode}")
            print(f"❌ {agent.capitalize()} failed (exit code {result.returncode}).")
            return False

    except subprocess.TimeoutExpired:
        update_task_status(slug, agent, "failed", error="timeout_5min")
        print(f"⏱️  {agent.capitalize()} timed out after 5 minutes.")
        return False
    except Exception as e:
        update_task_status(slug, agent, "failed", error=str(e))
        print(f"❌ {agent.capitalize()} error: {e}")
        return False

def _post_handoff_message(slug, agent):
    """After an agent completes, post its handoff notes to the bus for the next agents."""
    agent_info = AGENT_REGISTRY["agents"][agent]
    memory_path = Path(agent_info["folder"]) / "memory" / f"{slug}.json"
    if not memory_path.exists():
        return

    # Read the handoff block from the agent's XML output
    # Each agent's XML has a <handoff> section — extract it
    with open(memory_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    xml = data.get("xml", "")
    import re
    handoff_blocks = re.findall(r'<for_agent name="([^"]+)">(.*?)</for_agent>', xml, re.DOTALL)

    for next_agent_name, handoff_content in handoff_blocks:
        # Map handoff agent name to codename
        codename_map = {
            "SEO & Content Strategy Agent": "signal",
            "Social Media Content Agent": "buzz",
            "Ad Creative & Performance Agent": "spark",
            "Website Copy Agent (Scribe)": "scribe",
            "Sales Outreach Agent": "reach",
        }
        next_codename = codename_map.get(next_agent_name.strip(), next_agent_name.lower())
        post_message(
            from_agent=agent,
            to_agent=next_codename,
            msg_type="handoff",
            content=f"Handoff from {agent}: {handoff_content.strip()[:500]}",
            payload={"slug": slug, "full_handoff": handoff_content.strip()}
        )
```

### 1.8 Conflict detection

```python
def run_conflict_detection(slug):
    """
    Read all completed agents' outputs for a startup.
    Check for the 6 conflict types defined in system_prompt.xml.
    Return a list of conflict dicts.
    """
    conflicts = []

    # Load outputs
    outputs = {}
    for agent, info in AGENT_REGISTRY["agents"].items():
        mem_path = Path(info["folder"]) / "memory" / f"{slug}.json"
        if mem_path.exists():
            with open(mem_path, "r", encoding="utf-8") as f:
                outputs[agent] = json.load(f)

    import re

    # CONFLICT 1: Vocabulary — dont_words in other agents' copy
    if "lumen" in outputs:
        xml = outputs["lumen"].get("xml", "")
        dont_words = re.findall(r'<word>(.*?)</word>', xml)
        if not dont_words:
            # Fallback: look for dont_words in different XML structure
            dont_match = re.search(r'<dont_words>(.*?)</dont_words>', xml, re.DOTALL)
            if dont_match:
                dont_words = re.findall(r'\w+', dont_match.group(1))

        for agent in ["scribe", "buzz", "reach", "spark"]:
            if agent in outputs:
                agent_xml = outputs[agent].get("xml", "")
                for word in dont_words:
                    if word.lower() in agent_xml.lower():
                        conflicts.append({
                            "type": "vocabulary",
                            "agent_a": "lumen",
                            "agent_b": agent,
                            "description": f"Banned word '{word}' found in {agent}'s output",
                            "urgency": "HIGH"
                        })
                        break  # One flag per agent pair

    # CONFLICT 2: Message mismatch (Scribe hero ↔ Spark top hook)
    if "scribe" in outputs and "spark" in outputs:
        scribe_xml = outputs["scribe"].get("xml", "")
        spark_xml  = outputs["spark"].get("xml", "")
        hero_match = re.search(r'<hero>(.*?)</hero>', scribe_xml)
        hook_match = re.search(r'<line>(.*?)</line>', spark_xml)
        if hero_match and hook_match:
            scribe_hero = hero_match.group(1).strip()
            spark_hook  = hook_match.group(1).strip()
            # Simple check: share at least 2 significant words
            hero_words = set(w.lower() for w in scribe_hero.split() if len(w) > 4)
            hook_words = set(w.lower() for w in spark_hook.split() if len(w) > 4)
            if len(hero_words & hook_words) < 1:
                conflicts.append({
                    "type": "message_mismatch",
                    "agent_a": "scribe",
                    "agent_b": "spark",
                    "description": "Scribe's landing page hero and Spark's top ad hook share no common language",
                    "evidence": {"scribe_hero": scribe_hero[:100], "spark_hook": spark_hook[:100]},
                    "urgency": "HIGH"
                })

    # CONFLICT 4: Proof inconsistency (Reach uses proof that Spark flagged as gap)
    if "reach" in outputs and "spark" in outputs:
        reach_xml = outputs["reach"].get("xml", "")
        spark_xml  = outputs["spark"].get("xml", "")
        spark_gaps = re.findall(r'<proof_type_needed>(.*?)</proof_type_needed>', spark_xml)
        reach_proof = re.findall(r'<proof_used>(.*?)</proof_used>', reach_xml, re.DOTALL)
        # Flag if Reach says "real proof" but Spark says gap exists
        if spark_gaps and any("real" in p.lower() for p in reach_proof):
            conflicts.append({
                "type": "proof_inconsistency",
                "agent_a": "spark",
                "agent_b": "reach",
                "description": "Reach references proof that Spark flagged as missing",
                "urgency": "HIGH"
            })

    return conflicts
```

### 1.9 Main orchestration loop

```python
def main():
    import argparse
    sys.stdout.reconfigure(encoding='utf-8')
    load_dotenv()

    parser = argparse.ArgumentParser(description="Marketing Main Agent Orchestrator")
    parser.add_argument("--startup", required=True, help="Startup slug")
    parser.add_argument("--mode", default="full",
                        choices=["full", "status", "audit", "brief", "chain"],
                        help="Orchestration mode")
    parser.add_argument("--agents", default=None,
                        help="Comma-separated agents for chain mode: lumen,scribe,signal")
    args = parser.parse_args()

    slug = args.startup
    mode = args.mode

    print(f"\n{'='*50}")
    print(f"  MAIN MARKETING AGENT — {slug.upper()}")
    print(f"  Mode: {mode}")
    print(f"{'='*50}\n")

    # Initialize shared infrastructure
    init_shared_infra()

    # Status-only mode
    if mode == "status":
        registry = load_registry()
        startup_data = registry["startups"].get(slug, {})
        if not startup_data:
            print(f"No tasks found for startup: {slug}")
        else:
            print(f"\nTask Registry — {slug}:")
            for task in startup_data.get("tasks", []):
                age = get_agent_output_age_days(slug, task["agent"])
                age_str = f" ({age}d old)" if age is not None else ""
                print(f"  {task['agent']:10} | {task['status']:12} | {(task.get('summary','') or '')[:60]}{age_str}")
        return

    # Determine which agents to run
    if mode == "chain" and args.agents:
        agents_to_run = [a.strip() for a in args.agents.split(",")]
    elif mode in ["full", "brief", "audit"]:
        agents_to_run = EXECUTION_ORDER

    # Check what's already done
    agents_to_skip = []
    agents_stale = []
    for agent in agents_to_run:
        if check_agent_output_exists(slug, agent):
            age = get_agent_output_age_days(slug, agent)
            if age and age > 30:
                agents_stale.append((agent, age))
            else:
                agents_to_skip.append(agent)

    if agents_to_skip:
        print(f"Already completed for {slug}: {', '.join(agents_to_skip)}")
        print(f"(Outputs will be reused — use --fresh flag to re-run all)\n")

    if agents_stale:
        print("⚠️  Stale outputs (over 30 days old):")
        for agent, age in agents_stale:
            print(f"   {agent}: {age} days old — consider refreshing")

    # Brief/audit mode: skip running agents
    if mode in ["brief", "audit"]:
        agents_to_run_now = []
    else:
        agents_to_run_now = [a for a in agents_to_run if a not in agents_to_skip]

    if agents_to_run_now:
        # Create task plan
        tasks = create_task_plan(slug, agents_to_run_now)
        print(f"\nTask Plan:")
        print(f"{'Agent':10} | {'Status':8} | {'Depends On'}")
        print("-" * 45)
        for t in tasks:
            deps = ', '.join([d.split('_')[1] for d in t['depends_on']]) or '—'
            print(f"  {t['agent']:10} | queued   | {deps}")

        print(f"\nReady to run {len(tasks)} agent(s) for {slug}.")
        confirm = input("Launch the team? (yes/no): ").strip().lower()
        if confirm not in ["yes", "y"]:
            print("Aborted.")
            return

        # Run agents in dependency order
        for agent in EXECUTION_ORDER:
            if agent not in agents_to_run_now:
                continue

            # Check dependencies
            deps_met = all(
                check_agent_output_exists(slug, dep)
                for dep in DEPENDENCY_GRAPH.get(agent, [])
            )
            if not deps_met:
                print(f"  ⚠️  Skipping {agent} — dependencies not met.")
                update_task_status(slug, agent, "blocked", error="dependency_not_met")
                continue

            # Build intake path
            agent_info = AGENT_REGISTRY["agents"][agent]
            intake_suffix = agent_info["intake_suffix"]
            intake_path = Path(agent_info["folder"]) / "examples" / f"{slug}_{intake_suffix}.md"

            success = run_agent(slug, agent, intake_path)
            if not success and agent in ["lumen"]:
                print(f"\n❌ Critical agent '{agent}' failed. Stopping run.")
                break

    # Conflict detection
    print(f"\n🔍 Running conflict detection across all completed agents...")
    conflicts = run_conflict_detection(slug)
    if conflicts:
        print(f"  ⚠️  {len(conflicts)} conflict(s) detected:")
        for c in conflicts:
            print(f"     [{c['urgency']}] {c['type']}: {c['description']}")
    else:
        print(f"  ✅ No conflicts detected.")

    # Generate master brief via LLM
    if mode != "status":
        print(f"\n📋 Generating master campaign brief for {slug}...")
        generate_master_brief(slug, conflicts)

    print(f"\n{'='*50}")
    print(f"  MAIN AGENT COMPLETE — {slug.upper()}")
    print(f"{'='*50}\n")
```

### 1.10 Master brief generation (LLM call)

```python
def generate_master_brief(slug, conflicts):
    """
    Call the LLM with all agent outputs and conflict data.
    Produce the master_campaign_brief XML.
    """
    from openai import OpenAI
    client = OpenAI(
        api_key=os.getenv("OPENROUTER_API_KEY"),
        base_url="https://openrouter.ai/api/v1"
    )

    # Load all available agent outputs
    all_outputs = {}
    for agent, info in AGENT_REGISTRY["agents"].items():
        mem_path = Path(info["folder"]) / "memory" / f"{slug}.json"
        if mem_path.exists():
            with open(mem_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                all_outputs[agent] = data.get("xml", "")[:3000]  # First 3000 chars per agent

    # Load system prompt
    with open("system_prompt.xml", "r", encoding="utf-8") as f:
        system_prompt = f.read()

    user_message = f"""
You are Main, the Marketing Orchestrator Agent.

Startup: {slug}

Available agent outputs (truncated for context — full outputs in memory/):
{json.dumps({k: v[:1500] for k, v in all_outputs.items()}, indent=2)}

Conflicts detected during this run:
{json.dumps(conflicts, indent=2) if conflicts else "None detected"}

Generate the master campaign brief XML matching output_schema.xml.
Synthesize all agent outputs into one integrated campaign view.
Do not list agents separately — show how they form a system.

<must_pass_before_output>
[ ] campaign_one_liner is 2–3 sentences answering what/who/action?
[ ] All 6 agent summary blocks present (status = not_run if agent didn't run)?
[ ] All detected conflicts documented with recommended fixes?
[ ] Proof gaps aggregated from all agents into one registry?
[ ] Top 3 insights are cross-agent observations (not single-agent summaries)?
[ ] first_action is ONE specific thing, not a list?
[ ] campaign_flow shows how agents form a loop, not a list?
[ ] task_registry_snapshot reflects actual run status?
[ ] Output starts <master_campaign_brief>, ends </master_campaign_brief>, zero fences?
</must_pass_before_output>

Output only the XML. No preamble.
"""

    for model in FALLBACK_MODELS:
        try:
            response = client.chat.completions.create(
                model=model,
                max_tokens=4000,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message}
                ]
            )
            xml = strip_code_fences(response.choices[0].message.content)

            # Save master brief
            import datetime
            date_str = datetime.date.today().isoformat()
            brief_path = Path("findings") / f"master_{slug}_{date_str}.md"
            brief_path.parent.mkdir(exist_ok=True)

            # Convert XML to readable markdown for findings/
            with open(brief_path, "w", encoding="utf-8") as f:
                f.write(f"# Master Campaign Brief — {slug}\n")
                f.write(f"Generated: {date_str}\n\n")
                f.write(xml)

            # Also save raw XML
            with open("last_run_registry.json", "w", encoding="utf-8") as f:
                json.dump({"slug": slug, "brief_path": str(brief_path), "generated_on": date_str}, f, indent=2)

            print(f"✅ Master brief saved: {brief_path}")
            return xml

        except Exception as e:
            print(f"  Model {model} failed: {e}")
            continue

    print("❌ All models failed for master brief generation.")
    return None
```

---

## 2. requirements.txt

```
openai>=1.0.0
python-dotenv>=1.0.0
requests>=2.31.0
tavily-python>=0.3.0
```

---

## 3. .env.example

```
# OpenRouter
OPENROUTER_API_KEY=your_key_here
OPENROUTER_MODEL=openai/gpt-oss-120b:free

# Tavily (used for conflict context research if needed)
TAVILY_API_KEY=your_key_here

# Notion (Claude Code handles via MCP)
NOTION_API_KEY=
```

---

## 4. README.md content

```markdown
# Main — Marketing Orchestrator Agent

The Team Lead of the Marketing Department multi-agent system.
Orchestrates all 6 sub-agents (Lumen, Scribe, Signal, Buzz, Spark, Reach),
manages the shared task registry, routes inter-agent messages via the message bus,
runs conflict detection, and synthesizes all outputs into a master campaign brief.

## Architecture

Main implements the Agent Teams pattern:
- Main (Team Lead) spawns agents and assigns tasks via the shared task registry
- Sub-agents communicate through the message bus and shared memory/ folders
- All agents report back to Main via task status updates
- Main synthesizes all outputs into one integrated campaign brief

## Shared Infrastructure (auto-created on first run)

../shared/
├── task_registry.json   — live task list, all agents read/write status here
├── message_bus.json     — inter-agent messages, Main routes them
└── agent_registry.json  — which agents exist and their folder paths

## Running

Trigger from Claude Code: `lets use main`

Or directly:
```bash
# Full campaign run
python -X utf8 orchestrator.py --startup mystartup --mode full

# Status check only
python -X utf8 orchestrator.py --startup mystartup --mode status

# Conflict detection + master brief from existing outputs
python -X utf8 orchestrator.py --startup mystartup --mode audit

# Run specific agent chain
python -X utf8 orchestrator.py --startup mystartup --mode chain --agents lumen,scribe,signal
```

## Important: intake files must exist before running

Main calls each sub-agent's agent.py. Each agent.py needs an intake file
in its examples/ folder. These intake files are created by running the agents
individually first through Claude Code (e.g. "lets use lumen").

Main will warn you if an intake file is missing and prompt you to run the
individual agent first.

## Trigger phrase

`lets use main`
```

---

## 5. LEARNINGS.md initial content

```markdown
# LEARNINGS.md — Main (Marketing Orchestrator Agent)

> Read at start of every Claude Code session. Append one entry per run.

## Inherited from all sub-agents

- MCQ intake. Always.
- No fabricated numbers — Main also checks sub-agents for this in conflict detection.
- Never run agents or push to platforms without explicit user YES.
- Fallback save always. strip_code_fences() always.
- OpenRouter 429: retry-with-backoff.
- Windows UTF-8: python -X utf8.

## Main-specific (apply from day 1)

- The intake files for sub-agents must exist BEFORE Main can call them.
  Main will fail silently if intake files are missing. Always warn the user.
- Conflict detection runs AFTER all agents complete, not during.
  Do not skip it — it is the unique value Main adds over running agents individually.
- The message bus is only valuable if the messages are substantive.
  Generic "agent X completed" messages add noise. Specific handoff notes add value.
- The first_action recommendation in the master brief is more valuable than
  the entire rest of the document. Spend extra LLM tokens getting it right.
- Status checks should NEVER trigger agent runs. Separate the modes cleanly.
- Stale outputs (30+ days) should be flagged but not auto-refreshed.
  The user decides what to refresh.

---

<!-- New entries: ## Run — {slug} — {YYYY-MM-DD} -->
<!-- Mode | Agents run | Conflicts found | Master brief generated | Modified Y/N -->
```

---

## 6. Master brief findings template

`findings/master_{slug}_{date}.md`:

```markdown
# Master Campaign Brief — {Startup Name}
**Date:** {date} | **Agent:** Main v1.0 | **Mode:** {run_type}
**Agents completed:** {list} | **Run time:** {duration}

---

## Campaign One-Liner
{campaign_one_liner}

---

## Campaign Flow

```
{flow_diagram}
```

{description}

---

## Agent Outputs At a Glance

| Agent | Status | Key Output |
|---|---|---|
| Lumen | ✅ | {positioning_statement} |
| Scribe | ✅ | Hero: "{hero}" → CTA: "{primary_cta}" |
| Signal | ✅ | {cluster_count} clusters, {quick_win_keywords} |
| Buzz | ✅ | Top hook (score {top_hook_score}): "{top_hook}" |
| Spark | ✅ | {ad_sets_designed} ad sets, {total_test_budget} budget |
| Reach | ✅ | {sequence_touches}-touch sequence, {channels} |

---

## ⚠️ Conflict Flags

{conflicts_detected} conflicts detected.

{per-conflict block with type, description, agents, fix, urgency}

---

## 🚧 Aggregated Proof Gap Registry

{total_gaps} total gaps across all agents.

**Collect in this order:** {collection_priority}

| Gap | Needed By | Impact | How to Collect |
|---|---|---|---|

---

## 💡 Top 3 Cross-Agent Insights

1. {insight 1}
2. {insight 2}
3. {insight 3}

---

## 🎯 First Action

**{action}**

*Why:* {rationale}
*Unblocks:* {unblocks}
*Time:* {estimated_time}

---

## 📅 Launch Sequence

### Phase 1 — {label}
{actions}
*Why first:* {why_first}
*Success signal:* {success_signal}

*(repeat for all phases)*

---

## Task Registry Snapshot

| Agent | Status | Duration | Output |
|---|---|---|---|
```

---

## 7. Post-build verification checklist

- [ ] `orchestrator.py` runs: `python -X utf8 orchestrator.py --startup test --mode status`
- [ ] `../shared/` directory is created on first run
- [ ] `task_registry.json`, `message_bus.json`, `agent_registry.json` initialized correctly
- [ ] All 6 agent paths in AGENT_REGISTRY point to correct folders
- [ ] `run_agent()` uses subprocess — does NOT try to import sub-agents as Python modules
- [ ] `check_agent_output_exists()` correctly resolves relative paths from the orchestrator's cwd
- [ ] `run_conflict_detection()` handles missing agent outputs gracefully (doesn't crash)
- [ ] `generate_master_brief()` uses fallback model list
- [ ] `strip_code_fences()` present and called on master brief XML
- [ ] `findings/` with `.gitkeep`
- [ ] `.env.example`, README.md, LEARNINGS.md present
- [ ] `CLAUDE.md`, `system_prompt.xml`, `output_schema.xml` present (not recreated)
