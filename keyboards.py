from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton


def main_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🧭 Мир"), KeyboardButton(text="📖 Сюжет")],
            [KeyboardButton(text="⚔️ Бой"), KeyboardButton(text="🎒 Рюкзак")],
            [KeyboardButton(text="🧙 Герой"), KeyboardButton(text="🛒 Лавка")],
            [KeyboardButton(text="📜 Задания"), KeyboardButton(text="🏰 Башня")],
        ],
        resize_keyboard=True,
        input_field_placeholder="Куда приведёт тебя Бездна?"
    )


def heroes_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🛡️ Рыцарь", callback_data="hero_cyborg")],
        [InlineKeyboardButton(text="🗡️ Ассасин", callback_data="hero_ninja")],
        [InlineKeyboardButton(text="🔮 Маг", callback_data="hero_psionic")]
    ])


def battle_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="⚔️ Атаковать"), KeyboardButton(text="✨ Навык")],
            [KeyboardButton(text="🛡 Защита"), KeyboardButton(text="💊 Зелье")],
            [KeyboardButton(text="🏃 Отступить")]
        ],
        resize_keyboard=True,
        input_field_placeholder="Твой ход — выбери тактику..."
    )


def equipment_keyboard(items):
    from inventory import ITEMS
    rows = []
    for item in items:
        data = ITEMS.get(item)
        if data and data.get("type") in {"weapon", "armor", "helmet", "shield", "gloves", "boots", "ring", "amulet", "artifact"}:
            rows.append([InlineKeyboardButton(text=f"⚙️ {data['name']}", callback_data=f"equip_{item}")])
    rows.append([InlineKeyboardButton(text="❌ Снять экипировку", callback_data="unequip")])
    rows.append([InlineKeyboardButton(text="🔙 В главное меню", callback_data="equipment_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
