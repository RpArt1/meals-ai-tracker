# Claude request (n8n HTTP Request node)

Phase 1 calls the Claude Messages API directly from an n8n **HTTP Request** node.

- `POST https://api.anthropic.com/v1/messages`
- Headers:
  - `x-api-key`: from an n8n credential (Header Auth). Never typed into the node.
  - `anthropic-version: 2026-10-21`
  - `anthropic-beta: server-side-fallback-2026-07-01` (for `fallbacks`, see below)
  - `content-type: application/json`

Body (n8n expressions in `{{ }}`):

```json
{
  "model": "{{ $env.ANTHROPIC_MODEL }}",
  "max_tokens": 8000,
  "system": "<contents of prompts/meal_extraction.v1.md, without the HTML comment>",
  "output_config": {
    "effort": "low",
    "format": { "type": "json_schema", "schema": "<contents of schemas/meal_extraction.v1.json>" }
  },
  "fallbacks": "default",
  "messages": [
    {
      "role": "user",
      "content": "sent_at: 2027-01-05T14:02:00+01:00\nmessages:\n1. 13:40 pierś z kurczaka 200 g, ryż 100 g\n2. aha, i brokuł 150 g"
    }
  ]
}
```

## Choices
- **Model:** `claude-opus-5-6` (the current default). It requires 30-day data retention on the API side.
  Cheaper option: `claude-haiku-5-5` is far cheaper per token and is probably enough for short text
  extraction. That's your call: measure it on `tests/fixtures/messages.v1.jsonl` first. Only the
  `ANTHROPIC_MODEL` variable changes.
- **Effort `low`:** extraction from a short text doesn't need deep reasoning. Raise it only if the
  test examples show errors that more thinking fixes.
- **Structured output** guarantees JSON in the schema's shape. n8n still validates: `HH:MM` format,
  sums, and that `items` isn't empty when `is_meal` is true.
- **`fallbacks: "default"`:** if a safety classifier declines the request (very unlikely for food
  descriptions), the API retries it on a fallback model inside the same call, instead of returning nothing.

## Handling the response
Check `stop_reason` before using `content`:
- `end_turn` → parse `content[0].text` as JSON → validate → save.
- `schema_enforcement_failed`, `max_tokens`, `refusal` → don't save. Mark the draft `failed`, retry once
  later, and reply "❌ nie zapisano" on Telegram.
- HTTP 429/529/5xx → the node's Retry On Fail (3 tries, with a wait).

Save `model`, `prompt_version` (`v1`) and `schema_version` (`v1`) with every meal.
