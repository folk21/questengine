from questengine.domain.model import Action, Event, Option


class OfflineMaster:
    def interpret(self, text: str, options: tuple[Option, ...], context: str) -> Action | None:
        normalized = " ".join(text.casefold().split()).rstrip(".!?")
        matches = [o.action for o in options if normalized == o.label.casefold()]
        return matches[0] if len(matches) == 1 else None

    def narrate(self, events: tuple[Event, ...], context: str) -> str:
        return " ".join(e.message for e in events)
