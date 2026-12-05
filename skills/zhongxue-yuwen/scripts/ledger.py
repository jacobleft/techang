#!/usr/bin/env python3
"""Ledger tool: canonical TOML, derived source index, generated Markdown view.

Generic implementation of the zhongxue-yuwen ledger spec (references/sentence-ledger.md).
Adapted from a manuscript reference implementation; project-specific assumptions removed.

Python 3.11+; the standard library is sufficient. TeXcount supplies optional
body-word estimates. Synchronization never writes analytical records.
"""
from __future__ import annotations

import argparse
import bisect
import collections
import copy
import difflib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from typing import Any

DEFAULT_LEDGER: str | None = None  # auto-detect the single *.ledger.toml in the project
NOTICE_TEMPLATE = '<!-- Generated from {name} by zhongxue-yuwen. Edit the TOML and run the ledger tool\'s sync command. -->\n\n'
ANCHOR = re.compile(r'<a id="([^"]+)"></a>')
PLAIN_RANGE = re.compile(r'(?<![\w\[])L(\d+)–(\d+)')

def link_range_re(manuscript: str) -> re.Pattern:
    return re.compile(r'\[L(\d+)\]\(' + re.escape(manuscript) + r'#L\d+\)(?:–(\d+))?')

TOKEN = re.compile(r'\\[A-Za-z@]+|\\.|[A-Za-z]+(?:[\u2019\x27][A-Za-z]+)*|\d+(?:\.\d+)?|[^\s]')
SEP = '\x1f'
SEPARATOR = re.compile(r'^\|(?:\s*:?-+:?\s*\|)+$')


class LedgerError(ValueError):
    pass


def slug(text: str) -> str:
    return re.sub(r'[^a-z0-9]+', '_', text.lower()).strip('_')


def quote(value: str) -> str:
    if '\n' in value and "'''" not in value and all(ord(c) >= 32 or c in '\n\t' for c in value):
        return "'''\n" + value + "'''"
    if '\n' not in value and "'" not in value and '\r' not in value:
        return "'" + value + "'"
    return json.dumps(value, ensure_ascii=False)


def toml_value(value: Any) -> str:
    if isinstance(value, str):
        return quote(value)
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list) and not any(isinstance(x, dict) for x in value):
        return '[' + ', '.join(toml_value(x) for x in value) + ']'
    raise LedgerError(f'Unsupported scalar TOML value: {type(value).__name__}')


def dumps(data: dict[str, Any]) -> str:
    """Serialize nested TOML data without changing arbitrary analytical fields."""
    output: list[str] = []

    def key_name(key: str) -> str:
        return key if re.fullmatch(r'[A-Za-z0-9_-]+', key) else quote(key)

    def emit(obj: dict[str, Any], path: list[str]) -> None:
        for key, value in obj.items():
            if not isinstance(value, dict) and not (isinstance(value, list) and value and isinstance(value[0], dict)):
                output.append(f'{key_name(key)} = {toml_value(value)}')
        for key, value in obj.items():
            target = path + [key]
            name = '.'.join(key_name(x) for x in target)
            if isinstance(value, dict):
                output.extend(['', f'[{name}]'])
                emit(value, target)
            elif isinstance(value, list) and value and isinstance(value[0], dict):
                for child in value:
                    output.extend(['', f'[[{name}]]'])
                    emit(child, target)

    emit(data, [])
    return '\n'.join(output) + '\n'


def strip_comment(line: str) -> str:
    for i, char in enumerate(line):
        if char == '%':
            escapes = len(line[:i]) - len(line[:i].rstrip('\\'))
            if escapes % 2 == 0:
                return line[:i] + ' ' * (len(line) - i)
    return line


class Source:
    """Visible LaTeX tokens retain their raw character and physical-line positions."""

    def __init__(self, text: str, mask_inactive: bool = True):
        self.raw = text
        self.lines = text.splitlines(keepends=True)
        self.line_starts = [0]
        for line in self.lines:
            self.line_starts.append(self.line_starts[-1] + len(line))
        visible: list[str] = []
        inactive = False
        for line in self.lines:
            clean = strip_comment(line) if mask_inactive else line
            if mask_inactive and ('\\begin{comment}' in clean or inactive):
                inactive = '\\end{comment}' not in clean
                clean = ''.join('\n' if x == '\n' else ' ' for x in clean)
            visible.append(clean)
        self.visible = ''.join(visible)
        self.matches = list(TOKEN.finditer(self.visible))
        self.tokens = [m[0] for m in self.matches]
        self.token_char_starts = [m.start() for m in self.matches]
        self.joined = SEP + SEP.join(self.tokens) + SEP
        self.joined_starts: list[int] = []
        cursor = 1
        for token in self.tokens:
            self.joined_starts.append(cursor)
            cursor += len(token) + 1

    @staticmethod
    def tokenize(text: str) -> list[str]:
        return [m[0] for m in TOKEN.finditer(text)]

    def line(self, char: int) -> int:
        return bisect.bisect_right(self.line_starts, char)

    def bounds(self, start: int, end: int) -> tuple[int, int]:
        if not 1 <= start <= end <= len(self.lines):
            raise LedgerError(f'Invalid source range {start}:{end}')
        return self.line_starts[start - 1], self.line_starts[end]

    def span(self, start_token: int, end_token: int) -> dict[str, Any]:
        if end_token <= start_token:
            raise LedgerError('An empty token match cannot identify a source unit')
        a, b = self.matches[start_token].start(), self.matches[end_token - 1].end()
        return {'start': a, 'end': b, 'start_line': self.line(a),
                'end_line': self.line(b - 1),
                'text': '\n'.join(x.rstrip() for x in self.visible[a:b].splitlines()).strip(),
                'token_start': start_token, 'token_end': end_token}

    def find(self, text: str, scope: tuple[int, int] | None = None) -> list[dict[str, Any]]:
        tokens = self.tokenize(text)
        if not tokens:
            return []
        needle = SEP + SEP.join(tokens) + SEP
        found: list[dict[str, Any]] = []
        pos = 0
        while True:
            pos = self.joined.find(needle, pos)
            if pos < 0:
                break
            i = bisect.bisect_left(self.joined_starts, pos + 1)
            hit = self.span(i, i + len(tokens))
            if scope is None or (scope[0] <= hit['start'] and hit['end'] <= scope[1]):
                found.append(hit)
            pos += 1
        return found

    def selector(self, start: int, end: int, file: str, raw: bool = False) -> dict[str, Any]:
        a, b = self.bounds(start, end)
        indices = [i for i, m in enumerate(self.matches) if a <= m.start() < b]
        if not indices:
            raise LedgerError(f'No visible source at {file}:{start}:{end}')
        i, j = indices[0], indices[-1] + 1
        span = self.span(i, j)
        meaningful = [x.strip() for x in self.visible[a:b].splitlines() if x.strip()]
        return {'file': file, 'kind': 'raw' if raw else 'span',
                'text': ' '.join(span['text'].split()),
                'first': meaningful[0], 'last': meaningful[-1],
                'before': ' '.join(self.tokens[max(0, i - 24):i]),
                'after': ' '.join(self.tokens[j:j + 24])}


def table_kind(columns: list[str]) -> str:
    signatures = {
        'Role / contribution': 'front_matter', 'Extent / emphasis': 'section',
        'Topic sentence': 'paragraph', 'Sentence relation': 'sentence',
        'Original caption / assets': 'figure', 'Panel wording': 'panel',
        'Symbol introduction / definition timing': 'equation', 'Context': 'component',
        'Textual check': 'algorithm', 'Command / original instruction': 'algorithm_step',
        'Role / prose owner': 'formal', 'Source citekey': 'citation',
        'Sentence record / source': 'citation_occurrence',
        'Original DL comment': 'annotation', 'Work to do': 'priority',
        'Structure': 'table',
    }
    for header, kind in signatures.items():
        if header in columns:
            return kind
    raise LedgerError(f'Unrecognized ledger table: {columns}')


# Inventory prose is a view of records, not a maintained list: number-words before these
# nouns become {{count:kind:...}} placeholders. Extend the nouns to your own phrasing.
INVENTORY_NOUNS = {
    'section': 'section nodes', 'paragraph': 'prose paragraphs',
    'sentence': 'sentence/continuation units', 'figure': 'figures',
    'panel': 'figure panels', 'equation': 'numbered equation blocks',
    'algorithm': 'algorithm with', 'algorithm_step': 'declarations/steps',
    'property': 'properties', 'definition': 'definition',
    'front_matter': 'front-matter records', 'citation': 'cited works',
    'citation_occurrence': 'individual work-citation occurrences',
}

def migrate(markdown: str, root: Path, manuscript: str | None = None) -> dict[str, Any]:
    """Import all cells and prose; no analysis is summarized or discarded."""
    if manuscript is None:
        candidates = sorted(root.glob('*.tex'))
        if len(candidates) != 1:
            raise LedgerError('Cannot auto-detect manuscript; pass manuscript explicitly')
        manuscript = candidates[0].name
    link_range = link_range_re(manuscript)
    source = Source((root / manuscript).read_text())
    raw_source = Source(source.raw, mask_inactive=False)
    data: dict[str, Any] = {'schema_version': 1, 'manuscript': manuscript,
                            'view': {'file': manuscript + '.ledger.md', 'blocks': [], 'tables': []},
                            'records': []}
    lines = markdown.splitlines(keepends=True)
    buffer: list[str] = []
    paragraph: str | None = None
    section: str | None = None
    ranges: dict[str, tuple[int, int]] = {}
    section_ranges: list[tuple[int, int, str]] = []
    i = 0

    def text_block() -> None:
        if buffer:
            text = ''.join(buffer)
            # Inventory is a view of records, rather than a second maintained list.
            for kind, noun in INVENTORY_NOUNS.items():
                pattern = re.compile(r'(?<![\w])(\d+|one|two|three|four|five|six|seven|eight|nine) ' + re.escape(noun))
                def to_placeholder(m: re.Match[str], kind: str = kind) -> str:
                    return '{{count:' + kind + ':' + ('words' if m[1].isalpha() else 'digits') + '}} ' + noun
                text = pattern.sub(to_placeholder, text)
            # Source coordinates in explanatory prose are derived as well.
            bindings: list[dict[str, Any]] = []
            for m in list(re.finditer(r'at lines (\d+)–(\d+)', text))[::-1]:
                n = len(bindings)
                bindings.append(raw_source.selector(int(m[1]), int(m[2]), manuscript, raw=True))
                text = text[:m.start()] + f'at lines {{{{range:{n}}}}}' + text[m.end():]
            block: dict[str, Any] = {'kind': 'text', 'text': text}
            if bindings:
                block['sources'] = bindings
            data['view']['blocks'].append(block)
            buffer.clear()

    while i < len(lines):
        line = lines[i]
        heading = re.match(r'^#### Sentences in (P\d+)\s*$', line)
        if heading:
            paragraph = heading[1].lower()
        heading = re.match(r'^### (S[\d.]+) ', line)
        if heading:
            section = heading[1].lower()
        if not (line.startswith('| ') and i + 1 < len(lines) and SEPARATOR.match(lines[i + 1].strip())):
            buffer.append(line)
            i += 1
            continue
        text_block()
        columns = line.rstrip('\n')[2:-2].split(' | ')
        kind = table_kind(columns)
        table_id = f'table_{len(data["view"]["tables"]) + 1}'
        table: dict[str, Any] = {'id': table_id, 'kind': kind, 'columns': columns,
                                'header': line, 'separator': lines[i + 1], 'bindings': [], 'records': []}
        for n, column in enumerate(columns):
            display = (n == 0 and kind not in {'priority', 'annotation'}) or column in {'Source', 'Extent / emphasis'}
            table['bindings'].append(('display.' if display else 'reading.') + ('identity' if n == 0 and display else slug(column)))
        i += 2
        while i < len(lines) and lines[i].startswith('| '):
            cells = lines[i].rstrip('\n')[2:-2].split(' | ')
            if len(cells) != len(columns):
                raise LedgerError(f'Malformed Markdown row {i + 1}')
            anchors = ANCHOR.findall(cells[0])
            if anchors:
                identifier = anchors[0]
            elif kind == 'annotation':
                identifier = re.search(r'\[([^\]]+)\]', cells[0])[1]
            else:
                identifier = 'priority:' + slug(cells[0])
            record: dict[str, Any] = {'id': identifier, 'kind': kind,
                                      'aliases': anchors[1:], 'reading': {}, 'display': {}}
            if kind == 'formal':
                record['kind'] = 'definition' if identifier.startswith('d') else 'property'
            if kind == 'sentence':
                record['parent'] = paragraph
                if section:
                    record['section'] = section
            if kind == 'paragraph':
                m = re.search(r'; (S[\d.]+);', cells[0])
                if m:
                    record['parent'] = record['section'] = m[1].lower()
            if kind == 'section' and '.' in identifier:
                record['parent'] = identifier.rsplit('.', 1)[0]
            selectors: list[dict[str, Any]] = []
            unique: dict[tuple[int, int], int] = {}

            def source_placeholder(match: re.Match[str], form: str) -> str:
                a, b = int(match[1]), int(match[2] or match[1])
                key = (a, b)
                if key not in unique:
                    unique[key] = len(selectors)
                    try:
                        selector = source.selector(a, b, manuscript)
                    except LedgerError:
                        # Preserve an obsolete/commented source binding as evidence.
                        # Resolve it against active source (by its label, if present).
                        selector = raw_source.selector(a, b, manuscript)
                        selector['imported_inactive'] = True
                    selectors.append(selector)
                ranges.setdefault(identifier, key)
                return '{{' + form + ':' + str(unique[key]) + '}}'

            for n, cell in enumerate(cells):
                if n == 0 and anchors:
                    cell = ANCHOR.sub('', cell)
                    cell = '{{anchors}}' + cell
                cell = link_range.sub(lambda m: source_placeholder(m, 'source'), cell)
                cell = PLAIN_RANGE.sub(lambda m: source_placeholder(m, 'source_range'), cell)
                if columns[n] == 'Extent / emphasis':
                    m = re.search(r'(\d+) prose words \(([\d.]+)%\)', cell)
                    if m:
                        record['display_counts'] = {'words': int(m[1]), 'percentage': m[2]}
                        cell = cell[:m.start()] + '{{words}} prose words ({{percentage}}%)' + cell[m.end():]
                container, field = table['bindings'][n].split('.', 1)
                record[container][field] = cell
            if selectors:
                record['sources'] = selectors
                if record['kind'] in {'equation', 'figure', 'algorithm', 'property', 'definition'}:
                    labels = re.findall(r'\\label\{([^}]+)\}', selectors[0]['text'])
                    if labels:
                        selectors[0]['label'] = labels[-1]
            if kind == 'section':
                a, b = ranges[identifier]
                section_ranges.append((a, b, identifier))
            data['records'].append(record)
            table['records'].append(identifier)
            i += 1
        data['view']['tables'].append(table)
        data['view']['blocks'].append({'kind': 'table', 'table': table_id})
    text_block()
    by_id = {r['id']: r for r in data['records']}
    for record in data['records']:
        kind = record['kind']
        identifier = record['id']
        if kind in {'panel', 'component', 'algorithm_step', 'citation_occurrence'}:
            key = {'panel': 'parent_record', 'component': 'parent_record',
                   'algorithm_step': 'parent_check', 'citation_occurrence': 'sentence_record_source'}[kind]
            match = re.search(r'\]\(#([^)]*)\)', record['reading'].get(key, ''))
            if match:
                record['parent'] = match[1]
        if identifier in ranges and 'section' not in record:
            a, b = ranges[identifier]
            enclosing = [(d - c, key) for c, d, key in section_ranges if c <= a < d and key != identifier]
            if enclosing:
                record['section'] = min(enclosing)[1]
                if 'parent' not in record and kind not in {'front_matter', 'section'}:
                    record['parent'] = record['section']
        if kind == 'citation':
            key = record['reading']['source_citekey']
            bibliography = Source((root / 'reference.bib').read_text())
            entry = find_bib_entry(bibliography, key)
            if entry:
                selector = bibliography.selector(entry['start_line'], entry['end_line'], 'reference.bib')
                selector.update(kind='bibtex', citekey=key)
                record['sources'] = [selector]
        record.pop('display_counts', None) if kind != 'section' else None
    # Counts are migration evidence, not editable analytical data or synchronization input.
    # Source coordinates and counts are generated; retain the original emphasis string
    # separately so every imported field remains recoverable even without TeXcount.
    for record in data['records']:
        if record.get('display_counts'):
            record['reading']['original_word_estimate'] = record.pop('display_counts')
    validate(data)
    return data


def find_bib_entry(source: Source, key: str) -> dict[str, Any] | None:
    match = re.search(r'(?m)^@\w+\s*\{\s*' + re.escape(key) + r'\s*,', source.visible)
    if not match:
        return None
    depth = 0
    for i in range(source.visible.index('{', match.start()), len(source.visible)):
        char = source.visible[i]
        if char == '{':
            depth += 1
        elif char == '}':
            depth -= 1
            if depth == 0:
                return {'start': match.start(), 'end': i + 1,
                        'start_line': source.line(match.start()), 'end_line': source.line(i)}
    return None


def validate(data: dict[str, Any]) -> None:
    if data.get('schema_version') != 1:
        raise LedgerError('Unsupported ledger schema')
    keys: dict[str, str] = {}
    for record in data['records']:
        for key in [record['id'], *record.get('aliases', [])]:
            if key.casefold() in keys:
                raise LedgerError(f'Duplicate identity or alias: {key}')
            keys[key.casefold()] = record['id']
        if not isinstance(record.get('reading'), dict):
            raise LedgerError(f'{record["id"]}: reading fields are missing')
    for record in data['records']:
        section = record.get('section')
        if section and section.casefold() not in keys:
            raise LedgerError(f'{record["id"]}: unknown section {section}')
        parent = record.get('parent')
        if parent and parent.casefold() not in keys:
            raise LedgerError(f'{record["id"]}: unknown parent {parent}')
        seen = {record['id']}
        while parent:
            identifier = keys[parent.casefold()]
            if identifier in seen:
                raise LedgerError(f'Cyclic parent relationship at {record["id"]}')
            seen.add(identifier)
            parent = next(r for r in data['records'] if r['id'] == identifier).get('parent')
    listed: list[str] = []
    tables = {t['id']: t for t in data['view']['tables']}
    if len(tables) != len(data['view']['tables']):
        raise LedgerError('Duplicate view table identity')
    records = {r['id']: r for r in data['records']}
    for table in tables.values():
        if len(table['bindings']) != len(table['columns']):
            raise LedgerError(f'{table["id"]}: column bindings disagree')
        for identifier in table['records']:
            if identifier.casefold() not in keys:
                raise LedgerError(f'Unknown view record: {identifier}')
            for binding in table['bindings']:
                container, field = binding.split('.', 1)
                if not isinstance(records.get(identifier, {}).get(container, {}).get(field), str):
                    raise LedgerError(f'{identifier}: missing or non-text table field {binding}')
            listed.append(identifier)
    if collections.Counter(listed) != collections.Counter(r['id'] for r in data['records']):
        raise LedgerError('Every record must appear exactly once in the Markdown view')
    for block in data['view']['blocks']:
        if block['kind'] == 'table' and block['table'] not in tables:
            raise LedgerError(f'Unknown view table: {block["table"]}')
    if collections.Counter(b['table'] for b in data['view']['blocks'] if b['kind'] == 'table') != collections.Counter(tables.keys()):
        raise LedgerError('Every table must appear exactly once in the Markdown layout')
    # Links may target a record/alias or an existing Markdown heading.
    text = '\n'.join(b.get('text', '') for b in data['view']['blocks'])
    headings = {re.sub(r'[^\w\- ]', '', m[1].lower()).replace(' ', '-')
                for m in re.finditer(r'^#{1,6} (.+)$', text, re.M)}
    targets = set(keys) | headings
    for record in data['records']:
        for field in ['reading', 'display', 'writing_plan', 'draft_audit']:
            content = json.dumps(record.get(field, {}), ensure_ascii=False)
            for match in re.finditer(r'\]\(#([^)]*)\)', content):
                if match[1].casefold() not in targets:
                    raise LedgerError(f'{record["id"]}: broken internal link #{match[1]}')
        for selector in record.get('sources', []):
            if not all(isinstance(selector.get(key), str) for key in ['file', 'text']):
                raise LedgerError(f'{record["id"]}: incomplete source selector')


class Index:
    def __init__(self, data: dict[str, Any], root: Path):
        self.data, self.root = data, root.resolve()
        self.records = {r['id']: r for r in data['records']}
        self.aliases = {key.casefold(): r['id'] for r in data['records'] for key in [r['id'], *r.get('aliases', [])]}
        self.sources: dict[tuple[str, bool], Source] = {}
        self.results: dict[str, dict[str, Any]] = {}
        self.active: set[str] = set()
        pattern = '|'.join(re.escape(x) for x in sorted(self.aliases, key=len, reverse=True))
        self.reference_pattern = re.compile(r'(?<![\w])(?:' + pattern + r')(?![\w])', re.I)
        self.references = {r['id']: self.record_references(r) for r in data['records']}

    def key(self, identifier: str) -> str:
        try:
            return self.aliases[identifier.casefold()]
        except KeyError as error:
            raise LedgerError(f'Unknown record: {identifier}') from error

    def source(self, file: str, raw: bool = False) -> Source:
        path = (self.root / file).resolve()
        if not path.is_relative_to(self.root):
            raise LedgerError('Source paths must remain within the project')
        key = (file, raw)
        if key not in self.sources:
            self.sources[key] = Source(path.read_text(), mask_inactive=not raw)
        return self.sources[key]

    def record_references(self, record: dict[str, Any]) -> list[str]:
        text = json.dumps(record.get('reading', {}), ensure_ascii=False)
        return sorted({self.aliases[m[0].casefold()] for m in self.reference_pattern.finditer(text)} - {record['id']})

    def resolve_selector(self, selector: dict[str, Any], scope: tuple[int, int] | None = None) -> dict[str, Any]:
        source = self.source(selector['file'], selector.get('kind') == 'raw')
        candidates = source.find(selector['text'], scope)
        if not candidates and scope:
            candidates = source.find(selector['text'])
        if candidates:
            if len(candidates) > 1:
                scores = []
                before = Source.tokenize(selector.get('before', ''))
                after = Source.tokenize(selector.get('after', ''))
                for hit in candidates:
                    a, b = hit['token_start'], hit['token_end']
                    score = int(bool(before) and source.tokens[max(0, a - len(before)):a] == before)
                    score += int(bool(after) and source.tokens[b:b + len(after)] == after)
                    scores.append(score)
                maximum = max(scores)
                candidates = [hit for hit, score in zip(candidates, scores) if score == maximum]
            if len(candidates) == 1:
                hit = candidates[0]
                moved = bool(scope and not (scope[0] <= hit['start'] and hit['end'] <= scope[1]))
                return {**hit, 'file': selector['file'], 'status': 'moved' if moved else 'current'}
            return {'file': selector['file'], 'status': 'ambiguous', 'candidates': [h['start_line'] for h in candidates]}
        # Existing LaTeX labels identify changed environments without relying on line numbers.
        label = selector.get('label')
        if label:
            matches = list(re.finditer(r'\\label\{' + re.escape(label) + r'\}', source.visible))
            if len(matches) == 1:
                location = matches[0].start()
                stack: list[tuple[str, int]] = []
                for match in re.finditer(r'\\(begin|end)\{([^}]+)\}', source.visible):
                    if match[1] == 'begin':
                        stack.append((match[2], match.start()))
                    elif stack and stack[-1][0] == match[2]:
                        environment, start = stack.pop()
                        if start <= location < match.end():
                            first = bisect.bisect_left(source.token_char_starts, start)
                            last = bisect.bisect_left(source.token_char_starts, match.end())
                            return {**source.span(first, last), 'file': selector['file'], 'status': 'changed'}
        if selector.get('kind') == 'bibtex':
            entry = find_bib_entry(source, selector['citekey'])
            if entry:
                return {**entry, 'text': source.visible[entry['start']:entry['end']], 'file': selector['file'], 'status': 'changed'}
        # Stable boundaries locate a changed multi-line unit; identical repeated boundaries
        # are deliberately rejected instead of falling back to a previous ordinal.
        first = selector.get('first', selector['text'])
        last = selector.get('last', selector['text'])
        starts = source.find(first, scope)
        ends = source.find(last, scope)
        if first != last and len(starts) == len(ends) == 1 and starts[0]['start'] <= ends[0]['end']:
            return {**source.span(starts[0]['token_start'], ends[0]['token_end']), 'file': selector['file'], 'status': 'changed'}
        # Context may lie immediately outside the parent, especially at its edges.
        before = source.find(selector.get('before', ''))
        after = source.find(selector.get('after', ''))
        if len(before) == len(after) == 1 and before[0]['token_end'] < after[0]['token_start']:
            hit = source.span(before[0]['token_end'], after[0]['token_start'])
            if scope is None or scope[0] <= hit['start'] and hit['end'] <= scope[1]:
                return {**hit, 'file': selector['file'], 'status': 'changed'}
        return {'file': selector['file'], 'status': 'ambiguous' if len(starts) > 1 or len(ends) > 1 else 'unmatched'}

    def resolve(self, identifier: str) -> dict[str, Any]:
        identifier = self.key(identifier)
        if identifier in self.results:
            return self.results[identifier]
        if identifier in self.active:
            raise LedgerError(f'Cyclic source scope: {identifier}')
        self.active.add(identifier)
        record = self.records[identifier]
        parent = self.resolve(record['parent']) if record.get('parent') else None
        scope = None
        owner = record.get('parent')
        # A missing paragraph must not turn its children into unrestricted matches.
        # Retain the nearest resolvable ancestor's scope and flag an unresolved owner.
        while owner:
            ancestor = self.resolve(owner)
            if ancestor.get('sources'):
                first = ancestor['sources'][0]
                if 'start' in first and first.get('file') == self.data['manuscript']:
                    scope = (first['start'], first['end'])
                    break
            owner = self.records[self.key(owner)].get('parent')
        hits = [self.resolve_selector(selector, scope if selector['file'] == self.data['manuscript'] else None)
                for selector in record.get('sources', [])]
        if hits:
            statuses = {h['status'] for h in hits}
            status = next((x for x in ['ambiguous', 'unmatched', 'changed', 'moved'] if x in statuses), 'current')
        elif parent and record['kind'] in {'panel', 'component'}:
            hits = copy.deepcopy(parent.get('sources', []))
            status = 'current' if parent['status'] == 'current' else 'parent_changed'
        else:
            status = 'not_applicable'
        if parent and parent['status'] in {'ambiguous', 'unmatched', 'parent_unresolved'} and status == 'current':
            status = 'parent_unresolved'
        if record.get('needs_analysis_review') and status in {'current', 'not_applicable'}:
            status = 'needs_review'
        result = {'id': identifier, 'status': status, 'sources': hits}
        self.results[identifier] = result
        self.active.remove(identifier)
        return result

    def build(self) -> dict[str, Any]:
        for identifier in self.records:
            self.resolve(identifier)
        changed = {k for k, v in self.results.items() if v['status'] not in {'current', 'not_applicable'}}
        impacted: set[str] = set(changed)
        for identifier in list(changed):
            parent = self.records[identifier].get('parent')
            while parent:
                parent = self.key(parent)
                impacted.add(parent)
                parent = self.records[parent].get('parent')
        # Include transitive analytical dependents, not just direct links.
        while True:
            previous = set(impacted)
            for identifier, refs in self.references.items():
                if impacted.intersection(refs):
                    impacted.add(identifier)
            if impacted == previous:
                break
        return {'records': self.results, 'references': self.references,
                'changed': sorted(changed), 'impacted': sorted(impacted),
                'counts': dict(collections.Counter(r['kind'] for r in self.records.values()))}

    def word_counts(self) -> dict[str, int | None]:
        executable = shutil.which('texcount')
        counts: dict[str, int | None] = {}
        for identifier, record in self.records.items():
            if record['kind'] != 'section':
                continue
            result = self.resolve(identifier)
            if not executable or not result['sources'] or 'start_line' not in result['sources'][0]:
                counts[identifier] = None
                continue
            hit = result['sources'][0]
            source = self.source(hit['file'])
            # Existing section extents include the next heading as their end boundary.
            body = ''.join(source.lines[hit['start_line'] - 1:hit['end_line'] - 1])
            body = '\n'.join(strip_comment(x) for x in body.splitlines())
            body = re.sub(r'\\begin\{(comment|figure\*?|algorithm\*?)\}.*?\\end\{\1\}', '', body, flags=re.S)
            with tempfile.TemporaryDirectory(prefix='ledger-words-') as directory:
                path = Path(directory) / 'body.tex'
                path.write_text('\\begin{document}\n' + body + '\n\\end{document}')
                output = subprocess.run([executable, '-quiet', str(path)], capture_output=True, text=True, check=True).stdout
            match = re.search(r'Words in text: (\d+)', output)
            counts[identifier] = int(match[1]) if match else None
        return counts


def replace_sources(text: str, results: list[dict[str, Any]]) -> str:
    def render(match: re.Match[str]) -> str:
        form, n = match[1], int(match[2])
        hit = results[n]
        if 'start_line' not in hit:
            return '**source ' + hit['status'] + '**'
        a, b = hit['start_line'], hit['end_line']
        if form == 'range':
            return str(a) + ('–' + str(b) if a != b else '')
        if form == 'source_range':
            return f'L{a}–{b}'
        return f'[L{a}]({hit["file"]}#L{a})' + ('–' + str(b) if a != b else '')
    return re.sub(r'\{\{(source|source_range|range):(\d+)\}\}', render, text)


def render(data: dict[str, Any], index: Index, notice: bool = True,
           ledger_name: str = 'ledger.toml') -> str:
    state = index.build()
    tables = {t['id']: t for t in data['view']['tables']}
    counts = index.word_counts()
    # A section already includes its subsections. Count each top-level body once,
    # using hierarchy rather than manuscript-specific section IDs.
    total = sum(value or 0 for identifier, value in counts.items()
                if not (parent := index.records[identifier].get('parent'))
                or index.records[index.key(parent)]['kind'] != 'section')
    output: list[str] = [NOTICE_TEMPLATE.format(name=ledger_name)] if notice else []
    if any(value is None for value in counts.values()):
        output.append('> **Word estimates:** TeXcount is unavailable or a section is unresolved; imported estimates are retained for those sections.\n\n')
    if state['changed']:
        output.extend(['> **Source review required:** ' + ', '.join(state['changed']) + '. Analytical fields remain the reviewed interpretation.\n\n'])
    for block in data['view']['blocks']:
        if block['kind'] == 'text':
            hits = [index.resolve_selector(s) for s in block.get('sources', [])]
            text = replace_sources(block['text'], hits)
            def inventory(match: re.Match[str]) -> str:
                value = state['counts'].get(match[1], 0)
                words = {0: 'zero', 1: 'one', 2: 'two', 3: 'three', 4: 'four'}
                return words.get(value, str(value)) if match[2] == 'words' else str(value)
            output.append(re.sub(r'\{\{count:([^:}]+):(words|digits)\}\}', inventory, text))
            continue
        table = tables[block['table']]
        output.extend([table['header'], table['separator']])
        for identifier in table['records']:
            record = index.records[identifier]
            result = index.resolve(identifier)
            cells: list[str] = []
            for binding in table['bindings']:
                container, key = binding.split('.', 1)
                cell = record[container][key]
                cell = cell.replace('{{anchors}}', ''.join(f'<a id="{x}"></a>' for x in [identifier, *record.get('aliases', [])]))
                cell = replace_sources(cell, result['sources'])
                if '{{words}}' in cell:
                    value = counts.get(identifier)
                    estimate = record['reading'].get('original_word_estimate', {})
                    if value is None:
                        # Preserve the imported estimate explicitly when TeXcount is unavailable.
                        value = estimate.get('words', 'unavailable')
                        percentage = estimate.get('percentage', 'unavailable')
                    else:
                        percentage = f'{100 * value / total:.1f}' if total else '0.0'
                    cell = cell.replace('{{words}}', str(value)).replace('{{percentage}}', str(percentage))
                cells.append(cell)
            output.append('| ' + ' | '.join(cells) + ' |\n')
    # Planning and draft-audit data are preserved and visible whenever populated.
    phases = [(r, phase) for r in data['records'] for phase in ['writing_plan', 'draft_audit'] if r.get(phase)]
    if phases:
        output.append('\n## Writing plans and draft audits\n\n')
        for record, phase in phases:
            output.append(f'### {record["id"]}: {phase.replace("_", " ")}\n\n')
            for key, value in record[phase].items():
                output.append(f'- **{key}:** {value}\n')
            output.append('\n')
    if state['changed']:
        output.append('\n## Current source requiring review\n\n')
        for identifier in state['changed']:
            result = index.resolve(identifier)
            output.append(f'### {identifier}: {result["status"]}\n\n')
            for hit in result['sources']:
                if hit.get('text'):
                    output.append('```latex\n' + hit['text'] + '\n```\n\n')
    return ''.join(output)


# Advisory per-kind reading-field whitelist (skill rule: prevents hand-edit schema drift).
# Unknown extra fields warn but never fail, so extension kinds stay possible.
KIND_FIELDS = {
    'front_matter': {'content', 'role_contribution', 'meaning', 'role', 'check'},
    'section': {'title_content', 'role', 'relation_to_the_whole', 'original_word_estimate', 'check'},
    'paragraph': {'meaning', 'role', 'topic_sentence', 'connection_from_preceding_paragraph', 'service_point', 'check'},
    'sentence': {'current_wording_equation_markers', 'meaning', 'role_method', 'sentence_relation', 'service_point', 'check'},
    'figure': {'original_caption_assets', 'meaning_type', 'role', 'introduced_or_explicitly_cited_by', 'evaluation', 'check'},
    'equation': {'meaning', 'role', 'symbol_introduction_definition_timing', 'introduced_explicitly_referenced_by', 'service_point_check', 'check'},
    'citation': {'source_citekey', 'identity_status', 'occurrence_records', 'check'},
    'citation_occurrence': {'work_record', 'sentence_record_source', 'check'},
    'annotation': {'original_dl_comment', 'current_manuscript_records', 'check'},
}

def field_warnings(data: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    for record in data['records']:
        whitelist = KIND_FIELDS.get(record.get('kind'))
        if whitelist:
            extra = sorted(set(record.get('reading', {})) - whitelist)
            if extra:
                warnings.append(f"{record['id']} ({record.get('kind')}): nonstandard reading fields {extra}")
    return warnings

def load(path: Path) -> dict[str, Any]:
    data = tomllib.loads(path.read_text())
    validate(data)
    for warning in field_warnings(data):
        print(f'warning: {warning}', file=sys.stderr)
    return data


def verify_import(data: dict[str, Any], original: str, root: Path) -> None:
    """Reconstruct every original cell and narrative block using imported coordinates.

    Coordinates are frozen only for this migration proof. Normal synchronization
    resolves the selectors against active source and exposes pre-existing bad links.
    """
    index = Index(data, root)
    index.build()
    rows: list[str] = []
    lines = original.splitlines()
    inside = False
    for n, line in enumerate(lines):
        if line.startswith('| ') and n + 1 < len(lines) and SEPARATOR.match(lines[n + 1]):
            inside = True
            continue
        if SEPARATOR.match(line):
            continue
        if inside and line.startswith('| '):
            rows.append(line)
        else:
            inside = False
    if len(rows) != len(data['records']):
        raise LedgerError('Imported row count differs')
    for record, row in zip(data['records'], rows):
        ranges: list[tuple[int, int]] = []
        for cell in row[2:-2].split(' | '):
            for pattern in [link_range_re(data['manuscript']), PLAIN_RANGE]:
                for match in pattern.finditer(cell):
                    extent = (int(match[1]), int(match[2] or match[1]))
                    if extent not in ranges:
                        ranges.append(extent)
        result = index.results[record['id']]
        result['status'] = 'current'
        for hit, (start, end) in zip(result['sources'], ranges):
            hit.update(start_line=start, end_line=end, status='current')
    index.word_counts = lambda: {r['id']: r['reading']['original_word_estimate']['words']
                                for r in data['records'] if 'original_word_estimate' in r['reading']}
    restored = render(data, index, notice=False)
    if restored != original:
        difference = '\n'.join(difflib.unified_diff(original.splitlines(), restored.splitlines(), n=2))
        raise LedgerError('Markdown import round trip differs:\n' + difference[:7000])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ledger', type=Path, default=None, help='default: the single *.ledger.toml in the project')
    sub = parser.add_subparsers(dest='command', required=True)
    migration = sub.add_parser('migrate', help='Import the complete existing Markdown ledger')
    migration.add_argument('--from-markdown', type=Path, default=Path('main.tex.ledger.md'))
    migration.add_argument('--force', action='store_true')
    sub.add_parser('sync', help='Refresh the ignored source index and complete Markdown view')
    watching = sub.add_parser('watch', help='Synchronize when the manuscript, bibliography, or TOML changes; Ctrl-C stops')
    watching.add_argument('--interval', type=float, default=1.0, help='Polling interval in seconds (default: 1)')
    generation = sub.add_parser('render', help='Generate the complete Markdown view')
    generation.add_argument('--check', action='store_true')
    generation.add_argument('--without-notice', action='store_true')
    sub.add_parser('check', help='Validate the ledger, source bindings and generated view')
    show = sub.add_parser('show', help='Inspect a record without reading the entire ledger')
    show.add_argument('id')
    show.add_argument('--include-source', action='store_true')
    listing = sub.add_parser('list', help='List records by hierarchy or kind')
    listing.add_argument('--kind')
    listing.add_argument('--parent')
    listing.add_argument('--section')
    impact = sub.add_parser('impact', help='Inspect parents and references affected by records')
    impact.add_argument('ids', nargs='+')
    bind = sub.add_parser('bind', help='Explicitly bind a record after an ambiguous edit')
    bind.add_argument('id')
    bind.add_argument('--lines', required=True, help='Current inclusive start:end lines; not stored as coordinates')
    bind.add_argument('--parent')
    bind.add_argument('--file', help='Source path relative to the project; default: manuscript')
    review = sub.add_parser('review', help='Accept the current source after updating the analytical fields')
    review.add_argument('id')
    args = parser.parse_args(argv)
    if args.ledger is None:
        candidates = sorted(Path.cwd().glob('*.ledger.toml'))
        if len(candidates) != 1:
            raise SystemExit(f'Pass --ledger explicitly; found {[str(c) for c in candidates]} *.ledger.toml here')
        args.ledger = candidates[0]
    path = args.ledger.resolve()
    root = path.parent
    try:
        if args.command == 'watch':
            if args.interval < 0.1:
                raise LedgerError('Watch interval must be at least 0.1 seconds')
            previous = None
            files = {path}
            try:
                seed = load(path)
                files.add(root / seed['manuscript'])
                files.update(root / s['file'] for r in seed['records'] for s in r.get('sources', []))
            except (LedgerError, OSError, tomllib.TOMLDecodeError):
                pass
            try:
                while True:
                    signature = tuple((str(file), file.stat().st_mtime_ns if file.exists() else None)
                                      for file in sorted(files))
                    if signature != previous:
                        main(['--ledger', str(path), 'sync'])
                        previous = signature
                        try:
                            data = load(path)
                            files.update(root / s['file'] for r in data['records'] for s in r.get('sources', []))
                        except (LedgerError, OSError, tomllib.TOMLDecodeError):
                            pass  # Reported by sync; retry after the next saved edit.
                    time.sleep(args.interval)
            except KeyboardInterrupt:
                return 0
        if args.command == 'migrate':
            if path.exists() and not args.force:
                raise LedgerError('Canonical ledger already exists; refusing to overwrite it')
            original = args.from_markdown.read_text()
            data = migrate(original, root)
            encoded = dumps(data)
            decoded = tomllib.loads(encoded)
            if decoded != data:
                raise LedgerError('TOML round trip changed ledger data')
            verify_import(decoded, original, root)
            path.write_text(encoded)
            print(f'Migrated {len(data["records"])} complete records; exact Markdown round trip verified.')
            return 0
        data = load(path)
        index = Index(data, root)
        state = index.build()
        view = root / data['view']['file']
        if args.command in {'sync', 'render', 'check'}:
            text = render(data, index, notice=not getattr(args, 'without_notice', False), ledger_name=path.name)
            if args.command == 'check' or getattr(args, 'check', False):
                if not view.exists() or view.read_text() != text:
                    raise LedgerError('Generated Markdown is stale; run sync')
            else:
                view.write_text(text)
            if args.command == 'sync':
                cache = root / '.ledger-cache' / (path.stem + '.index.json')
                cache.parent.mkdir(exist_ok=True)
                cache.write_text(json.dumps(state, ensure_ascii=False, indent=2) + '\n')
            print(json.dumps({'records': len(data['records']), 'counts': state['counts'],
                              'review_required': state['changed'], 'affected_count': len(state['impacted'])}, ensure_ascii=False))
            return 1 if state['changed'] else 0
        if args.command == 'show':
            key = index.key(args.id)
            record = copy.deepcopy(index.records[key])
            selectors = record.pop('sources', None)
            current = copy.deepcopy(index.resolve(key))
            if not args.include_source:
                for item in current['sources']:
                    item.pop('text', None)
            else:
                record['sources'] = selectors or []
            print(json.dumps({'record': record, 'current': current, 'references': index.references[key]}, ensure_ascii=False, indent=2))
        elif args.command == 'list':
            selected = [r for r in data['records'] if (not args.kind or r['kind'] == args.kind)
                        and (not args.parent or r.get('parent') == index.key(args.parent))
                        and (not args.section or r.get('section') == index.key(args.section))]
            print(json.dumps([{'id': r['id'], 'kind': r['kind'], 'parent': r.get('parent'),
                               'meaning': r['reading'].get('meaning', r['reading'].get('title_content', '')),
                               'status': index.resolve(r['id'])['status']} for r in selected], ensure_ascii=False, indent=2))
        elif args.command == 'impact':
            keys = {index.key(x) for x in args.ids}
            parents: set[str] = set()
            for key in keys:
                parent = index.records[key].get('parent')
                while parent:
                    parent = index.key(parent)
                    parents.add(parent)
                    parent = index.records[parent].get('parent')
            refs = {key for key, values in index.references.items() if keys.intersection(values)}
            print(json.dumps({'changed': sorted(keys), 'parents': sorted(parents), 'referrers': sorted(refs)}, indent=2))
        elif args.command in {'bind', 'review'}:
            record = index.records[index.key(args.id)]
            if args.command == 'bind':
                if not re.fullmatch(r'\d+:\d+', args.lines):
                    raise LedgerError('Use --lines START:END, with inclusive positive line numbers')
                start, end = map(int, args.lines.split(':'))
                file = args.file or data['manuscript']
                selector = index.source(file).selector(start, end, file)
                labels = re.findall(r'\\label\{([^}]+)\}', selector['text'])
                if labels:
                    selector['label'] = labels[-1]
                record['sources'] = [selector]
                if args.parent:
                    record['parent'] = index.key(args.parent)
                record['needs_analysis_review'] = True
            else:
                result = index.resolve(record['id'])
                if not result['sources'] or any('start_line' not in hit for hit in result['sources']):
                    raise LedgerError('Resolve the source ambiguity with bind before accepting review')
                selectors = []
                for old, hit in zip(record.get('sources', []), result['sources']):
                    raw = old.get('kind') == 'raw'
                    selector = index.source(hit['file'], raw).selector(hit['start_line'], hit['end_line'], hit['file'], raw)
                    for key in ['label', 'citekey']:
                        if key in old:
                            selector[key] = old[key]
                    if old.get('kind') == 'bibtex':
                        selector['kind'] = 'bibtex'
                    selectors.append(selector)
                if not selectors:
                    raise LedgerError('Review the owning record for inherited source bindings')
                record['sources'] = selectors
                record['needs_analysis_review'] = False
            validate(data)
            path.write_text(dumps(data))
            print(f'{record["id"]}: source binding updated; analysis review {"required" if record["needs_analysis_review"] else "acknowledged"}.')
        return 0
    except (LedgerError, OSError, subprocess.CalledProcessError, tomllib.TOMLDecodeError) as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
