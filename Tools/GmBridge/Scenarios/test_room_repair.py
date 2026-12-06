import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).with_name("repair_room.py")


def room_snapshot():
    tiles = [{"x": x, "y": y, "id": "Plating", "typeId": 200, "space": False}
             for x in range(5) for y in range(5)]
    tiles[12].update(id="Lattice", typeId=194, space=True)
    entities = []
    for tile in tiles:
        x, y = tile["x"], tile["y"]
        if x not in (0, 4) and y not in (0, 4):
            continue
        if (x, y) == (4, 2):  # A genuinely missing exterior wall.
            continue
        door = (x, y) == (2, 0)
        entities.append({"entity": str(100 + x * 5 + y), "x": x + .5, "y": y + .5,
                         "prototype": "Airlock" if door else "WallSolid", "anchored": True,
                         "components": ["DoorComponent"] if door else ["AirtightComponent"]})
    return {"grid": "7", "map": "4", "tiles": tiles, "entities": entities}


class RepairPlanCliTests(unittest.TestCase):
    def run_plan(self, snapshot, *extra):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "snapshot.json"
            path.write_text(json.dumps(snapshot), encoding="utf-8")
            result = subprocess.run([sys.executable, str(SCRIPT), "--offline-plan", str(path),
                                     "--bounds", "0", "0", "4", "4", *extra],
                                    capture_output=True, text=True, encoding="utf-8")
        return result

    def plan(self, snapshot, *extra):
        result = self.run_plan(snapshot, *extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_nonempty_lattice_is_repaired_and_door_is_preserved(self):
        plan = self.plan(room_snapshot())
        self.assertEqual(plan["floors"], [{"x": 2.5, "y": 2.5}])
        self.assertEqual(plan["walls"], [{"x": 4.5, "y": 2.5}])
        self.assertEqual(plan["doors"], ["110"])

    def test_intact_floor_and_wall_are_not_duplicated(self):
        snapshot = room_snapshot()
        snapshot["tiles"][12].update(id="Plating", typeId=200, space=False)
        snapshot["entities"].append({"entity": "999", "x": 4.5, "y": 2.5,
                                     "prototype": "WallSolid", "anchored": True,
                                     "components": ["AirtightComponent"]})
        plan = self.plan(snapshot)
        self.assertEqual(plan["floors"], [])
        self.assertEqual(plan["walls"], [])

    def test_untransmitted_cell_prevents_partial_plan(self):
        snapshot = room_snapshot()
        snapshot["tiles"].pop()
        result = self.run_plan(snapshot)
        self.assertEqual(result.returncode, 2)
        self.assertIn("incomplete", result.stderr)

    def test_boundary_machine_is_not_replaced_by_a_wall(self):
        snapshot = room_snapshot()
        snapshot["entities"].append({"entity": "888", "x": 4.5, "y": 2.5,
                                     "prototype": "Vendor", "anchored": True,
                                     "components": ["VendingMachineComponent"]})
        plan = self.plan(snapshot)
        self.assertEqual(plan["walls"], [])
        self.assertEqual(plan["obstacles"], ["888"])


class AirTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(SCRIPT.parent))
        import repair_room
        cls.room = repair_room

    def test_normal_air_vector_has_correct_pressure_and_fraction(self):
        gas = {"slots": 16, "oxygenIndex": 0, "nitrogenIndex": 1, "gasConstant": 8.314462618}
        fields = self.room.air_fields({"volume": 2500, "immutable": False}, gas)
        moles = json.loads(fields["Moles"])
        self.assertEqual(len(moles), 16)
        self.assertAlmostEqual(moles[0] / sum(moles), .21)
        pressure = sum(moles) * gas["gasConstant"] * float(fields["Temperature"]) / 2500
        self.assertAlmostEqual(pressure, 101.325)
        self.assertEqual(fields["Temperature"], "293.15")

    def test_immutable_space_is_never_filled(self):
        with self.assertRaisesRegex(self.room.RepairError, "immutable"):
            self.room.air_fields({"volume": 2500, "immutable": True}, {})

    def test_string_null_wall_is_not_counted_as_room_air(self):
        room = self.room
        class Client:
            def read_many(self, paths):
                result = {}
                for p in paths:
                    center = "[(2,2)]" in p
                    result[p] = ({"volume": 2500, "immutable": False} if center else None) if p.endswith("/Air") else ("All" if center else "Invalid") if p.endswith("/AdjacentBits") else False
                return result
        result = room.connected_room(Client(), "100", [2, 2], [0, 0, 4, 4])
        self.assertEqual(list(result), [(2, 2)])
        self.assertIsNone(room.native("null"))

    def test_missing_atmos_data_is_not_mistaken_for_an_airtight_wall(self):
        room = self.room
        class Client:
            def read_many(self, paths):
                result = {}
                for p in paths:
                    if "[(2,2)]" not in p:
                        result[p] = None
                    elif p.endswith("/Air"):
                        result[p] = {"volume": 2500, "immutable": False}
                    elif p.endswith("/AdjacentBits"):
                        result[p] = "All"
                    else:
                        result[p] = False
                return result
        with self.assertRaisesRegex(room.RepairError, "unavailable"):
            room.connected_room(Client(), "100", [2, 2], [0, 0, 4, 4])

    def test_large_room_uses_frontiers_instead_of_one_request_per_tile(self):
        import re
        room = self.room
        class Client:
            calls = 0
            def read_many(self, paths):
                self.calls += 1
                result = {}
                for p in paths:
                    x, y = map(int, re.search(r"\[\((-?\d+),(-?\d+)\)\]", p).groups())
                    if p.endswith("/Air"):
                        result[p] = {"volume": 2500, "immutable": False}
                    elif p.endswith("/MapAtmosphere"):
                        result[p] = False
                    else:
                        result[p] = (1 if y < 25 else 0) | (2 if y > 1 else 0) | (4 if x < 25 else 0) | (8 if x > 1 else 0)
                return result
        client = Client()
        result = room.connected_room(client, "100", [13, 13], [0, 0, 26, 26])
        self.assertEqual(len(result), 625)
        self.assertLessEqual(client.calls, 25)

    def test_native_uid_resolution_does_not_use_wire_converted_owner(self):
        room = self.room
        class Client(room.GmClient):
            def __init__(self):
                self.closed = []
            def call(self, op, **args):
                if op == "vv.open" and "entity" in args:
                    return {"handle": "component"}
                if op == "vv.data":
                    return [{"members": [{"name": "Owner", "index": 19, "value": {"type": "NetEntity", "text": "999"}}]}]
                if op == "vv.open":
                    return {"handle": "owner", "text": "123"}
                if op == "vv.read":
                    self.path = args["path"]
                    return "999\r\n"
                self.closed.append(args["handle"])
        client = Client()
        self.assertEqual(client.server_uid("999"), "123")
        self.assertEqual(client.path, "/entity/123/MetaData/NetEntity")
        self.assertEqual(client.closed, ["owner", "component"])

    def test_final_seal_is_checked_even_while_pressure_still_looks_normal(self):
        room = self.room
        snapshot = room_snapshot()
        snapshot["tiles"][12].update(id="Plating", typeId=200, space=False)
        snapshot["entities"].append({"entity": "999", "x": 4.5, "y": 2.5,
                                     "prototype": "WallSolid", "anchored": True,
                                     "components": ["AirtightComponent"]})
        snapshot["gas"] = {"slots": 16, "oxygenIndex": 0, "nitrogenIndex": 1, "gasConstant": 8.314462618}
        class Client:
            calls, receipts, wrote = 0, [], False
            def server_uid(self, grid):
                return "100"
            def call(self, op, **args):
                if op == "map.read":
                    return snapshot
                if op == "vv.writeMany":
                    self.wrote = True
            def read_many(self, paths):
                result = {}
                for p in paths:
                    if p.endswith("/Pressure"):
                        result[p] = 101.325
                    elif p.endswith("/Temperature"):
                        result[p] = 293.15
                    elif p.endswith("/Air"):
                        result[p] = {"volume": 2500, "immutable": False}
                    elif p.endswith("/AdjacentBits"):
                        result[p] = "Invalid"
                    else:
                        result[p] = self.wrote  # New exposure after fill, before pressure falls.
                return result
        with self.assertRaisesRegex(room.RepairError, "not sealed"):
            with patch.object(room, "authoritative_snapshot", side_effect=lambda c, s, b: s):
                room.repair(Client(), "7", [0, 0, 4, 4], [2, 2], stable_seconds=0)


if __name__ == "__main__":
    unittest.main()
