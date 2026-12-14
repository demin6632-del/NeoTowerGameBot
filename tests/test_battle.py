import unittest
from unittest.mock import patch

from battle import battle_turn, start_battle


def player_record(hp=100, damage=20, armor=0, equipment=""):
    return {
        "hp": hp,
        "damage": damage,
        "armor": armor,
        "equipment": equipment,
        "hero": "cyborg",
    }


class BattleTurnTests(unittest.TestCase):
    def test_attack_damages_enemy_and_enemy_retaliates(self):
        player = player_record()
        state = start_battle(player, 1)
        with patch("battle.player_attack", return_value=20), patch("battle.enemy_attack", return_value=5):
            result = battle_turn(player, state, "attack")
        self.assertEqual(result["enemy_hp"], 80)
        self.assertEqual(result["player_hp"], 95)
        self.assertTrue(any("20 урона" in line for line in result["log"]))

    def test_defend_reduces_incoming_damage_and_does_not_attack(self):
        player = player_record()
        state = start_battle(player, 1)
        original_enemy_hp = state["enemy_hp"]
        with patch("battle.enemy_attack", return_value=9):
            result = battle_turn(player, state, "defend")
        self.assertEqual(result["player_hp"], 96)
        self.assertEqual(result["enemy_hp"], original_enemy_hp)
        self.assertEqual(len(result["log"]), 1)
        self.assertTrue(any("Получено 4 урона" in line for line in result["log"]))

    def test_potion_heals_up_to_max_then_enemy_retaliates(self):
        player = player_record(hp=100)
        state = start_battle(player, 1)
        state["player_hp"] = 60
        with patch("battle.enemy_attack", return_value=5):
            result = battle_turn(player, state, "potion")
        self.assertEqual(result["player_hp"], 85)
        self.assertTrue(any("Восстановлено 30 HP" in line for line in result["log"]))

    def test_unsupported_action_is_rejected(self):
        player = player_record()
        state = start_battle(player, 1)
        with self.assertRaises(ValueError):
            battle_turn(player, state, "dance")

    def test_skill_damage_and_cooldown(self):
        player = player_record()
        state = start_battle(player, 1)
        with patch("battle.player_attack", return_value=20), patch("battle.enemy_attack", return_value=5):
            battle_turn(player, state, "skill")
        self.assertEqual(state["enemy_hp"], 66)
        self.assertEqual(state["skill_cooldown"], 2)
        with self.assertRaises(ValueError):
            battle_turn(player, state, "skill")
        with patch("battle.enemy_attack", return_value=5):
            battle_turn(player, state, "attack")
            battle_turn(player, state, "attack")
        self.assertEqual(state["skill_cooldown"], 0)

    def test_psionic_skill_heals(self):
        player = player_record()
        player["hero"] = "psionic"
        state = start_battle(player, 1)
        state["player_hp"] = 50
        with patch("battle.player_attack", return_value=20), patch("battle.enemy_attack", return_value=5):
            battle_turn(player, state, "skill")
        self.assertEqual(state["player_hp"], 60)

    def test_ninja_skill_can_critically_hit(self):
        player = player_record()
        player["hero"] = "ninja"
        state = start_battle(player, 1)
        with patch("battle.player_attack", return_value=20), patch(
            "battle.enemy_attack", return_value=5
        ), patch("battle.random.random", return_value=0.01):
            battle_turn(player, state, "skill")
        self.assertEqual(state["enemy_hp"], 44)
        self.assertTrue(any("Критический выстрел" in line for line in state["log"]))

    def test_skill_damage_is_class_specific(self):
        expected = {"cyborg": 66, "ninja": 72, "psionic": 73}
        for hero, enemy_hp in expected.items():
            with self.subTest(hero=hero):
                player = player_record()
                player["hero"] = hero
                state = start_battle(player, 1)
                with patch("battle.player_attack", return_value=20), patch(
                    "battle.enemy_attack", return_value=5
                ), patch("battle.random.random", return_value=0.99):
                    battle_turn(player, state, "skill")
                self.assertEqual(state["enemy_hp"], enemy_hp)


    def test_juggernaut_specialization_increases_active_skill_damage(self):
        player = player_record()
        player["id"] = 101
        state = start_battle(player, 1)
        with patch("battle.get_story_progress", return_value={"flags": ["specialization:juggernaut"]}), \
             patch("battle.player_attack", return_value=20), patch("battle.enemy_attack", return_value=1):
            battle_turn(player, state, "skill")
        self.assertEqual(state["enemy_hp"], 58)

    def test_vanguard_specialization_reduces_retaliation_after_active_skill(self):
        player = player_record(hp=100)
        player["id"] = 102
        state = start_battle(player, 1)
        with patch("battle.get_story_progress", return_value={"flags": ["specialization:vanguard"]}), \
             patch("battle.player_attack", return_value=1), patch("battle.enemy_attack", return_value=20):
            battle_turn(player, state, "skill")
        self.assertEqual(state["player_hp"], 85)
        self.assertTrue(any("смягчает ответный удар на 25%" in line for line in state["log"]))

    def test_ninja_phantom_specialization_improves_critical_chance(self):
        player = player_record()
        player["hero"] = "ninja"
        player["id"] = 103
        state = start_battle(player, 1)
        with patch("battle.get_story_progress", return_value={"flags": ["specialization:phantom"]}), \
             patch("battle.player_attack", return_value=20), patch("battle.enemy_attack", return_value=1), \
             patch("battle.random.random", return_value=0.30):
            battle_turn(player, state, "skill")
        self.assertTrue(any("Критический выстрел" in line for line in state["log"]))

    def test_psionic_warden_specialization_adds_healing_and_guard(self):
        player = player_record(hp=100)
        player["hero"] = "psionic"
        player["id"] = 104
        state = start_battle(player, 1)
        state["player_hp"] = 50
        with patch("battle.get_story_progress", return_value={"flags": ["specialization:warden"]}), \
             patch("battle.player_attack", return_value=1), patch("battle.enemy_attack", return_value=20):
            battle_turn(player, state, "skill")
        self.assertEqual(state["player_hp"], 60)
        self.assertTrue(any("Импульс восстановил 25 HP" in line for line in state["log"]))

    def test_equipment_stats_are_read_from_item_catalog(self):
        player = player_record(equipment="steel_sword,guardian_armor")
        from battle import get_equipment_bonus, get_equipment_armor_bonus
        self.assertEqual(get_equipment_bonus(player), 18)
        self.assertEqual(get_equipment_armor_bonus(player), 28)

    def test_weapon_bonuses_add_from_equipped_items(self):
        player = player_record(equipment="iron_sword,abyss_blade")
        from battle import get_equipment_bonus
        self.assertEqual(get_equipment_bonus(player), 38)

    def test_boss_uses_special_attack_every_third_enemy_turn(self):
        player = player_record(hp=200, armor=0)
        state = start_battle(player, 3)
        with patch("battle.player_attack", return_value=1), patch("battle.enemy_attack", return_value=10):
            battle_turn(player, state, "attack")
            battle_turn(player, state, "attack")
            before = state["player_hp"]
            battle_turn(player, state, "attack")
        self.assertEqual(state["player_hp"], before - int(20 * 1.6))
        self.assertTrue(any("Костяной шквал" in line for line in state["log"]))

    def test_non_boss_does_not_use_boss_special(self):
        player = player_record(hp=200)
        state = start_battle(player, 1)
        with patch("battle.player_attack", return_value=1), patch("battle.enemy_attack", return_value=10):
            for _ in range(3):
                battle_turn(player, state, "attack")
        self.assertFalse(any("БОСС:" in line for line in state["log"]))

    def test_armored_enemy_reduces_incoming_player_damage(self):
        player = player_record()
        state = start_battle(player, 4)
        with patch("battle.player_attack", return_value=20), patch("battle.enemy_attack", return_value=1):
            battle_turn(player, state, "attack")
        self.assertEqual(state["enemy_hp"], 268)

    def test_curse_reduces_potion_healing(self):
        player = player_record(hp=100)
        state = start_battle(player, 5)
        state["player_hp"] = 50
        with patch("battle.enemy_attack", return_value=1):
            battle_turn(player, state, "potion")
        self.assertEqual(state["player_hp"], 64)
        self.assertTrue(any("ослабляет лечебное зелье" in line for line in state["log"]))

    def test_fog_enemy_can_evade_player_attack(self):
        player = player_record()
        state = start_battle(player, 6)
        with patch("battle.player_attack", return_value=20), patch(
            "battle.enemy_attack", return_value=1
        ), patch("battle.random.random", return_value=0.1):
            battle_turn(player, state, "attack")
        self.assertEqual(state["enemy_hp"], 450)
        self.assertTrue(any("уклоняется" in line for line in state["log"]))

    def test_boss_enters_second_phase_once_below_threshold(self):
        player = player_record(hp=200)
        state = start_battle(player, 7)
        state["enemy_hp"] = 200
        with patch("battle.player_attack", return_value=1), patch("battle.enemy_attack", return_value=5):
            battle_turn(player, state, "attack")
        self.assertTrue(state["enemy_phase_two"])
        self.assertEqual(state["enemy"]["damage"], 40)
        self.assertTrue(any("вторую фазу" in line for line in state["log"]))

    def test_regional_boss_enters_phase_two_and_gains_armor(self):
        player = player_record(hp=200)
        state = start_battle(player, 7)
        state["enemy"] = {"name": "Болотный пожиратель", "hp": 300, "damage": 20,
            "enemy_armor": 2, "boss": True, "trait": "phase", "phase_threshold": 0.5,
            "phase_damage_bonus": 4, "phase_armor_bonus": 2, "phase_label": "Корневая ярость",
            "phase_effect": "drain", "phase_drain_ratio": 0.18}
        state["enemy_hp"] = 140
        with patch("battle.player_attack", return_value=1), patch("battle.enemy_attack", return_value=5):
            battle_turn(player, state, "attack")
        self.assertTrue(state["enemy_phase_two"])
        self.assertEqual(state["enemy"]["damage"], 24)
        self.assertEqual(state["enemy"]["enemy_armor"], 4)
        self.assertTrue(any("Корневая ярость" in line for line in state["log"]))

    def test_regional_boss_phase_burns_after_retaliation(self):
        player = player_record(hp=100)
        state = start_battle(player, 7)
        state["enemy"] = {"name": "Солнечный автоматон", "hp": 300, "damage": 20,
            "enemy_armor": 5, "boss": True, "trait": "phase", "phase_threshold": 0.5,
            "phase_damage_bonus": 6, "phase_armor_bonus": 1, "phase_label": "Перегрузка ядра",
            "phase_effect": "burn", "phase_burn_damage": 4}
        state["enemy_hp"] = 140
        with patch("battle.player_attack", return_value=1), patch("battle.enemy_attack", return_value=5):
            battle_turn(player, state, "attack")
        self.assertTrue(state["enemy_phase_two"])
        self.assertTrue(any("обжигает ещё на 4" in line for line in state["log"]))
        self.assertEqual(state["player_hp"], 91)

    def test_regional_boss_phase_uses_frenzy(self):
        player = player_record(hp=200)
        state = start_battle(player, 7)
        state["enemy"] = {"name": "Рыцарь инея", "hp": 300, "damage": 20,
            "enemy_armor": 6, "boss": True, "trait": "phase", "phase_threshold": 0.5,
            "phase_damage_bonus": 5, "phase_armor_bonus": 2, "phase_label": "Ледяное безумие",
            "phase_effect": "frenzy", "phase_frenzy_every": 2, "phase_frenzy_bonus": 8}
        state["enemy_hp"] = 140
        state["enemy_turns"] = 1
        with patch("battle.player_attack", return_value=1), patch("battle.enemy_attack", return_value=5):
            battle_turn(player, state, "attack")
        self.assertTrue(any("Ледяная ярость" in line for line in state["log"]))

    def test_regional_boss_configuration_has_unique_phase_mechanics(self):
        from world import REGIONAL_BOSS_ENCOUNTERS
        self.assertEqual({entry["phase_effect"] for entry in REGIONAL_BOSS_ENCOUNTERS.values()},
                         {"drain", "burn", "frenzy", "pierce"})
        self.assertTrue(all(entry["boss"] and entry["trait"] == "phase"
                            for entry in REGIONAL_BOSS_ENCOUNTERS.values()))

    def test_soul_guard_restores_part_of_damage_dealt(self):
        player = player_record()
        state = start_battle(player, 8)
        state["enemy_hp"] = 500
        with patch("battle.player_attack", return_value=20), patch("battle.enemy_attack", return_value=1):
            battle_turn(player, state, "attack")
        self.assertEqual(state["enemy_hp"], 481)

    def test_dragon_adds_burning_damage_after_attack(self):
        player = player_record(hp=100)
        state = start_battle(player, 9)
        with patch("battle.player_attack", return_value=1), patch("battle.enemy_attack", return_value=5):
            battle_turn(player, state, "attack")
        self.assertEqual(state["player_hp"], 93)
        self.assertTrue(any("обжигает ещё" in line for line in state["log"]))


    def test_tower_boss_progresses_through_three_phases(self):
        from boss_system import apply_boss_profile
        player = player_record(hp=500)
        state = start_battle(player, 3)
        apply_boss_profile(state["enemy"], 3)
        state["boss_phase"] = 1
        state["enemy_hp"] = int(state["enemy"]["hp"] * 0.68)
        with patch("battle.player_attack", return_value=1), patch("battle.enemy_attack", return_value=1):
            battle_turn(player, state, "attack")
        self.assertEqual(state["boss_phase"], 2)
        self.assertTrue(any("переходит в фазу 2" in line for line in state["log"]))
        state["enemy_hp"] = int(state["enemy"]["hp"] * 0.30)
        with patch("battle.player_attack", return_value=1), patch("battle.enemy_attack", return_value=1):
            battle_turn(player, state, "attack")
        self.assertEqual(state["boss_phase"], 3)
        self.assertTrue(any("переходит в фазу 3" in line for line in state["log"]))

    def test_boss_telegraphs_special_attack_one_turn_ahead(self):
        from boss_system import apply_boss_profile
        player = player_record(hp=500)
        state = start_battle(player, 3)
        apply_boss_profile(state["enemy"], 3)
        state["enemy_turns"] = 1
        with patch("battle.player_attack", return_value=1), patch("battle.enemy_attack", return_value=1):
            battle_turn(player, state, "attack")
        self.assertTrue(any("готовит приём" in line for line in state["log"]))
        self.assertTrue(any("Призыв костяных стражей" in line for line in state["log"]))

    def test_boss_shield_reduces_the_next_player_hit(self):
        from boss_system import apply_boss_profile
        player = player_record(hp=500)
        state = start_battle(player, 4)
        apply_boss_profile(state["enemy"], 4)
        state["enemy_turns"] = 2
        with patch("battle.player_attack", return_value=1), patch("battle.enemy_attack", return_value=1):
            battle_turn(player, state, "attack")
        self.assertTrue(state["enemy"].get("boss_shield"))
        before = state["enemy_hp"]
        with patch("battle.player_attack", return_value=20), patch("battle.enemy_attack", return_value=1):
            battle_turn(player, state, "attack")
        self.assertFalse(state["enemy"].get("boss_shield"))
        self.assertGreater(state["enemy_hp"] - (before - 20), 0)

    def test_every_tower_boss_has_catalogued_floor_trophy(self):
        from boss_system import BOSS_PROFILES, boss_loot_for_floor
        from inventory import ITEMS
        self.assertEqual(set(BOSS_PROFILES), set(range(1, 11)))
        self.assertTrue(all(boss_loot_for_floor(floor) in ITEMS for floor in range(1, 11)))
        self.assertEqual(BOSS_PROFILES[9]["ability"], "burn")
        self.assertEqual(BOSS_PROFILES[10]["ability"], "cataclysm")


if __name__ == "__main__":
    unittest.main()
