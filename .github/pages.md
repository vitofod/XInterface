# Maintaining the XInterface manual

Edit the Markdown pages in `docs/` on `main`. Keep the eight top-level sections in `mkdocs.yml`. When adding a page, register it in both `nav` and the publication allowlist under `exclude_docs`. Check example commands against the revision linked on the download page.

Use a separate Python 3.12 environment for the manual. From the repository root, build and preview it locally.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r .github/requirements-docs.txt
python -m mkdocs build --strict
python -m mkdocs serve
```

Open the URL printed by MkDocs. Check the home page, navigation, search, code blocks, figures and internal links. Stop the preview with Ctrl+C.

## Publish a reviewed revision

GitHub Pages serves the root of `gh-pages`. Only generated files belong on that branch. Publishing is a separate step after pushing the manual to `main`. Use a clean checkout of the reviewed revision with `origin` pointing at this repository.

```bash
python -m mkdocs gh-deploy --strict --message "Publish the XInterface manual from {sha}"
```

Verify the [published manual](https://vitofod.github.io/XInterface/) and the [Pages deployment](https://github.com/vitofod/XInterface/actions). When the documented code moves to the default branch, review the download command, revision links and TOML migration notes together.
