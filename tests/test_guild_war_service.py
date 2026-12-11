import os
import tempfile
import time
import unittest
from unittest.mock import patch

import database
from database import create_player, init_db
from guild_service import create_guild, join_guild, manage_guild_member
from guild_war_service import war_action, war_overview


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

    def test_tie_defends_territory(self):
        war=war_action(101,"declare",target_guild_id=self.b,territory_id="rift")["war_id"]
        war_action(201,"accept",war_id=war)
        db=database.connect()
        db.execute("UPDATE guild_wars SET ends_at=? WHERE war_id=?",(int(time.time())-1,war))
        db.commit();db.close()
        self.assertEqual(war_overview(101)["territories"][4]["owner_guild_id"],self.b)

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
