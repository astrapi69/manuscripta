# Scope-new-commands (2026-12-18): apply_edits, kdp_description and check_translation enter the mutation scope

Releases 0.14.0 and 0.15.0 brought four modules: `markdown/apply_edits.py`,
`project/kdp_description.py`, `translation/check_translation.py` and `export/check_links.py`.
The first three are CORE pure logic behind an argparse front, each at 99 % line coverage. This
round measures them, triages every survivor per TESTING.md §14.5 and enters all three at the
85 % tier. The scope is twenty-four modules. `export/check_links.py` is not measured yet and
stays out until it is (see "Left outside" below).

## Mutation: three modules enter

| Module | On entry (killed / survived / total) | After triage (killed / survived / equivalent / total) | Score | Killed by a new row (A) | Equivalent (B) | Left alive (C) | Threshold |
|---|---|---|---:|---:|---:|---:|---:|
| `markdown/apply_edits.py` | 159 / 28 / 187 (85.0 %) | 172 / 0 / 15 / 187 | 100 % | 13 | 15 | 0 | 85 % |
| `project/kdp_description.py` | 437 / 56 / 493 (88.6 %) | 467 / 3 / 23 / 493 | 99.4 % | 30 | 23 | 3 | 85 % |
| `translation/check_translation.py` | 509 / 75 / 584 (87.2 %) | 543 / 1 / 40 / 584 | 99.8 % | 34 | 40 | 1 | 85 % |

The totals did not move (187, 493, 584): the rows of this round reach no line that no
test ran before, so mutmut generated the same mutants in both runs (§14.10) and every
survivor of the first run is accounted for in the second: 77 killed, 78 annotated, 4 left.

**A rows, `apply_edits`** (`tests/unit/test_apply_edits.py`): two edits that do not fit are
reported on a line each (the `"\n".join` of `main`); help PRESENCE for the list of edits and
the two options, the description paragraph, and the command's name at the start of the usage
line (wording not asserted, §14.8.1).

**A rows, `kdp_description`** (`tests/unit/test_kdp_description.py`): a tag whose attribute is
one capital letter; the first and the last code point of the pictograph blocks, U+1F000 and
U+1FAFF, reported as emojis (the two comparisons at the ends of the range); five conversions
of what is open inside a quote, which hold the block counter and the italic state of `_Writer`
(bold at the start of a quote, a list followed by text, a list inside a list item, a quote that
ends while its list is open, a list in the quote after a first quote); the description read
and the conversion written as UTF-8 under `LC_ALL=C` (the `encoding=None` and dropped
siblings); help PRESENCE for the file and the three options, the description paragraph, the
usage line.

**A rows, `check_translation`** (`tests/unit/test_check_translation.py`): a comment that only
one edition's code block has, in four comment syntaxes (a Java line and a Java block comment, a
Python hash, XML markup); a table row that is indented; lines that do not read as prose and may
stand unchanged in both editions (fewer than four words beside inline code, a link target, an
anchor, a bare URL or a tag, and a line inside a comment of several lines); prose beside a
comment of several lines, which counts; a code block that the end of the file closes; a target
the config maps, found as a bare URL at a line's end and in a link that shows its URL; the
config file read as UTF-8 under `LC_ALL=C`; help PRESENCE for the four options and the files,
the description paragraph, the usage line.

**B clusters** (`.mutmut/equivalent.yaml`, one section dated 2026-12-18): `apply_edits`, 15:
ten §14.8.1 wordings (the description and three `help=` strings), one §14.8.2 message text
(the type named in an `EditListError`), one restated `default=None`, three codec aliases.
`kdp_description`, 23: ten §14.8.1 wordings, one §14.8.3 trampoline default (`findings`,
`dashes`), and twelve argued one by one: two empty text tokens that both consumers absorb, two
token kinds no consumer asks for by name, a `str.count` start of `None`, the line of a length
finding that nothing reads (two), `italic` set to `None` where it is only tested for truth
(two), a split in `_lay_out` that the two substitutions before it have made redundant, two
codec aliases. `check_translation`, 40: eleven §14.8.1 wordings, twelve metavars (the name the
help page shows for a value, `--help` rendering), and seventeen argued one by one: three first
values that are assigned anew before they are read, a fence character that equals its
neighbour, two placeholder texts that both editions pass through alike, two replacements that
hold no digit, a flag only tested for truth, `strict=False` and `check=False` restated (four),
the text a replacement is tried on, a restated `default=None`, two codec aliases.

## Specification gaps surfaced by mutation testing (C)

**`project/kdp_description.py`, `read`, `_lay_out` and `_Writer.text` (3 mutants).** Mutation:
`strip(WHITE)` becomes `strip(None)` at each of the three places; `WHITE` is space, tab, line
feed and carriage return. Current behaviour: a form feed, a vertical tab, a no-break space
(U+00A0) and the other white space Unicode knows are text. A description file that holds
nothing but a no-break space is not "empty", a line of the converted description keeps one at
its end, and text inside a quote that is only a no-break space opens an italic paragraph. What
a specification would need to say: which characters are white space in a description, the
four of `WHITE`, the five of HTML (the four and the form feed), or all that `str.isspace`
takes. The last answer makes the three mutants the intended behaviour; none is pinned.

**`translation/check_translation.py`, `facts` (1 mutant).** Mutation: inline code is replaced
by `"XX XX"` instead of one space before the link targets and the bare URLs are read. Current
behaviour: inline code that touches a bare URL ends it (`` https://a.test/x`y` `` yields the
target `https://a.test/x`), because the code has become a space by then; with the mutant the
letters put in its place would count as part of the URL. What a specification would need to
say: whether a bare URL ends where inline code begins, as it does at white space and at a
closing bracket. The behaviour is not pinned.

## Left outside

`export/check_links.py` (98 % line coverage) is not in the scope and was not measured. It
fetches every link with `requests.get` in `ask` and looks hosts up with `socket.getaddrinfo`
in `resolve`; its unit tests stub both, so mutants on those two calls would measure the stubs
(§14.2). The rest of the module (reading the links out of the EPUB, judging a status, the
report, the exit code) is pure. It can enter after a measured score and a survivor triage, as
`utils/git_cache.py` did around its stubbed `subprocess.run`, if the mutants on the two calls
turn out well under half; ADR-0002 carries it in the exclusion table until then.

## Source seams noticed, not changed

- `help_output` and `option_help_text` now stand in twelve test files, `c_locale` in eleven;
  `tests/helpers/cli.py` would dedupe them (the seam of round 3 and of 2026-10-17, grown by
  the three files of this round).
- The tests of `kdp_description` that came with 0.14.0 compare report and summary lines with
  literals. The rows of this round hold only what such a line starts with and what it names,
  and read the report of a check command as what the command delivers, not as a status line in
  the sense of §14.8.1; the policy does not say which it is.

## Tooling

- Both measurements are runs of the nightly workflow (`mutation.yml`), started by
  `workflow_dispatch` on a scratch branch that carried the three paths, with one more step that
  kept `mutmut show` for every survivor of the three modules: run 50342882259 on entry
  (thresholds 0) and run 50349114281 after the rows and the annotations (thresholds 85).
  Nothing ran on a developer's machine. The scratch branch had no pull request and goes with
  the merge of this round.
- §14.10: the annotations were written against the ids of the first run, and the rows of this
  round came between the runs. The totals of the three modules are the same in both runs, and
  each of the 78 annotated ids was compared
  between the runs by the diff `mutmut show` printed: all 78 are the same mutation and still
  survive, none moved and none is an orphan. The four survivors that no annotation names
  are the four of the section on specification gaps.
- The scope is 7083 mutants in 24 modules (5819 without the three of this round). The
  mutmut step took 8 min 52 s in the first run and 9 min 3 s in the second on a
  GitHub-hosted runner (mutmut 3.5.0), inside the 45-minute nightly budget.
