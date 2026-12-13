"""Shared quest journal projection built from existing persistent story flags."""

from endless_quest_service import active_endless_job, endless_job_progress, JOB_LABELS


QUEST_METADATA = {
    # id: (difficulty, label, type, type label)
    "archive_help": ("hard", "Сложная", "side", "Поручение"),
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
    "daily_world": ("normal", "Обычная", "daily", "Ежедневное"),
    "five_hundred_credits": ("normal", "Обычная", "challenge", "Испытание"),
    "silent_name": ("very_hard", "Очень сложная", "hidden", "Скрытое поручение"),
    "endless_job": ("adaptive", "Адаптивная", "repeatable", "Бесконечное поручение"),
}


# Ordered exploration requirements; completion still uses the existing one-time reward flags.
QUEST_STAGE_REQUIREMENTS = {
    "marta": [
        ("world_looted_sunken_archive", "найди страницу в Затонувшем архиве"),
        ("world_found_1_0", "разыщи второе свидетельство в Шепчущем лесу"),
    ],
    "scout": [
        ("world_found_1_0", "изучи метки в Шепчущем лесу"),
        ("world_found_0_-1", "проверь старый дозорный пост на Кладбище безымянных"),
    ],
    "keeper": [
        ("world_found_0_-1", "исследуй старую могилу на Кладбище безымянных"),
        ("world_found_-1_0", "найди погребальный знак в Чёрном болоте"),
    ],
    "mire": [
        ("world_found_-1_0", "найди след сигнального огня в Чёрном болоте"),
        ("world_looted_sunken_archive", "сверь знак с записями в Затонувшем архиве"),
    ],
    "cartographer": [
        ("world_found_2_0", "найди звёздную пластину в Старой обсерватории"),
        ("world_found_1_0", "сверь созвездие с метками в Шепчущем лесу"),
    ],
}


def _quest_stage_state(flags, action, started, done, available_text, return_text):
    requirements = QUEST_STAGE_REQUIREMENTS[action]
    total = len(requirements) + 1
    if done:
        return total, total, "Поручение выполнено"
    if not started:
        return 0, total, available_text
    next_stage = next(
        (index for index, (marker, _description) in enumerate(requirements) if marker not in flags),
        len(requirements),
    )
    if next_stage == len(requirements):
        return next_stage, total, return_text
    return next_stage, total, f"Этап {next_stage + 1}: {requirements[next_stage][1]}"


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
    archive_progress, archive_total, archive_step = _quest_stage_state(
        flags, "marta", archive_started, archive_done,
        "Поговори с Мартой в Пепельной деревне",
        "Вернись к Марте в Пепельную деревню и передай оба свидетельства",
    )
    archive_status = "completed" if archive_done else ("active" if archive_started else "available")

    floor = int(player.get("floor", 1))
    credits = int(player.get("credits", 0))
    scout_started = "quest_scout_started" in flags
    scout_done = "quest_scout_done" in flags
    scout_progress, scout_total, scout_objective = _quest_stage_state(
        flags, "scout", scout_started, scout_done,
        "Поговори со следопытом Реном в Шепчущем лесу",
        "Вернись к Рену в Шепчущий лес с двумя отметками",
    )
    scout_status = "completed" if scout_done else ("active" if scout_started else "available")

    keeper_started = "quest_keeper_started" in flags
    keeper_done = "quest_keeper_done" in flags
    keeper_progress, keeper_total, keeper_objective = _quest_stage_state(
        flags, "keeper", keeper_started, keeper_done,
        "Поговори со смотрителем Эдриком на Кладбище безымянных",
        "Вернись к Эдрику и передай оба погребальных свидетельства",
    )
    keeper_status = "completed" if keeper_done else ("active" if keeper_started else "available")

    mire_started = "quest_mire_started" in flags
    mire_done = "quest_mire_done" in flags
    mire_progress, mire_total, mire_objective = _quest_stage_state(
        flags, "mire", mire_started, mire_done,
        "Поговори с искательницей Иарой у Чёрного болота",
        "Вернись к Иаре и объясни, что связывает болото с архивом",
    )
    mire_status = "completed" if mire_done else ("active" if mire_started else "available")

    observatory_started = "quest_observatory_started" in flags
    observatory_done = "quest_observatory_done" in flags
    observatory_progress, observatory_total, observatory_objective = _quest_stage_state(
        flags, "cartographer", observatory_started, observatory_done,
        "Поговори с картографом Севиром у Старой обсерватории",
        "Вернись к Севиру с пластиной и сравнительной отметкой",
    )
    observatory_status = "completed" if observatory_done else ("active" if observatory_started else "available")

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
         "objective":archive_step,"progress":{"current":archive_progress,"total":archive_total},"reward":"70 XP · 60 кредитов"},
        {"id":"scout_traces","title":"Следы пропавшего дозора","category":"Поручение NPC","icon":"🧭",
         "status":scout_status,"description":"Помоги следопыту Рену восстановить безопасную тропу через Шепчущий лес.",
         "objective":scout_objective,"progress":{"current":scout_progress,"total":scout_total},"reward":"55 XP · 45 кредитов"},
        {"id":"keeper_seal","title":"Печать последнего имени","category":"Поручение NPC","icon":"🪦",
         "status":keeper_status,"description":"Помоги смотрителю Эдрику вернуть покой безымянной могиле.",
         "objective":keeper_objective,"progress":{"current":keeper_progress,"total":keeper_total},"reward":"65 XP · 50 кредитов"},
        {"id":"mire_signal","title":"Фонарь под трясиной","category":"Поручение NPC","icon":"🕯",
         "status":mire_status,"description":"Помоги искательнице Иаре выяснить, почему погас сигнальный огонь в Чёрном болоте.",
         "objective":mire_objective,"progress":{"current":mire_progress,"total":mire_total},"reward":"75 XP · 55 кредитов"},
        {"id":"observatory_map","title":"Карта звёзд без неба","category":"Поручение NPC","icon":"🔭",
         "status":observatory_status,"description":"Помоги картографу Севиру восстановить созвездие, исчезнувшее с небосвода.",
         "objective":observatory_objective,"progress":{"current":observatory_progress,"total":observatory_total},"reward":"85 XP · 65 кредитов"},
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
    # Repeatable exploration contracts are projected from the same persistent world flags.
    endless_job = active_endless_job(flags)
    repeatable_unlocked = any(marker in flags for marker in (
        "quest_archive_done", "quest_scout_done", "quest_keeper_done",
        "quest_mire_done", "quest_observatory_done",
    ))
    if endless_job:
        current, total = endless_job_progress(player.get("id"), endless_job, flags)
        level = max(1, int(player.get("level", 1)))
        tier = max(1, min(5, 1 + (level - 1) // 10))
        objective_labels = {
            "explore": f"Обыщи местность {endless_job['x']} : {endless_job['y']}.",
            "hunt": "Победи двух противников в мировых столкновениях.",
            "gather": f"Собери припасы в двух точках маршрута.",
            "delivery": f"Найди груз по координатам {endless_job['x']} : {endless_job['y']} и вернись к NPC.",
            "patrol": "Исследуй обе точки патрульного маршрута.",
            "escort": "Доведи выжившего до указанной точки и вернись к заказчику.",
        }
        quests.append({
            "id": "endless_job",
            "title": f"{endless_job['npc_name']} · {JOB_LABELS.get(endless_job["kind"], "Поручение")}",
            "category": "Бесконечное поручение",
            "icon": "♾️",
            "status": "active",
            "description": "Повторяемое поручение мира. После сдачи можно сразу получить следующее.",
            "objective": ("Вернись к заказчику: цель достигнута." if current >= total
                          else objective_labels.get(endless_job["kind"], "Выполни поручение.")),
            "progress": {"current": current, "total": total},
            "reward": f"{25 + tier * 8} XP · {15 + tier * 7} кредитов",
        })
    elif repeatable_unlocked:
        quests.append({
            "id": "endless_job",
            "title": "Бесконечные поручения",
            "category": "Повторяемые задания",
            "icon": "♾️",
            "status": "available",
            "description": "После завершения поручения NPC открываются новые задания на исследование мира.",
            "objective": "Вернись к Марте, Рену, Эдрику, Иаре или Севиру и получи следующее поручение.",
            "progress": {"current": 0, "total": 1},
            "reward": "Опыт · кредиты",
        })

    # One UTC-day world contract rotates between survey, gathering and hunting.
    if today:
        from daily_quest_service import daily_progress
        daily = daily_progress(player.get("id"), today, flags)
        daily_objectives = {
            "survey": "Исследуй одну ещё не обысканную местность.",
            "gather": "Обыщи две местности и собери припасы.",
            "hunt": "Победи двух противников в мировых столкновениях.",
        }
        quests.append({
            "id": "daily_world",
            "title": daily["title"],
            "category": "Ежедневное поручение",
            "icon": "📅",
            "status": "completed" if daily["completed"] else "active",
            "description": "Новое поручение появляется каждый день по UTC. Прогресс засчитывается во время обычного исследования и мировых столкновений.",
            "objective": "Поручение дня выполнено." if daily["completed"] else daily_objectives[daily["kind"]],
            "progress": {
                "current": daily["total"] if daily["completed"] else daily["current"],
                "total": daily["total"],
            },
            "reward": "{} XP · {} кредитов".format(*daily["reward"]),
        })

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
