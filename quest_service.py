"""Shared quest journal projection built from existing persistent story flags."""


QUEST_METADATA = {
    # id: (difficulty, label, type, type label)
    "archive_help": ("normal", "Обычная", "side", "Поручение"),
    "scout_traces": ("hard", "Сложная", "side", "Поручение"),
    "keeper_seal": ("hard", "Сложная", "side", "Поручение"),
    "mire_signal": ("hard", "Сложная", "side", "Поручение"),
    "observatory_map": ("very_hard", "Очень сложная", "side", "Поручение"),
    "watchfire_chain": ("legendary", "Легендарная", "chain", "Цепочка"),
    "story_first_episode": ("story", "Сюжетная", "main", "Основная история"),
    "help_traveler": ("normal", "Обычная", "story_side", "Сюжетное поручение"),
    "ancient_rune": ("normal", "Обычная", "exploration", "Исследование"),
    "first_victory": ("easy", "Простая", "challenge", "Испытание"),
    "fourth_floor": ("hard", "Сложная", "challenge", "Испытание"),
    "daily_reward": ("easy", "Простая", "daily", "Ежедневное"),
    "five_hundred_credits": ("normal", "Обычная", "challenge", "Испытание"),
    "silent_name": ("very_hard", "Очень сложная", "hidden", "Скрытое поручение"),
}


def build_quest_log(player, progress, daily_claim=None, today=None):
    # sqlite3.Row supports keyed access but not dict.get(); normalize once.
    player = dict(player)
    flags = {value for value in progress.get("flags", []) if isinstance(value, str)}
    scene = int(progress.get("scene", 0) or 0)
    story_done = bool(progress.get("completed")) or scene >= 3
    daily_done = bool(today and daily_claim == today)
    tower_cleared = bool(player.get("tower_cleared"))
    archive_started = "quest_archive_started" in flags
    archive_done = "quest_archive_done" in flags
    archive_found = "world_looted_sunken_archive" in flags
    if archive_done:
        archive_status, archive_progress, archive_step = "completed", 2, "Страница возвращена Марте"
    elif archive_started:
        archive_status, archive_progress = "active", (1 if archive_found else 0)
        archive_step = "Вернись к Марте в Пепельную деревню" if archive_found else "Найди страницу в Затонувшем архиве"
    else:
        archive_status, archive_progress, archive_step = "available", 0, "Поговори с Мартой в Пепельной деревне"

    floor = int(player.get("floor", 1))
    credits = int(player.get("credits", 0))
    scout_started = "quest_scout_started" in flags
    scout_done = "quest_scout_done" in flags
    scout_found = "world_found_1_0" in flags
    scout_status = "completed" if scout_done else ("active" if scout_started else "available")
    scout_objective = ("Поручение выполнено" if scout_done else
                       "Вернись к Рену в Шепчущий лес" if scout_started and scout_found else
                       "Найди метки старого дозора в Шепчущем лесу" if scout_started else
                       "Поговори со следопытом Реном в Шепчущем лесу")

    keeper_started = "quest_keeper_started" in flags
    keeper_done = "quest_keeper_done" in flags
    keeper_found = "world_found_0_-1" in flags
    keeper_status = "completed" if keeper_done else ("active" if keeper_started else "available")
    keeper_objective = ("Поручение выполнено" if keeper_done else
                        "Вернись к Эдрику на Кладбище безымянных" if keeper_started and keeper_found else
                        "Исследуй старую могилу на Кладбище безымянных" if keeper_started else
                        "Поговори со смотрителем Эдриком на Кладбище безымянных")

    mire_started = "quest_mire_started" in flags
    mire_done = "quest_mire_done" in flags
    mire_found = "world_found_-1_0" in flags
    mire_status = "completed" if mire_done else ("active" if mire_started else "available")
    mire_objective = ("Поручение выполнено" if mire_done else
                      "Вернись к Иаре у Чёрного болота" if mire_started and mire_found else
                      "Найди знак сигнального поста в Чёрном болоте" if mire_started else
                      "Поговори с искательницей Иарой у Чёрного болота")

    observatory_started = "quest_observatory_started" in flags
    observatory_done = "quest_observatory_done" in flags
    observatory_found = "world_found_2_0" in flags
    observatory_status = "completed" if observatory_done else ("active" if observatory_started else "available")
    observatory_objective = ("Поручение выполнено" if observatory_done else
                             "Вернись к Севиру у Старой обсерватории" if observatory_started and observatory_found else
                             "Найди звёздную пластину в Старой обсерватории" if observatory_started else
                             "Поговори с картографом Севиром у Старой обсерватории")

    watchfire_done = "quest_watchfire_chain_done" in flags
    watchfire_prerequisites = [
        ("quest_archive_done", "задание Марты"),
        ("quest_scout_done", "поручение Рена"),
        ("quest_mire_done", "поручение Иары"),
    ]
    watchfire_progress = sum(1 for marker, _label in watchfire_prerequisites if marker in flags)
    watchfire_missing = [label for marker, label in watchfire_prerequisites if marker not in flags]
    watchfire_status = "completed" if watchfire_done else ("active" if not watchfire_missing else "available")
    watchfire_objective = ("Цепочка завершена" if watchfire_done else
                           "Вернись к Марте и передай три свидетельства" if not watchfire_missing else
                           "Заверши: " + ", ".join(watchfire_missing))

    quests = [
        {"id":"archive_help","title":"Страница, пережившая пепел","category":"Поручение NPC","icon":"🧓",
         "status":archive_status,"description":"Марта просит вернуть страницу с печатью Эйдраса из затонувшего архива.",
         "objective":archive_step,"progress":{"current":archive_progress,"total":2},"reward":"70 XP · 60 кредитов"},
        {"id":"scout_traces","title":"Следы пропавшего дозора","category":"Поручение NPC","icon":"🧭",
         "status":scout_status,"description":"Помоги следопыту Рену восстановить безопасную тропу через Шепчущий лес.",
         "objective":scout_objective,"progress":{"current":2 if scout_done else (1 if scout_started and scout_found else 0),"total":2},"reward":"55 XP · 45 кредитов"},
        {"id":"keeper_seal","title":"Печать последнего имени","category":"Поручение NPC","icon":"🪦",
         "status":keeper_status,"description":"Помоги смотрителю Эдрику вернуть покой безымянной могиле.",
         "objective":keeper_objective,"progress":{"current":2 if keeper_done else (1 if keeper_started and keeper_found else 0),"total":2},"reward":"65 XP · 50 кредитов"},
        {"id":"mire_signal","title":"Фонарь под трясиной","category":"Поручение NPC","icon":"🕯",
         "status":mire_status,"description":"Помоги искательнице Иаре выяснить, почему погас сигнальный огонь в Чёрном болоте.",
         "objective":mire_objective,"progress":{"current":2 if mire_done else (1 if mire_started and mire_found else 0),"total":2},"reward":"75 XP · 55 кредитов"},
        {"id":"observatory_map","title":"Карта звёзд без неба","category":"Поручение NPC","icon":"🔭",
         "status":observatory_status,"description":"Помоги картографу Севиру восстановить созвездие, исчезнувшее с небосвода.",
         "objective":observatory_objective,"progress":{"current":2 if observatory_done else (1 if observatory_started and observatory_found else 0),"total":2},"reward":"85 XP · 65 кредитов"},
        {"id":"watchfire_chain","title":"Три огня дозора","category":"Цепочка поручений","icon":"🔥",
         "status":watchfire_status,"description":"Соедини страницу Эйдраса, карту следопыта Рена и знак Иары, чтобы раскрыть судьбу старого дозора.",
         "objective":watchfire_objective,"progress":{"current":4 if watchfire_done else watchfire_progress,"total":4},"reward":"90 XP · 80 кредитов"},
        {"id":"story_first_episode","title":"Пепел помнит имя","category":"Основная история","icon":"📖",
         "status":"completed" if story_done else "available","description":"Заверши первый сюжетный эпизод. Историю можно проходить в любое время.",
         "objective":"Продолжай историю в разделе «Сюжет».","progress":{"current":3 if story_done else min(scene,2),"total":3},"reward":"Сюжетные открытия"},
        {"id":"help_traveler","title":"Милосердие среди пепла","category":"Сюжетное поручение","icon":"🩹",
         "status":"completed" if "help" in flags else "available","description":"Помоги раненому путнику во время сюжетного эпизода.",
         "objective":"Ищи путника в основной истории.","progress":{"current":1 if "help" in flags else 0,"total":1},"reward":"Сюжетное последствие"},
        {"id":"ancient_rune","title":"Знак древних","category":"Исследование","icon":"🕯",
         "status":"completed" if "rune" in flags else "available","description":"Обнаружь и исследуй древнюю руну.",
         "objective":"Продолжай исследовать сюжетные следы.","progress":{"current":1 if "rune" in flags else 0,"total":1},"reward":"Тайна прошлого"},
        {"id":"first_victory","title":"Первое испытание","category":"Испытание","icon":"⚔️",
         "status":"completed" if floor >= 2 or tower_cleared else "available","description":"Одержи первую победу в Башне.",
         "objective":"Победи противника и открой следующий этаж.","progress":{"current":1 if floor >= 2 or tower_cleared else 0,"total":1},"reward":"Опыт и продвижение по Башне"},
        {"id":"fourth_floor","title":"Глубже в руины","category":"Испытание","icon":"🏰",
         "status":"completed" if floor >= 4 or tower_cleared else "available","description":"Доберись до четвёртого этажа Башни.",
         "objective":"Продвигайся выше по Башне.","progress":{"current":1 if floor >= 4 or tower_cleared else 0,"total":1},"reward":"Доступ к новым испытаниям"},
        {"id":"daily_reward","title":"Знак нового дня","category":"Ежедневное","icon":"🎁",
         "status":"completed" if daily_done else "available","description":"Получи сегодняшнюю ежедневную награду.",
         "objective":"Забери награду командой /daily.","progress":{"current":1 if daily_done else 0,"total":1},"reward":"Ежедневный бонус"},
        {"id":"five_hundred_credits","title":"Запас на чёрный день","category":"Испытание","icon":"💰",
         "status":"completed" if credits >= 500 else "available","description":"Накопи не менее 500 кредитов.",
         "objective":"Исследуй мир, побеждай врагов и торгуй.","progress":{"current":min(500,max(0,credits)),"total":500},"reward":"Испытание"},
    ]
    # Hidden quest appears in the journal only after the player discovers its clue.
    if "quest_silent_name_started" in flags:
        silent_name_done = "quest_silent_name_done" in flags
        quests.append({
            "id": "silent_name",
            "title": "Имя под камнем",
            "category": "Скрытое поручение",
            "icon": "🗝",
            "status": "completed" if silent_name_done else "active",
            "description": "Проследи за знаком на саркофаге и найди последнего знаменосца.",
            "objective": "Поручение завершено" if silent_name_done else "Найди Последнего знаменосца в Крепости расколотого солнца.",
            "progress": {"current": 2 if silent_name_done else 1, "total": 2},
            "reward": "140 XP · 110 кредитов",
        })

    # Additive presentation metadata: legacy flags and quest state remain unchanged.
    for quest in quests:
        difficulty, difficulty_label, quest_type, type_label = QUEST_METADATA.get(
            quest["id"], ("normal", "Обычная", "side", "Поручение")
        )
        quest["difficulty"] = difficulty
        quest["difficulty_label"] = difficulty_label
        quest["quest_type"] = quest_type
        quest["type_label"] = type_label
        current = int(quest.get("progress", {}).get("current", 0))
        total = int(quest.get("progress", {}).get("total", 1))
        if quest["status"] == "completed":
            quest["stage_label"] = "Все этапы завершены"
        elif total > 1 and quest["status"] == "active":
            quest["stage_label"] = f"Этап {min(current + 1, total)} из {total}"
        elif total > 1:
            quest["stage_label"] = f"Предусмотрено этапов: {total}"
        else:
            quest["stage_label"] = "Одно условие"

    completed_count = sum(q["status"] == "completed" for q in quests)
    return {"story_scene":scene,"story_completed":bool(progress.get("completed")),
            "completed_count":completed_count,"total_count":len(quests),
            "active_count":sum(q["status"] == "active" for q in quests),"quests":quests}
