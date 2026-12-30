"""Shared, idempotent actions for the coordinate world in the Mini App."""
import asyncio
import random

from player_stats import record_onboarding_event
from database import get_story_progress, get_inventory, grant_reward_once, resolve_world_event_once, set_story_progress, rest_player, record_alpha_test_activity, exchange_winter_shards
from quest_service import QUEST_STAGE_REQUIREMENTS
from inventory import ITEMS
from winter_event import winter_event_active, winter_event_completion_grace_active
from winter_campaign import campaign_day, next_campaign_chapter
from winter_merchant import WINTER_MERCHANT_BY_ID, serialize_winter_merchant
from new_year_event import new_year_event_active
from timezone_preferences import get_player_timezone
from regional_world_service import get_regional_world_state, get_territory_control_effect
from world import (
    COORDINATE_EVENTS,
    coordinate_event,
    coordinate_event_seen_flag,
    coordinate_event_was_seen,
    coordinate_key,
    coordinate_search_reward,
    coordinate_chest,
    coordinate_chest_reward,
    coordinate_trap,
    coordinate_trap_disarm_success,
    COORDINATE_EVENT_CHOICES,
    position_from_flags,
    region_for_coordinates,
    COORDINATE_EVENT_PENALTIES,
    COORDINATE_EVENT_PENALTY_TEXT,
    REGIONAL_BOSS_ENCOUNTERS,
    REGIONAL_COMBAT_ENCOUNTERS,
    regional_event_candidates,
    regional_loot_tier,
)

world_action_locks = {}


def _next_event_serial(flags, key):
    serials = []
    prefix = f"world_event_seen_{key}_"
    for flag in flags:
        if flag.startswith(prefix):
            try:
                serials.append(int(flag[len(prefix):].rsplit("_", 1)[-1]))
            except ValueError:
                continue
    return max(serials, default=-1) + 1


async def perform_world_action(user_id, action, choice=None):
    """Perform one server-validated action at the player's persisted coordinates."""
    if action not in {"search", "event", "resolve_event", "trap", "resolve_trap", "chest", "open_chest", "force_open_chest", "remove_curse", "rest", "marta", "scout", "keeper", "mire", "cartographer", "winter_enter", "winter_resolve", "winter_quest_start", "winter_quest_turnin", "winter_chapter_start", "winter_chapter", "winter_boss", "winter_merchant", "winter_trade", "new_year_scene", "new_year_claim", "echo_start", "echo_investigate", "echo_turnin", "bearer_start", "bearer_meet", "bearer_turnin"}:
        return {"ok": False, "error": "invalid_world_action"}

    lock = world_action_locks.setdefault(user_id, asyncio.Lock())
    async with lock:
        progress = await asyncio.to_thread(get_story_progress, user_id)
        flags = [flag for flag in progress["flags"] if isinstance(flag, str)]
        x, y = position_from_flags(flags)
        key = coordinate_key(x, y)

        if action in {"new_year_scene", "new_year_claim"}:
            timezone_name = await asyncio.to_thread(get_player_timezone, user_id)
            if not new_year_event_active(timezone_name=timezone_name):
                return {"ok": False, "error": "new_year_event_inactive"}
            if (x, y) != (0, -2):
                return {"ok": False, "error": "new_year_event_not_here"}
            if action == "new_year_scene":
                return {
                    "ok": True,
                    "status": "new_year_scene",
                    "title": "🔔 ПОЛНОЧЬ НАД БЕЗДНОЙ",
                    "message": (
                        "Древний колокол начинает звучать. Первый удар проходит сквозь лёд, "
                        "второй зажигает золотые руны на стенах святилища. На двенадцатом ударе "
                        "над Башней вспыхивает сияние, а у основания маяка раскрывается праздничный алтарь. "
                        "«Новый год наступил. Пусть твой путь в Бездне станет светлее». "
                        "Прикоснись к алтарю, чтобы увидеть праздничную сцену. Он доступен до 00:30 по твоему местному времени."
                    ),
                    "claim_available": True,
                }
            granted = await asyncio.to_thread(
                grant_reward_once, user_id, "new_year_midnight_claimed",
                120, 100, item="snowflake_shard", item_quantity=5
            )
            if not granted:
                if "new_year_midnight_claimed" in flags:
                    return {
                        "ok": True,
                        "status": "new_year_reward_claimed",
                        "title": "🎁 НОВОГОДНИЙ ПОДАРОК УЖЕ ПОЛУЧЕН",
                        "message": "Твой подарок был автоматически начислен в полночь! Получено: +120 XP · +100 кредитов · ❄️ Снежные осколки ×5. Повторно получить его нельзя.",
                    }
                return {"ok": False, "error": "new_year_event_already_claimed"}
            return {
                "ok": True,
                "status": "new_year_reward_claimed",
                "title": "🎁 ПОДАРОК ПОЛУЧЕН",
                "message": "Праздничный подарок получен: +120 XP · +100 кредитов · ❄️ Снежные осколки ×5. Пусть новый год принесёт новые открытия!",
                "xp": 120, "credits": 100, "item": "snowflake_shard", "item_quantity": 5,
            }

        if action in {"winter_merchant", "winter_trade"}:
            if not (winter_event_active() or winter_event_completion_grace_active()):
                return {"ok": False, "error": "winter_event_inactive"}
            if (x, y) != (0, -2) or "winter_sanctuary_done" not in flags:
                return {"ok": False, "error": "winter_merchant_unavailable"}
            if action == "winter_merchant":
                inventory = await asyncio.to_thread(get_inventory, user_id)
                return {
                    "ok": True,
                    "status": "winter_merchant_open",
                    "merchant": serialize_winter_merchant(inventory),
                }
            offer = WINTER_MERCHANT_BY_ID.get(choice)
            if offer is None:
                return {"ok": False, "error": "invalid_winter_trade"}
            exchange = await asyncio.to_thread(
                exchange_winter_shards, user_id, offer["id"], offer["price"]
            )
            if exchange == "insufficient_snowflake_shards":
                return {"ok": False, "error": exchange}
            if exchange == "winter_item_already_owned":
                return {"ok": False, "error": exchange}
            if not isinstance(exchange, dict) or not exchange.get("ok"):
                return {"ok": False, "error": "winter_trade_rejected"}
            return {
                "ok": True,
                "status": "winter_trade_completed",
                "message": f"Обмен завершён! Получено: {ITEMS[offer['id']]['name']}.",
                "item": offer["id"],
                "price": offer["price"],
                "remaining_shards": exchange["remaining_shards"],
            }

        if action in {"echo_start", "echo_investigate", "echo_turnin"}:
            if "winter_final_boss_done" not in flags or "winter_campaign_done_14" not in flags:
                return {"ok": False, "error": "echoes_locked"}
            if action == "echo_start":
                if (x, y) != (1, -8):
                    return {"ok": False, "error": "echoes_not_at_heart"}
                if "abyss_echoes_chapter_1_done" in flags:
                    return {"ok": True, "status": "echoes_completed",
                            "message": "Разлом больше не отвечает. Но в журнале осталась запись о втором пороге."}
                if "abyss_echoes_started" not in flags:
                    flags.append("abyss_echoes_started")
                    await asyncio.to_thread(
                        set_story_progress, user_id, progress["scene"], flags,
                        progress["completed"]
                    )
                return {"ok": True, "status": "echoes_started",
                        "title": "Эхо за пределами Бездны",
                        "message": (
                            "❖ ЭХО ЗА ПРЕДЕЛАМИ БЕЗДНЫ\n\n"
                            "Когда Сердце зимы умолкает, лёд под ногами начинает дрожать. "
                            "За стеной зала проступает тонкая линия света — не голубого, как магия Бездны, "
                            "а серебряного, словно отражение далёкого неба.\n\n"
                            "Из трещины доносится голос: «Ты закрыл дверь, которую я никогда не открывал. "
                            "Теперь найди ту, что была здесь до Башни».\n\n"
                            "След ведёт на восток, к координатам (2, −8). Доберись до разлома и осмотри местность."
                        ), "x": 2, "y": -8}
            if action == "echo_investigate":
                if (x, y) != (2, -8):
                    return {"ok": False, "error": "echoes_not_at_rift"}
                if "abyss_echoes_started" not in flags:
                    return {"ok": False, "error": "echoes_not_started"}
                if "world_found_2_-8" not in flags:
                    return {"ok": False, "error": "echoes_rift_not_found"}
                existing_choice = next((flag for flag in flags if flag.startswith("abyss_echoes_choice:")), None)
                if existing_choice:
                    return {"ok": True, "status": "echoes_choice_saved",
                            "choice": existing_choice.split(":", 1)[1],
                            "message": "Ты уже сделал выбор у разлома. Вернись к Сердцу зимы и передай свидетельство."}
                if choice is None:
                    return {"ok": True, "status": "echoes_choice",
                            "message": (
                                "Внутри разлома мерцают два образа. В одном слышен голос человека, "
                                "который зовёт тебя по имени. В другом видна печать, удерживающая трещину. "
                                "Одновременно коснуться обоих невозможно."
                            ),
                            "choices": [
                                {"id": "listen", "label": "Прислушаться к голосу"},
                                {"id": "seal", "label": "Укрепить печать разлома"},
                            ]}
                if choice == "listen":
                    choice_flag = "abyss_echoes_choice:listen"
                    message = (
                        "Ты позволяешь голосу договорить. За ним открывается воспоминание: "
                        "Эйдрас не создал Источник — он нашёл его след, оставленный задолго до появления королевства. "
                        "На мгновение ты видишь вторую Башню, стоящую по ту сторону неба. "
                        "Голос шепчет: «Свидетель помнит вход. Но только Последний знаменосец видел выход»."
                    )
                elif choice == "seal":
                    choice_flag = "abyss_echoes_choice:seal"
                    message = (
                        "Ты укрепляешь печать, не позволяя голосу проникнуть в мир. "
                        "Серебряная трещина сужается, но на камне остаётся схема второго порога. "
                        "На её краю вырезано предупреждение: «Свидетель помнит вход. Но только Последний знаменосец видел выход»."
                    )
                else:
                    return {"ok": False, "error": "invalid_echoes_choice"}
                flags.append(choice_flag)
                await asyncio.to_thread(
                    set_story_progress, user_id, progress["scene"], flags,
                    progress["completed"]
                )
                return {"ok": True, "status": "echoes_choice_saved",
                        "choice": choice, "message": message}
            if action == "echo_turnin":
                if (x, y) != (1, -8):
                    return {"ok": False, "error": "echoes_not_at_heart"}
                if "abyss_echoes_started" not in flags:
                    return {"ok": False, "error": "echoes_not_started"}
                selected = next((flag for flag in flags if flag.startswith("abyss_echoes_choice:")), None)
                if not selected:
                    return {"ok": False, "error": "echoes_evidence_missing"}
                if "abyss_echoes_chapter_1_done" in flags:
                    return {"ok": True, "status": "echoes_completed",
                            "message": "Первое свидетельство уже сохранено в журнале."}
                granted = await asyncio.to_thread(
                    grant_reward_once, user_id, "abyss_echoes_chapter_1_done",
                    140, 110, item="echo_fragment", item_quantity=1
                )
                if not granted:
                    return {"ok": False, "error": "echoes_already_rewarded"}
                if selected.endswith(":listen"):
                    ending = "Ты записываешь услышанный голос и отмечаешь на карте вторую Башню. Теперь ясно: Источник был лишь следом чего-то гораздо более древнего."
                else:
                    ending = "Печать удерживает разлом, но схема второго порога остаётся у тебя. Теперь ясно: Источник был лишь следом чего-то гораздо более древнего."
                return {"ok": True, "status": "echoes_completed",
                        "title": "Эхо за пределами Бездны",
                        "message": ending + " В журнале открыта новая зацепка: найти Последнего знаменосца.",
                        "xp": 140, "credits": 110, "item": "echo_fragment",
                        "material": "echo_fragment", "material_quantity": 1}
        if action in {"bearer_start", "bearer_meet", "bearer_turnin"}:
            if "abyss_echoes_chapter_1_done" not in flags:
                return {"ok": False, "error": "bearer_locked"}
            if action == "bearer_start":
                if (x, y) != (1, -8):
                    return {"ok": False, "error": "bearer_not_at_heart"}
                if "last_bearer_chapter_done" in flags:
                    return {"ok": True, "status": "bearer_completed",
                            "message": "Знак Последнего знаменосца уже хранится в твоём журнале."}
                if "last_bearer_started" not in flags:
                    flags.append("last_bearer_started")
                    await asyncio.to_thread(
                        set_story_progress, user_id, progress["scene"], flags,
                        progress["completed"]
                    )
                return {"ok": True, "status": "bearer_started",
                        "title": "Последний знаменосец",
                        "message": (
                            "🏴 ПОСЛЕДНИЙ ЗНАМЕНОСЕЦ\n\n"
                            "Осколок Эха вспыхивает серебряным светом. На его поверхности проступает дорога, "
                            "которой нет на карте Бездны. Она ведёт к одинокому рубежу на востоке.\n\n"
                            "Вдалеке стоит фигура в потемневших доспехах. Над ней неподвижно висит знамя без герба. "
                            "Доберись до координат (3, −8), осмотри местность и заговори с незнакомцем."
                        ), "x": 3, "y": -8}
            if action == "bearer_meet":
                if (x, y) != (3, -8):
                    return {"ok": False, "error": "bearer_not_at_rendezvous"}
                if "last_bearer_started" not in flags:
                    return {"ok": False, "error": "bearer_not_started"}
                if "world_found_3_-8" not in flags:
                    return {"ok": False, "error": "bearer_location_missing"}
                saved_choice = next((flag for flag in flags if flag.startswith("last_bearer_choice:")), None)
                if saved_choice:
                    return {"ok": True, "status": "bearer_choice_saved",
                            "choice": saved_choice.split(":", 1)[1],
                            "message": "Знаменосец уже услышал твой вопрос. Вернись к Сердцу зимы и сохрани его знак."}
                if choice is None:
                    first_choice = next((flag.split(":", 1)[1] for flag in flags
                                          if flag.startswith("abyss_echoes_choice:")), "unknown")
                    if first_choice == "listen":
                        greeting = "«Ты услышал голос за гранью. Значит, Порог уже назвал тебя по имени»."
                    else:
                        greeting = "«Ты удержал печать. Значит, Порог пока не смог заговорить через тебя»."
                    return {"ok": True, "status": "bearer_encounter",
                            "message": (
                                "Перед тобой стоит высокий воин в выцветших доспехах. Его лицо скрыто под шлемом, "
                                "а на древке знамени нет ни одного знака. Он не поднимает оружия.\n\n"
                                + greeting + " «Я — Последний знаменосец. Я видел, как Вторая Башня закрылась с другой стороны. "
                                "Спроси то, ради чего пришёл, но помни: каждый ответ открывает только одну дверь»."
                            ),
                            "choices": [
                                {"id": "tower", "label": "Спросить о Второй Башне"},
                                {"id": "exit", "label": "Спросить, кто сумел выйти"},
                            ]}
                if choice == "tower":
                    choice_flag = "last_bearer_choice:tower"
                    message = (
                        "«Вторая Башня не была копией первой. Она удерживала путь наружу, пока первая "
                        "сдерживала то, что шло внутрь. Когда Источник пробудился, обе стороны поменялись местами. "
                        "Теперь Бездна смотрит наружу». Знаменосец снимает с древка серебряную нить."
                    )
                elif choice == "exit":
                    choice_flag = "last_bearer_choice:exit"
                    message = (
                        "«Вышел не король и не хранитель. Вышел тот, кто нёс знамя, когда остальные забыли свои имена. "
                        "Я остался здесь, чтобы путь не исчез. Но теперь он снова зовёт». Знаменосец снимает с древка серебряную нить."
                    )
                else:
                    return {"ok": False, "error": "invalid_bearer_choice"}
                flags.append(choice_flag)
                await asyncio.to_thread(
                    set_story_progress, user_id, progress["scene"], flags,
                    progress["completed"]
                )
                return {"ok": True, "status": "bearer_choice_saved",
                        "choice": choice, "message": message}
            if action == "bearer_turnin":
                if (x, y) != (1, -8):
                    return {"ok": False, "error": "bearer_not_at_heart"}
                if "last_bearer_started" not in flags:
                    return {"ok": False, "error": "bearer_not_started"}
                selected = next((flag for flag in flags if flag.startswith("last_bearer_choice:")), None)
                if not selected:
                    return {"ok": False, "error": "bearer_evidence_missing"}
                if "last_bearer_chapter_done" in flags:
                    return {"ok": True, "status": "bearer_completed",
                            "message": "Знак Последнего знаменосца уже сохранён."}
                granted = await asyncio.to_thread(
                    grant_reward_once, user_id, "last_bearer_chapter_done",
                    220, 160, item="standard_bearer_mark", item_quantity=1
                )
                if not granted:
                    return {"ok": False, "error": "bearer_already_rewarded"}
                ending = (
                    "Ты принимаешь серебряную нить. На мгновение знамя расправляется, и под ним проступает "
                    "силуэт прохода, ведущего за пределы неба. Последний знаменосец исчезает, оставив слова: "
                    "«Когда откроется Внешний Порог, не ищи дверь. Ищи того, кто держит её закрытой»."
                )
                return {"ok": True, "status": "bearer_completed",
                        "title": "Последний знаменосец", "message": ending,
                        "xp": 220, "credits": 160, "item": "standard_bearer_mark",
                        "material": "standard_bearer_mark", "material_quantity": 1}
        if action == "winter_boss":
            if not (winter_event_active() or (
                winter_event_completion_grace_active()
                and "winter_campaign_started_14" in flags
            )):
                return {"ok": False, "error": "winter_event_inactive"}
            if (x, y) != (1, -8):
                return {"ok": False, "error": "winter_boss_not_here"}
            if (campaign_day() < 14 or "winter_campaign_done_13" not in flags
                    or "winter_campaign_started_14" not in flags):
                return {"ok": False, "error": "winter_boss_locked"}
            if "world_found_1_-8" not in flags:
                return {"ok": False, "error": "winter_boss_location_missing"}
            if "winter_final_boss_done" in flags:
                return {"ok": False, "error": "winter_boss_already_defeated"}
            pending_boss = "winter_final_boss_pending"
            if pending_boss not in flags:
                flags.append(pending_boss)
                await asyncio.to_thread(
                    set_story_progress, user_id, progress["scene"], flags,
                    progress["completed"]
                )
            from combat_service import start_world_encounter
            boss_config = {
                "name": "Сердце зимы — Первородный холод",
                "hp_multiplier": 2.5, "damage_multiplier": 0.72, "armor": 7,
                "loot_tier": "rare", "boss": True,
                "special": "Гнев ледяного сердца", "special_multiplier": 1.9,
                "trait": "phase", "phase_threshold": 0.5,
                "phase_damage_bonus": 5, "phase_armor_bonus": 2,
                "phase_label": "Пробуждение первородного холода",
                "phase_effect": "frenzy", "phase_frenzy_every": 2,
                "phase_frenzy_bonus": 6, "is_winter_boss": True,
                "extra_items": {"snowflake_shard": 5, "winter_heart": 1},
                "extra_flags": ["winter_final_boss_done"],
            }
            started = await start_world_encounter(
                user_id, pending_boss, "winter_final_boss_reward",
                xp_reward=220, credit_reward=180, enemy_config=boss_config,
            )
            if not started["ok"]:
                return started
            return {"ok": True, "status": "world_battle",
                    "message": "❄️ СЕРДЦЕ ЗИМЫ ПРОБУДИЛОСЬ\n\nЛедяная оболочка раскалывается. Изнутри поднимается древняя сущность — Первородный холод. Маяк за спиной вспыхивает, но его свет едва сдерживает бурю. Победи существо, чтобы завершить зимнюю кампанию.",
                    "battle_state": started["state"], "winter_boss": True}

        if action in {"winter_enter", "winter_resolve", "winter_quest_start", "winter_quest_turnin", "winter_chapter_start", "winter_chapter"}:
            if action in {"winter_quest_turnin", "winter_chapter"}:
                if not (winter_event_active() or winter_event_completion_grace_active()):
                    return {"ok": False, "error": "winter_event_inactive"}
            elif not winter_event_active():
                return {"ok": False, "error": "winter_event_inactive"}
            if (x, y) != (0, -2):
                return {"ok": False, "error": "winter_sanctuary_not_here"}
            pending_flag = "winter_sanctuary_pending"
            done_flag = "winter_sanctuary_done"
            winter_message = (
                "❄️ ЗАТЕРЯННОЕ ЗИМНЕЕ СВЯТИЛИЩЕ\n\n"
                "Ледяные колонны уходят в темноту. В центре зала стоит древний маяк, "
                "погасший ещё до падения Эйдраса. Под его основанием мерцает алтарь, "
                "покрытый рунами. Ты чувствуешь, как осколки зимней магии откликаются "
                "на твоё присутствие.\n\n"
                "Выбери, к чему прикоснуться."
            )
            winter_choices = [
                {"id": "light_beacon", "label": "🔥 Зажечь древний маяк"},
                {"id": "touch_altar", "label": "💠 Коснуться ледяного алтаря"},
            ]
            if action == "winter_quest_start":
                if done_flag not in flags:
                    return {"ok": False, "error": "winter_sanctuary_not_awakened"}
                if "winter_quest_done" in flags:
                    return {"ok": True, "status": "winter_quest_done", "message": "Следы ледяного дозора уже восстановлены."}
                if "winter_quest_started" not in flags:
                    flags.append("winter_quest_started")
                    await asyncio.to_thread(set_story_progress, user_id, progress["scene"], flags, progress["completed"])
                return {"ok": True, "status": "winter_quest_started", "message": "📜 СЛЕДЫ ЛЕДЯНОГО ДОЗОРА\n\nКогда маяк вспыхнул, в его основании проявилась карта старого дозора. Два сигнальных знака всё ещё скрыты под снегом. Найди их на северном перевале (0, −4) и у ледяной тропы (1, −4), затем вернись к маяку."}
            if action == "winter_quest_turnin":
                if "winter_quest_started" not in flags or "winter_quest_done" in flags:
                    return {"ok": False, "error": "winter_quest_unavailable"}
                required = ["world_found_0_-4", "world_found_1_-4"]
                if any(marker not in flags for marker in required):
                    return {"ok": False, "error": "winter_quest_steps_incomplete"}
                granted = await asyncio.to_thread(
                    grant_reward_once, user_id, "winter_quest_done", 80, 60,
                    item="snowflake_shard", item_quantity=3,
                )
                if not granted:
                    return {"ok": False, "error": "winter_quest_already_rewarded"}
                return {"ok": True, "status": "winter_quest_completed", "message": "✨ ДВА СИГНАЛА ВОССТАНОВЛЕНЫ\n\nСтарый дозор снова виден на карте Бездны. Из-под снега проступает знак, указывающий на источник ледяной бури.", "xp": 80, "credits": 60, "item_quantity": 3}
            if action == "winter_chapter_start":
                if "winter_quest_done" not in flags:
                    return {"ok": False, "error": "winter_campaign_locked"}
                chapter = next_campaign_chapter(flags)
                if chapter is None:
                    return {"ok": False, "error": "winter_campaign_waiting"}
                started_flag = f"winter_campaign_started_{chapter['day']}"
                if started_flag not in flags:
                    flags.append(started_flag)
                    await asyncio.to_thread(
                        set_story_progress, user_id, progress["scene"], flags,
                        progress["completed"]
                    )
                return {"ok": True, "status": "winter_chapter_started",
                        "chapter": chapter["day"], "title": chapter["title"],
                        "message": chapter["story"], "task": chapter["task"],
                        "x": chapter["x"], "y": chapter["y"]}
            if action == "winter_chapter":
                if not (winter_event_active() or winter_event_completion_grace_active()):
                    return {"ok": False, "error": "winter_event_inactive"}
                if (x, y) != (0, -2):
                    return {"ok": False, "error": "winter_sanctuary_not_here"}
                if "winter_quest_done" not in flags:
                    return {"ok": False, "error": "winter_campaign_locked"}
                chapter = next_campaign_chapter(flags)
                if chapter is None:
                    return {"ok": False, "error": "winter_campaign_waiting"}
                if f"winter_campaign_started_{chapter['day']}" not in flags:
                    return {"ok": False, "error": "winter_chapter_not_started",
                            "chapter": chapter["day"], "title": chapter["title"]}
                target_flag = f"world_found_{chapter['x']}_{chapter['y']}"
                if target_flag not in flags:
                    return {"ok": False, "error": "winter_chapter_location_missing",
                            "chapter": chapter["day"], "x": chapter["x"], "y": chapter["y"],
                            "task": chapter["task"]}
                if chapter["day"] == 14 and "winter_final_boss_done" not in flags:
                    return {"ok": False, "error": "winter_final_boss_required",
                            "chapter": 14, "task": "Сначала победи Сердце зимы в ледяном зале."}
                done_flag = f"winter_campaign_done_{chapter['day']}"
                granted = await asyncio.to_thread(
                    grant_reward_once, user_id, done_flag, chapter["xp"],
                    chapter["credits"], item="snowflake_shard",
                    item_quantity=chapter["shards"],
                )
                if not granted:
                    return {"ok": False, "error": "winter_chapter_already_claimed"}
                return {"ok": True, "status": "winter_chapter_completed",
                        "chapter": chapter["day"], "title": chapter["title"],
                        "message": chapter["story"], "xp": chapter["xp"],
                        "credits": chapter["credits"], "shards": chapter["shards"]}
            if action == "winter_enter":
                if done_flag in flags:
                    return {"ok": True, "status": "winter_done",
                            "message": "Маяк снова горит. Святилище сохранило память о твоём выборе."}
                if pending_flag not in flags:
                    flags.append(pending_flag)
                    await asyncio.to_thread(
                        set_story_progress, user_id, progress["scene"], flags,
                        progress["completed"]
                    )
                return {"ok": True, "status": "winter_event",
                        "message": winter_message, "choices": winter_choices}
            if pending_flag not in flags or done_flag in flags:
                return {"ok": False, "error": "winter_event_unavailable"}
            outcomes = {
                "light_beacon": ("Маяк вспыхивает золотым светом. Из ледяных стен осыпаются два чистых снежных осколка.", 35, 25, 2),
                "touch_altar": ("Алтарь отвечает тихим звоном. В ладони остаётся один плотный осколок древней зимней магии.", 45, 15, 1),
            }
            outcome = outcomes.get(choice)
            if outcome is None:
                return {"ok": False, "error": "invalid_winter_choice"}
            message, xp_reward, credit_reward, shard_quantity = outcome
            granted = await asyncio.to_thread(
                grant_reward_once, user_id, done_flag, xp_reward, credit_reward,
                item="snowflake_shard", item_quantity=shard_quantity,
                extra_flags=[f"winter_sanctuary_choice:{choice}"],
                remove_flags=[pending_flag],
            )
            if not granted:
                return {"ok": False, "error": "winter_event_already_rewarded"}
            return {"ok": True, "status": "winter_resolved", "message": message,
                    "xp": xp_reward, "credits": credit_reward,
                    "item": "snowflake_shard", "item_quantity": shard_quantity}

        if action == "trap":
            trap = coordinate_trap(x, y)
            done_flag = f"world_trap_done_{key}"
            pending_flag = f"world_trap_pending_{key}"
            if not trap:
                return {"ok": False, "error": "trap_not_found"}
            if done_flag in flags:
                return {"ok": True, "status": "trap_done",
                        "message": "Механизм уже обезврежен. Здесь больше нет опасности."}
            if pending_flag not in flags:
                flags.append(pending_flag)
                await asyncio.to_thread(
                    set_story_progress, user_id, progress["scene"], flags,
                    progress["completed"]
                )
            return {"ok": True, "status": "trap",
                    "message": f"⚠️ ОБНАРУЖЕНА ЛОВУШКА: {trap['name']}\n\n{trap['description']}\n\nВыбери способ обезвреживания. При неудаче механизм нанесёт урон: {trap['hp_damage']} HP.",
                    "trap": trap}

        if action == "resolve_trap":
            trap = coordinate_trap(x, y)
            pending_flag = f"world_trap_pending_{key}"
            done_flag = f"world_trap_done_{key}"
            if not trap or done_flag in flags or pending_flag not in flags:
                return {"ok": False, "error": "trap_unavailable"}
            if choice not in {"careful", "swift"}:
                return {"ok": False, "error": "invalid_trap_choice"}
            success = coordinate_trap_disarm_success(x, y, choice)
            if success:
                granted = await asyncio.to_thread(
                    grant_reward_once, user_id, done_flag,
                    trap["xp"], trap["credits"],
                    item=trap["material"],
                    item_quantity=trap["material_quantity"],
                    remove_flags=[pending_flag],
                )
                if not granted:
                    return {"ok": False, "error": "trap_already_resolved"}
                return {"ok": True, "status": "trap_disarmed",
                        "message": f"✅ ЛОВУШКА ОБЕЗВРЕЖЕНА\n\n{trap['name']} отключена без срабатывания. Ты забираешь материалы из механизма.",
                        "xp": trap["xp"], "credits": trap["credits"],
                        "material": trap["material"],
                        "material_quantity": trap["material_quantity"]}
            applied = await asyncio.to_thread(
                resolve_world_event_once, user_id, done_flag,
                credits_loss=0, remove_flags=[pending_flag],
                hp_damage=trap["hp_damage"],
            )
            if applied is None:
                return {"ok": False, "error": "trap_already_resolved"}
            return {"ok": True, "status": "trap_failed",
                    "message": "💥 ЛОВУШКА СРАБОТАЛА\n\nМеханизм ударил тебя прежде, чем удалось его отключить. Ты получил урон, но сумел выбраться.",
                    "hp_damage": trap["hp_damage"]}

        if action == "chest":
            chest = coordinate_chest(x, y)
            done_flag = f"world_chest_done_{key}"
            pending_flag = f"world_chest_pending_{key}"
            if not chest:
                return {"ok": False, "error": "chest_not_found"}
            if done_flag in flags:
                return {"ok": True, "status": "chest_done",
                        "message": "Сундук уже опустошён. Внутри больше ничего не осталось."}
            if pending_flag not in flags:
                flags.append(pending_flag)
                await asyncio.to_thread(
                    set_story_progress, user_id, progress["scene"], flags,
                    progress["completed"]
                )
            key_hint = (f"\n\nДля открытия требуется: {chest['required_key_name']}." if chest.get("required_key") else "\n\nЗамок не требуется — сундук можно открыть сразу.")
            return {"ok": True, "status": "chest_discovered",
                    "message": f"🎁 ОБНАРУЖЕН СУНДУК: {chest['name']}\n\n{chest['description']}{key_hint}",
                    "chest": chest}

        if action == "open_chest":
            chest = coordinate_chest(x, y)
            pending_flag = f"world_chest_pending_{key}"
            done_flag = f"world_chest_done_{key}"
            if not chest or done_flag in flags or pending_flag not in flags:
                return {"ok": False, "error": "chest_unavailable"}
            required_key = chest.get("required_key")
            required_key_name = chest.get("required_key_name") or (ITEMS.get(required_key, {}).get("name") if required_key else None)
            owned_items = await asyncio.to_thread(get_inventory, user_id)
            if required_key and required_key not in owned_items:
                return {"ok": False, "error": "missing_chest_key",
                        "required_key": required_key,
                        "required_key_name": required_key_name}
            reward = coordinate_chest_reward(x, y, chest["id"])
            bonus_item = reward["bonus_item"]
            if bonus_item in owned_items and ITEMS[bonus_item].get("type") not in {"material", "consumable"}:
                bonus_item = "health_potion"
            if bonus_item == reward["material"]:
                bonus_item = "health_potion"
            granted = await asyncio.to_thread(
                grant_reward_once, user_id, done_flag, reward["xp"],
                reward["credits"], item=reward["material"],
                item_quantity=reward["material_quantity"],
                extra_items={bonus_item: reward["bonus_quantity"]},
                remove_flags=[pending_flag],
                consume_item=required_key,
            )
            if not granted:
                return {"ok": False, "error": "chest_already_opened"}
            return {"ok": True, "status": "chest_opened",
                    "message": f"🎉 СУНДУК ОТКРЫТ!\n\nВнутри ты обнаружил ценные припасы.",
                    "xp": reward["xp"], "credits": reward["credits"],
                    "material": reward["material"],
                    "material_quantity": reward["material_quantity"],
                    "bonus_item": bonus_item,
                    "bonus_name": ITEMS[bonus_item]["name"],
                    "bonus_quantity": reward["bonus_quantity"],
                    "loot_tier": reward["loot_tier"],
                    "loot_tier_label": reward["loot_tier_label"]}

        if action == "force_open_chest":
            chest = coordinate_chest(x, y)
            pending_flag = f"world_chest_pending_{key}"
            done_flag = f"world_chest_done_{key}"
            if not chest or not chest.get("required_key") or done_flag in flags or pending_flag not in flags:
                return {"ok": False, "error": "chest_unavailable"}
            chances = {"locked": 25, "ancient": 10, "cursed": 5}
            chance = chances.get(chest["id"], 0)
            if random.randint(1, 100) > chance:
                if chest["id"] == "cursed":
                    expires = int(__import__("time").time()) + 1800
                    flags = [f for f in flags if not f.startswith("world_curse_until_")]
                    flags.append(f"world_curse_until_{expires}")
                    await asyncio.to_thread(set_story_progress, user_id, progress["scene"], flags, progress["completed"])
                    return {"ok": True, "status": "chest_curse", "message": "☠️ ПРОКЛЯТИЕ СРАБОТАЛО! Атака и защита снижены на 15% на 30 минут. Печать снятия проклятия позволит снять эффект раньше."}
                damage = random.randint(10, 20) if chest["id"] == "locked" else random.randint(20, 30)
                await asyncio.to_thread(resolve_world_event_once, user_id, f"world_chest_risk_{key}_{__import__('time').time_ns()}", hp_damage=damage)
                return {"ok": True, "status": "chest_injury", "hp_damage": damage,
                        "message": f"⚠️ Замок не поддался. Механизм ударил тебя: −{damage} HP. Сундук остался закрытым — можно попробовать позже."}
            owned_items = await asyncio.to_thread(get_inventory, user_id)
            reward = coordinate_chest_reward(x, y, chest["id"])
            bonus_item = reward["bonus_item"]
            if bonus_item in owned_items and ITEMS[bonus_item].get("type") not in {"material", "consumable"}:
                bonus_item = "health_potion"
            if bonus_item == reward["material"]:
                bonus_item = "health_potion"
            granted = await asyncio.to_thread(
                grant_reward_once, user_id, done_flag, reward["xp"], reward["credits"],
                item=reward["material"], item_quantity=reward["material_quantity"],
                extra_items={bonus_item: reward["bonus_quantity"]}, remove_flags=[pending_flag]
            )
            if not granted:
                return {"ok": False, "error": "chest_already_opened"}
            return {"ok": True, "status": "chest_opened",
                    "message": "🎉 НЕВЕРОЯТНО! Тебе удалось вскрыть замок без ключа.",
                    "xp": reward["xp"], "credits": reward["credits"],
                    "material": reward["material"], "material_quantity": reward["material_quantity"],
                    "bonus_item": bonus_item, "bonus_name": ITEMS[bonus_item]["name"],
                    "bonus_quantity": reward["bonus_quantity"],
                    "loot_tier_label": reward["loot_tier_label"]}

        if action == "remove_curse":
            curse_flag = next((f for f in flags if f.startswith("world_curse_until_")), None)
            if not curse_flag:
                return {"ok": False, "error": "no_active_curse"}
            curse_until = int(curse_flag.rsplit("_", 1)[-1])
            if curse_until <= int(__import__("time").time()):
                flags = [flag for flag in flags if flag != curse_flag]
                await asyncio.to_thread(set_story_progress, user_id, progress["scene"], flags, progress["completed"])
                return {"ok": False, "error": "no_active_curse"}
            owned_items = await asyncio.to_thread(get_inventory, user_id)
            if "cursed_sigil" not in owned_items:
                return {"ok": False, "error": "missing_curse_sigil"}
            marker = f"world_curse_removed_{__import__('time').time_ns()}"
            removed = await asyncio.to_thread(
                grant_reward_once, user_id, marker, 0, 0,
                consume_item="cursed_sigil", remove_flags=[curse_flag]
            )
            if not removed:
                return {"ok": False, "error": "missing_curse_sigil"}
            return {"ok": True, "status": "curse_removed",
                    "message": "🔮 Печать поглотила проклятие. Атака и защита восстановлены."}

        if action == "rest":
            if (x, y) != (0, 0):
                return {"ok": False, "error": "rest_not_here"}
            result = await asyncio.to_thread(rest_player, user_id, 20, 40)
            if not result["ok"]:
                return result
            return {
                "ok": True, "status": "rested",
                "message": f"Ты отдохнул в Пепельной деревне. Восстановлено {result['healed']} HP за {result['credits_spent']} кредитов.",
                "hp": result["current_hp"], "max_hp": result["max_hp"],
                "credits": -result["credits_spent"],
            }

        if action == "search":
            reward_flag = f"world_found_{key}"
            if reward_flag in flags:
                return {"ok": True, "status": "already_searched",
                        "message": "Ты уже исследовал эту местность. Новых припасов не осталось."}
            reward = coordinate_search_reward(x, y)
            territory_effect = await asyncio.to_thread(
                get_territory_control_effect, user_id, region_for_coordinates(x, y)["id"]
            )
            if territory_effect["loot_bonus_percent"]:
                bonus = territory_effect["loot_bonus_percent"]
                reward["xp"] += reward["xp"] * bonus // 100
                reward["credits"] += reward["credits"] * bonus // 100
            extra_flags = (
                ["world_looted_sunken_archive", "story_archive_echo_seen"]
                if (x, y) == (0, 1) else []
            )
            owned_items = await asyncio.to_thread(get_inventory, user_id)
            bonus_item = reward["bonus_item"]
            bonus_quantity = reward["bonus_quantity"]
            if bonus_item in owned_items and ITEMS[bonus_item].get("type") not in {"material", "consumable"}:
                bonus_item = "health_potion"
                bonus_quantity = 1
            if bonus_item == reward["material"]:
                bonus_item = "health_potion"
                bonus_quantity = 1
            cache_bonus_flag = f"world_cache_bonus_{key}_{bonus_item}_{bonus_quantity}"
            granted = await asyncio.to_thread(
                grant_reward_once, user_id, reward_flag, reward["xp"],
                reward["credits"], item=reward["material"],
                item_quantity=reward["material_quantity"],
                extra_items={bonus_item: bonus_quantity},
                extra_flags=[*extra_flags, cache_bonus_flag]
            )
            if not granted:
                return {"ok": True, "status": "already_searched",
                        "message": "Эта находка уже была получена."}
            try:
                await asyncio.to_thread(record_onboarding_event, user_id, "first_adventure_started")
            except Exception:
                pass
            try:
                await asyncio.to_thread(record_onboarding_event, user_id, "first_discovery")
            except Exception:
                pass
            alpha_result = await asyncio.to_thread(record_alpha_test_activity, user_id, "search")
            if (x, y) == (0, 1):
                discovery_message = (
                    "🌊 ЗАТОНУВШИЙ АРХИВ\n\n"
                    "Под слоем ила ты находишь запечатанный ящик хранителей. "
                    "Печать трескается, когда ты подносишь к ней ладонь со шрамом. "
                    "Внутри лежит обгоревшая страница — та самая, которую Марта "
                    "считала спрятанной в воде.\n\n"
                    "На странице перечислены три сигнальных поста. Напротив первого "
                    "стоит отметка: «Погашен изнутри». Напротив второго — "
                    "«Эвакуация завершена». Третья строка выскоблена, но под ней "
                    "проявляется надпись твоим почерком: «Не впускать того, кто "
                    "вернётся вместо меня».\n\n"
                    "Из глубины архива отвечает голос Элиана: «Теперь они знают, "
                    "что ты нашёл страницу. Не отдавай её первому, кто назовёт "
                    "тебя наследником».\n\n"
                    "Ты забираешь страницу. Отнеси её Марте и продолжай собирать "
                    "свидетельства трёх огней."
                )
            else:
                discovery_message = (
                    "Ты обнаружил тайник. Качество находок: "
                    + reward["loot_tier_label"].lower() + "."
                )
            bonus_name = ITEMS[bonus_item]["name"]
            discovery = {
                "container": reward["container"],
                "description": reward["container_description"],
                "image": reward["container_image"],
                "loot_tier": reward["loot_tier"],
                "loot_tier_label": reward["loot_tier_label"],
                "loot": [
                    {"id": reward["material"], "name": ITEMS[reward["material"]]["name"],
                     "quantity": reward["material_quantity"]},
                    {"id": bonus_item, "name": bonus_name, "quantity": bonus_quantity},
                ],
            }
            return {"ok": True, "status": "searched",
                    "message": discovery_message,
                    "xp": reward["xp"], "credits": reward["credits"],
                    "loot_tier": reward["loot_tier"],
                    "loot_tier_label": reward["loot_tier_label"],
                    "material": reward["material"],
                    "material_quantity": reward["material_quantity"],
                    "bonus_item": bonus_item, "bonus_name": bonus_name,
                    "bonus_quantity": bonus_quantity,
                    "discovery": discovery,
                    "alpha_rewards": alpha_result.get("earned", [])}

        if action in {"event", "resolve_event"}:
            pending_prefix = f"world_pending_{key}_"
            if action == "event":
                pending = next((flag for flag in flags if flag.startswith(pending_prefix)), None)
                if pending:
                    try:
                        event_index = int(pending[len(pending_prefix):].split("_", 1)[0])
                    except (TypeError, ValueError):
                        event_index = -1
                    if 0 <= event_index < len(COORDINATE_EVENTS):
                        event = COORDINATE_EVENTS[event_index]
                        return {"ok": True, "status": "event",
                                "message": event[0], "choice_label": event[1],
                                "choices": [{"id": item[0], "label": item[1]} for item in COORDINATE_EVENT_CHOICES.get(event_index, [])]}
                route = next(
                    (flag.split(":", 1)[1] for flag in flags if flag.startswith("story_memory_route:")),
                    None,
                )
                route_pending = f"story_route_pending:{route}" if route else None
                route_done = f"story_route_event_done:{route}" if route else None
                followup_pending = f"story_route_followup_pending:{route}" if route else None
                followup_done = f"story_route_followup_done:{route}" if route else None
                followup_unlocked = f"story_route_followup_unlocked:{route}" if route else None
                route_followups = {
                    "elian": {
                        "message": "ЗАПИСЬ СВИДЕТЕЛЯ\n\nЗнак Элиана приводит к запечатанной двери архива. За ней слышны два голоса, произносящие одну и ту же фразу разными голосами. Один принадлежит Элиану. Второй — тебе, но старше на много лет. Дверь можно открыть вместе с Элианом или сначала проверить следы.",
                        "choices": [
                            {"id": "open_with_elian", "label": "Открыть дверь вместе с Элианом"},
                            {"id": "inspect_traces", "label": "Сначала изучить следы"},
                        ],
                    },
                    "solo": {
                        "message": "ЗАЛ БЕЗ ДВЕРЕЙ\n\nПод лестницей ты находишь круглую комнату без выхода. На полу — карта, нарисованная твоим почерком, но с маршрутом, которого ты ещё не проходил. В центре лежит ключ без зубцов. Можно забрать его или оставить на месте и запомнить схему.",
                        "choices": [
                            {"id": "take_key", "label": "Забрать ключ без зубцов"},
                            {"id": "memorize_map", "label": "Запомнить карту и оставить ключ"},
                        ],
                    },
                    "hunted": {
                        "message": "ТРИ ЛОЖНЫЕ МЕТКИ\n\nНа стенах появляются три одинаковых знака. Один ведёт к охотнику, второй — к пустому посту, третий — обратно к деревне. Это проверка: двойник ждёт, что ты выберешь самый громкий след. У тебя есть время проверить знаки или заманить его на ложный маршрут.",
                        "choices": [
                            {"id": "verify_marks", "label": "Проверить все три метки"},
                            {"id": "bait_hunter", "label": "Заманить охотника на ложный след"},
                        ],
                    },
                }
                if followup_pending and followup_pending in flags:
                    followup_data = route_followups.get(route)
                    if followup_data:
                        return {"ok": True, "status": "event",
                                "message": followup_data["message"],
                                "choice_label": "Выбери, как поступить:",
                                "choices": followup_data["choices"]}
                if (
                    route in route_followups
                    and (x, y) == (0, 1)
                    and followup_unlocked in flags
                    and followup_done not in flags
                ):
                    flags.append(followup_pending)
                    await asyncio.to_thread(
                        set_story_progress, user_id, progress["scene"], flags,
                        progress["completed"]
                    )
                    followup_data = route_followups[route]
                    return {"ok": True, "status": "event",
                            "message": followup_data["message"],
                            "choice_label": "Выбери, как поступить:",
                            "choices": followup_data["choices"]}
                third_stage_pending = f"story_route_third_pending:{route}" if route else None
                third_stage_done = f"story_route_third_done:{route}" if route else None
                third_stage = {
                    "elian": {
                        "message": "КОМНАТА СВИДЕТЕЛЯ\n\nПустая запись начинает проявляться, когда рядом оказываются две печати: твоя и Элиана. На странице проступает момент выхода из Башни, но лицо свидетеля закрыто короной. Элиан предлагает сохранить запись у себя или позволить ему прочесть её первым.",
                        "choices": [
                            {"id": "seal_record", "label": "Запечатать запись и сохранить тайну"},
                            {"id": "let_elian_read", "label": "Позволить Элиану прочесть запись"},
                        ],
                    },
                    "solo": {
                        "message": "ПЛОЩАДКА ПЕРВОГО ЯРУСА\n\nТайный маршрут выводит к каменной площадке над пропастью. На стене два прохода: один отмечен твоим знаком, второй — знаком, которого нет ни в одном журнале. Можно открыть личный путь или изучить неизвестную отметку.",
                        "choices": [
                            {"id": "open_personal_gate", "label": "Открыть проход по своему знаку"},
                            {"id": "study_unknown_mark", "label": "Изучить неизвестную отметку"},
                        ],
                    },
                    "hunted": {
                        "message": "ОТРАЖЕНИЕ ОХОТНИКА\n\nНа площадке появляется силуэт двойника. Он не нападает: между вами остаётся защитный круг из пепла. Ты замечаешь, что силуэт повторяет движения с задержкой. Можно подготовить безопасную засаду или разорвать контакт и скрыть маршрут.",
                        "choices": [
                            {"id": "prepare_ambush", "label": "Подготовить засаду и изучить его движения"},
                            {"id": "break_contact", "label": "Разорвать контакт и скрыть след"},
                        ],
                    },
                }
                if third_stage_pending and third_stage_pending in flags:
                    third_data = third_stage.get(route)
                    if third_data:
                        return {"ok": True, "status": "event",
                                "message": third_data["message"],
                                "choice_label": "Выбери, как поступить:",
                                "choices": third_data["choices"]}
                if (
                    route in third_stage
                    and (x, y) == (0, 1)
                    and followup_done in flags
                    and third_stage_done not in flags
                ):
                    flags.append(third_stage_pending)
                    await asyncio.to_thread(
                        set_story_progress, user_id, progress["scene"], flags,
                        progress["completed"]
                    )
                    third_data = third_stage[route]
                    return {"ok": True, "status": "event",
                            "message": third_data["message"],
                            "choice_label": "Выбери, как поступить:",
                            "choices": third_data["choices"]}
                route_sites = {
                    "elian": {
                        "seal_record": {
                            "position": (1, 1),
                            "message": "ХРАНИЛИЩЕ СВИДЕТЕЛЯ\n\nЗапечатанная дверь открывается только на ширину ладони. За ней — ниша с королевской печатью и пустая маска свидетеля. Ты можешь войти и проверить нишу или оставить печать нетронутой, забрав только оттиск.",
                            "choices": [
                                {"id": "enter_vault", "label": "Войти в хранилище"},
                                {"id": "take_imprint", "label": "Снять оттиск и не тревожить печать"},
                            ],
                        },
                        "let_elian_read": {
                            "position": (1, 1),
                            "message": "ХРАНИЛИЩЕ СВИДЕТЕЛЯ\n\nЭлиан узнаёт символ на двери и просит позволить ему открыть нишу. Внутри лежит голосовая пластина с последними словами свидетеля. Можно прослушать её вместе или передать пластину Элиану для расшифровки.",
                            "choices": [
                                {"id": "listen_together", "label": "Прослушать пластину вместе"},
                                {"id": "give_plate_elian", "label": "Передать пластину Элиану"},
                            ],
                        },
                    },
                    "solo": {
                        "open_personal_gate": {
                            "position": (0, 2),
                            "message": "ГАЛЕРЕЯ БЕЗ ИМЁН\n\nЛичный проход приводит в зал, где на стенах высечены десятки маршрутов. Твой знак открывает одну из каменных ниш. Внутри лежит компас без стрелки и схема обхода первого яруса.",
                            "choices": [
                                {"id": "claim_compass", "label": "Забрать компас без стрелки"},
                                {"id": "copy_route", "label": "Скопировать схему и оставить компас"},
                            ],
                        },
                        "study_unknown_mark": {
                            "position": (0, 2),
                            "message": "ГАЛЕРЕЯ БЕЗ ИМЁН\n\nНеизвестная отметка совпадает с кладкой под полом. Ты находишь скрытую надпись строителя: «Башня строилась не вверх, а вокруг того, что должно было остаться внутри». Каменная панель предлагает два способа сохранить открытие.",
                            "choices": [
                                {"id": "take_rubbing", "label": "Снять копию надписи"},
                                {"id": "open_panel", "label": "Открыть скрытую панель"},
                            ],
                        },
                    },
                    "hunted": {
                        "prepare_ambush": {
                            "position": (-1, 1),
                            "message": "ЗЕРКАЛЬНАЯ ЛОВУШКА\n\nТри плиты повторяют твои движения с разной задержкой. Подготовленная ловушка срабатывает не на тебя, а на отражение двойника. Теперь можно изучить оставшийся след или отключить механизм, чтобы не привлечь других охотников.",
                            "choices": [
                                {"id": "study_hunter_trace", "label": "Изучить след двойника"},
                                {"id": "disable_mirror", "label": "Отключить зеркальный механизм"},
                            ],
                        },
                        "break_contact": {
                            "position": (-1, 1),
                            "message": "ЗЕРКАЛЬНАЯ ЛОВУШКА\n\nТы добираешься до зеркальных плит обходным путём. Они показывают пустой коридор, хотя за стеклом кто-то стоит. Можно стереть свой след с поверхности или оставить ложный сигнал для следующего преследования.",
                            "choices": [
                                {"id": "erase_reflection", "label": "Стереть своё отражение"},
                                {"id": "leave_false_signal", "label": "Оставить ложный сигнал"},
                            ],
                        },
                    },
                }
                site_pending = next(
                    (flag for flag in flags if flag.startswith("story_route_site_pending:")),
                    None,
                )
                if site_pending:
                    _, site_route, site_choice = site_pending.split(":", 2)
                    site_data = route_sites.get(site_route, {}).get(site_choice)
                    if site_data and (x, y) == site_data["position"]:
                        return {"ok": True, "status": "event",
                                "message": site_data["message"],
                                "choice_label": "Выбери, как исследовать место:",
                                "choices": site_data["choices"]}
                for site_route, branches in route_sites.items():
                    for branch_choice, site_data in branches.items():
                        pending_flag = f"story_route_site_pending:{site_route}:{branch_choice}"
                        done_flag = f"story_route_site_done:{site_route}:{branch_choice}"
                        outcome_flag = f"story_route_third_outcome:{site_route}:{branch_choice}"
                        if (
                            outcome_flag in flags
                            and (x, y) == site_data["position"]
                            and done_flag not in flags
                        ):
                            flags.append(pending_flag)
                            await asyncio.to_thread(
                                set_story_progress, user_id, progress["scene"], flags,
                                progress["completed"]
                            )
                            return {"ok": True, "status": "event",
                                    "message": site_data["message"],
                                    "choice_label": "Выбери, как исследовать место:",
                                    "choices": site_data["choices"]}
                # A completed branch landmark can reveal one deeper chamber.
                depth_sites = {
                    "elian": {"position": (1, 1), "title": "ЗАЛ ПОСЛЕДНЕГО СВИДЕТЕЛЯ",
                        "message": "ЗАЛ ПОСЛЕДНЕГО СВИДЕТЕЛЯ\n\nЗа нишей хранилища обнаруживается узкий зал. На полу лежит королевская маска, а на стене — три отпечатка одной ладони: до Исчезновения, во время него и после. Из темноты доносится голос: «Свидетель видел не того, кто вышел. Он видел того, кто вернулся». Можно снять слепок с отпечатка или оставить метку Элиану.",
                        "choices": [{"id": "copy_handprint", "label": "Снять слепок с отпечатка"}, {"id": "mark_for_elian", "label": "Оставить метку Элиану"}]},
                    "solo": {"position": (0, 2), "title": "НИЖНЯЯ КАРТА БАШНИ",
                        "message": "НИЖНЯЯ КАРТА БАШНИ\n\nПод галереей открывается карта не этажей, а пустот между ними. Один маршрут ведёт к сердцу первого яруса, другой обрывается у комнаты, которой нет на плане. Ты можешь закрепить безопасный путь или исследовать неизвестный участок.",
                        "choices": [{"id": "secure_route", "label": "Закрепить безопасный маршрут"}, {"id": "trace_unknown", "label": "Исследовать неизвестный участок"}]},
                    "hunted": {"position": (-1, 1), "title": "ГНЕЗДО ОХОТНИКА",
                        "message": "ГНЕЗДО ОХОТНИКА\n\nЗа зеркальными плитами скрыта камера наблюдения. На стенах десятки отражений, но ни одно не повторяет тебя полностью. В центре — след недавней борьбы: двойник тоже пытался уничтожить это место. Можно разрушить линзу слежения или изучить оставленный им знак.",
                        "choices": [{"id": "shatter_lens", "label": "Разрушить линзу слежения"}, {"id": "study_mark", "label": "Изучить знак двойника"}, {"id": "challenge_echo", "label": "Вызвать Охотника на бой"}]},
                }
                depth_pending = next((flag for flag in flags if flag.startswith("story_route_depth_pending:")), None)
                if depth_pending:
                    depth_route = depth_pending.split(":", 1)[1]
                    depth_data = depth_sites.get(depth_route)
                    if depth_data and (x, y) == depth_data["position"]:
                        return {"ok": True, "status": "event", "message": depth_data["message"],
                                "choice_label": "Реши, что сделать с открытием:", "choices": depth_data["choices"]}
                for depth_route, depth_data in depth_sites.items():
                    site_done = any(flag.startswith(f"story_route_site_done:{depth_route}:") for flag in flags)
                    depth_done = f"story_route_depth_done:{depth_route}"
                    if site_done and depth_done not in flags and (x, y) == depth_data["position"]:
                        pending_flag = f"story_route_depth_pending:{depth_route}"
                        flags.append(pending_flag)
                        await asyncio.to_thread(set_story_progress, user_id, progress["scene"], flags, progress["completed"])
                        return {"ok": True, "status": "event", "message": depth_data["message"],
                                "choice_label": "Реши, что сделать с открытием:", "choices": depth_data["choices"]}
                guardian_aftermath_pending = "story_guardian_aftermath_pending:hunted"
                if (
                    (x, y) == (-1, 1)
                    and "story_route_guardian_done:hunted" in flags
                    and "story_guardian_aftermath_done:hunted" not in flags
                ):
                    if guardian_aftermath_pending not in flags:
                        flags.append(guardian_aftermath_pending)
                        await asyncio.to_thread(
                            set_story_progress, user_id, progress["scene"], flags,
                            progress["completed"]
                        )
                    return {
                        "ok": True, "status": "event",
                        "message": "ПОСЛЕДНЯЯ МАСКА ОХОТНИКА\n\nКогда Охотник-отражение падает, его маска не разбивается. Под ней оказывается твоё лицо — но без коронного шрама. На внутренней стороне выгравировано: «Я был создан не вместо тебя. Я был создан, чтобы занять место, которое ты освободил». Маска хранит последнее воспоминание двойника. Ты можешь прочесть его или уничтожить, не позволяя ему вернуться.",
                        "choice_label": "Что сделать с последней памятью?",
                        "choices": [
                            {"id": "read_mask_memory", "label": "Прочесть память маски"},
                            {"id": "destroy_mask", "label": "Уничтожить маску"},
                        ],
                    }
                route_events = {
                    "elian": {
                        "message": "АРХИВ ХРАНИТЕЛЕЙ\n\nУ затонувшей двери проступает знак Элиана. За ней слышен голос: «Запись о Свидетеле здесь. Но печать хранит не текст — она хранит воспоминание того, кто последним вышел из Башни».",
                        "choices": [
                            {"id": "open_seal", "label": "Попросить Элиана открыть печать"},
                            {"id": "copy_record", "label": "Скопировать запись, не трогая печать"},
                        ],
                    },
                    "solo": {
                        "message": "ТАЙНЫЙ ПРОХОД\n\nОтметка Марты совпадает с трещиной под архивом. За ней начинается лестница, которой нет на картах хранителей. На первой ступени вырезано: «Этот путь оставлен для того, кто не доверит память чужим рукам».",
                        "choices": [
                            {"id": "descend", "label": "Спуститься по тайной лестнице"},
                            {"id": "map_route", "label": "Нанести проход на собственную карту"},
                        ],
                    },
                    "hunted": {
                        "message": "СЛЕД ОХОТНИКА\n\nНа мокром камне появляется свежий отпечаток твоей ладони — хотя ты сюда не прикасался. Из темноты доносится твой собственный голос: «Я уже близко». Это предупреждение, а не нападение: у тебя есть время подготовиться.",
                        "choices": [
                            {"id": "hide_villagers", "label": "Спрятать следы и предупредить жителей"},
                            {"id": "set_decoy", "label": "Оставить ложный след для двойника"},
                        ],
                    },
                }
                if route_pending and route_pending in flags:
                    event_data = route_events.get(route)
                    if event_data:
                        return {"ok": True, "status": "event",
                                "message": event_data["message"],
                                "choice_label": "Выбери, как поступить:",
                                "choices": event_data["choices"]}
                if (
                    route in route_events
                    and (x, y) == (0, 1)
                    and "dialogue:marta:aftermath" in flags
                    and route_done not in flags
                ):
                    flags.append(route_pending)
                    await asyncio.to_thread(
                        set_story_progress, user_id, progress["scene"], flags,
                        progress["completed"]
                    )
                    event_data = route_events[route]
                    return {"ok": True, "status": "event",
                            "message": event_data["message"],
                            "choice_label": "Выбери, как поступить:",
                            "choices": event_data["choices"]}
                region = region_for_coordinates(x, y)
                threat = region["threat"]
                hazard_chance = {1: 15, 2: 25, 3: 35}.get(threat, 15)
                regional_state = await asyncio.to_thread(get_regional_world_state, region["id"])
                territory_effect = await asyncio.to_thread(
                    get_territory_control_effect, user_id, region["id"]
                )
                if regional_state:
                    hazard_chance += regional_state["hazard_delta"]
                hazard_chance = max(5, min(60, hazard_chance + territory_effect["hazard_delta"]))
                roll = random.randrange(100)
                if region["id"] == "ashen_reach":
                    # Preserve the original event roll for existing starting-area saves.
                    event_index = random.randrange(5, 9) if roll < hazard_chance else random.randrange(0, 5)
                else:
                    candidates = regional_event_candidates(region["id"], hazardous=roll < hazard_chance)
                    event_index = random.choice(candidates)
                event = COORDINATE_EVENTS[event_index]
                serial = _next_event_serial(flags, key)
                pending_flag = f"{pending_prefix}{event_index}_{serial}"
                flags = [flag for flag in flags if not flag.startswith(pending_prefix)]
                flags.append(pending_flag)
                await asyncio.to_thread(
                    set_story_progress, user_id, progress["scene"], flags,
                    progress["completed"]
                )
                return {"ok": True, "status": "event",
                        "event_index": event_index,
                        "message": event[0], "choice_label": event[1],
                        "choices": [{"id": item[0], "label": item[1]} for item in COORDINATE_EVENT_CHOICES.get(event_index, [])]}
            guardian_pending = "story_guardian_aftermath_pending:hunted"
            if guardian_pending in flags:
                if (x, y) != (-1, 1):
                    return {"ok": False, "error": "event_not_here"}
                outcomes = {
                    "read_mask_memory": (
                        "Ты читаешь память маски. Перед Исчезновением герой сам отделил от себя страх и волю к выживанию. Из этой части и возник Охотник. Он не был первым двойником — он был первым, кто отказался исчезнуть.",
                        "story_guardian_aftermath_clue:hunted:memory",
                    ),
                    "destroy_mask": (
                        "Маска рассыпается в пепел. На миг ты слышишь собственный голос: «Теперь он не сможет вернуться этим путём». Но последнее воспоминание исчезает вместе с ней.",
                        "story_guardian_aftermath_clue:hunted:destroyed",
                    ),
                }
                selected = outcomes.get(choice)
                if selected is None:
                    return {"ok": False, "error": "invalid_event_choice"}
                consequence, clue_flag = selected
                granted = await asyncio.to_thread(
                    grant_reward_once, user_id, "story_guardian_aftermath_done:hunted",
                    80, 70, extra_flags=[clue_flag, "story_first_floor_route_unlocked:hunted"],
                    remove_flags=[guardian_pending],
                )
                if not granted:
                    return {"ok": False, "error": "event_already_rewarded"}
                return {"ok": True, "status": "event_resolved", "message": consequence,
                        "xp": 80, "credits": 70}
            site_pending = next(
                (flag for flag in flags if flag.startswith("story_route_site_pending:")),
                None,
            )
            if site_pending:
                _, site_route, site_choice = site_pending.split(":", 2)
                site_positions = {
                    ("elian", "seal_record"): (1, 1),
                    ("elian", "let_elian_read"): (1, 1),
                    ("solo", "open_personal_gate"): (0, 2),
                    ("solo", "study_unknown_mark"): (0, 2),
                    ("hunted", "prepare_ambush"): (-1, 1),
                    ("hunted", "break_contact"): (-1, 1),
                }
                site_choices = {
                    "elian": {
                        "seal_record": {
                            "enter_vault": ("Войти в хранилище", "Ты входишь в нишу и находишь табличку с именем, которое исчезает при чтении. В журнале появляется улика: свидетель видел не выход героя, а его возвращение.", "story_route_site_clue:elian:vault"),
                            "take_imprint": ("Снять оттиск", "Ты переносишь печать на лист. Оттиск показывает вторую корону, скрытую под первой. Элиан сможет сопоставить её с королевскими журналами.", "story_route_site_clue:elian:imprint"),
                        },
                        "let_elian_read": {
                            "listen_together": ("Прослушать вместе", "Пластина произносит: «Тот, кто вышел, не отбрасывал тени». Элиан подтверждает, что голос принадлежит королю, но слова произнесены голосом героя.", "story_route_site_clue:elian:voice"),
                            "give_plate_elian": ("Передать пластину Элиану", "Элиан забирает пластину для расшифровки. Он обещает найти имя свидетеля и отмечает на карте закрытый архивный ярус.", "story_route_site_clue:elian:plate"),
                        },
                    },
                    "solo": {
                        "open_personal_gate": {
                            "claim_compass": ("Забрать компас", "Компас не указывает север — его стрелка поворачивается к ближайшему незапертому проходу Башни. Ты отмечаешь его на своей карте как навигационный ориентир.", "story_route_site_clue:solo:compass"),
                            "copy_route": ("Скопировать схему", "Ты переносишь на карту обходной путь, который позволяет избегать одного опасного участка первого яруса.", "story_route_site_clue:solo:route"),
                        },
                        "study_unknown_mark": {
                            "take_rubbing": ("Снять копию надписи", "На копии проступает подпись строителя: «Арден II». Король лично проектировал скрытые залы, но один из них построен уже после его смерти.", "story_route_site_clue:solo:builder"),
                            "open_panel": ("Открыть панель", "За панелью обнаруживается пустое гнездо для ключа без зубцов. Оно ведёт глубже, но пока не открывается.", "story_route_site_clue:solo:socket"),
                        },
                    },
                    "hunted": {
                        "prepare_ambush": {
                            "study_hunter_trace": ("Изучить след", "В пепле остаётся отпечаток, повторяющий твой шаг с задержкой. Ты узнаёшь признак приближения двойника: три короткие вспышки на гладком камне.", "story_route_site_clue:hunted:trace"),
                            "disable_mirror": ("Отключить механизм", "Зеркала гаснут, а ловушка перестаёт привлекать охотника. На внутренней стороне плиты остаётся схема его маршрута.", "story_route_site_clue:hunted:mechanism"),
                        },
                        "break_contact": {
                            "erase_reflection": ("Стереть отражение", "Ты стираешь своё отражение с поверхности. Двойник теряет возможность следить за тобой через зеркальные плиты.", "story_route_site_clue:hunted:erase"),
                            "leave_false_signal": ("Оставить ложный сигнал", "Ложный сигнал уводит охотника к пустому коридору. Ты выигрываешь время, но теперь он знает, что его обманули.", "story_route_site_clue:hunted:decoy"),
                        },
                    },
                }
                if (x, y) == site_positions.get((site_route, site_choice)):
                    selected = site_choices.get(site_route, {}).get(site_choice, {}).get(choice)
                    if selected is None:
                        return {"ok": False, "error": "invalid_event_choice"}
                    choice_label, consequence, clue_flag = selected
                    done_flag = f"story_route_site_done:{site_route}:{site_choice}"
                    granted = await asyncio.to_thread(
                        grant_reward_once, user_id, done_flag, 90, 75,
                        extra_flags=[clue_flag], remove_flags=[site_pending]
                    )
                    if not granted:
                        return {"ok": False, "error": "event_already_rewarded"}
                    return {"ok": True, "status": "event_resolved",
                            "message": f"{choice_label}. {consequence}",
                            "xp": 90, "credits": 75}
            depth_pending = next((flag for flag in flags if flag.startswith("story_route_depth_pending:")), None)
            if depth_pending:
                depth_route = depth_pending.split(":", 1)[1]
                depth_positions = {"elian": (1, 1), "solo": (0, 2), "hunted": (-1, 1)}
                if (x, y) != depth_positions.get(depth_route):
                    return {"ok": False, "error": "event_not_here"}
                depth_choices = {
                    "elian": {
                        "copy_handprint": ("Слепок отпечатка", "Слепок показывает, что королевская печать была снята изнутри. На нём проступает дата, которой нет в летописях: день возвращения второго наследника.", "story_route_depth_clue:elian:handprint"),
                        "mark_for_elian": ("Метка для Элиана", "Ты оставляешь Элиану точную копию знака. Он сможет сопоставить её с архивом, но просит не произносить имя, которое проступило на стене.", "story_route_depth_clue:elian:elian"),
                    },
                    "solo": {
                        "secure_route": ("Безопасный маршрут", "Ты закрепляешь на карте обход ловушки и отмечаешь вход в нижнюю галерею. Теперь путь можно пройти без повторного риска.", "story_route_depth_clue:solo:safe_route"),
                        "trace_unknown": ("Неизвестный участок", "За картой обнаруживается схема комнаты под первым ярусом. В центре схемы нарисован трон, обращённый не к Башне, а к внешнему миру.", "story_route_depth_clue:solo:unknown_room"),
                    },
                    "hunted": {
                        "shatter_lens": ("Линза разрушена", "Линза гаснет. Преследователь больше не сможет следить за тобой через зеркальные поверхности этой области.", "story_route_depth_clue:hunted:blind_spot"),
                        "study_mark": ("Знак изучен", "Знак двойника оказывается перевёрнутой короной. Рядом выцарапано предупреждение: «Он ищет не тело. Он ищет место, которое ты оставил пустым».", "story_route_depth_clue:hunted:inverted_crown"),
                    },
                }
                if depth_route == "hunted" and choice == "challenge_echo":
                    from combat_service import start_world_encounter
                    started = await start_world_encounter(
                        user_id, depth_pending, "story_route_guardian_done:hunted",
                        130, 100,
                        enemy_config={
                            "name": "Охотник-отражение",
                            "hp_multiplier": 0.9,
                            "damage_multiplier": 0.35,
                            "armor": 3,
                            "boss": True,
                            "loot_tier": "rare",
                        },
                    )
                    if not started["ok"]:
                        return started
                    return {
                        "ok": True, "status": "world_battle",
                        "message": "Из зеркальной камеры выходит Охотник-отражение. Он повторяет твою стойку, но защитный круг даёт тебе время подготовиться. Победи его, чтобы навсегда закрыть этот след.",
                        "battle_state": started["state"],
                        "loot_tier": "rare",
                    }
                selected = depth_choices.get(depth_route, {}).get(choice)
                if selected is None:
                    return {"ok": False, "error": "invalid_event_choice"}
                choice_label, consequence, clue_flag = selected
                done_flag = f"story_route_depth_done:{depth_route}"
                granted = await asyncio.to_thread(grant_reward_once, user_id, done_flag, 110, 90,
                    extra_flags=[clue_flag], remove_flags=[depth_pending])
                if not granted:
                    return {"ok": False, "error": "event_already_rewarded"}
                return {"ok": True, "status": "event_resolved",
                        "message": f"{choice_label}. {consequence}", "xp": 110, "credits": 90}
            third_pending = next(
                (flag for flag in flags if flag.startswith("story_route_third_pending:")),
                None,
            )
            if third_pending:
                route = third_pending.split(":", 1)[1]
                third_choices = {
                    "elian": {
                        "seal_record": ("Запечатать запись", "Ты закрываешь страницу своей печатью. Запись останется доступна только тебе и Элиану, а на карте появляется отметка закрытого хранилища Свидетеля.", "story_route_third_outcome:elian:seal_record"),
                        "let_elian_read": ("Доверить запись Элиану", "Элиан читает запись и узнаёт голос того, кто вышел из Башни. Он не называет имя, но подтверждает: вернулся не тот, кто входил. В журнале открывается новая зацепка о подмене.", "story_route_third_outcome:elian:let_elian_read"),
                    },
                    "solo": {
                        "open_personal_gate": ("Открыть личный проход", "Твой знак открывает боковой проход на первый ярус. Он становится постоянным личным маршрутом, недоступным по обычной карте.", "story_route_third_outcome:solo:open_personal_gate"),
                        "study_unknown_mark": ("Изучить неизвестную отметку", "Ты копируешь неизвестный знак. Он совпадает с меткой на обгоревшей странице, но нанесён с обратной стороны стены. В журнал добавлена улика о скрытом строителе Башни.", "story_route_third_outcome:solo:study_unknown_mark"),
                    },
                    "hunted": {
                        "prepare_ambush": ("Подготовить безопасную засаду", "Ты отмечаешь задержку движений двойника и готовишь ловушку-предупреждение. Охотник отступает, но теперь его появление можно заранее распознать по трём коротким вспышкам.", "story_route_third_outcome:hunted:prepare_ambush"),
                        "break_contact": ("Скрыть след и отступить", "Ты разрываешь зрительный контакт и закрываешь маршрут. Двойник теряет прямой след; в журнале появляется предупреждение о трёх вспышках перед его следующим появлением.", "story_route_third_outcome:hunted:break_contact"),
                    },
                }
                selected = third_choices.get(route, {}).get(choice)
                if selected is None:
                    return {"ok": False, "error": "invalid_event_choice"}
                choice_label, consequence, outcome_flag = selected
                done_flag = f"story_route_third_done:{route}"
                granted = await asyncio.to_thread(
                    grant_reward_once, user_id, done_flag, 70, 60,
                    extra_flags=[outcome_flag], remove_flags=[third_pending]
                )
                if not granted:
                    return {"ok": False, "error": "event_already_rewarded"}
                return {"ok": True, "status": "event_resolved",
                        "message": f"Твой выбор: {choice_label}. {consequence}",
                        "xp": 70, "credits": 60}
            followup_pending = next(
                (flag for flag in flags if flag.startswith("story_route_followup_pending:")),
                None,
            )
            if followup_pending:
                route = followup_pending.split(":", 1)[1]
                followup_choices = {
                    "elian": {
                        "open_with_elian": ("Открыть дверь вместе с Элианом", "Элиан прикладывает ладонь к печати. За дверью обнаруживается пустой постамент и запись: «Свидетель не хранит имя. Он хранит момент, когда имя было отдано». Элиан обещает расшифровать её, но просит не торопиться с возвращением памяти.", "story_route_followup_outcome:elian:open_with_elian"),
                        "inspect_traces": ("Изучить следы", "Ты находишь два отпечатка: один уходит внутрь Башни, другой выходит из неё. Оба оставлены одной рукой. Элиан отмечает координаты следующего следа в журнале.", "story_route_followup_outcome:elian:inspect_traces"),
                    },
                    "solo": {
                        "take_key": ("Забрать ключ без зубцов", "Ключ растворяется в ладони и оставляет на коже схему скрытого замка. На карте появляется новая отметка — путь к запертой площадке первого яруса.", "story_route_followup_outcome:solo:take_key"),
                        "memorize_map": ("Запомнить карту", "Ты запоминаешь схему и оставляешь ключ. Комната исчезает за спиной, но маршрут остаётся в журнале как личная отметка, которую не сможет прочесть никто другой.", "story_route_followup_outcome:solo:memorize_map"),
                    },
                    "hunted": {
                        "verify_marks": ("Проверить метки", "Ты находишь настоящую метку по отсутствию пепла вокруг неё. Охотник прошёл рядом, но не заметил наблюдателя. Теперь ты знаешь, как распознавать его ложные следы.", "story_route_followup_outcome:hunted:verify_marks"),
                        "bait_hunter": ("Заманить охотника", "Ты оставляешь отпечаток у пустого поста и уходишь до появления двойника. Из темноты доносится его голос: «На этот раз ты выбрал правильно». Засада сорвана, а не начата.", "story_route_followup_outcome:hunted:bait_hunter"),
                    },
                }
                selected = followup_choices.get(route, {}).get(choice)
                if selected is None:
                    return {"ok": False, "error": "invalid_event_choice"}
                choice_label, consequence, outcome_flag = selected
                done_flag = f"story_route_followup_done:{route}"
                granted = await asyncio.to_thread(
                    grant_reward_once, user_id, done_flag, 55, 45,
                    extra_flags=[outcome_flag], remove_flags=[followup_pending]
                )
                if not granted:
                    return {"ok": False, "error": "event_already_rewarded"}
                return {"ok": True, "status": "event_resolved",
                        "message": f"Твой выбор: {choice_label}. {consequence}",
                        "xp": 55, "credits": 45}
            route_pending = next(
                (flag for flag in flags if flag.startswith("story_route_pending:")),
                None,
            )
            if route_pending:
                route = route_pending.split(":", 1)[1]
                route_choices = {
                    "elian": {
                        "open_seal": ("Открыть печать вместе с Элианом", "Элиан удерживает печать, пока ты касаешься знака. За дверью обнаруживается пустая страница с отпечатком королевской короны. Теперь Элиан знает: Свидетель оставил запись внутри Башни.", "story_route_outcome:elian:open_seal"),
                        "copy_record": ("Скопировать запись", "Ты переносишь символы на отдельный лист. Печать остаётся закрытой, но у тебя появляется независимая копия маршрута к комнате Свидетеля.", "story_route_outcome:elian:copy_record"),
                    },
                    "solo": {
                        "descend": ("Спуститься по тайной лестнице", "Ты спускаешься один. Лестница выводит к скрытой площадке первого яруса — проход теперь отмечен только в твоей памяти.", "story_route_outcome:solo:descend"),
                        "map_route": ("Нанести проход на карту", "Ты фиксируешь повороты и знаки на своей карте. Теперь тайный маршрут можно найти повторно, не полагаясь на чужие указания.", "story_route_outcome:solo:map_route"),
                    },
                    "hunted": {
                        "hide_villagers": ("Спрятать жителей", "Ты стираешь следы и передаёшь Марте условный знак. Жители успевают укрыться; охотник теряет возможность использовать их как приманку.", "story_route_outcome:hunted:hide_villagers"),
                        "set_decoy": ("Оставить ложный след", "Ты оставляешь отпечаток, ведущий к пустому дозорному посту. Двойник принимает приманку и уходит по ложному маршруту. Засада не застала тебя врасплох.", "story_route_outcome:hunted:set_decoy"),
                    },
                }
                selected = route_choices.get(route, {}).get(choice)
                if selected is None:
                    return {"ok": False, "error": "invalid_event_choice"}
                choice_label, consequence, outcome_flag = selected
                done_flag = f"story_route_event_done:{route}"
                granted = await asyncio.to_thread(
                    grant_reward_once, user_id, done_flag, 45, 35,
                    extra_flags=[outcome_flag], remove_flags=[route_pending]
                )
                if not granted:
                    return {"ok": False, "error": "event_already_rewarded"}
                return {"ok": True, "status": "event_resolved",
                        "message": f"Твой выбор: {choice_label}. {consequence}",
                        "xp": 45, "credits": 35}
            pending = next((flag for flag in flags if flag.startswith(pending_prefix)), None)
            if not pending:
                return {"ok": False, "error": "event_unavailable"}
            try:
                pending_parts = pending[len(pending_prefix):].split("_", 1)
                event_index = int(pending_parts[0])
                serial = int(pending_parts[1]) if len(pending_parts) > 1 else _next_event_serial(flags, key)
                event = COORDINATE_EVENTS[event_index]
            except (TypeError, ValueError, IndexError):
                return {"ok": False, "error": "event_unavailable"}
            options = COORDINATE_EVENT_CHOICES.get(event_index, [])
            selected = next((item for item in options if item[0] == choice), None) if choice else None
            if selected is None and choice is None:
                selected = next((item for item in options if item[2:] == (event[2], event[3])), None)
            if selected is None:
                return {"ok": False, "error": "invalid_event_choice"}
            choice_id, choice_label, reward_xp, reward_credits = selected
            reward_flag = f"world_event_seen_{key}_{serial}"
            if (event_index == 7 and choice_id == "fight") or (
                event_index in REGIONAL_COMBAT_ENCOUNTERS and choice_id == "fight"
            ):
                from combat_service import start_world_encounter
                enemy_config = REGIONAL_COMBAT_ENCOUNTERS.get(event_index)
                if enemy_config:
                    reward_xp = enemy_config["xp"]
                    reward_credits = enemy_config["credits"]
                started = await start_world_encounter(
                    user_id, pending, reward_flag, reward_xp, reward_credits,
                    enemy_config=enemy_config,
                )
                if not started["ok"]:
                    return started
                enemy_name = started["state"]["enemy"]["name"]
                return {"ok": True, "status": "world_battle",
                    "message": f"Ты решил вступить в бой. Противник: {enemy_name}.",
                    "loot_tier": enemy_config.get("loot_tier") if enemy_config else regional_loot_tier(x, y)["id"],
                    "battle_state": started["state"]}
            if event_index == 5 and choice_id == "disarm":
                if random.randrange(100) >= 75:
                    trap_damage = 14
                    actual_loss = await asyncio.to_thread(
                        resolve_world_event_once, user_id, reward_flag, 0,
                        remove_flags=[pending], hp_damage=trap_damage
                    )
                    if actual_loss is None:
                        return {"ok": False, "error": "event_already_rewarded"}
                    return {
                        "ok": True, "status": "event_resolved", "xp": 0, "credits": 0,
                        "hp_damage": trap_damage,
                        "message": (
                            "Твой выбор: осторожно обезвредить механизм. "
                            "Одна из пластин просела под рукой — ловушка сработала. "
                            f"Получено {trap_damage} урона. Награда не получена; "
                            "механизм больше не представляет опасности."
                        ),
                    }

            penalty = COORDINATE_EVENT_PENALTIES.get((event_index, choice_id), 0)
            hp_damage = {(5, "rush"): 16, (7, "break"): 18, (8, "snatch"): 12}.get((event_index, choice_id), 0)
            if penalty or hp_damage:
                if hp_damage:
                    actual_loss = await asyncio.to_thread(
                        resolve_world_event_once, user_id, reward_flag, penalty,
                        remove_flags=[pending], hp_damage=hp_damage
                    )
                else:
                    actual_loss = await asyncio.to_thread(
                        resolve_world_event_once, user_id, reward_flag, penalty,
                        remove_flags=[pending]
                    )
                if actual_loss is None:
                    return {"ok": False, "error": "event_already_rewarded"}
                consequence = COORDINATE_EVENT_PENALTY_TEXT.get(
                    (event_index, choice_id),
                    "Опасное решение обошлось тебе дорого.",
                )
                damage_text = f" Получено {hp_damage} урона." if hp_damage else ""
                credit_text = f" потеряно {actual_loss} кредитов." if actual_loss else ""
                return {"ok": True, "status": "event_resolved",
                        "message": f"Твой выбор: {choice_label}. {consequence}{damage_text}{credit_text} Событие завершено.",
                        "xp": 0, "credits": -actual_loss, "hp_damage": hp_damage}
            # Resource-focused choices turn exploration events into a reliable
            # source of crafting materials. The reward remains idempotent because
            # it is committed under the same one-time event flag as XP and credits.
            gathering_materials = {
                (5, "disarm"): "scrap_metal",
                (8, "disarm"): "abyss_crystal",
                (9, "harvest"): "beast_hide",
                (10, "disable"): "scrap_metal",
                (13, "gather"): "beast_hide",
                (14, "salvage"): "scrap_metal",
                (15, "track"): "beast_hide",
                (16, "disarm"): "scrap_metal",
            }
            material_drop = gathering_materials.get((event_index, choice_id))
            material_quantity = (
                1 if material_drop == "abyss_crystal"
                else 1 + ((abs(x) * 31 + abs(y) * 17 + event_index + serial) % 2)
                if material_drop else 0
            )
            granted = await asyncio.to_thread(
                grant_reward_once, user_id, reward_flag, reward_xp, reward_credits,
                item=material_drop, item_quantity=material_quantity,
                remove_flags=[pending]
            )
            if not granted:
                return {"ok": False, "error": "event_already_rewarded"}
            material_text = (
                f" Материал: {ITEMS[material_drop]['name']} ×{material_quantity}."
                if material_drop else ""
            )
            return {"ok": True, "status": "event_resolved",
                    "message": f"Твой выбор: {choice_label}. Исследование завершено.{material_text}",
                    "xp": reward_xp, "credits": reward_credits,
                    "material": material_drop, "material_quantity": material_quantity}

        quests = {
            "marta": {
                "position": (0, 0), "name": "Марта", "started": "quest_archive_started",
                "done": "quest_archive_done", "requirements": QUEST_STAGE_REQUIREMENTS["marta"],
                "xp": 70, "credits": 60,
                "start": "Марта достаёт обгоревший клочок летописи. На нём изображены три огня и печать Эйдраса. «Эта страница пережила пожар, потому что её спрятали в воде. Найди её в Затонувшем архиве. Если на ней сохранилась запись о третьем огне, мы узнаем, почему дозор исчез в ночь падения». Задание принято: «Страница, пережившая пепел».\n\nТВОЙ МАРШРУТ: открой карту, нажми «Юг» и отправляйся к координатам (0, 1) — это Затонувший архив. На месте нажми «Осмотреть найденное место». После находки вернись в Пепельную деревню и снова поговори со мной.",
                "waiting": "Марта ждёт страницу. Отправляйся на юг от деревни к координатам (0, 1) — Затонувший архив. Нажми «Осмотреть найденное место», затем вернись ко мне. Не читай вслух строки, которые будут написаны твоим почерком: Бездна учится говорить голосами тех, кто читает её записи.",
                "done_text": "Марта узнаёт печать на странице и долго смотрит на пустое место внизу листа. «Значит, Эйдрас ещё не исчез окончательно. Здесь сказано, что первый огонь погас не от нападения: его задул человек изнутри дозорной башни. А рядом — знак, похожий на твой шрам». Она прячет страницу отдельно от остальных записей. Поручение выполнено.",
                "repeat": "Марта благодарно кивает. «Некоторые страницы лучше не читать вслух. Но теперь я знаю, что память ещё жива».",
            },
            "scout": {
                "position": (1, 0), "name": "следопыт Рен", "started": "quest_scout_started",
                "done": "quest_scout_done", "requirements": QUEST_STAGE_REQUIREMENTS["scout"],
                "xp": 55, "credits": 45,
                "start": "Рен показывает карту с вырванным краем. «Дозор оставлял метки не для путников, а чтобы самим не заблудиться. После Исчезновения тропы начали возвращать людей к местам, которых больше нет. Найди две отметки старого дозора. Если увидишь знак короны, не следуй за ним в одиночку». Задание принято: «Следы пропавшего дозора».",
                "waiting": "Рен ждёт карту дозора. Осмотри Шепчущий лес и найди тайник под корнями старого дерева. Он просит сравнить зарубки: одна из них появилась на карте за день до того, как была вырезана на дереве.",
                "done_text": "Рен сверяет найденные знаки с картой. «Теперь тропа снова видна. Но это не маршрут караванов — это путь, по которому хранители вывели кого-то из столицы перед катастрофой». На обороте карты проступает короткая запись: «Не дать двойнику пересечь третий огонь». Рен решает оставить копию у себя и передать тебе оригинал. Поручение выполнено.",
                "repeat": "Рен складывает карту. «Тропа отмечена. На этот раз дозор не исчезнет».",
            },
            "keeper": {
                "position": (0, -1), "name": "смотритель Эдрик", "started": "quest_keeper_started",
                "done": "quest_keeper_done", "requirements": QUEST_STAGE_REQUIREMENTS["keeper"],
                "xp": 65, "credits": 50,
                "start": "Эдрик касается ладонью безымянной плиты. «Эти могилы не пусты. В них похоронены не тела, а имена — последние вещи, которые хранители смогли отнять у Бездны. Найди погребальную печать у старой могилы. Только не произноси надпись, даже если узнаешь её». Задание принято: «Печать последнего имени».",
                "waiting": "Эдрик ждёт печать. Исследуй Кладбище безымянных и осмотри старую могилу. Если на плите окажется твоё лицо, не разбивай её: посмотри, в какую сторону обращена фигура.",
                "done_text": "Эдрик принимает печать и впервые за долгое время закрывает глаза. «Теперь они смогут забыть. Это не надгробие — это замок. Внутри было имя человека, который отказался стать сосудом для короля». На внутренней стороне печати виден тот же знак, что на странице Марты. Эдрик просит не соединять находки при свете открытого неба. Поручение выполнено.",
                "repeat": "Эдрик молча склоняет голову. «Некоторые долги наконец погашены».",
            },
            "mire": {
                "position": (-1, 0), "name": "искательница Иара", "started": "quest_mire_started",
                "done": "quest_mire_done", "requirements": QUEST_STAGE_REQUIREMENTS["mire"],
                "xp": 75, "credits": 55,
                "start": "Иара держит погасший фонарь с гербом дозора. «Этот огонь не погас — его накрыли изнутри. Я нашла в стекле отпечаток ладони, хотя фонарь был заперт. Найди знак на старом посту и сравни его с записями из архива. Мне нужно знать, кого дозор пытался удержать по ту сторону». Задание принято: «Фонарь под трясиной».",
                "waiting": "Иара ждёт знак с поста. Осмотри Чёрное болото и проверь заброшенный лагерь у затопленной дороги. В тумане не отвечай на перекличку: Иара уверена, что болотные огни повторяют последние слова пропавших дозорных.",
                "done_text": "Иара узнаёт клеймо на найденном знаке. «Это не болотная тварь. Дозор погасил огонь сам… значит, они кого-то ждали». На металле выбита команда: «Не открывать путь тому, кто вернётся с короной, но без тени». Иара впервые слышит о трёх огнях и соглашается помочь Марте восстановить их цепь. Поручение выполнено.",
                "repeat": "Иара зажигает фонарь. «Теперь этот огонь будет предупреждать путников, а не заманивать их».",
            },
            "cartographer": {
                "position": (2, 0), "name": "картограф Севир", "started": "quest_observatory_started",
                "done": "quest_observatory_done", "requirements": QUEST_STAGE_REQUIREMENTS["cartographer"],
                "xp": 85, "credits": 65,
                "start": "Севир раскладывает карту, испещрённую пустыми кругами. «Я проверил старые небесные таблицы: созвездие исчезло за три дня до падения Эйдраса. Не звезда погасла — кто-то стёр саму точку с карты. Найди пластину с последним созвездием. Возможно, она покажет, что наблюдало за городом из-за Чёрных врат». Задание принято: «Карта звёзд без неба».",
                "waiting": "Севир ждёт звёздную пластину. Осмотри Старую обсерваторию и проверь основание главного телескопа. Ищи не изображение звезды, а пустое место между символами: картограф считает, что именно там оставили координату.",
                "done_text": "Севир подносит пластину к карте. На ней проступает созвездие в форме раскрытого глаза. «Это не карта неба. Это схема того, что смотрит на нас сверху». Линии сходятся не к звезде, а к первому ярусу Башни. Севир замечает, что глаз нарисован двумя разными руками: одна смотрит наружу, другая — изнутри. Он передаёт тебе копию координат и просит не показывать её хранителям. Поручение выполнено.",
                "repeat": "Севир бережно сворачивает карту. «Теперь мы знаем, куда смотреть. Но не уверен, что стоит это делать».",
            },
        }
        quest = quests[action]
        if (x, y) != quest["position"]:
            return {"ok": False, "error": f"{action}_not_here"}
        if quest["done"] in flags:
            if action == "marta":
                if "quest_watchfire_chain_done" in flags:
                    if "story_last_bearer_revealed" not in flags:
                        flags.append("story_last_bearer_revealed")
                        await asyncio.to_thread(
                            set_story_progress, user_id, progress["scene"], flags,
                            progress["completed"]
                        )
                        return {"ok": True, "status": "story_revealed",
                                "message": (
                                    "🕯 ЧЕТВЁРТЫЙ ОГОНЬ — ПОСЛЕДНИЙ ЗНАМЕНОСЕЦ\n\n"
                                    "Марта изучает пустую точку на схеме. «Это не четвёртый пост. Это место, откуда подавали ложный сигнал, когда три настоящих огня уже были погашены. Кто-то продолжал звать дозорных по старому коду, чтобы они открыли проход».\n\n"
                                    "На обороте страницы проступает фигура с разорванным знаменем. Подпись почти стёрта: «Последний знаменосец». Его задача — принять знак короны и увести двойника от настоящего прохода. Но в последней записи сказано, что приказ подменили: вместо приманки дозор должен был впустить того, кого запрещено впускать.\n\n"
                                    "Марта передаёт тебе обрывок ткани с тем же знаком, что на твоём шраме. «Найди место, где ветер развевает знамя, хотя там нет ветра. Если Последний знаменосец ещё существует, он узнает этот знак. И не отвечай на четвёртый сигнал». Новая улика сохранена."
                                )}
                    return {"ok": True, "status": "quest_done",
                            "message": "Марта хранит твой отчёт рядом со страницей Эйдраса. «Три огня снова связаны. Теперь дозор знает, где ждать беды»."}
                required_reports = {
                    "quest_archive_done": "страницу из Затонувшего архива",
                    "quest_scout_done": "метки следопыта Рена",
                    "quest_mire_done": "знак искательницы Иары",
                }
                missing = [description for marker, description in required_reports.items() if marker not in flags]
                if missing:
                    return {"ok": True, "status": "quest_waiting",
                            "message": "Марта раскладывает записи на столе. «Чтобы восстановить цепь сигнальных огней, нужны все три свидетельства: " + ", ".join(missing) + ". Вернись, когда соберёшь их»."}
                granted = await asyncio.to_thread(
                    grant_reward_once, user_id, "quest_watchfire_chain_done", 90, 80,
                    extra_flags=["story_fourth_watchfire_unlocked"]
                )
                if not granted:
                    return {"ok": True, "status": "quest_done",
                            "message": "Отчёт о трёх огнях уже принят. Награда за цепочку получена."}
                return {"ok": True, "status": "quest_completed",
                        "message": "Марта соединяет страницу Эйдраса, карту Рена и знак Иары. На полях проступает схема трёх сигнальных огней и четвёртая точка — пустая. «Теперь мы знаем, что дозор не исчез — он получил приказ молчать. Три огня должны были удерживать проход, а четвёртая точка отмечала того, кого нельзя было впускать». На странице проступает королевская подпись, но чернила складываются в имя игрока и тут же выцветают. Цепочка «Три огня дозора» завершена.",
                        "xp": 90, "credits": 80}
            return {"ok": True, "status": "quest_done", "message": quest["repeat"]}
        if choice == "offer":
            if quest["started"] in flags:
                missing_stage = next(
                    (label for marker, label in quest["requirements"] if marker not in flags),
                    None,
                )
                message = (
                    f"Текущее поручение: {missing_stage}. После выполнения вернись ко мне."
                    if missing_stage else "Все этапы исследования завершены. Вернись ко мне и передай отчёт."
                )
                choices = [
                    {"id": "continue", "label": "ПРОДОЛЖИТЬ ЗАДАНИЕ"},
                    {"id": "decline", "label": "ОТКАЗАТЬСЯ / ОТМЕНИТЬ"},
                ]
            else:
                message = quest["start"].replace(" Задание принято:", " Предлагает тебе задание:")
                choices = [
                    {"id": "accept", "label": "ПРИНЯТЬ ЗАДАНИЕ"},
                    {"id": "decline", "label": "ОТКАЗАТЬСЯ"},
                ]
            return {"ok": True, "status": "quest_offer", "message": message, "choices": choices}
        if choice == "decline":
            was_active = quest["started"] in flags
            flags = [flag for flag in flags if flag != quest["started"]]
            flags = [flag for flag in flags if flag != f"{quest['started']}_declined"]
            flags.append(f"{quest['started']}_declined")
            await asyncio.to_thread(
                set_story_progress, user_id, progress["scene"], flags,
                progress["completed"]
            )
            message = ("Поручение отменено. Найденные предметы и открытия сохранены; "
                       "ты сможешь принять его позже." if was_active else
                       "Ты отказался от поручения. Никаких ресурсов и наград не потеряно; "
                       "можно вернуться к этому предложению позже.")
            return {"ok": True, "status": "quest_declined", "message": message}
        if choice == "accept":
            if quest["started"] in flags:
                missing_stage = next(
                    (label for marker, label in quest["requirements"] if marker not in flags),
                    None,
                )
                next_step = (
                    f"Следующий этап: {missing_stage}."
                    if missing_stage else "Все находки собраны — возвращайся для доклада."
                )
                return {"ok": True, "status": "quest_active",
                        "message": "Это поручение уже принято. " + next_step}
            flags = [flag for flag in flags if flag != f"{quest['started']}_declined"]
            flags.append(quest["started"])
            await asyncio.to_thread(
                set_story_progress, user_id, progress["scene"], flags,
                progress["completed"]
            )
            try:
                await asyncio.to_thread(record_onboarding_event, user_id, "first_adventure_started")
            except Exception:
                pass
            if action == "marta":
                try:
                    await asyncio.to_thread(record_onboarding_event, user_id, "first_quest_started")
                except Exception:
                    pass
            return {"ok": True, "status": "quest_started", "message": quest["start"]}
        if choice == "continue":
            if quest["started"] not in flags:
                return {"ok": False, "error": "quest_not_active"}
            missing_stage = next(
                (label for marker, label in quest["requirements"] if marker not in flags),
                None,
            )
            message = (
                f"Следующий этап: {missing_stage}. После этого вернись ко мне."
                if missing_stage else "Все находки собраны. Вернись ко мне для завершения поручения."
            )
            return {"ok": True, "status": "quest_waiting", "message": message}
        if choice is not None:
            return {"ok": False, "error": "invalid_quest_choice"}
        if quest["started"] not in flags:
            flags.append(quest["started"])
            await asyncio.to_thread(
                set_story_progress, user_id, progress["scene"], flags,
                progress["completed"]
            )
            try:
                await asyncio.to_thread(record_onboarding_event, user_id, "first_adventure_started")
            except Exception:
                pass
            if action == "marta":
                try:
                    await asyncio.to_thread(record_onboarding_event, user_id, "first_quest_started")
                except Exception:
                    pass
            return {"ok": True, "status": "quest_started", "message": quest["start"]}
        requirements = quest["requirements"]
        next_stage = next(
            ((index, label) for index, (marker, label) in enumerate(requirements) if marker not in flags),
            None,
        )
        if next_stage is not None:
            stage_index, stage_description = next_stage
            return {
                "ok": True,
                "status": "quest_waiting",
                "message": (
                    f"Этап {stage_index + 1} из {len(requirements) + 1}: {stage_description}. "
                    "После этого вернись к заказчику и доложи о находках."
                ),
            }
        granted = await asyncio.to_thread(
            grant_reward_once, user_id, quest["done"], quest["xp"], quest["credits"]
        )
        if not granted:
            return {"ok": True, "status": "quest_done",
                    "message": "Награда за поручение уже получена."}
        if action == "marta":
            try:
                await asyncio.to_thread(record_onboarding_event, user_id, "first_quest_completed")
            except Exception:
                pass
        return {"ok": True, "status": "quest_completed",
                "message": quest["done_text"], "xp": quest["xp"],
                "credits": quest["credits"]}