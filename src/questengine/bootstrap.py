import argparse
import logging
import os
import random

from questengine.ai.compatible import CompatibleMaster
from questengine.ai.offline import OfflineMaster
from questengine.ai.deepseek import DeepSeekMaster
from questengine.application.ports import GameMaster
from questengine.application.service import GameService
from questengine.domain.engine import GameEngine
from questengine.interfaces.cli import run
from questengine.persistence.sqlite import SQLiteRepository
from questengine.worlds.citadel import CITADEL
from questengine.worlds.silent_bell import SILENT_BELL
from questengine.worlds.silent_bell_ru import SILENT_BELL_RU


class Dice:
    def d20(self) -> int:
        return random.SystemRandom().randint(1, 20)


def main() -> None:
    parser = argparse.ArgumentParser(description="QuestEngine text adventure")
    parser.add_argument("--db", help="SQLite database path")
    parser.add_argument("--world", choices=("silent-bell", "citadel"), default="silent-bell")
    parser.add_argument("--language", choices=("ru", "be"), default="ru", help="Default Silent Bell language")
    parser.add_argument("--game", default="default")
    parser.add_argument("--new", action="store_true", help="Require a new session ID")
    ai = parser.add_mutually_exclusive_group()
    ai.add_argument("--ai", action="store_true", help="Enable the generic LLM adapter")
    ai.add_argument("--deepseek", action="store_true", help="Enable the DeepSeek game master")
    ai.add_argument("--check-deepseek", action="store_true", help="Make one small paid API test and exit")
    parser.add_argument("--allow-public-ai", action="store_true", help="Allow unrestricted paid DeepSeek Telegram access")
    parser.add_argument("--telegram", action="store_true", help="Run the Telegram bot")
    args = parser.parse_args()
    if args.deepseek or args.check_deepseek:
        key = os.getenv("DEEPSEEK_API_KEY", "").strip()
        model = os.getenv("DEEPSEEK_MODEL", "deepseek-flash").strip()
        if not key or not model:
            parser.error("DeepSeek requires DEEPSEEK_API_KEY and a nonempty model name")
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
        if args.check_deepseek:
            try:
                DeepSeekMaster(key, model).check()
            except ValueError as exc:
                parser.exit(1, f"DeepSeek check failed: {exc}\n")
            print(f"DeepSeek API check passed ({model}).")
            return
    world = (SILENT_BELL_RU if args.language == "ru" else SILENT_BELL) if args.world == "silent-bell" else CITADEL
    db = args.db or ("questengine-belarus.db" if world.id == SILENT_BELL.id else "questengine.db")
    if args.ai and (not os.environ.get("LLM_MODEL") or not os.environ.get("LLM_API_KEY")):
        parser.error("--ai requires LLM_MODEL and LLM_API_KEY")

    def create_service(selected_world):
        master: GameMaster = OfflineMaster()
        if args.deepseek:
            master = DeepSeekMaster(key, model, language=selected_world.language)
        elif args.ai:
            master = CompatibleMaster(os.getenv("LLM_BASE_URL", "https://api.openai.com/v1"), os.environ["LLM_API_KEY"], os.environ["LLM_MODEL"], language=selected_world.language)
        return GameService(GameEngine(selected_world, Dice()), SQLiteRepository(db), master)

    try:
        service = create_service(world)
        if args.telegram:
            from questengine.interfaces.telegram import BilingualTelegramBot, TelegramAPI, TelegramBot
            from questengine.persistence.telegram_sessions import TelegramSessions
            token = os.getenv("TELEGRAM_BOT_TOKEN")
            if not token:
                parser.error("--telegram requires TELEGRAM_BOT_TOKEN")
            if args.new or args.game != "default":
                parser.error("--game and --new are CLI-only options")
            raw_ids = os.getenv("TELEGRAM_ALLOWED_CHAT_IDS", "").strip()
            try:
                allowed = frozenset(int(x.strip()) for x in raw_ids.split(",")) if raw_ids else None
                if allowed is not None and any(x <= 0 for x in allowed):
                    raise ValueError
            except ValueError:
                parser.error("TELEGRAM_ALLOWED_CHAT_IDS must contain comma-separated positive IDs")
            if args.deepseek and allowed is None and not args.allow_public_ai:
                parser.error("Paid DeepSeek mode requires TELEGRAM_ALLOWED_CHAT_IDS (use /id in offline mode) or --allow-public-ai")
            sessions = TelegramSessions(db)
            api = TelegramAPI(token)
            if args.world == "silent-bell":
                services = {"ru": create_service(SILENT_BELL_RU), "be": create_service(SILENT_BELL)}
                BilingualTelegramBot(services, sessions, api, allowed, args.language).poll()
            else:
                TelegramBot(service, sessions, api, allowed).poll()
        else:
            run(service, args.game, args.new)
    except KeyboardInterrupt:
        print("Game saved. Goodbye.")
    except (RuntimeError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
