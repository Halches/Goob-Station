"""Repeatable native GM repair trials, restricted to the isolated server12414.

Fixtures remain available after a failure; the harness never retries a mutation.
"""
import argparse
import json
import math
from pathlib import Path
import sys
import time
import traceback

from repair_room import GmClient, RepairError, chunks, native, plan_repair, repair


CASES = [("small", 8, 0, False), ("small-rotated", 8, 125, False),
         ("large", 26, 0, False), ("large-rotated", 26, 125, False),
         ("fragment-rotated", 8, 125, True)]


def require(condition, message):
    if not condition:
        raise RepairError(message)


def wait_for(read, predicate, message, timeout=10):
    deadline = time.monotonic() + timeout
    while True:
        value = read()
        if predicate(value):
            return value
        if time.monotonic() >= deadline:
            raise RepairError(message)
        time.sleep(.05)


def server_uid(client, entity):
    """Native entity selector -> raw Owner child -> server EntityUid metadata.

    Owner in the member list itself is converted to NetEntity by native VV.
    Opening the actual property as a child preserves its server EntityUid type.
    """
    handles = []
    try:
        component = client.call("vv.open", entity=entity, component="Robust.Shared.GameObjects.TransformComponent")
        handles.append(component["handle"])
        groups = client.call("vv.data", handle=component["handle"])
        owners = [m for g in groups for m in g["members"] if m["name"] == "Owner"]
        require(len(owners) == 1, "Native VV did not expose one Transform.Owner member")
        owner = client.call("vv.open", parent=component["handle"], member=owners[0]["index"])
        handles.append(owner["handle"])
        uid = str(owner["text"])
        require(uid.isdecimal() and int(uid) > 0, "Native Owner child is not a server EntityUid")
        observed = native(client.call("vv.read", path=f"/entity/{uid}/MetaData/NetEntity"))
        require(str(observed) == str(entity), "Server UID/NetEntity identity proof failed")
        return uid
    finally:
        for handle in reversed(handles):
            client.call("vv.close", handle=handle)


class Practice:
    def __init__(self, client):
        self.client, self.map_id, self.grid = client, None, None
        self.last_snapshot = None

    def command(self, command):
        return self.client.call("console", command=command, remote=True)

    def grids(self):
        return self.client.call("entities", component="MapGridComponent", map=str(self.map_id), limit=2000)["items"]

    def snapshot(self, n, grid=None):
        self.last_snapshot = self.client.call("map.read", grid=grid or self.grid, bounds=[0, 0, n, n])
        return self.last_snapshot

    def place(self, points, **kind):
        for batch in chunks([{"x": x + .5, "y": y + .5} for x, y in points], 512):
            self.client.call("placement", parent=self.grid, positions=batch, **kind)

    def create(self, n):
        options = self.client.call("completions", command="addmap ")["options"]
        require(len(options) == 1, "Native addmap did not suggest a unique unused map ID")
        self.map_id = int(options[0]["value"])
        require(self.map_id > 4, "Refusing the existing Dev map or a reserved map ID")
        self.command(f"addmap {self.map_id}")
        self.command(f"tp 0 0 {self.map_id}")
        actor = wait_for(lambda: self.client.call("entity"), lambda e: e["map"] == str(self.map_id), "Map teleport was not observed")
        map_entity = self.client.call("entity", entity=actor["parent"])
        require("MapComponent" in map_entity["components"], "First placement parent is not the new map")
        require(not self.grids(), "New fixture map unexpectedly contains an existing grid")
        self.client.call("placement", parent=map_entity["entity"], tile="Plating", positions=[{"x": .5, "y": .5}])
        grids = wait_for(self.grids, lambda g: len(g) == 1, "First fixture tile did not create exactly one grid")
        self.grid = grids[0]["entity"]
        self.place([(x, y) for y in range(n + 1) for x in range(n + 1) if (x, y) != (0, 0)], tile="Plating")
        wait_for(lambda: self.snapshot(n), lambda s: all(not t["space"] for t in s["tiles"]), "Initial floor did not read back")
        self.command(f"tp {n // 2} {n // 2} {self.map_id}")
        door_xy = (n // 2, 0)
        perimeter = [(x, y) for y in range(n + 1) for x in range(n + 1)
                     if (x in (0, n) or y in (0, n)) and (x, y) != door_xy]
        self.place(perimeter, prototype="WallSolid")
        self.place([door_xy], prototype="Airlock")
        state = wait_for(lambda: self.snapshot(n), lambda s: not plan_repair(s, [0, 0, n, n])["walls"], "Initial room walls did not read back")
        doors = [e for e in state["entities"] if "DoorComponent" in e["components"]]
        require(len(doors) == 1, "Initial fixture must have exactly one door")
        door = doors[0]["entity"]
        uid = server_uid(self.client, door)
        require(native(self.client.call("vv.read", path=f"/entity/{uid}/Door/State")) == "Closed", "Fixture airlock is not closed")
        require(len(self.grids()) == 1, "Initial construction created extra grids")
        return door

    def fragment(self, n):
        middle = n // 2
        self.place([(n + 1, middle), (n + 2, middle)], tile="Plating")
        wait_for(lambda: self.snapshot(n + 2), lambda s: not next(t for t in s["tiles"] if (t["x"], t["y"]) == (n + 2, middle))["space"], "Attached fragment floor was not transmitted")
        require(len(self.grids()) == 1, "Fragment was already detached before damage")
        self.place([(n + 1, middle)], tile="Space")
        grids = wait_for(self.grids, lambda g: len(g) == 2, "Cutting the native floor bridge did not split the grid")
        fragment = next(g["entity"] for g in grids if g["entity"] != self.grid)
        target = self.snapshot(n + 2)
        source = self.client.call("map.read", grid=fragment, bounds=[-16, -16, 31, 31])
        theta = target["rotation"]
        delta = source["rotation"] - theta
        require(abs(math.atan2(math.sin(delta), math.cos(delta))) < 1e-4, "Fragment rotation differs from target")
        dx, dy = source["worldX"] - target["worldX"], source["worldY"] - target["worldY"]
        local = (math.cos(theta) * dx + math.sin(theta) * dy, -math.sin(theta) * dx + math.cos(theta) * dy)
        offset = [round(v) for v in local]
        require(all(abs(v - q) < 1e-3 for v, q in zip(local, offset)), "Fragment does not have a proven integer grid offset")
        nonspace = [t for t in source["tiles"] if not t["space"]]
        require(len(nonspace) == 1, "Detached fragment is not the expected one-tile fixture")
        require([nonspace[0]["x"] + offset[0], nonspace[0]["y"] + offset[1]] == [n + 2, middle], "Fragment tile maps to the wrong cell")
        self.place([(n + 1, middle)], tile="Plating")
        wait_for(lambda: self.snapshot(n + 2), lambda s: not next(t for t in s["tiles"] if (t["x"], t["y"]) == (n + 1, middle))["space"], "Connecting floor did not read back before merge")
        self.command(f"merge_grids {self.grid} {fragment} {offset[0]} {offset[1]} 0")
        wait_for(self.grids, lambda g: len(g) == 1 and g[0]["entity"] == self.grid, "Native merge was not observed")
        merged = self.snapshot(n + 2)
        require(not next(t for t in merged["tiles"] if (t["x"], t["y"]) == (n + 2, middle))["space"], "Merged tile did not remain on the target grid")
        return {"fragment": fragment, "target": self.grid, "offset": offset, "rotationDifference": delta, "verified": True}

    def trial(self, case, stable_seconds):
        name, n, degrees, fragmented = case
        start, receipt_start, call_start = time.monotonic(), len(self.client.receipts), self.client.calls
        evidence = {"case": name, "size": n, "rotationDegrees": degrees}
        door = self.create(n)
        evidence.update(mapId=self.map_id, grid=self.grid, door=door)
        if degrees:
            uid = server_uid(self.client, self.grid)
            self.client.call("vv.write", path=f"/entity/{uid}/Transform/LocalRotation", value=str(degrees))
            wait_for(lambda: self.snapshot(n), lambda s: abs(math.degrees(s["rotation"]) - degrees) < .01, "Grid rotation did not read back")
        if fragmented:
            evidence["merge"] = self.fragment(n)
        width = 5 if n == 8 else 11
        lower = (n - width) // 2
        holes = [(x, y) for x in range(lower, lower + width) for y in range(lower, lower + width) if (x, y) != (1, 1)]
        self.place(holes, tile="Space")
        self.place([(1, 1)], tile="Lattice")
        state = self.snapshot(n)
        breached = [(0, n // 2), (n, n // 2)]
        victims = [e["entity"] for e in state["entities"] if (math.floor(e["x"]), math.floor(e["y"])) in breached and e["prototype"] == "WallSolid"]
        require(len(victims) == 2, "Expected exactly two explicit wall damage targets")
        for entity in victims:
            self.command(f"delete {entity}")
        state = wait_for(lambda: self.snapshot(n), lambda s: len(plan_repair(s, [0, 0, n, n])["floors"]) == len(holes) + 1 and len(plan_repair(s, [0, 0, n, n])["walls"]) == 2, "Native damage did not read back")
        lattice = next(t for t in state["tiles"] if (t["x"], t["y"]) == (1, 1))
        require(lattice["id"] == "Lattice" and lattice["typeId"] != 0 and lattice["space"], "Lattice leak classification was not reproduced")
        require(len(self.grids()) == 1, "Damage unexpectedly fragmented the repair target")
        evidence.update(fixtureSeconds=time.monotonic() - start, holeCount=len(holes), lattice=lattice, removedWalls=victims)
        result = repair(self.client, self.grid, [0, 0, n, n], [n // 2, n // 2], stable_seconds=stable_seconds)
        final = self.snapshot(n)
        walls = [e for e in final["entities"] if e["prototype"] == "WallSolid"]
        require(len(walls) == 4 * n - 1 and result["preservedDoors"] == [door], "Repair duplicated walls or replaced the original airlock")
        require(len(self.grids()) == 1, "Repair created an accidental extra grid")
        result["receipts"] = self.client.receipts[receipt_start:]
        result["apiCalls"] = self.client.calls - call_start
        return {**evidence, "verified": result["verified"], "under30Seconds": result["elapsedSeconds"] < 30, "repair": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", choices=[c[0] for c in CASES])
    parser.add_argument("--stable-seconds", type=float, default=5)
    args = parser.parse_args()
    require(5 <= args.stable_seconds <= 60, "Stable verification must last 5..60 seconds")
    client, practice = GmClient(args.pid), None
    report = {"verified": False, "processId": args.pid, "cases": [], "consecutiveSuccesses": 0}
    try:
        status = client.observe_session()
        require(status["server"] in ("127.0.0.1:12414", "[::1]:12414"), "Practice is restricted to isolated loopback server12414")
        report["server"] = status["server"]
        actor = client.call("entity")
        if "GhostComponent" not in actor["components"]:
            client.call("console", command="aghost", remote=True)
            wait_for(lambda: client.call("entity"), lambda e: "GhostComponent" in e["components"], "Native aghost did not attach an observer")
        practice = Practice(client)
        for case in [c for c in CASES if not args.case or c[0] == args.case]:
            print("Starting native trial: " + case[0], flush=True)
            report["cases"].append(practice.trial(case, args.stable_seconds))
            report["consecutiveSuccesses"] += 1
        report["verified"] = report["consecutiveSuccesses"] == (1 if args.case else 5)
    except Exception as exc:
        report.update(error=str(exc), traceback=traceback.format_exc(), receipts=client.receipts,
                      lastSnapshot=practice.last_snapshot if practice else None)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k not in ("cases", "receipts", "lastSnapshot", "traceback")}, ensure_ascii=False))
    return 0 if report["verified"] else 2


if __name__ == "__main__":
    sys.exit(main())
