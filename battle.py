import random

from tower import TOWER
from inventory import ITEMS


def create_enemy(floor):
    """Return a normalized enemy record for the selected tower floor."""
    source = TOWER.get(floor, TOWER[max(TOWER.keys())])
    enemy = source.copy()
    enemy["floor_name"] = source.get("name", f"Этаж {floor}")
    enemy["name"] = source.get("enemy", source.get("name", "Неизвестный враг"))
    return enemy


def get_equipment_bonus(player):
    equipment = player["equipment"] if "equipment" in player.keys() else ""
    return sum(ITEMS.get(item, {}).get("damage", 0) for item in (equipment or "").split(","))


def get_equipment_armor_bonus(player):
    equipment = player["equipment"] if "equipment" in player.keys() else ""
    return sum(ITEMS.get(item, {}).get("armor", 0) for item in (equipment or "").split(","))


def player_attack(damage, bonus=0):
    return max(damage + bonus + random.randint(-5, 10), 1)


def enemy_attack(enemy_damage, armor):
    return max(enemy_damage - armor, 1)


def start_battle(player, floor):
    enemy = create_enemy(floor)
    return {
        "enemy": enemy,
        "player_hp": player["hp"],
        "enemy_hp": enemy["hp"],
        "log": [],
        "skill_cooldown": 0,
        "enemy_turns": 0,
    }


def battle_turn(player, state, action):
    if action not in {"attack", "defend", "potion", "skill"}:
        raise ValueError(f"Unsupported battle action: {action!r}")

    attack_bonus = get_equipment_bonus(player)
    armor_bonus = get_equipment_armor_bonus(player)
    effective_armor = player["armor"] + armor_bonus
    log = state["log"]

    if action == "skill":
        cooldown = int(state.get("skill_cooldown", 0))
        if cooldown > 0:
            raise ValueError(f"Skill is on cooldown for {cooldown} more turn(s)")
        hero = player["hero"] if "hero" in player.keys() else "cyborg"
        skill_names = {"cyborg": "Сокрушительный удар", "ninja": "Меткий выстрел", "psionic": "Импульс Бездны"}
        multiplier = {"cyborg": 1.7, "ninja": 1.4, "psionic": 1.35}.get(hero, 1.7)
        damage = max(1, int(player_attack(player["damage"], attack_bonus) * multiplier))
        if hero == "ninja" and random.random() < 0.25:
            damage *= 2
            log.append("🎯 Критический выстрел!")
        state["enemy_hp"] = max(0, state["enemy_hp"] - damage)
        log.append(f"✨ {skill_names.get(hero, skill_names['cyborg'])}: нанесено {damage} урона")
        if hero == "psionic":
            old_hp = state["player_hp"]
            state["player_hp"] = min(player["hp"], old_hp + 15)
            healed = state["player_hp"] - old_hp
            if healed:
                log.append(f"🔮 Импульс восстановил {healed} HP")
        state["skill_cooldown"] = 2

    elif action == "attack":
        damage = player_attack(player["damage"], attack_bonus)
        state["enemy_hp"] = max(0, state["enemy_hp"] - damage)
        log.append(f"⚔️ Ты нанёс {damage} урона")

    elif action == "defend":
        damage = max(enemy_attack(state["enemy"]["damage"], effective_armor) // 2, 1)
        state["player_hp"] = max(0, state["player_hp"] - damage)
        log.append(f"🛡 Защита! Получено {damage} урона")

    elif action == "potion":
        max_hp = player["hp"]
        old_hp = state["player_hp"]
        state["player_hp"] = min(max_hp, old_hp + 30)
        log.append(f"💊 Восстановлено {state['player_hp'] - old_hp} HP")

    if state["enemy_hp"] > 0:
        state["enemy_turns"] = int(state.get("enemy_turns", 0)) + 1
        enemy = state["enemy"]
        is_boss_special = bool(enemy.get("boss")) and state["enemy_turns"] % 3 == 0
        if is_boss_special:
            raw_damage = int(enemy["damage"] * float(enemy.get("special_multiplier", 1.5)))
            damage = max(raw_damage - effective_armor, 1)
            log.append(f"💥 БОСС: {enemy.get('special', 'Особая атака')}!")
        else:
            damage = enemy_attack(enemy["damage"], effective_armor)
        if action == "defend":
            damage = max(damage // 2, 1)
            log.append(f"🛡 Защита! Получено {damage} урона")
        else:
            log.append(f"🤖 Враг нанёс {damage} урона")
        state["player_hp"] = max(0, state["player_hp"] - damage)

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
