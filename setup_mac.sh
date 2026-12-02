#!/usr/bin/env bash
# setup_mac.sh — one-shot bootstrap for the KAAM marketing system on macOS/Linux.
#
# Rebuilds the Python virtualenvs (Tier B — regenerable; NOT copied from Windows),
# installs every agent's dependencies into one shared venv, sets up the knowledge-base
# corpus venv, then runs the integration verifier.
#
# Usage:
#     cd ~/Documents/KAAM
#     chmod +x setup_mac.sh
#     ./setup_mac.sh
#
# Idempotent: re-running upgrades deps in place. Safe to run multiple times.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

# Pick a Python 3.11+ interpreter
PY="$(command -v python3.11 || command -v python3 || true)"
if [[ -z "$PY" ]]; then
  echo "ERROR: python3 not found. Install it first:  brew install python@3.11" >&2
  exit 1
fi
echo "Using interpreter: $PY ($($PY --version))"

# ---------------------------------------------------------------------------
# 1. Shared agent venv  (all 10 agents share one venv; deps are a small union)
# ---------------------------------------------------------------------------
echo ""
echo "=== [1/3] Building shared agent venv at ./.venv ==="
if [[ ! -d ".venv" ]]; then
  "$PY" -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install --quiet --upgrade pip

# Union of every */requirements.txt across the agents (openai, tavily, dotenv, requests).
python -m pip install --quiet --upgrade \
  "openai>=1.40.0" \
  "tavily-python>=0.5.0" \
  "python-dotenv>=1.0.0" \
  "requests>=2.31.0"
echo "  agent deps installed: openai, tavily-python, python-dotenv, requests"
deactivate

# ---------------------------------------------------------------------------
# 2. knowledge-base corpus venv  (heavier: transcript scraping + enrichment)
# ---------------------------------------------------------------------------
echo ""
echo "=== [2/3] Building knowledge-base venv at ./knowledge-base/.venv ==="
if [[ -d "knowledge-base" ]]; then
  if [[ ! -d "knowledge-base/.venv" ]]; then
    "$PY" -m venv knowledge-base/.venv
  fi
  # shellcheck disable=SC1091
  source knowledge-base/.venv/bin/activate
  python -m pip install --quiet --upgrade pip
  # Corpus tooling (per knowledge-base/CLAUDE.md). google-genai/anthropic only needed
  # if you re-run enrichment; installed here so all three pipelines are ready.
  python -m pip install --quiet --upgrade \
    "yt-dlp" \
    "youtube-transcript-api" \
    "python-dotenv" \
    "openai" \
    "google-genai"
  echo "  corpus deps installed: yt-dlp, youtube-transcript-api, python-dotenv, openai, google-genai"
  deactivate
else
  echo "  (knowledge-base/ not present — skipping)"
fi

# ---------------------------------------------------------------------------
# 3. Verify integrations
# ---------------------------------------------------------------------------
echo ""
echo "=== [3/3] Running verify_integrations.py ==="
"$PY" verify_integrations.py || {
  echo ""
  echo "⚠️  Verifier reported FAIL(s). Common causes:"
  echo "    - knowledge-base/skills/ not copied → run: (cd knowledge-base && ./install_skills.sh)"
  echo "    - a framework .md missing under an agent → check the FAIL detail above"
  exit 1
}

echo ""
echo "============================================================"
echo "✅ Python environments built + integrations verified."
echo ""
echo "Next (manual — see MIGRATION_TO_MAC.md):"
echo "  §4  Restore MCP servers   (claude mcp add ...) + restart + /mcp Apify OAuth"
echo "  §5  Reinstall plugins     (/plugin install firecrawl@… figma@…)"
echo "  §6  Re-home the memory dir (~/.claude/projects/-Users-<you>-Documents-KAAM/memory/)"
echo "  §7  git clone ruvnet/claude-flow ~/ruflo   (optional reference playbooks)"
echo "  §8  Log in → account connectors auto-reconnect"
echo "============================================================"
echo ""
echo "To use an agent venv in your shell:  source .venv/bin/activate"
