# unimplemented

The showcase site for every project under `*.unimplemented.fr`, served by GitHub Pages.

## How it works

- `index.html` is a single static page. It renders whatever is in `projects.json`.
- `scripts/discover.py` builds `projects.json`:
  1. It finds subdomains of `unimplemented.fr` in Certificate Transparency logs (crt.sh, certspotter). Any subdomain with an HTTPS certificate shows up there.
  2. It opens each one and reads its title, description, `og:image` and favicon.
  3. It applies your hand-written fields from `overrides.json` on top.
- `.github/workflows/pages.yml` runs the discovery on every push, daily at 05:17 UTC, and on demand (Actions → *Discover projects & deploy* → *Run workflow*). Then it deploys. It never commits back to the repo, so the history stays clean. It starts from the deployed `projects.json`, so known hosts and their `first_seen` dates are kept between runs.

## Adding a project

Put it on `something.unimplemented.fr` with HTTPS. The next daily run finds it on its own. To control how its card looks, add an entry to `overrides.json`:

```json
"something.unimplemented.fr": {
  "name": "Something",
  "tagline": "One line",
  "description": "A short paragraph.",
  "tags": ["CLI", "Rust"],
  "repo": "https://github.com/RodolpheThienard/something",
  "order": 2,
  "hidden": false
}
```

To keep a subdomain off the site for good, list it in `"_ignore"`, or set `"hidden": true`.

## One-time setup

Settings → Pages → Source: **GitHub Actions**.

The custom domain comes from the `CNAME` file (`unimplemented.fr`). Every other file at the root is published as-is.

## Local preview

```sh
python3 scripts/discover.py   # optional, refreshes projects.json
python3 -m http.server        # then open http://localhost:8000
```
