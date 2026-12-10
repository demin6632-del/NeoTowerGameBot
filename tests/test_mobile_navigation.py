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
        self.assertIn('button.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "nearest" })', js)

    def test_mobile_navigation_hint_is_outside_the_clipping_scroll_container(self):
        html = (ROOT / "webapp" / "index.html").read_text(encoding="utf-8")
        js = (ROOT / "webapp" / "assets" / "app.js").read_text(encoding="utf-8")
        css = (ROOT / "webapp" / "assets" / "app.css").read_text(encoding="utf-8")
        self.assertIn('id="nav-scroll-hint"', html)
        self.assertIn('"nav-scroll-hint"', js)
        self.assertIn('.nav-scroll-hint {', css)
        self.assertIn('position: fixed', css)

    def test_mobile_navigation_shows_a_clear_horizontal_scroll_hint(self):
        css = (ROOT / "webapp" / "assets" / "app.css").read_text(encoding="utf-8")
        self.assertIn('.bottom-nav::before', css)
        self.assertIn('content: "ЛИСТАЙТЕ РАЗДЕЛЫ  ←  →"', css)
        self.assertIn("pointer-events: none", css)

    def test_mobile_item_actions_and_inventory_filters_have_comfortable_touch_targets(self):
        css = (ROOT / "webapp" / "assets" / "app.css").read_text(encoding="utf-8")
        self.assertIn(".item-action-button {\n  flex: 0 0 auto; min-height: 44px", css)
        self.assertIn(".inventory-filter-button {\n  min-width: 0; min-height: 44px", css)


if __name__ == "__main__":
    unittest.main()
