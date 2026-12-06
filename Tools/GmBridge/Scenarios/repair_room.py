"""Bounded room repair using native client placement and remote View Variables.

This script never changes the game via a server automation API. A rectangular
outer boundary is explicit: determining the intended architecture is the GM's
decision, not a guess from an explosion crater.
"""
import argparse
import ctypes
import json
import math
from pathlib import Path
import re
import sys
import time
import uuid

import yaml
from native_occupancy import authoritative_snapshot


class RepairError(RuntimeError):
    pass


class NativeYamlLoader(yaml.SafeLoader):
    """Read SS14 type annotations as opaque data, never Python constructors."""


# Native enums include On/Off; YAML 1.1's yes/no/on/off coercion corrupts them.
# Copy resolver lists so ordinary PyYAML callers retain their own behaviour.
NativeYamlLoader.yaml_implicit_resolvers = {
    key: [(tag, pattern) for tag, pattern in resolvers if tag != 'tag:yaml.org,2002:bool']
    for key, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
NativeYamlLoader.add_implicit_resolver(
    'tag:yaml.org,2002:bool', re.compile(r'^(?:true|false)$', re.IGNORECASE), list('tTfF'))


def _native_type(loader, suffix, node):
    if isinstance(node, yaml.MappingNode):
        value = loader.construct_mapping(node, deep=True)
    elif isinstance(node, yaml.SequenceNode):
        value = loader.construct_sequence(node, deep=True)
    else:
        value = loader.construct_scalar(node)
    return {'$yamlTag': '!type:' + suffix, '$value': value}


NativeYamlLoader.add_multi_constructor('!type:', _native_type)


def native(value):
    return yaml.load(value, Loader=NativeYamlLoader) if isinstance(value, str) else value


def chunks(values, size):
    for i in range(0, len(values), size):
        yield values[i:i + size]


def validate_bounds(bounds):
    x0, y0, x1, y1 = bounds
    if x1 - x0 < 2 or y1 - y0 < 2 or (x1 - x0 + 1) * (y1 - y0 + 1) > 4096:
        raise RepairError("Room bounds must include an interior and at most 4096 cells")
    return x0, y0, x1, y1


def plan_repair(snapshot, bounds):
    x0, y0, x1, y1 = validate_bounds(bounds)
    tiles = {(t["x"], t["y"]): t for t in snapshot["tiles"]}
    expected = {(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)}
    if not expected <= tiles.keys():
        raise RepairError("incomplete grid snapshot; no repair was planned")
    entities = {}
    for ent in snapshot.get("entities", []):
        if ent.get("anchored"):
            entities.setdefault((math.floor(ent["x"]), math.floor(ent["y"])), []).append(ent)
    result = {"grid": snapshot["grid"], "bounds": list(bounds), "floors": [], "walls": [],
              "doors": [], "obstacles": []}
    for x, y in sorted(expected):
        if tiles[x, y]["space"]:
            result["floors"].append({"x": x + .5, "y": y + .5})
        if x not in (x0, x1) and y not in (y0, y1):
            continue
        occupants = entities.get((x, y), [])
        doors = [e for e in occupants if "DoorComponent" in e.get("components", [])]
        result["doors"].extend(e["entity"] for e in doors)
        if doors:
            continue  # Preserve the door, including an open one; the seal check decides.
        walls = [e for e in occupants if "AirtightComponent" in e.get("components", [])
                 or (e.get("prototype") or "").startswith("Wall")]
        if walls:
            continue
        if occupants:
            result["obstacles"].extend(e["entity"] for e in occupants)
        else:
            result["walls"].append({"x": x + .5, "y": y + .5})
    return result


def direction_bits(value):
    flags = {"Invalid": 0, "North": 1, "South": 2, "East": 4, "West": 8,
             "NorthEast": 5, "SouthEast": 6, "NorthWest": 9, "SouthWest": 10, "All": 15}
    if value is None:
        raise RepairError("Atmospheric adjacency was unavailable")
    if isinstance(value, int):
        return value
    bits = 0
    for name in str(value).strip().split(","):
        if name.strip() not in flags:
            raise RepairError("Unknown atmospheric direction: " + name)
        bits |= flags[name.strip()]
    return bits


def air_fields(air, gas, pressure=101.325, temperature=293.15):
    if not isinstance(air, dict) or air.get("immutable"):
        raise RepairError("Cannot fill a blocked, missing or immutable space tile")
    if not (0 < pressure <= 200 and 270 <= temperature <= 330):
        raise RepairError("Requested normal-air target is outside the supported range")
    volume = float(air["volume"])
    slots = int(gas["slots"])
    oi, ni = int(gas["oxygenIndex"]), int(gas["nitrogenIndex"])
    if not (0 <= oi < slots and 0 <= ni < slots and oi != ni and 0 < volume <= 10000):
        raise RepairError("Invalid gas metadata")
    moles = pressure * volume / (float(gas["gasConstant"]) * temperature)
    values = [0.0] * slots
    values[oi], values[ni] = moles * .21, moles * .79
    # Native VV reads YAML numbers independently of the server console culture.
    return {"Moles": json.dumps(values, allow_nan=False, separators=(",", ":")),
            "Temperature": json.dumps(temperature, allow_nan=False)}


class GmClient:
    MUTATIONS = {"console", "placement", "vv.write", "vv.writeMany", "input", "ui.act",
                 "resources.upload", "prototype.load", "files.reply", "connection"}

    def __init__(self, process_id, timeout=30):
        self.process_id, self.timeout = process_id, timeout
        self.session = None
        self.receipts = []
        self.calls = 0

    def _exchange(self, request):
        import msvcrt
        deadline = time.monotonic() + self.timeout
        pipe = rf"\\.\pipe\SS14.Gm.{self.process_id}"
        while True:
            try:
                stream = open(pipe, "r+b", buffering=0)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise RepairError("GM pipe unavailable; no request was sent")
                time.sleep(.01)
        with stream:
            data = (json.dumps(request, allow_nan=False, ensure_ascii=False) + "\n").encode("utf-8")
            stream.write(data)
            handle = ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
            available = ctypes.c_ulong()
            response = bytearray()
            while b"\n" not in response:
                if time.monotonic() >= deadline:
                    raise RepairError("GM response timed out; inspect the saved operation ID before retrying")
                ok = ctypes.windll.kernel32.PeekNamedPipe(handle, None, 0, None, ctypes.byref(available), None)
                if not ok:
                    raise RepairError("GM pipe closed; mutation outcome may be unknown")
                if available.value:
                    response.extend(stream.read(min(available.value, 65536)))
                else:
                    time.sleep(.001)
            reply = json.loads(response.split(b"\n", 1)[0])
            if not reply.get("ok"):
                raise RepairError(str(reply.get("error", reply)))
            return reply.get("result")

    def call(self, op, **fields):
        request = {"op": op, **fields}
        if op in self.MUTATIONS:
            if not self.session:
                raise RepairError("An observed session is required")
            request["session"] = self.session
            request["operationId"] = uuid.uuid4().hex
            record = {"operationId": request["operationId"], "op": op, "status": "unknown"}
            self.receipts.append(record)
        self.calls += 1
        result = self._exchange(request)
        if op in self.MUTATIONS:
            deadline = time.monotonic() + self.timeout
            while result["status"] in ("pending", "running"):
                if time.monotonic() >= deadline:
                    raise RepairError("Operation timed out: " + request["operationId"])
                time.sleep(.01)
                result = self.call("operation", operationId=request["operationId"])
            record.update(status=result["status"], error=result.get("error"))
            if result["status"] not in ("dispatched", "verified"):
                raise RepairError("Operation requires reconciliation: " + json.dumps(record))
            return result.get("result")
        return result

    def observe_session(self):
        status = self.call("status")
        if not status["connected"] or not status["permitted"] or status["paused"]:
            raise RepairError("Client must be connected, permitted and active")
        self.session = status["session"]
        return status

    def read_many(self, paths):
        values = {}
        for batch in chunks(paths, 512):
            result = self.call("vv.readMany", paths=batch)
            values.update((item["path"], native(item["value"])) for item in result["items"])
        return values

    def server_uid(self, entity):
        """Resolve the native server UID without assuming it equals NetEntity."""
        handles = []
        try:
            component = self.call("vv.open", entity=str(entity), component="Robust.Shared.GameObjects.TransformComponent")
            handles.append(component["handle"])
            groups = self.call("vv.data", handle=component["handle"])
            owners = [m for g in groups for m in g["members"] if m["name"] == "Owner"]
            if len(owners) != 1:
                raise RepairError("Native VV did not expose one Transform.Owner")
            owner = self.call("vv.open", parent=component["handle"], member=owners[0]["index"])
            handles.append(owner["handle"])
            uid = str(owner["text"])
            if not uid.isdecimal() or int(uid) <= 0:
                raise RepairError("Native Owner child is not a server EntityUid")
            identity = native(self.call("vv.read", path=f"/entity/{uid}/MetaData/NetEntity"))
            if str(identity) != str(entity):
                raise RepairError("Server UID/NetEntity identity proof failed")
            return uid
        finally:
            for handle in reversed(handles):
                self.call("vv.close", handle=handle)


def tile_path(grid, xy):
    return f"/entity/{grid}/GridAtmosphere/Tiles[({xy[0]},{xy[1]})]"


def connected_room(client, grid, seed, bounds):
    """Read each frontier in bulk; do not expand into space or outside scope."""
    frontier, seen, room, leaks = {tuple(seed)}, set(), {}, []
    x0, y0, x1, y1 = bounds
    while frontier:
        wave = sorted(frontier - seen)
        if not wave:
            break
        if len(seen) + len(wave) > 4096:
            raise RepairError("Connected volume exceeds the bounded room")
        seen.update(wave)
        fields = ("Air", "AdjacentBits", "MapAtmosphere")
        paths = [tile_path(grid, xy) + "/" + field for xy in wave for field in fields]
        data = client.read_many(paths)
        frontier = set()
        for xy in wave:
            path = tile_path(grid, xy)
            air = data[path + "/Air"]
            if not isinstance(data[path + "/MapAtmosphere"], bool) or data[path + "/AdjacentBits"] is None:
                raise RepairError("Atmospheric tile data unavailable: " + str(xy))
            if air is None:
                continue  # Native VV serializes a wall's Air as the string "null".
            if not (x0 <= xy[0] <= x1 and y0 <= xy[1] <= y1) or air.get("immutable") or data[path + "/MapAtmosphere"]:
                leaks.append(list(xy))
                continue
            room[xy] = air
            bits = direction_bits(data[path + "/AdjacentBits"])
            for mask, dx, dy in ((1, 0, 1), (2, 0, -1), (4, 1, 0), (8, -1, 0)):
                if bits & mask:
                    frontier.add((xy[0] + dx, xy[1] + dy))
        if leaks:
            raise RepairError("Room is not sealed; no air was written. Leaks: " + json.dumps(leaks))
    if not room:
        raise RepairError("Seed has no connected air volume")
    return room


def await_state(condition, seconds=5):
    deadline = time.monotonic() + seconds
    while True:
        result = condition()
        if result:
            return result
        if time.monotonic() >= deadline:
            raise RepairError("Native placement did not read back; inspect receipts before retrying")
        time.sleep(.05)


def repair(client, grid, bounds, seed, *, preview=False, stable_seconds=5):
    started = time.monotonic()
    timings = {}
    snapshot = authoritative_snapshot(client, client.call("map.read", grid=grid, bounds=list(bounds)), bounds)
    plan = plan_repair(snapshot, bounds)
    if preview:
        return {"preview": True, "plan": plan}
    if plan["obstacles"]:
        raise RepairError("Boundary contains preserved objects; resolve the explicit wall plan: " + str(plan["obstacles"]))
    atmos_uid = client.server_uid(grid)
    for key, kind, prototype in (("floors", "tile", "Plating"), ("walls", "prototype", "WallSolid")):
        before = time.monotonic()
        for batch in chunks(plan[key], 512):
            client.call("placement", parent=grid, positions=batch, **{kind: prototype})
        if plan[key]:
            def applied():
                state = client.call("map.read", grid=grid, bounds=list(bounds))
                if kind == "prototype":
                    state = authoritative_snapshot(client, state, bounds)
                current = plan_repair(state, bounds)
                return state if not current[key] else None
            snapshot = await_state(applied)
        timings[key] = time.monotonic() - before
    before = time.monotonic()
    room = connected_room(client, atmos_uid, seed, bounds)
    timings["sealCheck"] = time.monotonic() - before
    before = time.monotonic()
    writes = []
    for xy, air in room.items():
        for field, value in air_fields(air, snapshot["gas"]).items():
            writes.append({"path": tile_path(atmos_uid, xy) + "/Air/" + field, "value": value})
    for batch in chunks(writes, 512):
        client.call("vv.writeMany", items=batch)
    timings["fill"] = time.monotonic() - before
    samples = sorted(room)
    sample_tiles = list(dict.fromkeys([tuple(seed), samples[0], samples[len(samples) // 2], samples[-1]]))
    checks = []
    before = time.monotonic()
    while True:
        paths = [tile_path(atmos_uid, xy) + "/Air/" + field for xy in sample_tiles for field in ("Pressure", "Temperature")]
        data = client.read_many(paths)
        check = [{"tile": list(xy), "pressureKPa": data[tile_path(atmos_uid, xy) + "/Air/Pressure"],
                  "temperatureK": data[tile_path(atmos_uid, xy) + "/Air/Temperature"]} for xy in sample_tiles]
        checks.append(check)
        if any(not isinstance(c["pressureKPa"], (float, int)) or not 98 <= c["pressureKPa"] <= 105
               or not isinstance(c["temperatureK"], (float, int)) or not 290 <= c["temperatureK"] <= 296 for c in check):
            raise RepairError("Air did not reach or retain target pressure/temperature: " + json.dumps(check))
        if time.monotonic() - before >= stable_seconds:
            break
        time.sleep(min(1, max(.01, stable_seconds - (time.monotonic() - before))))
    timings["stabilize"] = time.monotonic() - before
    # Check topology after the simulation has run as well as sampled pressure.
    final_snapshot = authoritative_snapshot(client, client.call("map.read", grid=grid, bounds=list(bounds)), bounds)
    final_plan = plan_repair(final_snapshot, bounds)
    if final_plan["floors"] or final_plan["walls"] or final_plan["doors"] != plan["doors"]:
        raise RepairError("Room geometry changed during verification")
    final_room = connected_room(client, atmos_uid, seed, bounds)
    if final_room.keys() != room.keys():
        raise RepairError("Connected room volume changed during verification")
    return {"verified": True, "grid": grid, "bounds": list(bounds), "roomTiles": len(room),
            "floorRepairs": len(plan["floors"]), "wallRepairs": len(plan["walls"]),
            "preservedDoors": plan["doors"], "checks": checks, "timings": timings,
            "elapsedSeconds": time.monotonic() - started, "apiCalls": client.calls,
            "receipts": client.receipts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int)
    parser.add_argument("--grid")
    parser.add_argument("--bounds", type=int, nargs=4, required=True)
    parser.add_argument("--seed", type=int, nargs=2)
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--offline-plan", type=Path)
    parser.add_argument("--stable-seconds", type=float, default=5)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    client = None
    try:
        if args.offline_plan:
            result = plan_repair(json.loads(args.offline_plan.read_text(encoding="utf-8-sig")), args.bounds)
        else:
            if not args.pid or not args.grid or not args.seed:
                parser.error("--pid, --grid and --seed are required for the live client")
            if not 5 <= args.stable_seconds <= 60:
                parser.error("--stable-seconds must be 5..60")
            client = GmClient(args.pid)
            client.observe_session()
            result = repair(client, args.grid, args.bounds, args.seed, preview=args.preview,
                            stable_seconds=args.stable_seconds)
        code = 0
    except (RepairError, OSError, ValueError, yaml.YAMLError) as exc:
        result = {"verified": False, "error": str(exc), "receipts": client.receipts if client else []}
        code = 2
    text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    print(text, file=sys.stderr if code else sys.stdout)
    return code


if __name__ == "__main__":
    sys.exit(main())
