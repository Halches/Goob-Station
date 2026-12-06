"""Read bounded native server occupancy without assuming client PVS is complete.

The only console commands issued here query native Toolshed and print their
results. Remote VV supplies identity, position and component evidence; no server
automation endpoint or game-state write is used.
"""
import copy
import math
import re
import time
import uuid


class OccupancyError(ValueError):
    pass


def _number(value, name):
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError) as exc:
        raise OccupancyError("Missing or invalid " + name) from exc
    if isinstance(value, bool) or not math.isfinite(number):
        raise OccupancyError("Missing or nonfinite " + name)
    return number


def _uid(value, name):
    result = str(value)
    if not re.fullmatch(r"[1-9][0-9]*", result):
        raise OccupancyError("Missing or invalid " + name)
    return result


def _world(grid, x, y):
    rotation = _number(grid.get("rotation"), "grid rotation")
    cosine, sine = math.cos(rotation), math.sin(rotation)
    return (_number(grid.get("worldX"), "grid world X") + cosine * x - sine * y,
            _number(grid.get("worldY"), "grid world Y") + sine * x + cosine * y)


def _vector(value, name):
    if not isinstance(value, str) or len(parts := value.split(",")) != 2:
        raise OccupancyError("Missing or invalid " + name)
    return tuple(_number(part, name) for part in parts)


def _angle(value):
    # Native AngleSerializer writes radians with the suffix; its numeric form
    # uses degrees. Do not silently turn an unavailable angle into zero.
    if isinstance(value, str) and value.strip().endswith("rad"):
        return _number(value.strip()[:-3], "native grid rotation")
    return math.radians(_number(value, "native grid rotation"))


def _stationary_frame(client, grid_uid):
    fields = ("Physics/LinearVelocity", "Physics/AngularVelocity",
              "Transform/LocalPosition", "Transform/LocalRotation")
    paths = [f"/entity/{grid_uid}/{field}" for field in fields]
    values = client.read_many(paths)
    if any(path not in values for path in paths):
        raise OccupancyError("Native grid motion response was incomplete")
    velocity = _vector(values[paths[0]], "native grid linear velocity")
    angular = _number(values[paths[1]], "native grid angular velocity")
    if math.hypot(*velocity) > .0001 or abs(angular) > .00001:
        raise OccupancyError("Room grid is moving; native occupancy requires a stationary target")
    return _vector(values[paths[2]], "native grid position"), _angle(values[paths[3]])


def _same_frame(before, after):
    displacement = math.hypot(after[0][0] - before[0][0], after[0][1] - before[0][1])
    rotation = abs(math.atan2(math.sin(after[1] - before[1]), math.cos(after[1] - before[1])))
    if displacement > .0001 or rotation > .00001:
        raise OccupancyError("Room grid transform changed; native occupancy coverage is no longer proven")


def _context(client, session):
    status = client.call("status")
    if (client.session != session or status.get("session") != session or
            not status.get("connected") or not status.get("permitted") or status.get("paused")):
        raise OccupancyError("Native occupancy session changed, disconnected or paused")
    return status


def _query_radius(client, snapshot, bounds):
    actor = client.call("entity")
    if str(actor.get("map")) != str(snapshot.get("mapId")):
        raise OccupancyError("GM actor and selected room must be on the same map")
    x, y = _number(actor.get("localX"), "actor local X"), _number(actor.get("localY"), "actor local Y")
    parent = str(actor.get("parent"))
    if parent == str(snapshot["grid"]):
        center = _world(snapshot, x, y)
    elif parent == str(snapshot.get("map")):
        center = x, y
    elif actor.get("grid") is not None and parent == str(actor["grid"]):
        other = client.call("map.read", grid=str(actor["grid"]), bounds=[0, 0, 0, 0])
        if str(other.get("mapId")) != str(snapshot.get("mapId")):
            raise OccupancyError("Actor grid moved to a different map")
        center = _world(other, x, y)
    else:
        raise OccupancyError("GM actor must be attached directly to a known map or grid")
    x0, y0, x1, y1 = bounds
    corners = [_world(snapshot, x, y) for x in (x0, x1 + 1) for y in (y0, y1 + 1)]
    radius = max(math.hypot(x - center[0], y - center[1]) for x, y in corners) + 1
    if radius > 200:
        raise OccupancyError("Room is beyond native nearby's 200 metre query limit; move the GM closer")
    return radius


def _candidates(client, grid, radius, session):
    nonce = uuid.uuid4().hex
    begin, end = "GM_OCC_BEGIN_" + nonce, "GM_OCC_END_" + nonce
    # Anchored entities are attached directly to their grid. The native parent
    # predicate drops inventory contents and neighbouring overlapping grids.
    command = (f's "{begin}" ??; self nearby {radius:.9g} '
               f'where {{ physics:parent first == n{grid} }} '
               f'take 513 do "i $ID" count ??; s "{end}"')
    _context(client, session)
    receipt = client.call("console", command=command, remote=True)
    cursor = receipt.get("after")
    if type(cursor) is not int:
        raise OccupancyError("Native query did not return a journal cursor")
    deadline = time.monotonic() + min(30, max(.001, float(getattr(client, "timeout", 30))))
    started, lines = False, []
    while True:
        if client.session != session:
            raise OccupancyError("Native occupancy session changed")
        delta = client.call("wait", after=cursor, timeoutMs=250)
        if delta.get("resyncRequired"):
            raise OccupancyError("Native occupancy journal was truncated; no occupancy was proven")
        next_cursor = delta.get("cursor")
        if type(next_cursor) is not int or next_cursor < cursor:
            raise OccupancyError("Native occupancy journal cursor changed unexpectedly")
        for event in delta.get("events", []):
            if event.get("kind") == "context":
                raise OccupancyError("Native occupancy context changed during the query")
            if event.get("kind") != "console":
                continue
            data = event.get("data", {})
            if data.get("local"):
                continue
            text = data.get("text")
            if not isinstance(text, str):
                raise OccupancyError("Native occupancy console output was malformed")
            if data.get("reportedError") or text.startswith(("Unknown command:", "Error:")):
                raise OccupancyError("Native occupancy query failed: " + text)
            if text == begin:
                if started:
                    raise OccupancyError("Duplicate native occupancy begin marker")
                started = True
            elif text == end:
                if not started or not lines:
                    raise OccupancyError("Native occupancy markers or count were missing")
                if any(not re.fullmatch(r"[0-9]+", line) for line in lines):
                    raise OccupancyError("Native occupancy rows contained an error or invalid UID")
                count, candidates = int(lines[-1]), lines[:-1]
                if count != len(candidates) or len(set(candidates)) != count:
                    raise OccupancyError("Native occupancy row count was incomplete or ambiguous")
                if count > 512:
                    raise OccupancyError("Native occupancy exceeds the bounded 512 entity query")
                candidates = [_uid(value, "server entity UID") for value in candidates]
                _context(client, session)
                return candidates
            elif started:
                lines.append(text)
                if len(lines) > 514:
                    raise OccupancyError("Native occupancy output exceeded its bounded query")
        cursor = next_cursor
        _context(client, session)
        if time.monotonic() >= deadline:
            raise OccupancyError("Native occupancy query timed out without complete nonce markers")
        time.sleep(.005)


def authoritative_snapshot(client, snapshot, bounds):
    """Copy a transmitted grid snapshot with proven server boundary occupants.

    The bounded rectangle is expressed in grid tile indices. Interior entities
    are intentionally omitted: only its boundary decides new wall placement.
    """
    if (len(bounds) != 4 or any(type(value) is not int for value in bounds)):
        raise OccupancyError("Occupancy bounds must be four integer tile indices")
    x0, y0, x1, y1 = bounds
    if x1 - x0 < 2 or y1 - y0 < 2 or (x1 - x0 + 1) * (y1 - y0 + 1) > 4096:
        raise OccupancyError("Occupancy bounds must contain an interior and at most 4096 cells")
    if _number(snapshot.get("tileSize"), "grid tile size") != 1:
        raise OccupancyError("The room repair recipe currently supports one metre grid tiles")
    grid = _uid(snapshot.get("grid"), "selected grid NetEntity")
    session = client.session
    if not session:
        raise OccupancyError("An observed native session is required")
    _context(client, session)
    grid_uid = _uid(client.server_uid(grid), "selected grid server UID")
    before = _stationary_frame(client, grid_uid)
    # Supported map grids are attached to the map. A stale transmitted frame,
    # or a nested grid whose local frame differs, must not define query scope.
    expected = ((_number(snapshot.get("worldX"), "grid world X"),
                 _number(snapshot.get("worldY"), "grid world Y")),
                _number(snapshot.get("rotation"), "grid rotation"))
    _same_frame(expected, before)
    radius = _query_radius(client, snapshot, bounds)
    candidates = _candidates(client, grid, radius, session)
    fields = ("Transform/GridUid", "Transform/LocalPosition", "Transform/Anchored",
              "MetaData/NetEntity", "MetaData/EntityPrototype/ID", "Door/State", "Airtight/AirBlocked")
    paths = [f"/entity/{uid}/{field}" for uid in candidates for field in fields]
    values = client.read_many(paths) if paths else {}
    if any(path not in values for path in paths):
        raise OccupancyError("Native occupancy VV response was incomplete")
    _same_frame(before, _stationary_frame(client, grid_uid))
    _context(client, session)
    entities, identities = [], set()
    for uid in candidates:
        data = {field: values[f"/entity/{uid}/{field}"] for field in fields}
        entity = _uid(data["MetaData/NetEntity"], "server entity NetEntity")
        if entity in identities:
            raise OccupancyError("Native occupancy contained duplicate network identities")
        identities.add(entity)
        observed_grid = _uid(data["Transform/GridUid"], "entity grid UID")
        anchored = data["Transform/Anchored"]
        if type(anchored) is not bool:
            raise OccupancyError("Native occupancy did not prove entity anchoring")
        x, y = _vector(data["Transform/LocalPosition"], "native local position")
        if not anchored or observed_grid != grid_uid:
            continue
        tx, ty = math.floor(x), math.floor(y)
        if not (x0 <= tx <= x1 and y0 <= ty <= y1 and (tx in (x0, x1) or ty in (y0, y1))):
            continue
        prototype = data["MetaData/EntityPrototype/ID"]
        if prototype is not None and not isinstance(prototype, str):
            raise OccupancyError("Native occupancy prototype identity was invalid")
        door, airtight = data["Door/State"], data["Airtight/AirBlocked"]
        if door is not None and not isinstance(door, str):
            raise OccupancyError("Native occupancy door state was invalid")
        if airtight is not None and type(airtight) is not bool:
            raise OccupancyError("Native occupancy airtight state was invalid")
        components = (["DoorComponent"] if door is not None else [])
        if airtight is not None:
            components.append("AirtightComponent")
        entities.append({"entity": entity, "prototype": prototype, "x": x, "y": y,
                         "anchored": True, "components": components,
                         "airBlocked": airtight, "source": "native-server-vv"})
    boundary_ids = {entity["entity"] for entity in entities}
    for entity in snapshot.get("entities", []):
        if not entity.get("anchored"):
            continue
        tx = math.floor(_number(entity.get("x"), "transmitted entity X"))
        ty = math.floor(_number(entity.get("y"), "transmitted entity Y"))
        if (x0 <= tx <= x1 and y0 <= ty <= y1 and (tx in (x0, x1) or ty in (y0, y1)) and
                str(entity.get("entity")) not in boundary_ids):
            raise OccupancyError("Native query omitted a transmitted boundary entity; occupancy coverage changed")
    result = copy.deepcopy(snapshot)
    result["entities"] = sorted(entities, key=lambda entity: int(entity["entity"]))
    result["occupancySource"] = "native-server-toolshed-and-vv"
    return result
