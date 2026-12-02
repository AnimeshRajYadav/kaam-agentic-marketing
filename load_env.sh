#!/usr/bin/env bash
# load_env.sh — macOS/Linux port of load_env.ps1.
# Loads a given agent's .env into the CURRENT shell session.
#
# Usage (note the leading `source` / `.` — required so vars stick in your shell):
#     source load_env.sh brand_strategy_agent_starter
#     .      load_env.sh social_media_agent_starter
#
# Without `source`, the vars are set in a child process that exits immediately.
#
# NOTE: agent.py auto-loads its own .env via python-dotenv, so this is only needed
# when you want the keys in your interactive shell (e.g. to curl OpenRouter directly).

_agent_dir="${1:-.}"
_script_dir="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
_env_file="$_script_dir/$_agent_dir/.env"

# Allow passing a direct path to a .env too
if [[ -f "$_agent_dir/.env" ]]; then _env_file="$_agent_dir/.env"; fi
if [[ -f "$_agent_dir" ]]; then _env_file="$_agent_dir"; fi

if [[ ! -f "$_env_file" ]]; then
  echo "load_env: .env not found at $_env_file" >&2
  echo "  Copy the example first:  cp $_agent_dir/.env.example $_agent_dir/.env" >&2
  return 1 2>/dev/null || exit 1
fi

_loaded=0
while IFS= read -r line || [[ -n "$line" ]]; do
  line="${line#"${line%%[![:space:]]*}"}"   # ltrim
  [[ -z "$line" || "${line:0:1}" == "#" ]] && continue
  if [[ "$line" =~ ^([A-Za-z_][A-Za-z0-9_]*)[[:space:]]*=[[:space:]]*(.*)$ ]]; then
    name="${BASH_REMATCH[1]}"
    value="${BASH_REMATCH[2]}"
    value="${value%\"}"; value="${value#\"}"     # strip surrounding double quotes
    value="${value%\'}"; value="${value#\'}"     # strip surrounding single quotes
    export "$name=$value"
    _loaded=$((_loaded+1))
    # mask secrets in confirmation output
    if [[ ${#value} -gt 12 ]]; then disp="${value:0:8}..."; else disp="$value"; fi
    echo "  $name = $disp"
  fi
done < "$_env_file"

echo "Loaded $_loaded variables from $_env_file"
