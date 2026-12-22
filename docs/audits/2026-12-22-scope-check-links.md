# Scope-check-links (2026-12-22): export/check_links.py enters the mutation scope

`export/check_links.py` came with 0.14.0 beside `markdown/apply_edits.py` and
`project/kdp_description.py`. When those two and `translation/check_translation.py` entered the
scope on 2026-12-18, it stayed outside, unmeasured: it fetches every link with `requests.get`
and looks every host up with `socket.getaddrinfo`, its unit tests replace both, and mutants on
replaced calls measure the replacement (TESTING.md §14.2). ADR-0002 carried it in the exclusion
table with the condition for its entry: a measured score, a survivor triage, and the mutants on
the two calls well under half, as for `utils/git_cache.py`. This round measures all three and
enters the module at the 85 % tier. The scope is twenty-five modules.

## Mutation: the module enters

| Module | On entry (killed / survived / total) | After triage (killed / survived / equivalent / total) | Score | Killed by a new row (A) | Equivalent (B) | Left alive (C) | Threshold |
|---|---|---|---:|---:|---:|---:|---:|
| `export/check_links.py` | 191 / 33 / 224 (85.3 %) | 223 / 0 / 10 / 233 | 100 % | 23 | 10 | 0 | 85 % |

The total moved from 224 to 233: one row of this round reaches the branch of `resolve` for a
host name that cannot be encoded, which no test ran before, and mutmut generates mutants only
for lines a test runs (§14.10). The nine new mutants are in `resolve` and are killed. Every
survivor of the first run is accounted for in the second: 23 killed, 10 annotated, none left.

**A rows** (`tests/unit/test_check_links.py`):

- *The links of a document.* An outside link that follows a link by mail or into the book is
  still read: the loop passes over such a link with `continue`, and `break` in its place lost
  every link after it in the document. No test had a link of another kind before an outside
  one. The documents are read as UTF-8 under `LC_ALL=C` (the `encoding=None` sibling).
- *The name lookup.* It is asked for the host name of the target, without scheme, port or
  path, and for the empty name when the target has none. The stand-in for the lookup took
  whatever it was given until now, so a lookup of `None` passed every test (five mutants: one
  in `resolve`, four on the line of `ask` that passes the name).
- *A host name that cannot be encoded* is unverified, and nothing is fetched. No test raised a
  `UnicodeError` in the lookup before.
- *The report as it is written.* The line of a target is flushed before the next target is
  fetched, which is what the docstring of `check` promises and what a slow server makes
  visible (`flush=True` to `None`, `False` and dropped).
- *The help page.* Help PRESENCE for the EPUB and the two options, the description paragraph,
  and the command's name at the start of the usage line (wording not asserted, §14.8.1). The
  `--timeout` help in capitals fell with them: it turns `%(default)g` into `%(DEFAULT)G`,
  which argparse cannot fill, so the page does not render.

**B clusters** (`.mutmut/equivalent.yaml`, one section dated 2026-12-22), 10: nine §14.8.1
wordings (the description and the three `help=` strings) and one codec alias (`"utf-8"` to
`"UTF-8"`).

## The two calls to the outside

The question the exclusion table asked: how much of the module's mutation surface sits on the
calls that the tests replace?

| Where | Mutants | Share of 233 |
|---|---:|---:|
| the call `requests.get(...)` in `ask`, with its arguments | 16 | 6.9 % |
| the call `socket.getaddrinfo(host, None)` in `resolve` | 3 | 1.3 % |
| both calls | 19 | 8.2 % |
| for comparison, the whole of `ask` and `resolve` | 83 (54 and 29) | 35.6 % |

Counted from the diff `mutmut show` printed for each of the 83 mutants of the two functions in
the third run: a mutant counts for a call when a line it changes lies inside the call
expression. `utils/git_cache.py` entered with 15 of its 72 mutants (20.8 %) on its replaced
`subprocess.run`.

None of the 19 survives. The rows that hold the two calls compare what each was given
with what the module has to pass (the target, the timeout, the client name, redirects
followed, the body left unread; the host name and no port).
What a replaced call cannot show is that the outside behaves as the test says: that a server
that is gone answers 404, or that a resolver reports a missing name with `EAI_NONAME`. That is
the part §14.2 means, and it stays with a run against real addresses.

Two of the module's fourteen imports have a function replaced in its tests (`socket`,
`requests`), under the half that the third inclusion criterion of ADR-0002 sets.

## Specification gaps surfaced by mutation testing (C)

None in this round.

## Source seams noticed, not changed

- `help_output` and `option_help_text` now stand in thirteen test files, `c_locale` in twelve;
  `tests/helpers/cli.py` would dedupe them (the seam of round 3, of 2026-10-17 and of
  2026-12-18, grown by one file).
- `ask` looks a target without a host name up under the empty name (`hostname or ""`). The row
  of this round pins that the lookup is given the empty name and neither `None` nor another
  name; what a resolver answers to the empty name is the resolver's, and no test of this
  repository asks one.

## Tooling

- All three measurements are runs of the nightly workflow (`mutation.yml`), started by
  `workflow_dispatch` on a scratch branch that carried the path, with one more step that kept
  `mutmut show` for the survivors of the module: run 51077334845 on entry (threshold 0), run
  51081039568 after the rows and the annotations (threshold 85), and run 51083482327, which kept
  the diff of every mutant of `ask` and `resolve` for the count above. Nothing ran on a
  developer's machine. The scratch branch had no pull request and goes with the merge of this
  round.
- §14.10: the annotations were written against the ids of the first run, and the rows of this
  round came between the runs. The nine mutants the second run added are in `resolve`; the ten
  annotated ids are in `parse_args` and `outside_links`, and each was compared between the
  runs by the diff `mutmut show` printed: all ten are the same mutation and still survive,
  none moved and none is an orphan. The second run has no survivor that no annotation names.
- The scope is 7316 mutants in 25 modules (7083 without `check_links`). The mutmut step took
  6 min 55 s, 8 min 32 s and 8 min 50 s in the three runs on a GitHub-hosted runner (mutmut
  3.5.0), inside the 45-minute nightly budget.
