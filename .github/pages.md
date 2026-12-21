# Maintaining the XInterface manual

Edit the Markdown pages in `docs/` on `main`. A new page or figure must be registered in the publication allowlist under `exclude_docs` in `mkdocs.yml`, and a new page also in `nav`. The keys of the configuration file are all described in `docs/configuration.md`, and the commands in `docs/cli.md`: update them together with the code.

Use a separate Python 3.12 environment for the manual. From the repository root, build and preview it locally.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r .github/requirements-docs.txt
python -m mkdocs build --strict
python -m mkdocs serve
```

Open the URL printed by MkDocs. Check the home page, navigation, search, code blocks, equations, figures and internal links. Stop the preview with Ctrl+C.

## Publish a reviewed revision

GitHub Pages serves the root of `gh-pages`. Only generated files belong on that branch. Publishing is a separate step after pushing the manual to `main`. Use a clean checkout of the reviewed revision with `origin` pointing at this repository.

```bash
python -m mkdocs gh-deploy --strict --message "Publish the XInterface manual from {sha}"
```

Verify the [published manual](https://vitofod.github.io/XInterface/) and the [Pages deployment](https://github.com/vitofod/XInterface/actions).
