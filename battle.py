import random

from tower import TOWER
from inventory import ITEMS
from database import get_story_progress
from crafting_service import equipment_upgrade_levels


def create_enemy(floor):
    """Return a normalized enemy record for the selected tower floor."""
    source = TOWER.get(floor, TOWER[max(TOWER.keys())])
    enemy = source.copy()
    enemy["floor_name"] = source.get("name", f"Этаж {floor}")
    enemy["name"] = source.get("enemy", source.get("name", "Неизвестный враг"))
    return enemy


def _player_progress_flags(player):
    try:
        user_id = player["id"]
    except (KeyError, IndexError, TypeError):
        return set()
    if not user_id:
        return set()
    return set(get_story_progress(user_id).get("flags", []))


def _equipment_upgrade_flags(player, progress_flags=None):
    if progress_flags is None:
        progress_flags = _player_progress_flags(player)
    return equipment_upgrade_levels(progress_flags)


def get_equipment_bonus(player, upgrade_levels=None):
    equipment = player["equipment"] if "equipment" in player.keys() else ""
    levels = upgrade_levels if upgrade_levels is not None else _equipment_upgrade_flags(player)
    return sum(
        ITEMS.get(item, {}).get("damage", 0) + (levels.get(item, 0) * 3 if ITEMS.get(item, {}).get("damage") else 0)
        for item in (equipment or "").split(",") if item in ITEMS
    )


def get_equipment_armor_bonus(player, upgrade_levels=None):
    equipment = player["equipment"] if "equipment" in player.keys() else ""
    levels = upgrade_levels if upgrade_levels is not None else _equipment_upgrade_flags(player)
    return sum(
        ITEMS.get(item, {}).get("armor", 0) + (levels.get(item, 0) * 3 if ITEMS.get(item, {}).get("armor") else 0)
        for item in (equipment or "").split(",") if item in ITEMS
    )


def get_equipment_effects(player):
    """Aggregate unique secondary effects from all equipped items."""
    equipment = player["equipment"] if "equipment" in player.keys() else ""
    effects = {"crit_chance": 0.0, "lifesteal": 0.0, "dodge_chance": 0.0}
    for item_id in (equipment or "").split(","):
        item = ITEMS.get(item_id)
        if not item:
            continue
        for key in effects:
            effects[key] += float(item.get(key, 0) or 0)
    # Soft caps prevent stacking from making combat deterministic.
    effects["crit_chance"] = min(effects["crit_chance"], 0.50)
    effects["lifesteal"] = min(effects["lifesteal"], 0.25)
    effects["dodge_chance"] = min(effects["dodge_chance"], 0.25)
    return effects


def player_attack(damage, bonus=0):
    return max(damage + bonus + random.randint(-5, 10), 1)


def enemy_attack(enemy_damage, armor):
    return max(enemy_damage - armor, 1)


def start_battle(player, floor):
    enemy = create_enemy(floor)
    return {
        "enemy": enemy,
        "player_hp": max(1, min(int(player["current_hp"] if "current_hp" in player.keys() else player["hp"]), int(player["hp"]))),
        "enemy_hp": enemy["hp"],
        "log": [],
        "skill_cooldown": 0,
        "enemy_turns": 0,
        "enemy_phase_two": False,
    }


def _deal_damage_to_enemy(state, damage, log):
    enemy = state["enemy"]
    if enemy.get("trait") == "evasion" and random.random() < float(enemy.get("evasion_chance", 0)):
        log.append(f"🌫 {enemy['name']} растворяется в тумане и уклоняется от удара!")
        return 0
    mitigation = int(enemy.get("enemy_armor", 0))
    dealt = max(int(damage) - mitigation, 1)
    state["enemy_hp"] = max(0, state["enemy_hp"] - dealt)
    return dealt


def _try_void_reaper_ability(player, state, dealt, log):
    """18% chance for the legendary Void Reaper to trigger Soul Devour."""
    equipment = player["equipment"] if "equipment" in player.keys() else ""
    if "void_reaper" not in (equipment or "").split(",") or dealt <= 0:
        return
    if random.random() >= 0.18:
        return
    bonus_damage = max(1, int(dealt * 0.35))
    actual_bonus = min(bonus_damage, int(state["enemy_hp"]))
    state["enemy_hp"] = max(0, state["enemy_hp"] - actual_bonus)
    healing = max(1, int(actual_bonus * 0.25))
    old_hp = int(state["player_hp"])
    state["player_hp"] = min(int(player["hp"]), old_hp + healing)
    restored = state["player_hp"] - old_hp
    log.append(f"🌌 ЖНЕЦ ПУСТОТЫ — ПОЖИРАТЕЛЬ ДУШ: +{actual_bonus} магического урона!")
    if restored:
        log.append(f"🩸 Пустота возвращает {restored} HP.")


def battle_turn(player, state, action):
    if action not in {"attack", "defend", "potion", "skill"}:
        raise ValueError(f"Unsupported battle action: {action!r}")

    progress_flags = _player_progress_flags(player)
    upgrade_levels = _equipment_upgrade_flags(player, progress_flags)
    attack_bonus = get_equipment_bonus(player, upgrade_levels)
    armor_bonus = get_equipment_armor_bonus(player, upgrade_levels)
    curse_until = max((int(flag.rsplit("_", 1)[-1]) for flag in progress_flags if flag.startswith("world_curse_until_") and flag.rsplit("_", 1)[-1].isdigit()), default=0)
    cursed = curse_until > __import__("time").time()
    effective_armor = int((player["armor"] + armor_bonus) * (0.85 if cursed else 1.0))
    equipment_effects = get_equipment_effects(player)
    log = state["log"]
    enemy = state["enemy"]

    # Specializations modify the existing class ability rather than adding a
    # second action system. Their markers are persisted with story progress.
    skill_damage_multiplier = 1.0
    skill_crit_chance = 0.25
    skill_healing = 15
    skill_guard_ratio = 0.0
    hero = player["hero"] if "hero" in player.keys() else "cyborg"
    if hero == "cyborg":
        if "specialization:juggernaut" in progress_flags:
            skill_damage_multiplier += 0.25
        if "skill:knight_annihilation" in progress_flags:
            skill_damage_multiplier += 0.15
        if "specialization:vanguard" in progress_flags:
            skill_guard_ratio = 0.25
        if "skill:knight_last_stand" in progress_flags:
            skill_guard_ratio = 0.40
    elif hero == "ninja":
        if "specialization:executioner" in progress_flags:
            skill_damage_multiplier += 0.30
        if "skill:assassin_final_cut" in progress_flags:
            skill_damage_multiplier += 0.15
        if "specialization:phantom" in progress_flags:
            skill_crit_chance = 0.40
        if "skill:assassin_afterimage" in progress_flags:
            skill_crit_chance = 0.50
    elif hero == "psionic":
        if "specialization:arcanist" in progress_flags:
            skill_damage_multiplier += 0.25
        if "skill:mage_cataclysm" in progress_flags:
            skill_damage_multiplier += 0.15
        if "specialization:warden" in progress_flags:
            skill_healing = 25
            skill_guard_ratio = 0.25
        if "skill:mage_aegis" in progress_flags:
            skill_healing = 35
            skill_guard_ratio = 0.40

    if action == "skill":
        cooldown = int(state.get("skill_cooldown", 0))
        if cooldown > 0:
            raise ValueError(f"Skill is on cooldown for {cooldown} more turn(s)")
        skill_names = {"cyborg": "Сокрушительный удар", "ninja": "Меткий выстрел", "psionic": "Импульс Бездны"}
        multiplier = {"cyborg": 1.7, "ninja": 1.4, "psionic": 1.35}.get(hero, 1.7)
        damage = max(1, int(player_attack(player["damage"], attack_bonus) * (0.85 if cursed else 1.0) * multiplier * skill_damage_multiplier))
        if hero == "ninja" and random.random() < skill_crit_chance:
            damage *= 2
            log.append("🎯 Критический выстрел!")
        if random.random() < equipment_effects["crit_chance"]:
            damage *= 2
            log.append("💥 Эффект экипировки: критический удар!")
        dealt = _deal_damage_to_enemy(state, damage, log)
        if dealt:
            log.append(f"✨ {skill_names.get(hero, skill_names['cyborg'])}: нанесено {dealt} урона")
            healing = int(dealt * equipment_effects["lifesteal"])
            if healing:
                state["player_hp"] = min(player["hp"], state["player_hp"] + healing)
                log.append(f"🩸 Экипировка поглощает жизнь: +{healing} HP")
            _try_void_reaper_ability(player, state, dealt, log)
        if hero == "psionic":
            old_hp = state["player_hp"]
            state["player_hp"] = min(player["hp"], old_hp + skill_healing)
            healed = state["player_hp"] - old_hp
            if healed:
                log.append(f"🔮 Импульс восстановил {healed} HP")
        state["skill_cooldown"] = 2

    elif action == "attack":
        damage = int(player_attack(player["damage"], attack_bonus) * (0.85 if cursed else 1.0))
        if random.random() < equipment_effects["crit_chance"]:
            damage *= 2
            log.append("💥 Эффект экипировки: критический удар!")
        dealt = _deal_damage_to_enemy(state, damage, log)
        if dealt:
            log.append(f"⚔️ Ты нанёс {dealt} урона")
            healing = int(dealt * equipment_effects["lifesteal"])
            if healing:
                state["player_hp"] = min(player["hp"], state["player_hp"] + healing)
                log.append(f"🩸 Экипировка поглощает жизнь: +{healing} HP")
            _try_void_reaper_ability(player, state, dealt, log)

    # Defending is resolved during enemy retaliation below, so it consumes
    # one enemy turn and applies the reduced damage exactly once.

    elif action == "potion":
        max_hp = player["hp"]
        old_hp = state["player_hp"]
        healing = 30
        if enemy.get("trait") == "curse":
            healing = max(1, int(healing * (1 - float(enemy.get("healing_reduction", 0.5)))))
            log.append("🕯 Проклятие жреца ослабляет лечебное зелье.")
        state["player_hp"] = min(max_hp, old_hp + healing)
        log.append(f"💊 Восстановлено {state['player_hp'] - old_hp} HP")

    if state["enemy_hp"] > 0:
        state["enemy_turns"] = int(state.get("enemy_turns", 0)) + 1

        # Bosses with a phase trait become more dangerous once their health
        # crosses the configured threshold. The flag is persisted in battle state.
        if enemy.get("trait") == "phase" and not state.get("enemy_phase_two", False):
            threshold = float(enemy.get("phase_threshold", 0.5))
            if state["enemy_hp"] <= int(enemy["hp"] * threshold):
                state["enemy_phase_two"] = True
                enemy["damage"] += int(enemy.get("phase_damage_bonus", 0))
                enemy["enemy_armor"] = int(enemy.get("enemy_armor", 0)) + int(enemy.get("phase_armor_bonus", 0))
                phase_label = enemy.get("phase_label", enemy.get("trait_label", "ярость"))
                log.append(f"🔥 {enemy['name']} переходит во вторую фазу: {phase_label}!")

        is_boss_special = bool(enemy.get("boss")) and state["enemy_turns"] % 3 == 0
        armor_pierce = int(enemy.get("phase_armor_pierce", 0)) if state.get("enemy_phase_two") else 0
        armor_to_apply = max(0, effective_armor - armor_pierce)
        if random.random() < equipment_effects["dodge_chance"]:
            log.append("💨 Эффект экипировки: ты уклоняешься от атаки!")
            damage = 0
        elif is_boss_special:
            phase_multiplier = float(enemy.get("phase_special_multiplier", 1.0)) if state.get("enemy_phase_two") else 1.0
            raw_damage = int(enemy["damage"] * float(enemy.get("special_multiplier", 1.5)) * phase_multiplier)
            damage = max(raw_damage - armor_to_apply, 1)
            log.append(f"💥 БОСС: {enemy.get('special', 'Особая атака')}!")
        else:
            damage = enemy_attack(enemy["damage"], armor_to_apply)

        if damage > 0 and enemy.get("trait") == "frenzy":
            every = max(1, int(enemy.get("frenzy_every", 3)))
            if state["enemy_turns"] % every == 0:
                damage += int(enemy.get("frenzy_bonus", 0))
                log.append(f"🐺 {enemy.get('trait_label', 'Ярость')} усиливает удар!")

        if damage > 0 and action == "defend":
            damage = max(damage // 2, 1)
            log.append(f"🛡 Защита! Получено {damage} урона")
        elif damage > 0 and action == "skill" and skill_guard_ratio > 0:
            damage = max(int(damage * (1 - skill_guard_ratio)), 1)
            log.append(f"🛡 Специализация смягчает ответный удар на {int(skill_guard_ratio * 100)}%. Получено {damage} урона")
        elif damage > 0:
            log.append(f"🤖 Враг нанёс {damage} урона")
        state["player_hp"] = max(0, state["player_hp"] - damage)

        if enemy.get("trait") == "drain" and damage > 0:
            drained = max(1, int(damage * float(enemy.get("drain_ratio", 0.2))))
            old_enemy_hp = state["enemy_hp"]
            state["enemy_hp"] = min(int(enemy["hp"]), state["enemy_hp"] + drained)
            restored = state["enemy_hp"] - old_enemy_hp
            if restored:
                log.append(f"👻 {enemy.get('trait_label', 'Враг')} восстанавливает {restored} HP.")

        phase_effect = enemy.get("phase_effect") if state.get("enemy_phase_two") else None
        if phase_effect == "drain" and damage > 0:
            drained = max(1, int(damage * float(enemy.get("phase_drain_ratio", 0.15))))
            old_enemy_hp = state["enemy_hp"]
            state["enemy_hp"] = min(int(enemy["hp"]), state["enemy_hp"] + drained)
            restored = state["enemy_hp"] - old_enemy_hp
            if restored:
                log.append(f"🌿 Корни босса вытягивают жизненную силу: восстановлено {restored} HP.")
        elif phase_effect == "burn" and state["player_hp"] > 0:
            burn = max(0, int(enemy.get("phase_burn_damage", 0)))
            if burn:
                state["player_hp"] = max(0, state["player_hp"] - burn)
                log.append(f"☀️ Перегретое ядро обжигает ещё на {burn} урона.")
        elif phase_effect == "frenzy" and state["enemy_turns"] % max(1, int(enemy.get("phase_frenzy_every", 2))) == 0:
            extra = max(0, int(enemy.get("phase_frenzy_bonus", 0)))
            if extra:
                state["player_hp"] = max(0, state["player_hp"] - extra)
                log.append(f"❄️ Ледяная ярость наносит ещё {extra} урона.")

        if enemy.get("trait") == "burn" and state["player_hp"] > 0:
            burn = int(enemy.get("burn_damage", 0))
            if burn > 0:
                state["player_hp"] = max(0, state["player_hp"] - burn)
                log.append(f"🔥 Пламя Бездны обжигает ещё на {burn} урона!")

    if action != "skill" and int(state.get("skill_cooldown", 0)) > 0:
        state["skill_cooldown"] -= 1

    return state


def fight(player, floor):
    state = start_battle(player, floor)

    while state["player_hp"] > 0 and state["enemy_hp"] > 0:
        action = "skill" if int(state.get("skill_cooldown", 0)) == 0 else "attack"
        state = battle_turn(player, state, action)

    return {
        "win": state["player_hp"] > 0,
        "hp": state["player_hp"],
        "reward": state["enemy"].get("reward", 0) if state["player_hp"] > 0 else 0,
        "log": state["log"]
    }
