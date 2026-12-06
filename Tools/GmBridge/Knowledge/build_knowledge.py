"""Local searchable GM reference. Reads source/snapshots; never changes the game."""
import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import time
import yaml


class Loader(yaml.CSafeLoader):
    pass


def custom_tag(loader, _tag, node):
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    return loader.construct_scalar(node)


Loader.add_multi_constructor("!", custom_tag)
Loader.add_constructor("tag:yaml.org,2002:tuple", lambda loader, node: loader.construct_sequence(node))


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def build(root, commands, runtime, recipes, destination):
    started = time.perf_counter()
    root, destination = Path(root), Path(destination)
    known_commands = {c["name"] for c in commands["commands"]}
    for recipe in recipes:
        missing = set(recipe.get("commands", [])) - known_commands
        if missing:
            raise ValueError(f"Unknown native commands for {recipe['id']}: {sorted(missing)}")
        if recipe.get("verification") == "in_game" and not recipe.get("evidence"):
            raise ValueError(f"Missing in-game evidence: {recipe['id']}")
    runtime_ids = set(runtime.get("entityIds", []))
    prototypes, errors, files, duplicates = {}, [], 0, []
    prototype_roots=(root / "Resources/Prototypes",root / "RobustToolbox/Resources/Prototypes",
                     root / "RobustToolbox/Resources/EnginePrototypes")
    for file in sorted({file for directory in prototype_roots for file in directory.rglob("*.y*ml")}):
        files += 1
        try:
            documents = list(yaml.load_all(file.read_text(encoding="utf-8-sig"), Loader=Loader))
        except (yaml.YAMLError, UnicodeError, OSError) as error:
            errors.append({"file": file.relative_to(root).as_posix(), "error": str(error)[:400]})
            continue
        for document in documents:
            for item in document if isinstance(document, list) else []:
                if not isinstance(item, dict) or "type" not in item or "id" not in item:
                    continue
                key = (str(item["type"]), str(item["id"]))
                source = file.relative_to(root).as_posix()
                if key in prototypes:
                    duplicates.append({"kind": key[0], "id": key[1], "files": [prototypes[key][1], source]})
                prototypes[key] = (item, source)
    component_cache = {}

    def inherited_components(key, visiting=None):
        if key in component_cache:
            return component_cache[key]
        visiting = set() if visiting is None else set(visiting)
        if key in visiting or key not in prototypes:
            return set()
        visiting.add(key)
        item = prototypes[key][0]
        result = set()
        parents = item.get("parent", [])
        if isinstance(parents, str):
            parents = [parents]
        for parent in parents or []:
            result.update(inherited_components((key[0], str(parent)), visiting))
        for comp in item.get("components", []) or []:
            if isinstance(comp, dict) and "type" in comp:
                result.add(str(comp["type"]))
        component_cache[key] = result
        return result

    locale = {}
    locale_root = root / "Resources/Locale/ru-RU"
    for file in sorted(locale_root.rglob("*.ftl")):
        try:
            for match in re.finditer(r"^([\w-]+)\s*=\s*(.+)$", file.read_text(encoding="utf8"), re.M):
                locale[match[1]] = match[2]
        except (OSError, UnicodeError):
            pass
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".building.sqlite3")
    conn = sqlite3.connect(temporary)
    try:
        conn.executescript("""
            DROP TABLE IF EXISTS entries; DROP TABLE IF EXISTS entries_fts; DROP TABLE IF EXISTS metadata;
            CREATE TABLE entries(id INTEGER PRIMARY KEY,kind TEXT,key TEXT,title TEXT,category TEXT,
                priority INTEGER,verification TEXT,body TEXT,source TEXT,meta TEXT);
            CREATE INDEX entry_kind_key ON entries(kind,key);
            CREATE VIRTUAL TABLE entries_fts USING fts5(entry_id UNINDEXED,key,title,body,tokenize='unicode61');
            CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT);
        """)
        counts = Counter()

        def add(kind, key, title, body, source, meta=None, category="", priority=2, verification="source_only"):
            counts[kind] += 1
            cursor = conn.execute("INSERT INTO entries VALUES(NULL,?,?,?,?,?,?,?,?,?)",
                (kind, key, title, category, priority, verification, body, source, json.dumps(meta or {}, ensure_ascii=False)))
            conn.execute("INSERT INTO entries_fts VALUES(?,?,?,?)", (cursor.lastrowid, key, title, body))

        for command in commands["commands"]:
            add("command", command["name"], command.get("description", ""), command.get("help", ""),
                "live-client:commands", {"server": command.get("server"), "permission": "check-current-session"}, verification="catalog_only")
        for key, (item, source) in prototypes.items():
            kind, proto_id = key
            name = locale.get("ent-" + proto_id, item.get("name", proto_id))
            components = sorted(inherited_components(key)) if kind == "entity" else []
            abstract = bool(item.get("abstract", False))
            body = f"{proto_id} {name}\n" + yaml.dump(item, allow_unicode=True, sort_keys=False)
            body += "\nInherited components: " + " ".join(components)
            add(kind, proto_id, str(name), body, source,
                {"abstract": abstract, "parent": item.get("parent", []), "components": components,
                 "runtimeAvailable": proto_id in runtime_ids if kind == "entity" else None},
                verification="runtime_catalog" if kind == "entity" and proto_id in runtime_ids else "source_only")
        for proto_id in sorted(runtime_ids-{key[1] for key in prototypes if key[0]=='entity'}):
            add('entity',proto_id,proto_id,'Native entity prototype; source definition not found in indexed files.',
                'live-client:prototypes',{'runtimeAvailable':True,'sourceMissing':True,'components':[],'abstract':False},verification='runtime_catalog')
        component_types = set()
        source_dirs = [p for p in root.glob("Content.*") if p.is_dir()] + [root / "RobustToolbox/Robust.Shared"]
        for directory in source_dirs:
            for file in sorted(directory.rglob("*Component.cs")):
                text = file.read_text(encoding="utf-8-sig", errors="replace")
                if not re.search(r'(?:\[|,)\s*RegisterComponent(?:Attribute)?\b',text):
                    continue
                for match in re.finditer(r"\bclass\s+(\w+Component)\b", text):
                    component = match[1].removesuffix("Component")
                    prefix = text[text.rfind('}',0,match.start())+1:match.start()]
                    if not re.search(r'(?:\[|,)\s*RegisterComponent(?:Attribute)?\b',prefix) or re.search(r'\babstract\s+(?:partial\s+)?$',prefix):
                        continue
                    override = re.search(r'ComponentProtoName\s*\(\s*"([^"]+)"\s*\)',prefix)
                    if override:
                        component=override[1]
                    else:
                        for side in ('Client','Server','Shared'):
                            if component.startswith(side):
                                component=component[len(side):]
                                break
                    namespace = re.search(r"\bnamespace\s+([\w.]+)", text)
                    full_name=(namespace[1] + "." if namespace else "") + match[1]
                    if (component,full_name) in component_types:
                        continue
                    component_types.add((component,full_name))
                    add("component", component, match[1], text[:18000], file.relative_to(root).as_posix(),
                        {"fullName": full_name, "scope": "source declaration; verify active native component type"})
        for recipe in recipes:
            add("recipe", recipe["id"], recipe["title"], "\n".join([
                " ".join(recipe.get("aliases", [])), " ".join(recipe.get("commands", [])),
                recipe.get("keywords", ""), "\n".join(recipe.get("steps", [])),
                recipe.get("procedure", ""), recipe.get("check", ""), recipe.get("notes", "")]),
                "Tools/GmBridge/Knowledge/recipes.json", recipe,
                category=recipe.get("category", ""), priority=recipe.get("priority", 0), verification=recipe.get("verification", "catalog_only"))
        report = {"schemaVersion": 1, "contentBaseCommit": commands.get("contentBaseCommit"),
            "counts": dict(counts), "total": sum(counts.values()), "yamlFiles": files, "parseErrors": errors,
            "duplicates": duplicates, "runtimeEntityCount": len(runtime_ids),
            "buildSeconds": round(time.perf_counter() - started, 3),
            "caveat": "Sources index possibilities; only evidence-backed recipes are in-game verified. Cached permissions and entity IDs are never authoritative."}
        conn.execute("INSERT INTO metadata VALUES('report',?)", (json.dumps(report, ensure_ascii=False),))
        conn.commit()
    finally:
        conn.close()
    try:
        temporary.replace(destination)
    except PermissionError:
        if not destination.is_file():
            raise
        # Windows cannot rename an SQLite file held by a reader. Publish the
        # completed index via SQLite's transactional backup, not file copying.
        deadline = time.monotonic() + 5
        def progress(status, remaining, total):
            if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) and time.monotonic() > deadline:
                raise TimeoutError('Index has an active reader transaction; old index retained')
        with closing(sqlite3.connect(temporary)) as source, closing(sqlite3.connect(destination)) as target:
            source.backup(target, pages=512, progress=progress, sleep=.05)
        temporary.unlink()
    return report


def search(database, query, kind="", limit=8):
    aliases = {"добавь":"добавить", "отрежь":"отрезать", "отруби":"отрезать", "найди":"найти",
        "вылечи":"вылечить", "оживи":"оживить", "переименуй":"переименовать", "перемести":"переместить",
        "телепортни":"телепорт", "убери":"удалить", "удали":"удалить", "заспавнь":"спавн", "отключи":"выключить", "погаси":"выключить",
        "руки":"рука", "руку":"рука", "рук":"рука", "правые":"правая", "правую":"правая", "правых":"правая",
        "левые":"левая", "левую":"левая", "левых":"левая"}
    stop = {"мне","мой","мою","моему","моей","сделай","пожалуйста","два","две","три","одну","одна","и","в","на","с"}
    words = [word.casefold() for word in re.findall(r"\w+", query, flags=re.UNICODE)]
    terms = list(dict.fromkeys(aliases.get(word,word) for word in words if word not in stop and not word.isdigit()))
    if not terms:
        return []
    expression = " AND ".join('"' + term.replace('"', '""') + '"*' for term in terms)
    conn = sqlite3.connect(f"file:{Path(database).resolve().as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute("""SELECT e.* FROM entries_fts JOIN entries e ON e.id=entries_fts.entry_id
            WHERE entries_fts MATCH ? AND (?='' OR e.kind=?)
            ORDER BY (e.key=? COLLATE NOCASE) DESC,e.priority,bm25(entries_fts),e.key LIMIT ?""",
            (expression, kind, kind, query, max(1, min(limit, 100)))).fetchall()
        return [dict(row) | {"meta": json.loads(row["meta"])} for row in rows]
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    build_parser = sub.add_parser("build")
    build_parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    search_parser = sub.add_parser("search")
    search_parser.add_argument("query")
    search_parser.add_argument("--kind", default="")
    search_parser.add_argument("--limit", type=int, default=8)
    search_parser.add_argument("--full", action="store_true", help="Include complete source/YAML bodies.")
    for command in (build_parser, search_parser):
        command.add_argument("--database", type=Path, default=Path(__file__).resolve().parents[3] / "bin/GmKnowledge/gm.sqlite3")
    args = parser.parse_args()
    if args.action == "build":
        references = args.root / "Tools/GmBridge/skill/ss14-gm-client/references"
        report = build(args.root, read_json(references / "commands.snapshot.json"),
            read_json(references / "prototypes.snapshot.json"), read_json(Path(__file__).with_name("recipes.json")), args.database)
        args.database.with_suffix(".report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
        cards = read_json(Path(__file__).with_name("recipes.json"))
        lines = ["# Карточки задач ГМа", "", "Сгенерировано из recipes.json. Проверка относится к указанному случаю, а не всем вариантам механики.", ""]
        for card in sorted(cards, key=lambda x: (x["priority"], x["category"], x["id"])):
            lines += [f"## {card['title']}", "", f"`{card['id']}` · {card['category']} · приоритет {card['priority']} · `{card['verification']}`", "",
                      card.get("procedure", ""), "", "Проверка: " + card.get("check", ""), ""]
            if card.get("notes"):
                lines += [card["notes"], ""]
            if card.get("testedCase"):
                lines += ["Проверенный случай: " + card["testedCase"], ""]
            lines += ["Команды: " + ", ".join("`" + c + "`" for c in card.get("commands", [])), ""]
        card_text="\n".join(lines).replace('\r\n','\n').replace('\r','\n')
        Path(__file__).with_name("КАРТОЧКИ.md").write_text("\n".join(line.rstrip() for line in card_text.splitlines())+'\n', encoding="utf8", newline='\n')
        command_lines = ["# Штатные команды проверенной сборки", "", "Снимок синтаксиса. Текущие права проверяются сервером, наличие команды не доказывает её разрешение.", ""]
        for command in read_json(references / "commands.snapshot.json")["commands"]:
            command_lines += [f"## `{command['name']}`", "", command.get("description", ""), "", "```text", command.get("help", ""), "```", ""]
        command_text="\n".join(command_lines).replace('\r\n','\n').replace('\r','\n')
        Path(__file__).with_name("КОМАНДЫ.md").write_text("\n".join(line.rstrip() for line in command_text.splitlines())+'\n', encoding="utf8", newline='\n')
        print(json.dumps({k: v for k, v in report.items() if k not in ("duplicates", "parseErrors")}, ensure_ascii=False, indent=2))
    else:
        results = search(args.database, args.query, args.kind, args.limit)
        if not args.full:
            for row in results:
                if row['kind'] != 'recipe':
                    row['body'] = row['body'][:1800]
        print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
