# DeepSeek integration

The v0.5 DeepSeek adapter implements the existing GameMaster port. It uses the official Chat Completions endpoint with non-thinking mode, JSON Output for classification and plain text for narration. The domain engine and SQLite schema remain unchanged. The existing campaign is scripted; the provider does not create new world objects or mutate state.

## Acceptance criteria

- A valid classifier result selects exactly one current legal option; arbitrary effects are never accepted.
- Buttons bypass classification. Classification failures leave the game revision unchanged. Narration failures return authoritative events after commit.
- Both Russian and Belarusian locale instructions are supported.
- The API check makes one bounded request and does not require Telegram or a game database.
- The paid Telegram mode requires an allowlist or explicit public-access opt-in. Private chat IDs are discoverable with `/id` without a model request.
- Provider errors and usage logs do not disclose credentials, player text, or raw provider responses.

## Verification

Run `PYTHONPATH=src python3 -m unittest discover -s tests -v`. Automated tests use mocked HTTP and Telegram APIs. Run `PYTHONPATH=src python3 -m questengine --check-deepseek` with your local API key for live verification.

## Remaining limitations

Calls are synchronous and sequential. There is no hard spending cap, RAG, autonomous NPC behavior, function calling, or narrative consistency verification. The model may still generate prose inconsistent with authoritative events.
