# FranglAI / Andrew R. Williams

Jekyll source for https://www.franglai.com. Content changes remain local until you
deliberately commit, push, and merge to `master`.

## Local editor and preview (WSL Ubuntu)

```bash
cd ~/projects/AndrewRWilliams.github.io
bash scripts/setup.sh       # first use, or after Gemfile changes
bash scripts/preview.sh
```

Open http://localhost:4173/__editor/ for the Markdown editor beside the actual
Jekyll preview. Autosave writes local files after a short pause; it never uses Git.
Turn autosave off for explicit saves, or press Ctrl/Cmd+S. The preview rebuilds
after edits in this editor or an external editor. Build errors appear below the
editor. A file changed externally is not silently overwritten.

Open http://localhost:4173/ for the standalone preview. Both views reload after a
successful build. Stop the server with Ctrl+C. Use `--port 4174` to choose another
port. The editor is bound to loopback only and must not be exposed or deployed.

From Windows PowerShell:

```powershell
wsl -d Ubuntu -- bash /home/williaar/projects/AndrewRWilliams.github.io/scripts/preview.sh
```

Or run `preview.ps1` from this repository. The restart command works after the
Codex session closes.

## What to edit

| File | Purpose |
| --- | --- |
| `index.md` | About text; existing wording retained |
| `work/introduction.md` | Your research introduction; currently blank |
| `_projects/*.md` | Project pages, initially copied verbatim from the Career Inventory |
| `_data/publications.json` | Exported publication metadata |
| `_data/career.json` | Exported role titles, dates, and website descriptions |
| `cv.md` | CV page and PDF link |
| `_posts/` | Finished writing, when ready |
| `_drafts/archive/` | Preserved former placeholder posts; not published |
| `docs/public-content.json` | Explicit Career Inventory selection |
| `css/site.css` | Layout and light/dark refinements |

The main navigation is About, Research, CV. Blog and Projects listing routes are
retained; unfinished writing is absent from navigation. New writing can use the
existing `blog` category and post layout.

## Career Inventory export

The private `career_documents` checkout is needed only when refreshing exports.
Public site builds require neither it nor credentials.

```bash
~/projects/cvs_and_resumes/career_documents/.venv/bin/python \
  scripts/import_career.py ~/projects/cvs_and_resumes/career_documents --cv
```

The allowlist in `docs/public-content.json` selects records and exact content
fragments. The exporter rejects non-ready records and unresolved factual conflicts,
and converts document-specific numbered citations into linked footnotes for each project. It emits only selected
publication metadata, role titles/dates, and selected project wording. Publication
appearances remain grouped under their scholarly work.

`--cv` builds a public academic CV in an isolated temporary directory using the
existing compiler. Email and location are included; phone and references are
excluded. Private source files and its generated documents are left unchanged.
The refreshed PDF is copied to `assets/cv/`.

The homepage uses the approved Stealth description; `cv_hidden_roles` currently
omits that appointment from the CV. The private source identifier is resolved
locally and is never exported. The CV uses substantive inventory
fragments for research and teaching roles. `cv_research_roles` selects the
research role fragments separately from the homepage's one-liners. It consolidates
affiliations and projects into one Research and Professional Experience section,
preserving separate affiliation and project dates when they differ. The research
interest line appears in the header; teaching, academic service and supervision,
and skills/languages are grouped into the agreed high-level sections. Papers
appear under their primary venue, with explicit publication statuses preserved.
`cv_course_entries` holds user-supplied teaching and course-supervision entries
with links to official course information and notes distinguishing verified
course metadata from participation dates supplied by the user.
Verified metadata corrections live in `publication_overrides` with source links.
`cv_peer_review` lists venues by descending year, with conferences first,
then workshops and symposia. It includes no paper counts or private review details.
The private inventory is never rewritten. Local review copies of the compiled
YAML and Markdown are saved under `.preview/cv-audit/`.
Its design and bundled fonts are taken from the Google CV application specified
by `cv_style_source`: TeX Gyre Termes, black text and headings, underlined links.

Exporting replaces the selected imported project pages. Keep your edits in the
Career Inventory if they should survive refreshes, or edit the public pages and
review their diffs before reimporting. The export never runs automatically during
preview or deployment.

## Checks and publication

```bash
bundle exec jekyll build
python3 scripts/check_site.py
python3 -m unittest discover -s tests
```

To also exercise PDF regeneration, source preservation, privacy checks, and
clickable paper links, run the tests with the Career Inventory virtualenv and
`CAREER_INVENTORY` set to its directory.

Pull requests build and check the site without deploying. The existing Pages
workflow deploys only pushes to `master` or a deliberate manual run on `master`.
No editor or preview script commits, pushes, or deploys.
