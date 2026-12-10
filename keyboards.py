from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton


def main_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🧭 ИССЛЕДОВАТЬ"), KeyboardButton(text="📖 ИСТОРИЯ")],
            [KeyboardButton(text="⚔️ БОЙ"), KeyboardButton(text="🏰 РУИНЫ")],
            [KeyboardButton(text="🧙 ГЕРОЙ"), KeyboardButton(text="🛡 СНАРЯЖЕНИЕ")],
            [KeyboardButton(text="🎒 РЮКЗАК"), KeyboardButton(text="🛒 ЛАВКА")],
            [KeyboardButton(text="📜 ЗАДАНИЯ"), KeyboardButton(text="🏆 РЕЙТИНГ")],
        ],
        resize_keyboard=True,
        input_field_placeholder="Выбери путь в Бездне..."
    )


def heroes_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⚔️ ВОИН", callback_data="hero_cyborg")],
        [InlineKeyboardButton(text="🏹 СЛЕДОПЫТ", callback_data="hero_ninja")],
        [InlineKeyboardButton(text="🔮 ЧАРОДЕЙ", callback_data="hero_psionic")]
    ])


def battle_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="⚔️ АТАКА"), KeyboardButton(text="✨ НАВЫК")],
            [KeyboardButton(text="🛡 ЗАЩИТА"), KeyboardButton(text="💊 ЗЕЛЬЕ")],
            [KeyboardButton(text="🏃 ПОБЕГ")]
        ],
        resize_keyboard=True,
        input_field_placeholder="Выбери действие в бою..."
    )


def equipment_keyboard(items):
    from inventory import ITEMS
    rows = []
    for item in items:
        data = ITEMS.get(item)
        if data and data.get("type") in ("weapon", "armor"):
            rows.append([InlineKeyboardButton(text=f"⚙️ {data['name']}", callback_data=f"equip_{item}")])
    rows.append([InlineKeyboardButton(text="❌ Снять экипировку", callback_data="unequip")])
    rows.append([InlineKeyboardButton(text="🔙 В главное меню", callback_data="equipment_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
