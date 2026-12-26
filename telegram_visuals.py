"""Consistent, compact visual formatting for Telegram RPG messages."""

DIVIDER = "━━━━━━━━━━━━━━━━━━━━"
MATERIAL_NAMES = {
    "scrap_metal": "Обломок металла",
    "beast_hide": "Шкура чудовища",
    "abyss_crystal": "Кристалл Бездны",
}


def _bar(current, maximum, width=10):
    maximum = max(1, int(maximum or 1))
    current = max(0, min(int(current or 0), maximum))
    filled = round(current / maximum * width)
    return "▰" * filled + "▱" * (width - filled)


def format_battle_status(player, state, floor, continuation=False):
    """Render a battle screen with readable HP bars and clear combat state."""
    player_hp = int(state.get("player_hp", 0))
    player_max = int(player["hp"])
    enemy = state.get("enemy") or {}
    enemy_name = str(enemy.get("name") or "Неизвестный противник")
    enemy_hp = int(state.get("enemy_hp", 0))
    enemy_max = int(enemy.get("hp") or enemy_hp or 1)
    title = "⚔️ СРАЖЕНИЕ ПРОДОЛЖАЕТСЯ" if continuation else "⚔️ НАЧАЛО СРАЖЕНИЯ"
    lines = [
        title,
        DIVIDER,
        f"🏰 Испытание · этаж {int(floor)}",
        "",
        f"🧙 {player['name']}  ·  ❤️ {player_hp}/{player_max} HP",
        f"{_bar(player_hp, player_max)}",
        "",
        f"👹 {enemy_name}  ·  ❤️ {enemy_hp}/{enemy_max} HP",
        f"{_bar(enemy_hp, enemy_max)}",
    ]
    if enemy.get("boss"):
        lines.extend(["", f"💀 БОСС · {enemy.get('special', 'Особая атака')}"])
    cooldown = int(state.get("skill_cooldown", 0) or 0)
    lines.extend([
        "",
        f"✨ Навык: перезарядка {cooldown} ход." if cooldown else "✨ Особый навык готов к применению.",
        DIVIDER,
        "Выбери действие:",
    ])
    return "\n".join(lines)


def format_battle_victory(result, max_floor):
    """Render tower and open-world victories without assuming a tower floor exists."""
    if not result.get("awarded"):
        return (
            "ℹ️ ПОБЕДА УЖЕ УЧТЕНА\n"
            f"{DIVIDER}\n"
            "Награда за это сражение уже была начислена. Повторного начисления нет."
        )

    world_battle = bool(result.get("world_encounter"))
    enemy_name = result.get("enemy_name", "противник")
    lines = [
        "👑 ПОБЕДА В СРАЖЕНИИ" if int(result.get("floor", 0) or 0) >= int(max_floor) and not world_battle else "🏆 ПОБЕДА!",
        DIVIDER,
        f"👹 Противник: {enemy_name}",
    ]
    if world_battle:
        lines.append("🧭 Региональное столкновение")
    else:
        lines.append(f"🏰 Этаж Башни: {int(result.get('floor', 1))}")
    lines.extend([
        "",
        "🎁 НАГРАДА",
        f"💰 +{int(result.get('reward', 0))} кредитов",
        f"⭐ +{int(result.get('xp_reward', 0))} XP",
    ])
    material = result.get("material")
    if material:
        lines.append(f"🧱 {MATERIAL_NAMES.get(material, material)}")
    if not world_battle:
        lines.append("🏰 Все испытания пройдены!" if int(result.get("floor", 0)) >= int(max_floor) else "⬆️ Следующий этаж открыт.")
    lines.append(DIVIDER)
    return "\n".join(lines)


def format_battle_defeat(result):
    respawn_hp = result.get("respawn_hp")
    lines = ["💀 ПОРАЖЕНИЕ", DIVIDER, "Противник оказался сильнее."]
    if respawn_hp is not None:
        lines.append(f"❤️ Здоровье после восстановления: {int(respawn_hp)} HP")
    lines.extend(["", "Подготовься и попробуй снова."])
    return "\n".join(lines)


def format_quest_log(quest_log):
    completed = int(quest_log.get("completed_count", 0))
    total = int(quest_log.get("total_count", len(quest_log.get("quests", []))))
    active = int(quest_log.get("active_count", 0))
    lines = [
        "📜 ЛЕТОПИСЬ ЗАДАНИЙ",
        DIVIDER,
        f"🏆 Выполнено: {completed}/{total}   ·   ⚔️ Активно: {active}",
        "",
    ]
    for quest in quest_log.get("quests", []):
        status = quest.get("status")
        marker = "✅" if status == "completed" else "🟡" if status == "active" else "▫️"
        lines.append(f"{marker} {quest.get('title', 'Без названия')}")
        if status == "active":
            objective = str(quest.get("objective") or "").strip()
            if objective:
                lines.append(f"   ↳ {objective}")
            progress = quest.get("progress") or {}
            if progress.get("total"):
                lines.append(f"   Прогресс: {int(progress.get('current', 0))}/{int(progress['total'])}")
    lines.extend(["", DIVIDER, "Сюжет необязателен · свободное исследование: /explore"])
    return "\n".join(lines)


def format_daily_reward(xp, credits):
    return "\n".join([
        "🎁 ЕЖЕДНЕВНЫЙ ДАР",
        DIVIDER,
        "Тьма отступает, оставляя тебе припасы.",
        "",
        f"✨ +{int(xp)} опыта",
        f"💰 +{int(credits)} кредитов",
        DIVIDER,
        "Возвращайся завтра за новым даром.",
    ])


def format_world_event(event_text):
    """Frame an exploration encounter as a scene with a clear decision prompt."""
    return "\n".join([
        "🧭 СОБЫТИЕ В ПУТИ",
        DIVIDER,
        str(event_text).strip(),
        "",
        "✦ Внимательно оцени ситуацию и выбери, как поступить.",
    ])


def format_world_discovery(reward):
    """Show discovered loot and progression rewards in one consistent block."""
    lines = [
        str(reward.get("container") or "ТАЙНИК").upper() + " ОБНАРУЖЕН",
        DIVIDER,
        str(reward.get("container") or "Ты исследовал местность и нашёл припасы."),
        str(reward.get("container_description") or ""),
        "",
        "🎁 НАХОДКА",
        f"✨ +{int(reward.get('xp', 0))} XP",
        f"💰 +{int(reward.get('credits', 0))} кредитов",
    ]
    tier = reward.get("loot_tier_label")
    if tier:
        lines.append(f"💠 Качество находки: {tier}")
    material = reward.get("material")
    if material:
        quantity = max(1, int(reward.get("material_quantity", 1)))
        suffix = f" ×{quantity}" if quantity > 1 else ""
        from inventory import ITEMS, rarity_text
        rarity = rarity_text(ITEMS.get(material, {}))
        lines.append(f"🧱 Материал: {MATERIAL_NAMES.get(material, material)}{suffix} · {rarity}")
    bonus_item = reward.get("bonus_item")
    if bonus_item:
        from inventory import ITEMS, rarity_text
        bonus_name = ITEMS.get(bonus_item, {}).get("name", bonus_item)
        bonus_quantity = max(1, int(reward.get("bonus_quantity", 1)))
        suffix = f" ×{bonus_quantity}" if bonus_quantity > 1 else ""
        rarity = rarity_text(ITEMS.get(bonus_item, {}))
        lines.append(f"🎲 Дополнительная добыча: {bonus_name}{suffix} · {rarity}")
    lines.extend([DIVIDER, "Исследование этой местности завершено."])
    return "\n".join(lines)


def format_world_event_result(choice_label, xp, credits, message=None,
                              hp_damage=0, material=None, material_quantity=0):
    """Present event consequences, including trap damage and recovered materials."""
    lines = ["✦ РЕШЕНИЕ ПРИНЯТО", DIVIDER]
    lines.append(str(message).strip() if message else f"Твой выбор: {str(choice_label).strip()}")
    if hp_damage:
        lines.append(f"❤️ Потеряно здоровья: {int(hp_damage)} HP")
    if xp or credits or material:
        lines.extend(["", "🎁 ПОЛУЧЕНО"])
        if xp:
            lines.append(f"✨ +{int(xp)} XP")
        if credits:
            lines.append(f"💰 {int(credits):+d} кредитов")
        if material:
            from inventory import ITEMS, rarity_text
            name = ITEMS.get(material, {}).get("name", material)
            rarity = rarity_text(ITEMS.get(material, {}))
            quantity = max(1, int(material_quantity or 1))
            lines.append(f"🧱 {name} ×{quantity} · {rarity}")
    elif not hp_damage:
        lines.append("Награда за этот выбор не предусмотрена.")
    lines.extend([DIVIDER, "Путь открыт. Впереди ждут новые события."])
    return "\n".join(lines)
