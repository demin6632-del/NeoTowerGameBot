"""Free-roam world, one-time encounters, travel and an optional side quest."""
import hashlib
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


# --- Unbounded coordinate world -------------------------------------------------
import hashlib

# Regions form the travel map. Their boundaries remain traversable after the
# corresponding regional quest has been completed.
REGIONS = {
    "ashen_reach": {
        "name": "Пепельные земли", "description": "Сердце павшего Эйдраса: деревни, леса и затонувшие архивы.",
        "threat": 1, "threat_label": "Низкая",
    },
    "forgotten_mires": {
        "name": "Топи забвения", "description": "Западные болота и погребённые королевские святилища.",
        "threat": 2, "threat_label": "Умеренная",
    },
    "sunfractured_frontier": {
        "name": "Рубеж расколотого солнца", "description": "Восточные крепости, выжженные равнины и старые военные дороги.",
        "threat": 3, "threat_label": "Высокая",
    },
    "northern_wastes": {
        "name": "Северные пустоши", "description": "Холодные перевалы, ледяные руины и забытые дозорные башни.",
        "threat": 3, "threat_label": "Высокая",
    },
    "drowned_coast": {
        "name": "Затонувшее побережье", "description": "Прибрежные низины, затопленные гавани и следы исчезнувшего флота.",
        "threat": 2, "threat_label": "Умеренная",
    },
}

REGION_UNLOCK_REQUIREMENTS = {
    "ashen_reach": None,
    "forgotten_mires": "quest_mire_done",
    "sunfractured_frontier": "quest_observatory_done",
    "northern_wastes": "quest_keeper_done",
    "drowned_coast": "quest_archive_done",
}

REGION_UNLOCK_HINTS = {
    "ashen_reach": "Стартовая область доступна с самого начала.",
    "forgotten_mires": "Заверши поручение искательницы Иары в Чёрном болоте.",
    "sunfractured_frontier": "Помоги картографу Севиру восстановить карту обсерватории.",
    "northern_wastes": "Выполни поручение смотрителя Эдрика на Кладбище безымянных.",
    "drowned_coast": "Найди страницу с печатью Эйдраса для Марты.",
}

REGION_RECOMMENDED_LEVELS = {
    "ashen_reach": 1,
    "forgotten_mires": 3,
    "sunfractured_frontier": 6,
    "northern_wastes": 7,
    "drowned_coast": 4,
}


def region_is_unlocked(region_id, flags, current_region=None):
    """Check region access without invalidating legacy saves already inside a region."""
    if region_id not in REGIONS:
        return False
    if region_id == "ashen_reach" or region_id == current_region:
        return True
    if f"world_region_discovered_{region_id}" in flags:
        return True
    requirement = REGION_UNLOCK_REQUIREMENTS.get(region_id)
    return requirement is None or requirement in flags


def region_catalog(flags, x=0, y=0):
    current = region_for_coordinates(x, y)["id"]
    result = []
    for region_id, region in REGIONS.items():
        unlocked = region_is_unlocked(region_id, flags, current_region=current)
        discovered = (region_id == current or
                      f"world_region_discovered_{region_id}" in flags)
        result.append({
            "id": region_id,
            **region,
            "recommended_level": REGION_RECOMMENDED_LEVELS[region_id],
            "unlocked": unlocked,
            "discovered": discovered,
            "current": region_id == current,
            "unlock_hint": REGION_UNLOCK_HINTS[region_id],
        })
    return result


def region_for_coordinates(x, y):
    """Return a stable region definition for any world coordinate."""
    x, y = int(x), int(y)
    if x <= -3:
        key = "forgotten_mires"
    elif x >= 3:
        key = "sunfractured_frontier"
    elif y <= -3:
        key = "northern_wastes"
    elif y >= 3:
        key = "drowned_coast"
    else:
        key = "ashen_reach"
    return {"id": key, **REGIONS[key]}


LANDMARKS = {
    (0, 0): ("ashen_village", "🏚", "Пепельная деревня",
             "Дома стоят с открытыми дверями. На стене таверны предупреждение: «Не отвечай, если услышишь своё имя». Здесь начинается твой путь."),
    (1, 0): ("whispering_forest", "🌲", "Шепчущий лес",
             "Ветки тянутся к путникам, а туман повторяет голоса знакомых людей. На коре проступают свежие имена."),
    (0, 1): ("sunken_archive", "📚", "Затонувший архив",
             "Под разрушенной библиотекой скрыт зал чёрной воды. Страницы шепчут даты, которые ещё не наступили."),
    (-1, 0): ("black_marsh", "🌫", "Чёрное болото",
              "Вода неподвижна даже под дождём. Из трясины торчат камни с королевскими печатями."),
    (0, -1): ("forgotten_cemetery", "🪦", "Кладбище безымянных",
              "Тысячи надгробий стоят без имён. На некоторых выбиты даты из будущего."),
    (2, 0): ("old_observatory", "🔭", "Старая обсерватория",
             "Купол расколот, а бронзовые линзы смотрят в небо, которого больше нет. На полу выцарапана карта созвездий."),
    (-4, 0): ("king_sarcophagus", "⚰️", "Склеп королей",
              "Под чёрным холмом стоят саркофаги правителей Эйдраса. На крышках нет имён, но один из камней тёплый, словно внутри кто-то дышит."),
    (4, 0): ("sunfractured_keep", "🏰", "Крепость расколотого солнца",
             "Золотые стены расколоты ударом изнутри. Над воротами застыл солнечный диск, рассечённый надвое; за бойницами движутся тени."),
    (0, -2): ("winter_sanctuary", "❄️", "Затерянное зимнее святилище",
             "За погребённой аркой открывается зал из синего льда. Снег падает здесь с невидимого неба, а в центре мерцает древний маяк, вокруг которого лежат осколки замёрзшей магии."),
    (0, -4): ("northwatch_pass", "🏔️", "Северный дозорный перевал",
              "Узкая дорога уходит в ледяные облака. На сторожевой башне горит огонь, хотя дозор давно считается погибшим."),
    (0, 4): ("drowned_harbor", "⚓", "Затонувшая гавань",
             "Мачты кораблей торчат из серой воды, как надгробия. Под пирсом слышен размеренный стук, будто кто-то подаёт сигнал из глубины."),
    (1, 1): ("witness_vault", "🗝️", "Хранилище Свидетеля",
             "За узким проломом скрыта камера хранителей. На двери две печати: одна принадлежит Элиану, другая повторяет твой коронный шрам."),
    (2, -8): ("echo_rift", "🔹", "Разлом за пределами Бездны",
             "За ледяной завесой открывается узкая трещина в пространстве. Снег обрывается у её края, а из глубины доносится голос, который произносит твоё имя раньше, чем ты успеваешь его вспомнить."),
    (3, -8): ("last_standard_bearer", "🏴", "Последний рубеж",
             "Среди обломков древней дороги стоит одинокий каменный столб. На нём висит знамя без герба — ткань не шевелится даже на ветру. Рядом виден силуэт в потемневших доспехах."),
    (0, 2): ("nameless_gallery", "🜂", "Галерея без имён",
             "Под каменной площадкой тянется зал без дверей. На стенах высечены маршруты, которых нет ни на одной карте Башни."),
    (-1, 1): ("ash_mirror_trap", "🪞", "Зеркальная ловушка",
              "В узком проходе стоят три зеркальные плиты. Одна отражает тебя с опозданием, другая — без тени, третья показывает пустой коридор."),
}

BIOMES = [
    ("🌲", "Сумрачная чаща", "Под плотными кронами почти не видно неба. Между корнями прячутся старые следы."),
    ("🌫", "Серая пустошь", "Ветер гонит по земле пепел. Среди камней попадаются остатки давно забытых дорог."),
    ("🪨", "Разбитое нагорье", "Острые скалы поднимаются над треснувшей землёй. В расщелинах мерцают странные огни."),
    ("🌾", "Мёртвые поля", "Высокая сухая трава шелестит без ветра. Иногда в ней видны силуэты."),
    ("🕯", "Земли старых святынь", "Полуразрушенные святилища отмечают места, где когда-то поклонялись неизвестным богам."),
    ("💧", "Затопленные низины", "Тёмная вода скрывает старые дороги и фундаменты исчезнувших поселений."),
    ("❄️", "Холодные рубежи", "Земля покрыта инеем, а воздух звенит от далёкого невидимого колокола."),
]

REGIONAL_BIOMES = {
    "ashen_reach": [
        ("🌫", "Пепельная равнина", "Под ногами хрустит серый пепел. Из земли выступают обугленные балки старых домов."),
        ("🌲", "Шёпотная чаща", "Тонкие ветви переплетаются над тропой, а туман повторяет последние слова путников."),
        ("🕯", "Поля забытых святынь", "Обвалившиеся алтари отмечают места, где когда-то просили защиты у безымянных богов."),
    ],
    "forgotten_mires": [
        ("🌿", "Корневые топи", "Чёрные корни поднимаются из вязкой воды и медленно смыкаются за спиной."),
        ("🫧", "Кипящие трясины", "На поверхности болот лопаются мутные пузыри, выпуская запах старых погребений."),
        ("🪷", "Острова мёртвого лотоса", "Бледные цветы растут на островках костей; их лепестки светятся в сумерках."),
    ],
    "sunfractured_frontier": [
        ("☀️", "Выжженные плато", "Солнце отражается от стекловидной корки земли, оставшейся после древнего огня."),
        ("⚙️", "Поля сломанных машин", "Среди ржавых шагающих корпусов до сих пор вспыхивают незнакомые сигналы."),
        ("🏜️", "Пески расколотого света", "Ветер переносит золотистую пыль, скрывая траншеи павшей солнечной армии."),
    ],
    "northern_wastes": [
        ("❄️", "Инейные пустоши", "Снег укрывает следы, но не заглушает далёкий звон дозорных колоколов."),
        ("🏔️", "Ледяные карнизы", "Узкие тропы проходят над бездонными разломами, где мерцает синее сияние."),
        ("🌌", "Ночи синего пламени", "На снегу вспыхивают холодные огни, складываясь в силуэты давно погибших стражей."),
    ],
    "drowned_coast": [
        ("🌊", "Приливные руины", "Вода то открывает, то скрывает каменные улицы затонувшего города."),
        ("⚓", "Кладбище кораблей", "Обломки судов торчат из ила, а цепи под водой натянуты, словно кто-то тянет их снизу."),
        ("🐚", "Берег чёрных раковин", "На влажном песке остаются раковины с голосами утонувших моряков."),
    ],
}

REGIONAL_FEATURES = {
    "ashen_reach": [
        "На обугленной двери виден свежий след ладони.",
        "Из колодца доносится металлический стук.",
        "На пепле проступает карта, ведущая к старому дозору.",
    ],
    "forgotten_mires": [
        "Из воды торчит королевская печать, покрытая живыми корнями.",
        "На илистом берегу видны следы, уходящие под воду.",
        "Над трясиной кружат светляки, складываясь в предупреждающий знак.",
    ],
    "sunfractured_frontier": [
        "В разбитом шлеме мерцает незатухшее солнечное ядро.",
        "По камням пробегает импульс древней боевой сети.",
        "Вдалеке слышен скрежет тяжёлых механизмов.",
    ],
    "northern_wastes": [
        "На снегу тянется цепочка следов, которые внезапно обрываются.",
        "Из-под льда доносится размеренный стук дозорного колокола.",
        "На скале вырезан знак ледяного ордена.",
    ],
    "drowned_coast": [
        "Волна выносит на берег обломок корабельного журнала.",
        "Под водой вспыхивает фонарь, хотя гавань давно пуста.",
        "На мокром песке видны свежие следы босых ног.",
    ],
}

CHEST_TYPES = {
    "ordinary": {
        "name": "Обычный сундук",
        "description": "Старый дорожный сундук. Дерево потемнело от времени, но замок давно проржавел.",
        "required_key": None,
        "required_key_name": None,
        "image": "props/iron_chest.png",
    },
    "locked": {
        "name": "Запертый сундук",
        "description": "Крепкий металлический замок удерживает крышку. Внутри явно спрятано что-то ценное.",
        "required_key": "common_key",
        "required_key_name": "🗝️ Медный ключ",
        "image": "props/iron_chest.png",
    },
    "ancient": {
        "name": "Древний сундук",
        "description": "На крышке высечены знаки исчезнувшей цивилизации. Из щелей пробивается слабое сияние.",
        "required_key": "ancient_key",
        "required_key_name": "🗝️ Древний ключ",
        "image": "props/gold_chest.png",
    },
    "cursed": {
        "name": "Проклятый сундук",
        "description": "Чёрные руны покрывают крышку. От сундука веет холодом, но внутри может храниться редкая реликвия.",
        "required_key": "cursed_sigil",
        "required_key_name": "🔮 Печать снятия проклятия",
        "image": "props/gold_chest.png",
    },
}


def coordinate_chest(x, y):
    """Return a deterministic chest encounter for a minority of world tiles."""
    digest = hashlib.sha256(f"chest:{int(x)}:{int(y)}".encode("utf-8")).digest()
    if digest[0] % 5 != 0:
        return None
    threat = region_for_coordinates(x, y)["threat"]
    roll = digest[1] % 100
    thresholds = {
        1: (65, 87, 97),
        2: (42, 68, 92),
        3: (22, 43, 78),
    }[threat]
    chest_type = (
        "ordinary" if roll < thresholds[0] else
        "locked" if roll < thresholds[1] else
        "ancient" if roll < thresholds[2] else "cursed"
    )
    return {"id": chest_type, **CHEST_TYPES[chest_type]}


def coordinate_chest_reward(x, y, chest_type):
    """Stable reward roll: refreshing or retrying cannot reroll a chest."""
    digest = hashlib.sha256(f"chest-loot:{int(x)}:{int(y)}:{chest_type}".encode("utf-8")).digest()
    threat = region_for_coordinates(x, y)["threat"]
    loot_threat = 3 if chest_type in {"ancient", "cursed"} else threat
    pool = BONUS_LOOT_POOLS[loot_threat]
    roll = digest[0] % 100
    cumulative = 0
    bonus_item = pool[-1][0]
    for item_id, weight in pool:
        cumulative += weight
        if roll < cumulative:
            bonus_item = item_id
            break
    material = material_for_loot_tier(regional_loot_tier(x, y)["id"])
    return {
        "xp": 18 + digest[1] % 18 + (8 if chest_type in {"ancient", "cursed"} else 0),
        "credits": 18 + digest[2] % 35 + (15 if chest_type in {"ancient", "cursed"} else 0),
        "material": material,
        "material_quantity": 1 + digest[3] % (3 if threat > 1 else 2),
        "bonus_item": bonus_item,
        "bonus_quantity": 1,
        "loot_tier": "rare" if chest_type in {"ancient", "cursed"} else regional_loot_tier(x, y)["id"],
        "loot_tier_label": "Редкая" if chest_type in {"ancient", "cursed"} else regional_loot_tier(x, y)["label"],
    }


def coordinate_chest_keyboard(x, y, chest):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=("🔮 Использовать печать · открыть сундук" if chest.get("id") == "cursed" else (f"🔓 Открыть · {chest['required_key_name']}" if chest.get("required_key") else "🔓 Открыть сундук")),
            callback_data=f"world:open_chest:{int(x)}:{int(y)}",
        )],
        *([[InlineKeyboardButton(text="⚠️ Попытаться без ключа", callback_data=f"world:force_open_chest:{int(x)}:{int(y)}")]] if chest.get("required_key") else []),
        [InlineKeyboardButton(text="↩️ Вернуться к местности", callback_data=f"world:here:{int(x)}:{int(y)}")],
    ])


def coordinate_key(x, y):
    return f"{int(x)}_{int(y)}"

def position_from_flags(flags):
    for flag in flags:
        if flag.startswith("world_pos_"):
            try:
                x, y = flag[len("world_pos_"):].split("_", 1)
                return int(x), int(y)
            except (TypeError, ValueError):
                continue
    return (0, 0)

def position_flag(x, y):
    return f"world_pos_{int(x)}_{int(y)}"

def set_position(flags, x, y):
    updated = [f for f in flags if not f.startswith("world_pos_")]
    updated.append(position_flag(x, y))
    return updated

def generate_tile(x, y):
    x, y = int(x), int(y)
    region = region_for_coordinates(x, y)
    landmark = LANDMARKS.get((x, y))
    if landmark:
        key, icon, name, description = landmark
        tile = {"x": x, "y": y, "key": key, "icon": icon,
                "name": name, "description": description, "landmark": True}
    else:
        digest = hashlib.sha256(f"chronicles-of-the-abyss:{x}:{y}".encode("utf-8")).digest()
        regional_biomes = REGIONAL_BIOMES.get(region["id"], BIOMES)
        biome = regional_biomes[int.from_bytes(digest[:2], "big") % len(regional_biomes)]
        features = REGIONAL_FEATURES.get(region["id"], [
            "Вдали виднеется силуэт заброшенной башни.",
            "На земле лежат следы недавнего лагеря.",
            "Из-под камней доносится тихий металлический звон.",
        ])
        feature = features[digest[2] % len(features)]
        tile = {"x": x, "y": y, "key": f"wild_{x}_{y}", "icon": biome[0],
                "name": biome[1], "description": f"{biome[2]} {feature}",
                "landmark": False}
    tile["region"] = region
    tile["threat"] = region["threat"]
    tile["threat_label"] = region["threat_label"]
    tile["description"] += f"\n\nРегион: {region['name']}. Угроза: {region['threat_label'].lower()}."
    return tile

def coordinate_map_keyboard(flags):
    x, y = position_from_flags(flags)
    tile = generate_tile(x, y)
    rows = [[InlineKeyboardButton(
        text=f"{tile['icon']} {tile['name']}  [{x}, {y}]",
        callback_data=f"world:here:{x}:{y}")]]
    rows.extend([
        [InlineKeyboardButton(text="⬆️ Север", callback_data=f"world:move:{x}:{y-1}")],
        [InlineKeyboardButton(text="⬅️ Запад", callback_data=f"world:move:{x-1}:{y}"),
         InlineKeyboardButton(text="➡️ Восток", callback_data=f"world:move:{x+1}:{y}")],
        [InlineKeyboardButton(text="⬇️ Юг", callback_data=f"world:move:{x}:{y+1}")],
    ])
    rows.append([InlineKeyboardButton(text="📍 Где я нахожусь", callback_data=f"world:here:{x}:{y}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def tile_keyboard(x, y, flags, timezone_name=None):
    x, y = int(x), int(y)
    key = coordinate_key(x, y)
    found = f"world_found_{key}" in flags
    npc_buttons = {
        (0, 0): ("🧭 Первое задание: поговорить с Мартой", "marta"),
        (1, 0): ("🧭 Поговорить со следопытом Реном", "scout"),
        (0, -1): ("🪦 Поговорить со смотрителем Эдриком", "keeper"),
        (-1, 0): ("🕯 Поговорить с искательницей Иарой", "mire"),
        (2, 0): ("🔭 Поговорить с картографом Севиром", "cartographer"),
    }
    if (x, y) in npc_buttons:
        label, npc_id = npc_buttons[(x, y)]
        if npc_id == "marta":
            if "quest_archive_done" in flags:
                label = "🧓 Поговорить с Мартой"
            elif "quest_archive_started" in flags:
                label = "🧭 Продолжить задание Марты"
        rows = [[InlineKeyboardButton(text=label, callback_data=f"world:npc:{npc_id}")]]
    else:
        rows = []
    rows.append([InlineKeyboardButton(
        text="🔎 Осмотреть найденное место" if not found else "🔎 Осмотреть ещё раз",
        callback_data=f"world:search_at:{x}:{y}")])
    story_sites = {(1, 1): "🗝️ Исследовать хранилище Свидетеля",
                   (3, -8): "🏴 Встретиться с Последним знаменосцем",
                   (0, 2): "🜂 Исследовать галерею без имён",
                   (-1, 1): "🪞 Исследовать зеркальную ловушку"}
    event_label = story_sites.get((x, y), "🎲 Событие этой местности")
    rows.append([InlineKeyboardButton(text=event_label,
                                      callback_data=f"world:encounter_at:{x}:{y}")])
    if (x, y) == (0, -2):
        from winter_event import winter_event_active, winter_event_completion_grace_active
        if "winter_sanctuary_done" in flags and (winter_event_active() or winter_event_completion_grace_active()):
            rows.append([InlineKeyboardButton(
                text="🧙 Торговец зимнего святилища",
                callback_data="world:winter_merchant",
            )])
        from new_year_event import new_year_event_active
        if new_year_event_active(timezone_name=timezone_name) and "new_year_midnight_claimed" not in flags:
            rows.append([InlineKeyboardButton(
                text="🔔 Встретить Новый год · Полночь над Бездной",
                callback_data="world:new_year_scene",
            )])
        if winter_event_active():
            rows.append([InlineKeyboardButton(
                text="❄️ Исследовать зимнее святилище",
                callback_data="world:winter_at:0:-2",
            )])
        from winter_campaign import next_campaign_chapter
        next_chapter = next_campaign_chapter(flags)
        if "winter_quest_done" in flags and next_chapter is not None:
            chapter_started = f"winter_campaign_started_{next_chapter['day']}" in flags
            chapter_found = f"world_found_{next_chapter['x']}_{next_chapter['y']}" in flags
            final_boss_ready = (
                next_chapter["day"] != 14 or "winter_final_boss_done" in flags
            )
            if not chapter_started and winter_event_active():
                rows.append([InlineKeyboardButton(
                    text="📜 Начать следующую главу",
                    callback_data="world:winter_chapter_start",
                )])
            elif chapter_started and chapter_found and final_boss_ready and (
                winter_event_active() or winter_event_completion_grace_active()
            ):
                rows.append([InlineKeyboardButton(
                    text="🎁 Завершить главу · получить награду",
                    callback_data="world:winter_chapter",
                )])
            elif chapter_started and winter_event_active():
                rows.append([InlineKeyboardButton(
                    text="📜 Посмотреть текущую главу",
                    callback_data="world:winter_chapter_start",
                )])
    if ("winter_final_boss_done" in flags and "winter_campaign_done_14" in flags
            and (x, y) == (1, -8)):
        if "abyss_echoes_chapter_1_done" not in flags and "abyss_echoes_started" not in flags:
            rows.append([InlineKeyboardButton(
                text="🔹 Исследовать след за ледяной завесой",
                callback_data="world:echo_start",
            )])
        elif "abyss_echoes_chapter_1_done" not in flags and any(
                flag in flags for flag in ("abyss_echoes_choice:listen", "abyss_echoes_choice:seal")):
            rows.append([InlineKeyboardButton(
                text="📜 Передать найденное свидетельство",
                callback_data="world:echo_turnin",
            )])
    if (x, y) == (2, -8) and "abyss_echoes_started" in flags:
        if "world_found_2_-8" in flags and not any(
                flag in flags for flag in ("abyss_echoes_choice:listen", "abyss_echoes_choice:seal")):
            rows.append([InlineKeyboardButton(
                text="🔹 Исследовать разлом",
                callback_data="world:echo_investigate",
            )])
    if (x, y) == (1, -8) and "abyss_echoes_chapter_1_done" in flags:
        if "last_bearer_chapter_done" not in flags and "last_bearer_started" not in flags:
            rows.append([InlineKeyboardButton(
                text="🏴 Найти Последнего знаменосца",
                callback_data="world:bearer_start",
            )])
        elif "last_bearer_chapter_done" not in flags and any(
                flag.startswith("last_bearer_choice:") for flag in flags):
            rows.append([InlineKeyboardButton(
                text="📜 Передать знак у Сердца зимы",
                callback_data="world:bearer_turnin",
            )])
    if (x, y) == (3, -8) and "last_bearer_started" in flags:
        if "world_found_3_-8" in flags and not any(
                flag.startswith("last_bearer_choice:") for flag in flags):
            rows.append([InlineKeyboardButton(
                text="🏴 Поговорить с Последним знаменосцем",
                callback_data="world:bearer_meet",
            )])
    if (x, y) == (1, -8):
        from winter_campaign import campaign_day
        from winter_event import winter_event_active, winter_event_completion_grace_active
        if ((winter_event_active() or winter_event_completion_grace_active()) and campaign_day() >= 14
                and "winter_campaign_done_13" in flags
                and "winter_campaign_started_14" in flags
                and "world_found_1_-8" in flags
                and "winter_final_boss_done" not in flags):
            rows.append([InlineKeyboardButton(
                text="❄️ БРОСИТЬ ВЫЗОВ · СЕРДЦЕ ЗИМЫ",
                callback_data="world:winter_boss",
            )])
        elif "winter_final_boss_done" in flags:
            rows.append([InlineKeyboardButton(
                text="💠 Сердце зимы повержено",
                callback_data="world:here:1:-8",
            )])
    if any(isinstance(flag, str) and flag.startswith("world_curse_until_") for flag in flags):
        rows.append([InlineKeyboardButton(
            text="🔮 Снять проклятие · Печать",
            callback_data="world:remove_curse",
        )])
    chest = coordinate_chest(x, y)
    chest_done = f"world_chest_done_{key}" in flags
    chest_pending = f"world_chest_pending_{key}" in flags
    if chest and not chest_done:
        rows.append([InlineKeyboardButton(
            text="🔓 Открыть обнаруженный сундук" if chest_pending else "🎁 Осмотреть подозрительный сундук",
            callback_data=f"world:chest_at:{x}:{y}",
        )])
        if chest_pending and chest.get("required_key"):
            rows.append([InlineKeyboardButton(
                text="⚠️ Попытаться без ключа",
                callback_data=f"world:force_open_chest:{x}:{y}",
            )])
    trap = coordinate_trap(x, y)
    if trap and f"world_trap_done_{key}" not in flags:
        pending = f"world_trap_pending_{key}" in flags
        rows.append([InlineKeyboardButton(
            text="🛠 Продолжить обезвреживание" if pending else "⚠️ Проверить подозрительный механизм",
            callback_data=f"world:trap_at:{x}:{y}",
        )])
    from dialogue_service import dialogue_for_location
    dialogue = dialogue_for_location(x, y, flags)
    if dialogue:
        for topic in dialogue["choices"]:
            rows.append([InlineKeyboardButton(
                text=f"💬 {dialogue['name']}: {topic['label']}",
                callback_data=f"world:dialogue:{dialogue['id']}:{topic['id']}",
            )])
    rows.extend([
        [InlineKeyboardButton(text="⬆️ Север", callback_data=f"world:move:{x}:{y-1}")],
        [InlineKeyboardButton(text="⬅️ Запад", callback_data=f"world:move:{x-1}:{y}"),
         InlineKeyboardButton(text="➡️ Восток", callback_data=f"world:move:{x+1}:{y}")],
        [InlineKeyboardButton(text="⬇️ Юг", callback_data=f"world:move:{x}:{y+1}")],
        [InlineKeyboardButton(text="🧭 Карта мира", callback_data="world:map")],
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def winter_sanctuary_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔥 Зажечь древний маяк", callback_data="world:winter_choice:light_beacon")],
        [InlineKeyboardButton(text="💠 Коснуться ледяного алтаря", callback_data="world:winter_choice:touch_altar")],
        [InlineKeyboardButton(text="↩️ Вернуться к святилищу", callback_data="world:here:0:-2")],
    ])

def winter_quest_keyboard(started=False, ready=False):
    button = (InlineKeyboardButton(text="🎁 Передать найденные сигналы", callback_data="world:winter_quest:turnin")
              if started and ready else InlineKeyboardButton(text="📜 Принять задание «Следы ледяного дозора»", callback_data="world:winter_quest:start"))
    return InlineKeyboardMarkup(inline_keyboard=[
        [button],
        [InlineKeyboardButton(text="↩️ Вернуться к святилищу", callback_data="world:here:0:-2")],
    ])

def tile_text(x, y, flags):
    tile = generate_tile(x, y)
    found = f"world_found_{coordinate_key(x, y)}" in flags
    status = "Ты уже забрал всё, что удалось обнаружить здесь." if found else "Местность ещё не исследована."
    risk = "Это известное место, связанное с историей Эйдраса." if tile["landmark"] else "Здесь может скрываться что угодно. Опасность не закрывает тебе путь."
    return (f"{tile['icon']} {tile['name'].upper()}\n"
            f"Регион: {tile['region']['name']} · Угроза: {tile['threat_label']}\n"
            f"Координаты: {x}, {y}\n\n{tile['description']}\n\n{risk}\n{status}")

LOOT_TIERS = {
    1: {"id": "common", "label": "Обычная"},
    2: {"id": "uncommon", "label": "Улучшенная"},
    3: {"id": "rare", "label": "Редкая"},
}

# Weighted bonus drops. Every pool totals 100, so weights are exact percentages.
# High-threat regions can yield epic gear and, very rarely, legendary equipment.
BONUS_LOOT_POOLS = {
    1: [
        ("health_potion", 26), ("scrap_metal", 28),
        ("beast_hide", 20), ("iron_helm", 12), ("tower_shield", 8),
        ("common_key", 6),
    ],
    2: [
        ("health_potion", 15), ("beast_hide", 20),
        ("scrap_metal", 15), ("hunter_blade", 12),
        ("scout_armor", 10), ("swift_boots", 8), ("old_amulet", 6),
        ("storm_halberd", 3), ("storm_guard", 2), ("guardian_shield", 2),
        ("common_key", 4), ("ancient_key", 3),
    ],
    3: [
        ("health_potion", 12), ("abyss_crystal", 18),
        ("runic_saber", 14), ("reinforced_armor", 12),
        ("rune_plate", 10), ("warrior_ring", 9),
        ("heart_amulet", 7), ("abyss_helm", 7),
        ("void_reaper", 1), ("void_aegis", 1), ("abyss_ring", 1),
        ("void_boots", 1), ("abyss_artifact", 1),
        ("common_key", 2), ("ancient_key", 3), ("cursed_sigil", 1),
    ],
}

REGIONAL_EVENT_IDS = {
    "forgotten_mires": 9,
    "sunfractured_frontier": 10,
    "northern_wastes": 11,
    "drowned_coast": 12,
}

REGIONAL_BOSS_ENCOUNTERS = {
    9: {"region_id": "forgotten_mires", "name": "Болотный пожиратель", "hp_multiplier": 1.08, "damage_multiplier": 0.58, "armor": 2, "xp": 38, "credits": 28, "loot_tier": "uncommon", "boss": True, "special": "Удушающие корни", "special_multiplier": 1.65, "trait": "phase", "phase_threshold": 0.5, "phase_damage_bonus": 4, "phase_armor_bonus": 2, "phase_label": "Корневая ярость", "phase_effect": "drain", "phase_drain_ratio": 0.18},
    10: {"region_id": "sunfractured_frontier", "name": "Солнечный автоматон", "hp_multiplier": 1.28, "damage_multiplier": 0.72, "armor": 5, "xp": 55, "credits": 45, "loot_tier": "rare", "boss": True, "special": "Импульс расколотого ядра", "special_multiplier": 1.8, "trait": "phase", "phase_threshold": 0.5, "phase_damage_bonus": 6, "phase_armor_bonus": 1, "phase_label": "Перегрузка ядра", "phase_effect": "burn", "phase_burn_damage": 4},
    11: {"region_id": "northern_wastes", "name": "Рыцарь инея", "hp_multiplier": 1.42, "damage_multiplier": 0.82, "armor": 6, "xp": 70, "credits": 55, "loot_tier": "rare", "boss": True, "special": "Казнь ледяного ордена", "special_multiplier": 1.7, "trait": "phase", "phase_threshold": 0.5, "phase_damage_bonus": 5, "phase_armor_bonus": 2, "phase_label": "Ледяное безумие", "phase_effect": "frenzy", "phase_frenzy_every": 2, "phase_frenzy_bonus": 8},
    12: {"region_id": "drowned_coast", "name": "Капитан утонувших", "hp_multiplier": 1.20, "damage_multiplier": 0.68, "armor": 4, "xp": 50, "credits": 50, "loot_tier": "uncommon", "boss": True, "special": "Гарпун морской бездны", "special_multiplier": 1.8, "trait": "phase", "phase_threshold": 0.5, "phase_damage_bonus": 4, "phase_armor_bonus": 1, "phase_label": "Проклятие глубин", "phase_effect": "pierce", "phase_armor_pierce": 5},
}

REGIONAL_ROAMING_EVENT_IDS = {
    "forgotten_mires": 13,
    "sunfractured_frontier": 14,
    "northern_wastes": 15,
    "drowned_coast": 16,
}

REGIONAL_ROAMING_ENCOUNTERS = {
    13: {"region_id": "forgotten_mires", "name": "Корневой падальщик", "hp_multiplier": 0.92, "damage_multiplier": 0.46, "armor": 1, "xp": 22, "credits": 16, "loot_tier": "uncommon"},
    14: {"region_id": "sunfractured_frontier", "name": "Пепельный легионер", "hp_multiplier": 1.02, "damage_multiplier": 0.52, "armor": 3, "xp": 28, "credits": 20, "loot_tier": "rare"},
    15: {"region_id": "northern_wastes", "name": "Инеевый волк", "hp_multiplier": 0.96, "damage_multiplier": 0.56, "armor": 2, "xp": 26, "credits": 18, "loot_tier": "rare"},
    16: {"region_id": "drowned_coast", "name": "Утопленник-гарпунщик", "hp_multiplier": 0.98, "damage_multiplier": 0.50, "armor": 2, "xp": 24, "credits": 22, "loot_tier": "uncommon"},
}

REGIONAL_COMBAT_ENCOUNTERS = {**REGIONAL_BOSS_ENCOUNTERS, **REGIONAL_ROAMING_ENCOUNTERS}


def regional_event_candidates(region_id, hazardous=False):
    """Return region-aware event indices while retaining common world events."""
    region_event = REGIONAL_EVENT_IDS.get(region_id)
    roaming_event = REGIONAL_ROAMING_EVENT_IDS.get(region_id)
    if hazardous:
        return ([5, 6, 7, 8]
                + ([region_event] if region_event is not None else [])
                + ([roaming_event] if roaming_event is not None else []))
    return [0, 1, 2, 3, 4] + ([region_event] if region_event is not None else [])


def regional_loot_tier(x, y):
    threat = region_for_coordinates(x, y)["threat"]
    return dict(LOOT_TIERS[threat])


def material_for_loot_tier(loot_tier):
    """Map a grounded loot tier to a crafting material."""
    return {"common": "scrap_metal", "uncommon": "beast_hide",
            "rare": "abyss_crystal"}.get(loot_tier, "scrap_metal")


def coordinate_search_reward(x, y):
    """Generate a stable randomized cache and loot roll for one world coordinate."""
    digest = hashlib.sha256(f"loot:{int(x)}:{int(y)}".encode("utf-8")).digest()
    tier = regional_loot_tier(x, y)
    threat = region_for_coordinates(x, y)["threat"]
    material_quantity = (1 + digest[2] % 2 if threat == 1 else
                         1 + digest[2] % 3 if threat == 2 else
                         2 + digest[2] % 2)

    # Every coordinate has its own deterministic roll: it feels random to players,
    # but refreshing or repeating a request cannot reroll the same cache.
    bonus_pool = BONUS_LOOT_POOLS[threat]
    roll = digest[4] % 100
    cumulative = 0
    bonus_item = bonus_pool[-1][0]
    for item_id, weight in bonus_pool:
        cumulative += weight
        if roll < cumulative:
            bonus_item = item_id
            break
    bonus_quantity = (
        1 + digest[5] % 2 if bonus_item in {"scrap_metal", "beast_hide", "abyss_crystal"}
        else 1
    )

    tile = generate_tile(x, y)
    landmark_containers = {
        "ashen_village": [
            ("Сундук трактирщика", "Под прогоревшей стойкой таверны обнаружился сундук бывшего хозяина.", "props/iron_chest.png"),
            ("Тайник в печи", "За кирпичами старой печи спрятан небольшой кошель и дорожные припасы.", "props/treasure_pile.png"),
            ("Шкаф лавки", "В полуразрушенной лавке уцелел запертый шкаф с товарами.", "props/wooden_barrel.png"),
        ],
        "whispering_forest": [
            ("Дупло следопыта", "Внутри старого дерева спрятана водонепроницаемая сумка следопыта.", "props/wooden_barrel.png"),
            ("Охотничий тайник", "Под переплетением корней лежит ящик с охотничьими припасами.", "props/iron_chest.png"),
            ("Сумка у костра", "Рядом с давно погасшим костром осталась сумка пропавшего путника.", "props/treasure_pile.png"),
        ],
        "sunken_archive": [
            ("Архивный шкаф", "За упавшей книжной полкой скрыт шкаф хранителей с запечатанными ячейками.", "props/iron_chest.png"),
            ("Ящик писца", "Под столом призрачного писца сохранился ящик с инструментами и фрагментами записей.", "props/wooden_barrel.png"),
            ("Ниша летописца", "В стене обнаружилась ниша, закрытая каменной пластиной.", "props/treasure_pile.png"),
        ],
        "black_marsh": [
            ("Медицинский футляр", "На сухом островке лежит запечатанный медицинский футляр.", "props/iron_chest.png"),
            ("Ящик лодочника", "В старой лодке застрял ящик с припасами и инструментами.", "props/wooden_barrel.png"),
            ("Болотный тайник", "Под корнями скрыта ниша, защищённая воском от воды.", "props/treasure_pile.png"),
        ],
        "forgotten_cemetery": [
            ("Склеп смотрителя", "За надгробной плитой обнаружилась камера с пожертвованиями и вещами смотрителя.", "props/gold_chest.png"),
            ("Саркофаг без имени", "В боковой нише стоит небольшой саркофаг с нетронутой печатью.", "props/iron_chest.png"),
            ("Ларец могильщика", "Под сухой землёй лежит железный ларец старого могильщика.", "props/treasure_pile.png"),
        ],
        "old_observatory": [
            ("Шкаф астронома", "В стене обсерватории сохранился шкаф с линзами и инструментами.", "props/wooden_barrel.png"),
            ("Сейф линз", "Под основанием телескопа найден сейф с деталями древнего механизма.", "props/gold_chest.png"),
            ("Ящик картографа", "Под сломанным столом лежит ящик с картами и измерительными приборами.", "props/iron_chest.png"),
        ],
        "king_sarcophagus": [
            ("Королевский ларец", "В нише между саркофагами скрыт ларец с царскими подношениями.", "props/gold_chest.png"),
            ("Погребальный сундук", "Под каменной плитой обнаружен погребальный сундук.", "props/iron_chest.png"),
            ("Тайник гробницы", "За отломившейся частью саркофага скрыта узкая ниша.", "props/treasure_pile.png"),
        ],
        "sunfractured_keep": [
            ("Оружейный ящик", "В разрушенной оружейной уцелел ящик снаряжения солнечного легиона.", "props/iron_chest.png"),
            ("Сейф гарнизона", "За обрушенной стеной найден сейф офицерского гарнизона.", "props/gold_chest.png"),
            ("Контейнер снабжения", "Под обломками ворот застрял армейский контейнер.", "props/wooden_barrel.png"),
        ],
        "northwatch_pass": [
            ("Ящик дозора", "У основания сторожевой башни найден ящик северного дозора.", "props/iron_chest.png"),
            ("Сумка разведчика", "Под снегом видна сумка пропавшего разведчика.", "props/treasure_pile.png"),
            ("Складской контейнер", "В нише башни сохранился контейнер с припасами.", "props/wooden_barrel.png"),
        ],
        "drowned_harbor": [
            ("Морской сундук", "Между обломками судна застрял водонепроницаемый сундук.", "props/wooden_barrel.png"),
            ("Грузовой ящик", "В иле лежит грузовой ящик с остатками экспедиционного снаряжения.", "props/iron_chest.png"),
            ("Тайник контрабандистов", "Под мокрыми досками спрятан тайник контрабандистов.", "props/treasure_pile.png"),
        ],
        "witness_vault": [
            ("Сейф Свидетеля", "За печатью хранителей обнаружен сейф, на котором повторяется твой знак.", "props/gold_chest.png"),
            ("Реликварий хранителей", "В боковой нише стоит реликварий с нетронутыми креплениями.", "props/treasure_pile.png"),
            ("Запечатанный ящик", "Под каменной плитой найден ящик с личными вещами свидетелей.", "props/iron_chest.png"),
        ],
        "nameless_gallery": [
            ("Ниша скульптора", "За одной из безликих статуй обнаружен тайник мастера.", "props/treasure_pile.png"),
            ("Ларец галереи", "Под плитой пола сохранился ларец с инструментами и украшениями.", "props/gold_chest.png"),
            ("Ящик реставратора", "В узком проходе стоит ящик реставратора.", "props/wooden_barrel.png"),
        ],
        "ash_mirror_trap": [
            ("Тайник зеркальщика", "За зеркальной пластиной скрыта камера с инструментами создателя ловушки.", "props/gold_chest.png"),
            ("Контейнер ловушки", "Под механизмом зеркала застрял металлический контейнер.", "props/iron_chest.png"),
            ("Ящик механика", "В боковой нише лежит ящик с деталями ловушки.", "props/wooden_barrel.png"),
        ],
    }
    if tile["landmark"]:
        containers = landmark_containers.get(tile["key"], [
            ("Старый сундук", "В руинах обнаружился тайник прежних обитателей.", "props/iron_chest.png"),
            ("Запертый ящик", "Под обломками сохранился ящик с припасами.", "props/wooden_barrel.png"),
            ("Тайник за кладкой", "За осыпавшейся кладкой скрыта ниша, которую не заметили мародёры.", "props/treasure_pile.png"),
        ])
    else:
        region_id = region_for_coordinates(x, y)["id"]
        if region_id == "drowned_coast":
            containers = [
                ("Морской сундук", "Между обломками судна застрял водонепроницаемый сундук.", "props/wooden_barrel.png"),
                ("Ящик затонувшего каравана", "В иле лежит грузовой ящик с остатками экспедиционного снаряжения.", "props/iron_chest.png"),
                ("Тайник контрабандистов", "Под мокрыми досками спрятан тайник контрабандистов.", "props/treasure_pile.png"),
            ]
        elif region_id == "northern_wastes":
            containers = [
                ("Ледяной тайник", "Под настом обнаружился промёрзший ящик дозорного отряда.", "props/iron_chest.png"),
                ("Сумка погибшего разведчика", "У скалы лежит сумка, занесённая снегом.", "props/wooden_barrel.png"),
                ("Складской контейнер", "В снегу виден край старого контейнера с армейской маркировкой.", "props/gold_chest.png"),
            ]
        else:
            containers = [
                ("Дорожный мешок", "У тропы лежит забытый мешок путешественника.", "props/wooden_barrel.png"),
                ("Погребённый сундук", "Из-под земли выступает угол старого сундука.", "props/iron_chest.png"),
                ("Брошенный лагерный ящик", "В остатках лагеря сохранился ящик с припасами.", "props/treasure_pile.png"),
                ("Тайник под камнями", "Несколько камней уложены слишком ровно: под ними скрыта ниша.", "props/gold_chest.png"),
            ]
    container = containers[digest[6] % len(containers)]
    return {
        "xp": 12 + digest[0] % 19 + (threat - 1) * 8,
        "credits": 8 + digest[1] % 28 + (threat - 1) * 10,
        "loot_tier": tier["id"], "loot_tier_label": tier["label"],
        "material": material_for_loot_tier(tier["id"]),
        "material_quantity": material_quantity,
        "bonus_item": bonus_item, "bonus_quantity": bonus_quantity,
        "container": container[0], "container_description": container[1],
        "container_image": container[2],
    }

COORDINATE_EVENTS = [
    ("🧳 На обочине лежит дорожный мешок. Внутри слышится слабый стук.", "Осторожно открыть", 18, 12),
    ("🕯 Между камнями горит одинокая свеча. Рядом оставлена старая монета.", "Забрать монету", 12, 20),
    ("👣 Следы ведут к развалинам и внезапно обрываются у стены.", "Изучить следы", 24, 5),
    ("🧑‍🌾 Путник просит немного припасов и обещает поделиться слухом.", "Помочь путнику", 20, 15),
    ("🪦 Из-под земли доносится тихий голос, называющий твоё имя.", "Прислушаться", 28, 0),
    ("⚠️ Под слоем пепла щёлкает древний механизм. Каменные пластины начинают смыкаться вокруг прохода.", "Обойти ловушку", 0, 0),
    ("🩸 Из тумана выходит измождённый мародёр. Он требует плату за проход и тянется к твоему кошелю.", "Пережить встречу", 0, 0),
    ("⚔️ Из развалин вырываются вооружённые тени. Они пытаются окружить тебя, отрезая путь к дороге.", "Отбиться от засады", 0, 0),
    ("💎 Под обломками святилища мерцает древняя реликвия. Вокруг неё видны тонкие линии защитной печати.", "Проверить опасную находку", 0, 0),
    ("🌿 Из чёрной трясины поднимается болотный пожиратель, оплетённый корнями и костями дозорных.", "Сразиться с болотным пожирателем", 0, 0),
    ("☀️ Из расколотой стены крепости выходит солнечный автоматон. Его ядро вспыхивает, распознавая чужака.", "Остановить солнечный автоматон", 0, 0),
    ("❄️ На перевале путь преграждает рыцарь инея. Под забралом нет лица — только ледяной свет.", "Бросить вызов рыцарю инея", 0, 0),
    ("⚓ Из затопленного трюма поднимается капитан утонувших. Он требует назвать имя того, кто послал тебя.", "Сразиться с капитаном утонувших", 0, 0),
    ("🌿 Из спутанных корней выползает падальщик. Его панцирь покрыт болотными наростами, а челюсти сжимают кости дозорных.", "Отогнать корневого падальщика", 0, 0),
    ("⚙️ Из остова боевой машины поднимается пепельный легионер. Его солнечный щит всё ещё отмечает тебя как врага.", "Сразиться с пепельным легионером", 0, 0),
    ("🐺 Между ледяных скал появляется инеевый волк. Стая окружает тропу, не издавая ни звука.", "Отбиться от инеевого волка", 0, 0),
    ("⚓ Из-под воды появляется утопленник-гарпунщик. Ржавый крюк тянется к твоему снаряжению.", "Остановить утопленника-гарпунщика", 0, 0),
]

# Несколько реальных решений для каждого случайного события.
# Первый вариант сохраняет прежнюю награду для совместимости со старой версией.
COORDINATE_EVENT_CHOICES = {
    0: [
        ("open", "🧳 Осторожно открыть мешок", 18, 12),
        ("inspect", "🔎 Осмотреть мешок снаружи", 12, 20),
        ("leave", "↩️ Не трогать находку", 5, 0),
    ],
    1: [
        ("coin", "🪙 Забрать старую монету", 12, 20),
        ("candle", "🕯 Изучить свечу", 22, 5),
        ("leave", "🌫 Оставить всё как есть", 5, 0),
    ],
    2: [
        ("study", "👣 Изучить следы", 24, 5),
        ("follow", "🧭 Проследовать за ними", 15, 18),
        ("leave", "🚶 Продолжить путь", 5, 0),
    ],
    3: [
        ("help", "🤝 Помочь путнику", 20, 15),
        ("talk", "💬 Расспросить о слухах", 14, 22),
        ("refuse", "🚶 Вежливо отказаться", 5, 0),
    ],
    4: [
        ("listen", "🪦 Прислушаться к голосу", 28, 0),
        ("mark", "✦ Отметить место и отойти", 16, 16),
        ("leave", "↩️ Не тревожить землю", 5, 0),
    ],
    5: [
        ("disarm", "🛠 Осторожно обезвредить механизм", 18, 8),
        ("rush", "🏃 Рвануть через проход", 0, 0),
        ("retreat", "↩️ Отступить и обойти ловушку", 5, 0),
    ],
    6: [
        ("pay", "🪙 Заплатить вымогателю", 0, 0),
        ("resist", "⚔️ Рискнуть и дать отпор", 22, 12),
        ("retreat", "↩️ Отступить без конфликта", 5, 0),
    ],
    7: [
        ("fight", "⚔️ Отбиться от нападающих", 26, 18),
        ("break", "🏃 Прорваться сквозь строй, получив ранение", 0, 0),
        ("hide", "🌫 Переждать в укрытии", 8, 0),
    ],
    8: [
        ("disarm", "🛠 Обезвредить печать и забрать реликвию", 30, 35),
        ("snatch", "💎 Схватить реликвию, не проверяя ловушку", 0, 0),
        ("leave", "↩️ Не рисковать и оставить находку", 6, 0),
    ],
    9: [
        ("fight", "⚔️ Сразиться с болотным пожирателем", 38, 28),
        ("harvest", "🌿 Собрать светящиеся корни, пока тварь не заметила", 18, 12),
        ("retreat", "↩️ Отступить на сухую тропу", 5, 0),
    ],
    10: [
        ("fight", "⚔️ Остановить солнечный автоматон", 55, 45),
        ("disable", "🔧 Попытаться отключить ядро", 24, 20),
        ("retreat", "↩️ Отступить за стены", 5, 0),
    ],
    11: [
        ("fight", "⚔️ Принять вызов рыцаря инея", 70, 55),
        ("hide", "❄️ Переждать ледяной шквал", 14, 8),
        ("retreat", "↩️ Спуститься с перевала", 5, 0),
    ],
    12: [
        ("fight", "⚔️ Сразиться с капитаном утонувших", 50, 50),
        ("answer", "🗝 Ответить на вопрос капитана", 30, 30),
        ("retreat", "↩️ Отступить к берегу", 5, 0),
    ],
    13: [
        ("fight", "⚔️ Сразиться с корневым падальщиком", 22, 16),
        ("gather", "🌿 Собрать редкие споры, пока он отвлёкся", 14, 12),
        ("retreat", "↩️ Отступить на сухую землю", 5, 0),
    ],
    14: [
        ("fight", "⚔️ Сразиться с пепельным легионером", 28, 20),
        ("salvage", "⚙️ Вытащить детали из его щита", 18, 14),
        ("retreat", "↩️ Скрыться среди руин", 5, 0),
    ],
    15: [
        ("fight", "⚔️ Отбиться от инеевого волка", 26, 18),
        ("track", "🐾 Изучить следы стаи", 16, 10),
        ("retreat", "↩️ Уйти в укрытие", 5, 0),
    ],
    16: [
        ("fight", "⚔️ Сразиться с утопленником-гарпунщиком", 24, 22),
        ("disarm", "🪝 Перерезать цепь гарпуна", 16, 14),
        ("retreat", "↩️ Отступить к берегу", 5, 0),
    ],
}

# Losses are bounded and applied only after an explicit risky choice.
COORDINATE_EVENT_PENALTIES = {
    (5, "rush"): 12,
    (6, "resist"): 18,
    (7, "break"): 22,
    (8, "snatch"): 16,
}

COORDINATE_EVENT_PENALTY_TEXT = {
    (5, "rush"): "Ты задел древний механизм и получил ранение; пришлось потратиться на лечение.",
    (6, "resist"): "В схватке с мародёром ты получил ранение; пришлось потратиться на лечение.",
    (7, "break"): "Ты прорвался через засаду, но получил ранение; пришлось потратиться на лечение.",
    (8, "snatch"): "Защитная печать взорвалась осколками; ты получил ранение и потратился на лечение.",
}



def coordinate_trap(x, y):
    """Return a deterministic optional trap for a coordinate (20% discovery rate)."""
    x, y = int(x), int(y)
    digest = hashlib.sha256(f"trap:{x}:{y}".encode("utf-8")).digest()
    if digest[0] % 5 != 0:
        return None
    threat = region_for_coordinates(x, y)["threat"]
    traps = (
        ("Рунная растяжка", "Между камнями натянута почти невидимая нить. На её концах мерцают руны — достаточно задеть её, чтобы механизм сработал."),
        ("Плита с шипами", "Под пылью скрыта нажимная плита. Из щелей вокруг неё видны кончики старых шипов."),
        ("Печать обратного импульса", "На стене закреплена тусклая печать. Она накапливает энергию и отвечает ударом на любое резкое прикосновение."),
    )
    name, description = traps[digest[1] % len(traps)]
    return {
        "name": name, "description": description, "threat": threat,
        "careful_chance": {1: 90, 2: 80, 3: 70}[threat],
        "swift_chance": {1: 70, 2: 60, 3: 50}[threat],
        "hp_damage": {1: 8, 2: 12, 3: 16}[threat],
        "xp": {1: 12, 2: 20, 3: 30}[threat],
        "credits": {1: 8, 2: 14, 3: 22}[threat],
        "material": {1: "scrap_metal", 2: "beast_hide", 3: "abyss_crystal"}[threat],
        "material_quantity": {1: 1, 2: 1, 3: 2}[threat],
    }


def coordinate_trap_disarm_success(x, y, approach):
    """Resolve a disarm attempt deterministically so retries cannot reroll outcomes."""
    trap = coordinate_trap(x, y)
    if not trap or approach not in {"careful", "swift"}:
        return False
    chance = trap["careful_chance"] if approach == "careful" else trap["swift_chance"]
    digest = hashlib.sha256(
        f"trap-disarm:{int(x)}:{int(y)}:{approach}".encode("utf-8")
    ).digest()
    return digest[2] % 100 < chance


def coordinate_trap_keyboard(x, y, trap):
    rows = [
        [InlineKeyboardButton(
            text=f"🧰 Осторожно обезвредить · {trap['careful_chance']}%",
            callback_data=f"world:disarm_at:{x}:{y}:careful",
        )],
        [InlineKeyboardButton(
            text=f"⚡ Быстро отключить · {trap['swift_chance']}%",
            callback_data=f"world:disarm_at:{x}:{y}:swift",
        )],
        [InlineKeyboardButton(text="🧭 Карта мира", callback_data="world:map")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def coordinate_event(x, y):
    digest = hashlib.sha256(f"event:{int(x)}:{int(y)}".encode("utf-8")).digest()
    return COORDINATE_EVENTS[digest[0] % len(COORDINATE_EVENTS)]


def coordinate_event(x, y):
    digest = hashlib.sha256(f"event:{int(x)}:{int(y)}".encode("utf-8")).digest()
    return COORDINATE_EVENTS[digest[0] % len(COORDINATE_EVENTS)]


def coordinate_event_seen_flag(x, y, event_index):
    """Stable progress marker for the one-time event at a coordinate."""
    return f"world_event_seen_{coordinate_key(x, y)}_{int(event_index)}"


def coordinate_event_was_seen(flags, x, y, event_index):
    return coordinate_event_seen_flag(x, y, event_index) in flags

def coordinate_event_keyboard(x, y, event_index, label, choices=None):
    """Build Telegram choices from the authoritative world-service response."""
    if choices is None:
        choices = [
            {"id": item[0], "label": item[1]}
            for item in COORDINATE_EVENT_CHOICES.get(event_index, [])
        ]
    rows = []
    for option in choices:
        choice_id = option.get("id")
        choice_label = option.get("label")
        if not isinstance(choice_id, str) or not isinstance(choice_label, str):
            continue
        if event_index is None:
            callback_data = f"world:resolve_choice:{x}:{y}:{choice_id}"
        else:
            callback_data = f"world:resolve_at:{x}:{y}:{event_index}:{choice_id}"
        rows.append([InlineKeyboardButton(text=choice_label, callback_data=callback_data)])
    if not rows and event_index is not None:
        rows.append([InlineKeyboardButton(
            text=f"➡️ {label}",
            callback_data=f"world:resolve_at:{x}:{y}:{event_index}",
        )])
    rows.append([InlineKeyboardButton(text="🧭 Карта мира", callback_data="world:map")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
