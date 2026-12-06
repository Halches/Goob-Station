"""Static item inventory; reads sources and snapshots, never contacts a running game."""
from collections import Counter
import argparse
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import yaml

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
parser.add_argument("--runtime", type=Path, help="Full runtime entity-ID JSON snapshot")
parser.add_argument("--database", type=Path, help="Existing read-only GM knowledge SQLite database")
parser.add_argument("--output", type=Path, help="Destination inventory JSON")
parser.add_argument("--summary", type=Path, help="Destination summary JSON")
args = parser.parse_args()
ROOT = args.root.resolve()
RUNTIME = (args.runtime or ROOT / "bin/GmKnowledge/items-runtime-catalog.json").resolve()
DATABASE = (args.database or ROOT / "bin/GmKnowledge/gm.sqlite3").resolve()
OUTPUT = (args.output or ROOT / "bin/GmKnowledge/items-inventory.json").resolve()
SUMMARY = (args.summary or OUTPUT.with_name(OUTPUT.stem + "-summary.json")).resolve()
OUTPUT.parent.mkdir(parents=True, exist_ok=True)
SUMMARY.parent.mkdir(parents=True, exist_ok=True)
spec = importlib.util.spec_from_file_location("gm_knowledge", Path(__file__).with_name("build_knowledge.py"))
knowledge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(knowledge)


class Loader(knowledge.Loader):
    pass


def tagged(loader, tag, node):
    tag = "!" + tag
    if isinstance(node, yaml.MappingNode):
        return {"$yamlTag": tag, **loader.construct_mapping(node)}
    if isinstance(node, yaml.SequenceNode):
        return {"$yamlTag": tag, "$values": loader.construct_sequence(node)}
    return {"$yamlTag": tag, "$value": loader.construct_scalar(node)}


Loader.add_multi_constructor("!", tagged)
protos, definitions, errors, duplicates = {}, {}, [], []
roots = [ROOT / "Resources/Prototypes", ROOT / "RobustToolbox/Resources/Prototypes",
         ROOT / "RobustToolbox/Resources/EnginePrototypes"]
files = sorted({p for root in roots for p in root.rglob("*.y*ml")})
for path in files:
    source = path.relative_to(ROOT).as_posix()
    try:
        text = path.read_text(encoding="utf-8-sig")
        documents = list(yaml.load_all(text, Loader=Loader))
        nodes = list(yaml.compose_all(text, Loader=Loader))
        lines = text.splitlines(keepends=True)
    except (OSError, UnicodeError, yaml.YAMLError) as error:
        errors.append({"source": source, "error": str(error)})
        continue
    for document, document_node in zip(documents, nodes):
        if not isinstance(document, list):
            continue
        for item, node in zip(document, document_node.value):
            if not isinstance(item, dict) or "type" not in item or "id" not in item:
                continue
            key = (str(item["type"]), str(item["id"]))
            start, end = node.start_mark.line, node.end_mark.line
            definition = {"source": source, "sourceLine": start + 1,
                          "sourceYaml": "".join(lines[start:end]), "data": item}
            definitions.setdefault(key, []).append(definition)
            if key in protos:
                duplicates.append({"kind": key[0], "id": key[1],
                                   "sources": [protos[key]["source"], source]})
            protos[key] = definition

entities = {key[1]: value for key, value in protos.items() if key[0] == "entity"}
categories = {key[1]: value["data"] for key, value in protos.items() if key[0] == "entityCategory"}
conn = sqlite3.connect(f"file:{DATABASE.as_posix()}?mode=ro", uri=True)
db_entities = {key: {"name": name, "meta": json.loads(meta)} for key, name, meta in
               conn.execute("SELECT key,title,meta FROM entries WHERE kind='entity'")}
db_report = json.loads(conn.execute("SELECT value FROM metadata WHERE key='report'").fetchone()[0])
auto_categories = {}
for name, body in conn.execute("SELECT key,body FROM entries WHERE kind='component'"):
    for args in re.findall(r"EntityCategory\s*\(([^)]*)\)", body):
        auto_categories.setdefault(name, set()).update(re.findall(r'"([^"]+)"', args))
conn.close()
for name, category in categories.items():
    for component in category.get("components", []) or []:
        auto_categories.setdefault(component, set()).add(name)

runtime_doc = json.loads(RUNTIME.read_text(encoding="utf-8-sig"))
runtime = set(runtime_doc["ids"])

# Explicitly marked AlwaysPushInheritance fields in the indexed source revision.
# Ordinary component fields are atomic: child value wins, including nested maps/lists.
always = {
    "ActionGrant": {"actions": "sequence"}, "ItemActionGrant": {"actions": "sequence"},
    "UserInterface": {"interfaces": "mapping"},
    "BodyPart": {"onAdd": "registry", "onRemove": "registry"},
    "CloneProjector": {"addedComponents": "registry", "removedComponents": "registry"},
    "ClothingGrantComponent": {"component": "registry"},
    "ClothingCoating": {"components": "registry"},
    "HeldGrantComponent": {"components": "registry"},
    "GrantComponentsStatusEffect": {"components": "registry"},
}
missing_parents, cycles, component_conflicts, always_merges = set(), [], [], []
cache, root_cache, ancestors_cache, category_cache = {}, {}, {}, {}


def parents(proto_id):
    value = entities[proto_id]["data"].get("parent", []) or []
    return [value] if isinstance(value, str) else [str(x) for x in value]


def merge_component(child, parent, component):
    result = deepcopy(child)
    for field, value in parent.items():
        if field not in result:
            result[field] = deepcopy(value)
        elif field in always.get(component, {}) and result[field] is not None and value is not None:
            mode = always[component][field]
            if mode == "registry" and isinstance(result[field], list) and isinstance(value, list):
                current = {entry["type"]: entry for entry in result[field] if isinstance(entry, dict) and "type" in entry}
                for entry in value:
                    if not isinstance(entry, dict) or "type" not in entry:
                        continue
                    name = entry["type"]
                    current[name] = merge_component(current[name], entry, name) if name in current else deepcopy(entry)
                result[field] = list(current.values())
            elif mode == "sequence" and isinstance(result[field], list) and isinstance(value, list):
                result[field] = result[field] + deepcopy(value)
            elif mode == "mapping" and isinstance(result[field], dict) and isinstance(value, dict):
                result[field] = deepcopy(value) | result[field]
            always_merges.append({"component": component, "field": field, "mode": mode})
    return result


def resolve(proto_id, visiting=()):
    if proto_id in cache:
        return cache[proto_id]
    if proto_id not in entities:
        missing_parents.add(proto_id)
        return {}
    if proto_id in visiting:
        cycles.append(list(visiting) + [proto_id])
        return {}
    data = entities[proto_id]["data"]
    components = {}
    for comp in data.get("components", []) or []:
        if isinstance(comp, dict) and "type" in comp:
            if comp["type"] in components:
                component_conflicts.append({"id": proto_id, "component": comp["type"]})
            components[comp["type"]] = deepcopy(comp)
    root_data = {key: deepcopy(value) for key, value in data.items()
                 if key not in {"type", "id", "parent", "abstract", "categories", "components"}}
    ancestors = []
    for parent_id in parents(proto_id):
        inherited = resolve(parent_id, (*visiting, proto_id))
        ancestors.append(parent_id)
        ancestors.extend(ancestors_cache.get(parent_id, []))
        for name, comp in inherited.items():
            components[name] = merge_component(components[name], comp, name) if name in components else deepcopy(comp)
        for key, value in root_cache.get(parent_id, {}).items():
            root_data.setdefault(key, deepcopy(value))
    ancestors_cache[proto_id] = list(dict.fromkeys(ancestors))
    root_cache[proto_id] = root_data
    cache[proto_id] = components
    return components


def get_categories(proto_id):
    if proto_id in category_cache:
        return category_cache[proto_id]
    if proto_id not in entities:
        return set()
    data = entities[proto_id]["data"]
    result = set(data.get("categories", []) or [])
    category_cache[proto_id] = result
    for parent_id in parents(proto_id):
        result.update(category for category in get_categories(parent_id)
                      if categories.get(category, {}).get("inheritable", True))
    if not data.get("abstract", False):
        for component in resolve(proto_id):
            result.update(auto_categories.get(component, set()))
    return result


# Parse Fluent text for display metadata, retaining unhandled expressions visibly.
locale, locale_source = {}, {}
for path in sorted((ROOT / "Resources/Locale/ru-RU").rglob("*.ftl")):
    current, attribute = None, None
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        match = re.match(r"^([\w-]+)\s*=\s*(.*)$", line)
        attr = re.match(r"^\s+\.([\w-]+)\s*=\s*(.*)$", line)
        if match:
            current, attribute = match[1], "value"
            locale[current] = {"value": match[2]}
            locale_source[current] = path.relative_to(ROOT).as_posix()
        elif attr and current:
            attribute = attr[1]
            locale[current][attribute] = attr[2]
        elif current and attribute and line[:1].isspace() and line.strip() and not line.lstrip().startswith("#"):
            locale[current][attribute] += "\n" + line.strip()
        elif line and not line[:1].isspace() and not line.startswith("#"):
            current, attribute = None, None


def fluent(value, depth=0):
    if not isinstance(value, str) or depth > 12:
        return value
    value = value.replace('{ "" }', "")
    return re.sub(r"\{\s*([\w-]+)(?:\.([\w-]+))?\s*\}",
                  lambda match: str(fluent(locale.get(match[1], {}).get(match[2] or "value", match[0]), depth + 1)), value)


def display(proto_id):
    data = root_cache[proto_id]
    loc_id = data.get("localizationId") or "ent-" + proto_id
    translated = locale.get(loc_id, {})
    name = fluent(translated.get("value") or data.get("name") or db_entities.get(proto_id, {}).get("name") or proto_id)
    suffix = fluent(translated.get("suffix", data.get("suffix")))
    if suffix is None:
        suffix = ", ".join(fluent(locale.get(categories[c]["suffix"], {}).get("value", categories[c]["suffix"]))
                           for c in sorted(get_categories(proto_id)) if c in categories and categories[c].get("suffix"))
    return name, suffix, loc_id


def families(components):
    names = set(components)
    rules = {
        "timers_and_triggers": lambda c: "Trigger" in c or c in {"SignalTimer", "TwoStageTrigger"},
        "toggleable": lambda c: "Toggle" in c,
        "batteries_and_power_cells": lambda c: "Battery" in c or "PowerCell" in c,
        "storage": lambda c: "Storage" in c,
        "containers": lambda c: "Container" in c,
        "guns_and_ranged_weapons": lambda c: "Gun" in c or c in {"BasicEntityAmmoProvider", "BallisticAmmoProvider", "BatteryAmmoProvider"},
        "ammunition": lambda c: c in {"Ammo", "CartridgeAmmo", "MagazineAmmoProvider", "Projectile", "HitscanBasicDamage"},
        "atmospherics_and_gas": lambda c: c in {"GasTank", "AirTank", "Airtank", "GasCanister", "BreathMask", "GasTankVisuals", "ReleaseGasOnTrigger"},
        "medical": lambda c: any(t in c for t in ("Medical", "Hypospray", "Healing", "Syringe", "Surgery", "Defibrillator", "HealthAnalyzer", "MediGun")),
        "solutions_and_chemistry": lambda c: "Solution" in c or "Reagent" in c or c in {"Hypospray", "Spray", "ChemistryGuide"},
        "clothing": lambda c: c == "Clothing",
        "melee_weapons": lambda c: c == "MeleeWeapon",
        "food_and_drinks": lambda c: c in {"Edible", "Drink", "Food", "Rehydratable"},
        "tools": lambda c: "Tool" in c or c in {"Welder", "Multitool", "Wirecutter", "Screwdriver", "Wrench", "Crowbar", "Prying"},
        "explosives_and_payloads": lambda c: "Explos" in c or "Payload" in c or c == "Grenade",
        "spawners_and_deployables": lambda c: "Spawner" in c or c.startswith("Spawn") or c in {"PlaceableSurface", "Flatpack"},
        "devices_and_electronics": lambda c: c in {"DeviceNetwork", "DeviceLinkSource", "DeviceLinkSink", "Computer", "Pda", "Circuitboard", "MachineBoard"},
    }
    result = [name for name, predicate in rules.items() if any(predicate(comp) for comp in names)]
    return result or ["other_items"]


for proto_id in entities:
    resolve(proto_id)
items, abstract_items, review = [], [], []
map_components = {"LoadMapRule", "GridSpawn", "GridFill", "StationSpawning", "MapGrid", "Biome", "ProceduralDungeon"}
spawner_components = {"RandomSpawner", "ConditionalSpawner", "EntityTableSpawner", "TimedSpawner", "SpawnPoint", "ContainerSpawnPoint", "GhostRoleMobSpawner", "GhostRoleAntagSpawner", "RandomHumanoidSpawner", "AntagSpawner", "ShapeSpawner", "AreaSpawner", "RandomChanceSpawner", "RandomCloneSpawner", "ExpandingShapeSpawner"}
for proto_id in sorted(entities):
    definition = entities[proto_id]
    data, comps = definition["data"], cache[proto_id]
    abstract = bool(data.get("abstract", False))
    name, suffix, loc_id = display(proto_id)
    cats = sorted(get_categories(proto_id))
    hidden = any(categories.get(c, {}).get("hideSpawnMenu", False) for c in cats)
    duplicate_chain = [p for p in [proto_id] + ancestors_cache[proto_id] if len(definitions.get(("entity", p), [])) > 1]
    if "Item" in comps:
        if abstract:
            abstract_items.append(proto_id)
        else:
            items.append({"id": proto_id, "name": name, "suffix": suffix, "declaredName": data.get("name"),
                          "declaredSuffix": data.get("suffix"), "localizationId": loc_id,
                          "nameHasUnresolvedFluent": "{" in str(name), "parents": parents(proto_id),
                          "ancestors": ancestors_cache[proto_id], "source": definition["source"],
                          "sourceLine": definition["sourceLine"], "sourceYaml": definition["sourceYaml"],
                          "declaredPrototype": data, "effectiveComponents": sorted(comps), "componentData": comps,
                          "abstract": False, "spawnAllowedByPrototype": True,
                          "spawnPermission": "current-session permission not evaluated",
                          "hideSpawnMenu": hidden, "spawnMenuVisibleByStaticCategories": not hidden,
                          "categories": cats, "runtimeAvailable": proto_id in runtime,
                          "families": families(comps), "ambiguousDuplicateInheritance": duplicate_chain})
    matched_map = sorted(set(comps) & map_components)
    matched_spawn = sorted(set(comps) & spawner_components)
    if not abstract and (matched_map or matched_spawn):
        review.append({"id": proto_id, "name": name, "suffix": suffix, "isItem": "Item" in comps,
                       "source": definition["source"], "parents": parents(proto_id), "runtimeAvailable": proto_id in runtime,
                       "hideSpawnMenu": hidden, "mapComponents": matched_map, "spawnerComponents": matched_spawn,
                       "componentData": {c: comps[c] for c in matched_map + matched_spawn},
                       "caution": "Map/grid entity or autonomous/entity-replacing spawner: inspect lifecycle and cleanup before spawning. This is static triage, not an assertion of harmful behavior."})

item_ids = {item["id"] for item in items}
source_concrete = {p for p, d in entities.items() if not d["data"].get("abstract", False)}
db_items = {p for p, d in db_entities.items() if not d["meta"].get("abstract") and "Item" in d["meta"].get("components", [])}
component_mismatches = [{"id": item["id"], "sourceOnly": sorted(set(item["effectiveComponents"]) - set(db_entities.get(item["id"], {}).get("meta", {}).get("components", []))),
                         "databaseOnly": sorted(set(db_entities.get(item["id"], {}).get("meta", {}).get("components", [])) - set(item["effectiveComponents"]))}
                        for item in items if set(item["effectiveComponents"]) != set(db_entities.get(item["id"], {}).get("meta", {}).get("components", []))]
family_counts = Counter(family for item in items for family in item["families"])
component_counts = Counter(component for item in items for component in item["effectiveComponents"])
summary = {
    "totals": {"sourceEntityPrototypes": len(entities), "sourceConcreteEntities": len(source_concrete),
               "sourceAbstractEntities": len(entities) - len(source_concrete), "itemsIncludingAbstract": len(items) + len(abstract_items),
               "concreteItems": len(items), "abstractItemsExcluded": len(abstract_items),
               "runtimeCatalogEntities": len(runtime), "itemsInRuntimeCatalog": len(item_ids & runtime),
               "itemsMissingFromRuntimeCatalog": len(item_ids - runtime), "itemsHiddenFromSpawnMenu": sum(item["hideSpawnMenu"] for item in items),
               "itemsWithMultipleParents": sum(len(item["parents"]) > 1 for item in items), "yamlFiles": len(files),
               "yamlParseErrors": len(errors), "duplicatePrototypeDefinitions": len(duplicates),
               "mapOrSpawnerEntitiesForReview": len(review), "mapOrSpawnerItemsForReview": sum(r["isItem"] for r in review)},
    "families": dict(sorted(family_counts.items())), "familiesAreNonExclusive": True,
    "componentTotals": dict(component_counts.most_common()),
    "runtimeComparison": {"sourceOnlyConcreteItemIds": sorted(item_ids - runtime),
                          "runtimeOnlyEntityIds": sorted(runtime - entities.keys()),
                          "runtimeOnlyItemClassification": "unknown: runtime ID-only snapshot cannot establish Item/component data for missing source definitions",
                          "sourceOnlyConcreteEntityIds": sorted(source_concrete - runtime),
                          "sourceAbstractEntityIds": sorted(entities.keys() - source_concrete)},
    "databaseComparison": {"itemsOnlyInCurrentSources": sorted(item_ids - db_items), "itemsOnlyInDatabase": sorted(db_items - item_ids),
                           "componentSetMismatches": component_mismatches},
    "diagnostics": {"parseErrors": errors, "duplicateDefinitions": duplicates,
                    "duplicatePolicy": "same as build_knowledge.py: files sorted; last definition selected; ambiguity retained, not claimed to match engine duplicate loading",
                    "missingParents": sorted(missing_parents), "inheritanceCycles": cycles, "duplicateDeclaredComponents": component_conflicts,
                    "alwaysPushFields": always, "alwaysPushMergeOperations": len(always_merges)},
    "dangerousMapAndSpawnerEntities": review,
}
try:
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
except (OSError, subprocess.CalledProcessError):
    revision = None
metadata = {
    "schemaVersion": 1, "generatedAtUtc": datetime.now(timezone.utc).isoformat(),
    "verification": "source_and_runtime_id_catalog_only; not checked in game",
    "root": str(ROOT), "sourceRevision": revision,
    "database": str(DATABASE), "databaseContentBaseCommit": db_report.get("contentBaseCommit"),
    "runtimeSnapshot": {key: value for key, value in runtime_doc.items() if key != "ids"},
    "runtimeSnapshotSha256": sha256(RUNTIME.read_bytes()).hexdigest(),
    "method": "All entity YAML in the same roots and file order as build_knowledge.py, including EnginePrototypes; component membership uses its parent-list union; component values compose child first then each parent in declared order, with explicit AlwaysPushInheritance exceptions. Abstract is not inherited.",
    "componentDataScope": "effective explicit YAML values only; C# constructor/default values, serializer hooks, runtime initialization, dynamic mutations, and server permission checks are not materialized",
    "componentDataVerification": "source_only_composition; runtime_effective_fields_not_verified",
    "implicitComponentsNotListed": ["Transform", "MetaData"],
    "localizationScope": "ru-RU Fluent messages and simple references resolved statically; full Fluent formatting is not evaluated; raw name/suffix and original source YAML retained",
    "tagEncoding": "custom YAML tags retained as $yamlTag, tagged scalar as $value, tagged sequence as $values",
    "spawnScope": "spawnAllowedByPrototype means nonabstract; hideSpawnMenu is inferred from source categories and component category declarations; neither flag grants current server permissions",
    "limitations": ["Runtime ID snapshot confirms catalog membership, not component equality, default state, or tested item behavior.",
                    "Runtime-only entities have no source definition and therefore cannot be classified as Item from IDs alone.",
                    "Static component category discovery uses indexed C# declarations, not the active component factory.",
                    "Source inheritance and YAML field composition are not native deserialization; source declarations and ancestor IDs are retained for audit."],
}
inventory = {"metadata": metadata, "summary": {key: value for key, value in summary.items() if key != "dangerousMapAndSpawnerEntities"}, "items": items}
for destination, payload, indent in [(OUTPUT, inventory, None),
                                      (SUMMARY, {"metadata": metadata, **summary}, 2)]:
    temporary = destination.with_suffix(".building.json")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=indent,
                                    separators=(",", ":") if indent is None else None), encoding="utf-8")
    temporary.replace(destination)
print(json.dumps(summary["totals"], ensure_ascii=False, indent=2))
print("inventoryBytes", OUTPUT.stat().st_size)
print("summaryBytes", SUMMARY.stat().st_size)
print("runtimeOnly", summary["runtimeComparison"]["runtimeOnlyEntityIds"])
print("diagnostics", {"missingParents": len(missing_parents), "cycles": len(cycles), "componentSetMismatches": len(component_mismatches)})
