# The Bell Beneath the Dark Water

A fictional Belarusian-language mystery set in 1931. The default campaign contains 16 locations, 24 interactions, 8 inspectable entities, 12 item types, and three mutually exclusive narrative endings. Death is a separate failure state. A tested route to the most complete ending takes 50 turns; other routes are shorter.

The plot is authored, not generated. NPC conversations are conditional, one-shot interactions. The engine validates prerequisites (flags and inventory), exclusions, and optional dice checks. The journal exposes only discovered clues and supplies those clues to the narrator. The final choice cannot be reversed, although players may revisit other locations before entering an ending. No autonomous NPC behavior or free-form world generation is implemented. The AI adapter is optional and requests Belarusian narration; model language and factual compliance are not guaranteed. Deterministic event descriptions remain authoritative.

The default database is separate from the English campaign. Existing English games remain available with `--world citadel`. Old English callback buttons are rejected by the Belarusian adapter. The target MVP specification remains a historical draft; this document describes the implemented campaign extension.


## Localization

The canonical Belarusian campaign has a Russian text overlay keyed by stable location, item, entity, interaction and clue IDs. Both locales share world identity and game rules. Telegram stores the language preference independently from game state; changing it does not consume a turn. Existing saved turn messages remain unchanged.
