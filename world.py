"""Free-roam regions for Chronicles of the Abyss.

World discovery is deliberately independent from the main story chapter.
Exploration rewards are one-time and persisted in story_progress flags.
"""
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


WORLD_LOCATIONS = {
    "ashen_village": {
        "name": "Пепельная деревня",
        "icon": "🏚",
        "description": (
            "Дома стоят с открытыми дверями. На столах ещё лежит посуда, "
            "а в колодце вместо воды — тонкий серый пепел. На стене таверны "
            "кто-то много лет выводил одну фразу: «Не отвечай, если услышишь своё имя»."
        ),
        "search_text": (
            "За печью ты находишь тайник бывшего трактирщика. Внутри лежит "
            "небольшой кошель, спрятанный перед последней ночью Эйдраса."
        ),
        "searched_again": "Ты уже обыскал тайник в деревне. Остались только пепел и пустые дома.",
        "reward": {"credits": 35},
        "reward_text": "Получено: 35 кредитов.",
    },
    "whispering_forest": {
        "name": "Шепчущий лес",
        "icon": "🌲",
        "description": (
            "Лес начинается сразу за старым трактом. Ветки тянутся к путникам, "
            "а туман повторяет голоса знакомых людей. Здесь нет птиц, зато на коре "
            "деревьев проступают свежие имена — даже если их никто не вырезал."
        ),
        "search_text": (
            "Под корнями древнего дерева ты находишь знаки следопытов и старую "
            "записку о безопасной тропе. Изучая её, ты лучше понимаешь этот мир."
        ),
        "searched_again": "Ты уже изучил метки следопытов. Новых следов пока нет.",
        "reward": {"xp": 30},
        "reward_text": "Получено: 30 XP.",
    },
    "sunken_archive": {
        "name": "Затонувший архив",
        "icon": "📚",
        "description": (
            "Под разрушенной библиотекой скрывается зал, залитый чёрной водой. "
            "Книги здесь не размокли: их страницы шепчут даты, которые ещё не наступили. "
            "На одной полке стоит том с твоим именем — но страницы вырваны."
        ),
        "search_text": (
            "Ты находишь уцелевший фрагмент летописи. В нём говорится, что Чёрные "
            "врата открывали не один раз — и первое открытие произошло задолго "
            "до падения королевства."
        ),
        "searched_again": "Ты уже изучил доступные записи архива. Остальные полки завалены.",
        "reward": {"xp": 45},
        "reward_text": "Получено: 45 XP и новая зацепка о прошлом мира.",
    },
    "black_marsh": {
        "name": "Чёрное болото",
        "icon": "🌫",
        "description": (
            "Вода здесь неподвижна, даже когда идёт дождь. Из трясины торчат "
            "камни с королевскими печатями. Иногда под поверхностью загораются "
            "огни, будто кто-то идёт по дну с фонарём."
        ),
        "search_text": (
            "В брошенном лагере ты находишь запечатанный медицинский футляр. "
            "Кто-то оставил его для тех, кто придёт после."
        ),
        "searched_again": "Лагерь уже обыскан. Болото снова поглотило все следы.",
        "reward": {"item": "health_potion"},
        "reward_text": "Получено: лечебное зелье.",
    },
    "forgotten_cemetery": {
        "name": "Кладбище безымянных",
        "icon": "🪦",
        "description": (
            "Тысячи надгробий стоят без имён. На некоторых выбиты даты из будущего, "
            "на других — портреты людей, которые ещё живы. В центре кладбища "
            "есть свежая могила, но земля над ней совершенно сухая."
        ),
        "search_text": (
            "Под покосившейся плитой ты находишь пожертвования, оставленные "
            "паломниками до катастрофы. На внутренней стороне плиты выцарапано: "
            "«Память — последняя дверь»."
        ),
        "searched_again": "Ты уже проверил старую плиту. Больше тайников здесь не осталось.",
        "reward": {"credits": 50},
        "reward_text": "Получено: 50 кредитов.",
    },
}


def world_map_keyboard(flags: list[str]) -> InlineKeyboardMarkup:
    rows = []
    for key, location in WORLD_LOCATIONS.items():
        marker = "✓" if f"world_looted_{key}" in flags else "•"
        rows.append([
            InlineKeyboardButton(
                text=f"{marker} {location['icon']} {location['name']}",
                callback_data=f"world:loc:{key}",
            )
        ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def location_keyboard(location_id: str, searched: bool) -> InlineKeyboardMarkup:
    rows = []
    if not searched:
        rows.append([
            InlineKeyboardButton(
                text="🔎 Осмотреть и поискать",
                callback_data=f"world:search:{location_id}",
            )
        ])
    else:
        rows.append([
            InlineKeyboardButton(text="🔎 Осмотреть ещё раз", callback_data=f"world:search:{location_id}")
        ])
    rows.append([InlineKeyboardButton(text="🧭 Вернуться к карте", callback_data="world:map")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def world_text(location_id: str, flags: list[str]) -> str:
    location = WORLD_LOCATIONS[location_id]
    visited = f"world_looted_{location_id}" in flags
    status = "Ты уже исследовал это место." if visited else "Это место ещё хранит неизвестные тайны."
    return (
        f"{location['icon']} {location['name'].upper()}\n\n"
        f"{location['description']}\n\n{status}"
    )
