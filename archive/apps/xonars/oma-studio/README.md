# OMA Studio 1.1 — Development & Release Center

Автор оригинала: [Xonars](https://github.com/Xonars/dev.omalauncher-widgets-another). Использует существующие помощники OMA Update, OMA Release и Spatial UI; лицензии сохранены.

Experimental maintainer-only OWL app. Requires Linux and the existing local GitHub CLI session, repository at ~/dev.omalauncher-another, Android SDK and phone-compatible build tools. Existing OMA Update and OMA Release are unchanged during migration.

- Development: read-only branch/commit dashboard; fetch refs; PR links; upstream comparison and diagnostic Codex prompt.
- Test builds: select a committed local/origin branch; fetch the exact successful CI artifact or build in a detached worktree using build-local.sh. Local builds do not run tests/lint; they are not release candidates. Native dependencies are built from the selected sources. Only trusted branches may be built: PRoot is not a security sandbox.
- APKs are never installed by Studio. Transfer the prepared, locally signed APK to a separate test device. Keep the primary launcher and its Linux environment intact. Signing opens a terminal with the complete command and interactive password prompt, not clipboard commands. No password or key is sent to CI.
- Stable releases: exact main push CI, artifact ZIP SHA-256, local APK verification and pinned certificate, release.json, explicit manual acceptance of the signed APK on a test device, draft with two verified assets, separate publication confirmation. No test artifact can be published. No overwrite of existing releases.
- All outputs are retained under ~/APK/OMA-Studio; logs and state under ~/.cache/oma-studio. Worktrees are retained for diagnostics; cleanup is manual. Interrupted operations are reported as such. No rollback, automated device transfer, or Canary yet.
- The ordinary OMA Update is still 2.2 until this migration is tested. Existing release protocol stays schema 1.

Rebuild: python3 tools/repack-oma-studio.py. Check: python3 tools/repack-oma-studio.py --check.

## Workflow & UX 1.1

- Mobile bottom navigation, desktop sidebar, overview, active and merged branches (Git ancestry; squash merges can remain active), prefix search and read-only CI preview for exact SHA.
- Upstream comparison always uses origin/main. Categories inferred from commit messages. Commit links open GitHub.
- Candidate-based build and release steps, history with timestamps and durations for new operations. Previous safety checks remain. Transfer and cleanup are manual.

## 1.1.1 — Build Environment Fix

Local build subprocesses include Arch Perl paths and a private SHA-256-only GNU sha256sum compatibility wrapper if shasum is missing. Preflight verifies actual good/bad digest handling, required host tools, JDK/SDK/NDK and minimum disk space. Native source scripts and digest pins are untouched. Failed attempts are distinguished from the previous valid APK; logs report the failing stage and exit code. No changes to signing or release policy.

## 1.2 — Guided Workflow

Compact six-item mobile navigation, desktop sidebar, concise overview with local/remote divergence and last origin fetch, contextual primary action for test APKs, collapsible details and steps, active operation timer, upstream filters, release actions above details, filtered history. Transfer remains manual (copy path); no new Android sharing or cleanup backend is introduced. Existing build/sign/publish guards unchanged.

## 1.2.2 — Canonical release names

New stable tags use `vMAJOR.MINOR.PATCH`; the GitHub title is `OMA Another <version>`. Build numbers remain internal versionCode values. Historical build-suffixed releases still count toward the published build. Recheck main to migrate a cached candidate without an existing draft; previously signed APKs are retained if the exact CI artifact is unchanged. Existing old-format drafts need manual review. Signing, acceptance and artifact verification are unchanged.

## 1.3.0 — APK intake and download diagnostics

Import a local OMA Another APK or ZIP containing exactly app-foss-debug.apk. Enter the Linux-visible path. Copy to a private test candidate, check package/version, signature and required ARM64 libraries, record raw SHA-256. No GitHub provenance is inferred. Existing pinned launcher certificate and interactive local key are used; imported candidates cannot be published. Other package IDs still use OMA Key. The source remains unchanged. CI downloads expose bytes, percent, recent transfer rate and approximate ETA; no bytes for 60 s or 900 s total abort, cancel is tied to current download token. Retry starts fresh; no resume. Previous candidate survives failure. Only gh exit code and byte counts are logged (not potentially sensitive redirect URLs). No installation on current phone or key migration. Device verification required.
