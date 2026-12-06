import hashlib
import json
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def read(name):
    return json.loads((HERE / name).read_text(encoding='utf-8'))


class SourceFunctionReviewTests(unittest.TestCase):
    def test_source_guidance_is_pinned_and_never_claims_gameplay_verification(self):
        data = read('source-function-reviews.json')
        self.assertEqual('source_review_only', data['verification'])
        self.assertFalse(data['allGameplayVerified'])
        self.assertEqual(776, len(data['components']))
        self.assertEqual(776, len({c['component'] for c in data['components']}))
        self.assertEqual(3019, sum(len(c['mechanics']) for c in data['components']))
        pins = {s['path']: s['sha256'] for s in data['sourceFiles']}
        self.assertEqual(3691, len(pins))
        for relative, digest in pins.items():
            path = (ROOT / relative).resolve()
            self.assertTrue(path.is_relative_to(ROOT))
            self.assertEqual(digest, hashlib.sha256(path.read_bytes()).hexdigest(), relative)
        for component in data['components']:
            self.assertTrue(component['scope'])
            self.assertTrue(component['remainingRuntimeChecks'])
            for mechanic in component['mechanics']:
                source = mechanic['source']
                self.assertIn(source['path'], pins)
                lines = (ROOT / source['path']).read_text(encoding='utf-8-sig').splitlines()
                self.assertGreaterEqual(source['line'], 1)
                self.assertLessEqual(source['line'], len(lines))
                self.assertTrue(mechanic['conditions'])
                self.assertTrue(mechanic['nativeAction'])
                self.assertTrue(mechanic['effect'])

    def test_signal_yaml_inheritance_retains_partial_eof_and_exact_full_node_hashes(self):
        data=read('source-function-reviews.json');entry=next(r for r in data['reviewReports'] if r['domain']=='signal_items');report=json.loads((ROOT/entry['path']).read_text(encoding='utf8'));self.assertEqual(entry['sha256'],hashlib.sha256((ROOT/entry['path']).read_bytes()).hexdigest());audit=report['sourceAudit'];self.assertTrue(audit['allAssignedInventoryYamlBlocksMatched']);self.assertEqual([],audit['inventoryYamlDifferences']);self.assertEqual(20,audit['inventorySampleBlocksChecked']);self.assertEqual(['Igniter'],audit['partialEofBlockIds'])
        nodes={}
        def visit(n):
            nodes[n['id']]=n
            for parent in n['parents']:visit(parent)
        for c in report['components']:
            for detail in c['representativeItemDetails'].values():visit(detail['inheritance'])
        self.assertEqual(35,len(nodes))
        for proto,n in nodes.items():
            text=(ROOT/n['source']['path']).read_text(encoding='utf-8-sig');block=text[n['startIndex']:n['endIndex']];self.assertEqual(n['blockSha256'],hashlib.sha256(block.encode('utf8')).hexdigest(),proto);self.assertGreater(n['endIndex'],n['startIndex'])
        igniter=nodes['Igniter'];text=(ROOT/igniter['source']['path']).read_text(encoding='utf-8-sig');self.assertFalse(text.endswith('\n'));self.assertEqual(len(text),igniter['endIndex']);self.assertEqual(39,igniter['endLine']);self.assertIn('Glass: 25',text[igniter['startIndex']:igniter['endIndex']])

    def test_queue_keeps_source_review_distinct_from_pending_runtime_routes(self):
        data = read('source-function-reviews.json')
        queue = read('catalog-function-queue.json')
        self.assertEqual(queue['inventorySourceRevision'], data['inventorySourceRevision'])
        self.assertEqual(776, queue['sourceReviewedComponentCount'])
        rows = {r['component']: r for r in queue['components']}
        runtime = set(read('catalog-functions-verification.json')['appliedRecipeIds'])
        for component in data['components']:
            row = rows[component['component']]
            self.assertEqual('scoped_source_reviewed', row['sourceReviewStatus'])
            self.assertEqual('source_review_only', row['sourceReview']['verification'])
            self.assertEqual('source-function-reviews.json', row['sourceReview']['file'])
            if row['reviewStatus'] == 'pending':
                self.assertEqual('not_inferred', row['gameplayVerification'])
            else:
                self.assertEqual('partially_reviewed', row['reviewStatus'])
                self.assertEqual('scoped_routes_only', row['gameplayVerification'])
                self.assertTrue(runtime.intersection(row['testedRecipeIds']))
                self.assertTrue(row['remainingChecks'])
            self.assertFalse(row.get('allMatchingVariantsVerified', False))


if __name__ == '__main__':
    unittest.main()
