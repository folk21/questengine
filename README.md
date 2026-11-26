# QuestEngine AI

A playable, rules-driven text adventure with a deterministic domain engine, SQLite persistence, and an optional OpenAI-compatible game master. The default campaign, **Звон пад чорнай вадой (The Bell Beneath the Dark Water)**, is a bilingual Russian/Belarusian mystery (Russian by default) with 16 locations (including three endings), 24 scripted interactions, eight inspectable entities, 12 item types, branching investigation, and a clue journal. The original English campaign remains available with `--world citadel`. The story is fictional.

## Quick start

Python 3.11 or later is required. The prototype has no third-party runtime dependencies. On macOS or Linux:

```sh
PYTHONPATH=src python3 -m questengine
```

Choose a numbered action or type its exact action label. Type `quit` to leave. Run the same command to resume; the default database is `questengine-belarus.db` (`questengine.db` for `--world citadel`). Existing English saves are not migrated. Do not reuse the same custom database for both worlds.

For a separate adventure:

```sh
PYTHONPATH=src python3 -m questengine --game adventure-2 --new
```

Optionally install the package in a virtual environment with `python -m pip install -e .` and use the `questengine` command instead. Installation may require downloading build tooling.

## Telegram bot

1. Open the official [@BotFather](https://t.me/BotFather) in Telegram, send `/newbot`, choose a name and username, and copy the token. Keep it secret.
2. In the project directory, run:

```sh
read -rs "TELEGRAM_BOT_TOKEN?Bot token: "  # zsh (macOS)
export TELEGRAM_BOT_TOKEN
PYTHONPATH=src python3 -m questengine --telegram
```

On other shells, set `TELEGRAM_BOT_TOKEN` using your shell's secure input mechanism. Alternatively, set the environment variable through your deployment secret store.

3. Open your bot in Telegram and send `/start`. Choose inline action buttons or send an action as text. `/status` shows the current scene, `/new` starts a fresh game without deleting the old one, `/journal` shows discovered clues, `/language` opens the language selector, and `/help` lists commands. The bot responds in private chats only. Each chat has a separate persisted game, resumed after a restart. Old buttons cannot apply actions to a changed or restarted game.

### Language selection and upgrading from v0.3

The Silent Bell campaign supports both Russian and Belarusian in the same bot. Send `/language` (or `/lang`) and choose a button, or send `/language ru` or `/language be` directly. The preference is persisted per private chat, including after `/new` and process restarts. The game state, item IDs, flags, revision and world identity are independent of language. Previously sent messages and stored historical turn text are not translated retroactively; a replay may return the original turn text. The journal and current scene are rendered in the selected language. The optional LLM receives a locale-specific narration instruction, but its output language is not guaranteed.

Russian is the default for chats without a saved preference. Use `--language be` to change that default or to run the CLI in Belarusian; use `--language ru` for Russian. The original `citadel` campaign remains English-only.

To preserve progress when upgrading, stop the old bot, back up `questengine-belarus.db` and keep it in the new working directory, or pass its existing absolute path using `--db`. The new preferences table is created automatically without modifying the existing session or game records. Reuse the same bot token; do not start two polling processes for it.

To restrict access, optionally set `TELEGRAM_ALLOWED_CHAT_IDS` to a comma-separated list of numeric private-chat IDs. Otherwise anyone who finds the bot can play, potentially consuming your LLM quota. Configure this before sharing the bot or enabling paid AI mode.

The adapter calls the Telegram Bot API directly using HTTPS long polling. No additional dependencies or public web server are required. Keep the process running to receive messages. Run only one polling instance per bot token; if another instance or webhook is configured, stop it or remove the webhook first. Updates are handled sequentially, so slow model calls can delay other players. Delivery retries can duplicate messages, but not committed gameplay effects. Live Telegram API calls have not been tested in this environment; automated tests use a simulated API.

For DeepSeek mode, follow the setup below. For a different OpenAI-compatible provider, configure the generic LLM mode.

## DeepSeek mode (v0.5)

Use a valid DeepSeek API key from your own account. No SDK or additional dependency is required. The dedicated adapter uses the official `https://api.deepseek.com/chat/completions` endpoint and defaults to `deepseek-flash`. Optionally set `DEEPSEEK_MODEL=deepseek-v4-pro`. Thinking is disabled for both roles to reduce latency and output cost. The model uses JSON Output for intent classification (128 output tokens) and plain text for narration (400 output tokens). The actual output language and narrative consistency remain model-dependent.

In zsh on macOS, enter the keys without putting them into your shell history:

```sh
read -rs "DEEPSEEK_API_KEY?DeepSeek API key: "
export DEEPSEEK_API_KEY
printf '\n'
PYTHONPATH=src python3 -m questengine --check-deepseek
```

The check makes one small billable API call, verifies a JSON response, and exits without starting Telegram or opening the game database. It does not guarantee future availability, language quality, or sufficient credit for an entire game. If it fails, check the key, account balance, model name and network. The application never prints keys or raw provider error bodies. It logs reported token counts (not the player text). The default request timeout is 25 seconds per API call; there is no automatic retry.

To protect your balance, DeepSeek Telegram mode requires an explicit allowlist unless you deliberately pass `--allow-public-ai`. First, start the bot without AI using your existing Telegram token:

```sh
read -rs "TELEGRAM_BOT_TOKEN?Telegram bot token: "
export TELEGRAM_BOT_TOKEN
printf '\n'
PYTHONPATH=src python3 -m questengine --telegram
```

Send `/id` in the private chat with your bot. It returns your numeric private chat ID without starting a game or making an LLM call. Stop the process with Ctrl+C. Set the allowlist and start DeepSeek mode:

```sh
export TELEGRAM_ALLOWED_CHAT_IDS=123456789
PYTHONPATH=src python3 -m questengine --telegram --deepseek
```

Replace the example ID with your own; multiple IDs can be comma-separated. Never run two polling processes for the same token. To retain progress, reuse `questengine-belarus.db` or pass `--db` with the existing database path. Use `/language` to switch languages; language changes and status or journal requests do not call the model. A button action requires one narration request; a valid free-text turn normally requires two requests, one for classification and one for narration. Invalid or ambiguous text may use only the classifier. If classification fails, no action is committed; if narration fails, the committed game events are shown. Stored turns are not regenerated merely because AI mode is enabled.

Use `PYTHONPATH=src python3 -m questengine --deepseek` to play in the terminal without Telegram. Omit `--deepseek` to return to offline mode. The generic `--ai` option remains available, but must not be combined with `--deepseek`.

Provider documentation: [Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/), [JSON Output](https://api-docs.deepseek.com/guides/json_mode/), [Models and Pricing](https://api-docs.deepseek.com/quick_start/pricing/). The integration is tested using mocked HTTP and Telegram responses. Run the check above with your own key for live verification. Player action text, visible game state and discovered clues are sent to DeepSeek; do not enter private or sensitive information. The allowlist is not a per-user spending cap. No tool calling or dynamic world generation has been introduced.

## Optional generic LLM mode

The model classifies player input against a list of legal actions and generates narrative text after a turn is committed. Numbered choices skip classification. The offline implementation uses exact labels and deterministic narration.

```sh
export LLM_BASE_URL=https://api.openai.com/v1
export LLM_MODEL=your-model-id
export LLM_API_KEY=your-api-key
PYTHONPATH=src python3 -m questengine --ai
```

Set the endpoint and model ID to match your provider. API calls are made via the standard library to `/chat/completions`; not all providers support the same parameters. Never commit real API keys. Provider calls may incur costs. The adapter was tested with mocked responses, not a live model. Free-form input in any language is dependent on model behavior. Model narration is not authoritative and may still contradict game facts; mechanical events and state are shown separately.

## Architecture

- `domain`: immutable state, typed actions, world definitions, game rules, dice port.
- `application`: turn orchestration, repository and game-master protocols.
- `persistence`: SQLite state and turn records; atomic commits and optimistic revisions.
- `ai`: offline game master and optional HTTP adapter.
- `worlds`: canonical campaign definitions and a Russian text overlay keyed by stable IDs.
- `interfaces`: terminal interaction and Telegram Bot API adapter.
- `bootstrap`: composition root.

Only the domain engine can authorize and resolve an action. A model response can select a legal option but cannot supply arbitrary rewards or modify the database. Presentation is generated after commit; a failed narration uses deterministic event descriptions. Duplicate request IDs return the stored turn. Concurrent attempts can perform speculative work but only one revision can commit.

## Tests

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

No network or API key is required. The test suite covers campaign completion, restart persistence, checks and healing, death, invalid commands, duplicate requests, stale revisions, conflicting commits, provider response validation, provider failures, the domain import boundary, Telegram session isolation, callbacks, replay protection, restart behavior, and an end-to-end Telegram game using a fake API, language preference persistence, legacy session schema compatibility, all Russian endings, a 50-turn playthrough switching language every turn, and DeepSeek payloads, response validation, credential-safe errors, token usage, fallback, idempotency, access control and bilingual Telegram integration. See `docs/demo-transcript.txt` for a successful offline playthrough.

## Prototype scope and limitations

The draft target specification is in `docs/mvp-spec.md`. This prototype implements a subset: two handcrafted campaigns accessible from CLI and Telegram, one unique instance per item, binary world flags, and an optional model adapter. The current context contains the visible location, inventory, HP, status, discovered journal clues, and legal options, not retrieved history. All legal options are listed in the CLI, rather than limiting suggestions to four. There is no RAG, autonomous NPC system, tool-calling API, generated media, generalized combat, schema migration framework, Pydantic, or automated live-model evaluation. Dice are injected for reproducible tests. The lockpick rule and escape/death messages are campaign-specific simplifications. The SQLite repository is intended for a local file, not `:memory:`. The current turn records omit the original free-text input. These are explicit prototype limitations, not completed specification requirements.
