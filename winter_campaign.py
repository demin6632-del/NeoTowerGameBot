"""Fourteen-day narrative campaign for NEXUS: Winter of Abyss.

The campaign runs from 1 to 14 January 2027. Earlier event content
(the sanctuary and the Ice Watch quest) remains the introduction.
"""
from datetime import date

WINTER_CAMPAIGN_START = date(2027, 1, 1)
WINTER_CAMPAIGN_END = date(2027, 1, 14)

WINTER_CAMPAIGN = [
    {
        "title": "Эхо подо льдом",
        "intro": "Когда два сигнала дозора восстановлены, маяк начинает передавать третий. Он приходит не с перевала, а из-под самого святилища. На льду проступает карта подземных ходов.",
        "prompt": "Как поступить с новым сигналом?",
        "choices": [
            {"id": "listen", "label": "Прислушаться к эху", "result": "В шуме метели ты различаешь голос дозорного: «Не ищите бурю на небе. Она заперта под корнями мира»."},
            {"id": "mark", "label": "Зафиксировать руны", "result": "Руны складываются в схему древнего механизма. Его первая опора находится у ледяного обрыва."},
        ],
        "xp": 35, "credits": 25, "shards": 1,
    },
    {
        "title": "Компас без севера",
        "intro": "Марта передаёт тебе компас погибшего дозорного. Стрелка вращается, пока не указывает прямо на маяк. На стекле проступает чужое отражение.",
        "prompt": "Что проверить прежде всего?",
        "choices": [
            {"id": "needle", "label": "Исследовать стрелку", "result": "Под стеклом обнаруживается тонкая ледяная нить, ведущая к старому наблюдательному посту."},
            {"id": "reflection", "label": "Коснуться отражения", "result": "Отражение запаздывает и показывает башню, которой нет на карте. Кто-то наблюдает изнутри компаса."},
        ],
        "xp": 40, "credits": 25, "shards": 1,
    },
    {
        "title": "Архив замёрзших страниц",
        "intro": "В Затонувшем архиве одна из книг покрылась инеем, хотя вокруг стоит тёплая вода. На её страницах записаны события завтрашнего дня.",
        "prompt": "Какую страницу открыть?",
        "choices": [
            {"id": "past", "label": "Страницу о падении Эйдраса", "result": "Запись утверждает: ледяная буря началась за три дня до падения столицы. Значит, она была частью катастрофы."},
            {"id": "tomorrow", "label": "Страницу завтрашнего дня", "result": "Ты видишь собственный силуэт у закрытых врат. Подпись гласит: «Тот, кто принесёт оттепель, разбудит стража»."},
        ],
        "xp": 45, "credits": 30, "shards": 1,
    },
    {
        "title": "Тень дозорного",
        "intro": "На северном перевале появляется фигура в старых доспехах. Она не оставляет следов и повторяет движения с небольшим опозданием.",
        "prompt": "Как приблизиться к незнакомцу?",
        "choices": [
            {"id": "signal", "label": "Подать знак дозора", "result": "Фигура отвечает старым приветствием. Это память дозорного, удерживаемая магией маяка."},
            {"id": "circle", "label": "Обойти по дуге", "result": "Ты замечаешь, что тень прикована к ледяному столбу. На нём вырезан знак второго огня."},
        ],
        "xp": 45, "credits": 30, "shards": 1,
    },
    {
        "title": "Второй огонь",
        "intro": "Следы приводят к разрушенной сигнальной башне. Её жаровня цела, но пламя замерло внутри прозрачного льда.",
        "prompt": "Как вернуть огонь?",
        "choices": [
            {"id": "shard", "label": "Использовать снежный осколок", "result": "Осколок не тает, а меняет цвет. Лёд трескается, и второй огонь вспыхивает золотым светом."},
            {"id": "runes", "label": "Повторить рунический знак", "result": "Руны на башне загораются одна за другой. Пламя освобождается, словно ждало правильного имени."},
        ],
        "xp": 50, "credits": 35, "shards": 1,
    },
    {
        "title": "Имена в ледяной стене",
        "intro": "За башней открывается коридор с именами пропавших дозорных. Одно имя вырезано недавно — чернила на нём ещё не успели замёрзнуть.",
        "prompt": "Как поступить с именем?",
        "choices": [
            {"id": "read", "label": "Прочитать вслух", "result": "Лёд отвечает голосом живого человека. Он просит не открывать третьи врата."},
            {"id": "erase", "label": "Стереть имя", "result": "Под именем обнаруживается скрытая печать. Она подтверждает: кто-то из дозора пережил катастрофу."},
        ],
        "xp": 50, "credits": 35, "shards": 1,
    },
    {
        "title": "Следы без каравана",
        "intro": "В снежной долине тянутся следы тяжёлых повозок. Они идут против ветра и заканчиваются у отвесной скалы.",
        "prompt": "Что искать у скалы?",
        "choices": [
            {"id": "tracks", "label": "Изучить следы колёс", "result": "Повозки перевозили не припасы, а ледяные саркофаги. Один из них был вскрыт изнутри."},
            {"id": "wall", "label": "Осмотреть скалу", "result": "За снежной коркой скрыта дверь. На ней тот же знак, что был на карте маяка."},
        ],
        "xp": 55, "credits": 40, "shards": 1,
    },
    {
        "title": "Зеркало метели",
        "intro": "В ледяной пещере стоит зеркало, отражающее не лицо, а самый сильный страх путника. В твоём отражении нет короны — только пустая тень.",
        "prompt": "Как разрушить иллюзию?",
        "choices": [
            {"id": "touch", "label": "Коснуться зеркала", "result": "Поверхность холодна, но не твёрда. Ты проходишь сквозь неё и видишь источник ложных сигналов."},
            {"id": "light", "label": "Направить свет маяка", "result": "Золотой луч рассеивает отражение. За зеркалом остаётся осколок чёрного льда."},
        ],
        "xp": 55, "credits": 40, "shards": 1,
    },
    {
        "title": "Колокол под снегом",
        "intro": "Из глубины разлома доносится колокольный звон. Каждый удар заставляет маяк мерцать, а снег на мгновение поднимается вверх.",
        "prompt": "Как остановить звон?",
        "choices": [
            {"id": "chain", "label": "Перерезать цепь", "result": "Колокол замолкает. На оборванной цепи выжжено имя мастера, создавшего ледяную печать."},
            {"id": "counter", "label": "Ответить сигналом маяка", "result": "Два звука совпадают. Разлом открывает проход к мастерской древнего ордена."},
        ],
        "xp": 60, "credits": 45, "shards": 1,
    },
    {
        "title": "Знак предателя",
        "intro": "В мастерской найдена печать командира дозора. Её оттиск совпадает с приказом, который заставил стражей погасить три огня.",
        "prompt": "Кому доверить найденную печать?",
        "choices": [
            {"id": "marta", "label": "Передать печать Марте", "result": "Марта узнаёт почерк королевской канцелярии. Приказ был подделан уже после падения Эйдраса."},
            {"id": "keep", "label": "Оставить печать у себя", "result": "На внутренней стороне печати проявляется скрытая подпись. Командир действовал не по своей воле."},
        ],
        "xp": 65, "credits": 45, "shards": 1,
    },
    {
        "title": "Врата последнего дозора",
        "intro": "Три огня открывают проход к древним вратам. За ними слышно дыхание огромного существа, а на створках проступает предупреждение о цене пробуждения.",
        "prompt": "Как открыть врата?",
        "choices": [
            {"id": "threefires", "label": "Соединить три сигнала", "result": "Печати узнают порядок дозора. Врата открываются, не выпуская холод наружу."},
            {"id": "seal", "label": "Использовать печать командира", "result": "Поддельный приказ рассыпается. За вратами обнаруживается след того, кто его подменил."},
        ],
        "xp": 70, "credits": 50, "shards": 1,
    },
    {
        "title": "Последний знаменосец",
        "intro": "В зале за вратами тебя ждёт последний знаменосец. Он хранит разорванное знамя и помнит настоящий приказ: удержать бурю, пока король не вернётся без тени.",
        "prompt": "Как убедить знаменосца помочь?",
        "choices": [
            {"id": "banner", "label": "Показать знак на шраме", "result": "Знаменосец узнаёт печать наследника. «Значит, король всё-таки оставил миру шанс»."},
            {"id": "beacon", "label": "Зажечь переносной огонь", "result": "Свет возвращает знаменосцу память. Он отдаёт тебе знамя и указывает путь к сердцу бури."},
        ],
        "xp": 75, "credits": 55, "shards": 2,
    },
    {
        "title": "Сердце ледяной бури",
        "intro": "В центре разлома парит чёрный кристалл. Внутри него движется силуэт, похожий на короля Ардена. Буря питается не холодом, а чужими воспоминаниями.",
        "prompt": "Что сделать с сердцем бури?",
        "choices": [
            {"id": "bind", "label": "Сковать кристалл печатями", "result": "Буря слабеет, но силуэт остаётся внутри. Это не Арден — лишь память, которой кто-то придал его облик."},
            {"id": "break", "label": "Разбить кристалл", "result": "Кристалл раскалывается. На миг ты слышишь настоящий голос Ардена: «Не верь тому, кто вернётся первым»."},
        ],
        "xp": 90, "credits": 65, "shards": 2,
    },
    {
        "title": "Рассвет над Бездной",
        "intro": "Ледяная буря отступает от святилища. Но в последнем осколке появляется новое послание: кто-то уже идёт из-за Чёрных врат, приняв облик короля. Последний дозор передаёт тебе право решить, кому открыть путь.",
        "prompt": "Как завершить зимнюю кампанию?",
        "choices": [
            {"id": "guard", "label": "Оставить врата под печатью", "result": "Ты сохраняешь печать дозора. Маяк становится предупреждением для всех, кто приблизится к Чёрным вратам."},
            {"id": "watch", "label": "Встать на последний дозор", "result": "Ты принимаешь знамя. Отныне маяк будет отвечать только на твой сигнал."},
        ],
        "xp": 150, "credits": 120, "shards": 5,
    },
]


def winter_campaign_unlocked_day(today: date) -> int:
    """Return the highest unlocked chapter (0 before Jan 1, then 1..14)."""
    if today < WINTER_CAMPAIGN_START:
        return 0
    if today > WINTER_CAMPAIGN_END:
        return len(WINTER_CAMPAIGN)
    return (today - WINTER_CAMPAIGN_START).days + 1


def winter_campaign_next_stage(flags, today: date):
    """Return the first unfinished unlocked chapter, or None."""
    unlocked = winter_campaign_unlocked_day(today)
    for index, stage in enumerate(WINTER_CAMPAIGN[:unlocked], start=1):
        if f"winter_daily_done_{index:02d}" not in flags:
            return index, stage
    return None


def winter_campaign_pending_stage(flags):
    for index, stage in enumerate(WINTER_CAMPAIGN, start=1):
        if f"winter_daily_pending_{index:02d}" in flags:
            return index, stage
    return None


def winter_campaign_state(flags, today: date):
    """Build the public campaign state for Telegram and Mini App clients."""
    unlocked = winter_campaign_unlocked_day(today)
    pending = winter_campaign_pending_stage(flags)
    next_stage = winter_campaign_next_stage(flags, today)
    completed = [
        index for index in range(1, len(WINTER_CAMPAIGN) + 1)
        if f"winter_daily_done_{index:02d}" in flags
    ]
    return {
        "unlocked_day": unlocked,
        "completed_days": completed,
        "completed_count": len(completed),
        "pending": (
            {"day": pending[0], **pending[1]} if pending else None
        ),
        "next": (
            {"day": next_stage[0], "title": next_stage[1]["title"]}
            if next_stage else None
        ),
        "total_days": len(WINTER_CAMPAIGN),
    }


# Selected chapters culminate in persistent combat encounters. Their rewards are
# committed by the shared combat service only after the enemy is defeated.
WINTER_CAMPAIGN_BATTLES = {
    4: {
        "name": "Призрачный страж дозора",
        "hp_multiplier": 0.95, "damage_multiplier": 0.52, "armor": 2,
        "loot_tier": "uncommon", "special": "Удар ледяного клинка",
        "special_multiplier": 1.45,
    },
    8: {
        "name": "Отражённый страж",
        "hp_multiplier": 1.12, "damage_multiplier": 0.62, "armor": 3,
        "loot_tier": "rare", "special": "Раскол зеркала",
        "special_multiplier": 1.55,
    },
    11: {
        "name": "Хранитель последних врат",
        "hp_multiplier": 1.45, "damage_multiplier": 0.76, "armor": 5,
        "loot_tier": "rare", "boss": True,
        "special": "Приговор ледяной печати", "special_multiplier": 1.7,
        "trait": "phase", "phase_threshold": 0.5,
        "phase_damage_bonus": 5, "phase_armor_bonus": 2,
        "phase_label": "Пробуждение хранителя", "phase_effect": "frenzy",
        "phase_frenzy_every": 2, "phase_frenzy_bonus": 7,
    },
    14: {
        "name": "Ледяной узурпатор · Сердце бури",
        "hp_multiplier": 2.15, "damage_multiplier": 0.92, "armor": 7,
        "loot_tier": "epic", "boss": True,
        "special": "Разлом сердца метели", "special_multiplier": 1.9,
        "trait": "phase", "phase_threshold": 0.5,
        "phase_damage_bonus": 8, "phase_armor_bonus": 3,
        "phase_label": "Пробуждение ледяного узурпатора",
        "phase_effect": "frenzy", "phase_frenzy_every": 2,
        "phase_frenzy_bonus": 10,
    },
}
