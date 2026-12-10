TOWER = {
    1: {"name": "Граница забытых земель", "enemy": "🧟 Умертвие", "hp": 100, "damage": 12, "reward": 200},
    2: {"name": "Тропа висельников", "enemy": "🐺 Волчье отродье", "hp": 150, "damage": 16, "reward": 300,
        "trait": "frenzy", "frenzy_every": 3, "frenzy_bonus": 8, "trait_label": "Ярость стаи"},
    3: {"name": "Склеп без имён", "enemy": "💀 Костяной рыцарь", "hp": 210, "damage": 20, "reward": 450,
        "boss": True, "special": "Костяной шквал", "special_multiplier": 1.6},
    4: {"name": "Затопленная крипта", "enemy": "🪦 Болотный страж", "hp": 280, "damage": 24, "reward": 600,
        "trait": "armor", "enemy_armor": 8, "trait_label": "Каменная броня"},
    5: {"name": "Чёрный алтарь", "enemy": "🕯 Жрец пепла", "hp": 360, "damage": 28, "reward": 800,
        "boss": True, "special": "Пепельное проклятие", "special_multiplier": 1.6,
        "trait": "curse", "healing_reduction": 0.5, "trait_label": "Проклятие исцеления"},
    6: {"name": "Разлом Бездны", "enemy": "🌫 Порождение тумана", "hp": 450, "damage": 32, "reward": 1000,
        "trait": "evasion", "evasion_chance": 0.2, "trait_label": "Туманное уклонение"},
    7: {"name": "Проклятый бастион", "enemy": "☠️ Палач короны", "hp": 550, "damage": 36, "reward": 1250,
        "boss": True, "special": "Казнь короны", "special_multiplier": 1.7,
        "trait": "phase", "phase_threshold": 0.5, "phase_damage_bonus": 12, "trait_label": "Вторая фаза"},
    8: {"name": "Зал скорби", "enemy": "👻 Страж душ", "hp": 640, "damage": 40, "reward": 1500,
        "trait": "drain", "drain_ratio": 0.2, "trait_label": "Похищение жизненной силы"},
    9: {"name": "Врата Бездны", "enemy": "🐉 Древний дракон", "hp": 720, "damage": 44, "reward": 1800,
        "boss": True, "special": "Пламя Бездны", "special_multiplier": 1.7,
        "trait": "burn", "burn_damage": 8, "trait_label": "Пепельное пламя"},
    10: {"name": "Сердце Бездны", "enemy": "👑 Король праха", "hp": 850, "damage": 48, "reward": 2500,
         "boss": True, "special": "Приговор праха", "special_multiplier": 1.6,
         "trait": "phase", "phase_threshold": 0.25, "phase_damage_bonus": 4, "trait_label": "Королевская ярость"}
}

MAX_FLOOR = max(TOWER)
