from dataclasses import replace

from .model import Action, ActionKind, Event, GameState, Option, Outcome, RandomSource, RuleViolation, Status, World


class GameEngine:
    def __init__(self, world: World, rng: RandomSource):
        self.world = world
        self.rng = rng
        self.locations = {x.id: x for x in world.locations}
        self.items = {x.id: x for x in world.items}
        self.entities = {x.id: x for x in world.entities}
        self.interactions = {x.id: x for x in world.interactions}

    def text(self, en: str, be: str, ru: str) -> str:
        return {"be": be, "ru": ru}.get(self.world.language, en)

    def initial_state(self, game_id: str) -> GameState:
        return GameState(game_id, self.world.id, self.world.version, self.world.start, inventory=self.world.initial_inventory)

    def validate_state(self, state: GameState) -> None:
        flags = self.world.flags
        taken = {f"taken:{item.id}" for item in self.world.items if item.location is not None}
        if (state.world_id, state.world_version) != (self.world.id, self.world.version):
            raise RuleViolation("Incompatible world version")
        if state.location not in self.locations or not state.inventory <= self.items.keys() or not state.flags <= flags | taken:
            raise RuleViolation("Invalid world state")
        if (state.location in self.world.goal_locations) != (state.status == Status.WON):
            raise RuleViolation("Invalid goal status")

    def options(self, state: GameState) -> tuple[Option, ...]:
        self.validate_state(state)
        if state.status != Status.ACTIVE:
            return ()
        result: list[Option] = []
        for entity in self.entities.values():
            if entity.location != state.location:
                continue
            if not entity.reveals or entity.reveals not in state.flags:
                result.append(Option(Action(ActionKind.INSPECT, entity.id), self.text(f"Inspect {entity.name}", f"Агледзець: {entity.name}", f"Осмотреть: {entity.name}")))
            if entity.unlock_flag and entity.unlock_flag not in state.flags:
                if entity.unlock_item in state.inventory:
                    item = self.items[entity.unlock_item]
                    result.append(Option(Action(ActionKind.USE, entity.id, item.id), self.text(f"Use {item.name} on {entity.name}", f"Ужыць {item.name}: {entity.name}", f"Использовать {item.name}: {entity.name}")))
                if entity.difficulty is not None and "lockpick" in state.inventory:
                    result.append(Option(Action(ActionKind.PICK_LOCK, entity.id), self.text(f"Pick lock on {entity.name}", f"Ускрыць замок: {entity.name}", f"Вскрыть замок: {entity.name}")))
        for item in self.items.values():
            if item.location == state.location and item.requires <= state.flags and item.id not in state.inventory and f"taken:{item.id}" not in state.flags:
                result.append(Option(Action(ActionKind.TAKE, item.id), self.text(f"Take {item.name}", f"Узяць: {item.name}", f"Взять: {item.name}")))
            if item.id in state.inventory and item.healing and state.hp < state.max_hp:
                result.append(Option(Action(ActionKind.USE, "self", item.id), self.text(f"Drink {item.name}", f"Выпіць: {item.name}", f"Выпить: {item.name}")))
        for interaction in self.interactions.values():
            if (interaction.location == state.location and interaction.sets not in state.flags
                    and interaction.requires <= state.flags and interaction.items <= state.inventory
                    and not interaction.excludes & state.flags):
                result.append(Option(Action(ActionKind.INTERACT, interaction.id), interaction.label))
        for ex in self.locations[state.location].exits:
            if ex.requires <= state.flags:
                result.append(Option(Action(ActionKind.MOVE, ex.target), self.text(f"Go to {self.locations[ex.target].name}", f"Ісці: {self.locations[ex.target].name}", f"Идти: {self.locations[ex.target].name}")))
        return tuple(result)

    def resolve(self, state: GameState, action: Action) -> Outcome:
        if action not in {option.action for option in self.options(state)}:
            raise RuleViolation(self.text("That action is not available in the current state.", "Гэтае дзеянне цяпер недаступнае.", "Это действие сейчас недоступно."))
        flags = set(state.flags)
        inventory = set(state.inventory)
        hp, location = state.hp, state.location
        event: Event
        if action.kind == ActionKind.INSPECT:
            entity = self.entities[action.target]
            if entity.reveals:
                flags.add(entity.reveals)
            event = Event("inspected", entity.description)
        elif action.kind == ActionKind.TAKE:
            item = self.items[action.target]
            inventory.add(item.id)
            flags.add(f"taken:{item.id}")
            event = Event("item_taken", self.text(f"You take the {item.name}.", f"Атрыманы прадмет: {item.name}.", f"Получен предмет: {item.name}."))
        elif action.kind == ActionKind.MOVE:
            location = action.target
            event = Event("moved", self.locations[location].description)
        elif action.kind == ActionKind.USE and action.target == "self":
            assert action.item is not None
            item = self.items[action.item]
            inventory.remove(item.id)
            hp = min(state.max_hp, hp + item.healing)
            event = Event("healed", self.text(f"You recover {hp - state.hp} HP.", f"Адноўлена здароўе: +{hp - state.hp}.", f"Восстановлено здоровье: +{hp - state.hp}."))
        elif action.kind == ActionKind.USE:
            entity = self.entities[action.target]
            assert entity.unlock_flag is not None
            flags.add(entity.unlock_flag)
            event = Event("unlocked", self.text(f"The {entity.name} opens.", f"Адчынена: {entity.name}.", f"Открыто: {entity.name}."))
        elif action.kind == ActionKind.INTERACT:
            interaction = self.interactions[action.target]
            roll = self.rng.d20() if interaction.difficulty is not None else None
            if roll is not None and not 1 <= roll <= 20:
                raise ValueError("Invalid random source result")
            if roll is None or roll >= interaction.difficulty:
                flags.add(interaction.sets)
                event = Event("interaction_succeeded", interaction.message, roll, interaction.difficulty)
            else:
                hp = max(0, hp - interaction.failure_damage)
                event = Event("interaction_failed", (interaction.failure_message or self.text("The attempt failed.", "Спроба не ўдалася.", "Попытка не удалась.")) + self.text(f" Lost {state.hp - hp} HP.", f" Страчана здароўе: {state.hp - hp}.", f" Потеряно здоровья: {state.hp - hp}."), roll, interaction.difficulty)
        else:
            entity = self.entities[action.target]
            assert entity.difficulty is not None and entity.unlock_flag is not None
            roll = self.rng.d20()
            if not 1 <= roll <= 20:
                raise ValueError("Invalid random source result")
            if roll >= entity.difficulty:
                flags.add(entity.unlock_flag)
                event = Event("lock_picked", self.text(f"The {entity.name} opens.", f"Адчынена: {entity.name}.", f"Открыто: {entity.name}."), roll, entity.difficulty)
            else:
                hp = max(0, hp - entity.failure_damage)
                event = Event("lock_failed", self.text(f"The lock resists. You lose {state.hp - hp} HP.", f"Замок не паддаецца. Страчана здароўе: {state.hp - hp}.", f"Замок не поддаётся. Потеряно здоровья: {state.hp - hp}."), roll, entity.difficulty)
        status = Status.LOST if hp == 0 else Status.WON if location in self.world.goal_locations else Status.ACTIVE
        events = [event]
        if status != Status.ACTIVE:
            events.append(Event("game_ended", (self.locations[location].ending or self.text("You escaped the citadel!", "Прыгода завершана!", "Приключение завершено!")) if status == Status.WON else self.text("Your adventure ends here.", "Твая прыгода скончылася.", "Твоё приключение закончилось.")))
        new_state = replace(state, revision=state.revision + 1, location=location, hp=hp, inventory=frozenset(inventory), flags=frozenset(flags), status=status)
        self.validate_state(new_state)
        return Outcome(new_state, tuple(events))
