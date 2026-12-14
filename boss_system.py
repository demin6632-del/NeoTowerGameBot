"""Tower boss archetypes, phase progression and floor-specific trophies."""

BOSS_PROFILES = {
    1: {"name": "Пожиратель праха", "ability": "crushing", "special": "Разламывающий удар",
        "phase2": "Тяжёлая поступь", "phase3": "Последний натиск", "loot": "trophy_ash_maw"},
    2: {"name": "Вожак стаи", "ability": "frenzy", "special": "Кровавый бросок",
        "phase2": "Кровавый след", "phase3": "Загнанная ярость", "loot": "trophy_packleader"},
    3: {"name": "Костяной король", "ability": "summon", "special": "Призыв костяных стражей",
        "phase2": "Некромантия", "phase3": "Костяной апокалипсис", "loot": "trophy_bone_king"},
    4: {"name": "Глубинный голем", "ability": "shield", "special": "Каменный панцирь",
        "phase2": "Живой гранит", "phase3": "Непробиваемая оболочка", "loot": "trophy_golem_heart"},
    5: {"name": "Жрец пепла", "ability": "curse", "special": "Печать угасания",
        "phase2": "Проклятие пепла", "phase3": "Чёрное причастие", "loot": "trophy_ash_priest"},
    6: {"name": "Туманный ужас", "ability": "evasion", "special": "Исчезновение в тумане",
        "phase2": "Бесплотность", "phase3": "Туманная бездна", "loot": "trophy_mist_horror"},
    7: {"name": "Палач короны", "ability": "pierce", "special": "Казнь короны",
        "phase2": "Раскол брони", "phase3": "Приговор палача", "loot": "trophy_executioner"},
    8: {"name": "Страж душ", "ability": "drain", "special": "Похищение жизненной силы",
        "phase2": "Голод душ", "phase3": "Пожирание сущности", "loot": "trophy_soul_guard"},
    9: {"name": "Древний дракон", "ability": "burn", "special": "Пламя Бездны",
        "phase2": "Раскалённая чешуя", "phase3": "Сердце дракона", "loot": "trophy_ancient_dragon"},
    10: {"name": "Король праха", "ability": "cataclysm", "special": "Приговор праха",
         "phase2": "Тронная ярость", "phase3": "Конец эпохи", "loot": "trophy_dust_king"},
}

def apply_boss_profile(enemy, floor):
    """Attach a floor-specific identity and mechanics without replacing base stats."""
    profile = BOSS_PROFILES.get(max(1, min(int(floor), 10)), BOSS_PROFILES[10])
    enemy["boss"] = True
    enemy["boss_floor"] = int(floor)
    enemy["boss_ability"] = profile["ability"]
    enemy["boss_special_name"] = profile["special"]
    enemy["boss_phase_labels"] = [profile["phase2"], profile["phase3"]]
    enemy["boss_loot"] = profile["loot"]
    enemy["phase_thresholds"] = [0.70, 0.35]
    enemy["phase_damage_bonuses"] = [max(2, int(enemy.get("damage", 10) * 0.12)),
                                     max(3, int(enemy.get("damage", 10) * 0.18))]
    enemy["phase_armor_bonuses"] = [1, 2]
    return enemy

def boss_loot_for_floor(floor):
    """Return the guaranteed unique trophy material for a Tower boss."""
    profile = BOSS_PROFILES.get(max(1, min(int(floor), 10)), BOSS_PROFILES[10])
    return profile["loot"]


BOSS_RECIPE_UNLOCKS = {
    1: "recipe_unlocked:ash_maw_helm",
    3: "recipe_unlocked:bone_king_robe",
    4: "recipe_unlocked:golemheart_shield",
    6: "recipe_unlocked:mistwalker_boots",
    9: "recipe_unlocked:dragonheart_ring",
}


def boss_recipe_unlocks_for_floor(floor):
    """Return forge unlocks earned by defeating the matching named boss."""
    flag = BOSS_RECIPE_UNLOCKS.get(int(floor))
    return [flag] if flag else []
