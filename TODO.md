# TODO

What to do now and what is done. Goals, design and reasons are in [PLAN.md](PLAN.md).

Tick a box by changing `[ ]` to `[x]`. 👤 = me, 🤖 = Claude. This file is public: no IDs, tokens or server names.

## Now: 1.0 Close the security gaps

- [x] 👤 Confirm Telegram is a **bot** from BotFather with a private chat, not a channel
- [x] 👤 Turn off adding the bot to groups (BotFather `/setjoingroups`)
- [x] 👤 Save the bot token only as an n8n credential
- [x] 👤 Turn on 2FA for the n8n owner account
- [x] 👤 Keep an offline copy of `N8N_ENCRYPTION_KEY` (password manager)
- [ ] 👤 Test restoring one backup into a throwaway container without network access
- [x] 🤖 Sanitizer: remove node IDs and the `errorWorkflow` ID, replace my Telegram ID with a placeholder

## Next: 1.1 Bot answers only me

- [ ] Workflow: Telegram Trigger restricted to my user ID → reply "✅ dostałem: …"
- [ ] Check whether n8n verifies Telegram's webhook `secret_token`
- [ ] Test: I get a reply, another Telegram account gets none
- [ ] Commit the sanitized workflow

## Later

### 1.2 Text → Claude → reply (nothing saved yet)
- [ ] 👤 Create a separate Anthropic API key with a spend limit
- [ ] 🤖 Update `docs/claude-request.md`: model name in the workflow instead of `$env`
- [ ] Workflow: text → Claude → validate → confirmation message
- [ ] Try the synthetic test messages and tune the prompt

### 1.3 Save to Azure SQL
- [ ] 👤 Decide Q-B: buffer in n8n Data Tables, batches to Azure (PLAN §9)
- [ ] 🤖 Update the plan and migration to match the decision
- [ ] 👤 Azure: subscription, budget alert, free database, firewall (`docs/azure-sql-setup.md`)
- [ ] 👤 Run the migrations
- [ ] Save meals and items; on failure reply "❌ nie zapisano" and keep the message for retry

### 1.4 Voice
- [ ] Whisper → same path as text
- [ ] Photo → reply that photos are not supported yet

### 1.5 Grouping
- [ ] Several messages → one meal (PLAN §5)

### Finish Phase 1
- [ ] One week of real use, at least 90% of meals logged

## Done

- [x] Existing notes workflow exported and reviewed
- [x] GitHub repo with secret scanning, sanitizer and tests
- [x] First version of the database schema, prompt, JSON schema and test messages
- [x] n8n in Docker with HTTPS, web login works
- [x] Nightly n8n backup, fetched to the laptop
- [x] Telegram set up
