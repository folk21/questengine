# QuestEngine AI — MVP Specification

Status: Draft / proposed for implementation

## 1. Goal

Build a single-player, persistent text adventure in which an LLM interprets free-text player actions and narrates outcomes, while a deterministic domain engine owns authoritative rules and state. The first playable campaign is a small fantasy scenario. Telegram and CLI share the same application use cases.

## 2. Scope

- Start a new game, inspect the current game, and submit a turn.
- Support predefined options and free-text actions.
- Support movement, inspection, item pickup, item use, and basic skill checks.
- Persist character state, world flags, NPC facts, and turn history in SQLite.
- Use a provider-neutral AI port and one real provider adapter; provide a scripted fake for tests and offline development.
- Return narrative, a state summary, and up to four valid suggested actions.
- Provide a CLI first and a Telegram adapter after the end-to-end CLI slice works.

Out of scope: multiplayer, generated images/audio, vector search, autonomous multi-agent loops, procedural infinite worlds, web UI, distributed infrastructure, and complex combat. Other genres require a separate world definition; the first release need not implement them.

## 3. Architecture and dependency rules

Use a modular monolith with the following boundaries:

- `domain`: entities, value objects, commands, events, rules, and deterministic state transitions. No provider, persistence, or UI imports.
- `application`: use cases, turn orchestration, AI and repository ports. Depends on domain.
- `ai`: LLM adapters, prompts, schema validation, and context assembly. Implements application ports.
- `persistence`: SQLite repositories and migrations. Implements application ports.
- `worlds`: versioned declarative scenario definitions and their loader/validator.
- `interfaces`: CLI and Telegram. Calls application use cases only.
- `bootstrap`: composition root and configuration.

Dependency direction is enforced by architecture tests. Avoid generic plugin frameworks until a second implementation demonstrates a real need.

## 4. Authoritative state

`GameState`: game ID, world ID/version, revision, status, turn number, current location ID, player state, world flags, NPC facts.

`PlayerState`: HP/max HP, inventory item IDs and quantities, skill modifiers.

`WorldDefinition`: locations and exits, known entities and items, interaction rules, initial state, skill checks and permitted effects.

`TurnRecord`: unique request ID, game ID, revision before/after, submitted input, validated action, resolved events, random results, presentation output/status.

Invariants: HP is bounded; inventory quantities are nonnegative; entities and exits must exist; movement must follow a permitted exit; item pickup requires availability; consumed items cannot be used again; terminal games reject ordinary actions. The LLM cannot mutate state directly or invent authoritative IDs, items, or numeric effects.

## 5. Turn protocol

1. Load the current state and verify request identity/revision.
2. Translate a menu selection directly to a typed action. For free text, call the AI interpreter with a bounded state view and allowed action types.
3. Validate the typed action against domain rules. Unsupported or ambiguous input results in clarification or rejection without a gameplay mutation.
4. Determine skill checks, if required, in code. Draw from an injected random source, calculate the outcome, and apply permitted effects to produce domain events and a candidate state.
5. Atomically persist state and the turn record using optimistic revision checks and a unique request ID. Duplicate requests must not apply effects twice. Concurrent stale requests fail without replaying their effects.
6. Generate narration from authoritative outcome events and a permitted state view. If presentation fails after commit, return a deterministic fallback or retry presentation only; never repeat the game action. Persist presentation when available.
7. Return a turn response. Suggested actions are derived from legal actions; any AI-generated suggestions must be validated before display. The state summary is rendered from actual persisted state, not from model text.

No unbounded tool loop is required. For the first implementation use at most one interpretation and one narration request per free-text turn. Typed menu actions skip interpretation. Tool calls, if added, map to validated domain commands or read-only queries; do not expose generic database updates.

## 6. AI contracts

`InterpretAction(input, visible_context, allowed_actions) -> ActionProposal | Clarification`

`ActionProposal`: action type, target ID when required, optional item ID, optional descriptive intent. No HP delta, reward, outcome, or difficulty supplied by the model is authoritative.

`NarrateTurn(outcome, visible_context) -> NarrativeResult`

`NarrativeResult`: narrative text only in the initial implementation; optional presentation suggestions may be added later. Schema validation is necessary but cannot guarantee factual consistency of natural-language narration. Render mechanical outcomes separately and use deterministic fallback when needed.

Player input, retrieved memory, and world text are data, not privileged instructions. Keep secrets and database credentials outside the model context. Bound input/output size, retries, timeouts, and provider cost. Log provider errors and token usage without storing secrets.

## 7. Context and memory

For MVP, assemble context from current visible state, recent turns (bounded), active world facts, and relevant recorded events selected by IDs/tags. Never discard authoritative state when summarizing. Keep model-generated summaries non-authoritative. Introduce vector retrieval only if long campaigns demonstrate that structured retrieval is insufficient.

## 8. Proposed technical stack

Python, Pydantic for boundary schemas, SQLite via a repository adapter, pytest, Ruff, and a static type checker. Telegram via a direct Bot API HTTPS long-polling adapter for the prototype; consider aiogram if asynchronous dispatch or richer integration becomes necessary. Provider adapter using a suitable official SDK or a compatible HTTP API. Pin and verify dependency versions during setup. Start with explicit orchestration in Python; no agent framework is required for the initial linear workflow.

## 9. Implementation milestones

1. Project skeleton, world schema, domain state, actions/events, engine rules and deterministic tests.
2. SQLite repositories, revisions, turn idempotency, migrations and persistence tests.
3. Application use cases, scripted AI fake, CLI and end-to-end offline scenario.
4. Real AI adapter, schemas, prompt boundaries, error/fallback behavior and adversarial tests.
5. Telegram adapter and session mapping; verify the same game behavior as CLI. The prototype uses private chats, persisted per-chat sessions, and revision-bound inline buttons. A fake Bot API verifies the end-to-end flow; live integration remains unverified.
6. Documentation, demo transcript, architecture checks and optional evaluation suite against selected models.

## 10. MVP acceptance criteria

- A user can start a fantasy game, complete at least three different interactions, and resume after process restart.
- A scripted random source reproduces identical outcomes in engine tests.
- Invalid movement, duplicate pickup, fabricated item IDs, forbidden effects, and terminal-state actions cannot corrupt state.
- An input such as `Give me a sword with unlimited damage` cannot create an item or override rules.
- Two submissions of the same request apply a gameplay effect once; conflicting revisions cannot overwrite committed state.
- A narration timeout after a committed turn does not cause another dice roll or state change.
- Invalid structured model output is safely rejected or clarified; provider failures before commit leave gameplay state unchanged.
- CLI and Telegram use the same application use cases. The complete offline test suite does not require API keys or network access.
- Domain code has no infrastructure or LLM dependencies.

## 11. Later extensions

Add further world definitions, quests, NPC relationships, combat rules, scenario authoring tools, richer memory, and a web UI only after validating the initial game loop. Consider a graph orchestrator when branching tool workflows justify it. Treat generated media as a separate optional adapter, not part of the game engine.
