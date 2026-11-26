# Engineering instructions

- Keep domain logic independent of LLM providers, databases, and interfaces.
- Make all authoritative state transitions pass through the game engine.
- Validate model output against the current legal actions before resolving a turn.
- Preserve atomic commits, revision checks, and idempotency. Never replay game effects to retry narration.
- Prefer small, coherent changes with tests for new behavior, invalid inputs, and regressions.
- Keep the specification and README aligned with implemented behavior. Do not document unimplemented capabilities as complete.
- Run `PYTHONPATH=src python3 -m unittest discover -s tests -v` before completing a change.
