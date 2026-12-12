ITEMS = {
    "iron_sword": {"name": "⚔️ Железный меч", "type": "weapon", "damage": 10, "rarity": "common", "rarity_label": "ОБЫЧНЫЙ"},
    "steel_sword": {"name": "🗡️ Стальной клинок", "type": "weapon", "damage": 18, "rarity": "uncommon", "rarity_label": "НЕОБЫЧНЫЙ"},
    "abyss_blade": {"name": "🌑 Клинок Бездны", "type": "weapon", "damage": 28, "rarity": "epic", "rarity_label": "ЭПИЧЕСКИЙ"},
    "steel_armor": {"name": "🛡 Стальная броня", "type": "armor", "armor": 10, "rarity": "uncommon", "rarity_label": "НЕОБЫЧНЫЙ"},
    "reinforced_armor": {"name": "🛡 Усилённая броня", "type": "armor", "armor": 18, "rarity": "rare", "rarity_label": "РЕДКИЙ"},
    "guardian_armor": {"name": "🛡 Доспех стража", "type": "armor", "armor": 28, "rarity": "epic", "rarity_label": "ЭПИЧЕСКИЙ"},
    "hunter_blade": {"name": "🗡️ Клинок охотника", "type": "weapon", "damage": 14, "rarity": "uncommon", "rarity_label": "НЕОБЫЧНЫЙ"},
    "runic_saber": {"name": "🔷 Руническая сабля", "type": "weapon", "damage": 22, "rarity": "rare", "rarity_label": "РЕДКИЙ"},
    "storm_halberd": {"name": "⚡ Алебарда бури", "type": "weapon", "damage": 32, "rarity": "epic", "rarity_label": "ЭПИЧЕСКИЙ"},
    "dragon_fang": {"name": "🐉 Клык дракона", "type": "weapon", "damage": 40, "rarity": "epic", "rarity_label": "ЭПИЧЕСКИЙ"},
    "void_reaper": {"name": "🌌 Жнец Пустоты", "type": "weapon", "damage": 50, "rarity": "legendary", "rarity_label": "ЛЕГЕНДАРНЫЙ"},
    "scout_armor": {"name": "🧥 Доспех разведчика", "type": "armor", "armor": 14, "rarity": "uncommon", "rarity_label": "НЕОБЫЧНЫЙ"},
    "rune_plate": {"name": "🔷 Рунический панцирь", "type": "armor", "armor": 22, "rarity": "rare", "rarity_label": "РЕДКИЙ"},
    "storm_guard": {"name": "⚡ Броня грозового стража", "type": "armor", "armor": 32, "rarity": "epic", "rarity_label": "ЭПИЧЕСКИЙ"},
    "dragon_scale": {"name": "🐉 Чешуйчатый доспех", "type": "armor", "armor": 40, "rarity": "epic", "rarity_label": "ЭПИЧЕСКИЙ"},
    "void_aegis": {"name": "🌌 Эгида Пустоты", "type": "armor", "armor": 50, "rarity": "legendary", "rarity_label": "ЛЕГЕНДАРНЫЙ"},
    "health_potion": {"name": "💊 Зелье здоровья", "type": "consumable", "heal": 30, "rarity": "common", "rarity_label": "ОБЫЧНЫЙ"},
    "scrap_metal": {"name": "⚙️ Металлолом", "type": "material", "rarity": "common", "rarity_label": "МАТЕРИАЛ"},
    "beast_hide": {"name": "🐾 Шкура чудовища", "type": "material", "rarity": "uncommon", "rarity_label": "МАТЕРИАЛ"},
    "abyss_crystal": {"name": "💎 Кристалл Бездны", "type": "material", "rarity": "rare", "rarity_label": "РЕДКИЙ МАТЕРИАЛ"},
}
def starter_inventory():
    return ["iron_sword"]
def get_item(item_id):
    return ITEMS.get(item_id)
def inventory_text(items):
    if not items:
        return "🎒 Рюкзак пуст\n\nНайди предметы в башне или купи их в магазине."
    counts = {}
    for item in items:
        if item in ITEMS:
            counts[item] = counts.get(item, 0) + 1
    result = "🎒 РЮКЗАК\n\n"
    for item, count in counts.items():
        data = ITEMS[item]
        suffix = f" ×{count}" if count > 1 else ""
        result += f"• {data['name']}{suffix}\n"
    result += "\n📦 Всего предметов: " + str(sum(counts.values()))
    return result
def equipment_text(items, equipped=""):
    equipped_set = {x for x in (equipped or "").split(",") if x}
    slots = {"weapon": "⚔️ Оружие", "armor": "🛡 Броня"}
    lines = []
    for slot, title in slots.items():
        current = next((ITEMS[item]["name"] for item in equipped_set
                        if item in items and ITEMS.get(item, {}).get("type") == slot), "нет")
        lines.append(f"{title}: {current}")
    details = []
    for item_id in items:
        data = ITEMS.get(item_id)
        if not data or data.get("type") not in ("weapon", "armor"):
            continue
        stat = f"+{data.get('damage', 0)} урона" if data["type"] == "weapon" else f"+{data.get('armor', 0)} защиты"
        details.append(f"• {data['name']} — {stat} · {data.get('rarity_label', 'ОБЫЧНЫЙ')}")
    return "🛡 СНАРЯЖЕНИЕ\\n\\n" + "\\n".join(lines) + ("\\n\\n📊 ПРЕДМЕТЫ ДЛЯ СРАВНЕНИЯ\\n" + "\\n".join(details) if details else "") + "\\n\\nВыбери предмет для экипировки."
