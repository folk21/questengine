from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol


class ActionKind(StrEnum):
    INSPECT = "inspect"
    TAKE = "take"
    MOVE = "move"
    USE = "use"
    PICK_LOCK = "pick_lock"
    INTERACT = "interact"


class Status(StrEnum):
    ACTIVE = "active"
    WON = "won"
    LOST = "lost"


@dataclass(frozen=True, slots=True)
class Action:
    kind: ActionKind
    target: str
    item: str | None = None


@dataclass(frozen=True, slots=True)
class Option:
    action: Action
    label: str


@dataclass(frozen=True, slots=True)
class GameState:
    game_id: str
    world_id: str
    world_version: int
    location: str
    hp: int = 80
    max_hp: int = 100
    inventory: frozenset[str] = field(default_factory=frozenset)
    flags: frozenset[str] = field(default_factory=frozenset)
    revision: int = 0
    status: Status = Status.ACTIVE

    def __post_init__(self) -> None:
        if not 0 <= self.hp <= self.max_hp or self.max_hp <= 0:
            raise ValueError("Invalid HP")
        if self.revision < 0:
            raise ValueError("Invalid revision")
        if (self.hp == 0) != (self.status == Status.LOST):
            raise ValueError("Inconsistent health and status")


@dataclass(frozen=True, slots=True)
class Event:
    kind: str
    message: str
    roll: int | None = None
    difficulty: int | None = None


@dataclass(frozen=True, slots=True)
class Outcome:
    state: GameState
    events: tuple[Event, ...]


@dataclass(frozen=True, slots=True)
class Item:
    id: str
    name: str
    description: str
    location: str | None = None
    requires: frozenset[str] = frozenset()
    healing: int = 0


@dataclass(frozen=True, slots=True)
class Entity:
    id: str
    name: str
    location: str
    description: str
    reveals: str | None = None
    unlock_item: str | None = None
    unlock_flag: str | None = None
    difficulty: int | None = None
    failure_damage: int = 0


@dataclass(frozen=True, slots=True)
class Exit:
    target: str
    requires: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class Location:
    id: str
    name: str
    description: str
    exits: tuple[Exit, ...] = ()
    ending: str | None = None


@dataclass(frozen=True, slots=True)
class Interaction:
    id: str
    location: str
    label: str
    message: str
    sets: str
    requires: frozenset[str] = frozenset()
    items: frozenset[str] = frozenset()
    excludes: frozenset[str] = frozenset()
    difficulty: int | None = None
    failure_damage: int = 0
    failure_message: str = ""


@dataclass(frozen=True, slots=True)
class World:
    id: str
    version: int
    title: str
    start: str
    goal: str
    locations: tuple[Location, ...]
    items: tuple[Item, ...]
    entities: tuple[Entity, ...]
    initial_inventory: frozenset[str] = frozenset()
    interactions: tuple[Interaction, ...] = ()
    language: str = "en"
    journal: tuple[tuple[str, str], ...] = ()

    @property
    def goal_locations(self) -> frozenset[str]:
        return frozenset({self.goal, *(loc.id for loc in self.locations if loc.ending is not None)})

    @property
    def flags(self) -> frozenset[str]:
        return frozenset({f for e in self.entities for f in (e.reveals, e.unlock_flag) if f} | {i.sets for i in self.interactions})

    def __post_init__(self) -> None:
        locations = {x.id for x in self.locations}
        items = {x.id for x in self.items}
        entities = {x.id for x in self.entities}
        all_ids = locations | items | entities | {i.id for i in self.interactions}
        if len(all_ids) != len(self.locations) + len(self.items) + len(self.entities) + len(self.interactions):
            raise ValueError("Duplicate world ID")
        if self.start not in locations or self.goal not in locations:
            raise ValueError("Unknown start or goal")
        if not self.initial_inventory <= items:
            raise ValueError("Unknown initial item")
        flags = self.flags
        if any(flag not in flags or not message for flag, message in self.journal):
            raise ValueError("Invalid journal entry")
        for loc in self.locations:
            for ex in loc.exits:
                if ex.target not in locations or not ex.requires <= flags:
                    raise ValueError("Invalid exit")
        for item in self.items:
            if (item.location is not None and item.location not in locations) or not item.requires <= flags or item.healing < 0:
                raise ValueError("Invalid item")
        for interaction in self.interactions:
            if interaction.location not in locations or not interaction.items <= items or not (interaction.requires | interaction.excludes) <= flags:
                raise ValueError("Invalid interaction references")
            if not interaction.sets or interaction.sets in interaction.requires or interaction.requires & interaction.excludes:
                raise ValueError("Invalid interaction flags")
            if interaction.difficulty is not None and not 1 <= interaction.difficulty <= 20:
                raise ValueError("Invalid interaction difficulty")
            if interaction.failure_damage < 0 or (interaction.difficulty is None and interaction.failure_damage):
                raise ValueError("Invalid interaction damage")
        for entity in self.entities:
            if entity.location not in locations or (entity.unlock_item and entity.unlock_item not in items):
                raise ValueError("Invalid entity")
            if entity.difficulty is not None and (not 1 <= entity.difficulty <= 20 or not entity.unlock_flag):
                raise ValueError("Invalid skill check")
            if entity.failure_damage < 0 or (entity.unlock_item and not entity.unlock_flag):
                raise ValueError("Invalid entity effects")


class RandomSource(Protocol):
    def d20(self) -> int: ...


class RuleViolation(ValueError):
    pass
