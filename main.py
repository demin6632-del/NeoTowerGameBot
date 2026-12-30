import asyncio
import json
import hashlib
import logging
import os
import uuid
import time
from pathlib import Path

import cairosvg

from aiohttp import web

from miniapp import register_miniapp_routes, configure_telegram_menu_button
from combat_service import battle_locks, execute_battle_action, battle_material_drop
from story_service import choose_story
from quest_service import build_quest_log
from telegram_visuals import format_battle_status, format_battle_victory, format_battle_defeat, format_quest_log, format_daily_reward, format_world_event, format_world_discovery, format_world_event_result
from skill_service import build_skill_tree, learn_skill
from dialogue_service import choose_dialogue
from crafting_service import build_crafting_catalog, build_upgrade_catalog, craft_item, upgrade_equipment
from world_service import perform_world_action

from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, BotCommand, Update, InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo, ChatPermissions, ChatMemberUpdated, BufferedInputFile

from feedback_moderation import inspect_feedback_text
from alpha_group_moderation import (configure_alpha_group, get_alpha_group_id, get_alpha_topic_id, get_alpha_admin_id, get_alpha_member_state, record_alpha_violation, claim_alpha_message, release_alpha_message, create_alpha_appeal, get_alpha_appeal, resolve_alpha_appeal, reset_alpha_member_state)
from config import BOT_TOKEN
from winter_event import winter_event_active
from winter_notifications import init_winter_notification_storage, winter_notification_loop
from timezone_preferences import (init_timezone_storage, get_player_timezone, set_player_timezone, mark_timezone_prompt_sent, timezone_picker_keyboard, timezone_picker_text)
from winter_merchant import winter_merchant_keyboard, winter_merchant_text
from player_stats import record_player_activity, mark_player_registered, get_player_statistics, record_onboarding_event
from database import (
    init_db, get_player, create_player, add_reward, next_floor,
    get_inventory, get_equipment, equip_item, unequip_item,
    get_battle_session, save_battle_session, delete_battle_session,
    add_item, remove_item, use_health_potion, spend_credits, buy_item, sell_item, get_daily_claim, set_daily_claim, claim_daily_reward, complete_tower, top_players, get_story_progress, set_story_progress, database_diagnostics, complete_battle_victory, grant_reward_once, add_feedback, get_feedback_moderation, add_feedback_violation, add_feedback_appeal, review_player_avatar,
    create_promo_code, list_promo_codes, delete_promo_code, redeem_promo_code,
    record_alpha_test_activity, get_alpha_test_progress, ALPHA_TEST_REWARDS, set_alpha_tester, is_alpha_tester
)
from keyboards import (
    heroes_keyboard, main_keyboard, battle_keyboard, equipment_keyboard
)
from heroes import HEROES
from inventory import inventory_text, equipment_text, ITEMS, rarity_text
from shop_catalog import SHOP_PRICES, resolve_item_id
from battle import start_battle, battle_turn
from tower import MAX_FLOOR
from error_handler import setup_error_handler
from story import story_keyboard, story_text, story_image_url
from world import (world_map_keyboard, location_keyboard, world_text, WORLD_LOCATIONS, ENCOUNTERS, choose_encounter, encounter_text, encounter_keyboard, encounter_reward, pending_encounter, coordinate_map_keyboard, position_from_flags, set_position, generate_tile, tile_keyboard, tile_text, coordinate_event, coordinate_event_keyboard, coordinate_trap, coordinate_trap_keyboard, COORDINATE_EVENTS, COORDINATE_EVENT_CHOICES, coordinate_key, coordinate_event_was_seen, coordinate_chest_keyboard, winter_sanctuary_keyboard, winter_quest_keyboard)

world_locks = {}
alpha_moderation_locks = {}
alpha_group_invite_url = None
ARTWORK_DIR = Path(__file__).resolve().parent / "webapp" / "assets" / "game_assets"

# Telegram uses the same curated fantasy artwork as the Mini App.
# Only explicit, semantically matching assets are selected; unsupported categories
# deliberately remain text-only instead of receiving a misleading picture.
TELEGRAM_ARTWORK = (
    # Locations and world scenes. Coordinate-world names are included so supported
    # landmarks and biomes receive their matching landscape when visited.
    (("башня пепла", "башня бездны", "башня", "испытание · этаж"), "locations/abyss_tower.png"),
    (("пепельная деревня", "сгоревшая деревня", "пепельные руины", "пепельная равнина", "выжженные плато"), "locations/burning_ruins.png"),
    (("разрушенный замок", "руины замка", "королевский замок", "крепость расколотого солнца"), "locations/ruined_castle.png"),
    (("собор", "древний храм", "часовня", "поля забытых святынь", "земли старых святынь", "кладбище безымянных"), "locations/cathedral.png"),
    (("кристальная пещера", "пещера кристаллов", "разбитое нагорье", "ледяные карнизы", "северный дозорный перевал"), "locations/crystal_cavern.png"),
    (("подземная тюрьма", "темница", "корневые топи", "склеп королей", "затонувший архив"), "locations/underground_prison.png"),
    # Search discoveries use dedicated chest/container artwork in Telegram.
    (("сундук", "ящик", "сейф", "контейнер", "ларец", "саркофаг", "футляр"), "props/iron_chest.png"),
    (("тайник", "ниша", "реликварий", "склеп"), "props/treasure_pile.png"),
    (("сумка", "дупло", "шкаф"), "props/wooden_barrel.png"),
    # Enemies and bosses with a clear visual match
    (("рыцарь инея", "ледяной призрак", "ледяной дух"), "enemies/ice_wraith.png"),
    (("солнечный автоматон", "каменный голем", "голем"), "enemies/stone_golem.png"),
    (("пепельный легионер", "скелет", "умертвие", "нежить", "скелет-воин"), "enemies/skeleton_warrior.png"),
    (("волк", "теневой волк", "инеевый волк"), "enemies/shadow_wolf.png"),
    (("паук бездны", "паук", "корневой падальщик", "болотный пожиратель"), "enemies/abyss_spider.png"),
    (("демон", "крылатый демон"), "enemies/winged_demon.png"),
    (("тёмный маг", "темный маг", "колдун"), "enemies/dark_mage.png"),
    (("огненный демон", "демон пламени"), "enemies/fire_demon.png"),
    (("орочий налётчик", "орк"), "enemies/orc_raider.png"),
    # Weapons
    (("жнец пустоты", "клинок бездны", "клинок охотника", "стальной клинок"), "weapons/dark_sword.png"),
    (("железный меч",), "weapons/iron_sword.png"),
    (("руническая сабля",), "weapons/violet_sword.png"),
    (("алебарда бури", "боевой топор", "чёрный топор", "черный топор"), "weapons/war_axe.png"),
    (("пламенный меч",), "weapons/flame_sword.png"),
    (("арбалет",), "weapons/crossbow.png"),
    (("лук",), "weapons/ornate_bow.png"),
    (("посох",), "weapons/blue_staff.png"),
    (("кристальная булава",), "weapons/crystal_mace.png"),
    # Armor and equipment
    (("эгида пустоты", "щит стража", "башенный щит", "щит"), "armor/lion_shield.png"),
    (("шлем бездны", "железный шлем", "шлем"), "armor/dark_helmet.png"),
    (("сапоги странника", "сапоги пустоты", "сапоги"), "armor/boots.png"),
    (("доспех стража", "стальная броня", "усиленная броня", "рунический панцирь", "броня грозового стража", "чешуйчатый доспех", "доспех разведчика"), "armor/iron_chestplate.png"),
    (("кольцо бездны",), "consumables/ruby_ring.png"),
    (("кольцо бойца",), "consumables/gold_ring.png"),
    (("артефакт бездны", "древний фолиант"), "consumables/ancient_tome.png"),
    (("зелье здоровья", "лечебное зелье", "health potion"), "consumables/health_potion_red.png"),
    (("кристалл бездны",), "consumables/crystal_violet.png"),
    # Discoveries and containers
    (("тайник обнаружен", "сундук", "сокровищница"), "props/gold_chest.png"),
    (("древние врата", "чёрные врата", "черные врата", "портал"), "props/ancient_gate.png"),
    (("ритуальный круг", "алтарь"), "props/ritual_circle.png"),
    (("лагерь", "костёр", "костер"), "props/campfire.png"),
)


# Location art is selected only from an exact location heading. Never scan
# the whole narrative: descriptions often mention unrelated places or objects.
LOCATION_ARTWORK = {
    "выжженные плато": "locations/scorched_plateaus.svg",
    "ледяные карнизы": "locations/ice_ledges_unique.svg",
    "холодные рубежи": "locations/cold_frontiers.svg",
    "затопленные низины": "locations/flooded_lowlands.svg",
    "земли старых святынь": "locations/old_shrines_lands.svg",
    "мёртвые поля": "locations/dead_fields.svg",
    "мертвые поля": "locations/dead_fields.svg",
    "разбитое нагорье": "locations/broken_highlands.svg",
    "пепельная деревня": "locations/ashen_village.svg",
    "серая пустошь": "locations/grey_ash_wastes.svg",
    "сумрачная чаща": "locations/gloamwood_thicket.svg",
    "кристальная пещера": "locations/crystal_cavern_unique.svg",
    "пещера кристаллов": "locations/crystal_cavern_unique.svg",
    "шепчущий лес": "locations/whispering_forest.svg",
    "затонувший архив": "locations/sunken_archive.svg",
    "чёрное болото": "locations/black_swamp.svg",
    "черное болото": "locations/black_swamp.svg",
    "кладбище безымянных": "locations/nameless_graveyard.svg",
    "кладбище кораблей": "locations/ship_graveyard.svg",
    "старая обсерватория": "locations/old_observatory.svg",
    "склеп королей": "locations/kings_crypt.svg",
    "крепость расколотого солнца": "locations/sunfractured_keep.svg",
    "северный дозорный перевал": "locations/northern_watch_pass.svg",
    "затонувшая гавань": "locations/sunken_harbor.svg",
    "пепельные земли": "locations/fallen_eydras_ashlands.svg",
    "топи забвения": "locations/swamps.svg",
    "рубеж расколотого солнца": "locations/split_sun_frontier.svg",
    "северные пустоши": "locations/northern_wastes.svg",
    "затонувшее побережье": "locations/sunken_coast.svg",
    "пепельная равнина": "locations/ashen_plain.svg",
    "шёпотная чаща": "locations/whispering_grove.svg",
    "шепотная чаща": "locations/whispering_grove.svg",
    "поля забытых святынь": "locations/forgotten_shrines_fields.svg",
    "корневые топи": "locations/rootbound_marsh.svg",
    "кипящие трясины": "locations/boiling_mire.svg",
    "острова мёртвого лотоса": "locations/dead_lotus_islands.svg",
    "острова мертвого лотоса": "locations/dead_lotus_islands.svg",
    # Removed duplicate key: keep scorched_plateaus.svg above.
    "поля сломанных машин": "locations/broken_machinery_fields.svg",
    "пески расколотого света": "locations/shattered_light_sands.svg",
    "ине́йные пустоши": "locations/frostbitten_wastes.svg",
    "инейные пустоши": "locations/frostbitten_wastes.svg",
    "ночи синего пламени": "locations/blue_flame_nights.svg",
    "приливные руины": "locations/tidal_ruins.svg",
    "берег чёрных раковин": "locations/black_shell_shore.svg",
    "берег черных раковин": "locations/black_shell_shore.svg",
}

def image_for_text(text: str) -> str | None:
    """Return only a semantically valid curated image for the message."""
    lines = [line.strip().strip("🏚🌲📚🌫🪦🔭⚰️🏰🏔️⚓❄️🌿🫧🪷☀️⚙️🏜️🌊🐚")
             .strip().casefold() for line in str(text or "").splitlines() if line.strip()]
    # World/location messages have a stable first-line title (icon + uppercase name).
    if lines:
        location_name = lines[0].strip(" .:—-")
        if location_name in LOCATION_ARTWORK:
            asset_path = LOCATION_ARTWORK[location_name]
            if not asset_path:
                return None
            local_path = ARTWORK_DIR / asset_path
            return local_path if local_path.is_file() else None

    # Non-location artwork is also matched against the title only, not the
    # descriptive body, to prevent unrelated words from selecting an image.
    title = lines[0] if lines else ""
    for keywords, asset_path in TELEGRAM_ARTWORK:
        if asset_path.startswith("locations/"):
            continue
        if any(title == keyword or title.startswith(keyword + " ") for keyword in keywords):
            local_path = ARTWORK_DIR / asset_path
            return local_path if local_path.is_file() else None
    return None


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("neotower.webhook")

WEBHOOK_SECRET = hashlib.sha256(BOT_TOKEN.encode("utf-8")).hexdigest()
WEBHOOK_PATH = "/telegram/" + WEBHOOK_SECRET[:32]


async def health_handler(request: web.Request):
    return web.Response(text="NeoTowerGameBot is alive", content_type="text/plain")


async def diagnostics_handler(request: web.Request):
    """Expose sanitized Telegram delivery diagnostics without revealing credentials or webhook URL."""
    try:
        info = await bot.get_webhook_info()
        me = await bot.get_me()
        return web.json_response({
            "service": "NeoTowerGameBot",
            "status": "alive",
            "telegram_bot": me.username,
            "webhook_configured": bool(info.url),
            "pending_updates": info.pending_update_count,
            "last_error_date": info.last_error_date.isoformat() if info.last_error_date else None,
            "last_error_message": info.last_error_message,
            "max_connections": info.max_connections,
            "allowed_updates": info.allowed_updates,
        })
    except Exception as exc:
        logger.exception("Sanitized webhook diagnostics failed")
        return web.json_response({
            "service": "NeoTowerGameBot",
            "status": "alive",
            "diagnostics_error": type(exc).__name__,
        }, status=503)


async def telegram_webhook(request: web.Request):
    if request.headers.get("X-Telegram-Bot-Api-Secret-Token") != WEBHOOK_SECRET:
        return web.Response(status=403, text="Forbidden")
    if request.content_length is not None and request.content_length > 1024 * 1024:
        return web.Response(status=413, text="Update too large")
    try:
        raw_payload = await request.read()
        if len(raw_payload) > 1024 * 1024:
            return web.Response(status=413, text="Update too large")
        payload = json.loads(raw_payload)
        update = Update.model_validate(payload, context={"bot": bot})
        await dp.feed_update(bot, update)
    except (ValueError, json.JSONDecodeError):
        return web.Response(status=400, text="Invalid update")
    except Exception:
        logger.exception("Telegram webhook update failed")
        return web.Response(status=500, text="Update processing failed")
    return web.Response(text="OK")


async def on_startup(app: web.Application):
    init_db()
    init_winter_notification_storage()
    init_timezone_storage()
    await bot.set_my_commands([
        BotCommand(command="start", description="🎮 Запуск"),
        BotCommand(command="app", description="🎮 Открыть NEXUS"),
        BotCommand(command="rules", description="📜 Правила игры"),
        BotCommand(command="guide", description="📖 Инструкция игрока"),
        BotCommand(command="help", description="📚 Все команды"),
        BotCommand(command="menu", description="📖 Мир Бездны"),
        BotCommand(command="story", description="📜 Продолжить историю"),
        BotCommand(command="explore", description="🌲 Свободное исследование"),
        BotCommand(command="quests", description="📜 Задания"),
        BotCommand(command="profile", description="👤 Профиль"),
        BotCommand(command="status", description="📊 Полное состояние"),
        BotCommand(command="stats", description="📈 Характеристики"),
        BotCommand(command="skills", description="✧ Дерево навыков"),
        BotCommand(command="learnskill", description="✧ Изучить навык"),
        BotCommand(command="hero", description="🧙 Герой"),
        BotCommand(command="tower", description="🏰 Руины"),
        BotCommand(command="floor", description="🏰 Текущий этаж"),
        BotCommand(command="battle", description="⚔️ Начать бой"),
        BotCommand(command="continue", description="▶️ Продолжить бой"),
        BotCommand(command="attack", description="⚔️ Атака"),
        BotCommand(command="defend", description="🛡 Защита"),
        BotCommand(command="potion", description="💊 Зелье в бою"),
        BotCommand(command="use", description="💊 Использовать предмет вне боя"),
        BotCommand(command="escape", description="🏃 Побег"),
        BotCommand(command="enemy", description="👹 Противник"),
        BotCommand(command="auto", description="⚔️ Быстрый бой"),
        BotCommand(command="backpack", description="🎒 Рюкзак"),
        BotCommand(command="inventory", description="📦 Предметы"),
        BotCommand(command="equipment", description="🛡 Экипировка"),
        BotCommand(command="forge", description="⚒ Мастерская и улучшение снаряжения"),
        BotCommand(command="equip", description="⚙️ Экипировать"),
        BotCommand(command="unequip", description="❌ Снять экипировку"),
        BotCommand(command="items", description="📦 Все предметы"),
        BotCommand(command="shop", description="🛒 Магазин"),
        BotCommand(command="buy", description="💳 Купить предмет"),
        BotCommand(command="sell", description="💰 Продать предмет"),
        BotCommand(command="coins", description="💰 Баланс"),
        BotCommand(command="balance", description="💰 Баланс"),
        BotCommand(command="level", description="⭐ Уровень"),
        BotCommand(command="xp", description="✨ Опыт"),
        BotCommand(command="achievements", description="🏆 Достижения"),
        BotCommand(command="rating", description="🏆 Рейтинг"),
        BotCommand(command="top", description="🏆 Топ игроков"),
        BotCommand(command="daily", description="🎁 Ежедневная награда"),
        BotCommand(command="promo", description="🎟 Активировать промокод"),
        BotCommand(command="promohelp", description="🎟 Инструкция по промокодам"),
        BotCommand(command="bonus", description="🎁 Бонусы"),
        BotCommand(command="next", description="🎯 Следующее действие"),
        BotCommand(command="guide", description="📖 Гайд"),
        BotCommand(command="settings", description="⚙️ Настройки"),
        BotCommand(command="timezone", description="🕒 Часовой пояс уведомлений"),
        BotCommand(command="language", description="🌐 Язык"),
        BotCommand(command="save", description="💾 Сохранить бой"),
        BotCommand(command="about", description="ℹ️ Об игре"),
        BotCommand(command="support", description="🆘 Помощь"),
        BotCommand(command="feedback", description="📩 Отзыв или сообщение о баге"),
        BotCommand(command="alpha_join", description="🧪 Подтвердить участие в альфа-тесте"),
        BotCommand(command="alpha_rewards", description="🎁 Награды альфа-тестировщика"),
        BotCommand(command="appeal", description="⚖️ Апелляция по блокировке обратной связи"),
    ])
    base_url = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    if not base_url:
        raise RuntimeError("RENDER_EXTERNAL_URL is missing; webhook mode requires the public Render URL")
    await configure_telegram_menu_button(bot, base_url)
    allowed_updates = dp.resolve_used_update_types()
    await bot.set_webhook(
        url=base_url + WEBHOOK_PATH,
        secret_token=WEBHOOK_SECRET,
        drop_pending_updates=False,
        allowed_updates=allowed_updates,
        max_connections=5,
    )
    info = await bot.get_webhook_info()
    me = await bot.get_me()
    expected_webhook_url = base_url + WEBHOOK_PATH
    logger.info(
        "Telegram identity: username=@%s id=%s webhook_matches_expected=%s",
        me.username, me.id, info.url == expected_webhook_url
    )
    logger.info(
        "Webhook initialized: configured=%s pending=%s last_error=%s allowed_updates=%s",
        bool(info.url), info.pending_update_count, info.last_error_message, allowed_updates
    )
    app["winter_notification_task"] = asyncio.create_task(
        winter_notification_loop(bot),
        name="winter-event-notifications",
    )
    logger.info("Winter event notification scheduler started (UTC daily schedule)")

async def on_cleanup(app: web.Application):
    # Do not delete the webhook here: during zero-downtime deploys an old
    # instance could otherwise remove the new instance's webhook.
    task = app.get("winter_notification_task")
    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    await bot.session.close()


def create_app() -> web.Application:
    app = web.Application(client_max_size=11 * 1024 * 1024)
    app.router.add_get("/", health_handler)
    app.router.add_get("/health", health_handler)
    app.router.add_get("/diagnostics", diagnostics_handler)
    app.router.add_post(WEBHOOK_PATH, telegram_webhook)
    register_miniapp_routes(app, BOT_TOKEN)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
setup_error_handler(dp)

async def player_activity_middleware(handler, event, data):
    user = getattr(event, "from_user", None)
    if user and not user.is_bot:
        try:
            record_player_activity(user.id)
        except Exception:
            logger.exception("Could not record player activity")
    return await handler(event, data)

dp.message.middleware(player_activity_middleware)
dp.callback_query.middleware(player_activity_middleware)


async def send_story_scene(message: Message, scene: int, flags: list[str]):
    text = story_text(scene, flags)
    keyboard = story_keyboard(scene)
    image_url = story_image_url(scene, flags)
    if image_url:
        try:
            # Story images are local game assets, not public URLs. Upload them
            # directly to Telegram; convert SVG artwork to PNG first because
            # Telegram photo uploads do not accept SVG files.
            relative_path = image_url.removeprefix("/app/assets/game_assets/")
            artwork_path = ARTWORK_DIR / relative_path
            if artwork_path.is_file():
                if artwork_path.suffix.lower() == ".svg":
                    image_data = cairosvg.svg2png(url=str(artwork_path), output_width=1200)
                    photo = BufferedInputFile(image_data, filename="nexus-story.png")
                else:
                    photo = BufferedInputFile(artwork_path.read_bytes(), filename=artwork_path.name)
                # Telegram photo captions are limited to 1024 characters.
                # Send the artwork separately so long story chapters are never lost.
                await message.answer_photo(photo)
                await message.answer(text, reply_markup=keyboard)
                return
            logger.warning("Story illustration file missing for scene %s: %s", scene, artwork_path)
        except Exception:
            logger.exception("Story illustration unavailable for scene %s; using text", scene)
    await message.answer(text, reply_markup=keyboard)


async def visual_answer(message: Message, text: str, reply_markup=None):
    artwork_path = image_for_text(text)
    if not artwork_path:
        await message.answer(text, reply_markup=reply_markup)
        return
    try:
        # The curated assets are now PNG files. Keep SVG support for any
        # remaining vector artwork, but upload raster assets directly.
        if artwork_path.suffix.lower() == ".svg":
            image_bytes = cairosvg.svg2png(url=str(artwork_path), output_width=900)
            filename = "nexus-illustration.png"
        else:
            image_bytes = artwork_path.read_bytes()
            filename = artwork_path.name
        photo = BufferedInputFile(image_bytes, filename=filename)
        if len(text) <= 1024:
            await message.answer_photo(photo, caption=text, reply_markup=reply_markup)
        else:
            await message.answer_photo(photo, caption="Иллюстрация к событию")
            await message.answer(text, reply_markup=reply_markup)
    except Exception:
        logger.exception("Artwork rendering or delivery failed; sending text without image")
        await message.answer(text, reply_markup=reply_markup)


def ensure_battle_id(state: dict) -> dict:
    """Give each persisted fight a stable ID used to make victory rewards idempotent."""
    if not state.get("battle_id"):
        state["battle_id"] = uuid.uuid4().hex
    return state


def command_arg(message: Message) -> str:
    parts = (message.text or "").split(maxsplit=1)
    return parts[1].strip().lower() if len(parts) > 1 else ""


GAME_RULES_TEXT = (
    "📜 ПРАВИЛА NEXUS: TOWER OF ABYSS\n\n"
    "1. Твой герой и сохранение. Выбери класс: Рыцарь, Ассасин или Маг. Прогресс хранится за твоим Telegram-аккаунтом. Не передавай доступ к аккаунту другим людям.\n\n"
    "2. Единый игровой интерфейс. Кнопка NEXUS в меню Telegram или команда /app открывает Mini App. Бот и Mini App используют одного персонажа и одно сохранение.\n\n"
    "3. Открытый мир. В разделе «Мир» можно свободно перемещаться и исследовать новые территории. Для исследования не требуется проходить основную историю.\n\n"
    "4. Случайные события. Во время путешествия встречаются находки, странники, следы и другие события. Читай описание и выбирай вариант: решения могут давать разные награды. Не каждое место содержит добычу.\n\n"
    "5. Сюжет. Основная история необязательна. Её можно начать, продолжить или отложить в любой момент. Сюжет и свободное исследование существуют параллельно.\n\n"
    "6. Бои и Башня. В бою выбирай действие на каждом ходу: атакуй, используй навык, защищайся, выпей зелье или отступи. Следи за здоровьем и особенностями противника. Победа открывает дальнейшее испытание.\n\n"
    "7. Предметы и экипировка. Найденные и купленные предметы хранятся в рюкзаке. Оружие влияет на урон, броня — на защиту. Сравнивай характеристики и редкость перед экипировкой.\n\n"
    "8. Кредиты и награды. Кредиты и опыт выдаются за игровые действия и события. Награда за одно событие не должна начисляться повторно.\n\n"
    "9. Честная игра. Не используй ошибки игры, повторные запросы или сторонние способы для получения непредусмотренных наград и не вмешивайся в чужие сохранения.\n\n"
    "10. Играй в своём темпе. Исследуй мир, проходи Башню или следуй сюжету тогда, когда сам этого хочешь. Не всякая тайна раскрывается сразу.\n\n"
    "Полезные команды: /app — Mini App, /explore — исследование, /story — сюжет, /battle — бой, /backpack — рюкзак, /equipment — экипировка."
)


async def get_alpha_group_invite_url():
    """Create and cache a group invite link for navigation from the bot."""
    global alpha_group_invite_url
    if alpha_group_invite_url:
        return alpha_group_invite_url
    chat_id = get_alpha_group_id()
    if not chat_id:
        return None
    try:
        invite = await bot.create_chat_invite_link(
            chat_id=int(chat_id),
            name="NEXUS — ALPHA TEST",
        )
        alpha_group_invite_url = invite.invite_link
        return alpha_group_invite_url
    except Exception:
        logger.exception("Could not create an invite link for the alpha group")
        return None


def _webapp_base_url():
    """Resolve the canonical public URL for Telegram Web App launch buttons."""
    return (
        os.environ.get("RENDER_EXTERNAL_URL")
        or "https://neotowergamebot.onrender.com"
    ).rstrip("/")


def welcome_keyboard(invite_url=None, include_app=True):
    """Show the Mini App only after a player character exists.

    The Mini App intentionally does not create characters: new players first
    choose a class in the Telegram bot, then receive a working launch button.
    """
    base_url = _webapp_base_url()
    rows = []
    if include_app and base_url:
        rows.append([InlineKeyboardButton(
            text="🎮 Открыть NEXUS",
            web_app=WebAppInfo(url=base_url + "/app"),
        )])
    if invite_url:
        rows.append([InlineKeyboardButton(text="💬 Перейти в ALPHA TEST", url=invite_url)])
    rows.append([InlineKeyboardButton(text="📖 Инструкция игрока", callback_data="show_guide")])
    rows.append([InlineKeyboardButton(text="📜 Прочитать правила", callback_data="show_rules")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _new_player_ready_keyboard():
    """Offer a reliable first exploration route and the canonical Mini App URL."""
    rows = [[InlineKeyboardButton(
        text="🧭 Начать первое приключение",
        callback_data="start_first_exploration",
    )]]
    # Match welcome_keyboard(): Render's env var may be absent in local or
    # alternate deployments, but the public production URL remains available.
    base_url = _webapp_base_url()
    if base_url:
        rows.append([InlineKeyboardButton(
            text="🎮 Открыть NEXUS",
            web_app=WebAppInfo(url=base_url + "/app"),
        )])
    rows.append([InlineKeyboardButton(
        text="📖 Как играть",
        callback_data="show_guide",
    )])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def require_player(message: Message):
    return get_player(message.from_user.id)


@dp.message(Command("help"))
async def help_command(message: Message):
    await message.answer(
        "📚 ХРОНИКИ БЕЗДНЫ — КОМАНДЫ\n\n"
        "/start — начать игру\n/app — открыть игровой интерфейс NEXUS\n/rules — правила игры\n/menu — мир Бездны\n/explore — свободно исследовать мир\n/story — основная история (необязательно)\n/quests — журнал заданий\n/profile — профиль\n/status — полное состояние\n"
        "/stats — характеристики\n/hero — герой\n/tower — башня\n/floor — этаж\n"
        "/battle — начать бой\n/continue — продолжить бой\n/attack — атака\n/defend — защита\n"
        "/potion — зелье\n/escape — побег\n/enemy — текущий враг\n/auto — авто-бой\n"
        "/backpack — рюкзак\n/inventory — предметы\n/equipment — экипировка\n/forge — улучшить оружие и броню\n"
        "/equip <item> — экипировать\n/unequip — снять\n/items — все предметы\n"
        "/shop — магазин\n/buy <item> — купить\n/sell <item> — продать\n"
        "/coins — кредиты\n/balance — баланс\n/level — уровень\n/xp — опыт\n"
        "/achievements — достижения\n/rating — рейтинг\n/top — топ игроков\n"
        "/daily — ежедневная награда\n/promo <код> — активировать промокод\n/promohelp — инструкция по промокодам\n/bonus — бонусы\n/next — следующее действие\n"
        "/guide — гайд\n/settings — настройки\n/language — язык\n/save — сохранить бой\n"
        "/about — об игре\n/support — помощь\n/feedback — отправить баг или предложение"
    )


@dp.chat_member()
async def alpha_tester_membership_updated(update: ChatMemberUpdated):
    """Sync alpha eligibility and welcome users when they first join the alpha group."""
    group_id = get_alpha_group_id()
    if not group_id or update.chat.id != group_id:
        return

    old_member = update.old_chat_member
    member = update.new_chat_member
    was_active = old_member.status in {"creator", "administrator", "member"} or (
        old_member.status == "restricted" and bool(getattr(old_member, "is_member", False))
    )
    active = member.status in {"creator", "administrator", "member"} or (
        member.status == "restricted" and bool(getattr(member, "is_member", False))
    )
    set_alpha_tester(member.user.id, update.chat.id, active=active)

    # A group welcome is posted only for a real transition into membership.
    # Telegram may retry updates, so existing members are not greeted again.
    if not active or was_active or member.user.is_bot:
        return

    first_name = (member.user.first_name or "путешественник").strip()
    welcome_text = (
        "🌑 NEXUS: TOWER OF ABYSS\n"
        "⚔️ ХРОНИКИ БЕЗДНЫ ⚔️\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"🖤 Добро пожаловать, {first_name}!\n\n"
        "Ты стал участником открытого альфа-тестирования TOWER OF ABYSS.\n"
        "Твоё приключение начинается прямо сейчас!\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "🎮 КАК НАЧАТЬ ИГРУ\n\n"
        "1️⃣ Открой @NeoTowerGameBot и нажми /start.\n"
        "2️⃣ Отправь /alpha_join, чтобы подтвердить участие.\n"
        "3️⃣ Запусти игру командой /app и отправляйся исследовать Башню.\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "🎁 ТВОИ ВОЗМОЖНОСТИ\n\n"
        "🏆 Награды тестировщика: /alpha_rewards\n"
        "📩 Нашёл ошибку или есть идея?\n"
        "Отправь /feedback в личных сообщениях боту.\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "⚔️ Исследуй неизвестное.\n"
        "🏰 Раскрой тайны Башни.\n"
        "🔥 Стань частью истории NEXUS!\n\n"
        "Удачи в Бездне! 🖤"
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="🎮 Открыть бота",
            url="https://t.me/NeoTowerGameBot",
        )
    ]])
    try:
        topic_id = get_alpha_topic_id()
        await bot.send_message(
            update.chat.id,
            welcome_text,
            message_thread_id=topic_id or None,
            reply_markup=keyboard,
        )
    except Exception:
        logger.exception("Could not send automatic alpha welcome message")


@dp.message(Command("alpha_join"))
async def alpha_join_command(message: Message):
    """Register only users whose current Telegram membership is verified."""
    group_id = get_alpha_group_id()
    if not group_id:
        await message.answer("⛔ Группа альфа-тестирования ещё не подключена.")
        return
    try:
        member = await bot.get_chat_member(group_id, message.from_user.id)
    except Exception:
        logger.exception("Could not verify alpha group membership")
        await message.answer("Не удалось проверить вступление. Убедись, что ты вступил в NEXUS — ALPHA TEST, и попробуй позже.")
        return
    active = member.status in {"creator", "administrator", "member"} or (
        member.status == "restricted" and bool(getattr(member, "is_member", False))
    )
    if not active:
        await message.answer("Сначала вступи в закрытую группу NEXUS — ALPHA TEST, затем повтори /alpha_join.")
        return
    set_alpha_tester(message.from_user.id, group_id, active=True)
    await message.answer("✅ Участие в альфа-тестировании подтверждено! Теперь игровые действия будут учитываться для специальных наград.")


@dp.message(Command("alpha_rewards"))
async def alpha_rewards_command(message: Message):
    """Show automatically tracked alpha-testing progress and one-time rewards."""
    if not is_alpha_tester(message.from_user.id):
        await message.answer("🎁 Специальные награды доступны только подтверждённым участникам NEXUS — ALPHA TEST. Вступи в закрытую группу и отправь /alpha_join.")
        return
    if not get_player(message.from_user.id):
        await message.answer("Сначала создай героя через /start.")
        return
    data = get_alpha_test_progress(message.from_user.id)
    progress = data["progress"]
    lines = ["🎁 ПРОГРЕСС АЛЬФА-ТЕСТИРОВЩИКА", ""]
    labels = {"battles": "Победы в боях", "searches": "Успешные исследования",
              "feedbacks": "Отправленные отзывы", "active_days": "Активные дни"}
    for key, label in labels.items():
        lines.append(f"• {label}: {int(progress.get(key, 0))}")
    lines.append("")
    lines.append("🏅 НАГРАДЫ")
    for reward_id, reward in ALPHA_TEST_REWARDS.items():
        requirements = reward["requirements"]
        remaining = [f"{labels[key]}: {int(progress.get(key, 0))}/{needed}"
                     for key, needed in requirements.items()
                     if int(progress.get(key, 0)) < needed]
        if reward_id in data["claimed"]:
            status = "✅ Получена"
        elif remaining:
            status = "🔒 " + "; ".join(remaining)
        else:
            status = "⏳ Проверяется системой"
        lines.append(f"\n🎁 {reward['label']} — {status}")
        lines.append(f"Награда: +{reward['credits']} кредитов, +{reward['xp']} XP, предмет: {ITEMS[reward['item']]['name']}")
    lines.append("\nПрогресс начисляется за реальные игровые действия и отправку обратной связи. Каждая награда выдаётся один раз.")
    await message.answer("\n".join(lines))


@dp.message(Command("feedback"))
async def feedback_command(message: Message):
    """Accept feedback text; obvious policy violations escalate to a feedback-only ban."""
    raw = (message.text or "").partition(" ")[2].strip()
    if not raw:
        await message.answer(
            "📩 ОБРАТНАЯ СВЯЗЬ\n\n"
            "Отправь /feedback и текст сообщения. Можно указать категорию: баг, проблема, предложение или другое.\n"
            "Фото и видео можно отправить отдельным сообщением — они попадут администратору на ручную проверку.\n\n"
            "Политические обсуждения, угрозы, оскорбления, травля и разжигание ненависти запрещены. "
            "За повторные подтверждённые нарушения доступ к обратной связи будет заблокирован."
        )
        return

    moderation = get_feedback_moderation(message.from_user.id)
    if moderation["is_banned"]:
        await message.answer("⛔ Отправка обратной связи заблокирована. Если считаешь это ошибкой, подай апелляцию командой /appeal и опиши ситуацию.")
        return

    category_map = {
        "баг": "Баг", "bug": "Баг",
        "проблема": "Проблема", "problem": "Проблема",
        "предложение": "Предложение", "идея": "Предложение", "idea": "Предложение",
        "другое": "Другое", "other": "Другое",
    }
    category_raw, separator, details = raw.partition(":")
    if separator and category_raw.strip().lower() in category_map:
        category = category_map[category_raw.strip().lower()]
        details = details.strip()
    else:
        category = "Другое"
        details = raw

    if len(details) < 3 or len(details) > 2000:
        await message.answer("Сообщение должно содержать от 3 до 2000 символов.")
        return

    player = get_player(message.from_user.id)
    if not player:
        await message.answer("Сначала создай героя через /start.")
        return

    violation_reason = inspect_feedback_text(details)
    if violation_reason:
        result = add_feedback_violation(message.from_user.id, violation_reason)
        strikes = result["violations"]
        admin_id = os.environ.get("FEEDBACK_ADMIN_ID", "").strip()
        if admin_id:
            try:
                await bot.send_message(
                    int(admin_id),
                    f"🚨 NEXUS · Нарушение правил обратной связи\n"
                    f"Игрок: {player['name'] or 'Безымянный'} · @{message.from_user.username or 'без username'}\n"
                    f"Telegram ID: {message.from_user.id}\n"
                    f"Нарушение: {violation_reason}\n"
                    f"Номер нарушения: {strikes}/3\n\n"
                    f"Текст не опубликован и не добавлен в обычные обращения:\n{details[:1500]}"
                )
            except Exception:
                logger.exception("Could not notify admin about feedback violation")
        if result["is_banned"]:
            await message.answer(
                "⛔ ДОСТУП К ОБРАТНОЙ СВЯЗИ ЗАБЛОКИРОВАН.\n"                "После трёх нарушений отправка обращений отключена. Игра, персонаж и сохранение не затронуты.\n"
                "Если блокировка ошибочна, отправь апелляцию командой /appeal."
            )
        elif strikes == 1:
            await message.answer(f"⚠️ ПРЕДУПРЕЖДЕНИЕ\n{violation_reason}.\nПервое предупреждение. Следующее нарушение приведёт к последнему предупреждению.")
        else:
            await message.answer(f"⛔ ПОСЛЕДНЕЕ ПРЕДУПРЕЖДЕНИЕ\n{violation_reason}.\nЭто второе нарушение. Следующее приведёт к блокировке обратной связи.")
        return

    feedback_id = add_feedback(
        message.from_user.id,
        message.from_user.username or "",
        player["name"] or "Безымянный",
        category,
        details,
    )
    record_alpha_test_activity(message.from_user.id, "feedback")
    admin_id = os.environ.get("FEEDBACK_ADMIN_ID", "").strip()
    if admin_id:
        try:
            username = "@" + message.from_user.username if message.from_user.username else "не указан"
            await bot.send_message(
                int(admin_id),
                f"📩 NEXUS · Обратная связь №{feedback_id}\n"
                f"Категория: {category}\nИгрок: {player['name'] or 'Безымянный'}\n"
                f"Telegram: {username} · ID {message.from_user.id}\n\n{details}"
            )
        except Exception:
            logger.exception("Feedback was stored, but admin notification failed")
    await message.answer(f"✅ Сообщение №{feedback_id} сохранено. Спасибо за помощь в развитии NEXUS!")


@dp.message(Command("feedback_violation"))
async def feedback_violation_admin_command(message: Message):
    """Allow the configured administrator to confirm a violation found during media review."""
    admin_id = os.environ.get("FEEDBACK_ADMIN_ID", "").strip()
    if not admin_id or str(message.from_user.id) != admin_id:
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 3 or not parts[1].isdigit() or len(parts[2].strip()) < 3:
        await message.answer("Формат: /feedback_violation TELEGRAM_ID причина")
        return
    target_id = int(parts[1])
    reason = parts[2].strip()[:300]
    result = add_feedback_violation(target_id, reason)
    if result["is_banned"]:
        notice = "⛔ Доступ к обратной связи заблокирован после третьего подтверждённого нарушения. Игра и сохранение не затронуты. Для апелляции используй /appeal."
    elif result["violations"] == 1:
        notice = "⚠️ Предупреждение: нарушение правил обратной связи подтверждено. Следующее нарушение приведёт к последнему предупреждению."
    else:
        notice = "⛔ Последнее предупреждение: следующее подтверждённое нарушение приведёт к блокировке обратной связи."
    try:
        await bot.send_message(target_id, notice)
        await message.answer(f"Нарушение №{result['violations']}/3 зафиксировано.")
    except Exception:
        await message.answer("Нарушение зафиксировано, но уведомление игроку отправить не удалось.")


def _avatar_admin_id():
    return (os.environ.get("AVATAR_ADMIN_ID") or os.environ.get("FEEDBACK_ADMIN_ID") or "").strip()


@dp.message(Command("avatar_approve"))
async def avatar_approve_command(message: Message):
    admin_id = _avatar_admin_id()
    if not admin_id or str(message.from_user.id) != admin_id:
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Формат: /avatar_approve ID")
        return
    result = review_player_avatar(int(parts[1]), "approved")
    if not result or not result.get("ok"):
        await message.answer("Аватар не найден или уже рассмотрен.")
        return
    try:
        await bot.send_message(result["user_id"], "✅ Твоя аватарка одобрена и установлена вместо предыдущей.")
    except Exception:
        logger.exception("Could not notify player about approved avatar")
    await message.answer(f"✅ Аватар №{parts[1]} одобрен для игрока {result['user_id']}.")


@dp.message(Command("avatar_reject"))
async def avatar_reject_command(message: Message):
    admin_id = _avatar_admin_id()
    if not admin_id or str(message.from_user.id) != admin_id:
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 3 or not parts[1].isdigit() or len(parts[2].strip()) < 3:
        await message.answer("Формат: /avatar_reject ID причина. Укажи понятную причину отказа.")
        return
    reason = parts[2].strip()[:300]
    result = review_player_avatar(int(parts[1]), "rejected", reason)
    if not result or not result.get("ok"):
        await message.answer("Аватар не найден или уже рассмотрен.")
        return
    try:
        await bot.send_message(
            result["user_id"],
            f"❌ Аватарка №{parts[1]} не одобрена. Причина: {reason}\n\nТы можешь загрузить другое изображение. Текущая аватарка и игровой прогресс не изменены."
        )
    except Exception:
        logger.exception("Could not notify player about rejected avatar")
    await message.answer(f"❌ Аватар №{parts[1]} отклонён. Игроку отправлена причина.")


@dp.message(Command("appeal"))
async def feedback_appeal_command(message: Message):
    appeal_text = (message.text or "").partition(" ")[2].strip()
    moderation = get_feedback_moderation(message.from_user.id)
    if not moderation["is_banned"]:
        await message.answer("У тебя нет блокировки обратной связи. Для обычного обращения используй /feedback.")
        return
    if len(appeal_text) < 5 or len(appeal_text) > 2000:
        await message.answer("Опиши причину апелляции командой /appeal: текст (от 5 до 2000 символов).")
        return
    appeal_id = add_feedback_appeal(message.from_user.id, appeal_text)
    admin_id = os.environ.get("FEEDBACK_ADMIN_ID", "").strip()
    if admin_id:
        try:
            await bot.send_message(
                int(admin_id),
                f"⚖️ NEXUS · Апелляция №{appeal_id}\n"
                f"Игрок: @{message.from_user.username or 'не указан'} · ID {message.from_user.id}\n"
                f"Нарушений: {moderation['violations']}/3\n\n{appeal_text}"
            )
        except Exception:
            logger.exception("Could not notify admin about feedback appeal")
    await message.answer("📨 Апелляция отправлена администратору. Блокировка действует только на обратную связь до рассмотрения.")


@dp.message(lambda message: bool(message.photo or message.video))
async def feedback_media_message(message: Message):
    """Send photo/video to the administrator for manual screening, never auto-publish it."""
    moderation = get_feedback_moderation(message.from_user.id)
    if moderation["is_banned"]:
        await message.answer("⛔ Отправка обратной связи заблокирована. Для апелляции используй /appeal и опиши ситуацию.")
        return
    player = get_player(message.from_user.id)
    if not player:
        await message.answer("Сначала создай героя через /start.")
        return
    admin_id = os.environ.get("FEEDBACK_ADMIN_ID", "").strip()
    if not admin_id:
        await message.answer("Сейчас приём вложений недоступен. Отправь текстовое обращение через /feedback.")
        return
    caption = (message.caption or "").strip()
    if len(caption) > 1000:
        await message.answer("Подпись к фото или видео не должна превышать 1000 символов.")
        return
    violation_reason = inspect_feedback_text(caption)
    if violation_reason:
        result = add_feedback_violation(message.from_user.id, violation_reason)
        try:
            await bot.send_message(
                int(admin_id),
                f"🚨 NEXUS · Нарушение в подписи к медиа\nИгрок: {player['name'] or 'Безымянный'} · ID {message.from_user.id}\n"
                f"Причина: {violation_reason} · Нарушение {result['violations']}/3"
            )
        except Exception:
            logger.exception("Could not notify admin about media caption violation")
        if result["is_banned"]:
            await message.answer("⛔ Обратная связь заблокирована после третьего нарушения. Для апелляции используй /appeal.")
        elif result["violations"] == 1:
            await message.answer("⚠️ Предупреждение: подпись нарушает правила обратной связи. Следующее нарушение приведёт к последнему предупреждению.")
        else:
            await message.answer("⛔ Последнее предупреждение: следующее нарушение приведёт к блокировке обратной связи.")
        return
    try:
        await bot.send_message(
            int(admin_id),
            f"🛡 МЕДИА НА РУЧНОЙ ПРОВЕРКЕ\n"
            f"Игрок: {player['name'] or 'Безымянный'} · @{message.from_user.username or 'не указан'}\n"
            f"Telegram ID: {message.from_user.id}\n"
            f"Подпись: {caption or 'не указана'}\n\n"
            f"Вложение не считается обычным обращением до проверки. Если оно нарушает правила, зафиксируй нарушение командой /feedback_violation TELEGRAM_ID причина."
        )
        if message.photo:
            await bot.send_photo(int(admin_id), message.photo[-1].file_id)
        else:
            await bot.send_video(int(admin_id), message.video.file_id)
        await message.answer("🛡 Фото/видео отправлено администратору на ручную проверку. До проверки вложение не публикуется как обычное обращение.")
    except Exception:
        logger.exception("Could not forward feedback media for manual review")
        await message.answer("Не удалось передать вложение. Попробуй позже или отправь текст через /feedback.")


@dp.message(Command("rules"))
async def rules_command(message: Message):
    await message.answer(GAME_RULES_TEXT)


@dp.callback_query(lambda c: c.data == "show_guide")
async def show_guide_callback(callback: CallbackQuery):
    await callback.answer()
    await callback.message.answer(PLAYER_GUIDE_TEXT)


@dp.callback_query(lambda c: c.data == "show_rules")
async def show_rules_callback(callback: CallbackQuery):
    await callback.answer()
    await callback.message.answer(GAME_RULES_TEXT)


@dp.message(Command("app"))
async def app_command(message: Message):
    """Send a direct Telegram Web App launch button when the menu button is hidden."""
    base_url = _webapp_base_url()
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="🎮 Открыть NEXUS",
            web_app=WebAppInfo(url=base_url + "/app"),
        )
    ]])
    await message.answer(
        "🏰 NEXUS: TOWER OF ABYSS\n\nОткрой единый игровой интерфейс. "
        "Твой существующий персонаж и сохранение останутся прежними.",
        reply_markup=keyboard,
    )


@dp.message(Command("menu"))
async def menu_command(message: Message):
    await visual_answer(message, "📖 Хроники Бездны", main_keyboard())



@dp.message(Command("story"))
async def story_command(message: Message):
    uid = message.from_user.id
    if not require_player(message):
        await message.answer("Сначала создай героя через /start.", reply_markup=heroes_keyboard())
        return
    state = get_story_progress(uid)
    await send_story_scene(message, state["scene"], state["flags"])




@dp.message(Command("explore"))
async def explore_command(message: Message):
    uid = message.from_user.id
    if not require_player(message):
        await message.answer("Сначала создай героя через /start.", reply_markup=heroes_keyboard())
        return
    state = get_story_progress(uid)
    await visual_answer(
        message,
        "🧭 СВОБОДНОЕ ИССЛЕДОВАНИЕ\n\n"
        "Мир не заканчивается за краем карты. Выбирай направление — новые земли будут открываться по мере путешествия. "
        "Основная история необязательна и никуда не исчезнет.\n\n"
        + tile_text(*position_from_flags(state["flags"]), state["flags"]),
        reply_markup=coordinate_map_keyboard(state["flags"]),
    )


async def _world_choice_unlocked(callback: CallbackQuery):
    uid = callback.from_user.id
    if not get_player(uid):
        await callback.answer("Сначала создай героя через /start.", show_alert=True)
        return

    action = callback.data.split(":")
    state = get_story_progress(uid)
    flags = list(state["flags"])

    def save_flags():
        set_story_progress(uid, state["scene"], flags, state["completed"])

    def tile_keyboard_for_player(x, y, current_flags):
        return tile_keyboard(
            x, y, current_flags,
            timezone_name=get_player_timezone(uid),
        )

    if len(action) == 2 and action[1] == "new_year_scene":
        result = await perform_world_action(uid, "new_year_scene")
        if not result.get("ok"):
            messages = {
                "new_year_event_inactive": "Праздничный алтарь открывается только в новогоднюю полночь по твоему местному времени.",
                "new_year_event_not_here": "Праздничный алтарь находится в Затерянном зимнем святилище (X:0, Y:-2).",
            }
            await callback.answer(messages.get(result.get("error"), "Событие сейчас недоступно."), show_alert=True)
            return
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="🎁 Прикоснуться к праздничному алтарю", callback_data="world:new_year_claim")
        ]])
        await callback.answer("Колокол пробудился!")
        await visual_answer(callback.message, result["title"] + "\n\n" + result["message"], reply_markup=keyboard)
        return

    if len(action) == 2 and action[1] == "new_year_claim":
        result = await perform_world_action(uid, "new_year_claim")
        if not result.get("ok"):
            messages = {
                "new_year_event_inactive": "Время праздничного алтаря истекло.",
                "new_year_event_not_here": "Подарок можно получить только у алтаря святилища.",
                "new_year_event_already_claimed": "Ты уже получил свой новогодний подарок.",
            }
            await callback.answer(messages.get(result.get("error"), "Подарок получить не удалось."), show_alert=True)
            return
        await callback.answer("Новогодний подарок получен!")
        if "new_year_midnight_claimed" not in flags:
            flags.append("new_year_midnight_claimed")
        await visual_answer(callback.message, result["title"] + "\n\n" + result["message"], reply_markup=tile_keyboard_for_player(0, -2, flags))
        return

    if len(action) == 2 and action[1] == "winter_merchant":
        result = await perform_world_action(uid, "winter_merchant")
        if not result.get("ok"):
            await callback.answer("Зимний торговец сейчас недоступен.", show_alert=True)
            return
        inventory = get_inventory(uid)
        await callback.answer("Торговец ждёт у маяка.")
        await visual_answer(
            callback.message,
            winter_merchant_text(inventory),
            reply_markup=winter_merchant_keyboard(inventory),
        )
        return

    if len(action) == 3 and action[1] == "winter_buy":
        result = await perform_world_action(uid, "winter_trade", choice=action[2])
        if not result.get("ok"):
            messages = {
                "insufficient_snowflake_shards": "Недостаточно снежных осколков.",
                "winter_item_already_owned": "Этот предмет уже есть в твоём рюкзаке.",
                "winter_merchant_unavailable": "Торговец находится только у зимнего святилища.",
                "winter_event_inactive": "Зимний обмен уже завершён.",
            }
            await callback.answer(messages.get(result.get("error"), "Обмен не состоялся."), show_alert=True)
            return
        inventory = get_inventory(uid)
        await callback.answer("Покупка совершена!")
        await visual_answer(
            callback.message,
            result["message"] + f"\n\nОсталось снежных осколков: {result['remaining_shards']}.",
            reply_markup=winter_merchant_keyboard(inventory),
        )
        return

    # Coordinate-based free-roam: movement is unlimited in all four directions.
    if len(action) == 2 and action[1] == "map":
        await callback.answer()
        await visual_answer(
            callback.message,
            "🧭 КАРТА ОТКРЫТОГО МИРА\nНикаких границ: каждый шаг открывает новую территорию.\n\n"
            + tile_text(*position_from_flags(flags), flags),
            reply_markup=coordinate_map_keyboard(flags),
        )
        return

    if len(action) == 4 and action[1] in {"move", "here"}:
        try:
            x, y = int(action[2]), int(action[3])
        except ValueError:
            await callback.answer("Неверные координаты.", show_alert=True)
            return
        current_x, current_y = position_from_flags(flags)
        if action[1] == "move" and abs(x-current_x) + abs(y-current_y) != 1:
            await callback.answer("Можно переместиться только на соседнюю клетку.", show_alert=True)
            return
        if action[1] == "move":
            flags = set_position(flags, x, y)
            save_flags()
            await callback.answer("Ты отправился дальше.")
        else:
            if (x, y) != (current_x, current_y):
                await callback.answer("Это уже не твоё текущее местоположение.", show_alert=True)
                return
            await callback.answer()
        await visual_answer(callback.message, tile_text(x, y, flags), reply_markup=tile_keyboard_for_player(x, y, flags))
        return

    if len(action) == 4 and action[1] == "search_at":
        try:
            x, y = int(action[2]), int(action[3])
        except ValueError:
            await callback.answer("Неверные координаты.", show_alert=True)
            return
        if (x, y) != position_from_flags(flags):
            await callback.answer("Сначала вернись в эту местность.", show_alert=True)
            return

        # The Telegram bot and Mini App use the same authoritative loot service.
        # This keeps reward rolls, inventory changes and anti-duplicate markers identical.
        result = await perform_world_action(uid, "search")
        if not result.get("ok"):
            error_messages = {
                "invalid_world_action": "Исследование сейчас недоступно.",
            }
            await callback.answer(
                error_messages.get(result.get("error"), "Не удалось завершить исследование."),
                show_alert=True,
            )
            return
        if result.get("status") == "already_searched":
            await callback.answer("Ты уже исследовал это место.")
            await callback.message.answer(
                "Здесь больше нет найденных припасов. Но можно отправиться дальше.",
                reply_markup=tile_keyboard_for_player(x, y, list(get_story_progress(uid)["flags"])),
            )
            return

        discovery = result["discovery"]
        reward = {
            **discovery,
            "xp": result["xp"],
            "credits": result["credits"],
            "material": result["material"],
            "material_quantity": result["material_quantity"],
            "bonus_item": result["bonus_item"],
            "bonus_quantity": result["bonus_quantity"],
        }
        discovery_text = result.get("message", "") + "\n\n" + format_world_discovery(reward)
        for earned in result.get("alpha_rewards", []):
            discovery_text += (
                f"\n\n🎁 НАГРАДА АЛЬФА-ТЕСТИРОВЩИКА: {earned['label']}\n"
                f"+{earned['credits']} кредитов · +{earned['xp']} XP"
            )

        updated_flags = list(get_story_progress(uid)["flags"])
        await callback.answer("Находка записана.")
        await visual_answer(
            callback.message,
            discovery_text,
            reply_markup=tile_keyboard_for_player(x, y, updated_flags),
        )
        return

    if len(action) == 4 and action[1] == "chest_at":
        try:
            x, y = int(action[2]), int(action[3])
        except ValueError:
            await callback.answer("Неверные координаты сундука.", show_alert=True)
            return
        if (x, y) != position_from_flags(flags):
            await callback.answer("Сундук находится не в этой местности.", show_alert=True)
            return
        result = await perform_world_action(uid, "chest")
        if not result.get("ok"):
            await callback.answer("Сундук здесь не обнаружен.", show_alert=True)
            return
        if result.get("status") == "chest_done":
            await callback.answer("Сундук уже пуст.")
            return
        await callback.answer("Обнаружен сундук!")
        await visual_answer(
            callback.message,
            result["message"],
            reply_markup=coordinate_chest_keyboard(x, y, result["chest"]),
        )
        return

    if len(action) == 4 and action[1] == "open_chest":
        try:
            x, y = int(action[2]), int(action[3])
        except ValueError:
            await callback.answer("Неверные координаты сундука.", show_alert=True)
            return
        if (x, y) != position_from_flags(flags):
            await callback.answer("Ты уже покинул эту местность.", show_alert=True)
            return
        result = await perform_world_action(uid, "open_chest")
        if not result.get("ok"):
            if result.get("error") == "missing_chest_key":
                await callback.answer(
                    f"Для открытия нужен предмет: {result.get('required_key_name', 'подходящий ключ')}. Найди его во время исследования мира.",
                    show_alert=True,
                )
            else:
                await callback.answer("Сундук уже открыт или недоступен.", show_alert=True)
            return
        message = result["message"] + (
            f"\n\nНаграда: +{result['xp']} XP · +{result['credits']} кредитов"
            f"\n{ITEMS[result['material']]['name']} ×{result['material_quantity']}"
            f"\n{result['bonus_name']} ×{result['bonus_quantity']}"
            f"\n\nКачество добычи: {result['loot_tier_label']}."
        )
        updated_flags = list(get_story_progress(uid)["flags"])
        await callback.answer("Сундук открыт! Награда получена.")
        await visual_answer(
            callback.message,
            message,
            reply_markup=tile_keyboard_for_player(x, y, updated_flags),
        )
        return

    if len(action) == 4 and action[1] == "force_open_chest":
        try:
            x, y = int(action[2]), int(action[3])
        except ValueError:
            await callback.answer("Неверные координаты сундука.", show_alert=True)
            return
        if (x, y) != position_from_flags(flags):
            await callback.answer("Ты уже покинул эту местность.", show_alert=True)
            return
        result = await perform_world_action(uid, "force_open_chest")
        if not result.get("ok"):
            await callback.answer("Попытка недоступна. Проверь сундук ещё раз.", show_alert=True)
            return
        message = result["message"]
        if result.get("status") == "chest_opened":
            message += (f"\n\nНаграда: +{result['xp']} XP · +{result['credits']} кредитов"
                        f"\n{ITEMS[result['material']]['name']} ×{result['material_quantity']}"
                        f"\n{result['bonus_name']} ×{result['bonus_quantity']}")
        elif result.get("status") == "chest_injury":
            message += f"\nТравма: −{result['hp_damage']} HP."
        await callback.answer("Попытка завершена.")
        await visual_answer(callback.message, message,
                            reply_markup=tile_keyboard_for_player(x, y, list(get_story_progress(uid)["flags"])))
        return

    if len(action) == 2 and action[1] == "remove_curse":
        result = await perform_world_action(uid, "remove_curse")
        if not result.get("ok"):
            await callback.answer("Нет активного проклятия или отсутствует печать.", show_alert=True)
            return
        await callback.answer(result["message"], show_alert=True)
        return

    if len(action) == 4 and action[1] == "trap_at":
        try:
            x, y = int(action[2]), int(action[3])
        except ValueError:
            await callback.answer("Неверные координаты ловушки.", show_alert=True)
            return
        if (x, y) != position_from_flags(flags):
            await callback.answer("Ловушка находится не в этой местности.", show_alert=True)
            return
        result = await perform_world_action(uid, "trap")
        if not result.get("ok"):
            await callback.answer("Ловушка здесь не обнаружена.", show_alert=True)
            return
        if result.get("status") == "trap_done":
            await callback.answer("Ловушка уже обезврежена.")
            return
        await callback.answer("Обнаружен механизм!")
        await visual_answer(
            callback.message,
            result["message"],
            reply_markup=coordinate_trap_keyboard(x, y, result["trap"]),
        )
        return

    if len(action) == 5 and action[1] == "disarm_at":
        try:
            x, y = int(action[2]), int(action[3])
        except ValueError:
            await callback.answer("Неверные координаты ловушки.", show_alert=True)
            return
        if (x, y) != position_from_flags(flags):
            await callback.answer("Ты уже покинул эту местность.", show_alert=True)
            return
        result = await perform_world_action(uid, "resolve_trap", action[4])
        if not result.get("ok"):
            await callback.answer("Попытка уже недоступна. Проверь местность ещё раз.", show_alert=True)
            return
        message = result["message"]
        if result["status"] == "trap_disarmed":
            material_name = ITEMS[result["material"]]["name"]
            message += (
                f"\n\nНаграда: +{result['xp']} XP · +{result['credits']} кредитов"
                f"\nМатериал: {material_name} ×{result['material_quantity']}"
            )
        else:
            message += f"\nУрон: −{result['hp_damage']} HP."
        updated_flags = list(get_story_progress(uid)["flags"])
        await callback.answer("Ловушка обезврежена!" if result["status"] == "trap_disarmed" else "Ловушка сработала!")
        await visual_answer(
            callback.message,
            message,
            reply_markup=tile_keyboard_for_player(x, y, updated_flags),
        )
        return


    if len(action) == 4 and action[1] == "winter_at":
        try:
            x, y = int(action[2]), int(action[3])
        except ValueError:
            await callback.answer("Неверные координаты святилища.", show_alert=True)
            return
        if (x, y) != position_from_flags(flags):
            await callback.answer("Сначала доберись до зимнего святилища.", show_alert=True)
            return
        result = await perform_world_action(uid, "winter_enter")
        if not result.get("ok"):
            await callback.answer("Зимнее святилище сейчас недоступно.", show_alert=True)
            return
        await callback.answer("Древняя магия откликнулась.")
        if result.get("status") == "winter_done":
            quest_flags = list(get_story_progress(uid)["flags"])
            if "winter_quest_done" in quest_flags:
                await visual_answer(callback.message, result["message"], reply_markup=tile_keyboard_for_player(x, y, quest_flags))
            else:
                started = "winter_quest_started" in quest_flags
                ready = "world_found_0_-4" in quest_flags and "world_found_1_-4" in quest_flags
                await visual_answer(callback.message, result["message"], reply_markup=winter_quest_keyboard(started, ready))
        else:
            await visual_answer(callback.message, result["message"],
                                reply_markup=winter_sanctuary_keyboard())
        return

    if len(action) == 3 and action[1] == "winter_quest":
        quest_action = "winter_quest_start" if action[2] == "start" else "winter_quest_turnin" if action[2] == "turnin" else None
        if not quest_action:
            await callback.answer("Неизвестное действие задания.", show_alert=True)
            return
        result = await perform_world_action(uid, quest_action)
        if not result.get("ok"):
            message = "Сначала найди оба сигнальных знака: (0, −4) и (1, −4)." if result.get("error") == "winter_quest_steps_incomplete" else "Задание сейчас недоступно."
            await callback.answer(message, show_alert=True)
            return
        updated_flags = list(get_story_progress(uid)["flags"])
        await callback.answer("Задание обновлено!")
        if result.get("status") == "winter_quest_completed":
            message = result["message"] + f"\n\nПолучено: +{result['xp']} XP · +{result['credits']} кредитов · ❄️ Снежный осколок ×{result['item_quantity']}."
            await visual_answer(callback.message, message, reply_markup=tile_keyboard_for_player(0, -2, updated_flags))
        else:
            ready = "world_found_0_-4" in updated_flags and "world_found_1_-4" in updated_flags
            await visual_answer(callback.message, result["message"], reply_markup=winter_quest_keyboard(True, ready))
        return

    if len(action) == 2 and action[1] == "bearer_start":
        result = await perform_world_action(uid, "bearer_start")
        if not result.get("ok"):
            messages = {
                "bearer_locked": "Сначала заверши главу «Эхо за пределами Бездны».",
                "bearer_not_at_heart": "След знаменосца открывается у Сердца зимы.",
            }
            await callback.answer(messages.get(result.get("error"), "Путь пока недоступен."), show_alert=True)
            return
        await callback.answer("След знаменосца открыт!")
        await visual_answer(
            callback.message, result["message"],
            reply_markup=tile_keyboard_for_player(1, -8, list(get_story_progress(uid)["flags"])),
        )
        return

    if len(action) == 2 and action[1] == "bearer_meet":
        result = await perform_world_action(uid, "bearer_meet")
        if not result.get("ok"):
            messages = {
                "bearer_not_started": "Сначала найди след у Сердца зимы.",
                "bearer_location_missing": "Сначала осмотри найденное место.",
                "bearer_not_at_rendezvous": "Знаменосец находится в другой местности.",
            }
            await callback.answer(messages.get(result.get("error"), "Встреча пока недоступна."), show_alert=True)
            return
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🏰 Спросить о Второй Башне", callback_data="world:bearer_choice:tower")],
            [InlineKeyboardButton(text="🚪 Спросить, кто сумел выйти", callback_data="world:bearer_choice:exit")],
        ]) if result.get("status") == "bearer_encounter" else tile_keyboard_for_player(3, -8, list(get_story_progress(uid)["flags"]))
        await callback.answer("Последний знаменосец заговорил.")
        await visual_answer(callback.message, result["message"], reply_markup=keyboard)
        return

    if len(action) == 3 and action[1] == "bearer_choice":
        result = await perform_world_action(uid, "bearer_meet", choice=action[2])
        if not result.get("ok"):
            await callback.answer("Этот ответ больше недоступен.", show_alert=True)
            return
        await callback.answer("Ответ сохранён.")
        await visual_answer(
            callback.message, result["message"],
            reply_markup=tile_keyboard_for_player(3, -8, list(get_story_progress(uid)["flags"])),
        )
        return

    if len(action) == 2 and action[1] == "bearer_turnin":
        result = await perform_world_action(uid, "bearer_turnin")
        if not result.get("ok"):
            messages = {
                "bearer_not_at_heart": "Знак нужно передать у Сердца зимы.",
                "bearer_evidence_missing": "Сначала встреться со знаменосцем и задай вопрос.",
            }
            await callback.answer(messages.get(result.get("error"), "Знак пока нельзя передать."), show_alert=True)
            return
        reward = f"\n\nПолучено: +{result['xp']} XP · +{result['credits']} кредитов\n{ITEMS[result['item']]['name']} ×1"
        await callback.answer("Глава завершена!")
        await visual_answer(
            callback.message, result["message"] + reward,
            reply_markup=tile_keyboard_for_player(1, -8, list(get_story_progress(uid)["flags"])),
        )
        return

    if len(action) == 2 and action[1] == "echo_start":
        result = await perform_world_action(uid, "echo_start")
        if not result.get("ok"):
            messages = {
                "echoes_locked": "Сначала заверши зимнюю кампанию и победи Сердце зимы.",
                "echoes_not_at_heart": "След открывается у Сердца зимы.",
            }
            await callback.answer(messages.get(result.get("error"), "След пока недоступен."), show_alert=True)
            return
        await callback.answer("Новая глава открыта!")
        await visual_answer(
            callback.message, result["message"],
            reply_markup=tile_keyboard_for_player(1, -8, list(get_story_progress(uid)["flags"])),
        )
        return

    if len(action) == 2 and action[1] == "echo_investigate":
        result = await perform_world_action(uid, "echo_investigate")
        if not result.get("ok"):
            messages = {
                "echoes_locked": "Сначала заверши зимнюю кампанию и победи Сердце зимы.",
                "echoes_not_started": "Сначала начни новую главу у Сердца зимы.",
                "echoes_rift_not_found": "Сначала осмотри найденное место.",
                "echoes_not_at_rift": "Разлом находится в другой местности.",
            }
            await callback.answer(messages.get(result.get("error"), "Разлом пока недоступен."), show_alert=True)
            return
        if result.get("status") == "echoes_choice":
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="👁 Прислушаться к голосу", callback_data="world:echo_choice:listen")],
                [InlineKeyboardButton(text="🔒 Укрепить печать разлома", callback_data="world:echo_choice:seal")],
            ])
            await callback.answer("Разлом открыл два пути.")
            await visual_answer(callback.message, result["message"], reply_markup=keyboard)
        else:
            await callback.answer("Выбор уже сохранён.")
            await visual_answer(
                callback.message, result["message"],
                reply_markup=tile_keyboard_for_player(2, -8, list(get_story_progress(uid)["flags"])),
            )
        return

    if len(action) == 3 and action[1] == "echo_choice":
        result = await perform_world_action(uid, "echo_investigate", choice=action[2])
        if not result.get("ok"):
            await callback.answer("Этот выбор больше недоступен.", show_alert=True)
            return
        await callback.answer("Выбор сохранён.")
        await visual_answer(
            callback.message, result["message"],
            reply_markup=tile_keyboard_for_player(2, -8, list(get_story_progress(uid)["flags"])),
        )
        return

    if len(action) == 2 and action[1] == "echo_turnin":
        result = await perform_world_action(uid, "echo_turnin")
        if not result.get("ok"):
            messages = {
                "echoes_not_at_heart": "Свидетельство нужно передать у Сердца зимы.",
                "echoes_evidence_missing": "Сначала исследуй разлом и сделай выбор.",
            }
            await callback.answer(messages.get(result.get("error"), "Свидетельство пока нельзя передать."), show_alert=True)
            return
        reward = f"\n\nПолучено: +{result['xp']} XP · +{result['credits']} кредитов\n{ITEMS[result['item']]['name']} ×1"
        await callback.answer("Глава завершена!")
        await visual_answer(
            callback.message, result["message"] + reward,
            reply_markup=tile_keyboard_for_player(1, -8, list(get_story_progress(uid)["flags"])),
        )
        return

    if len(action) == 2 and action[1] == "winter_chapter_start":
        result = await perform_world_action(uid, "winter_chapter_start")
        if not result.get("ok"):
            messages = {
                "winter_campaign_locked": "Сначала заверши поручение «Следы ледяного дозора».",
                "winter_campaign_waiting": "Все доступные главы уже начаты или завершены. Следующая откроется в свой день.",
                "winter_event_inactive": "Новые зимние главы больше нельзя начинать.",
            }
            await callback.answer(messages.get(result.get("error"), "Не удалось начать главу."), show_alert=True)
            return
        await callback.answer(f"Глава {result['chapter']} начата!")
        await visual_answer(
            callback.message,
            f"📜 ГЛАВА {result['chapter']}/14 · {result['title']}\n\n"
            f"{result['message']}\n\n{result['task']}\n\n"
            f"Цель: координаты ({result['x']}, {result['y']}). После исследования вернись к маяку.",
            reply_markup=tile_keyboard_for_player(0, -2, list(get_story_progress(uid)["flags"])),
        )
        return

    if len(action) == 2 and action[1] == "winter_chapter":
        result = await perform_world_action(uid, "winter_chapter")
        if not result.get("ok"):
            if result.get("error") == "winter_chapter_location_missing":
                message = f"Сначала исследуй координаты ({result['x']}, {result['y']}): {result['task']}"
            elif result.get("error") == "winter_campaign_waiting":
                message = "Все доступные на сегодня главы уже завершены. Следующая откроется в свой день."
            elif result.get("error") == "winter_final_boss_required":
                message = "Сначала победи Сердце зимы в ледяном зале, затем возвращайся за наградой главы."
            else:
                message = "Зимняя глава пока недоступна."
            await callback.answer(message, show_alert=True)
            return
        await callback.answer(f"Глава {result['chapter']} завершена!")
        reward = f"\n\nПолучено: +{result['xp']} XP · +{result['credits']} кредитов · ❄️ Снежный осколок ×{result['shards']}."
        await visual_answer(
            callback.message,
            f"📜 ГЛАВА {result['chapter']}/14 · {result['title']}\n\n{result['message']}{reward}",
            reply_markup=tile_keyboard_for_player(0, -2, list(get_story_progress(uid)["flags"])),
        )
        return

    if len(action) == 2 and action[1] == "winter_boss":
        result = await perform_world_action(uid, "winter_boss")
        if not result.get("ok"):
            messages = {
                "winter_boss_locked": "Сначала заверши тринадцатую главу и дождись четырнадцатого дня события.",
                "winter_boss_location_missing": "Сначала исследуй ледяной зал на координатах (1, −8).",
                "winter_boss_already_defeated": "Сердце зимы уже повержено.",
                "winter_boss_not_here": "Врата находятся в другой местности.",
                "winter_event_inactive": "Зимнее событие завершено.",
                "battle_already_active": "Сначала заверши текущий бой."
            }
            await callback.answer(messages.get(result.get("error"), "Не удалось начать битву."), show_alert=True)
            return
        player = get_player(uid)
        await callback.answer("Первородный холод пробудился!")
        await visual_answer(
            callback.message,
            format_battle_status(player, result["battle_state"], player["floor"], continuation=False),
            reply_markup=battle_keyboard(),
        )
        return

    if len(action) == 3 and action[1] == "winter_choice":
        result = await perform_world_action(uid, "winter_resolve", choice=action[2])
        if not result.get("ok"):
            await callback.answer("Этот выбор больше недоступен.", show_alert=True)
            return
        updated_flags = list(get_story_progress(uid)["flags"])
        await callback.answer("Зимняя магия пробудилась!")
        reward_text = (
            f"Получено: {result['xp']} XP · {result['credits']} кредитов · "
            f"❄️ Снежный осколок ×{result['item_quantity']}."
        )
        await visual_answer(
            callback.message, result["message"] + "\n\n" + reward_text,
            reply_markup=tile_keyboard_for_player(0, -2, updated_flags),
        )
        return
    if len(action) == 4 and action[1] == "encounter_at":
        try:
            x, y = int(action[2]), int(action[3])
        except ValueError:
            await callback.answer("Неверные координаты.", show_alert=True)
            return
        if (x, y) != position_from_flags(flags):
            await callback.answer("Событие доступно только в текущей местности.", show_alert=True)
            return

        result = await perform_world_action(uid, "event")
        if not result.get("ok"):
            await callback.answer("Событие сейчас недоступно.", show_alert=True)
            return
        event_index = result.get("event_index")
        event = COORDINATE_EVENTS[event_index] if event_index is not None else None
        event_label = event[1] if event else result.get("choice_label", "Выбери, как поступить:")
        await callback.answer()
        await visual_answer(
            callback.message,
            format_world_event(result["message"]),
            reply_markup=coordinate_event_keyboard(
                x, y, event_index, event_label, choices=result.get("choices", [])
            ),
        )
        return

    if action[1] in {"resolve_at", "resolve_choice"}:
        try:
            if action[1] == "resolve_at" and len(action) in {5, 6}:
                x, y, event_index = int(action[2]), int(action[3]), int(action[4])
                selected_id = action[5] if len(action) == 6 else None
            elif action[1] == "resolve_choice" and len(action) == 5:
                x, y = int(action[2]), int(action[3])
                selected_id = action[4]
            else:
                raise ValueError
        except ValueError:
            await callback.answer("Неверный выбор события.", show_alert=True)
            return
        if (x, y) != position_from_flags(flags):
            await callback.answer("Событие больше недоступно.", show_alert=True)
            return

        result = await perform_world_action(uid, "resolve_event", choice=selected_id)
        if not result.get("ok"):
            errors = {
                "event_unavailable": "Это событие уже завершено или недоступно.",
                "event_already_rewarded": "Награда за это событие уже получена.",
                "invalid_event_choice": "Этот вариант выбора недоступен.",
            }
            await callback.answer(errors.get(result.get("error"), "Не удалось завершить событие."), show_alert=True)
            return

        if result.get("status") == "world_battle":
            player = get_player(uid)
            await callback.answer("Начинается сражение!")
            await visual_answer(
                callback.message,
                format_battle_status(player, result["battle_state"], player["floor"], continuation=False),
                reply_markup=battle_keyboard(),
            )
            return

        updated_flags = list(get_story_progress(uid)["flags"])
        event_text = format_world_event_result(
            selected_id or "Решение принято",
            result.get("xp", 0),
            result.get("credits", 0),
            message=result.get("message"),
            hp_damage=result.get("hp_damage", 0),
            material=result.get("material"),
            material_quantity=result.get("material_quantity", 0),
        )
        await callback.answer("Решение принято.")
        await visual_answer(
            callback.message,
            event_text,
            reply_markup=tile_keyboard_for_player(x, y, updated_flags),
        )
        return

    if len(action) == 2 and action[1] == "map":
        await callback.answer()
        await callback.message.answer(
            "🧭 КАРТА ЗАБЫТЫХ ЗЕМЕЛЬ\nВыбирай любую область. Пути между соседними землями доступны прямо из локаций.",
            reply_markup=world_map_keyboard(flags),
        )
        return

    if len(action) == 3 and action[1] in {"loc", "travel"} and action[2] in WORLD_LOCATIONS:
        location_id = action[2]
        await callback.answer("Ты прибыл в новую область." if action[1] == "travel" else "")
        await visual_answer(callback.message,
            world_text(location_id, flags),
            reply_markup=location_keyboard(location_id, f"world_looted_{location_id}" in flags, flags),
        )
        return

    if len(action) == 3 and action[1] == "search" and action[2] in WORLD_LOCATIONS:
        location_id = action[2]
        location = WORLD_LOCATIONS[location_id]
        reward_flag = f"world_looted_{location_id}"
        if reward_flag in flags:
            await callback.answer("Здесь больше нечего искать.")
            await callback.message.answer(
                location["searched_again"],
                reply_markup=location_keyboard(location_id, True, flags),
            )
            return

        reward = location["reward"]
        success = grant_reward_once(
            uid,
            reward_flag,
            reward.get("xp", 0),
            reward.get("credits", 0),
            item=reward.get("item"),
        )

        if success:
            flags.append(reward_flag)
            reward_text = location["reward_text"]
        else:
            reward_text = "Ты нашёл следы прежних обитателей, но взять с собой ничего не удалось."

        await callback.answer("Место исследовано.")
        await visual_answer(callback.message,
            location["search_text"] + "\n\n" + reward_text,
            reply_markup=location_keyboard(location_id, success, flags),
        )
        return

    if len(action) == 3 and action[1] == "encounter" and action[2] in WORLD_LOCATIONS:
        location_id = action[2]
        if any(flag.startswith(f"world_event_done_{location_id}_") for flag in flags):
            await callback.answer("В этой области ты уже пережил встречу.")
            return
        encounter_id = pending_encounter(flags, location_id)
        if not encounter_id:
            encounter_id = choose_encounter(location_id)
            flags.append(f"world_event_pending_{location_id}_{encounter_id}")
            save_flags()
        await callback.answer()
        await visual_answer(callback.message,
            encounter_text(location_id, encounter_id),
            reply_markup=encounter_keyboard(location_id, encounter_id),
        )
        return

    if len(action) == 5 and action[1] == "event":
        location_id, encounter_id, choice = action[2], action[3], action[4]
        pending_flag = f"world_event_pending_{location_id}_{encounter_id}"
        reward = encounter_reward(location_id, encounter_id, choice) if location_id in ENCOUNTERS and encounter_id in ENCOUNTERS[location_id] else None
        if not reward or pending_flag not in flags:
            await callback.answer("Эта встреча уже завершена или недоступна.", show_alert=True)
            return
        label, xp_reward, credit_reward = reward
        done_flag = f"world_event_done_{location_id}_{encounter_id}"
        if not grant_reward_once(
            uid, done_flag, xp_reward, credit_reward, remove_flags=[pending_flag]
        ):
            await callback.answer("Награда за эту встречу уже получена.", show_alert=True)
            return
        flags = [flag for flag in flags if flag != pending_flag]
        flags.append(done_flag)
        await callback.answer("Решение принято.")
        await callback.message.answer(
            f"Ты сделал свой выбор: {label}.\nПолучено: {xp_reward} XP и {credit_reward} кредитов.",
            reply_markup=location_keyboard(location_id, f"world_looted_{location_id}" in flags, flags),
        )
        return

    if len(action) == 4 and action[1] == "dialogue":
        result = choose_dialogue(uid, action[2], action[3])
        if not result["ok"]:
            await callback.answer("Персонажа нет поблизости или тема недоступна.", show_alert=True)
            return
        await callback.answer("Воспоминание записано." if not result["repeat"] else "Вы уже говорили об этом.")
        await callback.message.answer(
            result["message"],
            reply_markup=tile_keyboard_for_player(*position_from_flags(flags), flags),
        )
        return

    if len(action) == 3 and action[1] == "npc" and action[2] in {"marta", "scout", "keeper", "mire", "cartographer"}:
        npc_id = action[2]
        npc_names = {"marta": "🧓 Марта", "scout": "🧭 Следопыт Рен", "keeper": "🪦 Смотритель Эдрик", "mire": "🕯 Искательница Иара", "cartographer": "🔭 Картограф Севир"}
        result = await perform_world_action(uid, npc_id)
        if not result["ok"]:
            messages = {
                "marta_not_here": "Марты здесь нет. Вернись в Пепельную деревню.",
                "scout_not_here": "Следопыта Рена здесь нет. Найди его в Шепчущем лесу.",
                "keeper_not_here": "Смотрителя Эдрика здесь нет. Найди его на Кладбище безымянных.",
                "mire_not_here": "Искательницы Иары здесь нет. Найди её у Чёрного болота.",
                "cartographer_not_here": "Картографа Севира здесь нет. Найди его у Старой обсерватории.",
                "invalid_world_action": "Это поручение сейчас недоступно.",
            }
            await callback.answer(messages.get(result["error"], "Не удалось поговорить с персонажем."), show_alert=True)
            return
        status = result.get("status")
        if status == "quest_started":
            await callback.answer("Новое задание принято.")
        elif status == "quest_completed":
            await callback.answer("Задание выполнено!")
        elif status == "quest_waiting":
            await callback.answer("Нужно выполнить цель поручения.")
        else:
            await callback.answer("Персонаж благодарит тебя.")
        reward_text = (f"\n\nПолучено: {result['xp']} XP и {result['credits']} кредитов."
                       if result.get("xp") or result.get("credits") else "")
        await callback.message.answer(
            npc_names[npc_id] + "\n\n" + result["message"] + reward_text,
            reply_markup=tile_keyboard_for_player(*position_from_flags(flags), flags),
        )
        return

    await callback.answer("Это действие больше недоступно.", show_alert=True)

@dp.callback_query(lambda c: c.data and c.data.startswith("world:"))
async def world_choice(callback: CallbackQuery):
    """Serialize per-player world actions to prevent duplicate reward callbacks."""
    lock = world_locks.setdefault(callback.from_user.id, asyncio.Lock())
    async with lock:
        await _world_choice_unlocked(callback)


@dp.message(Command("quests"))
async def quests_command(message: Message):
    uid = message.from_user.id
    player = require_player(message)
    if not player:
        await message.answer("Сначала выбери героя через /start.", reply_markup=heroes_keyboard())
        return

    from datetime import datetime, timezone
    progress = get_story_progress(uid)
    daily_claim = get_daily_claim(uid)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    quest_log = build_quest_log(player, progress, daily_claim, today)
    await visual_answer(message, format_quest_log(quest_log), main_keyboard())




@dp.callback_query(lambda c: c.data and c.data.startswith("story:"))
async def story_choice(callback: CallbackQuery):
    uid = callback.from_user.id
    choice = callback.data.split(":", 1)[1]
    result = await choose_story(uid, choice)
    if not result["ok"]:
        messages = {
            "player_not_found": "Сначала создай героя через /start.",
            "choice_unavailable": "Этот выбор уже недоступен. Открой /story.",
            "invalid_choice": "Неизвестный выбор.",
        }
        await callback.answer(messages.get(result["error"], "Не удалось выполнить выбор."), show_alert=True)
        return

    await callback.answer()
    if result["battle"]:
        await run_fight(uid, callback.message)
        return
    await send_story_scene(callback.message, result["scene"], result["flags"])


@dp.message(Command("profile"))
async def profile_command(message: Message):
    p = require_player(message)
    if not p:
        await message.answer("Сначала выбери героя через /start", reply_markup=heroes_keyboard())
        return
    hero_name = HEROES.get(p["hero"], {}).get("name", p["hero"])
    await visual_answer(
        message,
        "╔══════════════════════╗\n"
        "        🧙 ЛЕТОПИСЬ ГЕРОЯ\n"
        "╚══════════════════════╝\n\n"
        f"👤 Имя: {p['name']}\n"
        f"⚔️ Путь: {hero_name}\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"⭐ Уровень: {p['level']}     ✨ Опыт: {p['xp']}\n"
        f"🏰 Испытание: этаж {p['floor']}\n"
        f"💰 Кредиты: {p['credits']}\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Твоя история ещё не завершена.",
        main_keyboard()
    )


@dp.message(Command("status"))
async def status_command(message: Message):
    p = require_player(message)
    if not p:
        await message.answer("Сначала выбери героя через /start", reply_markup=heroes_keyboard())
        return
    items = get_inventory(message.from_user.id)
    equipped = get_equipment(message.from_user.id)
    state = get_battle_session(message.from_user.id)
    battle_text = f"{state['enemy']['name']} — {state['enemy_hp']} HP" if state else "нет"
    await visual_answer(message, f"📊 ПОЛНОЕ СОСТОЯНИЕ\n\n🧙 {p['name']}\n❤️ HP: {p['hp']}\n"
        f"⚔️ Урон: {p['damage']}\n🛡 Броня: {p['armor']}\n🏰 Этаж: {p['floor']}\n"
        f"⭐ Уровень: {p['level']}\n✨ XP: {p['xp']}\n💰 Кредиты: {p['credits']}\n"
        f"🎒 Предметов: {len(items)}\n⚙️ Экипировано: {equipped or 'нет'}\n⚔️ Бой: {battle_text}", main_keyboard())


@dp.message(Command("stats"))
@dp.message(Command("hero"))
async def stats_command(message: Message):
    p = require_player(message)
    if not p:
        await message.answer("Сначала выбери героя через /start", reply_markup=heroes_keyboard())
        return
    await visual_answer(message, f"🧙 ГЕРОЙ\n\n❤️ HP: {p['hp']}\n⚔️ Урон: {p['damage']}\n"
        f"🛡 Броня: {p['armor']}\n🏰 Этаж: {p['floor']}\n⭐ Уровень: {p['level']}\n✨ XP: {p['xp']}", main_keyboard())


@dp.message(Command("skills"))
async def skills_command(message: Message):
    player = require_player(message)
    if not player:
        await message.answer("Сначала выбери героя через /start", reply_markup=heroes_keyboard())
        return
    tree = build_skill_tree(player, get_story_progress(message.from_user.id))
    lines = [f"✧ ДЕРЕВО НАВЫКОВ — {tree['class_name']}",
             f"Уровень: {tree['level']} · Свободные очки: {tree['points_available']}", ""]
    for skill in tree["skills"]:
        status = "✓ изучено" if skill["learned"] else "доступно" if skill["can_learn"] else f"закрыто (ур. {skill['level']})"
        bonuses = []
        if skill["hp"]: bonuses.append(f"+{skill['hp']} HP")
        if skill["damage"]: bonuses.append(f"+{skill['damage']} атаки")
        if skill["armor"]: bonuses.append(f"+{skill['armor']} защиты")
        lines.append(f"{skill['name']} — {status}\n{skill['description']} · {' / '.join(bonuses)}")
    lines.append("\nОткрой Mini App → «Навыки», чтобы изучить доступный навык. В Telegram: /learnskill ID_НАВЫКА.")
    await visual_answer(message, "\n\n".join(lines), main_keyboard())


@dp.message(Command("learnskill"))
async def learn_skill_command(message: Message):
    player = require_player(message)
    if not player:
        await message.answer("Сначала выбери героя через /start", reply_markup=heroes_keyboard())
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Укажи ID навыка. Список: /skills")
        return
    result = learn_skill(message.from_user.id, parts[1].strip())
    if not result["ok"]:
        errors = {
            "no_skill_points": "Нет свободных очков развития.",
            "level_too_low": "Пока не достигнут нужный уровень.",
            "skill_prerequisite": "Сначала изучи предыдущий навык ветки.",
            "skill_already_learned": "Этот навык уже изучен.",
            "specialization_locked": "Ты уже выбрал другую специализацию.",
            "unknown_skill": "Такого навыка нет в твоей ветке."
        }
        await message.answer(errors.get(result["error"], "Не удалось изучить навык.") + " Используй /skills.")
        return
    skill = result["skill"]
    bonuses = []
    if skill["hp"]: bonuses.append(f"+{skill['hp']} HP")
    if skill["damage"]: bonuses.append(f"+{skill['damage']} атаки")
    if skill["armor"]: bonuses.append(f"+{skill['armor']} защиты")
    await visual_answer(message, f"✧ НАВЫК ИЗУЧЕН\n\n{skill['name']}\n{skill['description']}\nУлучшения: {' / '.join(bonuses)}", main_keyboard())


@dp.message(Command("tower"))
@dp.message(Command("floor"))
async def tower_command(message: Message):
    p = require_player(message)
    if not p:
        await message.answer("Сначала выбери героя через /start.", reply_markup=heroes_keyboard())
        return
    await visual_answer(message, f"🏰 БАШНЯ\n\nТекущий этаж: {p['floor']}\n"
        "Победи врага, чтобы открыть следующий этаж.", main_keyboard())


@dp.message(Command("battle"))
@dp.message(Command("continue"))
async def battle_command(message: Message):
    uid = message.from_user.id
    logger.info("Battle command received")
    try:
        await run_fight(uid, message)
        logger.info("Battle command finished")
    except Exception:
        logger.exception("Battle command failed")
        try:
            await message.answer(
                "⚠️ Не удалось запустить бой из-за внутренней ошибки. "
                "Попробуй ещё раз через минуту."
            )
        except Exception:
            logger.exception("Could not send battle failure notice")

@dp.message(Command("attack"))
@dp.message(Command("skill"))
@dp.message(Command("defend"))
@dp.message(Command("potion"))
@dp.message(Command("escape"))
async def battle_command_shortcuts(message: Message):
    cmd = (message.text or "").split()[0].lstrip("/").split("@")[0]
    await process_battle_action(message.from_user.id, message, cmd)


async def _enemy_command_unlocked(message: Message):
    p = require_player(message)
    if not p:
        await message.answer("Сначала выбери героя через /start", reply_markup=heroes_keyboard())
        return
    state = get_battle_session(message.from_user.id)
    if state is None and p["tower_cleared"]:
        await visual_answer(message, "👑 Ты уже прошёл все испытания башни.", main_keyboard())
        return
    if not state:
        state = start_battle(p, p["floor"])
        save_battle_session(message.from_user.id, state)
    state = ensure_battle_id(state)
    save_battle_session(message.from_user.id, state)
    await visual_answer(message, f"👹 ПРОТИВНИК\n\n{state['enemy']['name']}\n❤️ HP: {state['enemy_hp']}\n"
        f"⚔️ Урон: {state['enemy']['damage']}\n🏰 Этаж: {p['floor']}", battle_keyboard())


@dp.message(Command("enemy"))
async def enemy_command(message: Message):
    lock = battle_locks.setdefault(message.from_user.id, asyncio.Lock())
    async with lock:
        await _enemy_command_unlocked(message)


async def _auto_command_unlocked(message: Message):
    p = require_player(message)
    if not p:
        await message.answer("Сначала выбери героя через /start", reply_markup=heroes_keyboard())
        return
    state = get_battle_session(message.from_user.id)
    if state is None and p["tower_cleared"]:
        await visual_answer(message, "👑 Этот путь уже пройден. Все 10 испытаний позади.", main_keyboard())
        return
    state = ensure_battle_id(state or start_battle(p, p["floor"]))
    save_battle_session(message.from_user.id, state)
    steps = 0
    while state["player_hp"] > 0 and state["enemy_hp"] > 0 and steps < 500:
        # Автобой бережёт зелья: использует одно только при критически низком HP.
        has_potion = "health_potion" in get_inventory(message.from_user.id)
        low_health = state["player_hp"] <= max(1, int(p["hp"] * 0.4))
        if has_potion and low_health and remove_item(message.from_user.id, "health_potion"):
            auto_action = "potion"
        else:
            auto_action = "skill" if int(state.get("skill_cooldown", 0)) == 0 else "attack"
        state = battle_turn(p, state, auto_action)
        steps += 1
    if state["enemy_hp"] <= 0:
        enemy_name = state["enemy"]["name"]
        defeated_floor = p["floor"]
        reward = state["enemy"].get("reward", 100)
        xp_reward = 100 + defeated_floor * 25
        awarded = complete_battle_victory(
            message.from_user.id, state["battle_id"], defeated_floor, MAX_FLOOR, xp_reward, reward,
            battle_material_drop(defeated_floor)
        )
        if awarded:
            alpha_result = record_alpha_test_activity(message.from_user.id, "battle")
            result_text = (
                f"🤖 АВТО-БОЙ\n\n🏆 Победа!\n👹 Побеждён враг: {enemy_name}\n🏰 Этаж: {defeated_floor}\n"
                f"💰 +{reward} кредитов\n⭐ +{xp_reward} XP\n"
                + ("👑 Вершина башни покорена!" if defeated_floor >= MAX_FLOOR else "⬆️ Следующий этаж открыт.")
            )
            if alpha_result.get("earned"):
                for earned in alpha_result["earned"]:
                    result_text += (
                        f"\n\n🎁 НАГРАДА АЛЬФА-ТЕСТИРОВЩИКА: {earned['label']}\n"
                        f"+{earned['credits']} кредитов · +{earned['xp']} XP"
                    )
        else:
            result_text = "ℹ️ Эта победа уже была засчитана. Награды повторно не начислены."
        await visual_answer(message, result_text, main_keyboard())
    else:
        if state["player_hp"] <= 0:
            delete_battle_session(message.from_user.id)
            await visual_answer(message, "🤖 АВТО-БОЙ\n\n💀 Поражение.\n❤️ Герой восстановится перед следующим боем.", main_keyboard())
        else:
            save_battle_session(message.from_user.id, state)
            await visual_answer(message, f"🤖 АВТО-БОЙ — этаж {p['floor']}\n\n⏸ Бой не завершён.\n❤️ Осталось: {state['player_hp']} HP\n🤖 {state['enemy']['name']}: {state['enemy_hp']} HP", battle_keyboard())


@dp.message(Command("auto"))
async def auto_command(message: Message):
    lock = battle_locks.setdefault(message.from_user.id, asyncio.Lock())
    async with lock:
        await _auto_command_unlocked(message)


async def _use_potion_outside_battle(uid):
    lock = battle_locks.setdefault(uid, asyncio.Lock())
    async with lock:
        if get_battle_session(uid):
            return {"status": "in_battle"}
        return await asyncio.to_thread(use_health_potion, uid, 30)


def _backpack_keyboard(items):
    rows = []
    owned = set(items)
    equipment_types = {
        "weapon", "armor", "helmet", "shield", "gloves",
        "boots", "ring", "amulet", "artifact",
    }

    # Show one action per distinct owned item; quantities remain visible in the list.
    for item_id in dict.fromkeys(items):
        data = ITEMS.get(item_id)
        if not data:
            continue
        if data.get("type") in equipment_types:
            rows.append([InlineKeyboardButton(
                text="⚙️ Надеть: " + data["name"],
                callback_data="equip_" + item_id,
            )])

    if "health_potion" in owned:
        rows.append([InlineKeyboardButton(
            text="💊 Использовать зелье здоровья",
            callback_data="use_health_potion",
        )])

    if any(ITEMS.get(item, {}).get("type") == "material" for item in owned):
        rows.append([InlineKeyboardButton(
            text="⚒ Открыть мастерскую",
            callback_data="open_forge",
        )])

    if any(ITEMS.get(item, {}).get("type") in equipment_types for item in owned):
        rows.append([InlineKeyboardButton(
            text="🛡 Посмотреть надетое снаряжение",
            callback_data="open_equipment",
        )])

    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


@dp.message(Command("use"))
async def use_item_command(message: Message):
    raw = command_arg(message).strip()
    if not raw:
        await message.answer(
            "Чтобы использовать зелье здоровья, напиши: /use health_potion\n"
            "Или открой 🎒 Рюкзак и нажми «Использовать зелье здоровья»."
        )
        return
    item = resolve_item_id(raw)
    if item != "health_potion":
        await message.answer("Пока вне боя можно использовать только зелье здоровья. Команда: /use health_potion")
        return
    result = await _use_potion_outside_battle(message.from_user.id)
    status = result.get("status")
    if status == "in_battle":
        await message.answer("⚔️ Сейчас идёт бой. Используй кнопку «💊 Зелье» в боевом меню.")
    elif status == "no_potion":
        await message.answer("🎒 В рюкзаке нет зелий здоровья. Купи их в /shop.")
    elif status == "full_hp":
        await message.answer(f"❤️ Здоровье уже полное: {result['current_hp']}/{result['max_hp']}. Зелье не потрачено.")
    elif status == "used":
        await visual_answer(
            message,
            f"💊 Зелье использовано вне боя.\n\n❤️ Восстановлено {result['healed']} HP.\n"
            f"Здоровье: {result['current_hp']}/{result['max_hp']}.\n\n"
            + inventory_text(get_inventory(message.from_user.id)),
            _backpack_keyboard(get_inventory(message.from_user.id)),
        )
    else:
        await message.answer("Не удалось использовать зелье. Попробуй ещё раз.")


@dp.message(Command("backpack"))
@dp.message(Command("inventory"))
async def backpack_command(message: Message):
    items = get_inventory(message.from_user.id)
    await visual_answer(
        message,
        inventory_text(items),
        _backpack_keyboard(items) or main_keyboard(),
    )


@dp.callback_query(lambda c: c.data == "use_health_potion")
async def use_health_potion_callback(callback: CallbackQuery):
    await callback.answer()
    result = await _use_potion_outside_battle(callback.from_user.id)
    status = result.get("status")
    if status == "in_battle":
        await callback.message.answer("⚔️ Сейчас идёт бой. Используй кнопку «💊 Зелье» в боевом меню.")
    elif status == "no_potion":
        await callback.message.answer("🎒 В рюкзаке нет зелий здоровья.")
    elif status == "full_hp":
        await callback.message.answer(f"❤️ Здоровье уже полное: {result['current_hp']}/{result['max_hp']}. Зелье не потрачено.")
    elif status == "used":
        items = get_inventory(callback.from_user.id)
        await visual_answer(
            callback.message,
            f"💊 Зелье использовано вне боя.\n\n❤️ Восстановлено {result['healed']} HP.\n"
            f"Здоровье: {result['current_hp']}/{result['max_hp']}.\n\n"
            + inventory_text(items),
            _backpack_keyboard(items),
        )
    else:
        await callback.message.answer("Не удалось использовать зелье. Попробуй ещё раз.")


@dp.message(Command("equipment"))
async def equipment_command(message: Message):
    p = require_player(message)
    if not p:
        await message.answer("Сначала выбери героя через /start", reply_markup=heroes_keyboard())
        return
    items = get_inventory(message.from_user.id)
    await visual_answer(message, equipment_text(items, get_equipment(message.from_user.id)), equipment_keyboard(items))


def _forge_view(user_id, page=0):
    items = get_inventory(user_id)
    progress = get_story_progress(user_id)
    recipes = build_crafting_catalog(items)
    upgrades = build_upgrade_catalog(items, progress["flags"])

    entries = [("craft", recipe) for recipe in recipes if not recipe["owned"]]
    entries.extend(("upgrade", item) for item in upgrades)
    page_size = 5
    page_count = max(1, (len(entries) + page_size - 1) // page_size)
    page = max(0, min(int(page), page_count - 1))
    current = entries[page * page_size:(page + 1) * page_size]

    lines = [
        "⚒ МАСТЕРСКАЯ БЕЗДНЫ",
        "Создание предметов и улучшение экипировки.",
        f"Страница {page + 1}/{page_count} · всего вариантов: {len(entries)}",
        "",
    ]
    rows = []

    for kind, data in current:
        if kind == "craft":
            lines.extend(["🔨 " + data["name"] + " · " + rarity_text(data), data["description"]])
            missing = []
            if data["materials"]:
                lines.append("Материалы: " + ", ".join(
                    f'{m["name"]} [{rarity_text(m)}] {m["owned"]}/{m["required"]}'
                    for m in data["materials"]
                ))
                missing = [
                    f'{m["name"]} ×{m["required"] - m["owned"]}'
                    for m in data["materials"] if m["owned"] < m["required"]
                ]
            if data["can_craft"]:
                rows.append([InlineKeyboardButton(
                    text="🔨 Создать: " + data["name"],
                    callback_data="forge:craft:" + data["id"],
                )])
            else:
                lines.append("Не хватает: " + ", ".join(missing) + ".")
                rows.append([InlineKeyboardButton(
                    text="🔒 Не хватает материалов: " + data["name"],
                    callback_data="forge:craft:" + data["id"],
                )])
        else:
            lines.extend([
                "✦ " + data["name"] + " · " + rarity_text(ITEMS.get(data["id"], {})),
                f'Уровень: {data["level"]}/3 · {data["stat_name"]}: {data["current_stat"]}',
            ])
            missing = []
            if data["materials"]:
                lines.append("Материалы: " + ", ".join(
                    f'{m["name"]} {m["owned"]}/{m["required"]}'
                    for m in data["materials"]
                ))
                missing = [
                    f'{m["name"]} ×{m["required"] - m["owned"]}'
                    for m in data["materials"] if m["owned"] < m["required"]
                ]
            if data["can_upgrade"]:
                rows.append([InlineKeyboardButton(
                    text=f'✦ Усилить: {data["name"]} → {data["next_level"]}',
                    callback_data="forge:upgrade:" + data["id"],
                )])
            elif data["maxed"]:
                lines.append("Достигнут максимальный уровень.")
            else:
                lines.append("Не хватает: " + ", ".join(missing) + ".")
                rows.append([InlineKeyboardButton(
                    text="🔒 Не хватает материалов: " + data["name"],
                    callback_data="forge:upgrade:" + data["id"],
                )])
        lines.append("")

    if not entries:
        lines.append("Пока нет доступных рецептов или предметов для улучшения.")

    navigation = []
    if page > 0:
        navigation.append(InlineKeyboardButton(
            text="◀ Назад", callback_data=f"forge:page:{page - 1}"
        ))
    if page + 1 < page_count:
        navigation.append(InlineKeyboardButton(
            text="Далее ▶", callback_data=f"forge:page:{page + 1}"
        ))
    if navigation:
        rows.append(navigation)

    keyboard = InlineKeyboardMarkup(inline_keyboard=rows)
    return "\n".join(lines), keyboard

@dp.message(Command("forge"))
async def forge_command(message: Message):
    player = require_player(message)
    if not player:
        await message.answer("Сначала выбери героя через /start", reply_markup=heroes_keyboard())
        return
    text, keyboard = _forge_view(message.from_user.id)
    await message.answer(text, reply_markup=keyboard)


@dp.callback_query(lambda c: c.data and c.data.startswith("forge:page:"))
async def forge_page_callback(callback: CallbackQuery):
    try:
        page = int(callback.data.rsplit(":", 1)[1])
    except (TypeError, ValueError):
        await callback.answer("Страница не найдена.", show_alert=True)
        return
    text, keyboard = _forge_view(callback.from_user.id, page)
    await callback.answer()
    await callback.message.answer(text, reply_markup=keyboard)


@dp.callback_query(lambda c: c.data and c.data.startswith("forge:craft:"))
async def forge_craft_callback(callback: CallbackQuery):
    item_id = callback.data.split(":", 2)[2]
    result = await asyncio.to_thread(craft_item, callback.from_user.id, item_id)
    if not result["ok"]:
        messages = {
            "unknown_recipe": "Такого рецепта нет.",
            "already_owned": "Этот предмет уже есть в рюкзаке.",
            "materials_missing": "Не хватает материалов для создания предмета.",
            "player_not_found": "Сначала создай героя через /start.",
        }
        await callback.answer(messages.get(result["error"], "Не удалось создать предмет."), show_alert=True)
        return
    await callback.answer("Создано: " + result["item"]["name"] + "!")
    text, keyboard = _forge_view(callback.from_user.id)
    await callback.message.answer(
        "🔨 Предмет создан и добавлен в рюкзак.\n\n" + text,
        reply_markup=keyboard,
    )


@dp.callback_query(lambda c: c.data and c.data.startswith("forge:upgrade:"))
async def forge_upgrade_callback(callback: CallbackQuery):
    item_id = callback.data.split(":", 2)[2]
    result = await asyncio.to_thread(upgrade_equipment, callback.from_user.id, item_id)
    if not result["ok"]:
        messages = {
            "materials_missing": "Не хватает материалов для следующего уровня.",
            "equipment_not_owned": "Эта экипировка больше не находится в рюкзаке.",
            "upgrade_max_level": "Уже достигнут максимальный уровень.",
        }
        await callback.answer(messages.get(result["error"], "Не удалось улучшить экипировку."), show_alert=True)
        return
    await callback.answer("Экипировка усилена до уровня " + str(result["level"]) + "!")
    text, keyboard = _forge_view(callback.from_user.id)
    await callback.message.answer(text, reply_markup=keyboard)


@dp.message(Command("equip"))
async def equip_command(message: Message):
    item = command_arg(message).replace("-", "_").replace(" ", "_")
    item = {"меч":"iron_sword","железный_меч":"iron_sword","стальной_меч":"steel_sword","клинок":"steel_sword","клинок_бездны":"abyss_blade","броня":"steel_armor","стальная_броня":"steel_armor","усиленная_броня":"reinforced_armor","доспех_стража":"guardian_armor"}.get(item, item)
    if equip_item(message.from_user.id, item):
        await message.answer("⚙️ Экипировано.", reply_markup=equipment_keyboard(get_inventory(message.from_user.id)))
    else:
        await message.answer("❌ Предмет не найден в рюкзаке.")

@dp.message(Command("unequip"))
async def unequip_command(message: Message):
    unequip_item(message.from_user.id)
    await message.answer("❌ Экипировка снята.", reply_markup=equipment_keyboard(get_inventory(message.from_user.id)))

@dp.message(Command("items"))
async def items_command(message: Message):
    lines = []
    for item_id, data in ITEMS.items():
        if data.get("damage"):
            bonus = f"+{data['damage']} урона"
        elif data.get("armor"):
            bonus = f"+{data['armor']} брони"
        elif data.get("heal"):
            bonus = f"восстанавливает {data['heal']} HP"
        else:
            bonus = "без бонуса"
        lines.append(f"• {item_id} — {data['name']} · {rarity_text(data)} ({bonus})")
    await message.answer("📦 ПРЕДМЕТЫ\n\n" + "\n".join(lines))


@dp.message(Command("shop"))
async def shop_command(message: Message):
    lines = ["🛒 ЛАВКА БЕЗДНЫ", ""]
    for item_id, price in SHOP_PRICES.items():
        rarity = rarity_text(ITEMS[item_id])
        lines.append(f"• {ITEMS[item_id]['name']} — {rarity} · {price} кредитов")
    lines.extend([
        "",
        "🛍 КАК ПОКУПАТЬ",
        "Напиши /buy, затем название предмета. Если нужно несколько зелий — добавь количество в конце.",
        "",
        "Примеры:",
        "• /buy зелье здоровья — купить 1 зелье",
        "• /buy зелье здоровья 5 — купить 5 зелий",
        "• /buy steel_armor — купить стальную броню",
        "",
        "ℹ️ Важно:",
        "• За один раз можно купить от 1 до 99 зелий.",
        "• Количество указывай только для зелий. Экипировку покупают по 1 экземпляру.",
        "• Название предмета и количество разделяй пробелом.",
        "• При покупке нескольких зелий игра спишет всю сумму и выдаст все зелья одновременно. Если кредитов не хватит, покупка не состоится и ничего не спишется.",
    ])
    await visual_answer(message, "\n".join(lines), main_keyboard())


@dp.message(Command("buy"))
async def buy_command(message: Message):
    p = require_player(message)
    raw_arg = command_arg(message)
    if not raw_arg:
        await message.answer(
            "🛒 Чтобы купить предмет, напиши его название после команды /buy.\n\n"
            "Примеры:\n"
            "• /buy зелье здоровья — 1 зелье\n"
            "• /buy зелье здоровья 5 — 5 зелий\n"
            "• /buy steel_armor — 1 предмет экипировки\n\n"
            "Количество можно указывать только для зелий (от 1 до 99)."
        )
        return
    parts = raw_arg.rsplit(maxsplit=1)
    quantity = 1
    item_arg = raw_arg
    if len(parts) == 2 and parts[1].isdigit():
        quantity = int(parts[1])
        item_arg = parts[0]
    item = resolve_item_id(item_arg)
    if not p:
        await message.answer("Сначала выбери героя через /start", reply_markup=heroes_keyboard())
        return
    if item not in SHOP_PRICES:
        await message.answer(
            "❌ Не удалось найти такой предмет. Проверь название в каталоге /shop.\n"
            "Пример: /buy зелье здоровья 5"
        )
        return
    if quantity < 1 or quantity > 99:
        await message.answer("❌ За один раз можно купить от 1 до 99 зелий.")
        return
    if quantity > 1 and item != "health_potion":
        await message.answer("❌ Несколько штук за раз можно купить только для зелий. Экипировка покупается по одному экземпляру.")
        return
    unit_price = SHOP_PRICES[item]
    total_price = unit_price * quantity
    if not buy_item(message.from_user.id, item, total_price, quantity=quantity):
        current = get_player(message.from_user.id)
        if current and current["credits"] < total_price:
            await message.answer(
                f"💰 Не хватает кредитов. Нужно {total_price} за {quantity} шт. "
                "Покупка не выполнена, кредиты не списаны."
            )
        elif item != "health_potion" and item in get_inventory(message.from_user.id):
            await message.answer("ℹ️ Этот предмет экипировки уже есть в рюкзаке. Второй такой экземпляр купить нельзя.")
        else:
            await message.answer("❌ Покупка не состоялась. Кредиты не списаны, предметы не добавлены. Попробуй ещё раз.")
        return
    await message.answer(
        f"🛒 Куплено: {ITEMS[item]['name']} · {rarity_text(ITEMS[item])} ×{quantity} за {total_price} кредитов.",
        reply_markup=main_keyboard(),
    )


@dp.message(Command("sell"))
async def sell_command(message: Message):
    p = require_player(message)
    item = resolve_item_id(command_arg(message))
    prices = {key: value // 2 for key, value in SHOP_PRICES.items()}
    if not p:
        await message.answer("Сначала выбери героя через /start", reply_markup=heroes_keyboard())
        return
    if item not in prices:
        await message.answer("❌ Предмет не найден. Посмотри рюкзак: /inventory.")
        return
    if not sell_item(message.from_user.id, item, prices[item]):
        await message.answer("❌ Этого предмета нет в рюкзаке.")
        return
    await message.answer(
        f"💰 Продано: {ITEMS[item]['name']} за {prices[item]} кредитов.",
        reply_markup=main_keyboard(),
    )


@dp.message(Command("coins"))
@dp.message(Command("balance"))
async def balance_command(message: Message):
    p = require_player(message)
    if not p:
        await message.answer("Сначала выбери героя через /start", reply_markup=heroes_keyboard())
        return
    await message.answer(f"💰 Баланс: {p['credits']} кредитов")


@dp.message(Command("level"))
@dp.message(Command("xp"))
async def level_command(message: Message):
    p = require_player(message)
    if not p:
        await message.answer("Сначала выбери героя через /start", reply_markup=heroes_keyboard())
        return
    next_xp = p["level"] * 500
    await message.answer(f"⭐ Уровень: {p['level']}\n✨ XP: {p['xp']} / {next_xp}")


@dp.message(Command("achievements"))
async def achievements_command(message: Message):
    p = require_player(message)
    if not p:
        await message.answer("Сначала выбери героя через /start", reply_markup=heroes_keyboard())
        return
    achievements = [
        ("🥉 Первый этаж", p["floor"] >= 2),
        ("⚔️ Первая победа", p["xp"] >= 100),
        ("🔥 Этаж 10", p["floor"] >= 10),
        ("💰 Богач", p["credits"] >= 1000),
    ]
    await message.answer("🏆 ДОСТИЖЕНИЯ\n\n" + "\n".join(("✅ " if ok else "🔒 ") + name for name, ok in achievements))


@dp.message(Command("rating"))
@dp.message(Command("top"))
async def rating_command(message: Message):
    rows = top_players(10)
    if not rows:
        await message.answer("🏆 Пока нет игроков.")
        return
    await message.answer("🏆 ТОП ИГРОКОВ\n\n" + "\n".join(
        f"{i}. {row['name']} — этаж {row['floor']} • ур. {row['level']} • XP {row['xp']}"
        for i, row in enumerate(rows, 1)
    ))


@dp.message(Command("daily"))
async def daily_command(message: Message):
    p = require_player(message)
    if not p:
        await message.answer("Сначала выбери героя через /start", reply_markup=heroes_keyboard())
        return
    from datetime import datetime, timezone
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if not claim_daily_reward(message.from_user.id, day, 50, 250):
        await message.answer("🎁 Ежедневная награда уже получена сегодня.")
        return
    await visual_answer(message, format_daily_reward(50, 250), main_keyboard())


def is_creator(user_id: int) -> bool:
    """Only the configured creator account may manage promotional codes."""
    creator_id = os.environ.get("CREATOR_TELEGRAM_ID", "").strip()
    if not creator_id:
        creator_id = os.environ.get("FEEDBACK_ADMIN_ID", "").strip()
    return bool(creator_id) and str(user_id) == creator_id


@dp.message(Command("promo"))
async def promo_command(message: Message):
    code = (message.text or "").partition(" ")[2].strip()
    if not code:
        await message.answer(
            "🎟 АКТИВАЦИЯ ПРОМОКОДА\n\n"
            "Введи команду и код одним сообщением:\n"
            "/promo NEXUS-XXXXX\n\n"
            "Один и тот же аккаунт может активировать каждый промокод только один раз. "
            "Проверь срок действия и лимит активаций."
        )
        return

    player = require_player(message)
    if not player:
        await message.answer("Сначала создай героя через /start. После этого сможешь активировать промокод.")
        return

    result = redeem_promo_code(message.from_user.id, code)
    status = result.get("status")
    messages = {
        "invalid": "❌ Такой промокод не найден. Проверь написание и попробуй ещё раз.",
        "expired": "⌛ Срок действия этого промокода истёк.",
        "exhausted": "🎟 Лимит активаций этого промокода уже исчерпан.",
        "already_used": "ℹ️ Ты уже активировал этот промокод. Повторно использовать его нельзя.",
        "no_player": "Сначала создай героя через /start.",
        "already_owned": "ℹ️ Этот предмет у тебя уже есть. Промокод не потрачен.",
        "invalid_reward": "❌ Награда этого промокода больше недоступна.",
    }
    if status != "success":
        await message.answer(messages.get(status, "Не удалось активировать промокод. Попробуй позже."))
        return

    reward_lines = []
    if result["credits"]:
        reward_lines.append(f"💰 Кредиты: +{result['credits']}")
    if result["xp"]:
        reward_lines.append(f"✨ Опыт: +{result['xp']} XP")
    if result.get("item"):
        quantity = result.get("item_quantity", 1)
        reward_lines.append(f"🎁 Предмет: {result['item_name']}" + (f" ×{quantity}" if quantity > 1 else ""))
    await message.answer(
        "🎉 ПРОМОКОД АКТИВИРОВАН!\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🎟 Код: {result['code']}\n"
        + "\n".join(reward_lines)
        + "\n\nНаграда уже зачислена твоему герою."
    )


@dp.message(Command("promohelp"))
async def promo_help_command(message: Message):
    if is_creator(message.from_user.id):
        await message.answer(
            "🛠 ИНСТРУКЦИЯ СОЗДАТЕЛЯ: ПРОМОКОДЫ\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Создавать промокоды можно только в личном чате с ботом.\n\n"
            "ФОРМАТ:\n"
            "/promocreate КОД КРЕДИТЫ ОПЫТ [ЛИМИТ] [СРОК_ДНЕЙ] [ПРЕДМЕТ] [КОЛИЧЕСТВО]\n\n"
            "ПРИМЕРЫ:\n"
            "• Кредиты и опыт:\n/promocreate ABYSS500 500 100 50 7\n\n"
            "• Оружие без дополнительных наград:\n/promocreate VOIDGIFT 0 0 100 0 void_reaper\n\n"
            "• Пять зелий здоровья:\n/promocreate POTION 0 0 100 0 health_potion 5\n\n"
            "• Броня + кредиты + опыт:\n/promocreate ARMORGIFT 500 200 50 7 void_aegis\n\n"
            "ПАРАМЕТРЫ:\n"
            "КОД — латинские буквы, цифры, дефис или подчёркивание.\n"
            "КРЕДИТЫ / ОПЫТ — размер соответствующей награды.\n"
            "ЛИМИТ — максимальное число успешных активаций.\n"
            "СРОК_ДНЕЙ — срок действия; 0 означает без ограничения по сроку.\n"
            "ПРЕДМЕТ — ID предмета из каталога или его русское название.\n"
            "КОЛИЧЕСТВО — число предметов; для уникального оружия и брони оставляй 1.\n\n"
            "УПРАВЛЕНИЕ:\n"
            "/promolist — список промокодов и их состояние.\n"
            "/promocreate — создать новый промокод (формат указан выше).\n"
            "/promodelete КОД — удалить промокод, чтобы его больше нельзя было активировать.\n"
            "Игроки активируют код командой /promo КОД.\n\n"
            "ВАЖНО:\n"
            "Если игрок уже владеет уникальным предметом, такой код не расходуется. "
            "Проверяй написание ID предмета и лимит перед публикацией."
        )
        return

    await message.answer(
        "🎟 ИНСТРУКЦИЯ ПО ПРОМОКОДАМ\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "1. Получи действующий код от создателя игры или из официального объявления.\n"
        "2. Отправь боту: /promo ТВОЙ-КОД\n"
        "3. Награда начислится после успешной активации.\n\n"
        "Каждый код можно активировать один раз на аккаунт. У него может быть общий лимит и срок действия. "
        "Если уникальный предмет уже есть у тебя, промокод с этим предметом не сгорит.\n"
        "Команда /promo без кода покажет краткую подсказку."
    )


@dp.message(Command("players"))
async def players_command(message: Message):
    if not is_creator(message.from_user.id):
        await message.answer("⛔ Эта команда доступна только создателю игры.")
        return
    try:
        stats = get_player_statistics()
    except Exception:
        logger.exception("Could not build player statistics")
        await message.answer("Не удалось получить статистику. Попробуй позже.")
        return
    await message.answer(
        "📊 NEXUS · СТАТИСТИКА ИГРОКОВ\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"👥 Всего зарегистрировано: {stats['total_players']}\n"
        f"🟢 Всего активны за 24 часа: {stats['active_24h']}\n"
        f"📅 Всего активны за 7 дней: {stats['active_7d']}\n\n"
        "🤖 TELEGRAM-БОТ\n"
        f"• За 24 часа: {stats['telegram_active_24h']}\n"
        f"• За 7 дней: {stats['telegram_active_7d']}\n\n"
        "🎮 MINI APP\n"
        f"• За 24 часа: {stats['miniapp_active_24h']}\n"
        f"• За 7 дней: {stats['miniapp_active_7d']}\n\n"
        f"🧪 Альфа-тестеры: {stats['alpha_testers']}\n"
        f"🆕 Новые сегодня: {stats['new_today']}\n\n"
        "🧭 ПУТЬ НОВИЧКА\n"
        f"• Создали героя: {stats['onboarding']['hero_created']}\n"
        f"• Начали приключение: {stats['onboarding']['first_adventure_started']}\n"
        f"• Открыли Mini App: {stats['onboarding']['miniapp_opened']}\n"
        f"• Нашли первую находку: {stats['onboarding']['first_discovery']}\n"
        f"• Приняли первое задание: {stats['onboarding']['first_quest_started']}\n"
        f"• Завершили первое задание: {stats['onboarding']['first_quest_completed']}\n\n"
        "Платформенная активность считается отдельно: один игрок может попасть и в статистику бота, и в Mini App. Общая активность — без двойного подсчёта. Учёт по платформам начинается после установки обновления; старые действия задним числом не восстановить."
    )


@dp.message(Command("promocreate"))
async def promo_create_command(message: Message):
    if not is_creator(message.from_user.id):
        await message.answer("⛔ Эта команда доступна только создателю игры.")
        return

    parts = (message.text or "").split()
    if len(parts) < 4 or len(parts) > 8:
        await message.answer(
            "🛠 СОЗДАНИЕ ПРОМОКОДА\n\n"
            "Формат:\n"
            "/promocreate КОД КРЕДИТЫ ОПЫТ [ЛИМИТ] [СРОК_ДНЕЙ] [ПРЕДМЕТ] [КОЛИЧЕСТВО]\n\n"
            "Примеры:\n"
            "/promocreate ABYSS500 500 100 50 7\n"
            "/promocreate VOIDGIFT 0 0 100 0 void_reaper\n"
            "/promocreate POTION 0 0 100 0 health_potion 5\n\n"
            "Предмет указывается по ID из каталога или русскому названию. "
            "Количество больше 1 разрешено для зелий и материалов. "
            "Если уникальный предмет уже есть у игрока, код не будет потрачен."
        )
        return

    raw_code = parts[1].upper()
    if not raw_code or len(raw_code) > 32 or not raw_code.isascii() or not all(ch.isalnum() or ch in "_-" for ch in raw_code):
        await message.answer("❌ Код может содержать только латинские буквы, цифры, дефис и подчёркивание (до 32 символов).")
        return
    try:
        credits = int(parts[2])
        xp = int(parts[3])
        max_uses = int(parts[4]) if len(parts) >= 5 else 100
        days = int(parts[5]) if len(parts) >= 6 else 0
        reward_item = resolve_item_id(parts[6]) if len(parts) >= 7 else None
        reward_quantity = int(parts[7]) if len(parts) >= 8 else 1
    except ValueError:
        await message.answer("❌ Кредиты, опыт, лимит, срок и количество должны быть целыми числами.")
        return
    if not (0 <= credits <= 1_000_000 and 0 <= xp <= 1_000_000):
        await message.answer("❌ Кредиты и опыт должны быть от 0 до 1 000 000.")
        return
    if not (1 <= max_uses <= 100_000) or not (0 <= days <= 3650):
        await message.answer("❌ Проверь лимит активаций (1–100 000) и срок (0–3650 дней).")
        return
    if reward_item is not None:
        item_data = ITEMS.get(reward_item)
        if not item_data:
            await message.answer("❌ Предмет не найден. Проверь ID или название по каталогу /items.")
            return
        if not 1 <= reward_quantity <= 99:
            await message.answer("❌ Количество предметов должно быть от 1 до 99.")
            return
        if reward_quantity > 1 and item_data.get("type") not in {"material", "consumable"}:
            await message.answer("❌ Оружие, броню и аксессуары можно выдавать только по 1 экземпляру.")
            return
    elif credits == 0 and xp == 0:
        await message.answer("❌ Укажи хотя бы одну награду: кредиты, опыт или предмет.")
        return

    expires_at = int(time.time()) + days * 86400 if days else None
    created = create_promo_code(
        raw_code, credits, xp, max_uses, expires_at, message.from_user.id,
        reward_item=reward_item, reward_quantity=reward_quantity,
    )
    if not created:
        await message.answer("⚠️ Такой промокод уже существует или параметры награды некорректны.")
        return
    reward_summary = [f"💰 Кредиты: {credits}", f"✨ Опыт: {xp} XP"]
    if reward_item:
        reward_summary.append(f"🎁 Предмет: {ITEMS[reward_item]['name']}" + (f" ×{reward_quantity}" if reward_quantity > 1 else ""))
    await message.answer(
        "✅ ПРОМОКОД СОЗДАН\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🎟 Код: {raw_code}\n"
        + "\n".join(reward_summary)
        + f"\n🔢 Лимит: {max_uses} активаций\n"
        + (f"⌛ Действует до: {time.strftime('%d.%m.%Y %H:%M UTC', time.gmtime(expires_at))}" if expires_at else "⌛ Срок действия: без ограничения")
        + "\n\nПередай игрокам только сам код. Для активации они используют /promo КОД."
    )


@dp.message(Command("promolist"))
async def promo_list_command(message: Message):
    if not is_creator(message.from_user.id):
        await message.answer("⛔ Эта команда доступна только создателю игры.")
        return
    codes = list_promo_codes(30)
    if not codes:
        await message.answer("🎟 Пока нет созданных промокодов.")
        return
    now = int(time.time())
    lines = ["🎟 ПРОМОКОДЫ СОЗДАТЕЛЯ", "━━━━━━━━━━━━━━━━━━━━"]
    for row in codes:
        state = "активен"
        if row["expires_at"] is not None and row["expires_at"] <= now:
            state = "истёк"
        elif row["uses"] >= row["max_uses"]:
            state = "лимит исчерпан"
        expires = time.strftime("%d.%m.%Y", time.gmtime(row["expires_at"])) if row["expires_at"] else "без срока"
        lines.append(
            f"• {row['code']} — {state}\n"
            f"  +{row['credits']} кредитов, +{row['xp']} XP\n"
            + (f"  Предмет: {ITEMS[row['reward_item']]['name']} ×{row['reward_quantity']}\n" if row["reward_item"] in ITEMS else "")
            + f"  Использовано: {row['uses']}/{row['max_uses']} · до {expires}"
        )
    await message.answer("\n".join(lines))


@dp.message(Command("promodelete"))
async def promo_delete_command(message: Message):
    if not is_creator(message.from_user.id):
        await message.answer("⛔ Эта команда доступна только создателю игры.")
        return
    code = (message.text or "").partition(" ")[2].strip().upper()
    if not code:
        await message.answer("Формат: /promodelete КОД")
        return
    if delete_promo_code(code):
        await message.answer(f"🗑 Промокод {code} отключён. Повторно активировать его больше нельзя.")
    else:
        await message.answer("Промокод не найден.")


@dp.message(Command("bonus"))
async def bonus_command(message: Message):
    await message.answer("🎁 БОНУСЫ\n\n/daily — ежедневная награда.\n/promo КОД — активировать промокод от создателя.\n/promohelp — подробная инструкция.\nТакже получай награды за победы в Башне и события мира.")


@dp.message(Command("next"))
async def next_command(message: Message):
    p = require_player(message)
    if not p:
        await message.answer("Сначала выбери героя через /start", reply_markup=heroes_keyboard())
        return
    state = get_battle_session(message.from_user.id)
    if state and state["enemy_hp"] > 0:
        await message.answer("🎯 Следующее действие: /attack\nВ бою сейчас доступна атака.")
    else:
        if p["tower_cleared"]:
            await message.answer("👑 Ты прошёл все 10 испытаний первой версии мира.")
        else:
            await message.answer("🎯 Следующее действие: /battle\nНачни бой на текущем этаже.")


PLAYER_GUIDE_TEXT = (
    "📖 ПУТЕВОДИТЕЛЬ ИГРОКА NEXUS\n"
    "Как начать играть, исследовать мир, сражаться и отправлять отзывы.\n\n"
    "🎮 1. ВХОД И ПЕРВЫЙ ШАГ\n"
    "Нажми «🎮 Открыть NEXUS» в приветствии или отправь /app. После выбора героя нажми «🧭 Начать исследование», чтобы получить карту и первые понятные действия. Перемещайся по соседним клеткам, затем исследуй местность или обыщи её. Основной сюжет необязателен. Бот и Mini App используют одного героя и одно сохранение.\n\n"
    "🧙 2. СОЗДАНИЕ ГЕРОЯ\n"
    "При первом запуске отправь /start и выбери класс: 🛡 Рыцарь — стойкий боец; 🗡 Ассасин — ловкий боец; 🔮 Маг — герой мистической силы. Герой привязан к твоему Telegram-аккаунту. Если ты уже играл, войди с того же аккаунта — не создавай нового персонажа.\n\n"
    "🧭 3. ИССЛЕДОВАНИЕ МИРА\n"
    "Открой вкладку «Мир», перемещайся кнопками направлений и нажми «Исследовать мир». Случайные события могут привести к находке, встрече, следам или загадке. Прочитай описание и выбери один из вариантов: решения могут давать разные награды и последствия. Не каждое событие означает бой. Исследовать мир можно независимо от сюжета.\n\n"
    "📖 4. СЮЖЕТ И ЗАДАНИЯ\n"
    "Вкладка «Сюжет» — история с диалогами, тайнами и выборами. Она необязательна: начни её сейчас или вернись позже. Во вкладке «Задания» проверяй цели и свой прогресс.\n\n"
    "⚔️ 5. БАШНЯ И БОИ\n"
    "Открой «Бой» и начни испытание. В свой ход выбери: атаку; особый навык (может иметь перезарядку); защиту; зелье (расходуется из запаса); отступление. Следи за HP героя и противника. Используй зелья обдуманно.\n\n"
    "🎒 6. РЮКЗАК И СНАРЯЖЕНИЕ\n"
    "Во вкладке «Сумка» хранятся найденные и купленные вещи. Фильтры позволяют выбрать оружие, броню или расходники. Сравни предмет с надетым и нажми кнопку экипировки. Оружие усиливает урон, броня — защиту, зелья восстанавливают здоровье. Проверяй характеристики, а не только редкость.\n\n"
    "🛒 7. ЛАВКА И НАГРАДЫ\n"
    "В «Лавке» покупай предметы за кредиты и продавай ненужные вещи. Перед покупкой проверь баланс и цену. Опыт (XP) повышает уровень. Ежедневную награду можно получить командой /daily.\n\n"
    "🎟 8. ПРОМОКОДЫ\n"
    "Если создатель опубликовал промокод, введи его в чате с ботом командой /promo КОД. Например: /promo ABYSS500. Награда (кредиты и/или опыт) начислится автоматически после подтверждения. Каждый промокод доступен один раз на аккаунт; у него также может быть общий лимит и срок действия. Команда /promohelp показывает полную инструкцию.\n\n"
    "✉️ 9. ОБРАТНАЯ СВЯЗЬ И БАГИ\n"
    "В Mini App открой вкладку «Связь», выбери «Баг», «Проблема», «Предложение» или «Другое», опиши ситуацию и нажми «Отправить сообщение». Или отправь боту: /feedback баг: после победы награда не появилась. Укажи, что делал, что ожидал и что случилось; если можешь — перечисли шаги для повторения ошибки. Не отправляй пароли и коды входа. После отправки появится подтверждение сохранения сообщения.\n\n"
    "💾 10. СОХРАНЕНИЕ И КОМАНДЫ\n"
    "Прогресс привязан к Telegram-аккаунту — не передавай доступ к нему. Полезные команды: /start — запуск; /app — открыть игру; /guide — инструкция; /rules — правила; /explore — исследование; /story — сюжет; /quests — задания; /battle — бой; /backpack — рюкзак; /equipment — экипировка; /shop — лавка; /daily — награда; /promo — промокод; /promohelp — инструкция; /feedback — обратная связь; /help — все команды.\n\n"
    "💡 СОВЕТ НОВИЧКУ\n"
    "Начни с исследования мира, внимательно читай варианты событий, затем проверь рюкзак и задания. Не трать зелья без необходимости. Ты сам выбираешь, когда исследовать мир, сражаться и проходить сюжет."
)


@dp.message(Command("guide"))
async def guide_command(message: Message):
    await message.answer(PLAYER_GUIDE_TEXT)


@dp.message(Command("settings"))
async def settings_command(message: Message):
    timezone_name = get_player_timezone(message.from_user.id)
    status = timezone_name or "не выбран — пока действует прежнее расписание"
    await message.answer(
        "⚙️ НАСТРОЙКИ\n\nЯзык: русский\nЧасовой пояс: " + status +
        "\n\nВыбери часовой пояс, чтобы получать все запланированные уведомления по местному времени.",
        reply_markup=timezone_picker_keyboard(),
    )


@dp.message(Command("timezone"))
async def timezone_command(message: Message):
    raw = (message.text or "").partition(" ")[2].strip()
    if raw:
        if not set_player_timezone(message.from_user.id, raw):
            await message.answer(
                "Не удалось распознать часовой пояс. Используй IANA-формат, например /timezone Europe/Moscow, "
                "или выбери регион кнопками через /timezone."
            )
            return
        await message.answer(timezone_picker_text(raw))
        return
    current = get_player_timezone(message.from_user.id)
    await message.answer(timezone_picker_text(current), reply_markup=timezone_picker_keyboard())


@dp.callback_query(lambda c: c.data == "timezone:home")
async def timezone_home_callback(callback: CallbackQuery):
    await callback.answer()
    current = get_player_timezone(callback.from_user.id)
    await callback.message.answer(timezone_picker_text(current), reply_markup=timezone_picker_keyboard())


@dp.callback_query(lambda c: c.data == "timezone:manual")
async def timezone_manual_callback(callback: CallbackQuery):
    await callback.answer()
    await callback.message.answer(timezone_picker_text(manual=True))


@dp.callback_query(lambda c: c.data and c.data.startswith("timezone:group:"))
async def timezone_group_callback(callback: CallbackQuery):
    group = callback.data.rsplit(":", 1)[-1]
    await callback.answer()
    await callback.message.answer(
        "🕒 Выбери свой часовой пояс:",
        reply_markup=timezone_picker_keyboard(group),
    )


@dp.callback_query(lambda c: c.data and c.data.startswith("timezone:set:"))
async def timezone_set_callback(callback: CallbackQuery):
    timezone_name = callback.data[len("timezone:set:"):]
    if not set_player_timezone(callback.from_user.id, timezone_name):
        await callback.answer("Не удалось сохранить часовой пояс.", show_alert=True)
        return
    await callback.answer("Часовой пояс сохранён.")
    await callback.message.answer(timezone_picker_text(timezone_name))


@dp.message(Command("language"))
async def language_command(message: Message):
    await message.answer("🌐 Сейчас доступен русский язык.")

@dp.message(Command("save"))
async def save_command(message: Message):
    uid = message.from_user.id
    # A saved battle can exist in the database even when this process has restarted.
    state = get_battle_session(uid)
    if state:
        save_battle_session(uid, state)
        await message.answer("💾 Бой сохранён. Прогресс текущего боя записан.")
    else:
        await message.answer("ℹ️ Активного боя нет. Начни через /battle.")


@dp.message(Command("about"))
async def about_command(message: Message):
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="🌐 Страница NEXUS на Playform",
            url="https://t.me/playformapp?startapp=src_p_neotowergamebot",
        )
    ]])
    await message.answer(
        "📖 ХРОНИКИ БЕЗДНЫ\nМрачная RPG с открытым исследованием мира и необязательной основной историей. "
        "Исследуй руины, ищи тайники, встречай странников, сражайся и возвращайся к сюжету тогда, когда сам захочешь."
        "\n\n/explore — исследовать мир\n/story — продолжить основную историю.",
        reply_markup=keyboard,
    )


@dp.message(Command("support"))
async def support_command(message: Message):
    await message.answer("🆘 Поддержка: опиши проблему и приложи скриншот.")


@dp.message(Command("start"))
async def start(message: Message):
    player = get_player(message.from_user.id)
    invite_url = await get_alpha_group_invite_url()
    winter_banner = (
        "❄️ NEXUS: WINTER OF ABYSS ❄️\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Снег укрыл забытые земли, а древняя магия пробудилась в глубинах Бездны.\n"
        "До 14 января исследуй зимнее событие и следи за новыми открытиями.\n\n"
    ) if winter_event_active() else ""
    await message.answer(
        winter_banner +
        "╔══════════════════════╗\n"
        "     ⚔️ ХРОНИКИ БЕЗДНЫ ⚔️\n"
        "╚══════════════════════╝\n\n"
        "Ты стоишь у края мира, где свет давно уступил место тьме.\n"
        "Каждый след может привести к сокровищу. Каждый выбор — изменить судьбу.\n\n"
        "✦ NEXUS: TOWER OF ABYSS\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🧭 Исследуй забытые земли\n"
        "📖 Раскрывай тайны истории\n"
        "⚔️ Сражайся и становись сильнее\n"
        "🎒 Собирай реликвии и снаряжение\n\n"
        "Выбери путь ниже. Правила и руководство помогут освоиться в Бездне.",
        reply_markup=welcome_keyboard(invite_url, include_app=bool(player)),
    )
    if player:
        await message.answer(
            "✦ С ВОЗВРАЩЕНИЕМ, ПУТНИК ✦\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Твой путь продолжается. Персонаж и весь прогресс сохранены.\n"
            "Выбери следующий шаг в Бездне.",
            reply_markup=main_keyboard()
        )
        if not get_player_timezone(message.from_user.id):
            await message.answer(
                timezone_picker_text(),
                reply_markup=timezone_picker_keyboard(),
            )
            mark_timezone_prompt_sent(message.from_user.id)
    else:
        await message.answer(
            "🜂 СОЗДАНИЕ ГЕРОЯ\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Кем ты станешь в мире, который пожирает свет?\n"
            "Выбери свой путь. Это решение определит начало твоей истории.",
            reply_markup=heroes_keyboard()
        )

@dp.callback_query(lambda c: c.data and c.data.startswith("hero_"))
async def choose_hero(callback: CallbackQuery):
    key = callback.data.replace("hero_", "", 1)
    h = HEROES.get(key)

    if not h:
        await callback.answer("Герой не найден", show_alert=True)
        return

    created = create_player(
        callback.from_user.id,
        callback.from_user.first_name,
        key,
        h["hp"],
        h["damage"],
        h["armor"]
    )

    if created:
        mark_player_registered(callback.from_user.id)
        try:
            record_onboarding_event(callback.from_user.id, "hero_created")
        except Exception:
            logger.exception("Could not record hero-created onboarding event")

    if not created:
        await visual_answer(
            callback.message,
            "🧙 Герой уже выбран. Можно сразу идти в бой.",
            main_keyboard()
        )
    else:
        await visual_answer(
            callback.message,
            f"🧙 {h['name']} выбран!\n\n"
            "⚔️ Железный меч уже экипирован. Здоровье и прогресс сохраняются автоматически.\n\n"
            "🧭 ТВОЁ ПЕРВОЕ ПРИКЛЮЧЕНИЕ\n"
            "Начни с кнопки «Начать первое приключение» — она приведёт тебя к первой области. "
            "Осмотри местность, затем выбери доступное действие и изучи результат. "
            "За находки и победы получай ресурсы и опыт. После первого шага можешь свободно "
            "исследовать мир, заниматься заданиями или открыть Mini App. "
            "Основной сюжет необязателен и не ограничивает исследование.",
            _new_player_ready_keyboard()
        )
        await callback.message.answer(
            timezone_picker_text(),
            reply_markup=timezone_picker_keyboard(),
        )
        mark_timezone_prompt_sent(callback.from_user.id)

    await callback.answer()


@dp.callback_query(lambda c: c.data == "start_first_exploration")
async def start_first_exploration_callback(callback: CallbackQuery):
    uid = callback.from_user.id
    if not get_player(uid):
        await callback.answer("Сначала выбери героя через /start.", show_alert=True)
        return
    state = await asyncio.to_thread(get_story_progress, uid)
    flags = list(state["flags"])
    x, y = position_from_flags(flags)
    try:
        await asyncio.to_thread(record_onboarding_event, uid, "first_adventure_started")
    except Exception:
        logger.exception("Could not record first-adventure onboarding event")
    await callback.answer("Приключение начинается!")
    await visual_answer(
        callback.message,
        "🧭 ПЕРВЫЙ ШАГ · ОКРЕСТНОСТИ БАШНИ\n\n"
        "Ты у подножия Башни. Первое задание начинается в Пепельной деревне: "
        "поговори с Мартой и прими поручение «Страница, пережившая пепел». "
        "Она попросит найти страницу в Затонувшем архиве. Вернись к ней после находки, "
        "чтобы завершить поручение и получить награду.\n\n"
        "После этого можешь свободно исследовать мир, искать припасы и встречать других персонажей. "
        "Основной сюжет не ограничивает твой путь.\n\n"
        + tile_text(x, y, flags),
        reply_markup=tile_keyboard(x, y, flags),
    )


async def _run_fight_unlocked(uid, message):
    p = get_player(uid)

    if not p:
        await visual_answer(
            message,
            "Сначала выбери героя через /start",
            heroes_keyboard()
        )
        return

    state = get_battle_session(uid)

    if state is None:
        if p["tower_cleared"]:
            await visual_answer(message, "👑 Этот путь уже пройден. Все 10 испытаний позади.", main_keyboard())
            return
        state = start_battle(p, p["floor"])
        save_battle_session(uid, state)

    state = ensure_battle_id(state)
    save_battle_session(uid, state)

    await visual_answer(
        message,
        format_battle_status(p, state, p["floor"], continuation=False),
        battle_keyboard()
    )


async def run_fight(uid, message):
    """Serialize battle creation/resume with every other combat operation."""
    lock = battle_locks.setdefault(uid, asyncio.Lock())
    async with lock:
        await _run_fight_unlocked(uid, message)


async def _process_battle_action_unlocked(uid, message, action, request_id):
    result = await execute_battle_action(uid, action, request_id=request_id)
    if not result["ok"]:
        errors = {
            "invalid_action": "❌ Неизвестное действие.",
            "player_not_found": "Сначала выбери героя через /start.",
            "tower_completed": "👑 Этот путь уже пройден. Все 10 испытаний позади.",
            "skill_on_cooldown": "⏳ Навык ещё перезаряжается.",
            "no_potions": "❌ Зелий здоровья нет в рюкзаке. Купи его в /shop.",
            "hp_full": "❤️ HP уже полностью восстановлено.",
            "duplicate_in_progress": "⏳ Предыдущий запрос ещё обрабатывается. Подожди немного.",
            "idempotency_unavailable": "⚠️ Не удалось проверить повтор действия. Попробуй позже.",
            "idempotency_store_failed": "⚠️ Не удалось подтвердить результат действия. Повтори тот же запрос позже.",
            "action_failed": "⚠️ Действие завершилось внутренней ошибкой. Проверь состояние боя перед новым ходом.",
        }
        await message.answer(errors.get(result["error"], "Не удалось выполнить действие."))
        return

    outcome = result["outcome"]
    state = result.get("state")
    if outcome == "escaped":
        if result.get("winter_boss"):
            progress = await asyncio.to_thread(get_story_progress, uid)
            await visual_answer(
                message,
                "🏃 Ты отступил от Сердца зимы. Существо снова скрывается за ледяной завесой. "
                "Подготовься и вернись в ледяной зал — вызов можно принять повторно.",
                tile_keyboard(1, -8, list(progress["flags"])),
            )
        else:
            await visual_answer(message, "🏃 Побег из боя.", main_keyboard())
        return

    if outcome == "victory":
        if result.get("winter_boss"):
            progress = await asyncio.to_thread(get_story_progress, uid)
            flags = list(progress["flags"])
            reward_lines = [
                f"+{result.get('xp_reward', 0)} XP",
                f"+{result.get('reward', 0)} кредитов",
            ]
            if result.get("material"):
                reward_lines.append(ITEMS[result["material"]]["name"])
            for item in result.get("reward_items", []):
                reward_lines.append(item["name"] + (f" ×{item['quantity']}" if item["quantity"] > 1 else ""))
            await visual_answer(
                message,
                "💠 СЕРДЦЕ ЗИМЫ ПОВЕРЖЕНО!\n\n"
                "Первородный холод рассыпается на тысячи искр. Ледяная буря стихает, а маяк передаёт последний сигнал через забытые земли. "
                "Но за ледяной завесой пробуждается нечто, что услышало твоё имя.\n\n"
                "Награда: " + " · ".join(reward_lines) +
                "\n\nВернись к зимнему святилищу и заверши четырнадцатую главу.",
                tile_keyboard(1, -8, flags),
            )
            return
        await visual_answer(message, format_battle_victory(result, MAX_FLOOR), main_keyboard())
        if not result.get("world_encounter"):
            story_state = await asyncio.to_thread(get_story_progress, uid)
            story_flags = list(story_state["flags"])
            if story_state["scene"] == 3 and "story_battle_won" not in story_flags:
                story_flags.append("story_battle_won")
                await asyncio.to_thread(set_story_progress, uid, 4, story_flags, True)
                await send_story_scene(message, 4, story_flags)
        return

    if outcome == "defeat":
        if result.get("winter_boss"):
            progress = await asyncio.to_thread(get_story_progress, uid)
            await visual_answer(
                message,
                "❄️ СЕРДЦЕ ЗИМЫ ОСТАЛОСЬ НЕПОБЕЖДЁННЫМ. Герой пал, но печать удержала Первородный холод. "
                "После восстановления вернись в ледяной зал и попробуй снова.",
                tile_keyboard(1, -8, list(progress["flags"])),
            )
        else:
            await visual_answer(message, format_battle_defeat(result), main_keyboard())
        return

    player = await asyncio.to_thread(get_player, uid)
    await visual_answer(
        message,
        format_battle_status(player, state, player["floor"], continuation=True),
        battle_keyboard()
    )


async def process_battle_action(uid, message, action, request_id=None):
    if request_id is None:
        request_id = f"message:{message.chat.id}:{message.message_id}"
    await _process_battle_action_unlocked(uid, message, action, request_id)


@dp.callback_query(lambda c: c.data and c.data.startswith("battle_"))
async def battle_action_callback(callback: CallbackQuery):
    action = callback.data.replace("battle_", "", 1)
    if action not in {"attack", "skill", "defend", "potion", "escape"}:
        await callback.answer("Действие недоступно", show_alert=True)
        return
    # Stop Telegram's loading indicator before performing database/message work.
    await callback.answer()
    await process_battle_action(
        callback.from_user.id, callback.message, action,
        request_id=f"callback:{callback.id}",
    )

@dp.callback_query(lambda c: c.data == "open_forge")
async def backpack_forge_callback(callback: CallbackQuery):
    await callback.answer()
    text, keyboard = _forge_view(callback.from_user.id)
    await callback.message.answer(text, reply_markup=keyboard)


@dp.callback_query(lambda c: c.data == "open_equipment")
async def backpack_equipment_callback(callback: CallbackQuery):
    await callback.answer()
    items = get_inventory(callback.from_user.id)
    equipped = get_equipment(callback.from_user.id)
    await visual_answer(
        callback.message,
        equipment_text(items, equipped),
        equipment_keyboard(items),
    )


@dp.callback_query(lambda c: c.data == "equipment_menu")
async def equipment_menu_callback(callback: CallbackQuery):
    # This callback is emitted by equipment_keyboard; without a handler the
    # "back to menu" inline button appears to do nothing.
    await callback.answer()
    await callback.message.answer("📖 Хроники Бездны", reply_markup=main_keyboard())

async def process_equipment_action(uid, message, text):
    items = get_inventory(uid)
    item_map = {
        "⚙️ ⚔️ Железный меч": "iron_sword",
        "⚙️ 🛡 Стальная броня": "steel_armor"
    }

    if text in item_map:
        item = item_map[text]
        if equip_item(uid, item):
            equipped = get_equipment(uid)
            await visual_answer(
                message,
                equipment_text(items, equipped),
                equipment_keyboard(items)
            )
        else:
            await message.answer(
                "❌ Этого предмета пока нет в рюкзаке.",
                reply_markup=equipment_keyboard(items)
            )
        return

    if text == "❌ Снять экипировку":
        unequip_item(uid)
        await visual_answer(
            message,
            equipment_text(items, ""),
            equipment_keyboard(items)
        )
        return

    if text == "🔙 В главное меню":
        await visual_answer(message, "📖 Хроники Бездны", main_keyboard())


@dp.callback_query(lambda c: c.data and c.data.startswith("equip_"))
async def equip_action(callback: CallbackQuery):
    uid = callback.from_user.id
    item = callback.data.replace("equip_", "", 1)

    if item == "menu":
        await callback.answer()
        await callback.message.answer("📖 Хроники Бездны", reply_markup=main_keyboard())
        return

    # Acknowledge the tap immediately; database and image delivery can take longer.
    await callback.answer()
    if equip_item(uid, item):
        items = get_inventory(uid)
        equipped = get_equipment(uid)
        await visual_answer(
            callback.message,
            equipment_text(items, equipped),
            equipment_keyboard(items)
        )
    else:
        await callback.message.answer("❌ Предмет недоступен. Проверь рюкзак через /inventory.")


@dp.callback_query(lambda c: c.data == "unequip")
async def unequip_action(callback: CallbackQuery):
    uid = callback.from_user.id
    await callback.answer()
    unequip_item(uid)
    items = get_inventory(uid)

    await visual_answer(
        callback.message,
        equipment_text(items, ""),
        equipment_keyboard(items)
    )




def _alpha_user_label(user):
    if user.username:
        return "@" + user.username
    return user.full_name or str(user.id)


@dp.message(Command("alpha_setup"))
async def alpha_setup_command(message: Message):
    """Bind this exact group after a human administrator runs the command."""
    if message.chat.type not in {"group", "supergroup"}:
        await message.answer("Эту команду нужно выполнить внутри темы 💬 Общение группы NEXUS — ALPHA TEST.")
        return
    if not message.message_thread_id:
        await message.answer("Открой тему 💬 Общение и выполни /alpha_setup прямо внутри неё. Модерация будет действовать только в этой теме.")
        return
    try:
        actor = await bot.get_chat_member(message.chat.id, message.from_user.id)
        bot_member = await bot.get_chat_member(message.chat.id, (await bot.get_me()).id)
    except Exception:
        logger.exception("Could not verify alpha group administrator permissions")
        await message.answer("Не удалось проверить права. Убедись, что бот добавлен в группу администратором.")
        return
    if actor.status not in {"creator", "administrator"}:
        await message.answer("⛔ Настроить альфа-модерацию может только администратор группы.")
        return
    if bot_member.status != "administrator" or not getattr(bot_member, "can_delete_messages", False) or not getattr(bot_member, "can_restrict_members", False):
        await message.answer("⛔ Боту нужны права администратора: удаление сообщений и блокировка участников.")
        return
    configure_alpha_group(message.chat.id, message.from_user.id, message.message_thread_id)
    await message.answer(
        "✅ Модерация NEXUS — ALPHA TEST подключена к теме 💬 Общение.\n"
        "Бот проверяет текст и подписи к медиа только в этой теме. Остальные темы не модерируются. Администраторы не модерируются автоматически.\n\n"
        "Лестница санкций: 1) предупреждение; 2) мут на 1 час; "
        "3) блокировка на 24 часа; 4) бессрочная блокировка.\n"
        "Апелляция: открыть личный чат с ботом, нажать /start, затем отправить /alpha_appeal и объяснить ситуацию.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="🤖 Открыть @NeoTowerGameBot", url="https://t.me/NeoTowerGameBot")
        ]]),
    )


@dp.message(Command("alpha_reset"))
async def alpha_reset_command(message: Message):
    """Allow only the configured alpha-group owner to clear any member's sanctions."""
    if message.chat.type not in {"group", "supergroup"}:
        await message.answer("Команду /alpha_reset нужно выполнить в группе NEXUS — ALPHA TEST.")
        return
    if message.chat.id != get_alpha_group_id():
        await message.answer("⛔ Команда доступна только в группе NEXUS — ALPHA TEST.")
        return
    if not message.from_user or message.from_user.id != get_alpha_admin_id():
        await message.answer("⛔ Снимать предупреждения и санкции может только создатель, подключивший модерацию.")
        return

    target_id = None
    if message.reply_to_message and message.reply_to_message.from_user:
        target_id = message.reply_to_message.from_user.id
    else:
        raw_target = (message.text or "").partition(" ")[2].strip().split()[0:1]
        if raw_target and raw_target[0].isdigit():
            target_id = int(raw_target[0])

    if not target_id:
        await message.answer(
            "Укажи Telegram ID участника или ответь на его сообщение командой:\n"
            "/alpha_reset 123456789"
        )
        return
    if target_id == message.from_user.id:
        await message.answer("Эту команду нельзя использовать для сброса собственных санкций.")
        return

    chat_id = message.chat.id
    try:
        member = await bot.get_chat_member(chat_id, target_id)
        if member.status == "kicked":
            await bot.unban_chat_member(chat_id, target_id, only_if_banned=True)
        elif member.status == "restricted":
            await bot.restrict_chat_member(
                chat_id,
                target_id,
                permissions=ChatPermissions(
                    can_send_messages=True,
                    can_send_audios=True,
                    can_send_documents=True,
                    can_send_photos=True,
                    can_send_videos=True,
                    can_send_video_notes=True,
                    can_send_voice_notes=True,
                    can_send_polls=True,
                    can_send_other_messages=True,
                    can_add_web_page_previews=True,
                ),
            )
    except Exception:
        logger.exception("Could not remove alpha sanctions for user %s", target_id)
        await message.answer(
            "⚠️ Telegram не подтвердил снятие ограничений. История нарушений не сброшена."
        )
        return

    previous = get_alpha_member_state(chat_id, target_id)
    reset_alpha_member_state(chat_id, target_id)
    await message.answer(
        f"✅ Санкции участника с ID {target_id} сняты.\n"
        f"Предыдущих нарушений: {previous['strikes']}. Счётчик обнулён."
    )


@dp.message(Command("alpha_test"))
async def alpha_test_command(message: Message):
    """Let the configured group owner test the text filter without deleting or sanctioning anyone."""
    if message.chat.type not in {"group", "supergroup"}:
        await message.answer("Команду /alpha_test нужно выполнить в теме 💬 Общение альфа-группы.")
        return
    if message.chat.id != get_alpha_group_id() or message.message_thread_id != get_alpha_topic_id():
        await message.answer("⛔ Тест доступен только в настроенной теме 💬 Общение.")
        return
    if not message.from_user or message.from_user.id != get_alpha_admin_id():
        await message.answer("⛔ Запустить проверку может только администратор, подключивший модерацию.")
        return
    sample = (message.text or "").partition(" ")[2].strip()
    if not sample:
        sample = "Давайте обсудим политическую ситуацию"
    reason = inspect_feedback_text(sample)
    if reason:
        await message.answer(
            "✅ ТЕСТ ПРОЙДЕН\n"
            f"Фильтр распознал нарушение: {reason}.\n"
            "Это только проверка: сообщение не удалено, предупреждение и санкции не начислены."
        )
    else:
        await message.answer(
            "⚠️ Фильтр не распознал нарушение в этом тексте.\n"
            "Это только проверка: никаких санкций не применялось. "
            "Можно проверить другой текст командой /alpha_test текст."
        )


@dp.message(Command("alpha_test_sanctions"))
async def alpha_test_sanctions_command(message: Message):
    """Simulate the four moderation levels without changing counters or restricting anyone."""
    if message.chat.type not in {"group", "supergroup"}:
        await message.answer("Команду /alpha_test_sanctions нужно выполнить в теме 💬 Общение альфа-группы.")
        return
    if message.chat.id != get_alpha_group_id() or message.message_thread_id != get_alpha_topic_id():
        await message.answer("⛔ Тест доступен только в настроенной теме 💬 Общение.")
        return
    if not message.from_user or message.from_user.id != get_alpha_admin_id():
        await message.answer("⛔ Запустить проверку может только администратор, подключивший модерацию.")
        return

    sample = "Давайте обсудим политическую ситуацию"
    reason = inspect_feedback_text(sample)
    if not reason:
        await message.answer(
            "⚠️ ТЕСТ ОСТАНОВЛЕН: фильтр не распознал контрольную фразу. "
            "Санкции не проверялись, данные не изменялись."
        )
        return

    await message.answer(
        "🧪 СИМУЛЯЦИЯ ЛЕСТНИЦЫ САНКЦИЙ\n\n"
        f"Контрольная фраза распознана: {reason}\n\n"
        "1️⃣ Первое нарушение — предупреждение.\n"
        "2️⃣ Второе нарушение — мут на 1 час.\n"
        "3️⃣ Третье нарушение — блокировка на 24 часа.\n"
        "4️⃣ Четвёртое нарушение — бессрочная блокировка.\n\n"
        "✅ Сценарий санкций описан и контрольная фраза распознана.\n"
        "🔒 Это безопасная симуляция: сообщения не удалялись, "
        "счётчики нарушений и база данных не изменялись, "
        "никого не ограничивали и не блокировали.\n"
        "⚠️ Реальное применение санкций на обычном участнике этой командой не проверяется."
    )


@dp.message(Command("alpha_appeal"))
async def alpha_appeal_command(message: Message):
    if message.chat.type != "private":
        await message.answer("Апелляцию нужно отправить боту в личные сообщения: открой @NeoTowerGameBot и нажми /start.")
        return
    chat_id = get_alpha_group_id()
    if not chat_id:
        await message.answer("Система модерации альфа-группы ещё не настроена.")
        return
    state = get_alpha_member_state(chat_id, message.from_user.id)
    if not state["is_banned"]:
        await message.answer("Сейчас у тебя нет активной блокировки в альфа-группе.")
        return
    appeal_text = (message.text or "").partition(" ")[2].strip()
    if len(appeal_text) < 5 or len(appeal_text) > 2000:
        await message.answer("Опиши, почему блокировку нужно пересмотреть. Формат: /alpha_appeal текст (от 5 до 2000 символов).")
        return
    appeal_id = create_alpha_appeal(chat_id, message.from_user.id, message.from_user.username or "", appeal_text)
    admin_id = get_alpha_admin_id()
    if admin_id:
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Разблокировать", callback_data=f"alpha_appeal_approve_{appeal_id}"),
            InlineKeyboardButton(text="❌ Отклонить", callback_data=f"alpha_appeal_reject_{appeal_id}"),
        ]])
        try:
            await bot.send_message(
                admin_id,
                f"⚖️ АПЕЛЛЯЦИЯ NEXUS №{appeal_id}\n"
                f"Участник: {_alpha_user_label(message.from_user)} · ID {message.from_user.id}\n"
                f"Нарушений: {state['strikes']}\n\n{appeal_text}",
                reply_markup=keyboard,
            )
        except Exception:
            logger.exception("Could not notify alpha group administrator about appeal")
    await message.answer("📨 Апелляция отправлена администратору. Решение придёт сюда в личные сообщения.")


@dp.callback_query(lambda c: c.data and c.data.startswith("alpha_appeal_"))
async def alpha_appeal_review_callback(callback: CallbackQuery):
    admin_id = get_alpha_admin_id()
    if not admin_id or callback.from_user.id != admin_id:
        await callback.answer("Только создатель альфа-группы может рассматривать апелляции.", show_alert=True)
        return
    parts = (callback.data or "").split("_")
    if len(parts) != 4 or parts[2] not in {"approve", "reject"} or not parts[3].isdigit():
        await callback.answer("Некорректная апелляция.", show_alert=True)
        return
    approved = parts[2] == "approve"
    appeal_id = int(parts[3])
    appeal = get_alpha_appeal(appeal_id)
    if not appeal or appeal["status"] != "open":
        await callback.answer("Апелляция уже рассмотрена или не найдена.", show_alert=True)
        return
    if approved:
        try:
            await bot.unban_chat_member(
                int(appeal["chat_id"]), int(appeal["user_id"]), only_if_banned=True
            )
        except Exception:
            logger.exception("Could not unban alpha group member after approved appeal")
            await callback.answer(
                "Не удалось снять блокировку. Апелляция оставлена открытой; попробуй позже.",
                show_alert=True,
            )
            return
    result = resolve_alpha_appeal(appeal_id, approved)
    if not result:
        await callback.answer("Не удалось сохранить решение. Апелляция осталась доступной для повторной обработки.", show_alert=True)
        return
    if approved:
        reset_alpha_member_state(result["chat_id"], result["user_id"])
        notice = "✅ Твоя апелляция одобрена. Блокировка снята. Соблюдай правила сообщества."
    else:
        notice = "❌ Апелляция отклонена. Если считаешь решение ошибочным, обратись к администратору."
    try:
        await bot.send_message(result["user_id"], notice)
    except Exception:
        logger.warning("Could not notify alpha group member about appeal decision")
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("Решение сохранено.")

@dp.message(lambda m: m.chat.type in {"group", "supergroup"})
async def alpha_group_moderation_handler(message: Message):
    """Moderate the configured topic once; count a strike only after Telegram accepts the action."""
    configured_chat_id = get_alpha_group_id()
    if not configured_chat_id or message.chat.id != configured_chat_id:
        return
    configured_topic_id = get_alpha_topic_id()
    if not configured_topic_id or message.message_thread_id != configured_topic_id:
        return
    if not message.from_user or message.from_user.is_bot:
        return
    content = (message.text or message.caption or "").strip()
    if not content or content.startswith("/"):
        return
    try:
        member = await bot.get_chat_member(message.chat.id, message.from_user.id)
    except Exception:
        logger.exception("Could not verify alpha group member status; moderation skipped safely")
        return
    if member.status in {"creator", "administrator"}:
        return
    reason = inspect_feedback_text(content)
    if not reason:
        return

    lock = alpha_moderation_locks.setdefault((message.chat.id, message.from_user.id), asyncio.Lock())
    async with lock:
        # Persistent unique key prevents Telegram webhook retries from applying the same
        # violating message more than once, including across service restarts.
        if not claim_alpha_message(message.chat.id, message.message_id):
            return
    
        state = get_alpha_member_state(message.chat.id, message.from_user.id)
        next_strike = int(state["strikes"]) + 1
        now = int(time.time())
        action = "warning" if next_strike == 1 else "mute" if next_strike == 2 else "ban_24h" if next_strike == 3 else "ban_permanent"
        muted_until = now + 3600 if action == "mute" else 0
        banned_until = now + 86400 if action == "ban_24h" else 0
        try:
            # A failed delete or failed restriction/ban must not increment the strike counter.
            await message.delete()
            if action == "mute":
                await bot.restrict_chat_member(
                    message.chat.id, message.from_user.id,
                    permissions=ChatPermissions(
                        can_send_messages=False, can_send_audios=False, can_send_documents=False,
                        can_send_photos=False, can_send_videos=False, can_send_video_notes=False,
                        can_send_voice_notes=False, can_send_polls=False,
                        can_send_other_messages=False, can_add_web_page_previews=False,
                    ),
                    until_date=muted_until,
                )
            elif action == "ban_24h":
                await bot.ban_chat_member(message.chat.id, message.from_user.id, until_date=banned_until)
            elif action == "ban_permanent":
                await bot.ban_chat_member(message.chat.id, message.from_user.id)
    
            result = record_alpha_violation(message.chat.id, message.from_user.id)
        except Exception:
            logger.exception("Alpha moderation action failed; strike was not recorded")
            release_alpha_message(message.chat.id, message.message_id)
            try:
                await bot.send_message(
                    message.chat.id,
                    "⚠️ Не удалось полностью применить меру модерации. Нарушение не засчитано; администратор уведомлён.",
                    message_thread_id=message.message_thread_id,
                )
            except Exception:
                logger.exception("Could not report alpha moderation failure")
            return
    
        label = _alpha_user_label(message.from_user)
        if result["action"] == "warning":
            notice = f"⚠️ {label}, предупреждение 1/4. {reason}. Повторные нарушения приведут к ограничению доступа."
        elif result["action"] == "mute":
            notice = f"⛔ {label}, повторное нарушение. Доступ к сообщениям ограничен на 1 час. Причина: {reason}."
        elif result["action"] == "ban_24h":
            notice = f"🚫 {label} заблокирован на 24 часа после третьего нарушения. Причина: {reason}."
        else:
            notice = f"🚫 {label} заблокирован бессрочно после повторных нарушений. Причина: {reason}."
    
        try:
            await bot.send_message(message.chat.id, notice, message_thread_id=message.message_thread_id)
        except Exception:
            logger.exception("Could not post alpha group moderation notice")
        if result["action"] in {"ban_24h", "ban_permanent"}:
            try:
                await bot.send_message(
                    message.from_user.id,
                    "🚫 Ты заблокирован в NEXUS — ALPHA TEST.\n"
                    f"Причина: {reason}\n\n"
                    "Чтобы обжаловать решение, открой @NeoTowerGameBot, нажми /start, "
                    "затем отправь /alpha_appeal и опиши ситуацию.",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                        InlineKeyboardButton(text="📩 Написать администратору", url="https://t.me/NeoTowerGameBot")
                    ]]),
                )
            except Exception:
                logger.info("Alpha group member has not started the bot; appeal instructions were posted in group")


@dp.message()
async def menu(message: Message):
    if not message.text:
        return
    p = get_player(message.from_user.id)

    if message.text in {"📖 СЮЖЕТ", "📖 Сюжет"}:
        await story_command(message)
    elif message.text in {"🧭 МИР", "🧭 Мир"}:
        await explore_command(message)
    elif message.text in {"🏰 БАШНЯ", "🏰 Башня"}:
        await tower_command(message)
    elif message.text in {"🛒 ТОРГОВЛЯ", "🛒 Лавка"}:
        await shop_command(message)
    elif message.text in {"🎒 ИНВЕНТАРЬ", "🎒 Рюкзак"}:
        await backpack_command(message)
    elif message.text in {"🧙 ПЕРСОНАЖ", "🧙 Герой"}:
        await profile_command(message)
    elif message.text in {"📜 ЗАДАНИЯ", "📜 Задания"}:
        await quests_command(message)
    elif message.text in {"⚔️ БОЙ", "⚔️ Бой"}:
        await run_fight(message.from_user.id, message)

    elif message.text in {"⚔️ АТАКА", "⚔️ Атаковать"}:
        await process_battle_action(message.from_user.id, message, "attack")

    elif message.text in {"✨ НАВЫК", "✨ Навык"}:
        await process_battle_action(message.from_user.id, message, "skill")

    elif message.text in {"🛡 ЗАЩИТА", "🛡 Защита"}:
        await process_battle_action(message.from_user.id, message, "defend")

    elif message.text in {"💊 ЗЕЛЬЕ", "💊 Зелье"}:
        await process_battle_action(message.from_user.id, message, "potion")

    elif message.text in {"🏃 ПОБЕГ", "🏃 Отступить"}:
        await process_battle_action(message.from_user.id, message, "escape")

    elif message.text.startswith("⚙️ "):
        await process_equipment_action(message.from_user.id, message, message.text)

    elif message.text == "❌ Снять экипировку":
        await process_equipment_action(message.from_user.id, message, message.text)

    elif message.text == "🔙 В главное меню":
        await process_equipment_action(message.from_user.id, message, message.text)

    elif message.text == "🎒 РЮКЗАК":
        items = get_inventory(message.from_user.id)
        await visual_answer(
            message,
            inventory_text(items),
            _backpack_keyboard(items) or main_keyboard()
        )

    elif message.text == "🧙 ГЕРОЙ":
        if p:
            await visual_answer(
                message,
                f"🧙 ГЕРОЙ\n\n"
                f"❤️ HP: {p['hp']}\n"
                f"⚔️ Урон: {p['damage']}\n"
                f"🛡 Броня: {p['armor']}\n"
                f"🏰 Этаж: {p['floor']}\n"
                f"⭐ XP: {p['xp']}\n"
                f"💰 Кредиты: {p['credits']}",
                main_keyboard()
            )
        else:
            await visual_answer(
                message,
                "Сначала выбери героя через /start",
                heroes_keyboard()
            )

    elif message.text == "🛡 СНАРЯЖЕНИЕ":
        if p:
            items = get_inventory(message.from_user.id)
            equipped = get_equipment(message.from_user.id)
            await visual_answer(
                message,
                equipment_text(items, equipped),
                equipment_keyboard(items)
            )
        else:
            await visual_answer(
                message,
                "Сначала выбери героя через /start",
                heroes_keyboard()
            )

    elif message.text == "🏰 БАШНЯ":
        await visual_answer(
            message,
            f"🏰 БАШНЯ\n\n"
            f"Текущий этаж: {p['floor'] if p else 1}\n"            "Победи врага, чтобы подняться выше.",
            main_keyboard()
        )

    elif message.text == "🛒 МАГАЗИН":
        await visual_answer(
            message,
            "🛒 МАГАЗИН\n\n"
            "🛡 Стальная броня — 500 кредитов\n"
            "💊 Зелье здоровья — 100 кредитов\n\n"
            "Купить: /buy steel_armor или /buy health_potion.\n"
            "Продать: /sell steel_armor или /sell health_potion.",
            main_keyboard()
        )
    elif message.text == "🏆 РЕЙТИНГ":
        await visual_answer(
            message,
            "🏆 РЕЙТИНГ\n\n"
            + ("\n".join(f"{i}. {row['name']} — этаж {row['floor']} • ур. {row['level']} • XP {row['xp']}" for i, row in enumerate(top_players(10), 1)) or "Пока нет игроков."),
            main_keyboard()
        )


def main():
    web.run_app(
        create_app(),
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "10000")),
    )


if __name__ == "__main__":
    main()