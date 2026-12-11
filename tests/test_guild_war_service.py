import os
import tempfile
import time
import unittest
from unittest.mock import patch

import database
from database import create_player, init_db
from guild_service import create_guild, join_guild, manage_guild_member
from guild_war_service import _finish_expired, _settle_completed_seasons, war_action, war_overview


class GuildWarTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.patches=[patch.object(database,"DATABASE",os.path.join(self.temp.name,"wars.db")),
                      patch.object(database,"DATABASE_URL",None)]
        for p in self.patches:p.start()
        init_db()
        create_player(101,"LeaderA","cyborg",120,12,8)
        create_player(102,"MemberA","ninja",100,14,6)
        create_player(201,"LeaderB","psionic",110,10,9)
        create_player(202,"MemberB","ninja",100,14,6)
        self.a=create_guild(101,"Клинки пепла")["guild_id"]
        self.b=create_guild(201,"Стражи разлома")["guild_id"]
        self.assertTrue(join_guild(102,self.a)["ok"])
        self.assertTrue(join_guild(202,self.b)["ok"])

    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()

    def test_only_officers_can_declare_war_and_challenge_is_targeted(self):
        self.assertEqual(war_action(102,"declare",target_guild_id=self.b,territory_id="ashlands")["error"],"war_leader_only")
        result=war_action(101,"declare",target_guild_id=self.b,territory_id="ashlands")
        self.assertTrue(result["ok"])
        self.assertEqual(war_overview(202)["wars"][0]["status"],"pending")

    def test_unanswered_war_declaration_expires_and_releases_territory(self):
        first=war_action(101,"declare",target_guild_id=self.b,territory_id="frost")["war_id"]
        db=database.connect()
        db.execute("UPDATE guild_wars SET ends_at=? WHERE war_id=?",(int(time.time())-1,first))
        db.commit();db.close()
        second=war_action(201,"declare",target_guild_id=self.a,territory_id="frost")
        self.assertTrue(second["ok"],second)
        db=database.connect()
        status=db.execute("SELECT status FROM guild_wars WHERE war_id=?",(first,)).fetchone()["status"]
        db.close()
        self.assertEqual(status,"expired")

    def test_expired_pending_war_cannot_be_accepted(self):
        war=war_action(101,"declare",target_guild_id=self.b,territory_id="solar")["war_id"]
        db=database.connect()
        db.execute("UPDATE guild_wars SET ends_at=? WHERE war_id=?",(int(time.time())-1,war))
        db.commit();db.close()
        result=war_action(201,"accept",war_id=war)
        self.assertEqual(result["error"],"war_response_unavailable")
        db=database.connect()
        status=db.execute("SELECT status FROM guild_wars WHERE war_id=?",(war,)).fetchone()["status"]
        db.close()
        self.assertEqual(status,"expired")

    def test_war_accept_and_each_member_can_contribute_once(self):
        war=war_action(101,"declare",target_guild_id=self.b,territory_id="ashlands")["war_id"]
        self.assertTrue(war_action(201,"accept",war_id=war)["ok"])
        first=war_action(101,"attack",war_id=war)
        self.assertTrue(first["ok"])
        self.assertEqual(war_action(101,"attack",war_id=war)["error"],"war_action_used")
        second=war_action(102,"attack",war_id=war)
        self.assertTrue(second["ok"])
        self.assertTrue(war_action(202,"attack",war_id=war)["ok"])
        self.assertEqual(war_overview(101)["wars"][0]["attacker_score"],first["score_added"]+second["score_added"])


    def test_declaration_locks_territory_row_on_postgres(self):
        import sqlite3
        from unittest.mock import patch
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
            with patch("guild_war_service.connect", side_effect=TrackingConnection):
                result = war_action(101, "declare", target_guild_id=self.b, territory_id="rift")
        self.assertTrue(result["ok"], result)
        self.assertTrue(any("guild_territories" in query for query in statements))

    def test_territory_under_siege_cannot_be_challenged_twice(self):
        self.assertTrue(war_action(101,"declare",target_guild_id=self.b,territory_id="sunken")["ok"])
        self.assertEqual(war_action(201,"declare",target_guild_id=self.a,territory_id="sunken")["error"],"territory_under_siege")

    def test_expired_war_settles_once_and_awards_territory(self):
        war=war_action(101,"declare",target_guild_id=self.b,territory_id="solar")["war_id"]
        war_action(201,"accept",war_id=war)
        db=database.connect()
        db.execute("UPDATE guild_wars SET attacker_score=500,defender_score=100,ends_at=? WHERE war_id=?",(int(time.time())-1,war))
        db.commit();db.close()
        overview=war_overview(101)
        self.assertEqual(overview["territories"][2]["owner_guild_id"],self.a)
        db=database.connect()
        guild=db.execute("SELECT treasury,guild_xp FROM guilds WHERE guild_id=?",(self.a,)).fetchone()
        self.assertEqual((guild["treasury"],guild["guild_xp"]),(300,250))
        season = db.execute("SELECT points,territory_wins FROM guild_season_scores WHERE guild_id=?",(self.a,)).fetchone()
        self.assertEqual((season["points"],season["territory_wins"]),(100,1))
        db.close()
        war_overview(101)
        db=database.connect()
        guild=db.execute("SELECT treasury,guild_xp FROM guilds WHERE guild_id=?",(self.a,)).fetchone()
        self.assertEqual((guild["treasury"],guild["guild_xp"]),(300,250))
        db.close()

    def test_season_settlement_requires_successful_claim_before_rewards(self):
        class Cursor:
            def __init__(self, rows=None, row=None, rowcount=0):
                self.rows = rows or []
                self.row = row
                self.rowcount = rowcount
            def fetchall(self):
                return self.rows
            def fetchone(self):
                return self.row

        class LostClaimConnection:
            def __init__(self):
                self.statements = []
            def execute(self, query, params=()):
                self.statements.append(query)
                if query.startswith("SELECT DISTINCT season_key"):
                    return Cursor(rows=[{"season_key": "2020-S1"}])
                if query.startswith("SELECT 1 FROM guild_season_settlements"):
                    return Cursor(row=None)
                if query.startswith("INSERT INTO guild_season_settlements"):
                    return Cursor(rowcount=0)
                return Cursor()

        db = LostClaimConnection()
        _settle_completed_seasons(db, int(time.time()))
        self.assertTrue(any("INSERT INTO guild_season_settlements" in q for q in db.statements))
        self.assertFalse(any("INSERT INTO guild_season_rewards" in q for q in db.statements))
        self.assertFalse(any("UPDATE guilds SET treasury" in q for q in db.statements))

    def test_expired_war_settlement_requires_successful_claim_before_rewards(self):
        class Cursor:
            rowcount = 0

        class LostClaimConnection:
            def __init__(self):
                self.statements = []
            def execute(self, query, params=()):
                self.statements.append(query)
                return Cursor()

        db = LostClaimConnection()
        war = {
            "status": "active",
            "ends_at": int(time.time()) - 1,
            "attacker_score": 500,
            "defender_score": 100,
            "attacker_guild_id": self.a,
            "defender_guild_id": self.b,
            "territory_id": "solar",
            "war_id": "a" * 32,
        }
        _finish_expired(db, war, int(time.time()))
        self.assertEqual(len(db.statements), 1)
        self.assertIn("status='active' AND ends_at<=?", db.statements[0])

    def test_tie_defends_territory(self):
        war=war_action(101,"declare",target_guild_id=self.b,territory_id="rift")["war_id"]
        war_action(201,"accept",war_id=war)
        db=database.connect()
        db.execute("UPDATE guild_wars SET ends_at=? WHERE war_id=?",(int(time.time())-1,war))
        db.commit();db.close()
        self.assertEqual(war_overview(101)["territories"][4]["owner_guild_id"],self.b)

    def test_owned_territories_boost_normal_pve_rewards(self):
        db=database.connect()
        db.execute("UPDATE guild_territories SET owner_guild_id=? WHERE territory_id IN ('ashlands','sunken','solar')",(self.a,))
        db.commit();db.close()
        database.add_reward(102,100,100)
        db=database.connect()
        player=db.execute("SELECT xp,credits FROM players WHERE id=102").fetchone()
        db.close()
        self.assertEqual((player["xp"],player["credits"]),(106,106))
        self.assertEqual(war_overview(102)["regional_control"]["credits_percent"],6)

    def test_season_top_three_rewards_settle_once(self):
        db=database.connect()
        current=time.gmtime()
        old_year=current.tm_year-1
        season=f"{old_year}-S4"
        db.execute("INSERT INTO guild_season_scores(season_key,guild_id,points,updated_at) VALUES(?,?,?,?)",(season,self.a,300,1))
        db.execute("INSERT INTO guild_season_scores(season_key,guild_id,points,updated_at) VALUES(?,?,?,?)",(season,self.b,200,2))
        before=db.execute("SELECT treasury,guild_xp FROM guilds WHERE guild_id=?",(self.a,)).fetchone()
        db.commit();db.close()
        overview=war_overview(101)
        db=database.connect()
        reward=db.execute("SELECT rank,treasury_reward,xp_reward FROM guild_season_rewards WHERE season_key=? AND guild_id=?",(season,self.a)).fetchone()
        after=db.execute("SELECT treasury,guild_xp FROM guilds WHERE guild_id=?",(self.a,)).fetchone()
        settlement=db.execute("SELECT participant_count FROM guild_season_settlements WHERE season_key=?",(season,)).fetchone()
        db.close()
        self.assertEqual((reward["rank"],reward["treasury_reward"],reward["xp_reward"]),(1,1500,750))
        self.assertEqual((after["treasury"]-before["treasury"],after["guild_xp"]-before["guild_xp"]),(1500,750))
        self.assertEqual(settlement["participant_count"],2)
        war_overview(101)
        db=database.connect()
        after_again=db.execute("SELECT treasury,guild_xp FROM guilds WHERE guild_id=?",(self.a,)).fetchone()
        db.close()
        self.assertEqual((after_again["treasury"],after_again["guild_xp"]),(after["treasury"],after["guild_xp"]))

    def test_contributions_add_season_points_and_ranking(self):
        war=war_action(101,"declare",target_guild_id=self.b,territory_id="ashlands")["war_id"]
        war_action(201,"accept",war_id=war)
        contribution=war_action(101,"attack",war_id=war)
        overview=war_overview(101)
        self.assertEqual(overview["season"]["key"],time.strftime("%Y-S",time.gmtime()) + str((time.gmtime().tm_mon-1)//3+1))
        self.assertEqual(overview["season"]["ranking"][0]["guild_id"],self.a)
        self.assertGreaterEqual(overview["season"]["ranking"][0]["points"],max(1,contribution["score_added"]//10))
        self.assertEqual(overview["regional_control"]["owned_territories"],0)



if __name__=="__main__":
    unittest.main()
