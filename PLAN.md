# Meals AI Tracker — Plan (draft v0.4)

> Status: **draft**. Open questions are marked **❓**, tasks for the owner are marked **👤 TODO**.
> Last updated 2027-01-02. **Current tasks and progress are tracked in [TODO.md](TODO.md)**; if the two differ,
> TODO.md is right.

## 1. Goal

Log every meal with minimal friction (Telegram: text / voice / photo, in Polish) and turn it into
structured data that answers, week by week:

- How **regularly** do I eat? (meal times, gaps, skipped meals)
- How **processed** is my food? (NOVA per meal → % of "clean" meals, % ultra‑processed)
- How many **different vegetables** and how many **portions** do I eat?
- How many **macronutrients** (makroskładniki: protein, fat, carbs), and which protein sources?

Not a goal: 100% precision. "Roughly right on average" is fine for v1. Macros are estimated by the AI,
precise when weights are given ("200 g piersi z kurczaka, 100 g ryżu, 5 łyżeczek oliwy, 150 g brokuła"),
rough for photos. kcal is not stored but can be calculated from macros in reports (4/9/4).

### Success after 1 month
- ≥ 90% of meals logged.
- Weekly numbers available: % clean meals, % NOVA 4, distinct vegetables, vegetable portions, protein sources.

### Guiding priorities
1. **Security first.** The repo is public. No secrets, no personal data, no real meal samples in git, ever.
2. **Small steps.** Each phase is usable on its own; later phases may rebuild earlier ones.

---

## 2. Architecture (target for Phase 1)

```
Telegram (new, dedicated bot)
   │  text / voice / photo (+ optional caption)
   ▼
n8n on own server (HTTPS, public domain)
   ├─ 1. Guard: accept only my Telegram user/chat ID, verify webhook secret token
   ├─ 2. Normalize: voice → Whisper → text; photo → image for vision model
   ├─ 3. Buffer: store message in `inbox` table, attach to an open "meal draft"
   ├─ 4. Flush (schedule, e.g. every 1 min): drafts idle > N minutes → close
   ├─ 5. Extract: Claude (vision) + fixed prompt → strict JSON (schema vX)
   ├─ 6. Validate JSON → insert into `meals` + `meal_items`
   └─ 7. Reply on Telegram with a short summary of what was saved
   ▼
Azure SQL Database (free offer) — decided
```

Why a DB‑backed buffer instead of a "Wait" node: n8n executions are independent, so merging several
messages into one meal needs shared state. Storing every message first and closing drafts on a
schedule is simple, survives restarts, and makes Phase 2 corrections easy.

---

## 3. Data model (draft)

### `meals`
| field | type | notes |
|---|---|---|
| id | uuid | |
| eaten_at | datetime (tz) | stated time if given in message, else time of first message. Timezone: Europe/Warsaw |
| eaten_at_source | enum | `stated` \| `message_time` |
| logged_at | datetime | when draft was closed |
| meal_type | enum | `śniadanie` \| `drugie_śniadanie` \| `obiad` \| `podwieczorek` \| `kolacja` \| `przekąska` \| `napój`. Auto from time windows below, overridable by message |
| place | enum | `home` \| `restaurant` \| `takeaway` \| `ready_made` (store) \| `work/canteen` \| `unknown` |
| summary_pl | text | one‑line description in Polish |
| nova_meal | 1–4 | **primary metric**, see rule below |
| nova_reason | text | short justification (helps tune prompt later) |
| health_class | enum | derived from nova_meal: 1–2 → `zdrowy`, 3 → `pośredni`, 4 → `unikać` |
| veg_portions | decimal | estimated, 1 portion ≈ 80 g |
| protein_g | decimal, nullable | AI-estimated |
| fat_g | decimal, nullable | AI-estimated |
| carbs_g | decimal, nullable | AI-estimated |
| macros_basis | enum | `weights_given` (precise) \| `estimated_portions` (rough, e.g. photo) |
| input_kinds | set | `text`, `voice`, `photo` |
| confidence | enum | `low` \| `medium` \| `high` (e.g. photo-only = lower) |
| model, prompt_version, schema_version | text | so old records can be re‑interpreted later |

### `meal_items` (one row per ingredient)
| field | type | notes |
|---|---|---|
| meal_id | fk | |
| name_pl | text | as understood |
| canonical_pl | text | normalized base form ("pomidor", not "pomidorki koktajlowe") — required for counting **distinct** vegetables |
| category | enum | `vegetable` \| `fruit` \| `legume` \| `protein` \| `grain` \| `dairy` \| `fat` \| `sweet` \| `drink` \| `other` |
| nova | 1–4 | per‑ingredient; cheap to get, lets us change the meal rule later |
| portions | decimal, nullable | mainly for vegetables |
| weight_g | decimal, nullable | as stated, or estimated |
| weight_stated | bool | true when I gave the weight |
| protein_g, fat_g, carbs_g | decimal, nullable | per item; meal totals are their sum |
| is_protein_source | bool | |

Fruit is **not** a vegetable and is not tracked in stats for now (it still gets category `fruit`, so it can
be reported later without re-processing).

**Legumes count as vegetables** (variety and portions). Defaults, changeable later: potatoes do **not**
count (starch, like in "5 a day"). Garlic, onion and fresh herbs count toward **variety** but not portions
unless the amount is real (e.g. 80 g of onion).

Weights are assumed **cooked** by default. Saying "surowy", "suchy" or "przed gotowaniem" next to an item
marks it as raw (`weight_state` = `cooked` \| `raw`).

### Meal type time windows (configurable, Europe/Warsaw)
| time | type |
|---|---|
| < 12:00 | śniadanie |
| 12:00–14:00 | drugie śniadanie |
| 14:00–18:00 | obiad |
| ≥ 18:00 | kolacja |

`podwieczorek` has no time window and is used only when I say so. `przekąska` and `napój` depend on
what was eaten, not when: the AI sets them (e.g. an apple at 10:30 is a przekąska, a coffee is a napój).
Drinks: log only non-water ones.

Proposed meal NOVA rule (to confirm): the **highest NOVA among ingredients that are a meaningful part of
the meal**, ignoring small amounts of condiments/spices. Per‑ingredient NOVA is stored anyway, so the
rule can change later without re-processing.

### `inbox` (buffer, short‑lived)
Telegram message id, chat id, received_at, kind, text/transcript, Telegram `file_id` for photos (not the
image itself), draft id, status. **Text is kept** (typed or transcribed) so meals can be re-processed with
a better prompt later. Audio and photos are not stored.

---

## 4. Storage options

| option | cost | pros | cons |
|---|---|---|---|
| **Azure SQL Database – free offer** (serverless) | €0 within monthly free limits (verify current terms); set "auto‑pause when limit reached" so it can't bill | learning Azure (side goal), real SQL for analysis, n8n has a Microsoft SQL node, managed backups | cold start after auto‑pause (first insert may need a retry), firewall/IP setup |
| Postgres on own server | €0 | simplest, fastest, full control | you own backups; no Azure learning |
| Airtable | free tier | nice UI for browsing/editing | SaaS holds health‑ish data, API limits, weaker for analytics |

**Decision:** Azure SQL free offer, with a **budget alert** on the subscription. Firewall allows only
the n8n server's IP, and a dedicated DB user that can only insert/select (no DDL) is used by n8n.

---

## 5. Message grouping (the tricky part)

Requirements in conflict:
- A: several messages (photo → text → "oh, and also…") must merge into **one meal**.
- B: when backfilling a day, consecutive messages must be **separate meals** without waiting.

Decided:
1. **Debounce window** (configurable, default 2 min): a plain message within the window joins the open
   draft. Each new message resets the timer.
2. **Telegram reply** to an earlier message → always joins *that* meal (also works after the window).
3. **A time starts a new meal**: a message with a time (e.g. `8:00 owsianka z jabłkiem`) closes the current
   draft and starts a new one, with `eaten_at` set to that time.
   ❓ Q-A: this clashes with "photo first, then a text with the time". Proposal: only a time at the
   **start** of a message starts a new meal. To add a time to a photo, put it in the caption or reply to
   the photo.
4. Optional later: inline buttons under the bot's reply — `✅ zapisz teraz` / `➕ nowy posiłek`.

Times must be recognized in written **and dictated** forms: `8:00`, `8.00`, `8`, `o ósmej`,
`wpół do dziewiątej`, `13:40`, `wczoraj 19:00`. Whisper may turn speech into words or digits; the parser
handles both.

### Message format (Phase 1: text and voice only)

Only **what you ate** is required. Everything else is optional and makes the data better:

| what | example | if missing |
|---|---|---|
| time (at the **start**) | `13:40`, `o ósmej`, `wczoraj 19:00` | time the message was sent |
| items | `pierś z kurczaka, ryż, brokuł` | — (required) |
| amounts | `200 g`, `2 jajka`, `5 łyżeczek`, `pół talerza`, `garść` | AI estimates a normal portion (macros less precise) |
| raw/dry weight | `ryż 70 g suchy` | weights are taken as cooked |
| place | `w restauracji`, `na wynos`, `gotowe ze sklepu` | home |
| meal type | `przekąska`, `podwieczorek` | from time windows (§3) |
| brand / ready product | `jogurt Danone`, `parówki` | helps NOVA |

Examples:
```
13:40 pierś z kurczaka 200 g, ryż 100 g, 5 łyżeczek oliwy, brokuł 150 g
```
```
o ósmej owsianka na mleku, 60 g płatków suchych, banan, garść orzechów
```
```
kebab na wynos, duży, z surówką
```
```
kawa z mlekiem
```
One message = one meal. A follow-up within 2 min ("aha, jeszcze sos czosnkowy") is added to that meal.

Note on photo time (later phases): Telegram removes EXIF from compressed photos, so the **send time** is used, not the time
the photo was taken. (Sending as a "file" keeps EXIF, but that's awkward; not planned.)

---

## 6. Security baseline (applies from Phase 0)

**Repo (public)**
- `.gitignore` for `.env`, n8n data, exports with real data.
- **Secret scanning**: `gitleaks` as a pre‑commit hook **and** in a GitHub Action on every push/PR.
- n8n workflow exports go through a **sanitize script** before commit: strip `pinData` (real messages!),
  `staticData`, credential IDs, webhook IDs, hardcoded chat IDs → replaced by env vars / placeholders.
- Only `.env.example` with placeholder values is committed.
- No real meal data, screenshots, or DB dumps in the repo. Test fixtures are synthetic.
- GitHub: branch protection on `main`, Dependabot/security alerts on, Actions with minimal permissions.

**Telegram bot**
- Webhook with `secret_token`; n8n rejects requests without it.
- Hard allow‑list on my Telegram user ID — anyone else gets no reply and no LLM call (protects API cost too).

**n8n / server**
- Keep n8n updated (it has had serious security advisories recently); basic auth/SSO + 2FA on the editor.
- Credentials only in n8n's credential store (encrypted with `N8N_ENCRYPTION_KEY`, which is backed up offline).
- Restrict editor access (IP allow‑list or VPN/SSH tunnel) if practical; webhooks stay public.

**APIs & DB**
- Separate Anthropic API key for this project with a spend limit; separate Whisper key/config.
- DB: TLS, IP firewall, least‑privilege user, Azure budget alert.

**Deployment automation (later)**
- If GitHub Actions deploys to the server or n8n API: use a dedicated deploy key/API key with minimal scope,
  stored in GitHub Actions secrets, `environment` protection rules; never run deploy jobs on PRs from forks.

---

## 7. Phases

### Phase 0 — Setup & discovery
Goal: everything ready to build, and enough information for a precise Phase 1 plan.

- ✅ Existing notes workflow exported (kept outside the repo). It does: Telegram voice → OpenAI Whisper API →
  GPT-4 clean-up → Markdown note in Dropbox. Before importing it into n8n 3.x, replace its Function node with
  a Code node.
- ✅ n8n 3.7.9 running in Docker behind a reverse proxy with HTTPS; web login works (`n8n/docker/`).
- ✅ Nightly n8n backup on the server, fetched to the laptop. A restore has **not** been tested yet.
- ✅ GitHub repo created.
- ✅ Telegram set up (2027-01-02). ❓ Confirm it is a **bot with a private chat**, not a channel (see 1.0).
- 👤 TODO: Azure: subscription, budget alert, database, migrations (`docs/azure-sql-setup.md`).
  Not needed before step 1.3.
- ✅ Me: repo scaffolding — README, `.gitignore`, `.env.example`, gitleaks pre‑commit + GitHub Action,
  sanitize script for workflow exports (+ tests), SECURITY.md.
- ✅ Me: SQL migrations (`db/migrations/`), Azure setup guide (`docs/azure-sql-setup.md`), extraction prompt v1
  (`prompts/`), output JSON schema (`schemas/`), Claude request spec (`docs/claude-request.md`),
  18 synthetic test messages (`tests/fixtures/messages.v1.jsonl`).
- Note: the implemented DB/schema use Polish ASCII codes for `place` (`dom`, `restauracja`, `na_wynos`,
  `gotowe_ze_sklepu`, `praca`, `inne`, `nieznane`) and meal types (`sniadanie` … `napoj`).

**Done when:** repo exists with security scaffolding, n8n runs, bot exists. (Creating the DB moved to step 1.3.)

### Phase 1 — MVP tracker
Built in small steps. Each one works on its own and is tested before the next one starts.

**1.0 Close the security gaps (before the first workflow)**
- 👤 TODO: 2FA on the n8n owner account.
- 👤 TODO: offline copy of `N8N_ENCRYPTION_KEY` (password manager). Without it the credentials in a backup
  can't be decrypted.
- 👤 TODO: one restore test of a backup into a throwaway container, started without network access so
  restored workflows can't run against real services.
- 👤 TODO: confirm the bot: created in BotFather, you chat with it privately, groups disabled
  (`/setjoingroups`). Store the token only as an n8n credential.
- Me: sanitizer: also remove node IDs and the `errorWorkflow` ID, and replace the Telegram trigger's user/chat
  ID restriction with a placeholder (today such an export is rejected, not cleaned).

**1.1 Bot answers only me**
- Telegram Trigger with "Restrict to User IDs" → reply "✅ dostałem: …". No AI, no database.
- Check whether n8n's trigger sets and verifies Telegram's webhook `secret_token`; its docs don't say.
- Telegram allows one webhook per bot, so testing in the editor takes over the live one. Fine for now; use a
  second test bot once the tracker is in daily use.
- **Done when:** I get a reply, another Telegram account gets none, and the sanitized workflow is in git.

**1.2 Text → Claude → reply**
- One message = one meal. Extraction per `docs/claude-request.md`, validation, confirmation message (§9).
- Nothing is saved yet. Use it to tune the prompt on `tests/fixtures/messages.v1.jsonl`.
- 👤 TODO: separate Anthropic API key with a spend limit.
- `$env` is blocked in expressions by default in current n8n. Keep it blocked; put the model name in the
  workflow and update `docs/claude-request.md`.
- **Done when:** the synthetic examples give sensible NOVA, vegetables and macros.

**1.3 Save to Azure SQL**
- 👤 TODO: create the database (`docs/azure-sql-setup.md`).
- Save `meals` + `meal_items`. On failure reply "❌ nie zapisano" and keep the message for retry.
- Needs Q-B (§9) decided first.

**1.4 Voice** — Whisper → the same path as text. A photo gets the reply "zdjęcia jeszcze nie obsługiwane,
opisz posiłek tekstem".

**1.5 Grouping** — several messages → one meal, per §5.

**Done when:** one week of real use, ≥ 90% meals logged, no manual DB fixing needed.

### Phase 2 — Corrections & convenience (+ photos)
- Photo input (+ caption), using the vision model; `macros_basis` = `estimated_portions`.
- Reply to the bot's summary to correct ("bez cebuli", "to było o 14") → re‑extract that meal.
- `/undo` last meal, `/dzis` (today's summary).
- Backfill mode polish, inline buttons.
- Backups/export of the DB (e.g. weekly CSV/JSON to the external drive).
- GitHub Action: validate + deploy workflows via n8n API.

### Phase 3 — Weekly analyzer
- SQL views: % clean meals, % NOVA 4, distinct vegetables, vegetable portions, protein per day/source,
  meal regularity (time spread, gaps, missed meals, late eating).
- Weekly report sent to Telegram on Sunday evening (numbers + short AI commentary).

### Phase 4+ — Goals & refinement
- Personal goals and trends (e.g. "≥ 70% clean meals", "≥ 30 different vegetables/week").
- Dashboard (Azure/Power BI/Grafana/simple web page).
- Prompt evaluation set from (anonymized) real corrections; better photo accuracy.
- English input support.

---

## 8. Decisions log
- Storage: Azure SQL Database (free offer).
- A time in a message starts a new meal (details: Q-A).
- Meal types and time windows: §3.
- Macros (protein/fat/carbs) estimated by AI; weights given in the message make them precise.
- Fruit is not a vegetable. Only non-water drinks are logged.
- Typed/transcribed text is kept; audio and photos are not.
- Timezone: Europe/Warsaw.
- 14:00–18:00 is obiad.
- Weights default to cooked; "surowy"/"suchy" marks raw.
- Fruit not tracked for now.
- Bot sends a confirmation after saving (example below).
- Phase 1 is text + voice only; photos move to Phase 2.
- NOVA per meal: 1–2 = zdrowy, 3 = pośredni (e.g. bread, cheese), 4 = unikać. The weekly report shows the
  share of meals in each class. Meal NOVA = highest NOVA among meaningful items (rule in §3).
- Default for grouping: only a time at the start of a message starts a new meal.

- Legumes count as vegetables.

## 9. Open questions
**❓ Q-B: where does the message buffer live?** §2 keeps it in Azure SQL and checks it every minute. That
doesn't fit the free offer (100,000 vCore seconds/month, auto-pause after a fixed 15 min idle):
- A check every minute would most likely keep the database awake. At the 0.5 vCore minimum that is about
  43,000 vCore seconds a day, so the month's allowance is gone in **2–3 days** and the database then stays
  paused until next month.
- Even one wake-up costs at least 450 vCore seconds (15 min × 0.5), so about 7 a day at most, fewer if the
  memory minimum is billed higher.

Proposal: keep the buffer and unsaved meals in an **n8n Data Table** on the server, reply from there, and write
finished meals to Azure in **one or two batches a day**. Azure stays the long-term store for analysis. The
confirmation message also stops depending on a sleeping database. To check: that the n8n backup includes Data
Tables. If accepted, update §2, §3 `inbox` and the `meal_drafts`/`inbox_messages` tables in the migration.

Sources: [free offer](https://learn.microsoft.com/en-us/azure/azure-sql/database/free-offer?view=azuresql),
[serverless billing](https://learn.microsoft.com/en-us/azure/azure-sql/database/serverless-tier-billing?view=azuresql),
[n8n Data Tables](https://docs.n8n.io/data/data-tables/).

Confirmation message:
```
✅ Obiad, 13:40
kurczak 200 g, ryż 100 g, oliwa 5 łyżeczek, brokuł 150 g
NOVA 1 · warzywa: brokuł (1,9 porcji)
B 69 g · T 30 g · W 38 g   (ryż liczony jako ugotowany)
```
