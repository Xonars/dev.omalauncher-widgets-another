# OWL Spatial UI Library 0.5.0 (experimental)

One source, generated standalone OWL. The compiler has local components but no import syntax. Packaging inserts local declarations at two explicit markers; no runtime dependency, dynamic loading or compiler changes. Gallery requires OWL 10 because it uses native Popup; the shared visual declarations themselves do not use Popup.

## Build
```sh
python3 tools/pack-owl-ui.py
python3 tools/pack-owl-ui.py --check
```
Edit local/owl-ui/gallery/app.owl.in, docs/design/tokens.json or this version's components.owl.inc; commit both the source and generated apps/xonars/owl-gallery/app.owl. For another app supply --source and --output, using the same two standalone markers. Do not edit the generated block. The pinned module path is in the script; future breaking versions need separate version paths. The design token file remains experimental and shared; version pinning of tokens is a future requirement before stable releases.

## API
| Component | Parameters |
|---|---|
| OwlRule | none |
| OwlHeading | context, label |
| OwlChoice | label, active |
| OwlDetail | label, valueText |
| OwlAction | label, role (primary, secondary, danger, disabled) |
| OwlFeedback | label, tint |
| OwlToggle | active |
| OwlCheckbox | active |
| OwlMenuItem | label, glyph |
| OwlDialogHeading | label, description |

These are visual declarations, not native focusable controls. Wrap interactive instances in a suitable Box or Row with app-owned onTap; never attach actions to a disabled instance. The Gallery is the reference consumer. Theme built-ins resolve at runtime. Token bindings are prefixed owlUi. Popups are app-owned, with visible/onDismiss and mutually exclusive state. Android Back/outside dismissal is documented by the launcher but device verification is pending; modal focus trapping and Escape are not guaranteed. Quickshell and future APK runtime parity remain untested.

CI checks generated output byte-for-byte before catalogue compilation via tests/store/test_owl_ui.py.
