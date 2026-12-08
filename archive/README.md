# Legacy OWL applications — 2026-12-08

The owner retired six OWL application interfaces after moving their responsibilities to native Oma components. These are historical sources, not active Store entries.

| OWL | Native successor |
| --- | --- |
| Browser | OMA Browser |
| OMA Studio | OMA Studio APK |
| OMA Release | Studio release workflow |
| OMA Update | Studio / Store |
| OMA Key | OMA Secrets / existing signing tooling |
| OWL Studio Example | Future Studio templates |

The original app.owl, README and preview are preserved byte-for-byte under archive/apps/xonars. archive/store-collection.json records source and resource associations. Baseline: 6962b006308f3ea05e72355505f94880da402231.

Local templates, support code, regression tests, old resource ZIPs and local snapshots remain available. **Do not remove the OMA Key backend, devkit.py, signing identities, private keys, signed APKs, Toolchain, or shared updater helpers.** Archiving an interface is not a key migration or data migration.

The normal publisher indexes only the active apps/ tree. The collection builder rejects explicit retired sources and skips them in a full build. Legacy repackers write to the archive and do not reactivate entries. Resource ZIPs stay in resources/ so previously installed copies can still resolve their pinned downloads.

## Deployment and rollback

1. Build a preview of this commit in Studio or with tools/owl-publish.py build --ref HEAD --output NEW_DIRECTORY. Expected: 35 apps, 25 widgets, 0 faces. Check all six retired apps absent and other entries unchanged.
2. Merge only after verification, then publish the exact main commit through the usual local publisher. Confirm the served catalog, not just Git.
3. Catalog removal does not uninstall local OWL files. On the phone, use Launcher app removal or move only the six confirmed .owl entrypoints to a backup outside the scanned widget directory. Review duplicate local and store copies first. Keep support directories, keys, settings and APKs intact. Never delete recursively.
4. To restore the catalog, revert this archive commit (review any later changes) and rebuild/publish; to restore phone entries, move the backed-up OWL files back to their original paths.

No device data or published site is changed by this source commit.
