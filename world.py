"""Free-roam world, one-time encounters, travel and an optional side quest."""
import random
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


WORLD_LOCATIONS = {
    "ashen_village": {
        "name": "Пепельная деревня", "icon": "🏚",
        "description": "Дома стоят с открытыми дверями. На столах ещё лежит посуда, а в колодце вместо воды — тонкий серый пепел. На стене таверны кто-то вывел: «Не отвечай, если услышишь своё имя».",
        "search_text": "За печью ты находишь тайник бывшего трактирщика. Внутри лежит кошель, спрятанный перед последней ночью Эйдраса.",
        "searched_again": "Ты уже обыскал тайник. Остались только пепел и пустые дома.",
        "reward": {"credits": 35}, "reward_text": "Получено: 35 кредитов.",
        "neighbors": ["whispering_forest", "sunken_archive"],
    },
    "whispering_forest": {
        "name": "Шепчущий лес", "icon": "🌲",
        "description": "Ветки тянутся к путникам, а туман повторяет голоса знакомых людей. На коре проступают свежие имена — даже если их никто не вырезал.",
        "search_text": "Под корнями древнего дерева ты находишь знаки следопытов и записку о безопасной тропе.",
        "searched_again": "Ты уже изучил метки следопытов. Новых следов пока нет.",
        "reward": {"xp": 30}, "reward_text": "Получено: 30 XP.",
        "neighbors": ["ashen_village", "black_marsh"],
    },
    "sunken_archive": {
        "name": "Затонувший архив", "icon": "📚",
        "description": "Под разрушенной библиотекой скрыт зал чёрной воды. Книги не размокли: страницы шепчут даты, которые ещё не наступили. На полке стоит том с твоим именем.",
        "search_text": "Ты находишь фрагмент летописи: Чёрные врата открывали не один раз, а первое открытие произошло задолго до падения королевства.",
        "searched_again": "Ты уже изучил доступные записи. Остальные полки завалены.",
        "reward": {"xp": 45}, "reward_text": "Получено: 45 XP и зацепка о прошлом мира.",
        "neighbors": ["ashen_village", "forgotten_cemetery"],
    },
    "black_marsh": {
        "name": "Чёрное болото", "icon": "🌫",
        "description": "Вода неподвижна даже под дождём. Из трясины торчат камни с королевскими печатями. Под поверхностью иногда загораются огни.",
        "search_text": "В брошенном лагере ты находишь запечатанный медицинский футляр.",
        "searched_again": "Лагерь уже обыскан. Болото снова поглотило все следы.",
        "reward": {"item": "health_potion"}, "reward_text": "Получено: лечебное зелье.",
        "neighbors": ["whispering_forest", "forgotten_cemetery"],
    },
    "forgotten_cemetery": {
        "name": "Кладбище безымянных", "icon": "🪦",
        "description": "Тысячи надгробий стоят без имён. На некоторых выбиты даты из будущего, на других — портреты ещё живых людей. В центре кладбища есть свежая могила.",
        "search_text": "Под плитой ты находишь пожертвования паломников. На камне выцарапано: «Память — последняя дверь».",
        "searched_again": "Ты уже проверил старую плиту. Больше тайников здесь нет.",
        "reward": {"credits": 50}, "reward_text": "Получено: 50 кредитов.",
        "neighbors": ["sunken_archive", "black_marsh"],
    },
}

ENCOUNTERS = {
    "ashen_village": {
        "stranger": {"text": "У колодца сидит незнакомец в дорожном плаще. Он утверждает, что слышал голос из-под земли и предлагает поделиться находкой.", "choices": {"share": ("🤝 Поделиться припасами", 15, 20), "refuse": ("🚶 Отказаться", 0, 0)}},
        "bell": {"text": "На пустой колокольне сам собой качается язык колокола. Под ним лежит записка с предупреждением о Чёрных вратах.", "choices": {"read": ("📜 Прочитать записку", 20, 0), "leave": ("🌫 Уйти", 5, 0)}},
    },
    "whispering_forest": {
        "stag": {"text": "Между деревьями появляется белый олень. Он не боится тебя и смотрит в сторону старой тропы.", "choices": {"follow": ("🌲 Последовать за ним", 25, 0), "stay": ("🧭 Остаться на тропе", 10, 10)}},
        "tracks": {"text": "Ты замечаешь свежие следы, которые внезапно обрываются у дерева. На коре выцарапан знак следопытов.", "choices": {"study": ("🔎 Изучить знак", 20, 0), "move": ("🚶 Продолжить путь", 5, 10)}},
    },
    "sunken_archive": {
        "voice": {"text": "Из закрытого шкафа доносится голос: «Назови то, что было стёрто». На дверце проступают три символа.", "choices": {"answer": ("🔮 Ответить символам", 30, 0), "close": ("🔒 Запереть шкаф", 5, 15)}},
        "scribe": {"text": "Призрачный писец протягивает страницу, но чернила на ней движутся, складываясь в твоё имя.", "choices": {"take": ("📜 Взять страницу", 20, 15), "return": ("🕯 Вернуть страницу", 10, 0)}},
    },
    "black_marsh": {
        "lantern": {"text": "В болоте вспыхивает фонарь. Рядом слышится тихий зов о помощи.", "choices": {"approach": ("🕯 Подойти к огню", 25, 0), "avoid": ("↩️ Обойти стороной", 5, 15)}},
        "herbs": {"text": "На сухом островке растут редкие светящиеся травы. Их корни уходят глубоко в чёрную воду.", "choices": {"collect": ("🌿 Собрать образцы", 15, 20), "leave": ("🚶 Не рисковать", 5, 0)}},
    },
    "forgotten_cemetery": {
        "keeper": {"text": "Смотритель кладбища спрашивает: «Если мёртвые помнят тебя, кто тогда живой?»", "choices": {"answer": ("🗝 Ответить: «Тот, кто выбирает»", 30, 0), "silent": ("🤫 Промолчать", 10, 10)}},
        "grave": {"text": "Из свежей могилы доносится стук. Земля вокруг неё совершенно сухая.", "choices": {"open": ("⛏ Осторожно раскопать", 20, 15), "leave": ("🪦 Оставить могилу", 5, 0)}},
    },
}


def _has(flags, prefix):
    return next((flag for flag in flags if flag.startswith(prefix)), None)


def world_map_keyboard(flags):
    rows = []
    for key, location in WORLD_LOCATIONS.items():
        marker = "✓" if f"world_looted_{key}" in flags else "•"
        rows.append([InlineKeyboardButton(text=f"{marker} {location['icon']} {location['name']}", callback_data=f"world:loc:{key}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def location_keyboard(location_id, searched, flags=None):
    flags = list(flags or [])
    if isinstance(searched, bool):
        is_searched = searched
    else:
        is_searched = f"world_looted_{location_id}" in flags
    rows = []
    if not is_searched:
        rows.append([InlineKeyboardButton(text="🔎 Осмотреть и поискать", callback_data=f"world:search:{location_id}")])
    else:
        rows.append([InlineKeyboardButton(text="🔎 Осмотреть ещё раз", callback_data=f"world:search:{location_id}")])
    done_prefix = f"world_event_done_{location_id}_"
    pending_prefix = f"world_event_pending_{location_id}_"
    if not _has(flags, done_prefix):
        label = "🎭 Продолжить встречу" if _has(flags, pending_prefix) else "🎲 Случайная встреча"
        rows.append([InlineKeyboardButton(text=label, callback_data=f"world:encounter:{location_id}")])
    if location_id == "ashen_village" and "quest_archive_done" not in flags:
        rows.append([InlineKeyboardButton(text="🧓 Поговорить с Мартой", callback_data="world:npc:marta")])
    for neighbor in WORLD_LOCATIONS[location_id]["neighbors"]:
        loc = WORLD_LOCATIONS[neighbor]
        rows.append([InlineKeyboardButton(text=f"➡️ Путь: {loc['name']}", callback_data=f"world:travel:{neighbor}")])
    rows.append([InlineKeyboardButton(text="🧭 Вернуться к карте", callback_data="world:map")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def world_text(location_id, flags):
    location = WORLD_LOCATIONS[location_id]
    visited = f"world_looted_{location_id}" in flags
    status = "Ты уже исследовал тайник этого места." if visited else "Это место ещё хранит неизвестные тайны."
    return f"{location['icon']} {location['name'].upper()}\n\n{location['description']}\n\n{status}"


def choose_encounter(location_id):
    return random.choice(list(ENCOUNTERS[location_id]))


def encounter_text(location_id, encounter_id):
    return ENCOUNTERS[location_id][encounter_id]["text"]


def encounter_keyboard(location_id, encounter_id):
    choices = ENCOUNTERS[location_id][encounter_id]["choices"]
    rows = [[InlineKeyboardButton(text=label, callback_data=f"world:event:{location_id}:{encounter_id}:{choice}")]
            for choice, (label, _, _) in choices.items()]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def encounter_reward(location_id, encounter_id, choice):
    return ENCOUNTERS[location_id][encounter_id]["choices"].get(choice)


def pending_encounter(flags, location_id):
    prefix = f"world_event_pending_{location_id}_"
    value = _has(flags, prefix)
    return value[len(prefix):] if value else None
