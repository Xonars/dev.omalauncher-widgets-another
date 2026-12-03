# Local OWL build & publication (stage 1)

The current store reads `apps.json`, `index.json` and `faces.json` from the existing
Xonars GitHub Pages URL. A source merge alone does not publish that site.

This helper replaces the custom CI build with a local, explicit operation. It uses
a disposable detached Git worktree (full history), never switches or cleans the
owner's working checkout, repacks Ghost Letters, runs the existing store suite
and Key receipt test, verifies resources, generates all three catalogs with the
checked-in OWL compiler and checks previews and catalog digests. It exports only
the same static paths as the current publish workflow plus a SHA-256 manifest
(`oma-publication.json`). The output directory must be new and outside the source
checkout. Java 21, Python 3.11+ and Git are required; the script installs nothing.

## Test locally before merging

```sh
git fetch origin
git switch --detach origin/feature/local-owl-publish
python3 tools/test-owl-publish.py
python3 tools/owl-publish.py build --ref HEAD --output "$HOME/OMA-OWL-preview"
```

The build does not push, change installed OWL apps or change the Pages settings.
Inspect the exported catalog, previews and manifest. Choose a fresh output directory
on each run. If the clone is shallow, fetch full history first. Use a clean checkout
when switching the ref; never discard your local changes to do so.

## Publish after validation and merge

```sh
git fetch origin
python3 tools/owl-publish.py publish --confirm --output "$HOME/OMA-OWL-site-$(date +%Y%m%d-%H%M%S)"
```

The publish command always rebuilds the exact fetched origin/main commit and checks
remote main before and after the build. It stages only the exported static files
using a temporary Git index, verifies the staged blob digests, preserves the existing
gh-pages parent and pushes without force. Your normal index and checkout are untouched.
Git user.name/user.email and normal origin push access must already be configured.
A remote update or push rejection requires a fresh build and retry, not force.

One-time hosting migration (only after the local build/push has been verified):
configure repository Settings > Pages > Source > Deploy from a branch >
gh-pages / (root). Confirm that the existing URL actually serves the new catalogs;
branch pushes alone do not prove a Pages deployment. Do not remove the existing
workflow until the replacement has been tested. Disable or convert the custom
publish workflow to a manual backup once branch hosting is confirmed.

This removes the custom GitHub Actions build dependency, not the hosting provider:
GitHub Pages may still use managed deployment jobs and can fail for account or
service reasons. The exported static directory can instead be deployed to an
independent HTTPS server. Changing hosts requires updating the launcher store base
URL and the resource bootstrap URLs in the OWL packages. This stage does not do that,
does not alter GitHub Pages settings and does not provide Studio UI yet.

## Next stages

- Studio OWL source manager and local build/verification UI.
- Explicit publication target configuration and receipt/history.
- Independent HTTPS hosting/local repository support and signed catalog metadata.


## Managed Studio operation protocol

The optional `--control-dir` points to a new private per-operation directory
created by the installed Studio adapter. The publisher atomically replaces
`progress.json` at real stage boundaries (preflight, checkout, resources,
tests, compile, verify, export, prepare_push, push, finish). A single
`decision` directory is claimed atomically by cancellation or the publisher
before the final completion/push gate. An existing cancellation decision
stops the publisher at the next boundary with exit code 130. The publisher
does not kill subprocesses during a step, and cancellation is not allowed
after its push gate. The manual CLI without this optional argument is
unchanged. Run `python3 tools/test-owl-publish.py` for the local Git fixtures.
The exact-commit check and all existing catalog/blob verification remain
in force.
