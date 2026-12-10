import unittest

from crafting_service import RECIPES, build_crafting_catalog


class CraftingCatalogTests(unittest.TestCase):
    def test_all_recipes_have_known_materials_and_equipment_outputs(self):
        from inventory import ITEMS
        for output, recipe in RECIPES.items():
            self.assertIn(output, ITEMS)
            self.assertIn(ITEMS[output]["type"], ("weapon", "armor"))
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


if __name__ == "__main__":
    unittest.main()
