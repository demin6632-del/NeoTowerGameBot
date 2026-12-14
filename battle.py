import random

from tower import TOWER
from inventory import ITEMS
from database import get_story_progress
from crafting_service import equipment_upgrade_levels, gear_stat_modifiers, durability_for_item
from gear_sets import active_set_bonus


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


def get_equipment_bonus(player, upgrade_levels=None, progress_flags=None):
    equipment = player["equipment"] if "equipment" in player.keys() else ""
    flags = progress_flags if progress_flags is not None else _player_progress_flags(player)
    levels = upgrade_levels if upgrade_levels is not None else equipment_upgrade_levels(flags)
    modifiers = gear_stat_modifiers(flags)
    base = sum(
        ITEMS.get(item, {}).get("damage", 0)
        + (levels.get(item, 0) * 3 if ITEMS.get(item, {}).get("damage") else 0)
        + modifiers.get(item, {}).get("damage", 0)
        for item in (equipment or "").split(",")
        if item in ITEMS and durability_for_item(item, flags)["current"] > 0
    )
    return base + active_set_bonus(equipment, flags)["damage"]


def get_equipment_armor_bonus(player, upgrade_levels=None, progress_flags=None):
    equipment = player["equipment"] if "equipment" in player.keys() else ""
    flags = progress_flags if progress_flags is not None else _player_progress_flags(player)
    levels = upgrade_levels if upgrade_levels is not None else equipment_upgrade_levels(flags)
    modifiers = gear_stat_modifiers(flags)
    base = sum(
        ITEMS.get(item, {}).get("armor", 0)
        + (levels.get(item, 0) * 3 if ITEMS.get(item, {}).get("armor") else 0)
        + modifiers.get(item, {}).get("armor", 0)
        for item in (equipment or "").split(",")
        if item in ITEMS and durability_for_item(item, flags)["current"] > 0
    )
    return base + active_set_bonus(equipment, flags)["armor"]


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
    if enemy.get("boss_shield"):
        dealt = max(1, int(dealt * 0.65))
        enemy["boss_shield"] = False
        log.append("🛡 Каменный панцирь поглощает часть урона.")
    state["enemy_hp"] = max(0, state["enemy_hp"] - dealt)
    return dealt


def battle_turn(player, state, action):
    if action not in {"attack", "defend", "potion", "skill"}:
        raise ValueError(f"Unsupported battle action: {action!r}")

    progress_flags = _player_progress_flags(player)
    upgrade_levels = _equipment_upgrade_flags(player, progress_flags)
    attack_bonus = get_equipment_bonus(player, upgrade_levels, progress_flags) + max(0, int(state.get("tower_attack_bonus", 0)))
    armor_bonus = get_equipment_armor_bonus(player, upgrade_levels, progress_flags)
    effective_armor = player["armor"] + armor_bonus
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
        damage = max(1, int(player_attack(player["damage"], attack_bonus) * multiplier * skill_damage_multiplier))
        if hero == "ninja" and random.random() < skill_crit_chance:
            damage *= 2
            log.append("🎯 Критический выстрел!")
        dealt = _deal_damage_to_enemy(state, damage, log)
        if dealt:
            log.append(f"✨ {skill_names.get(hero, skill_names['cyborg'])}: нанесено {dealt} урона")
        if hero == "psionic":
            old_hp = state["player_hp"]
            state["player_hp"] = min(player["hp"], old_hp + skill_healing)
            healed = state["player_hp"] - old_hp
            if healed:
                log.append(f"🔮 Импульс восстановил {healed} HP")
        state["skill_cooldown"] = 2

    elif action == "attack":
        damage = player_attack(player["damage"], attack_bonus)
        dealt = _deal_damage_to_enemy(state, damage, log)
        if dealt:
            log.append(f"⚔️ Ты нанёс {dealt} урона")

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

        # New Tower bosses have three persistent phases. Legacy phase-trait
        # encounters keep their original one-transition behavior.
        thresholds = enemy.get("phase_thresholds")
        if enemy.get("boss") and isinstance(thresholds, list):
            phase = max(1, min(3, int(state.get("boss_phase", 1))))
            next_phase = phase + 1
            if next_phase <= 3 and state["enemy_hp"] <= int(enemy["hp"] * float(thresholds[next_phase - 2])):
                state["boss_phase"] = next_phase
                damage_bonuses = enemy.get("phase_damage_bonuses", [0, 0])
                armor_bonuses = enemy.get("phase_armor_bonuses", [0, 0])
                enemy["damage"] += int(damage_bonuses[next_phase - 2])
                enemy["enemy_armor"] = int(enemy.get("enemy_armor", 0)) + int(armor_bonuses[next_phase - 2])
                labels = enemy.get("boss_phase_labels", [])
                label = labels[next_phase - 2] if len(labels) >= next_phase - 1 else f"Фаза {next_phase}"
                log.append(f"🔥 {enemy['name']} переходит в фазу {next_phase}: {label}!")
            state["enemy_phase_two"] = int(state.get("boss_phase", 1)) >= 2
        elif enemy.get("trait") == "phase" and not state.get("enemy_phase_two", False):
            threshold = float(enemy.get("phase_threshold", 0.5))
            if state["enemy_hp"] <= int(enemy["hp"] * threshold):
                state["enemy_phase_two"] = True
                enemy["damage"] += int(enemy.get("phase_damage_bonus", 0))
                enemy["enemy_armor"] = int(enemy.get("enemy_armor", 0)) + int(enemy.get("phase_armor_bonus", 0))
                phase_label = enemy.get("phase_label", enemy.get("trait_label", "ярость"))
                log.append(f"🔥 {enemy['name']} переходит во вторую фазу: {phase_label}!")

        is_boss_special = bool(enemy.get("boss")) and state["enemy_turns"] % 3 == 0
        ability = enemy.get("boss_ability", "")
        armor_pierce = int(enemy.get("phase_armor_pierce", 0)) if state.get("enemy_phase_two") else 0
        if is_boss_special and ability == "pierce":
            armor_pierce = max(armor_pierce, int(effective_armor * 0.5))
        armor_to_apply = max(0, effective_armor - armor_pierce)
        if is_boss_special:
            phase_multiplier = 1.0 + max(0, int(state.get("boss_phase", 1)) - 1) * 0.12
            raw_damage = int(enemy["damage"] * float(enemy.get("special_multiplier", 1.5)) * phase_multiplier)
            if ability in {"crushing", "cataclysm"}:
                raw_damage = int(raw_damage * (1.35 if ability == "crushing" else 1.55))
            elif ability == "summon":
                raw_damage = int(raw_damage * 1.2)
            elif ability == "frenzy" and int(state.get("boss_phase", 1)) >= 3:
                raw_damage = int(raw_damage * 1.35)
            damage = max(raw_damage - armor_to_apply, 1)
            special_name = enemy.get("boss_special_name") or enemy.get("special", "Особая атака")
            log.append(f"💥 БОСС: {special_name}!")
            if ability == "shield":
                enemy["boss_shield"] = True
                enemy["enemy_armor"] = int(enemy.get("enemy_armor", 0)) + max(3, int(enemy.get("hp", 1) * 0.015))
                log.append("🛡 Каменный панцирь: следующая атака по боссу будет ослаблена.")
            elif ability == "evasion":
                enemy["evasion_chance"] = max(float(enemy.get("evasion_chance", 0)), 0.35)
                enemy["trait"] = "evasion"
                log.append("🌫 Босс растворяется в тумане и готовится уклониться.")
            elif ability == "curse":
                enemy["trait"] = "curse"
                enemy["healing_reduction"] = max(float(enemy.get("healing_reduction", 0)), 0.75)
                log.append("🕯 Проклятие ослабляет следующее лечение героя.")
            elif ability == "drain":
                restored = min(int(enemy["hp"]) - int(state["enemy_hp"]), max(1, int(damage * 0.2)))
                state["enemy_hp"] += restored
                if restored:
                    log.append(f"👻 Босс поглощает жизненную силу и восстанавливает {restored} HP.")
            elif ability == "burn":
                state["boss_burn_pending"] = max(int(state.get("boss_burn_pending", 0)), max(3, int(enemy["damage"] * 0.12)))
                log.append("🔥 Пламя Бездны оставляет ожог, который обжигает героя сразу после удара.")
            elif ability == "cataclysm":
                state["boss_cataclysm_pending"] = max(4, int(enemy["damage"] * 0.2))
                log.append("☄️ Катаклизм усиливает удар дополнительной волной разрушения.")
        else:
            damage = enemy_attack(enemy["damage"], armor_to_apply)
            if enemy.get("boss") and state["enemy_turns"] % 3 == 2:
                warning = enemy.get("boss_special_name") or enemy.get("special", "особая атака")
                log.append(f"⚠️ Босс готовит приём «{warning}»! Следующий удар будет усилен.")

        if enemy.get("trait") == "frenzy":
            every = max(1, int(enemy.get("frenzy_every", 3)))
            if state["enemy_turns"] % every == 0:
                damage += int(enemy.get("frenzy_bonus", 0))
                log.append(f"🐺 {enemy.get('trait_label', 'Ярость')} усиливает удар!")

        if action == "defend":
            damage = max(damage // 2, 1)
            log.append(f"🛡 Защита! Получено {damage} урона")
        elif action == "skill" and skill_guard_ratio > 0:
            damage = max(int(damage * (1 - skill_guard_ratio)), 1)
            log.append(f"🛡 Специализация смягчает ответный удар на {int(skill_guard_ratio * 100)}%. Получено {damage} урона")
        else:
            log.append(f"🤖 Враг нанёс {damage} урона")
        set_effects = active_set_bonus(
            player["equipment"] if "equipment" in player.keys() else "",
            progress_flags,
        )
        reduction = float(set_effects.get("first_hit_reduction", 0))
        if reduction > 0 and not state.get("tower_regalia_guard_used"):
            prevented = int(damage * reduction)
            if prevented > 0:
                damage = max(1, damage - prevented)
                state["tower_regalia_guard_used"] = True
                log.append(f"🏅 Эгида пяти регалий поглощает {prevented} урона!")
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
        pending_burn = max(0, int(state.pop("boss_burn_pending", 0)))
        if pending_burn and state["player_hp"] > 0:
            state["player_hp"] = max(0, state["player_hp"] - pending_burn)
            log.append(f"🔥 Ожог босса наносит ещё {pending_burn} урона.")
        pending_cataclysm = max(0, int(state.pop("boss_cataclysm_pending", 0)))
        if pending_cataclysm and state["player_hp"] > 0:
            state["player_hp"] = max(0, state["player_hp"] - pending_cataclysm)
            log.append(f"☄️ Заряженный катаклизм обрушивается ещё на {pending_cataclysm} урона!")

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
