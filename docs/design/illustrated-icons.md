# OWL illustrated app icons

The Xonars app family uses a static 64 × 64 vector canvas, a #241D2B backdrop with 14-unit corners, a subdued circular field and a compact illustrated object. Warm paper, clay, brass and muted sage define the palette. The Ghost Letters PNG and Lofi Radio SVG are the unchanged visual references.

The launcher derives monochrome masks from brightness; keep the backdrop dark and the primary object light. Do not add currentColor, external resources, animation, gradients or filters to this family. Keep the app-level icon inline and identical in the local source/template and store OWL. App identity, launch logic and resource ZIP digests remain unchanged. Only bump app metadata when publishing a new icon; generated templates must be updated together with their store outputs.

Run python3 -m unittest discover -s tests/store -v and the catalogue compiler before publishing. On a device, check both color modes and workspace changes on phone and external display.
