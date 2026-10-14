"""First chapter of Chronicles of the Abyss.

Story state is stored in SQLite alongside the existing character data. On Render's
free ephemeral filesystem, this state can be lost when the service restarts.
"""
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

# Curated dark-fantasy references supplied for the game's visual direction.
# Telegram falls back to the text scene if a remote image is unavailable.
STORY_IMAGES = {
    0: "https://images.openai.com/static-rsc-4/-NedgSS3T9XEJX4Y4BJ0b-VJ-mFDq1du9Kr4GC4c23cPbdRqzJuojhTQ0oRSOOB9nbvknl6S1-7NDJpnUgWwNIX5Vp1RgOO4zETT29FGkUj0zwcrrNufIHnFBX68PGsr9d-oasAGQLGQ0mDcz5T1E2Nj-5JgiDLcjylMhm_mX9k?purpose=inline",
    1: "https://images.openai.com/static-rsc-4/TMpEtRcdmEIX6qkM4Wphjl3R92weR6ZtaVTqVYqeMEXl81YYfCzbIgekygVthg4HEAe-qOaXvW2O5u8RlUo0TEsjrs8VIc5F2BX_JYLI8_g1UlHOJYyBUKWsfMvSubbezVV5BFXPLGyNypSwuoMzmrZMKhTvV_YSubq0Reqd2pk?purpose=inline",
    2: "https://images.openai.com/static-rsc-4/TMpEtRcdmEIX6qkM4Wphjl3R92weR6ZtaVTqVYqeMEXl81YYfCzbIgekygVthg4HEAe-qOaXvW2O5u8RlUo0TEsjrs8VIc5F2BX_JYLI8_g1UlHOJYyBUKWsfMvSubbezVV5BFXPLGyNypSwuoMzmrZMKhTvV_YSubq0Reqd2pk?purpose=inline",
    3: "https://images.openai.com/static-rsc-4/0_6oWTQJqWpPd7pCyxHrCGVl-B7HtYcfwFd0oJWXnM86_JcD0BaJu8kRdXv9UAy5kzGP3xND0YglX6kZvDFV7I5bBNqTy_Lbn9V0zaRZFLOGdRXuD6n16mCcLKbihuU6KeHXrlCi93x5TG_a3zUp89cdaNVwbDFN4SA4D6OWt5E?purpose=inline",
}


def story_image_url(scene: int) -> str | None:
    return STORY_IMAGES.get(scene)


def story_keyboard(scene: int) -> InlineKeyboardMarkup:
    choices = {
        0: [
            ("🌲 Войти в проклятый лес", "story:forest"),
            ("🛤 Идти по старой дороге", "story:road"),
        ],
        1: [
            ("🩸 Помочь незнакомцу", "story:help"),
            ("🌑 Оставить его судьбе", "story:leave"),
        ],
        2: [
            ("✋ Коснуться древней руны", "story:rune"),
            ("🚶 Обойти алтарь", "story:bypass"),
        ],
        3: [
            ("⚔️ Испытать силы в первом бою", "story:battle"),
            ("📖 Перечитать главу", "story:restart"),
        ],
    }
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=label, callback_data=data)]
        for label, data in choices.get(scene, choices[3])
    ])


def story_text(scene: int, flags: list[str]) -> str:
    route = "лесной тропой" if "forest" in flags else "старой дорогой"
    if scene == 0:
        return (
            "📖 ХРОНИКИ БЕЗДНЫ\n"
            "Глава I — Граница забытых земель\n\n"
            "Королевство погибло задолго до твоего рождения. Его города поглотил пепел, "
            "а в ночном тумане шепчутся имена тех, кого давно похоронили.\n\n"
            "На краю забытых земель ветер приносит запах сырой земли и железа. "
            "Впереди расходятся две дороги. Какая приведёт тебя к истине?"
        )
    if scene == 1:
        path_text = (
            "Ты сворачиваешь под чёрные кроны. Ветки цепляются за плащ, а между деревьями "
            "мерцают тусклые огни." if "forest" in flags else
            "Ты выбираешь разбитую каменную дорогу. В колеях застоялась чёрная вода, "
            "а вдали видны развалины придорожной часовни."
        )
        return (
            "🌫 ГРАНИЦА ЗАБЫТЫХ ЗЕМЕЛЬ\n\n" + path_text +
            "\n\nУ обочины лежит раненый путник. Его ладонь сжимает сломанный медальон. "
            "«Не ходи к руинам после заката… там проснулось нечто», — шепчет он. "
            "Ты можешь помочь ему или пройти мимо."
        )
    if scene == 2:
        if "help" in flags:
            encounter = (
                "Ты перевязываешь рану путника. В благодарность он отдаёт тебе "
                "маленькое лечебное зелье и предупреждает: древние руны отвечают не каждому."
            )
        else:
            encounter = (
                "Ты оставляешь путника позади. Его шёпот ещё долго преследует тебя, "
                "пока впереди не появляется каменный алтарь, покрытый древними знаками."
            )
        return (
            "🕯 АЛТАРЬ ПОД ПЕПЛОМ\n\n" + encounter +
            "\n\nВ центре алтаря пульсирует тусклая руна. Воздух вокруг неё дрожит, "
            "словно за камнем скрывается чьё-то дыхание. Коснуться её — рискнуть. "
            "Обойти — значит отказаться от ответа."
        )
    if scene == 3:
        outcome = (
            "Руна вспыхивает холодным светом. На миг ты видишь башню, которой нет ни на одной карте, "
            "и слышишь голос: «Бездна уже знает твоё имя»." if "rune" in flags else
            "Ты обходишь алтарь. Камень трескается у тебя за спиной, но ты не оборачиваешься. "
            "Не всякая тайна стоит своей цены."
        )
        aid = (
            "Путник останется жив благодаря тебе." if "help" in flags else
            "Судьба путника остаётся неизвестной."
        )
        reward = (
            "Ты получил опыт за прикосновение к древней магии." if "rune" in flags else
            "За осторожность ты находишь несколько старых монет у подножия алтаря."
        )
        return (
            "🕯 КОНЕЦ ПЕРВОГО ЭПИЗОДА\n\n" + outcome + "\n\n" + aid +
            "\n" + reward +
            "\n\nВпереди лежат руины, где начинается твой первый настоящий бой. "
            "Подготовься и продолжи путь."
        )
    return "📖 Глава I завершена. История продолжается за руинами забытых земель."
