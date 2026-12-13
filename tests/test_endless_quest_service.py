import unittest
from unittest.mock import patch

from endless_quest_service import NPC_JOBS, handle_endless_job, parse_active_job


class EndlessQuestServiceTests(unittest.TestCase):
    def setUp(self):
        self.progress = {
            "scene": 0,
            "completed": False,
            "flags": ["quest_archive_done"],
        }

    def test_offer_is_repeatable_and_does_not_persist_before_acceptance(self):
        with patch("endless_quest_service.get_player", return_value={"level": 1}), patch(
            "endless_quest_service.set_story_progress"
        ) as save:
            offer = handle_endless_job(42, "marta", self.progress, "offer")
        self.assertEqual(offer["status"], "quest_offer")
        self.assertEqual({choice["id"] for choice in offer["choices"]}, {"accept", "decline"})
        save.assert_not_called()

    def test_accept_persists_unique_job_instance(self):
        with patch("endless_quest_service.get_player", return_value={"level": 1}), patch(
            "endless_quest_service.set_story_progress"
        ) as save:
            accepted = handle_endless_job(42, "marta", self.progress, "accept")
        self.assertEqual(accepted["status"], "quest_started")
        flags = save.call_args.args[2]
        active = next(flag for flag in flags if flag.startswith("endless_job_active:marta:"))
        parsed = parse_active_job(active)
        self.assertEqual(parsed["serial"], 1)
        self.assertNotEqual((parsed["x"], parsed["y"]), (0, 0))

    def test_searching_target_and_returning_claims_reward_once(self):
        active_flag = "endless_job_active:marta:3:4:-2"
        progress = {
            **self.progress,
            "flags": self.progress["flags"] + [active_flag, "world_found_4_-2"],
        }
        with patch("endless_quest_service.get_player", return_value={"level": 11}), patch(
            "endless_quest_service.grant_reward_once", return_value=True
        ) as reward:
            result = handle_endless_job(42, "marta", progress, "offer")
        self.assertEqual(result["status"], "quest_completed")
        reward.assert_called_once_with(
            42, "endless_job_done:marta:3", 41, 29,
            remove_flags=[active_flag],
        )

    def test_completed_instance_advances_to_a_new_serial(self):
        flags = self.progress["flags"] + ["endless_job_done:marta:1"]
        progress = {**self.progress, "flags": flags}
        with patch("endless_quest_service.get_player", return_value={"level": 1}), patch(
            "endless_quest_service.set_story_progress"
        ) as save:
            result = handle_endless_job(42, "marta", progress, "accept")
        self.assertEqual(result["status"], "quest_started")
        active = next(flag for flag in save.call_args.args[2]
                      if flag.startswith("endless_job_active:marta:"))
        self.assertEqual(parse_active_job(active)["serial"], 2)

    def test_job_rotation_includes_hunting_gathering_and_real_escort(self):
        from endless_quest_service import _make_job
        with patch("endless_quest_service.get_inventory", return_value=[]):
            jobs = [
                _make_job(42, "marta", serial, self.progress["flags"], 1)
                for serial in range(1, 7)
            ]
        self.assertEqual([job["kind"] for job in jobs], [
            "explore", "hunt", "gather", "delivery", "patrol", "escort"
        ])
        self.assertEqual(len(jobs[2]["targets"]), 2)
        self.assertEqual(len(jobs[4]["targets"]), 2)
        self.assertEqual(len(jobs[5]["targets"]), 1)
        from world import region_for_coordinates
        self.assertEqual(region_for_coordinates(*jobs[5]["targets"][0])["id"],
                         region_for_coordinates(*NPC_JOBS["marta"]["position"])["id"])
        self.assertIsNotNone(jobs[3]["item"])

    def test_escort_progress_requires_the_follower_to_reach_the_destination(self):
        from endless_quest_service import _job_progress
        job = {"npc_id": "marta", "serial": 6, "kind": "escort", "x": 4, "y": 2}
        self.assertEqual(_job_progress(42, job, []), (0, 1))
        self.assertEqual(_job_progress(42, job, ["endless_escort_arrived:marta:6"]), (1, 1))

    def test_accepting_escort_persists_follower_position(self):
        flags = self.progress["flags"] + [
            "endless_job_done:marta:1", "endless_job_done:marta:2",
            "endless_job_done:marta:3", "endless_job_done:marta:4",
            "endless_job_done:marta:5",
        ]
        progress = {**self.progress, "flags": flags}
        with patch("endless_quest_service.get_player", return_value={"level": 1}), patch(
            "endless_quest_service.set_story_progress"
        ) as save:
            result = handle_endless_job(42, "marta", progress, "accept")
        self.assertEqual(result["status"], "quest_started")
        saved_flags = save.call_args.args[2]
        self.assertTrue(any(flag.startswith("endless_escort_position:marta:6:") for flag in saved_flags))

    def test_hunt_progress_counts_distinct_world_battle_markers(self):
        from endless_quest_service import _job_progress
        job = {"npc_id": "marta", "serial": 2, "kind": "hunt"}
        flags = [
            "endless_hunt_progress:marta:2:world_event_seen_1_2_0",
            "endless_hunt_progress:marta:2:world_event_seen_2_3_0",
        ]
        self.assertEqual(_job_progress(None, job, flags), (2, 2))

    def test_gather_delivery_and_patrol_progress_follow_searched_tiles(self):
        from endless_quest_service import _job_progress
        gather = {"kind": "gather", "targets": [(2, -1), (3, -1)]}
        self.assertEqual(_job_progress(None, gather, []), (0, 2))
        self.assertEqual(_job_progress(None, gather, ["world_found_2_-1"]), (1, 2))
        delivery = {"kind": "delivery", "x": 2, "y": -1}
        self.assertEqual(_job_progress(None, delivery, []), (0, 1))
        self.assertEqual(_job_progress(None, delivery, ["world_found_2_-1"]), (1, 1))
        patrol = {"kind": "patrol", "targets": [(1, 1), (2, 2)]}
        self.assertEqual(_job_progress(None, patrol, ["world_found_1_1"]), (1, 2))
        self.assertEqual(_job_progress(None, patrol, [
            "world_found_1_1", "world_found_2_2"
        ]), (2, 2))

    def test_patrol_contract_flag_round_trips_both_checkpoints(self):
        from endless_quest_service import parse_active_job
        job = parse_active_job(
            "endless_job_active:marta:4:patrol:1:2:3:4::0"
        )
        self.assertEqual(job["kind"], "patrol")
        self.assertEqual(job["targets"], [(1, 2), (3, 4)])

    def test_hunt_victory_marker_is_only_created_for_active_hunt_contract(self):
        from endless_quest_service import record_endless_hunt_progress
        active = "endless_job_active:marta:2:hunt:0:0:0:0::0"
        with patch("endless_quest_service.get_story_progress",
                   return_value={"flags": [active]}):
            markers = record_endless_hunt_progress(42, "world_event_seen_4_2_1")
        self.assertEqual(markers, [
            "endless_hunt_progress:marta:2:world_event_seen_4_2_1"
        ])

    def test_replayed_reward_marker_never_grants_a_second_reward(self):
        active_flag = "endless_job_active:marta:2:3:3"
        progress = {
            **self.progress,
            "flags": self.progress["flags"] + [active_flag, "world_found_3_3"],
        }
        with patch("endless_quest_service.get_player", return_value={"level": 1}), patch(
            "endless_quest_service.grant_reward_once", return_value=False
        ) as reward:
            result = handle_endless_job(42, "marta", progress)
        self.assertEqual(result["status"], "quest_done")
        reward.assert_called_once()


if __name__ == "__main__":
    unittest.main()
