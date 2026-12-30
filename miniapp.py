"""Authenticated Telegram Mini App API with server-side initData validation."""
import hashlib
import hmac
import json
import asyncio
import time
import os
import logging
import io
import base64
import warnings
from datetime import datetime, timezone
from collections import Counter, deque
from pathlib import Path
from PIL import Image, ImageOps, UnidentifiedImageError
from urllib.parse import parse_qsl

from aiohttp import web
from aiogram import Bot
from aiogram.types import BufferedInputFile

from database import get_battle_session, get_daily_claim, get_equipment, get_inventory, get_player, get_story_progress, move_world_position, equip_item, unequip_item, use_health_potion, buy_item, sell_item, add_feedback, get_feedback_moderation, add_feedback_violation, add_feedback_appeal, add_player_avatar, list_player_avatars, get_player_avatar_image, select_player_avatar, delete_pending_player_avatar, review_player_avatar, remove_player_avatar, create_promo_code, list_promo_codes, delete_promo_code, redeem_promo_code, consume_shared_rate_limit
from feedback_moderation import inspect_feedback_text
from combat_service import execute_battle_action
from inventory import ITEMS
from shop_catalog import SHOP_PRICES, serialize_shop_catalog
from world import generate_tile, position_from_flags, coordinate_event, coordinate_event_was_seen, COORDINATE_EVENTS, COORDINATE_EVENT_CHOICES, region_catalog, region_for_coordinates, region_is_unlocked, REGIONAL_BOSS_ENCOUNTERS, REGIONAL_COMBAT_ENCOUNTERS, regional_loot_tier, coordinate_search_reward, coordinate_chest
from story import story_keyboard, story_text, story_image_url
from story_service import choose_story
from world_service import perform_world_action
from winter_event import winter_event_active, winter_event_completion_grace_active
from winter_campaign import campaign_progress
from winter_merchant import serialize_winter_merchant
from new_year_event import new_year_event_active
from timezone_preferences import get_player_timezone
from quest_service import build_quest_log
from skill_service import build_skill_tree, learn_skill
from crafting_service import (build_crafting_catalog, build_upgrade_catalog, craft_item, upgrade_equipment, equipment_upgrade_levels)
from dialogue_service import dialogue_for_location, choose_dialogue
from guild_service import (guild_overview, create_guild, join_guild, leave_guild,
                           post_guild_message, contribute_to_guild, list_guilds, trade_offers, create_trade_offer, accept_trade,
                           coop_overview, start_coop_battle, join_coop_battle, attack_coop_battle,
                           upgrade_guild, manage_guild_member)
from guild_expedition_service import expedition_overview, expedition_action
from guild_war_service import war_overview, war_action
from pvp_service import create_duel_challenge, duel_action, duel_overview
from world_boss_service import world_boss_overview, world_boss_attack
from world_event_service import world_event_overview, world_event_contribute
from regional_world_service import get_regional_world_state, get_territory_control_effect
from party_service import party_overview, create_party, join_party, leave_party
from party_expedition_service import party_expedition_overview, party_expedition_action
from matchmaking_service import matchmaking_action
from friend_service import friends_overview, friend_action
from player_stats import record_player_activity, record_onboarding_event

WEBAPP_DIR = Path(__file__).resolve().parent / "webapp"
logger = logging.getLogger("neotower.feedback")
FEEDBACK_CATEGORIES = {"bug": "Баг", "problem": "Проблема", "idea": "Предложение", "other": "Другое"}
MAX_INIT_DATA_AGE_SECONDS = 600
MAX_FUTURE_AUTH_SKEW_SECONDS = 60

MAX_INIT_DATA_LENGTH = 8192

# Opt-in shared PostgreSQL/SQLite limiter. Disabled by default to avoid extra DB writes.
SHARED_RATE_LIMITER_ENABLED = os.getenv("SHARED_RATE_LIMITER_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}

# Per-process request throttling for authenticated Mini App traffic.
# Mutations are limited separately from read-only requests to preserve normal gameplay.
_RATE_LIMIT_BUCKETS = {}
_RATE_LIMIT_WINDOW_SECONDS = 60


def _rate_limit_identity(request):
    authorization = request.headers.get("Authorization", "")
    if authorization.startswith("tma "):
        try:
            user = validate_init_data(
                authorization[4:], request.app["miniapp_bot_token"]
            )
            return "user:" + str(user["id"])
        except InitDataError:
            pass
    return "ip:" + str(request.remote or "unknown")


@web.middleware
async def miniapp_rate_limit_middleware(request, handler):
    if not request.path.startswith("/api/v1/"):
        return await handler(request)

    identity = _rate_limit_identity(request)
    window = _RATE_LIMIT_WINDOW_SECONDS
    limit = 120 if request.method in {"GET", "HEAD"} else 40

    if request.path == "/api/v1/feedback" and request.method == "POST":
        window, limit = 600, 3
    elif request.path == "/api/v1/avatars" and request.method == "POST":
        window, limit = 600, 5

    if SHARED_RATE_LIMITER_ENABLED:
        # The database UPSERT is atomic across application instances. Keep the
        # local limiter as a continuity fallback if the database is temporarily
        # unavailable; log the failure so it is visible to operators.
        scope = f"{request.method}:{window}:{limit}"
        try:
            result = await asyncio.to_thread(
                consume_shared_rate_limit, identity, scope, window, limit
            )
        except Exception:
            logger.exception("Shared Mini App rate limiter failed; using local limiter")
        else:
            if not result["allowed"]:
                return web.json_response(
                    {"ok": False, "data": None, "error": {"code": "rate_limited"}},
                    status=429,
                    headers={"Retry-After": str(result["retry_after"])},
                )
            return await handler(request)

    key = (identity, window, limit)
    now = time.monotonic()
    bucket = _RATE_LIMIT_BUCKETS.setdefault(key, deque())
    cutoff = now - window
    while bucket and bucket[0] <= cutoff:
        bucket.popleft()

    if len(bucket) >= limit:
        retry_after = max(1, int(window - (now - bucket[0])))
        return web.json_response(
            {"ok": False, "data": None, "error": {"code": "rate_limited"}},
            status=429,
            headers={"Retry-After": str(retry_after)},
        )

    bucket.append(now)

    # Bound memory use if many one-off identities hit the API.
    if len(_RATE_LIMIT_BUCKETS) > 5000:
        stale_before = now - 600
        for bucket_key, entries in list(_RATE_LIMIT_BUCKETS.items()):
            while entries and entries[0] <= stale_before:
                entries.popleft()
            if not entries:
                _RATE_LIMIT_BUCKETS.pop(bucket_key, None)

    return await handler(request)


class InitDataError(ValueError):
    """Raised when Telegram Web App initData is missing, invalid, or expired."""


def validate_init_data(init_data, bot_token, now=None):
    """Validate Telegram initData using the official bot-token HMAC procedure.

    Returns the authenticated Telegram user object. The client-supplied user ID
    is never accepted separately from this validated payload.
    """
    if not isinstance(init_data, str) or not init_data or len(init_data) > MAX_INIT_DATA_LENGTH:
        raise InitDataError("invalid_init_data")

    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True, max_num_fields=50)
    except ValueError as exc:
        raise InitDataError("malformed_init_data") from exc

    values = {}
    for key, value in pairs:
        if key in values:
            raise InitDataError("duplicate_init_data_field")
        values[key] = value

    supplied_hash = values.pop("hash", None)
    if not supplied_hash or len(supplied_hash) != 64:
        raise InitDataError("missing_hash")

    data_check_string = "\n".join(f"{key}={values[key]}" for key in sorted(values))
    secret_key = hmac.new(
        b"WebAppData",
        bot_token.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    expected_hash = hmac.new(
        secret_key,
        data_check_string.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(expected_hash, supplied_hash.lower()):
        raise InitDataError("invalid_hash")

    try:
        auth_date = int(values["auth_date"])
        user = json.loads(values["user"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise InitDataError("missing_or_invalid_identity") from exc

    if not isinstance(user, dict):
        raise InitDataError("missing_or_invalid_identity")
    user_id = user.get("id")
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
        raise InitDataError("missing_or_invalid_identity")

    current_time = int(time.time() if now is None else now)
    if auth_date > current_time + MAX_FUTURE_AUTH_SKEW_SECONDS:
        raise InitDataError("auth_date_in_future")
    if current_time - auth_date > MAX_INIT_DATA_AGE_SECONDS:
        raise InitDataError("init_data_expired")

    return user


def _json_ok(data):
    return web.json_response({"ok": True, "data": data, "error": None})


def _json_error(code, status):
    return web.json_response(
        {"ok": False, "data": None, "error": {"code": code}},
        status=status,
    )


def _auth_user(request):
    authorization = request.headers.get("Authorization", "")
    if not authorization.startswith("tma "):
        raise InitDataError("missing_authorization")
    return validate_init_data(authorization[4:], request.app["miniapp_bot_token"])


async def _authenticated_player(request):
    try:
        telegram_user = _auth_user(request)
    except InitDataError as exc:
        return None, _json_error(str(exc), 401)

    player = await asyncio.to_thread(get_player, telegram_user["id"])
    if not player:
        return None, _json_error("player_not_found", 404)
    # Count authenticated Mini App usage alongside Telegram bot activity.
    # Activity tracking is best-effort and must never block gameplay.
    try:
        await asyncio.to_thread(record_player_activity, telegram_user["id"], "miniapp")
        await asyncio.to_thread(record_onboarding_event, telegram_user["id"], "miniapp_opened")
    except Exception:
        logger.exception("Could not record Mini App player activity")
    return (telegram_user, player), None


def _is_creator_account(user_id):
    """Match the creator identity configured for Telegram bot management commands."""
    creator_id = os.environ.get("CREATOR_TELEGRAM_ID", "").strip()
    if not creator_id:
        creator_id = os.environ.get("FEEDBACK_ADMIN_ID", "").strip()
    return bool(creator_id) and str(user_id) == creator_id


def serialize_player(player):
    try:
        progress = get_story_progress(int(player["id"])) if "id" in player.keys() else {"flags": []}
    except Exception:
        progress = {"flags": []}
    curse_until = max((int(flag.rsplit("_", 1)[-1]) for flag in progress.get("flags", [])
                       if isinstance(flag, str) and flag.startswith("world_curse_until_")
                       and flag.rsplit("_", 1)[-1].isdigit()), default=0)
    return {
        "curse_until": curse_until,
        "name": player["name"] or "Безымянный",
        "hero": player["hero"] or "unknown",
        "hp": int(player["hp"] or 0),
        "current_hp": int(player["current_hp"] if "current_hp" in player.keys() else player["hp"] or 0),
        "damage": int(player["damage"] or 0),
        "armor": int(player["armor"] or 0),
        "level": int(player["level"] or 1),
        "xp": int(player["xp"] or 0),
        "floor": int(player["floor"] or 1),
        "credits": int(player["credits"] or 0),
        "tower_cleared": bool(player["tower_cleared"]) if "tower_cleared" in player.keys() else False,
        **({"id": int(player["id"])} if "id" in player.keys() else {}),
    }


def serialize_inventory(items, equipment, upgrade_levels=None):
    upgrade_levels = upgrade_levels or {}
    equipped = {item for item in (equipment or "").split(",") if item in ITEMS}
    slot_types = {"weapon", "armor", "helmet", "shield", "gloves", "boots", "ring", "amulet", "artifact"}
    equipped_by_type = {ITEMS[item]["type"]: ITEMS[item] for item in equipped if ITEMS[item]["type"] in slot_types}
    counts = Counter(item for item in items if item in ITEMS)
    result = []
    for item_id, quantity in counts.items():
        item = ITEMS[item_id]
        slot_type = item.get("type")
        level = int(upgrade_levels.get(item_id, 0))
        current = equipped_by_type.get(slot_type)
        damage = item.get("damage")
        armor = item.get("armor")
        if damage is not None: damage += level * 3
        if armor is not None: armor += level * 3
        current_id = next((value for value in equipped if ITEMS[value]["type"] == slot_type), "")
        current_level = int(upgrade_levels.get(current_id, 0))
        current_damage = current.get("damage", 0) + current_level * 3 if current else 0
        current_armor = current.get("armor", 0) + current_level * 3 if current else 0
        result.append({
            "id": item_id, "name": item["name"], "type": slot_type, "quantity": quantity,
            "equipped": item_id in equipped, "damage": damage, "armor": armor, "heal": item.get("heal"),
            "rarity": item.get("rarity", "common"), "rarity_label": item.get("rarity_label", "ОБЫЧНЫЙ"),
            "crit_chance": item.get("crit_chance", 0), "lifesteal": item.get("lifesteal", 0),
            "dodge_chance": item.get("dodge_chance", 0),
            "upgrade_level": level, "upgrade_max_level": 3,
            "equipped_item_name": current["name"] if current else None,
            "damage_diff": (damage or 0) - current_damage if current and damage is not None else None,
            "armor_diff": (armor or 0) - current_armor if current and armor is not None else None,
        })
    return result
async def app_handler(request):
    response = web.FileResponse(WEBAPP_DIR / "index.html")
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' https://telegram.org; "
        "style-src 'self'; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "base-uri 'none'; frame-ancestors https://web.telegram.org https://*.telegram.org"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


async def me_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    telegram_user, player = authenticated
    is_founder = int(telegram_user.get("id", 0)) == 1684930534
    return _json_ok({
        "telegram": {
            "first_name": telegram_user.get("first_name", ""),
            "username": telegram_user.get("username", ""),
        },
        "player": serialize_player(player),
        "founder": {
            "is_founder": is_founder,
            "title": "СОЗДАТЕЛЬ NEXUS" if is_founder else None,
            "avatar_url": "/app/assets/founder-avatar.webp" if is_founder else None,
        },
        "promo_access": {"is_creator": _is_creator_account(telegram_user["id"])},
        "timezone": get_player_timezone(telegram_user["id"]),
    })


async def inventory_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    telegram_user, _player = authenticated
    user_id = telegram_user["id"]
    items, equipment, progress = await asyncio.gather(
        asyncio.to_thread(get_inventory, user_id),
        asyncio.to_thread(get_equipment, user_id),
        asyncio.to_thread(get_story_progress, user_id),
    )
    upgrades = equipment_upgrade_levels(progress["flags"])
    return _json_ok({"items": serialize_inventory(items, equipment, upgrades)})


async def inventory_use_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 1024:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or set(payload) != {"item"}:
        return _json_error("invalid_item_use", 400)
    item_id = payload.get("item")
    if item_id != "health_potion":
        return _json_error("item_not_usable", 400)
    telegram_user, _player = authenticated
    user_id = telegram_user["id"]
    # Potions from the backpack are only usable outside an active battle.
    if await asyncio.to_thread(get_battle_session, user_id):
        return _json_error("in_battle", 409)
    result = await asyncio.to_thread(use_health_potion, user_id, 30)
    if result.get("status") != "used":
        statuses = {"full_hp": 409, "no_potion": 409, "no_player": 404}
        return _json_error(result.get("status", "use_failed"), statuses.get(result.get("status"), 400))
    player = await asyncio.to_thread(get_player, telegram_user["id"])
    items, equipment, progress = await asyncio.gather(
        asyncio.to_thread(get_inventory, telegram_user["id"]),
        asyncio.to_thread(get_equipment, telegram_user["id"]),
        asyncio.to_thread(get_story_progress, telegram_user["id"]),
    )
    return _json_ok({
        "healed": result["healed"],
        "player": serialize_player(player),
        "items": serialize_inventory(items, equipment, equipment_upgrade_levels(progress["flags"])),
    })


async def world_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    telegram_user, _player = authenticated
    progress = await asyncio.to_thread(get_story_progress, telegram_user["id"])
    flags = [flag for flag in progress["flags"] if isinstance(flag, str)]
    x, y = position_from_flags(flags)
    tile = generate_tile(x, y)
    region_data = dict(tile["region"])
    region_data["world_state"] = await asyncio.to_thread(get_regional_world_state, region_data["id"])
    region_data["territory_control"] = await asyncio.to_thread(
        get_territory_control_effect,
        telegram_user["id"], region_data["id"]
    )
    searched = f"world_found_{x}_{y}" in flags
    chest_data = coordinate_chest(x, y)
    chest_pending = f"world_chest_pending_{x}_{y}" in flags
    chest_done = f"world_chest_done_{x}_{y}" in flags
    inventory = await asyncio.to_thread(get_inventory, telegram_user["id"])
    if chest_data:
        required_key = chest_data.get("required_key")
        chest_data = {
            **chest_data,
            "required_key_name": chest_data.get("required_key_name") or (ITEMS.get(required_key, {}).get("name") if required_key else None),
            "has_key": required_key is None or required_key in inventory,
        }
    discovery = None
    if searched:
        cache = coordinate_search_reward(x, y)
        bonus_prefix = f"world_cache_bonus_{x}_{y}_"
        bonus_flag = next((flag for flag in flags if flag.startswith(bonus_prefix)), None)
        if bonus_flag:
            stored_drop = bonus_flag[len(bonus_prefix):]
            try:
                bonus_id, stored_quantity = stored_drop.rsplit("_", 1)
                bonus_quantity = int(stored_quantity)
                if bonus_id not in ITEMS or not 1 <= bonus_quantity <= 99:
                    raise ValueError("invalid stored cache drop")
            except (TypeError, ValueError):
                bonus_id, bonus_quantity = cache["bonus_item"], cache["bonus_quantity"]
        else:
            bonus_id, bonus_quantity = cache["bonus_item"], cache["bonus_quantity"]
        bonus_name = ITEMS[bonus_id]["name"]
        discovery = {
            "container": cache["container"],
            "description": cache["container_description"],
            "image": cache["container_image"],
            "loot_tier": cache["loot_tier"],
            "loot_tier_label": cache["loot_tier_label"],
            "loot": [
                {"id": cache["material"], "name": ITEMS[cache["material"]]["name"],
                 "rarity": ITEMS[cache["material"]].get("rarity", "common"),
                 "rarity_label": ITEMS[cache["material"]].get("rarity_label", "ОБЫЧНЫЙ"),
                 "quantity": cache["material_quantity"]},
                {"id": bonus_id, "name": bonus_name,
                 "rarity": ITEMS[bonus_id].get("rarity", "common"),
                 "rarity_label": ITEMS[bonus_id].get("rarity_label", "ОБЫЧНЫЙ"),
                 "quantity": bonus_quantity},
            ],
        }
    pending_prefix = f"world_pending_{x}_{y}_"
    pending_flag = next((flag for flag in flags if flag.startswith(pending_prefix)), None)
    pending_event = None
    if pending_flag:
        try:
            event_index = int(pending_flag[len(pending_prefix):].split("_", 1)[0])
            event = COORDINATE_EVENTS[event_index]
            region = tile["region"]
            boss = REGIONAL_COMBAT_ENCOUNTERS.get(event_index)
            pending_event = {"message": event[0], "choice_label": event[1],
                             "region_name": region["name"],
                             "loot_tier": boss.get("loot_tier") if boss else regional_loot_tier(x, y)["id"],
                             "enemy_name": boss.get("name") if boss else None,
                             "choices": [{"id": item[0], "label": item[1]} for item in COORDINATE_EVENT_CHOICES.get(event_index, [])]}
        except (ValueError, IndexError):
            pending_event = None
    npcs = [
        {
            "id": npc_id, "name": name, "icon": icon,
            "portrait": f"/app/assets/game_assets/npc/{npc_id}.svg",
            "status": "completed" if done_flag in flags else ("active" if started_flag in flags else "available"),
            "kind": "quest",
        }
        for (npc_x, npc_y), npc_id, name, icon, started_flag, done_flag in [
            ((0, 0), "marta", "Марта", "🧓", "quest_archive_started", "quest_archive_done"),
            ((1, 0), "scout", "Следопыт Рен", "🧭", "quest_scout_started", "quest_scout_done"),
            ((0, -1), "keeper", "Смотритель Эдрик", "🪦", "quest_keeper_started", "quest_keeper_done"),
            ((-1, 0), "mire", "Искательница Иара", "🕯", "quest_mire_started", "quest_mire_done"),
            ((2, 0), "cartographer", "Картограф Севир", "🔭", "quest_observatory_started", "quest_observatory_done"),
        ]
        if (x, y) == (npc_x, npc_y)
    ]
    dialogue = dialogue_for_location(x, y, flags)
    if dialogue:
        npcs.append({"id": dialogue["id"], "name": dialogue["name"], "icon": "💬",
                     "portrait": f"/app/assets/game_assets/npc/{dialogue['id']}.svg",
                     "kind": "dialogue", "choices": dialogue["choices"],
                     "relationship": dialogue.get("relationship", {"score": 0, "label": "Незнакомец"})})
    return _json_ok({
        "position": {"x": x, "y": y},
        "region": region_data,
        "regions": region_catalog(flags, x, y),
        "location": {
            "id": tile["key"],
            "name": tile["name"],
            "icon": tile["icon"],
            "description": tile["description"],
            "landmark": tile["landmark"],
        },
        "winter_event_active": winter_event_active(),
        "winter_event_completion_grace": winter_event_completion_grace_active(),
        "abyss_echoes": ({
            "unlocked": "winter_final_boss_done" in flags and "winter_campaign_done_14" in flags,
            "started": "abyss_echoes_started" in flags,
            "done": "abyss_echoes_chapter_1_done" in flags,
            "at_heart": (x, y) == (1, -8),
            "at_rift": (x, y) == (2, -8),
            "rift_found": "world_found_2_-8" in flags,
            "choice": next((flag.split(":", 1)[1] for flag in flags if flag.startswith("abyss_echoes_choice:")), None),
            "choices": ([
                {"id": "listen", "label": "Прислушаться к голосу"},
                {"id": "seal", "label": "Укрепить печать разлома"},
            ] if "abyss_echoes_started" in flags and "world_found_2_-8" in flags
                and not any(flag.startswith("abyss_echoes_choice:") for flag in flags) else []),
        } if "winter_final_boss_done" in flags and "winter_campaign_done_14" in flags else None),
        "last_bearer": ({
            "unlocked": "abyss_echoes_chapter_1_done" in flags,
            "started": "last_bearer_started" in flags,
            "done": "last_bearer_chapter_done" in flags,
            "at_heart": (x, y) == (1, -8),
            "at_rendezvous": (x, y) == (3, -8),
            "location_found": "world_found_3_-8" in flags,
            "choice": next((flag.split(":", 1)[1] for flag in flags if flag.startswith("last_bearer_choice:")), None),
            "choices": ([
                {"id": "tower", "label": "Спросить о Второй Башне"},
                {"id": "exit", "label": "Спросить, кто сумел выйти"},
            ] if "last_bearer_started" in flags and "world_found_3_-8" in flags
                and not any(flag.startswith("last_bearer_choice:") for flag in flags) else []),
        } if "abyss_echoes_chapter_1_done" in flags else None),
        "winter_campaign": campaign_progress(flags) if "winter_quest_done" in flags else None,
        "winter_merchant": (serialize_winter_merchant(inventory)
                            if (x, y) == (0, -2) and "winter_sanctuary_done" in flags
                            and (winter_event_active() or winter_event_completion_grace_active()) else None),
        "new_year_event": ({
            "active": new_year_event_active(timezone_name=get_player_timezone(telegram_user['id'])),
            "claimed": "new_year_midnight_claimed" in flags,
        } if (x, y) == (0, -2) else None),
        "winter_sanctuary": ({
            "active": winter_event_active(),
            "completion_grace": winter_event_completion_grace_active(),
            "pending": "winter_sanctuary_pending" in flags,
            "done": "winter_sanctuary_done" in flags,
            "message": "Ледяные колонны уходят в темноту. В центре зала стоит древний маяк, погасший ещё до падения Эйдраса. Под его основанием мерцает алтарь, покрытый рунами. Выбери, к чему прикоснуться.",
            "choices": [
                {"id": "light_beacon", "label": "🔥 Зажечь древний маяк"},
                {"id": "touch_altar", "label": "💠 Коснуться ледяного алтаря"},
            ] if "winter_sanctuary_pending" in flags else [],
            "quest": {
                "started": "winter_quest_started" in flags,
                "done": "winter_quest_done" in flags,
                "north_signal": "world_found_0_-4" in flags,
                "trail_signal": "world_found_1_-4" in flags,
                "ready": "world_found_0_-4" in flags and "world_found_1_-4" in flags,
            },
            "campaign": campaign_progress(flags) if "winter_quest_done" in flags else None,
        } if (x, y) == (0, -2) else None),
        "searched": searched,
        "chest": ({**chest_data, "pending": chest_pending, "done": chest_done} if chest_data else None),
        "discovery": discovery,
        "event_pending": pending_event,
        "marta_available": (x, y) == (0, 0),
        "marta_quest": "completed" if "quest_archive_done" in flags else ("active" if "quest_archive_started" in flags else "available"),
        "npcs": npcs
    })


async def move_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 1024:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or set(payload) != {"direction", "x", "y"}:
        return _json_error("invalid_move", 400)

    direction = payload.get("direction")
    x, y = payload.get("x"), payload.get("y")
    if direction not in {"north", "south", "east", "west"}:
        return _json_error("invalid_direction", 400)
    if any(isinstance(value, bool) or not isinstance(value, int) for value in (x, y)):
        return _json_error("invalid_coordinates", 400)

    telegram_user, _player = authenticated
    progress = await asyncio.to_thread(get_story_progress, telegram_user["id"])
    flags = [flag for flag in progress["flags"] if isinstance(flag, str)]
    delta = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}[direction]
    target_x, target_y = x + delta[0], y + delta[1]
    current_region = region_for_coordinates(x, y)["id"]
    target_region = region_for_coordinates(target_x, target_y)["id"]
    if not region_is_unlocked(target_region, flags, current_region=current_region):
        return _json_error("region_locked", 409)
    position = await asyncio.to_thread(
        move_world_position, telegram_user["id"], x, y, direction
    )
    if position is None:
        return _json_error("stale_position_or_move_rejected", 409)

    tile = generate_tile(position["x"], position["y"])
    region_data = dict(tile["region"])
    region_data["world_state"] = get_regional_world_state(region_data["id"])
    region_data["territory_control"] = await asyncio.to_thread(
        get_territory_control_effect,
        telegram_user["id"], region_data["id"]
    )
    progress = await asyncio.to_thread(get_story_progress, telegram_user["id"])
    flags = [flag for flag in progress["flags"] if isinstance(flag, str)]
    return _json_ok({
        "position": position,
        "region": region_data,
        "regions": region_catalog(flags, position["x"], position["y"]),
        "location": {
            "id": tile["key"],
            "name": tile["name"],
            "icon": tile["icon"],
            "description": tile["description"],
            "landmark": tile["landmark"],
        },
    })


async def world_action_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 1024:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or set(payload) not in ({"action"}, {"action", "choice"}):
        return _json_error("invalid_world_action", 400)
    action = payload.get("action")
    choice = payload.get("choice")
    if not isinstance(action, str) or (choice is not None and not isinstance(choice, str)):
        return _json_error("invalid_world_action", 400)
    quest_actions = {"marta", "scout", "keeper", "mire", "cartographer"}
    if "choice" in payload and action not in ({"resolve_event", "winter_resolve", "dialogue", "echo_investigate", "bearer_meet", "winter_trade"} | quest_actions):
        return _json_error("invalid_world_action", 400)
    telegram_user, _player = authenticated
    if action == "dialogue":
        if not isinstance(choice, str) or ":" not in choice:
            return _json_error("invalid_dialogue_choice", 400)
        npc_id, topic_id = choice.split(":", 1)
        result = await asyncio.to_thread(choose_dialogue, telegram_user["id"], npc_id, topic_id)
    else:
        result = await perform_world_action(telegram_user["id"], action, choice=choice)
    if not result["ok"]:
        statuses = {"missing_chest_key": 409, "event_unavailable": 409, "event_already_rewarded": 409,
                    "winter_event_inactive": 409, "winter_sanctuary_not_here": 409,
                    "winter_merchant_unavailable": 409, "insufficient_snowflake_shards": 409,
                    "winter_item_already_owned": 409, "invalid_winter_trade": 400,
                    "winter_boss_not_here": 409, "winter_boss_locked": 409,
                    "winter_boss_location_missing": 409, "winter_boss_already_defeated": 409,
                    "winter_final_boss_required": 409,
                    "winter_chapter_not_started": 409,
                    "echoes_locked": 409, "echoes_not_at_heart": 409,
                    "echoes_not_at_rift": 409, "echoes_not_started": 409,
                    "echoes_rift_not_found": 409, "echoes_evidence_missing": 409,
                    "echoes_already_rewarded": 409,
                    "bearer_locked": 409, "bearer_not_at_heart": 409,
                    "bearer_not_at_rendezvous": 409, "bearer_not_started": 409,
                    "bearer_location_missing": 409, "bearer_evidence_missing": 409,
                    "bearer_already_rewarded": 409,
                    "bearer_locked": 409, "bearer_not_at_heart": 409,
                    "bearer_not_at_rendezvous": 409, "bearer_not_started": 409,
                    "bearer_location_missing": 409, "bearer_evidence_missing": 409,
                    "bearer_already_rewarded": 409,
                    "winter_event_unavailable": 409, "winter_event_already_rewarded": 409,
                    "new_year_event_inactive": 409, "new_year_event_not_here": 409,
                    "new_year_event_already_claimed": 409,
                    "marta_not_here": 409, "scout_not_here": 409, "keeper_not_here": 409, "mire_not_here": 409, "cartographer_not_here": 409, "rest_not_here": 409, "not_enough_credits": 409, "hp_full": 409, "npc_not_here": 409, "dialogue_unavailable": 409}
        return _json_error(result["error"], statuses.get(result["error"], 400))
    player = await asyncio.to_thread(get_player, telegram_user["id"])
    response_data = {"result": result, "player": serialize_player(player)}
    if result.get("status") == "world_battle":
        response_data["battle"] = serialize_battle_state(result.get("battle_state"))
    return _json_ok(response_data)


async def equipment_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 1024:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict):
        return _json_error("invalid_equipment_action", 400)

    telegram_user, _player = authenticated
    user_id = telegram_user["id"]
    action = payload.get("action")
    if action == "unequip" and set(payload) == {"action"}:
        await asyncio.to_thread(unequip_item, user_id)
    elif action == "equip" and set(payload) == {"action", "item"}:
        item_id = payload.get("item")
        if not isinstance(item_id, str) or item_id not in ITEMS:
            return _json_error("unknown_item", 400)
        equipped = await asyncio.to_thread(equip_item, user_id, item_id)
        if not equipped:
            return _json_error("item_not_equippable_or_not_owned", 409)
    else:
        return _json_error("invalid_equipment_action", 400)

    items, equipment, progress = await asyncio.gather(
        asyncio.to_thread(get_inventory, user_id),
        asyncio.to_thread(get_equipment, user_id),
        asyncio.to_thread(get_story_progress, user_id),
    )
    upgrades = equipment_upgrade_levels(progress["flags"])
    return _json_ok({"items": serialize_inventory(items, equipment, upgrades)})


async def quests_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    telegram_user, player = authenticated
    user_id = telegram_user["id"]
    progress, daily_claim = await asyncio.gather(
        asyncio.to_thread(get_story_progress, user_id),
        asyncio.to_thread(get_daily_claim, user_id),
    )
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return _json_ok(build_quest_log(player, progress, daily_claim, today))


def serialize_story(scene, flags, completed):
    keyboard = story_keyboard(scene)
    choices = []
    for row in keyboard.inline_keyboard:
        for button in row:
            callback_data = button.callback_data or ""
            if callback_data.startswith("story:"):
                choices.append({
                    "id": callback_data.split(":", 1)[1],
                    "label": button.text,
                })
    return {
        "scene": scene,
        "completed": bool(completed),
        "title": {
            0: "Глава I · Пепел помнит имя",
            1: "Граница забытых земель",
            2: "Алтарь под пеплом",
            3: "Когда просыпается прошлое",
        }.get(scene, "Хроники Бездны"),
        "text": story_text(scene, flags),
        "image": story_image_url(scene, flags),
        "choices": choices,
    }


async def story_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    telegram_user, _player = authenticated
    progress = await asyncio.to_thread(get_story_progress, telegram_user["id"])
    return _json_ok(serialize_story(
        progress["scene"], progress["flags"], progress["completed"]
    ))


async def story_choice_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 1024:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or set(payload) != {"choice"}:
        return _json_error("invalid_story_choice", 400)
    choice = payload.get("choice")
    if not isinstance(choice, str):
        return _json_error("invalid_story_choice", 400)

    telegram_user, _player = authenticated
    result = await choose_story(telegram_user["id"], choice)
    if not result["ok"]:
        statuses = {"player_not_found": 404, "choice_unavailable": 409}
        return _json_error(result["error"], statuses.get(result["error"], 400))

    story = serialize_story(result["scene"], result["flags"], result["completed"])
    response = {"story": story}
    if result["battle"]:
        battle_result = await execute_battle_action(telegram_user["id"], "start")
        if not battle_result["ok"]:
            return _json_error(battle_result["error"], 409)
        response["battle"] = serialize_battle_state(battle_result["state"])
        response["story"]["choices"] = []
    player = await asyncio.to_thread(get_player, telegram_user["id"])
    response["player"] = serialize_player(player)
    return _json_ok(response)


async def shop_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    telegram_user, player = authenticated
    inventory = await asyncio.to_thread(get_inventory, telegram_user["id"])
    return _json_ok({
        "credits": int(player["credits"] or 0),
        "catalog": serialize_shop_catalog(inventory),
    })


async def shop_action_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 1024:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or set(payload) != {"action", "item"}:
        return _json_error("invalid_shop_action", 400)

    action, item_id = payload.get("action"), payload.get("item")
    if action not in {"buy", "sell"}:
        return _json_error("invalid_shop_action", 400)
    if not isinstance(item_id, str) or item_id not in SHOP_PRICES:
        return _json_error("unknown_shop_item", 400)

    telegram_user, player = authenticated
    user_id = telegram_user["id"]
    inventory = await asyncio.to_thread(get_inventory, user_id)
    price = SHOP_PRICES[item_id] if action == "buy" else SHOP_PRICES[item_id] // 2
    operation = buy_item if action == "buy" else sell_item
    succeeded = await asyncio.to_thread(operation, user_id, item_id, price)

    if not succeeded:
        if action == "buy" and int(player["credits"] or 0) < price:
            return _json_error("insufficient_credits", 409)
        if action == "buy" and item_id in inventory and item_id != "health_potion":
            return _json_error("already_owned", 409)
        if action == "sell" and item_id not in inventory:
            return _json_error("item_not_owned", 409)
        return _json_error("shop_action_rejected", 409)

    player, inventory, equipment, progress = await asyncio.gather(
        asyncio.to_thread(get_player, user_id),
        asyncio.to_thread(get_inventory, user_id),
        asyncio.to_thread(get_equipment, user_id),
        asyncio.to_thread(get_story_progress, user_id),
    )
    upgrades = equipment_upgrade_levels(progress["flags"])
    return _json_ok({
        "player": serialize_player(player),
        "items": serialize_inventory(inventory, equipment, upgrades),
        "catalog": serialize_shop_catalog(inventory),
    })

def serialize_battle_state(state):
    if not state:
        return {"active": False, "battle": None}
    enemy = state["enemy"]
    enemy_max_hp = enemy.get("hp")
    if isinstance(enemy_max_hp, bool) or not isinstance(enemy_max_hp, int) or enemy_max_hp < state["enemy_hp"]:
        enemy_max_hp = state["enemy_hp"]
    return {
        "active": True,
        "mode": state.get("mode", "tower"),
        "battle": {
            "enemy": {
                "name": enemy["name"],
                "hp": int(state["enemy_hp"]),
                "max_hp": enemy_max_hp,
                "damage": int(enemy["damage"]),
                "boss": bool(enemy.get("boss", False)),
                "special": enemy.get("special"),
                "phase_two": bool(state.get("enemy_phase_two", False)),
                "phase_label": enemy.get("phase_label"),
            },
            "player_hp": int(state["player_hp"]),
            "skill_cooldown": int(state.get("skill_cooldown", 0)),
            "enemy_turns": int(state.get("enemy_turns", 0)),
            "log": state.get("log", [])[-12:],
        },
    }


AVATAR_MAX_BYTES = 2 * 1024 * 1024
AVATAR_MAX_DIMENSION = 512
AVATAR_MAX_COUNT = 5


def _sanitize_avatar(raw):
    """Decode and re-encode a still image, stripping metadata and oversized dimensions."""
    try:
        Image.MAX_IMAGE_PIXELS = 20_000_000
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as source:
                image_format = (source.format or "").upper()
                if image_format not in {"JPEG", "PNG", "WEBP"}:
                    return None, None, "unsupported_avatar_format"
                if getattr(source, "n_frames", 1) != 1:
                    return None, None, "animated_avatar_not_allowed"
                source.verify()
            with Image.open(io.BytesIO(raw)) as source:
                image = ImageOps.exif_transpose(source)
                image.thumbnail((AVATAR_MAX_DIMENSION, AVATAR_MAX_DIMENSION))
                if image_format == "PNG":
                    image = image.convert("RGBA")
                    output_format, mime_type = "PNG", "image/png"
                else:
                    image = image.convert("RGB")
                    output_format, mime_type = "JPEG", "image/jpeg"
                output = io.BytesIO()
                image.save(output, format=output_format, optimize=True, quality=88)
                return output.getvalue(), mime_type, None
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        return None, None, "invalid_avatar_image"



async def moderate_avatar_image(image_bytes, mime_type):
    """Classify an avatar with OpenAI Moderation; fail closed if unavailable."""
    api_key = (os.environ.get("OPENAI_API_KEY") or "").strip()
    if not api_key:
        return {"decision": "unavailable", "reason": "moderation_not_configured"}
    data_url = f"data:{mime_type};base64,{base64.b64encode(image_bytes).decode('ascii')}"
    payload = {"model": "omni-moderation-latest", "input": [
        {"type": "image_url", "image_url": {"url": data_url}}
    ]}
    import aiohttp
    try:
        timeout = aiohttp.ClientTimeout(total=25)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(
                "https://api.openai.com/v1/moderations",
                headers={"Authorization": f"Bearer {api_key}"},
                json=payload,
            ) as response:
                if response.status != 200:
                    logger.error("Avatar moderation API returned HTTP %s", response.status)
                    return {"decision": "unavailable", "reason": "moderation_service_error"}
                result = await response.json()
        moderation = result["results"][0]
        categories = moderation.get("categories") or {}
        scores = moderation.get("category_scores") or {}
        applied = moderation.get("category_applied_input_types") or {}
    except Exception:
        logger.exception("Avatar moderation request failed")
        return {"decision": "unavailable", "reason": "moderation_service_error"}

    image_categories = {
        "sexual": "Сексуальный контент",
        "violence": "Насилие",
        "violence/graphic": "Жестокие или натуралистичные сцены",
        "self-harm": "Изображения самоповреждения",
        "self-harm/intent": "Изображения, связанные с самоповреждением",
        "self-harm/instructions": "Изображения с инструкциями по самоповреждению",
    }
    flagged, borderline = [], []
    for category, label in image_categories.items():
        if "image" not in (applied.get(category) or []):
            continue
        if categories.get(category):
            flagged.append(label)
        elif float(scores.get(category, 0) or 0) >= 0.35:
            borderline.append(label)
    if flagged:
        return {"decision": "rejected", "reason": ", ".join(flagged)}
    if borderline:
        return {"decision": "review", "reason": "Нужна дополнительная проверка: " + ", ".join(borderline)}
    return {"decision": "approved", "reason": None}


async def avatars_list_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    telegram_user, _player = authenticated
    avatars = await asyncio.to_thread(list_player_avatars, telegram_user["id"])
    return _json_ok({"avatars": avatars, "max_count": 1})


async def avatar_upload_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    telegram_user, player = authenticated
    if request.content_length is not None and request.content_length > AVATAR_MAX_BYTES + 128 * 1024:
        return _json_error("avatar_too_large", 413)
    if not request.content_type.startswith("multipart/form-data"):
        return _json_error("multipart_required", 415)
    raw = None
    try:
        reader = await request.multipart()
        async for part in reader:
            if part.name == "avatar":
                raw = await part.read(decode=False)
                break
    except Exception:
        logger.exception("Could not parse avatar upload")
        return _json_error("invalid_avatar_upload", 400)
    if not raw:
        return _json_error("avatar_missing", 400)
    if len(raw) > AVATAR_MAX_BYTES:
        return _json_error("avatar_too_large", 413)
    clean_image, mime_type, image_error = await asyncio.to_thread(_sanitize_avatar, raw)
    if image_error:
        return _json_error(image_error, 415 if image_error in {"unsupported_avatar_format", "animated_avatar_not_allowed"} else 400)


    moderation = await moderate_avatar_image(clean_image, mime_type)
    if moderation["decision"] == "unavailable":
        return _json_error(moderation["reason"], 503)

    result = await asyncio.to_thread(add_player_avatar, telegram_user["id"], clean_image, mime_type, AVATAR_MAX_COUNT)
    if not result["ok"]:
        return _json_error(result["error"], 409)
    avatar_id = result["avatar_id"]

    if moderation["decision"] == "rejected":
        await asyncio.to_thread(review_player_avatar, avatar_id, "rejected", moderation["reason"])
        try:
            notify_bot = Bot(token=request.app["miniapp_bot_token"])
            await notify_bot.send_message(telegram_user["id"],
                f"❌ Аватарка не прошла автоматическую проверку. Причина: {moderation['reason']}.\n"
                "Выбери другое изображение. Текущая аватарка и игровой прогресс не изменены.")
            await notify_bot.session.close()
        except Exception:
            logger.exception("Could not notify player about automatically rejected avatar")
        return _json_ok({"avatar_id": avatar_id, "status": "rejected", "reason": moderation["reason"]})

    if moderation["decision"] == "approved":
        await asyncio.to_thread(review_player_avatar, avatar_id, "approved")
        try:
            notify_bot = Bot(token=request.app["miniapp_bot_token"])
            await notify_bot.send_message(telegram_user["id"],
                "✅ Аватарка прошла автоматическую проверку и установлена вместо предыдущей.")
            await notify_bot.session.close()
        except Exception:
            logger.exception("Could not notify player about automatically approved avatar")
        return _json_ok({"avatar_id": avatar_id, "status": "approved"})

    admin_id = (os.environ.get("AVATAR_ADMIN_ID") or os.environ.get("FEEDBACK_ADMIN_ID") or "").strip()
    if admin_id:
        admin_bot = Bot(token=request.app["miniapp_bot_token"])
        try:
            caption = (
                f"🛡 NEXUS · АВАТАР НА ДОПОЛНИТЕЛЬНОЙ ПРОВЕРКЕ №{avatar_id}\n"
                f"Игрок: {player['name'] or 'Безымянный'} · ID {telegram_user['id']}\n"
                f"Причина: {moderation['reason']}\n\n"
                f"Одобрить: /avatar_approve {avatar_id}\n"
                f"Отклонить: /avatar_reject {avatar_id} причина"
            )
            await admin_bot.send_photo(int(admin_id), BufferedInputFile(clean_image, filename=f"avatar-{avatar_id}.jpg"), caption=caption)
        except Exception:
            logger.exception("Could not deliver borderline avatar to moderation administrator")
        finally:
            await admin_bot.session.close()
    return _json_ok({"avatar_id": avatar_id, "status": "pending", "reason": moderation["reason"]})



async def avatar_remove_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    telegram_user, _player = authenticated
    await asyncio.to_thread(remove_player_avatar, telegram_user["id"])
    return _json_ok({"removed": True})


async def avatar_select_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    telegram_user, _player = authenticated
    try:
        payload = await request.json()
        avatar_id = int(payload.get("avatar_id", 0))
    except (ValueError, TypeError, AttributeError):
        return _json_error("invalid_avatar", 400)
    selected = await asyncio.to_thread(select_player_avatar, telegram_user["id"], avatar_id)
    if not selected:
        return _json_error("avatar_not_approved_or_not_owned", 404)
    return _json_ok({"selected": avatar_id})


async def avatar_image_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    telegram_user, _player = authenticated
    try:
        avatar_id = int(request.match_info["avatar_id"])
    except (ValueError, TypeError):
        return _json_error("invalid_avatar", 400)
    row = await asyncio.to_thread(get_player_avatar_image, telegram_user["id"], avatar_id)
    if not row:
        return web.Response(status=404, text="Not found")
    return web.Response(body=bytes(row["image_data"]), content_type=row["mime_type"],
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


async def feedback_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 11 * 1024 * 1024:
        return _json_error("request_too_large", 413)

    attachment = None
    attachment_type = None
    category = None
    message = ""
    if request.content_type == "application/json":
        try:
            payload = await request.json()
        except (ValueError, json.JSONDecodeError):
            return _json_error("invalid_json", 400)
        if not isinstance(payload, dict) or set(payload) != {"category", "message"}:
            return _json_error("invalid_feedback", 400)
        category = payload.get("category")
        message = payload.get("message")
    elif request.content_type.startswith("multipart/form-data"):
        try:
            reader = await request.multipart()
            async for part in reader:
                if part.name == "category":
                    category = (await part.text()).strip()
                elif part.name == "message":
                    message = (await part.text()).strip()
                elif part.name == "attachment":
                    attachment_type = (part.headers.get("Content-Type") or "").lower()
                    if not (attachment_type.startswith("image/") or attachment_type == "video/mp4"):
                        return _json_error("unsupported_attachment_type", 415)
                    attachment = await part.read(decode=False)
                    if len(attachment) > 10 * 1024 * 1024:
                        return _json_error("attachment_too_large", 413)
        except Exception:
            logger.exception("Could not parse feedback multipart upload")
            return _json_error("invalid_feedback_upload", 400)
    else:
        return _json_error("json_or_multipart_required", 415)

    if category not in FEEDBACK_CATEGORIES:
        return _json_error("invalid_feedback_category", 400)
    if not isinstance(message, str):
        return _json_error("invalid_feedback_message", 400)
    message = message.strip()
    if not attachment and len(message) < 5:
        return _json_error("feedback_too_short", 400)
    if len(message) > 2000:
        return _json_error("feedback_too_long", 400)

    telegram_user, player = authenticated
    moderation = await asyncio.to_thread(get_feedback_moderation, telegram_user["id"])
    if moderation["is_banned"]:
        return _json_error("feedback_banned", 403)

    violation_reason = inspect_feedback_text(message)
    if violation_reason:
        result = await asyncio.to_thread(add_feedback_violation, telegram_user["id"], violation_reason)
        admin_id = os.environ.get("FEEDBACK_ADMIN_ID", "").strip()
        if admin_id:
            admin_bot = Bot(token=request.app["miniapp_bot_token"])
            try:
                await admin_bot.send_message(
                    int(admin_id),
                    f"🚨 NEXUS · Нарушение правил обратной связи\n"
                    f"Игрок: {player['name'] or 'Безымянный'} · ID {telegram_user['id']}\n"
                    f"Нарушение: {violation_reason}\n"
                    f"Номер нарушения: {result['violations']}/3\n\n"
                    f"Текст не опубликован:\n{message[:1500]}"
                )
            except Exception:
                logger.exception("Could not notify admin about Mini App feedback violation")
            finally:
                await admin_bot.session.close()
        if result["is_banned"]:
            return _json_error("feedback_banned", 403)
        return _json_error("feedback_warning_1" if result["violations"] == 1 else "feedback_warning_2", 403)

    admin_id = os.environ.get("FEEDBACK_ADMIN_ID", "").strip()
    if attachment:
        if not admin_id:
            return _json_error("attachment_review_unavailable", 503)
        admin_bot = Bot(token=request.app["miniapp_bot_token"])
        try:
            username = "@" + telegram_user["username"] if telegram_user.get("username") else "не указан"
            await admin_bot.send_message(
                int(admin_id),
                f"🛡 NEXUS · МЕДИА НА РУЧНОЙ ПРОВЕРКЕ\n"
                f"Категория: {FEEDBACK_CATEGORIES[category]}\n"
                f"Игрок: {player['name'] or 'Безымянный'}\n"
                f"Telegram: {username} · ID {telegram_user['id']}\n"
                f"Подпись: {message or 'не указана'}\n\n"
                f"Вложение не считается обычным обращением до проверки."
            )
            filename = "feedback-video.mp4" if attachment_type == "video/mp4" else "feedback-image"
            upload = BufferedInputFile(attachment, filename=filename)
            if attachment_type == "video/mp4":
                await admin_bot.send_video(int(admin_id), upload)
            else:
                await admin_bot.send_document(int(admin_id), upload)
        except Exception:
            logger.exception("Could not forward Mini App feedback media for review")
            return _json_error("attachment_delivery_failed", 502)
        finally:
            await admin_bot.session.close()
        return _json_ok({"pending_review": True, "message": "Вложение передано администратору на проверку."})

    feedback_id = await asyncio.to_thread(
        add_feedback,
        telegram_user["id"],
        telegram_user.get("username", ""),
        player["name"] or "Безымянный",
        FEEDBACK_CATEGORIES[category],
        message,
    )
    if admin_id:
        admin_bot = Bot(token=request.app["miniapp_bot_token"])
        try:
            username = "@" + telegram_user["username"] if telegram_user.get("username") else "не указан"
            notice = (
                f"📩 NEXUS · Обратная связь №{feedback_id}\n"
                f"Категория: {FEEDBACK_CATEGORIES[category]}\n"
                f"Игрок: {player['name'] or 'Безымянный'}\n"
                f"Telegram: {username} · ID {telegram_user['id']}\n\n"
                f"{message}"
            )
            await admin_bot.send_message(int(admin_id), notice)
        except Exception:
            logger.exception("Feedback was stored, but admin notification failed")
        finally:
            await admin_bot.session.close()
    return _json_ok({"feedback_id": feedback_id, "message": "Сообщение сохранено."})


async def feedback_status_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    telegram_user, _player = authenticated
    status = await asyncio.to_thread(get_feedback_moderation, telegram_user["id"])
    return _json_ok(status)


async def feedback_appeal_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 4096:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    message = payload.get("message") if isinstance(payload, dict) else None
    if not isinstance(message, str) or not 5 <= len(message.strip()) <= 2000:
        return _json_error("invalid_appeal_message", 400)
    telegram_user, player = authenticated
    status = await asyncio.to_thread(get_feedback_moderation, telegram_user["id"])
    if not status["is_banned"]:
        return _json_error("feedback_not_banned", 409)
    appeal_id = await asyncio.to_thread(add_feedback_appeal, telegram_user["id"], message.strip())
    admin_id = os.environ.get("FEEDBACK_ADMIN_ID", "").strip()
    if admin_id:
        admin_bot = Bot(token=request.app["miniapp_bot_token"])
        try:
            await admin_bot.send_message(
                int(admin_id),
                f"⚖️ NEXUS · Апелляция №{appeal_id}\n"
                f"Игрок: {player['name'] or 'Безымянный'} · ID {telegram_user['id']}\n"
                f"Нарушений: {status['violations']}/3\n\n{message.strip()}"
            )
        except Exception:
            logger.exception("Could not notify admin about Mini App appeal")
        finally:
            await admin_bot.session.close()
    return _json_ok({"appeal_id": appeal_id, "message": "Апелляция отправлена администратору."})


async def battle_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    telegram_user, _player = authenticated
    state = await asyncio.to_thread(get_battle_session, telegram_user["id"], cleanup_invalid=False)
    return _json_ok(serialize_battle_state(state))


async def battle_action_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 1024:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or set(payload) != {"action", "request_id"}:
        return _json_error("invalid_battle_action", 400)
    action = payload.get("action")
    if action not in {"start", "attack", "skill", "defend", "potion", "escape"}:
        return _json_error("invalid_action", 400)
    request_id = payload.get("request_id")
    if (
        not isinstance(request_id, str)
        or not 8 <= len(request_id) <= 128
        or not request_id.isascii()
        or not all(char.isalnum() or char in "-_:." for char in request_id)
    ):
        return _json_error("invalid_request_id", 400)

    telegram_user, _player = authenticated
    result = await execute_battle_action(
        telegram_user["id"], action, request_id=request_id
    )
    if not result["ok"]:
        statuses = {
            "player_not_found": 404,
            "tower_completed": 409,
            "skill_on_cooldown": 409,
            "no_potions": 409,
            "hp_full": 409,
            "duplicate_in_progress": 409,
            "idempotency_unavailable": 503,
            "idempotency_store_failed": 503,
            "action_failed": 500,
            "invalid_request_id": 400,
        }
        return _json_error(result["error"], statuses.get(result["error"], 400))

    state = result.get("state")
    return _json_ok({
        "outcome": result["outcome"],
        "battle": serialize_battle_state(state),
        "awarded": result.get("awarded", False),
        "credits": result.get("reward", 0),
        "xp": result.get("xp_reward", 0),
        "enemy_name": result.get("enemy_name"),
        "floor": result.get("floor"),
        "world_encounter": result.get("world_encounter", False),
        "material": result.get("material"),
    })



def _social_data(user_id):
    guild = guild_overview(user_id)
    offers = trade_offers(user_id)
    inventory = get_inventory(user_id)
    equipment = get_equipment(user_id)
    equipped = set((equipment or "").split(","))
    tradeable = [{"id": item, "name": ITEMS[item]["name"]}
                 for item in inventory if item in ITEMS and item not in equipped]
    for offer in offers:
        offer["can_accept"] = int(offer["seller_id"]) != int(user_id)
    return {"guild": guild, "directory": list_guilds(), "offers": offers, "tradeable_items": tradeable,
            "coop": coop_overview(user_id), "expedition": expedition_overview(user_id),
            "duels": duel_overview(user_id), "wars": war_overview(user_id),
            "world_boss": world_boss_overview(user_id),
            "world_event": world_event_overview(user_id),
            "party": party_overview(user_id), "party_expedition": party_expedition_overview(user_id),
            "matchmaking": matchmaking_action(user_id, "status"), "friends": friends_overview(user_id)}


async def social_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    telegram_user, _player = authenticated
    data = await asyncio.to_thread(_social_data, telegram_user["id"])
    for member in data.get("guild", {}).get("members", []):
        member["is_founder"] = int(member.get("user_id", 0)) == 1684930534
        if member["is_founder"]:
            member["founder_avatar_url"] = "/app/assets/founder-avatar.webp"
    return _json_ok(data)


async def guild_action_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 2048:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or not isinstance(payload.get("action"), str):
        return _json_error("invalid_guild_action", 400)
    action = payload["action"]
    telegram_user, _player = authenticated
    uid = telegram_user["id"]
    if action == "create" and set(payload) == {"action", "name"}:
        result = await asyncio.to_thread(create_guild, uid, payload["name"])
    elif action == "join" and set(payload) == {"action", "guild_id"}:
        result = await asyncio.to_thread(join_guild, uid, payload["guild_id"])
    elif action == "leave" and set(payload) == {"action"}:
        result = await asyncio.to_thread(leave_guild, uid)
    elif action == "message" and set(payload) == {"action", "message"}:
        result = await asyncio.to_thread(post_guild_message, uid, payload["message"])
    elif action == "contribute" and set(payload) == {"action", "amount"} and type(payload["amount"]) is int:
        result = await asyncio.to_thread(contribute_to_guild, uid, payload["amount"])
    elif action == "upgrade" and set(payload) == {"action", "upgrade_id"} and isinstance(payload["upgrade_id"], str):
        result = await asyncio.to_thread(upgrade_guild, uid, payload["upgrade_id"])
    elif action in ("promote", "demote", "remove_member") and set(payload) == {"action", "target_id"} and type(payload["target_id"]) is int:
        result = await asyncio.to_thread(manage_guild_member, uid, payload["target_id"], "remove" if action == "remove_member" else action)
    else:
        return _json_error("invalid_guild_action", 400)
    if not result["ok"]:
        statuses = {"already_in_guild": 409, "guild_name_taken": 409, "guild_not_found": 404,
                    "guild_full": 409, "not_in_guild": 409, "leader_must_transfer": 409,
                    "insufficient_credits": 409, "invalid_contribution": 400,
                    "guild_treasury_insufficient": 409, "guild_upgrade_level_required": 409,
                    "guild_upgrade_maxed": 409, "invalid_guild_upgrade": 400,
                    "invalid_guild_member_action": 400, "cannot_manage_self": 403,
                    "guild_member_not_found": 404, "cannot_manage_leader": 403,
                    "leader_only": 403, "already_officer": 409, "not_officer": 409,
                    "insufficient_guild_permissions": 403}
        return _json_error(result["error"], statuses.get(result["error"], 400))
    return _json_ok(await asyncio.to_thread(guild_overview, uid))


async def party_action_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 1024:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or not isinstance(payload.get("action"), str):
        return _json_error("invalid_party_action", 400)
    action = payload["action"]
    telegram_user, _player = authenticated
    uid = telegram_user["id"]
    if action == "create" and set(payload) == {"action"}:
        result = await asyncio.to_thread(create_party, uid)
    elif action == "join" and set(payload) == {"action", "invite_code"} and isinstance(payload["invite_code"], str):
        result = await asyncio.to_thread(join_party, uid, payload["invite_code"])
    elif action == "leave" and set(payload) == {"action"}:
        result = await asyncio.to_thread(leave_party, uid)
    else:
        return _json_error("invalid_party_action", 400)
    if not result["ok"]:
        statuses = {
            "player_not_found": 404, "already_in_party": 409, "party_not_found": 404,
            "party_full": 409, "not_in_party": 409, "invalid_party_code": 400,
            "party_code_unavailable": 503,
            "party_expedition_active": 409,
        }
        return _json_error(result["error"], statuses.get(result["error"], 400))
    return _json_ok({"result": result, "social": await asyncio.to_thread(_social_data, uid)})


async def friend_action_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 4096:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or not isinstance(payload.get("action"), str):
        return _json_error("invalid_friend_action", 400)
    action = payload["action"]
    allowed = {
        "search": {"action", "query"},
        "request": {"action", "target_id"},
        "accept": {"action", "target_id"},
        "decline": {"action", "target_id"},
        "remove": {"action", "target_id"},
        "send": {"action", "target_id", "message"},
        "read": {"action", "target_id"},
    }
    if action not in allowed or set(payload) != allowed[action]:
        return _json_error("invalid_friend_action", 400)
    if action == "search":
        if not isinstance(payload["query"], str):
            return _json_error("search_query_too_short", 400)
        result = await asyncio.to_thread(friend_action, authenticated[0]["id"], action, query=payload["query"])
    else:
        if isinstance(payload["target_id"], bool) or not isinstance(payload["target_id"], int):
            return _json_error("invalid_friend_target", 400)
        if action == "send" and not isinstance(payload["message"], str):
            return _json_error("invalid_private_message", 400)
        result = await asyncio.to_thread(friend_action, authenticated[0]["id"], action,
                                         target_id=payload["target_id"], message=payload.get("message"))
    if not result["ok"]:
        statuses = {"player_not_found": 404, "friendship_already_exists": 409,
                    "friend_request_not_found": 404, "friend_not_found": 404,
                    "players_not_friends": 403, "invalid_friend_target": 400,
                    "search_query_too_short": 400, "invalid_private_message": 400}
        return _json_error(result["error"], statuses.get(result["error"], 400))
    return _json_ok({"result": result, "social": await asyncio.to_thread(_social_data, authenticated[0]["id"])})


async def matchmaking_action_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 1024:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or not isinstance(payload.get("action"), str):
        return _json_error("invalid_matchmaking_action", 400)
    action = payload["action"]
    if action in {"status", "leave"} and set(payload) == {"action"}:
        difficulty, region = "normal", "ashlands"
    elif action == "join" and set(payload) == {"action", "difficulty", "region"}:
        if not isinstance(payload["difficulty"], str) or not isinstance(payload["region"], str):
            return _json_error("invalid_matchmaking_settings", 400)
        difficulty, region = payload["difficulty"], payload["region"]
    else:
        return _json_error("invalid_matchmaking_action", 400)
    result = await asyncio.to_thread(matchmaking_action, authenticated[0]["id"], action, difficulty, region)
    if not result["ok"]:
        statuses = {"already_in_party": 409, "already_queued": 409, "match_already_found": 409,
                    "player_not_found": 404, "party_code_unavailable": 503,
                    "invalid_matchmaking_settings": 400}
        return _json_error(result["error"], statuses.get(result["error"], 400))
    return _json_ok({"result": result, "social": await asyncio.to_thread(_social_data, authenticated[0]["id"])})


async def party_expedition_action_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 1024:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or not isinstance(payload.get("action"), str):
        return _json_error("invalid_expedition_action", 400)
    action = payload["action"]
    if action in ("route", "hazard") and set(payload) == {"action", "choice"} and isinstance(payload.get("choice"), str):
        choice, difficulty, region = payload["choice"], "normal", "ashlands"
    elif action == "start" and set(payload) == {"action", "difficulty", "region"} and isinstance(payload.get("difficulty"), str) and isinstance(payload.get("region"), str):
        choice, difficulty, region = None, payload["difficulty"], payload["region"]
    elif action in {"join", "depart", "attack", "support", "retreat", "cancel"} and set(payload) == {"action"}:
        choice, difficulty, region = None, "normal", "ashlands"
    else:
        return _json_error("invalid_expedition_action", 400)
    uid = authenticated[0]["id"]
    result = await asyncio.to_thread(party_expedition_action, uid, action, choice, difficulty, region)
    if not result["ok"]:
        statuses = {
            "not_in_party": 409, "party_leader_only": 403, "expedition_exists": 409,
            "expedition_not_found": 404, "expedition_not_recruiting": 409, "party_expedition_active": 409,
            "already_in_expedition": 409, "not_expedition_member": 403,
            "expedition_party_full": 409, "expedition_not_active": 409,
            "expedition_needs_two": 409, "expedition_wrong_stage": 409,
            "not_your_expedition_turn": 409, "expedition_support_used": 409, "class_skill_mismatch": 403, "invalid_expedition_choice": 400,
            "invalid_expedition_settings": 400,
        }
        return _json_error(result["error"], statuses.get(result["error"], 400))
    return _json_ok({"result": result, "social": await asyncio.to_thread(_social_data, uid)})


async def coop_action_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 1024:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or set(payload) != {"action"}:
        return _json_error("invalid_coop_action", 400)
    telegram_user, _player = authenticated
    actions = {"start": start_coop_battle, "join": join_coop_battle, "attack": attack_coop_battle}
    action = payload.get("action")
    if action not in actions:
        return _json_error("invalid_coop_action", 400)
    result = await asyncio.to_thread(actions[action], telegram_user["id"])
    if not result["ok"]:
        statuses = {"not_in_guild": 409, "coop_battle_exists": 409,
                    "coop_battle_not_found": 404, "coop_battle_not_active": 409,
                    "already_joined": 409, "coop_party_full": 409,
                    "not_your_coop_turn": 409}
        return _json_error(result["error"], statuses.get(result["error"], 400))
    social = await asyncio.to_thread(_social_data, telegram_user["id"])
    return _json_ok({"result": result, "social": social})


async def expedition_action_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 1024:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or not isinstance(payload.get("action"), str):
        return _json_error("invalid_expedition_action", 400)
    action = payload["action"]
    if action in ("route", "hazard", "tactic", "support", "class_skill"):
        if set(payload) != {"action", "choice"} or not isinstance(payload.get("choice"), str):
            return _json_error("invalid_expedition_action", 400)
        choice = payload["choice"]
    elif set(payload) == {"action"}:
        choice = None
    else:
        return _json_error("invalid_expedition_action", 400)
    telegram_user, _player = authenticated
    result = await asyncio.to_thread(expedition_action, telegram_user["id"], action, choice)
    if not result["ok"]:
        statuses = {
            "not_in_guild": 409, "expedition_exists": 409, "expedition_not_found": 404,
            "expedition_not_recruiting": 409, "already_in_expedition": 409,
            "not_expedition_member": 403,
            "expedition_party_full": 409,
            "expedition_not_active": 409, "expedition_needs_two": 409,
            "expedition_wrong_stage": 409, "not_your_expedition_turn": 409,
            "invalid_expedition_choice": 400, "invalid_expedition_action": 400,
            "expedition_player_down": 409,
            "expedition_tactic_vote_required": 409, "expedition_tactic_locked": 409,
            "expedition_support_used": 409, "expedition_class_skill_used": 409,
            "class_skill_mismatch": 409, "invalid_expedition_target": 400,
            "expedition_target_downed": 409,
        }
        return _json_error(result["error"], statuses.get(result["error"], 400))
    return _json_ok({"result": result, "social": await asyncio.to_thread(_social_data, telegram_user["id"])})


async def guild_war_action_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 1024:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or not isinstance(payload.get("action"), str):
        return _json_error("invalid_war_action", 400)
    action=payload["action"]
    allowed={"declare":{"action","target_guild_id","territory_id"},
             "accept":{"action","war_id"},"decline":{"action","war_id"},"attack":{"action","war_id"}}
    if action not in allowed or set(payload)!=allowed[action]:
        return _json_error("invalid_war_action",400)
    uid=authenticated[0]["id"]
    args={key:payload[key] for key in payload if key!="action"}
    result=await asyncio.to_thread(war_action,uid,action,**args)
    if not result["ok"]:
        statuses={"not_in_guild":409,"war_leader_only":403,"invalid_war_target":400,
                  "territory_not_available":409,"territory_under_siege":409,"war_not_found":404,
                  "not_war_participant":403,"war_response_unavailable":409,"war_not_active":409,
                  "war_expired":409,"war_action_used":409,"player_not_found":404}
        return _json_error(result["error"],statuses.get(result["error"],400))
    return _json_ok({"result":result,"social":await asyncio.to_thread(_social_data,uid)})


async def world_boss_action_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 512:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or set(payload) != {"action"} or payload.get("action") != "attack":
        return _json_error("invalid_world_boss_action", 400)
    uid = authenticated[0]["id"]
    result = await asyncio.to_thread(world_boss_attack, uid)
    if not result["ok"]:
        statuses = {"world_boss_finished": 409, "world_boss_action_used": 409,
                    "player_not_found": 404, "invalid_world_boss_action": 400}
        return _json_error(result["error"], statuses.get(result["error"], 400))
    return _json_ok({"result": result, "social": await asyncio.to_thread(_social_data, uid)})



async def world_event_action_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 512:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or set(payload) != {"action"} or payload.get("action") != "contribute":
        return _json_error("invalid_world_event_action", 400)
    uid = authenticated[0]["id"]
    result = await asyncio.to_thread(world_event_contribute, uid)
    if not result["ok"]:
        statuses = {"world_event_finished": 409, "world_event_action_used": 409,
                    "player_not_found": 404, "invalid_world_event_action": 400}
        return _json_error(result["error"], statuses.get(result["error"], 400))
    return _json_ok({"result": result, "social": await asyncio.to_thread(_social_data, uid)})


async def pvp_action_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 1024:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or set(payload) not in (
        {"action", "opponent_id"}, {"action", "duel_id"}
    ):
        return _json_error("invalid_duel_action", 400)
    telegram_user, _player = authenticated
    if payload["action"] == "challenge" and set(payload) == {"action", "opponent_id"}:
        if type(payload["opponent_id"]) is not int:
            return _json_error("invalid_duel_opponent", 400)
        result = await asyncio.to_thread(create_duel_challenge, telegram_user["id"], payload["opponent_id"])
    elif payload["action"] in {"accept", "decline", "attack", "skill", "defend", "surrender"} and set(payload) == {"action", "duel_id"}:
        result = await asyncio.to_thread(duel_action, telegram_user["id"], payload["duel_id"], payload["action"])
    else:
        return _json_error("invalid_duel_action", 400)
    if not result["ok"]:
        statuses = {
            "player_not_found": 404, "duel_not_found": 404,
            "not_duel_participant": 403, "duel_same_guild_required": 409,
            "duel_already_active": 409, "duel_response_unavailable": 409,
            "duel_not_active": 409, "not_your_duel_turn": 409,
            "duel_skill_used": 409,
        }
        return _json_error(result["error"], statuses.get(result["error"], 400))
    return _json_ok({"result": result, "social": await asyncio.to_thread(_social_data, telegram_user["id"])})


async def trade_action_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 1024:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or not isinstance(payload.get("action"), str):
        return _json_error("invalid_trade_action", 400)
    telegram_user, _player = authenticated
    uid = telegram_user["id"]
    if payload["action"] == "offer" and set(payload) == {"action", "item"}:
        result = await asyncio.to_thread(create_trade_offer, uid, payload["item"])
    elif payload["action"] == "accept" and set(payload) == {"action", "offer_id"}:
        result = await asyncio.to_thread(accept_trade, uid, payload["offer_id"])
    elif payload["action"] == "cancel" and set(payload) == {"action", "offer_id"}:
        result = await asyncio.to_thread(cancel_trade_offer, uid, payload["offer_id"])
    else:
        return _json_error("invalid_trade_action", 400)
    if not result["ok"]:
        statuses = {"offer_unavailable": 409, "cannot_buy_own_offer": 409,
                    "item_equipped": 409, "item_no_longer_owned": 409,
                    "buyer_already_owns_item": 409, "item_not_owned": 409,
                    "trade_offer_exists": 409, "not_offer_owner": 403}
        return _json_error(result["error"], statuses.get(result["error"], 400))
    inventory, equipment, progress = await asyncio.gather(
        asyncio.to_thread(get_inventory, uid),
        asyncio.to_thread(get_equipment, uid),
        asyncio.to_thread(get_story_progress, uid),
    )
    upgrades = equipment_upgrade_levels(progress["flags"])
    social_data = await asyncio.to_thread(_social_data, uid)
    return _json_ok({"trade": result, "items": serialize_inventory(inventory, equipment, upgrades),
                     "social": social_data})


async def crafting_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    telegram_user, _player = authenticated
    user_id = telegram_user["id"]
    items, progress = await asyncio.gather(
        asyncio.to_thread(get_inventory, user_id),
        asyncio.to_thread(get_story_progress, user_id),
    )
    return _json_ok({"recipes": build_crafting_catalog(items),
                     "upgrades": build_upgrade_catalog(items, progress["flags"])})


async def craft_action_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 1024:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or set(payload) != {"recipe"}:
        return _json_error("invalid_craft_request", 400)
    recipe = payload.get("recipe")
    if not isinstance(recipe, str) or len(recipe) > 64:
        return _json_error("invalid_craft_request", 400)
    telegram_user, _player = authenticated
    result = await asyncio.to_thread(craft_item, telegram_user["id"], recipe)
    if not result["ok"]:
        statuses = {"player_not_found": 404, "materials_missing": 409, "already_owned": 409}
        return _json_error(result["error"], statuses.get(result["error"], 400))
    items, equipment, progress = await asyncio.gather(
        asyncio.to_thread(get_inventory, telegram_user["id"]),
        asyncio.to_thread(get_equipment, telegram_user["id"]),
        asyncio.to_thread(get_story_progress, telegram_user["id"]),
    )
    upgrades = equipment_upgrade_levels(progress["flags"])
    return _json_ok({"item": result["item"]["name"], "recipes": build_crafting_catalog(items),
                     "upgrades": build_upgrade_catalog(items, progress["flags"]),
                     "items": serialize_inventory(items, equipment, upgrades)})


async def upgrade_equipment_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 1024:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or set(payload) != {"item"}:
        return _json_error("invalid_upgrade_request", 400)
    item_id = payload.get("item")
    if not isinstance(item_id, str) or len(item_id) > 64:
        return _json_error("invalid_upgrade_request", 400)
    telegram_user, _player = authenticated
    user_id = telegram_user["id"]
    result = await asyncio.to_thread(upgrade_equipment, user_id, item_id)
    if not result["ok"]:
        statuses = {"player_not_found": 404, "equipment_not_owned": 409,
                    "materials_missing": 409, "upgrade_max_level": 409}
        return _json_error(result["error"], statuses.get(result["error"], 400))
    items, equipment, progress = await asyncio.gather(
        asyncio.to_thread(get_inventory, user_id),
        asyncio.to_thread(get_equipment, user_id),
        asyncio.to_thread(get_story_progress, user_id),
    )
    upgrades = equipment_upgrade_levels(progress["flags"])
    return _json_ok({"item": item_id, "level": result["level"],
                     "recipes": build_crafting_catalog(items),
                     "upgrades": build_upgrade_catalog(items, progress["flags"]),
                     "items": serialize_inventory(items, equipment, upgrades)})


async def skills_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    telegram_user, player = authenticated
    progress = await asyncio.to_thread(get_story_progress, telegram_user["id"])
    return _json_ok(build_skill_tree(player, progress))


async def learn_skill_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 1024:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or set(payload) != {"skill"}:
        return _json_error("invalid_skill_request", 400)
    skill_id = payload.get("skill")
    if not isinstance(skill_id, str) or len(skill_id) > 64:
        return _json_error("invalid_skill_request", 400)
    telegram_user, _player = authenticated
    result = await asyncio.to_thread(learn_skill, telegram_user["id"], skill_id)
    if not result["ok"]:
        statuses = {"player_not_found": 404, "skill_already_learned": 409,
                    "level_too_low": 409, "no_skill_points": 409,
                    "skill_prerequisite": 409, "specialization_locked": 409}
        return _json_error(result["error"], statuses.get(result["error"], 400))
    player = await asyncio.to_thread(get_player, telegram_user["id"])
    return _json_ok({"tree": result["tree"], "player": serialize_player(player),
                     "learned": result["skill"]["name"]})


async def promo_redeem_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    if request.content_length is not None and request.content_length > 1024:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or set(payload) != {"code"}:
        return _json_error("invalid_promo_request", 400)
    code = payload.get("code")
    if not isinstance(code, str) or not code.strip() or len(code.strip()) > 32:
        return _json_error("invalid_promo_request", 400)
    telegram_user, _player = authenticated
    result = await asyncio.to_thread(redeem_promo_code, telegram_user["id"], code)
    status = result.get("status")
    if status != "success":
        status_codes = {"invalid": 404, "expired": 409, "exhausted": 409,
                        "already_used": 409, "no_player": 404}
        return _json_error("promo_" + str(status or "failed"), status_codes.get(status, 400))
    player = await asyncio.to_thread(get_player, telegram_user["id"])
    return _json_ok({"reward": result, "player": serialize_player(player)})


async def promo_admin_handler(request):
    authenticated, error = await _authenticated_player(request)
    if error:
        return error
    telegram_user, _player = authenticated
    if not _is_creator_account(telegram_user["id"]):
        return _json_error("creator_only", 403)

    if request.method == "GET":
        rows = await asyncio.to_thread(list_promo_codes, 50)
        now = int(time.time())
        codes = [{
            "code": row["code"], "credits": int(row["credits"]), "xp": int(row["xp"]),
            "max_uses": int(row["max_uses"]), "uses": int(row["uses"]),
            "expires_at": int(row["expires_at"]) if row["expires_at"] is not None else None,
            "status": ("expired" if row["expires_at"] is not None and int(row["expires_at"]) <= now
                       else "exhausted" if int(row["uses"]) >= int(row["max_uses"])
                       else "active"),
        } for row in rows]
        return _json_ok({"codes": codes})

    if request.content_length is not None and request.content_length > 2048:
        return _json_error("request_too_large", 413)
    if request.content_type != "application/json":
        return _json_error("json_required", 415)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        return _json_error("invalid_json", 400)
    if not isinstance(payload, dict) or not isinstance(payload.get("action"), str):
        return _json_error("invalid_promo_admin_request", 400)

    action = payload["action"]
    if action == "create" and set(payload).issubset({"action", "code", "credits", "xp", "max_uses", "days"}):
        code, credits, xp = payload.get("code"), payload.get("credits"), payload.get("xp")
        max_uses, days = payload.get("max_uses", 100), payload.get("days", 0)
        if (not isinstance(code, str) or not code.strip() or len(code.strip()) > 32
                or not code.strip().isascii()
                or not all(ch.isalnum() or ch in "_-" for ch in code.strip())
                or any(isinstance(value, bool) or not isinstance(value, int)
                       for value in (credits, xp, max_uses, days))
                or not 0 <= credits <= 1_000_000 or not 0 <= xp <= 1_000_000
                or credits + xp <= 0 or not 1 <= max_uses <= 100_000
                or not 0 <= days <= 3650):
            return _json_error("invalid_promo_admin_request", 400)
        expires_at = int(time.time()) + days * 86400 if days else None
        created = await asyncio.to_thread(
            create_promo_code, code, credits, xp, max_uses, expires_at, telegram_user["id"]
        )
        if not created:
            return _json_error("promo_code_exists", 409)
        return _json_ok({"created": True, "code": code.strip().upper()})

    if action == "delete" and set(payload) == {"action", "code"}:
        code = payload.get("code")
        if not isinstance(code, str) or not code.strip() or len(code.strip()) > 32:
            return _json_error("invalid_promo_admin_request", 400)
        deleted = await asyncio.to_thread(delete_promo_code, code)
        if not deleted:
            return _json_error("promo_code_not_found", 404)
        return _json_ok({"deleted": True, "code": code.strip().upper()})
    return _json_error("invalid_promo_admin_request", 400)


async def configure_telegram_menu_button(bot, base_url):
    """Expose the authenticated Mini App through Telegram's persistent menu."""
    from aiogram.types import MenuButtonWebApp, WebAppInfo

    await bot.set_chat_menu_button(
        menu_button=MenuButtonWebApp(
            text="NEXUS",
            web_app=WebAppInfo(url=base_url.rstrip("/") + "/app"),
        )
    )


def register_miniapp_routes(app, bot_token):
    """Register authenticated Mini App read routes and gameplay actions."""
    app["miniapp_bot_token"] = bot_token
    if miniapp_rate_limit_middleware not in app.middlewares:
        app.middlewares.append(miniapp_rate_limit_middleware)
    app.router.add_get("/app", app_handler)
    app.router.add_static(
        "/app/assets/",
        WEBAPP_DIR / "assets",
        show_index=False,
        append_version=True,
    )
    app.router.add_get("/api/v1/me", me_handler)
    app.router.add_post("/api/v1/promo/redeem", promo_redeem_handler)
    app.router.add_get("/api/v1/promo/admin", promo_admin_handler)
    app.router.add_post("/api/v1/promo/admin", promo_admin_handler)
    app.router.add_get("/api/v1/avatars", avatars_list_handler)
    app.router.add_post("/api/v1/avatars", avatar_upload_handler)
    app.router.add_delete("/api/v1/avatars", avatar_remove_handler)
    app.router.add_post("/api/v1/avatars/select", avatar_select_handler)
    app.router.add_get("/api/v1/avatars/{avatar_id}/image", avatar_image_handler)
    app.router.add_get("/api/v1/inventory", inventory_handler)
    app.router.add_post("/api/v1/inventory/use", inventory_use_handler)
    app.router.add_post("/api/v1/equipment", equipment_handler)
    app.router.add_get("/api/v1/shop", shop_handler)
    app.router.add_post("/api/v1/shop/action", shop_action_handler)
    app.router.add_get("/api/v1/world", world_handler)
    app.router.add_post("/api/v1/world/move", move_handler)
    app.router.add_post("/api/v1/world/action", world_action_handler)
    app.router.add_get("/api/v1/quests", quests_handler)
    app.router.add_get("/api/v1/skills", skills_handler)
    app.router.add_get("/api/v1/social", social_handler)
    app.router.add_post("/api/v1/guild/action", guild_action_handler)
    app.router.add_post("/api/v1/trade/action", trade_action_handler)
    app.router.add_post("/api/v1/party/action", party_action_handler)
    app.router.add_post("/api/v1/matchmaking/action", matchmaking_action_handler)
    app.router.add_post("/api/v1/friends/action", friend_action_handler)
    app.router.add_post("/api/v1/party-expedition/action", party_expedition_action_handler)
    app.router.add_post("/api/v1/coop/action", coop_action_handler)
    app.router.add_post("/api/v1/expedition/action", expedition_action_handler)
    app.router.add_post("/api/v1/pvp/action", pvp_action_handler)
    app.router.add_post("/api/v1/guild-war/action", guild_war_action_handler)
    app.router.add_post("/api/v1/world-boss/action", world_boss_action_handler)
    app.router.add_post("/api/v1/world-event/action", world_event_action_handler)
    app.router.add_get("/api/v1/crafting", crafting_handler)
    app.router.add_post("/api/v1/crafting/craft", craft_action_handler)
    app.router.add_post("/api/v1/crafting/upgrade", upgrade_equipment_handler)
    app.router.add_post("/api/v1/skills/learn", learn_skill_handler)
    app.router.add_get("/api/v1/story", story_handler)
    app.router.add_post("/api/v1/story/choice", story_choice_handler)
    app.router.add_get("/api/v1/battle", battle_handler)
    app.router.add_post("/api/v1/battle/action", battle_action_handler)
    app.router.add_post("/api/v1/feedback", feedback_handler)
    app.router.add_get("/api/v1/feedback/status", feedback_status_handler)
    app.router.add_post("/api/v1/feedback/appeal", feedback_appeal_handler)
