# Security rules

This repository is **public**. Security comes first.

## Never commit
- API keys, bot tokens, passwords, connection strings, webhook secrets, `N8N_ENCRYPTION_KEY`.
- Telegram user/chat IDs, server IPs, internal hostnames.
- Real meal messages, transcripts, DB dumps, screenshots with data.
- Raw n8n exports. They can contain `pinData` (real messages), credential IDs and hardcoded values.

## Guards in this repo
1. `.gitignore` excludes `.env*`, `reference/`, `data/`, dumps.
2. **gitleaks** runs as a pre-commit hook (`pre-commit install`) and in GitHub Actions on every push and PR.
3. `scripts/sanitize_n8n_workflow.py` strips private fields from n8n exports and **fails** if it finds
   secret-looking values. CI runs it in `--check` mode on `n8n/workflows/`.
4. Test fixtures are synthetic.

## Runtime rules
- Telegram webhook uses `secret_token`. n8n rejects calls without the matching header.
- Only `TELEGRAM_ALLOWED_USER_ID` gets processed. Anyone else: no reply, no Claude call.
- Secrets live in the n8n credential store (encrypted with `N8N_ENCRYPTION_KEY`; keep an offline backup of that key).
- Separate Anthropic API key for this project, with a spend limit.
- Azure SQL: firewall allows only the n8n server IP, TLS on, app user has only SELECT/INSERT/UPDATE on schema `meals`.
- Azure: budget alert on the subscription; DB free offer set to auto-pause when the free limit is reached.
- Keep n8n updated. Protect the editor (strong auth + 2FA, ideally IP allow-list or SSH tunnel).

## If a secret leaks
1. **Revoke/rotate it first** (BotFather `/revoke`, Anthropic console, Azure password reset).
2. Then clean git history. Deleting the file in a new commit is not enough: the secret stays in history.
