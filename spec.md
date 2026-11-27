# Website implementation

- Source: Jekyll 3.x, Markdown, Liquid templates, Tufte CSS with `css/site.css` overrides.
- Hosting: GitHub Pages custom domain `www.franglai.com`.
- Deployment: GitHub Actions builds `master` and deploys its Pages artifact.
- Dependencies: Ruby 3.2 and the checked-in Linux-compatible `Gemfile.lock`.
- Public content: explicit local export from the private Career Inventory.
- Local editing: `python3 scripts/editor.py` serves a loopback-only editor and the
  actual Jekyll output on port 4173. It watches site inputs and rebuilds on changes.
- Production excludes scripts, documentation, local preview files, and private sources.
- Author prose: the About wording is retained; the research-introduction file is
  empty for the owner to write. Project descriptions are exact imported fragments.
- Archived placeholders: `_drafts/archive/`, excluded from normal builds.
- Checks: production build, static internal links/metadata, editor concurrency and
  path/access controls. No credentials are needed to build the public site.
