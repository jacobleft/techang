# Ledger tool usage

`scripts/ledger.py` is the executable implementation of the ledger spec (`references/sentence-ledger.md`). The TOML ledger is the only editable source; the Markdown view is generated and gitignored; `.ledger-cache/` is a disposable current-source index. Adapted from a manuscript reference implementation.

Python 3.11 or later; no package dependencies. TeXcount supplies optional prose-word estimates; when unavailable, the view explicitly labels retained imported estimates.

## Commands

```sh
python3 scripts/ledger.py sync          # resolve selectors, refresh the view and cache
python3 scripts/ledger.py check         # CI gate: validate + view freshness
python3 scripts/ledger.py watch         # re-sync when manuscript, bibliography, or TOML changes
python3 scripts/ledger.py show P8S2     # inspect one record (aliases resolve, case-insensitive)
python3 scripts/ledger.py show F9 --include-source
python3 scripts/ledger.py list --parent P8
python3 scripts/ledger.py list --kind sentence --section S4.2
python3 scripts/ledger.py impact P8S2 E46
```

`--ledger` defaults to the single `*.ledger.toml` in the current directory. `sync` refreshes source links, counts, review warnings, the generated view, and the ignored JSON index; it never writes TOML or changes analysis. `check` validates identities, aliases, hierarchy, internal links, and view coverage, then checks the generated view and source matches without writing files. Exit codes: 0 current, 1 source review required, 2 invalid data or stale view.

`show` accepts displayed IDs case-insensitively and resolves retained aliases. `--include-source` also shows selector evidence and the current excerpt. `list` filters records. `impact` shows parents and direct analytical referrers; synchronization also computes transitive impact.

## Analytical fields and layout

Each `[[records]]` entry has an immutable `id`, a `kind`, optional `aliases`, `parent` and `section`, and a `reading` table. Analytical column names become descriptive TOML keys; combined fields stay combined. Displayed IDs and positions live in `display.identity`; `view` tables and blocks preserve presentation and navigation. `sources` stores the reviewed source text and matching context — no editable physical line coordinates. `reading.original_word_estimate` retains imported estimates as evidence; live counts are derived when TeXcount is available.

Optional `records.writing_plan` and `records.draft_audit` tables support the skill's planning and checking stages at every level (intended meaning, role, service point, connections, expected effect, role/connection checks, problem flags, revision actions). They appear in the generated view when populated; absent judgments are left absent.

Selectors resolve through whitespace-normalized LaTeX tokens, parent scopes, existing labels, BibTeX keys, stable boundaries, and surrounding context. Selector `first`/`last` default to `text` for single-span units. A per-kind reading-field whitelist warns (never fails) on nonstandard fields to catch schema drift.

Section word percentages use top-level section totals; subsection counts are already included in their parents and do not enlarge the denominator. Imported estimates remain frozen evidence and may differ from current TeXcount results.

## Revising source and analysis

1. Inspect records by ID, revise the manuscript, and run `sync` (or `watch`). Comment-only edits and line wrapping move links without changing analytical data.
2. Review flagged records and dependencies. Update `reading`, `writing_plan`, or `draft_audit` in TOML. Reviewed excerpts remain evidence until deliberately updated; synchronization shows changed current source separately.
3. If a match is ambiguous or missing, explicitly bind it: `python3 scripts/ledger.py bind P8S2 --lines 178:178` selects an inclusive range and stores text/context, not line numbers. `--parent P8` updates ownership after a move; `--file reference.bib` selects another source. Binding marks the record as requiring analytical review.
4. After reviewing meaning and relationships, run `python3 scripts/ledger.py review P8S2`, then `sync`. Review acknowledges the analysis and refreshes the selector; it does not rewrite analytical fields. Reviewing one record does not heal its parents' selectors — review the chain upward. Use `check` before committing.

Matching masks percent comments and `comment` environments. Duplicate candidates without distinguishing evidence stay ambiguous; deleted or split/merged passages require review. The tool does not infer new analytical units, expand LaTeX macros, or evaluate arbitrary TeX conditionals. Allocate new IDs explicitly when adding units, retain old identities as aliases when merging, and update the relevant `view.tables.records` list. Never renumber unaffected records after a move.

## Verification and demo

```sh
python3 scripts/test_ledger.py
python3 scripts/ledger.py check
```

`assets/demo/` is a runnable example manuscript (`main.tex`, `reference.bib`, `main.tex.ledger.toml`) covering every record kind: front matter, sections/subsections, paragraphs, sentences, figure and panels, equations and a component, a table, an algorithm with steps, a definition and a property, citations and occurrences, an annotation, and a priority row. The generated view is regenerated on demand, never committed.

`scripts/test_ledger.py` runs behavioral checks against the demo: structure and kind counts, alias resolution, deterministic render, comment-only edits, source-change flagging with impact propagation, unmatched/ambiguous detection, bind/review workflow, validator rejections (bad parent, duplicate alias, view gaps), the first/last default rule, dumps round trips, and a lossless migrate round trip.

The migration command refuses to overwrite canonical TOML by default. Its verification reconstructs every imported Markdown cell and narrative block exactly using the original coordinates, and verifies a TOML serialization round trip. Normal synchronization then resolves active source independently, so obsolete imported links are exposed rather than treated as authoritative:

```sh
python3 scripts/ledger.py --ledger recovered.ledger.toml migrate --from-markdown main.tex.ledger.md
```

Use Git for history. Generated links and counts replace manual coordinate updates; analytical changes remain deliberate edits to the canonical records.
