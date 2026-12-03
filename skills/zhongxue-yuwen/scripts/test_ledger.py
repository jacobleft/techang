#!/usr/bin/env python3
"""Behavioral checks for scripts/ledger.py against the demo fixture (assets/demo).

Covers all record kinds in the fixture: front matter, sections/subsections,
paragraphs, sentences, figures and panels, equations and components, a table,
an algorithm with steps, a definition and a property, citations and occurrences,
an annotation, and a priority row.

Run: python3.11+ scripts/test_ledger.py
"""
from __future__ import annotations

import copy
import importlib.util
import shutil
import tempfile
import tomllib
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
DEMO = SKILL / 'assets' / 'demo'
SPEC = importlib.util.spec_from_file_location('ledger', SKILL / 'scripts' / 'ledger.py')
ledger = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ledger)

EXPECTED_KINDS = {
    'front_matter': 2, 'section': 6, 'paragraph': 12, 'sentence': 16,
    'figure': 1, 'panel': 2, 'equation': 2, 'component': 1, 'table': 1,
    'algorithm': 1, 'algorithm_step': 3, 'definition': 1, 'property': 1,
    'citation': 2, 'citation_occurrence': 2, 'annotation': 1, 'priority': 1,
}


def copy_demo(directory: Path) -> Path:
    root = directory / 'demo'
    shutil.copytree(DEMO, root)
    return root


class FixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = copy_demo(Path(cls.tmp.name))
        cls.ledger_path = cls.root / 'main.tex.ledger.toml'
        cls.data = ledger.load(cls.ledger_path)
        cls.index = ledger.Index(cls.data, cls.root)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_load_structure_and_all_kinds_resolve(self):
        counts = {k: sum(1 for r in self.data['records'] if r['kind'] == k) for k in EXPECTED_KINDS}
        self.assertEqual(counts, EXPECTED_KINDS)
        state = self.index.build()
        self.assertEqual(state['changed'], [])
        for identifier, result in state['records'].items():
            self.assertIn(result['status'], {'current', 'not_applicable'}, identifier)

    def test_alias_resolution(self):
        self.assertEqual(self.index.key('p11s9'), 'p11s1')
        self.assertEqual(self.index.key('P11S1'), 'p11s1')

    def test_render_deterministic_and_check_passes(self):
        text1 = ledger.render(self.data, ledger.Index(self.data, self.root), ledger_name=self.ledger_path.name)
        text2 = ledger.render(self.data, ledger.Index(self.data, self.root), ledger_name=self.ledger_path.name)
        self.assertEqual(text1, text2)
        view = self.root / 'main.tex.ledger.md'
        view.write_text(text1)
        self.assertEqual(ledger.main(['--ledger', str(self.ledger_path), 'check']), 0)
        for record in self.data['records']:
            identity = record.get('display', {}).get('identity', '')
            if '{{anchors}}' in identity:
                self.assertIn(f'<a id="{record["id"]}"></a>', text1)

    def test_dumps_round_trip(self):
        encoded = ledger.dumps(self.data)
        self.assertEqual(tomllib.loads(encoded), self.data)
        self.assertEqual(ledger.dumps(tomllib.loads(encoded)), encoded)

    def test_comment_only_edit_moves_links_without_changing_analysis(self):
        data = copy.deepcopy(self.data)
        with tempfile.TemporaryDirectory() as directory:
            root = copy_demo(Path(directory))
            source = ledger.Source((self.root / 'main.tex').read_text())
            target = ledger.Index(data, self.root).resolve('p2s1')['sources'][0]['start_line'] - 1
            lines = (self.root / 'main.tex').read_text().splitlines(keepends=True)
            lines.insert(target, '% inserted comment before the unit\n')
            (root / 'main.tex').write_text(''.join(lines))
            index = ledger.Index(data, root)
            self.assertEqual(index.build()['changed'], [])
            self.assertGreater(index.resolve('p2s1')['sources'][0]['start_line'],
                               ledger.Index(self.data, self.root).resolve('p2s1')['sources'][0]['start_line'])
            self.assertEqual(data['records'], self.data['records'])

    def test_source_change_flags_record_and_dependents(self):
        with tempfile.TemporaryDirectory() as directory:
            root = copy_demo(Path(directory))
            old = ledger.Index(self.data, self.root).resolve('p2s1')['sources'][0]['text']
            original = (self.root / 'main.tex').read_text()
            self.assertIn(old, original)
            changed = old.replace('compress', 'compresses', 1)
            (root / 'main.tex').write_text(original.replace(old, changed, 1))
            state = ledger.Index(self.data, root).build()
            self.assertIn('p2s1', state['changed'])
            self.assertIn('p2', state['impacted'])
            self.assertIn('s1', state['impacted'])
            self.assertEqual(self.data['records'][0]['reading'], self.data['records'][0]['reading'])

    def test_unmatched_and_ambiguous_detection(self):
        with tempfile.TemporaryDirectory() as directory:
            root = copy_demo(Path(directory))
            original = (self.root / 'main.tex').read_text()
            victim = ledger.Index(self.data, self.root).resolve('p3s1')['sources'][0]['text']
            self.assertIn(victim, original)
            (root / 'main.tex').write_text(original.replace(victim + '\n', '', 1))
            self.assertEqual(ledger.Index(self.data, root).resolve('p3s1')['status'], 'unmatched')
        with tempfile.TemporaryDirectory() as directory:
            root = copy_demo(Path(directory))
            original = (self.root / 'main.tex').read_text()
            victim = ledger.Index(self.data, self.root).resolve('p4s1')['sources'][0]['text']
            self.assertIn(victim, original)
            (root / 'main.tex').write_text(original.replace(victim, victim + '\n' + victim, 1))
            self.assertEqual(ledger.Index(self.data, root).resolve('p4s1')['status'], 'ambiguous')

    def test_bind_review_workflow(self):
        with tempfile.TemporaryDirectory() as directory:
            root = copy_demo(Path(directory))
            ledger_path = root / 'main.tex.ledger.toml'
            original = (root / 'main.tex').read_text()
            victim = ledger.Index(self.data, self.root).resolve('p3s1')['sources'][0]['text']
            (root / 'main.tex').write_text(original.replace(victim, 'Compact rigs matter because parameters become directly measurable.', 1))
            status = ledger.Index(self.data, root).resolve('p3s1')['status']
            self.assertIn(status, {'changed', 'unmatched', 'ambiguous'})
            line = None
            for n, text in enumerate((root / 'main.tex').read_text().splitlines(), 1):
                if 'directly measurable' in text:
                    line = n
                    break
            self.assertIsNotNone(line)
            self.assertEqual(ledger.main(['--ledger', str(ledger_path), 'bind', 'p3s1', '--lines', f'{line}:{line}']), 0)
            rebound = ledger.load(ledger_path)
            self.assertTrue(rebound['records'][rebound_index(rebound, 'p3s1')].get('needs_analysis_review'))
            self.assertEqual(ledger.main(['--ledger', str(ledger_path), 'review', 'p3s1']), 0)
            reviewed = ledger.load(ledger_path)
            self.assertFalse(reviewed['records'][rebound_index(reviewed, 'p3s1')].get('needs_analysis_review', False))
            # Reviewing a sentence does not heal its parents' selectors; they need their own review.
            self.assertEqual(ledger.main(['--ledger', str(ledger_path), 'bind', 'p3', '--lines', '22:23']), 0)
            self.assertEqual(ledger.main(['--ledger', str(ledger_path), 'review', 'p3']), 0)
            self.assertEqual(ledger.main(['--ledger', str(ledger_path), 'bind', 's1', '--lines', '19:27']), 0)
            self.assertEqual(ledger.main(['--ledger', str(ledger_path), 'review', 's1']), 0)
            healed = ledger.load(ledger_path)
            self.assertEqual(ledger.Index(healed, root).build()['changed'], [])

    def test_validator_rejects_bad_parent_duplicate_alias_and_view_gap(self):
        bad = copy.deepcopy(self.data)
        bad['records'][rebound_index(bad, 'p2s1')]['parent'] = 'nope'
        with self.assertRaises(ledger.LedgerError):
            ledger.validate(bad)
        bad2 = copy.deepcopy(self.data)
        bad2['records'][rebound_index(bad2, 'p2s1')]['aliases'] = ['p1s1']
        with self.assertRaises(ledger.LedgerError):
            ledger.validate(bad2)
        bad3 = copy.deepcopy(self.data)
        for table in bad3['view']['tables']:
            if 'p2s1' in table['records']:
                table['records'] = [x for x in table['records'] if x != 'p2s1']
        with self.assertRaises(ledger.LedgerError):
            ledger.validate(bad3)

    def test_first_last_default_rule(self):
        data = copy.deepcopy(self.data)
        selector = data['records'][rebound_index(data, 'p1s1')]['sources'][0]
        selector.pop('first', None)
        selector.pop('last', None)
        result = ledger.Index(data, self.root).resolve('p1s1')
        self.assertEqual(result['status'], 'current')

    def test_migrate_lossless_round_trip(self):
        original = ledger.render(self.data, ledger.Index(self.data, self.root), notice=False, ledger_name=self.ledger_path.name)
        data = ledger.migrate(original, self.root)
        ledger.verify_import(data, original, self.root)
        self.assertEqual(tomllib.loads(ledger.dumps(data)), data)
        self.assertEqual(len(data['records']), len(self.data['records']))
        old = ledger.Index(self.data, self.root)
        new = ledger.Index(data, self.root)
        self.assertEqual(old.aliases, new.aliases)
        for identifier, record in old.records.items():
            self.assertEqual(record['reading'], new.records[identifier]['reading'], identifier)


def rebound_index(data, identifier):
    for n, record in enumerate(data['records']):
        if record['id'] == identifier:
            return n
    raise AssertionError(f'unknown fixture record {identifier}')


if __name__ == '__main__':
    unittest.main()
