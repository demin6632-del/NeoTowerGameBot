from story import story_keyboard, story_text


def _callback_data(keyboard):
    return {
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
    }


def test_first_scene_offers_two_distinct_routes():
    keyboard = story_keyboard(0)
    assert _callback_data(keyboard) == {"story:forest", "story:road"}
    text = story_text(0, [])
    assert "Граница забытых земель" in text
    assert "две дороги" in text


def test_second_scene_reacts_to_route_choice():
    forest = story_text(1, ["forest"])
    road = story_text(1, ["road"])
    assert "чёрные кроны" in forest
    assert "каменную дорогу" in road


def test_help_choice_has_a_distinct_story_outcome():
    helped = story_text(2, ["help", "forest"])
    ignored = story_text(2, ["leave", "road"])
    assert "лечебное зелье" in helped
    assert "оставляешь путника позади" in ignored


def test_final_scene_reflects_rune_choice_and_has_battle_action():
    touched = story_text(3, ["rune", "help"])
    bypassed = story_text(3, ["bypass", "leave"])
    assert "вспыхивает холодным светом" in touched
    assert "обходишь алтарь" in bypassed
    assert "story:battle" in _callback_data(story_keyboard(3))
