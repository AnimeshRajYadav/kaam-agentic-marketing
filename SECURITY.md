# Security

## Your API keys

KAAM ships with **no credentials**. Every user brings their own keys, and they live only in your local `.env` files, which git ignores.

- Put keys in `.env` (repo root) or `<agent>/.env`. **Never** in `.env.example`, code, prompts or issues.
- Set a **credit limit** on your OpenRouter key (OpenRouter → Keys → edit → limit). A leaked key can then only cost you that much.
- Use separate keys per project so one can be revoked without breaking others.
- If a key is ever exposed: revoke it at the provider first, then remove it from the code. Deleting a commit does **not** un-leak a key.

## Safeguards in this repo

| Layer | What it does |
|---|---|
| `.gitignore` | `.env`, `.env.local` and `.mcp.json` are never tracked, at any depth |
| `pre-commit` + gitleaks | Blocks a commit locally if it contains a key (`pre-commit install` once) |
| GitHub secret scanning | Scans every push and alerts on any exposed credential |
| GitHub push protection | Rejects pushes containing known token formats before they land |

## Reporting a vulnerability

Please open a private security advisory on this repository (Security → Report a vulnerability) rather than a public issue.
