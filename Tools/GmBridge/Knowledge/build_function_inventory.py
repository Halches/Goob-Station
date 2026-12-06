"""Offline audit queue for every item component; candidates are never game proof."""
import argparse
from collections import defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3

ROOT = Path(__file__).resolve().parents[3]


def masked_source(text):
    # Preserve newlines/offsets while removing comments and string contents.
    pattern = r'//[^\n]*|/\*[\s\S]*?\*/|@"(?:""|[^"])*"|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\''
    return re.sub(pattern, lambda m: ''.join('\n' if c == '\n' else ' ' for c in m[0]), text)


def split_types(text):
    depth, start, result = 0, 0, []
    for i, c in enumerate(text):
        if c == '<':
            depth += 1
        elif c == '>':
            depth -= 1
        elif c == ',' and depth == 0:
            result.append(text[start:i].strip())
            start = i + 1
    return result + [text[start:].strip()]


def subscriptions(text):
    clean = masked_source(text)
    result = []
    for m in re.finditer(r'\bSubscribeLocalEvent\s*<', clean):
        depth, end = 1, m.end()
        while end < len(clean) and depth:
            depth += (clean[end] == '<') - (clean[end] == '>')
            end += 1
        if depth:
            continue
        args = split_types(clean[m.end():end - 1])
        callback = re.match(r'\s*\(\s*([\w.]+)\s*[,)]', clean[end:])
        if len(args) != 2 or not callback:
            continue
        result.append({'componentClass': args[0].split('.')[-1],
                       'event': re.sub(r'\s+', '', args[1]), 'handler': callback[1],
                       'line': text.count('\n', 0, m.start()) + 1})
    return result


def classify_items(items):
    grouped = {}
    for item in sorted(items, key=lambda i: i['id']):
        for component in item['effectiveComponents']:
            row = grouped.setdefault(component, {'component': component, 'itemIds': [],
                'configurationGroups': {}, 'reviewStatus': 'pending', 'gameplayVerification': 'not_inferred'})
            row['itemIds'].append(item['id'])
            data = {k: v for k, v in item.get('componentData', {}).get(component, {}).items() if k != 'type'}
            canonical = json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
            fingerprint = hashlib.sha256(canonical.encode()).hexdigest()
            row['configurationGroups'].setdefault(fingerprint,
                {'sha256': fingerprint, 'sampleConfiguration': data, 'itemIds': []})['itemIds'].append(item['id'])
    for row in grouped.values():
        row['itemCount'] = len(row['itemIds'])
        row['configurationGroups'] = list(row['configurationGroups'].values())
    return grouped


def build(root, inventory_path, database):
    root, inventory_path = Path(root), Path(inventory_path)
    raw = inventory_path.read_bytes()
    inventory = json.loads(raw.decode('utf-8-sig'))
    grouped = classify_items(inventory['items'])
    declarations = defaultdict(list)
    classes = defaultdict(set)
    with closing(sqlite3.connect(Path(database).resolve().as_uri() + '?mode=ro', uri=True)) as db:
        for name, source, meta in db.execute("SELECT key,source,meta FROM entries WHERE kind='component'"):
            if name not in grouped:
                continue
            full_name = json.loads(meta).get('fullName', '')
            declarations[name].append({'path': source, 'class': full_name})
            classes[full_name.split('.')[-1]].add(name)
    # Client-only engine components are outside the old shared-only index.
    # Keep these as unresolved hints rather than pretending an exact declaration match.
    for name in grouped:
        classes[name + 'Component'].add(name)
    handlers, inherited = defaultdict(list), defaultdict(list)
    content_dirs = [p for p in root.glob('Content.*') if p.is_dir()
        and not any(word in p.name for word in ['Tests', 'Benchmarks', 'Packaging', 'Parser', 'Linter'])]
    files = sorted({p for directory in content_dirs + [root / 'RobustToolbox/Robust.Client',
        root / 'RobustToolbox/Robust.Server', root / 'RobustToolbox/Robust.Shared']
        for p in directory.rglob('*.cs') if not {'bin', 'obj'} & set(p.parts)})
    manifest = []
    for file in files:
        raw_source = file.read_bytes()
        text = raw_source.decode('utf-8-sig', errors='replace')
        path = file.relative_to(root).as_posix()
        manifest.append({'path': path, 'sha256': hashlib.sha256(raw_source).hexdigest()})
        for subscription in subscriptions(text):
            for name in classes.get(subscription['componentClass'], []):
                handlers[name].append(subscription | {'path': path})
        # A generic base may subscribe using T. Preserve concrete bindings for manual follow-up.
        clean = masked_source(text)
        for match in re.finditer(r'\bclass\s+(\w+)(?:\s*<[^{};]+>)?\s*:\s*([^{};]+)', clean):
            bases = match[2]
            for component_class in set(re.findall(r'\b\w+Component\b', bases)):
                for name in classes.get(component_class, []):
                    inherited[name].append({'path': path, 'line': text.count('\n', 0, match.start()) + 1,
                        'systemClass': match[1], 'baseDeclaration': re.sub(r'\s+', ' ', bases).strip()})
    for name, row in grouped.items():
        row['declarations'] = declarations[name]
        row['directSubscriptions'] = handlers[name]
        row['genericBindingsToReview'] = inherited[name]
        row['sourceStatus'] = 'candidates_found' if handlers[name] or inherited[name] else 'manual_trace_required'
    manifest_hash = hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return {'schemaVersion': 2, 'overallStatus': 'in_progress',
        'inventorySourceRevision': inventory['metadata'].get('sourceRevision'),
        'scannedSources': {'manifestSha256': manifest_hash, 'fileCount': len(manifest),
            'scope': 'Actual worktree bytes, including uncommitted changes. Independent of inventory revision.',
            'manifest': manifest},
        'inventory': {'path': inventory_path.relative_to(root).as_posix(), 'sha256': hashlib.sha256(raw).hexdigest()},
        'itemCount': len(inventory['items']), 'componentCount': len(grouped), 'sourceFilesScanned': len(files),
        'limitations': ['Syntactic source candidates, not a complete call graph or runtime proof.',
            'Cross-component, global events, dynamic registration and inherited behaviour need manual trace.',
            'One configuration group is not proof of all matching prototypes; engine defaults may be implicit.',
            'Candidate class names can be ambiguous across namespaces; declarations are retained.',
            'No sourceStatus or component membership promotes gameplayVerification.'],
        'components': sorted(grouped.values(), key=lambda r: (-r['itemCount'], r['component']))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--inventory', type=Path, default=ROOT / 'bin/GmKnowledge/items-inventory.json')
    parser.add_argument('--database', type=Path, default=ROOT / 'bin/GmKnowledge/gm.sqlite3')
    parser.add_argument('--output', type=Path, default=ROOT / 'bin/GmKnowledge/function-inventory.json')
    args = parser.parse_args()
    document = build(args.root, args.inventory, args.database)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(document, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: document[k] for k in ['itemCount', 'componentCount', 'sourceFilesScanned']}
        | {'output': str(args.output), 'manualTraceRequired': sum(c['sourceStatus'] == 'manual_trace_required' for c in document['components'])}))


if __name__ == '__main__':
    main()
