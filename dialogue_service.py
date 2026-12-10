"""Persistent ambient NPC conversations that enrich open-world locations."""
import json

from database import connect
from world import position_from_flags


DIALOGUES = {
    "watcher": {
        "name": "Старший дозорный Оррен",
        "location": (0, -4),
        "topics": {
            "signals": ("О трёх огнях", "«Три огня — не просто сигнал. Первый зовёт живых, второй предупреждает мёртвых, третий должен быть зажжён тем, кто помнит корону. Марта знает больше, чем говорит»." ),
            "north": ("О северном перевале", "«Когда перевал замёрз, дозор продолжал нести службу. Иногда ночью я слышу перекличку постов, хотя мои товарищи давно погибли»." ),
            "crown": ("О королевской короне", "«Корона раскололась не от удара врага. Кто-то открыл ворота изнутри. Имена предателей стёрли вместе с именами королей»." ),
        },
    },
    "captain": {
        "name": "Капитан Вейра",
        "location": (0, 4),
        "topics": {
            "fleet": ("Об исчезнувшем флоте", "«Наши корабли ушли в море в ясный день. Вернулись только сигнальные огни — они горели под водой»." ),
            "harbor": ("О затонувшей гавани", "«Под старым пирсом есть колокол. Если он прозвонит трижды, не отвечай на зов из глубины»." ),
            "abyss": ("О Бездне", "«Море не поглотило флот. Оно пропустило его куда-то ещё. Иногда оттуда приходят письма, написанные рукой давно умерших моряков»." ),
        },
    },
}


def dialogue_for_location(x, y):
    for npc_id, npc in DIALOGUES.items():
        if tuple(npc["location"]) == (int(x), int(y)):
            return {
                "id": npc_id,
                "name": npc["name"],
                "choices": [
                    {"id": topic_id, "label": topic[0]}
                    for topic_id, topic in npc["topics"].items()
                ],
            }
    return None


def choose_dialogue(user_id, npc_id, topic_id):
    npc = DIALOGUES.get(npc_id)
    if not npc or topic_id not in npc["topics"]:
        return {"ok": False, "error": "dialogue_unavailable"}
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        lock = " FOR UPDATE" if __import__("database").DATABASE_URL else ""
        db.execute(
            "INSERT INTO story_progress(user_id,scene,flags,completed) VALUES(?,0,'[]',0) ON CONFLICT(user_id) DO NOTHING",
            (user_id,),
        )
        row = db.execute("SELECT scene,flags,completed FROM story_progress WHERE user_id=?" + lock, (user_id,)).fetchone()
        try:
            flags = json.loads(row["flags"] or "[]")
        except (TypeError, ValueError):
            flags = []
        if not isinstance(flags, list):
            flags = []
        if position_from_flags(flags) != tuple(npc["location"]):
            db.rollback()
            return {"ok": False, "error": "npc_not_here"}
        marker = f"dialogue:{npc_id}:{topic_id}"
        topic_name, text = npc["topics"][topic_id]
        if marker in flags:
            db.rollback()
            return {"ok": True, "repeat": True, "npc": npc["name"],
                    "message": f"{npc['name']} больше нечего добавить об этой теме.\n\n«{text}»"}
        flags.append(marker)
        db.execute(
            "UPDATE story_progress SET flags=? WHERE user_id=?",
            (json.dumps(sorted(set(flags)), ensure_ascii=False, separators=(",", ":")), user_id),
        )
        db.commit()
        return {"ok": True, "repeat": False, "npc": npc["name"],
                "message": f"Ты расспросил: {topic_name}.\n\n{npc['name']}: «{text}»"}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
