# OWL Spatial UI Library 0.6.0 (experimental)

Backward-compatible additions to 0.5.0. OMA Update is the reference consumer; Gallery remains pinned to 0.5.0. Token bindings and all prior component signatures are unchanged. The packager for OMA Update explicitly selects this library. Actions and accessibility remain consumer-owned.

| Component | Parameters |
|---|---|
| OwlStatusHeading | label, description, tint |
| OwlMetric | label, valueText, tint |
| OwlStep | label, number, phase (pending/running/done/failed), duration |
| OwlNavItem | label, active |
| OwlChangelogRow | label, reference |
| OwlLog | content |

Changelog parsing is app-specific, not a general Markdown renderer. Components are pure visual declarations. No runtime/compiler modifications. Native focus semantics, light themes and wide display verification remain pending.
