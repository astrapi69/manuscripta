# manuscripta

[![PyPI](https://img.shields.io/pypi/v/manuscripta.svg)](https://pypi.org/project/manuscripta/)
[![TestPyPI](https://img.shields.io/pypi/v/manuscripta.svg?pypiBaseUrl=https://test.pypi.org&label=TestPyPI)](https://test.pypi.org/project/manuscripta/)
[![Python](https://img.shields.io/pypi/pyversions/manuscripta.svg)](https://pypi.org/project/manuscripta/)
[![tests](https://github.com/astrapi69/manuscripta/actions/workflows/tests.yml/badge.svg)](https://github.com/astrapi69/manuscripta/actions/workflows/tests.yml)
[![coverage](https://codecov.io/gh/astrapi69/manuscripta/graph/badge.svg)](https://codecov.io/gh/astrapi69/manuscripta)
[![mutation testing](https://github.com/astrapi69/manuscripta/actions/workflows/mutation.yml/badge.svg)](https://github.com/astrapi69/manuscripta/actions/workflows/mutation.yml)
[![mutation score](https://img.shields.io/badge/mutation%20score-97.2%25-brightgreen)](docs/audits/current-mutation.md)
[![awesome well-tested: gold](https://raw.githubusercontent.com/awesome-references/awesome-well-tested/main/badges/gold.svg)](https://github.com/awesome-references/awesome-well-tested#python)

Book production pipeline for authors and self-publishers.

Multi-format export (PDF, EPUB, DOCX, HTML, Markdown), audiobook generation, translation, and manuscript tooling,
powered by Pandoc.

## Installation

```bash
pip install manuscripta
```

Or with Poetry:

```bash
poetry add manuscripta
```

## Requirements

- Python 3.11+
- [Pandoc](https://pandoc.org/installing.html) 3.0 or newer installed and available on PATH
- For audiobook generation: internet connection (Edge TTS) or local TTS engine

## Quick Start

Inside your book repository root:

```bash
# Export to PDF
export-pdf

# Export to EPUB with cover
export-ewc --cover assets/covers/cover.jpg

# Export all formats
export-all

# Safe export (no source modifications, good for drafts)
export-pdf-safe

# Generate audiobook
manuscripta-audiobook --engine edge --voice en-US-JennyNeural

# Initialize a new book project
manuscripta-init
```

## Book Repository Structure

Each book repository should follow this layout:

```
my-book/
  manuscript/
    front-matter/
      toc.md
      toc-print.md
      foreword.md
      preface.md
    chapters/
      01-chapter-one.md
      02-chapter-two.md
    back-matter/
      epilogue.md
      glossary.md
      acknowledgments.md
      about-the-author.md
      bibliography.md
      imprint.md
  config/
    metadata.yaml
    export-settings.yaml
    voice-settings.yaml
  assets/
    covers/
    images/
    fonts/
    templates/
  output/
  pyproject.toml
```

## Using images (v0.8.0+)

Images referenced from your Markdown (`![alt](images/foo.png)`) are resolved
against the book repository's `assets/` directory. As of v0.8.0 the library
has an **explicit contract** about where that directory lives — the caller
passes it in, there is no cwd fallback inside the library.

### From the CLI

Invoke from the project root (default behavior — cwd is used as the source
dir at the CLI layer):

```bash
export-pdf
```

Or pass `--source-dir` explicitly to build from anywhere:

```bash
export-pdf --source-dir=/path/to/my-book
```

Missing images fail the build by default. Opt out with `--no-strict-images`
to continue with warnings. Extra asset directories can be appended with
`--resource-path` (repeatable).

### From Python

```python
from pathlib import Path
from manuscripta.export.book import run_export
from manuscripta import ManuscriptaImageError, ManuscriptaLayoutError

try:
    run_export(
        Path("/abs/path/to/my-book"),  # REQUIRED — no cwd fallback
        formats="pdf",
        resource_paths=[Path("/abs/shared/assets")],
        strict_images=True,            # default
    )
except ManuscriptaLayoutError as e:
    print(f"Bad project layout: missing {e.missing}")
except ManuscriptaImageError as e:
    print(f"Unresolved images: {e.unresolved}")
```

`source_dir` must contain `manuscript/`, `config/`, and `assets/` — a
`ManuscriptaLayoutError` is raised otherwise, naming the missing pieces.

Migrating from v0.7.x? See [MIGRATION.md](MIGRATION.md).

## Configuration

### export-settings.yaml

Controls output formats, TOC behavior, and section ordering per book type (ebook, paperback, hardcover, audiobook).

### voice-settings.yaml

TTS configuration: language, voice, and sections to skip during audio generation.

### metadata.yaml

Pandoc metadata: title, author, date, language. The cover commands read `hardcover_cover` and
`cover_look` from it as well (see "Covers for the e-book and KDP").

## Available Commands

### Export

| Command                    | Description               |
|----------------------------|---------------------------|
| `export-pdf` / `export-p`  | Export PDF                |
| `export-epub` / `export-e` | Export EPUB               |
| `export-docx` / `export-d` | Export DOCX               |
| `export-html` / `export-h` | Export HTML               |
| `export-md`                | Export Markdown           |
| `export-all`               | Export all formats        |
| `export-all-with-cover`    | Export all with cover     |
| `export-pvp`               | Print version (paperback) |
| `export-pvh`               | Print version (hardcover) |

All export commands have a `-safe` variant (e.g. `export-pdf-safe`) that skips source preprocessing for fast,
non-destructive draft builds.

Every export command forwards its options to the underlying `full-export` or `print-version-build`
and prints the usage of both with `--help`. An unknown option aborts with exit status 2 before
anything is exported, so a misspelled flag never starts a build with the defaults.

### Print interior from the EPUB

The interior of a paperback or a hardcover can be the e-book on paper: the EPUB's pages and its
own stylesheet, rendered by [WeasyPrint](https://weasyprint.org). It needs the extra `print` and
Pango on the system (on Ubuntu `libpango-1.0-0 libharfbuzz0b libpangoft2-1.0-0
libharfbuzz-subset0`); the margin check needs `pdftoppm` from poppler-utils.

```bash
pip install "manuscripta[print]"

export-epub
manuscripta-print-pdf output/my-book_ebook.epub        # writes output/my-book_paperback.pdf
manuscripta-check-margins output/my-book_paperback.pdf
```

| Command                     | Description                                                          |
|-----------------------------|----------------------------------------------------------------------|
| `manuscripta-print-pdf`     | Print PDF from the EPUB: 6 x 9 in for KDP, table of contents with page numbers, URLs as footnotes, no link annotations |
| `manuscripta-check-margins` | Lists the pages of a PDF with ink near the paper edge; exit status 1 if there are any |

The page, the margins and the rest come from manuscripta's print stylesheet
(`src/manuscripta/data/print.css`). A book adds its own on top: `config/print.css` is used when it
exists, `--css` names others (each a `.css` file). A body font for the print goes there, since fonts
the build machine lacks cannot be embedded. Both print stylesheets come after the EPUB's own, so
they win over its rules of equal specificity without `!important`; a more specific selector of the
e-book still wins.

This route needs none of the print-only sources of the LaTeX print build:

- **No `-print.md` twins for links**: every link whose text is not its URL gets the URL as a
  footnote, so the sections stay the same for e-book and print.
- **No hand-maintained `toc-print.md`**: the table of contents is generated from the chapter
  headings with the real page numbers of the PDF; `toc-print.md` can stay empty for a book whose
  section order names it.

### Outside links of the e-book

`manuscripta-check-links output/my-book_ebook.epub` fetches every `http` and `https` link target of
the EPUB once, redirects followed and the fragment after `#` left off, and prints one line per
target: the verdict, the answer, where a redirect led, and the documents that link to it. The address
a redirect led to is printed without its query, which a server may have signed for the one request;
`?...` marks a query that was left out.

| Verdict      | Answer                                                                 |
|--------------|------------------------------------------------------------------------|
| `ok`         | 200 to 299                                                             |
| `dead`       | 404, 410, or a host name that does not resolve                         |
| `unverified` | everything else: 401, 403, 429, 5xx, no answer in time, no connection  |

A dead link fails the command (exit status 1). An unverified one is listed and counted and fails it
only with `--strict`, since servers that refuse automated clients answer 403 or 429 for pages a
reader opens without trouble. `--timeout SECONDS` sets how long a server may take (default 20). Exit
status 2 means that nothing was checked: no EPUB at the path, a file that is no EPUB, or links but
no server that answered, as on a machine without a network.

### Covers for the e-book and KDP

The e-book cover and the print covers are set on one background image, from the root of the book:

```bash
manuscripta-cover assets/covers/cover.png assets/covers/cover.jpg              # e-book, 1600 x 2560 px
manuscripta-cover --wrap 252 assets/covers/cover.png output/cover-paperback.pdf
size="$(manuscripta-hardcover-size config/metadata.yaml 252)"
manuscripta-cover --hardcover "$size" assets/covers/cover.png output/cover-hardcover.pdf
```

| Command                      | Description                                                         |
|------------------------------|---------------------------------------------------------------------|
| `manuscripta-cover`          | E-book cover (JPEG), or the paperback (`--wrap PAGES`) or hardcover (`--hardcover WIDTHxHEIGHT`) cover for KDP as PDF: back, spine and front |
| `manuscripta-hardcover-size` | Prints the hardcover size KDP named for this page count; stops when the interior has another |

Title, subtitle and author come from `config/metadata.yaml`, the back cover text from
`config/cover-back-page-description.md`, the author text from
`config/cover-back-page-author-introduction.md`, and `assets/author/author-backpage-image.jpeg` is
placed next to it when it exists. The paperback cover follows KDP's formula for 6 x 9 in on white
paper (0.002252 in of spine per page, 0.125 in bleed). For the hardcover KDP publishes no formula:
its cover calculator or upload check names the size for a page count, and the book keeps both in
`config/metadata.yaml`:

```yaml
hardcover_cover:
  size: "14.336x10.417"   # WIDTHxHEIGHT in inches, as KDP named it
  pages: 252              # the interior it is for
```

The look is manuscripta's unless the block `cover_look` in `config/metadata.yaml` names other
values; every key is optional:

```yaml
cover_look:
  claim: "Green isn't tested."   # one short line under the subtitle; none by default
  title_colour: "#ffffff"        # title, author, spine, bold back paragraphs
  text_colour: "#cdd6d0"         # subtitle, back text, author text
  accent_colour: "#ff5ccd"       # the claim and the last back paragraph
  shade_colour: "#040a08"        # the gradients behind the text
  font_bold: InterDisplay-Bold.otf
  font_semibold: InterDisplay-SemiBold.otf
  font_medium: InterDisplay-Medium.otf
  font_regular: InterDisplay-Regular.otf
```

Fonts are file names, looked up in the usual system and user font folders; Inter Display (SIL Open
Font License) is in the Ubuntu package `fonts-inter`. An unknown key in `cover_look` stops the
command, so a typo does not pass unnoticed.

### Audiobook

| Command                 | Description            |
|-------------------------|------------------------|
| `manuscripta-audiobook` | Generate MP3 audiobook |

Engines (`--engine` or `engine:` in `config/voice-settings.yaml`): `edge` (default, online),
`google`, `pyttsx3` (offline), `elevenlabs` (needs `ELEVENLABS_API_KEY`) and `voicestudio`.

`voicestudio` narrates with a voice profile from the local [VoiceStudio](https://voicestudio.sh) app
(cloned from a short sample or designed). The app must be running; its API listens on
`http://localhost:3900` (override with `VOICESTUDIO_URL`). `voice` takes the profile id or name:

```yaml
engine: voicestudio
voice: Asterios   # VoiceStudio profile name or id
language: de
```

### Translation

| Command                | Description                   |
|------------------------|-------------------------------|
| `translate-en-de`      | English to German (DeepL)     |
| `translate-de-en`      | German to English (DeepL)     |
| `translate-en-es`      | English to Spanish (DeepL)    |
| `translate-de-es`      | German to Spanish (DeepL)     |
| `translate-book-en-de` | English to German (LMStudio)  |
| `translate-book-de-en` | German to English (LMStudio)  |
| `translate-book-en-es` | English to Spanish (LMStudio) |
| `translate-book-en-fr` | English to French (LMStudio)  |

#### A translation against its original

A translation may change every word of a manuscript, but no number, no code, no link target and no
structure. `manuscripta-check-translation` compares each Markdown file of the original with the file
of the same path in the translation, without knowing a language:

```bash
# the original on another branch (each edition of a book on its own branch)
manuscripta-check-translation --source-ref origin/develop-de

# the original in a directory
manuscripta-check-translation --source-dir ../my-book-de/manuscript

# another directory for the translation, only some files
manuscripta-check-translation --source-ref origin/develop-de --root manuscript chapters/04-example.md
```

| What is compared            | What may differ                                                        |
|-----------------------------|------------------------------------------------------------------------|
| Numbers outside code        | separators and the order of a date: `1.347` and `1,347` count as 1, 347 |
| Fenced code blocks          | comments, by the block's language, and the words in `\text{...}`      |
| Inline code, link targets, bare URLs | links to an `#anchor`, the title of a link                    |
| Heading levels in order, number of table rows | nothing                                              |
| Lines of prose              | every line: one that stands letter for letter in both is reported |

The last row finds the line nobody translated, which passes every other row. A line counts when it
holds four words or more outside code, link targets and HTML tags, two of them not beginning with a
capital letter, since a row of names stands in both editions by right; what lies in an HTML comment
does not count.

What differs between the editions on purpose stands in `config/translation-check.yaml` of the book
(or the file named with `--config`); an unknown key stops the command:

```yaml
targets:      # link targets and inline code that differ by edition
  "https://example.org/set-de": "https://example.org/set-en"
wording:      # text in code that the translation words in its language
  - source: '(\d+) von (\d+) erkannt'
    translation: '\1 of \2 detected'
unchanged:    # lines that stand in both editions on purpose
  - "Mutation Testing in Practice and its companion project"
```

A `wording` is a regular expression matched in the original's code blocks, inline code and link
targets, and what the translation has in its place.

The report names each file with a difference and the differences per kind, then
`files compared with origin/develop-de: 24, with differences: 0`. Exit status 0 means no difference,
1 a difference or a file the translation lacks, 2 that nothing could be compared: no original at the
ref or in the directory, a named file without an original, a config file that cannot be read.

### Markdown Tools

| Command                    | Description                    |
|----------------------------|--------------------------------|
| `fix-german-quotes`        | Fix German quotation marks     |
| `fix-english-quotes`       | Fix English quotation marks    |
| `fix-french-quotes`        | Fix French quotes and spacing  |
| `fix-spanish-quotes`       | Fix Spanish quotation marks    |
| `replace-md-bullet-points` | Replace markdown bullet points |
| `unbold-md-headers`        | Remove bold from headers       |
| `replace-emojis`           | Replace emojis in markdown     |
| `strip-links`              | Strip links from markdown      |
| `normalize-toc`            | Normalize TOC links            |
| `manuscripta-apply-edits`  | Apply a reviewed list of edits |

`fix-german-quotes` converts straight double quotes `"..."` and English typographic quotes
(`“...”`, `‘...’`) to German `„...“` and `‚...‘`. Straight single quotes `'` are left alone on
purpose: they are indistinguishable from apostrophes (`geht's`), so the tool never touches them.

`fix-english-quotes` converts straight double quotes to `“...”` and straight single quotes to
`‘...’` and the apostrophe `’` (`don’t`, `the students’ books`, `the ’90s`). In English the
closing single quote and the apostrophe are the same character, so only an opening `'` needs
its context: it opens a quotation at the start of a paragraph or after a space, bracket, opening
double quote, emphasis marker or dash. A paragraph whose opening quote is never closed, for
example the elision in `'tis`, keeps its straight opening quotes and gets a warning. Typographic
English quotes are already the target; German `„...“` are left alone.

`fix-french-quotes` and `fix-spanish-quotes` convert straight double quotes to guillemets,
French `« ... »` with a no-break space (U+00A0) inside, Spanish `«...»` without, and set that
spacing for the guillemets already in the text. Straight single quotes and apostrophes are
converted as in English (`l’homme`, `‘significado’`). A top-level English `“...”` pair becomes
guillemets as well; one inside `«...»` stays, since both languages use it as the second level.
Only guillemets that pair up in a paragraph are
respaced: a lone one, such as the marker in `### » Title`, and one next to a hard line break keep
their spacing. `fix-french-quotes` also puts a no-break space before `; : ! ?` (`Quoi ?`),
except where the mark is markup or no punctuation: URLs, times (`10:30`), footnote definitions
(`[^1]:`), table alignment colons (`---:`), HTML entities (`&nbsp;`), `![image]` and `(?)`. All four
commands take the same arguments (`--dry-run`, `--pattern`, `--backup` / `--no-backup`, a file or a
directory). A changed file gets a `.bak` copy next to it unless Git tracks the file, where the copy
is redundant; `--backup` forces the copy and `--no-backup` skips it.

A passage that has to stay as written, such as a block quote that quotes technical text word for
word, goes between two comment lines, which do not show in the book:

```markdown
<!-- quotes: off -->
> ... mit @Tag("ist-verhalten").
<!-- quotes: on -->
```

All four commands leave the two lines and everything between them as they are, quotes and French
spacing alike. Each comment stands on a line of its own; spacing and case are free. A switch ends
the running block, like a code fence, and inside a fenced code block it is code. The switches do not
nest: a second `off` changes nothing, and the first `on` switches on. Inside a switched-off passage
only a code fence and the line that switches on again are read. A passage that is never switched on
again reaches to the end of the file, and the command warns about it.

Any other HTML comment (`<!-- ... -->`) is left as it is too, in a line or over several lines, blank
lines included: a reader never sees it, and a tool may read it as data. A comment runs from `<!--`
to the next `-->`, wherever it opens, so a `<!--` that lacks its `-->` takes the text up to the
`-->` of a later comment, without a warning; inside an open comment a blank line, a code fence and a
switch line are comment text. A comment that is never closed reaches to the end of the file, and the
command warns about it. A quotation mark inside a comment does not count when the marks around it
are paired. Where a comment meets a code span, a single quote or an attribute value:

- A code span is known only as two single backticks with text between them in one line, paired as
  they come from the left. A `<!--` between such a pair opens no comment, and a backtick in a
  comment opens no code span; a code span of two or more backticks shifts the pairs behind it.
- For a straight single quote, which `fix-english-quotes`, `fix-french-quotes` and
  `fix-spanish-quotes` convert, the characters right beside it decide, those of a comment included.
- An attribute value (`key="..."`) is protected from its opening mark to the next `"` of the line,
  also when it opens inside a comment or a code span, so it can reach out of one.

Fenced code blocks are left as they are when their fence starts with three backticks in the first
column; outside a comment, every such line opens or closes a block. A block that is fenced another
way (indented as inside a list item, with `~~~`, behind the `>` of a block quote, or with three
backticks inside a block of four) is not known as code to the four commands: its quotation marks are
converted like text, and a line in it that holds nothing but a switch is read as a switch. A line
that starts with three backticks without
being a fence, such as a code span of three backticks at the start of a line, opens or closes a
block all the same: what stands behind a line that opens is left as it is, up to the next such line
or the end of the file.

`manuscripta-apply-edits EDITS.json` applies a reviewed list of replacements, a JSON list of
`{"file": ..., "old": ..., "new": ...}` objects with an optional `"count"` (default 1); other keys,
such as a note on the reason, are ignored. Each old text has to stand in its file exactly that often
when its turn comes, and the edits of one file apply in the order of the list. When one edit does
not fit, the command lists every edit that does not fit and writes no file, so a list is applied
whole or not at all. `--root DIR` names the folder the paths start from (default: the current
directory), `--check` reports without writing. Exit codes: 0 every edit fits, 1 an edit does not
fit, 2 no list to apply or no root.

### Path Tools

| Command                     | Description                        |
|-----------------------------|------------------------------------|
| `convert-paths-to-absolute` | Convert relative paths to absolute |
| `convert-paths-to-relative` | Convert absolute paths to relative |

### Image Tools

| Command                  | Description                   |
|--------------------------|-------------------------------|
| `convert-images`         | Convert image formats         |
| `generate-images`        | Generate images               |
| `generate-images-deepai` | Generate images via DeepAI    |
| `inject-images`          | Inject images into manuscript |

### Project Management

| Command                       | Description                                   |
|-------------------------------|-----------------------------------------------|
| `manuscripta-init`            | Initialize new book project                   |
| `create-chapters`             | Create chapter files                          |
| `reorder-chapters`            | Reorder and rename chapters                   |
| `update-metadata-values`      | Update metadata values                        |
| `manuscripta-tag`             | Generate release tag message                  |
| `manuscripta-kdp-description` | Check or convert the book description for KDP |

`manuscripta-kdp-description` checks `config/book-description.html`, or the file it is given,
against what KDP takes in a book description, and `--fix` converts it in place. The rules come from
KDP's help page [Supported HTML for Book Description](https://kdp.amazon.com/en_US/help/topic/G201189630)
and from descriptions KDP refused, as a whole and not only the offending part:

| Rule                           | What breaks it                                                        |
|--------------------------------|-----------------------------------------------------------------------|
| Tags                           | a tag other than `br`, `p`, `b`, `em`, `i`, `u`, `h4`, `h5`, `h6`, `ol`, `ul`, `li`; a comment |
| Attributes                     | any attribute                                                         |
| Angle brackets                 | one that opens no tag: `<>`, `<<`, `>>`, `< text`                     |
| Emojis                         | any emoji; a symbol such as U+2713 CHECK MARK is none                 |
| Characters that cannot be seen | control and format characters such as U+200B ZERO WIDTH SPACE         |
| Length                         | more than 4,000 characters, counted with the tags and the white space |

The check prints one line per broken rule with the lines of the file and ends with exit status 1; a
description inside the rules ends with 0. `--dashes` also reports en and em dashes, which KDP takes
and a house style may not.

`--fix` keeps what a reader sees: `h1` to `h3` become `h4`, `strong` becomes `b`, the text of a
`blockquote` becomes italic paragraphs, `hr` is dropped, `a` is reduced to its text, attributes and
comments are removed, an emoji of the bundled map becomes its symbol, characters that cannot be
seen and empty brackets are removed, white space is collapsed and every block stands on its own
line. What needs a decision stays and is reported: another tag, an emoji the map does not know, a
bracket that opens no tag, a description that is too long, and dashes. Exit status 2 means that
nothing was checked: no file at the path, a file that is no UTF-8 text or cannot be written, an
empty description, or one the conversion would leave empty.

### Utilities

| Command           | Description                 |
|-------------------|-----------------------------|
| `pandoc-batch`    | Batch pandoc conversion     |
| `bulk-change-ext` | Bulk change file extensions |
| `clean-git-cache` | Clean git cache             |

## Module Structure

```
manuscripta/
  export/        # PDF, EPUB, DOCX, HTML, Markdown export
  cover/         # E-book cover and KDP print covers
  audiobook/     # TTS-based audiobook generation
    tts/         # Pluggable TTS backends (Edge, gTTS, pyttsx3, ElevenLabs)
  translation/   # DeepL and LMStudio translation
  markdown/      # Markdown processing (quotes, links, emojis, TOC, reviewed edits)
  paths/         # Path conversion (absolute/relative, image tags)
  images/        # Image conversion, generation, injection
  project/       # Project init, chapters, metadata, tagging, KDP description
  config/        # Config file loading
  enums/         # Book type enum
  utils/         # Pandoc batch, git cache, bulk operations
  data/          # Emoji/symbol maps, JSON data files
```

## Development

### Setup

```bash
git clone https://github.com/astrapi69/manuscripta.git
cd manuscripta
make lock-install
```

### Make Targets

Run `make help` for a full list. Key targets:

| Target              | Description                                   |
|---------------------|-----------------------------------------------|
| `make install`      | Install project with all dependencies         |
| `make lock-install` | Lock and install project dependencies         |
| `make update`       | Update dependencies                           |
| `make hooks`        | Install pre-commit hooks                      |
| `make test`         | Run all tests                                 |
| `make test-v`       | Run all tests (verbose)                       |
| `make test-fast`    | Run tests without coverage (faster)           |
| `make test-cov`     | Run tests with coverage report                |
| `make lint`         | Run ruff linter                               |
| `make lint-fix`     | Run ruff linter with auto-fix                 |
| `make format`       | Format code with black                        |
| `make format-check` | Check formatting without changes              |
| `make typecheck`    | Run MyPy type checks                          |
| `make codespell`    | Run codespell                                 |
| `make precommit`    | Run all pre-commit hooks                      |
| `make ci`           | Full CI pipeline (lint + format-check + test) |
| `make bump-patch`   | Bump patch version (0.1.0 -> 0.1.1)           |
| `make bump-minor`   | Bump minor version (0.1.0 -> 0.2.0)           |
| `make bump-major`   | Bump major version (0.1.0 -> 1.0.0)           |
| `make tag-message`  | Generate tag message and create tag           |
| `make build`        | Build distribution package                    |
| `make publish`      | Run CI, build and publish to PyPI             |
| `make publish-test` | Run CI, build and publish to TestPyPI         |
| `make clean`        | Remove build artifacts and caches             |
| `make clean-venv`   | Remove Poetry virtualenv                      |

### Running Tests

```bash
# All tests with coverage
make test

# Quick run without coverage
make test-fast

# Full CI check before committing
make ci
```

### Publishing

Releases are built and published by the `publish` workflow through
[Trusted Publishing](https://docs.pypi.org/trusted-publishers/): no PyPI token is stored, and
exactly the files built once in the workflow are uploaded, with their checksums checked.

```bash
# Dry run on TestPyPI: run the workflow by hand (Actions > publish > Run workflow)
gh workflow run publish.yml

# Release: tag the merged release commit; the tag must name the version in pyproject.toml
git tag -a vX.Y.Z -m "vX.Y.Z" && git push origin vX.Y.Z
```

The publishers are registered once on pypi.org and test.pypi.org (project manuscripta,
Publishing): owner `astrapi69`, repository `manuscripta`, workflow `publish.yml`,
environment `pypi` and `testpypi`. `make publish` and `make publish-test` still upload from a
local build with a stored token, as a fallback.

## Companion Tools

- [manuscript-tools](https://pypi.org/project/manuscript-tools/) - Validation, sanitization and metrics for Markdown
  manuscripts. Install separately for linting capabilities.

## License

MIT
