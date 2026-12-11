import os
import tempfile
import unittest
from unittest.mock import patch

import database
from database import create_player, get_inventory, init_db, add_item
from guild_service import (
    accept_trade, create_guild, create_trade_offer, guild_overview, coop_overview,
    join_guild, leave_guild, post_guild_message,
)


class GuildAndTradeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(database, "DATABASE", os.path.join(self.temp.name, "social.db")),
            patch.object(database, "DATABASE_URL", None),
        ]
        for item in self.patches:
            item.start()
        init_db()
        create_player(101, "Leader", "cyborg", 120, 12, 8)
        create_player(102, "Member", "ninja", 100, 14, 6)

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def expedition_attack(self, actor, expedition_action, expedition_overview, tactic="guard"):
        current = expedition_overview(actor)["expedition"]
        if current and current["stage"] == 3 and not current["round_tactic"]:
            for participant in current["participants"]:
                if participant["id"] not in current["downed"]:
                    self.assertTrue(expedition_action(participant["id"], "tactic", tactic)["ok"])
        return expedition_action(actor, "attack")

    def test_create_join_board_and_leave_guild(self):
        created = create_guild(101, "Пепельный дозор")
        self.assertTrue(created["ok"])
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        self.assertEqual(len(guild_overview(101)["members"]), 2)
        self.assertTrue(leave_guild(101)["ok"])
        self.assertEqual(guild_overview(102)["guild"]["role"], "leader")
        self.assertTrue(post_guild_message(102, "Всем привет!")["ok"])
        self.assertEqual(guild_overview(102)["messages"][0]["message"], "Всем привет!")
        self.assertTrue(leave_guild(102)["ok"])
        self.assertIsNone(guild_overview(102)["guild"])

    def test_public_guild_directory_lists_capacity_and_leader(self):
        from guild_service import list_guilds
        created = create_guild(101, "Пепельный дозор")
        self.assertTrue(created["ok"])
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        directory = list_guilds()
        self.assertEqual(len(directory), 1)
        self.assertEqual(directory[0]["guild_id"], created["guild_id"])
        self.assertEqual(directory[0]["leader_name"], "Leader")
        self.assertEqual(directory[0]["member_count"], 2)
        self.assertEqual(directory[0]["leader_level"], 1)

    def test_guild_contribution_increases_treasury_and_levels_guild(self):
        from guild_service import contribute_to_guild
        db = database.connect()
        try:
            db.execute("UPDATE players SET credits=600 WHERE id=101")
            db.commit()
        finally:
            db.close()
        created = create_guild(101, "Казна Бездны")
        self.assertTrue(created["ok"])
        first = contribute_to_guild(101, 250)
        self.assertTrue(first["ok"])
        self.assertEqual(first["treasury"], 250)
        self.assertEqual(first["guild_xp"], 250)
        second = contribute_to_guild(101, 250)
        self.assertTrue(second["ok"])
        self.assertTrue(second["leveled_up"])
        overview = guild_overview(101)["guild"]
        self.assertEqual(overview["level"], 2)
        self.assertEqual(overview["guild_xp"], 0)
        self.assertEqual(overview["treasury"], 500)
        self.assertEqual(database.get_player(101)["credits"], 100)

    def test_guild_contribution_rejects_insufficient_funds_and_invalid_amount(self):
        from guild_service import contribute_to_guild
        self.assertTrue(create_guild(101, "Пустая казна")["ok"])
        self.assertEqual(contribute_to_guild(101, 50)["error"], "insufficient_credits")
        self.assertEqual(contribute_to_guild(101, 75)["error"], "invalid_contribution")
        self.assertEqual(guild_overview(101)["guild"]["treasury"], 0)


    def test_guild_treasury_upgrades_require_level_and_spend_shared_funds(self):
        from guild_service import upgrade_guild
        created = create_guild(101, "Кузница дозора")
        self.assertTrue(created["ok"])
        db = database.connect()
        try:
            db.execute("UPDATE guilds SET level=2,treasury=500 WHERE guild_id=?", (created["guild_id"],))
            db.commit()
        finally:
            db.close()
        first = upgrade_guild(101, "arsenal")
        self.assertTrue(first["ok"])
        self.assertEqual(first["level"], 1)
        self.assertEqual(first["spent"], 500)
        self.assertEqual(guild_overview(101)["guild"]["treasury"], 0)
        self.assertEqual(guild_overview(101)["guild"]["upgrades"][0]["level"], 1)
        db = database.connect()
        try:
            db.execute("UPDATE guilds SET level=4 WHERE guild_id=?", (created["guild_id"],))
            db.commit()
        finally:
            db.close()
        self.assertEqual(upgrade_guild(101, "arsenal")["error"], "guild_treasury_insufficient")

    def test_guild_treasury_upgrade_level_gate_and_max_rank(self):
        from guild_service import upgrade_guild
        created = create_guild(101, "Архив дозора")
        self.assertTrue(created["ok"])
        db = database.connect()
        try:
            db.execute("UPDATE guilds SET level=1,treasury=10000 WHERE guild_id=?", (created["guild_id"],))
            db.commit()
        finally:
            db.close()
        self.assertEqual(upgrade_guild(101, "lore")["error"], "guild_upgrade_level_required")
        db = database.connect()
        try:
            db.execute("UPDATE guilds SET level=6 WHERE guild_id=?", (created["guild_id"],))
            db.commit()
        finally:
            db.close()
        self.assertEqual(upgrade_guild(101, "lore")["level"], 1)
        self.assertEqual(upgrade_guild(101, "lore")["level"], 2)
        self.assertEqual(upgrade_guild(101, "lore")["level"], 3)
        self.assertEqual(upgrade_guild(101, "lore")["error"], "guild_upgrade_maxed")

    def test_arsenal_upgrade_increases_cooperative_boss_damage(self):
        from database import update_stats
        from guild_service import upgrade_guild, start_coop_battle, join_coop_battle, attack_coop_battle
        created = create_guild(101, "Стальной заслон")
        self.assertTrue(created["ok"])
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        update_stats(101, damage=100)
        update_stats(102, damage=100)
        db = database.connect()
        try:
            db.execute("UPDATE guilds SET level=2,treasury=500 WHERE guild_id=?", (created["guild_id"],))
            db.commit()
        finally:
            db.close()
        self.assertTrue(upgrade_guild(101, "arsenal")["ok"])
        self.assertTrue(start_coop_battle(101)["ok"])
        self.assertTrue(join_coop_battle(102)["ok"])
        result = attack_coop_battle(101)
        self.assertTrue(result["ok"])
        self.assertEqual(result["damage"], 115)  # 100 base + 10 equipped gear, then +5% arsenal

    def test_guild_upgrades_are_removed_when_last_member_deletes_guild(self):
        from guild_service import upgrade_guild
        created = create_guild(101, "Последний архив")
        self.assertTrue(created["ok"])
        db = database.connect()
        try:
            db.execute("UPDATE guilds SET level=2,treasury=500 WHERE guild_id=?", (created["guild_id"],))
            db.commit()
        finally:
            db.close()
        self.assertTrue(upgrade_guild(101, "arsenal")["ok"])
        self.assertTrue(leave_guild(101)["ok"])
        db = database.connect()
        try:
            count = db.execute("SELECT COUNT(*) AS count FROM guild_upgrades WHERE guild_id=?", (created["guild_id"],)).fetchone()["count"]
            self.assertEqual(count, 0)
        finally:
            db.close()

    def test_player_cannot_join_two_guilds(self):
        first = create_guild(101, "Первый дозор")
        second = create_guild(102, "Второй дозор")
        self.assertTrue(first["ok"])
        self.assertFalse(join_guild(101, second["guild_id"])["ok"])

    def test_trade_moves_item_once_between_players(self):
        self.assertTrue(add_item(101, "health_potion"))
        offer = create_trade_offer(101, "health_potion")
        self.assertTrue(offer["ok"])
        accepted = accept_trade(102, offer["offer_id"])
        self.assertTrue(accepted["ok"])
        self.assertNotIn("health_potion", get_inventory(101))
        self.assertIn("health_potion", get_inventory(102))
        self.assertEqual(accept_trade(102, offer["offer_id"])["error"], "offer_unavailable")

    def test_duplicate_open_trade_offer_is_rejected_and_seller_can_cancel(self):
        from guild_service import cancel_trade_offer, trade_offers
        self.assertTrue(add_item(101, "health_potion"))
        first = create_trade_offer(101, "health_potion")
        self.assertTrue(first["ok"])
        duplicate = create_trade_offer(101, "health_potion")
        self.assertFalse(duplicate["ok"])
        self.assertEqual(duplicate["error"], "trade_offer_exists")
        self.assertTrue(trade_offers(101)[0]["can_cancel"])
        self.assertFalse(trade_offers(102)[0]["can_cancel"])
        self.assertEqual(cancel_trade_offer(102, first["offer_id"])["error"], "not_offer_owner")
        self.assertTrue(cancel_trade_offer(101, first["offer_id"])["ok"])
        self.assertEqual(trade_offers(101), [])
        self.assertIn("health_potion", get_inventory(101))

    def test_equipped_item_cannot_be_listed_for_trade(self):
        result = create_trade_offer(101, "iron_sword")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "item_equipped")

    def test_cooperative_boss_requires_two_members_and_rewards_both_once(self):
        from database import get_player, update_stats
        from guild_service import start_coop_battle, join_coop_battle, attack_coop_battle
        created = create_guild(101, "Отряд Бездны")
        self.assertTrue(created["ok"])
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        update_stats(101, damage=200)
        update_stats(102, damage=200)
        self.assertTrue(start_coop_battle(101)["ok"])
        self.assertFalse(attack_coop_battle(101)["ok"])
        self.assertTrue(join_coop_battle(102)["ok"])
        first = attack_coop_battle(101)
        self.assertTrue(first["ok"])
        self.assertEqual(first["outcome"], "active")
        second = attack_coop_battle(102)
        self.assertTrue(second["ok"])
        self.assertEqual(second["outcome"], "victory")
        self.assertEqual(get_player(101)["credits"], 400)
        self.assertEqual(get_player(102)["credits"], 400)
        self.assertEqual(coop_overview(101)["battle"], None)

    def test_leaving_guild_removes_player_from_active_coop_turn_order(self):
        from database import update_stats
        from guild_service import start_coop_battle, join_coop_battle, attack_coop_battle
        created = create_guild(101, "Сломанный строй")
        self.assertTrue(created["ok"])
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        update_stats(101, damage=200)
        update_stats(102, damage=200)
        self.assertTrue(start_coop_battle(101)["ok"])
        self.assertTrue(join_coop_battle(102)["ok"])
        self.assertTrue(leave_guild(101)["ok"])
        battle = coop_overview(102)["battle"]
        self.assertEqual([p["id"] for p in battle["participants"]], [102])
        self.assertTrue(battle["is_participant"])
        self.assertTrue(battle["is_my_turn"])
        first = attack_coop_battle(102)
        self.assertTrue(first["ok"])
        self.assertEqual(first["outcome"], "active")
        second = attack_coop_battle(102)
        self.assertTrue(second["ok"])
        self.assertEqual(second["outcome"], "victory")

    def test_leaving_last_guild_member_abandons_unstarted_coop_battle(self):
        from guild_service import start_coop_battle
        created = create_guild(101, "Последний дозор")
        self.assertTrue(created["ok"])
        self.assertTrue(start_coop_battle(101)["ok"])
        self.assertTrue(leave_guild(101)["ok"])
        db = database.connect()
        try:
            row = db.execute("SELECT status,participants FROM coop_battles WHERE guild_id=?",
                             (created["guild_id"],)).fetchone()
            self.assertEqual(row["status"], "abandoned")
            self.assertEqual(row["participants"], '{"ids":[],"turn":0}')
        finally:
            db.close()

    def test_coop_overview_marks_creator_as_party_member(self):
        from guild_service import start_coop_battle
        created = create_guild(101, "Дозор перевала")
        self.assertTrue(created["ok"])
        self.assertTrue(start_coop_battle(101)["ok"])
        battle = coop_overview(101)["battle"]
        self.assertTrue(battle["is_participant"])
        self.assertTrue(battle["is_my_turn"])




    def test_leader_can_promote_and_demote_officers(self):
        from guild_service import manage_guild_member
        created = create_guild(101, "Совет пепла")
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        self.assertTrue(manage_guild_member(101, 102, "promote")["ok"])
        self.assertEqual(guild_overview(102)["guild"]["role"], "officer")
        self.assertTrue(manage_guild_member(101, 102, "demote")["ok"])
        self.assertEqual(guild_overview(102)["guild"]["role"], "member")

    def test_officer_can_remove_regular_member_but_not_other_officers(self):
        from guild_service import manage_guild_member
        create_player(103, "Third", "cyborg", 120, 12, 8)
        create_player(104, "Fourth", "ninja", 100, 14, 6)
        created = create_guild(101, "Стражи архива")
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        self.assertTrue(join_guild(103, created["guild_id"])["ok"])
        self.assertTrue(join_guild(104, created["guild_id"])["ok"])
        self.assertTrue(manage_guild_member(101, 102, "promote")["ok"])
        self.assertTrue(manage_guild_member(101, 103, "promote")["ok"])
        self.assertEqual(manage_guild_member(102, 103, "remove")["error"], "insufficient_guild_permissions")
        self.assertTrue(manage_guild_member(102, 104, "remove")["ok"])
        self.assertIsNone(guild_overview(104)["guild"])

    def test_officer_cannot_promote_remove_leader_or_manage_self(self):
        from guild_service import manage_guild_member
        created = create_guild(101, "Караул бездны")
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        self.assertTrue(manage_guild_member(101, 102, "promote")["ok"])
        self.assertEqual(manage_guild_member(102, 101, "remove")["error"], "cannot_manage_leader")
        self.assertEqual(manage_guild_member(102, 102, "remove")["error"], "cannot_manage_self")
        self.assertEqual(manage_guild_member(102, 101, "promote")["error"], "cannot_manage_leader")

    def test_weekly_supply_contract_progress_is_shared_and_rewarded_once(self):
        from guild_service import contribute_to_guild
        created = create_guild(101, "Общий обоз")
        self.assertTrue(created["ok"])
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        db = database.connect()
        try:
            db.execute("UPDATE players SET credits=550 WHERE id=101")
            db.execute("UPDATE players SET credits=500 WHERE id=102")
            db.commit()
        finally:
            db.close()
        self.assertTrue(contribute_to_guild(101, 250)["ok"])
        self.assertTrue(contribute_to_guild(102, 250)["ok"])
        self.assertTrue(contribute_to_guild(101, 250)["ok"])
        self.assertTrue(contribute_to_guild(102, 250)["ok"])
        contract = next(item for item in guild_overview(101)["guild"]["contracts"] if item["id"] == "provisions")
        self.assertEqual(contract["progress"], 1000)
        self.assertTrue(contract["completed"])
        overview = guild_overview(101)["guild"]
        self.assertEqual(overview["treasury"], 1250)
        self.assertEqual(overview["guild_xp"], 700)
        self.assertTrue(contribute_to_guild(101, 50)["ok"])
        contract_after = next(item for item in guild_overview(102)["guild"]["contracts"] if item["id"] == "provisions")
        self.assertTrue(contract_after["completed"])
        self.assertEqual(guild_overview(101)["guild"]["treasury"], 1300)

    def test_guild_expedition_persists_three_stages_and_rewards_every_participant_once(self):
        from guild_expedition_service import expedition_action, expedition_overview
        from database import update_stats, get_player
        created = create_guild(101, "Экспедиционный корпус")
        self.assertTrue(created["ok"])
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        update_stats(101, damage=500)
        update_stats(102, damage=500)
        self.assertTrue(expedition_action(101, "start")["ok"])
        self.assertTrue(expedition_action(102, "join")["ok"])
        self.assertTrue(expedition_action(101, "depart")["ok"])
        self.assertEqual(expedition_overview(102)["expedition"]["status"], "active")
        self.assertEqual(expedition_action(102, "route", "dangerous")["outcome"], "vote_pending")
        self.assertTrue(expedition_action(101, "route", "dangerous")["ok"])
        self.assertEqual(expedition_overview(101)["expedition"]["stage"], 1)
        self.assertEqual(expedition_action(101, "hazard", "disarm")["outcome"], "vote_pending")
        self.assertEqual(expedition_action(102, "hazard", "disarm")["outcome"], "vote_resolved")
        self.assertEqual(expedition_overview(102)["expedition"]["stage"], 2)
        battle = expedition_overview(101)["expedition"]
        self.assertEqual(battle["reward_bonus_pct"], 35)
        # The intermediate guardian scales with party strength; clear it before the final boss.
        for _ in range(20):
            current = expedition_overview(101)["expedition"]
            if current["stage"] == 3:
                break
            actor = 101 if current["is_my_turn"] else 102
            self.assertTrue(self.expedition_attack(actor, expedition_action, expedition_overview)["ok"])
        self.assertEqual(expedition_overview(101)["expedition"]["stage"], 3)
        self.assertEqual(expedition_overview(101)["expedition"]["enemy_name"], "Страж разлома")
        # Turn order is shared and persisted across requests.
        current = expedition_overview(101)["expedition"]
        actor = 101 if current["is_my_turn"] else 102
        self.assertTrue(self.expedition_attack(actor, expedition_action, expedition_overview)["ok"])
        current = expedition_overview(101)["expedition"]
        actor = 101 if current["is_my_turn"] else 102
        self.assertTrue(self.expedition_attack(actor, expedition_action, expedition_overview)["ok"])
        for _ in range(40):
            current = expedition_overview(101)["expedition"]
            if current["status"] == "completed":
                break
            actor = 101 if current["is_my_turn"] else 102
            self.assertTrue(self.expedition_attack(actor, expedition_action, expedition_overview)["ok"])
        completed = expedition_overview(101)["expedition"]
        self.assertEqual(completed["status"], "completed")
        self.assertGreater(completed["reward_credits"], 0)
        self.assertGreater(get_player(101)["credits"], 0)
        self.assertGreater(get_player(102)["credits"], 0)
        self.assertIn("beast_hide", get_player(101)["inventory"])
        self.assertIn("beast_hide", get_player(102)["inventory"])
        self.assertEqual(expedition_action(101, "attack")["error"], "expedition_not_found")
        db = database.connect()
        try:
            guild = db.execute("SELECT treasury,guild_xp FROM guilds WHERE guild_id=?", (created["guild_id"],)).fetchone()
            self.assertEqual(guild["treasury"], 500)
            self.assertEqual(guild["guild_xp"], 400)
        finally:
            db.close()

    def test_expedition_class_roles_and_ninja_damage_passive(self):
        from guild_expedition_service import expedition_action, expedition_overview
        from database import update_stats
        created = create_guild(101, "Клинки и щиты")
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        update_stats(101, damage=100)
        update_stats(102, damage=100)
        self.assertTrue(expedition_action(101, "start")["ok"])
        self.assertTrue(expedition_action(102, "join")["ok"])
        self.assertTrue(expedition_action(101, "depart")["ok"])
        roles = expedition_overview(101)["expedition"]["participants"]
        self.assertEqual(roles[0]["role"], "Страж")
        self.assertEqual(roles[0]["role_bonus"], "−20% урона от босса")
        self.assertEqual(roles[1]["role"], "Штурмовик")
        self.assertEqual(roles[1]["role_bonus"], "+15% урона в бою")
        for uid in (101, 102):
            expedition_action(uid, "route", "safe")
        for uid in (101, 102):
            expedition_action(uid, "hazard", "disarm")
        first = expedition_action(101, "attack")
        second = expedition_action(102, "attack")
        self.assertEqual(first["damage"], 110)  # includes the existing +10 equipped-gear bonus
        self.assertEqual(second["damage"], 126)  # +15% class passive after gear

    def test_expedition_class_skills_taunt_and_shadow_strike(self):
        from guild_expedition_service import expedition_action, expedition_overview
        created = create_guild(101, "Классовые умения")
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        from guild_expedition_service import expedition_action
        self.assertTrue(expedition_action(101, "start")["ok"])
        self.assertTrue(expedition_action(102, "join")["ok"])
        self.assertTrue(expedition_action(101, "depart")["ok"])
        db = database.connect()
        try:
            db.execute("UPDATE players SET hero='cyborg',current_hp=hp WHERE id=101")
            db.execute("UPDATE players SET hero='ninja',current_hp=hp WHERE id=102")
            db.execute("""UPDATE guild_expeditions SET status='active',stage=3,enemy_hp=1000,max_hp=1000,
                       state=? WHERE guild_id=?""",
                       ('{"turn":0,"boss_phase":1,"boss_round":0,"downed":[],"round_tactic":"guard"}',
                        created["guild_id"]))
            db.commit()
        finally:
            db.close()
        self.assertTrue(expedition_action(101, "class_skill", "taunt")["ok"])
        self.assertTrue(expedition_action(102, "class_skill", "shadow_strike")["ok"])
        self.assertEqual(expedition_action(101, "class_skill", "taunt")["error"], "expedition_class_skill_used")
        self.assertTrue(expedition_overview(102)["expedition"]["my_shadow_strike_ready"])
        first = expedition_action(101, "attack")
        self.assertTrue(first["ok"])
        second = expedition_action(102, "attack")
        self.assertTrue(second["ok"])
        self.assertGreater(second["damage"], 20)
        overview = expedition_overview(101)["expedition"]
        self.assertEqual(overview["last_boss_target_name"], "Leader")
        self.assertFalse(expedition_overview(102)["expedition"]["my_shadow_strike_ready"])

    def test_expedition_psionic_group_pulse_heals_standing_party(self):
        from guild_expedition_service import expedition_action, expedition_overview
        from database import get_player
        created = create_guild(101, "Пси-отряд")
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        from guild_expedition_service import expedition_action
        self.assertTrue(expedition_action(101, "start")["ok"])
        self.assertTrue(expedition_action(102, "join")["ok"])
        self.assertTrue(expedition_action(101, "depart")["ok"])
        db = database.connect()
        try:
            db.execute("UPDATE players SET hero='psionic',current_hp=20 WHERE id=101")
            db.execute("UPDATE players SET current_hp=30 WHERE id=102")
            db.execute("""UPDATE guild_expeditions SET status='active',stage=3,enemy_hp=500,max_hp=500,
                       state=? WHERE guild_id=?""",
                       ('{"turn":0,"boss_phase":1,"boss_round":0,"downed":[],"round_tactic":"guard"}',
                        created["guild_id"]))
            db.commit()
        finally:
            db.close()
        result = expedition_action(101, "class_skill", "group_pulse")
        self.assertTrue(result["ok"])
        self.assertGreater(get_player(101)["current_hp"], 20)
        self.assertGreater(get_player(102)["current_hp"], 30)
        self.assertTrue(expedition_overview(101)["expedition"]["my_class_skill_used"])

    def test_expedition_route_and_hazard_require_all_votes_and_use_safe_tie_break(self):
        from guild_expedition_service import expedition_action, expedition_overview
        created = create_guild(101, "Совет экспедиции")
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        self.assertTrue(expedition_action(101, "start")["ok"])
        self.assertTrue(expedition_action(102, "join")["ok"])
        self.assertTrue(expedition_action(101, "depart")["ok"])
        first = expedition_action(101, "route", "dangerous")
        self.assertEqual(first["outcome"], "vote_pending")
        self.assertEqual(expedition_overview(102)["expedition"]["stage"], 0)
        revised = expedition_action(101, "route", "safe")
        self.assertEqual(revised["votes_cast"], 1)
        self.assertEqual(expedition_action(102, "route", "dangerous")["outcome"], "vote_resolved")
        overview = expedition_overview(101)["expedition"]
        self.assertEqual(overview["stage"], 1)
        self.assertEqual(overview["route"], "safe")
        self.assertEqual(overview["reward_bonus_pct"], 0)
        self.assertEqual(expedition_action(101, "hazard", "rush")["outcome"], "vote_pending")
        self.assertEqual(expedition_overview(102)["expedition"]["stage"], 1)
        self.assertEqual(expedition_action(102, "hazard", "disarm")["outcome"], "vote_resolved")
        overview = expedition_overview(101)["expedition"]
        self.assertEqual(overview["stage"], 2)
        self.assertEqual(overview["tactic"], "disarm")
        self.assertEqual(overview["reward_bonus_pct"], 10)

    def test_final_guardian_requires_party_tactic_vote_and_assault_boosts_damage(self):
        from guild_expedition_service import expedition_action, expedition_overview
        from database import update_stats
        created = create_guild(101, "Тактический авангард")
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        update_stats(101, damage=100)
        update_stats(102, damage=100)
        self.assertTrue(expedition_action(101, "start")["ok"])
        self.assertTrue(expedition_action(102, "join")["ok"])
        self.assertTrue(expedition_action(101, "depart")["ok"])
        self.assertEqual(expedition_action(101, "route", "safe")["outcome"], "vote_pending")
        self.assertTrue(expedition_action(102, "route", "safe")["ok"])
        self.assertEqual(expedition_action(101, "hazard", "disarm")["outcome"], "vote_pending")
        self.assertTrue(expedition_action(102, "hazard", "disarm")["ok"])
        for _ in range(20):
            current = expedition_overview(101)["expedition"]
            if current["stage"] == 3:
                break
            actor = 101 if current["is_my_turn"] else 102
            self.assertTrue(expedition_action(actor, "attack")["ok"])
        self.assertEqual(expedition_action(101, "attack")["error"], "expedition_tactic_vote_required")
        self.assertEqual(expedition_action(101, "tactic", "assault")["outcome"], "vote_pending")
        self.assertEqual(expedition_overview(102)["expedition"]["tactic_votes"]["cast"], 1)
        self.assertEqual(expedition_action(102, "tactic", "assault")["outcome"], "vote_resolved")
        self.assertEqual(expedition_overview(101)["expedition"]["round_tactic"], "assault")
        actor = 101 if expedition_overview(101)["expedition"]["is_my_turn"] else 102
        attack = expedition_action(actor, "attack")
        self.assertTrue(attack["ok"])
        self.assertGreaterEqual(attack["damage"], 120)

    def test_expedition_support_heals_wards_and_rallies_the_party(self):
        from guild_expedition_service import expedition_action, expedition_overview
        from database import update_stats, update_current_hp
        create_player(103, "Support", "cyborg", 120, 100, 8)
        created = create_guild(101, "Щит разлома")
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        self.assertTrue(join_guild(103, created["guild_id"])["ok"])
        for uid in (101, 102, 103):
            update_stats(uid, damage=100)
        self.assertTrue(expedition_action(101, "start")["ok"])
        self.assertTrue(expedition_action(102, "join")["ok"])
        self.assertTrue(expedition_action(103, "join")["ok"])
        self.assertTrue(expedition_action(101, "depart")["ok"])
        for uid in (101, 102, 103):
            expedition_action(uid, "route", "safe")
        for uid in (101, 102, 103):
            expedition_action(uid, "hazard", "disarm")
        for _ in range(30):
            current = expedition_overview(101)["expedition"]
            if current["stage"] == 3:
                break
            actor = next(p["id"] for p in current["participants"] if p["id"] == current["turn_id"]) if "turn_id" in current else (
                101 if current["is_my_turn"] else 102 if expedition_overview(102)["expedition"]["is_my_turn"] else 103
            )
            self.assertTrue(expedition_action(actor, "attack")["ok"])
        self.assertEqual(expedition_overview(101)["expedition"]["stage"], 3)
        update_current_hp(102, 10)
        healed = expedition_action(101, "support", "heal:102")
        self.assertTrue(healed["ok"])
        db = database.connect()
        try:
            self.assertEqual(db.execute("SELECT current_hp FROM players WHERE id=102").fetchone()["current_hp"], 35)
        finally:
            db.close()
        ward = expedition_action(102, "support", "ward:103")
        self.assertTrue(ward["ok"])
        rally = expedition_action(103, "support", "rally")
        self.assertEqual(rally["rally_bonus_pct"], 15)
        overview = expedition_overview(101)["expedition"]
        self.assertIn(103, overview["warded"])
        self.assertEqual(overview["rally_bonus_pct"], 15)
        for uid in (101, 102, 103):
            self.assertEqual(expedition_action(uid, "tactic", "assault")["ok"], True)
        current = expedition_overview(101)["expedition"]
        actor = 101 if current["is_my_turn"] else 102 if expedition_overview(102)["expedition"]["is_my_turn"] else 103
        attack = expedition_action(actor, "attack")
        self.assertTrue(attack["ok"])
        self.assertGreaterEqual(attack["damage"], 138)
        self.assertEqual(expedition_action(103, "support", "rally")["error"], "expedition_support_used")

    def test_expedition_requires_two_guild_members_and_supports_retreat(self):
        from guild_expedition_service import expedition_action, expedition_overview
        created = create_guild(101, "Отступающий дозор")
        self.assertTrue(expedition_action(101, "start")["ok"])
        self.assertEqual(expedition_action(101, "depart")["error"], "expedition_needs_two")
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        self.assertTrue(expedition_action(102, "join")["ok"])
        self.assertTrue(expedition_action(101, "depart")["ok"])
        self.assertTrue(expedition_action(102, "retreat")["ok"])
        self.assertEqual(expedition_overview(101)["expedition"]["status"], "retreated")

    def test_rush_hazard_costs_health_and_leaving_removes_member_from_expedition(self):
        from guild_expedition_service import expedition_action, expedition_overview
        from database import get_player
        created = create_guild(101, "Испытатели разлома")
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        self.assertTrue(expedition_action(101, "start")["ok"])
        self.assertTrue(expedition_action(102, "join")["ok"])
        self.assertTrue(expedition_action(101, "depart")["ok"])
        self.assertEqual(expedition_action(102, "route", "safe")["outcome"], "vote_pending")
        self.assertEqual(expedition_action(101, "route", "safe")["outcome"], "vote_resolved")
        self.assertEqual(expedition_action(101, "hazard", "rush")["outcome"], "vote_pending")
        self.assertTrue(expedition_action(102, "hazard", "rush")["ok"])
        self.assertEqual(get_player(101)["current_hp"], 108)
        self.assertEqual(get_player(102)["current_hp"], 90)
        self.assertTrue(leave_guild(102)["ok"])
        expedition = expedition_overview(101)["expedition"]
        self.assertEqual([p["id"] for p in expedition["participants"]], [101])
        self.assertTrue(expedition["is_my_turn"])
        db = database.connect()
        try:
            self.assertEqual(db.execute(
                "SELECT COUNT(*) AS count FROM guild_expeditions WHERE guild_id=? AND status='active'",
                (created["guild_id"],),
            ).fetchone()["count"], 1)
        finally:
            db.close()


    def test_expedition_guardian_retaliates_each_round_and_enters_phase_two(self):
        from guild_expedition_service import expedition_action, expedition_overview
        from database import get_player
        created = create_guild(101, "Испытатели стража")
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        db = database.connect()
        try:
            db.execute("UPDATE players SET damage=30 WHERE id IN (101,102)")
            db.commit()
        finally:
            db.close()
        self.assertTrue(expedition_action(101, "start")["ok"])
        self.assertTrue(expedition_action(102, "join")["ok"])
        self.assertTrue(expedition_action(101, "depart")["ok"])
        self.assertEqual(expedition_action(101, "route", "safe")["outcome"], "vote_pending")
        self.assertTrue(expedition_action(102, "route", "safe")["ok"])
        self.assertEqual(expedition_action(102, "hazard", "disarm")["outcome"], "vote_pending")
        self.assertTrue(expedition_action(101, "hazard", "disarm")["ok"])
        # Defeat the intermediate guardian before testing the final guardian's phases.
        for _ in range(12):
            current = expedition_overview(101)["expedition"]
            if current["stage"] == 3:
                break
            actor = 101 if current["is_my_turn"] else 102
            self.assertTrue(self.expedition_attack(actor, expedition_action, expedition_overview)["ok"])
        self.assertEqual(expedition_overview(101)["expedition"]["stage"], 3)
        before = get_player(101)["current_hp"]
        current = expedition_overview(101)["expedition"]
        actor = 101 if current["is_my_turn"] else 102
        first = self.expedition_attack(actor, expedition_action, expedition_overview)
        self.assertTrue(first["ok"])
        self.assertEqual(expedition_overview(101)["expedition"]["boss_round"], 0)
        current = expedition_overview(101)["expedition"]
        actor = 101 if current["is_my_turn"] else 102
        second = self.expedition_attack(actor, expedition_action, expedition_overview)
        self.assertTrue(second["ok"])
        self.assertLess(get_player(101)["current_hp"], before)
        overview = expedition_overview(101)["expedition"]
        self.assertEqual(overview["boss_round"], 1)
        self.assertEqual(overview["last_boss_target_name"], "Leader")
        self.assertGreater(overview["last_boss_damage"], 0)
        self.assertEqual(overview["boss_phase"], 1)
        for _ in range(2):
            current = expedition_overview(101)["expedition"]
            actor = 101 if current["is_my_turn"] else 102
            self.assertTrue(self.expedition_attack(actor, expedition_action, expedition_overview)["ok"])
        self.assertEqual(expedition_overview(101)["expedition"]["last_boss_target_name"], "Member")
        for _ in range(20):
            current = expedition_overview(101)["expedition"]
            if current["boss_phase"] == 2 or current["status"] != "active":
                break
            actor = 101 if current["is_my_turn"] else 102
            self.assertTrue(self.expedition_attack(actor, expedition_action, expedition_overview)["ok"])
        self.assertEqual(expedition_overview(101)["expedition"]["boss_phase"], 2)

    def test_expedition_party_defeat_recovers_players_without_rewards(self):
        from guild_expedition_service import expedition_action, expedition_overview
        from database import get_player
        created = create_guild(101, "Последний рубеж")
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        db = database.connect()
        try:
            db.execute("UPDATE players SET damage=1,current_hp=1 WHERE id IN (101,102)")
            db.commit()
        finally:
            db.close()
        self.assertTrue(expedition_action(101, "start")["ok"])
        self.assertTrue(expedition_action(102, "join")["ok"])
        self.assertTrue(expedition_action(101, "depart")["ok"])
        self.assertEqual(expedition_action(101, "route", "safe")["outcome"], "vote_pending")
        self.assertTrue(expedition_action(102, "route", "safe")["ok"])
        self.assertEqual(expedition_action(102, "hazard", "disarm")["outcome"], "vote_pending")
        self.assertEqual(expedition_action(101, "hazard", "disarm")["outcome"], "vote_resolved")
        self.assertTrue(self.expedition_attack(101, expedition_action, expedition_overview)["ok"])
        first_boss_round = self.expedition_attack(102, expedition_action, expedition_overview)
        self.assertTrue(first_boss_round["ok"])
        self.assertEqual(first_boss_round["outcome"], "active")
        # The surviving member continues alone and faces the guardian's next strike.
        result = self.expedition_attack(102, expedition_action, expedition_overview)
        self.assertTrue(result["ok"])
        self.assertEqual(result["outcome"], "defeat")
        expedition = expedition_overview(101)["expedition"]
        self.assertEqual(expedition["status"], "defeated")
        self.assertEqual(set(expedition["downed"]), {101, 102})
        self.assertEqual(get_player(101)["current_hp"], 30)
        self.assertEqual(get_player(102)["current_hp"], 25)
        db = database.connect()
        try:
            guild = db.execute("SELECT treasury,guild_xp FROM guilds WHERE guild_id=?", (created["guild_id"],)).fetchone()
            self.assertEqual(guild["treasury"], 0)
            self.assertEqual(guild["guild_xp"], 0)
        finally:
            db.close()

    def test_expedition_knocked_out_member_cannot_attack(self):
        from guild_expedition_service import expedition_action, expedition_overview
        created = create_guild(101, "Проверка строя")
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        db = database.connect()
        try:
            db.execute("UPDATE players SET current_hp=1 WHERE id=101")
            db.commit()
        finally:
            db.close()
        self.assertTrue(expedition_action(101, "start")["ok"])
        self.assertTrue(expedition_action(102, "join")["ok"])
        self.assertTrue(expedition_action(101, "depart")["ok"])
        self.assertEqual(expedition_action(101, "route", "safe")["outcome"], "vote_pending")
        self.assertEqual(expedition_action(102, "route", "safe")["outcome"], "vote_resolved")
        self.assertEqual(expedition_action(102, "hazard", "disarm")["outcome"], "vote_pending")
        self.assertEqual(expedition_action(101, "hazard", "disarm")["outcome"], "vote_resolved")
        self.assertTrue(self.expedition_attack(101, expedition_action, expedition_overview)["ok"])
        self.assertTrue(expedition_action(102, "attack")["ok"])
        self.assertEqual(expedition_action(101, "attack")["error"], "expedition_player_down")

    def test_weekly_guardian_contract_completes_on_coop_boss_victory(self):
        from guild_service import start_coop_battle, join_coop_battle, attack_coop_battle
        created = create_guild(101, "Охотники на стражей")
        self.assertTrue(created["ok"])
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        self.assertTrue(start_coop_battle(101)["ok"])
        self.assertTrue(join_coop_battle(102)["ok"])
        db = database.connect()
        try:
            db.execute("UPDATE coop_battles SET enemy_hp=1 WHERE guild_id=?", (created["guild_id"],))
            db.commit()
        finally:
            db.close()
        result = attack_coop_battle(101)
        self.assertTrue(result["ok"])
        self.assertEqual(result["outcome"], "victory")
        contract = next(item for item in guild_overview(101)["guild"]["contracts"] if item["id"] == "guardian")
        self.assertTrue(contract["completed"])
        self.assertEqual(contract["progress"], 1)
        self.assertEqual(guild_overview(101)["guild"]["treasury"], 500)
        self.assertEqual(guild_overview(101)["guild"]["guild_xp"], 300)


    def test_guild_expedition_start_locks_parent_guild_row_on_postgres(self):
        import sqlite3
        from guild_expedition_service import expedition_action

        created = create_guild(101, "Сериализация экспедиций")
        self.assertTrue(created["ok"])
        statements = []

        class TrackingConnection:
            def __init__(self):
                self.inner = sqlite3.connect(database.DATABASE)
                self.inner.row_factory = sqlite3.Row
            def execute(self, query, params=()):
                if "FOR UPDATE" in query:
                    statements.append(query)
                    query = query.replace(" FOR UPDATE", "")
                return self.inner.execute(query, params)
            def commit(self):
                return self.inner.commit()
            def rollback(self):
                return self.inner.rollback()
            def close(self):
                return self.inner.close()

        with patch.object(database, "DATABASE_URL", "postgres://test"):
            with patch("guild_expedition_service.connect", side_effect=TrackingConnection):
                result = expedition_action(101, "start")
        self.assertTrue(result["ok"], result)
        self.assertTrue(any("FROM guilds WHERE guild_id=?" in q for q in statements))


    def test_guild_member_management_locks_actor_and_target_in_stable_order_on_postgres(self):
        import sqlite3
        from guild_service import manage_guild_member

        created = create_guild(101, "Порядок блокировок")
        self.assertTrue(created["ok"])
        self.assertTrue(join_guild(102, created["guild_id"])["ok"])
        self.assertTrue(manage_guild_member(101, 102, "promote")["ok"])
        statements = []

        class TrackingConnection:
            def __init__(self):
                self.inner = sqlite3.connect(database.DATABASE)
                self.inner.row_factory = sqlite3.Row
            def execute(self, query, params=()):
                if "FOR UPDATE" in query:
                    statements.append((query, params))
                    query = query.replace(" FOR UPDATE", "")
                return self.inner.execute(query, params)
            def commit(self):
                return self.inner.commit()
            def rollback(self):
                return self.inner.rollback()
            def close(self):
                return self.inner.close()

        with patch.object(database, "DATABASE_URL", "postgres://test"):
            with patch("guild_service.connect", side_effect=TrackingConnection):
                result = manage_guild_member(101, 102, "demote")
        self.assertTrue(result["ok"], result)
        lock_queries = [(q,p) for q,p in statements if "FROM guild_members" in q and "IN (" in q]
        self.assertEqual(len(lock_queries), 1)
        query, params = lock_queries[0]
        self.assertIn("ORDER BY user_id", query)
        self.assertEqual(tuple(params), (101, 102))



if __name__ == "__main__":
    unittest.main()
