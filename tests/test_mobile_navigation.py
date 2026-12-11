import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class MobileNavigationSourceTests(unittest.TestCase):
    def test_all_game_sections_have_a_navigation_button(self):
        html = (ROOT / "webapp" / "index.html").read_text(encoding="utf-8")
        expected = (
            "character", "skills", "social", "crafting", "inventory", "shop",
            "world", "quests", "story", "battle", "feedback",
        )
        for tab in expected:
            with self.subTest(tab=tab):
                self.assertIn(f'data-tab="{tab}"', html)

    def test_mobile_navigation_is_touch_scrollable_and_keeps_active_tab_visible(self):
        css = (ROOT / "webapp" / "assets" / "app.css").read_text(encoding="utf-8")
        js = (ROOT / "webapp" / "assets" / "app.js").read_text(encoding="utf-8")
        self.assertIn("overflow-x: auto", css)
        self.assertIn("-webkit-overflow-scrolling: touch", css)
        self.assertIn("scroll-snap-type: x proximity", css)
        self.assertIn("min-height: 52px", css)
        self.assertIn('button.setAttribute("aria-current", "page")', js)
        self.assertIn('button.scrollIntoView({ behavior: "instant", block: "nearest", inline: "nearest" })', js)
        self.assertNotIn('behavior: "smooth"', js)

    def test_initial_game_screen_is_shown_before_avatar_download_finishes(self):
        js = (ROOT / "webapp" / "assets" / "app.js").read_text(encoding="utf-8")
        load = js.split("async function load()", 1)[1].split("\n  }", 1)[0]
        self.assertLess(load.index('show("game")'), load.index("loadAvatars()"))
        self.assertNotIn("await loadAvatars()", load)
        self.assertIn("loadAvatars()", load)

    def test_world_movement_refreshes_only_world_instead_of_all_game_sections(self):
        js = (ROOT / "webapp" / "assets" / "app.js").read_text(encoding="utf-8")
        move = js.split("async function moveWorld", 1)[1].split("async function load()", 1)[0]
        self.assertIn('state.world = await api("/api/v1/world")', move)
        self.assertNotIn("await load()", move)

    def test_social_actions_use_targeted_refresh_instead_of_full_game_reload(self):
        js = (ROOT / "webapp" / "assets" / "app.js").read_text(encoding="utf-8")
        refresh = js.split("async function refreshSocial()", 1)[1].split("async function refreshWorldAction()", 1)[0]
        self.assertIn('api("/api/v1/me")', refresh)
        self.assertIn('api("/api/v1/social")', refresh)
        self.assertNotIn("api(\"/api/v1/inventory\")", refresh)
        self.assertIn("await refreshSocial();", js)

    def test_mobile_navigation_hint_is_outside_the_clipping_scroll_container(self):
        html = (ROOT / "webapp" / "index.html").read_text(encoding="utf-8")
        js = (ROOT / "webapp" / "assets" / "app.js").read_text(encoding="utf-8")
        css = (ROOT / "webapp" / "assets" / "app.css").read_text(encoding="utf-8")
        self.assertIn('id="nav-scroll-hint"', html)
        self.assertIn('"nav-scroll-hint"', js)
        self.assertIn('.nav-scroll-hint {', css)
        self.assertIn('position: fixed', css)

    def test_mobile_item_actions_and_inventory_filters_have_comfortable_touch_targets(self):
        css = (ROOT / "webapp" / "assets" / "app.css").read_text(encoding="utf-8")
        self.assertIn(".item-action-button {\n  flex: 0 0 auto; min-height: 44px", css)
        self.assertIn(".inventory-filter-button {\n  min-width: 0; min-height: 44px", css)


if __name__ == "__main__":
    unittest.main()
