"""Compact read-only GM lookup. Current state and execution remain in the game client."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
import re
import sqlite3
import time


ROOT = Path(__file__).resolve().parents[3]
RECIPES = Path(__file__).with_name('recipes.json')
DATABASE = ROOT / 'bin/GmKnowledge/gm.sqlite3'
STOP = set('мне меня мой мою моему моей мои пожалуйста давай нужно надо сделай обе оба одну один два две три и в во на с со к ко у из под для чтобы это тут там'.split())
STOP.update('поставь поставить установи установить заспавнь заспавнить создай создать секунд сек секунда секунды секунду seconds second курсор курсоре'.split())
ALIASES = {
    'отрежь': 'отрез', 'отруби': 'отрез', 'отрезать': 'отрез',
    'добавь': 'добав', 'добавить': 'добав',
    'заблокируй': 'заблокир', 'разблокируй': 'разблокир',
    'открой': 'откр', 'закрой': 'закр',
    'включи': 'включ', 'включить': 'включ',
    'выключи': 'выключ', 'выключить': 'выключ', 'отключи': 'выключ', 'отключить': 'выключ', 'погаси': 'выключ',
    'измени': 'измен', 'изменить': 'измен',
    'телепортируй': 'телепорт', 'телепортни': 'телепорт',
    'перемести': 'перемест', 'заполни': 'заполн', 'почини': 'ремонт', 'заделай': 'задела',
    'вылечи': 'вылеч', 'оживи': 'ожив', 'переименуй': 'переимен',
    'удали': 'удал', 'убери': 'убра', 'найди': 'най', 'найти': 'най',
    'поверни': 'поверн',
}
ENDINGS = ('иями', 'ами', 'ями', 'ого', 'ему', 'ому', 'ую', 'ые', 'ой', 'ей', 'ий', 'ый', 'ах', 'ях', 'ам', 'ям', 'ом', 'ем', 'ов', 'ев', 'ть', 'а', 'я', 'у', 'ю', 'ы', 'и', 'е', 'о', 'ь')


def terms(text):
    result = []
    for word in re.findall(r'\w+', text.casefold().replace('ё', 'е')):
        if word in STOP or word.isdecimal():
            continue
        word = ALIASES.get(word, word)
        if re.fullmatch('[а-я]+', word):
            for ending in ENDINGS:
                if word.endswith(ending) and len(word) - len(ending) >= 3:
                    word = word[:-len(ending)]
                    break
        result.append(word)
    return list(dict.fromkeys(result))


def matches(left, right):
    # Russian stems tolerate inflection. Native IDs and field names must keep
    # their exact scope: EnergyDaggerLoud is not the quiet EnergyDagger.
    return left == right or (min(len(left), len(right)) >= 4
        and re.fullmatch('[а-я]+', left) and re.fullmatch('[а-я]+', right)
        and (left.startswith(right) or right.startswith(left)))


ACTION_TERMS = terms('включи включить выключи выключить отключи отключить измени изменить добавь добавить отрежь отрезать заблокируй заблокировать разблокируй разблокировать открой открыть закрой закрыть телепортируй телепортировать перемести переместить заполни заполнить вылечи вылечить оживи оживить переименуй переименовать удали удалить убери убрать найди найти поверни повернуть')


def subject_terms(words):
    return [word for word in words if not any(matches(word, action) for action in ACTION_TERMS)]


def recipe_subject_terms(query, words):
    # Remove explicit location/recipient tails only when ranking procedures.
    # Bare "карта" can mean an ID card and remains an object in catalog search.
    stripped=re.sub(r'\b(?:в\s+комнат\w*|на\s+карт(?:е|ах)|для\s+(?:игрок|персонаж)\w*)\b',
                    '',query,flags=re.I)
    return subject_terms(terms(stripped)) or subject_terms(words)


def requested_parameters(query):
    parameters = {}
    number = r'(-?\d+(?:[.,]\d+)?)'
    match = re.search(number + r'\s*(?:секунд\w*|сек\b|с\b|seconds?\b)', query, re.I)
    if not match:
        match = re.search(r'таймер\w*\s*(?:на|=|:)?\s*' + number, query, re.I)
    if match:
        value = float(match[1].replace(',', '.'))
        parameters['seconds'] = int(value) if value.is_integer() else value
    if re.search(r'\bкурсор\w*', query, re.I):
        parameters['target'] = 'cursor'
    return parameters


def brief_recipe(card):
    keys = ('title', 'category', 'verification', 'procedure', 'check', 'scope', 'commands', 'testedCase', 'execution', 'parameters', 'prototypeIds')
    result = {'kind': 'recipe', 'key': card['id'], 'source': 'Tools/GmBridge/Knowledge/recipes.json'}
    result.update({key: card[key] for key in keys if key in card})
    if card.get('evidence'):
        result['evidence'] = card['evidence']
    return result


@dataclass(frozen=True)
class IndexedRecipe:
    card: dict
    fields: tuple
    heading: frozenset
    procedure_scope: frozenset
    prototypes: frozenset


@dataclass(frozen=True)
class RecipeIndex:
    rows: list
    by_id: dict
    defaults: dict
    prototypes: set
    russian_words: set

    def expand(self, needle):
        if len(needle) < 4 or not re.fullmatch('[а-я]+', needle):
            return {needle}
        return {needle} | {word for word in self.russian_words
                           if word.startswith(needle) or needle.startswith(word)}


@lru_cache(maxsize=4)
def recipe_index(path, modified_ns):
    cards = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    index = RecipeIndex([], defaultdict(list), defaultdict(list), set(), set())
    weights = (('id', 6), ('title', 5), ('keywords', 3), ('procedure', .7), ('check', .3))
    for card in cards:
        fields = tuple((frozenset(terms(card.get(key, ''))), weight) for key, weight in weights)
        heading = frozenset().union(*(words for words, _ in fields[:3]))
        prototypes = frozenset(p.casefold() for p in card.get('prototypeIds', []))
        index.rows.append(IndexedRecipe(card, fields, heading, heading | fields[3][0], prototypes))
        index.by_id[card['id'].casefold()].append(card)
        index.prototypes.update(prototypes)
        if card.get('prototypeDefault'):
            for prototype in prototypes:
                index.defaults[prototype].append(card)
        for words, _ in fields:
            index.russian_words.update(word for word in words
                                       if len(word) >= 4 and re.fullmatch('[а-я]+', word))
    return index


def rank_recipes(index, query, limit):
    wanted = terms(query)
    subjects = recipe_subject_terms(query, wanted)
    if not subjects:
        return []
    expansions = {word: index.expand(word) for word in dict.fromkeys(wanted + subjects)}
    prototypes = index.prototypes.intersection(wanted)
    actions = [word for word in wanted if any(matches(word, action) for action in ACTION_TERMS)]
    ranked = []
    for row in index.rows:
        card = row.card
        if 'prototypeIds' in card and not prototypes.issubset(row.prototypes):
            continue
        action_in_heading = any(not row.heading.isdisjoint(expansions[word]) for word in actions)
        if actions and not action_in_heading:
            continue
        heading_matches = sum(not row.heading.isdisjoint(expansions[word]) for word in subjects)
        # A preserved field mentioned only in a check cannot qualify an action.
        if heading_matches != len(subjects) and not (
            action_in_heading and heading_matches and all(
                not row.procedure_scope.isdisjoint(expansions[word]) for word in subjects
            )
        ):
            continue
        hits = Counter()
        for words, weight in row.fields:
            for needle in wanted:
                if not words.isdisjoint(expansions[needle]):
                    hits[needle] += weight
        if hits:
            ranked.append((len(hits), sum(hits.values()), card.get('priority', 9), card['id'], card))
    ranked.sort(key=lambda row: (-row[0], -row[1], row[2], row[3]))
    return [brief_recipe(row[-1]) for row in ranked[:limit] if row[0] == ranked[0][0]]


def catalog(database, query, kind, limit):
    """Try an exact native ID before a bounded FTS fallback; never scan source files."""
    if not Path(database).is_file():
        return []
    with closing(sqlite3.connect(Path(database).resolve().as_uri() + '?mode=ro', uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM entries WHERE key=? COLLATE NOCASE AND kind<>'recipe' AND (?='' OR kind=?) LIMIT ?", (query.strip(), kind, kind, limit)).fetchall()
        words = subject_terms(terms(query))
        if not rows and words:
            sql = """SELECT e.* FROM entries_fts JOIN entries e ON e.id=entries_fts.entry_id
                WHERE entries_fts MATCH ? AND e.kind<>'recipe' AND (?='' OR e.kind=?)
                ORDER BY bm25(entries_fts),e.priority,e.key LIMIT ?"""
            for conjunction in (' AND ', ' OR '):
                expression = conjunction.join('"' + word.replace('"', '""') + '"*' for word in words)
                rows = conn.execute(sql, (expression, kind, kind, limit)).fetchall()
                if rows or len(words) == 1:
                    break
    return [{key: dict(row).get(key) for key in ('kind', 'key', 'title', 'source', 'verification')} |
            {'excerpt': dict(row).get('body', '')[:900]} for row in rows]


def lookup(query, database=DATABASE, *, recipes_path=RECIPES, kind='', limit=3):
    started = time.perf_counter()
    limit = max(1, min(int(limit), 5))
    route, results = 'recipe-search', []
    if kind in ('', 'recipe'):
        recipes_path = Path(recipes_path).resolve()
        index = recipe_index(str(recipes_path), recipes_path.stat().st_mtime_ns)
        key = query.strip().casefold()
        if key in index.by_id:
            route = 'exact-recipe'
            results = [brief_recipe(card) for card in index.by_id[key][:limit]]
        elif key in index.defaults:
            route = 'exact-prototype-recipe'
            results = [brief_recipe(card) for card in index.defaults[key][:limit]]
        else:
            results = rank_recipes(index, query, limit)
    if not results and kind != 'recipe':
        route = 'catalog'
        results = catalog(database, query, kind, limit)
    return {'mode': 'retrieval_only', 'query': query, 'route': route,
            'parameters': requested_parameters(query), 'liveStateRequired': True,
            'results': results, 'elapsedMs': round((time.perf_counter() - started) * 1000, 3)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('queries', nargs='+', help='One or more quoted independent queries, handled in one process.')
    parser.add_argument('--kind', default='')
    parser.add_argument('--limit', type=int, default=3)
    parser.add_argument('--database', type=Path, default=DATABASE)
    args = parser.parse_args()
    results = [lookup(query, args.database, kind=args.kind, limit=args.limit) for query in args.queries]
    print(json.dumps(results[0] if len(results) == 1 else results, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
