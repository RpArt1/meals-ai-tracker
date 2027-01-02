# Meals AI Tracker

Personal meal tracker. I describe a meal on Telegram (text or voice, in Polish). An n8n workflow sends it
to Claude, which returns structured data, and the result is stored in Azure SQL:

- processing level per meal (NOVA 1–4: 1–2 healthy, 3 intermediate, 4 avoid)
- list of distinct vegetables and vegetable portions (legumes count, potatoes don't)
- macros (protein / fat / carbs), meal type, place, time

Weekly analysis comes in a later phase. See [PLAN.md](PLAN.md).

## Repository layout

| path | what |
|---|---|
| `PLAN.md` | goals, decisions, phases |
| `TODO.md` | current tasks and progress |
| `db/migrations/` | Azure SQL (T-SQL) schema |
| `docs/` | setup guides (Azure SQL, Claude request) |
| `prompts/` | versioned extraction prompt |
| `schemas/` | JSON schema of the model output |
| `n8n/workflows/` | **sanitized** n8n workflow exports only |
| `scripts/` | helper scripts (sanitizer) |
| `tests/` | synthetic fixtures and tests — no real data |

## Security

This repo is public. Read [SECURITY.md](SECURITY.md) before committing anything.

One-time setup on your machine:

```bash
pipx install pre-commit   # or: pip install --user pre-commit
pre-commit install
```

Before committing an n8n export:

```bash
python3 scripts/sanitize_n8n_workflow.py reference/my-export.json -o n8n/workflows/meals-intake.json
```

Run tests:

```bash
python3 -m unittest discover -s tests -v
```
