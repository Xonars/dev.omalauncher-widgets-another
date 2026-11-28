# OWL Spatial Unified — HIG 0.4 (experimental)
Use functional regions, editorial hierarchy and contextual actions. Theme supplies color; structure supplies identity.
## Foundations
Use tokens.json for spacing, typography and geometry. Use sans for prose, mono for metadata and numeric values. Use theme roles, never fixed palette colors in system UI. Check text contrast (4.5:1 for ordinary text), including text on accent, in light and dark themes. Respect theme corners.
## Components
Marker indicates active context or semantic status, never decoration. Heading combines context and title. Data rows align labels and values; wrap long values. Frames separate functional regions, not every item. Primary action is filled; secondary outlined; destructive labeled and colored; disabled cannot activate. Tabs use an active underline. Toggle uses position and ON/OFF; checkbox uses a checkmark; stepper has equal controls. Keep touch targets at least 48 dp. Feedback includes text, not color alone. Menus and confirmations are mutually exclusive; dismiss on navigation. True modal focus trapping, Escape and focus restoration are requirements for future runtime-backed overlays, not implemented by inline demos.
## Adaptive
Use available window width, not physical display width. Proposed thresholds: 600 and 840 dp. Compact shows one active region, medium content plus contextual region, expanded navigator/content/inspector. Preserve state on resizing. Density is independent of width. Test keyboard, mouse and touch; keyboard parity is a release requirement, not yet verified.
## Scope
System pages and utilities follow these rules; media and games retain artistic freedom while sharing common interaction patterns. Gallery is the experimental reference, not a shared runtime library.
## Acceptance
Test narrow portrait, landscape, tiled external window, light/dark and low-contrast themes, long localized labels, focus, disabled actions, and overlay dismissal. Record device results before promoting tokens to stable.
