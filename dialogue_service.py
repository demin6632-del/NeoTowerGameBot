"""Persistent NPC conversations, relationship progression and hidden quest hooks."""
import json

import database
from database import connect, grant_reward_once
from world import position_from_flags

DIALOGUES = {
    "marta": {
        "name": "Марта", "location": (0, 0),
        "topics": {
            "village": ("О жизни в Пепельной деревне", "«Мы держимся не потому, что сильны. Просто каждый здесь помнит, кого не смог спасти. Если хочешь помочь — не обещай невозможного. Просто возвращайся, когда понадобится»."),
            "watchfire": ("О старых сигнальных огнях", "«Три огня связывали дозорные посты. Когда один погас, остальные продолжали гореть ещё семь ночей. Потом исчезли люди, которые умели читать их сигналы»."),
            "heir": ("О шраме в форме короны", "Марта долго молчит. «Я видела этот знак на печати, которую принесли из королевского склепа. Не спрашивай, кто её принёс. Некоторые имена опасно произносить вслух»."),
            "memory": ("Вспомнить прошлое вместе", "Марта достаёт обгоревшую страницу. На полях — рисунок трёх огней и короны. «Я берегла это для того, кто однажды вернётся. Думаю, теперь я знаю, почему»."),
        },
    },
    "watcher": {
        "name": "Старший дозорный Оррен", "location": (0, -4),
        "topics": {
            "signals": ("О трёх огнях", "«Три огня — не просто сигнал. Первый зовёт живых, второй предупреждает мёртвых, третий должен быть зажжён тем, кто помнит корону. Марта знает больше, чем говорит»."),
            "north": ("О северном перевале", "«Когда перевал замёрз, дозор продолжал нести службу. Иногда ночью я слышу перекличку постов, хотя мои товарищи давно погибли»."),
            "crown": ("О королевской короне", "«Корона раскололась не от удара врага. Кто-то открыл ворота изнутри. Имена предателей стёрли вместе с именами королей»."),
            "memory": ("О последнем приказе дозора", "«Перед падением Эйдраса нам приказали охранять не ворота, а человека. Приказ был запечатан королевской кровью. Теперь я понимаю, почему ты кажешься мне знакомым»."),
        },
    },
    "captain": {
        "name": "Капитан Вейра", "location": (0, 4),
        "topics": {
            "fleet": ("Об исчезнувшем флоте", "«Наши корабли ушли в море в ясный день. Вернулись только сигнальные огни — они горели под водой»."),
            "harbor": ("О затонувшей гавани", "«Под старым пирсом есть колокол. Если он прозвонит трижды, не отвечай на зов из глубины»."),
            "abyss": ("О Бездне", "«Море не поглотило флот. Оно пропустило его куда-то ещё. Иногда оттуда приходят письма, написанные рукой давно умерших моряков»."),
            "memory": ("О письме из другого берега", "«Я получила письмо с подписью адмирала, погибшего три века назад. Он просил не спасать флот, а не дать ему вернуться. Бумага была подписана твоим именем»."),
        },
    },
    "crypt_scribe": {
        "name": "Безымянный писарь", "location": (-4, 0),
        "topics": {"inscription": ("О надписи без имени", "Писарь проводит пальцем по крышке саркофага. Под пылью проступают слова: «Имя не было уничтожено. Его отдали тому, кто хранит последний штандарт». На полях появляется знак расколотого солнца.")},
    },
    "last_standard": {
        "name": "Последний знаменосец", "location": (4, 0),
        "topics": {"answer": ("Предъявить знак из склепа", "Знаменосец узнаёт знак и опускает оружие. «Значит, имя всё ещё существует. Забери этот осколок памяти — и не позволяй никому снова вписать его в корону».")},
    },
}

RELATIONSHIP_GAINS = {
    ("marta", "village"): 1, ("marta", "watchfire"): 1, ("marta", "heir"): 1,
    ("watcher", "signals"): 1, ("watcher", "crown"): 1,
    ("captain", "fleet"): 1, ("captain", "abyss"): 1,
    ("crypt_scribe", "inscription"): 1,
}
BONUS_TOPICS = {"marta": "memory", "watcher": "memory", "captain": "memory"}
RELATIONSHIP_LABELS = ("Незнакомец", "Знакомый", "Проверенный союзник", "Доверенное лицо")


def _relationship(flags, npc_id):
    prefix = f"npc_relation:{npc_id}:"
    values = []
    for flag in flags:
        if flag.startswith(prefix):
            try:
                values.append(max(0, min(3, int(flag[len(prefix):]))))
            except ValueError:
                continue
    return max(values, default=0)


def dialogue_for_location(x, y, flags=None):
    flags = set(flags or [])
    for npc_id, npc in DIALOGUES.items():
        if tuple(npc["location"]) != (int(x), int(y)):
            continue
        if npc_id == "last_standard" and (
            "quest_silent_name_started" not in flags or "quest_silent_name_done" in flags
        ):
            return None
        relation = _relationship(flags, npc_id)
        choices = [
            {"id": topic_id, "label": topic[0]}
            for topic_id, topic in npc["topics"].items()
            if topic_id != BONUS_TOPICS.get(npc_id) or relation >= 2
        ]
        return {
            "id": npc_id, "name": npc["name"],
            "relationship": {"score": relation, "label": RELATIONSHIP_LABELS[relation]},
            "choices": choices,
        }
    return None


def choose_dialogue(user_id, npc_id, topic_id):
    npc = DIALOGUES.get(npc_id)
    if not npc or topic_id not in npc["topics"]:
        return {"ok": False, "error": "dialogue_unavailable"}

    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        lock = " FOR UPDATE" if database.DATABASE_URL else ""
        db.execute(
            "INSERT INTO story_progress(user_id,scene,flags,completed) VALUES(?,0,'[]',0) ON CONFLICT(user_id) DO NOTHING",
            (user_id,),
        )
        row = db.execute(
            "SELECT scene,flags,completed FROM story_progress WHERE user_id=?" + lock,
            (user_id,),
        ).fetchone()
        try:
            flags = json.loads(row["flags"] or "[]")
        except (TypeError, ValueError):
            flags = []
        if not isinstance(flags, list):
            flags = []
        if position_from_flags(flags) != tuple(npc["location"]):
            db.rollback()
            return {"ok": False, "error": "npc_not_here"}
        if npc_id == "last_standard" and "quest_silent_name_started" not in flags:
            db.rollback()
            return {"ok": False, "error": "dialogue_unavailable"}

        marker = f"dialogue:{npc_id}:{topic_id}"
        topic_name, topic_text = npc["topics"][topic_id]
        if topic_id == BONUS_TOPICS.get(npc_id) and _relationship(flags, npc_id) < 2:
            db.rollback()
            return {"ok": False, "error": "relationship_too_low"}
        if marker in flags:
            db.rollback()
            relation = _relationship(flags, npc_id)
            return {
                "ok": True, "repeat": True, "npc": npc["name"],
                "relationship": {"score": relation, "label": RELATIONSHIP_LABELS[relation]},
                "message": f"{npc['name']} больше нечего добавить об этой теме.\n\n«{topic_text}»",
            }

        if npc_id == "last_standard":
            db.rollback()
            db.close()
            granted = grant_reward_once(
                user_id, "quest_silent_name_done", 140, 110, extra_flags=[marker],
            )
            if not granted:
                return {
                    "ok": True, "repeat": True, "npc": npc["name"],
                    "message": "Знаменосец молча склоняет голову. Осколок памяти уже у тебя.",
                }
            return {
                "ok": True, "repeat": False, "npc": npc["name"],
                "message": f"Ты завершил скрытое поручение «Имя под камнем».\n\n{npc['name']}: «{topic_text}»\n\nПолучено: 140 XP и 110 кредитов.",
                "xp": 140, "credits": 110,
            }

        flags.append(marker)
        if npc_id == "crypt_scribe":
            flags.append("quest_silent_name_started")
        gain = RELATIONSHIP_GAINS.get((npc_id, topic_id), 0)
        if gain:
            updated = min(3, _relationship(flags, npc_id) + gain)
            flags = [flag for flag in flags if not flag.startswith(f"npc_relation:{npc_id}:")]
            flags.append(f"npc_relation:{npc_id}:{updated}")
        relation = _relationship(flags, npc_id)
        if topic_id == "memory":
            flags.append(f"npc_memory:{npc_id}")
        db.execute(
            "UPDATE story_progress SET flags=? WHERE user_id=?",
            (json.dumps(sorted(set(flags)), ensure_ascii=False, separators=(",", ":")), user_id),
        )
        db.commit()

        message = f"Ты расспросил: {topic_name}.\n\n{npc['name']}: «{topic_text}»"
        if gain:
            message += f"\n\nОтношение: {RELATIONSHIP_LABELS[relation]}."
        if topic_id == "memory":
            message += "\n\nВ журнале заметок появилась новая запись о прошлом Эйдраса."
        if npc_id == "crypt_scribe":
            message += "\n\nВ журнале появилось скрытое поручение: «Имя под камнем». Найди последний штандарт в Крепости расколотого солнца."
        return {
            "ok": True, "repeat": False, "npc": npc["name"],
            "relationship": {"score": relation, "label": RELATIONSHIP_LABELS[relation]},
            "message": message,
        }
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
