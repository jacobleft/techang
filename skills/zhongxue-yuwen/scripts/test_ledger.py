#!/usr/bin/env python3
"""Behavioral checks for scripts/ledger.py against the demo fixture (assets/demo).

Covers all record kinds in the fixture: front matter, sections/subsections,
paragraphs, sentences, figures and panels, equations and components, a table,
an algorithm with steps, a definition and a property, citations and occurrences,
an annotation, and a priority row.

Run: python3.11+ scripts/test_ledger.py
"""
from __future__ import annotations

import contextlib
import copy
import io
import importlib.util
import shutil
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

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
            expected = copy.deepcopy(record['reading'])
            actual = copy.deepcopy(new.records[identifier]['reading'])
            # The rendered view contains live counts, not the frozen estimates
            # from an earlier import. Every analytical field must still match.
            if 'original_word_estimate' in expected:
                expected.pop('original_word_estimate')
                estimate = actual.pop('original_word_estimate')
                live = old.word_counts()[identifier]
                if live is not None:
                    self.assertEqual(estimate['words'], live, identifier)
            self.assertEqual(expected, actual, identifier)

    def test_subsections_do_not_inflate_word_percentage_denominator(self):
        index = ledger.Index(self.data, self.root)
        index.word_counts = lambda: {'s0': 10, 's1': 20, 's2': 30,
                                     's2.1': 15, 's3': 25, 's4': 15}
        text = ledger.render(self.data, index, notice=False)
        self.assertIn('10 prose words (10.0%)', text)
        self.assertIn('15 prose words (15.0%)', text)


def rebound_index(data, identifier):
    for n, record in enumerate(data['records']):
        if record['id'] == identifier:
            return n
    raise AssertionError(f'unknown fixture record {identifier}')


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.original = ('\\section{One}\n'
                         'Alpha establishes the baseline.\n'
                         'Beta explains the result.\n'
                         '\\section{Two}\n'
                         'Gamma follows.\n'
                         '\\end{document}\n')
        self.write(self.original)
        source = ledger.Source(self.original)
        self.data = {'schema_version': 1, 'manuscript': 'main.tex', 'records': [
            {'id': 's1', 'kind': 'section', 'aliases': [], 'reading': {},
             'display': {'identity': '{{anchors}}S1; {{source:0}}'},
             'sources': [source.selector(1, 4, 'main.tex')]},
            {'id': 'p1', 'kind': 'paragraph', 'aliases': [], 'parent': 's1', 'section': 's1',
             'reading': {'meaning': 'Provide the baseline and result.'},
             'display': {'identity': '{{anchors}}P1; {{source:0}}'},
             'sources': [source.selector(2, 3, 'main.tex')]},
            {'id': 'p1s1', 'kind': 'sentence', 'aliases': ['old_sentence'], 'parent': 'p1', 'section': 's1',
             'reading': {'meaning': 'Baseline.', 'method': 'definition', 'service_point': '[P1](#p1)'},
             'display': {'identity': '{{anchors}}P1S1; {{source:0}}'},
             'sources': [source.selector(2, 2, 'main.tex')]},
            {'id': 'p1s2', 'kind': 'sentence', 'aliases': [], 'parent': 'p1', 'section': 's1',
             'reading': {'meaning': 'Result.', 'relation': '[P1S1](#p1s1)'},
             'display': {'identity': '{{anchors}}P1S2; {{source:0}}'},
             'sources': [source.selector(3, 3, 'main.tex')]},
        ], 'view': {'file': 'main.tex.ledger.md', 'blocks': [{'kind': 'table', 'table': 't'}],
                    'tables': [{'id': 't', 'kind': 'fixture', 'columns': ['ID'],
                                'bindings': ['display.identity'], 'header': '| ID |\n',
                                'separator': '| --- |\n', 'records': ['s1', 'p1', 'p1s1', 'p1s2']}]}}

    def write(self, text):
        (self.root / 'main.tex').write_text(text)

    def index(self):
        return ledger.Index(self.data, self.root)

    def cli(self, *args):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return ledger.main(['--ledger', str(self.root / 'main.tex.ledger.toml'), *args])

    def test_duplicate_text_is_ambiguous_without_sufficient_context(self):
        self.write('Repeated instruction.\nRepeated instruction.\n')
        selector = ledger.Source('Repeated instruction.\n').selector(1, 1, 'main.tex')
        selector.update(before='', after='')
        result = self.index().resolve_selector(selector)
        self.assertEqual(result['status'], 'ambiguous')
        self.assertEqual(result['candidates'], [1, 2])

    def test_move_keeps_identity_and_reports_parent_scope_change(self):
        self.write(self.original.replace('Beta explains the result.\n', '').replace(
            'Gamma follows.\n', 'Gamma follows.\nBeta explains the result.\n'))
        index = self.index()
        state = index.build()
        self.assertEqual(index.key('OLD_SENTENCE'), 'p1s1')
        self.assertEqual(index.resolve('p1s2')['status'], 'moved')
        self.assertIn('p1s2', state['changed'])
        self.assertIn('p1', state['impacted'])

    def test_split_merge_and_insertion_require_review(self):
        for replacement in ['Alpha introduces a baseline. It needs qualification.\n',
                            'Alpha establishes the baseline and explains the result.\n',
                            'Alpha establishes the baseline.\nA newly inserted sentence.\n']:
            with self.subTest(replacement=replacement):
                self.write(self.original.replace('Alpha establishes the baseline.\n', replacement))
                state = self.index().build()
                self.assertIn('p1', state['changed'])
                self.assertEqual(len(self.data['records']), 4)
                self.assertEqual(self.data['records'][2]['reading']['meaning'], 'Baseline.')

    def test_deleted_passage_is_not_silently_assigned_to_neighbor(self):
        self.write(self.original.replace('Alpha establishes the baseline.\n', ''))
        result = self.index().resolve('p1s1')
        self.assertIn(result['status'], ['unmatched', 'ambiguous'])

    def test_sync_never_writes_toml_and_check_detects_stale_view(self):
        path = self.root / 'main.tex.ledger.toml'
        path.write_text(ledger.dumps(self.data))
        before = path.read_bytes()
        self.assertEqual(self.cli('sync'), 0)
        self.assertEqual(path.read_bytes(), before)
        self.write('% full-line comment\n' + self.original)
        self.assertEqual(self.cli('check'), 2)
        self.assertEqual(self.cli('sync'), 0)
        self.assertEqual(path.read_bytes(), before)
        self.assertTrue((self.root / '.ledger-cache/main.tex.ledger.index.json').exists())
        self.write(self.original.replace('baseline.', 'different baseline.'))
        self.assertEqual(self.cli('sync'), 1)
        self.assertEqual(path.read_bytes(), before)
        self.assertIn('Source review required', (self.root / 'main.tex.ledger.md').read_text())

    def test_explicit_binding_preserves_analysis_and_requires_review(self):
        path = self.root / 'main.tex.ledger.toml'
        path.write_text(ledger.dumps(self.data))
        meanings = {r['id']: r['reading'] for r in self.data['records']}
        self.assertEqual(self.cli('bind', 'old_sentence', '--lines', '2:2'), 0)
        bound = ledger.load(path)
        record = next(r for r in bound['records'] if r['id'] == 'p1s1')
        self.assertTrue(record['needs_analysis_review'])
        self.assertEqual(self.cli('review', 'P1S1'), 0)
        reviewed = ledger.load(path)
        self.assertEqual({r['id']: r['reading'] for r in reviewed['records']}, meanings)
        self.assertFalse(next(r for r in reviewed['records'] if r['id'] == 'p1s1')['needs_analysis_review'])

    def test_validation_rejects_duplicate_aliases_broken_links_and_cycles(self):
        mutations = [lambda d: d['records'][3]['aliases'].append('OLD_SENTENCE'),
                     lambda d: d['records'][3]['reading'].update(relation='[Missing](#p999)'),
                     lambda d: d['records'][0].update(parent='p1s1'),
                     lambda d: d['view']['tables'][0]['records'].pop()]
        for mutate in mutations:
            data = copy.deepcopy(self.data)
            mutate(data)
            with self.assertRaises(ledger.LedgerError):
                ledger.validate(data)

    def test_environment_label_locates_changed_equation(self):
        old = '\\begin{equation}\nx = y\\label{eq:test}\n\\end{equation}\n'
        source = ledger.Source(old)
        selector = source.selector(1, 3, 'main.tex')
        selector['label'] = 'eq:test'
        self.write(old.replace('x = y', 'x = y + z'))
        result = self.index().resolve_selector(selector)
        self.assertEqual(result['status'], 'changed')
        self.assertIn('y + z', result['text'])

    def test_comments_masking_respects_escaped_percent_and_inactive_environments(self):
        source = ledger.Source('A 10\\% result. % explanation\n\\begin{comment}\nHidden.\n\\end{comment}\nVisible.\n')
        self.assertTrue(source.find('A 10\\% result.'))
        self.assertFalse(source.find('explanation'))
        self.assertFalse(source.find('Hidden.'))
        self.assertTrue(source.find('Visible.'))

    def test_failed_migration_does_not_overwrite_existing_ledger(self):
        path = self.root / 'main.tex.ledger.toml'
        path.write_text('keep this canonical data')
        self.assertEqual(self.cli('migrate'), 2)
        self.assertEqual(path.read_text(), 'keep this canonical data')

    def test_watch_refreshes_after_source_save_without_writing_toml(self):
        path = self.root / 'main.tex.ledger.toml'
        path.write_text(ledger.dumps(self.data))
        before = path.read_bytes()
        pauses = 0

        def source_save(_seconds):
            nonlocal pauses
            pauses += 1
            if pauses == 1:
                self.write('% a saved comment\n' + self.original)
            else:
                raise KeyboardInterrupt

        with patch.object(ledger.time, 'sleep', side_effect=source_save):
            self.assertEqual(self.cli('watch', '--interval', '0.1'), 0)
        self.assertEqual(pauses, 2)
        self.assertEqual(path.read_bytes(), before)
        self.assertIn('[L3](main.tex#L3)', (self.root / 'main.tex.ledger.md').read_text())

    def test_bibliography_review_preserves_citekey_and_entry_selector(self):
        old = '@article{example,\n title={Original result},\n year={2026}\n}\n'
        bibliography = self.root / 'reference.bib'
        bibliography.write_text(old)
        record = self.data['records'][2]
        selector = ledger.Source(old).selector(1, 4, 'reference.bib')
        selector.update(kind='bibtex', citekey='example')
        record['sources'] = [selector]
        path = self.root / 'main.tex.ledger.toml'
        path.write_text(ledger.dumps(self.data))
        bibliography.write_text(old.replace('Original result', 'Revised result'))
        self.assertEqual(self.index().resolve('p1s1')['status'], 'changed')
        self.assertEqual(self.cli('review', 'P1S1'), 0)
        updated = ledger.load(path)['records'][2]['sources'][0]
        self.assertEqual(updated['kind'], 'bibtex')
        self.assertEqual(updated['citekey'], 'example')
        self.assertIn('Revised result', updated['text'])


if __name__ == '__main__':
    unittest.main()
