"""Fourteen-day Winter of Abyss campaign chapters and unlock schedule."""
from datetime import date, datetime, timezone

CAMPAIGN_START = date(2027, 1, 1)
CAMPAIGN_END = date(2027, 1, 14)

# Each chapter points to a coordinate discovery in the northern wastes.
# Previously discovered coordinates count, so returning players keep progress.
WINTER_CHAPTERS = (
    {"day": 1, "title": "След подо льдом", "x": 0, "y": -5,
     "story": "Под свежим снегом обнаруживается дорожный знак дозора. На металле выцарапано предупреждение: буря движется не с неба — она поднимается из-под земли.",
     "task": "Исследуй северную тропу и найди знак на координатах (0, −5).",
     "xp": 30, "credits": 20, "shards": 1},
    {"day": 2, "title": "Погасшая станция", "x": 1, "y": -5,
     "story": "В заброшенной сигнальной станции ещё тлеет голубой огонь. Последний дозорный оставил запись о трёх ударах колокола перед каждой метелью.",
     "task": "Осмотри старую станцию на координатах (1, −5).",
     "xp": 35, "credits": 22, "shards": 1},
    {"day": 3, "title": "Голоса дозорных", "x": -1, "y": -5,
     "story": "Лёд повторяет голоса пропавшего отряда. Среди них звучит имя хранителя, который добровольно остался у северной печати.",
     "task": "Найди следы отряда на координатах (−1, −5).",
     "xp": 40, "credits": 24, "shards": 1},
    {"day": 4, "title": "Треснувшая печать", "x": 0, "y": -6,
     "story": "На каменной плите проступила трещина. Из неё вырывается холод, способный гасить даже магический свет маяка.",
     "task": "Исследуй расколотую печать на координатах (0, −6).",
     "xp": 45, "credits": 26, "shards": 1},
    {"day": 5, "title": "Осколок памяти", "x": 2, "y": -5,
     "story": "В снегу найден кристалл с чужим воспоминанием: королевские мастера не создавали бурю, они пытались запечатать её.",
     "task": "Отыщи кристалл памяти на координатах (2, −5).",
     "xp": 50, "credits": 28, "shards": 1},
    {"day": 6, "title": "Путь через метель", "x": 2, "y": -6,
     "story": "Следы ведут через узкий перевал. Здесь ветер сбивает путников с ног, а ледяные стены покрыты знаками эвакуации.",
     "task": "Пройди по следу экспедиции на координатах (2, −6).",
     "xp": 55, "credits": 30, "shards": 1},
    {"day": 7, "title": "Сторожевой костёр", "x": 1, "y": -6,
     "story": "Под обломками дозорной башни сохранился очаг. В золе лежит медальон командира и схема подземного хода.",
     "task": "Найди дозорный костёр на координатах (1, −6).",
     "xp": 60, "credits": 32, "shards": 1},
    {"day": 8, "title": "Сердце ледника", "x": 0, "y": -7,
     "story": "Под толщей льда пульсирует тёмно-синее сияние. Оно откликается на снежные осколки, собранные у маяка.",
     "task": "Исследуй ледяную полость на координатах (0, −7).",
     "xp": 65, "credits": 35, "shards": 2},
    {"day": 9, "title": "Долг стража", "x": -1, "y": -6,
     "story": "На камне высечена клятва хранителя: если печать падёт, он останется последним заслоном между бурей и Эйдрасом.",
     "task": "Отыщи место последней клятвы на координатах (−1, −6).",
     "xp": 70, "credits": 38, "shards": 2},
    {"day": 10, "title": "Зеркало бури", "x": -2, "y": -6,
     "story": "Ледяное зеркало показывает не отражение, а башню до её падения. В глубине виден проход к источнику.",
     "task": "Найди зеркало на координатах (−2, −6).",
     "xp": 75, "credits": 40, "shards": 2},
    {"day": 11, "title": "Ключ к источнику", "x": -2, "y": -7,
     "story": "В тайнике хранится руническая последовательность. Она не открывает дверь — она позволяет пройти сквозь саму бурю.",
     "task": "Исследуй тайник хранителей на координатах (−2, −7).",
     "xp": 80, "credits": 42, "shards": 2},
    {"day": 12, "title": "Последний дозор", "x": -1, "y": -7,
     "story": "Ты находишь следы последнего отряда. Хранитель всё ещё жив, но его тело стало частью ледяной печати.",
     "task": "Найди убежище дозорных на координатах (−1, −7).",
     "xp": 90, "credits": 45, "shards": 2},
    {"day": 13, "title": "Врата ледяной бури", "x": 0, "y": -8,
     "story": "За северным уступом открываются врата. За ними нет комнаты или коридора — только бесконечная метель и биение огромного сердца.",
     "task": "Отыщи врата источника на координатах (0, −8).",
     "xp": 100, "credits": 50, "shards": 3},
    {"day": 14, "title": "Сердце зимы", "x": 1, "y": -8,
     "story": "Ты достигаешь сердца бури. Руны маяка вспыхивают вдали, связывая источник с древней печатью. Последний знак дозора встаёт на своё место, и ярость метели начинает стихать. Но за льдом шевелится нечто, пережившее падение Эйдраса.",
     "task": "Исследуй последний зал источника на координатах (1, −8) и заверши зимнюю кампанию.",
     "xp": 180, "credits": 100, "shards": 5},
)


def campaign_day(today=None):
    """Return the highest unlocked chapter number; missed chapters remain available."""
    current = today or datetime.now(timezone.utc).date()
    if current < CAMPAIGN_START:
        return 0
    return min((current - CAMPAIGN_START).days + 1, len(WINTER_CHAPTERS))


def next_campaign_chapter(flags, today=None):
    unlocked = campaign_day(today)
    for chapter in WINTER_CHAPTERS:
        if chapter["day"] > unlocked:
            return None
        if f"winter_campaign_done_{chapter['day']}" not in flags:
            return chapter
    return None


def campaign_progress(flags, today=None):
    completed = sum(
        1 for chapter in WINTER_CHAPTERS
        if f"winter_campaign_done_{chapter['day']}" in flags
    )
    next_chapter = next_campaign_chapter(flags, today)
    if next_chapter:
        next_chapter = dict(next_chapter)
        next_chapter["location_found"] = (
            f"world_found_{next_chapter['x']}_{next_chapter['y']}" in flags
        )
        next_chapter["started"] = f"winter_campaign_started_{next_chapter['day']}" in flags
        next_chapter["boss_defeated"] = "winter_final_boss_done" in flags
    return {
        "unlocked": campaign_day(today),
        "completed": completed,
        "total": len(WINTER_CHAPTERS),
        "next": next_chapter,
        "done": completed == len(WINTER_CHAPTERS),
    }
