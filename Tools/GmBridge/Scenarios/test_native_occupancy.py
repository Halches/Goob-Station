"""Regressions for authoritative room occupancy when client PVS is incomplete."""
import copy
import importlib
import importlib.util
import math
from pathlib import Path
import re
import sys
import unittest


sys.path.insert(0, str(Path(__file__).parent))


def snapshot(**updates):
    result = {"grid": "7", "map": "11", "mapId": "4", "rotation": 0,
              "worldX": 10, "worldY": -4, "tileSize": 1, "entities": [],
              "tiles": [{"x": x, "y": y, "space": False}
                        for x in range(5) for y in range(5)]}
    result.update(updates)
    return result


def occupant(uid="1001", **updates):
    result = {"GridUid": "700", "LocalPosition": "2.5,0.5", "Anchored": True,
              "NetEntity": "9001", "EntityPrototype/ID": "Airlock", "Door/State": "Closed",
              "Airtight/AirBlocked": True}
    result.update(updates)
    return uid, result


class NativeClient:
    """Replace the Windows pipe only; native field and journal shapes stay intact."""
    session = "observed-session"
    timeout = .015

    def __init__(self, objects=(), mode=None, actor=None, other_grid=None, grid_state=None, grid_after=None):
        self.objects = dict(objects)
        self.mode, self.other_grid = mode, other_grid
        self.actor = actor or {"entity": "44", "parent": "7", "grid": "7", "map": "4",
                               "localX": 2.5, "localY": 2.5}
        self.commands, self.mutations, self.paths = [], [], []
        self.status_calls = 0
        self.cursor = 40
        self.grid_reads, self.wait_timeouts = 0, []
        self.grid_state = {"Physics/LinearVelocity": "0,0", "Physics/AngularVelocity": 0,
                           "Transform/LocalPosition": "10,-4", "Transform/LocalRotation": "0 rad"}
        self.grid_state.update(grid_state or {})
        self.grid_after = dict(self.grid_state)
        self.grid_after.update(grid_after or {})

    def server_uid(self, entity):
        if entity != "7":
            raise AssertionError("Only the selected grid needs a server UID")
        return "700"

    def call(self, op, **fields):
        if op == "status":
            self.status_calls += 1
            return {"session": "changed" if self.mode == "session" and self.status_calls > 1 else self.session,
                    "connected": True, "permitted": True, "paused": False, "cursor": self.cursor}
        if op == "entity":
            return self.actor
        if op == "map.read":
            if fields["grid"] != "8" or fields["bounds"] != [0, 0, 0, 0]:
                raise AssertionError("Unexpected grid transform query")
            return self.other_grid
        if op == "console":
            self.commands.append(fields["command"])
            if fields.get("remote") is not True:
                raise AssertionError("Occupancy must query the native server console")
            return {"after": self.cursor, "dispatched": True}
        if op == "wait":
            self.wait_timeouts.append(fields.get("timeoutMs"))
            markers = re.findall(r's "([^"]+)"', self.commands[-1])
            begin, end = markers[0], markers[-1]
            lines = [begin, *self.objects, str(len(self.objects)), end]
            if self.mode == "count":
                lines[-2] = "77"
            elif self.mode == "duplicate":
                lines.insert(1, begin)
            elif self.mode == "truncated":
                lines.pop()
            elif self.mode == "error":
                lines.insert(1, "Unknown command: nearby")
            elif self.mode == "bad_uid":
                lines.insert(1, "not-a-uid")
            elif self.mode == "reported_error":
                lines = [begin, "native query denied", end]
            events = [{"id": self.cursor + i + 1, "kind": "console",
                       "data": {"text": line, "local": False,
                                "reportedError": self.mode == "reported_error" and i == 1}}
                      for i, line in enumerate(lines)]
            if self.mode == "no_response":
                events = []
            return {"cursor": self.cursor + len(events), "resyncRequired": self.mode == "resync",
                    "events": events}
        self.mutations.append(op)
        raise AssertionError("Occupancy must never change game state: " + op)

    def read_many(self, paths):
        self.paths.extend(paths)
        if paths and all(path.startswith("/entity/700/") for path in paths):
            self.grid_reads += 1
            state = self.grid_state if self.grid_reads == 1 else self.grid_after
            return {path: state.get(path.removeprefix("/entity/700/")) for path in paths}
        fields = {"Transform/GridUid": "GridUid", "Transform/LocalPosition": "LocalPosition",
                  "Transform/Anchored": "Anchored", "MetaData/NetEntity": "NetEntity",
                  "MetaData/EntityPrototype/ID": "EntityPrototype/ID",
                  "Door/State": "Door/State", "Airtight/AirBlocked": "Airtight/AirBlocked"}
        values = {}
        for path in paths:
            match = re.fullmatch(r"/entity/(\d+)/(.*)", path)
            if not match:
                raise AssertionError("Malformed native VV path: " + path)
            values[path] = self.objects[match[1]][fields[match[2]]]
        if self.mode == "session_after_vv":
            self.session = "changed-during-vv"
        return values


class AuthoritativeOccupancyTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec("native_occupancy"),
                             "Authoritative native occupancy has not been implemented")
        self.module = importlib.import_module("native_occupancy")

    def read(self, client, source=None):
        return self.module.authoritative_snapshot(client, source or snapshot(), [0, 0, 4, 4])

    def test_untransmitted_original_door_prevents_a_duplicate_wall(self):
        from repair_room import plan_repair
        client = NativeClient([occupant()])
        source = snapshot()
        original = copy.deepcopy(source)
        result = self.read(client, source)
        self.assertEqual(source, original)
        self.assertEqual(result["entities"][0]["entity"], "9001")
        self.assertEqual(plan_repair(result, [0, 0, 4, 4])["doors"], ["9001"])
        self.assertNotIn({"x": 2.5, "y": .5}, plan_repair(result, [0, 0, 4, 4])["walls"])
        self.assertEqual(client.mutations, [])

    def test_existing_window_and_machine_are_preserved_without_client_components(self):
        from repair_room import plan_repair
        client = NativeClient([
            occupant("1001", **{"EntityPrototype/ID": "Window", "Door/State": None,
                                 "Airtight/AirBlocked": False}),
            occupant("1002", **{"LocalPosition": "4.5,2.5", "NetEntity": "9002",
                                 "EntityPrototype/ID": None, "Door/State": None,
                                 "Airtight/AirBlocked": None}),
        ])
        result = self.read(client)
        plan = plan_repair(result, [0, 0, 4, 4])
        self.assertNotIn({"x": 2.5, "y": .5}, plan["walls"])
        self.assertNotIn({"x": 4.5, "y": 2.5}, plan["walls"])
        self.assertEqual(plan["obstacles"], ["9002"])

    def test_only_selected_grid_anchored_boundary_entities_are_returned(self):
        client = NativeClient([
            occupant(),
            occupant("1002", **{"LocalPosition": "2.5,2.5", "NetEntity": "9002"}),
            occupant("1003", **{"LocalPosition": "5.5,0.5", "NetEntity": "9003"}),
            occupant("1004", **{"GridUid": "701", "NetEntity": "9004"}),
            occupant("1005", **{"Anchored": False, "NetEntity": "9005"}),
        ])
        result = self.read(client)
        self.assertEqual([e["entity"] for e in result["entities"]], ["9001"])

    def test_corrupted_or_truncated_journal_never_proves_empty_boundary(self):
        for mode in ("count", "duplicate", "truncated", "error", "reported_error", "bad_uid", "resync", "session", "session_after_vv", "no_response"):
            with self.subTest(mode=mode):
                client = NativeClient([occupant()], mode=mode)
                with self.assertRaises(self.module.OccupancyError):
                    self.read(client)
                self.assertEqual(client.mutations, [])

    def test_more_than_512_candidates_is_rejected_before_vv_reads(self):
        client = NativeClient([occupant(str(1000 + n), NetEntity=str(9000 + n)) for n in range(513)])
        with self.assertRaises(self.module.OccupancyError):
            self.read(client)
        self.assertTrue(all(path.startswith("/entity/700/") for path in client.paths))

    def test_unknown_or_nonfinite_authoritative_coordinates_fail_closed(self):
        for value in (None, "NaN,1", "Infinity,1", "garbage", "1,2,3"):
            with self.subTest(position=value):
                client = NativeClient([occupant(LocalPosition=value)])
                with self.assertRaises(self.module.OccupancyError):
                    self.read(client)

    def test_rotated_grid_query_covers_world_corners_from_map_attached_actor(self):
        client = NativeClient(actor={"entity": "44", "parent": "11", "grid": None,
                                     "map": "4", "localX": 10, "localY": -4},
                              grid_state={"Transform/LocalRotation": f"{math.pi / 2} rad"})
        self.read(client, snapshot(rotation=math.pi / 2))
        radius = float(re.search(r"nearby ([0-9.eE+-]+)", client.commands[0])[1])
        self.assertGreaterEqual(radius, math.sqrt(50))
        self.assertLess(radius, 10)

    def test_actor_on_other_rotated_grid_uses_its_world_transform(self):
        client = NativeClient(actor={"entity": "44", "parent": "8", "grid": "8",
                                     "map": "4", "localX": 2, "localY": 1},
                              other_grid={"worldX": 7, "worldY": -6, "rotation": math.pi / 2,
                                          "map": "11", "mapId": "4", "tileSize": 1})
        self.read(client)
        radius = float(re.search(r"nearby ([0-9.eE+-]+)", client.commands[0])[1])
        self.assertGreaterEqual(radius, math.sqrt(106))
        self.assertLess(radius, 13)

    def test_wrong_map_or_excessive_radius_is_rejected_before_console(self):
        for actor in ({"entity": "44", "parent": "11", "grid": None, "map": "8", "localX": 10, "localY": -4},
                      {"entity": "44", "parent": "11", "grid": None, "map": "4", "localX": 1000, "localY": -4}):
            with self.subTest(actor=actor):
                client = NativeClient(actor=actor)
                with self.assertRaises(self.module.OccupancyError):
                    self.read(client)
                self.assertEqual(client.commands, [])

    def test_missing_or_moving_target_is_rejected_before_console(self):
        for field, value in (("Physics/LinearVelocity", "0.02,0"),
                             ("Physics/AngularVelocity", .002),
                             ("Physics/LinearVelocity", None),
                             ("Physics/AngularVelocity", None),
                             ("Transform/LocalPosition", None),
                             ("Transform/LocalRotation", None)):
            with self.subTest(field=field, value=value):
                client = NativeClient([occupant()], grid_state={field: value})
                with self.assertRaises(self.module.OccupancyError):
                    self.read(client)
                self.assertEqual(client.commands, [])

    def test_motion_or_transform_change_during_query_cannot_prove_occupancy(self):
        for field, value in (("Physics/LinearVelocity", "0.02,0"),
                             ("Physics/AngularVelocity", .002),
                             ("Transform/LocalPosition", "10.1,-4"),
                             ("Transform/LocalRotation", "0.01 rad")):
            with self.subTest(field=field):
                client = NativeClient([occupant()], grid_after={field: value})
                with self.assertRaises(self.module.OccupancyError):
                    self.read(client)

    def test_grid_must_match_transmitted_transform_before_query(self):
        client = NativeClient([occupant()], grid_state={"Transform/LocalPosition": "11,-4"})
        with self.assertRaises(self.module.OccupancyError):
            self.read(client)
        self.assertEqual(client.commands, [])

    def test_lost_marker_uses_short_native_waits(self):
        client = NativeClient(mode="no_response")
        with self.assertRaises(self.module.OccupancyError):
            self.read(client)
        self.assertTrue(client.wait_timeouts)
        self.assertTrue(all(value is not None and 0 <= value <= 250 for value in client.wait_timeouts))

    def test_authoritative_query_must_include_visible_boundary_entities(self):
        source = snapshot(entities=[{"entity": "9002", "anchored": True, "x": 4.5, "y": 2.5}])
        client = NativeClient([occupant()])
        with self.assertRaises(self.module.OccupancyError):
            self.read(client, source)

    def test_visible_interior_entities_do_not_require_boundary_coverage(self):
        source = snapshot(entities=[{"entity": "9002", "anchored": True, "x": 2.5, "y": 2.5}])
        self.assertEqual(self.read(NativeClient([occupant()]), source)["entities"][0]["entity"], "9001")


if __name__ == "__main__":
    unittest.main()
