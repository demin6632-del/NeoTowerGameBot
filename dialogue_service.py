"""Persistent NPC conversations, relationship progression and hidden quest hooks."""
import json

import database
from database import connect, grant_reward_once
from world import position_from_flags

DIALOGUES = {
    "marta": {
        "name": "Марта", "location": (0, 0),
        "topics": {
            "village": ("О жизни в Пепельной деревне", "«Мы держимся не потому, что сильны. Просто каждый здесь помнит, кого не смог спасти. В ночь падения Эйдраса колокол ударил трижды, хотя звонаря давно не было. После третьего удара люди забыли лица собственных детей. Я осталась, потому что помнила одну девочку… а утром её имя исчезло даже из моей памяти. Если хочешь помочь — не обещай невозможного. Просто возвращайся, когда понадобится»."),
            "watchfire": ("О старых сигнальных огнях", "«Три огня связывали дозорные посты. Первый предупреждал живых, второй — тех, кто уже умер, а третий не должен был зажигаться никогда. Когда один погас, остальные горели ещё семь ночей. На восьмую все дозорные прислали один и тот же отчёт: “Король вернулся, но тень идёт впереди него”. Потом исчезли люди, которые умели читать сигналы»."),
            "heir": ("О шраме в форме короны", "Марта долго молчит. «Я видела этот знак на печати, которую принесли из королевского склепа. Печать была холодной, пока её не положили рядом с твоей рукой. Тогда камень покрылся инеем изнутри. На обратной стороне было вырезано имя, но оно исчезло, когда я попыталась прочесть его вслух. Некоторые имена опасно произносить»."),
            "memory": ("Вспомнить прошлое вместе", "Марта достаёт обгоревшую страницу. На полях — рисунок трёх огней, короны и человека без лица. «Я берегла это для того, кто однажды вернётся. На обороте почерк королевского летописца: “Если носитель шрама спросит, кем он был, не отвечайте. Спросите, кем он хочет стать”. Я думала, это пророчество. Теперь боюсь, что это инструкция»."),
            "aftermath": ("Рассказать о голосе Башни", "Марта внимательно слушает рассказ о том, что произошло у затонувшего архива. «Значит, Башня услышала твой выбор. Тогда и нам придётся выбирать, кому доверить следующую улику»."),
        },
    },
    "watcher": {
        "name": "Старший дозорный Оррен", "location": (0, -4),
        "topics": {
            "signals": ("О трёх огнях", "«Три огня — не просто сигнал. Первый зовёт живых, второй предупреждает мёртвых, третий должен быть зажжён тем, кто помнит корону. Но в последнем приказе было добавлено: “Не зажигать третий огонь, даже если голос короля будет просить об этом”. Марта хранит копию приказа. И да — она знает больше, чем говорит»."),
            "north": ("О северном перевале", "«Когда перевал замёрз, дозор продолжал нести службу. Иногда ночью я слышу перекличку постов, хотя мои товарищи давно погибли. Самое страшное — голоса называют пароли, которые мы придумали уже после их смерти. Кто-то подслушивает не прошлое. Он подслушивает наши воспоминания»."),
            "crown": ("О королевской короне", "«Корона раскололась не от удара врага. Кто-то открыл ворота изнутри. В архиве я видел список тех, кто стоял у Чёрных врат: король, три хранителя и человек с пустой строкой вместо имени. Имена предателей стёрли вместе с именами королей. Но пустая строка осталась»."),
            "memory": ("О последнем приказе дозора", "«Перед падением Эйдраса нам приказали охранять не ворота, а человека. Приказ был запечатан королевской кровью: “Если он вернётся без памяти, не позволяйте ему услышать своё настоящее имя”. Я думал, речь о наследнике. Теперь вижу твой шрам и понимаю: возможно, мы охраняли не человека, а границу между ним и тем, кто его копирует»."),
        },
    },
    "captain": {
        "name": "Капитан Вейра", "location": (0, 4),
        "topics": {
            "fleet": ("Об исчезнувшем флоте", "«Наши корабли ушли в море в ясный день. Вернулись только сигнальные огни — они горели под водой. На каждом борту был один и тот же пассажир, хотя капитаны клялись, что плыли порознь. Матросы описывали его по-разному, но все помнили одну фразу: “Берег — это место, где меня ещё не забыли”»."),
            "harbor": ("О затонувшей гавани", "«Под старым пирсом есть колокол. Если он прозвонит трижды, не отвечай на зов из глубины. Первый звон слышат рыбаки, второй — утонувшие, третий слышит тот, кто стоит у Чёрных врат. После третьего звона море на минуту становится зеркалом. Не смотри в него: отражение может моргнуть раньше тебя»."),
            "abyss": ("О Бездне", "«Море не поглотило флот. Оно пропустило его куда-то ещё. Иногда оттуда приходят письма, написанные рукой давно умерших моряков. В последнем письме адмирал просил не искать корабли, а найти астронома, который стёр созвездие с карты. Он утверждал, что звёзды — это отверстия, через которые кто-то смотрит на мир»."),
            "memory": ("О письме из другого берега", "«Я получила письмо с подписью адмирала, погибшего три века назад. Он просил не спасать флот, а не дать ему вернуться. В письме была приписка: “Если человек со шрамом доберётся до Башни, не показывайте ему горизонт. Он вспомнит, что видел за ним”. Бумага была подписана твоим именем — тем самым, которое исчезает с документов»."),
        },
    },
    "crypt_scribe": {
        "name": "Безымянный писарь", "location": (-4, 0),
        "topics": {"inscription": ("О надписи без имени", "Писарь проводит пальцем по крышке саркофага. Под пылью проступают слова: «Имя не было уничтожено. Его отдали тому, кто хранит последний штандарт». Ниже проступает другая строка: «Ищи знамя там, где ветер движется без ветра. Четвёртый сигнал не должен получить ответа». На полях появляется знак расколотого солнца. «Когда принесёшь знак, хранитель штандарта узнает тебя — если ты уже собрал свидетельства трёх огней».")},
    },
    "last_standard": {
        "name": "Последний знаменосец", "location": (4, 0),
        "topics": {"answer": ("Предъявить знак и обрывок знамени", "Знаменосец узнаёт ткань и знак на твоей ладони. Он опускает оружие. «Четвёртый огонь был ложью. Я поддерживал его, чтобы двойник шёл за моим знаменем, а не за настоящим проходом. Но приказ подменили — дозор открыл путь не приманке, а тому, кто носит твоё лицо». Он отдаёт тебе осколок памяти. «Имя не было уничтожено. Ты сам приказал спрятать его, чтобы Бездна не смогла произнести его твоим голосом. Но тот, кто вернёт тебе имя, может вернуть и чужую волю вместе с ним».")},
    },
    "elian_echo": {
        "name": "Эхо Элиана", "location": (0, 1),
        "topics": {
            "give_fragment": ("Доверить Элиану осколок памяти", "Голос Элиана становится яснее. «Я узнаю эту память. Ты отдал её мне не для хранения — ты попросил проверить, не подменили ли в ней последнюю часть твоего имени. Я не стану возвращать тебе имя. Пока нет. Сначала мы найдём запись о том, кто вышел из Башни вместо тебя». Эхо принимает осколок, но не забирает его из твоих рук: теперь он связан с печатью хранителей."),
            "keep_fragment": ("Оставить осколок при себе", "Ты сжимаешь осколок. Эхо Элиана отступает, и голос звучит уже из самой Башни: «Тогда слушай его только через собственную память. Не позволяй никому прочесть надпись вместо тебя». На поверхности осколка проступает часть схемы первого яруса. Элиан не одобряет решение, но признаёт твоё право."),
            "break_fragment": ("Разбить осколок памяти", "Ты ударяешь осколок о камень. Он не рассыпается — из него вырывается чужой голос, произносящий твоё имя чужими губами. Эхо Элиана заслоняет тебя собой: «Ты уничтожил не память, а приманку. Теперь тот, кто искал её, знает, что ты здесь». На ладони остаётся холодный след, похожий на незамкнутую корону."),
        },
    },
    "tower_echo": {
        "name": "Голос Башни", "location": (0, 1),
        "topics": {
            "answer": ("Ответить на голос Башни", "Башня отвечает не словами, а воспоминанием, которое невозможно спутать с чужим. Ты видишь собственную руку у Чёрных врат и слышишь приказ, произнесённый твоим голосом."),
        },
    },
    "archive_witness": {
        "name": "Свидетель из глубины", "location": (0, 1),
        "topics": {
            "record": ("Выслушать Свидетеля", "Свидетель не показывает лица. «Я видел, как ты оставил три разных пути, потому что знал: один из них приведёт сюда не тебя. Твой выбор уже изменил следы в Башне. Но за каждым следом есть продолжение — и теперь оно принадлежит тебе»."),
        },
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
            "quest_silent_name_started" not in flags
            or "story_last_bearer_revealed" not in flags
            or "quest_silent_name_done" in flags
        ):
            return None
        if npc_id == "elian_echo":
            if "story_standard_memory_fragment" not in flags or any(
                flag.startswith("story_elian_choice:") for flag in flags
            ):
                continue
        if npc_id == "tower_echo" and (
            not any(flag.startswith("story_elian_choice:") for flag in flags)
            or "story_tower_echo_answered" in flags
        ):
            continue
        if npc_id == "archive_witness" and (
            not any(
                flag.startswith("story_route_event_done:")
                for flag in flags
            )
            or "story_route_witness_done" in flags
        ):
            continue
        relation = _relationship(flags, npc_id)
        choices = [
            {"id": topic_id, "label": topic[0]}
            for topic_id, topic in npc["topics"].items()
            if topic_id != BONUS_TOPICS.get(npc_id) or relation >= 2
        ]
        if (
            npc_id == "marta"
            and any(flag.startswith("story_memory_route:") for flag in flags)
            and "dialogue:marta:aftermath" not in flags
        ):
            choices.append({
                "id": "aftermath",
                "label": DIALOGUES["marta"]["topics"]["aftermath"][0],
            })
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
        if npc_id == "last_standard" and (
            "quest_silent_name_started" not in flags
            or "story_last_bearer_revealed" not in flags
        ):
            db.rollback()
            return {"ok": False, "error": "dialogue_unavailable"}
        if npc_id == "elian_echo" and "story_standard_memory_fragment" not in flags:
            db.rollback()
            return {"ok": False, "error": "dialogue_unavailable"}
        if npc_id == "elian_echo" and any(
            flag.startswith("story_elian_choice:") for flag in flags
        ):
            db.rollback()
            return {"ok": False, "error": "story_choice_already_made"}
        if npc_id == "tower_echo" and (
            not any(flag.startswith("story_elian_choice:") for flag in flags)
            or "story_tower_echo_answered" in flags
        ):
            db.rollback()
            return {"ok": False, "error": "dialogue_unavailable"}
        if npc_id == "archive_witness" and (
            not any(
                flag.startswith("story_route_event_done:")
                for flag in flags
            )
            or "story_route_witness_done" in flags
        ):
            db.rollback()
            return {"ok": False, "error": "dialogue_unavailable"}
        if npc_id == "marta" and topic_id == "aftermath" and (
            not any(flag.startswith("story_memory_route:") for flag in flags)
            or "story_tower_echo_answered" not in flags
        ):
            db.rollback()
            return {"ok": False, "error": "dialogue_unavailable"}

        marker = f"dialogue:{npc_id}:{topic_id}"
        topic_name, topic_text = npc["topics"][topic_id]
        if npc_id == "marta" and topic_id == "aftermath":
            route = next(
                (flag.split(":", 1)[1] for flag in flags if flag.startswith("story_memory_route:")),
                None,
            )
            route_text = {
                "elian": "«Элиан знает, какую запись искать. Я подготовлю для него копии журналов дозора. Но если он скрывает часть правды, мы узнаем об этом первыми». Марта отмечает на карте путь к архиву хранителей.",
                "solo": "«Ты сохранил осколок и не позволил никому распоряжаться твоей памятью. Я отмечу путь, которого нет на картах хранителей. Идти придётся одному — зато след будет только твоим». Марта передаёт тебе тайную отметку на карте.",
                "hunted": "«Если двойник услышал тебя, он начнёт искать не осколок, а свидетелей. Я спрячу жителей и подготовлю ложный след». Марта ставит на карте знак опасности: теперь охотник может появиться в исследовании.",
            }
            topic_text = route_text.get(route, topic_text)
        if npc_id == "tower_echo":
            branch = next(
                (flag.split(":", 1)[1] for flag in flags if flag.startswith("story_elian_choice:")),
                None,
            )
            branch_text = {
                "give_fragment": "Ты видишь, как Элиан касается печати хранителей. На миг две памяти совпадают: твоя и его. Башня показывает закрытую дверь с надписью «Свидетель». Голос Элиана шепчет: «Теперь я знаю, какую запись искать. Но дверь откроется только изнутри».",
                "keep_fragment": "Осколок нагревается в твоей ладони и проецирует карту первого яруса. На ней отмечен путь, которого нет на карте хранителей. Башня признаёт твоё решение: «Сохранивший память сам выберет, что считать правдой».",
                "break_fragment": "Из трещины поднимается силуэт твоего двойника. Он произносит: «Я услышал». Башня запечатывает проход за ним, но на стене остаётся чёрная метка охоты. Теперь двойник знает, что ты отказался от приманки.",
            }
            topic_text = branch_text.get(branch, topic_text)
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

        if npc_id == "archive_witness":
            route = next(
                (
                    flag.split(":", 1)[1]
                    for flag in flags
                    if flag.startswith("story_memory_route:")
                ),
                None,
            )
            if route not in {"elian", "solo", "hunted"}:
                db.rollback()
                return {"ok": False, "error": "dialogue_unavailable"}
            branch_text = {
                "elian": "«Элиан должен искать не имя, а запись о последнем выходе. Я оставлю ему знак на двери архива. Когда он найдёт страницу Свидетеля, ты узнаешь, кто покинул Башню первым».",
                "solo": "«Твоя карта неполна намеренно. Под первой лестницей есть развилка: левая ступень ведёт к залу без дверей. Там оставлена метка, которую увидит только тот, кто сам выбрал путь».",
                "hunted": "«Охотник уже проверял деревню. Ты сбил его след, но он вернётся к тому, чьё лицо носит. Я оставлю на стенах три ложные метки. Если услышишь своё имя из-за спины — не оборачивайся, ищи знак на камне».",
            }
            db.rollback()
            db.close()
            granted = grant_reward_once(
                user_id, "story_route_witness_done", 60, 50,
                extra_flags=[
                    marker,
                    f"story_route_followup_unlocked:{route}",
                ],
            )
            if not granted:
                return {
                    "ok": True, "repeat": True, "npc": npc["name"],
                    "message": "Свидетель уже оставил тебе свою отметку. Следующий путь открыт.",
                }
            return {
                "ok": True, "repeat": False, "npc": npc["name"],
                "message": (
                    f"{npc['name']}: «{branch_text[route]}»"
                    "\\n\\nПолучено: 60 XP и 50 кредитов. В журнале появился новый след."
                ),
                "xp": 60, "credits": 50,
            }

        if npc_id == "last_standard":
            db.rollback()
            db.close()
            granted = grant_reward_once(
                user_id, "quest_silent_name_done", 140, 110,
                extra_flags=[marker, "story_standard_memory_fragment"],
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
        if npc_id == "elian_echo":
            flags.append(f"story_elian_choice:{topic_id}")
        if npc_id == "tower_echo":
            flags.append("story_tower_echo_answered")
            branch = next(
                (flag.split(":", 1)[1] for flag in flags if flag.startswith("story_elian_choice:")),
                None,
            )
            route = {
                "give_fragment": "elian",
                "keep_fragment": "solo",
                "break_fragment": "hunted",
            }.get(branch)
            if route:
                flags.append(f"story_memory_route:{route}")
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
