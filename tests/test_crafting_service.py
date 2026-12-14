import os
import tempfile
import unittest

import database

from crafting_service import (
    MAX_UPGRADE_LEVEL,
    UPGRADE_RECIPES,
    gear_durability,
    durability_for_item,
    build_durability_catalog,
    repair_equipment,
    RECIPES,
    UPGRADE_RECIPES,
    build_crafting_catalog,
    build_upgrade_catalog,
    equipment_upgrade_levels,
    craft_item,
    gear_affixes,
    gear_enchantments,
    gear_stat_modifiers,
    enchant_equipment,
)
from battle import get_equipment_bonus, get_equipment_armor_bonus


class CraftingCatalogTests(unittest.TestCase):
    def test_all_recipes_have_known_materials_and_equipment_outputs(self):
        from inventory import ITEMS
        for output, recipe in RECIPES.items():
            self.assertIn(output, ITEMS)
            self.assertIn(
                ITEMS[output]["type"],
                ("weapon", "armor", "helmet", "shield", "gloves", "boots", "ring", "amulet", "artifact"),
            )
            for material in recipe["materials"]:
                self.assertIn(material, ITEMS)
                self.assertEqual(ITEMS[material]["type"], "material")

    def test_catalog_calculates_material_requirements(self):
        catalog = build_crafting_catalog(["scrap_metal", "scrap_metal", "scrap_metal", "beast_hide"])
        steel = next(recipe for recipe in catalog if recipe["id"] == "steel_sword")
        self.assertTrue(steel["can_craft"])
        armor = next(recipe for recipe in catalog if recipe["id"] == "reinforced_armor")
        self.assertFalse(armor["can_craft"])
        self.assertEqual(armor["materials"][0]["owned"], 3)

    def test_owned_equipment_cannot_be_crafted_again(self):
        catalog = build_crafting_catalog(["steel_sword", "scrap_metal", "scrap_metal", "scrap_metal", "beast_hide"])
        steel = next(recipe for recipe in catalog if recipe["id"] == "steel_sword")
        self.assertEqual(steel["owned"], 1)
        self.assertFalse(steel["can_craft"])

    def test_upgrade_levels_are_parsed_and_bounded(self):
        levels = equipment_upgrade_levels([
            "equipment_upgrade:steel_sword:1",
            "equipment_upgrade:steel_sword:2",
            "equipment_upgrade:guardian_armor:3",
            "equipment_upgrade:iron_sword:99",
            "equipment_upgrade:unknown:2",
            "equipment_upgrade:steel_sword:nope",
        ])
        self.assertEqual(levels, {"steel_sword": 2, "guardian_armor": 3})
        self.assertEqual(MAX_UPGRADE_LEVEL, 5)

    def test_upgrade_catalog_shows_next_stats_and_materials(self):
        catalog = build_upgrade_catalog(
            ["steel_sword", "scrap_metal", "scrap_metal", "beast_hide"],
            ["equipment_upgrade:steel_sword:1"],
        )
        sword = next(item for item in catalog if item["id"] == "steel_sword")
        self.assertEqual(sword["level"], 1)
        self.assertEqual(sword["next_level"], 2)
        self.assertEqual(sword["current_stat"], 21)
        self.assertEqual(sword["next_stat"], 24)
        self.assertEqual(sword["materials"][0]["required"], 2)
        self.assertFalse(sword["can_upgrade"])

    def test_max_level_item_cannot_be_upgraded_again(self):
        catalog = build_upgrade_catalog(
            ["guardian_armor"],
            ["equipment_upgrade:guardian_armor:1",
             "equipment_upgrade:guardian_armor:2",
             "equipment_upgrade:guardian_armor:3",\n             "equipment_upgrade:guardian_armor:4",\n             "equipment_upgrade:guardian_armor:5"],
        )
        armor = catalog[0]
        self.assertTrue(armor["maxed"])
        self.assertFalse(armor["can_upgrade"])
        self.assertIsNone(armor["next_level"])

    def test_only_owned_weapon_and_armor_are_upgrade_candidates(self):
        catalog = build_upgrade_catalog(
            ["health_potion", "scrap_metal", "iron_sword", "steel_armor"], []
        )
        self.assertEqual({item["id"] for item in catalog}, {"iron_sword", "steel_armor"})

    def test_upgrades_increase_equipped_combat_stats(self):
        player = {"equipment": "steel_sword,guardian_armor"}
        self.assertEqual(get_equipment_bonus(player, {"steel_sword": 2}), 24)
        self.assertEqual(get_equipment_armor_bonus(player, {"guardian_armor": 3}), 37)



class CraftingTransactionTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_database = database.DATABASE
        database.DATABASE = os.path.join(self.temp_dir.name, "crafting.db")
        database.init_db()
        database.create_player(882211, "ForgeTester", "cyborg", 120, 12, 8)

    def test_crafted_rare_equipment_receives_one_persistent_affix(self):
        for item, amount in (("iron_ore", 2), ("monster_fang", 2), ("beast_hide", 1)):
            for _ in range(amount):
                database.add_item(882211, item)
        result = craft_item(882211, "hunter_blade")
        self.assertTrue(result["ok"])
        self.assertIn(result["affix"], ("keen", "sturdy"))
        flags = database.get_story_progress(882211)["flags"]
        self.assertEqual(gear_affixes(flags)["hunter_blade"], result["affix"])
        self.assertEqual(gear_stat_modifiers(flags)["hunter_blade"]["damage"], 3)

    def test_enchantment_consumes_materials_and_changes_combat_stats(self):
        database.add_item(882211, "iron_sword")
        for _ in range(3):
            database.add_item(882211, "arcane_dust")
        database.add_item(882211, "soul_shard")
        result = enchant_equipment(882211, "iron_sword", "flame")
        self.assertTrue(result["ok"])
        flags = database.get_story_progress(882211)["flags"]
        self.assertEqual(gear_enchantments(flags)["iron_sword"], "flame")
        self.assertEqual(gear_stat_modifiers(flags)["iron_sword"]["damage"], 4)
        self.assertEqual(database.get_inventory(882211).count("arcane_dust"), 0)
        self.assertEqual(database.get_inventory(882211).count("soul_shard"), 0)

    def test_equipment_cannot_be_enchanted_twice(self):
        database.add_item(882211, "iron_sword")
        for _ in range(3):
            database.add_item(882211, "arcane_dust")
        database.add_item(882211, "soul_shard")
        self.assertTrue(enchant_equipment(882211, "iron_sword", "flame")["ok"])
        before = database.get_inventory(882211)
        result = enchant_equipment(882211, "iron_sword", "flame")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "already_enchanted")
        self.assertEqual(database.get_inventory(882211), before)

    def test_enchantment_rejects_incompatible_equipment(self):
        database.add_item(882211, "steel_armor")
        self.assertEqual(enchant_equipment(882211, "steel_armor", "flame")["error"],
                         "incompatible_enchantment")

    def test_durability_defaults_by_rarity_and_parses_persisted_flags(self):
        self.assertEqual(durability_for_item("iron_sword", [])["current"], 100)
        self.assertEqual(durability_for_item("void_reaper", [])["maximum"], 180)
        parsed = gear_durability(["gear_durability:iron_sword:0:100", "gear_durability:unknown:4:5"])
        self.assertEqual(parsed, {"iron_sword": {"current": 0, "maximum": 100}})

    def test_repair_consumes_materials_and_restores_full_durability(self):
        database.add_item(882211, "iron_sword")
        for _ in range(4):
            database.add_item(882211, "scrap_metal")
        for _ in range(2):
            database.add_item(882211, "beast_hide")
        database.set_story_progress(882211, flags=["gear_durability:iron_sword:0:100"])
        result = repair_equipment(882211, "iron_sword")
        self.assertTrue(result["ok"])
        self.assertEqual(result["durability"], 100)
        flags = database.get_story_progress(882211)["flags"]
        self.assertEqual(durability_for_item("iron_sword", flags)["current"], 100)
        self.assertEqual(database.get_inventory(882211).count("scrap_metal"), 0)
        self.assertEqual(database.get_inventory(882211).count("beast_hide"), 0)

    def test_repair_with_insufficient_materials_is_atomic(self):
        database.add_item(882211, "iron_sword")
        database.add_item(882211, "scrap_metal")
        database.set_story_progress(882211, flags=["gear_durability:iron_sword:0:100"])
        before = database.get_inventory(882211)
        result = repair_equipment(882211, "iron_sword")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "materials_missing")
        self.assertEqual(database.get_inventory(882211), before)

    def test_upgrade_recipes_include_plus_four_and_plus_five(self):
        self.assertEqual(set(UPGRADE_RECIPES), {1, 2, 3, 4, 5})
        self.assertEqual(MAX_UPGRADE_LEVEL, 5)

    def test_broken_equipment_has_no_combat_bonus(self):
        player = {"id": 882211, "equipment": "iron_sword"}
        database.set_story_progress(882211, flags=["gear_durability:iron_sword:0:100"])
        self.assertEqual(get_equipment_bonus(player), 0)

    def test_unique_boss_artifact_is_not_duplicated_by_later_boss_rewards(self):
        first = database.grant_reward_once(
            882211, "test:guardian-boss-one", extra_items=["guardian_crown"]
        )
        second = database.grant_reward_once(
            882211, "test:guardian-boss-two", extra_items=["guardian_crown"]
        )
        self.assertTrue(first)
        self.assertTrue(second)
        self.assertEqual(database.get_inventory(882211).count("guardian_crown"), 1)


    def tearDown(self):
        database.DATABASE = self.old_database
        self.temp_dir.cleanup()

    def test_crafting_consumes_materials_and_grants_unique_equipment(self):
        for item in ("scrap_metal", "scrap_metal", "scrap_metal", "beast_hide"):
            database.add_item(882211, item)
        result = craft_item(882211, "steel_sword")
        self.assertTrue(result["ok"])
        inventory = database.get_inventory(882211)
        self.assertIn("steel_sword", inventory)
        self.assertEqual(inventory.count("iron_ore"), 0)
        self.assertEqual(inventory.count("scrap_metal"), 0)
        self.assertEqual(inventory.count("beast_hide"), 0)

    def test_insufficient_materials_leave_inventory_unchanged(self):
        database.add_item(882211, "iron_ore")
        before = database.get_inventory(882211)
        result = craft_item(882211, "abyss_blade")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "materials_missing")
        self.assertEqual(database.get_inventory(882211), before)

    def test_equipment_cannot_be_crafted_twice(self):
        for item, amount in (("scrap_metal", 3), ("beast_hide", 1)):
            for _ in range(amount):
                database.add_item(882211, item)
        first = craft_item(882211, "steel_sword")
        self.assertTrue(first["ok"])
        after_first = database.get_inventory(882211)
        second = craft_item(882211, "steel_sword")
        self.assertFalse(second["ok"])
        self.assertEqual(second["error"], "already_owned")
        self.assertEqual(database.get_inventory(882211), after_first)

    def test_new_tower_materials_are_used_by_forge_recipes(self):
        used = {material for recipe in RECIPES.values() for material in recipe["materials"]}
        self.assertTrue({"iron_ore", "dark_wood", "arcane_dust", "monster_fang",
                         "soul_shard", "guardian_core"}.issubset(used))




    def test_rare_recipe_requires_blueprint_and_unlocks_after_discovery(self):
        locked = build_crafting_catalog([], [])
        dragon = next(recipe for recipe in locked if recipe["id"] == "dragon_fang")
        self.assertTrue(dragon["locked"])
        self.assertFalse(dragon["can_craft"])
        self.assertEqual(craft_item(882211, "dragon_fang")["error"], "recipe_locked")

        self.assertTrue(database.grant_reward_once(
            882211, "test:dragon-blueprint", item="blueprint_dragon_fang",
            extra_flags=["recipe_unlocked:dragon_fang"],
        ))
        for item, amount in (("monster_fang", 3), ("dark_wood", 2),
                             ("soul_shard", 2), ("abyss_crystal", 3)):
            for _ in range(amount):
                database.add_item(882211, item)
        unlocked = build_crafting_catalog(database.get_inventory(882211),
                                           database.get_story_progress(882211)["flags"])
        dragon = next(recipe for recipe in unlocked if recipe["id"] == "dragon_fang")
        self.assertFalse(dragon["locked"])
        self.assertTrue(dragon["can_craft"])
        self.assertTrue(craft_item(882211, "dragon_fang")["ok"])

    def test_boss_trophy_and_recipe_unlock_are_one_atomic_reward(self):
        self.assertTrue(database.grant_reward_once(
            882211, "test:boss-victory", item="abyss_crystal",
            extra_items=["guardian_trophy"],
            extra_flags=["recipe_unlocked:guardian_armor"],
        ))
        inventory = database.get_inventory(882211)
        self.assertIn("guardian_trophy", inventory)
        self.assertIn("abyss_crystal", inventory)
        flags = database.get_story_progress(882211)["flags"]
        self.assertIn("recipe_unlocked:guardian_armor", flags)
        self.assertFalse(database.grant_reward_once(
            882211, "test:boss-victory", extra_items=["guardian_trophy"]
        ))
        self.assertEqual(database.get_inventory(882211).count("guardian_trophy"), 1)

if __name__ == "__main__":
    unittest.main()
