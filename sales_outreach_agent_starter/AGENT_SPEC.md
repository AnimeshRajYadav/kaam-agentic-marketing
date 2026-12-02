# AGENT_SPEC.md — Reach Build Specification

---

## Files to create

```
sales_outreach_agent_starter/
├── agent.py, requirements.txt, README.md, LEARNINGS.md
├── .env.example, .gitignore
├── examples/, memory/, findings/ (each with .gitkeep)
```

CLAUDE.md, system_prompt.xml, output_schema.xml already exist — do NOT recreate.

---

## 1. agent.py

### 1.1 Inherit from prior agents
`load_dotenv()`, `sys.stdout.reconfigure(encoding='utf-8')`, `strip_code_fences()`,
`retry_on_429()`, fallback model list, `argparse` CLI, OpenRouter client,
`main()` fallback save.

### 1.2 Environment variables

```
OPENROUTER_API_KEY      required
OPENROUTER_MODEL        optional, default "openai/gpt-oss-120b:free"
TAVILY_API_KEY          required
FIRECRAWL_API_KEY       optional
GMAIL_API_KEY           optional — enables Gmail MCP push (Claude Code handles via MCP)
HUBSPOT_API_KEY         optional — enables HubSpot sequence push
SALESFORGE_API_KEY      optional — enables Salesforge sequence push
NOTION_API_KEY          optional
```

Fallback models:
```python
FALLBACK_MODELS = [
    os.getenv("OPENROUTER_MODEL", "openai/gpt-oss-120b:free"),
    "meta-llama/llama-4-maverick:free",
    "google/gemma-3-27b-it:free",
    "mistralai/mistral-7b-instruct:free",
]
```

### 1.3 Tools — 7 tools

```python
tools = [
    {
        "type": "function",
        "function": {
            "name": "tavily_search",
            "description": "Research what's already in the prospect's inbox (competitor outreach saturation), find trigger event sources, and look up industry outreach benchmarks.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "max_results": {"type": "integer", "default": 8}
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "tavily_extract",
            "description": "Extract content from a LinkedIn post, company announcement, or trigger event page to personalize outreach.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string"},
                    "include_raw_content": {"type": "boolean", "default": False}
                },
                "required": ["url"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "upstream_read",
            "description": "Read output from any prior agent for a startup slug.",
            "parameters": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string"},
                    "agent": {
                        "type": "string",
                        "enum": ["lumen", "scribe", "signal", "buzz", "spark"],
                        "description": "Which upstream agent's memory to read."
                    }
                },
                "required": ["slug", "agent"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "memory_read",
            "description": "Read Reach's prior outreach sequence output for a startup slug.",
            "parameters": {
                "type": "object",
                "properties": {"slug": {"type": "string"}},
                "required": ["slug"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "memory_write",
            "description": "Save Reach's outreach_sequence XML to memory/ folder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string"},
                    "xml_content": {"type": "string"},
                    "metadata": {"type": "object"}
                },
                "required": ["slug", "xml_content"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "flag_crm_push",
            "description": "Flag that a sequence should be pushed to a CRM or sequencing tool. Claude Code handles the MCP call.",
            "parameters": {
                "type": "object",
                "properties": {
                    "tool": {"type": "string", "enum": ["hubspot", "salesforge", "apollo", "gmail"]},
                    "action": {"type": "string", "enum": ["create_sequence", "enroll_contact", "draft_email"]},
                    "notes": {"type": "string"}
                },
                "required": ["tool", "action"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "compliance_check",
            "description": "Run a compliance check for a specific geography regime. Returns requirements that must be met.",
            "parameters": {
                "type": "object",
                "properties": {
                    "regime": {
                        "type": "string",
                        "enum": ["can_spam", "gdpr", "casl", "mixed"]
                    },
                    "context": {"type": "string", "description": "Brief description of the outreach scenario"}
                },
                "required": ["regime"]
            }
        }
    }
]
```

### 1.4 Tool handler implementations

**`upstream_read(slug, agent)`**
```python
def upstream_read(slug, agent):
    paths = {
        "lumen":  Path("../brand_strategy_agent_starter/memory")  / f"{slug}.json",
        "scribe": Path("../website_copy_agent_starter/memory")    / f"{slug}.json",
        "signal": Path("../seo_content_agent_starter/memory")     / f"{slug}.json",
        "buzz":   Path("../social_media_agent_starter/memory")    / f"{slug}.json",
        "spark":  Path("../ad_creative_agent_starter/memory")     / f"{slug}.json",
    }
    path = paths.get(agent)
    if not path:
        return json.dumps({"error": f"Unknown agent: {agent}"})
    if not path.exists():
        return json.dumps({"status": "not_found", "agent": agent, "slug": slug})
    with open(path, "r", encoding="utf-8") as f:
        return f.read()
```

**`compliance_check(regime, context="")`**
```python
COMPLIANCE_REQUIREMENTS = {
    "can_spam": [
        "Every email must include a clear unsubscribe mechanism ({{Unsubscribe_Link}})",
        "Physical mailing address of sender required in footer ({{Sender_Address}})",
        "Subject line must not be deceptive (no fake 'Re:' or misleading topics)",
        "Sender name must be identifiable",
        "Unsubscribe requests must be honored within 10 business days",
    ],
    "gdpr": [
        "Must have legal basis: legitimate interest OR explicit consent",
        "Document legitimate interest basis before sending",
        "Include right to opt-out in every email",
        "Do not use purchased lists without proper consent documentation",
        "Store prospect data in GDPR-compliant system with retention policy",
        "Honor data subject access requests (DSAR) within 30 days",
    ],
    "casl": [
        "Require express OR implied consent before sending commercial messages",
        "Implied consent: existing relationship OR publicly available contact info relevant to role",
        "Every message must identify the sender",
        "Include contact information and unsubscribe mechanism",
        "Unsubscribe requests honored within 10 business days",
        "CAUTION: CASL carries fines up to CAD $10M per violation",
    ],
    "mixed": [
        "Apply the strictest applicable regime per prospect geography",
        "Segment prospect list by country before sending",
        "Default to GDPR requirements for any EU/UK prospect",
        "Default to CASL requirements for any Canadian prospect",
        "CAN-SPAM applies as baseline for US prospects",
    ]
}
requirements = COMPLIANCE_REQUIREMENTS.get(regime, [])
return json.dumps({
    "regime": regime,
    "requirements": requirements,
    "context": context,
    "status": "review_requirements_before_sending"
})
```

**`flag_crm_push(tool, action, notes="")`** — same pattern as Spark/Buzz flags.

Standard: `tavily_search`, `tavily_extract`, `memory_read`, `memory_write` — copy from Spark.

### 1.5 validate_reach_output() — compliance + personalization validation

```python
def validate_reach_output(xml_text, compliance_regime, channels):
    import re
    errors = []
    warnings = []

    # 1. UNSUBSCRIBE LINK IN EVERY EMAIL
    email_touches = re.findall(r'<touch[^>]*channel="email"[^>]*>.*?</touch>', xml_text, re.DOTALL)
    for i, touch in enumerate(email_touches):
        if '{{Unsubscribe_Link}}' not in touch and 'Unsubscribe_Link' not in touch:
            errors.append(f"🚨 Touch {i+1} (email) missing {{{{Unsubscribe_Link}}}} — CAN-SPAM violation risk.")

    # 2. SENDER ADDRESS IN EVERY EMAIL (CAN-SPAM)
    if compliance_regime in ["can_spam", "mixed"]:
        for i, touch in enumerate(email_touches):
            if '{{Sender_Address}}' not in touch and 'Sender_Address' not in touch:
                errors.append(f"🚨 Touch {i+1} (email) missing {{{{Sender_Address}}}} — CAN-SPAM requires physical address.")

    # 3. SUBJECT LINE LENGTH
    subjects = re.findall(r'<subject>(.*?)</subject>', xml_text)
    for i, s in enumerate(subjects):
        s_clean = s.strip()
        if len(s_clean) > 60:
            errors.append(f"🚨 Subject line {i+1} exceeds 60 chars: '{s_clean}' ({len(s_clean)} chars)")

    # 4. LINKEDIN CONNECTION REQUEST LENGTH
    connection_copies = re.findall(r'<connection_request_copy>(.*?)</connection_request_copy>', xml_text, re.DOTALL)
    for i, copy in enumerate(connection_copies):
        copy_clean = copy.strip()
        if len(copy_clean) > 300:
            errors.append(f"🚨 LinkedIn connection request {i+1} exceeds 300 chars ({len(copy_clean)} chars)")

    # 5. FABRICATED PROOF CHECK
    fake_proof_patterns = [
        r'helped\s+\w+\s+achieve\s+\d+',  # "helped Company achieve 3x"
        r'our customers\s+see\s+\d+',
        r'join\s+\d+[,\d]*\s+companies',
        r'rated\s+#1',
        r'\d+%\s+of\s+our\s+customers',
    ]
    for pattern in fake_proof_patterns:
        if re.search(pattern, xml_text, re.IGNORECASE):
            warnings.append("⚠️  Possible fabricated proof detected — verify all statistics and customer claims came from intake.")
            break

    # 6. BREAKUP EMAIL LENGTH
    breakup_bodies = re.findall(
        r'<touch[^>]*angle_label="breakup"[^>]*>.*?<body>(.*?)</body>',
        xml_text, re.DOTALL
    )
    for body in breakup_bodies:
        word_count = len(body.split())
        if word_count > 75:
            warnings.append(f"⚠️  Breakup email body is {word_count} words — target is ≤ 60 words. Shorter = more powerful.")

    # 7. VOICEMAIL LENGTH
    voicemail_scripts = re.findall(r'<voicemail_script>(.*?)</voicemail_script>', xml_text, re.DOTALL)
    for i, script in enumerate(voicemail_scripts):
        word_count = len(script.split())
        if word_count > 80:
            errors.append(f"🚨 Voicemail script {i+1} is {word_count} words — must be ≤ 80 words (20 seconds). Trim it.")

    # 8. PLACEHOLDER CONSISTENCY
    # Check for mixed placeholder formats
    old_format = re.findall(r'\[First Name\]|\[Name\]|\[Company\]|\[first_name\]', xml_text)
    if old_format:
        errors.append(f"🚨 Inconsistent placeholder format found: {old_format[:3]}. Use {{{{First_Name}}}} format throughout.")

    # 9. GDPR COMPLIANCE
    if compliance_regime in ["gdpr", "mixed"]:
        if "legitimate_interest" not in xml_text and "consent_basis" not in xml_text:
            errors.append("🚨 GDPR compliance block missing legitimate_interest_basis documentation.")

    if errors or warnings:
        print("\n═══ REACH VALIDATION REPORT ═══")
        for e in errors:
            print(f"  {e}")
        for w in warnings:
            print(f"  {w}")
        if errors:
            print("\n  ❌ ERRORS — must fix before sending to any prospect.\n")
        print("════════════════════════════════\n")
    else:
        print("\n✅ Reach validation passed — sequence clean and compliant.\n")
```

### 1.6 User message scaffolding

```python
user_message = f"""
You are Reach, the Sales Outreach Agent.

Your intake data:
<intake>
{intake_content}
</intake>

════════════════════════════════════════
MANDATORY RESEARCH PHASE — BEFORE WRITING A SINGLE WORD
════════════════════════════════════════

STEP 1 — Load all upstream agents (5 calls):
Call upstream_read(slug="{slug}", agent="lumen")  — required
Call upstream_read(slug="{slug}", agent="scribe") — get primary_cta language
Call upstream_read(slug="{slug}", agent="buzz")   — get hook_library for subject lines
Call upstream_read(slug="{slug}", agent="spark")  — get pain hooks and proof language
Call compliance_check(regime="{compliance_regime}") — get compliance requirements NOW, before writing

From Lumen, extract and HOLD these — they are the foundation of every touch:
  - icp.language_they_use → SACRED. These exact phrases go in the copy verbatim.
  - icp.pains → the pain your opener pivots to
  - icp.triggers → the events that make outreach timely
  - icp.objections → the cheatsheet topics
  - tone_of_voice.dont_words → words that cannot appear anywhere in the sequence
  - handoff["Sales Outreach Agent"] → Lumen's direct brief

STEP 2 — Competitor inbox research (2 tavily_search calls):
Run: "[positioning.category] cold email outreach examples 2026"
Run: "[ICP persona job title] LinkedIn outreach messages"
Answer: what is ALREADY saturating this prospect's inbox?
Your sequences need to do something different from what you find.
Document this in the competitor_inbox_research_ran field (must be true).

STEP 3 — Map the sequence angles BEFORE writing any copy:
Write out the angle for each touch FIRST:
  Touch 1: [specific angle]
  Touch 2: [different angle]
  Touch 3: [different angle]
  Touch 4: [different angle]
  Touch 5: [breakup]
If you can't make all 5 distinct: you haven't thought hard enough about the angles yet.
Do not start writing copy until this map is clear.

STEP 4 — Write the sequence following the touch types in your system prompt.

════════════════════════════════════════
WRITING RULES — READ EVERY WORD
════════════════════════════════════════

RULE 1 — COMPLIANCE FIRST, ALWAYS.
The compliance_check tool just gave you the requirements for {compliance_regime}.
Every email must have {{{{Unsubscribe_Link}}}} and {{{{Sender_Address}}}}.
GDPR: legitimate interest documented.
CASL: consent basis documented or flagged.
These are not nice-to-haves. They are legal requirements.

RULE 2 — TOUCH 1 DOES NOT PITCH THE PRODUCT.
The first line of touch 1 is one specific, researched observation about THIS prospect.
Not: "Hi {{{{First_Name}}}}, I hope this finds you well."
Not: "I noticed you're the {{{{Role}}}} at {{{{Company}}}}."
Yes: "[Something specific about their situation or trigger event.]"
Line 2–3: pivot to the pain using ICP language. Still no product name.
Line 4: one soft ask. Question or micro-offer. Not "schedule a call."

RULE 3 — ICP LANGUAGE IS THE ENTIRE GAME.
Pull exact phrases from icp.language_they_use.
"Drowning in spreadsheets" beats "manual data management challenges."
"Getting buy-in" beats "stakeholder alignment."
The ICP reading their own words back feels like magic. Do not paraphrase — use them.

RULE 4 — EVERY TOUCH HAS A DIFFERENT ANGLE.
No "just following up" in any form.
Before writing touch 2, look at touch 1 and ask: "What haven't I said yet?"
Before writing touch 3, look at touches 1–2 and ask: "What new angle or value can I bring?"
Each touch must bring something the previous ones didn't. If it doesn't: delete it and try again.

RULE 5 — CHARACTER LIMITS ARE HARD.
Subject lines ≤ 60 characters. Count them. Include the count in every subject_line field.
LinkedIn connection request ≤ 300 characters. Count them.
Voicemail ≤ 80 words. Count them. Read it aloud — does it sound human?
Breakup email body ≤ 60 words. Count them.

RULE 6 — NO FABRICATED PROOF.
Zero invented customer names. Zero made-up case study numbers. Zero fake testimonials.
If proof doesn't exist: write the email without it. Flag the gap. Move on.
"Join 10,000 users who..." with no source = ethics failure + platform risk.

RULE 7 — THE BREAKUP EMAIL IS YOUR MOST POWERFUL TOUCH.
3–5 lines. Honest. Respectful. Closes the loop without burning the bridge.
The specific future trigger line is what makes it land:
"If {{Future_Trigger_Event}} ever happens, feel free to reach out."
This is not passive-aggressive. It is genuinely considerate. It often generates replies.

RULE 8 — PLACEHOLDER CONSISTENCY IS NON-NEGOTIABLE.
Use {{{{First_Name}}}} not [Name] not [first name] not {{name}}.
Pick the format and hold it across every touch, every channel.
Inconsistent placeholders = embarrassing merge errors when sending.

════════════════════════════════════════
SELF-CHECK — RUN BEFORE OUTPUTTING
════════════════════════════════════════

[ ] Steps 1, 2, AND 3 of research phase complete?
[ ] competitor_inbox_research_ran = true?
[ ] Every email touch has {{{{Unsubscribe_Link}}}} and {{{{Sender_Address}}}}?
[ ] Compliance block present with legitimate interest / consent basis (if GDPR/CASL)?
[ ] Touch 1 does NOT pitch the product in lines 1–2?
[ ] Every touch has a DIFFERENT angle from all previous touches?
[ ] All subject lines ≤ 60 chars with char count in field?
[ ] LinkedIn connection request ≤ 300 chars with char count in field?
[ ] Voicemail ≤ 80 words? Read aloud — does it sound human?
[ ] Breakup email ≤ 60 words body?
[ ] Zero fabricated proof — all statistics and customer names came from intake?
[ ] All placeholders in {{{{Consistent_Format}}}}?
[ ] Objection cheatsheet covers ALL objections from Lumen's icp.objections?
[ ] Trigger event templates present for each trigger type in scope?
[ ] Sending recommendations section complete?
[ ] Assumptions block present?
[ ] Output starts <outreach_sequence>, ends </outreach_sequence>, zero fences?

Fix every failure. This sequence will be sent to real humans. Do not guess.
"""
```

### 1.7 Max turns: 16

---

## 2. requirements.txt

```
openai>=1.0.0
tavily-python>=0.3.0
python-dotenv>=1.0.0
requests>=2.31.0
```

---

## 3. .env.example

```
# OpenRouter
OPENROUTER_API_KEY=your_key_here
OPENROUTER_MODEL=openai/gpt-oss-120b:free

# Tavily (required)
TAVILY_API_KEY=your_key_here

# Firecrawl (optional fallback)
FIRECRAWL_API_KEY=

# HubSpot — official MCP ships with contact, deal, and sequence management
# Get API key at app.hubspot.com → Settings → Integrations → API Key
HUBSPOT_API_KEY=

# Salesforge — multichannel email + LinkedIn sequencing with deliverability built in
# Get API key at salesforge.ai → Settings → API
SALESFORGE_API_KEY=

# Apollo — prospecting database + sequence sending (300M+ contacts)
# Get API key at apollo.io → Settings → Integrations → API
APOLLO_API_KEY=

# Notion
NOTION_API_KEY=

# Gmail MCP is already connected via Claude Code — no key needed here
# Claude Code handles Gmail MCP directly
```

---

## 4. README.md

```markdown
# Reach — Sales Outreach Agent

Sub-agent #6 and the last specialized agent before the orchestrator.
Reach is different from every other agent: it writes to one person, not an audience.
Output is a complete sales playbook: 5-touch multichannel sequence, objection cheatsheet,
trigger event templates, compliance documentation, and sending recommendations.

## What's different about Reach

Every other agent creates content for groups. Reach creates messages for individuals.
Every touch has a unique angle — no "just following up."
Compliance is baked in before the first word is written, not added at the end.
The breakup email (touch 5) is often the highest-performing touch in the sequence.

## Prerequisites

1. Python 3.9+
2. Lumen must have run — Reach reads icp.language_they_use, triggers, and objections.
3. Scribe, Buzz, Spark are optional but improve subject lines and proof hooks significantly.

## Optional: Outreach Tool MCP Connections

| Tool | What it unlocks | Install |
|---|---|---|
| **Gmail MCP** | Already connected — draft and send personalized emails directly | Already live |
| **HubSpot MCP** | CRM contact reading + deal stage + sequence enrollment | app.hubspot.com → MCP settings |
| **Salesforge MCP** | Email + LinkedIn multichannel sequences, deliverability built-in | salesforge.ai → Claude Code |
| **Apollo MCP** | 300M+ prospect database + sequence sending | apollo.io → MCP |
| **Amplemarket MCP** | ICP search + contact enrichment + buying signals | amplemarket.com |

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
```

## Trigger phrase

`lets use reach`

## Compliance note

Reach generates sequences for CAN-SPAM, GDPR, and CASL compliance.
Always verify the compliance documentation with a legal advisor before
running large outbound campaigns, especially in EU/UK or Canada.
```

---

## 5. LEARNINGS.md initial content

```markdown
# LEARNINGS.md — Reach (Sales Outreach Agent)

> Read at start of every Claude Code session. Append one entry per run.

## Inherited from all prior agents

- User-message checklist > system-prompt rules for free models.
- No fabricated numbers — for Reach: no invented reply rates, open rates, or customer names.
- Semantic word-avoid at concept level.
- Research before writing — what's already in the prospect's inbox?
- OpenRouter 429: retry-with-backoff.
- Windows UTF-8: python -X utf8.
- Fallback save in main() always.
- strip_code_fences() required.
- MCQ intake. Always.

## Reach-specific (apply from day 1)

- Compliance is non-negotiable. validate_reach_output() checks for unsubscribe links automatically. But GDPR and CASL documentation must be checked by a human before large campaigns.
- "Just following up" in any touch = immediate failure. Every touch has a unique angle.
- The opener of touch 1 is everything. If it isn't specific and researched, it fails. Generic openers are indistinguishable from the 40 other emails in the prospect's inbox.
- ICP language from Lumen is the secret weapon. The model will want to paraphrase it. Don't let it.
- The breakup email should be the hardest one to write and the shortest one in the sequence. If it feels easy, it's probably too long.
- Voicemail scripts that don't get read aloud during QA will be robotic. Always check word count.
- Placeholder consistency errors are invisible until the sequence is live. The validation check catches them.

---

<!-- New entries: ## Run — {slug} — {YYYY-MM-DD} -->
<!-- Prospect type | Channels | Compliance regime | Top-scoring touch | What landed | What felt flat | Modified Y/N -->
```

---

## 6. Findings report template

```markdown
# Sales Outreach Playbook — {Startup Name}
**Date:** {date} | **Agent:** Reach v1.0 | **Channels:** {channels}
**Compliance:** {regime} | **Prospect type:** {prospect_type}

> This playbook is ready to execute. Read the compliance section before sending anything.

---

## ⚖️ Compliance

{compliance block verbatim — regime, requirements met, legitimate interest basis}

---

## 🗺️ Sequence Angle Map

| Touch | Day | Channel | Angle |
|---|---|---|---|
*(rows from sequence_angle_map)*

---

## 📧 Subject Line Variants

*(email touch 1, 3, and 5 — A/B/C variants with char counts)*

---

## 📬 The Sequence

### Touch 1 — Day 1 — Email — {angle_label}
**Subject:** {recommended variant}
{body verbatim — ready to send}

### Touch 2 — Day 3 — LinkedIn — {angle_label}
**Format:** {connection_request | followup_message}
{copy verbatim with char count}

### Touch 3 — Day 7 — Email — {angle_label}
**Subject:** {recommended variant}
{body verbatim}

### Touch 4 — Day 10 — {voicemail | email} — {angle_label}
{script or body verbatim with word count}

### Touch 5 — Day 14 — Email — Breakup
**Subject:** {recommended variant}
{body verbatim — ≤ 60 words}

---

## ✍️ Personalized Example (if prospect data provided)

**Prospect:** {name}, {role} at {company}
**Trigger used:** {trigger_event_used}

{touch_1_personalized — fully filled in, no placeholders}

**What personalization unlocked:** {personalization_delta}

---

## 💬 Objection-Handling Cheatsheet

### "{objection trigger}"
{reply_draft}
*Tone: {tone_note}*

*(repeat for all objections)*

---

## ⚡ Trigger Event Templates

### {trigger_type}
**Monitor via:** {monitoring_source}
**Opener:** {opener_line}
**Pivot:** {pivot_line}

---

## 🚧 Proof Gaps

| Touch | Proof Needed | Impact | How to collect |
|---|---|---|---|

---

## 📮 Sending Recommendations

{email_warmup}
**Best times:** {send_times}
**Batch size:** {batch_size}
**When they reply:** {reply_handling}

---

## Assumptions
{bullet list}
```

---

## 7. Post-build verification checklist

- [ ] `agent.py` runs: `python -X utf8 agent.py --help`
- [ ] `validate_reach_output()` present and called in `main()`
- [ ] `upstream_read()` handles ALL 5 agents: lumen, scribe, signal, buzz, spark
- [ ] `compliance_check()` returns full requirement list per regime (not a stub)
- [ ] `flag_crm_push()` returns helpful status, doesn't crash
- [ ] `max_turns` set to at least 16
- [ ] `strip_code_fences()` present
- [ ] `memory/`, `examples/`, `findings/` with `.gitkeep`
- [ ] `.env.example` documents all keys with notes
- [ ] README.md includes compliance note and tool table
- [ ] LEARNINGS.md initialized with Reach-specific lessons
- [ ] `CLAUDE.md`, `system_prompt.xml`, `output_schema.xml` present (not recreated)
