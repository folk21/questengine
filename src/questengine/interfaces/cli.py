from uuid import uuid4

from questengine.application.ports import Conflict
from questengine.application.service import GameService, View
from questengine.domain.model import RuleViolation, Status


def render(view: View, text) -> None:
    print(f"\n{view.title} | {text('Turn', 'Ход', 'Ход')} {view.state.revision} | {text(view.state.status.upper(), {Status.ACTIVE: 'ПРЫГОДА', Status.WON: 'ЗАВЕРШАНА', Status.LOST: 'ПАРАЗА'}[view.state.status], {Status.ACTIVE: 'ПРИКЛЮЧЕНИЕ', Status.WON: 'ЗАВЕРШЕНО', Status.LOST: 'ПОРАЖЕНИЕ'}[view.state.status])}")
    print(view.location)
    print(f"{text('HP', 'Здароўе', 'Здоровье')}: {view.state.hp}/{view.state.max_hp} | {text('Inventory', 'Заплечнік', 'Рюкзак')}: {', '.join(view.inventory) or text('empty', 'пусты', 'пусто')}")
    for i, option in enumerate(view.options, 1):
        print(f"  {i}. {option.label}")


def run(service: GameService, game_id: str, new: bool) -> None:
    tr = service.engine.text
    if new:
        view = service.start(game_id)
    else:
        try:
            view = service.view(game_id)
        except KeyError:
            view = service.start(game_id)
    print(tr(f"Session: {game_id}. Type 'quit' to save and exit.", f"Сесія: {game_id}. Увядзі quit, каб захавацца і выйсці.", f"Сессия: {game_id}. Введи quit, чтобы сохранить игру и выйти."))
    while True:
        render(view, tr)
        if view.state.status != Status.ACTIVE:
            return
        try:
            text = input(tr("\nYour action > ", "\nТваё дзеянне > ", "\nТвоё действие > ")).strip()
        except (EOFError, KeyboardInterrupt):
            print(tr("\nGame saved.", "\nГульня захавана.", "\nИгра сохранена."))
            return
        if text.casefold() in {"q", "quit", "exit"}:
            print(tr("Game saved.", "Гульня захавана.", "Игра сохранена."))
            return
        command = text
        if text.isdecimal() and len(text) < 5:
            index = int(text) - 1
            if not 0 <= index < len(view.options):
                print(tr("Choose a valid option.", "Выберы даступнае дзеянне.", "Выбери доступное действие."))
                continue
            command = view.options[index].action
        try:
            turn = service.play(game_id, str(uuid4()), view.state.revision, command)
            print(f"\n{turn.narrative}")
            for event in turn.events:
                if event.roll is not None:
                    print(f"D20: {event.roll} / DC {event.difficulty}")
                print(f"  [{event.kind}] {event.message}")
        except (RuleViolation, Conflict) as exc:
            print(f"\n{exc}")
        except (OSError, ValueError, KeyError) as exc:
            print(tr(f"\nUnable to complete the request ({type(exc).__name__}). Current state reloaded.", "\nНе ўдалося выканаць дзеянне. Стан гульні абноўлены.", "\nНе удалось выполнить действие. Состояние игры обновлено."))
        view = service.view(game_id)
